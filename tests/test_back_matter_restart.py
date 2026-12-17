"""ส่วนท้ายเล่มเริ่มเลขหน้า 1 ใหม่ = สีแดง PAGE.BACK_MATTER_RESTART (อัปเดต 1.34 เจ้าของเลือก "Red" 17 ธ.ค. 2569)

ข้อมูลเลขหน้าสมมุติทั้งหมด — ไม่มีชื่อ ชื่อเรื่อง หรือข้อความจากเล่มจริง
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import checker
from ethesis_rules import RULE_CATALOG
from test_checker import NEWLINE, _pdf_with_pages

RESTART = "PAGE.BACK_MATTER_RESTART"
SEQUENCE = "PAGE.NUMBERING_SEQUENCE_BODY"


def _seq(numbers, start=10):
    """เลขหน้าตามลำดับหน้า (ดัชนีหน้าเริ่มที่ start) — None = หน้านั้นอ่านเลขไม่ได้"""
    return [(start + k, v) for k, v in enumerate(numbers) if v is not None]


class Detection(unittest.TestCase):
    def test_references_restarting_at_one_is_found(self):
        seq = _seq([1, 2, 3, 4, 5, 1, 2, 3, 4])          # เนื้อหา 1–5 (ดัชนี 10–14) อ้างอิง 1–4 (15–18)
        found = checker.back_matter_restart(seq, [("รายการอ้างอิง", 15)])
        self.assertEqual((found["name"], found["first"], found["last"], found["prev"], found["want"], found["prev_name"]),
                         ("รายการอ้างอิง", 1, 4, 5, 6, ""))
        self.assertEqual(found["index"], 5)

    def test_continuous_numbers_are_not_reported(self):
        seq = _seq([1, 2, 3, 4, 5, 6, 7, 8])
        self.assertIsNone(checker.back_matter_restart(seq, [("รายการอ้างอิง", 15), ("ประวัติผู้วิจัย", 17)]))

    def test_an_appendix_restarting_after_continuous_references_is_found(self):
        seq = _seq([1, 2, 3, 4, 5, 6, 7, 1, 2, 3])        # อ้างอิง 6–7 ต่อเนื่อง แล้วภาคผนวกเริ่ม 1
        found = checker.back_matter_restart(seq, [("รายการอ้างอิง", 15), ("ภาคผนวก", 17)])
        self.assertEqual((found["name"], found["first"], found["prev"], found["want"], found["prev_name"]),
                         ("ภาคผนวก", 1, 7, 8, "รายการอ้างอิง"))

    def test_a_chapter_restart_in_the_body_is_not_this_rule(self):
        seq = _seq([1, 2, 3, 1, 2, 3, 4, 5])              # บทที่ 2 เริ่ม 1 ใหม่ — อยู่ในเนื้อหา ส่วนท้ายต่อเนื่อง
        self.assertIsNone(checker.back_matter_restart(seq, [("รายการอ้างอิง", 16)]))

    def test_unreadable_numbers_are_not_called_red(self):
        # ส่วนท้ายอ่านเลขไม่ได้เลย
        self.assertIsNone(checker.back_matter_restart(_seq([1, 2, 3, None, None]), [("รายการอ้างอิง", 13)]))
        # เนื้อหาอ่านเลขไม่ได้เลย — ไม่รู้ว่าเนื้อหาจบที่เท่าไร
        self.assertIsNone(checker.back_matter_restart(_seq([None, None, 1, 2]), [("รายการอ้างอิง", 12)]))
        # เลขเดียวที่อ่านเพี้ยน (ไม่ใช่ 1 และไม่มีหน้าถัดไปต่อกัน) ไม่ฟันธงแดง
        self.assertIsNone(checker.back_matter_restart(_seq([1, 2, 3, 4, 5, 2, None, 9]), [("รายการอ้างอิง", 15)]))
        # ไม่พบหัวข้อส่วนท้าย
        self.assertIsNone(checker.back_matter_restart(_seq([1, 2, 3, 1, 2]), []))

    def test_counting_back_a_few_pages_is_a_repeat_not_a_restart(self):
        """เล่มทดสอบ 3: ส่วนท้ายพิมพ์ 92 ต่อจาก 93 (ย้อนหนึ่งหน้า) — ยังเป็นข้อสังเกตเลขซ้ำ ไม่ใช่ข้อแดงนี้"""
        seq = [(80 + k, 85 + k) for k in range(9)] + [(89 + k, 92 + k) for k in range(7)]
        self.assertIsNone(checker.back_matter_restart(seq, [("บรรณานุกรม", 89)]))

    def test_an_unnumbered_heading_page_still_counts_as_page_one(self):
        seq = _seq([1, 2, 3, 4, 5, None, 2, 3])         # หัวข้ออ้างอิง (ดัชนี 15) ไม่พิมพ์เลข แล้ว 2, 3
        found = checker.back_matter_restart(seq, [("รายการอ้างอิง", 15)])
        self.assertEqual((found["first"], found["last"], found["want"]), (2, 3, 7))
        self.assertIsNone(checker.back_matter_restart(_seq([1, 2, 3, 4, 5, None, 3, 4]), [("รายการอ้างอิง", 15)]))

    def test_a_number_above_the_last_body_page_is_not_a_restart(self):
        seq = _seq([1, 2, 3, 4, 5, 9, 8, 9])               # 9 → 8 ย้อนหนึ่งหน้า แต่มากกว่าหน้าสุดท้ายของเนื้อหา
        self.assertIsNone(checker.back_matter_restart(seq, [("รายการอ้างอิง", 15), ("ภาคผนวก", 16)]))

    def test_the_last_page_if_counted_continuously(self):
        seq = _seq([1, 2, 3, 4, 5, 1, 2, 3, 4])
        found = checker.back_matter_restart(seq, [("รายการอ้างอิง", 15)])
        self.assertEqual(checker.continuous_last_page(seq, found), 9)
        # หน้าว่างจริงไม่นับ (แบบเดียวกับความต่อเนื่องของเลขหน้า)
        seq = [(10, 1), (11, 2), (13, 1), (14, 2)]
        found = checker.back_matter_restart(seq, [("รายการอ้างอิง", 13)], ignore={12})
        self.assertEqual(found["want"], 3)
        self.assertEqual(checker.continuous_last_page(seq, found, ignore={12}), 4)


class Catalog(unittest.TestCase):
    def test_the_rule_is_in_the_catalog_and_red(self):
        rule = RULE_CATALOG[RESTART]
        for key in ("title", "title_en", "checks", "checks_en", "basis", "references"):
            self.assertTrue(rule.get(key), key)
        self.assertEqual(checker.rule_zone(RESTART, "RED"), "RED")

    def test_the_issue_goes_to_the_end_matter_group_and_columns(self):
        issue = {"zone": "RED", "part": "end_matter", "rule_id": RESTART,
                 "location": "รายการอ้างอิง (หน้า 1 ถึง 4)",
                 "found": "เลขหน้าของรายการอ้างอิงเริ่มที่ 1 ใหม่ หลังหน้า 5 ซึ่งเป็นหน้าสุดท้ายของเนื้อหา",
                 "expected": "เลขหน้าต้องต่อเนื่องจากเนื้อหา คือเริ่มที่หน้า 6"}
        self.assertEqual(checker.summary_section(issue), "ส่วนท้ายเล่ม")
        self.assertEqual(checker.sheet_columns_of(issue), {"Reference"})
        issue = {**issue, "location": "ภาคผนวก (หน้า 1 ถึง 3)",
                 "found": "เลขหน้าของภาคผนวกเริ่มที่ 1 ใหม่ หลังหน้า 7"}
        self.assertEqual(checker.sheet_columns_of(issue), {"Appendix"})


def _book(*tails):
    """เล่มอังกฤษสมมุติ: ปก + บทที่ 1 (หน้า 1–3) + ส่วนท้ายตามที่ส่งมา (เลขหน้า, หัวข้อ)"""
    cover = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
    body = ["1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION", "2" + NEWLINE + "text", "3" + NEWLINE + "text"]
    tail = [f"{label}" + NEWLINE + (heading or "text") + NEWLINE + "text" for label, heading in tails]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_pdf_with_pages([cover] + body + tail))
        return checker.run_check(str(path), None)


def _page_items(result):
    return [(zone, i["rule_id"], i["location"], i["found"])
            for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
            if i["rule_id"] in (RESTART, SEQUENCE)]


class SyntheticBooks(unittest.TestCase):
    def test_references_restarting_at_one_is_red_and_not_yellow(self):
        result = _book(("1", "REFERENCES"), ("2", None), ("3", "BIOGRAPHY"))
        self.assertEqual(_page_items(result), [
            ("RED", RESTART, "รายการอ้างอิง (หน้า 1 ถึง 2)",
             "เลขหน้าของรายการอ้างอิงเริ่มที่ 1 ใหม่ หลังหน้า 3 ซึ่งเป็นหน้าสุดท้ายของเนื้อหา")])
        red = next(i for i in result["issues_by_zone"]["RED"] if i["rule_id"] == RESTART)
        self.assertEqual(red["expected"], "เลขหน้าต้องต่อเนื่องจากเนื้อหา คือเริ่มที่หน้า 4")
        self.assertEqual(red["fix"], "แก้เลขหน้าของส่วนท้ายทั้งหมดให้ต่อจากหน้าสุดท้ายของเนื้อหา")
        self.assertEqual(red["part"], "end_matter")
        summary = checker.plain_summary(result)
        self.assertIn("เลขหน้าของรายการอ้างอิงเริ่มที่ 1 ใหม่", summary)

    def test_continuous_end_matter_is_not_reported(self):
        self.assertEqual(_page_items(_book(("4", "REFERENCES"), ("5", None), ("6", "BIOGRAPHY"))), [])

    def test_an_appendix_restart_after_continuous_references_is_red(self):
        result = _book(("4", "REFERENCES"), ("5", None), ("1", "APPENDIX A"), ("2", None), ("3", "BIOGRAPHY"))
        self.assertEqual(_page_items(result), [
            ("RED", RESTART, "ภาคผนวก (หน้า 1 ถึง 2)", "เลขหน้าของภาคผนวกเริ่มที่ 1 ใหม่ หลังหน้า 5")])

    def test_other_jumps_stay_one_yellow_item(self):
        """จุดข้ามในเนื้อหายังเหลือง และไม่มีจุดเริ่มใหม่ปนในข้อเหลืองเมื่อมีข้อแดงแล้ว"""
        cover = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
        pages = [cover, "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION", "2" + NEWLINE + "text",
                 "4" + NEWLINE + "text", "1" + NEWLINE + "REFERENCES" + NEWLINE + "text",
                 "2" + NEWLINE + "text", "3" + NEWLINE + "BIOGRAPHY" + NEWLINE + "text"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages(pages))
            result = checker.run_check(str(path), None)
        self.assertEqual(_page_items(result), [
            ("RED", RESTART, "รายการอ้างอิง (หน้า 1 ถึง 2)",
             "เลขหน้าของรายการอ้างอิงเริ่มที่ 1 ใหม่ หลังหน้า 4 ซึ่งเป็นหน้าสุดท้ายของเนื้อหา"),
            ("YELLOW", SEQUENCE, "หน้า 4", 'เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 3 (จาก "2" ไป "4")')])

    def test_without_a_restart_the_yellow_item_is_as_before(self):
        result = _book(("5", "REFERENCES"), ("6", None), ("7", "BIOGRAPHY"))
        self.assertEqual(_page_items(result), [
            ("YELLOW", SEQUENCE, "หน้า 5", 'เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 4 (จาก "3" ไป "5")')])


class RulesPage(unittest.TestCase):
    def test_rules_page_shows_the_rule(self):
        os.environ.setdefault("MAX_UPLOAD_MB", "1")
        os.environ.setdefault("APP_PASSWORD", "test-password")
        from fastapi.testclient import TestClient
        import main
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        page = client.get("/rules").text
        self.assertIn(RESTART, page)
        self.assertIn("ส่วนท้ายเล่มเริ่มเลขหน้าใหม่", page)
        self.assertIn("End matter restarts the page numbers", page)


class AbstractPageCount(unittest.TestCase):
    def test_the_count_uses_the_continuous_last_page(self):
        self.assertEqual(checker._page_count_issue([("บทคัดย่ออังกฤษ (หน้า iv)", 58)], 48, continuous=True)[2],
                         "ระบุจำนวนหน้า 58 แต่เลขหน้าสุดท้ายถ้านับต่อเนื่องคือ 48")
        self.assertEqual(checker._page_count_issue([("ก", 58), ("ข", 57)], 48, continuous=True)[2],
                         "ระบุจำนวนหน้าไม่ตรงกัน: ก ระบุ 58 และ ข ระบุ 57 ส่วนเลขหน้าสุดท้ายถ้านับต่อเนื่องคือ 48")
        # ทางเดิมไม่เปลี่ยน
        self.assertEqual(checker._page_count_issue([("ก", 58)], 41)[2],
                         "ระบุจำนวนหน้า 58 แต่เลขหน้าสุดท้ายที่ระบบอ่านได้คือ 41")


if __name__ == "__main__":
    unittest.main()
