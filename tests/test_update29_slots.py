"""อัปเดต 2.9 ข้อ 5 / 6ก / 7ก — นักศึกษาอยู่ช่องขวาบนสุดของหน้าลงนาม (เจ้าของ 29 ธ.ค. 2569
"มันจะมีบางเคสที่ใส่ชื่อนักศึกษาในลงชื่อแรกฝั่งขวา ไม่มีชื่อนักศึกษาฝั่งซ้ายและทำให้ระบบอ่านจำนวนอาจารย์ ผิดด้วย")

5. นับอาจารย์: แถวของนักศึกษาไม่กินโควตา 5 แถวของกรรมการ · ช่องนักศึกษารู้จากป้าย (สะกดผิดเล็กน้อย / Student / นักศึกษา)
   หรือชื่อตรงกับชื่อนักศึกษาทั้งชื่อ · กรรมการคนแรกเป็นลำดับ 1 · โครง template ปกติได้ผลเหมือนเดิม
6ก. ตัวหนาของป้ายบทบาท: ดูเฉพาะป้าย template เหนือเส้นประแรก ป้ายใต้ชื่ออาจารย์ไม่ทำให้ขึ้น และไม่บังป้าย template ที่ไม่หนาจริง
7ก. แดง "ช่องลงนามของนักศึกษาอยู่ฝั่งขวา" ข้อเดียวต่อเล่ม — ขวาบนสุดเป็นนักศึกษา และฝั่งซ้ายที่มองเห็นไม่มีนักศึกษา

ชื่อทุกชื่อในเทสต์เป็นชื่อสมมุติ
"""
import unittest
from unittest import mock

import checker as checker_module
from checker import signature_committee_slots, signature_student_placement
from test_update26_signature import assert_translated

DOTS = "………………"
WHITE = (1, 1, 1)


class _Page:
    height, width = 842, 595
    chars = []

    def __init__(self, words):
        self.words = words

    def extract_words(self, **_kwargs):
        return self.words


def line(top, left="", right="", color=None):
    words = [{"text": tok, "top": top, "x0": 60 + k * 40, "non_stroking_color": color}
             for k, tok in enumerate(left.split())]
    return words + [{"text": tok, "top": top, "x0": 320 + k * 40} for k, tok in enumerate(right.split())]


def page(cells, institution=("Prof. Dean Madeup,", "Prof. Head Madeup,"), roles=("Dean", "Program Director"),
         left_color=None):
    """cells = [(ชื่อซ้าย, ชื่อขวา, ใต้ชื่อซ้าย, ใต้ชื่อขวา)] หนึ่งแถวต่อช่อง แล้วแถวสถาบัน"""
    words, top = [], 100
    for left_name, right_name, left_below, right_below in cells:
        words += line(top, DOTS, DOTS)
        words += line(top + 30, left_name, right_name, left_color)
        words += line(top + 43, left_below, right_below, left_color)
        top += 80
    if institution:
        words += line(top, DOTS, DOTS)
        words += line(top + 30, *institution)
        words += line(top + 43, *roles)
    return _Page(words)


TEACHERS = [(f"Assoc. Prof. Teacher{n} Madeup,", f"Ph.D. (Field {n})") for n in range(1, 10)]


def template_page(count):
    """โครง template ปกติ: นักศึกษาซ้ายบน · กรรมการขวา 1–5 แล้วซ้ายล่าง→บน 6–9 · ช่องว่าง = placeholder"""
    blank = ("Academic rank First Name Last name,", "Degree (Subject)")
    right = [TEACHERS[k] if k < count else blank for k in range(5)]
    left = {1: 8, 2: 7, 3: 6, 4: 5}           # แถว → ดัชนีกรรมการ (9,8,7,6)
    cells = [("Miss Student Madeup", right[0][0], "Candidate", right[0][1])]
    for row in range(1, 5):
        k = left[row]
        lname, lqual = TEACHERS[k] if k < count else blank
        cells.append((lname, right[row][0], lqual, right[row][1]))
    return page(cells)


def right_student_page(count, label="Candidate", student="Miss Student Madeup", left_text=("", "")):
    """นักศึกษาช่องขวาบนสุด · อาจารย์ count คนเรียงลงฝั่งขวา · ฝั่งซ้ายว่าง"""
    cells = [(left_text[0], student, left_text[1], label)]
    cells += [("", name, "", qual) for name, qual in TEACHERS[:count]]
    return page(cells)


