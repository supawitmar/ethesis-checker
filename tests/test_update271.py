"""อัปเดต 2.7.1 — หัวข้อที่มีอยู่แต่สะกดผิด เดิมแดง ตอนนี้ส้มด้วยถ้อยคำที่ระบบใช้อยู่แล้ว (เจ้าของพบในเล่มจริง 28 ธ.ค. 2569)

1. หัวข้อในสารบัญสะกดผิด ("บรรณานุกรรม" "REFERENCS" "APENDIX") เดิมแดง "เล่มมี… แต่ไม่ปรากฏในสารบัญ" เพราะเทียบกับป้าย
   "รายการอ้างอิง/บรรณานุกรม" (ไทยรวมสองคำ) หรือป้ายไทยในเล่มอังกฤษ → ส้ม FRONT.TOC_HEADING_SPELLING คำที่ถูกเป็นคำเดียวตามภาษาเล่ม
2. หัวข้อหน้ารายการสะกดผิด ("LISTS OF TABLES") เดิมแดง "สารบัญระบุหัวข้อ … แต่ไม่พบส่วนดังกล่าวในเล่ม" → ส้มถ้อยคำแบบหัวข้อเอกพจน์
   และหน้านั้นนับเป็นหน้ารายการทุกกฎ

เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด — PDF แผ่นเปล่า แล้วแทนข้อความแต่ละแผ่นด้วย _page_text (แบบ test_update26)
"""
import inspect
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import tools.check_i18n as i18n
from test_update26 import _blank_pdf

_TR_BLOCK, TR_PAIRS = i18n.load_tr()

SPELL = "FRONT.TOC_HEADING_SPELLING"
CONTENT = "FRONT.TOC_CONTENT"
NEAR = "SECTION.HEADING_NEAR"

BODY_EN = "This made-up paragraph is ordinary body text about quiet gardens and the people who keep them tidy."
BODY_TH = "ย่อหน้าสมมุตินี้เป็นเนื้อความธรรมดาเกี่ยวกับสวนที่เงียบสงบและผู้คนที่ช่วยกันดูแลสวนให้สะอาดเรียบร้อยอยู่เสมอ"

EN_TOC = {"ack": "ACKNOWLEDGEMENTS", "abstract_en": "ABSTRACT (ENGLISH)", "abstract_th": "ABSTRACT (THAI)",
          "references": "REFERENCES", "appendix": "APPENDIX", "biography": "BIOGRAPHY"}
EN_PAGE = {"ack": "ACKNOWLEDGEMENTS", "abstract_en": "ABSTRACT", "abstract_th": "ABSTRACT (THAI)",
           "references": "REFERENCES", "appendix": "APPENDIX", "biography": "BIOGRAPHY"}
TH_TOC = {"ack": "กิตติกรรมประกาศ", "abstract_th": "บทคัดย่อภาษาไทย", "abstract_en": "บทคัดย่อภาษาอังกฤษ",
          "references": "รายการอ้างอิง", "appendix": "ภาคผนวก", "biography": "ประวัติผู้วิจัย"}
TH_PAGE = {"ack": "กิตติกรรมประกาศ", "abstract_th": "บทคัดย่อ", "abstract_en": "ABSTRACT",
           "references": "รายการอ้างอิง", "appendix": "ภาคผนวก", "biography": "ประวัติผู้วิจัย"}
EN_LISTS = (("LIST OF TABLES", "LIST OF TABLES", "Table 1.1 A made-up table of garden plants 2"),
            ("LIST OF FIGURES", "LIST OF FIGURES", "Figure 1.1 A made-up garden plan 2"))
TH_LISTS = (("สารบัญตาราง", "สารบัญตาราง", "ตารางที่ 1.1 ตารางสมมุติของพืชในสวน 2"),
            ("สารบัญภาพ", "สารบัญภาพ", "ภาพที่ 1.1 แผนผังสวนสมมุติ 2"))


