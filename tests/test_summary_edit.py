"""แก้ข้อความถึงนักศึกษาก่อนบันทึก (อัปเดต 1.32) — ฝั่งเซิร์ฟเวอร์และหน้ารายงาน

กลไกการแก้บนหน้าเว็บมีเทสต์ node คุมอยู่ (tests/test_summary_edit.js) — ที่นี่คุมสิ่งที่ไปถึงชีท:
เครื่องหมาย "ข้อความถูกแก้ด้วยมือ" ต่อท้ายช่องข้อความสั้นถัดจาก Other · ตั้งแต่ 1.32.1 ช่องรายละเอียดได้ข้อความที่แก้
(เจ้าของ 17 ธ.ค. 2569) · ผลการพิจารณา / Pass or not / ช่องติ๊ก ยังคิดจากคำตัดสิน
"""
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import checker
import main

STAFF = ["SIGNATURE_LAYOUT_OK", "SIGNATURE_NAMES_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"]


class SheetMarker(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.pop("edit132", None)

    def _seed(self, language=False):
        rep = checker.Report()
        rep.add("RED", "front_matter", "หน้า 1", "พบตัวอย่างหนึ่ง", "ควรเป็นตัวอย่างสอง", "แก้ให้ตรง", "FRONT.STRUCTURE")
        if language:
            rep.add("RED", "general", "ทั้งเล่ม", "เล่มเขียนภาษาหนึ่ง", "ต้องเป็นอีกภาษา", "แก้ภาษา", "FORM.BOOK_LANGUAGE")
        with main.JOBS_LOCK:
            main.JOBS["edit132"] = {"stage": "เสร็จ", "done": True, "error": None,
                                    "report": checker.check_result(rep), "pdf_name": "book.pdf",
                                    "approved": {"student_id": "0000000 TEST/M"}, "ts": time.time(),
                                    "queue_date": "2026-12-01", "checked_date": "2026-12-02"}
        return "edit132"

    def _send(self, **extra):
        sent = {}
        with mock.patch.object(main, "SHEET_ENABLED", True), \
             mock.patch.object(main, "SHEET_WEBHOOK_URL", "https://script.google.com/macros/s/TEST/exec"), \
             mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "test-token"), \
             mock.patch.object(main, "_post_to_sheet",
                               lambda body: sent.update(body) or {"ok": True, "tab": "ธค69", "row": 3}):
            response = self.client.post("/sheet/edit132", json={"staff": STAFF, **extra})
        self.assertEqual(response.status_code, 200, response.text)
        return sent, response.json()

    def test_marker_added_and_everything_else_unchanged(self):
        self._seed()
        plain, _ = self._send()
        edited, answer = self._send(summary_edited=True)
        self.assertEqual(plain["note"], "")
        self.assertEqual(edited["note"], checker.SHEET_NOTE_EDITED)
        self.assertEqual(answer["note"], checker.SHEET_NOTE_EDITED)
        for key in plain:
            if key != "note":
                self.assertEqual(edited[key], plain[key], key)      # สถิติไม่เพี้ยน · details ยังเป็นข้อความจากระบบ

    def test_marker_joins_an_existing_note(self):
        self._seed(language=True)
        edited, _ = self._send(summary_edited=True)
        self.assertEqual(edited["note"], checker.SHEET_NOTE_LANGUAGE + " / " + checker.SHEET_NOTE_EDITED)

    def test_only_a_real_true_counts(self):
        self._seed()
        plain, _ = self._send()
        for value in ("true", 1, "yes", None, False):
            with self.subTest(value=value):
                sent, _ = self._send(summary_edited=value, summary_text="ข้อความที่แก้เอง")
                self.assertEqual(sent["note"], "")
                self.assertEqual(sent["details"], plain["details"])     # ไม่ใช้ข้อความที่ส่งมา
        sent, _ = self._send(summary_edited=True, edited_text="ข้อความที่แก้เอง", plain="ข้อความที่แก้เอง")
        self.assertNotIn("ข้อความที่แก้เอง", repr(sent))                 # ใช้ช่อง summary_text เท่านั้น

    # ---- อัปเดต 1.32.1: ช่องรายละเอียด = ข้อความที่แสดงในกล่องสรุป ----
    def test_unedited_details_are_unchanged(self):
        """ไม่แก้ = ช่องรายละเอียดเหมือนก่อน 1.32.1 ทุกตัวอักษร (คิดจากคำตัดสิน)"""
        self._seed()
        sent, _ = self._send()
        report = main.JOBS["edit132"]["report"]
        self.assertEqual(sent["details"], checker.sheet_row(report, [], [], STAFF)["details"])
        self.assertTrue(sent["details"].startswith("กรุณาแก้ไขทั้งหมด 1 จุด"))

    def test_edited_text_goes_to_details(self):
        self._seed()
        plain, _ = self._send()
        text = "กรุณาแก้ไขทั้งหมด 1 จุด ดังต่อไปนี้\n\nส่วนนำ\n1. หน้า 1 (เจ้าหน้าที่แก้ถ้อยคำ)"
        edited, answer = self._send(summary_edited=True, summary_text=text)
        self.assertEqual(edited["details"], text)
        self.assertEqual(edited["note"], checker.SHEET_NOTE_EDITED)
        for key in plain:
            if key not in ("note", "details"):
                self.assertEqual(edited[key], plain[key], key)          # ผลการพิจารณา / Pass or not / ช่องติ๊ก เท่าเดิม

    def test_edited_text_is_cleaned_and_capped(self):
        self._seed()
        sent, _ = self._send(summary_edited=True,
                             summary_text="  ข้อหนึ่ง\r\nข้อ\x00สอง\tสาม\x1b\x85\rสี่\x7f  ")
        self.assertEqual(sent["details"], "ข้อหนึ่ง\nข้อสองสาม\nสี่")
        sent, _ = self._send(summary_edited=True, summary_text="ก" * 25000)
        self.assertEqual(len(sent["details"]), main.SHEET_EDITED_MAX)
        sent, _ = self._send(summary_edited=True, summary_text="=SUM(A1)\n- ข้อ")
        self.assertEqual(sent["details"], "=SUM(A1)\n- ข้อ")      # สคริปต์ในชีทเติม ' นำหน้าเอง (asText_)

    def test_empty_or_wrong_type_falls_back_to_the_system_text(self):
        self._seed()
        plain, _ = self._send()
        for value in ("", "  \x00\x07 ", None, 5, ["ข้อ"], {"th": "ข้อ"}):
            with self.subTest(value=value):
                sent, _ = self._send(summary_edited=True, summary_text=value)
                self.assertEqual(sent["details"], plain["details"])

    def test_books_that_pass_keep_details_empty(self):
        """ช่องรายละเอียดเขียนเฉพาะเล่มส่งกลับแก้ไข (เดิม) — ข้อความที่แก้ของเล่มผ่านไม่ลงช่องนี้"""
        with main.JOBS_LOCK:
            main.JOBS["edit132"] = {"stage": "เสร็จ", "done": True, "error": None,
                                    "report": checker.check_result(checker.Report()), "pdf_name": "book.pdf",
                                    "approved": {"student_id": "0000000 TEST/M"}, "ts": time.time(),
                                    "queue_date": "2026-12-01", "checked_date": "2026-12-02"}
        sent, _ = self._send(summary_edited=True, summary_text="ข้อความที่แก้ของเล่มผ่าน")
        self.assertEqual(sent["details"], "")
        self.assertEqual(sent["note"], checker.SHEET_NOTE_EDITED)

    def test_english_page_without_edits_keeps_the_old_path(self):
        self._seed()
        sent, _ = self._send(lang="en", details_en="Please fix all 1 item(s) as follows\n\nFront matter\n1. Page 1")
        self.assertEqual(sent["details"], "Please fix all 1 item(s) as follows\n\nFront matter\n1. Page 1")


