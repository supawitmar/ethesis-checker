"""อัปเดต 2.6 — กฎหน้าลงนามสามข้อ (เจ้าของอนุมัติ 27 ธ.ค. 2569 "แดง รวมใน 2.6" · "ต้องไม่มี s เป็น Committee" · "แจ้งเป็นสีเหลือง")

A. หน้าลงนาม 2 ของเล่มอังกฤษที่เป็นหน้ากรรมการสอบจริง (ป้าย "Chair") แต่หัวข้อพิมพ์ "<ประเภท> Advisory Committee(s)" = แดง
   FRONT.COMMITTEE ถ้อยคำเดียวกับกฎเล่มไทย (1.21.3) ชื่อที่ให้แก้เป็นเอกพจน์ "Examination Committee"
B. หน้าลงนามที่ไม่มีบรรทัดประเภทเล่ม / "entitled" ("เรื่อง") เหนือชื่อเรื่อง = แดง FRONT.SIGNATURE_TYPE_LINES ทั้งสองหน้า ไทยและอังกฤษ
C. หัวข้อคณะกรรมการบนหน้าลงนามพิมพ์ "Committees" = เหลือง FRONT.COMMITTEE_HEADING_PLURAL ข้อเดียวต่อเล่ม

เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด (ชื่อ ชื่อเรื่อง หน่วยงาน) — แผ่น PDF เปล่า แทนข้อความแต่ละแผ่นด้วย _page_text
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import ethesis_rules
import tools.check_i18n as i18n
from test_update26 import _blank_pdf

_TR_BLOCK, TR_PAIRS = i18n.load_tr()

A_RULE, B_RULE, C_RULE = "FRONT.COMMITTEE", "FRONT.SIGNATURE_TYPE_LINES", "FRONT.COMMITTEE_HEADING_PLURAL"
TYPES_EN = {"THESIS": ("Thesis", "A THESIS SUBMITTED"), "THEMATIC PAPER": ("Thematic paper", "A THEMATIC PAPER SUBMITTED"),
            "INDEPENDENT STUDY": ("Independent study", "AN INDEPENDENT STUDY SUBMITTED")}
BODY_EN = "This made-up paragraph is ordinary body text about quiet gardens and the people who keep them tidy."
BODY_TH = "ย่อหน้าสมมุตินี้เป็นเนื้อความธรรมดาเกี่ยวกับสวนที่เงียบสงบและผู้คนที่ช่วยกันดูแลสวนให้สะอาดเรียบร้อยอยู่เสมอ"


def en_sig(label, kind, type_name="Thesis", heading=None, top=None, tail=(), people=None):
    """หน้าลงนามอังกฤษตามโครง template — kind = "advisory" (หน้า 1) / "exam" (หน้า 2) · top = บรรทัดเหนือชื่อเรื่อง"""
    heading = heading if heading is not None else (
        f"{type_name} {'Advisory' if kind == 'advisory' else 'Examination'} Committee")
    top = [type_name, "entitled"] if top is None else list(top)
    role = "Major Advisor" if kind == "advisory" else "Chair"
    head = "Program Director" if kind == "advisory" else "Dean"
    return "\n".join([
        label, *top, "A MADE-UP STUDY OF QUIET GARDENS",
        "was submitted to the Faculty of Graduate Studies, Mahidol University",
        "for the degree of Master of Science (Made-up Science)", "on 1 January 2026", heading, role,
        "…………………………………… ……………………………………",
        people or "Mr. Made-up Author, Asst. Prof. Made-up Advisor,", "Candidate Ph.D. (Made-up Science)",
        "…………………………………… ……………………………………", "Prof. Made-up Dean, Assoc. Prof. Made-up Head,",
        "Ph.D. (Made-up Studies) Ph.D. (Made-up Science)", f"Dean {head}",
        "Faculty of Graduate Studies, Faculty of Made-up Science", "Mahidol University Mahidol University", *tail])


def en_book(sig1=None, sig2=None, doc_type="THESIS", abstract_heading=None):
    """เล่มอังกฤษสมมุติทั้งเล่ม (หน้าปก หน้าลงนาม 2 หน้า กิตติกรรมประกาศ บทคัดย่อ สารบัญ สองบท อ้างอิง ประวัติ)"""
    name, cover_line = TYPES_EN[doc_type]
    committee = abstract_heading or f"{doc_type} ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D."
    return [
        f"A MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR\n{cover_line} IN PARTIAL FULFILLMENT\n"
        "OF THE REQUIREMENTS FOR\nTHE DEGREE OF MASTER OF SCIENCE (MADE-UP SCIENCE)\n"
        "FACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\n2026\nCOPYRIGHT OF MAHIDOL UNIVERSITY",
        sig1 if sig1 is not None else en_sig("i", "advisory", name),
        sig2 if sig2 is not None else en_sig("ii", "exam", name),
        "iii\nACKNOWLEDGEMENTS\nThe author thanks the made-up garden club for its patient help.\nMade-up Author",
        "iv\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\nM.Sc. (MADE-UP SCIENCE)\n"
        f"{committee}\nABSTRACT\nThis made-up study looks at quiet gardens.\nKEY WORDS: GARDENS / QUIET\n20 pages",
        "v\nTABLE OF CONTENTS\nACKNOWLEDGEMENTS iii\nABSTRACT (ENGLISH) iv\nCHAPTER 1 INTRODUCTION 1\n"
        "CHAPTER 2 METHODS 3\nREFERENCES 5\nBIOGRAPHY 6",
        f"1\nCHAPTER 1\nINTRODUCTION\n{BODY_EN}\n{BODY_EN}", f"2\n{BODY_EN}\n{BODY_EN}",
        f"3\nCHAPTER 2\nMETHODS\n{BODY_EN}\n{BODY_EN}", f"4\n{BODY_EN}\n{BODY_EN}",
        "5\nREFERENCES\nMade-up, A. (2020). A made-up garden source. Made-up Press.",
        "6\nBIOGRAPHY\nNAME Made-up Author\nDATE OF BIRTH 1 January 2000\nPLACE OF BIRTH Made-up City\n"
        "INSTITUTIONS ATTENDED Made-up University, 2018-2022",
    ]


def th_sig(label, kind, type_name="วิทยานิพนธ์", top=None, tail=()):
    """หน้าลงนามไทยตามโครง template"""
    top = [type_name, "เรื่อง"] if top is None else list(top)
    heading = f"คณะกรรมการ{'ที่ปรึกษา' if kind == 'advisory' else 'สอบ'}{type_name}"
    role = "อาจารย์ที่ปรึกษาหลัก" if kind == "advisory" else "ประธานคณะกรรมการ"
    head = "ประธานหลักสูตร" if kind == "advisory" else "คณบดี"
    return "\n".join([
        label, *top, "การศึกษาสมมุติเรื่องสวนเงียบ",
        "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)", "วันที่ 1 มกราคม 2569", heading, role,
        "…………………………………… ……………………………………", "นายสมมุติ ตัวอย่าง อาจารย์สมมุติ ที่ปรึกษา",
        "ผู้วิจัย ปร.ด. (วิทยาศาสตร์สมมุติ)", "…………………………………… ……………………………………",
        "ศาสตราจารย์สมมุติ คณบดี รองศาสตราจารย์สมมุติ หัวหน้า", "ปร.ด. (การศึกษาสมมุติ) ปร.ด. (วิทยาศาสตร์สมมุติ)",
        f"คณบดี {head}", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณะวิทยาศาสตร์สมมุติ มหาวิทยาลัยมหิดล", *tail])


def th_book(sig1=None, sig2=None):
    """เล่มไทยสมมุติทั้งเล่ม (วิทยานิพนธ์)"""
    return [
        "การศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง\nวิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)\nบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล\nพ.ศ. 2569\n"
        "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล",
        sig1 if sig1 is not None else th_sig("ก", "advisory"),
        sig2 if sig2 is not None else th_sig("ข", "exam"),
        "ค\nกิตติกรรมประกาศ\nผู้วิจัยขอขอบคุณชมรมสวนสมมุติที่ช่วยเหลืออย่างดีตลอดการศึกษา\nนายสมมุติ ตัวอย่าง",
        "ง\nการศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง 6000000 XXXX/M\nวท.ม. (วิทยาศาสตร์สมมุติ)\n"
        "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: อาจารย์สมมุติ ที่ปรึกษา, ปร.ด.\nบทคัดย่อ\n"
        "งานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบ\nคำสำคัญ: สวน / ความเงียบ\n20 หน้า",
        "จ\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\nM.Sc. (MADE-UP SCIENCE)\n"
        "THESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.\nABSTRACT\nThis made-up study looks at quiet gardens.\n"
        "KEY WORDS: GARDENS / QUIET\n20 pages",
        "ฉ\nสารบัญ\nกิตติกรรมประกาศ ค\nบทคัดย่อภาษาไทย ง\nบทคัดย่อภาษาอังกฤษ จ\nบทที่ 1 บทนำ 1\n"
        "บทที่ 2 วิธีดำเนินการวิจัย 3\nรายการอ้างอิง 5\nประวัติผู้วิจัย 6",
        f"1\nบทที่ 1\nบทนำ\n{BODY_TH}\n{BODY_TH}", f"2\n{BODY_TH}\n{BODY_TH}",
        f"3\nบทที่ 2\nวิธีดำเนินการวิจัย\n{BODY_TH}\n{BODY_TH}", f"4\n{BODY_TH}\n{BODY_TH}",
        "5\nรายการอ้างอิง\nสมมุติ ตัวอย่าง. (2563). แหล่งข้อมูลสมมุติเรื่องสวน. สำนักพิมพ์สมมุติ.",
        "6\nประวัติผู้วิจัย\nชื่อ-สกุล นายสมมุติ ตัวอย่าง\nวัน เดือน ปีเกิด 1 มกราคม 2543\nสถานที่เกิด เมืองสมมุติ\n"
        "ประวัติการศึกษา มหาวิทยาลัยสมมุติ พ.ศ. 2561-2565",
    ]


def run_book(texts, program_language="international", doc_type="THESIS", extra_patches=()):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
            patches = [mock.patch.object(checker_module, name, value) for name, value in extra_patches]
            for p in patches:
                p.start()
            try:
                return checker_module.run_check(str(path), {"program_language": program_language, "doc_type": doc_type},
                                                "free", skip_identity_check=True)
            finally:
                for p in patches:
                    p.stop()


def items(result, rule=None):
    out = [dict(item, zone=zone) for zone, lst in result["issues_by_zone"].items() for item in lst]
    return [item for item in out if rule is None or item["rule_id"] == rule]


def a_items(result):
    """ข้อของกฎ A (FRONT.COMMITTEE ที่ยกหัวข้ออังกฤษ "… Advisory Committee…")"""
    return [i for i in items(result, A_RULE) if str(i["found"]).startswith("หัวข้อรายชื่อกรรมการเขียนว่า")]


def comparable(result, drop=()):
    rows = sorted((i["zone"], i["rule_id"], i["location"], str(i["found"]), str(i["expected"]), str(i["fix"]))
                  for i in items(result) if not any(d(i) for d in drop))
    return rows, repr(result["verification"]), repr(result["human_checklist"])


def is_rule(rule):
    return lambda item: item["rule_id"] == rule


def is_a(item):
    return item["rule_id"] == A_RULE and str(item["found"]).startswith("หัวข้อรายชื่อกรรมการเขียนว่า")


def assert_translated(case, *texts):
    for text in texts:
        case.assertEqual([], i18n.translation_problems(text, i18n.tr_en(text, TR_PAIRS)), text)


class Update26ExamPageAdvisoryHeadingEnglish(unittest.TestCase):
    """A: หน้ากรรมการสอบของเล่มอังกฤษที่หัวข้อเป็น Advisory = แดงข้อเดียว ถ้อยคำแบบกฎไทย ชื่อที่ให้แก้เป็นเอกพจน์"""

    def test_a_clean_book_has_none_of_the_new_items(self):
        result = run_book(en_book())
        for rule in (B_RULE, C_RULE):
            self.assertEqual([], items(result, rule))
        self.assertEqual([], a_items(result))

    def test_the_advisory_heading_on_the_exam_page_is_red_with_the_singular_suggestion(self):
        for doc_type, (name, _cover) in TYPES_EN.items():
            for printed in (f"{name} Advisory Committees", f"{name} Advisory Committee"):
                with self.subTest(doc_type=doc_type, printed=printed):
                    result = run_book(en_book(sig2=en_sig("ii", "exam", name, heading=printed), doc_type=doc_type),
                                      doc_type=doc_type)
                    [item] = a_items(result)
                    self.assertEqual("RED", item["zone"])
                    self.assertEqual("หน้าลงนาม 2 (หน้า ii)", item["location"])
                    self.assertEqual(f'หัวข้อรายชื่อกรรมการเขียนว่า "{printed}"', str(item["found"]))
                    self.assertEqual(f'หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "{name} Examination Committee"',
                                     str(item["expected"]))
                    self.assertEqual(f'แก้หัวข้อบนหน้านี้เป็น "{name} Examination Committee"', str(item["fix"]))
                    assert_translated(self, item["location"], str(item["found"]), str(item["expected"]),
                                      str(item["fix"]))

    def test_the_only_difference_from_the_correct_book_is_the_one_item(self):
        exact = run_book(en_book())
        wrong = run_book(en_book(sig2=en_sig("ii", "exam", heading="Thesis Advisory Committee")))
        self.assertEqual(comparable(exact), comparable(wrong, drop=(is_a,)))
        self.assertEqual(1, len(a_items(wrong)))

    def test_a_wholly_swapped_page_keeps_the_old_behaviour(self):
        """หน้าที่ปรึกษาจริงอยู่ตำแหน่งหน้า 2 (Major Advisor ไม่มี Chair) — ไม่ใช่กรณีนี้ ผลเท่าเล่มเดิม 2.5.2"""
        swapped = en_sig("ii", "advisory")
        result = run_book(en_book(sig2=swapped))
        self.assertEqual([], a_items(result))
        self.assertEqual("", checker_module.exam_page_advisory_heading_en(swapped))

    def test_chair_inside_a_name_or_sentence_is_not_the_role_label(self):
        page = en_sig("ii", "advisory", people="Mr. Chairat Made-up, the chair of the garden club,")
        self.assertEqual("", checker_module.exam_page_advisory_heading_en(page))
        self.assertEqual([], a_items(run_book(en_book(sig2=page))))

    def test_a_page_with_both_role_labels_is_not_decided(self):
        page = en_sig("ii", "exam", heading="Thesis Advisory Committee").replace("\nChair\n", "\nChair\nMajor Advisor\n")
        self.assertEqual("", checker_module.exam_page_advisory_heading_en(page))

    def test_signature_page_one_never_gets_the_item(self):
        page = en_sig("i", "exam", heading="Thesis Advisory Committee")
        self.assertEqual([], a_items(run_book(en_book(sig1=page))))

    def test_the_thai_rule_is_unchanged(self):
        sig2 = th_sig("ข", "exam").replace("คณะกรรมการสอบวิทยานิพนธ์", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์")
        result = run_book(th_book(sig2=sig2), "thai")
        [item] = a_items(result)
        self.assertEqual('หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "คณะกรรมการสอบวิทยานิพนธ์"',
                         str(item["expected"]))

    def test_step_one_shows_the_item_under_the_examination_box(self):
        texts = en_book(sig2=en_sig("ii", "exam", heading="Thesis Advisory Committees"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_blank_pdf(len(texts)))
            with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
                preview = checker_module.signature_preview(str(path))
                found = checker_module.signature_box_findings(str(path), {"doc_type": "THESIS"}, preview)
        self.assertIn({"zone": "red", "found": 'หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Advisory Committees"'},
                      found.get("exam", []))
        self.assertFalse([f for f in found.get("advisory", []) if "Committee" in f["found"]])


class Update26SignatureTypeLines(unittest.TestCase):
    """B: บรรทัดประเภทเล่ม + "entitled"/"เรื่อง" เหนือชื่อเรื่อง ต้องมีบนหน้าลงนามทั้งสองหน้า"""

    def test_lines_that_slid_to_the_end_of_page_one(self):
        name = "Thematic paper"
        book = en_book(sig1=en_sig("i", "advisory", name, tail=(name, "entitled")),
                       sig2=en_sig("ii", "exam", name, top=()), doc_type="THEMATIC PAPER")
        result = run_book(book, doc_type="THEMATIC PAPER")
        [item] = items(result, B_RULE)
        self.assertEqual(("RED", "หน้าลงนาม 2 (หน้า ii)"), (item["zone"], item["location"]))
        self.assertEqual('ไม่มีข้อความ "Thematic paper" และ "entitled" เหนือชื่อเรื่อง (พบอยู่ท้ายหน้า i)',
                         str(item["found"]))
        self.assertEqual("ต้องอยู่บรรทัดบนสุดของหน้านี้ ตาม template", str(item["expected"]))
        self.assertEqual('ย้าย "Thematic paper" และ "entitled" จากท้ายหน้า i ขึ้นมาไว้เหนือชื่อเรื่องของหน้านี้',
                         str(item["fix"]))
        assert_translated(self, str(item["found"]), str(item["expected"]), str(item["fix"]))

    def test_the_stray_lines_add_nothing_else(self):
        """บรรทัดที่ตกไปท้ายหน้า i ไม่เป็นอีกข้อ และไม่เปลี่ยนสิ่งที่อ่านได้จากหน้า i — ต่างจากเล่มที่ถูกแค่ข้อ B ข้อเดียว"""
        exact = run_book(en_book())
        moved = run_book(en_book(sig1=en_sig("i", "advisory", tail=("Thesis", "entitled")),
                                 sig2=en_sig("ii", "exam", top=())))
        self.assertEqual(comparable(exact), comparable(moved, drop=(is_rule(B_RULE),)))
        self.assertEqual(1, len(items(moved, B_RULE)))

    def test_missing_lines_not_found_elsewhere_have_no_bracket(self):
        result = run_book(en_book(sig2=en_sig("ii", "exam", top=())))
        [item] = items(result, B_RULE)
        self.assertEqual('ไม่มีข้อความ "Thesis" และ "entitled" เหนือชื่อเรื่อง', str(item["found"]))
        self.assertEqual('พิมพ์ "Thesis" และ "entitled" ไว้เหนือชื่อเรื่องของหน้านี้ ตาม template', str(item["fix"]))
        assert_translated(self, str(item["found"]), str(item["fix"]))

    def test_only_the_missing_line_is_named(self):
        for top, word in ((("Thesis",), "entitled"), (("entitled",), "Thesis")):
            with self.subTest(top=top):
                [item] = items(run_book(en_book(sig2=en_sig("ii", "exam", top=top))), B_RULE)
                self.assertEqual(f'ไม่มีข้อความ "{word}" เหนือชื่อเรื่อง', str(item["found"]))
                assert_translated(self, str(item["found"]), str(item["fix"]))

    def test_signature_page_one_is_checked_too(self):
        [item] = items(run_book(en_book(sig1=en_sig("i", "advisory", top=()))), B_RULE)
        self.assertEqual("หน้าลงนาม 1 (หน้า i)", item["location"])
        self.assertNotIn("พบอยู่ท้าย", str(item["found"]))

    def test_thai_books(self):
        result = run_book(th_book(sig1=th_sig("ก", "advisory", tail=("วิทยานิพนธ์", "เรื่อง")),
                                  sig2=th_sig("ข", "exam", top=())), "thai")
        [item] = items(result, B_RULE)
        self.assertEqual("หน้าลงนาม 2 (หน้า ข)", item["location"])
        self.assertEqual('ไม่มีข้อความ "วิทยานิพนธ์" และ "เรื่อง" เหนือชื่อเรื่อง (พบอยู่ท้ายหน้า ก)', str(item["found"]))
        assert_translated(self, item["location"], str(item["found"]), str(item["expected"]), str(item["fix"]))
        self.assertEqual([], items(run_book(th_book(), "thai"), B_RULE))

    def test_never_fires(self):
        cases = {
            "merged by extraction": en_sig("ii", "exam", top=("Thesis entitled",)),
            "header line above": en_sig("ii", "exam", top=("Fac. of Grad. Studies, Mahidol Univ.", "Thesis", "entitled")),
            "label above": en_sig("ii", "exam", top=("ii", "Thesis", "entitled")),
            "misspelt lines": en_sig("ii", "exam", top=("Thesls", "entitied")),
            "wrong document type": en_sig("ii", "exam", top=("Thematic paper", "entitled")),
        }
        for name, page in cases.items():
            with self.subTest(name):
                # อัปเดต 2.7: บรรทัดสะกดผิดได้ข้อ "บรรทัดเหนือชื่อเรื่องเขียนว่า…" (กฎเดียวกัน กรณีใหม่ ดู test_update27) — ข้อ "ไม่มีข้อความ…" ยังไม่ขึ้น
                self.assertEqual([], [i for i in items(run_book(en_book(sig2=page)), B_RULE)
                                      if str(i["found"]).startswith("ไม่มีข้อความ")])
        self.assertEqual([], items(run_book(th_book(sig2=th_sig("ข", "exam", top=("วิทยานิพนธ์เรื่อง",)))), B_RULE))

    def test_the_wrong_type_stays_with_the_doc_type_rule(self):
        result = run_book(en_book(sig2=en_sig("ii", "exam", top=("Thematic paper", "entitled"))))
        self.assertEqual([], items(result, B_RULE))
        self.assertEqual(1, len(items(result, "FORM.DOC_TYPE")))

    def test_unreadable_pages_are_skipped(self):
        book = en_book(sig2=en_sig("ii", "exam", top=()))
        damaged = run_book(book, extra_patches=(("font_damage_score", lambda page, text=None: 3),))
        self.assertEqual([], items(damaged, B_RULE))
        scanned = run_book(book, extra_patches=(
            ("scanned_signature_pages", lambda texts, cover, sig, images, full=(): [i for i in sig if i == 2]),))
        self.assertEqual([], items(scanned, B_RULE))

    def test_page_level_reader(self):
        read = checker_module.signature_type_lines_missing
        self.assertEqual((["type", "entitled"], False), read(en_sig("ii", "exam", top=())))
        self.assertEqual((["entitled"], True), read(th_sig("ข", "exam", top=("วิทยานิพนธ์",))))
        self.assertIsNone(read("ii\nA MADE-UP STUDY OF QUIET GARDENS\nThesis Examination Committee"))
        self.assertIsNone(read(en_sig("ii", "exam")))

    def test_unknown_type_with_the_type_line_missing_is_not_reported(self):
        rep = checker_module.Report()
        page = en_sig("ii", "exam", top=("entitled",), heading="Advisory and Examination Committee")
        checker_module._report_signature_type_lines(rep, [1, 2], ["", "", page], lambda i: "หน้า ii", "")
        self.assertEqual([], rep.zones.get("RED") or [])


class Update26CommitteeHeadingPlural(unittest.TestCase):
    """C: "Committees" บนหน้าลงนาม = เหลืองข้อเดียวต่อเล่ม เล่มยังผ่านได้"""

    def plural(self, **kw):
        return en_book(sig1=en_sig("i", "advisory", heading="Thesis Advisory Committees"),
                       sig2=en_sig("ii", "exam", heading="Thesis Examination Committees"), **kw)

    def test_both_pages_make_one_yellow_item(self):
        result = run_book(self.plural())
        [item] = items(result, C_RULE)
        self.assertEqual(("YELLOW", "หน้าลงนาม 1 และ 2 (หน้า i, ii)"), (item["zone"], item["location"]))
        self.assertEqual('หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Advisory Committees" และ "Thesis Examination Committees"',
                         str(item["found"]))
        self.assertEqual('ต้องใช้ "Committee" ไม่มี s', str(item["expected"]))
        self.assertEqual('แก้ "Committees" เป็น "Committee"', str(item["fix"]))
        assert_translated(self, item["location"], str(item["found"]), str(item["expected"]), str(item["fix"]))

    def test_the_verdict_does_not_change(self):
        exact, plural = run_book(en_book()), run_book(self.plural())
        self.assertEqual(exact["verdict"], plural["verdict"])
        self.assertEqual(comparable(exact), comparable(plural, drop=(is_rule(C_RULE),)))

    def test_one_page_only(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Advisory Committees")))
        [item] = items(result, C_RULE)
        self.assertEqual("หน้าลงนาม 1 (หน้า i)", item["location"])
        self.assertEqual('หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Advisory Committees"', str(item["found"]))

    def test_rule_a_owns_page_two(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Advisory Committees"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Advisory Committees")))
        [item] = items(result, C_RULE)
        self.assertEqual("หน้าลงนาม 1 (หน้า i)", item["location"])
        self.assertEqual(1, len(a_items(result)))
        only_two = run_book(en_book(sig2=en_sig("ii", "exam", heading="Thesis Advisory Committees")))
        self.assertEqual([], items(only_two, C_RULE))

    def test_singular_and_the_abstract_heading_are_left_alone(self):
        self.assertEqual([], items(run_book(en_book()), C_RULE))
        abstract = run_book(en_book(abstract_heading="THESIS ADVISORY COMMITTEES: MADE-UP ADVISOR, Ph.D."))
        self.assertEqual([], items(abstract, C_RULE))

    def test_unreadable_pages_are_skipped(self):
        damaged = run_book(self.plural(), extra_patches=(("font_damage_score", lambda page, text=None: 3),))
        self.assertEqual([], items(damaged, C_RULE))

    def test_the_summary_waits_for_staff_then_reads_in_both_languages(self):
        result = run_book(self.plural())
        index = next(k for k, i in enumerate(result["issues_by_zone"]["YELLOW"]) if i["rule_id"] == C_RULE)
        self.assertNotIn("Committees", checker_module.plain_summary(result))
        failed = checker_module.plain_summary(result, failed=[f"YELLOW:{index}"])
        self.assertIn('"Thesis Advisory Committees"', failed)
        self.assertIn('ต้องใช้ "Committee" ไม่มี s', failed)
        for line in failed.split("\n"):
            assert_translated(self, line)


class Update26SignatureSummaryAndCatalog(unittest.TestCase):
    def test_red_items_read_in_the_student_summary_in_both_languages(self):
        name = "Thematic paper"
        book = en_book(sig1=en_sig("i", "advisory", name, tail=(name, "entitled")),
                       sig2=en_sig("ii", "exam", name, heading=f"{name} Advisory Committee", top=()),
                       doc_type="THEMATIC PAPER")
        text = checker_module.plain_summary(run_book(book, doc_type="THEMATIC PAPER"))
        self.assertIn('"Thematic paper Examination Committee"', text)
        self.assertIn('ไม่มีข้อความ "Thematic paper" และ "entitled" เหนือชื่อเรื่อง (พบอยู่ท้ายหน้า i)', text)
        for line in text.split("\n"):
            assert_translated(self, line)

    def test_catalog_entries(self):
        for rule, zone in ((B_RULE, "RED"), (C_RULE, "YELLOW")):
            with self.subTest(rule):
                entry = ethesis_rules.RULE_CATALOG[rule]
                self.assertEqual(zone, entry["failure_zone"])
                for field in ("title", "title_en", "checks", "checks_en", "basis"):
                    self.assertTrue(entry[field], field)
                self.assertTrue([r for r in entry["references"] if "27 ธ.ค. 2569" in r and "2.6" in r])
        self.assertTrue([r for r in ethesis_rules.RULE_CATALOG[A_RULE]["references"] if "2.6" in r])
        self.assertEqual("RED", checker_module.SIGNATURE_TYPE_LINES_ZONE)
        self.assertEqual("YELLOW", checker_module.COMMITTEE_HEADING_PLURAL_ZONE)

    def test_rules_page_rows(self):
        import rules_page
        rows = [m for m in rules_page.extract() if m["rule_id"] == C_RULE
                or m["case"].startswith(f"{B_RULE}#_report_signature_type_lines")       # 2.7 เพิ่มกรณีสะกดผิดในกฎเดียวกัน
                or m["case"].startswith(f"{A_RULE}#_report_exam_page_advisory_heading_en")]
        self.assertEqual({B_RULE, C_RULE, A_RULE}, {m["rule_id"] for m in rows})
        self.assertEqual(3, len(rows))
        for m in rows:
            self.assertEqual("หน้าลงนาม", m["section"], m["case"])

    def test_new_report_calls_live_in_their_own_functions(self):
        import inspect
        run_check = inspect.getsource(checker_module.run_check)
        for rule in (B_RULE, C_RULE):
            self.assertNotIn(f'"{rule}"', run_check)
        self.assertIn('"FRONT.COMMITTEE"', inspect.getsource(checker_module._report_exam_page_advisory_heading_en))


if __name__ == "__main__":
    unittest.main()
