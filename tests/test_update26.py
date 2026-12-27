"""อัปเดต 2.6 — หัวข้อส่วนที่ใกล้ชื่อตาม template = ส้มข้อเดียว แทนแดง "ไม่พบ…" (เจ้าของอนุมัติ 27 ธ.ค. 2569 "ทำเป็น 2.6" "ใช้แบบนี้")

กิตติกรรมประกาศ บทคัดย่อไทย/อังกฤษ สารบัญ รายการอ้างอิง ประวัติผู้วิจัย — เล่มที่หัวข้อสะกดต่างเล็กน้อย (เช่น "ACKNOWLEDGMENTS")
ต้องได้ส้ม SECTION.HEADING_NEAR ข้อเดียว และหน้านั้นนับเป็นส่วนนั้นทุกกฎ: เล่มเดียวกันที่หัวข้อตรง template กับที่หัวข้อใกล้
ต่างกันแค่ข้อส้มข้อนี้ · ไม่ใกล้เลย = แดง "ไม่พบ…" เดิม

เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด (ชื่อ รหัส ชื่อเรื่อง) — ไฟล์ PDF เป็นแผ่นเปล่าที่มีอักษรบรรทัดเดียว แล้วแทนข้อความแต่ละแผ่น
ด้วยข้อความของเล่มสมมุติ (_page_text) เพราะตัวสร้าง PDF ในเทสต์เขียนอักษรไทยไม่ได้
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import ethesis_rules
import tools.check_i18n as i18n

_TR_BLOCK, TR_PAIRS = i18n.load_tr()

RULE = "SECTION.HEADING_NEAR"


def _blank_pdf(count):
    """PDF เล็ก ๆ count แผ่น แต่ละแผ่นมีอักษรบรรทัดเดียวกลางหน้า (ไม่ใช่หน้าว่าง) — ข้อความจริงของแผ่นมาจาก _page_text ที่แทนไว้"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for _ in range(count):
        stream = b"BT /F1 12 Tf 1 0 0 1 72 400 Tm (made-up sheet) Tj ET"
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream")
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
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)


def run_book(texts, program_language):
    """ตรวจเล่มสมมุติทั้งเล่ม (run_check จริงทุกกฎ) — คืนผลตรวจ"""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
            return checker_module.run_check(str(path), {"program_language": program_language}, "free",
                                            skip_identity_check=True)


def all_items(result):
    return [dict(item, zone=zone) for zone, items in result["issues_by_zone"].items() for item in items]


def comparable(result):
    """ข้อทุกข้อ (ทุกสี) + แถวเทียบข้อมูล ในรูปที่เทียบกันได้ — ไม่รวมข้อส้มของกฎใหม่"""
    items = sorted((item["zone"], item["rule_id"], item["location"], str(item["found"]), str(item["expected"]),
                    str(item["fix"])) for item in all_items(result) if item["rule_id"] != RULE)
    return items, repr(result["verification"]), repr(result["human_checklist"])


def near_items(result):
    return [item for item in all_items(result) if item["rule_id"] == RULE]


BODY_EN = "This made-up paragraph is ordinary body text about quiet gardens and the people who keep them tidy."
BODY_TH = "ย่อหน้าสมมุตินี้เป็นเนื้อความธรรมดาเกี่ยวกับสวนที่เงียบสงบและผู้คนที่ช่วยกันดูแลสวนให้สะอาดเรียบร้อยอยู่เสมอ"


