#!/usr/bin/env python3
"""اختبارات النموذج. القيم المتوقعة لعينة S02 محسوبة يدويًا في README."""

import csv
import math
import unittest
from pathlib import Path

from irrigation_water_quality import assess_irrigation_water

HERE = Path(__file__).resolve().parent

# عينة التحقق اليدوي: Ca=2, Mg=1, Na=2, K=0.1, CO3=0, HCO3=2, Cl=2,
# SO4=1.1 meq/L؛ EC=0.8 dS/m؛ B=0.5 mg/L. انظر README للحساب المستقل.
MANUAL_SAMPLE_MG_L = {
    "ca_mg_l": 40.08,    # 2 × 20.04
    "mg_mg_l": 12.15,    # 1 × 12.15
    "na_mg_l": 45.98,    # 2 × 22.99
    "k_mg_l": 3.91,      # 0.1 × 39.10
    "co3_mg_l": 0.0,
    "hco3_mg_l": 122.04,  # 2 × 61.02
    "cl_mg_l": 70.90,    # 2 × 35.45
    "so4_mg_l": 52.833,  # 1.1 × 48.03
    "ec_ds_m": 0.8,
    "boron_mg_l": 0.5,
}


class ManualSampleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = assess_irrigation_water(MANUAL_SAMPLE_MG_L)
        cls.ind = cls.result["indicators"]

    def test_all_14_indicators_present(self):
        self.assertEqual(
            set(self.ind),
            {"na", "sar", "na_percent_ssp", "rsc", "kelly_ratio", "pi", "mh",
             "ps", "ec", "tds", "cl", "hco3", "so4", "boron"},
        )

    def test_hand_calculated_values(self):
        expected = {
            "na": 2.0,
            "sar": 2 / math.sqrt(1.5),          # ≈1.6330
            "na_percent_ssp": 2.1 / 5.1 * 100,  # ≈41.1765
            "rsc": -1.0,                        # 2 − 3
            "kelly_ratio": 2 / 3,               # ≈0.6667
            "pi": (2 + math.sqrt(2)) / 5 * 100,  # ≈68.2843
            "mh": 1 / 3 * 100,                  # ≈33.3333
            "ps": 2.55,                         # 2 + 0.5×1.1
            "ec": 0.8,
            "tds": 512.0,                       # مقدّر: 0.8×640
            "cl": 2.0,
            "hco3": 2.0,
            "so4": 1.1,
            "boron": 0.5,
        }
        for key, value in expected.items():
            with self.subTest(indicator=key):
                self.assertAlmostEqual(self.ind[key]["value"], value, places=6)

    def test_alternative_ssp_and_tds_flag(self):
        self.assertAlmostEqual(
            self.ind["na_percent_ssp"]["alternative_ssp_eaton_percent"],
            2 / 5.1 * 100,
            places=6,
        )
        self.assertTrue(self.ind["tds"]["estimated_from_ec"])

    def test_ionic_balance_exact(self):
        balance = self.result["ionic_balance"]
        self.assertAlmostEqual(balance["cations_meq_l"], 5.1, places=6)
        self.assertAlmostEqual(balance["anions_meq_l"], 5.1, places=6)
        self.assertAlmostEqual(
            balance["charge_balance_error_percent"], 0.0, places=6
        )
        self.assertEqual(balance["status_code"], "acceptable")

    def test_extra_assessments(self):
        extra = self.result["extra_assessments"]
        self.assertEqual(extra["ussl_class"], "C3S1")  # EC=0.8, SAR≈1.63
        self.assertEqual(extra["fao_infiltration"]["classification_code"], "none")


