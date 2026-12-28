"""อัปเดต 2.8 — คำว่า CHAPTER สะกดผิดในสารบัญและหน้าแรกของบท = แดง (เจ้าของอนุมัติถ้อยคำและสี "แดง" 28 ธ.ค. 2569)

เล่มจริงพิมพ์ "CAPTURE 1" … "CAPTURE 6" ทั้งสารบัญและหน้าแรกของบท ระบบหาบทไม่เจอ ได้แดง "ไม่พบรายการบทในสารบัญ" และกฎของบท
ทุกข้อเงียบ · ตอนนี้อ่านเป็นบทจริงทุกกฎ แล้วแจ้งแดงข้อเดียว BODY.CHAPTER_WORD

เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด (english_book / thai_book ของ test_update271 — PDF แผ่นเปล่า แทนข้อความด้วย _page_text)
"""
import inspect
import unittest
from unittest import mock

import checker as checker_module
import tools.check_i18n as i18n
from test_update271 import english_book, items, run_book, thai_book

_TR_BLOCK, TR_PAIRS = i18n.load_tr()

RULE = "BODY.CHAPTER_WORD"
TITLES = {1: "INTRODUCTION", 2: "METHODS"}
ROMAN = {1: "I", 2: "II"}


def chapter_book(toc=None, page=None, roman=False, language="international"):
    """เล่มอังกฤษสมมุติ 2 บท · toc/page = {เลขบท: คำที่พิมพ์แทน CHAPTER} (ไม่ระบุ = CHAPTER) · roman = เลขบทโรมัน"""
    texts = english_book(language)
    toc, page = toc or {}, page or {}
    for number, title in TITLES.items():
        printed = ROMAN[number] if roman else str(number)
        at = 1 if number == 1 else 3
        texts = [t.replace(f"CHAPTER {number} {title} {at}", f"{toc.get(number, 'CHAPTER')} {printed} {title} {at}")
                  .replace(f"\nCHAPTER {number}\n{title}\n", f"\n{page.get(number, 'CHAPTER')} {printed}\n{title}\n")
                 for t in texts]
    return texts


def word_items(result):
    return items(result, RULE)


def others(result):
    """ข้ออื่นทั้งหมด (ไม่รวมข้อใหม่) — เทียบกับเล่มที่พิมพ์ CHAPTER ถูก"""
    rows = sorted((i["zone"], i["rule_id"], i["location"], str(i["found"]), str(i["expected"]), str(i["fix"]))
                  for i in items(result) if i["rule_id"] != RULE)
    return rows, repr(result["verification"]), repr(result["human_checklist"])


class Update28Word(unittest.TestCase):
    def test_close_words_are_the_chapter_word(self):
        word = checker_module.misspelt_chapter_word
        for line, printed, number in (("CAPTURE 1", "CAPTURE", 1), ("CHAPTRE 2 METHODS 3", "CHAPTRE", 2),
                                      ("CHARTER 3", "CHARTER", 3), ("CHEPTER IV", "CHEPTER", 4),
                                      ("CHAPER 5: RESULTS", "CHAPER", 5), ("CHATER 6", "CHATER", 6),
                                      ("CHAP. 1", "CHAP.", 1), ("CHAP 2", "CHAP", 2), ("CHAPTERS 1", "CHAPTERS", 1),
                                      ("Capture 1", "Capture", 1), ("capture ii", "capture", 2), ("CAPTURE1", "CAPTURE", 1)):
            with self.subTest(line=line):
                hit = word(line)
                self.assertIsNotNone(hit)
                self.assertEqual((printed, number), (hit[0], hit[2]))

    def test_never_the_chapter_word(self):
        for line in ("CHART 1", "CAPTION 1", "CASE 1", "PHASE 1", "PART 1", "STAGE 1", "TABLE 1.1 A made-up table 2",
                     "SECTION 2", "FIGURE 1", "APPENDIX A", "APPENDIX 1", "CHAPTER 1", "Chapter 2", "chapter III",
                     "CAPTURED", "CAPTURE THE GARDEN", "บทที่ 1", "1.1 CAPTURE 2"):
            with self.subTest(line=line):
                self.assertIsNone(checker_module.misspelt_chapter_word(line))

    def test_line_and_words_are_rewritten(self):
        fix = checker_module.fix_chapter_line
        self.assertEqual("CHAPTER 1 INTRODUCTION 1", fix("CAPTURE 1 INTRODUCTION 1", {"CAPTURE"}))
        self.assertEqual("Chapter 2", fix("Capture 2", {"CAPTURE"}))
        self.assertEqual("chapter iii", fix("capture iii", {"CAPTURE"}))
        self.assertEqual("CHAPTER 1", fix("CHAP. 1", {"CHAP"}))
        self.assertEqual("CHAPTRE 1", fix("CHAPTRE 1", {"CAPTURE"}))              # คำอื่นไม่แตะ
        words = [{"text": "CAPTURE", "x0": 280.0, "x1": 330.0, "top": 100.0, "bottom": 112.0},
                 {"text": "1", "x0": 334.0, "x1": 340.0, "top": 100.0, "bottom": 112.0},
                 {"text": "CAPTURE", "x0": 72.0, "x1": 120.0, "top": 140.0, "bottom": 152.0},
                 {"text": "the", "x0": 124.0, "x1": 140.0, "top": 140.0, "bottom": 152.0}]
        fixed = checker_module.fix_chapter_words(words, {"CAPTURE"})
        self.assertEqual(["CHAPTER", "1", "CAPTURE", "the"], [w["text"] for w in fixed])
        self.assertEqual("CAPTURE", words[0]["text"])                            # ของเดิมไม่ถูกแก้