def names_of(members):
    return checker_module.committee_name_list(members)


class Update29TemplateLayoutIsUnchanged(unittest.TestCase):
    def test_one_to_nine_members_map_as_before(self):
        for count in range(1, 10):
            with self.subTest(count=count):
                members, quals, bottom, _raw = signature_committee_slots(template_page(count))
                order = [1, 2, 3, 4, 5, 6, 7, 8, 9][:count]
                want = [TEACHERS[k - 1][0].rstrip(",").replace("Assoc. Prof. ", "") for k in order]
                self.assertEqual(want, [members[k] for k in order])
                self.assertEqual(want, names_of(members))
                self.assertEqual([TEACHERS[k - 1][1] for k in order], [quals[k] for k in order])
                self.assertIn("Program Director", bottom)
                self.assertEqual("", signature_student_placement(template_page(count)))

    def test_the_student_names_do_not_change_the_template_layout(self):
        plain = signature_committee_slots(template_page(9))
        named = signature_committee_slots(template_page(9), ("Miss Student Madeup",))
        self.assertEqual(plain, named)


class Update29StudentInTheTopRightSlot(unittest.TestCase):
    def want(self, count):
        return [name.rstrip(",").replace("Assoc. Prof. ", "") for name, _q in TEACHERS[:count]]

    def test_one_to_five_teachers_are_counted_in_order(self):
        for count in range(1, 6):
            for label in ("Candidate", "ผู้วิจัย", "Student", "นักศึกษา", "Canditate", "Candiate", "candidate"):
                with self.subTest(count=count, label=label):
                    sig = right_student_page(count, label)
                    members, quals, bottom, _raw = signature_committee_slots(sig)
                    self.assertEqual(self.want(count), names_of(members))
                    self.assertEqual(self.want(count)[0], members[1])          # คนแรกเป็นลำดับ 1
                    self.assertEqual([q for _n, q in TEACHERS[:count]], [quals[k] for k in range(1, count + 1)])
                    self.assertIn("Program Director", bottom)
                    self.assertNotIn("Teacher", bottom)                        # แถวสถาบันไม่ดึงอาจารย์ลงมา
                    self.assertEqual("right", signature_student_placement(sig))

    def test_five_teachers_were_cut_to_four_before(self):
        """เดิมแถวนักศึกษากินโควตา [:5] คนที่ 5 หลุด — ตอนนี้ครบ 5 และคนที่ 5 ไม่ไปอยู่ช่องสถาบัน"""
        members, _quals, bottom, _raw = signature_committee_slots(right_student_page(5))
        self.assertEqual(5, len(names_of(members)))
        self.assertNotIn("Teacher5", bottom)

    def test_an_unlabelled_student_is_known_by_name(self):
        for printed in ("Miss Student Madeup", "STUDENT MADEUP", "Ms. student madeup,"):
            with self.subTest(printed=printed):
                sig = right_student_page(3, label="", student=printed)
                members = signature_committee_slots(sig, ("Student Madeup",))[0]
                self.assertEqual(self.want(3), names_of(members))
                self.assertEqual("right", signature_student_placement(sig, ("นางสาว Student Madeup", "Student Madeup")))

    def test_without_the_student_name_an_unlabelled_slot_is_a_teacher(self):
        """ควบคุมเชิงลบ — ไม่มีป้ายและไม่รู้ชื่อนักศึกษา = ช่องกรรมการตามปกติ"""
        sig = right_student_page(3, label="Ph.D. (Field 0)", student="Assoc. Prof. Teacher0 Madeup,")
        members = signature_committee_slots(sig, ("Student Madeup",))[0]
        self.assertEqual(["Teacher0 Madeup"] + self.want(3), names_of(members))
        self.assertEqual("", signature_student_placement(sig, ("Student Madeup",)))

    def test_a_similar_name_is_not_a_guess(self):
        sig = right_student_page(2, label="Ph.D. (Field 0)", student="Assoc. Prof. Studen Madeup,")
        self.assertIn("Studen Madeup", names_of(signature_committee_slots(sig, ("Student Madeup",))[0]))

    def test_a_teacher_with_the_student_surname_is_still_counted(self):
        cells = [("", "Miss Student Madeup", "", "Candidate"),
                 ("", "Assoc. Prof. Other Madeup,", "", "Ph.D. (Field 1)")]
        members = signature_committee_slots(page(cells), ("Student Madeup",))[0]
        self.assertEqual(["Other Madeup"], names_of(members))

    def test_thai_page(self):
        cells = [("", "นางสาวนักศึกษา สมมุติ", "", "ผู้วิจัย"),
                 ("", "รองศาสตราจารย์อาจารย์หนึ่ง สมมุติ,", "", "ปร.ด. (สาขาสมมุติ)"),
                 ("", "ผู้ช่วยศาสตราจารย์อาจารย์สอง สมมุติ,", "", "ปร.ด. (สาขาสมมุติ)")]
        sig = page(cells, ("ศาสตราจารย์คณบดี สมมุติ,", "รองศาสตราจารย์ประธาน สมมุติ,"), ("คณบดีบัณฑิตวิทยาลัย", "ประธานหลักสูตร"))
        members, quals, _bottom, _raw = signature_committee_slots(sig)
        self.assertEqual(2, len(names_of(members)))
        self.assertTrue(quals[1] and quals[2])
        self.assertEqual("right", signature_student_placement(sig))

    def test_student_on_both_sides_or_nowhere_is_not_the_wrong_slot(self):
        both = right_student_page(2, left_text=("Miss Student Madeup", "Candidate"))
        self.assertEqual("", signature_student_placement(both))
        self.assertEqual("", signature_student_placement(template_page(3)))
        nobody = page([("", name, "", qual) for name, qual in TEACHERS[:3]])
        self.assertEqual("", signature_student_placement(nobody))

    def test_white_filled_left_student_does_not_count(self):
        sig = right_student_page(2, left_text=("Miss Student Madeup", "Candidate"))
        for word in sig.words:
            if word["x0"] < 300 and word["text"] in ("Miss", "Student", "Madeup", "Candidate"):
                word["non_stroking_color"] = WHITE
        self.assertEqual("right", signature_student_placement(sig))

    def test_the_institution_row_of_a_full_right_column_stays_out(self):
        members, _quals, bottom, _raw = signature_committee_slots(right_student_page(5))
        self.assertNotIn("Dean Madeup", " ".join(names_of(members)))
        self.assertIn("Dean", bottom)