def english_book(ack="ACKNOWLEDGEMENTS", abstract="ABSTRACT", toc="TABLE OF CONTENTS", ref="REFERENCES",
                 bio="BIOGRAPHY", thai_abstract=None, toc_more=None, extra_front=None, appendix=None):
    """เล่มอังกฤษสมมุติ (นานาชาติ หรือไทย-อังกฤษเมื่อมี thai_abstract) — คืนรายการข้อความทีละแผ่น"""
    labels = iter(["iii", "iv", "v", "vi", "vii", "viii", "ix"])
    pages = [
        "A MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR\nA THESIS SUBMITTED IN PARTIAL FULFILLMENT\n"
        "OF THE REQUIREMENTS FOR\nTHE DEGREE OF MASTER OF SCIENCE (MADE-UP SCIENCE)\n"
        "FACULTY OF GRADUATE STUDIES\nMAHIDOL UNIVERSITY\n2026\nCOPYRIGHT OF MAHIDOL UNIVERSITY",
        "Thesis\nentitled\nA MADE-UP STUDY OF QUIET GARDENS\n....................\nMr. Made-up Author\nCandidate\n"
        "....................\nMade-up Advisor, Ph.D.\nMajor advisor\ni",
        "Thesis\nentitled\nA MADE-UP STUDY OF QUIET GARDENS\nwas submitted to the Faculty of Graduate Studies\n"
        "for the degree of Master of Science (Made-up Science)\non\n1 January 2026\n....................\n"
        "Made-up Chair, Ph.D.\nChair\nThesis defense committee\nii",
    ]
    pages.append(f"{next(labels)}\n{ack}\nThe author thanks the made-up garden club for its patient help.\n"
                 "Made-up Author")
    entries = [f"ACKNOWLEDGEMENTS {pages[-1].split(chr(10))[0]}"]
    pages.append(f"{next(labels)}\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\n"
                 "M.Sc. (MADE-UP SCIENCE)\nTHESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.\n"
                 f"{abstract}\nThis made-up study looks at quiet gardens.\nKEY WORDS: GARDENS / QUIET\n20 pages")
    entries.append(f"ABSTRACT (ENGLISH) {pages[-1].split(chr(10))[0]}")
    if thai_abstract is not None:
        pages.append(f"{next(labels)}\nการศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง 6000000 XXXX/M\n"
                     f"วท.ม. (วิทยาศาสตร์สมมุติ)\n{thai_abstract}\nงานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบ\n"
                     "คำสำคัญ: สวน / ความเงียบ\n20 หน้า")
        entries.append(f"ABSTRACT (THAI) {pages[-1].split(chr(10))[0]}")
    for heading in extra_front or ():
        pages.append(f"{next(labels)}\n{heading}\nA made-up note about quiet gardens.")
    toc_label = next(labels)
    toc_lines = entries + ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 3", "REFERENCES 5"]
    toc_lines += (["APPENDIX 6"] if appendix else []) + [f"BIOGRAPHY {7 if appendix else 6}"]
    if toc_more:
        pages.append(f"{toc_label}\n{toc}\n" + "\n".join(toc_lines[:5]))
        pages.append(f"{next(labels)}\n{toc_more}\n" + "\n".join(toc_lines[5:]))
    else:
        pages.append(f"{toc_label}\n{toc}\n" + "\n".join(toc_lines))
    pages += [f"1\nCHAPTER 1\nINTRODUCTION\n{BODY_EN}\n{BODY_EN}", f"2\n{BODY_EN}\n{BODY_EN}",
              f"3\nCHAPTER 2\nMETHODS\n{BODY_EN}\n{BODY_EN}", f"4\n{BODY_EN}\n{BODY_EN}",
              f"5\n{ref}\nMade-up, A. (2020). A made-up garden source. Made-up Press."]
    if appendix:
        pages += [f"6\n{appendix}"]
    pages.append(f"{7 if appendix else 6}\n{bio}\nNAME Made-up Author\nDATE OF BIRTH 1 January 2000\n"
                 "PLACE OF BIRTH Made-up City\nINSTITUTIONS ATTENDED Made-up University, 2018-2022")
    return pages


