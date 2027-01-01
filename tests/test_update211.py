# -*- coding: utf-8 -*-
"""อัปเดต 2.11 (เจ้าของ 30 ธ.ค. 2569) — ข้อมูลสมมติทั้งหมด ไม่มีชื่อ/รหัส/ชื่อเรื่องจากเล่มจริง

1–5  ชื่อปริญญาขาด "(" หรือ ")" = แดง FORM.APPROVED_MATCH หน้าละข้อ (หน้าปก หน้าลงนาม 1–2 บทคัดย่อไทย/อังกฤษ) — BUG-004
6    คุณวุฒิใต้ชื่ออาจารย์บนหน้าลงนามขาดวงเล็บ = ส้ม FRONT.COMMITTEE หน้าละข้อ รวมทุกคนบนหน้า — BUG-005
7    ปุ่มเปิดคู่มือ /manual (เจ้าหน้าที่) /manual/admin (ผู้ดูแลระบบ) — ต้องล็อกอิน · CSP เฉพาะสองหน้านี้ · แท็บใหม่
"""
import inspect
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("MAX_UPLOAD_MB", "1")

from fastapi.testclient import TestClient

import checker
import main
import release_check
from tools import check_i18n

CODE = Path(__file__).resolve().parents[1]
NL = "\n"
_BLOCK, PAIRS = check_i18n.load_tr()


def english(text):
    """คำแปลของรายงาน — ต้องไม่มีคำไทยหลุด (ค่าในเครื่องหมายคำพูดคงเป็นไทยได้)"""
    out = check_i18n.tr_en(text, PAIRS)
    return out, check_i18n.translation_problems(text, out)


# ---------------------------------------------------------------------------------------------------------------
# 1–5 ชื่อปริญญาขาดวงเล็บ
# ---------------------------------------------------------------------------------------------------------------
DEGREE = "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง)"
DEGREE_EN = "Master of Science (Example Biology)"
SIG_HEAD = "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"


def cover(*degree_lines):
    return NL.join(["ชื่อเรื่องสมมติเพื่อการทดสอบระบบ", "สมชาย ทดสอบดี",
                    "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", *degree_lines,
                    "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล", "พ.ศ. 2569"])


def sig_page(*degree_lines, chair_box=""):
    return NL.join(["วิทยานิพนธ์", "เรื่อง", "ชื่อเรื่องสมมติเพื่อการทดสอบระบบ", SIG_HEAD, *degree_lines,
                    "วันที่ 1 ตุลาคม 2569", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์", "……………………… ………………………",
                    "สมชาย ทดสอบดี, รองศาสตราจารย์ มานะ ตัวอย่าง,", "ผู้วิจัย ปร.ด. (ตัวอย่างศาสตร์)",
                    "……………………… ………………………", "ศาสตราจารย์ วีระ สมมติชัย, ผู้ช่วยศาสตราจารย์ อรุณ ทดสอบสุข,",
                    "ปร.ด. (ตัวอย่างศึกษา) Ph.D. (Example Studies)", "คณบดี ประธานหลักสูตร",
                    "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล " + chair_box])


class MissingDegreeBracketsAreFound(unittest.TestCase):
    def test_missing_closing_bracket(self):
        printed, points = checker.degree_missing_brackets(cover("ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"), DEGREE)
        self.assertEqual(printed, "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง")
        self.assertEqual(points, [(")", "การจัดการตัวอย่าง")])

    def test_missing_opening_bracket(self):
        _printed, points = checker.degree_missing_brackets(cover("ศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง)"), DEGREE)
        self.assertEqual(points, [("(", "การจัดการตัวอย่าง")])

    def test_missing_both_brackets(self):
        _printed, points = checker.degree_missing_brackets(cover("ศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง"), DEGREE)
        self.assertEqual(points, [("(", "การจัดการตัวอย่าง"), (")", "การจัดการตัวอย่าง")])

    def test_signature_page_and_english_degree(self):
        printed, points = checker.degree_missing_brackets(
            sig_page("ปริญญาศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"), DEGREE)
        self.assertEqual((printed, points), ("ปริญญาศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง",
                                             [(")", "การจัดการตัวอย่าง")]))
        page = NL.join(["A Made-up Title for Testing", "in partial fulfillment of the requirements for the degree of",
                        "Master of Science (Example Biology", "on October 1, 2026"])
        printed, points = checker.degree_missing_brackets(page, DEGREE_EN)
        self.assertEqual((printed, points), ("Master of Science (Example Biology", [(")", "Biology")]))

    def test_nested_brackets_in_the_approved_name(self):
        nested = "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง (ภาคพิเศษสมมติ))"
        _printed, points = checker.degree_missing_brackets(
            cover("ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง (ภาคพิเศษสมมติ)"), nested)
        self.assertEqual(points, [(")", "ภาคพิเศษสมมติ")])
        self.assertIsNone(checker.degree_missing_brackets(cover(nested), nested))

    def test_abstract_abbreviation(self):
        abbr = "ศศ.ม. (การจัดการตัวอย่าง)"
        page = NL.join(["ชื่อเรื่องสมมติเพื่อการทดสอบระบบ", "สมชาย ทดสอบดี 0000000 XXXX/M",
                        "ศศ.ม. (การจัดการตัวอย่าง", "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: มานะ ตัวอย่าง, ปร.ด. (ตัวอย่าง)"])
        printed, points = checker.degree_missing_brackets(page, abbr, abstract=True)
        self.assertEqual((printed, points), ("ศศ.ม. (การจัดการตัวอย่าง", [(")", "การจัดการตัวอย่าง")]))


