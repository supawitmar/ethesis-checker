"""แก้ข้อความถึงนักศึกษาก่อนบันทึก (อัปเดต 1.32) — ฝั่งเซิร์ฟเวอร์และหน้ารายงาน

กลไกการแก้บนหน้าเว็บมีเทสต์ node คุมอยู่ (tests/test_summary_edit.js) — ที่นี่คุมสิ่งที่ไปถึงชีท:
ทุกช่องยังคิดจากคำตัดสินเหมือนเดิม มีแค่เครื่องหมาย "ข้อความถูกแก้ด้วยมือ" ต่อท้ายช่องข้อความสั้นถัดจาก Other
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

    def test_only_a_real_true_counts_and_no_text_is_sent(self):
        self._seed()
        for value in ("true", 1, "yes", None, False):
            with self.subTest(value=value):
                sent, _ = self._send(summary_edited=value)
                self.assertEqual(sent["note"], "")
        sent, _ = self._send(summary_edited=True, edited_text="ข้อความที่แก้เอง", plain="ข้อความที่แก้เอง")
        self.assertNotIn("ข้อความที่แก้เอง", repr(sent))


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
        self.assertIn("ถ้าจะเอาข้อใดออก ให้กด &quot;ผ่าน&quot; ที่การ์ดของข้อนั้น — การลบในข้อความไม่เปลี่ยนผลในชีต", page)
        self.assertIn("@media print { .edit-bar { display:none !important; } }", page)
        self.assertNotIn('onchange="scheduleSummaryRefresh()"', page)       # ช่องติ๊กเช็กลิสต์ต้องผ่านตัวถามก่อนทิ้ง


if __name__ == "__main__":
    unittest.main()
