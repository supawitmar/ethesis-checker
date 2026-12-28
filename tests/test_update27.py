"""อัปเดต 2.7 — บรรทัดประเภทเล่ม / "entitled" ("เรื่อง") เหนือชื่อเรื่องบนหน้าลงนามที่สะกดผิด = แดง
(เจ้าของอนุมัติสีและถ้อยคำ 28 ธ.ค. 2569 "แดง ทำเป็น 2.7") — ปิดช่องที่ 2.6 นับบรรทัดสะกดผิดว่า "มี" แล้วไม่แจ้งอะไรเลย

กฎ FRONT.SIGNATURE_TYPE_LINES กรณีใหม่ (_report_signature_type_spelling) · หน้าลงนามละข้อ · ทั้งสองหน้า ไทยและอังกฤษ
ตัดสินจากตำแหน่ง: บรรทัดแรกหลังเลขหน้า (และบรรทัดที่สองเมื่อคู่กับบรรทัดประเภท) — บรรทัดในชื่อเรื่องที่บังเอิญใกล้
("HYPOTHESIS" "SYNTHESIS" "เครื่อง…") ไม่ใช่ · สงสัย = ไม่แจ้ง
เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด
"""
import inspect
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import tools.check_i18n as i18n
from test_update26 import _blank_pdf
from test_update26_signature import en_book, en_sig, th_book, th_sig

_TR_BLOCK, TR_PAIRS = i18n.load_tr()
RULE = "FRONT.SIGNATURE_TYPE_LINES"
TITLE_EN = "A MADE-UP STUDY OF QUIET GARDENS"      # ตรงกับเล่มสมมุติ — ไม่มีข้อชื่อเรื่องไม่ตรงมาปน
TITLE_TH = "การศึกษาสมมุติเรื่องสวนเงียบ"


def run(texts, program_language="international", doc_type="THESIS", approved=True, title=None, extra_patches=()):
    """ตรวจเล่มสมมุติ — approved=False = ไม่มีข้อมูลอนุมัติ (ประเภทเล่มอ่านจากหน้าปก)"""
    data = None
    if approved:
        data = {"program_language": program_language, "doc_type": doc_type}
        if title is not False:
            data["title_th" if program_language == "thai" else "title_en"] = title or (
                TITLE_TH if program_language == "thai" else TITLE_EN)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        patches = [mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1])]
        patches += [mock.patch.object(checker_module, name, value) for name, value in extra_patches]
        for p in patches:
            p.start()
        try:
            return checker_module.run_check(str(path), data, "free", skip_identity_check=True)
        finally:
            for p in patches:
                p.stop()


def items(result, rule=None):
    out = [dict(item, zone=zone) for zone, lst in result["issues_by_zone"].items() for item in lst]
    return [item for item in out if rule is None or item["rule_id"] == rule]


def spelling(result):
    return [i for i in items(result, RULE) if str(i["found"]).startswith("บรรทัดเหนือชื่อเรื่องเขียนว่า")]


def missing(result):
    return [i for i in items(result, RULE) if str(i["found"]).startswith("ไม่มีข้อความ")]


def comparable(result, drop_spelling=False):
    rows = sorted((i["zone"], i["rule_id"], i["location"], str(i["found"]), str(i["expected"]), str(i["fix"]))
                  for i in items(result)
                  if not (drop_spelling and str(i["found"]).startswith("บรรทัดเหนือชื่อเรื่องเขียนว่า")))
    return rows, repr(result["verification"])


def assert_translated(case, *texts):
    for text in texts:
        case.assertEqual([], i18n.translation_problems(text, i18n.tr_en(text, TR_PAIRS)), text)