def english_book(language="international", toc=None, page=None, lists=EN_LISTS):
    """เล่มอังกฤษสมมุติ (international / thai_english) · toc/page = {ชนิด: หัวข้อที่พิมพ์ (None = ไม่มีบรรทัดนั้น)} ·
    lists = [(บรรทัดในสารบัญ หรือ None, หัวข้อหน้า, บรรทัดรายการ)]"""
    toc = dict(EN_TOC, **(toc or {}))
    page = dict(EN_PAGE, **(page or {}))
    labels = iter(["iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi"])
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
    entries = []
    label = next(labels)
    pages.append(f"{label}\n{page['ack']}\nThe author thanks the made-up garden club for its patient help.\n"
                 "Made-up Author")
    entries.append(("ack", label))
    label = next(labels)
    pages.append(f"{label}\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\n"
                 "M.Sc. (MADE-UP SCIENCE)\nTHESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.\n"
                 f"{page['abstract_en']}\nThis made-up study looks at quiet gardens.\nKEY WORDS: GARDENS / QUIET\n20 pages")
    entries.append(("abstract_en", label))
    if language == "thai_english":
        label = next(labels)
        pages.append(f"{label}\nการศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง 6000000 XXXX/M\n"
                     f"วท.ม. (วิทยาศาสตร์สมมุติ)\n{page['abstract_th']}\nงานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบ\n"
                     "คำสำคัญ: สวน / ความเงียบ\n20 หน้า")
        entries.append(("abstract_th", label))
    toc_label = next(labels)
    list_labels = [next(labels) for _ in lists]
    toc_lines = [f"{toc[kind]} {label}" for kind, label in entries if toc[kind] is not None]
    toc_lines += [f"{line} {label}" for (line, _head, _row), label in zip(lists, list_labels) if line]
    toc_lines += ["CHAPTER 1 INTRODUCTION 1", "CHAPTER 2 METHODS 3"]
    toc_lines += [f"{toc[kind]} {at}" for kind, at in (("references", 5), ("appendix", 6), ("biography", 7))
                  if toc[kind] is not None]
    pages.append(f"{toc_label}\nTABLE OF CONTENTS\n" + "\n".join(toc_lines))
    for (_line, head, row), label in zip(lists, list_labels):
        pages.append(f"{label}\n{head}\nPage\n{row}")
    pages += [f"1\nCHAPTER 1\nINTRODUCTION\n{BODY_EN}\n{BODY_EN}", f"2\n{BODY_EN}\n{BODY_EN}",
              f"3\nCHAPTER 2\nMETHODS\n{BODY_EN}\n{BODY_EN}", f"4\n{BODY_EN}\n{BODY_EN}",
              f"5\n{page['references']}\nMade-up, A. (2020). A made-up garden source. Made-up Press.",
              f"6\n{page['appendix']}\nA made-up form used in the garden survey.",
              f"7\n{page['biography']}\nNAME Made-up Author\nDATE OF BIRTH 1 January 2000\n"
              "PLACE OF BIRTH Made-up City\nINSTITUTIONS ATTENDED Made-up University, 2018-2022"]
    return pages


def thai_book(toc=None, page=None, lists=TH_LISTS):
    """เล่มไทยสมมุติ (หลักสูตรไทย) — พารามิเตอร์แบบ english_book"""
    toc = dict(TH_TOC, **(toc or {}))
    page = dict(TH_PAGE, **(page or {}))
    labels = iter(["ฉ", "ช", "ซ", "ฌ"])
    toc_label = next(labels)
    list_labels = [next(labels) for _ in lists]
    toc_lines = [f"{toc[kind]} {label}" for kind, label in (("ack", "ค"), ("abstract_th", "ง"), ("abstract_en", "จ"))
                 if toc[kind] is not None]
    toc_lines += [f"{line} {label}" for (line, _head, _row), label in zip(lists, list_labels) if line]
    toc_lines += ["บทที่ 1 บทนำ 1", "บทที่ 2 วิธีดำเนินการวิจัย 3"]
    toc_lines += [f"{toc[kind]} {at}" for kind, at in (("references", 5), ("appendix", 6), ("biography", 7))
                  if toc[kind] is not None]
    pages = [
        "การศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง\nวิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)\nบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล\nพ.ศ. 2569\n"
        "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล",
        "วิทยานิพนธ์\nเรื่อง\nการศึกษาสมมุติเรื่องสวนเงียบ\n....................\nนายสมมุติ ตัวอย่าง\nผู้วิจัย\n"
        "....................\nอาจารย์สมมุติ ที่ปรึกษา, ปร.ด.\nอาจารย์ที่ปรึกษาหลัก\nก",
        "วิทยานิพนธ์\nเรื่อง\nการศึกษาสมมุติเรื่องสวนเงียบ\nได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร\n"
        "ปริญญาวิทยาศาสตรมหาบัณฑิต (วิทยาศาสตร์สมมุติ)\nวันที่ 1 มกราคม 2569\n....................\n"
        "อาจารย์สมมุติ ประธาน, ปร.ด.\nประธานกรรมการสอบวิทยานิพนธ์\nคณะกรรมการ\nข",
        f"ค\n{page['ack']}\nผู้วิจัยขอขอบคุณชมรมสวนสมมุติที่ช่วยเหลืออย่างดีตลอดการศึกษา\nนายสมมุติ ตัวอย่าง",
        f"ง\nการศึกษาสมมุติเรื่องสวนเงียบ\nนายสมมุติ ตัวอย่าง 6000000 XXXX/M\nวท.ม. (วิทยาศาสตร์สมมุติ)\n"
        f"คณะกรรมการที่ปรึกษาวิทยานิพนธ์: อาจารย์สมมุติ ที่ปรึกษา, ปร.ด.\n{page['abstract_th']}\n"
        "งานวิจัยสมมุตินี้ศึกษาสวนที่เงียบสงบ\nคำสำคัญ: สวน / ความเงียบ\n20 หน้า",
        f"จ\nA MADE-UP STUDY OF QUIET GARDENS\nMADE-UP AUTHOR 6000000 XXXX/M\nM.Sc. (MADE-UP SCIENCE)\n"
        f"THESIS ADVISORY COMMITTEE: MADE-UP ADVISOR, Ph.D.\n{page['abstract_en']}\nThis made-up study looks at quiet gardens.\n"
        "KEY WORDS: GARDENS / QUIET\n20 pages",
        f"{toc_label}\nสารบัญ\n" + "\n".join(toc_lines),
    ]
    for (_line, head, row), label in zip(lists, list_labels):
        pages.append(f"{label}\n{head}\nหน้า\n{row}")
    pages += [f"1\nบทที่ 1\nบทนำ\n{BODY_TH}\n{BODY_TH}", f"2\n{BODY_TH}\n{BODY_TH}",
              f"3\nบทที่ 2\nวิธีดำเนินการวิจัย\n{BODY_TH}\n{BODY_TH}", f"4\n{BODY_TH}\n{BODY_TH}",
              f"5\n{page['references']}\nสมมุติ ตัวอย่าง. (2563). แหล่งข้อมูลสมมุติเรื่องสวน. สำนักพิมพ์สมมุติ.",
              f"6\n{page['appendix']}\nแบบสอบถามสมมุติที่ใช้ในการสำรวจสวน",
              f"7\n{page['biography']}\nชื่อ-สกุล นายสมมุติ ตัวอย่าง\nวัน เดือน ปีเกิด 1 มกราคม 2543\n"
              "สถานที่เกิด เมืองสมมุติ\nประวัติการศึกษา มหาวิทยาลัยสมมุติ พ.ศ. 2561-2565"]
    return pages