class MissingAndEdgeCasesTest(unittest.TestCase):
    def test_missing_boron_is_unavailable_not_zero(self):
        sample = dict(MANUAL_SAMPLE_MG_L)
        del sample["boron_mg_l"]
        result = assess_irrigation_water(sample)
        self.assertIsNone(result["indicators"]["boron"]["value"])
        self.assertEqual(
            result["indicators"]["boron"]["classification_code"], "unavailable"
        )

    def test_missing_co3_blocks_rsc_and_balance_until_explicit_opt_in(self):
        sample = dict(MANUAL_SAMPLE_MG_L)
        del sample["co3_mg_l"]
        result = assess_irrigation_water(sample)
        self.assertIsNone(result["indicators"]["rsc"]["value"])
        self.assertEqual(result["ionic_balance"]["status_code"], "incomplete")

        assumed = assess_irrigation_water(sample, assume_missing_co3_zero=True)
        self.assertAlmostEqual(assumed["indicators"]["rsc"]["value"], -1.0)
        self.assertTrue(assumed["co3_assumed_zero"])

    def test_negative_value_rejected(self):
        sample = dict(MANUAL_SAMPLE_MG_L, na_mg_l=-1)
        with self.assertRaises(ValueError):
            assess_irrigation_water(sample)

    def test_zero_denominator_unavailable_not_crash(self):
        sample = dict(MANUAL_SAMPLE_MG_L, ca_mg_l=0, mg_mg_l=0)
        result = assess_irrigation_water(sample)
        for key in ("sar", "kelly_ratio", "mh"):
            self.assertIsNone(result["indicators"][key]["value"], key)

    def test_ionic_imbalance_warns(self):
        sample = dict(MANUAL_SAMPLE_MG_L, cl_mg_l=354.5)  # Cl = 10 meq/L
        result = assess_irrigation_water(sample)
        self.assertEqual(result["ionic_balance"]["status_code"], "warning")
        self.assertTrue(any("الاتزان" in w for w in result["warnings_ar"]))

    def test_ps_thresholds_depend_on_soil_permeability(self):
        # PS = 2.55: جيد في كل الحالات؛ عينة PS=6 تختلف بحسب النفاذية
        sample = dict(MANUAL_SAMPLE_MG_L, cl_mg_l=4 * 35.45, so4_mg_l=4 * 48.03)
        low = assess_irrigation_water(sample, soil_permeability="low")
        high = assess_irrigation_water(sample, soil_permeability="high")
        self.assertAlmostEqual(low["indicators"]["ps"]["value"], 6.0)
        self.assertEqual(
            low["indicators"]["ps"]["classification_code"],
            "injurious_to_unsatisfactory",
        )
        self.assertEqual(
            high["indicators"]["ps"]["classification_code"], "excellent_to_good"
        )


class BoundaryClassificationTest(unittest.TestCase):
    def test_fao_boundaries_are_slight_to_moderate(self):
        sample = dict(
            MANUAL_SAMPLE_MG_L,
            ec_ds_m=0.7,
            boron_mg_l=0.7,
            cl_mg_l=4 * 35.45,      # Cl = 4 meq/L بالضبط
            tds_mg_l=450,
        )
        ind = assess_irrigation_water(sample)["indicators"]
        for key in ("ec", "boron", "cl", "tds"):
            self.assertEqual(
                ind[key]["classification_code"], "slight_to_moderate", key
            )
        self.assertFalse(ind["tds"]["estimated_from_ec"])

    def test_severe_beyond_fao_boundaries(self):
        sample = dict(MANUAL_SAMPLE_MG_L, ec_ds_m=3.01, boron_mg_l=3.01)
        ind = assess_irrigation_water(sample)["indicators"]
        self.assertEqual(ind["ec"]["classification_code"], "severe")
        self.assertEqual(ind["boron"]["classification_code"], "severe")


class ReferenceSamplesTest(unittest.TestCase):
    def test_csv_has_12_samples_and_all_compute(self):
        with (HERE / "reference_samples.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 12)
        for row in rows:
            with self.subTest(sample=row["sample_id"]):
                result = assess_irrigation_water(row)
                self.assertEqual(len(result["indicators"]), 14)

    def test_csv_scenarios(self):
        with (HERE / "reference_samples.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = {r["sample_id"]: r for r in csv.DictReader(handle)}

        saline = assess_irrigation_water(rows["S03"])["indicators"]
        self.assertEqual(saline["ec"]["classification_code"], "severe")

        sodic = assess_irrigation_water(rows["S04"])["indicators"]
        self.assertEqual(sodic["rsc"]["classification_code"], "unsuitable")
        self.assertEqual(sodic["kelly_ratio"]["classification_code"], "unsuitable")

        no_boron = assess_irrigation_water(rows["S05"])["indicators"]
        self.assertIsNone(no_boron["boron"]["value"])

        no_co3 = assess_irrigation_water(rows["S06"])["indicators"]
        self.assertIsNone(no_co3["rsc"]["value"])
        self.assertEqual(no_co3["ec"]["classification_code"], "slight_to_moderate")
        self.assertEqual(
            no_co3["boron"]["classification_code"], "slight_to_moderate"
        )

        high_mh = assess_irrigation_water(rows["S08"])["indicators"]
        self.assertEqual(high_mh["mh"]["classification_code"], "harmful")

        dilute = assess_irrigation_water(rows["S12"])
        self.assertEqual(
            dilute["extra_assessments"]["fao_infiltration"]["classification_code"],
            "severe",
        )


if __name__ == "__main__":
    unittest.main()