EN_TYPES = {"THESIS": "Thesis", "THEMATIC PAPER": "Thematic paper", "INDEPENDENT STUDY": "Independent study"}
# (ประเภทที่อนุมัติ, บรรทัดประเภทที่พิมพ์, บรรทัด entitled ที่พิมพ์, คำที่พบในข้อ, คำที่ต้องแก้)
EN_CASES = [
    ("THEMATIC PAPER", "Thematc paper", "entitled", ["Thematc paper"], ["Thematic paper"]),
    ("THESIS", "Theses", "entitled", ["Theses"], ["Thesis"]),
    ("THEMATIC PAPER", "Thematic papers", "entitled", ["Thematic papers"], ["Thematic paper"]),
    ("INDEPENDENT STUDY", "Independant study", "entitled", ["Independant study"], ["Independent study"]),
    ("THESIS", "Tehsis", "entited", ["Tehsis", "entited"], ["Thesis", "entitled"]),
    ("THESIS", "Thesis", "entilted", ["entilted"], ["entitled"]),
]
TH_TYPES = {"THESIS": "วิทยานิพนธ์", "THEMATIC PAPER": "สารนิพนธ์", "INDEPENDENT STUDY": "การค้นคว้าอิสระ"}
TH_CASES = [
    ("THESIS", "วิทยานิพน", "เรื่อง", ["วิทยานิพน"], ["วิทยานิพนธ์"]),
    ("THEMATIC PAPER", "สารนิพนท์", "เรื่อง", ["สารนิพนท์"], ["สารนิพนธ์"]),
    ("INDEPENDENT STUDY", "การค้นคว้าอิสสระ", "เลื่อง", ["การค้นคว้าอิสสระ", "เลื่อง"], ["การค้นคว้าอิสระ", "เรื่อง"]),
]


def quoted(words):
    return " และ ".join(f'"{w}"' for w in words)


