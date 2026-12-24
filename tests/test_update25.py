"""อัปเดต 2.5 — ด่านรหัสผู้ดูแลแบบล็อกเดียว (แนวเดียวกับหน้าเข้าสู่ระบบ) และปิดคำเตือน FontBBox ของ pdfminer ข้อเดียว

รหัสผู้ดูแล/รหัสผ่านในเทสต์เป็นค่าสมมติทั้งหมด · ไฟล์กติกาอยู่ในโฟลเดอร์ชั่วคราว ไม่แตะ .data/ ของเครื่อง
(การส่งเลขรุ่นลงชีทอยู่ใน tests/test_web.py · สคริปต์ในชีทอยู่ใน tests/test_sheet_webhook.js)
"""
import logging
import os
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "made-up-app-password")

from fastapi.testclient import TestClient

import main
import rule_overrides

ADMIN = "made-up-admin-pass-25"


class Update25AdminLock(unittest.TestCase):
    """ผิด 3 ครั้ง = รอ 30 วินาที แล้วเท่าตัว สูงสุด 15 นาที (เท่าเดิม) · นับครบแม้ยิงพร้อมกัน · ถูก = นับใหม่"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ADMIN})
        env.start()
        self.addCleanup(env.stop)
        rule_overrides.activate(self.dir / "rules.json")
        self.addCleanup(rule_overrides.deactivate)
        main._ADMIN_FAILS.update(count=0, until=0.0)
        self.addCleanup(main._ADMIN_FAILS.update, count=0, until=0.0)

    def test_the_waits_are_the_same_as_before(self):
        t = 1000.0
        for _ in range(2):
            self.assertEqual((False, 0), main.admin_attempt("made-up-wrong", now=t))
        self.assertEqual((False, 0), main.admin_attempt("made-up-wrong", now=t))   # ครั้งที่ 3 ยังตอบว่าผิด
        self.assertEqual((False, 31), main.admin_attempt(ADMIN, now=t))           # ระหว่างรอ รหัสถูกก็ไม่เทียบ
        waits = []
        for _ in range(7):
            t += 2000
            main.admin_attempt("made-up-wrong", now=t)
            waits.append(main.admin_attempt("made-up-wrong", now=t)[1] - 1)
        self.assertEqual([60, 120, 240, 480, 900, 900, 900], waits)
        t += 1000
        self.assertEqual((True, 0), main.admin_attempt(ADMIN, now=t))
        self.assertEqual({"count": 0, "until": 0.0}, main._ADMIN_FAILS)

    def test_concurrent_wrong_passwords_are_all_counted(self):
        """ของเดิม: ดูการรอ → หน่วง 0.5 วินาที → ค่อยนับ — ยิงพร้อมกัน 10 ครั้งได้ 401 ทั้ง 10 ไม่มีครั้งไหนต้องรอ"""
        client = TestClient(main.app)
        login = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        self.assertEqual(303, login.status_code)

        def wrong(_):
            return client.post("/rules/admin/login", data={"password": "made-up-wrong"},
                               headers={"Accept": "application/json"}).status_code

        with ThreadPoolExecutor(max_workers=10) as pool:
            codes = sorted(pool.map(wrong, range(10)))
        self.assertEqual([401] * 3 + [429] * 7, codes)
        self.assertEqual(3, main._ADMIN_FAILS["count"])

    def test_the_messages_are_the_same_as_before(self):
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        for _ in range(3):
            wrong = client.post("/rules/admin/login", data={"password": "made-up-wrong"})
        self.assertEqual("รหัสผู้ดูแลไม่ถูกต้อง", wrong.json()["detail"])
        blocked = client.post("/rules/admin/login", data={"password": ADMIN})
        self.assertEqual(429, blocked.status_code)
        self.assertRegex(blocked.json()["detail"], r"^ใส่รหัสผิดหลายครั้ง กรุณารอ \d+ วินาที$")
        main._ADMIN_FAILS.update(until=0.0)
        self.assertEqual(200, client.post("/rules/admin/login", data={"password": ADMIN}).status_code)

    def test_the_import_uses_the_same_lock(self):
        import inspect
        self.assertIn("admin_attempt(", inspect.getsource(main._check_admin_password))
        self.assertIn("_check_admin_password(", inspect.getsource(main.rules_admin_import))


class Update25QuietFontBBox(unittest.TestCase):
    """คำเตือน "Could not get FontBBox…" ของ pdfminer ไม่ลง log อีก — คำเตือนอื่นยังขึ้นตามเดิม"""

    def test_only_that_one_warning_is_silenced(self):
        log = logging.getLogger("pdfminer.pdffont")
        with self.assertLogs("pdfminer.pdffont", "WARNING") as seen:
            log.warning("Could not get FontBBox from font descriptor because %r cannot be parsed as 4 floats", None)
            log.warning("made-up other pdfminer warning %s", 1)
        self.assertEqual(["WARNING:pdfminer.pdffont:made-up other pdfminer warning 1"], seen.output)

    def test_the_real_pdfminer_call_is_quiet(self):
        from pdfminer import pdffont
        parse = getattr(getattr(pdffont, "PDFFont", None), "_parse_bbox", None)
        if parse is None:
            self.skipTest("pdfminer รุ่นนี้ไม่มีคำเตือนนี้")
        with self.assertNoLogs("pdfminer.pdffont", "WARNING"):
            self.assertEqual((0.0, 0.0, 0.0, 0.0), parse({"FontBBox": None}))


if __name__ == "__main__":
    unittest.main()
