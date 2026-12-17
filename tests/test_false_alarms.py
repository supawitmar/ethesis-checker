"""ปุ่ม "ระบบตรวจผิด" บนการ์ดสีแดง (อัปเดต 1.33 — เจ้าของเลือก 17 ธ.ค. 2569 ทางเลือก ค)

การ์ดแดงที่เจ้าหน้าที่กด (false_alarms "RED:<index>") หายจาก issues_to_fix / zone_counts / ข้อความสรุป / ชีท
(ผลการพิจารณา Pass or not ช่องติ๊ก note รายละเอียด) · แดงหายหมด = คิดผลตรวจใหม่แบบ Report.verdict
· สถิติลง .data/false_alarms.jsonl ตอนบันทึกชีทสำเร็จ มีแค่วันที่ rule_id case รุ่นระบบ · หน้า /rules แสดงจำนวนครั้ง
ข้อมูลในเทสต์เป็นข้อมูลสมมุติทั้งหมด
"""
import datetime
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

# ไฟล์นี้ import main ก่อน test_web ตามลำดับตัวอักษร — ตั้งเพดานอัปโหลดแบบเดียวกับ test_web/test_release_pipeline
# (main อ่านค่าตอน import ครั้งแรก ไม่ตั้ง = test_web.test_rejects_oversized_upload ได้เพดาน 25 MB แล้วตก)
os.environ.setdefault("MAX_UPLOAD_MB", "1")
os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import checker
import false_alarm_log
import main
import rule_overrides

STAFF = ["SIGNATURE_LAYOUT_OK", "SIGNATURE_NAMES_OK", "LATE_FEE_NONE"]
FAKE_ID = "0000000 TEST/M"


def _book(orange=False, language=False, system_note=False):
    rep = checker.Report()
    rep.add("RED", "front_matter", "หน้า 1", "พบตัวอย่างหนึ่ง", "ควรเป็นตัวอย่างสอง", "แก้ให้ตรง", "FRONT.STRUCTURE")
    if language:
        rep.add("RED", "general", "ทั้งเล่ม", "เล่มเขียนภาษาหนึ่ง", "ต้องเป็นอีกภาษา", "แก้ภาษา", "FORM.BOOK_LANGUAGE")
    if system_note:
        rep.add("RED", "front_matter", "ข้อมูลอนุมัติ", "ยังไม่ได้กรอกช่องตัวอย่าง", "กรอกให้ครบ", "", "FORM.REQUIRED",
                system_note=True)
    if orange:
        rep.add("ORANGE", "front_matter", "หน้า 3", "พบตัวอย่างห้า", "ควรเป็นตัวอย่างหก", "แก้", "FRONT.STRUCTURE")
    return checker.check_result(rep)


def _red_index(report, rule_id):
    return next(i for i, it in enumerate(report["issues_by_zone"]["RED"]) if it["rule_id"] == rule_id)


class Keys(unittest.TestCase):
    def test_odd_keys_and_out_of_range_indexes_are_ignored(self):
        report = _book()
        for junk in (["RED:1"], ["RED:9"], ["ORANGE:0"], ["red:0"], ["RED:-1"], ["RED:0x"], [" RED:0"],
                     ["RED:00000"], [None], [0], "RED:0", None, [], {"RED:0": True}):
            with self.subTest(junk=junk):
                self.assertEqual(checker.zone_counts(report, false_alarms=junk)["RED"], 1)
                self.assertEqual(checker.summary_verdict(report, false_alarms=junk), "ไม่ผ่าน")

    def test_only_the_first_200_keys_are_read(self):
        report = _book()
        late = ["RED:9"] * checker.FALSE_ALARM_MAX + ["RED:0"]
        self.assertEqual(checker.zone_counts(report, false_alarms=late)["RED"], 1)
        self.assertEqual(checker.zone_counts(report, false_alarms=late[1:])["RED"], 0)

    def test_the_report_itself_is_not_changed(self):
        report = _book(orange=True)
        before = json.dumps(report, ensure_ascii=False, sort_keys=True, default=str)
        checker.sheet_row(report, false_alarms=["RED:0"])
        checker.plain_summary(report, false_alarms=["RED:0"])
        self.assertEqual(json.dumps(report, ensure_ascii=False, sort_keys=True, default=str), before)