class Update28Book(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = run_book(chapter_book(), "international")
        cls.good_roman = run_book(chapter_book(roman=True), "international")

    def check(self, result, location, found, expected, good=None):
        found_items = word_items(result)
        self.assertEqual(1, len(found_items), found_items)
        item = found_items[0]
        self.assertEqual(("RED", location, found, expected), (item["zone"], item["location"], item["found"], item["expected"]))
        self.assertEqual(others(good or self.good), others(result))            # ทุกกฎเห็นบทเหมือนเล่มที่พิมพ์ถูก

    def test_good_book_has_no_item(self):
        self.assertEqual([], word_items(self.good))
        self.assertEqual([], word_items(self.good_roman))

    def test_contents_and_pages(self):
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}, page={1: "CAPTURE", 2: "CAPTURE"}), "international")
        self.check(result, "สารบัญ (หน้า v) และหน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"',
                   'ต้องแก้เป็น "CHAPTER" ทุกบท')

    def test_contents_only(self):
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}), "international")
        self.check(result, "สารบัญ (หน้า v)", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"', 'ต้องแก้เป็น "CHAPTER" ทุกบท')

    def test_pages_only(self):
        result = run_book(chapter_book(page={1: "CAPTURE", 2: "CAPTURE"}), "international")
        self.check(result, "หน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"', 'ต้องแก้เป็น "CHAPTER" ทุกบท')

    def test_some_chapters(self):
        result = run_book(chapter_book(toc={2: "CHAPTRE"}), "international")
        self.check(result, "สารบัญ (หน้า v) บทที่ 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CHAPTRE"', 'ต้องแก้เป็น "CHAPTER"')
        result = run_book(chapter_book(page={1: "CHAPER"}), "international")
        self.check(result, "หน้าแรกของบทที่ 1", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CHAPER"', 'ต้องแก้เป็น "CHAPTER"')
        result = run_book(chapter_book(toc={2: "CHARTER"}, page={2: "CHARTER"}), "international")
        self.check(result, "สารบัญ (หน้า v) บทที่ 2 และหน้าแรกของบทที่ 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CHARTER"',
                   'ต้องแก้เป็น "CHAPTER"')

    def test_long_title_wrapped_in_the_contents(self):
        """ชื่อบทยาวที่เลขหน้าอยู่บรรทัดต่อ — บทเดียวที่ตัดบรรทัดต้องไม่ทำให้ทั้งเล่มไม่แจ้ง"""
        entries = checker_module._chapter_word_toc_entries
        first = "CAPTURE 1 INTRODUCTION 1"
        for name, lines, numbers, right in (
                ("one line over", [first, "CAPTURE 2 A MADE-UP TITLE THAT IS LONG AND", "RUNS ON 12", "CAPTURE 3 RESULTS 30"],
                 [1, 2, 3], set()),
                ("two lines over", [first, "CAPTURE 2 A MADE-UP TITLE", "THAT IS VERY LONG AND", "RUNS ON 12"], [1, 2], set()),
                ("number alone, title over two lines", [first, "CAPTURE 2", "A MADE-UP TITLE THAT", "RUNS ON 12"], [1, 2], set()),
                ("correct word wrapped", ["CHAPTER 1 A MADE-UP TITLE THAT", "RUNS ON 1", "CHAPTRE 2 METHODS 12"], [2], {1}),
                ("no page number, next entry", ["CAPTURE 1 INTRODUCTION", "CAPTURE 2 METHODS 12"], [2], set()),
                ("no page number, next entry correct", ["CAPTURE 1", "CHAPTER 2 METHODS 12"], [], {2}),
                ("no page number, next section", ["CAPTURE 1 INTRODUCTION", "REFERENCES 40"], [], set())):
            with self.subTest(name=name):
                hits, correct = entries(["TABLE OF CONTENTS\nPage\n" + "\n".join(lines)], [0])
                self.assertEqual((numbers, right), ([hit[2] for _i, _k, hit in hits], correct))

    def test_long_title_wrapped_in_a_book(self):
        def wrapped(texts):
            return [t.replace(" 2 METHODS 3", " 2 METHODS AND A LONG\nMADE-UP TITLE 3") for t in texts]
        good = run_book(wrapped(chapter_book()), "international")
        both = {1: "CAPTURE", 2: "CAPTURE"}
        result = run_book(wrapped(chapter_book(toc=both, page=both)), "international")
        self.check(result, "สารบัญ (หน้า v) และหน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"',
                   'ต้องแก้เป็น "CHAPTER" ทุกบท', good)

    def test_two_spellings(self):
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}, page={1: "CHAPTRE", 2: "CHAPTRE"}), "international")
        self.check(result, "สารบัญ (หน้า v) และหน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE", "CHAPTRE"',
                   'ต้องแก้เป็น "CHAPTER" ทุกบท')

    def test_roman_numbers_and_case(self):
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}, page={1: "CAPTURE", 2: "CAPTURE"}, roman=True),
                          "international")
        self.check(result, "สารบัญ (หน้า v) และหน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"',
                   'ต้องแก้เป็น "CHAPTER" ทุกบท', self.good_roman)
        result = run_book(chapter_book(page={1: "Capture", 2: "Capture"}), "international")
        self.assertEqual('คำว่า CHAPTER สะกดผิด เขียนว่า "Capture"', word_items(result)[0]["found"])

    def test_plural_and_abbreviation(self):
        for printed in ("CHAPTERS", "CHAP."):
            with self.subTest(printed=printed):
                result = run_book(chapter_book(toc={1: printed, 2: printed}, page={1: printed, 2: printed}), "international")
                self.check(result, "สารบัญ (หน้า v) และหน้าแรกของบทที่ 1, 2",
                           f'คำว่า CHAPTER สะกดผิด เขียนว่า "{printed}"', 'ต้องแก้เป็น "CHAPTER" ทุกบท')

    def test_thai_english_book(self):
        good = run_book(chapter_book(language="thai_english"), "thai_english")
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}, page={1: "CAPTURE", 2: "CAPTURE"},
                                       language="thai_english"), "thai_english")
        self.check(result, "สารบัญ (หน้า vi) และหน้าแรกของบทที่ 1, 2", 'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"',
                   'ต้องแก้เป็น "CHAPTER" ทุกบท', good)

    def test_low_score_on_a_single_line_is_not_enough(self):
        for toc, page in (({2: "CAPTURE"}, {}), ({}, {2: "CAPTURE"}), ({2: "CHAP"}, {2: "CHAP"})):
            with self.subTest(toc=toc, page=page):
                self.assertEqual([], word_items(run_book(chapter_book(toc=toc, page=page), "international")))

    def test_never_fire_words(self):
        for printed in ("CHART", "CAPTION", "CASE", "PHASE", "PART", "STAGE", "TABLE", "SECTION", "FIGURE", "APPENDIX"):
            with self.subTest(printed=printed):
                result = run_book(chapter_book(toc={1: printed, 2: printed}, page={1: printed, 2: printed}), "international")
                self.assertEqual([], word_items(result))

    def test_not_from_body_text_lists_or_appendices(self):
        texts = chapter_book()
        at = next(i for i, t in enumerate(texts) if t.startswith("2\n"))
        texts[at] = "2\nCapture 2 was taken at dawn in the made-up garden.\n" + texts[at][2:]   # ประโยคต้นหน้า
        lists = next(i for i, t in enumerate(texts) if "\nLIST OF TABLES\n" in t)
        texts[lists] += "\nCHAPTRE 1 A made-up table row 2"                                     # หน้ารายการ
        appendix = next(i for i, t in enumerate(texts) if "\nAPPENDIX\n" in t)
        texts[appendix] = texts[appendix].replace("\nAPPENDIX\n", "\nAPPENDIX\nCHAPTRE 1\nA MADE-UP FORM\n")
        result = run_book(texts, "international")
        self.assertEqual([], word_items(result))
        self.assertEqual(None, checker_module.find_chapter_word_spelling(list(texts)))

    def test_thai_book_is_unchanged(self):
        texts = thai_book()
        self.assertIsNone(checker_module.find_chapter_word_spelling(list(texts)))
        self.assertEqual([], word_items(run_book(texts, "thai")))