def thai_book(ack="กิตติกรรมประกาศ", abs_th="บทคัดย่อ", abs_en="ABSTRACT", toc="สารบัญ", ref="รายการอ้างอิง",
              bio="ประวัติผู้วิจัย"):
    """เล่มไทยสมมุติ (หลักสูตรไทย) — คืนรายการข้อความทีละแผ่น"""
    return [
        "การศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง\nวิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)\nบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล\nพ.ศ. 2569\n"
        "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล",
        "วิทยานิพนธ์\nเรื่อง\nการศึกษาสมมุติเรื่องสวนเงียบ\n....................\nนายสมมุติ ตัวอย่าง\nผู้วิจัย\n"
        "....................\nอาจารย์สมมุติ ที่ปรึกษา, ปร.ด.\nอาจารย์ที่ปรึกษาหลัก\nก",
        "วิทยานิพนธ์\nเรื่อง\nการศึกษาสมมุติเรื่องสวนเงียบ\nได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)\nวันที่ 1 มกราคม 2569\n....................\n"
        "อาจารย์สมมุติ ประธาน, ปร.ด.\nประธานกรรมการสอบวิทยานิพนธ์\nคณะกรรมการ\nข",
        f"ค\n{ack}\nผู้วิจัยขอขอบคุณชมรมสวนสมมุติที่ช่วยเหลืออย่างดีตลอดการศึกษา\nนายสมมุติ ตัวอย่าง",
        f"ง\nการศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง 6000000 XXXX/M\nวท.ม. (วิทยาศาสตร์สมมุติ)\n"
        f"คณะกรรมการที่ปรึกษาวิทยานิพนธ์: อาจารย์สมมุติ ที่ปรึกษา, ปร.ด.\n{abs_th}\n"
        "งานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบ\nคำสำคัญ: สวน / ความเงียบ\n20 หน้า",
        f"จ\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\nM.Sc. (MADE-UP SCIENCE)\n"
        f"THESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.\n{abs_en}\nThis made-up study looks at quiet gardens.\n"
        "KEY WORDS: GARDENS / QUIET\n20 pages",
        f"ฉ\n{toc}\nกิตติกรรมประกาศ ค\nบทคัดย่อภาษาไทย ง\nบทคัดย่อภาษาอังกฤษ จ\nบทที่ 1 บทนำ 1\n"
        "บทที่ 2 วิธีดำเนินการวิจัย 3\nรายการอ้างอิง 5\nประวัติผู้วิจัย 6",
        f"1\nบทที่ 1\nบทนำ\n{BODY_TH}\n{BODY_TH}", f"2\n{BODY_TH}\n{BODY_TH}",
        f"3\nบทที่ 2\nวิธีดำเนินการวิจัย\n{BODY_TH}\n{BODY_TH}", f"4\n{BODY_TH}\n{BODY_TH}",
        f"5\n{ref}\nสมมุติ ตัวอย่าง. (2563). แหล่งข้อมูลสมมุติเรื่องสวน. สำนักพิมพ์สมมุติ.",
        f"6\n{bio}\nชื่อ-สกุล นายสมมุติ ตัวอย่าง\nวัน เดือน ปีเกิด 1 มกราคม 2543\nสถานที่เกิด เมืองสมมุติ\n"
        "ประวัติการศึกษา มหาวิทยาลัยสมมุติ พ.ศ. 2561-2565",
    ]


def missing_texts(result):
    return [str(item["found"]) for item in all_items(result) if item["zone"] == "RED"]


# (ส่วน, ภาษาหลักสูตร, ตัวสร้างเล่ม, ชื่อพารามิเตอร์, หัวข้อที่ใกล้, หัวข้อตาม template, ตำแหน่ง, ข้อความแดงเมื่อไม่พบ)
CASES = (
    ("ack", "international", english_book, "ack", "ACKNOWLEDGMENTS", "ACKNOWLEDGEMENTS",
     "กิตติกรรมประกาศ (หน้า iii)", "ไม่พบกิตติกรรมประกาศ"),
    ("abstract_en", "international", english_book, "abstract", "ABSTRCT", "ABSTRACT",
     "บทคัดย่ออังกฤษ (หน้า iv)", "ไม่พบบทคัดย่อภาษาอังกฤษ"),
    ("toc", "international", english_book, "toc", "TABLE OF CONTENT", "TABLE OF CONTENTS",
     "สารบัญ (หน้า v)", "ไม่พบหน้าสารบัญ"),
    ("references", "international", english_book, "ref", "REFERENCS", "REFERENCES",
     "รายการอ้างอิง (หน้า 5)", "ไม่พบหน้ารายการอ้างอิง"),
    ("biography", "international", english_book, "bio", "BIOGRAPY", "BIOGRAPHY",
     "ประวัติผู้วิจัย (หน้า 6)", "ไม่พบประวัติผู้วิจัย (BIOGRAPHY)"),
    ("ack", "thai", thai_book, "ack", "กิติกรรมประกาศ", "กิตติกรรมประกาศ",
     "กิตติกรรมประกาศ (หน้า ค)", "ไม่พบกิตติกรรมประกาศ"),
    ("abstract_th", "thai", thai_book, "abs_th", "บทคัดย่อภาษาไทย", "บทคัดย่อ",
     "บทคัดย่อไทย (หน้า ง)", "ขาดบทคัดย่อภาษาไทย"),
    ("abstract_en", "thai", thai_book, "abs_en", "บทคัดย่อภาษาอังกฤษ", "ABSTRACT",
     "บทคัดย่ออังกฤษ (หน้า จ)", "ขาดบทคัดย่อภาษาอังกฤษ"),
    ("toc", "thai", thai_book, "toc", "สารบาญ", "สารบัญ", "สารบัญ (หน้า ฉ)", "ไม่พบหน้าสารบัญ"),
    ("references", "thai", thai_book, "ref", "บรรณานุกรรม", "บรรณานุกรม",
     "บรรณานุกรม (หน้า 5)", "ไม่พบหน้ารายการอ้างอิง"),
    ("biography", "thai", thai_book, "bio", "ประวัติผู้ทำวิจัย", "ประวัติผู้วิจัย",
     "ประวัติผู้วิจัย (หน้า 6)", "ไม่พบประวัติผู้วิจัย (BIOGRAPHY)"),
    ("abstract_th", "thai_english", lambda **kw: english_book(**{"thai_abstract": "บทคัดย่อ", **kw}),
     "thai_abstract", "THAI ABSTRACT", "บทคัดย่อ", "บทคัดย่อไทย (หน้า v)", "ขาดบทคัดย่อภาษาไทย"),
    ("abstract_en", "thai_english", lambda **kw: english_book(**{"thai_abstract": "บทคัดย่อ", **kw}),
     "abstract", "ABSTRACT (ENGLSH)", "ABSTRACT", "บทคัดย่ออังกฤษ (หน้า iv)", "ขาดบทคัดย่อภาษาอังกฤษ"),
    ("ack", "thai_english", lambda **kw: english_book(**{"thai_abstract": "บทคัดย่อ", **kw}),
     "ack", "ACKNOWLEDGEMENT PAGE", "ACKNOWLEDGEMENTS", "กิตติกรรมประกาศ (หน้า iii)", "ไม่พบกิตติกรรมประกาศ"),
)


