"""อัปเดต 2.10 — เช็กลิสต์โครงสร้างหน้าลงนามข้อ (7) และระบบตอบข้อ (4)/(7) ล่วงหน้าในขั้นที่ 1

ข้อ (7): "ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด และเลื่อนรายชื่ออาจารย์ฝั่งขวาขึ้น ให้คนแรกอยู่แถวเดียวกับนักศึกษา"
เข้าข้อความเฉพาะเมื่อตอบไม่ผ่าน (SIGNATURE_LAYOUT_OPT_IN) และขั้นที่ 1 เว้นไม่ตอบได้ (SIGNATURE_LAYOUT_OPTIONAL)
ระบบเสนอ: พบ = ไม่ผ่าน · อ่านหน้าได้และไม่พบ = ผ่าน · สแกน / ฟอนต์เพี้ยน / อ่านไม่ได้ = ไม่เสนอ
ข้อ (4) = ป้ายบทบาทใต้ชื่อ/คุณวุฒิของช่องกรรมการ (signature_role_labels) · ข้อ (7) = ตัวเดียวกับข้อแดง 2.9 (student_slot_pages)

ชื่อทุกชื่อในเทสต์เป็นชื่อสมมุติ
"""
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("MAX_UPLOAD_MB", "1")
os.environ.setdefault("APP_PASSWORD", "test-password")

import checker
from checker import signature_role_labels

DOTS = "………………"
WHITE = (1, 1, 1)
WRONG = checker.SIGNATURE_LAYOUT_WRONG
ITEM = checker.SIGNATURE_ITEM_PREFIX
TH7 = ("(7) ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด และเลื่อนรายชื่ออาจารย์ฝั่งขวาขึ้น "
       "ให้คนแรกอยู่แถวเดียวกับนักศึกษา")
EN7 = ("(7) The student's signature slot must be the top-left slot. Move the committee names on the right up "
       "so that the first name is on the same row as the student.")


class _Page:
    height, width = 842, 595
    chars = []

    def __init__(self, words):
        self.words = words

    def extract_words(self, **_kwargs):
        return self.words


def line(top, left="", right="", left_color=None, right_color=None):
    words = [{"text": tok, "top": top, "x0": 60 + k * 40, "non_stroking_color": left_color}
             for k, tok in enumerate(left.split())]
    return words + [{"text": tok, "top": top, "x0": 320 + k * 40, "non_stroking_color": right_color}
                    for k, tok in enumerate(right.split())]


def page(cells, institution=True, head=(), right_color=None):
    """cells = [(ชื่อซ้าย, ชื่อขวา, [(ใต้ชื่อซ้าย, ใต้ชื่อขวา), ...])] · head = บรรทัดเหนือเส้นประแรก (ป้าย template)"""
    words, top = [], 60
    for left, right in head:
        words += line(top, left, right)
        top += 14
    top = 100
    for left_name, right_name, below in cells:
        words += line(top, DOTS, DOTS)
        words += line(top + 30, left_name, right_name)
        for k, (left_below, right_below) in enumerate(below, start=1):
            words += line(top + 30 + 13 * k, left_below, right_below, right_color=right_color)
        top += 90
    if institution:
        words += line(top, DOTS, DOTS)
        words += line(top + 30, "Prof. Dean Madeup,", "Prof. Head Madeup,")
        words += line(top + 43, "Dean", "Program Director")
        words += line(top + 56, "", "Chairman")
    return _Page(words)


def teacher(n):
    return f"Assoc. Prof. Teacher{n} Madeup,"


def qual(n):
    return f"Ph.D. (Field {n})"


def template(roles=("", "", "", "", ""), left_roles=None):
    """นักศึกษาซ้ายบน · อาจารย์ขวา 1–5 · roles = ป้ายใต้คุณวุฒิของอาจารย์ขวาแต่ละคน ('' = ไม่มี)"""
    cells = [("Miss Student Madeup", teacher(1), [("Candidate", qual(1)), ("", roles[0])])]
    for k in range(1, 5):
        left = left_roles[k] if left_roles and k in left_roles else None
        cells.append((teacher(10 - k) if left is not None else "", teacher(k + 1),
                      [(qual(10 - k) if left is not None else "", qual(k + 1)), (left or "", roles[k])]))
    return page(cells)