def run_book(texts, program_language):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
            return checker_module.run_check(str(path), {"program_language": program_language}, "free",
                                            skip_identity_check=True)


def items(result, rule=None):
    return [dict(item, zone=zone) for zone, lst in result["issues_by_zone"].items() for item in lst
            if rule is None or item["rule_id"] == rule]


def comparable(result, drop=()):
    rows = sorted((i["zone"], i["rule_id"], i["location"], str(i["found"]), str(i["expected"]), str(i["fix"]))
                  for i in items(result) if (i["rule_id"], str(i["found"])) not in drop)
    return rows, repr(result["verification"]), repr(result["human_checklist"])


def toc_spelling(result):
    """ข้อส้ม 'สารบัญสะกดหัวข้อนี้ผิด…' → [(หัวข้อที่พิมพ์, คำที่ถูก)]"""
    out = []
    for item in items(result, SPELL):
        m = re.match(r'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "([^"]*)"', str(item["found"]))
        if m:
            out.append((m.group(1), re.match(r'หัวข้อในสารบัญต้องสะกดว่า "([^"]*)"', item["expected"]).group(1)))
    return out


def page_spelling(result):
    """ข้อส้ม 'หัวข้อหน้านี้เขียนว่า…' ของกฎสะกดหัวข้อ (หน้ารายการ) → [(ตำแหน่ง, หัวข้อที่พิมพ์, หัวข้อตาม template)]"""
    out = []
    for item in items(result, SPELL):
        m = re.match(r'หัวข้อหน้านี้เขียนว่า "([^"]*)"', str(item["found"]))
        if m:
            out.append((item["location"], m.group(1),
                        re.match(r'หัวข้อหน้านี้ต้องเป็น "([^"]*)" ตาม template', item["expected"]).group(1)))
    return out


def reds(result, rule=CONTENT):
    return [str(i["found"]) for i in items(result, rule) if i["zone"] == "RED"]


# (ภาษาหลักสูตร, ชนิด, หัวข้อสารบัญที่สะกดผิด, คำที่ถูก, หัวข้อหน้าจริง (None = ตามแม่แบบ))
EN_TOC_CASES = (
    ("references", "REFERENCS", "REFERENCES", None),
    ("references", "BIBLIOGRAPY", "BIBLIOGRAPHY", "BIBLIOGRAPHY"),
    ("ack", "ACKNOWLEDGMENTS", "ACKNOWLEDGEMENTS", None),
    ("abstract_en", "ABSTRCT", "ABSTRACT", None),
    ("biography", "BIOGRAPY", "BIOGRAPHY", None),
    ("appendix", "APENDIX", "APPENDIX", None),
)
TH_TOC_CASES = (
    ("references", "บรรณานุกรรม", "บรรณานุกรม", "บรรณานุกรม"),
    ("references", "รายการอ้างอิ", "รายการอ้างอิง", None),
    ("ack", "กิติกรรมประกาศ", "กิตติกรรมประกาศ", None),
    ("abstract_en", "บทคัดย่อภาษาอังกฤ", "บทคัดย่อภาษาอังกฤษ", None),
    ("abstract_th", "บทคัดย่อภาษาไท", "บทคัดย่อภาษาไทย", None),
    ("biography", "ประวัติผู้จัย", "ประวัติผู้วิจัย", None),
    ("appendix", "ภาคผนวค", "ภาคผนวก", None),
)


