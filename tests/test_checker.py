import inspect
import re
import sys

import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import ethesis_import

NEWLINE = chr(10)

from checker import (
    describe_diff,
    _closest_student_id,
    bold_is_undetectable,
    abstract_committee_missing_degree_commas,
    _drop_separator_dot,
    _graphemes,
    _correctly_spelled_side,
    printed_title,
    _check_student_line_pairs_name_with_id,
    student_id_line,
    _looks_like_degree_line,
    NOT_CHECKED,
    N_APPENDIX,
    Report,
    issue_sort_key,
    summary_section,
    _report_abstract_title_format,
    _report_abstract_title_dots,
    degree_line_search_text,
    _report_abstract_title_dots,
    degree_line_search_text,
    _report_missing_abstract_language,
    toc_page_mismatch_is_appendix_alt,
    _extract_page_label,
    _is_abstract_heading,
    _is_toc_major_heading,
    _is_blank_page_text,
    _toc_page_label,
    _toc_section_kind,
    _toc_chapter_title,
    _strip_toc_page_number,
    canonical_title_status,
    closest_degree_line,
    closest_text_line,
    find_signature_date,
    header_extra_text,
    reference_terms,
    signature_committee_slots,
    _committee_page_kind,
    signature_page_kind,
    _is_white_fill,
    _report_sig_placeholders,
    _sig_clean_name,
    _strip_committee_title,
    sig_visible_placeholders,
    _check_abstract_committees,
    _check_cover_year,
    _check_exam_date,
    _check_front_page_numbers,
    _check_signature_institution,
    _expected_front_label_style,
    _page_label_order,
    abstract_committee_block,
    split_abstract_committee,
    _degree_subject,
    compare_reference_text,
    mismatch_detail,
    title_mismatch_detail,
    compare_canonical_title,
    compare_values,
    cover_required_items,
    exact_reference_status,
    norm,
    plain_summary,
    person_name_sentence_case,
    resolve_option,
    strip_name_prefix,
)
from ethesis_rules import (
    BODY_RULES,
    CANONICAL_ENFORCED_COUNT,
    CANONICAL_OPTION_1,
    CANONICAL_OPTION_2,
    FORM_FIELD_LABELS,
    FRONT_MATTER_RULES,
    MATCH_RULES,
    RULE_CATALOG,
    SIGNATURE_TEMPLATE_EN,
    SIGNATURE_TEMPLATE_TH,
    SIGNATURE_TEMPLATE_TH_TAIL,
    SOURCE_PRECEDENCE,
    rule_zone,
)


def verdict_the_page_reads(text):
    """ผลตรวจที่หน้ารายงานอ่านได้จากข้อความสรุป (REPORT_VERDICT ใน report.html)

    เล่มที่ไม่ผ่านไม่มีบรรทัด "ผลการตรวจ: ไม่ผ่าน" แล้ว ขึ้นต้นด้วย "กรุณาแก้ไขทั้งหมด N จุด"
    (เจ้าหน้าที่สั่ง 7 ต.ค. 2569) — สคริปต์จริงของหน้ามีเทสต์ของมันเองใน test_web.py
    """
    first = text.split(NEWLINE)[0]
    if first.startswith("ผลการตรวจ: "):
        return first[len("ผลการตรวจ: "):]
    return "ไม่ผ่าน" if re.match(r"กรุณาแก้ไขทั้งหมด \d+ จุด", first) else ""


class NormalizationTests(unittest.TestCase):
    def test_thai_combining_mark_reordering_is_normalized(self):
        self.assertEqual(norm("บทคัดย่อ"), norm("บทคดัยอ่"))


class ExactReferenceTests(unittest.TestCase):
    def test_approved_english_title_is_case_sensitive(self):
        self.assertEqual(
            exact_reference_status(
                "BLAST PROTECTION PERFORMANCE OF UHPC BUNKERS",
                "Blast Protection Performance of UHPC Bunkers",
            ),
            (False, "case"),
        )

    def test_dental_surgeon_is_not_part_of_name(self):
        self.assertEqual(strip_name_prefix("Dental Surgeon WIPAWEE APIRATANACHAI"),
                         "WIPAWEE APIRATANACHAI")

    def test_student_honorific_is_not_part_of_name(self):
        self.assertEqual(strip_name_prefix("Mr. WISIT KAWAYAPANIK"), "WISIT KAWAYAPANIK")

    def test_author_name_is_converted_for_acknowledgements(self):
        self.assertEqual(
            person_name_sentence_case("Mr. WISIT KAWAYAPANIK"),
            "Wisit Kawayapanik",
        )

    def test_cover_required_text_depends_on_type_and_language(self):
        english = dict(cover_required_items("INDEPENDENT STUDY", "international"))
        thai = dict(cover_required_items("THESIS", "thai"))
        self.assertTrue(english["ข้อความประเภทงาน"].startswith("AN INDEPENDENT STUDY"))
        self.assertIn("ลิขสิทธิ์", thai["ข้อความลิขสิทธิ์"])

    def test_toc_major_headings_are_recognized(self):
        self.assertTrue(_is_toc_major_heading("CHAPTER 6 CONCLUSION AND RECOMMENDATIONS 41"))
        self.assertTrue(_is_toc_major_heading("REFERENCE 44"))
        self.assertTrue(_is_toc_major_heading("BIOGRAPHY 48"))
        self.assertFalse(_is_toc_major_heading("6.1 Conclusion 41"))

    def test_small_spelling_error_is_reported_as_typo(self):
        compared = compare_values("LIST OF FIGTURES", "LIST OF FIGURES", "toc_heading")
        self.assertEqual(compared["status"], "typo")
        self.assertGreaterEqual(compared["score"], MATCH_RULES["toc_heading"]["typo_threshold"])

    def test_body_scope_is_limited_to_structure_and_page_numbers(self):
        self.assertTrue(BODY_RULES["check_page_sequence"])
        self.assertTrue(BODY_RULES["check_toc_page_numbers"])
        self.assertTrue(BODY_RULES["check_body_chapter_count"])
        self.assertTrue(BODY_RULES["check_toc_title_against_body"])
        self.assertTrue(BODY_RULES["check_body_title_against_canonical"])

    def test_toc_title_comparison_ignores_chapter_and_page_numbers(self):
        self.assertEqual(
            _toc_chapter_title("CHAPTER 6 CONCLUSION AND RECOMMENDATIONS 41"),
            "CONCLUSION AND RECOMMENDATIONS",
        )

    def test_dot_leaders_are_stripped_from_toc_entries(self):
        """จุดไข่ปลา (dot leader) ที่ลากไปเลขหน้า ต้องไม่ถูกนับเป็นตัวสะกด

        rule toc_heading เป็น case_sensitive จึงข้ามการเทียบแบบ norm() — ถ้าไม่ตัด
        จุดออกก่อน compare_values จะมองว่าหัวข้อทุกบรรทัดสะกดผิด (regression จริง
        จากเล่มที่หัวข้อสารบัญตามด้วยจุดยาว)
        """
        # จุด '.' ยาวปกติ + เลขหน้าโรมัน/อารบิก
        self.assertEqual(
            _strip_toc_page_number("LIST OF TABLES " + "." * 60 + " viii"),
            "LIST OF TABLES",
        )
        self.assertEqual(
            _toc_chapter_title("CHAPTER 1 INTRODUCTION " + "." * 40 + " 1"),
            "INTRODUCTION",
        )
        # ellipsis ยูนิโค้ด (…) ผสมจุดเดี่ยว อย่างที่ pdfplumber ดึงบรรทัด ABSTRACT
        self.assertEqual(
            _strip_toc_page_number("ABSTRACT " + "…" * 20 + " . iv"),
            "ABSTRACT",
        )
        # หัวข้อที่ไม่มีจุด/เลขหน้า ต้องไม่ถูกแตะ
        self.assertEqual(_strip_toc_page_number("REFERENCES"), "REFERENCES")
        # เมื่อมีจุดคั่น ต้องได้ exact ไม่ใช่ typo
        stripped = _strip_toc_page_number("RESEARCH METHODOLOGY" + "." * 30 + " 17")
        self.assertEqual(compare_values(stripped, "RESEARCH METHODOLOGY",
                                        "toc_heading")["status"], "exact")

    def test_toc_major_sections_and_printed_labels_are_classified(self):
        self.assertEqual(_toc_section_kind("ACKNOWLEDGEMENTS iii"), "ack")
        self.assertEqual(_toc_section_kind("ABSTRACT (THAI) v"), "abstract_th")
        self.assertEqual(_toc_section_kind("REFERENCES 45"), "references")
        self.assertEqual(_toc_page_label("ACKNOWLEDGEMENTS iii"), "iii")
        self.assertEqual(_toc_page_label("กิตติกรรมประกาศ ค"), "ค")

    def test_blank_page_may_contain_only_its_page_number(self):
        self.assertTrue(_is_blank_page_text("12\n"))
        self.assertTrue(_is_blank_page_text("iv\n"))
        self.assertFalse(_is_blank_page_text("12\nCHAPTER 2"))

    def test_printed_page_label_is_read_from_document_edge(self):
        self.assertEqual(_extract_page_label("iv\nABSTRACT"), "iv")
        self.assertEqual(_extract_page_label("CHAPTER 4\n41"), "41")
        self.assertEqual(_extract_page_label("ข\nข้อความ"), "ข")
        self.assertEqual(_extract_page_label("CHAPTER 4\nMETHODS"), "")

    def test_front_matter_is_strict_and_missing_values_are_red(self):
        self.assertTrue(FRONT_MATTER_RULES["strict"])
        self.assertEqual(FRONT_MATTER_RULES["failure_zone"], "RED")
        international = FRONT_MATTER_RULES["required_form_fields"]["international"]
        self.assertIn("degree_cover_en", international)
        self.assertIn("degree_sig_en", international)
        self.assertIn("degree_abbr_en", international)
        self.assertIn("student_name_th", FRONT_MATTER_RULES["required_form_fields"]["thai"])
        # เล่มไทยล้วนใช้ชุดภาษาไทยตรวจปก/หน้าลงนาม
        thai = FRONT_MATTER_RULES["required_form_fields"]["thai"]
        self.assertIn("degree_cover_th", thai)
        self.assertIn("degree_sig_th", thai)
        self.assertIn("ใช้ตรวจหน้าปก", FORM_FIELD_LABELS["degree_cover_en"])
        self.assertIn("หน้าลงนาม", FORM_FIELD_LABELS["degree_sig_en"])

    def test_official_announcement_has_highest_source_precedence(self):
        self.assertEqual(SOURCE_PRECEDENCE[0], "announcement_2569")
        self.assertIn("BODY.OPTION1", RULE_CATALOG)
        self.assertIn("ประกาศฯ", RULE_CATALOG["BODY.OPTION1"]["references"][0])
        self.assertIn("FRONT.COVER_REQUIRED", RULE_CATALOG)
        self.assertIn("FRONT.ACK_AUTHOR", RULE_CATALOG)
        self.assertIn("FRONT.ORDER", RULE_CATALOG)
        self.assertIn("FRONT.TOC_CONTENT", RULE_CATALOG)

    def test_bold_format_issue_is_orange(self):
        self.assertEqual(rule_zone("FORMAT.BOLD"), "ORANGE")

    def test_abstract_bold_and_verified_blank_page_are_yellow(self):
        self.assertEqual(rule_zone("FORMAT.ABSTRACT_BOLD"), "YELLOW")
        self.assertEqual(rule_zone("PAGE.BLANK"), "YELLOW")
        self.assertEqual(rule_zone("UNCERTAIN.REVIEW"), "ORANGE")


class ReportTests(unittest.TestCase):
    def test_verification_entries_are_grouped_by_topic(self):
        report = Report()
        report.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", "หน้าปก", "pass")
        report.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", "หน้าลงนาม 1 (หน้า i)", "fail", "TITLE X")
        report.add_verification("รหัสนักศึกษา", "บทคัดย่อ", "pending", "หาหน้าไม่เจอ")
        self.assertEqual(len(report.verification), 2)
        title_group = report.verification[0]
        self.assertEqual(title_group["topic"], "ชื่อเรื่อง (ตาม บฑ.1)")
        self.assertEqual([c["status"] for c in title_group["checks"]], ["pass", "fail"])
        self.assertEqual(report.verification[1]["checks"][0]["status"], "pending")

    def test_red_takes_precedence(self):
        report = Report()
        report.add("ORANGE", "-", "x", "x", "x")
        report.add("RED", "-", "x", "x", "x")
        self.assertEqual(report.verdict(), "ไม่ผ่าน")

    def test_report_item_contains_rule_provenance(self):
        report = Report()
        report.add("RED", "front_matter", "หน้าปก", "ผิด", "ถูก", rule_id="FRONT.COVER")
        item = report.zones["RED"][0]
        self.assertEqual(item["rule_id"], "FRONT.COVER")
        self.assertTrue(item["rule_references"])

    def test_report_item_does_not_repeat_expected_as_a_fake_fix(self):
        """ข้อที่ไม่ได้ส่งวิธีแก้มา ต้องไม่ถูกเติมประโยคที่พูดซ้ำ "ควรเป็น" คำต่อคำ

        เจ้าหน้าที่สั่งว่าคำอธิบายไม่ต้องเวิ่นเยอะ — บรรทัด "แนะนำการแก้ไข" ที่เขียนว่า
        "แก้ไขให้เป็นไปตามข้อกำหนด: <ควรเป็น>" ไม่ได้บอกอะไรใหม่เลย
        """
        report = Report()
        report.add("RED", "body", "หน้า 12", "พบข้อผิดพลาด", "ข้อความที่ถูกต้อง", "")
        self.assertEqual(report.zones["RED"][0]["fix"], "")
        # ข้อที่ส่งวิธีแก้จริงมา ต้องเก็บไว้ตามเดิม
        report.add("RED", "body", "หน้า 13", "พบข้อผิดพลาด", "ข้อความที่ถูกต้อง",
                   "แก้เลขหน้าให้ต่อเนื่อง")
        self.assertEqual(report.zones["RED"][1]["fix"], "แก้เลขหน้าให้ต่อเนื่อง")

    def test_orange_means_pending(self):
        report = Report()
        report.add("ORANGE", "-", "x", "x", "x")
        self.assertEqual(report.verdict(), "รอยืนยัน")

    def test_yellow_can_pass(self):
        report = Report()
        report.add("YELLOW", "-", "x", "x", "x")
        self.assertEqual(report.verdict(), "ผ่าน")

    def test_out_of_scope_items_are_declared(self):
        self.assertGreaterEqual(len(NOT_CHECKED), 4)


class OptionResolutionTests(unittest.TestCase):
    def test_free_mode_uses_selected_option(self):
        body = [(1, "Custom chapter title", 0, 1)]
        self.assertEqual(resolve_option(body, {"format": "2"}, "free"), 2)

    def test_strict_mode_infers_published_option(self):
        body = [(1, "SUMMARY", 0, 1)]
        self.assertEqual(resolve_option(body, {"format": "1"}, "strict"), 2)

    def test_strict_mode_defaults_to_traditional_option(self):
        body = [(1, "INTRODUCTION", 0, 1)]
        self.assertEqual(resolve_option(body, {"format": "2"}, "strict"), 1)


class ThaiBookRegressionTests(unittest.TestCase):
    """กันบั๊กชุดที่พบจากการตรวจเล่มภาษาไทยจริง (report ก.ค. 2569)"""

    def test_thai_chapter_title_is_compared_against_thai_canonical(self):
        compared, expected = compare_canonical_title("บทนำ", ("บทนำ", "INTRODUCTION"))
        self.assertEqual(compared["status"], "exact")

    def test_wrong_thai_title_reports_thai_expected_not_english(self):
        compared, expected = compare_canonical_title(
            "ทบทวนวรรณกรรม", ("วรรณกรรมและงานวิจัยที่เกี่ยวข้อง", "LITERATURE REVIEW"))
        self.assertNotEqual(compared["status"], "exact")
        self.assertEqual(expected, "วรรณกรรมและงานวิจัยที่เกี่ยวข้อง")

    def test_english_chapter_title_still_matches_english_canonical(self):
        compared, expected = compare_canonical_title(
            "INTRODUCTION", ("บทนำ", "INTRODUCTION"))
        self.assertEqual(compared["status"], "exact")
        self.assertEqual(expected, "INTRODUCTION")

    def test_thai_toc_lists_english_abstract_in_thai_wording(self):
        # template เล่มไทยใช้หัวข้อ "บทคัดย่อภาษาไทย" / "บทคัดย่อภาษาอังกฤษ"
        self.assertEqual(_toc_section_kind("บทคัดย่อภาษาไทย ง"), "abstract_th")
        self.assertEqual(_toc_section_kind("บทคัดย่อภาษาอังกฤษ จ"), "abstract_en")
        self.assertEqual(_toc_section_kind("สารบัญรูปภาพ ซ"), "list_figures")

    def test_thai_abstract_entries_are_major_headings(self):
        self.assertTrue(_is_toc_major_heading("บทคัดย่อภาษาไทย ง"))
        self.assertTrue(_is_toc_major_heading("บทคัดย่อภาษาอังกฤษ จ"))

    def test_abstract_heading_bold_is_expected_by_template(self):
        self.assertTrue(_is_abstract_heading("บทคัดย่อ"))
        self.assertTrue(_is_abstract_heading("ABSTRACT"))
        self.assertTrue(_is_abstract_heading("ABSTRACT (ENGLISH)"))
        self.assertFalse(_is_abstract_heading("Keywords: Resilience, Aging"))
        self.assertFalse(_is_abstract_heading("FACTORS RELATED TO RESILIENCE"))

    def test_image_only_page_counts_as_unextractable(self):
        self.assertTrue(_is_blank_page_text(""))
        self.assertTrue(_is_blank_page_text("   \n  "))

    def test_thai_final_summary_chapter_does_not_flip_option_to_published(self):
        # เล่มดั้งเดิม 6 บทจบด้วย "บทสรุปและข้อเสนอแนะ" ต้องยังเป็นรูปแบบ 1
        body = [(1, "บทนำ", 7, 1), (2, "วรรณกรรมและงานวิจัยที่เกี่ยวข้อง", 8, 2),
                (3, "วิธีการดำเนินการวิจัย", 9, 3), (4, "ผลการวิจัย", 10, 4),
                (5, "การอภิปรายผล", 11, 5), (6, "บทสรุปและข้อเสนอแนะ", 12, 6)]
        self.assertEqual(resolve_option(body, {"format": "1"}, "strict"), 1)

    def test_thai_published_option_is_inferred_from_first_chapter(self):
        body = [(1, "บทสรุป", 7, 1), (2, "ผลงานตีพิมพ์", 8, 2)]
        self.assertEqual(resolve_option(body, {"format": "2"}, "strict"), 2)

    def test_scrambled_thai_chapter_prefix_is_stripped(self):
        # PDF ไทยดึง "บทที่ 1" เป็น "บทท ี่ 1" — ต้องตัด prefix ได้
        self.assertEqual(_toc_chapter_title("บทท ี่ 1 บทน า 1"), "บทน า")
        # ชื่อบทที่อ่านมาเพี้ยน (วงกลมของ ำ กลายเป็นช่องว่าง) ตัวอักษรครบแต่ ำ หายไป — เดิมนับว่าตรงเพราะเทียบแบบ
        # ตัดตัวเล็กทิ้ง ตอนนี้ ำ กับ า ต่างกัน = สะกดผิด (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) แต่ข้อความมีร่องรอยว่าระบบอ่าน
        # เพี้ยน ("น า") จึงเป็นข้อให้เจ้าหน้าที่ดูหน้าจริง (ส้ม) ไม่ใช่แดง — ดู tests/test_sara_am.py
        compared, _ = compare_canonical_title(
            _toc_chapter_title("บทท ี่ 1 บทน า 1"), ("บทนำ", "INTRODUCTION"))
        self.assertEqual(compared["status"], "typo")
        self.assertTrue(compared["marks_only"])
        self.assertTrue(Report().marks_doubtful(compared["marks_only"], compared["actual"]))

    def test_symbol_abbreviation_list_heading_is_recognized(self):
        self.assertEqual(_toc_section_kind("คำอธิบายสัญลักษณ์/คำย่อ ฎ"), "list_abbreviations")

    def test_chapter_title_policy_exact_vs_wrong(self):
        # ยึดประกาศเป็นหลัก: ตรงประกาศ = exact ต่างแม้แต่ตัวเดียว = wrong (แดง)
        kind, _, _ = canonical_title_status("LITERATURE REVIEW", 2, 1)
        self.assertEqual(kind, "exact")
        # บทที่ 2 เกิน S (REVIEW -> REVIEWS) = พิมพ์ผิดเล็กน้อย เหมือนบทอื่น ไม่ใช่ variant
        kind, compared, expected = canonical_title_status("LITERATURE REVIEWS", 2, 1)
        self.assertEqual(kind, "wrong")
        self.assertEqual(compared["status"], "typo")
        self.assertEqual(expected, "LITERATURE REVIEW")
        kind, _, expected = canonical_title_status("RESEARCH METHODLOGY", 3, 1)
        self.assertEqual(kind, "wrong")
        self.assertEqual(expected, "RESEARCH METHODOLOGY")
        kind, _, _ = canonical_title_status("CONCLUSION AND RECOMMENDATONS", 6, 1)
        self.assertEqual(kind, "wrong")


class TheTwoStaffSideCardsAreGone(unittest.TestCase):
    """เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าสองเรื่องนี้ "ไม่จำเป็นต้องมีการ์ดขึ้นมา"

    - ไม่ได้กรอกข้อมูลอนุมัติบางช่อง — "ระบบไม่ควรให้กดตรวจ" หน้าเว็บบังคับกรอก และ
      /check ปฏิเสธก่อนสร้างงานอยู่แล้ว (รายการเดียวกัน) การ์ดนี้จึงมาไม่ถึงรายงานจริง
    - เลือกไฟล์ eThesis ผิดคน — "ก็จะตรวจสอบผิด ให้ตรวจใหม่เอง"
    """

    def test_the_missing_field_card_is_gone(self):
        self.assertFalse(hasattr(checker_module, "_report_missing_form_fields"))
        self.assertNotIn("ระบบจึงข้ามการเทียบข้อมูลนี้", inspect.getsource(checker_module))

    def test_the_wrong_student_card_is_gone(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn("น่าจะเป็นคนละคนกัน", source)
        self.assertNotIn("ไฟล์ eThesis กับไฟล์เล่มต้องเป็นของนักศึกษาคนเดียวกัน", source)

    def test_a_wrong_file_is_still_compared_not_skipped(self):
        """ห้ามข้ามการเทียบข้อมูลอนุมัติเงียบ ๆ เมื่อไม่มีการ์ดบอกแล้ว

        วัดกับเล่มจริง: เล่ม 1 คู่กับไฟล์ eThesis ของเล่ม 3 ถ้าข้ามโดยไม่มีการ์ด จะได้
        "ผ่าน" ทั้งที่ไม่ได้เทียบอะไรเลย ต้องเทียบตามปกติ ชื่อ/รหัสที่ไม่ตรงจึงขึ้นแดงให้เห็น
        """
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn("if approved and not same_student", source)
        self.assertIn("    if approved:\n        A = approved", source)

    def test_the_language_gate_still_ignores_someone_elses_file(self):
        """ควบคุมเชิงลบ — ด่านภาษาของเล่มหยุดตรวจทั้งเล่ม ห้ามตัดสินจากไฟล์ของคนอื่น

        ไม่งั้นเลือกไฟล์ผิดคนที่เป็นเล่มคนละภาษา จะได้ข้อเดียวว่า "เล่มผิดภาษา" แล้วหยุด
        ซึ่งทั้งปิดบังว่าเลือกไฟล์ผิด และเสี่ยงที่จะส่งเล่มที่ถูกกลับให้นักศึกษาทำใหม่
        """
        source = inspect.getsource(checker_module.run_check)
        self.assertRegex(source, r"approved and same_student and not skip_identity_check")

    def test_the_web_form_and_the_server_require_the_same_fields(self):
        """การ์ดหายไปได้เพราะมีสองด่านกันไว้ ต้องไม่หลุดจากกันเอง"""
        import re
        from pathlib import Path
        html = (Path(checker_module.__file__).parent / "templates" / "index.html"
                ).read_text(encoding="utf-8")
        always = set(re.findall(r'name="(\w+)"[^>]*\brequired\b', html))
        toggled = dict(re.findall(
            r"querySelector\('\[name=\"(\w+)\"\]'\)\.required = (\w+|!\w+|true)", html))
        from ethesis_rules import FRONT_MATTER_RULES
        rules = FRONT_MATTER_RULES["required_form_fields"]
        for program, want in rules.items():
            flags = {"requiresThai": program in ("thai", "thai_english"),
                     "thaiOnly": program == "thai", "!thaiOnly": program != "thai",
                     "true": True}
            page = {n for n in always if n not in toggled} | \
                   {n for n, flag in toggled.items() if flags[flag]}
            self.assertEqual(page & set(_FIELDS), set(want), program)


_FIELDS = ("title_en", "title_th", "student_name", "student_name_th", "student_id",
           "degree_cover_en", "degree_cover_th", "degree_sig_en", "degree_sig_th",
           "degree_abbr_en", "degree_abbr_th", "exam_date", "year")


class DegreeFieldsByLocationTests(unittest.TestCase):
    """ชื่อปริญญาแยก 3 คู่ ผูกกับตำแหน่งที่ใช้ตรวจ (ปก / หน้าลงนาม / บทคัดย่อ)"""

    def test_international_uses_english_set_only(self):
        fields = FRONT_MATTER_RULES["required_form_fields"]["international"]
        self.assertIn("degree_cover_en", fields)
        self.assertIn("degree_sig_en", fields)
        self.assertIn("degree_abbr_en", fields)
        # นานาชาติไม่มีบทคัดย่อไทยและปก/ลงนามไม่ใช่ภาษาไทย
        self.assertNotIn("degree_cover_th", fields)
        self.assertNotIn("degree_abbr_th", fields)

    def test_thai_book_uses_thai_set_for_cover_and_signature(self):
        fields = FRONT_MATTER_RULES["required_form_fields"]["thai"]
        self.assertIn("degree_cover_th", fields)
        self.assertIn("degree_sig_th", fields)
        # เล่มไทยยังมีบทคัดย่ออังกฤษด้วย จึงต้องมีตัวย่อทั้งสองภาษา
        self.assertIn("degree_abbr_en", fields)
        self.assertIn("degree_abbr_th", fields)

    def test_thai_english_book_uses_english_cover_but_needs_thai_abstract(self):
        fields = FRONT_MATTER_RULES["required_form_fields"]["thai_english"]
        self.assertIn("degree_cover_en", fields)
        self.assertIn("degree_sig_en", fields)
        self.assertIn("degree_abbr_th", fields)
        self.assertNotIn("degree_cover_th", fields)

    def test_labels_name_the_location_each_field_checks(self):
        self.assertIn("หน้าปก", FORM_FIELD_LABELS["degree_cover_en"])
        self.assertIn("หน้าปก", FORM_FIELD_LABELS["degree_cover_th"])
        self.assertIn("หน้าลงนาม", FORM_FIELD_LABELS["degree_sig_en"])
        self.assertIn("บทคัดย่อ", FORM_FIELD_LABELS["degree_abbr_en"])


class DegreeMismatchSeverityTests(unittest.TestCase):
    """นโยบาย: ต่างเฉพาะวรรคตอน/ช่องว่าง = ส้ม, สะกดผิด = แดง

    ตัวตัดสินคือ norm(ข้อมูลอนุมัติ) ยังอยู่ในหน้านั้นหรือไม่ (ตัวอักษรครบ = ส้ม)
    """

    APPROVED = "M.Sc. (INFORMATION TECHNOLOGY MANAGEMENT)"

    def test_punctuation_only_difference_keeps_every_letter(self):
        page = "M.Sc (INFORMATION TECHNOLOGY MANAGEMENT)"   # ตกจุดท้าย Sc
        self.assertFalse(exact_reference_status(page, self.APPROVED)[0])
        self.assertIn(norm(self.APPROVED), norm(page))       # -> เข้าเงื่อนไขสีส้ม

    def test_misspelled_degree_loses_letters(self):
        page = "M.Sd. (INFORMATION TECHNOLOGY MANAGEMENT)"   # สะกดผิด c -> d
        self.assertFalse(exact_reference_status(page, self.APPROVED)[0])
        self.assertNotIn(norm(self.APPROVED), norm(page))     # -> เข้าเงื่อนไขสีแดง

    def test_line_wrap_only_still_counts_as_exact(self):
        # ต่างเฉพาะการตัดบรรทัด ไม่ถือว่าผิด
        page = "M.Sc.\n(INFORMATION TECHNOLOGY MANAGEMENT)"
        self.assertIn(norm(self.APPROVED), norm(page))


class CoverDegreeLineTests(unittest.TestCase):
    """ชื่อปริญญาบนหน้าปกมักถูกตัดหลายบรรทัด ต้องรวมก่อนเทียบ"""

    def test_degree_split_at_parenthesis_is_joined(self):
        page = ("A THESIS SUBMITTED IN PARTIAL FULFILLMENT\n"
                "MASTER OF SCIENCE\n"
                "(INFORMATION TECHNOLOGY MANAGEMENT)\n"
                "FACULTY OF GRADUATE STUDIES")
        line = closest_degree_line(page, "MASTER OF SCIENCE(INFORMATION TECHNOLOGY MANAGEMENT)")
        self.assertIn("MASTER OF SCIENCE", line)
        self.assertIn("INFORMATION TECHNOLOGY MANAGEMENT", line)

    def test_degree_split_mid_parenthesis_is_joined(self):
        # วงเล็บเปิดค้างท้ายบรรทัด — เคสที่ตรรกะเดิมพลาด
        page = ("COVER\n"
                "MASTER OF SCIENCE (WELL-BEING AND\n"
                "SUSTAINABILITY)\n"
                "MAHIDOL UNIVERSITY")
        line = closest_degree_line(page, "MASTER OF SCIENCE (WELL-BEING AND SUSTAINABILITY)")
        self.assertIn("WELL-BEING", line)
        self.assertIn("SUSTAINABILITY)", line)

    def test_thai_cover_degree_is_found_and_joined(self):
        # เดิมไม่มีคำบ่งชี้ภาษาไทยเลย เล่มไทยจึงรวมบรรทัดไม่ได้
        page = ("ชื่อเรื่องภาษาไทย\n"
                "ปริญญาศิลปศาสตรมหาบัณฑิต\n"
                "(สังคมศาสตร์สิ่งแวดล้อม)\n"
                "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล")
        line = closest_degree_line(page, "ศิลปศาสตรมหาบัณฑิต(สังคมศาสตร์สิ่งแวดล้อม)")
        self.assertIn("ศิลปศาสตรมหาบัณฑิต", line)
        self.assertIn("สังคมศาสตร์สิ่งแวดล้อม", line)


class TocSectionPageTests(unittest.TestCase):
    """เลขหน้าหัวข้อหลักในสารบัญไม่ตรงหน้าจริง = ส้มทุกกรณี (นโยบายใหม่)

    helper คืนแค่ว่าเป็นกรณีภาคผนวกหลายชุดหรือไม่ ใช้เลือกข้อความอธิบาย ไม่ใช่สี
    """

    APPENDIX_PAGES = {"85", "87", "88", "90"}

    def test_generic_main_section_mismatch_is_not_appendix_alt(self):
        # หัวข้อหลักทั่วไปที่เลขไม่ตรง ไม่ใช่กรณีภาคผนวกหลายชุด → ข้อความ mismatch ปกติ
        for kind in ("references", "biography", "abstract_en", "list_tables"):
            self.assertFalse(
                toc_page_mismatch_is_appendix_alt(kind, "79", self.APPENDIX_PAGES))

    def test_appendix_pointing_at_another_appendix_uses_alt_message(self):
        # สารบัญเขียน "APPENDIX 87" แต่ภาคผนวกชุดแรกอยู่หน้า 85 — 87 เป็นหน้าเริ่ม
        # ของ APPENDIX B ที่มีจริง จึงใช้ข้อความอธิบายแบบภาคผนวกหลายชุด (ยังเป็นเหลือง)
        self.assertTrue(
            toc_page_mismatch_is_appendix_alt("appendix", "87", self.APPENDIX_PAGES))

    def test_appendix_pointing_at_a_page_with_no_appendix_is_generic(self):
        # ชี้ไปหน้าที่ไม่มีภาคผนวกเลย = mismatch ธรรมดา (ไม่ใช่ alt) แต่ก็ยังเป็นเหลือง
        self.assertFalse(
            toc_page_mismatch_is_appendix_alt("appendix", "999", self.APPENDIX_PAGES))

    def test_toc_entry_line_would_match_the_appendix_heading_rule(self):
        # เหตุผลที่ต้องกันไม่ให้สแกนหน้าสารบัญเป็นส่วนท้ายเล่ม: บรรทัดในสารบัญ
        # อย่าง "APPENDIX D 90" เข้าเงื่อนไขหัวบทภาคผนวก (startswith) ได้
        self.assertTrue(any(norm("APPENDIX D 90").startswith(w) for w in N_APPENDIX))


class ChapterScopeByFormatTests(unittest.TestCase):
    """รูปแบบ 1 บังคับชื่อครบ 6 บท, รูปแบบ 2 บังคับเฉพาะบท 1-2"""

    def test_format1_enforces_every_chapter(self):
        self.assertEqual(CANONICAL_ENFORCED_COUNT[1], len(CANONICAL_OPTION_1))

    def test_format2_enforces_only_summary_and_publication(self):
        self.assertEqual(CANONICAL_ENFORCED_COUNT[2], 2)
        self.assertEqual(CANONICAL_OPTION_2[0][1], "SUMMARY")
        self.assertEqual(CANONICAL_OPTION_2[1][1], "PUBLICATION")

    def test_format2_third_chapter_is_optional_and_unnamed(self):
        # บทที่ 3 มีชื่อในทะเบียนไว้อ้างอิง แต่อยู่นอกช่วงที่บังคับ
        self.assertGreater(len(CANONICAL_OPTION_2), CANONICAL_ENFORCED_COUNT[2])

    def test_chapter_titles_are_cross_checked_three_ways(self):
        # ประกาศ ↔ สารบัญ ↔ เนื้อหา ต้องเปิดตรวจครบทั้งสามด้าน
        self.assertTrue(BODY_RULES["check_toc_title_against_body"])
        self.assertTrue(BODY_RULES["check_body_title_against_canonical"])
        self.assertTrue(BODY_RULES["check_toc_chapter_presence"])


class ChapterCountMessageTests(unittest.TestCase):
    """จำนวนบทไม่ตรงประกาศ ต้องบอกว่า "ผิดยังไง" และบอกขั้นตอนขอยกเว้นด้วย

    เจ้าหน้าที่สั่ง (ก.ย. 2569) หลังส่งผลตรวจเล่มจริง 6237391 EGCH/M ที่มี 5 บท:
    ของเดิมเขียนแค่ "ทั้งเล่ม / พบ 5 บท / ประกาศ 2569: รูปแบบดั้งเดิมต้องมี 6 บท"
    ซึ่งถูกแต่นักศึกษาต้องไปนับเอาเองว่าขาดบทไหน ไม่รู้ว่าต้องไปแก้ตรงไหนของเล่ม
    และไม่มีทางรู้ว่าขอคงโครงบทเดิมไว้ได้อย่างไร
    """

    def _row(self, found, canon=None, thai_book=False):
        canon = canon or checker_module.CANONICAL_OPT1
        return (checker_module.chapter_count_found(found, len(canon), len(canon)),
                checker_module.chapter_count_expected(found, canon, thai_book))

    def test_it_says_how_many_chapters_are_short(self):
        found, _expected = self._row(5)
        self.assertEqual(found, "พบ 5 บท น้อยกว่าที่ประกาศกำหนด 1 บท")

    def test_it_says_how_many_chapters_are_extra(self):
        found, _expected = self._row(8)
        self.assertEqual(found, "พบ 8 บท มากกว่าที่ประกาศกำหนด 2 บท")

    def test_it_names_the_chapter_that_is_missing(self):
        """เล่มจริงของเดือน ก.ย. 2569 มี 5 บท จึงขาดบทที่ 6 ตามประกาศ"""
        _found, expected = self._row(5)
        self.assertIn("ยังไม่มีบทที่ 6", expected)
        self.assertIn('"CONCLUSION AND RECOMMENDATIONS"', expected)

    def test_the_missing_chapter_is_named_in_the_language_of_the_book(self):
        """เล่มไทยต้องได้ชื่อบทไทย ไม่ใช่ชื่ออังกฤษที่ไม่มีอยู่ในเล่ม"""
        _found, expected = self._row(5, thai_book=True)
        self.assertIn('"บทสรุปและข้อเสนอแนะ"', expected)

    def test_several_missing_chapters_are_given_as_a_range(self):
        """ขาดหลายบทไม่ไล่ชื่อทีละบท — ไล่ชื่อแล้วประโยคยาวจนอ่านไม่ไหว"""
        _found, expected = self._row(3)
        self.assertIn("ยังไม่มีบทที่ 4-6", expected)

    def test_a_book_with_too_many_chapters_names_none(self):
        """บทเกินไม่มี "บทที่ขาด" ให้บอก — บรรทัดที่พบบอกว่าเกินกี่บทอยู่แล้ว"""
        _found, expected = self._row(8)
        self.assertEqual(expected, "ตามประกาศ รูปแบบดั้งเดิมกำหนดให้มีครบ 6 บท")

    def test_the_sentence_sent_to_students_carries_no_year(self):
        """เจ้าหน้าที่แก้ถ้อยคำมาเอง (ก.ย. 2569) ให้อ้าง "ประกาศ" ลอย ๆ ไม่ต้องมีเลขปี"""
        for found in (3, 5, 8):
            _f, expected = self._row(found)
            self.assertNotIn("2569", expected)
            self.assertIn("ตามประกาศ", expected)

    def test_the_sentence_never_ends_with_the_chapter_name(self):
        """กันไม่ให้ข้อความสรุปเพี้ยนเป็น 'ต้องแก้เป็น "ชื่อบท"'

        ข้อความสรุปดึง "ค่าในเครื่องหมายคำพูดท้ายประโยค" มาเขียนว่าต้องแก้เป็นค่านั้น
        ถ้าประโยคนี้ลงท้ายด้วยชื่อบท นักศึกษาจะอ่านได้ว่า "ให้เปลี่ยนชื่อบท" ทั้งที่
        ปัญหาคือ "บทนั้นยังไม่มีในเล่ม" คนละเรื่องกัน
        """
        for found in (3, 5):
            _f, expected = self._row(found)
            self.assertFalse(expected.rstrip().endswith('"'), expected)
            issue = {"expected": expected, "rule_id": "BODY.OPTION1"}
            self.assertEqual(checker_module._corrected_value(issue), "")

    def test_it_says_both_places_must_be_fixed(self):
        """เจ้าหน้าที่ทัก (ก.ย. 2569) ว่าควรบอกว่าผิดทั้งเนื้อหารายบทและสารบัญ

        บทที่เพิ่มหรือตัดต้องตรงกันทั้งสองที่ แก้ที่เดียวแล้วเล่มขัดกันเองทันที
        (แล้วจะไปโดนกฎ "ชื่อบทในสารบัญไม่ตรงกับเนื้อหา" ต่ออีกรอบ)
        """
        source = inspect.getsource(checker_module.run_check)
        block = source.split("check_body_chapter_count", 1)[1].split("ชื่อบทตามประกาศ", 1)[0]
        self.assertIn('where = "ทั้งเล่ม (สารบัญและเนื้อหา)"', block)
        self.assertEqual(block.count('"ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา"'), 2)
        # ทั้งสองรูปแบบต้องใช้ตำแหน่งเดียวกัน ไม่ใช่รูปแบบเดียวได้ของใหม่
        self.assertEqual(block.count("rep.add(\"RED\", \"body\", where,"), 2)

    def test_the_student_is_told_how_to_ask_to_keep_the_structure(self):
        """ถ้อยคำของเจ้าหน้าที่ต้องติดไปกับข้อนั้นในข้อความที่ส่งนักศึกษา"""
        rep = checker_module.Report()
        rep.add("RED", "body", "ทั้งเล่ม", *self._row(5), "ปรับโครงบทตามประกาศ",
                "BODY.OPTION1", notice=checker_module.CHAPTER_COUNT_NOTICE)
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        summary = checker_module.plain_summary(report)
        self.assertIn("ยังไม่มีบทที่ 6", summary)
        self.assertIn("ส่งผ่านระบบ e-document", summary)
        self.assertIn("https://drive.google.com/drive/folders/", summary)
        self.assertIn("ระบุชื่อบทและจำนวนบทที่ประสงค์จะคงไว้", summary)
        # บรรทัดนี้มีคำว่า "เจ้าหน้าที่" ซึ่งเป็นคำที่ใช้คัดบรรทัดของเจ้าหน้าที่ออกจาก
        # ข้อความที่ส่งนักศึกษา — ถ้าเอาตัวกรองนั้นมาครอบ ถ้อยคำทั้งย่อหน้าจะหายไปเงียบ ๆ
        self.assertIn("กรุณาติดต่อเจ้าหน้าที่หลักสูตร", summary)
        self.assertTrue(checker_module.is_staff_only_line(
            checker_module.CHAPTER_COUNT_NOTICE.split(chr(10))[0]))
        # ต้องไม่กลายเป็นคำสั่งให้เปลี่ยนชื่อบท
        self.assertNotIn("ต้องแก้เป็น", summary)

    def test_a_chapter_title_issue_gets_the_paragraph_too(self):
        """เจ้าของ 17 พ.ย. 2569: ชื่อบทไม่ตรงประกาศ (บทครบ) ก็ขึ้นย่อหน้านี้ ครั้งเดียวท้ายรายการ"""
        rep = checker_module.Report()
        rep.add("RED", "body", "บทที่ 2", 'ชื่อบทในเล่มเขียนว่า "LITERATURE REVIEWS"',
                'ตามประกาศ 2569 ควรเป็น "LITERATURE REVIEW"', "", "BODY.OPTION1")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        summary = checker_module.plain_summary(report, with_closing=False)
        self.assertEqual(summary.count("drive.google.com"), 1)
        self.assertTrue(summary.endswith("\n\n" + checker_module.CHAPTER_COUNT_NOTICE))

    def test_the_notice_never_leaks_into_other_items(self):
        """ควบคุมเชิงลบ — ข้ออื่น (สารบัญกับเนื้อหาไม่ตรงกัน) ไม่ทำให้ย่อหน้านี้ขึ้น"""
        rep = checker_module.Report()
        rep.add("RED", "front_matter", "บทที่ 2", 'ชื่อบทในสารบัญเขียนว่า "LITERATURE REVIEWS"',
                'ต้องตรงกับในเนื้อหา "LITERATURE REVIEW"', "", "FRONT.TOC")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        summary = checker_module.plain_summary(report)
        self.assertNotIn("e-document", summary)
        self.assertNotIn("drive.google.com", summary)

    def test_the_sheet_row_ticks_toc_body_and_other(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ต้องติ้กที่ toc และเนื้อหาพร้อมทั้ง other ด้วย"

        บทที่เพิ่มหรือตัดกระทบทั้งสารบัญและเนื้อหา ส่วน Other คือช่องที่สำนักงานใช้
        ทำสถิติเรื่องที่ไม่ใช่ความผิดของส่วนใดส่วนหนึ่งของเล่ม
        """
        issue = {"location": "ทั้งเล่ม (สารบัญและเนื้อหา)",
                 "found": checker_module.chapter_count_found(5, 6, 6),
                 "expected": checker_module.chapter_count_expected(
                     5, checker_module.CANONICAL_OPT1, False),
                 "rule_id": "BODY.OPTION1"}
        issue["section"] = checker_module.summary_section(issue)
        self.assertEqual(checker_module.sheet_columns_of(issue),
                         {"LoC", "Main Content", "Other"})

    def test_a_chapter_title_issue_does_not_tick_other(self):
        """ควบคุมเชิงลบ — แยกด้วยรหัสกฎไม่ได้ เพราะข้อชื่อบทใช้รหัสเดียวกัน"""
        issue = {"location": "บทที่ 2 ในสารบัญ (หน้า vi) และในเนื้อหา (หน้า 6)",
                 "found": 'ชื่อบทในเล่มเขียนว่า "LITERATURE REVIEWS"',
                 "expected": 'ตามประกาศ 2569 ควรเป็น "LITERATURE REVIEW"',
                 "rule_id": "BODY.OPTION1"}
        issue["section"] = checker_module.summary_section(issue)
        columns = checker_module.sheet_columns_of(issue)
        self.assertNotIn("Other", columns)
        self.assertIn("Main Content", columns)

    def test_the_whole_row_ticks_the_three_columns(self):
        """ตรวจถึงค่าที่ส่งเข้าชีทจริง ไม่ใช่แค่ฟังก์ชันแปลงช่อง"""
        rep = checker_module.Report()
        rep.add("RED", "body", "ทั้งเล่ม (สารบัญและเนื้อหา)", *self._row(5),
                "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION1",
                notice=checker_module.CHAPTER_COUNT_NOTICE)
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        row = checker_module.sheet_row(report, staff=["SIGNATURE_LAYOUT_OK",
                                                      "LATE_FEE_NONE"])
        self.assertEqual({name for name, on in row["flags"].items() if on},
                         {"LoC", "Main Content", "Other"})
        self.assertEqual(row["decision"], "ส่งกลับแก้ไข")

    def test_the_other_column_says_what_it_is_about(self):
        """ช่องข้อความถัดจาก Other ต้องบอกว่าติ๊ก Other ไว้เพราะเรื่องอะไร

        เจ้าหน้าที่สั่ง (ก.ย. 2569) หลังเห็นว่าช่องนั้นยังว่าง — Other ที่ติ๊กลอย ๆ
        ไม่บอกอะไรเลยตอนย้อนมาดูสถิติทีหลัง
        """
        rep = checker_module.Report()
        rep.add("RED", "body", "ทั้งเล่ม (สารบัญและเนื้อหา)", *self._row(5),
                "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION1")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        row = checker_module.sheet_row(report, staff=["SIGNATURE_LAYOUT_OK",
                                                      "LATE_FEE_NONE"])
        self.assertTrue(row["flags"]["Other"])
        self.assertEqual(row["note"], "จำนวนบทไม่ตรงประกาศ")

    def test_a_chapter_title_issue_writes_no_note(self):
        """ควบคุมเชิงลบ — ข้อชื่อบทไม่ได้ติ๊ก Other จึงต้องไม่เขียนข้อความนั้น

        ช่องว่างแปลว่า "ไม่ต้องแตะช่องนั้น" ของเดิมที่เจ้าหน้าที่พิมพ์เองจึงไม่ถูกล้าง
        """
        rep = checker_module.Report()
        rep.add("RED", "body", "บทที่ 2 ในสารบัญ (หน้า vi) และในเนื้อหา (หน้า 6)",
                'ชื่อบทในเล่มเขียนว่า "LITERATURE REVIEWS"',
                'ตามประกาศ 2569 ควรเป็น "LITERATURE REVIEW"', "", "BODY.OPTION1")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        row = checker_module.sheet_row(report, staff=["SIGNATURE_LAYOUT_OK",
                                                      "LATE_FEE_NONE"])
        self.assertFalse(row["flags"]["Other"])
        self.assertEqual(row["note"], "")

    def test_two_reasons_for_other_are_both_written(self):
        """เล่มเดียวติ๊ก Other ได้จากสองเรื่อง ต้องไม่ทิ้งเรื่องที่สองเงียบ ๆ"""
        rep = checker_module.Report()
        rep.add("RED", "front_matter", "ทั้งเล่ม",
                "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ", "ต้องเป็นภาษาอังกฤษ",
                "", "FORM.BOOK_LANGUAGE")
        rep.add("RED", "body", "ทั้งเล่ม (สารบัญและเนื้อหา)", *self._row(5),
                "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION1")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        row = checker_module.sheet_row(report, staff=["SIGNATURE_LAYOUT_OK",
                                                      "LATE_FEE_NONE"])
        self.assertEqual(row["note"], "ภาษาที่เขียนไม่ตรง / จำนวนบทไม่ตรงประกาศ")

    def test_every_new_line_has_an_english_version(self):
        """ด่าน --corpus จับได้เฉพาะเมื่อเล่มทดสอบบังเอิญบทไม่ครบ จึงต้องตรึงไว้ตรงนี้

        เล่มทดสอบทั้งสามเล่มมีบทครบ ข้อความชุดนี้จึงไม่เคยถูกเรียกในด่านนั้นเลย
        """
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        lines = [self._row(5)[0], self._row(5)[1], self._row(3)[1], self._row(8)[1],
                 self._row(5, thai_book=True)[1]]
        lines += checker_module.CHAPTER_COUNT_NOTICE.split(chr(10))
        lines += ["ทั้งเล่ม (สารบัญและเนื้อหา)",
                  "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา"]
        for line in lines:
            problems = i18n.translation_problems(line, i18n.tr_en(line, pairs))
            self.assertEqual(problems, [], (line, problems))
        # ลิงก์ต้องไม่ถูกตัวแปลแตะ ไม่งั้นนักศึกษากดไปผิดที่
        link = [x for x in checker_module.CHAPTER_COUNT_NOTICE.split(chr(10))
                if x.startswith("http")][0]
        self.assertEqual(i18n.tr_en(link, pairs), link)

    def test_the_published_format_gets_the_same_notice(self):
        """รูปแบบตีพิมพ์ก็เป็น "จำนวนบทไม่เป็นไปตามประกาศ" เหมือนกัน"""
        source = inspect.getsource(checker_module.run_check)
        block = source.split("check_body_chapter_count", 1)[1].split("ชื่อบทตามประกาศ", 1)[0]
        self.assertEqual(block.count("notice=CHAPTER_COUNT_NOTICE"), 2)


class SignatureTemplateSentenceTests(unittest.TestCase):
    """หน้าลงนามต้องมีประโยคตายตัวของ template ไม่ใช่แค่ชื่อปริญญาถูก

    เทียบด้วย norm() เหมือนในตัวตรวจจริง (ตัดเว้นวรรค/คอมมา/ตัวพิมพ์)
    """

    # ข้อความจริงที่ดึงได้จากเล่มตัวอย่าง (เล่มทดสอบไทยเล่มที่ 3: หน้าอาจารย์ที่ปรึกษาพิมพ์แบบสั้น
    # หน้ากรรมการสอบพิมพ์แบบเต็ม) — template ทางการเป็นแบบเต็มทั้งสองหน้า แบบสั้นจึงเป็นความผิดของเล่ม
    EN_PAGE = ("was submitted to the Faculty of Graduate Studies, Mahidol University\n"
               "for the degree of Doctor of Philosophy (Tropical Medicine)\n"
               "on 25 June 2026")
    TH_SHORT = ("นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
                "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)")
    TH_FULL = ("ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
               "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)")

    def test_english_template_found_across_line_break(self):
        # template ขึ้นบรรทัดใหม่กลางประโยค — norm() ตัดช่องว่างจึงยังเจอ
        self.assertIn(norm(SIGNATURE_TEMPLATE_EN), norm(self.EN_PAGE))

    def test_english_template_is_case_and_comma_insensitive(self):
        self.assertIn(norm(SIGNATURE_TEMPLATE_EN),
                      norm("WAS SUBMITTED TO THE FACULTY OF GRADUATE STUDIES "
                           "MAHIDOL UNIVERSITY FOR THE DEGREE OF"))

    def test_thai_template_is_the_one_official_sentence(self):
        """template ทางการเขียนทั้งสองหน้าลงนามเป็นแบบเต็ม — ถูกต้องอันเดียว (เจ้าหน้าที่ 2 ต.ค. 2569)"""
        self.assertEqual(SIGNATURE_TEMPLATE_TH,
                         "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร")
        self.assertIn(norm(SIGNATURE_TEMPLATE_TH), norm(self.TH_FULL))
        # แบบสั้นไม่ตรง template — ท่อนที่ขาดไปคือ "ได้รับการพิจารณาให้"
        self.assertNotIn(norm(SIGNATURE_TEMPLATE_TH), norm(self.TH_SHORT))

    def test_the_tail_is_only_a_language_marker(self):
        """ท่อนท้ายไม่ใช่ข้อความที่ถูกต้อง แต่ต้องเป็นท่อนท้ายของประโยคที่ถูกจริง และอยู่ในหน้าไทยทั้งสองแบบ
        (ใช้เป็นสัญญาณภาษาของเล่ม ซึ่งต้องรู้ว่าเป็นเล่มไทยแม้ผู้เขียนตกคำนำ)"""
        self.assertTrue(SIGNATURE_TEMPLATE_TH.endswith(SIGNATURE_TEMPLATE_TH_TAIL))
        self.assertEqual(SIGNATURE_TEMPLATE_TH[:-len(SIGNATURE_TEMPLATE_TH_TAIL)], "ได้รับการพิจารณาให้")
        for page in (self.TH_SHORT, self.TH_FULL):
            self.assertIn(norm(SIGNATURE_TEMPLATE_TH_TAIL), norm(page))

    def test_the_language_signal_reads_both_wordings(self):
        """เล่มไทยที่พิมพ์แบบสั้นยังต้องถูกอ่านว่าเป็นเล่มไทย ไม่ใช่ "บอกไม่ได้" """
        cover = "ปก"
        for page in (self.TH_SHORT, self.TH_FULL):
            signals = checker_module.book_language_signals([cover, page, "", ""], doc_type="")
            self.assertEqual(signals["signature"], "thai", page)

    def test_missing_template_sentence_is_detected(self):
        # เล่มที่มีชื่อปริญญาถูกแต่ตัดประโยค template ออก ต้องไม่ผ่าน
        self.assertNotIn(norm(SIGNATURE_TEMPLATE_EN),
                         norm("Doctor of Philosophy (Tropical Medicine)\non 25 June 2026"))
        self.assertNotIn(norm(SIGNATURE_TEMPLATE_TH),
                         norm("ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)"))


class ThaiSignaturePageHasNoCoverOnlyLine(unittest.TestCase):
    """หน้าลงนามเล่มไทย: ใต้ชื่อหัวข้อห้ามมีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" (2 ต.ค. 2569)

    เจ้าหน้าที่ส่งเล่ม PHIE/M มา: ทั้งสองหน้าลงนามมีบรรทัดนี้คั่นระหว่างชื่อปริญญากับวันที่ "ซึ่งมันไม่ถูก"
    template เรียงเป็น ประโยค -> ปริญญา<ชื่อปริญญา> -> วันที่ (เล่มทดสอบไทยจริงก็ไม่มีบรรทัดนี้) ผู้เขียน
    น่าจะคัดมาจากหน้าปก ซึ่งบรรทัดนี้ถูกต้องตาม template ส่วนช่องล่างซ้ายของตารางลายเซ็น
    (คณบดีบัณฑิตวิทยาลัย) ก็พิมพ์ข้อความนี้ตามกฎอยู่แล้วทุกเล่ม จึงต้องไม่โดนฟ้อง

    ประโยคใต้ชื่อหัวข้อมีที่ถูกต้องอันเดียว = แบบเต็ม "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่ง..." (template ทางการ
    ทั้งสองหน้าลงนาม) ส่วนแบบสั้น "นับเป็นส่วนหนึ่ง..." ไม่ตรง template (เจ้าหน้าที่ 2 ต.ค. 2569: "template
    มันต้องมีที่ถูกต้องอันเดียวสิ")
    """

    DEGREE = "วิทยาศาสตรมหาบัณฑิต (โรคติดเชื้อและวิทยาการระบาดทางการสาธารณสุข)"
    SHORT = "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
    FULL = "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
    LINE = "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"
    DOTS = "…………………………………………………………………………...…………"

    def _page(self, sentence=None, extra=(LINE,), title="ชื่อเรื่องตัวอย่างของวิทยานิพนธ์",
              bottom=True):
        lines = ["ก", "วิทยานิพนธ์", "เรื่อง", title]
        if sentence:
            lines.append(sentence)
        lines.append("ปริญญา" + self.DEGREE)
        lines += list(extra)
        lines += ["วันที่ 18 กันยายน 2569", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์", "อาจารย์ที่ปรึกษาหลัก",
                  self.DOTS, "ชื่อ นามสกุล, ผู้ช่วยศาสตราจารย์ ตัวอย่าง", self.DOTS]
        if bottom:
            # ช่องล่างของตารางลายเซ็นตามที่ดึงได้จากเล่มจริง (PHIE/M หน้า ข): ช่องซ้ายคือคณบดี
            # บัณฑิตวิทยาลัย และบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" ตรงกับข้อความที่ห้ามมี
            # ใต้ชื่อหัวข้อ "ทุกตัวอักษร" — ถ้าค้นทั้งหน้าจะฟ้องหน้าที่ถูกต้องทุกหน้า
            lines += ["คณบดี", "คณบดี", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล",
                      "คณะสาธารณสุขศาสตร์ มหาวิทยาลัยมหิดล"]
        return NEWLINE.join(lines)

    def _report(self, page, thai_book=True, sentence_template=SIGNATURE_TEMPLATE_TH):
        rep = Report()
        checker_module._report_signature_template(
            rep, "หน้าลงนาม 1 (หน้า ก)", page, sentence_template, self.DEGREE, thai_book)
        return rep

    # ------------------------------------------------------------ ตัวหาบรรทัด
    def test_the_extra_line_is_found_on_both_pages(self):
        for sentence in (self.SHORT, self.FULL):
            self.assertEqual(
                checker_module.signature_page_extra_line(self._page(sentence)), self.LINE, sentence)

    def test_a_correct_page_is_quiet(self):
        """ควบคุมเชิงลบ — หน้าที่ถูก (มีช่องล่างซ้ายพิมพ์บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดลตามกฎ)"""
        for sentence in (self.SHORT, self.FULL):
            page = self._page(sentence, extra=())
            self.assertIn(self.LINE, page.splitlines())            # ช่องล่างซ้ายอยู่จริง ตรงทุกตัวอักษร
            self.assertEqual(checker_module.signature_page_extra_line(page), "", sentence)

    def test_only_the_top_of_the_page_is_read(self):
        """ข้อความเดียวกันใต้เส้นประลงนามแรกเป็นของช่องล่างซ้าย ไม่ใช่บรรทัดเกิน"""
        self.assertEqual(
            checker_module.signature_page_extra_line(self._page(self.FULL, extra=(), bottom=True)),
            "")

    def test_a_damaged_text_layer_is_still_recognised(self):
        """ข้อความไทยใน PDF เพี้ยนประจำ — หน้าปกของเล่มนี้เองอ่านได้ว่า "บัณฑติ วทิ ยาลัย" """
        damaged = "บัณฑติ วทิ ยาลัย มหาวทิ ยาลยั มหดิ ล"
        found = checker_module.signature_page_extra_line(
            self._page(self.FULL, extra=(damaged,)))
        self.assertEqual(found, damaged)

    def test_the_line_split_in_two_is_still_found(self):
        found = checker_module.signature_page_extra_line(
            self._page(self.FULL, extra=("บัณฑิตวิทยาลัย", "มหาวิทยาลัยมหิดล")))
        self.assertEqual(found, self.LINE)

    def test_the_line_followed_by_the_date_is_still_found(self):
        found = checker_module.signature_page_extra_line(
            self._page(self.FULL, extra=(self.LINE + " วันที่ 18 กันยายน 2569",)))
        self.assertEqual(found, self.LINE + " วันที่ 18 กันยายน 2569")

    def test_a_title_that_mentions_the_graduate_school_is_not_the_line(self):
        """ควบคุมเชิงลบ — ต้องเป็นบรรทัดของตัวมันเอง ไม่ใช่แค่มีข้อความนี้อยู่ที่ไหนก็ได้"""
        for title in ("การศึกษาในบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล: กรณีศึกษา",
                      "นักศึกษาบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล กับความเครียด"):
            page = self._page(self.FULL, extra=(), title=title)
            self.assertEqual(checker_module.signature_page_extra_line(page), "", title)

    def test_the_real_thai_book_pages_are_quiet(self):
        """ควบคุมเชิงลบ — ข้อความจริงของหน้าลงนามเล่มไทย (เหมือนใน SignatureTemplateSentenceTests) ไม่มีบรรทัดเกิน
        (ประโยคแบบสั้นของหน้าแรกไม่ตรง template เป็นอีกข้อ ตรวจโดย _report_signature_template)"""
        for page in ("นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" + NEWLINE
                     + "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)" + NEWLINE
                     + "วันที่ 11 พฤษภาคม พ.ศ. 2569",
                     "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" + NEWLINE
                     + "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)" + NEWLINE
                     + "วันที่ 11 พฤษภาคม พ.ศ. 2569"):
            self.assertEqual(checker_module.signature_page_extra_line(page), "")

    # ------------------------------------------------------------ การรายงานรายหน้า
    def test_a_page_with_the_extra_line_is_reported_in_red(self):
        rep = self._report(self._page(self.FULL))
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertEqual(rep.zones["ORANGE"], [])
        issue = rep.zones["RED"][0]
        self.assertEqual(issue["location"], "หน้าลงนาม 1 (หน้า ก)")
        self.assertEqual(issue["found"], 'ใต้ชื่อหัวข้อมีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" เกินมา')
        # บอกแค่ให้ตัดออก ไม่อธิบายว่า template ต้องมีอะไร (เจ้าหน้าที่ 2 ต.ค. 2569: "ไอ้ส่วนที่เกินมา
        # แค่บอกให้ตัดออกก็พอ") และไม่ใส่ fix ซ้ำบนการ์ด
        self.assertEqual(issue["expected"], "ตัดบรรทัดนี้ออก")
        self.assertEqual(issue["fix"], "")
        self.assertEqual(issue["rule_id"], "FRONT.APPROVAL")

    def test_the_student_summary_just_says_to_cut_the_line_out(self):
        """ข้อความสรุปที่ส่งนักศึกษา: ตำแหน่ง / สิ่งที่พบ / ตัดออก — ไม่มีคำอธิบายยาวของ template ตามหลัง"""
        rep = self._report(self._page(self.FULL))
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn("1. หน้าลงนาม 1 (หน้า ก)\n"
                      '   ใต้ชื่อหัวข้อมีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" เกินมา\n'
                      "   ตัดบรรทัดนี้ออก", summary)
        for explanation in ("ใช้เฉพาะหน้าปก", "ต้องมีเฉพาะประโยค", "ชื่อปริญญา และวันที่"):
            self.assertNotIn(explanation, summary)

    def test_the_card_is_not_filed_under_the_degree_name(self):
        """ข้อความอธิบายเดิมมีคำว่า "ชื่อปริญญา" ทำให้ classify() จัดการ์ดนี้เป็น "ชื่อปริญญาไม่ตรงข้อมูลอนุมัติ"
        ทั้งที่ชื่อปริญญาตรงทุกตัว ปัญหาคือบรรทัดเกิน — เป็นเรื่องโครงสร้างหน้า"""
        issue = self._report(self._page(self.FULL)).zones["RED"][0]
        self.assertEqual(checker_module.classify(issue), "โครงสร้างเล่ม")

    def test_the_comparison_table_shows_the_page_as_not_matching(self):
        """สถานะในตารางต้องคู่กับการ์ดแดง (ไม่ใช่ "ตรง" ทั้งที่มีการ์ดฟ้อง)"""
        rep = self._report(self._page(self.FULL))
        rows = [c for g in rep.verification if g["topic"] == "ข้อความ template ใต้ชื่อหัวข้อ"
                for c in g["checks"]]
        self.assertEqual([(c["status"], c["detail"]) for c in rows],
                         [("fail", 'มีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"')])

    # ประโยคที่ถูกต้องมีอันเดียว (เจ้าหน้าที่ 2 ต.ค. 2569: "template มันต้องมีที่ถูกต้องอันเดียวสิ" และให้เช็คกับ
    # เอกสาร: template ทางการเล่มไทยเขียนแบบเต็มทั้งสองหน้าลงนาม)
    WANTED = '"ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"'

    def test_a_correct_page_still_passes_as_before(self):
        rep = self._report(self._page(self.FULL, extra=()))
        self.assertEqual(rep.zones["RED"], [])
        rows = [c["status"] for g in rep.verification for c in g["checks"]]
        self.assertEqual(rows, ["pass"])

    def test_a_missing_sentence_and_the_extra_line_are_two_findings(self):
        """หน้าลงนาม 2 ของเล่มจริง: ประโยคหายไปด้วย — สองเรื่องแก้คนละอย่าง ต้องฟ้องแยกกัน"""
        rep = self._report(self._page(sentence=None))
        self.assertEqual(
            [i["found"] for i in rep.zones["RED"]],
            ["ไม่พบข้อความ template ใต้ชื่อหัวข้อ",
             'ใต้ชื่อหัวข้อมีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" เกินมา'])
        # ตารางมีแถวเดียวต่อหน้า และต้องบอกทั้งสองเรื่อง (เจ้าหน้าที่ท้วง 2 ต.ค. 2569: หน้า ข ในตารางเทียบ
        # ขึ้นแค่ "ไม่พบข้อความ template" ทั้งที่มีบรรทัดเกินด้วย)
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual([(c["status"], c["detail"]) for c in rows],
                         [("fail", 'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED
                                   + ' และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"')])

    def test_the_table_row_says_which_text_was_not_found(self):
        """เจ้าหน้าที่ถาม (2 ต.ค. 2569): "ไม่พบข้อความ template ไม่พบข้อความอะไร บอกด้วย"

        การ์ดแดงมีบรรทัด "ควรเป็น" บอกอยู่แล้ว แต่แถวในตารางเทียบไม่มีบรรทัดนั้น จึงต้องบอกในแถวเอง"""
        rep = self._report(self._page(sentence=None, extra=()))
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual([(c["status"], c["detail"]) for c in rows],
                         [("fail", 'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED)])
        # ข้อความที่บอกต้องเป็นตัวเดียวกับที่การ์ดบอกว่า "ต้องเป็น" ไม่ใช่คนละข้อความ
        self.assertEqual(rep.zones["RED"][0]["expected"], "ต้องเป็น " + self.WANTED)

    def test_the_short_wording_is_not_the_template(self):
        """แบบสั้น ("นับเป็นส่วนหนึ่ง...") ไม่ตรง template — แดง และบอกว่าขาดอะไร ไม่ใช่ "ไม่พบข้อความ template"
        เพราะประโยคอยู่บนหน้าครบ แค่ตกคำนำ "ได้รับการพิจารณาให้" (เล่มทดสอบไทยเล่มที่ 3 หน้า ก เป็นแบบนี้)"""
        rep = self._report(self._page(self.SHORT, extra=()))
        self.assertEqual(len(rep.zones["RED"]), 1)
        issue = rep.zones["RED"][0]
        self.assertEqual(issue["found"],
                         'ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" '
                         'ขาด "ได้รับการพิจารณาให้"')
        self.assertEqual(issue["expected"], "ต้องเป็น " + self.WANTED)
        self.assertEqual(issue["rule_id"], "FRONT.APPROVAL")
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual([(c["status"], c["detail"]) for c in rows],
                         [("fail", "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร")])

    def test_the_short_wording_and_the_extra_line_are_two_findings(self):
        rep = self._report(self._page(self.SHORT))
        self.assertEqual(len(rep.zones["RED"]), 2)
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual(rows[0]["detail"],
                         'นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร '
                         'และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"')

    def test_a_title_next_to_the_short_sentence_is_not_mixed_in(self):
        """เล่มทดสอบ 3: ชื่อเรื่องลงท้าย "การพัฒนาปิโตรเลียม" ติดกับประโยคแบบสั้น — ข้อความที่บอกต้องยกเฉพาะ
        ประโยคที่พิมพ์จริง ไม่ปนท้ายชื่อเรื่อง (หน้าต่างยาวเท่าประโยคเต็มเคยคร่อมเข้าไป ได้ข้อความขาด/เกิน
        ปนกันว่า 'ขาด "ได้รับ" และ ต่างที่ "พัฒน" ต้องเป็น "พิจ" และ มี "ปิโต" เกินมา ...')"""
        rep = self._report(self._page(self.SHORT, extra=(), title="การพัฒนาปิโตรเลียม"))
        self.assertEqual([i["found"] for i in rep.zones["RED"]],
                         ['ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" '
                          'ขาด "ได้รับการพิจารณาให้"'])

    def test_a_typo_in_the_short_sentence_is_still_quoted(self):
        """ทั้งคำนำตกและท่อนท้ายผิดอีก (ตก "ษ") — ยกท่อนที่พิมพ์จริงมาบอก ไม่ใช่ "ไม่พบข้อความ template"
        เพราะมีข้อความอยู่บนหน้า"""
        printed = "นับเป็นส่วนหนึ่งของการศึกาตามหลักสูตร"
        rep = self._report(self._page(printed, extra=()))
        self.assertEqual([i["found"] for i in rep.zones["RED"]],
                         ['ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "' + printed + '" '
                          'ขาด "ได้รับการพิจารณาให้" และ ขาด "ษ"'])

    def test_the_official_one_line_form_passes_and_its_short_form_does_not(self):
        """template ทางการพิมพ์ประโยคต่อด้วยชื่อปริญญาในย่อหน้าเดียว ("...ตามหลักสูตรปริญญา<ชื่อปริญญา>")
        ต่างจากเล่มที่ตัดเป็นสองบรรทัด — ต้องผ่านเหมือนกัน ส่วนแบบสั้นในรูปเดียวกันยังไม่ตรง"""
        def one_line(sentence):
            return NEWLINE.join(["ก", "วิทยานิพนธ์", "เรื่อง", "ชื่อเรื่องตัวอย่างของวิทยานิพนธ์",
                                 sentence + "ปริญญา" + self.DEGREE, "วันที่ 18 กันยายน 2569",
                                 "คณะกรรมการที่ปรึกษาวิทยานิพนธ์", self.DOTS])
        self.assertEqual(self._report(one_line(self.FULL)).zones["RED"], [])
        short = self._report(one_line(self.SHORT)).zones["RED"]
        self.assertEqual([i["expected"] for i in short], ["ต้องเป็น " + self.WANTED])

    def test_the_summary_tells_the_one_correct_sentence(self):
        """ข้อความสรุปที่ส่งให้นักศึกษาบอกประโยคเดียว ไม่มี "หรือ" ให้เลือก"""
        for sentence in (None, self.SHORT):
            rep = self._report(self._page(sentence, extra=()))
            summary = checker_module.plain_summary(checker_module.check_result(rep))
            self.assertIn("ต้องแก้เป็น " + self.WANTED, summary, sentence)
            self.assertNotIn("อย่างใดอย่างหนึ่ง", summary, sentence)
            self.assertNotIn(self.WANTED + " หรือ", summary, sentence)

    def test_a_misspelt_sentence_quotes_the_whole_printed_sentence(self):
        """ผิดคำเดียว (ตก "นับ") — ยกประโยคที่พิมพ์จริงทั้งประโยคมาให้ดู ไม่ใช่เฉพาะท่อนท้าย และบอกประโยคที่ถูกอันเดียว"""
        printed = "ได้รับการพิจารณาให้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
        rep = self._report(self._page(printed, extra=()))
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertEqual(rep.zones["RED"][0]["found"],
                         'ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "' + printed + '" ขาด "นับ"')
        self.assertEqual(rep.zones["RED"][0]["expected"], "ต้องเป็น " + self.WANTED)

    def test_an_english_book_is_told_the_english_sentence(self):
        rep = self._report(self._page(sentence=None, extra=()), thai_book=False,
                           sentence_template=SIGNATURE_TEMPLATE_EN)
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual(rows[0]["detail"],
                         'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: "' + SIGNATURE_TEMPLATE_EN + '"')
        self.assertEqual(rep.zones["RED"][0]["expected"], 'ต้องเป็น "' + SIGNATURE_TEMPLATE_EN + '"')

    def test_a_misspelt_sentence_and_the_extra_line_share_one_table_row(self):
        """ประโยคมีแต่ผิดคำ (ตก "นับ") แล้วมีบรรทัดเกินด้วย — แถวในตารางยกประโยคที่พิมพ์จริงมาแล้วต่อด้วย
        เรื่องบรรทัดเกิน ส่วนการ์ดแดงยังแยกเป็นสองข้อ"""
        printed = "ได้รับการพิจารณาให้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
        rep = self._report(self._page(printed))
        self.assertEqual(len(rep.zones["RED"]), 2)
        rows = [c for g in rep.verification for c in g["checks"]]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "fail")
        # แถวยกประโยคที่พิมพ์จริง (ตก "นับ") แล้วต่อด้วยเรื่องบรรทัดเกิน
        self.assertEqual(rows[0]["detail"],
                         printed + ' และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"')

    def test_english_books_are_not_checked_for_it(self):
        """template อังกฤษมี "Faculty of Graduate Studies, Mahidol University" ในประโยคเองโดยชอบ"""
        rep = self._report(self._page(self.FULL), thai_book=False,
                           sentence_template=SIGNATURE_TEMPLATE_EN)
        self.assertEqual([i["found"] for i in rep.zones["RED"]],
                         ["ไม่พบข้อความ template ใต้ชื่อหัวข้อ"])         # ฟ้องแค่ประโยคอังกฤษที่ไม่มี
        self.assertNotIn("เกินมา", " ".join(i["found"] for i in rep.zones["RED"]))

    def test_the_sentence_check_keeps_its_old_behaviour(self):
        """ย้ายโค้ดมาเป็นฟังก์ชัน ห้ามเปลี่ยนตรรกะเดิม — ประโยคผิดคำเดียวยังบอกว่าขาดคำไหน"""
        page = self._page("ได้รับการพิจารณาให้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", extra=())
        rep = self._report(page)
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertIn('ขาด "นับ"', rep.zones["RED"][0]["found"])

    def test_it_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for text in ('ใต้ชื่อหัวข้อมีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" เกินมา',
                     "ตัดบรรทัดนี้ออก",
                     'มีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"',
                     # แถวในตาราง ข้อ "ควรเป็น" และแถวที่มีบรรทัดเกินด้วย (ประโยคที่ถูกมีอันเดียว)
                     'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED,
                     'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED
                     + ' และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"',
                     "ต้องเป็น " + self.WANTED,
                     # หน้าที่พิมพ์แบบสั้น: ประโยคที่พิมพ์จริง + ท่อนที่ขาด
                     'ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" '
                     'ขาด "ได้รับการพิจารณาให้"',
                     # เล่มอังกฤษมีประโยคเดียวเหมือนกัน
                     'ไม่พบข้อความ template ใต้ชื่อหัวข้อ: "' + SIGNATURE_TEMPLATE_EN + '"',
                     'ต้องเป็น "' + SIGNATURE_TEMPLATE_EN + '"'):
            problems = i18n.translation_problems(text, i18n.tr_en(text, pairs))
            self.assertEqual(problems, [], (text, problems))

    def test_the_card_texts_translate_to_one_english_sentence_each(self):
        """ข้อความอังกฤษต้องเป็นประโยคเดียวตรงตัว ไม่ทิ้งคำไทยค้างกลางประโยค และไม่มี "either ... or" """
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en('ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED, pairs),
                         'The template wording below the title was not found: ' + self.WANTED)
        self.assertEqual(i18n.tr_en("ต้องเป็น " + self.WANTED, pairs), "Must be " + self.WANTED)
        self.assertEqual(i18n.tr_en("ตัดบรรทัดนี้ออก", pairs), "Remove this line")
        self.assertEqual(
            i18n.tr_en('ไม่พบข้อความ template ใต้ชื่อหัวข้อ: ' + self.WANTED
                       + ' และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"', pairs),
            'The template wording below the title was not found: ' + self.WANTED
            + ', and an extra line: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"')

    def test_the_extra_line_suffix_translates_after_book_text(self):
        """แถวของประโยคผิดคำ: ท่อนที่ยกจากเล่มคงเป็นไทย (เป็นข้อความของเล่ม) แต่ส่วนต่อท้ายที่ระบบเขียน
        ต้องแปล ไม่ใช่ค้างคำว่า "และ" เป็นไทยกลางประโยคอังกฤษ"""
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        en = i18n.tr_en('เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร '
                        'และมีบรรทัดเกิน: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"', pairs)
        self.assertTrue(en.endswith(', and an extra line: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"'), en)
        self.assertNotIn("และมีบรรทัดเกิน", en)

    def test_run_check_hands_every_signature_page_to_the_function(self):
        """ล็อกการต่อสาย ไม่ใช่ล็อกแค่ตัวฟังก์ชัน"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("_report_signature_template(", source)
        self.assertIn("sig_template, sig_degree, thai_book)", source)
        function = inspect.getsource(checker_module._report_signature_template)
        self.assertIn("signature_page_extra_line(page_text) if thai_book else", function)


class MultiLineTitleTests(unittest.TestCase):
    """ชื่อเรื่องบนหน้าลงนามที่ตัดขึ้นหลายบรรทัด ต้องดึงมาครบ ไม่ฟ้อง "ขาด" ผิด ๆ"""

    SIG_PAGE = (
        "Thematic paper\nentitled\n"
        "An evaluation of officer identification card issuance and management system using\n"
        "ISO/IEC 25010 software quality model\n"
        "was submitted to the Faculty of Graduate Studies, Mahidol University for the\n"
        "degree of Master of Science (Biomedical and Health Informatics)\non 26 June 2026"
    )
    APPROVED = ("AN EVALUATION OF OFFICER IDENTIFICATION CARD ISSUANCE AND MANAGEMENT "
                "SYSTEM USING ISO/IEC 25010 SOFTWARE QUALITY MODEL")

    def test_wrapped_title_is_extracted_in_full(self):
        found = closest_text_line(self.SIG_PAGE, self.APPROVED)
        self.assertIn("system using", found)
        self.assertIn("ISO/IEC 25010 software quality model", found)

    def test_wrapped_title_reported_as_not_matching_system_not_missing(self):
        # เล่มใช้ Sentence case, อนุมัติเป็นตัวใหญ่ — บอกกลาง ๆ ว่า "ไม่ตรงกับข้อมูลในระบบ"
        # ไม่ใช่ "ตัวพิมพ์เล็ก-ใหญ่ไม่ตรง" และต้องไม่ฟ้องว่าข้อความหาย
        compared = compare_reference_text(self.SIG_PAGE, self.APPROVED, "title")
        self.assertEqual(compared["status"], "case")
        detail = title_mismatch_detail("ชื่อเรื่อง", compared, self.APPROVED)
        self.assertIn("ไม่ตรงกับข้อมูลในระบบ", detail)
        self.assertNotIn("ตัวพิมพ์เล็ก-ใหญ่", detail)
        self.assertNotIn("ขาด", detail)
        self.assertIn("ISO/IEC 25010", compared["actual"])

    def test_exact_full_title_still_matches(self):
        page = "entitled\n" + self.APPROVED + "\nwas submitted"
        compared = compare_reference_text(page, self.APPROVED, "title")
        self.assertEqual(compared["status"], "exact")


class ReferenceHeadingTests(unittest.TestCase):
    """สารบัญส่วนอ้างอิงต้องเลือกคำเดียว และตรงกับหัวข้อในหน้าจริง"""

    def test_single_term_recognized(self):
        self.assertEqual(reference_terms("REFERENCES ............ 118"), ["REFERENCES"])
        self.assertEqual(reference_terms("BIBLIOGRAPHY 118"), ["BIBLIOGRAPHY"])
        self.assertEqual(reference_terms("บรรณานุกรม ๑๑๘"), ["บรรณานุกรม"])
        # REFERENCE (เอกพจน์) นับเป็น REFERENCES กลุ่มเดียวกัน
        self.assertEqual(reference_terms("REFERENCE 5"), ["REFERENCES"])

    def test_multiple_terms_flagged(self):
        self.assertEqual(len(reference_terms("REFERENCES/BIBLIOGRAPHY 118")), 2)

    def test_toc_term_vs_page_term_mismatch_detectable(self):
        # สารบัญใช้ BIBLIOGRAPHY แต่หน้าจริงใช้ REFERENCES = ไม่ตรงกัน
        toc = reference_terms("BIBLIOGRAPHY 118")
        page = reference_terms("REFERENCES")
        self.assertNotEqual(set(toc), set(page))


class SignatureCommitteeTests(unittest.TestCase):
    """อ่านตารางลายเซ็นตามกริดตายตัว: กรรมการเติมขวาบน→ล่าง(1–5) แล้วซ้ายล่าง→บน(6–9)"""

    class _Page:
        def __init__(self, height, width, words):
            self.height = height
            self.width = width
            self._words = words

        def extract_words(self, *a, **k):
            return self._words

    def _dot_then_names(self, rows):
        """สร้าง words: แต่ละ row = เส้นประ + ชื่อ [+ คุณวุฒิ] (left, right[, qleft, qright])"""
        words = []
        top = 100
        for row in rows:
            left, right = row[0], row[1]
            qleft = row[2] if len(row) > 2 else None
            qright = row[3] if len(row) > 3 else None
            words.append({"text": "………………", "top": top, "x0": 60})
            words.append({"text": "………………", "top": top, "x0": 320})
            for tok in left.split():
                words.append({"text": tok, "top": top + 13, "x0": 60})
            for tok in right.split():
                words.append({"text": tok, "top": top + 13, "x0": 320})
            if qleft is not None or qright is not None:
                for tok in (qleft or "").split():
                    words.append({"text": tok, "top": top + 26, "x0": 60})
                for tok in (qright or "").split():
                    words.append({"text": tok, "top": top + 26, "x0": 320})
            top += 60
        return words

    def test_grid_maps_right_then_left(self):
        rows = [
            ("Candidate,", "Prof. A One,"),                 # r2: student | member1
            ("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", "Prof. B Two,"),   # r3: (m9 placeholder) | member2
            ("Academic rank First Name Last name,", "Prof. C Three,"),  # r4 | member3
            ("Academic rank First Name Last name,", "Academic rank First Name Last name,"),  # r5
            ("Academic rank First Name Last name,", "Academic rank First Name Last name,"),  # r6
            ("Dean", "Program Director"),                     # r7: dean | director
        ]
        page = self._Page(842, 595, self._dot_then_names(rows))
        members, quals, bottom, _raw = signature_committee_slots(page)
        self.assertEqual(members.get(1), "A One")
        self.assertEqual(members.get(2), "B Two")
        self.assertEqual(members.get(3), "C Three")
        self.assertIsNone(members.get(4))       # ช่องว่าง/placeholder
        self.assertIsNone(members.get(9))       # placeholder ซ้าย
        self.assertIn("Program Director", bottom)

    def test_last_dotted_row_is_never_a_member(self):
        # แถวเส้นประสุดท้าย = ช่องสถาบัน แม้จะอ่านเส้นประเจอไม่ครบ 6 แถวก็ต้องไม่ถูกนับ
        rows = [
            ("Candidate,", "A One,"),
            ("B Nine,", "B Two,"),
            ("ศาสตราจารย์ ฉัตรเฉลิม อิศรางกูร ณ อยุธยา,", "พรรณชฎา ศิริวรรณบุศย์,"),  # แถวคณบดี
        ]
        page = self._Page(842, 595, self._dot_then_names(rows))
        members, _quals, bottom, _raw = signature_committee_slots(page)
        self.assertEqual(members.get(1), "A One")
        self.assertEqual(members.get(2), "B Two")
        found = [v for v in members.values() if v]
        self.assertNotIn("ฉัตรเฉลิม อิศรางกูร ณ อยุธยา", found)
        self.assertNotIn("พรรณชฎา ศิริวรรณบุศย์", found)

    def test_white_filled_text_is_not_read_as_a_member(self):
        # เล่มจริงพบชั้นข้อความเก่าถมขาวทับกัน ถ้าอ่านรวมจะได้ชื่อกรรมการซ้ำ/ผิดช่อง
        words = self._dot_then_names([
            ("Candidate,", "A One,"),
            ("", "B Two,"),
            ("Dean", "Program Director"),
        ])
        for w in words:
            w.setdefault("non_stroking_color", (0, 0, 0))
        words += [{"text": "Ghost", "top": 173, "x0": 60, "non_stroking_color": (1, 1, 1)},
                  {"text": "Member,", "top": 173, "x0": 90, "non_stroking_color": (1, 1, 1)}]
        page = self._Page(842, 595, words)
        members, _quals, _bottom, _raw = signature_committee_slots(page)
        self.assertNotIn("Ghost Member", [v for v in members.values() if v])

    def test_qualification_presence_detected_per_member(self):
        rows = [
            ("Candidate,", "A One,", "", "Ph.D."),                 # m1 มีคุณวุฒิ
            ("Academic rank First Name Last name,", "B Two,", "", "Degree (Subject)"),  # m2 placeholder=ไม่มี
            ("Academic rank First Name Last name,", "C Three,"),   # m3 ไม่มีบรรทัดคุณวุฒิ
            ("Dean", "Program Director"),
        ]
        page = self._Page(842, 595, self._dot_then_names(rows))
        members, quals, bottom, _raw = signature_committee_slots(page)
        self.assertEqual(members.get(1), "A One")   # ชื่อกรรมการคนที่ 1
        self.assertTrue(quals.get(1))               # m1 มีคุณวุฒิ
        self.assertFalse(quals.get(2))              # m2 เป็น placeholder = ไม่มี
        self.assertFalse(quals.get(3))              # m3 ไม่มีบรรทัดคุณวุฒิ

    def test_page_kind_detection(self):
        self.assertEqual(_committee_page_kind("Thesis Advisory Committees\nMajor Advisor"), "advisory")
        self.assertEqual(_committee_page_kind("Thesis Examination Committees\nChair"), "exam")
        self.assertEqual(_committee_page_kind("คณะกรรมการสอบวิทยานิพนธ์"), "exam")

    def test_degree_subject_extracted(self):
        self.assertEqual(_degree_subject("Doctor of Philosophy (Tropical Medicine)"), "Tropical Medicine")
        self.assertEqual(_degree_subject("ปรัชญาดุษฎีบัณฑิต (อายุรศาสตร์เขตร้อน)"), "อายุรศาสตร์เขตร้อน")
        self.assertEqual(_degree_subject("No Parens Here"), "")


class AbstractTitleDotLeader(unittest.TestCase):
    """เส้นประ "………" ใต้ชื่อเรื่องบนหน้าบทคัดย่อ (เล่มจริง ต.ค. 2569) ต้องถูกฟ้องเอง
    และต้องไม่ทำให้ระบบหาบรรทัด "ส.ม." ไม่เจอ"""

    DOTS = "…………………………………………………………………………………………"
    STUDENT = {"text": "วิภาวี อภิรัตนาชัย 6836119 PHMP/ M", "x0": 70.9, "bold_ratio": 0.0}
    TITLE = {"text": "พฤติกรรมการดูแลสุขภาพช่องปาก", "x0": 70.9, "bold_ratio": 0.0}

    def _reds(self, *title_lines):
        rep = Report()
        _report_abstract_title_dots(rep, list(title_lines) + [self.STUDENT],
                                    "บทคัดย่อไทย (หน้า ง)")
        return [i["found"] for i in rep.zones["RED"]]

    def test_dotted_line_under_title_is_red(self):
        found = self._reds(self.TITLE, {"text": self.DOTS, "x0": 70.9, "bold_ratio": 0.0})
        self.assertEqual(len(found), 1)
        self.assertIn("เส้นประ", found[0])

    def test_clean_title_passes(self):
        self.assertEqual(self._reds(self.TITLE), [])

    def test_abstract_page_ignores_dots_everywhere(self):
        page = f"ง\nพฤติกรรมการดูแลสุขภาพช่องปาก\n{self.DOTS}\nวิภาวี อภิรัตนาชัย 6836119 PHMP/ M\nส.ม.\n"
        self.assertIn("ส.ม.", degree_line_search_text(page, abstract=True))
        self.assertEqual(compare_reference_text(page, "ส.ม.", "degree", degree_line=True,
                                                abstract=True)["status"], "exact")

    def test_abstract_page_still_stops_at_committee_heading(self):
        page = "ง\nส.ม.\nคณะกรรมการที่ปรึกษาสารนิพนธ์: ก, ปร.ด.\n"
        self.assertNotIn("ปร.ด.", degree_line_search_text(page, abstract=True))

    def test_signature_pages_still_stop_at_dots(self):
        page = "ง\nส.ม.\n" + self.DOTS + "\nPh.D.\n"
        self.assertNotIn("Ph.D.", degree_line_search_text(page))


class AbstractTitleMustBeLeftAligned(unittest.TestCase):
    """ชื่อเรื่องบนหน้าบทคัดย่อต้องชิดซ้าย ไม่ใช่กึ่งกลาง/ชิดขวา

    ระบบตรวจ PDF จึงไม่มีค่า "การจัดย่อหน้า" ให้อ่าน ต้องเทียบขอบซ้ายของบรรทัด
    ชื่อเรื่องกับขอบซ้ายของเนื้อความในหน้าเดียวกัน (พิกัดจริงจากเล่มที่ 9)
    """

    BODY = {"text": "B" * 90, "x0": 70.9, "bold_ratio": 0.0}
    STUDENT = {"text": "CHRISTI KUSUMA WARDANI 6238285 SHHS/D", "x0": 70.9,
               "bold_ratio": 0.0}

    def _run(self, *title_lines):
        rep = Report()
        lines = list(title_lines) + [self.STUDENT, self.BODY]
        _report_abstract_title_format(rep, lines, "บทคัดย่อ (หน้า iv)")
        return [i["found"] for i in rep.zones["ORANGE"]]

    def test_left_aligned_title_passes(self):
        self.assertEqual(
            self._run({"text": "WOMEN'S AUTONOMY IN THE PROCESS OF SEEKING CARE FOR",
                       "x0": 70.9, "bold_ratio": 0.0},
                      {"text": "OBSTETRIC COMPLICATIONS", "x0": 70.9,
                       "bold_ratio": 0.0}),
            [])

    def test_centred_line_is_reported(self):
        found = self._run(
            {"text": "WOMEN'S AUTONOMY IN THE PROCESS OF SEEKING CARE FOR",
             "x0": 75.5, "bold_ratio": 1.0},
            {"text": "OBSTETRIC COMPLICATIONS", "x0": 194.4, "bold_ratio": 1.0})
        self.assertEqual(len(found), 1)
        # บอกแค่ว่าไม่ชิดซ้าย ไม่ยกบรรทัดชื่อเรื่องมา (เจ้าหน้าที่สั่ง ก.ย. 2569)
        self.assertEqual(found[0], "ชื่อเรื่องบนหน้าบทคัดย่อไม่ได้จัดชิดซ้าย")
        self.assertNotIn("ตัวหนา", found[0])      # ตัวหนามีกฎเหลืองของตัวเองแล้ว

    def test_running_head_is_not_mistaken_for_the_title(self):
        """เล่มที่ 4 มีหัวกระดาษ "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ..." เหนือชื่อเรื่อง"""
        self.assertEqual(
            self._run({"text": "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล วิทยานิพนธ์ / ง",
                       "x0": 300.0, "bold_ratio": 0.0},
                      {"text": "ชื่อเรื่องภาษาไทยของวิทยานิพนธ์เล่มนี้", "x0": 70.9,
                       "bold_ratio": 0.0}),
            [])

    def test_page_without_a_student_line_is_skipped(self):
        rep = Report()
        _report_abstract_title_format(rep, [self.BODY], "บทคัดย่อ (หน้า iv)")
        self.assertEqual(rep.zones["ORANGE"], [])


class SummaryGroupsByWhereToFixIt(unittest.TestCase):
    """ข้อของหน้าลงนามต้องอยู่หมวด "หน้าลงนาม" ไม่ใช่ "อื่น ๆ"

    ระบบตั้งชื่อตำแหน่งตามบทบาทของหน้า (หน้าอาจารย์ที่ปรึกษา / หน้ากรรมการสอบ)
    ไม่ได้เขียนคำว่า "หน้าลงนาม" ตรง ๆ เสมอ เจ้าหน้าที่จึงเห็นข้อของหน้าลงนาม
    ไปโผล่ใต้หัวข้อ "อื่น ๆ" ทั้งที่ต้องไปแก้ที่หน้าลงนามเหมือนกัน
    """

    def _sec(self, loc):
        return summary_section({"location": loc, "part": "front_matter"})

    def test_signature_pages_are_grouped_together(self):
        for loc in ("หน้าลงนาม 1 (หน้า i)",
                    "หน้าอาจารย์ที่ปรึกษา (หน้า i)",
                    "หน้ากรรมการสอบ (หน้า ii)",
                    "หน้าอาจารย์ที่ปรึกษา — ประธานหลักสูตร (หน้า ก)",
                    "หน้ากรรมการสอบ — คณบดีคณะ (หน้า ข)",
                    "ข้อความ template หน้าลงนาม"):
            self.assertEqual(self._sec(loc), "หน้าลงนาม", loc)

    def test_abstract_committee_stays_under_the_abstract(self):
        """"คณะกรรมการที่ปรึกษา" บนหน้าบทคัดย่อ ต้องไม่ถูกดึงไปหมวดหน้าลงนาม"""
        self.assertEqual(self._sec("บทคัดย่อ (หน้า ง) — คณะกรรมการที่ปรึกษา"), "บทคัดย่อ")

    def test_other_sections_are_unchanged(self):
        self.assertEqual(self._sec("หน้าปก"), "หน้าปก")
        self.assertEqual(self._sec("สารบัญ (หน้า ช)"), "สารบัญ")
        self.assertEqual(self._sec("บทที่ 3 (หน้า 45)"), "เนื้อหา (บท)")

    def test_chapter_structure_belongs_to_the_body(self):
        """"โครงบท" (เล่มใช้รูปแบบไม่ตรงที่อนุมัติ) เคยตกไปอยู่ "อื่น ๆ" """
        self.assertEqual(summary_section({"location": "โครงบท", "part": "body"}),
                         "เนื้อหา (บท)")

    def test_location_without_a_named_section_falls_back_to_the_part(self):
        """ตำแหน่งที่ไม่ได้เอ่ยชื่อส่วนไหน ยังรู้จาก part ว่าอยู่ช่วงไหนของเล่ม"""
        self.assertEqual(summary_section({"location": "ทั้งเล่ม", "part": "end_matter"}),
                         "เนื้อหา (บท)")   # "ทั้งเล่ม" อยู่ในรายการคำของหมวดเนื้อหา
        self.assertEqual(summary_section({"location": "", "part": "end_matter"}),
                         "ส่วนท้ายเล่ม")
        self.assertEqual(summary_section({"location": "ส่วนนำ", "part": "front_matter"}),
                         "ส่วนนำ")

    def test_bare_arabic_page_is_body_content(self):
        """หน้าว่างที่อ่านไม่ออก ตำแหน่งมีแค่ "หน้า 40" — เลขอารบิกแปลว่าอยู่ในเนื้อหา"""
        self.assertEqual(summary_section({"location": "หน้า 40", "part": "-"}),
                         "เนื้อหา (บท)")
        self.assertEqual(summary_section({"location": "ไฟล์แนบ.zip", "part": "-"}), "อื่น ๆ")


class IssuesAreOrderedTheWayStaffReadTheBook(unittest.TestCase):
    """ข้อในรายงานต้องเรียงตามส่วนประกอบของเล่ม แล้วตามเลขหน้าในส่วนนั้น

    เจ้าหน้าที่ไล่แก้เล่มจากหน้าแรกไปหน้าสุดท้าย ถ้าข้อสลับไปมาต้องเปิดกลับไปกลับมา
    """

    def _order(self, locations):
        items = [{"location": loc, "part": "front_matter"} for loc in locations]
        return [it["location"] for it in sorted(items, key=issue_sort_key)]

    def test_sections_come_in_book_order(self):
        self.assertEqual(
            self._order(["บทที่ 3 (หน้า 45)", "สารบัญ (หน้า ฉ)", "หน้าปก",
                         "หน้าลงนามหน้า 1 (หน้า ก)", "บทคัดย่อ (หน้า ง)"]),
            ["หน้าปก", "หน้าลงนามหน้า 1 (หน้า ก)", "บทคัดย่อ (หน้า ง)",
             "สารบัญ (หน้า ฉ)", "บทที่ 3 (หน้า 45)"])

    def test_pages_inside_a_section_run_ascending(self):
        self.assertEqual(
            self._order(["บทที่ 6 (หน้า 88)", "บทที่ 3 (หน้า 45)", "บทที่ 10 (หน้า 120)"]),
            ["บทที่ 3 (หน้า 45)", "บทที่ 6 (หน้า 88)", "บทที่ 10 (หน้า 120)"])

    def test_thai_front_pages_sort_by_alphabet_not_by_code_point(self):
        self.assertEqual(self._order(["บทคัดย่อ (หน้า ฉ)", "บทคัดย่อ (หน้า ง)"]),
                         ["บทคัดย่อ (หน้า ง)", "บทคัดย่อ (หน้า ฉ)"])

    def test_page_in_a_compound_word_is_not_read_as_the_page_number(self):
        """"หน้าลงนามหน้า 1 (หน้า ค)" ต้องอ่านได้ ค ไม่ใช่ 1 (เลขอารบิก = เนื้อหา)"""
        self.assertEqual(
            self._order(["หน้าลงนามหน้า 2 (หน้า ง)", "หน้าลงนามหน้า 1 (หน้า ค)"]),
            ["หน้าลงนามหน้า 1 (หน้า ค)", "หน้าลงนามหน้า 2 (หน้า ง)"])

    def test_items_without_a_page_go_last_in_their_section(self):
        self.assertEqual(
            self._order(["ส่วนนำ", "บทคัดย่อ (หน้า ง)"]),
            ["บทคัดย่อ (หน้า ง)", "ส่วนนำ"])


class ThaiProgramNeedsBothAbstracts(unittest.TestCase):
    """เล่มหลักสูตรไทยต้องมีบทคัดย่อทั้งไทยและอังกฤษ — ขาดภาษาไหนต้องบอกให้ชัด

    เดิมพิมพ์สภาพภายในระบบดิบ ๆ ว่า "พบบทคัดย่อ: EN=False, TH=True"
    เจ้าหน้าที่ต้องแปลเองว่าขาดอะไร
    """

    def _run(self, has_en, has_th, en_loc="", th_loc=""):
        rep = Report()
        _report_missing_abstract_language(rep, has_en, has_th, en_loc, th_loc)
        return rep.zones["RED"]

    def test_both_present_is_not_reported(self):
        self.assertEqual(self._run(True, True, "หน้า ฉ", "หน้า ง"), [])

    def test_missing_english_says_which_one_and_where_the_other_is(self):
        red = self._run(False, True, "", "หน้า ง")
        self.assertEqual(len(red), 1)
        self.assertIn("ขาดบทคัดย่อภาษาอังกฤษ", red[0]["found"])
        self.assertIn("หน้า ง", red[0]["found"])          # บอกด้วยว่าอันที่มีอยู่หน้าไหน
        self.assertEqual(red[0]["fix"], "เพิ่มบทคัดย่อภาษาอังกฤษ")

    def test_missing_thai(self):
        red = self._run(True, False, "หน้า ฉ", "")
        self.assertIn("ขาดบทคัดย่อภาษาไทย", red[0]["found"])
        self.assertNotIn("ภาษาอังกฤษ", red[0]["fix"])

    def test_missing_both_lists_both(self):
        red = self._run(False, False)
        self.assertIn("ขาดบทคัดย่อภาษาไทยและภาษาอังกฤษ", red[0]["found"])
        self.assertEqual(red[0]["fix"], "เพิ่มบทคัดย่อภาษาไทยและภาษาอังกฤษ")
        self.assertNotIn("พบเฉพาะ", red[0]["found"])      # ไม่มีอะไรให้บอกว่าพบ


class AbstractCommitteeTests(unittest.TestCase):
    """หน้าบทคัดย่อ: รายชื่อคณะกรรมการที่ปรึกษา + รูปแบบ (ตัวพิมพ์ใหญ่/วงเล็บ/ตำแหน่ง)"""

    def test_block_parse_english_multiline_wrap(self):
        text = ("THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D., NITAYA\n"
                "INDRAWATTANA, Ph.D., AMORNRAT AROONNUAL, Ph.D.\nABSTRACT\nxxx")
        is_en, block = abstract_committee_block(text)
        self.assertTrue(is_en)
        names, degrees = split_abstract_committee(block)
        self.assertEqual(names, ["NARISARA CHANTRATITA", "NITAYA INDRAWATTANA",
                                 "AMORNRAT AROONNUAL"])
        self.assertEqual(degrees, ["Ph.D.", "Ph.D.", "Ph.D."])

    def test_block_parse_thai(self):
        text = "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ ก, ปร.ด., ธเนศ ข, พย.ด.\nบทคัดย่อ\nxxx"
        is_en, block = abstract_committee_block(text)
        self.assertFalse(is_en)
        names, _ = split_abstract_committee(block)
        self.assertEqual(names, ["คนางค์ ก", "ธเนศ ข"])

    def _run(self, committees, abs_en, abs_th, pages):
        rep = Report()
        _check_abstract_committees(rep, committees, abs_en, abs_th, pages,
                                   lambda i: f"หน้า {i}")
        return rep

    def _reds(self, rep):
        return [i["found"] for i in rep.zones["RED"]]

    def test_english_lowercase_name_flagged(self):
        committees = {"advisory": [{"name": "ก ข", "role": ""}]}
        pages = ["THESIS ADVISORY COMMITTEE: Narisara Chantratita, Ph.D.\nABSTRACT"]
        reds = self._reds(self._run(committees, [0], [], pages))
        self.assertTrue(any("ตัวพิมพ์ใหญ่" in r for r in reds))

    def test_subject_in_parentheses_flagged(self):
        # สีส้ม ถ้อยคำเดิม (เจ้าของ 18 พ.ย. 2569 "อันนี้ปรับเป็นสีส้ม เป็นส่วนที่ยอมรับได้" · เดิมแดง)
        committees = {"advisory": [{"name": "ก ข", "role": ""}]}
        pages = ["THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D. (Microbiology)\nABSTRACT"]
        rep = self._run(committees, [0], [], pages)
        self.assertFalse(any("วงเล็บ" in r for r in self._reds(rep)))
        self.assertEqual([i["found"] for i in rep.zones["ORANGE"]],
                         ['รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ: "(Microbiology)"'])

    def test_academic_rank_in_abstract_flagged(self):
        committees = {"advisory": [{"name": "ก ข", "role": ""}]}
        pages = ["THESIS ADVISORY COMMITTEE: Assoc. Prof. NARISARA CHANTRATITA, Ph.D.\nABSTRACT"]
        reds = self._reds(self._run(committees, [0], [], pages))
        self.assertTrue(any("ตำแหน่งทางวิชาการ" in r for r in reds))

    def test_different_names_are_not_flagged_when_the_count_matches(self):
        """ไม่เทียบชื่อทั้งไทยและอังกฤษ (เจ้าหน้าที่สั่ง ส.ค. 2569) — ครบจำนวนก็พอ"""
        committees = {"advisory": [{"name": "คนางค์ ก", "role": ""},
                                    {"name": "ธเนศ ข", "role": ""}]}
        pages = ["คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ ก, ปร.ด., สมชาย ใจดี, พย.ด.\nบทคัดย่อ"]
        rep = self._run(committees, [], [0], pages)
        self.assertEqual(self._reds(rep), [])
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_missing_person_is_caught_by_the_count(self):
        committees = {"advisory": [{"name": "คนางค์ ก", "role": ""},
                                    {"name": "ธเนศ ข", "role": ""}]}
        pages = ["คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ ก, ปร.ด.\nบทคัดย่อ"]
        rep = self._run(committees, [], [0], pages)
        # จำนวนไม่ตรง = แดง ตั้งแต่ ก.ย. 2569 (เดิมขาดเป็นส้ม)
        found = [i["found"] for i in rep.zones["RED"]]
        self.assertTrue(any("หน้านี้มี 1 ชื่อ แต่อนุมัติไว้ 2 ชื่อ" in f for f in found),
                        found)
        # บรรทัดที่ควรเป็นให้ตรวจกับ บฑ.1 โดยไม่ยกรายชื่อ (อัปเดต 1.6.1) — รายชื่ออยู่ในรายการสีม่วงแทน
        expected = [i["expected"] for i in rep.zones["RED"]]
        self.assertIn("กรุณาตรวจสอบรายชื่อกับ บฑ.1 อีกครั้ง", expected)
        self.assertFalse(any("ธเนศ ข" in e for e in expected), expected)
        self.assertIn("ธเนศ ข", " ".join(h["why"] for h in rep.human_checklist))

    def test_committee_list_is_printed_for_staff_to_check_by_eye(self):
        committees = {"advisory": [{"name": "คนางค์ ก", "role": ""}]}
        pages = ["คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ ก, ปร.ด.\nบทคัดย่อ"]
        rep = self._run(committees, [], [0], pages)
        why = " ".join(h["why"] for h in rep.human_checklist)
        self.assertIn("นับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ", why)
        self.assertIn("คนางค์ ก", why)

    def test_an_english_page_is_treated_exactly_like_a_thai_one(self):
        """ไม่เทียบชื่อแล้ว ภาษาของหน้าจึงไม่มีผล — ชื่อไทยกับอังกฤษนับเหมือนกัน"""
        committees = {"advisory": [{"name": "นริศรา จันทราทิตย์", "role": ""}]}
        pages = ["THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D.\nABSTRACT"]
        rep = self._run(committees, [0], [], pages)
        self.assertEqual(self._reds(rep), [])
        self.assertEqual(rep.zones["ORANGE"], [])
        why = " ".join(h["why"] for h in rep.human_checklist)
        self.assertIn("นับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ", why)

    def test_format_rules_run_without_ethesis_data(self):
        # กฎรูปแบบเป็นกฎของ template ล้วน ต้องตรวจได้แม้เจ้าหน้าที่ไม่ได้อัปโหลด eThesis
        pages = ["THESIS ADVISORY COMMITTEE: Assoc. Prof. Narisara Chantratita, "
                 "Ph.D. (Microbiology)\nABSTRACT"]
        rep = self._run({}, [0], [], pages)
        reds = self._reds(rep)
        self.assertTrue(any("วงเล็บ" in i["found"] for i in rep.zones["ORANGE"]))   # ส้มตั้งแต่ 18 พ.ย. 2569
        self.assertTrue(any("ตำแหน่งทางวิชาการ" in r for r in reds))
        self.assertTrue(any("ตัวพิมพ์ใหญ่" in r for r in reds))

    def test_name_order_not_compared_without_ethesis_data(self):
        # ไม่มีข้อมูลอนุมัติ = เทียบชื่อ/ลำดับไม่ได้ ต้องไม่เดาว่าขาดหรือเกิน
        pages = ["THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D.\nABSTRACT"]
        reds = self._reds(self._run({}, [0], [], pages))
        self.assertEqual(reds, [])


class CommitteeTitleAnywhereTests(unittest.TestCase):
    """ตำแหน่งวิชาการจะเขียนหน้าหรือท้ายชื่อก็ได้ ต้องไม่ทำให้เทียบชื่อไม่ตรง"""

    def test_trailing_rank_is_ignored(self):
        # รูปแบบที่พบในเล่มจริง: "ธเนศ เกษศิลป์, ผู้ช่วยศาสตราจารย์"
        self.assertEqual(_strip_committee_title("ธเนศ เกษศิลป์, ผู้ช่วยศาสตราจารย์"),
                         "ธเนศ เกษศิลป์")

    def test_leading_and_trailing_rank_together(self):
        self.assertEqual(
            _strip_committee_title("รองศาสตราจารย์ ดร. คนางค์ คันธมธุรพจน์, ศาสตราจารย์"),
            "คนางค์ คันธมธุรพจน์")

    def test_name_ending_with_title_letter_is_kept(self):
        # "ธเนศ"/"ศศิธร" ต้องไม่ถูกกินเพราะตัวย่อ ศ. บังคับต้องมีจุด
        self.assertEqual(_strip_committee_title("ธเนศ เกษศิลป์"), "ธเนศ เกษศิลป์")
        self.assertEqual(_strip_committee_title("ศศิธร วงศ์ไทย"), "ศศิธร วงศ์ไทย")

    def test_title_only_cell_is_treated_as_empty(self):
        # ช่องที่อ่านได้แต่ตำแหน่ง ไม่มีชื่อคน = ช่องว่าง ไม่ใช่ "คนที่ไม่อยู่ในรายชื่อ"
        self.assertIsNone(_sig_clean_name(", รองศาสตราจารย์"))
        self.assertIsNone(_sig_clean_name("ผู้ช่วยศาสตราจารย์"))


class SignaturePageKindTests(unittest.TestCase):
    """หน้าลงนามหน้าไหนเป็นของใคร — ยึดเลขหน้าก่อน (i/ก = ที่ปรึกษา, ii/ข = กรรมการสอบ)"""

    def test_page_label_decides(self):
        self.assertEqual(signature_page_kind("i", ""), "advisory")
        self.assertEqual(signature_page_kind("ii", ""), "exam")
        self.assertEqual(signature_page_kind("ก", ""), "advisory")
        self.assertEqual(signature_page_kind("ข", ""), "exam")

    def test_label_wins_over_page_text(self):
        # เลขหน้าเป็นตัวตัดสินหลักตามกติกาเจ้าหน้าที่
        self.assertEqual(signature_page_kind("i", "Thesis Examination Committees"), "advisory")

    def test_falls_back_to_heading_when_label_unusable(self):
        self.assertEqual(signature_page_kind("", "Thesis Examination Committees"), "exam")
        self.assertEqual(signature_page_kind("ค", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์"), "advisory")
        self.assertEqual(signature_page_kind("iii", "Thesis Advisory Committees"), "advisory")


class SignatureInstitutionCellTests(unittest.TestCase):
    """ช่องล่างขวาของหน้าลงนามคนละบทบาทกัน — ที่ปรึกษา=ประธานหลักสูตร, สอบ=คณบดีคณะ"""

    APPROVED = {"degree_cover_th": "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)",
                "faculty": "คณะสังคมศาสตร์และมนุษยศาสตร์"}

    def _run(self, kind, bottom, english=False):
        rep = Report()
        _check_signature_institution(rep, kind, bottom, self.APPROVED, english)
        return [i["found"] for i in rep.zones["RED"] + rep.zones["ORANGE"]]

    def test_advisory_page_wants_program_subject(self):
        ok = self._run("advisory",
                       "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร "
                       "ศิลปศาสตรมหาบัณฑิต สาขาวิชาสังคมศาสตร์สิ่งแวดล้อม")
        self.assertEqual(ok, [])
        bad = self._run("advisory", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร")
        self.assertTrue(any("ระบุชื่อหลักสูตรผิด" in b for b in bad))          # อัปเดต 1.7

    def test_exam_page_wants_faculty_not_subject(self):
        # หน้ากรรมการสอบมีแต่ชื่อคณะ ไม่มีชื่อสาขา — ต้องไม่ฟ้อง (เดิมฟ้องผิดทุกเล่ม)
        self.assertEqual(
            self._run("exam", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณบดี "
                              "คณะสังคมศาสตร์และมนุษยศาสตร์ มหาวิทยาลัยมหิดล"),
            [])
        bad = self._run("exam", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณบดี คณะอื่น")
        self.assertTrue(any("ไม่พบชื่อคณะ" in b for b in bad))

    def test_english_book_skips_faculty_compare(self):
        # ชื่อคณะจาก eThesis เป็นภาษาไทย เทียบกับหน้าลงนามอังกฤษไม่ได้
        self.assertEqual(self._run("exam", "Dean Faculty of Engineering", english=True), [])

    def test_near_miss_says_what_the_document_actually_printed(self):
        """เล่มที่ 1 พิมพ์สาขาตกตัวอักษรไปตัวเดียว

        เดิมฟ้องว่า "ไม่พบชื่อสาขา ..." เจ้าหน้าที่กวาดตาเห็นข้อความอยู่บนหน้ากระดาษ
        เลยนึกว่าระบบอ่านไม่เจอ ทั้งที่ผลตรวจถูก — ต้องบอกว่าเล่มเขียนว่าอะไรและต่างตรงไหน
        """
        bad = self._run("advisory",
                        "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร "
                        "ศิลปศาสตรมหาบัณฑิต สาขาวิชาสังคมศาสตร์สิ่งแวดล้ม")
        # อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): ข้อเดียว "ระบุชื่อหลักสูตรผิด" + ชื่อเต็มที่ต้องแก้เป็น
        # ไม่มีบรรทัด "เขียนว่า …" หรือ "ต่างที่ …" แล้ว
        self.assertEqual(len(bad), 1)
        self.assertIn("ระบุชื่อหลักสูตรผิด", bad[0])
        self.assertNotIn("เขียนว่า", bad[0])
        self.assertNotIn("ไม่พบ", bad[0])

    def _zones(self, kind, bottom, english=False):
        rep = Report()
        _check_signature_institution(rep, kind, bottom, self.APPROVED, english)
        return len(rep.zones["RED"]), len(rep.zones["ORANGE"])

    def test_misspelt_programme_box_is_orange(self):
        """ชื่อหลักสูตรสะกดผิด = ส้ม (เจ้าของ 13 พ.ย. 2569 "ส้มทุกกรณี" · เดิมแดง เจ้าหน้าที่ ต.ค. 2569)"""
        self.assertEqual(self._zones("advisory",
                                     "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร "
                                     "ศิลปศาสตรมหาบัณฑิต สาขาวิชาสังคมศาสตร์สิ่งแวดล้ม"), (0, 1))

    def test_box_read_but_text_missing_from_the_book(self):
        """ระบบอ่านช่องขวาได้แต่ไม่มีข้อความ: ชื่อหลักสูตร (หน้าลงนาม 1) = ส้ม (เจ้าของ 13 พ.ย. 2569 "ส้มทุกกรณี")
        · ชื่อคณะ (หน้าลงนาม 2) ยังแดง (เจ้าหน้าที่ ต.ค. 2569: "หาไม่เจอ ... ถ้าไม่มีในเล่ม แดง") — สเปกไม่แตะหน้าลงนาม 2"""
        self.assertEqual(self._zones("advisory",
                                     "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร"), (0, 1))
        self.assertEqual(self._zones("exam", "คณบดี บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณบดี "
                                             "มหาวิทยาลัยมหิดล"), (1, 0))

    def test_box_the_system_could_not_read_stays_orange(self):
        """อ่านช่องขวาไม่ได้เลย (ไม่มีตำแหน่งของช่องขวาในแถวล่าง) = ส้ม — แยกไม่ออกว่าเล่มขาดหรือระบบอ่านไม่ครบ"""
        self.assertEqual(self._zones("advisory", "คณบดี บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"), (0, 1))
        self.assertEqual(self._zones("exam", "คณบดี บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"), (0, 1))

    def test_english_exam_box_needs_two_head_titles_to_count_as_read(self):
        self.assertTrue(checker_module._right_institution_box_read(
            "exam", "Dean Faculty of Graduate Studies Dean Faculty of Science"))
        self.assertFalse(checker_module._right_institution_box_read(
            "exam", "Dean Faculty of Graduate Studies, Mahidol University"))

    def test_completely_absent_subject_is_one_item_with_the_full_name(self):
        """ไม่มีอะไรใกล้เคียงเลย = ข้อเดียวเหมือนสะกดผิด บอกชื่อหลักสูตรเต็มที่ต้องเป็น ไม่เดาสุ่มมาโชว์ (อัปเดต 1.7)"""
        rep = Report()
        _check_signature_institution(rep, "advisory", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร",
                                     self.APPROVED, False)
        [issue] = rep.zones["RED"] + rep.zones["ORANGE"]
        self.assertEqual(issue["found"], "ช่องประธานหลักสูตร (มุมล่างขวา) ระบุชื่อหลักสูตรผิด")
        self.assertIn("สาขาวิชาสังคมศาสตร์สิ่งแวดล้อม", issue["expected"])


class SignaturePlaceholderTests(unittest.TestCase):
    """ข้อความตัวอย่างของ template ที่ถมขาวไว้ = ปกติ / ที่ยังมองเห็น = ต้องแจ้ง"""

    class _Page:
        def __init__(self, words):
            self._words = words

        def extract_words(self, *a, **k):
            return self._words

    def test_white_filled_placeholder_is_not_reported(self):
        # เล่มจริงทั้ง 3 เล่มถมขาวไว้แบบนี้ ถ้าฟ้องจะกลายเป็น noise ทุกเล่ม
        page = self._Page([
            {"text": "ตำแหน่งทางวิชาการและชื่อ", "non_stroking_color": (1, 1, 1)},
            {"text": "นามสกุล", "non_stroking_color": (1, 1, 1)},
        ])
        self.assertEqual(sig_visible_placeholders(page), [])

    def test_visible_placeholder_is_reported(self):
        page = self._Page([
            {"text": "ตำแหน่งทางวิชาการและชื่อ", "non_stroking_color": (0, 0, 0)},
        ])
        found = sig_visible_placeholders(page)
        self.assertTrue(found)
        rep = Report()
        _report_sig_placeholders(rep, found, "หน้าลงนาม")
        self.assertEqual(rep.zones["RED"], [])
        self.assertTrue(any("template" in i["found"] for i in rep.zones["ORANGE"]))

    def test_the_fix_says_paint_it_white_not_delete_it(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) — กรอบของ template ต้องคงไว้ตามที่ set มา
        ช่องที่ไม่มีชื่อให้ถมขาว ของเดิมบอกให้ "ลบข้อความตัวอย่างออกจากไฟล์"
        ซึ่งสวนทางกับถ้อยคำของเจ้าหน้าที่เองใน STAFF_CHECKS
        """
        rep = Report()
        _report_sig_placeholders(rep, ["Academic rank First Name Last name"],
                                 "หน้าลงนาม 1 (หน้า i)")
        issue = rep.zones["ORANGE"][0]
        for line in (issue["expected"], issue["fix"]):
            self.assertIn("สีขาว", line)
        self.assertNotIn("ลบข้อความตัวอย่างออกจากไฟล์", issue["expected"])
        self.assertNotIn("ให้ลบออกจากช่อง", issue["fix"])

    def test_the_line_in_the_summary_stops_at_white(self):
        """เจ้าหน้าที่สั่งว่าแค่นี้พอ (ก.ย. 2569) — เคยต่อท้ายว่า "ไม่ใช่ลบบรรทัดออก"
        แล้วถูกสั่งให้ตัดออก บรรทัดนี้อยู่ในข้อความที่คัดลอกส่งนักศึกษา
        """
        rep = Report()
        _report_sig_placeholders(rep, ["Degree (Subject)"], "หน้าลงนาม 1 (หน้า i)")
        self.assertEqual(rep.zones["ORANGE"][0]["expected"],
                         "ช่องกรรมการที่ไม่ได้ใช้ต้องเปลี่ยนสีตัวอักษรเป็นสีขาว")

    def test_a_thai_book_gets_the_same_wording(self):
        """เล่มไทยเจอข้อความตัวอย่างคนละชุดกับเล่มอังกฤษ แต่วิธีแก้อันเดียวกัน

        เล่มไทย  "ตำแหน่งทางวิชาการและชื่อ นามสกุล" / "คุณวุฒิ (ระบุสาขาวิชา)"
        เล่มอังกฤษ "Academic rank First Name Last name" / "Degree (Subject)"
        """
        pairs = (["ตำแหน่งทางวิชาการและชื่อ นามสกุล", "คุณวุฒิ (ระบุสาขาวิชา)"],
                 ["Academic rank First Name Last name", "Degree (Subject)"])
        seen = []
        for found in pairs:
            rep = Report()
            _report_sig_placeholders(rep, found, "หน้าลงนาม 1")
            issue = rep.zones["ORANGE"][0]
            for label in found:                 # ต้องยกข้อความที่เจอมาให้ครบ
                self.assertIn(label, issue["found"])
            seen.append((issue["expected"], issue["fix"]))
        self.assertEqual(seen[0], seen[1])
        # ข้อความตัวอย่างทั้งสี่แบบต้องอยู่ในทะเบียนเดียวกัน ไม่ใช่รู้จักแค่ฝั่งอังกฤษ
        labels = [label for _key, label in checker_module._SIG_LEFTOVER_PLACEHOLDERS]
        for label in pairs[0] + pairs[1]:
            self.assertIn(label, labels)

    def test_the_fix_matches_the_wording_staff_already_use(self):
        """ควบคุมเชิงลบของข้อบน — ต้องพูดเรื่องเดียวกับถ้อยคำที่เจ้าหน้าที่เขียนไว้เอง
        ในหัวข้อ "โครงสร้างหน้าลงนาม" ไม่ใช่คิดคำใหม่ที่ขัดกันเอง
        """
        staff = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]["text"]
        self.assertIn("เปลี่ยนสีตัวอักษรเป็นสีขาว", staff)
        rep = Report()
        _report_sig_placeholders(rep, ["Degree (Subject)"], "หน้าลงนาม 2 (หน้า ii)")
        self.assertIn("เปลี่ยนสีตัวอักษรเป็นสีขาว", rep.zones["ORANGE"][0]["expected"])

    def test_white_detection_across_colour_spaces(self):
        self.assertTrue(_is_white_fill((1,)))          # grayscale
        self.assertTrue(_is_white_fill((1, 1, 1)))     # RGB
        self.assertTrue(_is_white_fill((0, 0, 0, 0)))  # CMYK
        self.assertFalse(_is_white_fill((0, 0, 0)))
        self.assertFalse(_is_white_fill(None))


class TheDegreeLineMustNotCarryExtraWords(unittest.TestCase):
    """ชื่อปริญญาต้องตรงเป๊ะ ห้ามมีคำเกิน (เจ้าหน้าที่สั่ง ก.ย. 2569)

    เล่มจริงที่ทำให้ออกกฎนี้
        หน้าปก    "DOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)"
        บทคัดย่อ  "Dr.PH (PUBLIC HEALTH)"   ข้อมูลอนุมัติคือ "Dr. P.H."
    ของเดิมผ่านทั้งคู่ เพราะถามแค่ว่า "ข้อความที่อนุมัติอยู่บนหน้านี้ไหม"
    """

    COVER = NEWLINE.join([
        "A THESIS SUBMITTED IN PARTIAL FULFILLMENT",
        "OF THE REQUIREMENTS FOR THE DEGREE OF",
        "DOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)",
        "FACULTY OF GRADUATE STUDIES",
    ])

    def test_extra_words_on_the_cover_are_returned(self):
        self.assertEqual(
            checker_module.degree_line_extras(self.COVER, "DOCTOR OF PUBLIC HEALTH"),
            "DOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)")

    def test_a_clean_line_returns_nothing(self):
        """ควบคุมเชิงบวก — บรรทัดที่ตรงพอดีต้องเงียบ"""
        page = self.COVER.replace(" (INTERNATIONAL PROGRAM)", "")
        self.assertEqual(
            checker_module.degree_line_extras(page, "DOCTOR OF PUBLIC HEALTH"), "")

    def test_spacing_alone_is_not_extra_text(self):
        """เว้นวรรคต่างกันยอมรับได้ (เจ้าหน้าที่สั่ง) — ยังต้องคืน "" """
        self.assertEqual(
            checker_module.degree_line_extras("Dr.PH", "Dr. P.H."), "")

    def test_spacing_plus_extra_words_is_still_extra(self):
        """เคสของเล่มจริง — ต่างวรรคตอน *และ* มีคำเกิน ต้องจับได้"""
        page = NEWLINE.join(["NGUYEN THI NGA 6637019 PHPH/D",
                             "Dr.PH (PUBLIC HEALTH)",
                             "THESIS ADVISORY COMMITTEE: SUPA PENGPID, Dr.PH,"])
        self.assertEqual(checker_module.degree_line_extras(page, "Dr. P.H."),
                         "Dr.PH (PUBLIC HEALTH)")

    def test_the_shortest_matching_line_wins(self):
        """ควบคุมเชิงลบของข้อบน — บรรทัดรายชื่อกรรมการก็มีชื่อปริญญาอยู่

        ถ้าเลือกบรรทัดแรกที่เจอ จะไปยกบรรทัดกรรมการมาอ้างว่าเป็นบรรทัดชื่อปริญญา
        """
        page = NEWLINE.join(["THESIS ADVISORY COMMITTEE: SUPA PENGPID, Dr.PH, X, Y",
                             "Dr.PH (PUBLIC HEALTH)"])
        self.assertEqual(checker_module.degree_line_extras(page, "Dr. P.H."),
                         "Dr.PH (PUBLIC HEALTH)")

    def test_the_thai_template_prefix_is_not_extra(self):
        """หน้าปกเล่มไทยขึ้นบรรทัดว่า "ปริญญา<ชื่อปริญญา>" ตาม template

        ข้อมูลอนุมัติเก็บไว้แค่ชื่อปริญญา ถ้าไม่ยกเว้นคำนี้ เล่มไทยที่ถูกต้องจะโดนฟ้อง
        ทุกเล่ม (เจอตอนวัดกับเล่มทดสอบ 3)
        """
        page = NEWLINE.join(["วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
                             "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)",
                             "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"])
        self.assertEqual(
            checker_module.degree_line_extras(
                page, "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)"), "")

    def test_the_whole_template_sentence_is_not_extra(self):
        """หน้าปกเล่มไทยที่ประโยค template ไม่ขึ้นบรรทัดใหม่ ต้องไม่โดนฟ้องว่ามีคำเกิน

        template ทางการเขียนว่า "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร
        ปริญญา<ชื่อปริญญา> (สาขาวิชา)" — เล่มที่ตัดบรรทัดพอดีก่อนคำว่า "ปริญญา" เคยรอด
        ส่วนเล่มที่ไม่ตัดโดนฟ้องเต็ม ๆ ทั้งที่พิมพ์ตาม template ทั้งคู่
        """
        want = "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)"
        for line in ("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา" + want,
                     "สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา" + want,
                     "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา" + want,
                     "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญา" + want):
            with self.subTest(line=line[:30]):
                self.assertEqual(checker_module.degree_line_extras(line, want), "")

    def test_a_degree_split_across_lines_is_still_read(self):
        """เจ้าหน้าที่ทัก (ก.ย. 2569): "อาจจะคนละบรรทัดนะ อยู่ที่แล้วแต่เล่ม"

        ประโยคของ template ตัดบรรทัดไม่เหมือนกันทุกเล่ม บางเล่มตัดกลางชื่อปริญญา
        หรือตัดก่อนวงเล็บสาขา ถ้าดูทีละบรรทัดอย่างเดียว เล่มพวกนั้นจะไม่มีบรรทัดไหน
        "มีชื่อปริญญาอยู่" เลย — ทั้งเล่มที่ถูกและเล่มที่มีคำเกินจะเงียบเหมือนกันหมด
        """
        want = "พยาบาลศาสตรมหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน)"
        head = "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร "
        tail = NEWLINE + "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" + NEWLINE + "พ.ศ. 2569"
        clean = {
            "ตัดกลางชื่อปริญญา":
                head + "ปริญญาพยาบาลศาสตร" + NEWLINE + "มหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน)",
            "ตัดก่อนวงเล็บสาขา":
                head + "ปริญญาพยาบาลศาสตรมหาบัณฑิต" + NEWLINE + "(การพยาบาลเวชปฏิบัติชุมชน)",
        }
        for name, body in clean.items():
            with self.subTest(name):
                self.assertEqual(checker_module.degree_line_extras(body + tail, want), "")

    def test_extra_words_survive_a_line_break(self):
        """ควบคุมเชิงลบของข้อบน — ตัดบรรทัดคนละแบบต้องไม่ทำให้คำเกินหลุด"""
        want = "พยาบาลศาสตรมหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน)"
        page = ("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญาพยาบาลศาสตรมหาบัณฑิต"
                + NEWLINE + "(การพยาบาลเวชปฏิบัติชุมชน) (ภาคพิเศษ)"
                + NEWLINE + "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล")
        extras = checker_module.degree_line_extras(page, want)
        self.assertIn("ภาคพิเศษ", extras)
        # ต่อบรรทัดต้องคั่นด้วยช่องว่าง ไม่งั้นคำท้ายบรรทัดกับคำต้นบรรทัดถัดไปติดกัน
        # แล้วเจ้าหน้าที่อ่านข้อความที่ระบบยกมาไม่ออก (norm() ไม่สนช่องว่าง แต่คนสน)
        self.assertIn("มหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน) (ภาคพิเศษ)", extras)

    def test_the_english_template_sentence_is_not_extra(self):
        """หน้าปกเล่มอังกฤษก็เขียนประโยคนำไว้เหมือนกัน"""
        want = "MASTER OF NURSING SCIENCE"
        line = ("A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS "
                "FOR THE DEGREE OF " + want)
        self.assertEqual(checker_module.degree_line_extras(line, want), "")

    def test_the_english_sentence_may_break_at_any_word(self):
        """เล่มจริงของเจ้าหน้าที่ (ก.ย. 2569, 6738473 SISG/M) ตัดบรรทัดกลางประโยคนำ

            A THESIS SUBMITTED IN PARTIAL FULFILLMENT
            OF THE REQUIREMENTS FOR
            THE DEGREE OF MASTER OF SCIENCE
            (SURGICAL RESEARCH)

        เล่มนี้พิมพ์ถูกตาม template ทุกคำ แต่ได้แดงว่าบรรทัดชื่อปริญญามีคำเกิน
        "THE DEGREE OF" เพราะรายการคำนำหน้ารู้จักหางประโยคแค่ท่อน "FOR THE DEGREE OF"
        ประโยคนี้ตัดบรรทัดตรงไหนก็ได้ แล้วแต่ความยาวชื่อปริญญา จึงต้องยอมทุกท่อน
        """
        want = "MASTER OF SCIENCE (SURGICAL RESEARCH)"
        words = ("A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS "
                 "FOR THE DEGREE OF " + want).split(" ")
        for cut in range(2, len(words)):
            page = (" ".join(words[:cut]) + NEWLINE + " ".join(words[cut:])
                    + NEWLINE + "FACULTY OF GRADUATE STUDIES")
            with self.subTest(cut=" ".join(words[cut:cut + 3])):
                self.assertEqual(checker_module.degree_line_extras(page, want), "")

    def test_a_broken_sentence_still_shows_real_extra_words(self):
        """ควบคุมเชิงลบของข้อบน — ยอมหางประโยคของ template ไม่ใช่ยอมทุกอย่าง"""
        want = "MASTER OF SCIENCE (SURGICAL RESEARCH)"
        page = ("A THESIS SUBMITTED IN PARTIAL FULFILLMENT" + NEWLINE
                + "OF THE REQUIREMENTS FOR" + NEWLINE
                + "THE DEGREE OF MASTER OF SCIENCE" + NEWLINE
                + "(SURGICAL RESEARCH) (INTERNATIONAL PROGRAM)")
        self.assertIn("INTERNATIONAL PROGRAM",
                      checker_module.degree_line_extras(page, want))

    def test_the_expected_line_follows_the_template(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ต้องเป็น ปริญญาต่อด้วยชื่อปริญญา"

        ของเดิมบอกว่าบรรทัดนี้ต้องเป็นชื่อปริญญาเปล่า ๆ "ไม่มีคำอื่นนำหน้า" ซึ่งขัดกับ
        template ที่เขียนคำว่า "ปริญญา" ไว้เอง — เจ้าหน้าที่ที่ทำตามจะสั่งให้นักศึกษา
        ลบคำที่ template กำหนดไว้ออก
        """
        want = "พยาบาลศาสตรมหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน)"
        self.assertEqual(checker_module.cover_degree_line_expected(want, True),
                         "ปริญญา" + want)
        self.assertEqual(
            checker_module.cover_degree_line_expected("MASTER OF NURSING SCIENCE", False),
            "MASTER OF NURSING SCIENCE")

    def test_the_thai_prefix_does_not_hide_real_extras(self):
        """ควบคุมเชิงลบ — ยกเว้นแค่คำว่า "ปริญญา" ไม่ใช่ยกเว้นทั้งบรรทัด"""
        page = "ปริญญาศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม) (ภาคพิเศษ)"
        self.assertTrue(checker_module.degree_line_extras(
            page, "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)"))

    def test_both_call_sites_actually_use_the_helper(self):
        """ล็อกการต่อสาย ไม่ใช่ล็อกแค่ตัว helper

        เทสต์ชุดนี้รอบแรกเรียก degree_line_extras ตรง ๆ อย่างเดียว พอลองปิดการต่อสาย
        ใน run_check เทสต์ผ่านหมดโดยที่กฎไม่ทำงานเลย
        """
        source = inspect.getsource(checker_module.run_check)
        self.assertIn(
            "extras = degree_line_extras(spot_text, expected_degree) if own_line",
            source)
        self.assertIn("extras = degree_line_extras(abstract_text, abbr, abstract=True)", source)
        for marker in ('บรรทัดชื่อปริญญาในเล่มเขียนว่า',
                       'บรรทัดชื่อปริญญาแบบย่อมีข้อความเกิน'):
            block = source.split(marker, 1)[0][-260:]
            self.assertIn('rep.add("RED", "front_matter"', block, marker)

    def test_signature_page_checks_extras_only_for_thai_books(self):
        """เล่มอังกฤษวางชื่อปริญญากลางประโยค template ("for the degree of ...") ห้ามตรวจคำเกิน
        ส่วนเล่มไทยวาง "ปริญญา..." บรรทัดของมันเอง ตรวจคำเกินเหมือนหน้าปก (ต.ค. 2569)"""
        source = inspect.getsource(checker_module.run_check)
        block = source.split("degree_spots = []", 1)[1][:1800]
        self.assertIn('("หน้าปก", cover_text, cover_degree, True,', block)
        self.assertIn("sig_degree, thai_book,", block)
        self.assertIn("cover_degree_line_expected(sig_degree, True)", block)
        # บรรทัด "ต้องเป็น" ของหน้าปกต้องมาจากถ้อยคำของ template ไม่ใช่ชื่อปริญญาเปล่า ๆ
        self.assertIn("cover_degree_line_expected(cover_degree, thai_book)", block)


class ThaiSignaturePageDegreeLine(unittest.TestCase):
    """หน้าลงนามเล่มไทย: บรรทัด "ปริญญา..." ห้ามมีคำเกิน (เล่มจริง PHMP/M ต.ค. 2569)"""

    HEAD = ("สารนิพนธ์\nเรื่อง\nพฤติกรรมการดูแลสุขภาพช่องปาก\n"
            "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n")
    TAIL = ("\nวันที่ 28 กันยายน 2569\nคณะกรรมการที่ปรึกษาสารนิพนธ์\n"
            "...........................\nประธานหลักสูตร\nสาธารณสุขศาสตรมหาบัณฑิต (ภาคพิเศษ)\n")

    def test_extra_words_on_the_degree_line_are_found(self):
        page = self.HEAD + "ปริญญาสาธารณสุขศาสตร์มหาบัณฑิต (ภาคพิเศษ)" + self.TAIL
        self.assertEqual(checker_module.degree_line_extras(page, "สาธารณสุขศาสตรมหาบัณฑิต"),
                         "ปริญญาสาธารณสุขศาสตร์มหาบัณฑิต (ภาคพิเศษ)")

    def test_correct_degree_line_passes(self):
        """บรรทัดประธานหลักสูตรด้านล่าง (หลังเส้นลงนาม) ต้องไม่ถูกยกมาเป็นคำเกิน"""
        page = self.HEAD + "ปริญญาสาธารณสุขศาสตรมหาบัณฑิต" + self.TAIL
        self.assertEqual(checker_module.degree_line_extras(page, "สาธารณสุขศาสตรมหาบัณฑิต"), "")


class ChapterHeadingsMustUseArabicNumerals(unittest.TestCase):
    """หัวบทต้องใช้เลขอารบิก (เจ้าหน้าที่สั่ง ก.ย. 2569) แดง ฟ้องรายบท

    ระบบรู้จักเลขโรมันไว้เพื่อหาบทให้เจออยู่แล้ว แต่ไม่เคยฟ้อง เล่มจริงเล่มหนึ่งพิมพ์
    CHAPTER I, II, III, IV, 5, VI คือปนกันเองด้วยซ้ำ แล้วรายงานเงียบสนิท
    """

    def test_arabic_headings_pass(self):
        for line in ("CHAPTER 2", "บทที่ 2", "CHAPTER 12"):
            self.assertTrue(checker_module.chapter_number_is_arabic(line), line)

    def test_roman_and_thai_numerals_fail(self):
        """เล่มไทยใช้เลขอารบิก ไม่ใช่เลขไทย (เจ้าหน้าที่ยืนยัน ก.ย. 2569)"""
        for line in ("CHAPTER II", "CHAPTER IV", "บทที่ ๒", "บทที่ ๑๐"):
            self.assertFalse(checker_module.chapter_number_is_arabic(line), line)

    def test_the_rule_is_wired_in_per_chapter(self):
        """ฟ้องรายบท ไม่รวมเป็นข้อเดียว — แต่ละบทไปแก้คนละหน้า"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("if not chapter_number_is_arabic(l):", source)
        block = source.split("for _cn, _head, _idx in non_arabic_heads:", 1)[1][:420]
        self.assertIn('rep.add("RED", "body", f"บทที่ {_cn} ({page_ref(_idx)})"', block)
        self.assertIn("BODY.CHAPTER_NUMBER", block)

    def test_the_rule_is_in_the_catalog(self):
        self.assertIn("BODY.CHAPTER_NUMBER", RULE_CATALOG)
        self.assertNotIn("failure_zone", RULE_CATALOG["BODY.CHAPTER_NUMBER"])


class TooManyCommitteeNamesIsRed(unittest.TestCase):
    """ขาด = ส้ม · เกิน = แดง (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ขาดเป็นส้มเพราะระบบอาจอ่านบางช่องไม่ออก แต่เกินฟันธงได้ — การอ่านไม่ครบทำให้ได้
    ชื่อน้อยกว่า ไม่มีทางทำให้ได้มากกว่าที่พิมพ์ไว้จริง เล่มจริงพิมพ์กรรมการซ้ำสองคน
    คนละสองครั้ง จึงได้ 7 ชื่อจากที่อนุมัติไว้ 5
    """

    APPROVED = [{"name": "BRIAN EDUARD VAN WYK"}, {"name": "SUPA PENGPID"},
                {"name": "KARL PELTZER"}]

    def _run(self, count):
        rep = checker_module.Report()
        checker_module._report_committee_count(
            rep, self.APPROVED, [f"name {k}" for k in range(count)],
            "หน้าลงนาม 2 (หน้า ii)", "บฑ.2", "FRONT.COMMITTEE")
        return rep

    def test_too_many_names_is_red(self):
        rep = self._run(5)
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertIn("รายชื่อเกิน", rep.zones["RED"][0]["found"])
        self.assertIn("ลบรายชื่อที่เกินออก", rep.zones["RED"][0]["fix"])

    def test_too_few_names_is_red_too(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าไม่ครบก็ต้องแจ้งสีแดง — เดิมเป็นส้ม

        ยอมรับความเสี่ยงแล้วว่าถ้าระบบอ่านตารางไม่ครบจะฟ้องแดงทั้งที่เล่มถูก
        เจ้าหน้าที่จึงต้องเปิดหน้านั้นดูก่อนส่งกลับ
        """
        rep = self._run(2)
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertEqual(rep.zones["ORANGE"], [])
        self.assertIn("เพิ่มรายชื่อที่ขาด", rep.zones["RED"][0]["fix"])

    def test_the_right_count_says_nothing(self):
        rep = self._run(3)
        self.assertEqual(rep.zones["RED"] + rep.zones["ORANGE"], [])


class ThePageSequenceFindingIsOrange(unittest.TestCase):
    """เลขหน้าส่วนนำที่เรียงไม่ต่อเนื่อง = สีส้ม (เจ้าหน้าที่สั่ง ก.ย. 2569)

    เจ้าหน้าที่ส่งภาพข้อที่ฟ้องว่า กระโดดจาก "v" ไป "vii" มาแล้วสั่งว่าขอเป็นสีส้ม
    ข้ออื่นของเลขหน้ายังเป็นแดงเหมือนเดิม จึงต้องแยกรหัสกฎ ไม่ใช่เปลี่ยนทั้ง
    PAGE.NUMBERING ซึ่งคุมชนิดเลขหน้าและเลขหน้าเนื้อหาอยู่ด้วย
    """

    def test_the_zone_comes_from_the_rule_catalog(self):
        self.assertEqual(RULE_CATALOG["PAGE.NUMBERING_SEQUENCE"]["failure_zone"],
                         "ORANGE")
        self.assertEqual(checker_module.PAGE_SEQUENCE_ZONE, "ORANGE")

    def test_the_finding_uses_that_zone(self):
        rep = Report()
        checker_module._check_front_page_numbers(rep, {1: "i", 2: "ii", 3: "iv"}, lambda i: f"แผ่นที่ {i + 1}",
                                                 1, 4, "roman", page_texts=["c", "i", "ii", "iv"])
        [issue] = rep.zones["ORANGE"]
        self.assertEqual(issue["found"], 'เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า iii (จาก "ii" ไป "iv")')
        self.assertEqual(issue["rule_id"], "PAGE.NUMBERING_SEQUENCE")
        self.assertEqual(rep.zones["RED"], [])

    def test_the_body_page_sequence_is_yellow(self):
        """อัปเดต 1.8 (เจ้าของสั่ง 28 ต.ค. 2569): เลขหน้าส่วนเนื้อหา/ส่วนท้ายที่ไม่ต่อเนื่อง = สีเหลือง ข้อเดียวของส่วนนี้
        (ก.ย. 2569 เคยสั่งให้เป็นส้มเหมือนส่วนนำ) — ส่วนนำยังเป็นส้ม จึงแยกรหัสกฎ
        """
        self.assertEqual(RULE_CATALOG["PAGE.NUMBERING_SEQUENCE_BODY"]["failure_zone"], "YELLOW")
        self.assertEqual(checker_module.PAGE_SEQUENCE_BODY_ZONE, "YELLOW")
        self.assertIn("rep.add(PAGE_SEQUENCE_BODY_ZONE", inspect.getsource(checker_module))

    def test_the_other_page_number_rules_stay_red(self):
        """ควบคุมเชิงลบ — ห้ามลากข้ออื่นของเลขหน้าเป็นสีส้มไปด้วย

        ชนิดเลขหน้าผิด (ก ข ค ปนกับ i ii iii) และเลขหน้าอารบิกที่ไม่เริ่มที่บทที่ 1
        ยังเป็นสีแดง เจ้าหน้าที่สั่งเฉพาะเรื่อง "ความต่อเนื่อง"
        """
        self.assertNotIn("failure_zone", RULE_CATALOG["PAGE.NUMBERING"])
        source = inspect.getsource(checker_module)
        for phrase in ('f"มีเลขหน้าเป็น{found_names} ',
                       '"เลขหน้าอารบิกต้องเริ่มที่ 1 ณ บทที่ 1"'):
            before = source.split(phrase, 1)[0][-220:]
            self.assertIn('rep.add("RED"', before, phrase)


class FrontPageNumberTests(unittest.TestCase):
    """เลขหน้าส่วนนำ: เล่มอังกฤษ=โรมัน เล่มไทย=พยัญชนะ และต้องเรียงต่อเนื่อง"""

    def _run(self, labels, style=None, start=1, stop=None, texts=None):
        rep = Report()
        page_labels = {i: lab for i, lab in enumerate(labels) if lab}
        _check_front_page_numbers(
            rep, page_labels,
            lambda i: (f"หน้า {page_labels[i]}" if page_labels.get(i)
                       else f"หน้าไม่ระบุเลข (แผ่นที่ {i + 1} ของไฟล์)"),
            start, len(labels) if stop is None else stop, style, page_texts=texts)
        return rep

    def test_label_order_by_style(self):
        self.assertEqual(_page_label_order("iii"), ("roman", 3))
        self.assertEqual(_page_label_order("ค"), ("thai", 3))
        self.assertEqual(_page_label_order("7"), ("arabic", 7))
        self.assertEqual(_page_label_order(""), (None, None))

    def test_expected_style_by_program_language(self):
        self.assertEqual(_expected_front_label_style("thai"), "thai")
        self.assertEqual(_expected_front_label_style("international"), "roman")
        # เล่ม thai_english ใช้ปก/หน้าลงนามอังกฤษ จึงเป็นเล่มอังกฤษ (ยืนยันจากเล่มจริง)
        self.assertEqual(_expected_front_label_style("thai_english"), "roman")
        self.assertIsNone(_expected_front_label_style(""))

    def test_english_book_roman_passes(self):
        rep = self._run(["", "i", "ii", "iii", "iv", "v"], style="roman")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_thai_book_thai_letters_pass(self):
        rep = self._run(["", "ก", "ข", "ค", "ง", "จ"], style="thai")
        self.assertEqual(rep.zones["RED"], [])

    def test_thai_book_using_roman_is_flagged(self):
        rep = self._run(["", "i", "ii", "iii"], style="thai")
        reds = [i for i in rep.zones["RED"]]
        self.assertEqual(len(reds), 1)
        self.assertIn("เลขโรมัน", reds[0]["found"])
        self.assertIn("เล่มหลักสูตรไทย", reds[0]["expected"])
        self.assertIn("พยัญชนะไทย", reds[0]["expected"])

    def test_english_book_using_thai_letters_is_flagged(self):
        rep = self._run(["", "ก", "ข", "ค"], style="roman")
        reds = [i for i in rep.zones["RED"]]
        self.assertEqual(len(reds), 1)
        self.assertIn("พยัญชนะไทย", reds[0]["found"])
        self.assertIn("เล่มภาษาอังกฤษ", reds[0]["expected"])

    def test_duplicate_labels_reported_once(self):
        # เล่มจริง (ไทย) ที่พบ: ค, ค, ค, ง, จ — ต้องรวมเป็นข้อความเดียว ไม่ฟ้องทีละคู่
        rep = self._run(["", "ค", "ค", "ค", "ง", "จ"], style="thai")
        # ข้อความต่อเนื่องของเลขหน้าส่วนนำเป็นสีส้ม (เจ้าหน้าที่สั่ง ก.ย. 2569)
        found = [i["found"] for i in rep.zones[checker_module.PAGE_SEQUENCE_ZONE]]
        self.assertEqual(len(found), 1)
        self.assertIn('ถูกใช้ซ้ำ 3 หน้า', found[0])

    def test_skipped_label_reported(self):
        rep = self._run(["", "i", "ii", "v", "vi"], style="roman")
        found = [i["found"] for i in rep.zones[checker_module.PAGE_SEQUENCE_ZONE]]
        self.assertEqual(len(found), 1)
        # อัปเดต 1.8.2: บอกเลขที่ขาดเป็นชนิดของเล่ม (เดิม 'กระโดดจาก "ii" ไป "v"')
        self.assertIn('ข้ามเลขหน้า iii–iv (จาก "ii" ไป "v")', found[0])

    def test_arabic_in_front_matter_flagged(self):
        rep = self._run(["", "i", "ii", "3", "4"], style="roman")
        reds = [i["found"] for i in rep.zones["RED"]]
        self.assertTrue(any("เลขอารบิก" in r for r in reds))

    def test_arabic_flagged_even_without_program_language(self):
        # ไม่รู้ภาษาเล่ม แต่อารบิกในส่วนนำผิดแน่นอน
        rep = self._run(["", "1", "2", "3"])
        self.assertTrue(any("เลขอารบิก" in i["found"] for i in rep.zones["RED"]))

    def test_mixed_styles_flagged_without_program_language(self):
        rep = self._run(["", "i", "ii", "ค"])
        reds = [i for i in rep.zones["RED"]]
        self.assertEqual(len(reds), 1)
        self.assertIn("พยัญชนะไทย", reds[0]["found"])

    def test_unreadable_label_is_orange_not_red(self):
        """หน้าที่ดึงข้อความไม่ได้เลย = หน้าภาพ/สแกน ระบบไม่รู้ว่าพิมพ์เลขไว้ไหม"""
        rep = self._run(["", "i", "ii", "", "iv"], style="roman",
                        texts=["ปก", "หน้า i", "หน้า ii", "", "หน้า iv"])
        self.assertEqual(rep.zones["RED"], [])
        self.assertTrue(any("ระบบอ่านเลขหน้าไม่ได้" in i["found"]
                            for i in rep.zones["ORANGE"]))

    def test_page_with_text_but_no_number_is_a_defect(self):
        """หน้าที่มีข้อความแต่ไม่มีบรรทัดเลขหน้า = เล่มไม่ได้ใส่เลขหน้ามาจริง ฟันธงได้

        เจ้าหน้าที่สั่งว่า "อย่าทำให้การตรวจเพี้ยนเพราะหาเลขหน้าไม่เจอ ให้บอกว่า
        เลขหน้าผิด และดำเนินการตามกฎ"
        """
        rep = self._run(["", "i", "ii", "", "iv"], style="roman",
                        texts=["ปก", "หน้า i", "หน้า ii", "มีเนื้อความแต่ไม่มีเลขหน้า", "หน้า iv"])
        reds = [i["found"] for i in rep.zones["RED"]]
        self.assertEqual(len(reds), 1)
        self.assertIn("ไม่ได้พิมพ์เลขหน้าไว้", reds[0])
        # ต้องบอกแผ่นที่ในไฟล์ ไม่งั้นเจ้าหน้าที่เปิดไปดูหน้านั้นไม่ถูก
        self.assertIn("แผ่นที่ 4 ของไฟล์", reds[0])

    def test_unreadable_page_does_not_silence_the_sequence_check(self):
        """หน้าที่คั่นอยู่ยังนับเป็นหนึ่งหน้า จึงยังฟันธงความต่อเนื่องได้

        เดิมเจอหน้าที่อ่านเลขไม่ได้แล้ว "ข้ามไปเลย" ทั้งช่วง เล่มที่เลขหน้าผิดจริง
        เลยรอดไปได้ทั้งที่ควรฟ้อง
        """
        # i, (อ่านไม่ออก), iii -> หน้าที่คั่นคือ ii พอดี ไม่ใช่การกระโดด
        ok = self._run(["", "i", "", "iii", "iv"], style="roman",
                       texts=["ปก", "หน้า i", "", "หน้า iii", "หน้า iv"])
        # กรองเฉพาะข้อความต่อเนื่อง — โซนส้มมีข้อ "อ่านเลขหน้าไม่ได้" ของหน้าที่คั่นอยู่ด้วย
        self.assertEqual([i["found"] for i in ok.zones[checker_module.PAGE_SEQUENCE_ZONE]
                          if "เลขหน้าไม่ต่อเนื่อง" in i["found"]], [])
        # i, (อ่านไม่ออก), v -> ต่อให้หน้าที่คั่นเป็น ii ก็ยังข้ามจาก ii ไป v อยู่ดี
        bad = self._run(["", "i", "", "v", "vi"], style="roman",
                        texts=["ปก", "หน้า i", "", "หน้า v", "หน้า vi"])
        # เลขที่ขาดคิดจากเลขที่ควรเป็น (หน้าที่คั่น = ii) จึงขาด iii–iv (อัปเดต 1.8.2)
        self.assertTrue(any('ข้ามเลขหน้า iii–iv (จาก "i" ไป "v")' in i["found"]
                            for i in bad.zones[checker_module.PAGE_SEQUENCE_ZONE]))

    def test_skipped_when_body_start_unknown(self):
        # ไม่รู้ว่าเนื้อหาเริ่มหน้าไหน = ไม่เดาขอบเขตส่วนนำ
        rep = Report()
        _check_front_page_numbers(rep, {1: "i"}, lambda i: "หน้า i", 1, None, "roman")
        self.assertEqual(rep.zones["RED"], [])


class ExamDatePerSignaturePageTests(unittest.TestCase):
    """วันที่สอบต้องตรวจแยกทีละหน้าลงนาม ไม่ใช่รวมข้อความสองหน้าแล้วค้นครั้งเดียว"""

    def _run(self, pages_text, sig_pages=(1, 2), exam_date="5 พฤษภาคม 2569"):
        rep = Report()
        _check_exam_date(rep, exam_date, list(sig_pages), pages_text,
                         lambda i: f"หน้า {i}")
        return rep

    def test_correct_date_on_both_pages_passes(self):
        page = "วันที่ 5 พฤษภาคม พ.ศ. 2569"
        rep = self._run(["ปก", page, page])
        self.assertEqual(rep.zones["RED"], [])
        statuses = [c["status"] for g in rep.verification for c in g["checks"]]
        self.assertEqual(statuses, ["pass", "pass"])

    def test_wrong_date_on_second_page_is_caught(self):
        rep = self._run(["ปก", "วันที่ 5 พฤษภาคม พ.ศ. 2569",
                         "วันที่ 6 พฤษภาคม พ.ศ. 2569"])
        reds = [i for i in rep.zones["RED"]]
        self.assertEqual(len(reds), 1)
        self.assertIn("หน้าลงนาม 2", reds[0]["location"])
        self.assertIn("6 พฤษภาคม", reds[0]["found"])

    def test_missing_date_reports_not_found(self):
        rep = self._run(["ปก", "วันที่ 5 พฤษภาคม พ.ศ. 2569", "ไม่มีวันที่บนหน้านี้"])
        self.assertIn("ไม่พบวันที่สอบ", rep.zones["RED"][0]["found"])

    def test_no_signature_page_is_pending_not_red(self):
        rep = self._run(["ปก"], sig_pages=())
        self.assertEqual(rep.zones["RED"], [])
        # ไม่มีหน้าลงนาม = ไม่ได้ตรวจ (หน้าที่ขาดถูกฟ้องในกฎของมันเอง) ไม่ใช่ "รอยืนยัน"
        # ซึ่งหมายถึงมีการ์ดส้มให้กด (ก.ย. 2569 ป้ายในตารางต้องตรงกับสีการ์ด)
        self.assertEqual(rep.verification[0]["checks"][0]["status"], "skipped")


class CoverYearLineTests(unittest.TestCase):
    """ปีบนหน้าปกต้องอยู่ในบรรทัดปีของตัวเอง ไม่ใช่พบเลขปีที่ไหนก็ได้บนหน้า"""

    def _run(self, cover, year="2569"):
        rep = Report()
        _check_cover_year(rep, year, cover)
        return rep

    def test_standalone_year_line_passes(self):
        rep = self._run("ชื่อเรื่อง\nบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล\n2569\nลิขสิทธิ์ฯ")
        self.assertEqual(rep.zones["RED"], [])

    def test_buddhist_era_prefix_allowed(self):
        rep = self._run("ชื่อเรื่อง\nพ.ศ. 2569\nลิขสิทธิ์ฯ")
        self.assertEqual(rep.zones["RED"], [])

    def test_year_only_inside_title_is_flagged(self):
        rep = self._run("การประเมินผลกระทบ พ.ศ. 2569 ของโครงการ\nบัณฑิตวิทยาลัย")
        self.assertIn("ไม่ได้อยู่ในบรรทัดปีของตัวเอง", rep.zones["RED"][0]["found"])

    def test_the_summary_keeps_both_year_shapes(self):
        """ข้อความสรุปพิมพ์ทั้งประโยค ไม่ย่อเหลือ 'ต้องแก้เป็น "พ.ศ. 2569"' (อัปเดต 1.17.3)"""
        [issue] = self._run("การประเมินผลกระทบ พ.ศ. 2569 ของโครงการ\nบัณฑิตวิทยาลัย").zones["RED"]
        expected = 'หน้าปกต้องมีบรรทัดปี เช่น "2569" หรือ "พ.ศ. 2569" โดยไม่มีข้อความอื่นในบรรทัดนั้น'
        self.assertEqual(issue["expected"], expected)
        self.assertEqual(checker_module._corrected_value(issue), "")
        self.assertEqual(checker_module._summary_sentence(issue).splitlines()[-1].strip(), expected)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(expected, pairs),
                         'The cover must have a year line such as "2569" or "พ.ศ. 2569", with no other text on that line')

    def test_missing_year_is_flagged(self):
        rep = self._run("ชื่อเรื่อง\nบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล")
        self.assertIn("ไม่พบปี 2569", rep.zones["RED"][0]["found"])

    def test_english_cover_year(self):
        rep = self._run("A THESIS ...\nMAHIDOL UNIVERSITY\n2026\nCOPYRIGHT", year="2026")
        self.assertEqual(rep.zones["RED"], [])

    def test_wrong_year_says_what_it_is_and_what_it_must_be(self):
        """เล่มพิมพ์ปีอื่น — บอกว่าเล่มเขียนปีอะไร และต้องแก้เป็นปีอะไร (เจ้าหน้าที่สั่ง 19 ต.ค. 2569)"""
        rep = self._run("MAHIDOL UNIVERSITY\n2026\nCOPYRIGHT", year="2023")
        issue = rep.zones["RED"][0]
        self.assertEqual(issue["found"], 'ปีบนหน้าปกในเล่มเขียนว่า "2026"')
        self.assertEqual(checker_module._summary_sentence(issue).splitlines()[-1].strip(),
                         'ต้องแก้เป็น "2023" โดยอ้างอิงจากปีที่มีผลสอบผ่าน')

    def test_wrong_buddhist_year_keeps_prefix(self):
        rep = self._run("บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล\nพ.ศ. 2566\nลิขสิทธิ์ฯ")
        self.assertIn('"พ.ศ. 2566"', rep.zones["RED"][0]["found"])


class ReportQuestionsOct19Tests(unittest.TestCase):
    """เจ้าหน้าที่ทักผลตรวจเล่มจริง 19 ต.ค. 2569 (หน้าปก/หน้าลงนาม เล่มอังกฤษ)"""

    _COVER = ("A STUDY OF COMMUNITY HEALTH NETWORKS:\n"
              "CO-OPERATION UNDER THE PANDEMIC SITUATION\n"
              "IN THAILAND\n"
              "{name}"
              "A THESIS SUBMITTED IN PARTIAL FULFILLMENT\n")
    _TITLE = "A STUDY OF COMMUNITY HEALTH NETWORKS: CO-OPERATION UNDER THE PANDEMIC SITUATION IN THAILAND"

    def test_name_slot_is_never_part_of_the_cover_title(self):
        """ช่องชื่อตาม template (บรรทัดก่อน A THESIS SUBMITTED) ไม่ใช่ชื่อเรื่อง ไม่ว่าชื่อจะสะกดอย่างไร
        (เจ้าหน้าที่สั่ง 19 ต.ค. 2569 — ไม่ใช้ความคล้ายกับชื่อนักศึกษาเป็นเกณฑ์)"""
        for printed in ("SOMCHAI JAIDEEKUL", "JOHN DOE", "PLACEHOLDER NAME"):
            with self.subTest(printed=printed):
                title = printed_title(self._COVER.format(name=printed + "\n"),
                                      "SOMCHAI JAIDEE", self._TITLE)
                self.assertTrue(title.endswith("IN THAILAND"), title)
                self.assertNotIn(printed, title)

    def test_cover_without_a_name_keeps_its_last_title_line(self):
        title = printed_title(self._COVER.format(name=""), "SOMCHAI JAIDEE", self._TITLE)
        self.assertTrue(title.endswith("IN THAILAND"), title)

    def test_degree_line_stops_at_the_date_template_line(self):
        """บรรทัดถัดจากชื่อปริญญาบนหน้าลงนามขึ้นต้นด้วย "on" / "วันที่" ตาม template — วันที่จะเขียนแบบไหนก็แยกได้"""
        for date_line in ("on 1 June, 2024", "on June 1, 2024", "on the 1st day of June 2024",
                          "on 01/06/2024"):
            with self.subTest(date_line=date_line):
                page = ("was submitted to the Faculty of Graduate Studies, Mahidol University\n"
                        "for the degree of Doctor of Philosophy\n"
                        f"{date_line}\n"
                        "Thesis Advisory Committees\n")
                got = closest_degree_line(page, "Doctor of Philosophy (Public Policy and Management)")
                self.assertEqual(got, "Doctor of Philosophy")

    def test_a_book_without_signature_pages_says_so_plainly(self):
        """เล่มที่ข้ามจากปกไปกิตติกรรมประกาศเลย — เดิมขึ้น "พบหน้าลงนาม 0 หน้า" ซึ่งอ่านไม่รู้เรื่อง"""
        for style, labels in (("thai", "ก - ข"), ("roman", "i - ii"), (None, "i - ii หรือ ก - ข")):
            rep = Report()
            checker_module._report_signature_page_count(rep, [], [], style)
            [issue] = rep.zones["RED"]
            self.assertEqual(issue["found"], "ไม่พบหน้าลงนามในเล่ม")
            self.assertEqual(issue["expected"], f"ต้องมีหน้าลงนาม 2 หน้า (หน้า {labels}) ต่อจากหน้าปก "
                                                "คือ หน้าคณะกรรมการที่ปรึกษา และหน้าคณะกรรมการสอบ")
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("_report_signature_page_count(rep, sig_pages, scanned_sig, front_label_style)", source)
        self.assertNotIn('"ต้องมี 2 หน้า (Advisory + Examination)",', source)

    def test_international_book_with_thai_abstract_uses_staff_wording(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('"ต้องมีเพียงบทคัดย่อภาษาอังกฤษเท่านั้น ให้ลบบทคัดย่อไทยออก"', source)
        self.assertNotIn('"หลักสูตรนานาชาติใช้บทคัดย่ออังกฤษเท่านั้น",', source)

    def test_title_points_to_word_with_different_dash_and_case(self):
        """ขีดต่างแบบไม่นับ (20 ต.ค. 2569) — เหลือชี้แค่ตัวพิมพ์เล็ก-ใหญ่ โดยยกคำตามที่เล่มพิมพ์"""
        found = "NETWORK BY CO–OPERATION UNDER THE PANDEMIC"
        expected = "NETWORK BY Co-OPERATION UNDER THE PANDEMIC"
        compared = checker_module.compare_values(found, expected, "title")
        self.assertEqual(compared["status"], "case")
        detail = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, expected)
        self.assertEqual(detail.fix_steps,
                         ('ให้แก้ตัวพิมพ์เล็ก-ใหญ่ "CO–OPERATION" เป็น "Co-OPERATION"',))

    def test_every_kind_of_dash_counts_as_the_same_dash(self):
        """เจ้าหน้าที่สั่ง (20 ต.ค. 2569): ขีดสั้นหรือยาวต่างกันตามภาษา/ฟอนต์ แต่คือขีดเหมือนกัน"""
        expected = "A STUDY OF Co-OPERATION IN THAILAND"
        page = "A STUDY OF Co{d}OPERATION IN THAILAND\nNAME\nA THESIS SUBMITTED"
        for dash in ("-", " - ", "\u2010", "\u2011", "\u2012", "\u2013", " \u2013 ", "\u2014",
                     "\u2015", "\u2212", "\uFF0D"):
            with self.subTest(dash=dash):
                compared = checker_module.compare_reference_text(page.format(d=dash), expected, "title")
                self.assertEqual(compared["status"], "exact")
                self.assertEqual(checker_module.compare_values(
                    f"A STUDY OF Co{dash.strip()}OPERATION IN THAILAND", expected, "title")["status"], "exact")
        # ตัวอักษรที่ต่างจริงยังนับเป็นความต่างเหมือนเดิม
        self.assertNotEqual(checker_module.compare_values(
            "A STUDY OF Ko-OPERATION IN THAILAND", expected, "title")["status"], "exact")

    def test_signature_name_fix_is_in_sentence_case(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("shown_name = core_name", 1)[1][:600]
        self.assertIn('_STUDENT_NAME_STYLE[spot_kind][0] == "upper"', block)
        self.assertIn("person_name_sentence_case(core_name)", block)
        self.assertEqual(checker_module.person_name_sentence_case("SOMCHAI JAIDEE"),
                         "Somchai Jaidee")


class HeaderOnlyPageNumberTests(unittest.TestCase):
    """หัวกระดาษส่วนเนื้อหา/ส่วนท้าย ต้องมีเพียงเลขหน้าอารบิก ไม่มี running head/ชื่อบท"""

    class _Page:
        def __init__(self, height, words):
            self.height = height
            self._words = words

        def extract_words(self, *a, **k):
            return self._words

    def test_header_with_only_page_number_is_clean(self):
        page = self._Page(841.9, [
            {"text": "23", "top": 48.7},          # เลขหน้ามุมบนขวา
            {"text": "CHAPTER", "top": 86.9},      # เนื้อความอยู่ต่ำกว่าแถบหัวกระดาษ
        ])
        self.assertEqual(header_extra_text(page), "")

    def test_running_head_in_header_is_flagged(self):
        page = self._Page(841.9, [
            {"text": "Chapter", "top": 49}, {"text": "3", "top": 49},
            {"text": "Methodology", "top": 49}, {"text": "42", "top": 49},
            {"text": "bodytext", "top": 120},
        ])
        extra = header_extra_text(page)
        self.assertIn("Chapter", extra)
        self.assertIn("Methodology", extra)
        self.assertNotIn("42", extra)   # เลขหน้าไม่นับเป็นข้อความเกิน

    def test_body_text_below_header_band_is_ignored(self):
        page = self._Page(841.9, [{"text": "Introduction", "top": 90}])
        self.assertEqual(header_extra_text(page), "")

    def test_front_matter_page_labels_count_as_other_text(self):
        """หัวกระดาษส่วนเนื้อหา/ส่วนท้ายรับเฉพาะเลขอารบิก — เลขโรมัน/พยัญชนะไทยไม่ใช่
        (เจ้าหน้าที่สั่ง 15 ต.ค. 2569)"""
        for label in ("iv", "XII", "ก", "ฉ"):
            with self.subTest(label=label):
                page = self._Page(841.9, [{"text": label, "top": 48.7}])
                self.assertEqual(header_extra_text(page), label)

    def test_front_matter_header_allows_only_its_page_label(self):
        """ส่วนนำ: เลขหน้าต้องเป็น ก ข ค หรือ i ii iii ข้อความอื่นที่ปนมาต้องแจ้ง
        (เจ้าหน้าที่สั่ง 15 ต.ค. 2569)"""
        for label in ("ii", "IV", "ค"):
            with self.subTest(label=label):
                page = self._Page(841.9, [{"text": label, "top": 36.8}])
                self.assertEqual(header_extra_text(page, front=True), "")
        page = self._Page(841.9, [
            {"text": "บัณฑิตวิทยาลัย", "top": 36.8}, {"text": "ค", "top": 36.8},
            {"text": "บทคัดย่อ", "top": 120},   # เนื้อความต่ำกว่าแถบหัวกระดาษ
        ])
        self.assertEqual(header_extra_text(page, front=True), "บัณฑิตวิทยาลัย")
        # เลขอารบิกไม่ใช่เลขหน้าของส่วนนำ
        page = self._Page(841.9, [{"text": "3", "top": 36.8}])
        self.assertEqual(header_extra_text(page, front=True), "3")

    def test_front_matter_header_follows_book_language(self):
        """เล่มหลักสูตรไทยรับเฉพาะ ก ข ค เล่มอังกฤษรับเฉพาะ i ii iii
        (เจ้าหน้าที่สั่ง 15 ต.ค. 2569 "หัวกระดาษให้เฉพาะของแต่ละภาษา")"""
        cases = (("thai", "ค", ""), ("thai", "iii", "iii"),
                 ("roman", "iii", ""), ("roman", "ค", "ค"))
        for style, label, extra in cases:
            with self.subTest(style=style, label=label):
                page = self._Page(841.9, [{"text": label, "top": 36.8}])
                self.assertEqual(
                    header_extra_text(page, front=True, front_style=style), extra)

    def test_front_matter_message_names_only_the_books_labels(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("header_spans = (", 1)[0][-900:]
        self.assertIn('{"thai": "ก ข ค", "roman": "i ii iii"}', block)

    def test_arabic_page_number_alone_is_clean(self):
        for label in ("1", "57", "1024"):
            with self.subTest(label=label):
                page = self._Page(841.9, [{"text": label, "top": 48.7}])
                self.assertEqual(header_extra_text(page), "")


class SignatureDateTests(unittest.TestCase):
    """วันที่สอบบนหน้าลงนามที่ไม่ตรงระบบ ต้องแยกจาก "ไม่พบวันที่" และบอกวันที่ถูก"""

    def test_extracts_english_date(self):
        self.assertEqual(
            find_signature_date("was submitted ...\non 26 June 2026\nCommittees"),
            "26 June 2026")

    def test_extracts_thai_date_with_buddhist_era(self):
        self.assertEqual(
            find_signature_date("ปริญญา...\nวันที่ 11 พฤษภาคม พ.ศ. 2569\nคณะกรรมการ"),
            "11 พฤษภาคม พ.ศ. 2569")

    def test_returns_empty_when_no_date(self):
        self.assertEqual(find_signature_date("no date printed on this page"), "")


class PlainSummaryProseTests(unittest.TestCase):
    """สรุปคัดลอกได้ต้องเป็นประโยคภาษาคน ไล่เลขทุกจุด ไม่มี '-'/'→' และรวมรายการซ้ำ"""

    def _report(self, red):
        return {"verdict": "ไม่ผ่าน", "issues_by_zone": {"RED": red}}

    def test_summary_is_numbered_prose_without_symbols(self):
        report = self._report([{
            "part": "front_matter", "location": "สารบัญ (หน้า viii) บทที่ 3",
            "found": 'ชื่อบทในสารบัญพิมพ์ผิดเล็กน้อย (typo, ความใกล้เคียง 0.97): '
                     '"RESEARCH METHODLOGY" ต่างที่ "METHODLOGY" ต้องเป็น "METHODOLOGY"',
            "expected": 'ควรเป็น "RESEARCH METHODOLOGY"', "fix": "แก้การสะกด",
        }])
        text = plain_summary(report)
        # หนึ่งจุด = สามบรรทัด: อยู่หน้าไหน / อะไรผิด / ต้องแก้เป็นอะไร
        self.assertIn("1. สารบัญ (หน้า viii) บทที่ 3\n", text)
        self.assertIn('ต่างที่ "METHODLOGY"', text)
        self.assertIn('ต้องแก้เป็น "RESEARCH METHODOLOGY"', text)
        # ค่าที่ถูกต้องต้องบอกครั้งเดียว ไม่ใช่ทั้งในท่อน "พบ" และท่อน "ต้องแก้เป็น"
        self.assertEqual(text.count("RESEARCH METHODOLOGY"), 1)
        self.assertNotIn('ต้องเป็น "METHODOLOGY"', text)
        # ห้ามมีเครื่องหมายนำรายการหรือลูกศร และไม่หลงเหลือ (typo, ...)
        self.assertNotIn("- ", text)
        self.assertNotIn("→", text)
        self.assertNotIn("typo", text)
        self.assertNotIn("[", text)

    def test_summary_does_not_repeat_the_section_name(self):
        """ข้อที่ตำแหน่งเป็นชื่อส่วนเปล่า ๆ ต้องไม่พิมพ์ชื่อส่วนซ้ำกับหัวข้อกลุ่มบรรทัดบน

        เจ้าหน้าที่ทักว่า "คำมันดูซ้ำซ้อนไหม" จากข้อที่ขึ้นว่า
            ส่วนนำ
            6. ส่วนนำ
               เลขหน้าส่วนนำไม่ต่อเนื่อง: ...
               เลขหน้าส่วนนำต้องเรียงต่อเนื่อง...
        คำว่า "ส่วนนำ" โผล่ 4 ครั้งในข้อเดียว
        """
        report = self._report([{
            "part": "front_matter", "location": "ส่วนนำ",
            "found": 'เลขหน้าไม่ต่อเนื่อง: กระโดดจาก "iv" ไป "iii"',
            "expected": "เลขหน้าต้องเรียงต่อเนื่องทีละหน้า ไม่ซ้ำ ไม่ข้าม", "fix": "",
        }])
        text = plain_summary(report)
        self.assertEqual(text.count("ส่วนนำ"), 1, f"ชื่อส่วนซ้ำ:\n{text}")
        self.assertIn('1. เลขหน้าไม่ต่อเนื่อง', text)

    def test_summary_keeps_the_location_when_it_adds_information(self):
        """ตำแหน่งที่บอกหน้าเจาะจง ต้องยังพิมพ์ไว้ ไม่ใช่ตัดทิ้งเพราะอยู่ในกลุ่มเดียวกัน"""
        report = self._report([{
            "part": "front_matter", "location": "สารบัญ (หน้า viii) บทที่ 6",
            "found": 'ชื่อบทในเล่มเขียนว่า "CONCLUSION AND RECOMMENDATONS"',
            "expected": 'ตามประกาศ 2569 ควรเป็น "CONCLUSION AND RECOMMENDATIONS"', "fix": "",
        }])
        self.assertIn("1. สารบัญ (หน้า viii) บทที่ 6\n", plain_summary(report))

    def test_summary_carries_no_decorative_symbols(self):
        """ข้อความสรุปถูกคัดลอกไปวางใน Word/อีเมล — สัญลักษณ์ตกแต่งกลายเป็นตัวประหลาด

        เจ้าหน้าที่เจอ ' · ' ที่เคยใช้คั่นสองท่อน กลายเป็นรูปโทรศัพท์ตอนวางในโปรแกรมอื่น
        (ฟอนต์ไทยไม่มี glyph นั้น จึงหยิบตัวอื่นมาแทน) จึงห้ามมีสัญลักษณ์พวกนี้เลย
        """
        report = self._report([{
            "part": "front_matter", "location": "บทคัดย่อภาษาอังกฤษ (หน้า iv)",
            "found": 'ชื่อปริญญาแบบย่อในเล่มเขียนว่า "DOCTOR OF PHILOSOPHY"',
            "expected": 'ต้องเป็น "Ph.D. (TROPICAL MEDICINE)" ตามรูปแบบชื่อย่อ',
            "fix": "",
        }])
        text = plain_summary(report)
        for symbol in ("·", "—", "–", "→", "↔", "•", "≤", "✆"):
            self.assertNotIn(symbol, text, f"ยังมีสัญลักษณ์ {symbol} ในข้อความสรุป")

    def test_same_fix_reported_twice_is_merged(self):
        # ชื่อบทเดียวกันในเนื้อหา ถูกรายงานทั้งตอนเทียบสารบัญและเทียบประกาศ = จุดเดียว
        dup = [{
            "part": "body", "location": "บทที่ 2 (หน้า 6)",
            "found": 'ชื่อบทในเนื้อหาพิมพ์ผิดเล็กน้อย: "LITTERATURE REVIEW" '
                     '— ต่างที่ "LITTERATURE" → "LITERATURE"',
            "expected": 'ต้องสะกดตรงกับชื่อบทในสารบัญ: "LITERATURE REVIEW"', "fix": "",
        }, {
            "part": "body", "location": "บทที่ 2 (หน้า 6)",
            "found": 'ชื่อบทในเนื้อหาพิมพ์ผิดเล็กน้อย: "LITTERATURE REVIEW" '
                     '— ต่างที่ "LITTERATURE" → "LITERATURE"',
            "expected": 'ตามประกาศ 2569 ควรเป็น "LITERATURE REVIEW"', "fix": "",
        }]
        text = plain_summary(self._report(dup))
        self.assertIn("ทั้งหมด 1 จุด", text)
        self.assertEqual(text.count("บทที่ 2 (หน้า 6)"), 1)

    def test_same_typo_in_toc_and_body_stays_two_points(self):
        # ตำแหน่งต่างกัน (สารบัญ vs เนื้อหา) แม้ค่าที่ต้องแก้เหมือนกัน = สองจุดจริง
        items = [{
            "part": "front_matter", "location": "สารบัญ (หน้า viii) บทที่ 3",
            "found": 'ชื่อบทในสารบัญพิมพ์ผิดเล็กน้อย: "RESEARCH METHODLOGY"',
            "expected": 'ควรเป็น "RESEARCH METHODOLOGY"', "fix": "",
        }, {
            "part": "body", "location": "บทที่ 3 (หน้า 23)",
            "found": 'ชื่อบทในเนื้อหาพิมพ์ผิดเล็กน้อย: "RESEARCH METHODLOGY"',
            "expected": 'ตามประกาศ 2569 ควรเป็น "RESEARCH METHODOLOGY"', "fix": "",
        }]
        text = plain_summary(self._report(items))
        self.assertIn("ทั้งหมด 2 จุด", text)
        self.assertIn("2.", text)

    def test_no_issues_message(self):
        text = plain_summary({"verdict": "ผ่าน", "issues_by_zone": {"RED": []}})
        self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text)

    def test_a_book_to_fix_opens_with_the_fix_line_not_the_result_line(self):
        """เจ้าหน้าที่สั่ง (7 ต.ค. 2569) กรณีไม่ผ่าน "ตัดคำว่า ผลการตรวจ ไม่ผ่าน ออก
        ให้ขึ้นว่า กรุณาแก้ไข.... ไปเลย" — ส่วนอื่นของข้อความเหมือนเดิมทุกบรรทัด
        """
        items = [{"part": "cover", "location": "หน้าปก", "found": "ชื่อเรื่องไม่ตรง",
                  "expected": "", "fix": ""}]
        text = plain_summary(self._report(items))
        self.assertEqual(text.split(NEWLINE)[:2], ["กรุณาแก้ไขทั้งหมด 1 จุด ดังต่อไปนี้", ""])
        self.assertNotIn("ผลการตรวจ", text)
        self.assertNotIn("ไม่ผ่าน", text)

    def test_the_result_line_goes_only_when_the_fix_line_replaces_it(self):
        """ผลตรวจ "ไม่ผ่าน" ที่ไม่มีจุดให้แก้สักจุด (report ที่ส่งมาพร้อม verdict ของตัวเอง
        ไม่เกิดกับเล่มจริง) ยังต้องมีบรรทัดผลตรวจ ถ้าตัดตามผลตรวจอย่างเดียว ข้อความจะเหลือแค่
        "ไม่พบจุดที่ต้องแก้ไข" ซึ่งอ่านว่าจบแล้ว ทั้งที่ผลตรวจคือไม่ผ่าน
        """
        report = {"verdict": "ไม่ผ่าน",
                  "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}
        self.assertEqual(plain_summary(report),
                         "ผลการตรวจ: ไม่ผ่าน" + NEWLINE + NEWLINE + "ไม่พบจุดที่ต้องแก้ไข")
        # เล่มที่ยังรอยืนยันก็ยังขึ้นต้นด้วยบรรทัดผลตรวจเหมือนเดิม
        pending = {"verdict": "รอยืนยัน", "issues_by_zone": {"RED": [], "ORANGE": [{
            "part": "front_matter", "location": "สารบัญ (หน้า ฉ)", "found": "อ่านไม่ออก",
            "expected": "", "fix": ""}], "YELLOW": []}}
        self.assertTrue(plain_summary(pending).startswith("ผลการตรวจ: รอยืนยัน" + NEWLINE))

    def test_an_unpressed_orange_is_listed_as_pending_not_as_a_fix(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569): "สีส้มที่ยังไม่ได้กด จะเข้าว่ารอยืนยัน"

        ของเดิมปนอยู่กลุ่ม "กรุณาแก้ไข" หัวรายงานจึงเขียน "ต้องแก้ 0" คู่กับข้อความสรุปที่
        เขียนว่า "กรุณาแก้ไข 1 จุด" ทั้งที่เจ้าหน้าที่ยังไม่ได้ยืนยัน
        """
        report = {"verdict": "รอยืนยัน", "issues_by_zone": {"RED": [], "ORANGE": [{
            "part": "front_matter", "location": "สารบัญ (หน้า ฉ) เทียบกับ บทที่ 3 (หน้า 45)",
            "found": "สารบัญระบุหน้า 42 แต่บทอยู่จริงหน้า 45",
            "expected": "เลขหน้าบทในสารบัญควรเป็น 45", "fix": "",
        }], "YELLOW": []}}
        text = plain_summary(report)
        self.assertNotIn("กรุณาแก้ไข", text)
        self.assertIn("รอยืนยัน 1 จุด ดังต่อไปนี้", text)
        self.assertIn("สารบัญระบุหน้า 42 แต่บทอยู่จริงหน้า 45", text)
        # จัดกลุ่มตามส่วนของเล่ม (สารบัญ) เหมือนกลุ่มกรุณาแก้ไข
        self.assertIn("\nสารบัญ\n1.", text)
        self.assertNotIn("ไม่พบจุดที่ต้องแก้ไข", text)

    def test_orange_dropped_when_staff_passes_it(self):
        report = {"verdict": "รอยืนยัน", "issues_by_zone": {"RED": [], "ORANGE": [{
            "part": "front_matter", "location": "สารบัญ (หน้า ฉ) เทียบกับ บทที่ 3 (หน้า 45)",
            "found": "สารบัญระบุหน้า 42 แต่บทอยู่จริงหน้า 45",
            "expected": "เลขหน้าบทในสารบัญควรเป็น 45", "fix": "",
        }], "YELLOW": []}}
        text = plain_summary(report, passed=["ORANGE:0"])
        self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text)

    def test_yellow_only_enters_when_staff_fails_it(self):
        report = {"verdict": "ผ่าน", "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": [{
            "part": "body/end", "location": "หน้า 40",
            "found": "พบหน้าที่ระบบดึงข้อความไม่ได้", "expected": "", "fix": "ตรวจด้วยตา",
        }]}}
        self.assertNotIn("กรุณาแก้ไขทั้งหมด", plain_summary(report))
        self.assertIn("ทั้งหมด 1 จุด", plain_summary(report, failed=["YELLOW:0"]))


class DegreeLineIsNotConfusedWithCommitteeQualifications(unittest.TestCase):
    """ชื่อปริญญาต้องไม่ถูกอ่านเป็นคุณวุฒิของอาจารย์

    คุณวุฒิใต้ชื่อกรรมการใช้ตัวย่อชุดเดียวกับชื่อปริญญา (Ph.D. / ปร.ด.) และมักมี
    สาขาในวงเล็บครบ ตัวกรอง "วงเล็บครบ" จึงเคยเลือกบรรทัดของกรรมการแทน โดยเฉพาะ
    เล่มที่บรรทัดปริญญาลืมปิดวงเล็บ ข้อความจากเล่มจริงที่เจ้าหน้าที่ทักมา:
        ชื่อปริญญาแบบย่อในเล่มเขียนว่า "LIANGROKAPART, Ph.D., THANANYA WASUSRI, Ph.D."
    """

    # หน้าลงนาม 2 ของเล่มจริง — บรรทัดปริญญาลืมปิดวงเล็บ ส่วนคุณวุฒิกรรมการวงเล็บครบ
    SIGNATURE_PAGE = "\n".join([
        "ii", "Thesis", "entitled",
        "ANALYZING BARRIERS AND STRATEGIES FOR RAIL FREIGHT DIGITAL",
        "was submitted to the Faculty of Graduate Studies, Mahidol University",
        "for the degree of Doctor of Philosophy (Logistics and Engineering Management",
        "on 20 July 2026",
        "Thesis Examination Committees",
        "Chair",
        "…………………………………………………… ……………………………………………………",
        "Photsawi Sirisaranlak, Assoc. Prof. Walilak Atthirawong,",
        "Candidate Ph.D. (Manufacturing Engineering and Operations",
        "Management)",
    ])

    # หน้าบทคัดย่อของเล่มจริง — ไม่มีบรรทัดชื่อปริญญาแบบย่อเลย
    ABSTRACT_PAGE_WITHOUT_DEGREE = "\n".join([
        "iv",
        "ANALYZING BARRIERS AND STRATEGIES FOR RAIL FREIGHT DIGITAL",
        "TRANSFORMATION IN THAILAND",
        "PHOTSAWI SIRISARANLAK 6637642 EGLE/D",
        "THESIS ADVISORY COMMITTEE: DUANGPUN KRITCHANCHAI, Ph.D., JIRAPAN",
        "LIANGROKAPART, Ph.D., THANANYA WASUSRI, Ph.D.",
        "ABSTRACT",
        "Railways around the world are increasingly adopting digital technologies.",
    ])

    ABSTRACT_PAGE_WITH_DEGREE = ABSTRACT_PAGE_WITHOUT_DEGREE.replace(
        "THESIS ADVISORY COMMITTEE:",
        "Ph.D. (LOGISTICS AND ENGINEERING MANAGEMENT)\nTHESIS ADVISORY COMMITTEE:")

    def test_signature_page_reads_the_degree_line_not_a_member_qualification(self):
        got = closest_degree_line(
            self.SIGNATURE_PAGE,
            "Doctor of Philosophy (Logistics and Engineering Management)")
        self.assertIn("Doctor of Philosophy", got)
        self.assertNotIn("Manufacturing", got)

    def test_abstract_page_does_not_borrow_the_committee_line(self):
        got = closest_degree_line(self.ABSTRACT_PAGE_WITH_DEGREE,
                                  "Ph.D. (LOGISTICS AND ENGINEERING MANAGEMENT)")
        self.assertIn("LOGISTICS AND ENGINEERING MANAGEMENT", got)
        self.assertNotIn("LIANGROKAPART", got)

    def test_missing_degree_line_is_not_quoted_as_a_wrong_one(self):
        """ไม่มีบรรทัดชื่อปริญญา ต้องไม่ยกบรรทัดอื่นมาอ้างว่าเป็นชื่อปริญญา"""
        got = closest_degree_line(self.ABSTRACT_PAGE_WITHOUT_DEGREE,
                                  "Ph.D. (LOGISTICS AND ENGINEERING MANAGEMENT)")
        self.assertNotIn("LIANGROKAPART", got)
        self.assertFalse(_looks_like_degree_line(got),
                         f"ต้องรู้ว่าไม่ใช่บรรทัดชื่อปริญญา แต่ได้ {got!r}")

    def test_degree_line_shapes_are_recognised(self):
        for line in ("Ph.D. (LOGISTICS AND ENGINEERING MANAGEMENT)",
                     "M.Sc. (ORTHODONTICS)", "ปร.ด. (การพยาบาล)",
                     "Ph.D (TROPICAL MEDICINE)", "DEGREE M.Sc. (NURSING)"):
            self.assertTrue(_looks_like_degree_line(line), line)
        for line in ("PHOTSAWI SIRISARANLAK 6637642 EGLE/D", "ABSTRACT",
                     "TRANSFORMATION IN THAILAND", ""):
            self.assertFalse(_looks_like_degree_line(line), line)


class StudentIdMismatchSaysWhatTheBookPrinted(unittest.TestCase):
    """รหัสนักศึกษาผิดตัวเลข ต้องบอกว่าเล่มพิมพ์ว่าอะไร ไม่ใช่ "ไม่พบรหัสนักศึกษา"

    เล่มจริงพิมพ์ 6526627 แต่ข้อมูลอนุมัติเป็น 6536627 ต่างกันหลักเดียว ระบบเดิม
    บอกแค่ "ไม่พบรหัสนักศึกษา" เจ้าหน้าที่อ่านแล้วนึกว่าระบบหาไม่เจอ ทั้งที่รหัสพิมพ์
    อยู่ชัด ๆ แค่ผิดหนึ่งตัว — คนละเรื่องกับเล่มที่ไม่ได้ใส่รหัสมาเลย
    """

    THAI_PAGE = "\n".join([
        "ง",
        "อิทธิพลของความรอบรูในการเลี้ยงลูกดวยนมแม ระยะเวลาที่ลาคลอด",
        "เอมิกา หงสชั้น 6526627 NSMY/M",
        "พย.ม. (การพยาบาลเวชปฏิบัติชุมชน)",
    ])

    def test_finds_the_id_actually_printed(self):
        self.assertEqual(_closest_student_id(self.THAI_PAGE, "6536627 NSMY/M"),
                         "6526627 NSMY/M")

    def test_points_at_the_wrong_digits(self):
        printed = _closest_student_id(self.THAI_PAGE, "6536627 NSMY/M")
        self.assertIn('"6526627" ต้องเป็น "6536627"',
                      describe_diff(printed, "6536627 NSMY/M"))

    def test_page_without_any_id_returns_empty(self):
        """หน้าที่ไม่มีรหัสเลย ต้องคืนค่าว่าง เพื่อให้ยังบอกได้ว่า "ไม่พบ" ตามจริง"""
        self.assertEqual(_closest_student_id("เอมิกา หงสชั้น\nบทคัดยอ", "6536627 NSMY/M"), "")

    def test_picks_the_nearest_id_when_the_page_has_several(self):
        page = "ที่ปรึกษา 6412345 SHSS/D\nเอมิกา หงสชั้น 6526627 NSMY/M"
        self.assertEqual(_closest_student_id(page, "6536627 NSMY/M"), "6526627 NSMY/M")


class TitleIsQuotedAsPrintedNotAsTheClosestFragment(unittest.TestCase):
    """ชื่อเรื่องที่ยกมาต้องเป็นชื่อเรื่องตามที่พิมพ์จริง ไม่ใช่ช่วงที่ใกล้เคียงที่สุด

    ถ้าชื่อในเล่มกับในระบบเป็นคนละเรื่องกันจริง ๆ การหา "ช่วงที่ใกล้เคียงที่สุด"
    จะได้เศษข้อความมั่ว เล่มจริงเคยได้บรรทัดเนื้อความบทคัดย่อมาอ้างว่าเป็นชื่อเรื่อง
    """

    COVER = "\n".join([
        "SELECTION OF SMART WAREHOUSE PROCESSES FOR ROBOTIC",
        "PROCESS AUTOMATION IMPLEMENTATION: A HYBRID MULTI-",
        "CRITERIA DECISION-MAKING BASED ON BOCR FRAMEWORK",
        "CHANATASA MOUNGKHAODAENG",
        "A THESIS SUBMITTED IN PARTIAL FULFILLMENT",
        "OF THE REQUIREMENTS FOR THE DEGREE OF",
    ])
    SIGNATURE = "\n".join([
        "i", "Thesis", "entitled",
        "SELECTION OF SMART WAREHOUSE PROCESSES FOR ROBOTIC",
        "PROCESS AUTOMATION IMPLEMENTATION: A HYBRID MULTI-",
        "CRITERIA DECISION-MAKING BASED ON BOCR FRAMEWORK",
        "was submitted to the Faculty of Graduate Studies, Mahidol University",
    ])
    ABSTRACT = "\n".join([
        "iv",
        "SELECTION OF SMART WAREHOUSE PROCESSES FOR ROBOTIC PROCESS",
        "AUTOMATION IMPLEMENTATION: A HYBRID MULTI-CRITERIA DECISION-",
        "MAKING BASED ON BOCR FRAMEWORK",
        "CHANATASA MOUNGKHAODAENG 6537062 EGIE/M",
        "M.Eng. (LOGISTICS AND SUPPLY CHAIN)",
        "ABSTRACT",
        "This study aims to identify warehouse processes suitable for future",
        "implementation of Robotic Process Automation (RPA), and to establish a",
    ])
    # รอยตัดบรรทัดหลังขีดกลาง ("MULTI-" / "CRITERIA") ไม่มีช่องว่างจริงในเล่ม จึงต่อกันตรง ๆ
    # (ของเดิมต่อด้วยช่องว่างได้ "MULTI- CRITERIA" ซึ่งเล่มไม่ได้พิมพ์ — ดู _join_wrapped)
    FULL = ("SELECTION OF SMART WAREHOUSE PROCESSES FOR ROBOTIC "
            "PROCESS AUTOMATION IMPLEMENTATION: A HYBRID MULTI-"
            "CRITERIA DECISION-MAKING BASED ON BOCR FRAMEWORK")

    def test_cover_title_stops_at_the_author_name(self):
        self.assertEqual(printed_title(self.COVER, "CHANATASA MOUNGKHAODAENG"),
                         self.FULL)

    def test_signature_title_starts_after_entitled(self):
        got = printed_title(self.SIGNATURE, "CHANATASA MOUNGKHAODAENG")
        self.assertEqual(got, self.FULL)
        self.assertNotIn("Thesis", got)
        self.assertNotIn("was submitted", got)

    def test_abstract_title_does_not_take_a_body_sentence(self):
        got = printed_title(self.ABSTRACT, "CHANATASA MOUNGKHAODAENG")
        self.assertTrue(got.startswith("SELECTION OF SMART WAREHOUSE"), got)
        self.assertNotIn("This study aims", got)
        self.assertNotIn("6537062", got)

    def test_page_without_a_title_returns_empty_so_the_old_value_is_kept(self):
        self.assertEqual(printed_title("iv\nABSTRACT\nBody text here."), "")


class TocHeadingMustBeTableOfContents(unittest.TestCase):
    """หัวข้อหน้าสารบัญที่พิมพ์ผิด ต้องยังหาหน้าสารบัญเจอ แล้วฟ้องแยกว่าให้แก้หัวข้อ

    เล่มจริงพิมพ์ "CONTENT" ระบบจึงหาหน้าสารบัญไม่เจอทั้งชุด แล้วฟ้องผิดพ่วงมาอีก
    ("ไม่พบหน้าสารบัญ", "ภาคผนวกไม่อยู่ในสารบัญ", "บทคัดย่อไทยเกิน 2 หน้า")
    """

    def test_wrong_headings_are_still_recognised_as_a_toc(self):
        for heading in ("CONTENT", "CONTENTS"):
            self.assertIn(checker_module.norm(heading), checker_module.N_TOC, heading)
            self.assertIn(checker_module.norm(heading), checker_module.N_TOC_WRONG)

    def test_canonical_headings_are_not_flagged(self):
        for heading in ("TABLE OF CONTENTS", "สารบัญ"):
            self.assertIn(checker_module.norm(heading), checker_module.N_TOC, heading)
            self.assertNotIn(checker_module.norm(heading), checker_module.N_TOC_WRONG)


class TrArrayMustNotHaveHoles(unittest.TestCase):
    """ช่องว่างในอาร์เรย์ TR ทำให้การแปลพังทั้งก้อนแบบเงียบ ๆ

    JS ยอมให้เขียน [a, , b] ได้ โดยช่องกลางมีค่า undefined — ถ้าลบ entry ทิ้งแต่ลืม
    ลบคอมมา trWhole จะพังตอนอ่าน TR[i][0] ("Cannot read properties of undefined")
    หน้าเว็บไม่ขึ้น error ให้เห็น รู้อีกทีคือกดปุ่ม EN แล้วข้อความสรุปไม่ยอมแปล
    (เกิดขึ้นจริง ส.ค. 2569 ตอนถอดกฎที่เลิกใช้ออก 11 รายการ)

    ด่านเดิมจับไม่ได้ เพราะจำนวน entry กับจำนวน "[/" ลดลงเท่ากัน และวงเล็บยังสมดุล
    """

    GOOD = ("var TR = [\n"
            "  [/aaa/g, 'A'],\n"
            "  [/bbb/g, 'B'],\n"
            "  // คอมเมนต์คั่นระหว่าง entry ได้\n"
            "  [/ccc/g, 'C']\n"
            "];")

    def _problems(self, block):
        import tools.check_i18n as i18n
        return i18n.entry_separator_problems(block)

    def test_a_well_formed_array_has_no_problems(self):
        self.assertEqual(self._problems(self.GOOD), [])

    def test_a_hole_left_by_a_removed_entry_is_caught(self):
        block = self.GOOD.replace("  [/bbb/g, 'B'],", "  ,")
        problems = self._problems(block)
        self.assertEqual(len(problems), 1)
        self.assertIn("ช่องว่างในอาร์เรย์", problems[0][1])

    def test_a_missing_comma_is_caught(self):
        block = self.GOOD.replace("[/aaa/g, 'A'],", "[/aaa/g, 'A']")
        self.assertIn("ไม่มีคอมมาคั่น", self._problems(block)[0][1])

    def test_a_leading_comma_is_caught(self):
        block = self.GOOD.replace("var TR = [", "var TR = [\n  ,")
        self.assertIn("คอมมาก่อน entry แรก", self._problems(block)[0][1])

    def test_the_real_report_template_is_clean(self):
        """ไฟล์จริงต้องไม่มีช่องว่าง — ด่านนี้คือสิ่งที่ควรจับบั๊กเดิมได้"""
        import tools.check_i18n as i18n
        block, _pairs = i18n.load_tr()
        self.assertEqual(i18n.entry_separator_problems(block), [])

    def test_lint_reports_a_failure_count_instead_of_always_passing(self):
        """ของเดิม lint() คืน 0 เสมอ ด่านนี้จึงไม่เคยฟ้องจริง"""
        import tools.check_i18n as i18n
        block, pairs = i18n.load_tr()
        import io as _io
        import contextlib
        with contextlib.redirect_stdout(_io.StringIO()):
            self.assertEqual(i18n.lint(block, pairs), 0)


class DegreeAbbreviationsComeFromAFixedTable(unittest.TestCase):
    """ตัวย่อชื่อปริญญาต้องย่อได้ตอนดึงข้อมูลจาก eThesis เพื่อใช้ตรวจหน้าบทคัดย่อ

    เจ้าหน้าที่แจ้ง ส.ค. 2569 ว่าระบบย่อชื่อปริญญาชุดนี้ไม่ได้ ทำให้ช่อง
    "ชื่อปริญญาแบบย่อ" ว่าง แล้วการตรวจหน้าบทคัดย่อถูกข้ามไปทั้งข้อ
    """

    # (ชื่อเต็มจาก eThesis, ตัวย่อที่ถูกต้อง)
    PAIRS = (
        ("DOCTOR OF PUBLIC ADMINISTRATION", "D.P.A."),
        ("MASTER OF PUBLIC ADMINISTRATION", "M.P.A."),
        ("MASTER OF PUBLIC HEALTH", "M.P.H."),
        ("DOCTOR OF PUBLIC HEALTH", "Dr. P.H."),
        ("MASTER OF NURSING SCIENCE", "M.N.S."),
        ("DOCTOR OF NURSING SCIENCE", "D.N.S."),
    )

    def test_every_degree_the_staff_listed_can_be_abbreviated(self):
        for full, abbr in self.PAIRS:
            self.assertEqual(ethesis_import._degree_abbr(full), abbr, full)

    def test_the_field_in_parentheses_is_kept(self):
        for full, abbr in self.PAIRS:
            for probe in (f"{full}(HEALTH SOCIAL SCIENCE)",
                          f"{full} (HEALTH SOCIAL SCIENCE)"):
                self.assertEqual(ethesis_import._degree_abbr(probe),
                                 f"{abbr} (HEALTH SOCIAL SCIENCE)", probe)

    def test_public_health_doctorate_breaks_the_usual_pattern(self):
        """เหตุผลที่ต้องใช้ตารางตายตัว ไม่ใช่เดาจากอักษรตัวแรกของแต่ละคำ"""
        self.assertEqual(ethesis_import._degree_abbr("DOCTOR OF PUBLIC HEALTH"),
                         "Dr. P.H.")
        self.assertNotEqual(ethesis_import._degree_abbr("DOCTOR OF PUBLIC HEALTH"),
                            "D.P.H.")

    def test_an_abbreviation_with_a_space_still_matches_the_book(self):
        """"Dr. P.H." มีช่องว่างในตัวเอง เล่มพิมพ์ติดกันก็ต้องถือว่าตรง"""
        want = ethesis_import._degree_abbr("DOCTOR OF PUBLIC HEALTH (PUBLIC HEALTH)")
        self.assertEqual(want, "Dr. P.H. (PUBLIC HEALTH)")
        for printed in ("Dr. P.H. (PUBLIC HEALTH)", "Dr.P.H. (PUBLIC HEALTH)"):
            text = ("WISIT KAWAYAPANIK 6236350 NSNS/D\n"
                    f"{printed}\nTHESIS ADVISORY COMMITTEE")
            compared = compare_reference_text(text, want, "degree", degree_line=True)
            self.assertEqual(compared["status"], "exact", printed)

    def test_an_unknown_degree_stays_empty_rather_than_guessing(self):
        """เดาผิดแล้วไปฟ้องเล่มที่ถูก แย่กว่าปล่อยว่างให้เจ้าหน้าที่กรอกเอง"""
        self.assertEqual(ethesis_import._degree_abbr("MASTER OF IMAGINARY STUDIES"), "")

    def test_the_thai_side_covers_the_same_programmes(self):
        for thai, abbr in (("รัฐประศาสนศาสตรดุษฎีบัณฑิต", "รป.ด."),
                           ("รัฐประศาสนศาสตรมหาบัณฑิต", "รป.ม."),
                           ("สาธารณสุขศาสตรมหาบัณฑิต", "ส.ม."),
                           ("สาธารณสุขศาสตรดุษฎีบัณฑิต", "ส.ด."),
                           ("พยาบาลศาสตรมหาบัณฑิต", "พย.ม."),
                           ("พยาบาลศาสตรดุษฎีบัณฑิต", "พย.ด.")):
            self.assertEqual(ethesis_import._degree_abbr_th(thai), abbr, thai)


class AShortAbbreviationIsNotFoundInsideOtherLines(unittest.TestCase):
    """M.C.T.M. (เจ้าหน้าที่พบในแบบฟอร์ม ก.ย. 2569) — ตัวย่อไม่มีสาขาในวงเล็บ norm แล้วเหลือ "MCTM"

    สั้นพอจะโผล่ในบรรทัดอื่นบนหน้าบทคัดย่อได้โดยบังเอิญ: รหัสนักศึกษาคณะเวชศาสตร์เขตร้อน
    ขึ้นต้นด้วย TM (เล่มจริง "6136017 TMTM/D") ถ้ารหัสหลักสูตรเป็น "TMCT/M" จะได้ "...TMCTM"
    และคุณวุฒิกรรมการหลักสูตรนี้มี "M.C.T.M." ได้ ของเดิมข้ามบรรทัดที่ตรงพอดีแล้วยกบรรทัด
    พวกนั้นมาอ้างว่า "มีข้อความเกิน" เล่มที่ถูกต้องได้แดง
    """

    WANT = "M.C.T.M."
    HEAD = "SOMCHAI EXAMPLE 6700000 TMCT/M\n"
    TAIL = "\nTHESIS ADVISORY COMMITTEE: A B, M.D., M.C.T.M."

    def _page(self, printed):
        return self.HEAD + printed + self.TAIL

    def test_the_table_knows_it(self):
        self.assertEqual(ethesis_import._degree_abbr("MASTER OF CLINICAL TROPICAL MEDICINE"),
                         self.WANT)

    def test_a_correct_line_has_no_extras(self):
        page = self._page(self.WANT)
        self.assertEqual(checker_module.degree_line_extras(page, self.WANT), "")
        compared = compare_reference_text(page, self.WANT, "degree", degree_line=True)
        self.assertEqual(compared["status"], "exact")

    def test_extras_on_the_real_line_are_still_caught(self):
        """ควบคุมเชิงลบ — กฎ "ห้ามมีคำเกิน" ต้องยังทำงาน และยกบรรทัดปริญญาจริงมาอ้าง"""
        printed = "M.C.T.M. (CLINICAL TROPICAL MEDICINE)"
        self.assertEqual(checker_module.degree_line_extras(self._page(printed), self.WANT),
                         printed)

    def test_a_wrong_degree_is_not_blamed_on_the_name_line(self):
        """เล่มพิมพ์ผิดเป็น M.Sc. ต้องได้ข้อ "ชื่อปริญญาไม่ตรง" ไม่ใช่ให้ลบบรรทัดชื่อตัวเอง"""
        page = self._page("M.Sc.")
        self.assertEqual(checker_module.degree_line_extras(page, self.WANT), "")
        compared = compare_reference_text(page, self.WANT, "degree", degree_line=True)
        self.assertEqual(compared["status"], "mismatch")
        self.assertEqual(compared["actual"], "M.Sc.")

    # หน้าบทคัดย่อของเล่มจริง ก.ย. 2569 (6838776 TMCT/M) ชื่อนักศึกษาแทนด้วยชื่อสมมติ
    REAL_PAGE = ("iv\nCOMMUNITY-ACQUIRED SEPSIS IN UDON THANI: A RETROSPECTIVE STUDY\n"
                 "SOMCHAI EXAMPLE 6838776 TMCT/M\nMASTER OF CLINICAL TROPICAL MEDICINE\n"
                 "INDEPENDENT STUDY ADVISORY COMMITTEE: A B, M.D., Ph.D., C D,\n"
                 "M.D., Ph.D.\nABSTRACT\nBackground: ...")

    def test_the_real_book_is_told_what_it_printed(self):
        """เล่มจริงพิมพ์ชื่อเต็มแทนตัวย่อ — ต้องได้ "ในเล่มเขียนว่า MASTER OF ..." ต้องเป็น "M.C.T.M."

        ของเดิม (บน Render): แดง "มีข้อความเกิน" ที่ยกบรรทัดชื่อ-รหัสนักศึกษามาอ้าง
        ระหว่างแก้: เหลืองผ่าน "ต่างเฉพาะวรรคตอน" (ไปเจอ MCTM ในรหัส) และ "ไม่พบบรรทัด"
        """
        page = self.REAL_PAGE
        self.assertEqual(checker_module.degree_line_extras(page, self.WANT), "")
        self.assertFalse(checker_module.degree_differs_only_in_spacing(self.WANT, page))
        compared = compare_reference_text(page, self.WANT, "degree", degree_line=True)
        self.assertEqual(compared["status"], "mismatch")
        self.assertEqual(compared["actual"], "MASTER OF CLINICAL TROPICAL MEDICINE")
        self.assertTrue(checker_module._looks_like_degree_line(compared["actual"]))

    def test_an_exact_line_wins_over_a_title_that_mentions_the_degree(self):
        """บรรทัดปริญญาตรงพอดีแล้ว = ไม่มีคำเกิน แม้ชื่อเรื่องจะมีตัวย่อเดียวกันอยู่ด้วย"""
        page = ("iv\nCAREER PATHS OF M.C.T.M. GRADUATES IN THAILAND\n"
                "SOMCHAI EXAMPLE 6838776 TMXX/M\nM.C.T.M.\nTHESIS ADVISORY COMMITTEE: A B, M.D.")
        self.assertEqual(checker_module.degree_line_extras(page, self.WANT), "")

    def test_a_person_name_is_not_a_degree_line(self):
        """ควบคุมเชิงลบ — กิ่ง "ไม่พบบรรทัดชื่อปริญญา" ต้องยังทำงานกับบรรทัดที่ไม่ใช่ปริญญา"""
        self.assertFalse(checker_module._looks_like_degree_line("THESIS ADVISORY COMMITTEE"))
        self.assertFalse(checker_module._looks_like_degree_line("SOMCHAI EXAMPLE"))

    def test_the_independent_study_committee_zone_is_cut(self):
        head = checker_module._degree_search_text(self.REAL_PAGE)
        self.assertIn("MASTER OF CLINICAL TROPICAL MEDICINE", head)
        self.assertNotIn("ADVISORY COMMITTEE", head)

    def test_a_degree_without_brackets_is_not_told_about_brackets(self):
        """เจ้าหน้าที่ (ก.ย. 2569): "ตัวย่อปริญญาบางอัน ไม่มีวงเล็บ ถ้าใส่ข้อความวงเล็บจะสับสนได้" """
        for abbr in ("M.C.T.M.", "ส.ม."):
            text = checker_module.degree_abbr_expected(abbr)
            self.assertEqual(text, f'ต้องเป็น "{abbr}" ตามรูปแบบชื่อย่อ')
            self.assertNotIn("วงเล็บ", text)

    def test_a_degree_with_a_subject_uses_the_same_wording(self):
        """เจ้าหน้าที่ (ก.ย. 2569): "ถ้าเป็นชื่อปริญญาอื่นๆ ที่มีวงเล็บละ ก็ให้ใช้รูปแบบนี้"

        ค่าในเครื่องหมายคำพูดยังแสดงสาขาในวงเล็บครบ — ตัดแค่คำอธิบายที่พูดซ้ำ
        """
        for abbr in ("Ph.D. (TROPICAL MEDICINE)", "วศ.ม. (วิศวกรรมโยธา)"):
            text = checker_module.degree_abbr_expected(abbr)
            self.assertEqual(text, f'ต้องเป็น "{abbr}" ตามรูปแบบชื่อย่อ')
            self.assertIn(f'"{abbr}"', text)
            self.assertNotIn("สาขาในวงเล็บ", text)

    def test_the_check_uses_the_wording_helper(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("degree_abbr_expected(abbr),", source)
        self.assertNotIn("ตามรูปแบบชื่อย่อและสาขาในวงเล็บ", source)

    def test_both_wordings_translate_without_mixing(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        plain = i18n.tr_en(checker_module.degree_abbr_expected("M.C.T.M."), pairs)
        self.assertEqual(plain, 'Must be "M.C.T.M.", in the form of the abbreviation')
        with_subject = i18n.tr_en(
            checker_module.degree_abbr_expected("Ph.D. (TROPICAL MEDICINE)"), pairs)
        self.assertEqual(with_subject,
                         'Must be "Ph.D. (TROPICAL MEDICINE)", in the form of the abbreviation')
        thai = i18n.tr_en(checker_module.degree_abbr_expected("วศ.ม. (วิศวกรรมโยธา)"), pairs)
        self.assertEqual(thai, 'Must be "วศ.ม. (วิศวกรรมโยธา)", in the form of the abbreviation')

    def test_the_cover_rule_still_catches_a_program_suffix(self):
        """ควบคุมเชิงลบ — เล่มจริงที่ทำให้เกิดกฎนี้ ต้องยังฟ้อง"""
        self.assertEqual(
            checker_module.degree_line_extras(
                "X\nDOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)\nY", "DOCTOR OF PUBLIC HEALTH"),
            "DOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)")


class AbstractLocationSaysWhichLanguage(unittest.TestCase):
    """เล่มหลักสูตรไทยมีบทคัดย่อสองหน้า ตำแหน่งต้องบอกว่าหน้าไหน

    เจ้าหน้าที่แจ้ง ส.ค. 2569: "เล่มไทย เวลาตรวจ ระบบแจ้งผลการตรวจไม่ได้ระบุว่า
    บทคัดย่อไทยหรืออังกฤษ ระบุแค่ว่าบทคัดย่อ (หน้า ...)"
    """

    def test_the_label_names_the_language(self):
        label = checker_module.abstract_page_label
        self.assertEqual(label(3, [3], [5]), "บทคัดย่ออังกฤษ")
        self.assertEqual(label(5, [3], [5]), "บทคัดย่อไทย")

    def test_an_unknown_page_falls_back_without_crashing(self):
        label = checker_module.abstract_page_label
        self.assertEqual(label(9, [3], [5]), "บทคัดย่อ")
        self.assertEqual(label(9, None, None), "บทคัดย่อ")
        self.assertEqual(label(9, [], []), "บทคัดย่อ")

    def test_the_wording_does_not_collide_with_the_language_category(self):
        """ห้ามใช้ "บทคัดย่อภาษาไทย" — classify() จะจัดเข้าหมวดผิด

        classify() จัดข้อความที่มีคำว่า "ภาษาไทย"/"ภาษาอังกฤษ" เข้าหมวด
        "ภาษาไม่ครบตามหลักสูตร" ซึ่งใช้กับข้อ "เล่มขาดบทคัดย่ออีกภาษา" เท่านั้น
        ถ้าตำแหน่งมีคำนั้น ข้อของหน้าบทคัดย่อทุกข้อจะติดหมวดผิดหมด
        """
        label = checker_module.abstract_page_label
        for lbl in (label(3, [3], [5]), label(5, [3], [5])):
            self.assertNotIn("ภาษาไทย", lbl)
            self.assertNotIn("ภาษาอังกฤษ", lbl)
            issue = {"location": f"{lbl} (หน้า ง)", "found": 'มีข้อความตัวหนา: "x"',
                     "expected": "y", "part": "front_matter"}
            self.assertNotEqual(checker_module.classify(issue),
                                "ภาษาไม่ครบตามหลักสูตร")

    def test_both_languages_still_group_under_one_section(self):
        """ป้ายแยกภาษา แต่การ์ดต้องยังอยู่กลุ่ม "บทคัดย่อ" กลุ่มเดียว"""
        label = checker_module.abstract_page_label
        for lbl in (label(3, [3], [5]), label(5, [3], [5])):
            issue = {"location": f"{lbl} (หน้า ง)", "found": "x",
                     "expected": "y", "part": "front_matter"}
            self.assertEqual(summary_section(issue), "บทคัดย่อ")


class TheEnglishTextLeavesOutTheApprovedNames(unittest.TestCase):
    """ฉบับอังกฤษไม่ยกรายชื่อตาม บฑ.1/บฑ.2 (เจ้าหน้าที่สั่ง ก.ย. 2569)

    "ถ้าเป็นข้อความเฉพาะภาษาอังกฤษเอา รายชื่อตาม บฑ.1 หรือ 2. ออก" — ฟอร์มเก็บชื่อไทย
    (เล่มจริง 6838776 TMCT/M ได้ "The list must match GR.1 in full: 1. วิรงค์รอง เจียรกุล ...")
    นักศึกษาต่างชาติอ่านไม่ออก · อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569) ฉบับไทยก็ไม่ยกรายชื่อแล้ว
    """

    FORM = [{"name": "พญ. วิรงค์รอง เจียรกุล"}, {"name": "นพ. โลกเชษฐ์ ธนสุกาญจน์"}]
    THAI = re.compile(r"[ก-๙]")

    @classmethod
    def setUpClass(cls):
        import tools.check_i18n as i18n
        cls.i18n = i18n
        _block, cls.pairs = i18n.load_tr()

    def _en(self, text):
        return self.i18n.tr_en(text, self.pairs)

    def _count_issue(self, found, form):
        rep = Report()
        checker_module._report_committee_count(rep, self.FORM, found, "บทคัดย่ออังกฤษ (หน้า iv)", form)
        return rep.zones["RED"][0]

    def test_the_thai_text_no_longer_lists_the_names(self):
        """อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569) — ฉบับไทยก็ไม่ยกรายชื่อแล้ว"""
        issue = self._count_issue(["A", "B", "C"], "บฑ.1")
        self.assertEqual(issue["expected"], "กรุณาตรวจสอบรายชื่อกับ บฑ.1 อีกครั้ง")
        self.assertNotIn("วิรงค์รอง เจียรกุล", issue["expected"])

    def test_the_english_red_line_has_no_names(self):
        # ถ้อยคำอังกฤษของเจ้าของ (26 ต.ค. 2569 อัปเดต 1.6.1) — เรียกฟอร์มเป็นอังกฤษล้วน ไม่มีคำว่า บฑ
        for form, gr in (("บฑ.1", "GR.1"), ("บฑ.2", "GR.2")):
            for found in (["A", "B", "C"], ["A"]):
                en = self._en(self._count_issue(found, form)["expected"])
                self.assertEqual(en, f"Please check the names against Form {gr} again.")
                self.assertFalse(self.THAI.search(en), en)

    def test_the_form_code_is_never_left_thai(self):
        """ด่านคำแปลไม่ยกเว้น "บฑ" ไม่ว่ากรณีไหน (กติกา ส.ค. 2569 · เจ้าของยืนยันอีกครั้ง 26 ต.ค. 2569)"""
        th = "กรุณาตรวจสอบรายชื่อกับ บฑ.2 อีกครั้ง"
        self.assertEqual(self.i18n.translation_problems(th, "Please check the names against Form GR.2 again."), [])
        for en in ("Please check the names against บฑ.2 again.",
                   "Please check the names against บฑ.2 (Form GR.2) again."):
            self.assertTrue(self.i18n.translation_problems(th, en), en)

    def test_the_english_purple_note_has_no_names(self):
        for status in ("counted", "unclear"):
            rep = Report()
            checker_module._note_committee_reference(
                rep, self.FORM, "หน้าลงนาม 1 (หน้า i)", form="บฑ.1", status=status)
            why = rep.human_checklist[0]["why"]
            self.assertIn("วิรงค์รอง", why)
            en = self._en(why)
            self.assertFalse(self.THAI.search(en), en)
            self.assertTrue(en.endswith("GR.1") or "against GR.1," in en, en)

    def test_the_form_is_not_named_twice(self):
        """เดิมได้ "Form GR.GR.1" — ค่าที่จับได้ (บฑ.1) ถูกแปลเป็น GR.1 อยู่แล้ว"""
        for found, want in ((["A", "B", "C"], "Remove the extra names so only the ones on Form GR.1 remain"),
                            (["A"], "Add the missing names so the list matches Form GR.1")):
            en = self._en(self._count_issue(found, "บฑ.1")["fix"])
            self.assertEqual(en, want)
            self.assertNotIn("GR.GR", en)

    def test_the_blank_page_notice_reads_as_one_sentence(self):
        """เดิมได้ "...still correctChange to:an observation and can pass" (กฎกว้างจับ "ต้องเป็น" กลางประโยค)"""
        self.assertEqual(
            self._en("หน้าลักษณะนี้ที่การเรียงเลขหน้ายังคงถูกต้องเป็นข้อสังเกตและผ่านได้"),
            "Such pages with correct numbering are a notice only and can pass")


class CommitteeFindingsAreNotFiledUnderOther(unittest.TestCase):
    """ข้อของหน้าลงนามต้องไม่ตกหมวด "อื่นๆ"

    classify() มองหาคำว่า "หน้าลงนาม" แต่ตำแหน่งจริงเขียนตามบทบาทของหน้า
    ("หน้าอาจารย์ที่ปรึกษา" / "หน้ากรรมการสอบ") — ปัญหาเดียวกับที่ SUMMARY_SECTIONS
    เคยเจอและแก้ไปแล้ว แต่ classify() ยังไม่ได้แก้ตาม
    """

    FORM3 = [{"name": "ก ก"}, {"name": "ข ข"}, {"name": "ค ค"}]

    def _count_issue(self, loc, form="บฑ.2"):
        rep = Report()
        checker_module._report_committee_count(rep, self.FORM3, ["ก ก", "ข ข"], loc, form)
        return rep.zones["RED"][0]

    def test_the_count_finding_is_filed_as_a_data_mismatch(self):
        for loc in ("หน้ากรรมการสอบ (หน้า ข)", "หน้าอาจารย์ที่ปรึกษา (หน้า ก)",
                    "บทคัดย่อไทย (หน้า ง) รายชื่อคณะกรรมการที่ปรึกษา"):
            issue = self._count_issue(loc)
            self.assertEqual(checker_module.classify(issue), "ไม่ตรงข้อมูลอนุมัติ", loc)

    def test_the_wording_says_sentence_case_and_explains_it(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569): ชื่อกรรมการต้องเป็น Sentence Case และเป็นสีส้ม

        ต้องอธิบายด้วยว่าหมายถึงตัวใหญ่ต้นชื่อและต้นนามสกุล — นักศึกษาที่อ่าน
        Sentence Case ตามตัวอักษรจะพิมพ์นามสกุลเป็นตัวเล็ก แล้วโดนฟ้องซ้ำ
        """
        rep = Report()
        checker_module._report_committee_name_case(
            rep, {1: "MATHUROS TIPAYAMONGKHOLGUL, Ph.D."}, "หน้าลงนาม 2 (หน้า ii)")
        self.assertEqual(rep.zones["RED"], [])
        issue = rep.zones["ORANGE"][0]
        self.assertIn("Sentence Case", issue["found"])
        self.assertIn("Sentence Case", issue["expected"])
        self.assertIn("อักษรแรกของชื่อและนามสกุล", issue["expected"])
        self.assertIn("Sentence Case", issue["fix"])
        for text in (issue["found"], issue["expected"], issue["fix"]):
            self.assertNotIn("Capital Case", text)

    def test_the_committee_wording_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        rep = Report()
        checker_module._report_committee_name_case(
            rep, {1: "MATHUROS TIPAYAMONGKHOLGUL"}, "หน้าลงนาม 2 (หน้า ii)")
        issue = rep.zones["ORANGE"][0]
        for th in (issue["found"], issue["expected"], issue["fix"]):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")
            self.assertIn("Sentence Case", en)

    def test_the_case_rule_is_back_with_the_credential_stripped(self):
        """เจ้าหน้าที่สั่งให้เอากฎกลับมา (ก.ย. 2569) พร้อมตัดคุณวุฒิท้ายชื่อออกก่อน

        กฎนี้เคยถูกถอดออกทั้งกฎ เพราะระบบอ่านชื่อจากตารางลายเซ็นมาทั้งช่อง คุณวุฒิ
        ที่พิมพ์ต่อท้ายจึงติดมาด้วย แล้วชื่อที่ถูกต้องถูกตัดสินว่าผิด
        """
        rep = Report()
        checker_module._report_committee_name_case(
            rep, {1: "Weerawat Limroonreungrat, PT",
                  2: "Assist.Prof. Hoon Kim, ATC"}, "หน้าลงนาม 1 (หน้า i)")
        self.assertEqual(rep.zones["ORANGE"], [], "ชื่อที่ถูกต้องต้องไม่ถูกฟ้อง")

    def test_an_all_uppercase_committee_name_is_reported(self):
        """positive control — อาการที่กฎนี้มีไว้จับ

        นักศึกษาที่คัดรายชื่อจากหน้าบทคัดย่อ (ซึ่งต้องเป็น UPPERCASE) มาวางบน
        หน้าลงนาม จะได้ตัวพิมพ์ใหญ่ทั้งบรรทัด
        """
        rep = Report()
        checker_module._report_committee_name_case(
            rep, {1: "MATHUROS TIPAYAMONGKHOLGUL, Ph.D.",
                  2: "Hathaichon Inchai,"}, "หน้าลงนาม 2 (หน้า ii)")
        self.assertEqual(len(rep.zones["ORANGE"]), 1)
        found = rep.zones["ORANGE"][0]["found"]
        self.assertIn("MATHUROS TIPAYAMONGKHOLGUL", found)
        self.assertNotIn("Hathaichon", found)
        self.assertNotIn("Ph.D.", found)

    def test_thai_committee_names_are_left_alone(self):
        """ภาษาไทยไม่มีตัวพิมพ์ใหญ่-เล็ก"""
        rep = Report()
        checker_module._report_committee_name_case(
            rep, {1: "ฉัตรภา หัตถโกศล, ส.ด."}, "หน้าลงนาม 1 (หน้า ก)")
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_the_credential_is_what_gets_stripped(self):
        for raw, core in (("Weerawat Limroonreungrat, PT", "Weerawat Limroonreungrat"),
                          ("Assoc. Prof. Mathuros Tipayamongkholgul,",
                           "Mathuros Tipayamongkholgul"),
                          ("Prof. Chartchalerm Isarankura-Na-Ayudhya,",
                           "Chartchalerm Isarankura-Na-Ayudhya")):
            self.assertEqual(checker_module.committee_name_for_case(raw), core, raw)

    def test_every_category_used_here_has_an_english_name(self):
        import tools.check_i18n as i18n
        catmap = i18n.load_catmap()
        for loc in ("หน้ากรรมการสอบ (หน้า ข)", "หน้าอาจารย์ที่ปรึกษา (หน้า ก)"):
            issue = self._count_issue(loc)
            self.assertIn(checker_module.classify(issue), catmap)
            self.assertIn(checker_module.summary_section(issue), catmap)


class OrderFindingsAreFiledUnderStructure(unittest.TestCase):
    """กฎลำดับ/ตำแหน่งของส่วนประกอบ ต้องอยู่หมวด "โครงสร้างเล่ม"

    ข้อความของกฎพวกนี้เป็นรายการชื่อส่วนทั้งเล่ม จึงมีคำที่ classify จับได้เต็มไปหมด
    ลำดับส่วนนำของเล่มไทยเคยตกหมวด "ภาษาไม่ครบตามหลักสูตร" เพราะในข้อความมีคำว่า
    "บทคัดย่อภาษาไทย" ส่วนหน้าปกที่ไม่ได้อยู่แผ่นแรกไม่มีคำไหนตรงเลย เลยตกหมวด "อื่นๆ"
    จึงจัดหมวดจากรหัสกฎแทนการเดาจากคำ
    """

    def test_each_order_rule_lands_in_the_structure_bucket(self):
        cases = {
            "FRONT.COVER_FIRST": ("หน้าปกอยู่แผ่นที่ 2 ของไฟล์ ไม่ใช่แผ่นแรก",
                                  "หน้าปกต้องเป็นแผ่นแรกของไฟล์", "หน้าปก"),
            "FRONT.ORDER": ("ลำดับที่พบ: หน้าลงนาม (แผ่นที่ 3 ของไฟล์) แล้ว "
                            "บทคัดย่อภาษาไทย (แผ่นที่ 5 ของไฟล์)",
                            "ลำดับที่ต้องเป็น: หน้าลงนาม แล้ว กิตติกรรมประกาศ", "ส่วนนำ"),
            "END.STRUCTURE": ("ลำดับที่พบ: ภาคผนวก (แผ่นที่ 71 ของไฟล์)",
                              "ลำดับที่ต้องเป็น: รายการอ้างอิง/บรรณานุกรม", "ส่วนท้ายเล่ม"),
        }
        for rule_id, (found, expected, loc) in cases.items():
            got = checker_module.classify(dict(rule_id=rule_id, found=found,
                                               expected=expected, location=loc))
            self.assertEqual(got, "โครงสร้างเล่ม", rule_id)

    def test_the_shortcut_is_what_keeps_them_there(self):
        """ควบคุมเชิงลบ: ถ้าเดาจากคำเหมือนเดิม เล่มไทยจะไปโผล่หมวดภาษา"""
        got = checker_module.classify(dict(
            rule_id="", location="ส่วนนำ",
            found="ลำดับที่พบ: หน้าลงนาม (แผ่นที่ 3 ของไฟล์) แล้ว บทคัดย่อภาษาไทย (แผ่นที่ 5 ของไฟล์)",
            expected="ลำดับที่ต้องเป็น: หน้าลงนาม แล้ว กิตติกรรมประกาศ"))
        self.assertEqual(got, "ภาษาไม่ครบตามหลักสูตร")

    def test_other_cover_rules_keep_their_own_category(self):
        """ทางลัดต้องแคบ ห้ามลากข้ออื่นบนหน้าปกเข้ามาด้วย"""
        got = checker_module.classify(dict(
            rule_id="FRONT.COVER_REQUIRED", location="หน้าปก",
            found="ไม่พบข้อความบังคับ (ข้อความลิขสิทธิ์) บนหน้าปก",
            expected='ข้อความที่ถูกต้อง: "COPYRIGHT OF MAHIDOL UNIVERSITY"'))
        self.assertEqual(got, "ขาดหาย/ไม่พบ")


class PagesAreIdentifiedByContentNotExactLines(unittest.TestCase):
    """ระบุหน้าจาก "สิ่งที่ควรอยู่ในหน้านั้น" ไม่ใช่จากบรรทัดที่ตรงเป๊ะบรรทัดเดียว

    เจ้าหน้าที่ท้วง (ก.ย. 2569) ว่าบางเล่มบรรทัดไม่ตรงกัน การมองบรรทัดเป๊ะทำให้ตรวจ
    คลาดเคลื่อน วัดกับเล่มจริงแล้วยืนยัน: ถ้า PDF ดึงเลขหน้ามาต่อท้ายบรรทัดหัวข้อ
    (เกิดเมื่อหัวกระดาษกับหัวข้ออยู่ระดับเดียวกัน) เล่มที่ผ่านสะอาดกลายเป็นไม่ผ่าน
    4 ข้อรวด คือ ไม่พบกิตติกรรมประกาศ ไม่พบสารบัญ ไม่พบบทคัดย่อ และภาคผนวกไม่อยู่ในสารบัญ
    """

    ACK_EN = """ACKNOWLEDGEMENTS
I would like to express my sincere gratitude to my advisor."""
    ACK_TH = """กิตติกรรมประกาศ
ขอขอบพระคุณอาจารย์ที่ปรึกษาที่กรุณาให้คำแนะนำตลอดมา"""
    TOC_EN = """TABLE OF CONTENTS
Page
ACKNOWLEDGEMENTS iii
ABSTRACT (ENGLISH) iv
ABSTRACT (THAI) v
LIST OF TABLES viii
LIST OF FIGURES ix
CHAPTER I INTRODUCTION 1
REFERENCES 52
BIOGRAPHY 60"""

    def test_clean_headings_are_identified(self):
        kinds = {
            self.ACK_EN: "ack",
            self.ACK_TH: "ack",
            self.TOC_EN: "toc",
            "ABSTRACT@This study aims to": "abstract_en",
            "บทคัดย่อ@การศึกษานี้มีวัตถุประสงค์": "abstract_th",
            "LIST OF TABLES@Table 1.1 Something 5": "list",
        }
        for text, want in kinds.items():
            got = checker_module.front_section_kind(text.replace("@", NEWLINE))[0]
            self.assertEqual(got, want, text[:24])

    def test_a_page_number_stuck_to_the_heading_still_works(self):
        """หัวกระดาษถูกดึงมารวมกับหัวข้อ — เคสที่ทำให้เล่มดี ๆ ตกทั้งเล่ม"""
        cases = {
            "ACKNOWLEDGEMENTS iii@I would like to thank": "ack",
            "กิตติกรรมประกาศ ค@ขอขอบพระคุณอาจารย์": "ack",
            "ABSTRACT iv@This study aims to": "abstract_en",
            "บทคัดย่อ ง@การศึกษานี้มีวัตถุประสงค์": "abstract_th",
            "TABLE OF CONTENTS vi@Page": "toc",
            "สารบัญ ฉ@หน้า": "toc",
        }
        for text, want in cases.items():
            got = checker_module.front_section_kind(text.replace("@", NEWLINE))[0]
            self.assertEqual(got, want, text[:24])

    def test_a_contents_listing_is_not_mistaken_for_the_pages_it_lists(self):
        """บรรทัดในสารบัญมีรูปเดียวกับหัวข้อที่มีเลขหน้าติดท้ายเป๊ะ ๆ ต้องแยกให้ออก"""
        self.assertEqual(checker_module.front_section_kind(self.TOC_EN)[0], "toc")
        self.assertTrue(checker_module.looks_like_contents_page(self.TOC_EN))
        self.assertFalse(checker_module.looks_like_contents_page(self.ACK_EN))

    def test_a_continued_contents_page_is_not_read_as_a_heading_page(self):
        """หน้าสารบัญหน้าที่สองไม่มีหัวข้อของตัวเองให้ยึด การ์ดนี้จึงเป็นตัวเดียวที่กันไว้

        หัวข้อ "TABLE OF CONTENTS (cont.)" ไม่ตรงกับชุดคำหัวข้อ พอไม่มีอะไรแมตช์
        บรรทัดแรกที่เป็นรายการ ("ACKNOWLEDGEMENTS iii") จะกลายเป็นตัวชี้ว่าหน้านี้
        คือหน้ากิตติกรรมประกาศ ทั้งที่เป็นสารบัญ
        """
        cont = NEWLINE.join([
            "TABLE OF CONTENTS (cont.)", "Page",
            "ACKNOWLEDGEMENTS iii", "ABSTRACT (ENGLISH) iv", "ABSTRACT (THAI) v",
            "LIST OF TABLES viii", "LIST OF FIGURES ix", "REFERENCES 52",
        ])
        self.assertTrue(checker_module.looks_like_contents_page(cont))
        self.assertNotEqual(checker_module.front_section_kind(cont)[0], "ack")

    def test_a_short_listing_still_falls_back_to_the_line(self):
        """หน้าที่มีรายการน้อยเกินกว่าจะเป็นสารบัญ ยังใช้บรรทัดตัดสินได้ตามเดิม"""
        short = NEWLINE.join(["ACKNOWLEDGEMENTS iii", "I would like to thank"])
        self.assertFalse(checker_module.looks_like_contents_page(short))
        self.assertEqual(checker_module.front_section_kind(short)[0], "ack")


class CoverIsFoundByWhatBelongsOnIt(unittest.TestCase):
    """หน้าปกหาโดยนับ "สิ่งที่ควรมีบนหน้าปก" ไม่ใช่จับข้อความเดียวแบบเป๊ะ

    เดิมยึดบรรทัดลิขสิทธิ์อย่างเดียว พิมพ์ผิดตัวเดียว (ซึ่งเป็นความผิดที่ระบบมีไว้จับ
    พอดี) ก็หาหน้าปกไม่เจอ แล้วตกกลับไปถือว่าแผ่นแรกคือหน้าปก ทำให้เล่มที่หน้าปก
    ไม่ได้อยู่แผ่นแรกกลับไปฟ้องมั่วเหมือนเดิม
    """

    COVER = """A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS FOR THE DEGREE OF
MASTER OF SCIENCE
FACULTY OF GRADUATE STUDIES
MAHIDOL UNIVERSITY
2026
COPYRIGHT OF MAHIDOL UNIVERSITY"""
    SIGNATURE = """THESIS ENTITLED
SOMETHING SOMETHING
FACULTY OF GRADUATE STUDIES
MAHIDOL UNIVERSITY
Advisory Committee"""

    def test_the_cover_outscores_the_signature_page(self):
        self.assertGreater(checker_module.cover_page_score(self.COVER),
                           checker_module.cover_page_score(self.SIGNATURE))

    def test_one_typo_does_not_hide_the_cover(self):
        typo = self.COVER.replace("COPYRIGHT OF MAHIDOL UNIVERSITY",
                                  "COPYRIGHT OF MAHIDOL UNIVERSTY")
        self.assertNotEqual(typo, self.COVER)
        self.assertEqual(checker_module.find_cover_page(["ใบรับรอง", typo, self.SIGNATURE]), 1)

    def test_a_cover_whose_title_contains_a_banned_word_is_still_found(self):
        """หักคะแนนแทนการตัดทิ้ง — ชื่อเรื่องบางเล่มมีคำว่า abstract อยู่จริง"""
        cover = "ABSTRACT REASONING IN CHILDREN" + NEWLINE + self.COVER
        self.assertEqual(checker_module.find_cover_page(["ใบปะหน้า", cover]), 1)


class ChapterTitlesThatAreOnlyTheStartOfTheRule(unittest.TestCase):
    """ชื่อบทที่พิมพ์แค่ต้นของชื่อในประกาศ ต้องถูกฟ้อง ถ้าไม่มีบรรทัดต่อจริง

    เล่มจริงพิมพ์บทที่ 6 ว่า "CONCLUSION" ประกาศ 2569 ให้เป็น
    "CONCLUSION AND RECOMMENDATIONS" แต่ระบบปล่อยผ่าน เพราะข้อผ่อนผัน
    "หัวบทยาวอาจถูกตัดขึ้นบรรทัดใหม่" ยอมรับทุกชื่อที่เป็นต้นของชื่อในประกาศ
    ทั้งที่บรรทัดถัดไปในเล่มคือ "6.1 Conclusions" ซึ่งเป็นหัวข้อย่อย ไม่ใช่ส่วนที่เหลือ

    สำรวจเล่มจริง 11 เล่ม: ข้อผ่อนผันแบบเดิมทำงานครั้งเดียว คือครั้งที่ปล่อยเล่มผิดให้ผ่าน
    ไม่มีเล่มไหนที่หัวบทถูกตัดขึ้นบรรทัดใหม่จริง ๆ เลย
    """

    CH6 = ("บทสรุปและข้อเสนอแนะ", "CONCLUSION AND RECOMMENDATIONS")
    CH2 = ("วรรณกรรมและงานวิจัยที่เกี่ยวข้อง", "LITERATURE REVIEW")

    def test_a_short_title_with_an_unrelated_next_line_is_not_excused(self):
        self.assertFalse(checker_module.canonical_title_wrapped(
            "CONCLUSION", "6.1 Conclusions", self.CH6))

    def test_a_title_with_no_next_line_is_not_excused(self):
        self.assertFalse(checker_module.canonical_title_wrapped(
            "CONCLUSION", "", self.CH6))

    def test_a_really_wrapped_title_is_still_accepted(self):
        """ต้องไม่ปิดข้อผ่อนผันทิ้ง หัวบทที่ห่อบรรทัดจริงต้องยังผ่าน"""
        self.assertTrue(checker_module.canonical_title_wrapped(
            "CONCLUSION", "AND RECOMMENDATIONS", self.CH6))
        self.assertTrue(checker_module.canonical_title_wrapped(
            "CONCLUSION AND", "RECOMMENDATIONS", self.CH6))

    def test_the_toc_page_number_on_the_next_line_is_ignored(self):
        """บรรทัดต่อในสารบัญมีเลขหน้าติดมาด้วย ต้องตัดก่อนเทียบ"""
        self.assertTrue(checker_module.canonical_title_wrapped(
            "CONCLUSION AND", "RECOMMENDATIONS 122", self.CH6))

    def test_a_thai_title_wraps_the_same_way(self):
        self.assertTrue(checker_module.canonical_title_wrapped(
            "วรรณกรรมและงานวิจัย", "ที่เกี่ยวข้อง", self.CH2))
        self.assertFalse(checker_module.canonical_title_wrapped(
            "วรรณกรรมและงานวิจัย", "2.1 แนวคิดที่เกี่ยวข้อง", self.CH2))

    def test_the_rule_still_says_the_short_title_is_wrong(self):
        """ตัวเทียบกับประกาศบอกว่าผิดอยู่แล้ว ปัญหาเดิมอยู่ที่ข้อผ่อนผันล้วน ๆ"""
        kind, _compared, expected = checker_module.canonical_title_status(
            "CONCLUSION", 6, 1)
        self.assertNotEqual(kind, "exact")
        self.assertEqual(expected, "CONCLUSION AND RECOMMENDATIONS")

    def test_the_check_uses_the_next_line_not_a_bare_prefix(self):
        """ควบคุมเชิงลบ: ห้ามกลับไปยอมรับ prefix ลอย ๆ อีก

        ตัวตัดสินย้ายออกจาก run_check มาเป็น chapter_title_verdict (6 ต.ค. 2569 — ให้เทสต์ชื่อบทที่ต่อบรรทัดได้)
        run_check ต้องเรียกตัวนี้ และตัวนี้ต้องดูบรรทัดถัดไปจริง
        """
        run_source = inspect.getsource(checker_module.run_check)
        self.assertIn("chapter_title_verdict(title, cn, option, next_line)", run_source)
        self.assertNotIn("norm(cand).startswith(nb)", run_source)
        source = inspect.getsource(checker_module.chapter_title_verdict)
        self.assertIn("canonical_title_wrapped(title, next_line", source)
        self.assertNotIn("norm(cand).startswith(nb)", source)


class StaffDecisionsMoveTheNumbersOnTheReportHead(unittest.TestCase):
    """กด "ไม่ผ่าน" ที่ข้อสีส้ม/เหลือง แล้วตัวเลขสามกล่องบนหัวรายงานต้องขยับตาม

    เจ้าหน้าที่แจ้ง (ก.ย. 2569) ว่าการกดไม่ผ่านคือตัดสินว่าข้อนั้นเป็นจุดที่นักศึกษา
    ต้องแก้ เหมือนสีแดง ของเดิมตัวเลขค้างที่ "สิ่งที่ระบบตรวจพบ" ไม่ว่าจะกดอะไร
    หัวรายงานจึงเขียน "ต้องแก้ 0" อยู่บรรทัดเดียวกับข้อความสรุปที่เขียนว่า
    "กรุณาแก้ไขทั้งหมด 4 จุด"
    """

    @staticmethod
    def _report(red=0, orange=0, yellow=0, notes=0):
        # ตำแหน่งต้องไม่ซ้ำกัน — _dedupe_issues รวมข้อที่ตำแหน่งและค่าที่ต้องแก้
        # เหมือนกันเป็นจุดเดียว ถ้าใช้ข้อความชุดเดียวกันหมด เทสต์จะนับไม่ตรงเอง
        rep = checker_module.Report()
        for i in range(red):
            rep.add("RED", "front_matter", f"หน้าปก {i}", "พบ", f"ควรเป็น {i}")
        for i in range(orange):
            rep.add("ORANGE", "front_matter", f"หน้าลงนาม {i} (หน้า i)",
                    "พบ", f"ควรเป็น {i}")
        for i in range(notes):
            rep.add("ORANGE", "front_matter", f"บทคัดย่อไทย {i} (หน้า vi)",
                    "ระบบอ่านหน้านี้ไม่ออก", "ข้ามการตรวจ", "", None, system_note=True)
        for i in range(yellow):
            rep.add("YELLOW", "body", f"หน้า {10 + i}", "พบ", f"ควรเป็น {i}")
        return checker_module.check_result(rep)

    def _counts(self, report, failed=(), passed=(), staff=()):
        return checker_module.zone_counts(report, failed, passed, staff)

    def test_nothing_pressed_matches_what_the_system_found(self):
        """ควบคุมเชิงบวกของทุกข้อข้างล่าง — ตอนโหลดหน้าต้องเท่าของเดิมเป๊ะ"""
        report = self._report(red=2, orange=3, yellow=4)
        self.assertEqual(self._counts(report), {"RED": 2, "ORANGE": 3, "YELLOW": 4})
        self.assertEqual(checker_module.summary_verdict(report), report["verdict"])

    def test_a_failed_notice_moves_into_the_must_fix_box(self):
        report = self._report(yellow=2)
        self.assertEqual(self._counts(report, failed=["YELLOW:0"]),
                         {"RED": 1, "ORANGE": 0, "YELLOW": 1})

    def test_a_failed_pending_item_moves_into_the_must_fix_box(self):
        report = self._report(orange=2)
        self.assertEqual(self._counts(report, failed=["ORANGE:1"]),
                         {"RED": 1, "ORANGE": 1, "YELLOW": 0})

    def test_an_accepted_item_leaves_every_box(self):
        """กด "ผ่าน" = เจ้าหน้าที่รับได้แล้ว ต้องไม่ไปโผล่กล่องไหนอีก"""
        report = self._report(orange=2, yellow=1)
        self.assertEqual(self._counts(report, passed=["ORANGE:0", "YELLOW:0"]),
                         {"RED": 0, "ORANGE": 1, "YELLOW": 0})

    def test_a_staff_added_finding_counts_as_a_must_fix(self):
        report = self._report()
        self.assertEqual(self._counts(report, staff=["SIGNATURE_LAYOUT_WRONG"])["RED"], 1)

    def test_the_closing_wording_is_not_counted_as_a_must_fix(self):
        """ควบคุมเชิงลบของข้อบน — ถ้อยคำปิดท้าย (ค่าปรับ) ไม่ใช่จุดผิด"""
        report = self._report()
        self.assertEqual(self._counts(report, staff=["PASS_FEE_NONE"])["RED"], 0)

    def test_the_must_fix_number_equals_the_points_in_the_summary(self):
        """ตัวเลขกล่องแรกกับ "กรุณาแก้ไขทั้งหมด N จุด" ต้องเป็นเลขเดียวกัน

        เมื่อข้อรอยืนยันถูกตัดสินครบแล้ว — ข้อที่ยังไม่ตัดสินอยู่ในสรุปโดยปริยาย
        แต่ยังนับเป็น "รอยืนยัน" ไม่ใช่ "ต้องแก้" ซึ่งเป็นคนละคำถามกัน
        """
        report = self._report(red=1, orange=2, yellow=2)
        cases = [(["ORANGE:0", "ORANGE:1"], []),
                 (["ORANGE:0", "ORANGE:1", "YELLOW:0", "YELLOW:1"], []),
                 (["ORANGE:0"], ["ORANGE:1"]),
                 ([], ["ORANGE:0", "ORANGE:1"])]
        for failed, passed in cases:
            items = checker_module._dedupe_issues(
                checker_module.issues_to_fix(report, failed, passed))
            self.assertEqual(self._counts(report, failed, passed)["RED"], len(items),
                             (failed, passed))

    def test_rejecting_a_system_note_makes_it_a_must_fix(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569): "สีส้มกับสีเหลืองถ้ากด ต้องให้เป็นสีแดง = แก้ไข"

        การ์ดสีส้มสองใบที่เป็นปัญหาฝั่งเจ้าหน้าที่ (ไม่ได้กรอกข้อมูลอนุมัติ / ไฟล์
        eThesis คนละคนกับเล่ม) เคยกด ✗ แล้วตัวเลขไม่ขยับ เพราะถูกกันออกจาก "ต้องแก้"
        """
        report = self._report(notes=1)
        self.assertEqual(self._counts(report, failed=["ORANGE:0"]),
                         {"RED": 1, "ORANGE": 0, "YELLOW": 0})
        self.assertEqual(checker_module.summary_verdict(report, failed=["ORANGE:0"]),
                         "ไม่ผ่าน")

    def test_a_rejected_system_note_reaches_the_summary(self):
        """นับเป็นต้องแก้แล้วต้องมีในข้อความสรุปด้วย ไม่งั้นตัวเลขกับรายการขัดกัน"""
        report = self._report(notes=1)
        items = checker_module.issues_to_fix(report, failed=["ORANGE:0"])
        self.assertEqual([i["found"] for i in items], ["ระบบอ่านหน้านี้ไม่ออก"])
        self.assertIn("ระบบอ่านหน้านี้ไม่ออก",
                      checker_module.plain_summary(report, failed=["ORANGE:0"]))

    def test_an_untouched_system_note_stays_out_of_the_summary(self):
        """ควบคุมเชิงลบ — ยังไม่กด ต้องไม่ไปถึงนักศึกษา เพราะเป็นปัญหาฝั่งเจ้าหน้าที่"""
        report = self._report(notes=1)
        self.assertEqual(checker_module.issues_to_fix(report), [])
        self.assertEqual(self._counts(report),
                         {"RED": 0, "ORANGE": 1, "YELLOW": 0})

    def test_accepting_a_system_note_clears_it(self):
        report = self._report(notes=1)
        self.assertEqual(self._counts(report, passed=["ORANGE:0"]),
                         {"RED": 0, "ORANGE": 0, "YELLOW": 0})
        self.assertEqual(checker_module.issues_to_fix(report, passed=["ORANGE:0"]), [])

    def test_the_book_passes_once_every_pending_item_is_accepted(self):
        """เล่มที่ระบบว่า "รอยืนยัน" เคยค้างเป็นรอยืนยันตลอดไป

        เจ้าหน้าที่กดผ่านครบทุกข้อแล้ว นักศึกษายังได้ข้อความว่า "ผลการตรวจ: รอยืนยัน"
        """
        report = self._report(orange=2)
        self.assertEqual(report["verdict"], "รอยืนยัน")
        self.assertEqual(
            checker_module.summary_verdict(report, passed=["ORANGE:0", "ORANGE:1"]),
            "ผ่าน")

    def test_the_book_fails_once_a_pending_item_is_rejected(self):
        report = self._report(orange=2)
        self.assertEqual(checker_module.summary_verdict(report, failed=["ORANGE:0"]),
                         "ไม่ผ่าน")

    def test_a_report_with_no_zones_keeps_the_verdict_it_came_with(self):
        """ควบคุมเชิงลบ — ห้ามยกระดับผลตรวจเอง เมื่อไม่มีข้อรอยืนยันให้ตัดสินสักข้อ

        ทางออกก่อนกำหนดของ run_check และเทสต์อื่นส่ง report ที่โซนว่างมาพร้อม
        verdict ของตัวเอง ถ้าคิดใหม่จากโซนเปล่า ๆ เล่มจะกลายเป็น "ผ่าน" ทันที
        """
        for verdict in ("ผ่าน", "รอยืนยัน", "ไม่ผ่าน"):
            report = {"verdict": verdict,
                      "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}
            self.assertEqual(checker_module.summary_verdict(report), verdict)

    def test_an_accepted_notice_leaves_the_summary_alone(self):
        """ข้อสังเกตที่กด "ผ่าน" ไม่มีอะไรหายจากสรุป เพราะไม่เคยอยู่ในสรุปตั้งแต่แรก

        สีเหลืองเข้าสรุปเฉพาะตอนกด "ไม่ผ่าน" การกด "ผ่าน" จึงเป็นการยืนยันค่าตั้งต้น
        ผลที่เห็นได้คือตัวเลขกล่อง "ข้อสังเกต" ลดลง ไม่ใช่ข้อความสรุปเปลี่ยน
        """
        report = self._report(orange=1, yellow=2)
        before = checker_module.plain_summary(report)
        after = checker_module.plain_summary(report, passed=["YELLOW:0", "YELLOW:1"])
        self.assertEqual(before, after)
        self.assertEqual(self._counts(report, passed=["YELLOW:0", "YELLOW:1"]),
                         {"RED": 0, "ORANGE": 1, "YELLOW": 0})

    def test_the_verdict_still_matches_the_first_line_of_the_summary(self):
        """สองค่านี้คำนวณคนละรอบ ถ้าเพี้ยนจากกันเจ้าหน้าที่จะเห็นหัวข้อที่กดแล้วไม่มีผล"""
        report = self._report(orange=2, yellow=1)
        seen = set()
        for failed, passed in (([], []), (["YELLOW:0"], []), ([], ["ORANGE:0"]),
                               ([], ["ORANGE:0", "ORANGE:1"]),
                               (["ORANGE:0"], ["ORANGE:1"])):
            text = checker_module.plain_summary(report, failed, passed)
            verdict = checker_module.summary_verdict(report, failed=failed,
                                                     passed=passed)
            self.assertEqual(verdict_the_page_reads(text), verdict, (failed, passed))
            seen.add(verdict)
        # ครบทั้งสามผลตรวจ ไม่งั้นเทสต์นี้ไม่ได้คุมแบบที่ไม่มีบรรทัดผลตรวจ
        self.assertEqual(seen, {"ผ่าน", "ไม่ผ่าน", "รอยืนยัน"})


class AbstractHeadingsWrittenInEnglishAreRecognised(unittest.TestCase):
    """หัวข้อบทคัดย่อที่เขียนว่า ABSTRACT IN THAI ต้องนับเป็นบทคัดย่อภาษาไทย

    template เขียน ABSTRACT (THAI) แต่เล่มจริงเขียน ABSTRACT IN THAI ก็มี
    (สำรวจ 11 เล่ม พบทั้งสองแบบ) ระบบเดิมรู้จักแค่แบบมีวงเล็บ เล่มที่ใช้อีกแบบจึงโดน
    ฟ้องผิดสามทางจากคำเดียวกัน
        สารบัญ    "ไม่พบหัวข้อ บทคัดย่อภาษาไทย ในสารบัญ"  ทั้งที่มีอยู่จริง
        หน้า      หาหน้าบทคัดย่อไทยไม่เจอถ้าหน้านั้นไม่มีคำว่า "บทคัดย่อ" กำกับ
        ตัวหนา    "มีข้อความตัวหนา: ABSTRACT IN THAI" ทั้งที่เป็นหัวข้อตาม template
    """

    def test_the_toc_entry_counts_as_the_thai_abstract(self):
        for line in ("ABSTRACT IN THAI vi", "ABSTRACT (THAI) v", "บทคัดย่อภาษาไทย ง"):
            self.assertEqual(checker_module._toc_section_kind(line), "abstract_th", line)

    def test_the_toc_entry_counts_as_the_english_abstract(self):
        for line in ("ABSTRACT IN ENGLISH iv", "ABSTRACT (ENGLISH) iv", "ABSTRACT"):
            self.assertEqual(checker_module._toc_section_kind(line), "abstract_en", line)

    def test_the_heading_is_not_reported_as_stray_bold_text(self):
        for line in ("ABSTRACT IN THAI", "ABSTRACT IN ENGLISH", "ABSTRACT (THAI)"):
            self.assertTrue(checker_module._is_abstract_heading(line), line)

    def test_the_page_is_found_without_the_thai_word(self):
        """หน้าบทคัดย่อไทยที่หัวข้อเป็นอังกฤษล้วน ต้องยังหาเจอ"""
        page = NEWLINE.join(["vi", "ABSTRACT IN THAI",
                             "ความเป็นมาและความสำคัญของการศึกษา"])
        self.assertEqual(checker_module.front_section_kind(page)[0], "abstract_th")

    def test_other_english_headings_are_not_swept_in(self):
        """ต้องแคบ ห้ามลากหัวข้ออื่นที่มีคำว่า ABSTRACT เข้ามาด้วย"""
        for line in ("ABSTRACT REASONING IN CHILDREN", "LIST OF ABSTRACTS"):
            self.assertNotIn(checker_module._toc_section_kind(line),
                             ("abstract_th", "abstract_en"), line)

    def test_the_two_wordings_are_treated_as_one_heading(self):
        """เจ้าหน้าที่ตัดสิน (ก.ย. 2569) ว่า ABSTRACT IN THAI ถือเป็นเรื่องเดียวกับ
        ABSTRACT (THAI) — ทุกทางที่ระบบอ่านหัวข้อต้องให้ผลเท่ากันทั้งสองถ้อยคำ
        """
        body = "ความเป็นมาและความสำคัญของการศึกษา"
        for book, template in (("ABSTRACT IN THAI", "ABSTRACT (THAI)"),
                               ("ABSTRACT IN ENGLISH", "ABSTRACT (ENGLISH)")):
            self.assertEqual(checker_module._toc_section_kind(book + " vi"),
                             checker_module._toc_section_kind(template + " vi"), book)
            self.assertEqual(checker_module._is_abstract_heading(book),
                             checker_module._is_abstract_heading(template), book)
            kinds = [checker_module.front_section_kind(
                NEWLINE.join(["vi", head, body]))[0] for head in (book, template)]
            self.assertEqual(kinds[0], kinds[1], book)

    def test_the_wording_has_no_fix_it_list_of_its_own(self):
        """ปล่อยผ่านหมายถึงไม่ฟ้องสีไหนเลย

        ต่างจากหัวข้อสารบัญที่เขียน CONTENTS ซึ่งมี N_TOC_WRONG คอยฟ้องให้แก้เป็น
        TABLE OF CONTENTS — ถ้อยคำของหัวข้อบทคัดย่อต้องไม่มีรายการแบบนั้น
        ความต่างนี้ตั้งใจ ดู RULES_AND_SOURCES.md หัวข้อ
        "หัวข้อบทคัดย่อที่เขียนเป็นภาษาอังกฤษ"
        """
        self.assertIn("CONTENTS", checker_module.N_TOC_WRONG)   # ฝั่งที่ยังฟ้อง
        terms = set(checker_module.N_ABSTRACT_TH_EN) | set(checker_module.N_ABSTRACT_EN_EN)
        for name, value in vars(checker_module).items():
            if not name.endswith("_WRONG") or not isinstance(value, (list, tuple, set)):
                continue
            self.assertFalse(terms & {checker_module.norm(str(v)) for v in value}, name)


class EveryDamagedPageIsReported(unittest.TestCase):
    """เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่า "หน้าไหนเพี้ยนควรแจ้ง"

    ของเดิมบอกเฉพาะหน้าบทคัดย่อที่อ่านรหัสนักศึกษาไม่ออก หน้าอื่นเงียบสนิท
    เล่มจริงเล่มหนึ่งฟอนต์เพี้ยน 38 หน้า แต่รายงานพูดถึงหน้าเดียว
    """

    class _Page:
        def __init__(self, chars):
            self.chars = chars

    @staticmethod
    def _char(text, width):
        return {"text": text, "x0": 10.0, "x1": 10.0 + width, "top": 100.0}

    def test_a_clean_page_scores_zero(self):
        """ควบคุมเชิงลบ — เล่มที่ถูกต้อง 4 เล่มได้ 0 ทุกหน้า ห้ามมี false positive"""
        page = self._Page([self._char("ก", 7.0), self._char(" ", 3.5),
                           self._char("ั", 0.0), self._char("่", 0.0)])
        self.assertEqual(checker_module.font_damage_score(page, "กัน ปกติ"), 0)

    def test_a_zero_width_letter_is_a_damaged_font(self):
        """ฟอนต์ map วรรณยุกต์ไปเป็นตัวอักษรอื่น ตัวนั้นจะกว้างศูนย์ทั้งที่ไม่ใช่วรรณยุกต์"""
        page = self._Page([self._char("ก", 7.0), self._char("B", 0.0)])
        self.assertEqual(checker_module.font_damage_score(page, "กB"), 1)

    def test_an_unmapped_glyph_counts_too(self):
        page = self._Page([self._char("ก", 7.0)])
        self.assertEqual(
            checker_module.font_damage_score(page, "ก(cid:127)(cid:128)"), 2)

    def test_the_report_lists_the_pages(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("if font_damaged:", source)
        block = source.split("if font_damaged:", 1)[1][:700]
        self.assertIn("page_ref(i) for i in font_damaged[:12]", block)
        self.assertIn("rep.add_info", block)          # เป็นข้อมูลประกอบ ไม่ใช่จุดผิด
        self.assertNotIn('rep.add("RED"', block)

    def test_the_wording_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th in ("ฟอนต์ในไฟล์ทำให้ระบบอ่านข้อความเพี้ยน 9 หน้า",
                   "หน้าที่พบคือ หน้า vi, หน้า vii และอีก 26 หน้า "
                   "หน้ากระดาษแสดงผลถูกต้องตามปกติ "
                   "เสียเฉพาะการดึงข้อความออกจากไฟล์ "
                   "กรุณาเปิดหน้าเหล่านี้ดูด้วยตาอีกครั้ง"):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")


class AShortCommitteeListIsReportedInRed(unittest.TestCase):
    """รายชื่อกรรมการที่ไม่ครบ = แดง และต้องอ้างถึง บฑ.1 / บฑ.2

    เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่า "ถ้าไม่ครบก็ต้องแจ้งสีแดง และอ้างอิงถึง บฑ.1
    หรือ บฑ.2" — ของเดิมขาดเป็นส้ม เพราะจำนวนที่นับได้ขึ้นกับว่าระบบอ่านตารางออกครบไหม
    เจ้าหน้าที่รับความเสี่ยงนั้นแล้ว
    """

    EXPECTED = ["Chatrapa Hudthagosol", "Promluck Sanporkha", "Karl Peltzer"]

    def _run(self, found):
        rep = Report()
        checker_module._report_committee_count(
            rep, self.EXPECTED, found, "หน้าลงนาม 2 (หน้า ii)", "บฑ.2",
            "FRONT.COMMITTEE")
        return rep

    def test_a_short_list_is_red(self):
        rep = self._run(["Chatrapa Hudthagosol", "Promluck Sanporkha"])
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_an_over_long_list_is_red_too(self):
        rep = self._run([f"Name {k}" for k in range(1, 6)])
        self.assertEqual(len(rep.zones["RED"]), 1)

    def test_both_directions_cite_the_form(self):
        for found in (["a"], [f"n{k}" for k in range(1, 6)]):
            issue = self._run(found).zones["RED"][0]
            self.assertIn("บฑ.2", issue["found"])
            self.assertIn("บฑ.2", issue["fix"])
            # ไม่ยกรายชื่อแล้ว ให้ตรวจกับฟอร์มเอง (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)
            self.assertEqual(issue["expected"], "กรุณาตรวจสอบรายชื่อกับ บฑ.2 อีกครั้ง")
            for name in self.EXPECTED:
                self.assertNotIn(name, issue["expected"])

    def test_a_matching_count_reports_nothing(self):
        """ควบคุมเชิงลบ — ครบพอดีต้องเงียบ กฎนี้ไม่เทียบชื่อ"""
        rep = self._run(["ใครก็ได้", "อีกคน", "คนที่สาม"])
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["ORANGE"], [])


class ADuplicatedChapterInTheTocSaysWhichOne(unittest.TestCase):
    """สารบัญที่พิมพ์บทซ้ำ ต้องบอกว่าซ้ำบทไหนและอยู่หน้าไหน

    เล่มจริง (ก.ย. 2569) สารบัญหน้า ix พิมพ์ CHAPTER 2 กับ CHAPTER 3 ซ้ำอีกรอบ
    ระบบฟ้องว่า "สารบัญมี 8 บท เนื้อหามี 6 บท / จำนวนบทต้องเท่ากัน" เจ้าหน้าที่เปิด
    เล่มเห็น 6 บทตามที่ควรเป็น เลยนึกว่าระบบนับผิด — เรนเดอร์หน้า ix ออกมาดูแล้ว
    ยืนยันว่าสารบัญพิมพ์ซ้ำจริง ระบบไม่ได้นับผิด แต่ข้อความบอกไม่ตรงปัญหา
    """

    def test_the_finding_names_the_duplicated_chapters(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("_toc_numbers = [c[0] for c in toc_ch]", 1)[1][:1400]
        # ต้องบอกทั้งจำนวนบทและชี้บทที่ซ้ำ ในข้อเดียว
        self.assertIn("เพราะสารบัญพิมพ์ซ้ำ", block)
        self.assertIn("สารบัญมี {len(toc_ch) + len(toc_bare)} บท เนื้อหามี {len(body_ch)} บท", block)
        self.assertIn("_toc_chapter_label(n, toc_ch)", block)
        # ต้องชี้หน้าที่ซ้ำ ไม่ใช่ตำแหน่งลอย ๆ ว่า "สารบัญ vs เนื้อหา"
        self.assertIn("page_ref(_at[-1])", block)

    def test_the_plain_count_message_is_the_fallback(self):
        """ควบคุมเชิงลบ — จำนวนไม่เท่ากันโดยไม่มีบทซ้ำ ยังต้องฟ้องแบบเดิม"""
        source = inspect.getsource(checker_module.run_check)
        block = source.split("_toc_numbers = [c[0] for c in toc_ch]", 1)[1][:1400]
        self.assertIn('_want, _fix = "จำนวนบทต้องเท่ากัน"', block)

    def test_the_wording_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th in ("สารบัญมี 8 บท เนื้อหามี 6 บท เพราะสารบัญพิมพ์ซ้ำ: "
                   'บทที่ 2 "LITERATURE REVIEW" และ บทที่ 3 "RESEARCH METHODOLOGY"',
                   "แต่ละบทต้องมีรายการเดียวในสารบัญ",
                   "ลบรายการที่ซ้ำออกจากสารบัญ"):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")


class TheProgrammeChairBoxReportsASpellingMistakeInTheBooksCase(unittest.TestCase):
    """ช่องประธานหลักสูตร: บอกว่าสะกดผิด และค่าที่ต้องแก้เป็นใช้ตัวพิมพ์ตามเล่ม (ก.ย. 2569)

    รายงานจริง (6736545 PHIE/M) เขียนว่า ต่างที่ "Disease" ต้องเป็น "DISEASES" / ต้องแก้เป็น
    "PUBLIC HEALTH INFECTIOUS DISEASES AND EPIDEMIOLOGY" — เจ้าหน้าที่: "ชื่อหลักสูตรมันต้องเป็น
    Sentence Case ซึ่งถูกแล้ว แต่สะกดผิดก็แจ้งผิดไป"
    """

    PRINTED = "Public Health Infectious Disease and Epidemiology"
    WANT = "PUBLIC HEALTH INFECTIOUS DISEASES AND EPIDEMIOLOGY"

    def _issue(self, bottom):
        rep = Report()
        checker_module._institution_mismatch(
            rep, "หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", "ชื่อสาขา", self.WANT, bottom,
            "ช่องประธานหลักสูตร (มุมล่างขวา)", "FRONT.COMMITTEE")
        self.assertEqual(rep.zones["ORANGE"], [])        # สะกดผิด = แดง (ต.ค. 2569)
        return rep.zones["RED"][0]

    def test_it_says_misspelled_and_keeps_the_books_case(self):
        issue = self._issue("Dean, Faculty of Graduate Studies Program Director "
                            + self.PRINTED + " Programme")
        self.assertIn("สะกดชื่อสาขาผิด", issue["found"])
        self.assertIn('ต้องเป็น "Diseases"', issue["found"])
        self.assertIn('"Public Health Infectious Diseases and Epidemiology"', issue["expected"])
        self.assertNotIn(self.WANT, issue["found"] + issue["expected"])

    def test_the_summary_line_asks_for_the_right_spelling_only(self):
        rep = Report()
        checker_module._institution_mismatch(
            rep, "หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", "ชื่อสาขา", self.WANT,
            self.PRINTED, "ช่องประธานหลักสูตร (มุมล่างขวา)", "FRONT.COMMITTEE")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('ต้องแก้เป็น "Public Health Infectious Diseases and Epidemiology"', summary)

    def test_an_all_caps_box_gets_an_all_caps_correction(self):
        """ควบคุมเชิงลบ — ตามตัวพิมพ์ของเล่ม ไม่ใช่บังคับเป็น Sentence Case"""
        self.assertEqual(checker_module.match_printed_case(self.WANT, self.PRINTED.upper()),
                         self.WANT)

    def test_thai_text_is_left_alone(self):
        self.assertEqual(checker_module.match_printed_case("สาธารณสุขศาสตร์", "สาธารณสุขศาสตร"),
                         "สาธารณสุขศาสตร์")

    def test_short_acronyms_and_small_words(self):
        self.assertEqual(checker_module.match_printed_case(
            "HIV AND AIDS OF THE WORLD", "Hiv and Aids"), "Hiv and Aids of the World")
        self.assertEqual(checker_module.match_printed_case(
            "ICT FOR HEALTH", "Information Technology"), "ICT for Health")


class TheExamPageHeadMustBeDeanOrDirector(unittest.TestCase):
    """หน้าลงนาม 2 มุมล่างขวา: ตำแหน่งต้องเป็น Dean หรือ Director ไม่ใช่ Program Director (ก.ย. 2569)

    เจ้าหน้าที่: "หน้า ii หรือ ข ... มุมล่างขวา ต้องเป็น Dean ก็ Director ไม่ใช่ Program director"
    เล่มจริง 6736545 PHIE/M คัดช่องนี้มาจากหน้าลงนาม 1 ทั้งช่อง แล้วระบบไม่ฟ้องเลย
    """

    # แถวล่างสุดของหน้าลงนาม 2 ของเล่มจริง 6736545 PHIE/M (ซ้าย = บัณฑิตวิทยาลัย ถูกแล้ว)
    SIRIPHON = ("Prof. Chartchalerm Isarankura-Na- Ayudhya, Asst. Prof. Tawee Saiwichai "
                "Ph.D. (Medical Technology) Ph.D. (Tropical Medicine) Dean Program Director "
                "Faculty of Graduate Studies Master of Science Program in Public "
                "Mahidol University Health Infectious Disease and Epidemiology "
                "Faculty of Public health Mahidol University")

    # แถวล่างสุดของหน้าลงนาม 2 ของเล่มนานาชาติ สถาบันโภชนาการ (เจ้าหน้าที่ส่งมา 30 ก.ย. 2569 ว่า
    # "เล่มนี้มันไม่ฟ้อง เรื่อง Dean/Director") ช่องล่างขวายังเป็น "Dean/Director" ทั้งสองคำตามตัวอย่าง
    # ของ template ส่วน "Dean" ตัวที่สองคือช่องล่างซ้าย (บัณฑิตวิทยาลัย ถูกแล้ว)
    NUTRITION = ("Ph.D. (Medical Technology) Dean/Director Dean Institute of Nutrition "
                 "Faculty of Graduate Studies, Mahidol University Mahidol University")

    def _found(self, bottom):
        rep = Report()
        checker_module._check_faculty_head_title(rep, bottom, "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)")
        self.assertEqual(rep.zones["ORANGE"], [])      # สีแดง ไม่ใช่ส้ม (เจ้าหน้าที่สั่ง ก.ย. 2569)
        return rep.zones["RED"]

    def test_the_real_book_is_reported(self):
        issues = self._found(self.SIRIPHON)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["found"],
                         'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Program Director"')
        self.assertEqual(issues[0]["expected"], 'ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น')
        self.assertEqual(issues[0]["rule_id"], "FRONT.COMMITTEE")

    def test_every_programme_level_title_is_caught(self):
        for bottom, title in (("Dean Faculty of Graduate Studies PROGRAMME DIRECTOR Faculty of X",
                               "PROGRAMME DIRECTOR"),
                              ("Dean Programme  Director", "Programme Director"),
                              ("คณบดี ประธานหลักสูตร บัณฑิตวิทยาลัย คณะสังคมศาสตร์", "ประธานหลักสูตร"),
                              ("คณบดี ผู้อำนวยการหลักสูตร บัณฑิตวิทยาลัย", "ผู้อำนวยการหลักสูตร")):
            issues = self._found(bottom)
            self.assertEqual(len(issues), 1, bottom)
            self.assertIn(f'"{title}"', issues[0]["found"], bottom)

    def test_a_thai_book_is_told_the_thai_titles(self):
        issues = self._found("คณบดี ประธานหลักสูตร บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล")
        self.assertEqual(issues[0]["expected"],
                         'ตำแหน่งต้องเป็น "คณบดี" หรือ "ผู้อำนวยการ" เท่านั้น')

    def test_dean_and_director_pass(self):
        """ควบคุมเชิงลบ — แถวล่างของหน้าลงนาม 2 ในเล่มจริงที่ถูกต้องทุกแบบต้องไม่ฟ้อง"""
        for bottom in ("Dean Faculty of Graduate Studies, Mahidol University Dean Faculty of "
                       "Tropical Medicine Mahidol University",
                       "Dean Faculty of Graduate Studies Director Institute of Nutrition",
                       "คณบดี คณบดี บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล คณะสังคมศาสตร์และมนุษยศาสตร์",
                       "คณบดี ผู้อำนวยการ บัณฑิตวิทยาลัย สถาบันวิจัยประชากรและสังคม", ""):
            self.assertEqual(self._found(bottom), [], bottom)

    def test_a_qualification_ending_in_program_is_not_a_title(self):
        """ควบคุมเชิงลบ — "(Tropical Health Program)" ตามด้วยบรรทัด "Director" ไม่ใช่ Program Director"""
        self.assertEqual(self._found(
            "Assoc. Prof. A B, Ph.D. (Tropical Health Program) Director Institute of X"), [])

    def test_the_summary_keeps_both_choices(self):
        """ค่าที่ถูกมีสองตัวเลือก — ข้อความสรุปต้องไม่เหลือ 'ต้องแก้เป็น "Director"' ตัวเดียว"""
        rep = Report()
        checker_module._check_faculty_head_title(rep, self.SIRIPHON,
                                                 "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น', summary)
        self.assertNotIn("ต้องแก้เป็น", summary)

    def test_only_the_exam_page_is_checked(self):
        """หน้าลงนาม 1 มุมล่างขวาต้องเป็น Program Director อยู่แล้ว — ห้ามฟ้อง"""
        committees = {"advisory": ["A B"], "exam": ["C D"]}
        pages = ["Thesis Advisory Committee", "Thesis Examination Committee"]
        slot = ({1: "A B"}, {1: "Ph.D."}, self.SIRIPHON, {1: "A B"})

        class _Pdf:
            pages = [object(), object()]
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        rep = Report()
        with mock.patch.object(checker_module.pdfplumber, "open", lambda _p: _Pdf()), \
                mock.patch.object(checker_module, "signature_committee_slots", lambda _pg: slot), \
                mock.patch.object(checker_module, "sig_visible_placeholders", lambda _pg: []):
            checker_module._check_committees(rep, committees, [0, 1], pages, "x.pdf",
                                             lambda i: ["หน้า i", "หน้า ii"][i], "international", {})
        hits = [i for i in rep.zones["RED"] if "ใช้ตำแหน่ง" in i["found"]]
        self.assertEqual([i["location"] for i in hits], ["หน้าลงนาม 2 คณบดีคณะ (หน้า ii)"])

    # ------------------------------------------------------------ ยังเป็น "Dean/Director" ทั้งสองคำ
    def test_a_box_that_still_offers_both_titles_is_reported(self):
        """เจ้าหน้าที่ (30 ก.ย. 2569): เล่มนี้ไม่ฟ้องเรื่อง Dean/Director

        ช่องล่างขวาพิมพ์ "Dean/Director" ทั้งสองคำตามตัวอย่างของ template = ยังไม่ได้เลือกตำแหน่ง
        กฎเดิมจับแค่ Program Director จึงปล่อยผ่านทั้งที่ข้อความบนหน้าไม่ใช่ตำแหน่งจริง
        """
        issues = self._found(self.NUTRITION)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["found"],
                         'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Dean/Director"')
        self.assertEqual(issues[0]["expected"],
                         'ต้องเลือกตำแหน่งเดียว: "Dean" หรือ "Director" อย่างใดอย่างหนึ่ง')
        self.assertEqual(issues[0]["rule_id"], "FRONT.COMMITTEE")

    def test_the_choice_is_caught_however_it_is_spaced_or_ordered(self):
        for bottom, printed in (("Dean / Director Institute of X", "Dean / Director"),
                                ("Dean/ Director Institute of X", "Dean/ Director"),
                                ("Dean /Director Institute of X", "Dean /Director"),
                                ("DEAN/DIRECTOR Institute of X", "DEAN/DIRECTOR"),
                                ("Director/Dean Institute of X", "Director/Dean"),
                                ("Dean/\nDirector Institute of X", "Dean/ Director"),
                                ("Dean or Director Institute of X", "Dean or Director")):
            issues = self._found(bottom)
            self.assertEqual(len(issues), 1, bottom)
            self.assertIn(f'"{printed}"', issues[0]["found"], bottom)

    def test_a_thai_book_is_told_the_thai_titles_for_the_choice(self):
        for bottom in ("คณบดี/ผู้อำนวยการ บัณฑิตวิทยาลัย คณะสังคมศาสตร์",
                       "คณบดี / ผู้อำนวยการ บัณฑิตวิทยาลัย",
                       "ผู้อำนวยการ/คณบดี บัณฑิตวิทยาลัย",
                       # สระ/วรรณยุกต์ของภาษาไทยใน PDF เพี้ยนประจำ (ตัดทิ้ง หรือแยกตัวออกมา)
                       "คณบด/ผอานวยการ บัณฑิตวิทยาลัย",
                       "คณบดี/ผูอํานวยการ บัณฑิตวิทยาลัย"):
            issues = self._found(bottom)
            self.assertEqual(len(issues), 1, bottom)
            self.assertEqual(issues[0]["found"],
                             'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "คณบดี/ผู้อำนวยการ"', bottom)
            self.assertEqual(issues[0]["expected"],
                             'ต้องเลือกตำแหน่งเดียว: "คณบดี" หรือ "ผู้อำนวยการ" อย่างใดอย่างหนึ่ง',
                             bottom)

    def test_two_titles_side_by_side_without_a_slash_are_not_a_choice(self):
        """ควบคุมเชิงลบ — แถวล่างสุดเรียงตามลำดับการอ่านของสองช่อง

        ช่องซ้าย (คณบดีบัณฑิตวิทยาลัย) กับช่องขวาที่เลือกคำเดียวแล้วมาต่อกันเป็น "Dean Director" /
        "คณบดี ผู้อำนวยการ" ได้ในเล่มที่ถูกต้อง ห้ามฟ้อง (ถ้าเทียบแค่ว่าสองคำอยู่ติดกัน หรือใช้ norm ที่
        ตัดช่องว่างและเครื่องหมายทิ้ง เล่มพวกนี้จะโดนฟ้องผิดทั้งหมด)
        """
        for bottom in ("Dean Director Institute of Nutrition Faculty of Graduate Studies",
                       "Director Dean Institute of Nutrition",
                       "Dean\nDirector Institute of Nutrition",
                       "Dean\n  Director",
                       "Ph.D. (Medical Technology) Dean Institute of Nutrition Director",
                       "คณบดี ผู้อำนวยการ บัณฑิตวิทยาลัย สถาบันวิจัยประชากรและสังคม",
                       "คณบดี\nผู้อำนวยการ บัณฑิตวิทยาลัย",
                       "ผู้อำนวยการ คณบดี บัณฑิตวิทยาลัย"):
            self.assertEqual(self._found(bottom), [], bottom)

    def test_the_choice_and_the_programme_title_are_reported_separately(self):
        issues = self._found("Dean/Director Program Director Institute of X")
        self.assertEqual(len(issues), 2)
        self.assertEqual({i["found"] for i in issues},
                         {'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Program Director"',
                          'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Dean/Director"'})

    def test_the_summary_tells_the_student_to_pick_one(self):
        """ประโยค expected ห้ามจบด้วยเครื่องหมายคำพูด ไม่งั้นข้อความสรุปดึงตัวท้ายไปพิมพ์เป็น
        'ต้องแก้เป็น "Director"' ตัวเดียว ทั้งที่ค่าที่ถูกมีสองตัวเลือก"""
        rep = Report()
        checker_module._check_faculty_head_title(rep, self.NUTRITION,
                                                 "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('ต้องเลือกตำแหน่งเดียว: "Dean" หรือ "Director" อย่างใดอย่างหนึ่ง', summary)
        self.assertNotIn("ต้องแก้เป็น", summary)

    # ------------------------------------------------------------ ตรวจแม้ไม่มีรายชื่อกรรมการจาก eThesis
    def _without_committees(self, bottom, pages=None, sig_pages=(0, 1), opener=None):
        pages = pages or ["Thesis Advisory Committee", "Thesis Examination Committee"]

        class _Pdf:
            pages = [object(), object()]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        rep = Report()
        with mock.patch.object(checker_module.pdfplumber, "open", opener or (lambda _p: _Pdf())), \
                mock.patch.object(checker_module, "signature_committee_slots",
                                  lambda _pg: ({}, {}, bottom, {})):
            checker_module._check_signature_heads_without_committees(
                rep, list(sig_pages), pages, "x.pdf", lambda i: ["หน้า i", "หน้า ii"][i])
        return rep

    def test_the_head_title_is_checked_even_without_committee_data(self):
        """ไฟล์ eThesis ไม่บังคับแนบ และอ่านพลาดได้ (เช่นแนบผิดหน้า) run_check เดิมเรียกตรวจหน้าลงนาม
        ก็ต่อเมื่อมีรายชื่อกรรมการ ข้อนี้ไม่ต้องใช้รายชื่อ จึงหลุดไปทั้งที่ระบบเห็นข้อความครบ"""
        rep = self._without_committees(self.NUTRITION)
        self.assertEqual([i["location"] for i in rep.zones["RED"]],
                         ["หน้าลงนาม 2 คณบดีคณะ (หน้า ii)"])      # หน้าลงนาม 1 ไม่ถูกตรวจ
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_without_committee_data_a_program_director_box_is_reported_too(self):
        rep = self._without_committees(self.SIRIPHON)
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertIn('"Program Director"', rep.zones["RED"][0]["found"])

    def test_without_committee_data_a_correct_page_stays_quiet(self):
        rep = self._without_committees(
            "Dean Faculty of Graduate Studies, Mahidol University Dean Faculty of Engineering")
        self.assertEqual(rep.zones["RED"], [])

    def test_a_swapped_heading_does_not_skip_the_check(self):
        """หัวข้อบนหน้าลำดับสองบอกว่าเป็นหน้าที่ปรึกษา ยังตรวจตามลำดับหน้า (อัปเดต 1.25.2 เจ้าของ 3 ธ.ค. 2569
        "คุณต้องรู้สิต่อจากหน้าปกต้องเป็นหน้าลงนาม 1 เสมอ" — เดิมไม่ฟ้อง ปล่อยให้รายการม่วง "อาจสลับหน้ากัน")"""
        rep = self._without_committees(
            self.NUTRITION, pages=["Thesis Examination Committee", "Thesis Advisory Committee"])
        self.assertEqual([i["location"] for i in rep.zones["RED"]], ["หน้าลงนาม 2 คณบดีคณะ (หน้า ii)"])

    def test_an_unreadable_book_does_not_break_the_run(self):
        def broken(_path):
            raise OSError("cannot open")
        rep = self._without_committees(self.NUTRITION, opener=broken)
        self.assertEqual(rep.zones["RED"], [])

    def test_both_paths_report_the_same_thing(self):
        """เส้นทางที่มีรายชื่อ (_check_committees) กับที่ไม่มี ต้องให้ข้อตำแหน่งเหมือนกันทุกตัวอักษร
        ไม่งั้นสองที่เริ่มเดินคนละทางเมื่อมีใครแก้เงื่อนไขที่เดียว"""
        committees = {"advisory": ["A B"], "exam": ["C D"]}
        pages = ["Thesis Advisory Committee", "Thesis Examination Committee"]

        class _Pdf:
            pages = [object(), object()]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def with_names(bottom):
            slot = ({1: "A B"}, {1: "Ph.D."}, bottom, {1: "A B"})
            rep = Report()
            with mock.patch.object(checker_module.pdfplumber, "open", lambda _p: _Pdf()), \
                    mock.patch.object(checker_module, "signature_committee_slots", lambda _pg: slot), \
                    mock.patch.object(checker_module, "sig_visible_placeholders", lambda _pg: []):
                checker_module._check_committees(rep, committees, [0, 1], pages, "x.pdf",
                                                 lambda i: ["หน้า i", "หน้า ii"][i],
                                                 "international", {})
            return rep

        for bottom in (self.NUTRITION, self.SIRIPHON, "Dean Dean Faculty of X",
                       "คณบดี/ผู้อำนวยการ บัณฑิตวิทยาลัย", "Dean/Director Program Director"):
            def heads(rep):
                return sorted((i["location"], i["found"], i["expected"], i["fix"])
                              for i in rep.zones["RED"] + rep.zones["ORANGE"]
                              if "ใช้ตำแหน่ง" in i["found"])
            self.assertEqual(heads(with_names(bottom)),
                             heads(self._without_committees(bottom)), bottom)

    def test_run_check_falls_back_to_it_when_there_are_no_committees(self):
        """ล็อกการต่อสาย ไม่ใช่ล็อกแค่ตัวฟังก์ชัน — อัปเดต 1.24.1 ย้ายสองกิ่งนี้ไปอยู่ใน _check_signature_boxes
        (ขั้นที่ 1 ใช้ร่วม) ซึ่ง run_check เรียก"""
        self.assertIn("_check_signature_boxes(rep, A, sig_pages, pages, pdf_path, page_ref, page_labels)",
                      inspect.getsource(checker_module.run_check))
        source = inspect.getsource(checker_module._check_signature_boxes)
        with_names = source.index("return _check_committees(")
        without = source.index(
            "_check_signature_heads_without_committees(rep, sig_pages, pages, pdf_path, page_ref,")
        self.assertLess(with_names, without)
        between = source[with_names:without]
        self.assertIn("return _check_committees(", between)   # มีรายชื่อ = จบที่ _check_committees ไม่ตกมากิ่งนี้

    def test_it_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for text in ('ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Program Director"',
                     'ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น',
                     "ใช้ตำแหน่งของหัวหน้าส่วนงาน ส่วนประธานหลักสูตรลงนามในหน้าลงนาม 1",
                     'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Dean/Director"',
                     'ต้องเลือกตำแหน่งเดียว: "Dean" หรือ "Director" อย่างใดอย่างหนึ่ง',
                     "เลือกเหลือคำเดียวตามหัวหน้าส่วนงานของนักศึกษา แล้วลบอีกคำออก",
                     "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)"):
            en = i18n.tr_en(text, pairs)
            self.assertEqual(i18n.re.findall(r"[ก-๙]+", en), [], en)


class AQualificationIsReadFromItsOwnCell(unittest.TestCase):
    """คุณวุฒิใต้ชื่อกรรมการ: ดูข้อความในช่องเดียวกัน ไม่ใช่ "บรรทัดถัดไป" เป๊ะ (ก.ย. 2569)

    เล่มจริง 6736545 PHIE/M หน้า ii ฟ้องแดง "ไม่พบคุณวุฒิใต้ชื่อกรรมการ "Sutthichai Nakphook""
    ทั้งที่ "Ph.D. (Clinical epidemiology)" พิมพ์อยู่ใต้ชื่อ — ป้าย "Candidate" ช่องซ้าย (y=350)
    สูงกว่าคุณวุฒิช่องขวา (y=357) 7 pt จึงแยกเป็นคนละบรรทัด พิกัดข้างล่างคัดมาจากเล่มจริง
    """

    def _words(self, degree=True, label=True):
        def w(text, top, x0):
            return {"text": text, "top": top, "x0": x0}
        words = [w("………………", 322.4, 113.4), w("………………", 322.4, 305.2),
                 w("Miss", 336.2, 113.4), w("Siriphon", 336.2, 139.8), w("Siwina", 336.2, 184.2),
                 w("Sutthichai", 336.2, 305.2), w("Nakphook", 336.2, 356.9),
                 w("Candidate", 350.0, 113.4)]
        if degree:
            words += [w("Ph.D.", 357.0, 305.2), w("(Clinical", 357.0, 335.6),
                      w("epidemiology)", 357.0, 380.5)]
        if label:
            words.append(w("Chair", 377.6, 305.2))
        words += [w("………………", 419.1, 305.2),
                  w("Hathaichon", 432.9, 305.2), w("Inchai", 432.9, 363.5),
                  w("Dr.P.H", 446.7, 305.2), w("Member", 460.5, 305.2),
                  w("………………", 600.0, 113.4), w("………………", 600.0, 305.2),
                  w("Dean", 640.0, 113.4), w("Dean", 640.0, 305.2)]
        return words

    def _slots(self, **kw):
        page = SignatureCommitteeTests._Page(842, 595, self._words(**kw))
        return signature_committee_slots(page)

    def test_the_real_books_qualification_is_found(self):
        members, quals, _bottom, _raw = self._slots()
        self.assertEqual(members[1], "Sutthichai Nakphook")
        self.assertEqual(quals[1], "Ph.D. (Clinical epidemiology)")
        self.assertEqual(quals[2], "Dr.P.H")            # แถวปกติยังได้บรรทัดถัดจากชื่อเหมือนเดิม

    def test_a_role_label_is_not_a_qualification(self):
        """ควบคุมเชิงลบ — ไม่มีคุณวุฒิ มีแต่ป้าย "Chair" ต้องยังนับว่าไม่มีคุณวุฒิ"""
        _members, quals, _bottom, _raw = self._slots(degree=False)
        self.assertEqual(quals[1], "")

    def test_an_empty_cell_still_has_no_qualification(self):
        """ควบคุมเชิงลบ — ใต้ชื่อไม่มีอะไรเลยจนถึงเส้นประถัดไป"""
        _members, quals, _bottom, _raw = self._slots(degree=False, label=False)
        self.assertEqual(quals[1], "")

    def test_the_red_finding_goes_away_on_the_signature_page(self):
        def run(**kw):
            page = SignatureCommitteeTests._Page(842, 595, self._words(**kw))

            class _Pdf:
                pages = [page, page]
                def __enter__(self):
                    return self
                def __exit__(self, *exc):
                    return False

            rep = Report()
            with mock.patch.object(checker_module.pdfplumber, "open", lambda _p: _Pdf()), \
                    mock.patch.object(checker_module, "sig_visible_placeholders", lambda _pg: []):
                checker_module._check_committees(
                    rep, {"exam": ["Sutthichai Nakphook", "Hathaichon Inchai"]}, [0, 1],
                    ["Thesis Advisory Committee", "Thesis Examination Committees"], "x.pdf",
                    lambda i: ["หน้า i", "หน้า ii"][i], "international", {})
            return [i["found"] for i in rep.zones["RED"] if "ไม่พบคุณวุฒิ" in i["found"]]

        self.assertEqual(run(), [])
        self.assertEqual(run(degree=False),
                         ['ไม่พบคุณวุฒิใต้ชื่อกรรมการ "Sutthichai Nakphook"'])


class AbstractBoldTellsTheStudentTheRule(unittest.TestCase):
    """ข้อตัวหนาในบทคัดย่อต้องบอกด้วยว่า "ต้องเป็นอะไร" ไม่ใช่บอกแค่ว่าพบอะไร

    เจ้าหน้าที่สั่ง (ก.ย. 2569) หลังเห็นข้อความสรุปของเล่มจริง 6237391 EGCH/M:
    *"แก้ไข สรุปนิดนึง โดยเพิ่มว่า ในหน้าบทคัดย่อต้องไม่มีตัวหนา"* — ของเดิมบรรทัด
    "ควรเป็น" เขียนว่า "แจ้งเป็นข้อสังเกต ... แต่เล่มยังผ่านได้" ซึ่งเป็นบรรทัดที่เขียนถึง
    เจ้าหน้าที่ จึงถูกตัวกรองตัดออกจากข้อความที่ส่งนักศึกษา เหลือแค่ "มีข้อความตัวหนา: ..."
    ลอย ๆ โดยไม่มีบรรทัดบอกว่าต้องทำอะไร
    """

    # ถ้อยคำของเจ้าหน้าที่เอง (ก.ย. 2569) "หน้าบทคัดย่อต้องไม่มีข้อความตัวหนา แต่ให้เป็นข้อสังเกต"
    RULE = "หน้าบทคัดย่อต้องไม่มีข้อความตัวหนา"
    STAFF = ("เป็นข้อสังเกต เล่มยังผ่านได้ หัวข้อบทคัดย่อเป็นตัวหนาตาม template ได้ "
             "เจ้าหน้าที่พิจารณาว่าต้องแก้หรือไม่")

    def _summary(self, **kw):
        rep = checker_module.Report()
        rep.add(checker_module.ABSTRACT_BOLD_ZONE, "front_matter",
                "บทคัดย่ออังกฤษ (หน้า iv)",
                'มีข้อความตัวหนา: "DEVELOPMENT OF NI-BASED CATALYST"',
                self.RULE, self.STAFF, "FORMAT.ABSTRACT_BOLD")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        return checker_module.plain_summary(report, **kw)

    def test_the_rule_is_in_the_message_sent_to_the_student(self):
        """ข้อสีเหลืองเข้าข้อความสรุปเมื่อเจ้าหน้าที่กด "ไม่ผ่าน" ให้ข้อนั้น"""
        self.assertIn(self.RULE, self._summary(failed=["YELLOW:0"]))

    def test_an_unjudged_observation_still_stays_out(self):
        """ยังไม่กด = เล่มผ่าน ข้อสังเกตไม่ถูกส่งไปหานักศึกษา (พฤติกรรมเดิม ไม่เปลี่ยน)"""
        text = self._summary()
        self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text)
        self.assertNotIn(self.RULE, text)

    def test_the_staff_line_never_reaches_the_student(self):
        """ควบคุมเชิงลบ — บรรทัดที่บอกว่า "ผ่านได้" ยังต้องไม่หลุดไปหานักศึกษา"""
        self.assertTrue(checker_module.is_staff_only_line(self.STAFF))
        text = self._summary(failed=["YELLOW:0"])
        self.assertNotIn("ผ่านได้", text)
        self.assertNotIn("เจ้าหน้าที่", text)

    def test_the_checker_emits_exactly_this_wording(self):
        """ตั้งแต่ 1.22 ข้อเหลืองนี้ย้ายไปอยู่ใน FORMAT.FRONT_BOLD (ส้ม) — เจ้าของยืนยัน 2 ธ.ค. 2569

        template ไม่ทำหัวข้อบทคัดย่อเป็นตัวหนา ข้อยกเว้นหัวข้อจึงเลิกใช้ ถ้อยคำใหม่ยังบอก
        นักศึกษาว่า "หน้าบทคัดย่อต้องไม่มีตัวหนา" ตามที่เจ้าหน้าที่สั่งไว้เมื่อ ก.ย. 2569 · 1.22.1 (เจ้าของ 3 ธ.ค. 2569) บอกเป็น
        ข้อย่อยต่อท่อนที่หนา '- "บทคัดย่อ": เปลี่ยนเป็นตัวธรรมดา'
        """
        run_source = inspect.getsource(checker_module.run_check)
        self.assertNotIn('"' + self.RULE + '"', run_source)
        self.assertNotIn('"FORMAT.ABSTRACT_BOLD"', run_source)
        self.assertNotIn("เป็นข้อสังเกต เล่มยังผ่านได้ หัวข้อบทคัดย่อเป็นตัวหนา", run_source)
        self.assertIn("front_bold_abstract(", inspect.getsource(checker_module._report_front_bold))
        self.assertEqual(['- "ABSTRACT": เปลี่ยนเป็นตัวธรรมดา'],
                         checker_module.front_bold_items([('"ABSTRACT"', False)]))

    def test_it_stays_a_yellow_observation(self):
        """เจ้าหน้าที่สั่ง "แต่ให้เป็นข้อสังเกต" — ระดับของข้อต้องไม่เปลี่ยนเป็นต้องแก้"""
        self.assertEqual(checker_module.ABSTRACT_BOLD_ZONE, "YELLOW")
        rep = checker_module.Report()
        rep.add(checker_module.ABSTRACT_BOLD_ZONE, "front_matter",
                "บทคัดย่ออังกฤษ (หน้า iv)", 'มีข้อความตัวหนา: "X"',
                self.RULE, self.STAFF, "FORMAT.ABSTRACT_BOLD")
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        self.assertEqual(report["verdict"], "ผ่าน")

    def test_the_heading_exemption_is_not_sent_to_the_student(self):
        """หัวข้อบทคัดย่อไม่เคยถูกฟ้องอยู่แล้ว (_is_abstract_heading)

        ถ้าเขียนข้อยกเว้นปนไว้ในบรรทัดที่ส่งนักศึกษา นักศึกษาอาจไปแก้หัวข้อที่ถูกอยู่แล้ว
        ให้ผิด จึงเก็บไว้ในบรรทัดของเจ้าหน้าที่บนการ์ดแทน
        """
        self.assertTrue(checker_module._is_abstract_heading("ABSTRACT"))
        self.assertTrue(checker_module._is_abstract_heading("บทคัดย่อ"))
        self.assertNotIn("ยกเว้น", self.RULE)
        self.assertIn("หัวข้อบทคัดย่อเป็นตัวหนา", self.STAFF)
        self.assertNotIn("หัวข้อบทคัดย่อ", self._summary(failed=["YELLOW:0"]))

    def test_the_english_report_has_both_lines(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for line in (self.RULE, self.STAFF):
            self.assertEqual(i18n.translation_problems(line, i18n.tr_en(line, pairs)), [])
        self.assertIn("no bold text", i18n.tr_en(self.RULE, pairs))


class ACaseOnlyTitleDifferenceSaysWhereItIs(unittest.TestCase):
    """ต่างกันแค่ตัวพิมพ์เล็ก-ใหญ่ ต้องบอกว่าคำไหน ไม่ใช่โชว์สองบรรทัดที่เหมือนกันเป๊ะ

    เจ้าหน้าที่ยืนยัน (ก.ย. 2569) ว่า "ตัวพิมพ์เล็กใหญ่ ถือว่าไม่ตรง" — ยังต้องฟ้อง
    แต่เล่มจริง 6237391 EGCH/M ฟ้องแล้วอ่านไม่ออกว่าต่างตรงไหน เพราะ describe_diff
    เทียบแบบตัวใหญ่หมดจึงไม่เห็นความต่าง ("NI-BASED" กับ "Ni-BASED" สัญลักษณ์ธาตุ)
    """

    BOOK = ("DEVELOPMENT OF NI-BASED CATALYST FOR PRODUCTION OF "
            "BIOMETHANE FUEL FROM BIOGAS VIA CO2 METHANATION")
    APPROVED = BOOK.replace("NI-", "Ni-")

    def test_it_names_the_word_whose_case_differs(self):
        compared = checker_module.compare_values(self.BOOK, self.APPROVED, "title")
        self.assertEqual(compared["status"], "case")
        detail = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.APPROVED)
        self.assertIn('ต่างที่ตัวพิมพ์เล็ก-ใหญ่ "NI-BASED" ต้องเป็น "Ni-BASED"', detail)

    def test_the_case_rule_itself_did_not_change(self):
        """ควบคุมเชิงลบ — ยังถือว่าไม่ตรง ไม่ใช่ปล่อยผ่าน"""
        self.assertTrue(checker_module.MATCH_RULES["title"]["case_sensitive"])
        self.assertNotEqual(
            checker_module.compare_values(self.BOOK, self.APPROVED, "title")["status"],
            "exact")

    def test_a_real_word_difference_still_wins(self):
        """ข้อความที่ต่างกันจริงต้องใช้คำอธิบายเดิม ไม่ใช่ไปบอกว่าเป็นเรื่องตัวพิมพ์"""
        book = self.APPROVED.replace("CO2", "CO")
        detail = checker_module.title_mismatch_detail(
            "ชื่อเรื่อง", checker_module.compare_values(book, self.APPROVED, "title"),
            self.APPROVED)
        self.assertNotIn("ตัวพิมพ์เล็ก-ใหญ่", detail)

    def test_a_whole_title_in_another_case_is_not_listed_word_by_word(self):
        """ทั้งชื่อเรื่องเขียนคนละแบบ ไล่ทีละคำไม่ช่วย ให้ดูข้อความที่ถูกต้องแทน"""
        self.assertEqual(checker_module.describe_case_diff(
            "Development Of A New System For Testing",
            "DEVELOPMENT OF A NEW SYSTEM FOR TESTING"), "")

    def test_the_english_report_reads_as_a_sentence(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        line = checker_module.describe_case_diff(self.BOOK, self.APPROVED)
        en = i18n.tr_en(line, pairs)
        self.assertEqual(i18n.translation_problems(line, en), [])
        self.assertIn("the letter case differs", en)
        # ต้องตรวจ "ทั้งประโยคของการ์ด" ด้วย ไม่ใช่เฉพาะท่อนที่อธิบายความต่าง —
        # ท่อนเดี่ยวมีกฎเต็มประโยครองรับ ลำดับกฎจึงไม่มีผล แต่ประโยคเต็มต้องอาศัย
        # การแทนที่ทีละท่อน ซึ่งกฎ "ต้องเป็น ..." ทั่วไปจะมากินท่อนหลังก่อนได้
        detail = checker_module.title_mismatch_detail(
            "ชื่อเรื่อง",
            checker_module.compare_values(self.BOOK, self.APPROVED, "title"),
            self.APPROVED)
        whole = i18n.tr_en(detail, pairs)
        self.assertIn("the letter case differs", whole)
        self.assertNotIn("Must be", whole)   # กฎทั่วไปต้องไม่มากินท่อนหลังก่อน

    def test_the_summary_line_is_translated_too(self):
        """ข้อความสรุปตัดท่อน 'ต้องเป็น "..."' ออก เหลือรูปที่กฎชุดบนจับไม่ได้

        เจ้าหน้าที่เจอจริง (ก.ย. 2569 เล่ม 6736945 NUFS/M): ข้อความอังกฤษที่ส่งนักศึกษา
        มี "ต่างที่ตัวพิมพ์เล็ก-ใหญ่" ค้างเป็นภาษาไทยกลางประโยค
        """
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        title = "UTILIZATION OF CAMELINA NAHEEL: A CULTIVAR OF CAMELINA SATIVA OILSEED"
        approved = "UTILIZATION OF CAMELINA NAHEEL: A CULTIVAR OF Camelina sativa OILSEED"
        detail = checker_module.title_mismatch_detail(
            "ชื่อเรื่อง", checker_module.compare_values(title, approved, "title"), approved)
        line = checker_module._prose_found(detail)
        self.assertIn('ต่างที่ตัวพิมพ์เล็ก-ใหญ่ "CAMELINA" และ "SATIVA"', line)
        en = i18n.tr_en(line, pairs)
        self.assertEqual(i18n.translation_problems(line, en), [])
        self.assertIn('the letter case differs in "CAMELINA" and "SATIVA"', en)
        for words, wanted in ((['"A"'], 'in "A"'),
                              (['"A"', '"B"', '"C"'], 'in "A", "B" and "C"')):
            short = "ต่างที่ตัวพิมพ์เล็ก-ใหญ่ " + " และ ".join(words)
            en = i18n.tr_en(short, pairs)
            self.assertEqual(i18n.translation_problems(short, en), [], short)
            self.assertIn("the letter case differs " + wanted, en)

    def test_the_acknowledgements_author_lines_are_translated(self):
        """สามถ้อยคำของชื่อผู้เขียนท้ายกิตติกรรมประกาศ มีคำแปลแค่อันเดียว (ก.ย. 2569)"""
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for line in ("พบชื่อผู้เขียนท้ายกิตติกรรมประกาศ แต่ตัวพิมพ์ไม่ตรงรูปแบบ: "
                     "her presence and support. Zain ul Abideen",
                     "พบชื่อผู้เขียนในกิตติกรรมประกาศ แต่ไม่อยู่ในส่วนท้าย",
                     "ไม่พบชื่อผู้เขียนในส่วนท้ายของกิตติกรรมประกาศ"):
            en = i18n.tr_en(line, pairs)
            self.assertEqual(i18n.translation_problems(line, en), [], line)
            self.assertIn("author's name", en)


class NoStaffLineReachesTheStudent(unittest.TestCase):
    """ข้อความสรุปถึงนักศึกษาต้องไม่มีบรรทัดที่เขียนถึงเจ้าหน้าที่ (ก.ย. 2569)

    เจ้าหน้าที่: "ไม่ต้องเอาข้อความที่เขียนถึงเจ้าหน้าที่ไปแจ้งนักศึกษา" — เล่มจริง 6736545 ได้บรรทัด
    "เจ้าหน้าที่ตรวจสอบว่าเป็นหน้าภาพ/หน้าว่าง ..." ในกลุ่มรอยืนยัน และการ์ดเหลืองหน้าว่างที่กด ✗
    ได้ "... เป็นข้อสังเกตและผ่านได้" ในกลุ่มกรุณาแก้ไข
    """

    STAFF_LINES = (
        "เจ้าหน้าที่ตรวจสอบว่าเป็นหน้าภาพ/หน้าว่าง และเลขหน้ายังเรียงถูกต้อง",
        "หน้าลักษณะนี้ที่การเรียงเลขหน้ายังคงถูกต้องเป็นข้อสังเกตและผ่านได้",
        "ตรวจว่าเป็นหน้าภาพหรือหน้าว่างที่ตั้งใจเว้นไว้", "ตรวจด้วยตา",
        "แจ้งเป็นข้อสังเกตเรื่องตัวหนา แต่เล่มยังผ่านได้", "เจ้าหน้าที่พิจารณาว่าต้องแก้หรือไม่",
        "เป็นข้อสังเกต เล่มยังผ่านได้ เจ้าหน้าที่พิจารณาว่าต้องแก้หรือไม่",
        "เจ้าหน้าที่ตรวจสอบรูปแบบตัวหนาในบทคัดย่อ",
        "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
        "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้",
    )
    # คำที่ห้ามโผล่ในบรรทัดสั่งแก้ของข้อความสรุป — เขียนแยกจากค่าคงที่ในเครื่องตรวจโดยตั้งใจ
    # ถ้าใช้ค่าคงที่ตัวเดียวกัน เทสต์จะผ่านไปพร้อมกับตัวกรองที่พัง
    BANNED = ("เจ้าหน้าที่", "ข้อสังเกต", "ผ่านได้")
    BANNED_LEADS = ("ตรวจว่า", "ตรวจด้วยตา")

    def _clean(self, line):
        line = line.strip()
        return not any(w in line for w in self.BANNED) and not line.startswith(self.BANNED_LEADS)

    def test_the_known_staff_lines_are_recognised(self):
        for line in self.STAFF_LINES:
            self.assertTrue(checker_module.is_staff_only_line(line), line)

    def test_student_directives_are_kept(self):
        """ควบคุมเชิงลบ — บรรทัดสั่งแก้ปกติต้องยังไปถึงนักศึกษา"""
        for line in ('ต้องแก้เป็น "LITERATURE REVIEW"', "หัวข้อหลักในสารบัญต้องเป็นตัวหนา",
                     'ต้องเป็นเลขหน้า "ก"', "ช่องกรรมการที่ไม่ได้ใช้ต้องเปลี่ยนสีตัวอักษรเป็นสีขาว",
                     "จำนวนหน้าที่ระบุต้องเท่ากับเลขหน้าสุดท้ายของเล่ม",
                     'ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น'):
            self.assertFalse(checker_module.is_staff_only_line(line), line)

    def test_the_blank_page_items_reach_the_student_without_staff_lines(self):
        rep = Report()
        rep.add("ORANGE", "-", "หน้า 140 ถึง หน้า 145 (6 หน้า)",
                "ระบบดึงข้อความจากหน้านี้ไม่ได้ (มีเฉพาะเลขหน้า อาจเป็นหน้าว่างที่ตั้งใจเว้น) "
                "และยืนยันลำดับเลขหน้าไม่ได้", self.STAFF_LINES[0], "ตรวจด้วยตา", "UNCERTAIN.REVIEW")
        rep.add("YELLOW", "body/end", "หน้า 198 ถึง หน้า 205 (8 หน้า)",
                "ระบบดึงข้อความจากหน้านี้ไม่ได้ (มีเฉพาะเลขหน้า อาจเป็นหน้าว่างที่ตั้งใจเว้น) "
                "แต่เลขหน้าเรียงต่อเนื่องถูกต้อง", self.STAFF_LINES[1], self.STAFF_LINES[2],
                "PAGE.BLANK")
        summary = checker_module.plain_summary(checker_module.check_result(rep),
                                               failed=["YELLOW:0"])
        self.assertIn("หน้า 140 ถึง หน้า 145", summary)          # ข้อยังอยู่ แค่ไม่มีบรรทัดถึงเจ้าหน้าที่
        self.assertIn("หน้า 198 ถึง หน้า 205", summary)
        for line in summary.splitlines():
            self.assertTrue(self._clean(line), line)

    def test_the_manual_variant_chapter_title_keeps_only_the_correction(self):
        rep = Report()
        rep.add("ORANGE", "body", "บทที่ 2 (หน้า 15)", 'ชื่อบทในเล่มเขียนว่า "ทบทวนวรรณกรรม"',
                'ประกาศใช้ "วรรณกรรมและงานวิจัยที่เกี่ยวข้อง" แต่คู่มือแสดงแบบที่พบ เจ้าหน้าที่ยืนยันได้',
                "", "BODY.OPTION1")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('ต้องแก้เป็น "วรรณกรรมและงานวิจัยที่เกี่ยวข้อง"', summary)
        self.assertNotIn("เจ้าหน้าที่", summary)

    def test_a_quoted_value_in_a_staff_line_is_not_a_correction(self):
        """ค่าในเครื่องหมายคำพูดของบรรทัดที่เขียนถึงเจ้าหน้าที่ อาจเป็นสิ่งที่เล่มพิมพ์ผิด ไม่ใช่ค่าที่ต้องแก้"""
        rep = Report()
        rep.add("ORANGE", "body", "หน้า 10", "พบข้อความที่ต้องตรวจ",
                'เจ้าหน้าที่ยืนยันว่าเล่มพิมพ์ "ABC"', "", "UNCERTAIN.REVIEW")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn("พบข้อความที่ต้องตรวจ", summary)
        self.assertNotIn('ต้องแก้เป็น "ABC"', summary)

    def test_no_rule_in_the_engine_sends_a_staff_line_to_the_student(self):
        """ไล่ rep.add ทุกจุดในเครื่องตรวจ แล้วจำลองบรรทัดที่ข้อความสรุปจะพิมพ์ต่อจากสิ่งที่พบ

        กันกฎใหม่ในอนาคตที่เขียนถึงเจ้าหน้าที่ไว้ในช่อง "ควรเป็น" หรือ "ต้องแก้" แล้วหลุดไปถึงนักศึกษา
        """
        import ast

        def text_of(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            if isinstance(node, ast.JoinedStr):
                return "".join(v.value if isinstance(v, ast.Constant) else "X" for v in node.values)
            return None

        tree = ast.parse(inspect.getsource(checker_module))
        checked = 0
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "add" and len(node.args) >= 5):
                continue
            expected = text_of(node.args[4])
            fix = text_of(node.args[5]) if len(node.args) > 5 else ""
            if expected is None or fix is None:
                continue
            sentence = checker_module._summary_sentence(
                {"location": "", "found": "x", "expected": expected, "fix": fix, "rule_id": ""},
                skip_location=True)
            checked += 1
            for line in sentence.split("\n")[1:]:
                self.assertTrue(self._clean(line), f"บรรทัด {node.lineno}: {line}")
        self.assertGreater(checked, 80)          # ตอนนี้ 88 จุดที่เขียนข้อความตรง ๆ


class TheSignaturePageNumberFollowsTheBookLanguage(unittest.TestCase):
    """บอกเลขหน้าหน้าลงนามตามภาษาของเล่ม (เจ้าหน้าที่สั่ง ก.ย. 2569)

    "บอกเลขหน้าตามภาษาที่เขียนของแต่ละเล่ม" — เดิมบอก 'ต้องเป็นเลขหน้า "ก" (ไทย) หรือ "i"
    (อังกฤษ)' ทั้งที่เล่มที่ 4 (6538041 SHPP/D) เป็นหลักสูตรไทย
    """

    PAGES = ["ปก", "วิทยานิพนธ์ เรื่อง X", "วิทยานิพนธ์ เรื่อง X"]

    def _expected(self, style):
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [1, 2], self.PAGES, lambda i: f"แผ่นที่ {i + 1}", label_style=style)
        return [i["expected"] for i in rep.zones["ORANGE"]], rep

    def test_a_thai_book_is_told_the_thai_letters(self):
        self.assertEqual(self._expected("thai")[0],
                         ['ต้องเป็นเลขหน้า "ก"', 'ต้องเป็นเลขหน้า "ข"'])

    def test_an_english_book_is_told_the_roman_numerals(self):
        self.assertEqual(self._expected("roman")[0],
                         ['ต้องเป็นเลขหน้า "i"', 'ต้องเป็นเลขหน้า "ii"'])

    def test_an_unknown_language_still_gets_both(self):
        """ควบคุมเชิงลบ — ไม่รู้ภาษาเล่มต้องบอกทั้งสองแบบเหมือนเดิม"""
        self.assertEqual(self._expected(None)[0][0], 'ต้องเป็นเลขหน้า "ก" (ไทย) หรือ "i" (อังกฤษ)')

    def test_it_stays_orange(self):
        """ไม่มีเลขหน้า = สีส้มเหมือนพิมพ์เลขผิด (เจ้าหน้าที่ยืนยัน ก.ย. 2569)"""
        _exp, rep = self._expected("thai")
        self.assertEqual(len(rep.zones["ORANGE"]), 2)
        self.assertEqual(rep.zones["RED"], [])

    def test_the_summary_says_page_number(self):
        _exp, rep = self._expected("thai")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('ต้องเป็นเลขหน้า "ก"', summary)
        self.assertNotIn('ต้องแก้เป็น "ก"', summary)
        self.assertNotIn("(อังกฤษ)", summary)

    def test_the_run_passes_the_book_language(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('book_wording_language = (approved or {}).get("program_language", "") '
                      'if same_student else ""', source)
        self.assertIn("front_label_style = _expected_front_label_style(book_wording_language)",
                      source)
        self.assertIn("rep, sig_pages, pages, page_ref, label_style=front_label_style)", source)

    def test_it_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for text in ('ต้องเป็นเลขหน้า "ก"', 'ต้องเป็นเลขหน้า "ii"'):
            en = i18n.tr_en(text, pairs)
            self.assertEqual(i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en)), [], en)


class TheStaffWordingNamesThePagesOfThisBook(unittest.TestCase):
    """ถ้อยคำปุ่มเจ้าหน้าที่บอกเลขหน้าลงนามตามภาษาเล่ม (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ปุ่ม "โครงสร้างหน้าลงนามผิด" พิมพ์ "ในหน้าลงนาม (หน้า i - ii หรือ ก - ข)" ให้ทุกเล่ม
    เจ้าหน้าที่: "เล่มที่เป็นหลักสูตรไทย เล่มอังกฤษ" ให้ขึ้นตามเล่ม — หลักการเดียวกับกฎเลขหน้า
    หน้าลงนาม ชุดปิดท้ายของเล่มที่ผ่าน ("เฉพาะหน้า ก - ข หรือ i - ii") ก็บอกสองแบบเหมือนกัน
    """

    WRONG = "SIGNATURE_LAYOUT_WRONG"
    PASS_NONE = "PASS_FEE_NONE"
    PASS_YES = "PASS_FEE_YES"

    def _report(self, style):
        return checker_module.check_result(Report(), {"front_label_style": style})

    def _line_after_heading(self, style):
        lines = checker_module.plain_summary(self._report(style), staff=[self.WRONG]).split(NEWLINE)
        return lines[lines.index("หน้าลงนาม") + 1]

    def test_a_thai_book_gets_the_thai_letters(self):
        self.assertEqual(self._line_after_heading("thai"), "1. ในหน้าลงนาม (หน้า ก - ข)")

    def test_an_english_book_gets_the_roman_numerals(self):
        self.assertEqual(self._line_after_heading("roman"), "1. ในหน้าลงนาม (หน้า i - ii)")

    def test_an_unknown_language_keeps_both(self):
        """ควบคุมเชิงลบ — ไม่รู้ภาษาเล่ม (ไม่มีข้อมูลอนุมัติ / ไฟล์ eThesis ของคนอื่น) คงถ้อยคำเดิม"""
        self.assertEqual(self._line_after_heading(None), "1. ในหน้าลงนาม (หน้า i - ii หรือ ก - ข)")

    def test_the_closing_wording_of_a_passed_book_follows_too(self):
        for style, want, gone in (("thai", "(เฉพาะหน้า ก - ข)", "i - ii"),
                                  ("roman", "(เฉพาะหน้า i - ii)", "ก - ข")):
            for choice in (self.PASS_NONE, self.PASS_YES):
                text = checker_module.plain_summary(self._report(style), staff=[choice])
                self.assertIn(want, text, (style, choice))
                self.assertNotIn(gone, text, (style, choice))

    def test_only_the_page_range_changes(self):
        """คำอื่นในถ้อยคำเจ้าหน้าที่คงต้นฉบับทุกตัวอักษร"""
        for check in checker_module.STAFF_CHECKS:
            for choice in check["choices"]:
                for style, pages in (("thai", "ก - ข"), ("roman", "i - ii")):
                    got = checker_module.staff_text_for_book(choice["text"], style)
                    both = re.sub(r"i - ii หรือ ก - ข|ก - ข หรือ i - ii", pages, choice["text"])
                    self.assertEqual(got, both, (choice["id"], style))

    def test_the_central_registry_is_not_changed(self):
        import copy
        before = copy.deepcopy(checker_module.STAFF_CHECKS)
        checker_module.staff_checks_for_book("thai")
        checker_module.plain_summary(self._report("thai"), staff=[self.WRONG, self.PASS_NONE])
        self.assertEqual(checker_module.STAFF_CHECKS, before)

    def test_the_page_gets_the_same_wording_as_the_summary(self):
        """หน้ารายงานจับคู่คำแปลด้วยข้อความไทยจากทะเบียนที่ส่งไป ต้องเป็นชุดเดียวกับที่สรุปพิมพ์"""
        report = self._report("thai")
        sent = {choice["id"]: choice for check in report["staff_findings"]
                for choice in check["choices"]}
        self.assertTrue(sent[self.WRONG]["text"].startswith("ในหน้าลงนาม (หน้า ก - ข)"))
        self.assertIn("(เฉพาะหน้า ก - ข)", sent[self.PASS_NONE]["text"])
        # ฝั่งอังกฤษห้ามมีอักษรไทย จึงคงเดิม และจำนวนบรรทัดสองภาษายังเท่ากัน
        english = checker_module.STAFF_CHOICE_BY_ID[self.WRONG][1]["text_en"]
        self.assertEqual(sent[self.WRONG]["text_en"], english)
        for field in ("text", "text_en"):
            self.assertEqual(len([ln for ln in sent[self.WRONG][field].split(NEWLINE) if ln.strip()]), 9)

    def test_the_run_stores_the_book_language(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertEqual(source.count('"front_label_style": front_label_style,'), 2)


class ABiographyHeadedJustPrathawat(unittest.TestCase):
    """หน้าประวัติที่ตั้งหัวข้อว่า "ประวัติ" เฉย ๆ ต้องนับเป็นประวัติผู้วิจัย (ก.ย. 2569)

    เล่มจริง 6538041 SHPP/D หน้าสุดท้ายเป็นประวัติผู้วิจัย หัวข้อเขียนแค่ "ประวัติ" ระบบฟ้องแดงผิดว่า
    "ไม่พบประวัติผู้วิจัย (BIOGRAPHY)" — เจ้าหน้าที่: "ประวัติผู้วิจัย ... ในส่วนท้ายมีนะ"
    ข้อมูลในหน้าเป็นค่าสมมติ ใช้แค่ป้ายช่องตามที่เล่มจริงพิมพ์ (รวม "ประวิติการศึกษา" ที่สะกดผิด)
    """

    BIO_TH = ("206\nประวัติ\nชื่อ – สกุล นายสมมติ ทดสอบ\nวัน เดือน ปีเกิด 1 มกราคม 2530\n"
              "สถานที่เกิด กรุงเทพมหานคร ประเทศไทย\nประวิติการศึกษา มหาวิทยาลัยตัวอย่าง, พ.ศ. 2550")
    BIO_EN = ("97\nBIOGRAPHY\nNAME Somchai Example\nDATE OF BIRTH 1 January 1990\n"
              "PLACE OF BIRTH Bangkok, Thailand\nINSTITUTIONS ATTENDED Example University")
    BODY = ("35\nประวัติ\nพระราชบัญญัติคุ้มครองพยานในคดีอาญา พ.ศ. 2546 เกิดขึ้นจากความจำเป็นที่ต้อง"
            "คุ้มครองพยานซึ่งเป็นกลไกสำคัญของกระบวนการยุติธรรม")

    def test_a_short_heading_with_biography_fields_is_the_biography(self):
        self.assertTrue(checker_module.is_biography_heading("ประวัติ", self.BIO_TH))

    def test_a_short_heading_on_a_body_page_is_not(self):
        """ควบคุมเชิงลบ — "ประวัติ" เป็นหัวข้อในเนื้อหาได้ ต้องมีช่องข้อมูลประวัติในหน้าด้วย"""
        self.assertFalse(checker_module.is_biography_heading("ประวัติ", self.BODY))

    def test_the_full_headings_still_work_without_fields(self):
        for heading in ("BIOGRAPHY", "ประวัติผู้วิจัย", "ประวัติผู้เขียน"):
            self.assertTrue(checker_module.is_biography_heading(heading, ""), heading)

    def test_both_languages_have_recognisable_fields(self):
        self.assertTrue(checker_module.looks_like_biography(self.BIO_TH))
        self.assertTrue(checker_module.looks_like_biography(self.BIO_EN))
        self.assertFalse(checker_module.looks_like_biography(self.BODY))

    def test_the_toc_line_counts_as_the_biography_entry(self):
        self.assertEqual(checker_module._toc_section_kind("ประวัติ 206"), "biography")
        self.assertEqual(checker_module._toc_section_kind("ประวัติผู้วิจัย 206"), "biography")
        self.assertEqual(checker_module._toc_section_kind("2.1 ประวัติ 16"), "")


class TheBiographyHeadingMustBeTheOfficialOne(unittest.TestCase):
    """หัวข้อหน้าประวัติผู้วิจัย: เล่มไทย "ประวัติผู้วิจัย" เล่มอังกฤษ "BIOGRAPHY" (ก.ย. 2569)

    เจ้าหน้าที่: "หน้าประวัติเล่มนี้เขียนหัวข้อแค่ "ประวัติ" ไม่ใช่ "ประวัติผู้วิจัย" หัวข้อ
    ประวัติผู้วิจัยก็ควรต้องถูก" — ประกาศฯ ข้อ 4.1.3.3 / 4.2.3.3 และคู่มือ
    """

    def _page(self, printed, want):
        rep = Report()
        checker_module._report_biography_heading(rep, printed, want, "ประวัติผู้วิจัย (หน้า 206)")
        return rep.zones["RED"]

    def test_the_heading_follows_the_book_language(self):
        want = checker_module.expected_biography_heading
        self.assertEqual(want("thai", "ประวัติ"), "ประวัติผู้วิจัย")
        self.assertEqual(want("thai_english", "ประวัติผู้วิจัย"), "BIOGRAPHY")
        self.assertEqual(want("international", "BIOGRAPHY"), "BIOGRAPHY")
        # ไม่รู้ภาษาเล่ม — ยึดอักษรของหัวข้อที่พิมพ์
        self.assertEqual(want("", "ประวัติ"), "ประวัติผู้วิจัย")
        self.assertEqual(want("", "BIOGRAPHY"), "BIOGRAPHY")

    def test_the_real_book_is_reported(self):
        issues = self._page("ประวัติ", "ประวัติผู้วิจัย")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["found"], 'หัวข้อหน้าประวัติผู้วิจัยเขียนว่า "ประวัติ"')
        self.assertEqual(issues[0]["expected"], 'ต้องแก้เป็น "ประวัติผู้วิจัย"')
        self.assertEqual(issues[0]["rule_id"], "END.STRUCTURE")

    def test_other_wrong_headings_are_reported(self):
        for printed, want in (("ประวัติผู้เขียน", "ประวัติผู้วิจัย"),
                              ("BIOGRAPHY", "ประวัติผู้วิจัย"),
                              ("ประวัติผู้วิจัย", "BIOGRAPHY")):
            self.assertEqual(len(self._page(printed, want)), 1, (printed, want))

    def test_the_official_heading_passes(self):
        """ควบคุมเชิงลบ — หัวข้อถูกต้องต้องไม่ฟ้อง ตัวพิมพ์/ช่องว่างไม่นับ"""
        for printed, want in (("ประวัติผู้วิจัย", "ประวัติผู้วิจัย"), ("BIOGRAPHY", "BIOGRAPHY"),
                              ("Biography", "BIOGRAPHY"), ("ประวัติ ผู้วิจัย", "ประวัติผู้วิจัย"),
                              ("", "ประวัติผู้วิจัย")):
            self.assertEqual(self._page(printed, want), [], (printed, want))

    def test_the_summary_asks_for_the_official_heading(self):
        rep = Report()
        checker_module._report_biography_heading(rep, "ประวัติ", "ประวัติผู้วิจัย",
                                                 "ประวัติผู้วิจัย (หน้า 206)")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn("ส่วนท้ายเล่ม\n", summary)
        self.assertIn('ต้องแก้เป็น "ประวัติผู้วิจัย"', summary)

    def test_the_toc_line_must_use_the_same_heading(self):
        def toc(raw, want):
            rep = Report()
            checker_module._report_toc_biography_heading(rep, raw, want, "สารบัญ (หน้า ฌ)")
            return [i["found"] for i in rep.zones["RED"]]
        self.assertEqual(toc("ประวัติ 206", "ประวัติผู้วิจัย"), ['สารบัญเขียนหัวข้อนี้ว่า "ประวัติ"'])
        self.assertEqual(toc("ประวัติผู้วิจัย ................ 206", "ประวัติผู้วิจัย"), [])
        self.assertEqual(toc("BIOGRAPHY 97", "BIOGRAPHY"), [])

    def test_both_checks_are_wired_into_the_run(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("_report_biography_heading(rep, bio_heading, bio_want,", source)
        self.assertIn('if section_kind == "biography":\n                    _report_toc_biography_heading(',
                      source)

    def test_it_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for text in ('หัวข้อหน้าประวัติผู้วิจัยเขียนว่า "ประวัติ"', 'ต้องแก้เป็น "ประวัติผู้วิจัย"',
                     "ประวัติผู้วิจัย (หน้า 206)", 'สารบัญเขียนหัวข้อนี้ว่า "ประวัติ"',
                     'หัวข้อในสารบัญต้องเป็น "ประวัติผู้วิจัย"',
                     'แก้หัวข้อในสารบัญเป็น "ประวัติผู้วิจัย"'):
            en = i18n.tr_en(text, pairs)
            outside_quotes = i18n.re.sub(r'"[^"]*"', "", en)
            self.assertEqual(i18n.re.findall(r"[ก-๙]+", outside_quotes), [], en)

    def test_the_books_own_heading_stays_as_printed(self):
        """ค่าในเครื่องหมายคำพูดคือสิ่งที่เล่มพิมพ์ — รายงานอังกฤษต้องไม่แปลทับเป็น "Biography"

        เล่มอังกฤษที่ตั้งหัวข้อเป็นไทย ถ้าแปลทับ รายงานจะเขียนว่าเล่มพิมพ์ "Biography" ซึ่งไม่จริง
        """
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for text, kept in (('หัวข้อหน้าประวัติผู้วิจัยเขียนว่า "ประวัติผู้วิจัย"', '"ประวัติผู้วิจัย"'),
                           ('สารบัญเขียนหัวข้อนี้ว่า "ประวัติผู้วิจัย"', '"ประวัติผู้วิจัย"'),
                           ('หัวข้อในสารบัญต้องเป็น "ประวัติผู้วิจัย"', '"ประวัติผู้วิจัย"')):
            self.assertIn(kept, i18n.tr_en(text, pairs), text)


class ASectionMissingFromTheTocIsReportedOnce(unittest.TestCase):
    """ส่วนที่มีในเล่มแต่ไม่อยู่ในสารบัญ: ข้อเดียว ถ้อยคำแบบข้อภาคผนวก (ก.ย. 2569)

    เล่มจริง 6538041 SHPP/D ได้ "เล่มมีภาคผนวก (APPENDIX) แต่ไม่ปรากฏในสารบัญ" (FRONT.TOC) กับ
    "ไม่พบหัวข้อ ภาคผนวก ในสารบัญ" (FRONT.TOC_CONTENT) เรื่องเดียวกันสองข้อ — เจ้าหน้าที่:
    "ข้อ 9 ควรจะแจ้งเหมือนข้อ 5" (ข้อ 5 = ข้อภาคผนวก)
    """

    def test_the_toc_content_rule_uses_the_appendix_wording(self):
        source = inspect.getsource(checker_module)
        self.assertIn("f\"เล่มมี{section_label}{_TOC_SECTION_GLOSS.get(section_kind, '')} \"", source)
        self.assertNotIn('f"ไม่พบหัวข้อ {section_label} ในสารบัญ"', source)

    def test_the_older_appendix_rule_steps_aside_when_the_toc_rule_runs(self):
        source = inspect.getsource(checker_module)
        self.assertIn("if has_appendix_body and not toc_has_appendix and not (approved and toc_pages):",
                      source)

    def test_every_section_name_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for label in ("ภาคผนวก (APPENDIX)", "ประวัติผู้วิจัย (BIOGRAPHY)", "กิตติกรรมประกาศ",
                      "บทคัดย่อภาษาอังกฤษ", "บทคัดย่อภาษาไทย", "สารบัญตาราง",
                      "รายการอ้างอิง/บรรณานุกรม"):
            en = i18n.tr_en(f"เล่มมี{label} แต่ไม่ปรากฏในสารบัญ", pairs)
            self.assertEqual(i18n.re.findall(r"[ก-๙]+", en), [], en)


class ASignaturePageWithoutANumberIsReportedOnce(unittest.TestCase):
    """หน้าลงนามที่ไม่มีเลขหน้า: ข้อหน้าลงนาม 1/2 (สีส้ม) เท่านั้น ไม่ฟ้องซ้ำในข้อส่วนนำ (ก.ย. 2569)

    เล่มจริง 6538041 SHPP/D ได้สามข้อจากความผิดเดียว — เจ้าหน้าที่: "ข้อ 8 กับ 2 ตรวจเหมือนกัน
    เอาตามข้อ 2 ก็พอ"
    """

    TEXTS = ["ปก", "วิทยานิพนธ์ เรื่อง X", "วิทยานิพนธ์ เรื่อง X", "ค\nกิตติกรรมประกาศ", "ง\nบทคัดย่อ"]

    def _front(self, labels, reported=(), texts=None):
        rep = Report()
        page_labels = {i: lab for i, lab in enumerate(labels) if lab}
        _check_front_page_numbers(
            rep, page_labels,
            lambda i: (f"หน้า {page_labels[i]}" if page_labels.get(i)
                       else f"หน้าไม่ระบุเลข (แผ่นที่ {i + 1} ของไฟล์)"),
            1, len(labels), "thai", page_texts=texts or self.TEXTS, reported=reported)
        return [i["found"] for i in rep.zones["RED"]]

    def test_the_signature_rule_says_which_pages_it_reported(self):
        rep = Report()
        flagged = checker_module._report_signature_page_labels(
            rep, [1, 2], self.TEXTS, lambda i: f"แผ่นที่ {i + 1}")
        self.assertEqual(flagged, [1, 2])
        self.assertEqual(checker_module._report_signature_page_labels(
            Report(), [1, 2], ["", "ก\nวิทยานิพนธ์", "ข\nวิทยานิพนธ์"], lambda i: ""), [])

    def test_the_same_pages_are_not_reported_again(self):
        self.assertEqual(self._front(["", "", "", "ค", "ง"], reported=[1, 2]), [])

    def test_without_the_signature_rule_they_are_still_caught(self):
        """ควบคุมเชิงลบ — ถ้ากฎหน้าลงนามไม่ได้ฟ้อง ข้อส่วนนำต้องยังฟ้องเหมือนเดิม"""
        reds = self._front(["", "", "", "ค", "ง"])
        self.assertEqual(len(reds), 1)
        self.assertIn("แผ่นที่ 2–3 ของไฟล์", reds[0])          # แผ่นติดกันเป็นช่วง (6 พ.ย. 2569)

    def test_another_front_page_without_a_number_is_still_reported(self):
        reds = self._front(["", "", "", "", "ง"], reported=[1, 2])
        self.assertEqual(reds, ["1 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 4 ของไฟล์"])

    def test_a_wrong_kind_of_number_on_a_reported_page_is_not_repeated(self):
        self.assertEqual(self._front(["", "1", "2", "ค", "ง"], reported=[1, 2]), [])
        self.assertTrue(any("เลขอารบิก" in r for r in self._front(["", "1", "2", "ค", "ง"])))


class TheAbstractTitleAlignmentFindingIsShort(unittest.TestCase):
    """ข้อชื่อเรื่องไม่ชิดซ้าย บอกแค่ว่าไม่ชิดซ้าย ไม่ยกบรรทัดชื่อเรื่อง (ก.ย. 2569)

    เจ้าหน้าที่: "แจ้งแค่ว่าหัวข้อไม่ได้ชิดซ้ายก็พอ ไม่ต้องเอาชื่อหัวข้อมาใส่"
    """

    def test_the_finding_has_no_title_lines(self):
        source = inspect.getsource(checker_module)
        self.assertIn('"ชื่อเรื่องบนหน้าบทคัดย่อไม่ได้จัดชิดซ้าย",', source)
        self.assertNotIn('f"ชื่อเรื่องบนหน้าบทคัดย่อไม่ได้จัดชิดซ้าย: {shown}"', source)

    def test_it_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        en = i18n.tr_en("ชื่อเรื่องบนหน้าบทคัดย่อไม่ได้จัดชิดซ้าย", pairs)
        self.assertEqual(i18n.re.findall(r"[ก-๙]+", en), [], en)


class AnEmptyNameFieldIsStoppedAtTheForm(unittest.TestCase):
    """การ์ดแดง "ไม่ได้กรอกชื่อ...ของนักศึกษาในฟอร์ม" ไม่มีแล้ว (เจ้าหน้าที่ยืนยัน ก.ย. 2569)

    "ระบบควรไม่ให้ตรวจเพราะยังกรอกข้อมูลยังไม่ครบ อยู่แล้ว" — ช่องชื่อบังคับกรอกทั้งหน้าเว็บ
    และ /check การ์ดนี้จึงขึ้นผ่านหน้าเว็บไม่ได้
    """

    def test_the_card_is_gone(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn('f"ไม่ได้กรอก{nlbl}ของนักศึกษาในฟอร์ม"', source)
        self.assertNotIn('"กรอกฟอร์มให้ครบแล้วตรวจใหม่"', source)

    def test_the_form_still_requires_both_names_for_thai_programmes(self):
        """ควบคุมเชิงลบ — การ์ดหายไปได้เพราะด่านนี้ยังอยู่"""
        from ethesis_rules import FRONT_MATTER_RULES
        for program in ("thai", "thai_english"):
            want = FRONT_MATTER_RULES["required_form_fields"][program]
            self.assertIn("student_name_th", want, program)
            self.assertIn("student_name", want, program)


class TheSummaryGroupsMatchTheHeaderBoxes(unittest.TestCase):
    """ข้อความสรุปสองกลุ่มต้องนับเท่ากับสองกล่องบนหัวรายงานเสมอ (เจ้าหน้าที่สั่ง ก.ย. 2569)

        กล่อง "ต้องแก้"   = "กรุณาแก้ไขทั้งหมด N จุด"  ข้อแดง + ข้อที่กดไม่ผ่าน
        กล่อง "รอยืนยัน"  = "รอยืนยัน M จุด"           ข้อส้มที่ยังไม่ได้กด

    กดสลับไปมาได้ ✗ ย้ายข้อไปกลุ่มแก้ไข ✓ เอาออก กดปุ่มเดิมซ้ำเพื่อยกเลิกแล้วข้อกลับมารอยืนยัน
    """

    def _report(self, red=1, orange=2, yellow=1):
        rep = Report()
        for i in range(red):
            rep.add("RED", "front_matter", f"หน้าปก {i}", f"แดง {i}", f'ต้องเป็น "R{i}"')
        for i in range(orange):
            rep.add("ORANGE", "front_matter", f"หน้าลงนาม {i} (หน้า i)", f"ส้ม {i}",
                    f'ต้องเป็น "O{i}"')
        for i in range(yellow):
            rep.add("YELLOW", "body", f"หน้า {10 + i}", f"เหลือง {i}", f'ต้องเป็น "Y{i}"')
        return checker_module.check_result(rep)

    def _numbers(self, report, failed=(), passed=()):
        import re
        text = checker_module.plain_summary(report, failed, passed)
        fix = re.search(r"กรุณาแก้ไขทั้งหมด (\d+) จุด", text)
        wait = re.search(r"รอยืนยัน (\d+) จุด", text)
        return (int(fix.group(1)) if fix else 0, int(wait.group(1)) if wait else 0), text

    def test_every_toggle_keeps_the_summary_equal_to_the_header(self):
        report = self._report()
        cases = [((), ()), (["ORANGE:0"], ()), ((), ["ORANGE:0"]),
                 (["ORANGE:0", "ORANGE:1"], ()), (["YELLOW:0"], ["ORANGE:1"]),
                 (["ORANGE:1", "YELLOW:0"], ["ORANGE:0"])]
        for failed, passed in cases:
            counts = checker_module.zone_counts(report, failed, passed)
            (fix, wait), _text = self._numbers(report, failed, passed)
            self.assertEqual((fix, wait), (counts["RED"], counts["ORANGE"]), (failed, passed))

    def test_rejecting_moves_the_item_between_groups(self):
        report = self._report(red=0, orange=1, yellow=0)
        (_n, before) = self._numbers(report)
        (_n, after) = self._numbers(report, failed=["ORANGE:0"])
        self.assertIn("รอยืนยัน 1 จุด", before)
        self.assertNotIn("กรุณาแก้ไข", before)
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", after)
        self.assertNotIn("รอยืนยัน 1 จุด", after)

    def test_numbers_run_on_across_the_two_groups(self):
        """นักศึกษาอ้าง "ข้อ 2" ได้โดยไม่ซ้ำกันระหว่างสองกลุ่ม"""
        (_n, text) = self._numbers(self._report(red=1, orange=1, yellow=0))
        self.assertIn("1. ", text.split("รอยืนยัน 1 จุด", 1)[0])
        self.assertIn("2. ", text.split("รอยืนยัน 1 จุด", 1)[1])

    def test_the_pending_heading_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        en = i18n.tr_en("รอยืนยัน 2 จุด ดังต่อไปนี้", pairs)
        self.assertEqual(i18n.re.findall(r"[ก-๙]+", en), [], en)


class AStaffNoteDoesNotReachTheStudent(unittest.TestCase):
    """ข้อสีเหลืองที่กดไม่ผ่าน ต้องไม่พาท่อนที่เขียนถึงเจ้าหน้าที่ไปในข้อความสรุป

    เจ้าหน้าที่แจ้ง (ก.ย. 2569): กดไม่ผ่านข้อเลขหน้าในสารบัญ แล้วนักศึกษาได้บรรทัด
    "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว" ติดไปด้วย — "เฉพาะส่วนสรุป
    ไม่ต้องมีท่อนนี้" การ์ดในรายงานยังต้องมีเหมือนเดิม
    """

    NOTE = "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว"
    FIX = "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้"

    def _report(self):
        rep = Report()
        rep.add("YELLOW", "front_matter", "สารบัญ (หน้า v) กับบทที่ 2 (หน้า 12)",
                "สารบัญระบุหน้า 12 แต่หัวข้อเริ่มจริงหน้า 14", self.NOTE, self.FIX,
                "FRONT.TOC_PAGE_REF")
        return checker_module.check_result(rep)

    def test_the_rejected_note_keeps_what_was_found_but_not_the_staff_line(self):
        summary = checker_module.plain_summary(self._report(), failed=["YELLOW:0"])
        self.assertIn("สารบัญระบุหน้า 12 แต่หัวข้อเริ่มจริงหน้า 14", summary)
        self.assertNotIn("ไม่ได้ตรวจ", summary)
        self.assertNotIn("เป็นข้อสังเกต", summary)
        self.assertNotIn("ไม่ต้องแก้", summary)

    def test_the_report_card_still_says_it(self):
        """ควบคุมเชิงลบ — ตัดเฉพาะในข้อความสรุป ไม่ใช่ลบออกจากข้อ"""
        issue = self._report()["issues_by_zone"]["YELLOW"][0]
        self.assertEqual(issue["expected"], self.NOTE)
        self.assertEqual(issue["fix"], self.FIX)

    def test_an_ordinary_directive_still_reaches_the_summary(self):
        """ควบคุมเชิงลบ — ข้อที่ไม่มีค่าเดี่ยวให้ดึง ยังต้องได้บรรทัด "ต้องเป็น ..." เหมือนเดิม"""
        rep = Report()
        rep.add("RED", "front_matter", "หน้าลงนาม 1 (หน้า i)", "ไม่พบวันที่สอบ",
                "วันที่บนหน้าลงนาม = วันที่มีผลสอบผ่าน", "", "FORM.APPROVED_MATCH")
        summary = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn("วันที่บนหน้าลงนาม = วันที่มีผลสอบผ่าน", summary)

    def test_every_staff_only_line_in_the_engine_is_covered(self):
        """ทุกบรรทัด expected/fix ในเครื่องตรวจที่ขึ้นต้นแบบนี้ ต้องถูกกันไว้"""
        source = inspect.getsource(checker_module)
        for phrase in (self.NOTE, self.FIX):
            self.assertIn(phrase, source)
            self.assertTrue(checker_module.is_staff_only_line(phrase), phrase)


class AStudentIdInThaiNumeralsIsRed(unittest.TestCase):
    """เจ้าหน้าที่ยืนยัน (ก.ย. 2569) ว่ารหัสนักศึกษาต้องเป็นเลขอารบิกเท่านั้น

    ของเดิมรหัสที่พิมพ์เป็นเลขไทยถูกนับเป็น "ฟอนต์ทำเพี้ยน อ่านไม่ออก" แล้วผ่านไปเป็นแค่
    ข้อมูลประกอบ ให้เจ้าหน้าที่ไปเปิดดูเอง
    """

    def test_thai_numerals_give_a_red_finding_with_the_arabic_value(self):
        found, expected, fix = checker_module.thai_numeral_student_id(
            "๖๔๓๗๐๒๘ PHPH/M", "6437028 PHPH/M", "บทคัดย่อไทย")
        self.assertIn("เลขไทย", found)
        self.assertIn('"๖๔๓๗๐๒๘ PHPH/M"', found)
        self.assertIn("เลขอารบิก", expected)
        self.assertTrue(expected.endswith('"6437028 PHPH/M"'), expected)
        self.assertIn("เลขอารบิก", fix)

    def test_arabic_numerals_are_left_to_the_usual_checks(self):
        """ควบคุมเชิงลบ — รหัสเลขอารบิกที่พิมพ์ผิดตัวเลข ยังใช้ข้อความเดิม"""
        self.assertIsNone(checker_module.thai_numeral_student_id(
            "6437029 PHPH/M", "6437028 PHPH/M", "บทคัดย่อไทย"))
        self.assertIsNone(checker_module.thai_numeral_student_id(
            "", "6437028 PHPH/M", "บทคัดย่อไทย"))

    def test_the_abstract_check_uses_it_as_red(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("thai_digits = thai_numeral_student_id(", 1)[1][:500]
        self.assertIn('rep.add("RED"', block)
        self.assertIn("continue", block)

    def test_the_wording_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for label in ("บทคัดย่ออังกฤษ", "บทคัดย่อไทย"):
            for th in checker_module.thai_numeral_student_id(
                    "๖๔๓๗๐๒๘ PHPH/M", "6437028 PHPH/M", label):
                en = i18n.tr_en(th, pairs)
                left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
                self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")


class ADegreeInTheWrongCaseIsRed(unittest.TestCase):
    """/code-review (ก.ย. 2569): ชื่อปริญญาที่ต่างกันแค่ตัวพิมพ์ ถูกลดเป็นเหลืองผ่านได้

    กิ่ง "ต่างเฉพาะวรรคตอน/ช่องว่าง" เทียบด้วย norm() ซึ่งแปลงเป็นตัวใหญ่หมด
    ตัวพิมพ์ผิดจึงตกกิ่งนี้ ได้สีเหลืองพร้อมคำอธิบายที่ผิด แล้วเล่มผ่าน
    """

    def test_a_case_only_difference_is_not_spacing(self):
        for page, want in (("MASTER OF SCIENCE (EPIDEMIOLOGY)",
                            "Master of Science (Epidemiology)"),
                           ("Master of Science (Epidemiology)",
                            "MASTER OF SCIENCE (EPIDEMIOLOGY)"),
                           ("M.SC. (EPIDEMIOLOGY)", "M.Sc. (Epidemiology)")):
            self.assertFalse(
                checker_module.degree_differs_only_in_spacing(want, page), page)

    def test_a_spacing_only_difference_still_is(self):
        """ควบคุมเชิงลบ — ข้อสังเกตสีเหลืองที่เจ้าหน้าที่กำหนดไว้ต้องยังทำงาน"""
        for page, want in (("M.Sc.(Epidemiology)", "M.Sc. (Epidemiology)"),
                           ("Master of Science  (Epidemiology)",
                            "Master of Science (Epidemiology)"),
                           ("วท.ม.(ระบาดวิทยา)", "วท.ม. (ระบาดวิทยา)")):
            self.assertTrue(
                checker_module.degree_differs_only_in_spacing(want, page), page)

    def test_both_degree_checks_use_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertEqual(source.count("degree_differs_only_in_spacing("), 2)
        self.assertNotIn("norm(expected_degree) in norm(spot_text)", source)
        self.assertNotIn("norm(abbr) in norm(abstract_text)", source)


class TheExamDateMustNotMatchALongerDay(unittest.TestCase):
    """/code-review (ก.ย. 2569): วันที่อนุมัติ "7" ผ่านบนหน้าที่พิมพ์ "17" หรือ "27"

    ไฟล์ eThesis เขียนวันที่ 1-9 เป็นเลขหลักเดียวเสมอ วันต้นเดือนจึงโดนทุกเล่ม
    """

    def test_a_longer_day_is_not_a_match(self):
        for want, page in (("7 July 2026", "Date 17 July 2026"),
                           ("7 July 2026", "Date 27 July 2026"),
                           ("1 พฤษภาคม 2569", "วันที่ 11 พฤษภาคม พ.ศ. 2569"),
                           ("1 พฤษภาคม 2569", "วันที่ 21 พฤษภาคม 2569")):
            self.assertFalse(checker_module.exam_date_on_page(want, page), page)

    def test_the_right_day_still_matches(self):
        """ควบคุมเชิงลบ — รูปแบบที่เคยผ่านต้องยังผ่าน"""
        for want, page in (("7 July 2026", "Date 7 July 2026"),
                           ("7 July 2026", "Date 07 July 2026"),
                           ("17 July 2026", "on 17 July 2026."),
                           ("11 พฤษภาคม 2569", "วันที่ 11 พฤษภาคม พ.ศ. 2569"),
                           ("7 July 2026", "Page 2" + chr(10) + "7 July 2026")):
            self.assertTrue(checker_module.exam_date_on_page(want, page), page)

    def test_the_signature_page_check_reports_it(self):
        rep = Report()
        checker_module._check_exam_date(rep, "7 July 2026", [0],
                                        ["Date of examination 17 July 2026"],
                                        lambda i: f"หน้า {i + 1}")
        self.assertEqual(len(rep.zones["RED"]), 1)
        self.assertIn("17 July 2026", rep.zones["RED"][0]["found"])


class AGarbledIdIsNotMistakenForASurname(unittest.TestCase):
    """/code-review (ก.ย. 2569): _THAI_LETTER ประกาศสองที่ ตัวหลังทับตัวแรกเงียบ ๆ

    unreadable_id_digits ตั้งใจใช้ "พยัญชนะไทย" แยกนามสกุลไทยที่ค้างในช่องรหัส แต่ได้
    ตัวที่ครอบสระ วรรณยุกต์ และเลขไทยไปแทน ตัวเลขที่ฟอนต์ทำเพี้ยนเป็นเลขไทยหรือสระ
    จึงถูกตัดสินว่าเป็นนามสกุล แล้วฟ้องแดง "ไม่พบรหัสนักศึกษา"
    """

    def test_thai_marks_in_the_id_slot_are_unreadable_digits(self):
        """ฟอนต์ที่ทำตัวเลขเพี้ยนเป็นสระ/วรรณยุกต์ไทย ต้องไม่ถูกนับเป็นนามสกุล"""
        page = "นางสาวทดสอบ ระบบ ิีึืุูั PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(page, "6437028 PHPH/M"), "ิีึืุูั")

    def test_thai_numerals_are_not_font_damage(self):
        """เลขไทยทั้งช่องอ่านออกชัดเจน แค่ใช้เลขผิดระบบ — ต้องไปทางข้อแดง ไม่ใช่ข้อมูลประกอบ"""
        page = "นางสาวทดสอบ ระบบ ๖๔๓๗๐๒๘ PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(page, "6437028 PHPH/M"), "")

    def test_a_thai_surname_in_the_slot_is_still_rejected(self):
        """ควบคุมเชิงลบ — เล่มที่ลืมพิมพ์รหัสบนหน้าไทยต้องยังฟ้องได้"""
        page = "นางสาวทดสอบ สมบูรณ์ PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(page, "6437028 PHPH/M"), "")

    def test_the_two_regexes_no_longer_share_a_name(self):
        source = inspect.getsource(checker_module)
        self.assertEqual(source.count("_THAI_LETTER = re.compile"), 1)
        self.assertIn("_THAI_CONSONANT.search(slot)",
                      inspect.getsource(checker_module.unreadable_id_digits))


class ADotLeaderGluedToThePageNumber(unittest.TestCase):
    """จุดไข่ปลาที่ลากชนเลขหน้าโดยไม่มีช่องว่างคั่น ("RESULTS.........45")

    เจ้าหน้าที่สั่งแก้ (ก.ย. 2569) เพราะทำให้อ่านชื่อบทพลาด — พอไล่ดูทั้งเส้นทาง
    พบว่าไม่ได้พลาดแค่ชื่อบท ตัวอ่านบรรทัดสารบัญทุกตัวใช้ทางเดียวกันหมด จึงพลาด
    เป็นลูกโซ่ ต้องแก้ที่ต้นทาง (space_dot_leader) ไม่ใช่แก้ทีละที่
    """

    GLUED = ["ACKNOWLEDGEMENTS.........iii",
             "ABSTRACT (ENGLISH).........iv",
             "LIST OF TABLES.........vii",
             "CHAPTER 1 INTRODUCTION.........1",
             "CHAPTER 4 RESULTS.........45",
             "REFERENCES.........130"]

    def test_the_page_is_still_recognised_as_a_table_of_contents(self):
        """อาการหนักสุด — เดิมมองไม่ออกว่าเป็นหน้าสารบัญ แล้วฟ้องว่าไม่พบหน้าสารบัญ"""
        page = "TABLE OF CONTENTS" + chr(10) + chr(10).join(self.GLUED)
        self.assertTrue(checker_module.looks_like_contents_page(page))

    def test_the_heading_no_longer_carries_the_dots_and_the_page_number(self):
        for raw, want in zip(self.GLUED,
                             ["ACKNOWLEDGEMENTS", "ABSTRACT (ENGLISH)",
                              "LIST OF TABLES", "CHAPTER 1 INTRODUCTION",
                              "CHAPTER 4 RESULTS", "REFERENCES"]):
            self.assertEqual(checker_module._strip_toc_page_number(raw), want, raw)

    def test_the_page_number_is_readable_through_the_dots(self):
        """เดิมอ่านไม่เจอ แล้วฟ้องว่ารายการนี้ไม่ระบุเลขหน้า"""
        for raw, want in zip(self.GLUED, ["iii", "iv", "vii", "1", "45", "130"]):
            self.assertEqual(checker_module._toc_page_label(raw), want, raw)

    def test_thai_page_letters_and_ranges_work_too(self):
        for raw, head, label in (
                ("สารบัญตาราง.........ฎ", "สารบัญตาราง", "ฎ"),
                ("LIST OF TABLES.........xi-xii", "LIST OF TABLES", "xi"),
                ("บทที่ 6 สรุปผลการวิจัย…………120", "บทที่ 6 สรุปผลการวิจัย", "120")):
            self.assertEqual(checker_module._strip_toc_page_number(raw), head, raw)
            self.assertEqual(checker_module._toc_page_label(raw), label, raw)

    def test_dots_inside_a_heading_are_left_alone(self):
        """ควบคุมเชิงลบ — ตัดเฉพาะชุดจุดที่ลากไปหาเลขหน้าท้ายบรรทัดเท่านั้น"""
        for raw, want in (("CHAPTER 3 THE U.S. CONTEXT 30", "CHAPTER 3 THE U.S. CONTEXT"),
                          ("CHAPTER 3 THE U.S. CONTEXT.........30",
                           "CHAPTER 3 THE U.S. CONTEXT"),
                          ("ACKNOWLEDGEMENTS iii", "ACKNOWLEDGEMENTS")):
            self.assertEqual(checker_module._strip_toc_page_number(raw), want, raw)

    def test_a_line_with_no_dot_leader_is_untouched(self):
        for raw in ("LIST OF TABLES xi", "บทที่ 2 การทบทวนวรรณกรรม 12",
                    "TABLE OF CONTENTS"):
            self.assertEqual(checker_module.space_dot_leader(raw), raw, raw)

    def test_the_trailing_leader_without_a_page_number_still_goes(self):
        """ของเดิมรองรับอยู่แล้ว ต้องไม่หายไปตอนย้ายมาที่ต้นทาง"""
        self.assertEqual(
            checker_module._strip_toc_page_number("LIST OF TABLES ................"),
            "LIST OF TABLES")


class TheDuplicatedChapterIsNamedInTheBooksOwnLanguage(unittest.TestCase):
    """ข้อสารบัญซ้ำต้องบอกชื่อบทด้วย เล่มไทยได้ชื่อไทย เล่มอังกฤษได้ชื่ออังกฤษ

    เจ้าหน้าที่สั่ง (ก.ย. 2569) — บอกแค่ "บทที่ 2 และ บทที่ 3" ยังต้องเปิดสารบัญ
    ไล่หาเองว่าบรรทัดไหน ชื่อบทอ่านจากบรรทัดในสารบัญของเล่มเอง จึงเป็นภาษาเดียว
    กับเล่มโดยไม่ต้องเดา
    """

    # โครงเดียวกับ toc_ch ใน run_check: (เลขบท, ชื่อ norm, เลขหน้า, บรรทัดดิบ, หน้า, บรรทัดถัดไป)
    EN = [(2, "", 12, "CHAPTER 2 LITERATURE REVIEW 12", 8, ""),
          (2, "", 12, "CHAPTER 2 LITERATURE REVIEW 12", 8, ""),
          (3, "", 30, "CHAPTER 3 RESEARCH METHODOLOGY 30", 8, "")]
    TH = [(2, "", 12, "บทที่ 2 การทบทวนวรรณกรรม 12", 8, ""),
          (2, "", 12, "บทที่ 2 การทบทวนวรรณกรรม 12", 8, "")]

    def test_an_english_book_gets_the_english_title(self):
        self.assertEqual(checker_module._toc_chapter_label(2, self.EN),
                         'บทที่ 2 "LITERATURE REVIEW"')

    def test_a_thai_book_gets_the_thai_title(self):
        self.assertEqual(checker_module._toc_chapter_label(2, self.TH),
                         'บทที่ 2 "การทบทวนวรรณกรรม"')

    def test_the_title_is_quoted_so_the_english_report_keeps_it_verbatim(self):
        """ค่าที่อ่านได้จากเล่มต้องไม่ถูกแปล — เครื่องหมายคำพูดคือสิ่งที่กันไว้"""
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        th = ("สารบัญมี 4 บท เนื้อหามี 3 บท เพราะสารบัญพิมพ์ซ้ำ: "
              + checker_module._toc_chapter_label(2, self.TH))
        en = i18n.tr_en(th, pairs)
        self.assertIn('"การทบทวนวรรณกรรม"', en)
        self.assertIn("Chapter 2", en)

    def test_two_different_titles_under_one_number_are_both_shown(self):
        entries = [(2, "", 12, "CHAPTER 2 LITERATURE REVIEW 12", 8, ""),
                   (2, "", 40, "CHAPTER 2 RESULTS 40", 8, "")]
        self.assertEqual(checker_module._toc_chapter_label(2, entries),
                         'บทที่ 2 "LITERATURE REVIEW" / "RESULTS"')

    def test_a_chapter_line_without_a_title_falls_back_to_the_number(self):
        """ควบคุมเชิงลบ — อ่านชื่อไม่ได้ต้องไม่พังและไม่พิมพ์คำพูดเปล่า"""
        entries = [(2, "", None, "CHAPTER 2", 8, "")]
        self.assertEqual(checker_module._toc_chapter_label(2, entries), "บทที่ 2")

    def test_other_chapters_are_not_pulled_in(self):
        self.assertEqual(checker_module._toc_chapter_label(3, self.EN),
                         'บทที่ 3 "RESEARCH METHODOLOGY"')

    def _one(self, number, *raws):
        return checker_module._toc_chapter_label(
            number, [(number, "", None, r, 9, "") for r in raws])

    def test_every_chapter_number_works_not_just_two_and_three(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าต้องรองรับบทอื่นด้วย

        เล่มที่พบปัญหาบังเอิญซ้ำบทที่ 2 กับ 3 กฎนี้ไม่ได้ผูกกับเลขบทใด
        """
        for number, raw, want in (
                (1, "CHAPTER 1 INTRODUCTION", "INTRODUCTION"),
                (4, "CHAPTER 4 RESULTS 45", "RESULTS"),
                (6, "CHAPTER 6 CONCLUSION AND RECOMMENDATIONS 120",
                 "CONCLUSION AND RECOMMENDATIONS"),
                (10, "CHAPTER 10 APPENDIX OVERVIEW 200", "APPENDIX OVERVIEW")):
            self.assertEqual(self._one(number, raw), f'บทที่ {number} "{want}"', raw)

    def test_a_roman_numeral_entry_reads_the_same(self):
        """เล่มจริงปนเลขโรมันกับอารบิกในสารบัญเดียวกันได้"""
        self.assertEqual(self._one(2, "CHAPTER II LITERATURE REVIEW 12",
                                   "CHAPTER 2 LITERATURE REVIEW 12"),
                         'บทที่ 2 "LITERATURE REVIEW"')

    def test_a_dot_leader_glued_to_the_page_number_is_stripped(self):
        """"RESULTS.........45" ไม่มีช่องว่างคั่น ตัวตัดเลขหน้าจึงตัดไม่ได้เอง"""
        for raw in ("CHAPTER 4 RESULTS.................45",
                    "CHAPTER 4 RESULTS ................. 45",
                    "CHAPTER 4 RESULTS…………45"):
            self.assertEqual(self._one(4, raw), 'บทที่ 4 "RESULTS"', raw)

    def test_a_title_with_abbreviation_dots_survives(self):
        """ควบคุมเชิงลบของตัวตัดจุดไข่ปลา — จุดในตัวย่อต้องไม่ถูกกิน"""
        self.assertEqual(self._one(3, "CHAPTER 3 THE U.S. CONTEXT 30"),
                         'บทที่ 3 "THE U.S. CONTEXT"')

    def test_three_identical_entries_still_show_one_title(self):
        self.assertEqual(self._one(5, "CHAPTER 5 DISCUSSION 90",
                                   "CHAPTER 5 DISCUSSION 90",
                                   "CHAPTER 5 DISCUSSION 90"),
                         'บทที่ 5 "DISCUSSION"')

    def test_the_thai_book_reads_the_same_across_chapters(self):
        self.assertEqual(
            self._one(6, "บทที่ 6 สรุปผลการวิจัยและข้อเสนอแนะ.........120"),
            'บทที่ 6 "สรุปผลการวิจัยและข้อเสนอแนะ"')


class TooManyKeywordsIsOnlyANotice(unittest.TestCase):
    """keyword เกิน 5 คำ = ข้อสังเกตสีเหลือง ผ่านได้ (เจ้าหน้าที่สั่ง ก.ย. 2569)

    เดิมเป็นสีแดง ซึ่งทำให้เล่มที่เกินมาคำเดียวตกทั้งเล่ม
    """

    def test_the_zone_comes_from_the_rule_catalog(self):
        self.assertEqual(RULE_CATALOG["FRONT.KEYWORD_COUNT"]["failure_zone"], "YELLOW")
        self.assertEqual(checker_module.KEYWORD_COUNT_ZONE, "YELLOW")

    def test_the_finding_uses_that_zone(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("if len(kws) > 5:", 1)[1][:400]
        self.assertIn("rep.add(KEYWORD_COUNT_ZONE", block)
        self.assertIn('"FRONT.KEYWORD_COUNT"', block)

    def test_the_other_abstract_rules_stay_red(self):
        """ควบคุมเชิงลบ — แยกรหัสกฎออกมาเพื่อไม่ให้ลากกฎอื่นของบทคัดย่อเป็นเหลืองด้วย"""
        self.assertNotIn("failure_zone", RULE_CATALOG["FRONT.ABSTRACT"])


class TheKeywordListIsCountedAcrossLines(unittest.TestCase):
    """รายการ keyword ที่ยาวเกินบรรทัดเดียว ต้องนับให้ครบ (เจ้าหน้าที่สั่ง ก.ย. 2569)

    เล่มจริงฝั่งอังกฤษมี 6 คำ แต่คำที่ 5-6 ตกไปบรรทัดถัดไป ระบบอ่านแค่บรรทัดแรกจึง
    นับได้ 4 แล้วปล่อยผ่าน ทั้งที่ฝั่งไทยของเล่มเดียวกันโดนฟ้อง 6 คำ

        KEYWORDS: E-cigarette control policy / Electronic cigarettes / Prevalence / Forecasting /
        Markov model / Population Attributable Fraction
        64 pages

    สำรวจเล่มจริง 5 เล่ม (ทั้งไทยและอังกฤษ) รายการ keyword จบด้วยบรรทัด
    "N pages" / "N หน้า" เสมอ จึงใช้บรรทัดนั้นเป็นจุดหยุดได้
    """

    def test_the_page_count_line_is_the_stop_signal(self):
        for line in ("64 pages", "157 pages", "106 หน้า", "79 หน้า"):
            self.assertTrue(checker_module.is_page_count_line(line), line)

    def test_ordinary_keyword_lines_are_not_mistaken_for_it(self):
        """ควบคุมเชิงลบ — ถ้าจับผิด รายการ keyword จะถูกตัดกลางคัน"""
        for line in ("Markov model / Population Attributable Fraction",
                     "ควบคุมบุหรีไฟฟ้า",
                     "Immunomodulation / Lactiplantibacillus plantarum"):
            self.assertFalse(checker_module.is_page_count_line(line), line)

    def test_the_reader_stops_at_the_page_count(self):
        """โครงของตัวนับต้องหยุดที่บรรทัดจำนวนหน้า ไม่ใช่กวาดไปทั้งหน้า"""
        source = inspect.getsource(checker_module.run_check)
        block = source.split("nl.startswith('KEYWORD')", 1)[1][:900]
        self.assertIn("is_page_count_line(more)", block)
        self.assertIn("raws[kw_idx + 1:kw_idx + 4]", block)


class OneMisspelledTocHeadingIsOneFinding(unittest.TestCase):
    """หัวข้อสารบัญที่สะกดผิด ต้องฟ้องข้อเดียว ไม่ใช่สองข้อจากสองกฎ

    เล่มจริง (ก.ย. 2569) เขียน "LIST OF TABLES (If any)" แล้วได้สองการ์ด

        FRONT.TOC          หัวข้อสารบัญในเล่มเขียนว่า "LIST OF TABLES (If any)"
        FRONT.TOC_CONTENT  สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "..." มี "(If any)" เกินมา

    ข้อความสรุปที่ส่งนักศึกษารวมให้อยู่แล้ว แต่หน้ารายงานฝั่งเจ้าหน้าที่ยังเห็นซ้ำ
    เจ้าหน้าที่สั่งให้ยุบเหลือของ FRONT.TOC_CONTENT เพราะบอกได้ว่าเกินคำไหน
    """

    def test_the_generic_rule_waits_for_the_specific_one(self):
        source = inspect.getsource(checker_module.run_check)
        # เก็บไว้ก่อน ไม่ฟ้องทันทีตอนเจอ
        self.assertIn("toc_list_typos.append(", source)
        # กรองด้วยหัวข้อที่กฎเจาะจงฟ้องไปแล้ว
        self.assertIn("if norm(t[1]) not in toc_typos_reported]", source)

    def test_the_generic_rule_is_not_deleted(self):
        """ควบคุมเชิงลบ — ยังต้องฟ้องได้ ถ้ากฎเจาะจงไม่ได้แตะหัวข้อนั้น

        กฎเจาะจงทำงานเฉพาะกับส่วนที่ "มีอยู่จริงในเล่มแต่หายจากสารบัญ" ส่วนหัวข้อ
        LIST OF ... ที่สะกดผิดโดยไม่มีส่วนนั้นในเล่ม ยังต้องพึ่งกฎนี้อยู่
        """
        source = inspect.getsource(checker_module.run_check)
        tail = source.split("for _idx, _visible, _expected, _compared in toc_list_typos:",
                            1)[1][:400]
        self.assertIn('"FRONT.TOC_HEADING_SPELLING"', tail)     # ส้ม ตั้งแต่ 1.21.2 (เดิม FRONT.TOC แดง)
        self.assertIn("แก้การสะกดหัวข้อสารบัญ", tail)


class DecisionsThatDeliberatelyChangeNothing(unittest.TestCase):
    """คำตัดสินของเจ้าหน้าที่ที่ "ให้คงไว้อย่างเดิม" (ก.ย. 2569)

    เขียนเป็นเทสต์ไว้เพราะการคงไว้ก็เป็นคำตัดสิน ไม่ใช่เรื่องที่ยังไม่ได้พิจารณา
    ถ้าไม่ล็อกไว้ คนที่มาอ่านทีหลังจะเห็นว่า "น่าจะปรับได้" แล้วเปลี่ยนโดยไม่รู้
    """

    def test_a_toc_entry_without_a_page_number_stays_yellow_per_chapter(self):
        """เล่มจริงได้ข้อสังเกต 6 ข้อจากรูปแบบสารบัญเดียวกัน เจ้าหน้าที่สั่งว่า
        "ตรวจเหมือนเดิม แต่ฟ้องเหลือง" คือไม่ยุบเป็นข้อเดียว และไม่ยกระดับสี
        """
        self.assertEqual(checker_module.TOC_PAGE_ZONE, "YELLOW")
        self.assertEqual(RULE_CATALOG["FRONT.TOC_PAGE_REF"]["failure_zone"], "YELLOW")
        source = inspect.getsource(checker_module.run_check)
        block = source.split('if not entry["page_label"]:', 1)[1][:320]
        self.assertIn("TOC_PAGE_ZONE", block)

    def test_stray_text_in_the_running_head_stays_orange(self):
        """ชื่อรูปที่วางล้ำเข้าเขตหัวกระดาษ — เจ้าหน้าที่ยืนยันว่าสีส้มถูกแล้ว
        (เล่มจริงหน้า 38 วางชื่อรูปที่ top 48.6 ซึ่งอยู่ในขอบบน 72 pt)
        """
        source = inspect.getsource(checker_module.run_check)
        block = source.split("for part, label, span, front, found, expected, fix in header_spans:", 1)[1]
        block = block.split('"PAGE.HEADER")', 1)[0]
        self.assertIn('rep.add("ORANGE"', block)


class TwoColumnsOnTheSameRowStayOnOneLine(unittest.TestCase):
    """หน้าลงนามเป็นสองคอลัมน์ อักขระที่อยู่แถวเดียวกันต้องอยู่บรรทัดเดียวกัน

    ของเดิมจัดบรรทัดด้วย round(top / 3.0) ซึ่งมีขอบช่องตายตัว เล่มจริง (ก.ย. 2569)
    ชื่อสองคอลัมน์อยู่ที่ top 283.4 กับ 283.9 ห่างกันแค่ 0.5 pt แต่คร่อมขอบช่องพอดี
    จึงถูกแยกเป็นสองบรรทัด แล้วบรรทัดเหนือคำว่า Candidate กลายเป็นชื่อของคอลัมน์ขวา

        First Name Last name,      <- ช่องชื่อนักศึกษา (ยังไม่ได้กรอก)
        Chayanan Sittibusaya,      <- ประธานกรรมการ คอลัมน์ขวา
        Candidate MD.

    ระบบจึงรายงานว่า "ชื่อนักศึกษาในเล่มเขียนว่า Chayanan Sittibusaya"
    ทั้งที่เจ้าหน้าที่เห็นว่าเป็น "First Name Last name"
    """

    @staticmethod
    def _chars(rows):
        out = []
        for top, x0, text in rows:
            out.append({"text": text, "top": top, "x0": x0, "x1": x0 + 6,
                        "size": 16.0, "upright": True})
        return out

    def test_half_a_point_apart_is_the_same_line(self):
        rows = [(283.4, 48.0, "A"), (283.9, 310.8, "B")]
        lines = checker_module._group_into_lines(self._chars(rows))
        self.assertEqual(len(lines), 1)

    def test_a_real_next_line_still_splits(self):
        """ควบคุมเชิงลบ — ระยะบรรทัดจริงของเล่มห่าง 13-18 pt ต้องไม่ถูกยุบรวม"""
        rows = [(283.4, 48.0, "A"), (297.1, 48.0, "B")]
        lines = checker_module._group_into_lines(self._chars(rows))
        self.assertEqual(len(lines), 2)

    def test_a_long_line_does_not_creep_into_the_next_one(self):
        """เทียบระยะกับตัวแรกของบรรทัด ไม่ใช่ตัวก่อนหน้า ไม่งั้นไหลไปทีละ 3 pt เรื่อย ๆ"""
        rows = [(100.0, 10.0, "A"), (102.0, 20.0, "B"), (104.0, 30.0, "C"),
                (106.0, 40.0, "D")]
        lines = checker_module._group_into_lines(self._chars(rows))
        self.assertGreater(len(lines), 1)

    @staticmethod
    def _sized(rows):
        """rows = (top, x0, size, text) — ใช้ทดสอบตัวห้อย/ตัวยกที่ฟอนต์เล็กกว่า"""
        return [{"text": t, "top": top, "x0": x0, "x1": x0 + size * 0.6,
                 "size": size, "upright": True} for top, x0, size, t in rows]

    def test_a_subscript_stays_on_its_line(self):
        """ตัวห้อยของสูตรเคมีต้องอยู่บรรทัดเดียวกับข้อความ ไม่ใช่แยกไปต่อท้ายบรรทัดถัดไป

        เล่มจริง 6237391 EGCH/M (ก.ย. 2569) หน้าลงนามวาง CO2 ไว้แบบนี้
            top=148.8 size=14  "BIOMETHANE ... VIA  METHANATION"   (เว้นช่องไว้ให้ CO2)
            top=153.1 size=9   "CO2"
        ถ้าแยกบรรทัด ระบบจะอ่านได้ "...VIA METHANATION" แล้วตามด้วย "CO2" คนละบรรทัด
        แล้วฟ้องว่าขาด "CO2" และมี "CO2" เกินมาพร้อมกัน ทั้งที่เล่มพิมพ์ถูกต้อง
        """
        rows = [(148.8, 94.0, 14.0, "VIA"), (148.8, 390.0, 14.0, "METHANATION"),
                (153.1, 370.0, 9.0, "CO2")]
        lines = checker_module._group_into_lines(self._sized(rows))
        self.assertEqual(len(lines), 1)
        # เรียงตามพิกัด x ทำให้ CO2 กลับไปอยู่ในช่องว่างที่เว้นไว้ ไม่ใช่ต่อท้าย
        self.assertEqual([c["text"] for c in sorted(lines[0], key=lambda c: c["x0"])],
                         ["VIA", "CO2", "METHANATION"])

    def test_only_a_smaller_font_gets_the_extra_room(self):
        """ควบคุมเชิงลบ — อักขระขนาดเท่าบรรทัดที่ต่ำลง 4.3 pt ยังต้องเป็นคนละบรรทัด

        ถ้าผ่อนให้ทุกขนาด การแยกบรรทัดปกติจะหลวมลงทั้งเล่ม
        """
        rows = [(148.8, 94.0, 14.0, "A"), (153.1, 370.0, 14.0, "B")]
        lines = checker_module._group_into_lines(self._sized(rows))
        self.assertEqual(len(lines), 2)

    def test_a_small_font_on_the_next_line_still_splits(self):
        """ควบคุมเชิงลบ — บรรทัดถัดไปที่ฟอนต์เล็กกว่า (เชิงอรรถ/คำอธิบายใต้ภาพ)
        ห่างตามระยะบรรทัดจริง ต้องไม่ถูกดูดขึ้นไปรวมกับบรรทัดบน
        """
        rows = [(148.8, 94.0, 14.0, "A"), (162.0, 94.0, 9.0, "B")]
        lines = checker_module._group_into_lines(self._sized(rows))
        self.assertEqual(len(lines), 2)

    def test_the_student_slot_is_the_left_column(self):
        page = NEWLINE.join([
            "……………………………………… ………………………………………",
            "First Name Last name, Chayanan Sittibusaya,",
            "Candidate MD.",
        ])
        self.assertEqual(checker_module.signature_printed_name(page),
                         "First Name Last name")


class PagesWhoseFontTurnsDigitsIntoLetters(unittest.TestCase):
    """หน้าที่ฟอนต์ทำให้ตัวเลขกลายเป็นตัวอักษร ต้องไม่ถูกฟ้องว่าเล่มพิมพ์ผิด

    เล่มจริงเล่มหนึ่งฝังฟอนต์ย่อย (subset) ที่ตาราง ToUnicode ผิด เฉพาะหน้าบทคัดย่อไทย
    รหัส "6437028" ถูกดึงออกมาเป็น "JKLMNOP" ส่วนหน้าบทคัดย่ออังกฤษของเล่มเดียวกัน
    อ่านได้ถูกต้อง เล่มไม่ได้ผิด ระบบอ่านไม่ออกเอง เดิมฟ้องแดงสองข้อพร้อมกัน
    (ชื่อสะกดผิด + ไม่พบรหัสนักศึกษา) แล้วสั่งให้แก้ข้อความที่ถูกอยู่แล้ว
    """

    ID = "6437028 PHPH/M"
    NAMES = ("KEERATI YOUPRASIT", "กีรติ อยู่ประสิทธิ์")

    def test_a_readable_page_reports_nothing(self):
        line = "KEERATI YOUPRASIT 6437028 PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(line, self.ID, self.NAMES), "")

    def test_the_misread_digits_are_returned(self):
        line = "กีรติ ยุประสิทธิ JKLMNOP PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(line, self.ID, self.NAMES), "JKLMNOP")

    def test_a_book_that_really_left_the_id_out_is_still_reported(self):
        """เล่มที่ลืมพิมพ์รหัสจริง ๆ ต้องยังโดนฟ้อง ไม่ใช่ถูกกลบด้วยกฎนี้"""
        for line in ("KEERATI YOUPRASIT PHPH/M", "กีรติ อยู่ประสิทธิ์ PHPH/M"):
            self.assertEqual(
                checker_module.unreadable_id_digits(line, self.ID, self.NAMES), "", line)

    def test_a_name_word_in_the_slot_is_not_mistaken_for_broken_digits(self):
        """นามสกุลยาวเท่าจำนวนหลักพอดี ต้องไม่ถูกนับว่าเป็นเลขที่อ่านไม่ออก"""
        line = "SOMCHAI JAIDEEX PHPH/M"
        self.assertEqual(
            checker_module.unreadable_id_digits(line, self.ID,
                                                ("SOMCHAI JAIDEEX",)), "")

    def test_the_length_must_match_the_approved_id(self):
        """ข้อมูลระบบบอกว่ารหัสมีกี่หลัก ใช้เป็นเงื่อนไขได้ ไม่ต้องเดา"""
        self.assertEqual(
            checker_module.unreadable_id_digits("ก ข JKLM PHPH/M", self.ID,
                                                self.NAMES), "")

    def test_a_page_without_the_programme_code_is_left_alone(self):
        self.assertEqual(
            checker_module.unreadable_id_digits("กีรติ ยุประสิทธิ JKLMNOP",
                                                self.ID, self.NAMES), "")

    def test_no_approved_id_means_nothing_to_compare(self):
        self.assertEqual(
            checker_module.unreadable_id_digits("กีรติ JKLMNOP PHPH/M", "",
                                                self.NAMES), "")

    def test_digits_turned_into_punctuation_are_caught_too(self):
        """อีกเล่มหนึ่ง (ก.ย. 2569) ฟอนต์เดียวกันเพี้ยนคนละแบบ

        เลข "6636480" ออกมาเป็น ",,-,./0" คือกลายเป็นเครื่องหมายวรรคตอน และรหัส
        หลักสูตรถูกแทรกช่องว่างเป็น "PHIE / M" จนแตกเป็นสามคำ ของเดิมจับได้เฉพาะ
        ตัวอักษรอังกฤษล้วนกับรหัสหลักสูตรคำเดียว เล่มนี้จึงโดนฟ้องแดงว่าไม่พบรหัส
        ทั้งที่พิมพ์อยู่ครบ
        """
        line = "อรณิชา หนูนาค ,,-,./0 PHIE / M"
        self.assertEqual(
            checker_module.unreadable_id_digits(
                line, "6636480 PHIE/M", ("ONNICHA NOONAK", "อรณิชา หนูนาค")),
            ",,-,./0")

    def test_a_thai_surname_in_the_slot_is_not_mistaken_for_broken_digits(self):
        """ควบคุมเชิงลบ — เล่มไทยที่ลืมพิมพ์รหัสจะเหลือนามสกุลไทยอยู่ตรงนั้น

        ยาวเท่าจำนวนหลักพอดีได้ จึงต้องกันด้วย "ห้ามมีอักษรไทย" ไม่ใช่ความยาวอย่างเดียว
        """
        self.assertEqual(
            checker_module.unreadable_id_digits(
                "อรณิชา หนูนาคสกุล PHIE / M", "6636480 PHIE/M",
                ("ONNICHA NOONAK",)), "")

    def _id_block(self):
        source = inspect.getsource(checker_module.run_check)
        start = source.index("for _aidx, _misread in sorted(unreadable_digit_pages.items()):")
        return source[start:start + 1600]

    def test_the_page_is_an_orange_card(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ถ้ามันเพี้ยนแบบนี้ งั้นควรใส่สีส้ม"

        ประวัติ: เคยเป็นการ์ดส้ม แล้วถูกย้ายไปเป็นข้อมูลประกอบตามกติกา "ฟอนต์เพี้ยนปล่อยผ่าน"
        ซึ่งไม่มีปุ่ม เจ้าหน้าที่ที่เปิดหน้าจริงแล้วเจอว่ารหัสพิมพ์ผิดจึงส่งเข้าข้อความสรุปไม่ได้
        และตารางผลเทียบขึ้นสีส้มโดยไม่มีการ์ดคู่กัน
        """
        block = self._id_block()
        self.assertIn("rep.add(FONT_UNREADABLE_ZONE", block)
        self.assertIn('"FORM.FONT_UNREADABLE"', block)
        self.assertNotIn("rep.add_info", block)
        self.assertEqual(checker_module.FONT_UNREADABLE_ZONE, "ORANGE")
        self.assertEqual(RULE_CATALOG["FORM.FONT_UNREADABLE"]["failure_zone"], "ORANGE")

    def test_staff_are_told_to_open_the_page_themselves(self):
        """คำสั่งให้เปิดหน้าจริงดูต้องอยู่บนการ์ด ไม่งั้นอ่านแล้วไม่รู้ว่าต้องทำอะไรต่อ"""
        self.assertIn("เปิดหน้านี้ดูรหัสนักศึกษาด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน", self._id_block())

    def test_the_name_on_that_page_is_still_compared(self):
        """ของเดิมข้ามทั้งหน้า ทั้งที่ชื่อบนหน้านั้นอ่านได้ปกติ

        เล่มจริงเทียบชื่อไทยบนหน้าเดียวกันได้ 1.00 เต็ม (วรรณยุกต์ที่หายไปถูก norm
        ตัดทิ้งอยู่แล้ว) การข้ามทั้งหน้าจึงทิ้งผลที่ใช้ได้ไปเปล่า ๆ
        """
        source = inspect.getsource(checker_module.run_check)
        self.assertIn(
            "if aidx in unreadable_digit_pages and compared['status'] != 'exact':",
            source)

    def test_a_mismatched_name_on_that_page_is_orange_not_red(self):
        """ชื่อที่เทียบไม่ตรงบนหน้าที่ฟอนต์เสีย แยกไม่ออกว่าเล่มพิมพ์ผิดหรือระบบอ่านมาไม่ครบ

        เดิมข้ามเงียบ ๆ ไม่มีการ์ด — เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้ฟอนต์เพี้ยนเป็นสีส้ม
        และกฎทั้งหน้าต้องไปทางเดียวกัน จึงเป็นการ์ดส้มให้ดูหน้าจริง ไม่ใช่ฟ้องแดง
        """
        source = inspect.getsource(checker_module.run_check)
        block = source.split(
            "if aidx in unreadable_digit_pages and compared['status'] != 'exact':",
            1)[1].split("continue", 1)[0]
        self.assertIn('"pending", "ระบบอ่านข้อความบนหน้านี้ไม่ครบ"', block)
        self.assertIn("rep.add(FONT_UNREADABLE_ZONE", block)
        self.assertNotIn('rep.add("RED"', block)

    def test_the_wording_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th in ("ระบบอ่านรหัสนักศึกษาบนหน้านี้ไม่ออก เพราะฟอนต์ในไฟล์ทำให้ตัวเลข"
                   "ถูกดึงออกมาเป็น \"JKLMNOP\"",
                   'รหัสนักศึกษาต้องเป็น "6437028 PHPH/M"',
                   "เปิดหน้านี้ดูรหัสนักศึกษาด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน",
                   'ชื่อภาษาไทยที่ระบบอ่านได้คือ "กีรติ ยูประสทธ" ซึ่งอาจเพี้ยนเพราะฟอนต์ในไฟล์',
                   'ชื่อภาษาไทยต้องเป็น "กีรติ ยู้ประสิทธิ์"',
                   "เปิดหน้านี้ดูชื่อด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน",
                   "ระบบอ่านตัวเลขบนหน้านี้ไม่ออก",
                   "ระบบอ่านข้อความบนหน้านี้ไม่ครบ"):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")


class ContentsPagesAndTheirContinuationAreOneHeading(unittest.TestCase):
    """สารบัญ กับ สารบัญ (ต่อ) คือหัวข้อเดียวกัน (เจ้าหน้าที่สั่ง ก.ย. 2569)

    หน้าต่อของสารบัญหน้าสุดท้ายมักเหลือแค่ 1-2 รายการ คือภาคผนวกกับประวัติผู้วิจัย
    ซึ่งไม่ถึงเกณฑ์ "3 บรรทัดที่ลงท้ายด้วยเลขหน้า" ที่ใช้หาหน้าต่อ แล้วถูกตัดทิ้งทั้งหน้า
    ระบบจึงฟ้องผิดว่า "ไม่พบหัวข้อ ประวัติผู้วิจัย ในสารบัญ" ทั้งที่พิมพ์ไว้ครบ

    วัดกับเล่มจริง: ย้ายท้ายสารบัญ 2 บรรทัดไปหน้าถัดไปแล้วใส่หัวข้อ
    "TABLE OF CONTENTS (Cont.)" ระบบฟ้องผิด 1 ข้อ หลังแก้ไม่ฟ้องแล้ว
    """

    HEADS = ("สารบัญ", "สารบัญ (ต่อ)", "TABLE OF CONTENTS",
             "TABLE OF CONTENTS (Cont.)", "TABLE OF CONTENTS (CONT)",
             "TABLE OF CONTENTS (cont.)", "TABLE OF CONTENTS (Continued)")

    def test_every_spelling_counts_as_the_contents_heading(self):
        for head in self.HEADS:
            self.assertTrue(checker_module.is_toc_heading(head), head)

    def test_the_page_is_classified_as_contents(self):
        for head in self.HEADS:
            page = NEWLINE.join(["viii", head, "APPENDIX D 95", "BIOGRAPHY 97"])
            self.assertEqual(checker_module.front_section_kind(page)[0], "toc", head)

    def test_a_short_continuation_page_is_still_part_of_the_contents(self):
        """เกณฑ์จำนวนบรรทัดต้องไม่ตัดหน้าที่พิมพ์ "(ต่อ)" ไว้ชัด ๆ ทิ้ง"""
        pages = [
            NEWLINE.join(["vi", "TABLE OF CONTENTS", "ACKNOWLEDGEMENTS iii",
                          "ABSTRACT iv", "CHAPTER 1 INTRODUCTION 1", "REFERENCES 52"]),
            NEWLINE.join(["vii", "TABLE OF CONTENTS (Cont.)", "BIOGRAPHY 97"]),
        ]
        self.assertEqual(checker_module._toc_continuation_pages(pages, 0, len(pages)),
                         [0, 1])

    def test_the_continuation_heading_is_what_keeps_it(self):
        """ควบคุมเชิงลบ: ไม่มีหัวข้อ (ต่อ) หน้าที่มีรายการเดียวจะถูกตัดทิ้งตามเกณฑ์เดิม"""
        pages = [
            NEWLINE.join(["vi", "TABLE OF CONTENTS", "ACKNOWLEDGEMENTS iii",
                          "ABSTRACT iv", "CHAPTER 1 INTRODUCTION 1", "REFERENCES 52"]),
            NEWLINE.join(["vii", "BIOGRAPHY 97"]),
        ]
        self.assertEqual(checker_module._toc_continuation_pages(pages, 0, len(pages)), [0])

    def test_other_words_in_brackets_are_not_a_continuation(self):
        """ต้องแคบ ห้ามเหมาว่าวงเล็บอะไรก็ได้คือหน้าต่อ"""
        for head in ("TABLE OF CONTENTS (Chapter 3)", "LIST OF TABLES",
                     "LIST OF TABLES (Cont.)"):
            self.assertFalse(checker_module.is_toc_heading(head), head)

    def test_the_wrong_wording_is_reported_once_not_once_per_page(self):
        """เล่มที่เขียน CONTENTS ทั้งสองหน้า ต้องได้ข้อฟ้องถ้อยคำข้อเดียว"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("not toc_pages[:-1]", source)

    def test_stripping_the_marker_leaves_the_plain_heading(self):
        self.assertEqual(checker_module.without_continuation("TABLE OF CONTENTS (Cont.) vii"),
                         "TABLE OF CONTENTS")
        self.assertEqual(checker_module.without_continuation("สารบัญ (ต่อ)"), "สารบัญ")
        self.assertEqual(checker_module.without_continuation("APPENDIX A (Data)"),
                         "APPENDIX A (Data)")


class AppendixSingularAndPluralAreOneHeading(unittest.TestCase):
    """APPENDIX กับ APPENDICES คือหัวข้อเดียวกัน (เจ้าหน้าที่ยืนยัน ก.ย. 2569)

    ระบบรู้จักทั้งสองแบบอยู่แล้ว เทสต์ชุดนี้ล็อกไว้ไม่ให้หลุดตอนแก้กฎอื่น เพราะถ้าหลุด
    เล่มที่เขียน APPENDICES จะถูกฟ้องว่า "ไม่พบหัวข้อ ภาคผนวก ในสารบัญ" ทั้งที่มีอยู่
    """

    def test_both_spellings_are_the_appendix_entry_in_the_contents(self):
        for line in ("APPENDIX", "APPENDICES", "APPENDIX 130", "APPENDICES 130",
                     "APPENDIX A SUPPLEMENTARY 60", "ภาคผนวก", "ภาคผนวก ก 90"):
            self.assertEqual(checker_module._toc_section_kind(line), "appendix", line)

    def test_both_spellings_are_known_appendix_words(self):
        for word in ("APPENDIX", "APPENDICES"):
            self.assertTrue(any(checker_module.norm(word).startswith(term)
                                for term in N_APPENDIX), word)

    def test_the_contents_and_the_page_may_use_different_spellings(self):
        """สารบัญเขียน APPENDICES แต่หน้าจริงเขียน APPENDIX ต้องยังจับคู่กันได้"""
        self.assertEqual(checker_module._toc_section_kind("APPENDICES 130"),
                         checker_module._toc_section_kind("APPENDIX 130"))


class StaffChecksThatAddTheirOwnWordingToTheSummary(unittest.TestCase):
    """สิ่งที่ระบบตัดสินเองไม่ได้ เจ้าหน้าที่กดปุ่มแล้วถ้อยคำเข้าข้อความสรุปทันที

    เจ้าหน้าที่สั่ง (ก.ย. 2569) สามหัวข้อ
      โครงสร้างหน้าลงนาม — ระบบอ่านกรอบตาราง ลำดับการวางชื่อ ฟอนต์ และช่องที่ต้อง
        ถมขาว จาก PDF ไม่ได้ ต้องใช้สายตาคน
      เล่มไม่ผ่าน: มีค่าปรับไหม — ถ้อยคำ "แก้แล้วส่งกลับเข้าระบบ"
      เล่มผ่าน: ผ่านแบบมีค่าปรับหรือไม่ — ถ้อยคำ "เสร็จสิ้นแล้ว" กับขั้นตอนถัดไป

    สองหัวข้อหลังถามเรื่องเดียวกัน (ค่าปรับ) แต่ถ้อยคำขัดกันเอง จึงผูกกับผลตรวจคนละค่า
    ทุกหัวข้อมีถ้อยคำที่ส่งให้นักศึกษาเป็นชุดเดียวกันทุกเล่ม เจ้าหน้าที่จึงพิมพ์ย่อหน้าเดิม
    ซ้ำเองทุกครั้ง ถ้อยคำทั้งไทยและอังกฤษเจ้าหน้าที่เขียนมาเอง ระบบห้ามเรียบเรียงใหม่
    """

    WRONG = "SIGNATURE_LAYOUT_WRONG"
    FEE_NONE = "LATE_FEE_NONE"
    FEE_YES = "LATE_FEE_YES"
    PASS_NONE = "PASS_FEE_NONE"
    PASS_YES = "PASS_FEE_YES"

    def _clean_report(self):
        """เล่มที่ระบบไม่พบจุดผิดเลย — กรณีที่ปุ่มพวกนี้สำคัญที่สุด"""
        return {"verdict": "ผ่าน",
                "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}

    def _signature_report(self):
        rep = Report()
        rep.add("RED", "front_matter", "หน้าลงนาม 1 (หน้า ค)",
                "เลขหน้าของหน้านี้ไม่ถูกต้อง", 'ต้องเป็นเลขหน้า "ก"', "",
                "PAGE.SIGNATURE_LABEL")
        return {"verdict": "ไม่ผ่าน", "issues_by_zone": rep.zones}

    def _wording(self, choice_id):
        return checker_module.STAFF_CHOICE_BY_ID[choice_id][1]["text"]

    def test_the_registry_holds_both_topics(self):
        self.assertEqual([c["id"] for c in checker_module.STAFF_CHECKS],
                         ["SIGNATURE_NAMES", "SIGNATURE_LAYOUT", "LATE_FEE", "PASS_FEE"])
        for choice_id in (self.WRONG, self.FEE_NONE, self.FEE_YES,
                          self.PASS_NONE, self.PASS_YES):
            self.assertIn(choice_id, checker_module.STAFF_CHOICE_BY_ID)
        # หัวข้อค่าปรับสองอันผูกกับผลตรวจคนละค่า จะได้ไม่ออกมาพร้อมกัน
        scopes = {c["id"]: c.get("applies_to") for c in checker_module.STAFF_CHECKS}
        self.assertEqual(scopes["LATE_FEE"], "not_pass")
        self.assertEqual(scopes["PASS_FEE"], "pass")
        self.assertIsNone(scopes["SIGNATURE_LAYOUT"])

    def test_nothing_is_added_until_staff_presses(self):
        text = checker_module.plain_summary(self._clean_report())
        self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text)
        self.assertNotIn("ปรับโครงสร้างหน้าลงนาม", text)
        self.assertNotIn("ค่าปรับ", text)

    def test_pressing_correct_adds_nothing(self):
        """ปุ่ม "ถูกต้อง" มีไว้บันทึกว่าตรวจแล้ว ไม่ใช่เพื่อเพิ่มถ้อยคำ"""
        text = checker_module.plain_summary(self._clean_report(),
                                            staff=["SIGNATURE_LAYOUT_OK"])
        self.assertNotIn("ปรับโครงสร้างหน้าลงนาม", text)
        self.assertNotIn("ค่าปรับ", text)

    def test_the_wording_reaches_the_summary_word_for_word(self):
        """ถ้อยคำของเจ้าหน้าที่ต้องไปถึงนักศึกษาครบทุกคำ ไม่ถูกย่อหรือเรียบเรียงใหม่

        เล่มที่ยังไม่ผ่านใช้ถ้อยคำชุด "แก้แล้วส่งกลับ" จึงต้องตรวจกับเล่มที่มีจุดผิด
        ชุด "ผ่าน" มีเทสต์ของตัวเองข้างล่าง
        """
        for choice_id in (self.WRONG, self.FEE_NONE, self.FEE_YES):
            text = checker_module.plain_summary(self._signature_report(),
                                                staff=[choice_id])
            for line in self._wording(choice_id).split(NEWLINE):
                if line.strip():
                    self.assertIn(line.strip(), text, choice_id)

    def test_the_pass_wording_reaches_the_summary_word_for_word(self):
        """ถ้อยคำชุด "ผ่าน" ก็ต้องไปถึงนักศึกษาครบทุกคำเช่นกัน"""
        for choice_id in (self.PASS_NONE, self.PASS_YES):
            text = checker_module.plain_summary(self._clean_report(),
                                                staff=[choice_id])
            wording = checker_module.STAFF_CHOICE_BY_ID[choice_id][1]["text"]
            for line in wording.split(NEWLINE):
                if line.strip():
                    self.assertIn(line.strip(), text, choice_id)

    def test_the_signature_wording_lands_in_the_signature_group(self):
        text = checker_module.plain_summary(self._clean_report(), staff=[self.WRONG])
        lines = text.split(NEWLINE)
        self.assertIn("หน้าลงนาม", lines)
        head = lines.index("หน้าลงนาม")
        self.assertTrue(lines[head + 1].startswith("1. ในหน้าลงนาม"), lines[head + 1])

    def test_the_signature_wording_is_counted_as_a_point_to_fix(self):
        report = self._signature_report()
        self.assertIn("ทั้งหมด 1 จุด", checker_module.plain_summary(report))
        self.assertIn("ทั้งหมด 2 จุด",
                      checker_module.plain_summary(report, staff=[self.WRONG]))

    def test_the_fee_wording_is_not_counted_as_a_point_to_fix(self):
        """ข้อความปิดท้ายไม่ใช่จุดที่นักศึกษาต้องแก้ นับรวมเมื่อไหร่ตัวเลขจะผิดทันที"""
        report = self._signature_report()
        text = checker_module.plain_summary(report, staff=[self.FEE_YES])
        self.assertIn("ทั้งหมด 1 จุด", text)
        self.assertIn("นักศึกษามีค่าปรับในการส่งเล่มล่าช้า", text)

    def test_the_fee_wording_comes_last(self):
        report = self._signature_report()
        text = checker_module.plain_summary(report,
                                            staff=[self.WRONG, self.FEE_NONE])
        self.assertLess(text.index("ปรับโครงสร้างหน้าลงนาม"),
                        text.index("นักศึกษาไม่มีค่าปรับ"))
        self.assertTrue(text.rstrip().endswith("supawit.mar@mahidol.ac.th"),
                        text[-80:])

    def test_the_fee_wording_follows_a_clean_book_too(self):
        """เล่มที่ผ่านสะอาดก็ต้องได้ข้อความปิดท้าย ไม่ใช่หายไปเพราะไม่มีจุดผิด

        แต่เป็นชุด "เสร็จสิ้นแล้ว" ไม่ใช่ชุด "แก้แล้วส่งกลับ" (ก.ย. 2569)
        """
        text = checker_module.plain_summary(self._clean_report(),
                                            staff=[self.PASS_NONE])
        self.assertIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", text)
        self.assertTrue(text.startswith("ผลการตรวจ: ผ่าน"), text[:40])

    def test_a_finished_book_is_not_also_told_there_is_nothing_to_fix(self):
        """"ผ่าน" + "ไม่พบจุดที่ต้องแก้ไข" อ่านรวมกันว่าจบแล้ว ไม่ต้องทำอะไรต่อ

        เจ้าหน้าที่รายงาน (ก.ย. 2569) ว่านักศึกษาหยุดอ่านตรงนั้นจริง แล้วพลาดกำหนดส่ง
        หน้าลงนามภายใน 30 วันที่อยู่ข้างล่าง ถ้อยคำชุด "ผ่าน" บอกอยู่แล้วว่าเสร็จสิ้น
        และยังมีขั้นตอนต่อ จึงไม่ต้องมีบรรทัดนั้นซ้ำ
        """
        for choice_id in (self.PASS_NONE, self.PASS_YES):
            text = checker_module.plain_summary(self._clean_report(),
                                                staff=[choice_id])
            self.assertNotIn("ไม่พบจุดที่ต้องแก้ไข", text, choice_id)
            self.assertIn("แต่ยังมีขั้นตอนที่ต้องดำเนินการต่อ กรุณาอ่านรายละเอียดด้านล่าง",
                          text, choice_id)
            # บรรทัดผลตรวจต้องตามด้วยถ้อยคำชุดผ่านทันที
            said = [ln for ln in text.split(NEWLINE) if ln.strip()]
            self.assertEqual(said[0], "ผลการตรวจ: ผ่าน")
            self.assertTrue(said[1].startswith("การส่ง E-thesis"), said[1])

    def test_a_passing_book_says_only_that_until_staff_answers(self):
        """เล่มที่ผ่านแต่ยังไม่กด ต้องได้แค่สองบรรทัด (เจ้าหน้าที่กำหนด ก.ย. 2569)

        ขั้นตอนถัดไปทั้งชุดผูกกับการกดปุ่ม เพราะระบบไม่รู้ว่ามีค่าปรับหรือไม่ และถ้อยคำ
        สองชุดต่างกันตั้งแต่ย่อหน้าแรก
        """
        text = checker_module.plain_summary(self._clean_report())
        self.assertEqual(text, "ผลการตรวจ: ผ่าน\n\nไม่พบจุดที่ต้องแก้ไข")

    def test_the_two_fee_topics_never_fire_on_the_same_verdict(self):
        """หน้าเว็บส่ง id มาพร้อมกันได้ (หน้าเก่าค้าง/กดตอนผลตรวจยังเป็นอีกอย่าง)

        ถ้าไม่กันตามผลตรวจ นักศึกษาจะได้ทั้ง "แก้แล้วส่งกลับเข้าระบบ" และ
        "เสร็จสิ้นแล้ว ส่งหน้าลงนามต่อ" ในข้อความเดียวกัน
        """
        both = [self.FEE_NONE, self.PASS_NONE]
        passed = checker_module.plain_summary(self._clean_report(), staff=both)
        self.assertIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", passed)
        self.assertNotIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", passed)
        failed = checker_module.plain_summary(self._signature_report(), staff=both)
        self.assertIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", failed)
        self.assertNotIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", failed)

    def test_only_closing_topics_may_be_scoped_to_a_verdict(self):
        """ผูก applies_to กับหัวข้อ placement=section ไม่ได้ และต้องกันไว้ไม่ให้ใครลอง

        จุดที่ต้องแก้ (section) ถูกนับก่อนจึงจะรู้ผลตรวจ — issues_to_fix() เรียก
        staff_choices() โดยยังไม่มี verdict เพราะ verdict คำนวณจากผลของ issues_to_fix()
        เอง ถ้ามีใครใส่ applies_to ให้หัวข้อ section มันจะถูกมองข้ามเงียบ ๆ แล้วถ้อยคำ
        จะออกทุกผลตรวจทั้งที่ตั้งใจให้ออกเฉพาะบางอัน
        """
        for check in checker_module.STAFF_CHECKS:
            if check["placement"] == "section":
                self.assertIsNone(check.get("applies_to"), check["id"])

    def test_the_verdict_helper_agrees_with_the_summary_it_prints(self):
        """หน้ารายงานใช้ค่าจาก summary_verdict() เลือกหัวข้อที่จะโชว์ ส่วนนักศึกษาอ่าน
        บรรทัดแรกของข้อความสรุป ทั้งสองค่าคำนวณคนละรอบ ถ้าเพี้ยนจากกันเมื่อไหร่
        เจ้าหน้าที่จะเห็นหัวข้อที่กดแล้วไม่มีผล
        """
        cases = [
            (self._clean_report(), [], None),
            (self._clean_report(), [self.PASS_NONE], None),
            # เล่มที่ระบบว่าผ่าน แต่เจ้าหน้าที่กดเพิ่มจุด ผลตรวจต้องกลายเป็นไม่ผ่าน
            (self._clean_report(), [self.WRONG], None),
            (self._signature_report(), [self.FEE_YES], None),
            ({"verdict": "รอยืนยัน",
              "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}, [], None),
        ]
        for report, staff, _ in cases:
            text = checker_module.plain_summary(report, staff=staff)
            verdict = checker_module.summary_verdict(report, staff=staff)
            self.assertEqual(verdict_the_page_reads(text), verdict,
                             (report.get("verdict"), staff))

    def test_no_english_wording_leaks_thai_letters(self):
        """คำแปลอังกฤษต้องไม่มีอักษรไทยหลงเหลือ

        หน้ารายงานแทนถ้อยคำไทยด้วยคู่แปลทั้งก้อน ไม่มีอะไรมาตรวจซ้ำทีหลัง ถ้ามีใคร
        วางภาษาไทยลงใน text_en นักศึกษาที่อ่านฉบับอังกฤษจะเห็นไทยปนโดยไม่มีใครรู้
        (เคยหลุดมาแล้วตอนเขียน "(pages ก - ข or i - ii only)")
        """
        thai = re.compile(r"[฀-๿]")
        for check in checker_module.STAFF_CHECKS:
            for key in ("item_en", "why_en"):
                self.assertFalse(thai.search(check[key]), (check["id"], key))
            for choice in check["choices"]:
                for key in ("label_en", "text_en"):
                    found = thai.search(choice[key])
                    self.assertFalse(found, (choice["id"], key,
                                             found.group(0) if found else ""))

    def test_no_two_choices_share_the_same_thai_wording(self):
        """หน้ารายงานจับคู่แปลด้วยตัวข้อความไทยเอง ไม่ได้ใช้ id

        ถ้าสองตัวเลือกมีถ้อยคำไทยเหมือนกันแต่คำแปลคนละอัน อันหนึ่งจะถูกแปลผิดเงียบ ๆ
        """
        seen = {}
        for check in checker_module.STAFF_CHECKS:
            for choice in check["choices"]:
                if not choice["text"]:
                    continue
                key = choice["text"].strip()
                self.assertNotIn(key, seen, (choice["id"], seen.get(key)))
                seen[key] = choice["id"]

    def test_the_pass_topic_is_ignored_when_the_book_did_not_pass(self):
        """รวมถึง "รอยืนยัน" ซึ่งยังไม่จบกระบวนการ"""
        for verdict in ("ไม่ผ่าน", "รอยืนยัน"):
            report = {"verdict": verdict,
                      "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}
            text = checker_module.plain_summary(report, staff=[self.PASS_NONE])
            self.assertNotIn(checker_module.SURVEY_URL, text, verdict)
            self.assertIn("ไม่พบจุดที่ต้องแก้ไข", text, verdict)

    def test_a_book_that_did_not_pass_gets_no_closing_without_a_staff_answer(self):
        """ควบคุมเชิงลบ — ค่าตั้งต้นนี้ใช้กับเล่มที่ผ่านเท่านั้น

        เล่มที่ยังไม่ผ่านต้องได้ถ้อยคำ "แก้แล้วส่งกลับ" ซึ่งขึ้นต้นด้วยเรื่องค่าปรับ
        จึงยังต้องรอเจ้าหน้าที่กดเหมือนเดิม
        """
        for report in (self._signature_report(),
                       {"verdict": "รอยืนยัน",
                        "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}):
            text = checker_module.plain_summary(report)
            self.assertNotIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", text)
            self.assertNotIn(checker_module.SURVEY_URL, text)

    def test_a_passing_book_is_never_told_to_resubmit(self):
        """ควบคุมเชิงลบของกฎข้างบน — เคยส่ง "กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง" ไปหาคนที่
        ไม่มีจุดต้องแก้สักจุด เพราะถ้อยคำปิดท้ายมีชุดเดียวไม่ว่าผลตรวจจะออกมาอย่างไร
        """
        for choice_id in (self.FEE_NONE, self.FEE_YES):
            text = checker_module.plain_summary(self._clean_report(),
                                                staff=[choice_id])
            self.assertNotIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", text, choice_id)
            self.assertNotIn("Remarks", text, choice_id)

    def test_a_book_still_to_fix_is_never_told_it_is_finished(self):
        """อีกด้านหนึ่ง — เล่มที่ยังมีจุดต้องแก้ต้องไม่ได้ถ้อยคำ "เสร็จสิ้นแล้ว"

        รวมถึงเล่มที่ระบบว่าผ่านแต่เจ้าหน้าที่กดเพิ่มจุดเอง ซึ่งผลตรวจถูกลดเป็นไม่ผ่าน
        """
        cases = [(self._signature_report(), [self.FEE_NONE]),
                 (self._clean_report(), [self.WRONG, self.FEE_NONE])]
        for report, staff in cases:
            text = checker_module.plain_summary(report, staff=staff)
            self.assertTrue(text.startswith("กรุณาแก้ไขทั้งหมด"), text[:40])
            self.assertNotIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", text)
            self.assertIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", text)

    def test_a_pending_book_is_not_treated_as_finished(self):
        """"รอยืนยัน" ไม่ใช่ผ่าน — ยังไม่ถึงขั้นตอนส่งหน้าลงนาม"""
        report = {"verdict": "รอยืนยัน",
                  "issues_by_zone": {"RED": [], "ORANGE": [], "YELLOW": []}}
        text = checker_module.plain_summary(report, staff=[self.FEE_NONE])
        self.assertNotIn("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว", text)
        self.assertIn("กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง", text)

    def test_the_survey_link_reaches_every_student_who_passed(self):
        """ลิงก์แบบสอบถามต้องอยู่ในถ้อยคำชุด "ผ่าน" ทั้งสองฝั่งค่าปรับ และทั้งสองภาษา

        แบบสอบถามถามว่า "ส่งตรวจรูปเล่มมาแล้วกี่รอบ" ซึ่งตอบถูกได้เมื่อจบกระบวนการแล้ว
        เท่านั้น จึงไม่ส่งลิงก์ให้เล่มที่ยังต้องแก้ และลิงก์เดิมที่ชี้ไปแบบประเมินงาน
        บริการภาพรวม (forms.gle) ถูกแทนที่แล้ว ต้องไม่หลงเหลืออยู่
        """
        owner = {"text": "งานบริการการศึกษา",
                 "text_en": "Academic Service Section"}
        label = {"text": "ลิงก์ตอบแบบสอบถาม  " + checker_module.SURVEY_URL,
                 "text_en": "Survey link: " + checker_module.SURVEY_URL}
        for choice_id in (self.PASS_NONE, self.PASS_YES):
            choice = checker_module.STAFF_CHOICE_BY_ID[choice_id][1]
            for field in ("text", "text_en"):
                self.assertIn(checker_module.SURVEY_URL, choice[field],
                              (choice_id, field))
                self.assertNotIn("forms.gle", choice[field], (choice_id, field))
                # คำเชิญต้องบอกว่าหน่วยงานไหนเป็นคนถาม (ก.ย. 2569)
                self.assertIn(owner[field], choice[field], (choice_id, field))
                # บรรทัดลิงก์ต้องจบที่ตัว URL พอดี ตัวอักษรที่หลุดมาต่อท้าย (เคยพิมพ์
                # "ฅ" ติดมา) ทำให้ลิงก์ย่อกลายเป็นคนละอันแล้วเปิดไม่ได้
                self.assertIn(label[field], choice[field], (choice_id, field))
                for line in choice[field].split(NEWLINE):
                    if checker_module.SURVEY_URL in line:
                        self.assertTrue(line.strip().endswith(
                            checker_module.SURVEY_URL), (choice_id, line))
        # ชุดที่ยังต้องแก้ไม่มีลิงก์
        for choice_id in (self.FEE_NONE, self.FEE_YES):
            choice = checker_module.STAFF_CHOICE_BY_ID[choice_id][1]
            for field in ("text", "text_en"):
                self.assertNotIn(checker_module.SURVEY_URL, choice[field],
                                 (choice_id, field))
        text = checker_module.plain_summary(self._signature_report(),
                                            staff=[self.FEE_NONE])
        self.assertNotIn(checker_module.SURVEY_URL, text)

    def test_the_wording_is_kept_exactly_as_staff_wrote_it(self):
        """รวมถึงคำที่ดูเหมือนพิมพ์ตก — เจ้าหน้าที่สั่งให้คงต้นฉบับทุกตัวอักษร (ก.ย. 2569)

        เคยแก้ให้แล้วถูกสั่งให้คืน เทสต์นี้กันไม่ให้ใครมาแก้ให้อีกโดยไม่ได้สั่ง ถ้าเจ้าหน้าที่
        เปลี่ยนใจให้แก้เมื่อไหร่ ให้แก้เทสต์นี้พร้อมกับถ้อยคำ
        """
        verbatim = {
            "SIGNATURE_LAYOUT_WRONG": [
                # ถ้อยคำชุดใหม่ที่เจ้าหน้าที่เกลาและอนุมัติเอง (19 ต.ค. 2569)
                "กรุณาปรับโครงสร้างหน้าลงนามให้ตรงตาม template ใช้ฟอนต์และกรอบตารางตามที่กำหนด "
                "โดยไม่เลื่อนช่องชื่อ และไม่ย่อหรือขยายกรอบให้พอดีกับจำนวนชื่อ",
                "(2) หากมีคณะกรรมการเกิน 5 ท่าน ให้ใส่รายชื่อที่ 6 เป็นต้นไปในช่องด้านซ้ายของรายชื่อที่ 5 "
                "(ช่องเหนือรายชื่อคณบดีบัณฑิตวิทยาลัย) แล้วไล่ขึ้นไปหาชื่อนักศึกษา",
                "(5) คุณวุฒิของอาจารย์ทุกท่าน ให้ใส่เพียงคุณวุฒิสูงสุด เพียง 1 รายการเท่านั้น",
            ],
            "LATE_FEE_NONE": [
                "Line Offical Account ID @322wjrbo",
                "หรือผ่านลิ้งค์",
            ],
            # ประโยคใบแจ้งหนี้เหลืออยู่เฉพาะชุด "มีค่าปรับ" แล้ว (เจ้าหน้าที่สั่งตัด
            # ออกจากชุด "ไม่มีค่าปรับ" ก.ย. 2569 เพราะขัดกับประโยคแรกของชุดนั้นเอง)
            "LATE_FEE_YES": [
                "เอกสารแจ้งค่าปรับ(Invoice)ผ่านระบบเมื่อ กระบวนการตรวจสอบเสร็จสิ้นแล้ว",
            ],
        }
        for choice_id, phrases in verbatim.items():
            text = self._wording(choice_id)
            for phrase in phrases:
                self.assertIn(phrase, text, (choice_id, phrase))
        english = checker_module.STAFF_CHOICE_BY_ID[
            "SIGNATURE_LAYOUT_WRONG"][1]["text_en"]
        self.assertIn("(Pages i - ii)", english)
        self.assertIn("Line Offical Account ID @322wjrbo",
                      checker_module.STAFF_CHOICE_BY_ID["LATE_FEE_NONE"][1]["text_en"])

    def test_the_signature_wording_starts_with_its_own_location_line(self):
        """เจ้าหน้าที่กำหนดรูปนี้เอง: บรรทัดตำแหน่ง แล้วตามด้วยเนื้อความ
        (ก.ย. 2569 สามย่อหน้า · 19 ต.ค. 2569 ชุดใหม่ ประโยคนำ + ข้อ (1)-(5) + บรรทัดคู่มือ + ลิงก์ = 9 บรรทัด)

        ของเดิมเป็นประโยคเดียวยาวเกือบ 300 ตัวอักษรที่มีคำสั่งซ้อนกันหกอย่าง และมี
        ตำแหน่งฝังอยู่กลางประโยคแรก ส่วนดอกจันหัวท้ายตั้งใจให้เป็นตัวหนา แต่ในอีเมล
        กับ Word ขึ้นเป็นดาวลอย
        """
        choice = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]
        for field in ("text", "text_en"):
            lines = [ln for ln in choice[field].split(NEWLINE) if ln.strip()]
            self.assertEqual(len(lines), 9, field)
            self.assertNotIn("*", choice[field], field)
            # บรรทัดตำแหน่งต้องสั้น ไม่มีคำสั่งปนมา
            self.assertLess(len(lines[0]), 60, lines[0])
            for line in lines[1:]:
                # วัดเฉพาะเนื้อความ ไม่นับลิงก์ — ที่ห้ามคือประโยคยาวจนอ่านไม่จบ
                # ส่วนลิงก์คู่มือยาวตามที่มันเป็น จะตัดให้สั้นเองไม่ได้
                prose = re.sub(r"https?://\S+", "", line).strip()
                self.assertLess(len(prose), 260, prose[:60])
        self.assertTrue(choice["text"].startswith("ในหน้าลงนาม (หน้า i - ii หรือ ก - ข)"),
                        choice["text"][:60])
        self.assertTrue(choice["text_en"].startswith("Signature pages (Pages i - ii)"),
                        choice["text_en"][:60])

    def test_the_location_line_shows_first_in_the_summary(self):
        text = checker_module.plain_summary(self._clean_report(), staff=[self.WRONG])
        lines = text.split(NEWLINE)
        head = lines.index("หน้าลงนาม")
        self.assertEqual(lines[head + 1], "1. ในหน้าลงนาม (หน้า i - ii หรือ ก - ข)")
        self.assertTrue(lines[head + 2].startswith(
            checker_module.SUMMARY_INDENT + "กรุณาปรับโครงสร้างหน้าลงนาม"), lines[head + 2])

    def test_the_english_says_whether_this_student_has_a_fine(self):
        """เจ้าหน้าที่อนุมัติให้แก้เฉพาะจุดนี้ (ก.ย. 2569)

        "There is no fine for late submission" อ่านว่านโยบายไม่เก็บค่าปรับ ไม่ใช่ว่า
        นักศึกษาคนนี้ไม่มีค่าปรับ และฝั่ง "มีค่าปรับ" เดิมเขียนเป็นเงื่อนไข
        "If a fine is incurred" ทั้งที่ประโยคก่อนหน้ายืนยันไปแล้วว่ามี
        """
        none_en = checker_module.STAFF_CHOICE_BY_ID["LATE_FEE_NONE"][1]["text_en"]
        yes_en = checker_module.STAFF_CHOICE_BY_ID["LATE_FEE_YES"][1]["text_en"]
        self.assertTrue(none_en.startswith("You have no fine for late submission"),
                        none_en[:60])
        self.assertTrue(yes_en.startswith("You have a fine for late submission"),
                        yes_en[:60])
        self.assertNotIn("There is no fine", none_en)
        self.assertNotIn("There is a fine", yes_en)
        # ฝั่งที่ยืนยันว่ามีค่าปรับ ต้องไม่พูดเป็นเงื่อนไขอีก
        self.assertNotIn("If a fine is incurred", yes_en)
        self.assertIn("The invoice will be issued through the system", yes_en)
        # ฝั่งที่ไม่มีค่าปรับ ตัดประโยคเงื่อนไขออกแล้ว (เจ้าหน้าที่สั่ง ก.ย. 2569)
        # เพราะขัดกับประโยคแรกที่เพิ่งบอกว่าไม่มีค่าปรับ ทั้งสองภาษาตัดพร้อมกัน
        self.assertNotIn("If a fine is incurred", none_en)
        # ทั้งสองชุดไม่มีคำนี้แล้ว — ชุด "มีค่าปรับ" ตัดออกทีหลัง (เจ้าหน้าที่สั่งให้
        # สองภาษาเท่ากัน) เพราะประโยคแรกยืนยันไปแล้วว่ามี จะพูดเป็นเงื่อนไขซ้ำอีกไม่ได้
        for cid in ("LATE_FEE_NONE", "LATE_FEE_YES"):
            self.assertNotIn("กรณีที่นักศึกษามีค่าปรับ",
                             checker_module.STAFF_CHOICE_BY_ID[cid][1]["text"], cid)
        # ฝั่งที่มีค่าปรับต้องยังบอกเรื่องใบแจ้งหนี้อยู่ ทั้งสองภาษา
        yes = checker_module.STAFF_CHOICE_BY_ID["LATE_FEE_YES"][1]
        self.assertIn("เอกสารแจ้งค่าปรับ(Invoice)", yes["text"])
        self.assertIn("The invoice will be issued", yes["text_en"])

    def test_the_two_frame_sentences_do_not_contradict(self):
        """ย่อหน้า 2 กับ 4 เคยอ่านแล้วขัดกันเอง เจ้าหน้าที่สั่งให้ปรับ (ก.ย. 2569)

            ย่อหน้า 2  "...ไม่ต้องเลื่อนหรือปรับกรอบ"
            ย่อหน้า 4  "ปรับกรอบของ template ให้ตรงกันกับที่ set ไว้..."

        ทั้งสองย่อหน้าพูดคนละเรื่อง — ย่อหน้า 2 ห้ามขยับเพื่อให้พอดีกับจำนวนชื่อของ
        ตัวเอง ส่วนย่อหน้า 4 บอกว่ากรอบต้องเป็นค่ามาตรฐานของ template
        """
        choice = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]
        th = [ln for ln in choice["text"].split(NEWLINE) if ln.strip()]
        en = [ln for ln in choice["text_en"].split(NEWLINE) if ln.strip()]
        # ห้ามกลับไปเป็นคำสั่งลอย ๆ ที่อ่านแล้วขัดกับเรื่องกรอบตาม template
        self.assertNotIn("ไม่ต้องเลื่อนหรือปรับกรอบ", th[1])
        self.assertNotIn("without shifting or modifying the frames", en[1])
        # ชุด 19 ต.ค. 2569 รวมสองเรื่องไว้ประโยคเดียวกัน: กรอบตาม template + ห้ามย่อ/ขยาย "เพื่ออะไร"
        self.assertIn("ให้ตรงตาม template", th[1])
        self.assertIn("ให้พอดีกับจำนวนชื่อ", th[1])
        self.assertIn("to match the template", en[1])
        self.assertIn("to fit the number of names", en[1])

    def test_the_wording_uses_the_full_word_for_student(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้ใช้คำว่า "นักศึกษา" ทั้งหมด ไม่ใช้ตัวย่อ

        ข้อความชุดนี้ส่งถึงนักศึกษาโดยตรง ตัวย่อในจดหมายราชการอ่านแล้วห้วน
        """
        for check in checker_module.STAFF_CHECKS:
            for choice in check["choices"]:
                for field in ("text", "text_en"):
                    self.assertNotIn("นศ.", choice.get(field) or "", choice["id"])

    def test_the_layout_wording_tells_them_to_remove_the_position(self):
        """ลบตำแหน่งใต้คุณวุฒิ + ใส่คุณวุฒิสูงสุดรายการเดียว ต้องมีทั้งสองภาษา (19 ต.ค. 2569)

        จำนวนบรรทัดที่มีข้อความของสองภาษาต้องเท่ากันเสมอ หน้ารายงานแปลทีละบรรทัด
        """
        choice = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]
        self.assertIn("(4) ลบตำแหน่งที่อยู่ใต้คุณวุฒิของกรรมการออกทั้งหมด (เช่น Co-advisor, Member)",
                      choice["text"])
        self.assertIn("(4) Remove all positions listed below the committee members' degrees "
                      "(for example, Co-advisor, Member).", choice["text_en"])
        self.assertIn("(5) For every committee member, list only their highest degree",
                      choice["text_en"])
        counts = [len([ln for ln in choice[field].split(NEWLINE) if ln.strip()])
                  for field in ("text", "text_en")]
        self.assertEqual(counts, [9, 9])

    def test_the_formatting_manual_link_is_on_its_own_line(self):
        """ลิงก์ย่อของคู่มือ (เจ้าหน้าที่ส่งมา 19 ต.ค. 2569) อยู่บรรทัดของตัวเองต่อจากบรรทัดที่พูดถึงคู่มือ
        อีเมล/แชทจะได้ไม่ตัดกลางลิงก์หรือกินวงเล็บเข้าไปในลิงก์
        """
        choice = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]
        for field, marker in (("text", "คู่มือการจัดรูปแบบ"), ("text_en", "formatting manual")):
            lines = [ln for ln in choice[field].split(NEWLINE) if ln.strip()]
            at = next(i for i, ln in enumerate(lines) if marker in ln)
            self.assertEqual(lines[at + 1], "https://bit.ly/4jXLjgw", field)

    def test_the_blank_line_before_the_manual_stays_in_the_summary(self):
        """เจ้าหน้าที่เว้นบรรทัดก่อน "ดูตัวอย่าง..." เอง — ข้อความสรุปต้องคงไว้ ไม่มีช่องว่างค้าง"""
        text = checker_module.plain_summary(self._clean_report(), staff=[self.WRONG])
        lines = text.split(NEWLINE)
        at = next(i for i, ln in enumerate(lines) if "ดูตัวอย่างการเรียงรายชื่อ" in ln)
        self.assertEqual(lines[at - 1], "")
        self.assertTrue(lines[at - 2].strip().startswith("(5)"), lines[at - 2])

    def test_the_two_fee_answers_differ_only_in_the_first_sentence(self):
        """ผิดคำเดียวคือบอกนักศึกษาผิดเรื่องเงิน — ล็อกไว้ว่าต่างกันแค่ มี/ไม่มี"""
        none_lines = self._wording(self.FEE_NONE).split(NEWLINE)
        yes_lines = self._wording(self.FEE_YES).split(NEWLINE)
        self.assertEqual(none_lines[1:], yes_lines[1:])
        self.assertIn("นักศึกษาไม่มีค่าปรับในการส่งเล่มล่าช้า", none_lines[0])
        self.assertIn("นักศึกษามีค่าปรับในการส่งเล่มล่าช้า", yes_lines[0])
        self.assertNotIn("ไม่มีค่าปรับในการส่งเล่มล่าช้า", yes_lines[0])

    def test_two_topics_on_the_same_page_do_not_collapse_into_one(self):
        """ควบคุมเชิงลบของกฎรวมรายการซ้ำ — จุดพวกนี้ไม่มี "ค่าที่ต้องแก้" ให้เทียบ

        เจ้าหน้าที่จะทยอยเพิ่มหัวข้อแบบนี้อีก พอมีสองหัวข้อที่อยู่ส่วนเดียวกันของเล่ม
        ทั้งคู่จะได้กุญแจ ("หน้าลงนาม", "") เท่ากัน แล้วถูกยุบเหลือจุดเดียว ถ้ากุญแจ
        ไม่นับถ้อยคำเข้าไปด้วย (คนละเรื่องกับ "หนึ่งหัวข้อตอบได้คำตอบเดียว" ข้างล่าง
        ซึ่งคุมตัวเลือกภายในหัวข้อเดียวกัน)
        """
        extra = {
            "id": "SIGNATURE_FONT",
            "item": "ฟอนต์หน้าลงนาม",
            "item_en": "Signature page font",
            "why": "-", "why_en": "-",
            "rule_id": "FRONT.SIGNATURE_LAYOUT",
            "placement": "section",
            "section": "หน้าลงนาม",
            "choices": [{
                "id": "SIGNATURE_FONT_WRONG", "label": "ฟอนต์ผิด",
                "label_en": "Wrong font", "tone": "fail",
                "text": "ในหน้าลงนาม ให้ใช้ฟอนต์ตามที่กำหนดในคู่มือ",
                "text_en": "On the signature page, use the font set in the manual.",
            }],
        }
        registry = list(checker_module.STAFF_CHECKS) + [extra]
        lookup = {ch["id"]: (c, ch) for c in registry for ch in c["choices"]
                  if ch["text"]}
        with mock.patch.object(checker_module, "STAFF_CHECKS", registry),                 mock.patch.object(checker_module, "STAFF_CHOICE_BY_ID", lookup):
            text = checker_module.plain_summary(
                self._clean_report(), staff=[self.WRONG, "SIGNATURE_FONT_WRONG"])
        self.assertIn("ทั้งหมด 2 จุด", text)
        self.assertIn("ปรับโครงสร้างหน้าลงนาม", text)
        self.assertIn("ให้ใช้ฟอนต์ตามที่กำหนดในคู่มือ", text)

    def test_only_one_answer_per_topic_survives(self):
        """ค่าที่ส่งมาจากหน้าเว็บเชื่อไม่ได้ ต้องกันข้อความที่ขัดกันเองไว้ที่ฝั่งเซิร์ฟเวอร์

        หน้าเว็บกดได้ทีละอันอยู่แล้ว แต่หน้าเก่าที่ค้างไว้ คำขอที่สวนกัน หรือคำขอที่ถูก
        ส่งซ้ำ ทำให้ส่งมาสองคำตอบพร้อมกันได้ ถ้าไม่คุม นักศึกษาจะได้ข้อความว่า
        "นักศึกษาไม่มีค่าปรับ" แล้วตามด้วย "นักศึกษามีค่าปรับ" ในย่อหน้าถัดไป
        """
        text = checker_module.plain_summary(self._signature_report(),
                                            staff=[self.FEE_NONE, self.FEE_YES])
        heads = [line for line in text.split(NEWLINE)
                 if "ค่าปรับในการส่งเล่มล่าช้า" in line]
        self.assertEqual(len(heads), 1, heads)
        # เล่มที่ผ่านก็ต้องกันเหมือนกัน แต่ถ้อยคำคนละชุด จึงดูที่บรรทัดขึ้นต้นของชุดผ่าน
        passed = checker_module.plain_summary(self._clean_report(),
                                              staff=[self.PASS_NONE, self.PASS_YES])
        opens = [line for line in passed.split(NEWLINE)
                 if line.startswith("การส่ง E-thesis")]
        self.assertEqual(len(opens), 1, opens)

    def test_an_unknown_button_id_is_ignored(self):
        """ค่าที่ส่งมาจากหน้าเว็บเชื่อไม่ได้ — id ที่ไม่มีในทะเบียนต้องไม่ทำให้พัง"""
        text = checker_module.plain_summary(self._clean_report(),
                                            staff=["NOT_A_REAL_CHECK", ""])
        self.assertTrue(text.startswith("ผลการตรวจ: ผ่าน"), text[:40])
        self.assertNotIn("ค่าปรับ", text)

    def test_the_order_follows_the_registry_not_the_order_pressed(self):
        """ลำดับที่กดเป็นเรื่องบังเอิญของแต่ละคน ข้อความที่ส่งต้องเรียงเหมือนกันทุกครั้ง"""
        one = checker_module.plain_summary(self._clean_report(),
                                           staff=[self.WRONG, self.FEE_NONE])
        two = checker_module.plain_summary(self._clean_report(),
                                           staff=[self.FEE_NONE, self.WRONG])
        self.assertEqual(one, two)

    def test_the_result_line_stops_saying_passed(self):
        """ควบคุมเชิงลบ: ถ้าไม่แก้บรรทัดผลตรวจ ข้อความจะขัดกันเองต่อหน้านักศึกษา

        "ผลการตรวจ: ผ่าน" แล้วบรรทัดถัดมา "กรุณาแก้ไขทั้งหมด 1 จุด" — ตั้งแต่ 7 ต.ค. 2569
        เล่มที่ต้องแก้ไม่มีบรรทัดผลตรวจเลย ขึ้นต้นด้วยบรรทัด "กรุณาแก้ไข" ทันที
        """
        text = checker_module.plain_summary(self._clean_report(), staff=[self.WRONG])
        self.assertTrue(text.startswith("กรุณาแก้ไขทั้งหมด 1 จุด"), text[:40])
        self.assertNotIn("ผ่าน", text.split(NEWLINE)[0])

    def test_a_passing_book_with_nothing_added_still_says_passed(self):
        self.assertTrue(checker_module.plain_summary(self._clean_report())
                        .startswith("ผลการตรวจ: ผ่าน"))

    def test_every_entry_carries_both_languages(self):
        """ทุกถ้อยคำต้องมีคู่แปล และวิธีจับคู่ต่างกันตาม placement

        placement = section  ถ้อยคำถูกแตกไปแทรกในรายการจุดที่ต้องแก้ทีละบรรทัด
                             หน้ารายงานจึงจับคู่ทีละบรรทัด จำนวนบรรทัดต้องเท่ากัน
                             ไม่งั้นบรรทัดที่เกินตกไปให้ TR แทนที่แบบเศษคำ แล้วได้ผล
                             ปนกันครึ่งไทยครึ่งอังกฤษ (วัดแล้วได้ "ในApproval pages
                             (page i-ii หรือ ก-ข) ปรับโครงสร้างของหน้า ...")
        placement = closing  ถ้อยคำเข้าสรุปทั้งก้อน หน้ารายงานจับคู่ทั้งก้อน จำนวน
                             บรรทัดจึงไม่ต้องเท่ากัน (ดู STAFF_BLOCK_EN ใน report.html)
        """
        for check in checker_module.STAFF_CHECKS:
            for key in ("id", "item", "item_en", "why", "why_en", "rule_id",
                        "placement", "choices"):
                self.assertTrue(check.get(key), (check.get("id"), key))
            self.assertIn(check["placement"], ("section", "closing"), check["id"])
            for choice in check["choices"]:
                for key in ("id", "label", "label_en", "tone"):
                    self.assertTrue(choice.get(key), (choice.get("id"), key))
                self.assertIn(choice["tone"], ("pass", "fail"), choice["id"])
                # ทุกชุดถ้อยคำที่มีอยู่ ต้องมีคู่แปลเสมอ ขาดข้างเดียวไม่ได้
                for th_key, en_key in (("text", "text_en"),
                                       ("text_pass", "text_pass_en")):
                    self.assertEqual(bool(choice.get(th_key)),
                                     bool(choice.get(en_key)),
                                     (choice["id"], th_key))
                if check["placement"] != "section":
                    continue
                th = [ln for ln in choice["text"].split(NEWLINE) if ln.strip()]
                en = [ln for ln in choice["text_en"].split(NEWLINE) if ln.strip()]
                self.assertEqual(len(th), len(en), choice["id"])

    def test_the_pass_wording_is_kept_exactly_as_staff_wrote_it(self):
        """เหมือนถ้อยคำชุดอื่น — ต้นฉบับจาก note V.2.txt ทุกตัวอักษร

        เจ้าหน้าที่อ่านทั้งสี่ชุดแล้วสั่งเกลาห้าจุด (ก.ย. 2569) จุดที่เหลือยังเป็นต้นฉบับ
        ถ้าจะเกลาเพิ่ม ต้องได้คำสั่งจากเจ้าหน้าที่ก่อน แล้วแก้เทสต์นี้พร้อมกับถ้อยคำ
        """
        none_th = checker_module.STAFF_CHOICE_BY_ID[self.PASS_NONE][1]["text"]
        yes_th = checker_module.STAFF_CHOICE_BY_ID[self.PASS_YES][1]["text"]
        for phrase in ("การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว",
                       "ภายใน 30 วัน นับจากวันที่สถานะในระบบแสดงว่า “เสร็จสิ้น”",
                       # ดอกจันคู่นี้เจ้าหน้าที่ยืนยันให้คงไว้ (ก.ย. 2569) ต่างจากกรณี
                       # หน้าลงนามที่สั่งให้ถอดออก อย่าถอดตามกรณีนั้น
                       "*ทั้งสองขั้นตอนสามารถดำเนินการควบคู่กันได้*"):
            self.assertIn(phrase, none_th, phrase)
        # ต้นฉบับพิมพ์ "1 .ชำระผ่าน" เว้นวรรคหน้าจุด ต่างจากข้อ 2 กับ 3 ในรายการเดียวกัน
        # เจ้าหน้าที่สั่งให้เกลา (ก.ย. 2569)
        self.assertIn("1. ชำระผ่าน QR Code payment", yes_th)
        self.assertNotIn("1 .ชำระผ่าน", yes_th)
        # ชื่อฟอร์มต้องพิมพ์แบบเดียวกันทั้งสองชุด ต้นฉบับชุดมีค่าปรับใช้ตัวใหญ่ทั้งคำ
        for text in (none_th, yes_th):
            self.assertIn("GR.5 (Requesting Degree)", text)
            self.assertNotIn("REQUESTING DEGREE", text)
        # สองคำนี้เจ้าหน้าที่สั่งให้แก้ (ก.ย. 2569) ต่างจากคำอื่นในแฟ้มนี้ที่ให้คงต้นฉบับ
        # ของเดิมพิมพ์ว่า "การการส่งเอกสาร" (การซ้ำ) และ "เฉพาหน้า" (ตก ะ)
        for text in (none_th, yes_th):
            self.assertIn("ขั้นตอนถัดไป: การส่งเอกสารหน้าลงนาม", text)
            self.assertIn("(เฉพาะหน้า ก - ข หรือ i - ii)", text)
            self.assertNotIn("การการส่ง", text)
            self.assertNotIn("เฉพาหน้า", text)
        self.assertIn("โดยส่งผ่านระบบ ใน tab Sign off page submission", yes_th)
        none_en = checker_module.STAFF_CHOICE_BY_ID[self.PASS_NONE][1]["text_en"]
        yes_en = checker_module.STAFF_CHOICE_BY_ID[self.PASS_YES][1]["text_en"]
        self.assertIn("Your E-thesis has been completed.", none_en)
        # เจ้าหน้าที่รวมท่อนหน้าลงนามฝั่งอังกฤษเป็นย่อหน้าเดียว (ก.ย. 2569)
        # ตัดรายการ "1. Entitled Page / 2. Approval Page" ออก ให้ตรงกับฝั่งไทย
        # ที่บอกช่วงหน้าไว้ในวงเล็บอยู่แล้ว
        for text in (none_en, yes_en):
            self.assertIn("signatures completed" + NEWLINE
                          + "through the system, in the Sign off page submission tab,",
                          text)
            self.assertNotIn("Entitled Page", text)
            self.assertNotIn("Submit the signed documents", text)
        self.assertIn("If you meet all graduation requirements," + NEWLINE
                      + "you may proceed to submit the GR.5 form", yes_en)
        # ต้นฉบับชุดมีค่าปรับเปิดเรื่องซ้ำสองรอบ บรรทัดแรกบอกว่าเสร็จแล้ว อีกสองบรรทัด
        # ถัดมาบอกซ้ำอีกครั้ง เจ้าหน้าที่สั่งให้ตัดประโยคที่ซ้ำออก (ก.ย. 2569)
        self.assertNotIn("Your E-Thesis submission has been successfully completed",
                         yes_en)
        for text in (none_en, yes_en):
            self.assertIn("Mr. Supawit at supawit.mar@mahidol.ac.th.", text)
            self.assertNotIn("Mr.Supawit", text)
        # กำหนดเวลาตรวจสอบการชำระเงินต้องบอกครบทั้งสองกรณีในทั้งสองภาษา ต้นฉบับอังกฤษ
        # มีแต่กรณีบัตรเครดิต นักศึกษาต่างชาติจึงไม่รู้ว่ากรณีทั่วไปใช้ 48 ชั่วโมง
        self.assertIn("ภายใน 48 ชั่วโมง", yes_th)
        self.assertIn("ภายใน 3 ชั่วโมง", yes_th)
        self.assertIn("within 48 hours", yes_en)
        self.assertIn("up to 3 hours", yes_en)

    def test_the_signature_pages_are_always_submitted_through_the_system(self):
        """หน้าลงนามส่งผ่านระบบเท่านั้น ไม่ใช่ถือเอกสารไปที่อาคารบัณฑิตวิทยาลัย

        ถ้อยคำต้นฉบับสามในสี่ชุดยังเป็นวิธีเดิม (เดินเอกสารไปศาลายา) เจ้าหน้าที่แก้เป็น
        tab Sign off page submission ทุกชุด (ก.ย. 2569) — ส่งผิดวิธีคือนักศึกษาเสียเที่ยว
        """
        link = "https://graduate.mahidol.ac.th/ethesis/stu/login.php"
        deadline = {"text": "ภายใน 30 วัน", "text_en": "within 30 days"}
        for choice_id in (self.PASS_NONE, self.PASS_YES):
            choice = checker_module.STAFF_CHOICE_BY_ID[choice_id][1]
            for field in ("text", "text_en"):
                text = choice[field]
                self.assertIn("Sign off page submission", text, (choice_id, field))
                self.assertIn(link, text, (choice_id, field))
                self.assertNotIn("ศาลายา", text, (choice_id, field))
                self.assertNotIn("Salaya", text, (choice_id, field))
                # กำหนด 30 วันต้องมีทุกฉบับ (ก.ย. 2569) — ต้นฉบับฉบับมีค่าปรับภาษาไทย
                # ตกไป นักศึกษากลุ่มนั้นจึงไม่รู้ว่ามีกำหนดเวลา
                self.assertIn(deadline[field], text, (choice_id, field))

    def test_the_pass_wording_points_at_the_next_step_not_at_resubmitting(self):
        """สาระของชุด "ผ่าน" คือขั้นตอนถัดไป — ส่งหน้าลงนาม และขออนุมัติปริญญา"""
        for choice_id in (self.PASS_NONE, self.PASS_YES):
            choice = checker_module.STAFF_CHOICE_BY_ID[choice_id][1]
            self.assertIn("GR.5", choice["text"], choice_id)
            self.assertIn("https://graduate.mahidol.ac.th/e-graduate/main/formlogin.php",
                          choice["text"], choice_id)
            self.assertIn("GR.5", choice["text_en"], choice_id)

    def test_the_pass_wording_exists_wherever_the_closing_wording_does(self):
        """ถ้อยคำปิดท้ายทุกชุดต้องบอกได้ว่าใช้กับผลตรวจไหน

        ปิดท้ายที่ไม่ระบุ applies_to จะออกทั้งเล่มผ่านและไม่ผ่าน ซึ่งถ้อยคำสองชุดนี้
        ขัดกันเอง — ชุดหนึ่งบอกให้ส่งกลับมาแก้ อีกชุดบอกว่าเสร็จสิ้นแล้ว
        """
        for check in checker_module.STAFF_CHECKS:
            if check["placement"] != "closing":
                continue
            self.assertIn(check.get("applies_to"), ("pass", "not_pass"),
                          check["id"])

    def test_choice_ids_are_unique(self):
        ids = [ch["id"] for c in checker_module.STAFF_CHECKS for ch in c["choices"]]
        self.assertEqual(len(ids), len(set(ids)), ids)

    def test_every_section_topic_is_filed_under_a_real_summary_group(self):
        for check in checker_module.STAFF_CHECKS:
            if check["placement"] != "section":
                continue
            self.assertIn(check["section"], checker_module.SUMMARY_SECTION_ORDER,
                          check["id"])
            issue = checker_module.staff_issue(check, check["choices"][-1])
            self.assertEqual(checker_module.summary_section(issue),
                             check["section"], check["id"])

    def test_every_topic_has_its_own_rule_in_the_catalogue(self):
        import ethesis_rules
        for check in checker_module.STAFF_CHECKS:
            self.assertIn(check["rule_id"], ethesis_rules.RULE_CATALOG, check["id"])

    def test_the_report_carries_the_registry_to_the_page(self):
        """ถ้อยคำทุกตัวต้องมาจากทะเบียน บวกค่าที่คิดจากผลตรวจของเล่มนั้น

        "blocks_save" ไม่ได้อยู่ในทะเบียน เพราะขึ้นกับเล่ม (เล่มผ่านต้องกดค่าปรับ
        เล่มไม่ผ่านไม่ต้อง) จึงเทียบส่วนที่เหลือกับทะเบียนแล้วตรวจค่านี้แยก
        """
        result = checker_module.check_result(Report())
        stripped = [{k: v for k, v in check.items() if k != "blocks_save"}
                    for check in result["staff_findings"]]
        self.assertEqual(stripped, list(checker_module.STAFF_CHECKS))
        self.assertTrue(all("blocks_save" in c for c in result["staff_findings"]))


class TheReportSaysWhichFileItChecked(unittest.TestCase):
    """รายงานต้องบอกชื่อไฟล์และจำนวนหน้าที่ตรวจไป

    เจอจริง (ก.ย. 2569): เจ้าหน้าที่อัปโหลดไฟล์ eThesis เข้าช่อง "เล่ม" ระบบอ่านว่าเป็น
    เล่มภาษาไทยแล้วหยุดตรวจ ซึ่งถูกต้องตามที่มันเห็น แต่รายงานไม่ได้บอกชื่อไฟล์เลย
    จึงไล่ย้อนไม่ได้ว่าตรวจอะไรไป และดูเหมือนระบบอ่านภาษาผิด

    จำนวนหน้าเป็นตัวชี้ที่เร็วที่สุด ไฟล์ eThesis มี 2 หน้า เล่มจริงมีเป็นร้อย
    """

    def _render(self, pdf_name="book.pdf", n_pages=124):
        import jinja2
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(Path(checker_module.__file__).parent
                                               / "templates")),
            autoescape=True)
        report = checker_module.check_result(Report(), {"n_pages": n_pages})
        return env.get_template("report.html").render(
            report=report, zone_label={"RED": ("ไม่ผ่าน", "x"),
                                       "ORANGE": ("รอยืนยัน", "!"),
                                       "YELLOW": ("ข้อสังเกต", "i")},
            job_id="test", pdf_name=pdf_name, student={})

    def test_the_file_name_is_on_the_report(self):
        html = self._render(pdf_name="เล่มที่ 1.pdf")
        self.assertIn("ไฟล์ที่ตรวจ", html)
        self.assertIn("เล่มที่ 1.pdf", html)

    def test_the_page_count_is_on_the_report(self):
        html = self._render(n_pages=124)
        self.assertIn("(124 หน้า)", html)
        self.assertIn("(124 pages)", html)

    def test_a_two_page_upload_is_obvious(self):
        """ไฟล์ eThesis ที่อัปโหลดผิดช่อง ต้องเห็นได้ทันทีว่ามีแค่ 2 หน้า"""
        html = self._render(pdf_name="ระบบสารสนเทศ.pdf", n_pages=2)
        self.assertIn("ระบบสารสนเทศ.pdf", html)
        self.assertIn("(2 หน้า)", html)

    def test_a_report_with_no_page_count_still_renders(self):
        """ทางออกที่ไม่มี n_pages (เช่น ไม่ใช่ไฟล์ PDF) ต้องไม่พังและไม่โชว์วงเล็บเปล่า"""
        html = self._render(n_pages=0)
        self.assertIn("ไฟล์ที่ตรวจ", html)
        self.assertNotIn("(0 หน้า)", html)


class TheReportPageCanAlwaysReceiveStaffWording(unittest.TestCase):
    """หน้ารายงานต้องมีปุ่มครบ และมีกล่องสรุปให้ถ้อยคำลงเสมอ

    เล่มที่ระบบไม่พบจุดผิดเลยเป็นกรณีที่พลาดง่ายที่สุด: เดิมกล่องสรุปทั้งกล่องถูกสร้าง
    เฉพาะเมื่อมีข้อผิด เจ้าหน้าที่กดปุ่มแล้วถ้อยคำจึงไม่มีที่ไป
    """

    def _render(self, report):
        import jinja2
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(Path(checker_module.__file__).parent
                                               / "templates")),
            autoescape=True)
        return env.get_template("report.html").render(
            report=report, zone_label={"RED": ("ไม่ผ่าน", "x"),
                                       "ORANGE": ("รอยืนยัน", "!"),
                                       "YELLOW": ("ข้อสังเกต", "i")},
            job_id="test", pdf_name="book.pdf", student={})

    def _clean_result(self):
        return checker_module.check_result(Report())

    def test_a_clean_book_still_gets_every_button(self):
        html = self._render(self._clean_result())
        for check in checker_module.STAFF_CHECKS:
            self.assertIn(f'data-staff="{check["id"]}"', html)
            for choice in check["choices"]:
                self.assertIn(f'data-choice="{choice["id"]}"', html)
                self.assertIn(choice["label"], html)
                self.assertIn(choice["label_en"], html)

    def test_the_choices_are_one_two_way_switch_not_two_verdict_buttons(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569): ให้เป็นลักษณะเปิด/ปิด สลับข้างแล้วถ้อยคำเปลี่ยนตาม

        "มีค่าปรับ" ไม่ใช่คำตัดสินว่าเล่มผิด จึงต้องไม่หน้าตาเหมือนปุ่มผ่าน/ไม่ผ่าน
        """
        html = self._render(self._clean_result())
        self.assertIn('<div class="sw" role="group">', html)
        self.assertIn(".sw .pf.pass.on {", html)
        self.assertIn(".sw .pf.fail.on {", html)
        for check in checker_module.STAFF_CHECKS:
            for choice in check["choices"]:
                self.assertNotIn(f'data-th="✓ {choice["label"]}"', html)
                self.assertNotIn(f'data-th="✗ {choice["label"]}"', html)
                self.assertIn(f'data-th="{choice["label"]}"', html)

    def test_only_the_choices_that_add_wording_are_marked(self):
        """บรรทัดสถานะต้องแยกได้ว่ากดแล้วมีถ้อยคำเข้าสรุป หรือแค่บันทึกว่าตรวจแล้ว"""
        html = self._render(self._clean_result())
        adds = [ch for c in checker_module.STAFF_CHECKS for ch in c["choices"]
                if ch["text"]]
        quiet = [ch for c in checker_module.STAFF_CHECKS for ch in c["choices"]
                 if not ch["text"]]
        self.assertTrue(adds and quiet)
        for choice in adds:
            block = html.split(f'data-choice="{choice["id"]}"', 1)[1][:200]
            self.assertIn('data-adds="1"', block, choice["id"])
        for choice in quiet:
            block = html.split(f'data-choice="{choice["id"]}"', 1)[1][:200]
            self.assertNotIn('data-adds="1"', block, choice["id"])

    def test_the_card_says_the_wording_went_in(self):
        html = self._render(self._clean_result())
        self.assertIn('<div class="sf-state" hidden></div>', html)
        self.assertIn("function renderStaffState(card)", html)
        self.assertIn("if (card.classList.contains('sf')) { syncSigItems(card); renderStaffState(card); }", html)
        self.assertIn("renderAllStaffState();", html)

    def test_a_clean_book_still_gets_a_copy_box(self):
        html = self._render(self._clean_result())
        self.assertIn('class="copy-text"', html)
        self.assertIn("ผลการตรวจ:", html)

    def test_the_english_wording_travels_with_the_page(self):
        """คำแปลต้องมาจากทะเบียนเดียวกับฝั่งเซิร์ฟเวอร์ ไม่ใช่สำเนาที่หน้าเว็บเก็บเอง"""
        html = self._render(self._clean_result())
        self.assertIn('id="staff-findings-data"', html)
        self.assertIn("STAFF_LINE_EN[", html)
        self.assertIn("supawit.mar@mahidol.ac.th", html)

    def test_the_button_updates_the_summary(self):
        html = self._render(self._clean_result())
        self.assertIn("function collectStaff()", html)
        self.assertIn("staff: collectStaff()", html)
        self.assertIn(".sf .pf.on[data-choice]", html)
        self.assertIn("card.classList.contains('sf')", html)

    def test_a_failed_update_says_so_instead_of_going_quiet(self):
        """ผลของการกดปุ่มอยู่ในข้อความสรุปเท่านั้น เงียบ = เจ้าหน้าที่ส่งข้อความที่ตกรายการ"""
        html = self._render(self._clean_result())
        self.assertIn('id="copy-error"', html)
        self.assertIn("showCopyError(COPY_ERROR[kind]", html)

    def test_the_printed_report_carries_the_whole_summary(self):
        """textarea พิมพ์ออกกระดาษได้เฉพาะส่วนที่มองเห็น ที่เหลือหายเงียบ ๆ

        ข้อความสรุปยาวขึ้นมากตั้งแต่มีข้อความปิดท้าย เจ้าหน้าที่ที่บันทึกรายงานเป็น PDF
        จะได้ข้อความไม่ครบ จึงต้องมีสำเนาสำหรับพิมพ์ที่เติมไว้ตั้งแต่ฝั่งเซิร์ฟเวอร์
        """
        html = self._render(self._clean_result())
        self.assertIn('<div class="copy-print" aria-hidden="true">', html)
        self.assertIn(".copy-print { display:none; }", html)
        self.assertIn(".copy-print { display:block;", html)
        self.assertIn(".copy-text { display:none; }", html)
        self.assertIn("printable.textContent = text;", html)

    def test_the_copy_box_is_never_wiped_blank_by_the_script(self):
        """ควบคุมเชิงลบของกล่องคัดลอกว่าง — เคยเจอจริงจากภาพหน้าจอของเจ้าหน้าที่

        ถ้าอ่านบล็อก JSON ไม่ได้ (โปรแกรมเปิดไฟล์ที่บันทึกไว้บางตัวตัดทิ้ง)
        renderSummary จะเขียนทับข้อความที่เซิร์ฟเวอร์ใส่มาด้วยค่าว่าง
        """
        html = self._render(self._clean_result())
        self.assertIn("if (text) ta.value = text;", html)
        self.assertIn("const fallback = box ? (box.value || '').trim() : '';", html)


class EveryWayOutOfRunCheckRendersTheReportPage(unittest.TestCase):
    """ทุกทางออกของ run_check ต้องเปิดหน้ารายงานได้จริง

    เจอตอนใช้งานจริง: ด่าน "ภาษาของเล่มไม่ตรงกับที่อนุมัติ" คืน dict ที่คัดลอกคีย์มาจาก
    result ตัวหลัก แต่ result ตัวหลักเติม plain_summary ทีหลัง (นอก dict literal)
    คีย์นั้นจึงหายไป หน้ารายงานพัง Internal Server Error ที่บรรทัด
    {{ report.plain_summary | tojson }} — เล่มที่ภาษาไม่ตรงเปิดรายงานไม่ได้เลย
    ทั้งที่ตัวตรวจทำงานถูกและด่านทดสอบทั้งสี่ผ่านหมด

    เทสต์เดิมเทียบคีย์กับ "dict literal" ในโค้ด ซึ่งเป็นการเทียบผิดตัว จึงผ่านทั้งที่พัง
    ชุดนี้เรนเดอร์ report.html ของจริงแทน ถ้าตกคีย์ไหนจะพังตรงนี้ก่อนถึงมือเจ้าหน้าที่
    """

    CONTEXTS = {
        "ไม่ใช่ไฟล์ PDF": {},
        "PDF ไม่มีหน้า": {"n_pages": 0},
        "ภาษาของเล่มไม่ตรง": {"document_type": "THESIS", "option": None,
                              "chapters_mode": "strict", "n_pages": 100,
                              "approved_data": True},
        "ตรวจครบตามปกติ": {"document_type": "THESIS", "option": 1,
                            "chapters_mode": "strict", "n_pages": 100,
                            "approved_data": True},
    }

    def _report(self, context):
        rep = Report()
        rep.add("RED", "front_matter", "ทั้งเล่ม",
                "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มที่ส่งมาจัดทำเป็นภาษาไทย",
                'ภาษาที่ได้รับอนุมัติคือ "ภาษาอังกฤษ" ต้องดำเนินการจัดทำเล่มเป็น "ภาษาอังกฤษ"',
                "", "FORM.BOOK_LANGUAGE")
        return checker_module.check_result(rep, context)

    def _render(self, report):
        import jinja2
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(Path(checker_module.__file__).parent
                                               / "templates")),
            autoescape=True)
        return env.get_template("report.html").render(
            report=report, zone_label={"RED": ("ไม่ผ่าน", "x"),
                                       "ORANGE": ("รอยืนยัน", "!"),
                                       "YELLOW": ("ข้อสังเกต", "i")},
            job_id="test", pdf_name="book.pdf", student={})

    def test_every_way_out_renders(self):
        for name, context in self.CONTEXTS.items():
            html = self._render(self._report(context))
            self.assertIn("ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ", html, name)

    def test_every_way_out_carries_the_same_keys(self):
        keysets = {name: set(self._report(ctx)) for name, ctx in self.CONTEXTS.items()}
        first = next(iter(keysets.values()))
        for name, keys in keysets.items():
            self.assertEqual(keys, first, name)

    def test_the_summary_text_is_built_for_every_way_out(self):
        """report.html อ่าน report.plain_summary ตรง ๆ ขาดไม่ได้สักทางออกเดียว"""
        for name, context in self.CONTEXTS.items():
            report = self._report(context)
            self.assertIn("plain_summary", report, name)
            # เล่มนี้ไม่ผ่าน ข้อความจึงขึ้นต้นด้วยบรรทัด "กรุณาแก้ไข" (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
            self.assertTrue(report["plain_summary"].startswith("กรุณาแก้ไขทั้งหมด 1 จุด"),
                            name)

    def test_the_copy_box_already_holds_the_text_before_any_script_runs(self):
        """กล่องคัดลอกต้องไม่ว่างรอ JS เติม

        ถ้าสคริปต์ในหน้าพัง (เคยเจอตอน TR มีช่องว่างในอาร์เรย์ แล้วการแปลตายทั้งก้อน)
        เจ้าหน้าที่จะได้กล่องคัดลอกว่างเปล่าโดยไม่มีอะไรบอกว่าพัง และหน้าที่บันทึก
        หรือพิมพ์ออกมาก็ไม่มีข้อความสรุปติดไปด้วย
        """
        html = self._render(self._report(self.CONTEXTS["ภาษาของเล่มไม่ตรง"]))
        found = re.search(r'<textarea class="copy-text"[^>]*>([\s\S]*?)</textarea>', html)
        self.assertIsNotNone(found, "หา textarea ของกล่องคัดลอกไม่เจอ")
        inside = found.group(1)
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", inside)
        self.assertIn("ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ", inside)

    def test_dropping_a_key_really_breaks_the_page(self):
        """ควบคุมเชิงลบ: พิสูจน์ว่าเทสต์นี้จับของจริง ไม่ได้ผ่านลอย ๆ"""
        report = self._report(self.CONTEXTS["ภาษาของเล่มไม่ตรง"])
        report.pop("plain_summary")
        with self.assertRaises(Exception):
            self._render(report)

    def test_run_check_has_no_hand_written_result_dict_left(self):
        """ทางออกทุกทางต้องผ่าน check_result ไม่ใช่ประกอบ dict เอง"""
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn('"issues_by_zone": rep.zones', source)
        self.assertEqual(source.count("return check_result("), 4)


class BookLanguageIsReadFromTemplateText(unittest.TestCase):
    """ภาษาของเล่มตัดสินจาก "ข้อความตายตัวของ template" ไม่ใช่สัดส่วนตัวอักษรบนหน้า

    เล่มไทยกับเล่มอังกฤษใช้ template คนละชุด ข้อความบังคับบนหน้าปก ประโยคบนหน้าลงนาม
    และคำนำหน้าหัวบท จึงเป็นตัวบอกภาษาที่ตรงที่สุด ส่วนการนับสัดส่วนตัวอักษรจะโดน
    เล่มไทยที่มีศัพท์อังกฤษเยอะหลอกได้ (ปัญหาเดียวกับที่ title_script เจอ)

    วัดกับเล่มจริงสามเล่ม (นานาชาติ / ไทย-อังกฤษ / ไทย) สัญญาณทั้งสามตัวชี้ตรงกัน
    หมดทุกเล่ม ไม่มีเล่มไหนที่สัญญาณสวนทางกันเลย
    """

    TH_COVER = ("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร@"
                "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล@ลิขสิทธิ์ของมหาวิทยาลัยมหิดล")
    EN_COVER = ("A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS "
                "FOR THE DEGREE OF@FACULTY OF GRADUATE STUDIES@MAHIDOL UNIVERSITY@"
                "COPYRIGHT OF MAHIDOL UNIVERSITY")
    TH_SIG = "วิทยานิพนธ์@เรื่อง@ชื่อเรื่อง@นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
    EN_SIG = ("Thesis@entitled@A TITLE@was submitted to the Faculty of Graduate Studies, "
              "Mahidol University for the degree of")
    TH_CH = "บทที่ 1@บทนำ"
    EN_CH = "CHAPTER 1@INTRODUCTION"

    def pages(self, *blocks):
        return [b.replace("@", NEWLINE) for b in blocks]

    def signals(self, *blocks):
        return checker_module.book_language_signals(self.pages(*blocks), 0, "THESIS")

    def template_signals(self, *blocks):
        """เฉพาะสามสัญญาณที่มาจากข้อความตายตัวของ template

        คีย์ "script" เป็นตัวสำรองคนละชนิด (สัดส่วนตัวอักษรทั้งไฟล์) ไม่ใช่ส่วนของเล่ม
        เทสต์ในคลาสนี้พูดถึงข้อความ template เท่านั้น
        """
        got = self.signals(*blocks)
        return {k: got[k] for k in ("cover", "signature", "chapter")}

    def test_a_thai_book_is_read_as_thai(self):
        got = self.signals(self.TH_COVER, self.TH_SIG, self.TH_CH)
        self.assertEqual(self.template_signals(self.TH_COVER, self.TH_SIG, self.TH_CH),
                         {"cover": "thai", "signature": "thai", "chapter": "thai"})
        self.assertEqual(checker_module.book_language(got), "thai")

    def test_an_english_book_is_read_as_english(self):
        got = self.signals(self.EN_COVER, self.EN_SIG, self.EN_CH)
        self.assertEqual(self.template_signals(self.EN_COVER, self.EN_SIG, self.EN_CH),
                         {"cover": "en", "signature": "en", "chapter": "en"})
        self.assertEqual(checker_module.book_language(got), "en")

    def test_two_signals_are_enough(self):
        """ปกอ่านไม่ออก (ฟอนต์พัง หน้าสแกน) ต้องยังตัดสินได้จากอีกสองตัว"""
        got = self.signals("", self.TH_SIG, self.TH_CH)
        self.assertEqual(got["cover"], "")
        self.assertEqual(checker_module.book_language(got), "thai")

    def test_one_signal_alone_is_not_enough(self):
        got = self.signals(self.TH_COVER, "", "")
        self.assertEqual(checker_module.book_language(got), "")

    def test_a_file_with_no_readable_text_decides_nothing(self):
        self.assertEqual(checker_module.book_language(self.signals("", "", "")), "")

    def test_signals_that_disagree_decide_nothing(self):
        """ปกอังกฤษ แต่หน้าลงนามกับหัวบทเป็นไทย — ต้องไม่ฟันธงแล้วหยุดตรวจทั้งเล่ม"""
        got = self.signals(self.EN_COVER, self.TH_SIG, self.TH_CH)
        self.assertEqual(self.template_signals(self.EN_COVER, self.TH_SIG, self.TH_CH),
                         {"cover": "en", "signature": "thai", "chapter": "thai"})
        self.assertEqual(checker_module.book_language(got), "")

    def test_the_unanimity_rule_is_what_stops_it(self):
        """ควบคุมเชิงลบ: ถ้าตัดสินด้วยเสียงข้างมาก เคสข้างบนจะถูกฟันธงว่าเป็นเล่มไทย"""
        got = self.signals(self.EN_COVER, self.TH_SIG, self.TH_CH)
        votes = [v for v in got.values() if v]
        majority = max(set(votes), key=votes.count)
        self.assertEqual(majority, "thai")
        self.assertNotEqual(checker_module.book_language(got), majority)

    def test_a_page_carrying_both_languages_decides_nothing(self):
        got = self.signals(self.TH_COVER + NEWLINE + self.EN_COVER.replace("@", NEWLINE),
                           "", "")
        self.assertEqual(got["cover"], "")


class TheLastResortIsTheScriptOfTheWholeFile(unittest.TestCase):
    """เล่มที่ไม่ทำตาม template เลย ก็ยังต้องบอกได้ว่าเป็นภาษาอะไร

    เจ้าหน้าที่ทัก (ก.ย. 2569) ว่าระบบไม่น่าจะอ่านไม่ได้ว่าเล่มไหนเป็นภาษาไหน ถูกต้อง —
    ไฟล์ที่ดึงข้อความไม่ได้เลยถูกปฏิเสธตั้งแต่ตอนอัปโหลด (main._pdf_readability_issue)
    ไฟล์ที่เข้ามาถึงตัวตรวจจึงมีข้อความให้อ่านเสมอ ถ้าข้อความตายตัวของ template เงียบ
    หมดทั้งสามจุด ยังเหลือสัดส่วนตัวอักษรทั้งไฟล์ให้ใช้เป็นตัวสำรอง

    วัดกับเล่มจริง เล่มอังกฤษได้ไทย 0.1% กับ 3.7% (เล่มหลังมีบทคัดย่อไทยเต็ม ๆ)
    เล่มไทยได้ไทย 96.1% เกณฑ์จึงเว้นช่องว่างตรงกลางไว้กว้างมาก
    """

    def _thai(self, n=40):
        return ["ทดสอบเนื้อหาภาษาไทยของเล่มวิทยานิพนธ์ " * n]

    def _english(self, n=40):
        return ["This is the English body text of the thesis document " * n]

    def test_a_thai_file_reads_as_thai(self):
        self.assertEqual(checker_module.book_language_by_script(self._thai()), "thai")

    def test_an_english_file_reads_as_english(self):
        self.assertEqual(checker_module.book_language_by_script(self._english()), "en")

    def test_a_mixed_file_still_decides_nothing(self):
        """ครึ่งไทยครึ่งอังกฤษ = เดาไม่ได้ ห้ามฟันธง"""
        mixed = ["ไทยไทยไทยไทยไทย English English English " * 30]
        self.assertEqual(checker_module.book_language_by_script(mixed), "")

    def test_a_file_with_almost_no_text_decides_nothing(self):
        self.assertEqual(checker_module.book_language_by_script(["สั้นมาก"]), "")
        self.assertEqual(checker_module.book_language_by_script([]), "")

    def test_an_english_book_with_a_thai_abstract_is_still_english(self):
        """เล่มหลักสูตรไทย-อังกฤษมีบทคัดย่อไทยเต็ม ๆ อยู่ในเล่ม ต้องไม่ถูกอ่านเป็นเล่มไทย"""
        pages = self._english(60) + self._thai(3)
        self.assertEqual(checker_module.book_language_by_script(pages), "en")

    def test_the_fallback_only_speaks_when_the_template_is_silent(self):
        """ควบคุมเชิงลบ: ข้อความ template แม่นกว่า ห้ามให้ตัวสำรองมาชี้ขาดทับ"""
        # อ่านได้แค่ปก — เดิมเงียบ ต้องยังเงียบเหมือนเดิม แม้ตัวสำรองจะชี้ทางเดียวกัน
        self.assertEqual(checker_module.book_language(
            {"cover": "thai", "signature": "", "chapter": "", "script": "thai"}), "")
        # สองตัวตรงกัน ตัวสำรองชี้สวนทาง ต้องเชื่อ template
        self.assertEqual(checker_module.book_language(
            {"cover": "thai", "signature": "thai", "chapter": "", "script": "en"}), "thai")
        # ขัดกันเอง ต้องยังไม่ฟันธง
        self.assertEqual(checker_module.book_language(
            {"cover": "en", "signature": "thai", "chapter": "thai", "script": "thai"}), "")

    def test_the_fallback_answers_when_the_template_says_nothing(self):
        self.assertEqual(checker_module.book_language(
            {"cover": "", "signature": "", "chapter": "", "script": "thai"}), "thai")
        self.assertEqual(checker_module.book_language(
            {"cover": "", "signature": "", "chapter": "", "script": ""}), "")

    def test_the_signals_carry_the_fallback_along(self):
        got = checker_module.book_language_signals(
            ["ไม่มีข้อความ template แต่เป็นภาษาไทยล้วน " * 30], 0, "THESIS")
        self.assertEqual(got["cover"], "")
        self.assertEqual(got["script"], "thai")
        self.assertEqual(checker_module.book_language(got), "thai")

    def test_the_fallback_is_not_a_part_of_the_document(self):
        """ห้ามโผล่ในรายชื่อ "ส่วนที่จัดทำเป็นอีกภาษา" เพราะไม่ใช่ส่วนของเล่ม"""
        self.assertNotIn("script", checker_module.BOOK_LANGUAGE_PARTS)
        source = inspect.getsource(checker_module.book_language_rows)
        self.assertIn('for key in ("cover", "signature", "chapter")', source)


class ApprovedBookLanguageComesFromTheProgramme(unittest.TestCase):
    """thai_english กับ international ทำเล่มเป็นภาษาอังกฤษเหมือนกัน"""

    def test_each_programme_maps_to_a_book_language(self):
        cases = {"thai": "thai", "thai_english": "en", "international": "en"}
        for programme, want in cases.items():
            self.assertEqual(
                checker_module.approved_book_language({"program_language": programme}),
                want, programme)

    def test_the_two_english_programmes_do_not_clash_with_each_other(self):
        """เล่ม thai_english จับคู่กับข้อมูล international ต้องไม่ถูกฟ้องว่าผิดภาษา"""
        self.assertEqual(
            checker_module.approved_book_language({"program_language": "thai_english"}),
            checker_module.approved_book_language({"program_language": "international"}))

    def test_no_programme_means_nothing_to_compare(self):
        for approved in ({}, {"program_language": ""}, None):
            self.assertEqual(checker_module.approved_book_language(approved), "")


class BookLanguageFindingComesFirstInTheReport(unittest.TestCase):
    """ข้อ "เล่มผิดภาษา" ต้องอยู่บนสุด ก่อนข้อชื่อเรื่อง (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ตำแหน่งของข้อนี้คือ "ทั้งเล่ม" ซึ่งเดิมตกกลุ่ม "เนื้อหา (บท)" กลางรายงาน
    จึงจัดกลุ่มจากรหัสกฎแทนการเดาจากคำ แบบเดียวกับกฎลำดับส่วนประกอบ
    """

    ISSUE = {"rule_id": "FORM.BOOK_LANGUAGE", "part": "front_matter",
             "location": "ทั้งเล่ม",
             "found": "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ "
                      "เล่มที่ส่งมาจัดทำเป็นภาษาไทย",
             "expected": 'ภาษาที่ได้รับอนุมัติคือ "ภาษาอังกฤษ" '
                         'ต้องดำเนินการจัดทำเล่มเป็น "ภาษาอังกฤษ"'}
    TITLE_ISSUE = {"rule_id": "FORM.APPROVED_MATCH", "part": "front_matter",
                   "location": "หน้าปก", "found": "ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ",
                   "expected": "ต้องตรงข้อมูลอนุมัติทุกตัวอักษร"}

    def test_the_group_is_the_first_one_in_the_report(self):
        self.assertEqual(checker_module.SUMMARY_SECTIONS[0][0], "ภาษาของเล่ม")

    def test_the_finding_lands_in_that_group(self):
        self.assertEqual(summary_section(self.ISSUE), "ภาษาของเล่ม")
        self.assertEqual(checker_module.classify(self.ISSUE), "ภาษาของเล่ม")

    def test_it_sorts_ahead_of_the_title_finding(self):
        both = sorted([self.TITLE_ISSUE, self.ISSUE], key=issue_sort_key)
        self.assertEqual(both[0]["rule_id"], "FORM.BOOK_LANGUAGE")

    def test_without_the_rule_id_shortcut_it_sinks_into_the_body_group(self):
        """ควบคุมเชิงลบ: ถ้าเดาจากคำ ตำแหน่ง "ทั้งเล่ม" จะตกกลุ่มเนื้อหา"""
        loose = dict(self.ISSUE, rule_id="")
        self.assertEqual(summary_section(loose), "เนื้อหา (บท)")
        self.assertEqual(checker_module.classify(loose), "ภาษาไม่ครบตามหลักสูตร")

    def test_the_group_and_category_have_english_names(self):
        import tools.check_i18n as i18n
        catmap = i18n.load_catmap()
        self.assertIn(summary_section(self.ISSUE), catmap)
        self.assertIn(checker_module.classify(self.ISSUE), catmap)

    def test_the_summary_keeps_the_wording_the_staff_asked_for(self):
        """ห้ามย่อเหลือ 'ต้องแก้เป็น "ภาษาอังกฤษ"' — ต้องเป็นประโยคเต็มตามที่สั่ง"""
        rep = Report()
        rep.add("RED", "front_matter", self.ISSUE["location"], self.ISSUE["found"],
                self.ISSUE["expected"], "", "FORM.BOOK_LANGUAGE")
        for it in rep.zones["RED"]:
            it["category"] = checker_module.classify(it)
            it["section"] = summary_section(it)
        text = plain_summary({"verdict": "ไม่ผ่าน", "issues_by_zone": rep.zones})
        self.assertIn(self.ISSUE["expected"], text)
        self.assertNotIn('ต้องแก้เป็น "ภาษาอังกฤษ"', text)


class BookLanguageMismatchStopsTheWholeCheck(unittest.TestCase):
    """เล่มผิดภาษาทั้งเล่ม = หยุดตรวจส่วนอื่น แล้วแจ้งจุดผิดข้อเดียว

    วัดกับเล่มจริง: เล่มไทยที่จับคู่กับข้อมูลอนุมัติ "เล่มอังกฤษ" เคยได้แดง 24 ข้อ
    โดยไม่มีข้อไหนบอกสาเหตุจริง และบางข้อยกชื่อเรื่องมาอ้างว่าเป็นชื่อนักศึกษา
    หลังเพิ่มกฎเหลือแดงข้อเดียว
    """

    def _gate_source(self):
        source = inspect.getsource(checker_module.run_check)
        start = source.index('"FORM.BOOK_LANGUAGE")')
        return source[start:source.index("if wrong_parts:", start)]

    def test_the_gate_returns_before_any_other_rule_runs(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertLess(source.index("approved_book_language(approved)"),
                        source.index("ไม่พบกิตติกรรมประกาศ"))

    # เทสต์ "คีย์ครบไหม" เคยอยู่ตรงนี้ โดยเทียบคีย์กับ dict literal ในโค้ด ซึ่งเทียบผิดตัว
    # (result ตัวหลักเติม plain_summary ทีหลัง นอก literal) จึงผ่านทั้งที่หน้ารายงานพัง 500
    # ย้ายไปเป็นการเรนเดอร์ report.html ของจริงแล้ว ดู
    # EveryWayOutOfRunCheckRendersTheReportPage

    def test_the_report_says_the_rest_was_not_checked(self):
        self.assertIn("หยุดตรวจ", checker_module.BOOK_LANGUAGE_STOPPED)
        self.assertIn("BOOK_LANGUAGE_STOPPED", self._gate_source())

    def test_the_gate_is_off_for_the_translation_tool(self):
        """check_i18n จับคู่ข้อมูลสมมติกับเล่มไหนก็ได้ ถ้าไม่ปิดจะเก็บข้อความไม่ได้"""
        source = inspect.getsource(checker_module.run_check)
        self.assertRegex(source, r"(?s)approved and same_student and not skip_identity_check")

    def test_parts_are_joined_with_a_word_not_a_symbol(self):
        self.assertEqual(checker_module._join_and(["หน้าปก"]), "หน้าปก")
        self.assertEqual(checker_module._join_and(["หน้าปก", "หน้าลงนาม"]),
                         "หน้าปก และ หน้าลงนาม")
        for ch in "\u00b7\u2014\u2013\u2192\u2194\u2022\u2264":
            self.assertNotIn(ch, checker_module._join_and(["หน้าปก", "หน้าลงนาม"]))


class TheLanguageOfTheDocumentShowsInTheVerificationTable(unittest.TestCase):
    """ตาราง "ผลเทียบข้อมูลอนุมัติรายตำแหน่ง" ต้องมีหัวข้อภาษาที่เขียนด้วย

    เจ้าหน้าที่ทัก (ก.ย. 2569) ว่าหัวข้อนี้หายไปจากตาราง ทั้งที่ระบบตรวจอยู่แล้ว
    ถ้าลงเฉพาะตอนผิด เจ้าหน้าที่จะแยกไม่ออกว่า "ตรวจแล้วผ่าน" กับ "ไม่ได้ตรวจ"
    และต้องเห็น **ภาษาของทั้งสองฝั่ง** ไม่ใช่บอกแค่ว่าตรงหรือไม่ตรง
    """

    TOPIC = "ภาษาที่เขียน"

    def _rows(self, signals, program_language="thai"):
        want = checker_module.approved_book_language(
            {"program_language": program_language})
        if not want:
            return []
        return [{"location": loc, "status": status, "detail": detail}
                for loc, status, detail
                in checker_module.book_language_rows(want, dict(signals))]

    def test_run_check_files_the_rows_itself(self):
        """ต้องถูกเรียกจริงใน run_check ไม่ใช่มีแต่ฟังก์ชันลอย ๆ"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("book_language_rows(want_language, language_signals)", source)
        self.assertIn('rep.add_verification("ภาษาที่เขียน", where, status, detail)',
                      source)

    def test_both_sides_of_the_comparison_are_shown(self):
        """เจ้าหน้าที่สั่งให้เห็นว่าอนุมัติภาษาอะไร และในไฟล์เป็นภาษาอะไร"""
        rows = self._rows({"cover": "thai", "signature": "thai", "chapter": "thai"})
        self.assertEqual([r["location"] for r in rows],
                         ["ข้อมูลอนุมัติ", "ในไฟล์รูปเล่ม"])
        self.assertEqual([r["detail"] for r in rows], ["ภาษาไทย", "ภาษาไทย"])
        self.assertEqual([r["status"] for r in rows], ["pass", "pass"])

    def test_a_mismatch_shows_the_two_different_languages(self):
        rows = self._rows({"cover": "en", "signature": "en", "chapter": "en"})
        self.assertEqual([r["status"] for r in rows], ["fail", "fail"])
        self.assertEqual(rows[0]["detail"], "ภาษาไทย")
        self.assertEqual(rows[1]["detail"], "ภาษาอังกฤษ")

    def test_conflicting_signals_name_the_parts_that_are_wrong(self):
        """ตัดสินทั้งเล่มไม่ได้ แต่รู้แน่ว่าส่วนไหนคนละภาษา ต้องบอกให้ชัด"""
        rows = self._rows({"cover": "en", "signature": "thai", "chapter": "thai"})
        self.assertEqual([r["status"] for r in rows], ["fail", "fail"])
        self.assertEqual(rows[1]["detail"], "ภาษาอังกฤษ ในส่วน หน้าปก")

    def test_a_file_the_system_cannot_read_is_pending_not_a_pass(self):
        """อ่านไม่ออกไม่ใช่ผ่าน ถ้านับเป็นผ่านเจ้าหน้าที่จะเชื่อว่าตรวจครบแล้ว"""
        rows = self._rows({"cover": "", "signature": "", "chapter": ""})
        self.assertEqual([r["status"] for r in rows], ["skipped", "skipped"])
        self.assertEqual(rows[1]["detail"], "ระบบอ่านภาษาจากไฟล์ไม่ได้")

    def test_no_approved_programme_means_no_rows(self):
        """ไม่มีข้อมูลอนุมัติ = ไม่มีอะไรให้เทียบ ห้ามขึ้นแถวลอย ๆ"""
        self.assertEqual(self._rows({"cover": "thai", "signature": "thai",
                                     "chapter": "thai"}, program_language=""), [])

    def test_every_word_the_table_shows_has_an_english_translation(self):
        """ช่องในตารางแปลด้วย TR (.tr-dyn) ถ้าไม่มีกฎ รายงานอังกฤษจะเหลือคำไทยค้าง"""
        report_html = (Path(checker_module.__file__).parent
                       / "templates" / "report.html").read_text(encoding="utf-8")
        for phrase in ("^ภาษาที่เขียน$", "^ข้อมูลอนุมัติ$", "^ในไฟล์รูปเล่ม$",
                       "^ระบบอ่านภาษาจากไฟล์ไม่ได้$", "^ภาษาไทย$", "^ภาษาอังกฤษ$",
                       "ในส่วน"):
            self.assertIn(phrase, report_html, phrase)


class TheDocumentTypeMustMatchTheApprovedOne(unittest.TestCase):
    """ประเภทเล่มที่เล่มเขียนไว้ต้องตรงกับที่ได้รับอนุมัติ (เจ้าหน้าที่สั่ง ก.ย. 2569 "ให้ฟ้องด้วย")

    เล่ม 6838776 TMCT/M: eThesis อนุมัติเป็นสารนิพนธ์ แต่เล่มเขียน INDEPENDENT STUDY ทั้งหน้าปก
    หน้าลงนามสองหน้า และบทคัดย่อ ช่องประเภทเล่มถูกเปลี่ยนให้ตรงกับเล่ม ระบบจึงไม่ฟ้องเลย
    ถ้าไม่เปลี่ยนช่อง ได้แดงสองข้อซ้อนกัน และข้อหนึ่งบอกว่าปก "ขาด A THEMATIC PAPER"
    """

    # ข้อความจริงของเล่ม M.C.T.M. (เล่มทดสอบ.pdf) ตามที่ระบบอ่านได้ ตัดเหลือบรรทัดที่เกี่ยวข้อง
    COVER = ("COMMUNITY-ACQUIRED SEPSIS IN UDON THANI:\nA RETROSPECTIVE STUDY\nKOTARO TASAKI\n"
             "AN INDEPENDENT STUDY SUBMITTED IN PARTIAL FULFILLMENT\n"
             "OF THE REQUIREMENTS FOR THE DEGREE OF\nMASTER OF CLINICAL TROPICAL MEDICINE\n"
             "FACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\n2026\nCOPYRIGHT OF MAHIDOL UNIVERSITY")
    SIG1 = ("i\nIndependent study\nentitled\nCOMMUNITY-ACQUIRED SEPSIS IN UDON THANI: A RETROSPECTIVE\n"
            "STUDY\nwas submitted to the Faculty of Graduate Studies, Mahidol University\n"
            "Independent study Advisory Committees\nMajor Advisor")
    SIG2 = "ii\nIndependent study\nentitled\nIndependent study Examination Committees"
    ABSTRACT = ("iv\nKOTARO TASAKI 6838776 TMCT/M\nMASTER OF CLINICAL TROPICAL MEDICINE\n"
                "INDEPENDENT STUDY ADVISORY COMMITTEE: WIRONGRONG CHIERAKUL,\n"
                "ABSTRACT\nThe primary objective of this study is to determine the proportion")
    SPOTS = [("หน้าปก", COVER), ("หน้าลงนาม 1 (หน้า i)", SIG1),
             ("หน้าลงนาม 2 (หน้า ii)", SIG2), ("บทคัดย่ออังกฤษ (หน้า iv)", ABSTRACT)]

    def test_every_template_spot_is_read(self):
        read = checker_module.doc_types_printed
        self.assertEqual(read(self.COVER), [("INDEPENDENT STUDY", "INDEPENDENT STUDY")])
        self.assertEqual([t for t, _ in read(self.SIG1)], ["INDEPENDENT STUDY"] * 2)
        self.assertEqual([t for t, _ in read(self.SIG2)], ["INDEPENDENT STUDY"] * 2)
        self.assertEqual(read(self.ABSTRACT), [("INDEPENDENT STUDY", "INDEPENDENT STUDY")])
        # บรรทัดจริงของเล่มอื่น (repo 1-3, เล่มที่ 1-4) ทั้งสามประเภทและทั้งสองภาษา
        for line, want in (("A THEMATIC PAPER SUBMITTED IN PARTIAL FULFILLMENT OF", "THEMATIC PAPER"),
                           ("Thematic paper Examination Committees", "THEMATIC PAPER"),
                           ("THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D., NITAYA", "THESIS"),
                           ("Thesis", "THESIS"),
                           ("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", "THESIS"),
                           ("คณะกรรมการที่ปรึกษาสารนิพนธ์: ยอด สุขะมงคล, ปร.ด.", "THEMATIC PAPER"),
                           ("คณะกรรมการสอบวิทยานิพนธ์", "THESIS"),
                           ("วิทยานิพนธ์", "THESIS")):
            self.assertEqual([t for t, _ in read(line)], [want], line)

    def test_words_outside_the_template_spots_do_not_count(self):
        """เนื้อความเขียน "this thesis" / "this dissertation" ได้ตามปกติ"""
        read = checker_module.doc_types_printed
        for line in ("The objective of this thesis is to describe sepsis in Udon Thani.",
                     "This independent study was conducted at Udon Thani Hospital.",
                     "The findings of this dissertation suggest a collaborative model.",
                     "วิทยานิพนธ์ฉบับนี้ศึกษาการจัดการภาครัฐ",
                     "A THESIS ON SEPSIS IN RURAL THAILAND"):
            self.assertEqual(read(line), [], line)

    def test_dissertation_in_a_template_spot_is_a_wrong_type(self):
        """เล่มที่ 4 (ป.เอก หลักสูตรไทย) เขียน "DISSERTATION ADVISORY COMMITTEE" ในบทคัดย่ออังกฤษ

        เจ้าหน้าที่ยืนยัน (ก.ย. 2569) ว่าต้องเป็น THESIS "ต้องแก้ไข" — ปริญญาเอกก็เป็น THESIS /
        วิทยานิพนธ์ เดิมระบบไม่นับ DISSERTATION เป็นประเภทใดจึงไม่ฟ้อง
        """
        read = checker_module.doc_types_printed
        self.assertEqual([t for t, _ in read("DISSERTATION ADVISORY COMMITTEE: SIRIPORN YAMNILL, Ph.D.")],
                         ["DISSERTATION"])
        self.assertEqual([t for t, _ in read("A DISSERTATION SUBMITTED IN PARTIAL FULFILLMENT")],
                         ["DISSERTATION"])
        self.assertEqual([t for t, _ in read("คณะกรรมการที่ปรึกษาดุษฎีนิพนธ์: ศิริพร แย้มนิล")],
                         ["DISSERTATION"])
        spots = [("หน้าลงนาม 1 (หน้า ข)", "วิทยานิพนธ์\nคณะกรรมการที่ปรึกษาวิทยานิพนธ์"),
                 ("บทคัดย่อไทย (หน้า ง)", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์ : ศิริพร แย้มนิล, Ph.D."),
                 ("บทคัดย่ออังกฤษ (หน้า ฉ)",
                  "DISSERTATION ADVISORY COMMITTEE: SIRIPORN YAMNILL, Ph.D., SRISOMBAT CHOKPRAJAKCHAT,")]
        rows, issues, _cover = checker_module.doc_type_check("THESIS", "thai", spots)
        self.assertEqual(len(issues), 1)
        zone, location, found, expected, _fix = issues[0]
        self.assertEqual((zone, location), ("RED", "บทคัดย่ออังกฤษ (หน้า ฉ)"))
        self.assertEqual(found, 'ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า "DISSERTATION"')
        # หน้านั้นเป็นภาษาอังกฤษ ต้องแก้เป็น THESIS ไม่ใช่ "วิทยานิพนธ์" ตามภาษาของเล่ม
        self.assertEqual(expected, 'ประเภทเล่มที่ได้รับอนุมัติคือ "วิทยานิพนธ์" ต้องแก้ทุกจุดเป็น "THESIS"')
        self.assertEqual([r[1] for r in rows], ["fail", "pass", "pass", "fail"])

    def test_the_fix_follows_the_language_of_each_page(self):
        """เล่มไทยที่เขียนผิดทั้งหน้าไทยและหน้าอังกฤษ ต้องบอกทั้งสองคำ"""
        spots = [("บทคัดย่อไทย (หน้า ง)", "คณะกรรมการที่ปรึกษาสารนิพนธ์: ยอด สุขะมงคล"),
                 ("บทคัดย่ออังกฤษ (หน้า จ)", "THEMATIC PAPER ADVISORY COMMITTEE: YOD SUKAMONGKOL")]
        _rows, issues, _cover = checker_module.doc_type_check("THESIS", "thai", spots)
        self.assertEqual(issues[0][2], 'ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า "สารนิพนธ์" และ "THEMATIC PAPER"')
        self.assertEqual(issues[0][3], 'ประเภทเล่มที่ได้รับอนุมัติคือ "วิทยานิพนธ์" '
                                       'ต้องแก้ทุกจุดเป็น "วิทยานิพนธ์" หรือ "THESIS" ตามภาษาของหน้า')

    def test_the_mctm_book_gets_one_item_that_lists_every_place(self):
        rows, issues, cover_type = checker_module.doc_type_check(
            "THEMATIC PAPER", "international", self.SPOTS)
        self.assertEqual([i[0] for i in issues], ["RED"])
        _zone, location, found, expected, fix = issues[0]
        self.assertEqual(location, "หน้าปก, หน้าลงนาม 1 (หน้า i), หน้าลงนาม 2 (หน้า ii) "
                                   "และ บทคัดย่ออังกฤษ (หน้า iv)")
        self.assertEqual(found, 'ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า "INDEPENDENT STUDY"')
        self.assertTrue(expected.startswith(
            'ประเภทเล่มที่ได้รับอนุมัติคือ "THEMATIC PAPER" ต้องแก้ทุกจุดเป็น "THEMATIC PAPER"'))
        self.assertIn('"A THEMATIC PAPER SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS '
                      'FOR THE DEGREE OF"', expected)
        self.assertEqual([r[1] for r in rows], ["fail"] * 5)
        self.assertEqual(rows[0], ("ข้อมูลอนุมัติ", "fail", '"THEMATIC PAPER"'))
        self.assertEqual(rows[2], ("หน้าลงนาม 1 (หน้า i)", "fail", '"Independent study"'))
        self.assertEqual(cover_type, "INDEPENDENT STUDY")

    def test_the_cover_wording_is_not_reported_a_second_time(self):
        """ของเดิมได้ข้อที่สองบอกว่าปก 'ขาด "A THEMATIC PAPER"' ทั้งที่ปกเขียน AN INDEPENDENT STUDY"""
        _rows, _issue, cover_type = checker_module.doc_type_check(
            "THEMATIC PAPER", "international", self.SPOTS)

        def missing_type_text(doc_type):
            items = dict(checker_module.cover_required_items(doc_type, "international"))
            return checker_module.norm(items["ข้อความประเภทงาน"]) not in checker_module.norm(self.COVER)

        self.assertFalse(missing_type_text(cover_type))
        # ควบคุมเชิงลบ — เทียบกับประเภทที่อนุมัติแทน ข้อซ้อนกลับมา
        self.assertTrue(missing_type_text("THEMATIC PAPER"))

    def test_a_book_of_the_approved_type_passes(self):
        rows, issues, cover_type = checker_module.doc_type_check(
            "INDEPENDENT STUDY", "international", self.SPOTS)
        self.assertEqual(issues, [])
        self.assertEqual([r[1] for r in rows], ["pass"] * 5)
        self.assertEqual(cover_type, "INDEPENDENT STUDY")

    def test_one_wrong_page_is_still_caught(self):
        """ปกถูกแต่หน้าลงนามยังเขียนประเภทเก่า — ต้องบอกเฉพาะหน้าที่ผิด"""
        spots = [("หน้าปก", self.COVER.replace("AN INDEPENDENT STUDY", "A THEMATIC PAPER")),
                 ("หน้าลงนาม 1 (หน้า i)", self.SIG1)]
        rows, issues, cover_type = checker_module.doc_type_check("THEMATIC PAPER", "international", spots)
        self.assertEqual(issues[0][1], "หน้าลงนาม 1 (หน้า i)")
        self.assertNotIn("หน้าปกต้องเป็น", issues[0][3])
        self.assertEqual(cover_type, "THEMATIC PAPER")
        self.assertEqual([r[1] for r in rows], ["fail", "pass", "fail"])

    def test_a_thai_book_is_told_in_thai_words(self):
        spots = [("หน้าปก", "สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"),
                 ("บทคัดย่อไทย (หน้า ง)", "คณะกรรมการที่ปรึกษาสารนิพนธ์: คนางค์ คันธมธุรพจน์")]
        _rows, issues, _cover = checker_module.doc_type_check("THESIS", "thai", spots)
        self.assertEqual(issues[0][2], 'ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า "สารนิพนธ์"')
        self.assertIn('ต้องแก้ทุกจุดเป็น "วิทยานิพนธ์"', issues[0][3])
        self.assertIn('"วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"', issues[0][3])

    def test_no_approved_type_means_nothing_to_compare(self):
        self.assertEqual(checker_module.doc_type_check("", "international", self.SPOTS), ([], [], ""))

    def _issue(self, rule_id="FORM.DOC_TYPE"):
        _rows, [(_zone, location, found, expected, fix)], _cover = checker_module.doc_type_check(
            "THEMATIC PAPER", "international", self.SPOTS)
        return {"rule_id": rule_id, "part": "front_matter", "location": location,
                "found": found, "expected": expected, "fix": fix}

    def test_the_summary_keeps_the_whole_instruction(self):
        """ค่าท้ายประโยคคือข้อความบนปกอย่างเดียว ถ้าดึงไป สรุปจะบอกแค่ให้แก้ปก"""
        self.assertEqual(checker_module._corrected_value(self._issue()), "")
        # ควบคุมเชิงลบ — รหัสกฎอื่นถูกดึงค่าท้ายประโยค
        self.assertIn("A THEMATIC PAPER SUBMITTED",
                      checker_module._corrected_value(self._issue("FORM.APPROVED_MATCH")))

    def test_it_is_filed_under_the_cover_as_an_approved_data_mismatch(self):
        self.assertEqual(checker_module.summary_section(self._issue()), "หน้าปก")
        self.assertEqual(checker_module.classify(self._issue()), "ไม่ตรงข้อมูลอนุมัติ")
        # ควบคุมเชิงลบ — ถ้าเดาจากคำ ตกหมวดโครงสร้างเล่ม
        self.assertNotEqual(checker_module.classify(self._issue(None)), "ไม่ตรงข้อมูลอนุมัติ")

    def test_run_check_uses_it_and_the_old_item_is_gone(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('approved_type, program_language, type_spots, A.get("doc_type_ethesis", ""))',
                      source)
        self.assertIn('rep.add_verification("ประเภทเล่ม", where, status, detail)', source)
        self.assertIn("cover_required_items(cover_type, program_language)", source)
        self.assertIn('"FORM.DOC_TYPE")', source)
        self.assertNotIn('f"เล่มเป็น {doc_type}"', source)
        import ethesis_rules
        self.assertIn("FORM.DOC_TYPE", ethesis_rules.RULE_CATALOG)

    def test_the_check_follows_the_type_staff_selected(self):
        """"ถ้าข้อมูลที่อ่านมา แล้วเจ้าหน้าที่เปลี่ยนด้วยมือ ให้เชื่อเจ้าหน้าที่" (เจ้าหน้าที่ ก.ย. 2569)

        เล่ม 6237950 PHPH/M: ไฟล์ eThesis อ่านได้ "วิทยานิพนธ์" เจ้าหน้าที่แจ้งว่าเป็นสารนิพนธ์
        ต้องตรวจตามแนวสารนิพนธ์ ค่าที่อ่านจากไฟล์เป็นข้อมูลประกอบเท่านั้น ไม่เอามาตัดสินเล่ม
        """
        rows, issues, _cover = checker_module.doc_type_check(
            "INDEPENDENT STUDY", "international", self.SPOTS, ethesis_type="THEMATIC PAPER")
        # เล่มเขียน INDEPENDENT STUDY ตรงกับที่เจ้าหน้าที่เลือก = ผ่าน แม้ไฟล์จะเขียนคนละอย่าง
        self.assertEqual(issues, [])
        self.assertEqual(rows[0], ("ข้อมูลอนุมัติ", "pass", '"INDEPENDENT STUDY"'))
        self.assertEqual(rows[1], ("ไฟล์ eThesis", "skipped",
                                   '"THEMATIC PAPER" — ระบบตรวจตามประเภทที่เจ้าหน้าที่เลือก'))
        self.assertEqual({r[1] for r in rows[2:]}, {"pass"})

    def test_the_book_is_judged_against_the_selected_type(self):
        """ควบคุมเชิงลบของข้อบน — เลือกคนละอย่างกับเล่ม ต้องได้แดงตามค่าที่เลือก"""
        _rows, issues, _cover = checker_module.doc_type_check(
            "THEMATIC PAPER", "international", self.SPOTS, ethesis_type="INDEPENDENT STUDY")
        self.assertEqual([i[0] for i in issues], ["RED"])
        self.assertIn('ต้องแก้ทุกจุดเป็น "THEMATIC PAPER"', issues[0][3])

    def test_a_file_that_agrees_with_the_selection_adds_no_row(self):
        self.assertEqual(
            checker_module.doc_type_check("THEMATIC PAPER", "international", self.SPOTS,
                                          ethesis_type="THEMATIC PAPER"),
            checker_module.doc_type_check("THEMATIC PAPER", "international", self.SPOTS))

    def test_every_new_line_has_an_english_translation(self):
        report_html = (Path(checker_module.__file__).parent
                       / "templates" / "report.html").read_text(encoding="utf-8")
        for phrase in ("^ไฟล์ eThesis$", "— ระบบตรวจตามประเภทที่เจ้าหน้าที่เลือก",
                       'หรือ ("[^"]+") ตามภาษาของหน้า$',
                       "^ประเภทเล่ม$", "^ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า ",
                       "^ประเภทเล่มที่ได้รับอนุมัติคือ ", "โดยหน้าปกต้องเป็น",
                       "^ตรวจว่าประเภทเล่มในไฟล์ eThesis ถูกต้อง"):
            self.assertIn(phrase, report_html, phrase)


class EveryFormFieldThatTheBookPrintsIsCompared(unittest.TestCase):
    """"ถ้าในแบบฟอร์มที่กรอก/ดึงมาจากระบบ กับในเล่มไม่ตรงกันก็ต้องแจ้ง" (เจ้าหน้าที่ ก.ย. 2569)

    ตรวจทุกช่องในแบบฟอร์มกับเล่มจริงสามเล่ม (repo 1-3) โดยเปลี่ยนค่าให้ผิดทีละช่อง เจอสามจุดที่
    ฟอร์มกับเล่มไม่ตรงแล้วระบบไม่แจ้งหรือแจ้งผิดเรื่อง เทสต์ชุดนี้ใช้ข้อความจริงจากเล่มเหล่านั้น
    """

    # repo 1 หน้าบทคัดย่อ: เล่มพิมพ์รหัสถูก ส่วนแบบฟอร์มกรอกผิดหลักแรก
    ABSTRACT = "PIYAORN CHORNCHOEM 6136017 TMTM/D\nDOCTOR OF PHILOSOPHY (TROPICAL MEDICINE)"

    def test_a_different_but_readable_id_is_a_mismatch_not_font_damage(self):
        """เดิมได้การ์ดส้ม "ระบบอ่านรหัสไม่ออก เพราะฟอนต์" ซึ่งปิดข้อแดง "รหัสไม่ตรง" ไปด้วย"""
        self.assertEqual(checker_module.unreadable_id_digits(
            self.ABSTRACT, "7136017 TMTM/D", ("PIYAORN CHORNCHOEM",)), "")
        # ควบคุมเชิงลบ — ตัวเลขที่ฟอนต์ทำเพี้ยนเป็นตัวอักษร ยังนับเป็นฟอนต์เพี้ยนตามเดิม
        self.assertEqual(checker_module.unreadable_id_digits(
            self.ABSTRACT.replace("6136017", "JKLMNOP"), "7136017 TMTM/D",
            ("PIYAORN CHORNCHOEM",)), "JKLMNOP")

    # repo 3 แถวล่างของหน้าลงนาม 1 ตามลำดับการอ่าน (signature_committee_slots) — พิมพ์
    # "มหาบัณทิต" ฑ เป็น ท
    THAI_CHAIR = ("ศาสตราจารย์ ฉัตรเฉลิม อิศรางกูร ณ อยุธยา, ปร.ด. (เทคนิคการแพทย์) คณบดี "
                  "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ผู้ช่วยศาสตราจารย์ สุภาภรณ์ สงค์ประชา, "
                  "ศษ.ด. (สิ่งแวดล้อมศึกษา) ประธานหลักสูตร ศิลปศาสตรมหาบัณทิต "
                  "สาขาวิชาสังคมศาสตร์สิ่งแวดล้อม คณะสังคมศาสตร์และมนุษยศาสตร์ มหาวิทยาลัยมหิดล")

    def _chair(self, bottom, degree_field, degree, english=False):
        rep = Report()
        _check_signature_institution(rep, "advisory", bottom, {degree_field: degree}, english)
        return [i["found"] for i in rep.zones["RED"] + rep.zones["ORANGE"]]

    def test_the_degree_name_in_the_programme_chair_box_is_checked(self):
        found = self._chair(self.THAI_CHAIR, "degree_cover_th", "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)")
        self.assertEqual(len(found), 1)
        # อัปเดต 1.7: ข้อเดียว "ระบุชื่อหลักสูตรผิด" ไม่มีบรรทัด "เขียนว่า …" (ถ้อยคำเจ้าของ 27 ต.ค. 2569)
        self.assertIn("ระบุชื่อหลักสูตรผิด", found[0])
        # ควบคุมเชิงบวก — สะกดถูกแล้วไม่ฟ้อง
        self.assertEqual(self._chair(self.THAI_CHAIR.replace("มหาบัณทิต", "มหาบัณฑิต"),
                                     "degree_cover_th", "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)"), [])

    def test_english_programme_chair_boxes_of_the_real_books_pass(self):
        """ช่องประธานหลักสูตรของเล่มอังกฤษทุกเล่มที่มี พิมพ์ "Doctor of Philosophy Program in ..." """
        for bottom, degree in (
                ("Ph.D. (Medical Technology) Dean Faculty of Graduate Studies, Mahidol University "
                 "Program Director Doctor of Philosophy Program in Tropical Medicine (International "
                 "Program) Faculty of Tropical Medicine Mahidol University",
                 "DOCTOR OF PHILOSOPHY (TROPICAL MEDICINE)"),
                ("Dean Faculty of Graduate Studies, Mahidol University Assoc. Prof. Supaporn Kiattisin, "
                 "Ph.D. (Electrical and Computer Engineering) Program Director Master of Science "
                 "Program in Information Technology Management Faculty of Engineering Mahidol University",
                 "MASTER OF SCIENCE (INFORMATION TECHNOLOGY MANAGEMENT)"),
                ("Ph.D. (Medical Technology) Dean Faculty of Graduate Studies, Mahidol University "
                 "Program Director Master of Clinical Tropical Medicine Faculty of Tropical Medicine "
                 "Mahidol University",
                 "MASTER OF CLINICAL TROPICAL MEDICINE")):
            self.assertEqual(self._chair(bottom, "degree_cover_en", degree, english=True), [], degree)

    def test_a_missing_programme_line_is_one_item_not_two(self):
        """ทั้งบรรทัดหลักสูตรหายไป = ข้อเดียว (อัปเดต 1.7: ข้อชื่อหลักสูตรเต็มแทนข้อชื่อสาขา + ข้อชื่อปริญญา)"""
        found = self._chair("บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ประธานหลักสูตร", "degree_cover_th",
                            "ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)")
        self.assertEqual(len(found), 1)
        self.assertIn("ระบุชื่อหลักสูตรผิด", found[0])

    def test_free_mode_still_compares_the_format(self):
        """โหมด free ใช้รูปแบบตามที่เลือกตรวจต่อ เดิมจึงไม่เคยเทียบกับเล่ม — ต้องแจ้งเป็นสีส้ม"""
        source = inspect.getsource(checker_module.run_check)
        start = source.index('if chapters_mode == "free" and A.get("format")')
        block = source[start:start + 900]
        self.assertIn('resolve_option(body_ch, None, "strict")', block)
        self.assertIn('rep.add("ORANGE", "body", "โครงบท"', block)
        # ดูรูปแบบจากชื่อบทที่ 1 — เล่มที่หาบทที่ 1 ไม่เจอ ห้ามเดา
        self.assertIn("any(c[0] == 1 for c in body_ch)", block)
        # ควบคุม — resolve_option แบบ strict ดูจากเล่มจริง ไม่ใช่ค่าที่เลือก
        opt2 = [(1, "SUMMARY", 0, "1", "")]
        self.assertEqual(checker_module.resolve_option(opt2, {"format": "1"}, "free"), 1)
        self.assertEqual(checker_module.resolve_option(opt2, None, "strict"), 2)


class TheAbstractCommitteeHeadingFollowsTheTemplate(unittest.TestCase):
    """หัวข้อรายชื่อกรรมการที่ปรึกษาบนหน้าบทคัดย่อ ต้องตรง template ทุกตัวอักษร

    เล่มจริง 6237950 PHPH/M (เจ้าหน้าที่ส่งภาพหน้าจอ ก.ย. 2569 "ระบบไม่จับข้อความ
    คณะกรรมการที่ปรึกษาวิทยานิพนธ์") พิมพ์ "คณะกรรมคณะกรรมการที่ปรึกษา" — "คณะกรรม" ซ้ำ
    และขาดคำว่า "วิทยานิพนธ์" ระบบไม่ฟ้องสักข้อ เพราะตัวจับหัวข้อยอมรับ "คณะกรรมการที่ปรึกษา"
    ตามด้วยอะไรก็ได้ และเมื่อหาหัวข้อไม่เจอ (หน้านี้ไม่มี ":" ด้วย) ก็ข้ามการตรวจทั้งก้อนเงียบ ๆ
    """

    # ข้อความตามหน้าจอที่เจ้าหน้าที่ส่งมา
    PAGE = ("ง\n"
            "ศิริมา  ไทพิทักษ์ 6237950 PHPH/M\n"
            "วท.ม (สาธารณสุขศาสตร์)\n"
            "คณะกรรมคณะกรรมการที่ปรึกษา พร้อมลักษณ์  สรรพ่อค้า, วท.ด., ฉัตรภา  หัตถโกศล, ส.ด.\n"
            "บทคัดย่อ")
    OK = PAGE.replace("คณะกรรมคณะกรรมการที่ปรึกษา", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์:")

    def _run(self, page, doc_type="THESIS", english=False):
        rep = Report()
        checker_module._report_abstract_committee_heading(
            rep, page, doc_type, english, "บทคัดย่อไทย (หน้า ง)")
        return [(i["found"], i["expected"]) for i in rep.zones["RED"]]

    def test_the_template_wording_comes_from_the_document_type(self):
        heading = checker_module.abstract_committee_heading
        self.assertEqual(heading("THESIS", False), "คณะกรรมการที่ปรึกษาวิทยานิพนธ์")
        self.assertEqual(heading("THEMATIC PAPER", False), "คณะกรรมการที่ปรึกษาสารนิพนธ์")
        self.assertEqual(heading("THESIS", True), "THESIS ADVISORY COMMITTEE")
        self.assertEqual(heading("INDEPENDENT STUDY", True), "INDEPENDENT STUDY ADVISORY COMMITTEE")
        self.assertEqual(heading("", False), "")

    def test_the_book_from_the_photo_is_reported(self):
        found, expected = self._run(self.PAGE)[0]
        self.assertEqual(found, 'หัวข้อรายชื่อคณะกรรมการที่ปรึกษาเขียนว่า "คณะกรรมคณะกรรมการที่ปรึกษา"')
        self.assertEqual(expected, 'ต้องเป็น "คณะกรรมการที่ปรึกษาวิทยานิพนธ์"')

    def test_a_correct_heading_passes(self):
        """ควบคุมเชิงบวก — เล่มที่พิมพ์ถูกต้องห้ามถูกฟ้อง"""
        self.assertEqual(self._run(self.OK), [])
        for heading in ("คณะกรรมการที่ปรึกษาวิทยานิพนธ์ : ศิริพร แย้มนิล, Ph.D.",   # เล่มที่ 4 เว้นวรรคหน้า :
                        "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ คันธมธุรพจน์, PhD."):
            self.assertEqual(self._run(self.PAGE.replace(
                "คณะกรรมคณะกรรมการที่ปรึกษา พร้อมลักษณ์  สรรพ่อค้า, วท.ด., ฉัตรภา  หัตถโกศล, ส.ด.",
                heading)), [], heading)

    def test_a_missing_heading_says_so(self):
        found, _expected = self._run(self.PAGE.replace("คณะกรรมคณะกรรมการที่ปรึกษา ", ""))[0]
        self.assertEqual(found, "ไม่พบหัวข้อรายชื่อคณะกรรมการที่ปรึกษาบนหน้านี้")

    def test_the_english_page_is_checked_too(self):
        page = ("iv\nKOTARO TASAKI 6838776 TMCT/M\n"
                "THESIS ADVISORY COMMITEE: WIRONGRONG CHIERAKUL, M.D., Ph.D.\nABSTRACT")
        found, expected = self._run(page, english=True)[0]
        self.assertIn('เขียนว่า "THESIS ADVISORY COMMITEE"', found)
        self.assertIn('ต่างที่ "COMMITEE" ต้องเป็น "COMMITTEE"', found)
        self.assertEqual(expected, 'ต้องเป็น "THESIS ADVISORY COMMITTEE"')

    def test_a_heading_naming_another_document_type_is_left_to_the_type_rule(self):
        """"คณะกรรมการที่ปรึกษาสารนิพนธ์" ในเล่มวิทยานิพนธ์ = ข้อ FORM.DOC_TYPE ไม่ฟ้องซ้ำที่นี่"""
        page = self.PAGE.replace("คณะกรรมคณะกรรมการที่ปรึกษา", "คณะกรรมการที่ปรึกษาสารนิพนธ์:")
        self.assertEqual(self._run(page), [])
        self.assertEqual([t for t, _ in checker_module.doc_types_printed(page)], ["THEMATIC PAPER"])

    def test_only_the_first_abstract_page_needs_the_heading(self):
        """หน้าต่อของบทคัดย่อไม่มีหัวข้อเป็นปกติ — ต้องไม่ฟ้องหน้าที่สอง"""
        source = inspect.getsource(checker_module._check_abstract_committees)
        self.assertIn("if ai == page_list[0]:", source)
        self.assertIn("_report_abstract_committee_heading(", source)

    def test_run_check_passes_the_approved_document_type(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('pages, page_ref, A.get("doc_type", ""))', source)

    def test_every_new_line_has_an_english_translation(self):
        report_html = (Path(checker_module.__file__).parent
                       / "templates" / "report.html").read_text(encoding="utf-8")
        for phrase in ("^ไม่พบหัวข้อรายชื่อคณะกรรมการที่ปรึกษาบนหน้านี้$",
                       "หัวข้อรายชื่อคณะกรรมการที่ปรึกษาเขียนว่า",
                       "^แก้ข้อความหัวข้อให้ตรง template ทุกตัวอักษร$"):
            self.assertIn(phrase, report_html, phrase)


class TitleLanguageComesFromTheSystemDataOnly(unittest.TestCase):
    """ชื่อเรื่องสองภาษาต้องเอาจากข้อมูลระบบ (eThesis/บฑ.1) ไม่ใช่เดาจากหน้ากระดาษ

    กฎ "หน้านี้ต้องไม่มีชื่อเรื่องอีกภาษา" สั่งให้ลบข้อความออกจากเล่ม ถ้าเดาเองว่า
    ข้อความไหนคือชื่อเรื่องแล้วเดาผิด จะสั่งให้นักศึกษาลบข้อความที่ถูกต้องทิ้ง
    """

    TH = "การพัฒนาระบบ RFID สำหรับการจัดการคลังสินค้า"
    EN = "DEVELOPMENT OF AN RFID SYSTEM FOR WAREHOUSE MANAGEMENT"

    def test_each_field_is_read_by_its_own_label(self):
        A = {"title_th": self.TH, "title_en": self.EN}
        self.assertEqual(checker_module.approved_title(A, "thai"), self.TH)
        self.assertEqual(checker_module.approved_title(A, "en"), self.EN)

    def test_a_dash_is_not_a_thai_title(self):
        """หลักสูตรนานาชาติกรอกช่องชื่อเรื่องภาษาไทยเป็นขีด (เล่มทดสอบที่ 1)"""
        self.assertEqual(checker_module.approved_title({"title_th": "-"}, "thai"), "")

    def test_an_empty_or_missing_field_is_not_used(self):
        self.assertEqual(checker_module.approved_title({"title_th": ""}, "thai"), "")
        self.assertEqual(checker_module.approved_title({}, "en"), "")

    def test_fields_filled_in_the_wrong_language_are_not_used(self):
        """ถ้าข้อมูลระบบสลับช่องกันไว้ ให้ข้ามดีกว่าเทียบผิดช่องแล้วฟ้องมั่ว"""
        swapped = {"title_th": self.EN, "title_en": self.TH}
        self.assertEqual(checker_module.approved_title(swapped, "thai"), "")
        self.assertEqual(checker_module.approved_title(swapped, "en"), "")


class ThaiTitlesMayContainEnglishLetters(unittest.TestCase):
    """ชื่อเรื่องไทยมีอักษรอังกฤษปนได้ ต้องไม่ถูกนับเป็นชื่อเรื่องภาษาอังกฤษ

    เจ้าหน้าที่เตือนไว้ตรง ๆ (ก.ย. 2569) ว่าหัวข้อไทยบางหัวข้อมีตัวอักษรภาษาอังกฤษ
    ผสมอยู่ — ชื่อเทคโนโลยี ตัวย่อ ชื่อสารเคมี ตัวชี้ขาดจึงเป็น "มีอักษรไทยไหม"
    ไม่ใช่ "มีอักษรอังกฤษไหม" เพราะชื่อเรื่องภาษาอังกฤษไม่มีอักษรไทยปนเลยสักตัว
    แต่ชื่อเรื่องไทยมีอักษรอังกฤษปนได้เกินครึ่งบรรทัด

    ชื่อเรื่องไทยแบบนี้ไปคล้ายชื่อเรื่องภาษาอังกฤษของตัวเองเสมอ วัดคะแนนตอนไม่กรอง
    ภาษาได้ 0.53-0.74 แล้วแต่เล่ม ซึ่งคาบเกี่ยวและข้ามเกณฑ์ 0.6 ได้จริง
    """

    TH = "ผลของ machine learning based clinical decision support system ต่อการวินิจฉัย"
    EN = ("EFFECT OF A MACHINE LEARNING BASED CLINICAL DECISION SUPPORT SYSTEM "
          "ON DIAGNOSIS")
    OTHER_TH = "การศึกษา COVID-19 mRNA vaccine booster ในผู้สูงอายุ"
    COVER = ("วิทยานิพนธ์@ผลของ machine learning based clinical decision support "
             "system ต่อการวินิจฉัย@นางสาวสมหญิง ดีงาม@"
             "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล").replace("@", NEWLINE)

    def test_a_title_that_is_mostly_english_letters_is_still_thai(self):
        for thai in (self.TH, self.OTHER_TH):
            self.assertEqual(checker_module.title_script(thai), "thai")
        self.assertEqual(checker_module.title_script(self.EN), "en")

    def test_the_thai_cover_is_not_accused_of_carrying_the_english_title(self):
        self.assertEqual(checker_module.title_printed_on_page(self.COVER, self.EN), "")

    def test_without_the_language_filter_that_same_cover_is_accused(self):
        """ควบคุมเชิงลบ: ถ้าไม่แยกภาษาก่อนเทียบ หน้าปกไทยที่ถูกต้องจะโดนฟ้อง"""
        with mock.patch.object(checker_module, "title_script", lambda text: "en"):
            self.assertNotEqual(
                checker_module.title_printed_on_page(self.COVER, self.EN), "")

    def test_the_english_title_really_added_is_still_found(self):
        """กรองภาษาแล้วต้องยังจับของจริงได้ ไม่ใช่ปิดกฎทิ้ง"""
        cover = self.COVER + NEWLINE + self.EN
        self.assertIn("MACHINE LEARNING",
                      checker_module.title_printed_on_page(cover, self.EN))


class CoverAndSignatureCarryOneTitleLanguage(unittest.TestCase):
    """หน้าปกและหน้าลงนามต้องมีชื่อเรื่องภาษาเดียว ตามภาษาของเล่ม

    เกณฑ์ตัดสินวัดจากเล่มจริงสามเล่ม (นานาชาติ / ไทย-อังกฤษ / ไทย): หน้าที่ไม่มี
    ชื่อเรื่องอีกภาษาได้คะแนนสูงสุด 0.21 หน้าที่พิมพ์ไว้จริงได้ 0.69 ขึ้นไป
    """

    TH = "การมีส่วนร่วมของประชาชนในการประเมินผลกระทบสิ่งแวดล้อมของโครงการปิโตรเลียม"
    EN = ("PUBLIC PARTICIPATION IN ENVIRONMENTAL IMPACT ASSESSMENT "
          "OF PETROLEUM DEVELOPMENT PROJECTS")
    TH_TAIL = ("นายสมชาย ใจดี@วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร@"
               "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล@ลิขสิทธิ์ของมหาวิทยาลัยมหิดล")
    EN_TAIL = ("SOMCHAI JAIDEE@A THESIS SUBMITTED IN PARTIAL FULFILLMENT@"
               "FACULTY OF GRADUATE STUDIES@MAHIDOL UNIVERSITY@"
               "COPYRIGHT OF MAHIDOL UNIVERSITY")

    def page(self, *blocks):
        return NEWLINE.join(blocks).replace("@", NEWLINE)

    def test_a_thai_cover_with_only_the_thai_title_is_clean(self):
        cover = self.page(self.TH, self.TH_TAIL)
        self.assertEqual(checker_module.title_printed_on_page(cover, self.EN), "")

    def test_an_english_cover_with_only_the_english_title_is_clean(self):
        cover = self.page(self.EN, self.EN_TAIL)
        self.assertEqual(checker_module.title_printed_on_page(cover, self.TH), "")

    def test_an_english_title_added_to_a_thai_cover_is_reported(self):
        cover = self.page(self.TH, self.EN, self.TH_TAIL)
        self.assertIn("PUBLIC PARTICIPATION",
                      checker_module.title_printed_on_page(cover, self.EN))

    def test_a_thai_title_added_to_an_english_cover_is_reported(self):
        cover = self.page(self.EN, self.TH, self.EN_TAIL)
        self.assertIn("การมีส่วนร่วม",
                      checker_module.title_printed_on_page(cover, self.TH))

    def test_a_title_broken_across_lines_is_still_found(self):
        """ชื่อเรื่องยาวถูกตัดขึ้นหลายบรรทัดเสมอ ต้องรวมบรรทัดก่อนเทียบ"""
        wrapped = "@".join(["PUBLIC PARTICIPATION IN ENVIRONMENTAL",
                            "IMPACT ASSESSMENT OF PETROLEUM",
                            "DEVELOPMENT PROJECTS"])
        cover = self.page(self.TH, wrapped, self.TH_TAIL)
        self.assertNotEqual(checker_module.title_printed_on_page(cover, self.EN), "")

    def test_template_wording_alone_is_not_mistaken_for_the_title(self):
        """หน้าปกอังกฤษมีข้อความ template เต็มหน้า ต้องไม่ถูกนับเป็นชื่อเรื่องไทย"""
        self.assertEqual(
            checker_module.title_printed_on_page(self.page(self.EN_TAIL), self.TH), "")

    def test_the_rule_stays_off_when_the_system_has_no_such_title(self):
        """หลักสูตรนานาชาติไม่มีชื่อเรื่องภาษาไทยในระบบ จึงไม่มีอะไรให้เทียบ"""
        cover = self.page(self.EN, self.EN_TAIL)
        self.assertEqual(
            checker_module.title_printed_on_page(
                cover, checker_module.approved_title({"title_th": "-"}, "thai")), "")


class TitleLanguageFindingsAreNotFiledAsTitleMismatch(unittest.TestCase):
    """ข้อ "หน้านี้มีชื่อเรื่องอีกภาษาอยู่ด้วย" ไม่ใช่ "ชื่อเรื่องไม่ตรง บฑ.1"

    ชื่อเรื่องตรง บฑ.1 ทุกตัวอักษร แต่มีชื่อเรื่องเกินมาอีกอัน วิธีแก้คือลบข้อความออก
    ไม่ใช่ไล่เทียบตัวอักษรกับ บฑ.1
    """

    ISSUE = {"rule_id": "FRONT.TITLE_ONE_LANGUAGE", "location": "หน้าปก",
             "found": "หน้านี้มีชื่อเรื่องภาษาอังกฤษอยู่ด้วย",
             "expected": "เล่มภาษาไทยต้องมีเฉพาะชื่อเรื่องภาษาไทย"}

    def test_the_finding_lands_in_its_own_category(self):
        self.assertEqual(checker_module.classify(self.ISSUE), "ภาษาของชื่อเรื่อง")

    def test_without_the_shortcut_it_looks_like_a_title_mismatch(self):
        """ควบคุมเชิงลบ: ถ้าเดาจากคำ คำว่าชื่อเรื่องจะพาไปหมวดเทียบ บฑ.1"""
        loose = dict(self.ISSUE, rule_id="")
        self.assertEqual(checker_module.classify(loose), "ชื่อเรื่องไม่ตรง บฑ.1")

    def test_the_category_has_an_english_name(self):
        import tools.check_i18n as i18n
        self.assertIn(checker_module.classify(self.ISSUE), i18n.load_catmap())


class CoverPageMustBeTheFirstSheet(unittest.TestCase):
    """หน้าปกต้องอยู่แผ่นแรกของไฟล์เสมอ (เจ้าหน้าที่ยืนยัน ก.ย. 2569)

    เดิมโค้ดถือว่า pages[0] คือหน้าปกเสมอ เล่มที่มีใบปะหน้า ใบรับรอง หรือหน้าว่าง
    มาก่อนจึงถูกตรวจผิดจุดทั้งชุด วัดกับเล่มจริงที่แทรกหน้าเกินไว้หน้าสุด ได้ข้อฟ้อง
    บนหน้าปก 8/8/7 ข้อ โดยไม่มีข้อไหนบอกสาเหตุจริงเลย

    ตัวชี้ขาดคือ "บรรทัดลิขสิทธิ์" ซึ่งวัดจากเล่มจริงทั้งสามเล่ม (นานาชาติ /
    ไทย-อังกฤษ / ไทย) แล้วพบเฉพาะบนแผ่นแรกแผ่นเดียว ส่วนชื่อบัณฑิตวิทยาลัยกับ
    ชื่อมหาวิทยาลัยไปโผล่บนหน้าลงนามและหน้าบทคัดย่อด้วย จึงใช้ชี้ขาดไม่ได้
    """

    TH_COVER = "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\nลิขสิทธิ์ของมหาวิทยาลัยมหิดล"
    EN_COVER = ("FACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\nCOPYRIGHT OF MAHIDOL UNIVERSITY")

    def test_a_normal_book_has_its_cover_on_the_first_sheet(self):
        for cover in (self.TH_COVER, self.EN_COVER):
            self.assertEqual(checker_module.find_cover_page([cover, "ANY", "MORE"]), 0)

    def test_sheets_inserted_before_the_cover_are_found(self):
        for cover in (self.TH_COVER, self.EN_COVER):
            pages = ["ใบรับรอง", "", cover, "CHAPTER I"]
            self.assertEqual(checker_module.find_cover_page(pages), 2)

    def test_a_book_with_no_copyright_line_is_not_guessed(self):
        """ถ้าไม่มีบรรทัดลิขสิทธิ์เลย ห้ามเดา — คืนแผ่นแรกเท่าเดิม

        การเดาผิดอันตรายกว่า และเล่มที่ไม่มีบรรทัดลิขสิทธิ์ถูกฟ้องด้วยกฎ
        ข้อความบังคับบนหน้าปกอยู่แล้ว
        """
        self.assertEqual(checker_module.find_cover_page(["A", "B", "C"]), 0)
        self.assertEqual(checker_module.find_cover_page([]), 0)

    def test_the_signature_page_is_not_mistaken_for_the_cover(self):
        """หน้าลงนามมีชื่อบัณฑิตวิทยาลัยและชื่อมหาวิทยาลัยเหมือนกัน แต่ไม่มีบรรทัดลิขสิทธิ์"""
        sig = "FACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\nTHESIS ENTITLED"
        self.assertEqual(checker_module.find_cover_page([sig, self.EN_COVER]), 1)

    def test_the_search_does_not_run_to_the_end_of_the_book(self):
        """หน้าปกอยู่ต้นเล่มเสมอ ไม่ต้องไล่ทั้งเล่มให้เสี่ยงไปเจอข้อความที่อ้างถึงลิขสิทธิ์"""
        pages = ["x"] * 30 + [self.EN_COVER]
        self.assertEqual(checker_module.find_cover_page(pages), 0)

    def test_the_cover_checks_read_the_sheet_that_was_found(self):
        """ถ้ายังอ่าน pages[0] อยู่ ข้อฟ้องบนหน้าปกจะกลับมาผิดทั้งชุดเหมือนเดิม"""
        src = inspect.getsource(checker_module.run_check)
        for line in src.splitlines():
            if "หน้าปก" in line and ("spots" in line or "_check_cover_year" in line
                                      or "cover_digits" in line):
                self.assertNotIn("pages[0]", line, line.strip())

    def test_the_rule_has_a_reference(self):
        ref = checker_module.rule_reference("FRONT.COVER_FIRST")
        self.assertNotEqual(ref, checker_module.rule_reference("FORM.REQUIRED"),
                            "รหัสกฎพิมพ์ผิดจะเงียบ แล้วไปคืนที่มาของกฎอื่นแทน")

    def test_the_message_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th in ("หน้าปกอยู่แผ่นที่ 2 ของไฟล์ ไม่ใช่แผ่นแรก",
                   "หน้าปกต้องเป็นแผ่นแรกของไฟล์",
                   "ลบหน้าที่อยู่ก่อนหน้าปกออก หรือย้ายหน้าปกขึ้นเป็นแผ่นแรก"):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}: {en}")


class EndMatterMustBeInOrder(unittest.TestCase):
    """ลำดับส่วนท้ายเล่ม: รายการอ้างอิง แล้วภาคผนวก (ถ้ามี) แล้วประวัติผู้วิจัย

    เจ้าหน้าที่ระบุลำดับทั้งไฟล์ไว้ (ส.ค. 2569)
        หน้าปก / หน้าลงนาม 1 / หน้าลงนาม 2 / กิตติกรรมประกาศ / บทคัดย่อ / สารบัญ /
        เนื้อหารายบท / รายการอ้างอิง / ภาคผนวก (ถ้ามี) / ประวัติผู้วิจัย

    เดิมส่วนท้ายตรวจแค่ "ต้องไม่มีอะไรต่อจากประวัติผู้วิจัย" เล่มที่วางภาคผนวกไว้
    ก่อนรายการอ้างอิงจึงหลุดไป ทั้งที่ผิดลำดับเหมือนกัน
    """

    def _order_issue(self, ref, app, bio):
        """สร้างข้อฟ้องลำดับจากเลขหน้าที่ให้มา (None = ไม่มีส่วนนั้น)"""
        want = []
        if ref is not None:
            want.append(("รายการอ้างอิง/บรรณานุกรม", ref))
        if app is not None:
            want.append(("ภาคผนวก", app))
        want.append(("ประวัติผู้วิจัย", bio))
        got = sorted(want, key=lambda item: item[1])
        return [n for n, _i in got] != [n for n, _i in want], want, got

    def test_the_correct_order_is_not_reported(self):
        wrong, _w, _g = self._order_issue(ref=120, app=125, bio=130)
        self.assertFalse(wrong)

    def test_an_appendix_before_the_references_is_caught(self):
        """เคสที่กฎเดิมมองไม่เห็น — ประวัติผู้วิจัยยังอยู่ท้ายสุด แต่ลำดับผิด"""
        wrong, _w, got = self._order_issue(ref=120, app=90, bio=130)
        self.assertTrue(wrong)
        self.assertEqual([n for n, _i in got],
                         ["ภาคผนวก", "รายการอ้างอิง/บรรณานุกรม", "ประวัติผู้วิจัย"])

    def test_a_biography_that_is_not_last_is_still_caught(self):
        """กฎเดิมจับเคสนี้ได้ กฎใหม่ต้องไม่ทำให้หลุด"""
        wrong, _w, _g = self._order_issue(ref=120, app=135, bio=130)
        self.assertTrue(wrong)

    def test_a_book_without_an_appendix_still_works(self):
        self.assertFalse(self._order_issue(ref=120, app=None, bio=130)[0])
        self.assertTrue(self._order_issue(ref=130, app=None, bio=120)[0])


class OrderMessagesPointAtTheSheetNotThePrintedNumber(unittest.TestCase):
    """ข้อความลำดับต้องบอก "แผ่นที่ N ของไฟล์" ไม่ใช่เลขหน้าที่พิมพ์ในเล่ม

    เล่มที่ผิดลำดับส่วนใหญ่เกิดจากรวมไฟล์สลับกันโดยไม่ได้ใส่เลขหน้าใหม่ เลขที่พิมพ์
    จึงสลับตามไปด้วย พอรายงานด้วยเลขที่พิมพ์จะได้ข้อความที่ดูขัดกับตัวเอง

        ลำดับที่พบ: ภาคผนวก (หน้า 60) แล้ว รายการอ้างอิง (หน้า 52)

    อ่านแล้วเหมือนระบบเรียงผิดเอง ทั้งที่เรียงตามไฟล์ถูกแล้ว (เจอตอนทดลองสลับ
    ส่วนท้ายของเล่มจริงทั้งเล่มไทยและเล่มอังกฤษ) แผ่นที่ของไฟล์มีเสมอ ไม่ซ้ำ และ
    เป็นตัวที่เจ้าหน้าที่ใช้เปิดไปดูใน PDF จริง
    """

    def test_the_order_rules_do_not_use_page_ref(self):
        src = inspect.getsource(checker_module.run_check)
        for line in src.splitlines():
            if "actual_end" in line or "actual_front_sections" in line:
                self.assertNotIn("page_ref(", line,
                                 "ข้อความลำดับต้องใช้ order_ref ไม่ใช่ page_ref: "
                                 + line.strip())

    def test_the_sheet_number_starts_at_one(self):
        """ดัชนีในโค้ดเริ่มที่ 0 แต่เจ้าหน้าที่นับแผ่นแรกของไฟล์เป็นแผ่นที่ 1"""
        src = inspect.getsource(checker_module.run_check)
        self.assertRegex(
            src, r'(?s)def order_ref\(page_index\):.*?แผ่นที่ \{page_index \+ 1\} ของไฟล์',
            "order_ref ต้องคืนแผ่นที่โดยบวกหนึ่งจากดัชนี")

    def test_the_sheet_phrase_translates(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        en = i18n.tr_en("ภาคผนวก (แผ่นที่ 71 ของไฟล์)", pairs)
        self.assertNotIn("แผ่น", en)
        self.assertIn("71", en)


class OrderMessagesUseWordsNotArrows(unittest.TestCase):
    """ข้อความลำดับต้องไม่มีสัญลักษณ์

    เจ้าหน้าที่คัดลอกข้อความสรุปไปวางในอีเมล/Word ซึ่งฟอนต์ปลายทางแสดงสัญลักษณ์
    เพี้ยน (เคยเจอ "·" กลายเป็นรูปโทรศัพท์) กฎลำดับส่วนนำเคยใช้ลูกศร "→"
    ซึ่งหลุดเข้าสรุปมาตลอด เพราะเล่มทดสอบไม่เคยผลิตข้อความนี้ ด่าน --corpus จึงไม่เห็น
    """

    BANNED = "·—–→↔•≤✆"

    def test_the_joiner_is_a_word(self):
        self.assertEqual(checker_module._ORDER_JOIN.strip(), "แล้ว")
        for ch in self.BANNED:
            self.assertNotIn(ch, checker_module._ORDER_JOIN)

    def test_no_banned_symbol_reaches_the_summary(self):
        join = checker_module._ORDER_JOIN
        rep = Report()
        rep.add("RED", "front_matter", "ส่วนนำ",
                "ลำดับที่พบ: " + join.join(["หน้าลงนาม (แผ่นที่ 3 ของไฟล์)",
                                            "สารบัญ (แผ่นที่ 5 ของไฟล์)",
                                            "กิตติกรรมประกาศ (แผ่นที่ 6 ของไฟล์)"]),
                "ลำดับที่ต้องเป็น: " + join.join(["หน้าลงนาม", "กิตติกรรมประกาศ",
                                                  "สารบัญ"]),
                "ย้ายแต่ละส่วนของส่วนนำให้เรียงตามลำดับที่กำหนด", "FRONT.ORDER")
        rep.add("RED", "end_matter", "ส่วนท้ายเล่ม",
                "ลำดับที่พบ: " + join.join(["ภาคผนวก (แผ่นที่ 71 ของไฟล์)",
                                            "รายการอ้างอิง/บรรณานุกรม (แผ่นที่ 108 ของไฟล์)",
                                            "ประวัติผู้วิจัย (แผ่นที่ 118 ของไฟล์)"]),
                "ลำดับที่ต้องเป็น: " + join.join(["รายการอ้างอิง/บรรณานุกรม", "ภาคผนวก",
                                                  "ประวัติผู้วิจัย"]),
                "ย้ายแต่ละส่วนของส่วนท้ายเล่มให้เรียงตามลำดับที่กำหนด", "END.STRUCTURE")
        for it in rep.zones["RED"]:
            it["category"] = checker_module.classify(it)
            it["section"] = summary_section(it)
        text = plain_summary({"verdict": "ไม่ผ่าน", "issues_by_zone": rep.zones})
        self.assertEqual([c for c in self.BANNED if c in text], [])

    def test_the_order_messages_translate(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        join = checker_module._ORDER_JOIN
        for th in ("ลำดับที่พบ: " + join.join(["ภาคผนวก (แผ่นที่ 71 ของไฟล์)",
                                               "รายการอ้างอิง/บรรณานุกรม (แผ่นที่ 108 ของไฟล์)",
                                               "ประวัติผู้วิจัย (แผ่นที่ 118 ของไฟล์)"]),
                   "ลำดับที่ต้องเป็น: " + join.join(["รายการอ้างอิง/บรรณานุกรม", "ภาคผนวก",
                                                     "ประวัติผู้วิจัย"]),
                   "ย้ายแต่ละส่วนของส่วนท้ายเล่มให้เรียงตามลำดับที่กำหนด",
                   "ส่วนท้ายเล่ม"):
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}\n  TH: {th}\n  EN: {en}")


class SignaturePagesAreNamedTheSameWayEverywhere(unittest.TestCase):
    """ทุกกฎบนหน้าลงนามต้องเรียกตำแหน่งแบบเดียวกัน

    เจ้าหน้าที่กำหนด ส.ค. 2569: หัวกลุ่มเป็น "หน้าลงนาม" ตำแหน่งเป็น
    "หน้าลงนาม 1" / "หน้าลงนาม 2"

    เดิมกฎแต่ละตัวเรียกหน้าเดียวกันคนละแบบ ("หน้าอาจารย์ที่ปรึกษา",
    "หน้าลงนามหน้า 1", "หน้าลงนาม 1") เจ้าหน้าที่อ่านแล้วนึกว่าเป็นคนละหน้า
    """

    def test_the_position_comes_from_the_order_in_the_file(self):
        pos = checker_module.signature_page_position
        self.assertEqual(pos([2, 3], 2), "หน้าลงนาม 1")
        self.assertEqual(pos([2, 3], 3), "หน้าลงนาม 2")
        # ลำดับในไฟล์ ไม่ใช่เลขหน้า — หน้าลงนามอยู่แผ่นไหนก็ได้
        self.assertEqual(pos([7, 9], 7), "หน้าลงนาม 1")
        self.assertEqual(pos([7, 9], 9), "หน้าลงนาม 2")

    def test_a_page_outside_the_list_does_not_crash(self):
        self.assertEqual(checker_module.signature_page_position([2, 3], 9), "หน้าลงนาม")
        self.assertEqual(checker_module.signature_page_position([], 0), "หน้าลงนาม")

    def test_the_page_number_rule_uses_the_same_name(self):
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [2, 3], {2: "Thesis entitled X\nz", 3: "Thesis entitled X\nz"},
            lambda i: "หน้า z")
        self.assertEqual([it["location"] for it in rep.zones["ORANGE"]],
                         ["หน้าลงนาม 1 (หน้า z)", "หน้าลงนาม 2 (หน้า z)"])

    def test_every_signature_location_still_groups_under_one_heading(self):
        """ตำแหน่งเปลี่ยนแล้ว หัวกลุ่มในสรุปต้องยังเป็น "หน้าลงนาม" กลุ่มเดียว"""
        for loc in ("หน้าลงนาม 1 (หน้า i)", "หน้าลงนาม 2 (หน้า ii)",
                    "หน้าลงนาม 1 ช่องคณบดีคณะ (มุมล่างขวา) (หน้า i)"):
            issue = {"location": loc, "found": "x", "expected": "y",
                     "part": "front_matter"}
            self.assertEqual(summary_section(issue), "หน้าลงนาม", loc)


class SignatureTemplateIsSeparateFromTheDegree(unittest.TestCase):
    """ข้อความ template หน้าลงนาม ต้องแยกจากชื่อปริญญา

    เจ้าหน้าที่สั่ง ส.ค. 2569: "แยกประเด็นข้อความ template นำหน้าชื่อปริญญาไม่ครบ
    ออกจากชื่อปริญญา ... อ่าน template สิ และแยกชื่อปริญญาออกมา นอกนั้นก็เป็น
    ข้อความ template"

    template ทางการวางไว้ว่า "...for the degree of <Degree (Field of Study)>"
    ชื่อปริญญาจึงต่อท้ายประโยค template พอดี ถ้าไม่ตัดออกก่อน ตัวหาช่วงที่ใกล้เคียง
    จะคร่อมชื่อปริญญาเข้ามาแล้วรายงานยกชื่อปริญญามาอ้างว่าเป็นข้อความ template
    """

    DEGREE_EN = "Doctor of Philosophy (Tropical Medicine)"
    DEGREE_TH = "ปรัชญาดุษฎีบัณฑิต (สาขาวิชาอายุรศาสตร์เขตร้อน)"

    PAGE_NO_TEMPLATE = ("Thesis entitled\nX\nWISIT K\n"
                        "Doctor of Philosophy (Tropical Medicine)\n"
                        "Faculty of Graduate Studies, Mahidol University\non 1 June 2026")

    def test_the_degree_is_cut_out_of_the_template_zone(self):
        zone = checker_module.signature_template_zone(
            "was submitted to the Faculty of Graduate Studies, Mahidol University "
            "for the degree of\n" + self.DEGREE_EN + "\non 1 June 2026",
            self.DEGREE_EN)
        self.assertIn("for the degree of", zone)
        self.assertNotIn("Tropical Medicine", zone)

    def test_a_missing_template_sentence_never_quotes_the_degree(self):
        """เคสที่เคยพัง: ไม่มีประโยค template เลย ระบบไปคว้าชื่อปริญญามาแทน"""
        zone = checker_module.signature_template_zone(
            self.PAGE_NO_TEMPLATE, self.DEGREE_EN)
        self.assertNotIn("Tropical Medicine", zone)
        near = checker_module._closest_run(
            zone, SIGNATURE_TEMPLATE_EN,
            min_ratio=checker_module.SIGNATURE_TEMPLATE_MIN_RATIO)
        self.assertEqual(near, "")      # ไม่ยกอะไรมาอ้าง จะฟ้องว่า "ไม่พบข้อความ template"

    def test_a_real_typo_in_the_sentence_is_still_quoted(self):
        """ลดการปนแล้วต้องไม่กลืนเคสที่ควรฟ้อง — เล่มพิมพ์ประโยคมาแต่ผิดคำ"""
        page = ("WISIT K\nwas submitted to the Faculty of Graduate Study, "
                "Mahidol University for the degree of\n" + self.DEGREE_EN)
        zone = checker_module.signature_template_zone(page, self.DEGREE_EN)
        near = checker_module._closest_run(
            zone, SIGNATURE_TEMPLATE_EN,
            min_ratio=checker_module.SIGNATURE_TEMPLATE_MIN_RATIO)
        self.assertTrue(near)
        self.assertIn("Study,", near)
        self.assertNotIn("Tropical", near)
        self.assertEqual(describe_diff(near, SIGNATURE_TEMPLATE_EN),
                         'ต่างที่ "Study," ต้องเป็น "Studies,"')

    def test_the_thai_page_works_the_same_way(self):
        page = ("วิทยานิพนธ์ เรื่อง\nX\n"
                "ได้รับการพิจารณาให้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญา\n"
                + self.DEGREE_TH + "\nวันที่ 11 พฤษภาคม 2569")
        zone = checker_module.signature_template_zone(page, self.DEGREE_TH)
        self.assertNotIn("อายุรศาสตร์เขตร้อน", zone)
        near = checker_module._closest_run(
            zone, SIGNATURE_TEMPLATE_TH,
            min_ratio=checker_module.SIGNATURE_TEMPLATE_MIN_RATIO)
        self.assertEqual(describe_diff(near, SIGNATURE_TEMPLATE_TH), 'ขาด "นับ"')

    def test_it_survives_a_missing_degree_field(self):
        """ฟอร์มไม่ได้กรอกชื่อปริญญามา ต้องไม่พังและไม่ตัดอะไรทิ้ง"""
        for degree in ("", None):
            zone = checker_module.signature_template_zone(self.PAGE_NO_TEMPLATE, degree)
            self.assertIn("Mahidol University", zone)

    def test_the_threshold_sits_between_the_measured_cases(self):
        """เกณฑ์ 0.8 มาจากการวัด ไม่ใช่เลขสุ่ม

        ประโยคที่มีอยู่แต่ผิด ได้ 0.87-0.99 · ช่วงที่คร่อมชื่อปริญญา ได้ 0.68
        """
        self.assertGreater(checker_module.SIGNATURE_TEMPLATE_MIN_RATIO, 0.70)
        self.assertLess(checker_module.SIGNATURE_TEMPLATE_MIN_RATIO, 0.86)


class SourceFormFollowsThePagePosition(unittest.TestCase):
    """ฟอร์มต้นทางเลือกจากลำดับหน้า ไม่ใช่หัวข้อบนหน้า

    เจ้าหน้าที่กำหนด ส.ค. 2569: "บฑ.1 หน้าลงนาม 1 และบทคัดย่อ · บฑ.2 หน้าลงนาม 2"
    """

    def test_each_position_maps_to_its_own_form(self):
        pick = checker_module.signature_page_committee
        form = checker_module.committee_source_form
        self.assertEqual(pick([2, 3], 2), "advisory")
        self.assertEqual(form(pick([2, 3], 2)), "บฑ.1")
        self.assertEqual(pick([2, 3], 3), "exam")
        self.assertEqual(form(pick([2, 3], 3)), "บฑ.2")

    def test_the_abstract_page_always_uses_the_advisory_form(self):
        self.assertEqual(checker_module.committee_source_form("advisory"), "บฑ.1")

    def test_a_third_signature_page_is_not_compared(self):
        """template มีหน้าลงนามสองหน้า หน้าที่เกินมาไม่มีฟอร์มให้เทียบ"""
        self.assertEqual(checker_module.signature_page_committee([2, 3], 9), "")
        self.assertEqual(checker_module.signature_page_committee([], 0), "")

    def test_the_heading_does_not_override_the_position(self):
        """เล่มที่สลับสองหน้ากันคือเล่มที่ผิด ถ้ายึดหัวข้อจะตามน้ำไปเทียบให้ถูกชุด
        แล้วความผิดนั้นหายไปจากรายงาน จึงต้องยึดลำดับหน้าเสมอ"""
        pick = checker_module.signature_page_committee
        # ลำดับหน้าเป็นตัวตัดสินอย่างเดียว ฟังก์ชันไม่รับข้อความบนหน้าเลย
        self.assertEqual(pick([5, 6], 5), "advisory")
        self.assertEqual(pick([5, 6], 6), "exam")


class SwappedSignaturePagesAreReported(unittest.TestCase):
    """หัวข้อบนหน้าขัดกับลำดับหน้า = อาจสลับสองหน้ากัน ต้องบอก ไม่ใช่เงียบ

    ระบบเทียบตามลำดับหน้าเสมอ (บฑ.1 กับหน้า 1, บฑ.2 กับหน้า 2) เล่มที่สลับหน้ากัน
    จึงได้ข้อฟ้อง "รายชื่อไม่ครบ" ตามมา ถ้าไม่บอกว่าอาจสลับหน้า เจ้าหน้าที่จะนึกว่า
    เล่มขาดคน ทั้งที่ของจริงคือสลับหน้า ซึ่งแก้คนละอย่างกัน
    """

    SWAPPED_WHY = ("หัวข้อบนหน้านี้ไม่ตรงกับลำดับหน้า อาจสลับหน้ากัน "
                   "ระบบเทียบตามลำดับหน้าไว้ก่อน โปรดตรวจว่าหน้าลงนาม 1 "
                   "เป็นคณะกรรมการที่ปรึกษา และหน้าลงนาม 2 เป็นคณะกรรมการสอบ")

    def test_the_page_kind_survives_a_wrong_or_missing_page_label(self):
        """เลขหน้าผิดหรือหายไม่ทำให้แยกหน้าไม่ออก เพราะยังถอยไปดูหัวข้อได้"""
        kind = checker_module.signature_page_kind
        self.assertEqual(kind("ค", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์"), "advisory")
        self.assertEqual(kind("ค", "คณะกรรมการสอบวิทยานิพนธ์"), "exam")
        self.assertEqual(kind("", "THESIS ADVISORY COMMITTEE"), "advisory")
        self.assertEqual(kind("", "THESIS EXAMINATION COMMITTEE"), "exam")

    def test_it_gives_up_only_when_both_signals_are_gone(self):
        kind = checker_module.signature_page_kind
        self.assertFalse(kind("ค", "xxxxx"))
        self.assertFalse(kind("", ""))

    def test_it_goes_to_the_purple_list_not_the_student_fix_list(self):
        """เจ้าหน้าที่สั่ง ส.ค. 2569: "เอาเป็นสีม่วงไหม เพราะแบบนั้นต้องตรวจตาอยู่แล้ว"

        และเหตุผลที่หนักกว่านั้น: สีส้มเข้าใบสั่งแก้ที่ส่งให้นักศึกษาโดยปริยาย
        นักศึกษาแก้เล่มยังไงข้อนี้ก็ไม่หาย เพราะเป็นข้อจำกัดของการอ่านไฟล์
        ไม่ใช่จุดผิดของเล่ม (กติกาเดียวกับ system_note)
        """
        # _check_committees ต้องเปิด PDF จริงจึงทดสอบตรง ๆ ในชุดนี้ไม่ได้
        # (ด่าน --detail ของ regress_books ยืนยันกับเล่มจริงแล้ว) ตรงนี้ล็อกกติกา
        # ปลายทางแทน: ข้อแบบนี้ต้องอยู่รายการสีม่วง ไม่กระทบคำตัดสิน ไม่เข้าใบสั่งแก้
        rep = Report()
        rep.add_human("หน้าลงนาม 1 (หน้า ค)", self.SWAPPED_WHY, "UNCERTAIN.REVIEW")
        self.assertEqual(rep.verdict(), "ผ่าน")          # ไม่กระทบคำตัดสิน
        self.assertEqual(checker_module.issues_to_fix({"issues_by_zone": rep.zones}), [])
        self.assertIn("อาจสลับหน้ากัน", rep.human_checklist[0]["why"])

    def test_the_purple_message_has_an_english_translation(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        en = i18n.tr_en(self.SWAPPED_WHY, pairs)
        left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
        self.assertEqual(left, [], f"ยังไม่แปล {left}\n  EN: {en}")

    def test_page_one_and_two_do_not_depend_on_the_page_label_at_all(self):
        """ป้าย "หน้าลงนามหน้า 1/2" มาจากลำดับในไฟล์ ไม่ใช่เลขหน้า"""
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [7, 9], {7: "Thesis entitled X", 9: "Thesis entitled X"},
            lambda i: f"แผ่นที่ {i + 1}")
        self.assertEqual([it["location"] for it in rep.zones["ORANGE"]],
                         ["หน้าลงนาม 1 (แผ่นที่ 8)", "หน้าลงนาม 2 (แผ่นที่ 10)"])


class ContinuedHeadingIsTheSameChapter(unittest.TestCase):
    """บรรทัด "(ต่อ)" ในสารบัญคือบทเดิม ไม่ใช่บทใหม่

    เจ้าหน้าที่กำหนด ส.ค. 2569: บางเล่มเขียนสารบัญเป็น

        บทที่ 3 วิธีดำเนินการวิจัย        21
        บทที่ 3 วิธีดำเนินการวิจัย (ต่อ)   25

    สองบรรทัดนี้คือบทที่ 3 บทเดียว ไม่ผิด ใช้กับทุกบทและภาษาอังกฤษด้วย
    """

    CONTINUED = (
        "บทที่ 3 วิธีดำเนินการวิจัย (ต่อ)",
        "บทที่ 3 วิธีดำเนินการวิจัย (ต่อ) 25",
        "บทที่ 3 วิธีดำเนินการวิจัย .......... (ต่อ) 25",
        "CHAPTER 3 RESEARCH METHODOLOGY (cont.)",
        "CHAPTER 3 RESEARCH METHODOLOGY (Cont.) 25",
        "CHAPTER 3 RESEARCH METHODOLOGY (continued) 25",
        # PDF ทำวรรณยุกต์หลุดเป็นประจำ ต้องยังจับได้
        "บทท 3 วธดาเนนการวจย (ตอ) 25",
    )

    NOT_CONTINUED = (
        "บทที่ 3 วิธีดำเนินการวิจัย 21",
        "CHAPTER 3 RESEARCH METHODOLOGY 21",
        # วงเล็บท้ายบรรทัดที่ไม่ใช่คำว่าต่อ ต้องไม่ถูกกลืน
        "บทที่ 2 วรรณกรรมและงานวิจัยที่เกี่ยวข้อง (ฉบับปรับปรุง) 9",
        "CHAPTER 5 DISCUSSION (WITH APPENDIX) 76",
    )

    def test_continuation_lines_are_recognised(self):
        for line in self.CONTINUED:
            self.assertTrue(checker_module.is_continuation_heading(line), line)

    def test_ordinary_headings_are_not_swallowed(self):
        for line in self.NOT_CONTINUED:
            self.assertFalse(checker_module.is_continuation_heading(line), line)

    def test_it_applies_to_every_chapter_number(self):
        for n in range(1, 10):
            self.assertTrue(checker_module.is_continuation_heading(
                f"บทที่ {n} ชื่อบท (ต่อ) {n * 10}"), n)
            self.assertTrue(checker_module.is_continuation_heading(
                f"CHAPTER {n} SOME TITLE (cont.) {n * 10}"), n)

    def test_an_empty_parenthesis_is_not_a_continuation(self):
        self.assertFalse(checker_module.is_continuation_heading("บทที่ 3 ชื่อบท () 25"))


class SignaturePageNumbersMustBeFirstAndSecond(unittest.TestCase):
    """หน้าลงนามหน้าแรกต้องเป็นหน้า i (ไทย: ก) หน้าที่สองต้องเป็น ii (ไทย: ข)

    เจ้าหน้าที่ย้ำว่า "เลขหน้า ก ข i ii ยังต้องตรวจนะ" — สองเลขนี้ไม่ใช่แค่การเรียงเลข
    แต่เป็นตัวบอกว่าหน้าไหนเป็นของคณะกรรมการที่ปรึกษา หน้าไหนเป็นของคณะกรรมการสอบ
    ซึ่งกำหนดว่าหน้านั้นจะถูกเทียบกับ บฑ.1 หรือ บฑ.2
    """

    def _run(self, first, second):
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], [first, second], lambda i: f"แผ่นที่ {i + 1}")
        return [(it["location"], it["found"]) for it in rep.zones["ORANGE"]]

    def test_correct_labels_pass(self):
        self.assertEqual(self._run("Thesis entitled X\ni", "Thesis entitled X\nii"), [])
        self.assertEqual(self._run("วิทยานิพนธ์ เรื่อง X\nก", "วิทยานิพนธ์ เรื่อง X\nข"), [])

    def test_the_same_number_on_both_pages_is_caught(self):
        """เล่มจริง (เล่มทดสอบ 3) พิมพ์ "ค" ทั้งสองหน้า ต้องฟ้องทั้งคู่"""
        bad = self._run("วิทยานิพนธ์ เรื่อง X\nค", "วิทยานิพนธ์ เรื่อง X\nค")
        self.assertEqual(len(bad), 2)
        self.assertTrue(all(f == "เลขหน้าของหน้านี้ไม่ถูกต้อง" for _loc, f in bad), bad)

    def test_the_finding_does_not_repeat_the_page_label(self):
        """ตำแหน่งบอกเลขที่พิมพ์แล้ว บรรทัด "สิ่งที่พบ" ต้องไม่พูดซ้ำ

        เจ้าหน้าที่สั่ง ส.ค. 2569: กฎนี้พิเศษกว่ากฎอื่นตรงที่ "เลขหน้าที่ใช้ระบุตำแหน่ง"
        กับ "สิ่งที่ผิด" เป็นค่าเดียวกัน เดิมจึงได้ ค สองรอบในข้อเดียว
        """
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], ["วิทยานิพนธ์ เรื่อง X\nค", "วิทยานิพนธ์ เรื่อง X\nค"],
            lambda i: "หน้า ค")
        issue = rep.zones["ORANGE"][0]
        self.assertIn("ค", issue["location"])          # ตำแหน่งยังบอกเลขที่พิมพ์
        self.assertNotIn("ค\"", issue["found"])        # แต่บรรทัดสองไม่พูดซ้ำ
        self.assertNotIn("พิมพ์เลขหน้าว่า", issue["found"])

    def test_a_page_with_no_label_keeps_its_only_locator(self):
        """หน้าที่ไม่มีเลขหน้า ตำแหน่งบอกแผ่นที่ของไฟล์ ซึ่งไม่ซ้ำกับสิ่งที่พบอยู่แล้ว

        จึงต้องไม่ถูกตัดทิ้งไปด้วย ไม่งั้นจะไม่เหลืออะไรชี้ว่าอยู่แผ่นไหน
        """
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], ["Thesis entitled X", "Thesis entitled X"],
            lambda i: f"หน้าไม่ระบุเลข (แผ่นที่ {i + 3} ของไฟล์)")
        issue = rep.zones["ORANGE"][0]
        self.assertIn("แผ่นที่ 3 ของไฟล์", issue["location"])
        self.assertEqual(issue["found"], "ไม่พบเลขหน้าบนหน้า")

    def test_swapped_pages_are_caught(self):
        """สลับหน้ากันแปลว่าหน้าที่ปรึกษากับหน้ากรรมการสอบสลับที่ ต้องไม่ปล่อยผ่าน"""
        bad = self._run("Thesis entitled X\nii", "Thesis entitled X\ni")
        self.assertEqual(len(bad), 2)

    def test_a_page_with_no_number_says_so(self):
        """ไม่มีเลขหน้ากับพิมพ์เลขผิด เป็นคนละเรื่อง วิธีแก้ต่างกัน"""
        bad = self._run("Thesis entitled X", "Thesis entitled X")
        self.assertEqual([f for _loc, f in bad],
                         ["ไม่พบเลขหน้าบนหน้า", "ไม่พบเลขหน้าบนหน้า"])

    def test_the_number_does_not_have_to_be_on_the_first_line(self):
        """บางเล่มมีหัวเรื่องนำหน้า เลขหน้าจึงไม่ได้อยู่บรรทัดแรก"""
        page = "วิทยานิพนธ์\nก\nเรื่อง ...\nได้รับการพิจารณา..."
        self.assertEqual(self._run(page, "วิทยานิพนธ์ เรื่อง X\nข"), [])

    def test_the_expected_label_is_stated_in_both_scripts(self):
        """เจ้าหน้าที่ต้องรู้ทันทีว่าหน้านั้นต้องเป็นเลขอะไร ไม่ต้องเปิดคู่มือ"""
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], ["Thesis entitled X\nz", "Thesis entitled X\nz"],
            lambda i: f"แผ่นที่ {i + 1}")
        self.assertIn('"ก" (ไทย) หรือ "i" (อังกฤษ)', rep.zones["ORANGE"][0]["expected"])
        self.assertIn('"ข" (ไทย) หรือ "ii" (อังกฤษ)', rep.zones["ORANGE"][1]["expected"])

    def test_a_wrong_label_is_orange_not_red(self):
        """เจ้าหน้าที่สั่ง ส.ค. 2569: เลขหน้าลงนามผิดให้แจ้งเป็นสีส้ม

        เพราะมันพ่วงไปทำให้เลขหน้าส่วนนำหน้าอื่นผิดตาม กฎ "เลขหน้าไม่ต่อเนื่อง"
        จึงฟ้องซ้ำอีกข้อจากต้นเหตุเดียวกัน ถ้าแดงทั้งคู่จะได้สองข้อจากความผิดเดียว
        """
        self.assertEqual(rule_zone("PAGE.SIGNATURE_LABEL"), "ORANGE")
        self.assertEqual(checker_module.SIG_LABEL_ZONE, "ORANGE")
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], ["วิทยานิพนธ์ เรื่อง X\nค", "วิทยานิพนธ์ เรื่อง X\nค"],
            lambda i: "หน้า ค")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(len(rep.zones["ORANGE"]), 2)
        self.assertEqual([it["rule_id"] for it in rep.zones["ORANGE"]],
                         ["PAGE.SIGNATURE_LABEL"] * 2)

    def test_the_fix_line_warns_that_later_pages_shift_too(self):
        """เหตุผลที่เป็นส้มคือมันพ่วง — ข้อความต้องบอกด้วย ไม่งั้นดูเหมือนเรื่องเล็ก"""
        rep = Report()
        checker_module._report_signature_page_labels(
            rep, [0, 1], ["วิทยานิพนธ์ เรื่อง X\nค", "วิทยานิพนธ์ เรื่อง X\nค"],
            lambda i: "หน้า ค")
        self.assertIn("ไล่เลขหน้าส่วนนำที่เหลือใหม่", rep.zones["ORANGE"][0]["fix"])

    def test_the_page_number_decides_which_form_the_page_is_checked_against(self):
        """เหตุผลที่กฎนี้ยังต้องอยู่ — เลขหน้าคือตัวเลือกฟอร์ม"""
        for label, form in (("i", "บฑ.1"), ("ii", "บฑ.2"),
                            ("ก", "บฑ.1"), ("ข", "บฑ.2")):
            kind = checker_module.signature_page_kind(label, "")
            self.assertEqual(checker_module.committee_source_form(kind), form, label)


class CommitteeCountIsCheckedAgainstTheSourceForm(unittest.TestCase):
    """หน้าลงนาม/หน้าบทคัดย่อ: ตรวจ "จำนวน" รายชื่อเทียบฟอร์มต้นทาง ไม่เทียบชื่อ

    เจ้าหน้าที่สั่ง (ส.ค. 2569): *"ทั้งไทยและอังกฤษ ไม่ต้องเทียบชื่อ สมมุติว่าใน บฑ.1
    หรือ บฑ.2 เป็น 3 ชื่อ ในเล่มมี 2 หรือ 4 ชื่อ ... แจ้งว่ารายชื่อไม่ครบตามที่ได้รับ
    อนุมัติใน บฑ.1 หรือ 2 แล้วแต่หน้า และก็บอกว่าควรมีชื่ออะไรบ้าง"*
    """

    FORM3 = [{"name": "คนางค์ คันธมธุรพจน์"},
             {"name": "ธเนศ เกษศิลป์"},
             {"name": "สุภาภรณ์ สงค์ประชา"}]

    def _count(self, read, form="บฑ.2"):
        rep = Report()
        checker_module._report_committee_count(
            rep, self.FORM3, read, "หน้ากรรมการสอบ (หน้า ข)", form)
        return rep

    def test_each_page_names_its_own_source_form(self):
        self.assertEqual(checker_module.committee_source_form("advisory"), "บฑ.1")
        self.assertEqual(checker_module.committee_source_form("exam"), "บฑ.2")
        # หน้าที่อ่านชนิดไม่ออก ยังต้องบอกฟอร์มได้ ไม่ใช่คืนค่าว่าง
        self.assertEqual(checker_module.committee_source_form(None), "บฑ.1")

    def test_the_form_follows_the_page_all_the_way_from_its_page_number(self):
        """เลขหน้า -> ชนิดหน้า -> ชื่อฟอร์ม ต้องต่อกันถูกทั้งเล่มไทยและเล่มอังกฤษ

        เจ้าหน้าที่สั่งว่า "ต้องเปลี่ยนเงื่อนไข บฑ. ไปแต่ละหน้า" — หน้าลงนาม 1 กับ
        หน้าบทคัดย่อใช้ บฑ.1 ส่วนหน้าลงนาม 2 ใช้ บฑ.2
        """
        for label, form in (("i", "บฑ.1"), ("ii", "บฑ.2"),
                            ("ก", "บฑ.1"), ("ข", "บฑ.2")):
            kind = checker_module.signature_page_kind(label, "")
            self.assertEqual(checker_module.committee_source_form(kind), form, label)

    def test_the_abstract_page_always_cites_the_advisory_form(self):
        """หน้าบทคัดย่อพิมพ์คณะกรรมการที่ปรึกษา จึงอ้าง บฑ.1 เสมอ ไม่ว่าจะภาษาอะไร"""
        committees = {"advisory": [{"name": "คนางค์ ก", "role": ""},
                                    {"name": "ธเนศ ข", "role": ""}]}
        pages = {
            "ไทย": "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: คนางค์ ก, ปร.ด.\nบทคัดย่อ",
            "อังกฤษ": "THESIS ADVISORY COMMITTEE: KANANG KOR, Ph.D.\nABSTRACT",
        }
        for lang, page in pages.items():
            rep = Report()
            en = [0] if lang == "อังกฤษ" else []
            th = [] if lang == "อังกฤษ" else [0]
            _check_abstract_committees(rep, committees, en, th, [page],
                                       lambda i: "หน้า iv")
            found = " ".join(i["found"] for i in
                             rep.zones["RED"] + rep.zones["ORANGE"])
            self.assertIn("บฑ.1", found, lang)
            self.assertNotIn("บฑ.2", found, lang)

    def test_names_are_never_compared(self):
        """คนละคนกันทั้งชุด แต่จำนวนครบ ต้องไม่ฟ้อง"""
        rep = self._count(["สมชาย ใจดี", "สมหญิง รักเรียน", "สมศักดิ์ ตั้งใจ"])
        self.assertEqual(rep.zones["ORANGE"], [])
        self.assertEqual(rep.zones["RED"], [])
        # ตัวเทียบชื่อต้องถูกถอดออกไปแล้วจริง ๆ ไม่ใช่แค่เลิกเรียก
        for gone in ("_report_committee_names", "committee_names_match",
                     "committee_name_script", "_committee_name_key"):
            self.assertFalse(hasattr(checker_module, gone), gone)

    def test_too_few_names_says_the_list_is_incomplete(self):
        issue = self._count(["ก ก", "ข ข"]).zones["RED"][0]
        self.assertIn("รายชื่อไม่ครบตามที่ได้รับอนุมัติใน บฑ.2", issue["found"])
        self.assertIn("หน้านี้มี 2 ชื่อ แต่อนุมัติไว้ 3 ชื่อ", issue["found"])

    def test_too_many_names_says_the_list_is_over(self):
        # ทั้งขาดและเกิน = สีแดง (เจ้าหน้าที่สั่ง ก.ย. 2569)
        issue = self._count(["ก ก", "ข ข", "ค ค", "ง ง"]).zones["RED"][0]
        self.assertIn("รายชื่อเกินจากที่ได้รับอนุมัติใน บฑ.2", issue["found"])
        self.assertIn("หน้านี้มี 4 ชื่อ แต่อนุมัติไว้ 3 ชื่อ", issue["found"])

    def test_the_finding_asks_to_check_against_the_form(self):
        """เดิมยกรายชื่อตามฟอร์มต้นทางมาทั้งชุด — อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569) ให้ตรวจกับ บฑ. เอง"""
        issue = self._count(["ก ก", "ข ข"]).zones["RED"][0]
        for name in ("คนางค์ คันธมธุรพจน์", "ธเนศ เกษศิลป์", "สุภาภรณ์ สงค์ประชา"):
            self.assertNotIn(name, issue["expected"], name)
        self.assertEqual(issue["expected"], "กรุณาตรวจสอบรายชื่อกับ บฑ.2 อีกครั้ง")
        self.assertTrue(issue["found"].startswith("รายชื่อไม่ครบตามที่ได้รับอนุมัติใน บฑ.2: หน้านี้มี 2 ชื่อ"))

    def test_the_right_count_says_nothing(self):
        rep = self._count(["ก ก", "ข ข", "ค ค"])
        self.assertEqual(rep.zones["RED"] + rep.zones["ORANGE"], [])

    def test_only_cells_holding_a_name_are_counted(self):
        # ช่องคงที่ของ template ถูกคัดออกตั้งแต่ _sig_clean_name (คืน None)
        # เหลือกันเศษที่ไม่มีตัวอักษรเลย ไม่ให้ถูกนับเป็นอาจารย์อีกคน
        members = {1: "คนางค์ ก", 2: None, 3: "....", 4: "ธเนศ ข", 5: "  "}
        self.assertEqual(checker_module.committee_name_list(members),
                         ["คนางค์ ก", "ธเนศ ข"])

    def test_a_broken_read_never_becomes_an_accusation(self):
        """ตารางลายเซ็นอ่านพลาดได้หลายแบบ ทุกแบบทำให้ "จำนวน" ผิดไปด้วย

        แต่ละเคสคือความพลาดที่เคยเจอในเล่มจริง บันทึกไว้ในคอมเมนต์ของ
        signature_committee_slots / _rejoin_thai_marks — ถ้าฟ้องดื้อ ๆ จะกลายเป็น
        บอกว่าเล่มที่ถูกอยู่แล้วมีรายชื่อไม่ครบ
        """
        broken = {
            "เส้นแบ่งคอลัมน์เพี้ยน ชื่อแตกเป็นสองคน": ["หอมสนิท", "มยุรี", "ธเนศ เกษศิลป์"],
            "ชื่อขาดครึ่ง": ["หอมสนิท", "ธเนศ เกษศิลป์"],
            "อ่านไม่ออกเลย": [],
        }
        for label, read in broken.items():
            self.assertFalse(checker_module.committee_read_is_trustworthy(read), label)

    def test_a_clean_read_is_countable(self):
        """ด่านกันการอ่านเพี้ยนต้องไม่กลืนเคสที่ควรฟ้องจริงไปด้วย"""
        self.assertTrue(checker_module.committee_read_is_trustworthy(
            ["มยุรี หอมสนิท", "รศ.ดร. ธเนศ เกษศิลป์"]))

    def test_purple_note_says_whether_the_count_could_be_trusted(self):
        counted, unclear = Report(), Report()
        checker_module._note_committee_reference(
            counted, [{"name": "คนางค์ ก"}], "หน้าอาจารย์ที่ปรึกษา (หน้า ก)",
            form="บฑ.1", status="counted")
        checker_module._note_committee_reference(
            unclear, [{"name": "คนางค์ ก"}], "หน้ากรรมการสอบ (หน้า ข)",
            form="บฑ.2", status="unclear")
        self.assertIn("นับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ",
                      counted.human_checklist[0]["why"])
        self.assertIn("อ่านรายชื่อบนหน้านี้ได้ไม่ชัด จึงนับจำนวนเทียบกับ บฑ.2 ไม่ได้",
                      unclear.human_checklist[0]["why"])
        self.assertIn("คนางค์ ก", counted.human_checklist[0]["why"])

    def test_every_message_of_this_rule_has_an_english_translation(self):
        """ข้อความชุดนี้ไม่โผล่ในเล่มทดสอบ ด่าน --corpus จึงตรวจคำแปลให้ไม่ได้

        เคยหลุดมาแล้วจนรายงานอังกฤษออกมาเป็นไทยปนอังกฤษ ต้องเรียกกฎตรง ๆ แบบนี้
        """
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        rep = self._count(["ก ก", "ข ข"])
        checker_module._report_committee_count(
            rep, self.FORM3, ["ก ก", "ข ข", "ค ค", "ง ง"],
            "หน้าอาจารย์ที่ปรึกษา (หน้า ก)", "บฑ.1")
        for status in ("counted", "unclear"):
            checker_module._note_committee_reference(
                rep, [{"name": "คนางค์ ก"}], "หน้ากรรมการสอบ (หน้า ข)",
                form="บฑ.2", status=status)
        texts = [f for it in rep.zones["ORANGE"]
                 for f in (it["found"], it["expected"], it["fix"])]
        texts += [h["why"] for h in rep.human_checklist]
        # รายชื่อคนที่ต่อท้าย "... คือ" เป็นข้อมูลจากต้นทาง ต้องคงเป็นไทย
        # ตัดออกก่อนตรวจด้วยกติกาเดียวกับด่าน --corpus
        texts = [i18n.re.sub(r"(บฑ\.\d?\)?) คือ.*$", r"\1 คือ", t) for t in texts]
        for th in texts:
            en = i18n.tr_en(th, pairs)
            left = i18n.re.findall(r"[ก-๙]+", i18n.re.sub(r'"[^"]*"', "", en))
            self.assertEqual(left, [], f"ยังไม่แปล {left}\n  TH: {th}\n  EN: {en}")


class DegreeSpacingIsOnlyANotice(unittest.TestCase):
    """ชื่อปริญญาที่ต่างเฉพาะช่องว่าง/วรรคตอน = เหลือง ผ่านได้

    เจ้าหน้าที่สั่ง ส.ค. 2569: *"ชื่อปริญญา ที่มีช่องเว้นว่างเช่น M.Sc. () กับ M.Sc.()
    ให้เป็นสีเหลือง ไม่ใช่สีแดง"* (เดิมเป็นส้ม ซึ่งทำให้เล่มยังไม่ผ่าน)
    """

    def test_the_rule_is_registered_as_a_yellow_notice(self):
        self.assertIn("FORM.DEGREE_SPACING", RULE_CATALOG)
        self.assertEqual(rule_zone("FORM.DEGREE_SPACING"), "YELLOW")
        self.assertEqual(checker_module.DEGREE_SPACING_ZONE, "YELLOW")

    def test_a_pure_spacing_difference_already_passes_outright(self):
        """ต่างแค่ช่องว่างล้วน ๆ ถือว่าตรง ไม่ต้องแจ้งอะไรเลย"""
        for want, printed in (("M.Sc. ()", "M.Sc.()"),
                              ("M.Sc. (Nursing)", "M.Sc.(Nursing)"),
                              ("ปร.ด. (การพยาบาล)", "ปร.ด.(การพยาบาล)")):
            text = f"WISIT KAWAYAPANIK 6236350 NSNS/D\n{printed}\nTHESIS ADVISORY COMMITTEE"
            compared = compare_reference_text(text, want, "degree", degree_line=True)
            self.assertEqual(compared["status"], "exact", (want, printed))

    def test_a_punctuation_difference_is_a_yellow_notice(self):
        """ต่างที่เครื่องหมายวรรคตอน ตัวอักษรยังครบ = เหลือง เล่มผ่านได้"""
        want = "M.Sc. (Technology of Information System Management)"
        printed = "M.Sc. [Technology of Information System Management]"
        text = f"WISIT KAWAYAPANIK 6236350 NSNS/D\n{printed}\nTHESIS ADVISORY COMMITTEE"
        compared = compare_reference_text(text, want, "degree", degree_line=True)
        self.assertNotEqual(compared["status"], "exact")
        self.assertIn(norm(want), norm(text))      # ตัวอักษรครบทุกตัว -> เข้าทางเหลือง

    def test_a_real_spelling_difference_is_still_red(self):
        """ตัวอักษรหายจริง ไม่ใช่แค่ช่องว่าง ต้องยังเป็นแดง"""
        want = "M.Sc. (Nursing)"
        text = "WISIT KAWAYAPANIK 6236350 NSNS/D\nM.Sc. (Nursery)\nTHESIS ADVISORY COMMITTEE"
        self.assertNotIn(norm(want), norm(text))


class TocPageReferencesAreOnlyANotice(unittest.TestCase):
    """เลิกตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว (กติกา ส.ค. 2569)

    เจ้าหน้าที่สั่งว่าไม่ต้องเทียบเลขหน้าในสารบัญกับหน้าจริง และไม่ต้องตรวจการเรียง
    เลขหน้าของรายการในสารบัญ ถ้าพบให้ติดเหลืองไว้เฉย ๆ เล่มที่มีแต่ข้อนี้ต้องผ่าน
    """

    NOTICES = (
        ("front_matter", "สารบัญ (หน้า viii) กับบทที่ 3 (หน้า 45)",
         "สารบัญระบุหน้า 42 แต่บทอยู่จริงหน้า 45"),
        ("front_matter", "สารบัญ (หน้า viii)",
         "หัวข้อ ภาคผนวก ไม่มีเลขหน้า"),
    )

    def _report_with_only_toc_page_notices(self):
        report = Report()
        for part, loc, found in self.NOTICES:
            report.add(checker_module.TOC_PAGE_ZONE, part, loc, found,
                       "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                       "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้",
                       "FRONT.TOC_PAGE_REF")
        return report

    def test_the_rule_is_registered_as_a_yellow_notice(self):
        self.assertIn("FRONT.TOC_PAGE_REF", RULE_CATALOG)
        self.assertEqual(rule_zone("FRONT.TOC_PAGE_REF"), "YELLOW")
        self.assertEqual(checker_module.TOC_PAGE_ZONE, "YELLOW")

    def test_a_book_with_only_these_notices_passes(self):
        report = self._report_with_only_toc_page_notices()
        self.assertEqual(len(report.zones["YELLOW"]), len(self.NOTICES))
        self.assertFalse(report.zones["RED"])
        self.assertFalse(report.zones["ORANGE"])
        self.assertEqual(report.verdict(), "ผ่าน")

    def test_the_notices_stay_out_of_the_student_fix_list(self):
        report = self._report_with_only_toc_page_notices()
        result = {"issues_by_zone": report.zones}
        self.assertEqual(checker_module.issues_to_fix(result), [])
        # เจ้าหน้าที่ยังกด "ไม่ผ่าน" รายข้อได้ ถ้าเห็นว่าเล่มนี้ควรแก้จริง
        self.assertEqual(len(checker_module.issues_to_fix(result, failed={"YELLOW:0"})), 1)

    def test_every_toc_page_reference_finding_uses_the_notice_zone(self):
        """กันไม่ให้มีจุดไหนหลุดกลับไปใช้สีแดง/ส้มกับกฎนี้"""
        import ast
        tree = ast.parse(Path(checker_module.__file__).read_text(encoding="utf-8"))
        zones = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "add"):
                continue
            rule = [a for a in node.args
                    if isinstance(a, ast.Constant) and a.value == "FRONT.TOC_PAGE_REF"]
            if not rule or not node.args:
                continue
            zones.append(ast.dump(node.args[0]))
        self.assertTrue(zones, "ไม่พบจุดที่ใช้กฎ FRONT.TOC_PAGE_REF เลย")
        self.assertEqual(set(zones), {ast.dump(ast.Name(id="TOC_PAGE_ZONE", ctx=ast.Load()))})


class TocVersusBodyMustNotTellYouToIntroduceATypo(unittest.TestCase):
    """สารบัญกับเนื้อหาไม่ตรงกัน ต้องไม่ยึดสารบัญเป็นถูกเสมอ

    เล่มจริงพิมพ์สารบัญว่า "LITURATURE REVIEW" ส่วนเนื้อหาว่า "LITERATURE REVIEW"
    ระบบเดิมยึดสารบัญเป็นหลัก จึงสั่งให้แก้เนื้อหาที่ถูกอยู่แล้วให้กลายเป็นคำที่ผิด
    เจ้าหน้าที่สั่งว่า "บทที่ 2 ถึงจะไม่ต้องตรวจเข้ม แต่ก็ควรให้ชื่อบทสะกดถูก"
    """

    def test_body_matching_the_regulation_wins(self):
        self.assertEqual(
            _correctly_spelled_side("LITERATURE REVIEW", "LITURATURE REVIEW", 2, 1),
            "body")

    def test_toc_matching_the_regulation_wins(self):
        self.assertEqual(
            _correctly_spelled_side("LITURATURE REVIEW", "LITERATURE REVIEW", 2, 1),
            "toc")

    def test_neither_matching_gives_no_winner(self):
        """ทั้งสองฝั่งไม่ตรงประกาศ = บอกไม่ได้ว่าใครถูก ห้ามชี้ให้แก้ฝั่งใดฝั่งหนึ่ง"""
        self.assertIsNone(
            _correctly_spelled_side("MY OWN TITLE", "ANOTHER TITLE", 2, 1))

    def test_both_matching_gives_no_winner(self):
        self.assertIsNone(
            _correctly_spelled_side("LITERATURE REVIEW", "LITERATURE REVIEW", 2, 1))

    def test_exact_beats_a_handbook_variant(self):
        """ตรงประกาศเป๊ะ ชนะตัวสะกดที่คู่มือยอมรับ — ยึดประกาศเป็นตัวชี้ขาด"""
        variants = dict(checker_module.CANONICAL_ACCEPTED_VARIANTS)
        variants[(1, 2)] = ("LITERATURE REVIEWS",)
        with mock.patch.object(checker_module, "CANONICAL_ACCEPTED_VARIANTS", variants):
            self.assertEqual(
                _correctly_spelled_side("LITERATURE REVIEW", "LITERATURE REVIEWS", 2, 1),
                "body")
            self.assertEqual(
                _correctly_spelled_side("LITERATURE REVIEWS", "LITERATURE REVIEW", 2, 1),
                "toc")

    def test_a_handbook_variant_beats_a_typo(self):
        variants = dict(checker_module.CANONICAL_ACCEPTED_VARIANTS)
        variants[(1, 2)] = ("LITERATURE REVIEWS",)
        with mock.patch.object(checker_module, "CANONICAL_ACCEPTED_VARIANTS", variants):
            self.assertEqual(
                _correctly_spelled_side("LITERATURE REVIEWS", "LITURATURE REVIEW", 2, 1),
                "body")

    def test_out_of_range_chapter_is_safe(self):
        self.assertIsNone(_correctly_spelled_side("A", "B", 99, 1))


class AcademicTitleIsNotCountedAsALowercaseName(unittest.TestCase):
    """ตำแหน่งวิชาการมีตัวพิมพ์เล็กเป็นปกติ ต้องไม่ทำให้ชื่อถูกฟ้องว่าพิมพ์เล็ก

    เล่มจริงพิมพ์ "Asst. Prof. SAOWALEE KAEWCHUAY, Ed.D." ชื่อพิมพ์ใหญ่ครบ ผิดแค่
    มีตำแหน่งวิชาการนำหน้า ซึ่งถูกฟ้องเป็นข้อของตัวเองอยู่แล้ว แต่กฎตัวพิมพ์ใหญ่
    เอาตำแหน่งมานับด้วย จึงได้สองข้อจากความผิดเดียว แถมข้อหลังยังบอกผิดว่าชื่อพิมพ์เล็ก
    """

    PAGE = "\n".join([
        "ฉ", "FACILITY MANAGEMENT OF EXERCISE FOR THE ELDERLY",
        "PAKKAWAT KONGKAEN 6637922 SHSM/M",
        "M.A. (SPORT MANAGEMENT)",
        "THESIS ADVISORY COMMITTEE: Asst. Prof. SAOWALEE KAEWCHUAY, Ed.D., "
        "Asst. Prof. SIWAPORN PHUPAN, Ed.D.",
        "ABSTRACT",
        "This study aimed to examine the opinions of the elderly.",
    ])

    def _founds(self, page):
        rep = Report()
        _check_abstract_committees(rep, {}, [0], [], [page], lambda i: "หน้า ฉ")
        return [it["found"] for it in rep.zones["RED"]]

    def test_only_the_academic_title_is_reported(self):
        founds = self._founds(self.PAGE)
        self.assertTrue(any("ตำแหน่งทางวิชาการนำหน้า" in f for f in founds), founds)
        self.assertFalse(any("ตัวพิมพ์ใหญ่" in f for f in founds), founds)

    def test_a_genuinely_lowercase_name_is_still_reported(self):
        page = self.PAGE.replace("SAOWALEE KAEWCHUAY", "Saowalee Kaewchuay")
        founds = self._founds(page)
        self.assertTrue(any("ตัวพิมพ์ใหญ่" in f for f in founds), founds)
        # ต้องยกเฉพาะชื่อ ไม่ใช่ตำแหน่งวิชาการที่ตัดออกไปแล้ว
        self.assertTrue(any('"Saowalee Kaewchuay"' in f for f in founds), founds)


class BrokenFontMarksAreNotReadAsLetters(unittest.TestCase):
    """ฟอนต์ที่ map วรรณยุกต์ผิดเป็นตัวอักษรอื่น ต้องไม่โผล่ในรายงาน

    เล่มจริงเล่มหนึ่งได้ "พรีซีซั่น" ออกมาเป็น "พรีซีซั8น" และ "ที่ปรึกษา" เป็น
    "ที8ปรึกษา" เจ้าหน้าที่อ่านแล้วนึกว่าเล่มพิมพ์ผิด ทั้งที่เล่มถูก
    แยกออกจากตัวเลขจริงได้ด้วยความกว้าง: วรรณยุกต์กว้างศูนย์ ตัวเลขจริงมีความกว้าง
    """

    @staticmethod
    def _char(text, width):
        return {"text": text, "x0": 100.0, "x1": 100.0 + width}

    def _kept(self, *chars):
        return [c["text"] for c in checker_module._thai_chars(list(chars))]

    def test_zero_width_letter_is_dropped(self):
        """"8" กว้างศูนย์ = วรรณยุกต์ที่ฟอนต์ map ผิด ต้องไม่หลุดไปอยู่ในข้อความ"""
        self.assertEqual(
            self._kept(self._char("ซ", 7.0), self._char("ั", 0.0),
                       self._char("8", 0.0), self._char("น", 7.4)),
            ["ซ", "ั", "น"])

    def test_real_digits_are_kept(self):
        """ตัวเลขจริงมีความกว้าง ห้ามทิ้ง (รหัสนักศึกษา เลขหน้า ปี)"""
        self.assertEqual(
            self._kept(self._char("6", 7.0), self._char("8", 7.0),
                       self._char("7", 7.0)),
            ["6", "8", "7"])

    def test_zero_width_space_still_becomes_nikhahit(self):
        self.assertEqual(self._kept(self._char("จ", 7.0), self._char(" ", 0.0)),
                         ["จ", "ํ"])

    def test_zero_width_thai_mark_is_kept(self):
        self.assertEqual(self._kept(self._char("ก", 7.0), self._char("ี", 0.0)),
                         ["ก", "ี"])


class ThaiDiffPointsAtWholeSyllables(unittest.TestCase):
    """จุดต่างของข้อความไทยต้องเป็นคำที่อ่านออก ไม่ใช่เศษพยางค์

    ตัวชี้จุดต่างเคยไล่ทีละ code point จึงตัดกลางพยางค์ เล่มจริงที่ชื่อเรื่องขาดคำว่า
    "กีฬา" รายงานออกมาว่า ขาด "ีฬาก" (สระอียกไปไว้หน้า แล้วลาก ก ของคำถัดไปมาด้วย)
    เจ้าหน้าที่อ่านแล้วไม่รู้ว่าต้องเติมอะไร
    """

    def test_missing_word_is_reported_whole(self):
        self.assertEqual(
            describe_diff(
                "แนวทางการพัฒนาสิ่งอำนวยความสะดวกสนามกรีฑาสำหรับนักกีฬาคนพิการ",
                "แนวทางการพัฒนาสิ่งอำนวยความสะดวกสนามกีฬากรีฑาสำหรับนักกีฬาคนพิการ"),
            'ขาด "กีฬา"')

    def test_vowel_stays_with_its_consonant(self):
        self.assertEqual(describe_diff("ประวัติผู้จัย", "ประวัติผู้วิจัย"), 'ขาด "วิ"')

    def test_missing_syllable_in_the_middle(self):
        self.assertEqual(describe_diff("ระเบียบวิธีวิจัย", "ระเบียบวิธีการวิจัย"),
                         'ขาด "การ"')

    def test_single_missing_letter(self):
        self.assertEqual(describe_diff("อาชีวนามัย", "อาชีวอนามัย"), 'ขาด "อ"')

    def test_english_word_level_diff_is_unchanged(self):
        self.assertEqual(describe_diff("RESEARCH METHODLOGY", "RESEARCH METHODOLOGY"),
                         'ต่างที่ "METHODLOGY" ต้องเป็น "METHODOLOGY"')

    def test_graphemes_keep_marks_with_their_base(self):
        self.assertEqual(_graphemes("กีฬา"), ["กี", "ฬ", "า"])
        self.assertEqual(_graphemes("เชียงใหม่"), ["เชี", "ย", "ง", "ให", "ม่"])
        self.assertEqual(_graphemes("ABC"), ["A", "B", "C"])


class SpacingAloneIsNeverPointedAt(unittest.TestCase):
    """จุดที่ต่างกันแค่ช่องว่าง ไม่ต้องพูดถึง — เจ้าหน้าที่ลบทิ้งเองก่อนส่งให้นักศึกษา (ก.ย. 2569)

    เล่มจริง 6736605 NSCN/M ชื่อเรื่องไทยถูกตัดเป็นสามบรรทัดบนหน้าปก การดึงข้อความจาก PDF
    ต่อบรรทัดด้วยช่องว่าง จุดตัดบรรทัดทุกจุดจึงกลายเป็นจุดต่าง ระบบรายงานว่า 'มี " " เกินมา
    และ มี " " เกินมา และ มี " " เกินมา และ ขาด "เขต"' ซึ่งอ่านไม่ออกว่าในคำพูดคืออะไร
    เจ้าหน้าที่ลบส่วนช่องว่างทิ้งทั้งหมด เหลือ 'ขาด "เขต"' แล้วจึงส่งให้นักศึกษา
    """

    BOOK = ("ประสิทธิผลของโปรแกรมพัฒนาความรอบรู้ในการดูแลแบบประคับประคองที่บ้าน "
            "ร่วมกับแอปพลิเคชันไลน์ ต่อผลลัพธ์การดูแลผู้ป่วยของญาติผู้ดูแล ในกรุงเทพมหานคร")
    APPROVED = ("ประสิทธิผลของโปรแกรมพัฒนาความรอบรู้ในการดูแลแบบประคับประคองที่บ้าน"
                "ร่วมกับแอปพลิเคชันไลน์ต่อผลลัพธ์การดูแลผู้ป่วยของญาติผู้ดูแลในเขตกรุงเทพมหานคร")

    def test_only_the_real_difference_is_named(self):
        self.assertEqual(describe_diff(self.BOOK, self.APPROVED), 'ขาด "เขต"')

    def test_the_title_is_still_a_mismatch(self):
        """ควบคุมเชิงบวก — เงียบเรื่องช่องว่าง ไม่ได้แปลว่าปล่อยชื่อเรื่องที่ขาดคำให้ผ่าน"""
        self.assertNotEqual(compare_values(self.BOOK, self.APPROVED, "title")["status"],
                            "exact")

    def test_spacing_alone_was_never_a_difference_to_begin_with(self):
        """ต่างแค่ช่องว่าง = ตรงกันอยู่แล้ว (norm ตัดช่องว่างทิ้ง) การเงียบจึงไม่ปิดจุดผิดข้อใด"""
        spaced = self.APPROVED.replace("ที่บ้าน", "ที่บ้าน ")
        self.assertEqual(compare_values(spaced, self.APPROVED, "title")["status"], "exact")
        self.assertEqual(describe_diff(spaced, self.APPROVED), "")

    def test_a_missing_word_next_to_a_space_is_still_named(self):
        """ควบคุมเชิงลบ — ข้ามเฉพาะจุดที่เป็นช่องว่างล้วน ไม่ใช่ทุกจุดที่มีช่องว่างอยู่ใกล้ ๆ"""
        self.assertEqual(describe_diff("นักกีฬา คนพิการ", "นักกีฬาคนพิการทางสายตา"),
                         'ขาด "ทางสายตา"')
        self.assertEqual(describe_diff("สนามกรีฑา สำหรับนักกีฬา", "สนามกีฬากรีฑาสำหรับนักกีฬา"),
                         'ขาด "กีฬา"')
        self.assertEqual(describe_diff("RESEARCH  METHODLOGY", "RESEARCH METHODOLOGY"),
                         'ต่างที่ "METHODLOGY" ต้องเป็น "METHODOLOGY"')
        # จุดต่างที่ "มีช่องว่างอยู่ข้างใน" ก็ยังต้องรายงาน (ขาดไปหลายคำติดกัน)
        self.assertEqual(
            describe_diff("A THESIS SUBMITTED IN PARTIAL FULFILLMENT",
                          "A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS"),
            'ขาด "OF THE REQUIREMENTS"')


class TheWordsOfferedFollowTheBookLanguage(unittest.TestCase):
    """คำที่สั่งให้ "เลือกคำเดียว" ต้องเป็นคำที่เล่มนั้นใช้ได้จริง (เจ้าหน้าที่ ก.ย. 2569)

    เล่มจริง 6736605 NSCN/M เป็นเล่มไทย พิมพ์หัวข้อว่า "รายการอ้างอิง / บรรณานุกรม"
    ระบบบอกให้ "เลือกคำเดียว: REFERENCES หรือ BIBLIOGRAPHY" เจ้าหน้าที่แก้เป็น
    "รายการอ้างอิง หรือ บรรณานุกรม" ก่อนส่งให้นักศึกษา
    """

    def test_a_thai_book_is_offered_thai_words(self):
        self.assertEqual(checker_module.reference_term_choice("thai"),
                         ("รายการอ้างอิง", "บรรณานุกรม"))

    def test_an_english_book_is_offered_english_words(self):
        for language in ("international", "thai_english"):
            self.assertEqual(checker_module.reference_term_choice(language),
                             ("REFERENCES", "BIBLIOGRAPHY"), language)

    def test_without_approved_data_the_printed_heading_decides(self):
        self.assertEqual(checker_module.reference_term_choice("", "รายการอ้างอิง / บรรณานุกรม"),
                         ("รายการอ้างอิง", "บรรณานุกรม"))
        self.assertEqual(checker_module.reference_term_choice("", "REFERENCES/BIBLIOGRAPHY"),
                         ("REFERENCES", "BIBLIOGRAPHY"))

    def test_both_places_that_name_the_words_ask_the_book_language(self):
        """ควบคุมเชิงลบ — ถ้ามีที่ไหนยังฝังคำอังกฤษไว้ เล่มไทยจะได้ประโยคเดิมกลับมา"""
        source = Path(checker_module.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("reference_term_choice(book_wording_language"), 3)
        self.assertIn('f"เลือกคำเดียว: {one} หรือ {other}"', source)
        self.assertIn('f"ต้องเลือกใช้คำเดียว: {one} หรือ {other} อย่างใดอย่างหนึ่ง"', source)

    def test_a_thai_book_is_told_the_thai_heading_names(self):
        """"เล่มไทยควรใช้คำไทย" (เจ้าหน้าที่ ก.ย. 2569) — เล่มไทยไม่มีหัวข้อชื่อ
        ACKNOWLEDGEMENTS หรือ BIOGRAPHY อยู่จริง บรรทัด "ควรเป็น" จึงต้องเป็นชื่อไทย
        """
        thai = checker_module.toc_major_headings_sentence("thai")
        self.assertEqual(thai, "กิตติกรรมประกาศ, บทคัดย่อ, สารบัญตาราง/สารบัญรูปภาพ, "
                               "ชื่อบท, รายการอ้างอิง และ ประวัติผู้วิจัย ต้องเป็นตัวหนา")
        for language in ("international", "thai_english", ""):
            self.assertIn("ACKNOWLEDGEMENTS",
                          checker_module.toc_major_headings_sentence(language), language)

    def test_a_missing_reference_page_names_the_words_in_the_book_language(self):
        source = Path(checker_module.__file__).read_text(encoding="utf-8")
        self.assertIn('f"ต้องมีหัวข้อ {one} หรือ {other} เสมอ"', source)
        self.assertNotIn('"ต้องมี REFERENCES/BIBLIOGRAPHY เสมอ"', source)

    def test_the_new_lines_have_english_translations(self):
        report_html = (Path(checker_module.__file__).parent
                       / "templates" / "report.html").read_text(encoding="utf-8")
        for phrase in ("เลือกคำเดียว: รายการอ้างอิง หรือ บรรณานุกรม",
                       "ต้องเลือกใช้คำเดียว: รายการอ้างอิง หรือ บรรณานุกรม อย่างใดอย่างหนึ่ง",
                       "ต้องมีหัวข้อ รายการอ้างอิง หรือ บรรณานุกรม เสมอ",
                       "ต้องมีหัวข้อ REFERENCES หรือ BIBLIOGRAPHY เสมอ",
                       "กิตติกรรมประกาศ, บทคัดย่อ, สารบัญตาราง",
                       "ไฟล์นี้ไม่มีฟอนต์ที่บอกว่าเป็นตัวหนา"):
            self.assertIn(phrase, report_html, phrase)

    def test_text_copied_from_the_book_is_never_translated(self):
        """คำแปลต้องคงข้อความในเครื่องหมายคำพูดไว้ทั้งก้อน (trWhole คืนค่าในคำพูดตามเดิม)

        เล่มไทยเล่มนี้เคยได้คำแปลว่า multiple terms: "the reference list / บรรณานุกรม"
        เพราะกลุ่มจับไม่ได้ครอบเครื่องหมายคำพูด ค่าที่จับได้จึงถูกส่งไปแปลต่อ
        """
        report_html = (Path(checker_module.__file__).parent
                       / "templates" / "report.html").read_text(encoding="utf-8")
        for phrase in ('[/หัวข้ออ้างอิงในสารบัญเลือกหลายคำ: ("[^"]+")/g',
                       '[/หัวข้อในหน้านี้เลือกหลายคำ: ("[^"]+")/g',
                       '[/^ต้องแก้เป็น ("[^"]+")$/g'):
            self.assertIn(phrase, report_html, phrase)


class MissingCommaBetweenNameAndDegree(unittest.TestCase):
    """ลืมจุลภาคระหว่างชื่อกับคุณวุฒิของตัวเอง ต้องฟ้องว่าขาดจุลภาค ไม่ใช่ว่าชื่อพิมพ์เล็ก

    เล่มจริงพิมพ์ "CHAKRIT SUVANJUMRAT, D.Eng., WATCHARAPONG CHOOKAEW D. Eng."
    คนที่สองลืมจุลภาคหลังชื่อ ระบบเดิมอ่านทั้งก้อนเป็น "ชื่อ" แล้วฟ้องว่า
    "ชื่อกรรมการไม่ได้เป็นตัวพิมพ์ใหญ่ทั้งหมด" ทั้งที่ชื่อพิมพ์ใหญ่ครบ
    ของจริงคือขาดจุลภาค ซึ่งแก้คนละอย่างกัน
    """

    BLOCK = "CHAKRIT SUVANJUMRAT, D.Eng., WATCHARAPONG CHOOKAEW D. Eng."

    def test_name_and_degree_are_separated(self):
        names, degrees = split_abstract_committee(self.BLOCK)
        self.assertEqual(names, ["CHAKRIT SUVANJUMRAT", "WATCHARAPONG CHOOKAEW"])
        self.assertEqual(degrees, ["D.Eng.", "D. Eng."])

    def test_the_missing_comma_is_reported_with_the_whole_entry(self):
        """ยกทั้งก้อนตามที่พิมพ์จริง พร้อมข้อความที่แก้แล้วของคนนั้นให้ก๊อปไปใช้ได้เลย"""
        self.assertEqual(abstract_committee_missing_degree_commas(self.BLOCK),
                         [("WATCHARAPONG CHOOKAEW D. Eng.",
                           "WATCHARAPONG CHOOKAEW, D. Eng.")])

    def test_case_rule_no_longer_fires_on_a_correct_name(self):
        rep = Report()
        page = "THESIS ADVISORY COMMITTEE: " + self.BLOCK + "\nABSTRACT\nBody."
        _check_abstract_committees(rep, {}, [0], [], [page], lambda i: "หน้า iv")
        founds = [it["found"] for it in rep.zones["ORANGE"]]
        self.assertTrue(any("ไม่ได้คั่นด้วยจุลภาค" in f for f in founds), founds)
        reds = [it["found"] for it in rep.zones["RED"]]
        self.assertFalse(any("ตัวพิมพ์ใหญ่" in f for f in reds), reds)

    def test_a_missing_comma_is_orange(self):
        """เดิม (ส.ค. 2569) เหลือง เล่มผ่านได้ · อัปเดต 1.28 เจ้าของ 13 ธ.ค. 2569 "การไม่มี , ก็ควรแจ้งเป็นส้ม" ทุกกรณี
        = ส้มรอยืนยัน เล่มที่มีแต่ข้อนี้ไม่ผ่านอัตโนมัติ"""
        rep = Report()
        page = "THESIS ADVISORY COMMITTEE: " + self.BLOCK + "\nABSTRACT\nBody."
        _check_abstract_committees(rep, {}, [0], [], [page], lambda i: "หน้า iv")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["YELLOW"], [])
        self.assertEqual(rep.verdict(), "รอยืนยัน")
        self.assertEqual([it["rule_id"] for it in rep.zones["ORANGE"]],
                         ["FRONT.ABSTRACT_COMMA"])
        self.assertEqual(rule_zone("FRONT.ABSTRACT_COMMA"), "ORANGE")
        # ยังต้องบอกให้ครบว่าขาดตรงไหนและต้องเป็นอะไร ไม่ใช่แค่ "มีบางอย่างไม่เรียบร้อย"
        notice = rep.zones["ORANGE"][0]
        self.assertIn("WATCHARAPONG CHOOKAEW D. Eng.", notice["found"])
        self.assertIn("WATCHARAPONG CHOOKAEW, D. Eng.", notice["expected"])

    def test_a_full_stop_used_instead_of_a_comma(self):
        """เล่มจริงคั่นด้วยจุดแทนจุลภาค — ที่ควรเป็นต้องเปลี่ยนจุดเป็นจุลภาค ไม่ใช่เติมจุลภาค"""
        block = "SUPAPORN KIATTISIN, Ph.D.., ADISORN LEELASANTITHAM. Ph.D."
        self.assertEqual(abstract_committee_missing_degree_commas(block),
                         [("ADISORN LEELASANTITHAM. Ph.D.",
                           "ADISORN LEELASANTITHAM, Ph.D.")])
        self.assertEqual(split_abstract_committee(block)[0],
                         ["SUPAPORN KIATTISIN", "ADISORN LEELASANTITHAM."])

    def test_only_a_separator_dot_is_dropped_not_an_initial(self):
        """จุดที่เล่มใช้แทนจุลภาคต้องตัด แต่จุดของอักษรย่อในชื่อห้ามตัด"""
        self.assertEqual(_drop_separator_dot("ADISORN LEELASANTITHAM."),
                         "ADISORN LEELASANTITHAM")
        self.assertEqual(_drop_separator_dot("SOMCHAI J."), "SOMCHAI J.")
        self.assertEqual(_drop_separator_dot("WATCHARAPONG CHOOKAEW"),
                         "WATCHARAPONG CHOOKAEW")

    def test_properly_punctuated_block_is_untouched(self):
        block = "CHAKRIT SUVANJUMRAT, D.Eng., WATCHARAPONG CHOOKAEW, D.Eng."
        self.assertEqual(abstract_committee_missing_degree_commas(block), [])
        self.assertEqual(split_abstract_committee(block)[0],
                         ["CHAKRIT SUVANJUMRAT", "WATCHARAPONG CHOOKAEW"])

    def test_thai_block_without_a_comma(self):
        block = "บุรัสกร โตรัตน, ปร.ด., กฤษณ รักษาชีวจริญ ปร.ด."
        self.assertEqual(abstract_committee_missing_degree_commas(block),
                         [("กฤษณ รักษาชีวจริญ ปร.ด.", "กฤษณ รักษาชีวจริญ, ปร.ด.")])
        self.assertEqual(split_abstract_committee(block)[0],
                         ["บุรัสกร โตรัตน", "กฤษณ รักษาชีวจริญ"])

    def test_a_plain_name_is_not_split(self):
        """ชื่อธรรมดาที่ไม่มีคุณวุฒิห้อยท้าย ต้องไม่ถูกตัด"""
        block = "CHAKRIT SUVANJUMRAT, D.Eng., WATCHARAPONG CHOOKAEW"
        self.assertEqual(abstract_committee_missing_degree_commas(block), [])
        self.assertEqual(split_abstract_committee(block)[0],
                         ["CHAKRIT SUVANJUMRAT", "WATCHARAPONG CHOOKAEW"])


class TextCopiedFromTheBookIsNeverTranslated(unittest.TestCase):
    """ค่าที่คัดมาจากเล่มอยู่ในเครื่องหมายคำพูด กดสลับรายงานเป็นอังกฤษแล้วต้องคงไว้ทั้งก้อน

    เจ้าหน้าที่สั่ง (ก.ย. 2569) "กดสลับรายงานเป็นอังกฤษแล้วข้อความจากเล่มถูกแปลทับ แก้ไข"
    trWhole() คงค่าที่จับได้ไว้ตามเดิมเฉพาะเมื่อกลุ่มจับครอบเครื่องหมายคำพูดมาด้วย
    กฎที่เขียนว่า "(.+?)" จึงส่งข้อความจากเล่มไปแปลต่อด้วยกฎเศษคำ เล่มไทย 6736605 NSCN/M
    ได้ multiple terms: "the reference list / บรรณานุกรม" และหัวข้อประวัติที่ต้องแก้เป็น
    "ประวัติผู้วิจัย" กลายเป็น Must be changed to "Biography" ซึ่งเป็นคำสั่งที่ผิด
    """

    @property
    def report_html(self):
        return (Path(checker_module.__file__).parent
                / "templates" / "report.html").read_text(encoding="utf-8")

    def test_no_rule_captures_inside_the_quotes(self):
        """ควบคุมเชิงลบของทั้งชุด — คืนกฎข้อไหนกลับเป็น "(.+?)" แล้วข้อนี้ต้องตก"""
        self.assertNotIn('"(.+?)"', self.report_html)

    def test_the_real_rules_keep_the_value(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th in ('หัวบทเขียนว่า "รายการอ้างอิง"',
                   'พบ "ประวัติผู้วิจัย"',
                   'หัวข้อ "สารบัญตาราง"',
                   'ต้องแก้เป็น "ประวัติผู้วิจัย"',
                   'หัวข้อในหน้านี้เลือกหลายคำ: "รายการอ้างอิง / บรรณานุกรม"'):
            en = i18n.tr_en(th, pairs)
            for quoted in re.findall(r'"[^"]*"', th):
                self.assertIn(quoted, en, f"{th} -> {en}")

    def test_the_gate_catches_a_value_that_was_translated(self):
        """ด่าน --corpus ต้องจับได้เองในอนาคต ไม่ใช่รอให้เจ้าหน้าที่มาบอก"""
        import tools.check_i18n as i18n
        self.assertTrue(i18n.translation_problems('พบ "ประวัติผู้วิจัย"', 'found "Biography"'))
        self.assertEqual(
            i18n.translation_problems('พบ "ประวัติผู้วิจัย"', 'found "ประวัติผู้วิจัย"'), [])
        # คำไทยที่หลุดอยู่นอกเครื่องหมายคำพูด ยังต้องจับได้เหมือนเดิม
        self.assertTrue(i18n.translation_problems("ไม่พบกิตติกรรมประกาศ", "ไม่พบ acknowledgements"))


class BoldCannotBeJudgedWithoutABoldFontInTheFile(unittest.TestCase):
    """ไม่มีฟอนต์ไหนในหน้าที่ชื่อบอกว่าหนา = ห้ามสรุปว่า "ไม่เป็นตัวหนา"

    เจ้าหน้าที่แจ้ง (ก.ย. 2569) ว่าข้อ "หัวข้อหลักในสารบัญไม่เป็นตัวหนา 11 หัวข้อ"
    ของเล่ม 6736605 NSCN/M ต้องกดผ่าน "เพราะว่าในเล่มมันเป็นตัวหนา" — เล่มนั้นทำตัวหนา
    ด้วยการวาดตัวอักษรเดิมซ้ำเป็นเส้นขอบ (faux bold, text render mode 2) ทั้งไฟล์จึงมีแต่
    ฟอนต์ THSarabunNew ธรรมดาชื่อเดียว (หน้าสารบัญมีการวาดเส้นทับ 104 จุด) pdfplumber
    ไม่ได้ส่ง text render mode ออกมา ระบบจึงดูไม่ออกว่าหนา

    อีกกรณีที่ดูจากชื่อไม่ได้เหมือนกันคือชื่อฟอนต์ย่อยแบบ "CIDFont+F1", "F2" ที่ตั้งไล่
    ตามลำดับที่พบในหน้านั้น ๆ (เล่มจริงเคยถูกฟ้องว่า "ไม่เป็นตัวหนา 13 หัวข้อ")
    """

    class _Page:
        def __init__(self, fonts):
            self.chars = [{"text": "A", "fontname": f} for f in fonts]

    def test_a_file_without_any_bold_font_is_undetectable(self):
        """เล่ม 6736605: ทั้งหน้ามี THSarabunNew ชื่อเดียว แต่หัวข้อหนาจริงในเล่ม"""
        self.assertTrue(bold_is_undetectable(self._Page(["BCDEEE+THSarabunNew"])))
        self.assertTrue(bold_is_undetectable(self._Page(["TimesNewRomanPSMT"])))

    def test_anonymous_subset_names_mean_undetectable(self):
        page = self._Page(["CIDFont+F1", "CIDFont+F2", "CIDFont+F3"])
        self.assertTrue(bold_is_undetectable(page))

    def test_a_file_with_a_bold_font_stays_detectable(self):
        """ควบคุมเชิงลบ — เล่มที่มีฟอนต์ตัวหนาจริง (8 ใน 9 เล่มทดสอบ) ยังตรวจตามปกติ"""
        for fonts in (
            ["TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT"],
            ["BCDIEE+THSarabunNew", "BCDEEE+THSarabunNew-Bold"],
            ["CIDFont+F1", "ABCDEF+ArialBold"],
        ):
            self.assertFalse(bold_is_undetectable(self._Page(fonts)), fonts)

    def test_page_without_text_is_not_treated_as_undetectable(self):
        self.assertFalse(bold_is_undetectable(self._Page([])))


class StudentNameAndIdMustShareOneLine(unittest.TestCase):
    """template กำหนดบรรทัดเดียวว่า "ชื่อ นามสกุล  รหัส  รหัสหลักสูตร/ระดับ"

    เจ้าหน้าที่สั่งว่า "ช่วงนี้มันต้องตรวจทั้งชื่อและรหัสนะ" — เดิมค้นชื่อกับรหัสแยกกัน
    ทั้งหน้า เล่มที่พิมพ์ชื่อไว้คนละบรรทัดกับรหัสจึงผ่านได้ทั้งที่ผิดรูปแบบ
    """

    def _run(self, page, name="เอมิกา หงสชั้น", student_id="6526627 NSMY/M"):
        rep = Report()
        _check_student_line_pairs_name_with_id(
            rep, page, name, student_id, "บทคัดย่อไทย (หน้า ง)", "ชื่อภาษาไทย")
        return rep

    def test_same_line_passes(self):
        rep = self._run("ชื่อเรื่อง\nเอมิกา หงสชั้น 6526627 NSMY/M\nพย.ม. (การพยาบาล)")
        self.assertEqual(sum(len(v) for v in rep.zones.values()), 0)

    def test_name_on_another_line_is_flagged(self):
        rep = self._run("ชื่อเรื่อง\nเอมิกา หงสชั้น\n6526627 NSMY/M\nพย.ม. (การพยาบาล)")
        oranges = [it["found"] for it in rep.zones["ORANGE"]]
        self.assertEqual(len(oranges), 1)
        self.assertIn("ไม่มีชื่อภาษาไทยอยู่ด้วย", oranges[0])
        self.assertIn("6526627 NSMY/M", oranges[0])

    def test_page_without_an_id_line_is_left_to_the_id_rule(self):
        """ไม่มีบรรทัดรหัสเลย = กฎรหัสนักศึกษาฟ้องไปแล้ว ห้ามฟ้องซ้ำ"""
        rep = self._run("ชื่อเรื่อง\nเอมิกา หงสชั้น\nพย.ม. (การพยาบาล)")
        self.assertEqual(sum(len(v) for v in rep.zones.values()), 0)

    def test_wrong_id_is_left_to_the_id_rule(self):
        rep = self._run("เอมิกา หงสชั้น\n6536627 NSMY/M", student_id="6526627 NSMY/M")
        self.assertEqual(sum(len(v) for v in rep.zones.values()), 0)

    def test_finds_the_line_that_carries_the_id(self):
        page = "ชื่อเรื่อง\nEMIKA HONGCHAN 6526627 NSMY/M\nบทคัดยอ"
        self.assertEqual(student_id_line(page), "EMIKA HONGCHAN 6526627 NSMY/M")
        self.assertEqual(student_id_line("ชื่อเรื่อง\nบทคัดยอ"), "")


class AbstractCommitteeBlockStopsAtTheAbstractHeading(unittest.TestCase):
    """บล็อกรายชื่อกรรมการต้องหยุดที่หัวข้อบทคัดย่อ แม้วรรณยุกต์จะหายตอนดึงข้อความ

    การดึงข้อความจาก PDF ไทยทำวรรณยุกต์/การันต์หายได้ เล่มจริงได้ "บทคัดยอ" (ไม่มี ่)
    ตัวหยุดเดิมเทียบตรงตัวกับ "บทคัดย่อ" จึงหาไม่เจอ แล้วบล็อกลากยาวกินเนื้อความ
    บทคัดย่อเข้ามา 4 บรรทัด ระบบเลยฟ้องผิดสองข้อรวดบนเล่มที่รูปแบบถูกต้อง
        รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ      <- คือเลขข้อ "1)" ในบทคัดย่อ
        ไม่มีจุลภาคคั่นหน้าชื่อ "บทคัดยอ การศึกษาวิจัย..."  <- คือย่อหน้าแรกทั้งย่อหน้า
    """

    # ข้อความตามที่ระบบดึงได้จริงจากเล่มที่เจ้าหน้าที่ส่งมา (วรรณยุกต์หายหลายตัว)
    PAGE = "\n".join([
        "ง",
        "การศึกษาความพรอมในการปรับเปลี่ยนเปนองคกรดิจิทัลของกำลังพล",
        "วรรณคดี มณฑลจรัส 6537481 SHPP/ M",
        "รป.ม. (นโยบายสาธารณะและการจัดการภาครัฐ)",
        "คณะกรรมการที่ปรึกษาวิทยานิพนธ: บุรัสกร โตรัตน, ปร.ด., กฤษณ รักษาชีวจริญ, ปร.ด.",
        "บทคัดยอ",
        "การศึกษาวิจัยครั้งนี้มีวัตถุประสงคเพื่อ 1) ศึกษาระดับความพรอมตอการปรับเปลี่ยน",
        "ดิจิทัลของกำลังพล 2) เปรียบเทียบความแตกตางของระดับความพรอม",
    ])

    def test_block_holds_only_the_committee_line(self):
        is_english, block = abstract_committee_block(self.PAGE)
        self.assertFalse(is_english)
        self.assertEqual(block, "บุรัสกร โตรัตน, ปร.ด., กฤษณ รักษาชีวจริญ, ปร.ด.")
        self.assertNotIn("การศึกษาวิจัย", block)

    def test_correct_page_is_not_reported(self):
        rep = Report()
        _check_abstract_committees(rep, {}, [], [0], [self.PAGE], lambda i: "หน้า ง")
        self.assertEqual(sum(len(v) for v in rep.zones.values()), 0,
                         [it["found"] for v in rep.zones.values() for it in v])

    def test_block_stops_even_when_the_heading_is_unreadable(self):
        """ไม่มีหัวข้อบทคัดย่อให้จับเลย ก็ยังต้องหยุดถูก

        เจ้าหน้าที่ทักว่า "ระบบควรดูที่คำ และพิจารณาว่าคืออะไร ไม่ใช่จำบรรทัด
        ถ้าดูที่บรรทัดแล้วแต่ละเล่มไม่เท่ากัน ก็ตรวจเพี้ยน" — รายชื่อกรรมการห่อคำ
        กี่บรรทัดก็ได้ตามความยาวชื่อ จึงห้ามนับบรรทัดตัดสิน
        """
        page = "\n".join([
            "คณะกรรมการที่ปรึกษาวิทยานิพนธ: บุรัสกร โตรัตน, ปร.ด., กฤษณ รักษาชีวจริญ, ปร.ด.",
            "การศึกษาวิจัยครั้งนี้มีวัตถุประสงคเพื่อ 1) ศึกษาระดับความพรอมตอการปรับเปลี่ยน",
            "ดิจิทัลของกำลังพล 2) เปรียบเทียบความแตกตางของระดับความพรอม",
        ])
        _is_english, block = abstract_committee_block(page)
        self.assertEqual(block, "บุรัสกร โตรัตน, ปร.ด., กฤษณ รักษาชีวจริญ, ปร.ด.")

    def test_a_name_wrapped_without_its_degree_is_still_joined(self):
        """ชื่อถูกห่อคำไปบรรทัดถัดไปโดยบรรทัดแรกไม่มีคุณวุฒิเลย ต้องต่อให้ครบ"""
        page = "\n".join([
            "ADVISORY COMMITTEE: SOMCHAI",
            "JAIDEE, Ph.D.",
            "ABSTRACT",
            "Body text here.",
        ])
        _is_english, block = abstract_committee_block(page)
        self.assertEqual(block, "SOMCHAI JAIDEE, Ph.D.")

    def test_english_page_still_stops_at_ABSTRACT(self):
        page = "\n".join([
            "iv", "TITLE OF THE THESIS",
            "PIYAORN CHORNCHOEM 6136017 TMTM/D",
            "Ph.D. (TROPICAL MEDICINE)",
            "THESIS ADVISORY COMMITTEE: NARISARA CHANTRATITA, Ph.D., NITAYA",
            "INDRAWATTANA, Ph.D.",
            "ABSTRACT",
            "Probiotics are widely marketed as dietary supplements (1) and dairy products.",
        ])
        is_english, block = abstract_committee_block(page)
        self.assertTrue(is_english)
        self.assertNotIn("Probiotics", block)
        self.assertIn("INDRAWATTANA", block)


class EnglishReportHasNoThaiLeftOver(unittest.TestCase):
    """ประโยคที่ระบบ "ประกอบขึ้นเอง" ต้องแปลอังกฤษได้ครบ ไม่มีไทยปน

    ด่าน check_i18n --corpus ตรวจจากเล่มทดสอบ 3 เล่ม ซึ่งไม่เคยผลิตข้อความบางแบบเลย
    เจ้าหน้าที่จึงเจอของจริงว่า 'ชื่อบท in the document reads "DISCUSSIONS"' และ
    'Counted 5 กรรมการที่ปรึกษา on this page' บนเล่มที่ไม่ได้อยู่ในชุดทดสอบ

    ชุดนี้จึงไม่พึ่งเล่ม แต่เรียก describe_diff จริงเพื่อสร้าง "รูปประโยคทุกแบบ"
    ที่มันผลิตได้ (แทนที่ / ขาด / เกิน) แล้วยัดเข้าประโยคของผู้เรียกทุกตัว
    """

    @classmethod
    def setUpClass(cls):
        tools = Path(__file__).resolve().parents[1] / "tools"
        sys.path.insert(0, str(tools))
        import check_i18n
        cls.i18n = check_i18n
        _block, cls.pairs = check_i18n.load_tr()

    def _thai_left(self, thai):
        english = self.i18n.tr_en(thai, self.pairs)
        # ค่าที่อยู่ในเครื่องหมายคำพูดคือข้อความจากเล่มจริง ต้องคงเป็นไทยอยู่แล้ว
        stripped = re.sub(r'"[^"]*"', "", english)
        return [w for w in re.findall(r"[ก-๙]+", stripped)
                if w not in self.i18n.THAI_PAGE_LETTERS and w not in self.i18n.KEEP_THAI]

    # (ข้อความที่พบ, ข้อความที่ถูกต้อง) ครอบ opcode ของ difflib ครบทุกแบบ
    DIFFS = [
        ("DISCUSSIONS", "DISCUSSION"),                       # เกินมา
        ("SUBMITTED IN PARTIAL", "A THESIS SUBMITTED IN PARTIAL"),   # ขาด
        ("CONCLUSIONS AND RECOMMENDATIONS",
         "CONCLUSION AND RECOMMENDATIONS"),                  # แทนที่
        ("ประวัติผู้จัย", "ประวัติผู้วิจัย"),                          # ขาด (ไทย)
        ("REQUIREMENT FOR THE DEGREE", "REQUIREMENTS FOR THE DEGREE"),
    ]

    def test_every_diff_phrase_has_an_english_rule(self):
        for found, expected in self.DIFFS:
            diff = describe_diff(found, expected)
            self.assertTrue(diff, f"describe_diff ว่างสำหรับ {found!r}")
            self.assertEqual(self._thai_left(diff), [],
                             f'แปลไม่ครบ: {diff!r} -> {self.i18n.tr_en(diff, self.pairs)!r}')

    def test_diff_phrases_read_naturally_inside_their_sentences(self):
        """ผู้เรียก describe_diff ทุกตัวต่อท้ายประโยคของตัวเอง ต้องแปลได้ทั้งประโยค"""
        for found, expected in self.DIFFS:
            diff = describe_diff(found, expected)
            for sentence in (
                f'ชื่อบทในเล่มเขียนว่า "{found}" {diff}',
                f'ชื่อเรื่องในเล่มเขียนว่า "{found}" {diff}',
                f'หน้าปกพิมพ์ "{found}" ไม่ตรงข้อความบังคับ (ข้อความประเภทงาน) {diff}',
                f'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "{found}" {diff}',
                f'ช่องประธานหลักสูตร (มุมล่างขวา) เขียนว่า "{found}" {diff}',
                f'ช่องประธานหลักสูตร (มุมล่างขวา) สะกดชื่อสาขาผิด เขียนว่า "{found}" {diff}',
                f'ช่องคณบดีคณะ (มุมล่างขวา) สะกดชื่อคณะผิด เขียนว่า "{found}" {diff}',
            ):
                self.assertEqual(
                    self._thai_left(sentence), [],
                    f'แปลไม่ครบ: {sentence!r} -> {self.i18n.tr_en(sentence, self.pairs)!r}')

    def test_committee_count_sentence_translates_both_labels(self):
        """ป้าย "กรรมการ"/"กรรมการที่ปรึกษา" ถูกยัดเป็นตัวแปรกลางประโยค ต้องแปลด้วย"""
        for label in ("กรรมการ", "กรรมการที่ปรึกษา"):
            for thai in (
                f'นับรายชื่อ{label}บนหน้านี้ได้ 5 คน แต่ข้อมูลอนุมัติมี 4 คน '
                f'ระบบอ่านได้ว่า 1. "INGA THORSDOTTIR"',
                f'ต้องมี{label} 4 คนตามข้อมูลอนุมัติ (บฑ.)',
            ):
                self.assertEqual(self._thai_left(thai), [],
                                 f'แปลไม่ครบ: {thai!r} -> {self.i18n.tr_en(thai, self.pairs)!r}')


class TheNamePrintedInTheStudentSlotIsWhatGetsReported(unittest.TestCase):
    """ต้องรายงาน "ข้อความที่อยู่ในช่องของชื่อ" ไม่ใช่บรรทัดที่คล้ายชื่อที่สุดทั้งหน้า

    เล่มจริงสองเล่มที่เจ้าหน้าที่ส่งมา (ก.ย. 2569) ลืมแก้ placeholder ของ template
    เหลือคำว่า "FIRSTNAME LASTNAME" ไว้ทั้งบนหน้าปกและหน้าบทคัดย่อ ระบบรายงานว่า
    เล่มเขียนชื่อนักศึกษาว่า "OF PM2.5 IN NORTHERN THAILAND" (เศษชื่อเรื่อง) และ
    "ABSTRACT" (หัวข้อ) เพราะการวัดความคล้ายทีละบรรทัดให้คะแนนข้อความพวกนั้นสูงกว่า
    บรรทัดชื่อจริง เจ้าหน้าที่จึงได้คำสั่งให้ไปแก้ข้อความที่ไม่ได้อยู่ในช่องนั้นเลย

    ทั้งสามหน้าชี้ช่องได้จากโครงสร้างของ template: หน้าปกใช้บรรทัดก่อนข้อความ
    "A THESIS SUBMITTED..." หน้าลงนามใช้บรรทัดเหนือป้าย "Candidate"/"ผู้วิจัย"
    หน้าบทคัดย่อใช้ข้อความหน้ารหัสนักศึกษา
    """

    NAME = "NITTAYA CHAKHAMRUN"
    TITLE = ("GRID BASED EMISSION INVENTORY AND REGIONAL SCALE AIR POLLUTION "
             "MODEL OF PM2.5 IN NORTHERN THAILAND")
    COVER = NEWLINE.join([
        "GRID BASED EMISSION INVENTORY",
        "AND REGIONAL SCALE AIR POLLUTION MODEL",
        "OF PM2.5 IN NORTHERN THAILAND",
        "FIRSTNAME LASTNAME",
        "A THESIS SUBMITTED IN PARTIAL FULFILLMENT",
        "OF THE REQUIREMENTS FOR THE DEGREE OF",
        "DOCTOR OF PHILOSOPHY (ENVIRONMENTAL TECHNOLOGY)",
        "FACULTY OF GRADUATE STUDIES",
        "MAHIDOL UNIVERSITY",
        "2026",
        "COPYRIGHT OF MAHIDOL UNIVERSITY",
    ])
    THAI_COVER = NEWLINE.join([
        "การมีส่วนร่วมของประชาชนในการประเมินผลกระทบสิ่งแวดล้อม",
        "ชื่อ นามสกุล",
        "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
        "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล",
        "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล",
    ])
    SIGNATURE = NEWLINE.join([
        "ii",
        "Thesis",
        "entitled",
        "GRID BASED EMISSION INVENTORY",
        "was submitted to the Faculty of Graduate Studies, Mahidol University",
        "Thesis Advisory Committees",
        "First Name Last name, Asst.Prof Thanakrit Neamhom,",
        "Candidate Ph.D (Environmental Technology)",
        "Mahidol University",
    ])
    ABSTRACT = NEWLINE.join([
        "v",
        "GRID BASED EMISSION INVENTORY",
        "AND REGIONAL SCALE AIR POLLUTION MODEL",
        "FIRSTNAME LASTNAME 6636201 PHEH/M",
        "Ph.D. (ENVIRONMENTAL TECHNOLOGY)",
        "THESIS ADVISORY COMMITTEE : THANAKRIT NEAMHOM, Ph.D",
        "ABSTRACT",
        "Coffee cultivation and primary processing contribute significantly.",
    ])

    def test_the_cover_slot_holds_the_placeholder(self):
        self.assertEqual(
            checker_module.cover_printed_name(self.COVER, self.TITLE),
            "FIRSTNAME LASTNAME")

    def test_the_thai_cover_slot_is_found_by_its_own_template_wording(self):
        self.assertEqual(
            checker_module.cover_printed_name(self.THAI_COVER), "ชื่อ นามสกุล")

    def test_the_signature_slot_holds_the_placeholder(self):
        """สองคอลัมน์ถูกดึงมารวมบรรทัดเดียว ชื่อนักศึกษาคือท่อนซ้ายก่อนจุลภาค"""
        self.assertEqual(
            checker_module.signature_printed_name(self.SIGNATURE),
            "First Name Last name")

    def test_the_abstract_slot_holds_the_placeholder(self):
        self.assertEqual(
            checker_module.abstract_printed_name(self.ABSTRACT),
            "FIRSTNAME LASTNAME")

    def test_similarity_alone_reports_text_from_somewhere_else(self):
        """ควบคุมเชิงลบ: วิธีเดิมได้เศษชื่อเรื่อง หัวข้อ และคุณวุฒิมาแทนชื่อ"""
        self.assertEqual(checker_module.closest_text_line(self.COVER, self.NAME),
                         "OF PM2.5 IN NORTHERN THAILAND")
        for page in (self.ABSTRACT, self.SIGNATURE):
            self.assertNotIn(
                "LASTNAME",
                checker_module.closest_text_line(page, self.NAME).upper())

    def test_a_cover_without_any_name_does_not_blame_the_title(self):
        """เล่มลืมพิมพ์ชื่อ = ช่องว่างเปล่า ห้ามรายงานเศษชื่อเรื่องว่าเป็นชื่อนักศึกษา"""
        no_name = self.COVER.replace("FIRSTNAME LASTNAME" + NEWLINE, "")
        self.assertEqual(
            checker_module.cover_printed_name(no_name, self.TITLE), "")

    def test_pages_without_the_template_anchor_say_nothing(self):
        plain = "ABSTRACT" + NEWLINE + "Coffee cultivation."
        self.assertEqual(checker_module.cover_printed_name(plain), "")
        self.assertEqual(checker_module.signature_printed_name(plain), "")
        self.assertEqual(checker_module.abstract_printed_name(plain), "")

    # ถ้อยคำที่ตามหลังชื่อนักศึกษาบนหน้าปก ไล่มาจาก template ครบทั้ง 18 ใบ
    # (นานาชาติ / เล่มอังกฤษของหลักสูตรไทย / เล่มไทย คูณสามประเภทเล่ม คูณสองรูปแบบ)
    COVER_STOPS = [
        "A THESIS SUBMITTED IN PARTIAL FULFILLMENT",
        "A THEMATIC PAPER SUBMITTED IN PARTIAL FULFILLMENT",
        "AN INDEPENDENT STUDY SUBMITTED IN PARTIAL FULFILLMENT",
        "A DISSERTATION SUBMITTED IN PARTIAL FULFILLMENT",
        "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา",
        "สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา",
        "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา",
    ]

    def test_the_cover_anchor_covers_every_template(self):
        """เล่มการค้นคว้าอิสระภาษาอังกฤษใช้ "AN" ไม่ใช่ "A" — เคยหลุดไป 4 ใบจาก 18"""
        for stop in self.COVER_STOPS:
            page = NEWLINE.join(["ชื่อเรื่อง", "FIRSTNAME LASTNAME", stop,
                                 "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"])
            self.assertEqual(checker_module.cover_printed_name(page),
                             "FIRSTNAME LASTNAME", stop)

    def test_the_signature_anchor_covers_both_languages(self):
        """template อังกฤษใช้ป้าย "Candidate" 24 ใบ เล่มไทยใช้ "ผู้วิจัย" 12 ใบ"""
        for label, name in (("Candidate Ph.D (Environmental Technology)",
                             "First Name Last name"),
                            ("ผู้วิจัย Ph.D. (Social Science)", "ชื่อ นามสกุล")):
            page = NEWLINE.join(["วิทยานิพนธ์", "เรื่อง", "ชื่อเรื่อง",
                                 name + ", รองศาสตราจารย์ คนางค์ คันธมธุรพจน์,",
                                 label])
            self.assertEqual(checker_module.signature_printed_name(page), name)

    def test_all_three_slots_are_wired_into_the_check(self):
        """ควบคุมเชิงลบ: ถ้าลืมต่อสาย ตัวตรวจจะกลับไปวัดความคล้ายทั้งหน้าเงียบ ๆ"""
        source = inspect.getsource(checker_module.run_check)
        for call in ("cover_printed_name(", "signature_printed_name(",
                     "abstract_printed_name("):
            self.assertIn(call, source)

    def test_the_reported_sentence_names_the_placeholder(self):
        compared = checker_module.compare_values(
            checker_module.abstract_printed_name(self.ABSTRACT), self.NAME,
            "student_name")
        self.assertEqual(
            checker_module.mismatch_detail("ชื่อภาษาอังกฤษ", compared, self.NAME),
            'ชื่อภาษาอังกฤษในเล่มเขียนว่า "FIRSTNAME LASTNAME"')


class EachAbstractPageCarriesOnlyItsOwnLanguageTitle(unittest.TestCase):
    """หน้าบทคัดย่อไทยต้องไม่มีชื่อเรื่องภาษาอังกฤษ (เจ้าหน้าที่ยืนยัน ก.ย. 2569)

    template วางชื่อเรื่องภาษาเดียวไว้หัวหน้าบทคัดย่อแต่ละภาษา — หน้าอังกฤษขึ้นต้นด้วย
    "THESIS TITLE" หน้าไทยขึ้นต้นด้วย "หัวข้อวิทยานิพนธ์ภาษาไทย" กฎ "ชื่อเรื่องภาษาเดียว"
    เดิมตัดสินจากภาษาของเล่ม จึงครอบไม่ถึงหน้าบทคัดย่อที่ตั้งใจใช้คนละภาษากันอยู่แล้ว
    """

    TH = "การประเมินการปลดปล่อยก๊าซเรือนกระจกจากการเพาะปลูกกาแฟ และการแปรรูปกาแฟขั้นต้น"
    EN = ("THE EVALUATION OF GREENHOUSE GAS EMISSIONS IN PRIMARY COFFEE "
          "CULTIVATION AND PRIMARY PROCESSING")
    TAIL = NEWLINE.join([
        "ณัฐรดา วิชานุชิต 6636201 PHEH/M",
        "วท.ม.(อนามัยสิ่งแวดล้อม)",
        "บทคัดย่อ",
        "การเพาะปลูกและการแปรรูปกาแฟขั้นต้นเป็นแหล่งสำคัญของการปลดปล่อยก๊าซเรือนกระจก",
    ])

    def test_a_thai_abstract_page_with_only_the_thai_title_is_clean(self):
        page = NEWLINE.join(["vii", self.TH, self.TAIL])
        self.assertEqual(checker_module.title_printed_on_page(page, self.EN), "")

    def test_the_english_title_added_to_the_thai_abstract_is_reported(self):
        page = NEWLINE.join(["vii", self.TH, self.EN, self.TAIL])
        self.assertIn("GREENHOUSE GAS",
                      checker_module.title_printed_on_page(page, self.EN))

    def test_the_rule_reaches_the_abstract_pages_at_all(self):
        """ควบคุมเชิงลบ: ถ้าลืมต่อสายหน้าบทคัดย่อเข้ากฎ จะไม่มีตำแหน่งนี้ในโค้ดเลย"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("abstract_title_spots", source)
        self.assertIn("หน้าบทคัดย่อ", source)

    def test_both_wordings_have_an_english_translation(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
            ("หน้าบทคัดย่อภาษาไทยต้องมีเฉพาะชื่อเรื่องภาษาไทย",
             "The Thai abstract page must carry the Thai title only"),
            ("หน้าบทคัดย่อภาษาอังกฤษต้องมีเฉพาะชื่อเรื่องภาษาอังกฤษ",
             "The English abstract page must carry the English title only"),
        ):
            self.assertEqual(i18n.tr_en(thai, pairs), english)


class TheReferenceHeadingIsReportedOnThePageThatCarriesIt(unittest.TestCase):
    """หน้าอ้างอิงที่เลือกสองคำ ต้องฟ้องที่หน้านั้น ไม่ใช่ฟ้องสารบัญที่ถูกอยู่แล้ว

    เล่มจริง (ก.ย. 2569) พิมพ์หัวข้อหน้า 116 ว่า "REFERENCES/BIBLIOGRAPHY" ส่วนสารบัญ
    เขียน "REFERENCES" ถูกต้อง ระบบเทียบกันเป็นเซตแล้วรายงานได้คำแรกคำเดียว จึงได้
    ประโยคที่ขัดกันเอง 'สารบัญใช้คำ "REFERENCES" แต่หน้าอ้างอิงจริงใช้ "REFERENCES"'
    พร้อมสั่งให้แก้สารบัญเป็นคำเดิม
    """

    def test_the_page_heading_with_two_terms_yields_two_terms(self):
        self.assertEqual(
            checker_module.reference_terms("REFERENCES/BIBLIOGRAPHY"),
            ["REFERENCES", "BIBLIOGRAPHY"])

    def test_a_single_term_page_still_compares_against_the_toc(self):
        self.assertEqual(checker_module.reference_terms("BIBLIOGRAPHY"),
                         ["BIBLIOGRAPHY"])
        self.assertNotEqual(set(checker_module.reference_terms("REFERENCES")),
                            set(checker_module.reference_terms("BIBLIOGRAPHY")))

    def test_the_comparison_is_skipped_when_the_page_uses_more_than_one_term(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("page_one_word = len(page_terms) == 1", source)

    def test_the_page_finding_says_what_is_wrong(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("หัวข้อในหน้านี้เลือกหลายคำ", source)

    def test_that_wording_has_an_english_translation(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(
            i18n.tr_en('หัวข้อในหน้านี้เลือกหลายคำ: "REFERENCES/BIBLIOGRAPHY"', pairs),
            'The heading on this page uses multiple terms: "REFERENCES/BIBLIOGRAPHY"')


class Update14LateFee(unittest.TestCase):
    """ค่าปรับ (อัปเดต 1.4 เจ้าของสั่ง 19 ต.ค. 2569): ครบกำหนด = สอบผ่าน + 20 วัน ส่งหลังจากนั้น = ปรับ"""

    def test_submitting_on_the_due_date_is_not_late(self):
        fee = checker_module.late_fee("30 November 2023", "2023-12-20")
        self.assertEqual(fee["due"].isoformat(), "2023-12-20")
        self.assertFalse(fee["late"])
        self.assertEqual(fee["days_late"], 0)

    def test_the_day_after_the_due_date_is_late(self):
        fee = checker_module.late_fee("30 November 2023", "2023-12-21")
        self.assertTrue(fee["late"])
        self.assertEqual(fee["days_late"], 1)

    def test_thai_buddhist_dates_and_year_change(self):
        fee = checker_module.late_fee("วันที่ 11 พฤษภาคม พ.ศ. 2569", "2026-06-01")
        self.assertEqual(fee["due"].isoformat(), "2026-05-31")
        self.assertEqual(fee["days_late"], 1)
        fee = checker_module.late_fee("31 December 2025", "2026-01-21")
        self.assertEqual(fee["due"].isoformat(), "2026-01-20")
        self.assertTrue(fee["late"])

    def test_other_written_forms_of_the_exam_date(self):
        for text in ("November 30, 2023", "30 November, 2023", "30 Nov 2023",
                     "30 November 2023 / 30 พฤศจิกายน 2566"):
            with self.subTest(text=text):
                fee = checker_module.late_fee(text, "2023-12-20")
                self.assertEqual(fee["exam"].isoformat(), "2023-11-30")

    def test_unreadable_dates_mean_staff_choose_the_fee(self):
        self.assertIsNone(checker_module.late_fee("ไม่ทราบ", "2023-12-20"))
        self.assertIsNone(checker_module.late_fee("30 November 2023", ""))
        self.assertIsNone(checker_module.late_fee("31 February 2024", "2024-03-01"))


class Update14SignatureLayoutText(unittest.TestCase):
    """ข้อความโครงสร้างหน้าลงนามมีเฉพาะข้อที่ติ้กไม่ผ่าน เรียงเลขใหม่ (อัปเดต 1.4)"""

    def setUp(self):
        self.choice = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_LAYOUT_WRONG"][1]

    def test_only_failed_items_are_listed_and_renumbered(self):
        text = checker_module.signature_layout_text(self.choice["text"], {2, 5})
        items = [ln for ln in text.split(NEWLINE) if re.match(r"^\(\d\)", ln)]
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0].startswith("(1) หากมีคณะกรรมการเกิน 5 ท่าน"))
        self.assertTrue(items[1].startswith("(2) คุณวุฒิของอาจารย์ทุกท่าน"))
        self.assertIn("กรุณาปรับโครงสร้างหน้าลงนาม", text)
        self.assertTrue(text.endswith("https://bit.ly/4jXLjgw"))
        self.assertIn(NEWLINE + NEWLINE + "ดูตัวอย่าง", text)

    def test_no_item_given_means_the_full_wording(self):
        self.assertEqual(checker_module.signature_layout_text(self.choice["text"], set()),
                         self.choice["text"])

    def test_both_languages_keep_the_same_line_count(self):
        for failed in ({1}, {3, 4}, {1, 2, 3, 4, 5}):
            th = checker_module.signature_layout_text(self.choice["text"], failed)
            en = checker_module.signature_layout_text(self.choice["text_en"], failed)
            self.assertEqual(len([l for l in th.split(NEWLINE) if l.strip()]),
                             len([l for l in en.split(NEWLINE) if l.strip()]), failed)

    def test_the_summary_follows_the_ticked_items(self):
        report = checker_module.check_result(checker_module.Report(), {"front_label_style": "thai"})
        text = checker_module.plain_summary(
            report, staff=["SIGNATURE_LAYOUT_WRONG", "SIGNATURE_LAYOUT_ITEM_4", "BOGUS"])
        self.assertIn("ในหน้าลงนาม (หน้า ก - ข)", text)
        self.assertIn("(1) ลบตำแหน่งที่อยู่ใต้คุณวุฒิ", text)
        self.assertNotIn("(2)", text)
        self.assertNotIn("คุณวุฒิสูงสุด", text)


class Update15SignatureNames(unittest.TestCase):
    """ช่องติ๊ก "รายชื่อไม่ถูกต้อง" / "รายชื่อไม่ครบตามที่ได้รับอนุมัติ" (อัปเดต 1.5 เจ้าของสั่ง 20 ต.ค. 2569)"""

    CONTEXT = {"front_label_style": "thai", "signature_refs": ["หน้า ก", "หน้า ข"],
               "committees": {"advisory": ["มยุรี หอมสนิท", "วันเพ็ญ แก้วปาน"],
                              "exam": ["สมชาย ใจดี", "มยุรี หอมสนิท", "วันเพ็ญ แก้วปาน"]}}

    def _report(self, rep=None, context=None):
        return checker_module.check_result(rep or checker_module.Report(), context or self.CONTEXT)

    def test_each_ticked_page_becomes_a_fix_with_the_approved_names(self):
        report = self._report()
        staff = ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_2", "SIGNATURE_NAMES_ITEM_3"]
        text = checker_module.plain_summary(report, staff=staff)
        self.assertIn("กรุณาแก้ไขทั้งหมด 2 จุด", text)
        # ไม่ยกรายชื่อ ให้ตรวจกับเอกสาร บฑ. เอง (เจ้าของยืนยัน 20 ต.ค. 2569)
        self.assertIn("หน้าลงนาม 1 (หน้า ก)" + NEWLINE + checker_module.SUMMARY_INDENT
                      + "รายชื่อไม่ครบตามที่ได้รับอนุมัติใน บฑ.1" + NEWLINE + checker_module.SUMMARY_INDENT
                      + "กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.1", text)
        self.assertIn("หน้าลงนาม 2 (หน้า ข)" + NEWLINE + checker_module.SUMMARY_INDENT
                      + "รายชื่อไม่ถูกต้องตามที่ได้รับอนุมัติใน บฑ.2" + NEWLINE + checker_module.SUMMARY_INDENT
                      + "กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.2", text)
        self.assertNotIn("มยุรี หอมสนิท", text)
        self.assertEqual(checker_module.zone_counts(report, staff=staff)["RED"], 2)
        self.assertEqual(checker_module.summary_verdict(report, staff=staff), "ไม่ผ่าน")
        # ช่องติ๊กของชีท: หน้าลงนามนับเป็น Cover
        self.assertTrue(checker_module.sheet_row(report, staff=staff)["flags"]["Cover"])

    def test_both_ticks_on_one_page_are_one_item(self):
        staff = ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_1", "SIGNATURE_NAMES_ITEM_2"]
        issues = checker_module.signature_name_issues(self._report(), staff)
        self.assertEqual([i["found"] for i in issues],
                         ["รายชื่อไม่ถูกต้องและไม่ครบตามที่ได้รับอนุมัติใน บฑ.1"])
        self.assertEqual(issues[0]["rule_id"], "FRONT.COMMITTEE")

    def test_nothing_ticked_adds_nothing(self):
        report = self._report()
        for staff in (["SIGNATURE_NAMES_OK"], ["SIGNATURE_NAMES_WRONG"],
                      ["SIGNATURE_NAMES_ITEM_1"],                      # ข้อที่ติ๊กไม่มีตัวเลือก "ผิด" กำกับ
                      ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_9", "SIGNATURE_NAMES_ITEM_x"]):
            with self.subTest(staff=staff):
                self.assertEqual(checker_module.zone_counts(report, staff=staff)["RED"], 0)
                self.assertEqual(checker_module.summary_verdict(report, staff=staff), "ผ่าน")

    def test_short_is_not_repeated_when_the_system_counted_already(self):
        rep = checker_module.Report()
        checker_module._report_committee_count(
            rep, self.CONTEXT["committees"]["advisory"], ["มยุรี หอมสนิท"], "หน้าลงนาม 1 (หน้า ก)")
        report = self._report(rep)
        only_short = ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_2"]
        self.assertEqual(checker_module.signature_name_issues(report, only_short), [])
        self.assertEqual(checker_module.zone_counts(report, staff=only_short)["RED"], 1)
        both = only_short + ["SIGNATURE_NAMES_ITEM_1"]
        self.assertEqual([i["found"] for i in checker_module.signature_name_issues(report, both)],
                         ["รายชื่อไม่ถูกต้องตามที่ได้รับอนุมัติใน บฑ.1"])
        # หน้าลงนาม 2 ไม่ถูกนับโดยระบบ ข้อ "ไม่ครบ" ของหน้านั้นยังแจ้งตามปกติ
        self.assertEqual(len(checker_module.signature_name_issues(
            report, ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_4"])), 1)

    def test_without_approved_names_or_page_labels(self):
        report = self._report(context={"front_label_style": "thai"})
        issues = checker_module.signature_name_issues(
            report, ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_3"])
        self.assertEqual(issues[0]["location"], "หน้าลงนาม 2")
        self.assertEqual(issues[0]["expected"], "กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.2")

    def test_the_names_come_from_the_approved_data_without_titles(self):
        names = checker_module.committee_names_by_kind({"committees": {
            "advisory": [{"name": "ผศ.ดร. มยุรี หอมสนิท", "role": "Major advisor"}], "exam": []}})
        self.assertEqual(names, {"advisory": ["มยุรี หอมสนิท"], "exam": []})
        self.assertEqual(checker_module.committee_names_by_kind({}), {"advisory": [], "exam": []})

    def test_the_new_lines_have_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("รายชื่อไม่ถูกต้องตามที่ได้รับอนุมัติใน บฑ.1", pairs),
                         "The names do not match what GR.1 approved")
        self.assertEqual(i18n.tr_en("รายชื่อไม่ถูกต้องและไม่ครบตามที่ได้รับอนุมัติใน บฑ.2", pairs),
                         "The names are wrong and the list is short of what GR.2 approved")
        self.assertEqual(i18n.tr_en("กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.2", pairs),
                         "Please check the names against GR.2")

    def test_the_card_lists_the_same_four_items_in_both_languages(self):
        _check, wrong = checker_module.STAFF_CHOICE_BY_ID["SIGNATURE_NAMES_WRONG"]
        th = checker_module.signature_layout_items(wrong["text"])
        en = checker_module.signature_layout_items(wrong["text_en"])
        self.assertEqual([n for n, _ in th], [n for n, _k, _p in checker_module.SIGNATURE_NAME_PROBLEMS])
        self.assertEqual([n for n, _ in en], [n for n, _ in th])


class SignaturePreviewTabLabels(unittest.TestCase):
    """ปุ่มสลับหน้าลงนามในขั้นที่ 1: "หน้าลงนาม 1 (ก)" ตามภาษาเล่ม (เจ้าของสั่ง 20 ต.ค. 2569)"""

    PAGES = [{"index": 1, "label": "i"}, {"index": 2, "label": ""}]

    def test_the_label_follows_the_language_of_the_book(self):
        self.assertEqual(checker_module.signature_tab_labels(self.PAGES, "thai"),
                         ["หน้าลงนาม 1 (ก)", "หน้าลงนาม 2 (ข)"])
        for language in ("international", "thai_english"):
            self.assertEqual(checker_module.signature_tab_labels(self.PAGES, language),
                             ["หน้าลงนาม 1 (i)", "หน้าลงนาม 2 (ii)"], language)

    def test_unknown_language_falls_back_to_the_printed_label(self):
        self.assertEqual(checker_module.signature_tab_labels(self.PAGES, ""),
                         ["หน้าลงนาม 1 (i)", "หน้าลงนาม 2"])

    def test_one_page_or_more_than_two(self):
        self.assertEqual(checker_module.signature_tab_labels(self.PAGES[:1], "thai"), ["หน้าลงนาม 1 (ก)"])
        three = self.PAGES + [{"index": 3, "label": ""}]
        self.assertEqual(checker_module.signature_tab_labels(three, "international")[-1], "หน้าลงนาม 3 (iii)")
        self.assertEqual(checker_module.signature_tab_labels([], "thai"), [])


def _pdf_with_pages(pages):
    """PDF เล็ก ๆ ในหน่วยความจำ — แต่ละหน้าเป็นข้อความ (str) หรือภาพเต็มหน้าไม่มีข้อความ (None)

    หรือ (ข้อความ, "w 0 0 h x y") = ภาพตามตำแหน่งนั้นใต้ชั้นข้อความ เช่น แผ่นสแกนที่มีชั้นข้อความ OCR
    ("595 0 0 842 0 0" เต็มหน้า) หรือโลโก้เล็ก (อัปเดต 1.8.2)
    """
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
               b"/BitsPerComponent 8 /Length 1 >>\nstream\n\x80\nendstream"]
    kids = []
    for text in pages:
        image = None
        if isinstance(text, tuple):
            text, image = text
        if text is None:
            stream = b"q 595 0 0 842 0 0 cm /Im1 Do Q"
        else:
            lines = " ".join(f"({line}) Tj 0 -16 Td" for line in text.split(NEWLINE))
            stream = f"BT /F1 12 Tf 72 760 Td {lines} ET".encode("ascii")
            if image:
                stream = f"q {image} cm /Im1 Do Q ".encode("ascii") + stream
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
                       + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
                       f"<< /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> "
                       f"/Contents {len(objects)} 0 R >>".encode("ascii"))
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode("ascii")
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
               .encode("ascii"))
    return bytes(pdf)


class ScannedSignaturePages(unittest.TestCase):
    """หน้าลงนามที่สแกนมาเป็นภาพ = "อ่านหน้าลงนามไม่ได้" ไม่ใช่ "ไม่พบหน้าลงนาม" (เจ้าของทัก 21 ต.ค. 2569)"""

    COVER = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
    ACK = "iii" + NEWLINE + "ACKNOWLEDGEMENTS" + NEWLINE + "I would like to thank my advisor."

    def test_image_pages_right_after_the_cover_are_the_scanned_signature_pages(self):
        pages = [self.COVER, "", "", self.ACK]
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [], {1, 2}), [1, 2])
        # สแกนมาแต่มีเลขหน้าพิมพ์ทับ ก็ยังนับ · หน้าลงนามที่อ่านได้หนึ่งหน้า เหลือแผ่นสแกนอีกหน้าเดียว
        self.assertEqual(checker_module.scanned_signature_pages([self.COVER, "i", "", self.ACK], 0, [], {1, 2}),
                         [1, 2])
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [2], {1}), [1])

    def test_pages_that_are_not_scans_are_not_counted(self):
        pages = [self.COVER, "", "", self.ACK]
        # หน้าขาวล้วนที่ไม่มีภาพ = ไม่พบหน้าลงนามเหมือนเดิม
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [], set()), [])
        # หน้าที่มีภาพแต่มีข้อความด้วย (เช่น กิตติกรรมประกาศที่มีโลโก้) ไม่ใช่แผ่นสแกน
        self.assertEqual(checker_module.scanned_signature_pages([self.COVER, self.ACK], 0, [], {1}), [])
        # หน้าลงนามครบ 2 หน้าแล้ว ไม่ต้องหาอีก
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [1, 2], {1, 2}), [])
        # แผ่นสแกนที่อยู่หลังหน้าที่มีข้อความ (เช่น ภาคผนวก) ไม่ใช่ตำแหน่งหน้าลงนาม
        self.assertEqual(checker_module.scanned_signature_pages([self.COVER, self.ACK, ""], 0, [], {2}), [])

    def test_scanned_pages_say_they_cannot_be_read_and_ask_for_the_unsigned_original(self):
        """อัปเดต 1.8.2 (เจ้าของสั่ง 28 ต.ค. 2569 "มีหน้าลงนาม แต่เป็นไฟล์สแกน สีส้ม"): แดง → ส้ม ถ้อยคำเดิม
        กดไม่ผ่าน = บรรทัดที่ควรเป็นเดิม (fail_text) · รหัสกฎแยกเป็น FRONT.APPROVAL_SCANNED"""
        rep = Report()
        checker_module._report_signature_page_count(rep, [], [1, 2], "roman")
        self.assertEqual(rep.zones["RED"], [])
        [issue] = rep.zones["ORANGE"]
        self.assertEqual(issue["location"], "หน้าลงนาม")
        self.assertEqual(issue["found"], "อ่านหน้าลงนามไม่ได้ เนื่องจากเป็นไฟล์สแกน (แผ่นที่ 2 และ 3 ของไฟล์)")
        self.assertEqual(issue["expected"],
                         "กรุณาแนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม (หน้า i - ii) แทนหน้าที่สแกน")
        self.assertEqual(issue["fail_text"], issue["expected"])
        self.assertEqual(issue["rule_id"], "FRONT.APPROVAL_SCANNED")
        self.assertEqual(checker_module.rule_zone("FRONT.APPROVAL_SCANNED"), "ORANGE")
        self.assertNotIn("ไม่พบหน้าลงนาม", issue["found"])
        rep = Report()
        checker_module._report_signature_page_count(rep, [1], [2], "thai")
        [issue] = rep.zones["ORANGE"]
        self.assertEqual(issue["found"], "อ่านหน้าลงนามไม่ได้ เนื่องจากเป็นไฟล์สแกน (แผ่นที่ 3 ของไฟล์)")
        self.assertIn("(หน้า ก - ข)", issue["expected"])

    def test_the_scanned_pages_are_not_reported_again_as_unreadable_pages(self):
        """เดิมได้สามข้อจากแผ่นสแกนชุดเดียว: ไม่พบหน้าลงนาม + อ่านเลขหน้าไม่ได้ + ดึงข้อความไม่ได้"""
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("skip=list(scanned_sig)", source)
        self.assertIn("reported=list(sig_label_reported) + scanned_sig", source)
        rep = Report()
        checker_module._report_blank_runs(rep, [self.COVER, "", "", self.ACK], {}, {1, 2}, True,
                                          lambda i: f"แผ่นที่ {i + 1}", skip=[1, 2])
        self.assertEqual(rep.zones["ORANGE"] + rep.zones["YELLOW"], [])

    def test_the_step_1_preview_shows_the_scanned_pages(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([self.COVER, None, None, self.ACK]))
            self.assertEqual(checker_module.signature_preview(str(path)),
                             [{"index": 1, "label": "", "scanned": True},
                              {"index": 2, "label": "", "scanned": True}])
            path.write_bytes(_pdf_with_pages([self.COVER, self.ACK]))
            self.assertEqual(checker_module.signature_preview(str(path)), [])


class Update16RequirementsParagraph(unittest.TestCase):
    """ย่อหน้าข้อกำหนดรูปเล่มอิเล็กทรอนิกส์ในข้อความสรุป (อัปเดต 1.6 เจ้าของยืนยัน 22 ต.ค. 2569)"""

    def _report(self):
        rep = Report()
        rep.add("RED", "front_matter", "หน้าปก", 'ปีบนหน้าปกในเล่มเขียนว่า "2568"',
                'ต้องแก้เป็น "2569" โดยอ้างอิงจากปีที่มีผลสอบผ่าน', "", "FRONT.COVER")
        return checker_module.check_result(rep, {"front_label_style": "roman"})

    def test_the_wording_and_links_are_the_owners(self):
        self.assertEqual(checker_module.REQUIREMENTS_TEXT.split(NEWLINE), [
            "ศึกษาข้อกำหนดรูปเล่มอิเล็กทรอนิกส์ และดาวน์โหลด template ตัวอย่างเพื่อใช้ประกอบการแก้ไขได้ที่",
            "https://grad-as.my.canva.site/electronic-file-requirements-th",
            "* กรุณาจัดรูปเล่มโดยใช้ template นี้เท่านั้น *"])
        self.assertEqual(checker_module.REQUIREMENTS_TEXT_EN.split(NEWLINE), [
            "The electronic file requirements and template are available at",
            "https://grad-as.my.canva.site/electronic-file-requirements-en",
            "* Please format your file using this template only. *"])

    def test_it_follows_the_closing_wording_and_never_reaches_the_sheet(self):
        report = self._report()
        self.assertNotIn(checker_module.REQUIREMENTS_TEXT, checker_module.plain_summary(report))
        on = checker_module.plain_summary(report, staff=["LATE_FEE_YES"], requirements=True)
        self.assertLess(on.index("กรุณาแก้ไขทั้งหมด 1 จุด"), on.index(checker_module.REQUIREMENTS_TEXT))
        self.assertLess(on.index(checker_module.REQUIREMENTS_TEXT), on.index("นักศึกษามีค่าปรับ"))
        self.assertNotIn(checker_module.REQUIREMENTS_TEXT,
                         checker_module.plain_summary(report, with_verdict=False, with_closing=False,
                                                      requirements=True))


class Update161FacultyHeadNotice(unittest.TestCase):
    """ช่องคณบดี หน้าลงนาม 2: บรรทัดให้ตรวจชื่อและคุณวุฒิกับหลักสูตร (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)"""

    LINE = "กรุณาตรวจสอบชื่อและคุณวุฒิของอาจารย์กับทางหลักสูตรอีกครั้ง"

    def _issue(self, bottom):
        rep = Report()
        checker_module._check_faculty_head_title(rep, bottom, "หน้าลงนาม 2 (หน้า ii)")
        return rep.zones["RED"]

    def test_the_line_sits_under_the_title_line_in_the_summary(self):
        [issue] = self._issue("Asst. Prof. Somchai Jaidee,\nPh.D. (Public Health)\nProgram Director\nFaculty of Medicine")
        self.assertEqual(issue["notice"], self.LINE)
        lines = [l.strip() for l in checker_module._summary_sentence(issue).split(NEWLINE)]
        at = lines.index('ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น')
        self.assertEqual(lines[at + 1], self.LINE)

    def test_the_english_wording_is_the_owners(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(self.LINE, pairs),
                         "Please verify the name and degree with the program staff again.")  # เจ้าของ 12 พ.ย. 2569

    def test_a_dean_title_has_no_line(self):
        self.assertEqual(self._issue("Prof. Somchai Jaidee,\nM.D.\nDean\nFaculty of Medicine"), [])


class Update161PageNumbers(unittest.TestCase):
    """เลขหน้า: ปกมีเลขหน้า และหน้าภาพที่อ่านเลขหน้าได้ (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)"""

    @staticmethod
    def _ref(i):
        return f"หน้า {i + 1}"

    def test_a_page_number_in_the_cover_header_is_one_item_on_the_cover(self):
        self.assertEqual(checker_module.cover_page_label({0: "1"}, [["1"], []], 0), "1")
        rep = Report()
        checker_module._report_cover_page_label(rep, "1")
        [issue] = rep.zones["ORANGE"]
        self.assertEqual((issue["location"], issue["found"], issue["expected"]),
                         ("หน้าปก", "หน้าปกมีเลขหน้า", "ต้องไม่มี"))

    def test_a_year_on_the_last_line_of_the_cover_is_not_a_page_number(self):
        # บรรทัดสุดท้ายของปกเป็นปี — อ่านได้เป็น "เลขหน้า" แต่ไม่อยู่ในแถบหัวกระดาษ
        self.assertEqual(checker_module.cover_page_label({0: "2569"}, [["THESIS"], []], 0), "")
        rep = Report()
        checker_module._report_cover_page_label(rep, "")
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_the_cover_number_is_left_out_of_the_sequence_and_the_header_item(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("if not (cover_label and i == cover_idx)", source)
        self.assertIn("and not header_reported_elsewhere(i, front)", source)

    def test_numbered_image_pages_are_a_notice_even_when_the_book_jumps_elsewhere(self):
        pages = ["เนื้อหา" + NEWLINE + "10", "11", "12", "เนื้อหา" + NEWLINE + "15"]
        rep = Report()
        checker_module._report_blank_runs(rep, pages, {0: 10, 1: 11, 2: 12, 3: 15}, {1, 2},
                                          False, self._ref)
        self.assertEqual(rep.zones["ORANGE"], [])
        [issue] = rep.zones["YELLOW"]
        self.assertEqual(issue["found"], "ระบบดึงข้อความจากหน้านี้ไม่ได้ (มีเฉพาะเลขหน้ากับรูปภาพ "
                                         "เป็นหน้ารูปภาพ/สแกน) แต่อ่านเลขหน้าได้ทุกหน้า")
        self.assertNotIn("หน้าว่าง", issue["found"])
        self.assertNotIn("ยืนยันลำดับ", issue["found"])

    def test_pages_without_a_readable_number_still_go_to_staff(self):
        rep = Report()
        checker_module._report_blank_runs(rep, ["เนื้อหา" + NEWLINE + "10", "", ""], {0: 10}, set(),
                                          False, self._ref)
        [issue] = rep.zones["ORANGE"]
        self.assertIn("ยืนยันลำดับเลขหน้าไม่ได้", issue["found"])

    def test_a_blank_page_without_an_image_is_still_called_blank(self):
        rep = Report()
        checker_module._report_blank_runs(rep, ["เนื้อหา" + NEWLINE + "1", "2"], {0: 1, 1: 2}, set(),
                                          True, self._ref)
        [issue] = rep.zones["YELLOW"]
        self.assertIn("มีเฉพาะเลขหน้า อาจเป็นหน้าว่างที่ตั้งใจเว้น", issue["found"])
        self.assertIn("แต่เลขหน้าเรียงต่อเนื่องถูกต้อง", issue["found"])


class Update161WholeThaiWords(unittest.TestCase):
    """จุดต่างของชื่อเรื่องไทยไม่ตัดกลางคำ (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569) — ชื่อเรื่องสมมติ"""

    FOUND = "ผลของโปรแกรมฝึกสมองด้วยเกมกระดานในการชะลอภาวะสมองเสื่อมของผู้สูงอายุ"
    APPROVED = "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในการชะลอภาวะสมองเสื่อมของผู้สูงอายุ"

    def test_the_difference_and_the_words_around_it_are_whole(self):
        analysis = checker_module.analyze_diff(self.FOUND, self.APPROVED)
        self.assertEqual(analysis.text, 'ต่างที่ "ด้วย" ต้องเป็น "โดยใช้"')
        self.assertEqual(analysis.steps, ('ให้แก้ "สมองด้วยเกมกระดาน" เป็น "สมองโดยใช้เกมกระดาน"',))

    def test_the_step_can_be_followed(self):
        [step] = checker_module.analyze_diff(self.FOUND, self.APPROVED).steps
        got, want = re.findall(r'"([^"]+)"', step)
        self.assertEqual(self.FOUND.replace(got, want), self.APPROVED)

    def test_a_led_consonant_stays_with_its_syllable(self):
        steps = checker_module.analyze_diff("การพัฒนาหลักสูตรฝึกอบรมครู", "การพัฒนาหลักสูตรการฝึกอบรมครู").steps
        self.assertEqual(steps, ('ให้เติม "การ" หลัง "หลักสูตร"',))

    def test_a_letter_starting_a_syllable_is_a_real_boundary(self):
        """ควบคุมเชิงลบ — สองจุดที่คั่นด้วยพยางค์ขึ้นสระหน้า ("แอ") ยังเป็นสองจุด"""
        text = checker_module.analyze_diff("ร่วมกัชแอพลิเคชัน", "ร่วมกับแอปพลิเคชัน").text
        self.assertEqual(text, 'ต่างที่ "ช" ต้องเป็น "บ" และ ขาด "ป"')


class Update161AbstractCommittee(unittest.TestCase):
    """รายชื่อกรรมการในบทคัดย่อ: จุลภาคในวงเล็บสาขา และ ; คั่นชื่อ (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)"""

    ADVISORY = {"advisory": [{"name": "สมชาย ใจดี"}, {"name": "มานี มีใจ"}, {"name": "ปิติ ยินดี"}]}

    def _run(self, page, english=True):
        rep = Report()
        checker_module._check_abstract_committees(
            rep, self.ADVISORY, [0] if english else [], [] if english else [0], [page],
            lambda i: "หน้า iv", "THESIS")
        return rep

    def test_a_comma_inside_the_field_of_study_is_not_a_new_name(self):
        block = ("SOMCHAI JAIDEE, Ph.D. (Nursing), MANEE MEEJAI, Ph.D. (Nursing), "
                 "PITI YINDEE, Ph.D. (Educational Measurement, Evaluation and Research).")
        names, degrees = checker_module.split_abstract_committee(block)
        self.assertEqual(names, ["SOMCHAI JAIDEE", "MANEE MEEJAI", "PITI YINDEE"])
        self.assertEqual(checker_module.abstract_committee_missing_commas(block), [])
        rep = self._run(f"THESIS ADVISORY COMMITTEE: {block}" + NEWLINE + "ABSTRACT")
        found = [i["found"] for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]
        brackets = [f for f in found if f.startswith("รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ")]
        self.assertEqual(len(brackets), 1, found)          # ข้อสาขาในวงเล็บยังอยู่
        others = [f for f in found if f not in brackets]
        for wrong in ("(Educational Measurement", "หน้านี้มี 4 ชื่อ", "ตัวพิมพ์ใหญ่", "จุลภาค"):
            self.assertFalse(any(wrong in f for f in others), (wrong, others))

    def test_a_thai_field_of_study_with_a_comma_is_skipped_too(self):
        block = "สมชาย ใจดี, ปร.ด. (การวัด, การประเมินผล), มานี มีใจ, ปร.ด., ปิติ ยินดี, ปร.ด."
        self.assertEqual(checker_module.split_abstract_committee(block)[0],
                         ["สมชาย ใจดี", "มานี มีใจ", "ปิติ ยินดี"])

    def test_semicolons_are_one_item_without_names(self):
        page = ("THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Ph.D.; MANEE MEEJAI, Ph.D.; "
                "PITI YINDEE, Ph.D." + NEWLINE + "ABSTRACT")
        rep = self._run(page)
        commas = [i for i in rep.zones["ORANGE"] if i["rule_id"] == "FRONT.ABSTRACT_COMMA"]     # ส้มตั้งแต่ 1.28
        self.assertEqual([(i["found"], i["expected"]) for i in commas], [("ใช้ ; คั่นชื่อ", "ต้องใช้ ,")])
        self.assertFalse(any("หน้านี้มี" in i["found"] for i in rep.zones["RED"]))
        self.assertFalse(any("MANEE" in i["found"] for i in commas))

    def test_a_correct_list_has_no_comma_item(self):
        """ควบคุมเชิงลบ"""
        rep = self._run("THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Ph.D., MANEE MEEJAI, Ph.D., "
                        "PITI YINDEE, Ph.D." + NEWLINE + "ABSTRACT")
        self.assertEqual([i for z in ("ORANGE", "YELLOW") for i in rep.zones[z] if i["rule_id"] == "FRONT.ABSTRACT_COMMA"], [])


class Update17TurnitinStaffAnswer(unittest.TestCase):
    """ไฟล์ Turnitin ที่ระบบอ่านค่าไม่ได้ เจ้าหน้าที่ตัดสินที่ขั้นที่ 1 (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)"""

    def _report(self, similarity=None):
        rep = Report()
        checker_module._report_turnitin(rep, {"similarity": similarity})
        rep.add("RED", "front_matter", "หน้าปก", 'ปีบนหน้าปกในเล่มเขียนว่า "2568"',
                'ต้องแก้เป็น "2569"', "", "FRONT.COVER")
        return checker_module.check_result(rep, {"front_label_style": "roman"})

    def test_the_answer_is_checked(self):
        parse = checker_module.turnitin_answer
        self.assertIsNone(parse(None))
        self.assertEqual(parse({"choice": "value", "similarity": 32}), {"choice": "value", "similarity": 32})
        self.assertEqual(parse({"choice": "not_turnitin"}), {"choice": "not_turnitin"})
        for bad in ({"choice": "value", "similarity": 101}, {"choice": "value", "similarity": -1},
                    {"choice": "value", "similarity": "30"}, {"choice": "value", "similarity": 30.5},
                    {"choice": "value", "similarity": True}, {"choice": "value"}, {"choice": "x"}, "value"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_a_value_over_the_limit_is_red_like_a_read_value(self):
        report = checker_module.apply_turnitin_answer(self._report(), {"choice": "value", "similarity": 32})
        reds = [i for i in report["issues_by_zone"]["RED"] if i["rule_id"] == "TURNITIN.SIMILARITY"]
        self.assertEqual([i["found"] for i in reds],
                         ["ผลตรวจ Turnitin ที่แนบมามีค่า Overall Similarity 32% ซึ่งเกินเกณฑ์ที่กำหนด (ต้องไม่เกิน 25%)"])
        self.assertEqual([i for i in report["issues_by_zone"]["ORANGE"] if i["rule_id"] == "TURNITIN.SIMILARITY"], [])
        self.assertIn("ค่า Overall Similarity 32% เจ้าหน้าที่กรอกเองที่ขั้นที่ 1 (ระบบอ่านค่าจากไฟล์ไม่ได้)",
                      [i["detail"] for i in report["info"]])
        self.assertIn("Overall Similarity 32%", report["plain_summary"])
        self.assertEqual(report["verdict"], "ไม่ผ่าน")

    def test_a_value_within_the_limit_clears_the_orange_item(self):
        before = self._report()
        report = checker_module.apply_turnitin_answer(before, {"choice": "value", "similarity": 20})
        self.assertEqual(len(before["issues_by_zone"]["ORANGE"]), 1)
        self.assertEqual(report["issues_by_zone"]["ORANGE"], [])
        self.assertEqual(len(report["issues_by_zone"]["RED"]), 1)            # ข้อปีบนปกยังอยู่
        self.assertTrue(any("20%" in i["detail"] for i in report["info"]))

    def test_not_a_turnitin_file_is_red_with_the_owners_wording(self):
        report = checker_module.apply_turnitin_answer(self._report(), {"choice": "not_turnitin"})
        [issue] = [i for i in report["issues_by_zone"]["RED"] if i["rule_id"] == "TURNITIN.SIMILARITY"]
        self.assertEqual(issue["found"], "ไฟล์ที่แนบมาไม่ใช่ผลตรวจ Turnitin")
        self.assertEqual(issue["expected"], "กรุณาแนบไฟล์ผลตรวจ Turnitin ที่ถูกต้อง ดังนี้")
        self.assertEqual(issue["notice"].split(NEWLINE), [
            "(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity",
            "(2) ตรวจเนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย) โดยค่า Overall Similarity ต้องไม่เกิน 25%"])
        text = checker_module._summary_sentence(issue, skip_location=True).split(NEWLINE)
        self.assertEqual([line.strip() for line in text], [issue["found"], issue["expected"]]
                         + issue["notice"].split(NEWLINE))

    def test_the_english_wording_is_complete(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th, en in (("ไฟล์ที่แนบมาไม่ใช่ผลตรวจ Turnitin", "The attached file is not a Turnitin report"),
                       ("กรุณาแนบไฟล์ผลตรวจ Turnitin ที่ถูกต้อง ดังนี้", "Please attach a correct Turnitin report as follows"),
                       ("(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity",
                        "(1) The Turnitin report must include both the cover page and the Overall Similarity page."),
                       ("(2) ตรวจเนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย) โดยค่า Overall Similarity ต้องไม่เกิน 25%",
                        "(2) Check the main content (the abstract and Chapter 1 to the last chapter); "
                        "the Overall Similarity must not exceed 25%.")):
            self.assertEqual(i18n.tr_en(th, pairs), en)

    def test_a_read_value_or_no_answer_leaves_the_report_alone(self):
        read = self._report(similarity=12)
        self.assertIs(checker_module.apply_turnitin_answer(read, {"choice": "not_turnitin"}), read)
        unread = self._report()
        self.assertIs(checker_module.apply_turnitin_answer(unread, None), unread)


class Update17EmptyPages(unittest.TestCase):
    """หน้าว่างจริงทุกส่วนของเล่ม — ส้มข้อเดียว (อัปเดต 1.7 กฎใหม่ เจ้าของยืนยัน 27 ต.ค. 2569)"""

    LABELS = {1: "ก", 2: "ข", 10: "32", 12: "33", 20: "248"}

    def _issue(self, empty, labels=None):
        rep = Report()
        checker_module._report_empty_pages(rep, empty, self.LABELS if labels is None else labels)
        return rep.zones["ORANGE"]

    def test_one_sheet_says_where_it_sits(self):
        [issue] = self._issue({11})
        self.assertEqual(issue["found"], "พบหน้าว่าง (ไม่มีข้อความ รูป หรือเลขหน้า) ที่แผ่นที่ 12 ของไฟล์ PDF "
                                         "อยู่ระหว่างหน้า 32 และหน้า 33 ของไฟล์รูปเล่ม")
        self.assertEqual(issue["rule_id"], "PAGE.EMPTY")
        self.assertEqual(issue["fail_text"], "ลบหน้าว่างที่แผ่นที่ 12 ของไฟล์ PDF ออก")
        [after] = self._issue({21})
        self.assertTrue(after["found"].endswith("ที่แผ่นที่ 22 ของไฟล์ PDF อยู่ต่อจากหน้า 248 ของไฟล์รูปเล่ม"))
        [before] = self._issue({0})
        self.assertTrue(before["found"].endswith("ที่แผ่นที่ 1 ของไฟล์ PDF อยู่ก่อนหน้า ก ของไฟล์รูปเล่ม"))

    def test_several_sheets_are_one_item_without_neighbours(self):
        [issue] = self._issue({44, 57, 74})
        self.assertEqual(issue["found"],
                         "พบหน้าว่าง (ไม่มีข้อความ รูป หรือเลขหน้า) 3 แผ่น ที่แผ่นที่ 45, 58, 75 ของไฟล์ PDF")
        self.assertEqual(issue["fail_text"], "ลบหน้าว่างที่แผ่นที่ 45, 58, 75 ของไฟล์ PDF ออก")
        self.assertEqual(self._issue(set()), [])

    def test_failing_it_puts_the_removal_in_the_summary(self):
        rep = Report()
        checker_module._report_empty_pages(rep, {44}, self.LABELS)
        report = checker_module.check_result(rep, {"front_label_style": "roman"})
        pending = checker_module.plain_summary(report)
        self.assertIn("รอยืนยัน 1 จุด", pending)
        self.assertNotIn("ลบหน้าว่าง", pending)
        failed = checker_module.plain_summary(report, failed=["ORANGE:0"])
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", failed)
        self.assertIn("ลบหน้าว่างที่แผ่นที่ 45 ของไฟล์ PDF ออก", failed)
        self.assertNotIn("ไฟล์รูปเล่มต้องไม่มีหน้าว่าง", failed)
        self.assertEqual(checker_module.zone_counts(report, failed=["ORANGE:0"])["RED"], 1)
        self.assertIn("ลบหน้าว่าง", checker_module.sheet_row(report, failed=["ORANGE:0"])["details"])

    def test_an_empty_sheet_is_not_a_numbering_gap_in_the_front_matter(self):
        rep = Report()
        labels = {1: "ก", 3: "ข", 4: "ค"}
        checker_module._check_front_page_numbers(rep, labels, lambda i: f"แผ่นที่ {i + 1}", 1, 5, "thai",
                                                 page_texts=["x", "x", "", "x", "x"], ignore={2})
        self.assertEqual(rep.zones["RED"] + rep.zones["ORANGE"], [])

    def test_a_real_empty_sheet_is_found_and_not_reported_twice(self):
        import tempfile
        cover = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([cover, "1" + NEWLINE + "CHAPTER 1 INTRODUCTION",
                                              "", "2" + NEWLINE + "Some text", None]))
            result = checker_module.run_check(str(path), None)
        issues = [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]
        empty = [i for i in issues if i["rule_id"] == "PAGE.EMPTY"]
        self.assertEqual([i["found"] for i in empty],
                         ["พบหน้าว่าง (ไม่มีข้อความ รูป หรือเลขหน้า) ที่แผ่นที่ 3 ของไฟล์ PDF "
                          "อยู่ระหว่างหน้า 1 และหน้า 2 ของไฟล์รูปเล่ม"])
        # แผ่นภาพ (แผ่นที่ 5) ยังเป็นข้อหน้าภาพตามเดิม · แผ่นว่างไม่ซ้อนเป็นข้อดึงข้อความไม่ได้ และไม่ทำให้เลขหน้ากระโดด
        self.assertFalse(any("แผ่นที่ 3" in i["location"] or "หน้า 2" == i["location"]
                             for i in issues if i["rule_id"] in ("PAGE.BLANK", "UNCERTAIN.REVIEW",
                                                                 "PAGE.NUMBERING_SEQUENCE",
                                                                 "PAGE.NUMBERING_SEQUENCE_BODY")), issues)


class Update17TocPageRanges(unittest.TestCase):
    """สารบัญระบุเลขหน้าเป็นช่วง (อัปเดต 1.7 กฎใหม่ เจ้าของยืนยัน 27 ต.ค. 2569)"""

    def test_ranges_of_every_page_style_are_found(self):
        find = checker_module.toc_entry_page_range
        self.assertEqual(find("บทที่ 1 บทนำ ......... 1-5", 120), ("1", "5"))
        self.assertEqual(find("บทที่ 2 วรรณกรรม 12–15", 120), ("12", "15"))
        self.assertEqual(find("LIST OF TABLES xi-xii", 120), ("xi", "xii"))
        self.assertEqual(find("สารบัญตาราง ฎ-ฏ", 120), ("ฎ", "ฏ"))

    def test_things_that_are_not_page_ranges(self):
        find = checker_module.toc_entry_page_range
        for line in ("บทที่ 1 บทนำ 1", "ผลการดำเนินงานปี พ.ศ. 2560-2565", "บทที่ 3 วิธีวิจัย 15-12",
                     "ภาคผนวก x-12", "1-5"):
            with self.subTest(line=line):
                self.assertIsNone(find(line, 120))
        # _toc_page_label ยังอ่านช่วงเลขหน้าแบบเดิม (ยึดหน้าแรก)
        self.assertEqual(checker_module._toc_page_label("LIST OF TABLES xi-xii"), "xi")

    def test_one_orange_item_names_the_entries(self):
        pages = ["สารบัญ" + NEWLINE + "บทที่ 1 บทนำ 1-5" + NEWLINE + "บทที่ 2 วรรณกรรม 6",
                 "สารบัญตาราง" + NEWLINE + "ตารางที่ 1 ข้อมูล 7-8"]
        rep = Report()
        checker_module._report_toc_page_ranges(rep, [("สารบัญ", 0), ("สารบัญตาราง", 1)], pages,
                                               lambda i: f"หน้า {'ฉช'[i]}", 50)
        [issue] = rep.zones["ORANGE"]
        self.assertEqual(issue["location"], "สารบัญ (หน้า ฉ) และสารบัญตาราง (หน้า ช)")
        self.assertEqual(issue["found"],
                         'หัวข้อในสารบัญระบุเลขหน้าเป็นช่วง: "บทที่ 1 บทนำ 1-5", "ตารางที่ 1 ข้อมูล 7-8"')
        self.assertEqual(issue["fail_text"], "ให้ระบุเฉพาะเลขหน้าแรกของหัวข้อนั้น ๆ")
        report = checker_module.check_result(rep, {})
        self.assertIn("ให้ระบุเฉพาะเลขหน้าแรกของหัวข้อนั้น ๆ",
                      checker_module.plain_summary(report, failed=["ORANGE:0"]))

    def test_a_clean_toc_has_no_item(self):
        rep = Report()
        checker_module._report_toc_page_ranges(rep, [("สารบัญ", 0)], ["บทที่ 1 บทนำ 1"], str, 50)
        self.assertEqual(rep.zones["ORANGE"], [])


class Update17ProgrammeName(unittest.TestCase):
    """หน้าลงนาม 1 ช่องประธานหลักสูตร: ชื่อหลักสูตรเต็ม ข้อเดียว (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)"""

    TH = "ศิลปศาสตรมหาบัณฑิต (อาชญาวิทยาและงานยุติธรรม)"
    EN = "DOCTOR OF PHILOSOPHY (TROPICAL MEDICINE)"

    def _check(self, bottom, degree=None, english=False, box_read=True):
        rep = Report()
        checker_module._check_programme_name(rep, degree or (self.EN if english else self.TH), bottom,
                                             english, box_read, "หน้าลงนาม 1 ประธานหลักสูตร (หน้า ก)")
        return rep.zones["RED"] + rep.zones["ORANGE"]

    def test_the_full_name(self):
        self.assertEqual(checker_module.programme_name(self.TH, False),
                         "ศิลปศาสตรมหาบัณฑิต สาขาวิชาอาชญาวิทยาและงานยุติธรรม")
        self.assertEqual(checker_module.programme_name(self.EN, True),
                         "DOCTOR OF PHILOSOPHY Program in TROPICAL MEDICINE")

    def test_correct_boxes_are_quiet(self):
        for bottom in ("ประธานหลักสูตร ศิลปศาสตรมหาบัณฑิต สาขาวิชาอาชญาวิทยาและงานยุติธรรม",
                       "ประธานหลักสูตร ศิลปศาสตรมหาบัณฑิต สาขาอาชญาวิทยาและงานยุติธรรม (ภาคพิเศษ)",
                       # ช่องซ้ายคั่นกลาง (อ่านตามลำดับบรรทัด) แต่ชื่อปริญญา คำว่าสาขา และชื่อสาขาสะกดครบ
                       "ประธานหลักสูตร ศิลปศาสตรมหาบัณฑิต บัณฑิตวิทยาลัย สาขาวิชาอาชญาวิทยาและงานยุติธรรม"):
            with self.subTest(bottom=bottom):
                self.assertEqual(self._check(bottom), [])
        self.assertEqual(self._check("Program Director Doctor of Philosophy Program in Tropical Medicine "
                                     "(International Program) Faculty of Tropical Medicine", english=True), [])

    def test_a_misspelt_degree_is_one_red_item_with_the_full_name(self):
        [issue] = self._check("ประธานหลักสูตร ศิลปศาสตรมหาบัณทิต สาขาวิชาอาชญาวิทยาและงานยุติธรรม")
        self.assertEqual(issue["found"], "ช่องประธานหลักสูตร (มุมล่างขวา) ระบุชื่อหลักสูตรผิด")
        self.assertEqual(issue["expected"], 'ต้องแก้เป็น "ศิลปศาสตรมหาบัณฑิต สาขาวิชาอาชญาวิทยาและงานยุติธรรม"')
        self.assertEqual(issue["rule_id"], "FRONT.COMMITTEE")
        self.assertNotIn("เขียนว่า", issue["found"])
        self.assertNotIn("ต่างที่", issue["found"])
        lines = checker_module._summary_sentence(issue, skip_location=True).split(NEWLINE)
        self.assertEqual(lines[-1].strip(), 'ต้องแก้เป็น "ศิลปศาสตรมหาบัณฑิต สาขาวิชาอาชญาวิทยาและงานยุติธรรม"')

    def test_wrong_degree_and_subject_are_still_one_item(self):
        issues = self._check("ประธานหลักสูตร วิทยาศาสตรมหาบัณฑิต สาขาวิชาสังคมวิทยา")
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["zone"] if "zone" in issues[0] else "RED", "RED")

    def test_an_unreadable_box_stays_orange(self):
        rep = Report()
        checker_module._check_programme_name(rep, self.TH, "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล", False, False, "x")
        self.assertEqual(len(rep.zones["ORANGE"]), 1)
        self.assertEqual(rep.zones["RED"], [])

    def test_an_english_book_is_told_the_english_name(self):
        [issue] = self._check("Program Director Doctor of Philosophy Program in Tropical Health "
                              "Faculty of Tropical Medicine", english=True)
        self.assertEqual(issue["expected"], 'ต้องแก้เป็น "Doctor of Philosophy Program in Tropical Medicine"')


class Update17FacultyFixStep(unittest.TestCase):
    """ข้อความแก้ชื่อคณะ (หน้าลงนาม 2) ตัดคำอ่านรู้เรื่อง (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569) — ข้อมูลสมมติ"""

    def test_the_faculty_name_step_keeps_the_karan_and_drops_the_conjunction(self):
        analysis = checker_module.analyze_diff("คณะสังคมศาสตร์และมนุษย์ศาสตร์", "คณะสังคมศาสตร์และมนุษยศาสตร์")
        self.assertEqual(analysis.steps, ('ให้แก้ "มนุษย์ศาสตร์" เป็น "มนุษยศาสตร์"',))
        rep = Report()
        checker_module._institution_mismatch(
            rep, "หน้าลงนาม 2 คณบดีคณะ (หน้า ข)", "ชื่อคณะ", "คณะสังคมศาสตร์และมนุษยศาสตร์",
            "คณบดีบัณฑิตวิทยาลัย คณบดีคณะสังคมศาสตร์และมนุษย์ศาสตร์ มหาวิทยาลัยมหิดล",
            "ช่องคณบดีคณะ (มุมล่างขวา)", "FRONT.COMMITTEE", True)
        [issue] = rep.zones["RED"]
        # คำสั่งแก้ทีละจุดอยู่บนการ์ด · ข้อความสรุปเหลือ "พบอะไร" + "ต้องแก้เป็นอะไร" (อัปเดต 1.7 ข้อเพิ่ม)
        self.assertEqual(issue["fix_steps"], ['ให้แก้ "มนุษย์ศาสตร์" เป็น "มนุษยศาสตร์"'])
        lines = [l.strip() for l in checker_module._summary_sentence(issue).split(NEWLINE)]
        self.assertEqual(lines[1:], ['ช่องคณบดีคณะ (มุมล่างขวา) สะกดชื่อคณะผิด เขียนว่า "คณะสังคมศาสตร์และมนุษย์ศาสตร์"',
                                     'ต้องแก้เป็น "คณะสังคมศาสตร์และมนุษยศาสตร์"'])

    def test_an_anchor_never_ends_before_a_karan(self):
        graphemes = checker_module._display_graphemes("ศาสตร์และ")
        self.assertEqual("".join(graphemes[:checker_module._past_karan(graphemes, 4)]), "ศาสตร์")
        graphemes = checker_module._display_graphemes("จันทร์เพ็ญ")
        self.assertEqual("".join(graphemes[:checker_module._past_karan(graphemes, 2)]), "จันทร์")

    def test_a_conjunction_stays_when_it_is_needed_to_point(self):
        """ควบคุมเชิงลบ — คำที่จะแก้ซ้ำกับที่อื่น ตัดคำเชื่อมแล้วชี้ตำแหน่งไม่ได้ จึงคงไว้"""
        steps = checker_module.analyze_diff("มนุษย์ศาสตร์และมนุษย์ศาสตร์", "มนุษย์ศาสตร์และมนุษยศาสตร์").steps
        self.assertEqual(len(steps), 1)
        got = re.findall(r'"([^"]+)"', steps[0])[0]
        self.assertEqual("มนุษย์ศาสตร์และมนุษย์ศาสตร์".count(got), 1)


class Update14Turnitin(unittest.TestCase):
    """ไฟล์ Turnitin: Overall Similarity ต้องไม่เกิน 25% (อัปเดต 1.4)"""

    def _issues(self, turnitin):
        rep = checker_module.Report()
        checker_module._report_turnitin(rep, turnitin)
        return rep.zones

    def test_over_the_limit_is_red(self):
        zones = self._issues({"similarity": 28})
        self.assertEqual(len(zones["RED"]), 1)
        # ถ้อยคำที่เจ้าหน้าที่รีวิวแล้ว (19 ต.ค. 2569) — ข้อความสรุปเป็นข้อเดียว มีขั้นตอน (1) (2) และบรรทัดหอสมุดฯ
        text = checker_module._summary_sentence(zones["RED"][0], skip_location=True)
        self.assertEqual(text.split(NEWLINE), [
            "ผลตรวจ Turnitin ที่แนบมามีค่า Overall Similarity 28% ซึ่งเกินเกณฑ์ที่กำหนด (ต้องไม่เกิน 25%)",
            checker_module.SUMMARY_INDENT + "กรุณาดำเนินการดังนี้",
            checker_module.SUMMARY_INDENT + "(1) ปรับแก้เนื้อหาส่วนที่ซ้ำ แล้วตรวจ Turnitin ใหม่ ให้ค่า Overall Similarity "
            "ของเนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย) ไม่เกิน 25%",
            checker_module.SUMMARY_INDENT + "(2) แนบไฟล์ผลตรวจ Turnitin ฉบับใหม่ โดยไฟล์ต้องมีทั้งหน้าปก (Cover page) "
            "และหน้า Overall Similarity",
            checker_module.SUMMARY_INDENT + "กรณีที่ไม่สามารถปรับแก้ไขร้อยละการคัดลอกได้ กรุณาติดต่อหอสมุดฯ "
            "เพื่อขอยกเว้น (Exclude) คำที่เป็นคำศัพท์เฉพาะได้"])
        self.assertEqual(zones["RED"][0]["rule_id"], "TURNITIN.SIMILARITY")

    def test_at_or_under_the_limit_is_clean(self):
        for value in (25, 13, 0):
            zones = self._issues({"similarity": value})
            self.assertEqual((zones["RED"], zones["ORANGE"]), ([], []), value)

    def test_unreadable_is_orange_and_absent_is_nothing(self):
        self.assertEqual(len(self._issues({"similarity": None})["ORANGE"]), 1)
        zones = self._issues(None)
        self.assertEqual((zones["RED"], zones["ORANGE"]), ([], []))

    def test_the_reader_finds_the_percentage(self):
        import tempfile
        try:
            from test_web import make_pdf
        except ImportError:          # รันแบบ python -m unittest tests.test_checker
            from tests.test_web import make_pdf
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.pdf"
            path.write_bytes(make_pdf("28% Overall Similarity"))
            self.assertEqual(checker_module.turnitin_similarity(str(path)), 28)
            path.write_bytes(make_pdf("no number here"))
            self.assertIsNone(checker_module.turnitin_similarity(str(path)))

    def test_the_summary_puts_turnitin_before_the_cover(self):
        order = checker_module.SUMMARY_SECTION_ORDER
        self.assertLess(order.index("ไฟล์ Turnitin"), order.index("หน้าปก"))


if __name__ == "__main__":
    unittest.main()


class TheSheetRowFollowsTheReport(unittest.TestCase):
    """ปุ่ม "บันทึกลงชีท" ต้องเขียนสิ่งเดียวกับที่รายงานบอก (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ชีท "บันทึกการตรวจ E-thesis" มีช่องผลการพิจารณา กับช่องติ๊กว่าผิดตรงไหนของเล่ม
    (Cover, Abstract, LoC, Main Content, Reference, Appendix, Biography, Other)
    การจับคู่ "ส่วนของเล่ม -> ช่องในชีท" เจ้าหน้าที่กำหนดเอง 24 ก.ย. 2569
    """

    def _report(self, red=(), orange=(), yellow=()):
        rep = checker_module.Report()
        for zone, items in (("RED", red), ("ORANGE", orange), ("YELLOW", yellow)):
            for location, found, rule in items:
                rep.add(zone, "front_matter", location, found, "ควรเป็น X", "", rule)
        return checker_module.check_result(rep, {"front_label_style": "thai"})

    def test_every_section_has_a_column(self):
        """ควบคุมเชิงลบ — ส่วนใหม่ที่ลืมใส่ในตาราง จะตกไปกอง Other เงียบ ๆ"""
        missing = (set(checker_module.SUMMARY_SECTION_ORDER)
                   - set(checker_module.SHEET_SECTION_COLUMN))
        self.assertEqual(missing, {"ส่วนท้ายเล่ม"})   # ส่วนท้ายเล่มแยกสามช่องเอง
        self.assertEqual(set(checker_module.SHEET_SECTION_COLUMN.values())
                         - set(checker_module.SHEET_COLUMNS), set())

    def test_the_script_in_the_sheet_knows_the_same_columns(self):
        """ชื่อช่องสองฝั่งต้องตรงกัน ไม่งั้นติ๊กหายเงียบ ๆ โดยไม่มีใครรู้

        และหัวตารางจริงเขียนไม่เหมือนกันทุกแท็บ — แท็บเดือนล่าสุดใช้ "ToC" แท็บเก่าใช้
        "LoC" (เจ้าหน้าที่ทักมา ก.ย. 2569) สคริปต์จึงต้องรับได้ทั้งสองแบบ
        """
        import re
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "tools" / "sheet_webhook.gs"
                  ).read_text(encoding="utf-8")
        block = source.split("var FLAG_COLUMNS = [", 1)[1].split("];", 1)[0]
        keys = re.findall(r"key:\s*'([^']+)'", block)
        self.assertEqual(tuple(keys), tuple(checker_module.SHEET_COLUMNS))
        names = dict(zip(keys, re.findall(r"names:\s*\[([^\]]*)\]", block)))
        for wanted in ("'LoC'", "'ToC'"):
            self.assertIn(wanted, names["LoC"])

    def test_the_script_knows_the_header_the_sheet_really_uses(self):
        """หัวตารางจริงของช่องรายละเอียดคือ "รายละเอียดที่ต้องแก้ไข"

        เจ้าหน้าที่เพิ่มคอลัมน์ V แล้วส่งภาพหัวตารางมาให้ดู (ก.ย. 2569) — ถ้าชื่อในสคริปต์
        หลุดจากชื่อจริงเมื่อไหร่ ข้อความจะเขียนไม่ลงโดยไม่มีอะไรฟ้องในเทสต์
        """
        import re
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "tools" / "sheet_webhook.gs"
                  ).read_text(encoding="utf-8")
        block = source.split("var HEADER_DETAILS = [", 1)[1].split("];", 1)[0]
        names = re.findall(r"'([^']+)'", block)
        self.assertIn("รายละเอียดที่ต้องแก้ไข", names)
        # ชื่อที่แจ้งกลับหน้าเว็บตอนแท็บไม่มีช่องนี้ ต้องเป็นชื่อเดียวกับที่บอกให้ไปพิมพ์
        self.assertIn("missing.push('รายละเอียดที่ต้องแก้ไข')", source)

    def test_passing_with_a_fine_is_its_own_decision(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "กดผ่านแบบมีค่าปรับ ปรับช่อง H เป็นแจ้งค่าปรับ"

        รูปเล่มผ่านแล้วทั้งสองแบบ ต่างกันแค่ยังมีค่าปรับค้าง Pass or not จึงเป็น 0
        เหมือนกัน — ค่าปรับเป็นเรื่องการชำระเงิน ไม่ใช่ความผิดของรูปเล่ม
        """
        report = self._report()
        clean = checker_module.sheet_row(report, staff=["PASS_FEE_NONE"])
        fined = checker_module.sheet_row(report, staff=["PASS_FEE_YES"])
        self.assertEqual(clean["decision"], "เสร็จสิ้น")
        self.assertEqual(fined["decision"], "แจ้งค่าปรับ")
        self.assertEqual(fined["pass_or_not"], 0)
        self.assertEqual(set(fined["flags"].values()), {False})

    def test_a_book_to_fix_is_never_called_a_fine(self):
        """ควบคุมเชิงลบ — เล่มที่ยังต้องแก้ ต้องได้ "ส่งกลับแก้ไข" ไม่ว่ากดค่าปรับอะไร"""
        report = self._report(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        row = checker_module.sheet_row(report, staff=["PASS_FEE_YES"])
        self.assertEqual(row["decision"], "ส่งกลับแก้ไข")
        self.assertEqual(row["pass_or_not"], 1)

    def test_the_staff_questions_must_be_answered_first(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ต้องเคลียร์ สีส้ม สีเหลือง โครงสร้างหน้าลงนาม
        และกดว่ามีค่าปรับหรือไม่ก่อนเสมอที่จะส่งข้อมูล"

        ไม่กดปุ่มค่าปรับแล้วบันทึกได้ = ชีทได้ "เสร็จสิ้น" ทั้งที่อาจต้องเป็น "แจ้งค่าปรับ"
        """
        report = self._report()
        pending = checker_module.sheet_staff_pending(report)
        self.assertEqual([c["id"] for c in pending], ["SIGNATURE_LAYOUT", "PASS_FEE"])
        left = checker_module.sheet_staff_pending(
            report, staff=["SIGNATURE_LAYOUT_OK", "PASS_FEE_NONE"])
        self.assertEqual(left, [])

    def test_a_failing_book_can_be_saved_without_the_fine_answer(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "สามารถบันทึกข้อมูลได้ แม้กระทั่งไม่ได้กดเรื่อง
        ค่าปรับ (ยกเว้นว่าผ่าน) ต้องเช็คสีเหลืองสีส้มให้หมด + โครงสร้างหน้าลงนาม
        จึงจะกดได้"

        เล่มที่ไม่ผ่านกดค่าปรับแบบไหนก็ได้ค่าลงชีทชุดเดิม (ช่องผล "ส่งกลับแก้ไข"
        ช่องติ๊กเท่าเดิม) การบังคับให้กดจึงไม่ได้ทำให้ข้อมูลในชีทถูกขึ้น
        """
        report = self._report(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        self.assertEqual([c["id"] for c in checker_module.sheet_staff_pending(report)],
                         ["SIGNATURE_LAYOUT"])
        left = checker_module.sheet_staff_pending(report, staff=["SIGNATURE_LAYOUT_OK"])
        self.assertEqual(left, [])

    def test_a_passing_book_still_needs_the_fine_answer(self):
        """ควบคุมเชิงลบ — เล่มผ่าน ช่องผลเปลี่ยนตามปุ่มค่าปรับ จึงยังต้องกด"""
        report = self._report()
        left = checker_module.sheet_staff_pending(report, staff=["SIGNATURE_LAYOUT_OK"])
        self.assertEqual([c["id"] for c in left], ["PASS_FEE"])

    def test_the_signature_layout_is_always_required(self):
        """แม้คำตอบจะไม่เปลี่ยนค่าที่ลงชีท ก็ยังต้องกด เพราะเป็นการยืนยันว่าตรวจด้วยตาแล้ว

        เล่มที่ช่อง Cover ถูกติ๊กอยู่แล้วจากข้ออื่น การกด "โครงสร้างผิด" ไม่เปลี่ยน
        ค่าที่เขียนลงชีทเลย ถ้าตัดสินจากค่าที่ลงชีทอย่างเดียว หัวข้อนี้จะหลุด
        """
        report = self._report(red=[("หน้าปก", "ชื่อเรื่องไม่ตรง", "FORM.APPROVED_MATCH")])
        check = next(c for c in checker_module.staff_checks_for_book("roman")
                     if c["id"] == "SIGNATURE_LAYOUT")
        self.assertFalse(checker_module.staff_choice_changes_sheet_row(report, check))
        self.assertTrue(checker_module.staff_check_blocks_save(report, check))
        self.assertTrue(check["must_answer"])

    def test_the_page_is_told_which_questions_block_saving(self):
        """หน้าเว็บกันไว้ก่อนยิงด้วยค่าจากฝั่งเซิร์ฟเวอร์ ไม่ใช่ไล่ชื่อหัวข้อเอง"""
        passing = checker_module.check_result(checker_module.Report(),
                                              {"front_label_style": "roman"})
        # รายชื่อกรรมการ (อัปเดต 1.5) ไม่กันการบันทึก — ขั้นที่ 1 บังคับติ้กตรวจแล้ว และตั้งค่าการ์ดให้เสมอ
        self.assertEqual({c["id"]: c["blocks_save"] for c in passing["staff_findings"]},
                         {"SIGNATURE_NAMES": False, "SIGNATURE_LAYOUT": True,
                          "LATE_FEE": False, "PASS_FEE": True})
        rep = checker_module.Report()
        rep.add("RED", "front_matter", "หน้าปก", "ชื่อเรื่องไม่ตรง", "x", "",
                "FORM.APPROVED_MATCH")
        failing = checker_module.check_result(rep, {"front_label_style": "roman"})
        self.assertEqual({c["id"]: c["blocks_save"] for c in failing["staff_findings"]},
                         {"SIGNATURE_NAMES": False, "SIGNATURE_LAYOUT": True,
                          "LATE_FEE": False, "PASS_FEE": False})

    def test_the_fine_question_follows_the_result(self):
        """กดว่าโครงสร้างหน้าลงนามผิด = เล่มไม่ผ่าน คำถามค่าปรับต้องเปลี่ยนชุดตาม

        และเล่มที่ไม่ผ่าน "ไม่ต้องกดค่าปรับก็บันทึกได้" (เจ้าหน้าที่สั่ง ก.ย. 2569)
        คำถามที่โผล่บนหน้าจอจึงเป็นชุด LATE_FEE แต่ไม่ได้กันไม่ให้บันทึก
        """
        report = self._report()
        verdict = checker_module.summary_verdict(
            report, staff=["SIGNATURE_LAYOUT_WRONG"])
        self.assertEqual(verdict, "ไม่ผ่าน")
        shown = [c["id"] for c in checker_module.staff_checks_for_book("roman")
                 if checker_module.check_applies(c, verdict)]
        self.assertEqual(shown, ["SIGNATURE_NAMES", "SIGNATURE_LAYOUT", "LATE_FEE"])
        pending = checker_module.sheet_staff_pending(
            report, staff=["SIGNATURE_LAYOUT_WRONG"])
        self.assertEqual([c["id"] for c in pending], [])

    def test_the_front_of_the_book_is_all_cover(self):
        """หน้าลงนาม กิตติกรรมประกาศ และเลขหน้าส่วนนำ นับเป็น Cover ตามที่เจ้าหน้าที่กำหนด"""
        for location in ("หน้าปก", "หน้าลงนาม 1 (หน้า ก)", "กิตติกรรมประกาศ (หน้า ค)",
                         "ส่วนนำ"):
            issue = {"location": location, "found": "x", "expected": "y"}
            issue["section"] = checker_module.summary_section(issue)
            self.assertEqual(checker_module.sheet_columns_of(issue), {"Cover"}, location)

    def test_the_end_of_the_book_splits_into_three_columns(self):
        cases = [
            ("รายการอ้างอิง (หน้า 99)", "หัวข้อเขียนว่า X", "Reference"),
            ("หน้า 99", 'หัวข้อในหน้านี้เลือกหลายคำ: "รายการอ้างอิง / บรรณานุกรม"', "Reference"),
            ("ภาคผนวก (หน้า 113)", "x", "Appendix"),
            ("ประวัติผู้วิจัย (หน้า 153)", "x", "Biography"),
        ]
        for location, found, column in cases:
            issue = {"location": location, "found": found, "expected": "",
                     "part": "end_matter"}
            issue["section"] = checker_module.summary_section(issue)
            self.assertEqual(issue["section"], "ส่วนท้ายเล่ม", location)
            self.assertEqual(checker_module.sheet_columns_of(issue), {column}, location)

    def test_one_issue_about_several_pages_ticks_every_column(self):
        """เล่มจริง 6838776 — ข้อประเภทเล่มผิดทั้งปก หน้าลงนาม และบทคัดย่อในข้อเดียว"""
        issue = {"location": "หน้าปก, หน้าลงนาม 1 (หน้า i), หน้าลงนาม 2 (หน้า ii) "
                             "และ บทคัดย่ออังกฤษ (หน้า iv)",
                 "found": "ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ", "expected": ""}
        issue["section"] = checker_module.summary_section(issue)
        self.assertEqual(checker_module.sheet_columns_of(issue), {"Cover", "Abstract"})

    def test_a_clean_book_is_recorded_as_finished(self):
        row = checker_module.sheet_row(self._report())
        self.assertEqual(row["decision"], "เสร็จสิ้น")
        self.assertEqual(row["pass_or_not"], 0)
        self.assertEqual(set(row["flags"].values()), {False})
        self.assertEqual(row["note"], "")

    def test_a_book_with_defects_ticks_only_those_columns(self):
        report = self._report(red=[
            ("หน้าปก", "ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ", "FORM.APPROVED_MATCH"),
            ("บทคัดย่อไทย (หน้า ง)", "ไม่พบรหัสนักศึกษาบนหน้านี้", "FORM.APPROVED_MATCH"),
        ])
        row = checker_module.sheet_row(report)
        self.assertEqual(row["decision"], "ส่งกลับแก้ไข")
        self.assertEqual(row["pass_or_not"], 1)
        ticked = {name for name, on in row["flags"].items() if on}
        self.assertEqual(ticked, {"Cover", "Abstract"})

    def test_the_language_rule_writes_the_note_in_the_other_column(self):
        report = self._report(red=[("ทั้งเล่ม", "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ",
                                    "FORM.BOOK_LANGUAGE")])
        row = checker_module.sheet_row(report)
        self.assertTrue(row["flags"]["Other"])
        self.assertEqual(row["note"], "ภาษาที่เขียนไม่ตรง")

    def test_the_details_are_the_text_the_student_gets(self):
        """ช่องรายละเอียดต้องเป็นรายการจุดต้องแก้ชุดเดียวกับปุ่ม "คัดลอก" เป๊ะ ๆ

        เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้เก็บ "รายละเอียดที่ต้องส่งให้นักศึกษาแก้ไข" ลงชีทด้วย
        ถ้าคิดข้อความขึ้นใหม่แยกอีกชุด ชีทกับอีเมลที่ส่งนักศึกษาจะเพี้ยนกันได้โดยไม่มีใครรู้
        """
        report = self._report(red=[
            ("หน้าปก", "ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ", "FORM.APPROVED_MATCH"),
        ])
        row = checker_module.sheet_row(report)
        self.assertEqual(row["details"],
                         checker_module.plain_summary(report, with_verdict=False,
                                                      with_closing=False))
        self.assertIn("ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ", row["details"])

    def test_the_details_leave_out_the_verdict_line_and_the_fine(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "ข้อความที่เอาไปใส่ ในช่อง v ไม่เอาข้อความค่าปรับ
        กับ ผลการตรวจ: ไม่ผ่าน"

        ช่องผลการพิจารณาในแถวเดียวกันบอกไปแล้วว่า "ส่งกลับแก้ไข" ส่วนย่อหน้าค่าปรับ
        กับช่องทางติดต่อเป็นถ้อยคำของอีเมล ไม่ใช่จุดที่ต้องแก้ของเล่ม
        ช่องนี้จึงเริ่มที่บรรทัด "กรุณาแก้ไขทั้งหมด N จุด" เลย
        """
        report = self._report(red=[
            ("หน้าปก", "ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ", "FORM.APPROVED_MATCH"),
        ])
        for staff in (["LATE_FEE_NONE"], ["LATE_FEE_YES"]):
            details = checker_module.sheet_row(report, staff=staff)["details"]
            self.assertTrue(details.startswith("กรุณาแก้ไขทั้งหมด 1 จุด"), staff)
            self.assertNotIn("ผลการตรวจ", details)
            self.assertNotIn("ค่าปรับ", details)
            self.assertNotIn("Line Official Account", details)
            self.assertIn("ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ", details)
        # ข้อความที่ส่งนักศึกษา (ปุ่ม "คัดลอก") ยังมีย่อหน้าค่าปรับครบ ส่วนหัวเรื่อง
        # "ผลการตรวจ: ไม่ผ่าน" ถูกตัดออกจากข้อความนั้นด้วยแล้ว (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
        # ช่องในชีทจึงเป็นข้อความเดียวกันตัดย่อหน้าปิดท้ายพอดี
        full = checker_module.plain_summary(report, staff=["LATE_FEE_YES"])
        self.assertIn("ค่าปรับ", full)
        self.assertNotIn("ผลการตรวจ", full)
        self.assertTrue(full.startswith(checker_module.sheet_row(
            report, staff=["LATE_FEE_YES"])["details"] + NEWLINE))

    def test_the_details_follow_what_the_staff_pressed(self):
        """ข้อสีส้มที่เจ้าหน้าที่กด "ไม่ผ่าน" ต้องอยู่ในข้อความที่เก็บลงชีทด้วย"""
        report = self._report(orange=[("สารบัญ (หน้า ซ)", "หัวข้อหลักไม่เป็นตัวหนา",
                                       "FORMAT.BOLD")])
        row = checker_module.sheet_row(report, failed=["ORANGE:0"])
        self.assertEqual(row["decision"], "ส่งกลับแก้ไข")
        self.assertIn("หัวข้อหลักไม่เป็นตัวหนา", row["details"])

    def test_only_a_book_sent_back_keeps_details(self):
        """เจ้าหน้าที่สั่ง (ก.ย. 2569) "บันทึกแค่เฉพาะเล่มที่ส่งกลับแก้ไข"

        เล่มที่จบแล้วไม่มีอะไรให้แก้ ช่องที่ชื่อ "รายละเอียดที่ต้องแก้ไข" จึงต้องว่าง
        ไม่ใช่เอาถ้อยคำปิดท้าย ("เสร็จสิ้นแล้ว ส่งหน้าลงนามภายใน 30 วัน") ไปกองไว้
        ว่างยังแปลว่า "ไม่ต้องแตะช่องนั้น" ของเดิมที่เจ้าหน้าที่พิมพ์เองจึงไม่ถูกล้าง
        """
        report = self._report()
        for staff in (["PASS_FEE_NONE"], ["PASS_FEE_YES"]):
            row = checker_module.sheet_row(report, staff=staff)
            self.assertIn(row["decision"], ("เสร็จสิ้น", "แจ้งค่าปรับ"))
            self.assertEqual(row["details"], "", staff)

    def test_an_orange_counts_only_after_staff_presses_fail(self):
        """เจ้าหน้าที่สั่ง: ต้องตัดสินข้อสีส้ม/เหลืองก่อน ระบบไม่ตัดสินแทน"""
        report = self._report(orange=[("สารบัญ (หน้า ซ)", "หัวข้อหลักไม่เป็นตัวหนา",
                                       "FORMAT.BOLD")])
        self.assertEqual(checker_module.sheet_row(report)["decision"], "เสร็จสิ้น")
        judged = checker_module.sheet_row(report, failed=["ORANGE:0"])
        self.assertEqual(judged["decision"], "ส่งกลับแก้ไข")
        self.assertTrue(judged["flags"]["LoC"])

    def test_a_staff_pressed_finding_ticks_its_own_column(self):
        """"โครงสร้างหน้าลงนามผิด" เป็นจุดที่ระบบตรวจเองไม่ได้ แต่ต้องเข้าชีทเหมือนกัน"""
        row = checker_module.sheet_row(self._report(), staff=["SIGNATURE_LAYOUT_WRONG"])
        self.assertEqual(row["decision"], "ส่งกลับแก้ไข")
        self.assertTrue(row["flags"]["Cover"])

    def test_the_pending_list_covers_orange_and_yellow(self):
        report = self._report(orange=[("สารบัญ (หน้า ซ)", "a", "FORMAT.BOLD")],
                              yellow=[("หน้า 40", "b", "PAGE.BLANK")])
        self.assertEqual(len(checker_module.sheet_undecided(report)), 2)
        self.assertEqual(len(checker_module.sheet_undecided(report, failed=["ORANGE:0"])), 1)
        self.assertEqual(
            checker_module.sheet_undecided(report, failed=["ORANGE:0"], passed=["YELLOW:0"]), [])


class Update18UnnumberedBodyPages(unittest.TestCase):
    """ส่วนเนื้อหาและส่วนท้าย: หน้าที่มีข้อความแต่ไม่ได้พิมพ์เลขหน้า = แดงข้อเดียว (อัปเดต 1.8 เจ้าของสั่ง 28 ต.ค. 2569)

    ข้อมูลสมมติทั้งหมด · แบบเดียวกับกลุ่ม "ไม่ได้พิมพ์เลขหน้าไว้" ของส่วนนำ
    """

    PAGES = ["cover", "i" + NEWLINE + "front", "1" + NEWLINE + "CHAPTER 1 INTRODUCTION",
             "Body text without a page number", "3" + NEWLINE + "More text", "", "5", "iv" + NEWLINE + "text"]
    LABELS = {1: "i", 2: "1", 4: "3", 6: "5", 7: "iv"}

    def _items(self, pages=None, labels=None, edge=(), skip=()):
        rep = Report()
        checker_module._report_unnumbered_body_pages(rep, self.PAGES if pages is None else pages,
                                                     self.LABELS if labels is None else labels, 2,
                                                     set(edge), skip=skip)
        return rep.zones["RED"] + rep.zones["ORANGE"] + rep.zones["YELLOW"]

    def test_a_page_with_text_and_no_number_is_one_red_item(self):
        [issue] = self._items()
        self.assertEqual(issue["found"], "1 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 4 ของไฟล์")
        self.assertEqual(issue["expected"], "ทุกหน้าต้องมีเลขหน้าอารบิก")
        self.assertEqual(issue["fix"], "เพิ่มเลขหน้าให้ครบทุกหน้า")
        self.assertEqual(issue["rule_id"], "PAGE.NUMBERING")
        self.assertEqual(issue["location"], "ส่วนเนื้อหา และส่วนท้าย")
        rep = Report()
        checker_module._report_unnumbered_body_pages(rep, self.PAGES, self.LABELS, 2, set())
        self.assertEqual(len(rep.zones["RED"]), 1)

    def test_pages_that_are_not_counted(self):
        """หน้าว่าง / มีแค่เลขหน้า / อ่านเลขชนิดอื่นได้ / แถบขอบมีสิ่งที่อาจเป็นเลขหน้า / หน้าที่สั่งข้าม"""
        self.assertEqual(self._items(edge={3}), [])
        self.assertEqual(self._items(skip={3}), [])
        only_blank = ["cover", "x", "1" + NEWLINE + "CHAPTER 1", "", "2", "iv" + NEWLINE + "text"]
        self.assertEqual(self._items(pages=only_blank, labels={2: "1", 4: "2", 5: "iv"}), [])

    def test_more_than_five_sheets_are_counted_not_listed(self):
        pages = ["cover", "x"] + ["text"] * 7
        [issue] = self._items(pages=pages, labels={})
        self.assertEqual(issue["found"],
                         "7 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 3–9 ของไฟล์")   # แผ่นติดกันเป็นช่วง (6 พ.ย. 2569)

    def test_the_front_matter_wording_is_unchanged(self):
        rep = Report()
        checker_module._check_front_page_numbers(rep, {1: "i"}, lambda i: f"แผ่นที่ {i + 1}", 1, 4, "roman",
                                                 page_texts=["c", "i", "text", "text"])
        [issue] = rep.zones["RED"]
        self.assertEqual(issue["found"], "2 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 3–4 ของไฟล์")


class Update18EdgePageNumberHint(unittest.TestCase):
    """สิ่งที่อาจเป็นเลขหน้าในแถบหัว/ท้ายกระดาษ — เล่มจริงพิมพ์เลขครบแต่อ่านจากบรรทัดแรก/สุดท้ายไม่ได้ (ข้อมูลสมมติ)"""

    @staticmethod
    def _word(text, top, height=842):
        return {"text": text, "top": top, "bottom": top + 12}

    def test_a_number_beside_a_running_head_counts(self):
        words = [self._word("RUNNING", 40), self._word("HEAD", 40), self._word("12", 40)]
        self.assertTrue(checker_module.edge_page_number_hint(words, 595, 842))

    def test_a_landscape_page_number_just_below_eight_percent_counts(self):
        # 8% ของความสูงหน้าแนวนอน (595) = 47.6 — เลขอยู่ที่ 48 ยังอยู่ในแถบที่วัดจากด้านยาว (67)
        self.assertTrue(checker_module.edge_page_number_hint([self._word("27", 48)], 842, 595))

    def test_a_number_glued_to_another_character_counts(self):
        self.assertTrue(checker_module.edge_page_number_hint([self._word("x58", 40)], 595, 842))

    def test_a_number_the_font_turned_into_letters_counts(self):
        self.assertTrue(checker_module.edge_page_number_hint([self._word("JK", 40)], 595, 842))

    def test_a_number_in_the_footer_counts(self):
        self.assertTrue(checker_module.edge_page_number_hint([self._word("7", 800)], 595, 842))

    def test_body_text_and_a_wordy_header_do_not_count(self):
        self.assertFalse(checker_module.edge_page_number_hint(
            [self._word("หัวกระดาษ", 40), self._word("RESULTS", 40), self._word("12", 300)], 595, 842))
        self.assertFalse(checker_module.edge_page_number_hint([], 595, 842))

    def test_a_synthetic_book_reports_the_unnumbered_body_page(self):
        import tempfile
        cover = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            # หัวบทต้องมีชื่อบทบรรทัดถัดไป ระบบจึงรู้ว่าเนื้อหาเริ่มหน้าไหน
            path.write_bytes(_pdf_with_pages([cover, "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION",
                                              "Some text without a number", "3" + NEWLINE + "More text"]))
            result = checker_module.run_check(str(path), None)
        issues = [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]
        body = [i for i in issues if i["rule_id"] == "PAGE.NUMBERING" and i["part"] == "body/end"]
        self.assertEqual([(i["found"], i in result["issues_by_zone"]["RED"]) for i in body],
                         [("1 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 3 ของไฟล์", True)])
        # หน้านั้นยังเป็นหน้าคั่นในการตรวจความต่อเนื่อง — 1, (ไม่มีเลข), 3 ไม่ใช่เลขหน้ากระโดด
        self.assertFalse([i for i in issues if i["rule_id"].startswith("PAGE.NUMBERING_SEQUENCE")])

class Update18BodyPageNumberWordingIsTranslated(unittest.TestCase):
    """ถ้อยคำข้อ "ไม่ได้พิมพ์เลขหน้าไว้" ของส่วนเนื้อหา/ส่วนท้าย มีคำแปลเต็มประโยค (อัปเดต 1.8)"""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        cls.i18n = check_i18n
        _block, cls.pairs = check_i18n.load_tr()

    def test_the_lines_are_whole_sentences(self):
        for thai, english in (
            ("ส่วนเนื้อหา และส่วนท้าย", "Content and end matter"),
            ("ทุกหน้าต้องมีเลขหน้าอารบิก", "Every page must carry an Arabic page number"),
            ("1 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 4 ของไฟล์", "1 page(s) carry no page number: sheet(s) 4 of the file"),
            ("7 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 3–9 ของไฟล์",
             "7 page(s) carry no page number: sheet(s) 3–9 of the file"),
            # ข้อเลขหน้าไม่ต่อเนื่องของส่วนเนื้อหา/ส่วนท้าย (รวมข้อ อัปเดต 1.8)
            ('เลขหน้าไม่ต่อเนื่อง: กระโดดจาก "2" ไป "4" และ เลขหน้า "5" ถูกใช้ซ้ำ 2 หน้า',
             'The page numbers are not continuous: jumps from "2" to "4" and page label "5" is used on 2 pages'),
            ('เลขหน้าไม่ต่อเนื่อง: กระโดดจาก "1" ไป "3" และ กระโดดจาก "3" ไป "5" และอีก 4 จุด',
             'The page numbers are not continuous: jumps from "1" to "3" and jumps from "3" to "5" and 4 more'),
            ("เลขหน้าต้องเรียงต่อเนื่องทีละหน้า ไม่ซ้ำ ไม่ข้าม",
             "The page numbers must run one by one without repeats or gaps"),
        ):
            with self.subTest(thai=thai):
                self.assertEqual(self.i18n.tr_en(thai, self.pairs), english)
                self.assertIsNotNone(self.i18n.whole_rule(thai, self.pairs))


class Update18RotatedPageNumbers(unittest.TestCase):
    """เลขหน้าที่พิมพ์เป็นอักษรหมุนบนหน้าแนวนอน (อัปเดต 1.8 จากรายงานจริงของเจ้าของ 28 ต.ค. 2569) — ข้อมูลสมมติ

    เดิมอ่านได้หลักเดียว ("44" → "4", "103" → "3") แล้วฟ้องเลขหน้าไม่ต่อเนื่องผิด 13 ข้อ
    """

    @staticmethod
    def _word(text, x0, top, upright=False, width=10):
        return {"text": text, "x0": x0, "x1": x0 + width, "top": top, "bottom": top + 10, "upright": upright}

    def test_a_rotated_number_at_the_edge_is_read_whole(self):
        words = [self._word("44", 742, 527), self._word("Table", 100, 80, upright=True, width=40)]
        self.assertEqual(checker_module.rotated_page_label(words, 792, 612), "44")
        self.assertEqual(checker_module.rotated_page_label([self._word("103", 742, 520)], 792, 612), "103")

    def test_upright_numbers_and_rotated_numbers_inside_the_page_are_not_page_labels(self):
        self.assertEqual(checker_module.rotated_page_label([self._word("44", 742, 527, upright=True)], 792, 612), "")
        self.assertEqual(checker_module.rotated_page_label([self._word("12", 400, 300)], 792, 612), "")
        self.assertEqual(checker_module.rotated_page_label([self._word("A1", 742, 527)], 792, 612), "")

    def test_the_whole_number_replaces_the_single_digit(self):
        labels, edge = {57: "4", 62: "9", 116: "3", 10: "12"}, set()
        checker_module.merge_rotated_labels(labels, {57: "44", 62: "49", 116: "103", 10: "7"}, edge)
        self.assertEqual(labels, {57: "44", 62: "49", 116: "103", 10: "12"})   # "7" ไม่ใช่หัว/ท้ายของ "12" = คงเดิม
        self.assertEqual(edge, set())

    def test_a_rotated_number_on_a_page_without_a_label_only_counts_as_numbered(self):
        labels, edge = {}, set()
        checker_module.merge_rotated_labels(labels, {5: "45"}, edge)
        self.assertEqual(labels, {})
        self.assertEqual(edge, {5})


class Update18AbstractPageCount(unittest.TestCase):
    """จำนวนหน้ารวมท้ายบทคัดย่อ ใช้บรรทัดที่เป็นจำนวนหน้าทั้งบรรทัด (อัปเดต 1.8) — ข้อมูลสมมติ"""

    def test_a_sentence_that_mentions_pages_is_not_the_count(self):
        lines = ["งานวิจัยนี้จัดเป็น 3 หน้าที่เชิงกลยุทธ์ของหน่วยงาน", "คำสำคัญ: ก / ข / ค", "154 หน้า"]
        self.assertEqual(checker_module.abstract_page_count(lines), 154)

    def test_english_and_the_last_whole_line_wins(self):
        self.assertEqual(checker_module.abstract_page_count(["The study covers 2 pages of tables", "97 pages"]), 97)
        self.assertEqual(checker_module.abstract_page_count(["(97 pages)", "98 pages"]), 98)

    def test_a_count_printed_with_other_text_still_counts(self):
        """ควบคุมเชิงลบ — เล่มที่พิมพ์จำนวนหน้าไว้บรรทัดเดียวกับข้อความอื่น ต้องไม่กลายเป็น "ไม่พบการระบุจำนวนหน้า" """
        self.assertEqual(checker_module.abstract_page_count(["KEYWORDS: A / B / C 120 pages"]), 120)
        self.assertIsNone(checker_module.abstract_page_count(["no count here"]))


class Update18BodyPageSequenceIsOneYellowItem(unittest.TestCase):
    """เลขหน้าไม่ต่อเนื่องส่วนเนื้อหา/ส่วนท้าย = เหลืองข้อเดียว (อัปเดต 1.8 เจ้าของสั่ง 28 ต.ค. 2569) — ข้อมูลสมมติ"""

    def test_jumps_and_repeats_are_listed_five_then_counted(self):
        seq = [(0, "1", 1), (1, "3", 3), (2, "3", 3), (3, "5", 5), (4, "7", 7), (5, "9", 9), (6, "11", 11), (7, "13", 13)]
        problems, first = checker_module._sequence_problems(seq)
        self.assertEqual(first, 1)
        self.assertEqual(problems[:3], ['ข้ามเลขหน้า 2 (จาก "1" ไป "3")', 'เลขหน้า "3" ถูกใช้ซ้ำ 2 หน้า',
                                        'ข้ามเลขหน้า 4 (จาก "3" ไป "5")'])
        self.assertEqual(checker_module.sequence_found(problems),
                         'เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 2 (จาก "1" ไป "3") และ เลขหน้า "3" ถูกใช้ซ้ำ 2 หน้า และ '
                         'ข้ามเลขหน้า 4 (จาก "3" ไป "5") และ ข้ามเลขหน้า 6 (จาก "5" ไป "7") และ '
                         'ข้ามเลขหน้า 8 (จาก "7" ไป "9") และอีก 2 จุด')

    def test_an_unreadable_page_between_is_still_a_page(self):
        problems, _first = checker_module._sequence_problems([(0, "71", 71), (2, "73", 73)])
        self.assertEqual(problems, [])
        problems, _first = checker_module._sequence_problems([(0, "32", 32), (2, "33", 33)], ignore={1})
        self.assertEqual(problems, [])

    def test_a_synthetic_book_gets_one_yellow_item_at_the_first_jump(self):
        import tempfile
        cover = "THESIS TITLE" + NEWLINE + "A THESIS SUBMITTED" + NEWLINE + "MAHIDOL UNIVERSITY"
        body = ["1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION", "2" + NEWLINE + "text",
                "4" + NEWLINE + "text", "5" + NEWLINE + "text", "7" + NEWLINE + "text"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([cover] + body))
            result = checker_module.run_check(str(path), None)
        issues = [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                  if i["rule_id"].startswith("PAGE.NUMBERING_SEQUENCE")]
        self.assertEqual([(z, i["rule_id"], i["location"], i["found"]) for z, i in issues],
                         [("YELLOW", "PAGE.NUMBERING_SEQUENCE_BODY", "หน้า 4",
                           'เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 3 (จาก "2" ไป "4") และ ข้ามเลขหน้า 6 (จาก "5" ไป "7")')])


class Update182SequenceWording(unittest.TestCase):
    """ถ้อยคำจุดเลขหน้าไม่ต่อเนื่อง (อัปเดต 1.8.2 เจ้าของยืนยัน 28 ต.ค. 2569) — ข้อมูลสมมติ ทั้งอารบิก ไทย และโรมัน

    เดิมทุกแบบเป็น 'กระโดดจาก "A" ไป "B"' — เล่มที่นับซ้ำทั้งช่วงได้ 'กระโดดจาก "227" ไป "226"' และเล่มที่ข้ามเลข
    ได้ 'กระโดดจาก "152" ไป "155"' ซึ่งไม่บอกว่าซ้ำหรือขาดเลขอะไร
    """

    @staticmethod
    def _problems(labels, style="arabic", ignore=(), gaps=()):
        """labels = ป้ายตามลำดับหน้า · gaps = ดัชนีของ labels ที่มีหน้าคั่น (อ่านเลขไม่ได้) อยู่ก่อนหน้า 1 หน้า"""
        seq, idx = [], 0
        for k, label in enumerate(labels):
            idx += 1 + (1 if k in gaps else 0)
            seq.append((idx, label, checker_module._page_label_order(label)[1]))
        return checker_module._sequence_problems(seq, ignore, style)[0]

    def test_counting_back_names_the_repeated_range(self):
        self.assertEqual(self._problems(["225", "226", "227", "226", "227", "228"]),
                         ['เลขหน้า 226–227 ซ้ำ (หลังหน้า "227" กลับไปเริ่ม "226" ใหม่)'])
        # นับต่อจากเลขที่ย้อนกลับไปจนเลยเลขเดิม แบบเล่มจริง (ช่วงที่ซ้ำ = เลขที่พิมพ์สองครั้ง — เพิ่มเข้า 1.8.2)
        self.assertEqual(self._problems(["ข", "ค", "ง", "ค", "ง", "จ"], "thai"),
                         ['เลขหน้า ค–ง ซ้ำ (หลังหน้า "ง" กลับไปเริ่ม "ค" ใหม่)'])
        self.assertEqual(self._problems(["iii", "iv", "v", "iii", "iv", "v", "vi"], "roman"),
                         ['เลขหน้า iii–v ซ้ำ (หลังหน้า "v" กลับไปเริ่ม "iii" ใหม่)'])

    def test_a_skip_names_the_missing_labels(self):
        self.assertEqual(self._problems(["152", "155"]), ['ข้ามเลขหน้า 153–154 (จาก "152" ไป "155")'])
        self.assertEqual(self._problems(["152", "154"]), ['ข้ามเลขหน้า 153 (จาก "152" ไป "154")'])
        self.assertEqual(self._problems(["ข", "จ"], "thai"), ['ข้ามเลขหน้า ค–ง (จาก "ข" ไป "จ")'])
        self.assertEqual(self._problems(["ii", "v"], "roman"), ['ข้ามเลขหน้า iii–iv (จาก "ii" ไป "v")'])
        self.assertEqual(self._problems(["ix", "xi"], "roman"), ['ข้ามเลขหน้า x (จาก "ix" ไป "xi")'])

    def test_the_missing_labels_count_a_page_that_could_not_be_read(self):
        # 152, (อ่านไม่ออก = 153), 156 → ขาด 154–155
        self.assertEqual(self._problems(["152", "156"], gaps={1}), ['ข้ามเลขหน้า 154–155 (จาก "152" ไป "156")'])

    def test_less_than_expected_but_not_counting_back(self):
        # 6 พ.ย. 2569: หน้าที่คั่นไม่มีเลข (แจ้งแดงแยกอยู่แล้ว) อธิบายได้ว่าเล่มไม่นับหน้านั้น — ไม่แจ้งซ้ำเป็นข้อต่อเนื่อง
        self.assertEqual(self._problems(["11", "12"], gaps={1}), [])
        self.assertEqual(self._problems(["ก", "ข"], "thai", gaps={1}), [])
        self.assertEqual(self._problems(["i", "ii"], "roman", gaps={1}), [])
        # ไม่มีหน้าคั่น เลขน้อยกว่าที่ควรยังแจ้งตามเดิม
        self.assertEqual(self._problems(["11", "12", "12"]), ['เลขหน้า "12" ถูกใช้ซ้ำ 2 หน้า'])

    def test_a_real_skip_across_unnumbered_pages_is_still_reported(self):
        self.assertEqual(self._problems(["11", "15"], gaps={1}), ['ข้ามเลขหน้า 13–14 (จาก "11" ไป "15")'])
        self.assertEqual(self._problems(["ค", "ฐ"], "thai", gaps={1, 2}),
                         ['ข้ามเลขหน้า จ–ฏ (จาก "ค" ไป "ฐ")'])
        self.assertTrue(self._problems(["12", "11"], gaps={1}))       # ย้อนกลับ

    def test_the_same_label_on_pages_in_a_row_is_unchanged(self):
        self.assertEqual(self._problems(["2", "3", "3", "3", "4"]), ['เลขหน้า "3" ถูกใช้ซ้ำ 3 หน้า'])
        self.assertEqual(self._problems(["ค", "ค", "ง"], "thai"), ['เลขหน้า "ค" ถูกใช้ซ้ำ 2 หน้า'])

    def test_continuous_numbering_and_empty_sheets_are_still_fine(self):
        self.assertEqual(self._problems(["1", "2", "3"]), [])
        self.assertEqual(self._problems(["71", "73"], gaps={1}), [])                 # หน้าที่คั่นคือ 72
        self.assertEqual(self._problems(["32", "33"], gaps={1}, ignore={2}), [])     # หน้าว่างจริงไม่นับ

    def test_labels_convert_back_to_the_book_style(self):
        self.assertEqual([checker_module._page_label_of("roman", v) for v in (1, 4, 9, 14, 40)],
                         ["i", "iv", "ix", "xiv", "xl"])
        self.assertEqual([checker_module._page_label_of("thai", v) for v in (1, 3, 4)], ["ก", "ค", "ง"])
        self.assertEqual(checker_module._page_label_of("arabic", 153), "153")

    def test_every_form_has_a_whole_sentence_english_rule(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        for thai, english in (
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้า 226–227 ซ้ำ (หลังหน้า "227" กลับไปเริ่ม "226" ใหม่)',
             'The page numbers are not continuous: page labels 226–227 are repeated '
             '(after page "227" the numbering starts again at "226")'),
            ('เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 153–154 (จาก "152" ไป "155")',
             'The page numbers are not continuous: page labels 153–154 are skipped (from "152" to "155")'),
            ('เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า iii (จาก "ii" ไป "iv")',
             'The page numbers are not continuous: page label iii is skipped (from "ii" to "iv")'),
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้า "12" ควรเป็น "13"',
             'The page numbers are not continuous: page label "12" should be "13"'),
            ('เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า ค–ง (จาก "ข" ไป "จ") และ เลขหน้า "ค" ถูกใช้ซ้ำ 2 หน้า',
             'The page numbers are not continuous: page labels ค–ง are skipped (from "ข" to "จ") '
             'and page label "ค" is used on 2 pages'),
            ('เลขหน้าไม่ต่อเนื่อง: ข้ามเลขหน้า 2 (จาก "1" ไป "3") และ ข้ามเลขหน้า 4 (จาก "3" ไป "5") และ '
             'ข้ามเลขหน้า 6 (จาก "5" ไป "7") และ ข้ามเลขหน้า 8 (จาก "7" ไป "9") และ '
             'เลขหน้า 9–10 ซ้ำ (หลังหน้า "10" กลับไปเริ่ม "9" ใหม่) และอีก 2 จุด',
             'The page numbers are not continuous: page label 2 is skipped (from "1" to "3") and page label 4 is '
             'skipped (from "3" to "5") and page label 6 is skipped (from "5" to "7") and page label 8 is skipped '
             '(from "7" to "9") and page labels 9–10 are repeated (after page "10" the numbering starts again '
             'at "9") and 2 more'),
        ):
            with self.subTest(thai=thai):
                self.assertEqual(check_i18n.tr_en(thai, pairs), english)
                self.assertIsNotNone(check_i18n.whole_rule(thai, pairs))


class Update182SwappedAndGoingBack(unittest.TestCase):
    """เพิ่มเข้า 1.8.2 (เจ้าของสั่ง 28 ต.ค. 2569 "ข้อสังเกต 2 กรณีที่เกิดได้ยาก") — ข้อมูลสมมติ ทั้งอารบิก ไทย และโรมัน

    หน้าสลับกัน 10, 11, 13, 12, 14 เดิมได้ 3 จุด (ข้าม 12 / 12–13 ซ้ำ / ข้าม 13) · ข้ามแล้วย้อนกลับ 1, 2, 5, 1, 2 เดิมได้
    "เลขหน้า 1–5 ซ้ำ" ทั้งที่ 3–4 ไม่เคยพิมพ์
    """

    _problems = staticmethod(Update182SequenceWording._problems)

    def test_one_swapped_pair_is_one_point(self):
        self.assertEqual(self._problems(["10", "11", "13", "12", "14"]),
                         ['เลขหน้า "12" กับ "13" สลับกัน (พิมพ์ "13" ก่อน "12")'])
        self.assertEqual(self._problems(["ข", "ค", "จ", "ง", "ฉ"], "thai"),
                         ['เลขหน้า "ง" กับ "จ" สลับกัน (พิมพ์ "จ" ก่อน "ง")'])
        self.assertEqual(self._problems(["i", "ii", "iv", "iii", "v"], "roman"),
                         ['เลขหน้า "iii" กับ "iv" สลับกัน (พิมพ์ "iv" ก่อน "iii")'])

    def test_a_swapped_pair_at_the_end_of_the_part(self):
        self.assertEqual(self._problems(["10", "11", "13", "12"]),
                         ['เลขหน้า "12" กับ "13" สลับกัน (พิมพ์ "13" ก่อน "12")'])

    def test_the_page_after_the_pair_counts_a_page_that_could_not_be_read(self):
        # 10, 11, 13, 12, (อ่านไม่ออก = 14), 15
        self.assertEqual(self._problems(["10", "11", "13", "12", "15"], gaps={4}),
                         ['เลขหน้า "12" กับ "13" สลับกัน (พิมพ์ "13" ก่อน "12")'])

    def test_a_swapped_pair_is_found_among_other_points(self):
        self.assertEqual(self._problems(["1", "2", "2", "3", "5", "4", "6", "8"]),
                         ['เลขหน้า "2" ถูกใช้ซ้ำ 2 หน้า', 'เลขหน้า "4" กับ "5" สลับกัน (พิมพ์ "5" ก่อน "4")',
                          'ข้ามเลขหน้า 7 (จาก "6" ไป "8")'])

    def test_not_a_swap_keeps_the_other_wording(self):
        # มีหน้าคั่นระหว่างคู่ · หน้าหลังคู่ไม่ตรง · สลับเกินคู่เดียวติดกัน
        self.assertNotIn("สลับกัน", " ".join(self._problems(["10", "11", "13", "12", "14"], gaps={3})))
        self.assertEqual(self._problems(["10", "11", "13", "12", "16"]),
                         ['ข้ามเลขหน้า 12 (จาก "11" ไป "13")', 'เลขหน้าย้อนกลับ (หลังหน้า "13" กลับไปเริ่ม "12" ใหม่)',
                          'ข้ามเลขหน้า 13–15 (จาก "12" ไป "16")'])
        for labels in (["10", "11", "13", "12", "15", "14", "16"], ["10", "13", "12", "11", "14"]):
            with self.subTest(labels=labels):
                self.assertNotIn("สลับกัน", " ".join(self._problems(labels)))

    def test_going_back_names_only_the_labels_printed_twice(self):
        self.assertEqual(self._problems(["1", "2", "5", "1", "2"]),
                         ['ข้ามเลขหน้า 3–4 (จาก "2" ไป "5")', 'เลขหน้า 1–2 ซ้ำ (หลังหน้า "5" กลับไปเริ่ม "1" ใหม่)'])
        self.assertEqual(self._problems(["ก", "ข", "จ", "ก", "ข"], "thai"),
                         ['ข้ามเลขหน้า ค–ง (จาก "ข" ไป "จ")', 'เลขหน้า ก–ข ซ้ำ (หลังหน้า "จ" กลับไปเริ่ม "ก" ใหม่)'])
        self.assertEqual(self._problems(["i", "ii", "v", "i", "ii"], "roman"),
                         ['ข้ามเลขหน้า iii–iv (จาก "ii" ไป "v")', 'เลขหน้า i–ii ซ้ำ (หลังหน้า "v" กลับไปเริ่ม "i" ใหม่)'])
        # หน้าสุดท้ายย้อนกลับไปเลขเดียว
        self.assertEqual(self._problems(["iii", "iv", "v", "iii"], "roman"),
                         ['เลขหน้า iii ซ้ำ (หลังหน้า "v" กลับไปเริ่ม "iii" ใหม่)'])

    def test_the_real_book_pattern_is_unchanged(self):
        self.assertEqual(self._problems(["225", "226", "227", "226", "227", "228"]),
                         ['เลขหน้า 226–227 ซ้ำ (หลังหน้า "227" กลับไปเริ่ม "226" ใหม่)'])
        self.assertEqual(self._problems(["151", "152", "155", "156", "157", "156", "157", "158"]),
                         ['ข้ามเลขหน้า 153–154 (จาก "152" ไป "155")',
                          'เลขหน้า 156–157 ซ้ำ (หลังหน้า "157" กลับไปเริ่ม "156" ใหม่)'])

    def test_going_back_without_a_clear_repeated_range(self):
        # เลขที่ซ้ำไม่ต่อเนื่อง (3 กับ 5 — 4 ไม่เคยพิมพ์) · ไม่มีเลขที่ซ้ำเลย (3–4 เพิ่งพิมพ์ครั้งแรก)
        self.assertEqual(self._problems(["1", "2", "3", "5", "6", "7", "3", "4", "5"]),
                         ['ข้ามเลขหน้า 4 (จาก "3" ไป "5")', 'เลขหน้าย้อนกลับ (หลังหน้า "7" กลับไปเริ่ม "3" ใหม่)'])
        self.assertEqual(self._problems(["1", "2", "5", "3", "4"]),
                         ['ข้ามเลขหน้า 3–4 (จาก "2" ไป "5")', 'เลขหน้าย้อนกลับ (หลังหน้า "5" กลับไปเริ่ม "3" ใหม่)'])
        self.assertEqual(self._problems(["ก", "ข", "ค", "จ", "ฉ", "ค", "ง", "จ"], "thai")[-1],
                         'เลขหน้าย้อนกลับ (หลังหน้า "ฉ" กลับไปเริ่ม "ค" ใหม่)')

    def test_english(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        for thai, english in (
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้า "12" กับ "13" สลับกัน (พิมพ์ "13" ก่อน "12")',
             'The page numbers are not continuous: page labels "12" and "13" are swapped ("13" printed before "12")'),
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้าย้อนกลับ (หลังหน้า "5" กลับไปเริ่ม "1" ใหม่)',
             'The page numbers are not continuous: page numbering goes back (after page "5" it starts again at "1")'),
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้า iii ซ้ำ (หลังหน้า "v" กลับไปเริ่ม "iii" ใหม่)',
             'The page numbers are not continuous: page label iii is repeated '
             '(after page "v" the numbering starts again at "iii")'),
            ('เลขหน้าไม่ต่อเนื่อง: เลขหน้า "ง" กับ "จ" สลับกัน (พิมพ์ "จ" ก่อน "ง") และ '
             'เลขหน้าย้อนกลับ (หลังหน้า "ฉ" กลับไปเริ่ม "ค" ใหม่) และ เลขหน้า ก ซ้ำ (หลังหน้า "ข" กลับไปเริ่ม "ก" ใหม่)',
             'The page numbers are not continuous: page labels "ง" and "จ" are swapped ("จ" printed before "ง") and '
             'page numbering goes back (after page "ฉ" it starts again at "ค") and page label ก is repeated '
             '(after page "ข" the numbering starts again at "ก")'),
        ):
            with self.subTest(thai=thai):
                self.assertEqual(check_i18n.tr_en(thai, pairs), english)
                self.assertIsNotNone(check_i18n.whole_rule(thai, pairs))

FULL_PAGE = "595 0 0 842 0 0"          # ภาพเต็มหน้า A4 (แผ่นสแกน)
LOGO = "60 0 0 60 268 760"             # ภาพเล็กหัวกระดาษ (โลโก้)


class Update182ScannedSignatureWithOcrText(unittest.TestCase):
    """หน้าลงนามสแกนที่มีชั้นข้อความ OCR เพี้ยนติดมา (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569) — ข้อมูลสมมติ

    เล่มจริงได้ "ไม่พบหน้าลงนาม" + "ไม่ได้พิมพ์เลขหน้า แผ่นที่ 2 และ 3" + หัวกระดาษส่วนนำ เพราะตัวจับแผ่นสแกนของ 1.5.2
    นับเฉพาะแผ่นที่ไม่มีข้อความ · แผ่นภาพเต็มหน้าต่อจากปกนับเป็นแผ่นสแกนไม่ว่าจะมีข้อความหรือไม่
    """

    COVER = ScannedSignaturePages.COVER
    ACK = ScannedSignaturePages.ACK
    OCR_1 = "Thesis" + NEWLINE + "THEE FFECOTFS ON EXAMPEL" + NEWLINE + "wassu bmitted"
    OCR_2 = "1i" + NEWLINE + "Thesis" + NEWLINE + "THE EFFECTS OF EXAMPLE" + NEWLINE + "was"

    @staticmethod
    def _pdf(pages):
        import tempfile
        folder = tempfile.TemporaryDirectory()
        path = Path(folder.name) / "book.pdf"
        path.write_bytes(_pdf_with_pages(pages))
        return folder, path

    def _full(self, page):
        import pdfplumber
        folder, path = self._pdf([page])
        with folder, pdfplumber.open(str(path)) as pdf:
            return checker_module.full_page_image(pdf.pages[0])

    def test_a_full_page_image_with_a_text_layer_is_a_scan(self):
        self.assertTrue(self._full((self.OCR_1, FULL_PAGE)))
        self.assertTrue(self._full(None))

    def test_a_logo_or_text_only_page_is_not_a_scan(self):
        self.assertFalse(self._full((self.ACK, LOGO)))
        self.assertFalse(self._full(self.ACK))
        # ภาพเกือบเต็มหน้าแต่ต่ำกว่าเกณฑ์ (80%) ก็ไม่นับ
        self.assertFalse(self._full((self.ACK, "595 0 0 673 0 0")))

    def test_full_page_images_after_the_cover_are_the_scanned_signature_pages(self):
        pages = [self.COVER, self.OCR_1, self.OCR_2, self.ACK]
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [], {1, 2}, {1, 2}), [1, 2])
        # ไม่มีชุดภาพเต็มหน้า = กติกาเดิม (แผ่นที่มีข้อความไม่ใช่แผ่นสแกน)
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [], {1, 2}), [])
        # หน้าลงนามที่อ่านได้หนึ่งหน้า + แผ่นสแกนอีกหน้า
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [2], {1}, {1}), [1])

    def test_a_scan_whose_ocr_reads_as_a_signature_page_is_still_a_scan(self):
        pages = [self.COVER, self.OCR_1, self.OCR_2, self.ACK]
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [1, 2], {1, 2}, {1, 2}), [1, 2])
        # หน้าลงนามที่อ่านได้จริง (ไม่ใช่ภาพเต็มหน้า) หนึ่งหน้า + แผ่นสแกนหนึ่งหน้า
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [1, 2], {2}, {2}), [2])
        # หน้าลงนามอ่านได้ครบสองหน้า ไม่ใช่ภาพเต็มหน้า = ไม่มีแผ่นสแกน
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [1, 2], {1, 2}, set()), [])

    def test_a_full_page_image_after_a_text_page_is_not_at_the_signature_position(self):
        pages = [self.COVER, self.ACK, self.OCR_1]
        self.assertEqual(checker_module.scanned_signature_pages(pages, 0, [], {2}, {2}), [])

    def test_the_step_1_preview_shows_the_ocr_scans(self):
        folder, path = self._pdf([self.COVER, (self.OCR_1, FULL_PAGE), (self.OCR_2, FULL_PAGE), self.ACK])
        with folder:
            self.assertEqual(checker_module.signature_preview(str(path)),
                             [{"index": 1, "label": "", "scanned": True},
                              {"index": 2, "label": "", "scanned": True}])

    def test_a_synthetic_book_gets_one_orange_scan_item_and_nothing_else_for_those_sheets(self):
        folder, path = self._pdf([self.COVER, (self.OCR_1, FULL_PAGE), (self.OCR_2, FULL_PAGE), self.ACK,
                                  "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION", "2" + NEWLINE + "More text"])
        with folder:
            result = checker_module.run_check(str(path), None)
        issues = [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]
        scans = [(zone, i["found"]) for zone, i in issues if i["rule_id"] == "FRONT.APPROVAL_SCANNED"]
        self.assertEqual(scans, [("ORANGE", "อ่านหน้าลงนามไม่ได้ เนื่องจากเป็นไฟล์สแกน (แผ่นที่ 2 และ 3 ของไฟล์)")])
        self.assertFalse([i for _z, i in issues if "ไม่พบหน้าลงนาม" in i["found"]])
        for _zone, issue in issues:
            if issue["rule_id"] in ("PAGE.NUMBERING", "PAGE.HEADER"):
                self.assertNotRegex(issue["location"] + issue["found"], r"แผ่นที่ (2|3)\b", issue)

    def test_the_scan_item_translates(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        rep = Report()
        checker_module._report_signature_page_count(rep, [], [1, 2], "roman")
        issue = rep.zones["ORANGE"][0]
        for thai in (issue["found"], issue["expected"], issue["fix"]):
            self.assertIsNotNone(check_i18n.whole_rule(thai, pairs), thai)


class Update182DegreeAbbreviations(unittest.TestCase):
    """ตัวย่อปริญญาที่เจ้าของยืนยัน + ปกอังกฤษเป็นตัวพิมพ์ใหญ่เสมอ + บรรทัด "DEGREE OF …" (อัปเดต 1.8.2 28 ต.ค. 2569)"""

    def test_the_confirmed_doctorate_abbreviations(self):
        self.assertEqual(ethesis_import._degree_abbr("DOCTOR OF APPLIED THAI TRADITIONAL MEDICINE"), "D.ATM.")
        self.assertEqual(ethesis_import._degree_abbr("Doctor of Applied Thai Traditional Medicine"), "D.ATM.")
        self.assertEqual(ethesis_import._degree_abbr_th("การแพทย์แผนไทยประยุกต์ดุษฎีบัณฑิต"), "พทป.ด.")

    def test_the_confirmed_master_abbreviations(self):
        """เจ้าของยืนยันระดับมหาบัณฑิตเพิ่ม 29 ต.ค. 2569 — เดิมเทสต์นี้ล็อกว่าไม่เดา (ยังไม่มีใครยืนยัน)"""
        self.assertEqual(ethesis_import._degree_abbr("MASTER OF APPLIED THAI TRADITIONAL MEDICINE"), "M.ATM.")
        self.assertEqual(ethesis_import._degree_abbr_th("การแพทย์แผนไทยประยุกต์มหาบัณฑิต"), "พทป.ม.")
        self.assertEqual(ethesis_import._degree_abbr_th("การแพทย์แผนไทยประยุกต์มหาบัณฑิต (สาขาสมมติ)"),
                         "พทป.ม. (สาขาสมมติ)")

    def test_a_degree_nobody_confirmed_is_still_not_guessed(self):
        self.assertEqual(ethesis_import._degree_abbr("BACHELOR OF APPLIED THAI TRADITIONAL MEDICINE"), "")
        self.assertEqual(ethesis_import._degree_abbr_th("การแพทย์แผนไทยประยุกต์บัณฑิต"), "")

    def test_the_stem_table_is_unchanged(self):
        self.assertEqual(ethesis_import._degree_abbr_th("ปรัชญาดุษฎีบัณฑิต"), "ปร.ด.")
        self.assertEqual(ethesis_import._degree_abbr_th("วิทยาศาสตรมหาบัณฑิต (ชีวเคมี)"), "วท.ม. (ชีวเคมี)")

    def _imported(self, english):
        lines = ["ชื่อปริญญา", english, "ปรัชญาดุษฎีบัณฑิต"]
        with mock.patch.object(ethesis_import, "_lines_from_pages", return_value=lines), \
                mock.patch.object(ethesis_import, "_detect_format", return_value=""), \
                mock.patch.object(ethesis_import, "_cell_value", return_value=""), \
                mock.patch.object(ethesis_import.pdfplumber, "open", return_value=mock.MagicMock()):
            return ethesis_import.parse_ethesis_pdf("unused.pdf")

    def test_the_cover_degree_is_always_uppercase(self):
        data = self._imported("Doctor of Imaginary Studies(Example Field)")
        self.assertEqual(data["degree_cover_en"], "DOCTOR OF IMAGINARY STUDIES (EXAMPLE FIELD)")
        self.assertEqual(data["degree_sig_en"], "Doctor of Imaginary Studies (Example Field)")
        self.assertEqual(self._imported("DOCTOR OF PHILOSOPHY")["degree_cover_en"], "DOCTOR OF PHILOSOPHY")

    def test_a_full_degree_name_line_with_degree_of_is_a_degree_line(self):
        for line in ("DEGREE OF DOCTORAL OF APPLIED THAI TRADITIONAL MEDICINE",
                     "DOCTOR OF PHILOSOPHY", "MASTER OF CLINICAL TROPICAL MEDICINE"):
            self.assertTrue(checker_module._looks_like_degree_line(line), line)
        for line in ("SOMCHAI EXAMPLE 6700000 SITT/D", "DEGREE PROGRAMME COMMITTEE", "iv"):
            self.assertFalse(checker_module._looks_like_degree_line(line), line)


class Update182AbstractUsesTheFormAbbreviation(unittest.TestCase):
    """ตัวย่อบนบทคัดย่อตรวจด้วยค่าที่เจ้าหน้าที่กรอกในฟอร์ม (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569 "เจ้าหน้าที่จะ input
    เข้าไปให้ ให้ระบบอ่านค่าตามที่ input ใน form") — ข้อมูลสมมติ · ช่องว่างไม่มีการ์ด (ฟอร์มและ /check บังคับกรอก)"""

    ABSTRACT = ("iv" + NEWLINE + "AN EXAMPLE TITLE" + NEWLINE + "SOMCHAI EXAMPLE 6700000 SITT/D" + NEWLINE
                + "DEGREE OF DOCTORAL OF IMAGINARY STUDIES" + NEWLINE + "ABSTRACT" + NEWLINE + "Some text.")

    def _run(self, **approved):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([ScannedSignaturePages.COVER, self.ABSTRACT,
                                              "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION"]))
            result = checker_module.run_check(str(path), {
                "program_language": "international", "degree_sig_en": "Doctor of Imaginary Studies",
                "degree_cover_en": "DOCTOR OF IMAGINARY STUDIES", **approved}, skip_identity_check=True)
        return [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if "ชื่อปริญญาแบบย่อ" in i["found"] or "ตัวย่อ" in i["found"]]

    def test_the_typed_abbreviation_is_what_the_abstract_is_compared_with(self):
        for typed in ("D.IS.", "D.Im.S."):
            [(zone, issue)] = self._run(degree_abbr_en=typed)
            self.assertEqual(zone, "RED")
            self.assertEqual(issue["found"],
                             'ชื่อปริญญาแบบย่อในเล่มเขียนว่า "DEGREE OF DOCTORAL OF IMAGINARY STUDIES"')
            self.assertIn(f'"{typed}"', issue["expected"])

    def test_no_orange_card_for_an_empty_abbreviation(self):
        import ethesis_rules
        self.assertEqual(self._run(), [])
        self.assertNotIn("FORM.DEGREE_ABBR_MISSING", ethesis_rules.RULE_CATALOG)


class Update183PageLabelNoise(unittest.TestCase):
    """สัญลักษณ์เดี่ยวจิ๋วในหัวกระดาษ (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569) — ข้อมูลสมมติ

    เล่มจริงมี "`" ขนาด 9 จุดที่ซ้ายสุดของแถบหัวกระดาษ ข้อความจึงเป็น "` 11" อ่านเลขหน้าไม่ได้ ตำแหน่งขึ้น "หน้าไม่ระบุเลข"
    เกือบทั้งเล่ม และข้อหัวกระดาษส้ม 110 หน้า
    """

    class _Page:
        height = 842

        def __init__(self, *texts):
            self.words = [{"text": text, "top": 50} for text in texts]

        def extract_words(self):
            return self.words

    def test_a_stray_mark_does_not_hide_the_page_label(self):
        for line, label in (("` 11", "11"), ("´ 12", "12"), ("' 7", "7"), ("’ 7", "7"), ("11 `", "11"),
                            ("`11", "11"), ("` iv", "iv"), ("` ก", "ก")):
            with self.subTest(line=line):
                self.assertEqual(checker_module._extract_page_label(line + NEWLINE + "Body text"), label)

    def test_real_text_is_not_cut_into_a_label(self):
        for line in ("Dr. Smith's", "`Chapter", "It's 11 o'clock", "Page ` 11"):
            with self.subTest(line=line):
                self.assertEqual(checker_module._extract_page_label(line + NEWLINE + "Body text."), "")

    def test_a_stray_mark_is_not_other_text_in_the_header(self):
        for texts in (("`", "11"), ("´", "11"), ("'", "11"), ("`11",)):
            with self.subTest(texts=texts):
                tokens = checker_module.header_tokens(self._Page(*texts))
                self.assertEqual(tokens, ["11"])
                self.assertEqual(checker_module.header_extra_text(None, tokens=tokens), "")

    def test_real_header_text_is_still_other_text(self):
        tokens = checker_module.header_tokens(self._Page("`", "Running", "Head's", "11"))
        self.assertEqual(checker_module.header_extra_text(None, tokens=tokens), "Running Head's")


class Update183SignaturePageWithoutHeading(unittest.TestCase):
    """หน้าลงนามที่ไม่มีบรรทัดหัวข้อ "Thesis" / "เรื่อง" (อัปเดต 1.8.3) — เดิมได้ "ไม่พบหน้าลงนามในเล่ม" ทั้งที่มี · ข้อมูลสมมติ"""

    EN = ("AN EXAMPLE TITLE" + NEWLINE + "was submitted to the Faculty of Graduate Studies, Mahidol University" + NEWLINE
          + "for the degree of Doctor of Philosophy" + NEWLINE + "on 1 June 2026" + NEWLINE
          + "Thesis Advisory Committee" + NEWLINE + "Somchai Example, Ph.D.")
    TH = ("ชื่อเรื่องสมมติ" + NEWLINE + "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" + NEWLINE
          + "ปริญญาปรัชญาดุษฎีบัณฑิต" + NEWLINE + "คณะกรรมการที่ปรึกษา")

    def test_the_template_sentence_with_a_committee_is_a_signature_page(self):
        self.assertEqual(checker_module.front_section_kind(self.EN)[0], "signature")
        self.assertEqual(checker_module.front_section_kind(self.TH)[0], "signature")

    def test_one_signal_alone_is_not_enough(self):
        sentence_only = "AN EXAMPLE TITLE" + NEWLINE + "was submitted to the Faculty of Graduate Studies"
        self.assertEqual(checker_module.front_section_kind(sentence_only)[0], "")
        committee_only = "AN EXAMPLE TITLE" + NEWLINE + "Thesis Advisory Committee: Somchai Example, Ph.D."
        self.assertEqual(checker_module.front_section_kind(committee_only)[0], "")

    def test_other_front_pages_are_not_taken(self):
        abstract = ("AN EXAMPLE TITLE" + NEWLINE + "THESIS ADVISORY COMMITTEE: SOMCHAI EXAMPLE, Ph.D." + NEWLINE + "ABSTRACT")
        self.assertEqual(checker_module.front_section_kind(abstract)[0], "abstract_en")
        ack = ("ACKNOWLEDGEMENTS" + NEWLINE + "I thank my thesis committee and the Faculty of Graduate Studies.")
        self.assertEqual(checker_module.front_section_kind(ack)[0], "ack")
        cover = ("ชื่อเรื่องสมมติ" + NEWLINE + "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร" + NEWLINE + "คณะกรรมการ")
        self.assertEqual(checker_module.front_section_kind(cover)[0], "")

    def test_a_synthetic_book_is_no_longer_told_it_has_no_signature_pages(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([ScannedSignaturePages.COVER, "i" + NEWLINE + self.EN, "ii" + NEWLINE + self.EN,
                                              ScannedSignaturePages.ACK,
                                              "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION"]))
            result = checker_module.run_check(str(path), None)
        found = [i["found"] for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]
        self.assertFalse([text for text in found if "ไม่พบหน้าลงนาม" in text], found)

    def test_a_book_without_signature_pages_still_gets_the_red_item(self):
        rep = Report()
        checker_module._report_signature_page_count(rep, [], [], "roman")
        self.assertEqual(rep.zones["RED"][0]["found"], "ไม่พบหน้าลงนามในเล่ม")


class Update183BiographyItem(unittest.TestCase):
    """ไม่พบ BIOGRAPHY อยู่หมวดส่วนท้าย (เจ้าหน้าที่แก้มือ — อัปเดต 1.8.3) เดิมตำแหน่ง "ทั้งเล่ม" ตกหมวดเนื้อหา"""

    def _book(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([ScannedSignaturePages.COVER,
                                              "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION"]))
            return checker_module.run_check(str(path), None)

    def test_the_item_sits_under_end_matter(self):
        result = self._book()
        [issue] = [i for i in result["issues_by_zone"]["RED"] if "BIOGRAPHY" in i["found"]]
        self.assertEqual(issue["location"], "ส่วนท้ายเล่ม")
        self.assertEqual(checker_module.summary_section(issue), "ส่วนท้ายเล่ม")
        summary = checker_module.plain_summary(result)
        tail = summary[summary.index("ส่วนท้ายเล่ม"):]
        self.assertIn(". ไม่พบประวัติผู้วิจัย (BIOGRAPHY)", tail)    # ตำแหน่งเท่าชื่อหมวด ไม่พิมพ์ซ้ำ

    def test_the_english_says_last_page(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        self.assertEqual(check_i18n.tr_en("ต้องมีและเป็นหน้าสุดท้ายของเล่ม", pairs),
                         "Required and must be the last page of the document")
        self.assertEqual(check_i18n.tr_en("ส่วนท้ายเล่ม", pairs), "End matter")


class Update183DegreeLineQuote(unittest.TestCase):
    """ข้อชื่อปริญญายกเฉพาะชื่อปริญญาที่พิมพ์ ไม่ยกประโยคของ template มาด้วย (อัปเดต 1.8.3) — ข้อมูลสมมติ"""

    WANT = "DOCTOR OF PHILOSOPHY (IMAGINARY STUDIES)"

    def _quote(self, *lines, abstract=False):
        return checker_module.closest_degree_line(NEWLINE.join(lines), self.WANT, abstract)

    def test_the_template_sentence_is_not_quoted(self):
        self.assertEqual(self._quote("A THESIS SUBMITTED IN PARTIAL FULFILLMENT", "OF THE REQUIREMENTS FOR THE DEGREE OF",
                                     "Imaginary Studies", "FACULTY OF GRADUATE STUDIES"), "Imaginary Studies")
        self.assertEqual(self._quote("OF THE REQUIREMENTS FOR", "THE DEGREE OF Imaginary Studies"), "Imaginary Studies")
        self.assertEqual(self._quote("for the degree of Degree (Imaginary Studies)"), "Degree (Imaginary Studies)")

    def test_a_correct_cover_still_matches(self):
        page = NEWLINE.join(("OF THE REQUIREMENTS FOR", "THE DEGREE OF DOCTOR OF PHILOSOPHY", "(IMAGINARY STUDIES)"))
        self.assertEqual(compare_reference_text(page, self.WANT, "degree", degree_line=True)["status"], "exact")

    def test_the_abstract_line_is_quoted_as_printed(self):
        self.assertEqual(self._quote("SOMCHAI EXAMPLE 6700000 TEST/D", "DEGREE OF DOCTORAL OF IMAGINARY STUDIES",
                                     abstract=True), "DEGREE OF DOCTORAL OF IMAGINARY STUDIES")


class Update183AckAuthorSummary(unittest.TestCase):
    """ไม่พบชื่อผู้เขียนท้ายกิตติกรรมประกาศ ไม่มีอะไรให้ "แก้เป็น" — ใช้ประโยคเต็ม (อัปเดต 1.8.3) · ข้อมูลสมมติ"""

    @staticmethod
    def _summary(found):
        rep = Report()
        rep.add("RED", "front_matter", "กิตติกรรมประกาศ (หน้า iii)", found,
                'ท้ายกิตติกรรมประกาศต้องเป็นชื่อผู้เขียน "Somchai Example"', "", "FRONT.ACK_AUTHOR")
        return checker_module.plain_summary(checker_module.check_result(rep, {"front_label_style": "roman"}))

    def test_not_found_uses_the_full_sentence(self):
        summary = self._summary("ไม่พบชื่อผู้เขียนในส่วนท้ายของกิตติกรรมประกาศ")
        self.assertIn('ท้ายกิตติกรรมประกาศต้องเป็นชื่อผู้เขียน "Somchai Example"', summary)
        self.assertNotIn('ต้องแก้เป็น "Somchai Example"', summary)

    def test_a_misspelt_name_still_says_change_it_to(self):
        summary = self._summary('ชื่อผู้เขียนท้ายกิตติกรรมประกาศเขียนว่า "Somchai Exampel"')
        self.assertIn('ต้องแก้เป็น "Somchai Example"', summary)

    def test_the_english(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        self.assertEqual(check_i18n.tr_en('ท้ายกิตติกรรมประกาศต้องเป็นชื่อผู้เขียน "Somchai Example"', pairs),
                         'The acknowledgements must end with the author\'s name "Somchai Example"')


class Update183NoThaiLeftInEnglish(unittest.TestCase):
    """คำไทยปนในรายงานภาษาอังกฤษ (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569) — ทุกรูปของตำแหน่งที่ประกอบจาก page_ref

    สาเหตุที่ด่านเดิมไม่เห็น: เล่มทดสอบพิมพ์เลขหน้าครบและมีหน้าลงนามทุกเล่ม — check_i18n --corpus จึงรันแบบอ่านเลขหน้าไม่ได้
    และแบบไม่มีหน้าลงนามเพิ่ม เก็บ detail ที่ระบบเขียนเอง และแปลรูปตำแหน่งที่ประกอบเองโดยตรงด้วยแล้ว
    """

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        cls.i18n = check_i18n
        _block, cls.pairs = check_i18n.load_tr()

    def test_the_composed_locations(self):
        none = "page with no page number (sheet 4 of the file)"
        for name, english in (("กิตติกรรมประกาศ", "Acknowledgements"), ("บทคัดย่อ (อังกฤษ)", "English abstract"),
                              ("บทคัดย่อ (ไทย)", "Thai abstract")):
            with self.subTest(name=name):
                self.assertEqual(self.i18n.tr_en(checker_module.front_span_location(
                    name, "หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)"), self.pairs), f"{english} ({none})")
                self.assertEqual(self.i18n.translation_problems(
                    name, self.i18n.tr_en(checker_module.front_span_location(name, "หน้า 5"), self.pairs)), [])
        self.assertIn("5", self.i18n.tr_en(checker_module.front_span_location("กิตติกรรมประกาศ", "หน้า 5"), self.pairs))

    def test_every_form_has_no_thai_left(self):
        for thai, english in (
            ("บทที่ 2 ในสารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)) และในเนื้อหา (หน้าไม่ระบุเลข (แผ่นที่ 26 ของไฟล์))",
             "Chapter 2 in Table of contents (page with no page number (sheet 9 of the file)) "
             "and in the body (page with no page number (sheet 26 of the file))"),
            ("บทที่ 2 ในสารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)) และในเนื้อหา (หน้า 11)",
             "Chapter 2 in Table of contents (page with no page number (sheet 9 of the file)) and in the body (page 11)"),
            ("บทที่ 2 ในสารบัญ (หน้า viii) และในเนื้อหา (หน้าไม่ระบุเลข (แผ่นที่ 26 ของไฟล์))",
             "Chapter 2 in Table of contents (page viii) and in the body (page with no page number (sheet 26 of the file))"),
            ("หน้าลงนาม 1 ประธานหลักสูตร (หน้าไม่ระบุเลข (แผ่นที่ 2 ของไฟล์))",
             "Signature page 1 program director box (page with no page number (sheet 2 of the file))"),
            ("หน้าไม่ระบุเลข (แผ่นที่ 101 ของไฟล์) ถึง หน้าไม่ระบุเลข (แผ่นที่ 105 ของไฟล์) (5 หน้า)",
             "pages with no page number (sheets 101 to 105 of the file, 5 pages)"),
            ("ระบบหาหน้าลงนามไม่เจอ", "Signature pages not found"),
            ("ระบบหาหน้าบทคัดย่อไม่เจอ", "Abstract pages not found"),
            ('ชื่อนักศึกษาบนหน้านี้พิมพ์ว่า "Somchai Example" ต้องเป็นตัวพิมพ์ใหญ่ทั้งหมด (UPPERCASE)',
             'The name printed on this page is "Somchai Example"; it must be in ALL CAPS (UPPERCASE)'),
            ('ชื่อนักศึกษาบนหน้านี้พิมพ์ว่า "Mr. Somchai Example" มีคำนำหน้านาม "Mr." ซึ่งหน้านี้ต้องไม่มี',
             'The name printed on this page is "Mr. Somchai Example"; it has the title "Mr.", which this page must not have'),
            ('ชื่อนักศึกษาบนหน้านี้พิมพ์ว่า "Mr. SOMCHAI EXAMPLE" ต้องเป็นตัวพิมพ์ใหญ่ทั้งหมด (UPPERCASE) และ '
             'มีคำนำหน้านาม "Mr." ซึ่งหน้านี้ต้องไม่มี',
             'The name printed on this page is "Mr. SOMCHAI EXAMPLE"; it must be in ALL CAPS (UPPERCASE) and '
             'has the title "Mr.", which this page must not have'),
        ):
            with self.subTest(thai=thai):
                en = self.i18n.tr_en(thai, self.pairs)
                self.assertEqual(en, english)
                self.assertEqual(self.i18n.translation_problems(thai, en), [])

    def test_every_composed_location_shape_translates(self):
        """ทุกรูปตำแหน่งที่ประกอบจาก page_ref ทั้งมีเลขหน้าและไม่มีเลขหน้า — รันได้โดยไม่ต้องมีเล่มจริง"""
        shapes = [checker_module.front_span_location(name, "{ref}")
                  for name in ("กิตติกรรมประกาศ", "บทคัดย่อ (อังกฤษ)", "บทคัดย่อ (ไทย)")]
        for shape in shapes + list(self.i18n.COMPOSED_LOCATIONS):
            for ref in ("หน้า 5", "หน้า iv", "หน้า ก", "หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)"):
                thai = shape.replace("{ref}", ref)
                with self.subTest(thai=thai):
                    self.assertEqual(self.i18n.translation_problems(thai, self.i18n.tr_en(thai, self.pairs)), [])

    def test_the_gate_runs_the_forms_the_test_books_do_not_have(self):
        source = inspect.getsource(self.i18n.collect_corpus)
        for marker in ('{"_extract_page_label":', '{"front_section_kind": without_signature_pages}',
                       '("skipped", "notice")', "checker.front_span_location("):
            self.assertIn(marker, source)


class Update183SignatureTableReader(unittest.TestCase):
    """ตัวอ่านรายชื่อกรรมการบนหน้าลงนาม (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569) — ชื่อสมมติทั้งหมด

    เล่มจริงที่เส้นประยาวจนตัดบรรทัด: แถวเลื่อนไปหนึ่งแถว ชื่อนักศึกษาถูกนับเป็นกรรมการ ได้แดง "รายชื่อเกิน 4 ชื่อ อนุมัติ 3"
    ทั้งที่รายชื่อครบ และหน้าที่ชื่อยาวตัดบรรทัดได้เศษชื่อ ชื่อฝั่งตรงข้ามหาย
    """

    class _Page:
        height, width = 842, 595
        chars = []

        def __init__(self, words):
            self.words = words

        def extract_words(self, **_kwargs):
            return self.words

    LEFT, RIGHT = 60, 320

    def _line(self, top, left="", right=""):
        words = [{"text": tok, "top": top, "x0": self.LEFT + k * 40} for k, tok in enumerate(left.split())]
        return words + [{"text": tok, "top": top, "x0": self.RIGHT + k * 40} for k, tok in enumerate(right.split())]

    def _dots(self, top, wrapped=True):
        """เส้นประสองช่อง — wrapped = ยาวจนตัดเป็นสองบรรทัด"""
        lines = self._line(top, "………………", "………………")
        return lines + (self._line(top + 13, "……", "……") if wrapped else [])

    def _read(self, *blocks):
        return signature_committee_slots(self._Page([w for block in blocks for w in block]))

    def _candidate_rows(self, wrapped):
        return [
            self._dots(100, wrapped), self._line(130, "Somchai Example", "Assoc. Prof. Anan One,"),
            self._line(143, "Candidate", "Ph.D. (Example Studies)"),
            self._dots(180, wrapped), self._line(210, "Assoc. Prof. Boon Two,", "Assoc. Prof. Chai Three,"),
            self._line(223, "Ph.D. (Example One)", "Ph.D. (Example Two)"),
            self._dots(260, wrapped), self._line(290, "Prof. Dean Four,", "Prof. Head Five,"),
            self._line(303, "Dean", "Program Director"),
        ]

    def test_a_wrapped_dotted_line_is_one_line(self):
        for wrapped in (False, True):
            with self.subTest(wrapped=wrapped):
                members, quals, _bottom, _raw = self._read(*self._candidate_rows(wrapped))
                self.assertEqual({k: v for k, v in members.items() if v},
                                 {1: "Anan One", 2: "Chai Three", 9: "Boon Two"})
                self.assertEqual(quals[1], "Ph.D. (Example Studies)")

    def test_dotted_lines_of_empty_slots_stay_separate_rows(self):
        """เส้นประติดกันที่ห่างกันเกินหนึ่งบรรทัด = ช่องว่างของ template — ไม่ใช่เส้นตัดบรรทัด (ห้ามยุบ ไม่งั้นกรรมการหาย)"""
        members, *_rest = self._read(
            self._dots(100, False), self._line(130, "Somchai Example", "Assoc. Prof. Anan One,"),
            self._line(143, "Candidate", "Ph.D. (Example Studies)"),
            self._dots(180, False), self._dots(230, False), self._dots(280, False),
            self._dots(330, False), self._line(360, "Prof. Dean Four,", "Prof. Head Five,"),
        )
        self.assertEqual({k: v for k, v in members.items() if v}, {1: "Anan One"})

    def test_the_student_is_not_counted_as_a_committee_member(self):
        members, *_rest = self._read(*self._candidate_rows(True))
        names = [name for name in members.values() if name]
        self.assertNotIn("Somchai Example", names)
        self.assertEqual(len(names), 3)

    def test_a_candidate_slot_is_skipped_on_any_row_by_its_label(self):
        """ดูจากป้ายใต้ชื่อ ไม่เทียบชื่อคน — กรรมการชื่อคล้ายนักศึกษาไม่ถูกตัด"""
        members, *_rest = self._read(
            self._dots(100, False), self._line(130, "", "Assoc. Prof. Somchai Example,"),
            self._line(143, "", "Ph.D. (Example Studies)"),
            self._dots(180, False), self._line(210, "Somchai Example", "Assoc. Prof. Boon Two,"),
            self._line(223, "Candidate", "Ph.D. (Example Two)"),
            self._dots(260, False), self._line(290, "Prof. Dean Four,", "Prof. Head Five,"),
        )
        self.assertEqual({k: v for k, v in members.items() if v}, {1: "Somchai Example", 2: "Boon Two"})
        thai, *_rest = self._read(
            self._dots(100, False), self._line(130, "", "ก ไก่,"), self._line(143, "", "ปร.ด. (สมมติ)"),
            self._dots(180, False), self._line(210, "สมชาย ตัวอย่าง", "ข ไข่,"),
            self._line(223, "ผู้วิจัย", "ปร.ด. (สมมติ)"),
            self._dots(260, False), self._line(290, "ค ควาย,", "ง งู,"),
        )
        self.assertNotIn("สมชาย ตัวอย่าง", [name for name in thai.values() if name])

    def test_a_name_that_wraps_is_read_whole_and_the_other_side_is_kept(self):
        members, quals, _bottom, _raw = self._read(
            self._dots(100), self._line(130, "Somchai Example", "Lecturer Anan One,"),
            self._line(143, "Candidate", "Ph.D. (Example Studies)"),
            self._dots(180), self._line(210, "Assistant professor Boon"),
            self._line(223, "Twoname ,", "Assoc. Prof. Chai Three,"),
            self._line(236, "Ph.D. (Example One)", "Ph.D. (Example Two)"),
            self._dots(260), self._line(290, "Prof. Dean Four,", "Prof. Head Five,"),
        )
        self.assertEqual({k: v for k, v in members.items() if v},
                         {1: "Anan One", 2: "Chai Three", 9: "Boon Twoname"})
        self.assertEqual(quals[2], "Ph.D. (Example Two)")
        self.assertEqual(quals[9], "Ph.D. (Example One)")

    def test_a_qualification_or_role_below_an_empty_slot_is_not_a_name(self):
        members, quals, _bottom, _raw = self._read(
            self._dots(100, False), self._line(130, "", "Assoc. Prof. Anan One,"),
            self._line(143, "", "Ph.D. (Example Studies)"),
            self._dots(180, False), self._line(210, "", "Assoc. Prof. Boon Two,"),
            self._line(223, "Ph.D. (Left Over)", "Ph.D. (Example Two)"),
            self._dots(260, False), self._line(290, "", "Assoc. Prof. Chai Three,"),
            self._line(303, "Member", "Ph.D. (Example Three)"),
            self._dots(340, False), self._line(370, "Prof. Dean Four,", "Prof. Head Five,"),
        )
        self.assertEqual({k: v for k, v in members.items() if v}, {1: "Anan One", 2: "Boon Two", 3: "Chai Three"})
        self.assertEqual(quals[2], "Ph.D. (Example Two)")

    def test_a_correct_page_no_longer_gets_the_too_many_names_item(self):
        rep = Report()
        members, *_rest = self._read(*self._candidate_rows(True))
        names = checker_module.committee_name_list(members)
        self.assertTrue(checker_module.committee_read_is_trustworthy(names))
        checker_module._report_committee_count(rep, [{"name": "ก"}, {"name": "ข"}, {"name": "ค"}], names,
                                               "หน้าลงนาม 1 (หน้า i)")
        self.assertEqual(rep.zones["RED"], [])

    def test_a_fragment_is_never_counted(self):
        """อ่านไม่ครบ/ได้เศษชื่อ = นับจำนวนไม่ได้ ห้ามฟ้องแดงจากการอ่านที่ไม่ครบ"""
        self.assertFalse(checker_module.committee_read_is_trustworthy(["Anan One", "Boon"]))


class Update183ReferencesItem(unittest.TestCase):
    """ไม่พบหน้ารายการอ้างอิง อยู่หมวดส่วนท้ายเหมือน BIOGRAPHY (อัปเดต 1.8.3) — เดิมตำแหน่ง "ทั้งเล่ม" ตกหมวดเนื้อหา"""

    def test_the_item_sits_under_end_matter(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages([ScannedSignaturePages.COVER,
                                              "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION"]))
            result = checker_module.run_check(str(path), None)
        [issue] = [i for i in result["issues_by_zone"]["RED"] if i["found"] == "ไม่พบหน้ารายการอ้างอิง"]
        self.assertEqual(issue["location"], "ส่วนท้ายเล่ม")
        self.assertEqual(checker_module.summary_section(issue), "ส่วนท้ายเล่ม")


class NotCheckedTurnitinAndLateFeeWording(unittest.TestCase):
    """รายการ "สิ่งที่ระบบไม่ตรวจ" ต้องบอกตรงกับที่ระบบทำจริง (เจ้าของยืนยันถ้อยคำ 30 ต.ค. 2569)

    ตั้งแต่อัปเดต 1.4 ระบบอ่านค่า Overall Similarity และคำนวณค่าปรับแล้ว ถ้อยคำเดิมบอกว่าไม่ตรวจเปอร์เซ็นต์ความซ้ำซ้อนและกำหนดเวลา
    """

    WORDING = (
        ("การตรวจ Plagiarism ในเนื้อหาเล่ม (ระบบอ่านเฉพาะค่า Overall Similarity จากไฟล์ Turnitin ที่แนบ)",
         "Plagiarism in the document content (the system only reads the Overall Similarity value from the attached Turnitin file)"),
        ("ขั้นตอนส่งเล่มและสิทธิ์การเผยแพร่ (ค่าปรับระบบคำนวณจากวันที่ในแบบฟอร์ม เจ้าหน้าที่แก้ได้)",
         "Submission steps and publication rights (the late fee is calculated from the dates in the form, and staff can change it)"),
    )

    def test_the_owners_wording_replaces_the_old_lines(self):
        for thai, _english in self.WORDING:
            self.assertIn(thai, NOT_CHECKED)
        for old in ("Plagiarism หรือเปอร์เซ็นต์ความซ้ำซ้อน", "ขั้นตอนส่งเล่ม กำหนดเวลา และสิทธิ์การเผยแพร่"):
            self.assertNotIn(old, NOT_CHECKED)

    def test_the_english_has_no_thai_left(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        for thai, english in self.WORDING:
            with self.subTest(thai=thai):
                self.assertEqual(check_i18n.tr_en(thai, pairs), english)
                self.assertIsNotNone(check_i18n.whole_rule(thai, pairs))


class RunningHeadPageLabel(unittest.TestCase):
    """หัวกระดาษแบบ "ข้อความ / เลข" และบรรทัดจุดไข่ปลา (เล่มจริงที่เจ้าของตรวจเอง 31 ต.ค. 2569)"""

    def test_label_after_slash_in_a_running_head_is_read(self):
        head = "Fac. of Grad. Studies, Test Univ. M.Sc. / "
        self.assertEqual(checker_module._extract_page_label(head + "12\nBody text"), "12")
        self.assertEqual(checker_module._extract_page_label(head + "iv\nBody text"), "iv")
        self.assertEqual(checker_module._extract_page_label("Test Univ. Ph.D. (Nursing) / 7\nBody"), "7")

    def test_body_text_ending_in_a_slash_expression_is_not_a_label(self):
        for line in ("Fasting glucose was 5 mg/dL", "Data were stored on CD/DVD", "The ratio was 3 / 10",
                     "Glucose unit mg / dL"):
            self.assertEqual(checker_module._extract_page_label(f"{line}\nMore text\n45"), "45", line)

    def test_wrapped_dot_leader_is_not_a_page_label(self):
        self.assertEqual(checker_module._extract_page_label("Table 4.2 Long caption\nthat wraps\n.... 61"), "")
        self.assertEqual(checker_module._extract_page_label("Table 4.2 Long caption\nthat wraps\n…… 61"), "")

    def test_plain_decorated_page_numbers_still_read(self):
        self.assertEqual(checker_module._extract_page_label("Body text\n. 7"), "7")
        self.assertEqual(checker_module._extract_page_label("- 7 -\nBody text"), "7")
        self.assertEqual(checker_module._extract_page_label("12\nBody text"), "12")

    def test_running_head_is_not_quoted_as_page_content(self):
        head = "Fac. of Grad. Studies, Test Univ. M.Sc. / ii"
        self.assertEqual(checker_module._without_running_head(f"{head}\nABSTRACT\nBody"), "ABSTRACT\nBody")
        self.assertEqual(checker_module._without_running_head("ABSTRACT\nBody / ii"), "ABSTRACT\nBody / ii")
        compared = checker_module.compare_reference_text(f"{head}\nABSTRACT\nPlain body sentence about something.",
                                                  "M.Sc.", "degree", degree_line=True, abstract=True)
        self.assertNotIn("Fac. of Grad.", compared["actual"])


class TocBareChapter(unittest.TestCase):
    """สารบัญมีแค่เลขบท ไม่มีชื่อบท — เจ้าของ 31 ต.ค. 2569 "เขามีแค่ CHAPTER ไม่ใช่ชื่อบท" """

    def test_chapter_lines_without_a_name(self):
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER I .... 1"), 1)
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER IV ....... 49", "CHAPTER V ....... 80"), 4)
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER 2 15"), 2)
        self.assertEqual(checker_module.toc_bare_chapter("บทที่ 3 ...... 35"), 3)
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER 1", "1.1 Background 2"), 1)
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER 6", "REFERENCES 100"), 6)

    def test_line_with_a_page_number_is_a_finished_entry_even_before_a_heading(self):
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER I .... 1", "Background of the study .... 1"), 1)

    def test_chapter_with_a_name_is_not_bare(self):
        self.assertIsNone(checker_module.toc_bare_chapter("CHAPTER 1 INTRODUCTION .... 1"))
        self.assertIsNone(checker_module.toc_bare_chapter("บทที่ 1 บทนำ .... 1"))
        self.assertIsNone(checker_module.toc_bare_chapter("CHAPTER 1", "INTRODUCTION .... 1"))
        self.assertIsNone(checker_module.toc_bare_chapter("REFERENCES .... 100"))

    def test_the_wording_says_there_is_a_number_but_no_title(self):
        """เจ้าของเกลาความ 31 ต.ค. 2569: "มีแค่เลขบท ไม่มีชื่อบท" ไม่ใช่ชื่อบทไม่เต็ม"""
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('ชื่อบทในสารบัญมีเพียงเลขบท เช่น "CHAPTER I" ไม่มีชื่อบท',
                 'The table of contents shows only the chapter number, e.g. "CHAPTER I", with no chapter title'),
                ('ชื่อบทในสารบัญมีเพียงเลขบท ไม่มีชื่อบท: "CHAPTER II" และ "CHAPTER III"',
                 'The table of contents shows only the chapter number, with no chapter title: '
                 '"CHAPTER II" and "CHAPTER III"'),
                ("ทุกบทในสารบัญต้องมีทั้งเลขบทและชื่อบท",
                 "Every chapter in the table of contents must show both the chapter number and the chapter title"),
                ("เพิ่มชื่อบทต่อจากเลขบทในสารบัญให้ครบทุกบท",
                 "Add the chapter title after the chapter number for every chapter in the table of contents")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)

    def test_the_example_comes_from_what_the_book_printed(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('f\'ชื่อบทในสารบัญมีเพียงเลขบท เช่น "{toc_bare[0][1]}" ไม่มีชื่อบท\'', source)

    def test_the_printed_chapter_number_has_no_dot_leader_or_page_number(self):
        """เดิมยกทั้งจุดไข่ปลาและเลขหน้ามาด้วย เพราะ "CHAPTER I .... 1" เข้าเงื่อนไขข้อความที่ลงท้ายด้วยตัวเลข"""
        for raw, printed in (("CHAPTER I .... 1", "CHAPTER I"), ("CHAPTER II 15", "CHAPTER II"),
                             ("CHAPTER 2 ... 15", "CHAPTER 2"), ("CHAPTER 12", "CHAPTER 12"),
                             ("บทที่ 3 ...... 35", "บทที่ 3"), ("  CHAPTER IV", "CHAPTER IV")):
            self.assertEqual(checker_module.soft(raw[:checker_module._TOC_BARE_CHAPTER.match(raw).end(1)]), printed, raw)


class ChapterNumberByPosition(unittest.TestCase):
    """เลขบทผิดตำแหน่งเดียว บอกเลขตามลำดับจริง — เดิมสั่งให้แก้ CHAPTER VI เป็น "CHAPTER 6" ทั้งที่เป็นบทที่ 4"""

    def test_one_repeated_number_out_of_sequence(self):
        self.assertEqual(checker_module.chapter_number_by_position([1, 2, 3, 6, 5, 6]), {3: 4})

    def test_a_number_that_does_not_repeat_may_be_a_missing_chapter(self):
        self.assertEqual(checker_module.chapter_number_by_position([1, 2, 4, 5]), {})
        self.assertEqual(checker_module.chapter_number_by_position([1, 2, 3, 5, 6]), {})

    def test_several_wrong_numbers_are_left_alone(self):
        self.assertEqual(checker_module.chapter_number_by_position([1, 3, 3, 3, 6, 6]), {})
        self.assertEqual(checker_module.chapter_number_by_position([1, 2, 3]), {})


class NotFoundInsteadOfQuotingAnotherLine(unittest.TestCase):
    """หน้าไม่มีชื่อเรื่อง = "ไม่พบ" ไม่ยกประโยคอื่นมาอ้างว่าเป็นชื่อเรื่องที่ผิด"""

    def test_unrelated_text_is_reported_as_not_found(self):
        compared = {"status": "mismatch", "actual": "Fac. of Grad. Studies, Test Univ.", "score": 0.1}
        detail = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, "A STUDY OF SOMETHING")
        self.assertEqual(str(detail), "ไม่พบชื่อเรื่องที่ตรงกับข้อมูลในระบบบนหน้านี้")
        self.assertTrue(detail.title_lead)

    def test_other_language_label_drops_the_book_wording(self):
        compared = {"status": "mismatch", "actual": "unrelated", "score": 0.1}
        self.assertEqual(str(checker_module.title_mismatch_detail("ชื่อเรื่องภาษาอังกฤษในรูปเล่ม ", compared)),
                         "ไม่พบชื่อเรื่องภาษาอังกฤษที่ตรงกับข้อมูลในระบบบนหน้านี้")

    def test_a_close_but_wrong_title_is_still_quoted(self):
        compared = {"status": "mismatch", "actual": "A STUDY OF ANOTHER THING", "score": 0.7}
        self.assertIn("A STUDY OF ANOTHER THING",
                      str(checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, "A STUDY OF SOMETHING")))


class EverySentenceInTheCodeHasEnglish(unittest.TestCase):
    """ด่านสแกนประโยคจากโค้ด — ไม่ต้องรอเล่มที่เข้าเงื่อนไข คำไทยจึงไม่หลุดไปถึงรายงานอังกฤษของนักศึกษา"""

    def test_no_report_sentence_leaks_thai(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.literal_problems(pairs), [])

    def test_sentences_found_on_the_real_book_translate_fully(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("พบรหัสนักศึกษา 6401234 ABCD/M ต่อท้าย/อยู่ใกล้ชื่อนักศึกษา",
                 "Student ID 6401234 ABCD/M was found next to the student name"),
                ("หน้าปกต้องแสดงเฉพาะชื่อ-นามสกุล โดยไม่มีรหัสนักศึกษา",
                 "The cover page must show only the first and last name, without the student ID"),
                ("สารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)) กับLIST OF TABLES (หน้าไม่ระบุเลข (แผ่นที่ 7 ของไฟล์))",
                 "Table of contents (page with no page number (sheet 4 of the file)) vs LIST OF TABLES "
                 "(page with no page number (sheet 7 of the file))"),
                ("สารบัญ (หน้า iv) กับกิตติกรรมประกาศ (หน้าไม่ระบุเลข (แผ่นที่ 2 ของไฟล์))",
                 "Table of contents (page iv) vs Acknowledgements (page with no page number (sheet 2 of the file))"),
                ('ชื่อนักศึกษาของนักศึกษาในหน้าบทคัดย่อต้องสะกดตรงข้อมูลอนุมัติ: "JANE DOE"',
                 'The student name on the abstract page must be spelled as in the approved data: "JANE DOE"'),
                ("ไม่พบชื่อนักศึกษาบนหน้านี้", "No student name was found on this page")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)


class MonthFirstEnglishExamDate(unittest.TestCase):
    """"on October 14, 2026" คือวันเดียวกับ "14 October 2026" — เจ้าของสั่ง 31 ต.ค. 2569"""

    def test_the_same_day_is_accepted(self):
        for approved, printed in (("14 October 2026", "on October 14, 2026"),
                                  ("14 October 2026", "on October 14 2026"),
                                  ("4 October 2026", "on October 04, 2026"),
                                  ("1 September 2026", "on September 1, 2026"),
                                  ("1 May 2026", "on May 1, 2026"),
                                  ("14 October 2026", "on 14 October 2026")):
            self.assertTrue(checker_module.exam_date_on_page(approved, printed), printed)

    def test_a_different_day_is_still_refused(self):
        for approved, printed in (("14 October 2026", "on October 15, 2026"),
                                  ("14 October 2026", "on October 4, 2026"),
                                  ("4 October 2026", "on October 14, 2026"),
                                  ("14 October 2026", "on October 14, 2025"),
                                  ("14 October 2026", "on November 14, 2026")):
            self.assertFalse(checker_module.exam_date_on_page(approved, printed), printed)

    def test_a_wrong_date_is_quoted_as_printed(self):
        self.assertEqual(checker_module.find_signature_date("approved on October 15, 2026\nDean"), "October 15, 2026")
        self.assertEqual(checker_module.find_signature_date("on 15 October 2026"), "15 October 2026")

    def test_a_cut_off_chapter_name_is_still_wrong(self):
        """ชื่อบทไม่ครบ (เจ้าของ 31 ต.ค. 2569) ข้อเทียบชื่อบทจับอยู่แล้ว ข้อเลขบทเปล่าต้องไม่กลืนกรณีนี้"""
        self.assertEqual(checker_module.canonical_title_status("LITERATURE", 2, 1)[0], "wrong")
        self.assertIsNone(checker_module.toc_bare_chapter("CHAPTER 2 LITERATURE .... 15"))


class TheExamDateIsComparedByDayNotByFormat(unittest.TestCase):
    """กฎเจ้าของ 31 ต.ค. 2569: "แค่ format ต่างกันแต่เป็นวันเดียวกัน ซึ่งตรงกับข้อมูล ถือว่าโอเค" """

    SAME_DAY = ("on 14 October 2026", "on 14 October, 2026", "on 14 Oct 2026", "on 14 Oct. 2026", "on 14th October 2026",
                "on the 14th of October 2026", "14-Oct-2026", "14October2026",
                "on October 14, 2026", "on October 14 2026", "on Oct 14, 2026", "on Oct. 14, 2026",
                "on October 14th, 2026", "on OCTOBER 14, 2026", "on October\n14, 2026",
                "วันที่ 14 ตุลาคม 2569", "วันที่ 14 ตุลาคม พ.ศ. 2569", "วันที่ 14 ตุลาคมพ.ศ.2569", "วันที่ ๑๔ ตุลาคม ๒๕๖๙",
                "14 ต.ค. 2569", "14 ต.ค. พ.ศ. 2569", "14 เดือนตุลาคม พ.ศ. 2569", "14 ตุลาคม พุทธศักราช 2569",
                "on 14/10/2026", "on 14-10-2026", "on 14.10.2026", "on 14/10/2569", "on 2026-10-14", "on 10/14/2026",
                "on 14 October 2569", "วันที่ 14 ตุลาคม 2026")

    def test_every_format_of_the_same_day_matches(self):
        for approved in ("14 October 2026", "14 ตุลาคม 2569", "October 14, 2026"):
            for printed in self.SAME_DAY:
                self.assertTrue(checker_module.exam_date_on_page(approved, printed), (approved, printed))

    def test_a_different_day_never_matches(self):
        for printed in ("on October 15, 2026", "on Oct 4, 2026", "on 4 Oct 2026", "on November 14, 2026",
                        "on October 14, 2025", "on 14 October 2568", "on 14 ต.ค. 2568", "on 14 พ.ย. 2569",
                        "on 04/10/2026", "on 14/11/2026", "on 14/10/2025", "on 2026-10-15"):
            self.assertFalse(checker_module.exam_date_on_page("14 October 2026", printed), printed)

    def test_a_date_missing_its_day_or_year_is_not_a_date(self):
        for printed in ("on October 2026", "on 14 October", "on October 14", "on 14/10/26", "2026", "14"):
            self.assertFalse(checker_module.exam_date_on_page("14 October 2026", printed), printed)
            self.assertEqual(checker_module.dates_on_page(printed), [], printed)

    def test_numeric_dates_read_day_first_unless_impossible(self):
        import datetime
        self.assertEqual(checker_module.dates_on_page("04/10/2026")[0][0], datetime.date(2026, 10, 4))
        self.assertEqual(checker_module.dates_on_page("10/14/2026")[0][0], datetime.date(2026, 10, 14))
        self.assertEqual(checker_module.dates_on_page("31/02/2026"), [])
        self.assertEqual(checker_module.dates_on_page("31 February 2026"), [])

    def test_words_that_only_look_like_months_are_not_dates(self):
        for printed in ("Chapter 14, 2026", "Table 14 2026", "Marine 14, 2026", "หน้า 14 2569", "1 Committee 2026"):
            self.assertEqual(checker_module.dates_on_page(printed), [], printed)

    def test_the_same_day_raises_nothing_and_verifies_as_passed(self):
        rep = Report()
        checker_module._check_exam_date(rep, "14 October 2026", [0, 1],
                                        ["on Oct 14, 2026", "on 14/10/2026"], lambda i: f"หน้า {i + 1}")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_a_wrong_day_stays_red_and_quotes_what_was_printed(self):
        for printed, quoted in (("on Oct 15, 2026\nDean", "Oct 15, 2026"), ("on 15/10/2026\nDean", "15/10/2026"),
                                ("on October 15, 2026\nDean", "October 15, 2026")):
            rep = Report()
            checker_module._check_exam_date(rep, "14 October 2026", [0], [printed], lambda i: f"หน้า {i + 1}")
            self.assertEqual(len(rep.zones["RED"]), 1)
            self.assertIn(f'"{quoted}"', rep.zones["RED"][0]["found"])

    def test_the_late_fee_reads_thai_short_months_too(self):
        import datetime
        self.assertEqual(checker_module.parse_exam_date("14 ต.ค. 2569"), datetime.date(2026, 10, 14))

    def test_a_word_split_by_the_pdf_still_matches_by_text(self):
        """ควบคุมเชิงลบ — ไฟล์ตัดคำกลางชื่อเดือน แปลงเป็นวันไม่ได้ แต่เดิมผ่าน ต้องยังผ่าน"""
        self.assertTrue(checker_module.exam_date_on_page("14 October 2026", "on 14 Octo ber 2026"))


class MaiEkStoredAsAnApostrophe(unittest.TestCase):
    """ฟอนต์เก็บไม้เอกเป็น ’ (เล่มจริง 31 ต.ค. 2569) — แปลงเฉพาะตัวกว้างศูนย์ที่ตามหลังอักษรไทยบนบรรทัดเดียวกัน"""

    @staticmethod
    def _char(text, x0, x1, top=88.0):
        return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + 14, "fontname": "F", "size": 16}

    def _line(self, *chars):
        return checker_module._compose_thai_line(checker_module._thai_chars(list(chars)))

    def test_a_zero_width_apostrophe_after_thai_is_mai_ek(self):
        self.assertEqual(self._line(self._char("ท", 96.5, 103.9), self._char("ี", 104.4, 104.4),
                                    self._char("’", 104.2, 104.2), self._char("ม", 103.9, 110.9),
                                    self._char("ี", 111.4, 111.4)), "ที่มี")

    def test_the_mark_stays_with_its_own_letter_when_it_sits_near_the_next(self):
        self.assertEqual(self._line(self._char("ท", 310.9, 318.3), self._char("ั", 318.9, 318.9),
                                    self._char("’", 322.0, 322.0), self._char("ว", 318.3, 324.2)), "ทั่ว")

    def test_a_real_quote_after_thai_is_left_alone(self):
        self.assertEqual(self._line(self._char("ก", 10.0, 16.0), self._char("’", 16.0, 19.0)), "ก’")

    def test_a_zero_width_apostrophe_after_english_is_not_a_tone(self):
        line = self._line(self._char("d", 10.0, 16.0), self._char("’", 16.0, 16.0), self._char("t", 16.0, 20.0))
        self.assertNotIn("่", line)

    def test_a_zero_width_apostrophe_on_another_line_is_not_a_tone(self):
        chars = checker_module._thai_chars([self._char("ก", 10.0, 16.0, top=88.0),
                                            self._char("’", 10.0, 10.0, top=120.0)])
        self.assertEqual([c["text"] for c in chars], ["ก"])

    def test_other_zero_width_characters_are_still_dropped(self):
        for stray in ("9", ")"):
            self.assertEqual(self._line(self._char("ท", 10.0, 17.0), self._char("ี", 17.5, 17.5),
                                        self._char(stray, 17.2, 17.2)), "ที")


class TheTitleBlockStopsAtTheOtherLanguage(unittest.TestCase):
    """หน้าบทคัดย่อพิมพ์ชื่อเรื่องสองภาษาต่อกัน — ยกมาเฉพาะภาษาที่กำลังเทียบ ฟอนต์เพี้ยนเป็นส้ม ไม่ใช่แดง"""

    THAI = "การศึกษาปัจจัยที่มีผลต่อการดูแลสุขภาพทั่วไป"
    ENGLISH = "A STUDY OF FACTORS AFFECTING GENERAL HEALTH CARE"
    PAGE = "vi\nการศึกษาปัจจัยที่มีผลต่อ\nการดูแลสุขภาพทั่วไป\nA STUDY OF FACTORS AFFECTING\nGENERAL HEALTH CARE\nสมมติ นามสมมติ 6401234 ABCD/M"

    def test_stops_before_the_other_language(self):
        self.assertEqual(checker_module.norm(printed_title(self.PAGE, "", self.THAI)), checker_module.norm(self.THAI))

    def test_the_other_way_round(self):
        page = "iv\nA STUDY OF FACTORS AFFECTING\nGENERAL HEALTH CARE\nการศึกษาปัจจัยที่มีผลต่อ\nการดูแลสุขภาพทั่วไป\nJANE DOE 6401234 ABCD/M"
        self.assertEqual(checker_module.norm(printed_title(page, "", self.ENGLISH)), checker_module.norm(self.ENGLISH))

    def test_english_words_wrapped_inside_a_thai_title_are_kept(self):
        title = "การศึกษาผลกระทบของ COVID-19 INFECTION ต่อผู้ป่วย"
        page = "vi\nการศึกษาผลกระทบของ\nCOVID-19 INFECTION\nต่อผู้ป่วย\nTHE IMPACT OF INFECTION\nสมมติ นามสมมติ 6401234 ABCD/M"
        self.assertEqual(checker_module.norm(printed_title(page, "", title)), checker_module.norm(title))

    def test_without_a_title_every_line_is_still_collected(self):
        """ควบคุมเชิงลบ — ไม่รู้ชื่อเรื่อง ตัดสินไม่ได้ว่าบรรทัดไหนเป็นอีกภาษา"""
        self.assertIn("A STUDY", printed_title(self.PAGE))

    def test_a_tone_read_wrongly_stays_a_font_problem(self):
        broken = self.PAGE.replace("ที่", "ที").replace("ทั่ว", "ทัว")
        compared = checker_module.compare_reference_text(broken, self.THAI, "title")
        self.assertTrue(compared.get("marks_only"))
        kept = checker_module._title_as_printed(compared, broken, self.THAI)
        self.assertTrue(kept.get("marks_only"))
        rep = Report()
        rep.marks_unreliable = True
        rep.add("RED", "front_matter", "บทคัดย่อภาษาไทย (หน้า vi)",
                checker_module.title_mismatch_detail("ชื่อเรื่องภาษาไทยในรูปเล่ม ", kept, self.THAI),
                "x", "y", "FORM.APPROVED_MATCH")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(len(rep.zones["ORANGE"]), 1)

    def test_a_real_mismatch_stays_red(self):
        """ควบคุมเชิงลบ — ตัวอักษรต่างจริง ต้องเป็นแดง"""
        wrong = self.PAGE.replace("สุขภาพ", "การเงิน")
        compared = checker_module.compare_reference_text(wrong, self.THAI, "title")
        kept = checker_module._title_as_printed(compared, wrong, self.THAI)
        self.assertFalse(kept.get("marks_only"))
        rep = Report()
        rep.marks_unreliable = True
        rep.add("RED", "front_matter", "บทคัดย่อภาษาไทย (หน้า vi)",
                checker_module.title_mismatch_detail("ชื่อเรื่องภาษาไทยในรูปเล่ม ", kept, self.THAI),
                "x", "y", "FORM.APPROVED_MATCH")
        self.assertEqual(len(rep.zones["RED"]), 1)


class ACandidateInTheRightColumnIsNotACommittee(unittest.TestCase):
    """นักศึกษาอยู่ช่องขวาบน (เล่มจริง 31 ต.ค. 2569) — ป้าย Candidate / ผู้วิจัย ไม่นับเป็นกรรมการ ทั้งซ้ายและขวา"""

    class _Page:
        height, width = 842, 595
        chars = []

        def __init__(self, words):
            self.words = words

        def extract_words(self, **_kwargs):
            return self.words

    LEFT, RIGHT = 60, 320

    def _line(self, top, left="", right=""):
        words = [{"text": tok, "top": top, "x0": self.LEFT + k * 40} for k, tok in enumerate(left.split())]
        return words + [{"text": tok, "top": top, "x0": self.RIGHT + k * 40} for k, tok in enumerate(right.split())]

    def _read(self, label):
        rows = []
        cells = (("Academic rank First Name Last name,", "Somchai Example", "", label),
                 ("", "Assoc. Prof. Anan One,", "", "Ph.D. (Example Studies)"),
                 ("", "Assoc. Prof. Boon Two,", "", "Ph.D. (Example Two)"))
        top = 100
        for left_name, right_name, left_below, right_below in cells:
            rows += self._line(top, "………………", "………………")
            rows += self._line(top + 30, left_name, right_name)
            rows += self._line(top + 43, left_below, right_below)
            top += 80
        rows += self._line(top, "………………", "………………")
        rows += self._line(top + 30, "Prof. Dean Four,", "Prof. Head Five,")
        rows += self._line(top + 43, "Dean", "Program Director")
        return signature_committee_slots(self._Page(rows))

    def test_the_student_is_not_counted_on_either_label(self):
        for label in ("Candidate", "ผู้วิจัย"):
            with self.subTest(label=label):
                members, quals, _bottom, _raw = self._read(label)
                names = checker_module.committee_name_list(members)
                self.assertEqual(names, ["Anan One", "Boon Two"])
                self.assertEqual(quals[1], "")

    def test_a_right_column_member_with_no_label_is_still_counted(self):
        """ควบคุมเชิงลบ — ช่องขวาบนที่ไม่มีป้ายคือกรรมการตามปกติ"""
        members, _quals, _bottom, _raw = self._read("Ph.D. (Example One)")
        self.assertIn("Somchai Example", checker_module.committee_name_list(members))


class TheCoverDegreeStopsBeforeTheTemplateLines(unittest.TestCase):
    """ชื่อปริญญาบนปกยกบรรทัดบัณฑิตวิทยาลัยและมหาวิทยาลัยมาด้วย (เล่มจริง 31 ต.ค. 2569)"""

    def test_english_placeholder(self):
        page = "A THESIS TITLE\nJANE DOE\nDEGREE NAME (FIELD OF STUDY)\nFACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\n2026"
        self.assertEqual(closest_degree_line(page, "MASTER OF SCIENCE (BIOSTATISTICS)"), "DEGREE NAME (FIELD OF STUDY)")

    def test_english_wrong_degree(self):
        page = "A THESIS TITLE\nJANE DOE\nMASTER OF ARTS (HISTORY)\nFACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\n2026"
        self.assertEqual(closest_degree_line(page, "MASTER OF SCIENCE (BIOSTATISTICS)"), "MASTER OF ARTS (HISTORY)")

    def test_thai_template_lines(self):
        page = "ชื่อเรื่องสมมติ\nสมมติ นามสมมติ\nศิลปศาสตรมหาบัณฑิต (ประวัติศาสตร์)\nบัณฑิตวิทยาลัย\nมหาวิทยาลัยมหิดล\n2569"
        self.assertEqual(closest_degree_line(page, "วิทยาศาสตรมหาบัณฑิต (ชีวสถิติ)"), "ศิลปศาสตรมหาบัณฑิต (ประวัติศาสตร์)")

    def test_a_degree_wrapped_on_two_lines_is_still_joined(self):
        """ควบคุมเชิงลบ — ชื่อปริญญาที่ตัดขึ้นบรรทัดยังต่อกันเหมือนเดิม"""
        page = "A THESIS TITLE\nMASTER OF SCIENCE\n(INFORMATION TECHNOLOGY MANAGEMENT)\nFACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY"
        self.assertEqual(closest_degree_line(page, "MASTER OF SCIENCE (INFORMATION TECHNOLOGY MANAGEMENT)"),
                         "MASTER OF SCIENCE (INFORMATION TECHNOLOGY MANAGEMENT)")


class TheOtherLanguageTitleIsNotQuoted(unittest.TestCase):
    """ข้อมีชื่อเรื่องอีกภาษา ใช้ถ้อยคำเจ้าของ ไม่ยกชื่อเรื่อง — เดิมตัดที่ 160 ตัวอักษร ข้อความขาดท้าย"""

    def test_every_spot_of_the_rule_drops_the_quote(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn("printed_other[:160]", source)
        self.assertNotIn("printed_wrong[:160]", source)
        self.assertIn('f"หน้านี้มีชื่อเรื่อง{other_word}อยู่ด้วย"', source)
        self.assertIn('f"หน้านี้มีชื่อเรื่อง{wrong_word}อยู่ด้วย"', source)

    def test_the_english_is_complete(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (("หน้านี้มีชื่อเรื่องภาษาอังกฤษอยู่ด้วย", "This page also carries the English title"),
                              ("หน้านี้มีชื่อเรื่องภาษาไทยอยู่ด้วย", "This page also carries the Thai title"),
                              ("ไม่พบชื่อเรื่องที่ตรงกับข้อมูลในระบบบนหน้านี้",
                               "No title matching the approved record was found on this page"),
                              ("ไม่พบชื่อเรื่องภาษาไทยที่ตรงกับข้อมูลในระบบบนหน้านี้",
                               "No Thai title matching the approved record was found on this page"),
                              ("ไม่พบชื่อเรื่องภาษาอังกฤษที่ตรงกับข้อมูลในระบบบนหน้านี้",
                               "No English title matching the approved record was found on this page")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)


class TheEditTopicLineGoesOnceOnTheFirstRealTitleMismatch(unittest.TestCase):
    """บรรทัด "หากประสงค์ ... edit topic" ครั้งเดียว ต่อจากชื่อเรื่องที่ถูกต้องของข้อชื่อเรื่องข้อแรกที่ชื่อในเล่มไม่ตรง (3 พ.ย. 2569)"""

    TITLE = "NEW TOOLS OF Plasmodium AND Anopheles: A FIELD STUDY"
    LINE = checker_module.TITLE_EDIT_TOPIC_LINE

    def _add(self, rep, zone, where, compared):
        rep.add(zone, "front_matter", where,
                checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.TITLE),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.TITLE}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ",
                "FORM.APPROVED_MATCH")

    WRONG = {"status": "typo", "actual": "NEW TOOLS FOR PLASMODIUM AND ANOPHELES: A FIELD STUDY", "score": 0.9}
    MISSING = {"status": "mismatch", "actual": "Fac. of Grad. Studies", "score": 0.1}

    def test_the_wording_is_the_owners(self):
        self.assertEqual(self.LINE, 'หากประสงค์ใช้ชื่อหัวข้อตามในรูปเล่ม ให้ดำเนินการอัปเดตชื่อหัวข้อปัจจุบันในระบบให้ถูกต้อง '
                                    'โดยการกด "edit topic" ในระบบ e-Thesis submission')

    def test_once_after_the_first_title_item(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.WRONG)
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.WRONG)
        lines = checker_module.plain_summary(checker_module.check_result(rep)).splitlines()
        self.assertEqual(sum(self.LINE in line for line in lines), 1)
        # 6 พ.ย. 2569: ย่อหน้าแยกท้ายรายการ ไม่ผูกกับข้อชื่อเรื่องข้อใด
        at = next(k for k, line in enumerate(lines) if self.LINE in line)
        self.assertEqual(lines[at], self.LINE)
        self.assertEqual(lines[at - 1], "")
        self.assertTrue(any(line.startswith("2. ") for line in lines[:at]))

    def test_a_not_found_item_is_skipped(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.MISSING)
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.WRONG)
        lines = checker_module.plain_summary(checker_module.check_result(rep)).splitlines()
        at = next(k for k, line in enumerate(lines) if self.LINE in line)
        self.assertTrue(any(line.startswith("2. ") for line in lines[:at]))
        self.assertFalse(any(line.startswith("2. ") for line in lines[at:]))

    def test_only_not_found_items_have_no_line(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.MISSING)
        self.assertNotIn(self.LINE, checker_module.plain_summary(checker_module.check_result(rep)))

    def test_an_item_awaiting_confirmation_has_no_line_until_failed(self):
        rep = Report()
        rep.marks_unreliable = True
        marks = {"status": "typo", "actual": "การศึกษาผลของแสงทีมีต่อพืช", "score": 0.97, "marks_only": True}
        rep.add("RED", "front_matter", "หน้าปก",
                checker_module.title_mismatch_detail("ชื่อเรื่อง", marks, "การศึกษาผลของแสงที่มีต่อพืช"),
                'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "การศึกษาผลของแสงที่มีต่อพืช"', "x", "FORM.APPROVED_MATCH")
        self.assertEqual(len(rep.zones["ORANGE"]), 1)
        result = checker_module.check_result(rep)
        self.assertNotIn(self.LINE, checker_module.plain_summary(result))
        self.assertIn(self.LINE, checker_module.plain_summary(result, failed=["ORANGE:0"]))

    def test_the_sheet_gets_it_too(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.WRONG)
        self.assertIn(self.LINE, checker_module.sheet_row(checker_module.check_result(rep))["details"])

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(self.LINE, pairs),
                         'If you wish to use the title as printed in your document, please update the current title '
                         'in the system by clicking "edit topic" in the e-Thesis submission system.')
        self.assertEqual(i18n.tr_en('ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ ต้องแก้ "FOR" เป็น "OF" และ "PLASMODIUM" '
                                    'เป็น "Plasmodium"', pairs),
                         'Title does not match the approved record: change "FOR" to "OF" and "PLASMODIUM" to "Plasmodium"')


class TheTemplateQuoteStartsAtItsOwnLine(unittest.TestCase):
    """ข้อความ template ใต้ชื่อหัวข้อ ต้องไม่มีท้ายชื่อเรื่องปน — เล่มจริง 3 พ.ย. 2569 ได้ "ILLANCE was submitted ..." """

    DEGREE = "Master of Science (Tropical Medicine)"

    def _page(self, sentence):
        return "\n".join(("i", "Thesis", "entitled", "A NEW STUDY OF MOSQUITO VECTOR", "SURVEILLANCE IN THE FIELD",
                          sentence, f"for the {self.DEGREE}" if sentence.endswith("University") else self.DEGREE,
                          "on 14 October 2026", "Thesis Advisory Committee"))

    def _found(self, page):
        rep = Report()
        checker_module._report_signature_template(rep, "หน้าลงนาม 1 (หน้า i)", page, SIGNATURE_TEMPLATE_EN,
                                                  self.DEGREE, False)
        return [issue["found"] for issue in rep.zones["RED"]]

    def test_a_missing_degree_of_is_quoted_without_the_title(self):
        page = self._page("was submitted to the Faculty of Graduate Studies, Mahidol University")
        self.assertEqual(self._found(page), [
            'ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "was submitted to the Faculty of Graduate Studies, '
            'Mahidol University for the" ขาด "degree of"'])

    def test_a_correct_sentence_is_quiet(self):
        """ควบคุมเชิงลบ"""
        page = self._page("was submitted to the Faculty of Graduate Studies, Mahidol University").replace(
            "for the Master", "for the degree of Master")
        self.assertEqual(self._found(page), [])

    def test_a_misspelt_word_is_still_red(self):
        page = self._page("was submited to the Faculty of Graduate Studies, Mahidol University").replace(
            "for the Master", "for the degree of Master")
        found = self._found(page)
        self.assertEqual(len(found), 1)
        self.assertNotIn("FIELD", found[0])
        self.assertIn('"submited" ต้องเป็น "submitted"', found[0])

    def test_the_line_start_run_comes_from_the_page_lines(self):
        zone = checker_module.signature_template_zone(
            self._page("was submitted to the Faculty of Graduate Studies, Mahidol University"), self.DEGREE)
        self.assertEqual(checker_module.signature_template_run(
            self._page("was submitted to the Faculty of Graduate Studies, Mahidol University"), zone, SIGNATURE_TEMPLATE_EN),
            "was submitted to the Faculty of Graduate Studies, Mahidol University for the")


class LinesAreGroupedByBaseline(unittest.TestCase):
    """จัดบรรทัดด้วยเส้นฐาน ไม่ใช่ขอบบน (เล่มจริง 5 พ.ย. 2569) — ตัวเลขฟอนต์ย่อยอีกชุดขอบบนสูงกว่า 4-6 pt แต่เส้นฐานเท่ากัน"""

    H = 842.0

    def _char(self, text, x0, baseline, top, size=18.0, width=7.0, upright=True, matrix=True):
        char = {"text": text, "x0": x0, "x1": x0 + width, "top": top, "bottom": top + size,
                "size": size, "fontname": "F", "upright": upright, "y0": self.H - (top + size)}
        if matrix:
            char["matrix"] = (size, 0.0, 0.0, size, x0, self.H - baseline)
        return char

    def _texts(self, chars):
        return ["".join(c["text"] for c in sorted(line, key=lambda c: c["x0"]))
                for line in checker_module._group_into_lines(chars)]

    def test_a_digit_with_a_higher_top_stays_on_its_line(self):
        chars = [self._char("A", 280.0, 87.7, 78.0), self._char("B", 288.0, 87.7, 78.0),
                 self._char("1", 308.0, 87.7, 72.5)]
        self.assertEqual(self._texts(chars), ["AB1"])

    def test_a_comma_with_a_lower_top_stays_on_its_line(self):
        chars = [self._char("N", 70.0, 238.6, 229.3, 16), self._char(",", 88.0, 238.6, 225.3, 16),
                 self._char("M", 94.0, 238.6, 229.3, 16)]
        self.assertEqual(self._texts(chars), ["N,M"])

    def test_two_real_lines_close_together_are_not_merged(self):
        """ระยะบรรทัดจริง 16 pt ราว 20 pt · ฟอนต์ 12 pt ราว 13 pt — ต้องยังเป็นสองบรรทัด"""
        for gap, size in ((20.1, 16), (13.0, 12), (12.0, 11)):
            with self.subTest(gap=gap):
                chars = [self._char("A", 70.0, 218.5, 209.3, size), self._char("B", 70.0, 218.5 + gap, 209.3 + gap, size)]
                self.assertEqual(self._texts(chars), ["A", "B"])

    def test_lines_whose_tops_overlap_are_still_split_by_their_baselines(self):
        """ขอบบนของบรรทัดล่างสูงกว่าบรรทัดบนได้ เมื่อฟอนต์ต่างกัน — ตัดสินด้วยเส้นฐาน"""
        chars = [self._char("A", 70.0, 218.5, 209.3, 16), self._char("2", 70.0, 238.6, 207.0, 16)]
        self.assertEqual(self._texts(chars), ["A", "2"])

    def test_without_a_matrix_the_top_is_used(self):
        """ควบคุมเชิงลบ — ข้อมูลที่ไม่มี matrix ใช้ขอบบนเหมือนเดิม"""
        chars = [self._char("A", 280.0, 87.7, 78.0, matrix=False), self._char("1", 308.0, 87.7, 72.5, matrix=False)]
        self.assertEqual(self._texts(chars), ["1", "A"])

    def test_a_rotated_character_uses_its_top(self):
        char = self._char("1", 308.0, 87.7, 72.5, upright=False)
        self.assertEqual(checker_module._char_line_y(char), 72.5)
        self.assertAlmostEqual(checker_module._char_line_y(self._char("1", 308.0, 87.7, 72.5)), 87.7)

    def test_a_subscript_still_joins_its_line(self):
        chars = [self._char("C", 10.0, 100.0, 86.0, 14), self._char("O", 18.0, 100.0, 86.0, 14),
                 self._char("2", 26.0, 103.0, 94.0, 9)]
        self.assertEqual(self._texts(chars), ["CO2"])

    def test_the_page_text_keeps_the_chapter_number_with_its_heading(self):
        class Page:
            chars = [self._char("บ", 280.4, 87.7, 78.0, width=8), self._char("ท", 288.4, 87.7, 78.0, width=8),
                     self._char("ท", 296.3, 87.7, 78.0, width=8), self._char("ี", 304.2, 87.7, 78.0, width=0),
                     self._char("่", 304.2, 87.7, 78.0, width=0), self._char("1", 308.4, 87.7, 72.5, width=4)]
        self.assertEqual(checker_module._page_text(Page()), "บทที่ 1")


class APageNumberUnderAStrayMarkIsStillRead(unittest.TestCase):
    """สัญลักษณ์จิ๋วที่แยกเป็นบรรทัดของตัวเองต้องไม่บังเลขหน้า (เล่มจริง 5 พ.ย. 2569 หลังจัดบรรทัดตามเส้นฐาน)"""

    def test_a_mark_line_above_the_number(self):
        for mark in ("`", "´", "'", ".", "—"):
            self.assertEqual(checker_module._extract_page_label(f"{mark}\n11\nCHAPTER II\nBody text"), "11", mark)

    def test_a_mark_line_below_the_number(self):
        self.assertEqual(checker_module._extract_page_label("Body text\nMore text\n45\n`"), "45")

    def test_a_real_first_line_still_wins(self):
        """ควบคุมเชิงลบ — บรรทัดแรกที่เป็นข้อความจริงไม่ถูกข้าม"""
        self.assertEqual(checker_module._extract_page_label("Introduction\nBody text\n7"), "7")
        self.assertEqual(checker_module._extract_page_label("Introduction\nBody text"), "")


class UnmappedGlyphsAreNotBookText(unittest.TestCase):
    """รหัส (cid:N) ไม่ใช่ข้อความในเล่ม (เล่มจริง 5 พ.ย. 2569 ได้แดงผิด 2 ข้อจาก "COMMITTEE:(cid:3)WANG ...")"""

    @staticmethod
    def _chars(*specs, top=100.0):
        out, x = [], 10.0
        for text, width in specs:
            out.append({"text": text, "x0": x, "x1": x + width, "top": top, "bottom": top + 12, "size": 12, "fontname": "F"})
            x += width
        return out

    def _line(self, *specs):
        return checker_module._compose_thai_line(checker_module._thai_chars(self._chars(*specs)))

    def test_a_code_between_words_is_a_space(self):
        self.assertEqual(self._line(("E", 7), (":", 3), ("(cid:3)", 3), ("W", 11), ("A", 8)), "E: WA")

    def test_a_code_inside_a_word_stays_unreadable(self):
        self.assertEqual(self._line(("e", 5), ("(cid:177)", 6), ("v", 6)), "e�v")

    def test_a_long_run_of_the_same_code_is_a_dotted_line(self):
        line = self._line(*[("(cid:171)", 4)] * 30)
        self.assertEqual(line, "…" * 30)
        self.assertTrue(checker_module._sig_is_dotted(line))

    def test_a_run_of_different_codes_is_not_a_dotted_line(self):
        line = self._line(("(cid:68)", 6), ("(cid:81)", 6), ("(cid:72)", 6), ("(cid:79)", 6))
        self.assertNotIn("…", line)
        self.assertFalse(checker_module._sig_is_dotted("(cid:68)(cid:81)(cid:72)(cid:79)"))

    def test_raw_word_text_of_a_dotted_line_is_dotted(self):
        self.assertTrue(checker_module._sig_is_dotted("(cid:171)" * 12))
        self.assertFalse(checker_module._sig_is_dotted("(cid:171)" * 3))

    def test_no_code_text_ever_reaches_the_page(self):
        line = self._line(("C", 7), ("(cid:3)", 3), ("(", 3), ("x", 5), (")", 3))
        self.assertNotIn("cid", line)

    def test_a_short_run_split_across_lines_is_not_joined(self):
        chars = self._chars(*[("(cid:171)", 4)] * 2, top=100.0) + self._chars(*[("(cid:171)", 4)] * 2, top=130.0)
        self.assertNotIn("…", "".join(c["text"] for c in checker_module._readable_cid_glyphs(chars)))

    def test_the_font_is_still_counted_as_damaged(self):
        """ข้อความทั้งหน้าไม่มีรหัสแล้ว ต้องนับจากตัวอักษรของหน้าแทน"""
        class Page:
            chars = self._chars(("ก", 7), ("(cid:3)", 3), ("(cid:171)", 4))
        self.assertEqual(checker_module.font_damage_score(Page(), ""), 2)
        self.assertEqual(checker_module.font_damage_score(Page(), "(cid:3)(cid:171)"), 2)

    def test_an_unreadable_quote_is_orange(self):
        rep = Report()
        rep.add("RED", "front_matter", "หน้าปก", 'ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ: "A STUDY OF ��"', "x", "y",
                "FORM.APPROVED_MATCH")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["ORANGE"][0]["rule_id"], "FORM.FONT_UNREADABLE")
        self.assertEqual(rep.zones["ORANGE"][0]["fix"], checker_module.GLYPH_UNREADABLE_FIX)

    def test_a_readable_quote_stays_red(self):
        """ควบคุมเชิงลบ"""
        rep = Report()
        rep.add("RED", "front_matter", "หน้าปก", 'ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ: "A STUDY OF X"', "x", "y",
                "FORM.APPROVED_MATCH")
        self.assertEqual(len(rep.zones["RED"]), 1)

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(checker_module.GLYPH_UNREADABLE_FIX, pairs),
                         "Some characters in this file cannot be read (shown as �). Open this page and check it by eye; "
                         "if it is printed correctly, mark it as passed")


class RunningHeadWithoutASpaceBeforeTheSlash(unittest.TestCase):
    """"Thesis/ iv" (เล่มจริง 5 พ.ย. 2569) — มีช่องว่างข้างใดข้างหนึ่งของ "/" ก็อ่านได้"""

    def test_a_space_after_the_slash_only(self):
        self.assertEqual(checker_module._extract_page_label("Fac. of Grad. Studies, Test Univ. Thesis/ iv\nBody"), "iv")
        self.assertEqual(checker_module._extract_page_label("Test Univ. Thesis /12\nBody"), "12")

    def test_no_space_on_either_side_is_not_a_label(self):
        for line in ("Fuel use was 12 km/l", "Diabetes Type/II", "Data on CD/DVD", "The ratio was 3/ 10"):
            self.assertEqual(checker_module._extract_page_label(f"{line}\nMore text\n45"), "45", line)

    def test_the_head_is_removed_before_comparing(self):
        self.assertEqual(checker_module._without_running_head("Test Univ. Thesis/ iv\nA TITLE"), "A TITLE")


class LineEndHyphensInATitle(unittest.TestCase):
    """ชื่อเรื่องที่ตัดคำด้วยขีดท้ายบรรทัด (เล่มจริง 5 พ.ย. 2569)"""

    TITLE = "A STUDY OF AN IMU-BASED INTERACTIVE SYSTEM FOR UPPER-LIMB REHABILITATION"

    def test_a_split_word_is_joined(self):
        page = "A STUDY OF AN IMU-BASED IN-\nTERACTIVE SYSTEM FOR UPPER-LIMB REHABIL-\nITATION\nJANE DOE"
        self.assertEqual(checker_module.compare_reference_text(page, self.TITLE, "title")["status"], "exact")

    def test_an_approved_hyphen_at_the_line_end_is_kept(self):
        page = "A STUDY OF AN IMU-\nBASED INTERACTIVE SYSTEM FOR UPPER-\nLIMB REHABILITATION\nJANE DOE"
        self.assertEqual(checker_module.compare_reference_text(page, self.TITLE, "title")["status"], "exact")

    def test_a_hyphen_mid_line_is_not_dropped(self):
        """ควบคุมเชิงลบ — ขีดกลางบรรทัดที่ไม่มีในข้อมูลอนุมัติยังผิด"""
        page = "A STUDY OF AN IMU-BASED INTER-ACTIVE SYSTEM FOR UPPER-LIMB REHABILITATION\nJANE DOE"
        self.assertNotEqual(checker_module.compare_reference_text(page, self.TITLE, "title")["status"], "exact")

    def test_a_wrong_word_is_still_wrong(self):
        page = "A STUDY OF AN IMU-BASED IN-\nTERACTION SYSTEM FOR UPPER-LIMB REHABILITATION\nJANE DOE"
        self.assertNotEqual(checker_module.compare_reference_text(page, self.TITLE, "title")["status"], "exact")

    def test_the_helper(self):
        self.assertEqual(checker_module.join_line_end_hyphens("IN-\nTERACTIVE UPPER-\nLIMB", self.TITLE),
                         "INTERACTIVE UPPER-LIMB")


class TheHeaderBandFollowsTheTopLine(unittest.TestCase):
    """หัวกระดาษที่อยู่ต่ำกว่า 8% ของหน้า (เล่มจริง 5 พ.ย. 2569 อยู่ราว 8.5%)"""

    H = 842.0

    @staticmethod
    def _w(text, top, height=10.0):
        return {"text": text, "top": top, "bottom": top + height, "x0": 70.0}

    def _tokens(self, words):
        class Page:
            height = self.H
        return checker_module.header_tokens(Page(), words=words)

    def test_a_small_separated_top_line_is_the_header(self):
        words = [self._w("Univ.", 71.9), self._w("/v", 71.9), self._w("Body", 107.6, 12), self._w("text", 127.6, 12)]
        self.assertEqual(self._tokens(words), ["Univ.", "/v"])

    def test_the_first_body_line_is_not_a_header(self):
        """บรรทัดแรกของเนื้อความห่างบรรทัดถัดไปตามระยะบรรทัดปกติ"""
        words = [self._w("Body", 72.0, 12), self._w("next", 92.0, 12), self._w("more", 112.0, 12)]
        self.assertEqual(self._tokens(words), [])

    def test_a_big_chapter_heading_is_not_a_header(self):
        words = [self._w("CHAPTER", 75.0, 18), self._w("1", 75.0, 18), self._w("Body", 130.0, 12), self._w("x", 150.0, 12)]
        self.assertEqual(self._tokens(words), [])

    def test_a_line_below_the_margin_limit_is_not_a_header(self):
        words = [self._w("Univ.", 100.0), self._w("Body", 140.0, 12), self._w("x", 160.0, 12)]
        self.assertEqual(self._tokens(words), [])

    def test_the_old_band_still_counts(self):
        """ควบคุมเชิงลบ — คำในแถบ 8% เดิมยังเป็นหัวกระดาษ"""
        words = [self._w("iv", 40.0), self._w("Body", 107.6, 12), self._w("x", 127.6, 12)]
        self.assertEqual(self._tokens(words), ["iv"])

    def test_a_landscape_page(self):
        class Page:
            height = 595.0
        words = [self._w("Univ.", 50.0), self._w("/12", 50.0), self._w("Table", 80.0, 12), self._w("x", 100.0, 12)]
        self.assertEqual(checker_module.header_tokens(Page(), words=words), ["Univ.", "/12"])


class TheFrontMatterHeaderWording(unittest.TestCase):
    """ถ้อยคำเจ้าของ (5 พ.ย. 2569) "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมันเท่านั้น" — ยังส้ม"""

    def test_the_rule_uses_the_owners_wording(self):
        source = inspect.getsource(checker_module.run_check)
        for text in ("ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมันเท่านั้น",
                     "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นพยัญชนะไทย (ก ข ค) เท่านั้น",
                     "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมัน หรือพยัญชนะไทย (ก ข ค) เท่านั้น"):
            self.assertIn(text, source)
        self.assertIn('rep.add("ORANGE", part, location,', source)

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมันเท่านั้น", pairs),
                         "Every page in the front matter must show only the page number in Roman numerals")
        for thai in ("ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นพยัญชนะไทย (ก ข ค) เท่านั้น",
                     "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมัน หรือพยัญชนะไทย (ก ข ค) เท่านั้น"):
            self.assertFalse(i18n.translation_problems(thai, i18n.tr_en(thai, pairs)), thai)


class AWrongPrintedStudentId(unittest.TestCase):
    """รหัสที่พิมพ์ไว้แต่ไม่ตรง (เจ้าของ 5 พ.ย. 2569): "รหัสนักศึกษาผิด ไม่ตรงกันกับในระบบ ให้แก้เป็น..." """

    def test_a_spaced_id_is_still_a_printed_id(self):
        self.assertEqual(checker_module._closest_student_id("JANE DOE 123 45678 90 ABCD/M", "6401234 ABCD/M"),
                         "123 45678 90 ABCD/M")

    def test_a_normal_wrong_id_is_found(self):
        self.assertEqual(checker_module._closest_student_id("JANE DOE 6401239 ABCD/M", "6401234 ABCD/M"),
                         "6401239 ABCD/M")

    def test_no_id_at_all(self):
        self.assertEqual(checker_module._closest_student_id("JANE DOE\nM.Sc. (BIOLOGY)", "6401234 ABCD/M"), "")
        self.assertEqual(checker_module._closest_student_id("Table 12 34 rows / 5", "6401234 ABCD/M"), "")

    def test_the_wording(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('"รหัสนักศึกษาผิด ไม่ตรงกันกับในระบบ"', source)
        self.assertIn("f'ให้แก้เป็น \"{student_id}\"'", source)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("รหัสนักศึกษาผิด ไม่ตรงกันกับในระบบ", pairs),
                         "The student ID is incorrect and does not match the system record")
        self.assertEqual(i18n.tr_en('ให้แก้เป็น "6401234 ABCD/M"', pairs), 'Change it to "6401234 ABCD/M"')


class Book4SummaryTitleAndEditTopic(unittest.TestCase):
    """เจ้าของ 6 พ.ย. 2569: ข้อชื่อเรื่องสองบรรทัด · edit topic เป็นย่อหน้าแยกเหนือข้อความค่าปรับ
    11 พ.ย. 2569: ผิดจุดเดียวบอกจุดที่ต้องแก้ต่อท้ายบรรทัดแรก ("ไม่เห็นการแจ้งว่าผิดตรงไหนเลย") · ผิดหลายจุดใช้แบบเดิม"""

    ONE_POINT = {"status": "typo", "actual": "NEW TOOLS FOR Plasmodium AND Anopheles: A FIELD STUDY", "score": 0.95}

    TITLE = "NEW TOOLS OF Plasmodium AND Anopheles: A FIELD STUDY"
    WRONG = {"status": "typo", "actual": "NEW TOOLS FOR PLASMODIUM AND ANOPHELES: A FIELD STUDY", "score": 0.9}
    MISSING = {"status": "mismatch", "actual": "Fac. of Grad. Studies", "score": 0.1}

    def _add(self, rep, zone, where, compared):
        rep.add(zone, "front_matter", where, checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.TITLE),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.TITLE}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")

    def test_one_wrong_point_is_named_on_the_first_line(self):
        rep = Report()
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.ONE_POINT)
        text = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('   ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "FOR" เป็น "OF"\n'
                      f'   ต้องแก้ไขเป็น: "{self.TITLE}"', text)
        self.assertNotIn("ชื่อเรื่องที่ถูกต้อง", text)
        self.assertNotIn(f'"{self.ONE_POINT["actual"]}"', text)      # ไม่ยกชื่อเรื่องเต็มที่ผิดกลับมา

    def test_several_wrong_points_keep_the_plain_two_lines(self):
        """เจ้าของ 11 พ.ย. 2569: "ถ้ามันผิดหลายจุดในชื่อเรื่องก็ไม่ต้องบอก ใช้แบบเดิม" — มากกว่า 2 จุด"""
        rep = Report()
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.WRONG)
        self.assertGreater(len(rep.zones["RED"][0]["fix_steps"]), checker_module.TITLE_FIX_POINTS_MAX)
        text = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn(f'   ชื่อเรื่องไม่ตรงกันกับในระบบ\n   ต้องแก้ไขเป็น: "{self.TITLE}"', text)
        self.assertNotIn('"FOR"', text)

    def test_a_title_that_cannot_be_pointed_at_is_the_lead_alone(self):
        """ควบคุมเชิงลบ — ไม่มีจุดให้ชี้ บรรทัดแรกไม่มีท่อน "ต้อง..." ห้อยท้าย"""
        issue = {"title_differs": True, "title_lead": "x"}
        self.assertEqual(checker_module._title_summary_lines(issue, [], "ก ข"),
                         ["ชื่อเรื่องไม่ตรงกันกับในระบบ", 'ต้องแก้ไขเป็น: "ก ข"'])
        self.assertEqual(checker_module._title_summary_lines(issue, ['ให้แก้ "ก" เป็น "ข"'], "ข ค")[0],
                         'ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "ก" เป็น "ข"')
        # ไม่เกิน 2 จุดบอก (เจ้าของ "ตามที่แนะนำ" 11 พ.ย. 2569) · 3 จุดไม่บอก
        self.assertEqual(checker_module._title_summary_lines(issue, ['ให้แก้ "ก" เป็น "ข"', 'ให้ลบ "ง" ออก'], "ข ค")[0],
                         'ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "ก" เป็น "ข" และลบ "ง" ออก')
        self.assertEqual(checker_module._title_summary_lines(issue, ['ให้แก้ "ก" เป็น "ข"', 'ให้แก้ "ค" เป็น "ง"'], "ข ง")[0],
                         'ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "ก" เป็น "ข" และ "ค" เป็น "ง"')
        self.assertEqual(checker_module._title_summary_lines(
            issue, ['ให้แก้ "ก" เป็น "ข"', 'ให้แก้ "ค" เป็น "ง"', 'ให้ลบ "จ" ออก'], "ข ง")[0],
            "ชื่อเรื่องไม่ตรงกันกับในระบบ")

    def test_the_card_still_shows_the_fix_points(self):
        rep = Report()
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.WRONG)
        self.assertIn('"FOR" ต้องเป็น "OF"', rep.zones["RED"][0]["found"])

    def test_a_not_found_title_keeps_the_old_lines_and_no_edit_topic(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.MISSING)
        text = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn(f'ชื่อเรื่องที่ถูกต้อง: "{self.TITLE}"', text)
        self.assertNotIn(checker_module.TITLE_EDIT_TOPIC_LINE, text)

    def test_edit_topic_is_one_paragraph_above_the_closing_text(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.WRONG)
        self._add(rep, "RED", "หน้าลงนาม 1 (หน้า i)", self.WRONG)
        text = checker_module.plain_summary(checker_module.check_result(rep), requirements=True)
        self.assertEqual(text.count(checker_module.TITLE_EDIT_TOPIC_LINE), 1)
        self.assertIn("\n\n" + checker_module.TITLE_EDIT_TOPIC_LINE + "\n\n" + checker_module.REQUIREMENTS_TEXT, text)

    def test_edit_topic_without_closing_text_ends_the_list(self):
        rep = Report()
        self._add(rep, "RED", "หน้าปก", self.WRONG)
        text = checker_module.plain_summary(checker_module.check_result(rep), with_closing=False)
        self.assertTrue(text.endswith("\n\n" + checker_module.TITLE_EDIT_TOPIC_LINE))

    def test_a_pending_title_gets_edit_topic_only_when_failed(self):
        rep = Report()
        rep.marks_unreliable = True
        marks = {"status": "typo", "actual": "การศึกษาผลของแสงทีมีต่อพืช", "score": 0.97, "marks_only": True}
        rep.add("RED", "front_matter", "หน้าปก",
                checker_module.title_mismatch_detail("ชื่อเรื่อง", marks, "การศึกษาผลของแสงที่มีต่อพืช"),
                'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "การศึกษาผลของแสงที่มีต่อพืช"', "x", "FORM.APPROVED_MATCH")
        result = checker_module.check_result(rep)
        self.assertNotIn(checker_module.TITLE_EDIT_TOPIC_LINE, checker_module.plain_summary(result))
        self.assertIn(checker_module.TITLE_EDIT_TOPIC_LINE, checker_module.plain_summary(result, failed=["ORANGE:0"]))

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("ชื่อเรื่องไม่ตรงกันกับในระบบ", pairs), "The title does not match the system record")
        self.assertEqual(i18n.tr_en('ต้องแก้ไขเป็น: "ก ข"', pairs), 'Change it to: "ก ข"')
        self.assertEqual(i18n.tr_en('ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "FOR" เป็น "OF" และ "A" เป็น "B"', pairs),
                         'The title does not match the system record: change "FOR" to "OF" and "A" to "B"')
        # เล่มที่ 5 (11 พ.ย. 2569): แก้ + ลบ
        line = ('ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "PARTICIPATION" เป็น "PARTICIPATORY" '
                'และลบ "FOR" ที่อยู่หลัง "CARING" ออก')
        self.assertEqual(i18n.tr_en(line, pairs),
                         'The title does not match the system record: change "PARTICIPATION" to "PARTICIPATORY" '
                         'and delete "FOR" that follows "CARING"')


class UnnumberedSheetsAsRanges(unittest.TestCase):
    """แผ่นที่ไม่มีเลขหน้าบอกเป็นช่วง (เจ้าของ 6 พ.ย. 2569: เดิม "6, 7, 8, 9 และ 10 ... และอีก 3 หน้า" หาไม่เจอ)"""

    def test_contiguous_sheets_are_one_range(self):
        self.assertEqual(checker_module._sheet_list(list(range(5, 13))), ("6–13", ""))

    def test_mixed_ranges_and_single_sheets(self):
        self.assertEqual(checker_module._sheet_list([5, 6, 7, 19, 24, 25, 26]), ("6–8, 20 และ 25–27", ""))
        self.assertEqual(checker_module._sheet_list([3]), ("4", ""))
        self.assertEqual(checker_module._sheet_list([3, 5]), ("4 และ 6", ""))

    def test_too_many_ranges_are_counted(self):
        self.assertEqual(checker_module._sheet_list([1, 3, 5, 7, 9, 11, 13]), ("2, 4, 6, 8 และ 10", " และอีก 2 ช่วง"))

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("8 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 6–13 ของไฟล์", pairs),
                         "8 page(s) carry no page number: sheet(s) 6–13 of the file")
        self.assertEqual(i18n.tr_en("9 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 2, 4, 6, 8 และ 10 ของไฟล์ และอีก 2 ช่วง", pairs),
                         "9 page(s) carry no page number: sheet(s) 2, 4, 6, 8 and 10 of the file and 2 more range(s)")


class AChapterPageWithoutItsNumberLine(unittest.TestCase):
    """หน้าบทที่มีแค่ชื่อบท ไม่มีบรรทัด "บทที่ N" (เล่มจริง 10 พ.ย. 2569) — นับว่ามีบท แจ้งที่หน้านั้นข้อเดียว"""

    TOC = [(1, checker_module.norm("บทนำ"), 1, "บทที่ 1 บทนำ 1", 5, ""),
           (2, checker_module.norm("การทบทวนวรรณกรรม"), 11, "บทที่ 2 การทบทวนวรรณกรรม 11", 5, ""),
           (3, checker_module.norm("วิธีการดำเนินการวิจัย"), 41, "บทที่ 3 วิธีการดำเนินการวิจัย 41", 5, ""),
           (4, checker_module.norm("ผลการวิจัย"), 55, "บทที่ 4 ผลการวิจัย 55", 5, "")]
    BODY = [(1, "บทนำ", 10, 1, ""), (2, "การทบทวนวรรณกรรม", 20, 11, ""), (4, "ผลการวิจัย", 64, 55, "")]
    PRINTED = {10: 1, 20: 11, 50: 41, 64: 55}

    def _pages(self, page_50):
        pages = ["x"] * 70
        pages[50] = page_50
        return pages

    def test_the_title_on_the_toc_page_counts_as_the_chapter(self):
        found = checker_module.chapters_missing_number_line(
            self.BODY, self.TOC, self._pages("41\nวิธีการดำเนินการวิจัย\nในการดำเนินการวิจัยครั้งนี้"), self.PRINTED)
        self.assertEqual(found, [(3, "วิธีการดำเนินการวิจัย", 50, "บทที่")])

    def test_a_page_without_the_title_is_a_missing_chapter(self):
        found = checker_module.chapters_missing_number_line(
            self.BODY, self.TOC, self._pages("41\nเนื้อความต่อจากบทก่อนหน้า\nข้อความ"), self.PRINTED)
        self.assertEqual(found, [])

    def test_a_chapter_not_in_the_toc_is_a_missing_chapter(self):
        found = checker_module.chapters_missing_number_line(
            self.BODY, self.TOC[:2] + self.TOC[3:], self._pages("41\nวิธีการดำเนินการวิจัย"), self.PRINTED)
        self.assertEqual(found, [])

    def test_a_missing_last_chapter_is_not_looked_for(self):
        """ควบคุมเชิงลบ — บทท้ายที่ขาดไม่ใช่ช่องว่างระหว่างเลขบท"""
        toc = self.TOC + [(5, checker_module.norm("การอภิปรายผล"), 60, "บทที่ 5 การอภิปรายผล 60", 5, "")]
        pages = self._pages("x")
        pages[66] = "60\nการอภิปรายผล"
        found = checker_module.chapters_missing_number_line(self.BODY, toc, pages, {**self.PRINTED, 66: 60})
        self.assertEqual(found, [])

    def test_an_english_book_uses_chapter(self):
        toc = [(1, "INTRODUCTION", 1, "CHAPTER 1 INTRODUCTION 1", 5, ""),
               (2, "METHODS", 9, "CHAPTER 2 METHODS 9", 5, ""),
               (3, "RESULTS", 20, "CHAPTER 3 RESULTS 20", 5, "")]
        body = [(1, "INTRODUCTION", 10, 1, ""), (3, "RESULTS", 40, 20, "")]
        pages = ["x"] * 45
        pages[18] = "9\nMETHODS\nThis chapter describes"
        found = checker_module.chapters_missing_number_line(body, toc, pages, {10: 1, 18: 9, 40: 20})
        self.assertEqual(found, [(2, "METHODS", 18, "CHAPTER")])

    def test_the_wording_does_not_end_on_a_quoted_title(self):
        source = inspect.getsource(checker_module.run_check)
        # ถ้อยคำเจ้าของ (10 พ.ย. 2569) ไม่ยกชื่อบท
        self.assertIn("f'หน้าแรกของบทต้องมีบรรทัด \"{_line}\" อยู่เหนือชื่อบท ตาม template'", source)
        self.assertIn("f'ไม่พบบรรทัด \"{_line}\" เหนือชื่อบท'", source)
        self.assertNotIn("พบชื่อบท \"{_title}\"", source)

    def test_the_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('ไม่พบบรรทัด "บทที่ 3" เหนือชื่อบท', 'The line "บทที่ 3" was not found above the chapter title'),
                ('หน้าแรกของบทต้องมีบรรทัด "CHAPTER 3" อยู่เหนือชื่อบท ตาม template',
                 'The first page of the chapter must have the line "CHAPTER 3" above the chapter title, as in the template'),
                ('เพิ่มบรรทัด "บทที่ 3" เหนือชื่อบท', 'Add the line "บทที่ 3" above the chapter title')):
            self.assertEqual(i18n.tr_en(thai, pairs), english)


class TheMissingChapterComesFromTheGap(unittest.TestCase):
    """บทที่ขาดจริงบอกเลขจากช่องว่างของเลขบท ไม่ใช่สมมติว่าเป็นบทท้าย (10 พ.ย. 2569)"""

    CANON = checker_module.CANONICAL_OPT1

    def test_a_middle_chapter(self):
        text = checker_module.chapter_count_expected(5, self.CANON, True, [1, 2, 4, 5, 6])
        self.assertTrue(text.startswith(f'เล่มนี้ยังไม่มีบทที่ 3 คือ "{self.CANON[2][0]}"'), text)

    def test_the_last_chapter_as_before(self):
        text = checker_module.chapter_count_expected(5, self.CANON, True, [1, 2, 3, 4, 5])
        self.assertTrue(text.startswith(f'เล่มนี้ยังไม่มีบทที่ 6 คือ "{self.CANON[5][0]}"'), text)
        self.assertEqual(text, checker_module.chapter_count_expected(5, self.CANON, True))

    def test_two_gaps(self):
        text = checker_module.chapter_count_expected(4, self.CANON, True, [1, 2, 4, 6])
        self.assertTrue(text.startswith("เล่มนี้ยังไม่มีบทที่ 3 และ 5 "), text)

    def test_unusable_numbers_keep_the_old_behaviour(self):
        """ควบคุมเชิงลบ — เลขซ้ำหรือเกินประกาศ ดูช่องว่างไม่ได้"""
        old = checker_module.chapter_count_expected(5, self.CANON, True)
        self.assertEqual(checker_module.chapter_count_expected(5, self.CANON, True, [1, 2, 2, 4, 5]), old)
        self.assertEqual(checker_module.chapter_count_expected(5, self.CANON, True, [1, 2, 3, 4, 9]), old)

class ATocChapterTitleWrappedAfterThePageNumber(unittest.TestCase):
    """ชื่อบทในสารบัญที่คำท้ายตกบรรทัดหลังเลขหน้า (เล่มจริง 10 พ.ย. 2569)"""

    TITLE = "EXPERIMENTAL STUDY AND PERFORMANCE"
    BODY = "EXPERIMENTAL STUDY AND PERFORMANCE EVALUATION"

    def test_the_next_line_completes_the_title(self):
        self.assertEqual(checker_module.toc_title_joined(self.TITLE, "EVALUATION", self.BODY), self.BODY)
        self.assertEqual(checker_module.toc_title_joined(self.TITLE, "EVALUATION 141", self.BODY), self.BODY)

    def test_a_subsection_is_not_joined(self):
        self.assertEqual(checker_module.toc_title_joined(self.TITLE, "6.1 Materials and preparation 141", self.BODY),
                         self.TITLE)
        self.assertEqual(checker_module.toc_title_continuation("6.1 Materials and preparation 141"), "")

    def test_a_new_entry_is_not_joined(self):
        for line in ("CHAPTER 7 CONCLUSION 160", "บทที่ 7 สรุป 160", "BIBLIOGRAPHY 170", "APPENDIX A 180",
                     "LIST OF TABLES x", "171"):
            self.assertEqual(checker_module.toc_title_continuation(line), "", line)

    def test_a_title_really_missing_a_word_stays_different(self):
        """ควบคุมเชิงลบ — ไม่มีบรรทัดต่อ หรือบรรทัดต่อไม่ทำให้ตรง ยังแจ้งเหมือนเดิม"""
        self.assertEqual(checker_module.toc_title_joined(self.TITLE, "", self.BODY), self.TITLE)
        self.assertEqual(checker_module.toc_title_joined(self.TITLE, "Background of the study", self.BODY), self.TITLE)

    def test_both_comparisons_use_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("toc_title_joined(_toc_chapter_title(t_raw), t_next, title)", source)
        self.assertIn("toc_title = toc_title_joined(toc_title, toc_next, body_title)", source)


class ASignPageTitleStopsAtTheShortTemplateSentence(unittest.TestCase):
    """หน้าลงนามที่ตกคำนำ "ได้รับการพิจารณาให้" — ชื่อเรื่องหยุดที่ "นับเป็นส่วนหนึ่งของการศึกษา" (เล่มจริง 11 พ.ย. 2569 · ข้อมูลสมมติ)"""

    TITLE = "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุ"
    TAIL = ["(สังคมศาสตร์)", "14 ตุลาคม 2569"]

    def _page(self, sentence):
        return "\n".join(["เรื่อง", "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดาน", "ในผู้สูงอายุ", sentence] + self.TAIL)

    def test_the_short_sentence_ends_the_title(self):
        page = self._page("นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญาศิลปศาสตรมหาบัณฑิต")
        self.assertEqual(checker_module.printed_title(page, "", self.TITLE), self.TITLE)

    def test_the_full_sentence_still_ends_the_title(self):
        page = self._page("ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญาศิลปศาสตรมหาบัณฑิต")
        self.assertEqual(checker_module.printed_title(page, "", self.TITLE), self.TITLE)

    def test_the_card_quotes_only_the_title(self):
        wrong = self.TITLE.replace("โดยใช้", "ด้วย")
        page = self._page("นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญาศิลปศาสตรมหาบัณฑิต").replace("โดยใช้", "ด้วย")
        compared = checker_module._title_as_printed({"status": "typo", "actual": "x", "score": 0.5}, page, self.TITLE)
        self.assertEqual(compared["actual"], wrong)
        found = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.TITLE)
        self.assertNotIn("นับเป็นส่วนหนึ่ง", found)
        self.assertEqual(len(found.fix_steps), 1)

    def test_a_title_line_starting_with_nab_pen_is_kept(self):
        """ควบคุมเชิงลบ — บรรทัดชื่อเรื่องที่ขึ้นต้นด้วย "นับเป็น..." แต่ไม่ใช่ประโยค template ไม่ถูกตัด"""
        title = "ปัจจัยที่สัมพันธ์กับการออกกำลังกายนับเป็นกิจวัตรของผู้สูงอายุ"
        page = "\n".join(["เรื่อง", "ปัจจัยที่สัมพันธ์กับการออกกำลังกาย", "นับเป็นกิจวัตรของผู้สูงอายุ",
                          "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญา"])
        self.assertEqual(checker_module.printed_title(page, "", title), title)


class AnAnchorDoesNotStartInsideAWord(unittest.TestCase):
    """คำอ้างตำแหน่งไม่เริ่มกลางคำ (เล่มจริง 11 พ.ย. 2569 ได้ "ชาชนใน" จาก "ประชาชนใน" · ข้อมูลสมมติ)"""

    WANT = "กระบวนการสื่อสารเพื่อส่งเสริมการมีส่วนร่วมของประชาชนในการจัดทำรายงานโครงการตัวอย่าง"

    def test_it_backs_up_to_just_after_a_joining_word(self):
        steps = checker_module.analyze_diff(self.WANT.replace("การจัดทำ", ""), self.WANT, spaces=True, case=True).steps
        self.assertEqual(steps, ('ให้เติม "การจัดทำ" หลัง "ประชาชนใน"',))

    def test_a_lead_vowel_start_is_kept_short(self):
        """ควบคุมเชิงลบ — "เทคโนโลยี" ขึ้นด้วยสระหน้า เป็นต้นคำอยู่แล้ว ไม่ลาก "การนำ" มาด้วย"""
        fg = list("การนำเทคโนโลยี")
        self.assertEqual(checker_module._widen_to_word_start(fg, 5), 5)

    def test_no_word_start_nearby_keeps_the_old_anchor(self):
        fg = list("กกกกกกกกกกชาชน")
        self.assertEqual(checker_module._widen_to_word_start(fg, 10), 10)


class AQuotedChunkDoesNotCutAWord(unittest.TestCase):
    """คำที่ยกมาทั้งก้อนรอบจุดแก้ไม่เริ่ม/ไม่จบกลางคำ ถ้าหารอยต่อที่มั่นใจได้ใกล้ ๆ (11 พ.ย. 2569 · ข้อมูลสมมติ)"""

    A = "ปัจจัยที่มีความสัมพันธ์กับพฤติกรรมการดูแลตนเองของผู้สูงอายุในชุมชนเมือง"
    B = "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุ"

    def _steps(self, want, old, new):
        return checker_module.analyze_diff(want.replace(old, new, 1), want, spaces=True, case=True).steps

    def test_backs_up_to_a_word_start(self):
        """เดิม 'ให้แก้ "งอายุชุมชน" ...' เริ่มกลาง "ผู้สูงอายุ" """
        self.assertEqual(self._steps(self.A, "ในชุมชน", "ชุมชน"), ('ให้แก้ "ผู้สูงอายุชุมชน" เป็น "ผู้สูงอายุในชุมชน"',))

    def test_moves_in_to_a_word_start(self):
        """เดิม 'ให้แก้ "ดานในผู้สุงอายุ" ...' — ตัดเศษ "ดานใน" ทิ้งได้เพราะ "ผู้สุงอายุ" ไม่ซ้ำอยู่แล้ว"""
        self.assertEqual(self._steps(self.B, "ผู้สูง", "ผู้สุง"), ('ให้แก้ "ผู้สุงอายุ" เป็น "ผู้สูงอายุ"',))

    def test_runs_on_to_a_word_end(self):
        """เดิม 'ให้แก้ "การดูแลตัวเองขอ" ...' จบกลาง "ของ" """
        self.assertEqual(self._steps(self.A, "ตนเอง", "ตัวเอง"), ('ให้แก้ "การดูแลตัวเองของ" เป็น "การดูแลตนเองของ"',))

    def test_the_confirmed_wording_stays(self):
        """ควบคุมเชิงลบ — แบบที่เจ้าของยืนยัน 26 ต.ค. 2569 ไม่เปลี่ยน"""
        self.assertEqual(self._steps(self.B, "โดยใช้", "ด้วย"), ('ให้แก้ "สมองด้วยเกมกระดาน" เป็น "สมองโดยใช้เกมกระดาน"',))


class TheRightBoxTitleOnBothSignaturePages(unittest.TestCase):
    """ตำแหน่งช่องล่างขวา (เจ้าของ 16 พ.ย. 2569 "ใช้สเปคตามนี้เลย" · ข้อมูลสมมติ)

    หน้าลงนาม 1 = "Program director" · หน้าลงนาม 2 = คณะใช้ "Dean" สถาบันใช้ "Director"
    """

    LEFT = "Prof. Somchai Jaidee, Ph.D. (Biology) Dean Faculty of Graduate Studies, Mahidol University"

    def _bottom(self, right):
        return checker_module.BottomText(f"{self.LEFT} {right}", right)

    def _items(self, check, right, *args):
        rep = Report()
        check(rep, self._bottom(right), "หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", *args)
        return rep.zones["RED"]

    # ---------- อ่านตำแหน่ง ----------
    def test_the_title_kinds(self):
        title = checker_module.right_box_title
        self.assertEqual(title("Asst. Prof. A B, Ph.D. Program Director Doctor of Philosophy Program in X")[0], "programme")
        self.assertEqual(title("A B, Ph.D. Programme director Master of Science Programme in X")[0], "programme")
        self.assertEqual(title("A B, Ph.D. Director Doctor of Philosophy program in X Faculty of Y")[:2], ("director", "Director"))
        self.assertEqual(title("A B, Ph.D. Dean Faculty of Y, Mahidol University")[:2], ("dean", "Dean"))
        self.assertEqual(title("ก ข, ปร.ด. ประธานหลักสูตร ปรัชญาดุษฎีบัณฑิต สาขาวิชา ค")[0], "programme")
        self.assertEqual(title("ก ข, ปร.ด. ผู้อำนวยการหลักสูตร ปรัชญาดุษฎีบัณฑิต สาขาวิชา ค")[0], "programme")
        self.assertEqual(title("ก ข, ปร.ด. คณบดี คณะสังคมศาสตร์")[:2], ("dean", "คณบดี"))
        self.assertEqual(title("ก ข, ปร.ด. ผู้อำนวยการ สถาบันโภชนาการ")[:2], ("director", "ผู้อำนวยการ"))

    def test_no_title_or_both_words_is_unknown(self):
        self.assertIsNone(checker_module.right_box_title(""))
        self.assertIsNone(checker_module.right_box_title("A B, Ph.D. Faculty of Y"))
        self.assertIsNone(checker_module.right_box_title("A B Dean X Director Y"))

    def test_the_unit_kind(self):
        kind = checker_module.head_unit_kind
        self.assertEqual(kind("คณะสังคมศาสตร์และมนุษยศาสตร์"), "faculty")
        self.assertEqual(kind("สถาบันโภชนาการ"), "institute")
        self.assertEqual(kind("วิทยาลัยการจัดการ"), "")                 # บอกไม่ได้ = ไม่แจ้ง
        self.assertEqual(kind("", "Director Faculty of Social Sciences, Mahidol University"), "faculty")
        self.assertEqual(kind("", "Director Institute of Nutrition, Mahidol University"), "institute")
        self.assertEqual(kind("", "Dean Faculty of Graduate Studies, Mahidol University"), "")

    # ---------- หน้าลงนาม 1 ----------
    def test_page_1_director_is_red(self):
        items = self._items(checker_module._check_programme_head_title,
                            "A B, Ph.D. (Public Health) Director Doctor of Philosophy program in X Faculty of Y")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["found"], 'ช่องประธานหลักสูตร (มุมล่างขวา) ใช้ตำแหน่ง "Director"')
        self.assertEqual(items[0]["expected"], 'ตำแหน่งต้องเป็น "Program director" เท่านั้น')
        self.assertEqual(items[0]["notice"], checker_module.FACULTY_HEAD_CHECK_NOTICE)

    def test_page_1_programme_titles_pass(self):
        for right in ("A B, Ph.D. Program Director Doctor of Philosophy Program in X",
                      "A B, Ph.D. Programme Director Master of Science Programme in X",
                      "ก ข, ปร.ด. ประธานหลักสูตร ปรัชญาดุษฎีบัณฑิต สาขาวิชา ค"):
            self.assertEqual(self._items(checker_module._check_programme_head_title, right), [], right)

    def test_page_1_thai_dean_is_red(self):
        items = self._items(checker_module._check_programme_head_title, "ก ข, ปร.ด. คณบดี คณะสังคมศาสตร์")
        self.assertEqual(items[0]["expected"], 'ตำแหน่งต้องเป็น "ประธานหลักสูตร" เท่านั้น')

    def test_page_1_no_title_or_unread_box_is_quiet(self):
        """ควบคุมเชิงลบ — ไม่มีตำแหน่ง / อ่านช่องขวาไม่ได้ (.right ว่าง) = ไม่แจ้ง"""
        self.assertEqual(self._items(checker_module._check_programme_head_title, "A B, Ph.D. Faculty of Y"), [])
        rep = Report()
        checker_module._check_programme_head_title(rep, f"{self.LEFT} Director", "x")
        self.assertEqual(rep.zones["RED"], [])

    # ---------- หน้าลงนาม 2 ----------
    def test_page_2_faculty_with_director_is_red(self):
        items = self._items(checker_module._check_faculty_head_title,
                            "A B, Ph.D. Director Faculty of Social Sciences, Mahidol University", "คณะสังคมศาสตร์")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["expected"], 'ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น')
        self.assertEqual(items[0]["notice"].split(NEWLINE),
                         ['คณะใช้ "Dean" และสถาบันใช้ "Director"', checker_module.FACULTY_HEAD_CHECK_NOTICE])

    def test_page_2_institute_with_dean_is_red_and_thai_words(self):
        items = self._items(checker_module._check_faculty_head_title,
                            "ก ข, ปร.ด. คณบดี สถาบันโภชนาการ มหาวิทยาลัยมหิดล", "สถาบันโภชนาการ")
        self.assertEqual(items[0]["notice"].split(NEWLINE)[0], 'คณะใช้ "คณบดี" และสถาบันใช้ "ผู้อำนวยการ"')

    def test_page_2_right_pairs_and_unknown_units_are_quiet(self):
        check = checker_module._check_faculty_head_title
        self.assertEqual(self._items(check, "A B, Ph.D. Dean Faculty of Y", "คณะวิทยาศาสตร์"), [])
        self.assertEqual(self._items(check, "A B, Ph.D. Director Institute of Nutrition", "สถาบันโภชนาการ"), [])
        self.assertEqual(self._items(check, "A B, Ph.D. Director College of Management", "วิทยาลัยการจัดการ"), [])

    def test_page_2_program_director_keeps_its_own_item_only(self):
        items = self._items(checker_module._check_faculty_head_title,
                            "A B, Ph.D. Program Director Doctor of Philosophy Program in X Faculty of Y", "คณะ ก")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["notice"], checker_module.FACULTY_HEAD_CHECK_NOTICE)    # ไม่มีบรรทัด "คณะใช้ ..."

    def test_the_english_is_the_owners(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for th, en in (
                ("หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", "Signature page 1 program director box (page i)"),
                ('ช่องประธานหลักสูตร (มุมล่างขวา) ใช้ตำแหน่ง "Director"',
                 'The program director box (bottom right) uses the title "Director"'),
                ('ตำแหน่งต้องเป็น "Program director" เท่านั้น', 'The title must be "Program director"'),
                ('ตำแหน่งต้องเป็น "Dean" หรือ "Director" เท่านั้น', 'The title must be "Dean" or "Director"'),
                ('คณะใช้ "Dean" และสถาบันใช้ "Director"', 'For the faculty use "Dean" and the institution use "Director"'),
                (checker_module.FACULTY_HEAD_CHECK_NOTICE, "Please verify the name and degree with the program staff again.")):
            self.assertEqual(i18n.tr_en(th, pairs), en)


class TheRightBoxSplitsAtTheGapNotTheMiddle(unittest.TestCase):
    """บรรทัดยาวของช่องขวาที่จัดกึ่งกลางเริ่มซ้ายกว่าเส้นแบ่ง — ต้องไม่ตัดคำแรกไปฝั่งซ้าย (เล่มจริง 16 พ.ย. 2569 · ข้อมูลสมมติ)"""

    @staticmethod
    def _w(text, x0, top, width=None):
        return {"text": text, "x0": x0, "x1": x0 + (width or 6 * len(text)), "top": top}

    def test_a_centred_long_right_line_stays_whole(self):
        mid = 297.0
        band = [self._w("Dean", 100, 700), self._w("Program", 280, 700), self._w("Director", 330, 700),
                self._w("Faculty", 60, 712), self._w("of", 105, 712), self._w("Graduate", 120, 712),
                self._w("Master", 250, 712), self._w("of", 290, 712), self._w("Science", 305, 712),
                self._w("Program", 352, 712), self._w("in", 400, 712), self._w("X", 415, 712)]
        right = [w["text"] for w in checker_module._right_box_words(band, mid)]
        self.assertEqual(right, ["Program", "Director", "Master", "of", "Science", "Program", "in", "X"])
        self.assertEqual(checker_module.right_box_title(" ".join(right))[0], "programme")

    def test_a_line_of_one_box_goes_by_its_centre(self):
        band = [self._w("Mahidol", 330, 724), self._w("University", 378, 724)]
        self.assertEqual(len(checker_module._right_box_words(band, 297.0)), 2)
        band = [self._w("Mahidol", 80, 724), self._w("University", 128, 724)]
        self.assertEqual(checker_module._right_box_words(band, 297.0), [])


class ATitleCloseButBelowTheTypoBarStillNamesItsPoint(unittest.TestCase):
    """เล่มจริง 16 พ.ย. 2569 · ข้อมูลสมมติ — คำเกินทั้งก้อนทำให้คล้ายต่ำกว่า 0.90 ("mismatch") แต่ยังชี้จุดได้"""

    WANT = "ปัจจัยที่มีความสัมพันธ์กับการใช้บริการสุขภาพในประชาชนอายุ 18 ปีขึ้นไปจังหวัดตัวอย่าง"

    def test_an_extra_district_is_one_delete_step(self):
        got = self.WANT.replace("จังหวัดตัวอย่าง", "อำเภอเมืองตัวอย่าง จังหวัดตัวอย่าง")
        compared = checker_module.compare_values(got, self.WANT, "title")
        self.assertEqual(compared["status"], "mismatch")
        self.assertGreaterEqual(compared["score"], checker_module._TITLE_DIFF_SCORE)
        found = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.WANT)
        self.assertEqual(found.fix_steps, ('ให้ลบ "อำเภอเมืองตัวอย่าง" ออก',))
        self.assertTrue(found.title_differs)

    def test_a_very_different_title_still_names_nothing(self):
        """ควบคุมเชิงลบ — คล้ายต่ำกว่า _TITLE_DIFF_SCORE ไม่ไล่จุดต่าง"""
        compared = {"status": "mismatch", "score": 0.6, "actual": "ชื่อเรื่องอื่นที่ต่างกันมากจนไม่ควรชี้จุด"}
        found = checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.WANT)
        self.assertEqual(tuple(found.fix_steps), ())

    def test_the_title_block_stops_at_the_committee_heading(self):
        page = NEWLINE.join(["จ", "FACTORS ASSOCIATED WITH EXAMPLE USE AMONG PEOPLE AGED 18 YEARS",
                          "AND OLDER IN EXAMPLE PROVINCE", "SOMSRI EXAMPLE 6400000",
                          "Master of Science (Example)", "THESIS ADVISORY COMMITTEE: A B, Ph.D."])
        printed = checker_module.printed_title(page, "SOMSRI EXAMPLE",
                                               "FACTORS ASSOCIATED WITH EXAMPLE USE AMONG PEOPLE AGED 18 YEARS AND OLDER")
        self.assertEqual(printed, "FACTORS ASSOCIATED WITH EXAMPLE USE AMONG PEOPLE AGED 18 YEARS AND OLDER IN EXAMPLE PROVINCE")
        no_name = checker_module.printed_title(NEWLINE.join(["FACTORS OF EXAMPLE", "THESIS ADVISORY COMMITTEE: A B"]), "", "")
        self.assertEqual(no_name, "FACTORS OF EXAMPLE")

    def test_the_other_language_abstract_uses_that_languages_name(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("alt_student_name = student_name if thai_book else student_name_th", source)
        self.assertIn("alt_title, alt_student_name or primary_student_name)", source)


class TheKeepTheStructureParagraphGoesOnceLikeEditTopic(unittest.TestCase):
    """ย่อหน้าขอคงโครงบท ครั้งเดียวท้ายรายการ แบบ edit topic (เจ้าของ 17 พ.ย. 2569 · ข้อมูลสมมติ)"""

    TITLE = "ผลของโปรแกรมตัวอย่างต่อผู้สูงอายุ"

    def _count(self, rep):
        rep.add("RED", "body", "ทั้งเล่ม (สารบัญและเนื้อหา)", checker_module.chapter_count_found(5, 6, 6),
                checker_module.chapter_count_expected(5, checker_module.CANONICAL_OPT1, False),
                "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION1",
                notice=checker_module.CHAPTER_COUNT_NOTICE)

    def _name(self, rep, zone="RED", chapter=2):
        rep.add(zone, "body", f"บทที่ {chapter} ในสารบัญ (หน้า vi) และในเนื้อหา (หน้า 6)",
                'ชื่อบทในเล่มเขียนว่า "LITERATURE REVIEWS"', 'ตามประกาศ 2569 ควรเป็น "LITERATURE REVIEW"',
                "", "BODY.OPTION1")

    def _title(self, rep):
        compared = {"status": "typo", "actual": self.TITLE.replace("ตัวอย่าง", "ตัวอยาง"), "score": 0.95}
        rep.add("RED", "front_matter", "หน้าปก", checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.TITLE),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.TITLE}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")

    def _summary(self, rep, **kw):
        return checker_module.plain_summary(checker_module.check_result(rep, {"front_label_style": "roman"}), **kw)

    def test_count_and_names_wrong_is_once(self):
        rep = Report()
        self._count(rep)
        self._name(rep, chapter=2)
        self._name(rep, chapter=3)
        text = self._summary(rep)
        self.assertEqual(text.count(checker_module.CHAPTER_COUNT_NOTICE), 1)
        self.assertEqual(text.count("drive.google.com"), 1)

    def test_neither_is_absent(self):
        rep = Report()
        self._title(rep)
        self.assertNotIn("drive.google.com", self._summary(rep))

    def test_a_pending_orange_name_alone_is_absent_until_failed(self):
        rep = Report()
        self._name(rep, zone="ORANGE")
        result = checker_module.check_result(rep, {"front_label_style": "roman"})
        self.assertNotIn("drive.google.com", checker_module.plain_summary(result))
        self.assertIn(checker_module.CHAPTER_COUNT_NOTICE,
                      checker_module.plain_summary(result, failed=["ORANGE:0"]))

    def test_the_order_is_edit_topic_then_the_form_then_the_closing(self):
        rep = Report()
        self._title(rep)
        self._count(rep)
        text = self._summary(rep, requirements=True)
        self.assertIn("\n\n" + checker_module.TITLE_EDIT_TOPIC_LINE + "\n\n" + checker_module.CHAPTER_COUNT_NOTICE
                      + "\n\n" + checker_module.REQUIREMENTS_TEXT, text)

    def test_without_closing_it_ends_the_list(self):
        rep = Report()
        self._count(rep)
        text = self._summary(rep, with_closing=False)
        self.assertTrue(text.endswith("\n\n" + checker_module.CHAPTER_COUNT_NOTICE))
        # ไม่ต่อท้ายข้อจำนวนบทอีก — ย่อหน้าแยกขึ้นต้นด้วยบรรทัดว่าง ไม่ใช่ย่อหน้าใต้ข้อ
        first = checker_module.CHAPTER_COUNT_NOTICE.split(NEWLINE)[0]
        self.assertNotIn(checker_module.SUMMARY_INDENT + first, text)

    def test_the_card_keeps_the_notice(self):
        rep = Report()
        self._count(rep)
        self.assertEqual(rep.zones["RED"][0]["notice"], checker_module.CHAPTER_COUNT_NOTICE)


class TheArtsAndScienceMasterAbbreviation(unittest.TestCase):
    """ศศ.วท.ม. / M.A.S. — เจ้าของยืนยัน 18 พ.ย. 2569 (สาขาวิชากลยุทธ์ทางธุรกิจ)"""

    def test_thai(self):
        abbr = ethesis_import._degree_abbr_th
        self.assertEqual(abbr("ศิลปศาสตรและวิทยาศาสตรมหาบัณฑิต (กลยุทธ์ทางธุรกิจ)"), "ศศ.วท.ม. (กลยุทธ์ทางธุรกิจ)")
        self.assertEqual(abbr("ศิลปศาสตรและวิทยาศาสตรมหาบัณฑิต(กลยุทธ์ทางธุรกิจ)"), "ศศ.วท.ม. (กลยุทธ์ทางธุรกิจ)")
        self.assertEqual(abbr("ศิลปศาสตร์และวิทยาศาสตร์มหาบัณฑิต (กลยุทธ์ทางธุรกิจ)"), "ศศ.วท.ม. (กลยุทธ์ทางธุรกิจ)")

    def test_english(self):
        abbr = ethesis_import._degree_abbr
        # ค่าในระบบตามเจ้าของ (18 พ.ย. 2569) — ไม่มีช่องว่างก่อนวงเล็บ
        self.assertEqual(abbr("MASTER OF ARTS AND SCIENCE(BUSINESS STRATEGY)"), "M.A.S. (BUSINESS STRATEGY)")
        self.assertEqual(abbr("MASTER OF ARTS AND SCIENCE (BUSINESS STRATEGY)"), "M.A.S. (BUSINESS STRATEGY)")
        self.assertEqual(abbr("MASTER OF ARTS AND SCIENCES(BUSINESS STRATEGY)"), "")    # ไม่ได้ยืนยันรูปนี้

    def test_other_degrees_do_not_change(self):
        """ควบคุมเชิงลบ — เทียบทั้งชื่อ ไม่ชน MASTER OF ARTS · ศิลปศาสตร/วิทยาศาสตร มหาบัณฑิตเดี่ยวยังเหมือนเดิม"""
        self.assertEqual(ethesis_import._degree_abbr("MASTER OF ARTS (BUSINESS STRATEGY)"), "M.A. (BUSINESS STRATEGY)")
        self.assertEqual(ethesis_import._degree_abbr("MASTER OF SCIENCE (BIOLOGY)"), "M.Sc. (BIOLOGY)")
        self.assertEqual(ethesis_import._degree_abbr_th("ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์)"), "ศศ.ม. (สังคมศาสตร์)")
        self.assertEqual(ethesis_import._degree_abbr_th("วิทยาศาสตรมหาบัณฑิต (ชีววิทยา)"), "วท.ม. (ชีววิทยา)")
        self.assertEqual(ethesis_import._degree_abbr_th("ศิลปศาสตรและวิทยาศาสตรดุษฎีบัณฑิต (สาขาสมมติ)"), "")



class SpacingOnlyIsNotATitlePoint(unittest.TestCase):
    """ชื่อเรื่องต่างแค่ช่องว่างข้างขีด/คำอังกฤษ ไม่เป็นจุด (เจ้าของ 18 พ.ย. 2569 · ข้อมูลสมมติ)"""

    SYSTEM = "IMPROVING SAMPLE PRIORITIZATION IN ASEAN THROUGH CLIENT- EVIDENCE-BASED CRITERIA"
    BOOK = "IMPROVING SAMPLE PRIORITIZATION IN SEA THROUGH CLIENT-EVIDENCE-BASED CRITERIA"

    def test_the_hyphen_space_is_not_a_point(self):
        analysis = checker_module.analyze_diff(self.BOOK, self.SYSTEM, spaces=True, case=True)
        self.assertEqual(analysis.text, 'ต่างที่ "SEA" ต้องเป็น "ASEAN"')
        self.assertEqual(analysis.steps, ('ให้แก้ "SEA" เป็น "ASEAN"',))

    def _summary(self, book):
        rep = Report()
        compared = {"status": "mismatch", "actual": book, "score": 0.9}
        rep.add("RED", "front_matter", "บทคัดย่อภาษาอังกฤษ (หน้า iv)",
                checker_module.title_mismatch_detail("ชื่อเรื่องภาษาอังกฤษ", compared, self.SYSTEM),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.SYSTEM}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ",
                "FORM.APPROVED_MATCH")
        card = rep.zones["RED"][0]["found"]
        return card, checker_module.plain_summary(checker_module.check_result(rep, {"front_label_style": "roman"}))

    def test_summary_and_card_name_only_the_real_point(self):
        card, text = self._summary(self.BOOK)
        self.assertIn('ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "SEA" เป็น "ASEAN"' + NEWLINE, text)
        self.assertIn(f'ต้องแก้ไขเป็น: "{self.SYSTEM}"', text)        # ค่าจากระบบตามเดิม
        self.assertNotIn("เว้นวรรค", text)
        self.assertNotIn('ต่างที่ "CLIENT', card)
        self.assertTrue(card.endswith('ต่างที่ "SEA" ต้องเป็น "ASEAN"'))

    def test_the_space_does_not_use_up_the_two_points(self):
        book = self.BOOK.replace("SAMPLE", "SAMPEL")
        _card, text = self._summary(book)
        self.assertIn('ต้องแก้ "SAMPEL" เป็น "SAMPLE" และ "SEA" เป็น "ASEAN"', text)
    # ช่องว่างเกินระหว่างไทย-ไทยยังบอกเหมือนเดิม: test_diff_steps.ARealExtraSpaceIsNamed


class AbstractCommitteeSubjectWithoutBrackets(unittest.TestCase):
    """คุณวุฒิมีสาขาไม่มีวงเล็บ ไม่ใช่ชื่อคนใหม่ · แจ้งส้ม (เจ้าของ 18 พ.ย. 2569 · ข้อมูลสมมติ)"""

    ADVISORY = {"advisory": [{"name": "สมชาย ใจดี", "role": "อาจารย์ที่ปรึกษาหลัก"},
                             {"name": "มานี ดีใจ", "role": "อาจารย์ที่ปรึกษาร่วม"}]}

    def _run(self, line, english=True):
        rep = Report()
        heading = "THESIS ADVISORY COMMITTEE: " if english else "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: "
        page = heading + line + NEWLINE + ("ABSTRACT" if english else "บทคัดย่อ") + NEWLINE + "xxx"
        en, th = ([0], []) if english else ([], [0])
        checker_module._check_abstract_committees(rep, self.ADVISORY, en, th, [page], lambda i: "หน้า iv")
        return rep

    def test_split_counts_two_people(self):
        names, degrees = checker_module.split_abstract_committee(
            "SOMCHAI JAIDEE, Ph.D. Management Science, MANEE DEEJAI, Ph.D. Management")
        self.assertEqual(names, ["SOMCHAI JAIDEE", "MANEE DEEJAI"])
        self.assertEqual(degrees, ["Ph.D. Management Science", "Ph.D. Management"])

    def test_english_page_is_one_orange_item(self):
        rep = self._run("SOMCHAI JAIDEE, Ph.D. Management Science," + NEWLINE + "MANEE DEEJAI, Ph.D. Management")
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["YELLOW"], [])
        self.assertEqual(len(rep.zones["ORANGE"]), 1)
        item = rep.zones["ORANGE"][0]
        self.assertEqual(item["found"],
                         'คุณวุฒิของกรรมการมีสาขาวิชาต่อท้าย: "Ph.D. Management Science", "Ph.D. Management"')
        self.assertEqual(item["expected"], "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีสาขาวิชา")
        self.assertEqual(item["rule_id"], "FRONT.ABSTRACT")

    def test_thai_page_is_one_orange_item(self):
        rep = self._run("สมชาย ใจดี, Ph.D. Management Science, มานี ดีใจ," + NEWLINE + "ปร.ด. การบริหารจัดการ",
                        english=False)
        self.assertEqual(rep.zones["RED"], [])
        self.assertEqual(rep.zones["YELLOW"], [])
        self.assertEqual([i["found"] for i in rep.zones["ORANGE"]],
                         ['คุณวุฒิของกรรมการมีสาขาวิชาต่อท้าย: "Ph.D. Management Science", "ปร.ด. การบริหารจัดการ"'])

    def test_other_rules_still_see_the_right_names(self):
        rep = self._run("Somchai Jaidee, Ph.D. Management Science, Assoc. Prof. MANEE DEEJAI, Ph.D.")
        reds = [i["found"] for i in rep.zones["RED"]]
        self.assertIn('ชื่อกรรมการไม่ได้เป็นตัวพิมพ์ใหญ่ทั้งหมด: "Somchai Jaidee"', reds)
        self.assertIn('ชื่อกรรมการมีตำแหน่งทางวิชาการนำหน้า: "Assoc. Prof. MANEE DEEJAI"', reds)
        self.assertFalse(any("รายชื่อ" in r for r in reds))

    def test_a_missing_comma_before_the_next_name_is_unchanged(self):
        block = "SOMCHAI JAIDEE, Ph.D. MANEE DEEJAI, Ph.D. (Nursing)"
        self.assertEqual(checker_module.split_abstract_committee(block)[0], ["SOMCHAI JAIDEE", "MANEE DEEJAI"])
        self.assertEqual(checker_module.abstract_committee_missing_commas(block), ["MANEE DEEJAI"])
        self.assertEqual(checker_module.abstract_committee_bare_subjects(block), [])

    def test_plain_and_multi_part_degrees_are_not_subjects(self):
        for block in ("SOMCHAI JAIDEE, Ph.D., MANEE DEEJAI, M.D., Ph.D.",
                      "SOMCHAI JAIDEE, Dr. rer. nat., MANEE DEEJAI, Ph.D. (Nursing)",
                      "สมชาย ใจดี, พ.บ., ว.ว. และ อ.ว., มานี ดีใจ, ปร.ด.",
                      "สมชาย ใจดี, ปร.ด, มานี ดีใจ, Ph.D"):          # ขาดจุดท้าย (เล่มจริง) ไม่ใช่สาขา
            self.assertEqual(checker_module.abstract_committee_bare_subjects(block), [], block)
            self.assertEqual(len(checker_module.split_abstract_committee(block)[0]), 2, block)



class TheTemplateWordsAfterTheCoverDegree(unittest.TestCase):
    """ท่อนตามหลังชื่อปริญญาบนหน้าปก (FACULTY OF GRADUATE STUDIES / MAHIDOL UNIVERSITY) ไม่ใช่คำเกิน (เจ้าของ 19 พ.ย. 2569 · ข้อมูลสมมติ)"""

    DEGREE = "MASTER OF ENGINEERING (EXAMPLE ENGINEERING)"

    def _cover(self, *lines):
        return NEWLINE.join(("SAMPLE TITLE", "SOMCHAI JAIDEE") + lines)

    def test_the_faculty_on_the_subject_line_is_not_extra(self):
        page = self._cover("A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE",
                           "REQUIREMENTS FOR THE DEGREE OF MASTER OF ENGINEERING",
                           "(EXAMPLE ENGINEERING) FACULTY OF GRADUATE STUDIES",
                           "MAHIDOL UNIVERSITY", "2026")
        self.assertEqual(checker_module.degree_line_extras(page, self.DEGREE), "")

    def test_the_university_on_the_same_line_is_not_extra(self):
        page = self._cover("FOR THE DEGREE OF MASTER OF ENGINEERING",
                           "(EXAMPLE ENGINEERING) FACULTY OF GRADUATE STUDIES MAHIDOL UNIVERSITY", "2026")
        self.assertEqual(checker_module.degree_line_extras(page, self.DEGREE), "")

    def test_thai_template_words_after_the_degree(self):
        page = self._cover("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
                           "ปริญญาวิศวกรรมศาสตรมหาบัณฑิต (วิศวกรรมตัวอย่าง) บัณฑิตวิทยาลัย",
                           "มหาวิทยาลัยมหิดล", "พ.ศ. 2569")
        self.assertEqual(checker_module.degree_line_extras(page, "วิศวกรรมศาสตรมหาบัณฑิต (วิศวกรรมตัวอย่าง)"), "")

    def test_a_real_extra_word_is_still_red(self):
        for tail in (" (ภาคพิเศษ) FACULTY OF GRADUATE STUDIES", " (ภาคพิเศษ)"):
            page = self._cover("REQUIREMENTS FOR THE DEGREE OF MASTER OF ENGINEERING",
                               "(EXAMPLE ENGINEERING)" + tail, "MAHIDOL UNIVERSITY", "2026")
            self.assertIn("(ภาคพิเศษ)", checker_module.degree_line_extras(page, self.DEGREE), tail)

    def test_another_faculty_is_still_red(self):
        page = self._cover("FOR THE DEGREE OF MASTER OF ENGINEERING",
                           "(EXAMPLE ENGINEERING) FACULTY OF EXAMPLE", "MAHIDOL UNIVERSITY")
        self.assertIn("FACULTY OF EXAMPLE", checker_module.degree_line_extras(page, self.DEGREE))

    def test_the_words_out_of_template_order_are_still_extra(self):
        page = self._cover("FOR THE DEGREE OF MASTER OF ENGINEERING",
                           "(EXAMPLE ENGINEERING) MAHIDOL UNIVERSITY FACULTY OF GRADUATE STUDIES", "2026")
        self.assertIn("MAHIDOL UNIVERSITY", checker_module.degree_line_extras(page, self.DEGREE))



class SignatureDotsOverflowOneLine(unittest.TestCase):
    """เส้นประลงนามล้นเกินหนึ่งบรรทัด = แดง ข้อเดียวต่อหน้า (เจ้าของ 25 พ.ย. 2569 "ก ข แดง ง ส้ม" · ข้อมูลสมมติ)"""

    class _Page:
        def __init__(self, words):
            self.height, self.width, self._words = 842, 595, words

        def extract_words(self, *a, **k):
            return self._words

    @staticmethod
    def _dots(top, sides=("L", "R")):
        x = {"L": (60, 280), "R": (320, 540)}
        return [{"text": "………………………………", "top": top, "x0": x[s][0], "x1": x[s][1]} for s in sides]

    @staticmethod
    def _names(top):
        return [{"text": "SOMCHAI", "top": top, "x0": 60, "x1": 110}, {"text": "MANEE", "top": top, "x0": 320, "x1": 360}]

    def test_two_dotted_lines_in_a_row_are_counted_per_column(self):
        words = self._dots(100) + self._dots(115) + self._names(130)        # ล้นทั้งสองคอลัมน์
        words += self._dots(190, ("R",)) + self._dots(205, ("R",)) + self._names(220)   # ล้นเฉพาะขวา
        words += self._dots(280) + self._names(295)                           # บรรทัดเดียว ไม่นับ
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 3)

    def test_a_single_dotted_line_per_box_is_fine(self):
        words = []
        for top in (100, 190, 280, 370):
            words += self._dots(top) + self._names(top + 15)
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 0)

    def test_dotted_lines_two_lines_apart_are_template_gaps(self):
        words = self._dots(100) + self._dots(140) + self._names(155)
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 0)

    def test_one_dotted_word_across_both_columns_counts_for_both(self):
        """แถวล่าง: เส้นประซ้ายกับขวาติดกันเป็นคำเดียวคร่อมกึ่งกลาง แล้วล้นทั้งสองฝั่ง = 2 ช่อง (QA 25 พ.ย. 2569)"""
        words = [{"text": "………………………………………………………………", "top": 646, "x0": 43, "x1": 548}]
        words += self._dots(664) + self._names(682)
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 2)

    def test_a_right_column_starting_just_past_the_page_middle_is_one_side(self):
        """ช่องขวาเริ่มที่ x0 297.5 (เลยกึ่งกลางหน้า 297.66 นิดเดียว) — ไม่ใช่เส้นประคร่อมสองฝั่ง"""
        words = [{"text": "………………………………", "top": 286, "x0": 43, "x1": 288},
                 {"text": "………………………………", "top": 286, "x0": 297.5, "x1": 543},
                 {"text": "…………...…………", "top": 304, "x0": 297.5, "x1": 390}]
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 1)

    def test_three_lines_are_still_one_box(self):
        words = self._dots(100, ("L",)) + self._dots(115, ("L",)) + self._dots(130, ("L",)) + self._names(145)
        self.assertEqual(checker_module.signature_dot_overflow(self._Page(words)), 1)

    def test_one_item_per_signature_page(self):
        page = self._Page(self._dots(100) + self._dots(115) + self._names(130))

        class _Pdf:
            pages = [page, page]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        rep = Report()
        with mock.patch.object(checker_module.pdfplumber, "open", return_value=_Pdf()):
            checker_module._report_signature_dot_overflow(rep, "x.pdf", [0, 1], lambda i: f"หน้า {'กข'[i]}")
        self.assertEqual(rep.zones["ORANGE"], [])
        items = rep.zones["RED"]
        self.assertEqual([i["location"] for i in items], ["หน้าลงนาม 1 (หน้า ก)", "หน้าลงนาม 2 (หน้า ข)"])
        self.assertEqual(items[0]["found"], "เส้นประสำหรับลงนามยาวเกินหนึ่งบรรทัด (ล้นขึ้นบรรทัดใหม่) 2 ช่อง")
        self.assertEqual(items[0]["expected"], "เส้นประของแต่ละช่องต้องอยู่ในบรรทัดเดียว")
        self.assertEqual(items[0]["rule_id"], "PAGE.SIGNATURE_DOTS")


class ListPageWithOnlyColumnHeadings(unittest.TestCase):
    """หน้าสารบัญตาราง/รูปภาพที่มีแต่หัวคอลัมน์ = แดง วิธีแก้ ลบหน้านี้ออก (เจ้าของ 25 พ.ย. 2569 "ก ข แดง ง ส้ม" · ข้อมูลสมมติ)"""

    def test_header_only_pages(self):
        f = checker_module.list_header_only_page
        self.assertEqual(f("ฌ" + NEWLINE + "ตาราง หน้า"), "ตาราง/หน้า")
        self.assertEqual(f("ญ" + NEWLINE + "รูปภาพ หน้า"), "รูปภาพ/หน้า")
        self.assertEqual(f("ix" + NEWLINE + "Table Page"), "Table/Page")
        self.assertEqual(f("x" + NEWLINE + "Figure Page"), "Figure/Page")

    def test_pages_with_entries_or_other_words_are_fine(self):
        f = checker_module.list_header_only_page
        self.assertEqual(f("ซ" + NEWLINE + "ตาราง หน้า" + NEWLINE + "4.1 ตัวอย่างตาราง 41"), "")
        self.assertEqual(f("ช" + NEWLINE + "สารบัญตาราง" + NEWLINE + "ตาราง หน้า"), "")
        self.assertEqual(f("ฌ" + NEWLINE + "ตาราง"), "")          # ไม่มีหัวคอลัมน์เลขหน้า
        self.assertEqual(f("ฌ"), "")
        self.assertEqual(f(""), "")

    def test_one_red_item_per_page_and_not_on_skipped_pages(self):
        pages = ["ปก", "ซ" + NEWLINE + "ตาราง หน้า" + NEWLINE + "4.1 ตัวอย่าง 41", "ฌ" + NEWLINE + "ตาราง หน้า",
                 "ญ" + NEWLINE + "รูปภาพ หน้า"]
        rep = Report()
        checker_module._report_list_header_only(rep, pages, 20, {3}, lambda i: f"หน้า {'กซฌญ'[i]}")
        self.assertEqual(rep.zones["ORANGE"], [])
        items = rep.zones["RED"]
        self.assertEqual([i["location"] for i in items], ["หน้า ฌ"])
        self.assertEqual(items[0]["found"], 'หน้านี้มีแต่หัวคอลัมน์ "ตาราง/หน้า" ไม่มีรายการ')
        self.assertEqual(items[0]["expected"], "หน้าสารบัญตาราง/รูปภาพต้องมีรายการ")
        self.assertEqual(items[0]["fix"], "ลบหน้านี้ออก")
        self.assertEqual(items[0]["rule_id"], "FRONT.LIST_HEADER_ONLY")

    def test_only_the_front_matter_is_read(self):
        rep = Report()
        checker_module._report_list_header_only(rep, ["x"] * 20 + ["ตาราง หน้า"], 20, set(), lambda i: "หน้า 1")
        self.assertEqual(rep.zones["RED"], [])


class RepeatedFooterText(unittest.TestCase):
    """ข้อความเดียวกันซ้ำในท้ายกระดาษตั้งแต่ 3 หน้า = ส้ม ข้อเดียว (เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    @staticmethod
    def _words(*items):
        out = []
        for text, top in items:
            x = 20
            for tok in text.split():
                out.append({"text": tok, "top": top, "x0": x})
                x += 40
        return out

    def test_footer_band_lines(self):
        words = self._words(("เนื้อหาบรรทัดสุดท้าย", 754), ("## RESTRICTED ##", 819), ("- 12 -", 810))
        self.assertEqual(checker_module.footer_lines(words, 842), ["## RESTRICTED ##"])

    def test_the_same_text_on_three_pages_is_one_item(self):
        footers = [[], ["## RESTRICTED ##"], ["## RESTRICTED ##"], ["## RESTRICTED ##", "1 ตัวอย่างเชิงอรรถ"],
                   ["## RESTRICTED ##"]]
        rep = Report()
        checker_module._report_footer_text(rep, footers)
        items = rep.zones["ORANGE"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["location"], "ท้ายกระดาษ")
        self.assertEqual(items[0]["found"],
                         'ท้ายกระดาษมีข้อความ "## RESTRICTED ##" 4 หน้า (แผ่นที่ 2 ถึง 5 ของไฟล์ PDF)')
        self.assertEqual(items[0]["expected"], "ท้ายกระดาษต้องไม่มีข้อความ")
        self.assertEqual(items[0]["rule_id"], "PAGE.FOOTER_TEXT")

    def test_text_that_does_not_repeat_is_fine(self):
        footers = [["1 เชิงอรรถหนึ่ง"], ["2 เชิงอรรถสอง"], ["CONFIDENTIAL"], ["CONFIDENTIAL"], []]
        rep = Report()
        checker_module._report_footer_text(rep, footers)
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_page_numbers_and_lone_marks_at_the_bottom_are_not_text(self):
        # "·" เดี่ยว ๆ: เล่มจริงใน regress มีจุดนี้ในท้ายกระดาษ 123 หน้า ไม่ใช่ป้ายข้อความ
        for text in ("12", "- 12 -", "(12)", "iv", "ก", "·", "* * *"):
            self.assertEqual(checker_module.footer_lines(self._words((text, 810)), 842), [], text)


class TheNewOrangeRulesHaveEnglish(unittest.TestCase):
    """คำแปลอังกฤษของกฎใหม่ 3 ข้อ (อัปเดต 1.11) ครบ ไม่มีไทยเหลือ ค่าในเครื่องหมายคำพูดคงเดิม"""

    def test_translations(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("เส้นประสำหรับลงนามยาวเกินหนึ่งบรรทัด (ล้นขึ้นบรรทัดใหม่) 5 ช่อง",
                 "The signature dotted line is longer than one line (it wraps onto a new line) in 5 boxes"),
                ("เส้นประของแต่ละช่องต้องอยู่ในบรรทัดเดียว", "Each box's dotted line must fit on one line"),
                ("ลดความยาวเส้นประให้อยู่ในบรรทัดเดียว", "Shorten the dotted line so it fits on one line"),
                ('หน้านี้มีแต่หัวคอลัมน์ "ตาราง/หน้า" ไม่มีรายการ',
                 'This page has only the column headings "ตาราง/หน้า" and no entries'),
                ("หน้าสารบัญตาราง/รูปภาพต้องมีรายการ", "A list of tables/figures page must contain entries"),
                ("ลบหน้านี้ออก", "Remove this page"),
                ("ท้ายกระดาษ", "Footer"),
                ('ท้ายกระดาษมีข้อความ "## RESTRICTED ##" 83 หน้า (แผ่นที่ 14 ถึง 96 ของไฟล์ PDF)',
                 'The footer contains the text "## RESTRICTED ##" on 83 pages (sheets 14 to 96 of the PDF file)'),
                ("ท้ายกระดาษต้องไม่มีข้อความ", "The footer must not contain any text")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)
        fix = ("ลบข้อความท้ายกระดาษออก (ถ้าเป็นป้ายระดับความลับของ Office ให้ปิดป้ายหรือเปลี่ยนเป็นไม่มีป้ายก่อนบันทึก PDF)")
        self.assertNotRegex(i18n.tr_en(fix, pairs), "[ก-๙]")

    def test_zones(self):
        self.assertEqual(rule_zone("PAGE.SIGNATURE_DOTS"), "RED")          # เจ้าของ "ก ข แดง ง ส้ม"
        self.assertEqual(rule_zone("FRONT.LIST_HEADER_ONLY"), "RED")
        self.assertEqual(rule_zone("PAGE.FOOTER_TEXT"), "ORANGE")



class DotsUnderTheTitleOnSignaturePages(unittest.TestCase):
    """เส้นประใต้ชื่อเรื่องบนหน้าลงนาม ไม่ใช่จุดตัดการค้นชื่อปริญญา และแจ้งเป็นข้อใหม่ (เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    TH_DEGREE = "ศิลปศาสตรมหาบัณฑิต (สาขาตัวอย่าง)"
    EN_DEGREE = "Master of Arts (Example Studies)"

    def _thai(self, dots=True):
        lines = ["ก", "วิทยานิพนธ์", "เรื่อง", "การศึกษาตัวอย่างของชุมชนสมมติ", "ในพื้นที่ตัวอย่าง"]
        if dots:
            lines.append("." * 80)
        lines += ["ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", "ปริญญา" + self.TH_DEGREE,
                  "วันที่ 1 ตุลาคม 2569", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์", "อาจารย์ที่ปรึกษาหลัก",
                  "………………………………………………… …………………………………………………", "สมชาย ใจดี มานี ดีใจ",
                  "ผู้วิจัย Ph.D. (Example)"]
        return NEWLINE.join(lines)

    def _english(self, dots=True):
        lines = ["ii", "Thesis", "entitled", "A STUDY OF AN EXAMPLE COMMUNITY"]
        if dots:
            lines.append("…" * 40)
        lines += ["was submitted to the Faculty of Graduate Studies, Mahidol University",
                  "for the degree of " + self.EN_DEGREE, "on 1 October 2026",
                  "………………………………………………… …………………………………………………", "Somchai Jaidee Manee Deejai",
                  "Candidate Ph.D. (Example)"]
        return NEWLINE.join(lines)

    def test_the_degree_line_is_found_below_the_dots(self):
        for page, degree in ((self._thai(), self.TH_DEGREE), (self._english(), self.EN_DEGREE)):
            compared = checker_module.compare_reference_text(page, degree, "degree", degree_line=True)
            self.assertEqual(compared["status"], "exact", page.splitlines()[3])
            self.assertIn(checker_module.norm(degree), checker_module.norm(checker_module._degree_search_text(page)))

    def test_the_new_item_on_each_signature_page(self):
        pages = [self._thai(), self._english()]
        rep = Report()
        checker_module._report_signature_title_dots(rep, pages, [0, 1], lambda i: f"หน้า {'กข'[i]}")
        items = rep.zones["RED"]
        self.assertEqual([i["location"] for i in items], ["หน้าลงนาม 1 (หน้า ก)", "หน้าลงนาม 2 (หน้า ข)"])
        self.assertEqual(items[0]["found"], "ชื่อเรื่องบนหน้าลงนามมีเส้นประหรือจุดไข่ปลา (.....) ต่อท้าย")
        self.assertEqual(items[0]["expected"], "ใต้ชื่อเรื่องต้องไม่มีเส้นประหรือจุดไข่ปลา")
        self.assertEqual(items[0]["fix"], "ลบเส้นประหรือจุดไข่ปลาที่อยู่ใต้ชื่อเรื่องออก")
        self.assertEqual(items[0]["rule_id"], "FRONT.APPROVAL_TITLE_DOTS")

    def test_a_normal_signature_page_has_no_item(self):
        """ไม่มีเส้นประใต้ชื่อเรื่อง — เส้นประของช่องลงนามใต้หัวข้อ/วันที่สอบไม่นับ"""
        for page in (self._thai(dots=False), self._english(dots=False)):
            self.assertFalse(checker_module.signature_title_has_dots(page))
        rep = Report()
        checker_module._report_signature_title_dots(rep, [self._thai(False), self._english(False)], [0, 1], lambda i: "หน้า ก")
        self.assertEqual(rep.zones["RED"], [])

    def test_no_bottom_edge_means_no_verdict(self):
        """หาบรรทัดวันที่สอบ/หัวข้อคณะกรรมการไม่เจอ ไม่ฟันธงว่าเป็นเศษใต้ชื่อเรื่อง"""
        self.assertFalse(checker_module.signature_title_has_dots(
            NEWLINE.join(["ชื่อเรื่องตัวอย่าง", "." * 80, "สมชาย ใจดี"])))

    def test_the_cover_still_stops_at_dots(self):
        """หน้าปกไม่มีบรรทัดวันที่สอบ/หัวข้อคณะกรรมการ — เส้นประยังเป็นจุดตัดเหมือนเดิม"""
        cover = NEWLINE.join(["ชื่อเรื่องตัวอย่าง", "ปริญญา" + self.TH_DEGREE, "." * 80, "ปร.ด. (สาขาอื่น)"])
        self.assertNotIn("ปร.ด.", checker_module._degree_search_text(cover))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("ชื่อเรื่องบนหน้าลงนามมีเส้นประหรือจุดไข่ปลา (.....) ต่อท้าย", pairs),
                         "The thesis title on the signature page has a dotted line or ellipsis (.....) after it")
        self.assertEqual(i18n.tr_en("ใต้ชื่อเรื่องต้องไม่มีเส้นประหรือจุดไข่ปลา", pairs),
                         "There must be no dotted line or ellipsis below the thesis title")
        self.assertEqual(rule_zone("FRONT.APPROVAL_TITLE_DOTS"), "RED")



class AcademicRankInTheQualificationSlot(unittest.TestCase):
    """ช่องคุณวุฒิของกรรมการบนหน้าบทคัดย่อเป็นตำแหน่งทางวิชาการ = ส้ม (เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    EN = "INDEPENDENT STUDY ADVISORY COMMITTEE: SOMCHAI JAIDEE, Ph.D, MANEE DEEJAI, Ph.D."
    TH = "คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ: สมชาย ใจดี, รศ. ดร., มานี ดีใจ, ผศ. ดร."

    def _run(self, en=None, th=None):
        pages, en_idx, th_idx = [], [], []
        if en is not None:
            en_idx.append(len(pages))
            pages.append(en + NEWLINE + "ABSTRACT" + NEWLINE + "xxx")
        if th is not None:
            th_idx.append(len(pages))
            pages.append(th + NEWLINE + "บทคัดย่อ" + NEWLINE + "xxx")
        rep = Report()
        checker_module._check_abstract_committees(rep, {}, en_idx, th_idx, pages, lambda i: "หน้า vi")
        return [i for i in rep.zones["ORANGE"] if i["rule_id"] == "FRONT.ABSTRACT_QUALIFICATION"], rep

    def test_thai_rank_slots_with_a_line_copied_from_the_english_abstract(self):
        items, rep = self._run(self.EN, self.TH)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["location"], "บทคัดย่อไทย (หน้า vi) รายชื่อคณะกรรมการที่ปรึกษา")
        self.assertEqual(items[0]["found"], 'คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) ไม่ใช่วุฒิการศึกษา: '
                                            '"สมชาย ใจดี, รศ. ดร.", "มานี ดีใจ, ผศ. ดร."')
        self.assertEqual(items[0]["expected"], "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยคุณวุฒิคือวุฒิการศึกษา "
                                               "เช่น Ph.D. หรือ ปร.ด. ไม่ใช่ตำแหน่งทางวิชาการ")
        # "Ph.D" ที่ขาดจุดท้ายใช้แบบมีจุด เพราะอีกคนพิมพ์ "Ph.D."
        self.assertEqual(items[0]["fix"], 'แก้เป็น "สมชาย ใจดี, Ph.D., มานี ดีใจ, Ph.D."')
        self.assertFalse(any("ตำแหน่งทางวิชาการนำหน้า" in i["found"] for i in rep.zones["RED"]))

    def test_english_rank_slot_with_a_line_copied_from_the_thai_abstract(self):
        items, _rep = self._run("THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Assoc. Prof. Dr., MANEE DEEJAI, Ph.D.",
                                "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: สมชาย ใจดี, ปร.ด., มานี ดีใจ, Ph.D.")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["found"], 'คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) ไม่ใช่วุฒิการศึกษา: '
                                            '"SOMCHAI JAIDEE, Assoc. Prof. Dr."')
        self.assertEqual(items[0]["fix"], 'แก้เป็น "SOMCHAI JAIDEE, ปร.ด., MANEE DEEJAI, Ph.D."')

    def test_general_fix_when_the_other_abstract_cannot_be_used(self):
        general = "แทนตำแหน่งทางวิชาการด้วยวุฒิการศึกษาของกรรมการแต่ละท่าน ในรูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ'"
        for en in (None,                                                              # ไม่มีอีกภาษา
                   "THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Ph.D.",                  # จำนวนไม่เท่ากัน
                   "THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Ph.D., MANEE DEEJAI, Asst. Prof. Dr."):  # อีกภาษาก็ผิด
            items, _rep = self._run(en, self.TH)
            # อีกภาษาที่ผิดด้วยได้ข้อของตัวเองแยก (ข้อละหน้า) — ดูเฉพาะข้อของบทคัดย่อไทย
            thai = [i for i in items if i["location"].startswith("บทคัดย่อไทย")]
            self.assertEqual([i["fix"] for i in thai], [general], en)

    def test_real_degrees_that_look_like_titles_are_fine(self):
        for qual in ("Dr.PH", "Dr.P.H.", "DrPH", "ปร.ด.", "ศษ.ด.", "D.B.A.", "Ph.D.", "M.D., Ph.D.", "พ.บ.", "Dr. rer. nat."):
            self.assertFalse(checker_module.is_academic_rank_only(qual), qual)
        for qual in ("รศ. ดร.", "ผศ. ดร.", "ศ.", "ดร.", "นพ.", "Assoc. Prof. Dr.", "Asst. Prof.", "Prof.", "Dr."):
            self.assertTrue(checker_module.is_academic_rank_only(qual), qual)
        items, _rep = self._run("THESIS ADVISORY COMMITTEE: SOMCHAI JAIDEE, Dr.PH, MANEE DEEJAI, Dr.P.H.",
                                "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: สมชาย ใจดี, ส.ด., มานี ดีใจ, ศษ.ด.")
        self.assertEqual(items, [])

    def test_a_rank_before_the_name_stays_the_red_item_only(self):
        items, rep = self._run(None, "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: รศ. สมชาย ใจดี, ดร., มานี ดีใจ, ปร.ด.")
        self.assertEqual(items, [])
        self.assertTrue(any("ตำแหน่งทางวิชาการนำหน้า" in i["found"] for i in rep.zones["RED"]))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการ ไม่ใช่วุฒิการศึกษา: "สมชาย ใจดี, รศ. ดร."',
                 'A committee member\'s qualification is an academic rank, not a degree: "สมชาย ใจดี, รศ. ดร."'),
                ("รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยคุณวุฒิคือวุฒิการศึกษา เช่น Ph.D. หรือ ปร.ด. ไม่ใช่ตำแหน่งทางวิชาการ",
                 "The format must be 'First name Last name, Qualification', where the qualification is a degree "
                 'such as "Ph.D." or "ปร.ด.", not an academic rank'),
                ('แก้เป็น "สมชาย ใจดี, Ph.D."', 'Change it to "สมชาย ใจดี, Ph.D."'),
                ("แทนตำแหน่งทางวิชาการด้วยวุฒิการศึกษาของกรรมการแต่ละท่าน ในรูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ'",
                 "Replace each academic rank with that committee member's degree, in the format "
                 "'First name Last name, Qualification'")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)
        self.assertEqual(rule_zone("FRONT.ABSTRACT_QUALIFICATION"), "ORANGE")



class SarabunNewGlyphCodesAreDecoded(unittest.TestCase):
    """ฟอนต์ย่อย TH Sarabun New ที่ไม่มี ToUnicode: รหัส glyph ถอดกลับเป็นไทย (เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    APPENDIX = (245, 263, 217, 241, 238, 252, 214)          # ภ า ค ผ น ว ก (เลข glyph ของ TH Sarabun New)

    @staticmethod
    def _chars(codes, font="ABCDEF+THSarabunNew", top=100):
        out, x = [], 50.0
        for code in codes:
            text = code if isinstance(code, str) else f"(cid:{code})"
            out.append({"text": text, "fontname": font, "x0": x, "x1": x + 8, "top": top, "bottom": top + 14,
                        "size": 16, "upright": True})
            x += 8
        return out

    def test_glyph_codes_become_thai(self):
        chars = checker_module._decode_sarabun_cids(self._chars(self.APPENDIX))
        self.assertEqual("".join(c["text"] for c in chars), "ภาคผนวก")
        # รูปสำรอง: ไม้เอกตัวต่ำ (352) ไม้โทตัวต่ำ (353) · 496 = ช่องว่าง
        chars = checker_module._decode_sarabun_cids(self._chars((214, 352, 496, 215, 353)))
        self.assertEqual("".join(c["text"] for c in chars), "ก่ ข้")

    def test_the_page_text_reads_the_heading(self):
        class _Page:
            chars = self._chars(self.APPENDIX + (496, 214))
            width, height = 595, 842

            def extract_text(self):
                return ""
        self.assertEqual(checker_module._page_text(_Page()).strip(), "ภาคผนวก ก")

    def test_other_fonts_and_real_letters_are_untouched(self):
        # อักษรละตินมีเครื่องหมายที่ไฟล์บอกได้ ("Thomé") ไม่ใช่รหัส — ไม่ถอด
        latin = self._chars(("T", "h", "o", "m", "é"), font="AAAAAI+THSarabunNew")
        self.assertEqual(checker_module._decode_sarabun_cids(latin), latin)
        # ฟอนต์อื่นที่ไม่ใช่ TH Sarabun New
        other = self._chars(self.APPENDIX, font="ABCDEF+CordiaNew")
        self.assertEqual(checker_module._decode_sarabun_cids(other), other)
        # ฟอนต์ย่อยที่เรียงเลข glyph ใหม่ (1, 2, 3 ...) ตกเกณฑ์ ไม่ถอดเป็นไทยมั่ว ๆ
        renumbered = self._chars((1, 2, 3, 4, 5, 214))
        self.assertEqual(checker_module._decode_sarabun_cids(renumbered), renumbered)

    def test_decoded_glyphs_are_not_font_damage(self):
        class _Page:
            chars = self._chars(self.APPENDIX)
        self.assertEqual(checker_module.font_damage_score(_Page(), ""), 0)

    def test_an_unreadable_appendix_page_is_not_reported_missing(self):
        unreadable = "161" + NEWLINE + "\ufffd" * 20 + NEWLINE + "\ufffd" * 30
        toc_lines = [(0, "สารบัญ"), (0, "ภาคผนวก 161"), (0, "ประวัติผู้วิจัย 163")]
        pages = ["สารบัญ", "ภาคผนวก ข้อความ", unreadable]
        printed = {1: 160, 2: 161}
        target = checker_module._toc_target_page(toc_lines, 0, checker_module.N_APPENDIX, printed, pages)
        self.assertEqual(target, 2)
        pages[2] = "161" + NEWLINE + "ภาคผนวก ก แบบฟอร์มตัวอย่าง"
        self.assertIsNone(checker_module._toc_target_page(toc_lines, 0, checker_module.N_APPENDIX, printed, pages))
        self.assertTrue(checker_module.page_text_unreadable(unreadable))
        self.assertFalse(checker_module.page_text_unreadable("ภาคผนวก ก แบบฟอร์มตัวอย่างการใช้งาน"))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(
            i18n.tr_en('ระบบอ่านข้อความหน้านี้ไม่ออก (ฟอนต์เข้ารหัสผิดปกติ) จึงยืนยันไม่ได้ว่ามี "ภาคผนวก" ตามที่สารบัญระบุ', pairs),
            'The system cannot read the text on this page (abnormal font encoding), so it cannot confirm the '
            '"ภาคผนวก" heading listed in the table of contents')
        self.assertEqual(i18n.tr_en("เจ้าหน้าที่ตรวจด้วยตาว่าหน้านี้เป็นหัวข้อตามสารบัญ", pairs),
                         "Staff to check by eye that this page is the heading listed in the table of contents")



def _pdf_with_drawn_pages(pages):
    """PDF เล็ก ๆ ที่บางหน้าวาดเส้นโค้งแทนตัวอักษร — แต่ละหน้าเป็น (ข้อความ, จำนวนเส้นโค้ง) (อัปเดต 1.12.2)"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text, curves in pages:
        lines = " ".join(f"({line}) Tj 0 -16 Td" for line in text.split(NEWLINE))
        stream = f"BT /F1 12 Tf 72 760 Td {lines} ET".encode("ascii")
        shapes = " ".join(f"{72 + (k % 40) * 11} {700 - (k // 40) * 14} m {74 + (k % 40) * 11} {706 - (k // 40) * 14} "
                          f"{78 + (k % 40) * 11} {706 - (k // 40) * 14} {80 + (k % 40) * 11} {700 - (k // 40) * 14} c S"
                          for k in range(curves))
        if shapes:
            stream += (" q " + shapes + " Q").encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
                       + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
                       f"<< /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>".encode("ascii"))
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode("ascii")
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
               .encode("ascii"))
    return bytes(pdf)


class Update1122QuotesAreOneMark(unittest.TestCase):
    """อัญประกาศตรง/โค้งนับเป็นตัวเดียวกันแบบขีด (อัปเดต 1.12.2 เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    BOOK = "IMPROVING SERVICE QUALITY: AN APPLICATION OF THE GAP MODEL TO EXAMPLE'S CAFES"
    SYSTEM = "IMPROVING CUSTOMER LOYALTY AND SERVICE QUALITY: AN APPLICATION OF THE GAP MODEL TO EXAMPLE\u2019S CAFES"

    def test_every_quote_folds_to_a_straight_one(self):
        for mark in ("\u2018", "\u2019", "\u201a", "\u201b", "\u02bc", "`", "\u00b4", "\u2032"):
            self.assertEqual(checker_module.fold_dashes(f"EXAMPLE{mark}S"), "EXAMPLE'S", repr(mark))
        for mark in ("\u201c", "\u201d", "\u201e", "\u201f", "\u2033"):
            self.assertEqual(checker_module.fold_dashes(f"{mark}A{mark}"), '"A"', repr(mark))
        self.assertEqual(checker_module.fold_dashes("CO\u2013PRODUCTION"), "CO-PRODUCTION")   # ขีดคงเดิม

    def test_a_title_differing_only_in_the_quote_is_exact(self):
        page = "AN APPLICATION OF THE GAP MODEL TO EXAMPLE'S CAFES"
        compared = checker_module.compare_reference_text(page, page.replace("'", "\u2019"), "title")
        self.assertEqual(compared["status"], "exact")

    def test_a_name_differing_only_in_the_quote_is_exact(self):
        page = "SOMCHAI O'EXAMPLE"
        compared = checker_module.compare_reference_text(page, "SOMCHAI O\u2019EXAMPLE", "student_name")
        self.assertEqual(compared["status"], "exact")

    def test_the_diff_names_only_the_missing_words(self):
        for case in (False, True):
            analysis = checker_module.analyze_diff(self.BOOK, self.SYSTEM, case=case)
            self.assertEqual(analysis.text, 'ขาด "CUSTOMER LOYALTY AND"')
            self.assertNotIn("EXAMPLE", analysis.text)
            self.assertTrue(all("EXAMPLE" not in step for step in analysis.steps), analysis.steps)

    def test_a_real_letter_difference_is_still_reported(self):
        """ควบคุมเชิงลบ — คำที่สะกดต่างจริงข้างอัญประกาศยังชี้"""
        analysis = checker_module.analyze_diff(self.BOOK.replace("EXAMPLE'S", "EXAMPEL'S"), self.SYSTEM)
        self.assertIn("EXAMPEL'S", analysis.text)


class Update1122DrawnThaiAbstract(unittest.TestCase):
    """บทคัดย่อไทยที่ข้อความเป็นเส้นวาด ไม่ใช่ตัวอักษร (อัปเดต 1.12.2 เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    COVER = "AN EXAMPLE TITLE" + NEWLINE + "SOMCHAI EXAMPLE" + NEWLINE + "AN INDEPENDENT STUDY"
    ABSTRACT = ("iv" + NEWLINE + "AN EXAMPLE TITLE" + NEWLINE + "SOMCHAI EXAMPLE 6700000 GRBS/M" + NEWLINE
                + "M.A.S. (BUSINESS STRATEGY)" + NEWLINE + "ABSTRACT" + NEWLINE + "Some text.")
    TOC = ("viii" + NEWLINE + "TABLE OF CONTENTS" + NEWLINE + "Page" + NEWLINE + "ABSTRACT (ENGLISH) iv" + NEWLINE
           + "ABSTRACT (THAI) vi" + NEWLINE + "CHAPTER 1 INTRODUCTION 1")
    CHAPTER = "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION" + NEWLINE + "Body text."

    def test_the_threshold(self):
        self.assertTrue(checker_module.drawn_text_page(32, 3499))     # เล่มจริง หน้า vi
        self.assertTrue(checker_module.drawn_text_page(18, 1071))     # เล่มจริง หน้า vii
        # ควบคุมเชิงลบ — หน้าลงนามที่มีเส้นประ หน้าแผนภาพ/ตารางที่มีตัวอักษรกำกับ หน้าเส้นโค้งน้อย
        for chars, curves in ((879, 324), (2015, 321), (890, 142), (0, 120), (40, 299)):
            self.assertFalse(checker_module.drawn_text_page(chars, curves), (chars, curves))

    def test_which_page_is_the_drawn_abstract(self):
        labels = {3: "iv", 4: "v", 5: "vi", 6: "vii", 7: "viii"}
        toc = [{"kind": "abstract_en", "page_label": "iv"}, {"kind": "abstract_th", "page_label": "vi"}]
        find = checker_module.drawn_abstract_page
        self.assertEqual(find(toc, labels, {5, 6}, 3, [3, 7]), 5)
        self.assertEqual(find(toc, labels, {6}, 3, [3, 7]), 6)                # สารบัญคลาดหนึ่งหน้า
        self.assertEqual(find([], labels, {5, 6}, 3, [3, 7]), 5)              # ไม่มีสารบัญ: หน้าถัดจากบทคัดย่ออังกฤษ
        # ควบคุมเชิงลบ — ไม่มีหน้าเส้นวาด / หน้าเส้นวาดอยู่หลังส่วนถัดไปและสารบัญไม่ได้ชี้
        self.assertIsNone(find(toc, labels, set(), 3, [3, 7]))
        self.assertIsNone(find([], labels, {8}, 3, [3, 7]))

    def _run(self, drawn=True, toc=True):
        import tempfile
        pages = [(self.COVER, 0), (self.ABSTRACT, 0), ("v" + NEWLINE + "More abstract text.", 0),
                 ("vi", 400 if drawn else 0), ("vii", 400 if drawn else 0)]
        pages += [(self.TOC, 0)] if toc else []
        pages += [(self.CHAPTER, 0)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_drawn_pages(pages))
            result = checker_module.run_check(str(path), {
                "program_language": "thai_english", "title_en": "AN EXAMPLE TITLE",
                "title_th": "ชื่อเรื่องตัวอย่าง", "student_name": "SOMCHAI EXAMPLE", "student_id": "6700000",
                "degree_abbr_en": "M.A.S. (BUSINESS STRATEGY)", "degree_abbr_th": "ศศ.วท.ม. (กลยุทธ์ทางธุรกิจ)"},
                skip_identity_check=True)
        issues = [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]
        checks = [(g["topic"], c["location"], c["status"], c["detail"])
                  for g in result["verification"] for c in g["checks"]]
        return issues, checks

    def test_the_drawn_page_is_orange_not_missing(self):
        issues, checks = self._run()
        abstract = [(z, i) for z, i in issues if "บทคัดย่อ" in i["location"]]
        self.assertFalse([i for _z, i in abstract if "ขาดบทคัดย่อ" in i["found"]], abstract)
        self.assertFalse([i for _z, i in abstract if "กินพื้นที่" in i["found"]], abstract)
        [(zone, card)] = [(z, i) for z, i in issues if i["rule_id"] == "UNCERTAIN.REVIEW"]
        self.assertEqual(zone, "ORANGE")
        self.assertTrue(card["location"].startswith("บทคัดย่อภาษาไทย (หน้า vi"), card["location"])
        self.assertEqual(card["found"], "ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะข้อความเป็นภาพหรือเส้น ไม่ใช่ตัวอักษร")
        self.assertEqual(card["expected"], "เจ้าหน้าที่ตรวจข้อมูลบทคัดย่อภาษาไทยด้วยตา")
        drawn_rows = [c for c in checks if c[3] == "ไม่ได้ตรวจ — ข้อความเป็นภาพ"]
        self.assertEqual({c[0] for c in drawn_rows},
                         {"ชื่อเรื่อง (ตาม บฑ.1)", "รหัสนักศึกษา", "ชื่อปริญญา"}, checks)
        self.assertTrue(all(c[2] == "skipped" and "(หน้า vi" in c[1] for c in drawn_rows), drawn_rows)
        self.assertFalse([c for c in checks if "เล่มไม่มีหน้าบทคัดย่อ" in c[3]], checks)

    def test_without_a_toc_the_page_after_the_english_abstract_counts(self):
        issues, _checks = self._run(toc=False)
        self.assertEqual(len([i for _z, i in issues if i["rule_id"] == "UNCERTAIN.REVIEW"]), 1)
        self.assertFalse([i for _z, i in issues if "ขาดบทคัดย่อ" in i["found"]])

    def test_a_book_without_the_drawn_page_is_unchanged(self):
        """ควบคุมเชิงลบ — หน้าที่มีแต่เลขหน้า ไม่มีเส้นวาด ยังแดงขาดบทคัดย่อไทยเหมือนเดิม"""
        issues, checks = self._run(drawn=False)
        self.assertTrue([i for z, i in issues if z == "RED" and "ขาดบทคัดย่อภาษาไทย" in i["found"]], issues)
        self.assertFalse([i for _z, i in issues if i["location"].startswith("บทคัดย่อภาษาไทย")])
        self.assertIn(("ชื่อเรื่อง (ตาม บฑ.1)", "บทคัดย่อภาษาไทย", "skipped", "เล่มไม่มีหน้าบทคัดย่อภาษานี้"), checks)

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(
            i18n.tr_en("ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะข้อความเป็นภาพหรือเส้น ไม่ใช่ตัวอักษร", pairs),
            "The system cannot read the text on this page because it is an image or drawn lines, not characters")
        self.assertEqual(i18n.tr_en("เจ้าหน้าที่ตรวจข้อมูลบทคัดย่อภาษาไทยด้วยตา", pairs), "Staff to check the Thai abstract by eye")
        self.assertEqual(i18n.tr_en("ไม่ได้ตรวจ — ข้อความเป็นภาพ", pairs), "Not checked — the text is an image")


class Update1122ChapterTitlesWrappedOnBothSides(unittest.TestCase):
    """ชื่อบทที่ตัดบรรทัดคนละตำแหน่งในสารบัญกับในเนื้อหา (อัปเดต 1.12.2 เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    FULL = "STRATEGIC OPTIONS AND IMPROVEMENT ALTERNATIVES"
    join = staticmethod(checker_module.chapter_title_wrapped_join)

    def test_different_wrap_points_are_the_same_title(self):
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "IMPROVEMENT ALTERNATIVES",
                                   "STRATEGIC OPTIONS AND IMPROVEMENT", "ALTERNATIVES"), self.FULL)
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "IMPROVEMENT ALTERNATIVES 44",
                                   "STRATEGIC OPTIONS AND IMPROVEMENT", "ALTERNATIVES"), self.FULL)
        # สารบัญบรรทัดเดียว เนื้อหาตัดบรรทัด / สารบัญตัดบรรทัด เนื้อหาบรรทัดเดียว
        self.assertEqual(self.join(self.FULL, "4.1 Option A 45", "STRATEGIC OPTIONS AND", "IMPROVEMENT ALTERNATIVES"),
                         self.FULL)
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "IMPROVEMENT ALTERNATIVES", self.FULL, "4.1 Option A"),
                         self.FULL)

    def test_a_real_difference_still_differs(self):
        """ควบคุมเชิงลบ — คำต่างจริง หรือบรรทัดต่อเป็นหัวข้อย่อย/บทถัดไป ไม่ถือว่าตรง"""
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "IMPROVEMENT CHOICES",
                                   "STRATEGIC OPTIONS AND IMPROVEMENT", "ALTERNATIVES"), "")
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "4.1 Improvement alternatives 45",
                                   "STRATEGIC OPTIONS AND IMPROVEMENT", "ALTERNATIVES"), "")
        self.assertEqual(self.join("STRATEGIC OPTIONS AND", "CHAPTER 5 CONCLUSION 50",
                                   "STRATEGIC OPTIONS AND IMPROVEMENT", "ALTERNATIVES"), "")

    def test_both_comparisons_use_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("chapter_title_wrapped_join(_toc_chapter_title(t_raw), t_next, title, _next_line)", source)
        self.assertIn("chapter_title_wrapped_join(toc_title, toc_next, body_title, body_next)", source)



def _pdf_with_placed_lines(pages):
    """PDF เล็ก ๆ ที่วางข้อความแต่ละบรรทัดตามพิกัด — แต่ละหน้าเป็นรายการ (x, y, ข้อความ) (อัปเดต 1.12.3)"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        stream = " ".join(f"BT /F1 12 Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET" for x, y, text in lines).encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
                       + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
                       f"<< /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>".encode("ascii"))
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode("ascii")
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
               .encode("ascii"))
    return bytes(pdf)


class Update1123ChapterNumberInATableCell(unittest.TestCase):
    """"บทที่ N" ในเซลล์หัวตารางที่ขึ้นซ้ำบนหน้าต่อไม่ใช่หัวบท (อัปเดต 1.12.3 เจ้าของ 25 พ.ย. 2569 · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    @staticmethod
    def _words(*rows):
        out = []
        for x0, top, text in rows:
            for k, word in enumerate(text.split()):
                out.append({"text": word, "x0": x0 + 40 * k, "x1": x0 + 40 * k + 35, "top": top, "bottom": top + 14})
        return out

    def test_a_cell_in_the_right_column_is_not_a_heading(self):
        words = self._words((300, 60, "116"), (71, 90, "Factor"), (200, 90, "Detail"), (370, 90, "Items in"),
                            (370, 112, "บทที่ 5"), (71, 150, "row text"), (480, 150, "end"))
        self.assertEqual(checker_module.chapter_lines_far_right(words), {5})

    def test_real_headings_are_kept(self):
        """ควบคุมเชิงลบ — หัวบทกึ่งกลาง ชิดซ้าย หัวบทกับชื่อบทบรรทัดเดียวกัน และหน้าที่กึ่งกลางเลื่อนซ้าย"""
        full = [(71, 200, "body"), (489, 200, "end")]                       # พื้นที่พิมพ์ 71-524 กึ่งกลาง 297.5
        for heading in ((280, 91, "บทที่ 5"), (71, 91, "CHAPTER 5"), (230, 91, "บทที่ 5 สรุปผล"),
                        (305, 91, "CHAPTER 5")):                           # เริ่มเลยกึ่งกลาง 7.5 จุด (ไม่ถึงครึ่งนิ้ว)
            self.assertEqual(checker_module.chapter_lines_far_right(self._words(heading, *full)), set(), heading)
        # เครื่องหมายขอบหน้าที่ x = 20 ดึงกึ่งกลางไปทางซ้าย (เล่มจริง) — หัวบทกึ่งกลางยังนับ
        self.assertEqual(checker_module.chapter_lines_far_right(
            self._words((20, 400, "|"), (280, 87, "บทที่ 1"), *full)), set())
        # บทเดียวกันมีทั้งเซลล์และหัวบทจริงบนหน้าเดียว — หัวบทจริงยังนับ
        self.assertEqual(checker_module.chapter_lines_far_right(
            self._words((280, 91, "บทที่ 5"), (370, 300, "บทที่ 5"), *full)), set())
        self.assertEqual(checker_module.chapter_lines_far_right([]), set())

    def _run(self, cell_x):
        import tempfile
        toc = [(300, 800, "iii"), (230, 770, "TABLE OF CONTENTS"), (72, 740, "CHAPTER 1 INTRODUCTION 1"),
               (72, 724, "CHAPTER 2 METHODS 3")]
        chapter1 = [(300, 800, "1"), (270, 770, "CHAPTER 1"), (255, 754, "INTRODUCTION"), (72, 730, self.BODY)]
        table = [(300, 800, "2"), (72, 770, "Factor"), (200, 770, "Detail"), (cell_x, 770, "Items to do in"),
                 (cell_x, 754, "CHAPTER 2"), (72, 730, self.BODY)]
        chapter2 = [(300, 800, "3"), (270, 770, "CHAPTER 2"), (270, 754, "METHODS"), (72, 730, self.BODY)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_placed_lines([toc, chapter1, table, chapter2]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if i["rule_id"] == "FRONT.TOC"]

    def test_the_book_has_two_chapters(self):
        issues = self._run(370)
        self.assertFalse([i for i in issues if "เนื้อหามี" in i["found"]], issues)
        self.assertFalse([i for i in issues if "ชื่อบทในสารบัญกับในเนื้อหาไม่ตรงกัน" in i["found"]], issues)

    def test_a_left_aligned_chapter_line_on_that_page_still_counts(self):
        """ควบคุมเชิงลบ — บรรทัดเดียวกันชิดซ้ายนับเป็นหัวบทตามเดิม (เนื้อหา 3 บท สารบัญ 2 บท)"""
        issues = self._run(72)
        self.assertTrue([i for i in issues if "เนื้อหามี 3 บท" in i["found"]], issues)

    def test_the_body_scan_uses_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("table_chapter_cells[_i] = _cells", source)
        self.assertIn("cn in table_chapter_cells.get(i, ())", source)



class Update113PictureAppendixPage(unittest.TestCase):
    """หน้าภาคผนวกที่เป็นรูปภาพทั้งหน้า มีแต่เลขหน้า = อ่านไม่ได้ ไม่ใช่ไม่พบ (อัปเดต 1.13 เจ้าของ 26 พ.ย. 2569 · ข้อมูลสมมติ)"""

    TOC = [(0, "สารบัญ"), (0, "ภาคผนวก 149"), (0, "ประวัติผู้วิจัย 151")]
    PRINTED = {1: 148, 2: 149, 3: 150}

    def _target(self, pages, pictures):
        return checker_module._toc_target_page(self.TOC, 0, checker_module.N_APPENDIX, self.PRINTED, pages, pictures)

    def test_a_picture_page_with_only_its_number_counts_as_unreadable(self):
        pages = ["สารบัญ", "148" + NEWLINE + "รายการอ้างอิง", "149", "150"]
        self.assertEqual(self._target(pages, {2, 3}), 2)
        # หัวข้อขึ้นหน้าถัดไปหนึ่งหน้า (เลขหน้าในสารบัญคลาด) ก็นับ
        self.assertEqual(self._target(["สารบัญ", "148", "149" + NEWLINE + "ข้อความอื่น", "150"], {3}), 3)

    def test_a_readable_page_still_is_not(self):
        """ควบคุมเชิงลบ — หน้าเป็นข้อความอื่นที่อ่านได้ / หน้าที่มีแต่เลขหน้าแต่ไม่ใช่รูปภาพ = ยังแดง "ไม่พบ" ตามเดิม"""
        pages = ["สารบัญ", "148", "149" + NEWLINE + "ข้อความอื่นที่อ่านได้ปกติ", "150" + NEWLINE + "ข้อความอื่น"]
        self.assertIsNone(self._target(pages, {2, 3}))
        self.assertIsNone(self._target(["สารบัญ", "148", "149", "150"], set()))
        self.assertIsNone(self._target(["สารบัญ", "148", "149", "150"], ()))      # ผู้เรียกเดิม (ไม่ส่งชุดหน้าภาพ)

    def _run(self, appendix_page):
        import tempfile
        toc = "iii" + NEWLINE + "TABLE OF CONTENTS" + NEWLINE + "CHAPTER 1 INTRODUCTION 1" + NEWLINE + \
              "APPENDIX 2" + NEWLINE + "BIOGRAPHY 3"
        pages = [toc, "1" + NEWLINE + "CHAPTER 1" + NEWLINE + "INTRODUCTION" + NEWLINE + "Body text.",
                 appendix_page, "3" + NEWLINE + "BIOGRAPHY" + NEWLINE + "Name Example"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages(pages))
            result = checker_module.run_check(str(path), None, "free")
        return [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if "ภาคผนวก" in i["found"]]

    def test_the_book_gets_orange_not_red(self):
        [(zone, issue)] = self._run(("2", "595 0 0 842 0 0"))          # ภาพเต็มหน้า ชั้นข้อความมีแค่เลขหน้า
        self.assertEqual(zone, "ORANGE")
        self.assertEqual(issue["rule_id"], "UNCERTAIN.REVIEW")
        self.assertEqual(issue["found"], 'ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะหน้านี้เป็นรูปภาพ จึงยืนยันไม่ได้ว่ามี "ภาคผนวก" '
                                         'ตามที่สารบัญระบุ')
        self.assertEqual(issue["expected"], "เจ้าหน้าที่ตรวจด้วยตาว่าหน้านี้เป็นหัวข้อตามสารบัญ")

    def test_controls(self):
        """ควบคุมเชิงลบ — ภาคผนวกเป็นตัวอักษรปกติ = ไม่มีข้อ · แผ่นนั้นเป็นข้อความอื่น = ยังแดง"""
        self.assertEqual(self._run("2" + NEWLINE + "APPENDIX" + NEWLINE + "Example form"), [])
        [(zone, issue)] = self._run("2" + NEWLINE + "Some other text on this page")
        self.assertEqual(zone, "RED")
        self.assertIn("ไม่พบในเนื้อหาเล่ม", issue["found"])

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(
            i18n.tr_en('ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะหน้านี้เป็นรูปภาพ จึงยืนยันไม่ได้ว่ามี "ภาคผนวก" ตามที่สารบัญระบุ', pairs),
            'The system cannot read the text on this page because the page is an image, so it cannot confirm the '
            '"ภาคผนวก" heading listed in the table of contents')



class Update114DegreeLineNeedsTheWordParinya(unittest.TestCase):
    """เล่มไทย: บรรทัดชื่อปริญญาไม่มีคำว่า "ปริญญา" นำหน้า = ส้ม (อัปเดต 1.14 เจ้าของ 26 พ.ย. 2569 · ข้อมูลสมมติ)"""

    DEGREE = "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง)"
    SIG_HEAD = "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"

    def _cover(self, degree_line):
        return NEWLINE.join(["ชื่อเรื่องตัวอย่าง", "สมชาย ตัวอย่าง", "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
                             degree_line, "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล", "พ.ศ. 2569"])

    def test_a_missing_word_is_found(self):
        self.assertEqual(checker_module.degree_line_missing_prefix(self._cover(self.DEGREE), self.DEGREE), self.DEGREE)

    def test_the_word_in_its_usual_places_is_fine(self):
        """ควบคุมเชิงลบ — บรรทัดเดียวกัน · ตัดบรรทัดตรงคำว่าปริญญา · อยู่บรรทัดเดียวกับประโยค template · ช่องว่างคั่น"""
        for page in (self._cover("ปริญญา" + self.DEGREE),
                     self._cover("ปริญญา " + self.DEGREE),
                     NEWLINE.join(["ชื่อเรื่องตัวอย่าง", self.SIG_HEAD + "ปริญญา", self.DEGREE, "วันที่ 1 ตุลาคม 2569"]),
                     NEWLINE.join(["ชื่อเรื่องตัวอย่าง", self.SIG_HEAD + "ปริญญา" + self.DEGREE, "วันที่ 1 ตุลาคม 2569"]),
                     NEWLINE.join(["ชื่อเรื่องตัวอย่าง", self.SIG_HEAD, "ปริญญา" + self.DEGREE, "วันที่ 1 ตุลาคม 2569"])):
            self.assertEqual(checker_module.degree_line_missing_prefix(page, self.DEGREE), "", page)

    def test_a_wrong_name_is_not_this_rule(self):
        """ควบคุมเชิงลบ — ชื่อปริญญาไม่ตรง หาบรรทัดที่เท่ากับชื่อไม่เจอ = ไม่ใช่ข้อนี้ (แดงเดิมอย่างเดียว)"""
        self.assertEqual(checker_module.degree_line_missing_prefix(
            self._cover("ศิลปศาสตรมหาบัณฑิต สาขาวิชาการจัดการตัวอย่าง (หลักสูตรภาคพิเศษ)"), self.DEGREE), "")
        self.assertEqual(checker_module.degree_line_missing_prefix(self._cover("ปริญญา....................."),
                                                                   self.DEGREE), "")

    def test_the_card_and_the_table_row(self):
        report = checker_module.Report()
        expected_line = checker_module.cover_degree_line_expected(self.DEGREE, True)
        self.assertTrue(checker_module._report_degree_prefix(report, "หน้าปก", self._cover(self.DEGREE),
                                                             self.DEGREE, expected_line))
        [card] = report.zones["ORANGE"]
        self.assertEqual(card["rule_id"], "FORM.DEGREE_PREFIX")
        self.assertEqual(card["found"], f'บรรทัดชื่อปริญญาไม่มีคำว่า "ปริญญา" นำหน้า: "{self.DEGREE}"')
        self.assertEqual(card["expected"], f'บรรทัดนี้ต้องเป็น "ปริญญา{self.DEGREE}" ตาม template')
        self.assertEqual(card["fix"], 'เติมคำว่า "ปริญญา" หน้าชื่อปริญญา')
        [row] = report.verification[0]["checks"]
        self.assertEqual(row["status"], "pending")
        # มีคำนำหน้าแล้ว = ไม่มีการ์ด ไม่มีแถว (ผู้เรียกลงแถว "ตรง" เอง)
        report = checker_module.Report()
        self.assertFalse(checker_module._report_degree_prefix(report, "หน้าปก", self._cover("ปริญญา" + self.DEGREE),
                                                              self.DEGREE, expected_line))
        self.assertEqual((report.zones["ORANGE"], report.verification), ([], []))

    def test_only_thai_books_and_only_after_an_exact_match(self):
        source = inspect.getsource(checker_module.run_check)
        branch = source.split("if compared['status'] == 'exact':", 1)[1].split("continue", 1)[0]
        self.assertIn("thai_book and own_line and _report_degree_prefix(", branch)
        self.assertLess(source.index("if extras:"), source.index("_report_degree_prefix("))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(f'บรรทัดชื่อปริญญาไม่มีคำว่า "ปริญญา" นำหน้า: "{self.DEGREE}"', pairs),
                         f'The degree line does not start with the word "ปริญญา" (degree): "{self.DEGREE}"')
        self.assertEqual(i18n.tr_en(f'บรรทัดนี้ต้องเป็น "ปริญญา{self.DEGREE}" ตาม template', pairs),
                         f'This line must read "ปริญญา{self.DEGREE}", as in the template')
        self.assertEqual(i18n.tr_en('เติมคำว่า "ปริญญา" หน้าชื่อปริญญา', pairs),
                         'Add the word "ปริญญา" (degree) before the degree name')



def _pdf_with_styled_lines(pages):
    """PDF เล็ก ๆ ที่วางข้อความตามพิกัด พร้อมขนาดและตัวหนา — แต่ละหน้าเป็นรายการ (x, y, ข้อความ, ขนาด, ตัวหนาไหม) (อัปเดต 1.15)"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    kids = []
    for lines in pages:
        stream = " ".join(f"BT /F{2 if bold else 1} {size} Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET"
                          for x, y, text, size, bold in lines).encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
                       + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
                       f"<< /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {len(objects)} 0 R >>".encode("ascii"))
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode("ascii")
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
               .encode("ascii"))
    return bytes(pdf)


class Update115OneLineChapterHeading(unittest.TestCase):
    """หัวบท "บทที่ N <ชื่อบท>" บรรทัดเดียว — อ่านบทได้ แล้วแจ้งส้มข้อเดียวทั้งเล่ม (อัปเดต 1.15 เจ้าของ 26 พ.ย. 2569 · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    @staticmethod
    def _row(x0, top, text, size=16.0, font="THSarabunNew"):
        """คำกับตัวอักษรของบรรทัดหนึ่ง (ตัวอักษรละ 8 จุด ช่องว่าง 8 จุด) — ใช้ทดสอบ styled_one_line_chapters โดยตรง"""
        words, chars, x = [], [], x0
        for word in text.split():
            width = 8 * len(word)
            words.append({"text": word, "x0": x, "x1": x + width, "top": top, "bottom": top + size})
            chars += [{"text": ch, "x0": x + 8 * k, "x1": x + 8 * k + 8, "top": top, "bottom": top + size,
                       "size": size, "fontname": font} for k, ch in enumerate(word)]
            x += width + 8
        return words, chars

    def _page(self, *rows):
        words, chars = [], []
        for row in rows:
            w, c = self._row(*row)
            words += w
            chars += c
        return words, chars

    # ---------- อ่านบรรทัด ----------
    def test_the_line_reader(self):
        self.assertEqual(checker_module.one_line_chapter("บทที่ 1 บทนำ"), (1, "บทนำ", "บทที่ 1"))
        self.assertEqual(checker_module.one_line_chapter("บทที่  5  แผนการเงินสมมติ"), (5, "แผนการเงินสมมติ", "บทที่ 5"))
        self.assertEqual(checker_module.one_line_chapter("CHAPTER 2 METHODS"), (2, "METHODS", "CHAPTER 2"))
        self.assertEqual(checker_module.one_line_chapter("Chapter II. Literature Review")[:2], (2, "Literature Review"))
        for line in ("บทที่ 1", "CHAPTER 3", "บทที่ 2 1.1 หัวข้อย่อย", "บทที่ 3 (ต่อ)", "CHAPTER 3 INTRODUCTION (CONTINUED)",
                     "บทที่ 4 -", "ข้อความทั่วไป บทที่ 4 บทนำ", "CHAPTERS 1 TO 3"):
            self.assertIsNone(checker_module.one_line_chapter(line), line)

    # ---------- หน้าตาหัวบท ----------
    BODY_ROWS = ((72, 300, "ก" * 58), (72, 330, "ข้อความเนื้อหาบรรทัดที่สองสมมติ"))     # พื้นที่พิมพ์ 72–536 กึ่งกลาง 304

    def test_a_centred_bold_heading_counts(self):
        # หัวบทกว้าง 12 ตัวอักษร (รวมช่องว่าง) = 96 จุด เริ่ม 258 = กึ่งกลาง 306
        words, chars = self._page((258, 81, "บทที่ 1 บทนำ", 18.0, "THSarabunNew-Bold"), *self.BODY_ROWS)
        self.assertEqual(checker_module.styled_one_line_chapters(words, chars),
                         {1: {checker_module.norm("บทที่ 1 บทนำ")}})
        # ไม่หนาแต่ใหญ่กว่าเนื้อหา ก็นับ · หัวบทกลางหน้า (บรรทัดที่ 8 ต่อจากเนื้อหาบทก่อน) ก็นับ
        words, chars = self._page(*self.BODY_ROWS, (254, 500, "บทที่ 5 บทสรุป", 18.0))
        self.assertEqual(set(checker_module.styled_one_line_chapters(words, chars)), {5})

    def test_a_body_sentence_is_not_a_heading(self):
        """ควบคุมเชิงลบ — ประโยคเนื้อหาที่ขึ้นต้นด้วย "บทที่ N" ชิดซ้ายขนาดเท่าเนื้อหา / กึ่งกลางแต่ไม่หนาไม่ใหญ่ / หนาแต่ชิดซ้าย"""
        sentence = "บทที่ 4 จึงรวมปัญหาสมมติลำดับที่ 1 และ 2 เป็นโจทย์เดียวเพื่อวิเคราะห์ต่อไปในส่วนถัดไป"
        for row in ((72, 360, sentence), (258, 360, "บทที่ 4 บทนำ"), (72, 360, "บทที่ 4 บทนำ", 16.0, "THSarabunNew-Bold")):
            words, chars = self._page(*self.BODY_ROWS, row)
            self.assertEqual(checker_module.styled_one_line_chapters(words, chars), {}, row)
        self.assertEqual(checker_module.styled_one_line_chapters([], []), {})

    # ---------- ข้อความแจ้ง ----------
    def _items(self, heads):
        rep = checker_module.Report()
        checker_module._report_one_line_headings(rep, heads)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]

    def test_one_orange_item_for_the_whole_book(self):
        items = self._items([(n, False) for n in (1, 2, 3, 4, 5)])
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item["zone"], item["rule_id"]), ("ORANGE", "BODY.CHAPTER_HEADING_LINES"))
        self.assertEqual(item["found"], 'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน')      # รายการบทอยู่ที่ตำแหน่ง (1.20.2)
        self.assertEqual(item["location"], "หัวบทในเนื้อหา: บทที่ 1, บทที่ 2, บทที่ 3, บทที่ 4, บทที่ 5")
        self.assertEqual(item["expected"], 'ตาม template "บทที่ N" กับชื่อบทต้องแยกเป็น 2 บรรทัด')
        self.assertEqual(item["fix"], 'แยกชื่อบทขึ้นบรรทัดใหม่ใต้ "บทที่ N"')
        self.assertIn('"CHAPTER N"', self._items([(1, True), (3, True)])[0]["found"])
        self.assertEqual(self._items([(1, True, False, "หน้า 1"), (3, True, False, "หน้า 9")])[0]["location"],
                         "หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 3 (หน้า 9)")
        self.assertEqual(self._items([]), [])
        self.assertEqual(__import__("ethesis_rules").RULE_CATALOG["BODY.CHAPTER_HEADING_LINES"]["failure_zone"], "ORANGE")

    def test_the_english_report_translates_it(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en('หัวบทเขียน "CHAPTER N" กับชื่อบทในบรรทัดเดียวกัน', pairs),
                         'The chapter heading has "CHAPTER N" and the chapter title on the same line')
        self.assertEqual(i18n.tr_en('ตาม template "CHAPTER N" กับชื่อบทต้องแยกเป็น 2 บรรทัด', pairs),
                         'As in the template, "CHAPTER N" and the chapter title must be on 2 separate lines')
        self.assertEqual(i18n.tr_en('แยกชื่อบทขึ้นบรรทัดใหม่ใต้ "CHAPTER N"', pairs),
                         'Move the chapter title to a new line below "CHAPTER N"')
        self.assertEqual(i18n.tr_en("หัวบทในเนื้อหา", pairs), "Chapter headings in the body")

    # ---------- ทั้งเล่ม (PDF สมมติ เล่มอังกฤษ) ----------
    def _run(self, chapter_pages):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True),
               (72, 740, "CHAPTER 1 INTRODUCTION 1", 12, False), (72, 724, "CHAPTER 2 METHODS 2", 12, False)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines([toc, *chapter_pages]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def _body(self, y, n=3):
        return [(72, y - 16 * k, self.BODY, 12, False) for k in range(n)]

    def test_one_line_english_headings_are_found(self):
        # บทที่ 1 ต้นหน้า · บทที่ 2 กลางหน้า (บรรทัดที่ 8) ต่อจากประโยคเนื้อหา "CHAPTER 2 then ..." ชิดซ้ายขนาดเท่าเนื้อหา
        chapter1 = [(300, 800, "1", 12, False), (205, 770, "CHAPTER 1 INTRODUCTION", 14, True), *self._body(730)]
        chapter2 = [(300, 800, "2", 12, False), *self._body(770),
                    (72, 722, "CHAPTER 2 then explains the methods used in this made-up study.", 12, False),
                    *self._body(706), (230, 600, "CHAPTER 2 METHODS", 14, True), *self._body(560)]
        issues = self._run([chapter1, chapter2])
        self.assertFalse([i for i in issues if i["rule_id"] == "FRONT.TOC"], issues)
        heads = [i for i in issues if i["rule_id"] == "BODY.CHAPTER_HEADING_LINES"]
        self.assertEqual([(i["location"], i["found"]) for i in heads],
                         [("หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 2)",
                           'หัวบทเขียน "CHAPTER N" กับชื่อบทในบรรทัดเดียวกัน')])

    def test_a_body_sentence_alone_is_not_a_chapter(self):
        """ควบคุมเชิงลบ — หน้าที่มีแค่ประโยค "CHAPTER 2 then ..." ชิดซ้าย ไม่นับเป็นบทที่ 2 (เนื้อหาจึงมี 1 บท)"""
        chapter1 = [(300, 800, "1", 12, False), (205, 770, "CHAPTER 1 INTRODUCTION", 14, True), *self._body(730)]
        page2 = [(300, 800, "2", 12, False), *self._body(770),
                 (72, 722, "CHAPTER 2 then explains the methods used in this made-up study.", 12, False), *self._body(706)]
        issues = self._run([chapter1, page2])
        self.assertTrue([i for i in issues if i["rule_id"] == "FRONT.TOC" and "เนื้อหามี 1 บท" in i["found"]], issues)

    def test_two_line_headings_get_no_orange(self):
        """ควบคุมเชิงลบ — หัวบท 2 บรรทัดตาม template (ตัวหนา กึ่งกลาง) ไม่มีข้อส้ม"""
        chapter1 = [(300, 800, "1", 12, False), (255, 770, "CHAPTER 1", 14, True),
                    (240, 752, "INTRODUCTION", 14, True), *self._body(720)]
        chapter2 = [(300, 800, "2", 12, False), (255, 770, "CHAPTER 2", 14, True),
                    (255, 752, "METHODS", 14, True), *self._body(720)]
        issues = self._run([chapter1, chapter2])
        self.assertFalse([i for i in issues if i["rule_id"] in ("BODY.CHAPTER_HEADING_LINES", "FRONT.TOC")], issues)

    def test_the_body_scan_uses_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("styled_one_line_chapters(_words, _pg.chars, left_aligned=_left)", source)   # อัปเดต 1.19.1
        self.assertIn("norm(line) not in one_line_heads[i].get(hit[0], ())", source)
        self.assertIn("_report_one_line_headings(rep, one_line_found)", source)



class Update115CoverTitleIsNotAHeader(unittest.TestCase):
    """ชื่อเรื่องบนปกที่ขึ้นราว 91 จุดจากขอบบนไม่ใช่หัวกระดาษ (อัปเดต 1.15 · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    def _run(self, cover_number):
        import tempfile
        # หน้า A4 สูง 842 · ชื่อเรื่องขอบบนราว 88-91 จุด (เกิน 8% = 67 แต่ไม่ถึง 11% = 92.6) บรรทัดถัดไปห่างมาก
        cover = ([(297, 800, "1")] if cover_number else []) + [
            (150, 742, "A MADE-UP STUDY OF SOMETHING"), (230, 500, "JOHN DOE"),
            (100, 300, "A THESIS SUBMITTED IN PARTIAL FULFILLMENT"), (100, 284, "OF THE REQUIREMENTS FOR"),
            (100, 268, "THE DEGREE OF MASTER OF SCIENCE"), (100, 252, "FACULTY OF GRADUATE STUDIES"),
            (100, 236, "MAHIDOL UNIVERSITY"), (250, 220, "2026")]
        toc = [(300, 800, "iii"), (230, 730, "TABLE OF CONTENTS"), (72, 700, "CHAPTER 1 INTRODUCTION 1")]
        chapter1 = [(300, 800, "1"), (270, 730, "CHAPTER 1"), (255, 714, "INTRODUCTION"), (72, 690, self.BODY)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_placed_lines([cover, toc, chapter1]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def test_the_cover_title_is_not_header_text(self):
        issues = self._run(False)
        self.assertFalse([i for i in issues if i["rule_id"] == "PAGE.HEADER"], issues)
        self.assertFalse([i for i in issues if i["found"] == "หน้าปกมีเลขหน้า"], issues)

    def test_a_cover_page_number_is_still_reported(self):
        """ควบคุมเชิงลบ — หน้าปกที่มีเลขหน้ายังแจ้ง "หน้าปกมีเลขหน้า" ตามเดิม"""
        issues = self._run(True)
        self.assertTrue([i for i in issues if i["found"] == "หน้าปกมีเลขหน้า"], issues)

    def test_the_fixed_band_only_applies_to_the_cover(self):
        words = [{"text": "TITLE", "x0": 150, "x1": 250, "top": 88, "bottom": 100},
                 {"text": "NAME", "x0": 230, "x1": 280, "top": 330, "bottom": 342},
                 {"text": "LINE", "x0": 100, "x1": 150, "top": 530, "bottom": 542}]
        page = mock.Mock(height=842)
        self.assertEqual(checker_module.header_tokens(page, words=words), ["TITLE"])          # แถบขยายเดิม
        self.assertEqual(checker_module.header_tokens(page, words=words, widen=False), [])
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("if front and i == cover_idx and i in fixed_band_headers:", source)


class Update117ChapterStartsOnANewPage(unittest.TestCase):
    """ทุกบทต้องเริ่มที่หน้าใหม่ — หัวบทพิมพ์ต่อท้ายเนื้อหาบทก่อน = แดงรายบท (อัปเดต 1.17 เจ้าของ 26 พ.ย. 2569 · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    def _body(self, y, n=3):
        return [(72, y - 16 * k, self.BODY, 12, False) for k in range(n)]

    def _run(self, chapter_pages, toc_titles=("INTRODUCTION 1", "METHODS 2")):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 730, "TABLE OF CONTENTS", 12, True)]
        toc += [(72, 700 - 16 * k, f"CHAPTER {k + 1} {title}", 12, False) for k, title in enumerate(toc_titles)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines([toc, *chapter_pages]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if i["rule_id"] == "BODY.CHAPTER_NEW_PAGE"]

    def _chapter1(self, header=None):
        page = [(300, 800, "1", 12, False)]
        if header:
            page.append((72, 800, header, 10, False))
        return page + [(255, 730, "CHAPTER 1", 14, True), (240, 712, "INTRODUCTION", 14, True), *self._body(680)]

    def test_a_two_line_heading_under_the_previous_chapter(self):
        # หัวบท 2 บรรทัดที่บรรทัดที่ 3 ของหน้า (แบบเล่มจริง) — ตัวหาหัวบท 2 บรรทัดดู 4 บรรทัดแรกของหน้า (heading_scan_lines)
        page2 = [(300, 800, "2", 12, False), *self._body(730, 1),
                 (255, 700, "CHAPTER 2", 14, True), (255, 682, "METHODS", 14, True), *self._body(650)]
        [item] = self._run([self._chapter1(), page2])
        self.assertEqual(item["location"], "บทที่ 2 (หน้า 2)")
        self.assertEqual(item["found"], "บทที่ 2 ขึ้นต่อจากเนื้อหาของบทก่อนในหน้าเดียวกัน ไม่ได้ขึ้นหน้าใหม่")
        self.assertEqual(item["expected"], "ตาม template ทุกบทต้องเริ่มที่หน้าใหม่")
        self.assertEqual(item["fix"], "แทรกตัวแบ่งหน้า (Page Break) ก่อนหัวบท")

    def test_a_one_line_heading_in_the_middle_of_the_page(self):
        chapter1 = [(300, 800, "1", 12, False), (205, 730, "CHAPTER 1 INTRODUCTION", 14, True), *self._body(690)]
        page2 = [(300, 800, "2", 12, False), *self._body(770, 6), (230, 600, "CHAPTER 2 METHODS", 14, True),
                 *self._body(560)]
        items = self._run([chapter1, page2])
        self.assertEqual([i["location"] for i in items], ["บทที่ 2 (หน้า 2)"])

    def test_headings_at_the_top_are_fine(self):
        """ควบคุมเชิงลบ — หัวบทบนสุดใต้เลขหน้า · มีหัวกระดาษ (running head) ในแถบหัวกระดาษ = ไม่แจ้ง"""
        page2 = [(300, 800, "2", 12, False), (255, 730, "CHAPTER 2", 14, True), (255, 712, "METHODS", 14, True),
                 *self._body(680)]
        self.assertEqual(self._run([self._chapter1(), page2]), [])
        with_header = [(300, 800, "2", 12, False), (72, 800, "A Made-up Running Head", 10, False),
                       (255, 730, "CHAPTER 2", 14, True), (255, 712, "METHODS", 14, True), *self._body(680)]
        self.assertEqual(self._run([self._chapter1("A Made-up Running Head"), with_header]), [])

    def test_the_row_reader(self):
        rows = [(40, "12"), (90, "ข้อความเนื้อหาของบทก่อน"), (130, "บทที่ 3"), (150, "ผลการศึกษา")]
        self.assertTrue(checker_module.chapter_starts_mid_page(rows, 67, 3))
        self.assertFalse(checker_module.chapter_starts_mid_page(rows[:1] + rows[2:], 67, 3))       # มีแค่เลขหน้า
        self.assertFalse(checker_module.chapter_starts_mid_page([(40, "Running head text"), *rows[2:]], 67, 3))
        self.assertTrue(checker_module.chapter_starts_mid_page([(90, "เนื้อหา"), (130, "บทที่ 3 ผลการศึกษา")], 67, 3))
        self.assertIsNone(checker_module.chapter_starts_mid_page(rows, 67, 4))                     # หาหัวบทไม่เจอ
        # ลายน้ำแนวเฉียง (ไม่ตั้งตรง) ไม่นับ
        words = [{"text": "DRAFT", "x0": 200, "x1": 300, "top": 300, "bottom": 340, "upright": False},
                 {"text": "CHAPTER", "x0": 250, "x1": 310, "top": 400, "bottom": 414},
                 {"text": "4", "x0": 315, "x1": 322, "top": 400, "bottom": 414}]
        rows, header = checker_module.chapter_page_rows(words, 842)
        self.assertEqual([text for _top, text in rows], ["CHAPTER 4"])
        self.assertFalse(checker_module.chapter_starts_mid_page(rows, header, 4))
        # ข้อความสีขาว (มองไม่เห็น) เหนือหัวบทไม่นับ — เล่มจริงมีป้ายสีขาวซ่อนเหนือ "CHAPTER N" ทุกบท
        white = [{"text": "Hidden", "x0": 209, "x1": 260, "top": 87, "bottom": 101, "non_stroking_color": (1,)},
                 {"text": "label", "x0": 265, "x1": 300, "top": 87, "bottom": 101, "non_stroking_color": (1, 1, 1)},
                 {"text": "CHAPTER", "x0": 250, "x1": 310, "top": 135, "bottom": 149, "non_stroking_color": (0,)},
                 {"text": "4", "x0": 315, "x1": 322, "top": 135, "bottom": 149, "non_stroking_color": (0,)}]
        rows, header = checker_module.chapter_page_rows(white, 842)
        self.assertFalse(checker_module.chapter_starts_mid_page(rows, header, 4))
        # ควบคุมเชิงลบ: สีดำ ลงมากลางหน้า (บรรทัดดำที่ 87 จุดเหนือช่องว่างใหญ่ = หัวกระดาษที่อยู่ต่ำ ตาม header_band_bottom)
        black = [dict(w, non_stroking_color=(0,), top=w["top"] + 200, bottom=w["bottom"] + 200) for w in white]
        rows, header = checker_module.chapter_page_rows(black, 842)
        self.assertTrue(checker_module.chapter_starts_mid_page(rows, header, 4))                   # ควบคุมเชิงลบ

    def test_it_is_red_in_every_mode_and_translated(self):
        self.assertEqual(__import__("ethesis_rules").RULE_CATALOG["BODY.CHAPTER_NEW_PAGE"]["failure_zone"], "RED")
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("บทที่ 2 ขึ้นต่อจากเนื้อหาของบทก่อนในหน้าเดียวกัน ไม่ได้ขึ้นหน้าใหม่", pairs),
                         "Chapter 2 continues on the same page after the previous chapter's text instead of starting on a new page")
        self.assertEqual(i18n.tr_en("ตาม template ทุกบทต้องเริ่มที่หน้าใหม่", pairs),
                         "As in the template, every chapter must start on a new page")
        self.assertEqual(i18n.tr_en("แทรกตัวแบ่งหน้า (Page Break) ก่อนหัวบท", pairs),
                         "Insert a page break before the chapter heading")


class Update1171TwoLineHeadingDownThePage(unittest.TestCase):
    """หัวบท 2 บรรทัดที่ขึ้นกลางหน้าลึกกว่า heading_scan_lines (อัปเดต 1.17.1 เจ้าของ 27 พ.ย. 2569 "Yes, fix it" · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    def _body(self, y, n=3):
        return [(72, y - 16 * k, self.BODY, 12, False) for k in range(n)]

    def _run(self, pages, toc_extra=()):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 730, "TABLE OF CONTENTS", 12, True),
               (72, 700, "CHAPTER 1 INTRODUCTION 1", 12, False), (72, 684, "CHAPTER 2 METHODS 2", 12, False),
               *toc_extra]
        chapter1 = [(300, 800, "1", 12, False), (255, 730, "CHAPTER 1", 14, True), (240, 712, "INTRODUCTION", 14, True),
                    *self._body(680)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines([toc, chapter1, *pages]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def _page2(self, heading_x=255, bold=True, size=14):
        """หัวบทที่ 2 ที่บรรทัดที่ 8 ของหน้า ต่อจากเนื้อหาบทที่ 1 หกบรรทัด"""
        return [(300, 800, "2", 12, False), *self._body(770, 6),
                (heading_x, 650, "CHAPTER 2", size, bold), (heading_x, 632, "METHODS", size, bold), *self._body(600)]

    def test_a_heading_on_line_8_is_found_and_reported_as_not_on_a_new_page(self):
        issues = self._run([self._page2()])
        self.assertFalse([i for i in issues if i["rule_id"] == "FRONT.TOC"], issues)       # ไม่มีแดงจำนวนบท/ชื่อบท
        self.assertEqual([i["location"] for i in issues if i["rule_id"] == "BODY.CHAPTER_NEW_PAGE"], ["บทที่ 2 (หน้า 2)"])

    def test_a_plain_left_aligned_line_is_not_a_heading(self):
        """ควบคุมเชิงลบ — บรรทัด "CHAPTER 2" ชิดซ้าย ขนาดและน้ำหนักเท่าเนื้อหา กลางหน้า = ไม่นับ (เนื้อหาจึงมี 1 บท)"""
        issues = self._run([self._page2(heading_x=72, bold=False, size=12)])
        self.assertTrue([i for i in issues if i["rule_id"] == "FRONT.TOC" and "เนื้อหามี 1 บท" in i["found"]], issues)
        self.assertFalse([i for i in issues if i["rule_id"] == "BODY.CHAPTER_NEW_PAGE"], issues)

    def test_a_table_cell_is_not_a_heading(self):
        """ควบคุมเชิงลบ — "CHAPTER 2" ตัวหนาในเซลล์ตารางคอลัมน์ขวา (แบบเล่มของ 1.12.3) = ไม่นับ"""
        table = [(300, 800, "2", 12, False), *self._body(770, 6), (72, 650, "Factor", 12, False),
                 (200, 650, "Detail", 12, False), (370, 650, "Items to do in", 12, False),
                 (370, 634, "CHAPTER 2", 12, True), (370, 618, "METHODS", 12, True), *self._body(580)]
        issues = self._run([table])
        self.assertTrue([i for i in issues if i["rule_id"] == "FRONT.TOC" and "เนื้อหามี 1 บท" in i["found"]], issues)

    def test_the_table_of_contents_is_not_scanned(self):
        """ควบคุมเชิงลบ — สารบัญที่พิมพ์หัวบทกึ่งกลางตัวหนา 2 บรรทัดลึกลงไปในหน้า ไม่นับเป็นบทในเนื้อหา"""
        extra = [(72, 668 - 16 * k, f"Section line {k}", 12, False) for k in range(4)]
        extra += [(255, 590, "CHAPTER 2", 14, True), (255, 572, "METHODS", 14, True)]
        issues = self._run([[(300, 800, "2", 12, False), *self._body(770, 8)]], toc_extra=extra)
        self.assertTrue([i for i in issues if i["rule_id"] == "FRONT.TOC" and "เนื้อหามี 1 บท" in i["found"]], issues)

    def test_headings_found_the_old_way_come_first(self):
        source = inspect.getsource(checker_module.run_check)
        old = source.index("tls = top_lines(t, BODY_RULES['heading_scan_lines'])")
        self.assertLess(old, source.index("for i in sorted(number_line_heads):"))
        self.assertLess(source.index("for i in sorted(number_line_heads):"), source.index("for i in sorted(one_line_heads):"))
        self.assertIn("cn in table_chapter_cells.get(i, ())", source.split("for i in sorted(number_line_heads):")[1][:900])


class Update1172TocContinuationAndMisnamedReferences(unittest.TestCase):
    """หน้าที่ 2 ของสารบัญ "(ต่อ)" ไม่ใช่หัวข้อสะกดผิด · หัวข้อรายการอ้างอิงที่ใช้ชื่ออื่น = แดงแบบชื่อผิด (อัปเดต 1.17.2 · ข้อมูลสมมติ)"""

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    # ---------- ก. สารบัญ (ต่อ) ----------
    def test_list_page_headings(self):
        for line in ("สารบัญ", "สารบัญ (ต่อ)", "สารบัญตาราง", "สารบัญตาราง (ต่อ)", "สารบัญรูปภาพ (ต่อ)",
                     "TABLE OF CONTENTS (Cont.)", "LIST OF TABLES (CONTINUED)", "LIST OF FIGURES (ต่อ)"):
            self.assertTrue(checker_module.is_list_page_heading(line), line)
        for line in ("บทที่ 1 บทนำ", "ภาคผนวก", "สารบัญตารง", "กิตติกรรมประกาศ"):
            self.assertFalse(checker_module.is_list_page_heading(line), line)

    def test_a_continued_heading_is_not_a_misspelled_entry(self):
        """เล่มจริง: สารบัญไม่ได้ลง "สารบัญตาราง" และหน้าที่สองขึ้นหัว "สารบัญ (ต่อ)" — เดิมจับคู่เป็นสะกดผิด"""
        lines = [(0, "สารบัญ"), (0, "บทที่ 1 บทนำ ........ 1"), (1, "สารบัญ (ต่อ)"), (1, "สารบัญ"),
                 (1, "ภาคผนวก ........ 50")]
        self.assertIsNone(checker_module._toc_misspelled_heading(lines, "สารบัญตาราง"))
        # ควบคุมเชิงลบ — รายการที่สะกดผิดจริงยังจับได้
        self.assertEqual(checker_module._toc_misspelled_heading(lines + [(1, "สารบัญตารง ........ ฉ")], "สารบัญตาราง"),
                         ("สารบัญตารง", 1))

    # ---------- ข. รายการอ้างอิงที่ใช้ชื่ออื่น ----------
    def test_other_names_for_the_references(self):
        for line in ("เอกสารอ้างอิง", "อ้างอิง", "รายการเอกสารอ้างอิง ........ 164", "LITERATURE CITED", "Works Cited",
                     "เอกสารอ้างอิง (ต่อ)"):
            self.assertTrue(checker_module.is_misnamed_reference_heading(line), line)
        for line in ("รายการอ้างอิง", "บรรณานุกรม", "REFERENCES", "การอ้างอิงในบทที่ 2", "ภาคผนวก"):
            self.assertFalse(checker_module.is_misnamed_reference_heading(line), line)

    def _run(self, reference_heading, toc_reference):
        import tempfile
        toc = [(300, 800, "iii"), (230, 730, "TABLE OF CONTENTS"), (72, 700, "CHAPTER 1 INTRODUCTION 1")]
        if toc_reference:
            toc.append((72, 684, f"{toc_reference} 2"))
        toc.append((72, 668, "BIOGRAPHY 3"))
        chapter1 = [(300, 800, "1"), (270, 730, "CHAPTER 1"), (255, 714, "INTRODUCTION"), (72, 690, self.BODY)]
        references = [(300, 800, "2")] + ([(250, 730, reference_heading)] if reference_heading else []) + [
            (72, 700, "Doe, J. (2020). A made-up reference. Journal of Examples, 1, 1-2.")]
        biography = [(300, 800, "3"), (260, 730, "BIOGRAPHY"), (72, 700, "NAME Made-up Person")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_placed_lines([toc, chapter1, references, biography]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def test_a_misnamed_references_page_is_reported_like_a_wrong_chapter_title(self):
        issues = self._run("LITERATURE CITED", "LITERATURE CITED")
        [item] = [i for i in issues if i["found"].startswith("หัวข้อนี้ในเล่มเขียนว่า")]
        self.assertEqual(item["location"], "รายการอ้างอิง ในสารบัญ (หน้า iii) และในเนื้อหา (หน้า 2)")
        self.assertEqual(item["found"], 'หัวข้อนี้ในเล่มเขียนว่า "LITERATURE CITED"')
        self.assertEqual(item["expected"], 'ต้องแก้เป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ทั้งในสารบัญและในเนื้อหา')
        self.assertEqual(item["fix"], 'แก้หัวข้อเป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ทั้งในสารบัญและในเนื้อหา')
        self.assertEqual(item["rule_id"], "END.STRUCTURE")
        self.assertFalse([i for i in issues if "ไม่พบหน้ารายการอ้างอิง" in i["found"]], issues)
        self.assertFalse([i for i in issues if "รายการอ้างอิง/บรรณานุกรม" in i["found"]], issues)    # ไม่แจ้งซ้ำทางสารบัญ

    def test_only_one_side_names_only_that_side(self):
        issues = self._run("LITERATURE CITED", "REFERENCES")
        [item] = [i for i in issues if i["found"].startswith("หัวข้อนี้ในเล่มเขียนว่า")]
        self.assertEqual(item["location"], "รายการอ้างอิง ในเนื้อหา (หน้า 2)")
        self.assertEqual(item["expected"], 'ต้องแก้เป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ในเนื้อหา')     # อัปเดต 1.17.3
        self.assertEqual(item["fix"], 'แก้หัวข้อเป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ในเนื้อหา')

    def test_a_book_without_references_keeps_the_old_item(self):
        """ควบคุมเชิงลบ — ไม่มีหน้านี้จริง = "ไม่พบหน้ารายการอ้างอิง" ตามเดิม · ชื่อถูก = ไม่มีข้อชื่อผิด"""
        issues = self._run(None, None)
        self.assertTrue([i for i in issues if i["found"] == "ไม่พบหน้ารายการอ้างอิง"], issues)
        self.assertFalse([i for i in issues if i["found"].startswith("หัวข้อนี้ในเล่มเขียนว่า")], issues)
        issues = self._run("REFERENCES", "REFERENCES")
        self.assertFalse([i for i in issues if i["found"].startswith("หัวข้อนี้ในเล่มเขียนว่า")
                          or i["found"] == "ไม่พบหน้ารายการอ้างอิง"], issues)

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("รายการอ้างอิง ในสารบัญ (หน้า ฌ) และในเนื้อหา (หน้า 164)", pairs),
                         "References in the table of contents (page ฌ) and in the body (page 164)")
        self.assertEqual(i18n.tr_en('หัวข้อนี้ในเล่มเขียนว่า "LITERATURE CITED"', pairs),
                         'This heading is written in the book as "LITERATURE CITED"')
        self.assertEqual(i18n.tr_en('ต้องแก้เป็น "REFERENCES" หรือ "BIBLIOGRAPHY"', pairs),
                         'It must be changed to "REFERENCES" or "BIBLIOGRAPHY"')
        self.assertEqual(i18n.tr_en('แก้หัวข้อเป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ทั้งในสารบัญและในเนื้อหา', pairs),
                         'Change the heading to "REFERENCES" or "BIBLIOGRAPHY" in both the table of contents and the body')


class Update1173SummaryMisMenuAndProgrammeName(unittest.TestCase):
    """ข้อความสรุปพิมพ์ประโยคเต็ม · ลูกศรกล่อง MIS · ชื่อหลักสูตรช่องขวาหลายบรรทัด (อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569 · ข้อมูลสมมติ)"""

    # ---------- ก. ข้อความสรุป ----------
    def test_the_summary_keeps_both_choices_and_where(self):
        for where in (" ทั้งในสารบัญและในเนื้อหา", " ในสารบัญ", " ในเนื้อหา"):
            expected = f'ต้องแก้เป็น "รายการอ้างอิง" หรือ "บรรณานุกรม"{where}'
            issue = {"rule_id": "END.STRUCTURE", "location": "รายการอ้างอิง ในเนื้อหา (หน้า 164)",
                     "found": 'หัวข้อนี้ในเล่มเขียนว่า "เอกสารอ้างอิง"', "expected": expected, "fix": "แก้"}
            self.assertEqual(checker_module._corrected_value(issue), "", where)      # ไม่ย่อเหลือค่าเดียว
            self.assertIn(expected, checker_module._summary_sentence(issue), where)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en('ต้องแก้เป็น "รายการอ้างอิง" หรือ "บรรณานุกรม" ทั้งในสารบัญและในเนื้อหา', pairs),
                         'It must be changed to "รายการอ้างอิง" or "บรรณานุกรม" in both the table of contents and the body')
        self.assertEqual(i18n.tr_en('ต้องแก้เป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ในสารบัญ', pairs),
                         'It must be changed to "REFERENCES" or "BIBLIOGRAPHY" in the table of contents')
        self.assertEqual(i18n.tr_en('แก้หัวข้อเป็น "REFERENCES" หรือ "BIBLIOGRAPHY" ในเนื้อหา', pairs),
                         'Change the heading to "REFERENCES" or "BIBLIOGRAPHY" in the body')

    # ---------- ข. ลูกศรกล่อง MIS ----------
    def test_the_mis_box_shows_a_down_arrow(self):
        html = (Path(__file__).resolve().parents[1] / "templates" / "index.html").read_text(encoding="utf-8")
        summary = html.split('<details class="mis-paste" id="mis-paste">', 1)[1].split("</summary>", 1)[0]
        self.assertIn('class="mis-arrow" aria-hidden="true"', summary)
        self.assertIn('d="M2.5 4.5 6 8l3.5-3.5"', summary)                         # chevron ชี้ลง
        for css in (".mis-paste > summary::-webkit-details-marker { display:none; }",
                    ".mis-paste > summary:hover { background:var(--navy-soft); }",
                    ".mis-paste[open] > summary .mis-arrow { transform:rotate(180deg); }", "cursor:pointer"):
            self.assertIn(css, html, css)

    # ---------- ค. ชื่อหลักสูตรช่องขวา ----------
    DEGREE_TH = "ศิลปศาสตรมหาบัณฑิต (การจัดการทรัพยากรมนุษย์และองค์การสมมติ)"
    DEGREE_EN = "Master of Science (Made-up Tropical Things and Other Studies)"

    def _items(self, bottom, right, english=False):
        rep = checker_module.Report()
        checker_module._check_programme_name(rep, self.DEGREE_EN if english else self.DEGREE_TH,
                                             checker_module.BottomText(bottom, right), english, True, "ประธานหลักสูตร")
        return rep.zones["ORANGE"]

    def test_a_name_wrapped_over_two_lines_with_the_left_box_in_between(self):
        # ทั้งแถว: ช่องซ้ายแทรกกลางชื่อสาขา · ช่องขวาอย่างเดียว: สองบรรทัดต่อกัน
        bottom = ("คณบดีบัณฑิตวิทยาลัย ประธานหลักสูตรศิลปศาสตรมหาบัณฑิต มหาวิทยาลัยสมมติ สาขาวิชาการจัดการทรัพยากรมนุษย์"
                  " บัณฑิตวิทยาลัย และองค์การสมมติ")
        right = "ประธานหลักสูตรศิลปศาสตรมหาบัณฑิต สาขาวิชาการจัดการทรัพยากรมนุษย์ และองค์การสมมติ"
        self.assertEqual(self._items(bottom, right), [])
        self.assertTrue(self._items(bottom, ""))            # ควบคุมเชิงลบ — ไม่มีข้อความช่องขวา = ส้มแบบเดิม

    def test_a_name_wrapped_over_three_lines(self):
        right = "ประธานหลักสูตร ศิลปศาสตรมหาบัณฑิต สาขาวิชาการจัดการ ทรัพยากรมนุษย์และ องค์การสมมติ"
        self.assertEqual(self._items("คณบดีบัณฑิตวิทยาลัย บัณฑิตวิทยาลัย ทรัพยากร", right), [])

    BASE = "ช่องประธานหลักสูตร (มุมล่างขวา) ระบุชื่อหลักสูตรผิด"
    WANT_TH = "ศิลปศาสตรมหาบัณฑิต สาขาวิชาการจัดการทรัพยากรมนุษย์และองค์การสมมติ"

    def test_a_misspelled_name_is_still_orange(self):
        """ผิดจริงยังส้ม และบอกว่าช่องขวาเขียนว่าอะไร + จุดต่าง (เจ้าของ 27 พ.ย. 2569 "Yes, show it")"""
        right = "ประธานหลักสูตร ศิลปศาสตรมหาบัณทิต สาขาวิชาการจัดการทรัพยากรมนุษย์ และองค์การสมมติ"     # ท แทน ฑ
        [item] = self._items("คณบดีบัณฑิตวิทยาลัย บัณฑิตวิทยาลัย " + right, right)
        self.assertEqual(item["found"], self.BASE + ' เขียนว่า "ศิลปศาสตรมหาบัณทิต สาขาวิชาการจัดการทรัพยากรมนุษย์'
                         ' และองค์การสมมติ" ต่างที่ "ทิ" ต้องเป็น "ฑิ"')
        self.assertEqual(item["expected"], f'ต้องแก้เป็น "{self.WANT_TH}"')
        self.assertEqual(item["rule_id"], "FRONT.COMMITTEE")
        self.assertNotIn("คณบดี", item["found"])                 # ยกจากช่องขวาเท่านั้น ไม่มีข้อความช่องซ้ายปน
        summary = checker_module._summary_sentence(item)
        self.assertIn('เขียนว่า "ศิลปศาสตรมหาบัณทิต', summary)
        self.assertIn(f'ต้องแก้เป็น "{self.WANT_TH}"', summary)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        english = i18n.tr_en(item["found"], pairs)
        self.assertTrue(english.startswith("The programme director box (bottom right) shows the wrong programme name;"
                                           ' it reads "ศิลปศาสตรมหาบัณทิต'), english)
        self.assertNotRegex(english.split('"')[-1], "[ก-๙]")       # ท้ายประโยค (จุดต่าง) แปลแล้ว ไม่เหลือคำไทย

    def test_the_quote_keeps_whole_words_and_drops_the_role(self):
        """หน้าต่างของ _closest_run ตัดกลางคำได้ — ยกมาทั้งคำ ไม่มี "ประธานหลักสูตร" ติดหน้า"""
        right = "ประธานหลักสูตรวิทยาศาสตรมหาบัณฑิต สาขาวิชาการจัดการทรัพยากรธรรมชาติและองค์กรสมมุติ"   # ต่างหลายจุด
        [item] = self._items(right, right)
        self.assertEqual(item["found"], self.BASE + ' เขียนว่า "วิทยาศาสตรมหาบัณฑิต'
                         ' สาขาวิชาการจัดการทรัพยากรธรรมชาติและองค์กรสมมุติ"')   # เกิน 2 จุด = เขียนว่า อย่างเดียว
        self.assertNotIn("ต่างที่", item["found"])

    def test_no_close_text_keeps_the_old_wording(self):
        for right in ("ประธานหลักสูตร มหาวิทยาลัยสมมติ", ""):
            [item] = self._items("คณบดีบัณฑิตวิทยาลัย " + right, right)
            self.assertEqual(item["found"], self.BASE, right)
            self.assertEqual(item["expected"], f'ต้องแก้เป็น "{self.WANT_TH}"')
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(self.BASE, pairs),
                         "The programme director box (bottom right) shows the wrong programme name")

    def test_an_english_misspelling_is_quoted(self):
        right = "Program Director Master of Science Program in Made-up Tropicel Things and Other Studies"
        [item] = self._items("Dean Faculty of Graduate Studies " + right, right, english=True)
        self.assertEqual(item["found"], self.BASE + ' เขียนว่า "Master of Science Program in Made-up Tropicel Things'
                         ' and Other Studies" ต่างที่ "Tropicel" ต้องเป็น "Tropical"')
        self.assertEqual(item["expected"],
                         'ต้องแก้เป็น "Master of Science Program in Made-up Tropical Things and Other Studies"')

    def test_an_english_quote_drops_the_role_and_faculty_words(self):
        """เล่มจริงพิมพ์ชื่อหลักสูตรขาด "Program" ต่อด้วยชื่อคณะ — ไม่ยก "Director" / ", Faculty" มาด้วย
        และจุดต่างใช้ตัวพิมพ์ตามเล่ม (ไม่ขึ้นตัวใหญ่หมด)"""
        right = ("Program Director Master of Science in Made-up Tropical Things and Other Studies,"
                 " Faculty of Made-up Things, Mahidol University")
        [item] = self._items("Dean Faculty of Graduate Studies " + right, right, english=True)
        self.assertEqual(item["found"], self.BASE + ' เขียนว่า "Master of Science in Made-up Tropical Things and Other'
                         ' Studies" ขาด "Program"')
        right = "Program Director Master of Science Program in Made-up Tropical Things and Other Study"
        [item] = self._items(right, right, english=True)
        self.assertTrue(item["found"].endswith('ต่างที่ "Study" ต้องเป็น "Studies"'), item["found"])

    # ---------- ง. ติ๊กชีททั้งสองส่วน ----------
    def test_an_end_matter_item_fixed_in_the_contents_too_ticks_both(self):
        """เจ้าของ 27 พ.ย. 2569 "กรณีที่เป็นหน้าควบแบบนี้ ควรต้องเพิ่มติ้กในส่วน ทั้งคู่ด้วย" """
        both = {"rule_id": "END.STRUCTURE", "part": "end_matter", "location": "รายการอ้างอิง ในสารบัญ (หน้า ฌ) และในเนื้อหา (หน้า 164)",
                "found": 'หัวข้อนี้ในเล่มเขียนว่า "เอกสารอ้างอิง"',
                "expected": 'ต้องแก้เป็น "รายการอ้างอิง" หรือ "บรรณานุกรม" ทั้งในสารบัญและในเนื้อหา'}
        self.assertEqual(checker_module.summary_section(both), "ส่วนท้ายเล่ม")
        self.assertEqual(checker_module.sheet_columns_of(both), {"Reference", "LoC"})
        toc_only = dict(both, location="รายการอ้างอิง ในสารบัญ (หน้า ฌ)",
                        expected='ต้องแก้เป็น "รายการอ้างอิง" หรือ "บรรณานุกรม" ในสารบัญ')
        self.assertEqual(checker_module.sheet_columns_of(toc_only), {"Reference", "LoC"})
        body_only = dict(both, location="รายการอ้างอิง ในเนื้อหา (หน้า 164)",
                         expected='ต้องแก้เป็น "รายการอ้างอิง" หรือ "บรรณานุกรม" ในเนื้อหา')
        self.assertEqual(checker_module.sheet_columns_of(body_only), {"Reference"})
        missing = {"rule_id": "END.STRUCTURE", "part": "end_matter", "location": "ส่วนท้ายเล่ม", "found": "ไม่พบหน้ารายการอ้างอิง",
                   "expected": "ต้องมีหน้ารายการอ้างอิง"}
        self.assertEqual(checker_module.sheet_columns_of(missing), {"Reference"})

    def test_a_contents_only_item_does_not_gain_a_second_tick(self):
        """ข้อที่แก้เฉพาะสารบัญ ("สารบัญ (…) กับ<ส่วน> (…)") ติ๊ก LoC อย่างเดียวเหมือนเดิม"""
        issue = {"rule_id": "FRONT.TOC_CONTENT", "part": "front_matter", "location": "สารบัญ (หน้า ฌ) กับรายการอ้างอิง (หน้า 164)",
                 "found": "เลขหน้าในสารบัญไม่ตรงกับหน้าจริง", "expected": 'ต้องแก้เป็น "164"'}
        self.assertNotEqual(checker_module.summary_section(issue), "ส่วนท้ายเล่ม")
        self.assertEqual(checker_module.sheet_columns_of(issue), {"LoC"})

    def test_an_english_programme_wrapped(self):
        bottom = ("Dean Faculty of Graduate Studies Program Director Master of Science Mahidol University"
                  " Program in Made-up Tropical Things Faculty of Graduate Studies and Other Studies")
        right = "Program Director Master of Science Program in Made-up Tropical Things and Other Studies"
        self.assertEqual(self._items(bottom, right, english=True), [])
        self.assertTrue(self._items(bottom, "", english=True))

    def test_the_signature_reader_keeps_wrapped_rows_on_the_right(self):
        """ช่องขวาตัดสามบรรทัด ช่องซ้ายสองบรรทัดอยู่แถวเดียวกัน — _right_box_words เก็บครบทั้งสามบรรทัดของช่องขวา"""
        def words(x0, top, text):
            out, x = [], x0
            for token in text.split():
                out.append({"text": token, "x0": x, "x1": x + 6 * len(token), "top": top, "bottom": top + 12})
                x += 6 * len(token) + 4
            return out
        band = (words(80, 700, "Dean") + words(330, 700, "Program Director")
                + words(70, 714, "Faculty of Graduate Studies") + words(320, 714, "Master of Science Program in")
                + words(340, 728, "Made-up Tropical Things") + words(350, 742, "and Other Studies"))
        right = " ".join(w["text"] for w in checker_module._right_box_words(band, 297))
        self.assertEqual(right, "Program Director Master of Science Program in Made-up Tropical Things and Other Studies")


class Update1173EnglishDegreePrefix(unittest.TestCase):
    """เล่มอังกฤษขาดแค่ "for the degree of" หน้าชื่อปริญญา = ส้ม FORM.DEGREE_PREFIX กติกาเดียวกับเล่มไทย 1.14
    (อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569 · ข้อมูลสมมติ)"""

    DEGREE = "Master of Science (Made-up Studies)"
    LEAD = "was submitted to the Faculty of Graduate Studies, Mahidol University"
    COVER_SENTENCE = "A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS FOR THE DEGREE OF"
    COVER_DEGREE = "MASTER OF SCIENCE (MADE-UP STUDIES)"

    def _sig(self, *middle):
        return NEWLINE.join(["Made-up Title of a Study", "Mr. Somchai Example", "Candidate",
                             *middle, "on October 1, 2026", "Thesis Advisory Committee"])

    def _template_items(self, page, thai_book=False):
        rep = checker_module.Report()
        checker_module._report_signature_template(rep, "หน้าลงนาม 1 (หน้า i)", page,
                                                  checker_module.SIGNATURE_TEMPLATE_EN, self.DEGREE, thai_book)
        return rep

    def test_only_the_prefix_missing_is_one_orange(self):
        rep = self._template_items(self._sig(self.LEAD, "Master of Science", "(Made-up Studies)"))
        self.assertEqual(rep.zones["RED"], [])
        [card] = rep.zones["ORANGE"]
        self.assertEqual(card["rule_id"], "FORM.DEGREE_PREFIX")
        self.assertEqual(card["location"], "หน้าลงนาม 1 (หน้า i)")
        self.assertEqual(card["found"], f'บรรทัดชื่อปริญญาไม่มีคำว่า "for the degree of" นำหน้า: "{self.DEGREE}"')
        self.assertEqual(card["expected"], f'บรรทัดนี้ต้องเป็น "for the degree of {self.DEGREE}" ตาม template')
        self.assertEqual(card["fix"], 'เติมคำว่า "for the degree of" หน้าชื่อปริญญา')
        [row] = rep.verification[0]["checks"]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(checker_module.sheet_columns_of(card), {"Cover"})
        # บรรทัดเดียวกันกับประโยคก็นับ
        rep = self._template_items(self._sig(f"{self.LEAD} {self.DEGREE}"))
        self.assertEqual((len(rep.zones["RED"]), len(rep.zones["ORANGE"])), (0, 1))

    def test_a_complete_sentence_has_no_item(self):
        rep = self._template_items(self._sig(self.LEAD, f"for the degree of {self.DEGREE}"))
        self.assertEqual((rep.zones["RED"], rep.zones["ORANGE"]), ([], []))

    def test_another_missing_word_stays_red(self):
        """ควบคุมเชิงลบ — ขาด "the" ด้วย / ขาด "for the" เหลือ "degree of" = แดงข้อ template เดิม ไม่มีส้ม"""
        for page in (self._sig("was submitted to Faculty of Graduate Studies, Mahidol University", self.DEGREE),
                     self._sig(self.LEAD, f"degree of {self.DEGREE}")):
            rep = self._template_items(page)
            self.assertEqual(rep.zones["ORANGE"], [], page)
            [card] = rep.zones["RED"]
            self.assertEqual(card["rule_id"], "FRONT.APPROVAL")

    def test_a_wrong_degree_stays_red(self):
        rep = self._template_items(self._sig(self.LEAD, "Master of Arts (Made-up Studies)"))
        self.assertEqual(rep.zones["ORANGE"], [])
        self.assertEqual([card["rule_id"] for card in rep.zones["RED"]], ["FRONT.APPROVAL"])

    def test_a_thai_book_is_not_this_rule(self):
        rep = self._template_items(self._sig(self.LEAD, self.DEGREE), thai_book=True)
        self.assertEqual(rep.zones["ORANGE"], [])

    def test_the_cover(self):
        cover = NEWLINE.join(["MADE-UP TITLE OF A STUDY", "MR. SOMCHAI EXAMPLE",
                              "A THESIS SUBMITTED IN PARTIAL FULFILLMENT", "OF THE REQUIREMENTS",
                              "MASTER OF SCIENCE", "(MADE-UP STUDIES)", "FACULTY OF GRADUATE STUDIES",
                              "MAHIDOL UNIVERSITY", "2026", "COPYRIGHT OF MAHIDOL UNIVERSITY"])
        missing = checker_module.english_degree_prefix_missing
        self.assertEqual(missing(cover, self.COVER_SENTENCE, self.COVER_DEGREE), self.COVER_DEGREE)
        full = cover.replace("OF THE REQUIREMENTS", "OF THE REQUIREMENTS FOR THE DEGREE OF")
        self.assertEqual(missing(full, self.COVER_SENTENCE, self.COVER_DEGREE), "")
        self.assertEqual(missing(cover.replace("OF THE REQUIREMENTS", "OF THE REQUIREMENT"),
                                 self.COVER_SENTENCE, self.COVER_DEGREE), "")
        self.assertEqual(missing(cover, self.COVER_SENTENCE, "MASTER OF ARTS (MADE-UP STUDIES)"), "")
        # หน้าปก: ส้มแทนแดง "ข้อความประเภทงาน" — เช็คก่อนหาข้อความที่ใกล้ที่สุดในลูปข้อความบังคับ
        source = inspect.getsource(checker_module.run_check)
        loop = source.split("for label, expected_text in missing_cover_items:", 1)[1]
        self.assertLess(loop.index("english_degree_prefix_missing("), loop.index("_best_cover_match("))
        self.assertIn('label == "ข้อความประเภทงาน"', loop.split("_best_cover_match(", 1)[0])

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en(f'บรรทัดชื่อปริญญาไม่มีคำว่า "for the degree of" นำหน้า: "{self.DEGREE}"', pairs),
                         f'The degree line does not start with "for the degree of": "{self.DEGREE}"')
        self.assertEqual(i18n.tr_en(f'บรรทัดชื่อปริญญาไม่มีคำว่า "FOR THE DEGREE OF" นำหน้า: "{self.COVER_DEGREE}"',
                                    pairs),
                         f'The degree line does not start with "FOR THE DEGREE OF": "{self.COVER_DEGREE}"')
        self.assertEqual(i18n.tr_en(f'บรรทัดนี้ต้องเป็น "for the degree of {self.DEGREE}" ตาม template', pairs),
                         f'This line must read "for the degree of {self.DEGREE}", as in the template')
        self.assertEqual(i18n.tr_en('เติมคำว่า "for the degree of" หน้าชื่อปริญญา', pairs),
                         'Add "for the degree of" before the degree name')
        self.assertEqual(i18n.tr_en(f'ไม่มีคำว่า "for the degree of" นำหน้า: {self.DEGREE}', pairs),
                         f'No "for the degree of" before the degree name: {self.DEGREE}')
        # ของเดิม (ไทย 1.14) ไม่เปลี่ยน
        self.assertEqual(i18n.tr_en('เติมคำว่า "ปริญญา" หน้าชื่อปริญญา', pairs),
                         'Add the word "ปริญญา" (degree) before the degree name')


class Update118AcknowledgementsOverOnePage(unittest.TestCase):
    """กิตติกรรมประกาศเกิน 1 หน้า = ส้มรอยืนยัน บอกช่วงหน้า · นับตามลำดับส่วน ไม่ใช่เลขหน้า
    (อัปเดต 1.18 เจ้าของ 1 ธ.ค. 2569 · ข้อมูลสมมติ)"""

    ROMAN = ("i", "ii", "iii", "iv", "v", "vi", "vii")
    NAME = "Somchai Example"
    COVER = NEWLINE.join(["MADE-UP TITLE OF A STUDY", "SOMCHAI EXAMPLE",
                          "A THESIS SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS FOR THE DEGREE OF",
                          "MASTER OF SCIENCE (MADE-UP STUDIES)", "FACULTY OF GRADUATE STUDIES", "MAHIDOL UNIVERSITY",
                          "2026", "COPYRIGHT OF MAHIDOL UNIVERSITY"])

    def _book(self, ack_pages=1, second_heading=None):
        def signature(committee):
            return ["Thesis", "MADE-UP TITLE OF A STUDY",
                    "was submitted to the Faculty of Graduate Studies, Mahidol University",
                    "for the degree of Master of Science (Made-up Studies)", "on October 1, 2026",
                    f"Thesis {committee} Committee", f"Mr. {self.NAME}", "Candidate"]
        thanks = "The author thanks the made-up advisors for their help."
        front = [signature("Advisory"), signature("Examination")]
        if ack_pages == 1:
            front.append(["ACKNOWLEDGEMENTS", thanks, self.NAME])
        else:
            front.append(["ACKNOWLEDGEMENTS", thanks])
            front.append(([second_heading] if second_heading else []) + ["More thanks to family.", self.NAME])
        front.append(["MADE-UP TITLE OF A STUDY", "M.Sc. (MADE-UP STUDIES)", "THESIS ADVISORY COMMITTEE: JANE DOE, Ph.D.",
                      "ABSTRACT", "This study looks at made-up things.", "KEY WORDS: MADE-UP / STUDY"])
        front.append(["TABLE OF CONTENTS", "ACKNOWLEDGEMENTS", "ABSTRACT (ENGLISH)", "CHAPTER I INTRODUCTION 1",
                      "REFERENCES 2", "BIOGRAPHY 3"])
        pages = [self.COVER] + [NEWLINE.join([self.ROMAN[k]] + lines) for k, lines in enumerate(front)]
        pages += [NEWLINE.join(["1", "CHAPTER I", "INTRODUCTION", "Made-up body text."]),
                  NEWLINE.join(["2", "REFERENCES", "Doe J. Made-up. 2020."]),
                  NEWLINE.join(["3", "BIOGRAPHY", f"NAME Mr. {self.NAME}"])]
        return pages

    @staticmethod
    def _issues(pages, approved=None):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_pages(pages))
            result = checker_module.run_check(str(path), approved or {}, "free")
        return [dict(issue, zone=zone) for zone in ("RED", "ORANGE", "YELLOW")
                for issue in result["issues_by_zone"].get(zone, [])]

    @staticmethod
    def _ack(issues):
        return [issue for issue in issues if issue.get("rule_id") == "FRONT.ACKNOWLEDGEMENTS"]

    def test_two_pages_is_one_orange_with_the_page_range(self):
        [item] = self._ack(self._issues(self._book(2)))
        self.assertEqual(item["zone"], "ORANGE")
        self.assertEqual(item["location"], "กิตติกรรมประกาศ (หน้า iii - iv)")
        self.assertEqual(str(item["found"]), "กิตติกรรมประกาศมี 2 หน้า (หน้า iii - iv)")
        self.assertEqual(item["expected"], "กิตติกรรมประกาศต้องไม่เกิน 1 หน้า")
        self.assertEqual(item["fix"], "ตัดเนื้อหาให้เหลือ 1 หน้า")
        self.assertEqual(self._ack(self._issues(self._book(1))), [])      # หน้าเดียว = ไม่มีข้อนี้

    def test_the_shifted_page_numbers_add_nothing_else(self):
        """ลำดับส่วน: เล่มเดียวกันที่กิตติกรรมประกาศยาว 2 หน้า (เลขหน้าส่วนนำเลื่อนไปหนึ่ง) ได้ข้อเดิมทุกข้อ + ส้มข้อนี้ข้อเดียว
        (ตำแหน่งของข้อเดิมเลื่อนตามเลขหน้าที่พิมพ์จริง)"""
        def shape(issues):
            return sorted((i["zone"], i.get("rule_id"), str(i.get("found"))) for i in issues
                          if i.get("rule_id") != "FRONT.ACKNOWLEDGEMENTS")
        self.assertEqual(shape(self._issues(self._book(2))), shape(self._issues(self._book(1))))

    def test_a_repeated_heading_on_the_second_page_still_counts(self):
        """หน้าที่สองพิมพ์หัวข้อซ้ำ — เดิม span_of หยุดที่หน้านั้น นับได้ 1 หน้าแล้วไม่แจ้ง · หัวข้อ "(continued)" ก็นับ"""
        for heading in ("ACKNOWLEDGEMENTS", "ACKNOWLEDGEMENTS (continued)"):
            [item] = self._ack(self._issues(self._book(2, heading)))
            self.assertEqual(str(item["found"]), "กิตติกรรมประกาศมี 2 หน้า (หน้า iii - iv)", heading)

    def test_the_author_on_the_second_page_is_found(self):
        """ชื่อผู้เขียนท้ายกิตติกรรมประกาศอ่านทั้งช่วงเดียวกัน — ชื่ออยู่หน้าที่สองที่พิมพ์หัวข้อซ้ำ ต้องไม่ขึ้นว่าไม่พบ"""
        issues = self._issues(self._book(2, "ACKNOWLEDGEMENTS"), {"student_name": f"Mr. {self.NAME}"})
        self.assertEqual([i for i in issues if i.get("rule_id") == "FRONT.ACK_AUTHOR"], [])

    def test_the_page_range_wording(self):
        span = checker_module.page_span_text
        self.assertEqual(span("หน้า iii", "หน้า iv"), "หน้า iii - iv")
        self.assertEqual(span("หน้า ค", "หน้า ง"), "หน้า ค - ง")
        self.assertEqual(span("หน้า iii", "หน้าไม่ระบุเลข (แผ่นที่ 6 ของไฟล์)"),
                         "หน้า iii ถึง หน้าไม่ระบุเลข (แผ่นที่ 6 ของไฟล์)")
        self.assertEqual(span("หน้า iii", "หน้า iii"), "หน้า iii")
        self.assertEqual(checker_module.ACK_LENGTH_ZONE, "ORANGE")
        self.assertEqual(checker_module.rule_zone("FRONT.ACKNOWLEDGEMENTS"), "ORANGE")

    def test_an_abstract_over_two_pages_stays_red(self):
        source = inspect.getsource(checker_module.run_check)
        branch = source.split('elif grp_pages:', 1)[1].split("if abs_th_drawn is not None:", 1)[0]
        self.assertIn('rep.add("RED", "front_matter", front_span_location(gname', branch)
        self.assertIn('"FRONT.ABSTRACT")', branch)

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("กิตติกรรมประกาศ (หน้า iii - iv)", "Acknowledgements (pages iii - iv)"),
                ("กิตติกรรมประกาศมี 2 หน้า (หน้า iii - iv)", "The acknowledgements take 2 pages (pages iii - iv)"),
                ("กิตติกรรมประกาศมี 2 หน้า (หน้า iii ถึง หน้าไม่ระบุเลข (แผ่นที่ 6 ของไฟล์))",
                 "The acknowledgements take 2 pages (page iii to page with no page number (sheet 6 of the file))"),
                ("กิตติกรรมประกาศต้องไม่เกิน 1 หน้า", "The acknowledgements must not exceed 1 page(s)"),
                ("ตัดเนื้อหาให้เหลือ 1 หน้า", "Shorten the content to 1 page(s)")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)
            self.assertIsNotNone(i18n.whole_rule(thai, pairs), thai)


class Update118PrintedReport(unittest.TestCase):
    """รายงานที่พิมพ์: ส่วนหัว + ข้อความสรุปเท่านั้น (อัปเดต 1.18 เจ้าของสั่ง 27 พ.ย. ยืนยัน 1 ธ.ค. 2569)"""

    HTML = (Path(__file__).resolve().parents[1] / "templates" / "report.html").read_text(encoding="utf-8")

    def _print_css(self):
        import re
        return "\n".join(re.findall(r"@media print \{(.*?)\n  \}", self.HTML, re.S))

    def test_only_the_header_and_the_summary_print(self):
        css = self._print_css()
        self.assertIn(".body > :not(.copybox) { display:none !important; }", css)
        self.assertIn(".copy-sum > button, .copy-hint, .copy-error { display:none !important; }", css)
        self.assertIn(".appver { display:none !important; }", css)
        # ส่วนหัว (.hero/.result-card) อยู่นอก .body จึงพิมพ์เสมอ · ทุกส่วนที่ต้องซ่อนเป็นลูกตรงของ .body
        page = self.HTML.split('<main class="page">', 1)[1]
        head, body = page.split('<div class="body">', 1)
        self.assertIn('<div class="hero">', head)
        self.assertIn('<section class="panel result-card">', head)
        for stat in ('id="stat-red"', 'id="stat-orange"', 'id="stat-yellow"'):
            self.assertIn(stat, head)
        for hidden in ('<section class="panel tone-blue">', '<section class="panel zone-panel', '<section class="panel tone-purple">',
                       '<section class="panel tone-lavender">', '<section class="panel tone-teal">',
                       '<section class="panel tone-slate">', '<div class="actions">', '<div class="sheet-row">',
                       '{% if sheet_enabled %}<p class="sheet-msg"'):
            self.assertIn("\n    " + hidden, body, hidden)            # ลูกตรงของ .body (ย่อหน้า 4 ช่อง)
        # กล่องสรุป: ข้อความสำหรับพิมพ์คือสำเนาที่ renderSummary เขียนทุกครั้ง (หลังกดปุ่ม/แนบข้อกำหนด/สลับภาษา)
        self.assertIn(".copy-print { display:block;", css)
        self.assertIn("printable.textContent = text;", self.HTML)

    def test_the_copyable_hint_is_its_own_span(self):
        summary = self.HTML.split('<summary class="copy-sum">', 1)[1].split("</summary>", 1)[0]
        self.assertIn('<span data-th="สรุปจุดที่ต้องแก้ + วิธีแก้" data-en="Summary of fixes">', summary)
        self.assertIn('<span class="copy-hint" data-th="(คัดลอกได้)" data-en="(copyable)">(คัดลอกได้)</span>', summary)
        for button in ('id="req-btn"', 'id="copy-btn"', 'id="sheet-btn"'):
            self.assertIn(button, summary)                                 # ปุ่มทุกปุ่มเป็นลูกตรงของ summary


class Update119AbstractCommitteeTitlesAndQualifications(unittest.TestCase):
    """รายชื่อคณะกรรมการที่ปรึกษาในบทคัดย่อ: คำนำหน้านาม · บทคัดย่อไทยไม่มี ":" · ชื่อที่ไม่มีคุณวุฒิ
    (อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569 · ข้อมูลสมมติ)"""

    TH_PAGE = NEWLINE.join(["ชื่อเรื่องสมมติ", "สมหญิง ตัวอย่าง 6500000 ABCD/M", "วท.ม. (สาขาสมมติ)",
                            "คณะกรรมการที่ ปรึกษาวิทยานิพนธ์ นางสาวมาลี ใจงาม, นางสาวสุดา ดีมาก,",
                            "นายสมชาย ใจดี", "บทคัดย่อ", "การศึกษานี้เป็นข้อความสมมติ"])
    EN_PAGE = NEWLINE.join(["MADE-UP TITLE", "SOMYING EXAMPLE 6500000 ABCD/M", "M.Sc. (MADE-UP)",
                            "THESIS ADVISORY COMMITTEE: MISS.MALEE JAINGAM, MISS.SUDA DEEMAK,",
                            "MR.SOMCHAI JAIDEE", "ABSTRACT", "This study is made-up text."])
    ADVISORY = ["มาลี ใจงาม", "สุดา ดีมาก", "สมชาย ใจดี"]

    def _run(self, pages, en=(), th=(), advisory=None):
        rep = checker_module.Report()
        checker_module._check_abstract_committees(
            rep, {"advisory": advisory if advisory is not None else self.ADVISORY}, list(en), list(th), pages,
            lambda i: f"หน้า {i}", "THESIS")
        return rep

    @staticmethod
    def _found(rep, zone="RED"):
        return [str(item["found"]) for item in rep.zones[zone]]

    def test_the_real_shape_gives_two_items_on_each_page(self):
        rep = self._run([self.TH_PAGE, self.EN_PAGE], en=[1], th=[0])
        self.assertEqual(sorted(self._found(rep)), sorted([
            'ชื่อกรรมการมีคำนำหน้านาม: "นางสาวมาลี ใจงาม", "นางสาวสุดา ดีมาก", "นายสมชาย ใจดี"',
            'ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: "นางสาวมาลี ใจงาม", "นางสาวสุดา ดีมาก", "นายสมชาย ใจดี"',
            'ชื่อกรรมการมีคำนำหน้านาม: "MISS.MALEE JAINGAM", "MISS.SUDA DEEMAK", "MR.SOMCHAI JAIDEE"',
            'ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: "MISS.MALEE JAINGAM", "MISS.SUDA DEEMAK", "MR.SOMCHAI JAIDEE"']))
        self.assertEqual(rep.zones["ORANGE"], [])                           # ไม่มีส้ม "สาขาวิชาต่อท้าย"
        self.assertFalse([f for f in self._found(rep) if "รายชื่อไม่ครบ" in f or "ตำแหน่งทางวิชาการ" in f])
        locations = {item["location"] for item in rep.zones["RED"]}
        self.assertEqual(locations, {"บทคัดย่อไทย (หน้า 0) รายชื่อคณะกรรมการที่ปรึกษา",
                                     "บทคัดย่ออังกฤษ (หน้า 1) รายชื่อคณะกรรมการที่ปรึกษา"})
        item = next(i for i in rep.zones["RED"] if "คำนำหน้านาม" in str(i["found"]))
        self.assertEqual(item["expected"], "รูปแบบต้องเป็นชื่อ-สกุลและคุณวุฒิเท่านั้น ไม่มีคำนำหน้านาม")
        self.assertEqual(item["fix"], "ลบคำนำหน้านามออก")
        self.assertEqual(item["rule_id"], "FRONT.ABSTRACT")
        self.assertEqual(checker_module.sheet_columns_of(item), {"Abstract"})
        item = next(i for i in rep.zones["RED"] if "ไม่มีคุณวุฒิ" in str(i["found"]))
        self.assertEqual(item["expected"], "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' ทุกคน")
        self.assertEqual(item["fix"], "เติมคุณวุฒิต่อท้ายชื่อกรรมการ")
        self.assertEqual(checker_module._corrected_value(item), "")          # สรุปพิมพ์ประโยคเต็ม

    def test_names_are_counted_right(self):
        """ค. ไม่มีคุณวุฒิคั่น — ลูกน้ำแยกชื่อ ("MISS." ไม่ใช่ตัวย่อคุณวุฒิ) · นับได้ 3 = ไม่มีข้อรายชื่อไม่ครบ"""
        for block in ("MISS.MALEE JAINGAM, MISS.SUDA DEEMAK, MR.SOMCHAI JAIDEE",
                      "นางสาวมาลี ใจงาม, นางสาวสุดา ดีมาก, นายสมชาย ใจดี",
                      "MALEE JAINGAM, SUDA DEEMAK, SOMCHAI JAIDEE"):
            names, degrees = checker_module.split_abstract_committee(block)
            self.assertEqual((len(names), degrees), (3, []), block)
            self.assertEqual(checker_module.abstract_committee_bare_subjects(block), [], block)

    def test_correct_lists_have_no_new_item(self):
        """ควบคุมเชิงลบ — คุณวุฒิอยู่ถูกแล้วทุกแบบ ต้องไม่มีข้อ "ไม่มีคุณวุฒิ" / "คำนำหน้านาม" """
        for block in ("SOMCHAI JAIDEE, Ph.D., SUDA DEEMAK, Dr.P.H., MANA RAKDEE, M.D., Ph.D.",
                      "สมชาย ใจดี, ปร.ด., สุดา ดีมาก, ว.ว. และ อ.ว.",
                      "SOMCHAI JAIDEE, Dr. rer. nat., SUDA DEEMAK, Ph.D",
                      "SOMCHAI JAIDEE, Doctor of Philosophy, SUDA DEEMAK, PhD",
                      "SOMCHAI JAIDEE, Ph.D. (MADE-UP STUDIES), SUDA DEEMAK, M.D.",
                      "SOMCHAI JAIDEE, Ph.D. Management Science, SUDA DEEMAK, Ph.D. Management"):
            people = checker_module.abstract_committee_people(block)
            self.assertEqual([n for n, q in people if not q], [], block)
            self.assertEqual([n for n, _q in people if checker_module.committee_name_prefixes(n)[0]], [], block)
        # คุณวุฒิเป็นตำแหน่ง (1.12) ไม่ใช่ "ไม่มีคุณวุฒิ"
        people = checker_module.abstract_committee_people("สมชาย ใจดี, รศ. ดร., สุดา ดีมาก, ผศ. ดร.")
        self.assertEqual([q for _n, q in people], [["รศ. ดร."], ["ผศ. ดร."]])

    def test_thai_ranks_without_qualifications(self):
        """เล่มจริงอีกเล่ม: ทุกคนมีตำแหน่งนำหน้า ไม่มีคุณวุฒิ และคนสุดท้ายเป็น "อ.ดร." (อาจารย์) — ไม่ใช่คุณวุฒิ "อ.ว." """
        page = NEWLINE.join(["คณะกรรมการที่ปรึกษาวิทยานิพนธ์ ผศ.ดร. มาลี ใจงาม, ผศ.ดร.สุดา ดีมาก,",
                             "รศ.ดร.มานะ รักดี, อ.ดร. สมชาย ใจดี", "บทคัดย่อ"])
        rep = self._run([page], th=[0], advisory=["มาลี ใจงาม", "สุดา ดีมาก", "มานะ รักดี", "สมชาย ใจดี"])
        names = '"ผศ.ดร. มาลี ใจงาม", "ผศ.ดร.สุดา ดีมาก", "รศ.ดร.มานะ รักดี", "อ.ดร. สมชาย ใจดี"'
        self.assertEqual(sorted(self._found(rep)), sorted([f"ชื่อกรรมการมีตำแหน่งทางวิชาการนำหน้า: {names}",
                                                           f"ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: {names}"]))
        self.assertEqual(rep.zones["ORANGE"], [])
        self.assertEqual(checker_module.abstract_committee_people("มานะ รักดี, ว.ว. และ อ.ว., สมชาย ใจดี, อ.ว."),
                         [("มานะ รักดี", ["ว.ว. และ อ.ว."]), ("สมชาย ใจดี", ["อ.ว."])])

    def test_honorific_and_rank_are_told_apart(self):
        prefixes = checker_module.committee_name_prefixes
        for name, want in (("นางสาวมาลี ใจงาม", (True, False)), ("นาง มาลี ใจงาม", (True, False)),
                           ("น.ส.มาลี ใจงาม", (True, False)), ("MR.SOMCHAI JAIDEE", (True, False)),
                           ("Mrs SUDA DEEMAK", (True, False)), ("MISS MALEE JAINGAM", (True, False)),
                           ("Ms. SUDA DEEMAK", (True, False)),
                           ("Asst. Prof. SOMCHAI JAIDEE", (False, True)), ("ผศ.ดร.สมชาย ใจดี", (False, True)),
                           ("นายแพทย์สมชาย ใจดี", (False, True)), ("Dr. MALEE JAINGAM", (False, True)),
                           ("นายดร.สมชาย ใจดี", (True, True)), ("SOMCHAI JAIDEE", (False, False)),
                           ("MISSAKA PERERA", (False, False)), ("นาวิน ใจดี", (False, False))):
            self.assertEqual(prefixes(name), want, name)

    def test_a_name_with_both_is_one_item(self):
        """ชื่อเดียวมีทั้งตำแหน่งและคำนำหน้านาม = ข้อตำแหน่งข้อเดียว วิธีแก้บอกให้ลบทั้งสองอย่าง · ชื่ออื่นที่มีแค่คำนำหน้านามแยกข้อ"""
        page = NEWLINE.join(["THESIS ADVISORY COMMITTEE: MR. Asst. Prof. SOMCHAI JAIDEE, Ph.D., MISS SUDA DEEMAK, M.Sc.",
                             "ABSTRACT"])
        rep = self._run([page], en=[0], advisory=[])
        ranks = [i for i in rep.zones["RED"] if "ตำแหน่งทางวิชาการ" in str(i["found"])]
        titles = [i for i in rep.zones["RED"] if "คำนำหน้านาม:" in str(i["found"])]
        self.assertEqual([str(i["found"]) for i in ranks],
                         ['ชื่อกรรมการมีตำแหน่งทางวิชาการนำหน้า: "MR. Asst. Prof. SOMCHAI JAIDEE"'])
        self.assertEqual(ranks[0]["fix"], "ลบตำแหน่งทางวิชาการและคำนำหน้านามนำหน้าชื่อออก")
        self.assertEqual([str(i["found"]) for i in titles], ['ชื่อกรรมการมีคำนำหน้านาม: "MISS SUDA DEEMAK"'])
        # ตำแหน่งอย่างเดียว = ถ้อยคำเดิมทุกตัวอักษร
        rep = self._run([NEWLINE.join(["THESIS ADVISORY COMMITTEE: Assoc. Prof. MANEE DEEJAI, Ph.D.", "ABSTRACT"])],
                        en=[0], advisory=[])
        [item] = rep.zones["RED"]
        self.assertEqual(item["fix"], "ลบตำแหน่งทางวิชาการนำหน้าชื่อออก")

    def test_a_rank_qualification_after_an_honorific_name_is_still_orange(self):
        """คุณวุฒิเป็นตำแหน่ง (1.12) — คนที่มีแค่คำนำหน้านามไม่ถูกตัดออกจากข้อส้มนั้น"""
        page = NEWLINE.join(["คณะกรรมการที่ปรึกษาวิทยานิพนธ์: นางมาลี ใจงาม, รศ. ดร.", "บทคัดย่อ"])
        rep = self._run([page], th=[0], advisory=[])
        self.assertTrue([i for i in rep.zones["ORANGE"] if i["rule_id"] == "FRONT.ABSTRACT_QUALIFICATION"])

    def test_the_heading_without_a_colon_is_read(self):
        self.assertEqual(checker_module.abstract_committee_block(self.TH_PAGE),
                         (False, "นางสาวมาลี ใจงาม, นางสาวสุดา ดีมาก, นายสมชาย ใจดี"))
        page = self.EN_PAGE.replace("COMMITTEE:", "COMMITTEE")
        self.assertEqual(checker_module.abstract_committee_block(page),
                         (True, "MISS.MALEE JAINGAM, MISS.SUDA DEEMAK, MR.SOMCHAI JAIDEE"))
        # ประโยคเนื้อความที่เอ่ยถึงคณะกรรมการกลางบรรทัด ไม่ใช่หัวข้อ
        self.assertIsNone(checker_module.abstract_committee_block(
            "บทคัดย่อ" + NEWLINE + "งานนี้ได้รับคำแนะนำจาก คณะกรรมการที่ปรึกษาวิทยานิพนธ์ ทุกท่าน"))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('ชื่อกรรมการมีคำนำหน้านาม: "MISS.MALEE JAINGAM", "MR.SOMCHAI JAIDEE"',
                 'These committee names have a personal title (Mr./Mrs./Miss/Ms.) before the name: '
                 '"MISS.MALEE JAINGAM", "MR.SOMCHAI JAIDEE"'),
                ("รูปแบบต้องเป็นชื่อ-สกุลและคุณวุฒิเท่านั้น ไม่มีคำนำหน้านาม",
                 "The format must contain only the name and qualification, with no personal title"),
                ("ลบคำนำหน้านามออก", "Remove the personal title"),
                ("ลบตำแหน่งทางวิชาการและคำนำหน้านามนำหน้าชื่อออก",
                 "Remove the academic rank and the personal title before the name"),
                ('ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: "นางสาวมาลี ใจงาม"',
                 'These committee names have no qualification after the name: "นางสาวมาลี ใจงาม"'),
                ("รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' ทุกคน", "Every member must be written as 'name surname, qualification'"),
                ("เติมคุณวุฒิต่อท้ายชื่อกรรมการ", "Add the qualification after each committee name")):
            self.assertEqual(i18n.tr_en(thai, pairs), english)
            self.assertIsNotNone(i18n.whole_rule(thai, pairs), thai)


class Update1191LeftHeadingsAndThaiSpacing(unittest.TestCase):
    """ชุดเฉลย 1.19.1 (เจ้าของ 1 ธ.ค. 2569 · ข้อมูลสมมติจำลองพิกัด — ไม่มีข้อความเล่มจริง)
    หัวบทบรรทัดเดียวชิดซ้ายขึ้นกลางหน้า · ย่อหน้าขึ้นต้น "บทที่ N" ไม่ใช่หัวบท · ข้อความก่อนบทที่ 1 · ช่องว่างจากการจัดกระจายไม่เป็นวรรค"""

    BODY = Update115OneLineChapterHeading.BODY
    row = staticmethod(Update115OneLineChapterHeading._row)

    def _page(self, *rows):
        words, chars = [], []
        for spec in rows:
            w, c = self.row(*spec)
            words += w
            chars += c
        return words, chars

    # ---------- หัวบทชิดซ้าย (ระดับหน้า) ----------
    # พื้นที่พิมพ์ 72–536 (บรรทัดเนื้อหา 58 ตัว × 8 จุด) · หัวบทชิดซ้ายสั้น จบก่อนขอบขวา
    FULL = (72, 300, "ก" * 58)

    def test_a_left_bold_short_heading_counts(self):
        left = set()
        words, chars = self._page(self.FULL, (72, 330, "บทที่ 2 การทบทวนสมมติ", 16.0, "THSarabunNew-Bold"),
                                  (72, 360, "2.1 หัวข้อสมมติ", 16.0, "THSarabunNew-Bold"))
        self.assertEqual(set(checker_module.styled_one_line_chapters(words, chars, left_aligned=left)), {2})
        self.assertEqual(left, {2})
        # ผู้เรียกเดิมที่ไม่ส่ง left_aligned ยังรับเฉพาะกึ่งกลาง (หัวบท 2 บรรทัด 1.17.1 ไม่เปลี่ยน)
        self.assertEqual(checker_module.styled_one_line_chapters(words, chars), {})

    def test_paragraph_lines_that_start_with_a_chapter_are_not_headings(self):
        """ย่อหน้าธรรมดาขึ้นต้น "บทที่ N ..." — ไม่หนา · ยาวถึงขอบขวา (หนาก็ไม่นับ) · สั้นแต่บรรทัดถัดไปไม่ใช่หัวข้อ N.x"""
        for rows in (
                [self.FULL, (72, 330, "บทที่ 2 ทบทวนวรรณกรรมสมมติและกรอบ", 16.0), (72, 360, "บทที่ 3 อธิบายวิธีสมมติ", 16.0)],
                [self.FULL, (72, 330, "บทที่ 4 " + "ข" * 50, 16.0, "THSarabunNew-Bold"), (72, 360, "ค" * 40, 16.0)],
                [self.FULL, (72, 330, "4.3 ตารางสรุปผลสมมติ บทที่ 4", 16.0, "THSarabunNew-Bold")]):
            left = set()
            words, chars = self._page(*rows)
            self.assertEqual(checker_module.styled_one_line_chapters(words, chars, left_aligned=left), {}, rows[1])
            self.assertEqual(left, set())

    def test_a_plain_left_heading_followed_by_its_first_section(self):
        """หัวบทที่พิมพ์ตัวธรรมดาขนาดเท่าเนื้อหา (เล่มจริงบทที่ 5) — รับเมื่อบรรทัดถัดไปขึ้นต้นด้วยหัวข้อ N.x ของบทเดียวกัน"""
        left = set()
        words, chars = self._page(self.FULL, (72, 330, "บทที่ 5 อภิปรายสมมติ", 16.0), (72, 360, "5.1 สรุปสมมติ", 16.0))
        self.assertEqual(set(checker_module.styled_one_line_chapters(words, chars, left_aligned=left)), {5})
        left = set()
        words, chars = self._page(self.FULL, (72, 330, "บทที่ 5 อภิปรายสมมติ", 16.0), (72, 360, "4.1 สรุปสมมติ", 16.0))
        self.assertEqual(checker_module.styled_one_line_chapters(words, chars, left_aligned=left), {})

    # ---------- ขึ้นหน้าใหม่: แถวหัวบทจริง · ข้อความก่อนบทที่ 1 ----------
    def test_the_real_heading_row_decides_new_page(self):
        rows = [(80.0, "บทที่ 2 ทบทวนวรรณกรรมสมมติ"), (200.0, "เนื้อหาสมมติบรรทัดหนึ่ง"),
                (250.0, "บทที่ 2 การทบทวนวรรณกรรมสมมติ")]
        head = {checker_module.norm("บทที่ 2 การทบทวนวรรณกรรมสมมติ")}
        self.assertFalse(checker_module.chapter_starts_mid_page(rows, 60, 2))          # แถวแรกที่เลขตรง = ย่อหน้า
        self.assertTrue(checker_module.chapter_starts_mid_page(rows, 60, 2, head))     # แถวหัวบทจริงอยู่กลางหน้า
        title = [(80.0, "ชื่อเรื่องสมมติภาษาไทยที่ยาวมาก" * 3), (120.0, "MADE-UP TITLE"), (160.0, "บทที่ 1 บทนำ")]
        self.assertEqual(checker_module.chapter_text_above(title, 60, 1), "ชื่อเรื่องสมมติภาษาไทยที่ยาวมาก" * 3)
        self.assertEqual(checker_module.chapter_text_above(title[2:], 60, 1), "")
        short = checker_module._short_quote("ชื่อเรื่อง สมมติ " * 8)
        self.assertTrue(short.endswith("…") and len(short) <= 61, short)

    def _run(self, chapter_pages):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True),
               (72, 740, "CHAPTER 1 INTRODUCTION 1", 12, False), (72, 724, "CHAPTER 2 METHODS 2", 12, False)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines([toc, *chapter_pages]))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def _body(self, y, n=3):
        return [(72, y - 16 * k, self.BODY, 12, False) for k in range(n)]

    def test_a_book_with_left_headings_and_a_title_before_chapter_one(self):
        chapter1 = [(300, 800, "1", 12, False), (200, 720, "MADE-UP TITLE OF A STUDY", 12, True),
                    (72, 690, "CHAPTER 1 INTRODUCTION", 12, True), (72, 674, "1.1 Background", 12, True), *self._body(650)]
        chapter2 = [(300, 800, "2", 12, False), *self._body(770),
                    (72, 700, "CHAPTER 2 METHODS", 12, True), (72, 684, "2.1 Design", 12, True), *self._body(660)]
        issues = self._run([chapter1, chapter2])
        self.assertFalse([i for i in issues if i["rule_id"] == "FRONT.TOC" and "บท" in str(i["found"])], issues)
        new_page = {i["location"]: (str(i["found"]), i["expected"], i["fix"])
                    for i in issues if i["rule_id"] == "BODY.CHAPTER_NEW_PAGE"}
        self.assertEqual(new_page["บทที่ 1 (หน้า 1)"],
                         ('มีข้อความอื่นอยู่ก่อนหัวบทที่ 1 บนหน้าเดียวกัน: "MADE-UP TITLE OF A STUDY"',
                          "หัวบทที่ 1 ต้องเป็นข้อความแรกของหน้า", "ลบข้อความที่อยู่ก่อนหัวบท"))
        self.assertEqual(new_page["บทที่ 2 (หน้า 2)"][0],
                         "บทที่ 2 ขึ้นต่อจากเนื้อหาของบทก่อนในหน้าเดียวกัน ไม่ได้ขึ้นหน้าใหม่")
        [orange] = [i for i in issues if i["rule_id"] == "BODY.CHAPTER_HEADING_LINES"]
        self.assertEqual(str(orange["found"]),
                         'หัวบทเขียน "CHAPTER N" กับชื่อบทในบรรทัดเดียวกัน และชิดซ้าย ไม่อยู่กึ่งกลาง')
        self.assertEqual(orange["location"], "หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 2)")
        self.assertEqual(orange["expected"], 'ตาม template "CHAPTER N" กับชื่อบทต้องแยกเป็น 2 บรรทัด และอยู่กึ่งกลางหน้า')

    def test_the_orange_wording_for_some_left_headings(self):
        rep = checker_module.Report()
        checker_module._report_one_line_headings(rep, [(1, False, False), (2, False, True), (3, False, False)])
        [item] = rep.zones["ORANGE"]
        self.assertEqual(str(item["found"]),
                         'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน (บทที่ 2 ชิดซ้าย ไม่อยู่กึ่งกลาง)')
        rep = checker_module.Report()
        checker_module._report_one_line_headings(rep, [(1, False), (2, False)])          # รูปเดิม 1.15
        self.assertEqual(str(rep.zones["ORANGE"][0]["found"]), 'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน')

    # ---------- ช่องว่างกลางคำไทย ----------
    @staticmethod
    def _chars(spec, size=16.0):
        """spec = [(ตัวอักษร, ระยะห่างจากตัวก่อนหน้า)] — อักษรกว้าง 7 จุด · ' ' = glyph ช่องว่างจริงกว้าง 4 จุด"""
        out, x = [], 72.0
        for text, gap in spec:
            x += gap
            width = 4.0 if text == " " else 7.0
            out.append({"text": text, "x0": x, "x1": x + width, "top": 100.0, "bottom": 116.0, "size": size})
            x += width
        return out

    def test_a_distributed_gap_is_not_a_space(self):
        """ช่องห่าง 1.37 จุดจากการจัดกระจายแบบไทย (เล่มจริง) ไม่เป็นวรรค · glyph ช่องว่างจริงเป็นวรรค"""
        line = self._chars([("ก", 0), ("ข", 1.37), ("ค", 0.2), (" ", 0), ("ง", 0), ("จ", 1.37)])
        self.assertEqual(checker_module._compose_thai_line(line), "กขค งจ")
        # glyph ช่องว่างที่เหลื่อมอักษรข้าง ๆ (บรรทัดบีบ) ก็ยังนับ
        squeezed = self._chars([("ก", 0), ("ข", 0.3), (" ", -1.0), ("ค", -1.0)])
        self.assertEqual(checker_module._compose_thai_line(squeezed), "กข ค")

    def test_gaps_without_space_glyphs(self):
        # บรรทัดที่ไฟล์ไม่มี glyph ช่องว่างเลย: เว้นเมื่อห่างเกิน 0.12 เท่าของขนาด (16 จุด = 1.92)
        self.assertEqual(checker_module._compose_thai_line(self._chars([("ก", 0), ("ข", 1.37), ("ค", 3.0)])), "กข ค")
        # บรรทัดที่มี glyph: ช่องคอลัมน์กว้าง (ชื่อสองคอลัมน์) ยังแยกคำ
        columns = self._chars([("ก", 0), (" ", 0), ("ข", 0), ("ค", 40.0), ("ง", 1.37)])
        self.assertEqual(checker_module._compose_thai_line(columns), "ก ข คง")


class Update1202OneLineHeadingsNameEachChapter(unittest.TestCase):
    """ส้มหัวบทบรรทัดเดียวบอกบทและหน้า (อัปเดต 1.20.2 เจ้าของ 1 ธ.ค. 2569 "สามารถระบุ ตำแหน่งได้ไหม เช่นบทไหนบ้าง")
    ยังข้อเดียวต่อเล่ม (1.15) · ตำแหน่งบอกเฉพาะบทที่เข้าข้อ · หน้าไม่ระบุเลขใช้รูปเดิมของ page_ref"""

    def _item(self, heads):
        rep = checker_module.Report()
        checker_module._report_one_line_headings(rep, heads)
        [item] = rep.zones["ORANGE"]
        return item

    HEADS = [(1, False, False, "หน้า 1"), (2, False, False, "หน้า 6"), (3, False, False, "หน้า 17"),
             (4, False, False, "หน้า 20"), (5, False, False, "หน้า 30")]

    def test_the_location_names_every_chapter_and_page(self):
        item = self._item(self.HEADS)
        self.assertEqual(item["location"], "หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 6), บทที่ 3 (หน้า 17), "
                                           "บทที่ 4 (หน้า 20), บทที่ 5 (หน้า 30)")
        self.assertEqual(item["found"], 'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน')
        # เฉพาะบทที่เข้าข้อ · เรียงตามเลขบท · หน้าไม่ระบุเลข
        item = self._item([(4, True, False, "หน้า 20"), (2, True, False, "หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)")])
        self.assertEqual(item["location"], "หัวบทในเนื้อหา: บทที่ 2 (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)), บทที่ 4 (หน้า 20)")
        self.assertIn('"CHAPTER N"', item["found"])

    def test_left_aligned_chapters_are_still_named(self):
        heads = [h[:2] + (h[0] == 2,) + h[3:] for h in self.HEADS]
        self.assertEqual(self._item(heads)["found"],
                         'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน (บทที่ 2 ชิดซ้าย ไม่อยู่กึ่งกลาง)')
        heads = [h[:2] + (True,) + h[3:] for h in self.HEADS]
        self.assertEqual(self._item(heads)["found"],
                         'หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน และชิดซ้าย ไม่อยู่กึ่งกลาง')

    def test_the_english_report_translates_the_whole_item(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 6), บทที่ 3 (หน้า 17)",
                 "Chapter headings in the body: Chapter 1 (page 1), Chapter 2 (page 6), Chapter 3 (page 17)"),
                ("หัวบทในเนื้อหา: บทที่ 2 (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)), บทที่ 4 (หน้า 20)",
                 "Chapter headings in the body: Chapter 2 (page with no page number (sheet 9 of the file)), Chapter 4 (page 20)"),
                ('หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน (บทที่ 2, 4 ชิดซ้าย ไม่อยู่กึ่งกลาง)',
                 'The chapter heading has "บทที่ N" and the chapter title on the same line (chapter 2, 4 aligned left instead of centred)'),
                ('หัวบทเขียน "CHAPTER N" กับชื่อบทในบรรทัดเดียวกัน และชิดซ้าย ไม่อยู่กึ่งกลาง',
                 'The chapter heading has "CHAPTER N" and the chapter title on the same line, aligned left instead of centred')):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)            # กฎเต็มประโยค ไม่พึ่งเศษคำ
            self.assertEqual(i18n.tr_en(thai, pairs), english)

    def test_the_summary_line_carries_the_full_location(self):
        rep = checker_module.Report()
        checker_module._report_one_line_headings(rep, self.HEADS)
        [item] = rep.zones["ORANGE"]
        sentence = checker_module._summary_sentence(dict(item, zone="ORANGE"))
        self.assertTrue(sentence.startswith("หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 6), บทที่ 3 (หน้า 17), "
                                            "บทที่ 4 (หน้า 20), บทที่ 5 (หน้า 30)"), sentence)
        self.assertIn('หัวบทเขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน', sentence)


class Update1204TocChapterNumberOnItsOwnLine(unittest.TestCase):
    """สารบัญเขียนเลขบทแยกบรรทัด "บทที่ 1" / "บทนำ ...... 1" (อัปเดต 1.20.4 เจ้าของ 2 ธ.ค. 2569
    "ส่วนสารบัญ ระบบไม่สามารถอ่านชื่อบทได้เนื่องจากบรรทัด … ควรแก้ไขให้รองรับกรณีแบบนี้ด้วย") · ข้อมูลสมมติ"""

    def test_the_two_lines_become_one_entry(self):
        split = checker_module.toc_split_chapter
        self.assertEqual(split("บทที่ 1", "บทนำ 1"), "บทที่ 1 บทนำ 1")
        self.assertEqual(split("บทที่ 5", "การอภิปรายผลสมมติ 63"), "บทที่ 5 การอภิปรายผลสมมติ 63")
        self.assertEqual(split("CHAPTER 2", "METHODS 7"), "CHAPTER 2 METHODS 7")
        self.assertEqual(split("CHAPTER II", "LITERATURE REVIEW 7"), "CHAPTER II LITERATURE REVIEW 7")
        self.assertEqual(split("บทที่ 2", "ทบทวนวรรณกรรมสมมติและ"), "บทที่ 2 ทบทวนวรรณกรรมสมมติและ")   # ชื่อยาวตัดบรรทัด

    def test_the_old_bare_chapter_cases_are_left_alone(self):
        """ข้อเดิม "สารบัญมีแค่เลขบท": บรรทัดถัดไปเป็นหัวข้อย่อย บทอื่น ส่วนอื่นของเล่ม · บรรทัดที่มีเลขหน้าแล้ว · มีชื่อบทอยู่แล้ว"""
        split = checker_module.toc_split_chapter
        for line, following in (("บทที่ 1", "1.1 ความเป็นมาสมมติ 1"), ("บทที่ 3", "บทที่ 4"), ("CHAPTER 6", "REFERENCES 100"),
                                ("บทที่ 6", "บรรณานุกรม 74"), ("CHAPTER 2", "LIST OF TABLES"), ("CHAPTER 2 15", "METHODS 15"),
                                ("บทที่ 1 บทนำ 1", "บทที่ 2"), ("บทที่ 1", ""), ("1.1 ความเป็นมา 1", "บทนำ 1")):
            self.assertEqual(split(line, following), "", (line, following))
            # ข้อเดิมยังนับเป็นบรรทัดเลขบทเปล่าเหมือนเดิม
        self.assertEqual(checker_module.toc_bare_chapter("บทที่ 1", "1.1 ความเป็นมาสมมติ 1"), 1)
        self.assertEqual(checker_module.toc_bare_chapter("CHAPTER 6", "REFERENCES 100"), 6)

    # ---------- ทั้งเล่ม (PDF สมมติ เล่มอังกฤษ — ตัวอักษรในไฟล์สมมติเป็นละติน) ----------
    BODY = Update115OneLineChapterHeading.BODY

    def _run(self, toc_rows, chapters=(("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS"))):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True)]
        toc += [(72, 740 - 16 * k, text, 12, False) for k, text in enumerate(toc_rows)]
        pages = [toc]
        for number, (head, title) in enumerate(chapters, start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, "free")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    @staticmethod
    def _toc_items(issues):
        # ข้อส้มรูปแบบสารบัญ (FRONT.TOC_CHAPTER_LINES อัปเดต 1.21) แยกตรวจใน Update121 — ที่นี่ดูเรื่องอ่านรายการบทได้
        return [(i["rule_id"], str(i["found"])) for i in issues
                if i["rule_id"].startswith("FRONT.TOC") and i["rule_id"] != "FRONT.TOC_CHAPTER_LINES"]

    def test_a_book_whose_contents_split_the_chapter_number(self):
        issues = self._run(["CHAPTER 1", "INTRODUCTION 1", "CHAPTER 2", "METHODS 2"])
        self.assertEqual(self._toc_items(issues), [])                       # ไม่มี "ไม่พบรายการบทในสารบัญ"
        # รูปเดิมบรรทัดเดียวได้ผลเท่ากัน (ควบคุม)
        self.assertEqual(self._toc_items(self._run(["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 2"])), [])

    def test_the_titles_are_still_compared_with_the_body(self):
        """อ่านชื่อบทจากบรรทัดถัดไปจริง — ชื่อที่ไม่ตรงกับเนื้อหายังแจ้ง (เล่มจริง: "การอภิปรายผล" กับ "อภิปรายผล")"""
        issues = self._run(["CHAPTER 1", "INTRODUCTION 1", "CHAPTER 2", "RESEARCH METHODS 2"])
        items = self._toc_items(issues)
        self.assertTrue(items, issues)
        self.assertFalse([found for _rule, found in items if "ไม่พบรายการบทในสารบัญ" in found], items)
        self.assertTrue([found for _rule, found in items if "METHODS" in found], items)

    def test_a_long_title_wrapped_over_two_lines(self):
        issues = self._run(["CHAPTER 1", "INTRODUCTION 1", "CHAPTER 2", "RESEARCH DESIGN AND", "METHODS 2"],
                           chapters=(("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "RESEARCH DESIGN AND METHODS")))
        self.assertEqual(self._toc_items(issues), [])

    def test_numbers_followed_by_subsections_are_still_bare(self):
        """ควบคุมเชิงลบ — บรรทัดถัดไปเป็นหัวข้อย่อย = ข้อเดิม "ชื่อบทในสารบัญมีเพียงเลขบท" ถ้อยคำเดิม"""
        issues = self._run(["CHAPTER 1", "1.1 Background 1", "CHAPTER 2", "2.1 Design 2"])
        self.assertTrue([found for _rule, found in self._toc_items(issues)
                         if found.startswith("ชื่อบทในสารบัญมีเพียงเลขบท")], issues)


class Update121TocSplitLinesAndFreeTitles(unittest.TestCase):
    """อัปเดต 1.21 (เจ้าของ 2 ธ.ค. 2569) · ข้อมูลสมมติ
    "การที่ชื่อบทในหน้าสารบัญแบ่งออกเป็น 2 บรรทัดตามกรณีนี้ ให้แจ้งสีส้มไว้ก่อน" → FRONT.TOC_CHAPTER_LINES ส้ม ข้อเดียวต่อสารบัญ ทุกโหมด
    "ส่วนการที่ชื่อบทไม่ตรงกันในเล่ม สำหรับกลุ่มที่ตรวจด้วยเงื่อนไข free ให้ส้มก่อน" → ชื่อบทสารบัญ↔เนื้อหา โหมด free ส้ม · strict แดง"""

    BODY = Update115OneLineChapterHeading.BODY

    def _run(self, toc_pages, chapters=(("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS")), mode="free"):
        import tempfile
        pages = []
        for label, head, rows in toc_pages:
            toc = [(300, 800, label, 12, False), (230, 770, head, 12, True)]
            toc += [(72, 740 - 16 * k, text, 12, False) for k, text in enumerate(rows)]
            pages.append(toc)
        for number, (head, title) in enumerate(chapters, start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, mode)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    SPLIT = [("iii", "TABLE OF CONTENTS", ["CHAPTER 1", "INTRODUCTION 1", "CHAPTER 2", "METHODS 2"])]

    @staticmethod
    def _lines(issues):
        return [i for i in issues if i["rule_id"] == "FRONT.TOC_CHAPTER_LINES"]

    # ---------- ข้อ 1 สารบัญเขียนเลขบทแยกบรรทัด ----------
    def test_one_orange_item_for_the_contents(self):
        for mode in ("free", "strict"):
            [item] = self._lines(self._run(self.SPLIT, mode=mode))
            self.assertEqual(item["zone"], "ORANGE", mode)
            self.assertEqual(item["location"], "สารบัญ (หน้า iii): บทที่ 1, บทที่ 2")
            self.assertEqual(item["found"], 'ในสารบัญ เลขบท ("CHAPTER N") กับชื่อบทถูกแยกไว้คนละบรรทัด')
            self.assertEqual(item["expected"], 'ตาม template สารบัญต้องเขียนเลขบท ชื่อบท และเลขหน้าไว้ในบรรทัดเดียวกัน '
                                               '(เช่น "CHAPTER 1 INTRODUCTION ..... 1")')
            self.assertEqual(item["fix"], 'ย้ายชื่อบทขึ้นไปต่อท้าย "CHAPTER N" ให้อยู่บรรทัดเดียวกัน')
            # expected ไม่ลงท้ายด้วยเครื่องหมายคำพูด — ข้อความสรุปใช้ประโยคเต็ม ไม่ตัดเหลือแค่ตัวอย่าง
            self.assertEqual(checker_module._corrected_value(item), "")
            sentence = checker_module._summary_sentence(item)
            self.assertIn("ตาม template สารบัญต้องเขียนเลขบท ชื่อบท และเลขหน้าไว้ในบรรทัดเดียวกัน", sentence)
        self.assertEqual(__import__("ethesis_rules").RULE_CATALOG["FRONT.TOC_CHAPTER_LINES"]["failure_zone"], "ORANGE")

    def test_only_the_split_chapters_are_named(self):
        issues = self._run([("iii", "TABLE OF CONTENTS", ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2", "METHODS 2"])])
        [item] = self._lines(issues)
        self.assertEqual(item["location"], "สารบัญ (หน้า iii): บทที่ 2")
        # สารบัญบรรทัดเดียวตาม template = ไม่มีข้อนี้ · ตามด้วยหัวข้อย่อย = ข้อเดิม "มีเพียงเลขบท" ไม่ใช่ข้อนี้
        self.assertEqual(self._lines(self._run([("iii", "TABLE OF CONTENTS",
                                                 ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 2"])])), [])
        self.assertEqual(self._lines(self._run([("iii", "TABLE OF CONTENTS",
                                                 ["CHAPTER 1", "1.1 Background 1", "CHAPTER 2", "2.1 Design 2"])])), [])

    def test_every_contents_page_is_named(self):
        issues = self._run([("iii", "TABLE OF CONTENTS", ["ACKNOWLEDGEMENTS ii", "CHAPTER 1", "INTRODUCTION 1"]),
                            ("iv", "TABLE OF CONTENTS (Cont.)", ["CHAPTER 2", "METHODS 2", "REFERENCES 3"])])
        [item] = self._lines(issues)
        self.assertEqual(item["location"], "สารบัญ (หน้า iii และ หน้า iv): บทที่ 1, บทที่ 2")

    def test_the_wording_for_a_thai_book_and_the_english_report(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('_english = all(norm(printed).startswith("CHAPTER")', source)
        self.assertIn('"CHAPTER 1 INTRODUCTION ..... 1" if _english else "บทที่ 1 บทนำ ..... 1"', source)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("สารบัญ (หน้า ช): บทที่ 1, บทที่ 2, บทที่ 3", "Table of contents (page ช): Chapter 1, Chapter 2, Chapter 3"),
                ("สารบัญ (หน้า ช และ หน้า ซ): บทที่ 5, บทที่ 6", "Table of contents (page ช and page ซ): Chapter 5, Chapter 6"),
                ("สารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 8 ของไฟล์)): บทที่ 1",
                 "Table of contents (page with no page number (sheet 8 of the file)): Chapter 1"),
                ('ในสารบัญ เลขบท ("บทที่ N") กับชื่อบทถูกแยกไว้คนละบรรทัด',
                 'In the table of contents, the chapter number ("บทที่ N") and the chapter title are on separate lines'),
                ('ตาม template สารบัญต้องเขียนเลขบท ชื่อบท และเลขหน้าไว้ในบรรทัดเดียวกัน (เช่น "บทที่ 1 บทนำ ..... 1")',
                 'As in the template, the table of contents must give the chapter number, the chapter title and the page '
                 'number on the same line (e.g. "บทที่ 1 บทนำ ..... 1")'),
                ('ตาม template สารบัญต้องเขียนเลขบท ชื่อบท และเลขหน้าไว้ในบรรทัดเดียวกัน (เช่น "CHAPTER 1 INTRODUCTION ..... 1")',
                 'As in the template, the table of contents must give the chapter number, the chapter title and the page '
                 'number on the same line (e.g. "CHAPTER 1 INTRODUCTION ..... 1")'),
                ('ย้ายชื่อบทขึ้นไปต่อท้าย "บทที่ N" ให้อยู่บรรทัดเดียวกัน',
                 'Move the chapter title up to follow "บทที่ N" on the same line')):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertEqual(i18n.tr_en(thai, pairs), english)

    def test_the_sheet_ticks_the_contents_column_once_confirmed(self):
        [item] = self._lines(self._run(self.SPLIT))
        self.assertEqual(checker_module.sheet_columns_of(item), {"LoC"})
        self.assertEqual(checker_module.summary_section(item), "สารบัญ")

    # ---------- ข้อ 2 ชื่อบทไม่ตรงกัน โหมด free = ส้ม ----------
    def test_a_title_mismatch_is_orange_in_free_mode(self):
        toc = [("iii", "TABLE OF CONTENTS", ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 RESEARCH METHODS 2"])]
        titles = [i for i in self._run(toc) if i["rule_id"] == "FRONT.TOC"]
        self.assertTrue(titles)
        self.assertEqual({i["zone"] for i in titles}, {"ORANGE"}, titles)
        self.assertTrue(all("ชื่อบท" in str(i["found"]) for i in titles), titles)

    def test_the_chapter_count_stays_red_in_free_mode(self):
        toc = [("iii", "TABLE OF CONTENTS", ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 2", "CHAPTER 3 RESULTS 3"])]
        counts = [i for i in self._run(toc) if i["rule_id"] == "FRONT.TOC" and "สารบัญมี 3 บท" in str(i["found"])]
        self.assertEqual([i["zone"] for i in counts], ["RED"])

    def test_strict_mode_keeps_red(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('_toc_title_zone = TOC_TITLE_FREE_ZONE if chapters_mode == "free" else "RED"', source)
        self.assertEqual(source.count("rep.add(_toc_title_zone,"), 2)       # ข้อชื่อไม่ตรงทั้งสองรูป
        toc = [("iii", "TABLE OF CONTENTS", ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 RESEARCH METHODS 2"])]
        strict = [i for i in self._run(toc, mode="strict") if i["rule_id"] in ("FRONT.TOC", "BODY.OPTION1")]
        self.assertTrue(strict)
        self.assertEqual({i["zone"] for i in strict}, {"RED"}, strict)


class Update121LongTocTitles(unittest.TestCase):
    """ชื่อบทยาวในสารบัญต่อ 1-2 บรรทัด ไม่ใช่ "เลขบทแยกบรรทัด" (อัปเดต 1.21 เจ้าของ 2 ธ.ค. 2569
    "หากชื่อบทยาวมากจนเกิน 1-2 บรรทัด มันจะแจ้งไหม ซึ่งถ้าแบบนั้นก็ไม่ผิด") · ข้อมูลสมมติ
    ไม่มีส้ม FRONT.TOC_CHAPTER_LINES · อ่านชื่อเต็ม (ไม่มีข้อชื่อไม่ตรงเมื่อรวมแล้วตรงเนื้อหา) · เลขหน้าบรรทัดสุดท้าย (ไม่มี "ไม่มีเลขหน้า")"""

    BODY = Update115OneLineChapterHeading.BODY

    def _run(self, toc_rows, chapter2_title, mode="free"):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True)]
        toc += [(72, 740 - 16 * k, text, 12, False) for k, text in enumerate(["CHAPTER 1 INTRODUCTION 1", *toc_rows])]
        pages = [toc]
        for number, (head, titles) in enumerate((("CHAPTER 1", ["INTRODUCTION"]), ("CHAPTER 2", chapter2_title)), start=1):
            rows = [(300, 800, str(number), 12, False), (255, 770, head, 14, True)]
            rows += [(150, 752 - 18 * k, t, 14, True) for k, t in enumerate(titles)]
            rows += [(72, 680 - 16 * k, self.BODY, 12, False) for k in range(3)]
            pages.append(rows)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, mode)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if i["rule_id"].startswith("FRONT.TOC")]

    LONG = "RESEARCH DESIGN AND METHODS OF THE MADE-UP STUDY IN A SMALL MADE-UP TOWN"

    def test_a_title_that_runs_on_for_one_or_two_lines(self):
        for toc_rows in (["CHAPTER 2 RESEARCH DESIGN AND METHODS OF THE", "MADE-UP STUDY IN A SMALL MADE-UP TOWN 2"],
                         ["CHAPTER 2 RESEARCH DESIGN AND METHODS", "OF THE MADE-UP STUDY IN A", "SMALL MADE-UP TOWN 2"]):
            for body in ([self.LONG], ["RESEARCH DESIGN AND METHODS OF THE MADE-UP", "STUDY IN A SMALL MADE-UP TOWN"]):
                for mode in ("free", "strict"):
                    self.assertEqual(self._run(toc_rows, body, mode), [], (toc_rows, body, mode))

    def test_the_page_number_on_the_first_line(self):
        """เลขหน้าอยู่บรรทัดแรก ชื่อบทต่อบรรทัดถัดไปไม่มีเลขหน้า — บรรทัดต่อไม่เป็นรายการใหม่ ไม่ "ไม่มีเลขหน้า" """
        for toc_rows in (["CHAPTER 2 RESEARCH DESIGN AND METHODS OF THE 2", "MADE-UP STUDY IN A SMALL MADE-UP TOWN"],
                         ["CHAPTER 2 RESEARCH DESIGN AND METHODS 2", "OF THE MADE-UP STUDY IN A", "SMALL MADE-UP TOWN"]):
            self.assertEqual(self._run(toc_rows, [self.LONG]), [], toc_rows)

    def test_a_long_title_that_really_differs_is_still_reported(self):
        items = self._run(["CHAPTER 2 RESEARCH DESIGN AND METHODS", "OF THE MADE-UP STUDY IN A", "BIG MADE-UP CITY 2"],
                          [self.LONG])
        self.assertTrue([i for i in items if i["rule_id"] == "FRONT.TOC" and "ชื่อบท" in str(i["found"])], items)
        self.assertFalse([i for i in items if i["rule_id"] in ("FRONT.TOC_CHAPTER_LINES", "FRONT.TOC_PAGE_REF")], items)

    def test_thai_titles_at_the_reader_level(self):
        """PDF สมมติพิมพ์ได้แค่อักษรละติน — ไทยทดสอบที่ตัวอ่านโดยตรง (บรรทัดตามที่ตัวอ่านเห็นหลังตัดจุดนำ)"""
        overflow, joined = checker_module.toc_title_overflow, checker_module.toc_title_joined
        split = checker_module.toc_split_chapter
        # เลขหน้าบรรทัดแรก ชื่อต่อบรรทัดถัดไป (ตัวอย่างของเจ้าของ)
        first = "บทที่ 2 การทบทวนวรรณกรรม แนวคิด ทฤษฎี และงานวิจัย 7"
        rest = "ที่เกี่ยวข้องกับการพัฒนาระบบสมมติ"
        body = "การทบทวนวรรณกรรม แนวคิด ทฤษฎี และงานวิจัยที่เกี่ยวข้องกับการพัฒนาระบบสมมติ"
        self.assertEqual(split(first, rest), "")
        self.assertEqual(overflow(first, [rest, "2.1 แนวคิดสมมติ 8"]), (rest, None))
        self.assertEqual(checker_module.norm(joined(checker_module._toc_chapter_title(first), rest, body)),
                         checker_module.norm(body))
        # ชื่อต่อ 2 บรรทัด เลขหน้าบรรทัดสุดท้าย
        lines = ["บทที่ 2 การทบทวนวรรณกรรม แนวคิด", "ทฤษฎี และงานวิจัยที่เกี่ยวข้อง", "กับการพัฒนาระบบสมมติ 7"]
        self.assertEqual(split(lines[0], lines[1]), "")
        text, page = overflow(lines[0], lines[1:])
        self.assertEqual(page, 7)
        self.assertEqual(checker_module.norm(joined(checker_module._toc_chapter_title(lines[0]), text,
                                                    "การทบทวนวรรณกรรม แนวคิด ทฤษฎี และงานวิจัยที่เกี่ยวข้องกับการพัฒนาระบบสมมติ")),
                         checker_module.norm("การทบทวนวรรณกรรม แนวคิด ทฤษฎี และงานวิจัยที่เกี่ยวข้องกับการพัฒนาระบบสมมติ"))

    def test_what_is_not_a_continuation(self):
        overflow = checker_module.toc_title_overflow
        self.assertEqual(overflow("CHAPTER 2 METHODS", ["2.1 Design 7"]), ("", None))           # หัวข้อย่อย
        self.assertEqual(overflow("CHAPTER 2 METHODS", ["CHAPTER 3 RESULTS 9"]), ("", None))   # บทถัดไป
        self.assertEqual(overflow("CHAPTER 5 SUMMARY", ["REFERENCES 40"]), ("", None))         # ส่วนอื่นของเล่ม
        self.assertEqual(overflow("CHAPTER 2 METHODS 7", ["Background of the method 7"]), ("", None))  # มีเลขหน้าแล้ว
        self.assertEqual(overflow("CHAPTER 2 A", ["B", "C", "D 7"]), ("B C", None))             # ไม่เกิน 2 บรรทัด


class Update1211TocHeadingSpellingIsOrange(unittest.TestCase):
    """หัวข้อส่วนนำ/ส่วนท้ายในสารบัญสะกดผิด = ส้มรอยืนยัน ทุกกรณี ถ้อยคำเดิม (อัปเดต 1.21.1 เจ้าของ 2 ธ.ค. 2569
    "ในความเห็นของผม ข้อ 1 ปรับเป็นสีส้มดีกว่าไหม … ความหมายมันก็เหมือนกัน") · ข้อมูลสมมติ"""

    SOURCE = inspect.getsource(checker_module.run_check)

    def test_the_rule_is_orange_in_the_catalogue(self):
        catalog = __import__("ethesis_rules").RULE_CATALOG
        self.assertEqual(catalog["FRONT.TOC_HEADING_SPELLING"]["failure_zone"], "ORANGE")
        self.assertIn("ปรับเป็นสีส้มดีกว่าไหม", catalog["FRONT.TOC_HEADING_SPELLING"]["references"][0])
        self.assertEqual(checker_module.TOC_HEADING_SPELLING_ZONE, "ORANGE")
        self.assertNotIn("failure_zone", catalog["FRONT.TOC_CONTENT"])          # ข้ออื่นของ TOC_CONTENT ยังแดง

    def test_the_misspelled_heading_uses_it_with_the_old_wording(self):
        block = self.SOURCE.split("typo = _toc_misspelled_heading(toc_lines, section_label)", 1)[1].split("continue", 1)[0]
        self.assertIn("found_msg = f'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า \"{head}\"'", block)
        self.assertIn("TOC_HEADING_SPELLING_ZONE, \"front_matter\", f\"สารบัญ ({page_ref(typo_idx)})\"", block)
        self.assertIn("f'หัวข้อในสารบัญต้องสะกดว่า \"{section_label}\"'", block)
        self.assertIn("f'แก้ตัวสะกดในสารบัญเป็น \"{section_label}\"'", block)
        self.assertIn('"FRONT.TOC_HEADING_SPELLING"', block)
        self.assertNotIn('"RED"', block)

    def test_a_missing_heading_stays_red(self):
        missing = self.SOURCE.split('f"เล่มมี{section_label}', 1)[0].rsplit("rep.add(", 1)[1]
        self.assertIn('"RED", "front_matter"', missing)

    def test_the_reader_matches_the_real_case(self):
        """เล่มจริง: สารบัญ "คำอธิบายสัญลักษณ์และคำย่อ" กับหัวข้อ "คำอธิบายสัญลักษณ์/คำย่อ" — ตัวอ่านเดิมจับเป็นสะกดต่าง"""
        lines = [(0, "สารบัญ"), (0, "คำอธิบายสัญลักษณ์และคำย่อสมมติ ซ"), (0, "บทที่ 1 บทนำ 1")]
        self.assertEqual(checker_module._toc_misspelled_heading(lines, "คำอธิบายสัญลักษณ์/คำย่อสมมติ"),
                         ("คำอธิบายสัญลักษณ์และคำย่อสมมติ", 0))

    def test_an_orange_item_is_pending_in_the_summary_and_ticks_the_contents_column(self):
        rep = checker_module.Report()
        rep.add(checker_module.TOC_HEADING_SPELLING_ZONE, "front_matter", "สารบัญ (หน้า ซ)",
                'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "หัวข้อสมมติ"', 'หัวข้อในสารบัญต้องสะกดว่า "หัวข้อมาตรฐานสมมติ"',
                'แก้ตัวสะกดในสารบัญเป็น "หัวข้อมาตรฐานสมมติ"', "FRONT.TOC_HEADING_SPELLING")
        [item] = rep.zones["ORANGE"]
        self.assertEqual(checker_module.sheet_columns_of(item), {"LoC"})


class Update1212EnglishTocHeadingSpellingIsOrange(unittest.TestCase):
    """หัวข้อ LIST OF … ในสารบัญสะกดผิด = ส้ม FRONT.TOC_HEADING_SPELLING เหมือนเล่มไทย (อัปเดต 1.21.2 เจ้าของ 2 ธ.ค. 2569
    "ส้มด้วย") · ถ้อยคำเดิม · ทุกโหมด · ข้อมูลสมมติ"""

    BODY = Update115OneLineChapterHeading.BODY

    def _run(self, entry, mode="free"):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True),
               (72, 740, entry, 12, False), (72, 724, "CHAPTER 1 INTRODUCTION 1", 12, False),
               (72, 708, "CHAPTER 2 METHODS 2", 12, False)]
        lot = [(300, 800, "iv", 12, False), (240, 770, "LIST OF TABLES", 12, True),
               (72, 740, "Table 1.1 A made-up table 1", 12, False)]
        pages = [toc, lot]
        for number, (head, title) in enumerate((("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS")), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, mode)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if "TOC" in i["rule_id"]]

    def test_a_misspelled_list_heading_is_orange_with_the_old_wording(self):
        for mode in ("free", "strict"):
            [item] = self._run("LIST OF TABLESS iv", mode)
            self.assertEqual((item["zone"], item["rule_id"]), ("ORANGE", "FRONT.TOC_HEADING_SPELLING"), mode)
            self.assertEqual(item["location"], "สารบัญ (หน้า iii)")
            self.assertTrue(str(item["found"]).startswith('หัวข้อสารบัญในเล่มเขียนว่า "LIST OF TABLESS"'), item["found"])
            self.assertEqual(item["expected"], 'ควรเป็น "LIST OF TABLES"')
            self.assertEqual(item["fix"], "แก้การสะกดหัวข้อสารบัญ")
            self.assertEqual(checker_module.sheet_columns_of(item), {"LoC"})
        for entry in ("LIST OF TABEL iv", "LIST OF TABLES (If any) iv"):
            self.assertEqual([(i["zone"], i["rule_id"]) for i in self._run(entry)],
                             [("ORANGE", "FRONT.TOC_HEADING_SPELLING")], entry)

    def test_a_correct_heading_has_no_item(self):
        self.assertEqual(self._run("LIST OF TABLES iv"), [])

    def test_no_red_is_left_for_toc_heading_spelling(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("for _idx, _visible, _expected, _compared in toc_list_typos:", 1)[1].split("_p(", 1)[0]
        self.assertIn("TOC_HEADING_SPELLING_ZONE", block)
        self.assertIn('"FRONT.TOC_HEADING_SPELLING"', block)
        self.assertNotIn('"RED"', block)
        self.assertTrue([r for r in __import__("ethesis_rules").RULE_CATALOG["FRONT.TOC_HEADING_SPELLING"]["references"]
                         if "1.21.2" in r])


class Update1213ExamPageAndAbstractConjunction(unittest.TestCase):
    """อัปเดต 1.21.3 (เจ้าของ 2 ธ.ค. 2569 "แก้เลย") · ข้อมูลสมมติ
    1) หน้าลงนาม 2 ที่คัดหัวข้อ "คณะกรรมการที่ปรึกษา…" มา แต่มีบทบาท "ประธานคณะกรรมการ" = หน้ากรรมการสอบ
    2) บทคัดย่อ: "AND"/"และ" หน้าชื่อคนสุดท้ายไม่ใช่ส่วนของชื่อ"""

    # ---------- 1) หน้ากรรมการสอบ ----------
    EXAM_COPIED = ("ข\nการค้นคว้าอิสระ\nเรื่อง\nการศึกษาสมมติ\nได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษา\n"
                   "คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ\n"
                   "นายสมมติ ตัวอย่าง ผู้ช่วยศาสตราจารย์ สมศักดิ์ ใจดี, ปร.ด.\nผู้วิจัย ประธานคณะกรรมการ\n"
                   "อาจารย์ สมศรี มีสุข, ปร.ด.\nกรรมการ\n"
                   "รองศาสตราจารย์ สมปอง สมมติ, ปร.ด.\nประธานหลักสูตร")

    def test_an_exam_chair_role_makes_it_the_exam_page(self):
        kind = checker_module._committee_page_kind
        # หัวข้อที่ปรึกษา + บทบาทประธานกรรมการ = หลักฐานสองฝั่ง บอกไม่ได้ (อัปเดต 1.25.2) — ข้อตรวจยึดลำดับหน้าอยู่แล้ว
        self.assertEqual(kind(self.EXAM_COPIED), "")
        self.assertEqual(kind("คณะกรรมการสอบสมมติ\nประธานกรรมการ\nกรรมการ"), "exam")
        self.assertEqual(kind("CHAIR\nMEMBER"), "exam")

    def test_the_advisory_page_stays_advisory(self):
        """ควบคุมเชิงลบ — หน้าที่ปรึกษาที่ช่องล่างขวาเป็นประธานหลักสูตร (ทุกรูปที่ใช้กัน) ยังเป็นหน้าที่ปรึกษา"""
        kind = checker_module._committee_page_kind
        for director in ("ประธานหลักสูตร", "ประธานกรรมการบริหารหลักสูตร", "ประธานคณะกรรมการประจำหลักสูตร",
                         "ประธานคณะกรรมการบริหารหลักสูตร", "ประธานกรรมการที่ปรึกษา",
                         "ประธานคณะกรรมการที่ปรึกษาวิทยานิพนธ์"):
            page = ("ก\nคณะกรรมการที่ปรึกษาการค้นคว้าอิสระ\nอาจารย์ สมศักดิ์ ใจดี, ปร.ด.\nอาจารย์ที่ปรึกษาหลัก\n"
                    f"รองศาสตราจารย์ สมปอง สมมติ, ปร.ด.\n{director}")
            self.assertEqual(kind(page), "advisory", director)

    def test_the_bottom_right_check_runs_for_the_copied_heading(self):
        """ตรวจช่องคณบดีตามลำดับหน้าเสมอ และไม่ขึ้นม่วง "อาจสลับหน้า" (หลักฐานสองฝั่ง) · อัปเดต 1.25.2: หัวข้อไม่ทำให้ข้ามอีก"""
        source = inspect.getsource(checker_module._check_committees)
        self.assertIn('if kind == "exam":\n', source)
        self.assertNotIn('heading_kind in ("", "exam")', source)
        self.assertIn("heading_kind = _committee_page_kind(pages[idx])", source)
        self.assertEqual(checker_module._committee_page_kind(self.EXAM_COPIED), "")
        # เส้นทางไม่มีรายชื่อก็ไม่ข้ามตามหัวข้อ
        self.assertNotIn("_committee_page_kind",
                         inspect.getsource(checker_module._check_signature_heads_without_committees))

    def test_the_faculty_slot_wording_is_unchanged(self):
        rep = checker_module.Report()
        checker_module._check_faculty_head_title(rep, "รองศาสตราจารย์ สมปอง สมมติ, ปร.ด.\nประธานหลักสูตร",
                                                 "หน้าลงนาม 2 คณบดีคณะ (หน้า ข)", "")
        found = [str(i["found"]) for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]
        self.assertTrue([f for f in found if 'ใช้ตำแหน่ง "ประธานหลักสูตร"' in f], found)

    # ---------- 3) หัวข้อหน้าลงนาม 2 เป็นของหน้าที่ปรึกษา (เจ้าของ "ก. แดง ตามร่าง") ----------
    ADVISORY_PAGE = ("ก\nการค้นคว้าอิสระ\nเรื่อง\nการศึกษาสมมติ\nคณะกรรมการที่ปรึกษาการค้นคว้าอิสระ\n"
                     "อาจารย์ สมศักดิ์ ใจดี, ปร.ด.\nอาจารย์ที่ปรึกษาหลัก\nรองศาสตราจารย์ สมปอง สมมติ, ปร.ด.\nประธานหลักสูตร")

    def _heading_items(self, pages, doc_type="INDEPENDENT STUDY"):
        rep = checker_module.Report()
        checker_module._report_exam_page_advisory_heading(rep, [0, 1], pages, lambda i: "หน้า " + "กข"[i], doc_type)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]

    def test_the_copied_heading_is_red(self):
        [item] = self._heading_items([self.ADVISORY_PAGE, self.EXAM_COPIED])
        self.assertEqual((item["zone"], item["rule_id"]), ("RED", "FRONT.COMMITTEE"))
        self.assertEqual(item["location"], "หน้าลงนาม 2 (หน้า ข)")
        self.assertEqual(item["found"], 'หัวข้อรายชื่อกรรมการเขียนว่า "คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ"')
        self.assertEqual(item["expected"],
                         'หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "คณะกรรมการสอบการค้นคว้าอิสระ"')
        self.assertEqual(item["fix"], 'แก้หัวข้อบนหน้านี้เป็น "คณะกรรมการสอบการค้นคว้าอิสระ"')
        # ประเภทเล่มตามข้อมูลอนุมัติ · ไม่รู้ประเภท = ส่วนท้ายของหัวข้อที่พิมพ์
        [item] = self._heading_items([self.ADVISORY_PAGE, self.EXAM_COPIED], "THESIS")
        self.assertEqual(item["fix"], 'แก้หัวข้อบนหน้านี้เป็น "คณะกรรมการสอบวิทยานิพนธ์"')
        [item] = self._heading_items([self.ADVISORY_PAGE, self.EXAM_COPIED], None)
        self.assertEqual(item["fix"], 'แก้หัวข้อบนหน้านี้เป็น "คณะกรรมการสอบการค้นคว้าอิสระ"')

    def test_when_it_does_not_fire(self):
        correct = self.EXAM_COPIED.replace("คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ", "คณะกรรมการสอบการค้นคว้าอิสระ")
        self.assertEqual(self._heading_items([self.ADVISORY_PAGE, correct]), [])              # หัวข้อถูก
        self.assertEqual(self._heading_items([self.ADVISORY_PAGE, self.ADVISORY_PAGE]), [])   # สลับทั้งหน้า (ไม่มีประธานกรรมการ) = ม่วงเดิม
        self.assertEqual(self._heading_items([self.EXAM_COPIED, self.ADVISORY_PAGE]), [])     # หน้า 1 ไม่ใช่หน้าสอบตามลำดับ
        english = ("ii\nTHESIS ADVISORY COMMITTEE\nSOMCHAI JAIDEE, Ph.D.\nChair\nSOMSRI MEESUK, Ph.D.\nMember\n"
                   "Program Director")
        self.assertEqual(self._heading_items(["i\nTHESIS ADVISORY COMMITTEE\nMajor advisor", english]), [])  # เล่มอังกฤษ

    def test_it_runs_without_approved_data_and_the_english_report_translates_it(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertLess(source.index("_report_exam_page_advisory_heading(rep, sig_pages, pages, page_ref,"),
                        source.index("    if approved:\n        A = approved"))
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('หัวข้อรายชื่อกรรมการเขียนว่า "คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ"',
                 'The committee list heading reads "คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ"'),
                ('หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "คณะกรรมการสอบการค้นคว้าอิสระ"',
                 'Signature page 2 is the examination committee page; the heading must be "คณะกรรมการสอบการค้นคว้าอิสระ"'),
                ('แก้หัวข้อบนหน้านี้เป็น "คณะกรรมการสอบการค้นคว้าอิสระ"',
                 'Change the heading on this page to "คณะกรรมการสอบการค้นคว้าอิสระ"')):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertEqual(i18n.tr_en(thai, pairs), english)

    # ---------- 2) AND หน้าชื่อในบทคัดย่อ ----------
    def _items(self, block, english=True):
        names, _degrees = checker_module.split_abstract_committee(block)
        return names, checker_module.abstract_committee_people(block)

    def test_and_is_not_part_of_the_name(self):
        names, people = self._items("ASSOCIATE PROFESSOR SOMCHAI JAIDEE, Ph.D. AND ASSISTANT PROFESSOR SOMSRI MEESUK, Ph.D.")
        self.assertEqual(names, ["ASSOCIATE PROFESSOR SOMCHAI JAIDEE", "ASSISTANT PROFESSOR SOMSRI MEESUK"])
        self.assertEqual([nm for nm, _q in people], names)
        self.assertEqual([checker_module.committee_name_prefixes(n)[1] for n in names], [True, True])
        names, _p = self._items("สมชาย ใจดี, ปร.ด. และ ผู้ช่วยศาสตราจารย์ สมศรี มีสุข, ปร.ด.")
        self.assertEqual(names, ["สมชาย ใจดี", "ผู้ช่วยศาสตราจารย์ สมศรี มีสุข"])
        names, _p = self._items("ANDREW SMITHSON, Ph.D., SOMSRI MEESUK, Ph.D.")          # ANDREW ไม่ใช่ AND
        self.assertEqual(names, ["ANDREW SMITHSON", "SOMSRI MEESUK"])

    def _abstract_items(self, block):
        page = NEWLINE.join(["THESIS ADVISORY COMMITTEE: " + block, "ABSTRACT", "This study is made-up text."])
        rep = checker_module.Report()
        checker_module._check_abstract_committees(rep, {"advisory": []}, [0], [], [page], lambda i: f"หน้า {i}", "THESIS")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]

    def test_every_name_rule_sees_the_person_after_and(self):
        rank = [str(i["found"]) for i in self._abstract_items(
            "ASSOCIATE PROFESSOR SOMCHAI JAIDEE, Ph.D. AND ASSISTANT PROFESSOR SOMSRI MEESUK, Ph.D.")
            if "ตำแหน่งทางวิชาการนำหน้า" in str(i["found"])]
        self.assertEqual(rank, ['ชื่อกรรมการมีตำแหน่งทางวิชาการนำหน้า: "ASSOCIATE PROFESSOR SOMCHAI JAIDEE", '
                                '"ASSISTANT PROFESSOR SOMSRI MEESUK"'])
        items = [str(i["found"]) for i in self._abstract_items("SOMCHAI JAIDEE, Ph.D. AND MISS SOMSRI MEESUK, Ph.D.")]
        self.assertIn('ชื่อกรรมการมีคำนำหน้านาม: "MISS SOMSRI MEESUK"', items)
        items = [str(i["found"]) for i in self._abstract_items("SOMCHAI JAIDEE, Ph.D. AND somsri meesuk, Ph.D.")]
        self.assertIn('ชื่อกรรมการไม่ได้เป็นตัวพิมพ์ใหญ่ทั้งหมด: "somsri meesuk"', items)
        # ข้อเหลืองจุลภาคคงเดิม (ยกจาก block ตามที่พิมพ์)
        self.assertIn('ไม่มีจุลภาคคั่นหน้าชื่อ "AND somsri meesuk"', items)


class Update1214UndottedDegrees(unittest.TestCase):
    """1.22 — คุณวุฒิตัวย่อไม่มีจุด (FRCOST, MD …) ต่อจากคุณวุฒิของคนเดิม · เจ้าของ 2 ธ.ค. 2569 "ให้รับรู้เกี่ยวกับคุณวุฒิของหมอด้วย"
    ชื่อทั้งหมดเป็นชื่อสมมุติ"""

    EN = ("SOMCHAI JAIDEE, Ph.D., MANEE MEESUK, Ph.D., PRASIT DEEJAI MD., FRCOST, "
          "WANNA SUKSAN, Ph.D.")
    TH = "สมชาย ใจดี, ปร.ด., มานี มีสุข, Ph.D., ประสิทธิ์ ดีใจ, MD., FRCOST, วรรณา สุขสันต์, Ph.D."

    def _abstract_items(self, block):
        page = NEWLINE.join(["THESIS ADVISORY COMMITTEE: " + block, "ABSTRACT", "This study is made-up text."])
        rep = checker_module.Report()
        checker_module._check_abstract_committees(rep, {"advisory": []}, [0], [], [page], lambda i: f"หน้า {i}", "THESIS")
        return [i for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]

    def test_english_block_counts_four_people_and_frcost_is_a_degree(self):
        people = checker_module.abstract_committee_people(self.EN)
        self.assertEqual(4, len(people))
        self.assertEqual(("PRASIT DEEJAI", ["MD.", "FRCOST"]), people[2])
        names, degrees = checker_module.split_abstract_committee(self.EN)
        self.assertNotIn("FRCOST", names)

    def test_thai_block_counts_four_people(self):
        people = checker_module.abstract_committee_people(self.TH)
        self.assertEqual(4, len(people))
        self.assertEqual(("ประสิทธิ์ ดีใจ", ["MD.", "FRCOST"]), people[2])

    def test_no_red_no_qualification_and_the_comma_item_stays(self):
        items = self._abstract_items(self.EN)
        found = [str(i["found"]) for i in items]
        self.assertFalse([f for f in found if "ไม่มีคุณวุฒิต่อท้าย" in f], found)
        self.assertFalse([f for f in found if "FRCOST" in f], found)
        comma = [i for i in items if "PRASIT DEEJAI MD." in str(i["found"])]
        self.assertEqual(1, len(comma))
        self.assertIn('"PRASIT DEEJAI, MD."', str(comma[0]["expected"]))

    def test_other_listed_undotted_degrees(self):
        for deg in ("FRCST", "FRCPT", "FRCS", "FRCP", "FRCOG", "MRCP", "FRACS", "FACS", "FACP", "FICS", "FAMS",
                    "MPH", "PhD", "DrPH", "MBBS", "DDS", "DVM", "PharmD", "MSc", "MBA", "DTM&H", "FRCOST (Orthopaedic)"):
            people = checker_module.abstract_committee_people(f"SOMCHAI JAIDEE, M.D., {deg}, MANEE MEESUK, Ph.D.")
            self.assertEqual([("SOMCHAI JAIDEE", ["M.D.", deg]), ("MANEE MEESUK", ["Ph.D."])], people, deg)
        people = checker_module.abstract_committee_people("SOMCHAI JAIDEE, MD, PhD, MANEE MEESUK, MPH")
        self.assertEqual([("SOMCHAI JAIDEE", ["MD", "PhD"]), ("MANEE MEESUK", ["MPH"])], people)

    def test_only_after_a_degree_and_not_any_capital_word(self):
        # คำเดียวตัวใหญ่ที่ไม่อยู่ในรายการยังเป็นชื่อ (ข้อ "ไม่มีคุณวุฒิ" ยังเห็น)
        people = checker_module.abstract_committee_people("SOMCHAI JAIDEE, Ph.D., BOONMA, Ph.D.")
        self.assertEqual(["SOMCHAI JAIDEE", "BOONMA"], [p[0] for p in people])
        # ไม่มีคุณวุฒินำหน้า = ไม่นับ (ช่องแรกของรายการ)
        self.assertEqual("FRCOST", checker_module.abstract_committee_people("FRCOST, SOMCHAI JAIDEE, Ph.D.")[0][0])
        self.assertFalse(checker_module._is_undotted_degree("SOMCHAI JAIDEE MD"))
        self.assertFalse(checker_module._is_undotted_degree("MDX"))

    def test_thai_dotted_board_qualifications_still_degrees(self):
        people = checker_module.abstract_committee_people("สมชาย ใจดี, พ.บ., วว., อว., มานี มีสุข, ปร.ด.")
        self.assertEqual([("สมชาย ใจดี", ["พ.บ.", "วว.", "อว."]), ("มานี มีสุข", ["ปร.ด."])], people)

    def test_rank_and_subject_rules_leave_frcost_alone(self):
        self.assertFalse(checker_module.is_academic_rank_only("FRCOST"))
        self.assertEqual([], checker_module.abstract_committee_bare_subjects(self.EN))

    def test_entry_complete_after_undotted_degree(self):
        self.assertTrue(checker_module._committee_entry_complete("PRASIT DEEJAI, MD., FRCOST"))
        self.assertFalse(checker_module._committee_entry_complete("PRASIT DEEJAI"))
        self.assertFalse(checker_module._committee_entry_complete("FRCOST"))


class Update1214TemplateNameWord(unittest.TestCase):
    """1.22 — คำ template "ชื่อ"/"NAME" ค้างหน้าชื่อกรรมการในบทคัดย่อ = แดง FRONT.ABSTRACT หน้าละข้อ
    (เจ้าของ "ก. แดง ตามร่าง" 2 ธ.ค. 2569) · ชื่อสมมุติ"""

    def _items(self, block, thai=False):
        heading = "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: " if thai else "THESIS ADVISORY COMMITTEE: "
        page = NEWLINE.join([heading + block, "บทคัดย่อ" if thai else "ABSTRACT", "made-up text"])
        rep = checker_module.Report()
        en, th = ([], [0]) if thai else ([0], [])
        checker_module._check_abstract_committees(rep, {"advisory": []}, en, th, [page], lambda i: "หน้า v", "THESIS")
        return [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in rep.zones[zone]]

    def test_thai_template_word_is_red_and_names_are_cleaned(self):
        block = "ชื่อ สมชาย ใจดี, Dr.P.H., มานี มีสุข, ปร.ด."
        self.assertEqual([("ชื่อ", "ชื่อ สมชาย ใจดี")], checker_module.abstract_committee_template_words(block))
        self.assertEqual([("สมชาย ใจดี", ["Dr.P.H."]), ("มานี มีสุข", ["ปร.ด."])],
                         checker_module.abstract_committee_people(block))
        self.assertEqual(["สมชาย ใจดี", "มานี มีสุข"], checker_module.split_abstract_committee(block)[0])
        items = self._items(block, thai=True)
        hit = [(z, i) for z, i in items if "จาก template" in str(i["found"])]
        self.assertEqual(1, len(hit), items)
        zone, item = hit[0]
        self.assertEqual("RED", zone)
        self.assertEqual("FRONT.ABSTRACT", item["rule_id"])
        self.assertEqual("บทคัดย่อไทย (หน้า v) รายชื่อคณะกรรมการที่ปรึกษา", item["location"])
        self.assertEqual('มีคำว่า "ชื่อ" จาก template ค้างอยู่หน้าชื่อกรรมการ: "ชื่อ สมชาย ใจดี"', item["found"])
        self.assertEqual("รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีคำจาก template ค้างอยู่", item["expected"])
        self.assertEqual('ลบคำว่า "ชื่อ" ที่อยู่หน้าชื่อกรรมการออก', item["fix"])

    def test_english_uses_the_printed_word_and_no_other_item_repeats_it(self):
        for block, word in (("NAME SOMCHAI JAIDEE, Ph.D., MANEE MEESUK, Ph.D.", "NAME"),
                            ("Name: SOMCHAI JAIDEE, Ph.D., MANEE MEESUK, Ph.D.", "Name"),
                            ("NAME. SOMCHAI JAIDEE, Ph.D., MANEE MEESUK, Ph.D.", "NAME")):
            items = self._items(block)
            found = [str(i["found"]) for _z, i in items]
            self.assertEqual(1, sum("จาก template" in f for f in found), found)
            self.assertIn(f'มีคำว่า "{word}" จาก template ค้างอยู่หน้าชื่อกรรมการ: "{block.split(",")[0]}"', found)
            # ไม่มีข้ออื่น (ตัวพิมพ์ ตำแหน่ง ไม่มีคุณวุฒิ) ที่ยกคำนี้มาอีก
            self.assertFalse([f for f in found if word in f and "จาก template" not in f], found)
            self.assertEqual(["SOMCHAI JAIDEE", "MANEE MEESUK"],
                             [p[0] for p in checker_module.abstract_committee_people(block)])

    def test_one_item_per_page_lists_every_name(self):
        items = self._items("NAME SOMCHAI JAIDEE, Ph.D., NAME MANEE MEESUK, Ph.D.")
        hit = [i for _z, i in items if "จาก template" in str(i["found"])]
        self.assertEqual(1, len(hit))
        self.assertTrue(str(hit[0]["found"]).endswith('"NAME SOMCHAI JAIDEE", "NAME MANEE MEESUK"'))

    def test_real_names_starting_with_the_letters_do_not_fire(self):
        for block in ("ชื่อเสียง ใจดี, ปร.ด., มานี มีสุข, ปร.ด.",
                      "NAMEER KHAN, Ph.D., MANEE MEESUK, Ph.D.",
                      "SOMCHAI NAME, Ph.D., MANEE MEESUK, Ph.D.",
                      "SOMCHAI JAIDEE, Ph.D., MANEE MEESUK, Ph.D."):
            self.assertEqual([], checker_module.abstract_committee_template_words(block), block)
            self.assertFalse([i for _z, i in self._items(block, thai=block.startswith("ชื่อ"))
                              if "จาก template" in str(i["found"])], block)

    def test_with_and_before_the_word(self):
        block = "SOMCHAI JAIDEE, Ph.D. AND NAME MANEE MEESUK, Ph.D."
        self.assertEqual([("NAME", "NAME MANEE MEESUK")], checker_module.abstract_committee_template_words(block))
        self.assertEqual("MANEE MEESUK", checker_module.abstract_committee_people(block)[1][0])

    def test_the_english_report_translates_it(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ('มีคำว่า "ชื่อ" จาก template ค้างอยู่หน้าชื่อกรรมการ: "ชื่อ สมชาย ใจดี"',
                 'The template word "ชื่อ" is left in front of a committee name: "ชื่อ สมชาย ใจดี"'),
                ("รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีคำจาก template ค้างอยู่",
                 "The format must be 'First name Last name, Degree' with no words left over from the template"),
                ('ลบคำว่า "NAME" ที่อยู่หน้าชื่อกรรมการออก', 'Remove the word "NAME" in front of the committee name')):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertEqual(i18n.tr_en(thai, pairs), english)


class Update1214TocRangesAndTitleWording(unittest.TestCase):
    """1.22 — สารบัญระบุเลขหน้าเป็นช่วง: ไม่อ่านหน้าคำอธิบายสัญลักษณ์/คำย่อ และช่วง "ลำดับที่ 1–11" ไม่ใช่เลขหน้า
    · ถ้อยคำชื่อเรื่องภาษาเดียวตัด "ทั้งบนหน้าปกและหน้าลงนาม" (เจ้าของ 2 ธ.ค. 2569)"""

    def _ranges(self, sources, pages, n=40):
        rep = checker_module.Report()
        checker_module._report_toc_page_ranges(rep, sources, pages, lambda i: f"หน้า {'ซฏ'[i]}", n)
        return rep.zones[checker_module.TOC_RANGE_ZONE]

    def test_counted_numbers_are_not_page_ranges(self):
        for line in ("KI01–KI11 รหัสแทนผู้ให้ข้อมูลหลัก (Key Informant) ลำดับที่ 1–11",
                     "P1-P5 ผู้ให้ข้อมูล คนที่ 1-5", "Participants No. 1-12", "items 3-7"):
            self.assertIsNone(checker_module.toc_entry_page_range(line, 120), line)
        for line in ("บทคัดย่อภาษาไทย ง-จ", "สารบัญตาราง ฌ-ญ", "บทที่ 2 การทบทวนวรรณกรรม ...... 12-15"):
            self.assertIsNotNone(checker_module.toc_entry_page_range(line, 120), line)

    def test_report_keeps_the_toc_entries_and_only_names_the_toc(self):
        toc = NEWLINE.join(["สารบัญ", "บทคัดย่อภาษาไทย ง-จ", "บทคัดย่อภาษาอังกฤษ ฉ-ช", "สารบัญตาราง ฌ-ญ", "บทที่ 1 บทนำ 1"])
        abbr = NEWLINE.join(["คำอธิบายสัญลักษณ์/คำย่อ",
                             "KI01–KI11 รหัสแทนผู้ให้ข้อมูลหลัก (Key Informant) ลำดับที่ 1–11"])
        items = self._ranges([("สารบัญ", 0), ("คำอธิบายสัญลักษณ์/คำย่อ", 1)], [toc, abbr])
        self.assertEqual(1, len(items))
        self.assertEqual("สารบัญ (หน้า ซ)", items[0]["location"])
        self.assertEqual('หัวข้อในสารบัญระบุเลขหน้าเป็นช่วง: "บทคัดย่อภาษาไทย ง-จ", "บทคัดย่อภาษาอังกฤษ ฉ-ช", '
                         '"สารบัญตาราง ฌ-ญ"', items[0]["found"])

    def test_the_caller_skips_abbreviation_list_pages(self):
        for heading in ("คำอธิบายสัญลักษณ์/คำย่อ", "คำย่อ", "LIST OF ABBREVIATIONS", "LIST OF SYMBOLS AND ABBREVIATIONS"):
            self.assertTrue(checker_module._is_abbreviation_list_heading(heading), heading)
        for heading in ("สารบัญตาราง", "สารบัญรูปภาพ", "LIST OF TABLES", "LIST OF FIGURES"):
            self.assertFalse(checker_module._is_abbreviation_list_heading(heading), heading)
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("if _is_abbreviation_list_heading(name):\n            continue", source)
        self.assertLess(source.index("if _is_abbreviation_list_heading(name):"),
                        source.index("_report_toc_page_ranges(rep, range_sources, pages, page_ref, n)"))

    def test_one_language_title_wording(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('f"เล่ม{book_word}ต้องมีเฉพาะชื่อเรื่อง{book_word}",', source)
        self.assertNotIn('" ทั้งบนหน้าปกและหน้าลงนาม",', source)
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual(i18n.tr_en("เล่มภาษาไทยต้องมีเฉพาะชื่อเรื่องภาษาไทย", pairs),
                         "A Thai-language document must carry the Thai title only")
        self.assertEqual(i18n.tr_en("เล่มภาษาอังกฤษต้องมีเฉพาะชื่อเรื่องภาษาอังกฤษ", pairs),
                         "An English-language document must carry the English title only")


class Update1214FrontBold(unittest.TestCase):
    """1.22 — ตัวหนาส่วนนำ FORMAT.FRONT_BOLD ส้ม หน้าละข้อ (เจ้าของ "เอาข้อ ก … มองเป็นหน้าๆ" 2 ธ.ค. 2569) · ข้อความสมมุติ

    1.22.1 (เจ้าของ 3 ธ.ค. 2569 "ดูไม่รู้เรื่อง" เลือกแบบข้อย่อย): ฟังก์ชันตรวจคืน [(ส่วนที่ผิด, ต้องหนาไหม)]
    """

    @staticmethod
    def _lines(*rows):
        return [{"text": text, "bold_ratio": ratio, "x0": 72.0, "bold_runs": list(runs)}
                for text, ratio, *runs in rows]

    SIG_TH = (("ก", 0.0), ("การค้นคว้าอิสระ", 1.0), ("เรื่อง", 1.0), ("การศึกษาสมมุติเรื่องหนึ่ง", 0.0),
              ("ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", 0.0), ("ปริญญาศิลปศาสตรมหาบัณฑิต", 0.0),
              ("วันที่ 7 พฤศจิกายน 2569", 0.0), ("คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ", 1.0),
              ("อาจารย์ที่ปรึกษาหลัก", 1.0), ("สมชาย ใจดี, มานี มีสุข,", 0.04), ("ผู้วิจัย Ph.D.", 0.0))

    def test_signature_page_names_each_wrong_part_once(self):
        self.assertEqual([("ชื่อเรื่อง", True), ('"การค้นคว้าอิสระ", "เรื่อง" ด้านบนชื่อเรื่อง', False)],
                         checker_module.front_bold_signature(self._lines(*self.SIG_TH)))

    def test_signature_page_as_in_the_template_passes(self):
        rows = [(text, {"การค้นคว้าอิสระ": 0.0, "เรื่อง": 0.0, "การศึกษาสมมุติเรื่องหนึ่ง": 1.0}.get(text, ratio))
                for text, ratio in self.SIG_TH]
        self.assertEqual([], checker_module.front_bold_signature(self._lines(*rows)))

    def test_signature_page_heading_sentence_and_date(self):
        def parts(changes):
            rows = [(text, {"การค้นคว้าอิสระ": 0.0, "เรื่อง": 0.0, "การศึกษาสมมุติเรื่องหนึ่ง": 1.0, **changes}.get(text, ratio))
                    for text, ratio in self.SIG_TH]
            return checker_module.front_bold_signature(self._lines(*rows))
        self.assertEqual([('ประโยค "ได้รับการพิจารณา…" และวันที่', False), ("หัวข้อคณะกรรมการ", True)],
                         parts({"คณะกรรมการที่ปรึกษาการค้นคว้าอิสระ": 0.0, "วันที่ 7 พฤศจิกายน 2569": 1.0,
                                "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร": 1.0}))
        self.assertEqual([("วันที่", False)], parts({"วันที่ 7 พฤศจิกายน 2569": 1.0}))
        self.assertEqual([('"อาจารย์ที่ปรึกษาหลัก"', True)], parts({"อาจารย์ที่ปรึกษาหลัก": 0.0}))

    def test_english_signature_page(self):
        rows = (("Independent study", 1.0), ("entitled", 0.0), ("A MADE-UP STUDY TITLE", 1.0),
                ("was submitted to the Faculty of Graduate Studies, Mahidol University", 1.0),
                ("for the degree of Master of Science (Field)", 0.0), ("on 02 January 2026", 0.0),
                ("Independent Study Advisory Committee", 1.0), ("Major Advisor", 0.0))
        self.assertEqual([('"Independent study" ด้านบนชื่อเรื่อง', False), ('ประโยค "was submitted…"', False),
                          ('"Major Advisor"', True)],
                         checker_module.front_bold_signature(self._lines(*rows)))

    def test_cover_whole_page_and_named_parts(self):
        rows = (("การศึกษาสมมุติเรื่องหนึ่ง", 0.0), ("นายสมชาย ใจดี", 0.0), ("พ.ศ. 2569", 0.0))
        self.assertEqual([("ข้อความทั้งหน้า", True)], checker_module.front_bold_cover(self._lines(*rows)))
        rows = (("การศึกษาสมมุติเรื่องหนึ่ง", 1.0), ("นายสมชาย ใจดี", 0.0),
                ("สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", 1.0), ("ปริญญาศิลปศาสตรมหาบัณฑิต", 0.0),
                ("บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล", 1.0), ("พ.ศ. 2569", 0.0), ("ลิขสิทธิ์ของมหาวิทยาลัยมหิดล", 0.0))
        self.assertEqual([("ชื่อนักศึกษา", True), ("ชื่อปริญญา", True), ("ปี พ.ศ.", True), ("ข้อความลิขสิทธิ์", True)],
                         checker_module.front_bold_cover(self._lines(*rows)))
        rows = (("A MADE-UP STUDY TITLE", 0.0), ("SOMCHAI JAIDEE", 1.0),
                ("A THEMATIC PAPER SUBMITTED IN PARTIAL FULFILLMENT", 0.0), ("MAHIDOL UNIVERSITY", 1.0), ("2026", 0.0))
        # "2026" ไม่ถูกตัดสิน — สัดส่วนหนาของบรรทัดเลขล้วนเป็น 0 เสมอ (_font_lines ตัดเลขท้ายบรรทัด)
        self.assertEqual([("ชื่อเรื่อง", True), ("ข้อความประเภทงาน", True)],
                         checker_module.front_bold_cover(self._lines(*rows)))
        self.assertEqual([], checker_module.front_bold_cover(self._lines(("การศึกษา", 1.0), ("ก", 0.0))))

    def test_headings_and_abstract_runs(self):
        self.assertEqual([('หัวข้อ "สารบัญ"', True)],
                         checker_module.front_bold_heading(self._lines(("สารบัญ", 0.0), ("หน้า", 1.0)), "สารบัญ"))
        self.assertEqual([], checker_module.front_bold_heading(self._lines(("สารบัญ", 1.0)), "สารบัญ"))
        lines = self._lines(("บทคัดย่อ", 1.0, "บทคัดย่อ"), ("สมชาย ใจดี,", 0.05, ","),
                            ("คำสำคัญ: การศึกษา / สมมุติ", 0.1, "คำสำคัญ:"))
        # อัปเดต 1.25: หน้าบทคัดย่อแจ้งทั้งหน้าข้อเดียว ไม่ไล่ทีละท่อน
        self.assertEqual([("หน้าบทคัดย่อต้องไม่มีตัวหนา", "เปลี่ยนทั้งหน้าเป็นตัวธรรมดา")],
                         checker_module.front_bold_abstract(lines))

    def _report(self, page_rows, kinds):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "front.pdf"
            path.write_bytes(_pdf_with_styled_lines(page_rows))
            import pdfplumber
            with pdfplumber.open(str(path)) as pdf:
                pages = [checker_module._page_text(p) for p in pdf.pages]
            rep = checker_module.Report()
            checker_module._report_front_bold(
                rep, str(path), pages, lambda i: f"หน้า {i + 1}", kinds.get("cover", 0), kinds.get("sig", []),
                kinds.get("abstract", []), kinds.get("ack", []), kinds.get("toc", []), kinds.get("list", []))
        return [(i["location"], i["found"], i["expected"], i["fix"])
                for i in rep.zones[checker_module.FRONT_BOLD_ZONE]]

    COVER = [(150, 700, "A MADE-UP STUDY TITLE", 16, False), (200, 650, "SOMCHAI JAIDEE", 16, False),
             (180, 600, "MAHIDOL UNIVERSITY", 16, False)]
    SIG = [(250, 760, "Independent study", 16, False), (270, 730, "entitled", 16, False),
           (180, 700, "A MADE-UP STUDY TITLE", 16, True),
           (100, 670, "was submitted to the Faculty of Graduate Studies, Mahidol University", 16, False),
           (200, 640, "on 02 January 2026", 16, False), (180, 600, "Independent Study Advisory Committee", 16, True),
           (100, 570, "Major Advisor", 16, True)]
    ABSTRACT = [(72, 760, "A MADE-UP STUDY TITLE", 16, False), (270, 700, "ABSTRACT", 16, True),
                (72, 670, "This made-up study has ordinary body text on the abstract page.", 16, False),
                (72, 640, "KEYWORDS:", 16, True)]

    def test_end_to_end_with_real_fonts(self):
        items = self._report([self.COVER, self.SIG, self.ABSTRACT],
                             {"cover": 0, "sig": [1], "abstract": [("บทคัดย่ออังกฤษ", 2)]})
        self.assertEqual([("หน้าปก", "ใช้ตัวหนาไม่ตรงตาม template", "- ข้อความทั้งหน้า: เปลี่ยนเป็นตัวหนา", ""),
                          ("บทคัดย่ออังกฤษ (หน้า 3)", "ใช้ตัวหนาไม่ตรงตาม template",
                           "- หน้าบทคัดย่อต้องไม่มีตัวหนา: เปลี่ยนทั้งหน้าเป็นตัวธรรมดา", "")], items)

    def test_a_first_page_that_is_not_the_template_cover_is_not_judged(self):
        """เล่มจริงที่พิมพ์ออกจาก Turnitin หน้าแรกเป็นหน้าปกของ Turnitin — ไม่มีชื่อมหาวิทยาลัย ไม่ตัดสินตัวหนา"""
        other = [(72, 760, "Page 1 of 99 - Cover Page", 12, False), (72, 700, "Made-up file name", 12, False)]
        self.assertEqual([], self._report([other, self.SIG], {"cover": 0, "sig": [1]}))

    def test_no_bold_font_anywhere_is_not_judged(self):
        plain = lambda rows: [(x, y, s, size, False) for x, y, s, size, _b in rows]
        self.assertEqual([], self._report([plain(self.COVER), plain(self.SIG)], {"cover": 0, "sig": [1]}))

    def test_the_old_yellow_item_is_gone_and_the_new_check_runs(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn('"FORMAT.ABSTRACT_BOLD")', source)
        self.assertIn("_report_front_bold(", source)
        self.assertEqual("ORANGE", checker_module.FRONT_BOLD_ZONE)
        self.assertEqual("ORANGE", rule_zone("FORMAT.FRONT_BOLD"))


class Update1221FrontBoldWording(unittest.TestCase):
    """1.22.1 — ถ้อยคำตัวหนาส่วนนำแบบข้อย่อย (เจ้าของอ่านแล้ว "ดูไม่รู้เรื่อง" เลือกแบบข้อย่อย 3 ธ.ค. 2569)

    เจ้าของ: "กฏนี้ปรับใช้กับหน้า ข และเล่มภาษาอังกฤษ และประเภทเล่มอื่นๆ ด้วย" · ข้อความสมมุติทั้งหมด
    """

    _lines = staticmethod(Update1214FrontBold._lines)

    @staticmethod
    def _summary(pages, **kw):
        rep = checker_module.Report()
        for loc, parts in pages:
            checker_module.add_front_bold(rep, loc, parts)
        report = checker_module.check_result(rep, {"front_label_style": "thai"})
        return checker_module.plain_summary(report, with_closing=False, **kw)

    def _sig(self, rows):
        return checker_module.front_bold_signature(self._lines(*rows))

    def test_the_owners_example_word_for_word(self):
        """ตัวอย่างของเจ้าของทุกตัวอักษร (เลขข้อขึ้นกับจำนวนข้อก่อนหน้า)"""
        parts = self._sig(Update1214FrontBold.SIG_TH)
        block = ("หน้าลงนาม 1 (หน้า ก) ใช้ตัวหนาไม่ตรงตาม template\n"
                 "   - ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา\n"
                 '   - "การค้นคว้าอิสระ", "เรื่อง" ด้านบนชื่อเรื่อง: เปลี่ยนเป็นตัวธรรมดา')
        self.assertIn("\n1. " + block, self._summary([("หน้าลงนาม 1 (หน้า ก)", parts)]))
        self.assertIn("\n1. " + block, self._summary([("หน้าลงนาม 1 (หน้า ก)", parts)], failed=["ORANGE:0"]))

    def test_page_kho_and_other_document_types(self):
        rows = [(("วิทยานิพนธ์" if text == "การค้นคว้าอิสระ" else text), ratio)
                for text, ratio in Update1214FrontBold.SIG_TH]
        text = self._summary([("หน้าลงนาม 2 (หน้า ข)", self._sig(rows))])
        self.assertIn("1. หน้าลงนาม 2 (หน้า ข) ใช้ตัวหนาไม่ตรงตาม template\n"
                      "   - ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา\n"
                      '   - "วิทยานิพนธ์", "เรื่อง" ด้านบนชื่อเรื่อง: เปลี่ยนเป็นตัวธรรมดา', text)

    def test_english_book(self):
        rows = (("THESIS", 1.0), ("entitled", 1.0), ("A MADE-UP STUDY TITLE", 0.0),
                ("was submitted to the Faculty of Graduate Studies, Mahidol University", 0.0),
                ("for the degree of Master of Science (Field)", 0.0), ("on 02 January 2026", 0.0),
                ("Thesis Advisory Committees", 1.0), ("Major Advisor", 1.0))
        text = self._summary([("หน้าลงนาม 1 (หน้า i)", self._sig(rows))])
        self.assertIn("1. หน้าลงนาม 1 (หน้า i) ใช้ตัวหนาไม่ตรงตาม template\n"
                      "   - ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา\n"
                      '   - "THESIS", "entitled" ด้านบนชื่อเรื่อง: เปลี่ยนเป็นตัวธรรมดา', text)
        rows = (("Thematic paper", 0.0), ("entitled", 0.0), ("A MADE-UP STUDY TITLE", 1.0),
                ("was submitted to the Faculty of Graduate Studies, Mahidol University", 1.0),
                ("on 02 January 2026", 1.0), ("Thematic paper Examination Committees", 0.0), ("Chair", 1.0))
        text = self._summary([("หน้าลงนาม 2 (หน้า ii)", self._sig(rows))])
        self.assertIn("1. หน้าลงนาม 2 (หน้า ii) ใช้ตัวหนาไม่ตรงตาม template\n"
                      '   - ประโยค "was submitted…" และวันที่: เปลี่ยนเป็นตัวธรรมดา\n'
                      "   - หัวข้อคณะกรรมการ: เปลี่ยนเป็นตัวหนา", text)

    def test_cover_heading_and_abstract_pages(self):
        text = self._summary([("หน้าปก", [("ข้อความทั้งหน้า", True)]),
                              ("กิตติกรรมประกาศ (หน้า ค)", [('หัวข้อ "กิตติกรรมประกาศ"', True)]),
                              ("บทคัดย่อไทย (หน้า ง)", [('"บทคัดย่อ"', False)])])
        for block in ("หน้าปก\n1. หน้าปก ใช้ตัวหนาไม่ตรงตาม template\n   - ข้อความทั้งหน้า: เปลี่ยนเป็นตัวหนา",
                      '. กิตติกรรมประกาศ (หน้า ค) ใช้ตัวหนาไม่ตรงตาม template\n'
                      '   - หัวข้อ "กิตติกรรมประกาศ": เปลี่ยนเป็นตัวหนา',
                      '. บทคัดย่อไทย (หน้า ง) ใช้ตัวหนาไม่ตรงตาม template\n'
                      '   - "บทคัดย่อ": เปลี่ยนเป็นตัวธรรมดา'):
            self.assertIn(block, text)

    def test_other_items_keep_their_format(self):
        """ข้ออื่นในข้อความสรุปยังเป็นสามบรรทัดเดิม (ตำแหน่ง / ที่พบ / ที่ควรเป็น)"""
        rep = checker_module.Report()
        rep.add("ORANGE", "front_matter", "สารบัญ (หน้า ซ)", "พบสิ่งหนึ่ง", "ต้องเป็นอีกอย่าง", "", "FORMAT.BOLD")
        checker_module.add_front_bold(rep, "หน้าปก", [("ข้อความทั้งหน้า", True)])
        text = checker_module.plain_summary(checker_module.check_result(rep, {"front_label_style": "thai"}),
                                            with_closing=False)
        self.assertIn(". สารบัญ (หน้า ซ)\n   พบสิ่งหนึ่ง\n   ต้องเป็นอีกอย่าง", text)

    def test_the_card_has_no_repeated_template_line(self):
        rep = checker_module.Report()
        checker_module.add_front_bold(rep, "หน้าปก", [("ข้อความทั้งหน้า", True)])
        item = rep.zones[checker_module.FRONT_BOLD_ZONE][0]
        self.assertEqual(("ใช้ตัวหนาไม่ตรงตาม template", "- ข้อความทั้งหน้า: เปลี่ยนเป็นตัวหนา", ""),
                         (item["found"], item["expected"], item["fix"]))
        source = inspect.getsource(checker_module)
        for old in ("ตาม template ข้อความบนหน้านี้ต้องเป็นตัวหนาทั้งหน้า", "แก้ตัวหนาให้ตรง template ตามที่ระบุ",
                    "ทำหัวข้อเป็นตัวหนา", "ทำข้อความที่ยกมาเป็นตัวหนา"):
            self.assertNotIn(old, source)
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        self.assertIn("{% if it.rule_id == 'FORMAT.FRONT_BOLD' %}", html)

    def test_the_english_report_translates_it(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("ใช้ตัวหนาไม่ตรงตาม template", "The bold formatting does not match the template"),
                ("หน้าลงนาม 1 (หน้า ก) ใช้ตัวหนาไม่ตรงตาม template",
                 None),
                ("- ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา", "- The thesis title: change to bold"),
                ('- "การค้นคว้าอิสระ", "เรื่อง" ด้านบนชื่อเรื่อง: เปลี่ยนเป็นตัวธรรมดา',
                 '- "การค้นคว้าอิสระ", "เรื่อง" above the title: change to regular (not bold)'),
                ('- ประโยค "ได้รับการพิจารณา…" และวันที่: เปลี่ยนเป็นตัวธรรมดา',
                 '- The sentence "ได้รับการพิจารณา…" and the date: change to regular (not bold)'),
                ("- วันที่: เปลี่ยนเป็นตัวธรรมดา", "- The date: change to regular (not bold)"),
                ("- หัวข้อคณะกรรมการ: เปลี่ยนเป็นตัวหนา", "- The committee heading: change to bold"),
                ('- "Major Advisor": เปลี่ยนเป็นตัวหนา', '- "Major Advisor": change to bold'),
                ("- ข้อความทั้งหน้า: เปลี่ยนเป็นตัวหนา", "- All text on the page: change to bold"),
                ("- ชื่อนักศึกษา: เปลี่ยนเป็นตัวหนา", "- The student name: change to bold"),
                ("- ชื่อปริญญา: เปลี่ยนเป็นตัวหนา", "- The degree name: change to bold"),
                ("- ข้อความประเภทงาน: เปลี่ยนเป็นตัวหนา", "- The document-type statement: change to bold"),
                ("- ชื่อบัณฑิตวิทยาลัยและมหาวิทยาลัย: เปลี่ยนเป็นตัวหนา",
                 "- The Faculty of Graduate Studies and university name: change to bold"),
                ("- ข้อความลิขสิทธิ์: เปลี่ยนเป็นตัวหนา", "- The copyright line: change to bold"),
                ("- ปี พ.ศ.: เปลี่ยนเป็นตัวหนา", "- The year (B.E.): change to bold"),
                ('- หัวข้อ "กิตติกรรมประกาศ": เปลี่ยนเป็นตัวหนา', '- The heading "กิตติกรรมประกาศ": change to bold'),
                ('- "คำสำคัญ:": เปลี่ยนเป็นตัวธรรมดา', '- "คำสำคัญ:": change to regular (not bold)')):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            translated = i18n.tr_en(thai, pairs)
            if english:
                self.assertEqual(english, translated)
            self.assertEqual([], i18n.translation_problems(thai, translated), thai)


class Update124CommitteeTicksAndOrder(unittest.TestCase):
    """ขั้นที่ 1 ติ้ก "ตรวจแล้ว" ให้ทุกชุด และชื่อบางลำดับไม่ตรง = ส้มในหน้าสรุปผล (อัปเดต 1.24 เจ้าของ 3 ธ.ค. 2569)

    1.23 ติ้กเฉพาะชุดที่ตรง · เจ้าของ: "ระบบควรจะต้องติ้กให้สิ ... ส่วนเงื่อนไขครบไม่ครบ ก็ให้ไปแจ้งในหน้าสรุปผล" — ชื่อสมมุติทั้งหมด
    """

    TH_ADVISORY = [{"name": "รองศาสตราจารย์ ดร. สมชาย ใจดี"}, {"name": "อาจารย์ มานี มีนา"},
                   {"name": "ผู้ช่วยศาสตราจารย์ ปิติ ชูใจ"}]

    def test_the_name_key_drops_titles_qualifications_spaces_and_folds_sara_am(self):
        key = checker_module.committee_name_key
        self.assertEqual(key("รองศาสตราจารย์ ดร. สมชาย ใจดี"), key("สมชาย  ใจดี, ปร.ด. (ตัวอย่างศึกษา)"))
        self.assertEqual(key("นายสมศักดิ์ นํ้าใจ"), key("สมศักดิ์ น้ำใจ"))
        self.assertEqual(key("สมศักดิ ์ น้ำใจ"), key("สมศักดิ์ น้ำใจ"))       # วรรณยุกต์ที่หลุดเป็นคำของตัวเอง
        self.assertEqual(key("Assoc. Prof. Somchai Jaidee, Ph.D."), key("SOMCHAI JAIDEE"))
        self.assertNotEqual(key("สมชาย ใจดี"), key("สมชาย ใจดีย์"))         # ไม่ใช่ fuzzy

    def test_names_are_compared_exactly_and_in_order(self):
        compare = checker_module.compare_committee_names
        self.assertEqual(("match", []), compare(["สมชาย ใจดี", "มานี มีนา", "ปิติ ชูใจ"], self.TH_ADVISORY))
        english = [{"name": "Assoc. Prof. Somchai Jaidee"}, {"name": "Dr. Manee Meena"}]
        self.assertEqual(("match", []), compare(["Somchai Jaidee", "Manee Meena"], english))
        self.assertEqual(("order", [2, 3]), compare(["สมชาย ใจดี", "ปิติ ชูใจ", "มานี มีนา"], self.TH_ADVISORY))
        self.assertEqual(("order", [3]), compare(["สมชาย ใจดี", "มานี มีนา", "ปิติ ชูใจย์"], self.TH_ADVISORY))
        self.assertEqual(("count", []), compare(["สมชาย ใจดี", "มานี มีนา"], self.TH_ADVISORY))

    def test_sets_that_cannot_be_compared(self):
        compare = checker_module.compare_committee_names
        # เล่มอังกฤษ + รายชื่อไทยจาก MIS = คนละอักษร
        self.assertEqual(("", []), compare(["Somchai Jaidee", "Manee Meena", "Piti Chujai"], self.TH_ADVISORY))
        # อ่านไม่ชัด (ท่อนเดียวโดด ๆ) — committee_read_is_trustworthy ตัวเดียวกับที่รายงานใช้นับจำนวน
        self.assertEqual(("", []), compare(["สมชาย", "มานี มีนา", "ปิติ ชูใจ"], self.TH_ADVISORY))
        # ไม่มีข้อมูล บฑ. / อ่านรายชื่อไม่ได้เลย
        self.assertEqual(("", []), compare(["สมชาย ใจดี"], []))
        self.assertEqual(("", []), compare([], self.TH_ADVISORY))

    def test_step_one_ticks_every_set_on_the_signature_pages(self):
        ticks = checker_module.precheck_auto_ticks
        checked = {"tick": True, "note": "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"}
        preview = [{"index": 1, "label": "i"}, {"index": 2, "label": "ii"}]
        self.assertEqual({"advisory": checked, "program_head": checked, "exam": checked, "faculty_head": checked},
                         ticks(preview))
        self.assertEqual({"advisory": checked, "program_head": checked}, ticks(preview[:1]))
        self.assertEqual({}, ticks([{**preview[0], "scanned": True}, preview[1]]))   # แผ่นสแกน = ระบบไม่ได้ตรวจรายชื่อ
        self.assertEqual({}, ticks([]))                                              # ไม่พบหน้าลงนาม

    def _check(self, read, expected, language="thai"):
        """_check_committees บนหน้าลงนาม 1 หน้าเดียว — อ่านได้ตาม read ทุกช่องมีคุณวุฒิ"""
        class _Pdf:
            pages = ["p0"]

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False
        members = {k: name for k, name in enumerate(read, start=1)}
        quals = {k: "Ph.D. (Example Studies)" for k in members}
        slots = (members, quals, checker_module.BottomText("", ""), dict(members))
        rep = Report()
        with mock.patch.object(checker_module.pdfplumber, "open", return_value=_Pdf()), \
                mock.patch.object(checker_module, "signature_committee_slots", return_value=slots), \
                mock.patch.object(checker_module, "sig_visible_placeholders", return_value=[]):
            checker_module._check_committees(rep, {"advisory": expected}, [0], [""], "book.pdf", lambda i: "หน้า ก",
                                             language, {})
        committee = [(zone, i["found"], i["expected"]) for zone, items in rep.zones.items() for i in items
                     if i["rule_id"] == "FRONT.COMMITTEE"]
        return rep, committee, [h["why"] for h in rep.human_checklist]

    def test_a_name_that_differs_is_one_orange_item_without_names(self):
        rep, committee, human = self._check(["สมชาย ใจดี", "ปิติ ชูใจ", "มานี มีนา"], self.TH_ADVISORY)
        self.assertEqual([("ORANGE", "รายชื่อลำดับที่ 2, 3 ในเล่มไม่ตรงกับ บฑ.1",
                           "กรุณาตรวจสอบรายชื่อกับ บฑ.1 อีกครั้ง")], committee)
        card = rep.zones["ORANGE"][0]
        self.assertEqual("หน้าลงนาม 1 (หน้า ก)", card["location"])
        self.assertEqual("แก้รายชื่อให้ตรงตาม บฑ.1 ทั้งตัวสะกดและลำดับ", card["fix"])
        self.assertNotIn("สมชาย", card["found"] + card["expected"] + card["fix"])     # ไม่ยกรายชื่อ (อัปเดต 1.6.1)
        self.assertEqual({"Cover"}, checker_module.sheet_columns_of({**card, "section": "หน้าลงนาม"}))
        self.assertEqual(1, len(human))
        self.assertTrue(human[0].startswith("ระบบเทียบรายชื่อกับ บฑ.1 แล้ว บางลำดับไม่ตรง (ดูข้อสีส้ม) โปรดทานรายชื่อเอง"))

    def test_a_full_match_has_no_item_and_no_purple_reminder(self):
        _rep, committee, human = self._check(["สมชาย ใจดี", "มานี มีนา", "ปิติ ชูใจ"], self.TH_ADVISORY)
        self.assertEqual([], committee)
        self.assertEqual([], human)

    def test_a_wrong_count_is_the_old_red_item_only(self):
        _rep, committee, human = self._check(["สมชาย ใจดี", "มานี มีนา"], self.TH_ADVISORY)
        self.assertEqual(["RED"], [zone for zone, _found, _expected in committee])
        self.assertIn("หน้านี้มี 2 ชื่อ แต่อนุมัติไว้ 3 ชื่อ", committee[0][1])
        self.assertTrue(human[0].startswith("ระบบนับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ"))

    def test_sets_that_cannot_be_compared_keep_the_purple_reminder(self):
        _rep, committee, human = self._check(["Somchai Jaidee", "Manee Meena", "Piti Chujai"], self.TH_ADVISORY,
                                             "international")
        self.assertEqual([], committee)
        self.assertTrue(human[0].startswith("ระบบนับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ"))
        _rep, committee, human = self._check(["สมชาย", "มานี มีนา", "ปิติ ชูใจ"], self.TH_ADVISORY)
        self.assertEqual([], committee)
        self.assertTrue(human[0].startswith("ระบบอ่านรายชื่อบนหน้านี้ได้ไม่ชัด"))

    def test_the_card_text_follows_the_new_behaviour(self):
        card = next(c for c in checker_module.STAFF_CHECKS if c["id"] == "SIGNATURE_NAMES")
        self.assertIn("ระบบติ้ก \"ตรวจแล้ว\" ให้ทุกชุด", card["why"])
        self.assertIn("ชื่อบางลำดับไม่ตรงเป็นสีส้ม", card["why"])
        self.assertIn("ticks \"Checked\" for every set", card["why_en"])
        self.assertIn("a name that differs is orange", card["why_en"])

    def test_the_new_lines_translate(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai, english in (
                ("ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล", "Checked by the system — see the results on the summary page"),
                ("รายชื่อลำดับที่ 2, 3 ในเล่มไม่ตรงกับ บฑ.1", "Name no. 2, 3 in the book does not match Form GR.1"),
                ("แก้รายชื่อให้ตรงตาม บฑ.2 ทั้งตัวสะกดและลำดับ",
                 "Correct the names to match Form GR.2 in both spelling and order"),
                ("ระบบเทียบรายชื่อกับ บฑ.1 แล้ว บางลำดับไม่ตรง (ดูข้อสีส้ม) โปรดทานรายชื่อเอง รายชื่อตาม บฑ.1 คือ "
                 "1. สมชาย ใจดี", "The system compared the names with GR.1 and some do not match (see the orange item) "
                                  "— please check them by eye against GR.1")):
            translated = i18n.tr_en(thai, pairs)
            self.assertEqual(english, translated)

class Update1231FontOutlinesAndSlots(unittest.TestCase):
    """อัปเดต 1.24 — ถอดรหัสจากรูปร่าง glyph (TH SarabunPSK / Cordia New) และแถวสุดท้ายของหน้าลงนามที่เป็นกรรมการ

    ข้อมูลทั้งหมดในคลาสนี้สมมุติ: ฟอนต์สร้างจากไบต์ในเทสต์ ชื่อคนสมมุติ
    """

    TRIANGLE = [(0, 0), (100, 0), (50, 80)]
    SQUARE = [(0, 0), (60, 0), (60, 60), (0, 60)]

    @staticmethod
    def _glyph(points, short=False):
        """glyph แบบเส้นเดียว ทุกจุดอยู่บนเส้น — short=True เก็บพิกัดแบบไบต์เดียว (ฟอนต์ย่อยบางตัวบีบอัดแบบนี้)"""
        import struct
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        out = struct.pack(">hhhhh", 1, min(xs), min(ys), max(xs), max(ys))
        out += struct.pack(">H", len(points) - 1) + struct.pack(">H", 0)
        dx = [xs[0]] + [xs[i] - xs[i - 1] for i in range(1, len(xs))]
        dy = [ys[0]] + [ys[i] - ys[i - 1] for i in range(1, len(ys))]
        if short:
            flags = bytes(1 | (2 if x else 16) | (4 if y else 32) | (16 if x > 0 else 0) | (32 if y > 0 else 0)
                          for x, y in zip(dx, dy))
            body = bytes(abs(x) for x in dx if x) + bytes(abs(y) for y in dy if y)
        else:
            flags = bytes([1] * len(points))
            body = b"".join(struct.pack(">h", x) for x in dx) + b"".join(struct.pack(">h", y) for y in dy)
        out += flags + body
        return out + b"\0" * (len(out) % 2)

    def _font(self, glyphs, cmap):
        """ฟอนต์ TrueType เล็กที่สุดที่ตัวอ่านใช้: head (indexToLocFormat=1) loca glyf cmap (1,0) รูปแบบ 6"""
        import struct
        glyf, loca = b"", [0]
        for g in glyphs:
            glyf += g
            loca.append(len(glyf))
        first = min(cmap)
        ids = [cmap.get(code, 0) for code in range(first, max(cmap) + 1)]
        sub = struct.pack(">HHHHH", 6, 10 + 2 * len(ids), 0, first, len(ids)) + struct.pack(f">{len(ids)}H", *ids)
        tables = {
            "cmap": struct.pack(">HHHHI", 0, 1, 1, 0, 12) + sub,
            "glyf": glyf,
            "head": b"\0" * 50 + struct.pack(">hh", 1, 0),
            "loca": struct.pack(f">{len(loca)}I", *loca),
        }
        out, offset = struct.pack(">IHHHH", 0x00010000, len(tables), 0, 0, 0), 12 + 16 * len(tables)
        body = b""
        for tag, data in tables.items():
            out += struct.pack(">4sIII", tag.encode("ascii"), 0, offset + len(body), len(data))
            body += data + b"\0" * (-len(data) % 4)
        return out + body

    def _keys(self):
        data = self._font([b"", self._glyph(self.TRIANGLE), self._glyph(self.TRIANGLE, short=True),
                           self._glyph(self.SQUARE)], {0x41: 1, 0x42: 2, 0x43: 3})
        tables = checker_module._sfnt_tables(data)
        return data, tables, [checker_module._sfnt_outline_key(data, tables, g) for g in range(4)]

    def test_the_byte_cmap_is_read(self):
        data, tables, _keys = self._keys()
        self.assertEqual(checker_module._sfnt_byte_cmap(data, tables), {0x41: 1, 0x42: 2, 0x43: 3})

    def test_the_same_outline_gives_the_same_key_whatever_the_glyph_number_or_packing(self):
        _data, _tables, keys = self._keys()
        self.assertEqual(keys[1], keys[2])
        self.assertNotEqual(keys[1], keys[3])
        self.assertRegex(keys[1], r"^[0-9a-f]{16}$")

    def test_a_glyph_without_an_outline_is_empty(self):
        _data, _tables, keys = self._keys()
        self.assertEqual(keys[0], checker_module._EMPTY_OUTLINE)

    def test_a_composite_glyph_is_not_decoded(self):
        import struct
        composite = struct.pack(">hhhhh", -1, 0, 0, 10, 10) + b"\0" * 8
        data = self._font([b"", composite], {0x41: 1})
        tables = checker_module._sfnt_tables(data)
        self.assertEqual(checker_module._sfnt_outline_key(data, tables, 1), "")

    def test_the_table_holds_marks_and_alternates_only(self):
        table = checker_module._THAI_FONT_OUTLINES
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{16}", k) for k in table))
        values = set(table.values())
        self.assertTrue({"\u0e48", "\u0e49", "\u0e4a", "\u0e4b", "\u0e4c", "\u0e31", "\u0e35"} <= values)
        self.assertIn("\u0e0d", values)        # ญ ไม่มีเชิง (U+F70F)
        self.assertIn("2", values)              # เลขรูปสำรองของ Cordia New
        self.assertNotIn("\u0e01", values)     # glyph ปกติไม่อยู่ในตาราง

    @staticmethod
    def _c(text, x0, x1, font="AAAAAA+THSarabunPSK", top=10.0):
        return {"text": text, "x0": x0, "x1": x1, "top": top, "fontname": font}

    CODES = {"AAAAAA+THSarabunPSK": {"%": "\u0e49", "7": "2", "(cid:7)": "\u0e0d", "(cid:9)": " "}}

    def _decode(self, chars):
        return "".join(c["text"] for c in checker_module._decode_outline_glyphs(chars, self.CODES))

    def test_a_zero_width_code_after_a_thai_letter_becomes_the_mark(self):
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("%", 6, 6)]), "ก\u0e49")

    def test_a_latin_code_is_kept_when_it_cannot_be_a_mark_here(self):
        self.assertEqual(self._decode([self._c("A", 0, 6), self._c("%", 6, 6)]), "A%")         # ไม่ได้ตามหลังอักษรไทย
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("%", 6, 11)]), "ก%")        # กว้าง = อักษรจริง
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("%", 6, 6, top=40.0)]), "ก%")  # คนละบรรทัด
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("7", 6, 6)]), "ก7")          # ไม่ใช่สระ/วรรณยุกต์
        other = [self._c("ก", 0, 6, font="AAAAAB+Tahoma"), self._c("%", 6, 6, font="AAAAAB+Tahoma")]
        self.assertEqual(self._decode(other), "ก%")                                             # ฟอนต์อื่นไม่แตะ

    def test_a_code_without_any_translation_is_decoded_anywhere(self):
        self.assertEqual(self._decode([self._c("ธ", 0, 6), self._c("(cid:7)", 6, 12)]), "ธ\u0e0d")
        self.assertEqual(self._decode([self._c("(cid:9)", 0, 4), self._c("A", 4, 9)]), " A")

    def test_decoded_marks_are_not_font_damage(self):
        class Page:
            chars = [self._c("ก", 0, 6), self._c("%", 6, 6)]
        with mock.patch.object(checker_module, "_outline_glyph_codes", return_value={}):
            self.assertEqual(checker_module.font_damage_score(Page(), "ก"), 1)
        with mock.patch.object(checker_module, "_outline_glyph_codes", return_value=self.CODES):
            self.assertEqual(checker_module.font_damage_score(Page(), "ก"), 0)

    def _slots(self, rows, extra=()):
        words = SignatureCommitteeTests()._dot_then_names(rows) + list(extra)
        return signature_committee_slots(SignatureCommitteeTests._Page(842, 595, words))

    def test_the_last_row_is_a_member_when_the_institution_box_is_not_on_the_page(self):
        """เล่มจริง (3 ธ.ค. 2569): อาจารย์ 2 คนในช่องขวาบนกับช่องถัดลงมา แถวอื่นของ template รวมช่องคณบดีถมขาวหมด"""
        members, _quals, _bottom, _raw = self._slots([
            ("Candidate,", "Prof. Somsak Samut,", None, "Ph.D. (Biology)"),
            ("", "Prof. Somsri Samut,", None, "Ph.D. (Chemistry)"),
        ])
        self.assertEqual([v for _k, v in sorted(members.items()) if v], ["Somsak Samut", "Somsri Samut"])

    def test_an_institution_row_with_a_qualification_is_still_not_a_member(self):
        """ควบคุมเชิงลบ — ช่องคณบดีมีชื่อและคุณวุฒิหน้าตาเหมือนกรรมการ แต่มีคำตำแหน่ง"""
        members, _quals, _bottom, _raw = self._slots([
            ("Candidate,", "Prof. Somsak Samut,", None, "Ph.D. (Biology)"),
            ("ศาสตราจารย์ สมมุติ ใจดี,", "ศาสตราจารย์ สมมุติ ใจดี,", "ปร.ด. (เคมี)", "ปร.ด. (เคมี)"),
        ], extra=[{"text": "คณบดี", "top": 199, "x0": 60}, {"text": "คณบดี", "top": 199, "x0": 320}])
        self.assertEqual([v for _k, v in sorted(members.items()) if v], ["Somsak Samut"])

    def test_a_last_row_without_a_qualification_is_still_not_a_member(self):
        """ควบคุมเชิงลบ — เหมือน test_last_dotted_row_is_never_a_member: ไม่มีคุณวุฒิใต้ชื่อ = ไม่นับ"""
        members, _quals, _bottom, _raw = self._slots([
            ("Candidate,", "Prof. Somsak Samut,", None, "Ph.D. (Biology)"),
            ("", "Somsri Samut,"),
        ])
        self.assertEqual([v for _k, v in sorted(members.items()) if v], ["Somsak Samut"])

    def test_six_visible_rows_end_with_the_institution_row(self):
        """ครบ 6 แถว = แถวสุดท้ายคือช่องสถาบันตามตำแหน่งใน template แม้ไม่มีคำตำแหน่ง"""
        rows = [("Candidate,", "Prof. A One,", None, "Ph.D. (Biology)")]
        rows += [("", f"Prof. {n} Two,", None, "Ph.D. (Biology)") for n in ("B", "C", "D", "E")]
        rows.append(("", "Prof. F Six,", None, "Ph.D. (Biology)"))
        members, _quals, _bottom, _raw = self._slots(rows)
        found = [v for _k, v in sorted(members.items()) if v]
        self.assertEqual(len(found), 5)
        self.assertNotIn("F Six", found)


class Update1241SignatureBoxFindings(unittest.TestCase):
    """ขั้นที่ 1 แสดงข้อผิดของแต่ละชุดใต้ช่อง (อัปเดต 1.24.1 เจ้าของ 3 ธ.ค. 2569) — ผลต้องตรงกับรายงานเสมอ

    เจ้าของ: "เคสนี้แบบ ก็แจ้งไปเลยว่าผิด เพราะเป็นประธานหลักสูตร และก็ติ้กไป สีแดงด้านล่างก็ได้" — ชื่อสมมุติทั้งหมด
    """

    SEE = "ดูรายละเอียดในหน้าสรุปผล"
    CHECKED = "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"
    APPROVED = {"program_language": "international",
                "committees": {"advisory": [{"name": "Assoc. Prof. Somchai Jaidee"}, {"name": "Dr. Manee Meena"},
                                            {"name": "Dr. Piti Chujai"}],
                               "exam": [{"name": "Prof. Somsri Samut"}, {"name": "Dr. Wira Klahan"}]}}

    def test_a_set_with_findings_keeps_the_tick_and_swaps_the_line(self):
        ticks = checker_module.precheck_auto_ticks
        preview = [{"index": 1, "label": "i"}, {"index": 2, "label": "ii"}]
        red = [{"zone": "red", "found": "x"}]
        auto = ticks(preview, {"faculty_head": red})
        self.assertEqual({"tick": True, "note": self.SEE, "findings": red}, auto["faculty_head"])
        for key in ("advisory", "exam", "program_head"):
            self.assertEqual({"tick": True, "note": self.CHECKED}, auto[key])
        self.assertEqual(ticks(preview), ticks(preview, {}))
        self.assertEqual({}, ticks([{**preview[0], "scanned": True}, preview[1]], {"advisory": red}))

    def test_items_go_to_the_set_named_by_their_location(self):
        box = checker_module.signature_box_of
        sig = [1, 2]
        self.assertEqual("program_head", box("หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", sig))
        self.assertEqual("faculty_head", box("หน้าลงนาม 2 คณบดีคณะ (หน้า ii)", sig))
        self.assertEqual("advisory", box("หน้าลงนาม 1 (หน้า i)", sig))
        self.assertEqual("exam", box("หน้าลงนาม 2 (หน้า ii)", sig))
        self.assertEqual("", box("หน้าลงนาม 3 (หน้า iii)", sig))
        self.assertEqual("", box("บทคัดย่อ", sig))
        self.assertEqual("advisory", box("หน้าลงนาม 1 (หน้า i)", [1]))

    def test_the_line_drops_the_diff_tail(self):
        text = checker_module.precheck_finding_text
        self.assertEqual("ช่องคณบดีคณะ (มุมล่างขวา) สะกดชื่อคณะผิด เขียนว่า \"ก\"",
                         text({"found": "ช่องคณบดีคณะ (มุมล่างขวา) สะกดชื่อคณะผิด เขียนว่า \"ก\" (จุดต่าง: ข)",
                               "diff_tail": "(จุดต่าง: ข)"}))
        self.assertEqual("ไม่มีท่อนต่าง", text({"found": "ไม่มีท่อนต่าง", "diff_tail": ""}))

    def _book(self, folder):
        page_one = NEWLINE.join(["THESIS", "ENTITLED", "AN EXAMPLE TITLE", "i"])
        page_two = NEWLINE.join(["THESIS", "ENTITLED", "AN EXAMPLE TITLE", "ii"])
        path = Path(folder) / "book.pdf"
        path.write_bytes(_pdf_with_pages(["AN EXAMPLE TITLE", page_one, page_two, "CHAPTER I", "Body text."]))
        return str(path)

    @staticmethod
    def _slots(page):
        """หน้าลงนาม 1: อ่านได้ 2 ชื่อ (บฑ.1 มี 3) · หน้าลงนาม 2: สองชื่อสลับลำดับ + ช่องคณบดีเป็นประธานหลักสูตร"""
        quals = {1: "Ph.D. (Example Studies)", 2: "Ph.D. (Example Studies)"}
        if page.page_number == 2:
            members = {1: "Somchai Jaidee", 2: "Manee Meena"}
            bottom = checker_module.BottomText("Dean Program Director", "Program Director")
        else:
            members = {1: "Wira Klahan", 2: "Somsri Samut"}
            bottom = checker_module.BottomText("Dean Program Director Example Program", "Program Director Example Program")
        return members, quals, bottom, dict(members)

    def test_step_one_lines_are_the_report_items_of_the_same_book(self):
        import tempfile
        captured = []

        def capture(original):
            def inner(rep, *args, **kwargs):
                before = {zone: list(map(id, items)) for zone, items in rep.zones.items()}
                out = original(rep, *args, **kwargs)
                for zone, items in rep.zones.items():
                    captured.extend((zone, item) for item in items if id(item) not in before[zone])
                return out
            return inner
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(checker_module, "signature_committee_slots", side_effect=self._slots), \
                mock.patch.object(checker_module, "sig_visible_placeholders", return_value=[]):
            path = self._book(folder)
            preview = checker_module.signature_preview(path)
            self.assertEqual([1, 2], [p["index"] for p in preview])
            step_one = checker_module.signature_box_findings(path, self.APPROVED, preview)
            with mock.patch.object(checker_module, "_check_signature_boxes",
                                   side_effect=capture(checker_module._check_signature_boxes)), \
                    mock.patch.object(checker_module, "_report_exam_page_advisory_heading",
                                      side_effect=capture(checker_module._report_exam_page_advisory_heading)):
                result = checker_module.run_check(path, self.APPROVED, skip_identity_check=True)
        in_report = {id(i) for items in result["issues_by_zone"].values() for i in items}
        self.assertTrue(captured and all(id(item) in in_report for _zone, item in captured))

        class _Seen:
            zones = {zone: [i for z, i in captured if z == zone] for zone in ("RED", "ORANGE", "YELLOW")}
        self.assertEqual(checker_module.signature_box_items(_Seen, [1, 2]), step_one)
        # สิ่งที่เจ้าของขอ: ช่องคณบดีที่เป็นประธานหลักสูตร = บรรทัดแดง · บฑ.1 จำนวนไม่ตรง = แดง · บฑ.2 ลำดับไม่ตรง = ส้ม
        self.assertEqual([{"zone": "red", "found": 'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "Program Director"'}],
                         step_one["faculty_head"])
        self.assertEqual(["red"], [f["zone"] for f in step_one["advisory"]])
        self.assertIn("หน้านี้มี 2 ชื่อ แต่อนุมัติไว้ 3 ชื่อ", step_one["advisory"][0]["found"])
        self.assertEqual([{"zone": "orange", "found": "รายชื่อลำดับที่ 1, 2 ในเล่มไม่ตรงกับ บฑ.2"}], step_one["exam"])
        self.assertNotIn("program_head", step_one)
        auto = checker_module.precheck_auto_ticks(preview, step_one)
        self.assertEqual({"tick": True, "note": self.CHECKED}, auto["program_head"])
        self.assertEqual(self.SEE, auto["faculty_head"]["note"])

    def test_marks_only_red_follows_the_font_of_the_whole_book(self):
        """ข้อแดงที่ต่างแค่วรรณยุกต์เป็นส้มเมื่อฟอนต์ของเล่มเพี้ยน (Report.add) — ขั้นที่ 1 อ่านฟอนต์ทั้งเล่มเฉพาะกรณีนี้"""
        def checks(rep, *_args, **_kwargs):
            rep.add("RED", "front_matter", "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)",
                    checker_module.DetailText("ช่องคณบดีคณะ (มุมล่างขวา) สะกดชื่อคณะผิด", marks_only=True),
                    "x", "y", "FRONT.COMMITTEE")
        preview = [{"index": 0, "label": ""}, {"index": 1, "label": ""}]
        for damaged, zone in ((True, "orange"), (False, "red")):
            with mock.patch.object(checker_module.pdfplumber, "open") as opened, \
                    mock.patch.object(checker_module, "_page_text", return_value=""), \
                    mock.patch.object(checker_module, "_signature_box_checks", side_effect=checks), \
                    mock.patch.object(checker_module, "_book_fonts_damaged", return_value=damaged) as scan:
                opened.return_value.__enter__.return_value.pages = ["p0", "p1"]
                found = checker_module.signature_box_findings("book.pdf", {"committees": {}}, preview)
            self.assertEqual([zone], [f["zone"] for f in found["faculty_head"]])
            scan.assert_called_once()

    def test_no_marks_only_red_means_no_whole_book_font_scan(self):
        def checks(rep, *_args, **_kwargs):
            rep.add("RED", "front_matter", "หน้าลงนาม 2 คณบดีคณะ (หน้า ii)", "x", "y", "z", "FRONT.COMMITTEE")
        preview = [{"index": 0, "label": ""}, {"index": 1, "label": ""}]
        with mock.patch.object(checker_module.pdfplumber, "open") as opened, \
                mock.patch.object(checker_module, "_page_text", return_value=""), \
                mock.patch.object(checker_module, "_signature_box_checks", side_effect=checks), \
                mock.patch.object(checker_module, "_book_fonts_damaged") as scan:
            opened.return_value.__enter__.return_value.pages = ["p0", "p1"]
            found = checker_module.signature_box_findings("book.pdf", {"committees": {}}, preview)
        self.assertEqual([{"zone": "red", "found": "x"}], found["faculty_head"])
        scan.assert_not_called()

    def test_scanned_or_missing_signature_pages_have_no_findings(self):
        self.assertEqual({}, checker_module.signature_box_findings("book.pdf", self.APPROVED, []))
        scanned = [{"index": 1, "label": "", "scanned": True}]
        self.assertEqual({}, checker_module.signature_box_findings("book.pdf", self.APPROVED, scanned))

    def test_run_check_uses_the_shared_signature_box_step(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("_check_signature_boxes(rep, A, sig_pages, pages, pdf_path, page_ref, page_labels)", source)
        self.assertNotIn("_check_committees(", source)
        self.assertNotIn("_check_signature_heads_without_committees(", source)

    def test_the_card_text_mentions_the_lines_under_the_boxes(self):
        card = next(c for c in checker_module.STAFF_CHECKS if c["id"] == "SIGNATURE_NAMES")
        self.assertIn("แสดงข้อผิดของชุดนั้นใต้ช่อง", card["why"])
        self.assertIn("shows that set's errors under it", card["why_en"])


class Update125AppendixHeadings(unittest.TestCase):
    """หัวข้อภาคผนวกต้องหน้าตาเป็นหัวข้อและอยู่หลังบทสุดท้าย · ลำดับส่วนท้ายเล่มผิด = ส้ม (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569)

    เจ้าของ: "ให้เจ้าหน้าที่ตัดสินดีกว่า (ส้ม) แต่ทั้งนี้ ก็ไม่ควรอ่านผิด" — เล่มจริงหน้าเนื้อหาบทที่ 4 มีบรรทัด "(ภาคผนวก จ) ..."
    เป็นบรรทัดที่ 2 ของหน้า ระบบเคยนับเป็นหัวข้อภาคผนวกแล้วแดง "ลำดับที่พบ: ภาคผนวก ... แล้ว รายการอ้างอิง ..." · เนื้อหาสมมุติทั้งหมด
    """

    BODY = "This paragraph is ordinary body text that runs across the full width of the page."

    def test_heading_shapes(self):
        heading = checker_module.is_appendix_heading
        for line in ("ภาคผนวก", "ภาคผนวก ก", "ภาคผนวก ก แบบสอบถามตัวอย่าง", "ภาคผนวก (ก)", "ภาคผนวก ง.",
                     "APPENDIX", "APPENDIX A", "Appendix B: Example Data", "APPENDICES", "  APPENDIX C  "):
            self.assertTrue(heading(line), line)
        for line in ("(ภาคผนวก จ) บริบทด้านราคาคือค่ากิจกรรมตัวอย่าง", "(APPENDIX A) shows the price",
                     "- ภาคผนวก ก", "“ภาคผนวก ข”", "ดูภาคผนวก ก", "See Appendix A", "", None):
            self.assertFalse(heading(line), line)

    def _run(self, order, toc_appendix=True, body_line=None):
        """เล่มอังกฤษสองบท · order = ลำดับส่วนท้ายเล่ม ("ref", "app", "bio") · body_line = บรรทัดที่ 2 ของหน้าเนื้อหาบทที่ 1"""
        import tempfile
        toc = [(300, 800, "iii"), (230, 730, "TABLE OF CONTENTS"), (72, 700, "CHAPTER 1 INTRODUCTION 1"),
               (72, 684, "CHAPTER 2 RESULTS 3")]
        names = {"ref": "REFERENCES", "app": "APPENDIX", "bio": "BIOGRAPHY"}
        entries = [kind for kind in order if kind != "app" or toc_appendix]
        toc += [(72, 668 - 16 * k, f"{names[kind]} {5 + order.index(kind)}") for k, kind in enumerate(entries)]
        chapter1 = [(300, 800, "1"), (270, 730, "CHAPTER 1"), (255, 714, "INTRODUCTION"), (72, 690, self.BODY)]
        body = [(300, 800, "2"), (72, 730, self.BODY)] + ([(72, 714, body_line)] if body_line else []) + [
            (72, 698, self.BODY)]
        chapter2 = [(300, 800, "3"), (270, 730, "CHAPTER 2"), (265, 714, "RESULTS"), (72, 690, self.BODY)]
        tail = [(300, 800, "4"), (72, 730, self.BODY)]
        end = {"ref": [(250, 730, "REFERENCES"), (72, 700, "Doe, J. (2020). A made-up reference. Journal of Examples, 1, 1-2.")],
               "app": [(260, 730, "APPENDIX A"), (72, 700, "Made-up appendix material.")],
               "bio": [(260, 730, "BIOGRAPHY"), (72, 700, "NAME Made-up Person")]}
        pages = [toc, chapter1, body, chapter2, tail]
        pages += [[(300, 800, str(5 + k))] + end[kind] for k, kind in enumerate(order)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_placed_lines(pages))
            result = checker_module.run_check(str(path), None, "free")
        return [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    @staticmethod
    def _order(issues):
        return [(zone, i) for zone, i in issues if i["found"].startswith("ลำดับที่พบ:") and i["rule_id"] == "END.STRUCTURE"]

    def test_a_bracketed_body_line_is_not_the_appendix(self):
        issues = self._run(("ref", "app", "bio"), body_line=r"\(APPENDIX A\) shows the price of the example activity")
        self.assertEqual([], self._order(issues), issues)
        self.assertFalse([i for _z, i in issues if "ภาคผนวก" in i["found"]], issues)

    def test_a_heading_like_line_before_the_last_chapter_is_not_the_appendix(self):
        """บรรทัด "APPENDIX D." ที่ตัดบรรทัดกลางย่อหน้าในบทก่อนบทสุดท้าย — หน้าตาเหมือนหัวข้อ แต่อยู่ในเนื้อหา"""
        issues = self._run(("ref", "app", "bio"), body_line="APPENDIX D.")
        self.assertEqual([], self._order(issues), issues)

    def test_a_body_line_does_not_make_a_book_without_an_appendix_have_one(self):
        """has_appendix_body จากบรรทัดเนื้อหาเคยทำให้ฟ้อง "เล่มมีภาคผนวก แต่ไม่ปรากฏในสารบัญ" ด้วย"""
        issues = self._run(("ref", "bio"), body_line=r"\(APPENDIX A\) shows the price of the example activity")
        self.assertFalse([i for _z, i in issues if "APPENDIX" in i["found"] or "ภาคผนวก" in i["found"]], issues)
        self.assertEqual([], self._order(issues))

    def test_the_real_appendix_is_still_found(self):
        issues = self._run(("ref", "app", "bio"), toc_appendix=False)
        self.assertTrue([i for _z, i in issues if i["found"] == "เล่มมีภาคผนวก (APPENDIX) แต่ไม่ปรากฏในสารบัญ"], issues)

    def test_a_real_wrong_order_is_orange(self):
        [(zone, item)] = self._order(self._run(("app", "ref", "bio")))
        self.assertEqual("ORANGE", zone)
        self.assertTrue(item["found"].startswith("ลำดับที่พบ: ภาคผนวก (แผ่นที่ 6 ของไฟล์) แล้ว รายการอ้างอิง/บรรณานุกรม"),
                        item["found"])
        self.assertEqual("ลำดับที่ต้องเป็น: รายการอ้างอิง/บรรณานุกรม แล้ว ภาคผนวก แล้ว ประวัติผู้วิจัย", item["expected"])
        self.assertEqual("ส่วนท้ายเล่ม", item["location"])

    def test_the_other_end_matter_items_stay_red(self):
        issues = self._run(("ref", "app"))
        self.assertTrue([z for z, i in issues if i["found"].startswith("ไม่พบประวัติผู้วิจัย") and z == "RED"], issues)


class Update125AbstractBoldIsOneWholePageItem(unittest.TestCase):
    """ตัวหนาหน้าบทคัดย่อ = ข้อย่อยข้อเดียวทั้งหน้า (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569) · เนื้อหาสมมุติ

    เจ้าของ: "ข้อที่แจ้งอย่างหน้า abstract มันสามารถแจ้งเป็นทั้งหน้าได้มั้ย ว่าหน้า abstract ต้องไม่มีตัวหนา"
    """

    @staticmethod
    def _lines(*runs):
        return [{"text": text, "bold_runs": bold} for text, bold in runs]

    def test_any_bold_letters_give_one_whole_page_item(self):
        lines = self._lines(("บทคัดย่อ", ("บทคัดย่อ",)), ("สมมุติ สมมุติ,", (",",)), ("คำสำคัญ: ตัวอย่าง", ("คำสำคัญ:",)),
                            ("ABSTRACT", ("ABSTRACT",)))
        self.assertEqual([("หน้าบทคัดย่อต้องไม่มีตัวหนา", "เปลี่ยนทั้งหน้าเป็นตัวธรรมดา")],
                         checker_module.front_bold_abstract(lines))
        self.assertEqual(["- หน้าบทคัดย่อต้องไม่มีตัวหนา: เปลี่ยนทั้งหน้าเป็นตัวธรรมดา"],
                         checker_module.front_bold_items(checker_module.front_bold_abstract(lines)))

    def test_bold_punctuation_only_or_no_bold_gives_nothing(self):
        self.assertEqual([], checker_module.front_bold_abstract(self._lines(("สมมุติ,", (",",)), ("ข้อความ", ()))))
        self.assertEqual([], checker_module.front_bold_abstract([]))

    def test_other_pages_keep_their_per_part_items(self):
        self.assertEqual(["- ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา", '- "ABSTRACT": เปลี่ยนเป็นตัวธรรมดา'],
                         checker_module.front_bold_items([("ชื่อเรื่อง", True), ('"ABSTRACT"', False)]))

    def test_the_english_page_translates_the_new_line(self):
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        self.assertIn("[/^- หน้าบทคัดย่อต้องไม่มีตัวหนา: เปลี่ยนทั้งหน้าเป็นตัวธรรมดา$/g,", html)
        # ต้องมาก่อนข้อย่อยทั่วไป "- …: เปลี่ยนเป็นตัวหนา"
        self.assertLess(html.index("หน้าบทคัดย่อต้องไม่มีตัวหนา: เปลี่ยนทั้งหน้า"), html.index("[/^- (.+): เปลี่ยนเป็นตัวหนา$/g"))


class Update125ListHeadingSingular(unittest.TestCase):
    """หน้า "LIST OF ABBREVIATION" (เอกพจน์) คือหน้าคำย่อ สะกดหัวข้อผิด = ส้ม ไม่ใช่ "ไม่พบส่วน" แดง
    (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569 "ทำไมถึงผิด มันมีนะ ในหน้า ix" · ยืนยันส้ม) · เนื้อหาสมมุติ
    """

    BODY = Update115OneLineChapterHeading.BODY

    def _run(self, page_heading, toc_entry="LIST OF ABBREVIATIONS iv"):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True),
               (72, 740, toc_entry, 12, False), (72, 724, "CHAPTER 1 INTRODUCTION 1", 12, False),
               (72, 708, "CHAPTER 2 METHODS 2", 12, False)]
        abbreviations = [(300, 800, "iv", 12, False), (220, 770, page_heading, 12, True),
                         (72, 740, "MU    Made-up University", 12, False), (72, 724, "XYZ   A made-up acronym", 12, False)]
        pages = [toc, abbreviations]
        for number, (head, title) in enumerate((("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS")), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), {"program_language": "international"}, "free",
                                              skip_identity_check=True)
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if "TOC" in i["rule_id"]]

    def test_the_singular_heading_is_the_abbreviation_page(self):
        self.assertEqual(("list", "LIST OF ABBREVIATION"),
                         checker_module.front_section_kind("LIST OF ABBREVIATION\nMU Made-up University"))
        for heading, kind in (("LIST OF TABLE", "list_tables"), ("LIST OF FIGURE iv", "list_figures"),
                              ("LIST OF ILLUSTRATION", "list_figures"), ("LIST OF ABBREVIATION", "list_abbreviations"),
                              ("List of abbreviation", "list_abbreviations")):
            self.assertEqual(kind, checker_module._toc_section_kind(heading), heading)

    def test_the_criterion_is_exact_not_fuzzy(self):
        for heading in ("LIST OF ABREVIATION", "LIST OF ABBREVIATIONZ", "LIST OF MADE-UP THINGS", "LIST OF"):
            self.assertEqual(("", ""), checker_module.front_section_kind(heading + "\nMU Made-up University"), heading)

    def test_the_page_gets_an_orange_spelling_item_not_a_red_not_found(self):
        items = self._run("LIST OF ABBREVIATION")
        self.assertFalse([i for i in items if "ไม่พบส่วนดังกล่าว" in str(i["found"])], items)
        self.assertFalse([i for i in items if i["zone"] == "RED"], items)
        [item] = [i for i in items if i["rule_id"] == "FRONT.TOC_HEADING_SPELLING"]
        self.assertEqual("ORANGE", item["zone"])
        self.assertEqual("หน้า iv", item["location"])
        self.assertTrue(str(item["found"]).startswith('หัวข้อหน้านี้เขียนว่า "LIST OF ABBREVIATION"'), item["found"])
        self.assertEqual('หัวข้อหน้านี้ต้องเป็น "LIST OF ABBREVIATIONS" ตาม template', item["expected"])
        self.assertEqual('แก้หัวข้อเป็น "LIST OF ABBREVIATIONS"', item["fix"])

    def test_the_page_counts_for_the_toc_page_number(self):
        """สารบัญระบุหน้าผิด ยังเทียบเลขหน้ากับหน้านั้นได้ — แปลว่าหน้านี้ถูกนับเป็นหน้ารายการจริง"""
        items = self._run("LIST OF ABBREVIATION", toc_entry="LIST OF ABBREVIATIONS v")
        self.assertTrue([i for i in items if i["rule_id"] == "FRONT.TOC_PAGE_REF"
                         and "แต่หัวข้อเริ่มจริงหน้า iv" in str(i["found"])], items)
        self.assertFalse([i for i in items if "ไม่พบส่วนดังกล่าว" in str(i["found"])], items)

    def test_a_correct_heading_has_no_item(self):
        self.assertEqual([], [i for i in self._run("LIST OF ABBREVIATIONS") if i["zone"] in ("RED", "ORANGE")])

    def test_a_page_that_is_not_a_list_still_gives_the_red_not_found(self):
        items = self._run("MADE-UP HEADING")
        self.assertTrue([i for i in items if i["zone"] == "RED" and "ไม่พบส่วนดังกล่าวในเล่ม" in str(i["found"])], items)

    def test_the_english_page_translates_the_new_lines(self):
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        for pattern in ('[/^หัวข้อหน้านี้ต้องเป็น ("[^"]*") ตาม template$/g,', '[/^แก้หัวข้อเป็น ("[^"]*")$/g,',
                        '[/หัวข้อหน้านี้เขียนว่า ("[^"]*")/g,'):
            self.assertIn(pattern, html)


class Update125MissingSignatureBoxes(unittest.TestCase):
    """ช่องลงนามแถวล่างที่หายทั้งช่อง = แดง (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569 "ถ้าหายไปเลยแบบนี้ แดงไปเลย") · เนื้อหาสมมุติ

    เล่มจริงหน้าลงนาม 1 ไม่มีแถวล่างเลย — ไม่มีช่องคณบดีบัณฑิตวิทยาลัย (มุมล่างซ้าย) และช่องประธานหลักสูตร (มุมล่างขวา)
    """

    EN_TOP = ("Thematic paper\nentitled\nA MADE-UP STUDY TITLE\nwas submitted to the Faculty of Graduate Studies, Mahidol University\n"
              "for the degree of Master of Arts\non 02 January 2026\nThematic Paper Advisory Committee\n"
              "Mr. Made-up Person\nCandidate\nAsst. Prof. Example Advisor, Ph.D.\nMajor advisor\n")
    EN_EXAM = EN_TOP.replace("Thematic Paper Advisory Committee", "Thematic Paper Examination Committee")
    TH_TOP = ("สารนิพนธ์\nเรื่อง\nการศึกษาสมมุติ\nได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
              "คณะกรรมการที่ปรึกษาสารนิพนธ์\nนายสมมุติ ตัวอย่าง\nผู้วิจัย\n")
    EN_GRAD = "Prof. Example Person, Ph.D.\nDean\nFaculty of Graduate Studies\nMahidol University\n"
    EN_CHAIR = "Assoc. Prof. Example Chair, Ph.D.\nProgram Director\nMaster of Arts Program in Example Studies\n"
    TH_GRAD = "ศาสตราจารย์ สมมุติ ตัวอย่าง\nคณบดีบัณฑิตวิทยาลัย\nมหาวิทยาลัยมหิดล\n"
    TH_CHAIR = "รองศาสตราจารย์ สมมุติ ประธาน\nประธานหลักสูตรศิลปศาสตรมหาบัณฑิต\nสาขาวิชาตัวอย่าง\n"

    def _missing(self, kind, text):
        return checker_module.missing_signature_boxes(kind, text)

    def test_page_1_with_both_boxes_has_nothing_missing(self):
        self.assertEqual((), self._missing("advisory", self.EN_TOP + self.EN_GRAD + self.EN_CHAIR))
        self.assertEqual((), self._missing("advisory", self.TH_TOP + self.TH_GRAD + self.TH_CHAIR))

    def test_page_1_with_no_bottom_row_misses_both_boxes(self):
        self.assertEqual(("grad_dean", "programme"), self._missing("advisory", self.EN_TOP))
        self.assertEqual(("grad_dean", "programme"), self._missing("advisory", self.TH_TOP))

    def test_page_1_missing_one_box(self):
        self.assertEqual(("programme",), self._missing("advisory", self.EN_TOP + self.EN_GRAD))
        self.assertEqual(("grad_dean",), self._missing("advisory", self.TH_TOP + self.TH_CHAIR))

    def test_a_wrong_title_in_the_chair_box_is_not_a_missing_box(self):
        """ช่องขวาพิมพ์ "Director" = ข้อตำแหน่งเดิม (_check_programme_head_title) ไม่ใช่ช่องหาย"""
        self.assertEqual((), self._missing("advisory", self.EN_TOP + self.EN_GRAD + "Example Head, Ph.D.\nDirector\n"))

    def test_page_2(self):
        faculty = "Assoc. Prof. Example Head, Ph.D.\nDean\nFaculty of Example Sciences\n"
        self.assertEqual((), self._missing("exam", self.EN_TOP + self.EN_GRAD + faculty))
        self.assertEqual(("grad_dean", "faculty"), self._missing("exam", self.EN_TOP))
        self.assertEqual(("grad_dean",), self._missing("exam", self.EN_TOP + "Example Head, Ph.D.\nDirector\nInstitute of Examples\n"))
        # Dean ที่เดียว บอกไม่ได้ว่าช่องไหนหาย = ไม่แจ้ง
        self.assertEqual((), self._missing("exam", self.EN_TOP + self.EN_GRAD))
        # ช่องขวาเป็นตำแหน่งอื่นของหัวหน้าส่วนงาน (รองอธิการบดีของวิทยาเขต) ไม่ใช่ช่องหาย
        self.assertEqual((), self._missing("exam", self.TH_TOP + self.TH_GRAD + "รองอธิการบดีฝ่ายวิทยาเขตตัวอย่าง\n"))

    def test_an_unreadable_page_is_not_judged(self):
        """ไม่มีประโยค template ของหน้าลงนาม (ข้อความอ่านไม่ได้) = ไม่ตัดสิน"""
        self.assertEqual((), self._missing("advisory", "A MADE-UP STUDY TITLE\nMr. Made-up Person\n"))
        self.assertEqual((), self._missing("advisory", ""))

    def _report(self, page_1, page_2):
        rep = checker_module.Report()
        checker_module._report_missing_signature_boxes(rep, [1, 2], ["cover", page_1, page_2],
                                                       lambda idx: "หน้า " + "กข"[idx - 1])
        return rep.zones

    def test_one_red_item_names_both_boxes(self):
        zones = self._report(self.EN_TOP, self.EN_EXAM + self.EN_GRAD
                             + "Example Head, Ph.D.\nDean\nFaculty of Example Sciences\n")
        self.assertEqual([], zones["ORANGE"] + zones["YELLOW"])
        [item] = zones["RED"]
        self.assertEqual("หน้าลงนาม 1 ประธานหลักสูตร (หน้า ก)", item["location"])
        self.assertEqual("ไม่พบช่องลงนามของคณบดีบัณฑิตวิทยาลัย (มุมล่างซ้าย) และประธานหลักสูตร (มุมล่างขวา) บนหน้านี้",
                         item["found"])
        self.assertEqual("หน้าลงนาม 1 ต้องมีช่องลงนามของคณบดีบัณฑิตวิทยาลัยและประธานหลักสูตร ตาม template", item["expected"])
        self.assertEqual("เพิ่มช่องคณบดีบัณฑิตวิทยาลัยที่มุมล่างซ้าย และช่องประธานหลักสูตรที่มุมล่างขวาตาม template", item["fix"])
        self.assertEqual("FRONT.COMMITTEE", item["rule_id"])
        # ขั้นที่ 1 ขึ้นใต้ช่องประธานหลักสูตร
        self.assertEqual("program_head", checker_module.signature_box_of(item["location"], [1, 2]))

    def test_one_missing_box_names_that_box(self):
        zones = self._report(self.EN_TOP + self.EN_GRAD, self.EN_EXAM + "Example Head, Ph.D.\nDirector\n")
        self.assertEqual(["หน้าลงนาม 1 ประธานหลักสูตร (หน้า ก)", "หน้าลงนาม 2 คณบดีบัณฑิตวิทยาลัย (หน้า ข)"],
                         [i["location"] for i in zones["RED"]])
        self.assertEqual(["ไม่พบช่องลงนามของประธานหลักสูตร (มุมล่างขวา) บนหน้านี้",
                          "ไม่พบช่องลงนามของคณบดีบัณฑิตวิทยาลัย (มุมล่างซ้าย) บนหน้านี้"], [i["found"] for i in zones["RED"]])
        self.assertEqual("exam", checker_module.signature_box_of(zones["RED"][1]["location"], [1, 2]))

    def test_complete_pages_have_no_item(self):
        zones = self._report(self.EN_TOP + self.EN_GRAD + self.EN_CHAIR,
                             self.EN_EXAM + self.EN_GRAD + "Example Head, Ph.D.\nDean\nFaculty of Example Sciences\n")
        self.assertEqual({"RED": [], "ORANGE": [], "YELLOW": []}, zones)

    def test_it_runs_with_or_without_committee_lists_and_suppresses_the_name_item(self):
        source = inspect.getsource(checker_module._check_signature_boxes)
        self.assertLess(source.index("_report_missing_signature_boxes("), source.index("_check_committees("))
        committees = inspect.getsource(checker_module._check_committees)
        guard = committees.split("missing_signature_boxes(kind, pages[idx])", 1)[1]
        self.assertIn("_check_signature_institution(", guard.split("return handled_any", 1)[0])

    def test_the_english_page_translates_the_new_lines(self):
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        for line in ("ไม่พบช่องลงนามของคณบดีบัณฑิตวิทยาลัย \\(มุมล่างซ้าย\\) และประธานหลักสูตร \\(มุมล่างขวา\\) บนหน้านี้$/g",
                     "หน้าลงนาม (\\d) ต้องมีช่องลงนามของประธานหลักสูตร ตาม template$/g",
                     "เพิ่มช่องคณบดีบัณฑิตวิทยาลัยที่มุมล่างซ้ายตาม template$/g", " คณบดีบัณฑิตวิทยาลัย \\(หน้า/g"):
            self.assertIn(line, html)


class Update125AbstractDegreeAfterADot(unittest.TestCase):
    """บทคัดย่อ: "ชื่อ นามสกุล. ดร." (จุดแทนจุลภาค) = "ดร." อยู่ช่องคุณวุฒิ ไม่ใช่นำหน้า (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569
    "ตำแหน่งทางวิชาการของเขามันดันไปอยู่ท้ายนะ และแจ้งไม่ครบคนด้วย") · เนื้อหาสมมุติ"""

    BLOCK = "สมมุติ ตัวอย่าง, รศ.ดร., ทดลอง สมมติ, ผศ.ดร., ปรีชา ดีมา. ดร."

    def test_the_third_person_is_split_into_name_and_qualification(self):
        # จุดแทนจุลภาคยังติดไปกับชื่อที่แยกได้ (แบบเดิม MissingCommaBetweenNameAndDegree) — ข้อส้มตัดออกตอนยกชื่อ
        self.assertEqual((["สมมุติ ตัวอย่าง", "ทดลอง สมมติ", "ปรีชา ดีมา."], ["รศ.ดร.", "ผศ.ดร.", "ดร."]),
                         checker_module.split_abstract_committee(self.BLOCK))

    def test_the_dot_is_the_existing_missing_comma_item(self):
        self.assertEqual([("ปรีชา ดีมา. ดร.", "ปรีชา ดีมา, ดร.")],
                         checker_module.abstract_committee_missing_degree_commas(self.BLOCK))

    def test_all_three_people_are_in_the_orange_rank_item(self):
        rep = checker_module.Report()
        checker_module._report_rank_qualifications(rep, checker_module.abstract_committee_people(self.BLOCK), [],
                                                   "บทคัดย่อไทย (หน้า v)")
        [item] = rep.zones["ORANGE"]
        self.assertTrue(item["found"].endswith(
            '"สมมุติ ตัวอย่าง, รศ.ดร.", "ทดลอง สมมติ, ผศ.ดร.", "ปรีชา ดีมา, ดร."'), item["found"])
        self.assertEqual([], rep.zones["RED"])

    def test_the_old_longest_tail_still_wins_when_it_leaves_a_name(self):
        self.assertEqual((["SOMCHAI JAIDEE", "JOHN DOE"], ["D. Eng.", "Ph.D."]),
                         checker_module.split_abstract_committee("SOMCHAI JAIDEE D. Eng., JOHN DOE, Ph.D."))
        self.assertEqual((["สมชาย ใจดี"], ["ปร.ด."]), checker_module.split_abstract_committee("สมชาย ใจดี ปร.ด."))


class Update125TurnitinFormat2Step(unittest.TestCase):
    """Turnitin เกิน 25% + เล่มรูปแบบ 2 = บรรทัด (3) "ไม่ต้องใช้บทที่ 2 ในการตรวจ" (อัปเดต 1.25 ถ้อยคำเจ้าของ 3 ธ.ค. 2569)"""

    def _summary(self, book_format, value=28):
        rep = checker_module.Report()
        checker_module._report_turnitin(rep, {"similarity": value})
        checker_module._add_turnitin_format2_step(rep, book_format)
        return [checker_module._summary_sentence(i, skip_location=True).split(NEWLINE) for i in rep.zones["RED"]]

    def test_format_2_adds_line_3_after_the_library_line(self):
        [lines] = self._summary(2)
        self.assertEqual(checker_module.SUMMARY_INDENT + "กรณีที่ไม่สามารถปรับแก้ไขร้อยละการคัดลอกได้ กรุณาติดต่อหอสมุดฯ "
                         "เพื่อขอยกเว้น (Exclude) คำที่เป็นคำศัพท์เฉพาะได้", lines[-2])
        self.assertEqual(checker_module.SUMMARY_INDENT + "(3) ไม่ต้องใช้บทที่ 2 ในการตรวจ", lines[-1])

    def test_format_1_and_unknown_are_unchanged(self):
        for book_format in (1, None):
            [lines] = self._summary(book_format)
            self.assertEqual(5, len(lines), book_format)
            self.assertNotIn("(3)", "\n".join(lines))

    def test_under_the_limit_has_no_item(self):
        self.assertEqual([], self._summary(2, value=20))

    def test_the_line_is_added_once(self):
        rep = checker_module.Report()
        checker_module._report_turnitin(rep, {"similarity": 30})
        checker_module._add_turnitin_format2_step(rep, 2)
        checker_module._add_turnitin_format2_step(rep, 2)
        self.assertEqual(1, rep.zones["RED"][0]["notice"].count("(3)"))

    def test_the_format_comes_from_approved_data_then_the_book(self):
        summary_first = [(1, "SUMMARY", 5, "", 0), (2, "PUBLICATION", 9, "", 0)]
        intro_first = [(1, "INTRODUCTION", 5, "", 0), (2, "LITERATURE REVIEW", 9, "", 0)]
        self.assertEqual(2, checker_module.turnitin_book_format({"format": "2"}, intro_first))
        self.assertEqual(1, checker_module.turnitin_book_format({"format": "1"}, summary_first))
        self.assertEqual(2, checker_module.turnitin_book_format({}, summary_first))
        self.assertEqual(1, checker_module.turnitin_book_format(None, intro_first))

    def test_run_check_and_the_step_1_answer_use_it(self):
        run_source = inspect.getsource(checker_module.run_check)
        self.assertIn("_add_turnitin_format2_step(rep, book_format)", run_source)
        self.assertIn('"book_format": book_format', run_source)
        report = {"issues_by_zone": {"RED": [], "ORANGE": [{"rule_id": "TURNITIN.SIMILARITY", "found": "x", "location": "ไฟล์ Turnitin",
                                                            "expected": "", "fix": "", "part": "-"}], "YELLOW": []},
                  "context": {"book_format": 2}}
        result = checker_module.apply_turnitin_answer(report, {"choice": "value", "similarity": 40})
        [item] = [i for i in result["issues_by_zone"]["RED"] if i["rule_id"] == "TURNITIN.SIMILARITY"]
        self.assertTrue(item["notice"].endswith("(3) ไม่ต้องใช้บทที่ 2 ในการตรวจ"), item["notice"])

    def test_the_english_page_translates_line_3(self):
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        self.assertIn("[/^(\\(\\d+\\) )?ไม่ต้องใช้บทที่ 2 ในการตรวจ$/g, '$1Chapter 2 does not need to be included in the check.'],", html)


class Update125PublicationsIsOrange(unittest.TestCase):
    """ชื่อบท 2 รูปแบบ 2 "PUBLICATIONS" = ส้ม ถ้อยคำเดิม (อัปเดต 1.25 เจ้าของ "PUBLICATIONS หรือ PUBLICATION เอาเป็นสีส้มละกัน")"""

    def test_only_the_exact_plural_of_chapter_2_in_format_2(self):
        orange = checker_module.chapter_title_orange_spelling
        self.assertTrue(orange("PUBLICATIONS", 2, 2))
        self.assertTrue(orange("Publications", 2, 2))
        for title, chapter, option in (("PUBLICATIONSS", 2, 2), ("PUBLICATIONS", 1, 2), ("PUBLICATIONS", 2, 1),
                                       ("PUBLICATION", 2, 2), ("SUMMARYS", 1, 2), ("", 2, 2)):
            self.assertFalse(orange(title, chapter, option), (title, chapter, option))

    def _chapter_items(self, chapter_2):
        import tempfile
        body = Update115OneLineChapterHeading.BODY
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True),
               (72, 740, "CHAPTER 1 SUMMARY 1", 12, False), (72, 724, f"CHAPTER 2 {chapter_2} 2", 12, False)]
        pages = [toc]
        for number, (head, title) in enumerate((("CHAPTER 1", "SUMMARY"), ("CHAPTER 2", chapter_2)), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, body, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, "strict")
        return [(zone, i) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]
                if i["rule_id"] == "BODY.OPTION2" and "บทที่ 2" in i["location"]]

    def test_end_to_end(self):
        [(zone, item)] = self._chapter_items("PUBLICATIONS")
        self.assertEqual("ORANGE", zone)
        self.assertEqual("บทที่ 2 ในสารบัญ (หน้า iii) และในเนื้อหา (หน้า 2)", item["location"])
        self.assertTrue(item["found"].startswith('ชื่อบทในเล่มเขียนว่า "PUBLICATIONS"'), item["found"])
        self.assertEqual('ตามประกาศ 2569 ควรเป็น "PUBLICATION"', item["expected"])
        self.assertEqual([], self._chapter_items("PUBLICATION"))
        # ชื่อบทอื่นที่ผิดยังแดง
        self.assertEqual(["RED"], [zone for zone, _i in self._chapter_items("PUBLICATIONZ")])

    def test_run_check_uses_the_old_wording_with_orange(self):
        source = inspect.getsource(checker_module.run_check)
        block = source.split("soft_spelling = all(chapter_title_orange_spelling(", 1)[1].split("# ---------- ส่วนท้ายเล่ม", 1)[0]
        self.assertIn('rep.add("ORANGE" if soft_spelling else "RED", part, where, found,', block)
        self.assertIn("f'ตามประกาศ 2569 ควรเป็น \"{expected_title}\"'", block)


class Update1251DoctorTitleWording(unittest.TestCase):
    """ข้อส้มคุณวุฒิกรรมการ: มี "ดร." / "Dr." ในช่องคุณวุฒิ = ถ้อยคำ "…หรือคำนำหน้าชื่อ (เช่น ดร.)…"
    (อัปเดต 1.25.1 เจ้าของ 3 ธ.ค. 2569 "ใช้ถ้อยคำใหม่ของทีม") · ตำแหน่งทางวิชาการล้วน = ถ้อยคำเดิม · เนื้อหาสมมุติ"""

    NEW = "คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) ไม่ใช่วุฒิการศึกษา: "
    OLD = "คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการ ไม่ใช่วุฒิการศึกษา: "

    def _found(self, block):
        rep = checker_module.Report()
        checker_module._report_rank_qualifications(rep, checker_module.abstract_committee_people(block), [],
                                                   "บทคัดย่อไทย (หน้า v)")
        [item] = rep.zones["ORANGE"]
        self.assertEqual("FRONT.ABSTRACT_QUALIFICATION", item["rule_id"])
        return item["found"]

    def test_a_doctor_title_uses_the_new_wording(self):
        for block, shown in (
                ("สมมุติ ตัวอย่าง, ดร., ทดลอง สมมติ, ปร.ด.", '"สมมุติ ตัวอย่าง, ดร."'),
                ("สมมุติ ตัวอย่าง, รศ.ดร., ทดลอง สมมติ, ผศ.", '"สมมุติ ตัวอย่าง, รศ.ดร.", "ทดลอง สมมติ, ผศ."'),
                ("JOHN SAMPLE, Dr., JANE EXAMPLE, Ph.D.", '"JOHN SAMPLE, Dr."'),
                ("JOHN SAMPLE, Assoc. Prof. Dr., JANE EXAMPLE, Ph.D.", '"JOHN SAMPLE, Assoc. Prof. Dr."')):
            self.assertEqual(self.NEW + shown, self._found(block), block)

    def test_academic_ranks_only_keep_the_old_wording(self):
        for block, shown in (
                ("สมมุติ ตัวอย่าง, รศ., ทดลอง สมมติ, ผศ.", '"สมมุติ ตัวอย่าง, รศ.", "ทดลอง สมมติ, ผศ."'),
                ("JOHN SAMPLE, Assoc. Prof., JANE EXAMPLE, Ph.D.", '"JOHN SAMPLE, Assoc. Prof."')):
            self.assertEqual(self.OLD + shown, self._found(block), block)

    def test_a_real_degree_with_dr_does_not_count(self):
        """"Dr.PH" เป็นวุฒิจริง ไม่อยู่ในข้อ — คนอื่นที่เป็นตำแหน่งล้วนยังได้ถ้อยคำเดิม"""
        self.assertEqual(self.OLD + '"JANE EXAMPLE, Asst. Prof."',
                         self._found("JOHN SAMPLE, Dr.PH, JANE EXAMPLE, Asst. Prof."))

    def test_english_wording(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        self.assertEqual('A committee member\'s qualification is an academic rank or a name title (such as Dr.), '
                         'not a degree: "สมมุติ ตัวอย่าง, ดร."', i18n.tr_en(self.NEW + '"สมมุติ ตัวอย่าง, ดร."', pairs))
        self.assertEqual('A committee member\'s qualification is an academic rank, not a degree: "JOHN SAMPLE, Prof."',
                         i18n.tr_en(self.OLD + '"JOHN SAMPLE, Prof."', pairs))


class Update1252SignaturePagesFollowPageOrder(unittest.TestCase):
    """หน้าลงนามยึดลำดับหน้าเสมอ (อัปเดต 1.25.2 เจ้าของ 3 ธ.ค. 2569 "คุณต้องรู้สิต่อจากหน้าปกต้องเป็นหน้าลงนาม 1 เสมอ")

    เล่มจริงหน้า i หัวข้อ "Thesis Advisory Committee" แต่คนแรกพิมพ์บทบาท "Chair" และช่องล่างขวาเป็นช่องคณบดีคณะ
    (คัดมาจากหน้า ii ทั้งช่อง) — ระบบเห็น CHAIR ถือว่าเป็นหน้าสอบ (สลับหน้า) จึงข้ามข้อตำแหน่งช่องประธานหลักสูตร · เนื้อหาสมมุติ
    """

    PAGE_1 = ("Thesis\nentitled\nA MADE-UP STUDY\nThesis Advisory Committee\nMr. Made-up Student\nCandidate\n"
              "Asst. Prof. Example Advisor, Ph.D.\nChair\nDr. Example Member, Ph.D.\nMajor advisor\n")
    PAGE_2 = "Thesis\nentitled\nA MADE-UP STUDY\nThesis Examination Committee\nExample Chair, Ph.D.\nChair\n"
    RIGHT = "Assoc. Prof. Example Head, Ph.D.\nDean\nFaculty of Example Engineering"
    BOTTOM = checker_module.BottomText("Prof. Example Grad, Ph.D. Dean Faculty of Graduate Studies " + RIGHT, RIGHT)
    DIRECTOR_RIGHT = "Assoc. Prof. Example Chair, Ph.D.\nProgram Director\nMaster of Science Program in Example"
    GOOD_BOTTOM = checker_module.BottomText("Dean Faculty of Graduate Studies " + DIRECTOR_RIGHT, DIRECTOR_RIGHT)

    def test_both_kinds_of_evidence_on_one_page_is_unknown(self):
        kind = checker_module._committee_page_kind
        self.assertEqual("", kind(self.PAGE_1))
        self.assertEqual("", kind("คณะกรรมการที่ปรึกษาสมมุติ\nประธานคณะกรรมการ\nกรรมการ"))
        # หลักฐานฝั่งเดียวเหมือนเดิม
        self.assertEqual("exam", kind(self.PAGE_2))
        self.assertEqual("advisory", kind("Thesis Advisory Committee\nMajor advisor\nCo-advisor"))
        self.assertEqual("exam", kind("คณะกรรมการสอบสมมุติ\nประธานกรรมการ"))
        self.assertEqual("", kind("A MADE-UP STUDY"))

    def _committees(self, page_1=None, bottom_1=None, approved=None):
        pages = [page_1 or self.PAGE_1, self.PAGE_2]
        bottoms = [bottom_1 or self.BOTTOM, self.GOOD_BOTTOM.replace("Program Director", "Dean")]
        bottoms[1] = checker_module.BottomText(bottoms[1], "Dean\nFaculty of Example Engineering")
        calls = iter([({1: "A B"}, {1: "Ph.D."}, bottoms[0], {1: "A B"}),
                      ({1: "C D"}, {1: "Ph.D."}, bottoms[1], {1: "C D"})])

        class _Pdf:
            pages = [object(), object()]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        rep = Report()
        approved = approved or {"degree_cover_en": "Master of Science (Example Studies)"}
        with mock.patch.object(checker_module.pdfplumber, "open", lambda _p: _Pdf()), \
                mock.patch.object(checker_module, "signature_committee_slots", lambda _pg: next(calls)), \
                mock.patch.object(checker_module, "sig_visible_placeholders", lambda _pg: []):
            checker_module._check_committees(rep, {"advisory": ["A B"], "exam": ["C D"]}, [0, 1], pages, "x.pdf",
                                             lambda i: ["หน้า i", "หน้า ii"][i], "international", approved)
        return rep

    def test_the_programme_head_box_is_checked_by_page_order(self):
        rep = self._committees()
        reds = [(i["location"], i["found"]) for i in rep.zones["RED"] if "ใช้ตำแหน่ง" in i["found"]]
        self.assertEqual([("หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", 'ช่องประธานหลักสูตร (มุมล่างขวา) ใช้ตำแหน่ง "Dean"')], reds)
        # ช่องเป็นของคนอื่นทั้งช่อง = ไม่แจ้งส้มชื่อหลักสูตรของช่องเดียวกันซ้ำ
        self.assertEqual([], [i for i in rep.zones["ORANGE"] if "ประธานหลักสูตร" in i["location"]])
        # หลักฐานสองฝั่ง = ไม่ขึ้นม่วง "อาจสลับหน้ากัน"
        self.assertEqual([], [h for h in rep.human_checklist if "สลับ" in h["why"]])

    def test_a_correct_programme_head_box_still_gets_the_programme_name_check(self):
        """ตำแหน่งถูก = ข้อชื่อหลักสูตร (ส้ม) ยังทำงานเหมือนเดิม — ชื่อสาขาไม่ตรง"""
        rep = self._committees(bottom_1=self.GOOD_BOTTOM,
                               approved={"degree_cover_en": "Master of Science (Different Field)"})
        self.assertEqual([], [i for i in rep.zones["RED"] if "ใช้ตำแหน่ง" in i["found"] and "หน้า i)" in i["location"]])
        self.assertTrue([i for i in rep.zones["ORANGE"] if i["location"].startswith("หน้าลงนาม 1 ประธานหลักสูตร")],
                        rep.zones["ORANGE"])

    def test_a_clearly_swapped_page_keeps_the_purple_note_and_the_check(self):
        """หลักฐานฝั่งเดียวขัดลำดับหน้า = ม่วงเหมือนเดิม แต่ข้อตำแหน่งยังตรวจตามลำดับหน้า"""
        rep = self._committees(page_1="Thesis\nentitled\nA MADE-UP STUDY\nThesis Examination Committee\nChair\n")
        self.assertEqual(["หน้าลงนาม 1 (หน้า i)"], [h["item"] for h in rep.human_checklist if "สลับ" in h["why"]])
        self.assertTrue([i for i in rep.zones["RED"] if i["location"] == "หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)"])

    def test_no_check_is_skipped_because_of_the_heading(self):
        for fn in (checker_module._check_signature_heads_without_committees, checker_module._report_missing_signature_boxes):
            self.assertNotIn("_committee_page_kind", inspect.getsource(fn), fn.__name__)
        source = inspect.getsource(checker_module._check_committees)
        self.assertNotIn('heading_kind in (', source)
        self.assertIn("if not head_wrong and not", source)

    def test_step_1_and_the_report_use_the_same_checks(self):
        source = inspect.getsource(checker_module._signature_box_checks)
        self.assertIn("_check_signature_boxes(", source)
        self.assertEqual("program_head",
                         checker_module.signature_box_of("หน้าลงนาม 1 ประธานหลักสูตร (หน้า i)", [0, 1]))


class Update1253AckUppercaseName(unittest.TestCase):
    """ชื่อผู้เขียนท้ายกิตติกรรมประกาศพิมพ์ตัวใหญ่ทั้งหมด = ผ่าน (อัปเดต 1.25.3 เจ้าของ 3 ธ.ค. 2569 "มันมีชื่อนักศึกษานะ
    แค่มันเป็นตัวพิมพ์ใหญ่ แต่ก็มี ดังนั้นต้องไม่ผิดสิ") · ข้อมูลสมมุติ"""

    BOOK = Update118AcknowledgementsOverOnePage

    def _author_items(self, ack_line):
        pages = self.BOOK()._book(1)
        ack = pages[3]
        self.assertIn("ACKNOWLEDGEMENTS", ack)
        pages[3] = ack.replace(self.BOOK.NAME, ack_line)
        issues = self.BOOK._issues(pages, {"student_name": f"Mr. {self.BOOK.NAME}"})
        return [i for i in issues if i.get("rule_id") == "FRONT.ACK_AUTHOR"]

    def test_an_all_capital_name_passes(self):
        self.assertEqual([], self._author_items(self.BOOK.NAME.upper()))
        self.assertEqual([], self._author_items(self.BOOK.NAME.lower()))
        self.assertEqual([], self._author_items(self.BOOK.NAME))

    def test_a_missing_name_is_still_red(self):
        [item] = self._author_items("The made-up author")
        self.assertEqual("RED", item["zone"])
        self.assertEqual("ไม่พบชื่อผู้เขียนในส่วนท้ายของกิตติกรรมประกาศ", str(item["found"]))


class Update1253QualificationIsNeverAName(unittest.TestCase):
    """คุณวุฒิ (PH.D. ฯลฯ ทุกตัวพิมพ์) ไม่นับเป็นชื่อกรรมการ แม้อยู่ช่องแรกของบรรทัด (อัปเดต 1.25.3 เจ้าของ 3 ธ.ค. 2569
    "PH.D ก็เป็นคุณวุฒิที่ถูก" · "รายชื่อก็ไม่ตรง บฑ.1 นะเช็คใหม่") — เล่มจริงพิมพ์ "PH.D., ชื่อ, PH.D., ชื่อ, …" · ชื่อสมมุติ"""

    BLOCK = ("PH.D., ALPHA EXAMPLE, PH.D., BRAVO EXAMPLE, PH.D., CHARLIE EXAMPLE, PH.D., DELTA EXAMPLE")
    PAGE = "MADE-UP TITLE\nM.Sc. (MADE-UP STUDIES)\nTHESIS ADVISORY COMMITTEE: " + BLOCK + "\nABSTRACT\nMade-up text."
    NAMES = ["ALPHA EXAMPLE", "BRAVO EXAMPLE", "CHARLIE EXAMPLE", "DELTA EXAMPLE"]

    def test_a_leading_qualification_is_not_a_name(self):
        names, _degrees = checker_module.split_abstract_committee(self.BLOCK)
        self.assertEqual(self.NAMES, [n.strip() for n in names])
        people = checker_module.abstract_committee_people(self.BLOCK)
        self.assertEqual(self.NAMES, [n for n, _q in people])
        self.assertEqual(["DELTA EXAMPLE"], [n for n, quals in people if not quals])
        for case in ("Ph.D.", "ph.d.", "M.D.", "ปร.ด."):
            names, _d = checker_module.split_abstract_committee(f"{case}, ALPHA EXAMPLE, {case}")
            self.assertEqual(["ALPHA EXAMPLE"], [n.strip() for n in names], case)
        # คุณวุฒิต่อจากคุณวุฒิอีกตัวเหมือนเดิม
        names, _d = checker_module.split_abstract_committee("ALPHA EXAMPLE, M.D., PH.D., BRAVO EXAMPLE, PH.D.")
        self.assertEqual(["ALPHA EXAMPLE", "BRAVO EXAMPLE"], [n.strip() for n in names])
        # ตัวย่อไม่มีจุดช่องแรกยังเป็นไปตามกฎ 1.22 (นับเฉพาะต่อจากคุณวุฒิ)
        self.assertEqual("FRCOST", checker_module.abstract_committee_people("FRCOST, ALPHA EXAMPLE, Ph.D.")[0][0])

    def _report(self, approved_count):
        committees = {"advisory": [{"name": f"กรรมการสมมุติ {k}", "role": ""} for k in range(approved_count)]}
        rep = Report()
        _check_abstract_committees(rep, committees, [0], [], [self.PAGE], lambda i: "หน้า iv")
        return rep

    def test_only_the_last_name_has_no_qualification(self):
        rep = self._report(4)
        found = [i["found"] for i in rep.zones["RED"] if "ไม่มีคุณวุฒิต่อท้าย" in i["found"]]
        self.assertEqual(['ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: "DELTA EXAMPLE"'], found)

    def test_the_count_is_compared_with_the_advisory_form(self):
        self.assertTrue(checker_module.committee_read_is_trustworthy(self.NAMES))
        rep = self._report(2)
        found = [i["found"] for i in rep.zones["RED"] if "บฑ.1" in i["found"]]
        self.assertEqual(["รายชื่อเกินจากที่ได้รับอนุมัติใน บฑ.1: หน้านี้มี 4 ชื่อ แต่อนุมัติไว้ 2 ชื่อ"], found)
        # จำนวนตรง = ไม่มีข้อจำนวน
        self.assertEqual([], [i for i in self._report(4).zones["RED"] if "บฑ.1" in i["found"]])


class Update1254TitleExtraSpacesAreNotReported(unittest.TestCase):
    """ช่องว่างเกินในชื่อเรื่องไม่ใช่จุดที่ต้องแก้ (อัปเดต 1.25.4 เจ้าของ 4 ธ.ค. 2569 "แค่เรื่องช่องว่างนี้ น่าจะไม่ต้องเป็น
    ประเด็นที่ต้องแก้นะ ถ้าสะกดผิด หรือคำผิดมากกว่า") — กลับคำสั่ง 6 ต.ค. 2569 · ชื่อเรื่องสมมุติ"""

    TITLE = "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุกรณีศึกษาชมรมตัวอย่าง"

    def _report(self, printed, status="typo"):
        rep = Report()
        compared = {"status": status, "actual": printed, "score": 0.9}
        rep.add("RED", "front_matter", "บทคัดย่อภาษาไทย (หน้า ง)",
                checker_module.title_mismatch_detail("ชื่อเรื่อง", compared, self.TITLE),
                f'ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: "{self.TITLE}"', "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")
        return rep

    def test_one_extra_word_and_three_extra_spaces_names_only_the_word(self):
        printed = "ผลของ โปรแกรมฝึกสมองโดยใช้เกมกระดานสนุกในผู้สูงอายุกรณีศึกษา ชมรมตัว อย่าง"
        rep = self._report(printed)
        [card] = rep.zones["RED"]
        self.assertEqual(['ให้ลบ "สนุก" ออก'], list(card["fix_steps"]))
        self.assertEqual('มี "สนุก" เกินมา', card["diff_tail"])
        self.assertNotIn("ช่องว่าง", str(card["found"]))
        text = checker_module.plain_summary(checker_module.check_result(rep))
        self.assertIn('   ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องลบ "สนุก" ออก\n'
                      f'   ต้องแก้ไขเป็น: "{self.TITLE}"', text)
        self.assertNotIn("ช่องว่าง", text)

    def test_spaces_alone_still_pass_and_a_wrong_word_is_still_named(self):
        spaced = "ผลของ โปรแกรมฝึกสมอง โดยใช้เกมกระดาน ในผู้สูงอายุ กรณีศึกษาชมรมตัวอย่าง"
        self.assertEqual("exact", checker_module.compare_values(spaced, self.TITLE, "title")["status"])
        rep = self._report("ผลของ โปรแกรมฝึกสมองด้วยเกมกระดาน ในผู้สูงอายุกรณีศึกษาชมรมตัวอย่าง")
        steps = rep.zones["RED"][0]["fix_steps"]
        self.assertTrue(steps)
        self.assertFalse([s for s in steps if "ช่องว่าง" in s], steps)

    def test_the_title_check_no_longer_asks_for_spaces(self):
        source = inspect.getsource(checker_module.title_mismatch_detail)
        self.assertNotIn("spaces=True,", source)
        self.assertIn("analyze_diff(compared['actual'], expected, case=True)", source)



class Update1255BrowalliaGlyphCodes(unittest.TestCase):
    """อัปเดต 1.25.5 (เจ้าของ "Fix both" 4 ธ.ค. 2569): Browallia New ที่ Word ฝังมา ToUnicode ชี้วรรณยุกต์/การันต์/เลขไปที่ตัวละติน
    — ถอดจากรูปร่าง glyph แบบ 1.24 · ข้อมูลสมมุติทั้งหมด (รหัส glyph ไม่ใช่ข้อความจากเล่ม)"""

    FONT = "AAAAAC+BrowalliaNew-Bold"
    CODES = {FONT: {"?": "่", "^": "์", "Z": "2", "[": "5", "\\": "6", "]": "9"},
             "AAAAAA+THSarabunPSK": {"7": "2"}}

    @staticmethod
    def _c(text, x0, x1, font=FONT, top=10.0):
        return {"text": text, "x0": x0, "x1": x1, "top": top, "fontname": font}

    def _decode(self, chars):
        return "".join(c["text"] for c in checker_module._decode_outline_glyphs(chars, self.CODES))

    def test_every_browallia_style_is_read_by_shape(self):
        for name in ("AAAAAC+BrowalliaNew", "AAAAAC+BrowalliaNew-Bold", "AAAAAE+BrowalliaNew-Italic",
                     "AAAAAG+BrowalliaNew-BoldItalic", "BrowalliaUPC", "AAAAAB+BrowalliaUPC,Bold"):
            with self.subTest(name=name):
                self.assertTrue(checker_module._OUTLINE_FONT.search(name))
                self.assertTrue(checker_module._BROWALLIA_FONT.search(name))
        for name in ("AAAAAA+THSarabunPSK", "AAAAAB+Tahoma", "AAAAAB+BrowalliaNewX"):
            with self.subTest(name=name):
                self.assertFalse(checker_module._BROWALLIA_FONT.search(name))

    def test_the_table_holds_browallia_marks_and_digits(self):
        values = list(checker_module._THAI_FONT_OUTLINES.values())
        self.assertGreaterEqual(len(values), 498)
        self.assertTrue(set("0123456789") <= set(values))
        self.assertTrue({"่", "้", "์"} <= set(values))

    def test_a_zero_width_mark_and_a_wide_year_are_decoded(self):
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("?", 6, 6)]), "ก่")
        self.assertEqual(self._decode([self._c("ส", 0, 6), self._c("^", 6, 6)]), "ส์")
        year = [self._c(ch, 6 * k, 6 * k + 6) for k, ch in enumerate("Z[\\]")]
        self.assertEqual(self._decode(year), "2569")

    def test_a_mark_code_is_kept_when_it_is_a_real_letter_here(self):
        self.assertEqual(self._decode([self._c("A", 0, 6), self._c("?", 6, 6)]), "A?")
        self.assertEqual(self._decode([self._c("ก", 0, 6), self._c("?", 6, 11)]), "ก?")

    def test_digits_of_other_fonts_keep_the_1_24_rule(self):
        sarabun = "AAAAAA+THSarabunPSK"
        self.assertEqual(self._decode([self._c("ก", 0, 6, sarabun), self._c("7", 6, 6, sarabun)]), "ก7")
        other = [self._c("Z", 0, 6, "AAAAAB+Tahoma"), self._c("[", 6, 12, "AAAAAB+Tahoma")]
        self.assertEqual(self._decode(other), "Z[")

    def test_a_digit_whose_text_also_comes_from_another_glyph_is_not_decoded(self):
        codes = {"Z": "2", "–": "9", "x": "4", "5": "5", "?": "่"}
        meanings = {"Z": {"2"}, "–": {"9", None}, "x": {"4", "7"}, "5": {"5"}, "?": {"่", None}}
        self.assertEqual(checker_module._clear_digit_codes(codes, meanings), {"Z": "2", "?": "่"})


class Update1255CoverYearUnreadableIsOrange(unittest.TestCase):
    """อัปเดต 1.25.5: หน้าปกที่ฟอนต์ทำให้อ่านเพี้ยนแล้วไม่พบปี = ส้มให้เปิดดู ไม่ใช่แดง · ปีอื่นที่อ่านได้ยังแดง"""

    def _run(self, cover, unreadable):
        rep = Report()
        _check_cover_year(rep, "2569", cover, unreadable=unreadable)
        return rep

    def test_an_unreadable_cover_without_the_year_is_orange(self):
        rep = self._run("ชื่อเรื่องสมมุติ\nZ[\\]", unreadable=True)
        self.assertEqual(rep.zones["RED"], [])
        items = rep.zones[checker_module.FONT_UNREADABLE_ZONE]
        self.assertEqual([i["rule_id"] for i in items], ["FORM.FONT_UNREADABLE"])
        self.assertIn("2569", items[0]["found"])
        self.assertEqual(rep.verification[0]["checks"][0]["status"], "pending")

    def test_a_readable_cover_without_the_year_is_still_red(self):
        rep = self._run("ชื่อเรื่องสมมุติ\nบัณฑิตวิทยาลัย", unreadable=False)
        self.assertIn("ไม่พบปี 2569", rep.zones["RED"][0]["found"])

    def test_a_wrong_year_that_was_read_is_still_red(self):
        rep = self._run("ชื่อเรื่องสมมุติ\n2568", unreadable=True)
        self.assertIn("2568", rep.zones["RED"][0]["found"])

    def test_run_check_passes_the_cover_damage(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("unreadable=cover_idx in font_damaged", source)


class Update1255TocBoldIgnoresDotLeaders(unittest.TestCase):
    """อัปเดต 1.25.5: จุดนำสายตาตัวธรรมดาในสารบัญไม่นับในสัดส่วนตัวหนาของหัวข้อ · หัวข้อที่ไม่หนาจริงยังฟ้อง"""

    class _Page:
        chars = []

        def __init__(self, words):
            self.words = words

        def extract_words(self, **_kwargs):
            return self.words

    @staticmethod
    def _line(parts, top=100):
        return [{"text": text, "fontname": font, "top": top, "x0": 10 + 60 * k}
                for k, (text, font) in enumerate(parts)]

    def _ratio(self, parts):
        lines = checker_module._font_lines(self._Page(self._line(parts)))
        self.assertEqual(len(lines), 1)
        return lines[0]["bold_ratio"]

    def test_a_bold_heading_with_plain_leaders_is_bold(self):
        bold, plain = "AAAAAA+SampleFont-Bold", "AAAAAA+SampleFont"
        self.assertEqual(self._ratio([("บทที่", bold), ("1", bold), ("บทนำ", bold),
                                      ("." * 60, plain), ("1", bold)]), 1.0)
        self.assertEqual(self._ratio([("บทนำ", bold), ("…" * 20, plain), ("3", bold)]), 1.0)
        self.assertEqual(self._ratio([("บทนำ", bold)] + [(".", plain)] * 30 + [("3", bold)]), 1.0)

    def test_a_plain_heading_is_still_not_bold(self):
        bold, plain = "AAAAAA+SampleFont-Bold", "AAAAAA+SampleFont"
        self.assertLess(self._ratio([("บทที่", plain), ("1", plain), ("บทนำ", plain),
                                     ("." * 60, bold), ("1", bold)]), 0.8)

    def test_quoted_headings_do_not_carry_the_leader(self):
        strip = checker_module._strip_trailing_leader
        self.assertEqual(strip("บทที่ 1 บทนำ ........"), "บทที่ 1 บทนำ")
        self.assertEqual(strip("บทนำ........1"), "บทนำ")
        self.assertEqual(strip("ภาคผนวก ก . . . . ."), "ภาคผนวก ก")
        self.assertEqual(strip("บทนำ …"), "บทนำ")
        self.assertEqual(strip("Ph.D."), "Ph.D.")
        self.assertEqual(strip("บทนำ"), "บทนำ")



class Update1255FreeModeTocTitles(unittest.TestCase):
    """อัปเดต 1.25.5 (เจ้าของ "Add to 1.25.5" 4 ธ.ค. 2569): โหมดยกเว้นบท ชื่อบทสารบัญ≠เนื้อหาทั้งชื่อ ได้ข้อแบบเดียวกันทุกบท
    ไม่ว่าฝั่งไหนบังเอิญตรงชื่อประกาศ · ต่างแค่พิมพ์ผิดยังชี้ฝั่ง ("Point to the side") · โหมด strict ไม่เปลี่ยน · ชื่อบทสมมติ"""

    NEUTRAL = "ชื่อบทในสารบัญกับในเนื้อหาไม่ตรงกัน"
    CHAPTERS_TOC = ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 LITERATURE REVIEW 2"]

    def _run(self, toc_title, body_title, mode="free"):
        toc = [("iii", "TABLE OF CONTENTS", self.CHAPTERS_TOC + [f"CHAPTER 3 {toc_title} 3"])]
        chapters = (("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "LITERATURE REVIEW"), ("CHAPTER 3", body_title))
        issues = Update121TocSplitLinesAndFreeTitles()._run(toc, chapters, mode=mode)
        return [i for i in issues if "บทที่ 3" in i["location"] or "ชื่อบท" in str(i["found"])]

    def _assert_neutral(self, toc_title, body_title):
        items = self._run(toc_title, body_title)
        self.assertEqual(len(items), 1, items)
        [item] = items
        self.assertEqual(item["rule_id"], "FRONT.TOC")
        self.assertEqual(item["zone"], "ORANGE")
        self.assertEqual(item["location"], "บทที่ 3 (หน้า 3)")
        self.assertEqual(item["found"], f'{self.NEUTRAL}: สารบัญพิมพ์ "{toc_title}" ส่วนเนื้อหาพิมพ์ "{body_title}"')
        self.assertEqual(item["expected"], "ชื่อบทในสารบัญกับในเนื้อหาต้องสะกดตรงกัน")
        self.assertNotIn("ต้องแก้เป็น", item["expected"])

    def test_free_mode_when_the_body_happens_to_match_the_announcement(self):
        self._assert_neutral("MADE-UP SITUATION ANALYSIS", "RESEARCH METHODOLOGY")

    def test_free_mode_when_the_contents_happen_to_match_the_announcement(self):
        self._assert_neutral("RESEARCH METHODOLOGY", "MADE-UP SITUATION ANALYSIS")

    def test_free_mode_when_neither_side_matches(self):
        self._assert_neutral("MADE-UP SITUATION ANALYSIS", "MADE-UP FIELD ANALYSIS")

    def test_strict_mode_still_lets_the_announcement_decide(self):
        items = self._run("MADE-UP SITUATION ANALYSIS", "RESEARCH METHODOLOGY", mode="strict")
        self.assertTrue(items)
        self.assertFalse([i for i in items if self.NEUTRAL in str(i["found"])], items)
        self.assertEqual({i["zone"] for i in items}, {"RED"}, items)
        source = inspect.getsource(checker_module.run_check)
        self.assertIn('if chapters_mode == "free" and not _toc_titles_differ_by_a_typo(toc_title, title):', source)

    # ---------- เจ้าของ "Point to the side" (4 ธ.ค. 2569): ต่างแค่พิมพ์ผิด ยังชี้ฝั่ง ----------
    def _pointed(self, toc_title, body_title):
        items = self._run(toc_title, body_title)
        self.assertEqual(len(items), 1, items)
        self.assertEqual(items[0]["zone"], "ORANGE")
        self.assertNotIn(self.NEUTRAL, items[0]["found"])
        return items[0]

    def test_free_mode_points_to_a_contents_typo(self):
        item = self._pointed("RESEARCH METHODOLGY", "RESEARCH METHODOLOGY")
        self.assertEqual(item["location"], "สารบัญ (หน้า iii) บทที่ 3")
        self.assertIn('ชื่อบทในสารบัญเขียนว่า "RESEARCH METHODOLGY"', item["found"])
        self.assertEqual(item["expected"], 'ต้องแก้เป็น "RESEARCH METHODOLOGY"')

    def test_free_mode_points_to_a_body_typo(self):
        item = self._pointed("RESEARCH METHODOLOGY", "RESEARCH METHODOLGY")
        self.assertEqual(item["location"], "บทที่ 3 (หน้า 3)")
        self.assertIn('ชื่อบทในเนื้อหาเขียนว่า "RESEARCH METHODOLGY"', item["found"])
        self.assertEqual(item["expected"], 'ต้องแก้เป็น "RESEARCH METHODOLOGY"')

    def test_the_typo_measure(self):
        typo = checker_module._toc_titles_differ_by_a_typo
        self.assertTrue(typo("CONCLUSION AND RECOMMENDATONS", "CONCLUSION AND RECOMMENDATIONS"))
        self.assertTrue(typo("Research Methodology", "RESEARCH METHODOLOGY"))
        self.assertTrue(typo("บทนำ", "บทน่ำ"))                     # ต่างแค่วรรณยุกต์
        self.assertFalse(typo("RESULTS", "STUDY RESULTS"))
        self.assertFalse(typo("MADE-UP SITUATION ANALYSIS", "RESEARCH METHODOLOGY"))



class Update126StrandedFrontHeading(unittest.TestCase):
    """อัปเดต 1.26 (เจ้าของ 4 ธ.ค. 2569 "Orange"): หัวข้อสารบัญ/สารบัญตาราง/สารบัญรูปภาพที่ค้างท้ายหน้า แล้วรายการเริ่มหน้าถัดไป
    → หน้าถัดไปเป็นหน้าของหัวข้อนั้น + ส้ม FRONT.HEADING_NEW_PAGE ข้อละหัวข้อ · ข้อมูลสมมติ"""

    BODY = Update115OneLineChapterHeading.BODY

    @staticmethod
    def _front():
        return ["ปก",
                "ABSTRACT\nบรรทัดบทคัดย่อ\nบรรทัดบทคัดย่อ\n120 pages\nสารบัญ\nช",
                "ซ\nหน้า\nกิตติกรรมประกาศ ค\nบทคัดย่อภาษาไทย ง\nบทคัดย่อภาษาอังกฤษ ฉ\nบทที่ 1 บทนำ 1\n"
                "ภาคผนวก 100\nประวัติผู้วิจัย 110\nสารบัญตาราง",
                "ฌ\nตาราง หน้า\n1.1 ตารางสมมุติ 5\n2.1 ตารางสมมุติ 20\nสารบัญรูปภาพ",
                "ญ\nภาพที่ หน้า\n1.1 ภาพสมมุติ 6",
                "1\nบทที่ 1\nบทนำ"]

    def test_a_heading_alone_on_the_last_line_is_stranded(self):
        held = checker_module.stranded_front_heading
        self.assertEqual(held("บรรทัดบทคัดย่อ\n120 pages\nสารบัญ\nช"), ("toc", "สารบัญ"))
        self.assertEqual(held("บรรทัด\nTABLE OF CONTENTS"), ("toc", "TABLE OF CONTENTS"))
        self.assertEqual(held("รายการ 5\nLIST OF FIGURES\nvii"), ("list", "LIST OF FIGURES"))

    def test_the_word_in_a_sentence_or_an_entry_is_not_a_heading(self):
        held = checker_module.stranded_front_heading
        self.assertEqual(held("บรรทัด\nรายละเอียดดูได้จากสารบัญ"), ("", ""))
        self.assertEqual(held("หน้า\nบทที่ 1 บทนำ 1\nสารบัญตาราง ฌ"), ("", ""))       # รายการสารบัญมีเลขหน้า
        self.assertEqual(held("สารบัญ\nช"), ("", ""))                               # หน้าที่มีแต่หัวข้อ = หน้าของหัวข้อเอง

    def test_each_list_page_gets_its_heading(self):
        pages = self._front()
        moved = checker_module.move_stranded_front_headings(pages, 20)
        self.assertEqual(moved, [(1, 2, "สารบัญ"), (2, 3, "สารบัญตาราง"), (3, 4, "สารบัญรูปภาพ")])
        kinds = [checker_module.front_section_kind(page)[0] for page in pages]
        self.assertEqual(kinds, ["", "abstract_en", "toc", "list", "list", ""])
        self.assertNotIn("สารบัญ", pages[1])                                       # หน้าที่หัวข้อค้างไม่มีหัวข้อนั้นแล้ว
        self.assertEqual([checker_module._extract_page_label(page) for page in pages[1:5]], ["ช", "ซ", "ฌ", "ญ"])

    def test_normal_front_matter_is_not_touched(self):
        pages = ["ABSTRACT\nบรรทัด\n120 pages\nช", "ซ\nสารบัญ\nหน้า\nบทที่ 1 บทนำ 1\nภาคผนวก 100",
                 "ฌ\nสารบัญตาราง\nตาราง หน้า\n1.1 ตารางสมมุติ 5"]
        before = list(pages)
        self.assertEqual(checker_module.move_stranded_front_headings(pages, 20), [])
        self.assertEqual(pages, before)

    def test_a_next_page_with_its_own_heading_or_no_list_is_not_taken(self):
        own = ["ABSTRACT\nบรรทัด\nสารบัญ\nช", "ซ\nกิตติกรรมประกาศ\nบรรทัดขอบคุณ"]
        self.assertEqual(checker_module.move_stranded_front_headings(own, 20), [])
        prose = ["ABSTRACT\nบรรทัด\nสารบัญ\nช", "ซ\nบรรทัดเนื้อความธรรมดา\nอีกบรรทัด"]
        self.assertEqual(checker_module.move_stranded_front_headings(prose, 20), [])

    def _run(self, stranded):
        import tempfile
        abstract = [(300, 800, "v", 12, False), (260, 770, "ABSTRACT", 12, False),
                    *[(72, 740 - 16 * k, self.BODY, 12, False) for k in range(3)], (72, 680, "120 pages", 12, False)]
        toc = [(300, 800, "vi", 12, False)]
        if stranded:
            abstract.append((230, 100, "TABLE OF CONTENTS", 12, True))
        else:
            toc.append((230, 720, "TABLE OF CONTENTS", 12, True))        # ใต้แถบหัวกระดาษ
        toc += [(500, 700, "Page", 12, False)]
        toc += [(72, 680 - 16 * k, text, 12, True) for k, text in enumerate(       # หัวข้อหลักในสารบัญหนาตาม template
            ["ABSTRACT v", "CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 2", "APPENDIX 3"])]
        pages = [abstract, toc]
        for number, (head, title) in enumerate((("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS")), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        pages.append([(300, 800, "3", 12, False), (270, 770, "APPENDIX", 14, True), (72, 720, self.BODY, 12, False)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, "free")
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def test_the_book_is_read_as_if_the_heading_were_on_the_list_page(self):
        normal, stranded = self._run(False), self._run(True)
        new = [i for i in stranded if i["rule_id"] == "FRONT.HEADING_NEW_PAGE"]
        self.assertEqual(len(new), 1, stranded)
        [item] = new
        self.assertEqual(item["zone"], "ORANGE")
        self.assertEqual(item["location"], "TABLE OF CONTENTS (หน้า vi)")
        self.assertEqual(item["found"], 'หัวข้อ "TABLE OF CONTENTS" อยู่ท้ายหน้า v แต่รายการเริ่มหน้า vi')
        self.assertEqual(item["expected"], "หัวข้อต้องขึ้นหน้าใหม่ อยู่บนหน้าเดียวกับรายการ")
        key = lambda i: (i["zone"], i["rule_id"], i["location"], i["found"])
        self.assertEqual(sorted(map(key, (i for i in stranded if i is not item))), sorted(map(key, normal)))
        self.assertFalse([i for i in normal if i["rule_id"] == "FRONT.HEADING_NEW_PAGE"])

    def test_the_rule_and_its_english(self):
        from ethesis_rules import RULE_CATALOG
        self.assertEqual(RULE_CATALOG["FRONT.HEADING_NEW_PAGE"]["failure_zone"], "ORANGE")
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai in ('หัวข้อ "สารบัญ" อยู่ท้ายหน้า ช แต่รายการเริ่มหน้า ซ',
                     "หัวข้อต้องขึ้นหน้าใหม่ อยู่บนหน้าเดียวกับรายการ",
                     'แทรกตัวแบ่งหน้าก่อนหัวข้อ "สารบัญ" ให้หัวข้อขึ้นไปอยู่บนสุดของหน้า ซ'):
            english = i18n.tr_en(thai, pairs)
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertFalse(re.search(r"[ก-๙]{2,}", english.replace('"สารบัญ"', "").replace("หน้า", "")), english)



class Update1261TocPageStartingWithChapter(unittest.TestCase):
    """อัปเดต 1.26.1 (เจ้าของ 5 ธ.ค. 2569 "Fix it"): หน้าสารบัญต่อที่ไม่มีหัวข้อ "สารบัญ (ต่อ)" แต่ขึ้นต้นด้วยชื่อบทเดิมซ้ำ
    ไม่มีเลขหน้า ("บทที่ 3 <ชื่อบท>   หน้า") ต้องนับเป็นหน้าสารบัญ · บรรทัดนั้นเป็นหัวต่อของบทเดิม ไม่ใช่รายการใหม่ · ข้อมูลสมมติ"""

    BODY = Update115OneLineChapterHeading.BODY
    FIRST = NEWLINE.join(["ซ", "สารบัญ", "หน้า", "บทที่ 1 บทนำสมมุติ 1", "1.1 หัวข้อสมมุติ 1", "บทที่ 2 ทบทวนสมมุติ 5",
                          "2.1 หัวข้อสมมุติ 5", "บทที่ 3 วิธีสมมุติ 20", "3.1 หัวข้อสมมุติ 20", "3.2 หัวข้อสมมุติ 22"])

    def _scan(self, second, third=None):
        pages = [self.FIRST, second] + ([third] if third else [])
        return checker_module._toc_continuation_pages(pages, 0, len(pages))

    def test_a_listing_page_that_starts_with_the_chapter_line_is_contents(self):
        rows = ["3.3 หัวข้อสมมุติ 24", "บทที่ 4 ผลสมมุติ 30", "4.1 หัวข้อสมมุติ 30", "บรรณานุกรม 90", "ภาคผนวก 111"]
        same_line = NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ หน้า"] + rows)          # หัวคอลัมน์ต่อท้ายบรรทัดชื่อบท
        own_line = NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ", "หน้า"] + rows)          # หัวคอลัมน์บรรทัดของตัวเอง
        english = NEWLINE.join(["iv", "CHAPTER 3 METHODS Page", "3.3 Sample 24", "CHAPTER 4 RESULTS 30", "REFERENCES 90"])
        no_header = NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ"] + rows)                 # ไม่มีหัวคอลัมน์ ทั้งหน้าเป็นรายการ
        for page in (same_line, own_line, english, no_header):
            self.assertEqual(self._scan(page), [0, 1], page)

    def test_a_page_that_starts_with_a_contents_chapter_line_is_still_contents(self):
        """พฤติกรรมเดิม (เล่มที่ 1): บรรทัดบทในสารบัญมีเลขหน้าต่อท้าย ไม่ใช่หัวบท"""
        page = NEWLINE.join(["iv", "CHAPTER 4 RESULTS 23", "4.1 Findings 23", "REFERENCES 52", "BIOGRAPHY 60"])
        self.assertEqual(self._scan(page), [0, 1])

    def test_the_first_chapter_page_after_the_contents_stops_the_scan(self):
        prose = [self.BODY] * 6 + ["ตามรายงานปี 2563", "ข้อมูลจากการสำรวจ 2564", "ผลการศึกษาครั้งก่อน 2565"]
        for chapter in (NEWLINE.join(["1", "บทที่ 1", "บทนำสมมุติ"] + prose),
                        NEWLINE.join(["1", "บทที่ 1 บทนำสมมุติ"] + prose),
                        NEWLINE.join(["1", "CHAPTER 1", "INTRODUCTION"] + prose)):
            self.assertEqual(self._scan(chapter), [0], chapter)
        listing = NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ หน้า", "3.3 หัวข้อสมมุติ 24", "บรรณานุกรม 90", "ภาคผนวก 111"])
        self.assertEqual(self._scan(listing, NEWLINE.join(["1", "บทที่ 1", "บทนำสมมุติ"] + prose)), [0, 1])

    def test_only_the_repeated_chapter_line_is_a_header(self):
        def lines(*pages):
            return [(idx, line) for idx, page in enumerate(pages) for line in page.split(NEWLINE)]
        repeat = checker_module.toc_repeated_chapter_lines
        second = NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ หน้า", "3.3 หัวข้อสมมุติ 24", "บทที่ 4 ผลสมมุติ 30"])
        toc = lines(self.FIRST, second)
        self.assertEqual([toc[k][1] for k in sorted(repeat(toc))], ["บทที่ 3 วิธีสมมุติ หน้า"])
        split = NEWLINE.join(["ฌ", "บทที่ 3", "วิธีสมมุติ", "3.3 หัวข้อสมมุติ 24", "บทที่ 4 ผลสมมุติ 30"])
        toc = lines(self.FIRST, split)
        self.assertEqual([toc[k][1] for k in sorted(repeat(toc))], ["บทที่ 3", "วิธีสมมุติ"])
        # มีเลขหน้า = รายการจริง · เลขบทใหม่ = บทใหม่ · หน้าแรกของสารบัญ = รายการจริง → ไม่ข้าม (ข้อเดิมยังตรวจ)
        for page in (NEWLINE.join(["ฌ", "บทที่ 3 วิธีสมมุติ 20", "3.3 หัวข้อสมมุติ 24"]),
                     NEWLINE.join(["ฌ", "บทที่ 4 ผลสมมุติ", "4.1 หัวข้อสมมุติ 30"])):
            self.assertEqual(repeat(lines(self.FIRST, page)), set(), page)
        self.assertEqual(repeat(lines(self.FIRST)), set())

    def _run(self, repeated):
        import tempfile
        toc = [(300, 800, "iii", 12, False), (230, 770, "TABLE OF CONTENTS", 12, True), (500, 750, "Page", 12, False)]
        toc += [(72, 730 - 16 * k, text, 12, False) for k, text in enumerate(
            ["CHAPTER 1 INTRODUCTION 1", "1.1 Background 1", "CHAPTER 2 REVIEW 2", "2.1 Theory 2",
             "CHAPTER 3 METHODS 3", "3.1 Design 3"])]
        more = [(300, 800, "iv", 12, False)]
        if repeated:                                  # ชื่อบทเดิมซ้ำต้นหน้า + หัวคอลัมน์บรรทัดเดียวกัน (แบบเล่มจริง)
            more += [(72, 770, "CHAPTER 3 METHODS", 12, False), (500, 770, "Page", 12, False)]
        else:                                         # ควบคุม: หน้าต่อแบบที่ระบบอ่านได้อยู่แล้ว
            more += [(500, 770, "Page", 12, False)]
        more += [(72, 730 - 16 * k, text, 12, False) for k, text in enumerate(
            ["3.2 Sample 3", "CHAPTER 4 RESULTS 4", "4.1 Findings 4", "REFERENCES 5", "APPENDIX 6", "BIOGRAPHY 7"])]
        pages = [toc, more]
        for number, (head, title) in enumerate((("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "REVIEW"),
                                                ("CHAPTER 3", "METHODS"), ("CHAPTER 4", "RESULTS")), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, self.BODY, 12, False) for k in range(3)]])
        for number, head in ((5, "REFERENCES"), (6, "APPENDIX"), (7, "BIOGRAPHY")):
            pages.append([(300, 800, str(number), 12, False), (260, 770, head, 14, True), (72, 720, self.BODY, 12, False)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_pdf_with_styled_lines(pages))
            result = checker_module.run_check(str(path), None, "free")
        return [dict(i, zone=zone) for zone in ("RED", "ORANGE", "YELLOW") for i in result["issues_by_zone"][zone]]

    def test_the_repeated_line_changes_nothing(self):
        repeated, control = self._run(True), self._run(False)
        key = lambda i: (i["zone"], i["rule_id"], i["location"], i["found"])
        self.assertEqual(sorted(map(key, repeated)), sorted(map(key, control)))
        toc = [i for i in repeated if i["rule_id"].startswith("FRONT.TOC")]
        self.assertFalse([i for i in toc if i["zone"] == "RED"], toc)
        self.assertFalse([i for i in toc if "ไม่มีเลขหน้า" in i["found"] or "ซ้ำ" in i["found"]], toc)



class Update127SignatureBlankLines(unittest.TestCase):
    """อัปเดต 1.27 (เจ้าของ 11 ธ.ค. 2569 "Red"): เส้นลงนามที่ใต้เส้นไม่มีชื่อ = แดง FRONT.SIGNATURE_BLANK_LINE ข้อเดียวต่อหน้า
    บอกคอลัมน์และแถว · ข้อมูลสมมติ"""

    _Page = SignatureDotsOverflowOneLine._Page
    DOTS = "………………………………"

    def _dots(self, top, sides=("L", "R"), left_end=280):
        x = {"L": (60, left_end), "R": (320, 540)}
        return [{"text": self.DOTS, "top": top, "x0": x[s][0], "x1": x[s][1]} for s in sides]

    @staticmethod
    def _text(top, side, text="KAMOL SAMPLE"):
        x0 = 60 if side == "L" else 320
        return [{"text": text, "top": top, "x0": x0, "x1": x0 + 90}]

    def _page(self, left_names=(True, False, True, False), title_dots=False, wrapped=False, left_end=280):
        """แถว 1 ผู้วิจัย + กรรมการ 1 · แถว 2-5 กรรมการ · แถว 6 ช่องสถาบัน — left_names = มีชื่อฝั่งซ้ายของแถว 2-5 ไหม"""
        words = []
        if title_dots:                                         # เส้นประใต้ชื่อเรื่อง ลากคร่อมกึ่งกลางหน้า
            words += [{"text": "……………………………………………………………………", "top": 40, "x0": 60, "x1": 540}]
            words += self._text(55, "L", "SAMPLE TITLE")
        top = 100
        for row in range(1, 6):
            words += self._dots(top, left_end=left_end)
            if wrapped and row == 3:                           # เส้นประขวาล้นขึ้นบรรทัดใหม่ (1.11) = เส้นเดียว
                words += self._dots(top + 15, ("R",))
                top += 15
            words += self._text(top + 18, "R") + self._text(top + 36, "R", "Ph.D.")
            if row == 1 or left_names[row - 2]:
                words += self._text(top + 18, "L") + self._text(top + 36, "L", "Ph.D." if row > 1 else "Candidate")
            top += 72
        words += self._dots(top) + self._text(top + 18, "L", "Dean") + self._text(top + 18, "R", "Program Director")
        return self._Page(words)

    def test_blank_lines_are_found_by_column_and_row(self):
        self.assertEqual(checker_module.signature_blank_lines(self._page()), [("L", 3), ("L", 5)])
        self.assertEqual(checker_module.signature_blank_lines(self._page((False, False, True, True))),
                         [("L", 2), ("L", 3)])

    def test_a_full_page_has_none(self):
        self.assertEqual(checker_module.signature_blank_lines(self._page((True, True, True, True))), [])

    def test_a_line_that_was_removed_is_not_blank(self):
        page = self._page((True, True, True, True))
        page._words = [w for w in page._words if not (w["top"] in (172, 190, 208) and w["x0"] == 60)]    # ลบทั้งเส้นและชื่อแถว 2 ซ้าย
        self.assertEqual(checker_module.signature_blank_lines(page), [])

    def test_title_dots_wrapped_dots_and_a_left_line_just_past_the_middle(self):
        expected = [("L", 3), ("L", 5)]
        self.assertEqual(checker_module.signature_blank_lines(self._page(title_dots=True)), expected)
        self.assertEqual(checker_module.signature_blank_lines(self._page(wrapped=True)), expected)
        # เส้นประช่องซ้ายเลยเส้นแบ่งคอลัมน์ไปนิดเดียว (เล่มจริง 0.5 pt) ยังเป็นเส้นของคอลัมน์ซ้าย
        self.assertEqual(checker_module.signature_blank_lines(self._page(left_end=319)), expected)

    def test_the_institution_row_is_not_checked(self):
        page = self._page((True, True, True, True))
        page._words = [w for w in page._words if w["text"] != "Program Director"]
        page._words += self._text(478, "L", "คณบดี")
        self.assertEqual(checker_module.signature_blank_lines(page), [])

    def test_the_committee_reading_does_not_change(self):
        full = checker_module.signature_committee_slots(self._page((True, True, True, True)))[0]
        blank = checker_module.signature_committee_slots(self._page())[0]
        self.assertEqual(sum(1 for v in blank.values() if v), sum(1 for v in full.values() if v) - 2)

    def test_one_item_per_page_and_the_wording(self):
        pages = [self._page(), self._page((True, True, True, True))]

        class _Pdf:
            def __init__(self):
                self.pages = pages

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        rep = Report()
        with mock.patch.object(checker_module.pdfplumber, "open", return_value=_Pdf()):
            checker_module._report_signature_blank_lines(rep, "x.pdf", [0, 1], lambda i: f"หน้า {'กข'[i]}")
        [item] = rep.zones["RED"]
        self.assertEqual(item["location"], "หน้าลงนาม 1 (หน้า ก)")
        self.assertEqual(item["found"], "มีเส้นลงนามที่ไม่มีชื่อ 2 เส้น (คอลัมน์ซ้าย แถวที่ 3, 5)")
        self.assertEqual(item["expected"], "ต้องมีเส้นลงนามเท่าจำนวนผู้ลงนามที่ได้รับอนุมัติ")
        self.assertEqual(item["fix"], "ลบเส้นลงนามที่ไม่มีชื่อออก")
        self.assertEqual(item["rule_id"], "FRONT.SIGNATURE_BLANK_LINE")
        self.assertEqual(checker_module.signature_blank_line_text([("L", 4), ("R", 2), ("R", 3)]),
                         "มีเส้นลงนามที่ไม่มีชื่อ 3 เส้น (คอลัมน์ซ้าย แถวที่ 4 และ คอลัมน์ขวา แถวที่ 2, 3)")
        from ethesis_rules import RULE_CATALOG
        self.assertEqual(RULE_CATALOG["FRONT.SIGNATURE_BLANK_LINE"]["failure_zone"], "RED")
        self.assertIn("_report_signature_blank_lines(rep, pdf_path, sig_pages, page_ref)",
                      inspect.getsource(checker_module.run_check))

    def test_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai in ("มีเส้นลงนามที่ไม่มีชื่อ 3 เส้น (คอลัมน์ซ้าย แถวที่ 2, 3, 5)",
                     "มีเส้นลงนามที่ไม่มีชื่อ 2 เส้น (คอลัมน์ซ้าย แถวที่ 4 และ คอลัมน์ขวา แถวที่ 3)",
                     "มีเส้นลงนามที่ไม่มีชื่อ 1 เส้น (คอลัมน์ขวา แถวที่ 2)",
                     "ต้องมีเส้นลงนามเท่าจำนวนผู้ลงนามที่ได้รับอนุมัติ", "ลบเส้นลงนามที่ไม่มีชื่อออก"):
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertFalse(re.search(r"[ก-๙]", i18n.tr_en(thai, pairs)), thai)


class Update127AbstractQualificationInParentheses(unittest.TestCase):
    """อัปเดต 1.27 (เจ้าของ 11 ธ.ค. 2569): "ชื่อ นามสกุล (ค.ด.)" = คุณวุฒิในวงเล็บ แดงข้อเดียว นับชื่อครบ ไม่ใช่สาขาวิชา · ข้อมูลสมมติ"""

    TH = ("คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติ (ค.ด.), ปราณี ทดลอง (ค.ด.), วิชัย ตัวอย่าง (สส.ด.), "
          "อรุณี ทดสอบ (ปร.ด.), สมศรี สมมติ (Ph.D.)\nบทคัดย่อ")
    EN = "THESIS ADVISORY COMMITTEE: KAMOL SAMPLE (Ph.D.), PRANEE TRIAL (Ed.D.)\nABSTRACT"

    @staticmethod
    def _advisory(n):
        return {"advisory": [{"name": f"ก{k} ข", "role": ""} for k in range(n)]}

    @staticmethod
    def _run(committees, en, th, pages):
        rep = Report()
        checker_module._check_abstract_committees(rep, committees, en, th, pages, lambda i: "หน้า ง")
        return rep

    def test_names_and_qualifications_are_read(self):
        _en, block = checker_module.abstract_committee_block(self.TH)
        people = checker_module.abstract_committee_people(block)
        self.assertEqual([n for n, _q in people], ["กมล สมมุติ", "ปราณี ทดลอง", "วิชัย ตัวอย่าง", "อรุณี ทดสอบ", "สมศรี สมมติ"])
        self.assertEqual([q for _n, q in people], [["ค.ด."], ["ค.ด."], ["สส.ด."], ["ปร.ด."], ["Ph.D."]])

    def test_one_red_item_and_nothing_else(self):
        for text, en, th, n, shown in (
                (self.TH, [], [0], 5, '"(ค.ด.)", "(ค.ด.)", "(สส.ด.)", "(ปร.ด.)", "(Ph.D.)"'),
                (self.EN, [0], [], 2, '"(Ph.D.)", "(Ed.D.)"')):
            rep = self._run(self._advisory(n), en, th, [text])
            [item] = rep.zones["RED"]
            self.assertEqual(item["found"], f"คุณวุฒิของกรรมการอยู่ในวงเล็บ: {shown}")
            self.assertEqual(item["expected"], "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีวงเล็บ")
            self.assertEqual(item["fix"], "เอาวงเล็บรอบคุณวุฒิออก แล้วคั่นชื่อกับคุณวุฒิด้วยจุลภาค")
            self.assertEqual(item["rule_id"], "FRONT.ABSTRACT")
            self.assertEqual(rep.zones["ORANGE"], [])
            self.assertEqual(rep.zones["YELLOW"], [])
        # นับได้ 5 ชื่อ — อนุมัติ 4 ยังเป็นข้อรายชื่อเกินตามเดิม
        self.assertTrue(any("5 ชื่อ" in i["found"] for i in self._run(self._advisory(4), [], [0], [self.TH]).zones["RED"]))

    def test_a_subject_in_parentheses_is_still_orange(self):
        for text, shown in (("คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติ, ปร.ด. (การพยาบาล), ปราณี ทดลอง, ค.ด.\nบทคัดย่อ",
                             '"(การพยาบาล)"'),
                            ("คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติ (การพยาบาล), ปร.ด., ปราณี ทดลอง, ค.ด.\nบทคัดย่อ",
                             '"(การพยาบาล)"'),
                            ("THESIS ADVISORY COMMITTEE: KAMOL SAMPLE, Ph.D. (NURSING)\nABSTRACT", '"(NURSING)"')):
            en = text.startswith("THESIS")
            rep = self._run({}, [0] if en else [], [] if en else [0], [text])
            self.assertEqual([i["found"] for i in rep.zones["ORANGE"]],
                             [f"รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ: {shown}"], text)
            self.assertFalse([i for i in rep.zones["RED"] if "วงเล็บ" in i["found"]], text)

    def test_both_kinds_on_one_page(self):
        text = "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติ (ค.ด.), ปราณี ทดลอง, ปร.ด. (การพยาบาล)\nบทคัดย่อ"
        rep = self._run({}, [], [0], [text])
        self.assertEqual([i["found"] for i in rep.zones["RED"]], ['คุณวุฒิของกรรมการอยู่ในวงเล็บ: "(ค.ด.)"'])
        self.assertEqual([i["found"] for i in rep.zones["ORANGE"]],
                         ['รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ: "(การพยาบาล)"'])

    def test_english(self):
        import tools.check_i18n as i18n
        _block, pairs = i18n.load_tr()
        for thai in ('คุณวุฒิของกรรมการอยู่ในวงเล็บ: "(ค.ด.)", "(Ph.D.)"',
                     "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีวงเล็บ",
                     "เอาวงเล็บรอบคุณวุฒิออก แล้วคั่นชื่อกับคุณวุฒิด้วยจุลภาค"):
            english = i18n.tr_en(thai, pairs)
            self.assertIsNotNone(i18n.tr_whole(thai, pairs), thai)
            self.assertFalse(re.search(r"[ก-๙]{2,}", english.replace('"(ค.ด.)"', "")), english)


class Update128AbstractCommaOrangeAndStrayMarks(unittest.TestCase):
    """อัปเดต 1.28 (เจ้าของ 13 ธ.ค. 2569): จุลภาคในรายชื่อกรรมการ = ส้มทุกกรณี · การันต์ที่หลุดไปหลังจุลภาค
    ("…ฤทธิ,์ ปร.ด.") ต้องไม่ตัดชื่อเป็นสองช่อง · ข้อมูลสมมติ"""

    # pdfplumber อ่านการันต์ของนามสกุลไปไว้หลังจุลภาค — พิมพ์จริงเป็น "สมมุติฤทธิ์, ปร.ด."
    STRAY = ("คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติฤทธิ,์ ปร.ด., ปราณี ทดลอง ปร.ด., "
             "วิชัย ตัวอย่าง ปร.ด.\nบทคัดย่อ")

    @staticmethod
    def _advisory(n):
        return {"advisory": [{"name": f"ก{k} ข", "role": ""} for k in range(n)]}

    @staticmethod
    def _run(committees, page, en=(), th=(0,)):
        rep = Report()
        checker_module._check_abstract_committees(rep, committees, list(en), list(th), [page], lambda i: "หน้า vi")
        return rep

    def test_marks_move_back_before_the_punctuation(self):
        fix = checker_module._marks_before_punctuation
        self.assertEqual(fix("สมมุติฤทธิ,์ ปร.ด."), "สมมุติฤทธิ์, ปร.ด.")
        self.assertEqual(fix("ทดลอง;่ ก"), "ทดลอง่; ก")
        self.assertEqual(fix("นิ.ี้ ข"), "นิี้. ข")
        # ข้อความปกติไม่เปลี่ยน
        for text in ("กมล สมมุติ, ปร.ด., ปราณี ทดลอง, Ph.D.", "SOMCHAI JAIDEE, Ph.D.; MANEE MEEJAI, Ed.D.", ""):
            self.assertEqual(fix(text), text)

    def test_three_people_with_qualifications_are_read(self):
        _en, block = checker_module.abstract_committee_block(self.STRAY)
        self.assertIn("สมมุติฤทธิ์, ปร.ด.", block)
        people = checker_module.abstract_committee_people(block)
        self.assertEqual([n for n, _q in people], ["กมล สมมุติฤทธิ์", "ปราณี ทดลอง", "วิชัย ตัวอย่าง"])
        self.assertEqual([q for _n, q in people], [["ปร.ด."]] * 3)

    def test_no_red_and_the_missing_commas_are_orange(self):
        rep = self._run(self._advisory(3), self.STRAY)
        self.assertEqual(rep.zones["RED"], [], rep.zones["RED"])
        self.assertEqual(rep.zones["YELLOW"], [])
        items = [(i["rule_id"], i["found"]) for i in rep.zones["ORANGE"]]
        self.assertEqual([r for r, _f in items], ["FRONT.ABSTRACT_COMMA"] * 2, items)
        self.assertIn('"ปราณี ทดลอง ปร.ด."', items[0][1])
        self.assertIn('"วิชัย ตัวอย่าง ปร.ด."', items[1][1])
        self.assertFalse(any("ฤทธิ" in f for _r, f in items))
        self.assertEqual(rep.verdict(), "รอยืนยัน")

    def test_every_comma_case_is_orange_and_a_book_with_only_this_is_not_passed(self):
        pages = (
            ("THESIS ADVISORY COMMITTEE: KAMOL SAMPLE Ph.D., PRANEE TRIAL, Ph.D.\nABSTRACT", (0,), ()),
            ("THESIS ADVISORY COMMITTEE: KAMOL SAMPLE, Ph.D. PRANEE TRIAL, Ph.D.\nABSTRACT", (0,), ()),
            ("THESIS ADVISORY COMMITTEE: KAMOL SAMPLE, Ph.D.; PRANEE TRIAL, Ph.D.\nABSTRACT", (0,), ()),
            ("คณะกรรมการที่ปรึกษาวิทยานิพนธ์: กมล สมมุติ ปร.ด., ปราณี ทดลอง, ปร.ด.\nบทคัดย่อ", (), (0,)),
        )
        for page, en, th in pages:
            rep = self._run(self._advisory(2), page, en, th)
            self.assertEqual(rep.zones["RED"], [], page)
            self.assertEqual(rep.zones["YELLOW"], [], page)
            self.assertEqual({i["rule_id"] for i in rep.zones["ORANGE"]}, {"FRONT.ABSTRACT_COMMA"}, page)
            self.assertEqual(rep.verdict(), "รอยืนยัน", page)

    def test_catalog_and_docs_say_orange(self):
        from ethesis_rules import RULE_CATALOG
        entry = RULE_CATALOG["FRONT.ABSTRACT_COMMA"]
        self.assertEqual(entry["failure_zone"], "ORANGE")
        self.assertEqual(checker_module.ABSTRACT_COMMA_ZONE, "ORANGE")
        self.assertNotIn("ข้อสังเกต", entry["title"])
        self.assertIn("13 ธ.ค. 2569", " ".join(entry["references"]))
        root = Path(checker_module.__file__).resolve().parent
        rules = (root / "RULES_AND_SOURCES.md").read_text(encoding="utf-8")
        row = next(l for l in rules.splitlines() if l.startswith("| `FRONT.ABSTRACT_COMMA`"))
        self.assertIn("สีส้ม", row)
        by_page = (root / ".claude" / "skills" / "ethesis-check" / "reference" / "rules-by-page.md").read_text(encoding="utf-8")
        row = next(l for l in by_page.splitlines() if "`FRONT.ABSTRACT_COMMA`" in l)
        self.assertTrue(row.rstrip().endswith("| ส้ม |"), row)