class Wording(unittest.TestCase):
    def _choice(self):
        return checker.STAFF_CHOICE_BY_ID[WRONG][1]

    def test_item_seven_follows_item_six_in_both_languages(self):
        for field, seven in (("text", TH7), ("text_en", EN7)):
            lines = self._choice()[field].split("\n")
            self.assertIn(seven, lines, field)
            at = lines.index(seven)
            self.assertTrue(lines[at - 1].startswith("(6) "), field)
            self.assertEqual(lines[at + 1], "", field)
            self.assertEqual([n for n, _ in checker.signature_layout_items(self._choice()[field])],
                             [1, 2, 3, 4, 5, 6, 7])
        # หน้ารายงานแปลทีละบรรทัด — บรรทัดที่มีข้อความของสองภาษาต้องเท่ากัน
        count = [len([t for t in self._choice()[f].split("\n") if t.strip()]) for f in ("text", "text_en")]
        self.assertEqual(count[0], count[1])

    def test_item_seven_is_opt_in_and_optional(self):
        self.assertIn(7, checker.SIGNATURE_LAYOUT_OPT_IN)
        self.assertIn(6, checker.SIGNATURE_LAYOUT_OPT_IN)
        self.assertEqual(checker.SIGNATURE_LAYOUT_OPTIONAL, frozenset({7}))
        text = checker.signature_layout_text(self._choice()["text"], set())
        self.assertNotIn("ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด", text)
        self.assertEqual(text, checker.signature_layout_text(self._choice()["text"], {1, 2, 3, 4, 5}))

    def test_ticking_seven_alone_gives_only_that_item(self):
        report = checker.check_result(checker.Report())
        text = checker.plain_summary(report, staff=[WRONG, f"{ITEM}7"])
        self.assertIn("(1) ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด", text)
        self.assertNotIn("(2)", text)
        english = checker.signature_layout_text(self._choice()["text_en"], {4, 7})
        self.assertIn("(1) Remove all positions listed below", english)
        self.assertIn("(2) The student's signature slot must be the top-left slot.", english)


class RoleLabels(unittest.TestCase):
    def test_a_clean_template_has_no_role_labels(self):
        self.assertEqual([], signature_role_labels(template()))

    def test_labels_under_the_degree_are_found_by_slot(self):
        found = signature_role_labels(template(roles=("Major advisor", "Co-advisor", "", "", "Member")))
        self.assertEqual([(1, "Major advisor"), (2, "Co-advisor"), (5, "Member")], found)

    def test_spelling_variants_and_thai_labels(self):
        for label in ("(Chair)", "Co-Advisor", "CHAIRPERSON", "Chairman", "Advisor", "กรรมการ", "ประธานกรรมการ",
                      "อาจารย์ที่ปรึกษาหลัก", "อาจารย์ที่ปรึกษาร่วม", "ประธาน"):
            with self.subTest(label=label):
                self.assertEqual([(1, label)], signature_role_labels(template(roles=(label, "", "", "", ""))))

    def test_left_column_members_count_too(self):
        found = signature_role_labels(template(left_roles={1: "Member", 2: ""}))
        self.assertEqual([(9, "Member")], found)

    def test_the_student_label_does_not_count(self):
        cells = [("Miss Student Madeup", teacher(1), [("ผู้วิจัย", qual(1))])]
        self.assertEqual([], signature_role_labels(page(cells)))

    def test_the_institution_row_does_not_count(self):
        # แถวสถาบันมี "Chairman" ใต้ "Program Director" (page() ใส่ไว้) — ไม่ใช่ช่องกรรมการ
        self.assertEqual([], signature_role_labels(template()))

    def test_white_filled_labels_do_not_count(self):
        cells = [("Miss Student Madeup", teacher(1), [("Candidate", qual(1)), ("", "Member")])]
        self.assertEqual([], signature_role_labels(page(cells, right_color=WHITE)))

    def test_template_labels_above_the_first_dotted_line_do_not_count(self):
        cells = [("Miss Student Madeup", teacher(1), [("Candidate", qual(1))])]
        self.assertEqual([], signature_role_labels(page(cells, head=[("", "Major advisor"), ("", "Chair")])))

    def test_a_template_label_under_the_title_dots_does_not_count(self):
        # เล่มจริง (อัปเดต 2.10): เส้นประใต้ชื่อเรื่องอยู่เหนือหัวข้อคณะกรรมการ ถูกอ่านเป็นแถวช่อง แล้วป้ายของ template
        # ("อาจารย์ที่ปรึกษาหลัก" ชิดขวา) ตกไปอยู่ใต้ช่องปลอมนั้น — ไม่ใช่ป้ายใต้คุณวุฒิของอาจารย์
        head = [(DOTS, ""), ("", "Thesis Advisory Committee"), ("", "อาจารย์ที่ปรึกษาหลัก")]
        cells = [("Miss Student Madeup", teacher(1), [("Candidate", qual(1))]),
                 ("", teacher(2), [("", qual(2))])]
        self.assertEqual([], signature_role_labels(page(cells, head=head)))
        self.assertEqual("", checker.signature_student_placement(page(cells, head=head)))

    def test_an_empty_slot_with_a_label_does_not_count(self):
        cells = [("Miss Student Madeup", teacher(1), [("Candidate", qual(1))]),
                 ("", "Academic rank First Name Last name,", [("", "Degree (Subject)"), ("", "Member")])]
        self.assertEqual([], signature_role_labels(page(cells)))

    def test_student_in_the_top_right_slot(self):
        cells = [("", "Miss Student Madeup", [("", "Candidate")]),
                 ("", teacher(1), [("", qual(1)), ("", "Chair")]),
                 ("", teacher(2), [("", qual(2)), ("", "Member")])]
        self.assertEqual([(1, "Chair"), (2, "Member")], signature_role_labels(page(cells)))
        self.assertEqual("right", checker.signature_student_placement(page(cells)))