class Update271TocSpelling(unittest.TestCase):
    def check_case(self, make, language, kind, printed, right, page_head):
        page = {kind: page_head} if page_head else {}
        result = run_book(make(toc={kind: printed}, page=page), language)
        self.assertEqual([(printed, right)], toc_spelling(result))
        self.assertEqual([], [t for t in reds(result) if "แต่ไม่ปรากฏในสารบัญ" in t])
        spelling = items(result, SPELL)[0]
        self.assertEqual("ORANGE", spelling["zone"])
        self.assertNotIn("/", spelling["expected"])
        if language != "thai":
            self.assertIsNone(re.search(r"[ก-๙]", right), right)
        # เล่มเดียวกันที่สารบัญพิมพ์คำที่แนะนำ: ต่างกันแค่ข้อส้มข้อนี้
        good = run_book(make(toc={kind: right}, page=page), language)
        self.assertEqual(comparable(good), comparable(result, drop={(SPELL, str(spelling["found"]))}))

    def test_english_books(self):
        for language in ("international", "thai_english"):
            for kind, printed, right, page_head in EN_TOC_CASES:
                with self.subTest(language=language, printed=printed):
                    self.check_case(lambda **kw: english_book(language, **kw), language, kind, printed, right, page_head)

    def test_thai_abstract_line_of_a_thai_english_book(self):
        self.check_case(lambda **kw: english_book("thai_english", **kw), "thai_english", "abstract_th",
                        "ABSTRACT (THIA)", "ABSTRACT (THAI)", None)

    def test_thai_books(self):
        for kind, printed, right, page_head in TH_TOC_CASES:
            with self.subTest(printed=printed):
                self.check_case(thai_book, "thai", kind, printed, right, page_head)

    def test_two_abstract_lines_are_not_swapped(self):
        result = run_book(english_book("thai_english", toc={"abstract_en": "ABSTRACT (ENGLSH)",
                                                             "abstract_th": "ABSTRACT (THIA)"}), "thai_english")
        self.assertEqual(sorted([("ABSTRACT (ENGLSH)", "ABSTRACT (ENGLISH)"), ("ABSTRACT (THIA)", "ABSTRACT (THAI)")]),
                         sorted(toc_spelling(result)))
        self.assertEqual([], [t for t in reds(result) if "แต่ไม่ปรากฏในสารบัญ" in t])

    def test_misspelt_in_both_places_gives_two_items(self):
        """เล่มจริงที่เจ้าของพบ: สารบัญกับหน้าจริงพิมพ์ "บรรณานุกรรม" ทั้งคู่ — แก้สองที่ จึงสองข้อ ไม่มีแดง"""
        result = run_book(thai_book(toc={"references": "บรรณานุกรรม"}, page={"references": "บรรณานุกรรม"}), "thai")
        self.assertEqual([("บรรณานุกรรม", "บรรณานุกรม")], toc_spelling(result))
        self.assertEqual(1, len(items(result, NEAR)))
        self.assertEqual([], reds(result))

    def test_really_missing_stays_red(self):
        for make, language, kind in ((english_book, "international", "references"), (english_book, "international", "ack"),
                                     (thai_book, "thai", "references"), (thai_book, "thai", "biography")):
            with self.subTest(language=language, kind=kind):
                result = run_book(make(toc={kind: None}), language)
                self.assertEqual([], toc_spelling(result))
                self.assertEqual(1, len([t for t in reds(result) if "แต่ไม่ปรากฏในสารบัญ" in t]))

    def test_numbered_sub_heading_is_not_taken_for_a_section(self):
        """บรรทัดหัวข้อย่อยมีเลขข้อ ("2.1 PREFERENCES") ไม่ใช่หัวข้อรายการอ้างอิงที่สะกดผิด"""
        pages = english_book(toc={"references": None})
        pages = [p.replace("CHAPTER 2 METHODS 3", "CHAPTER 2 METHODS 3\n2.1 PREFERENCES 4") for p in pages]
        result = run_book(pages, "international")
        self.assertEqual([], toc_spelling(result))
        self.assertEqual(1, len([t for t in reds(result) if "แต่ไม่ปรากฏในสารบัญ" in t]))

    def test_other_reference_name_keeps_its_rule(self):
        for printed in ("เอกสารอ้างอิง",):
            with self.subTest(printed):
                result = run_book(thai_book(toc={"references": printed}, page={"references": printed}), "thai")
                self.assertEqual([], toc_spelling(result))


# (หัวข้อในสารบัญ, หัวข้อหน้าที่สะกดผิด, หัวข้อตาม template)
EN_LIST_NEAR = (("LIST OF TABLES", "LISTS OF TABLES", "LIST OF TABLES"),
                ("LIST OF FIGURES", "LISTS OF FIGURES", "LIST OF FIGURES"),
                ("LIST OF TABLES", "LIST OF TABEL", "LIST OF TABLES"),
                ("LIST OF FIGURES", "LIST OF FIGURS", "LIST OF FIGURES"),
                ("LIST OF TABLES", "LIST TABLES", "LIST OF TABLES"),
                ("LIST OF ABBREVIATIONS", "LIST OF ABBREVATIONS", "LIST OF ABBREVIATIONS"))
EN_LIST_OTHER = ("LIST OF PUBLICATIONS", "LIST OF EQUATIONS", "LIST OF APPENDICES", "LIST OF SYMBOLS",
                 "LIST OF CHARTS", "LIST OF SCHEMES")
ROW = {"LIST OF TABLES": "Table 1.1 A made-up table of garden plants 2",
       "LIST OF FIGURES": "Figure 1.1 A made-up garden plan 2",
       "LIST OF ABBREVIATIONS": "MU Made-up University"}