class Update27Misspelt(unittest.TestCase):
    """สะกดผิด = แดงข้อเดียวต่อหน้า ถ้อยคำตามที่เจ้าของอนุมัติ · ต่างจากเล่มที่สะกดถูกเฉพาะข้อนี้"""

    def check_item(self, item, page_no, label, found, expected):
        self.assertEqual("RED", item["zone"])
        self.assertEqual(f"หน้าลงนาม {page_no} (หน้า {label})", item["location"])
        self.assertEqual(f"บรรทัดเหนือชื่อเรื่องเขียนว่า {quoted(found)}", str(item["found"]))
        self.assertEqual(f"ต้องแก้เป็น {quoted(expected)}", str(item["expected"]))
        assert_translated(self, item["location"], str(item["found"]), str(item["expected"]))

    def test_english_spellings_on_each_page_and_both(self):
        for doc_type, type_line, entitled, found, expected in EN_CASES:
            name = EN_TYPES[doc_type]
            for language in ("international", "thai_english"):
                for pages in ((1,), (2,), (1, 2)):
                    with self.subTest(type_line=type_line, entitled=entitled, language=language, pages=pages):
                        sig1 = en_sig("i", "advisory", name, top=(type_line, entitled) if 1 in pages else None)
                        sig2 = en_sig("ii", "exam", name, top=(type_line, entitled) if 2 in pages else None)
                        result = run(en_book(sig1, sig2, doc_type), language, doc_type)
                        got = spelling(result)
                        self.assertEqual(len(pages), len(got), got)
                        for item, page_no in zip(got, pages):
                            self.check_item(item, page_no, "i" if page_no == 1 else "ii", found, expected)
                        exact = run(en_book(en_sig("i", "advisory", name), en_sig("ii", "exam", name), doc_type),
                                    language, doc_type)
                        self.assertEqual(comparable(exact), comparable(result, drop_spelling=True))

    def test_thai_spellings_on_each_page_and_both(self):
        for doc_type, type_line, entitled, found, expected in TH_CASES:
            name = TH_TYPES[doc_type]
            for pages in ((1,), (2,), (1, 2)):
                with self.subTest(type_line=type_line, entitled=entitled, pages=pages):
                    sig1 = th_sig("ก", "advisory", name, top=(type_line, entitled) if 1 in pages else None)
                    sig2 = th_sig("ข", "exam", name, top=(type_line, entitled) if 2 in pages else None)
                    result = run(th_book(sig1, sig2), "thai", doc_type)
                    got = spelling(result)
                    self.assertEqual(len(pages), len(got), got)
                    for item, page_no in zip(got, pages):
                        self.check_item(item, page_no, "ก" if page_no == 1 else "ข", found, expected)
                    exact = run(th_book(th_sig("ก", "advisory", name), th_sig("ข", "exam", name)), "thai", doc_type)
                    self.assertEqual(comparable(exact), comparable(result, drop_spelling=True))

    def test_without_approved_data(self):
        """ไม่มีข้อมูลอนุมัติ — ประเภทเล่มจากหน้าปก (เล่มสมมุติเป็น THESIS) · คู่บรรทัดยืนยันตำแหน่งกันเอง จึงยังแจ้ง"""
        book = en_book(sig2=en_sig("ii", "exam", top=("Tehsis", "entited")))
        [item] = spelling(run(book, approved=False))
        self.check_item(item, 2, "ii", ["Tehsis", "entited"], ["Thesis", "entitled"])
        book = th_book(sig1=th_sig("ก", "advisory", top=("วิทยานิพน", "เรื่อง")))
        [item] = spelling(run(book, "thai", approved=False))
        self.check_item(item, 1, "ก", ["วิทยานิพน"], ["วิทยานิพนธ์"])

    def test_the_approved_type_is_suggested_even_if_the_word_is_nearer_another_type(self):
        book = en_book(sig1=en_sig("i", "advisory", top=("Thematc paper", "entitled")))
        result = run(book)
        [item] = spelling(result)
        self.assertEqual('ต้องแก้เป็น "Thesis"', str(item["expected"]))
        self.assertEqual([], items(result, "FORM.DOC_TYPE"))

    def test_without_a_known_type_the_nearest_type_is_suggested(self):
        rep = checker_module.Report()
        page = en_sig("i", "advisory", top=("Independant study", "entitled"))
        checker_module._report_signature_type_spelling(rep, [1], ["", page], lambda i: "หน้า i", "", ())
        [item] = rep.zones["RED"]
        self.assertEqual('ต้องแก้เป็น "Independent study"', str(item["expected"]))

    def test_a_misspelt_merged_line_is_one_item_and_not_missing(self):
        result = run(en_book(sig1=en_sig("i", "advisory", top=("Thesis entiled",))))
        [item] = spelling(result)
        self.assertEqual('บรรทัดเหนือชื่อเรื่องเขียนว่า "Thesis entiled"', str(item["found"]))
        self.assertEqual('ต้องแก้เป็น "Thesis entitled"', str(item["expected"]))
        self.assertEqual([], missing(result))

    def test_one_line_missing_and_the_other_misspelt(self):
        """แต่ละเรื่องข้อเดียว ไม่ซ้ำ: บรรทัดที่ขาด = ข้อ "ไม่มีข้อความ" เดิม · บรรทัดสะกดผิด = ข้อนี้ — บรรทัดเดี่ยวไม่มีคู่ยืนยันตำแหน่ง
        จึงต้องมีชื่อเรื่องที่อนุมัติไว้ตัดว่าไม่ใช่บรรทัดในชื่อเรื่อง · ไม่มีชื่อเรื่องอนุมัติ = แจ้งเฉพาะบรรทัดที่ขาด"""
        book = en_book(sig2=en_sig("ii", "exam", top=("Tehsis",)))
        result = run(book)
        [item] = spelling(result)
        self.assertEqual('บรรทัดเหนือชื่อเรื่องเขียนว่า "Tehsis"', str(item["found"]))
        [gone] = missing(result)
        self.assertEqual('ไม่มีข้อความ "entitled" เหนือชื่อเรื่อง', str(gone["found"]))
        book = en_book(sig2=en_sig("ii", "exam", top=("entited",)))
        result = run(book)
        self.assertEqual(['บรรทัดเหนือชื่อเรื่องเขียนว่า "entited"'], [str(i["found"]) for i in spelling(result)])
        self.assertEqual(['ไม่มีข้อความ "Thesis" เหนือชื่อเรื่อง'], [str(i["found"]) for i in missing(result)])
        for approved, title in ((False, None), (True, False)):
            with self.subTest(approved=approved, title=title):      # ชื่อเรื่องบนหน้าปกใช้แทนได้
                result = run(en_book(sig2=en_sig("ii", "exam", top=("Tehsis",))), approved=approved, title=title)
                self.assertEqual(1, len(spelling(result)))
                self.assertEqual(1, len(missing(result)))
        page = en_sig("ii", "exam", top=("Tehsis",))
        self.assertIsNone(checker_module.signature_type_lines_misspelt(page, ()))
        self.assertEqual(([("Tehsis", "type", "TEHSIS")], False),
                         checker_module.signature_type_lines_misspelt(page, [checker_module.norm(TITLE_EN)]))