class DegreeBracketsDoNotGiveAFalseRed(unittest.TestCase):
    """ข้อ 5 — ตัดสินไม่ได้ว่าวงเล็บมีจริงไหม = คงผลเดิม (ไม่มีข้อนี้)"""

    def test_complete_line(self):
        self.assertIsNone(checker.degree_missing_brackets(cover(DEGREE), DEGREE))
        self.assertIsNone(checker.degree_missing_brackets(cover("ปริญญา" + DEGREE), DEGREE))

    def test_bracket_on_another_line(self):
        for lines in (("ศิลปศาสตรมหาบัณฑิต (การจัดการ", "ตัวอย่าง)"),
                      ("ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง", ")"),
                      ("ศิลปศาสตรมหาบัณฑิต (", "การจัดการตัวอย่าง)"),
                      ("ศิลปศาสตรมหาบัณฑิต", "(การจัดการตัวอย่าง)")):
            self.assertIsNone(checker.degree_missing_brackets(cover(*lines), DEGREE), lines)

    def test_extractor_moves_brackets_or_marks(self):
        for line in ("ศิลปศาสตรมหาบัณฑิต ( การจัดการตัวอย่าง )",
                     "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอยา่ง )",        # วรรณยุกต์สลับที่
                     "ศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง ()",        # วงเล็บอยู่ผิดที่ จำนวนครบ
                     "ศิลปศาสตรมหาบัณฑิต （การจัดการตัวอย่าง）"):       # วงเล็บเต็มความกว้าง
            self.assertIsNone(checker.degree_missing_brackets(cover(line), DEGREE), line)

    def test_approved_name_without_brackets(self):
        plain = "ศิลปศาสตรมหาบัณฑิต"
        self.assertIsNone(checker.degree_missing_brackets(cover(plain), plain))
        self.assertIsNone(checker.degree_missing_brackets(cover("Doctor of Medicine"), "Doctor of Medicine"))

    def test_programme_chair_box_without_brackets(self):
        """ช่องประธานหลักสูตรพิมพ์ชื่อปริญญาซ้ำโดยไม่มีวงเล็บตาม template — อยู่นอกโซนบรรทัดชื่อปริญญา"""
        page = sig_page("ปริญญา" + DEGREE, chair_box="ศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง")
        self.assertIsNone(checker.degree_missing_brackets(page, DEGREE))

    def test_other_letters_are_not_this_rule(self):
        """ตัวอักษรไม่ตรง = แดงชื่อปริญญาเดิม ไม่ใช่ข้อวงเล็บ"""
        self.assertIsNone(checker.degree_missing_brackets(cover("ศิลปศาสตรมหาบัณฑิต (การจัดการทดลอง"), DEGREE))


class DegreeBracketCard(unittest.TestCase):
    def _spot(self, page, thai_line=True, expected_line=None):
        rep = checker.Report()
        hit = checker._degree_brackets_spot(rep, "หน้าปก", page, DEGREE,
                                            expected_line or checker.cover_degree_line_expected(DEGREE, True), thai_line)
        return hit, rep

    def test_red_card_wording(self):
        hit, rep = self._spot(cover("ปริญญาศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"))
        self.assertTrue(hit)
        [card] = rep.zones["RED"]
        self.assertEqual(card["rule_id"], "FORM.APPROVED_MATCH")
        self.assertEqual(card["found"], 'ชื่อปริญญาขาดวงเล็บปิด ")": "ปริญญาศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"')
        self.assertEqual(card["expected"], f'ต้องเป็น "ปริญญา{DEGREE}"')
        self.assertEqual(card["fix"], 'ให้เติม ")" หลัง "การจัดการตัวอย่าง"')
        self.assertEqual(rep.zones["ORANGE"], [])
        [row] = rep.verification[0]["checks"]
        self.assertEqual(row["status"], "fail")

    def test_both_brackets_wording(self):
        _hit, rep = self._spot(cover("ปริญญาศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง"))
        [card] = rep.zones["RED"]
        self.assertTrue(card["found"].startswith('ชื่อปริญญาขาดวงเล็บ "( )": '))
        self.assertEqual(card["fix"], 'ให้เติม "(" หน้า "การจัดการตัวอย่าง"\nให้เติม ")" หลัง "การจัดการตัวอย่าง"')

    def test_missing_parinya_too_gives_red_and_orange(self):
        """ข้อ 3 — แดงวงเล็บ 1 + ส้ม "ปริญญา" 1 คนละการ์ด ไม่กลบกัน"""
        _hit, rep = self._spot(cover("ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"))
        [red] = rep.zones["RED"]
        [orange] = rep.zones["ORANGE"]
        self.assertEqual(red["rule_id"], "FORM.APPROVED_MATCH")
        self.assertEqual(orange["rule_id"], "FORM.DEGREE_PREFIX")
        self.assertEqual(orange["found"], 'บรรทัดชื่อปริญญาไม่มีคำว่า "ปริญญา" นำหน้า: "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"')

    def test_english_book_has_no_parinya_card(self):
        _hit, rep = self._spot(cover("ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"), thai_line=False, expected_line=DEGREE)
        self.assertEqual((len(rep.zones["RED"]), rep.zones["ORANGE"]), (1, []))

    def test_complete_line_gives_nothing(self):
        hit, rep = self._spot(cover("ปริญญา" + DEGREE))
        self.assertFalse(hit)
        self.assertEqual((rep.zones["RED"], rep.zones["ORANGE"], rep.verification), ([], [], []))

    def test_run_check_wiring(self):
        """หน้าปก/หน้าลงนาม: ตรวจหลังคำเกิน ก่อนกิ่งตรงเป๊ะเดิม · บทคัดย่อ: แดงวงเล็บ + เหลืองส่วนที่เหลือไม่ซ้ำวงเล็บ"""
        source = inspect.getsource(checker.run_check)
        self.assertLess(source.index("if extras:"), source.index("_degree_brackets_spot("))
        self.assertLess(source.index("_degree_brackets_spot("), source.index("_report_degree_prefix("))
        self.assertIn("degree_missing_brackets(abstract_text, abbr, abstract=True)", source)
        self.assertIn("skip_missing_brackets=bool(brackets)", source)


class AbstractYellowKeepsOnlyTheOtherDifferences(unittest.TestCase):
    """ข้อ 4 — บทคัดย่อ: วงเล็บที่ขาดย้ายไปแดง จุด ช่องว่าง วงเล็บเกิน ยังเหลือง ไม่ยกเรื่องวงเล็บซ้ำ"""
    ABBR = "ศศ.ม. (การจัดการตัวอย่าง)"

    def _page(self, line):
        return NL.join(["ชื่อเรื่องสมมติเพื่อการทดสอบระบบ", "สมชาย ทดสอบดี 0000000 XXXX/M", line])

    def test_only_the_bracket_missing_leaves_no_yellow(self):
        page = self._page("ศศ.ม. (การจัดการตัวอย่าง")
        self.assertIsNotNone(checker.degree_abbr_punctuation_diffs(page, self.ABBR))          # เดิมเหลือง
        self.assertIsNone(checker.degree_abbr_punctuation_diffs(page, self.ABBR, skip_missing_brackets=True))

    def test_dot_and_bracket_missing_keeps_the_dot_only(self):
        page = self._page("ศศ.ม (การจัดการตัวอย่าง")
        _printed, diffs = checker.degree_abbr_punctuation_diffs(page, self.ABBR, skip_missing_brackets=True)
        self.assertEqual(diffs, ['ขาดจุดหลัง "ศศ.ม"'])
        self.assertEqual(checker.degree_missing_brackets(page, self.ABBR, abstract=True)[1],
                         [(")", "การจัดการตัวอย่าง")])

    def test_spacing_only_is_still_yellow_and_not_red(self):
        page = self._page("ศศ.ม.(การจัดการตัวอย่าง)")
        self.assertIsNone(checker.degree_missing_brackets(page, self.ABBR, abstract=True))
        self.assertIsNotNone(checker.degree_abbr_punctuation_diffs(page, self.ABBR, skip_missing_brackets=False))