class Update26NearHeadingMatcher(unittest.TestCase):
    """ตัวเทียบหัวข้อ — หัวข้อที่ใกล้ได้ชนิดส่วน · คำพ้อง ประโยค และหัวข้อหน้ารายการไม่ได้"""

    def test_near_spellings_get_their_section(self):
        for line, kind in (("ACKNOWLEDGMENTS", "ack"), ("ACKNOWLEDGMENT", "ack"), ("กิติกรรมประกาศ", "ack"),
                           ("ACKNOWLEDGMENTS iii", "ack"), ("ABSTRCT", "abstract_en"), ("ABTRACT", "abstract_en"),
                           ("ABSTRACT (ENGLISH VERSION)", "abstract_en"), ("บทคัดย่อภาษาอังกฤษ", "abstract_en"),
                           ("ENGLISH ABSTRACT", "abstract_en"), ("บทคัดย่อภาษาไทย", "abstract_th"),
                           ("TABLE OF CONTENT", "toc"), ("TABLE OF CONTENT (CONT.)", "toc"), ("สารบาญ", "toc"),
                           ("REFERENCS", "references"), ("REFFERENCES", "references"), ("บรรณานุกรรม", "references"),
                           ("BIBILIOGRAPHY", "references"), ("BIOGRAPY", "biography"), ("BIOGRAPHIES", "biography"),
                           ("ประวัติผู้ทำวิจัย", "biography")):
            self.assertEqual(kind, (checker_module.near_heading_kind(line) or ("",))[0], line)

    def test_explicit_language_words_decide_the_abstract_first(self):
        """"THAI ABSTRACT" ลงท้ายด้วย ABSTRACT แต่คือบทคัดย่อไทย — คำบอกภาษาตัดสินก่อน (กับดักที่หัวหน้าทีมพบ)"""
        for line, kind in (("THAI ABSTRACT", "abstract_th"), ("ABSTRACT (THIA)", "abstract_th"),
                           ("ABSTARCT (THAI)", "abstract_th"), ("บทคัดย่อ (ภาษาไทย)", "abstract_th"),
                           ("ABSTRACT (THAI VERSION)", "abstract_th"), ("ENGLISH ABSTRACT", "abstract_en"),
                           ("บทคัดย่อ (ภาษาอังกฤษ)", "abstract_en"), ("ABSTRACT IN ENGLSH", "abstract_en")):
            self.assertEqual(kind, (checker_module.near_heading_kind(line) or ("",))[0], line)
        # บอกทั้งสองภาษา = ตัดสินไม่ได้ ไม่เดา
        self.assertIsNone(checker_module.near_heading_kind("ABSTRACT (THAI / ENGLISH)"))

    def test_synonyms_sentences_and_other_headings_are_not_near(self):
        for line in ("คำขอบคุณ", "CURRICULUM VITAE", "INDEX", "สารบัญภาพประกอบ", "สารบัญแผนภูมิ", "บทที่ 1 บทนำ",
                     "Abstract thinking is a skill that develops slowly over many made-up years",
                     "Acknowledgement of the made-up sources is given in chapter two",
                     "Knowledge Management", "Bibliographic notes", "CHAPTER 5 CONCLUSION",
                     "Made-up City", "", "iii"):
            self.assertIsNone(checker_module.near_heading_kind(line), line)

    def test_the_old_silent_headings_stay_exact(self):
        for line, kind in (("ABSTRACT (THAI)", "abstract_th"), ("ABSTRACT IN THAI", "abstract_th"),
                           ("ABSTRACT (ENGLISH)", "abstract_en"), ("ABSTRACT IN ENGLISH", "abstract_en")):
            self.assertEqual(kind, checker_module.front_section_kind(f"{line}\nA made-up abstract body.")[0], line)