class Update28SummaryAndCatalog(unittest.TestCase):
    def test_translation_and_summary(self):
        result = run_book(chapter_book(toc={1: "CAPTURE", 2: "CAPTURE"}, page={1: "CAPTURE", 2: "CAPTURE"}), "international")
        item = word_items(result)[0]
        for text in (item["location"], item["found"], item["expected"],
                     "สารบัญ (หน้า v) บทที่ 2 และหน้าแรกของบทที่ 2", "หน้าแรกของบทที่ 1–6", 'ต้องแก้เป็น "CHAPTER"',
                     'คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE", "CHAPTRE"'):
            with self.subTest(text=text):
                english = i18n.tr_en(text, TR_PAIRS)
                self.assertFalse(any("\u0e00" <= ch <= "\u0e7f" for ch in english), english)
        self.assertIn('คำว่า CHAPTER สะกดผิด เขียนว่า "CAPTURE"', result["plain_summary"])

    def test_catalog_and_rules_page(self):
        entry = __import__("ethesis_rules").RULE_CATALOG[RULE]
        self.assertEqual("RED", entry["failure_zone"])
        self.assertEqual("RED", checker_module.CHAPTER_WORD_ZONE)
        self.assertFalse(any("\u0e00" <= ch <= "\u0e7f" for ch in entry["title_en"] + entry["checks_en"]))
        rows = [row for row in __import__("rules_page").extract() if row["case"].startswith(RULE + "#")]
        self.assertEqual(["BODY.CHAPTER_WORD#_report_chapter_word_spelling.1"], [row["case"] for row in rows])
        self.assertEqual(["RED"], rows[0]["zones"])