class Update29TemplateRoleLabelBold(unittest.TestCase):
    """6ก: ป้ายตาม template (เหนือเส้นประแรก ใต้หัวข้อคณะกรรมการ) ต้องหนา · ป้ายใต้คุณวุฒิไม่ใช่ข้อตัวหนา"""

    @staticmethod
    def lines(template_bold, under_bold):
        rows = [("Thesis", 1.0), ("entitled", 1.0), ("A MADE-UP STUDY", 1.0),
                ("was submitted to the Faculty of Graduate Studies", 0.0), ("on 1 January 2026", 0.0),
                ("Thesis Advisory Committee", 1.0), ("Major Advisor", template_bold),
                (f"{DOTS} {DOTS}", 0.0), ("Miss Student Madeup Assoc. Prof. Teacher1 Madeup,", 0.0),
                ("Candidate Ph.D. (Field 1)", 0.0), ("Major advisor", under_bold),
                (f"{DOTS} {DOTS}", 0.0), ("Assoc. Prof. Teacher2 Madeup,", 0.0), ("Chair", under_bold)]
        return [{"text": text, "bold_ratio": ratio, "top": 100 + 12 * k} for k, (text, ratio) in enumerate(rows)]

    def heads(self, template_bold, under_bold):
        return [part for part in checker_module.front_bold_signature(self.lines(template_bold, under_bold))
                if part[0] in ('"Major Advisor"', '"Major advisor"', '"Chair"')]

    def test_plain_labels_under_the_names_are_not_reported(self):
        self.assertEqual([], self.heads(1.0, 0.0))

    def test_a_plain_template_label_is_still_reported(self):
        self.assertEqual([('"Major Advisor"', True)], self.heads(0.0, 0.0))

    def test_a_bold_label_under_a_name_does_not_hide_a_plain_template_label(self):
        self.assertEqual([('"Major Advisor"', True)], self.heads(0.0, 1.0))

    def test_without_any_dotted_line_the_whole_page_is_read_as_before(self):
        lines = [l for l in self.lines(1.0, 0.0) if DOTS not in l["text"]]
        self.assertIn(('"Major advisor"', True), checker_module.front_bold_signature(lines))


