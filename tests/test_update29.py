"""อัปเดต 2.9 — หัวข้อคณะกรรมการบนหน้าลงนาม (เจ้าของ 29 ธ.ค. 2569)

1. ต่างแค่ s = เหลือง FRONT.COMMITTEE_HEADING_PLURAL ไม่เปลี่ยนจาก 2.8.2 (เจ้าของ "ต่างแค่ s บนหน้าลงนาม 1 = เหลือง")
2. เขียนชื่อชุดผิด = แดง FRONT.COMMITTEE ทั้งสองหน้า — ด้านกลับใหม่: หน้าลงนาม 1 (หน้าที่ปรึกษาจริง) ที่พิมพ์หัวข้อชุดกรรมการสอบ
3. ข้อแดงผิดชุดทุกข้อ (หน้า 1 และ 2 ไทยและอังกฤษ มีหรือไม่มี s) บอกตัวอย่างที่ถูกของทั้งสองหน้าแบบไม่มี s
   ("ผิดชุดและมี s ด้วย แดง ชุดที่ผิด และให้ ตัวอย่างที่ถูกทั้งสองหน้า (แบบไม่มี s)")
4. หน้าที่ผิดชุดและมี s = แดงข้อเดียวของหน้านั้น เหลืองไม่นับหน้านั้น · อีกหน้าที่ต่างแค่ s ยังเหลืองตามปกติ

เล่มในเทสต์เป็นข้อความสมมุติทั้งหมด (ชื่อ ชื่อเรื่อง หน่วยงาน) — แผ่น PDF เปล่า แทนข้อความแต่ละแผ่นด้วย _page_text
"""
import inspect
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import checker as checker_module
import ethesis_rules
from test_update26 import _blank_pdf
from test_update26_signature import (TYPES_EN, assert_translated, comparable, en_book, en_sig, items, run_book, th_book,
                                     th_sig)

RED_RULE, S_RULE = "FRONT.COMMITTEE", "FRONT.COMMITTEE_HEADING_PLURAL"
TYPES_TH = {"THESIS": "วิทยานิพนธ์", "THEMATIC PAPER": "สารนิพนธ์", "INDEPENDENT STUDY": "การค้นคว้าอิสระ"}


def heading_items(result):
    """ข้อแดงเรื่องหัวข้อผิดชุด (ทั้งหน้า 1 และหน้า 2)"""
    return [i for i in items(result, RED_RULE) if str(i["found"]).startswith("หัวข้อรายชื่อกรรมการเขียนว่า")]


def page_one_items(result):
    return [i for i in heading_items(result) if i["location"].startswith("หน้าลงนาม 1 ")]


def is_page_one_item(item):
    return item["rule_id"] == RED_RULE and str(item["expected"]).startswith("หน้าลงนาม 1 เป็นหน้าของคณะกรรมการที่ปรึกษา")


def th_page_one(heading, type_name="วิทยานิพนธ์", **kw):
    return th_sig("ก", "advisory", type_name, **kw).replace(f"คณะกรรมการที่ปรึกษา{type_name}", heading)


def examples(page_one, page_two):
    return f'ตัวอย่างที่ถูก\n- หน้าลงนาม 1: "{page_one}"\n- หน้าลงนาม 2: "{page_two}"'


def run_step_one(texts, approved):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "book.pdf"
        path.write_bytes(_blank_pdf(len(texts)))
        with mock.patch.object(checker_module, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
            preview = checker_module.signature_preview(str(path))
            return checker_module.signature_box_findings(str(path), approved, preview)


class Update29PluralStaysYellow(unittest.TestCase):
    """1: ต่างแค่ s = เหลือง ข้อเดียวต่อเล่ม เหมือน 2.8.2 ทุกอย่าง (ชุด test_update26_signature คุมรายละเอียด)"""

    def test_the_plural_item_is_still_yellow_with_the_old_words(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Advisory Committees"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Examination Committees")))
        [item] = items(result, S_RULE)
        self.assertEqual(("YELLOW", "หน้าลงนาม 1 และ 2 (หน้า i, ii)"), (item["zone"], item["location"]))
        self.assertEqual('ต้องใช้ "Committee" ไม่มี s', str(item["expected"]))
        self.assertEqual("", item.get("notice") or "")
        self.assertEqual([], heading_items(result))

    def test_the_zone_is_still_yellow_in_the_catalog(self):
        self.assertEqual("YELLOW", ethesis_rules.RULE_CATALOG[S_RULE]["failure_zone"])
        self.assertEqual("YELLOW", checker_module.COMMITTEE_HEADING_PLURAL_ZONE)
        self.assertTrue([r for r in ethesis_rules.RULE_CATALOG[S_RULE]["references"] if "อย่าแก้กลับ" in r])