class _Pdf:
    def __init__(self, pages):
        self.pages = pages

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class LayoutAuto(unittest.TestCase):
    """checker.signature_layout_auto — หน้าที่ 0 = ปก (ชื่อนักศึกษา) · หน้าลงนามคือแผ่นที่ 2 และ 3"""
    PREVIEW = [{"index": 1, "label": "i"}, {"index": 2, "label": "ii"}]

    def _auto(self, sig1, sig2, texts=None, damaged=(), preview=None):
        pages = [_Page([]), sig1, sig2]
        texts = texts or {0: "cover", 1: "signature page one", 2: "signature page two"}
        approved = {"student_name": "Miss Student Madeup"}
        with mock.patch.object(checker.pdfplumber, "open", return_value=_Pdf(pages)), \
                mock.patch.object(checker, "_page_text", side_effect=lambda pg: texts[pages.index(pg)]), \
                mock.patch.object(checker, "font_damage_score",
                                  side_effect=lambda pg, _t=None: pages.index(pg) in damaged):
            return checker.signature_layout_auto("book.pdf", approved, self.PREVIEW if preview is None else preview)

    def _right_student(self, label=""):
        return page([("", "Miss Student Madeup", [("", "Candidate")]),
                     ("", teacher(1), [("", qual(1)), ("", label)])])

    BOTH = ["หน้าลงนาม 1", "หน้าลงนาม 2"]

    def test_clean_pages_propose_pass_for_both(self):
        self.assertEqual({"4": {"answer": "pass", "pages": self.BOTH}, "7": {"answer": "pass", "pages": self.BOTH}},
                         self._auto(template(), template()))

    def test_found_on_a_page_proposes_fail_with_the_page(self):
        auto = self._auto(template(roles=("Chair", "", "", "", "")), self._right_student())
        self.assertEqual({"answer": "fail", "pages": ["หน้าลงนาม 1"], "labels": ["Chair"]}, auto["4"])
        self.assertEqual({"answer": "fail", "pages": ["หน้าลงนาม 2"]}, auto["7"])

    def test_both_pages_and_the_labels_found(self):
        auto = self._auto(template(roles=("Major advisor", "Co-advisor", "Co-advisor", "", "")),
                          self._right_student("Member"))
        self.assertEqual({"answer": "fail", "pages": self.BOTH, "labels": ["Major advisor", "Co-advisor", "Member"]},
                         auto["4"])
        self.assertEqual({"answer": "fail", "pages": ["หน้าลงนาม 2"]}, auto["7"])

    def test_pass_needs_both_signature_pages(self):
        one = [{"index": 1, "label": "i"}]
        self.assertEqual({}, self._auto(template(), template(), preview=one))
        self.assertEqual({"4": {"answer": "fail", "pages": ["หน้าลงนาม 1"], "labels": ["Chair"]}},
                         self._auto(template(roles=("Chair", "", "", "", "")), template(), preview=one))

    def test_scanned_pages_propose_nothing(self):
        scanned = [{"index": 1, "label": "", "scanned": True}, {"index": 2, "label": "ii"}]
        self.assertEqual({}, self._auto(self._right_student("Chair"), template(), preview=scanned))
        self.assertEqual({}, self._auto(template(), template(), preview=[]))

    def test_a_font_damaged_page_leaves_pass_blank(self):
        self.assertEqual({}, self._auto(template(), template(), damaged={2}))
        # พบบนหน้าที่อ่านได้ = ไม่ผ่านอยู่ดี · หน้าที่ฟอนต์เพี้ยนไม่ฟันธง
        auto = self._auto(self._right_student("Chair"), self._right_student("Chair"), damaged={2})
        self.assertEqual({"4": {"answer": "fail", "pages": ["หน้าลงนาม 1"], "labels": ["Chair"]},
                          "7": {"answer": "fail", "pages": ["หน้าลงนาม 1"]}}, auto)

    def test_unreadable_text_or_no_committee_leaves_pass_blank(self):
        texts = {0: "cover", 1: "signature page one", 2: "ช่อง า ลอย"}
        self.assertEqual({}, self._auto(template(), template(), texts=texts))
        self.assertEqual({}, self._auto(template(), _Page([])))


