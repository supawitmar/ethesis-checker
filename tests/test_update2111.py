"""อัปเดต 2.11.1 — ก. ประโยคในเนื้อหาที่ขึ้นต้นด้วย "Appendix C …" / "ภาคผนวก ก …" ไม่ใช่หัวข้อภาคผนวก (BUG-008)

เจ้าของแจ้ง 31 ธ.ค. 2569: "สารบัญระบุหน้า 107 ซึ่งเป็นหน้าเริ่มของภาคผนวกอีกชุดหนึ่ง (ภาคผนวกชุดแรกอยู่หน้า 91) … ระบบอ่านผิดนะ"
— หน้า 91 ยังเป็นบทสุดท้าย บรรทัดที่ 3 เป็นต้นย่อหน้า "Appendix C presents the …" จึงถูกนับเป็นภาคผนวก ได้เหลือง
FRONT.TOC_PAGE_REF และส้ม END.STRUCTURE ผิด
ข. หน้าแรกของบทไม่มีเลขหน้า = แดงข้อเดียว บอกบทและเลขที่ต้องเติม (เจ้าของ 1 ม.ค. 2570)
ข้อมูลสมมติทั้งหมด (ชื่อ เนื้อความ หน้า)
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import checker as checker_module  # noqa: E402
from test_update26_signature import BODY_EN, BODY_TH, en_book, items, run_book, th_book  # noqa: E402

sentence_lines = getattr(checker_module, "appendix_sentence_lines", None)   # ใหม่ใน 2.11.1
sentence_words = getattr(checker_module, "_appendix_sentence_words", None)

EN_SENTENCE = ("Appendix C presents the made-up planting plan for every quiet garden in the study area,",
               "with the made-up watering notes kept by the garden club each week.")
TH_SENTENCE = ("ภาคผนวก ก แสดงแผนการศึกษาสมมุติในระยะต่อไปของโครงการสวนเงียบทั้งหมด", BODY_TH)


def en_end(order, sentence=EN_SENTENCE, appendix="APPENDIX A", toc=True):
    """เล่มอังกฤษสมมุติ: บทที่ 2 มีหน้าต่อที่ขึ้นต้นด้วยหัวข้อย่อยแล้วตามด้วยประโยค · order = ลำดับส่วนท้าย ("ref" "app" "bio")"""
    book = en_book()
    front, end = book[:6], {"ref": book[10].split("\n", 1)[1],
                            "app": f"{appendix}\nMade-up appendix material for the quiet garden study.",
                            "bio": book[11].split("\n", 1)[1]}
    names = {"ref": "REFERENCES", "app": "APPENDIX A", "bio": "BIOGRAPHY"}
    body = [f"1\nCHAPTER 1\nINTRODUCTION\n{BODY_EN}\n{BODY_EN}", f"2\n{BODY_EN}\n{BODY_EN}",
            f"3\nCHAPTER 2\nMETHODS\n{BODY_EN}\n{BODY_EN}",
            "4\n2.6 Made-up Garden Notes\n" + "\n".join(sentence or (BODY_EN, BODY_EN)) + f"\n{BODY_EN}"]
    toc_rows = [f"{names[k]} {5 + n}" for n, k in enumerate(order) if toc or k != "app"]
    front[5] = ("v\nTABLE OF CONTENTS\nACKNOWLEDGEMENTS iii\nABSTRACT (ENGLISH) iv\nCHAPTER 1 INTRODUCTION 1\n"
                "CHAPTER 2 METHODS 3\n" + "\n".join(toc_rows))
    return front + body + [f"{5 + n}\n{end[k]}" for n, k in enumerate(order)]


def th_end(order, sentence=TH_SENTENCE, appendix="ภาคผนวก ก"):
    """เล่มไทยสมมุติแบบเดียวกับ en_end"""
    book = th_book()          # ส่วนนำ 7 หน้า (บทคัดย่อสองภาษา) — สารบัญอยู่หน้าที่ 7
    front, end = book[:7], {"ref": book[11].split("\n", 1)[1],
                            "app": f"{appendix}\nเนื้อหาภาคผนวกสมมุติของการศึกษาสวนเงียบ",
                            "bio": book[12].split("\n", 1)[1]}
    names = {"ref": "รายการอ้างอิง", "app": "ภาคผนวก", "bio": "ประวัติผู้วิจัย"}
    body = [f"1\nบทที่ 1\nบทนำ\n{BODY_TH}\n{BODY_TH}", f"2\n{BODY_TH}\n{BODY_TH}",
            f"3\nบทที่ 2\nวิธีดำเนินการวิจัย\n{BODY_TH}\n{BODY_TH}",
            "4\n2.6 สถานะปัจจุบันสมมุติ\n" + "\n".join(sentence or (BODY_TH, BODY_TH)) + f"\n{BODY_TH}"]
    front[6] = ("ฉ\nสารบัญ\nกิตติกรรมประกาศ ค\nบทคัดย่อภาษาไทย ง\nบทคัดย่อภาษาอังกฤษ จ\nบทที่ 1 บทนำ 1\n"
                "บทที่ 2 วิธีดำเนินการวิจัย 3\n" + "\n".join(f"{names[k]} {5 + n}" for n, k in enumerate(order)))
    return front + body + [f"{5 + n}\n{end[k]}" for n, k in enumerate(order)]


def sentence_page(book):
    """ดัชนีหน้าต่อของบทที่ 2 ที่มีประโยค"""
    return next(i for i, text in enumerate(book) if text.startswith("4\n2.6"))


def end_items(result):
    """ข้อที่เกิดจากการหาภาคผนวกผิด: ลำดับส่วนท้าย · เลขหน้าในสารบัญ · ภาคผนวกไม่อยู่ในสารบัญ"""
    return [i for i in items(result)
            if (i["rule_id"] == "END.STRUCTURE" and "ลำดับที่พบ" in str(i["found"]))
            or i["rule_id"] == "FRONT.TOC_PAGE_REF" or "ภาคผนวก" in str(i["found"])]


class SentenceWords(unittest.TestCase):
    """คะแนนจากคำหลังป้าย — 2 = ประโยคชัด · 1 = อาจเป็นประโยค · 0 = หน้าตาหัวข้อ"""

    def test_sentences_the_lead_listed(self):
        for line, want in (("Appendix C presents the made-up plan", 2), ("Appendix C shows the made-up plan", 2),
                           ("Appendix C contains the made-up forms", 2), ("Appendix C provides the made-up forms", 2),
                           ("Appendix C lists the made-up forms", 2), ("Appendix C records the made-up forms", 2),
                           ("Appendix C is a made-up form", 2), ("Appendix B. The results of the made-up pilot", 1),
                           ("Appendix A and Appendix B give the made-up forms", 2), ("Appendix C), which shows", 2),
                           ("Appendices A and B present the made-up forms", 2),
                           ("ภาคผนวก ก แสดงแผนสมมุติ", 2), ("ภาคผนวก ก ประกอบด้วยแบบฟอร์มสมมุติ", 2),
                           ("ภาคผนวก ก ซึ่งเป็นแบบฟอร์มสมมุติ", 2), ("ภาคผนวก ก และภาคผนวก ข", 2),
                           ("ภาคผนวกนี้ประกอบด้วยแบบฟอร์มสมมุติ", 2)):
            with self.subTest(line=line):
                self.assertEqual(sentence_words(line), want)

    def test_headings_score_nothing(self):
        for line in ("APPENDIX", "APPENDICES", "APPENDIX A", "Appendix A questionnaire", "Appendix A (Consent Form)",
                     "APPENDIX A: Made-up Interview Guide", "Appendix B – Made-up Data", "Appendix B. The Interview Guide",
                     "APPENDIX A AND APPENDIX B", "Appendix A lists of made-up experts", "Appendix A instruments",
                     "ภาคผนวก", "ภาคผนวก ก", "ภาคผนวก (ข) แบบสอบถามสมมุติ", "ภาคผนวก ค. แบบฟอร์มสมมุติ",
                     "ภาคผนวก กแบบสอบถามเพื่อการวิจัยเรื่องความพึงพอใจของผู้ใช้บริการสวนสมมุติทั้งหมดในเขตเมือง"):
            with self.subTest(line=line):
                self.assertEqual(sentence_words(line), 0)


class SentenceLinesNeedASecondSignal(unittest.TestCase):
    """คำหลังป้ายอย่างเดียวไม่พอ ต้องมีสัญญาณประกอบ (บรรทัดต่อเป็นประโยค · อยู่ก่อนรายการอ้างอิงที่มีภาคผนวกจริงตามหลัง)"""

    def test_the_book_case_is_a_sentence(self):
        for book in (en_end(("ref", "app", "bio")), th_end(("ref", "app", "bio"))):
            with self.subTest(book=book[sentence_page(book)][:30]):
                self.assertEqual({i for i, _l in sentence_lines(book)}, {sentence_page(book)})

    def test_a_lone_short_line_is_still_a_heading(self):
        """คำชัดแต่บรรทัดสั้นและไม่ต่อเป็นประโยค และไม่มีภาคผนวกจริงหลังรายการอ้างอิง = ไม่แน่ใจ = หัวข้อเหมือนเดิม"""
        book = en_end(("ref", "bio"), sentence=("Appendix C is", "Made-up Forms"))
        self.assertEqual(sentence_lines(book), set())

    def test_a_weak_start_needs_both_signals(self):
        weak = ("Appendix B. The results of the made-up pilot study for the quiet gardens are given here",
                "in the tables that follow, with the made-up scores for each garden.")
        self.assertEqual({i for i, _l in sentence_lines(en_end(("ref", "app", "bio"), sentence=weak))}, {9})
        self.assertEqual(sentence_lines(en_end(("ref", "bio"), sentence=weak)), set())


class TheEndMatterIsReadRight(unittest.TestCase):
    """ทั้งเล่ม (run_check) — ประโยคในบทสุดท้ายไม่ทำให้แจ้งลำดับส่วนท้าย/เลขหน้าสารบัญผิด"""

    def test_english_book(self):
        result = run_book(en_end(("ref", "app", "bio")))
        self.assertEqual(end_items(result), [])

    def test_thai_book(self):
        result = run_book(th_end(("ref", "app", "bio")), program_language="thai")
        self.assertEqual(end_items(result), [])

    def test_a_book_without_an_appendix_does_not_get_one(self):
        result = run_book(en_end(("ref", "bio")))
        self.assertEqual(end_items(result), [])

    def test_every_sentence_shape(self):
        for sentence in (("Appendix C shows the made-up layout of each quiet garden in the study area, with the",
                          "made-up paths and benches marked on it."),
                         ("Appendix A and Appendix B give the made-up forms used with the garden keepers during",
                          "the first made-up visits."),
                         ("Appendix B. The results of the made-up pilot study for the quiet gardens are given here",
                          "in the tables that follow, with the made-up scores for each garden.")):
            with self.subTest(sentence=sentence[0][:30]):
                self.assertEqual(end_items(run_book(en_end(("ref", "app", "bio"), sentence=sentence))), [])

    def test_real_headings_after_the_references_are_still_found(self):
        """หัวข้อจริงหลายรูปแบบหลังรายการอ้างอิง ยังนับเป็นภาคผนวก (ไม่อยู่ในสารบัญ = แจ้งเหมือนเดิม)"""
        for heading in ("Appendix A questionnaire", "Appendix A (Consent Form)", "APPENDIX A: Made-up Interview Guide",
                        "Appendix A – Made-up Data", "APPENDIX A"):
            with self.subTest(heading=heading):
                found = [str(i["found"]) for i in end_items(run_book(en_end(("ref", "app", "bio"), appendix=heading,
                                                                             toc=False)))]
                self.assertEqual(found, ["เล่มมีภาคผนวก (APPENDIX) แต่ไม่ปรากฏในสารบัญ"])

    def test_an_appendix_really_before_the_references_stays_orange(self):
        """ภาคผนวกก่อนรายการอ้างอิงจริง = ส้มเหมือนเดิม และนับที่หน้าหัวข้อ ไม่ใช่หน้าที่มีประโยค"""
        for make, heading, lang in ((en_end, "Appendix A questionnaire", "international"),
                                    (en_end, "APPENDIX A", "international"),
                                    (th_end, "ภาคผนวก ก", "thai"),
                                    (th_end, "ภาคผนวก กแบบสอบถามเพื่อการวิจัยเรื่องสวนสมมุติทั้งหมดในเขตเมืองตัวอย่าง", "thai")):
            with self.subTest(heading=heading):
                result = run_book(make(("app", "ref", "bio"), appendix=heading), program_language=lang)
                order = [i for i in items(result, "END.STRUCTURE") if "ลำดับที่พบ" in str(i["found"])]
                self.assertEqual([i["zone"] for i in order], ["RED"])       # สารบัญก็เรียงแบบเดียวกัน = แดง (กฎ 2.2)
                book = make(("app", "ref", "bio"), appendix=heading)
                self.assertIn(f"ภาคผนวก (แผ่นที่ {sentence_page(book) + 2} ของไฟล์)", order[0]["found"])


class EveryCallerUsesTheSameRule(unittest.TestCase):
    """เกณฑ์เดียวกันทุกที่ที่เรียก is_appendix_heading"""

    def test_back_matter_sections(self):
        for book in (en_end(("ref", "app", "bio")), th_end(("ref", "app", "bio"))):
            at = sentence_page(book)
            with self.subTest(book=book[at][:20]):
                self.assertEqual(checker_module.back_matter_sections(book),
                                 [("รายการอ้างอิง", at + 1), ("ภาคผนวก", at + 2), ("ประวัติผู้วิจัย", at + 3)])

    def test_appendix_header_headings(self):
        """ประโยคในหน้าภาคผนวกเองไม่ไปแทนชื่อภาคผนวกที่ยอมให้อยู่ในแถบหัวกระดาษ"""
        book = en_end(("ref", "app", "bio"), sentence=None)
        book[11] = ("6\nAPPENDIX D: MADE-UP DATA\nAppendix D records the made-up bench counts of every quiet garden we visited,\n"
                    "with the made-up notes from the garden club.")
        book.insert(12, f"7\n{BODY_EN}")
        allowed = checker_module.appendix_header_headings(book, [(2, "METHODS", 8)], 6)
        self.assertIn(checker_module.norm("APPENDIX D: MADE-UP DATA"), allowed[12])

    def test_near_references_heading(self):
        """หัวข้อรายการอ้างอิงที่สะกดใกล้เคียงหลังประโยค ยังหาเจอ (ประโยคไม่ใช่จุดหยุดของภาคผนวก)"""
        book = en_end(("ref", "app", "bio"))
        book[10] = book[10].replace("REFERENCES", "REFERNCES")
        near = checker_module.find_near_headings(book, 6, {"references"}, "international")
        self.assertEqual([(n.kind, n.pages) for n in near], [("references", (10,))])


class TheFirstAppendixAfterTheReferencesIsAlwaysAHeading(unittest.TestCase):
    """หัวข้อภาคผนวกจริงชื่อยาว/สองบรรทัดหลังรายการอ้างอิงได้คะแนนครบ — ภาคผนวกแรกหลังรายการอ้างอิงเป็นหัวข้อเสมอ
    (หัวหน้าทีม 1 ม.ค. 2570) ไม่งั้นเล่มไม่เหลือภาคผนวก แล้วแดงผิด "สารบัญระบุภาคผนวก แต่ไม่พบ\""""

    CASES = ((th_end, "ภาคผนวก ก แสดงผลการวิเคราะห์ข้อมูลทางสถิติของแบบสอบถามทั้งฉบับ", "thai"),
             (th_end, "ภาคผนวกและเอกสารประกอบการวิจัยทั้งหมดที่ใช้ในการศึกษาครั้งนี้", "thai"),
             (en_end, "Appendix A for the pilot study interview\nguide and consent form", "international"))

    def test_the_line_is_kept(self):
        for make, heading, _lang in self.CASES:
            with self.subTest(heading=heading[:30]):
                self.assertEqual(sentence_lines(make(("ref", "app", "bio"), sentence=None, appendix=heading)), set())

    def test_the_book_keeps_its_appendix(self):
        for make, heading, lang in self.CASES:
            with self.subTest(heading=heading[:30]):
                result = run_book(make(("ref", "app", "bio"), sentence=None, appendix=heading), program_language=lang)
                self.assertEqual(end_items(result), [])

    def test_a_sentence_in_an_appendix_that_has_started_is_still_cut(self):
        book = en_end(("ref", "app", "bio"), sentence=None)
        book[-2] = book[-2] + ("\nAppendix B shows the made-up scores of every quiet garden in the study, with the\n"
                               "made-up notes from each visit.")
        # หัวข้อ "APPENDIX A" อยู่บนหน้าเดียวกันแล้ว ประโยค "Appendix B shows …" (บรรทัดที่ 4 ของหน้า) จึงตัดได้
        self.assertEqual([line[:19] for _i, line in sentence_lines(book)], ["Appendix B shows th"])
        book[-2] = ("6\nAPPENDIX A\nAppendix A shows the made-up scores of every quiet garden in the study, with the\n"
                    "made-up notes from each visit.")
        self.assertEqual([line[:19] for _i, line in sentence_lines(book)], ["Appendix A shows th"])