class Update29AdvisoryPageExamHeading(unittest.TestCase):
    """2: หน้าลงนาม 1 ที่เป็นหน้าที่ปรึกษาจริงแต่หัวข้อพิมพ์ชุดกรรมการสอบ = แดง"""

    def test_english_page_one_with_the_examination_heading_is_red(self):
        for doc_type, (name, _cover) in TYPES_EN.items():
            for printed in (f"{name} Examination Committee", f"{name} Examination Committees"):
                with self.subTest(doc_type=doc_type, printed=printed):
                    result = run_book(en_book(sig1=en_sig("i", "advisory", name, heading=printed), doc_type=doc_type),
                                      doc_type=doc_type)
                    [item] = page_one_items(result)
                    self.assertEqual("RED", item["zone"])
                    self.assertEqual("หน้าลงนาม 1 (หน้า i)", item["location"])
                    self.assertEqual(f'หัวข้อรายชื่อกรรมการเขียนว่า "{printed}"', str(item["found"]))
                    self.assertEqual(f'หน้าลงนาม 1 เป็นหน้าของคณะกรรมการที่ปรึกษา หัวข้อต้องเป็น "{name} Advisory Committee"',
                                     str(item["expected"]))
                    self.assertEqual(f'แก้หัวข้อบนหน้านี้เป็น "{name} Advisory Committee"', str(item["fix"]))
                    self.assertEqual(examples(f"{name} Advisory Committee", f"{name} Examination Committee"),
                                     item["notice"])
                    self.assertEqual([], items(result, S_RULE))
                    assert_translated(self, item["location"], str(item["found"]), str(item["expected"]),
                                      str(item["fix"]), *item["notice"].split("\n"))

    def test_thai_page_one_with_the_examination_heading_is_red(self):
        for doc_type, name in TYPES_TH.items():
            with self.subTest(doc_type=doc_type):
                sig1 = th_page_one(f"คณะกรรมการสอบ{name}", name)
                sig2 = th_sig("ข", "exam", name)
                result = run_book(th_book(sig1=sig1, sig2=sig2), "thai", doc_type=doc_type)
                [item] = page_one_items(result)
                self.assertEqual(("RED", "หน้าลงนาม 1 (หน้า ก)"), (item["zone"], item["location"]))
                self.assertEqual(f'หัวข้อรายชื่อกรรมการเขียนว่า "คณะกรรมการสอบ{name}"', str(item["found"]))
                self.assertEqual(f'หน้าลงนาม 1 เป็นหน้าของคณะกรรมการที่ปรึกษา หัวข้อต้องเป็น "คณะกรรมการที่ปรึกษา{name}"',
                                 str(item["expected"]))
                self.assertEqual(f'แก้หัวข้อบนหน้านี้เป็น "คณะกรรมการที่ปรึกษา{name}"', str(item["fix"]))
                self.assertEqual(examples(f"คณะกรรมการที่ปรึกษา{name}", f"คณะกรรมการสอบ{name}"), item["notice"])
                assert_translated(self, item["location"], str(item["expected"]), str(item["fix"]),
                                  *item["notice"].split("\n"))

    def test_the_type_follows_the_approved_data_then_the_printed_heading(self):
        printed = checker_module.advisory_page_exam_heading(en_sig("i", "advisory", heading="Thematic paper Examination Committee"))
        self.assertEqual("Thematic paper Examination Committee", printed)
        want = checker_module._signature_headings_want
        self.assertEqual(("Thesis Advisory Committee", "Thesis Examination Committee"), want(printed, "THESIS"))
        self.assertEqual(("Thematic paper Advisory Committee", "Thematic paper Examination Committee"), want(printed, None))
        self.assertEqual(("คณะกรรมการที่ปรึกษาสารนิพนธ์", "คณะกรรมการสอบสารนิพนธ์"), want("คณะกรรมการสอบสารนิพนธ์", None))
        self.assertEqual(("Thesis Advisory Committee", "Thesis Examination Committee"),
                         want("Thesis Examination Committees", None))

    def test_the_only_difference_from_the_correct_book_is_the_one_item(self):
        exact = run_book(en_book())
        wrong = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committee")))
        self.assertEqual(comparable(exact), comparable(wrong, drop=(is_page_one_item,)))
        self.assertEqual(1, len(page_one_items(wrong)))
        exact_th = run_book(th_book(), "thai")
        wrong_th = run_book(th_book(sig1=th_page_one("คณะกรรมการสอบวิทยานิพนธ์")), "thai")
        self.assertEqual(comparable(exact_th), comparable(wrong_th, drop=(is_page_one_item,)))

    def test_correct_headings_are_not_reported(self):
        for result in (run_book(en_book()), run_book(th_book(), "thai")):
            self.assertEqual([], heading_items(result))
            self.assertEqual([], items(result, S_RULE))
        self.assertEqual("", checker_module.advisory_page_exam_heading(en_sig("i", "advisory")))
        self.assertEqual("", checker_module.advisory_page_exam_heading(th_sig("ก", "advisory")))

    def test_a_wholly_swapped_page_keeps_the_old_behaviour(self):
        """หน้ากรรมการสอบจริงอยู่ตำแหน่งหน้า 1 (ป้าย Chair / ประธานคณะกรรมการ) — ไม่ใช่กรณีนี้"""
        en_swapped, th_swapped = en_sig("i", "exam"), th_sig("ก", "exam")
        self.assertEqual("", checker_module.advisory_page_exam_heading(en_swapped))
        self.assertEqual("", checker_module.advisory_page_exam_heading(th_swapped))
        self.assertEqual([], page_one_items(run_book(en_book(sig1=en_swapped))))
        self.assertEqual([], page_one_items(run_book(th_book(sig1=th_swapped), "thai")))

    def test_a_page_with_both_role_labels_is_not_decided(self):
        both = en_sig("i", "advisory", heading="Thesis Examination Committee").replace("\nMajor Advisor\n",
                                                                                       "\nMajor Advisor\nChair\n")
        self.assertEqual("", checker_module.advisory_page_exam_heading(both))
        th_both = th_page_one("คณะกรรมการสอบวิทยานิพนธ์").replace("อาจารย์ที่ปรึกษาหลัก",
                                                                   "อาจารย์ที่ปรึกษาหลัก\nประธานคณะกรรมการ")
        self.assertEqual("", checker_module.advisory_page_exam_heading(th_both))
        self.assertEqual([], page_one_items(run_book(en_book(sig1=both))))

    def test_a_page_without_the_role_label_is_not_decided(self):
        bare = en_sig("i", "advisory", heading="Thesis Examination Committee").replace("\nMajor Advisor\n", "\n")
        self.assertEqual("", checker_module.advisory_page_exam_heading(bare))
        self.assertEqual([], page_one_items(run_book(en_book(sig1=bare))))
        th_bare = th_page_one("คณะกรรมการสอบวิทยานิพนธ์").replace("อาจารย์ที่ปรึกษาหลัก\n", "")
        self.assertEqual("", checker_module.advisory_page_exam_heading(th_bare))
        self.assertEqual([], page_one_items(run_book(th_book(sig1=th_bare), "thai")))

    def test_the_role_word_inside_a_name_or_sentence_is_not_the_label(self):
        page = en_sig("i", "advisory", heading="Thesis Examination Committee",
                      people="Mr. Made-up Author, the Major Advisor of the garden club,").replace("\nMajor Advisor\n", "\n")
        self.assertEqual("", checker_module.advisory_page_exam_heading(page))

    def test_the_programme_chair_in_the_bottom_box_is_not_an_examination_chair(self):
        for head in ("ประธานหลักสูตร", "ประธานคณะกรรมการบริหารหลักสูตร", "ประธานคณะกรรมการประจำหลักสูตร"):
            with self.subTest(head=head):
                page = th_page_one("คณะกรรมการสอบวิทยานิพนธ์").replace("ประธานหลักสูตร", head)
                self.assertEqual("คณะกรรมการสอบวิทยานิพนธ์", checker_module.advisory_page_exam_heading(page))

    def test_unreadable_pages_are_not_decided(self):
        broken_th = th_page_one("คณะกรรมการสอบวิทยานิพนธ์").replace("การศึกษาสมมุติ", "การศึกษาสมม ุติ")
        self.assertTrue(checker_module._has_read_defect(broken_th))
        self.assertEqual([], page_one_items(run_book(th_book(sig1=broken_th), "thai")))
        broken_en = en_sig("i", "advisory", heading="(cid:55)(cid:72)(cid:86)(cid:76)(cid:86) Examination Committee")
        self.assertEqual([], page_one_items(run_book(en_book(sig1=broken_en))))

    def test_signature_page_two_never_gets_the_new_item(self):
        """หัวข้อ Examination บนตำแหน่งหน้า 2 คือหัวข้อที่ถูกของหน้านั้น แม้หน้าจะมีป้าย Major Advisor"""
        page = en_sig("ii", "advisory", heading="Thesis Examination Committee")
        result = run_book(en_book(sig2=page))
        self.assertEqual([], [i for i in heading_items(result) if is_page_one_item(i)])

    def test_the_old_page_two_rule_is_unchanged(self):
        result = run_book(en_book(sig2=en_sig("ii", "exam", heading="Thesis Advisory Committee")))
        [item] = heading_items(result)
        self.assertEqual("หน้าลงนาม 2 (หน้า ii)", item["location"])
        self.assertEqual('หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "Thesis Examination Committee"',
                         str(item["expected"]))
        self.assertEqual('แก้หัวข้อบนหน้านี้เป็น "Thesis Examination Committee"', str(item["fix"]))