# ---------------------------------------------------------------------------------------------------------------
# 6 คุณวุฒิใต้ชื่ออาจารย์ขาดวงเล็บ
# ---------------------------------------------------------------------------------------------------------------
class QualificationBracketPoints(unittest.TestCase):
    def test_points(self):
        cases = {
            "ค.ด. (การศึกษาตัวอย่าง": [(")", "การศึกษาตัวอย่าง")],
            "Ph.D. (Example Studies": [(")", "Studies")],
            "Ph.D. Example Studies)": [("(", "Example")],
            "M.D., Ph.D. (Example Biology": [(")", "Biology")],
            "Ph.D. (Example), M.Sc. (Chemistry": [(")", "Chemistry")],
            "Ph.D. (Example (Cell)": [(")", "(Cell)")],
            "Ph.D. (Example (Cell))": [],
            "M.D., Ph.D.": [],
            "Ph.D. (Example Studies)": [],
            "ปร.ด. （ตัวอย่างศึกษา）": [],
        }
        for qual, want in cases.items():
            self.assertEqual(checker.qualification_bracket_points(qual), want, qual)


def _row_words(top, left, right, mid=320):
    """หนึ่งแถวของตารางลายเซ็น: เส้นประสองฝั่ง แล้วบรรทัดใต้เส้นประทีละบรรทัด
    left/right = [บรรทัด, ...] แต่ละบรรทัดเป็น str หรือ (str, สี) — สี (1.0,) = ถมขาว"""
    words = [{"text": "………………", "top": top, "x0": 60}, {"text": "………………", "top": top, "x0": mid}]
    for x0, lines in ((60, left), (mid, right)):
        for i, line in enumerate(lines):
            text, color = line if isinstance(line, tuple) else (line, (0.0,))
            for tok in text.split():
                words.append({"text": tok, "top": top + 13 * (i + 1), "x0": x0, "non_stroking_color": color})
    return words


class _Page:
    def __init__(self, words):
        self.height, self.width, self._words = 842, 595, words
        self.chars = []

    def extract_words(self, *a, **k):
        return self._words


WHITE = (1.0,)


