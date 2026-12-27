import unittest
from pathlib import Path

from strukcheck.backends import FixtureBackend
from strukcheck.cli import receipt_to_csv
from strukcheck.schema import parse_amount, receipt_from_model_answer

ROOT = Path(__file__).parent.parent


def load(name: str):
    answer = FixtureBackend(ROOT / "fixtures" / name).read_receipt("x.png")
    return receipt_from_model_answer(answer)


class ParseAmount(unittest.TestCase):
    def test_indonesian_formats(self):
        self.assertEqual(parse_amount("Rp 45.000"), 45000)
        self.assertEqual(parse_amount("1.250.000"), 1250000)
        self.assertEqual(parse_amount("45.000,50"), 45000.5)
        self.assertEqual(parse_amount("-5.500"), -5500)

    def test_international_formats(self):
        self.assertEqual(parse_amount("$12.30"), 12.3)
        self.assertEqual(parse_amount("1,250"), 1250)
        self.assertEqual(parse_amount(44000), 44000.0)

    def test_unreadable(self):
        self.assertIsNone(parse_amount(None))
        self.assertIsNone(parse_amount(""))
        self.assertIsNone(parse_amount("tidak terbaca"))


class Validation(unittest.TestCase):
    def test_clean_receipt_ok(self):
        r = load("clean.json")
        self.assertEqual(r.to_dict()["status"], "ok")
        self.assertEqual(r.items_sum(), 155500)
        self.assertEqual(r.expected_total(), 150000)

    def test_warung_tax_ok(self):
        r = load("warung.json")
        self.assertEqual(r.to_dict()["status"], "ok")
        self.assertEqual(r.expected_total(), 44000)

    def test_blurry_misread_total_is_caught(self):
        # Fixture simulates the model misreading 73000 as 78000 on the
        # blurred receipt. The validator must flag it, not book it.
        r = load("blurry-misread.json")
        d = r.to_dict()
        self.assertEqual(d["status"], "needs_review")
        codes = [i["code"] for i in d["issues"]]
        self.assertIn("total_mismatch", codes)
        self.assertEqual(r.items_sum(), 73000)

    def test_fenced_json_and_prose(self):
        answer = 'Here is the receipt:\n```json\n{"merchant": "X", "total": 1000,' \
                 ' "items": [{"name": "A", "qty": 1, "line_total": 1000}]}\n```'
        r = receipt_from_model_answer(answer)
        self.assertEqual(r.merchant, "X")
        self.assertEqual(r.to_dict()["status"], "ok")

    def test_stray_quote_repair_real_model_defect(self):
        # Verbatim defect from the live VisionPsy2 GGUF run, 2026-12-27.
        answer = (ROOT / "results-raw" / "clean-answer.txt").read_text()
        r = receipt_from_model_answer(answer)
        self.assertEqual(r.merchant, "TOKO BERKAH JAYA")
        self.assertEqual(r.total, 150000)
        self.assertEqual(r.discount, 5500)  # -5500 normalised

    def test_csv_export(self):
        csv_text = receipt_to_csv(load("clean.json"))
        self.assertIn("Beras 5kg", csv_text)
        self.assertEqual(csv_text.count("\n"), 5)  # header + 4 items


if __name__ == "__main__":
    unittest.main()