class Update26NearHeadingBooks(unittest.TestCase):
    """เล่มสมมุติทั้งเล่ม: ใกล้ = ส้มข้อเดียว ไม่มีแดง "ไม่พบ" และไม่มีข้อพ่วง · ไม่พบจริง = แดงเดิม · ตรง = ไม่มีข้อใหม่"""

    _baselines = {}

    def _baseline(self, language, make):
        key = (language, make)
        if key not in self._baselines:
            self._baselines[key] = run_book(make(), language)
        return self._baselines[key]

    def test_the_exact_books_have_no_new_item_and_no_missing_section(self):
        for language, make in (("international", english_book), ("thai", thai_book),
                               ("thai_english", CASES[-1][2])):
            result = self._baseline(language, make)
            self.assertEqual([], near_items(result), language)
            section_missing = {case[-1] for case in CASES}
            self.assertFalse([t for t in missing_texts(result) if any(m in t for m in section_missing)], language)

    def test_a_near_heading_is_one_orange_item_and_nothing_else_changes(self):
        for section, language, make, param, near, canonical, location, _missing in CASES:
            with self.subTest(section=section, language=language, heading=near):
                result = run_book(make(**{param: near}), language)
                [item] = near_items(result)
                self.assertEqual("ORANGE", item["zone"])
                self.assertEqual(location, item["location"])
                self.assertTrue(str(item["found"]).startswith(f'หัวข้อหน้านี้เขียนว่า "{near}"'), item["found"])
                self.assertEqual(f'หัวข้อหน้านี้ต้องเป็น "{canonical}" ตาม template', item["expected"])
                self.assertEqual(f'แก้หัวข้อเป็น "{canonical}"', item["fix"])
                for field in ("location", "found", "expected", "fix"):     # หน้ารายงานภาษาอังกฤษแปลครบ
                    for line in str(item[field]).split("\n"):
                        self.assertEqual([], i18n.translation_problems(line, i18n.tr_en(line, TR_PAIRS)), line)
                exact = run_book(make(**{param: canonical}), language)
                self.assertEqual([], near_items(exact))
                self.assertEqual(comparable(exact), comparable(result))

    def test_a_section_that_is_really_missing_stays_red(self):
        for section, language, make, param, _near, _canonical, _location, missing in CASES:
            with self.subTest(section=section, language=language):
                result = run_book(make(**{param: "MADE-UP NOTES"}), language)
                self.assertEqual([], near_items(result))
                self.assertTrue([t for t in missing_texts(result) if missing in t], missing_texts(result))

    def test_the_thai_abstract_is_not_looked_for_in_an_international_book(self):
        result = run_book(english_book(extra_front=["บทคัดย่อ (ภาษาไทย)"]), "international")
        self.assertEqual([], near_items(result))
        self.assertFalse([t for t in missing_texts(result) if "มีบทคัดย่อภาษาไทย" in t])
        self.assertEqual(comparable(run_book(english_book(extra_front=["MADE-UP NOTES"]), "international")),
                         comparable(result))

    def test_without_approved_data_the_abstracts_are_not_looked_for(self):
        """ไม่มีข้อมูลอนุมัติ = ไม่มีข้อ "ไม่พบบทคัดย่อ" อยู่แล้ว จึงไม่ค้นหัวข้อใกล้ของบทคัดย่อ"""
        result = run_book(english_book(abstract="ABSTRCT"), "")
        self.assertEqual([], near_items(result))

    def test_a_continued_table_of_contents_counts_both_pages(self):
        exact = run_book(english_book(toc_more="TABLE OF CONTENTS (CONT.)"), "international")
        near = run_book(english_book(toc="TABLE OF CONTENT", toc_more="TABLE OF CONTENT (CONT.)"), "international")
        [item] = near_items(near)
        self.assertEqual("สารบัญ (หน้า v)", item["location"])
        self.assertEqual(comparable(exact), comparable(near))

    def test_a_correctly_spelled_continuation_page_is_never_the_first_page(self):
        """หน้าแรกสะกดผิด หน้า "(ต่อ)" สะกดถูก (หัวหน้าทีม 28 ธ.ค. 2569) — เดิมหน้า (ต่อ) ได้คะแนนเต็ม จึงถูกเลือกแทนหน้าแรก
        และข้อบอกว่า "REFERENCES" ต้องเป็น "REFERENCES" """
        for heading, more in (("REFERENCS", "REFERENCES (CONT.)"), ("REFERANCS", "REFERENCES (CONT-1)")):
            with self.subTest(more=more):
                book = english_book(ref=heading)
                at = next(i for i, t in enumerate(book) if t.split("\n")[1:2] == [heading])
                book.insert(at + 1, f"{int(book[at].split()[0]) + 1}\n{more}\nMade-up, B. (2020). Another made-up entry.")
                [item] = near_items(run_book(book, "international"))
                self.assertIn(f'"{heading}"', item["found"])
                self.assertEqual(f"รายการอ้างอิง (หน้า {book[at].split()[0]})", item["location"])

    def test_a_continuation_page_alone_does_not_stand_for_the_section(self):
        result = run_book(english_book(ref="REFERENCES (CONT.)"), "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบหน้ารายการอ้างอิง" in t])

    def test_two_far_apart_pages_with_the_same_near_heading_stay_red(self):
        """สองหน้าใกล้เท่ากันและไม่ใช่หน้าต่อกัน — เลือกไม่ได้ว่าหน้าไหน จึงไม่เดา คงแดง "ไม่พบ" (ทางที่ปลอดภัย)"""
        result = run_book(english_book(ack="ACKNOWLEDGMENTS", extra_front=["ACKNOWLEDGMENTS"]), "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบกิตติกรรมประกาศ" in t])

    def test_no_false_match_in_body_toc_lines_or_appendix(self):
        # รายการในสารบัญ "ACKNOWLEDGMENTS iii" ไม่ใช่หัวข้อหน้า — หน้าสารบัญไม่ถูกนับเป็นกิตติกรรมประกาศ
        book = english_book(ack="MADE-UP NOTES")
        toc_at = next(i for i, t in enumerate(book) if t.split("\n")[1] == "TABLE OF CONTENTS")
        book[toc_at] = book[toc_at].replace("ACKNOWLEDGEMENTS iii", "ACKNOWLEDGMENTS iii")
        result = run_book(book, "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบกิตติกรรมประกาศ" in t])
        # ประโยคในเนื้อหาและหัวข้อย่อยในบทสุดท้าย ไม่ใช่หน้ารายการอ้างอิง
        book = english_book(ref="MADE-UP NOTES")
        book[book.index(f"4\n{BODY_EN}\n{BODY_EN}")] = f"4\nBibliographic notes\nReferences were kept by the made-up club.\n{BODY_EN}"
        result = run_book(book, "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบหน้ารายการอ้างอิง" in t])
        # หน้าในภาคผนวก (หลังหัวข้อ APPENDIX) ไม่ใช่หน้ารายการอ้างอิง และ "ABSTRCT" ในภาคผนวกไม่ใช่บทคัดย่อ
        book = english_book(ref="MADE-UP NOTES", abstract="MADE-UP SUMMARY", appendix="APPENDIX\nA made-up survey form.")
        book.insert(len(book) - 1, "7\nREFERENCS\nABSTRCT\nA made-up reprinted paper.")
        book[-1] = book[-1].replace("7\n", "8\n", 1)
        result = run_book(book, "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบหน้ารายการอ้างอิง" in t])
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบบทคัดย่อภาษาอังกฤษ" in t])

    def test_a_real_page_whose_heading_carries_the_page_number_is_orange(self):
        """หัวกระดาษติดมากับบรรทัดหัวข้อ ("ACKNOWLEDGMENTS iii") บนหน้ากิตติกรรมประกาศจริง — front_section_kind รับรูปนี้
        เมื่อสะกดตรง จึงต้องเป็นส้มเหมือนหัวข้อที่ไม่มีเลขหน้า (หัวหน้าทีม 28 ธ.ค. 2569) · ข้อความยกหัวข้อโดยไม่มีเลขหน้า"""
        exact = english_book()
        near = english_book(ack="ACKNOWLEDGMENTS")
        for book in (exact, near):
            at = next(i for i, t in enumerate(book) if t.startswith("iii\n"))
            book[at] = book[at].replace("iii\n", "", 1).replace("\n", " iii\n", 1)
        self.assertTrue(near[3].startswith("ACKNOWLEDGMENTS iii\n"), near[3])
        exact_result = run_book(exact, "international")
        result = run_book(near, "international")
        [item] = near_items(result)
        self.assertEqual("ORANGE", item["zone"])
        # ไม่มีบรรทัดเลขหน้าแยก (เลขอยู่ในบรรทัดหัวข้อ) — ตัวอ่านเลขหน้าเดิมให้ตำแหน่งแบบเดียวกับเล่มที่สะกดตรง
        self.assertTrue(item["location"].startswith("กิตติกรรมประกาศ ("), item["location"])
        self.assertTrue(str(item["found"]).startswith('หัวข้อหน้านี้เขียนว่า "ACKNOWLEDGMENTS"'), item["found"])
        self.assertNotIn("iii", str(item["found"]))
        self.assertFalse([t for t in missing_texts(result) if "ไม่พบกิตติกรรมประกาศ" in t])
        self.assertEqual(comparable(exact_result), comparable(result))

    def test_a_short_continued_contents_page_is_not_that_section(self):
        """หน้าสารบัญต่อที่มีรายการไม่ถึง 5 บรรทัด (ไม่เข้า looks_like_contents_page) — บรรทัดรายการมีเลขหน้าเหมือนกัน
        "ACKNOWLEDGMENTS iii" บนหน้านี้จึงไม่ใช่หัวข้อกิตติกรรมประกาศ ยังแดง "ไม่พบ" """
        book = english_book(ack="MADE-UP NOTES")
        toc_at = next(i for i, t in enumerate(book) if t.split("\n")[1] == "TABLE OF CONTENTS")
        book.insert(toc_at + 1, "vi\nACKNOWLEDGMENTS iii\nABSTRACT (ENGLISH) iv\nBIOGRAPHY 6")
        self.assertFalse(checker_module.looks_like_contents_page(book[toc_at + 1]))
        result = run_book(book, "international")
        self.assertEqual([], near_items(result))
        self.assertTrue([t for t in missing_texts(result) if "ไม่พบกิตติกรรมประกาศ" in t])
        for entries in ("ACKNOWLEDGMENTS iii\nABSTRACT ........ iv", "ACKNOWLEDGMENTS iii\nABSTRACT ........"):
            with self.subTest(entries):
                self.assertIsNone(checker_module._best_near_line(entries.split("\n")))

    def test_the_existing_heading_rules_still_win(self):
        """CONTENTS = แดงเดิม · "เอกสารอ้างอิง" = แดงชื่อผิดเดิม · ประวัติผู้เขียนในเล่มไทยที่ไม่ตรง = แดงเดิม — ไม่มีข้อซ้ำเรื่องเดียวกัน"""
        for book, language, red in ((english_book(toc="CONTENTS"), "international", 'หัวข้อหน้าสารบัญเขียนว่า "CONTENTS"'),
                                    (thai_book(ref="เอกสารอ้างอิง"), "thai", 'หัวข้อนี้ในเล่มเขียนว่า "เอกสารอ้างอิง"'),
                                    (english_book(bio="ประวัติผู้เขียน"), "international", None)):
            result = run_book(book, language)
            self.assertEqual([], near_items(result), red)
            if red:
                self.assertTrue([t for t in missing_texts(result) if red in t], missing_texts(result))

    def test_the_item_waits_for_staff_then_reads_in_the_summary(self):
        """ส้มรอยืนยัน: ยังไม่อยู่ในจุดที่นักศึกษาต้องแก้จนเจ้าหน้าที่กดไม่ผ่าน · กดแล้วได้ถ้อยคำของข้อนี้ แปลอังกฤษได้ครบ"""
        result = run_book(english_book(ack="ACKNOWLEDGMENTS"), "international")
        index = next(k for k, item in enumerate(result["issues_by_zone"]["ORANGE"]) if item["rule_id"] == RULE)
        must_fix = len(result["issues_by_zone"]["RED"])
        pending = checker_module.plain_summary(result)
        to_fix, _sep, waiting = pending.partition("รอยืนยัน")
        self.assertIn(f"กรุณาแก้ไขทั้งหมด {must_fix} จุด", to_fix)
        self.assertNotIn('"ACKNOWLEDGEMENTS"', to_fix)
        self.assertIn('หัวข้อหน้านี้เขียนว่า "ACKNOWLEDGMENTS"', waiting)
        failed = checker_module.plain_summary(result, failed=[f"ORANGE:{index}"])
        to_fix = failed.partition("รอยืนยัน")[0]
        self.assertIn(f"กรุณาแก้ไขทั้งหมด {must_fix + 1} จุด", to_fix)
        self.assertIn("กิตติกรรมประกาศ (หน้า iii)", to_fix)
        self.assertIn('"ACKNOWLEDGEMENTS"', to_fix)
        for line in to_fix.split("\n"):
            self.assertEqual([], i18n.translation_problems(line, i18n.tr_en(line, TR_PAIRS)), line)
        html = (Path(checker_module.__file__).parent / "templates" / "report.html").read_text(encoding="utf-8")
        for pattern in ('[/^หัวข้อหน้านี้ต้องเป็น ("[^"]*") ตาม template$/g,', '[/^แก้หัวข้อเป็น ("[^"]*")$/g,',
                        '[/หัวข้อหน้านี้เขียนว่า ("[^"]*")/g,'):
            self.assertIn(pattern, html)