def _student_slot_report(overrides=None, other_red=False):
    """รายงานที่มีข้อแดงนักศึกษาอยู่ผิดช่อง สร้างด้วยฟังก์ชันจริงของ run_check (ผลอ่านหน้าจำลอง)"""
    rep = checker.Report()
    if other_red:
        rep.add("RED", "front_matter", "หน้าปก", "ข้อแดงอื่น", "ข้อที่ควรเป็น", "", "FRONT.COVER")
    with mock.patch.object(checker, "student_slot_pages", return_value=[1, 2]), \
            mock.patch.object(checker, "RULE_OVERRIDES", overrides):
        checker._report_student_slot(rep, "book.pdf", [1, 2], ["", "x", "y"], lambda i: f"หน้า {'i' * i}")
    return checker.check_result(rep)


class _EditedWording:
    """ถ้อยคำที่เจ้าหน้าที่แก้ที่หน้า /rules (rule_overrides.adjust_issue) — ข้อแดงยังต้องหาเจอ"""
    def adjust_issue(self, rule_id, zone, loc, found, expected, fix, line):
        return zone, "ถ้อยคำที่เจ้าหน้าที่แก้เอง", expected, fix, {"rule_case": "x"}


class RedItemAndItemSeven(unittest.TestCase):
    """ข้อแดง "นักศึกษาอยู่ผิดช่อง" (2.9) กับข้อ (7): นักศึกษาได้ข้อความเรื่องนี้ครั้งเดียวในทุกทาง"""
    STAFF7 = [WRONG, f"{ITEM}7"]

    def _all(self, report, staff=(), false_alarms=()):
        staff, false_alarms = list(staff), list(false_alarms)
        text = checker.plain_summary(report, staff=staff, false_alarms=false_alarms)
        row = checker.sheet_row(report, [], [], staff, false_alarms)
        return (text.count("ช่องลงนามของนักศึกษา"), row["details"].count("ช่องลงนามของนักศึกษา"),
                checker.zone_counts(report, staff=staff, false_alarms=false_alarms)["RED"],
                checker.summary_verdict(report, staff=staff, false_alarms=false_alarms))

    def test_the_red_item_carries_its_checklist_number(self):
        reds = _student_slot_report()["issues_by_zone"]["RED"]
        self.assertEqual(1, len(reds))
        self.assertEqual(7, reds[0][checker.LAYOUT_ITEM_KEY])
        self.assertEqual(checker.STUDENT_SLOT_FOUND, reds[0]["found"])

    def test_unanswered_item_seven_keeps_the_red_item(self):
        report = _student_slot_report()
        self.assertEqual((1, 1, 1, "ไม่ผ่าน"), self._all(report))
        self.assertEqual((1, 1, 1, "ไม่ผ่าน"), self._all(report, ["SIGNATURE_LAYOUT_OK"]))
        self.assertEqual((1, 1, 2, "ไม่ผ่าน"), self._all(report, [WRONG, f"{ITEM}4"]))
        self.assertEqual((1, 1, 2, "ไม่ผ่าน"), self._all(report, [WRONG]))       # ไม่ติ๊กข้อใด = (1)-(5) เดิม

    def test_failing_item_seven_says_it_once_and_still_fails(self):
        report = _student_slot_report()
        self.assertEqual((1, 1, 1, "ไม่ผ่าน"), self._all(report, self.STAFF7))
        text = checker.plain_summary(report, staff=self.STAFF7)
        self.assertIn("(1) ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด", text)
        self.assertNotIn(checker.STUDENT_SLOT_FOUND, text)
        self.assertEqual((1, 1, 2, "ไม่ผ่าน"), self._all(_student_slot_report(other_red=True), self.STAFF7))
        # รายงานตัวจริงไม่ถูกแตะ — เอาข้อ (7) ออกแล้วข้อแดงกลับมา
        self.assertEqual(1, len(report["issues_by_zone"]["RED"]))
        self.assertIn(checker.STUDENT_SLOT_FOUND, checker.plain_summary(report, staff=[WRONG, f"{ITEM}4"]))

    def test_passing_item_seven_uses_the_false_alarm(self):
        report = _student_slot_report()
        self.assertEqual((0, 0, 0, "ผ่าน"), self._all(report, ["SIGNATURE_LAYOUT_OK"], ["RED:0"]))
        self.assertEqual([report["issues_by_zone"]["RED"][0]], checker.false_alarm_issues(report, ["RED:0"]))
        # ระบบตรวจผิด + ติ๊กข้อ (7) ก็ยังครั้งเดียว
        self.assertEqual((1, 1, 1, "ไม่ผ่าน"), self._all(report, self.STAFF7, ["RED:0"]))

    def test_false_alarm_indices_still_point_at_the_original_cards(self):
        report = _student_slot_report(other_red=True)
        reds = report["issues_by_zone"]["RED"]
        slot = next(i for i, issue in enumerate(reds) if issue.get(checker.LAYOUT_ITEM_KEY))
        other = 1 - slot
        # ข้อแดงอื่นกด "ระบบตรวจผิด" + ติ๊กข้อ (7) = ไม่เหลือข้อแดง แต่ข้อ (7) ยังทำให้ไม่ผ่าน
        self.assertEqual((1, 1, 1, "ไม่ผ่าน"), self._all(report, self.STAFF7, [f"RED:{other}"]))
        self.assertEqual((0, 0, 1, "ไม่ผ่าน"), self._all(report, [], [f"RED:{slot}"]))

    def test_edited_wording_is_still_found(self):
        report = _student_slot_report(overrides=_EditedWording())
        red = report["issues_by_zone"]["RED"][0]
        self.assertEqual("ถ้อยคำที่เจ้าหน้าที่แก้เอง", red["found"])
        self.assertEqual(7, red[checker.LAYOUT_ITEM_KEY])
        text = checker.plain_summary(report, staff=self.STAFF7)
        self.assertNotIn("ถ้อยคำที่เจ้าหน้าที่แก้เอง", text)
        self.assertEqual(1, text.count("ช่องลงนามของนักศึกษา"))
        self.assertEqual(1, checker.zone_counts(report, staff=self.STAFF7)["RED"])

    def test_staff_blocks_and_pending_follow_the_same_view(self):
        report = _student_slot_report()
        self.assertEqual(checker.staff_blocks(report, [], [], self.STAFF7, []),
                         checker.staff_blocks(report, [], [], [WRONG, f"{ITEM}7", f"{ITEM}4"], []))
        self.assertEqual(checker.sheet_staff_pending(report, [], [], self.STAFF7, []),
                         checker.sheet_staff_pending(report, [], [], [WRONG, f"{ITEM}4"], []))