class ReportPage(unittest.TestCase):
    def test_edit_controls_on_the_report(self):
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        rep = checker.Report()
        rep.add("ORANGE", "front_matter", "หน้า 2", "พบตัวอย่างสาม", "ควรเป็นตัวอย่างสี่", "แก้", "FRONT.STRUCTURE")
        with main.JOBS_LOCK:
            main.JOBS["edit132p"] = {"stage": "เสร็จ", "done": True, "error": None, "report": checker.check_result(rep),
                                     "pdf_name": "book.pdf", "approved": {}, "ts": time.time()}
        try:
            page = client.get("/result/edit132p").text
        finally:
            with main.JOBS_LOCK:
                main.JOBS.pop("edit132p", None)
        self.assertIn('id="edit-btn" aria-disabled="true"', page)          # ปิดไว้จนกว่าจะตัดสินครบ
        self.assertIn('maxlength="20000"', page)
        self.assertIn('readonly maxlength="20000" oninput="summaryTyped(this)"', page)
        self.assertIn("ข้อความถูกแก้ด้วยมือ", page)
        self.assertIn("คืนข้อความจากระบบ", page)
        self.assertIn("ข้อความที่แก้จะลงชีตช่องรายละเอียดตามที่เห็น แต่ผลการพิจารณาและช่องติ๊กยังตามการกดบนการ์ด"
                      " — ถ้าจะเอาข้อใดออก ให้กด &quot;ผ่าน&quot; ที่การ์ดส้ม/เหลือง หรือ &quot;ระบบตรวจผิด&quot; ที่การ์ดแดง",
                      page)                                                  # อัปเดต 1.33
        self.assertIn("@media print { .edit-bar { display:none !important; } }", page)
        self.assertNotIn('onchange="scheduleSummaryRefresh()"', page)       # ช่องติ๊กเช็กลิสต์ต้องผ่านตัวถามก่อนทิ้ง


if __name__ == "__main__":
    unittest.main()