class Summary(unittest.TestCase):
    def test_pressed_red_leaves_the_list_the_counts_and_the_text(self):
        report = _book(language=True)
        lang = _red_index(report, "FORM.BOOK_LANGUAGE")
        other = 1 - lang
        items = checker.issues_to_fix(report, false_alarms=[f"RED:{lang}"])
        self.assertEqual([it["rule_id"] for it in items], ["FRONT.STRUCTURE"])
        self.assertEqual(checker.zone_counts(report, false_alarms=[f"RED:{lang}"])["RED"], 1)
        text = checker.plain_summary(report, false_alarms=[f"RED:{lang}"])
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", text)
        self.assertNotIn("ภาษาหนึ่ง", text)
        self.assertEqual(checker.summary_verdict(report, false_alarms=[f"RED:{lang}"]), "ไม่ผ่าน")
        self.assertEqual(checker.zone_counts(report, false_alarms=[f"RED:{lang}", f"RED:{other}"])["RED"], 0)

    def test_all_red_gone_without_orange_passes(self):
        report = _book()
        self.assertEqual(checker.summary_verdict(report, false_alarms=["RED:0"]), "ผ่าน")
        self.assertTrue(checker.plain_summary(report, false_alarms=["RED:0"]).startswith("ผลการตรวจ: ผ่าน"))

    def test_all_red_gone_with_orange_waits_then_follows_the_orange_decision(self):
        report = _book(orange=True)
        self.assertEqual(checker.summary_verdict(report, false_alarms=["RED:0"]), "รอยืนยัน")
        self.assertEqual(checker.zone_counts(report, false_alarms=["RED:0"]), {"RED": 0, "ORANGE": 1, "YELLOW": 0})
        self.assertEqual(checker.summary_verdict(report, passed=["ORANGE:0"], false_alarms=["RED:0"]), "ผ่าน")
        self.assertEqual(checker.summary_verdict(report, failed=["ORANGE:0"], false_alarms=["RED:0"]), "ไม่ผ่าน")
        text = checker.plain_summary(report, false_alarms=["RED:0"])
        self.assertIn("รอยืนยัน 1 จุด", text)
        self.assertNotIn("ตัวอย่างสอง", text)

    def test_system_note_red_can_be_pressed_too(self):
        report = _book(system_note=True)
        note = next(i for i, it in enumerate(report["issues_by_zone"]["RED"]) if it.get("system_note"))
        self.assertEqual(checker.zone_counts(report)["RED"], 2)
        self.assertEqual(checker.zone_counts(report, false_alarms=[f"RED:{note}"])["RED"], 1)
        self.assertEqual(checker.summary_verdict(report, false_alarms=["RED:0", "RED:1"]), "ผ่าน")

    def test_staff_findings_stay(self):
        report = _book()
        staff = ["SIGNATURE_LAYOUT_WRONG"]
        self.assertEqual(checker.zone_counts(report, staff=staff, false_alarms=["RED:0"])["RED"], 1)
        self.assertEqual(checker.summary_verdict(report, staff=staff, false_alarms=["RED:0"]), "ไม่ผ่าน")


class Sheet(unittest.TestCase):
    def test_row_loses_the_pressed_item_everywhere(self):
        report = _book(language=True)
        lang = _red_index(report, "FORM.BOOK_LANGUAGE")
        before = checker.sheet_row(report, staff=STAFF)
        after = checker.sheet_row(report, staff=STAFF, false_alarms=[f"RED:{lang}"])
        self.assertEqual(before["note"], checker.SHEET_NOTE_LANGUAGE)
        self.assertEqual(after["note"], "")
        self.assertEqual(after["decision"], checker.SHEET_DECISION_FIX)
        self.assertNotIn("ภาษาหนึ่ง", after["details"])
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", after["details"])

    def test_all_red_gone_means_done_with_no_ticks(self):
        report = _book()
        row = checker.sheet_row(report, staff=STAFF + ["PASS_FEE_NONE"], false_alarms=["RED:0"])
        self.assertEqual((row["decision"], row["pass_or_not"], row["note"], row["details"], row["verdict"]),
                         (checker.SHEET_DECISION_DONE, 0, "", "", "ผ่าน"))
        self.assertFalse(any(row["flags"].values()))
        fee = checker.sheet_row(report, staff=STAFF + ["PASS_FEE_YES"], false_alarms=["RED:0"])
        self.assertEqual(fee["decision"], checker.SHEET_DECISION_FEE)

    def test_the_pass_fee_question_comes_back(self):
        report = _book()
        self.assertEqual([c["id"] for c in checker.sheet_staff_pending(report, staff=STAFF)], [])
        pending = checker.sheet_staff_pending(report, staff=STAFF, false_alarms=["RED:0"])
        self.assertEqual([c["id"] for c in pending], ["PASS_FEE"])
        self.assertFalse(checker.staff_blocks(report, staff=STAFF)["PASS_FEE"])
        blocks = checker.staff_blocks(report, staff=STAFF, false_alarms=["RED:0"])
        self.assertTrue(blocks["PASS_FEE"])
        # กดคำตอบไว้แล้วก็ยังเป็น "ต้องกด" (หน้าเว็บนับเฉพาะหัวข้อที่ยังไม่ได้กด)
        self.assertTrue(checker.staff_blocks(report, staff=STAFF + ["PASS_FEE_NONE"], false_alarms=["RED:0"])["PASS_FEE"])


class Endpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "false_alarms.jsonl"
        self.env = mock.patch.dict(os.environ, {"FALSE_ALARMS_PATH": str(self.log)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        with main.JOBS_LOCK:
            main.JOBS.pop("fa133", None)

    def _seed(self, report):
        with main.JOBS_LOCK:
            main.JOBS["fa133"] = {"stage": "เสร็จ", "done": True, "error": None, "report": report,
                                  "pdf_name": "book.pdf", "approved": {"student_id": FAKE_ID},
                                  "ts": time.time(), "queue_date": "2026-12-01", "checked_date": "2026-12-02"}

    def _send(self, answer=None, **body):
        sent = {}
        reply = answer or {"ok": True, "tab": "ธค69", "row": 3}
        with mock.patch.object(main, "SHEET_ENABLED", True), \
             mock.patch.object(main, "SHEET_WEBHOOK_URL", "https://script.google.com/macros/s/TEST/exec"), \
             mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "test-token"), \
             mock.patch.object(main, "_post_to_sheet", lambda payload: sent.update(payload) or reply):
            response = self.client.post("/sheet/fa133", json={"staff": STAFF, **body})
        return response, sent

    def test_summary_endpoint(self):
        self._seed(_book())
        data = self.client.post("/summary/fa133", json={"staff": STAFF, "false_alarms": ["RED:0"]}).json()
        self.assertEqual((data["verdict"], data["counts"]["RED"]), ("ผ่าน", 0))
        self.assertNotIn("ตัวอย่างสอง", data["plain"])
        self.assertEqual(data["details"], "")
        self.assertTrue(data["blocks"]["PASS_FEE"])
        for junk in ("RED:0", {"RED:0": 1}, 5, None):
            data = self.client.post("/summary/fa133", json={"staff": STAFF, "false_alarms": junk}).json()
            self.assertEqual(data["verdict"], "ไม่ผ่าน")
            self.assertFalse(data["blocks"]["PASS_FEE"])

    def test_sheet_needs_the_fee_answer_then_writes_done(self):
        report = _book()
        self._seed(report)
        response, sent = self._send(false_alarms=["RED:0"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "staff_pending")
        self.assertEqual(sent, {})
        self.assertFalse(self.log.exists())
        response, sent = self._send(false_alarms=["RED:0"], staff=STAFF + ["PASS_FEE_NONE"],
                                    summary_edited=True, summary_text="ข้อความที่แก้เอง")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((sent["decision"], sent["pass_or_not"], sent["details"]),
                         (checker.SHEET_DECISION_DONE, 0, ""))
        self.assertFalse(any(sent["flags"].values()))
        self.assertEqual(sent["note"], checker.SHEET_NOTE_EDITED)

    def test_unpressed_sheet_is_unchanged(self):
        self._seed(_book(language=True))
        _, plain = self._send()
        _, empty = self._send(false_alarms=[])
        self.assertEqual(plain, empty)
        self.assertFalse(self.log.exists())

    def test_statistics_have_no_personal_data(self):
        report = _book(language=True)
        self._seed(report)
        lang = _red_index(report, "FORM.BOOK_LANGUAGE")
        response, sent = self._send(false_alarms=[f"RED:{lang}", f"RED:{lang}", "RED:99"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sent["note"], "")
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(set(row), {"date", "rule_id", "case", "version"})
        self.assertEqual(row["rule_id"], "FORM.BOOK_LANGUAGE")
        self.assertEqual(row["date"], datetime.date.today().isoformat())
        self.assertEqual(row["version"], main.APP_RELEASE or main.APP_VERSION)
        raw = self.log.read_text(encoding="utf-8")
        for secret in ("0000000", "TEST/M", "fa133", "book.pdf", "ภาษาหนึ่ง", "หน้า 1", "ทั้งเล่ม"):
            self.assertNotIn(secret, raw)

    def test_no_statistics_when_the_sheet_fails(self):
        self._seed(_book(language=True))
        response, _ = self._send(answer={"ok": False, "error": "ไม่พบแถว", "code": "no_row"}, false_alarms=["RED:0"])
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.log.exists())

    def test_rules_page_shows_the_count(self):
        case = "FRONT.ABSTRACT#_report_missing_abstract_language.1"
        self.assertIn(case, rule_overrides.case_table())
        page = self.client.get("/rules").text
        self.assertNotIn('class="fa-count"', page)                    # ไม่มีไฟล์ = ไม่แสดง
        rows = [{"date": "2026-12-17", "rule_id": "FRONT.ABSTRACT", "case": case, "version": "1.33"}] * 2
        self.log.write_text("".join(json.dumps(r) + "\n" for r in rows) + "{เสีย\n[1,2]\n\n", encoding="utf-8")
        page = self.client.get("/rules").text
        self.assertEqual(page.count('class="fa-count"'), 1)
        self.assertIn("ระบบตรวจผิด 2 ครั้ง", page)
        self.assertIn('data-en="False alarm 2 times"', page)
        self.log.write_bytes(b"\xff\xfe\x00broken")
        self.assertEqual(self.client.get("/rules").status_code, 200)


class Log(unittest.TestCase):
    def test_case_of_a_real_red_card(self):
        rep = checker.Report()
        checker._report_missing_abstract_language(rep, False, True, th_loc="หน้า ค")
        issue = rep.zones["RED"][0]
        self.assertEqual(rule_overrides.case_of_issue(issue), "FRONT.ABSTRACT#_report_missing_abstract_language.1")
        self.assertEqual(rule_overrides.case_of_issue({**issue, "rule_case": "X#y.1"}), "X#y.1")
        for junk in ({}, {"src_line": "x", "rule_id": None}, None, "RED:0"):
            self.assertEqual(rule_overrides.case_of_issue(junk), "")

    def test_counts_skip_bad_lines_and_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "false_alarms.jsonl"
            self.assertEqual(false_alarm_log.counts(path), {})
            path.write_text('{"case": "A#f.1"}\n{"case": ""}\n{"case": 5}\nnot json\n"text"\n{"case": "A#f.1"}\n'
                            + '{"case": "B#g.2", "pad": "' + "x" * 3000 + '"}\n', encoding="utf-8")
            self.assertEqual(false_alarm_log.counts(path), {"A#f.1": 2})

    def test_record_writes_four_fields_and_survives_a_bad_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "false_alarms.jsonl"
            issue = {"rule_id": "FRONT.STRUCTURE", "found": "พบข้อความในเล่ม", "location": "หน้า 9", "src_line": 0}
            self.assertEqual(false_alarm_log.record([issue], "9.9", datetime.date(2026, 12, 17), path), 1)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                             {"date": "2026-12-17", "rule_id": "FRONT.STRUCTURE", "case": "", "version": "9.9"})
            self.assertEqual(false_alarm_log.record([], "9.9", path=path), 0)
            blocked = Path(tmp) / "file"
            blocked.write_text("", encoding="utf-8")
            self.assertEqual(false_alarm_log.record([issue], "9.9", path=blocked / "x.jsonl"), 0)

    def test_default_folder_follows_the_rule_overrides_setting(self):
        with mock.patch.dict(os.environ, {"RULE_OVERRIDES_PATH": "/scratch/rules/rule_overrides.json"}, clear=False):
            os.environ.pop("FALSE_ALARMS_PATH", None)
            self.assertEqual(false_alarm_log.log_path(), Path("/scratch/rules/false_alarms.jsonl"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FALSE_ALARMS_PATH", None)
            os.environ.pop("RULE_OVERRIDES_PATH", None)
            self.assertEqual(false_alarm_log.log_path(), false_alarm_log.DEFAULT_PATH)


class ReportPage(unittest.TestCase):
    def test_red_cards_have_the_button_and_others_do_not(self):
        client = TestClient(main.app)
        client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        report = _book(orange=True, system_note=True)
        with main.JOBS_LOCK:
            main.JOBS["fa133p"] = {"stage": "เสร็จ", "done": True, "error": None, "report": report,
                                   "pdf_name": "book.pdf", "approved": {}, "ts": time.time()}
        try:
            page = client.get("/result/fa133p").text
        finally:
            with main.JOBS_LOCK:
                main.JOBS.pop("fa133p", None)
        self.assertEqual(page.count('onclick="toggleFalseAlarm(this)"'), 2)      # แดง 2 ใบ (รวม system_note)
        self.assertEqual(page.count('class="fa-badge"'), 2)
        self.assertEqual(page.count("class=\"pf pass\" onclick=\"setPF(this,'pass')\""), 1)   # ส้มยังเป็นผ่าน/ไม่ผ่าน
        self.assertIn('data-th="ระบบตรวจผิด" data-en="False alarm"', page)
        self.assertNotIn("src_line", page)


if __name__ == "__main__":
    unittest.main()