class Update271ListPages(unittest.TestCase):
    def test_english_near_list_headings(self):
        for language in ("international", "thai_english"):
            for toc_line, printed, canonical in EN_LIST_NEAR:
                with self.subTest(language=language, printed=printed):
                    lists = ((toc_line, printed, ROW[canonical]),)
                    result = run_book(english_book(language, lists=lists), language)
                    found = page_spelling(result)
                    self.assertEqual([(printed, canonical)], [(p, c) for _loc, p, c in found])
                    self.assertEqual("หน้า vi" if language == "international" else "หน้า vii", found[0][0])
                    self.assertEqual([], [t for t in reds(result) if "แต่ไม่พบส่วนดังกล่าวในเล่ม" in t])
                    self.assertTrue(all(i["zone"] == "ORANGE" for i in items(result, SPELL)))
                    good = run_book(english_book(language, lists=((toc_line, canonical, ROW[canonical]),)), language)
                    drop = {(SPELL, str(i["found"])) for i in items(result, SPELL)}
                    self.assertEqual(comparable(good), comparable(result, drop=drop))

    def test_thai_near_list_heading(self):
        lists = (("สารบัญตาราง", "สารบัญตารา", TH_LISTS[0][2]),)
        result = run_book(thai_book(lists=lists), "thai")
        self.assertEqual([("หน้า ช", "สารบัญตารา", "สารบัญตาราง")], page_spelling(result))
        self.assertEqual([], [t for t in reds(result) if "แต่ไม่พบส่วนดังกล่าวในเล่ม" in t])

    def test_both_lists_misspelt_are_not_swapped(self):
        lists = (("LIST OF TABLES", "LISTS OF TABLES", ROW["LIST OF TABLES"]),
                 ("LIST OF FIGURES", "LISTS OF FIGURES", ROW["LIST OF FIGURES"]))
        result = run_book(english_book(lists=lists), "international")
        self.assertEqual([("หน้า vi", "LISTS OF TABLES", "LIST OF TABLES"), ("หน้า vii", "LISTS OF FIGURES", "LIST OF FIGURES")],
                         sorted(page_spelling(result)))
        self.assertEqual([], [t for t in reds(result) if "แต่ไม่พบส่วนดังกล่าวในเล่ม" in t])

    def test_other_list_names_stay_red(self):
        for printed in EN_LIST_OTHER:
            with self.subTest(printed):
                result = run_book(english_book(lists=(("LIST OF TABLES", printed, ROW["LIST OF TABLES"]),)), "international")
                self.assertEqual([], page_spelling(result))
                self.assertEqual(1, len([t for t in reds(result) if "แต่ไม่พบส่วนดังกล่าวในเล่ม" in t]))
        result = run_book(thai_book(lists=(("สารบัญภาพ", "สารบัญแผนภาพ", TH_LISTS[1][2]),)), "thai")
        self.assertEqual([], page_spelling(result))
        self.assertEqual(1, len([t for t in reds(result) if "แต่ไม่พบส่วนดังกล่าวในเล่ม" in t]))

    def test_another_real_list_word_in_both_places_gives_no_item(self):
        result = run_book(thai_book(lists=(("สารบัญแผนภาพ", "สารบัญแผนภาพ", TH_LISTS[1][2]),)), "thai")
        self.assertEqual([], [i for i in items(result) if "แผนภาพ" in str(i["found"])])

    def test_same_misspelling_in_contents_and_page(self):
        """"LISTS OF TABLES" ทั้งในสารบัญและหน้า — สองที่ สองข้อส้ม ไม่มีแดง"""
        result = run_book(english_book(lists=(("LISTS OF TABLES", "LISTS OF TABLES", ROW["LIST OF TABLES"]),)),
                          "international")
        self.assertEqual([("หน้า vi", "LISTS OF TABLES", "LIST OF TABLES")], page_spelling(result))
        self.assertEqual([("LISTS OF TABLES", "LIST OF TABLES")], toc_spelling(result))
        self.assertEqual([], reds(result))

    def test_page_not_named_in_contents_is_left_alone(self):
        result = run_book(english_book(lists=((None, "LISTS OF TABLES", ROW["LIST OF TABLES"]),)), "international")
        self.assertEqual([], page_spelling(result))


