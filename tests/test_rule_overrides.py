"""โหมดแก้กติกา (อัปเดต 1.31) — รหัสผู้ดูแล · ไฟล์กติกาที่ลงลายเซ็น · ผลต่อการตรวจ

ทุกเทสต์ใช้รหัสผู้ดูแลสมมติและไฟล์ในโฟลเดอร์ชั่วคราว ไม่อ่าน/เขียน .data/ ของเครื่อง
"""
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import checker
import main
import rule_overrides
import rules_page

ADMIN = "admin-pass-for-tests"
COVER = "PAGE.NUMBERING#_report_cover_page_label.1"


def cover_report():
    rep = checker.Report()
    checker._report_cover_page_label(rep, "i")      # ข้อจริงใน checker.py: หน้าปกมีเลขหน้า (ค่าเริ่มต้นสีส้ม)
    return rep


class OverrideCase(unittest.TestCase):
    password = ADMIN

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "rules.json"
        env = {"ADMIN_PASSWORD": self.password} if self.password else {}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        if not self.password:
            os.environ.pop("ADMIN_PASSWORD", None)
        self.store = rule_overrides.activate(self.path)
        main._ADMIN_FAILS.update(count=0, until=0.0)

    def tearDown(self):
        rule_overrides.deactivate()
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


