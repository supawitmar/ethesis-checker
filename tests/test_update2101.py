"""อัปเดต 2.10.1 — ชื่อเรื่องที่มีคำเกินหน้า/หลัง หรือบรรทัดเกิน ทั้งที่มีชื่อเรื่องที่อนุมัติครบ = แดง FORM.APPROVED_MATCH
(เจ้าของ 30 ธ.ค. 2569: ระบบไม่แจ้งชื่อเรื่องผิดในหน้าบทคัดย่อ)

เดิม compare_reference_text ตอบ exact ทันทีที่พบชื่อเรื่องที่อนุมัติที่ไหนก็ได้ในหน้า จึงไม่เคยเทียบบล็อกชื่อเรื่องที่พิมพ์จริง
ตอนนี้หน้าที่ตอบ exact ถูกเทียบบล็อกต่อด้วย title_with_surplus (หน้าปก หน้าลงนาม 1 และ 2 บทคัดย่อทั้งสองภาษา)
ชื่อเรื่อง ชื่อคน และเล่มในเทสต์เป็นข้อความสมมุติทั้งหมด
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import tools.check_i18n as i18n
from checker import compare_reference_text, title_mismatch_detail, title_with_surplus
from test_update26 import _blank_pdf
from test_update26_signature import en_book, th_book

_TR_BLOCK, TR_PAIRS = i18n.load_tr()
RULE = "FORM.APPROVED_MATCH"
TITLE_EN = "A MADE-UP STUDY OF QUIET GARDENS"
TITLE_TH = "การศึกษาสมมุติเรื่องสวนเงียบ"
NAME_EN = "MADE-UP AUTHOR"
NAME_TH = "นายสมมุติ ตัวอย่าง"
BODY_TH = "งานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบในเมืองตัวอย่าง"
BODY_EN = "This made-up study looks at quiet gardens."


def check(page, title, name=""):
    """ผลเทียบชื่อเรื่องของหน้าเดียวแบบที่ run_check ทำ (exact แล้วดูบล็อกต่อ)"""
    compared = compare_reference_text(page, title, "title")
    if compared["status"] == "exact":
        compared = title_with_surplus(compared, page, title, name)
    return compared


def detail(page, title, name=""):
    return str(title_mismatch_detail("ชื่อเรื่อง", check(page, title, name), title))


def abstract_th(*title_lines, body=BODY_TH, name_line=f"{NAME_TH} 6000000 XXXX/M"):
    return "\n".join(["ง", *title_lines, name_line, "วท.ม. (วิทยาศาสตร์สมมุติ)",
                      "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: อาจารย์สมมุติ ที่ปรึกษา, ปร.ด.", "บทคัดย่อ", body,
                      "คำสำคัญ: สวน / ความเงียบ", "20 หน้า"])


def abstract_en(*title_lines, body=BODY_EN, name_line=f"{NAME_EN} 6000000 XXXX/M"):
    return "\n".join(["iv", *title_lines, name_line, "M.Sc. (MADE-UP SCIENCE)",
                      "THESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.", "ABSTRACT", body,
                      "KEY WORDS: GARDENS / QUIET", "20 pages"])


def cover_en(*title_lines, name=NAME_EN):
    return "\n".join([*title_lines, name, "A THESIS SUBMITTED IN PARTIAL FULFILLMENT", "OF THE REQUIREMENTS FOR",
                      "THE DEGREE OF MASTER OF SCIENCE (MADE-UP SCIENCE)", "FACULTY OF GRADUATE STUDIES",
                      "MAHIDOL UNIVERSITY", "2026"])


def cover_th(*title_lines, name=NAME_TH):
    return "\n".join([*title_lines, name, "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
                      "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล", "พ.ศ. 2569"])


def sig_en(*top_and_title):
    return "\n".join(["i", *top_and_title, "was submitted to the Faculty of Graduate Studies, Mahidol University",
                      "for the degree of Master of Science (Made-up Science)", "on 1 January 2026",
                      "Thesis Advisory Committee", "Major Advisor"])


def sig_th(*top_and_title):
    return "\n".join(["ก", *top_and_title, "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
                      "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)", "วันที่ 1 มกราคม 2569",
                      "คณะกรรมการที่ปรึกษาวิทยานิพนธ์", "อาจารย์ที่ปรึกษาหลัก"])


class SurplusWordsAreRed(unittest.TestCase):
    """คำเกินหน้า/หลัง/บรรทัดเกิน = ไม่ตรง และชี้เฉพาะคำเกิน"""

    def test_the_page_level_check_alone_still_says_exact(self):
        # ตัวค้นทั้งหน้าไม่เปลี่ยน (ผู้เรียกอื่น — ชื่อคน บรรทัดปริญญา — ใช้ตัวเดียวกัน) · ตัวที่เพิ่มคือการดูบล็อกต่อ
        page = abstract_th("ผลกระทบของ" + TITLE_TH)
        self.assertEqual("exact", compare_reference_text(page, TITLE_TH, "title")["status"])

    def test_words_in_front_on_the_thai_abstract(self):
        page = abstract_th("ผลกระทบของ" + TITLE_TH)
        self.assertNotEqual("exact", check(page, TITLE_TH, NAME_TH)["status"])
        text = detail(page, TITLE_TH, NAME_TH)
        self.assertIn('"ผลกระทบของ" เกินมา', text)
        self.assertNotIn("ขาด", text)

    def test_words_behind_on_the_english_cover(self):
        text = detail(cover_en(TITLE_EN + " IN SPRING"), TITLE_EN, NAME_EN)
        self.assertIn('"IN SPRING" เกินมา', text)

    def test_a_whole_extra_line_above_the_title(self):
        self.assertIn('"PILOT REPORT" เกินมา', detail(cover_en("PILOT REPORT", TITLE_EN), TITLE_EN, NAME_EN))
        self.assertIn('"รายงานนำร่อง" เกินมา', detail(abstract_th("รายงานนำร่อง", TITLE_TH), TITLE_TH, NAME_TH))

    def test_signature_pages_and_the_english_abstract(self):
        self.assertIn('"PILOT" เกินมา', detail(sig_en("Thesis", "entitled", "PILOT " + TITLE_EN), TITLE_EN, NAME_EN))
        self.assertIn('"ฉบับย่อ" เกินมา', detail(sig_th("วิทยานิพนธ์", "เรื่อง", TITLE_TH + "ฉบับย่อ"), TITLE_TH))
        self.assertIn('"PILOT" เกินมา', detail(abstract_en("PILOT " + TITLE_EN), TITLE_EN, NAME_EN))

    def test_wrapped_title_with_surplus_on_the_next_line(self):
        page = abstract_en("A MADE-UP STUDY OF QUIET", "GARDENS IN THE SPRING SEASON")
        self.assertIn('"IN THE SPRING SEASON" เกินมา', detail(page, TITLE_EN, NAME_EN))

    def test_an_approved_title_that_contains_a_shorter_copy_of_itself(self):
        title = "QUIET GARDENS AND QUIET GARDENS OF THE CITY"
        self.assertEqual("exact", check(cover_en(title), title, NAME_EN)["status"])
        self.assertIn('"THE" เกินมา', detail(cover_en("THE " + title), title, NAME_EN))


class NotRed(unittest.TestCase):
    """สิ่งที่ต้องไม่กลายเป็นแดงผิด"""

    def assertPasses(self, page, title, name=""):
        self.assertEqual("exact", check(page, title, name)["status"], page)

    def test_correct_titles_on_every_kind_of_page(self):
        self.assertPasses(cover_en(TITLE_EN), TITLE_EN, NAME_EN)
        self.assertPasses(cover_th(TITLE_TH), TITLE_TH, NAME_TH)
        self.assertPasses(sig_en("Thesis", "entitled", TITLE_EN), TITLE_EN)
        self.assertPasses(sig_th("วิทยานิพนธ์", "เรื่อง", TITLE_TH), TITLE_TH)
        self.assertPasses(abstract_en(TITLE_EN), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th(TITLE_TH), TITLE_TH, NAME_TH)

    def test_spaces_only(self):
        self.assertPasses(cover_en("A MADE-UP STUDY OF QUIETGARDENS"), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th("การศึกษาสมมุติ เรื่องสวน เงียบ"), TITLE_TH, NAME_TH)

    def test_extraction_noise_only_is_not_red(self):
        # บล็อกอ่านสระสลับที่ ("เงยีบ") แต่เนื้อความยกชื่อเรื่องที่ถูกไว้ — ไม่มีคำเกิน = ผ่าน
        page = abstract_th("การศึกษาสมมุติเรื่องสวนเงยีบ", body=f"งานนี้ชื่อ {TITLE_TH} ศึกษาสวนสมมุติ")
        self.assertPasses(page, TITLE_TH, NAME_TH)

    def test_extraction_noise_is_not_named_beside_the_surplus_words(self):
        page = abstract_th("ผลกระทบของการศึกษาสมมุติเรื่องสวนเงยีบ", body=f"งานนี้ชื่อ {TITLE_TH} ศึกษาสวนสมมุติ")
        compared = check(page, TITLE_TH, NAME_TH)
        self.assertNotEqual("exact", compared["status"])
        self.assertIn(TITLE_TH, compared["actual"])
        text = str(title_mismatch_detail("ชื่อเรื่อง", compared, TITLE_TH))
        self.assertIn('"ผลกระทบของ" เกินมา', text)
        self.assertNotIn("เงยีบ", text)

    def test_template_labels_around_the_title(self):
        self.assertPasses(abstract_th("หัวข้อวิทยานิพนธ์ภาษาไทย", TITLE_TH), TITLE_TH, NAME_TH)
        self.assertPasses(abstract_en("THESIS TITLE", TITLE_EN), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_en("THESIS TITLE: " + TITLE_EN), TITLE_EN, NAME_EN)
        self.assertPasses(sig_th("วิทยานิพนธ์", "เรื่อง " + TITLE_TH), TITLE_TH)
        self.assertPasses(sig_en("Thesis", "entitled " + TITLE_EN), TITLE_EN)
        self.assertPasses(sig_th("วิทยานิพนธ์เรื่อง", TITLE_TH), TITLE_TH)

    def test_misspelt_type_and_entitled_lines_have_their_own_finding(self):
        # FRONT.SIGNATURE_TYPE_LINES (อัปเดต 2.7) แจ้งบรรทัดพวกนี้แล้ว — ไม่ใช่คำเกินของชื่อเรื่อง
        self.assertPasses(sig_en("Thesis", "entilted", TITLE_EN), TITLE_EN)
        self.assertPasses(sig_th("การค้นคว้าอิสสระ", "เลื่อง", TITLE_TH), TITLE_TH)

    def test_page_numbers_and_running_heads(self):
        self.assertPasses("12\n" + cover_en(TITLE_EN), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th("มหาวิทยาลัยมหิดล", TITLE_TH), TITLE_TH, NAME_TH)
        self.assertPasses("รายงานสวน / ง\n" + abstract_th(TITLE_TH), TITLE_TH, NAME_TH)

    def test_student_name_lines(self):
        # ชื่อสะกดผิด / ไม่ตรงข้อมูลอนุมัติ — มีข้อของชื่อเอง ไม่ใช่คำเกินของชื่อเรื่อง
        self.assertPasses(cover_th(TITLE_TH, name="นายสมมุต ตัวอยาง"), TITLE_TH, NAME_TH)
        self.assertPasses(cover_en(TITLE_EN, name="MADE-UP AUTHRO"), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th(TITLE_TH, name_line="นายสมมุต ตัวอยาง 6000000 XXXX/M"), TITLE_TH, NAME_TH)
        self.assertPasses(cover_th(TITLE_TH, name="นายคนอื่น ไม่มีในข้อมูล"), TITLE_TH, "")

    def test_a_misspelt_name_on_a_line_of_its_own_is_not_part_of_the_title(self):
        # ชื่อสะกดผิดอยู่คนละบรรทัดกับรหัส — เดิมบอกให้ลบชื่อนักศึกษาออกจากชื่อเรื่อง
        self.assertPasses(abstract_th(TITLE_TH, "นายสมมุด ตัวอยาก", name_line="6000000 XXXX/M"), TITLE_TH, NAME_TH)
        self.assertPasses(abstract_th(TITLE_TH, "นายคนอื่น ไม่มีในข้อมูล", name_line="รหัสนักศึกษา 6000000 XXXX/M"),
                          TITLE_TH, NAME_TH)
        self.assertPasses(abstract_en(TITLE_EN, "MADE-UP AUTHRO", name_line="STUDENT ID 6000000 XXXX/M"),
                          TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th(TITLE_TH, name_line="นายสมมุด ตัวอยาก"), TITLE_TH, NAME_TH)

    def test_a_name_on_two_lines_of_the_cover_is_not_part_of_the_title(self):
        self.assertPasses(cover_th(TITLE_TH, "นายสมมุติ", name="ตัวอย่าง"), TITLE_TH, NAME_TH)

    def test_a_short_last_title_line_above_the_name_stays_in_the_title(self):
        # บรรทัดสุดท้ายของชื่อเรื่องสั้น ต่อกับชื่อแล้วยังคล้ายชื่อ — ต้องไม่ถูกตัดออกจากชื่อเรื่อง
        title = "A MADE-UP STUDY OF GARDENS IN QUIET TOWNS"
        for name in (NAME_EN, "MADE-UP AUTHRO"):
            self.assertPasses(cover_en("A MADE-UP STUDY OF GARDENS IN QUIET", "TOWNS", name=name), title, NAME_EN)

    def test_surplus_words_beside_a_misspelt_name_are_still_named_alone(self):
        text = detail(abstract_th(TITLE_TH, "ฉบับทดลอง", "นายสมมุด ตัวอยาก", name_line="6000000 XXXX/M"),
                      TITLE_TH, NAME_TH)
        self.assertIn('"ฉบับทดลอง" เกินมา', text)
        self.assertNotIn("ตัวอยาก", text)

    def test_the_other_language_title_on_the_same_page(self):
        # FRONT.TITLE_ONE_LANGUAGE แจ้งของมันเอง
        self.assertPasses(cover_th(TITLE_TH, TITLE_EN), TITLE_TH, NAME_TH)
        self.assertPasses(cover_th(TITLE_EN, TITLE_TH), TITLE_TH, NAME_TH)
        self.assertPasses(abstract_th(TITLE_TH, TITLE_EN), TITLE_TH, NAME_TH)
        self.assertPasses(abstract_th(TITLE_TH + " " + TITLE_EN), TITLE_TH, NAME_TH)

    def test_trailing_dots_have_their_own_finding(self):
        self.assertPasses(abstract_th(TITLE_TH + "..........."), TITLE_TH, NAME_TH)
        self.assertPasses(abstract_en(TITLE_EN, "......................"), TITLE_EN, NAME_EN)
        self.assertPasses(sig_en("Thesis", "entitled", TITLE_EN + " ………………"), TITLE_EN)

    def test_wrapped_lines_hyphens_and_quotes(self):
        title = "AN INTERACTIVE MADE-UP GARDEN PLAN FOR SMALL QUIET COURTYARDS"
        self.assertPasses(cover_en("AN INTERACTIVE MADE-UP GARDEN PLAN", "FOR SMALL QUIET COURTYARDS"), title)
        self.assertPasses(cover_en("AN INTER-", "ACTIVE MADE-UP GARDEN PLAN FOR SMALL QUIET COURTYARDS"), title)
        self.assertPasses(cover_en("“" + TITLE_EN + "”"), TITLE_EN, NAME_EN)
        self.assertPasses(abstract_th('"' + TITLE_TH + '"'), TITLE_TH, NAME_TH)

    def test_the_title_quoted_in_the_abstract_body_is_not_the_title_block(self):
        page = abstract_th(TITLE_TH, body=f"งานวิจัยเรื่อง ผลกระทบของ{TITLE_TH} นี้ศึกษาสวนสมมุติ")
        self.assertPasses(page, TITLE_TH, NAME_TH)

    def test_a_block_that_cannot_be_located_keeps_todays_result(self):
        # ไม่มีขอบล่างที่รู้จัก (ไม่มีบรรทัดชื่อ-รหัส/หัวข้อ template) และบล็อกยาวเกิน 6 บรรทัด
        page = "\n".join(["ง"] + [f"บรรทัดเนื้อความสมมุติที่ยาวพอบรรทัด {k}" for k in range(8)] + [TITLE_TH])
        self.assertPasses(page, TITLE_TH, NAME_TH)


class AWrongBlockDoesNotPassOnABodyQuote(unittest.TestCase):
    """บล็อกชื่อเรื่องผิด ต้องไม่ผ่านเพียงเพราะเนื้อความยกชื่อเรื่องที่ถูกไว้"""

    def test_missing_words_in_the_block(self):
        page = abstract_th("การศึกษาสมมุติเรื่องสวน", body=f"งานนี้ชื่อ {TITLE_TH} ศึกษาสวนสมมุติ")
        compared = check(page, TITLE_TH, NAME_TH)
        self.assertNotEqual("exact", compared["status"])
        self.assertIn("ขาด", str(title_mismatch_detail("ชื่อเรื่อง", compared, TITLE_TH)))

    def test_surplus_words_in_the_block(self):
        page = abstract_en("PILOT " + TITLE_EN, body=f"The study {TITLE_EN} looks at gardens.")
        self.assertIn('"PILOT" เกินมา', detail(page, TITLE_EN, NAME_EN))


def run(texts, approved):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
            return checker_module.run_check(str(path), approved, "free", skip_identity_check=True)


def items(result):
    return sorted((zone, i["rule_id"], i["location"], str(i["found"]), str(i["expected"]), str(i["fix"]))
                  for zone, lst in result["issues_by_zone"].items() for i in lst)


def title_rows(result):
    group = next(g for g in result["verification"] if g["topic"] == "ชื่อเรื่อง (ตาม บฑ.1)")
    return {c["location"]: c["status"] for c in group["checks"]}


TH_APPROVED = {"program_language": "thai", "doc_type": "THESIS", "title_th": TITLE_TH, "title_en": TITLE_EN}
EN_APPROVED = {"program_language": "international", "doc_type": "THESIS", "title_en": TITLE_EN}


class WholeBook(unittest.TestCase):
    """ผ่าน run_check ทั้งเล่ม: ข้อใหม่ข้อเดียวที่หน้านั้น · ตารางเทียบเป็น fail เฉพาะหน้านั้น · ที่เหลือเหมือนเดิม"""

    def _compare(self, clean, changed, approved):
        before, after = run(clean, approved), run(changed, approved)
        new = sorted(set(items(after)) - set(items(before)))
        self.assertEqual([], sorted(set(items(before)) - set(items(after))))
        return before, after, new

    def test_thai_book_with_words_in_front_on_the_thai_abstract(self):
        clean = th_book()
        changed = list(clean)
        changed[4] = changed[4].replace(TITLE_TH, "ผลกระทบของ" + TITLE_TH, 1)
        before, after, new = self._compare(clean, changed, TH_APPROVED)
        self.assertEqual(1, len(new), new)
        zone, rule, location, found, _expected, _fix = new[0]
        self.assertEqual(("RED", RULE), (zone, rule))
        self.assertIn("ง", location)
        self.assertIn('"ผลกระทบของ" เกินมา', found)
        rows_before, rows_after = title_rows(before), title_rows(after)
        changed_rows = {k: v for k, v in rows_after.items() if rows_before.get(k) != v}
        self.assertEqual(["fail"], list(changed_rows.values()), rows_after)
        self.assertIn("ง", next(iter(changed_rows)))
        self.assertTrue(all(v == "pass" for k, v in rows_after.items() if k not in changed_rows), rows_after)
        self.assertEqual([], i18n.translation_problems(found, i18n.tr_en(found, TR_PAIRS)), found)

    def test_english_book_with_words_behind_on_the_cover(self):
        clean = en_book()
        changed = list(clean)
        changed[0] = changed[0].replace(TITLE_EN, TITLE_EN + " IN SPRING", 1)
        _before, after, new = self._compare(clean, changed, EN_APPROVED)
        self.assertEqual(1, len(new), new)
        self.assertEqual(("RED", RULE, "หน้าปก"), new[0][:3])
        self.assertIn('"IN SPRING" เกินมา', new[0][3])
        self.assertEqual("fail", title_rows(after)["หน้าปก"])

    def test_clean_books_have_no_title_finding(self):
        for texts, approved in ((th_book(), TH_APPROVED), (en_book(), EN_APPROVED)):
            result = run(texts, approved)
            self.assertEqual([], [i for i in items(result) if i[1] == RULE])
            self.assertTrue(all(v == "pass" for v in title_rows(result).values()), title_rows(result))

    def test_the_title_quoted_in_the_acknowledgements_is_not_checked(self):
        clean = th_book()
        changed = list(clean)
        changed[3] = changed[3].replace("ผู้วิจัยขอขอบคุณ", f"ผู้วิจัยขอขอบคุณผู้ช่วยงานวิจัยเรื่องผลกระทบของ{TITLE_TH} ", 1)
        _before, _after, new = self._compare(clean, changed, TH_APPROVED)
        self.assertEqual([], [row for row in new if row[1] == RULE])


if __name__ == "__main__":
    unittest.main()
