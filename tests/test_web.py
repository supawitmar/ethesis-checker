import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import inspect
import time
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("MAX_UPLOAD_MB", "1")
os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import main
import thai_words


FORM = {
    "doc_type": "THESIS",
    "format": "1",
    "program_language": "international",
    "chapters_mode": "strict",
    "title_en": "TEST TITLE",
    "student_name": "TEST STUDENT",
    "student_id": "6000000 TEST/M",
    "degree_cover_en": "MASTER OF ENGINEERING",
    "degree_sig_en": "Master of Engineering",
    "degree_abbr_en": "M.Eng.",
    "exam_date": "17 July 2026",
    "year": "2026",
    "queue_date": "2026-09-20",
    "checked_date": "2026-09-24",
    # อัปเดต 1.4: วันที่ส่งเข้าระบบใช้คิดค่าปรับ (บังคับกรอก)
    "submitted_date": "2026-08-01",
}


PRECHECK_ALL_PASS = {
    "sections_ok": ["advisory", "exam", "program_head", "faculty_head"],
    "items": {str(n): "pass" for n in range(1, 7)},     # (6) โครงการร่วม ตั้งแต่ 1.34
}


def turnitin_file(percent=13):
    """ไฟล์ Turnitin ปลอมที่มีบรรทัด Overall Similarity ให้ระบบอ่าน (บังคับแนบทุกเล่มตั้งแต่ 1.4)"""
    return {"turnitin": ("turnitin.pdf", make_pdf(f"{percent}% Overall Similarity"), "application/pdf")}


def make_pdf(text="Hello PDF"):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(pdf)


class StaffButtonsReachTheSummaryEndpoint(unittest.TestCase):
    """ปุ่ม "โครงสร้างหน้าลงนามผิด" บนหน้ารายงานต้องไปถึงข้อความสรุปจริง

    หน้าเว็บส่ง POST /summary/<job> พร้อม id ของจุดที่เจ้าหน้าที่กด แล้วเอาข้อความ
    ที่ได้กลับมาใส่กล่องคัดลอก ถ้าปลายทางไม่อ่านคีย์ staff ปุ่มจะกดได้แต่ไม่มีอะไร
    เกิดขึ้น ซึ่งเป็นอาการที่มองไม่ออกจากหน้าจอจนกว่าจะอ่านข้อความที่คัดลอกมาทั้งก้อน
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        response = cls.client.post(
            "/login",
            data={"password": "test-password", "next": "/"},
            follow_redirects=False,
        )
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.clear()

    def _seed_clean_report(self):
        """เล่มที่ระบบไม่พบจุดผิดเลย — กรณีที่ปุ่มนี้ต้องทำงานให้ได้แน่ ๆ"""
        import checker
        with main.JOBS_LOCK:
            main.JOBS["demo"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(checker.Report()),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        return "demo"

    def _summary(self, **payload):
        job = self._seed_clean_report()
        response = self.client.post(f"/summary/{job}", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["plain"]

    def test_pressing_nothing_leaves_the_summary_alone(self):
        """เล่มที่ผ่านแต่ยังไม่กด ได้แค่บรรทัดผลตรวจ ขั้นตอนถัดไปผูกกับการกดปุ่ม"""
        text = self._summary(failed=[], passed=[])
        self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text)
        self.assertNotIn("ขั้นตอนถัดไป", text)

    def test_pressing_the_button_adds_the_wording(self):
        import checker
        text = self._summary(failed=[], passed=[], staff=["SIGNATURE_LAYOUT_WRONG"])
        wording = checker.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]["text"]
        # ไม่ติ๊กข้อใด = ข้อ (1)-(5) — ข้อ (6) โครงการร่วมเข้าเฉพาะเมื่อติ๊กเอง (1.34)
        wording = checker.signature_layout_text(wording, set())
        self.assertNotIn("โครงการร่วม", text)
        for line in wording.split(chr(10)):
            if line.strip():
                self.assertIn(line.strip(), text)
        # เล่มที่ต้องแก้ขึ้นต้นด้วย "กรุณาแก้ไข" เลย ไม่มี "ผลการตรวจ: ไม่ผ่าน" (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
        self.assertTrue(text.startswith("กรุณาแก้ไขทั้งหมด 1 จุด"), text[:40])
        self.assertNotIn("ผลการตรวจ", text)

    def test_the_fee_answer_is_appended_without_being_counted(self):
        """เล่มนี้ไม่มีจุดต้องแก้ ถ้อยคำที่ต่อท้ายจึงเป็นชุด "เสร็จสิ้นแล้ว"
        ไม่ใช่ชุด "แก้แล้วส่งกลับ" — และยังไม่ถูกนับเป็นจุดที่ต้องแก้เหมือนเดิม
        """
        text = self._summary(failed=[], passed=[], staff=["PASS_FEE_NONE"])
        # ถ้อยคำชุดผ่านบอกเองว่าเสร็จสิ้นและยังมีขั้นตอนต่อ จึงไม่มีบรรทัด
        # "ไม่พบจุดที่ต้องแก้ไข" ซ้ำอีก
        self.assertNotIn("ไม่พบจุดที่ต้องแก้ไข", text)
        self.assertIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", text)
        self.assertNotIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", text)
        self.assertIn("https://shorturl.at/iYXLw", text)
        self.assertTrue(text.rstrip().endswith("supawit.mar@mahidol.ac.th"))

    def test_the_endpoint_returns_the_verdict_its_own_text_says(self):
        """หน้ารายงานใช้ค่า verdict นี้เลือกหัวข้อค่าปรับที่จะโชว์

        ถ้าสองค่าหลุดจากกัน เจ้าหน้าที่จะเห็นหัวข้อที่กดแล้วฝั่งเซิร์ฟเวอร์ทิ้งทุกครั้ง
        """
        job = self._seed_clean_report()
        for staff in ([], ["PASS_FEE_NONE"], ["SIGNATURE_LAYOUT_WRONG"]):
            response = self.client.post(f"/summary/{job}",
                                        json={"failed": [], "passed": [],
                                              "staff": staff})
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            first = body["plain"].split(chr(10))[0]
            # เล่มที่ไม่ผ่านไม่มีบรรทัดผลตรวจ ขึ้นต้นด้วย "กรุณาแก้ไข" แทน (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
            if body["verdict"] == "ไม่ผ่าน":
                self.assertTrue(first.startswith("กรุณาแก้ไขทั้งหมด "), staff)
            else:
                self.assertEqual(first, "ผลการตรวจ: " + body["verdict"], staff)

    REPORT_VERDICT_RUNNER = r"""