class Update29StudentSlotItem(unittest.TestCase):
    """7ก: แดง FRONT.COMMITTEE ข้อเดียวต่อเล่ม"""

    def report(self, sig_pages_words, texts=None, names=()):
        rep = checker_module.Report()
        fake = mock.MagicMock()
        fake.__enter__.return_value.pages = sig_pages_words
        texts = texts or ["Thesis\nMade-up page"] * len(sig_pages_words)
        with mock.patch.object(checker_module.pdfplumber, "open", return_value=fake):
            checker_module._report_student_slot(rep, "book.pdf", [0, 1], texts,
                                                lambda i: f"หน้า {('i', 'ii')[i]}", names)
        return rep.zones["RED"]

    def test_both_pages_make_one_item(self):
        [item] = self.report([right_student_page(3), right_student_page(3)])
        self.assertEqual("หน้าลงนาม 1 และ 2 (หน้า i, ii)", item["location"])
        self.assertEqual("ช่องลงนามของนักศึกษาอยู่ฝั่งขวา ต้องอยู่ฝั่งซ้าย", item["found"])
        self.assertEqual("ต้องย้ายช่องนักศึกษาไปช่องซ้ายบนสุด และเลื่อนรายชื่ออาจารย์ฝั่งขวาขึ้น "
                         "ให้คนแรกอยู่แถวเดียวกับนักศึกษา", item["expected"])
        self.assertEqual("FRONT.COMMITTEE", item["rule_id"])
        assert_translated(self, item["location"], item["found"], item["expected"])

    def test_one_page(self):
        [item] = self.report([template_page(3), right_student_page(3)])
        self.assertEqual("หน้าลงนาม 2 (หน้า ii)", item["location"])

    def test_correct_pages_and_unreadable_pages_have_no_item(self):
        self.assertEqual([], self.report([template_page(3), template_page(3)]))
        broken = ["Thesis\nสมม ุติ", "Thesis\nสมม ุติ"]          # ข้อความอ่านเพี้ยน (_has_read_defect)
        self.assertEqual([], self.report([right_student_page(3), right_student_page(3)], broken))

    def test_the_summary_prints_the_owner_sentence(self):
        rep = checker_module.Report()
        rep.add("RED", "front_matter", "หน้าลงนาม 1 และ 2 (หน้า i, ii)", checker_module.STUDENT_SLOT_FOUND,
                checker_module.STUDENT_SLOT_FIX, "", "FRONT.COMMITTEE")
        text = checker_module.plain_summary(checker_module.check_result(rep, {"front_label_style": "roman"}))
        self.assertIn("หน้าลงนาม 1 และ 2 (หน้า i, ii)\n   ช่องลงนามของนักศึกษาอยู่ฝั่งขวา ต้องอยู่ฝั่งซ้าย\n"
                      "   ต้องย้ายช่องนักศึกษาไปช่องซ้ายบนสุด", text)

    def test_step_one_shows_it_under_the_box_of_the_first_page(self):
        """ขั้นที่ 1 ใช้กลไกเดิม (signature_box_of ตามตำแหน่ง): สองหน้า = กล่อง บฑ.1 · หน้า 2 หน้าเดียว = บฑ.2"""
        for sig, box in (([right_student_page(3), right_student_page(3)], "advisory"),
                         ([template_page(3), right_student_page(3)], "exam")):
            with self.subTest(box=box):
                rep = checker_module.Report()
                fake = mock.MagicMock()
                fake.__enter__.return_value.pages = sig
                with mock.patch.object(checker_module.pdfplumber, "open", return_value=fake):
                    checker_module._signature_box_checks(rep, {}, [0, 1], ["Thesis\nMade-up page"] * 2, "book.pdf",
                                                         lambda i: f"หน้า {('i', 'ii')[i]}")
                self.assertEqual({box: [{"zone": "red", "found": checker_module.STUDENT_SLOT_FOUND}]},
                                 checker_module.signature_box_items(rep, [0, 1]))

    def test_the_report_call_lives_in_its_own_function(self):
        import inspect
        self.assertNotIn("STUDENT_SLOT_FOUND", inspect.getsource(checker_module.run_check))
        self.assertIn("_report_student_slot(", inspect.getsource(checker_module.run_check))


if __name__ == "__main__":
    unittest.main()