class DefaultsWhenNotStarted(unittest.TestCase):
    def test_tests_and_regress_use_the_defaults(self):
        """เทสต์/regress/smoke ไม่ผ่าน startup ของ uvicorn — ไม่มีไฟล์กติกาที่แก้ (ค่าเริ่มต้นเสมอ)"""
        self.assertIsNone(checker.RULE_OVERRIDES)
        self.assertIsNone(rule_overrides.current())
        self.assertIn(main._activate_rule_overrides, main.app.router.on_startup)
        self.assertEqual(cover_report().zones["ORANGE"][0]["expected"], "ต้องไม่มี")
        self.assertNotIn("rule_edited", cover_report().zones["ORANGE"][0])

    def test_no_default_admin_password_in_the_code(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ADMIN_PASSWORD", None)
            self.assertEqual(rule_overrides.admin_password(), "")
            self.assertFalse(rule_overrides.password_matches(""))


class StoreTests(OverrideCase):
    def test_colour_change_changes_the_verdict(self):
        self.assertEqual(checker.check_result(cover_report())["verdict"], "รอยืนยัน")
        self.store.set_case(COVER, {"zone": "RED"}, "หน้าปกมีเลขหน้าเป็นสีแดง")
        rep = cover_report()
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertEqual(rep.zones["RED"][0]["rule_edited"], rule_overrides.date_labels(self.store.overrides[COVER]["updated"]))
        self.assertEqual(checker.check_result(rep)["verdict"], "ไม่ผ่าน")

    def test_turning_a_case_off(self):
        self.store.set_case(COVER, {"enabled": False}, "ไม่แจ้งข้อนี้")
        self.assertEqual(sum(len(v) for v in cover_report().zones.values()), 0)
        self.assertEqual(checker.check_result(cover_report())["verdict"], "ผ่าน")

    def test_wording_goes_to_the_card_the_summary_and_english(self):
        self.store.set_case(COVER, {"wording": {"expected": {"ต้องไม่มี": {
            "th": "หน้าปกต้องไม่มีเลขหน้า", "en": "The cover page must not show a page number"}}}}, "ถ้อยคำใหม่")
        issue = cover_report().zones["ORANGE"][0]
        self.assertEqual(issue["expected"], "หน้าปกต้องไม่มีเลขหน้า")
        self.assertEqual(issue["en_overrides"], {"หน้าปกต้องไม่มีเลขหน้า": {
            "t": "The cover page must not show a page number", "v": []}})
        items = checker.issues_to_fix(checker.check_result(cover_report()), failed=["ORANGE:0"])
        self.assertIn("หน้าปกต้องไม่มีเลขหน้า", json.dumps(items, ensure_ascii=False))     # ข้อความสรุปถึงนักศึกษา

    def test_slot_values_are_carried_into_the_new_wording(self):
        """กรณีที่มีช่องตัวแปร: ค่าจากเล่มถูกถอดจากข้อความจริงแล้วใส่ในถ้อยคำใหม่ทั้งไทยและอังกฤษ"""
        table, _by_site, sites = rule_overrides.cases()
        line_of = {site: line for line, site in sites.items()}
        info = next(i for i in table.values() if i["kind"] == "issue" and i["variants"]["found"]
                    and i["variants"]["found"][0]["slots"] == 1 and len(i["variants"]["found"]) == 1
                    and i["zones"])
        variant = info["variants"]["found"][0]
        concrete = variant["key"].replace("{1}", "VALUE-77")
        self.assertTrue(variant["pattern"].match(concrete))
        self.store.set_case(info["case"], {"wording": {"found": {variant["key"]: {
            "th": "ค่าที่พบคือ {1} (แก้แล้ว)", "en": "The value found is {1} (edited)"}}}}, "ทดสอบช่องตัวแปร")
        site = info["case"].split("#", 1)[1].split("~")[0]
        result = self.store.adjust_issue(info["rule_id"], info["zones"][0], "", concrete, "", "", line_of[site])
        self.assertEqual(result[1], "ค่าที่พบคือ VALUE-77 (แก้แล้ว)")
        self.assertEqual(result[4]["en_overrides"]["ค่าที่พบคือ VALUE-77 (แก้แล้ว)"],
                         {"t": "The value found is {1} (edited)", "v": ["VALUE-77"]})

    def test_slots_must_stay_and_no_html(self):
        table = rule_overrides.case_table()
        info = next(i for i in table.values() if i["kind"] == "issue"
                    and any(v["slots"] for v in i["variants"].get("found", ())))
        variant = next(v for v in info["variants"]["found"] if v["slots"])
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ช่องตัวแปรหาย"):
            self.store.set_case(info["case"], {"wording": {"found": {variant["key"]: {
                "th": "ไม่มีช่องเลย", "en": variant["en"]}}}}, "x")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ไม่มีช่องตัวแปร"):
            self.store.set_case(info["case"], {"wording": {"found": {variant["key"]: {
                "th": variant["key"] + " {99}", "en": variant["en"]}}}}, "x")
        for bad in ("<script>alert(1)</script>", "javascript:x", "&#60;b"):
            with self.assertRaisesRegex(rule_overrides.OverrideError, "HTML"):
                self.store.set_case(COVER, {"wording": {"fix": {"ลบเลขหน้าออกจากหน้าปก": {
                    "th": bad, "en": "x"}}}}, "x")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "เหตุผล"):
            self.store.set_case(COVER, {"zone": "RED"}, "  ")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "สี"):
            self.store.set_case(COVER, {"zone": "PURPLE"}, "x")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ไม่มีกรณี"):
            self.store.set_case("NOPE#x.1", {"zone": "RED"}, "x")
        self.assertFalse(self.path.exists())          # ไม่ผ่านการตรวจ = ไม่บันทึกอะไรเลย

    def test_change_log_and_reset(self):
        self.store.set_case(COVER, {"zone": "RED"}, "เหตุผลหนึ่ง")
        self.store.set_case(COVER, {"zone": "YELLOW", "enabled": False}, "เหตุผลสอง")
        items = [(e["item"], e["before"], e["after"], e["note"]) for e in self.store.log]
        self.assertEqual(items[0], ("สี", "ค่าเริ่มต้น (ORANGE)", "RED", "เหตุผลหนึ่ง"))
        self.assertIn(("เปิด/ปิด", "เปิดการแจ้ง", "ปิดการแจ้ง", "เหตุผลสอง"), items)
        self.store.reset(COVER, "คืนค่า")
        self.assertEqual(self.store.overrides, {})
        self.assertEqual(cover_report().zones["ORANGE"][0]["expected"], "ต้องไม่มี")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ค่าเริ่มต้นอยู่แล้ว"):
            self.store.reset(COVER, "อีกครั้ง")
        self.store.set_case(COVER, {"zone": "RED"}, "x")
        self.store.reset(None, "คืนค่าทั้งหมด")
        self.assertEqual(self.store.overrides, {})
        self.assertEqual(self.store.log[-1]["note"], "คืนค่าทั้งหมด")

    def test_saved_file_is_signed_and_reloads(self):
        self.store.set_case(COVER, {"zone": "RED"}, "x")
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["format"], rule_overrides.FORMAT)
        self.assertNotIn(ADMIN, self.path.read_text(encoding="utf-8"))     # ไม่เก็บรหัสผ่านในไฟล์
        again = rule_overrides.Store(self.path)
        self.assertEqual((again.status, again.overrides[COVER]["zone"]), ("ok", "RED"))

    def test_a_file_edited_from_outside_is_not_used(self):
        self.store.set_case(COVER, {"zone": "RED"}, "x")
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        doc["body"]["overrides"][COVER]["zone"] = "YELLOW"
        self.path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.store.refresh(every=0)                       # ระบบเปิดอยู่ก็จับได้
        self.assertEqual(self.store.status, "tampered")
        self.assertEqual(cover_report().zones["ORANGE"][0]["expected"], "ต้องไม่มี")
        self.store.set_case(COVER, {"zone": "RED"}, "เริ่มใหม่")          # บันทึกใหม่ได้ ไฟล์เสียถูกเก็บแยก
        self.assertTrue(list(self.dir.glob("rules.json.invalid-*")))
        self.assertEqual(rule_overrides.Store(self.path).status, "ok")

    def test_a_changed_admin_password_falls_back_to_defaults(self):
        self.store.set_case(COVER, {"zone": "RED"}, "x")
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": "another-admin-pass"}):
            other = rule_overrides.Store(self.path)
            self.assertEqual(other.status, "tampered")
            self.assertEqual(other.overrides, {})

    def test_export_and_import(self):
        self.store.set_case(COVER, {"zone": "RED"}, "x")
        exported = json.dumps(self.store.document(), ensure_ascii=False)
        self.store.reset(None, "ล้าง")
        self.assertEqual(self.store.import_document(exported.encode("utf-8"), "นำเข้า"), 1)
        self.assertEqual(self.store.overrides[COVER]["zone"], "RED")
        broken = json.loads(exported)
        broken["body"]["overrides"][COVER]["zone"] = "YELLOW"
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ลายเซ็น"):
            self.store.import_document(json.dumps(broken), "x")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "JSON"):
            self.store.import_document(b"not json", "x")
        unknown = {"overrides": {"NOPE#x.1": {"zone": "RED"}}, "log": []}
        doc = {"format": rule_overrides.FORMAT, "version": 1, "body": unknown,
               "signature": rule_overrides.sign(unknown, ADMIN)}
        with self.assertRaisesRegex(rule_overrides.OverrideError, "ไม่มีกรณี"):
            self.store.import_document(json.dumps(doc), "x")

    def test_human_items_can_only_be_turned_off(self):
        info = next(i for i in rule_overrides.case_table().values() if i["kind"] == "human")
        with self.assertRaisesRegex(rule_overrides.OverrideError, "สี"):
            self.store.set_case(info["case"], {"zone": "RED"}, "x")
        self.store.set_case(info["case"], {"enabled": False}, "ไม่ต้องให้ตรวจข้อนี้")
        _table, _by_site, sites = rule_overrides.cases()
        line = {s: l for l, s in sites.items()}[info["case"].split("#", 1)[1].split("~")[0]]
        self.assertFalse(self.store.human_enabled(info["rule_id"], "x", "y", line))