def sample_sig_page(dean_qual="ปร.ด. (ตัวอย่างศาสตร์", wrapped=("Ph.D. (Public Health", "Example)")):
    """หน้าลงนามสมมติ 6 แถวตาม template: นักศึกษาซ้ายบน · กรรมการขวา 1–4 · แถวล่าง คณบดี | ประธานหลักสูตร
    ฝั่งซ้ายแถว 1–4 เป็นข้อความถมขาวของ template + ชื่ออาจารย์ซ้ำที่ถมขาว (ห้ามนับ)"""
    rows = [
        (["สมหญิง ทดลองดี,", "ผู้วิจัย"], ["รองศาสตราจารย์ มานะ ตัวอย่าง,", "ค.ด. (การศึกษาตัวอย่าง"]),
        ([("รองศาสตราจารย์ มานะ ตัวอย่าง,", WHITE), ("ค.ด. (ซ่อนไว้", WHITE)],
         ["ผู้ช่วยศาสตราจารย์ วีระ สมมติชัย,", *wrapped]),
        ([("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE), ("คุณวุฒิ (ระบุสาขาวิชา", WHITE)],
         ["อาจารย์ อรุณ ทดสอบสุข,", "M.D., Ph.D."]),
        ([("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE), ("คุณวุฒิ (ระบุสาขาวิชา", WHITE)],
         ["รองศาสตราจารย์ กมล ใจสมมติ,", "ปร.ด. (การจัดการตัวอย่าง"]),
        ([("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE), ("คุณวุฒิ (ระบุสาขาวิชา", WHITE)],
         ["ตำแหน่งทางวิชาการและชื่อ นามสกุล,", "คุณวุฒิ (ระบุสาขาวิชา"]),        # ข้อความตัวอย่างที่มองเห็น = ข้ออื่น
        (["ศาสตราจารย์ สุดา ทดลองงาม,", dean_qual, "คณบดี", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"],
         ["รองศาสตราจารย์ ปรีชา สมมติดี,", "Ph.D. (Example Studies)", "ประธานหลักสูตร",
          "ศิลปศาสตรมหาบัณฑิต การจัดการตัวอย่าง"]),
    ]
    words = []
    for i, (left, right) in enumerate(rows):
        words += _row_words(100 + 90 * i, left, right)
    return _Page(words)


class QualificationBracketsOnTheSignaturePage(unittest.TestCase):
    def test_everyone_on_the_page_in_page_order(self):
        found = checker.signature_qualification_brackets(sample_sig_page())
        self.assertEqual([(name, qual) for name, qual, _p in found], [
            ("มานะ ตัวอย่าง", "ค.ด. (การศึกษาตัวอย่าง"),
            ("กมล ใจสมมติ", "ปร.ด. (การจัดการตัวอย่าง"),
            ("สุดา ทดลองงาม", "ปร.ด. (ตัวอย่างศาสตร์"),
        ])

    def test_wrapped_qualification_is_not_reported(self):
        names = [n for n, _q, _p in checker.signature_qualification_brackets(sample_sig_page())]
        self.assertNotIn("วีระ สมมติชัย", names)
        # ")" ที่ขาดจริงของคนเดียวกัน (ไม่มีบรรทัดต่อ) = แจ้ง
        names = [n for n, _q, _p in checker.signature_qualification_brackets(
            sample_sig_page(wrapped=("Ph.D. (Public Health Example",)))]
        self.assertIn("วีระ สมมติชัย", names)

    def test_complete_dean_is_not_reported(self):
        names = [n for n, _q, _p in checker.signature_qualification_brackets(
            sample_sig_page(dean_qual="ปร.ด. (ตัวอย่างศาสตร์)"))]
        self.assertNotIn("สุดา ทดลองงาม", names)

    def test_bracket_moved_into_the_other_column(self):
        """ฝั่งหนึ่งขาด ")" อีกฝั่งในแถวเดียวกันเกิน ")" = ตัวดึงข้อความย้ายข้ามคอลัมน์ ไม่แจ้งทั้งคู่"""
        words = _row_words(100, ["สมหญิง ทดลองดี,", "ผู้วิจัย"], ["รองศาสตราจารย์ มานะ ตัวอย่าง,", "ค.ด. (การศึกษาตัวอย่าง"])
        for i in range(1, 5):
            words += _row_words(100 + 90 * i, [("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE)],
                                [("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE)])
        words += _row_words(100 + 90 * 5, ["ศาสตราจารย์ สุดา ทดลองงาม,", "ปร.ด. (ตัวอย่างศาสตร์", "คณบดี"],
                            ["รองศาสตราจารย์ ปรีชา สมมติดี,", "Ph.D. (Example Studies) )", "ประธานหลักสูตร"])
        names = [n for n, _q, _p in checker.signature_qualification_brackets(_Page(words))]
        self.assertEqual(names, ["มานะ ตัวอย่าง"])

    def test_first_word_slipped_into_the_candidate_column(self):
        """คำแรกของคุณวุฒิเริ่มชิดเส้นแบ่งคอลัมน์ ตกไปช่องนักศึกษา — ช่องขวาเหลือแต่ ")" = ตัดสินไม่ได้ ไม่แจ้ง"""
        words = _row_words(100, ["สมหญิง ทดลองดี,", "Candidate"], ["Assoc. Prof. Jane Example,", "Administration)"])
        words.append({"text": "Ph.D.(Publicand", "top": 126, "x0": 300, "non_stroking_color": (0.0,)})
        for i in range(1, 5):
            words += _row_words(100 + 90 * i, [("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE)],
                                [("ตำแหน่งทางวิชาการและชื่อ นามสกุล,", WHITE)])
        words += _row_words(100 + 90 * 5, ["ศาสตราจารย์ สุดา ทดลองงาม,", "ปร.ด. (ตัวอย่างศาสตร์", "คณบดี"],
                            ["รองศาสตราจารย์ ปรีชา สมมติดี,", "Ph.D. (Example Studies)", "ประธานหลักสูตร"])
        grid = checker._signature_grid(_Page(words))[6]
        self.assertIn("Administration)", [q for _r, _s, _n, q, _b in grid])            # ช่องขวาขาด "(" จริงตามที่อ่านได้
        names = [n for n, _q, _p in checker.signature_qualification_brackets(_Page(words))]
        self.assertEqual(names, ["สุดา ทดลองงาม"])

    def test_hidden_text_is_nobodys_qualification(self):
        quals = [q for _r, _s, _n, q, _beside in checker._signature_grid(sample_sig_page())[6]]
        self.assertFalse(any("ซ่อนไว้" in q or "ระบุสาขาวิชา" in q for q in quals), quals)

    def test_one_orange_card_per_page(self):
        pages = [_Page([]), sample_sig_page()]

        class _Pdf:
            def __init__(self, pages):
                self.pages = pages

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        rep = checker.Report()
        with mock.patch.object(checker.pdfplumber, "open", lambda _path: _Pdf(pages)):
            checker._report_signature_qualification_brackets(rep, "book.pdf", [1], lambda i: "หน้า ก")
        [card] = rep.zones["ORANGE"]
        self.assertEqual(card["rule_id"], "FRONT.COMMITTEE")
        self.assertEqual(card["location"], "หน้าลงนาม 1 (หน้า ก)")
        self.assertEqual(card["found"],
                         'คุณวุฒิใต้ชื่ออาจารย์ขาดวงเล็บ 3 ท่าน: "มานะ ตัวอย่าง" เขียนว่า "ค.ด. (การศึกษาตัวอย่าง" · '
                         '"กมล ใจสมมติ" เขียนว่า "ปร.ด. (การจัดการตัวอย่าง" · "สุดา ทดลองงาม" เขียนว่า "ปร.ด. (ตัวอย่างศาสตร์"')
        self.assertEqual(card["expected"], 'คุณวุฒิต้องเปิดและปิดวงเล็บให้ครบ เช่น "ปร.ด. (การจัดการ)"')
        self.assertEqual(card["fix"], '"มานะ ตัวอย่าง": ให้เติม ")" หลัง "การศึกษาตัวอย่าง"\n'
                                      '"กมล ใจสมมติ": ให้เติม ")" หลัง "การจัดการตัวอย่าง"\n'
                                      '"สุดา ทดลองงาม": ให้เติม ")" หลัง "ตัวอย่างศาสตร์"')

    def test_called_from_run_check_for_every_book(self):
        """กฎของ template ไม่ต้องใช้รายชื่อกรรมการจาก eThesis — เรียกตรงจาก run_check ไม่ใช่ใน _check_committees"""
        self.assertIn("_report_signature_qualification_brackets(", inspect.getsource(checker.run_check))


class EnglishForTheNewSentences(unittest.TestCase):
    def test_no_thai_leaks(self):
        for text in ('ชื่อปริญญาขาดวงเล็บปิด ")": "ศิลปศาสตรมหาบัณฑิต (การจัดการตัวอย่าง"',
                     'ชื่อปริญญาขาดวงเล็บเปิด "(": "Master of Science Example Biology)"',
                     'ชื่อปริญญาขาดวงเล็บ "( )": "ศศ.ม. การจัดการตัวอย่าง"',
                     'ให้เติม ")" หลัง "การจัดการตัวอย่าง"', 'ให้เติม "(" หน้า "Example"',
                     'คุณวุฒิใต้ชื่ออาจารย์ขาดวงเล็บ 2 ท่าน: "มานะ ตัวอย่าง" เขียนว่า "ค.ด. (การศึกษาตัวอย่าง" · '
                     '"Jane Example" เขียนว่า "Ph.D. Biology)"',
                     'คุณวุฒิต้องเปิดและปิดวงเล็บให้ครบ เช่น "ปร.ด. (การจัดการ)"',
                     '"มานะ ตัวอย่าง": ให้เติม ")" หลัง "การศึกษาตัวอย่าง"'):
            out, problems = english(text)
            self.assertEqual(problems, [], (text, out))

    def test_exact_english(self):
        self.assertEqual(english('ชื่อปริญญาขาดวงเล็บปิด ")": "X (Y"')[0],
                         'The degree name is missing the closing bracket ")": "X (Y"')
        self.assertEqual(english('"A B": ให้เติม ")" หลัง "Y"')[0], '"A B": Add ")" after "Y"')


# ---------------------------------------------------------------------------------------------------------------
# 7 ปุ่มเปิดคู่มือ
# ---------------------------------------------------------------------------------------------------------------
# CSP ของหน้าอื่นตามรุ่น 2.10.2 — ห้ามคลายเพราะหน้าคู่มือ
CSP_2102 = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
            "base-uri 'self'; form-action 'self'")


class ManualPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)
        login = cls.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        if login.status_code != 303:
            raise RuntimeError("Test login failed")
        cls.anon = TestClient(main.app)

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.pop("manual211", None)

    def test_login_is_required(self):
        for path in ("/manual", "/manual/admin"):
            response = self.anon.get(path, follow_redirects=False)
            self.assertEqual(response.status_code, 303, path)
            self.assertTrue(response.headers["location"].startswith("/login"), path)
            self.assertEqual(self.client.get(path).status_code, 200, path)         # ล็อกอินแล้วเปิดได้

    def test_both_pages_open(self):
        for path, name in (("/manual", "staff.html"), ("/manual/admin", "admin.html")):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertEqual(response.text, (CODE / "manual" / name).read_text(encoding="utf-8"))
            self.assertEqual(response.headers["content-security-policy"], main.MANUAL_SECURITY_POLICY)

    def test_manual_policy_allows_no_script_and_nothing_external(self):
        policy = main.MANUAL_SECURITY_POLICY
        self.assertIn("script-src 'none'", policy)
        self.assertIn("default-src 'none'", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertNotIn("http", policy)
        for name in main.MANUAL_PAGES.values():
            html = (CODE / "manual" / name).read_text(encoding="utf-8")
            self.assertNotRegex(html, r"(?i)<script")
            # ไม่มีสัญญาณ /alive = ไม่นับเป็นหน้าของระบบตอนปิดอัตโนมัติ
            self.assertNotIn("/alive", html)
            self.assertNotRegex(html, r'(?i)(?:src|href)="(?!#|data:)')

    def test_missing_file_is_a_thai_404(self):
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(main, "MANUAL_DIR", Path(empty)):
            for path in ("/manual", "/manual/admin"):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404, path)
                self.assertIn("ไม่พบไฟล์คู่มือ", response.text)

    def test_other_pages_keep_their_policy(self):
        self.assertEqual(main.CONTENT_SECURITY_POLICY, CSP_2102)
        for path in ("/", "/rules"):
            self.assertEqual(self.client.get(path).headers["content-security-policy"], CSP_2102, path)
        # มีแต่หน้าคู่มือที่ใช้ CSP ของตัวเอง (แคบกว่า)
        self.assertNotEqual(self.client.get("/manual").headers["content-security-policy"], CSP_2102)

    def _seed_result(self):
        rep = checker.Report()
        with main.JOBS_LOCK:
            main.JOBS["manual211"] = {"stage": "เสร็จ", "done": True, "error": None, "report": checker.check_result(rep),
                                      "pdf_name": "book.pdf", "approved": {}, "ts": time.time(),
                                      "queue_date": "2026-12-01", "checked_date": "2026-12-02"}

    def _link(self, html, href):
        m = re.search(r'<a [^>]*href="%s"[^>]*>.*?</a>' % re.escape(href), html, re.S)
        self.assertIsNotNone(m, href)
        tag = m.group(0)
        self.assertIn('target="_blank"', tag)          # แท็บใหม่ ฟอร์มที่กรอกค้างไม่หาย
        self.assertIn('rel="noopener"', tag)
        return tag

    def test_buttons_on_all_three_pages(self):
        home = self.client.get("/").text
        tag = self._link(home, "/manual")
        self.assertIn("📘", tag)
        self.assertIn("คู่มือการใช้งาน", tag)
        self.assertLess(home.index('href="/rules"'), home.index('href="/manual"'))     # ข้างปุ่มกฎและกติกาการตรวจ
        self._seed_result()
        tag = self._link(self.client.get("/result/manual211").text, "/manual")
        self.assertIn('data-th="คู่มือการใช้งาน" data-en="User manual (Thai)"', tag)
        tag = self._link(self.client.get("/rules").text, "/manual/admin")
        self.assertIn('data-th="คู่มือผู้ดูแลระบบ" data-en="Admin manual (Thai)"', tag)

    def test_small_screen_header(self):
        """375 px: ปุ่มคู่มือเหลือแต่ไอคอน (ชื่อยังอ่านได้ด้วยโปรแกรมอ่านจอ) · หน้ากฎปุ่มขึ้นแถวที่สอง — ภาพหน้าจอส่งแยก"""
        for name, label in (("index.html", ".sr-small"), ("report.html", ".tm-text"), ("rules.html", ".tm-text")):
            css = (CODE / "templates" / name).read_text(encoding="utf-8")
            small = css[css.index("@media (max-width:720px)"):]
            self.assertRegex(small, re.escape(label) + r" \{ position:absolute; width:1px; height:1px;", name)
        rules = (CODE / "templates" / "rules.html").read_text(encoding="utf-8")
        small = rules[rules.index("@media (max-width:720px)"):]
        self.assertIn(".topbar-in { flex-wrap:wrap;", small)

    def test_manual_reaches_every_machine(self):
        """git / ZIP จาก GitHub (ไฟล์ที่ track) / แพ็กเกจ manual (install_tree) — manual/ ไม่ถูกตัดทิ้งทางใด"""
        files = release_check.program_files(CODE)
        self.assertIn("manual/staff.html", files)
        self.assertIn("manual/admin.html", files)
        self.assertNotIn("manual", release_check.KEEP_DIRS)
        ignored = (CODE / ".gitignore").read_text(encoding="utf-8")
        self.assertNotRegex(ignored, r"(?m)^/?manual")
        attributes = (CODE / ".gitattributes").read_text(encoding="utf-8")
        self.assertNotIn("export-ignore", attributes)
        self.assertFalse((CODE / "static" / "manual").exists())        # static/ เปิดได้โดยไม่ล็อกอิน


# ---------------------------------------------------------------------------------------------------------------
# 8 ชื่อเรื่องที่บรรทัดแรกสั้นกว่า 8 ตัวอักษร ต้องไม่แดงผิด (BUG-006 · แก้แดงผิดของ 2.10.1 ไม่ใช่กฎใหม่)
# ---------------------------------------------------------------------------------------------------------------
from test_update2101 import (NAME_EN, NAME_TH, abstract_en, abstract_th, check, cover_en, cover_th, detail,  # noqa: E402
                             sig_en, sig_th)

REST_EN = "QUIET GARDENS OF A MADE-UP TOWN"
REST_TH = "ศึกษาสวนเงียบในเมืองสมมุติ"
SHORT_FIRST = ("THE", "AI IN", "A STUDY", "EFFECTS")


def sig2_en(*title_lines):
    return sig_en(*title_lines).replace("Thesis Advisory Committee", "Thesis Examination Committee") \
        .replace("Major Advisor", "Chair")


def sig2_th(*title_lines):
    return sig_th(*title_lines).replace("คณะกรรมการที่ปรึกษาวิทยานิพนธ์", "คณะกรรมการสอบวิทยานิพนธ์") \
        .replace("อาจารย์ที่ปรึกษาหลัก", "ประธานกรรมการ")


EN_PAGES = (("หน้าปก", cover_en), ("หน้าลงนาม 1", sig_en), ("หน้าลงนาม 2", sig2_en), ("บทคัดย่ออังกฤษ", abstract_en))
TH_PAGES = (("หน้าปก", cover_th), ("หน้าลงนาม 1", sig_th), ("หน้าลงนาม 2", sig2_th), ("บทคัดย่อไทย", abstract_th))


def no_label(page):
    """ตัดบรรทัดเลขหน้าบรรทัดแรก (หน้าลงนาม/บทคัดย่อ) — หน้าปกไม่มีเลขหน้า คงเดิม"""
    first, rest = page.split("\n", 1)
    return rest if first in ("i", "iv", "ก", "ง") else page


class ShortFirstTitleLineIsNotATypo(unittest.TestCase):
    def assertExact(self, page, title, name):
        self.assertEqual(check(page, title, name)["status"], "exact", page)

    def test_every_page_english(self):
        for first in SHORT_FIRST:
            title = f"{first} {REST_EN}"
            for spot, make in EN_PAGES:
                with self.subTest(first=first, spot=spot):
                    page = make(first, REST_EN)
                    self.assertExact(page, title, NAME_EN)
                    self.assertExact(no_label(page), title, NAME_EN)

    def test_every_page_thai(self):
        title = "การ" + REST_TH
        for spot, make in TH_PAGES:
            with self.subTest(spot=spot):
                page = make("การ", REST_TH)
                self.assertExact(page, title, NAME_TH)
                self.assertExact(no_label(page), title, NAME_TH)

    def test_several_short_lines_in_a_row(self):
        title = "THE USE OF AI IN QUIET GARDENS OF A MADE-UP TOWN"
        for spot, make in EN_PAGES:
            with self.subTest(spot=spot):
                self.assertExact(make("THE", "USE OF", "AI IN", REST_EN), title, NAME_EN)
        self.assertExact(cover_en("AI", "IN", "ART"), "AI IN ART", NAME_EN)          # ทั้งชื่อเรื่องสั้น

    def test_with_a_running_head(self):
        title = f"THE {REST_EN}"
        for head in ("Fac. of Grad. Studies, Mahidol Univ. iv", "iv Fac. of Grad. Studies, Mahidol Univ.",
                     "Faculty of Graduate Studies, Mahidol University"):
            with self.subTest(head=head):
                self.assertExact(head + "\n" + no_label(abstract_en("THE", REST_EN)), title, NAME_EN)
        self.assertExact("บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ง\n" + no_label(abstract_th("การ", REST_TH)),
                         "การ" + REST_TH, NAME_TH)

    def test_page_label_that_is_the_first_letter_of_the_title(self):
        """เลขหน้า "i" "iv" "ก" "ง" ที่บังเอิญเป็นตัวแรกของชื่อเรื่อง ไม่ถูกนับเป็นต้นชื่อเรื่อง ชื่อเรื่องที่ถูกยังผ่าน"""
        for label, lines, title in (
                ("i", ("IMPACT OF QUIET GARDENS",), "IMPACT OF QUIET GARDENS"),
                ("i", ("IN", "VITRO STUDY OF QUIET GARDENS"), "IN VITRO STUDY OF QUIET GARDENS"),
                ("iv", ("IVF IN", "QUIET GARDENS OF A TOWN"), "IVF IN QUIET GARDENS OF A TOWN"),
                ("v", ("VALUE", "OF QUIET GARDENS"), "VALUE OF QUIET GARDENS")):
            with self.subTest(title=title):
                page = abstract_en(*lines).replace("iv\n", label + "\n", 1)
                self.assertExact(page, title, NAME_EN)
                self.assertExact(sig_en(*lines).replace("i\n", label + "\n", 1), title, NAME_EN)
        for label, lines, title in (("ก", ("การ", REST_TH), "การ" + REST_TH),
                                    ("ง", ("งาน", REST_TH), "งาน" + REST_TH),
                                    ("ก", ("การศึกษาสวนเงียบในเมือง",), "การศึกษาสวนเงียบในเมือง")):
            with self.subTest(title=title):
                self.assertExact(sig_th(*lines).replace("ก\n", label + "\n", 1), title, NAME_TH)
                self.assertExact(abstract_th(*lines).replace("ง\n", label + "\n", 1), title, NAME_TH)

    def test_real_surplus_and_missing_words_stay_red(self):
        title = f"THE {REST_EN}"
        for spot, make in EN_PAGES:
            with self.subTest(spot=spot):
                self.assertEqual(check(make("THE", REST_EN), title, NAME_EN)["status"], "exact")     # คู่ที่ถูกของหน้าเดียวกัน
                behind = detail(make("THE", REST_EN + " IN SPRING"), title, NAME_EN)
                self.assertIn('"IN SPRING" เกินมา', behind)
                self.assertNotEqual(check(make("THE", "GARDENS OF A MADE-UP TOWN"), title, NAME_EN)["status"], "exact")
                self.assertNotEqual(check(make("THE", "PILOT " + REST_EN), title, NAME_EN)["status"], "exact")
                # เลขหน้าตรงตัวแรกของชื่อเรื่อง ไม่กลบคำเกินจริง
                self.assertIn('"PILOT" เกินมา', detail(make("PILOT THE", REST_EN), title, NAME_EN))
        title_th = "การ" + REST_TH
        for spot, make in TH_PAGES:
            with self.subTest(spot=spot):
                self.assertNotEqual(check(make("การ", "ศึกษาสวนในเมืองสมมุติ"), title_th, NAME_TH)["status"], "exact")
                self.assertIn('"สมมุติฐาน" เกินมา',
                              detail(make("การ", REST_TH + "สมมุติฐาน"), title_th, NAME_TH))

    def test_wired_into_the_block_start(self):
        source = inspect.getsource(checker._printed_title_block)
        self.assertIn("_short_title_start(lines, i, title)", source)


# ---------------------------------------------------------------------------------------------------------------
# 9 คำนำหน้าชื่อนักศึกษาที่ไม่ใช่ นาย/นาง/นางสาว ไม่ต้องตรวจ เทียบแค่ชื่อ-สกุล (BUG-007 · เจ้าของ 30 ธ.ค. 2569)
# ---------------------------------------------------------------------------------------------------------------
import ethesis_import  # noqa: E402
import test_ethesis_import  # noqa: E402
from test_update26 import _blank_pdf  # noqa: E402
from test_update26_signature import en_book, th_book  # noqa: E402
import thai_text  # noqa: E402
from thai_text import strip_student_title  # noqa: E402

plain_honorifics = getattr(thai_text, "plain_honorifics", None)   # ใหม่ใน 2.11 — รุ่นเก่าไม่มี (เทสต์ข้อนั้นตก ไม่ใช่ import ล้ม)

NAME_9 = "SOMCHAI JAIDEE"
NAME_9_TH = "สมชาย ใจดี"
EN_TITLES_9 = ("Acting Sub Lt", "ACTING SUB LT", "Acting Sub Lt.", "Sub Lt", "Sub-Lieutenant", "1st Lt", "2nd Lt.",
               "First Lieutenant", "Second Lieutenant", "Lt JG", "Lt (JG)", "Major", "MAJOR", "Lieutenant Colonel",
               "Acting Major", "POL.SUB.LT.", "Pol. Snr. Sgt. Maj.", "Police Captain", "PO1", "CPO1", "Flying Officer",
               "Plt.Off.", "Flt. Lt.", "Sqn. Ldr.", "Wg. Cdr.", "Gp. Capt.", "Sergeant Major First Class", "Ens.",
               "Mom Luang", "Phra", "Ven.", "Rev.", "Sister", "Prof. Dr.", "Asst. Prof. Dr.", "Pharm.", "Air Vice Marshal",
               "VDC Lt Col", "Mr.", "MISS", "Dr.",
               # QA 2.11: เลขของยศถัดไปต้องไม่ถูกกินเป็นเลขชั้นของคำก่อนหน้า ("Acting 2" + "nd Lt.") · ยศที่ยังขาด
               "Acting 2nd Lt.", "Acting 1st Lt", "CPO 3", "Pol. Sen. Sgt. Maj.", "Special Colonel", "Rear Admiral",
               "Vice Admiral", "Lance Corporal", "Leading Aircraftman", "Phramaha", "PHRA MAHA")
TH_TITLES_9 = ("ว่าที่พันตรี", "ว่าที่ พันตรี", "ว่าที่ร้อยตรี", "ว่าที่ ร.ต.", "เรืออากาศตรี", "เรืออากาศโท", "เรืออากาศเอก",
               "นาวาอากาศตรี", "นาวาอากาศโท", "นาวาอากาศเอก", "สิบตำรวจโท", "ร้อยตำรวจเอก", "พันตำรวจโท", "จ่าสิบตำรวจ",
               "ดาบตำรวจ", "หม่อมหลวง", "หม่อมราชวงศ์", "พระ", "พระมหา", "แม่ชี", "เด็กชาย", "เด็กหญิง", "นาย", "นางสาว",
               "น.ส.", "ว่าที่ ร.ต. นาย", "ร.ต.อ.หญิง", "พันเอกหญิง", "นายแพทย์", "ทพญ.", "ดร.", "ม.ล.",
               "พระครู", "พระครูปลัด", "สามเณร", "พลทหาร", "อาสาสมัครทหารพราน", "อาจารย์", "ผู้ช่วยศาสตราจารย์")


class StudentTitlesAreStrippedInFull(unittest.TestCase):
    """9ก — ตัวตัดตัวเดียว (thai_text.strip_student_title) ที่ไฟล์ eThesis ข้อความ MIS ค่าที่พิมพ์เอง และตัวตรวจใช้ร่วมกัน"""

    def test_english_titles(self):
        for title in EN_TITLES_9:
            with self.subTest(title=title):
                self.assertEqual(strip_student_title(f"{title} {NAME_9}"), NAME_9)
                self.assertEqual(ethesis_import.english_name_only(f"{title} {NAME_9}"), NAME_9)
                self.assertEqual(checker.strip_name_prefix(f"{title} Somchai Jaidee"), "Somchai Jaidee")

    def test_thai_titles_with_and_without_a_space(self):
        for title in TH_TITLES_9:
            for sep in ((" ",) if title in ("พระ", "พระมหา") else (" ", "")):
                with self.subTest(title=title + sep):
                    self.assertEqual(strip_student_title(title + sep + NAME_9_TH), NAME_9_TH)

    def test_real_names_are_never_cut(self):
        for name in ("พระพาย ใจดี", "พระมหาชัย ใจดี", "นาวิน ใจดี", "นายิกา ใจดี", "นางาม ใจดี", "LANCE SOMCHAI", "เรืองศักดิ์ ใจดี", "สิบทิศ ใจดี", "MAJOR SMITH",
                     "Sister Jones", "JOHN VAN DER BERG", "Somchai na Ayutthaya", "ROBERT DE NIRO", "PHRAE SOMCHAI",
                     "SUBIN JAIDEE", "MISSAKORN SOMCHAI", "COLIN SMITH", "GENE SMITH", "SOMCHAI JAIDEE"):
            self.assertEqual(strip_student_title(name), name, name)
        # ต้องเหลืออย่างน้อย 2 คำ: ยศนำหน้าชื่อสองคำตัดได้ · คำในรายการที่เหลือคำเดียวตามหลัง = ไม่ตัด
        self.assertEqual(strip_student_title("Major MAJOR SMITH"), "MAJOR SMITH")
        self.assertEqual(strip_student_title("Acting Sub Lt. JOHN VAN DER BERG"), "JOHN VAN DER BERG")
        self.assertEqual(ethesis_import.english_name_only("Acting SUB LT SOMCHAI VAN JAIDEE"), "SOMCHAI VAN JAIDEE")

    def test_every_input_path(self):
        # ไฟล์ eThesis
        self.assertEqual(ethesis_import.student_names(["ชื่อ-สกุล", "ว่าที่ร้อยตรี สมชาย ใจดี", f"Acting SUB LT {NAME_9}"]),
                         (NAME_9_TH, NAME_9))
        # ข้อความ MIS
        page = (test_ethesis_import.Update116MisProfileText.PAGE.replace("นางสาวสมหญิง ทดสอบดี", "ว่าที่ พันตรี สมชาย ใจดี")
                .replace("Miss SOMYING THODSOBDEE", f"Acting Major {NAME_9}"))
        data = ethesis_import.parse_mis_profile(page)
        self.assertEqual((data["student_name"], data["student_name_th"]), (NAME_9, NAME_9_TH))
        # ค่าที่พิมพ์เองในฟอร์ม — ตัวตรวจตัดตอนเทียบ
        self.assertEqual(checker.strip_name_prefix(f"Pol. Snr. Sgt. Maj. {NAME_9}"), NAME_9)
        self.assertIs(checker._strip_student_title, strip_student_title)


class TitlesPrintedInTheBook(unittest.TestCase):
    """9ข — เล่มพิมพ์ นาย/นาง/นางสาว/น.ส./Mr./Mrs./Miss/Ms. = สีเดิม · ยศ/ว่าที่/ดร./นพ./ม.ล. ฯลฯ = เหลืองทุกหน้า (เจ้าของเลือก
    "เหลืองทุกหน้า" 30 ธ.ค. 2569)"""

    FIVE_YELLOW = [("YELLOW", "หน้าปก"), ("YELLOW", "หน้าลงนาม 1"), ("YELLOW", "หน้าลงนาม 2"), ("YELLOW", "บทคัดย่อ"),
                   ("YELLOW", "กิตติกรรมประกาศ")]

    def spots(self, items):
        return sorted((zone, "บทคัดย่อ" if loc.startswith("บทคัดย่อ") else loc) for zone, loc, _found in items)

    EN = {"program_language": "international", "doc_type": "THESIS"}
    TH = {"program_language": "thai", "doc_type": "THESIS", "student_name": "MADE-UP AUTHOR"}

    @staticmethod
    def check_book(texts, approved):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.pdf"
            path.write_bytes(_blank_pdf(len(texts)))
            with mock.patch.object(checker, "_page_text", side_effect=lambda page: texts[page.page_number - 1]):
                return checker.run_check(str(path), approved, "free", skip_identity_check=True)

    @staticmethod
    def name_items(result):
        return [(zone, item["location"].split(" (")[0], item["found"]) for zone, lst in result["issues_by_zone"].items()
                if zone in ("RED", "ORANGE", "YELLOW") for item in lst
                if item["rule_id"] == "FRONT.ACK_AUTHOR" or str(item["found"]).startswith(("ชื่อนักศึกษา", "ชื่อภาษา"))]

    @staticmethod
    def en_pages(cover, sig, ack, abstract):
        book = en_book()
        book[0] = book[0].replace("\nMADE-UP AUTHOR\n", f"\n{cover}\n")
        book[1] = book[1].replace("Mr. Made-up Author,", f"{sig},")
        book[2] = book[2].replace("Mr. Made-up Author,", f"{sig},")
        book[3] = book[3].replace("\nMade-up Author", f"\n{ack}")
        book[4] = book[4].replace("MADE-UP AUTHOR 6000000", f"{abstract} 6000000")
        return book

    @staticmethod
    def th_pages(printed):
        return [page.replace("นายสมมุติ ตัวอย่าง", printed) for page in th_book()]

    def test_approved_names_with_ranks_from_every_source_match_a_plain_book(self):
        plain = self.en_pages("MADE-UP AUTHOR", "Made-up Author", "Made-up Author", "MADE-UP AUTHOR")
        th_name, en_name = ethesis_import.student_names(["ชื่อ-สกุล", "ว่าที่ร้อยตรี สมมุติ ตัวอย่าง",
                                                         "Acting SUB LT MADE-UP AUTHOR"])
        mis = ethesis_import.parse_mis_profile(
            test_ethesis_import.Update116MisProfileText.PAGE.replace("นางสาวสมหญิง ทดสอบดี", "ว่าที่ร้อยตรี สมมุติ ตัวอย่าง")
            .replace("Miss SOMYING THODSOBDEE", "Acting SUB LT MADE-UP AUTHOR"))
        for source, name in (("eThesis", en_name), ("MIS", mis["student_name"]),
                             ("typed", "Acting Sub Lt. MADE-UP AUTHOR"), ("typed caps", "ACTING SUB LT MADE-UP AUTHOR")):
            with self.subTest(source=source):
                self.assertEqual(self.name_items(self.check_book(plain, dict(self.EN, student_name=name, student_name_th=name))),
                                 [])
        for source, name in (("eThesis", th_name), ("MIS", mis["student_name_th"]), ("typed", "ว่าที่ร้อยตรี สมมุติ ตัวอย่าง")):
            with self.subTest(source=source):
                self.assertEqual(self.name_items(self.check_book(self.th_pages("สมมุติ ตัวอย่าง"),
                                                          dict(self.TH, student_name_th=name))), [])

    def test_a_rank_printed_in_the_book_is_yellow_on_every_page(self):
        approved = dict(self.EN, student_name="Acting Sub Lt. MADE-UP AUTHOR", student_name_th="MADE-UP AUTHOR")
        ranked = self.en_pages("ACTING SUB LT MADE-UP AUTHOR", "Acting Sub Lt. Made-up Author",
                               "Acting Sub Lt. Made-up Author", "ACTING SUB LT MADE-UP AUTHOR")
        self.assertEqual(self.spots(self.name_items(self.check_book(ranked, approved))), sorted(self.FIVE_YELLOW))
        for title in ("ว่าที่ร้อยตรี ", "ว่าที่ ร.ต. ", "ดร.", "นายแพทย์", "ม.ล. "):
            with self.subTest(title=title):
                got = self.name_items(self.check_book(self.th_pages(title + "สมมุติ ตัวอย่าง"),
                                                      dict(self.TH, student_name_th="สมมุติ ตัวอย่าง")))
                self.assertEqual(self.spots(got), sorted(self.FIVE_YELLOW))
                for _zone, _loc, found in got:
                    self.assertIn(f'มีคำนำหน้านาม "{title.strip()}"', found)

    def test_plain_honorifics_are_reported_as_before(self):
        approved = dict(self.EN, student_name="MADE-UP AUTHOR", student_name_th="MADE-UP AUTHOR")
        got = self.name_items(self.check_book(self.en_pages("MR. MADE-UP AUTHOR", "Mr. Made-up Author", "Mr. Made-up Author",
                                                     "MR. MADE-UP AUTHOR"), approved))
        self.assertEqual([(z, loc) for z, loc, _f in got],
                         [("ORANGE", "หน้าปก"), ("ORANGE", "บทคัดย่อ"), ("YELLOW", "หน้าลงนาม 1"),
                          ("YELLOW", "หน้าลงนาม 2"), ("YELLOW", "กิตติกรรมประกาศ")])
        # ยศ + "นาย" ซ้อนกัน = สีตาม "นาย" แสดงคำนำหน้าทั้งหมดที่ต้องลบ
        got = self.name_items(self.check_book(self.th_pages("ว่าที่ ร.ต. นายสมมุติ ตัวอย่าง"),
                                       dict(self.TH, student_name_th="สมมุติ ตัวอย่าง")))
        self.assertEqual(sorted(zone for zone, _loc, _found in got), ["ORANGE"] * 2 + ["YELLOW"] * 3)
        for _zone, _loc, found in got:
            self.assertIn('มีคำนำหน้านาม "ว่าที่ ร.ต. นาย"', found)
        self.assertEqual(plain_honorifics("ว่าที่ ร.ต. นาย"), "นาย")
        self.assertEqual(plain_honorifics("นายแพทย์"), "")
        self.assertEqual(plain_honorifics("Acting Sub Lt. Ms."), "Ms.")
        # กฎคำนำหน้า/ตำแหน่งของกรรมการไม่เปลี่ยน
        self.assertEqual(checker._strip_committee_title("รองศาสตราจารย์ ดร. สมชาย ใจดี"), "สมชาย ใจดี")

    def test_spelling_and_letter_case_are_still_checked(self):
        approved = dict(self.EN, student_name="Acting Sub Lt. MADE-UP AUTHOR", student_name_th="MADE-UP AUTHOR")
        self.assertEqual(self.name_items(self.check_book(self.en_pages("MADE-UP AUTHOR", "Made-up Author", "Made-up Author",
                                                                "MADE-UP AUTHOR"), approved)), [])
        misspelt = self.en_pages("ACTING SUB LT MADE-UP AUTHER", "Made-up Author", "Made-up Author", "MADE-UP AUTHOR")
        self.assertEqual([(z, loc) for z, loc, _f in self.name_items(self.check_book(misspelt, approved))], [("RED", "หน้าปก")])
        lower = self.en_pages("ACTING SUB LT Made-up Author", "Made-up Author", "Made-up Author", "MADE-UP AUTHOR")
        [(zone, loc, found)] = self.name_items(self.check_book(lower, approved))
        self.assertEqual((zone, loc), ("RED", "หน้าปก"))
        self.assertIn("ต้องเป็นตัวพิมพ์ใหญ่ทั้งหมด", found)


if __name__ == "__main__":
    unittest.main()