const source = require('fs').readFileSync(0, 'utf8');
const cases = JSON.parse(process.argv[1]);
console.log(JSON.stringify(cases.map(function (text) {
  return new Function('PLAIN_TEXT', source + '\nreturn REPORT_VERDICT;')(text);
})));
"""

    @unittest.skipUnless(shutil.which("node"), "ไม่มี node ในเครื่องนี้")
    def test_the_page_reads_the_verdict_the_server_meant(self):
        """สคริปต์จริงของหน้ารายงาน อ่านข้อความสรุปจริงจากเซิร์ฟเวอร์ ต้องได้ผลตรวจตรงกัน

        หน้ารายงานเลือกหัวข้อค่าปรับตอนเปิดหน้าจากผลตรวจที่อ่านจากข้อความสรุป
        (REPORT_VERDICT) เล่มที่ไม่ผ่านไม่มีบรรทัด "ผลการตรวจ: ไม่ผ่าน" แล้ว (เจ้าหน้าที่สั่ง
        7 ต.ค. 2569) ถ้าสคริปต์อ่านไม่ออก หัวข้อค่าปรับของเล่มผ่านจะโชว์ปนกับของเล่มไม่ผ่าน
        — ใช้ข้อความที่เซิร์ฟเวอร์สร้างจริง ไม่ใช่ข้อความที่พิมพ์เองในเทสต์
        """
        import checker
        html = (Path(__file__).resolve().parents[1] / "templates" / "report.html").read_text(
            encoding="utf-8")
        start = html.index("var REPORT_VERDICT")
        block = html[start:html.index("})();", start) + len("})();")]
        pending = checker.Report()
        pending.add("ORANGE", "front_matter", "หน้าปก", "อ่านไม่ออก", "ตรวจเอง", "", "FORMAT.BOLD")
        with main.JOBS_LOCK:
            main.JOBS["pending"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(pending),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        clean = self._seed_clean_report()
        texts, wanted = [], []
        for job, staff in ((clean, []), (clean, ["PASS_FEE_NONE"]),
                           (clean, ["SIGNATURE_LAYOUT_WRONG", "LATE_FEE_NONE"]),
                           ("pending", [])):
            body = self.client.post(f"/summary/{job}", json={"staff": staff}).json()
            texts.append(body["plain"])
            wanted.append(body["verdict"])
        # ครบทั้งสามผลตรวจ ไม่งั้นเทสต์นี้ไม่ได้คุมแบบที่ไม่มีบรรทัดผลตรวจ
        self.assertEqual(set(wanted), {"ผ่าน", "ไม่ผ่าน", "รอยืนยัน"})
        run = subprocess.run(["node", "-e", self.REPORT_VERDICT_RUNNER, json.dumps(texts)],
                             input=block, capture_output=True, text=True, encoding="utf-8",
                             timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), wanted)

    def test_the_card_shows_the_steps_the_student_must_take_outside_the_book(self):
        """ขั้นตอนขอคงโครงบท (notice) ต้องขึ้นบนการ์ดด้วย แยกทีละบรรทัด

        ที่ต้องแยกบรรทัด เพราะตัวแปลอังกฤษเทียบ "ทั้งบรรทัด" กับกฎ ถ้ายัดหลายบรรทัด
        ไว้ในก้อนเดียว จะไม่มีกฎไหนตรงทั้งก้อน แล้วตกไปใช้การแทนที่แบบเศษคำซึ่งเพี้ยน
        """
        import checker
        rep = checker.Report()
        rep.add("RED", "body", "ทั้งเล่ม",
                checker.chapter_count_found(5, 6, 6),
                checker.chapter_count_expected(5, checker.CANONICAL_OPT1, False),
                "ปรับโครงบทตามประกาศ", "BODY.OPTION1",
                notice=checker.CHAPTER_COUNT_NOTICE)
        with main.JOBS_LOCK:
            main.JOBS["notice"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "roman"}),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        html = self.client.get("/result/notice").text
        self.assertIn("ต้องดำเนินการเพิ่มเติม:", html)
        for line in checker.CHAPTER_COUNT_NOTICE.split(chr(10)):
            self.assertIn('<div class="tr-dyn">' + line + "</div>", html)
        self.assertIn("ยังไม่มีบทที่ 6", html)

    def test_the_report_page_marks_which_verdict_each_topic_needs(self):
        """หน้ารายงานซ่อนหัวข้อจาก data-applies ถ้า attribute นี้ไม่ถูกฝังมา
        สคริปต์จะปล่อยผ่านทุกหัวข้อ แล้วหัวข้อค่าปรับสองอันจะโชว์พร้อมกัน
        """
        job = self._seed_clean_report()
        html = self.client.get(f"/result/{job}").text
        self.assertIn('data-applies="pass"', html)
        self.assertIn('data-applies="not_pass"', html)
        # หัวข้อที่ใช้ได้ทุกผลตรวจต้องได้ค่าว่าง ไม่ใช่คำว่า Undefined จาก Jinja
        self.assertIn('data-applies=""', html)
        self.assertNotIn("data-applies=\"Undefined", html)

    def test_the_endpoint_hands_back_the_three_numbers(self):
        """หน้ารายงานเขียนตัวเลขสามกล่องจากค่านี้ ไม่ได้นับเอง

        ถ้าปลายทางไม่ส่ง counts มา ตัวเลขจะค้างที่ค่าตอนโหลดหน้าโดยไม่มีอะไรบอก
        ทั้งที่เจ้าหน้าที่กดไปแล้ว
        """
        job = self._seed_clean_report()
        body = self.client.post(f"/summary/{job}",
                                json={"failed": [], "passed": [],
                                      "staff": ["SIGNATURE_LAYOUT_WRONG"]}).json()
        self.assertEqual(body["counts"], {"RED": 1, "ORANGE": 0, "YELLOW": 0})

    def test_the_report_page_can_find_the_three_numbers_to_rewrite(self):
        """สคริปต์หาช่องตัวเลขด้วย id ถ้า id หาย ปุ่มจะกดได้แต่ตัวเลขไม่ขยับ"""
        job = self._seed_clean_report()
        html = self.client.get(f"/result/{job}").text
        for box in ("stat-red", "stat-orange", "stat-yellow"):
            self.assertIn(f'<b id="{box}">', html)
        self.assertIn("renderZoneCounts(data.counts)", html)

    def test_the_page_sends_accepted_notices_too(self):
        """ปุ่ม ✓ ของข้อสังเกตเคยไม่ถูกส่งไปเลย กดแล้วไม่มีอะไรเกิดขึ้นสักอย่าง

        เซิร์ฟเวอร์รองรับคีย์ YELLOW:n ในช่อง passed อยู่แล้ว (ตัวเลขกล่องข้อสังเกต
        ลดลง) ที่ขาดคือหน้าเว็บไม่เคยเก็บมาส่ง เพราะตัวเลือกจำกัดไว้แค่สีส้ม
        """
        job = self._seed_clean_report()
        html = self.client.get(f"/result/{job}").text
        block = html.split("function collectPassed()", 1)[1][:400]
        self.assertIn('[data-zone="YELLOW"]', block)
        self.assertIn('[data-zone="ORANGE"]', block)
        # ห้ามฝังชื่อโซนไว้ตายตัว ไม่งั้นคีย์ของสีเหลืองจะถูกส่งเป็น ORANGE:n
        self.assertNotIn("'ORANGE:' +", block)

    def test_the_purple_list_has_no_pass_fail_buttons(self):
        """เจ้าหน้าที่สั่งเอาออก (ก.ย. 2569) — ปุ่ม ✗ ของการ์ดสีม่วงเคยกดได้แต่ไม่ส่ง
        อะไรไปเลย เพราะ setPF เรียกอัปเดตสรุปเฉพาะการ์ด .issue กับ .sf

        ปุ่มของข้อสีส้ม/เหลืองและของหัวข้อที่เจ้าหน้าที่ตัดสินเองต้องอยู่ครบเหมือนเดิม
        การกด "ไม่ผ่าน" ตรงนั้นมีค่าเท่าสีแดง จะเอาออกไม่ได้
        """
        import checker
        rep = checker.Report()
        rep.add_human("หน้าลงนาม 1 (หน้า i)", "โปรดทานรายชื่อกรรมการเอง")
        with main.JOBS_LOCK:
            main.JOBS["purple"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        html = self.client.get("/result/purple").text
        # ต้องมีการ์ดสีม่วงจริง ไม่งั้นเทสต์ผ่านลอย ๆ โดยไม่ได้ตรวจอะไรเลย
        self.assertIn('<div class="hc">', html)
        # ตัดแค่ตัวการ์ด — ถ้าปล่อยยาวจะไปเจอ setPF ในสคริปต์ท้ายหน้าแล้วตกทุกครั้ง
        card = html.split('<div class="hc">', 1)[1].split('note-view', 1)[0]
        self.assertNotIn("setPF", card)
        # การ์ดของหัวข้อที่เจ้าหน้าที่ตัดสินเองยังต้องมีปุ่มอยู่
        self.assertIn('<div class="hc sf"', html)
        # ตัดถึงการ์ดถัดไป ไม่ตัดตามจำนวนตัวอักษร — ถ้อยคำของการ์ดยาวขึ้นได้ (อัปเดต 1.24.1)
        self.assertIn("setPF", html.split('<div class="hc sf"', 1)[1].split('<div class="hc', 1)[0])

    def test_a_junk_value_from_the_page_is_ignored(self):
        text = self._summary(failed=[], passed=[], staff=["nope", 1, None])
        self.assertTrue(text.startswith("ผลการตรวจ: ผ่าน"), text[:40])
        self.assertNotIn("ค่าปรับ", text)


class TheResultStaysUsableForAWholeWorkingDay(unittest.TestCase):
    """ปุ่มเจ้าหน้าที่ต้องยังกดได้หลังเปิดรายงานค้างไว้นาน และหลังตรวจเล่มถัดไป

    เจ้าหน้าที่แจ้ง (ก.ย. 2569) ว่ากดปุ่ม "โครงสร้างหน้าลงนาม" กับ "ค่าปรับ" ไม่ได้
    แล้วได้ข้อความ "อัปเดตข้อความสรุปไม่สำเร็จ ... กรุณากดปุ่มนั้นซ้ำอีกครั้ง"
    ต้นเหตุคือ JOB_TTL 30 นาที บวกกับการล้างของเก่าตอนเริ่มตรวจเล่มถัดไป — ผลตรวจ
    ของเล่มที่เปิดค้างไว้หายจากเซิร์ฟเวอร์ POST /summary จึงได้ 404 และคำแนะนำ
    "กดซ้ำอีกครั้ง" ก็ไม่มีวันสำเร็จ
    """

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.clear()

    def _put(self, key, age_seconds, done=True):
        with main.JOBS_LOCK:
            main.JOBS[key] = {"stage": "เสร็จ", "done": done, "error": None,
                              "report": {}, "pdf_name": f"{key}.pdf",
                              "approved": {}, "ts": time.time() - age_seconds}

    def test_an_hour_old_result_survives_the_next_check(self):
        self._put("old", 3600)
        main._prune_jobs()
        self.assertIn("old", main.JOBS)

    def test_a_result_older_than_the_ttl_is_dropped(self):
        self._put("ancient", main.JOB_TTL + 60)
        main._prune_jobs()
        self.assertNotIn("ancient", main.JOBS)

    def test_the_ttl_covers_a_working_day(self):
        """ควบคุมเชิงลบ: ค่าเดิม 1800 วินาที (30 นาที) สั้นกว่าการตรวจเล่มเดียวจบ"""
        self.assertGreaterEqual(main.JOB_TTL, 8 * 3600)

    def test_only_the_oldest_are_dropped_when_there_are_too_many(self):
        for i in range(main.MAX_KEPT_JOBS + 3):
            self._put(f"j{i:03d}", 1000 - i)      # เลขมาก = ใหม่กว่า
        main._prune_jobs()
        self.assertEqual(len(main.JOBS), main.MAX_KEPT_JOBS)
        newest = f"j{main.MAX_KEPT_JOBS + 2:03d}"
        self.assertIn(newest, main.JOBS)
        self.assertNotIn("j000", main.JOBS)

    def test_a_job_still_running_is_never_dropped(self):
        self._put("running", main.JOB_TTL * 10, done=False)
        for i in range(main.MAX_KEPT_JOBS + 3):
            self._put(f"j{i:03d}", 10)
        main._prune_jobs()
        self.assertIn("running", main.JOBS)


class TheReportPageSaysWhyTheButtonFailed(unittest.TestCase):
    """404 = ผลตรวจไม่อยู่แล้ว กดซ้ำกี่ครั้งก็ไม่สำเร็จ ต้องไม่บอกให้กดซ้ำ"""

    def setUp(self):
        from pathlib import Path
        self.html = (Path(main.__file__).resolve().parent
                     / "templates" / "report.html").read_text(encoding="utf-8")

    def test_the_page_treats_a_missing_result_as_its_own_case(self):
        self.assertIn("if (r.status === 404) return Promise.reject(new Error('gone'));",
                      self.html)

    def test_that_case_has_wording_in_both_languages(self):
        self.assertIn("gone: {th:", self.html)
        self.assertIn("ผลตรวจนี้ไม่อยู่บนเซิร์ฟเวอร์แล้ว", self.html)
        self.assertIn("This result is no longer on the server", self.html)

    def test_the_missing_result_message_does_not_tell_them_to_press_again(self):
        gone = self.html[self.html.index("gone: {th:"):self.html.index("other: {th:")]
        self.assertNotIn("กดปุ่มนั้นซ้ำ", gone)
        self.assertIn("อัปโหลดไฟล์ตรวจใหม่", gone)

    def test_the_handler_picks_the_message_by_error_name(self):
        """ควบคุมเชิงลบ: ของเดิมเลือกได้แค่ login กับ other ข้อความใหม่จะไม่มีวันโผล่"""
        self.assertIn("var kind = (err && COPY_ERROR[err.message]) "
                      "? err.message : 'other';", self.html)


class WebSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        response = cls.client.post(
            "/login",
            data={"password": "test-password", "next": "/"},
            follow_redirects=False,
        )
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.clear()

    def test_health_and_home(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_home_requires_login(self):
        anonymous = TestClient(main.app)
        response = anonymous.get("/", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["location"].startswith("/login"))

    def test_expired_session_returns_json_not_login_html(self):
        """เซสชันหมดอายุระหว่างกรอกฟอร์ม ต้องได้ 401 JSON ไม่ใช่หน้า login

        ถ้าตอบเป็น redirect 303 fetch จะตามไปได้ HTML กลับมา แล้ว resp.json()
        พังเป็น "Unexpected token '<', \"<!doctype \"... is not valid JSON"
        ซึ่งเจ้าหน้าที่อ่านไม่รู้เรื่องและดูเหมือนระบบตรวจเล่มไม่ได้
        """
        anonymous = TestClient(main.app)
        for path in ("/check", "/parse-ethesis", "/summary/anything"):
            with self.subTest(path=path):
                response = anonymous.post(path, follow_redirects=False)
                self.assertEqual(response.status_code, 401)
                self.assertTrue(response.json()["login_required"])
                self.assertIn("เข้าสู่ระบบ", response.json()["detail"])

    def test_page_navigation_still_redirects_to_login(self):
        # การเปิดหน้าเว็บตรง ๆ ต้องยังพาไปหน้า login เหมือนเดิม ไม่ใช่โชว์ JSON
        anonymous = TestClient(main.app)
        for path in ("/", "/result/anything"):
            with self.subTest(path=path):
                response = anonymous.get(path, follow_redirects=False)
                self.assertEqual(response.status_code, 303)
                self.assertTrue(response.headers["location"].startswith("/login"))

    def test_session_survives_process_restart(self):
        """คุกกี้ต้องยังใช้ได้หลัง Render cold start ไม่งั้นฟอร์มที่กรอกค้างไว้จะสูญ

        กุญแจเซ็นคำนวณจาก APP_PASSWORD (+ SESSION_SECRET) จึงได้เท่าเดิมทุกครั้งที่
        process เริ่มใหม่ ไม่ได้เก็บเซสชันไว้ในหน่วยความจำ
        """
        restarted = main.derive_session_key(main.APP_PASSWORD,
                                            os.environ.get("SESSION_SECRET", ""))
        self.assertEqual(main.SESSION_KEY, restarted)
        # เปลี่ยนรหัสผ่าน = เตะทุกเซสชันออก
        self.assertNotEqual(main.SESSION_KEY,
                            main.derive_session_key("another-password"))

    def test_every_login_gets_its_own_cookie(self):
        """/code-review (ก.ย. 2569): ของเดิมทุกคนได้คุกกี้ค่าเดียวกันตลอดไป"""
        self.assertNotEqual(main.new_session_token(), main.new_session_token())

    def test_the_server_expires_the_cookie_itself(self):
        """ของเดิม 8 ชั่วโมงมีผลแค่ในเบราว์เซอร์ คุกกี้ที่หลุดไปใช้ได้ไม่มีวันหมด"""
        issued = 1_800_000_000
        token = main.new_session_token(now=issued)
        self.assertTrue(main.session_token_valid(token, now=issued + 60))
        self.assertTrue(main.session_token_valid(token, now=issued + main.SESSION_MAX_AGE - 1))
        self.assertFalse(main.session_token_valid(token, now=issued + main.SESSION_MAX_AGE))

    def test_a_tampered_cookie_is_rejected(self):
        """ควบคุมเชิงลบ — ยืดอายุด้วยการแก้เวลาในคุกกี้เองต้องไม่ได้"""
        issued, nonce, signature = main.new_session_token(now=1_800_000_000).split(".")
        self.assertFalse(main.session_token_valid(
            f"{int(issued) + 86_400}.{nonce}.{signature}", now=1_800_086_400))
        for junk in ("", "abc", "1.2", "x.y.z", "1.2.3.4"):
            self.assertFalse(main.session_token_valid(junk), junk)

    def test_the_old_fixed_cookie_no_longer_works(self):
        """คุกกี้แบบเดิมคำนวณจากรหัสผ่านตรง ๆ เอาไปเดารหัสผ่านออฟไลน์ได้"""
        old = hmac.new(main.APP_PASSWORD.encode("utf-8"),
                       b"ethesis-session-v1", hashlib.sha256).hexdigest()
        self.assertFalse(main.session_token_valid(old))
        client = TestClient(main.app)
        client.cookies.set(main.SESSION_COOKIE, old)
        self.assertEqual(client.get("/", follow_redirects=False).status_code, 303)

    def test_the_cookie_from_login_opens_the_app(self):
        client = TestClient(main.app)
        login = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"},
                            follow_redirects=False)
        self.assertEqual(login.status_code, 303)
        self.assertTrue(main.session_token_valid(client.cookies.get(main.SESSION_COOKIE)))
        self.assertEqual(client.get("/", follow_redirects=False).status_code, 200)

    def test_wrong_password_is_rejected(self):
        anonymous = TestClient(main.app)
        response = anonymous.post(
            "/login",
            data={"password": "wrong-password", "next": "/"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 401)

    def test_login_cookie_is_protected(self):
        anonymous = TestClient(main.app)
        response = anonymous.post(
            "/login",
            data={"password": "test-password", "next": "/"},
            follow_redirects=False,
        )
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)

    def test_rejects_content_without_pdf_header(self):
        response = self.client.post(
            "/check",
            data=FORM,
            files={"pdf": ("fake.pdf", b"not a pdf", "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 400)

    def test_rejects_missing_strict_reference_field(self):
        form = {**FORM, "degree_sig_en": ""}
        response = self.client.post(
            "/check",
            data=form,
            files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("ชื่อปริญญา", response.json()["detail"])

    def test_rejects_corrupt_pdf(self):
        response = self.client.post(
            "/check",
            data=FORM,
            files={"pdf": ("broken.pdf", b"%PDF-1.4\nbroken", "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 422)

    def test_accepts_readable_pdf(self):
        response = self.client.post(
            "/check",
            data=FORM,
            files={"pdf": ("readable.pdf", make_pdf(), "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 200)
        job_id = response.json()["job_id"]
        for _ in range(100):
            job = main._get_job(job_id)
            if job and job["done"]:
                break
            time.sleep(0.01)
        self.assertTrue(main._get_job(job_id)["done"])

    def test_rejects_pdf_without_extractable_text(self):
        response = self.client.post(
            "/check",
            data=FORM,
            files={"pdf": ("image-only.pdf", make_pdf(""), "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 422)

    def test_rejects_oversized_upload(self):
        content = b"%PDF-1.4\n" + b"x" * (1024 * 1024 + 1)
        response = self.client.post(
            "/check",
            data=FORM,
            files={"pdf": ("large.pdf", content, "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 413)

    def test_report_lists_items_not_checked(self):
        report = {
            "verdict": "ผ่าน",
            "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []},
            "info": [],
            "human_checklist": [],
            "not_checked": ["scope marker"],
        }
        with main.JOBS_LOCK:
            main.JOBS["report-test"] = {
                "stage": "done", "done": True, "error": None, "report": report,
                "pdf_name": "test.pdf", "approved": {}, "ts": time.time(),
            }
        response = self.client.get("/result/report-test")
        self.assertEqual(response.status_code, 200)
        self.assertIn("scope marker", response.text)

    def test_check_accepts_committees_json(self):
        # ส่ง committees_json ที่พังก็ไม่ทำให้ /check ล้ม
        form = {**FORM, "committees_json": "{ broken json", "faculty": "คณะทดสอบ"}
        response = self.client.post(
            "/check", data=form,
            files={"pdf": ("readable.pdf", make_pdf(), "application/pdf"), **turnitin_file()},
        )
        self.assertEqual(response.status_code, 200)

    def test_error_page_does_not_expose_internal_details(self):
        with main.JOBS_LOCK:
            main.JOBS["error-test"] = {
                "stage": "done", "done": True, "error": "secret traceback",
                "report": None, "pdf_name": "test.pdf", "approved": {},
                "ts": time.time(),
            }
        response = self.client.get("/result/error-test")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret traceback", response.text)


class Update14PrecheckFlow(unittest.TestCase):
    """อัปเดต 1.4: กดตรวจเล่ม → ตรวจหน้าลงนาม/ค่าปรับ/Turnitin ก่อน → หน้าผลตรวจ"""

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        for job in list(main.JOBS.values()):
            if job.get("pdf_path"):
                main._remove_book(job["pdf_path"])
        main.JOBS.clear()

    def _post(self, form=None, files=None):
        return self.client.post("/check", data=form or FORM,
                                files=files or {"pdf": ("b.pdf", make_pdf(), "application/pdf"),
                                                **turnitin_file(28)})

    def test_turnitin_and_the_submitted_date_are_required(self):
        missing_file = self.client.post("/check", data=FORM,
                                        files={"pdf": ("b.pdf", make_pdf(), "application/pdf")})
        self.assertEqual(missing_file.status_code, 400)
        self.assertIn("Turnitin", missing_file.json()["detail"])
        undated = {k: v for k, v in FORM.items() if k != "submitted_date"}
        self.assertEqual(self._post(form=undated).status_code, 400)

    def test_the_job_keeps_the_fee_and_both_files(self):
        before = set(main.BOOKS_DIR.glob(main.BOOK_PREFIX + "*"))
        job_id = self._post().json()["job_id"]
        job = main._get_job(job_id)
        self.assertEqual(job["turnitin"]["similarity"], 28)
        self.assertFalse(job["late_fee"]["late"])          # สอบ 17 ก.ค. 2026 ส่ง 1 ส.ค. 2026
        self.assertEqual(job["late_fee"]["due"].isoformat(), "2026-08-06")
        # ไฟล์ Turnitin เก็บไว้คู่กับไฟล์เล่ม (เจ้าของสั่ง 19 ต.ค. 2569) — เทียบก่อน-หลัง
        # เพราะโฟลเดอร์ใช้ร่วมกับเทสต์อื่นที่อาจมีไฟล์ค้าง
        added = set(main.BOOKS_DIR.glob(main.BOOK_PREFIX + "*")) - before
        self.assertEqual(sorted(p.name for p in added),
                         sorted([Path(job["pdf_path"]).name, Path(job["turnitin_path"]).name]))

    def test_the_turnitin_file_opens_from_both_pages_and_is_cleaned_up(self):
        job_id = self._post().json()["job_id"]
        opened = self.client.get(f"/turnitin/{job_id}")
        self.assertEqual(opened.status_code, 200)
        self.assertEqual(opened.headers["content-type"], "application/pdf")
        self.assertTrue(opened.headers["content-disposition"].startswith("inline"))
        self.assertIn("no-store", opened.headers["cache-control"])
        self.assertIn(f'href="/turnitin/{job_id}"', self.client.get(f"/precheck/{job_id}").text)
        self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS)
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        self.assertIn('data-th="🔎 เปิดดูไฟล์ Turnitin"', self.client.get(f"/result/{job_id}").text)
        # ผลตรวจหมดอายุ = ไฟล์ Turnitin ถูกลบพร้อมไฟล์เล่ม
        path = Path(main._get_job(job_id)["turnitin_path"])
        with main.JOBS_LOCK:
            main.JOBS[job_id]["ts"] = time.time() - main.JOB_TTL - 10
        main._prune_jobs()
        self.assertFalse(path.exists())
        self.assertEqual(self.client.get(f"/turnitin/{job_id}").status_code, 404)

    def test_a_refused_upload_does_not_leave_the_turnitin_file(self):
        before = set(main.BOOKS_DIR.glob(main.BOOK_PREFIX + "*"))
        refused = self.client.post("/check", data=FORM, files={
            "pdf": ("scan.pdf", make_pdf(""), "application/pdf"), **turnitin_file()})
        self.assertGreaterEqual(refused.status_code, 400)
        self.assertEqual(set(main.BOOKS_DIR.glob(main.BOOK_PREFIX + "*")) - before, set())

    def test_the_result_waits_for_the_precheck(self):
        job_id = self._post().json()["job_id"]
        early = self.client.get(f"/result/{job_id}", follow_redirects=False)
        self.assertEqual(early.status_code, 303)
        self.assertEqual(early.headers["location"], f"/precheck/{job_id}")
        page = self.client.get(f"/precheck/{job_id}")
        self.assertEqual(page.status_code, 200)
        for text in ("ขั้นที่ 1", "28%", "เกินเกณฑ์", "ไม่มีค่าปรับ", "ตรวจแล้ว", "ไม่พบหน้าลงนามในเล่ม"):
            self.assertIn(text, page.text)
        self.assertEqual(self.client.get(f"/precheck/{job_id}/page/0.png").status_code, 404)

    def test_the_layout_checklist_has_a_pass_all_button(self):
        """ปุ่มผ่านทั้งหมดของโครงสร้างหน้าลงนาม (เจ้าของสั่ง 31 ต.ค. 2569) — อยู่หัวเช็กลิสต์ และไม่ลบผล "รายชื่อไม่ถูกต้อง" ทิ้ง"""
        job_id = self._post().json()["job_id"]
        page = self.client.get(f"/precheck/{job_id}").text
        button = page.index('id="layout-pass-all"')
        self.assertLess(page.index('id="layout-title"'), button)
        self.assertLess(button, page.index('data-item="1"'))
        self.assertIn("✓ ผ่านทั้งหมด", page)
        self.assertIn("ยกเลิกผ่านทั้งหมด", page)
        self.assertIn("keepItemOne && row.dataset.item === '1'", page)

    def test_scanned_signature_pages_are_shown_and_named_as_scans(self):
        """หน้าลงนามที่สแกนมา (เจ้าของทัก 21 ต.ค. 2569) — ขั้นที่ 1 แสดงภาพพร้อมบอกว่าเป็นไฟล์สแกน ไม่ใช่ "ไม่พบ" """
        scanned = [{"index": 1, "label": "", "scanned": True}, {"index": 2, "label": "", "scanned": True}]
        with mock.patch.object(main, "signature_preview", return_value=scanned):
            job_id = self._post().json()["job_id"]
            page = self.client.get(f"/precheck/{job_id}").text
        self.assertIn("หน้าลงนามเป็นไฟล์สแกน (แผ่นที่ 2 และ 3 ของไฟล์)", page)
        self.assertIn("แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม", page)
        self.assertIn("· ไฟล์สแกน แผ่นที่ 3", page)
        self.assertNotIn("ไม่พบหน้าลงนามในเล่ม", page)

    def test_step_one_shows_the_system_ticks_and_hints(self):
        """อัปเดต 1.24 — ระบบติ้กทุกชุดที่มีหน้าลงนาม (data-auto) พร้อมบรรทัด "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล" ใต้ช่อง"""
        checked = {"tick": True, "note": "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"}
        auto = {"advisory": checked, "program_head": checked, "exam": checked, "faculty_head": checked}
        with mock.patch.object(main, "precheck_auto_ticks", return_value=auto):
            job_id = self._post().json()["job_id"]
            page = self.client.get(f"/precheck/{job_id}").text
        for key in auto:
            self.assertIn(f'data-tick="{key}" data-auto="1"', page)
            self.assertIn(f'<p class="auto-note ok" data-auto-note="{key}">ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล</p>', page)
        self.assertNotIn("ในเล่มไม่ตรงกับ", page)          # คำใบ้ลำดับ/จำนวนย้ายไปหน้าสรุปผลแล้ว
        # ติ้กให้เฉพาะเมื่อยังไม่เคยตอบ · ไม่แตะช่องปัญหาของรายชื่อ
        self.assertIn("// ยังไม่เคยตอบ — ช่องที่ระบบตรวจแล้วติ้กไว้ให้เป็นค่าเริ่มต้น", page)
        self.assertIn("if (t.dataset.auto) t.checked = true;", page)
        self.assertNotIn("dataset.auto) box.checked", page)
        self.assertEqual(auto, main._get_job(job_id)["sig_auto"])

    def test_step_one_shows_the_findings_of_a_set_in_their_colour(self):
        """อัปเดต 1.24.1 — ชุดที่ระบบพบข้อผิด แสดงข้อผิดใต้ช่อง (สีตามข้อ) แล้วต่อด้วย "ดูรายละเอียดในหน้าสรุปผล" ยังติ้กเหมือนเดิม"""
        checked = {"tick": True, "note": "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"}
        findings = [{"zone": "red", "found": "ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง \"Program Director\""},
                    {"zone": "orange", "found": "ข้อส้มตัวอย่าง"}]
        auto = {"advisory": checked, "program_head": checked, "exam": checked,
                "faculty_head": {"tick": True, "note": "ดูรายละเอียดในหน้าสรุปผล", "findings": findings}}
        with mock.patch.object(main, "precheck_auto_ticks", return_value=auto):
            job_id = self._post().json()["job_id"]
            page = self.client.get(f"/precheck/{job_id}").text
        self.assertIn('data-tick="faculty_head" data-auto="1"', page)
        self.assertIn('<p class="auto-note red" data-auto-finding="faculty_head">'
                      'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง &#34;Program Director&#34;</p>', page)
        self.assertIn('<p class="auto-note orange" data-auto-finding="faculty_head">ข้อส้มตัวอย่าง</p>', page)
        self.assertIn('<p class="auto-note see" data-auto-note="faculty_head">ดูรายละเอียดในหน้าสรุปผล</p>', page)
        self.assertNotIn('data-auto-note="faculty_head">ระบบตรวจแล้ว', page)
        self.assertIn('<p class="auto-note ok" data-auto-note="advisory">ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล</p>', page)

    def test_step_one_findings_come_from_the_book_and_the_approved_data(self):
        """_sig_auto ส่งไฟล์เล่ม + ข้อมูลอนุมัติของงานให้ signature_box_findings · อ่านไม่ได้ = ติ้กพร้อมบรรทัดเดิม"""
        preview = [{"index": 1, "label": "i"}, {"index": 2, "label": "ii"}]
        red = [{"zone": "red", "found": "x"}]
        with mock.patch.object(main, "signature_preview", return_value=preview), \
                mock.patch.object(main, "signature_box_findings", return_value={"exam": red}) as found:
            job_id = self._post().json()["job_id"]
            self.client.get(f"/precheck/{job_id}")
        path, approved, given = found.call_args.args
        self.assertTrue(path.endswith(".pdf"))
        self.assertEqual(main._get_job(job_id)["approved"], approved)
        self.assertEqual(preview, given)
        self.assertEqual(red, main._get_job(job_id)["sig_auto"]["exam"]["findings"])
        with mock.patch.object(main, "signature_preview", return_value=preview), \
                mock.patch.object(main, "signature_box_findings", side_effect=RuntimeError("x")):
            job_id = self._post().json()["job_id"]
            self.client.get(f"/precheck/{job_id}")
        self.assertEqual({"tick": True, "note": "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"},
                         main._get_job(job_id)["sig_auto"]["exam"])

    def test_the_answer_remembers_which_sets_the_system_ticked(self):
        auto = {"exam": {"tick": True, "note": "x"}, "advisory": {"tick": False, "note": "y"},
                "program_head": {"tick": True, "note": "z"}}
        with mock.patch.object(main, "precheck_auto_ticks", return_value=auto):
            job_id = self._post().json()["job_id"]
            self.client.get(f"/precheck/{job_id}")
        reply = self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS).json()
        self.assertEqual(["exam", "program_head"], reply["auto_ticks"])
        self.assertEqual(["exam", "program_head"], main._get_job(job_id)["precheck"]["auto_ticks"])
        # ย้อนกลับมาแก้ = หน้าใช้คำตอบเดิม ไม่ติ้กทับ — คำตอบใหม่คงรายการเดิมไว้
        with main.JOBS_LOCK:
            main.JOBS[job_id]["sig_auto"] = {"advisory": {"tick": True, "note": "w"}}
        again = self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS).json()
        self.assertEqual(["exam", "program_head"], again["auto_ticks"])

    def test_no_system_tick_keeps_the_answer_as_before(self):
        job_id = self._post().json()["job_id"]
        self.client.get(f"/precheck/{job_id}")
        reply = self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS).json()
        self.assertNotIn("auto_ticks", reply)
        self.assertEqual({}, main._get_job(job_id)["sig_auto"])

    def test_an_incomplete_answer_is_refused(self):
        job_id = self._post().json()["job_id"]
        half = {"sections_ok": ["advisory"], "items": PRECHECK_ALL_PASS["items"]}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=half).status_code, 400)
        short = {**PRECHECK_ALL_PASS, "items": {"1": "pass"}}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=short).status_code, 400)
        self.assertIsNone(main._get_job(job_id)["precheck"])

    def test_the_answers_reach_the_report_page(self):
        job_id = self._post().json()["job_id"]
        answer = {**PRECHECK_ALL_PASS, "items": {**PRECHECK_ALL_PASS["items"], "2": "fail"}}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=answer).json()["failed_items"], [2])
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        html = self.client.get(f"/result/{job_id}").text
        self.assertIn('<script id="precheck-data" type="application/json">'
                      '{"failed_items": [2], "name_items": []}</script>', html)
        self.assertIn('data-sig-item="2"', html)
        self.assertIn("ไม่มีค่าปรับ (ครบกำหนด 06/08/2569)", html)      # แสดงเป็น พ.ศ. ตั้งแต่อัปเดต 1.6.2
        report = main._get_job(job_id)["report"]
        reds = [i["found"] for i in report["issues_by_zone"]["RED"]]
        self.assertIn("ผลตรวจ Turnitin ที่แนบมามีค่า Overall Similarity 28% ซึ่งเกินเกณฑ์ที่กำหนด (ต้องไม่เกิน 25%)", reds)

    def test_the_joint_programme_item_is_asked_and_reaches_the_report_page(self):
        """อัปเดต 1.34: ข้อ (6) โครงการร่วม อยู่ในเช็กลิสต์ขั้นที่ 1 ต้องตอบเหมือนข้ออื่น และไปถึงหน้ารายงาน"""
        job_id = self._post().json()["job_id"]
        page = self.client.get(f"/precheck/{job_id}").text
        self.assertIn('<div class="item" data-item="6">', page)
        self.assertIn('<span class="num">(6)</span>สำหรับโครงการร่วม ช่องหัวหน้าส่วนงาน (คณบดี/ผู้อำนวยการ) ในหน้าลงนาม 2', page)
        old = {**PRECHECK_ALL_PASS, "items": {str(n): "pass" for n in range(1, 6)}}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=old).status_code, 400)
        answer = {**PRECHECK_ALL_PASS, "items": {**PRECHECK_ALL_PASS["items"], "6": "fail"}}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=answer).json()["failed_items"], [6])
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        html = self.client.get(f"/result/{job_id}").text
        self.assertIn('{"failed_items": [6], "name_items": []}', html)
        self.assertIn('data-sig-item="6"', html)
        self.assertIn('data-en="(6) For joint programmes, the Head of the Work Unit (Dean/Director) box', html)

    def test_name_problems_ticked_in_step_one_reach_the_report_page(self):
        """อัปเดต 1.5: ช่องติ้ก "รายชื่อไม่ถูกต้อง" / "รายชื่อไม่ครบตามที่ได้รับอนุมัติ" ใต้ บฑ.1 / บฑ.2"""
        job_id = self._post().json()["job_id"]
        page = self.client.get(f"/precheck/{job_id}").text
        for number in (1, 2, 3, 4):
            self.assertIn(f'data-name-item="{number}"', page)
        self.assertIn("รายชื่อไม่ครบตามที่ได้รับอนุมัติ", page)
        answer = {**PRECHECK_ALL_PASS, "name_items": [3, 1]}
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=answer).json()["name_items"], [1, 3])
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        html = self.client.get(f"/result/{job_id}").text
        self.assertIn('"name_items": [1, 3]', html)
        self.assertIn('data-staff="SIGNATURE_NAMES"', html)
        self.assertIn("(4) รายชื่อคณะกรรมการสอบ (บฑ.2) ไม่ครบตามที่ได้รับอนุมัติ", html)

    def test_unknown_name_problems_are_refused(self):
        job_id = self._post().json()["job_id"]
        for bad in ([5], ["x"], "1", [True]):
            with self.subTest(bad=bad):
                answer = {**PRECHECK_ALL_PASS, "name_items": bad}
                self.assertEqual(self.client.post(f"/precheck/{job_id}", json=answer).status_code, 400)
        self.assertIsNone(main._get_job(job_id)["precheck"])


if __name__ == "__main__":
    unittest.main()


class ImportingASecondStudentClearsTheFirst(unittest.TestCase):
    """/code-review (ก.ย. 2569): นำเข้าข้อมูลนักศึกษาคนที่สองแล้วรายชื่อกรรมการคนแรกค้าง

    applyParsed เขียนทับเฉพาะช่องที่ข้อมูลใหม่มีค่า ไฟล์ของคนที่สองที่ไม่มีรายชื่อกรรมการ
    ช่องซ่อน committees_json จึงค้างรายชื่อของคนแรก แล้วเล่มของคนที่สองถูกนับกรรมการ
    เทียบกับรายชื่อคนอื่น ได้ข้อแดง "รายชื่อไม่ครบ/เกิน" ที่โชว์ชื่อของอีกคน
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    SCRIPT = r"""
const vm = require('vm');
const fields = {'committees-json': {value: ''}, 'faculty-field': {value: ''},
                'program-field': {value: ''}, 'committee-box': {style: {display: 'none'}},
                'committee-summary': {innerHTML: ''}, 'title-th': {value: ''},
                'name-th': {value: ''}, 'abbr-th': {value: ''}, 'title-en': {value: ''},
                'doc-type': {tagName: 'SELECT', selectedIndex: 0, value: '',
                             options: [{defaultSelected: true}, {}, {}]}};
const byName = {faculty: 'faculty-field', program: 'program-field',
                committees_json: 'committees-json', title_th: 'title-th',
                student_name_th: 'name-th', degree_abbr_th: 'abbr-th', title_en: 'title-en',
                doc_type: 'doc-type'};
global.Event = class { constructor(type) { this.type = type; } };
// การพับการ์ด (อัปเดต 2.5) อยู่ท้ายสคริปต์ นอกช่วงที่เทสต์นี้ดึงมา — ไม่มีการ์ดในหน้าจำลองนี้ให้พับ (tests/test_form_fold.js เทสต์แยก)
global.syncFolds = () => {};
global.document = {
  getElementById: id => fields[id] || null,
  querySelectorAll: () => [],
  querySelector: sel => {
    const f = fields[byName[(sel.match(/name="([^"]+)"/) || [])[1]]];
    if (!f) return null;
    f.classList = {add() {}, remove() {}};
    f.dispatchEvent = () => {};
    return f;
  }
};
vm.runInThisContext(require('fs').readFileSync(0, 'utf8'));
const read = () => [fields['committees-json'].value, fields['faculty-field'].value,
                    fields['program-field'].value, fields['committee-box'].style.display];
const visible = () => [fields['title-th'].value, fields['name-th'].value,
                       fields['abbr-th'].value, fields['title-en'].value,
                       fields['doc-type'].selectedIndex];
applyParsed({committees: {exam: [{name: 'A One'}]}, faculty: 'Faculty A', program: 'Program A',
             title_th: 'ชื่อเรื่องของ A', student_name_th: 'นาย เอ',
             degree_abbr_th: 'วท.ม. (A)', title_en: 'A TITLE'});
fields['doc-type'].selectedIndex = 2;
const first = read(), firstVisible = visible();
applyParsed({title_en: 'Student B'});
console.log(JSON.stringify({first, second: read(), firstVisible, secondVisible: visible()}));
"""

    def _block(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        start = html.index("const IMPORT_LABELS")
        end = html.index("// ---- กล่องลากวางไฟล์ (คลิกก็ได้ ลากมาวางก็ได้) ----")
        return html[start:end]

    def _node_output(self):
        run = subprocess.run(["node", "-e", self.SCRIPT], input=self._block(),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    @unittest.skipUnless(shutil.which("node"), "ไม่มี node ในเครื่องนี้")
    def test_the_hidden_fields_are_cleared_by_the_next_import(self):
        out = self._node_output()
        # ควบคุมเชิงบวก — คนแรกต้องเติมได้จริง ไม่งั้นเทสต์ข้างล่างผ่านลอย ๆ
        self.assertIn("A One", out["first"][0])
        self.assertEqual(out["first"][1:], ["Faculty A", "Program A", ""])
        # คนที่สองไม่มีรายชื่อกรรมการ ต้องไม่เหลือของคนแรก
        self.assertEqual(out["second"], ["", "", "", "none"])

    @unittest.skipUnless(shutil.which("node"), "ไม่มี node ในเครื่องนี้")
    def test_every_imported_field_is_cleared_not_only_the_hidden_ones(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569): ล้างทุกช่องที่ระบบเติมให้ ทุกครั้งที่นำเข้าข้อมูลใหม่

        วัดกับเล่มจริง: เล่มไทย-อังกฤษที่ชื่อเรื่องไทย/ชื่อไทย/ตัวย่อปริญญาไทยของคนก่อน
        ค้างอยู่ ได้ข้อแดงเพิ่มจาก 3 เป็น 6 ทั้งที่เล่มไม่ผิด
        """
        out = self._node_output()
        # ควบคุมเชิงบวก — คนแรกเติมได้จริง
        self.assertEqual(out["firstVisible"],
                         ["ชื่อเรื่องของ A", "นาย เอ", "วท.ม. (A)", "A TITLE", 2])
        # คนที่สองมีแค่ชื่อเรื่องอังกฤษ ช่องอื่นต้องว่าง และช่องเลือกกลับไปค่าตั้งต้น
        self.assertEqual(out["secondVisible"], ["", "", "", "Student B", 0])

    def test_coming_back_to_the_form_always_clears_it(self):
        """ "ทุกครั้งที่จะตรวจ ต้องกดตรวจเล่มใหม่อยู่แล้ว ก็ล้างค่าตรงนั้นเลย"

        ต้องผูกกับ pageshow ไม่ใช่แค่ตอนโหลด — กดย้อนกลับจากหน้ารายงาน เบราว์เซอร์คืนหน้า
        จากแคชพร้อมค่าเดิมทุกช่อง และหน้าจอ "กำลังตรวจ" ค้างทับอยู่
        """
        html = self.SOURCE.read_text(encoding="utf-8")
        self.assertIn("window.addEventListener('pageshow', resetCheckForm);", html)
        body = html.split("function resetCheckForm() {", 1)[1].split("\n}", 1)[0]
        for step in ("document.getElementById('f').reset();", "clearImportedFields();",
                     "document.getElementById('overlay').style.display = 'none';",
                     "updateConditionalRequirements();"):
            self.assertIn(step, body)


class TheTableBadgeMatchesTheCardColour(unittest.TestCase):
    """ป้ายในตารางผลเทียบต้องตรงกับสีของการ์ดที่คู่กัน (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ที่มา: แถวรหัสนักศึกษาบนบทคัดย่อไทยที่ฟอนต์ทำตัวเลขเพี้ยนขึ้น "❓ รอยืนยัน" สีส้ม แต่ไม่มี
    การ์ดส้มให้กด เจ้าหน้าที่ถามว่าทำไมไม่เหมือนสีส้มอื่น แล้วสั่งว่า "ถ้ามันเพี้ยนแบบนี้ งั้นควร
    ใส่สีส้ม แก้กฎการตรวจให้สัมพันธ์กันด้วย" — ข้อฟอนต์เพี้ยนจึงเป็นการ์ดส้ม และป้ายในตาราง
    บอกสีของการ์ดที่คู่กัน
    """

    ROWS = (("รหัสนักศึกษา", "บทคัดย่อไทย (หน้า vi)", "pending", "ระบบอ่านตัวเลขบนหน้านี้ไม่ออก"),
            ("ชื่อปริญญา", "หน้าลงนาม 1 (หน้า i)", "notice", "ต่างเฉพาะวรรคตอน/ช่องว่าง"),
            ("ชื่อเรื่อง (ตาม บฑ.1)", "บทคัดย่อภาษาไทย", "skipped", "เล่มไม่มีหน้าบทคัดย่อภาษานี้"))

    def _render(self, rows):
        import jinja2
        import checker
        rep = checker.Report()
        for topic, loc, status, detail in rows:
            rep.add_verification(topic, loc, status, detail)
        env = jinja2.Environment(loader=jinja2.FileSystemLoader(
            str(Path(__file__).resolve().parents[1] / "templates")), autoescape=True)
        return env.get_template("report.html").render(
            report=checker.check_result(rep, {"n_pages": 10}), zone_label=main.ZONE_LABEL,
            job_id="t", pdf_name="book.pdf", student={})

    @staticmethod
    def _group(html, topic):
        start = html.index(topic, html.index('class="vf-group"'))
        return html[start:html.index("</details>", start)]

    def test_each_status_shows_the_colour_of_its_card(self):
        html = self._render(self.ROWS)
        self.assertIn("❓ รอยืนยัน", self._group(html, "รหัสนักศึกษา"))
        self.assertIn("ข้อสังเกต", self._group(html, "ชื่อปริญญา"))
        self.assertIn("— ไม่ได้ตรวจ", self._group(html, "ชื่อเรื่อง (ตาม บฑ.1)"))

    def test_a_missing_page_is_not_called_pending(self):
        """ควบคุมเชิงลบ — แถวที่ไม่มีการ์ดคู่กันต้องไม่ใช้คำว่า "รอยืนยัน" อีก"""
        group = self._group(self._render(self.ROWS[2:]), "ชื่อเรื่อง (ตาม บฑ.1)")
        self.assertNotIn("รอยืนยัน", group)
        self.assertNotIn("ข้อสังเกต", group)

    def test_a_group_with_passes_and_a_missing_page_says_checked_pages_match(self):
        rows = (("ชื่อเรื่อง (ตาม บฑ.1)", "หน้าปก", "pass", ""),) + self.ROWS[2:]
        self.assertIn("✓ ตรงทุกหน้าที่ตรวจ", self._group(self._render(rows), "ชื่อเรื่อง (ตาม บฑ.1)"))

    def test_the_badge_colours_follow_the_zones(self):
        html = self._render(self.ROWS)
        rule = lambda sel: html.split(sel + " {", 1)[1].split("}", 1)[0]
        self.assertIn("--orange", rule(".vf-badge.pending"))
        self.assertIn("--yellow", rule(".vf-badge.notice"))
        self.assertNotIn("--orange", rule(".vf-badge.skipped"))


class AForeignStudentsNameFillsTheThaiNameField(unittest.TestCase):
    """นักศึกษาต่างชาติ: ช่องชื่อไทยของ eThesis เป็นชื่ออังกฤษ ต้องดึงมาใส่ช่องชื่อไทย (ก.ย. 2569)

    เจ้าหน้าที่: "ก็ให้ดึงชื่อไทย ซึ่งก็จะเป็นชื่อภาษาอังกฤษ มา เพื่อไม่ให้ช่องว่าง" — หลักสูตรไทย/
    ไทย-อังกฤษบังคับกรอกช่องนี้ ถ้าว่างระบบไม่ให้ตรวจ ("แบบฟอร์มก่อนตรวจถ้ากรอกไม่ครบ ระบบไม่ตรวจ")
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    def test_the_pdf_importer_fills_both_names(self):
        import ethesis_import
        for lines, want in (
                (["ชื่อ-สกุล", "MR. JOHN SMITH", "JOHN SMITH"], ("JOHN SMITH", "JOHN SMITH")),
                (["ชื่อ-สกุล MS. ANNA LEE"], ("ANNA LEE", "ANNA LEE")),
                (["ชื่อ-สกุล", "นาย โฆษิต เที่ยงตรง", "KOSITH THEINGTRONG"],
                 ("โฆษิต เที่ยงตรง", "KOSITH THEINGTRONG"))):
            self.assertEqual(ethesis_import.student_names(lines), want, lines)

    def test_a_thai_student_keeps_the_thai_name(self):
        """ควบคุมเชิงลบ — นักศึกษาไทยต้องไม่ถูกเขียนทับด้วยชื่ออังกฤษ"""
        import ethesis_import
        th, en = ethesis_import.student_names(["ชื่อ-สกุล", "น.ส. ธัญชนก โสภาคดิษฐ",
                                               "THANCHANOK SOPARDIT"])
        self.assertEqual((th, en), ("ธัญชนก โสภาคดิษฐ", "THANCHANOK SOPARDIT"))

    def test_an_empty_thai_name_is_still_refused(self):
        """ควบคุมเชิงลบ — กติกา "กรอกไม่ครบ ระบบไม่ตรวจ" ต้องยังอยู่"""
        from ethesis_rules import FRONT_MATTER_RULES
        for program in ("thai", "thai_english"):
            self.assertIn("student_name_th",
                          FRONT_MATTER_RULES["required_form_fields"][program], program)


class TheFormImportsFromTheEthesisFileOnly(unittest.TestCase):
    """หน้าอัปโหลดนำเข้าข้อมูลได้ทางเดียว คือแนบไฟล์ eThesis PDF (เจ้าหน้าที่สั่ง ก.ย. 2569)

    "ระบบตรวจสอบ เอาการก็อปวาง เพื่อกรอกข้อมูลออก คงไว้เพียงการแนบเอกสารเพื่ออ่านข้อมูลพอ"
    ของเดิมมีสองทาง และแต่ละทางมีตัวอ่านของตัวเอง (JS ในหน้าเว็บ กับ ethesis_import.py) ซึ่ง
    หลุดจากกันจริงแล้ว — ตารางตัวย่อปริญญาของทางวางข้อความขาด D.N.S. / D.P.A. / Dr. P.H. / M.P.A.
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    def test_the_paste_box_and_its_parser_are_gone(self):
        """ตัวอ่าน/ตารางในหน้าเว็บของทางวางข้อความเดิมต้องไม่กลับมา

        ทางวางข้อความหน้าประวัตินักศึกษา MIS (อัปเดต 1.16 เจ้าของ 26 พ.ย. 2569 "วิธีเดิมไป คือก็อปมาใส่" เฉพาะนักศึกษาที่ยังไม่ส่ง
        eThesis) อ่านฝั่งเซิร์ฟเวอร์ด้วยตารางชุดเดียว — คำว่า "วางข้อความ" จึงกลับมาได้ แต่ตัวอ่านในหน้าเว็บยังห้าม
        (Update116PasteTheMisProfile)
        """
        html = self.SOURCE.read_text(encoding="utf-8")
        for gone in ('id="ethesis-source"', 'id="parse-ethesis"', 'id="tab-text"',
                     "parseEthesisText", "formatDegreeAbbreviation", "ethSourceHtml",
                     "addEventListener('paste'", "DEGREE_ABBR", "M.Sc."):
            self.assertNotIn(gone, html, gone)

    def test_the_file_import_is_still_there(self):
        """ควบคุมเชิงลบ — ทางแนบไฟล์ต้องยังครบ"""
        html = self.SOURCE.read_text(encoding="utf-8")
        for kept in ('id="ethesis-pdf"', 'id="parse-ethesis-pdf"', "fetch('/parse-ethesis'",
                     "function applyParsed(parsed)", "wireDrop('drop-ethesis'"):
            self.assertIn(kept, html, kept)

    @unittest.skipUnless(shutil.which("node"), "ไม่มี node ในเครื่องนี้")
    def test_the_page_script_still_runs(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        run = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(0, 'utf8'))"],
                             input=script, capture_output=True, text=True, encoding="utf-8",
                             timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_upload_page_still_renders(self):
        client = TestClient(main.app)
        client.post("/login", data={"password": "test-password", "next": "/"},
                    follow_redirects=False)
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="parse-ethesis-pdf"', page.text)
        self.assertNotIn('id="ethesis-source"', page.text)


class Update162WorkingDates(unittest.TestCase):
    """วันดำเนินการ: ชื่อ "วันที่ใช้คำนวณค่าปรับ" และช่องพิมพ์ วว/ดด/ปปปป พ.ศ. (อัปเดต 1.6.2 เจ้าของยืนยัน 26 ต.ค. 2569)

    เจ้าของสั่ง "อย่าให้ส่วนนี้มีผลกับการตรวจ" — ค่าที่ส่ง /check ค่าปรับ และค่าที่ลงชีทต้องเหมือนเดิมทุกตัวอักษร
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        for job in list(main.JOBS.values()):
            if job.get("pdf_path"):
                main._remove_book(job["pdf_path"])
        main.JOBS.clear()

    def test_the_form_sends_the_old_names_from_hidden_fields(self):
        import re
        html = self.SOURCE.read_text(encoding="utf-8")
        block = html.split('id="sec-dates"', 1)[1].split("</section>", 1)[0]
        for name, base in (("submitted_date", "submitted-date"), ("queue_date", "queue-date"),
                           ("checked_date", "checked-date")):
            self.assertIn(f'<input type="hidden" name="{name}" id="{base}-iso">', block)
            typed = re.search(rf'<input type="text" id="{base}"[^>]*>', block).group(0)
            self.assertNotIn("name=", typed)                   # ช่องพิมพ์ไม่ถูกส่ง
            self.assertIn("required", typed)
            self.assertIn('placeholder="วว/ดด/ปปปป (พ.ศ.)"', typed)
        self.assertEqual(block.count('class="date-pick"'), 3)
        self.assertIn('<label for="submitted-date">วันที่ใช้คำนวณค่าปรับ</label>', block)
        self.assertNotIn("วันที่ส่งเข้าระบบ", html)
        self.assertIn("picker.showPicker()", html)

    def test_the_label_shows_the_buddhist_year_only(self):
        self.assertEqual(main._date_label("2026-10-26"), "26/10/2569")
        self.assertEqual(main._date_label("2028-02-29"), "29/02/2571")
        for bad in ("", None, "26/10/2569", "2026-10-26T00:00"):
            self.assertEqual(main._date_label(bad), "")
        # ค่าที่ใช้งานจริง (ชีท/ค่าปรับ) ยังเป็น ค.ศ. yyyy-mm-dd
        self.assertEqual(main._iso_date("2026-10-26"), "2026-10-26")

    def test_checking_fees_and_the_sheet_are_unchanged(self):
        import checker
        job_id = self.client.post("/check", data=FORM, files={
            "pdf": ("b.pdf", make_pdf(), "application/pdf"), **turnitin_file()}).json()["job_id"]
        job = main._get_job(job_id)
        for key in ("queue_date", "checked_date", "submitted_date"):
            self.assertEqual(job[key], FORM[key])            # ค.ศ. yyyy-mm-dd ตามที่ส่งมา
        self.assertEqual(job["late_fee"], checker.late_fee(FORM["exam_date"], FORM["submitted_date"]))
        page = self.client.get(f"/precheck/{job_id}").text
        self.assertIn("<dt>วันที่ใช้คำนวณค่าปรับ</dt><dd>01/08/2569</dd>", page)
        self.assertIn("<dt>ครบกำหนดส่ง</dt><dd>06/08/2569</dd>", page)
        self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS)
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        report = self.client.get(f"/result/{job_id}").text
        self.assertIn('data-th="วันที่ใช้คำนวณค่าปรับ" data-en="Late-fee date"', report)
        self.assertIn("<b>20/09/2569</b>", report)           # เข้าคิว แสดงเป็น พ.ศ.
        sent = {}
        with mock.patch.object(main, "SHEET_ENABLED", True), \
                mock.patch.object(main, "SHEET_WEBHOOK_URL", "https://script.google.com/macros/s/TEST/exec"), \
                mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "secret-token"), \
                mock.patch.object(main, "_post_to_sheet",
                                  lambda body: sent.update(body) or {"ok": True, "tab": "กย69", "row": 3}):
            self.client.post(f"/sheet/{job_id}", json={
                "staff": ["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"]})
        self.assertEqual((sent.get("queue_date"), sent.get("checked_date")),
                         (FORM["queue_date"], FORM["checked_date"]))

    def test_a_missing_date_still_names_the_renamed_field(self):
        undated = {k: v for k, v in FORM.items() if k != "submitted_date"}
        refused = self.client.post("/check", data=undated, files={
            "pdf": ("b.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("วันที่ใช้คำนวณค่าปรับ", refused.json()["detail"])


class Update161UploadFieldNames(unittest.TestCase):
    """ชื่อช่องอัปโหลดใหม่ (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)"""

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    def test_the_two_slots_use_the_new_names_and_keep_their_tags(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        self.assertIn('ข้อมูลนักศึกษา (pdf. จากระบบ) <span class="tag">ไม่บังคับ</span>', html)
        self.assertIn('รูปเล่มอิเล็กทรอนิกส์ <span class="tag req">จำเป็น</span>', html)
        self.assertIn('<li data-sec="sec-files"><button type="button">รูปเล่มอิเล็กทรอนิกส์</button></li>', html)
        self.assertIn("ไฟล์ผลตรวจ Turnitin", html)

    def test_no_text_still_calls_them_by_the_old_names(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        for old in ("ไฟล์เล่มวิทยานิพนธ์", ">ไฟล์เล่ม<", "ไฟล์ eThesis PDF", "เติมจากไฟล์ eThesis",
                    "'ไฟล์ eThesis ระบุประเภทเล่ม", "ไฟล์ eThesis ใช้เติมแบบฟอร์ม", "อ่านจากไฟล์ eThesis"):
            self.assertNotIn(old, html, old)

    def test_the_source_system_is_still_called_ethesis(self):
        """ควบคุมเชิงลบ — คำว่า eThesis ที่หมายถึงระบบต้นทางคงไว้"""
        html = self.SOURCE.read_text(encoding="utf-8")
        for kept in ("ช่องที่ระบบเติมจาก eThesis",):
            self.assertIn(kept, html)



class Update1201CommitteeBoxNamesTheList(unittest.TestCase):
    """กล่องรายชื่อบอกชุด ไม่บอกแหล่งที่มา (อัปเดต 1.20.1 เจ้าของ 1 ธ.ค. 2569 "ก็แก้แค่ว่า เป็นรายชื่อชุดไหนพอ")

    รายชื่อมาจากไฟล์ eThesis หรือหน้า MIS ก็ได้ (1.20) — หัวกล่องเดิม "จาก eThesis" / "pdf. จากระบบ" ผิดเมื่อมาจาก MIS
    """

    HTML = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")

    def test_the_heading_has_no_source(self):
        box = self.HTML.split('<div id="committee-box"', 1)[1].split('<div id="committee-summary"', 1)[0]
        self.assertIn("<b>รายชื่อกรรมการ</b> (ใช้ตรวจชื่อและลำดับบนหน้าลงนาม)", box)
        self.assertIn("อ่านจากข้อมูลที่นำเข้า แก้ไม่ได้", box)
        self.assertIn("เล่มภาษาอังกฤษระบบจะถอดชื่อเป็นอังกฤษให้เองตอนตรวจ", box)
        for old in ("จาก eThesis", "pdf. จากระบบ", "อ่านจากข้อมูลนักศึกษา"):
            self.assertNotIn(old, box, old)

    def test_each_list_names_its_form(self):
        script = self.HTML.split("function renderCommitteeSummary(committees) {", 1)[1].split("\n}", 1)[0]
        self.assertIn("list('อาจารย์ที่ปรึกษา (บฑ.1)', committees.advisory)", script)
        self.assertIn("list('กรรมการสอบ (บฑ.2)', committees.exam)", script)
        self.assertIn("<b>กรรมการสอบ (บฑ.2)</b><div class=\"cm-row\">ไม่มีในข้อมูลที่นำเข้า", script)    # ชื่อชุดเดียวกัน

    def test_the_missing_note_is_on_its_own_line(self):
        """ข้อความ "ไม่มีในข้อมูลที่นำเข้า" อยู่ในแถวของตัวเองใต้หัวชุด (คลาสเดียวกับแถวรายชื่อ) ไม่ติดกับหัวชุด"""
        script = self.HTML.split("function renderCommitteeSummary(committees) {", 1)[1].split("\n}", 1)[0]
        note = script.split("? '", 1)[1].split("'\n", 1)[0]
        self.assertNotIn("</b>ไม่มี", note)
        self.assertIn('<div class="cm-row">ไม่มีในข้อมูลที่นำเข้า', note)
        self.assertIn('<div class="cm-row">', script.split("function list(", 1)[1])     # แถวรายชื่อใช้คลาสเดียวกัน

class AnIncompleteFormIsNeverChecked(unittest.TestCase):
    """ไม่ครบ = ไม่ตรวจ (เจ้าหน้าที่สั่ง ก.ย. 2569 "ถ้าไม่ครบ ต้องไม่ตรวจนะ")

    กันสามชั้น: เบราว์เซอร์ (required) · สคริปต์ก่อนส่ง (readyToCheck) · เซิร์ฟเวอร์ (/check ตอบ 400)
    หน้าจอบอกในแถบล่างว่าขาดขั้นไหน ช่องที่ขาดขึ้นกรอบแดง และเลื่อนไปช่องแรกให้
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    @classmethod
    def setUpClass(cls):
        cls.html = cls.SOURCE.read_text(encoding="utf-8")
        cls.client = TestClient(main.app)
        cls.client.post("/login", data={"password": "test-password", "next": "/"},
                        follow_redirects=False)

    def tearDown(self):
        with main.JOBS_LOCK:
            paths = [job.get("pdf_path") for job in main.JOBS.values()]
            main.JOBS.clear()
        for path in paths:
            main._remove_book(path)

    def test_the_script_checks_before_it_sends(self):
        handler = self.html.split("document.getElementById('f').addEventListener('submit'", 1)[1]
        guard = handler.index("if (!readyToCheck()) return;")
        self.assertLess(guard, handler.index("fetch('/check'"))

    def test_the_browser_still_enforces_required_fields(self):
        """ควบคุมเชิงลบ — ห้ามปิดการตรวจ required ของเบราว์เซอร์ (ชั้นแรก)"""
        form_tag = self.html.split('<form id="f"', 1)[1].split(">", 1)[0]
        self.assertNotIn("novalidate", form_tag)

    def test_reading_the_form_never_fires_invalid_events(self):
        """checkValidity() ยิงเหตุการณ์ invalid ทุกช่องที่ว่าง ซึ่งตัวดัก invalid ถือเป็นการกดตรวจเล่ม

        ของที่ commit ไปรอบแรกเรียก checkValidity() ในตัวนับความพร้อม ตัวดักจึงเรียกซ้ำวนไม่รู้จบ
        วัดในเบราว์เซอร์ได้ราว 1,950 ครั้งต่อวินาทีตั้งแต่เปิดหน้า ข้อความ "ยังกรอกไม่ครบ" ขึ้นเอง
        ทั้งที่ยังไม่ได้กด และหน้าจอถูกดึงกลับไปที่ช่องแรกที่ขาดตลอดเวลา
        """
        import re
        code = re.sub(r"//[^\n]*", "", self.html.split("<script>", 1)[1])
        self.assertNotIn(".checkValidity(", code)
        self.assertNotIn(".reportValidity(", code)
        self.assertIn("validity.valid", code)

    def test_the_bar_says_what_is_missing(self):
        self.assertIn('<p class="bar-msg" id="progress-msg" role="alert" hidden></p>', self.html)
        self.assertIn("addEventListener('invalid'", self.html)
        self.assertIn("'ยังกรอกไม่ครบ: '", self.html)

    def test_the_server_refuses_a_thai_book_without_thai_fields(self):
        form = {**FORM, "program_language": "thai"}
        response = self.client.post("/check", data=form,
                                    files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
        self.assertEqual(response.status_code, 400)
        detail = response.json()["detail"]
        self.assertIn("กรุณากรอกข้อมูลอ้างอิงให้ครบก่อนตรวจ", detail)
        self.assertEqual(main.JOBS, {})

    def test_the_server_refuses_a_missing_book_file(self):
        response = self.client.post("/check", data=FORM)
        self.assertGreaterEqual(response.status_code, 400)
        self.assertLess(response.status_code, 500)
        self.assertEqual(main.JOBS, {})

    def test_the_form_asks_for_the_working_dates(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ไม่กรอกสองช่องนี้ ไม่ตรวจ"

        required ทำให้ทั้งชิป "วันดำเนินการ" และการกดตรวจเล่มบังคับเองทั้งคู่
        """
        block = self.html.split('id="sec-dates"', 1)[1].split("</section>", 1)[0]
        self.assertIn('name="queue_date"', block)
        self.assertIn('name="checked_date"', block)
        # อัปเดต 1.4: เพิ่มวันที่ส่งเข้าระบบ (ใช้คิดค่าปรับ) เป็นช่องที่สาม
        self.assertIn('name="submitted_date"', block)
        self.assertEqual(block.count('type="date"'), 3)
        self.assertEqual(block.count(" required"), 3)
        self.assertIn('<li data-sec="sec-dates"><button type="button">วันดำเนินการ</button></li>', self.html)

    def test_the_working_dates_live_inside_the_first_card(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ย้ายเข้ามารวมกับหัวข้อที่ 1 แต่ลำดับใน checklist ยังคงเหมือนเดิม"

        ชิปยังเป็นขั้นสุดท้าย แต่ช่องอยู่ในการ์ดใบแรก จึงต้องไม่มี <section> ของตัวเองแล้ว
        """
        card = self.html.split('id="sec-files"', 1)[1].split("</section>", 1)[0]
        self.assertIn('id="sec-dates"', card)
        self.assertNotIn('class="panel" id="sec-dates"', self.html)
        steps = self.html.split('<ol class="progress"', 1)[1].split("</ol>", 1)[0]
        self.assertLess(steps.index('"sec-student"'), steps.index('"sec-dates"'))

    def test_a_step_owns_only_its_own_fields(self):
        """ขั้นที่ซ้อนอยู่ในการ์ดเดียวกันต้องไม่นับช่องของกันและกัน

        ถ้านับรวม ชิป "ไฟล์เล่ม" จะเขียวก็ต่อเมื่อกรอกวันที่ด้วย และตอนขาดข้อมูล
        จะขึ้นแดงสองชิปทั้งที่ช่องที่ขาดอยู่ในขั้นเดียว
        """
        code = self.html.split("function stepFields(sec)", 1)[1].split("}", 1)[0]
        self.assertIn("f.closest(own) === sec", code)
        self.assertNotIn("sec.contains(f)", self.html)

    def test_every_label_is_tied_to_its_field(self):
        """คลิกที่ป้ายต้องโฟกัสช่อง และโปรแกรมอ่านหน้าจอต้องอ่านชื่อช่องได้

        ของเดิมมีป้าย 13 ป้ายวางลอย ๆ ข้างช่อง (ไม่มี for) — คลิกที่ป้ายแล้วไม่เกิดอะไรขึ้น
        ผู้ใช้โปรแกรมอ่านหน้าจอได้ยินแค่ "ช่องกรอก" โดยไม่รู้ว่าช่องอะไร
        """
        from html.parser import HTMLParser
        controls = {"input", "select", "textarea"}

        class Scan(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids, self.labels, self._label = {}, [], None

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if attrs.get("id"):
                    self.ids[attrs["id"]] = tag
                if tag == "label":
                    self._label = {"for": attrs.get("for"), "wraps": False, "text": ""}
                    self.labels.append(self._label)
                elif tag in controls and self._label is not None:
                    self._label["wraps"] = True

            def handle_endtag(self, tag):
                if tag == "label":
                    self._label = None

            def handle_data(self, data):
                if self._label is not None:
                    self._label["text"] += data

        scan = Scan()
        scan.feed(self.client.get("/").text)
        loose = [label for label in scan.labels if not label["wraps"]]
        self.assertGreaterEqual(len(loose), 13)      # ป้ายลอยเดิมทั้ง 13 ยังอยู่ ไม่ได้ถูกลบทิ้งให้เทสต์ผ่านง่าย
        for label in loose:
            name = " ".join(label["text"].split())
            self.assertTrue(label["for"], f'ป้าย "{name}" ไม่ผูกกับช่องใดเลย')
            self.assertIn(scan.ids.get(label["for"]), controls,
                          f'ป้าย "{name}" ชี้ไปที่ id ที่ไม่ใช่ช่องกรอก: {label["for"]}')

    def test_the_two_dates_are_read_back_in_thai(self):
        """ช่องวันที่ของเบราว์เซอร์เรียงวัน/เดือนตามภาษาของเครื่อง — วันที่เข้าคิวเป็นตัวชี้แถวในชีท

        อ่านสลับวันกับเดือนเมื่อไหร่ก็เขียนผิดแถว ข้อความไทยใต้ช่องอ่านสลับไม่ได้ (ตัวฟังก์ชันมีเทสต์ใน
        tests/test_form_dates.js) ตรงนี้ล็อกการต่อสาย
        """
        for name in ("queue-date", "checked-date"):
            self.assertIn(f'id="{name}-th"', self.html)
            self.assertIn(f'aria-describedby="{name}-th"', self.html)
        code = self.html.split("function showDateEchoes()", 1)[1].split("\n}\n", 1)[0]
        # อ่านจากช่องซ่อน (ค่าที่ส่งเซิร์ฟเวอร์จริง) ตั้งแต่อัปเดต 1.6.2 ที่ช่องที่เห็นเป็น วว/ดด/ปปปป พ.ศ.
        self.assertIn("thaiDate(iso.value)", code)
        self.assertIn("addEventListener('pageshow', showDateEchoes)", self.html)

    def test_the_date_of_checking_is_filled_again_after_the_form_is_reset(self):
        """วัดในเบราว์เซอร์จริง: เปิดหน้ามาช่องวันที่ตรวจว่างเสมอ ทั้งที่โค้ดเติมวันนี้ไว้ตอนโหลด

        pageshow -> resetCheckForm() -> form.reset() ล้างทั้งฟอร์มทุกครั้งที่เข้าหน้านี้ (ตั้งใจ: เริ่มตรวจ
        เล่มใหม่) แต่ pageshow เกิดหลัง load จึงล้างค่าที่เพิ่งเติมทิ้งไปด้วย ต้องเติมซ้ำหลังล้าง และ listener
        ที่เติมต้องลงทะเบียนหลังตัวล้าง (ลำดับที่ลงทะเบียน = ลำดับที่ทำงาน)
        """
        reset = self.html.index("window.addEventListener('pageshow', resetCheckForm)")
        fill = self.html.index("window.addEventListener('pageshow', fillCheckedDate)")
        echo = self.html.index("window.addEventListener('pageshow', showDateEchoes)")
        self.assertLess(reset, fill)
        self.assertLess(fill, echo)          # ข้อความไทยต้องอ่านจากค่าที่เติมแล้ว

    def test_the_fixed_bars_never_cover_the_field_being_typed_in(self):
        """โฟกัสไล่ช่องทีละช่องบนจอ 1336x771 (ก่อนแก้) โดนแถบปักบน/ล่างบัง 8 จาก 19 ช่อง

        - ระยะเผื่อต้องตั้งที่ html ไม่ใช่ที่ตัวช่อง: textarea เบราว์เซอร์เลื่อนเฉพาะเคอร์เซอร์ให้พ้นขอบ
          ไม่สนระยะเผื่อของตัวช่อง (ชื่อเรื่องสองช่องยังโดนบังอยู่หลังลองตั้งที่ตัวช่อง)
        - ด้านล่างตามความสูงจริงของแถบ (77px ที่จอกว้าง แต่ 127px ที่จอโทรศัพท์)
        - .panel ต้องไม่มี scroll-margin-top ของตัวเองอีก ไม่งั้นบวกซ้อนกับ html เป็นสองเท่า
        """
        import re
        css = re.sub(r"/\*.*?\*/", "", self.html.split("<style>", 1)[1].split("</style>", 1)[0], flags=re.S)
        root = re.search(r"(?<![\w.#-])html\s*\{([^{}]*)\}", css).group(1)
        self.assertRegex(root, r"scroll-padding-top\s*:\s*84px")
        self.assertRegex(root, r"scroll-padding-bottom\s*:\s*var\(--bar-space\s*,\s*120px\)")
        panel = re.search(r"\.panel\s*\{([^{}]*)\}", css).group(1)
        self.assertNotIn("scroll-margin", panel)
        self.assertNotRegex(css, r"(input|select|textarea)[^{}]*\{[^{}]*scroll-margin")
        code = self.html.split("function trackBarSpace()", 1)[1].split("})();", 1)[0]
        self.assertIn("'--bar-space'", code)
        self.assertIn("bar.offsetHeight", code)
        self.assertIn("new ResizeObserver(update).observe(bar)", code)

    def test_the_date_of_checking_starts_at_today(self):
        """ต้องคิดจากเวลาในเครื่อง — toISOString เป็น UTC ซึ่งตอนเช้าบ้านเรายังเป็นเมื่อวาน"""
        code = self.html.split("function fillCheckedDate()", 1)[1].split("\n};\n", 1)[0]
        self.assertIn("now.getFullYear()", code)
        self.assertNotIn("toISOString", code)

    def test_the_server_refuses_a_book_without_the_working_dates(self):
        form = {k: v for k, v in FORM.items() if k not in ("queue_date", "checked_date")}
        response = self.client.post("/check", data=form,
                                    files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
        self.assertEqual(response.status_code, 400)
        self.assertIn("วันดำเนินการ", response.json()["detail"])
        self.assertEqual(main.JOBS, {})

    def test_the_server_refuses_a_date_it_cannot_read(self):
        """"3/9/2026" ตีความได้ทั้งวันที่ 3 กันยายน และวันที่ 9 มีนาคม — ห้ามเดา"""
        form = {**FORM, "queue_date": "3/9/2026"}
        response = self.client.post("/check", data=form,
                                    files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(main.JOBS, {})

    def test_the_dates_ride_along_with_the_job(self):
        response = self.client.post("/check", data=FORM,
                                    files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
        self.assertEqual(response.status_code, 200)
        job = main._get_job(response.json()["job_id"])
        self.assertEqual(job["queue_date"], FORM["queue_date"])
        self.assertEqual(job["checked_date"], FORM["checked_date"])

    def test_every_checklist_step_points_at_a_real_section(self):
        import re
        steps = re.findall(r'<li data-sec="([^"]+)">', self.html)
        self.assertEqual(steps, ["sec-files", "sec-type", "sec-title", "sec-student",
                                 "sec-dates"])
        for sec in steps:
            self.assertIn(f'id="{sec}"', self.html)


class TheDocumentTypeFollowsWhatStaffSelected(unittest.TestCase):
    """ระบบตรวจตามประเภทเล่มที่เจ้าหน้าที่เลือกในแบบฟอร์มเสมอ (เจ้าหน้าที่สั่ง ก.ย. 2569)

    "ถ้าข้อมูลที่อ่านมา แล้วเจ้าหน้าที่เปลี่ยนด้วยมือ ให้เชื่อเจ้าหน้าที่ และดำเนินการตรวจ" —
    เล่ม 6237950 PHPH/M ไฟล์ eThesis อ่านได้ "วิทยานิพนธ์" แต่เจ้าหน้าที่แจ้งว่าเป็นสารนิพนธ์
    ค่าจากไฟล์ใช้เติมฟอร์มเท่านั้น และติดไปกับผลตรวจเป็นข้อมูลประกอบเมื่อต่างจากที่เลือก
    """

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"

    @classmethod
    def setUpClass(cls):
        cls.html = cls.SOURCE.read_text(encoding="utf-8")
        cls.client = TestClient(main.app)
        cls.client.post("/login", data={"password": "test-password", "next": "/"},
                        follow_redirects=False)

    def tearDown(self):
        with main.JOBS_LOCK:
            paths = [job.get("pdf_path") for job in main.JOBS.values()]
            main.JOBS.clear()
        for path in paths:
            main._remove_book(path)

    def _approved_type(self, key="doc_type", **fields):
        seen = []

        def capture(path, approved, **kwargs):
            seen.append(approved.get(key))
            raise RuntimeError("stop")

        with mock.patch.object(main, "run_check", side_effect=capture):
            response = self.client.post("/check", data={**FORM, **fields},
                                        files={"pdf": ("b.pdf", make_pdf(), "application/pdf"), **turnitin_file()})
            if response.status_code != 200:
                return response.status_code
            job_id = response.json()["job_id"]
            for _ in range(500):
                job = main._get_job(job_id)
                if job and job["done"]:
                    break
                time.sleep(0.01)
        return seen[0]

    def test_the_selected_type_wins_over_the_file(self):
        self.assertEqual(self._approved_type(doc_type="INDEPENDENT STUDY",
                                             ethesis_doc_type="THEMATIC PAPER"), "INDEPENDENT STUDY")

    def test_the_value_read_from_the_file_goes_along_as_context(self):
        """ต่างจากที่เลือก = ขึ้นในตารางผลเทียบให้เจ้าหน้าที่เห็นว่าไฟล์เขียนอะไร"""
        self.assertEqual(self._approved_type("doc_type_ethesis", doc_type="INDEPENDENT STUDY",
                                             ethesis_doc_type="THEMATIC PAPER"), "THEMATIC PAPER")

    def test_the_dropdown_is_used_when_the_file_gives_no_type(self):
        """ควบคุมเชิงบวก — ไม่มีค่าจากไฟล์ ช่องที่เลือกยังใช้งานได้ตามเดิม"""
        self.assertEqual(self._approved_type(doc_type="INDEPENDENT STUDY"), "INDEPENDENT STUDY")

    def test_an_unknown_type_from_the_file_is_refused(self):
        self.assertEqual(self._approved_type(ethesis_doc_type="DISSERTATION"), 400)

    def test_the_page_sends_the_type_from_the_file(self):
        self.assertIn('<input type="hidden" name="ethesis_doc_type" id="ethesis-doc-type">', self.html)
        self.assertIn("'ethesis-doc-type'", self.html.split("const HIDDEN_IMPORT_FIELDS", 1)[1]
                      .split("\n", 1)[0])

    SCRIPT = r"""
const vm = require('vm');
const opts = [{value: '', defaultSelected: true, textContent: 'กรุณาเลือกประเภทเล่ม'},
              {value: 'THESIS', textContent: 'วิทยานิพนธ์ (Thesis)'},
              {value: 'THEMATIC PAPER', textContent: 'สารนิพนธ์ (Thematic Paper)'},
              {value: 'INDEPENDENT STUDY', textContent: 'การค้นคว้าอิสระ (Independent Study)'}];
const select = {tagName: 'SELECT', options: opts, selectedIndex: 0,
  get value() { return opts[this.selectedIndex].value; },
  set value(v) { const i = opts.findIndex(o => o.value === v); this.selectedIndex = i < 0 ? 0 : i; },
  classList: {add() {}, remove() {}}, dispatchEvent() {}};
const fields = {'ethesis-doc-type': {value: ''}, 'doc-type-note': {hidden: true, textContent: ''}};
global.Event = class { constructor(type) { this.type = type; } };
// การพับการ์ด (อัปเดต 2.5) อยู่ท้ายสคริปต์ นอกช่วงที่เทสต์นี้ดึงมา — ไม่มีการ์ดในหน้าจำลองนี้ให้พับ (tests/test_form_fold.js เทสต์แยก)
global.syncFolds = () => {};
global.document = {
  getElementById: id => fields[id] || null,
  querySelectorAll: () => [],
  querySelector: sel => (/name="doc_type"/.test(sel) ? select : null)
};
vm.runInThisContext(require('fs').readFileSync(0, 'utf8'));
const note = () => [fields['ethesis-doc-type'].value, fields['doc-type-note'].hidden,
                    fields['doc-type-note'].textContent];
const out = {};
applyParsed({doc_type: 'THEMATIC PAPER'});
out.imported = note();
select.value = 'INDEPENDENT STUDY';
updateDocTypeNote();
out.changed = note();
clearImportedFields();
out.cleared = note();
console.log(JSON.stringify(out));
"""

    @unittest.skipUnless(shutil.which("node"), "ไม่มี node ในเครื่องนี้")
    def test_the_page_says_so_when_the_dropdown_differs_from_the_file(self):
        start = self.html.index("const IMPORT_LABELS")
        end = self.html.index("// ---- กล่องลากวางไฟล์ (คลิกก็ได้ ลากมาวางก็ได้) ----")
        run = subprocess.run(["node", "-e", self.SCRIPT], input=self.html[start:end],
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)
        # นำเข้าแล้วช่องตรงกับไฟล์ — ไม่มีข้อความเตือน
        self.assertEqual(out["imported"], ["THEMATIC PAPER", True, ""])
        # เปลี่ยนช่องให้ต่างจากไฟล์ — บอกว่าระบบยังเทียบกับประเภทตามไฟล์
        self.assertEqual(out["changed"][:2], ["THEMATIC PAPER", False])
        self.assertIn("สารนิพนธ์ (Thematic Paper)", out["changed"][2])
        self.assertIn("ระบบจะตรวจเล่มตามประเภทที่เลือกไว้", out["changed"][2])
        # เริ่มเล่มใหม่ — ค่าจากไฟล์เดิมต้องไม่ค้าง
        self.assertEqual(out["cleared"], ["", True, ""])

    def test_the_dropdown_change_updates_the_note(self):
        self.assertIn("document.querySelector('select[name=\"doc_type\"]')"
                      ".addEventListener('change', updateDocTypeNote);", self.html)


class TheReportPageKeepsItsNewLayout(unittest.TestCase):
    """หน้ารายงานออกแบบใหม่ (ก.ย. 2569): แถบบน · การ์ดผลตรวจ · การ์ดแยกทีละส่วน หัวการ์ดมีสีตามเรื่อง"""

    @classmethod
    def setUpClass(cls):
        import checker
        report = {"verdict": "ผ่าน", "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []},
                  "info": [{"topic": "t", "detail": "d"}], "human_checklist": [{"item": "i", "why": "w"}],
                  "not_checked": ["x"], "verification": [{"topic": "ชื่อเรื่อง", "checks": [{"location": "หน้าปก", "status": "pass"}]}],
                  "section_order": checker.SUMMARY_SECTION_ORDER, "staff_findings": list(checker.STAFF_CHECKS),
                  "plain_summary": "ผลการตรวจ: ผ่าน", "context": {}}
        with main.JOBS_LOCK:
            main.JOBS["layout"] = {"stage": "done", "done": True, "error": None, "report": report,
                                   "pdf_name": "b.pdf", "approved": {}, "ts": time.time()}
        client = TestClient(main.app)
        client.post("/login", data={"password": "test-password", "next": "/"}, follow_redirects=False)
        cls.html = client.get("/result/layout").text
        with main.JOBS_LOCK:
            main.JOBS.pop("layout", None)

    def test_the_top_bar_has_the_language_switch_and_a_new_check_link(self):
        top = self.html.split('<header class="topbar">', 1)[1].split("</header>", 1)[0]
        self.assertIn('id="langbtn"', top)
        self.assertIn('class="top-new" href="/"', top)
        self.assertIn('action="/logout"', top)

    def test_every_section_card_has_a_colour(self):
        import re
        cards = re.findall(r'<section class="panel ([^"]+)"', self.html)
        self.assertIn("result-card", cards)
        for tone in ("tone-blue", "tone-purple", "tone-lavender", "tone-teal", "tone-slate"):
            self.assertIn(tone, cards)
        self.assertEqual(sum(c.startswith("zone-panel") for c in cards), 3)

    def test_an_empty_zone_can_turn_grey(self):
        """หัวโซนที่ไม่มีข้อเป็นสีเทาด้วย :has(> .empty) — .empty ต้องเป็นลูกตรงของการ์ด"""
        self.assertIn(".zone-panel:has(> .empty)", self.html)
        zone = self.html.split('<section class="panel zone-panel RED">', 1)[1].split("</section>", 1)[0]
        self.assertRegex(zone, r'</h2>\s*<div class="empty"')

    def test_the_result_card_follows_the_verdict(self):
        for kind in ("fail", "pass", "pending"):
            self.assertIn(f".result-card:has(.verdict-pill.{kind})", self.html)

    def test_printing_does_not_push_whole_cards_to_a_new_page(self):
        """เจ้าหน้าที่บันทึกรายงานเป็น PDF — การ์ดทั้งใบห้าม break-inside:avoid

        ตอนออกแบบใหม่รอบแรกตั้งไว้ การ์ดที่ไม่พอดีหน้าถูกดันไปหน้าใหม่ทั้งใบ ทิ้งที่ว่างครึ่งหน้า
        เล่ม M.C.T.M. จากเดิมพิมพ์ 5 หน้า (A4) กลายเป็น 7 หน้า กันไว้ได้แค่ก้อนเล็ก (ข้อ/แถว)
        """
        import re
        css = re.sub(r"/\*.*?\*/", "", self.html.split("<style>", 1)[1].split("</style>", 1)[0], flags=re.S)
        whole_cards = {".panel", ".copybox", ".zone-panel", ".cat-group", ".vf-group"}
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            if re.search(r"break-inside\s*:\s*avoid", body):
                names = {s.strip() for s in selectors.split(",")}
                self.assertFalse(names & whole_cards, selectors.strip())
        # หัวการ์ดไม่ค้างท้ายหน้าโดยไม่มีเนื้อหาตามมา
        self.assertRegex(css, r"\.panel > h2\.sec[^{}]*\{[^{}]*break-after\s*:\s*avoid")
        # ชุดบีบระยะตอนพิมพ์ต้องมาหลังชุดจอเล็ก — กระดาษ A4 หักขอบแล้วตกช่วง max-width:720px ได้
        self.assertGreater(css.rindex("@media print"), css.index("@media (max-width:720px)"))


class TheCheckedBookCanBeOpenedFromTheReport(unittest.TestCase):
    """เปิดไฟล์รูปเล่มที่ตรวจได้จากหน้ารายงาน (เจ้าหน้าที่ขอ ก.ย. 2569)

    "ในหน้าสรุปผล สามารถเพิ่มให้ดูไฟล์รูปเล่มที่แนบได้ไหม" — ของเดิมลบไฟล์ทันทีที่ตรวจเสร็จ
    ตอนนี้ไฟล์อยู่เท่าอายุผลตรวจ อยู่หลังด่านล็อกอิน และลบตามเมื่อผลตรวจถูกทิ้งหรือเกินงบดิสก์
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        response = cls.client.post(
            "/login", data={"password": "test-password", "next": "/"},
            follow_redirects=False)
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            paths = [job.get("pdf_path") for job in main.JOBS.values()]
            main.JOBS.clear()
        for path in paths:
            main._remove_book(path)

    def _check(self, content, name="readable.pdf"):
        response = self.client.post(
            "/check", data=FORM, files={"pdf": (name, content, "application/pdf"), **turnitin_file()})
        self.assertEqual(response.status_code, 200, response.text)
        job_id = response.json()["job_id"]
        # อัปเดต 1.4: หน้าผลตรวจเปิดได้หลังตรวจหน้าลงนามแล้ว — ตอบแบบเจ้าหน้าที่ (ทุกชุดดูแล้ว ทุกข้อผ่าน)
        answered = self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS)
        self.assertEqual(answered.status_code, 200, answered.text)
        for _ in range(500):
            job = main._get_job(job_id)
            if job and job["done"]:
                return job_id
            time.sleep(0.01)
        self.fail("check did not finish")

    def _put(self, key, age_seconds, size=100):
        main.BOOKS_DIR.mkdir(parents=True, exist_ok=True)
        path = main.BOOKS_DIR / f"{main.BOOK_PREFIX}{key}.pdf"
        path.write_bytes(b"%PDF-1.4\n" + b"x" * (size - 9))
        with main.JOBS_LOCK:
            main.JOBS[key] = {"stage": "เสร็จ", "done": True, "error": None,
                              "report": {}, "pdf_name": f"{key}.pdf", "approved": {},
                              "pdf_path": str(path), "ts": time.time() - age_seconds}
        return path

    def test_the_report_opens_the_same_file_that_was_checked(self):
        content = make_pdf()
        job_id = self._check(content)
        page = self.client.get(f"/result/{job_id}")
        self.assertIn(f'href="/book/{job_id}" target="_blank" rel="noopener"', page.text)
        response = self.client.get(f"/book/{job_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertEqual(response.content, content)
        # inline = เปิดในแท็บ ไม่ใช่ดาวน์โหลด และห้ามแคชงานที่ยังไม่เผยแพร่
        self.assertTrue(response.headers["content-disposition"].startswith("inline"))
        self.assertIn("no-store", response.headers["cache-control"])

    def test_the_button_has_both_languages(self):
        job_id = self._check(make_pdf())
        page = self.client.get(f"/result/{job_id}").text
        self.assertIn('data-th="📄 เปิดดูไฟล์รูปเล่ม" data-en="📄 Open the thesis file"', page)

    def test_a_thai_file_name_is_kept(self):
        job_id = self._check(make_pdf(), name="เล่มที่ 4.pdf")
        disposition = self.client.get(f"/book/{job_id}").headers["content-disposition"]
        self.assertIn("filename*=utf-8''", disposition)
        self.assertIn("%E0%B9%80%E0%B8%A5%E0%B9%88%E0%B8%A1", disposition)   # "เล่ม"

    def test_the_file_needs_a_login(self):
        job_id = self._check(make_pdf())
        stranger = TestClient(main.app)
        response = stranger.get(f"/book/{job_id}", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["location"].startswith("/login"))

    def test_an_unknown_job_says_the_file_is_gone(self):
        response = self.client.get("/book/does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertIn("ไม่พบไฟล์รูปเล่มแล้ว", response.text)

    def test_no_button_when_the_file_is_gone(self):
        path = self._put("gone", 10)
        path.unlink()
        with main.JOBS_LOCK:
            main.JOBS["gone"]["report"] = {
                "verdict": "ผ่าน", "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []},
                "info": [], "human_checklist": [], "not_checked": []}
        page = self.client.get("/result/gone")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("/book/gone", page.text)

    def test_the_file_goes_when_the_result_goes(self):
        path = self._put("old", main.JOB_TTL + 60)
        main._prune_jobs()
        self.assertNotIn("old", main.JOBS)
        self.assertFalse(path.exists())

    def test_an_hour_old_file_is_kept(self):
        path = self._put("recent", 3600)
        main._prune_jobs()
        self.assertTrue(path.exists())

    def test_the_disk_budget_drops_the_oldest_file_but_keeps_the_report(self):
        paths = {key: self._put(key, age) for key, age in (("a", 300), ("b", 200), ("c", 100))}
        with mock.patch.object(main, "MAX_KEPT_BOOKS_BYTES", 250):
            main._prune_jobs()
        self.assertTrue(paths["c"].exists())
        self.assertTrue(paths["b"].exists())
        self.assertFalse(paths["a"].exists())
        self.assertIn("a", main.JOBS)
        self.assertIsNone(main.JOBS["a"]["pdf_path"])

    def test_a_failed_check_does_not_keep_the_file(self):
        with mock.patch.object(main, "run_check", side_effect=RuntimeError("boom")):
            job_id = self._check(make_pdf())
        job = main._get_job(job_id)
        self.assertTrue(job["error"])
        self.assertIsNone(job["pdf_path"])
        self.assertEqual(self.client.get(f"/book/{job_id}").status_code, 404)

    def test_the_upload_lands_in_the_books_folder(self):
        job_id = self._check(make_pdf())
        path = Path(main._get_job(job_id)["pdf_path"])
        self.assertEqual(path.parent, main.BOOKS_DIR)
        self.assertTrue(path.name.startswith(main.BOOK_PREFIX))

    def test_an_expired_file_cannot_be_opened_without_a_new_check(self):
        """bug test ก.ย. 2569: เดิมทิ้งของหมดอายุเฉพาะตอนมีคนกดตรวจเล่มใหม่

        ถ้าไม่มีใครตรวจต่อ ไฟล์วิทยานิพนธ์ยังเปิดผ่าน /book ได้เกิน 12 ชั่วโมงที่บอกไว้
        """
        path = self._put("stale", main.JOB_TTL + 60)
        self.assertEqual(self.client.get("/book/stale").status_code, 404)
        self.assertFalse(path.exists())

    def test_an_expired_report_cannot_be_opened_either(self):
        self._put("stale", main.JOB_TTL + 60)
        self.assertEqual(self.client.get("/result/stale").status_code, 404)

    def test_a_sweeper_runs_on_its_own(self):
        """ไม่มีใครเปิดหน้าไหนเลย ไฟล์ก็ต้องถูกลบตามเวลา"""
        names = {thread.name for thread in main.threading.enumerate()}
        self.assertIn("book-sweeper", names)
        self.assertLessEqual(main.BOOK_SWEEP_SECONDS, 3600)

    def test_an_orphan_file_is_swept_but_an_upload_in_progress_is_not(self):
        main.BOOKS_DIR.mkdir(parents=True, exist_ok=True)
        orphan = main.BOOKS_DIR / f"{main.BOOK_PREFIX}orphan.pdf"
        uploading = main.BOOKS_DIR / f"{main.BOOK_PREFIX}uploading.pdf"
        for path in (orphan, uploading):
            path.write_bytes(b"%PDF-1.4\n")
        old = time.time() - main.ORPHAN_BOOK_SECONDS - 60
        os.utime(orphan, (old, old))
        try:
            main._prune_jobs()
            self.assertFalse(orphan.exists())
            self.assertTrue(uploading.exists())
        finally:
            main._remove_book(uploading)

    def _run_folder(self, name, age_seconds):
        folder = main.BOOKS_ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        book = folder / f"{main.BOOK_PREFIX}x.pdf"
        book.write_bytes(b"%PDF-1.4\n")
        stamp = time.time() - age_seconds
        os.utime(book, (stamp, stamp))
        os.utime(folder, (stamp, stamp))
        return folder, book

    def test_leftovers_from_a_finished_run_are_cleared(self):
        folder, book = self._run_folder("run-finished-test", main.ORPHAN_BOOK_SECONDS + 60)
        main._clear_leftover_books()
        self.assertFalse(book.exists())
        self.assertFalse(folder.exists())

    def test_another_running_process_keeps_its_books(self):
        """bug test ก.ย. 2569: รันเทสต์ขณะเซิร์ฟเวอร์เปิดอยู่ ไฟล์ของเซิร์ฟเวอร์หาย 2 ใน 3 ไฟล์

        เดิมทุก process ใช้โฟลเดอร์เดียวกัน และตอนเริ่มลบ book-*.pdf ทิ้งทั้งหมด
        """
        folder, book = self._run_folder("run-alive-test", 60)
        try:
            main._clear_leftover_books()
            self.assertTrue(book.exists())
        finally:
            main._remove_book_folder(folder)

    def test_an_idle_but_running_process_is_not_mistaken_for_a_finished_one(self):
        """ไม่มีใครอัปโหลดเกินชั่วโมง ไม่ได้แปลว่า process จบแล้ว — heartbeat แตะโฟลเดอร์ทุกรอบ"""
        stamp = time.time() - main.ORPHAN_BOOK_SECONDS - 60
        os.utime(main.BOOKS_DIR, (stamp, stamp))
        main._heartbeat()
        self.assertLess(time.time() - main.BOOKS_DIR.stat().st_mtime, 60)
        self.assertLess(main.BOOK_SWEEP_SECONDS, main.ORPHAN_BOOK_SECONDS)

    def test_our_own_folder_is_never_cleared_as_a_leftover(self):
        path = self._put("mine", 10)
        stamp = time.time() - main.ORPHAN_BOOK_SECONDS - 60
        os.utime(main.BOOKS_DIR, (stamp, stamp))
        os.utime(path, (stamp, stamp))
        main._clear_leftover_books()
        self.assertTrue(path.exists())
        main._heartbeat()

    def test_each_process_gets_its_own_folder(self):
        self.assertEqual(main.BOOKS_DIR.parent, main.BOOKS_ROOT)
        self.assertTrue(main.BOOKS_DIR.name.startswith("run-"))

    def test_a_process_that_exits_cleans_up_its_own_books(self):
        """Render ส่ง SIGTERM ตอน deploy ใหม่ ปิดตามปกติแล้วไฟล์ต้องไม่ค้างรอตัวกวาด"""
        script = ("import main; p = main.BOOKS_DIR / (main.BOOK_PREFIX + 'x.pdf'); "
                  "p.write_bytes(b'%PDF-1.4'); print(main.BOOKS_DIR)")
        run = subprocess.run([sys.executable, "-c", script], cwd=Path(main.__file__).parent,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-500:])
        folder = Path(run.stdout.strip().splitlines()[-1])
        self.assertEqual(folder.parent, main.BOOKS_ROOT)
        self.assertFalse(folder.exists())

    def test_files_from_before_the_split_are_cleared_but_nothing_else(self):
        main.BOOKS_ROOT.mkdir(parents=True, exist_ok=True)
        ours = main.BOOKS_ROOT / f"{main.BOOK_PREFIX}leftover.pdf"
        other = main.BOOKS_ROOT / "not-ours.pdf"
        ours.write_bytes(b"%PDF-1.4\n")
        other.write_bytes(b"%PDF-1.4\n")
        try:
            main._clear_leftover_books()
            self.assertFalse(ours.exists())
            self.assertTrue(other.exists())
        finally:
            other.unlink(missing_ok=True)


class SavingTheResultToTheSheet(unittest.TestCase):
    """ปุ่ม "บันทึกลงชีท" — ไม่บังคับกด แต่กดแล้วต้องไปถึงชีทจริง (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ปลายทางจริงคือ Apps Script ที่ติดอยู่กับชีท เทสต์ชุดนี้แทนที่ตัวยิง webhook
    ด้วยของปลอม เพื่อดูว่า "ส่งอะไรออกไป" และ "ตอบอะไรกลับหน้าเว็บ"
    """

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        response = cls.client.post("/login", data={"password": "test-password", "next": "/"},
                                   follow_redirects=False)
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.clear()

    def _seed(self, red=(), orange=(), queue="2026-09-20", checked="2026-09-24"):
        import checker
        rep = checker.Report()
        for location, found, rule in red:
            rep.add("RED", "front_matter", location, found, "ควรเป็น X", "", rule)
        for location, found, rule in orange:
            rep.add("ORANGE", "front_matter", location, found, "ควรเป็น X", "", rule)
        with main.JOBS_LOCK:
            main.JOBS["sheet"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "thai"}),
                "pdf_name": "book.pdf", "approved": {"student_id": "6736605 NSCN/M"},
                # กรอกไว้ตั้งแต่หน้าแบบฟอร์ม (ขั้น "วันดำเนินการ") ไม่ได้ถามซ้ำในหน้ารายงาน
                "queue_date": queue, "checked_date": checked,
                "ts": time.time(),
            }
        return "sheet"

    def _save(self, answer=None, raises=None, **payload):
        sent = {}

        def fake_post(body):
            sent.update(body)
            if raises:
                raise raises
            return answer or {"ok": True, "tab": "กย69", "row": 12}

        seeded = ("red", "orange", "queue", "checked")
        job = self._seed(**{k: v for k, v in payload.items() if k in seeded})
        body = {k: v for k, v in payload.items() if k not in seeded}
        # หัวข้อของเจ้าหน้าที่ต้องกดครบก่อนถึงจะบันทึกได้ (เจ้าหน้าที่สั่ง ก.ย. 2569)
        # เทสต์ที่ไม่ได้สนใจเรื่องนี้จึงกดค่าเริ่มต้นให้ครบไว้ก่อน
        body.setdefault("staff", ["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"])
        with mock.patch.object(main, "SHEET_ENABLED", True), \
             mock.patch.object(main, "SHEET_WEBHOOK_URL",
                               "https://script.google.com/macros/s/TEST-DEPLOY/exec"), \
             mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "secret-token"), \
             mock.patch.object(main, "_post_to_sheet", fake_post):
            response = self.client.post(f"/sheet/{job}", json=body)
        return response, sent

    def test_a_clean_book_is_sent_as_finished(self):
        response, sent = self._save()
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(sent["student_id"], "6736605 NSCN/M")
        self.assertEqual(sent["decision"], "เสร็จสิ้น")
        self.assertEqual(sent["pass_or_not"], 0)
        self.assertEqual(set(sent["flags"].values()), {False})

    def test_the_release_number_is_sent_for_the_new_column(self):
        """อัปเดต 2.5: คอลัมน์ "รุ่นระบบ" — ส่งเลขรุ่นเป็นข้อความ (2.10 ต้องไม่กลายเป็น 2.1) ไม่มีเลขรุ่นใช้เลข commit"""
        with mock.patch.object(main, "APP_RELEASE", "2.10"), mock.patch.object(main, "APP_VERSION", "abc1234"):
            response, sent = self._save()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sent["app_release"], "2.10")
        self.assertIsInstance(sent["app_release"], str)
        with mock.patch.object(main, "APP_RELEASE", ""), mock.patch.object(main, "APP_VERSION", "abc1234"):
            _response, sent = self._save()
        self.assertEqual(sent["app_release"], "abc1234")

    def test_a_tab_without_the_release_column_still_saves(self):
        """สคริปต์ในชีทบอกว่าแท็บนี้ไม่มีหัว "รุ่นระบบ" — บันทึกสำเร็จ และหน้ารายงานได้ชื่อช่องที่ข้ามไปบอกเจ้าหน้าที่"""
        response, _sent = self._save(answer={"ok": True, "tab": "ธค69", "row": 12, "missing": ["รุ่นระบบ"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["missing"], ["รุ่นระบบ"])

    def test_an_old_sheet_script_that_ignores_the_release_still_saves(self):
        """ระบบใหม่ + สคริปต์ในชีทรุ่นเก่า (ไม่รู้จัก app_release ตอบแบบเดิม ไม่มี missing) — บันทึกสำเร็จเหมือนเดิม"""
        response, sent = self._save(answer={"ok": True, "tab": "กย69", "row": 12, "script_version": "2026-09-27.2"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("app_release", sent)
        self.assertTrue(response.json()["stale_script"])          # เตือนให้ deploy สคริปต์ใหม่ตามเดิม

    def test_the_defects_decide_which_columns_are_ticked(self):
        _response, sent = self._save(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        self.assertEqual(sent["decision"], "ส่งกลับแก้ไข")
        self.assertEqual(sent["pass_or_not"], 1)
        self.assertEqual({k for k, v in sent["flags"].items() if v}, {"Cover"})

    def test_the_details_sent_are_the_text_the_student_gets(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้เก็บรายละเอียดที่ส่งให้นักศึกษาแก้ไขลงชีทด้วย

        ต้องเป็นข้อความชุดเดียวกับปุ่ม "คัดลอก" ไม่ใช่ข้อความที่คิดขึ้นใหม่อีกชุด
        """
        import checker
        _response, sent = self._save(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง",
                                           "FORM.APPROVED_MATCH")])
        report = main.JOBS["sheet"]["report"]
        self.assertEqual(sent["details"], checker.plain_summary(
            report, [], [], ["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"],
            with_verdict=False, with_closing=False))
        self.assertIn("ชื่อเรื่องไม่ตรง", sent["details"])
        # "ไม่เอาข้อความค่าปรับ กับ ผลการตรวจ: ไม่ผ่าน" (เจ้าหน้าที่สั่ง ก.ย. 2569)
        self.assertNotIn("ผลการตรวจ", sent["details"])
        self.assertNotIn("ค่าปรับ", sent["details"])

    def test_a_finished_book_sends_no_details(self):
        """"บันทึกแค่เฉพาะเล่มที่ส่งกลับแก้ไข" — และว่างแปลว่าไม่ต้องแตะช่องนั้นในชีท"""
        _response, sent = self._save()
        self.assertEqual(sent["decision"], "เสร็จสิ้น")
        self.assertEqual(sent["details"], "")

    def test_an_english_report_saves_the_english_details(self):
        """เจ้าหน้าที่เจอจริง (ก.ย. 2569): หน้าจอเป็นอังกฤษ แต่ชีทได้ภาษาไทย

        คำแปลทำที่หน้าเว็บ หน้าเว็บจึงแนบฉบับที่แปลแล้วมา และชีทต้องได้ฉบับนั้น
        """
        english = ("Please fix all 1 item(s) as follows\n\nCover page\n"
                   "1. The thesis title does not match the approved data")
        _response, sent = self._save(
            red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")],
            lang="en", details_en=english)
        self.assertEqual(sent["decision"], "ส่งกลับแก้ไข")
        self.assertEqual(sent["details"], english)

    def test_english_details_that_do_not_match_the_defects_are_not_trusted(self):
        """จำนวนข้อไม่เท่ากับที่เซิร์ฟเวอร์คิดเอง = ใช้ฉบับไทย ชีทต้องไม่ขัดกับผลตรวจ"""
        import checker
        red = [("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")]
        staff = ["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"]
        for english in ("Please fix all 2 item(s)\n\nCover page\n1. One\n2. Two",
                        "Nothing to fix", "", "x" * 50000):
            _response, sent = self._save(red=red, lang="en", details_en=english)
            thai = checker.sheet_row(main.JOBS["sheet"]["report"], [], [], staff)["details"]
            self.assertTrue(thai)
            self.assertEqual(sent["details"], thai, english[:30])
        # ไม่ได้บอกว่าเป็นหน้าอังกฤษ ก็ไม่รับข้อความจากหน้าเว็บ
        _response, sent = self._save(red=red, details_en="Cover page\n1. One")
        self.assertIn("ชื่อเรื่องไม่ตรง", sent["details"])

    def test_a_finished_book_stays_empty_even_with_english_text(self):
        _response, sent = self._save(lang="en", details_en="Cover page\n1. One")
        self.assertEqual(sent["decision"], "เสร็จสิ้น")
        self.assertEqual(sent["details"], "")

    def test_the_summary_endpoint_hands_out_the_text_for_the_sheet(self):
        """หน้าอังกฤษขอข้อความชุดของชีทจากที่นี่ไปแปล ต้องเป็นชุดเดียวกับที่จะบันทึก"""
        import checker
        job = self._seed(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        staff = ["SIGNATURE_LAYOUT_OK", "LATE_FEE_NONE"]
        data = self.client.post(f"/summary/{job}", json={"staff": staff}).json()
        self.assertEqual(data["details"], checker.sheet_row(
            main.JOBS[job]["report"], [], [], staff)["details"])
        self.assertNotIn("ผลการตรวจ", data["details"])
        # ข้อความที่ส่งนักศึกษาก็ไม่มี "ผลการตรวจ: ไม่ผ่าน" แล้ว (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
        # ต่างจากช่องในชีทแค่ย่อหน้าปิดท้าย (ค่าปรับ วิธีส่งกลับ ช่องทางติดต่อ)
        self.assertNotIn("ผลการตรวจ", data["plain"])
        self.assertTrue(data["plain"].startswith(data["details"] + chr(10)))
        self.assertIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", data["plain"])

    def test_an_out_of_date_script_in_the_sheet_is_reported(self):
        """Apps Script ไม่อัปเดต URL เดิมให้เอง — ต้องบอกตอนกด ไม่ใช่ให้ไปเจอเอง

        เจ้าหน้าที่เจอจริง (ก.ย. 2569): แก้เรื่องความสูงแถวแล้ว deploy แต่ชีทยังทำ
        เหมือนเดิม เพราะ URL ที่ระบบเรียกยังรันโค้ดเก่า หน้าตาเหมือน "แก้ไม่ติด"
        """
        response, _sent = self._save(answer={"ok": True, "tab": "กย69", "row": 12,
                                             "script_version": "2026-01-01.9"})
        data = response.json()
        self.assertTrue(data["stale_script"])
        self.assertEqual(data["script_version"], "2026-01-01.9")
        self.assertEqual(data["expected_script_version"], main.SHEET_SCRIPT_VERSION)

    def test_a_matching_script_version_is_not_flagged(self):
        """ควบคุมเชิงลบ — เวอร์ชันตรงกันต้องไม่ขึ้นคำเตือน"""
        response, _sent = self._save(
            answer={"ok": True, "tab": "กย69", "row": 12,
                    "script_version": main.SHEET_SCRIPT_VERSION})
        self.assertFalse(response.json()["stale_script"])

    def test_an_old_script_that_says_nothing_is_not_guessed_at(self):
        """สคริปต์เก่าที่ยังไม่มีเลขเวอร์ชัน ต้องไม่ถูกเดาว่าเก่าหรือใหม่"""
        response, _sent = self._save(answer={"ok": True, "tab": "กย69", "row": 12})
        self.assertFalse(response.json()["stale_script"])

    def test_the_version_in_the_repo_is_read_from_the_script_itself(self):
        """เลขที่เอามาเทียบต้องมาจากไฟล์ .gs ตัวจริง ไม่ใช่ค่าที่พิมพ์ซ้ำไว้อีกที่"""
        from pathlib import Path
        source = (Path(main.__file__).parent / "tools" / "sheet_webhook.gs"
                  ).read_text(encoding="utf-8")
        self.assertIn("var SCRIPT_VERSION = '" + main.SHEET_SCRIPT_VERSION + "'", source)

    def test_the_page_shows_the_warning(self):
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        self.assertIn("data.stale_script", html)
        self.assertIn("สคริปต์ในชีทยังเป็นเวอร์ชัน", html)

    def test_the_script_version_is_bumped_whenever_the_script_changes(self):
        """แก้ไฟล์ .gs แล้วต้องขยับเลขเวอร์ชันเสมอ ไม่งั้นตัวเตือนจะโกหกว่าตรงกัน

        ตัวเตือนเวอร์ชันเชื่อถือได้ก็ต่อเมื่อเลขขยับทุกครั้งที่โค้ดเปลี่ยน ถ้าลืมขยับ
        ชีทที่ยังรันโค้ดเก่าจะตอบเลขเดียวกับของใหม่ แล้วเจ้าหน้าที่เห็นว่า "deploy แล้ว
        ไม่มีอะไรเปลี่ยน" โดยไม่มีอะไรฟ้อง (เจอจริง ก.ย. 2569 รอบ setRowHeight)

        วิธีแก้เมื่อเทสต์นี้ตก: ขยับ var SCRIPT_VERSION แล้วรัน
        python tools/sheet_webhook_lock.py --save
        """
        import tools.sheet_webhook_lock as lock
        self.assertEqual(lock.problems(), [])

    def test_the_lock_notices_an_edit_without_a_bump(self):
        """ควบคุมเชิงลบ — แก้เนื้อไฟล์โดยไม่ขยับเลข ต้องถูกจับได้"""
        import tools.sheet_webhook_lock as lock
        with mock.patch.object(lock, "version_and_hash",
                               lambda: (lock.saved()["version"], "0" * 64)):
            self.assertTrue(lock.problems())

    def test_line_endings_alone_are_not_an_edit(self):
        """git บน Windows (core.autocrlf=true) checkout ไฟล์ .gs เป็น CRLF — ลายนิ้วมือต้องเท่ากับไฟล์ LF
        (เดิมโคลนใหม่บน Windows แล้วเทสต์ข้างบนตกเสมอ ทั้งที่เนื้อไฟล์ไม่ได้เปลี่ยน)"""
        import tempfile
        import tools.sheet_webhook_lock as lock
        lf = lock.SCRIPT.read_bytes().replace(b"\r\n", b"\n")
        results = []
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (("lf.gs", lf), ("crlf.gs", lf.replace(b"\n", b"\r\n"))):
                path = Path(tmp) / name
                path.write_bytes(data)
                with mock.patch.object(lock, "SCRIPT", path):
                    results.append(lock.version_and_hash())
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0][1], lock.saved()["sha256"])

    def test_a_real_edit_still_changes_the_fingerprint(self):
        """ควบคุมเชิงลบของข้อบน — การแปลงท้ายบรรทัดต้องไม่ทำให้การแก้เนื้อหาจริงหลุด"""
        import tempfile
        import tools.sheet_webhook_lock as lock
        lf = lock.SCRIPT.read_bytes().replace(b"\r\n", b"\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "edited.gs"
            path.write_bytes(lf + b"\n// edited\n")
            with mock.patch.object(lock, "SCRIPT", path):
                self.assertNotEqual(lock.version_and_hash()[1], lock.saved()["sha256"])

    def test_the_token_goes_to_the_sheet_but_never_back_to_the_browser(self):
        response, sent = self._save()
        self.assertEqual(sent["token"], "secret-token")
        self.assertNotIn("secret-token", response.text)
        self.assertNotIn("TEST-DEPLOY", response.text)

    def test_pending_items_block_the_save(self):
        """เจ้าหน้าที่ต้องตัดสินข้อสีส้ม/เหลืองก่อน ไม่งั้นชีทได้ผลที่ยังไม่ใช่ข้อสรุป"""
        response, sent = self._save(orange=[("สารบัญ (หน้า ซ)", "ไม่เป็นตัวหนา", "FORMAT.BOLD")])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "undecided")
        self.assertEqual(sent, {})          # ไม่ยิงไปที่ชีทเลย

    def test_a_judged_item_unblocks_the_save(self):
        response, sent = self._save(orange=[("สารบัญ (หน้า ซ)", "ไม่เป็นตัวหนา", "FORMAT.BOLD")],
                                    failed=["ORANGE:0"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sent["decision"], "ส่งกลับแก้ไข")
        self.assertTrue(sent["flags"]["LoC"])

    def test_the_staff_questions_block_the_save(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้กดโครงสร้างหน้าลงนามและค่าปรับก่อนเสมอ

        เซิร์ฟเวอร์ต้องตรวจซ้ำอีกชั้น ไม่เชื่อหน้าเว็บอย่างเดียว
        """
        response, sent = self._save(staff=[])
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["code"], "staff_pending")
        self.assertIn("โครงสร้างหน้าลงนาม", data["pending"])
        self.assertEqual(sent, {})          # ไม่ยิงไปที่ชีทเลย

    def test_a_failing_book_saves_without_the_fine_answer(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าเล่มที่ไม่ผ่านไม่ต้องกดค่าปรับก็บันทึกได้"""
        response, sent = self._save(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง",
                                          "FORM.APPROVED_MATCH")],
                                    staff=["SIGNATURE_LAYOUT_OK"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sent["decision"], "ส่งกลับแก้ไข")

    def test_a_passing_book_still_blocks_without_the_fine_answer(self):
        """ควบคุมเชิงลบ — เล่มผ่านยังต้องกด เพราะช่องผลเปลี่ยนตามปุ่มค่าปรับ"""
        response, sent = self._save(staff=["SIGNATURE_LAYOUT_OK"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "staff_pending")
        self.assertEqual(sent, {})

    def test_the_signature_layout_still_blocks_a_failing_book(self):
        """ควบคุมเชิงลบ — โครงสร้างหน้าลงนามยังต้องกดเสมอ"""
        response, sent = self._save(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง",
                                          "FORM.APPROVED_MATCH")],
                                    staff=[])
        self.assertEqual(response.status_code, 400)
        self.assertIn("โครงสร้างหน้าลงนาม", response.json()["pending"])
        self.assertEqual(sent, {})

    def test_the_page_gate_uses_the_server_flag(self):
        """หน้าเว็บต้องกรองด้วย data-blocks ของเซิร์ฟเวอร์ ไม่ใช่ไล่ชื่อหัวข้อเอง"""
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        self.assertIn('.sf:not([hidden])[data-blocks="1"]', html)
        self.assertIn('data-blocks="1"', html)
        self.assertIn('data-blocks="0"', html)

    def test_a_fine_changes_what_is_written(self):
        """กดผ่านแบบมีค่าปรับ ช่องผลการพิจารณาต้องเป็น "แจ้งค่าปรับ" """
        _response, sent = self._save(staff=["SIGNATURE_LAYOUT_OK", "PASS_FEE_YES"])
        self.assertEqual(sent["decision"], "แจ้งค่าปรับ")
        self.assertEqual(sent["pass_or_not"], 0)

    def test_the_page_blocks_before_sending_anything(self):
        """หน้าเว็บต้องกันไว้ก่อนด้วย ไม่ใช่ปล่อยให้ยิงแล้วค่อยได้ข้อความผิดพลาดกลับมา"""
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        self.assertIn("function pendingStaffChecks()", html)
        guard = html.split("function saveToSheet", 1)[1]
        self.assertLess(guard.index("pendingStaffChecks()"), guard.index("fetch('/sheet/'"))

    def test_a_row_that_is_already_filled_asks_before_overwriting(self):
        response, _sent = self._save(answer={"ok": False, "code": "already_filled",
                                             "needs_overwrite": True, "current": "เสร็จสิ้น",
                                             "error": "แถวที่ 12 กรอกไว้แล้ว"})
        self.assertEqual(response.status_code, 409)
        self.assertTrue(response.json()["needs_overwrite"])

    def test_the_sheet_being_unreachable_is_reported_not_swallowed(self):
        import urllib.error
        response, _sent = self._save(raises=urllib.error.URLError("timeout"))
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "network")

    def test_a_refusal_from_the_sheet_names_the_setting_to_fix(self):
        """สิทธิ์ของ Web app ผิด = เขียนไม่ได้ตลอดไป ต้องบอกว่าไปแก้ตรงไหน

        ข้อความเดียวว่า "ติดต่อชีทไม่ได้" ทำให้เข้าใจผิดว่าเป็นเน็ตสะดุด แล้วกดใหม่
        ไปเรื่อย ๆ ทั้งที่กดกี่ครั้งก็ไม่มีวันผ่าน
        """
        import urllib.error
        err = urllib.error.HTTPError("https://script.google.com/macros/s/TEST-DEPLOY/exec",
                                     403, "Forbidden", {}, None)
        response, _sent = self._save(raises=err)
        self.assertEqual(response.status_code, 502)
        data = response.json()
        self.assertEqual(data["code"], "sheet_denied")
        self.assertIn("Anyone", data["error"])
        self.assertIn("/exec", data["error"])
        self.assertNotIn("TEST-DEPLOY", response.text)         # URL ต้องไม่หลุด

    def test_a_sheet_that_never_answers_is_called_a_timeout(self):
        response, _sent = self._save(raises=TimeoutError("timed out"))
        self.assertEqual(response.json()["code"], "timeout")
        self.assertIn(str(main.SHEET_TIMEOUT), response.json()["error"])

    def test_a_setting_that_is_not_a_link_says_so(self):
        """urlopen โยน ValueError เมื่อค่าที่ตั้งไว้ไม่ใช่ลิงก์ (เช่นติดเครื่องหมายคำพูด)"""
        response, _sent = self._save(raises=ValueError("unknown url type"))
        self.assertEqual(response.json()["code"], "bad_url")
        self.assertIn("https://", response.json()["error"])

    def test_the_call_to_the_sheet_says_who_is_calling(self):
        """ปลายทางของ Google ปฏิเสธคำขอที่ไม่มี User-Agent บางกรณี"""
        source = inspect.getsource(main._post_to_sheet)
        self.assertIn('"User-Agent": "ethesis-checker"', source)

    def test_a_column_the_tab_does_not_have_is_reported(self):
        """หัวตารางเขียนไม่เหมือนกันทุกแท็บ (ToC / LoC) ช่องที่ติ๊กไม่ลงต้องรู้ทันที

        เดิมสคริปต์ข้ามช่องที่หาไม่เจอไปเงียบ ๆ เจ้าหน้าที่จึงเห็น "บันทึกแล้ว" ทั้งที่
        ช่องสารบัญไม่ได้ติ๊ก แล้วไปเจอเอาตอนดูชีทย้อนหลัง
        """
        response, _sent = self._save(answer={"ok": True, "tab": "กย69", "row": 12,
                                             "missing": ["LoC"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["missing"], ["LoC"])
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        self.assertIn("แท็บนี้ไม่มีช่อง ", html)      # หน้าเว็บมีถ้อยคำไว้บอก

    def test_a_url_of_the_wrong_shape_is_named_before_anything_is_sent(self):
        """เจ้าหน้าที่ตั้งค่าแล้วได้ "รหัส 404" (ก.ย. 2569) ซึ่งเดาไม่ออกว่าผิดตรงไหน

        ค่าที่หยิบผิดช่องบ่อยที่สุดคือ Deployment ID ลิงก์หน้าแก้สคริปต์ และลิงก์ทดสอบ
        /dev — ผิดรูปตั้งแต่แรกแบบนี้ ยิงไปกี่ครั้งก็ไม่ผ่าน จึงต้องบอกตั้งแต่ยังไม่ยิง
        """
        wrong = {
            "AKfycbx123": "https://",
            "https://script.google.com/home/projects/abc/edit": "Web app URL",
            "https://script.google.com/macros/s/abc/dev": "/dev",
        }
        for url, wanted in wrong.items():
            with self.subTest(url=url):
                job = self._seed()
                sent = {}
                with mock.patch.object(main, "SHEET_ENABLED", True), \
                     mock.patch.object(main, "SHEET_WEBHOOK_URL", main._clean_url(url)), \
                     mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "secret-token"), \
                     mock.patch.object(main, "_post_to_sheet", lambda body: sent.update(body)):
                    response = self.client.post(f"/sheet/{job}", json={})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "bad_url")
                self.assertIn(wanted, response.json()["error"])
                self.assertEqual(sent, {})      # ไม่ยิงออกไปเลย

    def test_a_good_url_is_left_alone(self):
        """ค่าที่ติดช่องว่าง เครื่องหมายคำพูด หรือ / ปิดท้ายมา ต้องใช้งานได้ ไม่ใช่ปฏิเสธ"""
        self.assertEqual(
            main._clean_url(' "https://script.google.com/macros/s/abc/exec/" '),
            "https://script.google.com/macros/s/abc/exec")
        self.assertEqual(main._sheet_url_problem("https://script.google.com/macros/s/abc/exec"), "")

    def test_without_settings_the_endpoint_says_so(self):
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", False):
            response = self.client.post(f"/sheet/{job}", json={})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "not_configured")

    def test_an_expired_report_cannot_be_saved(self):
        with mock.patch.object(main, "SHEET_ENABLED", True), \
             mock.patch.object(main, "SHEET_WEBHOOK_URL",
                               "https://script.google.com/macros/s/TEST-DEPLOY/exec"):
            response = self.client.post("/sheet/not-a-job", json={})
        self.assertEqual(response.status_code, 404)

    def test_the_button_only_shows_when_the_sheet_is_configured(self):
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            on = self.client.get(f"/result/{job}").text
        with mock.patch.object(main, "SHEET_ENABLED", False):
            off = self.client.get(f"/result/{job}").text
        self.assertIn('id="sheet-btn"', on)
        self.assertNotIn('id="sheet-btn"', off)

    def test_the_two_dates_come_from_the_form_not_the_report_page(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้กรอกวันดำเนินการตั้งแต่หน้าแบบฟอร์ม

        วันที่เข้าคิวใช้ชี้ว่าแถวไหน (นักศึกษาคนเดียวส่งได้หลายรอบในเดือนเดียวกัน)
        ส่วนวันที่ตรวจเขียนลงชีทให้เลยตามที่กรอก — หน้ารายงานส่งค่าอื่นมาแทนไม่ได้
        """
        _response, sent = self._save(queue="2026-09-02", checked="2026-09-08",
                                     queue_date="2026-01-01", checked_date="2026-01-01")
        self.assertEqual(sent["queue_date"], "2026-09-02")
        self.assertEqual(sent["checked_date"], "2026-09-08")

    def test_a_date_in_the_wrong_shape_is_dropped_not_forwarded(self):
        """ห้ามส่งขยะไปให้ชีทตีความเอง — "3/9/2026" ตีได้ทั้งวันที่ 3 และเดือนมีนาคม"""
        _response, sent = self._save(queue="3/9/2026", checked="วันนี้")
        self.assertEqual(sent["queue_date"], "")
        self.assertEqual(sent["checked_date"], "")

    def test_several_rows_of_one_student_ask_for_the_queue_date(self):
        response, _sent = self._save(answer={
            "ok": False, "code": "many_rows", "tab": "กย69",
            "queues": ["2026-09-02", "2026-09-20"],
            "error": "รหัส 6736605 NSCN/M มี 2 แถวในแท็บ กย69"})
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertEqual(data["code"], "many_rows")
        self.assertEqual(data["queues"], ["2026-09-02", "2026-09-20"])

    def test_the_report_page_does_not_ask_for_the_dates_again(self):
        """กรอกไว้ตั้งแต่หน้าแบบฟอร์มแล้ว ถามซ้ำ = มีโอกาสได้วันที่คนละชุดกับที่ตั้งใจ"""
        job = self._seed()
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        self.assertNotIn('id="sheet-queue"', html)
        self.assertNotIn('id="sheet-checked"', html)

    def test_the_header_shows_the_working_dates(self):
        """เจ้าหน้าที่ขอ (ก.ย. 2569) ให้แสดงวันที่เข้าคิวกับวันที่ตรวจข้างปุ่มเปิดไฟล์รูปเล่ม

        อัปเดต 1.6.2 (เจ้าของยืนยัน 26 ต.ค. 2569): แสดงเป็น วว/ดด/ปปปป พ.ศ. แบบเดียวกับช่องกรอกในหน้าแบบฟอร์ม
        (เดิม ค.ศ.) — ค่าที่ส่งชีทยังเป็น yyyy-mm-dd ค.ศ. (ดู test_the_two_dates_come_from_the_form_not_the_report_page)
        """
        job = self._seed(queue="2026-09-02", checked="2026-09-24")
        html = self.client.get(f"/result/{job}").text
        head = html.split('data-th="ไฟล์ที่ตรวจ"', 1)[1].split("</div></div>", 1)[0]
        self.assertIn("02/09/2569", head)
        self.assertIn("24/09/2569", head)
        self.assertIn('data-th="เข้าคิว"', head)
        self.assertIn('data-th="ตรวจเมื่อ"', head)

    def test_an_old_report_without_dates_shows_none(self):
        """ควบคุมเชิงลบ — งานที่ตรวจก่อนมีช่องนี้ต้องไม่ขึ้นป้ายเปล่า ๆ"""
        job = self._seed(queue="", checked="")
        html = self.client.get(f"/result/{job}").text
        self.assertNotIn('data-th="เข้าคิว"', html)

    def test_the_save_button_sits_next_to_the_copy_button(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้ย้ายปุ่มขึ้นมาไว้ข้างปุ่มคัดลอก"""
        job = self._seed(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get(f"/result/{job}").text
        head = html.split('<summary class="copy-sum"', 1)[1].split("</summary>", 1)[0]
        self.assertIn('id="sheet-btn"', head)
        self.assertIn("บันทึกผลการตรวจ", head)
        self.assertIn("⧉ คัดลอก", head)

    def test_the_two_buttons_stay_side_by_side(self):
        """เจ้าหน้าที่แจ้ง (ก.ย. 2569) ว่าปุ่ม "ห่างกันเกิน" — แยกกันคนละมุมของแถว

        ปุ่มบันทึกใช้คลาส copy-btn ร่วมกับปุ่มคัดลอก จึงได้ margin-left:auto ติดมาด้วย
        ช่องว่างที่เหลือในแถวถูกแบ่งครึ่งใส่หน้าปุ่มทั้งสอง กฎที่ล้างระยะนี้ต้องอยู่ "หลัง"
        กฎของ copy-btn และเจาะจงกว่า ไม่งั้นไม่มีผล
        """
        css = (Path(__file__).resolve().parents[1] / "templates" / "report.html"
               ).read_text(encoding="utf-8")
        pushed = css.index(".copy-btn { margin-left:auto")
        cleared = css.index(".copy-btn.sheet-save { margin-left:0")
        self.assertLess(pushed, cleared)

    def test_a_report_without_a_summary_box_can_still_be_saved(self):
        """รายงานที่ไม่มีกล่องสรุป ปุ่มต้องมีที่อยู่ของตัวเอง ไม่ใช่หายไปทั้งปุ่ม

        รหัสงานเคยอ่านจากกล่องสรุป กดปุ่มในรายงานที่ไม่มีกล่องนั้นจึงเงียบสนิท
        """
        with main.JOBS_LOCK:
            main.JOBS["bare"] = {
                "stage": "done", "done": True, "error": None,
                "report": {"verdict": "ผ่าน",
                           "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []},
                           "info": [], "human_checklist": [], "not_checked": []},
                "pdf_name": "book.pdf", "approved": {"student_id": "6736605 NSCN/M"},
                "queue_date": "2026-09-20", "checked_date": "2026-09-24",
                "ts": time.time(),
            }
        with mock.patch.object(main, "SHEET_ENABLED", True):
            html = self.client.get("/result/bare").text
        self.assertNotIn('class="copybox"', html)
        self.assertIn('id="sheet-btn"', html)
        self.assertIn("var JOB_ID = ", html)          # รหัสงานไม่ได้ผูกกับกล่องสรุป

    def test_saving_needs_a_login(self):
        client = TestClient(main.app)
        response = client.post("/sheet/sheet", json={})
        self.assertEqual(response.status_code, 401)



class TheReportPageStaysReadable(unittest.TestCase):
    """เก็บงาน UI/UX หน้ารายงานที่ไม่แตะกฎตรวจ (ก.ย. 2569) — วัดในเบราว์เซอร์จริงก่อนแก้ทุกข้อ"""

    @classmethod
    def setUpClass(cls):
        import checker
        report = {"verdict": "ผ่าน", "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []},
                  "info": [{"topic": "บทที่พบในเนื้อหา",
                            "detail": ["บทที่ 1: บทนำ (หน้า 1)", "บทที่ 2: วิธีวิจัย (หน้า 7)"]},
                           {"topic": "รายชื่อที่ระบบอ่านได้จากหน้าลงนาม 1",
                            "detail": "1. สมชาย  2. สมหญิง"}],
                  "human_checklist": [], "not_checked": [], "verification": [],
                  "section_order": checker.SUMMARY_SECTION_ORDER,
                  "staff_findings": list(checker.STAFF_CHECKS),
                  "plain_summary": "ผลการตรวจ: ผ่าน", "context": {}}
        with main.JOBS_LOCK:
            main.JOBS["readable"] = {"stage": "done", "done": True, "error": None, "report": report,
                                     "pdf_name": "b.pdf", "approved": {}, "ts": time.time()}
        client = TestClient(main.app)
        client.post("/login", data={"password": "test-password", "next": "/"}, follow_redirects=False)
        cls.html = client.get("/result/readable").text
        with main.JOBS_LOCK:
            main.JOBS.pop("readable", None)

    def _info_boxes(self):
        import re
        section = self.html.split('<section class="panel tone-teal">', 1)[1].split("</section>", 1)[0]
        return re.findall(r'<div class="infobox">(.*?)</div>', section, re.S)

    def test_a_list_is_shown_one_item_per_line(self):
        """ของเดิมพิมพ์ list ของ Python ทั้งก้อนออกหน้าจอ: ['บทที่ 1: ...', 'บทที่ 2: ...']"""
        chapters, _names = self._info_boxes()
        self.assertEqual(chapters.count('<li class="tr-dyn">'), 2)
        self.assertIn("บทที่ 1: บทนำ (หน้า 1)", chapters)
        for junk in ("[", "]", "&#39;", "'"):
            self.assertNotIn(junk, chapters)

    def test_a_plain_text_detail_is_unchanged(self):
        _chapters, names = self._info_boxes()
        self.assertIn('<span class="tr-dyn">1. สมชาย  2. สมหญิง</span>', names)
        self.assertNotIn("<li", names)

    def test_printing_opens_the_summary_box_too(self):
        """พับกล่องสรุปไว้แล้วสั่งพิมพ์ = ได้ไฟล์ที่ไม่มีสรุปเลย โดยไม่มีอะไรเตือน"""
        import re
        selector = re.search(r"var _PRINT_SEL = '([^']*)'", self.html).group(1)
        for wanted in ("details.vf-group", "details.cat-group", "details.copybox"):
            self.assertIn(wanted, selector)

    def test_the_sign_out_button_follows_the_language_switch(self):
        """เป็นคำไทยคำเดียวที่ค้างบนหน้าจอตอนสลับเป็น EN"""
        import re
        form = re.search(r'<form class="logout-form"[^>]*>(.*?)</form>', self.html, re.S).group(1)
        self.assertIn('data-th="ออกจากระบบ"', form)
        self.assertIn('data-en="Sign out"', form)


class Update16RequirementsButton(unittest.TestCase):
    """ปุ่มแนบข้อกำหนดรูปเล่มอิเล็กทรอนิกส์บนหน้าผลตรวจ (อัปเดต 1.6 เจ้าของยืนยัน 22 ต.ค. 2569)"""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        response = cls.client.post("/login", data={"password": "test-password", "next": "/"},
                                   follow_redirects=False)
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.clear()

    def _seed(self):
        import checker
        rep = checker.Report()
        rep.add("RED", "front_matter", "หน้าปก", 'ปีบนหน้าปกในเล่มเขียนว่า "2568"',
                'ต้องแก้เป็น "2569" โดยอ้างอิงจากปีที่มีผลสอบผ่าน', "", "FRONT.COVER")
        with main.JOBS_LOCK:
            main.JOBS["req"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "roman"}),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        return "req"

    def _summary(self, **payload):
        response = self.client.post(f"/summary/{self._seed()}", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_pressing_the_button_adds_the_paragraph_above_the_fee_wording(self):
        import checker
        on = self._summary(staff=["LATE_FEE_YES"], requirements=True)
        off = self._summary(staff=["LATE_FEE_YES"])
        self.assertIn(checker.REQUIREMENTS_TEXT, on["plain"])
        self.assertNotIn("electronic-file-requirements", off["plain"])
        text = on["plain"]
        self.assertLess(text.index("ปีบนหน้าปก"), text.index(checker.REQUIREMENTS_TEXT))
        self.assertLess(text.index(checker.REQUIREMENTS_TEXT), text.index("นักศึกษามีค่าปรับ"))
        # ลิงก์อยู่บรรทัดของตัวเอง
        self.assertIn(chr(10) + "https://grad-as.my.canva.site/electronic-file-requirements-th" + chr(10), text)
        # ไม่เปลี่ยนผลตรวจ ไม่เพิ่มจำนวนจุดแก้ และไม่ลงช่องรายละเอียดในชีท
        self.assertEqual(on["counts"], off["counts"])
        self.assertEqual(on["verdict"], off["verdict"])
        self.assertEqual(on["details"], off["details"])
        self.assertNotIn("electronic-file-requirements", on["details"])
        self.assertTrue(text.startswith("กรุณาแก้ไขทั้งหมด 1 จุด"), text[:40])

    def test_only_a_real_true_turns_it_on(self):
        for value in ("true", 1, "1", None):
            with self.subTest(value=value):
                self.assertNotIn("electronic-file-requirements", self._summary(requirements=value)["plain"])

    def test_the_button_sits_first_and_carries_both_languages(self):
        html = self.client.get(f"/result/{self._seed()}").text
        head = html.split('<summary class="copy-sum"', 1)[1].split("</summary>", 1)[0]
        self.assertLess(head.index('id="req-btn"'), head.index('id="copy-btn"'))
        # ป้ายสั้นลงใน 1.32.1 ให้ปุ่มทั้งสี่อยู่แถวเดียวกับชื่อกล่อง (เจ้าของ 17 ธ.ค. 2569 "มันตก")
        for text in ('data-th="📎 แนบข้อกำหนดรูปเล่ม"', 'data-en="📎 Attach requirements"',
                     'data-th-on="✓ แนบข้อกำหนดแล้ว"', 'data-en-on="✓ Requirements attached"', 'aria-pressed="false"'):
            self.assertIn(text, head)
        # คู่แปลทั้งก้อน — ฉบับอังกฤษใช้ลิงก์ -en
        data = html.split('<script id="requirements-data" type="application/json">', 1)[1].split("</script>", 1)[0]
        pair = json.loads(data)
        self.assertIn("electronic-file-requirements-en", pair["en"])
        self.assertTrue(pair["en"].endswith("* Please format your file using this template only. *"))
        self.assertTrue(pair["th"].endswith("* กรุณาจัดรูปเล่มโดยใช้ template นี้เท่านั้น *"))
        self.assertIn("requirements: REQUIREMENTS_ON", html)

    def test_the_button_takes_the_push_and_stays_readable(self):
        import re
        css = (Path(__file__).resolve().parents[1] / "templates" / "report.html").read_text(encoding="utf-8")
        self.assertLess(css.index(".copy-btn { margin-left:auto"), css.index(".req-btn + .copy-btn { margin-left:0"))
        rule = re.search(r"\.req-btn \{[^}]*\}", css).group(0)
        pressed = re.search(r"\.req-btn\.on \{[^}]*\}", css).group(0)
        ratio = SmallTextIsReadable._ratio
        # สีตามภาพจำลองที่เจ้าของอนุมัติ (22 ต.ค. 2569) — ปลายเข้มของไล่สีผ่าน 4.5:1 กับตัวขาว
        # ปลายสว่าง #d97706 ได้ราว 3.2:1 ซึ่งเจ้าของเลือกเองให้ปุ่มเด่น (ไม่ใช่ป้ายตัวเล็กที่ต้องอ่าน)
        self.assertIn("linear-gradient(135deg,#b45309 0%,#d97706 100%)", rule)
        self.assertGreaterEqual(ratio("#ffffff", "#b45309"), 4.5)
        ink = re.search(r"color:(#[0-9a-f]{6})", pressed).group(1)
        paper = re.search(r"background:(#[0-9a-f]{6})", pressed).group(1)
        self.assertGreaterEqual(ratio(ink, paper), 4.5)                     # กดแล้ว: ตัวส้มเข้มบนพื้นส้มอ่อน


class SmallTextIsReadable(unittest.TestCase):
    """ข้อความตัวเล็กต้องได้ความต่างสี 4.5:1 (เกณฑ์ WCAG AA)

    สแกนหน้าจริงด้วยเบราว์เซอร์ก่อนแก้: 19 / 3 / 157 / 101 จุด (แบบฟอร์ม / เข้าสู่ระบบ / รายงานเล่มไม่ผ่าน /
    รายงานเล่มผ่าน) หลังแก้เหลือ 0 ทุกหน้า ต้นเหตุสองอย่าง คือสีข้อความรอง (--ink-3) อ่อนไป กับสีส้ม/เหลือง/
    เขียวที่ใช้กับป้ายตัวเล็ก
    """

    TEMPLATES = Path(main.__file__).resolve().parent / "templates"
    # พื้นหลังที่ข้อความรองวางอยู่จริง: การ์ด · พื้นหน้า · ปลายบนของพื้นไล่สี · ป้าย · ตัวนับ · กล่องว่าง
    BACKGROUNDS = ("#ffffff", "#f4f6fa", "#e9eff8", "#eef1f5", "#f1f4f8", "#f8fafc")

    @staticmethod
    def _luminance(colour):
        channels = [int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    @classmethod
    def _ratio(cls, a, b):
        hi, lo = sorted((cls._luminance(a), cls._luminance(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    def _template(self, name):
        return (self.TEMPLATES / f"{name}.html").read_text(encoding="utf-8")

    def _token(self, name, token):
        import re
        found = re.search(rf"--{token}\s*:\s*(#[0-9a-fA-F]{{6}})", self._template(name))
        self.assertIsNotNone(found, f"หา --{token} ใน {name}.html ไม่เจอ")
        return found.group(1)

    def test_the_secondary_text_colour_passes_on_every_background(self):
        for name in ("index", "report", "login"):
            ink3 = self._token(name, "ink-3")
            for background in self.BACKGROUNDS:
                with self.subTest(page=name, background=background):
                    self.assertGreaterEqual(self._ratio(ink3, background), 4.5, ink3)

    def test_the_small_report_labels_pass(self):
        white = "#ffffff"
        for token in ("orange-ink", "yellow-ink"):
            with self.subTest(token):
                self.assertGreaterEqual(self._ratio(self._token("report", token), white), 4.5)
        green, green_bg = self._token("report", "green"), self._token("report", "green-bg")
        self.assertGreaterEqual(self._ratio(green, green_bg), 4.5)      # ป้าย "ตรงทุกหน้า" / "ผ่าน"
        self.assertGreaterEqual(self._ratio(white, green), 4.5)         # ตัวขาวบนปุ่มเขียว
        self.assertGreaterEqual(
            self._ratio(self._token("index", "ok"), self._token("index", "ok-bg")), 4.5)

    def test_the_stat_labels_use_the_darker_ink(self):
        """ตัวเลขใหญ่ผ่านเกณฑ์ตัวใหญ่ (3:1) ด้วยสีสดเดิม แต่ป้ายใต้ตัวเลขเป็นตัวเล็ก"""
        css = self._template("report")
        self.assertIn(".stat.o span { color:var(--orange-ink); }", css)
        self.assertIn(".stat.y span { color:var(--yellow-ink); }", css)

    def test_no_small_text_keeps_a_hard_coded_light_grey(self):
        for name in ("index", "report", "login"):
            text = self._template(name)
            for old in ("#8091a6", "#7a8797"):
                with self.subTest(page=name, colour=old):
                    self.assertNotIn(old, text)


class Update17TurnitinAnswerInStepOne(unittest.TestCase):
    """อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): ไฟล์ Turnitin ที่ระบบอ่านค่าไม่ได้ เจ้าหน้าที่ตัดสินที่ขั้นที่ 1

    ก "ไฟล์ถูกต้อง แต่ระบบอ่านค่าไม่ได้" = กรอกค่า 0–100 ตัดสินเหมือนค่าที่ระบบอ่านได้
    ข "ไม่ใช่ไฟล์ผลตรวจ Turnitin" = แดง · ไม่เลือก = คงข้อส้มเดิม · ผลต้องเข้ารายงาน ข้อความสรุป และชีท
    """

    UNREAD = "ORANGE TURNITIN"

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        for job in list(main.JOBS.values()):
            if job.get("pdf_path"):
                main._remove_book(job["pdf_path"])
        main.JOBS.clear()

    def _job(self, turnitin_text="A document without the similarity line"):
        files = {"pdf": ("b.pdf", make_pdf(), "application/pdf"),
                 "turnitin": ("turnitin.pdf", make_pdf(turnitin_text), "application/pdf")}
        return self.client.post("/check", data=FORM, files=files).json()["job_id"]

    def _answer(self, job_id, turnitin):
        return self.client.post(f"/precheck/{job_id}", json={**PRECHECK_ALL_PASS, "turnitin": turnitin})

    def _done(self, job_id):
        for _ in range(500):
            if main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        return main._get_job(job_id)

    @staticmethod
    def _turnitin_items(report, zone):
        return [i for i in report["issues_by_zone"][zone] if i["rule_id"] == "TURNITIN.SIMILARITY"]

    def test_the_step_one_page_asks_only_when_the_value_was_not_read(self):
        unread = self.client.get(f"/precheck/{self._job()}").text
        self.assertIn('name="tii" value="value"', unread)
        self.assertIn('name="tii" value="not_turnitin"', unread)
        self.assertIn('id="tii-similarity"', unread)
        read = self.client.get(f"/precheck/{self._job('28% Overall Similarity')}").text
        self.assertNotIn('id="tii-similarity"', read)
        self.assertNotIn('value="not_turnitin"', read)

    def test_a_staff_value_over_the_limit_is_red_everywhere(self):
        job_id = self._job()
        response = self._answer(job_id, {"choice": "value", "similarity": 32})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["turnitin"], {"choice": "value", "similarity": 32})
        job = self._done(job_id)
        report = job["report"]
        [red] = self._turnitin_items(report, "RED")
        self.assertIn("Overall Similarity 32%", red["found"])
        self.assertEqual(self._turnitin_items(report, "ORANGE"), [])
        self.assertTrue(any("เจ้าหน้าที่กรอกเองที่ขั้นที่ 1" in str(i["detail"]) for i in report["info"]))
        # ผลของระบบเก็บไว้ไม่แตะ ตอบใหม่จึงไม่ซ้อนผล
        self.assertEqual(len(self._turnitin_items(job["report_system"], "ORANGE")), 1)
        staff = ["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE", "LATE_FEE_NONE"]
        data = self.client.post(f"/summary/{job_id}", json={"staff": staff}).json()
        self.assertIn("Overall Similarity 32%", data["plain"])
        self.assertIn("Overall Similarity 32%", data["details"])         # ข้อความที่ลงชีท
        self.assertIn("Overall Similarity 32%", self.client.get(f"/result/{job_id}").text)

    def test_a_staff_value_within_the_limit_clears_the_item(self):
        job_id = self._job()
        self._answer(job_id, {"choice": "value", "similarity": 20})
        report = self._done(job_id)["report"]
        self.assertEqual(self._turnitin_items(report, "RED") + self._turnitin_items(report, "ORANGE"), [])
        self.assertTrue(any("ค่า Overall Similarity 20%" in str(i["detail"]) for i in report["info"]))

    def test_not_a_turnitin_report_is_red_with_both_lines(self):
        job_id = self._job()
        self._answer(job_id, {"choice": "not_turnitin"})
        report = self._done(job_id)["report"]
        [red] = self._turnitin_items(report, "RED")
        self.assertEqual(red["found"], "ไฟล์ที่แนบมาไม่ใช่ผลตรวจ Turnitin")
        self.assertEqual(red["expected"], "กรุณาแนบไฟล์ผลตรวจ Turnitin ที่ถูกต้อง ดังนี้")
        plain = self.client.post(f"/summary/{job_id}", json={}).json()["plain"]
        self.assertIn("(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity", plain)
        self.assertIn("(2) ตรวจเนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย) โดยค่า Overall Similarity "
                      "ต้องไม่เกิน 25%", plain)

    def test_no_choice_keeps_the_orange_item_and_answering_again_does_not_stack(self):
        job_id = self._job()
        self._answer(job_id, {"choice": "not_turnitin"})
        self._done(job_id)
        response = self._answer(job_id, None)
        self.assertNotIn("turnitin", response.json())
        report = main._get_job(job_id)["report"]
        self.assertEqual(len(self._turnitin_items(report, "ORANGE")), 1)
        self.assertEqual(self._turnitin_items(report, "RED"), [])

    def test_a_bad_value_is_refused(self):
        job_id = self._job()
        for bad in ({"choice": "value", "similarity": 101}, {"choice": "value", "similarity": -1},
                    {"choice": "value", "similarity": "32"}, {"choice": "value", "similarity": 32.5},
                    {"choice": "value", "similarity": True}, {"choice": "value"},
                    {"choice": "maybe"}, "32", [32]):
            with self.subTest(bad=bad):
                self.assertEqual(self._answer(job_id, bad).status_code, 400)
        self.assertIsNone(main._get_job(job_id)["precheck"])

    def test_an_answer_for_a_file_that_was_read_is_ignored(self):
        job_id = self._job("28% Overall Similarity")
        response = self._answer(job_id, {"choice": "value", "similarity": 5})
        self.assertNotIn("turnitin", response.json())
        report = self._done(job_id)["report"]
        [red] = self._turnitin_items(report, "RED")
        self.assertIn("Overall Similarity 28%", red["found"])


class Update17FailTextOnTheCard(unittest.TestCase):
    """อัปเดต 1.7: ข้อส้มหน้าว่าง/เลขหน้าเป็นช่วงในสารบัญ กด "ไม่ผ่าน" แล้วเห็นบรรทัดแดงที่จะเข้าข้อความสรุป"""

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        main.JOBS.clear()

    def test_the_card_carries_the_fail_line_and_the_summary_uses_it(self):
        import checker
        rep = checker.Report()
        checker._report_empty_pages(rep, {44}, {43: "32", 45: "33"})
        with main.JOBS_LOCK:
            main.JOBS["empty"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "roman"}),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        html = self.client.get("/result/empty").text
        self.assertIn('<div class="fail-text">', html)
        self.assertIn("ลบหน้าว่างที่แผ่นที่ 45 ของไฟล์ PDF ออก", html)
        self.assertIn(".issue.state-fail .fail-text { display:block; }", html)
        plain = self.client.post("/summary/empty", json={"failed": ["ORANGE:0"]}).json()["plain"]
        self.assertIn("ลบหน้าว่างที่แผ่นที่ 45 ของไฟล์ PDF ออก", plain)
        self.assertNotIn("ไฟล์รูปเล่มต้องไม่มีหน้าว่าง", plain)

class Update17TwoLinesInTheSummaryAndTheSheet(unittest.TestCase):
    """อัปเดต 1.7 ข้อเพิ่ม (เจ้าของยืนยัน 27 ต.ค. 2569): ทุกข้อในข้อความสรุปและในชีท = พบอะไร + ต้องแก้เป็นอะไร

    ข้อมูลสมมติ · การ์ดบนหน้าผลตรวจยังแสดงคำสั่งแก้ทีละจุดครบเหมือนเดิม
    """

    WANT = "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุ"

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        main.JOBS.clear()

    def test_the_summary_and_the_sheet_use_the_two_line_items(self):
        import checker
        rep = checker.Report()
        compared = checker.compare_values("ผลของโปรแกรมฝึกสมองด้วยเกมกระดานในผู้สูงอายุ", self.WANT, "title")
        rep.add("RED", "front_matter", "หน้าปก", checker.title_mismatch_detail("ชื่อเรื่อง", compared, self.WANT),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.WANT}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ",
                "FORM.APPROVED_MATCH")
        checker._check_signature_institution(
            rep, "exam", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณบดี คณะสังคมศาสตร์และมนุษย์ศาสตร์",
            {"faculty": "คณะสังคมศาสตร์และมนุษยศาสตร์"}, False, "หน้าลงนาม 2 ", " (หน้า ข)")
        with main.JOBS_LOCK:
            main.JOBS["two"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "thai"}),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        data = self.client.post("/summary/two", json={}).json()
        for text in (data["plain"], data["details"]):
            # สองบรรทัด (จุดที่ต้องแก้ต่อท้ายบรรทัดแรก 11 พ.ย. 2569) และบรรทัด edit topic เป็นย่อหน้าแยก ไปถึงชีทด้วย
            # อัปเดต 2.0: มีตัวตัดคำ = ยกเฉพาะคำที่ผิดทั้งคำ ("ด้วย") · ไม่มี = วิธีเดิม (ยกคำรอบข้าง ยืนยัน 27 ต.ค. 2569)
            fix = ('ต้องแก้ "ด้วย" เป็น "โดยใช้"' if thai_words.available()
                   else 'ต้องแก้ "สมองด้วยเกมกระดาน" เป็น "สมองโดยใช้เกมกระดาน"')
            # อัปเดต 2.1 (เจ้าของ "ใช้แบบใหม่" 18 ธ.ค. 2569): ยกชื่อที่พิมพ์ในเล่ม แล้วจุดแก้บรรทัดละจุด — ไปถึงชีทด้วย
            self.assertIn('ชื่อเรื่องไม่ตรงกันกับในระบบ ในเล่มเขียนว่า: "ผลของโปรแกรมฝึกสมองด้วยเกมกระดานในผู้สูงอายุ"\n'
                          f'   - {fix}\n'
                          f'   ต้องแก้ไขเป็น: "{self.WANT}"', text)
            self.assertIn("\n\n" + checker.TITLE_EDIT_TOPIC_LINE, text)
            self.assertIn('สะกดชื่อคณะผิด เขียนว่า "คณะสังคมศาสตร์และมนุษย์ศาสตร์"\n'
                          '   ต้องแก้เป็น "คณะสังคมศาสตร์และมนุษยศาสตร์"', text)
            self.assertNotIn("ให้แก้", text)
        # การ์ดบนหน้าผลตรวจยังแสดงสิ่งที่พบเต็ม (รวมท่อนจุดต่าง) เหมือนเดิม
        html = self.client.get("/result/two").text
        for issue in main.JOBS["two"]["report"]["issues_by_zone"]["RED"]:
            self.assertIn("ต่างที่", issue["found"])
            self.assertIn(issue["found"].replace('"', "&#34;"), html)

class Update18PassAllYellow(unittest.TestCase):
    """ปุ่ม "✓ ผ่านทั้งหมด" ที่หัวกลุ่มรอยืนยัน (ส้ม) และข้อสังเกต (เหลือง) — อัปเดต 1.8 เจ้าของสั่ง 28 ต.ค. 2569 · ข้อมูลสมมติ

    พฤติกรรมของปุ่มบนเบราว์เซอร์ (กด / ยกเลิก / กดไม่ผ่านทีละใบหลังผ่านทั้งหมด) ลองบนเบราว์เซอร์จริง · ชุดนี้คุมหน้าเว็บ
    และกุญแจที่ส่งไปฝั่งเซิร์ฟเวอร์ ซึ่งเป็นตัวตัดสินผลจริง
    """

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()

    def tearDown(self):
        main.JOBS.clear()

    def _job(self, yellow=2, orange=1, same_orange=False):
        import checker
        rep = checker.Report()
        for k in range(yellow):
            rep.add("YELLOW", "body/end", f"หน้า {40 + k}", "ระบบดึงข้อความจากหน้านี้ไม่ได้", "ผ่านได้", "",
                    "PAGE.BLANK")
        for k in range(orange):
            # same_orange = การ์ดเหมือนกันทุกช่อง (เล่มจริงมีแบบนี้ 7 ใบ)
            where = "สารบัญ (หน้า ซ)" if same_orange else f"สารบัญ (หน้า {'ซฌญ'[k % 3]})"
            rep.add("ORANGE", "front_matter", where, "หัวข้อหลักไม่เป็นตัวหนา", "ตัวหนา", "", "FORMAT.BOLD")
        checker._report_empty_pages(rep, {44}, {43: "32", 45: "33"})          # การ์ดส้มที่มี fail_text
        with main.JOBS_LOCK:
            main.JOBS["groups"] = {
                "stage": "เสร็จ", "done": True, "error": None,
                "report": checker.check_result(rep, {"front_label_style": "roman"}),
                "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
            }
        return "groups"

    def _html(self, **kw):
        return self.client.get(f"/result/{self._job(**kw)}").text

    def test_each_group_has_its_own_button(self):
        html = self._html()
        for zone in ("ORANGE", "YELLOW"):
            with self.subTest(zone=zone):
                start = html.index(f'<section class="panel zone-panel {zone}">')
                button = html.index(f'id="{zone.lower()}-pass-all"')
                self.assertLess(start, button)
                self.assertLess(button, html.index("</h2>", start))
                self.assertIn(f'data-pass-all="{zone}"', html)
                self.assertIn(f"onclick=\"passAll('{zone}')\"", html)
        self.assertNotIn('id="red-pass-all"', html)
        self.assertEqual(html.count('data-th="✓ ผ่านทั้งหมด" data-en="✓ Pass all"'), 2)

    def test_an_empty_group_has_no_button(self):
        html = self._html(yellow=0)
        self.assertNotIn('id="yellow-pass-all"', html)
        self.assertIn('id="orange-pass-all"', html)          # ส้มยังมีการ์ดหน้าว่าง

    def test_the_script_touches_only_its_group_and_can_undo(self):
        html = self._html()
        script = html[html.index("function zoneCards"):html.index("function renderPassAll")]
        self.assertIn(".issue[data-zone=\"' + zone + '\"]", script)
        self.assertIn("scheduleSummaryRefresh()", script)
        self.assertNotIn(".note-view", script)                 # ไม่แตะความเห็นในการ์ด
        self.assertIn("'ยกเลิกผ่านทั้งหมด'", html)
        # ปุ่มทีละใบอัปเดตปุ่มรวมของกลุ่มนั้น — กดไม่ผ่านหลังผ่านทั้งหมด ปุ่มกลับเป็น "ผ่านทั้งหมด" ทันที
        set_pf = html[html.index("function setPF"):html.index("function zoneCards")]
        self.assertIn("renderPassAll(zone)", set_pf)

    def test_cards_that_look_the_same_have_their_own_index(self):
        """เล่มจริง: การ์ดส้ม 7 ใบที่เหมือนกันทุกช่องได้ data-idx ซ้ำ กดผ่านครบแล้วยังค้าง "รอยืนยัน" """
        import re
        html = self._html(yellow=0, orange=3, same_orange=True)
        orange = re.findall(r'data-zone="ORANGE" data-idx="(\d+)"', html)
        self.assertEqual(sorted(orange), ["0", "1", "2", "3"])
        data = self.client.post("/summary/groups", json={"passed": [f"ORANGE:{i}" for i in orange]}).json()
        self.assertEqual(data["verdict"], "ผ่าน")
        self.assertEqual(data["counts"]["ORANGE"], 0)

    def test_passing_all_keeps_a_fail_text_card_out_of_the_summary(self):
        job = self._job()
        report = main.JOBS[job]["report"]
        keys = [f"{z}:{i}" for z in ("ORANGE", "YELLOW") for i in range(len(report["issues_by_zone"][z]))]
        passed = self.client.post(f"/summary/{job}", json={"passed": keys}).json()
        self.assertEqual(passed["verdict"], "ผ่าน")
        self.assertNotIn("ลบหน้าว่าง", passed["plain"])
        # กดไม่ผ่านใบเดียวหลังผ่านทั้งหมด = ไม่ผ่านจริงทุกอย่าง ถ้อยคำ fail_text เข้าสรุปและชีท
        empty = next(i for i, it in enumerate(report["issues_by_zone"]["ORANGE"]) if it["rule_id"] == "PAGE.EMPTY")
        failed = self.client.post(f"/summary/{job}", json={
            "passed": [k for k in keys if k != f"ORANGE:{empty}"], "failed": [f"ORANGE:{empty}"]}).json()
        self.assertEqual(failed["verdict"], "ไม่ผ่าน")
        self.assertEqual(failed["counts"]["RED"], 1)
        self.assertEqual(failed["counts"]["ORANGE"], 0)
        self.assertIn("ลบหน้าว่างที่แผ่นที่ 45 ของไฟล์ PDF ออก", failed["plain"])
        self.assertIn("ลบหน้าว่างที่แผ่นที่ 45 ของไฟล์ PDF ออก", failed["details"])


class Update182AbbreviationIsRequiredWithItsDegreeName(unittest.TestCase):
    """ระบบไม่มีตัวย่อของปริญญาที่นำเข้า = ช่องตัวย่อภาษานั้นต้องกรอก ไม่ใช่การ์ดในผลตรวจ (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569
    "เจ้าหน้าที่จะ input เข้าไปให้ ให้ระบบอ่านค่าตามที่ input ใน form")"""

    SOURCE = AnIncompleteFormIsNeverChecked.SOURCE
    setUpClass = classmethod(AnIncompleteFormIsNeverChecked.setUpClass.__func__)
    tearDown = AnIncompleteFormIsNeverChecked.tearDown

    def _check(self, **changes):
        return self.client.post("/check", data={**FORM, **changes},
                                files={"pdf": ("test.pdf", make_pdf(), "application/pdf"), **turnitin_file()})

    def test_the_server_refuses_a_thai_degree_name_without_its_abbreviation(self):
        response = self._check(degree_cover_th="ปริญญาสมมติดุษฎีบัณฑิต", degree_sig_th="ปริญญาสมมติดุษฎีบัณฑิต")
        self.assertEqual(response.status_code, 400)
        self.assertIn("ชื่อปริญญาแบบย่อในบทคัดย่อ (ไทย)", response.json()["detail"])
        self.assertEqual(main.JOBS, {})

    def test_the_server_refuses_an_empty_english_abbreviation_once(self):
        detail = self._check(degree_abbr_en="").json()["detail"]
        self.assertEqual(detail.count("ชื่อปริญญาแบบย่อในบทคัดย่อ (อังกฤษ)"), 1)

    def test_a_typed_abbreviation_is_accepted(self):
        response = self._check(degree_cover_th="ปริญญาสมมติดุษฎีบัณฑิต", degree_abbr_th="ปส.ด.")
        self.assertEqual(response.status_code, 200)

    def test_the_form_explains_an_abbreviation_the_import_could_not_fill(self):
        for lang in ("en", "th"):
            self.assertIn(f'<small class="abbr-hint" id="degree-abbr-{lang}-hint" hidden>'
                          "ระบบไม่มีตัวย่อของปริญญานี้ กรุณากรอกตัวย่อตามหลักสูตร</small>", self.html)
            self.assertIn(f'aria-describedby="degree-abbr-{lang}-hint"', self.html)
        script = self.html.split("<script>", 1)[1]
        self.assertIn("required = requiresThai || hasDegreeName('th')", script)
        self.assertIn("&& !parsed[`degree_abbr_${lang}`]", script)
        # ตั้ง required ก่อนตัวอัปเดตชิปความพร้อม — ชิปจึงไม่ครบจนกว่าจะกรอก
        self.assertLess(script.index("updateAbbrHints();\n    }"), script.index("addEventListener(ev, updateProgress)"))


class Update183VerdictPillIsOneLanguage(unittest.TestCase):
    """ป้ายผลหัวรายงาน: โหมดอังกฤษแสดงอังกฤษอย่างเดียว (อัปเดต 1.8.3) — เดิม "Result of consideration ไม่ผ่าน (Not passed)" """

    HTML = (Path(__file__).resolve().parents[1] / "templates" / "report.html").read_text(encoding="utf-8")

    def test_the_pill_has_both_languages_for_the_toggle(self):
        block = self.HTML.split('id="verdict-pill"', 1)[1].split(">", 1)[0]
        self.assertIn('data-th="{{ verdict_th }}"', block)
        self.assertIn('data-en="{{ verdict_en }}"', block)
        for english in ("'Passed'", "'Not passed'", "'Pending confirmation'"):
            self.assertIn(english, self.HTML.split("{% set verdict_en", 1)[1].split("%}", 1)[0])

    def test_the_english_label_has_no_thai(self):
        table = self.HTML.split("var VERDICT_PILL = {", 1)[1].split("};", 1)[0]
        for row in table.strip().splitlines():
            self.assertRegex(row, r"'(Passed|Not passed|Pending confirmation)'\],$")



class Update113BackToEditFromThePrecheck(unittest.TestCase):
    """ปุ่มถอยกลับไปแก้ไขในขั้นที่ 1 (อัปเดต 1.13 เจ้าของสั่ง 26 พ.ย. 2569 · ข้อมูลสมมติ)

    "เพิ่มปุ่ม ถอยกลับ ในหน้า ตรวจหน้าลงนาม เผื่ออัปโหลดไฟล์ผิด จะได้ถอยกลับมาแก้ไขไฟล์หรืออัปโหลดใหม่ได้"
    """

    STATE = {"autofilled": ["title_en", "student_name"], "ethesis_name": "ethesis-sample.pdf",
             "abbr_not_found": {"en": False, "th": True}}
    COMMITTEES = {"advisory": [{"name": "ADVISOR EXAMPLE", "role": "Major advisor"}], "exam": []}

    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        self._clear()

    def tearDown(self):
        self._clear()

    def _clear(self):
        with main.JOBS_LOCK:
            paths = [j.get(k) for j in list(main.JOBS.values()) + list(main.DRAFTS.values())
                     for k in ("pdf_path", "turnitin_path")]
            main.JOBS.clear()
            main.DRAFTS.clear()
        for path in paths:
            main._remove_book(path)

    def _form(self, **extra):
        return {**FORM, "chapters_mode": "free", "committees_json": json.dumps(self.COMMITTEES),
                "form_state": json.dumps(self.STATE), **extra}

    def _start(self):
        started = self.client.post("/check", data=self._form(), files={
            "pdf": ("wrong-book.pdf", make_pdf("WRONG BOOK"), "application/pdf"), **turnitin_file(17)})
        self.assertEqual(started.status_code, 200, started.text)
        return started.json()["job_id"]

    def _back(self, job_id):
        answer = self.client.post(f"/precheck/{job_id}/back")
        self.assertEqual(answer.status_code, 200, answer.text)
        url = answer.json()["url"]
        self.assertTrue(url.startswith("/?restore="), url)
        return url, url.split("=", 1)[1]

    def _restore_data(self, url):
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        blob = page.text.split('id="restore-data">', 1)[1].split("</script>", 1)[0]
        return json.loads(blob)

    def test_the_precheck_page_has_the_button_twice(self):
        page = self.client.get(f"/precheck/{self._start()}").text
        self.assertEqual(page.count("data-back>← ถอยกลับไปแก้ไข</button>"), 2)
        # อยู่หัวหน้าใกล้หัวข้อขั้นที่ 1 และในแถบล่างก่อนปุ่มตรวจต่อ (ปุ่มรอง ไม่ใช่คลาส go)
        self.assertLess(page.index("ขั้นที่ 1 · ตรวจหน้าลงนาม"), page.index("data-back>"))
        bar = page.split('<div class="bar">', 1)[1]
        self.assertLess(bar.index("data-back>"), bar.index('id="go"'))
        self.assertIn("คำตอบในหน้านี้จะหายไป ถอยกลับไปแก้ไขไหม", page)
        self.assertIn("'/precheck/' + JOB + '/back'", page)

    def test_the_form_comes_back_with_every_value_and_the_files(self):
        job_id = self._start()
        url, token = self._back(job_id)
        data = self._restore_data(url)
        self.assertFalse(data["missing"])
        restore = data["restore"]
        self.assertEqual(restore["token"], token)
        form = restore["form"]
        for key in ("doc_type", "format", "program_language", "title_en", "student_name", "student_id",
                    "degree_cover_en", "degree_sig_en", "degree_abbr_en", "exam_date", "year",
                    "queue_date", "checked_date", "submitted_date"):
            self.assertEqual(form[key], FORM[key], key)
        self.assertEqual(form["chapters_mode"], "free")
        self.assertEqual(json.loads(form["committees_json"]), self.COMMITTEES)
        self.assertEqual(restore["state"], self.STATE)
        self.assertEqual(restore["files"]["book"]["name"], "wrong-book.pdf")
        self.assertEqual(restore["files"]["turnitin"]["name"], "turnitin.pdf")
        self.assertGreater(restore["files"]["book"]["size"], 0)
        # กดซ้ำ (ปุ่มสองที่ / กดสองครั้ง) ได้ฉบับร่างเดิม
        self.assertEqual(self._back(job_id)[1], token)

    def test_the_plain_form_page_stays_empty(self):
        """เข้า "/" ตามปกติยังล้างฟอร์มเหมือนเดิม — ไม่มีฉบับร่าง"""
        self._back(self._start())
        data = self._restore_data("/")
        self.assertEqual(data, {"restore": None, "missing": False})
        self.assertEqual(self._restore_data("/?restore=" + "0" * 32), {"restore": None, "missing": True})

    def test_changing_only_the_book_keeps_the_turnitin_file(self):
        old_id = self._start()
        old = main._get_job(old_id)
        old_book, old_tii = old["pdf_path"], old["turnitin_path"]
        _url, token = self._back(old_id)
        again = self.client.post("/check", data=self._form(restore_token=token),
                                 files={"pdf": ("right-book.pdf", make_pdf("RIGHT BOOK"), "application/pdf")})
        self.assertEqual(again.status_code, 200, again.text)
        new = main._get_job(again.json()["job_id"])
        self.assertEqual(new["pdf_name"], "right-book.pdf")
        self.assertNotEqual(new["pdf_path"], old_book)
        self.assertEqual(new["turnitin_path"], old_tii)
        self.assertEqual(new["turnitin"]["similarity"], 17)
        self.assertEqual(new["turnitin"]["name"], "turnitin.pdf")
        self.assertFalse(Path(old_book).exists())             # ไฟล์ที่ผิดถูกลบ ไม่มีใครใช้แล้ว
        self.assertTrue(Path(old_tii).exists())
        # ฉบับร่างใช้ได้ครั้งเดียว
        self.assertNotIn(token, main.DRAFTS)
        self.assertEqual(self._restore_data("/?restore=" + token), {"restore": None, "missing": True})

    def test_sending_again_without_any_file_uses_both_old_files(self):
        old_id = self._start()
        old = main._get_job(old_id)
        _url, token = self._back(old_id)
        again = self.client.post("/check", data=self._form(restore_token=token))
        self.assertEqual(again.status_code, 200, again.text)
        new = main._get_job(again.json()["job_id"])
        self.assertEqual((new["pdf_path"], new["turnitin_path"]), (old["pdf_path"], old["turnitin_path"]))
        self.assertEqual(new["pdf_name"], "wrong-book.pdf")
        self.assertEqual(new["form_state"], self.STATE)
        # ส่งซ้ำด้วยรหัสเดิมไม่ได้ (ใช้ไปแล้ว) และไม่มีรหัสก็ต้องแนบไฟล์เล่มเหมือนเดิม
        reused = self.client.post("/check", data=self._form(restore_token=token))
        self.assertEqual(reused.status_code, 400)
        self.assertIn("รูปเล่ม", reused.json()["detail"])

    def test_a_refused_resend_keeps_the_draft(self):
        _url, token = self._back(self._start())
        refused = self.client.post("/check", data=self._form(restore_token=token),
                                   files={"pdf": ("scan.pdf", make_pdf(""), "application/pdf")})
        self.assertGreaterEqual(refused.status_code, 400)
        self.assertIn(token, main.DRAFTS)
        for key in ("pdf_path", "turnitin_path"):
            self.assertTrue(Path(main.DRAFTS[token][key]).exists(), key)

    def test_the_old_job_is_dropped(self):
        job_id = self._start()
        self._back(job_id)
        for path in (f"/precheck/{job_id}", f"/result/{job_id}"):
            page = self.client.get(path, follow_redirects=False)
            self.assertEqual(page.status_code, 410, path)
            self.assertIn("ถูกยกเลิกแล้ว", page.text)
            self.assertIn("/?restore=", page.text)             # ฉบับร่างยังอยู่ = มีลิงก์กลับไปแก้ไขต่อ
        progress = self.client.get(f"/progress/{job_id}").json()
        self.assertTrue(progress["cancelled"] and progress["done"])
        self.assertEqual(self.client.post(f"/precheck/{job_id}", json=PRECHECK_ALL_PASS).status_code, 410)
        self.assertEqual(self.client.post(f"/summary/{job_id}", json={}).status_code, 404)
        with mock.patch.object(main, "SHEET_ENABLED", True), \
                mock.patch.object(main, "SHEET_WEBHOOK_URL", "https://script.google.com/macros/s/TEST/exec"), \
                mock.patch.object(main, "SHEET_WEBHOOK_TOKEN", "secret-token"), \
                mock.patch.object(main, "_post_to_sheet", side_effect=AssertionError("ห้ามลงชีท")):
            self.assertEqual(self.client.post(f"/sheet/{job_id}", json={}).status_code, 404)
        self.assertEqual(self.client.get(f"/book/{job_id}").status_code, 404)
        self.assertEqual(self.client.get(f"/turnitin/{job_id}").status_code, 404)

    def test_the_background_check_stops(self):
        calls = []

        def slow_check(path, approved, chapters_mode="strict", progress=None, turnitin=None):
            for k in range(500):
                calls.append(k)
                progress(f"step {k}")
                time.sleep(0.01)
            return {"issues_by_zone": {}}

        with mock.patch.object(main, "run_check", side_effect=slow_check):
            job_id = self._start()
            for _ in range(200):
                if calls:
                    break
                time.sleep(0.01)
            self._back(job_id)
            for _ in range(500):
                if main._get_job(job_id)["done"]:
                    break
                time.sleep(0.01)
        job = main._get_job(job_id)
        self.assertTrue(job["done"])
        self.assertLess(len(calls), 500)
        self.assertIsNone(job["report"])
        self.assertIsNone(job["error"])
        self.assertEqual(job["stage"], "ยกเลิกแล้ว")
        # ไฟล์ย้ายไปอยู่กับฉบับร่าง — งานที่หยุดต้องไม่ลบ
        draft = main.DRAFTS[job["restore_token"]]
        self.assertTrue(Path(draft["pdf_path"]).exists())

    def test_an_expired_draft_takes_its_files_with_it(self):
        _url, token = self._back(self._start())
        paths = [main.DRAFTS[token]["pdf_path"], main.DRAFTS[token]["turnitin_path"]]
        main._prune_jobs()
        self.assertIn(token, main.DRAFTS)                     # ยังไม่หมดอายุ = ไม่ใช่ไฟล์กำพร้า
        self.assertTrue(all(Path(p).exists() for p in paths))
        with main.JOBS_LOCK:
            main.DRAFTS[token]["ts"] = time.time() - main.JOB_TTL - 10
        main._prune_jobs()
        self.assertNotIn(token, main.DRAFTS)
        self.assertFalse(any(Path(p).exists() for p in paths))

    def test_odd_form_state_is_ignored(self):
        self.assertEqual(main._form_state("not json"), {})
        self.assertEqual(main._form_state("[1, 2]"), {})
        state = main._form_state(json.dumps({"autofilled": ["title_en", "<script>", 3],
                                             "abbr_not_found": {"en": "yes"}}))
        self.assertEqual(state["autofilled"], ["title_en"])
        self.assertEqual(state["abbr_not_found"], {"en": False, "th": False})

    def test_the_form_page_script_restores_after_the_reset(self):
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        script = html.split("function resetCheckForm() {", 1)[1].split("window.addEventListener('pageshow', resetCheckForm);", 1)[0]
        self.assertLess(script.index("document.getElementById('f').reset();"), script.index("applyRestore(RESTORE)"))
        self.assertIn('name="restore_token"', html)
        self.assertIn('name="form_state"', html)
        # ใช้ฉบับร่างแล้ว ย้อนกลับมาหน้านี้ต้องได้ฟอร์มว่าง
        self.assertIn("if (RESTORE) { RESTORE = null; RESTORE_MISSING = false; history.replaceState(null, '', '/'); }", html)


class Update116PasteTheMisProfile(unittest.TestCase):
    """วางข้อความหน้าประวัตินักศึกษา (MIS) เมื่อนักศึกษายังไม่ส่ง eThesis (อัปเดต 1.16 เจ้าของ 26 พ.ย. 2569 · ข้อมูลสมมติ)"""

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"
    PAGE = "\n".join(["รหัสนักศึกษา : 6512345 GRXX/M", "ชื่อ - นามสกุล : นายสมมติ ตัวอย่าง",
                      "ชื่อภาษาอังกฤษ : Mr. SOMMOT TUAYANG", "ปริญญาที่ได้รับ(EN) : MASTER OF SCIENCE(MADE-UP)",
                      "อาจารย์ที่ปรึกษาหลัก : อาจารย์ สมชาย ใจดี"])

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        cls.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})

    def test_the_endpoint_fills_the_form(self):
        response = self.client.post("/parse-mis", data={"text": self.PAGE})
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(data["student_id"], "6512345 GRXX/M")
        self.assertEqual(data["degree_abbr_en"], "M.Sc. (MADE-UP)")
        self.assertEqual(data["committees"]["exam"], [])

    def test_text_that_is_not_the_page(self):
        for text in ("", "hello", "x" * 50):
            response = self.client.post("/parse-mis", data={"text": text})
            self.assertEqual(response.status_code, 422, text)
            self.assertEqual(response.json()["detail"], "ไม่พบข้อมูลประวัตินักศึกษาในข้อความที่วาง")
        response = self.client.post("/parse-mis", data={"text": self.PAGE + "x" * main.MIS_TEXT_MAX_CHARS})
        self.assertEqual(response.status_code, 413)

    def test_it_needs_a_login(self):
        response = TestClient(main.app).post("/parse-mis", data={"text": self.PAGE}, follow_redirects=False)
        self.assertEqual(response.status_code, 401)
        self.assertTrue(response.json()["login_required"])

    def test_the_text_is_not_kept(self):
        """ไม่เขียนไฟล์ ไม่ส่งชีท — ปลายทางเรียกแค่ตัวอ่าน · ช่องข้อความไม่มี name จึงไม่ไปกับ /check และไม่เข้าฉบับร่าง"""
        source = inspect.getsource(main.parse_mis)
        for kept in ("open(", "write", "SHEET", "logger", "logging", "print(", "DRAFTS", "JOBS"):
            self.assertNotIn(kept, source, kept)
        html = self.SOURCE.read_text(encoding="utf-8")
        box = html.split('<textarea id="mis-text"', 1)[1].split(">", 1)[0]
        self.assertNotIn("name=", box)
        self.assertNotIn("mis_text", main.RESTORE_FIELDS)

    def test_the_page_sends_it_to_the_server_and_fills_like_the_file(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        handler = html.split("document.getElementById('parse-mis-text').addEventListener('click'", 1)[1]
        handler = handler.split("\n});", 1)[0]
        self.assertIn("fetch('/parse-mis'", handler)
        self.assertIn("applyParsed(data)", handler)                 # ช่องสีเขียว + ถอยกลับไปแก้ไขคืนค่าได้แบบเดียวกัน
        self.assertIn("box.value = ''", handler)
        for manual in ("ประเภทเล่ม", "รูปแบบเล่ม", "ภาษาหลักสูตร", "กรรมการสอบ (บฑ.2)"):
            self.assertIn(manual, handler, manual)
        self.assertIn('id="mis-paste"', html)
        self.assertIn("วันที่สอบจะปรับรูปให้อัตโนมัติเมื่อเลือกภาษาหลักสูตร", handler)

    def test_the_two_date_forms_survive_going_back(self):
        """ถอยกลับมาแก้ไขแล้วเปลี่ยนภาษายังปรับรูปวันที่ได้ — สองรูปเก็บกับสภาพฟอร์ม · ผิดรูปทิ้ง"""
        variants = {"thai": {"exam_date": "7 พฤศจิกายน 2569", "year": "2569"},
                    "english": {"exam_date": "7 November 2026", "year": "2026"}}
        state = main._form_state(json.dumps({"autofilled": ["exam_date"], "exam_date_variants": variants}))
        self.assertEqual(state["exam_date_variants"], variants)
        for bad in ("x", {"thai": variants["thai"]}, {"thai": 1, "english": 2},
                    {"thai": {"exam_date": 5, "year": "2569"}, "english": variants["english"]}):
            self.assertNotIn("exam_date_variants", main._form_state(json.dumps({"exam_date_variants": bad})), bad)
        self.assertNotIn("exam_date_variants", main._form_state(json.dumps({"autofilled": ["title_en"]})))
        html = self.SOURCE.read_text(encoding="utf-8")
        self.assertIn("exam_date_variants: examDateVariants", html)
        self.assertIn("examDateVariants = state.exam_date_variants || null;", html)
        self.assertIn("addEventListener('change', syncExamDateToLanguage)", html)
        self.assertIn("ไม่มีในข้อมูลที่นำเข้า", html)                 # กล่องรายชื่อบอกว่าไม่มีกรรมการสอบ



class Update120PasteTheExamCommittee(unittest.TestCase):
    """หน้ากรรมการสอบ (บฑ.2) จาก MIS วางในช่องเดิม (อัปเดต 1.20 เจ้าของ 1 ธ.ค. 2569 · ข้อมูลสมมติ)"""

    SOURCE = Path(__file__).resolve().parents[1] / "templates" / "index.html"
    EXAM = ("ประธานสอบสารนิพนธ์\t \tรองศาสตราจารย์ ดร. สมศักดิ์ ประธานสอบ\n"
            "กรรมการสอบสารนิพนธ์\nอาจารย์ สมชาย ใจดี\nผู้ช่วยศาสตราจารย์ ดร. สมปอง ประธานสมมติ\n")

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        cls.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})

    def test_both_pages_in_one_paste(self):
        for text in (Update116PasteTheMisProfile.PAGE + "\n" + self.EXAM, self.EXAM + Update116PasteTheMisProfile.PAGE):
            response = self.client.post("/parse-mis", data={"text": text})
            self.assertEqual(response.status_code, 200)
            data = response.json()["data"]
            self.assertEqual(data["student_id"], "6512345 GRXX/M")
            self.assertEqual(data["committees"]["advisory"], [{"name": "สมชาย ใจดี", "role": "อาจารย์ที่ปรึกษาหลัก"}])
            self.assertEqual([(m["name"], m["role"]) for m in data["committees"]["exam"]],
                             [("สมศักดิ์ ประธานสอบ", "ประธานสอบ"), ("สมชาย ใจดี", "กรรมการสอบ"),
                              ("สมปอง ประธานสมมติ", "กรรมการสอบ")])

    def test_the_exam_page_alone_fills_only_the_exam_committee(self):
        response = self.client.post("/parse-mis", data={"text": self.EXAM})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.json()["data"]), ["committees"])
        html = self.SOURCE.read_text(encoding="utf-8")
        handler = html.split("document.getElementById('parse-mis-text').addEventListener('click'", 1)[1]
        handler = handler.split("\n});", 1)[0]
        branch = handler.split("if (!data.student_id && exam.length) {", 1)[1].split("return;", 1)[0]
        self.assertNotIn("applyParsed", branch)                      # ไม่ล้างช่องอื่น
        self.assertIn("advisory: Array.isArray(current.advisory) ? current.advisory : []", branch)   # ที่ปรึกษาเดิมคงอยู่
        self.assertIn("renderCommitteeSummary(merged)", branch)
        self.assertIn("ช่องอื่นคงเดิม", branch)
        # วางทั้งหน้า: ข้อความบอกจำนวนกรรมการสอบ · ไม่ได้วางหน้ากรรมการสอบ = ระบบไม่นับหน้าลงนาม 2
        self.assertIn("กรรมการสอบ (บฑ.2) ${exam.length} คน", handler)
        self.assertIn("ไม่ได้วางหน้ากรรมการสอบ (บฑ.2) ระบบจะไม่นับรายชื่อบนหน้าลงนาม 2", handler)

    def test_the_hint_says_the_exam_page_can_follow(self):
        html = self.SOURCE.read_text(encoding="utf-8")
        paste = html.split('<details class="mis-paste" id="mis-paste">', 1)[1].split("</details>", 1)[0]
        self.assertIn("หน้ากรรมการสอบ (บฑ.2) อยู่อีกหน้าหนึ่ง คัดลอกมาวางต่อท้ายในช่องเดียวกันได้", paste)
        self.assertNotIn("หน้านี้ไม่มีกรรมการสอบ", paste)

class Update116RedBackButton(unittest.TestCase):
    """ปุ่ม "← ถอยกลับไปแก้ไข" สีแดงเด่นชัด (อัปเดต 1.16 เจ้าของ 26 พ.ย. 2569 "ถอยกลับไปแก้ไขของเด่นชัดแบบว่า สีแดง หน่อย")"""

    CSS = (Path(__file__).resolve().parents[1] / "templates" / "precheck.html").read_text(encoding="utf-8")

    def _rule(self, selector):
        import re
        return re.search(r"(?m)^  " + re.escape(selector) + r" \{([^}]*)\}", self.CSS).group(1)

    def _token(self, name):
        import re
        return re.search(r"--" + name + r":(#[0-9a-f]{6})", self.CSS).group(1)

    @staticmethod
    def _ratio(a, b):
        def lum(hex_colour):
            c = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
            return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    def test_red_with_white_text_that_passes_contrast(self):
        back = self._rule(".back")
        self.assertIn("background:var(--bad)", back)
        self.assertIn("color:#fff", back)
        self.assertIn("background:var(--bad-hover)", self._rule(".back:hover:not([disabled])"))
        self.assertIn("box-shadow:var(--ring)", self._rule(".back:focus-visible"))
        for token in ("bad", "bad-hover"):
            self.assertGreaterEqual(self._ratio("#ffffff", self._token(token)), 4.5, token)

    def test_the_bar_button_is_as_big_as_continue_and_continue_keeps_its_colour(self):
        back, go = self._rule(".back"), self._rule(".go")
        for part in ("padding:12px 26px", "font-size:.98rem", "font-weight:700"):
            self.assertIn(part, back, part)
            self.assertIn(part, go, part)
        self.assertIn("var(--navy)", go)
        self.assertNotIn("--bad", go)


class Update201SharedColours(unittest.TestCase):
    """อัปเดต 2.0.1 (เจ้าของเลือกแนว ก "น้ำเงินทองมหิดล ปรับให้สดขึ้น" 17 ธ.ค. 2569)

    ทุกหน้าประกาศ :root ของตัวเอง ชุดสีหลักต้องได้ค่าเดียวกันทุกหน้า และทุกคู่สีที่ใช้กับตัวอักษร
    ต้องผ่าน WCAG AA (4.5:1 ตัวเล็ก · 3:1 ขอบปุ่มและวงโฟกัส) — แก้ค่าแล้วเทสต์นี้บอกทันทีถ้าตก
    สีที่มีความหมายตามกติกา และสีของรายงานที่พิมพ์ออกมาต้องคงเดิม
    """
    PAGES = ("index.html", "login.html", "precheck.html", "report.html", "rules.html")
    BRAND = ("--navy", "--navy-2", "--navy-3", "--navy-soft", "--gold", "--gold-soft", "--gold-line", "--gold-ink",
             "--bg", "--surface", "--line", "--line-2", "--line-ctl", "--ink", "--ink-2", "--ink-3", "--ring")

    @staticmethod
    def _root(name):
        import re
        text = (Path(__file__).resolve().parent.parent / "templates" / name).read_text(encoding="utf-8")
        block = re.search(r":root \{(.*?)\}", text, re.S).group(1)
        block = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
        return {k.strip(): v.strip() for k, v in re.findall(r"(--[a-z0-9-]+):([^;]+)", block)}

    @staticmethod
    def _ratio(a, b):
        def lum(h):
            h = h.lstrip("#")
            def ch(v):
                v /= 255
                return v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4
            r, g, bl = (ch(int(h[i:i + 2], 16)) for i in (0, 2, 4))
            return .2126 * r + .7152 * g + .0722 * bl
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + .05) / (lo + .05)

    def test_every_page_uses_the_same_brand_colours(self):
        first = self._root(self.PAGES[0])
        for name in self.PAGES:
            root = self._root(name)
            for key in self.BRAND:
                self.assertEqual(root.get(key), first[key], f"{name} {key}")

    def test_the_palette_is_the_brighter_navy_and_gold(self):
        root = self._root("index.html")
        self.assertEqual(root["--navy"], "#1b3f7a")
        self.assertEqual(root["--gold"], "#d4a72c")
        self.assertEqual(root["--bg"], "#f3f6fb")
        self.assertEqual(root["--line"], "#d9e2f0")
        self.assertEqual(root["--surface"], "#ffffff")

    def test_text_colour_pairs_pass_wcag_aa(self):
        c = self._root("index.html")
        small = [("#ffffff", "--navy"), ("#ffffff", "--navy-2"), ("#ffffff", "--navy-3"),
                 ("--navy", "--surface"), ("--navy", "--bg"), ("--navy", "--navy-soft"), ("--navy", "--gold-soft"),
                 ("--navy-2", "--navy-soft"), ("--navy-3", "--surface"), ("--navy-3", "--bg"),
                 ("--ink", "--bg"), ("--ink-2", "--bg"), ("--ink-3", "--surface"), ("--ink-3", "--bg"),
                 ("--ink-3", "--navy-soft"), ("--ink-3", "#e3ecfa"),
                 ("--gold-ink", "--gold"), ("--gold-ink", "--gold-soft")]
        for fg, bg in small:
            ratio = self._ratio(c.get(fg, fg), c.get(bg, bg))
            self.assertGreaterEqual(ratio, 4.5, f"{fg} on {bg} = {ratio:.2f}")
        for bg in ("--surface", "--bg", "--navy-soft"):
            ratio = self._ratio(c["--line-ctl"], c[bg])
            self.assertGreaterEqual(ratio, 3, f"button border on {bg} = {ratio:.2f}")

    def test_the_focus_ring_stands_out(self):
        import re
        c = self._root("index.html")
        r, g, b, alpha = re.search(r"rgba\((\d+),(\d+),(\d+),([.\d]+)\)", c["--ring"]).groups()
        for bg in ("--surface", "--bg", "--navy-soft"):
            base = c[bg].lstrip("#")
            mixed = "#" + "".join("%02x" % round(int(v) * float(alpha) + int(base[i:i + 2], 16) * (1 - float(alpha)))
                                  for v, i in ((r, 0), (g, 2), (b, 4)))
            self.assertGreaterEqual(self._ratio(mixed, c[bg]), 3, f"ring on {bg}")

    def test_gold_carries_dark_text_never_white(self):
        import re
        for name in self.PAGES:
            text = (Path(__file__).resolve().parent.parent / "templates" / name).read_text(encoding="utf-8")
            for rule in re.findall(r"\{[^{}]*background:var\(--gold\)[^{}]*\}", text):
                self.assertNotIn("color:#fff", rule, name)

    def test_rule_colours_did_not_change(self):
        report = self._root("report.html")
        for key, value in {"--red": "#c0392b", "--red-bg": "#fdf1f0", "--orange": "#c77c0e", "--orange-bg": "#fdf5ea",
                           "--orange-ink": "#a8640a", "--yellow": "#a8870a", "--yellow-bg": "#fdf9e7",
                           "--yellow-ink": "#8a6d00", "--green": "#1a7a43", "--green-bg": "#eaf7ef",
                           "--purple": "#7d3c98", "--purple-bg": "#f8f2fb"}.items():
            self.assertEqual(report[key], value, key)

    def test_the_printed_report_keeps_the_old_colours(self):
        text = (Path(__file__).resolve().parent.parent / "templates" / "report.html").read_text(encoding="utf-8")
        tail = text.split("อัปเดต 2.0.1: สีหน้าจอเปลี่ยน", 1)[1].split("</style>", 1)[0]
        self.assertIn("@media print", tail)
        for old in ("--navy:#16365a", "--navy-3:#2f6db3", "--navy-soft:#eef3fa", "--line-2:#d5dde8", "--ink-3:#5f6d7e"):
            self.assertIn(old, tail)