class Update28ReReadPerReader(unittest.TestCase):
    """หน้าที่เขียนคำ CHAPTER ใหม่อ่านหัวบทจากคำซ้ำทีละตัวอ่าน — ตัวอ่านที่ล้ม ตัวก่อนหน้าได้ค่าแล้ว (แบบลูปอ่านหน้าเดิม)"""

    class Page:
        chars = []
        height = 842

    WORDS = [{"text": "CHAPTER", "x0": 280.0, "x1": 330.0, "top": 100.0, "bottom": 112.0},
             {"text": "1", "x0": 334.0, "x1": 340.0, "top": 100.0, "bottom": 112.0}]

    def test_readers_come_one_at_a_time_in_the_loop_order(self):
        reads = checker_module.chapter_page_reads(self.Page(), "1\nCHAPTER 1\nINTRODUCTION", self.WORDS, self.WORDS)
        self.assertEqual(["cells", "numbers", "rows"], [name for name, _value in reads])

    def test_a_failing_reader_keeps_what_came_before(self):
        got = []
        with mock.patch.object(checker_module, "styled_number_lines", side_effect=RuntimeError("made-up failure")):
            with self.assertRaises(RuntimeError):
                for name, _value in checker_module.chapter_page_reads(self.Page(), "1\nCHAPTER 1\nINTRODUCTION",
                                                                      self.WORDS, self.WORDS):
                    got.append(name)
        self.assertEqual(["cells"], got)

    def test_the_page_loop_is_unchanged(self):
        source = inspect.getsource(checker_module.run_check)
        self.assertIn("_cells = chapter_lines_far_right(_words)", source)
        self.assertIn("styled_one_line_chapters(_words, _pg.chars, left_aligned=_left)", source)


if __name__ == "__main__":
    unittest.main()
