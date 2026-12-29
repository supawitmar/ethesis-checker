"""ข้อ (6) โครงการร่วม ในเช็กลิสต์ "โครงสร้างหน้าลงนาม" (อัปเดต 1.34)

ที่มา: คู่มือการจัดรูปแบบ หน้า 12 (ไทย) / หน้า 88 (อังกฤษ) ช่องหัวหน้าส่วนงานในหน้าลงนาม 2 — ถ้อยคำเจ้าของแก้เอง ตรงตัว (17 ธ.ค. 2569)
กด "โครงสร้างหน้าลงนามผิด" โดยไม่ติ๊กข้อใด (ทางเก่า = ทุกข้อ) ได้แค่ (1)-(5) · ข้อ (6) เข้าเฉพาะเมื่อติ๊กข้อ 6 เอง
"""
import os
import unittest

os.environ.setdefault("MAX_UPLOAD_MB", "1")
os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import checker
import main

TH6 = ("(6) สำหรับโครงการร่วม ช่องหัวหน้าส่วนงาน (คณบดี/ผู้อำนวยการ) ในหน้าลงนาม 2 "
       "ให้ใส่เฉพาะหัวหน้าส่วนงานที่อาจารย์ที่ปรึกษาสังกัดเพียงท่านเดียวเท่านั้น")
EN6 = ("(6) For joint programmes, the Head of the Work Unit (Dean/Director) box on signature page 2 "
       "must name only one person: the head of the unit to which the major advisor is affiliated.")
WRONG = checker.SIGNATURE_LAYOUT_WRONG
ITEM = checker.SIGNATURE_ITEM_PREFIX


def _choice():
    return checker.STAFF_CHOICE_BY_ID[WRONG][1]


def _summary(*items):
    report = checker.check_result(checker.Report())
    return checker.plain_summary(report, staff=[WRONG] + [f"{ITEM}{n}" for n in items])


class Wording(unittest.TestCase):
    def test_item_six_follows_item_five_in_both_languages(self):
        for field, six in (("text", TH6), ("text_en", EN6)):
            lines = _choice()[field].split("\n")
            self.assertIn(six, lines, field)
            at = lines.index(six)
            self.assertTrue(lines[at - 1].startswith("(5) "), field)
            # ข้อ (7) นักศึกษาอยู่ผิดช่อง ต่อท้ายตั้งแต่ 2.10 แล้วบรรทัดว่างก่อน "ดูตัวอย่าง..." (tests/test_update210.py)
            self.assertTrue(lines[at + 1].startswith("(7) "), field)
        self.assertEqual([n for n, _ in checker.signature_layout_items(_choice()["text"])], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual([n for n, _ in checker.signature_layout_items(_choice()["text_en"])], [1, 2, 3, 4, 5, 6, 7])

    def test_nothing_ticked_keeps_the_old_five_items(self):
        text = checker.signature_layout_text(_choice()["text"], set())
        self.assertIn("(5) คุณวุฒิของอาจารย์ทุกท่าน", text)
        self.assertNotIn("โครงการร่วม", text)
        self.assertNotIn("(6)", text)
        self.assertNotIn("joint programmes", checker.signature_layout_text(_choice()["text_en"], None))
        self.assertNotIn("โครงการร่วม", _summary())
        # ทางเก่าทุกตัวอักษร = ถ้อยคำเดิมก่อน 1.34 (ข้อ 1-5)
        self.assertEqual(checker.signature_layout_text(_choice()["text"], set()),
                         checker.signature_layout_text(_choice()["text"], {1, 2, 3, 4, 5}))

    def test_ticking_six_alone_gives_only_that_item_renumbered(self):
        text = _summary(6)
        self.assertIn("(1) สำหรับโครงการร่วม ช่องหัวหน้าส่วนงาน (คณบดี/ผู้อำนวยการ) ในหน้าลงนาม 2", text)
        self.assertNotIn("(2)", text)
        self.assertNotIn("คุณวุฒิสูงสุด", text)
        self.assertIn("กรุณาปรับโครงสร้างหน้าลงนามให้ตรงตาม template", text)   # ประโยคนำ / คู่มือ / ลิงก์ คงไว้
        self.assertIn("https://bit.ly/4jXLjgw", text)

    def test_ticking_six_with_others_keeps_the_order(self):
        text = checker.signature_layout_text(_choice()["text"], {6, 2})
        self.assertLess(text.index("(1) หากมีคณะกรรมการเกิน 5 ท่าน"), text.index("(2) สำหรับโครงการร่วม"))
        english = checker.signature_layout_text(_choice()["text_en"], {1, 6})
        self.assertIn("(2) For joint programmes", english)

    def test_unknown_numbers_are_still_ignored(self):
        self.assertEqual(checker.signature_layout_text(_choice()["text"], {9}),
                         checker.signature_layout_text(_choice()["text"], set()))
        self.assertEqual(checker.signature_failed_items([f"{ITEM}6", f"{ITEM}x", "OTHER_6"]), {6})

    def test_the_counts_follow_the_ticks(self):
        report = checker.check_result(checker.Report())
        for staff in ([WRONG], [WRONG, f"{ITEM}6"]):
            self.assertEqual(checker.zone_counts(report, staff=staff)["RED"], 1)
            self.assertEqual(checker.summary_verdict(report, staff=staff), "ไม่ผ่าน")


class Pages(unittest.TestCase):
    def test_rules_page_shows_item_six(self):
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        page = client.get("/rules").text
        self.assertIn(TH6, page)
        self.assertIn(EN6, page)


if __name__ == "__main__":
    unittest.main()