class Update271SummaryAndCatalog(unittest.TestCase):
    def test_summary_in_both_languages(self):
        result = run_book(english_book(toc={"references": "REFERENCS"},
                                       lists=(("LIST OF TABLES", "LISTS OF TABLES", ROW["LIST OF TABLES"]),)),
                          "international")
        orange = items(result, SPELL)
        self.assertEqual(2, len(orange))
        text = checker_module.plain_summary(result, failed=[(i["rule_id"], i["location"]) for i in orange])
        if 'REFERENCS' not in text:     # ส้มเข้าข้อความถึงนักศึกษาเมื่อเจ้าหน้าที่ยืนยัน — รูปแบบตัวเลือกต่างกันตามรุ่น ดูจากข้อเอง
            text = "\n".join(f"{i['location']}\n{i['found']}\n{i['expected']}" for i in orange)
        # ข้อความถึงนักศึกษาของกฎนี้ใช้ "ต้องแก้เป็น …" จากคำในเครื่องหมายคำพูด (_corrected_value พฤติกรรมเดิม)
        for needle in ('สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "REFERENCS"', 'ต้องแก้เป็น "REFERENCES"',
                       'หัวข้อหน้านี้เขียนว่า "LISTS OF TABLES"', 'หัวข้อหน้านี้ต้องเป็น "LIST OF TABLES" ตาม template'):
            self.assertIn(needle, text)
        for line in text.split("\n"):
            if any(w in line for w in ("สะกด", "หัวข้อหน้านี้", "ต้องแก้เป็น", "ให้แก้")):
                en = i18n.tr_en(line, TR_PAIRS)
                self.assertIsNone(re.search(r"[ก-๙]", en), (line, en))

    def test_rules_page_row_and_own_function(self):
        import rules_page
        rows = [m for m in rules_page.extract() if m["case"].startswith(f"{SPELL}#_report_toc_section_spelling")]
        self.assertEqual(1, len(rows))
        self.assertEqual(["ORANGE"], rows[0]["zones"])
        self.assertIn("rep.add(", inspect.getsource(checker_module._report_toc_section_spelling))
        self.assertNotIn("_report_toc_section_spelling(rep", inspect.getsource(checker_module._report_toc_section_spelling)[200:])


# ---------- 3) เลขหน้าที่อ่านผิดเป็นปี (เจ้าของ 28 ธ.ค. 2569 "ทำไมถึงอ่านได้เลขหน้า 2027 ซึ่งมันไม่มีนะ") ----------
def _glyph_pdf(rows, width=595, height=842):
    """PDF แผ่นเดียว วางอักษรทีละตัวตามพิกัดที่กำหนด — rows = [(x, y_from_top, text)] (Helvetica 12 จุด)"""
    ops = []
    for x, y, text in rows:
        esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"BT /F1 12 Tf 1 0 0 1 {x} {height - y} Tm ({esc}) Tj ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
               f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Resources "
               f"<< /Font << /F1 3 0 R >> >> /Contents 4 0 R >>".encode()]
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    pdf.extend("".join(f"{o:010d} 00000 n \n" for o in offsets).encode())
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


DIGIT = 6.672        # ความกว้างตัวเลข Helvetica 12 จุด
BODY_ROWS = [(72, 120, "A made-up line of ordinary body text about quiet gardens."),
             (72, 140, "Another made-up line of body text.")]


def read_glyph_page(rows, width=595, height=842):
    import pdfplumber
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.pdf"
        path.write_bytes(_glyph_pdf(rows, width, height))
        with pdfplumber.open(str(path)) as pdf:
            page = pdf.pages[0]
            text = checker_module._page_text(page)
            words = [w["text"] for w in checker_module.page_words(page) if w["top"] < 60]
            header = checker_module.header_tokens(page)
    return text, words, header


def overlaid_header(x=506.48, digits="124", space_at=0.24):
    """เลขหน้าที่ตัวเลขชิดกัน และ glyph ช่องว่างเริ่มในตัวเลขแรก (แบบเล่มจริง: ช่องว่าง x0 506.72 บน "1" 506.48–512.48)"""
    rows = [(round(x + k * DIGIT, 3), 40, ch) for k, ch in enumerate(digits)]
    return rows + [(round(x + space_at, 3), 40, " ")]


class Update271OverlaidSpace(unittest.TestCase):
    def test_space_drawn_over_touching_digits_is_not_a_gap(self):
        for width, height in ((595, 842), (842, 595)):          # หน้าตั้ง และหน้าแนวนอน
            with self.subTest(width=width):
                text, words, header = read_glyph_page(overlaid_header(x=width - 90) + BODY_ROWS, width, height)
                self.assertEqual("124", text.split("\n")[0])
                self.assertEqual("124", checker_module._extract_page_label(text))
                self.assertEqual(["124"], words)
                self.assertEqual(["124"], header)

    def test_roman_and_thai_style_labels_are_untouched(self):
        rows = [(506.48, 40, "i"), (509.0, 40, "v")] + BODY_ROWS        # ตัวอักษร ไม่ใช่ตัวเลข — ไม่แตะ
        text, _words, _header = read_glyph_page(rows)
        self.assertEqual(checker_module._overlaid_digit_spaces([]), [])
        self.assertIn(text.split("\n")[0], ("iv", "i v"))

    def test_real_gap_between_two_numbers_stays(self):
        rows = [(480, 40, "12"), (480 + 2 * DIGIT, 40, " "), (520, 40, "34")] + BODY_ROWS
        text, words, _header = read_glyph_page(rows)
        self.assertEqual("12 34", text.split("\n")[0])
        self.assertEqual("", checker_module._extract_page_label(text))
        self.assertEqual(["12", "34"], words)

    def test_space_after_the_digit_is_a_real_space(self):
        """ช่องว่างเริ่มที่ขอบขวาของตัวเลขพอดี (ไม่ได้ซ้อนบนตัวเลข) = ช่องว่างจริง ไม่รวม"""
        rows = [(500, 40, "1"), (500 + DIGIT, 40, " "), (500 + DIGIT + 3.336, 40, "24")] + BODY_ROWS
        _text, words, _header = read_glyph_page(rows)
        self.assertEqual(["1", "24"], words)

    def test_line_with_letters_is_left_alone(self):
        rows = [(400, 40, "Page"), (506.48, 40, "1"), (506.72, 40, " "), (506.48 + DIGIT, 40, "24")] + BODY_ROWS
        text, _words, _header = read_glyph_page(rows)
        self.assertEqual("Page 1 24", text.split("\n")[0])