class Update27NeverFires(unittest.TestCase):
    def assert_none(self, book, *args, **kwargs):
        result = run(book, *args, **kwargs)
        self.assertEqual([], spelling(result))
        return result

    def test_title_lines_that_look_like_the_words(self):
        """บรรทัดในชื่อเรื่องที่ใกล้คำประเภท/เรื่อง ไม่ใช่บรรทัดเหนือชื่อเรื่อง — มีหรือไม่มีข้อมูลอนุมัติก็ตาม"""
        for first, rest in (("HYPOTHESIS", "TESTING IN MADE-UP GARDENS"), ("SYNTHESIS", "OF MADE-UP GARDEN SOIL")):
            title = f"{first} {rest}"
            for top in ((), ("Thesis", "entitled"), ("entitled",)):
                with self.subTest(first=first, top=top):
                    page = en_sig("i", "advisory", top=top).replace("A MADE-UP STUDY OF QUIET GARDENS", f"{first}\n{rest}")
                    book = en_book(sig1=page)
                    book[0] = book[0].replace("A MADE-UP STUDY OF QUIET GARDENS", f"{first}\n{rest}")
                    self.assert_none(book, title=title)
                    self.assert_none(book, approved=False)
        for top in ((), ("วิทยานิพนธ์", "เรื่อง"), ("วิทยานิพนธ์",)):
            with self.subTest(thai_top=top):
                page = th_sig("ก", "advisory", top=top).replace(TITLE_TH, "เครื่อง\nมือสมมุติสำหรับสวน")
                book = th_book(sig1=page)
                book[0] = book[0].replace(TITLE_TH, "เครื่อง\nมือสมมุติสำหรับสวน")
                self.assert_none(book, "thai", title="เครื่องมือสมมุติสำหรับสวน")
                self.assert_none(book, "thai", approved=False)

    def test_case_and_spacing_only(self):
        for top in (("THESIS", "ENTITLED"), ("thesis", "Entitled"), ("The sis", "en titled"), ("  Thesis ", "entitled")):
            with self.subTest(top=top):
                result = self.assert_none(en_book(sig1=en_sig("i", "advisory", top=top)))
                self.assertEqual([], missing(result))

    def test_thai_marks_that_extraction_loses(self):
        for top in (("วิทยานิพนธ", "เรื่อง"), ("วิทยานิพนธ์", "เรือง"), ("วิทยานพนธ์", "เรอง")):
            with self.subTest(top=top):
                self.assert_none(th_book(sig1=th_sig("ก", "advisory", top=top)), "thai")

    def test_correct_merged_lines(self):
        self.assert_none(en_book(sig1=en_sig("i", "advisory", top=("Thesis entitled",))))
        self.assert_none(th_book(sig1=th_sig("ก", "advisory", top=("วิทยานิพนธ์เรื่อง",))), "thai")

    def test_a_correctly_spelled_wrong_type_stays_with_the_doc_type_rule(self):
        result = self.assert_none(en_book(sig1=en_sig("i", "advisory", top=("Thematic paper", "entitled"))))
        self.assertEqual(1, len(items(result, "FORM.DOC_TYPE")))

    def test_the_exact_line_already_in_place(self):
        page = en_sig("i", "advisory", top=("Thesis", "entitled", "Theses"))
        self.assert_none(en_book(sig1=page))
        page = en_sig("i", "advisory", top=("Thesis", "Tehsis", "entitled"))
        self.assert_none(en_book(sig1=page))

    def test_a_header_line_above_means_no_decision(self):
        page = en_sig("i", "advisory", top=("Fac. of Grad. Studies, Mahidol Univ.", "Tehsis", "entited"))
        self.assert_none(en_book(sig1=page))

    def test_unreadable_pages(self):
        book = en_book(sig2=en_sig("ii", "exam", top=("Tehsis", "entited")))
        self.assert_none(book, extra_patches=(("font_damage_score", lambda page, text=None: 3),))
        self.assert_none(book, extra_patches=(
            ("scanned_signature_pages", lambda texts, cover, sig, images, full=(): [i for i in sig if i == 2]),))
        no_sentence = en_sig("ii", "exam", top=("Tehsis", "entited")).replace(
            "was submitted to the Faculty of Graduate Studies, Mahidol University", "")
        self.assert_none(en_book(sig2=no_sentence))

    def test_rule_b_reader_is_unchanged_for_its_cases(self):
        read = checker_module.signature_type_lines_missing
        self.assertEqual((["type", "entitled"], False), read(en_sig("ii", "exam", top=())))
        self.assertEqual((["entitled"], True), read(th_sig("ข", "exam", top=("วิทยานิพนธ์",))))
        for top in (("Thesis entitled",), ("Thesls", "entitied"), ("Thematic paper", "entitled")):
            self.assertIsNone(read(en_sig("ii", "exam", top=top)), top)