class Update29WrongSetAndPlural(unittest.TestCase):
    """ผิดชุดและมี s พร้อมกัน = แดงข้อเดียว ข้อส้มไม่นับหน้านั้น (ทั้งสองหน้า)"""

    def test_page_one_wrong_set_with_s(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committees"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Examination Committees")))
        [red] = heading_items(result)
        self.assertEqual("หน้าลงนาม 1 (หน้า i)", red["location"])
        self.assertEqual(examples("Thesis Advisory Committee", "Thesis Examination Committee"), red["notice"])
        [yellow] = items(result, S_RULE)   # อีกหน้าที่ต่างแค่ s ยังเหลืองตามปกติ
        self.assertEqual(("YELLOW", "หน้าลงนาม 2 (หน้า ii)"), (yellow["zone"], yellow["location"]))
        self.assertEqual('หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Examination Committees"', str(yellow["found"]))

    def test_page_two_wrong_set_with_s(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Advisory Committees"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Advisory Committees")))
        [red] = heading_items(result)
        self.assertEqual("หน้าลงนาม 2 (หน้า ii)", red["location"])
        self.assertEqual(examples("Thesis Advisory Committee", "Thesis Examination Committee"), red["notice"])
        [yellow] = items(result, S_RULE)
        self.assertEqual(("YELLOW", "หน้าลงนาม 1 (หน้า i)"), (yellow["zone"], yellow["location"]))

    def test_both_pages_wrong_set_with_s(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committees"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Advisory Committees")))
        self.assertEqual(["หน้าลงนาม 1 (หน้า i)", "หน้าลงนาม 2 (หน้า ii)"],
                         sorted(i["location"] for i in heading_items(result)))
        self.assertEqual([], items(result, S_RULE))

    def test_page_one_wrong_set_alone_leaves_no_yellow(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committees")))
        self.assertEqual(1, len(page_one_items(result)))
        self.assertEqual([], items(result, S_RULE))


class Update29CorrectExamples(unittest.TestCase):
    """3: ข้อแดงผิดชุดทุกข้อบอกตัวอย่างที่ถูกของทั้งสองหน้า แบบไม่มี s รูปแบบเดียวกันหมด"""

    def test_every_wrong_set_item_gives_both_examples(self):
        cases = []
        for doc_type, (name, _cover) in TYPES_EN.items():
            for s in ("", "s"):
                cases.append((f"EN p1 {doc_type} {s}", "international", doc_type,
                              en_book(sig1=en_sig("i", "advisory", name, heading=f"{name} Examination Committee{s}"),
                                      doc_type=doc_type), f"{name} Advisory Committee", f"{name} Examination Committee"))
                cases.append((f"EN p2 {doc_type} {s}", "international", doc_type,
                              en_book(sig2=en_sig("ii", "exam", name, heading=f"{name} Advisory Committee{s}"),
                                      doc_type=doc_type), f"{name} Advisory Committee", f"{name} Examination Committee"))
        for doc_type, name in TYPES_TH.items():
            cases.append((f"TH p1 {doc_type}", "thai", doc_type,
                          th_book(sig1=th_page_one(f"คณะกรรมการสอบ{name}", name), sig2=th_sig("ข", "exam", name)),
                          f"คณะกรรมการที่ปรึกษา{name}", f"คณะกรรมการสอบ{name}"))
            cases.append((f"TH p2 {doc_type}", "thai", doc_type,
                          th_book(sig1=th_sig("ก", "advisory", name),
                                  sig2=th_sig("ข", "exam", name).replace(f"คณะกรรมการสอบ{name}",
                                                                        f"คณะกรรมการที่ปรึกษา{name}")),
                          f"คณะกรรมการที่ปรึกษา{name}", f"คณะกรรมการสอบ{name}"))
        for label, language, doc_type, texts, one, two in cases:
            with self.subTest(label):
                [item] = heading_items(run_book(texts, language, doc_type=doc_type))
                self.assertEqual("RED", item["zone"])
                self.assertEqual(examples(one, two), item["notice"])
                self.assertNotIn("Committees", item["notice"])
                self.assertIn('หัวข้อต้องเป็น "', str(item["expected"]))   # บรรทัด "ต้องเป็น" แบบเดิม

    def test_the_type_name_follows_the_approved_data(self):
        result = run_book(en_book(sig2=en_sig("ii", "exam", "Thematic paper", heading="Thematic paper Advisory Committees")),
                          doc_type="THESIS")
        [item] = heading_items(result)
        self.assertEqual(examples("Thesis Advisory Committee", "Thesis Examination Committee"), item["notice"])

    def test_the_student_summary_matches_the_owner_layout(self):
        name = "Thematic paper"
        result = run_book(en_book(sig1=en_sig("i", "advisory", name), sig2=en_sig("ii", "exam", name,
                                                                                  heading=f"{name} Advisory Committees"),
                                  doc_type="THEMATIC PAPER"), doc_type="THEMATIC PAPER")
        text = checker_module.plain_summary(result)
        self.assertIn('หน้าลงนาม 2 (หน้า ii)\n'
                      '   หัวข้อรายชื่อกรรมการเขียนว่า "Thematic paper Advisory Committees"\n'
                      '   ต้องแก้เป็น "Thematic paper Examination Committee"\n'
                      '   ตัวอย่างที่ถูก\n'
                      '   - หน้าลงนาม 1: "Thematic paper Advisory Committee"\n'
                      '   - หน้าลงนาม 2: "Thematic paper Examination Committee"\n', text + "\n")
        for line in text.split("\n"):
            assert_translated(self, line)
        details = checker_module.sheet_row(result)["details"]          # ช่องรายละเอียดในชีท
        self.assertIn('   ตัวอย่างที่ถูก\n   - หน้าลงนาม 1: "Thematic paper Advisory Committee"\n'
                      '   - หน้าลงนาม 2: "Thematic paper Examination Committee"', details)
        self.assertEqual(len(re.findall(r"(?m)^\d+\. ", text)), len(re.findall(r"(?m)^\d+\. ", details)))

    def test_both_pages_wrong_make_two_items_that_each_read_alone(self):
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committee"),
                                  sig2=en_sig("ii", "exam", heading="Thesis Advisory Committee")))
        found = sorted(heading_items(result), key=lambda i: i["location"])
        self.assertEqual(["หน้าลงนาม 1 (หน้า i)", "หน้าลงนาม 2 (หน้า ii)"], [i["location"] for i in found])
        for item in found:
            self.assertEqual(examples("Thesis Advisory Committee", "Thesis Examination Committee"), item["notice"])
        text = checker_module.plain_summary(result)
        self.assertEqual(2, text.count("   ตัวอย่างที่ถูก\n"))
        self.assertEqual(2, len(re.findall(r"(?m)^\d+\. หน้าลงนาม [12] \(หน้า ii?\)$", text)))

    def test_other_items_with_a_notice_keep_it(self):
        self.assertFalse(checker_module.committee_heading_examples("ก", "ข").startswith("ต้องดำเนินการ"))
        self.assertNotIn("ตัวอย่างที่ถูก", checker_module.FACULTY_HEAD_CHECK_NOTICE)

    def test_the_report_card_labels_the_examples(self):
        os.environ.setdefault("APP_PASSWORD", "test-password")
        from fastapi.testclient import TestClient
        import main
        result = run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committee")))
        client = TestClient(main.app)
        client.post("/login", data={"password": os.environ["APP_PASSWORD"]})
        with main.JOBS_LOCK:
            main.JOBS["u29"] = {"stage": "เสร็จ", "done": True, "error": None, "report": result,
                                "pdf_name": "book.pdf", "approved": {}, "ts": time.time()}
        try:
            html = client.get("/result/u29").text
        finally:
            with main.JOBS_LOCK:
                main.JOBS.pop("u29", None)
        label = '<div class="notice"><strong data-th="ตัวอย่างที่ถูก:" data-en="Correct examples:">ตัวอย่างที่ถูก:</strong>'
        self.assertEqual(1, html.count(label))
        notice = html[html.index(label):]
        notice = notice[:notice.index("</div></div>") + 12]
        self.assertNotIn("ต้องดำเนินการเพิ่มเติม", notice)
        self.assertIn('<div class="tr-dyn">- หน้าลงนาม 1: &#34;Thesis Advisory Committee&#34;</div>', notice)
        self.assertIn('<div class="tr-dyn">- หน้าลงนาม 2: &#34;Thesis Examination Committee&#34;</div>', notice)
        self.assertNotIn('<div class="tr-dyn">ตัวอย่างที่ถูก</div>', notice)