def _word(text, top, x0=520.0, height=12.0):
    return {"text": text, "x0": x0, "x1": x0 + 6.0 * len(text), "top": float(top), "bottom": float(top) + height,
            "upright": True}


class Update271LastLineLabel(unittest.TestCase):
    def test_label_position(self):
        mid = checker_module.label_word_mid_page
        body = [_word("Made-up", 100, 72), _word("text", 700, 72)]
        self.assertTrue(mid(body + [_word("2027.", 547, 72)], 595, 842, "2027"))
        self.assertTrue(mid(body + [_word("57", 400, 72)], 595, 842, "57"))
        self.assertTrue(mid(body + [_word("iv", 400, 72)], 595, 842, "iv"))
        self.assertFalse(mid(body + [_word("57", 800)], 595, 842, "57"))               # ขอบล่างจริง
        self.assertFalse(mid(body + [_word("57", 40)], 595, 842, "57"))                # ขอบบน
        self.assertFalse(mid(body + [_word("ก", 800)], 595, 842, "ก"))
        self.assertFalse(mid(body + [_word("57", 300)], 842, 595, "57"))               # หน้าแนวนอน ไม่ตัดสิน
        self.assertFalse(mid(body, 595, 842, "57"))                                     # ไม่เห็นคำ = ไม่ตัดสิน

    def test_unlikely_last_line_labels_are_dropped(self):
        pages = ["Made-up text\n2027.", "Made-up text\n57", "57\nMade-up text", "Made-up text\n2027",
                 "Made-up text\n12", "Made-up text\nv"]
        labels = {i: checker_module._extract_page_label(text) for i, text in enumerate(pages)}
        self.assertEqual({0: "2027", 1: "57", 2: "57", 3: "2027", 4: "12", 5: "v"}, labels)
        checker_module.drop_unlikely_last_line_labels(labels, pages, mid_page={0, 1, 2}, sheet_count=136)
        # 0 กลางหน้า · 1 กลางหน้า · 2 อ่านจากบรรทัดแรก (ไม่แตะ) · 3 ขอบล่างแต่เกินจำนวนแผ่น · 4, 5 ขอบล่าง
        self.assertEqual({2: "57", 4: "12", 5: "v"}, labels)

    def test_numbering_that_does_not_start_at_one(self):
        pages = [f"Made-up text\n{n}" for n in range(41, 45)]
        labels = {i: checker_module._extract_page_label(text) for i, text in enumerate(pages)}
        checker_module.drop_unlikely_last_line_labels(labels, pages, mid_page=set(), sheet_count=len(pages) + 40)
        self.assertEqual({0: "41", 1: "42", 2: "43", 3: "44"}, labels)


def _bottom_numbered(pages):
    """เล่มเดิมที่ย้ายเลขหน้าจากบรรทัดแรกไปบรรทัดสุดท้าย (เลขหน้าพิมพ์ด้านล่าง)"""
    out = []
    for text in pages:
        rows = text.split("\n")
        if checker_module._extract_page_label(text) and len(rows) > 2 and rows[0] == checker_module._extract_page_label(text):
            rows = rows[1:] + [rows[0]]
        out.append("\n".join(rows))
    return out


def run_with_words(texts, program_language, words_of):
    """run_book ที่กำหนดคำของแต่ละแผ่นเอง (ตำแหน่งเลขหน้า) — words_of(ดัชนี, ข้อความ) → [word]"""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]), \
                mock.patch.object(checker_module, "page_words",
                                  side_effect=lambda page, **kw: words_of(page.page_number - 1, texts[page.page_number - 1])):
            return checker_module.run_check(str(path), {"program_language": program_language}, "free",
                                            skip_identity_check=True)


class Update271BookLevel(unittest.TestCase):
    def test_number_at_the_bottom_is_still_read(self):
        """เลขหน้าที่พิมพ์ด้านล่างจริง: อ่านได้เหมือนเดิม และยังแดงตำแหน่งเลขหน้า (2.4)"""
        texts = _bottom_numbered(english_book())

        def words(i, text):
            label = checker_module._extract_page_label(text)
            return [_word("Made-up", 100, 72)] + ([_word(label, 800)] if label else [])

        result = run_with_words(texts, "international", words)
        self.assertTrue([i for i in items(result, "PAGE.NUMBER_POSITION") if i["zone"] == "RED"])
        self.assertEqual([], [i for i in items(result) if "หน้าไม่ระบุเลข" in i["location"]])

    def test_year_on_the_last_line_mid_page_is_not_a_page_number(self):
        """หน้าที่อ่านเลขหัวกระดาษไม่ได้ (แบบ "1 24") และเนื้อความจบด้วย "2027." กลางหน้า — v2.7 ได้เหลืองสองข้อและ
        "เลขหน้าสุดท้ายที่ระบบอ่านได้คือ 2027" · ตอนนี้ไม่มีเลข 2027 เลย และผลเท่ากับหน้าเดียวกันที่ไม่มีบรรทัดปี"""
        unread = english_book()
        unread[-1] = "\n".join(unread[-1].split("\n")[1:])
        texts = list(unread)
        texts[-1] = texts[-1] + "\nThe made-up author plans to publish the garden study in\n2027."

        def words(i, text):
            label = checker_module._extract_page_label(text)
            return [_word("Made-up", 100, 72)] + ([_word(label, 40)] if label and label != "2027" else []) + \
                ([_word("2027.", 547, 72)] if text.endswith("2027.") else [])

        result = run_with_words(texts, "international", words)
        self.assertEqual([], [i for i in items(result) if "2027" in i["location"] or "2027" in str(i["found"])])
        base = list(unread)
        base[-1] = base[-1] + "\nThe made-up author plans to publish the garden study in"
        self.assertEqual(comparable(run_with_words(base, "international", words)), comparable(result))