def _styled_pdf(pages):
    """PDF ที่วางข้อความตามพิกัด พร้อมขนาดและตัวหนา — แต่ละหน้าเป็นรายการ (x, y, ข้อความ, ขนาด, ตัวหนาไหม) · อักษรอังกฤษเท่านั้น"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    kids = []
    for lines in pages:
        stream = " ".join(f"BT /F{2 if bold else 1} {size} Tf 1 0 0 1 {x} {y} Tm ({text}) Tj ET"
                          for x, y, text, size, bold in lines).encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream")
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
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return bytes(pdf)


class Update26NearHeadingBold(unittest.TestCase):
    """ไฟล์ PDF จริง (ตัวหนาอ่านจากฟอนต์): หัวข้อที่ใกล้ยังถูกตรวจตัวหนาเหมือนหัวข้อที่สะกดตรง — หาบรรทัดด้วยคำที่พิมพ์จริง"""

    def _run(self, heading):
        ack = [(300, 800, "iii", 12, False), (220, 770, heading, 14, False),
               (72, 740, "The author thanks the made-up garden club for its help.", 12, False)]
        toc = [(300, 800, "iv", 12, False), (220, 770, "TABLE OF CONTENTS", 14, True),
               (72, 740, "ACKNOWLEDGEMENTS iii", 12, True), (72, 724, "CHAPTER 1 INTRODUCTION 1", 12, True),
               (72, 708, "CHAPTER 2 METHODS 2", 12, True)]
        cover = [(150, 700, "A MADE-UP STUDY OF QUIET GARDENS", 16, True), (230, 650, "MADE-UP AUTHOR", 14, True),
                 (200, 200, "MAHIDOL UNIVERSITY", 14, True), (270, 180, "2026", 14, True),
                 (170, 160, "COPYRIGHT OF MAHIDOL UNIVERSITY", 14, True)]
        pages = [cover, ack, toc]
        for number, (head, title) in enumerate((("CHAPTER 1", "INTRODUCTION"), ("CHAPTER 2", "METHODS")), start=1):
            pages.append([(300, 800, str(number), 12, False), (255, 770, head, 14, True), (240, 752, title, 14, True),
                          *[(72, 720 - 16 * k, BODY_EN, 12, False) for k in range(3)]])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_styled_pdf(pages))
            return checker_module.run_check(str(path), {"program_language": "international"}, "free",
                                            skip_identity_check=True)

    def test_a_plain_near_heading_gets_the_same_bold_item(self):
        exact, near = self._run("ACKNOWLEDGEMENTS"), self._run("ACKNOWLEDGMENTS")
        bold = [(i["location"], str(i["found"]), str(i["expected"])) for i in all_items(exact)
                if i["rule_id"] == "FORMAT.FRONT_BOLD"]
        self.assertTrue([b for b in bold if b[0] == "กิตติกรรมประกาศ (หน้า iii)"], bold)
        # ข้อตัวหนายกหัวข้อตามที่เล่มพิมพ์ ("ACKNOWLEDGMENTS") — ต่างกันแค่คำที่ยกมา นอกนั้นเหมือนกันทุกข้อ
        quoted = repr(comparable(near)).replace('หัวข้อ "ACKNOWLEDGMENTS"', 'หัวข้อ "ACKNOWLEDGEMENTS"')
        self.assertEqual(repr(comparable(exact)), quoted)
        self.assertNotEqual(repr(comparable(near)), quoted)
        [item] = near_items(near)
        self.assertEqual("กิตติกรรมประกาศ (หน้า iii)", item["location"])


class Update26RuleEntry(unittest.TestCase):
    def test_the_rule_is_in_the_catalog_in_both_languages(self):
        entry = ethesis_rules.RULE_CATALOG[RULE]
        self.assertEqual("ORANGE", entry["failure_zone"])
        for field in ("title", "title_en", "checks", "checks_en", "basis"):
            self.assertTrue(entry[field], field)
        self.assertTrue([r for r in entry["references"] if "27 ธ.ค. 2569" in r and "2.6" in r])
        self.assertEqual("ORANGE", checker_module.SECTION_HEADING_NEAR_ZONE)

    def test_the_new_item_is_added_outside_run_check(self):
        import inspect
        source = inspect.getsource(checker_module.run_check)
        self.assertNotIn(f'"{RULE}"', source)
        self.assertIn(f'"{RULE}"', inspect.getsource(checker_module._report_near_headings))


if __name__ == "__main__":
    unittest.main()