class NoAdminPassword(OverrideCase):
    password = ""

    def test_editing_is_off_and_the_page_says_how_to_set_it(self):
        self.assertEqual(self.store.status, "no_key")
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        response = client.post("/rules/admin/login", data={"password": "anything"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("ADMIN_PASSWORD", response.json()["detail"])
        html = client.get("/rules").text
        self.assertRegex(html, r'id="admin-btn"[^>]*\s+disabled')
        with self.assertRaises(rule_overrides.OverrideError):
            self.store.set_case(COVER, {"zone": "RED"}, "x")


class AdminWebTests(OverrideCase):
    def setUp(self):
        super().setUp()
        self.client = TestClient(main.app)
        response = self.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)

    def admin_login(self, password=ADMIN):
        return self.client.post("/rules/admin/login", data={"password": password}, headers={"Accept": "application/json"})

    def test_needs_the_app_login_first(self):
        anonymous = TestClient(main.app)
        response = anonymous.post("/rules/admin/login", data={"password": ADMIN}, follow_redirects=False)
        self.assertIn(response.status_code, (303, 401))

    def test_wrong_password_then_wait(self):
        for _ in range(3):
            self.assertEqual(self.admin_login("wrong").status_code, 401)
        self.assertEqual(self.admin_login().status_code, 429)       # รหัสถูกก็ต้องรอ
        main._ADMIN_FAILS.update(until=0.0)
        self.assertEqual(self.admin_login().status_code, 200)
        self.assertEqual(main._ADMIN_FAILS["count"], 0)

    def test_edit_needs_edit_mode(self):
        body = {"case": COVER, "changes": {"zone": "RED"}, "note": "x"}
        self.assertEqual(self.client.post("/rules/admin/case", json=body).status_code, 401)
        self.assertEqual(self.client.get("/rules/admin/export").status_code, 401)
        self.admin_login()
        response = self.client.post("/rules/admin/case", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.store.overrides[COVER]["zone"], "RED")
        html = self.client.get("/rules").text
        self.assertIn(COVER, html)
        self.assertIn('"zone": "RED"', html)

    def test_edit_mode_expires(self):
        self.admin_login()
        past = int(time.time()) - 5
        self.client.cookies.set(main.RULES_ADMIN_COOKIE, f"{past}.{main._admin_signature(past)}")
        response = self.client.post("/rules/admin/case", json={"case": COVER, "changes": {"zone": "RED"}, "note": "x"})
        self.assertEqual(response.status_code, 401)
        forged = int(time.time()) + 600
        self.client.cookies.set(main.RULES_ADMIN_COOKIE, f"{forged}.{'0' * 64}")
        self.assertEqual(self.client.get("/rules/admin/export").status_code, 401)

    def test_logout_turns_edit_mode_off(self):
        self.admin_login()
        self.assertEqual(self.client.get("/rules/admin/export").status_code, 200)
        self.client.post("/rules/admin/logout")
        self.client.cookies.delete(main.RULES_ADMIN_COOKIE)
        self.assertEqual(self.client.get("/rules/admin/export").status_code, 401)

    def test_other_sites_cannot_post(self):
        self.admin_login()
        response = self.client.post("/rules/admin/case", json={"case": COVER, "changes": {"zone": "RED"}, "note": "x"},
                                    headers={"Origin": "https://evil.example"})
        self.assertEqual(response.status_code, 403)

    def test_export_then_import_with_the_admin_password(self):
        self.admin_login()
        self.client.post("/rules/admin/case", json={"case": COVER, "changes": {"zone": "RED"}, "note": "x"})
        exported = self.client.get("/rules/admin/export")
        self.assertIn("attachment", exported.headers["content-disposition"])
        self.client.post("/rules/admin/reset", json={"note": "ล้าง"})
        self.assertEqual(self.store.overrides, {})
        wrong = self.client.post("/rules/admin/import", files={"file": ("r.json", exported.content)},
                                 data={"password": "wrong", "note": "x"})
        self.assertEqual(wrong.status_code, 401)
        ok = self.client.post("/rules/admin/import", files={"file": ("r.json", exported.content)},
                              data={"password": ADMIN, "note": "จากเครื่องหลัก"})
        self.assertEqual(ok.json(), {"ok": True, "cases": 1})

    def test_report_page_carries_the_english_of_edited_wording(self):
        self.store.set_case(COVER, {"wording": {"expected": {"ต้องไม่มี": {
            "th": "หน้าปกต้องไม่มีเลขหน้า", "en": "The cover page must not show a page number"}}}}, "x")
        with main.JOBS_LOCK:
            main.JOBS["edited"] = {"stage": "เสร็จ", "done": True, "error": None,
                                   "report": checker.check_result(cover_report()),
                                   "pdf_name": "book.pdf", "approved": {}, "ts": time.time()}
        try:
            html = self.client.get("/result/edited").text
        finally:
            with main.JOBS_LOCK:
                main.JOBS.pop("edited", None)
        self.assertIn('id="en-overrides"', html)
        self.assertIn("The cover page must not show a page number", html)
        self.assertIn("กติกาข้อนี้แก้โดยเจ้าหน้าที่", html)


class CasesMatchThePage(unittest.TestCase):
    def test_every_issue_and_human_message_is_editable(self):
        data = rules_page.rules_page_data()
        editable = {m["case"] for r in data["rules"] for m in r["messages"] if m["kind"] in ("issue", "human")}
        self.assertEqual(editable, set(rule_overrides.case_table()))

    def test_default_english_keeps_the_slots(self):
        for case, info in rule_overrides.case_table().items():
            for variants in info["variants"].values():
                for v in variants:
                    rule_overrides._validate_text(v["key"], v["slots"], case)     # ค่าเริ่มต้นผ่านการตรวจของตัวเอง


if __name__ == "__main__":
    unittest.main()