class Update29StepOneAndCatalog(unittest.TestCase):
    def test_step_one_shows_the_item_under_the_advisory_box(self):
        texts = en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committee"))
        found = run_step_one(texts, {"doc_type": "THESIS"})
        self.assertIn({"zone": "red", "found": 'หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Examination Committee"'},
                      found.get("advisory", []))
        self.assertFalse([f for f in found.get("exam", []) if "Committee" in f["found"]])
        thai = run_step_one(th_book(sig1=th_page_one("คณะกรรมการสอบวิทยานิพนธ์")), {"doc_type": "THESIS"})
        self.assertIn({"zone": "red", "found": 'หัวข้อรายชื่อกรรมการเขียนว่า "คณะกรรมการสอบวิทยานิพนธ์"'},
                      thai.get("advisory", []))

    def test_the_student_summary_reads_in_both_languages(self):
        text = checker_module.plain_summary(run_book(en_book(sig1=en_sig("i", "advisory", heading="Thesis Examination Committee"))))
        self.assertIn('หน้าลงนาม 1 (หน้า i)\n   หัวข้อรายชื่อกรรมการเขียนว่า "Thesis Examination Committee"\n'
                      '   ต้องแก้เป็น "Thesis Advisory Committee"\n   ตัวอย่างที่ถูก', text)
        for line in text.split("\n"):
            assert_translated(self, line)

    def test_catalog_references(self):
        refs = ethesis_rules.RULE_CATALOG[RED_RULE]["references"]
        self.assertTrue([r for r in refs if "29 ธ.ค. 2569" in r and "2.9" in r and "หน้าลงนาม 1" in r])

    def test_rules_page_row(self):
        import rules_page
        rows = [m for m in rules_page.extract() if m["case"].startswith(f"{RED_RULE}#_report_advisory_page_exam_heading")]
        self.assertEqual(1, len(rows))
        self.assertEqual("หน้าลงนาม", rows[0]["section"])

    def test_the_new_report_call_lives_in_its_own_function(self):
        self.assertIn('"FRONT.COMMITTEE"', inspect.getsource(checker_module._report_advisory_page_exam_heading))
        self.assertNotIn("_report_advisory_page_exam_heading", inspect.getsource(checker_module.run_check))
        self.assertIn("_report_advisory_page_exam_heading",
                      inspect.getsource(checker_module._report_exam_page_advisory_heading))


if __name__ == "__main__":
    unittest.main()