class Step1Page(unittest.TestCase):
    """ขั้นที่ 1: คำตอบที่ระบบเสนอ · ข้อ (7) เว้นไม่ตอบได้ · คำตอบเดิมไม่ถูกทับ · คำขอแบบเดิม 6 ข้อยังรับ"""
    PROPOSED = {"4": {"answer": "fail", "pages": ["หน้าลงนาม 1", "หน้าลงนาม 2"], "labels": ["Co-advisor", "Member"]},
                "7": {"answer": "pass", "pages": ["หน้าลงนาม 1", "หน้าลงนาม 2"]}}

    def setUp(self):
        import main
        from fastapi.testclient import TestClient
        from test_web import FORM, make_pdf, turnitin_file
        self.main = main
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        main.JOBS.clear()
        self._new = lambda: self.client.post("/check", data=FORM, files={
            "pdf": ("b.pdf", make_pdf(), "application/pdf"), **turnitin_file(13)}).json()["job_id"]

    def tearDown(self):
        for job in list(self.main.JOBS.values()):
            if job.get("pdf_path"):
                self.main._remove_book(job["pdf_path"])
        self.main.JOBS.clear()

    def _answer(self, items, **extra):
        return {"sections_ok": ["advisory", "exam", "program_head", "faculty_head"], "items": items, **extra}

    def _page(self, proposed=None):
        with mock.patch.object(self.main, "signature_layout_auto", return_value=self.PROPOSED if proposed is None else proposed):
            job_id = self._new()
            return job_id, self.client.get(f"/precheck/{job_id}").text

    def test_the_page_shows_the_proposals_and_the_optional_item(self):
        job_id, html = self._page()
        self.assertIn('<div class="item" data-item="4" data-auto-answer="fail">', html)
        self.assertIn('<span class="sys fail" data-sys>ระบบเสนอ: ไม่ผ่าน (พบ "Co-advisor", "Member" '
                      'ที่หน้าลงนาม 1 และ 2)</span>', html)
        self.assertIn('<div class="item" data-item="7" data-auto-answer="pass" data-optional="1">', html)
        self.assertIn('<span class="sys pass" data-sys>ระบบเสนอ: ผ่าน (ไม่พบในหน้าลงนาม 1 และ 2)</span>', html)
        self.assertIn("ข้อนี้เว้นไม่ตอบได้", html)
        self.assertIn('<div class="item" data-item="1">', html)            # ข้ออื่นไม่มีคำตอบที่ระบบเสนอ
        self.assertEqual(self.PROPOSED, self.main._get_job(job_id)["layout_auto"])
        # ค่าเริ่มต้นเฉพาะตอนยังไม่เคยตอบ (ทาง ANSWERED ใช้คำตอบเดิม) · ปุ่มผ่านทั้งหมดไม่ทับข้อที่ระบบพบ
        self.assertIn("items.forEach(function(row){ if (proposed(row)) setAnswer(row, proposed(row)); });", html)
        self.assertIn("if (proposed(row) === 'fail' && answers[row.dataset.item] === 'fail')", html)
        self.assertIn("' ไม่ผ่าน จึงไม่ได้กดผ่านให้ ถ้าดูแล้วระบบพบผิด ให้กดผ่านที่ข้อนั้นเอง'", html)
        self.assertIn("setAnswer(row, beforePassAll ? beforePassAll[row.dataset.item] : proposed(row));", html)
        self.assertNotIn("window.confirm('ระบบพบ", html)

    def test_no_proposal_leaves_the_items_blank(self):
        _job_id, html = self._page(proposed={})
        self.assertIn('<div class="item" data-item="4">', html)
        self.assertIn('<div class="item" data-item="7" data-optional="1">', html)
        self.assertNotIn("data-sys>", html)

    def test_the_proposal_is_read_once_from_the_book(self):
        with mock.patch.object(self.main, "signature_layout_auto", return_value={}) as auto:
            job_id = self._new()
            self.client.get(f"/precheck/{job_id}")
            self.client.get(f"/precheck/{job_id}")
        self.assertEqual(1, auto.call_count)
        path, approved, preview = auto.call_args.args
        self.assertTrue(path.endswith(".pdf"))
        self.assertEqual(self.main._get_job(job_id)["approved"], approved)
        with mock.patch.object(self.main, "signature_layout_auto", side_effect=RuntimeError("x")):
            job_id = self._new()
            self.client.get(f"/precheck/{job_id}")
        self.assertEqual({}, self.main._get_job(job_id)["layout_auto"])

    def test_item_seven_may_be_left_out_but_the_others_may_not(self):
        job_id, _html = self._page()
        six = {str(n): "pass" for n in range(1, 7)}
        self.assertEqual(400, self.client.post(f"/precheck/{job_id}",
                                               json=self._answer({**six, "4": None})).status_code)
        self.assertEqual(400, self.client.post(f"/precheck/{job_id}",
                                               json=self._answer({**six, "7": "maybe"})).status_code)
        self.assertEqual(400, self.client.post(f"/precheck/{job_id}",
                                               json=self._answer({**six, "8": "pass"})).status_code)
        reply = self.client.post(f"/precheck/{job_id}", json=self._answer({**six, "4": "fail"})).json()
        self.assertEqual([4], reply["failed_items"])
        self.assertNotIn("answered_optional", reply)                     # ไม่ตอบข้อ (7) = คำตอบหน้าตาเดิม
        self.assertEqual({"4": "fail", "7": "pass"}, reply["auto_items"])

    def test_an_answered_item_seven_is_remembered(self):
        job_id, _html = self._page()
        items = {**{str(n): "pass" for n in range(1, 8)}, "7": "fail"}
        reply = self.client.post(f"/precheck/{job_id}", json=self._answer(items)).json()
        self.assertEqual([7], reply["failed_items"])
        self.assertEqual([7], reply["answered_optional"])
        passed = self.client.post(f"/precheck/{job_id}",
                                  json=self._answer({str(n): "pass" for n in range(1, 8)})).json()
        self.assertEqual([], passed["failed_items"])
        self.assertEqual([7], passed["answered_optional"])
        # ตอบซ้ำ = คงคำตอบที่ระบบเสนอตอนตอบครั้งแรก
        with self.main.JOBS_LOCK:
            self.main.JOBS[job_id]["layout_auto"] = {}
        again = self.client.post(f"/precheck/{job_id}", json=self._answer(items)).json()
        self.assertEqual({"4": "fail", "7": "pass"}, again["auto_items"])
        html = self.client.get(f"/precheck/{job_id}").text
        self.assertIn('"answered_optional": [7]', html)
        self.assertIn("var optionalSet = (ANSWERED.answered_optional || []).map(String);", html)

    def _report_page(self, answer):
        job_id, _html = self._page(proposed={"7": {"answer": "fail", "pages": ["หน้าลงนาม 1"]}})
        self.client.post(f"/precheck/{job_id}", json=self._answer(answer))
        for _ in range(500):
            if self.main._get_job(job_id)["done"]:
                break
            time.sleep(0.01)
        with self.main.JOBS_LOCK:
            self.main.JOBS[job_id]["report"] = _student_slot_report()
        return self.client.get(f"/result/{job_id}").text

    def test_the_report_page_marks_the_red_card_and_trusts_a_pass(self):
        html = self._report_page({str(n): "pass" for n in range(1, 8)})
        self.assertIn('data-zone="RED" data-idx="0" data-layout-item="7"', html)
        self.assertIn('"answered_optional": [7]', html)
        self.assertIn('"auto_items": {"7": "fail"}', html)
        self.assertIn('data-th="ตอบว่าผ่านในข้อ (7) ขั้นที่ 1" data-en="Answered pass for item (7) in step 1"', html)
        self.assertIn('data-en="↪ Covered by item (7) of the signature page layout — not counted twice"', html)
        # กดให้ครั้งเดียว: เจ้าหน้าที่ยกเลิกแล้ว (off) โหลดใหม่ไม่กดซ้ำ · งานก่อน 2.10 ไม่มี answered_optional
        self.assertIn("if (seen === 'off') return;", html)
        self.assertIn("answered.indexOf(item) === -1 || failed.indexOf(item) !== -1 || auto[item] !== 'fail'", html)
        self.assertIn("var trusted = applyLayoutFalseAlarm();", html)

    def test_an_old_six_item_answer_leaves_the_report_as_before(self):
        html = self._report_page({str(n): "pass" for n in range(1, 7)})
        self.assertIn('data-layout-item="7"', html)
        self.assertNotIn('"answered_optional"', html)


if __name__ == "__main__":
    unittest.main()