# ---------- ข. หน้าแรกของบทไม่มีเลขหน้า (เจ้าของสั่ง 1 ม.ค. 2570 แล้วอนุมัติร่าง "ใช้แบบนี้") ----------

def unnumbered(book, *indexes):
    """ลบบรรทัดเลขหน้า (บรรทัดแรก) ของแผ่นที่ระบุ"""
    book = list(book)
    for i in indexes:
        book[i] = book[i].split("\n", 1)[1]
    return book


EN_CH = {1: 6, 2: 8}          # ดัชนีหน้าแรกของบทใน en_book
TH_CH = {1: 7, 2: 9}          # th_book มีบทคัดย่อสองภาษา


def numbering(result):
    return [(i["zone"], i["location"], i["found"], i["expected"], i["fix"]) for i in items(result, "PAGE.NUMBERING")]


class ChapterFirstPageWithoutANumber(unittest.TestCase):
    """แดง PAGE.NUMBERING ข้อเดียว: หน้าแรกของบทที่ … ไม่มีเลขหน้า · วิธีแก้บรรทัดละบท "บทที่ N หน้า M\""""

    WANT = "ทุกหน้าต้องมีเลขหน้าอารบิก รวมหน้าแรกของบท"

    def test_every_chapter_english(self):
        result = run_book(unnumbered(en_book(), *EN_CH.values()))
        self.assertEqual(numbering(result), [
            ("RED", "หน้าแรกของบทที่ 1, 2", "หน้าแรกของบทที่ 1, 2 ไม่มีเลขหน้า", self.WANT,
             "เติมเลขหน้าที่มุมขวาบน\nบทที่ 1 หน้า 1\nบทที่ 2 หน้า 3")])

    def test_one_chapter_thai(self):
        result = run_book(unnumbered(th_book(), TH_CH[2]), program_language="thai")
        self.assertEqual(numbering(result), [
            ("RED", "หน้าแรกของบทที่ 2", "หน้าแรกของบทที่ 2 ไม่มีเลขหน้า", self.WANT, "เติมเลขหน้าที่มุมขวาบน\nบทที่ 2 หน้า 3")])

    def test_chapter_one_alone_does_not_say_the_first_number_is_2(self):
        for make, at, lang in ((en_book, EN_CH[1], "international"), (th_book, TH_CH[1], "thai")):
            with self.subTest(lang=lang):
                result = run_book(unnumbered(make(), at), program_language=lang)
                self.assertEqual(numbering(result), [
                    ("RED", "หน้าแรกของบทที่ 1", "หน้าแรกของบทที่ 1 ไม่มีเลขหน้า", self.WANT,
                     "เติมเลขหน้าที่มุมขวาบน\nบทที่ 1 หน้า 1")])

    def test_some_chapters_out_of_many(self):
        """6 บท ขาดบทที่ 2 และ 4 — บอกเฉพาะสองบทนั้น รูปแบบเลขบทเดียวกับข้อ CHAPTER สะกดผิด"""
        book = en_book()
        body = [f"{n}\nCHAPTER {(n + 1) // 2}\nMADE-UP PART\n{BODY_EN}" if n % 2 else f"{n}\n{BODY_EN}\n{BODY_EN}"
                for n in range(1, 13)]
        toc = "v\nTABLE OF CONTENTS\nACKNOWLEDGEMENTS iii\nABSTRACT (ENGLISH) iv\n" + "\n".join(
            f"CHAPTER {c} MADE-UP PART {2 * c - 1}" for c in range(1, 7)) + "\nREFERENCES 13\nBIOGRAPHY 14"
        tail = [book[10].replace("5\n", "13\n", 1), book[11].replace("6\n", "14\n", 1)]
        six = book[:5] + [toc] + body + tail
        result = run_book(unnumbered(six, 6 + 2, 6 + 6))
        self.assertEqual(numbering(result), [
            ("RED", "หน้าแรกของบทที่ 2, 4", "หน้าแรกของบทที่ 2, 4 ไม่มีเลขหน้า", self.WANT,
             "เติมเลขหน้าที่มุมขวาบน\nบทที่ 2 หน้า 3\nบทที่ 4 หน้า 7")])

    def test_other_pages_stay_in_the_old_item(self):
        """หน้าอื่นที่ขาดเลขด้วย = ข้อเดิม นับเฉพาะหน้าที่เหลือ (รวมหน้าแรกของรายการอ้างอิง)"""
        result = run_book(unnumbered(en_book(), EN_CH[2], EN_CH[2] + 1, 10))
        self.assertEqual(numbering(result), [
            ("RED", "หน้าแรกของบทที่ 2", "หน้าแรกของบทที่ 2 ไม่มีเลขหน้า", self.WANT, "เติมเลขหน้าที่มุมขวาบน\nบทที่ 2 หน้า 3"),
            ("RED", "ส่วนเนื้อหา และส่วนท้าย", "2 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 10–11 ของไฟล์",
             "ทุกหน้าต้องมีเลขหน้าอารบิก", "เพิ่มเลขหน้าให้ครบทุกหน้า")])

    def test_numbers_that_do_not_agree_give_no_page(self):
        """หน้าก่อน-หลังไม่สอดคล้องกัน = ไม่เดาเลข บอกแค่ว่าขาด · บทที่ 1 ที่หน้าถัดไปไม่ใช่ 2 ยังแจ้งเลขแรกตามเดิม"""
        book = unnumbered(en_book(), EN_CH[2])
        book[9] = book[9].replace("4\n", "9\n", 1)
        rows = [r for r in numbering(run_book(book)) if r[1].startswith("หน้าแรกของบท")]
        self.assertEqual(rows, [("RED", "หน้าแรกของบทที่ 2", "หน้าแรกของบทที่ 2 ไม่มีเลขหน้า", self.WANT,
                                 "เติมเลขหน้าที่มุมขวาบน")])
        book = unnumbered(en_book(), EN_CH[1])
        book[7] = book[7].replace("2\n", "3\n", 1)
        found = [r[2] for r in numbering(run_book(book))]
        self.assertIn("เลขหน้าอารบิกแรกที่พบคือ 3", found)
        self.assertIn("หน้าแรกของบทที่ 1 ไม่มีเลขหน้า", found)

    def test_neighbours_are_worked_out_without_guessing(self):
        text = ["Made-up cover", "Made-up body text"] + ["Made-up body text"] * 3       # หน้าที่มีเนื้อความ (ไม่ใช่มีแต่เลข)
        self.assertEqual(checker_module.unnumbered_chapter_first_pages(
            text, {2: "2", 4: "4"}, [(1, "A", 1, None, ""), (2, "B", 3, None, "")], set()),
            [(1, 1, 1), (2, 3, 3)])
        self.assertEqual(checker_module.unnumbered_chapter_first_pages(
            text, {2: "2", 4: "7"}, [(1, "A", 1, None, ""), (2, "B", 3, None, "")], set()),
            [(1, 1, 1), (2, 3, None)])
        # หน้าที่แถบขอบมีสิ่งที่อาจเป็นเลขหน้า / หน้าที่มีแต่เลข = ข้อยกเว้นเดิม
        self.assertEqual(checker_module.unnumbered_chapter_first_pages(
            text[:3], {2: "2"}, [(1, "A", 1, None, "")], {1}), [])

    def test_the_summary_has_one_line_per_chapter(self):
        result = run_book(unnumbered(en_book(), *EN_CH.values()))
        for line in ("บทที่ 1 หน้า 1", "บทที่ 2 หน้า 3", "เติมเลขหน้าที่มุมขวาบน"):
            self.assertIn(line, result["plain_summary"])

    def test_english(self):
        import check_i18n
        _block, pairs = check_i18n.load_tr()
        for text in ("หน้าแรกของบทที่ 1–6 ไม่มีเลขหน้า", "หน้าแรกของบทที่ 2, 4", self.WANT, "เติมเลขหน้าที่มุมขวาบน",
                     "บทที่ 6 หน้า 76"):
            with self.subTest(text=text):
                english = check_i18n.tr_en(text, pairs)
                self.assertNotRegex(english, r"[ก-๙]")
        self.assertEqual(check_i18n.tr_en("บทที่ 6 หน้า 76", pairs), "Chapter 6: page 76")


if __name__ == "__main__":
    unittest.main()