class Update27SummaryAndCatalog(unittest.TestCase):
    def test_the_student_summary_keeps_both_values_in_both_languages(self):
        result = run(en_book(sig2=en_sig("ii", "exam", top=("Tehsis", "entited"))))
        text = checker_module.plain_summary(result)
        self.assertIn('บรรทัดเหนือชื่อเรื่องเขียนว่า "Tehsis" และ "entited"', text)
        self.assertIn('ต้องแก้เป็น "Thesis" และ "entitled"', text)
        for line in text.split("\n"):
            if "บรรทัดเหนือชื่อเรื่อง" in line or "ต้องแก้เป็น" in line or "หน้าลงนาม" in line:
                assert_translated(self, line)
        result = run(en_book(sig1=en_sig("i", "advisory", "Thematic paper", top=("Thematc paper", "entitled")),
                             sig2=en_sig("ii", "exam", "Thematic paper"), doc_type="THEMATIC PAPER"),
                     doc_type="THEMATIC PAPER")
        text = checker_module.plain_summary(result)
        self.assertIn('บรรทัดเหนือชื่อเรื่องเขียนว่า "Thematc paper"', text)
        self.assertIn('ต้องแก้เป็น "Thematic paper"', text)
        for line in text.split("\n"):
            if "บรรทัดเหนือชื่อเรื่อง" in line or "ต้องแก้เป็น" in line or "หน้าลงนาม" in line:
                assert_translated(self, line)

    def test_english_wording(self):
        for thai, english in (('บรรทัดเหนือชื่อเรื่องเขียนว่า "Thematc paper"', 'The line above the title reads "Thematc paper"'),
                              ('ต้องแก้เป็น "Thematic paper"', 'Must be changed to "Thematic paper"')):
            self.assertEqual(english, i18n.tr_en(thai, TR_PAIRS))

    def test_rules_page_row_and_own_function(self):
        import rules_page
        rows = [m for m in rules_page.extract() if m["case"].startswith(f"{RULE}#_report_signature_type_spelling")]
        self.assertEqual(1, len(rows))
        self.assertEqual("หน้าลงนาม", rows[0]["section"])
        self.assertEqual(["RED"], rows[0]["zones"])
        self.assertNotIn(f'"{RULE}"', inspect.getsource(checker_module.run_check))
        self.assertIn(f'"{RULE}"', inspect.getsource(checker_module._report_signature_type_spelling))


if __name__ == "__main__":
    unittest.main()