# ---------- 4) ชื่อหัวข้อยาวในสารบัญที่เลขหน้าอยู่บรรทัดต่อ (เจ้าของ 28 ธ.ค. 2569 เล่มจริง "APPENDIX A: …" / "… 154") ----------
def no_page_items(result):
    return [i for i in items(result, "FRONT.TOC_PAGE_REF") if "ไม่มีเลขหน้า" in str(i["found"])]


def edit_toc(texts, old, new):
    at = next(i for i, text in enumerate(texts) if "\nTABLE OF CONTENTS\n" in text)
    assert old in texts[at], old
    texts[at] = texts[at].replace(old, new)
    return texts


class Update271WrappedTocEntry(unittest.TestCase):
    LONG = "APPENDIX A: MADE-UP GARDEN SURVEY FORMS AND FIELD NOTES"

    def test_page_number_on_the_continuation_line(self):
        for language in ("international", "thai_english"):
            with self.subTest(language=language):
                wrapped = run_book(english_book(language, toc={"appendix": "APPENDIX A: MADE-UP GARDEN SURVEY FORMS AND\nFIELD NOTES"}), language)
                three = run_book(english_book(language, toc={"appendix": "APPENDIX A: MADE-UP GARDEN\nSURVEY FORMS AND\nFIELD NOTES"}), language)
                good = run_book(english_book(language, toc={"appendix": self.LONG}), language)
                self.assertEqual([], no_page_items(good))
                self.assertEqual(comparable(good), comparable(wrapped))
                self.assertEqual(comparable(good), comparable(three))

    def test_no_number_on_any_line_is_still_reported(self):
        for following in ("BIOGRAPHY 7", "BIOGRAPY 7"):            # ส่วนถัดไป · ส่วนถัดไปที่สะกดผิด
            with self.subTest(following=following):
                texts = edit_toc(english_book(), "APPENDIX 6\nBIOGRAPHY 7", f"{self.LONG}\n{following}")
                self.assertEqual(1, len(no_page_items(run_book(texts, "international"))))
        texts = edit_toc(english_book(), "REFERENCES 5\nAPPENDIX 6", "REFERENCES\nAPPENDIX 6")
        self.assertEqual(1, len(no_page_items(run_book(texts, "international"))))

    def test_number_is_never_borrowed_from_the_next_entry(self):
        label = checker_module.toc_entry_page_label
        cases = [
            [(5, "APPENDIX A: MADE-UP FORMS"), (5, "1.1 MADE-UP GARDEN FORMS 6")],     # หัวข้อย่อยมีเลขข้อ
            [(5, "APPENDIX A: MADE-UP FORMS"), (5, "CHAPTER 3 MADE-UP RESULTS 6")],    # บท
            [(5, "APPENDIX A: MADE-UP FORMS"), (5, "APPENDIX B: MADE-UP NOTES 9")],    # ภาคผนวกชุดถัดไป
            [(5, "APPENDIX A: MADE-UP FORMS"), (5, "BIBLIOGRAPY 9")],                  # ส่วนอื่นที่สะกดผิด
            [(5, "APPENDIX A: MADE-UP FORMS"), (5, "LIST OF TABLES ix")],
            [(5, "APPENDIX A: MADE-UP FORMS AND"), (6, "FIELD NOTES 6")],              # คนละหน้าสารบัญ
            [(5, "APPENDIX A: MADE-UP"), (5, "GARDEN"), (5, "SURVEY"), (5, "FORMS 6")],  # เกิน 2 บรรทัดต่อ
        ]
        for lines in cases:
            with self.subTest(lines=lines):
                self.assertEqual("", label(lines, 0))
        self.assertEqual("6", label([(5, "APPENDIX A: MADE-UP FORMS AND"), (5, "FIELD NOTES 6")], 0))
        self.assertEqual("6", label([(5, "APPENDIX A: MADE-UP FORMS 6"), (5, "FIELD NOTES 9")], 0))   # บรรทัดแรกมีเลขแล้ว
        self.assertEqual("ix", label([(5, "ACKNOWLEDGEMENTS"), (5, "AND THANKS ix")], 0))
        self.assertEqual("ฉ", label([(5, "ภาคผนวก ก แบบสอบถามสมมุติเรื่องสวน"), (5, "ที่เงียบสงบ ฉ")], 0))


if __name__ == "__main__":
    unittest.main()
