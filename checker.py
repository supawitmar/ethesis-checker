#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-Thesis Staff Checker — core rule engine (no LLM).
v12: Thai-robust text matching. PDF extraction scrambles Thai combining marks
(สระบน/ล่าง วรรณยุกต์ เรียงเพี้ยน เช่น "บทคัดย่อ" → "บทคดัยอ่") so ALL Thai
comparisons are done on a normalized form that strips combining marks and
treats ำ as า. Section headings are detected from top-of-page lines only.
"""
import re
import sys
import difflib
import hashlib
import struct
import datetime
import threading
import unicodedata
import weakref
from collections import namedtuple
from pathlib import Path
import pdfplumber

from ethesis_rules import (
    BODY_RULES,
    CANONICAL_ACCEPTED_VARIANTS,
    CANONICAL_ENFORCED_COUNT,
    CANONICAL_OPTION_1,
    CANONICAL_OPTION_2,
    DEFAULT_RULE_BY_PART,
    MATCH_RULES,
    FRONT_MATTER_RULES,
    NOT_CHECKED,
    SIGNATURE_TEMPLATE_EN,
    SIGNATURE_TEMPLATE_TH,
    SIGNATURE_TEMPLATE_TH_TAIL,
    TOC_ALLOWED_LIST_HEADINGS,
    TYPE_MARKERS,
    rule_reference,
    rule_zone,
)
from thai_text import fix_thai_pua, fold_sara_am, fold_sara_am_in, plain_honorifics, strip_student_title
from glyph_outlines import TYPE0_OUTLINE_CHARS
import thai_words
import qualifications

FRONT_FAILURE_ZONE = FRONT_MATTER_RULES['failure_zone']
BOLD_FAILURE_ZONE = rule_zone("FORMAT.BOLD", "ORANGE")
ABSTRACT_BOLD_ZONE = rule_zone("FORMAT.ABSTRACT_BOLD", "YELLOW")
# ตัวหนาส่วนนำ หน้าปก → สารบัญ หน้าละข้อ (อัปเดต 1.22 เจ้าของ "เอาข้อ ก" 2 ธ.ค. 2569) — รวมตัวหนาบนหน้าบทคัดย่อด้วย
FRONT_BOLD_ZONE = rule_zone("FORMAT.FRONT_BOLD", "ORANGE")
BLANK_PAGE_ZONE = rule_zone("PAGE.BLANK", "YELLOW")
UNCERTAIN_ZONE = rule_zone("UNCERTAIN.REVIEW", "ORANGE")
# กิตติกรรมประกาศเกิน 1 หน้า = ส้มรอยืนยัน (อัปเดต 1.18 เจ้าของ 1 ธ.ค. 2569 — เดิมแดง)
ACK_LENGTH_ZONE = rule_zone("FRONT.ACKNOWLEDGEMENTS", "ORANGE")
TOC_PAGE_ZONE = rule_zone("FRONT.TOC_PAGE_REF", "YELLOW")
# อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): หน้าว่างจริง · สารบัญระบุเลขหน้าเป็นช่วง — ส้ม กดไม่ผ่านแล้วใช้ fail_text
EMPTY_PAGE_ZONE = rule_zone("PAGE.EMPTY", "ORANGE")
TOC_RANGE_ZONE = rule_zone("FRONT.TOC_PAGE_RANGE", "ORANGE")
# จุลภาคในรายชื่อกรรมการบนหน้าบทคัดย่อ = ส้มทุกกรณี (อัปเดต 1.28 เจ้าของ 13 ธ.ค. 2569 — เดิมเหลือง ส.ค. 2569)
ABSTRACT_COMMA_ZONE = rule_zone("FRONT.ABSTRACT_COMMA", "ORANGE")
DEGREE_SPACING_ZONE = rule_zone("FORM.DEGREE_SPACING", "YELLOW")
SIG_LABEL_ZONE = rule_zone("PAGE.SIGNATURE_LABEL", "ORANGE")
# อัปเดต 1.11 (เจ้าของ 25 พ.ย. 2569 "ก ข แดง ง ส้ม"): เส้นประลงนามล้น · หน้าสารบัญตาราง/รูปภาพมีแต่หัวคอลัมน์ = แดง
# ข้อความท้ายกระดาษซ้ำ = ส้ม
SIG_DOTS_ZONE = rule_zone("PAGE.SIGNATURE_DOTS", "RED")
# อัปเดต 2.3 (เจ้าของอนุมัติ "แดง"): ช่องลงนามที่ไม่มีเส้นประเหนือชื่อ หรือมีลายมือชื่อแทน
SIG_NO_DOTS_ZONE = rule_zone("FRONT.SIGNATURE_NO_DOTS", "RED")
# อัปเดต 2.4 (เจ้าของอนุมัติ "แดง"): เลขหน้าต้องอยู่มุมขวาบน
PAGE_NUMBER_POSITION_ZONE = rule_zone("PAGE.NUMBER_POSITION", "RED")
LIST_HEADER_ONLY_ZONE = rule_zone("FRONT.LIST_HEADER_ONLY", "RED")
FOOTER_TEXT_ZONE = rule_zone("PAGE.FOOTER_TEXT", "ORANGE")
# อัปเดต 1.11.1: เส้นประใต้ชื่อเรื่องบนหน้าลงนาม — แดง (เจ้าของยืนยัน 25 พ.ย. 2569 "แดง") เหมือนข้อบทคัดย่อ
SIG_TITLE_DOTS_ZONE = rule_zone("FRONT.APPROVAL_TITLE_DOTS", "RED")
# อัปเดต 1.12 (เจ้าของ 25 พ.ย. 2569): คุณวุฒิของกรรมการบนหน้าบทคัดย่อเป็นตำแหน่งทางวิชาการ = ส้ม
ABSTRACT_QUALIFICATION_ZONE = rule_zone("FRONT.ABSTRACT_QUALIFICATION", "ORANGE")
DEGREE_PREFIX_ZONE = rule_zone("FORM.DEGREE_PREFIX", "ORANGE")
CHAPTER_HEADING_LINES_ZONE = rule_zone("BODY.CHAPTER_HEADING_LINES", "ORANGE")
# อัปเดต 1.21 (เจ้าของ 2 ธ.ค. 2569): สารบัญเขียนเลขบทแยกบรรทัดกับชื่อบท = ส้ม ข้อเดียวต่อสารบัญ ทุกโหมด
TOC_CHAPTER_LINES_ZONE = rule_zone("FRONT.TOC_CHAPTER_LINES", "ORANGE")
HEADING_NEW_PAGE_ZONE = rule_zone("FRONT.HEADING_NEW_PAGE", "ORANGE")
# อัปเดต 1.21.1 (เจ้าของ 2 ธ.ค. 2569): หัวข้อส่วนนำ/ส่วนท้ายในสารบัญสะกดผิด = ส้มรอยืนยัน ทุกกรณี (เดิมแดง FRONT.TOC_CONTENT)
TOC_HEADING_SPELLING_ZONE = rule_zone("FRONT.TOC_HEADING_SPELLING", "ORANGE")
# อัปเดต 2.6 (เจ้าของอนุมัติ 27 ธ.ค. 2569): หัวข้อส่วนที่ใกล้ชื่อตาม template = ส้มรอยืนยัน แทนแดง "ไม่พบ…" (find_near_headings)
SECTION_HEADING_NEAR_ZONE = rule_zone("SECTION.HEADING_NEAR", "ORANGE")
# อัปเดต 2.6 (เจ้าของ 27 ธ.ค. 2569): หน้าลงนามไม่มีบรรทัดประเภทเล่ม/"entitled" เหนือชื่อเรื่อง = แดง · หัวข้อ "Committees" = เหลือง
SIGNATURE_TYPE_LINES_ZONE = rule_zone("FRONT.SIGNATURE_TYPE_LINES", "RED")
COMMITTEE_HEADING_PLURAL_ZONE = rule_zone("FRONT.COMMITTEE_HEADING_PLURAL", "YELLOW")
# ชื่อบทในสารบัญกับในเนื้อหาไม่ตรงกัน: โหมด free = ส้มรอยืนยัน ให้เจ้าหน้าที่ดูด้วยตา · strict = แดง (กฎ FRONT.TOC)
TOC_TITLE_FREE_ZONE = "ORANGE"
CHAPTER_NEW_PAGE_ZONE = rule_zone("BODY.CHAPTER_NEW_PAGE", "RED")
# อัปเดต 2.8 (เจ้าของอนุมัติ 28 ธ.ค. 2569 "แดง"): คำว่า CHAPTER สะกดผิดในสารบัญ/หน้าแรกของบท (find_chapter_word_spelling)
CHAPTER_WORD_ZONE = rule_zone("BODY.CHAPTER_WORD", "RED")
# อัปเดต 2.2 (เจ้าของอนุมัติ 18 ธ.ค. 2569): บทคัดย่ออีกภาษาเริ่มต่อในหน้าเดียวกับท้ายบทคัดย่อแรก = แดง
ABSTRACT_NEW_PAGE_ZONE = rule_zone("FRONT.ABSTRACT_NEW_PAGE", "RED")
# keyword เกิน 5 คำ = ข้อสังเกต ผ่านได้ (เจ้าหน้าที่สั่ง ก.ย. 2569) กฎอื่นของ
# FRONT.ABSTRACT (ภาษาครบ จำนวนหน้า ชื่อเรื่อง รายชื่อกรรมการ) ยังเป็นแดงเหมือนเดิม
KEYWORD_COUNT_ZONE = rule_zone("FRONT.KEYWORD_COUNT", "YELLOW")
# ฟอนต์ทำให้อ่านรหัส/ชื่อนักศึกษาไม่ออก = สีส้ม (เจ้าหน้าที่สั่ง ก.ย. 2569 "ถ้ามันเพี้ยนแบบนี้
# งั้นควรใส่สีส้ม") เดิมปล่อยผ่านเป็นข้อมูลประกอบ ซึ่งไม่มีปุ่มให้กดเมื่อเปิดหน้าจริงแล้วพบว่าผิด
FONT_UNREADABLE_ZONE = rule_zone("FORM.FONT_UNREADABLE", "ORANGE")
# กติกาที่เจ้าหน้าที่แก้เอง (rule_overrides.Store, อัปเดต 1.31) — main.py ตั้งตอนเปิดระบบเท่านั้น
# None = ค่าเริ่มต้นจากโค้ดทุกข้อ (เทสต์ / regress / check_i18n / smoke ไม่ผ่าน startup จึงเป็น None เสมอ)
RULE_OVERRIDES = None


def _report_caller_line():
    """บรรทัดใน checker.py ที่เรียก Report.add / add_human — ข้ามชั้นที่ไม่ได้อยู่ในไฟล์นี้ (ตัวห่อของเทสต์)"""
    frame = sys._getframe(2)
    while frame is not None and frame.f_code.co_filename != __file__:
        frame = frame.f_back
    return frame.f_lineno if frame is not None else 0
# วิธีแก้บนการ์ดสีส้มเมื่อเล่มสะกดต่างเฉพาะวรรณยุกต์/สระ/ำ แต่ระบบยืนยันไม่ได้ว่าอ่านถูก (ดู Report.add)
GLYPH_UNREADABLE_FIX = ("ระบบอ่านตัวอักษรบางตัวจากไฟล์นี้ไม่ได้ (แสดงเป็น \ufffd) "
                        "เปิดหน้านี้ดูด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน")
MARKS_UNRELIABLE_FIX = ("ระบบอ่านวรรณยุกต์และสระจากไฟล์นี้ได้ไม่แน่นอน "
                        "เปิดหน้านี้ดูด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน")
# บรรทัด "เหตุที่เป็นสีส้ม" บนการ์ดที่ลดจากแดงเพราะฟอนต์ของเล่มบันทึกวรรณยุกต์ไม่ครบ (Report.marks_unreliable) — ฝั่งเจ้าหน้าที่
# เท่านั้น ไม่เข้าข้อความสรุปถึงนักศึกษา (อัปเดต 1.24 เจ้าของ "ทำแบบ ก" 3 ธ.ค. 2569) · "ตัวอักษรอื่นตรงทั้งหมด" จริงเสมอ
# เพราะลดสีเฉพาะข้อที่ต่างกันแค่วรรณยุกต์/สระบน-ล่าง/การันต์/ำ (marks_only)
FONT_MARKS_REASON = ("ฟอนต์ในไฟล์ PDF บันทึกวรรณยุกต์ไม่ครบ ระบบยืนยันวรรณยุกต์ไม่ได้ "
                     "ตัวอักษรอื่นตรงทั้งหมด โปรดดูจากภาพ")
# เลขหน้าที่เรียงไม่ต่อเนื่อง = ส้ม ตามที่เจ้าหน้าที่สั่ง (ก.ย. 2569) ทั้งส่วนนำและเนื้อหา
# กฎอื่นของ PAGE.NUMBERING (ชนิดเลขหน้าผิด / ไม่มีเลขหน้า / เลขหน้าอารบิกไม่เริ่มที่บทที่ 1)
# ยังเป็นแดงเหมือนเดิม จึงต้องแยกรหัสกฎ ไม่ใช่ใส่ failure_zone ให้ PAGE.NUMBERING ทั้งก้อน
PAGE_SEQUENCE_ZONE = rule_zone("PAGE.NUMBERING_SEQUENCE", "ORANGE")
# ส่วนเนื้อหา/ส่วนท้าย = ข้อสังเกต (อัปเดต 1.8 เจ้าของสั่ง 28 ต.ค. 2569) — ส่วนนำยังส้ม
PAGE_SEQUENCE_BODY_ZONE = rule_zone("PAGE.NUMBERING_SEQUENCE_BODY", "YELLOW")
# หน้าลงนามเป็นไฟล์สแกน = ส้ม (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569 — 1.5.2 เป็นแดง) · ไม่พบหน้าลงนามยังแดง
SCANNED_SIGNATURE_ZONE = rule_zone("FRONT.APPROVAL_SCANNED", "ORANGE")

# ความใกล้เคียงขั้นต่ำที่ยอมให้ยก "ช่วงข้อความในเล่ม" มาอ้างว่าเป็นประโยค template
# ของหน้าลงนาม — สูงกว่าค่าปกติของ _closest_run เพราะชื่อปริญญาอยู่ต่อท้ายประโยคนี้
# พอดี ถ้าตั้งหลวมจะยกชื่อปริญญามาปนแล้วสองประเด็นนี้ปนกันในรายงาน
SIGNATURE_TEMPLATE_MIN_RATIO = 0.8

# ตัวคั่นของ "ลำดับส่วนประกอบ" — ต้องเป็นคำ ไม่ใช่ลูกศร เพราะเจ้าหน้าที่คัดลอก
# ข้อความสรุปไปวางในอีเมล/Word ซึ่งฟอนต์ปลายทางแสดงสัญลักษณ์เพี้ยน
# (เคยเจอ "·" กลายเป็นรูปโทรศัพท์ — กติกาเดียวกับที่ห้ามสัญลักษณ์ทั้งหมดในสรุป)
_ORDER_JOIN = " แล้ว "


# Thai combining marks: MAI HAN-AKAT, SARA I..SARA UU, PHINTHU, MAITAIKHU,
# tone marks, THANTHAKHAT, NIKHAHIT, YAMAKKAN
_TH_MARKS = re.compile('[ัิ-ฺ็-๎]')


# สัญลักษณ์เลขโรมันตัวเดียว U+2160–217F ("Ⅳ" "ⅳ") = ตัวอักษรตามรูป NFKC ("IV") — ใช้ตอนหาเลขบทเท่านั้น ข้อความที่ยกมาจากเล่ม
# ยังแสดงตามที่พิมพ์ (อัปเดต 2.4: เล่มจริงพิมพ์หัวบท "CHAPTER Ⅳ" norm ตัดสัญลักษณ์ทิ้ง ระบบจึงแจ้งว่าไม่มีบทที่ 4)
_ROMAN_NUMERAL_SYMBOLS = {code: unicodedata.normalize("NFKC", chr(code)) for code in range(0x2160, 0x2180)}


def norm(s):
    s = (s or '').translate(_ROMAN_NUMERAL_SYMBOLS).upper()
    s = s.replace('ำ', 'า')          # ำ -> า
    s = _TH_MARKS.sub('', s)                    # strip combining marks
    return re.sub(r'[^A-Zก-๙0-9]', '', s)


def soft(s):
    return re.sub(r'\s+', ' ', (s or '')).strip()


# ขีดทุกแบบนับเป็นขีดเดียวกัน (เจ้าหน้าที่สั่ง 20 ต.ค. 2569): ขีดสั้น "-" ขีดยาว "–" "—" ขีดไม่ตัดบรรทัด "‑"
# เครื่องหมายลบ "−" ฯลฯ ต่างกันแค่ความยาวตามฟอนต์/ภาษา แต่คือขีดเหมือนกัน — เล่มจริงพิมพ์ชื่อเรื่อง "Co–PRODUCTION"
# (ขีดยาว) ส่วนข้อมูลอนุมัติเป็น "Co-PRODUCTION" แล้วถูกฟ้องว่าชื่อเรื่องไม่ตรง
# ใช้ตอน "ตัดสินว่าตรงหรือไม่" เท่านั้น ข้อความที่ยกมาจากเล่มยังแสดงตามที่พิมพ์จริง
_DASH_VARIANTS = re.compile('[\u2010\u2011\u2012\u2013\u2014\u2015\u2212\uFE58\uFE63\uFF0D]')
# อัญประกาศ/อะพอสทรอฟีทุกแบบนับเป็นตัวเดียวกันแบบเดียวกับขีด (อัปเดต 1.12.2 เจ้าของ 25 พ.ย. 2569: *"เครื่องหมาย ' ไม่ควรผิด
# ถึงแม้จะเป็นคนละฟ้อนก็ตาม จะเป็นลักษณะเดียวกันกับ เครื่องหมาย -"*) — เล่มจริงพิมพ์ "BONCHON'S" (ตรง) ข้อมูลอนุมัติเป็น "BONCHON’S" (โค้ง)
_SINGLE_QUOTE_VARIANTS = re.compile('[\u2018\u2019\u201A\u201B\u02BC\u0060\u00B4\u2032]')
_DOUBLE_QUOTE_VARIANTS = re.compile('[\u201C\u201D\u201E\u201F\u2033]')


def fold_dashes(s):
    """แทนขีดทุกแบบด้วยขีดสั้น "-" (U+002D) และอัญประกาศทุกแบบด้วยตัวตรง ' " (อัปเดต 1.12.2)"""
    s = _DASH_VARIANTS.sub('-', s or '')
    return _DOUBLE_QUOTE_VARIANTS.sub('"', _SINGLE_QUOTE_VARIANTS.sub("'", s))


# ---------- ตัวสะกดไทยครบทุกตัว (ใช้ "ตัดสิน" ว่าเล่มสะกดตรงหรือไม่) ----------
# norm() ข้างบนตัดวรรณยุกต์ สระบน-ล่าง การันต์ทิ้ง และมอง ำ เป็น า เพราะ PDF ทำตัวเล็กพวกนี้หายหรือสลับที่บ่อย
# จึงใช้ "หา" ข้อความได้ดี (หัวข้อ ส่วนของเล่ม บรรทัดที่จะยกมาแสดง) แต่ใช้ตัดสินไม่ได้ — เจ้าหน้าที่สั่ง
# 6 ต.ค. 2569 ว่าเล่มพิมพ์ "นา" ที่ควรเป็น "นำ" (หรือกลับกัน) คือสะกดผิด ต้องเป็นสีแดง รวมถึงวรรณยุกต์
# ตัวเทียบชุดนี้จึงคงทุกตัวไว้ (สระอำทุกแบบนับเป็นสระอำผ่าน fold_sara_am · ตัวเล็กบน/ล่างของตัวอักษรเดียวกัน
# เรียงลำดับมาตรฐานก่อน เพราะไฟล์เก็บลำดับต่างกันได้ทั้งที่ตาเห็นเหมือนกัน เช่น "ท่ี" กับ "ที่")
# ใช้เฉพาะจุดที่ "ตัดสินว่าตรงหรือไม่" ส่วนการหาตำแหน่งยังใช้ norm() — ถ้าหาด้วยตัวเทียบนี้ หัวข้อที่ฟอนต์ทำ
# วรรณยุกต์หายจะหาไม่เจอ แล้วเกิดข้อ "ไม่พบ" ต่อกันเป็นพรวนทั้งเล่ม
_SPELLING_CHAR = re.compile('[A-Z0-9ก-๙]')
_UNIT_SEP = chr(0)


def _mark_rank(mark):
    """ลำดับมาตรฐานของตัวเล็กบน/ล่างบนตัวอักษรเดียวกัน: สระ (รวมไม้ไต่คู้ นิคหิต) → วรรณยุกต์ → การันต์"""
    return (_MARK_ORDER.get(mark, 0), mark)


def _spelling_units(text, keep_case=False, keep_dash=False):
    """ตัวอักษรทีละตัวพร้อมตัวเล็กบน/ล่างของมัน (เรียงลำดับมาตรฐาน)

    ถอดตัวเล็กบน/ล่างออกแล้วแทน ำ ด้วย า จะได้ norm(text) พอดี — คือ "ตำแหน่ง" เดียวกับที่ norm() หาเจอ
    keep_dash=True นับขีดกลางเป็นตัวอักษรหนึ่งตัว (ขีดทุกแบบเป็นตัวเดียวกัน) — ใช้กับชื่อนักศึกษา (อัปเดต 2.4)
    """
    units = []
    folded = fold_sara_am(fold_dashes(text) if keep_dash else text)
    for ch in (folded if keep_case else folded.upper()):
        if _TH_MARKS.match(ch):
            if units:
                units[-1].append(ch)
        elif keep_dash and ch == '-':
            units.append([ch])
        elif _SPELLING_CHAR.match(ch.upper()):
            units.append([ch])
    return [unit[0] + ''.join(sorted(unit[1:], key=_mark_rank)) for unit in units]


def spelling_key(text, keep_dash=False):
    """ตัวเทียบ "สะกดตรงทุกตัวอักษร" — เหมือน norm() แต่คง ำ และตัวเล็กบน/ล่างไว้ (ดูหัวข้อข้างบน)

    คั่นทุกตัวด้วยตัวแบ่งหน่วย การค้นข้อความย่อย (spelled_in) จึงตรงขอบตัวอักษรเสมอ — "ย" ไม่ไปตรงกับ "ย่"
    """
    units = _spelling_units(text, keep_dash=keep_dash)
    return _UNIT_SEP + _UNIT_SEP.join(units) + _UNIT_SEP if units else ''


def same_spelling(a, b, keep_dash=False):
    """สองข้อความสะกดตรงกันทุกตัวอักษร (ไม่สนช่องว่าง/วรรคตอน/ตัวพิมพ์เล็ก-ใหญ่ เหมือน norm() · keep_dash = ขีดต้องตรงด้วย)"""
    return spelling_key(a, keep_dash) == spelling_key(b, keep_dash)


def spelled_in(needle, haystack, keep_dash=False):
    """needle อยู่ใน haystack โดยสะกดตรงทุกตัวอักษร — ตัวตัดสินแทน norm(needle) in norm(haystack) · keep_dash = ขีดต้องตรงด้วย"""
    return spelling_key(needle, keep_dash) in spelling_key(haystack, keep_dash)


def marks_only_difference(a, b):
    """ตัวอักษรครบตรงกันทุกตัว ต่างเฉพาะวรรณยุกต์ สระบน-ล่าง การันต์ หรือ ำ กับ า"""
    return norm(a) == norm(b) and not same_spelling(a, b)


_MARK_RUN = re.compile(_TH_MARKS.pattern + '{2,}')
# ช่องว่างตามด้วยสระที่ขึ้นต้นคำไม่ได้ (ะ า ำ ๅ) หรือตัวเล็กบน/ล่าง ไม่มีในข้อความไทยที่อ่านถูก — เป็นร่องรอยว่า
# ระบบอ่านบรรทัดนั้นเพี้ยน เช่นฟอนต์ที่เก็บวงกลมของ ำ เป็นช่องว่างจริง ("บทน า") ตัวสะกดระดับวรรณยุกต์/สระ
# ของข้อความนั้นจึงเชื่อไม่ได้ (ดู Report.add) — ไม่รวม ๆ ซึ่งราชบัณฑิตยสถานให้เว้นวรรคหน้า ("ต่าง ๆ")
_READ_DEFECT = re.compile('[ ][ะาำๅ' + _TH_MARKS.pattern[1:-1] + ']')


def _has_read_defect(text):
    return bool(_READ_DEFECT.search(soft(text)))


def _canonical_marks(text):
    """เรียงตัวเล็กบน/ล่างที่ติดกันเป็นลำดับมาตรฐาน โดยไม่แตะอย่างอื่น (ใช้ก่อนชี้จุดต่างให้คนอ่าน)"""
    return _MARK_RUN.sub(lambda m: ''.join(sorted(m.group(0), key=_mark_rank)), text or '')


def _page_text(page):
    """ดึงข้อความหน้า PDF โดยจัดลำดับสระบน/ล่างและวรรณยุกต์ไทยให้ถูกต้อง

    pdfplumber.extract_text() เรียงอักขระตามพิกัด x ทำให้ combining mark ของไทย
    (สระบน-ล่าง/วรรณยุกต์/การันต์) หลุดไปอยู่หลังพยัญชนะตัวถัดไป เช่น "วิจัย"→"วิจยั",
    "อภิปราย"→"อภปิราย" ทำให้ข้อความที่แสดงในรายงานอ่านไม่ออก (แม้ผลตัดสินยังถูก
    เพราะ norm() ตัดวรรณยุกต์ทิ้งก่อนเทียบ)

    อาศัยข้อเท็จจริงว่า combining mark ถูกวาดต่อท้ายพยัญชนะฐานทันที จึงมี x0 ≈ x1
    ของฐานเสมอ → ผูก mark กลับเข้ากับฐานที่ขอบขวา (x1) ใกล้ x0 ของ mark ที่สุด
    แล้วประกอบใหม่เรียงตามพิกัด x  หน้าที่ไม่มี chars (หน้าภาพ/สแกน) คืน extract_text()
    """
    real_font_names(page)                      # อัปเดต 2.8.2: ชื่อฟอนต์จริงก่อนอ่านตัวอักษร
    chars = getattr(page, 'chars', None)
    if not chars:
        return page.extract_text() or ''
    out_lines = []
    for row in _group_into_lines(_thai_chars(chars, _fonts_missing_sara_aa(page),
                                             _outline_glyph_codes(page))):
        line = _compose_thai_line(row)
        if line:
            out_lines.append(line)
    return '\n'.join(out_lines)


# ความสูงสูงสุดที่ถือว่าอักขระยังอยู่ "บรรทัดเดียวกัน" — ระยะบรรทัดจริงของเล่มห่างกัน
# 13-18 pt ส่วนสองคอลัมน์ในแถวเดียวกันเยื้องกันไม่ถึง 2 pt ค่านี้จึงแยกสองอย่างได้ชัด
_LINE_TOLERANCE = 3.0

# ตัวห้อย/ตัวยก (เช่น เลข 2 ของ CO2) วางต่ำหรือสูงกว่าบรรทัดเกิน 3 pt และ **ฟอนต์เล็กลง**
# ถ้าใช้ค่าเดียวกับบรรทัดปกติ มันจะกลายเป็นคนละบรรทัด แล้วถูกเรียงตามลำดับบนลงล่าง
# ไปต่อท้ายบรรทัดถัดไป — เล่มจริง 6237391 EGCH/M (ก.ย. 2569) หน้าลงนามเป็นแบบนี้
#
#   top=148.8 size=14  "BIOMETHANE FUEL FROM BIOGAS VIA  METHANATION"   <- ช่องว่างที่ CO2 ควรอยู่
#   top=153.1 size=9   "CO2"                                            <- ตัวห้อย ต่ำลง 4.3 pt
#
# ระบบจึงอ่านได้เป็น "...VIA METHANATION" แล้วตามด้วย "CO2" คนละบรรทัด ทำให้ฟ้องว่า
# ขาด "CO2" และมี "CO2" เกินมาพร้อมกัน ทั้งที่เล่มพิมพ์ถูกต้อง (เจ้าหน้าที่แจ้ง
# "มันก็คือ CO2 เหมือนกันนั่นแหละ")
#
# ผ่อนเฉพาะอักขระที่ฟอนต์เล็กกว่าบรรทัดอย่างชัดเจน จึงไม่กระทบการแยกบรรทัดปกติ
# (บรรทัดจริงห่างกัน 13-18 pt ซึ่งเกินค่านี้อยู่มาก)
_SUBSCRIPT_TOLERANCE = 7.0
_SUBSCRIPT_SIZE_RATIO = 0.85


def _char_line_y(c):
    """ตำแหน่งแนวตั้งที่ใช้จัดบรรทัด = เส้นฐาน (baseline) ของตัวอักษร ถ้าไฟล์บอกได้ ไม่งั้นใช้ขอบบน (top)

    ขอบบนของแต่ละตัวมาจากความสูงของฟอนต์ ฟอนต์ย่อยคนละชุดบนบรรทัดเดียวกันจึงได้ขอบบนต่างกัน — เล่มจริง (5 พ.ย. 2569)
    ตัวเลขและจุลภาคใช้ฟอนต์ย่อยอีกชุด ขอบบนสูงกว่าอักษรไทย 4-6 pt ทั้งที่เส้นฐานเท่ากันทุกตัว:

        "บทที่"  top 78.0  baseline 87.7
        "1"      top 72.5  baseline 87.7      <- เดิมแยกเป็นอีกบรรทัด หาบทที่ 1 ไม่เจอ

    ระบบจึงแยก "บทที่" กับ "1" "205" กับ "หน้า" จุลภาคกับชื่อกรรมการ ออกเป็นคนละบรรทัด แล้วแจ้งผิด 10 จาก 14 ข้อ
    เส้นฐาน = page height - matrix[5] (pdfplumber เก็บ matrix ของทุกตัว) ใช้เฉพาะตัวที่ตั้งตรง ตัวหมุน (ป้ายเลขหน้าแนวตั้ง)
    เส้นฐานไม่ได้บอกตำแหน่งแนวตั้งของบรรทัด จึงใช้ขอบบนเหมือนเดิม
    """
    matrix = c.get('matrix')
    if matrix and c.get('upright', True) and 'y0' in c and 'bottom' in c:
        return float(c['bottom']) + float(c['y0']) - float(matrix[5])
    return float(c['top'])


def _group_into_lines(chars):
    """จัดอักขระเป็นบรรทัดด้วย "ระยะห่างจริง" ไม่ใช่ช่องตายตัว

    ของเดิมใช้ round(top / 3.0) เป็นกุญแจ ซึ่งมีขอบช่องตายตัว อักขระที่ห่างกันแค่
    0.5 pt จึงตกคนละช่องได้ถ้าบังเอิญคร่อมขอบพอดี — หน้าลงนามเล่มจริง (ก.ย. 2569)
    ชื่อสองคอลัมน์อยู่แถวเดียวกัน (top 283.4 กับ 283.9) แต่ถูกแยกเป็นสองบรรทัด

        First Name Last name,          <- ช่องชื่อนักศึกษา (คอลัมน์ซ้าย)
        Chayanan Sittibusaya,          <- ประธานกรรมการ (คอลัมน์ขวา)
        Candidate MD.                  <- ป้ายสองคอลัมน์ รวมกันถูกต้อง

    บรรทัดเหนือคำว่า Candidate จึงกลายเป็นชื่อของคอลัมน์ขวา ระบบเลยรายงานว่า
    "ชื่อนักศึกษาในเล่มเขียนว่า Chayanan Sittibusaya" ทั้งที่ช่องนั้นเป็น placeholder
    ที่ยังไม่ได้กรอก ("First Name Last name")

    เทียบระยะกับ "ตัวแรกของบรรทัด" ไม่ใช่ตัวก่อนหน้า เพื่อไม่ให้บรรทัดยาวไหลไปเรื่อย ๆ
    ทีละ 3 pt จนกลืนบรรทัดถัดไป · ระยะวัดที่เส้นฐาน ไม่ใช่ขอบบน (ดู _char_line_y)
    """
    lines, start, start_size = [], None, 0.0
    for c in sorted(chars, key=lambda c: (_char_line_y(c), float(c['x0']))):
        top = _char_line_y(c)
        size = float(c.get('size') or 0)
        # ตัวห้อย/ตัวยกของสูตรเคมี: ฟอนต์เล็กกว่าบรรทัดชัดเจน และเยื้องไม่เกินหนึ่งช่วงสั้น ๆ
        subscript = (start is not None and start_size
                     and size and size <= start_size * _SUBSCRIPT_SIZE_RATIO
                     and top - start <= _SUBSCRIPT_TOLERANCE)
        if start is None or (top - start > _LINE_TOLERANCE and not subscript):
            lines.append([])
            start, start_size = top, size
        lines[-1].append(c)
    return lines


_CID_GLYPH = re.compile(r'\(cid:\d+\)')
# ฟอนต์สูตรคณิตศาสตร์ (Cambria Math ฯลฯ) — x̄ ในตารางสถิติวาดด้วย glyph ที่ไม่มีรหัสยูนิโค้ด ("(cid:1876)") กับขีดบน
# ที่กว้างศูนย์ ดูเหมือนฟอนต์เพี้ยนทุกประการ แต่ไม่ใช่ข้อความไทย จึงไม่ทำให้อ่านวรรณยุกต์ผิด
_MATH_FONT = re.compile(r'math', re.I)


def font_damage_score(page, text=None):
    """หน้านี้มีร่องรอยว่า "ฟอนต์ในไฟล์บอกอักขระผิด" กี่ตัว — 0 = ปกติ

    สองสัญญาณที่ฟันธงได้ ไม่ใช่การเดา

    1. อักขระกว้างศูนย์ที่ไม่ใช่สระ/วรรณยุกต์ — ฟอนต์ map วรรณยุกต์ไปเป็นตัวอักษรอื่น
       (ดูเหตุผลเต็มใน _thai_chars ซึ่งทิ้งอักขระพวกนี้ก่อนประกอบข้อความอยู่แล้ว)
    2. (cid:N) — pdfminer หาคำแปลของ glyph นั้นไม่ได้เลย

    วัดกับเล่มจริง 6 เล่ม: เล่มที่ถูกต้อง 4 เล่มได้ 0 ทุกหน้า ไม่มี false positive เลย
    ส่วนเล่มที่ฟอนต์เพี้ยนจับได้ทั้งสองเล่ม (เล่มหนึ่ง 38 หน้า อีกเล่ม 9 หน้า) ตรงกับ
    หน้าที่ตรวจด้วยตาแล้วพบว่าเพี้ยนจริง

    สองอย่างที่ไม่นับ เพราะไม่ทำให้อ่านข้อความไทยผิด (เดิมนับ เล่มจริงสองเล่ม ต.ค. 2569 ขึ้นว่าฟอนต์เพี้ยน
    119 หน้า และ 4 หน้า ทั้งที่อ่านได้ครบ แล้วข้อสะกดผิดระดับวรรณยุกต์ของเล่มนั้นถูกลดเป็นส้มทั้งหมด)
    - รหัส PUA ของฟอนต์ไทย (วรรณยุกต์ตัวต่ำ/เยื้องซ้าย) — แปลงกลับได้ตรงตัว (thai_text.fix_thai_pua)
    - อักขระจากฟอนต์สูตรคณิตศาสตร์ (x̄ ในตารางสถิติ ดู _MATH_FONT)
    """
    bad = formula_cids = page_cids = 0
    real_font_names(page)                      # อัปเดต 2.8.2: ฟอนต์สูตรคณิตศาสตร์ที่ไฟล์ซ่อนชื่อ (CIDFont+F8 = Cambria Math)
    # รหัสของฟอนต์ TH Sarabun New ที่ถอดกลับได้ตรงตัว (อัปเดต 1.12.1) และวรรณยุกต์ของ TH SarabunPSK / Cordia New ที่ถอด
    # จากรูปร่าง glyph ได้ (อัปเดต 1.24) ไม่ใช่ร่องรอยฟอนต์เพี้ยน
    for c in _decode_outline_glyphs(_decode_sarabun_cids(getattr(page, 'chars', None) or []),
                                      _outline_glyph_codes(page)):
        t = fix_thai_pua(c.get('text'))
        wide = float(c.get('x1', 0)) - float(c.get('x0', 0)) >= 0.5
        if _MATH_FONT.search(c.get('fontname') or ''):
            formula_cids += bool(wide and _CID_GLYPH.fullmatch(t))
            continue
        if not t or t == ' ' or _TH_MARKS.match(t):
            continue
        if not wide:
            bad += 1
        elif _CID_GLYPH.fullmatch(t):
            page_cids += 1
    # ข้อความทั้งหน้า (_page_text) ไม่มีรหัส (cid:N) แล้วตั้งแต่ 5 พ.ย. 2569 (ดู _readable_cid_glyphs) จึงนับจากตัวอักษรของหน้า
    # ข้อความที่ส่งมายังนับได้เหมือนเดิม ใช้ค่าที่มากกว่า ไม่บวกกัน เพราะเป็นรหัสชุดเดียวกัน
    return bad + max(page_cids, len(_CID_GLYPH.findall(text or '')) - formula_cids)


# ฟอนต์ไทยในเล่มที่ตาราง ToUnicode เหลื่อมช่อง ทำให้สระ า กลายเป็น ำ ทั้งเล่ม
# เล่มจริงเล่มหนึ่ง (7 ต.ค. 2569) ฟอนต์ย่อย BrowalliaNew ที่ Word ฝังมาเขียนไว้ว่า
#
#     <00B3> <00B4> <0E30>            ะ ั                 <- ถูก
#     <00B5> <0E33>                   า -> ำ              <- ผิด ต้องเป็น 0E32
#     <00CD> <00CE> [<0E4C> <0020>]   ์ ํ -> ช่องว่าง      <- ผิด ต้องเป็น 0E4D
#
# (ลำดับจริงของฟอนต์คือ ะ ั า ำ ิ ... ตัวเขียนตารางข้ามช่องที่ไม่ได้ใช้แล้วเลื่อนค่าตามมา)
# นิคหิตที่กลายเป็นช่องว่าง _thai_chars ซ่อมอยู่แล้ว ครึ่งบนของ ำ จึงยังมา ส่วนสระ า
# ที่กลายเป็น ำ ยังไม่มีใครซ่อม ระบบจึงอ่าน "ทำนายการ" ได้ "ทำนำยกำร" และตัวตัดสิน
# การสะกด (spelling_key 6 ต.ค. 2569) แยก ำ กับ า ออกจากกัน เล่มที่พิมพ์ถูกจึงถูกฟ้องว่า
# ชื่อเรื่องและชื่อนักศึกษาไม่ตรงข้อมูลอนุมัติ
_SARA_AA, _SARA_AM = 'า', 'ำ'
# จำนวนอักษรไทยในตารางที่ถือว่า "ฟอนต์นี้ใช้พิมพ์ข้อความไทยจริง ไม่ใช่คำสองสามคำ"
# ฟอนต์ย่อยมีแต่ glyph ที่เล่มใช้จริง เอกสารไทยที่ใช้อักษรไทยหลากหลายถึงขนาดนี้
# แล้วไม่ใช้สระ า เลยไม่มี — ตารางที่ "ไม่มี า แต่มี ำ" จึงเป็นหลักฐานว่า map ผิด
# ไม่ใช่การเดาจากสถิติของข้อความในหน้า
_THAI_SUBSET_MIN = 20
# อักษรไทยทุกชนิดรวมสระ วรรณยุกต์ เลขไทย — ใช้นับความกว้างของตารางฟอนต์เท่านั้น
# ตั้งชื่อแยกจาก _THAI_LETTER และ _THAI_CONSONANT ที่ประกาศข้างล่าง ชื่อซ้ำกันตัวหลัง
# จะทับตัวแรกเงียบ ๆ แล้วตัวที่เคยถูกใช้ไปตัดสินอย่างอื่นจะเปลี่ยนความหมายไป
_THAI_IN_FONT_TABLE = re.compile('[ก-๙]')


def _fonts_missing_sara_aa(page):
    """ชื่อฟอนต์บนหน้านี้ที่ตาราง ToUnicode ไม่มีสระ า เลยแต่มี ำ (ดูหัวข้อข้างบน)

    อ่านจากตารางของฟอนต์เอง ไม่ใช่จากข้อความที่อ่านได้ หน้าที่ข้อความสั้นจนไม่มี
    สระ า จึงไม่ถูกตัดสินผิด และฟอนต์อื่นบนหน้าเดียวกันไม่ถูกแตะ

    อ่านตารางไม่ได้ (pdfminer เปลี่ยน API / ฟอนต์ไม่มี ToUnicode) = คืนเซตว่าง
    แล้วอ่านแบบเดิม ดีกว่าซ่อมด้วยข้อมูลที่ไม่ครบ
    """
    real = real_font_names(page)              # อัปเดต 2.8.2: คืนชื่อแบบเดียวกับ fontname ของตัวอักษร
    try:
        from io import BytesIO
        from pdfminer.cmapdb import CMapParser, FileUnicodeMap
        from pdfminer.pdftypes import resolve1, stream_value
        table = resolve1((getattr(page, 'page_obj', None).resources or {}).get('Font'))
        items = list((table or {}).values())
    except Exception:
        return frozenset()
    missing, fine = set(), set()
    for ref in items:
        try:
            spec = resolve1(ref) or {}
            name = getattr(resolve1(spec.get('BaseFont')), 'name', None)
            name = real.get(name, name)
            if not name or 'ToUnicode' not in spec:
                continue
            table_map = FileUnicodeMap()
            CMapParser(table_map,
                       BytesIO(stream_value(spec['ToUnicode']).get_data())).run()
            letters = {ch for value in table_map.cid2unichr.values() for ch in value
                       if _THAI_IN_FONT_TABLE.match(ch)}
        except Exception:
            continue
        if (len(letters) >= _THAI_SUBSET_MIN
                and _SARA_AM in letters and _SARA_AA not in letters):
            missing.add(name)
        else:
            fine.add(name)
    # ชื่อฟอนต์ซ้ำกันสองตัวบนหน้าเดียว (map ต่างกัน) = พิสูจน์ไม่ได้ว่าตัวไหนเป็นตัวไหน
    # จาก fontname ของ char จึงไม่แตะทั้งคู่
    return frozenset(missing - fine)


# glyph ที่ไฟล์ไม่บอกว่าเป็นอักษรอะไร (ฟอนต์ไม่มีตาราง ToUnicode) pdfplumber ส่งออกมาเป็นรหัส "(cid:N)" — ไม่ใช่ข้อความในเล่ม
# เล่มจริง 5 พ.ย. 2569 ได้แดงผิด 2 ข้อจากรหัสตัวเดียว "COMMITTEE:(cid:3)WANG ..." (ระบบเห็นวงเล็บในรหัสเป็นสาขาวิชา
# และ "cid" ตัวเล็กเป็นส่วนของชื่อ) และเส้นประหน้าลงนามเป็นรหัสเดียวกันเรียงยาว ระบบหาแถวเส้นประไม่เจอ จึงนับกรรมการไม่ได้
_UNREADABLE_GLYPH = '\ufffd'
_LEADER_GLYPH = '…'
_LEADER_RUN_MIN = 4
# รหัสอ่านไม่ได้ที่ไม่ได้อยู่ระหว่างตัวอักษร (ติดช่องว่าง เครื่องหมาย หรือขอบบรรทัด) = ช่องว่างระหว่างคำ
_GLYPH_BETWEEN_WORDS = re.compile('(?<!\\w)\ufffd+|\ufffd+(?!\\w)')


# ฟอนต์ TH Sarabun New ที่ฝังมาโดยตาราง ToUnicode ไม่ครบ (อัปเดต 1.12.1 เล่มจริง 25 พ.ย. 2569 เจ้าของ "แจ้งว่าไม่พบภาคผนวก
# จริงๆมีนะ") — ภาคผนวกที่คัดแบบฟอร์มมาวางใช้ฟอนต์ย่อยชุดนี้ อักษรไทยออกมาเป็นรหัส "(cid:N)" ทั้งหัวข้อ "ภาคผนวก ก" ระบบจึงหาไม่เจอ
# N = เลข glyph ของฟอนต์ต้นฉบับ (ฟอนต์ย่อยคงเลขเดิม) ตารางนี้ได้จากลำดับ glyph ของ TH Sarabun New ทั้ง 4 แบบ (ปกติ หนา เอียง
# หนาเอียง ลำดับเดียวกันทุกตัว): ชื่อ glyph uni0E01 ... และรูปสำรอง (uni0E48.alt1 = ไม้เอกตัวต่ำ ฯลฯ) ใช้อักษรจริงตัวเดียวกัน
# 496 = space · ไม่ได้ใช้เลื่อนค่าคงที่ เพราะลำดับ glyph กระโดดที่ ฿ (272) และรูปสำรองอยู่ช่วง 342-370
_SARABUN_NEW_GLYPHS = {
    96: '\u0e33', 99: '\u0e4e', 214: '\u0e01', 215: '\u0e02', 216: '\u0e03', 217: '\u0e04', 218: '\u0e05',
    219: '\u0e06', 220: '\u0e07', 221: '\u0e08', 222: '\u0e09', 223: '\u0e0a', 224: '\u0e0b', 225: '\u0e0c',
    226: '\u0e0d', 227: '\u0e0e', 228: '\u0e0f', 229: '\u0e10', 230: '\u0e11', 231: '\u0e12', 232: '\u0e13',
    233: '\u0e14', 234: '\u0e15', 235: '\u0e16', 236: '\u0e17', 237: '\u0e18', 238: '\u0e19', 239: '\u0e1a',
    240: '\u0e1b', 241: '\u0e1c', 242: '\u0e1d', 243: '\u0e1e', 244: '\u0e1f', 245: '\u0e20', 246: '\u0e21',
    247: '\u0e22', 248: '\u0e23', 249: '\u0e24', 250: '\u0e25', 251: '\u0e26', 252: '\u0e27', 253: '\u0e28',
    254: '\u0e29', 255: '\u0e2a', 256: '\u0e2b', 257: '\u0e2c', 258: '\u0e2d', 259: '\u0e2e', 260: '\u0e2f',
    261: '\u0e30', 262: '\u0e31', 263: '\u0e32', 264: '\u0e33', 265: '\u0e34', 266: '\u0e35', 267: '\u0e36',
    268: '\u0e37', 269: '\u0e38', 270: '\u0e39', 271: '\u0e3a', 272: '\u0e3f', 273: '\u0e40', 274: '\u0e41',
    275: '\u0e42', 276: '\u0e43', 277: '\u0e44', 278: '\u0e45', 279: '\u0e46', 280: '\u0e47', 281: '\u0e48',
    282: '\u0e49', 283: '\u0e4a', 284: '\u0e4b', 285: '\u0e4c', 286: '\u0e4d', 287: '\u0e4e', 288: '\u0e4f',
    289: '\u0e50', 290: '\u0e51', 291: '\u0e52', 292: '\u0e53', 293: '\u0e54', 294: '\u0e55', 295: '\u0e56',
    296: '\u0e57', 297: '\u0e58', 298: '\u0e59', 299: '\u0e5a', 300: '\u0e5b', 342: '\u0e10', 343: '\u0e34',
    344: '\u0e35', 345: '\u0e36', 346: '\u0e37', 347: '\u0e48', 348: '\u0e49', 349: '\u0e4a', 350: '\u0e4b',
    351: '\u0e4c', 352: '\u0e48', 353: '\u0e49', 354: '\u0e4a', 355: '\u0e4b', 356: '\u0e4c', 357: '\u0e0d',
    358: '\u0e31', 359: '\u0e4d', 360: '\u0e47', 361: '\u0e48', 362: '\u0e49', 363: '\u0e4a', 364: '\u0e4b',
    365: '\u0e4c', 366: '\u0e38', 367: '\u0e39', 368: '\u0e3a', 369: '\u0e0f', 370: '\u0e2c', 496: ' ',
    497: '\u0e4f', 498: '\u0e24', 499: '\u0e26', 500: '\u0e0e',
}
_SARABUN_NEW_FONT = re.compile(r'(?:^|\+)THSarabunNew', re.I)
_CID_NUMBER = re.compile(r'\(cid:(\d+)\)')
# ตัดสินต่อฟอนต์ย่อย (ชื่อฟอนต์มีรหัส subset นำหน้า) — รหัสที่อ่านไม่ได้ของฟอนต์ย่อยนี้ต้องอยู่ในตารางเกือบทั้งหมด
# ฟอนต์ย่อยที่เรียงเลข glyph ใหม่ (1, 2, 3, ...) ตกเกณฑ์นี้เอง จึงไม่ถอดผิดเป็นอักษรไทยมั่ว ๆ · ไม่แตะอักษรที่ไฟล์บอกได้แล้ว
# (อักษรละตินมีเครื่องหมายอย่าง "Thomé" ในบรรณานุกรมเป็นอักษรที่อ่านได้ ไม่ใช่รหัส จึงไม่ถูกถอด)
_SARABUN_MIN_GLYPHS = 3
_SARABUN_IN_TABLE = 0.9


def _sarabun_glyph_fonts(chars):
    """ชื่อฟอนต์ย่อย TH Sarabun New ที่ใช้เลข glyph เดิมของฟอนต์ต้นฉบับ — ตัดสินจากรหัส (cid:N) บนหน้า (เกณฑ์ของอัปเดต 1.12.1)"""
    ids_by_font = {}
    for c in chars:
        m = _CID_NUMBER.fullmatch(c.get('text') or '')
        if m:
            ids_by_font.setdefault(c.get('fontname') or '', []).append(int(m.group(1)))
    return {font for font, ids in ids_by_font.items()
            if _SARABUN_NEW_FONT.search(font) and len(ids) >= _SARABUN_MIN_GLYPHS
            and sum(i in _SARABUN_NEW_GLYPHS for i in ids) >= _SARABUN_IN_TABLE * len(ids)}


def _decode_sarabun_cids(chars):
    """ถอดรหัส (cid:N) ของฟอนต์ย่อย TH Sarabun New ที่ไม่มี ToUnicode กลับเป็นอักษรไทย (อัปเดต 1.12.1)"""
    fonts = _sarabun_glyph_fonts(chars)
    if not fonts:
        return chars
    out = []
    for c in chars:
        m = _CID_NUMBER.fullmatch(c.get('text') or '')
        if m and c.get('fontname') in fonts and int(m.group(1)) in _SARABUN_NEW_GLYPHS:
            out.append({**c, 'text': _SARABUN_NEW_GLYPHS[int(m.group(1))]})
        else:
            out.append(c)
    return out


# ---- วรรณยุกต์ที่ฟอนต์ย่อยส่งออกมาเป็นอักษรละติน/รหัสกว้างศูนย์ (อัปเดต 1.24 เจ้าของ "ทำแบบ ก" 3 ธ.ค. 2569) ----
# เล่มจริง (PDF จาก macOS) ฟอนต์ย่อย TH SarabunPSK / Cordia New ตาราง ToUnicode ไม่มีรูปสำรองของวรรณยุกต์ (ตัวต่ำ/เยื้องซ้าย)
# pdfminer จึงส่งรหัสไบต์ออกมาเป็นอักษรละติน ("ค%น" "ต7า" "หนึ/ง") หรือ "(cid:150)" แล้ว _thai_chars ทิ้งไป ข้อความขาดวรรณยุกต์
# ทั้งเล่ม ข้อสะกดระดับวรรณยุกต์จึงลดเป็นส้มทั้งเล่ม — รหัสต่างกันทุกฟอนต์ย่อย (เลข glyph เรียงใหม่ ไม่มีชื่อ glyph ไม่มีตาราง post)
# สิ่งเดียวที่ฟันธงได้คือรูปร่าง glyph ในฟอนต์ที่ฝังมา: ตรงกับ glyph ของฟอนต์ต้นฉบับทุกจุด = glyph ตัวเดียวกัน
# _THAI_FONT_OUTLINES = รูปร่าง (sha1 ของจุดขอบ/จุดบนเส้น/พิกัด) ของ glyph ใน TH SarabunPSK 4 แบบ และ Cordia New 4 แบบ
#   - สระบน-ล่างและวรรณยุกต์ทุกรูป: รูปปกติ รูปสำรองที่มีรหัส PUA (uni0E49.alt2 = U+F70B ฯลฯ) และรูปสำรองไม่มีชื่อของ Cordia
#     ที่ตาราง GSUB แทนจาก ่ ้ ๊ ๋ ์ (glyph00201-205)
#   - รูปสำรองอื่นที่ไม่มีรหัสของตัวเอง: รหัส PUA (ญ ฐ ไม่มีเชิง U+F70F / U+F700) และที่ตาราง GSUB แทนจากตัวที่มีรหัส
#     (เลขรูปสำรองของ Cordia glyph00346-349 แทน 2-5) · glyph ปกติไม่อยู่ในตาราง (ToUnicode มีรหัสของมันอยู่แล้ว)
# ถอดเมื่อ (1) ตัวกว้างศูนย์ที่ตามหลังอักษรไทยบนบรรทัดเดียวกัน และรูปร่างเป็นสระ/วรรณยุกต์ หรือ (2) pdfminer ไม่มีคำแปลเลย
# ("(cid:N)" — เดิมอ่านไม่ได้อยู่แล้ว ถอดแล้วไม่เสียอะไร) · "(cid:N)" ของ glyph ที่ไม่มีเส้นขอบ หรือรหัสที่ไม่มีใน cmap = ช่องว่าง
# ฟอนต์อื่น/รูปร่างไม่ตรง = ไม่แตะ
# อัปเดต 1.25.5 (เจ้าของ "Fix both" 4 ธ.ค. 2569): Browallia New ที่ Word ฝังมา ToUnicode ชี้วรรณยุกต์/การันต์/เลขไปที่ตัวละติน
# ("เพื?อ" "ที*ปรึกษา" "ซํKา" "ลิขสิทธิ^" ปีบนปก "Z[\]") รหัสต่างกันทุกฟอนต์ย่อย — ถอดด้วยรูปร่างเหมือนกัน · เลข 0-9 ถอดได้ทุกที่
# (ตัวเลขกว้างจริง ไม่ใช่ตัวกว้างศูนย์) แต่เฉพาะเมื่อรหัสอื่นในฟอนต์เดียวกันไม่ได้ข้อความเดียวกัน: เล่มจริงเลข 9 กับขีด "–" จริงออกมาเป็น
# "–" ทั้งคู่และกว้างเท่ากัน แยกไม่ได้ = ไม่แตะ
_OUTLINE_FONT = re.compile(r'(?:^|\+)(?:THSarabunPSK|CordiaNew|BrowalliaNew|BrowalliaUPC)(?:[-,]|$)', re.I)
_THAI_FONT_OUTLINES = {
    '2d95aab32cee87a4': '\u0030', 'a3515d38a38598f8': '\u0030', 'd4345557a0e277e4': '\u0030',
    'f561a893a981f9c5': '\u0030', '202d0e252884ce25': '\u0031', '879ca5a9b2473ee8': '\u0031',
    'bbfa358f0711dc8a': '\u0031', 'ef5b159b6403325e': '\u0031', '291916c186b20984': '\u0032',
    '9050e0d96e4ca64f': '\u0032', 'b4b7fc6d47bd1f07': '\u0032', 'bab8eaa649abe8b2': '\u0032',
    '1caa648a9f861767': '\u0033', '42fa1117e598d146': '\u0033', '8ec332db595315db': '\u0033',
    'e077fac1580278c3': '\u0033', '169bde9d6f3ad287': '\u0034', '5fd94ea32560a6f6': '\u0034',
    '769d3d5846bd5cd9': '\u0034', 'f787420ce624464a': '\u0034', '2bc37a8ee14b4dd8': '\u0035',
    '4ced32580b5f40a4': '\u0035', '9eea67a7647fe465': '\u0035', 'b931ca7117a6cc0b': '\u0035',
    '14aa4c4c204e3723': '\u0036', '3ea18ac0f6afd7a5': '\u0036', '681bd65e97042840': '\u0036',
    'c8435c5008801e5b': '\u0036', '78fc4a041ca3c8cd': '\u0037', 'aa43f301a5fb9c0f': '\u0037',
    'd9fed4356b8817b4': '\u0037', 'f1e97513cc1306ce': '\u0037', '1ad16e783ae1f210': '\u0038',
    '5f6d8ebdfa5ea60b': '\u0038', '8374bcacb163ff9c': '\u0038', 'd652a3c3db398bd2': '\u0038',
    '01b1a0eaa9b1176a': '\u0039', '43241189de1706bd': '\u0039', '6d146b8635f6e1a4': '\u0039',
    'be8f31b611247255': '\u0039', '36bfde0d8d30261d': '\u0e0d', '5d6a4c38c4f993f5': '\u0e0d',
    '5fdeb24dba3b54f1': '\u0e0d', '6d7a1299a8fde5fb': '\u0e0d', '769dccae5e32edd7': '\u0e0d',
    '7ddacebadf4b1b32': '\u0e0d', 'bf574b9e9e7e6f99': '\u0e0d', 'd221f2cbed11c310': '\u0e0d',
    '375b0fba45c2ac98': '\u0e10', '4de67df547ba5b59': '\u0e10', '4fc195546a65f8ae': '\u0e10',
    'b6cd7634568d79a7': '\u0e10', 'c7dd6afcb9eea929': '\u0e10', 'd03cbc91b379b405': '\u0e10',
    'd30c8c37f8bd96ff': '\u0e10', 'd85a4bbe69fbdaa5': '\u0e10', '43fba3a55eb5e8aa': '\u0e31',
    '5e6f7f348a267f74': '\u0e31', '700143f3dd14b531': '\u0e31', '8351255fcd545ab3': '\u0e31',
    'a5297b97671d929a': '\u0e31', 'a569841039738c0d': '\u0e31', 'a5a87624550bc273': '\u0e31',
    'b4b4ba0783ed2d01': '\u0e31', 'dded79387dd24ff4': '\u0e31', 'e0e9d8d7d8c76bee': '\u0e31',
    'e122bed8c8d12c5b': '\u0e31', 'e30215d7641775e2': '\u0e31', '6031826b9df11b65': '\u0e33',
    'cd1e6145073b1b9c': '\u0e33', 'e795550c9436d675': '\u0e33', 'eded0e5239f1246a': '\u0e33',
    '302bea324aa58be2': '\u0e34', '34204006a61284f0': '\u0e34', '43e67d200d3a135f': '\u0e34',
    '4e511468e11603bf': '\u0e34', '4ef72108518dc639': '\u0e34', '6221c4b53dd8f05c': '\u0e34',
    '696c1ec24977c4f8': '\u0e34', '713b5bbca43550cf': '\u0e34', '97afa92f1157093f': '\u0e34',
    'a81a3ad924f40a09': '\u0e34', 'b96166eff1928ffc': '\u0e34', 'bcdbd6b4a253fcec': '\u0e34',
    '33cae8afbb97f2d7': '\u0e35', '658a6e661f629a9a': '\u0e35', '6aae4fed908efb46': '\u0e35',
    'b4c21c79648abcc5': '\u0e35', 'b8a1d1c061adcae0': '\u0e35', 'bb06875b18ef1f3e': '\u0e35',
    'c20fd63b348afb79': '\u0e35', 'c4a283c72332fe6e': '\u0e35', 'e1254615f6666cc4': '\u0e35',
    'e341c1bcdeffa22c': '\u0e35', 'e50292cee6b8e379': '\u0e35', 'f64af40b9e4e7385': '\u0e35',
    '06ff08f55473ed7e': '\u0e36', '11fe5432f7c249fe': '\u0e36', '38d8b1859aa672e4': '\u0e36',
    '3b82fa89c5257ac0': '\u0e36', '4336688ae54ae5ca': '\u0e36', '603afa3cb850b997': '\u0e36',
    '8b88972daa12befe': '\u0e36', 'a5e86f8a968c7288': '\u0e36', 'acce9ae95c1415d9': '\u0e36',
    'c8d75d765e11c028': '\u0e36', 'd753547f7ba5bd09': '\u0e36', 'e806d06b79d2fc1a': '\u0e36',
    '1541e4813f58d39d': '\u0e37', '5195a43b72667f67': '\u0e37', '5de180bb86d32dad': '\u0e37',
    '6c725c55059916d0': '\u0e37', '70211eb3d410a7fc': '\u0e37', '811beae865e7c6dc': '\u0e37',
    '89ee5864b02fcb65': '\u0e37', '991cd288e167af03': '\u0e37', 'c677c4f06562a9f8': '\u0e37',
    'efec6216575e5a5f': '\u0e37', 'f173846e02e7d521': '\u0e37', 'f83a0379b87e8b15': '\u0e37',
    '31a78a1fa2ecaba3': '\u0e38', '39833f1378d4f2d4': '\u0e38', '50e2bf8f42667153': '\u0e38',
    '6686300f6117db73': '\u0e38', 'a9d86cd9c83257e6': '\u0e38', 'b317aa9de36cadd8': '\u0e38',
    'bb2c2cb5e07db516': '\u0e38', 'c1322dd05981e686': '\u0e38', 'c5e4da6fb098ee43': '\u0e38',
    'cccbea7cfaec5730': '\u0e38', 'db1e6afdb1c8a9f0': '\u0e38', 'dd5536f62d47ebff': '\u0e38',
    '1c194087035c0679': '\u0e39', '2ceb11ab581e70c4': '\u0e39', '2d644ee0ca8669de': '\u0e39',
    '47f4cd445232102e': '\u0e39', '57c7078e988d490b': '\u0e39', '721d603da577aacf': '\u0e39',
    'a3e885c3c26c09a4': '\u0e39', 'a7074084a31dfc2d': '\u0e39', 'b4f8915a23f13099': '\u0e39',
    'c2a89c5984bf45e5': '\u0e39', 'ca74a0cb15dd63f2': '\u0e39', 'cdd158983539f1f3': '\u0e39',
    '05b9088136c54fcc': '\u0e3a', '06a44ec4b3d628fb': '\u0e3a', '0ee2fa6b94110e1b': '\u0e3a',
    '3c751889ea03db1f': '\u0e3a', '4a561d5f28a89af5': '\u0e3a', '56c2fba035223062': '\u0e3a',
    '8c8748807eb2e5d5': '\u0e3a', '93c8656ed61bca0e': '\u0e3a', 'a8a8bdad77fdfa3c': '\u0e3a',
    'b0f9d677ca81aa58': '\u0e3a', 'd0a1de80e629a7de': '\u0e3a', 'dafd9b9c4444a780': '\u0e3a',
    '05d276374b3c816d': '\u0e47', '1192379fdec7c0d1': '\u0e47', '223f63c5ebe5efed': '\u0e47',
    '24048c7c941b2382': '\u0e47', '322bb6e7995d41dd': '\u0e47', '398cd249554f1e85': '\u0e47',
    '659644cf8fe8aad1': '\u0e47', '694171ccf195e723': '\u0e47', '708eb7e114f4f854': '\u0e47',
    '78f37006329a2f71': '\u0e47', '7db09203c693409a': '\u0e47', '985bb212e1173c54': '\u0e47',
    '9acb67e074fb9c64': '\u0e47', 'b15a1d1ced650139': '\u0e47', 'e555a8c745adf6ab': '\u0e47',
    'f9eccda73aaceab5': '\u0e47', '033d152e0f512ee6': '\u0e48', '0f40cc749b77025a': '\u0e48',
    '155f6f54445b3284': '\u0e48', '17845b1892dad186': '\u0e48', '22ff2c0992513e2a': '\u0e48',
    '293ec8efe293283b': '\u0e48', '2b2991fddc8ed101': '\u0e48', '2c9dbf07fefe6cfa': '\u0e48',
    '34b73ec4f26dc5f0': '\u0e48', '53607b400cb3168d': '\u0e48', '550e125dd315513e': '\u0e48',
    '5bed41d2e05486a5': '\u0e48', '5f3b0c6282b36a1a': '\u0e48', '5f9b41c387a69d6d': '\u0e48',
    '79388d2b8b465b09': '\u0e48', 'a7bf0b87329ce190': '\u0e48', 'a931717f1f911a80': '\u0e48',
    'ac967dc76b8ce1fd': '\u0e48', 'acc0623402997da4': '\u0e48', 'c61dce787317e506': '\u0e48',
    'd75cac05dd82e404': '\u0e48', 'd8eae7a3ff989d39': '\u0e48', 'df093c9b4b35856d': '\u0e48',
    'edc826f41c9d94d4': '\u0e48', '0f6a0aa2c4b1db1f': '\u0e49', '17d0c888b0f0e7ab': '\u0e49',
    '3e610b83224e5d1b': '\u0e49', '549ef62939f7e7d9': '\u0e49', '5cc72a97b07cb1e7': '\u0e49',
    '68b1ad17214167cc': '\u0e49', '68fe481f5dd464b6': '\u0e49', '832aba796cf441e3': '\u0e49',
    '89151891407d6080': '\u0e49', '912db415a0528a24': '\u0e49', '97e42fe705092ff8': '\u0e49',
    '9f49870aaeb3b31d': '\u0e49', 'bf27b8c36fa7f0a3': '\u0e49', 'bf49d1000c20fb7c': '\u0e49',
    'c090c2ac27679938': '\u0e49', 'c5423ad6582212c6': '\u0e49', 'ca81e2a2a098dcdf': '\u0e49',
    'cea32f8d262e813f': '\u0e49', 'd2127f8c7235bda7': '\u0e49', 'e1c1beedefb7db04': '\u0e49',
    'e95276de053793e2': '\u0e49', 'ebd6f3265c7c6ad5': '\u0e49', 'f58b00aa3aeae76e': '\u0e49',
    'f70eea6724ed50fb': '\u0e49', '02f6b89e9f9c6254': '\u0e4a', '1e0302b567cb2300': '\u0e4a',
    '213fa66940d74a72': '\u0e4a', '2dcbad54bae84d77': '\u0e4a', '2e18013b72254d12': '\u0e4a',
    '4331e08bc98a8a84': '\u0e4a', '5ab14d283463a8fd': '\u0e4a', '6e4c1e13d7920f8e': '\u0e4a',
    '75c4c040858f8cb3': '\u0e4a', '76c590f71f2fcc76': '\u0e4a', '8d0680c7552886f2': '\u0e4a',
    '944e58f4b10f5d40': '\u0e4a', '9714f004297bd468': '\u0e4a', '9a94f479da24eb8a': '\u0e4a',
    'b76b19a2ad250e53': '\u0e4a', 'b9a0da2d94450f3d': '\u0e4a', 'c415f6d933163f23': '\u0e4a',
    'ca3724828a0db5ce': '\u0e4a', 'cf59f7248631fb9f': '\u0e4a', 'df71e0a79f21d4d9': '\u0e4a',
    'e93a1413294d0096': '\u0e4a', 'eac5fce366705c4a': '\u0e4a', 'f36091f82fe76721': '\u0e4a',
    'f63a13ac92786afe': '\u0e4a', '0dafae23285c89a9': '\u0e4b', '19431643ce96e4e3': '\u0e4b',
    '2636980d6b8d0205': '\u0e4b', '54c7e57bdf198468': '\u0e4b', '5a9a21b537090a13': '\u0e4b',
    '5c106f71bfc85788': '\u0e4b', '66e5111dc06a85cd': '\u0e4b', '6fdf2a10cb27d1ea': '\u0e4b',
    '74af8cc446a73557': '\u0e4b', '75df7f0499dbd4b4': '\u0e4b', '788bb24ad29d7d9a': '\u0e4b',
    '9e02d08032996e43': '\u0e4b', 'a27346c7f9d1dcc1': '\u0e4b', 'a87758edc74742c2': '\u0e4b',
    'ac218a1f957c186c': '\u0e4b', 'b023959b69600c09': '\u0e4b', 'c5de19422b25fd7a': '\u0e4b',
    'd44c43052ca08de9': '\u0e4b', 'e0299e2b1506782b': '\u0e4b', 'ec84aee0bbb76145': '\u0e4b',
    'f22a24fd3a7994eb': '\u0e4b', 'f43d1af15fd8a77d': '\u0e4b', 'fcc7d101d3157e04': '\u0e4b',
    'fccd4a51330147b8': '\u0e4b', '0779371c00ebdeeb': '\u0e4c', '147e606e1c883d3a': '\u0e4c',
    '23b794c92c8cc899': '\u0e4c', '2a183c8eff057809': '\u0e4c', '3ddb3e21791385f7': '\u0e4c',
    '409f03823896b3ed': '\u0e4c', '59c19743e4ee3946': '\u0e4c', '5f8423cc90b72106': '\u0e4c',
    '63933497d32baf14': '\u0e4c', '67837f44f6acc1a1': '\u0e4c', '7a07cbeaa38c69ee': '\u0e4c',
    '804789b410585d98': '\u0e4c', '8642ddbab4886439': '\u0e4c', '8b3d2ea2360f0f78': '\u0e4c',
    '9130c192b1518224': '\u0e4c', '927047cf41d78e43': '\u0e4c', '93df9ffa084b6b1a': '\u0e4c',
    'ac8a24ddb08cfbe5': '\u0e4c', 'b3eebfbb6e59a55f': '\u0e4c', 'c478b72c109cb814': '\u0e4c',
    'ca69b2e45e1dcf45': '\u0e4c', 'de880dfaa609a33d': '\u0e4c', 'fa7d06b8debabc1a': '\u0e4c',
    'fc7076ae1a0dc4d3': '\u0e4c', '2f05f0565a78933f': '\u0e4d', '34799fdcc1bfc99e': '\u0e4d',
    '5f6eb912b47e590b': '\u0e4d', '6e7a44266b00e6ed': '\u0e4d', '76f58560d72a060b': '\u0e4d',
    '7928fca88e04341a': '\u0e4d', '8718320ef9dfbb2e': '\u0e4d', '8f38878aad68d209': '\u0e4d',
    'a153780c6d98e469': '\u0e4d', 'c011e8bc263015dd': '\u0e4d', 'c8b73cf4e23d11d5': '\u0e4d',
    'd31296642f2ee097': '\u0e4d', 'd57cf06661c49726': '\u0e4d', 'e970629d2f13b872': '\u0e4d',
    'e976e765d66f07a0': '\u0e4d', 'eddfe660645bc155': '\u0e4d', '12c5004ffdd17fd7': '\u0e4e',
    '15ef995ae2298f3e': '\u0e4e', '2de1c90e020345f5': '\u0e4e', '3f58e7ed4e55156f': '\u0e4e',
    '491a5ff4a9d48c10': '\u0e4e', '4de48cf2a5733192': '\u0e4e', '633c0bac7f131229': '\u0e4e',
    '690078ceaf69fa19': '\u0e4e', '6e37a8c042655f9c': '\u0e4e', '8323f9dc3538ffce': '\u0e4e',
    '8bc4457cc59f7804': '\u0e4e', 'b85db54c742bfe28': '\u0e4e', 'bf8591c151ff90ee': '\u0e4e',
    'c88660ac28cbc813': '\u0e4e',
    # Browallia New / BrowalliaUPC 4 แบบ (อัปเดต 1.25.5 · browalia.ttc ของ Windows · รูปร่างเหมือนกันทั้งสองชื่อ): สระบน-ล่าง
    # วรรณยุกต์ รูปสำรองรหัส PUA และเลข 0-9 (Word ฝังเลขมาโดย ToUnicode ชี้ไปตัวละติน "Z[\]" = 2569)
    '257f7e0b2ac9bb0c': '\u0030', '37476735cce15322': '\u0030', '44fcc30f1955e28e': '\u0030',
    '48eec8413adb9439': '\u0030', '6182cc17d9539c73': '\u0030', '7aceddd011512f5c': '\u0030',
    'a83a6710a2819155': '\u0030', 'fd9e97a987ce7167': '\u0030', '000341f8f0ac1500': '\u0031',
    '1616afb1e507f422': '\u0031', '1b3e5c815c6527db': '\u0031', '2a892ee1498f29ba': '\u0031',
    '42602895e7d56797': '\u0031', '645389ffcca36aa0': '\u0031', 'ac808f0741d38d94': '\u0031',
    'bd425a8e69226e87': '\u0031', '189cfc177d12aee6': '\u0032', '2de7b0659232c461': '\u0032',
    '385aa69d15fe631b': '\u0032', '7554afec2aaa9932': '\u0032', '816060d67a5e686d': '\u0032',
    '92b395989475d192': '\u0032', 'bc97ac86282c5eea': '\u0032', 'e730518102989dbe': '\u0032',
    '015eeed023b06d5f': '\u0033', '228edf1dc65d4dd6': '\u0033', 'a6b1724cf3117320': '\u0033',
    'b47da3b34044c912': '\u0033', 'bbdb549cd35c58e3': '\u0033', 'c712f485a309a684': '\u0033',
    'd5b832d139c4a595': '\u0033', 'e032dc4271a7ad04': '\u0033', '00c93472b18e60e7': '\u0034',
    '2762640c6ff64134': '\u0034', '8990e14687bf1b1e': '\u0034', 'bff2a25541ddf69c': '\u0034',
    'ca1cbc805263b360': '\u0034', 'd873e5f8a2cb17dd': '\u0034', 'e175b5773d129d3b': '\u0034',
    'feffa5b24ed2a372': '\u0034', '175af5a0ce34918e': '\u0035', '280386de17984c1c': '\u0035',
    '41708924d2c96725': '\u0035', '42a917ca6c120be3': '\u0035', '7058601950699d70': '\u0035',
    'd5121c3f9e4e2dc8': '\u0035', 'f0bd7bf38151b450': '\u0035', 'f5b9585603be0941': '\u0035',
    '1959779056743a3e': '\u0036', '67de49cf435f01a7': '\u0036', '7b80bda10ce6fc55': '\u0036',
    '9a8e5e5de1d6e25b': '\u0036', 'a88602a7d9f1d3bd': '\u0036', 'bdfaf298c9662f23': '\u0036',
    'c65e1554170b1dfa': '\u0036', 'dbf6b54d7b1eee45': '\u0036', '1735b49c8f5dc049': '\u0037',
    '26c3f6022543f790': '\u0037', '762cfab35602b3ef': '\u0037', '966bd60550992718': '\u0037',
    'aa60667cbfb54cc4': '\u0037', 'dfb7a8d30a25f9e5': '\u0037', 'e0216d7588af7d42': '\u0037',
    'e46146a4b4bdf0e0': '\u0037', '2ae57ef2f9bbb7b5': '\u0038', '387b94423b3d2fab': '\u0038',
    '57ed70212b0b63d8': '\u0038', '71642a416d6d30be': '\u0038', '87c4b8ea74bdca0a': '\u0038',
    'a66d76a56c8505c4': '\u0038', 'f039623afd99c835': '\u0038', 'f3828664bdf7b0d6': '\u0038',
    '082a38a5b3ef582e': '\u0039', '23476307bdc0a8ab': '\u0039', '4f43fee2ef3738e6': '\u0039',
    '79e56aaf31c024c7': '\u0039', '92d458938e088639': '\u0039', 'b4082c60bb4593b7': '\u0039',
    'ba6ca9dc3a00007a': '\u0039', 'e3ad72b7d8ba3604': '\u0039', '0275dbe8d1e315e5': '\u0e31',
    '40c8bf1a6e2e6cdf': '\u0e31', '4f8b92de5fc905cd': '\u0e31', 'a79b0539ded7f39c': '\u0e31',
    '14b42dc35f78db71': '\u0e34', '8d3091c3794e81d3': '\u0e34', 'c079064ac7c959b3': '\u0e34',
    'd66483913667792c': '\u0e34', '25f2c8cdd47ae31e': '\u0e35', '5e293276888383c2': '\u0e35',
    'a4b72db03c132ef9': '\u0e35', 'aca0824b07115080': '\u0e35', '219038ea6170fdfa': '\u0e36',
    '4233fc7cdda30476': '\u0e36', '4faa8babe403ab9f': '\u0e36', 'c3599774f0eb05f4': '\u0e36',
    '24de623860c04ce6': '\u0e37', '6f7edd44c743b4ae': '\u0e37', '6f9fb9d8eabe59e4': '\u0e37',
    '8b95fbeffa2ed196': '\u0e37', '05a740ccb3759b44': '\u0e38', '4e74ce6cc2ca6c19': '\u0e38',
    '4f4924cf611ad2ff': '\u0e38', 'a5be4722c208533a': '\u0e38', '58dc1791a6d22033': '\u0e39',
    '992d1edcfa62cdf7': '\u0e39', 'c526c76ba72e08cc': '\u0e39', 'f39864a6783de04b': '\u0e39',
    '1e693a2090ee36a0': '\u0e3a', '70500a7ef59249e8': '\u0e3a', 'bfb6749e4d748b79': '\u0e3a',
    'dd4b53dd5f7587c3': '\u0e3a', '02d8204d7db81f30': '\u0e47', '071a7ed22e13b996': '\u0e47',
    '5c1a9c530621af5d': '\u0e47', '6f4d9f4420324aee': '\u0e47', '7cb99718775057f7': '\u0e47',
    'ca0e949fcc7dd0d4': '\u0e47', 'd636c54199915b38': '\u0e47', 'd6d5cbdbfd355441': '\u0e47',
    '06025a507abe2343': '\u0e48', '092154921a013bfc': '\u0e48', '4c3c0b830d4ef6ec': '\u0e48',
    '730331b449d376a2': '\u0e48', '86b32f830350ce74': '\u0e48', '86ff145d73880069': '\u0e48',
    'c9471b88a8129389': '\u0e48', 'cdf0b214275ae35a': '\u0e48', '17bd6a516596a4e0': '\u0e49',
    '4831c002a033cc10': '\u0e49', '505a18711f5c219a': '\u0e49', '75de542ee83a2dcc': '\u0e49',
    '77db72a32508b0cc': '\u0e49', '7fd15958ab0f521a': '\u0e49', '8d0f898ed5ebba89': '\u0e49',
    'f4f2783ef0c84b28': '\u0e49', '215fdb99d7d9d494': '\u0e4a', '21af40778cbbfbbc': '\u0e4a',
    '37626ac708c76c48': '\u0e4a', '632e4c2f52646ff1': '\u0e4a', '7ec325a69f2bd87b': '\u0e4a',
    'a330c0d84ef5edfb': '\u0e4a', 'b05fadde40cbaefa': '\u0e4a', 'fdf45c03389230fb': '\u0e4a',
    '41132c2f2eafee44': '\u0e4b', '59d1e982ad9567af': '\u0e4b', '7dfa71057c4f87be': '\u0e4b',
    '94668f4bfebec063': '\u0e4b', 'a90cc0ca9d6cd507': '\u0e4b', 'aa92f74e363e048d': '\u0e4b',
    'ad24d8bc924321d0': '\u0e4b', 'e5b709b298dd5a16': '\u0e4b', '23a686cd53a279c5': '\u0e4c',
    '556cd0a198047118': '\u0e4c', '57e9331f60ae7d96': '\u0e4c', '68b744db428fe211': '\u0e4c',
    '8ca1f6892b388876': '\u0e4c', 'c7b651a1a53c6380': '\u0e4c', 'd436feca6df4af2d': '\u0e4c',
    'e22e00ef657d6de6': '\u0e4c', '358690092b2d4e70': '\u0e4d', '4b78ae7b0039bf83': '\u0e4d',
    '729eacca19dbf3f1': '\u0e4d', 'a58953cfe0ff5957': '\u0e4d', 'e6705b2eca0f41da': '\u0e4d',
    'eb2fad94b55f4064': '\u0e4d', 'f2551d02316f7eeb': '\u0e4d', 'f8a8ee35523419df': '\u0e4d',
    '26788c7dbfffbe17': '\u0e4e', '423466e288f087bb': '\u0e4e', '559f183257136f46': '\u0e4e',
    '87e7ea43f480a528': '\u0e4e', '98754ac14f2f9317': '\u0e4e', 'a08602ed7862e7d6': '\u0e4e',
    'a755d14a30bc8166': '\u0e4e', 'cd28f4780a377381': '\u0e4e',
}


_BROWALLIA_FONT = re.compile(r'(?:^|\+)Browallia(?:New|UPC)(?:[-,]|$)', re.I)
_OUTLINE_DIGITS = frozenset('0123456789')

# ---- ฟอนต์ Type0 ที่ ToUnicode ไม่มี/ชี้ผิดตัว (อัปเดต 1.28.1 เจ้าของ "Send it" 14 ธ.ค. 2569) ----
# เล่มจริงฝัง Angsana New / Times New Roman แบบ Type0 (CIDFontType2): บทคัดย่อไทยได้ "(cid:171)(cid:183)…" ทั้งหน้า
# (ระบบหาบทคัดย่อไทยไม่เจอ แดง "ขาดบทคัดย่อภาษาไทย") หน้าปกได้ "Db(cid:54)…" แทน "MASTER OF SCIENCE" หน้าลงนามได้
# "Izzáุ(/ZQ…" แทนชื่อกรรมการ/"Program Director" — ถอดด้วยรูปร่าง glyph แบบเดียวกับ _THAI_FONT_OUTLINES แต่ทุกตัวอักษร
# (ตาราง glyph_outlines.TYPE0_OUTLINE_CHARS) · เลข CID → เลข glyph ตาม CIDToGIDMap (Identity หรือตาราง 2 ไบต์)
#   - "(cid:N)" = แทนเมื่อรูปร่างอยู่ในตาราง
#   - ToUnicode ชี้ผิดตัว = ตัวที่ ToUnicode บอกต่างจากรูปร่างตั้งแต่ _TYPE0_BROKEN_MIN ตัวและมากกว่าตัวที่ตรง → แทนทุกตัว
#     ที่รู้รูปร่าง ส่วนตัวที่ไม่รู้ (หรือข้อความเดียวกันมาจากหลายรูปร่าง) เป็น "(cid:N)" = อักษรที่อ่านไม่ได้ (_readable_cid_glyphs)
#     ห้ามยกเศษอักษรมาเป็นชื่อ/คำผิด · ToUnicode ปกติ = ไม่แตะ (ตัวควบ "fi" ฯลฯ คงตามไฟล์)
_TYPE0_OUTLINE_FONT = re.compile(r'(?:^|\+)(?:AngsanaNew|AngsanaUPC|TimesNewRoman)', re.I)
_TYPE0_OUTLINES = {shape: char for char, shapes in TYPE0_OUTLINE_CHARS.items() for shape in shapes.split()}
_TYPE0_BROKEN_MIN = 2


class _Type0Codes(dict):
    """{ข้อความที่ pdfminer ส่งออก: อักขระจริง} ของฟอนต์ Type0 (อัปเดต 1.28.1) — แทนทุกตัวในตาราง ไม่จำกัดเฉพาะวรรณยุกต์"""


def _same_glyph_text(text, char):
    """ข้อความจาก ToUnicode กับอักขระจากรูปร่างเป็นตัวเดียวกันไหม (รูปเทียบเท่า NFKC / รหัส PUA ของไทย / ช่องว่างไม่ตัด)"""
    fold = lambda s: unicodedata.normalize('NFKC', fix_thai_pua(s or ''))
    return fold(text) == fold(char)


def _visible_text(text):
    """ข้อความมีตัวที่มองเห็น (อักษร เลข เครื่องหมาย สระ/วรรณยุกต์) — ไม่ใช่ช่องว่าง/อักขระควบคุม/อักขระกว้างศูนย์"""
    return any(unicodedata.category(ch)[0] in 'LMNPS' for ch in text or '')


def _type0_glyph_codes(spec, manager, texts):
    """รหัสที่ถอดได้ของฟอนต์ Type0 Angsana New / Times New Roman หนึ่งตัว (_Type0Codes) — texts = ข้อความของฟอนต์นี้บนหน้า

    จำผลต่อฟอนต์ (ฟอนต์เดียวกันอ่านซ้ำทุกหน้า) · อ่านไม่ได้/ไม่ใช่ TrueType = {}
    """
    from pdfminer.pdftypes import resolve1, stream_value
    desc = resolve1(resolve1(spec.get('DescendantFonts'))[0])
    data = stream_value(resolve1(desc.get('FontDescriptor'))['FontFile2']).get_data()
    to_unicode = resolve1(spec.get('ToUnicode'))
    cid_map = resolve1(desc.get('CIDToGIDMap'))
    cid_map = None if cid_map is None or getattr(cid_map, 'name', None) == 'Identity' else stream_value(cid_map).get_data()
    cache_key = ('type0', hashlib.sha1(data).digest(),
                 hashlib.sha1(stream_value(to_unicode).get_data() if to_unicode is not None else b'').digest(),
                 hashlib.sha1(cid_map or b'').digest())
    entry = _OUTLINE_CODES_CACHE.get(cache_key)
    if entry is None:
        tables = _sfnt_tables(data)
        glyph_count = struct.unpack_from('>H', data, tables['maxp'][0] + 4)[0]
        memo = {}

        def char_of(cid):
            if cid not in memo:
                glyph = cid if cid_map is None else (
                    struct.unpack_from('>H', cid_map, 2 * cid)[0] if 2 * cid + 2 <= len(cid_map) else 0)
                shape = _sfnt_outline_key(data, tables, glyph) if 0 < glyph < glyph_count else None
                memo[cid] = ' ' if shape == _EMPTY_OUTLINE else _TYPE0_OUTLINES.get(shape)
            return memo[cid]

        font = manager.get_font(None, spec)
        pairs = dict(getattr(getattr(font, 'unicode_map', None), 'cid2unichr', None) or {})
        wrong = agree = 0
        meanings = {}
        for cid, text in pairs.items():
            char = char_of(cid)
            meanings.setdefault(text, {})[char if char is not None else f'(cid:{cid})'] = cid
            if char and char.strip():
                if _same_glyph_text(text, char):
                    agree += 1
                else:
                    wrong += 1
        codes = {}
        if wrong >= _TYPE0_BROKEN_MIN and wrong > agree:
            for text, chars in meanings.items():
                codes[text] = next(iter(chars)) if len(chars) == 1 else f'(cid:{min(chars.values())})'
        # glyph ที่ไม่มีเส้นขอบ (วาดแล้วไม่เห็นอะไร = ช่องว่าง) แต่ ToUnicode บอกเป็นตัวที่มองเห็น = ผิดแน่นอน ไม่ว่าฟอนต์จะผ่านเกณฑ์
        # "ชี้ผิดตัว" หรือไม่ (QA 1.28.1: บทคัดย่อไทย AngsanaNew-Bold มี ToUnicode ตัวเดียว ช่องว่างกลายเป็น "ธ" → "ชนิดธHepG2")
        for text, chars in meanings.items():
            if set(chars) == {' '} and _visible_text(text):
                codes[text] = ' '
        if len(_OUTLINE_CODES_CACHE) >= 512:
            _OUTLINE_CODES_CACHE.clear()
        entry = _OUTLINE_CODES_CACHE[cache_key] = (codes, char_of)
    codes, char_of = entry
    out = _Type0Codes(codes)
    for text in texts:
        if _CID_GLYPH.fullmatch(text or '') and text not in out:
            char = char_of(int(text[5:-1]))
            if char:
                out[text] = char
    return out


def _sfnt_tables(data):
    """ตารางในไฟล์ฟอนต์ TrueType {tag: (offset, length)}"""
    count = struct.unpack_from('>H', data, 4)[0]
    tables = {}
    for i in range(count):
        tag, _checksum, offset, length = struct.unpack_from('>4sIII', data, 12 + 16 * i)
        tables[tag.decode('latin-1')] = (offset, length)
    return tables


def _sfnt_byte_cmap(data, tables):
    """รหัสไบต์ของฟอนต์ TrueType แบบ simple → เลข glyph จากตาราง cmap (1,0) หรือ (3,0) (รหัส 0xF0xx) รูปแบบ 0/4/6"""
    offset = tables['cmap'][0]
    out = {}
    for i in range(struct.unpack_from('>H', data, offset + 2)[0]):
        platform, encoding, sub = struct.unpack_from('>HHI', data, offset + 4 + 8 * i)
        if (platform, encoding) not in ((1, 0), (3, 0)):
            continue
        base = offset + sub
        fmt = struct.unpack_from('>H', data, base)[0]
        found = {}
        if fmt == 0:
            found = {code: data[base + 6 + code] for code in range(256)}
        elif fmt == 6:
            first, count = struct.unpack_from('>HH', data, base + 6)
            found = {first + k: struct.unpack_from('>H', data, base + 10 + 2 * k)[0] for k in range(count)}
        elif fmt == 4:
            seg2 = struct.unpack_from('>H', data, base + 6)[0]
            ends = base + 14
            starts = ends + seg2 + 2
            deltas = starts + seg2
            ranges = deltas + seg2
            for s in range(seg2 // 2):
                end, start = struct.unpack_from('>H', data, ends + 2 * s)[0], struct.unpack_from('>H', data, starts + 2 * s)[0]
                delta = struct.unpack_from('>h', data, deltas + 2 * s)[0]
                range_offset = struct.unpack_from('>H', data, ranges + 2 * s)[0]
                for code in range(start, min(end, 0xFFFE) + 1):
                    if range_offset:
                        glyph = struct.unpack_from('>H', data, ranges + 2 * s + range_offset + 2 * (code - start))[0]
                        glyph = (glyph + delta) & 0xFFFF if glyph else 0
                    else:
                        glyph = (code + delta) & 0xFFFF
                    found[code] = glyph
        for code, glyph in found.items():
            if platform == 3:
                if not 0xF000 <= code <= 0xF0FF:
                    continue
                code -= 0xF000
            if glyph and code < 256:
                out.setdefault(code, glyph)
    return out


# glyph ที่ไม่มีเส้นขอบเลย (วาดแล้วไม่เห็นอะไร) — _sfnt_outline_key
_EMPTY_OUTLINE = 'empty'


def _sfnt_outline_key(data, tables, glyph):
    """รูปร่างของ glyph แบบเส้นตรง (simple) — sha1 ของจุดปลายเส้นขอบ จุดบนเส้น และพิกัดจริง
    (_EMPTY_OUTLINE = ไม่มีเส้นขอบ · '' = glyph ประกอบจากหลายตัว ไม่ถอด)

    ถอดพิกัดออกมาก่อน จึงไม่ขึ้นกับวิธีบีบอัดข้อมูลของโปรแกรมที่ตัดฟอนต์ย่อย และไม่นับคำสั่ง hinting
    """
    head = tables['head'][0]
    loca = tables['loca'][0]
    if struct.unpack_from('>h', data, head + 50)[0]:
        start, end = struct.unpack_from('>II', data, loca + 4 * glyph)
    else:
        start, end = (2 * v for v in struct.unpack_from('>HH', data, loca + 2 * glyph))
    if end <= start:
        return _EMPTY_OUTLINE
    p = tables['glyf'][0] + start
    contours = struct.unpack_from('>h', data, p)[0]
    if contours == 0:
        return _EMPTY_OUTLINE
    if contours < 0:
        return ''
    p += 10
    ends = struct.unpack_from(f'>{contours}H', data, p)
    p += 2 * contours
    p += 2 + struct.unpack_from('>H', data, p)[0]
    points = ends[-1] + 1
    flags = []
    while len(flags) < points:
        flag = data[p]
        p += 1
        flags.append(flag)
        if flag & 8:
            flags.extend([flag] * data[p])
            p += 1
    flags = flags[:points]
    axes = []
    for short, same in ((2, 16), (4, 32)):
        value, coords = 0, []
        for flag in flags:
            if flag & short:
                value += data[p] if flag & same else -data[p]
                p += 1
            elif not flag & same:
                value += struct.unpack_from('>h', data, p)[0]
                p += 2
            coords.append(value)
        axes.append(tuple(coords))
    shape = repr((tuple(ends), tuple(flag & 1 for flag in flags), axes[0], axes[1]))
    return hashlib.sha1(shape.encode('ascii')).hexdigest()[:16]


# ---- ชื่อจริงของฟอนต์ที่ไฟล์ตั้งชื่อไม่มีความหมาย (อัปเดต 2.8.2 เจ้าของสั่ง "ทำให้ระบบสามารถอ่านฟ้อนประหลาดๆ แบบนี้ได้ด้วยสิ" 29 ธ.ค. 2569) ----
# เล่มจริง (PDF จาก Microsoft Print to PDF) ตั้งชื่อฟอนต์ทุกตัวเป็น "CIDFont+F1" ... "CIDFont+F12" ชื่อจริง (TimesNewRomanPS-BoldMT
# BrowalliaNew ฯลฯ) อยู่ในตาราง name (nameID 6 = ชื่อ PostScript) ของฟอนต์ที่ฝังมา ตัวถอดฟอนต์ไทยและการดูตัวหนาดูจากชื่อ จึงไม่ทำงานเลย
# (บทคัดย่อไทยขาดวรรณยุกต์/เลข · สารบัญ "ไฟล์นี้ไม่มีฟอนต์ที่บอกว่าเป็นตัวหนา" ทั้งที่หัวข้อหนาครบ)
#   - อ่านเฉพาะชื่อที่ไม่มีความหมาย (_UNNAMED_FONT หลังรหัสฟอนต์ย่อย) และฟอนต์ที่ฝังแบบ TrueType/OpenType (มีตาราง name)
#   - ต่อหน้า: ชื่อเดียวกันคนละหน้าอาจเป็นคนละฟอนต์ (ดู bold_is_undetectable) · หน้าเดียวชื่อเดียวชี้หลายฟอนต์ที่ชื่อจริงต่างกัน
#     หรือฟอนต์ไหนอ่านชื่อไม่ได้ = ไม่แตะชื่อนั้น
#   - ชื่อใหม่ = ชื่อเดิม + "+" + ชื่อจริง ("CIDFont+F6+BrowalliaNew") ไม่ซ้ำกันแม้สองฟอนต์มีชื่อจริงเดียวกัน ตัวถอดที่ผูกกับชื่อฟอนต์
#     จึงไม่ปนรหัสของสองฟอนต์ · อ่านไม่ได้ = ชื่อเดิม ทำงานเหมือน 2.8.1
_UNNAMED_FONT = re.compile(r'(?:[A-Z]{6}\+)?(?:CIDFont\+)?F\d+')
_POSTSCRIPT_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._,-]{0,62}')
_SUBSET_PREFIX = re.compile(r'^[A-Z]{6}\+')
_FONT_NAME_CACHE = weakref.WeakKeyDictionary()     # สตรีมฟอนต์ที่ฝังมา -> ชื่อจริง (None = อ่านไม่ได้) จำต่อไฟล์ที่เปิด


def _sfnt_postscript_name(data):
    """ชื่อ PostScript (nameID 6) ของฟอนต์ TrueType/OpenType — ไม่มี/อ่านไม่ได้/ไม่มีความหมาย = None"""
    if data[:4] not in (b'\x00\x01\x00\x00', b'true', b'OTTO'):
        return None
    tables = _sfnt_tables(data)
    if 'name' not in tables:
        return None
    base = tables['name'][0]
    count, strings = struct.unpack_from('>HH', data, base + 2)
    found = {}
    for i in range(count):
        platform, encoding, _language, name_id, length, offset = struct.unpack_from('>6H', data, base + 6 + 12 * i)
        if name_id != 6:
            continue
        raw = data[base + strings + offset:base + strings + offset + length]
        if platform in (0, 3):
            found.setdefault(0, raw.decode('utf-16-be', 'replace'))
        elif platform == 1 and encoding == 0:
            found.setdefault(1, raw.decode('latin-1'))
    for key in sorted(found):
        name = _SUBSET_PREFIX.sub('', found[key].strip().replace(' ', ''))
        if _POSTSCRIPT_NAME.fullmatch(name) and not _UNNAMED_FONT.fullmatch(name):
            return name
    return None


def _embedded_font_name(spec):
    """ชื่อจริงของฟอนต์ตาม dict ฟอนต์ในไฟล์ (Type0 อ่านจาก DescendantFonts) — ไม่ได้ฝัง TrueType/OpenType หรืออ่านไม่ได้ = None"""
    from pdfminer.pdftypes import resolve1, stream_value
    desc = spec
    if getattr(resolve1(spec.get('Subtype')), 'name', None) == 'Type0':
        desc = resolve1(resolve1(spec.get('DescendantFonts'))[0])
    descriptor = resolve1(desc.get('FontDescriptor')) or {}
    stream = resolve1(descriptor.get('FontFile2') or descriptor.get('FontFile3'))
    if stream is None:
        return None
    try:
        return _FONT_NAME_CACHE[stream]
    except (KeyError, TypeError):
        pass
    name = _sfnt_postscript_name(stream_value(stream).get_data())
    try:
        _FONT_NAME_CACHE[stream] = name
    except TypeError:
        pass
    return name


def real_font_names(page):
    """{ชื่อฟอนต์ในไฟล์: ชื่อใหม่ที่มีชื่อจริง} ของหน้านี้ และเปลี่ยน fontname ของตัวอักษรบนหน้าให้เป็นชื่อใหม่ (ดูหัวข้อข้างบน)

    เรียกได้ซ้ำ (จำผลไว้กับหน้า) · ทุกฟังก์ชันที่ดูชื่อฟอนต์จากตัวอักษรของหน้าเรียกตัวนี้ก่อน — คำจาก extract_words
    ได้ชื่อใหม่ด้วยเพราะสร้างจากตัวอักษรชุดเดียวกัน · อ่านตารางฟอนต์ของหน้าไม่ได้ = {} (ไม่แตะอะไร)
    """
    names = getattr(page, '_real_font_names', None)
    if names is None:
        names = _page_font_names(page)
        try:
            page._real_font_names = names
        except Exception:
            pass
    if names:                                  # ทุกครั้ง: หลัง flush_cache ตัวอักษรถูกอ่านใหม่ ได้ชื่อเดิมในไฟล์กลับมา
        for c in getattr(page, 'chars', None) or []:
            new = names.get(c.get('fontname'))
            if new:
                c['fontname'] = new
    return names


def _page_font_names(page):
    """ตารางชื่อของ real_font_names อ่านจากตารางฟอนต์ของหน้า — อ่านไม่ได้ = {}"""
    try:
        from pdfminer.pdftypes import resolve1
        table = resolve1((page.page_obj.resources or {}).get('Font')) or {}
        found = {}
        for ref in list(table.values()):
            name = None
            try:
                spec = resolve1(ref) or {}
                name = getattr(resolve1(spec.get('BaseFont')), 'name', None)
                if name and _UNNAMED_FONT.fullmatch(name):
                    found.setdefault(name, set()).add(_embedded_font_name(spec))
            except Exception:
                if name:
                    found.setdefault(name, set()).add(None)
        return {name: f'{name}+{next(iter(real))}' for name, real in found.items()
                if len(real) == 1 and None not in real}
    except Exception:
        return {}


# ---- ฟอนต์ไทยแบบ Type0 ที่ ToUnicode ไม่มีรูปสำรอง (อัปเดต 2.8.2) ----
# เล่มจริง: Browallia New แบบ Type0 (CIDFontType2 Identity-H) ToUnicode ไม่มีวรรณยุกต์ตัวต่ำ/การันต์/นิคหิต/ไม้ไต่คู้รูปสำรอง และเลข
# รูปสำรอง pdfminer จึงได้ "(cid:201)" "(cid:344)" แล้วถูกทิ้ง ("ทีปรึกษา" · จำนวนหน้า/รหัสนักศึกษาหาย) — ตัวถอดเดิมรับเฉพาะ TrueType
# ถอดเฉพาะ "(cid:N)" (เดิมอ่านไม่ได้อยู่แล้ว) ของฟอนต์ Type0 ที่ ToUnicode มีอักษรไทย ด้วยหลักฐานในฟอนต์ที่ฝังมาเท่านั้น
#   1. รูปร่าง glyph ตรงกับ _THAI_FONT_OUTLINES (เลข CID → เลข glyph ตาม CIDToGIDMap เหมือน _type0_glyph_codes)
#   2. ตาราง GSUB แบบแทนตัวเดียว (lookup 1): glyph นี้เป็นรูปสำรองของ glyph ต้นทางตัวเดียว (หรือหลายตัวที่เป็นอักษรเดียวกัน)
#      และรู้ว่าต้นทางเป็นอักษรอะไรจาก ToUnicode — หรือ glyph ต้นทางอยู่ช่วง 3-97 ของฟอนต์ที่เรียง glyph ตามลำดับมาตรฐาน
#      (glyph + 29 = รหัส ASCII: 3 = ช่องว่าง 19-28 = เลข 0-9) ซึ่งต้องยืนยันด้วยคู่ใน ToUnicode อย่างน้อย _ASCII_ORDER_MIN คู่
#      และไม่มีคู่ไหนขัด (เล่มจริงเลขรูปสำรอง 344-353 → 19-28 ซึ่ง ToUnicode ไม่มีเพราะเล่มไม่ได้ใช้รูปปกติ)
#   รูปร่างกับ GSUB ได้คนละตัว / ต้นทางหลายตัวคนละอักษร / ต้นทางที่ไม่รู้ / glyph ไม่มีเส้นขอบ (วาดแล้วไม่เห็นอะไร แต่ตัวกว้างศูนย์
#   ที่เป็นช่องว่างจะกลายเป็นนิคหิตใน _thai_chars) = ไม่ถอด คงเป็นอักษรที่อ่านไม่ได้เหมือนเดิม
_ASCII_ORDER_FIRST, _ASCII_ORDER_LAST, _ASCII_ORDER_SHIFT = 3, 97, 29
_ASCII_ORDER_MIN = 8


def _sfnt_coverage(data, offset):
    """glyph ในตาราง Coverage ของ OpenType เรียงตามลำดับ coverage index"""
    fmt, count = struct.unpack_from('>HH', data, offset)
    if fmt == 1:
        return list(struct.unpack_from(f'>{count}H', data, offset + 4))
    if fmt == 2:
        ordered = []
        for r in range(count):
            start, end, first = struct.unpack_from('>HHH', data, offset + 4 + 6 * r)
            ordered.extend((first + k, start + k) for k in range(end - start + 1))
        return [glyph for _index, glyph in sorted(ordered)]
    return []


def _sfnt_single_substitutes(data, tables):
    """{glyph รูปสำรอง: {glyph ต้นทาง}} จาก GSUB แบบแทนตัวเดียว (lookup 1 และที่ห่อด้วย extension lookup 7) — ไม่มี/อ่านไม่ได้ = {}"""
    if 'GSUB' not in tables:
        return {}
    try:
        base = tables['GSUB'][0]
        lookups = base + struct.unpack_from('>H', data, base + 8)[0]
        out = {}
        for k in range(struct.unpack_from('>H', data, lookups)[0]):
            lookup = lookups + struct.unpack_from('>H', data, lookups + 2 + 2 * k)[0]
            kind, _flag, count = struct.unpack_from('>HHH', data, lookup)
            for s in range(count):
                sub = lookup + struct.unpack_from('>H', data, lookup + 6 + 2 * s)[0]
                sub_kind = kind
                if kind == 7:
                    _fmt, sub_kind, offset = struct.unpack_from('>HHI', data, sub)
                    sub += offset
                if sub_kind != 1:
                    continue
                fmt, coverage = struct.unpack_from('>HH', data, sub)
                glyphs = _sfnt_coverage(data, sub + coverage)
                if fmt == 1:
                    delta = struct.unpack_from('>h', data, sub + 4)[0]
                    pairs = [(glyph, (glyph + delta) & 0xFFFF) for glyph in glyphs]
                elif fmt == 2:
                    total = struct.unpack_from('>H', data, sub + 4)[0]
                    pairs = list(zip(glyphs, struct.unpack_from(f'>{total}H', data, sub + 6)))
                else:
                    continue
                for glyph, alternate in pairs:
                    if alternate != glyph:
                        out.setdefault(alternate, set()).add(glyph)
        return out
    except Exception:
        return {}


def _thai_type0_glyph_codes(spec, manager, texts):
    """รหัส "(cid:N)" ที่ถอดได้ของฟอนต์ไทยแบบ Type0 หนึ่งตัว (_Type0Codes) — ดูหัวข้อข้างบน · ไม่ใช่ฟอนต์ไทย/อ่านไม่ได้ = {}

    จำผลต่อเนื้อฟอนต์ + ToUnicode + CIDToGIDMap (ฟอนต์เดียวกันอ่านซ้ำทุกหน้า)
    """
    from pdfminer.pdftypes import resolve1, stream_value
    desc = resolve1(resolve1(spec.get('DescendantFonts'))[0])
    data = stream_value(resolve1(desc.get('FontDescriptor'))['FontFile2']).get_data()
    to_unicode = resolve1(spec.get('ToUnicode'))
    cid_map = resolve1(desc.get('CIDToGIDMap'))
    cid_map = None if cid_map is None or getattr(cid_map, 'name', None) == 'Identity' else stream_value(cid_map).get_data()
    cache_key = ('thai-type0', hashlib.sha1(data).digest(),
                 hashlib.sha1(stream_value(to_unicode).get_data() if to_unicode is not None else b'').digest(),
                 hashlib.sha1(cid_map or b'').digest())
    char_of = _OUTLINE_CODES_CACHE.get(cache_key)
    if char_of is None:
        pairs = dict(getattr(getattr(manager.get_font(None, spec), 'unicode_map', None), 'cid2unichr', None) or {})

        def glyph_of(cid):
            if cid_map is None:
                return cid
            return struct.unpack_from('>H', cid_map, 2 * cid)[0] if 2 * cid + 2 <= len(cid_map) else 0

        if not any(_THAI_IN_FONT_TABLE.search(text or '') for text in pairs.values()):
            char_of = (lambda cid: None)
        else:
            tables = _sfnt_tables(data)
            glyph_count = struct.unpack_from('>H', data, tables['maxp'][0] + 4)[0]
            labels = {}
            for cid, text in pairs.items():
                labels.setdefault(glyph_of(cid), set()).add(text)
            known = {glyph: next(iter(texts_)) for glyph, texts_ in labels.items() if len(texts_) == 1}
            low = [(glyph, text) for glyph, text in known.items()
                   if _ASCII_ORDER_FIRST <= glyph <= _ASCII_ORDER_LAST and len(text) == 1]
            ascii_order = (len(low) >= _ASCII_ORDER_MIN
                           and all(ord(text) == glyph + _ASCII_ORDER_SHIFT for glyph, text in low))
            substitutes = _sfnt_single_substitutes(data, tables)

            def source_char(glyph):
                text = known.get(glyph)
                if text is None and ascii_order and _ASCII_ORDER_FIRST <= glyph <= _ASCII_ORDER_LAST:
                    text = chr(glyph + _ASCII_ORDER_SHIFT)
                return text if _visible_text(text) else None

            memo = {}

            def char_of(cid):
                if cid not in memo:
                    glyph = glyph_of(cid)
                    shape = _sfnt_outline_key(data, tables, glyph) if 0 < glyph < glyph_count else None
                    by_shape = _THAI_FONT_OUTLINES.get(shape)
                    sources = {source_char(g) for g in substitutes.get(glyph, ())}
                    by_gsub = next(iter(sources)) if len(sources) == 1 else None
                    if shape in (None, _EMPTY_OUTLINE) or (by_shape and by_gsub and not _same_glyph_text(by_shape, by_gsub)):
                        memo[cid] = None
                    else:
                        memo[cid] = by_shape or by_gsub
                return memo[cid]

        if len(_OUTLINE_CODES_CACHE) >= 512:
            _OUTLINE_CODES_CACHE.clear()
        _OUTLINE_CODES_CACHE[cache_key] = char_of
    out = _Type0Codes()
    for text in texts:
        if _CID_GLYPH.fullmatch(text or ''):
            char = char_of(int(text[5:-1]))
            if char:
                out[text] = char
    return out


# ข้อความที่ pdfminer ส่งออกสำหรับรหัสที่ไม่มีใน ToUnicode: อักขระตัวเดียวที่ไม่ใช่อักษรไทย/ช่องว่าง (รหัส 0x25 = "%",
# 0xA5 = "¥" ตามตารางรหัสของฟอนต์) หรือ "(cid:N)"
_UNMAPPED_CODE = re.compile(r'[^\s\u0e00-\u0e7f]|\(cid:\d+\)')


_OUTLINE_CODES_CACHE = {}   # (sha1 ฟอนต์, sha1 ToUnicode, Encoding) -> รหัสที่ถอดได้ ดู _outline_glyph_codes


# ---- ตัวเลขและเครื่องหมายของ TH Sarabun New ที่ ToUnicode บอกเป็นอักษรไทย (อัปเดต 2.0.2 เจ้าของสั่ง "ให้ทีมแก้" 18 ธ.ค. 2569) ----
# เล่มจริง: ฟอนต์ย่อย Type0 ของ TH Sarabun New (อักษรไทยไม่มี ToUnicode = รหัส (cid:N) ที่ _decode_sarabun_cids ถอดอยู่แล้ว) มีตาราง
# ToUnicode เล็ก ๆ เฉพาะ glyph เลขต่ำ ซึ่งโปรแกรมที่สร้างไฟล์ใส่ค่าผิดเป็นอักษรไทย/ละตินอื่น ต่างกันทุกฟอนต์ย่อย
# วงเล็บรอบชื่อสาขาจึงอ่านได้ "ม...ค" · ตัวเลขของวันที่/ปีกลายเป็นอักษรไทย · "ปร.ด." ได้ "ปรอดอ" แล้วแดงผิดหลายข้อ
# glyph 1-95 ของ TH Sarabun New ทั้ง 4 แบบ (ปกติ หนา เอียง หนาเอียง) เรียงตามรหัส ASCII: glyph = รหัส − 31 (1 = ช่องว่างไม่ตัดคำ
# 2 = "!" ... 9 = "(" 17-26 = "0"-"9" ... 95 = "~") · 96 / 99 = รูปสำรองของ ำ / ๎ (อยู่ใน _SARABUN_NEW_GLYPHS)
# ยืนยันกับเล่มจริงแล้ว: รูปร่าง glyph ที่ฝังมาตรงกับ glyph เลขเดียวกันของฟอนต์ต้นฉบับครบทุกตัวที่มีป้าย (200/200)
# ถอดเฉพาะเมื่อ (ก) ชื่อฟอนต์ TH Sarabun New และเป็น Type0 (ข) ใช้เลข glyph เดิม (_sarabun_glyph_fonts) (ค) ToUnicode มีเฉพาะรหัส
# ต่ำกว่า 100 และมีอย่างน้อยหนึ่งตัวในช่วง 1-95 ที่บอกเป็นอักษรไทย (glyph ช่วงนี้ไม่มีอักษรไทยเลย = ป้ายผิดแน่นอน)
# pdfminer ไม่บอกรหัสของอักขระที่มีป้ายแล้ว จึงย้อนจากป้ายในตารางของฟอนต์นั้น — ป้ายเดียวกันมาจากหลายรหัส = ไม่แตะ
_SARABUN_LOW_GLYPH_END = 100


def _sarabun_low_glyph(cid):
    """อักขระจริงของ glyph เลขต่ำของ TH Sarabun New (None = ไม่ใช่ตัวอักษร เช่น .notdef / .null)"""
    if cid == 1:
        return ' '
    if 2 <= cid <= 95:
        return chr(cid + 31)
    return _SARABUN_NEW_GLYPHS.get(cid)


def _sarabun_label_codes(spec, manager):
    """{ป้ายใน ToUnicode: อักขระจริง} ของฟอนต์ Type0 TH Sarabun New ที่ป้ายเลขต่ำผิด (ดูหัวข้อข้างบน) — ไม่เข้าเกณฑ์ = {}"""
    from pdfminer.pdftypes import resolve1, stream_value
    to_unicode = resolve1(spec.get('ToUnicode'))
    if to_unicode is None:
        return {}
    cache_key = ('sarabun-low', hashlib.sha1(stream_value(to_unicode).get_data()).digest())
    cached = _OUTLINE_CODES_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached)
    pairs = dict(getattr(getattr(manager.get_font(None, spec), 'unicode_map', None), 'cid2unichr', None) or {})
    codes = {}
    if (pairs and all(cid < _SARABUN_LOW_GLYPH_END for cid in pairs)
            and any(1 <= cid <= 95 and _THAI_IN_FONT_TABLE.search(text or '') for cid, text in pairs.items())):
        cids_of = {}
        for cid, text in pairs.items():
            cids_of.setdefault(text, []).append(cid)
        for text, cids in cids_of.items():
            char = _sarabun_low_glyph(cids[0]) if len(cids) == 1 else None
            if char and char != text:
                codes[text] = char
    if len(_OUTLINE_CODES_CACHE) >= 512:
        _OUTLINE_CODES_CACHE.clear()
    _OUTLINE_CODES_CACHE[cache_key] = dict(codes)
    return codes


def _outline_glyph_codes(page):
    """{ชื่อฟอนต์: {ข้อความที่ pdfminer ส่งออก ("%" / "(cid:150)"): อักขระจริง}} ของหน้านี้ — ดูหัวข้อข้างบน

    อ่านเฉพาะฟอนต์ TH SarabunPSK / Cordia New / Browallia New แบบ TrueType ที่ฝังมา และเฉพาะเมื่อหน้านั้นมีตัวกว้างศูนย์ที่ไม่ใช่
    อักษรไทยจริง หรือมี "(cid:N)" หรือ (Browallia New อัปเดต 1.25.5) มีตัวที่ไม่ใช่อักษรไทยเลย — เลขที่ map ผิดกว้างเท่าตัวเลขจริง ·
    ชื่อฟอนต์ซ้ำสองตัวบนหน้าเดียว = แยกไม่ได้ว่าตัวอักษรมาจากตัวไหน ไม่แตะทั้งคู่ (แบบ _fonts_missing_sara_aa)
    เลข 0-9 เก็บเฉพาะเมื่อทุกรหัสที่ pdfminer ส่งข้อความนั้นออกมาเป็น glyph เลขตัวเดียวกัน (ดูหัวข้อข้างบน)
    อ่านไม่ได้ = {} · รหัสที่ไม่มีใน cmap = glyph 0 (.notdef) ตามข้อกำหนด TrueType ฟอนต์ไม่มีอักษรตัวนั้นเลย = ช่องว่าง
    """
    real = real_font_names(page)              # อัปเดต 2.8.2: ชื่อฟอนต์จริง (ตัวอักษรได้ชื่อใหม่ก่อนอ่าน)
    chars = getattr(page, 'chars', None) or []
    wanted = {c.get('fontname') for c in chars
              if _OUTLINE_FONT.search(c.get('fontname') or '') and _UNMAPPED_CODE.fullmatch(c.get('text') or '')
              and (float(c.get('x1', 0)) - float(c.get('x0', 0)) < 0.5 or _CID_GLYPH.fullmatch(c.get('text') or '')
                   or _BROWALLIA_FONT.search(c.get('fontname') or ''))}
    # ฟอนต์ Type0 Angsana New / Times New Roman (อัปเดต 1.28.1) — ToUnicode ชี้ผิดตัวดูจากข้อความไม่ออก ต้องเปิดฟอนต์ทุกครั้ง
    type0_texts = {}
    for c in chars:
        if _TYPE0_OUTLINE_FONT.search(c.get('fontname') or ''):
            type0_texts.setdefault(c.get('fontname'), set()).add(c.get('text') or '')
    # TH Sarabun New ที่ป้ายเลขต่ำผิด (อัปเดต 2.0.2) — เฉพาะฟอนต์ที่ใช้เลข glyph เดิม และมีตัวที่ไม่ใช่รหัส (cid:N) บนหน้า
    sarabun = {c.get('fontname') for c in chars if not _CID_GLYPH.fullmatch(c.get('text') or '')} & _sarabun_glyph_fonts(chars)
    # ฟอนต์ไทยแบบ Type0 ที่มี "(cid:N)" (อัปเดต 2.8.2) — ไม่รวมฟอนต์ที่ตัวถอดอื่นดูแลอยู่แล้ว
    thai_type0_texts = {}
    for c in chars:
        font = c.get('fontname') or ''
        if (_CID_GLYPH.fullmatch(c.get('text') or '') and not _TYPE0_OUTLINE_FONT.search(font)
                and not _SARABUN_NEW_FONT.search(font)):
            thai_type0_texts.setdefault(font, set()).add(c.get('text'))
    if not wanted and not type0_texts and not sarabun and not thai_type0_texts:
        return {}
    try:
        from pdfminer.pdfinterp import PDFResourceManager
        from pdfminer.pdftypes import resolve1, resolve_all, stream_value
        table = resolve1((page.page_obj.resources or {}).get('Font')) or {}
        manager = PDFResourceManager()
        items = list(table.values())
    except Exception:
        return {}
    found, seen = {}, {}
    for ref in items:
        try:
            spec = resolve1(ref) or {}
            name = getattr(resolve1(spec.get('BaseFont')), 'name', None)
            name = real.get(name, name)
            seen[name] = seen.get(name, 0) + 1
            subtype = getattr(resolve1(spec.get('Subtype')), 'name', None)
            if name in sarabun and subtype == 'Type0':
                codes = _sarabun_label_codes(spec, manager)
                if codes:
                    found[name] = _Type0Codes(codes)
                continue
            if name in type0_texts and subtype == 'Type0':
                codes = _type0_glyph_codes(spec, manager, type0_texts[name])
                if codes:
                    found[name] = codes
                continue
            if name in thai_type0_texts and subtype == 'Type0':
                codes = _thai_type0_glyph_codes(spec, manager, thai_type0_texts[name])
                if codes:
                    found[name] = codes
                continue
            if name not in wanted or subtype != 'TrueType':
                continue
            data = stream_value(resolve1(spec.get('FontDescriptor'))['FontFile2']).get_data()
            # ฟอนต์ย่อยเดียวกันถูกอ่านซ้ำทุกหน้าและหลายครั้งต่อหน้า — จำผลไว้ตามเนื้อฟอนต์ + ToUnicode + Encoding
            # (อัปเดต 1.25.5: Browallia New อ่านเกือบทุกหน้า เล่มจริงช้าลง 37% ถ้าไม่จำ)
            to_unicode = resolve1(spec.get('ToUnicode'))
            cache_key = (hashlib.sha1(data).digest(),
                         hashlib.sha1(stream_value(to_unicode).get_data() if to_unicode is not None else b'').digest(),
                         repr(resolve_all(spec.get('Encoding'))))
            cached = _OUTLINE_CODES_CACHE.get(cache_key)
            if cached is not None:
                if cached:
                    found[name] = dict(cached)
                continue
            tables = _sfnt_tables(data)
            font = manager.get_font(None, spec)
            codes, cmap, meanings = {}, _sfnt_byte_cmap(data, tables), {}
            for code in range(256):
                glyph = cmap.get(code, 0)
                key = _sfnt_outline_key(data, tables, glyph)
                char = ' ' if not glyph or key == _EMPTY_OUTLINE else _THAI_FONT_OUTLINES.get(key)
                try:
                    text = font.to_unichr(code)
                except Exception:
                    text = f'(cid:{code})'
                meanings.setdefault(text, set()).add(char)
                if not char:
                    continue
                if _UNMAPPED_CODE.fullmatch(text or ''):
                    codes[text] = char
            codes = _clear_digit_codes(codes, meanings)
            if len(_OUTLINE_CODES_CACHE) >= 512:
                _OUTLINE_CODES_CACHE.clear()
            _OUTLINE_CODES_CACHE[cache_key] = dict(codes)
            if codes:
                found[name] = codes
        except Exception:
            continue
    return {name: codes for name, codes in found.items() if seen.get(name) == 1}


def _clear_digit_codes(codes, meanings):
    """ตัดเลขที่ถอดแล้วไม่แน่นอนออก (อัปเดต 1.25.5) — meanings = {ข้อความ: {อักขระจริงของทุกรหัสที่ได้ข้อความนี้ (None = รูปร่างที่ไม่รู้จัก)}}

    เลขเก็บเฉพาะเมื่อทุกรหัสที่ได้ข้อความนั้นเป็น glyph เลขตัวเดียวกัน — เล่มจริงเลข 9 กับขีด "–" จริงออกมาเป็น "–" ทั้งคู่และกว้างเท่ากัน
    แยกไม่ได้ = ไม่แตะ · ข้อความที่เป็นเลขตัวนั้นอยู่แล้วไม่ต้องถอด · สระ/วรรณยุกต์คงแบบ 1.24 (แยกด้วยความกว้างศูนย์ตอนถอด)
    """
    return {text: char for text, char in codes.items()
            if char not in _OUTLINE_DIGITS or (meanings.get(text) == {char} and text != char)}


def _decode_outline_glyphs(chars, glyph_codes):
    """แทนรหัสที่ถอดได้ (_outline_glyph_codes) ด้วยอักขระจริง

    - "(cid:N)" (pdfminer ไม่มีคำแปลเลย) = แทนทุกตัว
    - อักษรอื่นที่ pdfminer เดาจากตารางรหัสของฟอนต์ ("%" "7") = แทนเฉพาะตัวกว้างศูนย์ที่ตามหลังอักษรไทยบนบรรทัดเดียวกัน
      และรูปร่างเป็นสระ/วรรณยุกต์ — ที่เหลืออาจเป็นอักษรละตินจริง ไม่แตะ
    - ฟอนต์ Browallia New และรูปร่างเป็นเลข 0-9 = แทนทุกตัว (อัปเดต 1.25.5 · _outline_glyph_codes เก็บเฉพาะข้อความที่มาจาก
      glyph เลขตัวนั้นอย่างเดียว) · TH SarabunPSK / Cordia New คงแบบ 1.24
    """
    if not glyph_codes:
        return chars
    out = []
    for c in chars:
        codes = glyph_codes.get(c.get('fontname')) or {}
        text = c.get('text') or ''
        char = codes.get(text)
        if isinstance(codes, _Type0Codes):         # ฟอนต์ Type0 (อัปเดต 1.28.1) แทนทุกตัวที่ถอดได้
            out.append({**c, 'text': char} if char else c)
            continue
        digit = char in _OUTLINE_DIGITS and _BROWALLIA_FONT.search(c.get('fontname') or '')
        if char and (_CID_GLYPH.fullmatch(text) or digit or (
                _TH_MARKS.match(char) and float(c.get('x1', 0)) - float(c.get('x0', 0)) < 0.5
                and _follows_thai_on_line(out, c))):
            c = {**c, 'text': char}
        out.append(c)
    return out


def _readable_cid_glyphs(chars):
    """แทนรหัส (cid:N) ก่อนประกอบข้อความ — ห้ามนับรหัสเป็นอักษร วงเล็บ หรือตัวพิมพ์ของข้อความในเล่ม

    รหัสเดียวกันเรียงติดกันตั้งแต่ _LEADER_RUN_MIN ตัวบนบรรทัดเดียวกัน = เส้นประ (glyph เดียวซ้ำยาวคือจุดนำ ไม่ใช่คำ
    เพราะคำมีอักษรต่างกัน) นอกนั้นเป็น _UNREADABLE_GLYPH ซึ่ง _compose_thai_line เปลี่ยนเป็นช่องว่างเมื่ออยู่ระหว่างคำ
    และคงไว้เมื่ออยู่กลางคำ (อักษรที่อ่านไม่ได้) Report.add ใช้ตัวนี้ตัดสินว่าข้อความยืนยันไม่ได้ (ส้ม)
    ไม่ผูกกับเลข cid หรือชื่อฟอนต์ — เลข cid ของ glyph เดียวกันต่างกันไปตามฟอนต์ย่อยของแต่ละไฟล์
    """
    out = list(_decode_sarabun_cids(chars))         # อัปเดต 1.12.1: ฟอนต์ TH Sarabun New ที่ไม่มี ToUnicode
    k = 0
    while k < len(out):
        if not _CID_GLYPH.fullmatch(out[k].get('text') or ''):
            k += 1
            continue
        end = k
        while (end + 1 < len(out) and _CID_GLYPH.fullmatch(out[end + 1].get('text') or '')
               and abs(float(out[end + 1].get('top', 0)) - float(out[k].get('top', 0))) < _LINE_TOLERANCE):
            end += 1
        run = out[k:end + 1]
        leader = len(run) >= _LEADER_RUN_MIN and len({c.get('text') for c in run}) == 1
        out[k:end + 1] = [{**c, 'text': _LEADER_GLYPH if leader else _UNREADABLE_GLYPH} for c in run]
        k = end + 1
    return out


_MAI_EK, _MAI_EK_AS_APOSTROPHE = '่', '’'
_THAI_TEXT_CHAR = re.compile('[ก-ฺเ-๎]')


def _follows_thai_on_line(previous, char):
    """อักขระก่อนหน้าในไฟล์เป็นอักษรไทยบนบรรทัดเดียวกันหรือไม่"""
    return bool(previous and _THAI_TEXT_CHAR.match(previous[-1].get('text') or '')
                and abs(float(previous[-1].get('top', 0)) - float(char.get('top', 0))) < _LINE_TOLERANCE)


def _thai_chars(chars, missing_sara_aa=frozenset(), glyph_codes=None):
    """แปลง "ช่องว่างกว้างศูนย์" ให้เป็นนิคหิต ก่อนประกอบข้อความ

    ฟอนต์ไทยบางตัวใน PDF map นิคหิต (ํ ซึ่งเป็นครึ่งบนของสระ ำ) ไปเป็นอักขระเว้นวรรค
    ทำให้ "จำลองทำนาย" ถูกอ่านออกมาเป็น "จา ลองทา นาย" — เจ้าหน้าที่อ่านข้อความใน
    รายงานไม่รู้เรื่องว่าหมายถึงตรงไหนของเล่ม

    แยกจากช่องว่างจริงได้ชัดเจนด้วยความกว้าง: สำรวจเล่มจริง 9 เล่มพบช่องว่างจริง
    20,303 ตัวกว้าง >= 0.5 pt ทุกตัว ส่วนกว้างศูนย์มี 62 ตัวและตามด้วยสระ า ถึง 55 ตัว
    (จำ สำ คำ ทำ ดำ นำ กำ ซ้ำ) จึงไม่ใช่การเว้นวรรคของจริงแน่นอน

    เมื่อกลายเป็นนิคหิตแล้ว _compose_thai_line จะผูกกลับเข้าพยัญชนะฐานเอง
    ได้ "จํา" แล้วรวมเป็น "จำ" ตามปกติ

    รหัส PUA ของฟอนต์ไทย (วรรณยุกต์ตัวต่ำ/เยื้องซ้าย พยัญชนะตัดเชิง) แปลงกลับเป็นอักษรจริงก่อนอย่างอื่น
    (thai_text.fix_thai_pua) ไม่งั้นวรรณยุกต์พวกนี้เป็น "อักขระกว้างศูนย์ที่ไม่ใช่สระ/วรรณยุกต์" แล้วถูกทิ้ง
    — เล่มจริง ต.ค. 2569 จึงอ่าน "ได้รับการพิจารณา" ได้ "ไดรับการพิจารณา" ทั้งเล่ม

    missing_sara_aa = ชื่อฟอนต์ที่ตาราง ToUnicode ไม่มีสระ า (ดู _fonts_missing_sara_aa)
    ของฟอนต์นั้น ำ ที่อ่านได้คือสระ า ตัวจริง ส่วน ำ ของเล่มมาจากนิคหิต + า อยู่แล้ว

    ไม้เอกที่ฟอนต์เก็บเป็น ’ (U+2019): เล่มจริง 31 ต.ค. 2569 ฟอนต์ BrowalliaNew ได้ "ทีมี" "ทัวไป" แทน "ที่มี" "ทั่วไป" แล้วฟ้องชื่อเรื่องผิด
    แปลงเป็นไม้เอกเฉพาะ ’ ที่กว้างศูนย์ และตามหลังอักษรไทยในบรรทัดเดียวกัน — เครื่องหมายคำพูดจริงมีความกว้างจึงไม่โดน
    ส่วน ’ กว้างศูนย์ที่ตามหลังอักษรอื่น และเลขหรือสัญลักษณ์กว้างศูนย์อื่น ("ที9") ยังทิ้งเหมือนเดิมตามเหตุผลข้างล่าง

    glyph_codes = วรรณยุกต์ที่ถอดจากรูปร่าง glyph ได้ (_outline_glyph_codes อัปเดต 1.24) — ถอดก่อนอย่างอื่น
    """
    out = []
    for c in _readable_cid_glyphs(_decode_outline_glyphs(chars, glyph_codes)):
        text = c.get('text') or ''
        real = fix_thai_pua(text)
        if real == _SARA_AM and c.get('fontname') in missing_sara_aa:
            real = _SARA_AA
        if real != text:
            c, text = {**c, 'text': real}, real
        zero_width = (float(c.get('x1', 0)) - float(c.get('x0', 0))) < 0.5
        if zero_width and text == ' ':
            out.append({**c, 'text': 'ํ'})     # NIKHAHIT
            continue
        if zero_width and text == _MAI_EK_AS_APOSTROPHE and _follows_thai_on_line(out, c):
            # ผูกกับฐานเดียวกับตัวก่อนหน้า ตำแหน่งจริงอาจเยื้องไปใกล้ฐานถัดไป ("ทั่ว" อยู่ใกล้ ว)
            out.append({**c, 'text': _MAI_EK, 'x0': out[-1]['x1'], 'x1': out[-1]['x1']})
            continue
        # กว้างศูนย์แต่ไม่ใช่สระ/วรรณยุกต์ = ฟอนต์ map วรรณยุกต์ผิดเป็นตัวอักษรอื่น
        # เล่มจริงเล่มหนึ่งได้ "พรีซีซั่น" ออกมาเป็น "พรีซีซั8น" และ "ที่ปรึกษา" เป็น
        # "ที8ปรึกษา" (่ กลายเป็น 8, 4, K แล้วแต่ฟอนต์ย่อย) เจ้าหน้าที่อ่านแล้วนึกว่า
        # เล่มพิมพ์ผิด ทั้งที่เล่มถูก — ทิ้งไปเพราะเดาไม่ได้ว่าเป็นวรรณยุกต์ตัวไหน
        # และ norm() ตัดวรรณยุกต์ทิ้งก่อนเทียบอยู่แล้ว ผลตัดสินจึงถูกต้องกว่าเดิมด้วย
        if zero_width and text and not _TH_MARKS.match(text):
            continue
        out.append(c)
    return out


# ลำดับที่ถูกต้องของไทยคือ พยัญชนะ + สระ + วรรณยุกต์ + การันต์
# เรียงตามพิกัด x เฉย ๆ จะได้ "ท่ี" แทน "ที่" เพราะวรรณยุกต์วางเยื้องซ้ายกว่าสระ
_MARK_ORDER = {**{c: 0 for c in 'ัิีึืฺุู็ํ'},   # สระบน-ล่าง ไม้ไต่คู้ นิคหิต
               **{c: 1 for c in '่้๊๋'},  # วรรณยุกต์ เอก โท ตรี จัตวา
               **{c: 2 for c in '์๎'}}              # การันต์ ยามักการ


def _attach_thai_marks(chars):
    """ผูก combining mark ไทยกลับเข้าพยัญชนะฐาน คืน [(char ฐาน, ฐาน+mark)] เรียงตาม x

    mark ของไทยเป็นอักขระกว้างศูนย์ (x0 == x1) ที่วางไว้ตรงขอบขวาของพยัญชนะฐานพอดี
    จึงผูกกลับเข้าฐานที่ขอบขวาใกล้ที่สุดได้ แล้วเรียง สระ → วรรณยุกต์ → การันต์

    "ช่องว่าง" ต้องไม่นับเป็นฐาน — เล่มจริง (เล่มที่ 6) วางการันต์ของ "ทวีศักดิ์" ไว้
    ห่างจาก ด เล็กน้อยจนขอบขวาของช่องว่างที่ตามมาใกล้กว่า mark จึงไปเกาะช่องว่าง
    ได้ "ทวีศักดิ ์สมานชื่น" — เจ้าหน้าที่อ่านรายงานแล้วนึกว่าระบบอ่านชื่อผิดคน
    """
    bases = sorted((c for c in chars if not _TH_MARKS.match(c['text'])),
                   key=lambda c: float(c['x0']))
    if not bases:
        return []
    anchors = [b for b in bases if b['text'].strip()] or bases
    attached = {id(b): [] for b in bases}
    for m in chars:
        if _TH_MARKS.match(m['text']):
            base = min(anchors, key=lambda b: abs(float(b['x1']) - float(m['x0'])))
            attached[id(base)].append(m)
    out = []
    for b in bases:
        marks = ''.join(m['text'] for m in sorted(
            attached[id(b)],
            key=lambda m: (_MARK_ORDER.get(m['text'], 1), float(m['x0']))))
        out.append((b, b['text'] + marks))
    return out


# เกณฑ์เว้นวรรคจากระยะห่าง (สัดส่วนของขนาดตัวอักษร) — อัปเดต 1.19.1 (เจ้าของ 1 ธ.ค. 2569)
# บรรทัดที่ไฟล์มี glyph ช่องว่างจริง: เว้นวรรคตาม glyph · ระยะห่างที่ไม่มี glyph เว้นเฉพาะที่กว้างเกิน 0.3 เท่าของขนาด (คอลัมน์ แท็บ)
# บรรทัดที่ไม่มี glyph ช่องว่างเลย: เว้นเมื่อห่างเกิน 0.12 เท่าของขนาด (ไม่ต่ำกว่า 1.2 จุดเดิม)
_SPACE_GAP_WITH_GLYPHS = 0.3
_SPACE_GAP_NO_GLYPHS = 0.12


def _char_mid(c):
    return (float(c['x0']) + float(c['x1'])) / 2


# ช่องว่างที่วาดทับตัวเลข (อัปเดต 2.7.1 เจ้าของ 28 ธ.ค. 2569 "ทำไมถึงอ่านได้เลขหน้า 2027 ซึ่งมันไม่มีนะ") — เล่มจริงหัวกระดาษ "124"
# มี glyph ช่องว่างเริ่มที่ x0 506.7 ซ้อนอยู่บน "1" (506.5–512.5) และ "2" เริ่มที่ 512.5 ชิดกันพอดี ระบบจึงอ่านได้ "1 24" อ่านเลขหน้า
# ไม่ได้ 22 หน้า · ตัดเฉพาะช่องว่างที่เริ่มในตัวเลขซึ่งชิดตัวเลขถัดไป บนบรรทัดที่มีแต่ตัวเลขกับช่องว่าง (บรรทัดเลขหน้า) —
# ตัวเลขสองจำนวนที่เว้นห่างจริง (ช่องว่างเริ่มหลังขอบขวาของตัวเลข) ไม่รวมกัน
_DIGIT_TOUCH = 0.5          # ตัวเลขที่ห่างกันไม่เกินนี้ (จุด) = ชิดกัน
_ROW_TOP_TOLERANCE = 1.0


def _overlaid_digit_spaces(chars):
    """glyph ช่องว่างที่วาดทับตัวเลขซึ่งชิดตัวเลขถัดไป บนบรรทัดที่มีแต่ตัวเลขกับช่องว่าง → [char] (ว่าง = ไม่มี)"""
    rows = []
    for c in sorted((c for c in chars or () if (c.get('text') or '') in '0123456789 ' and c.get('text')),
                    key=lambda c: float(c.get('top', 0))):
        if rows and abs(float(c.get('top', 0)) - float(rows[-1][0].get('top', 0))) <= _ROW_TOP_TOLERANCE:
            rows[-1].append(c)
        else:
            rows.append([c])
    tops = {}
    for c in chars or ():
        if (c.get('text') or '').strip() and c.get('text') not in '0123456789':
            tops.setdefault(round(float(c.get('top', 0))), True)
    drop = []
    for row in rows:
        digits = [c for c in row if c['text'] != ' ']
        spaces = [c for c in row if c['text'] == ' ']
        if len(digits) < 2 or not spaces:
            continue
        top = float(digits[0].get('top', 0))
        if any(abs(key - top) <= _ROW_TOP_TOLERANCE + 0.5 for key in tops):
            continue                    # บรรทัดมีอักษรอื่น — ไม่ใช่บรรทัดเลขหน้าล้วน
        for s in spaces:
            x = float(s['x0'])
            for d in digits:
                if float(d['x0']) < x < float(d['x1']) and any(
                        e is not d and abs(float(e['x0']) - float(d['x1'])) <= _DIGIT_TOUCH for e in digits):
                    drop.append(s)
                    break
    return drop


def page_words(pdf_page, **kwargs):
    """extract_words ของหน้า โดยไม่นับช่องว่างที่วาดทับตัวเลข (_overlaid_digit_spaces) — หน้าที่ไม่มีได้ผลเดิมทุกตัว"""
    real_font_names(pdf_page)                  # อัปเดต 2.8.2: คำได้ชื่อฟอนต์จริง (ดูตัวหนาของหัวบท)
    drop = _overlaid_digit_spaces(getattr(pdf_page, 'chars', None) or [])
    if not drop:
        return pdf_page.extract_words(**kwargs)
    ids = {id(c) for c in drop}
    return pdf_page.filter(lambda obj: id(obj) not in ids).extract_words(**kwargs)


def _compose_thai_line(chars):
    """ประกอบข้อความ 1 บรรทัดจาก chars โดยผูก combining mark ไทยกลับเข้าพยัญชนะฐาน

    เว้นวรรค (อัปเดต 1.19.1 เจ้าของ 1 ธ.ค. 2569): เดิมใส่ช่องว่างทุกที่ที่ห่างเกิน 1.2 จุด — การจัดกระจายแบบไทยดันอักษรห่างกัน
    1.3–1.9 จุด จึงได้ช่องว่างปลอมกลางคำ (เล่มจริง "คณะกรรมการที่ ปรึกษาวิทยานิพนธ์" ห่าง 1.37 จุด ส่วนช่องว่างจริงในไฟล์ 2.5–3.6 จุด)
    ตอนนี้ใช้ glyph ช่องว่างจริงของไฟล์ (กึ่งกลาง glyph อยู่ระหว่างกึ่งกลางของสองอักษร — glyph อาจเหลื่อมอักษรข้าง ๆ ในบรรทัดที่บีบ)
    ระยะห่างที่ไม่มี glyph เว้นเฉพาะที่กว้างจริง (คอลัมน์ชื่อสองคอลัมน์ แท็บ) · บรรทัดที่ไฟล์ไม่มี glyph ช่องว่างใช้เกณฑ์ตามขนาด
    วัดกับเล่มจริง 3 เล่ม 40 แผ่นแรก: ช่องว่างจริงไม่หายเลย · ช่องว่างปลอม 602→0, 620→90, 292→136 (ที่เหลือคือช่องคอลัมน์/แท็บ)
    """
    overlaid = _overlaid_digit_spaces(chars)
    if overlaid:
        chars = [c for c in chars if not any(c is s for s in overlaid)]
    pieces = _attach_thai_marks(chars)
    if not pieces:
        return ''
    spaces = [c for c in chars if c.get('text') == ' ']
    parts, prev = [], None
    for b, text in pieces:
        if prev is not None:
            gap = float(b['x0']) - float(prev['x1'])
            size = float(b.get('size') or prev.get('size') or 12)
            if spaces:
                real = any(_char_mid(prev) < _char_mid(s) < _char_mid(b) for s in spaces)
                wide = real or gap > _SPACE_GAP_WITH_GLYPHS * size
            else:
                wide = gap > max(1.2, _SPACE_GAP_NO_GLYPHS * size)
            if wide:
                parts.append(' ')
        parts.append(text)
        prev = b
    line = re.sub(r' +', ' ', ''.join(parts))
    # นิคหิต + า = ำ  ส่วน นิคหิต + ำ เกิดจากไฟล์ที่มี ำ อยู่แล้วและยังใส่นิคหิตซ้ำมาให้
    # (ถ้าไม่ยุบจะได้ "คํำสํำคัญ" แทน "คำสำคัญ") และ นิคหิต + วรรณยุกต์ + า คือ "น้ำ" ที่ระบบอ่านจาก
    # PDF ได้ลำดับ "นํ้า" — รวมทุกแบบเป็น ำ (ดู thai_text.fold_sara_am)
    # รหัสอ่านไม่ได้ระหว่างคำ = ช่องว่าง (ดู _readable_cid_glyphs)
    line = re.sub(r' +', ' ', _GLYPH_BETWEEN_WORDS.sub(' ', line))
    return fold_sara_am(line).strip()


def top_lines(page_text, k=10):
    return [l.strip() for l in page_text.split('\n') if l.strip()][:k]


def _is_blank_page_text(page_text):
    """Treat a page containing only its printed page label as blank content."""
    lines = [line.strip() for line in (page_text or '').splitlines() if line.strip()]
    return not any(
        not re.fullmatch(r'(?:\d{1,3}|[ivxlcdm]+|[ก-ฮ])', line, re.I)
        for line in lines
    )


# เศษที่ติดมากับบรรทัดเลขหน้า — เส้นคั่น/จุดไข่ปลา/หัวกระดาษที่เป็นสัญลักษณ์ล้วน
# เล่มจริงพบบรรทัดเลขหน้าเป็น ". 1" ทุกหน้าคี่ (จุดของเส้นตกแต่งติดมาด้วย)
# ถ้าไม่ปัดออก ระบบจะอ่านเลขหน้าไม่ได้ 119 จาก 177 หน้า แล้วฟ้อง "เลขหน้ากระโดด" 45 ข้อ
# สัญลักษณ์เดี่ยวจิ๋วในแถบหัวกระดาษ (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569) — เล่มจริงมี "`" ขนาด 9 จุดที่ซ้ายสุดของแถบตั้งแต่
# แผ่น 25 ข้อความจึงเป็น "` 11" อ่านเลขหน้าไม่ได้ทั้งเล่ม ตำแหน่งขึ้น "หน้าไม่ระบุเลข" และข้อหัวกระดาษส้ม 110 หน้า
# ตัดเฉพาะที่หัว/ท้ายของบรรทัดหรือคำ ตัวอักษรและข้อความจริงไม่ถูกแตะ
_PAGE_STRAY_MARKS = "`´'’‘^~¨ˋˊ"
_PAGE_LABEL_NOISE = re.compile(rf'^[\s.\-—–_•·|:{_PAGE_STRAY_MARKS}]+|[\s.\-—–_•·|:{_PAGE_STRAY_MARKS}]+$')
_HEADER_STRAY_MARKS = re.compile(rf'^[{_PAGE_STRAY_MARKS}]+|[{_PAGE_STRAY_MARKS}]+$')


# หัวกระดาษแบบเก่า "Fac. of Grad. Studies, Mahidol Univ. M.P.H / 1" — เลขหน้าอยู่หลัง "/" (เจ้าของตรวจเล่มจริง 31 ต.ค. 2569)
# เดิมอ่านไม่ได้ ตำแหน่งทั้งเล่มขึ้น "หน้าไม่ระบุเลข" และได้แดงผิด "9 หน้าไม่ได้พิมพ์เลขหน้า"
# ต้องมีช่องว่างหน้า "/" ต่อจากตัวอักษร และเลขโรมันใช้แค่ i v x l — ไม่ให้เนื้อหาบรรทัดแรก "5 mg/dL" "CD/DVD" "อัตรา 3 / 10" กลายเป็นเลขหน้า
# เล่มจริง 5 พ.ย. 2569 พิมพ์ "Thesis/ iv" (ไม่มีช่องว่างหน้า "/" แต่มีหลัง) จึงรับเมื่อมีช่องว่างข้างใดข้างหนึ่ง
# ไม่มีช่องว่างเลยทั้งสองข้าง ("km/l" "Type/II") ยังไม่ใช่เลขหน้า
_RUNNING_HEAD_LABEL = re.compile(r'^.*(?:[^\W\d_]|[.)])(?:\s+/\s*|/\s+)(\d{1,4}|[ivxl]{1,8}|[ก-ฮ])$', re.I)
# จุดไข่ปลาของรายการสารบัญที่ตกบรรทัด ".... 61" ไม่ใช่เลขหน้า — เดิมอ่านเป็นเลขหน้า 61 ได้แดงผิด 2 ข้อและข้อสังเกตผิด 1 ข้อ
_DOT_LEADER_RUN = re.compile(r'\.{2,}|…')


def _running_head_label(line):
    """เลขหน้าจากหัวกระดาษแบบ "ข้อความ / เลข" — '' ถ้าไม่ใช่บรรทัดแบบนี้"""
    found = _RUNNING_HEAD_LABEL.match((line or '').strip())
    return found.group(1) if found else ''


def _without_running_head(page_text):
    """ตัดหัวกระดาษแบบ "ข้อความ / เลข" ออก — ไม่ใช่เนื้อหาของหน้า ห้ามยกไปอ้างว่าเป็นชื่อเรื่องหรือบรรทัดปริญญา"""
    lines = (page_text or '').splitlines()
    for k, line in enumerate(lines):
        if line.strip():
            return '\n'.join(lines[:k] + lines[k + 1:]) if _running_head_label(line) else (page_text or '')
    return page_text or ''


def _extract_page_label(page_text):
    """Read the page label printed at the top or bottom of a document page."""
    return page_label_line(page_text)[0]


def page_label_line(page_text):
    """เลขหน้าที่อ่านได้ และบรรทัดที่ได้มา → (เลข, "running"/"first"/"last") หรือ ("", "") — ตัวอ่านของ _extract_page_label"""
    # บรรทัดที่มีแต่สัญลักษณ์จิ๋วหรือเส้นคั่น (_PAGE_LABEL_NOISE) ไม่ใช่บรรทัดของหน้า — เล่มจริงมี "`" 9 pt เหนือเลขหน้า
    # เส้นฐานสูงกว่าเลขหน้า 7 pt พอจัดบรรทัดตามเส้นฐาน (5 พ.ย. 2569) จึงแยกเป็นบรรทัดของตัวเอง แล้วอ่านเลขหน้าไม่ได้ทั้งเล่ม
    lines = [line.strip() for line in (page_text or '').splitlines()
             if _PAGE_LABEL_NOISE.sub('', line.strip())]
    candidates = (lines[:1] + lines[-1:]) if lines else []
    running = _running_head_label(lines[0]) if lines else ''
    if running:
        return (str(int(running)) if running.isdigit() else running.lower()), "running"
    for where, raw in zip(("first", "last") if len(lines) > 1 else ("first",), candidates):
        if _DOT_LEADER_RUN.search(raw):
            continue
        candidate = _PAGE_LABEL_NOISE.sub('', raw)
        if re.fullmatch(r'\d{1,4}', candidate):
            return str(int(candidate)), where
        if re.fullmatch(r'[ivxlcdm]{1,10}', candidate, re.I):
            return candidate.lower(), where
        if re.fullmatch(r'[ก-ฮ]', candidate):
            return candidate, where
    return "", ""


def label_word_mid_page(words, width, height, label):
    """เลขที่อ่านได้อยู่กลางหน้า ไม่ใช่ขอบบน/ขอบล่าง (อัปเดต 2.7.1) — เห็นคำของเลขนั้นนอกแถบขอบทั้งสอง และไม่มีในแถบขอบเลย

    เล่มจริง: เนื้อความหน้าประวัติจบด้วยบรรทัด "2027." ที่ 65% ของหน้า _extract_page_label อ่านบรรทัดสุดท้ายเป็นเลขหน้า
    ได้เหลือง "สารบัญระบุหน้า 124 แต่หัวข้อเริ่มจริงหน้า 2027" และ "ข้ามเลขหน้า 124–2026" · แถบขอบเดียวกับ page_number_spot ·
    หน้าแนวนอนไม่ตัดสิน (เลขหน้าหมุนที่ขอบขวา) · ไม่เห็นคำนั้นเลย = ไม่ตัดสิน
    """
    if not label or not width or not height or width > height:
        return False
    upright = [w for w in words or () if w.get('upright', True) and 'top' in w and 'bottom' in w
               and _word_is_label(w.get('text'), label)]
    if not upright:
        return False
    top_edge = max(header_band_bottom(words, height), _NUMBER_EDGE * height)
    return not any(float(w['top']) < top_edge or float(w['bottom']) > height * (1 - _NUMBER_EDGE) for w in upright)


def _word_is_label(text, label):
    """คำนี้คือเลขหน้านี้ (ตัดสัญลักษณ์หัว/ท้ายแบบ page_number_spot)"""
    token = re.sub(r'^\W+|\W+$', '', _PAGE_LABEL_NOISE.sub('', fix_thai_pua(text or '')).strip())
    if label.isdigit():
        return bool(re.fullmatch(r'[0-9]{1,4}', token)) and int(token) == int(label)
    return bool(token) and token.lower() == label.lower()


def drop_unlikely_last_line_labels(page_labels, pages, mid_page, sheet_count):
    """ไม่นับเลขที่อ่านจากบรรทัดสุดท้ายของหน้าเป็นเลขหน้า เมื่ออยู่กลางหน้า (mid_page) หรือเป็นเลขอารบิกเกินจำนวนแผ่นของไฟล์
    (ปีอย่าง "2027" ที่ท้ายหน้า) — แก้ page_labels ในที่ (อัปเดต 2.7.1) · เลขจากบรรทัดแรก/หัวกระดาษไม่แตะ ·
    เลขที่ขอบล่างจริงยังอ่านเหมือนเดิม (กฎเลขหน้าต้องอยู่มุมขวาบนของ 2.4 ยังเห็น) · เล่มที่เลขหน้าไม่เริ่มที่ 1 ไม่เกินจำนวนแผ่น"""
    for i in list(page_labels):
        label, where = page_label_line(pages[i])
        if where != "last" or label != page_labels[i]:
            continue
        if i in mid_page or (label.isdigit() and int(label) > sheet_count):
            del page_labels[i]


# พยัญชนะไทยที่ใช้เป็นเลขหน้าส่วนนำ เรียงตามลำดับ ก ข ค ง ...
_THAI_PAGE_LETTERS = "กขคงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ"

_PAGE_LABEL_STYLE_NAME = {
    "roman": "เลขโรมัน (i, ii, iii)",
    "thai": "พยัญชนะไทย (ก, ข, ค)",
    "arabic": "เลขอารบิก (1, 2, 3)",
}


def _page_label_order(label):
    """แปลงเลขหน้าเป็น (ชนิด, ลำดับ) เพื่อตรวจความต่อเนื่อง — (None, None) ถ้าอ่านไม่ออก"""
    label = (label or "").strip()
    if not label:
        return None, None
    if label.isdigit():
        return "arabic", int(label)
    if label in _THAI_PAGE_LETTERS:
        return "thai", _THAI_PAGE_LETTERS.index(label) + 1
    value = _roman_to_int(label)
    return ("roman", value) if value else (None, None)


def _is_header_page_label(token, front=False, front_style=None):
    """เลขหน้าที่ยอมให้อยู่ในหัวกระดาษได้ ตามส่วนของเล่มและภาษาของเล่ม

    ส่วนนำ: เล่มหลักสูตรไทย ("thai") พยัญชนะไทย (ก ข ค) · เล่มอังกฤษ ("roman") เลขโรมัน
    (i ii iii) · ยังไม่รู้ภาษาเล่ม (None) รับได้ทั้งสองแบบ · ส่วนเนื้อหา/ส่วนท้าย: เลขอารบิกเท่านั้น
    """
    if front:
        roman = bool(re.fullmatch(r'[ivxlcdm]{1,10}', token, re.I))
        thai = bool(re.fullmatch(r'[ก-ฮ]', token))
        if front_style == "thai":
            return thai
        if front_style == "roman":
            return roman
        return roman or thai
    return bool(re.fullmatch(r'\d{1,4}', token))


_HEADER_BAND = 0.08
# หัวกระดาษบางเล่มอยู่ต่ำกว่า 8% (เล่มจริง 5 พ.ย. 2569 อยู่ราว 8.5% ระบบจึงไม่ตรวจหัวกระดาษเลยทั้งเล่ม) — ดูบรรทัดบนสุดของหน้าด้วย
# เมื่ออยู่เหนือระยะนี้ ตัวอักษรไม่ใหญ่กว่าเนื้อความ และเว้นช่องห่างจากบรรทัดถัดไปชัดเจน (หัวกระดาษแยกจากเนื้อความเสมอ)
# หัวบท/ชื่อเรื่องตัวใหญ่ และบรรทัดแรกของเนื้อความที่ห่างบรรทัดถัดไปตามระยะบรรทัดปกติ จึงไม่ถูกนับเป็นหัวกระดาษ
_HEADER_LINE_MAX = 0.11
_HEADER_GAP_RATIO = 1.5


def header_band_bottom(words, height):
    """ขอบล่างของแถบหัวกระดาษ (พิกัด top) — อย่างน้อย _HEADER_BAND ของความสูงหน้า"""
    cutoff = height * _HEADER_BAND
    rows = sorted((w for w in words or () if 'top' in w and 'bottom' in w), key=lambda w: float(w['top']))
    if not rows:
        return cutoff
    first_top = float(rows[0]['top'])
    if first_top < cutoff or first_top >= height * _HEADER_LINE_MAX:
        return cutoff
    line = [w for w in rows if float(w['top']) - first_top <= _LINE_TOLERANCE]
    rest = [w for w in rows if float(w['top']) - first_top > _LINE_TOLERANCE]
    if not rest:
        return cutoff
    line_bottom = max(float(w['bottom']) for w in line)
    line_height = line_bottom - first_top
    body = sorted(float(w['bottom']) - float(w['top']) for w in rest)
    body_height = body[len(body) // 2]
    gap = float(rest[0]['top']) - line_bottom
    if line_height <= body_height + 0.5 and gap >= _HEADER_GAP_RATIO * line_height:
        return line_bottom + 0.1
    return cutoff


def header_tokens(pdf_page, words=None, widen=True):
    """คำทั้งหมดในแถบหัวกระดาษ (บนสุดของหน้า) เรียงตามที่ pdfplumber อ่านได้

    เลขหน้าอยู่ในระยะขอบบน (~5-6% ของความสูง) ส่วนเนื้อความเริ่ม ~9%+ จึงตัดที่ 8%
    เพื่อดูเฉพาะแถบหัวกระดาษ · words = คำของหน้าที่ดึงไว้แล้ว (ไม่ต้องดึงซ้ำ)
    widen=False = ตัดที่ 8% ตายตัว ไม่ขยายแถบตามบรรทัดบนสุด (header_band_bottom) — ใช้กับหน้าปก (อัปเดต 1.15)
    """
    height = float(getattr(pdf_page, 'height', 0) or 0)
    if not height:
        return []
    words = (page_words(pdf_page) if words is None else words) or []
    cutoff = header_band_bottom(words, height) if widen else height * _HEADER_BAND
    band = [word for word in words if float(word.get('top', height)) < cutoff]
    # เลขหน้าที่เป็นรหัส glyph (อัปเดต 2.0.3 ต่อจาก 2.0.2 เจ้าของสั่ง "ให้ทีมแก้" 18 ธ.ค. 2569): เลขหน้าส่วนนำ ก ข ค ของฟอนต์
    # TH Sarabun New ที่ไม่มี ToUnicode extract_words อ่านได้ "(cid:214)" แล้วนับเป็น "ข้อความอื่นในหัวกระดาษ" ทุกหน้า
    # อ่านแถบนี้ใหม่ผ่านตัวถอดรหัส glyph (แบบ _sig_words) เฉพาะเมื่อแถบมีรหัส (cid:N) — หัวกระดาษที่อ่านได้อยู่แล้วไม่แตะ
    # แถบยังตัดที่เดิม (คำนวณจากคำของ extract_words) · ถอดไม่ได้ = ใช้คำเดิม
    if pdf_page is not None and any(_CID_GLYPH.search(word.get('text') or '') for word in band):
        try:
            decoded = [word for word in _sig_words(pdf_page) if float(word.get('top', height)) < cutoff]
        except Exception:
            decoded = []
        if decoded:
            band = decoded
    tokens = []
    for word in band:
        # รหัส PUA ของฟอนต์ไทยที่ดึงมาเป็นกล่อง แปลงกลับเป็นอักษรจริงก่อน (thai_text.fix_thai_pua)
        token = fix_thai_pua(word.get('text', '') or '').strip()
        # สัญลักษณ์เดี่ยวไม่ใช่ "ข้อความอื่น" ในหัวกระดาษ และเลขหน้าที่ติดสัญลักษณ์ก็ยังเป็นเลขหน้า (อัปเดต 1.8.3)
        token = _HEADER_STRAY_MARKS.sub('', token)
        if token:
            tokens.append(token)
    return tokens


def edge_page_number_hint(words, width, height):
    """แถบหัว/ท้ายกระดาษมีอะไรที่อาจเป็นเลขหน้าไหม — กันข้อ "ไม่ได้พิมพ์เลขหน้าไว้" ของส่วนเนื้อหา (อัปเดต 1.8)

    _extract_page_label อ่านเลขหน้าเฉพาะบรรทัดแรก/สุดท้ายที่เป็นเลขล้วน เล่มจริง (ต.ค. 2569) พิมพ์เลขหน้าครบทุกหน้า
    แต่อ่านไม่ได้ 63 หน้า: เลขอยู่บรรทัดเดียวกับ running head (52) · หน้าแนวนอนที่เลขเลยแถบ 8% ของความสูงไปนิด (8) ·
    เลขติดกับตัวอักษรข้างหน้า (3) — ข้อนี้เป็นสีแดง จึงนับว่า "มีเลขหน้า" เมื่อแถบขอบบน/ล่างมีตัวเลข หรือมีคำอังกฤษ
    สั้น ๆ (ฟอนต์ที่ map ตัวเลขเป็นตัวอักษร ดู unreadable_id_digits) · วัดแถบจากด้านยาวของหน้า หน้าแนวนอนจึงได้แถบเท่าหน้าตั้ง
    """
    if not height:
        return False
    band = 0.08 * max(width or 0, height)
    top_band = max(band, header_band_bottom(words, height))
    for word in words or ():
        if not (float(word.get('top', band)) < top_band or float(word.get('bottom', 0)) > height - band):
            continue
        token = fix_thai_pua(word.get('text', '') or '').strip()
        if re.search(r'\d', token) or re.fullmatch(r'[A-Za-z]{1,4}', token):
            return True
    return False


def rotated_page_label(words, width, height):
    """เลขหน้าที่พิมพ์เป็นตัวอักษรหมุน (upright=False) ที่ขอบหน้า — '' ถ้าไม่มี (อัปเดต 1.8)

    หน้าตารางแนวนอนของเล่มจริง (ต.ค. 2569) พิมพ์เลขหน้าแนวตั้งที่ขอบขวา _page_text จัดบรรทัดตาม top อักษรหมุน
    แต่ละตัวจึงเป็นบรรทัดของตัวเอง _extract_page_label ได้แค่หลักเดียว ("44" → "4", "103" → "3") แล้วฟ้องเลขหน้า
    ไม่ต่อเนื่องผิด 13 ข้อ — คำของ pdfplumber รวมอักษรหมุนเป็นคำเดียวถูกต้อง จึงอ่านเลขจากคำ (ตัวเลขล้วน ที่ขอบ 12%)
    """
    edge_x, edge_y = 0.12 * (width or 0), 0.12 * (height or 0)
    for word in words or ():
        if word.get('upright', True):
            continue
        token = (word.get('text') or '').strip()
        if not re.fullmatch(r'\d{1,4}', token):
            continue
        if (float(word.get('x0', edge_x)) < edge_x or float(word.get('x1', 0)) > (width or 0) - edge_x
                or float(word.get('top', edge_y)) < edge_y or float(word.get('bottom', 0)) > (height or 0) - edge_y):
            return str(int(token))
    return ""


def merge_rotated_labels(page_labels, rotated_labels, edge_numbered):
    """ใช้เลขหน้าอักษรหมุน (rotated_page_label) แทนเลขที่อ่านจากข้อความ — แก้ page_labels / edge_numbered ในที่

    ข้อความของหน้าเหลือหลักเดียวของเลขนั้นที่บรรทัดแรก/สุดท้าย ("44" อ่านได้ "4") จึงใช้ทั้งคำเมื่อเลขที่อ่านได้เป็นหัว
    หรือท้ายของมัน · อ่านจากข้อความไม่ได้เลย = ไม่เชื่อเป็นเลขหน้า (อาจเป็นตัวเลขในตารางที่หมุน) แต่ก็ไม่นับว่าหน้านั้น
    ไม่ได้พิมพ์เลขหน้า (_report_unnumbered_body_pages) · หน้าที่ไม่มีอักษรหมุนไม่เปลี่ยน
    """
    for i, label in rotated_labels.items():
        read = page_labels.get(i, "")
        if read and (label.startswith(read) or label.endswith(read)):
            page_labels[i] = label
        elif not read:
            edge_numbered.add(i)


# ---------- เลขหน้าต้องอยู่มุมขวาบน (อัปเดต 2.4 PAGE.NUMBER_POSITION เจ้าของอนุมัติ "แดง") ----------
# แถบขอบบน/ล่างที่เลขหน้าอยู่ได้ (สัดส่วนความสูงหน้า) · ชิดขวา = ขอบขวาของเลขเลย 75% ของความกว้างหน้า
# วัดกับคลัง 96 เล่ม: เลขหน้ามุมขวาบนจริงขอบขวาอยู่ที่ 80–92% ของความกว้าง เลขกึ่งกลาง ~50% · ชิดซ้าย ~15%
_NUMBER_EDGE = 0.12
_NUMBER_RIGHT_MIN = 0.75
_NUMBER_ROW_TEXT = re.compile(r'[0-9A-Za-zก-๙]')


def page_number_spot(words, width, height, label):
    """ตำแหน่งเลขหน้าที่พิมพ์บนหน้านี้ ("top"/"bottom", x0/ความกว้าง, x1/ความกว้าง) — None ถ้าบอกไม่ได้ (อัปเดต 2.4)

    label = เลขหน้าที่อ่านได้จากบรรทัดแรก/สุดท้าย (_extract_page_label) · หาคำที่เป็นเลขนั้นในแถบขอบบนก่อน แล้วขอบล่าง
    นับเฉพาะคำที่อยู่ตัวเดียวในแถว (เซลล์ตารางมีคำอื่นในแถวเดียวกัน · หัวกระดาษแบบ "ชื่อเรื่อง / 5" ก็ไม่นับ — ไม่ฟันธง)
    หน้าแนวนอน (กว้างกว่าสูง) ไม่ตัดสิน — เลขหน้าของหน้าตารางแนวนอนพิมพ์แนวตั้งที่ขอบขวา (rotated_page_label)
    """
    if not label or not width or not height or width > height:
        return None

    def is_label(text):
        token = re.sub(r'^\W+|\W+$', '', _PAGE_LABEL_NOISE.sub('', fix_thai_pua(text or '')).strip())
        if label.isdigit():
            return bool(re.fullmatch(r'[0-9]{1,4}', token)) and int(token) == int(label)
        return bool(token) and token.lower() == label.lower()

    upright = [w for w in words or () if w.get('upright', True) and 'top' in w and 'bottom' in w]

    def alone(word):
        return not any(other is not word and abs(float(other['top']) - float(word['top'])) <= _LINE_TOLERANCE
                       and _NUMBER_ROW_TEXT.search(other.get('text') or '') for other in upright)

    top_edge = max(header_band_bottom(upright, height), _NUMBER_EDGE * height)
    top = [w for w in upright if float(w['top']) < top_edge and is_label(w.get('text')) and alone(w)]
    bottom = [w for w in upright if float(w['bottom']) > height * (1 - _NUMBER_EDGE)
              and is_label(w.get('text')) and alone(w)]
    if top:
        word, where = min(top, key=lambda w: float(w['top'])), "top"
    elif bottom:
        word, where = max(bottom, key=lambda w: float(w['bottom'])), "bottom"
    else:
        return None
    return where, float(word['x0']) / width, float(word['x1']) / width


def page_number_position_pages(spots, page_labels, cover_idx, skip=()):
    """(หน้าที่เลขหน้าอยู่ด้านล่าง, หน้าที่อยู่ด้านบนแต่ไม่ชิดขวา) เป็นดัชนีหน้าเรียงตามไฟล์ (อัปเดต 2.4)

    ไม่ตัดสิน: หน้าปก · หน้าใน skip (เลขหน้าอักษรหมุนของหน้าตารางแนวนอน) · หน้าที่ไม่มีเลขหน้า (ข้อเดิมดูแล) ·
    หน้าที่ไม่อยู่ในช่วงเลขต่อเนื่อง (หน้าติดกันในไฟล์อย่างน้อย _NUMBER_RUN_MIN หน้าที่เลขชนิดเดียวกันเรียงทีละ 1) — ตัวเลขในตาราง
    ที่บังเอิญอยู่บรรทัดแรก/สุดท้ายของหน้าไม่ใช่เลขหน้า (วัดกับคลัง: เอกสารที่ไม่ใช่เล่มมีตัวเลขสุ่มแบบนี้ 13 หน้า
    และมีสองหน้าติดกันที่บังเอิญเป็น 21, 22)
    """
    in_run = _sequence_run_pages(page_labels)
    bottom, off_right = [], []
    for i, spot in sorted(spots.items()):
        if not spot or i == cover_idx or i in skip or i not in in_run:
            continue
        where, _x0, x1 = spot
        if where == "bottom":
            bottom.append(i)
        elif x1 < _NUMBER_RIGHT_MIN:
            off_right.append(i)
    return bottom, off_right


_NUMBER_RUN_MIN = 3


def _sequence_run_pages(page_labels):
    """ดัชนีหน้าที่อยู่ในช่วงเลขหน้าต่อเนื่องยาวอย่างน้อย _NUMBER_RUN_MIN หน้า (หน้าติดกันในไฟล์ เลขชนิดเดียวกันเพิ่มทีละ 1)"""
    pages, run = set(), []
    for i in sorted(page_labels):
        kind, value = _page_label_order(page_labels[i])
        if kind and run and run[-1][0] == i - 1 and run[-1][1] == kind and run[-1][2] == value - 1:
            run.append((i, kind, value))
        else:
            if len(run) >= _NUMBER_RUN_MIN:
                pages.update(k for k, _kind, _value in run)
            run = [(i, kind, value)] if kind else []
    if len(run) >= _NUMBER_RUN_MIN:
        pages.update(k for k, _kind, _value in run)
    return pages


def page_label_runs(indices, page_labels):
    """ช่วงเลขหน้าตามที่พิมพ์ เช่น "หน้า i–iii, 1–126" — หน้าติดกันในไฟล์ที่เลขต่อกันรวมเป็นช่วงเดียว (อัปเดต 2.4)"""
    runs = []
    for i in indices:
        kind, value = _page_label_order(page_labels[i])
        if runs and runs[-1]["last"] == i - 1 and runs[-1]["kind"] == kind and runs[-1]["value"] == value - 1:
            runs[-1].update(last=i, kind=kind, value=value, end=page_labels[i])
        else:
            runs.append({"last": i, "kind": kind, "value": value, "start": page_labels[i], "end": page_labels[i]})
    return "หน้า " + ", ".join(r["start"] if r["start"] == r["end"] else f'{r["start"]}–{r["end"]}' for r in runs)


def _report_page_number_position(rep, bottom, off_right, page_labels):
    """ข้อเดียวทั้งเล่ม แยกด้านล่าง / ด้านบนแต่ไม่ชิดขวา (อัปเดต 2.4) · เลขหน้าส่วนนำ (โรมัน/พยัญชนะไทย) ล้วน = ส่วนนำ"""
    if not bottom and not off_right:
        return
    every = bottom + off_right
    part = "body" if any(_page_label_order(page_labels[i])[0] == "arabic" for i in every) else "front_matter"
    expected = "เลขหน้าต้องอยู่มุมขวาบนของหน้า"
    fix = "ย้ายเลขหน้าไปไว้ที่หัวกระดาษชิดขวา"
    if bottom and off_right:
        rep.add(PAGE_NUMBER_POSITION_ZONE, part, "เลขหน้า",
                f"เลขหน้าอยู่ด้านล่างของหน้า {len(bottom)} หน้า: {page_label_runs(bottom, page_labels)} "
                f"และอยู่ด้านบนแต่ไม่ชิดขวา {len(off_right)} หน้า: {page_label_runs(off_right, page_labels)}",
                expected, fix, "PAGE.NUMBER_POSITION")
    elif bottom:
        rep.add(PAGE_NUMBER_POSITION_ZONE, part, "เลขหน้า",
                f"เลขหน้าอยู่ด้านล่างของหน้า {len(bottom)} หน้า: {page_label_runs(bottom, page_labels)}",
                expected, fix, "PAGE.NUMBER_POSITION")
    else:
        rep.add(PAGE_NUMBER_POSITION_ZONE, part, "เลขหน้า",
                f"เลขหน้าอยู่ด้านบนแต่ไม่ชิดขวา {len(off_right)} หน้า: {page_label_runs(off_right, page_labels)}",
                expected, fix, "PAGE.NUMBER_POSITION")


def header_extra_text(pdf_page, front=False, tokens=None, front_style=None):
    """ข้อความในแถบหัวกระดาษที่ไม่ใช่เลขหน้าตามกฎของส่วนนั้น คืน '' ถ้ามีแต่เลขหน้า/ว่าง

    หัวกระดาษมีได้เพียงเลขหน้าเท่านั้น (ห้ามมี running head หรือชื่อบท) — ส่วนเนื้อหา/
    ส่วนท้ายเป็นเลขอารบิก ส่วนนำเป็นตามภาษาเล่ม — ก ข ค (หลักสูตรไทย) หรือ i ii iii (อังกฤษ)
    (เจ้าหน้าที่สั่ง 15 ต.ค. 2569 "เลขหน้าในส่วนนำต้องเป็นตามกฎ คือ ก หรือ i แต่ถ้ามีข้อความอื่น
    ปนด้วยก็ให้แจ้ง" และ "หัวกระดาษให้เฉพาะของแต่ละภาษา") เลขโรมัน/พยัญชนะไทยในหัวกระดาษ
    ของบทจึงนับเป็นข้อความอื่น เลขอารบิกในส่วนนำก็เช่นกัน และเลขหน้าของอีกภาษาในส่วนนำด้วย
    front_style = "thai" / "roman" / None (ไม่รู้ภาษาเล่ม รับทั้งสองแบบ)
    """
    if tokens is None:
        tokens = header_tokens(pdf_page)
    return ' '.join(t for t in tokens
                    if not _is_header_page_label(t, front, front_style)).strip()


# หน้าลงนามเป็นตารางตายตัวตาม template ส่วนนำ (2 คอลัมน์ × 6 แถวกรรมการ)
#   r0(บนสุด): นักศึกษา(ซ้าย) | กรรมการ 1(ขวา)
#   r1..r4   : กรรมการ 9,8,7,6(ซ้าย) | กรรมการ 2,3,4,5(ขวา)
#   r5(ล่างสุด): คณบดี(ซ้าย) | ผู้อำนวยการหลักสูตร(ขวา)  [ช่องสถาบันคงที่]
# กรรมการเติมขวาบน→ล่าง(1–5) แล้วซ้ายล่าง→บน(6–9); ช่องว่างทิ้ง placeholder
_SIG_SKIP_MARKERS = (
    norm('ตำแหน่งทางวิชาการและชื่อ'), norm('นามสกุล'), 'ACADEMICRANK',
    'FIRSTNAME', 'LASTNAME', norm('คุณวุฒิ'), norm('ระบุสาขาวิชา'), 'DEGREESUBJECT',
    norm('ผู้วิจัย'), 'CANDIDATE', norm('คณบดี'), 'DEAN',
    norm('ประธานหลักสูตร'), 'PROGRAMDIRECTOR', 'DIRECTOR',
)
# ข้อความตัวอย่างของ template ที่ต้องถมขาวก่อนส่งเล่ม (ห้ามลบ กรอบตารางต้องคงตาม
# template) — ถ้ายังดึงข้อความได้แปลว่ายังอยู่ในไฟล์ แต่ระบบอ่านข้อความที่ถมขาวไว้ได้ด้วย
# จึงยืนยันเองไม่ได้ว่ามองเห็นจริง
_SIG_LEFTOVER_PLACEHOLDERS = (
    (norm('ตำแหน่งทางวิชาการและชื่อ'), 'ตำแหน่งทางวิชาการและชื่อ นามสกุล'),
    (norm('ระบุสาขาวิชา'), 'คุณวุฒิ (ระบุสาขาวิชา)'),
    ('ACADEMICRANK', 'Academic rank First Name Last name'),
    ('DEGREESUBJECT', 'Degree (Subject)'),
)


_SAME_CID_RUN = re.compile(r'(\(cid:\d+\))\1{%d,}' % (_LEADER_RUN_MIN - 1))


def _sig_is_dotted(text):
    t = _SAME_CID_RUN.sub(lambda m: _LEADER_GLYPH * (len(m.group(0)) // len(m.group(1))), (text or '').strip())
    return len(t) >= 4 and sum(c in '….' for c in t) >= len(t) * 0.6


def _sig_clean_name(text):
    """ตัดคำนำหน้าวิชาการ/คอมมาท้าย เหลือชื่อ-สกุล; คืน None ถ้าเป็น placeholder/ช่องคงที่"""
    n = norm(text)
    if not n or any(m and m in n for m in _SIG_SKIP_MARKERS):
        return None
    # ตัดตำแหน่งวิชาการทั้งหน้าและท้าย — ช่องที่เหลือแต่ตำแหน่ง ไม่มีชื่อคน ถือว่าว่าง
    # (เดิมคืน ", รองศาสตราจารย์" ออกไป แล้วถูกฟ้องว่าเป็นคนที่ไม่อยู่ในรายชื่ออนุมัติ)
    return _strip_committee_title(text) or None


# placeholder ของช่องคุณวุฒิที่ template ทิ้งไว้ = ถือว่ายัง "ไม่มี" คุณวุฒิจริง
_SIG_QUAL_PLACEHOLDERS = (
    'DEGREESUBJECT', norm('ระบุคุณวุฒิ'), norm('คุณวุฒิ'), norm('ระบุสาขาวิชา'),
)


# ป้ายบทบาทใต้คุณวุฒิที่บางเล่มพิมพ์เพิ่ม (Chair / Member / Candidate ...) ไม่ใช่คุณวุฒิ
# เทียบทั้งช่อง (norm) ไม่ใช่ค้นคำย่อย — คุณวุฒิจริงไม่มีทางเป็นคำเหล่านี้ล้วน ๆ
_SIG_ROLE_LABELS = frozenset(norm(label) for label in (
    'Candidate', 'Chair', 'Chairperson', 'Chairman', 'Member', 'Major advisor',
    'Co-advisor', 'Advisor', 'ผู้วิจัย', 'ประธาน', 'ประธานกรรมการ', 'กรรมการ',
    'อาจารย์ที่ปรึกษาหลัก', 'อาจารย์ที่ปรึกษาร่วม'))


# เส้นประที่ตัดบรรทัดห่างกันหนึ่งบรรทัด (เล่มจริง 14 pt) ส่วนช่องว่างของ template ห่างอย่างน้อยสองบรรทัดข้อความ (ชื่อ + คุณวุฒิ)
_SIG_DOTS_WRAP_GAP = 25
# ป้ายใต้ชื่อของช่องนักศึกษาบนหน้าลงนาม — ไม่ใช่กรรมการ (อัปเดต 1.8.3)
_SIG_CANDIDATE_LABELS = frozenset(norm(label) for label in ('Candidate', 'ผู้วิจัย'))
# อัปเดต 2.9 (เจ้าของ 29 ธ.ค. 2569 "บางเคสที่ใส่ชื่อนักศึกษาในลงชื่อแรกฝั่งขวา ... ทำให้ระบบอ่านจำนวนอาจารย์ผิด"):
# ป้ายของช่องนักศึกษารวม Student / นักศึกษา และ Candidate / ผู้วิจัย ที่สะกดผิดเล็กน้อย ("Canditate")
_SIG_STUDENT_LABELS = _SIG_CANDIDATE_LABELS | frozenset(norm(label) for label in ('Student', 'นักศึกษา'))
# ป้ายบทบาทของอาจารย์ใต้ชื่อ/คุณวุฒิในช่องกรรมการ = เช็กลิสต์ข้อ (4) "ลบตำแหน่งที่อยู่ใต้คุณวุฒิ..." (อัปเดต 2.10)
# ชุดเดียวกับ _SIG_ROLE_LABELS ยกเว้นป้ายของนักศึกษา (Candidate / ผู้วิจัย) · เทียบทั้งช่องด้วย norm ("(Chair)" = "Chair")
_SIG_COMMITTEE_ROLE_LABELS = _SIG_ROLE_LABELS - _SIG_CANDIDATE_LABELS
_SIG_STUDENT_LABEL_NEAR = 0.8


def signature_student_label(text):
    """ข้อความทั้งช่องเป็นป้ายของนักศึกษาไหม — ตรงตัว หรือใกล้ "Candidate"/"ผู้วิจัย" (สะกดผิดเล็กน้อย ความยาวใกล้กัน)"""
    key = norm(text)
    if not key:
        return False
    if key in _SIG_STUDENT_LABELS:
        return True
    return any(abs(len(key) - len(label)) <= 2
               and difflib.SequenceMatcher(None, key, label).ratio() >= _SIG_STUDENT_LABEL_NEAR
               for label in _SIG_CANDIDATE_LABELS)


def signature_student_key(name):
    """กุญแจเทียบชื่อนักศึกษากับช่องลงนาม — ไม่สนคำนำหน้า ตัวพิมพ์ ช่องว่าง และจุลภาคท้าย (ตรงทั้งชื่อเท่านั้น ไม่เดาจากความคล้าย)"""
    return norm(_strip_student_title(soft(name).rstrip(", ")))


def signature_student_names(approved, pages=()):
    """ชื่อนักศึกษาสำหรับรู้จักช่องนักศึกษาบนหน้าลงนาม — ข้อมูลอนุมัติ (อังกฤษ/ไทย) ไม่มี = ชื่อบนหน้าปก"""
    names = [n for n in ((approved or {}).get("student_name"), (approved or {}).get("student_name_th")) if soft(n or "")]
    if not names and pages and any(pages):
        cover = cover_printed_name(pages[find_cover_page(list(pages))])
        names = [cover] if cover else []
    return tuple(names)


def _sig_qual_text(text):
    """ข้อความคุณวุฒิใต้ชื่อกรรมการ — คืน '' ถ้าว่างหรือเป็น placeholder (ยังไม่กรอกจริง)"""
    n = norm(text)
    if not n or any(m and m in n for m in _SIG_QUAL_PLACEHOLDERS):
        return ''
    return (text or '').strip()


def _sig_words(pdf_page):
    """คำบนหน้าลงนาม โดยซ่อมนิคหิตที่ฟอนต์ map เป็น "ช่องว่างกว้างศูนย์" ก่อน

    ถ้าอ่านด้วย extract_words ตรง ๆ ตัวช่องว่างนั้นจะถูกนับเป็นการเว้นวรรค ชื่อ
    "จำเนียร จวงตระกูล" จึงถูกอ่านเป็น "จ าเนียร จวงตระกูล" แล้วเทียบกับข้อมูลอนุมัติ
    ไม่ตรง ระบบฟ้องผิดว่า "ไม่พบกรรมการ" ทั้งที่ชื่ออยู่บนหน้าจริง (พบในเล่มที่ 9)
    """
    chars = _thai_chars(getattr(pdf_page, 'chars', None) or [],
                        _fonts_missing_sara_aa(pdf_page), _outline_glyph_codes(pdf_page))
    words = []
    if chars:
        try:
            words = pdfplumber.utils.extract_words(
                chars, extra_attrs=["non_stroking_color"], return_chars=True) or []
        except Exception:
            words = []
    if not words:                       # หน้าที่อ่าน chars ไม่ได้ ใช้ทางเดิม
        try:
            words = pdf_page.extract_words(extra_attrs=["non_stroking_color"]) or []
        except Exception:
            words = pdf_page.extract_words() or []
    words = _rejoin_thai_marks(words)
    # นิคหิตที่ซ่อมแล้วยังลอยอยู่หน้า "า" ต้องรวมเป็น "ำ" ตัวเดียวเหมือน _compose_thai_line
    return [{**w, 'text': fold_sara_am(w.get('text'))} for w in words]


def _rejoin_thai_marks(words):
    """ซ่อม "ภาษาเลื่อน" ของคำที่ตัดมาจาก extract_words

    extract_words ตัดคำจากระยะห่างแกน x ล้วน ๆ ส่วน combining mark ของไทยเป็นอักขระ
    กว้างศูนย์ที่วางคร่อมขอบพยัญชนะ ผลคือ
      1. mark หลุดออกไปเป็น "คำ" ของตัวเอง — เล่มจริง (เล่มทดสอบ 3) อ่านชื่อกรรมการ
         "สุภาภรณ์ สงค์ประชา" ได้เป็น "สุภาภรณ ์ สงค์ประชา" การันต์กลายเป็นคำกลางชื่อ
      2. mark ที่อยู่ในคำเดียวกันเรียงตามพิกัด x จึงสลับที่ ได้ "ท่ี" แทน "ที่"
    ทั้งสองแบบทำให้เจ้าหน้าที่อ่านรายงานแล้วนึกว่าระบบอ่านชื่อผิดคน

    ต้องซ่อมหลัง extract_words ไม่ใช่แทนที่มัน เพราะขอบเขตคำ/พิกัดของ extract_words
    คือสิ่งที่ signature_committee_slots ใช้แบ่งช่องตาราง การตัดคำเองด้วยระยะห่าง
    จะไปเปลี่ยนผลการแบ่งช่องของทุกเล่มที่อ่านถูกอยู่แล้ว
    """
    if not any(w.get('chars') for w in words):
        return words                    # ทางเดิม (fixture ในเทส/หน้าที่ไม่มี chars)
    real, floating = [], []
    for w in words:
        cs = w.get('chars') or []
        if cs and all(_TH_MARKS.match(c['text']) for c in cs):
            floating.append(w)
        else:
            real.append(w)
    if not real:
        return words
    for w in floating:
        for c in (w.get('chars') or []):
            x, top = float(c['x0']), float(c['top'])
            same_line = [r for r in real if abs(float(r['top']) - top) <= 3] or real
            host = min(same_line,
                       key=lambda r: min(abs(float(r['x1']) - x), abs(float(r['x0']) - x)))
            host.setdefault('chars', []).append(c)
    out = []
    for w in real:
        text = ''.join(t for _, t in _attach_thai_marks(w['chars'])) or w.get('text', '')
        out.append({**w, 'text': text})
    return out


class BottomText(str):
    """ข้อความแถวล่างสุดของหน้าลงนาม (str เดิม) + .right = ข้อความช่องล่างขวาอย่างเดียว

    ข้อตำแหน่งของช่องล่างขวา (16 พ.ย. 2569) ต้องรู้ว่าคำ "Dean"/"Director" อยู่ช่องไหน — ช่องซ้ายเป็น
    "Dean Faculty of Graduate Studies" เสมอ ค้นทั้งแถวจึงแยกไม่ออก · เป็น str เดิมทุกอย่าง ผู้เรียกเดิมไม่ต้องแก้
    """
    right = ""

    def __new__(cls, text, right=""):
        obj = super().__new__(cls, text)
        obj.right = right
        return obj


def signature_committee_slots(pdf_page, student_names=()):
    """อ่านตารางลายเซ็นตามกริดตายตัว — คืน 4 ค่าตามเดิม (ช่องนักศึกษาดู signature_student_placement)"""
    return _signature_grid(pdf_page, student_names)[:4]


def signature_student_placement(pdf_page, student_names=()):
    """นักศึกษาอยู่ช่องขวาบนสุด และฝั่งซ้ายที่มองเห็นไม่มีนักศึกษา = "right" · อื่น ๆ = "" (อัปเดต 2.9)

    นักศึกษาอยู่ทั้งสองฝั่ง หรือไม่พบนักศึกษาเลย = "" · ข้อความถมขาวไม่นับ (_signature_grid ตัดทิ้งก่อนอ่าน)
    """
    return _signature_grid(pdf_page, student_names)[4]


def signature_role_labels(pdf_page, student_names=()):
    """ป้ายบทบาทใต้ชื่อ/คุณวุฒิของช่องกรรมการ — [(ลำดับกรรมการ, ป้าย), ...] (อัปเดต 2.10 เช็กลิสต์ข้อ (4))

    นับเฉพาะช่องกรรมการที่มีชื่อ · ไม่นับช่องนักศึกษา (Candidate / ผู้วิจัย) แถวสถาบัน ข้อความถมขาว
    และป้ายตาม template เหนือเส้นประแรก (ไม่อยู่ในช่องของใคร) — กริดตัวเดียวกับการนับอาจารย์ (_signature_grid)
    """
    return _signature_grid(pdf_page, student_names)[5]


def _signature_grid(pdf_page, student_names=()):
    """อ่านตารางลายเซ็นตามกริดตายตัว

    คืน (members, member_quals, bottom_text):
      members = dict{ลำดับกรรมการ 1..9 → ชื่อ (str) หรือ None ถ้าช่องว่าง/placeholder}
      member_quals = dict{ลำดับกรรมการ 1..9 → ข้อความคุณวุฒิใต้ชื่อ ('' ถ้าไม่มี/placeholder)}
      bottom_text = ข้อความช่องล่างสุด (คณบดี + ประธานหลักสูตร) เรียงตาม "ลำดับการอ่าน"
                    บน→ล่าง ซ้าย→ขวา ไว้ตรวจชื่อคณะ/หลักสูตร
      member_raw = dict{ลำดับ → ข้อความดิบของช่อง (ยังมีตำแหน่งวิชาการ)} ไว้เทียบตำแหน่ง
      qual_lines = [(แถว, ฝั่ง, ชื่อ, คุณวุฒิเต็ม, ข้อความอีกคอลัมน์ในบรรทัดเดียวกัน)] ทุกคนที่มีชื่อและคุณวุฒิบนหน้า รวมแถวคณบดี/ประธานหลักสูตร เรียงตามตำแหน่ง
                   บนหน้า (บน→ล่าง ซ้าย→ขวา) — คุณวุฒิเต็มต่อบรรทัดที่ตัดขึ้นใหม่ในช่องเดียวกัน (อัปเดต 2.11)
    """
    words = _sig_words(pdf_page)
    # ข้อความที่ถมขาวไว้ (มองไม่เห็นบนหน้ากระดาษ) ต้องไม่นับเป็นเนื้อหาของช่อง
    # เล่มจริงพบว่ามีข้อความชั้นเก่าถมขาวทับซ้อนอยู่ ถ้าอ่านรวมจะได้ชื่อกรรมการ
    # ซ้ำหรือไปโผล่ผิดช่อง แล้วฟ้องผิดว่ามีคนเกิน/ชื่อซ้ำ
    words = [w for w in words if not _is_white_fill(w.get("non_stroking_color"))]
    if not words:
        return {}, {}, '', {}, '', [], []
    mid = float(getattr(pdf_page, 'width', 595) or 595) / 2
    lines = []
    for w in sorted(words, key=lambda w: (round(float(w['top'])), float(w['x0']))):
        top = float(w['top'])
        if lines and abs(lines[-1]['top'] - top) <= 6:
            lines[-1]['words'].append(w)
        else:
            lines.append({'top': top, 'words': [w]})
    line_dotted = [_sig_is_dotted(' '.join(w['text'] for w in ln['words'])) for ln in lines]

    # เส้นแบ่งสองคอลัมน์ต้องมาจาก "เส้นประของ template" ไม่ใช่กึ่งกลางหน้า
    # เล่มจริงพบว่าช่องขวาเริ่มที่ x0=297.53 ขณะที่กึ่งกลางหน้าคือ 297.66 ต่างกัน
    # แค่ 0.13 pt คำแรกของทุกช่องขวาจึงถูกโยนไปฝั่งซ้าย ชื่อกรรมการเลยขาดครึ่ง
    # ("มยุรี หอมสนิท" เหลือ "หอมสนิท" ส่วน "มยุรี" ไปโผล่เป็นกรรมการอีกคน)
    dot_starts = [float(w['x0']) for ln in lines for w in ln['words']
                  if _sig_is_dotted(w['text']) and float(w['x0']) > mid * 0.6]
    if dot_starts:
        mid = min(dot_starts) - 2.0     # เผื่อคำที่เริ่มชิดขอบซ้ายของช่องพอดี
    # แถวชื่อ = บรรทัดถัดจากเส้นประ; แถวใต้ชื่อ = ทุกบรรทัดจนถึงเส้นประถัดไป (ช่องของคนนั้น)
    # คุณวุฒิหาจากข้อความในช่อง ไม่ใช่ "บรรทัดถัดจากชื่อ" เป๊ะ — ดู qual_cell ข้างล่าง
    # เส้นประที่ยาวจนตัดบรรทัดคือเส้นเดียว (ใช้บรรทัดสุดท้ายของชุด) — เล่มจริง (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569)
    # ทุกเส้นตัดเป็นสองบรรทัด แถวจึงเลื่อนไปหนึ่งแถว แถวแรกที่ตั้งใจข้ามช่องซ้าย (ช่อง Candidate) กลายเป็นแถวของเส้นประ
    # ชื่อนักศึกษาถูกนับเป็นกรรมการคนที่ 9 แล้วฟ้องแดง "รายชื่อเกิน" ทั้งที่รายชื่อครบ
    # เส้นประติดกันที่ห่างเกินหนึ่งบรรทัดคือ "ช่องว่าง" ของ template ไม่ใช่เส้นตัดบรรทัด ต้องนับเป็นคนละแถวเหมือนเดิม
    name_rows, qual_rows = [], []
    for i in range(len(lines) - 1):
        wrapped = line_dotted[i + 1] and lines[i + 1]['top'] - lines[i]['top'] <= _SIG_DOTS_WRAP_GAP
        if not line_dotted[i] or wrapped:
            continue
        name_rows.append(lines[i + 1])
        below = []
        for j in range(i + 2, len(lines)):
            if line_dotted[j]:
                break
            below.append(lines[j])
        qual_rows.append(below)

    def cell(row, left):
        """ข้อความในช่องหนึ่งของแถว — ประกอบจาก chars ไม่ใช่ต่อ text ของ extract_words

        extract_words ตัดคำจากระยะห่างแกน x ล้วน ๆ ฟอนต์ในเล่มจริงบางตัวเว้นช่องว่าง
        ระหว่างตัวอักษรกลางคำมากพอจนถูกตัดเป็นคนละคำ ต่อกลับด้วยช่องว่างแล้วได้
        "วันเพ็ญ แก้ว ปาน" / "แอนน์ จิร ะพงษ์สุวรรณ" / "วิจ ยัการศึกษา" (เล่มที่ 1)
        เจ้าหน้าที่อ่านรายงานแล้วนึกว่าระบบอ่านชื่อผิดคน

        _compose_thai_line คือทางเดียวกับที่ _page_text ใช้ ซึ่งอ่านหน้าเดียวกันนี้ถูก
        อยู่แล้ว — ตัดคำจากระยะห่างของ "พยัญชนะฐาน" และผูก mark ข้ามขอบเขตคำได้
        """
        if not row:
            return ''
        ws = [w for w in sorted(row['words'], key=lambda w: float(w['x0']))
              if (float(w['x0']) < mid) == left]
        chars = [c for w in ws for c in (w.get('chars') or [])]
        if chars:
            return _compose_thai_line(chars)
        return ' '.join(w['text'] for w in ws).strip()      # fixture ที่ไม่มี chars

    def qual_cell(rows, left):
        """คุณวุฒิใต้ชื่อ = ข้อความแรกในช่องเดียวกัน ใต้บรรทัดชื่อ ถึงเส้นประถัดไป

        ข้ามบรรทัดที่ช่องนี้ว่าง และป้ายบทบาท (Chair / Member / Candidate ...)
        เดิมดูแค่ "บรรทัดถัดจากชื่อ" เล่มจริง 6736545 PHIE/M ป้าย "Candidate" ของช่องซ้าย
        อยู่สูงกว่าคุณวุฒิของช่องขวา 7 pt จึงแยกเป็นคนละบรรทัด บรรทัดถัดจากชื่อฝั่งขวาว่าง
        ระบบฟ้องแดง "ไม่พบคุณวุฒิ" ทั้งที่คุณวุฒิพิมพ์อยู่ใต้ชื่อ (เจ้าหน้าที่แนะนำให้ดูจาก
        ข้อความในหน้า ไม่ใช่บรรทัดเป๊ะ) — เล่มที่คุณวุฒิอยู่บรรทัดถัดจากชื่อได้ผลเท่าเดิม
        """
        for row in rows or ():
            text = cell(row, left)
            if text and norm(text) not in _SIG_ROLE_LABELS:
                return text
        return ''

    def qual_full(rows, left, beside=None):
        """คุณวุฒิทั้งหมดใต้ชื่อ (อัปเดต 2.11) — บรรทัดแรกแบบ qual_cell แล้วต่อบรรทัดถัดไปในช่องเดียวกัน (คุณวุฒิยาวตัดบรรทัด
        ")" ตกไปบรรทัดล่าง / คุณวุฒิหลายใบ) จนถึงบรรทัดว่าง ป้ายบทบาท ป้ายนักศึกษา หรือคำตำแหน่งของช่องสถาบัน (คณบดี / Dean ...)
        beside (list) = เก็บข้อความอีกคอลัมน์ของบรรทัดเดียวกัน ไว้ดูว่าวงเล็บถูกย้ายข้ามคอลัมน์หรือไม่
        """
        parts = []
        for row in rows or ():
            text = cell(row, left)
            if not text:
                if parts:
                    break
                continue
            if (norm(text) in _SIG_ROLE_LABELS or signature_student_label(text)
                    or _SIG_INSTITUTION_ROLE.search(re.sub(r'\s+', '', text))):
                break
            parts.append(text)
            if beside is not None:
                beside.append(cell(row, not left))
        return soft(' '.join(parts))

    def name_cell(nrow, rows, left):
        """ชื่อในช่องหนึ่งของแถว — คืน (ชื่อ, บรรทัดที่เหลือใต้ชื่อ) ชื่อยาวตัดบรรทัดได้ (อัปเดต 1.8.3)

        เล่มจริง (ชื่อสมมติ): ซ้าย "Assistant professor Somchai" / "Jaidee ," ส่วนชื่อฝั่งขวาตกไปอยู่บรรทัดที่สองของซ้าย
        เดิมได้เศษ "Somchai" และชื่อฝั่งขวาหาย จำนวนที่นับได้จึงผิด
        - ช่องนี้ว่างในแถวชื่อ แต่บรรทัดถัดไปมีข้อความ (ไม่ใช่ป้ายบทบาท) = ชื่ออยู่บรรทัดนั้น
        - บรรทัดชื่อไม่จบด้วยจุลภาค และบรรทัดถัดไปของช่องจบด้วยจุลภาคโดยไม่ใช่คุณวุฒิ = ชื่อต่อบรรทัด
        ช่องที่ถมขาวไว้ไม่มีข้อความใต้ชื่อ จึงยังเป็นช่องว่าง
        """
        rows = list(rows or ())
        text = cell(nrow, left)
        if _sig_is_dotted(text):        # แถวของช่องว่าง (เส้นประ) ไม่มีชื่อ บรรทัดถัดไปเป็นของแถวอื่น
            return text, rows
        below = rows
        while not text and below:
            text = cell(below[0], left)
            # ป้ายบทบาทหรือคุณวุฒิ ไม่ใช่ชื่อ — ช่องนี้ไม่มีชื่อจริง
            if (norm(text) in _SIG_ROLE_LABELS or '(' in text or _DEGREE_ABBR_TOKEN.search(text)
                    or qualifications.starts_with_qualification(text)):
                return '', rows
            below = below[1:]
        rows = below
        if text and not text.rstrip().endswith(',') and rows:
            more = cell(rows[0], left)
            # "Diplomate," / "Dip.," ใต้ชื่อเป็นคุณวุฒิ ไม่ใช่ชื่อต่อบรรทัด (อัปเดต 2.9.1)
            if (more.rstrip().endswith(',') and '(' not in more and not _DEGREE_ABBR_TOKEN.search(more)
                    and not qualifications.starts_with_qualification(more)):
                return f'{text} {more}', rows[1:]
        return text, rows

    student_keys = {key for key in (signature_student_key(n) for n in student_names or ()) if key}

    def is_candidate_slot(nrow, rows, left):
        """ช่องของนักศึกษา — ใต้ชื่อพิมพ์ป้าย Candidate / ผู้วิจัย (ดูจากโครงสร้างช่อง)

        อัปเดต 2.9: ป้าย Student / นักศึกษา / สะกดผิดเล็กน้อย (signature_student_label) หรือชื่อในช่องตรงกับชื่อนักศึกษา
        ทั้งชื่อ (signature_student_key — อาจารย์นามสกุลเดียวกับนักศึกษายังนับเป็นอาจารย์)
        """
        if any(signature_student_label(cell(row, left)) for row in rows or ()):
            return True
        if student_keys and nrow is not None:
            name, _below = name_cell(nrow, rows, left)
            return bool(name) and signature_student_key(name) in student_keys
        return False

    # นักศึกษาอยู่ช่องขวาบนสุด (อัปเดต 2.9) = คอลัมน์ขวาเลื่อนลงหนึ่งแถว ทั้งกรรมการและช่องสถาบัน — แถวของนักศึกษา
    # ไม่กินโควตา 5 แถวของกรรมการ (เดิมกรรมการคนที่ 5 หลุดไปอยู่ช่องสถาบัน) และกรรมการคนแรกเป็นลำดับ 1
    shift = 1 if name_rows and is_candidate_slot(name_rows[0], qual_rows[0], left=False) else 0

    def last_row_is_member():
        """แถวเส้นประแถวสุดท้ายที่มองเห็นเป็นกรรมการ ไม่ใช่ช่องสถาบัน (อัปเดต 1.24)

        เล่มจริง (3 ธ.ค. 2569) หน้าลงนาม 1 มีอาจารย์ที่ปรึกษา 2 คนในช่องขวาบนกับช่องถัดลงมา แถวที่เหลือของ template
        รวมแถวคณบดี/ประธานหลักสูตรถมขาวทั้งหมด (ตัดทิ้งก่อนอ่าน) แถวที่มองเห็นแถวสุดท้ายจึงเป็นอาจารย์คนที่ 2
        เดิมตัดแถวสุดท้ายทิ้งเสมอ ระบบนับได้ 1 ชื่อ แล้วฟ้องแดงว่ารายชื่อไม่ครบ
        เป็นกรรมการเมื่อครบทุกข้อ — ข้อใดไม่ครบตัดทิ้งเหมือนเดิม (ไม่นับเกิน):
        - มองเห็นไม่ถึง 6 แถว (ครบ 6 แถว = แถวสุดท้ายคือช่องสถาบันตามตำแหน่งใน template)
        - ทั้งแถว (สองฝั่ง ทุกบรรทัดจนถึงเส้นประถัดไป) ไม่มีคำตำแหน่งของช่องสถาบัน
        - ช่องขวามีชื่อ และใต้ชื่อมีคุณวุฒิที่เป็นตัวย่อปริญญา (หน้าตาเดียวกับช่องกรรมการ)
        """
        if not name_rows or len(name_rows) >= 6 + shift:
            return False
        nrow, rows = name_rows[-1], qual_rows[-1]
        text = ''.join(cell(row, side) for row in (nrow, *rows) for side in (True, False))
        if _SIG_INSTITUTION_ROLE.search(re.sub(r'\s+', '', text)):
            return False
        name, below = name_cell(nrow, rows, left=False)
        if not name or _sig_is_dotted(name) or not _sig_clean_name(name):
            return False
        qual = qual_cell(below, left=False)
        # คุณวุฒิวิชาชีพไม่มีจุด ("Diplomate, Thai Board of X") ก็เป็นหน้าตาช่องกรรมการ (อัปเดต 2.9.1)
        return bool(_DEGREE_ABBR_TOKEN.search(qual) or qualifications.has_qualification(qual))

    members, member_quals, member_raw = {}, {}, {}
    roles = []
    qual_lines = []

    def note_qual(row_no, left, name, below):
        """จดคุณวุฒิของคนในช่องนี้ (อัปเดต 2.11) — ไม่มีชื่อจริง / คุณวุฒิว่างหรือเป็นข้อความตัวอย่างของ template = ไม่จด"""
        clean = _sig_clean_name(name)
        beside = []
        qual = qual_full(below, left, beside)
        if clean and not _sig_is_dotted(name) and _sig_qual_text(qual):
            qual_lines.append((row_no, 0 if left else 1, clean, qual, soft(' '.join(beside))))
    # ป้ายตาม template อยู่ระหว่างหัวข้อคณะกรรมการกับเส้นประแรกถัดจากนั้น (กติกาเดียวกับ _signature_template_label_zone)
    # เส้นประใต้ชื่อเรื่องอยู่เหนือหัวข้อ จึงถูกอ่านเป็นแถวของช่องได้ — เล่มจริง: ป้าย "อาจารย์ที่ปรึกษาหลัก" ของ template
    # ตกไปอยู่ใต้ "ช่อง" ปลอมนั้น (อัปเดต 2.10) · ป้ายที่ไม่อยู่ใต้เส้นประนี้ไม่ใช่ป้ายใต้คุณวุฒิของอาจารย์
    line_texts = [soft(' '.join(w['text'] for w in ln['words'])) for ln in lines]
    head = next((i for i, t in enumerate(line_texts) if _SIG_COMMITTEE_HEAD.search(t)), None)
    if head is None:
        head = next((i for i, t in enumerate(line_texts) if norm(t).startswith(_SIG_SUBMITTED)), 0)
    first_slot = next((lines[i]['top'] for i in range(head, len(lines)) if line_dotted[i]), None)

    def role_label(order, name, below, left):
        """ป้ายบทบาทบรรทัดแรกใต้ชื่อของช่องกรรมการที่มีชื่อ (อัปเดต 2.10) — จดลง roles"""
        if not _sig_clean_name(name):
            return
        for row in below or ():
            if first_slot is not None and row['top'] <= first_slot:
                continue
            text = cell(row, left)
            if text and norm(text) in _SIG_COMMITTEE_ROLE_LABELS:
                roles.append((order, soft(text)))
                return
    # แถวเส้นประสุดท้ายคือช่องสถาบัน (คณบดี / ประธานหลักสูตร) ไม่ใช่กรรมการ — ตัดทิ้ง เว้นแต่ช่องสถาบันไม่อยู่บนหน้า
    # (last_row_is_member อัปเดต 1.24)
    # (เดิมตัดด้วย [:5] ซึ่งพึ่งว่าต้องอ่านเส้นประเจอครบ 6 แถวพอดี ถ้าเจอไม่ครบ
    #  แถวคณบดีจะเลื่อนเข้ามาเป็นกรรมการ แล้วฟ้องว่ามีชื่อนอกรายชื่ออนุมัติ)
    last_member = last_row_is_member()
    member_rows = list(zip(name_rows, qual_rows))
    member_rows = (member_rows if last_member else member_rows[:-1])[:5 + shift]
    for idx, (nrow, qrow) in enumerate(member_rows):
        level = idx - shift                                      # 0..4 = ระดับกรรมการ (แถวของนักศึกษาช่องขวา = -1)
        if level < 0:
            continue
        # นักศึกษาอาจอยู่ช่องขวาบน (เล่มจริง 31 ต.ค. 2569 ช่องซ้ายเป็นข้อความขาวของ template) เดิมตรวจป้ายเฉพาะฝั่งซ้าย
        # จึงนับเป็นกรรมการ แล้วฟ้อง "รายชื่อเกิน" กับ "ไม่พบคุณวุฒิ" ทั้งสองหน้า
        if is_candidate_slot(nrow, qrow, left=False):
            members[level + 1] = member_raw[level + 1] = member_quals[level + 1] = ""
        else:
            right, right_below = name_cell(nrow, qrow, left=False)
            members[level + 1] = _sig_clean_name(right)              # ขวา → 1..5
            member_raw[level + 1] = right
            member_quals[level + 1] = _sig_qual_text(qual_cell(right_below, left=False))
            note_qual(idx, False, right, right_below)
            role_label(level + 1, right, right_below, left=False)
        if level >= 1 and not is_candidate_slot(nrow, qrow, left=True):
            left, left_below = name_cell(nrow, qrow, left=True)
            members[10 - level] = _sig_clean_name(left)              # ซ้าย → 9,8,7,6
            member_raw[10 - level] = left
            member_quals[10 - level] = _sig_qual_text(qual_cell(left_below, left=True))
            note_qual(idx, True, left, left_below)
            role_label(10 - level, left, left_below, left=True)
    # แถวคณบดี / ประธานหลักสูตร (แถวเส้นประสุดท้ายที่ไม่ใช่กรรมการ) ก็มีคุณวุฒิใต้ชื่อ (อัปเดต 2.11)
    if name_rows and not last_member and len(name_rows) > len(member_rows):
        nrow, qrow = name_rows[-1], qual_rows[-1]
        for side in (True, False):
            if not is_candidate_slot(nrow, qrow, left=side):
                name, below = name_cell(nrow, qrow, left=side)
                note_qual(len(name_rows) - 1, side, name, below)
    qual_lines.sort(key=lambda q: (q[0], q[1]))
    # ช่องนักศึกษาอยู่ผิดช่อง (อัปเดต 2.9): ขวาบนสุดเป็นนักศึกษา และฝั่งซ้ายที่มองเห็นไม่มีนักศึกษาเลย
    placement = ""
    if shift and not any(is_candidate_slot(nrow, qrow, left=True) for nrow, qrow in zip(name_rows, qual_rows)):
        placement = "right"
    # ช่องล่างสุด (สถาบัน) = ทุกคำใต้แถวกรรมการสุดท้าย
    #
    # ไม่มีวิธีเรียงคำวิธีเดียวที่ถูกกับทุกเล่ม เพราะสองช่องนี้กว้างไม่เท่ากันและข้อความยาว
    # ไม่เท่ากัน จากเล่มจริง:
    #   - บางเล่มชื่อหลักสูตรไทยยาวจนขึ้นบรรทัดใหม่ "...ผู้ใหญ่และ" / "ผู้สูงอายุ"
    #     ถ้าแบ่งซ้าย-ขวาด้วยกึ่งกลางหน้า คำท้ายตกไปคนละฝั่ง ชื่อสาขาขาดกลาง
    #   - บางเล่มทั้งสองช่องมีข้อความหลายบรรทัด ถ้าเรียงตามลำดับการอ่านล้วน ๆ
    #     คำของสองช่องจะสลับกันเป็นบรรทัดต่อบรรทัด ชื่อสาขาก็ขาดกลางเหมือนกัน
    #
    # จึงคืนทั้งสองแบบต่อกัน แล้วให้ผู้เรียกค้นแบบ substring — เจอแบบใดแบบหนึ่งถือว่าผ่าน
    # กฎนี้เป็นสีส้ม "โปรดตรวจ" อยู่แล้ว การฟ้องเกินทั้งที่เล่มถูกเสียหายกว่าการไม่ฟ้อง
    floor = (name_rows[4]['top'] + 20) if len(name_rows) >= 5 else \
            (name_rows[-1]['top'] if name_rows else 0)
    if shift:
        # นักศึกษาช่องขวาบนสุด (อัปเดต 2.9): จำนวนแถวไม่ตายตัวตาม template — ช่องสถาบันเริ่มที่บรรทัดชื่อของแถวถัดจาก
        # กรรมการแถวสุดท้าย (อาจารย์ไม่เกิน 3 คนได้ค่าเท่าเดิม) · มองไม่เห็นแถวสถาบัน = ใต้ชื่อของกรรมการแถวสุดท้าย
        floor = (name_rows[len(member_rows)]['top'] if len(member_rows) < len(name_rows)
                 else name_rows[len(member_rows) - 1]['top'] + 20)
    band = [w for w in sorted(words, key=lambda w: (round(float(w['top'])), float(w['x0'])))
            if float(w['top']) >= floor]
    def band_text(ws):
        """ประกอบจาก chars ด้วยเหตุผลเดียวกับ cell() — ชื่อสาขาที่ถูกตัดคำผิดจะหาไม่เจอ"""
        rows = {}
        for w in ws:
            rows.setdefault(round(float(w['top'])), []).extend(w.get('chars') or [])
        if not any(rows.values()):
            return ' '.join(w['text'] for w in ws)
        return ' '.join(_compose_thai_line(cs) for _t, cs in sorted(rows.items()) if cs)

    reading = band_text(band)
    by_column = band_text([w for w in band if float(w['x0']) < mid]) + ' ' + \
                band_text([w for w in band if float(w['x0']) >= mid])
    right = band_text(_right_box_words(band, mid))
    return (members, member_quals, BottomText((reading + '\n' + by_column).strip(), right.strip()), member_raw,
            placement, sorted(roles), qual_lines)


# คำตำแหน่งในช่องสถาบันของหน้าลงนาม (คณบดี / ผู้อำนวยการ / ประธานหลักสูตร) เทียบกับข้อความที่ตัดช่องว่างออกแล้ว
# "คณบด" ไม่มีสระ ี และ "อานวยการ" รับฟอนต์ที่อ่านสระอำหาย (ดู _FACULTY_HEAD_CHOICE_TH) (อัปเดต 1.24)
_SIG_INSTITUTION_ROLE = re.compile(r'คณบด|อ[ำา]นวยการ|ประธานหลักสูตร|Dean|Director', re.I)

# ช่องว่างระหว่างช่องล่างซ้ายกับช่องล่างขวาในบรรทัดเดียวกัน (pt) — ช่องว่างระหว่างคำปกติไม่กี่ pt
_BOX_GAP = 15.0


def _right_box_words(band, mid):
    """คำของช่องล่างขวาอย่างเดียว — แบ่งแต่ละบรรทัดที่ช่องว่างใหญ่สุด แล้วดูว่าก้อนไหนอยู่ฝั่งขวาจากจุดกึ่งกลางของก้อน

    ข้อความในช่องจัดกึ่งกลาง บรรทัดยาวของช่องขวา ("Program Director" "Master of Science Program in ...") เริ่มซ้ายกว่า
    เส้นแบ่ง แบ่งด้วย x0 ของคำ คำแรกจึงตกไปฝั่งซ้าย เหลือ "Director of Science Program in ..." (เล่มจริง 16 พ.ย. 2569)
    แล้วข้อตำแหน่งหน้าลงนาม 1 แจ้งผิดว่าใช้ "Director" · by_column เดิมไม่แตะ (ข้ออื่นค้นแบบ substring จากทั้งแถวอยู่แล้ว)
    """
    def x1(w):
        return float(w.get('x1', float(w['x0']) + 5 * len(w.get('text', ''))))

    rows = []
    for w in sorted(band, key=lambda w: (float(w['top']), float(w['x0']))):
        if rows and abs(rows[-1][0] - float(w['top'])) <= 3:
            rows[-1][1].append(w)
        else:
            rows.append([float(w['top']), [w]])
    out = []
    for _top, ws in rows:
        ws.sort(key=lambda w: float(w['x0']))
        gaps = [(float(ws[i + 1]['x0']) - x1(ws[i]), i) for i in range(len(ws) - 1)]
        gap, at = max(gaps) if gaps else (0.0, -1)
        parts = [ws[:at + 1], ws[at + 1:]] if gap >= _BOX_GAP else [ws]
        for part in parts:
            if (float(part[0]['x0']) + x1(part[-1])) / 2 >= mid:
                out.extend(part)
    return out


# บทบาทประธานกรรมการสอบบนหน้าลงนามไทย (อัปเดต 1.21.3) — ไม่ใช่ "ประธานหลักสูตร" / "ประธานกรรมการบริหารหลักสูตร" /
# "ประธานคณะกรรมการประจำหลักสูตร" (ตำแหน่งช่องล่างขวาของหน้าที่ปรึกษา)
# ไม่ใช่ "ประธานกรรมการที่ปรึกษา" ด้วย (QA หัวหน้า 2 ธ.ค. 2569 — บางเล่มใช้เรียกอาจารย์ที่ปรึกษาหลักบนหน้า ก)
_EXAM_CHAIR_TH = re.compile(norm("ประธาน") + "(?:" + norm("คณะ") + ")?" + norm("กรรมการ")
                            + "(?!" + norm("บริหาร") + "|" + norm("ประจำ") + "|" + norm("หลักสูตร") + "|" + norm("ที่ปรึกษา") + ")")


def _committee_page_kind(page_text):
    """หน้าลงนามนี้เป็นหน้าอาจารย์ที่ปรึกษา หรือหน้ากรรมการสอบ (คืน 'advisory'/'exam'/'')

    บทบาท "ประธานคณะกรรมการ"/"ประธานกรรมการ" มีแต่บนหน้ากรรมการสอบ จึงนับเป็นหน้าสอบก่อนดูคำ "ที่ปรึกษา"
    (อัปเดต 1.21.3 เจ้าของ 2 ธ.ค. 2569 "แก้เลย" — เล่มจริงคัดหัวข้อ "คณะกรรมการที่ปรึกษา…" จากหน้า ก มาไว้หน้า ข
    ระบบเห็นคำ "ที่ปรึกษา" เลยถือว่าสลับหน้า แล้วข้ามข้อช่องคณบดีมุมล่างขวาที่พิมพ์ "ประธานหลักสูตร")
    """
    nl = norm(page_text)
    exam = bool("EXAMINATION" in nl or norm("กรรมการสอบ") in nl or "CHAIR" in nl or _EXAM_CHAIR_TH.search(nl))
    advisory = "ADVISORY" in nl or norm("ที่ปรึกษา") in nl or "MAJORADVISOR" in nl
    # มีหลักฐานทั้งสองฝั่งบนหน้าเดียวกัน = บอกไม่ได้ (อัปเดต 1.25.2 — เล่มจริงหน้า i หัวข้อ "Thesis Advisory Committee"
    # แต่คนแรกพิมพ์บทบาท "Chair" คัดมาจากหน้า ii) · ผลของฟังก์ชันนี้ใช้แค่รายการม่วง "อาจสลับหน้ากัน" ไม่ข้ามข้อตรวจใด
    if exam and advisory:
        return ""
    return "exam" if exam else "advisory" if advisory else ""


def _degree_subject(degree):
    """ดึงชื่อสาขาในวงเล็บจากชื่อปริญญา เช่น 'Doctor of Philosophy (Tropical Medicine)'
    → 'Tropical Medicine'"""
    m = re.search(r'\(([^)]+)\)', degree or "")
    return m.group(1).strip() if m else ""


# คำนำหน้า/ตำแหน่งวิชาการที่ต้อง "ปล่อยผ่าน" — เทียบเฉพาะชื่อ-สกุล ไม่เทียบคำนำหน้า
_COMMITTEE_TITLE_PREFIX = re.compile(
    r'^[\s,]*(?:'
    r'ศาสตราจารย์เกียรติคุณ|ศาสตราจารย์คลินิก|ศาสตราจารย์|\(?พิเศษ\)?|'
    r'รองศาสตราจารย์|ผู้ช่วยศาสตราจารย์|อาจารย์|'
    r'ว่าที่ร้อยตรี|นางสาว|นาง|นาย|'
    # "อ." = อาจารย์ (อัปเดต 1.19 เล่มจริง "อ.ดร. ชื่อ") — ไม่ใช่ "อ.ว." (อนุมัติบัตร เป็นคุณวุฒิ)
    r'ผศ\.|รศ\.|ศ\.|ดร\.|อ\.(?![ก-๙]\.)|'
    # คำนำหน้าแพทย์/ทหาร — พบในเล่มจริง eThesis เขียน "พันเอก ศักรินทร์ จิรพงศธร"
    # แต่เล่มเขียน "Col. Sakkarin Chirapongsathorn" ถ้าไม่ตัดออกทั้งสองฝั่ง
    # ชื่อจะเทียบไม่ตรงแล้วฟ้องผิดว่าไม่อยู่ในรายชื่อกรรมการอนุมัติ
    r'นายแพทย์|แพทย์หญิง|ทันตแพทย์|สัตวแพทย์|เภสัชกร|'
    r'นพ\.|พญ\.|ทพ\.|สพ\.|ภก\.|'
    r'พลเอก|พลโท|พลตรี|พันเอก|พันโท|พันตรี|ร้อยเอก|ร้อยโท|'
    r'พล\.อ\.|พล\.ท\.|พล\.ต\.|พ\.อ\.|พ\.ท\.|พ\.ต\.|ร\.อ\.|ร\.ท\.|'
    r'Clinical\s+Professor|Emeritus\s+Professor|'
    r'Associate\s+Professor|Assistant\s+Professor|Professor|'
    r'Assoc\.?\s*Prof\.?|Asst\.?\s*Prof\.?|Prof\.?|'
    r'Lt\.?\s*Gen\.?|Maj\.?\s*Gen\.?|Lt\.?\s*Col\.?|Gen\.?|Col\.?|Maj\.?|Capt\.?|'
    r'Lecturer|Lect\.?|Dr\.?|Mr\.?|Mrs\.?|Miss|Ms\.?'
    r')[\s. ]*', re.I)


# ตำแหน่งที่เขียนไว้ "ท้ายชื่อ" เช่น "ธเนศ เกษศิลป์, ผู้ช่วยศาสตราจารย์" — พบในเล่มจริง
# ถ้าไม่ตัดออกจะเทียบชื่อไม่ตรง แล้วฟ้องผิดว่าไม่อยู่ในรายชื่อกรรมการอนุมัติ
# ใช้รายชื่อคำเดียวกับ prefix (ตัดหัว ^[\s,]* ออกแล้วผูก $ ท้าย) เพื่อไม่ให้ลิสต์ 2 ชุดหลุดกัน
_COMMITTEE_TITLE_SUFFIX = re.compile(
    r'[\s,]+'
    + _COMMITTEE_TITLE_PREFIX.pattern[_COMMITTEE_TITLE_PREFIX.pattern.index('(?:'):]
    + r'$', re.I)


# คำนำหน้าที่แทรก "กลางชื่อ" ได้ — eThesis เขียน "ศาสตราจารย์ พิศิษฐ์ ดร. จำเนียร
# จวงตระกูล" ส่วนเล่มเขียน "ศาสตราจารย์พิศิษฐ์ จำเนียร จวงตระกูล" ถ้าตัดเฉพาะหัว
# จะเหลือ "ดร." ค้างอยู่ฝั่งเดียว เทียบไม่ตรง แล้วฟ้องผิดว่าไม่พบกรรมการคนนี้
# บังคับว่าต้องมีจุด จึงไม่ไปโดนชื่อคนจริง (เล่มที่ 9)
_COMMITTEE_TITLE_INNER = re.compile(
    r'(?:(?<=^)|(?<=[\s,(]))(?:ดร|นพ|พญ|ทพ|สพ|ภก|Dr)\s*\.\s*', re.I)


def _strip_committee_title(name):
    """ตัดคำนำหน้า/ตำแหน่งวิชาการทั้งหมดออก เหลือเฉพาะชื่อ-สกุล (วนจนไม่เหลือคำนำหน้า)"""
    s = (name or "").strip()
    prev = None
    while s and s != prev:
        prev = s
        s = _COMMITTEE_TITLE_PREFIX.sub('', s, count=1).strip()
        s = _COMMITTEE_TITLE_SUFFIX.sub('', s, count=1).strip()
        s = _COMMITTEE_TITLE_INNER.sub('', s).strip()
    return s.strip(' ,')


# คำนำหน้าชื่อ "นักศึกษา" ตัดออกก่อนเทียบเสมอ (เจ้าหน้าที่ ก.ค. 2569) — ตัวตัดอยู่ที่ thai_text.strip_student_title
# ใช้ตัวเดียวกับตัวนำเข้า eThesis ซึ่งตัดตั้งแต่ตอนอ่านไฟล์เข้าฟอร์ม (เจ้าหน้าที่ 6 ต.ค. 2569)
_strip_student_title = strip_student_title


def _student_title_in_page(page_text, core_name):
    """คำนำหน้าที่เล่มพิมพ์ไว้หน้าชื่อนักศึกษา และต้องลบ ('' ถ้าไม่มี)

    ใช้เตือนว่า "ชื่อนักศึกษาไม่ควรมีคำนำหน้า" โดยไม่ตีตกเล่ม — สีดูที่ _report_student_name_style / FRONT.ACK_AUTHOR
    """
    key = norm(core_name)
    if not key:
        return ""
    for line in (page_text or "").splitlines():
        raw = line.strip()
        if not raw:
            continue
        stripped = _strip_student_title(raw)
        if stripped != raw and norm(stripped).startswith(key):
            return raw[:len(raw) - len(stripped)].strip()
    return ""


# รูปแบบการพิมพ์ชื่อนักศึกษา แยกตามหน้า (นโยบายเจ้าหน้าที่ ก.ค. 2569)
# "ชื่อนักศึกษาภาษาอังกฤษในหน้าลงนาม ต้องเป็น Capital case และจะมีหรือไม่มีคำนำหน้านามก็ได้
#  ส่วนชื่อในหน้าปก และหน้าบทคัดย่อ ต้องเป็น UPPERCASE และไม่มีคำนำหน้านาม"
# คำนำหน้านามเปลี่ยนเป็นห้ามมีทั้งสามหน้า (เจ้าหน้าที่ 6 ต.ค. 2569: "ถ้าสมมุติว่า ไปตรวจแล้ว ในเล่มกลับมีคำนำหน้านาม
# ปรากฏไม่ว่าจะหน้าปก หน้าลงนาม หรือหน้าบทคัดย่อ ให้แจ้งสีส้มไว้ ถ้าชื่อที่ตามมาสะกดถูก แต่ให้แดง ถ้าสะกดผิด")
# — สะกดผิด = แดงจากการเทียบชื่อใน run_check ก่อนถึงตัวตรวจนี้ · ตัวตรวจนี้ทำงานเฉพาะเมื่อชื่อสะกดถูกแล้ว
_STUDENT_NAME_STYLE = {
    "cover":     ("upper", False),
    "abstract":  ("upper", False),
    "signature": ("title", False),
}

# หน้าลงนามใช้คำว่า Sentence Case เหมือนข้อชื่อกรรมการ (เจ้าหน้าที่สั่ง ก.ย. 2569
# "จัดไปให้เหมือนกัน") ถ้อยคำเดิมของเจ้าหน้าที่ข้างบนเขียน Capital case ตัวตรวจไม่เปลี่ยน
# เพราะชื่อคนเป็นคำนามเฉพาะ Sentence Case ของชื่อจึงขึ้นต้นตัวใหญ่ทั้งชื่อและนามสกุล
_STYLE_LABEL = {"upper": "ตัวพิมพ์ใหญ่ทั้งหมด (UPPERCASE)",
                "title": "ตัวพิมพ์ใหญ่เฉพาะอักษรแรกของชื่อและนามสกุล (Sentence Case)"}


def _printed_student_name(page_text, core_name):
    """ข้อความชื่อนักศึกษา "ตามที่พิมพ์จริงในเล่ม" ('' ถ้าหาไม่เจอ)

    ต้องดูตัวสะกดจริง ไม่ใช่ค่าจากข้อมูลอนุมัติ เพราะกฎนี้ตรวจ "ตัวพิมพ์"
    """
    words = [w for w in (core_name or "").split() if w]
    if not words:
        return ""
    pat = re.compile(r'\s+'.join(re.escape(w) for w in words), re.I)
    for line in (page_text or "").splitlines():
        found = pat.search(line)
        if found:
            return found.group(0)
    return ""


# คำเชื่อมในนามสกุลที่เขียนตัวเล็กเป็นปกติ (van Beethoven, de la Cruz, bin Ahmad)
_NAME_PARTICLES = {"van", "von", "de", "del", "della", "da", "di", "du", "la", "le",
                   "bin", "binti", "al", "ibn", "of", "the"}


def _is_title_case(text):
    """ทุกคำขึ้นต้นด้วยตัวพิมพ์ใหญ่ และไม่ใช่ตัวพิมพ์ใหญ่ทั้งคำ

    แบ่งที่ "ช่องว่าง" อย่างเดียว ไม่แบ่งที่ขีดกลาง — นามสกุลไทยที่ถอดเป็นอังกฤษ
    เขียนได้ทั้ง "Pan-Ngum" และ "Pan-ngum" (เจ้าตัวเลือกเอง เจอทั้งสองแบบในเล่มจริง)
    ถ้าไปบังคับตัวหลังขีดกลางจะฟ้องผิดใส่ชื่อที่สะกดถูกตามเจ้าของ
    """
    words = [w for w in re.split(r"\s+", text or "") if re.search(r'[A-Za-z]', w)]
    if not words:
        return False
    for word in words:
        if word.lower().strip(".,") in _NAME_PARTICLES:
            continue
        letters = re.sub(r'[^A-Za-z]', '', word)
        first = re.search(r'[A-Za-z]', word).group(0)
        if not first.isupper() or (len(letters) > 1 and letters.isupper()):
            return False
    return True


def _report_student_name_style(rep, page_text, core_name, loc, label, kind, rule_id):
    """ตรวจ "รูปแบบการพิมพ์" ชื่อนักศึกษาบนหน้านั้น — คำนำหน้า + ตัวพิมพ์

    รวมเป็นข้อเดียวต่อหน้า (ทั้งสองเรื่องแก้ที่บรรทัดเดียวกัน จะแยกสองข้อก็ซ้ำซ้อน)
    ตัวพิมพ์ตรวจเฉพาะชื่อภาษาอังกฤษ — ภาษาไทยไม่มีตัวพิมพ์ใหญ่-เล็ก
    """
    want_case, allow_title = _STUDENT_NAME_STYLE[kind]
    found_title = "" if allow_title else _student_title_in_page(page_text, core_name)
    printed = _printed_student_name(page_text, core_name)
    english = bool(re.search(r'[A-Za-z]', core_name or ""))
    bad_case = bool(english and printed) and (
        not printed.isupper() if want_case == "upper" else not _is_title_case(printed))

    if not found_title and not bad_case:
        rep.add_verification("ชื่อนักศึกษา", loc, "pass")
        return

    want_text = core_name.upper() if want_case == "upper" else \
        person_name_sentence_case(core_name)
    reasons = []
    if bad_case:
        reasons.append(f"ต้องเป็น{_STYLE_LABEL[want_case]}")
    if found_title:
        reasons.append(f'มีคำนำหน้านาม "{found_title}" ซึ่งหน้านี้ต้องไม่มี')
    seen = printed or core_name
    if found_title:
        seen = f"{found_title} {seen}".strip()

    # ตัวพิมพ์ผิดบนหน้าปก/บทคัดย่อ = ชัดเจน ฟันธงแดงได้ (เทียบกับกฎชื่อกรรมการที่แดงอยู่แล้ว)
    # ส่วนหน้าลงนามและกรณีมีแต่คำนำหน้าเกิน = ส้ม ให้เจ้าหน้าที่ตัดสิน
    # ยกเว้นหน้าลงนามที่มีแต่คำนำหน้าเกิน (ตัวพิมพ์ถูก) = เหลือง เล่มผ่านได้ (เจ้าของสั่ง 28 ต.ค. 2569
    # "ชื่อนักศึกษาในหน้าลงนาม มีคำนำหน้านาม เดิมสีส้มปรับเป็นเหลือง") — หน้าปก/บทคัดย่อยังส้ม
    if bad_case and kind != "signature":
        zone = "RED"
    elif kind == "signature" and not bad_case:
        zone = "YELLOW"
    elif not bad_case and not plain_honorifics(found_title):
        # คำนำหน้าที่ไม่ใช่ นาย/นาง/นางสาว/น.ส./Mr./Mrs./Miss/Ms. (ยศ ว่าที่ ดร. นพ. ม.ล. ฯลฯ) = เหลืองทุกหน้า รวมหน้าปก/บทคัดย่อ
        # (อัปเดต 2.11 เจ้าของ 30 ธ.ค. 2569 "เหลืองไหม เพราะสาระที่จะแดงคือ ชื่อนักศึกษาผิด" แล้วเลือก "เหลืองทุกหน้า")
        zone = "YELLOW"
    else:
        zone = "ORANGE"
    # ชื่อภาษาไทยไม่มีตัวพิมพ์ใหญ่-เล็ก — บอกเฉพาะเรื่องคำนำหน้า ไม่พูดถึง UPPERCASE/Sentence Case ที่ไม่เกี่ยว
    # (หน้าลงนามเล่มไทยเริ่มถูกตรวจคำนำหน้า ต.ค. 2569 ถ้อยคำเดิมจะสั่งให้ชื่อไทยเป็น "Sentence Case")
    if english:
        expected = (f'{label}ในหน้านี้ต้องเป็น{_STYLE_LABEL[want_case]}'
                    + ("" if allow_title else " และไม่มีคำนำหน้านาม") + f' คือ "{want_text}"')
    else:
        expected = f'{label}ต้องเป็นชื่อ-นามสกุลเท่านั้น ไม่มีคำนำหน้านามหรือยศ คือ "{want_text}"'
    rep.add_verification("ชื่อนักศึกษา", loc,
                         {"RED": "fail", "YELLOW": "notice"}.get(zone, "pending"), "; ".join(reasons))
    rep.add(zone, "front_matter", loc,
            f'{label}บนหน้านี้พิมพ์ว่า "{seen}" ' + " และ ".join(reasons),
            expected, f'แก้{label}บนหน้านี้เป็น "{want_text}"', rule_id)


def _display_committee_name(name):
    """ชื่อกรรมการที่เอาไปแสดงในรายงาน — ตัดคำนำหน้าออกให้ตรงกับที่ระบบใช้เทียบ

    ข้อมูลจาก eThesis บางรายการมีเศษคำนำหน้าติดมา (เช่น "พิศิษฐ์ ดร. จำเนียร จวงตระกูล")
    ถ้าแสดงดิบ ๆ เจ้าหน้าที่จะงงว่าระบบเทียบอะไรกันแน่
    """
    return _strip_committee_title(name) or (name or "")


# หัวบทจริง vs บรรทัดบทในสารบัญ — ต่างกันที่ "มีชื่อบทและเลขหน้าอยู่บรรทัดเดียวกัน"
#   สารบัญ : "CHAPTER 4 RESULTS 23" / "บทที่ 4 ผลการวิจัย 23"
#   หัวบท  : "CHAPTER 4" (ชื่อบทอยู่บรรทัดถัดไป) หรือ "บทที่ 4 ผลการวิจัย"
_CHAPTER_HEAD_LINE = re.compile(r'^(?:CHAPTER|บทที่)\s*\d', re.I)
_TOC_CHAPTER_LINE = re.compile(r'^(?:CHAPTER|บทที่)\s*\d+\s+\S.*\s\d{1,3}\s*$', re.I)


def _looks_like_chapter_start(line):
    s = (line or "").strip()
    return bool(_CHAPTER_HEAD_LINE.match(s)) and not _TOC_CHAPTER_LINE.match(s)


# หัวคอลัมน์ "หน้า" / "Page" ที่พิมพ์ต่อท้ายบรรทัดแรกของหน้าสารบัญต่อ ("บทที่ 3 วิธีการดำเนินการวิจัย   หน้า") — อัปเดต 1.26.1
_TRAILING_COLUMN_HEADER = re.compile(r'\s(?:หน้า|pages?)\s*$', re.I)


def _is_page_number_line(line):
    """บรรทัดที่มีแต่เลขหน้า ("ฌ" / "iv" / "12") — "บทที่ 3" บรรทัดเดียวเป็นหัวต่อของบท ไม่ใช่เลขหน้า"""
    return bool(_BARE_PAGE_LABEL.fullmatch(_PAGE_LABEL_NOISE.sub('', (line or '').strip())))


def _is_listing_page(lines):
    """หน้ารายการ (สารบัญต่อ) ไหม — หัวคอลัมน์ "หน้า"/"Page" ในบรรทัดต้นหน้า หรือบรรทัดครึ่งหน้าขึ้นไปลงท้ายด้วยเลขหน้า ≥ 5 บรรทัด (อัปเดต 1.26.1)

    หน้าแรกของบทจริงเป็นร้อยแก้ว: บรรทัดที่ลงท้ายด้วยตัวเลข (ปี พ.ศ. เลขอ้างอิง) มีไม่กี่บรรทัด และไม่มีหัวคอลัมน์
    """
    content = [ln for ln in lines if not _is_page_number_line(ln)]
    if any(_LIST_COLUMN_HEADER.fullmatch(soft(ln)) or _TRAILING_COLUMN_HEADER.search(ln) for ln in content[:3]):
        return True
    # ไม่มีหัวคอลัมน์ ต้องเป็นรายการยาวพอ (≥ 5) — หน้าบทสั้น ๆ "เนื้อหา 1 / เนื้อหา 2 / เนื้อหา 3" ไม่ใช่รายการ
    numbered = sum(1 for ln in content if re.search(r'\d{1,3}\s*$', ln))
    return numbered >= 5 and numbered * 2 >= len(content)


def _toc_continuation_pages(pages, toc_start, hard_stop, limit=12):
    """หน้าทั้งหมดที่เป็น "สารบัญ" ต่อเนื่องจากหน้าแรก

    คำว่า "สารบัญ" พิมพ์เฉพาะหน้าแรก หน้าถัด ๆ ไปจึงหาจากลักษณะหน้าแทน:
    มีบรรทัดที่ลงท้ายด้วยเลขหน้าตั้งแต่ 3 บรรทัดขึ้นไป

    เดิมตัดไว้แค่ 4 หน้าตายตัว เล่มที่ 4 มีสารบัญ 5 หน้า (ซ ฌ ญ ฎ ฏ) หน้าสุดท้าย
    จึงหลุด — ซึ่งเป็นหน้าที่มี บรรณานุกรม / ภาคผนวก / ประวัติผู้วิจัย พอดี
    ระบบเลยฟ้องผิดว่า "ไม่พบหัวข้อ ... ในสารบัญ" ทั้งที่พิมพ์ไว้ครบ

    หน้าที่พิมพ์หัวข้อ "สารบัญ (ต่อ)" / "TABLE OF CONTENTS (Cont.)" ไว้ ให้นับเป็นหน้า
    สารบัญทันที ไม่ต้องผ่านเกณฑ์จำนวนบรรทัด — หน้าต่อหน้าสุดท้ายมักเหลือแค่ 1-2 รายการ
    (ภาคผนวกกับประวัติผู้วิจัย) ซึ่งไม่ถึงเกณฑ์ 3 บรรทัด แล้วถูกตัดทิ้งทั้งหน้า
    วัดกับเล่มจริง: ย้ายท้ายสารบัญ 2 บรรทัดไปหน้าถัดไป ระบบฟ้องผิดว่า
    "ไม่พบหัวข้อ ประวัติผู้วิจัย ในสารบัญ" ทั้งที่หน้านั้นเขียน TABLE OF CONTENTS (Cont.) ไว้
    """
    out = [toc_start]
    for idx in range(toc_start + 1, min(hard_stop, toc_start + limit, len(pages))):
        lines = [ln.strip() for ln in pages[idx].split('\n') if ln.strip()]
        if any(is_toc_heading(ln) for ln in lines[:3]):
            out.append(idx)
            continue
        # ขึ้นบทแล้ว = พ้นสารบัญแน่นอน (บรรทัดแรกมักเป็นเลขหน้า หัวข้อจึงอยู่บรรทัด 2)
        # ต้องแยกจาก "บรรทัดบทในสารบัญ" ให้ออก — หน้าสารบัญหน้าที่ 2 ขึ้นต้นด้วย
        # "CHAPTER 4 RESULTS 23" ได้ตามปกติ ถ้าเหมารวมจะตัดหน้าสารบัญทิ้ง (เล่มที่ 1)
        # หน้าสารบัญต่อที่พิมพ์ชื่อบทเดิมซ้ำต้นหน้า ไม่มีเลขหน้า ("บทที่ 3 วิธีการดำเนินการวิจัย   หน้า") ไม่ใช่หน้าแรกของบท —
        # ดูว่าทั้งหน้าเป็นรายการไหม (อัปเดต 1.26.1 เล่มจริง: หน้าต่อหลุด แล้วแดงผิด 7 ข้อ ไม่พบบรรณานุกรม/ภาคผนวก/บทที่ 4-6 ในสารบัญ)
        if any(_looks_like_chapter_start(ln) for ln in lines[:2]) and not _is_listing_page(lines):
            break
        if sum(1 for ln in lines if re.search(r'\d{1,3}\s*$', ln)) < 3:
            if _toc_tail_page(lines):
                out.append(idx)
            break
        out.append(idx)
    return out


def _toc_tail_page(lines):
    """หน้าสุดท้ายของสารบัญที่เหลือ 1–2 รายการ และไม่พิมพ์หัว "สารบัญ (ต่อ)" (อัปเดต 1.32.1)

    เจ้าของ 17 ธ.ค. 2569 "เล่มนี้มีประวัติผู้วิจัยในหน้าสารบัญนะ" — หน้าสารบัญหน้าสุดท้ายมีแค่เลขหน้าบนหัวกระดาษ
    กับ 2 รายการ (ภาคผนวกข้อสุดท้าย · ประวัติผู้วิจัย) ไม่ถึงเกณฑ์ 3 บรรทัด หน้าถูกตัดทิ้ง แล้วแดงผิดว่า
    "เล่มมีประวัติผู้วิจัย (BIOGRAPHY) แต่ไม่ปรากฏในสารบัญ"
    เงื่อนไขแคบที่สุด: เรียกเฉพาะหน้าที่ติดกับหน้าสารบัญก่อนหน้าและอยู่ก่อนหน้าที่มีหัวของตัวเอง (hard_stop) ·
    นอกจากเลขหน้าแล้วมี 1–2 บรรทัด และ "ทุกบรรทัด" เป็นรายการสารบัญ = มีจุดนำ (....) และลงท้ายด้วยเลขหน้า ·
    หน้าว่าง / หน้าที่มีบรรทัดอื่นปน / รายการไม่มีจุดนำ = ไม่นับ (ตัดเหมือนเดิม) · รับหน้านี้แล้วจบสารบัญ ไม่ไล่หน้าถัดไป
    """
    content = [ln for ln in lines if not _is_page_number_line(ln)]
    if not 1 <= len(content) <= 2:
        return False
    return all(re.search(r'\d{1,3}\s*$', ln) and _TOC_DOT_LEADER.search(ln) for ln in content)


_TOC_CHAPTER_NUMBER = re.compile(r'^(?:CHAPTER|บทที่)\s*(\d{1,2}|[IVXL\u2160-\u217F]+)\b', re.I)


def toc_repeated_chapter_lines(toc_lines):
    """ดัชนีใน toc_lines ของบรรทัดชื่อบทเดิมที่พิมพ์ซ้ำต้นหน้าสารบัญต่อ — หัวต่อของบท ไม่ใช่รายการใหม่ (อัปเดต 1.26.1)

    เล่มจริง: หน้า ซ จบที่หัวข้อย่อย 3.2 หน้า ฌ ขึ้นต้นด้วย "บทที่ 3 วิธีการดำเนินการวิจัย   หน้า" (ไม่มีเลขหน้า) แล้วต่อ 3.3 ·
    ต้องเป็นบรรทัดเนื้อหาแรกของหน้าที่ไม่ใช่หน้าแรกของสารบัญ ไม่มีเลขหน้า และเป็นเลขบทเดียวกับบทสุดท้ายของหน้าก่อน ·
    พิมพ์ "บทที่ 3" แยกบรรทัดกับชื่อบท (ไม่มีเลขหน้าทั้งคู่) ข้ามบรรทัดชื่อบทด้วย · ไม่ใช่ข้อผิด ไม่มีข้อแจ้ง
    """
    def chapter_no(text):
        m = _TOC_CHAPTER_NUMBER.match(text)
        if not m:
            return None
        token = m.group(1).upper()
        return int(token) if token.isdigit() else _roman_to_int(token)

    skip = set()
    last_chapter = None
    seen_pages = []
    for k, (page_idx, line) in enumerate(toc_lines):
        raw = (line or "").strip()
        if not raw or _is_page_number_line(raw):
            continue
        if page_idx not in seen_pages:
            seen_pages.append(page_idx)
            head = _TRAILING_COLUMN_HEADER.sub("", raw).strip()
            number = chapter_no(head)
            if (len(seen_pages) > 1 and number is not None and number == last_chapter
                    and not re.search(r'\d{1,3}\s*$', head[_TOC_CHAPTER_NUMBER.match(head).end():])):
                skip.add(k)
                if _chapter_match(head) is not None:                       # "บทที่ 3" แยกบรรทัดกับชื่อบท
                    for j in range(k + 1, min(k + 3, len(toc_lines))):
                        nxt = toc_lines[j][1].strip()
                        if not nxt or toc_lines[j][0] != page_idx:
                            continue
                        if not re.match(r'\d', nxt) and not re.search(r'\d{1,3}\s*$', nxt):
                            skip.add(j)
                        break
                continue
        number = chapter_no(raw)
        if number is not None:
            last_chapter = number
    return skip


def ethesis_matches_book(approved, pages):
    """ไฟล์ eThesis กับไฟล์เล่ม "น่าจะเป็นของนักศึกษาคนเดียวกัน" ไหม

    คืน (ตรงกันไหม, [สัญญาณที่ตรวจ], [สัญญาณที่พบ])

    ดู 3 สัญญาณจากส่วนนำ: รหัสนักศึกษา / ชื่อนักศึกษา / ชื่อเรื่อง
      - เจอ "อย่างน้อยหนึ่งอย่าง" = คนเดียวกัน · ที่เหลือไม่ตรงคือข้อผิดของเล่มจริง ๆ
      - ไม่เจอเลยสักอย่าง = น่าจะอัปโหลดไฟล์สลับคน เพราะเล่มที่พิมพ์ผิดจริง ๆ
        ยากมากที่จะผิดพร้อมกันทั้งรหัส ทั้งชื่อ และทั้งชื่อเรื่อง

    เกิดขึ้นจริงหลายครั้งตอนใช้งาน แล้วรายงานออกมาแดงยาวเป็นสิบข้อโดยไม่มีข้อไหน
    ช่วยอะไรเลย เจ้าหน้าที่ที่ไม่ทันสังเกตอาจส่งกลับให้นักศึกษาแก้ทั้งที่เล่มไม่ผิด
    """
    front = "\n".join(pages[:20])
    nfront, digits = norm(front), re.sub(r'\D', '', front)
    checked, found = [], []

    student_id = re.sub(r'\D', '', (approved.get("student_id") or ""))
    if len(student_id) >= 6:
        checked.append("รหัสนักศึกษา")
        if student_id in digits:
            found.append("รหัสนักศึกษา")

    names = [approved.get("student_name"), approved.get("student_name_th")]
    keys = [norm(_strip_student_title(nm)) for nm in names if soft(nm or "")]
    if keys:
        checked.append("ชื่อนักศึกษา")
        if any(k and k in nfront for k in keys):
            found.append("ชื่อนักศึกษา")

    titles = [t for t in (approved.get("title_en"), approved.get("title_th"))
              if len(norm(t or "")) >= 20]
    if titles:
        checked.append("ชื่อเรื่อง")
        # ชื่อเรื่องยาวและพิมพ์ผิดบางคำได้ จึงหาว่ามี "ท่อนยาว ๆ" ของชื่อเรื่องโผล่ไหม
        # (แบ่งเป็นคำไม่ได้ เพราะภาษาไทยไม่เว้นวรรคระหว่างคำ)
        for title in titles:
            nt = norm(title)
            chunks = [nt[i:i + 15] for i in range(0, len(nt) - 14, 5)]
            if any(c in nfront for c in chunks):
                found.append("ชื่อเรื่อง")
                break

    return (bool(found) or len(checked) < 2), checked, found


def _page_count_issue(count_wrong, last_arabic, continuous=False):
    """รวม "จำนวนหน้ารวมไม่ตรง" ของทุกหน้าบทคัดย่อเป็นข้อเดียว

    count_wrong = [(ชื่อตำแหน่ง, เลขที่เล่มระบุ), ...]
    คืน (zone, ตำแหน่ง, ข้อความ "พบ")

    จำนวนหน้ารวมเป็นค่าเดียวของทั้งเล่ม แต่พิมพ์ไว้ทั้งบทคัดย่อไทยและอังกฤษ
    เดิมฟ้องหน้าละข้อ = ข้อความเดียวกันสองข้อ · ยุบเป็นข้อเดียวได้ แต่ต้องบอก
    ให้ครบว่าเป็นหน้าไหนบ้าง (และถ้าสองหน้าระบุคนละเลข ต้องบอกว่าหน้าไหนระบุเท่าไร)
    """
    where = " และ ".join(lbl for lbl, _num in count_wrong)
    stated = {num for _lbl, num in count_wrong}
    # นโยบายเจ้าหน้าที่ (ส.ค. 2569): ให้เป็น "สีส้ม" เสมอ ไม่ฟันธงแดง ต่างกันกี่หน้าก็ตาม
    # เพราะ "เลขหน้าสุดท้าย" ที่ระบบอ่านได้ขึ้นกับว่าอ่านเลขหน้าท้ายเล่มออกครบไหม
    # (หน้าภาคผนวกที่เป็นภาพสแกน/หน้าที่พิมพ์เลขหน้าไม่ชัด ทำให้ระบบอ่านได้น้อยกว่าจริง)
    # ระบบยืนยันเองไม่ได้ว่าเป็นความผิดของเล่ม จึงส่งให้เจ้าหน้าที่ตัดสิน
    # อัปเดต 1.5 เคยเปลี่ยนเป็น "ต่างเกิน 2 หน้า = แดง" จากการเข้าใจผิด — เจ้าของยืนยัน 21 ต.ค. 2569 ว่า
    # "ถ้าเลขต่างกัน แจ้งส้ม อันนี้ถูกต้องแล้ว" จึงคืนเป็นส้มเสมอ
    zone = "ORANGE"
    # ส่วนท้ายเริ่มเลขหน้า 1 ใหม่ (PAGE.BACK_MATTER_RESTART อัปเดต 1.34) — เทียบกับเลขหน้าสุดท้ายถ้านับต่อเนื่อง
    last_text = (f"เลขหน้าสุดท้ายถ้านับต่อเนื่องคือ {last_arabic}" if continuous
                 else f"เลขหน้าสุดท้ายที่ระบบอ่านได้คือ {last_arabic}")
    if len(stated) == 1:
        found = f"ระบุจำนวนหน้า {stated.pop()} แต่{last_text}"
    else:
        detail = " และ ".join(f"{lbl} ระบุ {num}" for lbl, num in count_wrong)
        found = f"ระบุจำนวนหน้าไม่ตรงกัน: {detail} ส่วน{last_text}"
    return zone, where, found


def committee_name_for_case(text):
    """ชื่อคนล้วน ๆ สำหรับตรวจตัวพิมพ์ — ตัดคุณวุฒิท้ายชื่อและตำแหน่งวิชาการออก

    ระบบอ่านชื่อจากตารางลายเซ็นมาทั้งช่อง คุณวุฒิที่พิมพ์ต่อท้ายจึงติดมาด้วย
    กฎนี้เคยถูกถอดออกเพราะเหตุนี้ (ก.ย. 2569) — เล่มจริงได้ข้อส้มซ้ำทั้งสองหน้า

        "Weerawat Limroonreungrat, PT"     ติด ", PT" แล้วถูกตัดสินว่าไม่ใช่ Capital Case
        "Assist.Prof. Hoon Kim, ATC"       ติด ", ATC" เหมือนกัน

    ทั้งสองชื่อถูกต้องอยู่แล้ว ตัดคุณวุฒิออกก่อนแล้วผ่านทั้งคู่ เจ้าหน้าที่จึงสั่งให้เอา
    กฎกลับมาพร้อมการตัดคุณวุฒิ (ก.ย. 2569)
    """
    return _strip_committee_title((text or "").split(",")[0]).strip()


def _report_committee_name_case(rep, members, loc):
    """ชื่อกรรมการบนหน้าลงนามต้องเป็น Sentence Case (เจ้าหน้าที่สั่ง ก.ย. 2569)

    ชื่อคนเป็นคำนามเฉพาะ Sentence Case ของชื่อจึงขึ้นต้นตัวใหญ่ทั้งชื่อและนามสกุล
    ("Mathuros Tipayamongkholgul") ตัวตรวจจึงใช้ _is_title_case ได้ตรงตัว ข้อความ
    ต้องอธิบายไว้ด้วยว่าหมายถึงอะไร ไม่งั้นนักศึกษาที่อ่าน Sentence Case ตามตัวอักษร
    จะพิมพ์นามสกุลเป็นตัวเล็ก แล้วโดนฟ้องซ้ำ

    หน้าลงนามใช้ตัวพิมพ์แบบชื่อคน ("Mathuros Tipayamongkholgul") ต่างจากหน้าบทคัดย่อ
    ที่ต้องเป็น UPPERCASE ทั้งหมด — นักศึกษาที่คัดรายชื่อจากหน้าบทคัดย่อมาวางจะได้
    ตัวพิมพ์ใหญ่ทั้งบรรทัด ซึ่งเป็นอาการที่กฎนี้จับ

    ตรวจเฉพาะชื่อภาษาอังกฤษ — ภาษาไทยไม่มีตัวพิมพ์ใหญ่-เล็ก

    **สีส้ม ไม่ใช่แดง** เพราะระบบอ่านชื่อจากตารางลายเซ็น ยังอ่านคร่อมช่องได้
    (เหตุผลเดียวกับที่กฎนี้เคยถูกถอดออกทั้งกฎ) ให้เจ้าหน้าที่เปิดหน้านั้นยืนยัน
    """
    bad = []
    for key in sorted(members):
        core = committee_name_for_case(members.get(key))
        if core and re.search(r'[A-Za-z]', core) and not _is_title_case(core):
            bad.append(core)
    if not bad:
        return
    shown = ", ".join(f'"{n}"' for n in bad)
    rep.add("ORANGE", "front_matter", loc,
            f"ชื่อกรรมการบนหน้านี้ไม่ใช่ Sentence Case: {shown}",
            "ชื่อกรรมการบนหน้าลงนามต้องเป็น Sentence Case คือตัวพิมพ์ใหญ่เฉพาะอักษรแรก"
            "ของชื่อและนามสกุล ไม่ใช่ตัวพิมพ์ใหญ่ทั้งหมดแบบหน้าบทคัดย่อ",
            "แก้ชื่อกรรมการบนหน้านี้เป็น Sentence Case แล้วให้เจ้าหน้าที่ยืนยัน",
            "FRONT.COMMITTEE")


def _committee_names(expected):
    """รายชื่อจากข้อมูลอนุมัติ — รับได้ทั้ง list ของ dict {'name': ...} และ list ของ str"""
    return [m.get("name", "") if isinstance(m, dict) else (m or "") for m in expected]


# เอกสารต้นทางของรายชื่อแต่ละชุด (ชื่อแบบฟอร์มของบัณฑิตวิทยาลัย) ตามที่เจ้าหน้าที่
# กำหนด ส.ค. 2569 — รายงานภาษาอังกฤษเรียกฟอร์มเดียวกันว่า GR.1 / GR.2
#   หน้าลงนาม 1 (คณะกรรมการที่ปรึกษา) = บฑ.1
#   หน้าลงนาม 2 (คณะกรรมการสอบ)       = บฑ.2
#   หน้าบทคัดย่อ (คณะกรรมการที่ปรึกษา) = บฑ.1
COMMITTEE_SOURCE_FORM = {"advisory": "บฑ.1", "exam": "บฑ.2"}


# ชุดรายชื่อที่ต้องปรากฏบนหน้าลงนามแต่ละหน้า เรียงตามลำดับหน้า
# เจ้าหน้าที่กำหนด ส.ค. 2569: "บฑ.1 หน้าลงนาม 1 และบทคัดย่อ · บฑ.2 หน้าลงนาม 2"
SIGNATURE_PAGE_COMMITTEE = ("advisory", "exam")


def signature_page_committee(sig_pages, page_index):
    """ชุดรายชื่อที่หน้านี้ต้องเทียบด้วย — ยึด "ลำดับหน้า" ไม่ใช่หัวข้อบนหน้า

    หน้าลงนามหน้าแรกคือคณะกรรมการที่ปรึกษา (บฑ.1) หน้าที่สองคือคณะกรรมการสอบ (บฑ.2)
    ตายตัวตาม template ไม่ต้องอ่านหัวข้อบนหน้าเพื่อเดา

    ยึดลำดับดีกว่ายึดหัวข้อสองเหตุผล
      1. ลำดับเชื่อได้เสมอ ส่วนหัวข้ออ่านพลาดได้ (ฟอนต์เพี้ยน/หน้าสแกน)
      2. เล่มที่สลับสองหน้ากันคือเล่มที่ผิด การยึดหัวข้อจะ "ตามน้ำ" ไปเทียบให้ถูกชุด
         แล้วความผิดนั้นหายไปจากรายงาน

    คืน '' ถ้าหน้านี้ไม่ได้อยู่ในสองหน้าแรก
    """
    try:
        return SIGNATURE_PAGE_COMMITTEE[list(sig_pages).index(page_index)]
    except (ValueError, IndexError):
        return ""


def committee_source_form(kind):
    """ชื่อฟอร์มต้นทางที่ใช้เทียบรายชื่อชุดนี้ — ชนิดหน้าที่อ่านไม่ออกถือเป็น บฑ.1"""
    return COMMITTEE_SOURCE_FORM.get(kind) or "บฑ.1"


# ช่องในตารางลายเซ็นที่ "ไม่มีตัวอักษรเลย" ไม่ใช่ชื่อคน (เศษเส้น/ตัวเลข/สัญลักษณ์)
_NAME_HAS_LETTER = re.compile(r'[A-Za-zก-๙]')


def committee_name_list(members):
    """เฉพาะ "ชื่ออาจารย์" ในตารางลายเซ็น เรียงตามลำดับช่อง

    เจ้าหน้าที่สั่ง (ส.ค. 2569) ว่าให้นับเฉพาะชื่ออาจารย์ ช่องคงที่ของ template
    (คณบดี / ประธานหลักสูตร / ข้อความตัวอย่าง) ถูกคัดออกตั้งแต่ _sig_clean_name แล้ว
    เหลือกันเศษที่ไม่มีตัวอักษรเลยออกอีกชั้น เพื่อไม่ให้ถูกนับเป็นคนหนึ่งคน
    """
    return [members[k] for k in sorted(members)
            if members.get(k) and _NAME_HAS_LETTER.search(members[k])]


def committee_read_is_trustworthy(names):
    """รายชื่อที่อ่านมาหน้าตาน่าเชื่อพอจะเอาไปเทียบหรือไม่

    ใช้ตัดสินว่า "นับจำนวนได้ไหม" — ตารางลายเซ็นเป็นตาราง 2 คอลัมน์คั่นด้วยเส้นประ
    ซึ่งอ่านพลาดได้หลายแบบและเคยพลาดมาแล้วทุกแบบในเล่มจริง:
      - เส้นแบ่งคอลัมน์คลาดไป 0.13 pt  ชื่อขาดครึ่ง ("มยุรี หอมสนิท" -> "หอมสนิท")
      - ฟอนต์เว้นช่องกลางคำ            ชื่อถูกตัดเป็นหลายคำ ("วันเพ็ญ แก้ว ปาน")
      - วรรณยุกต์หลุดเป็นคำของตัวเอง    ("สุภาภรณ ์ สงค์ประชา")
      - ข้อความชั้นเก่าที่ถมขาวไว้        ชื่อซ้ำหรือไปโผล่ผิดช่อง
      - อ่านเส้นประไม่ครบ               แถวคณบดีเลื่อนขึ้นมาเป็นกรรมการ

    ทุกแบบให้ผลเป็น "ชื่อที่ไม่ใช่ชื่อคน" — ท่อนเดียวโดด ๆ หรือเศษข้อความ และทำให้
    **จำนวนที่นับได้ผิดไปด้วย** (ชื่อแตกครึ่งกลายเป็นสองคน) ถ้าฟ้องดื้อ ๆ จะกลายเป็น
    บอกว่าเล่มที่ถูกอยู่แล้วมีรายชื่อไม่ครบ จึงต้องเช็คก่อนว่าทุกช่องหน้าตาเป็น
    "ชื่อ นามสกุล" จริง
    """
    return bool(names) and all(
        _looks_like_person_name(_strip_committee_title(n) or n) for n in names)


# เหตุผลที่เขียนในรายการสีม่วง ตามว่าระบบนับจำนวนให้ได้หรือไม่
_COMMITTEE_NOTE_LEAD = {
    "counted": "ระบบนับจำนวนอาจารย์เทียบกับ {form} ให้แล้ว แต่ไม่ได้เทียบชื่อ "
               "โปรดทานรายชื่อเอง",
    # เทียบชื่อแล้ว บางลำดับไม่ตรง — คู่กับข้อสีส้ม (compare_committee_names อัปเดต 1.24)
    "compared": "ระบบเทียบรายชื่อกับ {form} แล้ว บางลำดับไม่ตรง (ดูข้อสีส้ม) โปรดทานรายชื่อเอง",
    "unclear": "ระบบอ่านรายชื่อบนหน้านี้ได้ไม่ชัด จึงนับจำนวนเทียบกับ {form} ไม่ได้ "
               "โปรดทานรายชื่อเอง และดูรายชื่อที่ระบบอ่านได้ในข้อมูลประกอบ",
}


def _note_committee_reference(rep, expected, loc, rule_id="FRONT.COMMITTEE",
                              form="บฑ.1", status="unclear"):
    """รายชื่ออาจารย์ตามข้อมูลต้นทาง = รายการให้เจ้าหน้าที่ทานเอง (สีม่วง)

    ระบบไม่เทียบชื่อให้ (ดู _report_committee_count) รายการนี้จึงเป็นที่เดียวที่
    เจ้าหน้าที่จะเห็นรายชื่อตามฟอร์ม เหตุผลต้องตรงกับสิ่งที่ระบบทำได้จริง เจ้าหน้าที่
    จะได้รู้ว่าเมื่อไรที่แม้แต่ "จำนวน" ก็เชื่อไม่ได้ (committee_read_is_trustworthy)
    """
    names = "  ".join(f'{k}. {_display_committee_name(n)}'
                      for k, n in enumerate(_committee_names(expected), start=1))
    lead = _COMMITTEE_NOTE_LEAD.get(status, _COMMITTEE_NOTE_LEAD["unclear"])
    rep.add_human(loc, f"{lead.format(form=form)} รายชื่อตาม {form} คือ {names}", rule_id)


def _report_committee_count(rep, expected, found_names, loc, form="บฑ.1",
                            rule_id="FRONT.COMMITTEE"):
    """จำนวนรายชื่อบนหน้าต้องเท่ากับที่ได้รับอนุมัติในฟอร์มต้นทาง (บฑ.1 / บฑ.2)

    เจ้าหน้าที่สั่ง (ส.ค. 2569): *"ทั้งไทยและอังกฤษ ไม่ต้องเทียบชื่อ สมมุติว่าใน บฑ.1
    หรือ บฑ.2 เป็น 3 ชื่อ ในเล่มมี 2 หรือ 4 ชื่อ ... แจ้งว่ารายชื่อไม่ครบตามที่ได้รับ
    อนุมัติใน บฑ.1 หรือ 2 แล้วแต่หน้า และก็บอกว่าควรมีชื่ออะไรบ้าง"*

    **ไม่เทียบชื่อเลย** เพราะชื่อในเล่มกับในฟอร์มต่างกันได้โดยเล่มไม่ผิด — เล่มหลักสูตร
    นานาชาติพิมพ์ชื่ออังกฤษขณะที่ฟอร์มเก็บชื่อไทย และคนไทยสะกดชื่อตัวเองตามพาสปอร์ต
    ไม่ได้ตามหลักถอดเสียง (วัดจากคู่ชื่อจริง 9 คนในเล่มทดสอบ: ถอดเสียงตามหลัก
    ราชบัณฑิตฯ แล้วตรงกับที่เล่มพิมพ์ 0 คน — "จันทราทิตย์" ถอดได้ "Chanthrathit"
    แต่เจ้าตัวสะกด "Chantratita")

    **จำนวนไม่ตรง = แดงทั้งสองทาง** (เจ้าหน้าที่สั่ง ก.ย. 2569 — เดิมขาดเป็นส้ม)

    ทั้งขาดและเกินต้องแจ้งสีแดง และต้องอ้างถึง บฑ.1 / บฑ.2 ให้ชัดว่าเทียบกับอะไร

    **ข้อควรระวังที่ยอมรับแล้ว:** จำนวนที่นับได้ขึ้นกับว่าระบบอ่านตารางลายเซ็นออกครบไหม
    ถ้าอ่านไม่ครบจะได้ชื่อ *น้อยกว่า* ความจริง แล้วฟ้องแดงทั้งที่เล่มถูก — เจ้าหน้าที่
    รับความเสี่ยงนี้แล้ว จึงต้องเปิดหน้านั้นดูก่อนส่งกลับให้นักศึกษา

    เล่มจริงที่เจอ (ก.ย. 2569) หน้าลงนาม 2 พิมพ์กรรมการซ้ำสองคน คนละสองครั้ง
    (Tran Kiem Hao กับ Karl Peltzer บรรทัดคุณวุฒิเขียน "Ph.D." กับ "PhD" ต่างกัน)
    จึงได้ 7 ชื่อจากที่อนุมัติไว้ 5 — ของเดิมเป็นส้มพร้อมคำแนะนำว่า "ถ้าครบแล้วแปลว่า
    ระบบอ่านบางช่องไม่ออก ให้ผ่านได้" ซึ่งชี้ผิดทางสำหรับกรณีเกิน

    อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569): บรรทัดที่ควรเป็น **ไม่ยกรายชื่อ** แล้ว เหลือ "กรุณาตรวจสอบรายชื่อกับ บฑ.x
    อีกครั้ง" (ทั้งหน้าผลตรวจ ข้อความสรุป และชีท) — รายชื่อตามฟอร์มยังอยู่ในรายการสีม่วงให้เจ้าหน้าที่ทาน
    """
    want = _committee_names(expected)
    if not want or len(found_names) == len(want):
        return
    short = len(found_names) < len(want)
    lead = (f"รายชื่อไม่ครบตามที่ได้รับอนุมัติใน {form}" if short else
            f"รายชื่อเกินจากที่ได้รับอนุมัติใน {form}")
    rep.add("RED", "front_matter", loc,
            f"{lead}: หน้านี้มี {len(found_names)} ชื่อ แต่อนุมัติไว้ {len(want)} ชื่อ",
            f"กรุณาตรวจสอบรายชื่อกับ {form} อีกครั้ง",
            (f"เพิ่มรายชื่อที่ขาดให้ครบตาม {form}" if short else
             f"ลบรายชื่อที่เกินออก ให้เหลือเฉพาะรายชื่อตาม {form}"),
            rule_id)


_SIG_LABEL_KIND = {'i': 'advisory', 'ii': 'exam',
                   norm('ก'): 'advisory', norm('ข'): 'exam'}


def signature_page_kind(page_label, page_text):
    """หน้าลงนามหน้านี้เป็นของใคร — ยึด "เลขหน้า" ก่อนตามกติกาเจ้าหน้าที่

    หน้า i (ไทย: ก) = คณะกรรมการที่ปรึกษา, หน้า ii (ไทย: ข) = คณะกรรมการสอบ
    ถ้าเลขหน้าอ่านไม่ได้หรือไม่ใช่ i/ii/ก/ข ค่อยดูจากหัวข้อบนหน้าแทน
    """
    label = (page_label or '').strip()
    return _SIG_LABEL_KIND.get(label.lower()) or _SIG_LABEL_KIND.get(norm(label)) \
        or _committee_page_kind(page_text)


# เลขหน้าที่หน้าลงนามแต่ละหน้าต้องพิมพ์ไว้ ตามลำดับหน้า (อังกฤษ, ไทย)
SIGNATURE_PAGE_LABELS = (("i", "ก"), ("ii", "ข"))


def signature_page_position(sig_pages, page_index):
    """ชื่อตำแหน่งของหน้าลงนาม — ใช้คำเดียวกันทุกกฎ

    เจ้าหน้าที่กำหนด ส.ค. 2569: หัวกลุ่มในสรุปเป็น "หน้าลงนาม" ส่วนตำแหน่งของแต่ละข้อ
    เป็น "หน้าลงนาม 1" / "หน้าลงนาม 2"

    เดิมกฎแต่ละตัวเรียกหน้าเดียวกันคนละแบบ — บ้างตามบทบาทของหน้า
    ("หน้าอาจารย์ที่ปรึกษา" / "หน้ากรรมการสอบ") บ้างตามลำดับ ("หน้าลงนามหน้า 1")
    บ้าง "หน้าลงนาม 1" เจ้าหน้าที่อ่านรายงานแล้วนึกว่าเป็นคนละหน้ากัน ทั้งที่หน้าเดียวกัน

    ยึด "ลำดับที่เจอในไฟล์" ไม่ใช่บทบาทของหน้า เพราะลำดับเชื่อได้เสมอ ส่วนบทบาท
    อาจแยกไม่ออกเมื่อเลขหน้าผิดและหัวข้ออ่านไม่ได้ (ดู signature_page_kind)
    """
    try:
        return f"หน้าลงนาม {list(sig_pages).index(page_index) + 1}"
    except ValueError:
        return "หน้าลงนาม"


SCAN_IMAGE_SHARE = 0.85      # ภาพเดียวครอบพื้นที่หน้าอย่างน้อยเท่านี้ = แผ่นสแกนเต็มหน้า (อัปเดต 1.8.2)


def full_page_image(pdf_page):
    """แผ่นนี้มีภาพเดียวที่ครอบเกือบทั้งหน้า (SCAN_IMAGE_SHARE) ไหม — แผ่นสแกนที่มีชั้นข้อความ OCR ก็ยังเป็นภาพเต็มหน้า

    สำรวจเล่มจริง 9 เล่ม (28 ต.ค. 2569): แผ่นต้นเล่มของเล่มปกติไม่มีภาพเลย (โลโก้บนหน้าลงนามไม่มี) ภาพใหญ่สุด
    ทั้งเล่มของเล่มอื่นครอบ 72% ของหน้า (ภาคผนวก) · หน้าลงนามสแกนของเล่มที่เจ้าของส่งครอบ 100%
    """
    width, height = float(pdf_page.width or 0), float(pdf_page.height or 0)
    if width <= 0 or height <= 0:
        return False
    for image in pdf_page.images or ():
        w = min(float(image["x1"]), width) - max(float(image["x0"]), 0.0)
        h = min(float(image["bottom"]), height) - max(float(image["top"]), 0.0)
        if w > 0 and h > 0 and w * h >= SCAN_IMAGE_SHARE * width * height:
            return True
    return False


def scanned_signature_pages(page_texts, cover_idx, sig_pages, image_pages, full_image_pages=()):
    """แผ่นภาพสแกนที่อยู่ตรงตำแหน่งหน้าลงนาม (ถัดจากหน้าปก) — ระบบอ่านข้อความบนแผ่นนั้นไม่ได้

    เจ้าของทัก (21 ต.ค. 2569): เล่มที่สแกนหน้าลงนามที่เซ็นแล้วมาใส่เป็นภาพ ได้ "ไม่พบหน้าลงนามในเล่ม"
    ทั้งที่มีหน้าลงนาม แค่อ่านไม่ได้ ต้องแจ้งว่าอ่านไม่ได้และให้แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม
    นับแผ่นที่มีภาพและไม่มีข้อความ (หรือมีแค่เลขหน้า) ไล่จากแผ่นถัดจากปกจนเจอแผ่นที่มีข้อความ
    รวมกับหน้าลงนามที่อ่านได้แล้วไม่เกิน 2 แผ่น · หน้าขาวล้วนที่ไม่มีภาพไม่นับ (คงเป็น "ไม่พบหน้าลงนาม")
    อัปเดต 1.8.2 (เจ้าของสั่ง 28 ต.ค. 2569): แผ่นสแกนที่มีชั้นข้อความ OCR เพี้ยนติดมา ("THEE FFECOTFS…") มีข้อความ
    จึงไม่เคยเข้าเงื่อนไข เล่มจริงได้ "ไม่พบหน้าลงนาม" + "ไม่ได้พิมพ์เลขหน้า" + หัวกระดาษ — แผ่นภาพเต็มหน้า
    (full_image_pages) นับเป็นแผ่นสแกนไม่ว่าจะมีข้อความหรือไม่ รวมทั้งแผ่นที่ข้อความ OCR อ่านออกเป็นหน้าลงนามได้
    (ผู้เรียกตัดแผ่นที่คืนไปออกจากหน้าลงนามที่อ่านได้)
    """
    full = set(full_image_pages or ())
    readable = [i for i in sig_pages if i not in full]
    if len(readable) >= 2:
        return []
    found, i = [], cover_idx + 1
    while i < len(page_texts) and len(found) + len(readable) < 2:
        if i not in readable:
            if i not in full and (i not in image_pages or not _is_blank_page_text(page_texts[i])):
                break
            found.append(i)
        i += 1
    return found


def cover_page_label(page_labels, header_words, cover_idx):
    """เลขหน้าที่พิมพ์ไว้ที่หัวกระดาษของหน้าปก ('' ถ้าไม่มี) — หน้าปกต้องไม่มีเลขหน้า

    เล่มจริง (เจ้าของยืนยัน 26 ต.ค. 2569 — อัปเดต 1.6.1) พิมพ์ "1" ที่หัวกระดาษปก แล้วไปขึ้นที่บทที่ 1 ว่า "เลขหน้าไม่ต่อเนื่อง
    หน้าก่อนหน้านี้พิมพ์เลข 1" พร้อมข้อหัวกระดาษส่วนนำ (หน้า 1) อีกข้อ จากต้นเหตุเดียว
    นับเฉพาะเลขที่อยู่ในแถบหัวกระดาษจริง (header_words) — บรรทัดสุดท้ายของปกบางแบบเป็นปี ("2569") ซึ่งไม่ใช่เลขหน้า
    """
    label = page_labels.get(cover_idx, "")
    words = header_words[cover_idx] if 0 <= cover_idx < len(header_words) else ()
    return label if label and label in words else ""


_WHITE_TOLERANCE = 0.02     # ค่าสีที่นับว่าขาว (1 - 0.02 ขึ้นไป · CMYK 0.02 ลงไป)
_COVER_TOLERANCE = 0.5      # จุด — กล่องต้องครอบตัวอักษรมิดทุกด้าน (เผื่อปัดเศษ)


def _white_filled_shape(obj):
    """กล่อง/รูปทรงที่เติมสีขาวทึบ (เทา 1 · RGB 1,1,1 · CMYK 0,0,0,0)"""
    if not getattr(obj, "fill", False):
        return False
    color = getattr(obj, "non_stroking_color", None)
    if isinstance(color, (int, float)):
        color = (color,)
    if not isinstance(color, (tuple, list)) or not color or not all(isinstance(c, (int, float)) for c in color):
        return False
    if len(color) == 4:
        return all(c <= _WHITE_TOLERANCE for c in color)
    return len(color) in (1, 3) and all(c >= 1 - _WHITE_TOLERANCE for c in color)


def _white_box(obj):
    """(x0, y0, x1, y1) ของกล่องเติมขาวทึบ — LTRect หรือ LTCurve ที่เป็นสี่เหลี่ยมแนวตรง · อย่างอื่น = None"""
    kind = type(obj).__name__
    if kind not in ("LTRect", "LTCurve") or not _white_filled_shape(obj):
        return None
    if kind == "LTCurve":
        pts = getattr(obj, "pts", None) or ()
        xs, ys = {round(p[0], 1) for p in pts}, {round(p[1], 1) for p in pts}
        if len(pts) < 4 or len(xs) != 2 or len(ys) != 2:
            return None
    return (obj.x0, obj.y0, obj.x1, obj.y1)


def _layout_in_draw_order(objs):
    """วัตถุใน LTPage เรียงตามลำดับการวาด (กางกลุ่ม LTFigure ออกตามตำแหน่งที่วาด)"""
    for obj in objs:
        if type(obj).__name__ == "LTFigure":
            yield from _layout_in_draw_order(getattr(obj, "_objs", ()))
        else:
            yield obj


def hidden_header_words(pdf_page, words):
    """คำในแถบหัวกระดาษที่ถูกกล่องทึบสีขาว "ที่วาดทีหลัง" ครอบมิดทุกตัวอักษร — บนกระดาษมองไม่เห็น (อัปเดต 2.4.2)

    เจ้าของสั่ง (22 ธ.ค. 2569 "แก้เป็น 2.4.2"): เล่มจริงพิมพ์เลขหน้า "i" ที่หัวกระดาษปกแล้ววาดกล่องขาวทับ เปิดไฟล์ไม่เห็นเลข
    แต่ได้ส้ม "หน้าปกมีเลขหน้า" · ตัดสินจากลำดับการวาดใน LTPage._objs: กล่องขาวที่วาดก่อนตัวอักษร (อยู่ใต้ตัวอักษร
    ตัวอักษรยังมองเห็น — template บางแบบมีแถบขาวที่หัวกระดาษ) ไม่นับ · คำที่มีตัวอักษรมองเห็นแม้ตัวเดียวไม่นับ
    คืนรายการคำ (dict จาก extract_words) ที่ถูกซ่อน · ไม่มี / อ่านไม่ได้ = [] (ผู้เรียกจับ exception เอง)
    """
    height = float(getattr(pdf_page, "height", 0) or 0)
    if not height or not words:
        return []
    cutoff = header_band_bottom(words, height)
    band = [w for w in words if float(w.get("top", height)) < cutoff]
    if not band:
        return []
    chars, boxes = [], []
    for order, obj in enumerate(_layout_in_draw_order(pdf_page.layout._objs)):
        if type(obj).__name__ == "LTChar":
            if height - obj.y1 < cutoff and obj.get_text().strip():
                chars.append((order, obj.x0, obj.y0, obj.x1, obj.y1))
        else:
            box = _white_box(obj)
            if box:
                boxes.append((order, *box))
    if not boxes:
        return []
    t = _COVER_TOLERANCE

    def hidden(char):
        order, x0, y0, x1, y1 = char
        return any(b_order > order and bx0 - t <= x0 and by0 - t <= y0 and x1 <= bx1 + t and y1 <= by1 + t
                   for b_order, bx0, by0, bx1, by1 in boxes)

    out = []
    for word in band:
        top, bottom = height - float(word["bottom"]), height - float(word["top"])    # พิกัด PDF (y ขึ้นบน)
        inside = [c for c in chars if word["x0"] - t <= (c[1] + c[3]) / 2 <= word["x1"] + t
                  and top - t <= (c[2] + c[4]) / 2 <= bottom + t]
        if inside and all(hidden(c) for c in inside):
            out.append(word)
    return out


def drop_hidden_cover_header(header_words, fixed_band_headers, visible_headers, cover_idx):
    """หน้าปก: ใช้หัวกระดาษที่ตัดคำที่ถูกกล่องขาวซ่อน (hidden_header_words) — แก้ header_words / fixed_band_headers ในที่

    visible_headers = {ดัชนีหน้า: (header_tokens แถบขยาย, header_tokens แถบ 8% ตายตัว)} ของหน้าต้นเล่มที่มีคำถูกซ่อน
    เฉพาะหน้าปก (เจ้าของสั่งรอบนี้แก้เฉพาะปก) · เลขที่ถูกซ่อนจึงไม่เป็นเลขหน้าปก ไม่เข้าลำดับเลขหน้า (drop_cover_non_header_label
    ลบออกจาก page_labels) และไม่เป็นข้อความในหัวกระดาษส่วนนำ
    """
    if cover_idx not in visible_headers or not 0 <= cover_idx < len(header_words):
        return
    header_words[cover_idx], fixed = visible_headers[cover_idx]
    if cover_idx in fixed_band_headers:
        fixed_band_headers[cover_idx] = fixed


def drop_cover_non_header_label(page_labels, header_words, cover_idx):
    """ไม่อ่านเลขหน้าจากหน้าปก นอกจากเลขในแถบหัวกระดาษ (cover_page_label) — แก้ page_labels ในที่ (อัปเดต 2.4)

    เล่มจริงพิมพ์ปี "2026" เป็นบรรทัดล่างสุดของปก _extract_page_label อ่านเป็นเลขหน้า แล้วขึ้นแดง "เลขหน้าอารบิกแรกที่พบคือ
    2026" กับเหลือง "เลขหน้าย้อนกลับ" · เลขในหัวกระดาษปกยังอ่านไว้ให้ข้อส้ม "หน้าปกมีเลขหน้า" ตามเดิม
    """
    if cover_idx in page_labels and not cover_page_label(page_labels, header_words, cover_idx):
        del page_labels[cover_idx]


def _report_cover_page_label(rep, label):
    """ข้อเดียวที่หน้าปก ถ้อยคำเจ้าของ "หน้าปกมีเลขหน้า ต้องไม่มี" · ส้มเหมือนสองข้อเดิมที่ข้อนี้มาแทน"""
    if label:
        rep.add("ORANGE", "front_matter", "หน้าปก", "หน้าปกมีเลขหน้า", "ต้องไม่มี",
                "ลบเลขหน้าออกจากหน้าปก", "PAGE.NUMBERING")


def _report_blank_runs(rep, pages, printed, image_pages, sequence_ok, page_ref, skip=(),
                       sequence_reported=True):
    """หน้าที่ดึงข้อความไม่ได้ (หรือมีแค่เลขหน้า) รวมหน้าติดกันเป็นข้อเดียว ไม่ฟ้องแยกทีละหน้า

    ยืนยันเลขหน้าอารบิกและลำดับต่อเนื่องได้ = ข้อสังเกต · อ่านเลขหน้าไม่ได้ = ให้เจ้าหน้าที่ตรวจแทนการฟันธง
    อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569):
      - ช่วงที่อ่านเลขหน้าได้ทุกหน้า ไม่บอกว่า "ยืนยันลำดับเลขหน้าไม่ได้" อีก แม้ลำดับทั้งเล่มจะมีจุดกระโดด เพราะจุดกระโดด
        แจ้งแยกเป็น PAGE.NUMBERING_SEQUENCE แล้ว (sequence_reported) — เล่มจริงมีภาคผนวกภาพ 89 หน้าขึ้นส้มทั้งช่วง
      - หน้าที่มีภาพ (image_pages) เรียกว่าหน้ารูปภาพ/สแกน ไม่ใช่ "อาจเป็นหน้าว่าง"
    skip = หน้าที่แจ้งเป็นข้ออื่นไปแล้ว (แผ่นสแกนตรงหน้าลงนาม)
    """
    runs = []
    for idx, page_text in enumerate(pages):
        if not _is_blank_page_text(page_text) or idx in skip:
            continue
        if runs and runs[-1][-1] == idx - 1:
            runs[-1].append(idx)
        else:
            runs.append([idx])
    for run in runs:
        run_ref = page_ref(run[0]) if len(run) == 1 else \
            f"{page_ref(run[0])} ถึง {page_ref(run[-1])} ({len(run)} หน้า)"
        if any(not (pages[i] or '').strip() for i in run):
            kind = "ไม่มีข้อความให้ดึงเลย อาจเป็นหน้ารูปภาพ/สแกน เช่น ภาคผนวก"
        elif any(i in image_pages for i in run):
            kind = "มีเฉพาะเลขหน้ากับรูปภาพ เป็นหน้ารูปภาพ/สแกน"
        else:
            kind = "มีเฉพาะเลขหน้า อาจเป็นหน้าว่างที่ตั้งใจเว้น"
        all_numbered = all(i in printed for i in run)
        if all_numbered and sequence_ok:
            rep.add(BLANK_PAGE_ZONE, "body/end", run_ref,
                    f"ระบบดึงข้อความจากหน้านี้ไม่ได้ ({kind}) แต่เลขหน้าเรียงต่อเนื่องถูกต้อง",
                    "หน้าลักษณะนี้ที่การเรียงเลขหน้ายังคงถูกต้องเป็นข้อสังเกตและผ่านได้",
                    "ตรวจว่าเป็นหน้าภาพหรือหน้าว่างที่ตั้งใจเว้นไว้", "PAGE.BLANK")
        elif all_numbered and sequence_reported:
            rep.add(BLANK_PAGE_ZONE, "body/end", run_ref,
                    f"ระบบดึงข้อความจากหน้านี้ไม่ได้ ({kind}) แต่อ่านเลขหน้าได้ทุกหน้า",
                    "หน้าลักษณะนี้เป็นข้อสังเกตและผ่านได้ จุดที่เลขหน้าไม่ต่อเนื่องแจ้งแยกไว้แล้ว",
                    "ตรวจว่าเป็นหน้าภาพหรือหน้าว่างที่ตั้งใจเว้นไว้", "PAGE.BLANK")
        else:
            rep.add(UNCERTAIN_ZONE, "-", run_ref,
                    f"ระบบดึงข้อความจากหน้านี้ไม่ได้ ({kind}) และยืนยันลำดับเลขหน้าไม่ได้",
                    "เจ้าหน้าที่ตรวจสอบว่าเป็นหน้าภาพ/หน้าว่าง และเลขหน้ายังเรียงถูกต้อง",
                    "ตรวจด้วยตา", "UNCERTAIN.REVIEW")


EMPTY_PAGE_INTRO = "พบหน้าว่าง (ไม่มีข้อความ รูป หรือเลขหน้า)"


def _report_empty_pages(rep, empty_pages, page_labels):
    """หน้าว่างจริงทุกส่วนของเล่ม — ข้อเดียวทั้งเล่ม สีส้ม (อัปเดต 1.7 กฎใหม่ เจ้าของยืนยัน 27 ต.ค. 2569)

    หน้าว่างจริง = ไม่มีข้อความ รูป เส้นหรือกราฟิก และไม่มีเลขหน้า (ต่างจาก PAGE.BLANK ซึ่งเป็นหน้าภาพ/สแกน
    หรือหน้าที่มีแค่เลขหน้า) · "แผ่นที่ N ของไฟล์ PDF" = ลำดับแผ่นใน PDF นับจาก 1 รวมปก ส่วน "หน้า X ของไฟล์รูปเล่ม"
    = เลขหน้าที่พิมพ์ — ห้ามใช้สลับกัน · พบแผ่นเดียวบอกด้วยว่าอยู่ระหว่างหน้าไหน (ก่อนหน้าแรก/หลังหน้าสุดท้ายที่มีเลข
    บอกฝั่งเดียว) · หลายแผ่นไม่ต้องบอก · กดไม่ผ่าน = "ลบหน้าว่างที่แผ่นที่ … ของไฟล์ PDF ออก" (fail_text)
    """
    empty = sorted(empty_pages)
    if not empty:
        return
    sheets = ", ".join(str(i + 1) for i in empty)
    if len(empty) == 1:
        idx = empty[0]
        before = next((page_labels[i] for i in sorted(page_labels, reverse=True) if i < idx), "")
        after = next((page_labels[i] for i in sorted(page_labels) if i > idx), "")
        if before and after:
            where = f" อยู่ระหว่างหน้า {before} และหน้า {after} ของไฟล์รูปเล่ม"
        elif before:
            where = f" อยู่ต่อจากหน้า {before} ของไฟล์รูปเล่ม"
        elif after:
            where = f" อยู่ก่อนหน้า {after} ของไฟล์รูปเล่ม"
        else:
            where = ""
        found = f"{EMPTY_PAGE_INTRO} ที่แผ่นที่ {sheets} ของไฟล์ PDF{where}"
    else:
        found = f"{EMPTY_PAGE_INTRO} {len(empty)} แผ่น ที่แผ่นที่ {sheets} ของไฟล์ PDF"
    remove = f"ลบหน้าว่างที่แผ่นที่ {sheets} ของไฟล์ PDF ออก"
    rep.add(EMPTY_PAGE_ZONE, "-", "หน้าว่าง", found,
            "ไฟล์รูปเล่มต้องไม่มีหน้าว่างที่ไม่มีข้อความ รูป หรือเลขหน้า", remove, "PAGE.EMPTY",
            fail_text=remove)


def signature_dot_overflow(pdf_page):
    """จำนวนช่องลงนามที่เส้นประยาวจนล้นขึ้นบรรทัดใหม่ (อัปเดต 1.11 เจ้าของ 25 พ.ย. 2569 · ข้อแดง)

    ช่องที่ล้น = คอลัมน์เดียวกันมีบรรทัดเส้นประล้วนต่อกันสองบรรทัด ห่างกันไม่เกินหนึ่งบรรทัด (_SIG_DOTS_WRAP_GAP ตัวเดียวกับที่
    signature_committee_slots ใช้รวมเส้นที่ตัดบรรทัดเป็นเส้นเดียว) · เส้นประบรรทัดเดียวที่ยาวพอดีคอลัมน์ไม่นับ · เส้นประติดกันที่
    ห่างเกินหนึ่งบรรทัดคือช่องว่างของ template ไม่นับ · ล้นสามบรรทัดยังนับเป็นช่องเดียว · แบ่งคอลัมน์ด้วยกึ่งกลางของคำ
    ยกเว้นเส้นประที่คร่อมกึ่งกลางหน้า (ซ้ายกับขวาติดกันเป็นคำเดียว) นับเป็นเส้นประของทั้งสองฝั่ง
    """
    lines, sides = _sig_dot_layout(pdf_page)
    wraps = [lines[i + 1]['top'] - lines[i]['top'] <= _SIG_DOTS_WRAP_GAP for i in range(len(lines) - 1)]
    count = 0
    for i in range(len(lines) - 1):
        if not wraps[i]:
            continue
        for side in sides[i] & sides[i + 1]:
            if not (i > 0 and wraps[i - 1] and side in sides[i - 1]):
                count += 1
    return count


def _sig_dot_layout(pdf_page):
    """(บรรทัด, ฝั่งที่เป็นเส้นประล้วนของแต่ละบรรทัด {'L','R'}) ของหน้าลงนาม — ใช้ร่วมกันระหว่างข้อเส้นประล้น (1.11)
    กับข้อเส้นลงนามเปล่า (1.27) · บรรทัด = {'top', 'words', 'mid'} · ไม่มีคำ = ([], [])"""
    words = [w for w in _sig_words(pdf_page) if not _is_white_fill(w.get("non_stroking_color"))]
    if not words:
        return [], []
    mid = float(getattr(pdf_page, 'width', 595) or 595) / 2
    # เส้นแบ่งคอลัมน์จากเส้นประช่องขวาเหมือน signature_committee_slots — ช่องขวาเริ่มที่ x0 297.5 ซึ่งเลยกึ่งกลางหน้า (297.66)
    # ไปนิดเดียว ถ้าใช้กึ่งกลางหน้า เส้นประช่องขวาทุกเส้นจะ "คร่อมกึ่งกลาง" แล้วถูกนับเป็นสองฝั่ง
    dot_starts = [float(w['x0']) for w in words if _sig_is_dotted(w['text']) and float(w['x0']) > mid * 0.6]
    if dot_starts:
        mid = min(dot_starts) - 2.0
    lines = []
    for w in sorted(words, key=lambda w: (round(float(w['top'])), float(w['x0']))):
        top = float(w['top'])
        if lines and abs(lines[-1]['top'] - top) <= 6:
            lines[-1]['words'].append(w)
        else:
            lines.append({'top': top, 'words': [w]})

    def dotted_sides(line):
        sides = {}
        for w in line['words']:
            x0 = float(w['x0'])
            x1 = float(w.get('x1', x0 + 5 * len(w.get('text', ''))))
            dotted = _sig_is_dotted(w['text'])
            # เส้นประซ้ายกับขวาที่พิมพ์ติดกันเป็นคำเดียวคร่อมกึ่งกลางหน้า = เส้นประของทั้งสองช่อง — เล่มตัวอย่าง
            # (25 พ.ย. 2569) แถวคณบดี/ประธานหลักสูตรบนหน้าลงนาม 2 เคยถูกจัดไปฝั่งซ้ายฝั่งเดียว ช่องขวาที่ล้นจึงหายไป
            # (QA หัวหน้าทีม) · คำที่ไม่ใช่เส้นประยังแบ่งด้วยกึ่งกลางคำเหมือนเดิม
            if dotted and x0 < mid < x1:
                for side in ('L', 'R'):
                    sides.setdefault(side, []).append(True)
                continue
            side = 'R' if (x0 + x1) / 2 >= mid else 'L'
            sides.setdefault(side, []).append(dotted)
        return {side for side, flags in sides.items() if all(flags)}

    for line in lines:
        line['mid'] = mid
    return lines, [dotted_sides(line) for line in lines]


def signature_blank_lines(pdf_page):
    """[(ฝั่ง 'L'/'R', แถวที่)] ของเส้นลงนามที่ใต้เส้นไม่มีชื่อ (อัปเดต 1.27 เจ้าของ 11 ธ.ค. 2569 "Red")

    เจ้าของ: เส้นประที่ไม่มีชื่อ "ต้องไม่มีเส้นประในตำแหน่งนั้น ๆ" — เล่มจริงหน้า ก คอลัมน์ซ้ายมีเส้นเปล่า 3 เส้น (แถว 2, 3, 5)
    - แถว = ชุดบรรทัดเส้นประติดกัน (เส้นที่ล้นขึ้นบรรทัดใหม่ห่างไม่เกิน _SIG_DOTS_WRAP_GAP = เส้นเดียว แบบ 1.8.3/1.11) เริ่มนับ
      ที่บรรทัดเส้นประแรกที่มีทั้งสองคอลัมน์ (แถวผู้วิจัย + กรรมการคนที่ 1) — เส้นประใต้ชื่อเรื่อง (1.11.1) อยู่เหนือนั้น ไม่นับ
    - เส้นเปล่า = ฝั่งนั้นเป็นเส้นประ แต่ใต้เส้นจนถึงแถวถัดไป/ท้ายหน้า ฝั่งเดียวกันไม่มีข้อความเลย
    - แถวที่มีคำตำแหน่งของช่องสถาบัน (คณบดี / ประธานหลักสูตร / Dean / Director) ไม่ตรวจ — มีข้อช่องสถาบันของตัวเอง
    - เส้นประที่ถมขาว (มองไม่เห็น) ไม่ใช่เส้น · อ่านคำไม่ได้ = ไม่มีข้อ
    """
    lines, sides = _sig_dot_layout(pdf_page)

    def own_columns(line):
        """เส้นประแยกกันคนละคอลัมน์ — เส้นประใต้ชื่อเรื่องที่ลากยาวคร่อมกึ่งกลางหน้าเป็นคำเดียว ไม่ใช่แถวลงนาม
        (เส้นประช่องซ้ายของเล่มจริงเลยเส้นแบ่งคอลัมน์ไป 0.5 pt — ยังเป็นเส้นของคอลัมน์ซ้าย ต้องคร่อมเกิน 10 pt ทั้งสองฝั่ง)"""
        mid = line['mid']
        found = set()
        for w in line['words']:
            x0 = float(w['x0'])
            x1 = float(w.get('x1', x0 + 5 * len(w.get('text', ''))))
            if _sig_is_dotted(w['text']) and not x0 < mid - 10 < mid + 10 < x1:
                found.add('R' if (x0 + x1) / 2 >= mid else 'L')
        return found == {'L', 'R'}

    start = next((i for i, side in enumerate(sides) if side == {'L', 'R'} and own_columns(lines[i])), None)
    if start is None:
        return []
    runs = []                                   # [(บรรทัดแรก, บรรทัดสุดท้าย, ฝั่งที่เป็นเส้นประ)]
    for i in range(start, len(lines)):
        if not sides[i]:
            continue
        if runs and runs[-1][1] == i - 1 and lines[i]['top'] - lines[i - 1]['top'] <= _SIG_DOTS_WRAP_GAP:
            runs[-1] = (runs[-1][0], i, runs[-1][2] | sides[i])
        else:
            runs.append((i, i, set(sides[i])))

    def text_on(line, side):
        mid = line['mid']
        out = []
        for w in line['words']:
            x0 = float(w['x0'])
            x1 = float(w.get('x1', x0 + 5 * len(w.get('text', ''))))
            if ('R' if (x0 + x1) / 2 >= mid else 'L') == side and not _sig_is_dotted(w['text']):
                out.append(w['text'])
        return ''.join(out).strip()

    blank = []
    for row, (first, last, dotted) in enumerate(runs, start=1):
        end = runs[row][0] if row < len(runs) else len(lines)
        below = lines[last + 1:end]
        everything = ''.join(text_on(line, side) for line in lines[first:end] for side in ('L', 'R'))
        if _SIG_INSTITUTION_ROLE.search(re.sub(r'\s+', '', everything)):
            continue
        for side in ('L', 'R'):
            if side in dotted and not any(text_on(line, side) for line in below):
                blank.append((side, row))
    return blank


def signature_title_has_dots(page_text):
    """หน้าลงนามมีเส้นประ/จุดไข่ปลาใต้ชื่อเรื่อง — บรรทัดเส้นประก่อนบรรทัดวันที่สอบหรือหัวข้อคณะกรรมการ (อัปเดต 1.11.1)

    ช่องลงนามอยู่ใต้บรรทัดวันที่สอบ (อังกฤษ "on ...") และหัวข้อคณะกรรมการ (ไทย) เสมอ เส้นประที่อยู่เหนือขึ้นไปจึงเป็นเศษ template
    ที่ลืมลบ · หาขอบล่างไม่เจอ (ไม่มีทั้งสองอย่าง) = ไม่ฟันธง คืน False
    """
    lines = [soft(line) for line in (page_text or "").splitlines()]
    bottom = next((i for i, line in enumerate(lines)
                   if _EXAM_DATE_LINE.match(line)
                   or (_DEGREE_SEARCH_STOP.match(line) and not _DOT_LEADER_LINE.match(line))), None)
    if bottom is None:
        return False
    return any(_DOT_LEADER_LINE.match(line) or re.search(r'[…]{3,}|\.{6,}\s*$', line) for line in lines[:bottom])


def _report_signature_title_dots(rep, pages, sig_pages, page_ref):
    """ใต้ชื่อเรื่องบนหน้าลงนามต้องไม่มีเส้นประ/จุดไข่ปลา — ข้อเดียวต่อหน้าลงนาม แบบ _report_abstract_title_dots

    เล่มจริง (25 พ.ย. 2569 เจ้าของ "เส้นประที่น่าจะลืมลบ"): "......" ใต้ชื่อเรื่องทั้งหน้า ก และ ข · สีแดง (เจ้าของยืนยัน "แดง")
    """
    for idx in sig_pages[:2]:
        if idx < len(pages) and signature_title_has_dots(pages[idx]):
            rep.add(SIG_TITLE_DOTS_ZONE, "front_matter",
                    f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                    "ชื่อเรื่องบนหน้าลงนามมีเส้นประหรือจุดไข่ปลา (.....) ต่อท้าย",
                    "ใต้ชื่อเรื่องต้องไม่มีเส้นประหรือจุดไข่ปลา",
                    "ลบเส้นประหรือจุดไข่ปลาที่อยู่ใต้ชื่อเรื่องออก", "FRONT.APPROVAL_TITLE_DOTS")


def _report_signature_dot_overflow(rep, pdf_path, sig_pages, page_ref):
    """เส้นประลงนามล้นเกินหนึ่งบรรทัด — ข้อเดียวต่อหน้าลงนาม บอกจำนวนช่อง (สีแดง อัปเดต 1.11 เจ้าของ 25 พ.ย. 2569)"""
    if not sig_pages:
        return
    counts = {}
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if 0 <= idx < len(_pl.pages):
                    counts[idx] = signature_dot_overflow(_pl.pages[idx])
    except Exception:
        return
    for idx in sig_pages[:2]:
        if counts.get(idx):
            rep.add(SIG_DOTS_ZONE, "front_matter",
                    f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                    f"เส้นประสำหรับลงนามยาวเกินหนึ่งบรรทัด (ล้นขึ้นบรรทัดใหม่) {counts[idx]} ช่อง",
                    "เส้นประของแต่ละช่องต้องอยู่ในบรรทัดเดียว",
                    "ลดความยาวเส้นประให้อยู่ในบรรทัดเดียว", "PAGE.SIGNATURE_DOTS")


def signature_blank_line_text(blank):
    """ข้อความ "พบ" ของข้อเส้นลงนามเปล่า เช่น "มีเส้นลงนามที่ไม่มีชื่อ 3 เส้น (คอลัมน์ซ้าย แถวที่ 2, 3, 5)" (อัปเดต 1.27)"""
    parts = []
    for side, label in (('L', 'คอลัมน์ซ้าย'), ('R', 'คอลัมน์ขวา')):
        rows = [str(row) for s, row in blank if s == side]
        if rows:
            parts.append(f"{label} แถวที่ {', '.join(rows)}")
    return f"มีเส้นลงนามที่ไม่มีชื่อ {len(blank)} เส้น ({' และ '.join(parts)})"



# ---------- คุณวุฒิใต้ชื่ออาจารย์ขาดวงเล็บ (อัปเดต 2.11 เจ้าของ 30 ธ.ค. 2569 "คุณวุฒิอาจารย์ที่ขาดวงเล็บ ส้ม") ----------
# เดิมตรวจแค่ว่ามีบรรทัดคุณวุฒิทุกคน "ค.ด. (สาขาวิชา" ไม่มี ")" จึงผ่านเงียบ (BUG-005) · นับเฉพาะวงเล็บที่ไม่ครบคู่ (จำนวน "(" ไม่เท่า ")")
# คุณวุฒิที่ไม่มีวงเล็บเลย ("M.D., Ph.D.") ไม่แจ้ง · คุณวุฒิต่อบรรทัด/หลายใบ/วงเล็บซ้อน นับรวมทั้งช่อง (qual_full)
# ข้อความถมขาวและข้อความตัวอย่างของ template ไม่ใช่คุณวุฒิของใคร (_signature_grid ตัดทิ้ง / _sig_qual_text)
_QUAL_OPEN, _QUAL_CLOSE = "(\uff08", ")\uff09"
_QUAL_BREAK = re.compile('[,;]')


def qualification_bracket_points(qual):
    """วงเล็บที่ขาดในคุณวุฒิ — [(วงเล็บ, คำที่อ้าง)] · ครบคู่หรือไม่มีวงเล็บ = []

    ขาด ")" = คำสุดท้ายหลัง "(" ที่ไม่มีคู่ (ถึงจุลภาค/อัฒภาคถัดไป — วงเล็บซ้อนข้างในนับเป็นคำ "(Cell)")
    ขาด "(" = คำแรกที่ไม่ใช่ตัวย่อปริญญา (มีจุด) ก่อน ")" ที่ไม่มีคู่ (นับจากจุลภาค/อัฒภาคก่อนหน้า)
    """
    text = soft(qual)
    opens = sum(text.count(c) for c in _QUAL_OPEN)
    closes = sum(text.count(c) for c in _QUAL_CLOSE)
    if opens == closes:
        return []
    stack, orphans = [], []
    for i, ch in enumerate(text):
        if ch in _QUAL_OPEN:
            stack.append(i)
        elif ch in _QUAL_CLOSE:
            if stack:
                stack.pop()
            else:
                orphans.append(i)
    points = []
    if opens > closes:
        for at in stack[-(opens - closes):]:
            words = _QUAL_BREAK.split(text[at + 1:])[0].split()
            word = words[-1] if words else ""
            if not any(c in word for c in _QUAL_CLOSE):
                word = word.lstrip(_QUAL_OPEN)
            points.append((")", word))
    else:
        for at in orphans[:closes - opens]:
            words = _QUAL_BREAK.split(text[:at])[-1].split()
            subject = [w for w in words if '.' not in w] or words
            points.append(("(", subject[0].strip(_QUAL_OPEN + _QUAL_CLOSE) if subject else ""))
    return points


def signature_qualification_brackets(pdf_page, student_names=()):
    """[(ชื่อ, คุณวุฒิที่พิมพ์, [(วงเล็บ, คำ)])] ของคนบนหน้าลงนามที่คุณวุฒิขาดวงเล็บ เรียงตามตำแหน่งบนหน้า (อัปเดต 2.11)

    บรรทัดเดียวกันที่ฝั่งหนึ่งขาด ")" อีกคอลัมน์เกิน ")" (หรือกลับกัน) = ตัวดึงข้อความย้ายวงเล็บข้ามคอลัมน์ ตัดสินไม่ได้ ไม่แจ้ง ·
    ดูข้อความอีกคอลัมน์ทั้งบรรทัด ไม่ใช่แค่คุณวุฒิของอีกคน — เล่มจริง: คำแรกของคุณวุฒิ "Ph.D.(Public…" เริ่มชิดเส้นแบ่งคอลัมน์
    จึงตกไปอยู่ในช่องนักศึกษา ("Candidate Ph.D.(Public…") ช่องขวาเหลือ "…Administration)"
    """
    lines = _signature_grid(pdf_page, student_names)[6]
    balance = lambda text: (sum(soft(text).count(c) for c in _QUAL_OPEN)
                            - sum(soft(text).count(c) for c in _QUAL_CLOSE))
    found = []
    for _row, _side, name, qual, beside in lines:
        own, other = balance(qual), balance(beside)
        if not own or (other and (own > 0) != (other > 0)):
            continue
        points = qualification_bracket_points(qual)
        if points and all(word for _label, word in points):
            found.append((name, soft(qual), points))
    return found


def signature_qualification_brackets_text(people):
    """ที่พบ ของข้อคุณวุฒิขาดวงเล็บ — ทุกคนบนหน้าเดียวกันในข้อเดียว"""
    return (f"คุณวุฒิใต้ชื่ออาจารย์ขาดวงเล็บ {len(people)} ท่าน: "
            + " · ".join(f'"{name}" เขียนว่า "{qual}"' for name, qual, _points in people))


QUALIFICATION_BRACKETS_EXPECTED = 'คุณวุฒิต้องเปิดและปิดวงเล็บให้ครบ เช่น "ปร.ด. (การจัดการ)"'


def _report_signature_qualification_brackets(rep, pdf_path, sig_pages, page_ref, student_names=()):
    """ส้ม FRONT.COMMITTEE ข้อเดียวต่อหน้าลงนาม รวมทุกคนบนหน้านั้น (อัปเดต 2.11) · ดู signature_qualification_brackets"""
    if not sig_pages:
        return
    found = {}
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if 0 <= idx < len(_pl.pages):
                    found[idx] = signature_qualification_brackets(_pl.pages[idx], student_names)
    except Exception:
        return
    for idx in sig_pages[:2]:
        people = found.get(idx)
        if not people:
            continue
        rep.add("ORANGE", "front_matter",
                f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                signature_qualification_brackets_text(people),
                QUALIFICATION_BRACKETS_EXPECTED,
                "\n".join(f'"{name}": {step}' for name, _qual, points in people
                          for step in degree_brackets_fix(points)),
                "FRONT.COMMITTEE")


def _report_signature_blank_lines(rep, pdf_path, sig_pages, page_ref):
    """เส้นลงนามที่ไม่มีชื่อ — แดง ข้อเดียวต่อหน้าลงนาม (อัปเดต 1.27 เจ้าของ 11 ธ.ค. 2569 "Red") · ดู signature_blank_lines"""
    if not sig_pages:
        return
    found = {}
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if 0 <= idx < len(_pl.pages):
                    found[idx] = signature_blank_lines(_pl.pages[idx])
    except Exception:
        return
    for idx in sig_pages[:2]:
        if found.get(idx):
            rep.add("RED", "front_matter",
                    f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                    signature_blank_line_text(found[idx]),
                    "ต้องมีเส้นลงนามเท่าจำนวนผู้ลงนามที่ได้รับอนุมัติ",
                    "ลบเส้นลงนามที่ไม่มีชื่อออก", "FRONT.SIGNATURE_BLANK_LINE")


# ช่องถัดไปในคอลัมน์เดียวกันห่างจากบรรทัดก่อนหน้าเกินนี้ (บรรทัดในช่องเดียวกันห่าง ~14 pt ช่องถัดไปห่าง 40 pt ขึ้นไป) — อัปเดต 2.3
_SIG_BOX_GAP = 36


def _sig_word_side(w, mid):
    x0 = float(w['x0'])
    x1 = float(w.get('x1', x0 + 5 * len(w.get('text', ''))))
    return 'R' if (x0 + x1) / 2 >= mid else 'L'


def signature_box_role(text, page_position):
    """ชื่อช่องลงนามจากป้ายในช่อง (อัปเดต 2.3) — ไม่มีป้าย: หน้าลงนาม 1 = อาจารย์ที่ปรึกษา หน้าลงนาม 2 = กรรมการสอบ"""
    t = re.sub(r'\s+', '', text or '')
    if re.search(r'Candidate|ผู้วิจัย|นักศึกษา', t, re.I):
        return "นักศึกษา (Candidate)"
    if re.search(r'Dean|คณบด', t, re.I):
        return "คณบดี"
    if re.search(r'Program(?:me)?(?:Director|Chair)|ประธานหลักสูตร', t, re.I):
        return "ประธานหลักสูตร"
    if re.search(r'Director|อ[ำา]นวยการ', t, re.I):
        return "ผู้อำนวยการ"
    if re.search(r'advisor|ที่ปรึกษา', t, re.I):
        return "อาจารย์ที่ปรึกษา"
    if re.search(r'Chair|Member|กรรมการ', t, re.I):
        return "กรรมการสอบ"
    return "อาจารย์ที่ปรึกษา" if page_position == 1 else "กรรมการสอบ"


def signature_boxes_without_dots(pdf_page):
    """[(ฝั่ง 'L'/'R', ข้อความในช่อง, มีรูปภาพแทนเส้นประไหม)] ของช่องลงนามที่ไม่มีเส้นประเหนือชื่อ (อัปเดต 2.3 เจ้าของ "แดง")

    เล่มจริง: ช่อง Candidate ทางซ้ายไม่มีเส้นประ มีรูปลายมือชื่อวางแทน ทั้งหน้าลงนาม 1 และ 2 · ช่องอื่นมีเส้นประครบ
    - ช่อง = กลุ่มบรรทัดข้อความในคอลัมน์เดียวกัน (ห่างกันไม่เกิน _SIG_BOX_GAP) ใต้เส้นประลงนามเส้นแรกของหน้า
    - ช่องที่บรรทัดก่อนหน้าในคอลัมน์เดียวกันเป็นเส้นประ = มีเส้นประ · เส้นประที่ล้น/ตัดบรรทัด (1.8.3/1.11) และเส้นประที่ฟอนต์ถอด
      เป็นรหัส glyph (_sig_is_dotted) นับเป็นเส้นประ · เส้นประคร่อมกึ่งกลางหน้า (ใต้ชื่อเรื่อง 1.11.1) ไม่ใช่จุดเริ่มของช่อง
    - คอลัมน์ที่อ่านเส้นประไม่ได้เลยสักเส้น = ไม่ฟันธง (อาจเป็นฟอนต์ที่ถอดไม่ได้) · เลขหน้าไม่ใช่ช่อง · ข้อความในแถบท้ายกระดาษ
      (_FOOTER_BAND ของข้อท้ายกระดาษ 1.11 — เล่มจริงมีข้อความประทับท้ายกระดาษ "…15…79…" ทุกหน้า) ไม่ใช่ช่อง
    - รูปภาพในคอลัมน์เดียวกันที่ขอบล่างอยู่เหนือบรรทัดแรกของช่องไม่เกิน 45 pt = ลายมือชื่อแทนเส้นประ
    หน้าลงนามที่เป็นภาพสแกนทั้งหน้าไม่ถึงตรงนี้ (run_check ตัดออกจาก sig_pages แล้ว มีข้อของตัวเอง)
    """
    lines, sides = _sig_dot_layout(pdf_page)
    if not lines:
        return []
    mid = lines[0]['mid']

    def own_dots(line):
        found = set()
        for w in line['words']:
            x0 = float(w['x0'])
            x1 = float(w.get('x1', x0 + 5 * len(w.get('text', ''))))
            if _sig_is_dotted(w['text']) and not x0 < mid - 10 < mid + 10 < x1:
                found.add(_sig_word_side(w, mid))
        return found

    dotted = [own_dots(line) & side for line, side in zip(lines, sides)]
    first = next((i for i, d in enumerate(dotted) if d), None)
    if first is None:
        return []
    zone_top = lines[first]['top'] - 10
    footer_top = float(getattr(pdf_page, 'height', 842) or 842) - _FOOTER_BAND
    images = list(getattr(pdf_page, 'images', None) or [])
    found = []
    for side in ('L', 'R'):
        if not any(side in d for d in dotted):
            continue
        blocks, block, prev_top, after_dots = [], [], None, False
        for i, line in enumerate(lines):
            if line['top'] < zone_top or line['top'] >= footer_top:
                continue
            if side in dotted[i] or side in sides[i]:
                if block:
                    blocks.append((block, after_dots))
                block, after_dots, prev_top = [], True, line['top']
                continue
            text = ' '.join(w['text'] for w in line['words']
                            if _sig_word_side(w, mid) == side and not _sig_is_dotted(w['text'])).strip()
            if not text or _PAGE_LABEL_LINE.fullmatch(soft(text).strip('()')):
                continue
            if prev_top is not None and line['top'] - prev_top > _SIG_BOX_GAP:
                if block:
                    blocks.append((block, after_dots))
                    block = []
                after_dots = False
            block.append((line['top'], text))
            prev_top = line['top']
        if block:
            blocks.append((block, after_dots))
        left, right = (0.0, mid) if side == 'L' else (mid, float('inf'))
        for block, has_dots in blocks:
            if has_dots:
                continue
            top = block[0][0]
            image = any(float(im.get('x1', 0)) > left and float(im.get('x0', 0)) < right
                        and top - 45 <= float(im.get('bottom', -1e9)) <= top + 6 for im in images)
            found.append((side, ' '.join(text for _top, text in block), image))
    return found


def signature_no_dots_boxes_text(boxes, page_position):
    """ชื่อช่องในตำแหน่ง เช่น "ช่องนักศึกษา (Candidate) และช่องคณบดี" (อัปเดต 2.3) — ชื่อซ้ำรวมเป็นชื่อเดียว"""
    names = []
    for _side, text, _image in boxes:
        name = "ช่อง" + signature_box_role(text, page_position)
        if name not in names:
            names.append(name)
    return " และ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _report_signature_no_dots(rep, pdf_path, sig_pages, page_ref):
    """ช่องลงนามที่ไม่มีเส้นประเหนือชื่อ — แดง ข้อเดียวต่อหน้าลงนาม รวมทุกช่องของหน้า (อัปเดต 2.3) · ดู signature_boxes_without_dots"""
    if not sig_pages:
        return
    found = {}
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if 0 <= idx < len(_pl.pages):
                    found[idx] = signature_boxes_without_dots(_pl.pages[idx])
    except Exception:
        return
    for idx in sig_pages[:2]:
        boxes = found.get(idx)
        if not boxes:
            continue
        position = signature_page_position(sig_pages, idx)
        where = f"{position} ({page_ref(idx)}) " + signature_no_dots_boxes_text(boxes, sig_pages.index(idx) + 1)
        if any(image for _side, _text, image in boxes):
            rep.add(SIG_NO_DOTS_ZONE, "front_matter", where,
                    "ไม่มีเส้นประเหนือชื่อ พบลายมือชื่อแทน",
                    "ต้องเป็นเส้นประตาม template และไม่ต้องลงลายมือชื่อ",
                    "ลบลายมือชื่อออก แล้วใส่เส้นประเหนือชื่อตาม template", "FRONT.SIGNATURE_NO_DOTS")
        else:
            rep.add(SIG_NO_DOTS_ZONE, "front_matter", where,
                    "ไม่มีเส้นประเหนือชื่อ",
                    "ต้องมีเส้นประเหนือชื่อตาม template",
                    "ใส่เส้นประเหนือชื่อตาม template", "FRONT.SIGNATURE_NO_DOTS")


# หัวคอลัมน์ของสารบัญตาราง/รูปภาพ (ไทย/อังกฤษ) — หน้าต่อที่มีแค่คำพวกนี้กับเลขหน้า = ไม่มีรายการ (อัปเดต 1.11)
_LIST_COLUMN_HEADS = frozenset(norm(w) for w in (
    "ตาราง", "รูปภาพ", "ภาพ", "รูป", "แผนภาพ", "Table", "Tables", "Figure", "Figures"))
_LIST_PAGE_HEADS = frozenset(norm(w) for w in ("หน้า", "Page", "Pages"))


def list_header_only_page(page_text):
    """หัวคอลัมน์ตามที่พิมพ์ ("ตาราง/หน้า") ถ้าหน้านี้มีแต่หัวคอลัมน์ของสารบัญตาราง/รูปภาพกับเลขหน้า ไม่มีรายการเลย · '' ถ้าไม่ใช่

    เล่มจริง (25 พ.ย. 2569) หน้า ฌ มีแค่ "ตาราง หน้า" ต่อจากหน้าสารบัญตารางที่รายการหมดแล้ว ต้องมีทั้งหัวคอลัมน์รายการ
    (ตาราง/รูปภาพ/Table/Figure) และหัวคอลัมน์เลขหน้า (หน้า/Page) และไม่มีคำอื่นเลยนอกจากเลขหน้าของหน้านั้น
    """
    words = (page_text or "").split()
    label = _extract_page_label(page_text or "")
    if label:
        keys = [norm(w) for w in words]
        if norm(label) in keys:
            del words[keys.index(norm(label))]
    heads = [w for w in words if norm(w) in _LIST_COLUMN_HEADS]
    page_heads = [w for w in words if norm(w) in _LIST_PAGE_HEADS]
    if heads and page_heads and len(heads) + len(page_heads) == len(words):
        return "/".join(words)
    return ""


def _report_list_header_only(rep, pages, front_limit, skip, page_ref):
    """หน้าสารบัญตาราง/รูปภาพที่มีแต่หัวคอลัมน์ — สีแดง ข้อละหน้า วิธีแก้ "ลบหน้านี้ออก" (อัปเดต 1.11 เจ้าของ 25 พ.ย. 2569)

    ดูเฉพาะส่วนนำ (front_limit แผ่นแรก) · ข้ามหน้าว่างจริง/หน้าภาพ (skip) ไม่ให้ซ้อนกับ PAGE.EMPTY/PAGE.BLANK
    """
    for idx in range(min(front_limit, len(pages))):
        if idx in skip:
            continue
        heads = list_header_only_page(pages[idx])
        if heads:
            rep.add(LIST_HEADER_ONLY_ZONE, "front_matter", page_ref(idx),
                    f'หน้านี้มีแต่หัวคอลัมน์ "{heads}" ไม่มีรายการ',
                    "หน้าสารบัญตาราง/รูปภาพต้องมีรายการ", "ลบหน้านี้ออก", "FRONT.LIST_HEADER_ONLY")


# แถบท้ายกระดาษ = ใต้พื้นที่พิมพ์ (ขอบล่าง template 1 นิ้ว = 72 pt เผื่อบรรทัดสุดท้ายของเนื้อหา 4 pt) — อัปเดต 1.11
# เล่มจริง (25 พ.ย. 2569) ป้าย "## RESTRICTED ##" ที่ Office ใส่ให้เองอยู่ที่ 23 pt จากขอบล่าง · บรรทัดสุดท้ายของเนื้อหาจบที่ 72 pt
_FOOTER_BAND = 68.0
_FOOTER_MIN_PAGES = 3
# เลขหน้าล้วน (ท้ายกระดาษของบางเล่ม) ไม่ใช่ข้อความ — เลขต่างกันทุกหน้าอยู่แล้ว ตัดทิ้งก่อนกันพลาด
_FOOTER_PAGE_NUMBER = re.compile(r'[\s\-–—()]*(?:\d+|[ivxlcdm]+|[ก-ฮ]{1,2})[\s\-–—()]*', re.I)


def footer_lines(words, height):
    """ข้อความแต่ละบรรทัดในแถบท้ายกระดาษ (ไม่รวมบรรทัดที่เป็นเลขหน้าล้วน และบรรทัดที่ไม่มีตัวอักษร/ตัวเลขเลย)

    เครื่องหมายเดี่ยว ๆ ไม่ใช่ข้อความ — เล่มจริงใน regress (25 พ.ย. 2569) มีจุด "·" ขนาด 9 pt ในท้ายกระดาษ 123 หน้า
    (น่าจะเป็นย่อหน้าว่างใน footer ของ Word) ไม่ใช่ป้ายแบบ "## RESTRICTED ##" ที่เจ้าของสั่ง
    """
    band = [w for w in words or [] if float(w['top']) >= float(height or 0) - _FOOTER_BAND]
    rows = []
    for w in sorted(band, key=lambda w: (float(w['top']), float(w['x0']))):
        if rows and abs(rows[-1][0] - float(w['top'])) <= 3:
            rows[-1][1].append(w)
        else:
            rows.append([float(w['top']), [w]])
    out = []
    for _top, ws in rows:
        text = soft(" ".join(w['text'] for w in sorted(ws, key=lambda w: float(w['x0']))))
        if re.search(r'[A-Za-zก-๙0-9]', text) and not _FOOTER_PAGE_NUMBER.fullmatch(text):
            out.append(text)
    return out


def repeated_footer_texts(footers):
    """[(ข้อความ, [ดัชนีหน้า])] ของข้อความท้ายกระดาษที่ซ้ำกันตั้งแต่ _FOOTER_MIN_PAGES หน้า เรียงตามหน้าแรกที่พบ"""
    seen = {}
    for idx, lines in enumerate(footers):
        for text in dict.fromkeys(lines):
            seen.setdefault(text, []).append(idx)
    found = [(text, idxs) for text, idxs in seen.items() if len(idxs) >= _FOOTER_MIN_PAGES]
    return sorted(found, key=lambda item: item[1][0])


def _report_footer_text(rep, footers):
    """ข้อความเดียวกันซ้ำในท้ายกระดาษตั้งแต่ 3 หน้า — สีส้ม (อัปเดต 1.11 เจ้าของ 25 พ.ย. 2569)

    ข้อเดียวต่อข้อความ (ปกติมีข้อความเดียว จึงเป็นข้อเดียวทั้งเล่ม) บอกจำนวนหน้าและช่วงแผ่นของไฟล์ PDF
    (แผ่นที่ ไม่ใช่เลขหน้าที่พิมพ์ — ภาคผนวกบางเล่มไม่มีเลขหน้า) · เชิงอรรถ/ข้อความเนื้อหาใกล้ขอบล่างไม่ซ้ำ จึงไม่เข้าข้อนี้
    """
    for text, idxs in repeated_footer_texts(footers):
        rep.add(FOOTER_TEXT_ZONE, "-", "ท้ายกระดาษ",
                f'ท้ายกระดาษมีข้อความ "{text}" {len(idxs)} หน้า (แผ่นที่ {idxs[0] + 1} ถึง {idxs[-1] + 1} ของไฟล์ PDF)',
                "ท้ายกระดาษต้องไม่มีข้อความ",
                "ลบข้อความท้ายกระดาษออก (ถ้าเป็นป้ายระดับความลับของ Office ให้ปิดป้ายหรือเปลี่ยนเป็นไม่มีป้ายก่อนบันทึก PDF)",
                "PAGE.FOOTER_TEXT")


# สัดส่วนอักษรที่อ่านไม่ได้ (\ufffd จาก _readable_cid_glyphs) ที่ถือว่า "อ่านหน้านี้ไม่ออก" — อัปเดต 1.12.1
_UNREADABLE_PAGE_SHARE = 0.3
_UNREADABLE_PAGE_MIN = 10


def page_text_unreadable(text):
    """หน้านี้อ่านข้อความไม่ออก — อักษรที่ไฟล์ไม่บอกว่าเป็นตัวอะไรตั้งแต่ 30% ของอักษรทั้งหน้า (ไม่นับช่องว่าง)"""
    letters = re.sub(r'\s', '', text or '')
    return (len(letters) >= _UNREADABLE_PAGE_MIN
            and letters.count(_UNREADABLE_GLYPH) >= _UNREADABLE_PAGE_SHARE * len(letters))


# หน้าที่ข้อความถูกแปลงเป็นเส้นวาด (outline) ไม่ใช่ตัวอักษร — อัปเดต 1.12.2
_DRAWN_TEXT_MIN_CURVES = 300
_DRAWN_TEXT_CURVES_PER_CHAR = 10


def drawn_text_page(n_chars, n_curves):
    """หน้าที่ข้อความเป็นเส้นวาด: เส้นโค้งตั้งแต่ 300 เส้น และมากกว่าตัวอักษรบนหน้าเกิน 10 เท่า

    เล่มจริง (IS อังกฤษ 25 พ.ย. 2569) บทคัดย่อไทยหน้า vi มีเส้นโค้ง 3,499 เส้นกับตัวอักษรจริง 32 ตัว (เลขหน้า "Ph.D.")
    หน้าแผนภาพ/ตารางทั่วไปมีตัวอักษรกำกับมากกว่า เส้นโค้งไม่ถึงสิบเท่าของตัวอักษร
    """
    return n_curves >= _DRAWN_TEXT_MIN_CURVES and n_chars * _DRAWN_TEXT_CURVES_PER_CHAR < n_curves


def drawn_abstract_page(toc_entries, page_labels, drawn_pages, abs_en_idx, front_marks, kind="abstract_th"):
    """แผ่นบทคัดย่อที่ข้อความเป็นเส้นวาด — None ถ้าไม่มี

    1) สารบัญมีรายการบทคัดย่อ (kind) ชี้ไปที่แผ่นเส้นวาด (หรือแผ่นถัดไปหนึ่งแผ่น)
    2) ไม่งั้น แผ่นเส้นวาดแผ่นแรกต่อจากบทคัดย่ออังกฤษ ก่อนถึงส่วนถัดไปของส่วนนำ
    """
    if not drawn_pages:
        return None
    by_label = {}
    for idx, label in sorted(page_labels.items()):
        by_label.setdefault(str(label).lower(), idx)
    for entry in toc_entries:
        if entry.get("kind") != kind or not entry.get("page_label"):
            continue
        idx = by_label.get(str(entry["page_label"]).lower())
        if idx is not None:
            for cand in (idx, idx + 1):
                if cand in drawn_pages:
                    return cand
    if abs_en_idx is not None:
        later = [b for b in front_marks if b > abs_en_idx]
        stop = min(later) if later else abs_en_idx + 4
        for cand in range(abs_en_idx + 1, min(stop, abs_en_idx + 4)):
            if cand in drawn_pages:
                return cand
    return None


def page_is_picture_only(idx, pages, picture_pages):
    """แผ่นที่เป็นรูปภาพ/สแกน และชั้นข้อความมีแค่เลขหน้า (เกณฑ์เดียวกับ PAGE.BLANK "มีเฉพาะเลขหน้ากับรูปภาพ") — อัปเดต 1.13"""
    return idx in picture_pages and _is_blank_page_text(pages[idx])


def _toc_target_page(toc_lines, toc_idx, terms, printed, pages, picture_pages=()):
    """แผ่นที่สารบัญอ้างถึง (บรรทัดแรกที่มีคำใน terms ลงท้ายด้วยเลขหน้า) ถ้าแผ่นนั้นมีอยู่และอ่านข้อความไม่ออก · ไม่ใช่ = None

    อ่านไม่ออก = ฟอนต์เข้ารหัสผิดปกติ (page_text_unreadable · 1.12.1) หรือเป็นรูปภาพทั้งหน้าที่มีแต่เลขหน้า
    (page_is_picture_only · อัปเดต 1.13 เจ้าของ 26 พ.ย. 2569 "เล่มนี้มีภาคผนวกนะหน้า 149 ตรวจสอบด้วย")
    """
    for page_idx, line in toc_lines:
        if page_idx != toc_idx or not any(w in norm(line) for w in terms):
            continue
        m = re.search(r'(\d+)\s*$', line.strip())
        if not m:
            return None
        target = next((i for i, v in sorted(printed.items()) if v == int(m.group(1))), None)
        if target is None or target >= len(pages):
            return None
        # หัวข้ออาจขึ้นหน้าถัดจากที่สารบัญบอกหนึ่งหน้า (เลขหน้าในสารบัญคลาด) — ดูสองแผ่น
        for idx in (target, target + 1):
            if idx < len(pages) and (page_text_unreadable(pages[idx])
                                     or page_is_picture_only(idx, pages, picture_pages)):
                return idx
        return None
    return None


def front_span_location(name, ref):
    """ตำแหน่งของข้อ "กินพื้นที่เกิน" ของส่วนนำ — check_i18n ตรวจคำแปลของรูปนี้โดยตรง (เล่มทดสอบไม่เข้าเงื่อนไข)"""
    return f"{name} (เริ่ม{ref})"


def page_span_text(first_ref, last_ref):
    """ช่วงหน้าจากตำแหน่งแบบ page_ref สองตำแหน่ง — "หน้า iii - iv" เมื่อพิมพ์เลขทั้งสองหน้า (อัปเดต 1.18)

    หน้าใดไม่พิมพ์เลข ยกตำแหน่งเต็มทั้งสอง ("หน้า iii ถึง หน้าไม่ระบุเลข (แผ่นที่ 6 ของไฟล์)") แบบเดียวกับข้อหน้าว่าง
    """
    if first_ref == last_ref:
        return first_ref
    if all(ref.startswith("หน้า ") for ref in (first_ref, last_ref)):
        return f"{first_ref} - {last_ref[len('หน้า '):]}"
    return f"{first_ref} ถึง {last_ref}"


def _report_signature_page_count(rep, sig_pages, scanned, label_style=None):
    """หน้าลงนามต้องมี 2 หน้าต่อจากหน้าปก — แผ่นสแกนที่อ่านไม่ได้แจ้งเป็นข้อเดียวว่าอ่านไม่ได้"""
    # เจ้าหน้าที่ทัก (19 ต.ค. 2569) เล่มที่ข้ามจากปกไปกิตติกรรมประกาศเลยได้ "พบหน้าลงนาม 0 หน้า /
    # ต้องมี 2 หน้า (Advisory + Examination)" ซึ่งอ่านไม่รู้เรื่อง — บอกตรง ๆ ว่าไม่พบ และต้องมีอะไรตรงไหน
    sig_labels = {"thai": "ก - ข", "roman": "i - ii"}.get(label_style, "i - ii หรือ ก - ข")
    if scanned:
        # ส้ม ไม่ใช่แดง (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569 "มีหน้าลงนาม แต่เป็นไฟล์สแกน สีส้ม") — กดไม่ผ่าน =
        # จุดที่ต้องแก้ ใช้บรรทัดที่ควรเป็นเดิม (fail_text)
        sheets = " และ ".join(str(i + 1) for i in scanned)
        attach = f"กรุณาแนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม (หน้า {sig_labels}) แทนหน้าที่สแกน"
        rep.add(SCANNED_SIGNATURE_ZONE, "front_matter", "หน้าลงนาม",
                f"อ่านหน้าลงนามไม่ได้ เนื่องจากเป็นไฟล์สแกน (แผ่นที่ {sheets} ของไฟล์)", attach,
                "แทนหน้าที่สแกนด้วยหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม", "FRONT.APPROVAL_SCANNED",
                fail_text=attach)
        return
    if len(sig_pages) != 2:
        rep.add(FRONT_FAILURE_ZONE, "front_matter", "หน้าลงนาม",
                "ไม่พบหน้าลงนามในเล่ม" if not sig_pages else f"พบหน้าลงนาม {len(sig_pages)} หน้า",
                f"ต้องมีหน้าลงนาม 2 หน้า (หน้า {sig_labels}) ต่อจากหน้าปก "
                "คือ หน้าคณะกรรมการที่ปรึกษา และหน้าคณะกรรมการสอบ",
                "เพิ่มหน้าลงนามทั้ง 2 หน้าต่อจากหน้าปกตาม template" if not sig_pages else "ตรวจด้วยตา",
                "FRONT.APPROVAL")


def _report_signature_page_labels(rep, sig_pages, pages, page_ref, zone=None, label_style=None):
    """หน้าลงนามหน้าแรกต้องเป็นหน้า i (ไทย: ก) หน้าที่สองต้องเป็น ii (ไทย: ข)

    เลขหน้าสองหน้านี้ไม่ใช่แค่การเรียงเลข — เป็นตัวบอกว่าหน้าไหนเป็นของคณะกรรมการ
    ที่ปรึกษา หน้าไหนเป็นของคณะกรรมการสอบ (ดู signature_page_kind) ซึ่งกำหนดว่า
    หน้านั้นจะถูกเทียบกับ บฑ.1 หรือ บฑ.2 ถ้าเลขหน้าผิด การตรวจทั้งหน้าเพี้ยนตาม

    **สีส้ม ไม่ใช่แดง** ตามที่เจ้าหน้าที่กำหนด ส.ค. 2569: เลขหน้าลงนามที่ผิดจะพ่วงไป
    ทำให้เลขหน้าส่วนนำหน้าอื่นผิดตามไปด้วย (เล่มจริงพิมพ์ "ค" ทั้งสองหน้า กฎ
    "เลขหน้าไม่ต่อเนื่อง" จึงฟ้องซ้ำอีกข้อจากต้นเหตุเดียวกัน) ถ้าฟ้องแดงทั้งคู่
    เจ้าหน้าที่จะเห็นสองข้อจากความผิดเดียว จึงให้ข้อนี้เป็นส้มแล้วบอกผลพ่วงไว้ด้วย

    ตรวจทั้งหน้า ไม่ใช่แค่บรรทัดแรก/ท้าย — เลขหน้าของหน้าลงนามอาจไม่ได้อยู่บรรทัดแรก
    เสมอ (เช่น มีหัวเรื่อง "วิทยานิพนธ์" นำหน้า) เทียบเฉพาะบรรทัดที่เป็นเลขหน้าล้วน
    จึงไม่ชนกับข้อความในเนื้อหน้า

    คืนดัชนีหน้าที่ฟ้องไป ให้ _check_front_page_numbers ไม่ฟ้องหน้าเดิมซ้ำอีกข้อ

    label_style ("thai" / "roman" จาก _expected_front_label_style) = บอกเลขหน้าเฉพาะภาษาของเล่ม
    เจ้าหน้าที่สั่ง (ก.ย. 2569) "บอกเลขหน้าตามภาษาที่เขียนของแต่ละเล่ม" — เดิมบอกทั้งสองแบบ
    'ต้องเป็นเลขหน้า "ก" (ไทย) หรือ "i" (อังกฤษ)' นักศึกษาเล่มไทยต้องเดาเองว่าใช้ตัวไหน
    ไม่รู้ภาษาเล่ม (ไม่มีข้อมูลอนุมัติ / ไฟล์ eThesis เป็นของคนอื่น) ยังบอกทั้งสองแบบ
    ยังรับเลขหน้าได้ทั้งสองชนิดเหมือนเดิม — เล่มไทยที่พิมพ์ i/ii ถูกกฎชนิดเลขหน้าส่วนนำฟ้องอยู่แล้ว
    หน้าลงนามที่ไม่มีเลขหน้าเป็นสีส้มเหมือนพิมพ์เลขผิด (เจ้าหน้าที่ยืนยัน ก.ย. 2569)
    """
    zone = zone or SIG_LABEL_ZONE
    flagged = []
    for k, idx in enumerate(sig_pages[:2]):
        lab_en, lab_th = SIGNATURE_PAGE_LABELS[k]
        page_lines = [l.strip() for l in pages[idx].split('\n') if l.strip()]
        if any(t.lower() == lab_en or norm(t) == norm(lab_th) for t in page_lines):
            continue
        # ตำแหน่งบอกเลขที่พิมพ์ไว้แล้ว ("หน้าลงนามหน้า 1 (หน้า ค)") ถ้าบรรทัด
        # "สิ่งที่พบ" พูดซ้ำอีกรอบ เจ้าหน้าที่จะเห็นคำเดียวกันสองครั้งในข้อเดียว
        # (เจ้าหน้าที่สั่ง ส.ค. 2569: ตำแหน่งกับสิ่งที่พบต้องไม่พูดเรื่องเดียวกันซ้ำ)
        # ส่วนหน้าที่ไม่มีเลขหน้าเลย ตำแหน่งบอกแค่แผ่นที่ของไฟล์ จึงไม่ซ้ำอยู่แล้ว
        found_lab = _extract_page_label(pages[idx])
        what = ("เลขหน้าของหน้านี้ไม่ถูกต้อง" if found_lab
                else "ไม่พบเลขหน้าบนหน้า")
        if label_style == "thai":
            want = f'ต้องเป็นเลขหน้า "{lab_th}"'
        elif label_style == "roman":
            want = f'ต้องเป็นเลขหน้า "{lab_en}"'
        else:
            want = f'ต้องเป็นเลขหน้า "{lab_th}" (ไทย) หรือ "{lab_en}" (อังกฤษ)'
        rep.add(zone, "front_matter",
                f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                what,
                want,
                "แก้เลขหน้านี้ก่อน แล้วไล่เลขหน้าส่วนนำที่เหลือใหม่ทั้งชุด "
                "เพราะเลขหน้าหน้านี้ผิดทำให้หน้าถัดไปผิดตามไปด้วย",
                "PAGE.SIGNATURE_LABEL")
        flagged.append(idx)
    return flagged


def _is_white_fill(color):
    """สีตัวอักษรเป็นสีขาว (ถมขาว = มองไม่เห็นบนหน้ากระดาษ) หรือไม่"""
    if color is None:
        return False
    values = (color,) if isinstance(color, (int, float)) else tuple(color)
    try:
        nums = [float(v) for v in values]
    except (TypeError, ValueError):
        return False
    if not nums:
        return False
    if len(nums) == 4:                      # CMYK: ขาวคือ 0,0,0,0
        return all(v == 0 for v in nums)
    return all(v >= 0.99 for v in nums)     # gray / RGB: ขาวคือ 1


def sig_visible_placeholders(pdf_page):
    """ข้อความตัวอย่างของ template ที่ยัง "มองเห็นได้" บนหน้าลงนาม (ไม่ได้ถมขาว)

    เล่มจริงถมขาวช่องที่ไม่ได้ใช้ ข้อความจึงยังถูกดึงออกมาได้แม้มองไม่เห็น
    ถ้าเช็คจากข้อความอย่างเดียวจะฟ้องทุกเล่มจนกลายเป็น noise จึงต้องดูสีตัวอักษรด้วย
    """
    try:
        words = pdf_page.extract_words(extra_attrs=["non_stroking_color"])
    except Exception:
        return []
    visible = norm(" ".join(w["text"] for w in words
                            if not _is_white_fill(w.get("non_stroking_color"))))
    return [label for key, label in _SIG_LEFTOVER_PLACEHOLDERS if key and key in visible]


def ack_author_spelling(ack_lines, expected, thai_book):
    """ชื่อผู้เขียนท้ายกิตติกรรมประกาศ → (ตรงในส่วนท้าย, ตรงที่อื่นในกิตติกรรมประกาศ, ชื่อที่พิมพ์ต่างเล็กน้อยในส่วนท้าย)

    ส่วนท้าย = 8 บรรทัดสุดท้าย · ขีดกลางนับเป็นตัวอักษร ขีดทุกแบบเป็นตัวเดียวกัน ขีดท้ายบรรทัดที่ต่อแล้วตรงระบบไม่นับ (อัปเดต 2.4)
    เล่มไทย: สะกดตรงทุกตัวรวมวรรณยุกต์/สระ/ำ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) · ตัวอักษรครบแต่ตัวเล็กบน/ล่างหรือขีดไม่ตรง = ยกที่พิมพ์
    เล่มอังกฤษ: ไม่สนตัวพิมพ์เล็ก-ใหญ่ (อัปเดต 1.25.3 เจ้าของ 3 ธ.ค. 2569 "มันมีชื่อนักศึกษานะ แค่มันเป็นตัวพิมพ์ใหญ่ แต่ก็มี
    ดังนั้นต้องไม่ผิดสิ") · ชื่อที่ต่างแค่ขีด/ตัวสะกดเล็กน้อย (เกณฑ์ typo ของชื่อนักศึกษา) = ยกที่พิมพ์ (อัปเดต 2.4: เดิมขึ้น
    "ไม่พบชื่อผู้เขียน…" ทั้งที่ชื่ออยู่ แค่พิมพ์ "XXX-INKHAM" แทน "XXXIINKHAM")
    """
    def joined(lines):
        return soft(join_line_end_hyphens(fold_dashes("\n".join(lines)), fold_dashes(expected)))
    tail, full = joined(ack_lines[-8:]), joined(ack_lines)
    if thai_book:
        exact = spelled_in(expected, tail, keep_dash=True)
        elsewhere = spelled_in(expected, full, keep_dash=True)
        near = _closest_run(tail, expected) if not exact and norm(expected) in norm(tail) else ""
        return exact, elsewhere, near
    want = fold_dashes(expected).casefold()
    exact, elsewhere = want in tail.casefold(), want in full.casefold()
    near = ""
    if not exact:
        run = _closest_run(tail, expected)
        if run and compare_values(run, expected, 'student_name')['status'] == 'typo':
            near = run
    return exact, elsewhere, near


def ack_author_title(ack_lines, expected):
    """คำนำหน้านามหน้าชื่อผู้เขียนในส่วนท้ายของกิตติกรรมประกาศ (8 บรรทัดสุดท้าย) — '' ถ้าไม่มี (อัปเดต 2.5.2)"""
    return _student_title_in_page("\n".join(line.lstrip("( ") for line in ack_lines[-8:]), expected)


def _closest_run(text, want, min_ratio=0.6):
    """ช่วงข้อความใน text ที่ใกล้เคียงกับ want ที่สุด ('' ถ้าไม่ใกล้พอ)

    ใช้บอกเจ้าหน้าที่ว่า "เล่มเขียนว่าอะไร" แทนการฟ้องลอย ๆ ว่า "ไม่พบ" ซึ่งทำให้
    เข้าใจผิดว่าระบบอ่านไม่เจอ ทั้งที่เห็นข้อความอยู่บนหน้ากระดาษ
    (เล่มจริงพิมพ์ "อาชีวนามัย" ตก อ จาก "อาชีวอนามัย" — เจ้าหน้าที่กวาดตาแล้วนึกว่าตรง)

    เลื่อนหน้าต่างทีละ "ตัวอักษรที่คนมองเห็น" ไม่ใช่ทีละคำ เพราะภาษาไทยไม่เว้นวรรค
    ระหว่างคำ และไม่ใช่ทีละ code point เพราะขอบหน้าต่างจะตัดกลางพยางค์ ได้ข้อความ
    ขึ้นต้นด้วยวรรณยุกต์ลอย ๆ อย่าง "้เป็นส่วนหนึ่งของ..." ซึ่งอ่านไม่ออก
    """
    cells = _graphemes(soft(text))
    n = len(_graphemes(soft(want)))
    if not cells or n < 4:
        return ''
    best, best_ratio = '', min_ratio - 1e-9
    for size in range(max(4, n - 2), n + 3):
        for i in range(0, len(cells) - size + 1):
            run = ''.join(cells[i:i + size])
            ratio = difflib.SequenceMatcher(None, norm(run), norm(want)).ratio()
            if ratio > best_ratio:
                best, best_ratio = run, ratio
    return best


def _zone_lines(page_text, zone):
    """บรรทัดของหน้าที่อยู่ในช่วง zone (soft ของหน้าที่ตัดท้ายแล้ว) — บรรทัดสุดท้ายตัดตามความยาวของ zone"""
    out, used = [], 0
    for line in (page_text or '').splitlines():
        line = soft(line)
        if not line:
            continue
        if used >= len(zone):
            break
        out.append(line[:len(zone) - used].strip())
        used += len(line) + 1
    return [line for line in out if line]


def signature_template_run(page_text, zone, want):
    """ข้อความในช่วง zone ที่ใกล้ประโยค template ที่สุด

    ตัวหาช่วงอิสระ (_closest_run) ต้องได้ช่วงยาวใกล้เคียงประโยคเต็ม เมื่อเล่มตกคำ ช่วงจึงเอื้อมไปกินท้ายบรรทัดก่อนหน้า
    (เล่มจริง 3 พ.ย. 2569 ตก "degree of" แล้วยกท้ายชื่อเรื่องมาเป็น "ILLANCE was submitted ...") — template ขึ้นประโยคนี้
    ที่ต้นบรรทัดต่อจากชื่อเรื่อง จึงลองช่วงที่เริ่มต้นบรรทัดด้วย ถ้าใกล้เท่ากันหรือดีกว่าใช้ช่วงนั้น
    เล่มที่พิมพ์ประโยคต่อท้ายบรรทัดอื่น ช่วงต้นบรรทัดจะได้คะแนนต่ำกว่า จึงยังได้ช่วงอิสระเหมือนเดิม
    """
    free = _closest_run(zone, want, min_ratio=SIGNATURE_TEMPLATE_MIN_RATIO)
    target = norm(want)
    free_ratio = difflib.SequenceMatcher(None, norm(free), target).ratio() if free else -1.0
    lines = _zone_lines(page_text, zone)
    best, best_ratio = '', -1.0
    for start in range(len(lines)):
        for end in range(start + 1, min(len(lines), start + 4) + 1):
            run = ' '.join(lines[start:end])
            ratio = difflib.SequenceMatcher(None, norm(run), target).ratio()
            if ratio > best_ratio:
                best, best_ratio = run, ratio
    if best and best_ratio >= SIGNATURE_TEMPLATE_MIN_RATIO and best_ratio >= free_ratio:
        return best
    return free


def signature_template_zone(page_text, degree):
    """ส่วนของหน้าลงนามที่ต้องเป็น "ข้อความ template" ล้วน — ตัดชื่อปริญญาออกแล้ว

    template ทางการวางหน้าลงนามไว้แบบนี้ (Electronic File template-2026)

        entitled / เรื่อง
        <ชื่อเรื่อง>
        <ชื่อนักศึกษา>
        was submitted to the Faculty of Graduate Studies, Mahidol University
        for the degree of  <Degree (Field of Study)>
        on <วันที่>

    ภาษาไทยก็โครงเดียวกัน "...ตามหลักสูตรปริญญา <ชื่อปริญญา>"

    **ชื่อปริญญาเป็นช่องเติมช่องเดียวที่อยู่กลางประโยค ที่เหลือเป็นข้อความตายตัวทั้งหมด**
    ถ้าไม่ตัดชื่อปริญญาออกก่อน ตัวหาช่วงที่ใกล้เคียงจะคร่อมชื่อปริญญาเข้ามาเป็นส่วนหนึ่ง
    ของประโยค แล้วรายงานยกชื่อปริญญามาอ้างว่าเป็นข้อความ template ทำให้สองประเด็น
    ปนกัน (เจ้าหน้าที่สั่ง ส.ค. 2569: "อ่าน template สิ และแยกชื่อปริญญาออกมา
    นอกนั้นก็เป็นข้อความ template")

    ตัดที่ "จุดเริ่มของชื่อปริญญาตามที่พิมพ์จริงในเล่ม" ไม่ใช่ตามข้อมูลอนุมัติตรง ๆ
    เพราะเล่มอาจสะกดชื่อปริญญาต่างไปเล็กน้อย ซึ่งเป็นคนละข้อฟ้องกัน
    """
    text = soft(page_text or "")
    if not (degree or "").strip():
        return text
    printed = _closest_run(text, degree, min_ratio=0.7)
    if not printed:
        return text
    cut = text.find(printed)
    return text[:cut] if cut > 0 else text


# บรรทัดนี้ใช้เฉพาะหน้าปก ("วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา... / บัณฑิตวิทยาลัย
# มหาวิทยาลัยมหิดล / พ.ศ. ...") และช่องล่างซ้ายของตารางลายเซ็น (คณบดีบัณฑิตวิทยาลัย) — หน้าลงนามเล่มไทย
# ใต้ชื่อหัวข้อมีแค่ ประโยค template -> ปริญญา<ชื่อปริญญา> -> วันที่ (ดู signature_template_zone)
_THAI_COVER_ONLY_LINE = "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"


def signature_page_extra_line(page_text):
    """บรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" ที่โผล่ใต้ชื่อหัวข้อของหน้าลงนามเล่มไทย — คืนบรรทัดตามที่พิมพ์
    หรือ "" ถ้าไม่มี

    เจ้าหน้าที่ (2 ต.ค. 2569) ส่งเล่ม PHIE/M มาว่าทั้งสองหน้าลงนามมีบรรทัดนี้คั่นระหว่างชื่อปริญญากับ
    วันที่ "ซึ่งมันไม่ถูก" template หน้าลงนามเล่มไทยเรียงเป็น ประโยค -> ปริญญา... -> วันที่ เล่มทดสอบไทยจริง
    ก็ไม่มีบรรทัดนี้ ผู้เขียนน่าจะคัดมาจากหน้าปก ซึ่งบรรทัดนี้ถูกต้องตาม template

    ดูเฉพาะส่วนบนของหน้า (ก่อนเส้นประลงนามแรก/หัวข้อคณะกรรมการ ตาม _degree_search_text) เพราะช่องล่างซ้าย
    ของตารางลายเซ็นพิมพ์ "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" ตามกฎอยู่แล้วทุกเล่ม

    ต้องเป็นบรรทัดของตัวมันเอง (หรือแยกสองบรรทัด หรือตามด้วย "วันที่" ในบรรทัดเดียวกัน) ไม่เทียบแค่ว่ามี
    ข้อความนี้อยู่ในบรรทัดไหนก็ได้ เพราะชื่อเรื่องอาจกล่าวถึงบัณฑิตวิทยาลัยกลางประโยค และเทียบด้วย norm
    เพราะข้อความไทยใน PDF เพี้ยนประจำ (หน้าปกของเล่มนี้เองอ่านได้ว่า "บัณฑติ วทิ ยาลัย")
    """
    want = norm(_THAI_COVER_ONLY_LINE)
    date_mark = norm("วันที่")
    lines = [soft(line) for line in _degree_search_text(page_text).splitlines() if soft(line)]
    for i in range(len(lines)):
        for span in (1, 2):
            chunk = soft(" ".join(lines[i:i + span]))
            squashed = norm(chunk)
            if squashed == want or (squashed.startswith(want)
                                    and squashed[len(want):].startswith(date_mark)):
                return chunk
    return ""


def _report_signature_template(rep, spot, page_text, sig_template, sig_degree, thai_book):
    """ข้อความ template ใต้ชื่อหัวข้อของหน้าลงนามหนึ่งหน้า

    ประโยคตายตัวต้องครบ ไม่ใช่แค่ชื่อปริญญาถูก และเล่มไทยต้องไม่มีบรรทัดที่ใช้เฉพาะหน้าปก
    (โค้ดส่วนประโยคย้ายมาจากลูปใน run_check ตรง ๆ ไม่แก้ตรรกะ เพื่อให้เทสต์ได้ทุกกรณี)
    """
    # บรรทัดที่ใช้ได้เฉพาะหน้าปก (ดู signature_page_extra_line) — ตรวจเฉพาะเล่มไทย เพราะ template
    # อังกฤษมี "Faculty of Graduate Studies, Mahidol University" อยู่ในประโยคเองโดยชอบ
    extra_line = signature_page_extra_line(page_text) if thai_book else ""
    # ข้อความที่ถูกต้องมีอันเดียวต่อภาษา (ดู ethesis_rules.py) บอกทั้งเจ้าหน้าที่และนักศึกษาตรง ๆ
    # และลงท้ายด้วยเครื่องหมายคำพูด ข้อความสรุปจึงดึงไปเขียนเป็น "ต้องแก้เป็น ..." ได้
    wanted = f'"{sig_template}"'
    expected_msg = f"ต้องเป็น {wanted}"
    # เล่มอังกฤษขาดแค่ "for the degree of" หน้าชื่อปริญญาที่ถูกต้อง = ส้มข้อเดียว FORM.DEGREE_PREFIX ไม่ใช่แดงข้อนี้
    # (อัปเดต 1.17.3 — กติกาเดียวกับเล่มไทยที่ไม่มีคำว่า "ปริญญา" 1.14)
    printed = ("" if thai_book or spelled_in(sig_template, page_text)
               else english_degree_prefix_missing(page_text, sig_template, sig_degree))
    if printed:
        rep.add_verification("ข้อความ template ใต้ชื่อหัวข้อ", spot, "pending",
                             f'ไม่มีคำว่า "{ENGLISH_DEGREE_PREFIX}" นำหน้า: {printed}')
        _add_degree_prefix(rep, spot, printed, ENGLISH_DEGREE_PREFIX, f"{ENGLISH_DEGREE_PREFIX} {soft(sig_degree)}")
        return
    # ประโยคตายตัวต้องสะกดตรงทุกตัวรวมวรรณยุกต์/สระ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) — ดู spelling_key
    if spelled_in(sig_template, page_text):
        if extra_line:
            rep.add_verification("ข้อความ template ใต้ชื่อหัวข้อ", spot, "fail",
                                 f'มีบรรทัดเกิน: "{extra_line}"')
        else:
            rep.add_verification("ข้อความ template ใต้ชื่อหัวข้อ", spot, "pass")
    else:
        # เล่มพิมพ์ประโยคมาแต่ผิดคำ กับเล่มไม่มีประโยคนี้เลย เป็นคนละเรื่องกัน
        # เล่มจริงพิมพ์ "ได้รับการพิจารณาให้เป็นส่วนหนึ่ง..." ตกคำว่า "นับ"
        # ถ้าบอกลอย ๆ ว่า "ไม่พบข้อความ template" เจ้าหน้าที่จะนึกว่าระบบ
        # อ่านไม่เจอ ทั้งที่ประโยคอยู่บนหน้ากระดาษครบ แค่ผิดคำเดียว
        #
        # ตัด "ชื่อปริญญา" ออกจากหน้าก่อน แล้วที่เหลือจึงเป็นข้อความ template
        # ล้วน (ดู signature_template_zone) — ชื่อปริญญาต่อท้ายประโยคนี้พอดี
        # ถ้าไม่ตัดออก ตัวหาช่วงจะคร่อมชื่อปริญญาเข้ามาแล้วสองประเด็นปนกัน
        #
        # กันอีกชั้นด้วยเกณฑ์ความใกล้เคียงที่สูงกว่าค่าปกติ (0.6) เผื่อกรณี
        # ที่ตัดชื่อปริญญาไม่ได้ (เล่มไม่มีชื่อปริญญา หรือฟอร์มไม่ได้กรอกมา)
        # วัดจากเคสจริง: ประโยคที่มีอยู่แต่ผิด ได้ ratio 0.87-0.99
        # ส่วนช่วงที่คร่อมชื่อปริญญาเมื่อไม่มีประโยคเลย ได้ 0.68 — ตั้งที่ 0.8
        template_zone = signature_template_zone(page_text, sig_degree)
        if norm(sig_template) in norm(template_zone):
            # ประโยคครบทุกคำ แต่สะกดวรรณยุกต์/สระ/ำ ไม่ตรง — ยกทั้งประโยคมาชี้จุดต่าง ไม่ใช่ท่อนท้าย
            # (ถ้าเข้ากิ่งท่อนท้ายข้างล่าง จะได้ 'ขาด "ได้รับการพิจารณาให้"' ทั้งที่เล่มพิมพ์ครบ)
            near = signature_template_run(page_text, template_zone, sig_template)
        elif thai_book and norm(SIGNATURE_TEMPLATE_TH_TAIL) in norm(template_zone):
            # พิมพ์ประโยคมาแต่ตกคำนำ "ได้รับการพิจารณาให้" (แบบสั้น) — ยกท่อนที่พิมพ์จริงมาบอกว่าขาดอะไร
            # ต้องเทียบด้วยท่อนท้ายก่อนเทียบทั้งประโยค เพราะหน้าต่างยาวเท่าประโยคเต็มจะคร่อมท้ายชื่อเรื่อง
            # เข้ามาด้วย (เล่มทดสอบ 3: "การพัฒนาปิโตรเลียม นับเป็นส่วนหนึ่ง..." ได้ข้อความขาด/เกินปนกัน
            # จนอ่านไม่ออก)
            near = signature_template_run(page_text, template_zone, SIGNATURE_TEMPLATE_TH_TAIL)
        else:
            near = signature_template_run(page_text, template_zone, sig_template)
            if not near and thai_book:
                # ทั้งคำนำและท่อนท้ายพิมพ์ผิด: ลองหาท่อนที่ใกล้ท่อนท้ายที่สุด ไม่ให้บอกว่า "ไม่พบ" ทั้งที่
                # มีข้อความอยู่บนหน้า
                near = signature_template_run(page_text, template_zone, SIGNATURE_TEMPLATE_TH_TAIL)
        # ข้อความต้องขึ้นต้นด้วย "ส่วนไหนของหน้าที่ผิด" ไม่ใช่พูดคำว่า
        # "หน้าลงนาม" ซ้ำอีกรอบ — ตำแหน่งข้างบนบอกไปแล้วว่าหน้าไหน
        # (เดิมคำว่า "หน้าลงนาม" โผล่ 4 รอบในข้อเดียว: หัวกลุ่ม ตำแหน่ง
        #  สิ่งที่พบ และบรรทัดที่ควรเป็น)
        if near:
            found_msg = found_with_diff(f'ข้อความ template ใต้ชื่อหัวข้อพิมพ์ว่า "{near}"',
                                        analyze_diff(near, sig_template))
            detail = near
        else:
            # ไม่ยกประโยคเต็มมาตรงนี้ เพราะบรรทัด "ต้องเป็น" ข้างล่างมีอยู่แล้ว
            # ยกสองรอบทำให้ข้อเดียวมีประโยคยาว ๆ ซ้ำกันสองครั้ง
            found_msg = "ไม่พบข้อความ template ใต้ชื่อหัวข้อ"
            # แถวในตารางเทียบไม่มีบรรทัด "ควรเป็น" เหมือนการ์ด จึงต้องบอกในแถวเองว่าไม่พบข้อความอะไร
            # (เจ้าหน้าที่ถาม 2 ต.ค. 2569) ส่วนการ์ดไม่ยกซ้ำเพราะบรรทัดข้างล่างมีอยู่แล้ว
            detail = f"ไม่พบข้อความ template ใต้ชื่อหัวข้อ: {wanted}"
        # ตารางเทียบมีแถวเดียวต่อหน้า — ถ้ามีบรรทัดเกินด้วยต้องบอกในแถวนั้นด้วย ไม่ใช่โชว์แค่เรื่อง
        # ประโยค (การ์ดแดงแยกเป็นสองข้ออยู่แล้ว) เจ้าหน้าที่ท้วง 2 ต.ค. 2569
        if extra_line:
            detail += f' และมีบรรทัดเกิน: "{extra_line}"'
        # บรรทัดเกินเป็นการ์ดแดงเสมอ แถวนี้จึง fail ส่วนประโยคที่ต่างเฉพาะวรรณยุกต์/สระบนเล่มฟอนต์เพี้ยนเป็นส้ม (Report.add)
        rep.add_verification("ข้อความ template ใต้ชื่อหัวข้อ", spot,
                             "fail" if extra_line
                             else rep.mismatch_status(getattr(found_msg, "marks_only", False), found_msg),
                             detail)
        rep.add("RED", "front_matter", spot, found_msg,
                expected_msg,
                "", "FRONT.APPROVAL")
    # ประโยคครบแล้วแต่มีบรรทัดเกิน กับประโยคหายแล้วมีบรรทัดเกิน เป็นสองข้อฟ้องแยกกัน (แก้คนละอย่าง)
    if extra_line:
        # บอกแค่ให้ตัดออก (เจ้าหน้าที่ 2 ต.ค. 2569: "ไอ้ส่วนที่เกินมา แค่บอกให้ตัดออกก็พอ") ส่วนเหตุผลว่าทำไม
        # บรรทัดนี้ไม่อยู่ใน template อยู่ใน RULES_AND_SOURCES.md ไม่ต้องไปอยู่ในข้อความที่ส่งนักศึกษา
        # ใส่ช่อง "ควรเป็น" ช่องเดียว: ข้อความสรุปใช้ช่องนี้เป็นบรรทัดที่สาม และไม่ใส่ fix ซ้ำบนการ์ด
        rep.add("RED", "front_matter", spot,
                f'ใต้ชื่อหัวข้อมีบรรทัด "{extra_line}" เกินมา',
                "ตัดบรรทัดนี้ออก", "", "FRONT.APPROVAL")


_SMALL_WORDS = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the",
                "to", "with"}


def match_printed_case(want, printed):
    """ค่าที่ถูกต้องในตัวพิมพ์แบบเดียวกับที่เล่มพิมพ์ — สำหรับบอกนักศึกษาว่าต้องแก้เป็นอะไร

    ชื่อสาขาจาก eThesis เป็นตัวพิมพ์ใหญ่ทั้งหมด ("PUBLIC HEALTH INFECTIOUS DISEASES ...")
    แต่ช่องประธานหลักสูตรบนหน้าลงนามพิมพ์แบบ Sentence Case ซึ่งถูกต้องแล้ว ของเดิมยกค่า
    จาก eThesis มาตรง ๆ ข้อความจึงเหมือนสั่งให้แก้เป็นตัวใหญ่ทั้งหมด ทั้งที่ผิดแค่สะกด
    (เจ้าหน้าที่แจ้ง ก.ย. 2569: "ชื่อหลักสูตรมันต้องเป็น Sentence Case ซึ่งถูกแล้ว แต่สะกดผิด
    ก็แจ้งผิดไป")

    คำที่เล่มพิมพ์ไว้แล้ว ใช้ตัวพิมพ์ตามเล่ม คำที่ผิดหรือขาด ขึ้นต้นตัวใหญ่ (คำเชื่อมเป็นตัวเล็ก
    ตัวย่อสั้น ๆ อย่าง HIV คงไว้) ถ้าเล่มพิมพ์ตัวใหญ่ทั้งหมด ก็คืนตัวใหญ่ทั้งหมด
    """
    if not want or not printed or not re.search(r'[A-Za-z]', want):
        return want
    if printed.isupper():
        return want.upper()
    seen = {w.lower(): w for w in re.findall(r"[A-Za-z][A-Za-z'-]*", printed)}
    first = [True]

    def recase(match):
        word, low = match.group(0), match.group(0).lower()
        if low in seen:
            out = seen[low]
        elif not first[0] and low in _SMALL_WORDS:
            out = low
        elif len(word) <= 3 and word.isupper():
            out = word
        else:
            out = word[:1].upper() + word[1:].lower()
        first[0] = False
        return out

    return re.sub(r"[A-Za-z][A-Za-z'-]*", recase, want)


def _institution_mismatch(rep, loc, label, want, bottom_text, box, rule_id, box_read=False):
    """ฟ้องช่องสถาบันที่ข้อความไม่ตรง — บอกด้วยว่าเล่มเขียนว่าอะไรและต่างตรงไหน

    เทียบแบบไม่สนตัวพิมพ์เล็ก-ใหญ่ (ตัวพิมพ์ตาม template ถูกแล้ว) ข้อที่ขึ้นจึงเป็นเรื่อง
    สะกดผิด ต้องบอกว่าสะกดผิด และค่าที่ต้องแก้เป็นต้องใช้ตัวพิมพ์ตามที่เล่มพิมพ์
    """
    near = _closest_run(bottom_text, want)
    misspelt = False
    if near:
        want = match_printed_case(want, near)
        analysis = analyze_diff(near, want)
        misspelt = bool(analysis.text)
        found_msg = (found_with_diff(f'{box} สะกด{label}ผิด เขียนว่า "{near}"', analysis)
                     if misspelt else f'{box} เขียนว่า "{near}"')
    else:
        found_msg = f'ไม่พบ{label} "{want}" ใน{box}'
    # สะกดผิด (เจอข้อความแล้ว ชี้จุดต่างได้) = แดง ตามกติกาตัวสะกดไทย "ต่างทุกตัว = สะกดผิด = แดง"
    # (เจ้าหน้าที่ ต.ค. 2569: ช่องประธานหลักสูตรพิมพ์ "สาธารณสุขศาสตร์มหาบัณฑิต" (มีการันต์)
    # "สะกดผิดแบบนี้ควรแดง")
    # หาไม่เจอเลย แยกสองกรณี (เจ้าหน้าที่ ต.ค. 2569: "หาไม่เจอ นี่มันคือระบบไม่เจอ หรือไม่มีในเล่ม
    # ถ้าไม่มีในเล่ม แดง"): ระบบอ่านช่องนี้ได้ (box_read — เจอตำแหน่งของช่องขวาในแถวล่าง) แต่ไม่มี
    # ข้อความนั้น = เล่มไม่มี = แดง · อ่านช่องนี้ไม่ได้เลย = ส้ม เพราะแยกไม่ออกว่าเล่มขาดหรือระบบอ่านไม่ครบ
    zone = "RED" if (misspelt or (not near and box_read)) else "ORANGE"
    rep.add(zone, "front_matter", loc, found_msg,
            f'ข้อความใต้ลายเซ็นต้องมี{label} "{want}"',
            f"โปรดตรวจ{label}มุมล่างขวาให้ถูกต้อง", rule_id)


_HEAD_ROLE_EN = re.compile(r'\b(?:Dean|Director)\b', re.I)


def _right_institution_box_read(kind, bottom_text):
    """ระบบอ่านช่องสถาบัน "มุมล่างขวา" ได้จริงไหม — ใช้แยก "เล่มไม่มีข้อความ" ออกจาก "ระบบอ่านไม่ครบ"

    ดูจากตำแหน่งที่ template พิมพ์ไว้ในช่องขวาเสมอ ไม่ดูจากพิกัด
      หน้าที่ปรึกษา : ตำแหน่งระดับหลักสูตร (ประธานหลักสูตร / Program Director) ซึ่งช่องซ้ายไม่มี
      หน้ากรรมการสอบ: คำตำแหน่งหัวหน้าส่วนงานต้องมี 2 ที่ (ช่องซ้ายคือคณบดีบัณฑิตวิทยาลัย 1 ที่
                      ช่องขวาคือคณบดี/ผู้อำนวยการคณะอีก 1 ที่) — เจอที่เดียวแปลว่าอ่านช่องขวาไม่ได้
    """
    text = bottom_text or ""
    if kind == "advisory":
        return programme_head_title(text) is not None
    squashed = norm(text)
    th = sum(squashed.count(norm(w)) for w in ("คณบดี", "ผู้อำนวยการ"))
    return th >= 2 or len(_HEAD_ROLE_EN.findall(text)) >= 2


def programme_name(degree, english):
    """ชื่อหลักสูตรเต็มที่ช่องประธานหลักสูตรต้องพิมพ์ — จากชื่อปริญญาบนปกตามข้อมูลอนุมัติ "ปริญญา (สาขา)"

    ไทย "<ชื่อปริญญา> สาขาวิชา<ชื่อสาขา>" · อังกฤษ "<Degree> Program in <Subject>" (template อังกฤษ เล่มทดสอบ 1-2)
    ค่าที่บอกให้แก้ใช้ "สาขาวิชา" เสมอ (เจ้าของยืนยัน 27 ต.ค. 2569) · '' ถ้าไม่มีชื่อสาขาในวงเล็บ
    """
    subject = _degree_subject(degree)
    degree_name = re.sub(r"\s*\(.*$", "", soft(degree)).strip()
    if not subject or not degree_name:
        return ""
    if english:
        return f"{degree_name} Program in {subject}"
    return f"{degree_name} สาขาวิชา{subject}"


def _check_programme_name(rep, degree, bottom_text, english, box_read, loc):
    """หน้าลงนาม 1 ช่องประธานหลักสูตร: ชื่อหลักสูตรเต็ม (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)

    เดิมตรวจแยกสองข้อ (ชื่อสาขา / ชื่อปริญญา) — ตอนนี้ข้อเดียว 'ระบุชื่อหลักสูตรผิด' + 'ต้องแก้เป็น "<ชื่อเต็ม>"'
    (อัปเดต 1.17.3: ต่อท้ายด้วย "เขียนว่า …" + จุดต่างจากข้อความช่องขวา ดู programme_name_found) · รับทั้ง "สาขาวิชา" และ "สาขา" (อังกฤษ Program/Programme in)
    วงเล็บท้ายชื่อ เช่น "(ภาคพิเศษ)" "(International Program)" ไม่ดู (ค้นแบบ substring อยู่แล้ว)

    แถวล่างสุดอ่านได้สองแบบต่อกัน (ลำดับการอ่าน + แยกคอลัมน์ ดู signature_committee_slots) ช่องซ้ายอาจคั่นกลาง
    ระหว่างชื่อปริญญากับ "สาขาวิชา…" ได้ (เล่มจริง: "พยาบาลศาสตรมหาบัณฑิต บัณฑิตวิทยาลัย … สาขาวิชา…") จึงถือว่าถูก
    เมื่อพบชื่อเต็มติดกัน หรือพบชื่อปริญญา และ "สาขาวิชา/สาขา<ชื่อสาขา>" ติดกันสะกดตรงครบทุกตัว — ชื่อสาขาเดี่ยว ๆ ไม่นับ
    เพราะชื่อคณะมักมีชื่อสาขาอยู่ด้วย ("Faculty of Tropical Medicine") การฟ้องเกินทั้งที่เล่มถูกเสียหายกว่า (หลักเดิม)
    ส้มทุกกรณี (เจ้าของ 13 พ.ย. 2569 "ขอเป็นสีส้มแทนได้ไหม" แล้วยืนยัน "ส้มทุกกรณี") — เดิมสะกดผิด/ไม่มี = แดง
    อ่านช่องนี้ไม่ได้ = ส้ม · ถ้อยคำ วิธีแก้ ตำแหน่งเหมือนเดิม · box_read ไม่ใช้ตัดสินสีแล้ว (คงพารามิเตอร์ไว้ให้ผู้เรียก)
    """
    want = programme_name(degree, english)
    if not want:
        return
    subject = _degree_subject(degree)
    degree_name = re.sub(r"\s*\(.*$", "", soft(degree)).strip()
    joints = ("Program in", "Programme in") if english else ("สาขาวิชา", "สาขา")
    full = [f"{degree_name} {joint} {subject}" if english else f"{degree_name} {joint}{subject}"
            for joint in joints]
    tails = [f"{joint} {subject}" for joint in joints]
    # ข้อความช่องล่างขวาอย่างเดียว (BottomText.right — แยกจากพิกัด บรรทัดต่อกัน) ก่อนแล้วจึงทั้งแถว (อัปเดต 1.17.3)
    # เจ้าของ 27 พ.ย. 2569 "ช่วยขยายการอ่านเป็น 2-3 บรรทัดด้วยเผื่อหลักสูตรเขาชื่อยาววว ถ้าผิดก็ให้แจ้งไว้ถ้าผิดว่าผิด" —
    # ทั้งแถวอ่านช่องซ้าย-ขวาปนกัน ชื่อสาขาที่ยาวจนตัดบรรทัดจึงมีข้อความช่องซ้ายแทรกกลาง หาไม่เจอ แล้วแจ้งส้มผิด
    # spelled_in ไม่สนช่องว่าง บรรทัดที่ต่อกันด้วยช่องว่างจึงเทียบได้ทั้งไทยและอังกฤษ
    for text in (getattr(bottom_text, "right", "") or "", bottom_text):
        if any(spelled_in(name, text) for name in full):
            return
        if spelled_in(degree_name, text) and any(spelled_in(tail, text) for tail in tails):
            return
    shown = match_printed_case(want, bottom_text) if english else want
    rep.add("ORANGE", "front_matter", loc, programme_name_found(want, getattr(bottom_text, "right", "")),
            f'ต้องแก้เป็น "{shown}"',
            "แก้ชื่อหลักสูตรในช่องประธานหลักสูตรให้ตรงตามที่ได้รับอนุมัติ", "FRONT.COMMITTEE")


# ข้อความในช่องขวาที่ใกล้ชื่อหลักสูตรน้อยกว่านี้ ไม่ยกมา (อาจเป็นข้อความอื่นในช่อง) — ใช้ถ้อยคำเดิมไม่มี "เขียนว่า"
_PROGRAMME_QUOTE_MIN_RATIO = 0.75
# จุดต่างเกินนี้ บอกแค่ "เขียนว่า …" ไม่ไล่ทุกจุด (แบบข้อรหัสนักศึกษา/ชื่อเรื่อง)
_PROGRAMME_DIFF_POINTS_MAX = 2


# ตำแหน่งที่ template พิมพ์นำหน้าชื่อหลักสูตรในช่องขวา — ไม่ยกมาเป็นส่วนของชื่อ
_PROGRAMME_ROLE_PREFIX = re.compile(r"^(?:ประธานหลักสูตร|Program(?:me)? Director)\s*", re.I)


def _whole_words_run(text, run, want):
    """ขยาย run (ช่วงใน text) ให้ครบคำที่ขอบ แล้วตัดคำหัว-ท้ายที่ไม่ใช่ส่วนของชื่อ

    หน้าต่างของ _closest_run ตัดกลางคำได้ (ชื่อปริญญาอื่นทั้งคำ "วิทยาศาสตรมหาบัณฑิต" เหลือ "ศาสตรมหาบัณฑิต"
    ซึ่งอ่านเหมือนเล่มพิมพ์ตก) และเกินขอบได้ 2 ตัว (เล่มจริงติด "Director" หน้าและ ", Faculty" ท้าย)
    คำหัว-ท้ายที่ตัดแล้วใกล้ชื่อหลักสูตรเท่าเดิมหรือมากขึ้น = ไม่ใช่ส่วนของชื่อ · ตำแหน่ง "ประธานหลักสูตร" ที่ติดหน้าตัดออก
    """
    start = text.find(run)
    if start < 0:
        return run
    end = start + len(run)
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    words = _PROGRAMME_ROLE_PREFIX.sub("", text[start:end]).split()

    def close(part):
        return difflib.SequenceMatcher(None, norm(" ".join(part)), norm(want)).ratio()

    while len(words) > 1 and close(words[1:]) >= close(words):
        words = words[1:]
    while len(words) > 1 and close(words[:-1]) >= close(words):
        words = words[:-1]
    return " ".join(words).strip(" ,;") or run


def programme_name_found(want, right_text):
    """ถ้อยคำ "ที่พบ" ของข้อชื่อหลักสูตรผิด (อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569 "Yes, show it")

    บอกว่าช่องขวาเขียนว่าอะไรและต่างตรงไหน — เปลี่ยนจากคำตัดสิน 27 ต.ค. 2569 ที่ไม่มีบรรทัด "เขียนว่า …"
    ยกมาเฉพาะข้อความในช่องขวา (BottomText.right — ไม่มีข้อความช่องซ้าย/ชื่อคณะปน) ช่วงที่ใกล้ชื่อหลักสูตรที่สุด
    ใกล้ไม่พอ = ถ้อยคำเดิม · จุดต่างเกิน 2 จุด = "เขียนว่า …" อย่างเดียว
    """
    base = "ช่องประธานหลักสูตร (มุมล่างขวา) ระบุชื่อหลักสูตรผิด"
    near = _closest_run(right_text or "", want, min_ratio=_PROGRAMME_QUOTE_MIN_RATIO)
    if near:
        near = _whole_words_run(soft(right_text), near, want)
    # ช่วงที่ใกล้ที่สุดสะกดตรงแล้ว (ชื่อผิดอยู่นอกช่วงนี้) — ยกมาจะดูเหมือนเล่มถูก ใช้ถ้อยคำเดิม
    if not near or same_spelling(soft(near), soft(want)):
        return base
    quoted = f'{base} เขียนว่า "{near}"'
    # จุดต่างใช้ตัวพิมพ์ตามที่เล่มพิมพ์ (แบบ _institution_mismatch) — ไม่ขึ้น "ต้องเป็น "SCIENCES"" ตัวใหญ่หมด
    analysis = analyze_diff(near, match_printed_case(want, near))
    if analysis.text and 0 < len(analysis.steps) <= _PROGRAMME_DIFF_POINTS_MAX:
        return found_with_diff(quoted, analysis)
    return quoted


def _check_signature_institution(rep, kind, bottom_text, approved, english_book,
                                 loc_prefix="", loc_suffix=""):
    """ช่องสถาบันแถวล่างสุดของหน้าลงนาม — บทบาทต่างกันในสองหน้า (ยืนยันจาก template ทางการ)

    หน้าอาจารย์ที่ปรึกษา: มุมล่างขวา = "ประธานหลักสูตร ... สาขาวิชา ..." → ต้องมีชื่อสาขา
    หน้ากรรมการสอบ     : มุมล่างขวา = "คณบดี/ผู้อำนวยการคณะ/สถาบัน ..." → ต้องมีชื่อคณะ
    มุมล่างซ้ายเป็นคณบดีบัณฑิตวิทยาลัยทั้งสองหน้า จึงไม่ใช้ตรวจคณะของนักศึกษา

    รับ bottom_text ที่เรียงตามลำดับการอ่านมาแล้ว (ดู signature_committee_slots)
    จึงค้นจากข้อความทั้งแถวล่างรวมกัน — ช่องซ้ายเป็นบัณฑิตวิทยาลัยเสมอ จึงไม่ชนกัน
    """
    box_read = _right_institution_box_read(kind, bottom_text)
    if kind == "advisory":
        degree = approved.get("degree_cover_th" if not english_book else "degree_cover_en", "") \
            or approved.get("degree_cover_en", "")
        _check_programme_name(rep, degree, bottom_text, english_book, box_read,
                              f"{loc_prefix}ประธานหลักสูตร{loc_suffix}")
        return
    # เล่มอังกฤษเทียบชื่อคณะไม่ได้ เพราะชื่อคณะจาก eThesis เป็นภาษาไทย
    faculty = approved.get("faculty", "")
    if faculty and not english_book and not spelled_in(faculty, bottom_text):
        _institution_mismatch(
            rep, f"{loc_prefix}คณบดีคณะ{loc_suffix}", "ชื่อคณะ", faculty,
            bottom_text, "ช่องคณบดีคณะ (มุมล่างขวา)", "FRONT.COMMITTEE", box_read)


# ตำแหน่งระดับหลักสูตร — ใช้ได้เฉพาะมุมล่างขวาของหน้าลงนาม 1 (ประธานหลักสูตร)
# อัปเดต 1.32.1: "ประธานคณะกรรมการบริหารหลักสูตร" — เล่มจริงพิมพ์ตำแหน่งนี้ในช่องล่างขวาของหน้าลงนาม 1 (+ ชื่อหลักสูตร + คณะ)
# แล้วระบบแจ้งแดงผิดว่า "ไม่พบช่องลงนามของประธานหลักสูตร" (ไม่รู้จักคำนี้ → ถือว่าช่องหาย) · เพิ่มเฉพาะคำที่มีเล่มจริงยืนยัน
_PROGRAMME_HEAD_EN = re.compile(r'Program(?:me)?\s*Director', re.I)
_PROGRAMME_HEAD_TH = ("ประธานหลักสูตร", "ผู้อำนวยการหลักสูตร", "ประธานคณะกรรมการบริหารหลักสูตร")


def programme_head_title(bottom_text):
    """ตำแหน่งระดับหลักสูตรในแถวล่างสุดของหน้าลงนาม — คืน (คำที่พบ, "en"/"th") หรือ None

    ค้นจากข้อความ ไม่ใช่จากพิกัดของช่อง (เจ้าหน้าที่แนะนำให้ดูจากสิ่งที่ควรอยู่ในหน้า) —
    ช่องล่างซ้ายเป็นคณบดีบัณฑิตวิทยาลัยเสมอ ตำแหน่งระดับหลักสูตรที่โผล่ในแถวนี้จึงเป็นของ
    ช่องล่างขวา

    ฝั่งอังกฤษใช้ regex ที่ยอมแค่ช่องว่างคั่นสองคำ ห้ามใช้ norm — norm ตัดวงเล็บทิ้ง
    คุณวุฒิอย่าง "Ph.D. (Tropical Health Program)" ที่อยู่เหนือบรรทัด "Director" จะถูกอ่าน
    ต่อกันเป็น PROGRAMDIRECTOR ส่วนฝั่งไทยต้องใช้ norm เพราะสระ/วรรณยุกต์ใน PDF เพี้ยนประจำ
    """
    text = bottom_text or ""
    match = _PROGRAMME_HEAD_EN.search(text)
    if match:
        return soft(match.group(0)), "en"
    squashed = norm(text)
    for title in _PROGRAMME_HEAD_TH:
        if norm(title) in squashed:
            return title, "th"
    return None


# ช่องล่างขวาของหน้าลงนาม 2 ใน template พิมพ์ "Dean/Director" ให้นักศึกษาเลือกเอาคำเดียว
# ทั้งสองคำติดกันด้วยเครื่องหมาย "/" = ยังไม่ได้เลือก ต้องมี "/" (หรือ "or") คั่นจริงเท่านั้น —
# ห้ามเทียบแค่ว่าสองคำอยู่ติดกัน เพราะแถวล่างสุดเรียงตามลำดับการอ่านของสองช่อง ช่องซ้าย
# (คณบดีบัณฑิตวิทยาลัย) กับช่องขวาที่เลือกแล้วจึงมาต่อกันเป็น "Dean Director" / "คณบดี ผู้อำนวยการ"
# ได้ในเล่มที่ถูกต้อง (มีเทสต์คุมทั้งสองภาษา)
_FACULTY_HEAD_CHOICE_EN = re.compile(r'\b(?:Dean\s*(?:/|or)\s*Director|Director\s*(?:/|or)\s*Dean)\b', re.I)
# ฝั่งไทยเทียบหลังตัดสระ/วรรณยุกต์ทิ้ง (สระ/วรรณยุกต์ใน PDF เพี้ยนประจำ) แต่ต้องคง "/" ไว้ จึงไม่ใช้ norm
_FACULTY_HEAD_CHOICE_TH = re.compile(r'คณบด\s*/\s*ผอานวยการ|ผอานวยการ\s*/\s*คณบด')


def faculty_head_choice(bottom_text):
    """ช่องล่างขวาของหน้าลงนาม 2 ยังเป็น "Dean/Director" ทั้งสองคำ — คืน (คำที่พบ, "en"/"th") หรือ None

    ตัวอย่างจริง (เล่มนานาชาติ สถาบันโภชนาการ เจ้าหน้าที่ส่งมา 30 ก.ย. 2569): แถวล่างสุดอ่านได้
        "Ph.D. (Medical Technology) Dean/Director Dean Institute of Nutrition ..."
    "Dean" ตัวที่สองคือช่องล่างซ้าย (บัณฑิตวิทยาลัย) ส่วน "Dean/Director" คือช่องล่างขวาที่ยังไม่ได้เลือก
    """
    text = bottom_text or ""
    match = _FACULTY_HEAD_CHOICE_EN.search(text)
    if match:
        return soft(match.group(0)), "en"
    if _FACULTY_HEAD_CHOICE_TH.search(_TH_MARKS.sub("", text.replace("ำ", "า"))):
        return "คณบดี/ผู้อำนวยการ", "th"
    return None


FACULTY_HEAD_CHECK_NOTICE = "กรุณาตรวจสอบชื่อและคุณวุฒิของอาจารย์กับทางหลักสูตรอีกครั้ง"

_HEAD_WORD_EN = re.compile(r'\b(Dean|Director)\b', re.I)


def right_box_title(right_text):
    """ตำแหน่งในช่องล่างขวาของหน้าลงนาม -> (ชนิด, คำที่พิมพ์, "en"/"th") หรือ None

    ชนิด: "programme" (Program/Programme director · ประธานหลักสูตร · ผู้อำนวยการหลักสูตร) · "choice" (ยังเป็น
    "Dean/Director") · "dean" · "director" · ไม่มีตำแหน่ง อ่านไม่ได้ หรือมีทั้ง Dean และ Director (แยกไม่ออก) = None
    รับเฉพาะข้อความช่องขวา (BottomText.right) — ทั้งแถวมี "Dean" ของช่องซ้ายเสมอ
    """
    text = right_text or ""
    if not text.strip():
        return None
    found = programme_head_title(text)
    if found:
        return "programme", found[0], found[1]
    choice = faculty_head_choice(text)
    if choice:
        return "choice", choice[0], choice[1]
    words = {m.group(1).lower(): soft(m.group(1)) for m in _HEAD_WORD_EN.finditer(text)}
    if len(words) == 1:
        kind, printed = next(iter(words.items()))
        return kind, printed, "en"
    if words:
        return None
    squashed = norm(text)
    dean, director = norm("คณบดี") in squashed, norm("ผู้อำนวยการ") in squashed
    if dean != director:
        return ("dean", "คณบดี", "th") if dean else ("director", "ผู้อำนวยการ", "th")
    return None


def head_unit_kind(unit, right_text=""):
    """หน่วยงานของนักศึกษาเป็น "faculty" (คณะ) / "institute" (สถาบัน) / "" (บอกไม่ได้)

    ยึดชื่อส่วนงานจาก eThesis ก่อน (ภาษาไทยเสมอ) ไม่มีแล้วค่อยดูข้อความช่องล่างขวา (ตัด "Faculty of Graduate
    Studies" / "บัณฑิตวิทยาลัย" ของช่องซ้ายที่อาจปนมาออกก่อน) · วิทยาลัย/ศูนย์/อื่น ๆ = บอกไม่ได้ (ไม่ฟ้อง)
    """
    unit = soft(unit or "").strip()
    if unit:
        if unit.startswith("คณะ"):
            return "faculty"
        if unit.startswith("สถาบัน"):
            return "institute"
        return ""
    text = re.sub(r'Faculty\s+of\s+Graduate\s+Studies', ' ', right_text or "", flags=re.I)
    faculty = bool(re.search(r'\bFaculty\s+of\b', text, re.I)) or norm("คณะ") in norm(text.replace("บัณฑิตวิทยาลัย", " "))
    institute = bool(re.search(r'\bInstitute\b', text, re.I)) or norm("สถาบัน") in norm(text)
    if faculty != institute:
        return "faculty" if faculty else "institute"
    return ""


def _check_programme_head_title(rep, bottom_text, loc):
    """หน้าลงนาม 1 มุมล่างขวา (ช่องประธานหลักสูตร) ต้องใช้ตำแหน่ง "Program director" / "ประธานหลักสูตร"

    เจ้าของ 16 พ.ย. 2569 ส่งเล่มที่ช่องนี้พิมพ์ "Director" มาว่าระบบไม่แจ้ง แล้วยืนยันสเปก "ใช้สเปคตามนี้เลย"
    · ตำแหน่งระดับหลักสูตร (รวม "Programme director" และ "ผู้อำนวยการหลักสูตร") = ถูก · ไม่มีตำแหน่ง/อ่านช่องไม่ได้ = ไม่แจ้ง
    · แดงเหมือนข้อตำแหน่งของช่องคณบดี (คำตำแหน่งอ่านได้แน่นอน) · แยกจากข้อชื่อหลักสูตร (ส้ม)
    · expected ห้ามจบด้วยเครื่องหมายคำพูด (เหตุผลเดียวกับ _check_faculty_head_title) จึงลงท้าย "เท่านั้น"
    """
    found = right_box_title(getattr(bottom_text, "right", ""))
    if not found or found[0] == "programme":
        return False
    _kind, printed, lang = found
    want = "Program director" if lang == "en" else "ประธานหลักสูตร"
    rep.add("RED", "front_matter", loc,
            f'ช่องประธานหลักสูตร (มุมล่างขวา) ใช้ตำแหน่ง "{printed}"',
            f'ตำแหน่งต้องเป็น "{want}" เท่านั้น',
            "ใช้ตำแหน่งของประธานหลักสูตร ส่วนคณบดี/ผู้อำนวยการลงนามในหน้าลงนาม 2",
            "FRONT.COMMITTEE", notice=FACULTY_HEAD_CHECK_NOTICE)
    return True


def _check_faculty_head_title(rep, bottom_text, loc, unit=""):
    """หน้าลงนาม 2 มุมล่างขวาต้องเป็นตำแหน่ง Dean หรือ Director ไม่ใช่ Program Director

    เจ้าหน้าที่สั่ง (ก.ย. 2569): "หน้า ii หรือ ข ... มุมล่างขวา ต้องเป็น Dean ก็ Director
    ไม่ใช่ Program director" — ช่องนี้เป็นของหัวหน้าส่วนงาน (คณบดีคณะ / ผู้อำนวยการสถาบัน)
    ส่วนประธานหลักสูตรลงนามมุมเดียวกันของหน้าลงนาม 1

    เล่มจริง 6736545 PHIE/M คัดช่องนี้มาจากหน้าลงนาม 1 ทั้งช่อง ("Program Director /
    Master of Science Program in ...") แล้วระบบไม่ฟ้องเลย เพราะเล่มอังกฤษข้ามการเทียบชื่อคณะ
    (_check_signature_institution) กฎนี้ไม่พึ่งข้อมูลอนุมัติ จึงตรวจได้ทั้งเล่มไทยและอังกฤษ

    ค่าที่ถูกมีสองตัวเลือก ประโยค expected จึงห้ามจบด้วยเครื่องหมายคำพูด ไม่งั้น
    _corrected_value ดึงตัวท้ายไปพิมพ์ในข้อความสรุปว่า 'ต้องแก้เป็น "Director"' ตัวเดียว
    **สีแดง** ตามที่เจ้าหน้าที่สั่ง (ก.ย. 2569) "อันนี้ขอสีแดงเลย" — ต่างจากข้ออื่นของช่องเดียวกัน
    (ชื่อสาขา/คณะ = ส้ม) เพราะคำตำแหน่งอ่านได้แน่นอน ไม่ใช่การเทียบข้อความที่อาจอ่านเพี้ยน
    """
    found = programme_head_title(bottom_text)
    if found:
        title, lang = found
        heads = ("Dean", "Director") if lang == "en" else ("คณบดี", "ผู้อำนวยการ")
        # บรรทัดของตัวเองใต้บรรทัด "ตำแหน่งต้องเป็น ..." (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569) — ช่องนี้มักคัด
        # ชื่อและคุณวุฒิมาจากหน้าลงนาม 1 ทั้งช่อง นักศึกษาต้องไปถามหลักสูตรว่าหัวหน้าส่วนงานคือใคร
        rep.add("RED", "front_matter", loc,
                f'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "{title}"',
                f'ตำแหน่งต้องเป็น "{heads[0]}" หรือ "{heads[1]}" เท่านั้น',
                "ใช้ตำแหน่งของหัวหน้าส่วนงาน ส่วนประธานหลักสูตรลงนามในหน้าลงนาม 1",
                "FRONT.COMMITTEE", notice=FACULTY_HEAD_CHECK_NOTICE)
    # ช่องเดียวกันนี้ template พิมพ์ "Dean/Director" ไว้ให้เลือกเอาคำเดียว (เจ้าหน้าที่ 30 ก.ย. 2569
    # ส่งเล่มที่ยังเป็น "Dean/Director" ทั้งสองคำมาว่าระบบไม่ฟ้อง) — สีแดงเหมือนข้อบน และเหมือนข้อ
    # "REFERENCES/BIBLIOGRAPHY" ที่ยังไม่ได้เลือกคำเดียว: คำตำแหน่งอ่านได้แน่นอน ไม่ใช่การเทียบข้อความ
    # ประโยค expected ห้ามจบด้วยเครื่องหมายคำพูด (เหตุผลเดียวกับข้างบน)
    choice = faculty_head_choice(bottom_text)
    if choice:
        printed, lang = choice
        heads = ("Dean", "Director") if lang == "en" else ("คณบดี", "ผู้อำนวยการ")
        rep.add("RED", "front_matter", loc,
                f'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "{printed}"',
                f'ต้องเลือกตำแหน่งเดียว: "{heads[0]}" หรือ "{heads[1]}" อย่างใดอย่างหนึ่ง',
                "เลือกเหลือคำเดียวตามหัวหน้าส่วนงานของนักศึกษา แล้วลบอีกคำออก",
                "FRONT.COMMITTEE")
    # สองข้อบนแจ้งพร้อมกันได้ (เดิม) · ข้อคณะ/สถาบันข้างล่างแจ้งเฉพาะเมื่อสองข้อบนไม่แจ้ง
    if found or choice:
        return
    # คณะใช้ Dean สถาบันใช้ Director (เจ้าของ 16 พ.ย. 2569 "ใช้สเปคตามนี้เลย") — เล่มที่ส่งมาเป็นคณะแต่ช่องนี้พิมพ์
    # "Director" (คัดมาจากหน้าลงนาม 1) · บอกไม่ได้ว่าเป็นคณะหรือสถาบัน / อ่านตำแหน่งไม่ได้ = ไม่แจ้ง
    # บรรทัด "คณะใช้ ... สถาบันใช้ ..." เฉพาะข้อนี้ ไม่ใส่ในข้อ Program director ข้างบน (เจ้าของให้มาเฉพาะกรณีนี้)
    right = getattr(bottom_text, "right", "")
    title = right_box_title(right)
    if not title or title[0] not in ("dean", "director"):
        return
    kind, printed, lang = title
    unit_kind = head_unit_kind(unit, right)
    if (unit_kind, kind) not in (("faculty", "director"), ("institute", "dean")):
        return
    heads = ("Dean", "Director") if lang == "en" else ("คณบดี", "ผู้อำนวยการ")
    rep.add("RED", "front_matter", loc,
            f'ช่องคณบดีคณะ (มุมล่างขวา) ใช้ตำแหน่ง "{printed}"',
            f'ตำแหน่งต้องเป็น "{heads[0]}" หรือ "{heads[1]}" เท่านั้น',
            f'คณะใช้ "{heads[0]}" และสถาบันใช้ "{heads[1]}"',
            "FRONT.COMMITTEE",
            notice=f'คณะใช้ "{heads[0]}" และสถาบันใช้ "{heads[1]}"\n{FACULTY_HEAD_CHECK_NOTICE}')


_ADVISORY_HEADING_TH = re.compile(r'^\s*คณะกรรมการ\s*ที่\s*ปรึกษา\s*')


def exam_page_advisory_heading(page_text):
    """หัวข้อ "คณะกรรมการที่ปรึกษา…" ที่หน้ากรรมการสอบพิมพ์ไว้ — '' ถ้าไม่ใช่กรณีนี้ (อัปเดต 1.21.3)

    หน้ากรรมการสอบจริง = มีบทบาท "ประธานคณะกรรมการ"/"ประธานกรรมการ" (_EXAM_CHAIR_TH ข้อ 1 ของรุ่นนี้) ·
    หน้าที่สลับกันทั้งหน้า (หน้าที่ปรึกษาจริง ไม่มีประธานกรรมการ) ไม่ใช่กรณีนี้ — ยังเป็นรายการม่วง "อาจสลับหน้ากัน"
    """
    if not _EXAM_CHAIR_TH.search(norm(page_text)):
        return ""
    for line in (page_text or "").splitlines():
        if _ADVISORY_HEADING_TH.match(line):
            return soft(line).strip()
    return ""


def _report_exam_page_advisory_heading(rep, sig_pages, pages, page_ref, doc_type):
    """หน้าลงนาม 2 (ยึดลำดับหน้า) ที่เป็นหน้ากรรมการสอบจริงแต่หัวข้อพิมพ์ "คณะกรรมการที่ปรึกษา…" = แดง

    อัปเดต 1.21.3 (เจ้าของ 2 ธ.ค. 2569 "ก. แดง ตามร่าง") — เล่มจริงคัดหัวข้อหน้า ก มาไว้หน้า ข · ประเภทเล่มตามข้อมูลอนุมัติ
    (ไม่รู้ = ส่วนท้ายของหัวข้อที่พิมพ์) · เล่มอังกฤษ ("… Advisory Committees" บนหน้ากรรมการสอบ) ตรวจด้วยกฎเดียวกัน
    ตั้งแต่อัปเดต 2.6 (_report_exam_page_advisory_heading_en)
    """
    for idx in sig_pages[:2]:
        if signature_page_committee(sig_pages, idx) != "exam" or not 0 <= idx < len(pages):
            continue
        printed = exam_page_advisory_heading(pages[idx])
        if not printed:
            continue
        kind_name = DOC_TYPE_NAME_TH.get(doc_type or "", "") or _ADVISORY_HEADING_TH.sub("", printed).strip()
        want = f"คณะกรรมการสอบ{kind_name}"
        rep.add("RED", "front_matter", f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                f'หัวข้อรายชื่อกรรมการเขียนว่า "{printed}"',
                f'หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "{want}"',
                f'แก้หัวข้อบนหน้านี้เป็น "{want}"', "FRONT.COMMITTEE",
                notice=committee_heading_examples(f"คณะกรรมการที่ปรึกษา{kind_name}", want))
    # เล่มอังกฤษ (อัปเดต 2.6) — ฟังก์ชันของตัวเอง รหัสกรณีของข้อไทยข้างบนจึงไม่เลื่อน · ขั้นที่ 1 ได้ข้อนี้ด้วย (_signature_box_checks)
    _report_exam_page_advisory_heading_en(rep, sig_pages, pages, page_ref, doc_type)
    # ด้านกลับ: หน้าลงนาม 1 ที่หัวข้อพิมพ์ชุดกรรมการสอบ (อัปเดต 2.9) — ฟังก์ชันของตัวเอง ขั้นที่ 1 ขึ้นใต้กล่อง บฑ.1
    _report_advisory_page_exam_heading(rep, sig_pages, pages, page_ref, doc_type)

# ---------- หน้าลงนามเล่มอังกฤษ (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569 "แดง รวมใน 2.6") ----------
# template อังกฤษทั้ง 12 ไฟล์: หน้าลงนาม 1 "<ประเภท> Advisory Committees" · หน้าลงนาม 2 "<ประเภท> Examination Committees"
# ชื่อที่ให้แก้เป็นเอกพจน์ "Committee" ตามที่เจ้าของเลือก ("ต้องไม่มี s เป็น Committee") ต่างจาก template ที่พิมพ์พหูพจน์
_DOC_TYPE_TEMPLATE_EN = {"THESIS": "Thesis", "THEMATIC PAPER": "Thematic paper",
                         "INDEPENDENT STUDY": "Independent study", "DISSERTATION": "Dissertation"}
_COMMITTEE_HEADING_EN = re.compile(
    r"^\s*(THESIS|THEMATIC\s+PAPER|INDEPENDENT\s+STUDY|DISSERTATION)\s+(ADVISORY|EXAMINATION)\s+(COMMITTEES?)\s*$", re.I)
# ป้ายบทบาทบนหน้ากรรมการสอบ — ต้องเป็นบรรทัดทั้งบรรทัด ("Chair" อยู่ในชื่อคนได้ เช่น Chairat · ในกิตติกรรมประกาศ "the chair of …")
_EXAM_CHAIR_EN = {"CHAIR", "CHAIRPERSON", "CHAIRMAN"}
_ADVISOR_ROLE_EN = {"MAJORADVISOR"}


def _doc_type_template_en(printed_type):
    """ชื่อประเภทแบบที่ template หน้าลงนามพิมพ์ ("Thematic paper") จากคำที่เล่มพิมพ์"""
    key = re.sub(r"\s+", " ", soft(printed_type or "")).strip().upper()
    return _DOC_TYPE_TEMPLATE_EN.get(key, soft(printed_type or "").strip())


def exam_page_advisory_heading_en(page_text):
    """หัวข้อ "<ประเภท> Advisory Committee(s)" บนหน้ากรรมการสอบจริงของเล่มอังกฤษ — '' ถ้าไม่ใช่กรณีนี้ (อัปเดต 2.6)

    หน้ากรรมการสอบจริง = มีบรรทัดป้ายบทบาท "Chair" และไม่มีบรรทัด "Major Advisor" · หน้าที่สลับกันทั้งหน้า
    (หน้าที่ปรึกษาจริง มี Major Advisor ไม่มี Chair) ไม่ใช่กรณีนี้ — ยังเป็นรายการม่วง "อาจสลับหน้ากัน" แบบเดิม
    """
    lines = (page_text or "").splitlines()
    keys = {norm(line) for line in lines}
    if not keys & _EXAM_CHAIR_EN or keys & _ADVISOR_ROLE_EN:
        return ""
    for line in lines:
        match = _COMMITTEE_HEADING_EN.match(line)
        if match and match.group(2).upper() == "ADVISORY":
            return soft(line).strip()
    return ""


def _report_exam_page_advisory_heading_en(rep, sig_pages, pages, page_ref, doc_type):
    """หน้าลงนาม 2 ของเล่มอังกฤษที่เป็นหน้ากรรมการสอบจริงแต่หัวข้อพิมพ์ "… Advisory Committee(s)" = แดง (อัปเดต 2.6)

    กฎเดียวกับเล่มไทย (_report_exam_page_advisory_heading 1.21.3) สี รหัสกฎ และถ้อยคำเดียวกัน · ประเภทเล่มตามข้อมูลอนุมัติ
    (ไม่รู้ = คำที่พิมพ์ในหัวข้อ) · ชื่อที่ให้แก้เป็นเอกพจน์ "Examination Committee" ตามเจ้าของ
    """
    for idx in sig_pages[:2]:
        if signature_page_committee(sig_pages, idx) != "exam" or not 0 <= idx < len(pages):
            continue
        printed = exam_page_advisory_heading_en(pages[idx])
        if not printed:
            continue
        kind_name = _DOC_TYPE_TEMPLATE_EN.get(doc_type or "") or _doc_type_template_en(
            _COMMITTEE_HEADING_EN.match(printed).group(1))
        want = f"{kind_name} Examination Committee"
        rep.add("RED", "front_matter", f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                f'หัวข้อรายชื่อกรรมการเขียนว่า "{printed}"',
                f'หน้าลงนาม 2 เป็นหน้าของคณะกรรมการสอบ หัวข้อต้องเป็น "{want}"',
                f'แก้หัวข้อบนหน้านี้เป็น "{want}"', "FRONT.COMMITTEE",
                notice=committee_heading_examples(f"{kind_name} Advisory Committee", want))


_EXAM_HEADING_TH = re.compile(r'^\s*คณะกรรมการ\s*สอบ\s*')


def advisory_page_exam_heading(page_text):
    """หัวข้อชุดกรรมการสอบที่หน้าที่ปรึกษาจริงพิมพ์ไว้ — '' ถ้าไม่ใช่กรณีนี้ (อัปเดต 2.9 ด้านกลับของ 1.21.3 / 2.6)

    เจ้าของ 29 ธ.ค. 2569 "ถ้าเขียนชื่อชุดกรรมการผิด แดง" · หน้าที่ปรึกษาจริง:
      - อังกฤษ = มีบรรทัดป้ายบทบาท "Major Advisor" ทั้งบรรทัด และไม่มีบรรทัด "Chair" → หัวข้อ "<ประเภท> Examination Committee(s)"
      - ไทย = มีบทบาท "อาจารย์ที่ปรึกษาหลัก" และไม่มี "ประธานคณะกรรมการ"/"ประธานกรรมการ" (_EXAM_CHAIR_TH ไม่นับ
        "ประธานหลักสูตร" "ประธานคณะกรรมการบริหารหลักสูตร" ช่องล่างขวา) → หัวข้อขึ้นด้วย "คณะกรรมการสอบ"
    หน้าที่สลับกันทั้งหน้า (หน้ากรรมการสอบจริงอยู่ตำแหน่งหน้า 1) ไม่ใช่กรณีนี้ — ยังเป็นรายการม่วง "อาจสลับหน้ากัน" แบบเดิม
    """
    lines = (page_text or "").splitlines()
    keys = {norm(line) for line in lines}
    if keys & _ADVISOR_ROLE_EN and not keys & _EXAM_CHAIR_EN:
        for line in lines:
            match = _COMMITTEE_HEADING_EN.match(line)
            if match and match.group(2).upper() == "EXAMINATION":
                return soft(line).strip()
    nl = norm(page_text)
    if norm("อาจารย์ที่ปรึกษาหลัก") in nl and not _EXAM_CHAIR_TH.search(nl):
        for line in lines:
            if _EXAM_HEADING_TH.match(line):
                return soft(line).strip()
    return ""


def _signature_headings_want(printed, doc_type):
    """(หัวข้อหน้าลงนาม 1, หัวข้อหน้าลงนาม 2) ที่ถูก จากหัวข้อชุดกรรมการสอบที่พิมพ์ไว้บนหน้า 1

    ประเภทเล่มตามค่าอนุมัติ (ไม่รู้ = คำที่พิมพ์ในหัวข้อ) · อังกฤษเอกพจน์ "Committee" ตามเจ้าของ
    """
    match = _COMMITTEE_HEADING_EN.match(printed)
    if match:
        kind_name = _DOC_TYPE_TEMPLATE_EN.get(doc_type or "") or _doc_type_template_en(match.group(1))
        return f"{kind_name} Advisory Committee", f"{kind_name} Examination Committee"
    kind_name = DOC_TYPE_NAME_TH.get(doc_type or "", "") or _EXAM_HEADING_TH.sub("", printed).strip()
    return f"คณะกรรมการที่ปรึกษา{kind_name}", f"คณะกรรมการสอบ{kind_name}"


def committee_heading_examples(page_one, page_two):
    """บรรทัด "ตัวอย่างที่ถูก" ของข้อแดงหัวข้อผิดชุดทุกข้อ (อัปเดต 2.9 เจ้าของ 29 ธ.ค. 2569 "ผิดชุดและมี s ด้วย แดง ชุดที่ผิด
    และให้ ตัวอย่างที่ถูกทั้งสองหน้า (แบบไม่มี s)")

    ใส่ใน notice ของข้อ — ข้อความสรุป (และช่องรายละเอียดในชีทที่มาจากข้อความเดียวกัน) พิมพ์ต่อจากบรรทัด "ต้องแก้เป็น"
    ทีละบรรทัด การ์ดบนหน้ารายงานแสดงใต้ข้อ · ผิดทั้งสองหน้า = สองข้อ แต่ละข้อมีตัวอย่างครบ อ่านจบในตัว
    """
    return f'ตัวอย่างที่ถูก\n- หน้าลงนาม 1: "{page_one}"\n- หน้าลงนาม 2: "{page_two}"'


def _report_advisory_page_exam_heading(rep, sig_pages, pages, page_ref, doc_type):
    """หน้าลงนาม 1 (ยึดลำดับหน้า) ที่เป็นหน้าที่ปรึกษาจริงแต่หัวข้อพิมพ์ชุดกรรมการสอบ = แดง FRONT.COMMITTEE (อัปเดต 2.9)

    ด้านกลับของกฎหน้าลงนาม 2 (ไทย 1.21.3 · อังกฤษ 2.6) ถ้อยคำแบบเดียวกัน · หน้าที่ข้อความอ่านเชื่อไม่ได้ไม่ตัดสิน ·
    ขั้นที่ 1 ข้อนี้ขึ้นใต้กล่อง บฑ.1 (_signature_box_checks เรียกผ่าน _report_exam_page_advisory_heading)
    """
    for idx in sig_pages[:2]:
        if signature_page_committee(sig_pages, idx) != "advisory" or not 0 <= idx < len(pages):
            continue
        if _has_read_defect(pages[idx]):
            continue
        printed = advisory_page_exam_heading(pages[idx])
        if not printed:
            continue
        want, other = _signature_headings_want(printed, doc_type)
        rep.add("RED", "front_matter", f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                f'หัวข้อรายชื่อกรรมการเขียนว่า "{printed}"',
                f'หน้าลงนาม 1 เป็นหน้าของคณะกรรมการที่ปรึกษา หัวข้อต้องเป็น "{want}"',
                f'แก้หัวข้อบนหน้านี้เป็น "{want}"', "FRONT.COMMITTEE", notice=committee_heading_examples(want, other))


def _signature_pages_location(sig_pages, idxs, page_ref):
    """ตำแหน่งของข้อที่เกิดบนหน้าลงนามหลายหน้า — "หน้าลงนาม 1 และ 2 (หน้า i, ii)" · หน้าเดียว = "หน้าลงนาม 1 (หน้า i)" """
    if len(idxs) == 1:
        return f"{signature_page_position(sig_pages, idxs[0])} ({page_ref(idxs[0])})"
    numbers = [signature_page_position(sig_pages, i).split()[-1] for i in idxs]
    refs = [page_ref(i) for i in idxs]
    if all(r.startswith("หน้า ") for r in refs):
        refs = ["หน้า " + ", ".join(r[len("หน้า "):] for r in refs)]
    return f"หน้าลงนาม {' และ '.join(numbers)} ({', '.join(refs)})"


STUDENT_SLOT_FOUND = "ช่องลงนามของนักศึกษาอยู่ฝั่งขวา ต้องอยู่ฝั่งซ้าย"
# อัปเดต 2.10: ข้อแดงนี้คือเรื่องเดียวกับเช็กลิสต์โครงสร้างหน้าลงนามข้อ (7) — คีย์บนข้อ (ดู without_staff_duplicates)
LAYOUT_ITEM_KEY = "layout_item"
STUDENT_SLOT_ITEM = 7
STUDENT_SLOT_FIX = "ต้องย้ายช่องนักศึกษาไปช่องซ้ายบนสุด และเลื่อนรายชื่ออาจารย์ฝั่งขวาขึ้น ให้คนแรกอยู่แถวเดียวกับนักศึกษา"


def student_slot_pages(pdf_path, sig_pages, pages, student_names=(), skip=()):
    """หน้าลงนามที่นักศึกษาอยู่ช่องขวาบนสุดและฝั่งซ้ายไม่มีนักศึกษา (อัปเดต 2.9) — หน้าอ่านไม่ได้/ฟอนต์เพี้ยน/สแกน ไม่ฟันธง"""
    hits = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for idx in sig_pages[:2]:
                if idx in skip or not 0 <= idx < min(len(pdf.pages), len(pages)) or _has_read_defect(pages[idx]):
                    continue
                if signature_student_placement(pdf.pages[idx], student_names) == "right":
                    hits.append(idx)
    except Exception:
        return []
    return hits


def _report_student_slot(rep, pdf_path, sig_pages, pages, page_ref, student_names=(), skip=()):
    """นักศึกษาอยู่ผิดช่อง = แดง FRONT.COMMITTEE ข้อเดียวต่อเล่ม (อัปเดต 2.9 เจ้าของ 29 ธ.ค. 2569 เลือก "แดง" ตามร่าง)

    ตำแหน่ง "หน้าลงนาม 1 และ 2 (หน้า i, ii)" (หน้าเดียว = หน้านั้น) · ตัวรู้จักช่องนักศึกษาตัวเดียวกับการนับอาจารย์
    ถ้อยคำ "แก้" ของเจ้าของอยู่บรรทัดที่ควรเป็น (ข้อความสรุปพิมพ์ทั้งประโยค)
    """
    hits = student_slot_pages(pdf_path, sig_pages, pages, student_names, skip)
    if hits:
        before = {zone: len(issues) for zone, issues in rep.zones.items()}
        rep.add("RED", "front_matter", _signature_pages_location(sig_pages, hits, page_ref),
                STUDENT_SLOT_FOUND, STUDENT_SLOT_FIX, "", "FRONT.COMMITTEE")
        # อัปเดต 2.10: ป้ายติดข้อที่ระบบสร้าง (ไม่ใช่ถ้อยคำ — ถ้อยคำแก้ได้ที่หน้า /rules) ให้หาเจอเมื่อเจ้าหน้าที่ตอบเช็กลิสต์ข้อ (7)
        for zone, issues in rep.zones.items():
            for issue in issues[before.get(zone, 0):]:
                issue[LAYOUT_ITEM_KEY] = STUDENT_SLOT_ITEM


def _report_committee_heading_plural(rep, sig_pages, pages, page_ref, skip=()):
    """หัวข้อคณะกรรมการบนหน้าลงนามเล่มอังกฤษพิมพ์ "Committees" = เหลือง ข้อเดียวต่อเล่ม (อัปเดต 2.6 เจ้าของ "แจ้งเป็นสีเหลือง")

    template ทางการทั้ง 12 ไฟล์พิมพ์พหูพจน์ แต่เจ้าของเลือกเอกพจน์ — อย่าแก้กลับ · หน้าที่ติดแดงข้อหัวข้อผิดชุดแล้วไม่นับซ้ำ
    (ข้อนั้นบอกหัวข้อที่ถูกทั้งบรรทัด): หน้าลงนาม 2 = _report_exam_page_advisory_heading_en (2.6) ·
    หน้าลงนาม 1 = _report_advisory_page_exam_heading (2.9 เจ้าของ "ผิดชุดและมี s ด้วย แดง ชุดที่ผิด") ·
    สียังเหลือง (2.9 เจ้าของ 29 ธ.ค. 2569 "ต่างแค่ s บนหน้าลงนาม 1 = เหลือง") · skip = หน้าที่อ่านข้อความเชื่อไม่ได้
    """
    hits = []
    for idx in sig_pages[:2]:
        if idx in skip or not 0 <= idx < len(pages) or _has_read_defect(pages[idx]):
            continue
        if signature_page_committee(sig_pages, idx) == "exam" and exam_page_advisory_heading_en(pages[idx]):
            continue
        if signature_page_committee(sig_pages, idx) == "advisory" and advisory_page_exam_heading(pages[idx]):
            continue
        for line in pages[idx].splitlines():
            match = _COMMITTEE_HEADING_EN.match(line)
            if match and match.group(3).upper() == "COMMITTEES":
                hits.append((idx, soft(line).strip()))
                break
    if not hits:
        return
    found = "หัวข้อรายชื่อกรรมการเขียนว่า " + " และ ".join(f'"{printed}"' for _idx, printed in hits)
    rep.add(COMMITTEE_HEADING_PLURAL_ZONE, "front_matter",
            _signature_pages_location(sig_pages, [idx for idx, _printed in hits], page_ref), found,
            'ต้องใช้ "Committee" ไม่มี s', 'แก้ "Committees" เป็น "Committee"', "FRONT.COMMITTEE_HEADING_PLURAL")


# ---------- บรรทัดประเภทเล่มเหนือชื่อเรื่องบนหน้าลงนาม (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569) ----------
# template ทั้ง 18 ไฟล์ส่วนนำ: หน้าลงนามทั้งสองหน้าขึ้นด้วยสองบรรทัดเหนือชื่อเรื่อง — "Thesis/Thematic paper/Independent study" +
# "entitled" · ไทย "วิทยานิพนธ์/สารนิพนธ์/การค้นคว้าอิสระ" + "เรื่อง" · เล่มจริงที่สองบรรทัดนี้เลื่อนไปอยู่ท้ายหน้าก่อน
_SIG_TYPE_NEAR = 0.7            # บรรทัดสั้นที่ใกล้คำประเภท/entitled เท่านี้ = สะกดผิด — นับว่ามี (กฎ B) · แจ้งสะกดผิด (2.7)
_SIG_TYPE_SHORT = 24
_SIG_TYPE_MERGED_SHORT = 32


def _sig_type_merged():
    """คำรวม "Thesis entitled" บรรทัดเดียว (norm) — _SIG_DOC_TYPES ประกาศไว้ท้ายโมดูล จึงสร้างตอนเรียก"""
    return {t + e for t in _SIG_DOC_TYPES for e in _SIG_ENTITLED}


def _sig_near(key, words):
    return max(difflib.SequenceMatcher(None, key, w, autojunk=False).ratio() for w in words)


def _sig_line_guess(key):
    """บรรทัดเหนือชื่อเรื่องนี้คือบรรทัดไหน → ("type" / "entitled" / "both", ตรงเป๊ะไหม) หรือ None = ไม่ใช่

    ตรงเป๊ะหลัง norm (ตัวพิมพ์ ช่องว่าง วรรณยุกต์/สระที่ตัวอ่านทำหายไม่นับ) · ไม่ตรงแต่ใกล้ (_SIG_TYPE_NEAR) = สะกดผิด
    บรรทัดสั้นเทียบคำประเภทกับ entitled แยกกัน · บรรทัดรวม "Thesis entitled" ที่สะกดผิด (อัปเดต 2.7) เทียบกับคำรวม — เลือกที่ใกล้สุด
    """
    if not key:
        return None
    if key in _SIG_DOC_TYPES:
        return "type", True
    if key in _SIG_ENTITLED:
        return "entitled", True
    merged = _sig_type_merged()
    if key in merged:
        return "both", True
    scores = []
    if len(key) <= _SIG_TYPE_SHORT:
        scores += [(_sig_near(key, _SIG_DOC_TYPES), "type"), (_sig_near(key, _SIG_ENTITLED), "entitled")]
    if len(key) <= _SIG_TYPE_MERGED_SHORT:
        scores.append((_sig_near(key, merged), "both"))
    best = max(scores, default=(0, ""))
    return (best[1], False) if best[0] >= _SIG_TYPE_NEAR else None


def _sig_type_line_kinds(key):
    """บรรทัดนี้เป็นบรรทัดไหนเหนือชื่อเรื่อง → {"type", "entitled"} (บรรทัดรวม "Thesis entitled" ได้ทั้งสอง) · สะกดผิดนับด้วย

    สะกดผิดนับว่า "มี" — กฎ B ไม่แจ้งว่าขาด ข้อสะกดผิดเป็นของ _report_signature_type_spelling (2.7) ไม่ซ้ำเรื่องเดียวกัน
    """
    guess = _sig_line_guess(key)
    if not guess:
        return set()
    return {"type", "entitled"} if guess[0] == "both" else {guess[0]}


def signature_type_lines_missing(page_text):
    """บรรทัดเหนือชื่อเรื่องที่หน้าลงนามนี้ไม่มี → (["type"] / ["entitled"] / ทั้งสอง, เล่มไทยไหม) หรือ None = ไม่ฟ้อง

    ดูทุกบรรทัดก่อนประโยครับรอง ("was submitted…"/"ได้รับการพิจารณา…") — บรรทัดเลขหน้า/หัวกระดาษด้านบนจึงไม่ทำให้พลาด ·
    ไม่มีประโยครับรอง หรือไม่มีชื่อเรื่องก่อนประโยค = อ่านโครงหน้าไม่ได้ ไม่ฟ้อง · บรรทัดที่พิมพ์ประเภทผิด (FORM.DOC_TYPE แจ้ง)
    หรือสะกดผิด นับว่ามีบรรทัดนั้น
    """
    keys = [norm(line) for line in (page_text or "").splitlines() if line.strip()]
    sub = next((i for i, k in enumerate(keys) if k.startswith(_SIG_SUBMITTED)), None)
    if sub is None:
        return None
    above = [k for k in keys[:sub] if not _SIG_LABEL_LINE.match(k)]
    present = set().union(*(_sig_type_line_kinds(k) for k in above)) if above else set()
    title = [k for k in above if not _sig_type_line_kinds(k)]
    missing = [kind for kind in ("type", "entitled") if kind not in present]
    if not missing or not title:
        return None
    return missing, keys[sub].startswith(norm("ได้รับการพิจารณา"))


# บรรทัดเลขหน้าบนหน้าลงนาม (หลัง norm: i/ii → I/II · ก/ข · เลขอารบิก) — ไม่นับเป็นชื่อเรื่อง
_SIG_LABEL_LINE = re.compile(r"^(?:[IVX]{1,6}|[ก-ฮ]|\d{1,3})$")


def _report_signature_type_lines(rep, sig_pages, pages, page_ref, doc_type, skip=()):
    """หน้าลงนามที่ไม่มีบรรทัดประเภทเล่ม / "entitled" เหนือชื่อเรื่อง = แดง (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569)

    ทั้งสองหน้า ทั้งเล่มไทยและอังกฤษ · บรรทัดที่เลื่อนไปอยู่ท้ายหน้าลงนามก่อนหน้า บอกในวงเล็บ ไม่แจ้งเป็นอีกข้อ ·
    ไม่รู้ประเภทเล่ม (ไม่มีข้อมูลอนุมัติ และไม่มีคำประเภทบนหน้า) แล้วขาดบรรทัดประเภท = ไม่ฟ้อง · skip = หน้าที่อ่านข้อความเชื่อไม่ได้
    """
    for k, idx in enumerate(sig_pages[:2]):
        if idx in skip or not 0 <= idx < len(pages) or _has_read_defect(pages[idx]):
            continue
        hit = signature_type_lines_missing(pages[idx])
        if not hit:
            continue
        missing, thai = hit
        printed = [t for t, _word in doc_types_printed(pages[idx])]
        kind = doc_type or (printed[0] if printed else "")
        if "type" in missing and kind not in DOC_TYPE_NAME_TH:
            continue
        words = {"type": (DOC_TYPE_NAME_TH if thai else _DOC_TYPE_TEMPLATE_EN).get(kind, ""),
                 "entitled": "เรื่อง" if thai else "entitled"}
        names = " และ ".join(f'"{words[m]}"' for m in missing)
        moved = False
        if k == 1 and 0 <= sig_pages[0] < len(pages):
            # บรรทัดที่ตกไปท้ายหน้าลงนาม 1 (3 บรรทัดสุดท้าย) ต้องเป็นคำเดียวกันทุกตัว — ท้ายหน้าพิมพ์ประเภทอื่น = ไม่บอกวงเล็บ
            # (คำว่า "ย้าย … จากท้ายหน้า i" จะไม่จริง) · ประเภทผิดบนหน้า i นั้น FORM.DOC_TYPE แจ้งอยู่แล้ว
            # หน้า i ไม่มีเลขหน้าพิมพ์ ("หน้าไม่ระบุเลข …") = ไม่บอกวงเล็บ ใช้วิธีแก้แบบ "พิมพ์ …"
            tail = [norm(line) for line in pages[sig_pages[0]].splitlines() if line.strip()][-3:]
            moved = page_ref(sig_pages[0]).startswith("หน้า ") and all(norm(words[m]) in tail for m in missing)
        # page_ref(...) อยู่ในข้อความตรง ๆ — หน้ากฎอ่านช่องนี้เป็น "หน้า" แสดงแบบมีวงเล็บได้
        found = f"ไม่มีข้อความ {names} เหนือชื่อเรื่อง" + (f" (พบอยู่ท้าย{page_ref(sig_pages[0])})" if moved else "")
        fix = (f"ย้าย {names} จากท้าย{page_ref(sig_pages[0])} ขึ้นมาไว้เหนือชื่อเรื่องของหน้านี้" if moved
               else f"พิมพ์ {names} ไว้เหนือชื่อเรื่องของหน้านี้ ตาม template")
        rep.add(SIGNATURE_TYPE_LINES_ZONE, "front_matter",
                f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})", found,
                "ต้องอยู่บรรทัดบนสุดของหน้านี้ ตาม template", fix, "FRONT.SIGNATURE_TYPE_LINES")


# ---------- บรรทัดประเภทเล่ม / "entitled" ที่สะกดผิด (อัปเดต 2.7 เจ้าของอนุมัติ 28 ธ.ค. 2569 "แดง ทำเป็น 2.7") ----------
# 2.6 นับบรรทัดสะกดผิด ("Thematc paper" "Theses" "entilted") ว่ามี กฎ B จึงไม่แจ้ง และ doc_types_printed ไม่อ่านคำสะกดผิด
# (FORM.DOC_TYPE ไม่เห็น) — ไม่มีข้อไหนแจ้งเลย · ตอนนี้แจ้งแดงหน้าละข้อ
# ความเหมือน 0.7 เดิมใช้แค่ "ไม่แจ้ง" ตอนนี้ทำให้เกิดแดง จึงตัดสินด้วยตำแหน่งด้วย: บรรทัดแรกหลังเลขหน้า (และบรรทัดที่สองเมื่อคู่กับ
# บรรทัดประเภท) เท่านั้น ไม่ดูบรรทัดในชื่อเรื่อง ("HYPOTHESIS" "SYNTHESIS" ใกล้ THESIS · "เครื่อง…" ใกล้ เรื่อง)


def signature_type_lines_misspelt(page_text, titles=()):
    """บรรทัดเหนือชื่อเรื่องที่สะกดผิด → ([(คำที่พิมพ์, "type"/"entitled"/"both", key)], เล่มไทยไหม) หรือ None = ไม่แจ้ง

    ดูเฉพาะบรรทัดแรกหลังเลขหน้า (ต้องเป็นบรรทัดประเภท / entitled / บรรทัดรวม ไม่งั้นไม่ตัดสิน เช่น มีหัวกระดาษ) และบรรทัดที่สอง
    เมื่อบรรทัดแรกเป็นบรรทัดประเภท · สองบรรทัดที่คู่กันยืนยันตำแหน่งกันเอง · บรรทัดเดี่ยว (อีกบรรทัดขาด — กฎ B แจ้ง) อาจเป็น
    บรรทัดแรกของชื่อเรื่อง จึงแจ้งเมื่อรู้ชื่อเรื่อง (titles = norm ของชื่อเรื่องที่อนุมัติ / บนหน้าปก) และบรรทัดนั้นไม่อยู่ในชื่อเรื่องเท่านั้น ·
    บรรทัดที่อยู่ในชื่อเรื่องไม่แจ้งเสมอ (คู่กันก็ตาม — "วิทยานิพนธ์" + บรรทัดแรกของชื่อเรื่อง "เครื่อง") · หน้าที่มีบรรทัดชนิดเดียวกันตรงเป๊ะอยู่แล้วไม่แจ้งชนิดนั้น · ต้องเหลือชื่อเรื่องหลังบรรทัดที่แจ้ง ·
    ไม่มีประโยครับรอง ("was submitted…"/"ได้รับการพิจารณา…") = ไม่ตัดสิน
    """
    rows = [(soft(line), norm(line)) for line in (page_text or "").splitlines() if line.strip()]
    sub = next((i for i, (_raw, key) in enumerate(rows) if key.startswith(_SIG_SUBMITTED)), None)
    if sub is None:
        return None
    above = [(raw, key) for raw, key in rows[:sub] if not _SIG_LABEL_LINE.match(key)]
    guesses = [_sig_line_guess(key) for _raw, key in above]
    if not guesses or not guesses[0]:
        return None
    exact = set()
    for guess in guesses:
        if guess and guess[1]:
            exact |= {"type", "entitled"} if guess[0] == "both" else {guess[0]}
    first, second = guesses[0], (guesses[1] if len(guesses) > 1 else None)
    paired = first[0] == "type" and bool(second) and second[0] == "entitled"
    used = 2 if paired else 1
    picks = [0] if not first[1] else []
    if paired and not second[1]:
        picks.append(1)
    lone = first[0] != "both" and not paired
    if lone and not titles:
        return None
    picks = [k for k in picks
             if not ({"type", "entitled"} if guesses[k][0] == "both" else {guesses[k][0]}) <= exact
             and not any(above[k][1] in title for title in titles)]
    if not picks or len(above) <= used:
        return None
    return ([(above[k][0], guesses[k][0], above[k][1]) for k in picks],
            rows[sub][1].startswith(norm("ได้รับการพิจารณา")))


def cover_title_key(cover_text):
    """ชื่อเรื่องบนหน้าปก (norm) — บรรทัดก่อนประโยคประเภทงาน "A THESIS SUBMITTED…" / "…นี้เป็นส่วนหนึ่ง…" (รวมชื่อผู้เขียน)

    ใช้ตัดบรรทัดในชื่อเรื่องออกจากข้อสะกดผิด (2.7) เมื่อไม่มีชื่อเรื่องที่อนุมัติ — หน้าปกพิมพ์ชื่อเรื่องเดียวกับหน้าลงนาม ·
    หาประโยคประเภทงานไม่เจอ = '' (ไม่เดาว่าบรรทัดไหนเป็นชื่อเรื่อง)
    """
    keys = [norm(line) for line in (cover_text or "").splitlines() if line.strip()]
    stop = next((i for i, k in enumerate(keys) if "SUBMITTED" in k or norm("เป็นส่วนหนึ่ง") in k), None)
    return "".join(keys[:stop]) if stop else ""


def _sig_type_word(key, thai, doc_type):
    """คำประเภทเล่มที่ถูกต้องตาม template — ประเภทที่อนุมัติ ไม่รู้ = ประเภทที่คำที่พิมพ์ใกล้ที่สุด ('' = ไม่รู้)"""
    names = DOC_TYPE_NAME_TH if thai else _DOC_TYPE_TEMPLATE_EN
    if doc_type:
        return names.get(doc_type, "")
    choices = {norm(names[t]): names[t] for t in ("THESIS", "THEMATIC PAPER", "INDEPENDENT STUDY")}
    return choices[max(choices, key=lambda w: difflib.SequenceMatcher(None, key, w, autojunk=False).ratio())]


def _report_signature_type_spelling(rep, sig_pages, pages, page_ref, doc_type, titles=(), skip=()):
    """บรรทัดประเภทเล่ม / "entitled" ("เรื่อง") เหนือชื่อเรื่องที่สะกดผิด = แดง หน้าละข้อ (อัปเดต 2.7 เจ้าของ 28 ธ.ค. 2569)

    ทั้งสองหน้า ไทยและอังกฤษ · คำที่ถูกตามประเภทที่อนุมัติ (ไม่มี = ประเภทที่พิมพ์ใกล้สุด) · ตัวพิมพ์/ช่องว่าง/วรรณยุกต์ที่ตัวอ่านทำหาย
    ไม่แจ้ง · บรรทัดที่ขาดเป็นของข้อ "ไม่มีข้อความ…" (กฎ B) · ประเภทผิดแต่สะกดถูกเป็นของ FORM.DOC_TYPE · skip = หน้าที่ฟอนต์เพี้ยน ·
    ถ้อยคำตามที่เจ้าของอนุมัติ ไม่ต่อท้ายจุดต่าง · ข้อความสรุปใช้ประโยค "ต้องแก้เป็น …" ทั้งประโยค (_corrected_value) จึงเก็บค่าได้ทั้งสองค่า
    """
    for idx in sig_pages[:2]:
        if idx in skip or not 0 <= idx < len(pages) or _has_read_defect(pages[idx]):
            continue
        hit = signature_type_lines_misspelt(pages[idx], titles)
        if not hit:
            continue
        lines, thai = hit
        entitled = "เรื่อง" if thai else "entitled"
        right = []
        for _printed, kind, key in lines:
            word = _sig_type_word(key, thai, doc_type) if kind != "entitled" else entitled
            right.append(word if kind != "both" else (f"{word}{entitled}" if thai else f"{word} {entitled}"))
        if not all(right):
            continue
        printed = [p for p, _kind, _key in lines] + [""]          # หน้าละไม่เกินสองบรรทัด (ประเภท / entitled)
        right.append("")
        rep.add(SIGNATURE_TYPE_LINES_ZONE, "front_matter",
                f"{signature_page_position(sig_pages, idx)} ({page_ref(idx)})",
                f'บรรทัดเหนือชื่อเรื่องเขียนว่า "{printed[0]}"' if len(lines) == 1
                else f'บรรทัดเหนือชื่อเรื่องเขียนว่า "{printed[0]}" และ "{printed[1]}"',
                f'ต้องแก้เป็น "{right[0]}"' if len(lines) == 1 else f'ต้องแก้เป็น "{right[0]}" และ "{right[1]}"',
                "", "FRONT.SIGNATURE_TYPE_LINES")


def _check_signature_heads_without_committees(rep, sig_pages, pages, pdf_path, page_ref, unit=""):
    """ตรวจตำแหน่งมุมล่างขวาของหน้าลงนาม 2 เมื่อไม่มีรายชื่อกรรมการจาก eThesis

    run_check เรียก _check_committees ก็ต่อเมื่อมีรายชื่อกรรมการ ไม่งั้นข้ามทั้งหน้าลงนามเงียบ ๆ รวมข้อ
    ตำแหน่งที่เป็นกฎของ template ล้วน (ดู comment ใน _check_committees: "ไม่ต้องมีรายชื่อจาก eThesis")
    ไฟล์ eThesis ไม่บังคับแนบ และอ่านพลาดได้ (เช่นแนบผิดหน้า) เล่มที่ตำแหน่งผิดจึงหลุดได้ทั้งที่ระบบมีข้อมูลพอ

    ตรวจเฉพาะข้อตำแหน่งข้อเดียว ข้ออื่นของหน้าลงนาม (ตัวพิมพ์ชื่อ คุณวุฒิ ฯลฯ) ยังทำงานเมื่อมีรายชื่อเท่านั้น
    เงื่อนไขเลือกหน้าต้องตรงกับใน _check_committees (หน้าลงนามลำดับที่สอง และหัวข้อบนหน้าไม่ขัด)
    """
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if not 0 <= idx < min(len(_pl.pages), len(pages)):
                    continue
                kind = signature_page_committee(sig_pages, idx)
                # ยึดลำดับหน้าเสมอ หัวข้อ/บทบาทบนหน้าไม่ทำให้ข้าม (อัปเดต 1.25.2 เจ้าของ "ต่อจากหน้าปกต้องเป็นหน้าลงนาม 1 เสมอ")
                if kind not in ("advisory", "exam"):
                    continue
                names = signature_student_names({}, pages)      # ช่องนักศึกษาที่ไม่มีป้าย (อัปเดต 2.9)
                bottom_text = (signature_committee_slots(_pl.pages[idx], names) if names
                               else signature_committee_slots(_pl.pages[idx]))[2]
                page_label = signature_page_position(sig_pages, idx)
                if kind == "advisory":
                    _check_programme_head_title(rep, bottom_text,
                                                f"{page_label} ประธานหลักสูตร ({page_ref(idx)})")
                else:
                    _check_faculty_head_title(rep, bottom_text,
                                              f"{page_label} คณบดีคณะ ({page_ref(idx)})", unit)
    except Exception:
        return


def _report_sig_placeholders(rep, found, loc):
    """ช่องกรรมการที่ไม่ได้ใช้ต้อง "เปลี่ยนสีตัวอักษรเป็นสีขาว" ไม่ใช่ลบทิ้ง

    เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้แจ้งแบบนี้ — ของเดิมบอกให้ "ลบข้อความตัวอย่างออกจาก
    ไฟล์" ซึ่งสวนทางกับคู่มือของบัณฑิตวิทยาลัยเอง ที่กำหนดว่ากรอบของ template ต้องคงไว้
    ตามที่ set มา (ใส่รายชื่อได้ฝั่งละ 6 รายชื่อ) แล้วช่องที่ไม่มีชื่อให้ถมด้วยสีขาว
    ถ้อยคำชุดเดียวกันอยู่ใน STAFF_CHECKS หัวข้อ "โครงสร้างหน้าลงนาม" อยู่แล้ว
    นักศึกษาที่ทำตามคำว่า "ลบ" จะได้กรอบตารางผิดจาก template แล้วโดนตีกลับอีกรอบ

    ข้อความที่ตรวจทั้งสี่แบบเป็นแถวชื่อกับแถวคุณวุฒิของช่องกรรมการที่ไม่ได้ใช้ทั้งหมด
    (ดู _SIG_LEFTOVER_PLACEHOLDERS) จึงใช้ถ้อยคำเดียวกันได้ทุกแบบ — เล่มไทยเจอ
    "ตำแหน่งทางวิชาการและชื่อ นามสกุล" / "คุณวุฒิ (ระบุสาขาวิชา)" ส่วนเล่มอังกฤษเจอ
    "Academic rank First Name Last name" / "Degree (Subject)" วิธีแก้อันเดียวกัน

    ถ้อยคำจบแค่ "เปลี่ยนสีตัวอักษรเป็นสีขาว" ตามที่เจ้าหน้าที่สั่ง (ก.ย. 2569) — เคยต่อท้าย
    ว่า "ไม่ใช่ลบบรรทัดออก" แล้วถูกสั่งให้ตัดออก บรรทัดนี้อยู่ในข้อความที่คัดลอกส่งนักศึกษา
    ยิ่งสั้นยิ่งอ่านจบ ส่วนเหตุผลเรื่องกรอบ template อยู่ในถ้อยคำของหัวข้อโครงสร้างหน้าลงนาม

    ยังเป็นส้มเพราะข้อความที่ไม่ใช่สีขาวอาจถูกกล่องทึบทับไว้อีกชั้น ระบบยืนยันเองไม่ได้
    """
    if not found:
        return
    rep.add("ORANGE", "front_matter", loc,
            "พบข้อความตัวอย่างของ template ค้างอยู่ในตารางลายเซ็น: "
            + ", ".join(f'"{label}"' for label in found),
            "ช่องกรรมการที่ไม่ได้ใช้ต้องเปลี่ยนสีตัวอักษรเป็นสีขาว",
            "ตรวจว่าข้อความนี้มองเห็นบนหน้ากระดาษหรือไม่ "
            "ถ้าเห็นให้เปลี่ยนสีตัวอักษรของช่องที่ไม่ได้ใช้เป็นสีขาว",
            "FRONT.COMMITTEE")


def _report_missing_abstract_language(rep, has_en, has_th, en_loc="", th_loc=""):
    """เล่มหลักสูตรไทยต้องมีบทคัดย่อทั้งไทยและอังกฤษ — ขาดภาษาไหนต้องบอกให้ชัด

    นโยบายเจ้าหน้าที่ (ส.ค. 2569): *"เวลาตรวจสอบเล่มของหลักสูตรไทย แล้วไม่พบว่ามี
    บทคัดย่อเป็นไปตามที่กำหนด คือทั้งไทยและอังกฤษ ให้แจ้งว่าบทคัดย่อไม่ครบถ้วน
    ขาดอะไรไป แจ้ง"*

    เดิมพิมพ์สภาพภายในระบบดิบ ๆ ว่า "พบบทคัดย่อ: EN=False, TH=True" ซึ่งเจ้าหน้าที่
    ต้องมาแปลเองว่าขาดภาษาไหน และไม่ได้บอกด้วยว่าอันที่มีอยู่อยู่หน้าไหน
    """
    if has_en and has_th:
        return
    missing = ([] if has_th else ["ภาษาไทย"]) + ([] if has_en else ["ภาษาอังกฤษ"])
    found = []
    if has_th:
        found.append(f"ภาษาไทย ({th_loc})" if th_loc else "ภาษาไทย")
    if has_en:
        found.append(f"ภาษาอังกฤษ ({en_loc})" if en_loc else "ภาษาอังกฤษ")
    detail = "บทคัดย่อไม่ครบถ้วน ขาดบทคัดย่อ" + "และ".join(missing)
    if found:
        detail += " (พบเฉพาะบทคัดย่อ" + "และ".join(found) + ")"
    rep.add("RED", "front_matter", "บทคัดย่อ", detail,
            "เล่มหลักสูตรไทยต้องมีบทคัดย่อทั้งภาษาไทยและภาษาอังกฤษ",
            "เพิ่มบทคัดย่อ" + "และ".join(missing), "FRONT.ABSTRACT")


def _check_committees(rep, committees, sig_pages, pages, pdf_path, page_ref,
                      program_language, A, page_labels=None):
    """ตรวจกรรมการบนหน้าลงนามทั้งสองหน้า (ตามกริดตายตัวของ template)

    หน้าไหนเป็นของใครยึดเลขหน้าก่อน (i/ก = ที่ปรึกษา, ii/ข = กรรมการสอบ)

    ตรวจ **จำนวน** รายชื่อเทียบกับฟอร์มต้นทางของหน้านั้น (บฑ.1 / บฑ.2) เท่านั้น
    ไม่เทียบชื่อทั้งเล่มไทยและเล่มอังกฤษ (ดู _report_committee_count) รายชื่อตามฟอร์ม
    พิมพ์ไว้ในรายการสีม่วงให้เจ้าหน้าที่ทานเอง

    กฎรูปแบบยังตรวจตามเดิม (เป็นกฎของ template ไม่ใช่การเทียบชื่อ):
      ตัวพิมพ์ของชื่อ, ข้อความตัวอย่างที่ค้างอยู่, คุณวุฒิใต้ชื่อต้องมี, ชื่อสาขา/คณะ
    คืน True ถ้าตรวจได้ (อ่านตารางเจอ) — ไม่งั้น False (ให้เจ้าหน้าที่ตรวจเอง)
    """
    page_labels = page_labels or {}
    english_book = program_language in ("international", "thai_english")

    # อ่านตารางลายเซ็นของหน้าลงนามด้วย geometry (เปิดไฟล์เฉพาะ 2 หน้า)
    slots, leftover = {}, {}
    student_names = signature_student_names(A, pages)      # ช่องนักศึกษาที่ไม่มีป้าย (อัปเดต 2.9)
    try:
        with pdfplumber.open(pdf_path) as _pl:
            for idx in sig_pages[:2]:
                if 0 <= idx < len(_pl.pages):
                    slots[idx] = (signature_committee_slots(_pl.pages[idx], student_names) if student_names
                                  else signature_committee_slots(_pl.pages[idx]))
                    leftover[idx] = sig_visible_placeholders(_pl.pages[idx])
    except Exception:
        return False
    if not slots:
        return False

    handled_any = False
    for idx in sig_pages[:2]:
        if idx not in slots or idx >= len(pages):
            continue
        # ชุดรายชื่อ (และฟอร์มต้นทาง) มาจากลำดับหน้า ไม่ใช่หัวข้อบนหน้า
        kind = signature_page_committee(sig_pages, idx)
        expected = committees.get(kind, []) if kind else []
        # หัวข้อบนหน้ายังอ่านไว้ เพื่อเตือนเมื่อ "ขัดกับลำดับหน้า" (เช่น สลับสองหน้ากัน)
        # ต้องอ่านจาก "หัวข้อบนหน้า" ล้วน ๆ ไม่ใช่ signature_page_kind ซึ่งดูเลขหน้าก่อน
        # (เลขหน้ามักถูกอยู่แล้ว จึงกลบความขัดแย้งของหัวข้อจนตรวจไม่เจอ)
        heading_kind = _committee_page_kind(pages[idx])
        members, member_quals, bottom_text, member_raw = slots[idx]
        # เรียกตามลำดับหน้าเสมอ ไม่เรียกตามบทบาท ("หน้าอาจารย์ที่ปรึกษา") เพราะ
        # กฎอื่นบนหน้าเดียวกันเรียกว่า "หน้าลงนาม 1" อยู่แล้ว ถ้าเรียกคนละแบบ
        # เจ้าหน้าที่จะนึกว่าเป็นคนละหน้า — บทบาทของหน้าอยู่ในข้อความอยู่แล้ว
        # (ข้อฟ้องบอกว่าเทียบกับ บฑ.1 หรือ บฑ.2 ซึ่งบอกบทบาทในตัว)
        page_label = signature_page_position(sig_pages, idx)
        loc = f"{page_label} ({page_ref(idx)})"
        # ตัวพิมพ์ของชื่อกรรมการ — เจ้าหน้าที่สั่งให้เอากลับมา (ก.ย. 2569) พร้อมกับ
        # ตัดคุณวุฒิท้ายชื่อออกก่อน ซึ่งเป็นสาเหตุที่กฎนี้เคยถูกถอดออกทั้งกฎ
        _report_committee_name_case(rep, members, loc)
        # บอกเจ้าหน้าที่ว่าระบบเอา "อะไร" ไปเทียบ — เวลาระบบอ่านหน้าเพี้ยนจะเห็นทันที
        # ว่าเพี้ยนตรงไหน แทนที่จะเห็นแต่ผลตัดสินแล้วเดาไม่ออกว่าทำไมถึงฟ้อง
        read_names = committee_name_list(members)
        rep.add_info("front_matter", f"รายชื่อที่ระบบอ่านได้จาก{page_label}",
                     "  ".join(f'{k}. {n}' for k, n in enumerate(read_names, start=1))
                     or "ระบบอ่านรายชื่อบนหน้านี้ไม่ได้")
        # หัวข้อบนหน้าขัดกับลำดับหน้า = อาจสลับสองหน้ากัน ระบบยังเทียบตามลำดับ
        # (ตามกติกา) แต่ต้องบอกออกไป ไม่งั้นข้อฟ้อง "รายชื่อไม่ครบ" ที่ตามมาจะดู
        # เหมือนเล่มขาดคน ทั้งที่ของจริงคือสลับหน้ากัน ซึ่งแก้คนละอย่างกัน
        #
        # ลงเป็น "รายการสีม่วง" ไม่ใช่ข้อฟ้องสีส้ม ตามที่เจ้าหน้าที่กำหนด ส.ค. 2569
        # ("เอาเป็นสีม่วงไหม เพราะแบบนั้นต้องตรวจตาอยู่แล้ว") — และเพราะสีส้มจะหลุด
        # เข้าใบสั่งแก้ที่ส่งให้นักศึกษาโดยปริยาย
        if kind and heading_kind and heading_kind != kind:
            rep.add_human(loc,
                          "หัวข้อบนหน้านี้ไม่ตรงกับลำดับหน้า อาจสลับหน้ากัน "
                          "ระบบเทียบตามลำดับหน้าไว้ก่อน โปรดตรวจว่าหน้าลงนาม 1 "
                          "เป็นคณะกรรมการที่ปรึกษา และหน้าลงนาม 2 เป็นคณะกรรมการสอบ",
                          "UNCERTAIN.REVIEW")
        # ตำแหน่งมุมล่างขวาของหน้าลงนาม 2 เป็นกฎของ template ไม่ต้องมีรายชื่อจาก eThesis จึงตรวจก่อนบรรทัดข้ามข้างล่าง
        # ยึดลำดับหน้าเสมอ หัวข้อบนหน้าไม่ทำให้ข้าม (อัปเดต 1.25.2 เจ้าของ 3 ธ.ค. 2569 "คุณต้องรู้สิต่อจากหน้าปกต้องเป็น
        # หน้าลงนาม 1 เสมอ" — เดิมหัวข้อที่ขัดลำดับหน้าทำให้ข้ามข้อนี้ เล่มจริงช่องประธานหลักสูตรเป็นช่องคณบดีจึงหลุด)
        head_wrong = False
        if kind == "exam":
            _check_faculty_head_title(rep, bottom_text, f"{page_label} คณบดีคณะ ({page_ref(idx)})",
                                      A.get("faculty", ""))
        # ตำแหน่งช่องล่างขวาของหน้าลงนาม 1 ก็เป็นกฎของ template เหมือนกัน (เจ้าของ 16 พ.ย. 2569)
        if kind == "advisory":
            head_wrong = _check_programme_head_title(rep, bottom_text,
                                                     f"{page_label} ประธานหลักสูตร ({page_ref(idx)})")
        if not expected:
            continue
        handled_any = True
        _report_sig_placeholders(rep, leftover.get(idx) or [], loc)

        # นับจำนวนเทียบกับฟอร์มต้นทางของหน้านั้น (บฑ.1 / บฑ.2) ไม่เทียบชื่อ
        # นับได้ก็ต่อเมื่ออ่านตารางออกเป็นชื่อคนจริงทุกช่อง ไม่งั้นจำนวนก็เชื่อไม่ได้
        # (ตารางลายเซ็นอ่านพลาดได้หลายแบบ ดู committee_read_is_trustworthy)
        form = committee_source_form(kind)
        countable = committee_read_is_trustworthy(read_names)
        if countable:
            _report_committee_count(rep, expected, read_names, loc, form)
        # เทียบชื่อตรงตัวตามลำดับ (อัปเดต 1.24 เจ้าของ 3 ธ.ค. 2569 "เงื่อนไขครบไม่ครบ ก็ให้ไปแจ้งในหน้าสรุปผล" เลือกสีส้ม)
        # จำนวนไม่เท่า = ข้อแดงข้างบนอย่างเดียว · ตรงครบ = ไม่มีรายการสีม่วงให้ทานรายชื่อ (ไม่มีอะไรให้ทานแล้ว)
        compared, differ = compare_committee_names(read_names, expected)
        if compared == "order":
            rep.add("ORANGE", "front_matter", loc,
                    COMMITTEE_ORDER_FOUND.format(order=", ".join(map(str, differ)), form=form),
                    f"กรุณาตรวจสอบรายชื่อกับ {form} อีกครั้ง",
                    f"แก้รายชื่อให้ตรงตาม {form} ทั้งตัวสะกดและลำดับ", "FRONT.COMMITTEE")
        if compared != "match":
            _note_committee_reference(rep, expected, loc, form=form,
                                      status="compared" if compared == "order" else
                                      "counted" if countable else "unclear")

        # ---------- คุณวุฒิใต้ชื่อ: ไม่ตรวจเนื้อหา แต่ต้องมีทุกคน ----------
        # ตรวจเฉพาะช่องกรรมการจริง (1..N) — ช่องที่อ่านเพี้ยนถูกฟ้องเรื่องชื่อไปแล้ว
        for k in range(1, len(expected) + 1):
            if members.get(k) and not member_quals.get(k):
                rep.add("RED", "front_matter", loc,
                        f'ไม่พบคุณวุฒิใต้ชื่อกรรมการ "{members[k]}"',
                        "ใต้ชื่อกรรมการแต่ละคนต้องมีบรรทัดคุณวุฒิ (Degree)",
                        "เพิ่มบรรทัดคุณวุฒิใต้ชื่อกรรมการให้ครบทุกคน", "FRONT.COMMITTEE")

        # ช่องขวาหายทั้งช่อง = ข้อแดง _report_missing_signature_boxes แล้ว ไม่แจ้งส้มชื่อหลักสูตร/ชื่อคณะของช่องนั้นซ้ำ (อัปเดต 1.25)
        # ช่องประธานหลักสูตรใช้ตำแหน่งอื่น (แดงข้างบน) = ช่องเป็นของคนอื่นทั้งช่อง ไม่แจ้งส้มชื่อหลักสูตรซ้ำ (อัปเดต 1.25.2)
        if not head_wrong and not {"programme", "faculty"} & set(missing_signature_boxes(kind, pages[idx])):
            _check_signature_institution(
                rep, kind, bottom_text, A, english_book,
                f"{page_label} ", f" ({page_ref(idx)})")

    return handled_any

# ---------- ช่องลงนามแถวล่างที่หายไปทั้งช่อง (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569 "ถ้าหายไปเลยแบบนี้ แดงไปเลย") ----------
# เล่มจริงหน้าลงนาม 1 ไม่มีแถวล่างเลย (ไม่มีช่องคณบดีบัณฑิตวิทยาลัย มุมล่างซ้าย และช่องประธานหลักสูตร มุมล่างขวา)
# เกณฑ์ = คำตำแหน่งของช่องนั้นไม่มีเลยทั้งหน้า บนหน้าที่อ่านได้ (มีประโยค template ของหน้าลงนาม ไม่ใช่แผ่นสแกน)
# วัดเล่มจริง 45 เล่มที่มีหน้าลงนาม: หน้าลงนาม 1 ทุกเล่มมีคำ Dean/คณบดี 1 ที่ (ช่องซ้าย) + ตำแหน่งระดับหลักสูตร
# (ยกเว้นเล่มที่พิมพ์ "Director" ซึ่งกฎตำแหน่งเดิมแจ้งอยู่แล้ว) · เล่มที่ไม่มีทั้งสองคำมีเล่มเดียว = เล่มที่เจ้าของส่ง
SIG_BOX_NAMES = {"grad_dean": ("คณบดีบัณฑิตวิทยาลัย", "มุมล่างซ้าย"), "programme": ("ประธานหลักสูตร", "มุมล่างขวา"),
                 "faculty": ("คณบดีคณะ", "มุมล่างขวา")}
_SIG_DEAN_EN = re.compile(r'\bDean\b', re.I)
_SIG_OTHER_HEAD_EN = re.compile(r'\b(?:Director|President)\b', re.I)
_SIG_OTHER_HEAD_TH = ("ผู้อำนวยการ", "อธิการบดี", "ประธานหลักสูตร")


def missing_signature_boxes(kind, page_text):
    """ช่องลงนามแถวล่างที่หายไปทั้งช่องบนหน้าลงนาม — คืน tuple ของ "grad_dean" / "programme" / "faculty" (อัปเดต 1.25)

    kind = "advisory" (หน้าลงนาม 1) / "exam" (หน้าลงนาม 2) · หน้าที่ไม่มีประโยค template ของหน้าลงนาม (อ่านข้อความไม่ได้) = ()
    หน้าลงนาม 1: ช่องซ้ายเป็นคำ Dean/คณบดี ที่เดียวของหน้า · ช่องขวาเป็นตำแหน่งระดับหลักสูตร — ไม่มีตำแหน่งระดับหลักสูตร
    และไม่มีคำตำแหน่งอื่นเลย (Director/ผู้อำนวยการ ฯลฯ — ช่องที่ใช้ตำแหน่งผิดเป็นข้อของ _check_programme_head_title)
    และคำ Dean/คณบดี ไม่เกิน 1 ที่ = ช่องประธานหลักสูตรหายทั้งช่อง
    หน้าลงนาม 2: ไม่มีคำตำแหน่งเลยทั้งหน้า = หายทั้งสองช่อง · ไม่มี Dean/คณบดี แต่มีตำแหน่งอื่น = ช่องคณบดีบัณฑิตวิทยาลัยหาย ·
    มี Dean/คณบดี ที่เดียวบอกไม่ได้ว่าช่องไหนหาย (ช่องขวาใช้ "คณบดี" ได้ หรือเป็นตำแหน่งอื่น เช่นรองอธิการบดีของวิทยาเขต) = ไม่แจ้ง
    """
    text = page_text or ""
    squashed = norm(text)
    if not any(sentence in squashed for sentence in N_SIG_TEMPLATE_SENTENCES):
        return ()
    deans = len(_SIG_DEAN_EN.findall(text)) + squashed.count(norm("คณบดี"))
    others = (len(_SIG_OTHER_HEAD_EN.findall(text)) + sum(squashed.count(norm(w)) for w in _SIG_OTHER_HEAD_TH)
              + (1 if programme_head_title(text) else 0))
    missing = []
    if kind == "advisory":
        if not deans:
            missing.append("grad_dean")
        if not others and deans <= 1:
            missing.append("programme")
    elif kind == "exam":
        if not deans and not others:
            missing += ["grad_dean", "faculty"]
        elif not deans:
            missing.append("grad_dean")
    return tuple(missing)


def _report_missing_signature_boxes(rep, sig_pages, pages, page_ref):
    """แดง FRONT.COMMITTEE หน้าละข้อ — หายสองช่องบนหน้าเดียวกัน = ข้อเดียวบอกทั้งสองช่อง (อัปเดต 1.25)

    ตำแหน่งตามช่องขวาถ้าช่องขวาหาย ("หน้าลงนาม 1 ประธานหลักสูตร (หน้า ก)" → ขั้นที่ 1 ขึ้นใต้ช่องประธานหลักสูตร ·
    "หน้าลงนาม 2 คณบดีคณะ" → ใต้ช่องคณบดีคณะ) · หายเฉพาะช่องซ้าย = "หน้าลงนาม N คณบดีบัณฑิตวิทยาลัย (หน้า …)"
    (ขั้นที่ 1 ไม่มีช่องคณบดีบัณฑิตวิทยาลัย จึงขึ้นใต้ช่อง บฑ.1/บฑ.2 ของหน้านั้น)
    """
    for idx in sig_pages[:2]:
        if not 0 <= idx < len(pages):
            continue
        kind = signature_page_committee(sig_pages, idx)
        if kind not in ("advisory", "exam"):          # ยึดลำดับหน้าเสมอ (อัปเดต 1.25.2)
            continue
        missing = missing_signature_boxes(kind, pages[idx])
        if not missing:
            continue
        page_label = signature_page_position(sig_pages, idx)
        names = [SIG_BOX_NAMES[box][0] for box in missing]
        where = " และ".join(f"{name} ({SIG_BOX_NAMES[box][1]})" for name, box in zip(names, missing))
        add = " และช่อง".join(f"{name}ที่{SIG_BOX_NAMES[box][1]}" for name, box in zip(names, missing))
        rep.add("RED", "front_matter", f"{page_label} {names[-1]} ({page_ref(idx)})",
                f"ไม่พบช่องลงนามของ{where} บนหน้านี้",
                f"{page_label} ต้องมีช่องลงนามของ{'และ'.join(names)} ตาม template",
                f"เพิ่มช่อง{add}ตาม template", "FRONT.COMMITTEE")


def _check_signature_boxes(rep, approved, sig_pages, pages, pdf_path, page_ref, page_labels=None):
    """รายชื่อกรรมการ + ช่องล่างขวาของหน้าลงนาม (ส่วนที่ใช้ข้อมูลอนุมัติ) — คืน True ถ้าเทียบรายชื่อได้

    run_check และขั้นที่ 1 (signature_box_findings อัปเดต 1.24.1) เรียกตัวเดียวกัน ข้อใต้ช่องขั้นที่ 1 จึงตรงกับรายงานเสมอ
    มีรายชื่อกรรมการ = _check_committees · ไม่มี = ตรวจเฉพาะตำแหน่งมุมล่างขวา (_check_signature_heads_without_committees)
    ช่องลงนามแถวล่างที่หายทั้งช่อง (อัปเดต 1.25) ตรวจทั้งสองทาง
    """
    _report_missing_signature_boxes(rep, sig_pages, pages, page_ref)
    committees = approved.get("committees") or {}
    if committees.get("advisory") or committees.get("exam"):
        return _check_committees(rep, committees, sig_pages, pages, pdf_path, page_ref,
                                 approved.get("program_language", ""), approved, page_labels)
    # ไม่มีรายชื่อกรรมการ (ไม่ได้แนบ eThesis หรืออ่านไม่ได้) — ข้อตำแหน่ง Dean/Director
    # ของหน้าลงนาม 2 ไม่ต้องใช้รายชื่อ ต้องตรวจต่อ ไม่ใช่ข้ามไปพร้อมทั้งหน้า
    _check_signature_heads_without_committees(rep, sig_pages, pages, pdf_path, page_ref,
                                              approved.get("faculty", ""))
    return False


# ---------- ขั้นที่ 1: ติ้ก "ตรวจแล้ว" ให้เอง (อัปเดต 1.23 · แนวใหม่ 1.24 เจ้าของ 3 ธ.ค. 2569) ----------
# 1.24: "ระบบควรจะต้องติ้กให้สิ เหมือนประมาณว่า ระบบตรวจแล้วนะ ส่วนเงื่อนไขครบไม่ครบ ก็ให้ไปแจ้งในหน้าสรุปผล"
# ติ้กทุกชุดที่มีหน้าลงนาม ไม่ว่าผลเทียบจะตรงหรือไม่ (precheck_auto_ticks) ผลเทียบอยู่ในหน้าสรุปผล (_check_committees)
# ติ้กเป็นแค่ค่าเริ่มต้น เจ้าหน้าที่เอาออกได้ · ไม่ติ้ก "รายชื่อไม่ถูกต้อง"/"รายชื่อไม่ครบ" ให้เอง
PRECHECK_CHECKED = "ระบบตรวจแล้ว — ดูผลในหน้าสรุปผล"
# ข้อสีส้มในหน้าสรุปผล (อัปเดต 1.24 เจ้าของเลือกสีส้ม): เทียบได้ จำนวนเท่ากัน แต่บางลำดับไม่ตรง — ไม่ยกรายชื่อ (อัปเดต 1.6.1)
COMMITTEE_ORDER_FOUND = "รายชื่อลำดับที่ {order} ในเล่มไม่ตรงกับ {form}"
_ZERO_WIDTH = re.compile('[\u200b-\u200d\u2060\ufeff]')


def committee_name_key(name):
    """ชื่อกรรมการสำหรับเทียบ "ตรงตัว" กับ บฑ. — ไม่ใช่ fuzzy

    ตัดตำแหน่งวิชาการ/คำนำหน้า (_strip_committee_title) และคุณวุฒิท้ายชื่อ (committee_name_for_case)
    แล้วตัดช่องว่างทั้งหมด (วรรณยุกต์ที่หลุดเป็นคำของตัวเอง "สุภาภรณ ์") · NFC (เรียงสระบน-ล่าง/วรรณยุกต์) ·
    สระอำทุกแบบเป็น ำ ตัวเดียว (fold_sara_am) · ตัวพิมพ์เล็ก-ใหญ่ไม่นับ
    """
    core = committee_name_for_case(_ZERO_WIDTH.sub("", name or ""))
    core = unicodedata.normalize("NFC", fold_sara_am(unicodedata.normalize("NFC", core)))
    return re.sub(r"\s+", "", core).casefold()


def _names_script(names):
    """อักษรของรายชื่อทั้งชุด — "thai" ทุกชื่อเป็นอักษรไทยล้วน · "latin" ละตินล้วน · '' ปนกันหรือไม่มีชื่อ"""
    if not names:
        return ""
    thai = [bool(re.search(r"[ก-๙]", n or "")) for n in names]
    latin = [bool(re.search(r"[A-Za-z]", n or "")) for n in names]
    if all(thai) and not any(latin):
        return "thai"
    if all(latin) and not any(thai):
        return "latin"
    return ""


def compare_committee_names(read_names, expected):
    """เทียบรายชื่อบนหน้าลงนามกับ บฑ. ตรงตัวตามลำดับ (committee_name_key) — คืน (ผล, [ลำดับที่ไม่ตรง])

    "match" = จำนวนเท่ากันและทุกชื่อตรงกันตามลำดับ → ไม่มีข้อ และไม่มีรายการสีม่วงให้ทานรายชื่อ
    "order" = จำนวนเท่ากัน บางลำดับไม่ตรง → ข้อสีส้ม (COMMITTEE_ORDER_FOUND)
    "count" = จำนวนไม่เท่ากัน → ข้อแดงเดิมของ _report_committee_count อย่างเดียว ไม่เพิ่มข้อลำดับซ้ำ
    ""      = เทียบไม่ได้: คนละอักษร (เล่มอังกฤษ + รายชื่อไทยจาก MIS) อ่านไม่ชัด (committee_read_is_trustworthy ตัวเดียวกับ
              ที่นับจำนวน) หรือไม่มีข้อมูล บฑ. → รายการสีม่วงเดิม
    """
    want = [n for n in _committee_names(expected or []) if (n or "").strip()]
    got = list(read_names or [])
    if not want or not got:
        return "", []
    script = _names_script([committee_name_for_case(n) for n in got])
    if not script or script != _names_script([committee_name_for_case(n) for n in want]):
        return "", []
    if not committee_read_is_trustworthy(got):
        return "", []
    if len(got) != len(want):
        return "count", []
    differ = [k for k, (book, approved) in enumerate(zip(got, want), start=1)
              if committee_name_key(book) != committee_name_key(approved)]
    return ("order", differ) if differ else ("match", [])


def precheck_auto_ticks(preview, findings=None):
    """ค่าเริ่มต้นของช่อง "ตรวจแล้ว" ในขั้นที่ 1 — {ชุด: {"tick": True, "note": PRECHECK_CHECKED}} (อัปเดต 1.24)

    findings = ข้อผิดของแต่ละชุด (signature_box_findings อัปเดต 1.24.1) — ชุดที่มีข้อ ได้ "findings" และบรรทัด
    PRECHECK_SEE_SUMMARY แทน PRECHECK_CHECKED · ยังติ้กเหมือนเดิม

    หน้าลงนาม 1 = advisory + program_head · หน้าลงนาม 2 = exam + faculty_head (ลำดับหน้า signature_page_committee
    ตัวเดียวกับ run_check · ชุดตรงกับ main.PRECHECK_SECTIONS) · หน้าลงนามจาก signature_preview ไม่ต้องอ่านไฟล์
    ไม่พบหน้าลงนาม = ไม่ติ้ก · มีแผ่นสแกน = ไม่ติ้กอะไรเลย (run_check ตัดแผ่นสแกนออก ระบบไม่ได้ตรวจรายชื่อบนแผ่นนั้น)
    """
    preview = list(preview or [])
    if not preview or any(p.get("scanned") for p in preview):
        return {}
    sig_pages = [p["index"] for p in preview]
    findings = findings or {}
    out = {}
    for idx in sig_pages[:2]:
        kind = signature_page_committee(sig_pages, idx)
        if kind in ("advisory", "exam"):
            for key in (kind, "program_head" if kind == "advisory" else "faculty_head"):
                found = findings.get(key) or []
                out[key] = ({"tick": True, "note": PRECHECK_SEE_SUMMARY, "findings": found} if found
                            else {"tick": True, "note": PRECHECK_CHECKED})
    return out


# ---------- ขั้นที่ 1: ข้อผิดของแต่ละชุดใต้ช่อง (อัปเดต 1.24.1 เจ้าของ 3 ธ.ค. 2569) ----------
# เจ้าของส่งภาพช่องคณบดีที่เล่มพิมพ์เป็นประธานหลักสูตร: "เคสนี้แบบ ก็แจ้งไปเลยว่าผิด เพราะเป็นประธานหลักสูตร และก็ติ้กไป
# สีแดงด้านล่างก็ได้" — ยังติ้ก "ตรวจแล้ว" ทุกชุด · ชุดที่มีข้อผิด = บรรทัดข้อผิด (ข้อความ "พบ" ไม่มีท่อนจุดต่าง สีตามข้อ)
# แล้วต่อด้วย PRECHECK_SEE_SUMMARY แทน PRECHECK_CHECKED · คำนวณด้วยฟังก์ชันชุดเดียวกับ run_check ลง Report เปล่า
# (_signature_box_checks) ข้อใต้ช่องจึงเป็นข้อเดียวกับในรายงาน · ไม่ติ้กช่อง "รายชื่อไม่ถูกต้อง/ไม่ครบ" · ไม่มีข้อใหม่ในรายงาน
PRECHECK_SEE_SUMMARY = "ดูรายละเอียดในหน้าสรุปผล"


_ABS_COMMITTEE_HEADING = re.compile(
    r'(?:ADVISORY\s+COMMITTEE|คณะกรรมการที่ปรึกษา\S*)\s*:', re.I)
# หัวข้อที่ไม่มี ":" ต่อท้าย แล้วตามด้วยชื่อในบรรทัดเดียวกัน — ต้องขึ้นต้นบรรทัด (อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569: เล่มจริงหน้า
# บทคัดย่อไทยพิมพ์ "คณะกรรมการที่ปรึกษาวิทยานิพนธ์ นางสาว…" ไม่มี ":" เดิมหาไม่เจอแล้วข้ามทั้งก้อน ไม่มีข้อใดเลยที่บทคัดย่อไทย)
# หัวข้อไทยที่ข้อความจาก PDF มีช่องว่างแทรกกลางคำ ("คณะกรรมการที่ ปรึกษาวิทยานิพนธ์" — เล่มจริง 1 ธ.ค. 2569)
_ABS_COMMITTEE_HEADING_TH_SPACED = (r'คณะ\s*กรรม\s*การ\s*ที่\s*ปรึก\s*ษา'
                                    r'(?:\s*(?:วิทยา\s*นิพนธ์|สาร\s*นิพนธ์|การ\s*ค้น\s*คว้า\s*อิสระ)|\S*)')
_ABS_COMMITTEE_HEADING_NO_COLON = re.compile(
    r'^[^\S\n]*(?:(?:[A-Z][A-Z ]*\s)?ADVISORY\s+COMMITTEE|' + _ABS_COMMITTEE_HEADING_TH_SPACED + r')[^\S\n]+(?=\S)',
    re.M)
_ABS_COMMITTEE_HEADING_TH_COLON = re.compile(_ABS_COMMITTEE_HEADING_TH_SPACED + r'\s*:')


# รหัสนักศึกษาตามรูปแบบของบัณฑิตวิทยาลัย: เลข 7 หลัก + รหัสหลักสูตร + / + ระดับ
# เช่น "6526627 NSMY/M" — ยอมให้ช่องว่างเพี้ยนได้ เพราะการดึงข้อความจาก PDF
# แทรก/ตัดช่องว่างรอบเครื่องหมายทับได้
_STUDENT_ID_SHAPE = re.compile(
    r'\d{6,9}\s*[A-Z]{2,8}\s*/\s*[A-Z0-9]{1,3}', re.I)
_SPACED_STUDENT_ID_SHAPE = re.compile(
    r'(?<![\d])(\d[\d ]{4,14}\d)\s*[A-Z]{2,8}\s*/\s*[A-Z0-9]{1,3}', re.I)


def student_id_line(page_text):
    """บรรทัดที่พิมพ์รหัสนักศึกษาไว้ — คืน '' ถ้าหน้านี้ไม่มี

    template กำหนดให้ชื่อกับรหัสอยู่บรรทัดเดียวกัน ("ชื่อ นามสกุล  รหัส  รหัสหลักสูตร/ระดับ")
    จึงใช้บรรทัดนี้เป็นหน่วยเดียวในการตรวจ ไม่ใช่ค้นชื่อกับรหัสแยกกันทั้งหน้า
    """
    for line in (page_text or "").splitlines():
        if _STUDENT_ID_SHAPE.search(line):
            return soft(line)
    return ""


def abstract_printed_name(page_text):
    """ชื่อนักศึกษา "ตามที่พิมพ์จริง" บนหน้าบทคัดย่อ — คืน "" ถ้าหน้านี้ไม่มีบรรทัดนั้น

    template วางชื่อกับรหัสไว้บรรทัดเดียวกัน ("FIRSTNAME LASTNAME 6200000 XXXX / X")
    ช่องของชื่อจึงคือ "ข้อความที่อยู่หน้ารหัส" ซึ่งชี้ตำแหน่งได้จากโครงสร้างของหน้า
    ไม่ใช่ "บรรทัดไหนก็ได้ทั้งหน้าที่คล้ายชื่อที่สุด"

    เล่มจริง (ก.ย. 2569) ที่ลืมแก้ placeholder จึงพิมพ์ว่า
    "FIRSTNAME LASTNAME 6636201 PHEH/M" เคยถูกรายงานว่า "ชื่อภาษาอังกฤษในเล่ม
    เขียนว่า ABSTRACT" เพราะการวัดความคล้ายทีละบรรทัดให้หัวข้อ "ABSTRACT" 0.385
    แต่ให้บรรทัดชื่อจริง 0.213 (ชื่อที่ถูกคือ "NUTRADA WICHANUCHIT") เจ้าหน้าที่จึง
    ได้คำสั่งให้ไปแก้ข้อความที่ไม่ได้อยู่ในช่องนั้นเลย
    """
    line = student_id_line(page_text)
    m = _STUDENT_ID_SHAPE.search(line) if line else None
    return soft(line[:m.start()]) if m else ""


def _check_student_line_pairs_name_with_id(rep, page_text, core_name, student_id,
                                           loc, name_label):
    """ชื่อกับรหัสต้องอยู่บรรทัดเดียวกันตาม template

    เรียกเฉพาะตอนที่ "ชื่อสะกดถูกแล้ว" และ "รหัสถูกแล้ว" — ที่เหลือคือเรื่องการจัดวาง
    เท่านั้น จึงเป็นสีส้มให้เจ้าหน้าที่ตัดสิน ไม่ฟันธงแดง (การขึ้นบรรทัดใหม่อาจเกิดจาก
    การห่อคำของ PDF ได้ ระบบแยกไม่ออกจากการพิมพ์แยกบรรทัดจริง)
    """
    if not core_name or not student_id:
        return
    line = student_id_line(page_text)
    # ไม่มีบรรทัดรหัสเลย = กฎรหัสนักศึกษาฟ้องไปแล้ว ไม่ต้องฟ้องซ้ำ
    if not line or norm(student_id) not in norm(line):
        return
    if norm(core_name) in norm(line):
        return
    rep.add("ORANGE", "front_matter", loc,
            f'บรรทัดที่พิมพ์รหัสนักศึกษาไม่มี{name_label}อยู่ด้วย คือ "{line}"',
            f'{name_label}กับรหัสนักศึกษาต้องอยู่บรรทัดเดียวกัน คือ "{core_name} {student_id}"',
            "", "FORM.APPROVED_MATCH")


# อักษรไทย (ไม่รวมเลขไทยกับวรรณยุกต์) — ใช้แยก "ช่องรหัสที่ฟอนต์ทำเพี้ยน" ออกจาก
# "นามสกุลไทยที่ค้างอยู่ตรงนั้นเพราะเล่มลืมพิมพ์รหัส"
# พยัญชนะไทยเท่านั้น — ใช้แยก "นามสกุลไทยที่ค้างอยู่ตรงช่องรหัส" ออกจาก "ตัวเลขที่ฟอนต์
# ทำเพี้ยน" ห้ามตั้งชื่อ _THAI_LETTER เพราะชื่อนั้นประกาศซ้ำอีกที่ข้างล่าง (สำหรับตัดสิน
# ภาษาชื่อเรื่อง ครอบสระ วรรณยุกต์ และเลขไทยด้วย) ตัวหลังจะทับตัวนี้เงียบ ๆ — เคยพลาดมาแล้ว
# ตัวเลขที่ฟอนต์ทำเพี้ยนเป็นเลขไทยหรือสระ จึงถูกตัดสินผิดว่าเป็นนามสกุล แล้วฟ้องแดง
_THAI_CONSONANT = re.compile('[ก-ฮ]')
# เลขไทยทั้งช่อง = อ่านออกชัดเจน แค่ใช้เลขผิดระบบ ไม่ใช่ฟอนต์ทำเพี้ยน — ต้องไปทางข้อแดง
# "พิมพ์เป็นเลขไทย" (เจ้าหน้าที่ยืนยัน ก.ย. 2569 ว่ารหัสนักศึกษาต้องเป็นเลขอารบิกเท่านั้น)
_THAI_DIGITS_ONLY = re.compile('[๐-๙]+')
_THAI_DIGIT = re.compile('[๐-๙]')


def is_page_count_line(line):
    """บรรทัด "97 pages" / "106 หน้า" ที่ปิดท้ายบทคัดย่อ

    ใช้เป็นจุดหยุดของรายการ keyword — สำรวจเล่มจริง 5 เล่ม (ทั้งไทยและอังกฤษ)
    พบว่ารายการ keyword จบด้วยบรรทัดนี้เสมอ ไม่มีเล่มไหนต่างออกไป
    """
    return bool(re.search(r'(\d{1,4})\s*PAGES?', line or "", re.I)
                or re.search(r'(\d{1,4})(หนา)', norm(line)))


_PAGE_COUNT_WHOLE_LINE = re.compile(r'(\d{1,4})(?:PAGES?|หนา)')


def abstract_page_count(lines):
    """จำนวนหน้ารวมที่ระบุท้ายบทคัดย่อ ("154 หน้า" / "97 pages") — None ถ้าไม่พบ (อัปเดต 1.8)

    ใช้บรรทัดที่เป็นจำนวนหน้าทั้งบรรทัด บรรทัดท้ายสุดก่อน — เดิมเอาบรรทัดแรกที่มี "N หน้า" อยู่ตรงไหนก็ได้
    เล่มจริง (ต.ค. 2569) เนื้อความบทคัดย่อมี "จัดเป็น 3 หน้าที่…" อยู่ก่อนบรรทัด "154 หน้า" จึงได้ "ระบุจำนวนหน้า 3"
    ไม่มีบรรทัดแบบนั้น = ใช้บรรทัดท้ายสุดที่มี "N หน้า/N pages" ปนข้อความอื่น (เล่มที่พิมพ์ไว้ในบรรทัดเดียวกับข้อความอื่น)
    """
    whole = [m for m in (_PAGE_COUNT_WHOLE_LINE.fullmatch(norm(line)) for line in lines) if m]
    if whole:
        return int(whole[-1].group(1))
    loose = [m for line in lines
             if (m := re.search(r'(\d{1,4})\s*PAGES?', line, re.I) or re.search(r'(\d{1,4})(หนา)', norm(line)))]
    return int(loose[-1].group(1)) if loose else None


def unreadable_id_digits(page_text, student_id, names=()):
    """ข้อความที่ยืนอยู่ตรงตำแหน่งตัวเลขรหัสนักศึกษา แต่ไม่ใช่ตัวเลข (คืน "" ถ้าปกติ)

    เจอกับเล่มจริง: หน้าบทคัดย่อไทยฝังฟอนต์ย่อย (subset) ที่ตาราง ToUnicode ผิด
    เลข "6437028" จึงถูกดึงออกมาเป็น "JKLMNOP" — ตัวอักษรอังกฤษไล่เรียงตามลำดับ
    glyph ส่วนหน้าบทคัดย่ออังกฤษของเล่มเดียวกันใช้อีกฟอนต์ อ่านได้ "6437028 PHPH/M"
    ถูกต้อง เล่มไม่ได้พิมพ์ผิด ระบบอ่านไม่ออกเอง

    อีกเล่มหนึ่ง (ก.ย. 2569) ฟอนต์เดียวกันแต่เพี้ยนคนละแบบ เลข "6636480" ออกมาเป็น
    ",,-,./0" คือกลายเป็น **เครื่องหมายวรรคตอน** ไม่ใช่ตัวอักษร และรหัสหลักสูตร
    "PHIE/M" ถูกแทรกช่องว่างเป็น "PHIE / M" จนกลายเป็นสามคำ ของเดิมจับได้เฉพาะแบบ
    ตัวอักษรอังกฤษล้วนและรหัสหลักสูตรที่เป็นคำเดียว เล่มนี้จึงหลุด แล้วโดนฟ้องแดงว่า
    "ไม่พบรหัสนักศึกษาบนหน้านี้" ทั้งที่พิมพ์อยู่ครบ

    ตัวชี้ขาดคือ "รหัสหลักสูตรอ่านได้ แต่ตัวเลขที่ต้องอยู่ข้างหน้ามันไม่ใช่ตัวเลข"
    ไม่ใช่การนับสถิติตัวอักษรทั้งหน้า เพราะกฎนี้ใช้ยกเลิกการฟ้อง จึงต้องแคบไว้ก่อน

    แยกจาก "เล่มลืมพิมพ์รหัส" ด้วยข้อมูลระบบสามอย่าง: ต้องยาวเท่าจำนวนหลักของรหัส
    · ต้องไม่มีอักษรไทยปน (เล่มที่ลืมรหัสบนหน้าไทยจะเหลือนามสกุลไทยติดอยู่ตรงนั้น)
    · และต้องไม่ใช่ท่อนหนึ่งของชื่อนักศึกษา (หน้าอังกฤษจะเหลือนามสกุลอังกฤษ)
    """
    student_id = soft(student_id)
    digits = re.sub(r'\D', '', student_id)
    tail = soft(re.sub(r'^\s*\d+', '', student_id))
    if not digits or not tail:
        return ""
    if digits in re.sub(r'\D', '', page_text or ""):
        return ""                       # อ่านเลขได้ ไม่ใช่ปัญหาฟอนต์
    want_tail = norm(tail)
    known = [norm(n) for n in names if soft(n or "")]
    for line in (page_text or "").splitlines():
        tokens = soft(line).split()
        for k in range(1, len(tokens)):
            # รหัสหลักสูตรอาจถูกแทรกช่องว่างจนแตกเป็นหลายคำ ("PHIE / M") จึงต่อคำ
            # ไปข้างหน้าทีละคำแล้วเทียบด้วย norm() ซึ่งตัดช่องว่างกับ "/" ทิ้งอยู่แล้ว
            if not any(norm("".join(tokens[k:k + span])) == want_tail
                       for span in range(1, min(4, len(tokens) - k + 1))):
                continue
            slot = tokens[k - 1]
            if len(slot) != len(digits) or _THAI_CONSONANT.search(slot):
                continue
            if _THAI_DIGITS_ONLY.fullmatch(slot):
                continue
            # เลขอารบิกที่อ่านได้ครบแต่คนละตัวกับข้อมูลอนุมัติ ไม่ใช่ฟอนต์เพี้ยน — คือรหัสไม่ตรง
            # (เล่มพิมพ์ผิด หรือแบบฟอร์มกรอกผิด) ต้องฟ้องแดงตามปกติ ตรวจทุกช่องในแบบฟอร์ม
            # (ก.ย. 2569): ใส่รหัสในแบบฟอร์มผิดหลักเดียว ได้การ์ดส้ม "ระบบอ่านรหัสไม่ออก
            # เพราะฟอนต์" แทนที่จะบอกว่ารหัสไม่ตรง
            if slot.isascii() and slot.isdigit():
                continue
            if any(norm(slot) in name for name in known if name):
                continue
            return slot
    return ""


def thai_numeral_student_id(printed, student_id, abs_label):
    """(พบ, ควรเป็น, ต้องแก้) เมื่อรหัสนักศึกษาพิมพ์เป็นเลขไทย — คืน None ถ้าไม่ใช่

    เจ้าหน้าที่ยืนยัน (ก.ย. 2569) ว่ารหัสนักศึกษาต้องเป็นเลขอารบิกเท่านั้น ของเดิมรหัส
    ที่พิมพ์เป็นเลขไทยถูกนับเป็น "ฟอนต์ทำเพี้ยน อ่านไม่ออก" แล้วผ่านไปเป็นแค่ข้อมูลประกอบ
    """
    if not printed or not _THAI_DIGIT.search(printed):
        return None
    return (f'บรรทัดชื่อนักศึกษาพิมพ์รหัสเป็นเลขไทย "{printed}"',
            f'รหัสนักศึกษาใน{abs_label}ต้องเป็นเลขอารบิกเท่านั้น คือ "{student_id}"',
            "แก้รหัสนักศึกษาเป็นเลขอารบิก")


def _closest_student_id(page_text, expected):
    """รหัสนักศึกษาที่ "พิมพ์อยู่จริง" บนหน้านี้ — คืน '' ถ้าหน้านี้ไม่มีรหัสเลย

    ใช้แยก "เล่มพิมพ์รหัสผิดตัวเลข" ออกจาก "เล่มไม่มีรหัส" ซึ่งวิธีแก้คนละอย่าง
    และทำให้รายงานบอกได้ว่าเล่มพิมพ์ว่าอะไร แทนที่จะบอกลอย ๆ ว่า "ไม่พบรหัสนักศึกษา"
    """
    found = [soft(m.group(0)) for m in _STUDENT_ID_SHAPE.finditer(page_text or "")]
    if not found:
        # ตัวเลขที่พิมพ์เว้นวรรคกลางรหัส ("123 45678 90 XXXX/M" เล่มจริง 5 พ.ย. 2569) ก็ยังเป็นรหัสที่พิมพ์ไว้ ไม่ใช่ "ไม่มีรหัส"
        found = [soft(m.group(0)) for m in _SPACED_STUDENT_ID_SHAPE.finditer(page_text or "")
                 if 5 <= len(re.sub(r'\D', '', m.group(1))) <= 12]
    if not found:
        return ""
    target = norm(expected)
    return max(found,
               key=lambda s: difflib.SequenceMatcher(None, target, norm(s)).ratio())


def _committee_tokens(block):
    """แยกรายชื่อกรรมการเป็นช่อง ๆ ที่จุลภาค (หรือ ;) ซึ่งไม่ได้อยู่ในวงเล็บ

    สาขาวิชาในวงเล็บมีจุลภาคได้ — เล่มจริงเขียน "Ph.D. (Educational Measurement, Evaluation and Research)"
    แยกที่จุลภาคทุกตัวแล้ว "(Educational Measurement" กลายเป็นชื่อคนที่ 4 ได้สามข้อผิด ๆ (ไม่เป็นตัวพิมพ์ใหญ่ /
    รายชื่อเกิน / ไม่มีจุลภาคหน้าชื่อ) — วงเล็บมีข้อฟ้องของตัวเองอยู่แล้ว (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)
    ; ที่ใช้คั่นชื่อแทนจุลภาคนับเป็นตัวคั่นด้วย (ข้อ "ใช้ ; คั่นชื่อ" ฟ้องแยก ดู committee_semicolons)
    """
    tokens, depth, start = [], 0, 0
    text = block or ""
    for k, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in ",;" and not depth:
            tokens.append(text[start:k])
            start = k + 1
    tokens.append(text[start:])
    return [t.strip() for t in tokens]


def committee_semicolons(block):
    """รายชื่อกรรมการใช้ ; คั่นช่องแทนจุลภาคไหม (นับเฉพาะนอกวงเล็บ)"""
    depth = 0
    for ch in block or "":
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == ";" and not depth:
            return True
    return False


def _committee_entry_complete(line):
    """บรรทัดนี้จบ "ชื่อ, คุณวุฒิ" ของคนล่าสุดครบแล้วหรือยัง

    ใช้ตัดสินว่าบรรทัดถัดไปเป็น "ชื่อที่ห่อคำมา" หรือเป็นเนื้อความที่ไม่เกี่ยวแล้ว
    โดยดูจากตัวข้อความเอง ไม่ใช่นับบรรทัด — ท่อนสุดท้ายเป็นคุณวุฒิ = ครบ,
    เป็นชื่อคน = ยังค้าง (คุณวุฒิของคนนั้นถูกห่อไปบรรทัดถัดไป)
    ผู้เรียกส่งข้อความที่รวมมาถึงบรรทัดนี้ วงเล็บสาขาที่ห่อข้ามบรรทัดจึงยังเป็นช่องเดียวกัน (_committee_tokens)
    """
    tail = soft(line).rstrip()
    if tail.endswith((",", ";")):
        return False
    tokens = qualifications.join_tokens(_committee_tokens(tail))
    # คุณวุฒิวิชาชีพ (อัปเดต 2.9.1) จบคนแล้ว เว้นแต่จบกลางชื่อสาขา ("THAI BOARD OF" / "… AND") — สาขาห่อไปบรรทัดถัดไป
    if qualifications.is_qualification(tokens[-1]):
        return not qualifications.ends_mid_qualification(tokens[-1])
    # ตัวย่อไม่มีจุดท้ายรายการ ("…, MD., FRCOST") ก็จบคนแล้ว — ชื่อคนไม่ใช่ตัวย่อคำเดียวตามรายการ (อัปเดต 1.22)
    return _is_degree_only(tokens[-1]) or (len(tokens) > 1 and _is_undotted_degree(tokens[-1]))


def abstract_committee_block(page_text):
    """ดึงบรรทัดรายชื่อคณะกรรมการที่ปรึกษาบนหน้าบทคัดย่อ (รวมบรรทัดที่ห่อคำ)

    คืน (is_english, block) หรือ None ถ้าไม่พบ
      is_english = หัวข้อเป็นภาษาอังกฤษ (ต้องเป็นตัวพิมพ์ใหญ่)
      block = ข้อความหลัง ':' ถึงก่อนหัวข้อ ABSTRACT/บทคัดย่อ (รวมเป็นบรรทัดเดียว)
    """
    m = (_ABS_COMMITTEE_HEADING.search(page_text or "") or _ABS_COMMITTEE_HEADING_TH_COLON.search(page_text or "")
         or _ABS_COMMITTEE_HEADING_NO_COLON.search(page_text or ""))
    if not m:
        return None
    is_english = "ADVISORY" in (page_text[m.start():m.end()].upper())
    lines = page_text[m.end():].split("\n")
    # รายชื่อกรรมการห่อคำกี่บรรทัดก็ได้ ขึ้นกับความยาวชื่อของแต่ละเล่ม จึงห้ามนับบรรทัด
    # ตัดสิน — ต้องดูว่า "ข้อความในบรรทัดนั้นคืออะไร" แล้วหยุดเมื่อมันไม่ใช่รายชื่อแล้ว
    # (ของเดิมหาหัวข้อ "บทคัดย่อ" ไม่เจอเมื่อไร ก็เดาเอาดื้อ ๆ ว่าเป็น 4 บรรทัดถัดไป
    #  เล่มจริงที่วรรณยุกต์หายตอนดึงข้อความจึงลากย่อหน้าแรกของบทคัดย่อเข้ามาทั้งย่อหน้า
    #  แล้วกฎรูปแบบไปทำงานกับเนื้อความบทคัดย่อ ฟ้องผิดสองข้อบนเล่มที่พิมพ์ถูกต้อง)
    block_lines = [lines[0]]
    for line in lines[1:]:
        if _is_abstract_heading(line):
            break
        # ยังอยู่ในรายชื่อได้สองแบบ: บรรทัดนี้มีคุณวุฒิอยู่ในตัว หรือบรรทัดก่อนหน้า
        # ยังค้างอยู่กลางรายการ (ยังไม่จบด้วยคุณวุฒิ) แปลว่าบรรทัดนี้คือส่วนที่ห่อคำมา
        # บรรทัดที่มีคุณวุฒิวิชาชีพก็เป็นรายชื่อ · ชื่อสาขาของคุณวุฒิวิชาชีพห่อบรรทัดได้โดยไม่มีอะไรบอกว่ายังไม่จบ
        # ("… THAI BOARD OF PEDIATRIC" / "DENTISTRY, ชื่อคนถัดไป") จึงดูที่บรรทัดถัดไปแทน (อัปเดต 2.9.1)
        so_far = " ".join(block_lines)
        continues = (_DEGREE_ABBR_TOKEN.search(soft(line)) or qualifications.has_qualification(soft(line))
                     or not _committee_entry_complete(so_far)
                     or (qualifications.is_capitals(soft(line))
                         and qualifications.has_qualification(_committee_tokens(soft(so_far))[-1])))
        if not continues:
            break
        block_lines.append(line)
    return is_english, _marks_before_punctuation(re.sub(r'\s*\n\s*', ' ', "\n".join(block_lines)).strip())


# สระบน-ล่าง วรรณยุกต์ การันต์ที่หลุดไปอยู่หลังเครื่องหมายวรรคตอน (อัปเดต 1.28) — เล่มจริงอ่านได้ "…ดิ,์ ปร.ด." (การันต์หลังจุลภาค)
# รายชื่อกรรมการจึงถูกตัดเป็น "…ดิ" กับ "์ ปร.ด." ได้แดงผิดว่าไม่มีคุณวุฒิและรายชื่อเกิน · เครื่องหมายพวกนี้เกาะวรรคตอนไม่ได้
_MARKS_AFTER_PUNCTUATION = re.compile('([,;:.])([ัิ-ฺ็-๎]+)')


def _marks_before_punctuation(text):
    """ย้ายสระ/วรรณยุกต์/การันต์ที่ตามหลังเครื่องหมายวรรคตอนกลับไปไว้หน้าเครื่องหมาย: "ดิ,์" → "ดิ์," """
    return _MARKS_AFTER_PUNCTUATION.sub(r'\2\1', text or "")


# คุณวุฒิที่ขึ้นต้นก้อนข้อความ เช่น "ปร.ด." "วศ.ด." "Ph.D." "PhD." "Ed.D." "P.hD."
# ตามด้วยสาขาในวงเล็บได้ (ผิดรูปแบบ แต่มีในเล่มจริง และมีกฎฟ้องแยกอยู่แล้ว)
_ABS_DEGREE_HEAD = re.compile(
    r'^\s*(?:'
    # (?=[A-Za-z]*\.) บังคับว่าต้องมี "จุด" อยู่ในตัวย่อ ไม่งั้นคำขึ้นต้นของชื่อคน
    # จะถูกกินเป็นคุณวุฒิ เช่น "THIRAJIT BOONSAEN" เคยถูกอ่านเป็นคุณวุฒิ "THI"
    # แล้วเหลือ "RAJIT BOONSAEN" กลายเป็นชื่อคน
    r'(?=[A-Za-z]*\.)[A-Za-z]{1,4}(?:\.[A-Za-z]{1,4})*\.?'   # Ph.D. / PhD. / M.Sc. / Ph.D
    # ฝั่งไทยยอมให้มีช่องว่างคั่นระหว่างท่อน — เล่มจริงพิมพ์ "พย. ด." / "ปร. ด."
    # (ยอมเฉพาะฝั่งไทยเพราะชื่อคนไทยไม่มีจุด ตัวจับจึงวิ่งเลยเข้าไปในชื่อไม่ได้
    #  ต่างจากฝั่งอังกฤษที่ ". SOMCHAI" จะถูกกินเป็นท่อนคุณวุฒิได้)
    r'|[ก-๙]{1,4}\.(?:\s*[ก-๙]{1,4}\.)*'         # ปร.ด. / วศ.ด. / พย. ด. / ว.ว.
    r')\s*(?:\([^)]*\))?\s*\.?\s*')

# คุณวุฒิหลายใบของคนเดียวเขียนต่อกันด้วย "และ" ได้ เช่น "พ.บ., ว.ว. และ อ.ว."
_DEGREE_CONJUNCTION = re.compile(r'\s+(?:และ|and)\s+', re.I)

# คุณวุฒิแบบตัวย่อไม่มีจุด — อัปเดต 1.22 เจ้าของ 2 ธ.ค. 2569 "ให้รับรู้เกี่ยวกับคุณวุฒิของหมอด้วย"
# เล่มจริงพิมพ์ "…, TANAWAT AMPHANSAP MD., FRCOST, …" — "FRCOST" ไม่มีจุด เดิมจึงอ่านเป็นชื่อคนใหม่ ได้แดง
# "ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย" และนับกรรมการเกิน · ใช้รายการชัดเจน ไม่ใช่ "คำเดียวตัวใหญ่ = คุณวุฒิ"
# (นามสกุลสั้นคำเดียวต้องยังเป็นชื่อ) · ราชวิทยาลัย/fellowship: FRC…/MRC… (FRCOST FRCST FRCPT FRCS FRCP FRCOG MRCP)
# FRACS FACS FACP FICS FAMS · ปริญญาที่เขียนไม่มีจุด: MD MPH PhD DrPH MBBS DDS DVM PharmD MSc MBA DTM&H
# ต่อท้ายด้วยสาขาในวงเล็บได้ ("FRCOST (Orthopaedic)")
_UNDOTTED_DEGREE = re.compile(
    r'^(?:[FM]RC[A-Z]{1,5}|FRACS|FACS|FACP|FICS|FAMS|MD|MPH|PhD|DrPH|MBBS|DDS|DVM|PharmD|MSc|MBA|DTM&H)'
    r'\s*(?:\([^)]*\))?$', re.I)


def _is_undotted_degree(text):
    """ช่องนี้เป็นคุณวุฒิตัวย่อไม่มีจุดตามรายการ (_UNDOTTED_DEGREE) ทั้งช่อง — คำเดียว ไม่มีชื่อคนปน (อัปเดต 1.22)

    ผู้เรียกต้องเช็คบริบทเอง: นับเป็นคุณวุฒิเฉพาะเมื่ออยู่ต่อจากคุณวุฒิของคนเดิม
    """
    return bool(_UNDOTTED_DEGREE.match((text or "").strip()))


def _is_degree_only(text):
    """ก้อนนี้เป็น "คุณวุฒิล้วน" หรือไม่ (ไม่มีชื่อคนปนอยู่)

    ใช้จับกรณีคนหนึ่งมีคุณวุฒิหลายตัวคั่นจุลภาค เช่น "..., M.D., Ph.D., ..."
    ซึ่งทำให้การสลับ ชื่อ/คุณวุฒิ เลื่อนไปทั้งชุดถ้าไม่รู้จัก
    รวมถึงที่คั่นด้วย "และ" ในก้อนเดียวกัน ("ว.ว. และ อ.ว.")

    เช็คจากโครงสร้างล้วน ๆ — ทุกท่อนต้องเป็นคุณวุฒิเต็มท่อน จึงไม่ต้องเดาว่า
    หน้าตาเหมือนชื่อคนไหม (ชื่อคนไทยไม่มีจุด ชื่ออังกฤษก็แมตช์ไม่เต็มท่อน)
    """
    s = (text or "").strip()
    if not s:
        return False
    for part in _DEGREE_CONJUNCTION.split(s):
        part = part.strip()
        m = _ABS_DEGREE_HEAD.match(part)
        if not part or not m or m.end() != len(part):
            return False
    return True


def split_abstract_committee(block):
    """แยก 'ชื่อ, คุณวุฒิ, ชื่อ, คุณวุฒิ, ...' → (names, degrees) ตามลำดับ

    รูปแบบตาม template คือคั่นทุกช่องด้วยจุลภาค แต่เล่มจริงพบว่าบางเล่ม "ลืมจุลภาค"
    ระหว่างคุณวุฒิของคนก่อนกับชื่อของคนถัดไป เช่น
        "ศรัณยา โฆสิตะมงคล, ปร.ด.(การพยาบาล) อุษาวดี อัศดรวิเศษ, Ph.D. (NURSING)"
    ถ้าแบ่งด้วยจุลภาคสลับกันเฉย ๆ ชื่อคนที่ 2 จะกลายเป็น "Ph.D. (NURSING)" แล้วระบบ
    ฟ้องแดงว่า "ไม่พบกรรมการ" ทั้งที่ชื่อพิมพ์อยู่ครบ — จึงตัดคุณวุฒิที่หัวก้อนออกก่อน
    ส่วนที่เหลือในก้อนเดียวกันคือชื่อของคนถัดไป (ตัวขาดจุลภาคมีกฎฟ้องรูปแบบแยกต่างหาก)
    """
    names, degrees = [], []
    for kind, text, _ in _scan_abstract_committee(block):
        (names if kind == "name" else degrees).append(_committee_name_only(text) if kind == "name" else text)
    return names, degrees


def _looks_like_person_name(text):
    """ข้อความนี้หน้าตาเหมือน "ชื่อ นามสกุล" หรือไม่

    ใช้แยกว่าส่วนที่เหลือหลังคุณวุฒิเป็น "ชื่อคนถัดไปที่ลืมใส่จุลภาค" หรือเป็น
    "ส่วนท้ายของคุณวุฒิเอง" — คุณวุฒิบางแบบมีหลายท่อนคั่นด้วยช่องว่าง เช่น
    "Dr. rer. nat." (เยอรมัน), "Dr. med.", "Dr. phil." ซึ่งท่อนหลังขึ้นต้นด้วย
    ตัวพิมพ์เล็กเสมอ ต่างจากชื่อคนที่ขึ้นต้นด้วยตัวพิมพ์ใหญ่หรืออักษรไทย
    และตามรูปแบบที่กำหนดไว้ ชื่อต้องมีทั้งชื่อและนามสกุล = อย่างน้อย 2 คำ
    """
    s = (text or "").strip()
    if len(s.split()) < 2:
        return False
    return not s[:1].islower()


# คุณวุฒิที่ห้อยท้ายก้อนเดียวกับชื่อ (ลืมใส่จุลภาคคั่น) เช่น "SOMCHAI JAIDEE D. Eng."
# ยอมให้มีช่องว่างระหว่างท่อนได้ เพราะเล่มจริงพิมพ์ "D. Eng." แยกช่องว่าง
_ABS_DEGREE_TAIL = re.compile(
    r'\s+(?:'
    r'(?=[A-Za-z]*\.)[A-Za-z]{1,4}(?:\.\s*[A-Za-z]{1,4})*\.?'
    r'|[ก-๙]{1,4}\.(?:\s*[ก-๙]{1,4}\.)*'
    r')\s*(?:\([^)]*\))?\s*$')


def _abs_degree_tail_start(tok):
    """ตำแหน่งเริ่มของคุณวุฒิที่ห้อยท้ายชื่อ (ลืมจุลภาค) — ท่อนท้ายที่ยาวที่สุดที่เหลือข้างหน้าเป็นชื่อคน · None = ไม่มี

    อัปเดต 1.25 (เจ้าของ 3 ธ.ค. 2569 "ตำแหน่งทางวิชาการของเขามันดันไปอยู่ท้ายนะ และแจ้งไม่ครบคนด้วย") — เล่มจริงพิมพ์คนที่ 3
    ว่า "ชื่อ นามสกุล. ดร." (จุดแทนจุลภาค) นามสกุลสั้นมีจุดตามจึงหน้าตาเหมือนตัวย่อ ท่อนท้ายที่ยาวที่สุดคือ "นามสกุล. ดร."
    เหลือชื่อคำเดียว ไม่ใช่ชื่อคน เดิมจึงนับทั้งก้อนเป็นชื่อ แล้วแดง "ตำแหน่งทางวิชาการนำหน้า" + "ไม่มีคุณวุฒิต่อท้าย" ·
    ตอนนี้ลองท่อนท้ายที่สั้นลงต่อ ("ดร.") จนข้างหน้าเป็นชื่อคน — ท่อนแรกที่ใช้ได้ยังเป็นท่อนเดิมเสมอ (ผลเดิมไม่เปลี่ยน)
    """
    for gap in re.finditer(r'\s+', tok or ""):
        if _ABS_DEGREE_TAIL.match(tok, gap.start()) and _looks_like_person_name(tok[:gap.start()].strip()):
            return gap.start()
    return None


def _drop_separator_dot(name):
    """ตัด "จุด" ที่เล่มใช้แทนจุลภาคท้ายชื่อออก (เช่น "ADISORN LEELASANTITHAM.")

    ตัดเฉพาะเมื่อคำสุดท้ายไม่ใช่อักษรย่อ (ยาวเกิน 2 ตัว) เพราะชื่อที่ลงท้ายด้วย
    อักษรย่อจริง ๆ จุดนั้นเป็นส่วนหนึ่งของชื่อ ไม่ใช่ตัวคั่นที่พิมพ์ผิด
    """
    text = (name or "").strip()
    if not text.endswith("."):
        return text
    last = text[:-1].split()[-1] if text[:-1].split() else ""
    return text[:-1].strip() if len(last) > 2 else text


# คำในชื่อปริญญาที่เขียนเต็มไม่มีจุด ("Doctor of Philosophy" "ปรัชญาดุษฎีบัณฑิต") — ช่องแบบนี้เป็นคุณวุฒิ ไม่ใช่ชื่อคน
_DEGREE_WORDS = re.compile(r'\b(?:Doctor|Master|Bachelor|Philosophy|Science|Sciences|Arts|Engineering|Medicine|'
                           r'Public\s+Health|Diploma|Board)\b|บัณฑิต|ดุษฎี|ประกาศนียบัตร|วุฒิบัตร', re.I)


def _is_person_in_degree_slot(tok):
    """ช่องที่ควรเป็นคุณวุฒิของคนก่อน แต่เป็นชื่อคนถัดไป (คนก่อนไม่มีคุณวุฒิ) — อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569

    เล่มจริงพิมพ์ "MISS.JIRALUCK NONTARAK, MISS.NATNAREE AEMYONG, MR.SAN SUWANMANEE" (ไม่มีคุณวุฒิเลย) — "MISS." มีจุดเหมือน
    ตัวย่อคุณวุฒิ เดิมจึงอ่านคนที่สองเป็นคุณวุฒิ ได้ 2 ชื่อ แดง "รายชื่อไม่ครบ" และส้ม "คุณวุฒิมีสาขาวิชาต่อท้าย"
    - ขึ้นต้นด้วยคำนำหน้า/ตำแหน่ง แล้วที่เหลือหน้าตาเป็นชื่อคน = ชื่อ ("Dr.P.H." เหลือ "P.H." ไม่ใช่ชื่อ · "รศ. ดร." เหลือว่าง)
    - ไม่มีคำนำหน้า: ต้องไม่ขึ้นต้นด้วยตัวย่อคุณวุฒิ ไม่มีวงเล็บ ไม่มีคำในชื่อปริญญา และหน้าตาเป็นชื่อคน
    """
    text = (tok or "").strip()
    if qualifications.is_qualification(text):       # "FELLOWSHIP IN X" "หนังสืออนุมัติ สาขา…" (อัปเดต 2.9.1)
        return False
    stripped = _strip_committee_title(text)
    if stripped != text:
        return _looks_like_person_name(stripped) and not _ABS_DEGREE_HEAD.match(stripped)
    return (not _ABS_DEGREE_HEAD.match(text) and not re.search(r'[()]', text)
            and not _DEGREE_WORDS.search(text) and _looks_like_person_name(text))


_PAREN_DEGREE = re.compile(r'^(?P<name>.*?\S)\s*\((?P<degree>[^()]+)\)\s*\.?\s*$')


def _paren_degree(tok):
    """(ชื่อ, คุณวุฒิ) ของช่อง "ชื่อ นามสกุล (คุณวุฒิ)" — ในวงเล็บต้องเป็นคุณวุฒิล้วน (อัปเดต 1.27) · ไม่ใช่ = None

    เล่มจริง (เจ้าของ 11 ธ.ค. 2569): "ชื่อ (ค.ด.), ชื่อ (ค.ด.), ชื่อ (สส.ด.), ชื่อ (ปร.ด.), ชื่อ (Ph.D.)" — เดิมอ่านทั้งช่องเป็นชื่อ
    แล้วช่องถัดไปเป็นคุณวุฒิของคนก่อน ได้ 3 ชื่อจาก 5 คน · สาขาในวงเล็บ ("(การพยาบาล)") และ "ค.ด. (สาขา)" ไม่ใช่แบบนี้
    """
    m = _PAREN_DEGREE.match((tok or "").strip())
    if not m or not _is_degree_only(m.group("degree")) or not _looks_like_person_name(m.group("name")):
        return None
    return m.group("name").strip(), m.group("degree").strip()


def abstract_committee_paren_degrees(block):
    """คุณวุฒิที่พิมพ์ในวงเล็บหลังชื่อกรรมการ ตามลำดับ เช่น ["(ค.ด.)", "(Ph.D.)"] (อัปเดต 1.27)"""
    return [f"({split[1]})" for split in map(_paren_degree, _committee_tokens(block)) if split]


def _scan_abstract_committee(block):
    """ไล่อ่านก้อนรายชื่อกรรมการทีละช่อง — yield (kind, text, missing_comma)

    kind = 'name' | 'degree'
    missing_comma บอกว่าท่อนนี้ติดมากับท่อนก่อนหน้าโดยไม่มีจุลภาคคั่น
      kind='name'   -> True ถ้าชื่อติดมากับคุณวุฒิของคนก่อนหน้า
      kind='degree' -> ข้อความก้อนเต็ม "ชื่อ+คุณวุฒิ" ตามที่พิมพ์จริง ถ้าคุณวุฒิติดมา
                       กับชื่อของตัวเอง (ต้องคืนก้อนเต็มเพราะรายงานต้องบอกว่าเป็นของใคร
                       และเล่มคั่นด้วยอะไรอยู่ — เล่มจริงใช้จุดแทนจุลภาค)
    """
    expect_name = True
    last_kind = None
    # "DIPLOMATE, THAI BOARD OF X" เป็นคุณวุฒิเดียว (จุลภาคเป็นส่วนของชื่อคุณวุฒิ — อัปเดต 2.9.1)
    tokens = qualifications.join_tokens([t for t in _committee_tokens(block) if t])
    for at, tok in enumerate(tokens):
        # "ชื่อ นามสกุล (คุณวุฒิ)" = ชื่อกับคุณวุฒิของคนเดียวกัน (อัปเดต 1.27) — ข้อแดงคุณวุฒิในวงเล็บแจ้งแยก
        # อยู่ช่องคุณวุฒิ (คนก่อนไม่มีคุณวุฒิ) ก็เป็นคนใหม่ เหมือนชื่อคนในช่องคุณวุฒิ (1.19)
        split = _paren_degree(tok)
        if split:
            yield "name", split[0], False
            yield "degree", split[1], False
            expect_name = True
            last_kind = "degree"
            continue
        if expect_name:
            # คุณวุฒิตัวที่ 2 ของคนเดิม (เช่น "..., M.D., Ph.D., ชื่อคนถัดไป, ...")
            # ไม่ใช่ชื่อคนใหม่ ถ้านับผิดจะเลื่อนสลับ ชื่อ/คุณวุฒิ ไปทั้งชุด
            # ตัวย่อไม่มีจุดตามรายการ ("MD., FRCOST") นับเฉพาะเมื่อช่องก่อนหน้าเป็นคุณวุฒิ (อัปเดต 1.22)
            # คุณวุฒิล้วนไม่ใช่ชื่อคนไม่ว่าอยู่ตรงไหน รวมช่องแรกของบรรทัด (อัปเดต 1.25.3 เจ้าของ 3 ธ.ค. 2569 "PH.D ก็เป็นคุณวุฒิที่ถูก")
            # — เล่มจริงพิมพ์ "PH.D., ชื่อ, PH.D., ชื่อ, …" เดิมนับ "PH.D." ตัวแรกเป็นชื่อ ได้แดง 'ไม่มีคุณวุฒิต่อท้าย: "PH.D."'
            # และรายชื่ออ่านไม่น่าเชื่อถือ จึงไม่เทียบจำนวนกับ บฑ.1 · คุณวุฒิก่อนชื่อแรกไม่เป็นของใคร (abstract_committee_people ข้ามไป)
            # ตัวย่อไม่มีจุด ("FRCOST") ยังนับเฉพาะต่อจากคุณวุฒิตามกฎ 1.22
            # คุณวุฒิวิชาชีพตามคลัง (Board / Diplomate / Cert. in / วว / อว / BCP …) ไม่ใช่ชื่อคนไม่ว่าอยู่ตรงไหน (อัปเดต 2.9.1)
            if (_is_degree_only(tok) or qualifications.is_qualification(tok)
                    or (last_kind == "degree" and _is_undotted_degree(tok))):
                yield "degree", tok, False
                last_kind = "degree"
                continue
            # ลืมจุลภาคระหว่าง "ชื่อ" กับ "คุณวุฒิของตัวเอง" เช่น
            # "WATCHARAPONG CHOOKAEW D. Eng." — ถ้าไม่แยก คุณวุฒิจะถูกนับเป็นส่วน
            # หนึ่งของชื่อ แล้วกฎตัวพิมพ์ใหญ่ฟ้องผิดว่า "ชื่อไม่ได้เป็นตัวพิมพ์ใหญ่"
            # ทั้งที่ชื่อพิมพ์ใหญ่ครบ ของจริงคือขาดจุลภาค ซึ่งแก้คนละอย่างกัน
            tail_at = _abs_degree_tail_start(tok)
            if tail_at is not None:
                nm = tok[:tail_at].strip()
                dg = tok[tail_at:].strip()
                yield "name", nm, False
                yield "degree", dg, (tok, f"{_drop_separator_dot(nm)}, {dg}")
                expect_name = True
                last_kind = "degree"
                continue
            yield "name", tok, False
            expect_name = False
            last_kind = "name"
            continue
        # ช่องคุณวุฒิที่เป็นชื่อคนถัดไป = คนก่อนไม่มีคุณวุฒิ (อัปเดต 1.19 — ข้อ "ไม่มีคุณวุฒิต่อท้าย" แจ้งแยก)
        if _is_person_in_degree_slot(tok):
            yield "name", tok, False
            last_kind = "name"
            continue
        m = _ABS_DEGREE_HEAD.match(tok)
        rest = tok[m.end():].strip() if m else ""
        # ที่เหลือหลังคุณวุฒิเป็น "ชื่อคนถัดไปที่ลืมจุลภาค" ได้ต่อเมื่อก้อนถัดไปคือคุณวุฒิของคนนั้น
        # ก้อนถัดไปเป็นชื่อคน (หรือหมดรายการ) แปลว่าที่เหลือคือสาขาของคุณวุฒินี้ที่พิมพ์ไม่มีวงเล็บ เช่น
        # "ชื่อ, Ph.D. Management Science, ชื่อ, Ph.D. Management" — เดิมนับ "Management Science" เป็นชื่อ
        # ได้ 3 ชื่อจาก 2 คน แล้วแจ้งแดงว่ารายชื่อเกิน บฑ.1 (เล่มจริง 18 พ.ย. 2569 · เจ้าของ "ระบบต้องนับชื่อให้ครบก่อน")
        # ตำแหน่งวิชาการมีจุดเหมือนตัวย่อคุณวุฒิ ("Assoc. Prof. ชื่อ") ก้อนแบบนั้นคือชื่อคน ไม่ใช่คุณวุฒิ
        nxt = tokens[at + 1] if at + 1 < len(tokens) else ""
        next_is_degree = bool(_ABS_DEGREE_HEAD.match(nxt)) and _strip_committee_title(nxt) == nxt
        # ที่เหลือเป็นคุณวุฒิวิชาชีพ ("Dip. Thai Board of X" · "M.D. THAI BOARD OF X") = ทั้งก้อนเป็นคุณวุฒิ (อัปเดต 2.9.1)
        if (not m or not _looks_like_person_name(rest) or not next_is_degree
                or qualifications.is_qualification(tok) or qualifications.is_qualification(rest)):
            # ทั้งก้อนคือคุณวุฒิ (รวมคุณวุฒิหลายท่อนอย่าง "Dr. rer. nat." และคุณวุฒิที่มีสาขาไม่มีวงเล็บ)
            yield "degree", tok, False
            expect_name = True
            last_kind = "degree"
            continue
        yield "degree", tok[:m.end()].strip(), False
        yield "name", rest, True       # ขาดจุลภาคคั่น — ที่เหลือคือชื่อคนถัดไป
        last_kind = "name"


def abstract_committee_bare_subjects(block):
    """คุณวุฒิที่มีสาขาวิชาต่อท้ายโดยไม่มีวงเล็บ เช่น "Ph.D. Management Science" "ปร.ด. การบริหารจัดการ"

    ที่เหลือหลังตัวย่อคุณวุฒิต้องไม่มีจุดหรือวงเล็บ — คุณวุฒิหลายท่อน ("Dr. rer. nat.") หลายใบ ("พ.บ. และ อ.ว.")
    และสาขาในวงเล็บ (มีข้อส้มของตัวเอง) จึงไม่เข้าข้อนี้ · ต้องมีตัวอักษรอย่างน้อย 3 ตัว: ตัวย่อที่ขาดจุดท้าย ("ปร.ด"
    เหลือ "ด") ไม่ใช่สาขา (เล่มจริง 2 เล่มเคยได้ข้อส้ม 'มีสาขาวิชาต่อท้าย: "ปร.ด"' ตอนทำข้อนี้ 18 พ.ย. 2569)
    """
    out = []
    for kind, text, _ in _scan_abstract_committee(block):
        m = _ABS_DEGREE_HEAD.match(text) if kind == "degree" else None
        rest = text[m.end():].strip() if m else ""
        # ชื่อ Board / Diplomate มีสาขาในตัว ("Dip. Thai Board of X") ไม่ใช่ "สาขาไม่มีวงเล็บ" (อัปเดต 2.9.1)
        if qualifications.is_qualification(text) or qualifications.is_qualification(rest):
            continue
        if rest and not re.search(r'[.()]', rest) and len(re.findall(r'[A-Za-zก-ฮ]', rest)) >= 3:
            out.append(text)
    return out


# คำเชื่อมหน้าชื่อคนสุดท้าย ("…, Ph.D. AND ASSISTANT PROFESSOR …" / "… และ ผู้ช่วยศาสตราจารย์ …") ไม่ใช่ส่วนของชื่อ
# (อัปเดต 1.21.3) — เดิมติดไปกับชื่อ ตัวตรวจคำนำหน้า/ตำแหน่ง/ตัวพิมพ์เลยไม่เห็นคนนั้น · "ANDREW" ไม่ใช่ AND (ต้องมีช่องว่างตาม)
# ข้อเหลือง "ไม่มีจุลภาคคั่นหน้าชื่อ" อ่านจาก block โดยตรง ไม่ผ่านตัวนี้ จึงคงเดิม
_NAME_CONJUNCTION = re.compile(r'^\s*(?:and\s+|และ\s*)', re.I)


def _without_name_conjunction(name):
    stripped = _NAME_CONJUNCTION.sub('', name or '')
    return stripped if stripped.strip() else (name or '')


# คำจาก template ที่ค้างหน้าชื่อกรรมการคนใดคนหนึ่ง (อัปเดต 1.22 · เจ้าของ "ก. แดง ตามร่าง" 2 ธ.ค. 2569) — เล่มจริงพิมพ์
# "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: ชื่อ ฉัตรภา หัตถโกศล, Dr. P.H., …" · ต้องเป็นคำเดี่ยวตามด้วยช่องว่าง/จุด/โคลอน
# ("ชื่อเสียง" "NAMEER" ติดกันไม่ใช่) · ข้ออื่น (ตำแหน่ง ตัวพิมพ์ คุณวุฒิ จำนวน) ใช้ชื่อที่ตัดคำนี้แล้ว ไม่ฟ้องซ้อน
_TEMPLATE_NAME_WORD = re.compile(r'^\s*(ชื่อ|ช่ือ|NAME)(?:\s*[.:]\s*|\s+)(?=\S)', re.I)


def _template_name_word(name):
    """คำ template ที่ค้างหน้าชื่อ ("ชื่อ" / "NAME" ตามที่พิมพ์) หรือ '' — ต้องมีชื่อเหลืออยู่หลังคำนั้น"""
    m = _TEMPLATE_NAME_WORD.match(name or '')
    return m.group(1) if m and (name or '')[m.end():].strip() else ''


def _committee_name_only(name):
    """ชื่อกรรมการในบทคัดย่อหลังตัดคำเชื่อม (AND/และ · 1.21.3) และคำ template ที่ค้าง ("ชื่อ"/"NAME" · 1.22)"""
    name = _without_name_conjunction(name)
    m = _TEMPLATE_NAME_WORD.match(name)
    return name[m.end():] if m and name[m.end():].strip() else name


def abstract_committee_template_words(block):
    """[(คำ template, ชื่อตามที่พิมพ์)] ของชื่อกรรมการที่มีคำ template ค้างอยู่ข้างหน้า (อัปเดต 1.22)"""
    out = []
    for kind, text, _ in _scan_abstract_committee(block):
        if kind == "name":
            printed = _without_name_conjunction(text).strip()
            word = _template_name_word(printed)
            if word:
                out.append((word, printed))
    return out


def abstract_committee_people(block):
    """[(ชื่อ, [คุณวุฒิ ...])] ตามลำดับ — คุณวุฒิทุกช่องที่ตามหลังชื่อคนนั้นจนถึงชื่อถัดไป"""
    people = []
    for kind, text, _ in _scan_abstract_committee(block):
        if kind == "name":
            people.append((_committee_name_only(text).strip(), []))
        elif people:
            people[-1][1].append(text.strip())
    return people


# คำนำหน้านาม (ไม่ใช่ตำแหน่งทางวิชาการ) — อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569 · "นายแพทย์" ไม่ใช่ "นาย"
_NAME_HONORIFIC = re.compile(r'^[\s,]*(?:(?:นางสาว|นาง|นาย(?!แพทย์)|น\.\s*ส\.)|(?:Mrs|Miss|Ms|Mr)(?=[\s.]))[\s.]*',
                             re.I)


def committee_name_prefixes(name):
    """(มีคำนำหน้านาม, มีตำแหน่งทางวิชาการ/คำนำหน้าอื่น) ของชื่อกรรมการหนึ่งช่อง — อัปเดต 1.19

    ไล่ตัดจากหัวทีละคำ: คำนำหน้านาม (นาย/นาง/นางสาว/น.ส./MR./MRS./MISS/MS. มีหรือไม่มีจุด) กับคำนำหน้าอื่นทุกคำใน
    _COMMITTEE_TITLE_PREFIX (ผศ. ดร. Assoc. Prof. พันเอก ฯลฯ — ข้อ "ตำแหน่งทางวิชาการนำหน้า" เดิม) · ตำแหน่งท้าย/กลางชื่อ = ตำแหน่ง
    """
    s = (name or "").strip()
    honorific = rank = False
    prev = None
    while s and s != prev:
        prev = s
        m = _NAME_HONORIFIC.match(s)
        if m and s[m.end():].strip():
            honorific = True
            s = s[m.end():].strip()
            continue
        m = _COMMITTEE_TITLE_PREFIX.match(s)
        # คำนำหน้าอังกฤษต้องจบคำ — "MISSAKA" ไม่ใช่ "MISS" + "AKA" (ตัวตัดชื่อเดิมตัดได้ แต่ไม่นับเป็นคำนำหน้าที่นี่)
        if m and re.search(r'[A-Za-z]$', s[:m.end()]) and re.match(r'[A-Za-z]', s[m.end():]):
            break
        stripped = s[m.end():].strip() if m else s
        if stripped != s and stripped:
            rank = True
            s = stripped
    # ตำแหน่งท้ายชื่อ (", ผู้ช่วยศาสตราจารย์") หรือแทรกกลางชื่อ ("ดร.")
    if _COMMITTEE_TITLE_SUFFIX.search(s) or _COMMITTEE_TITLE_INNER.search(s):
        rank = True
    return honorific, rank


def is_academic_rank_only(qualification):
    """ช่องคุณวุฒินี้เป็นตำแหน่งทางวิชาการ/คำนำหน้าล้วน ("รศ. ดร." "Assoc. Prof. Dr." "อาจารย์") ไม่ใช่วุฒิการศึกษา

    ใช้ตัวตัดตำแหน่งชุดเดียวกับชื่อกรรมการ ตัดแล้วไม่เหลืออะไร = ตำแหน่งล้วน · วุฒิที่ขึ้นต้นคล้ายตำแหน่งยังเหลือส่วนของ
    ตัวเองหลังตัด ("Dr.PH" เหลือ "PH" · "Dr.P.H." เหลือ "P.H.") จึงไม่โดน · ปร.ด. ศษ.ด. D.B.A. ไม่ตรงคำนำหน้าใดเลย
    """
    text = (qualification or "").strip(" ,")
    return bool(text) and _strip_committee_title(text) == ""


def _qualifications_from(people, dotted):
    """คุณวุฒิของแต่ละคนในบทคัดย่ออีกภาษา เขียนเป็นข้อความเดียว · ตัวย่อที่ขาดจุดท้ายใช้แบบมีจุดเมื่อในรายการมีแบบนั้นอยู่
    ("Ph.D" กับ "Ph.D." ในเล่มเดียวกัน — เล่มจริง 25 พ.ย. 2569) ไม่เดาจุดให้เอง ("Dr.PH" ไม่มีจุดท้ายโดยชอบ)"""
    out = []
    for _name, quals in people:
        out.append(", ".join(q + "." if q + "." in dotted else q for q in quals))
    return out


_DOCTOR_TITLE = re.compile(r'(?<![ก-๙A-Za-z])(?:ดร|[Dd][Rr])\.?(?![ก-๙A-Za-z])')


def _report_rank_qualifications(rep, people, other_people, loc):
    """คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการ — ส้ม ข้อเดียวต่อหน้า (อัปเดต 1.12 เจ้าของ 25 พ.ย. 2569)

    เจ้าของ: "เล่มนี้บทคัดย่อไทย format ผิดนะ" → "บอกให้เขาทำ format ที่ถูกสิ สีส้ม" — เล่มจริงพิมพ์ "ชื่อ, รศ. ดร., ชื่อ, ผศ. ดร."
    ข้อแดง "ตำแหน่งทางวิชาการนำหน้า" ดูเฉพาะช่องชื่อ จึงหลุด · คนที่ช่องชื่อมีตำแหน่งนำหน้า (ข้อแดงอยู่แล้ว) ไม่นับซ้ำ
    วิธีแก้: บทคัดย่ออีกภาษามีกรรมการเท่ากันและคุณวุฒิเป็นวุฒิการศึกษาจริงครบทุกคน = ยกคุณวุฒิตามลำดับมาเขียนบรรทัดที่ถูกให้
    (ชื่อตามหน้านี้) · ยกไม่ได้ = บอกรูปแบบทั่วไป
    """
    wrong = [(name, quals) for name, quals in people
             if not committee_name_prefixes(name)[1] and any(is_academic_rank_only(q) for q in quals)]
    if not wrong:
        return
    # จุดที่ใช้แทนจุลภาคท้ายชื่อ ("ชื่อ นามสกุล. ดร.") ไม่ยกมา — ไม่งั้นได้ "นามสกุล., ดร." (อัปเดต 1.25)
    shown = ", ".join('"' + ", ".join([_drop_separator_dot(name)] + quals) + '"' for name, quals in wrong)
    fix = ("แทนตำแหน่งทางวิชาการด้วยวุฒิการศึกษาของกรรมการแต่ละท่าน ในรูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ'")
    if other_people and len(other_people) == len(people) and all(
            quals and not any(is_academic_rank_only(q) for q in quals) for _n, quals in other_people):
        dotted = {q for _n, quals in other_people for q in quals}
        corrected = ", ".join(f"{_drop_separator_dot(name)}, {quals}"
                              for (name, _q), quals in zip(people, _qualifications_from(other_people, dotted)))
        fix = f'แก้เป็น "{corrected}"'
    # มี "ดร." / "Dr." ในช่องคุณวุฒิอย่างน้อยหนึ่งคน = ถ้อยคำที่บอกว่าเป็นคำนำหน้าชื่อด้วย (อัปเดต 1.25.1 เจ้าของ "ใช้ถ้อยคำใหม่ของทีม")
    if any(_DOCTOR_TITLE.search(q) for _n, quals in wrong for q in quals if is_academic_rank_only(q)):
        found = f"คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) ไม่ใช่วุฒิการศึกษา: {shown}"
    else:
        found = f"คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการ ไม่ใช่วุฒิการศึกษา: {shown}"
    rep.add(ABSTRACT_QUALIFICATION_ZONE, "front_matter", loc,
            found,
            "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยคุณวุฒิคือวุฒิการศึกษา เช่น Ph.D. หรือ ปร.ด. ไม่ใช่ตำแหน่งทางวิชาการ",
            fix, "FRONT.ABSTRACT_QUALIFICATION")


def abstract_committee_missing_commas(block):
    """คืนรายชื่อกรรมการที่ไม่มีจุลภาคคั่นจากคุณวุฒิของคนก่อนหน้า"""
    return [text for kind, text, missing in _scan_abstract_committee(block)
            if kind == "name" and missing]


def abstract_committee_missing_degree_commas(block):
    """คืน [(ที่พิมพ์จริง, ที่ควรเป็น), ...] ของคนที่ชื่อกับคุณวุฒิไม่ได้คั่นด้วยจุลภาค

    คืนทั้งก้อน (เช่น "ADISORN LEELASANTITHAM. Ph.D.") ไม่ใช่เฉพาะคุณวุฒิ เพราะ
    เจ้าหน้าที่ต้องรู้ว่าเป็นของใคร และต้องเห็นว่าเล่มคั่นด้วยอะไรอยู่ (เล่มจริงใช้จุด)
    พร้อมข้อความที่แก้แล้วของคนนั้นจริง ๆ ("ADISORN LEELASANTITHAM, Ph.D.")
    ไม่ใช่รูปแบบกลาง ๆ นักศึกษาจะได้ก๊อปไปแก้ได้เลย
    """
    return [missing for kind, _text, missing in _scan_abstract_committee(block)
            if kind == "degree" and missing]


def abstract_committee_heading(doc_type, english):
    """หัวข้อรายชื่อกรรมการที่ปรึกษาบนหน้าบทคัดย่อ ตาม template ('' ถ้าไม่รู้ประเภทเล่ม)

    เล่มอังกฤษ "THESIS ADVISORY COMMITTEE" · เล่มไทย "คณะกรรมการที่ปรึกษาวิทยานิพนธ์"
    (วัดจากเล่มจริง 8 เล่ม ครบสามประเภทและทั้งสองภาษา)
    """
    if not doc_type:
        return ""
    if english:
        return f"{DOC_TYPE_NAME_EN.get(doc_type, doc_type)} ADVISORY COMMITTEE"
    return f"คณะกรรมการที่ปรึกษา{DOC_TYPE_NAME_TH.get(doc_type, doc_type)}"


_ABS_HEADING_AS_PRINTED = (
    re.compile(r"([^\s:]*คณะกรรมการที่ปรึกษา[^\s:]*)"),
    re.compile(r"([A-Za-z][A-Za-z\s]*ADVISORY\s+COMMITTEE)", re.I),
)


def abstract_committee_heading_printed(page_text, english):
    """หัวข้อรายชื่อกรรมการตามที่หน้านี้พิมพ์จริง ('' ถ้าไม่มีอะไรใกล้เคียง)

    ยกมาทั้งท่อนจนจบคำ ไม่ใช่ตัดกรอบเท่าความยาวข้อความที่ถูกต้อง — เล่มที่พิมพ์ซ้ำคำ
    ("คณะกรรมคณะกรรมการที่ปรึกษา") ถ้าตัดกรอบจะได้ "กรรมคณะกรรมการที่ปรึกษา พ"
    ซึ่งขึ้นต้นกลางคำและมีตัวแรกของชื่อคนติดมา เจ้าหน้าที่อ่านแล้วไม่เห็นว่าซ้ำตรงไหน
    """
    pattern = _ABS_HEADING_AS_PRINTED[1 if english else 0]
    for line in (page_text or "").splitlines():
        match = pattern.search(line)
        if match:
            return soft(match.group(1))
    return ""


def _report_abstract_committee_heading(rep, page_text, doc_type, english, loc):
    """หัวข้อรายชื่อกรรมการที่ปรึกษาต้องตรง template ทุกตัวอักษร

    เล่มจริง 6237950 PHPH/M (ก.ย. 2569) พิมพ์ "คณะกรรมคณะกรรมการที่ปรึกษา" — "คณะกรรม"
    ซ้ำ และขาดคำว่า "วิทยานิพนธ์" ท้ายข้อความ ระบบไม่ฟ้องเลยสักข้อ เพราะตัวจับหัวข้อ
    (_ABS_COMMITTEE_HEADING) ยอมรับ "คณะกรรมการที่ปรึกษา" ตามด้วยอะไรก็ได้ และเมื่อหา
    หัวข้อไม่เจอ (เล่มนี้ไม่มี ":" ด้วย) ก็ข้ามการตรวจทั้งก้อนเงียบ ๆ

    หน้าที่เขียนประเภทเล่มอื่น (เช่น "คณะกรรมการที่ปรึกษาสารนิพนธ์" ในเล่มวิทยานิพนธ์)
    มีข้อ FORM.DOC_TYPE ฟ้องอยู่แล้ว จึงไม่ฟ้องซ้ำที่นี่
    """
    want = abstract_committee_heading(doc_type, english)
    if not want or spelled_in(want, page_text):
        return
    # หัวข้อครบทุกคำแต่สะกดวรรณยุกต์/สระ/ำ ไม่ตรง (เจ้าหน้าที่สั่ง 6 ต.ค. 2569 = สะกดผิด) ต้องฟ้องเสมอ —
    # ข้ามได้เฉพาะหน้าที่ไม่มีหัวข้อนี้เลยแต่เขียนประเภทเล่มอื่นไว้ (FORM.DOC_TYPE ฟ้องอยู่แล้ว)
    if norm(want) not in norm(page_text) and doc_types_printed(page_text):
        return
    printed = abstract_committee_heading_printed(page_text, english) or _closest_run(page_text, want)
    if printed:
        # ไล่ความต่างทีละตัวเฉพาะตอนที่ต่างกันจุดเดียว ไม่งั้นได้ประโยคอย่าง
        # 'มี "กรรม" เกินมา และ ต่างที่ " " ต้องเป็น "วิทยานิ" และ ขาด "นธ์"' ซึ่งอ่านไม่รู้เรื่อง
        # กว่าการดูข้อความสองอันเทียบกันเอง (หลักการเดียวกับข้อรหัสนักศึกษา)
        analysis = analyze_diff(printed, want)
        found = f'หัวข้อรายชื่อคณะกรรมการที่ปรึกษาเขียนว่า "{printed}"'
        if analysis.text and " และ " not in analysis.text:
            found = found_with_diff(found, analysis)
        else:
            found = DetailText(found, marks_only=analysis.marks_only)
    else:
        found = "ไม่พบหัวข้อรายชื่อคณะกรรมการที่ปรึกษาบนหน้านี้"
    rep.add("RED", "front_matter", loc, found, f'ต้องเป็น "{want}"',
            "แก้ข้อความหัวข้อให้ตรง template ทุกตัวอักษร", "FRONT.ABSTRACT")


def _check_abstract_committees(rep, committees, abs_en_pages, abs_th_pages, pages,
                               page_ref, doc_type=""):
    """ตรวจคณะกรรมการที่ปรึกษาบนหน้าบทคัดย่อ (รูปแบบ + จำนวน)

    รูปแบบต่อคน = 'ชื่อ นามสกุล, คุณวุฒิ' — ไม่มีสาขาในวงเล็บ, ไม่มีตำแหน่งวิชาการ
    หน้าอังกฤษ: ชื่อต้องเป็นตัวพิมพ์ใหญ่ทั้งหมด

    **ไม่เทียบชื่อและตัวสะกดกับข้อมูลอนุมัติ** (นโยบายเจ้าหน้าที่ ส.ค. 2569)
    ตรวจแค่จำนวนครบไหม เหมือนหน้าลงนาม ส่วนรายชื่อให้เจ้าหน้าที่ทานเองจากรายการสีม่วง

    กฎ "รูปแบบ" เป็นกฎของ template ล้วน จึงตรวจได้แม้ไม่มีข้อมูลกรรมการจาก eThesis
    """
    advisory = (committees or {}).get("advisory", [])
    # รายชื่อกรรมการของบทคัดย่อแต่ละภาษา (หน้าแรกที่อ่านรายชื่อได้) — ไว้ยกคุณวุฒิมาเขียนบรรทัดที่ถูกให้อีกภาษา (อัปเดต 1.12)
    people_by_language = {}
    for page_list, heading_en in ((abs_en_pages, True), (abs_th_pages, False)):
        for ai in page_list:
            parsed = abstract_committee_block(pages[ai]) if ai < len(pages) else None
            if parsed and abstract_committee_people(parsed[1]):
                people_by_language[heading_en] = abstract_committee_people(parsed[1])
                break
    for page_list, heading_en in ((abs_en_pages, True), (abs_th_pages, False)):
        for ai in page_list:
            if ai >= len(pages):
                continue
            abs_label = "บทคัดย่ออังกฤษ" if heading_en else "บทคัดย่อไทย"
            if ai == page_list[0]:
                # หน้าแรกของบทคัดย่อภาษานั้นเท่านั้น — หน้าต่อ ("บทคัดย่อ (ต่อ)") ไม่มีหัวข้อ
                _report_abstract_committee_heading(
                    rep, pages[ai], doc_type, heading_en,
                    f"{abs_label} ({page_ref(ai)})")
            parsed = abstract_committee_block(pages[ai])
            if not parsed:
                continue
            _, block = parsed
            names, degrees = split_abstract_committee(block)
            if not names:
                continue
            loc = f"{abs_label} ({page_ref(ai)}) รายชื่อคณะกรรมการที่ปรึกษา"

            # รูปแบบ 0: คุณวุฒิอยู่ในวงเล็บหลังชื่อ "ชื่อ นามสกุล (ค.ด.)" — แดง หน้าละข้อ (อัปเดต 1.27 เจ้าของ 11 ธ.ค. 2569)
            # วงเล็บพวกนี้ไม่ใช่สาขาวิชา จึงไม่เข้าข้อส้มสาขาในวงเล็บข้างล่าง
            paren_degrees = abstract_committee_paren_degrees(block)
            if paren_degrees:
                shown = ", ".join(f'"{d}"' for d in paren_degrees)
                rep.add("RED", "front_matter", loc,
                        f"คุณวุฒิของกรรมการอยู่ในวงเล็บ: {shown}",
                        "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีวงเล็บ",
                        "เอาวงเล็บรอบคุณวุฒิออก แล้วคั่นชื่อกับคุณวุฒิด้วยจุลภาค", "FRONT.ABSTRACT")
            subjects = [f"({s})" for s in re.findall(r'\(([^)]*)\)', block)]
            for paren in paren_degrees:
                same = next((s for s in subjects if re.sub(r'\s+', '', s) == re.sub(r'\s+', '', paren)), None)
                if same is not None:
                    subjects.remove(same)
            # รูปแบบ 1: ห้ามมีสาขาวิชาในวงเล็บ — สีส้ม (เจ้าของ 18 พ.ย. 2569 "อันนี้ปรับเป็นสีส้ม เป็นส่วนที่ยอมรับได้" · เดิมแดง)
            if subjects or (("(" in block or ")" in block) and not paren_degrees):
                inside = ", ".join(f'"{s}"' for s in subjects)
                rep.add("ORANGE", "front_matter", loc,
                        f"รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ: {inside}"
                        if inside else "รายชื่อกรรมการที่ปรึกษามีสาขาวิชาในวงเล็บ",
                        "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีสาขาวิชาในวงเล็บ",
                        f"ลบ {inside} ออก ให้เหลือเฉพาะชื่อและคุณวุฒิ"
                        if inside else "ลบสาขาวิชาในวงเล็บออกจากคุณวุฒิ", "FRONT.ABSTRACT")

            # รูปแบบ 1.0: สาขาวิชาต่อท้ายคุณวุฒิแบบไม่มีวงเล็บ — สีส้มเหมือนข้อวงเล็บ (เจ้าของ 18 พ.ย. 2569 "ถ้าพบชื่อผิด format
            # จึงค่อยแจ้ง แต่แจ้งเหมือนกรณีที่ format ไม่ถูก(สีส้ม)" · "เคสนี้ก็สีส้ม" · ถ้อยคำเจ้าของอนุมัติทุกตัวอักษร)
            bare = abstract_committee_bare_subjects(block)
            if bare:
                shown = ", ".join(f'"{d}"' for d in bare)
                rep.add("ORANGE", "front_matter", loc,
                        f"คุณวุฒิของกรรมการมีสาขาวิชาต่อท้าย: {shown}",
                        "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีสาขาวิชา",
                        "ลบสาขาวิชาต่อท้ายคุณวุฒิออก ให้เหลือเฉพาะคุณวุฒิ", "FRONT.ABSTRACT")

            # รูปแบบ 1.1: ต้องมีจุลภาคคั่นระหว่างคุณวุฒิของคนก่อนกับชื่อคนถัดไป
            # เจ้าหน้าที่สั่ง ส.ค. 2569 ว่าเรื่องจุลภาคให้แจ้งเป็นสีเหลือง — ยังบอกให้
            # ครบว่าขาดตรงไหนและต้องเป็นอะไร แต่ไม่ทำให้เล่มไม่ผ่าน
            # ใช้ ; คั่นชื่อ = ข้อเดียวต่อหน้า ไม่ยกชื่อมา (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569 — เดิมขึ้น
            # 'ไม่มีจุลภาคคั่นหน้าชื่อ "; ชื่อ…"' ทีละคน)
            if committee_semicolons(block):
                rep.add(ABSTRACT_COMMA_ZONE, "front_matter", loc, "ใช้ ; คั่นชื่อ", "ต้องใช้ ,",
                        "แก้เครื่องหมาย ; ที่คั่นรายชื่อเป็นจุลภาค (,)", "FRONT.ABSTRACT_COMMA")
            for nm in abstract_committee_missing_commas(block):
                rep.add(ABSTRACT_COMMA_ZONE, "front_matter", loc,
                        f'ไม่มีจุลภาคคั่นหน้าชื่อ "{nm}"',
                        "ต้องคั่นด้วยจุลภาคทุกช่อง คือ 'ชื่อ นามสกุล, คุณวุฒิ, ชื่อ นามสกุล, คุณวุฒิ'",
                        f'เติมจุลภาคหน้าชื่อ "{nm}"', "FRONT.ABSTRACT_COMMA")
            for printed, correct in abstract_committee_missing_degree_commas(block):
                rep.add(ABSTRACT_COMMA_ZONE, "front_matter", loc,
                        f'ชื่อกรรมการกับคุณวุฒิไม่ได้คั่นด้วยจุลภาค คือ "{printed}"',
                        f'ต้องเป็น "{correct}"', "", "FRONT.ABSTRACT_COMMA")
            # รูปแบบ 2-3: รวมชื่อที่ผิดของหน้านั้นไว้ข้อเดียว ไม่ฟ้องรายคน
            # (เล่มที่ 4 พิมพ์ Capital Case ทั้ง 3 คน เดิมได้ 3 ข้อที่แก้เหมือนกันหมด)
            # คำนำหน้านามแยกเป็นข้อของตัวเอง (อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569 — เดิมเรียก "MISS." "นาย" ว่าตำแหน่งทางวิชาการ)
            # ชื่อที่มีทั้งสองอย่างอยู่ข้อตำแหน่งข้อเดียว (ไม่ซ้อนสองข้อ) และวิธีแก้บอกให้ลบทั้งสองอย่าง
            prefixes = [(nm, committee_name_prefixes(nm)) for nm in (n.strip() for n in names)]
            ranked = [(nm, honorific) for nm, (honorific, rank) in prefixes if rank]
            honorific_only = [nm for nm, (honorific, rank) in prefixes if honorific and not rank]
            if ranked:
                shown = ", ".join(f'"{nm}"' for nm, _h in ranked)
                rep.add("RED", "front_matter", loc,
                        f'ชื่อกรรมการมีตำแหน่งทางวิชาการนำหน้า: {shown}',
                        "รูปแบบต้องเป็นชื่อ-สกุลและคุณวุฒิเท่านั้น ไม่มีตำแหน่งทางวิชาการ",
                        "ลบตำแหน่งทางวิชาการและคำนำหน้านามนำหน้าชื่อออก" if any(h for _n, h in ranked)
                        else "ลบตำแหน่งทางวิชาการนำหน้าชื่อออก", "FRONT.ABSTRACT")
            if honorific_only:
                shown = ", ".join(f'"{nm}"' for nm in honorific_only)
                rep.add("RED", "front_matter", loc,
                        f'ชื่อกรรมการมีคำนำหน้านาม: {shown}',
                        "รูปแบบต้องเป็นชื่อ-สกุลและคุณวุฒิเท่านั้น ไม่มีคำนำหน้านาม",
                        "ลบคำนำหน้านามออก", "FRONT.ABSTRACT")
            # คำ template "ชื่อ"/"NAME" ค้างหน้าชื่อกรรมการ — แดง หน้าละข้อ (อัปเดต 1.22 เจ้าของ "ก. แดง ตามร่าง" 2 ธ.ค. 2569)
            leftover = abstract_committee_template_words(block)
            if leftover:
                word = leftover[0][0]
                shown = ", ".join(f'"{nm}"' for _w, nm in leftover)
                rep.add("RED", "front_matter", loc,
                        f'มีคำว่า "{word}" จาก template ค้างอยู่หน้าชื่อกรรมการ: {shown}',
                        "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' โดยไม่มีคำจาก template ค้างอยู่",
                        f'ลบคำว่า "{word}" ที่อยู่หน้าชื่อกรรมการออก', "FRONT.ABSTRACT")
            # ง. ชื่อที่ไม่มีคุณวุฒิต่อท้าย — แดง หน้าละข้อ (อัปเดต 1.19 เจ้าของ 1 ธ.ค. 2569 "แจ้งด้วย")
            no_qualification = [nm for nm, quals in abstract_committee_people(block) if not quals]
            if no_qualification:
                shown = ", ".join(f'"{nm}"' for nm in no_qualification)
                rep.add("RED", "front_matter", loc,
                        f'ชื่อกรรมการไม่มีคุณวุฒิต่อท้าย: {shown}',
                        "รูปแบบต้องเป็น 'ชื่อ นามสกุล, คุณวุฒิ' ทุกคน",
                        "เติมคุณวุฒิต่อท้ายชื่อกรรมการ", "FRONT.ABSTRACT")
            # คุณวุฒิเป็นตำแหน่งทางวิชาการ (อัปเดต 1.12 ส้ม) — คนที่ช่องชื่อมีตำแหน่งนำหน้าแจ้งข้อแดงข้างบนแล้ว ไม่นับซ้ำ
            _report_rank_qualifications(rep, abstract_committee_people(block),
                                        people_by_language.get(not heading_en), loc)
            # ตรวจตัวพิมพ์จาก "ชื่อล้วน" หลังตัดตำแหน่งวิชาการออกแล้ว เพราะตำแหน่ง
            # วิชาการมีตัวพิมพ์เล็กเป็นปกติ ("Asst. Prof.") และถูกฟ้องเป็นข้อของตัวเอง
            # ไปแล้วข้างบน ถ้าไม่ตัดออกจะได้สองข้อจากความผิดเดียว แถมข้อหลังยังบอกผิด
            # ว่า "ชื่อไม่เป็นตัวพิมพ์ใหญ่" ทั้งที่ชื่อพิมพ์ใหญ่ครบ
            lower = [nm for nm in (_strip_committee_title(n.strip()) for n in names)
                     if heading_en and re.search(r'[a-z]', nm)]
            if lower:
                shown = ", ".join(f'"{nm}"' for nm in lower)
                rep.add("RED", "front_matter", loc,
                        f'ชื่อกรรมการไม่ได้เป็นตัวพิมพ์ใหญ่ทั้งหมด: {shown}',
                        "ชื่อกรรมการในบทคัดย่อภาษาอังกฤษต้องเป็นตัวพิมพ์ใหญ่ทั้งหมด",
                        "แก้ชื่อกรรมการเป็นตัวพิมพ์ใหญ่ทั้งหมด", "FRONT.ABSTRACT")

            # รายชื่อบนหน้าบทคัดย่อคือคณะกรรมการที่ปรึกษา จึงเทียบกับ บฑ.1 เสมอ
            # หน้าบทคัดย่ออังกฤษพิมพ์ชื่ออังกฤษ เทียบตัวอักษรกับต้นทางที่เป็นไทยไม่ได้
            if not advisory:
                continue
            read_names = [n.strip() for n in names]
            form = committee_source_form("advisory")
            countable = committee_read_is_trustworthy(read_names)
            if countable:
                _report_committee_count(rep, advisory, read_names, loc, form,
                                        "FRONT.ABSTRACT")
            _note_committee_reference(rep, advisory, loc, "FRONT.ABSTRACT",
                                      form=form,
                                      status="counted" if countable else "unclear")


_ERA_PREFIX = re.compile(r'พ\.?\s*ศ\.?|ค\.?\s*ศ\.?|B\.?\s*E\.?|A\.?\s*D\.?', re.I)


def _exam_date_key(text):
    """คีย์เทียบวันที่ — ตัดคำระบุศักราชและเลข 0 นำหน้าวันที่ออกก่อน

    หน้าลงนามเล่มไทยมักเขียน "วันที่ 11 พฤษภาคม พ.ศ. 2569" (มีคำระบุศักราชคั่นระหว่าง
    เดือนกับปี) แต่ข้อมูลอนุมัติเป็น "11 พฤษภาคม 2569" ถ้าไม่ตัดออกจะฟ้องผิด
    """
    text = re.sub(r'\b0([1-9])', r'\1', _ERA_PREFIX.sub(' ', text or ""))
    # norm() ตัดช่องว่างทิ้งหมด ตัวเลขสองชุดที่คั่นด้วยช่องว่างหรือขึ้นบรรทัดใหม่จึงต่อกัน
    # เป็นเลขเดียว ("หน้า 2" บรรทัดบน + "7 July" บรรทัดล่าง = "27JULY") ต้องคั่นไว้ก่อน
    return " ".join(norm(part) for part in re.split(r'(?<=\d)\s+(?=\d)', text))


def exam_date_on_page(exam_date, page_text):
    """วันที่สอบตามข้อมูลอนุมัติพิมพ์อยู่บนหน้านี้หรือไม่

    กฎ (เจ้าของสั่ง 31 ต.ค. 2569): เทียบที่ "วัน" ไม่ใช่รูปแบบที่พิมพ์ — ถ้าเป็นวันเดียวกับข้อมูลอนุมัติถือว่าถูก
    "October 14, 2026" "14 Oct 2026" "14 ต.ค. 2569" "14/10/2026" จึงตรงกับ "14 October 2026" ทั้งหมด (dates_on_page)
    เทียบข้อความต่อไว้สำหรับวันที่ที่ไฟล์ตัดคำกลางชื่อเดือน ("14 Octo ber 2026") ซึ่งแปลงเป็นวันไม่ได้

    ห้ามค้นแบบ "มีข้อความนี้อยู่ข้างใน" เฉย ๆ — วันที่อนุมัติ "7 July 2026" จะไปเจอ
    อยู่ในหน้าที่พิมพ์ "17 July 2026" หรือ "27 July 2026" แล้วผ่านทั้งที่วันผิด
    ไฟล์ eThesis เขียนวันที่ 1-9 เป็นเลขหลักเดียวเสมอ วันต้นเดือนจึงโดนทุกเล่ม
    ต้องไม่มีตัวเลขติดอยู่หน้าหรือหลังวันที่ที่ค้นเจอ
    """
    wanted = {day for day, _printed in dates_on_page(exam_date)}
    if wanted & {day for day, _printed in dates_on_page(page_text)}:
        return True
    want = _exam_date_key(exam_date)
    if not want:
        return False
    return bool(re.search(rf'(?<!\d){re.escape(want)}(?!\d)', _exam_date_key(page_text)))


# ชื่อเดือนที่สะกดผิดต่างจากชื่อเดือนที่ถูกไม่เกินนี้ (นับแบบ OSA: แทน/เพิ่ม/ลบ/สลับตัวติดกัน = 1) — อัปเดต 2.3.1
_MONTH_TYPO_MAX_EDITS = 2
_MONTH_NAMES_TH = tuple(_name for _name, _i in sorted({
    "มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4, "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7,
    "สิงหาคม": 8, "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12}.items(), key=lambda kv: kv[1]))
_MONTH_NAMES_EN = ("January", "February", "March", "April", "May", "June", "July", "August",
                   "September", "October", "November", "December")
_FOUND_DATE_PARTS = re.compile(
    r'^(\d{1,2})\s+([^\s\d]+?)\.?\s+(?:พ\.?\s*ศ\.?\s*|ค\.?\s*ศ\.?\s*|B\.?\s*E\.?\s*|A\.?\s*D\.?\s*)?(\d{4})$', re.I)


def _osa_distance(a, b):
    """จำนวนการแก้ที่น้อยที่สุด (แทน/เพิ่ม/ลบ/สลับตัวอักษรที่ติดกัน) ระหว่างสองคำ"""
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            row[j] = min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[-2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def exam_month_typo(found_date, exam_date):
    """คำเดือนที่สะกดผิดในวันที่บนหน้าลงนาม ('' ถ้าไม่ใช่กรณีนี้) — อัปเดต 2.3.1 (เจ้าของอนุมัติ)

    เล่มจริงพิมพ์ "21 กรกฎคม 2569" (ขาดสระ า) ข้อมูลอนุมัติ "21 กรกฎาคม 2569" — เดิมแจ้งแค่ "วันที่ไม่ตรง" ไม่บอกว่าผิดตรงไหน
    เป็นกรณีนี้เมื่อครบทุกข้อ:
    - วันและปีตรงกับข้อมูลอนุมัติ (ปี พ.ศ./ค.ศ. เทียบกันได้ · ข้อมูลอนุมัติสองภาษาคั่นด้วย "/" ใช้ส่วนใดก็ได้)
    - คำเดือนที่พบไม่ใช่ชื่อเดือนใดเลย (_month_number: ชื่อเต็ม ชื่อย่อ ไทย/อังกฤษ)
    - คำเดือนต่างจากชื่อเต็มของเดือนในข้อมูลอนุมัติ (ภาษาเดียวกับคำที่พบ) ไม่เกิน _MONTH_TYPO_MAX_EDITS
    """
    match = _FOUND_DATE_PARTS.match(soft(found_date or "").translate(_THAI_DIGITS))
    if not match:
        return ""
    day, word, year = int(match.group(1)), match.group(2), int(match.group(3))
    if _month_number(word) is not None or len(word) < 3:
        return ""
    year = year - 543 if year > 2400 else year
    thai = bool(re.search(r'[ก-๙]', word))
    for part in str(exam_date or "").split("/"):
        exam = parse_exam_date(part)
        if not exam or (exam.day, exam.year) != (day, year):
            continue
        right = (_MONTH_NAMES_TH if thai else _MONTH_NAMES_EN)[exam.month - 1]
        if _osa_distance(word.lower(), right.lower()) <= _MONTH_TYPO_MAX_EDITS:
            return word
    return ""


def _found_date_values(found_date):
    """(วัน, เดือนเป็นเลข หรือ None, คำเดือนตามเล่ม, ปี ค.ศ.) ของวันที่ที่พบบนหน้าลงนาม — None ถ้าแยกส่วนไม่ได้ (อัปเดต 2.3.1)

    เทียบตามค่า: เลขไทย/อารบิก · พ.ศ. คั่น · ชื่อย่อเดือน · พ.ศ.↔ค.ศ. (ปี > 2400 ลบ 543) · รูปแบบอื่น (เดือนนำ / ตัวเลขล้วน)
    ใช้ dates_on_page ตัวเดียวกับที่ตัดสินว่าผ่าน"""
    text = soft(found_date or "").translate(_THAI_DIGITS)
    match = _FOUND_DATE_PARTS.match(text)
    if match:
        year = int(match.group(3))
        return int(match.group(1)), _month_number(match.group(2)), match.group(2), year - 543 if year > 2400 else year
    forms = dates_on_page(text)
    if forms:
        value = forms[0][0]
        return value.day, value.month, "", value.year
    return None


# ส่วนที่ผิดของวันที่สอบ เรียง วัน เดือน ปี เสมอ (อัปเดต 2.3.1 เจ้าของ "ใช้แบบนี้") — คีย์ = (วันผิด, เดือนผิด, ปีผิด, ชื่อเดือนสะกดผิด)
# ถ้อยคำเต็มทุกแบบ (ไม่ประกอบจากชิ้น) ตัวอ่านโค้ดของหน้า /rules จะได้ไม่ประกอบคู่ที่เป็นไปไม่ได้ · เดือนผิด + สะกดผิดพร้อมกันไม่มี
# (สะกดผิดนับเฉพาะคำที่ใกล้เดือนในระบบ)
_EXAM_DATE_WRONG_TEXT = {
    (True, False, False, False): "วันไม่ตรงกับในระบบ",
    (False, True, False, False): "เดือนไม่ตรงกับในระบบ",
    (False, False, True, False): "ปีไม่ตรงกับในระบบ",
    (True, True, False, False): "วันและเดือนไม่ตรงกับในระบบ",
    (True, False, True, False): "วันและปีไม่ตรงกับในระบบ",
    (False, True, True, False): "เดือนและปีไม่ตรงกับในระบบ",
    (True, True, True, False): "วัน เดือน และปีไม่ตรงกับในระบบ",
    (False, False, False, True): "ชื่อเดือนสะกดผิด",
    (True, False, False, True): "วันไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด",
    (False, False, True, True): "ปีไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด",
    (True, False, True, True): "วันและปีไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด",
}


def exam_date_wrong_parts(found_date, exam_date):
    """ส่วนที่ผิดของวันที่สอบบนหน้าลงนาม เช่น "วันไม่ตรงกับในระบบ" "วันและปีไม่ตรงกับในระบบ"
    "วัน เดือน และปีไม่ตรงกับในระบบ" "ชื่อเดือนสะกดผิด" "วันไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด" (อัปเดต 2.3.1)

    แยกส่วนไม่ได้ (อ่านรูปแบบไม่ออก / คำเดือนไม่ใช่ชื่อเดือนและไม่ใกล้เดือนในระบบ / ทุกส่วนตรงแต่หน้าไม่ผ่าน) = "ไม่ตรงกับในระบบ"
    ชื่อเดือนสะกดผิด = คำเดือนไม่ใช่ชื่อเดือนใด และต่างจากชื่อเต็มของเดือนในระบบ (ภาษาเดียวกับคำที่พบ) ไม่เกิน _MONTH_TYPO_MAX_EDITS
    """
    found = _found_date_values(found_date)
    exams = [d for d in map(parse_exam_date, str(exam_date or "").split("/")) if d]
    key = None
    if found and exams:
        day, month, word, year = found
        exam = exams[0]
        names = _MONTH_NAMES_TH if re.search(r'[ก-๙]', word) else _MONTH_NAMES_EN
        typo = month is None and len(word) >= 3 and \
            _osa_distance(word.lower(), names[exam.month - 1].lower()) <= _MONTH_TYPO_MAX_EDITS
        if month is not None or typo:
            key = (day != exam.day, not typo and month != exam.month, year != exam.year, typo)
    return _EXAM_DATE_WRONG_TEXT.get(key, "ไม่ตรงกับในระบบ")


def _report_exam_month_typo(rep, loc, found_date, exam_date):
    """ชื่อเดือนสะกดผิดในวันที่สอบบนหน้าลงนาม — แดง FORM.APPROVED_MATCH แบบเดิม ถ้อยคำบอกจุดที่ผิด (อัปเดต 2.3.1)

    คืน True ถ้าแจ้งข้อนี้แล้ว (ผู้เรียกไม่ต้องแจ้งถ้อยคำเดิม) · นอกเงื่อนไข exam_month_typo ใช้ถ้อยคำเดิมทุกตัวอักษร
    """
    # ถ้อยคำแบบรวม 3 บรรทัดที่เจ้าของเลือก — ยกวันที่ทั้งชุดตามเล่ม ไม่ยกเฉพาะคำเดือน
    if not exam_month_typo(found_date, exam_date):
        return False
    rep.add("RED", "front_matter", loc, f'พบวันที่สอบผ่าน "{found_date}" ชื่อเดือนสะกดผิด', f'ต้องแก้เป็น "{exam_date}"',
            "แก้ชื่อเดือนบนหน้าลงนามให้ถูกต้อง", "FORM.APPROVED_MATCH")
    return True


def _check_exam_date(rep, exam_date, sig_pages, pages, page_ref):
    """วันที่สอบต้องตรงข้อมูลอนุมัติ "ทุกหน้าลงนาม"

    เดิมรวมข้อความสองหน้าลงนามแล้วค้นครั้งเดียว หน้าที่วันที่ผิดหรือหายจึงรอดไปได้
    ถ้าอีกหน้าหนึ่งถูก และตารางยืนยันก็ขึ้นเป็นแถวเดียวแทนที่จะแยกรายหน้า
    """
    if not sig_pages:
        rep.add_verification("วันที่สอบผ่าน", "หน้าลงนาม", "skipped",
                             "ระบบหาหน้าลงนามไม่เจอ")
        return
    for k, idx in enumerate(sig_pages):
        loc = f"หน้าลงนาม {k + 1} ({page_ref(idx)})"
        if exam_date_on_page(exam_date, pages[idx]):
            rep.add_verification("วันที่สอบผ่าน", loc, "pass")
            continue
        found_date = find_signature_date(pages[idx])
        rep.add_verification("วันที่สอบผ่าน", loc, "fail", found_date)
        if found_date and _report_exam_month_typo(rep, loc, found_date, exam_date):
            continue
        if found_date:
            # มีวันที่บนหน้าลงนามแต่ วัน/เดือน/ปี ไม่ตรงกับข้อมูลในระบบ — บอกส่วนที่ผิด (อัปเดต 2.3.1 เจ้าของ "ใช้แบบนี้")
            rep.add("RED", "front_matter", loc,
                    f'พบวันที่สอบผ่าน "{found_date}" {exam_date_wrong_parts(found_date, exam_date)}',
                    f'ต้องแก้เป็น "{exam_date}"',
                    "แก้วันที่บนหน้าลงนามให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")
        else:
            rep.add("RED", "front_matter", loc, f'ไม่พบวันที่สอบ "{exam_date}"',
                    "วันที่บนหน้าลงนาม = วันที่มีผลสอบผ่าน", "", "FORM.APPROVED_MATCH")


def _check_cover_year(rep, year, cover_text, unreadable=False):
    """ปีต้องอยู่ใน "บรรทัดปี" ของหน้าปก ไม่ใช่เจอเลขปีที่ไหนก็ได้บนหน้า

    ชื่อเรื่องบางเล่มมีปีอยู่ในชื่อ การค้นทั้งหน้าจึงผ่านได้ทั้งที่หน้าปกไม่มีบรรทัดปี
    บรรทัดปีอาจเขียน "2569" หรือ "พ.ศ. 2569" ก็ได้
    unreadable = ฟอนต์ของหน้าปกทำให้อ่านข้อความเพี้ยน (font_damage_score) — ไม่พบปีเลยจึงเป็นสีส้มให้เปิดดู ไม่ใช่แดง
    (อัปเดต 1.25.5 เจ้าของ "Fix both" 4 ธ.ค. 2569: เล่มจริงพิมพ์ 2569 ถูกแต่ฟอนต์ส่งเลขออกมาเป็นตัวละติน)
    """
    lines = [soft(line) for line in (cover_text or "").splitlines() if soft(line)]
    year_lines = [line for line in lines if year in line]
    year_ok = any(soft(_ERA_PREFIX.sub(' ', line)) == year for line in year_lines)
    # บรรทัดที่เป็นปีล้วน (มี/ไม่มี "พ.ศ.") แต่เป็นปีอื่น — ไว้บอกว่าเล่มพิมพ์ปีอะไร
    other_year_line = next((line for line in lines
                            if re.fullmatch(r'\d{4}', soft(_ERA_PREFIX.sub(' ', line)))), "")
    _guess = not year_ok and unreadable and not year_lines and not other_year_line
    rep.add_verification("ปีบนหน้าปก", "หน้าปก", "pass" if year_ok else "pending" if _guess else "fail",
                         "" if year_ok else (year_lines[0] if year_lines else other_year_line))
    if year_ok:
        return
    if year_lines:
        rep.add("RED", "front_matter", "หน้าปก",
                f'พบปี {year} บนหน้าปกแต่ไม่ได้อยู่ในบรรทัดปีของตัวเอง: "{year_lines[0]}"',
                # ไม่จบด้วยเครื่องหมายคำพูด ข้อความสรุปจึงพิมพ์ทั้งประโยค ไม่ย่อเหลือ 'ต้องแก้เป็น "พ.ศ. <ปี>"'
                # ตัวเดียว (ดู _corrected_value · อัปเดต 1.17.3 หัวหน้าทีมรับข้อเสนอ 27 พ.ย. 2569)
                f'หน้าปกต้องมีบรรทัดปี เช่น "{year}" หรือ "พ.ศ. {year}" โดยไม่มีข้อความอื่นในบรรทัดนั้น',
                "เพิ่มหรือแก้บรรทัดปีบนหน้าปกให้มีเฉพาะปี", "FRONT.COVER")
    elif other_year_line:
        # มีบรรทัดปีอยู่แล้วแต่เป็นปีอื่น (เล่มจริง ต.ค. 2569 พิมพ์ปีที่ส่งเล่ม ไม่ใช่ปีที่สอบผ่าน)
        # บอกว่าเล่มเขียนปีอะไร และต้องแก้เป็นปีอะไร (เจ้าหน้าที่สั่ง 19 ต.ค. 2569)
        rep.add("RED", "front_matter", "หน้าปก",
                f'ปีบนหน้าปกในเล่มเขียนว่า "{other_year_line}"',
                # ถ้อยคำเจ้าหน้าที่ (19 ต.ค. 2569) — ไม่ปิดท้ายด้วยเครื่องหมายคำพูด ข้อความสรุปจึงพิมพ์
                # ทั้งประโยคนี้ ไม่ย่อเหลือ 'ต้องแก้เป็น "<ปี>"' (ดู _corrected_value)
                f'ต้องแก้เป็น "{year}" โดยอ้างอิงจากปีที่มีผลสอบผ่าน',
                f'แก้ปีบนหน้าปกจาก "{other_year_line}" เป็น "{year}"', "FRONT.COVER")
    elif _guess:
        rep.add(FONT_UNREADABLE_ZONE, "front_matter", "หน้าปก",
                f"ระบบอ่านปี {year} บนหน้าปกไม่ออก เพราะฟอนต์ในไฟล์ทำให้ตัวอักษรบนหน้านี้เพี้ยน",
                f"หน้าปกต้องมีบรรทัดปี {year} ซึ่งเป็นปีที่มีผลสอบผ่าน",
                "เปิดหน้าปกดูปีด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน", "FORM.FONT_UNREADABLE")
    else:
        rep.add("RED", "front_matter", "หน้าปก", f"ไม่พบปี {year} บนหน้าปก",
                "ปี = ปีที่มีผลสอบผ่าน", "", "FRONT.COVER")


def _expected_front_label_style(program_language):
    """ชนิดเลขหน้าส่วนนำตามภาษาของเล่ม — เล่มหลักสูตรไทยใช้พยัญชนะ นอกนั้นใช้โรมัน

    (เล่ม thai_english ใช้ปก/หน้าลงนามภาษาอังกฤษ จึงนับเป็นเล่มอังกฤษเหมือน international)
    คืน None เมื่อยังไม่รู้ภาษาเล่ม → ตรวจได้แค่ว่าชนิดต้องไม่ปนกันและไม่ใช่อารบิก
    """
    if not program_language:
        return None
    return "thai" if program_language == "thai" else "roman"


def _check_front_page_numbers(rep, page_labels, page_ref, start_idx, stop_idx,
                              expected_style=None, page_texts=None, reported=(), ignore=()):
    """เลขหน้าส่วนนำ: ชนิดต้องตรงภาษาเล่ม และเรียงต่อเนื่อง ไม่ซ้ำ ไม่ข้าม

    เดิมตรวจเฉพาะค่าเลขหน้าของหน้าลงนาม 2 หน้าแรก (i/ii หรือ ก/ข) หน้าอื่นของส่วนนำ
    จึงไม่ถูกตรวจเลย ฟังก์ชันนี้ตรวจทั้งช่วง

    reported = หน้าที่กฎเลขหน้าหน้าลงนาม (_report_signature_page_labels) ฟ้องไปแล้ว —
    ไม่นับซ้ำในข้อ "ไม่ได้พิมพ์เลขหน้าไว้" / "เลขหน้าผิดชนิด" เล่มจริง 6538041 SHPP/D
    หน้าลงนามสองหน้าไม่มีเลขหน้า แล้วได้สามข้อจากความผิดเดียว: หน้าลงนาม 1 และ 2
    (สีส้ม) กับ "2 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 2 และ 3" (สีแดง) เจ้าหน้าที่สั่ง
    (ก.ย. 2569) "ข้อ 8 กับ 2 ตรวจเหมือนกัน เอาตามข้อ 2 ก็พอ" — ตรงกับกติกา ส.ค. 2569
    ที่ให้เลขหน้าหน้าลงนามเป็นสีส้มเพื่อไม่ให้ฟ้องสองข้อจากความผิดเดียว
    หน้าที่ฟ้องไปแล้วยังนับเป็นหน้าคั่นในการตรวจความต่อเนื่องเหมือนเดิม

    ignore = หน้าว่างจริง (อัปเดต 1.7) ไม่มีเลขหน้าแน่นอนและแจ้งเป็นข้อ PAGE.EMPTY แล้ว — ไม่นับทั้งเป็นหน้าที่อ่านเลข
    ไม่ได้และเป็นหน้าคั่นตอนตรวจความต่อเนื่อง
    """
    if stop_idx is None or stop_idx <= start_idx:
        return
    reported = set(reported or ())
    ignore = set(ignore or ())
    entries, unread = [], []
    for i in range(start_idx, stop_idx):
        if i in ignore:
            continue
        label = page_labels.get(i, "")
        style, value = _page_label_order(label)
        if style is None:
            unread.append(i)
        else:
            entries.append((i, label, style, value))

    if expected_style:
        main_style = expected_style
        want = _PAGE_LABEL_STYLE_NAME[expected_style]
        book = "เล่มหลักสูตรไทย" if expected_style == "thai" else "เล่มภาษาอังกฤษ"
        want_sentence = f"เลขหน้าส่วนนำของ{book}ต้องเป็น{want} ทั้งส่วน"
    else:
        # ไม่รู้ภาษาเล่ม → ยึดชนิดที่ใช้มากที่สุด (ไม่นับอารบิกซึ่งผิดแน่นอน)
        found = [s for _i, _lab, s, _v in entries if s != "arabic"]
        main_style = max(set(found), key=found.count) if found else None
        want = (_PAGE_LABEL_STYLE_NAME[main_style] if main_style
                else "เลขโรมัน (i, ii, iii) หรือพยัญชนะไทย (ก, ข, ค)")
        want_sentence = f"เลขหน้าส่วนนำต้องเป็น{want} ทั้งส่วน"

    off_style = [(i, lab, s) for i, lab, s, _v in entries
                 if s != main_style and i not in reported]
    if off_style:
        found_names = " / ".join(sorted({_PAGE_LABEL_STYLE_NAME[s]
                                         for _i, _lab, s in off_style}))
        shown = ", ".join(f'{page_ref(i)} ("{lab}")' for i, lab, _s in off_style[:5])
        more = f" และอีก {len(off_style) - 5} หน้า" if len(off_style) > 5 else ""
        rep.add("RED", "front_matter", "ส่วนนำ",
                f"มีเลขหน้าเป็น{found_names} {len(off_style)} หน้า: {shown}{more}",
                want_sentence, f"แก้เลขหน้าให้เป็น{want}", "PAGE.NUMBERING")

    seq = [e for e in entries if e[2] == main_style]
    if len(seq) > 1:
        problems, _first = _sequence_problems([(i, lab, v) for i, lab, _s, v in seq], ignore, main_style)
        if problems:
            observed = ", ".join(lab for _i, lab, _s, _v in seq)
            rep.add(PAGE_SEQUENCE_ZONE, "front_matter", "ส่วนนำ",
                    sequence_found(problems),
                    f"เลขหน้าต้องเรียงต่อเนื่องทีละหน้า ไม่ซ้ำ ไม่ข้าม (ที่พบ: {observed})",
                    "", "PAGE.NUMBERING_SEQUENCE")

    if unread:
        # แยกสองแบบ เพราะวิธีแก้คนละอย่าง
        #   หน้าที่ดึงข้อความได้ แต่ไม่มีบรรทัดเลขหน้า = เล่มไม่ได้ใส่เลขหน้ามาจริง
        #     ฟันธงได้ และบอกได้ว่าต้องเพิ่มเลขหน้า
        #   หน้าที่ดึงข้อความไม่ได้เลย = หน้าภาพ/สแกน ระบบไม่มีทางรู้ว่าพิมพ์เลขไว้ไหม
        #     จึงยังส่งให้เจ้าหน้าที่ดู ไม่ฟันธง
        # ทั้งสองแบบต้องบอก "แผ่นที่เท่าไรของไฟล์" เจ้าหน้าที่จะได้เปิดไปดูหน้านั้นได้
        # ไม่ใช่รู้แค่ว่า "มีหน้าที่อ่านไม่ออกอยู่ที่ไหนสักแห่ง"
        # ในรายการนี้ไม่ใช้ page_ref เพราะทุกหน้าในกลุ่ม "ไม่มีเลขหน้า" อยู่แล้ว
        # การขึ้นต้นทุกตัวด้วยคำว่า "หน้าไม่ระบุเลข" จึงเป็นการพูดซ้ำประโยคหลัก
        def _has_text(idx):
            if page_texts is None or idx >= len(page_texts):
                return False
            return bool((page_texts[idx] or "").strip())

        no_number = [i for i in unread if i not in reported and _has_text(i)]
        unreadable = [i for i in unread if i not in reported and not _has_text(i)]
        for group, zone, detail, rule_id, fix in (
            (no_number, "RED", "ไม่ได้พิมพ์เลขหน้าไว้", "PAGE.NUMBERING",
             "เพิ่มเลขหน้าให้ครบทุกหน้า"),
            (unreadable, UNCERTAIN_ZONE, "ระบบอ่านเลขหน้าไม่ได้ (อาจเป็นหน้าภาพ/สแกน)",
             "UNCERTAIN.REVIEW", "ตรวจด้วยตาว่าหน้าเหล่านี้มีเลขหน้าถูกต้องและต่อเนื่อง"),
        ):
            if not group:
                continue
            shown, more = _sheet_list(group)
            rep.add(zone, "front_matter", "ส่วนนำ",
                    f"{len(group)} หน้า{detail} คือแผ่นที่ {shown} ของไฟล์{more}",
                    f"ทุกหน้าต้องมีเลขหน้าเป็น{want}", fix, rule_id)


def _int_to_roman(value):
    """เลขโรมันตัวเล็ก (4 → "iv") — ใช้แสดงช่วงเลขหน้าส่วนนำ"""
    out = ""
    for number, symbol in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
                           (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while value >= number:
            out += symbol
            value -= number
    return out


def _page_label_of(style, value):
    """ลำดับเลขหน้า → ป้ายตามชนิดของเล่ม (ย้อนกลับของ _page_label_order) เช่น ("thai", 3) → "ค" """
    if style == "thai" and 1 <= value <= len(_THAI_PAGE_LETTERS):
        return _THAI_PAGE_LETTERS[value - 1]
    if style == "roman" and value >= 1:
        return _int_to_roman(value)
    return str(value)


def _sequence_problems(seq, ignore=(), style="arabic"):
    """จุดที่เลขหน้าเรียงไม่ต่อเนื่อง — seq = [(ดัชนีหน้า, เลขที่พิมพ์, ลำดับ)] เรียงตามหน้า

    คืน (รายการจุด, ดัชนีหน้าแรกที่พบ) ใช้ทั้งส่วนนำและส่วนเนื้อหา/ส่วนท้าย (อัปเดต 1.8)
    หน้าที่คั่นอยู่แต่อ่านเลขไม่ได้/ใช้ชนิดผิด ยังนับเป็นหน้าของเล่ม — เดิมส่วนนำ "ข้ามไปเลย" (continue) การตรวจ
    ความต่อเนื่องจึงเงียบทั้งช่วง ตอนนี้นับจำนวนหน้าที่คั่นแทน จึงยังฟันธงได้ว่าต่อเนื่องหรือไม่โดยไม่ต้องเดาว่า
    หน้าที่อ่านไม่ออกพิมพ์เลขอะไร · ยกเว้นหน้าว่างจริง (ignore อัปเดต 1.7)

    ถ้อยคำแต่ละจุด (อัปเดต 1.8.2 เจ้าของยืนยัน 28 ต.ค. 2569 — เดิม "กระโดดจาก A ไป B" ทุกแบบ ไม่บอกว่าซ้ำหรือขาดเลขอะไร)
      เลขเดียวกันติดกัน    'เลขหน้า "3" ถูกใช้ซ้ำ 2 หน้า' (หลายหน้า = จุดเดียว)
      ย้อนกลับ            'เลขหน้า 226–227 ซ้ำ (หลังหน้า "227" กลับไปเริ่ม "226" ใหม่)' ช่วง = เลขที่พิมพ์ไว้แล้วในส่วนนั้น
                          และพิมพ์อีกครั้งในช่วงที่ย้อนกลับ (ช่วงนั้นเรียงต่อเนื่องจากเลขใหม่) — เพิ่มเข้า 1.8.2 เจ้าของสั่ง
                          28 ต.ค. 2569: เดิมช่วง = เลขใหม่ถึงเลขก่อนหน้า 1, 2, 5, 1, 2 จึงได้ "1–5 ซ้ำ" ทั้งที่ 3–4 ไม่เคยพิมพ์ ·
                          เลขที่ซ้ำไม่ต่อเนื่องหรือไม่มีเลย 'เลขหน้าย้อนกลับ (หลังหน้า "5" กลับไปเริ่ม "1" ใหม่)' ไม่บอกช่วง
      ข้าม                'ข้ามเลขหน้า 153–154 (จาก "152" ไป "155")' เลขที่ขาด = จากเลขที่ควรเป็น (นับหน้าที่คั่นแล้ว)
      น้อยกว่าที่ควร       'เลขหน้า "12" ควรเป็น "13"' (มากกว่าเลขก่อนหน้า แต่มีหน้าที่คั่นอยู่ซึ่งอ่านเลขไม่ได้)
      สลับกันคู่เดียว       'เลขหน้า "12" กับ "13" สลับกัน (พิมพ์ "13" ก่อน "12")' (เพิ่มเข้า 1.8.2 28 ต.ค. 2569) — ควรเป็น X
                          แต่พบ X+1 แล้วหน้าถัดไปติดกันเป็น X และหน้าหลังจากนั้นกลับมาตรง (หรือคู่นี้เป็นท้ายส่วน)
                          เดิมได้ 3 จุด ข้าม/ซ้ำ/ข้าม · สลับเกินคู่เดียวติดกันใช้ถ้อยคำแบบอื่นตามเดิม
    ช่วงเลขแสดงเป็นชนิดเดียวกับเล่ม (style: "arabic" / "thai" ค–ง / "roman" iii–iv) คั่นด้วย "–"
    """
    ignore = set(ignore or ())

    def span(lo, hi):
        return _page_label_of(style, lo) if lo == hi else f"{_page_label_of(style, lo)}–{_page_label_of(style, hi)}"

    def between(a, b):
        """จำนวนหน้าที่คั่นระหว่างดัชนีหน้า a กับ b (ไม่นับหน้าว่างจริง)"""
        return sum(1 for j in range(a + 1, b) if j not in ignore)

    problems, first, dup_run, k = [], None, 1, 1
    while k < len(seq):
        prev_i, prev_lab, prev_v = seq[k - 1]
        cur_i, cur_lab, cur_v = seq[k]
        k += 1
        if cur_v == prev_v:
            dup_run += 1
            if k == len(seq) or seq[k][2] != cur_v:
                problems.append(f'เลขหน้า "{cur_lab}" ถูกใช้ซ้ำ {dup_run} หน้า')
                first = cur_i if first is None else first
                dup_run = 1
            continue
        dup_run = 1
        gap = between(prev_i, cur_i)
        want = prev_v + gap + 1
        if cur_v == want:
            continue
        # หน้าที่คั่นอยู่ไม่มีเลขหน้า (แจ้งแดง "ไม่ได้พิมพ์เลขหน้า" อยู่แล้ว) — เล่มนับหน้าพวกนั้นหรือไม่ก็ได้ เลขที่อยู่ในช่วงนี้จึงไม่ใช่
        # อีกข้อ (เล่มจริง 6 พ.ย. 2569 ได้ส้ม "เลขหน้า "ช" ควรเป็น "ฐ"" ซ้ำกับแดง 8 หน้าไม่มีเลข) · ข้ามจริงหรือย้อนกลับยังแจ้งตามเดิม
        if gap and prev_v < cur_v < want:
            continue
        first = cur_i if first is None else first
        nxt = seq[k] if k < len(seq) else None
        if (nxt and cur_v == want + 1 and nxt[2] == want and not between(cur_i, nxt[0])
                and (k + 1 == len(seq) or seq[k + 1][2] == want + 2 + between(nxt[0], seq[k + 1][0]))):
            problems.append(f'เลขหน้า "{nxt[1]}" กับ "{cur_lab}" สลับกัน (พิมพ์ "{cur_lab}" ก่อน "{nxt[1]}")')
            k += 2                      # หน้าที่สลับและหน้าหลังจากนั้นตรวจแล้ว
            continue
        if cur_v < prev_v:
            end = k
            while end < len(seq) and seq[end][2] == seq[end - 1][2] + between(seq[end - 1][0], seq[end][0]) + 1:
                end += 1
            again = sorted({v for _i, _lab, v in seq[k - 1:end]} & {v for _i, _lab, v in seq[:k - 1]})
            restart = f'(หลังหน้า "{prev_lab}" กลับไปเริ่ม "{cur_lab}" ใหม่)'
            if again and again[-1] - again[0] == len(again) - 1:
                problems.append(f'เลขหน้า {span(again[0], again[-1])} ซ้ำ {restart}')
            else:
                problems.append(f'เลขหน้าย้อนกลับ {restart}')
        elif cur_v > want:
            problems.append(f'ข้ามเลขหน้า {span(want, cur_v - 1)} (จาก "{prev_lab}" ไป "{cur_lab}")')
        else:
            problems.append(f'เลขหน้า "{cur_lab}" ควรเป็น "{_page_label_of(style, want)}"')
    return problems, first


def back_matter_restart(seq, sections, ignore=()):
    """ส่วนท้ายเล่มที่เลขหน้าอารบิกเริ่มใหม่ (อัปเดต 1.34 เจ้าของเลือก "Red" 17 ธ.ค. 2569) — PAGE.BACK_MATTER_RESTART

    seq = [(ดัชนีหน้า, เลขที่พิมพ์)] เรียงตามหน้า · sections = [(ชื่อส่วน, ดัชนีหน้าแรก)] ของส่วนท้าย (อ้างอิง/ภาคผนวก/ประวัติ)
    เริ่มใหม่ = ส่วนนั้นนับเลขหน้าจาก 1 ใหม่: หน้าแรกที่อ่านเลขได้มีเลขน้อยกว่าหน้าก่อนหน้า ไม่เกินเลขหน้าสุดท้ายของเนื้อหา
    และย้อนนับถึงหน้าแรกของส่วนแล้วได้ 1 พอดี (หน้าหัวข้อที่ไม่พิมพ์เลข นับเป็นหน้าของส่วนด้วย)
    เลขที่ย้อนแค่ไม่กี่หน้า (เล่มทดสอบ 3: บรรณานุกรมพิมพ์ 92 ต่อจาก 93) คือเลขซ้ำ ไม่ใช่เริ่มใหม่ — ยังเป็นข้อสังเกตตามเดิม
    เลขแรกไม่ใช่ 1 ต้องมีหน้าถัดไปในส่วนเดียวกันเรียงต่อกัน — เลขเดียวที่อ่านเพี้ยนกลางส่วนท้ายไม่ฟันธงแดง
    ไม่มีหน้าเนื้อหาที่อ่านเลขได้ / ส่วนนั้นอ่านเลขไม่ได้ = ไม่แจ้ง (คืน None) · การเริ่มเลขใหม่ในบทของเนื้อหาไม่อยู่ในกฎนี้
    คืนส่วนแรกที่เริ่มใหม่: ชื่อ, ตำแหน่งใน seq, ช่วงเลข, หน้าก่อนหน้า, ชื่อส่วนของหน้าก่อนหน้า ("" = เนื้อหา), เลขที่ควรเป็น
    """
    ignore = set(ignore or ())
    sections = sorted((s for s in sections if s[1] is not None), key=lambda s: s[1])
    if not sections or not seq:
        return None
    back_start = sections[0][1]
    body = [v for i, v in seq if i < back_start]
    if not body:
        return None
    body_last = body[-1]

    def between(a, b):
        return sum(1 for j in range(a + 1, b) if j not in ignore)

    def section_of(page):
        return next((name for name, start in reversed(sections) if page >= start), "")

    for at, (name, start) in enumerate(sections):
        stop = sections[at + 1][1] if at + 1 < len(sections) else None
        k = next((k for k, (i, _v) in enumerate(seq) if i >= start), None)
        if not k or (stop is not None and seq[k][0] >= stop):
            continue
        (prev_i, prev_v), (i, v) = seq[k - 1], seq[k]
        if v >= prev_v or v > body_last or v - sum(1 for j in range(start, i) if j not in ignore) != 1:
            continue
        end = k
        while (end + 1 < len(seq) and (stop is None or seq[end + 1][0] < stop)
               and seq[end + 1][1] == seq[end][1] + between(seq[end][0], seq[end + 1][0]) + 1):
            end += 1
        if v != 1 and end == k:
            continue
        return {"name": name, "index": k, "page": i, "first": v, "last": seq[end][1],
                "prev": prev_v, "prev_page": prev_i, "prev_name": section_of(prev_i),
                "want": prev_v + between(prev_i, i) + 1}
    return None


def continuous_last_page(seq, restart, ignore=()):
    """เลขหน้าสุดท้าย "ถ้านับต่อเนื่อง" จากหน้าก่อนจุดเริ่มใหม่ถึงหน้าสุดท้ายที่อ่านเลขได้ (ไม่นับหน้าว่างจริง)"""
    ignore = set(ignore or ())
    last_page = seq[-1][0]
    return restart["prev"] + sum(1 for j in range(restart["prev_page"] + 1, last_page + 1) if j not in ignore)


def back_matter_sections(pages):
    """หน้าแรกของแต่ละส่วนท้าย [(ชื่อส่วน, ดัชนีหน้า)] หลังหน้าหัวบทสุดท้าย — ตัวหาหัวข้อเดิมของส่วนท้ายเล่ม (อัปเดต 1.34)

    ใช้ตอนตรวจเลขหน้า ซึ่งมาก่อนการหาบทและส่วนท้ายเล่มใน run_check: หัวข้อดูจาก 3 บรรทัดต้นหน้าแบบลูปส่วนท้ายเล่ม
    (รายการอ้างอิง/บรรณานุกรม รวมชื่อที่ผิด เช่น "เอกสารอ้างอิง" · is_appendix_heading · is_biography_heading)
    หน้าหัวบทสุดท้าย = หน้าสุดท้ายที่ต้นหน้ามีบรรทัด "บทที่ N"/"CHAPTER N" — ไม่พบหัวบทเลย = ไม่รู้ว่าเนื้อหาจบที่ไหน คืน []
    ต้นหน้าส่วนท้ายที่ดันมี "บทที่ N" ทำให้หน้าหัวบทสุดท้ายเลื่อนไปหลังส่วนนั้น = หาส่วนไม่เจอ = ไม่แจ้ง (ไม่ฟันธงแดงผิด)
    """
    tops = [top_lines(t, 3) for t in pages]
    last_chapter = max((i for i, lines in enumerate(tops) if any(_chapter_match(l) is not None for l in lines)),
                       default=None)
    if last_chapter is None:
        return []
    found = {}
    sentences = appendix_sentence_lines(pages)       # "Appendix C presents …" ในย่อหน้า ไม่ใช่หัวข้อ (อัปเดต 2.11.1)
    for i in range(last_chapter + 1, len(pages)):
        for line in tops[i]:
            nl = norm(line)
            terms = sum(1 for group in (('REFERENCES', 'REFERENCE'), ('BIBLIOGRAPHY',),
                                        (norm('รายการอ้างอิง'),), (norm('บรรณานุกรม'),))
                        if any(w in nl for w in group))
            if (terms and (nl in N_REF or terms > 1)) or is_misnamed_reference_heading(line):
                found.setdefault("ref", (i, "บรรณานุกรม" if ("BIBLIOGRAPH" in nl or norm("บรรณานุกรม") in nl)
                                         and terms == 1 else "รายการอ้างอิง"))
            elif is_appendix_heading(line, i, sentences):
                found.setdefault("app", (i, "ภาคผนวก"))
            elif is_biography_heading(line, pages[i]):
                found.setdefault("bio", (i, "ประวัติผู้วิจัย"))
    return sorted(((name, i) for i, name in found.values()), key=lambda s: s[1])


def _report_back_matter_restart(rep, restart):
    """ข้อแดง PAGE.BACK_MATTER_RESTART (อัปเดต 1.34 เจ้าของเลือก "Red" 17 ธ.ค. 2569) จากผลของ back_matter_restart

    เล่มจริง: บทสุดท้ายจบหน้า 41 แล้วรายการอ้างอิงพิมพ์ 1–6 — เดิมได้แค่เหลือง "เลขหน้า 1–7 ซ้ำ" ทั้งที่ผิดแน่นอน
    อยู่ในฟังก์ชันของตัวเอง ไม่ใช่ใน run_check — รหัสกรณีของ rep.add เดิมใน run_check (ค่าที่เจ้าหน้าที่แก้ไว้) จึงไม่เลื่อน
    """
    if not restart:
        return
    page_range = f"หน้า {restart['first']}" + (f" ถึง {restart['last']}" if restart["last"] != restart["first"] else "")
    # เริ่มใหม่ที่ภาคผนวก/ประวัติหลังส่วนท้ายที่ต่อเนื่อง = หน้าก่อนหน้าไม่ใช่หน้าของเนื้อหา
    after = "" if restart["prev_name"] else " ซึ่งเป็นหน้าสุดท้ายของเนื้อหา"
    rep.add("RED", "end_matter", f"{restart['name']} ({page_range})",
            f"เลขหน้าของ{restart['name']}เริ่มที่ {restart['first']} ใหม่ หลังหน้า {restart['prev']}{after}",
            f"เลขหน้าต้องต่อเนื่องจากเนื้อหา คือเริ่มที่หน้า {restart['want']}",
            "แก้เลขหน้าของส่วนท้ายทั้งหมดให้ต่อจากหน้าสุดท้ายของเนื้อหา",
            "PAGE.BACK_MATTER_RESTART")


def sequence_found(problems):
    """ข้อความ "พบ" ของข้อเลขหน้าไม่ต่อเนื่อง — 5 จุดแรก + "และอีก N จุด\""""
    more = f" และอีก {len(problems) - 5} จุด" if len(problems) > 5 else ""
    return "เลขหน้าไม่ต่อเนื่อง: " + " และ ".join(problems[:5]) + more


def _sheet_list(group, limit=5):
    """แผ่นในไฟล์แบบที่ข้อเลขหน้าใช้ ("2, 3 และ 4") — คืน (รายการ, ท่อน " และอีก N หน้า" ถ้าเกิน limit)"""
    # แผ่นที่ติดกันรวมเป็นช่วง "6–13" (เจ้าของ 6 พ.ย. 2569: เดิม "6, 7, 8, 9 และ 10 ... และอีก 3 หน้า" เจ้าหน้าที่หาหน้าที่เหลือไม่เจอ)
    runs = []
    for i in sorted(group):
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    parts = [str(lo + 1) if lo == hi else f"{lo + 1}–{hi + 1}" for lo, hi in runs[:limit]]
    shown = " และ ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else parts[0]
    more = f" และอีก {len(runs) - limit} ช่วง" if len(runs) > limit else ""
    return shown, more


def _report_unnumbered_body_pages(rep, pages, page_labels, start_idx, edge_numbered, skip=()):
    """ส่วนเนื้อหาและส่วนท้าย: หน้าที่มีข้อความแต่ไม่ได้พิมพ์เลขหน้า — แดงข้อเดียว (อัปเดต 1.8 เจ้าของสั่ง 28 ต.ค. 2569)

    แบบเดียวกับกลุ่ม "ไม่ได้พิมพ์เลขหน้าไว้" ของส่วนนำ (_check_front_page_numbers) เดิมส่วนนี้ไม่มีข้อเทียบเท่า
    หน้าพวกนี้ถูกนับเป็นหน้าคั่นในการตรวจความต่อเนื่องแล้วผ่านไปเงียบ ๆ (ยังนับเป็นหน้าคั่นเหมือนเดิม)
    ไม่นับ: หน้าว่างจริง (PAGE.EMPTY) · หน้าที่ดึงข้อความไม่ได้หรือมีแค่เลขหน้า/ภาพ (PAGE.BLANK / UNCERTAIN ตามเดิม) ·
    หน้าที่อ่านเลขหน้าได้แม้เป็นชนิดอื่น (PAGE.HEADER ฟ้องอยู่แล้ว) · หน้าที่แถบหัว/ท้ายกระดาษมีสิ่งที่อาจเป็นเลขหน้า
    (edge_page_number_hint — เลขปน running head / หน้าแนวนอน / เลขติดตัวอักษร)
    สำรวจเล่มจริง 5 เล่ม (28 ต.ค. 2569): ไม่มีหน้าที่ template ตั้งใจไม่พิมพ์เลข — หน้าแรกของบท หน้าแนวนอน
    หน้าคั่นภาคผนวก และหน้าประวัติมีเลขหน้าทุกหน้า
    """
    skip = set(skip or ())
    missing = [i for i in range(start_idx, len(pages))
               if i not in skip and i not in edge_numbered and not page_labels.get(i)
               and not _is_blank_page_text(pages[i])]
    if not missing:
        return
    shown, more = _sheet_list(missing)
    rep.add("RED", "body/end", "ส่วนเนื้อหา และส่วนท้าย",
            f"{len(missing)} หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ {shown} ของไฟล์{more}",
            "ทุกหน้าต้องมีเลขหน้าอารบิก", "เพิ่มเลขหน้าให้ครบทุกหน้า", "PAGE.NUMBERING")


# หน้าแรกของบทไม่มีเลขหน้า (อัปเดต 2.11.1 · เจ้าของสั่ง 1 ม.ค. 2570 "หน้าแรกของแต่ละบทมันไม่มีเลขหน้า อยากให้ปรับการแจ้ง"
# แล้วอนุมัติร่างถ้อยคำ "ใช้แบบนี้") — เล่มจริงที่หน้าแรกของบทที่ 1–6 ไม่มีเลข ได้แดง 2 ข้อ "เลขหน้าอารบิกแรกที่พบคือ 2" กับ
# "6 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ …" ซึ่งไม่บอกว่าเป็นหน้าแรกของบท และไม่บอกเลขที่ต้องเติม
CHAPTER_PAGE_NUMBER_EXPECTED = "ทุกหน้าต้องมีเลขหน้าอารบิก รวมหน้าแรกของบท"
CHAPTER_PAGE_NUMBER_FIX = "เติมเลขหน้าที่มุมขวาบน"


def unnumbered_chapter_first_pages(pages, page_labels, chapters, edge_numbered, skip=()):
    """[(เลขบท, ดัชนีหน้า, เลขหน้าที่ควรเป็น หรือ None)] ของหน้าแรกของบทที่ไม่มีเลขหน้า (อัปเดต 2.11.1)

    chapters = หัวบทบทละตัว (pick_chapter_headings ของ body_ch: เลขบทซ้ำใช้ตัวที่ชื่อตรงสารบัญ ไม่มีก็ตัวแรก) · ข้อยกเว้นเดียวกับ _report_unnumbered_body_pages: หน้าว่างจริง (skip)
    หน้าที่มีแต่เลขหน้า/ภาพ หน้าที่แถบหัว/ท้ายกระดาษมีสิ่งที่อาจเป็นเลขหน้า (edge_numbered) และหน้าที่อ่านเลขได้แม้เป็นชนิดอื่น
    เลขที่ควรเป็น — คำนวณจากหน้าที่อ่านเลขอารบิกได้ก่อนและหลัง (ในส่วนเนื้อหาขึ้นไป) ที่สอดคล้องกันเท่านั้น หน้าว่างจริงไม่นับเลข
    แบบตัวตรวจความต่อเนื่อง · บทแรกไม่มีหน้าก่อนให้เทียบ ใช้หน้าถัดไปได้เมื่อได้เลข 1 (หน้าถัดไปคือ 2) · ไม่สอดคล้อง/ไม่มีให้เทียบ
    = None (บอกแค่ว่าขาด ไม่เดา)
    """
    skip = set(skip or ())
    first = {}
    for chapter in chapters:
        first.setdefault(chapter[0], chapter[2])
    if not first:
        return []
    start = min(first.values())
    numbers = {i: int(label) for i, label in page_labels.items() if i >= start and str(label).isdigit()}

    def steps(a, b):
        return sum(1 for k in range(a + 1, b + 1) if k not in skip)

    out = []
    for number in sorted(first):
        i = first[number]
        if i in skip or i in edge_numbered or page_labels.get(i) or _is_blank_page_text(pages[i]):
            continue
        before = max((k for k in numbers if k < i), default=None)
        after = min((k for k in numbers if k > i), default=None)
        want = None
        if after is not None:
            from_after = numbers[after] - steps(i, after)
            if before is None:
                want = 1 if from_after == 1 and i == start else None
            elif numbers[before] + steps(before, i) == from_after:
                want = from_after
        out.append((number, i, want if want and want > 0 else None))
    return out


def first_label_after_unnumbered_chapter_one(seq, first_chapter, page_labels, pages, edge_numbered, skip=()):
    """เลขอารบิกแรกที่พบ (seq[0]) เป็น 2 เพราะหน้าแรกของบทที่ 1 ไม่มีเลข และหน้าถัดไปคือ 2 — ข้อ "เลขหน้าอารบิกแรกที่พบคือ 2"
    ไม่ต้องแจ้ง ข้อหน้าแรกของบทแจ้งแทน (อัปเดต 2.11.1) · ข้อยกเว้นเดียวกับ unnumbered_chapter_first_pages"""
    skip = set(skip or ())
    if not seq or seq[0][1] != 2 or first_chapter is None or seq[0][0] <= first_chapter:
        return False
    i = first_chapter
    if i in skip or i in edge_numbered or page_labels.get(i) or _is_blank_page_text(pages[i]):
        return False
    return sum(1 for k in range(i + 1, seq[0][0] + 1) if k not in skip) == 1


def _report_unnumbered_chapter_pages(rep, missing, first_label=None):
    """แดง PAGE.NUMBERING ข้อเดียว — หน้าแรกของบทที่ไม่มีเลขหน้า ถ้อยคำที่เจ้าของอนุมัติ 1 ม.ค. 2570 (อัปเดต 2.11.1)

    missing = unnumbered_chapter_first_pages · วิธีแก้บรรทัดละบท "บทที่ N หน้า M" เฉพาะบทที่คำนวณเลขได้ ·
    first_label = (ตำแหน่ง, เลข) ของข้อ "เลขหน้าอารบิกแรกที่พบคือ 2" ที่ run_check งดไว้ เพราะคิดว่าหน้าแรกของบทที่ 1 อธิบายได้
    แต่ตัวหาบทของส่วนเนื้อหาไม่ได้ให้บทที่ 1 เลข 1 — แจ้งข้อเดิมที่นี่แทน (ไม่หาย) · อยู่ในฟังก์ชันของตัวเอง รหัสกรณีใน run_check ไม่เลื่อน
    """
    if first_label and not any(number == 1 and want == 1 for number, _i, want in missing):
        rep.add("RED", "body", first_label[0], f"เลขหน้าอารบิกแรกที่พบคือ {first_label[1]}",
                "เลขหน้าอารบิกต้องเริ่มที่ 1 ณ บทที่ 1", "แก้การตั้งเลขหน้า", "PAGE.NUMBERING")
    if not missing:
        return
    chapters = _chapter_list([number for number, _i, _w in missing])
    rows = [f"บทที่ {number} หน้า {want}" for number, _i, want in missing if want is not None]
    rep.add("RED", "body", f"หน้าแรกของบทที่ {chapters}", f"หน้าแรกของบทที่ {chapters} ไม่มีเลขหน้า", CHAPTER_PAGE_NUMBER_EXPECTED,
            "\n".join([CHAPTER_PAGE_NUMBER_FIX] + rows), "PAGE.NUMBERING")


def strip_name_prefix(name):
    """Remove honorifics that must not be printed as part of the student name.

    ใช้ตัวตัดชุดเดียวกับตัวนำเข้า eThesis (thai_text.strip_student_title) — เดิมรู้จักแค่ นาย/นาง/นางสาว/ดร./Mr/Mrs/Miss/Ms/Dr
    ชื่อที่เจ้าหน้าที่พิมพ์ในฟอร์มเองพร้อมยศ ("VDC Lt Col ...") จึงยังมียศติดไปเทียบกับเล่มที่พิมพ์ชื่อล้วนตามกติกา
    """
    return strip_student_title(soft(name))


def person_name_sentence_case(name):
    """Convert the approved English name to the mixed-case form used in templates."""
    name = strip_name_prefix(name)
    return ' '.join(part[:1].upper() + part[1:].lower() for part in name.split())


def cover_required_items(doc_type, program_language):
    """Return display labels and exact fixed cover text required by the selected template."""
    if program_language == "thai":
        type_text = {
            "THESIS": "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
            "THEMATIC PAPER": "สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
            "INDEPENDENT STUDY": "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
        }.get(doc_type, "")
        return (
            ("ข้อความประเภทงาน", type_text),
            ("ชื่อบัณฑิตวิทยาลัยและมหาวิทยาลัย", "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล"),
            ("ข้อความลิขสิทธิ์", "ลิขสิทธิ์ของมหาวิทยาลัยมหิดล"),
        )
    article = "AN" if doc_type == "INDEPENDENT STUDY" else "A"
    work_name = doc_type or "THESIS"
    return (
        ("ข้อความประเภทงาน", f"{article} {work_name} SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS FOR THE DEGREE OF"),
        ("ชื่อบัณฑิตวิทยาลัย", "FACULTY OF GRADUATE STUDIES"),
        ("ชื่อมหาวิทยาลัย", "MAHIDOL UNIVERSITY"),
        ("ข้อความลิขสิทธิ์", "COPYRIGHT OF MAHIDOL UNIVERSITY"),
    )


# ข้อความประเภทงานที่ถูกต้องทุกแบบ (อัปเดต 2.4) — ใช้เมื่อไม่มีข้อมูลอนุมัติ จึงไม่รู้ประเภทเล่มและภาษาหลักสูตร
_COVER_WORK_TYPES = ("THESIS", "THEMATIC PAPER", "INDEPENDENT STUDY")
_COVER_TYPE_MIN_SCORE = 3


def cover_type_sentences(program_language):
    """ข้อความประเภทงานบนปกทั้งสามประเภทของภาษานั้น ("thai" / อื่น ๆ = อังกฤษ) ตาม cover_required_items"""
    return tuple(dict(cover_required_items(work, program_language))["ข้อความประเภทงาน"] for work in _COVER_WORK_TYPES)


def cover_type_text_unapproved(cover_text):
    """(ข้อความที่พิมพ์, "thai"/"en") เมื่อปกพิมพ์ข้อความประเภทงานใกล้เคียงแต่ไม่ตรงข้อใดเลย — ("", "") ถ้าตรงแล้วหรือไม่พบ
    (อัปเดต 2.4 เจ้าของสั่ง: ตรวจในโหมดไม่มีข้อมูลอนุมัติด้วย)

    ใกล้เคียง = _best_cover_match ได้ตั้งแต่ 0.8 (เกณฑ์เดียวกับโหมดมีข้อมูลอนุมัติ) · ไม่พบข้อความแบบนี้บนปกเลยไม่แจ้ง
    (วัดกับคลัง: ไฟล์ที่ไม่ใช่เล่ม — ใบรับ Turnitin รายงานผลตรวจ หน้าข้อมูล eThesis — ได้ไม่เกิน 0.48 ทุกไฟล์)
    ต้องเป็นหน้าปกจริง: cover_page_score ตั้งแต่ _COVER_TYPE_MIN_SCORE (สิ่งที่ควรมีบนปกอย่างน้อย 3 ใน 4) — รายงานผลตรวจที่พิมพ์ออกมา
    ยกข้อความประเภทงานไว้ในเครื่องหมายคำพูดได้ 2 คะแนน (คลัง) · ปกที่ข้อความประเภทงานผิดยังมีอีก 3 อย่างให้นับ
    """
    if cover_page_score(cover_text) < _COVER_TYPE_MIN_SCORE:
        return "", ""
    best = ("", 0.0, "")
    for language in ("en", "thai"):
        for sentence in cover_type_sentences(language):
            if spelled_in(sentence, cover_text):
                return "", ""
            snippet, ratio = _best_cover_match(sentence, cover_text)
            if snippet and ratio > best[1]:
                best = (snippet, ratio, language)
    return (_with_line_lead(best[0], cover_text), best[2]) if best[1] >= 0.8 else ("", "")


def _with_line_lead(snippet, cover_text):
    """ยกคำต้นบรรทัดที่อยู่หน้าข้อความที่พบมาด้วย (ไม่เกิน 4 คำ) — ช่วงที่ใกล้เคียงที่สุดอาจเริ่มที่ "SUBMITTED ..."
    แล้วตกคำนำหน้าที่พิมพ์ผิด เช่น "A PAPER" ไป ทั้งที่คำนั้นคือส่วนที่ผิด (อัปเดต 2.4 เล่มจริง)"""
    head = " ".join(snippet.split()[:2])
    for line in (cover_text or "").splitlines():
        line = soft(line)
        at = line.find(head) if head else -1
        if at > 0 and 1 <= len(line[:at].split()) <= 4:
            return f"{line[:at].strip()} {snippet}"
    return snippet


def _report_cover_type_unapproved(rep, cover_text):
    """ข้อความประเภทงานบนปกในโหมดไม่มีข้อมูลอนุมัติ (อัปเดต 2.4) — แดง FRONT.COVER_REQUIRED ถ้อยคำ found เดียวกับโหมดมีข้อมูล"""
    printed, language = cover_type_text_unapproved(cover_text)
    if not printed:
        return
    if language == "thai":
        expected = ('ต้องขึ้นต้นด้วย "วิทยานิพนธ์นี้", "สารนิพนธ์นี้" หรือ "การค้นคว้าอิสระนี้" ตามประเภทเล่ม '
                    'แล้วต่อด้วย "เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"')
    else:
        expected = ('ต้องขึ้นต้นด้วย "A THESIS", "A THEMATIC PAPER" หรือ "AN INDEPENDENT STUDY" ตามประเภทเล่ม '
                    'แล้วต่อด้วย "SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS FOR THE DEGREE OF"')
    rep.add("RED", "front_matter", "หน้าปก", f'หน้าปกพิมพ์ "{printed}" ไม่ตรงข้อความบังคับ (ข้อความประเภทงาน)',
            expected, "แก้ข้อความบนหน้าปกให้ตรง template ทางการทุกตัวอักษร", "FRONT.COVER_REQUIRED")


# "สิ่งที่ควรอยู่บนหน้าปก" — ให้คะแนนจากเนื้อความทั้งหน้า ไม่ผูกกับบรรทัดใดบรรทัดหนึ่ง
#
# จับข้อความเดียวแบบเป๊ะ ๆ ไม่พอ: พิมพ์ผิดตัวเดียวในบรรทัดลิขสิทธิ์ (ซึ่งเป็นความผิด
# ที่ระบบมีไว้จับพอดี) ก็ทำให้หาหน้าปกไม่เจอทั้งหน้า วัดกับเล่มจริงแล้วยืนยัน
# ให้นับ "สิ่งที่ควรมี" หลายอย่างแทน พิมพ์ผิดหนึ่งจุดจึงเหลืออีกสามอย่างให้ยึด
# เก็บทั้งคำไทยและคำอังกฤษ เพื่อให้หาเจอโดยไม่ต้องรู้ภาษาของหลักสูตรก่อน
_COVER_MARKERS = (
    ("ลิขสิทธิ์", ("COPYRIGHT", norm("ลิขสิทธิ์"))),
    ("บัณฑิตวิทยาลัย", (norm("FACULTY OF GRADUATE STUDIES"), norm("บัณฑิตวิทยาลัย"))),
    ("มหาวิทยาลัยมหิดล", (norm("MAHIDOL UNIVERSITY"), norm("มหาวิทยาลัยมหิดล"))),
    ("ข้อความประเภทงาน", (norm("SUBMITTED IN PARTIAL FULFILLMENT"),
                          norm("เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"))),
)

# "สิ่งที่หน้าปกต้องไม่มี" — ชื่อบัณฑิตวิทยาลัยกับชื่อมหาวิทยาลัยไปโผล่บนหน้าลงนาม
# และหน้าบทคัดย่อด้วย (2 จาก 4 ข้อ) คำกลุ่มนี้จึงเป็นตัวแยกสองหน้านั้นออกจากหน้าปก
# วัดกับเล่มจริงสามเล่ม: หน้าปกไม่มีคำกลุ่มนี้เลยสักเล่ม ส่วนหน้าลงนาม/บทคัดย่อมีทุกหน้า
_NOT_COVER_MARKERS = tuple(norm(w) for w in (
    "ENTITLED", "ABSTRACT", "บทคัดย่อ", "คณะกรรมการ",
    "ADVISORY COMMITTEE", "EXAMINATION COMMITTEE", "อาจารย์ที่ปรึกษา", "คณบดี",
))


def cover_page_score(text):
    """คะแนนความเป็นหน้าปกของหน้าหนึ่ง = สิ่งที่ควรมี ลบ สิ่งที่ต้องไม่มี

    ใช้หักลบแทนการตัดทิ้ง เพราะชื่อเรื่องบางเล่มอาจมีคำอย่าง ABSTRACT อยู่จริง
    ถ้าตัดทิ้งทันทีจะหาหน้าปกของเล่มนั้นไม่เจอเลย
    """
    nt = norm(text)
    want = sum(1 for _label, alts in _COVER_MARKERS if any(a in nt for a in alts))
    avoid = sum(1 for w in _NOT_COVER_MARKERS if w in nt)
    return want - avoid


# ---------- "เล่มนี้ทำเป็นภาษาอะไร" ----------
# เล่มไทยกับเล่มอังกฤษใช้ template คนละชุด "ข้อความตายตัวของ template" จึงเป็นตัวบอก
# ภาษาของเล่มที่ตรงที่สุด ไม่ต้องเดาจากสัดส่วนตัวอักษรบนหน้า — เล่มไทยที่มีศัพท์อังกฤษ
# เยอะจะหลอกวิธีนับสัดส่วนได้ (ปัญหาเดียวกับที่ title_script เจอ)
#
# ไม่ใช้ชนิดเลขหน้าส่วนนำ (ก ข ค / i ii iii) เป็นสัญญาณ เพราะ PAGE.NUMBERING ตรวจ
# เรื่องนั้นอยู่แล้ว ถ้าเอามาปนกันจะกลายเป็นกฎเดียวที่ตัดสินสองเรื่องพร้อมกัน
BOOK_LANGUAGE_PARTS = {
    "cover": "หน้าปก",
    "signature": "หน้าลงนาม",
    "chapter": "หัวบทในเนื้อหา",
}
LANGUAGE_NAME = {"thai": "ภาษาไทย", "en": "ภาษาอังกฤษ"}
# บอกให้ชัดว่าที่เหลือ "ไม่ได้ตรวจ" ไม่ใช่ "ตรวจแล้วผ่าน" — แต่ไม่นับเป็นจุดผิด
# เพราะเจ้าหน้าที่สั่งว่ากรณีนี้ต้องมีจุดผิดข้อเดียว
BOOK_LANGUAGE_STOPPED = ("ส่วนอื่นทั้งหมดของเล่ม "
                         "(ระบบหยุดตรวจเมื่อภาษาของเล่มไม่ตรงกับที่ได้รับอนุมัติ)")


def _join_and(names):
    """ต่อรายการด้วยคำว่า "และ" ไม่ใช้สัญลักษณ์ ตามกติกาข้อความสรุป"""
    names = [n for n in names if n]
    if len(names) <= 1:
        return names[0] if names else ""
    return " และ ".join([", ".join(names[:-1]), names[-1]])


# ---------- ประเภทเล่มที่เล่มเขียนไว้ ต้องตรงกับที่ได้รับอนุมัติ ----------
# เจ้าหน้าที่สั่ง (ก.ย. 2569) หลังเล่ม 6838776 TMCT/M: eThesis อนุมัติเป็นสารนิพนธ์ แต่เล่มเขียน
# INDEPENDENT STUDY ทั้งเล่ม "ให้ฟ้องด้วย"
#
# template วางคำระบุประเภทไว้ตายตัวสามที่ (วัดจากเล่มจริงครบ 8 เล่ม ทั้งสามประเภทและทั้งสองภาษา)
#   หน้าปก       "A THESIS SUBMITTED ..." / "วิทยานิพนธ์นี้เป็นส่วนหนึ่ง ..."
#   หน้าลงนาม    บรรทัด "Thesis" เดี่ยว ๆ และ "Thesis Advisory/Examination Committees"
#                / "คณะกรรมการที่ปรึกษาวิทยานิพนธ์" / "คณะกรรมการสอบวิทยานิพนธ์"
#   บทคัดย่อ     "THESIS ADVISORY COMMITTEE:" / "คณะกรรมการที่ปรึกษาวิทยานิพนธ์:"
# อ่านเฉพาะตำแหน่งเหล่านี้ ไม่ค้นคำทั้งหน้า — เนื้อความบทคัดย่อเขียน "this thesis" ได้ตามปกติ
#
# DISSERTATION / ดุษฎีนิพนธ์ ไม่ใช่ประเภทที่อนุมัติได้ (eThesis มีแค่สามประเภท ปริญญาเอกก็เป็น
# THESIS / วิทยานิพนธ์) แต่ถ้าพิมพ์อยู่ตรงตำแหน่งเหล่านี้ = ประเภทเล่มไม่ตรง เล่มที่ 4 (ป.เอก
# หลักสูตรไทย) เขียน "DISSERTATION ADVISORY COMMITTEE" ในบทคัดย่ออังกฤษ เจ้าหน้าที่ยืนยัน
# (ก.ย. 2569) ว่าต้องเป็น THESIS "ต้องแก้ไข"
DOC_TYPE_NAME_EN = {"THESIS": "THESIS", "THEMATIC PAPER": "THEMATIC PAPER",
                    "INDEPENDENT STUDY": "INDEPENDENT STUDY", "DISSERTATION": "DISSERTATION"}
DOC_TYPE_NAME_TH = {"THESIS": "วิทยานิพนธ์", "THEMATIC PAPER": "สารนิพนธ์",
                    "INDEPENDENT STUDY": "การค้นคว้าอิสระ", "DISSERTATION": "ดุษฎีนิพนธ์"}
_DOC_TYPE_EN_WORD = r"(THESIS|THEMATIC\s+PAPER|INDEPENDENT\s+STUDY|DISSERTATION)"
_DOC_TYPE_EN_SPOTS = tuple(re.compile(p, re.I) for p in (
    rf"\bAN?\s+{_DOC_TYPE_EN_WORD}\s+SUBMITTED\b",
    rf"^\s*(?:AN?\s+)?{_DOC_TYPE_EN_WORD}\s*$",
    rf"\b{_DOC_TYPE_EN_WORD}\s+ENTITLED\b",
    rf"\b{_DOC_TYPE_EN_WORD}\s+(?:ADVISORY|EXAMINATION)\s+COMMITTEES?\b",
))
_DOC_TYPE_TH_SPOTS = ("{}นี้เป็นส่วนหนึ่ง", "คณะกรรมการที่ปรึกษา{}", "คณะกรรมการสอบ{}")
_THAI_CHAR = re.compile(r"[\u0E00-\u0E7F]")
_DOC_TYPE_BY_EN = {norm(name): key for key, name in DOC_TYPE_NAME_EN.items()}


def doc_types_printed(page_text):
    """ประเภทเล่มที่หน้านี้เขียนไว้ตรงตำแหน่งของ template — [(ประเภท, คำที่พิมพ์), ...]"""
    found = []
    for line in (page_text or "").splitlines():
        match = next((m for m in (p.search(line) for p in _DOC_TYPE_EN_SPOTS) if m), None)
        if match:
            found.append((_DOC_TYPE_BY_EN[norm(match.group(1))], soft(match.group(1))))
            continue
        nl = norm(line)
        for key, name in DOC_TYPE_NAME_TH.items():
            if nl == norm(name) or any(norm(spot.format(name)) in nl for spot in _DOC_TYPE_TH_SPOTS):
                found.append((key, name))
                break
    return found


def doc_type_check(approved_type, program_language, spots, ethesis_type=""):
    """ประเภทเล่มที่แต่ละจุดเขียนไว้ เทียบกับประเภทที่เจ้าหน้าที่ระบุ

    spots = [(ตำแหน่ง, ข้อความของหน้า), ...] ตามลำดับในเล่ม หน้าปกมาก่อน
    คืน (แถวในตารางผลเทียบ, [(สี, ตำแหน่ง, ที่พบ, ควรเป็น, ต้องแก้), ...],
         ประเภทที่ใช้เทียบข้อความบังคับบนหน้าปก)

    approved_type = ค่าที่เจ้าหน้าที่เลือกในแบบฟอร์ม — เจ้าหน้าที่สั่ง (ก.ย. 2569) "ถ้าข้อมูลที่อ่านมา
                    แล้วเจ้าหน้าที่เปลี่ยนด้วยมือ ให้เชื่อเจ้าหน้าที่ และดำเนินการตรวจ" เล่มไม่ตรงกับ
                    ค่านี้ = แดง
    ethesis_type  = ค่าที่อ่านได้จากไฟล์ eThesis ใช้เป็นข้อมูลประกอบเมื่อต่างจากที่เลือกเท่านั้น
                    ไม่เอามาตัดสินเล่ม (เล่ม 6237950 PHPH/M: ไฟล์อ่านได้ "วิทยานิพนธ์"
                    เจ้าหน้าที่แจ้งว่าเป็นสารนิพนธ์ ต้องตรวจตามแนวสารนิพนธ์)

    จุดผิดหลายหน้ารวมเป็นข้อเดียว เพราะนักศึกษาแก้เรื่องเดียว (เปลี่ยนประเภทเล่ม) ส่วนตาราง
    ผลเทียบลงทุกจุดที่อ่านเจอ ทั้งตอนตรงและไม่ตรง จะได้แยก "ตรวจแล้วผ่าน" กับ "ไม่ได้ตรวจ" ออก

    หน้าปกที่เขียนประเภทอื่น ถูกฟ้องในข้อนี้แล้ว ข้อความบังคับบนปกจึงเทียบกับประเภทที่ปกเขียนเอง
    (ยังจับคำพิมพ์ผิดอื่นได้) — ถ้าเทียบกับประเภทที่อนุมัติ จะได้อีกข้อที่บอกว่าปก "ขาด
    A THEMATIC PAPER" ทั้งที่ปกเขียน AN INDEPENDENT STUDY อยู่ นักศึกษาอ่านแล้วจะเติมซ้อน
    """
    if not approved_type:
        return [], [], approved_type
    ethesis_type = ethesis_type if ethesis_type and ethesis_type != approved_type else ""
    printed = [(spot, doc_types_printed(text)) for spot, text in spots]
    wrong = [spot for spot, found in printed if any(t != approved_type for t, _ in found)]
    rows = []
    if any(found for _, found in printed):
        rows.append(("ข้อมูลอนุมัติ", "fail" if wrong else "pass",
                     f'"{doc_type_name(approved_type, program_language)}"'))
        if ethesis_type:
            # ไฟล์ eThesis เขียนคนละอย่างกับที่เจ้าหน้าที่เลือก — ลงตารางให้เห็น แต่ไม่ตัดสิน
            rows.append(("ไฟล์ eThesis", "skipped",
                         f'"{doc_type_name(ethesis_type, program_language)}" '
                         "— ระบบตรวจตามประเภทที่เจ้าหน้าที่เลือก"))
        for spot, found in printed:
            if found:
                words = dict.fromkeys(word for _, word in found)
                rows.append((spot, "fail" if spot in wrong else "pass",
                             ", ".join(f'"{word}"' for word in words)))

    def item(zone, want_type, spots_off, fix):
        want = doc_type_name(want_type, program_language)
        # ชื่อที่บอกให้แก้ ใช้ภาษาของคำที่หน้านั้นพิมพ์ ไม่ใช่ภาษาของเล่ม — เล่มไทยพิมพ์คำอังกฤษ
        # ในบทคัดย่ออังกฤษ (เล่มที่ 4 "DISSERTATION") ถ้าใช้ภาษาของเล่ม จะได้ "เล่มเขียนว่า
        # ดุษฎีนิพนธ์ ต้องแก้เป็นวิทยานิพนธ์" ทั้งที่หน้านั้นต้องแก้เป็น THESIS
        off = [(t, word) for spot, found in printed if spot in spots_off
               for t, word in found if t != want_type]

        def named(doc_type, word):
            return (DOC_TYPE_NAME_TH if _THAI_CHAR.search(word) else DOC_TYPE_NAME_EN)[doc_type]

        names = dict.fromkeys(named(t, word) for t, word in off)
        fix_to = dict.fromkeys(named(want_type, word) for _, word in off)
        must_be = (f'ประเภทเล่มที่ได้รับอนุมัติคือ "{want}" ต้องแก้ทุกจุดเป็น '
                   + " หรือ ".join(f'"{name}"' for name in fix_to)
                   + (" ตามภาษาของหน้า" if len(fix_to) > 1 else ""))
        if "หน้าปก" in spots_off:
            cover_sentence = dict(cover_required_items(want_type, program_language))["ข้อความประเภทงาน"]
            must_be += f' โดยหน้าปกต้องเป็น "{cover_sentence}"'
        return (zone, _join_and(spots_off),
                "ประเภทเล่มไม่ตรงกับที่ได้รับอนุมัติ เล่มเขียนว่า "
                + " และ ".join(f'"{name}"' for name in names),
                must_be, fix)

    issues = []
    if wrong:
        issues.append(item("RED", approved_type, wrong,
                           "ตรวจว่าประเภทเล่มที่เลือกไว้ถูกต้อง ถ้าถูกต้องแล้วจึงส่งกลับให้นักศึกษาแก้ทุกจุด"))
    cover_wrong = [t for t, _ in (printed[0][1] if printed and printed[0][0] == "หน้าปก" else [])
                   if t != approved_type]
    return rows, issues, (cover_wrong[0] if cover_wrong else approved_type)


def doc_type_name(doc_type, program_language):
    """ชื่อประเภทเล่มตามภาษาของเล่ม — เล่มไทยเขียน "สารนิพนธ์" เล่มอังกฤษเขียน "THEMATIC PAPER" """
    names = DOC_TYPE_NAME_TH if program_language == "thai" else DOC_TYPE_NAME_EN
    return names.get(doc_type, doc_type)


def _cover_language_markers(doc_type, language):
    return [norm(text) for _label, text in cover_required_items(doc_type, language) if text]


def _one_sided(thai_hits, en_hits, need=1):
    """ภาษาที่สัญญาณหนึ่งตัวชี้ — ต้องเจอข้างเดียวเท่านั้น เจอทั้งสองข้างถือว่าบอกไม่ได้"""
    if thai_hits >= need and en_hits == 0:
        return "thai"
    if en_hits >= need and thai_hits == 0:
        return "en"
    return ""


def book_language_signals(pages, cover_idx=0, doc_type=""):
    """สัญญาณภาษาของเล่มสามตัว แต่ละตัวคืน "thai" / "en" / "" (บอกไม่ได้)

    หน้าปก      ข้อความบังคับตาม template ของแต่ละภาษา (cover_required_items)
    หน้าลงนาม   ประโยค template ที่ตามหลังชื่อเรื่อง (SIGNATURE_TEMPLATE_TH/_EN)
    หัวบท       คำนำหน้าหัวบท "บทที่ N" หรือ "CHAPTER N"
    """
    pages = list(pages or [])
    blank = {"cover": "", "signature": "", "chapter": ""}
    if not pages:
        return blank
    cover_idx = min(max(cover_idx, 0), len(pages) - 1)

    cover = norm(pages[cover_idx])
    cover_lang = _one_sided(
        sum(1 for m in _cover_language_markers(doc_type, "thai") if m in cover),
        sum(1 for m in _cover_language_markers(doc_type, "international") if m in cover),
        need=2,
    )

    # หน้าลงนามอยู่ถัดจากหน้าปกเสมอตามลำดับที่ประกาศกำหนด
    after_cover = norm("\n".join(pages[cover_idx + 1:cover_idx + 4]))
    sig_lang = _one_sided(int(norm(SIGNATURE_TEMPLATE_TH_TAIL) in after_cover),
                          int(norm(SIGNATURE_TEMPLATE_EN) in after_cover))

    thai_ch = en_ch = 0
    for text in pages:
        for line in top_lines(text, 6):
            if _chapter_match(line) is None:
                continue
            if norm(line).startswith("CHAPTER"):
                en_ch += 1
            else:
                thai_ch += 1
    # "script" ไม่ใช่ส่วนหนึ่งของเล่ม จึงไม่ถูกนับใน wrong_parts (ซึ่งวนเฉพาะสามคีย์แรก)
    # เป็นตัวสำรองที่ book_language หยิบใช้ต่อเมื่อสามคีย์แรกเงียบหมด
    return {"cover": cover_lang, "signature": sig_lang,
            "chapter": _one_sided(thai_ch, en_ch),
            "script": book_language_by_script(pages)}


# เกณฑ์ของตัวสำรอง "สัดส่วนตัวอักษร" — เว้นช่องว่างตรงกลางไว้กว้างมากโดยตั้งใจ
# วัดกับเล่มจริง: เล่มอังกฤษได้ไทย 0.1% กับ 3.7% (เล่ม 3.7% มีบทคัดย่อไทยเต็ม ๆ อยู่ด้วย)
# ส่วนเล่มไทยได้ไทย 96.1% ช่องว่างระหว่าง 3.7% กับ 96.1% กว้างพอให้เล่มที่มีภาคผนวก
# ภาษาไทยยาว ๆ ในเล่มอังกฤษก็ยังไม่หลุดมาถึงเกณฑ์
_SCRIPT_THAI_MIN = 0.60
_SCRIPT_THAI_MAX = 0.10
# ข้อความน้อยกว่านี้เชื่อสัดส่วนไม่ได้ (ไฟล์ที่ดึงข้อความได้แค่หยิบมือ)
_SCRIPT_MIN_LETTERS = 200


def book_language_by_script(pages):
    """ภาษาของเล่มจากสัดส่วนตัวอักษรทั้งไฟล์ — **ตัวสำรองท้ายสุดเท่านั้น**

    ห้ามใช้เป็นสัญญาณหลัก เพราะเล่มไทยที่มีศัพท์อังกฤษเยอะจะหลอกได้ (ปัญหาเดียวกับ
    ที่ title_script เจอ) ใช้ต่อเมื่อข้อความตายตัวของ template เงียบหมดทั้งสามจุด
    ซึ่งแปลว่าเล่มไม่ได้ทำตาม template เลย หรือดึงข้อความได้ไม่ครบ

    ที่ต้องมีตัวสำรอง: การตอบว่า "ระบบอ่านภาษาจากไฟล์ไม่ได้" แทบไม่มีทางเกิดกับไฟล์ที่
    ระบบรับเข้ามาตรวจอยู่แล้ว (ไฟล์ที่ดึงข้อความไม่ได้ถูกปฏิเสธตั้งแต่ตอนอัปโหลด ดู
    main._pdf_readability_issue) ถ้ายังตอบแบบนั้นได้อยู่ เจ้าหน้าที่จะเจอช่องที่ไม่มี
    คำตอบทั้งที่ไฟล์อ่านออก
    """
    text = " ".join(pages or ())
    thai = len(_THAI_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    total = thai + latin
    if total < _SCRIPT_MIN_LETTERS:
        return ""
    ratio = thai / total
    if ratio >= _SCRIPT_THAI_MIN:
        return "thai"
    if ratio <= _SCRIPT_THAI_MAX:
        return "en"
    return ""


def book_language(signals):
    """ภาษาที่เล่มทำมาจริง — "" เมื่อสัญญาณขัดกันเองหรือไม่พอตัดสิน

    ต้องมีสัญญาณชี้ทางเดียวกันอย่างน้อย 2 ตัว และห้ามมีตัวไหนชี้สวนทาง เพราะผลของ
    ฟังก์ชันนี้ใช้ "หยุดตรวจทั้งเล่ม" การฟันธงผิดจึงเสียหายกว่าการไม่ฟันธง
    """
    signals = signals or {}
    votes = [signals.get(key) for key in ("cover", "signature", "chapter")]
    votes = [v for v in votes if v]
    if len(votes) >= 2 and len(set(votes)) == 1:
        return votes[0]
    if votes:
        # มีข้อความ template อ่านได้อยู่บ้าง แต่ยังไม่พอหรือขัดกันเอง — ห้ามให้ตัวสำรอง
        # มาชี้ขาดทับ เพราะสัญญาณ template แม่นกว่าสัดส่วนตัวอักษรมาก
        return ""
    # เงียบหมดทั้งสามจุด (เล่มไม่ทำตาม template หรือดึงข้อความได้ไม่ครบ) จึงค่อยใช้
    # สัดส่วนตัวอักษรเป็นตัวสำรอง ดีกว่าตอบว่าอ่านภาษาไม่ได้ทั้งที่ไฟล์อ่านออก
    return signals.get("script", "")


def book_language_rows(want_language, signals):
    """สองแถวของหัวข้อ "ภาษาที่เขียน" ในตารางผลเทียบข้อมูลอนุมัติรายตำแหน่ง

    คืน [(ตำแหน่ง, สถานะ, รายละเอียด), ...] — เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้เห็น
    **ภาษาของทั้งสองฝั่ง** ไม่ใช่บอกแค่ว่าตรงหรือไม่ตรง จะได้รู้ทันทีว่าต้องไปแก้ที่
    ช่องหลักสูตรบนหน้าอัปโหลด หรือส่งกลับให้นักศึกษาทำเล่มใหม่

    ต้องลงตารางทุกครั้งที่มีข้อมูลให้เทียบ ไม่ใช่เฉพาะตอนผิด ไม่งั้นเวลาเล่มถูกต้อง
    หัวข้อนี้จะหายไปทั้งหัวข้อ แล้วแยกไม่ออกว่า "ตรวจแล้วผ่าน" กับ "ระบบไม่ได้ตรวจ"

    อ่านภาษาจากไฟล์ไม่ได้ = "รอยืนยัน" ไม่ใช่ "ตรง" — ถ้านับเป็นตรง เจ้าหน้าที่จะเชื่อว่า
    ระบบยืนยันให้แล้วทั้งที่ไม่ได้ยืนยัน
    """
    want_name = LANGUAGE_NAME[want_language]
    other_name = LANGUAGE_NAME["en" if want_language == "thai" else "thai"]
    found = book_language(signals)
    wrong_parts = [BOOK_LANGUAGE_PARTS[key]
                   for key in ("cover", "signature", "chapter")
                   if signals[key] and signals[key] != want_language]
    if found == want_language:
        status, in_file = "pass", want_name
    elif found:
        status, in_file = "fail", LANGUAGE_NAME[found]
    elif wrong_parts:
        # สัญญาณขัดกันเอง ตัดสินภาษาทั้งเล่มไม่ได้ แต่รู้แน่ว่าส่วนไหนคนละภาษา
        status, in_file = "fail", f"{other_name} ในส่วน {_join_and(wrong_parts)}"
    else:
        status, in_file = "skipped", "ระบบอ่านภาษาจากไฟล์ไม่ได้"
    return [("ข้อมูลอนุมัติ", status, want_name),
            ("ในไฟล์รูปเล่ม", status, in_file)]


def approved_book_language(approved):
    """ภาษาที่เล่มต้องทำ ตามข้อมูลอนุมัติ — "thai" / "en" / "" (ไม่ได้ระบุหลักสูตร)

    thai_english กับ international ทำเล่มเป็นภาษาอังกฤษเหมือนกัน ต่างกันแค่
    thai_english ต้องมีหน้าบทคัดย่อภาษาไทยเพิ่มมาด้วย
    """
    language = soft((approved or {}).get("program_language", "") or "")
    if language == "thai":
        return "thai"
    return "en" if language in ("thai_english", "international") else ""


def find_cover_page(pages, limit=10):
    """แผ่นไหนของไฟล์คือหน้าปก (ปกติต้องเป็นแผ่นที่ 1)

    เดิมโค้ดถือว่า pages[0] คือหน้าปกเสมอ เล่มที่มีใบปะหน้า ใบรับรอง หรือหน้าว่าง
    มาก่อนจึงถูกตรวจผิดจุดทั้งชุด (ไม่พบข้อความบังคับ ไม่พบปี ไม่พบชื่อปริญญา)
    โดยไม่มีข้อไหนบอกสาเหตุจริงว่าหน้าปกไม่ได้อยู่แผ่นแรก

    เสมอกันให้แผ่นแรกสุดชนะ และถ้าไม่มีหน้าไหนดูเป็นหน้าปกพอ คืน 0 เท่าเดิม
    เพราะการเดาหน้าปกผิดอันตรายกว่าการไม่เดา
    """
    best_idx, best_score = 0, 0
    for i, text in enumerate(pages[:limit]):
        score = cover_page_score(text)
        if score > best_score:
            best_idx, best_score = i, score
    return best_idx if best_score >= 2 else 0


def _best_cover_match(expected, cover_text):
    """หา 'ข้อความบนหน้าปกที่ใกล้เคียงที่สุด' กับข้อความบังคับ

    คืน (ข้อความช่วงที่พบจริงบนหน้าปก, คะแนนความใกล้เคียง 0-1) เพื่อชี้ให้เห็นว่า
    เล่มพิมพ์อะไรมา ต่างจากข้อความบังคับตรงไหน (เช่น ตก S ท้ายคำ) ไม่ใช่แค่บอกว่า
    "ไม่พบ" ลอย ๆ  หน้าปกมักตัดข้อความขึ้นหลายบรรทัด จึงเทียบแบบรวมบรรทัดเป็นคำ
    """
    flat = re.sub(r'\s+', ' ', cover_text).strip()
    expected_norm = norm(expected)
    if not flat or not expected_norm:
        return '', 0.0
    words = flat.split(' ')
    target_len = len(expected.split())
    best_ratio, best_snippet = 0.0, ''
    for size in range(max(1, target_len - 3), target_len + 4):
        for i in range(0, len(words) - size + 1):
            window = ' '.join(words[i:i + size])
            ratio = difflib.SequenceMatcher(None, norm(window), expected_norm).ratio()
            if ratio > best_ratio:
                best_ratio, best_snippet = ratio, window
    return best_snippet, best_ratio


def exact_reference_status(page_text, expected, keep_dash=False):
    """Compare approved text at one required location without hiding case changes.

    ชื่อเรื่องยาวบนหน้าปก/หน้าลงนามมักถูกตัดขึ้นหลายบรรทัด และการดึงข้อความ PDF
    อาจไม่ใส่ช่องว่างตรงรอยตัด (เช่น "FINE\nPARTICULATE" -> "FINEPARTICULATE")
    ทำให้ substring แบบตรงตัวพลาดทั้งที่ข้อความครบ จึงเทียบแบบตัดช่องว่างทิ้ง
    โดยยังคงตรวจตัวพิมพ์เล็ก-ใหญ่ได้
    """
    expected = soft(fold_dashes(expected))
    page_flat = soft(fold_dashes(page_text))
    if not expected:
        return True, ""
    if re.search(r'[ก-๙]', expected):
        # สะกดตรงทุกตัวรวมวรรณยุกต์/สระ/ำ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) — ดู spelling_key
        return spelled_in(expected, page_text, keep_dash), "text"
    if expected in page_flat:
        return True, "exact"
    nows = lambda s: re.sub(r'\s+', '', s)
    expected_nows, page_nows = nows(expected), nows(page_flat)
    if expected_nows in page_nows:
        # ต่างเฉพาะการตัดบรรทัด/ช่องว่าง ถือว่าข้อความถูกต้อง
        return True, "exact"
    if expected_nows.casefold() in page_nows.casefold():
        return False, "case"
    if expected.casefold() in page_flat.casefold():
        return False, "case"
    return False, "text"


def _join_wrapped(lines):
    """ต่อบรรทัดที่ถูกตัดขึ้นบรรทัดใหม่ให้เป็นข้อความเดียว โดยไม่ใส่ช่องว่างที่ไม่มีอยู่ในเล่ม

    ภาษาไทยไม่เว้นวรรคระหว่างคำ ผู้เขียนจึงตัดบรรทัดตรงไหนก็ได้ และรอยตัดนั้นไม่มีช่องว่างจริง
    ของเดิมต่อทุกรอยด้วยช่องว่าง ชื่อเรื่อง "...ในระบบ" / "บริหาร..." จึงถูกอ่านเป็น "ในระบบ บริหาร"
    แล้วรายงานว่า 'ต่างที่ "มาใช้ในระบบ บริหาร..."' ทั้งที่เล่มพิมพ์ติดกัน (เล่มจริง 6 ต.ค. 2569) ส่วนอังกฤษที่ตัดบรรทัดหลังขีดกลาง ("MULTI-" / "CRITERIA") ก็ไม่มีช่องว่างเช่นกัน

    รอยตัดที่อักษรไทยชนอักษรไทย กับรอยตัดหลังขีดกลาง จึงต่อกันตรง ๆ รอยตัดอื่นใส่ช่องว่างเหมือนเดิม
    (ภาษาอังกฤษแยกคำด้วยช่องว่างจริง) ผลต่อการตัดสิน = ไม่มี เพราะ norm() ตัดช่องว่างทิ้งก่อนเทียบ
    """
    out = ''
    for line in lines:
        if out and not ((_THAI_LETTER.match(out[-1]) and _THAI_LETTER.match(line[:1]))
                        or (out[-1] == '-' and line[:1].isalnum())):
            out += ' '
        out += line
    return out


def closest_text_line(page_text, expected):
    """Return the run of text closest to the approved value (may span lines).

    ชื่อเรื่องบนหน้าลงนาม/หน้าปกมักถูกตัดขึ้น 2-4 บรรทัด เช่น
      "An evaluation ... system using" / "ISO/IEC 25010 software quality model"
    ถ้าคืนแค่บรรทัดเดียวที่ใกล้ที่สุด ข้อความ "ที่พบ" ในรายงานจะไม่ครบ และ
    describe_diff จะฟ้องว่า "ขาด ..." ทั้งที่ข้อความอยู่ครบแค่คนละบรรทัด จึงลองรวม
    บรรทัดต่อเนื่อง 1-4 บรรทัดแล้วเลือกช่วงที่ใกล้เคียงข้อมูลอนุมัติที่สุด
    """
    lines = [soft(line) for line in (page_text or '').splitlines() if soft(line)]
    if not lines:
        return "(ไม่พบข้อความ)"
    target = norm(expected)
    best, best_ratio = lines[0], -1.0
    for start in range(len(lines)):
        for span in range(1, 5):
            if start + span > len(lines):
                break
            window = _join_wrapped(lines[start:start + span])
            ratio = difflib.SequenceMatcher(None, target, norm(window)).ratio()
            if ratio > best_ratio:
                best, best_ratio = window, ratio
    return best


# ---------- ข้อความสรุปสำหรับคัดลอก ----------
# ส่วนประกอบของเล่มเรียงตามลำดับที่ปรากฏจริง เพื่อให้เจ้าหน้าที่ไล่แก้จากหน้าแรกไปหน้าสุดท้าย
SECTION_TOC_AND_BODY = "สารบัญและเนื้อหา (บท)"
SUMMARY_SECTIONS = [
    # ภาษาของเล่มมาก่อนทุกอย่าง — ถ้าเล่มทำผิดภาษา ข้ออื่นไม่มีความหมาย
    # ไม่มีตำแหน่งไหนเขียนคำนี้ กลุ่มนี้จึงถูกเติมจาก "รหัสกฎ" ใน summary_section
    ("ภาษาของเล่ม", "ภาษาของเล่ม"),
    # ไฟล์ Turnitin ตรวจในขั้นแรกก่อนตัวเล่ม (อัปเดต 1.4) จึงขึ้นก่อนหน้าปก
    ("ไฟล์ Turnitin", "Turnitin"),
    ("หน้าปก", "หน้าปก"),
    # หน้าลงนามถูกตั้งชื่อตามบทบาทของหน้า ไม่ได้เขียนคำว่า "หน้าลงนาม" ตรง ๆ เสมอ
    # (หน้าอาจารย์ที่ปรึกษา / หน้ากรรมการสอบ / ช่องประธานหลักสูตร / ช่องคณบดีคณะ)
    # ถ้าจับแค่คำว่า "หน้าลงนาม" ข้อของสองหน้านี้จะตกไปอยู่หมวด "อื่น ๆ"
    # ทั้งที่เจ้าหน้าที่ต้องไปแก้ที่หน้าลงนามเหมือนกัน
    ("หน้าลงนาม",
     r"หน้าลงนาม|อาจารย์ที่ปรึกษา|กรรมการสอบ|ประธานหลักสูตร|คณบดี"),
    ("กิตติกรรมประกาศ", "กิตติกรรม"),
    ("บทคัดย่อ", "บทคัดย่อ"),
    ("สารบัญ", "สารบัญ"),
    # ข้อที่พูดถึงส่วนนำทั้งก้อน (เช่น ลำดับเลขหน้า ก ข ค) ไม่ได้เจาะจงหน้าใดหน้าหนึ่ง
    # จึงมาท้ายกลุ่มส่วนนำ หลังหน้าที่เจาะจงได้ทั้งหมด
    ("ส่วนนำ", "ส่วนนำ"),
    # ข้อของบทที่ผิดทั้งในสารบัญและในเนื้อหา (อัปเดต 2.2 เจ้าของอนุมัติ 18 ธ.ค. 2569) — ไม่จับจากคำ
    # summary_section เลือกเองเมื่อตำแหน่งบอกทั้ง "ในสารบัญ (…)" และ "ในเนื้อหา (…)" (_TOC_AND_BODY)
    (SECTION_TOC_AND_BODY, r"(?!)"),
    ("เนื้อหา (บท)", r"บทที่|เนื้อหา|ทั้งเล่ม|โครงบท"),
    # "ส่วนท้ายเล่ม" ต้นตำแหน่ง (อัปเดต 2.2) — ข้อลำดับส่วนท้ายที่ผิดในสารบัญด้วย ("ส่วนท้ายเล่ม ในสารบัญ (…)") คงหมวดนี้
    # ไม่ตกหมวดสารบัญ (หัวหน้าทีม Q1 18 ธ.ค. 2569) · เดิมตำแหน่ง "ส่วนท้ายเล่ม" เฉย ๆ ได้หมวดนี้จาก part อยู่แล้ว
    ("ส่วนท้ายเล่ม", r"ส่วนท้ายเล่ม|บรรณานุกรม|อ้างอิง|ภาคผนวก|ประวัติ"),
]
SUMMARY_SECTION_ORDER = [name for name, _ in SUMMARY_SECTIONS] + ["อื่น ๆ"]
# ตำแหน่งที่บอกทั้งสองที่ เช่น "บทที่ 2 ในสารบัญ (หน้า ฉ) และในเนื้อหา (หน้า 6)" (อัปเดต 2.2) และข้อจำนวนบท
# "ทั้งเล่ม (สารบัญและเนื้อหา)" (หัวหน้าทีม QA 2.2 — แก้สองที่เหมือนกัน)
_TOC_AND_BODY = re.compile(r"ในสารบัญ \(.*ในเนื้อหา \(|สารบัญและเนื้อหา")
SUMMARY_SECTION_INDEX = {name: i for i, name in enumerate(SUMMARY_SECTION_ORDER)}

# ถ้าตำแหน่งไม่ได้เอ่ยชื่อส่วนใดเลย ยังรู้จาก part ได้ว่าอยู่ช่วงไหนของเล่ม
# (เดิมข้อพวกนี้ตกไปกอง "อื่น ๆ" ทั้งที่รู้อยู่แล้วว่าต้องไปแก้ตรงไหน)
_PART_SECTION = {
    "front_matter": "ส่วนนำ",
    "body": "เนื้อหา (บท)",
    "body/end": "เนื้อหา (บท)",
    "end_matter": "ส่วนท้ายเล่ม",
}

# ---------- ลำดับของข้อในรายงาน ----------
# เจ้าหน้าที่ไล่แก้เล่มจากหน้าแรกไปหน้าสุดท้าย ข้อในรายงานจึงต้องเรียงแบบเดียวกัน
# เลขหน้าอยู่ในข้อความตำแหน่งอยู่แล้ว (page_ref เขียนเป็น "(หน้า X)") จึงอ่านกลับออกมา
# แทนที่จะต้องไปเติมพารามิเตอร์เลขหน้าให้ rep.add ทุกจุดเรียกทั่วทั้งไฟล์
_PAGE_BUCKET_FRONT = 1
_PAGE_BUCKET_BODY = 2
_PAGE_TOKEN = r"\d{1,4}|[ivxlcdm]{1,10}|[ก-ฮ]"
# แบบมีวงเล็บมาก่อนเสมอ — เป็นรูปแบบที่ page_ref สร้าง และเป็นหน้าที่ต้องไปแก้จริง
_LOC_PAGE_PAREN = re.compile(rf"\(หน้า\s*({_PAGE_TOKEN})\)", re.I)
# ไม่มีวงเล็บ: ต้องไม่ใช่ "หน้า" ที่เป็นส่วนท้ายของคำอื่น (เช่น "หน้าลงนามหน้า 1")
# มิฉะนั้นเลข 1 ของ "หน้าลงนามหน้า 1" จะถูกอ่านเป็นเลขหน้าเนื้อหา
_LOC_PAGE_PLAIN = re.compile(rf"(?:^|[\s(:])หน้า\s*({_PAGE_TOKEN})(?![ก-๙\w])", re.I)
_LOC_PAGE_RANGE = re.compile(r"ช่วงเลขหน้า\s*(\d{1,4})")


def _issue_page_position(location):
    """(กลุ่มเลขหน้า, ลำดับหน้า) ของข้อ — None ถ้าตำแหน่งไม่ได้อ้างเลขหน้า

    กลุ่มแยกส่วนนำ (ก ข ค / i ii iii) ออกจากเนื้อหา (1 2 3) เพราะเลขซ้ำกันได้
    """
    text = location or ""
    found = (_LOC_PAGE_PAREN.search(text) or _LOC_PAGE_PLAIN.search(text)
             or _LOC_PAGE_RANGE.search(text))
    if not found:
        return None
    style, value = _page_label_order(found.group(1))
    if not style:
        return None
    bucket = _PAGE_BUCKET_BODY if style == "arabic" else _PAGE_BUCKET_FRONT
    return bucket, value


def issue_sort_key(issue):
    """เรียงตามส่วนประกอบของเล่มก่อน แล้วจึงตามเลขหน้าภายในส่วนนั้น

    เรียงด้วยเลขหน้าล้วนไม่ได้ เพราะบางข้ออ้างสองหน้าพร้อมกัน (เช่น ชื่อบทที่ผิด
    ทั้งในสารบัญและในเนื้อหา) ถ้ายึดเลขหน้าอย่างเดียว ข้อของส่วนเดียวกันจะถูกแทรก
    สลับกันจนรวมเป็นกลุ่มไม่ได้ — ยึดส่วนประกอบก่อนจึงได้ทั้ง "ตามลำดับส่วน" และ
    "ตามลำดับหน้า" พร้อมกัน ข้อที่ไม่มีเลขหน้าให้อยู่ท้ายกลุ่มของตัวเอง
    """
    position = _issue_page_position(issue.get("location"))
    section = SUMMARY_SECTION_INDEX.get(summary_section(issue), len(SUMMARY_SECTION_ORDER))
    if position is None:
        return (section, 9, 10 ** 6)
    return (section, position[0], position[1])

# ตัดข้อความเชิงเทคนิค/คำต่อรองออกจากข้อความสรุป (รายละเอียดในรายงานยังคงเดิมทุกตัวอักษร)
_SUMMARY_NOISE = re.compile(
    r"\s*\(\s*typo[^)]*\)"
    # ถ้อยคำปัจจุบันไม่มีขีดคั่นแล้ว ('ประกาศใช้ "X" แต่คู่มือแสดงแบบที่พบ เจ้าหน้าที่ยืนยันได้')
    # ขีดจึงต้องเป็นทางเลือก ไม่งั้นท่อนที่เขียนถึงเจ้าหน้าที่หลุดไปถึงนักศึกษา (ก.ย. 2569)
    r"|\s*แต่คู่มือแสดงแบบที่พบ\s*[—-]?\s*เจ้าหน้าที่ยืนยันได้"
    r"|\s*[—-]\s*เจ้าหน้าที่ยืนยันได้", re.I)
_SUMMARY_LEAD = re.compile(r"^(ข้อความที่ถูกต้อง|ควรเป็น|ต้องเป็น|ที่ถูก)\s*[:：]?\s*")


def summary_tidy(text):
    text = _SUMMARY_NOISE.sub("", text or "")
    text = re.sub(r"\s+([:：])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def summary_section(issue):
    """ส่วนของเล่มที่ต้องไปแก้ — ใช้ส่วนที่ถูกเอ่ยถึงก่อนในตำแหน่ง

    เช่น "สารบัญ (หน้า viii) กับบทคัดย่อภาษาไทย" ต้องไปแก้ที่สารบัญ ไม่ใช่บทคัดย่อ
    ถ้าตำแหน่งไม่เอ่ยชื่อส่วนไหนเลย (เช่น "โครงบท", "หน้า 40") ใช้ part แล้วค่อยใช้
    ชนิดเลขหน้าเป็นตัวบอก — เลขอารบิกแปลว่าอยู่ในเนื้อหา
    """
    # ข้อ "เล่มผิดภาษา" พูดถึงทั้งเล่ม ไม่มีชื่อส่วนไหนในตำแหน่งให้จับ ถ้าปล่อยให้เดา
    # จากคำ ตำแหน่ง "ทั้งเล่ม" จะตกกลุ่ม "เนื้อหา (บท)" ซึ่งอยู่กลางรายงาน
    if issue.get("rule_id") == "FORM.BOOK_LANGUAGE":
        return "ภาษาของเล่ม"
    text = issue.get('location', '') or ''
    best, best_at = None, len(text) + 1
    for name, pattern in SUMMARY_SECTIONS:
        found = re.search(pattern, text)
        if found and found.start() < best_at:
            best, best_at = name, found.start()
    if best:
        # ข้อของบทที่บอกทั้ง "ในสารบัญ (…)" และ "ในเนื้อหา (…)" ต้องแก้สองที่ จึงเป็นหมวดของตัวเอง (อัปเดต 2.2)
        # ผิดแค่สารบัญ ("สารบัญ (…) บทที่ N") อยู่หมวดสารบัญ ผิดแค่เนื้อหาอยู่หมวดเนื้อหา (บท) ตามเดิม
        # ข้อส่วนท้ายเล่มที่บอกทั้งสองที่ ("รายการอ้างอิง ในสารบัญ (…) และในเนื้อหา (…)") คงหมวดส่วนท้ายเล่ม (หัวหน้าทีม Q1)
        if best == "เนื้อหา (บท)" and _TOC_AND_BODY.search(text):
            return SECTION_TOC_AND_BODY
        return best
    by_part = _PART_SECTION.get(issue.get('part') or '')
    if by_part:
        return by_part
    position = _issue_page_position(text)
    return "เนื้อหา (บท)" if position and position[0] == _PAGE_BUCKET_BODY else "อื่น ๆ"


# ---------- สิ่งที่เจ้าหน้าที่ต้องตัดสินเอง แล้วกดเพิ่มถ้อยคำเข้าข้อความสรุป ----------
# บางเรื่องระบบอ่านจากไฟล์ไม่ได้เลย (โครงสร้างหน้าลงนาม) บางเรื่องไม่ได้อยู่ในไฟล์
# ตั้งแต่แรก (ค่าปรับส่งล่าช้า) แต่ถ้อยคำที่ส่งให้นักศึกษาเป็นชุดเดียวกันทุกเล่ม
# เจ้าหน้าที่จึงต้องพิมพ์ย่อหน้าเดิมซ้ำเองทุกครั้ง กติกาปฏิบัติงาน (ก.ย. 2569) กำหนดให้
# มีปุ่มกด แล้วถ้อยคำชุดนั้นเข้าข้อความคัดลอกทันที
#
# หนึ่งหัวข้อมีได้หลายตัวเลือก (choices) กดได้ทีละอัน กดซ้ำที่เดิมคือยกเลิก ตัวเลือกที่
# text ว่างคือ "ไม่ต้องเพิ่มอะไร" (เช่น ปุ่ม "ถูกต้อง")
#
# placement บอกว่าถ้อยคำไปอยู่ตรงไหนของข้อความสรุป
#   section = เป็นจุดที่นักศึกษาต้องแก้ นับรวมใน "กรุณาแก้ไขทั้งหมด N จุด"
#             และไปอยู่ในกลุ่มของส่วนนั้นของเล่ม (ต้องมีชื่อกลุ่มใน SUMMARY_SECTIONS)
#   closing = ข้อความปิดท้าย ไม่ใช่จุดผิด ต่อท้ายสุดและไม่นับเป็นจุดที่ต้องแก้
#
# ถ้อยคำทั้งไทยและอังกฤษเจ้าหน้าที่เขียนมาเอง ระบบห้ามเรียบเรียงใหม่หรือย่อ (หลักการ
# เดียวกับ FORM.BOOK_LANGUAGE) **รวมถึงห้ามแก้คำที่ดูเหมือนพิมพ์ตกด้วย** — เคยแก้ให้
# ("ทำดำเนินจัดทำ" "ทื่กำหนด" "Line Offical" "(Pages i-ii )") แล้วเจ้าหน้าที่สั่งให้คืน
# ต้นฉบับทุกตัวอักษร มีเทสต์ล็อกคำเหล่านี้ไว้ ถ้าจะแก้ต้องได้คำสั่งจากเจ้าหน้าที่ก่อน
# (19 ต.ค. 2569 เจ้าหน้าที่สั่งแก้สามจุดในข้อโครงสร้างหน้าลงนามผิด: ทื่ → ที่,
#  ทำดำเนินจัดทำ → ดำเนินการจัดทำ, ฝั่ง ละ → ฝั่งละ — คำอื่นยังคงต้นฉบับ)
# เก็บคู่กันไว้ตรงนี้ที่เดียว หน้ารายงานรับไปทั้งก้อน
# แล้วใช้ "เทียบทั้งบรรทัด" ตอนสลับเป็นอังกฤษ คำแปลจึงหลุดจากต้นฉบับไม่ได้ และไม่ต้อง
# พึ่ง TR ซึ่งเป็นการแทนที่เศษคำ (ถ้อยคำยาวขนาดนี้ผ่าน TR แล้วเพี้ยนแน่)
# ลิงก์แบบสอบถามความพึงพอใจต่อกระบวนการตรวจรูปเล่ม (ระบบของงานบริการการศึกษาเอง)
# ใช้ลิงก์ย่อ ไม่ใช่ URL ของ Apps Script ตรง ๆ เพราะ URL นั้นเปลี่ยนทุกครั้งที่ deploy
# รุ่นใหม่ ข้อความที่ส่งให้นักศึกษาไปแล้วจะพาไปหน้าที่ไม่มีอยู่
SURVEY_URL = "https://shorturl.at/iYXLw"  # อัปเดต 2.3.1 เจ้าของสั่งเปลี่ยนลิงก์


# ---------- ถ้อยคำปิดท้ายของเล่มที่ตรวจแล้ว "ผ่าน" ----------
# เล่มที่ผ่านไม่มีอะไรให้แก้ ถ้อยคำชุด "แก้แล้วส่งกลับเข้าระบบ" จึงใช้ไม่ได้ — เคยส่ง
# "หากดำเนินการแก้ไขตามรายละเอียดที่เจ้าหน้าที่แจ้งใน Remarks เสร็จสิ้นแล้ว กรุณาส่งกลับ
# เข้าสู่ระบบอีกครั้ง" ไปหาคนที่ไม่มีจุดต้องแก้สักจุด เจ้าหน้าที่จึงเขียนถ้อยคำอีกชุดไว้
# (ไฟล์ note V.2.txt) แยกตามมีค่าปรับ/ไม่มีค่าปรับ เหมือนกับปุ่มที่มีอยู่แล้ว
#
# ถ้อยคำเป็นของเจ้าหน้าที่ ห้ามเรียบเรียงใหม่เอง แก้ได้เมื่อเจ้าหน้าที่สั่งเท่านั้น แล้ว
# ต้องแก้เทสต์ที่ล็อกคำนั้นไว้พร้อมกัน (หลักการเดียวกับถ้อยคำชุดอื่นในแฟ้มนี้) — ดอกจัน
# คร่อม "*ทั้งสองขั้นตอน...*" เป็นต้นฉบับ ยังคงไว้ มีเทสต์ล็อก
#
# รอบเกลาคำ (ก.ย. 2569) เจ้าหน้าที่อ่านถ้อยคำทั้งสี่ชุดแล้วสั่งให้แก้ห้าจุดที่ต้นฉบับ
# ไม่สม่ำเสมอกันเอง จุดอื่นคงไว้ทุกตัวอักษร
#   "1 .ชำระผ่าน" เว้นวรรคหน้าจุด        ->  "1. ชำระผ่าน" ให้เหมือนข้อ 2 กับ 3
#   ชุดมีค่าปรับอังกฤษเปิดเรื่องซ้ำสองรอบ  ->  ตัด "Your E-Thesis submission has been
#                                            successfully completed in the system."
#                                            ที่พูดซ้ำบรรทัดแรกออก
#   "If you meet all graduation requirements" ->  เติมจุลภาค และ "You" -> "you"
#   "GR.5 (REQUESTING DEGREE)"          ->  "(Requesting Degree)" ให้ตรงกับอีกชุด
#   "Mr.Supawit"                        ->  "Mr. Supawit"
#
# อีกจุดหนึ่ง ฝั่งอังกฤษของชุดมีค่าปรับ "ตก" หมายเหตุ 48 ชั่วโมงที่ฝั่งไทยมี เหลือ
# แต่กรณีบัตรเครดิต 3 ชั่วโมง นักศึกษาต่างชาติจึงไม่รู้กำหนดของกรณีทั่วไป
# เจ้าหน้าที่สั่งให้เติม (ก.ย. 2569) บรรทัดนี้จึงไม่มีในต้นฉบับอังกฤษ แต่แปลตาม
# ฝั่งไทยที่มีอยู่แล้ว
#
# ดอกจันคู่นี้ต่างจากกรณีหน้าลงนาม ซึ่งเจ้าหน้าที่สั่งให้ถอดออกเพราะขึ้นเป็นดาวลอยใน
# อีเมลกับ Word — ตรงนี้เจ้าหน้าที่ยืนยันให้คงไว้ (ก.ย. 2569) อย่าถอดตามกรณีนั้น
#
# บล็อกเชิญตอบแบบสอบถามเป็นชุดใหม่ (ก.ย. 2569) แทนบล็อกเดิมที่ชี้ไป forms.gle ซึ่งเป็น
# แบบประเมินงานบริการภาพรวม คนละตัวกับแบบสอบถามกระบวนการตรวจเล่มที่ใช้อยู่ตอนนี้
#
# ไทยกับอังกฤษของถ้อยคำชุดนี้ขึ้นบรรทัดคนละจุดและจำนวนบรรทัดไม่เท่ากัน จึงจับคู่แปล
# "ทั้งก้อน" ไม่ใช่ทีละบรรทัด ดู STAFF_BLOCK_EN ใน report.html

_PASS_NO_FEE_TH = "\n".join([
    'การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว',
    'แต่ยังมีขั้นตอนที่ต้องดำเนินการต่อ กรุณาอ่านรายละเอียดด้านล่าง',
    '',
    'ขั้นตอนถัดไป: การส่งเอกสารหน้าลงนาม',
    'เมื่อระบบแสดงสถานะการส่ง E-Thesis ของนักศึกษาเป็น “เสร็จสิ้น” แล้ว',
    'ขอให้นักศึกษาดำเนินการ นำส่งเอกสารหน้าลงนาม (เฉพาะหน้า ก - ข หรือ i - ii)',
    'ซึ่งต้องมีลายเซ็นของกรรมการทุกท่านครบถ้วนเรียบร้อย',
    'โดยส่งผ่านระบบ ใน tab Sign off page submission',
    'ผ่านลิงก์ https://graduate.mahidol.ac.th/ethesis/stu/login.php',
    'ภายใน 30 วัน นับจากวันที่สถานะในระบบแสดงว่า “เสร็จสิ้น”',
    'เพื่อเสนอเอกสารให้ คณบดีบัณฑิตวิทยาลัย ลงนามต่อไป',
    '',
    'กรณีที่นักศึกษามีคุณสมบัติครบถ้วนในการขออนุมัติปริญญา',
    'สามารถดำเนินการส่งแบบฟอร์ม GR.5 (Requesting Degree)',
    'ผ่านระบบออนไลน์ได้ที่ลิงก์ด้านล่างนี้',
    'https://graduate.mahidol.ac.th/e-graduate/main/formlogin.php',
    '',
    '*ทั้งสองขั้นตอนสามารถดำเนินการควบคู่กันได้*',
    '',
    'งานบริการการศึกษา',
    'ขอเชิญนักศึกษาตอบแบบสอบถามความพึงพอใจต่อกระบวนการตรวจรูปเล่มอิเล็กทรอนิกส์',
    'เพื่อนำความคิดเห็นไปปรับปรุงคุณภาพการให้บริการ โดยไม่เปิดเผยชื่อผู้ตอบรายบุคคล',
    'ลิงก์ตอบแบบสอบถาม  ' + SURVEY_URL,
    '',
    'สอบถามข้อมูลเพิ่มเติม',
    'supawit.mar@mahidol.ac.th',
])


_PASS_NO_FEE_EN = "\n".join([
    'Your E-thesis has been completed.',
    'However, there are still steps you need to complete. '
    'Please read the details below.',
    '',
    'Next step: submitting the signature pages',
    'Once your E-Thesis status is shown as “Completed” in the system,',
    'please submit the signature pages (pages i - ii only),',
    'with all committee members’ signatures completed',
    'through the system, in the Sign off page submission tab,',
    'at https://graduate.mahidol.ac.th/ethesis/stu/login.php within 30 days',
    'from the date your E-Thesis status is shown as "Completed" in the system,',
    'so that they may be forwarded to the Dean of the FGS for signature.',
    '',
    'If you have fulfilled all graduation requirements,',
    'you may also proceed to submit the GR.5 form (Requesting Degree)',
    'via the online system at the link below:',
    'https://graduate.mahidol.ac.th/e-graduate/main/formlogin.php',
    '',
    'Both processes can be carried out simultaneously.',
    '',
    'Academic Service Section',
    'We invite you to complete the satisfaction survey on the electronic file format review process,',
    'so that your feedback can help us improve our service. No individual respondent will be identified.',
    'Survey link: ' + SURVEY_URL,
    '',
    'If you have any further questions or need clarification,',
    'please feel free to contact Mr. Supawit at supawit.mar@mahidol.ac.th.',
])


_PASS_FEE_TH = "\n".join([
    'การส่ง E-thesis ในระบบเสร็จสิ้นแล้ว',
    'แต่ยังมีขั้นตอนที่ต้องดำเนินการต่อ กรุณาอ่านรายละเอียดด้านล่าง',
    '',
    'เนื่องจากนักศึกษามีค่าปรับกรณีส่ง E-thesis ล่าช้า',
    'นักศึกษาสามารถพิมพ์ใบแจ้งค่าปรับ (invoice) จากระบบเพื่อชำระเงินได้',
    'โดยสามารถเลือกช่องทางการชำระเงินได้ 3 ช่องทาง ได้แก่',
    '1. ชำระผ่าน QR Code payment',
    '2. ชำระผ่านใบแจ้งหนี้ (Invoice)',
    '3. ชำระผ่านบัตรเครดิต',
    '',
    'หมายเหตุ: ระบบจะดำเนินการตรวจสอบการชำระเงินภายใน 48 ชั่วโมง',
    'หากนักศึกษาชำระค่าปรับผ่านบัตรเครดิต ระบบจะใช้เวลาตรวจสอบการชำระเงินภายใน 3 ชั่วโมง',
    '',
    'ขั้นตอนถัดไป: การส่งเอกสารหน้าลงนาม',
    'เมื่อระบบแสดงสถานะการส่ง E-Thesis ของนักศึกษาเป็น “เสร็จสิ้น” แล้ว',
    'ขอให้นักศึกษาดำเนินการ นำส่งเอกสารหน้าลงนาม (เฉพาะหน้า ก - ข หรือ i - ii)',
    'ซึ่งต้องมีลายเซ็นของกรรมการทุกท่านครบถ้วนเรียบร้อย',
    'โดยส่งผ่านระบบ ใน tab Sign off page submission',
    'ผ่านลิงก์ https://graduate.mahidol.ac.th/ethesis/stu/login.php',
    'ภายใน 30 วัน นับจากวันที่สถานะในระบบแสดงว่า “เสร็จสิ้น”',
    'เพื่อเสนอเอกสารให้ คณบดีบัณฑิตวิทยาลัย ลงนามต่อไป',
    # ต้นฉบับเว้นสองบรรทัดตรงนี้ที่เดียว ที่อื่นเว้นบรรทัดเดียว เจ้าหน้าที่ให้ลดลง
    # ให้เท่ากัน (ก.ย. 2569) — เป็นการจัดย่อหน้า ไม่ได้แก้ถ้อยคำ
    '',
    'ในกรณีที่นักศึกษามีคุณสมบัติครบถ้วนในการเสนอขออนุมัติปริญญา',
    'สามารถดำเนินการส่งแบบฟอร์ม GR.5 (Requesting Degree)',
    'ผ่านระบบออนไลน์ที่ลิงก์ด้านล่างนี้',
    'https://graduate.mahidol.ac.th/e-graduate/main/formlogin.php',
    '',
    '*ทั้งสองขั้นตอนสามารถดำเนินการควบคู่กันได้*',
    '',
    'งานบริการการศึกษา',
    'ขอเชิญนักศึกษาตอบแบบสอบถามความพึงพอใจต่อกระบวนการตรวจรูปเล่มอิเล็กทรอนิกส์',
    'เพื่อนำความคิดเห็นไปปรับปรุงคุณภาพการให้บริการ โดยไม่เปิดเผยชื่อผู้ตอบรายบุคคล',
    'ลิงก์ตอบแบบสอบถาม  ' + SURVEY_URL,
    '',
    'สอบถามข้อมูลเพิ่มเติม',
    'supawit.mar@mahidol.ac.th',
])


_PASS_FEE_EN = "\n".join([
    'Your E-thesis has been completed.',
    'However, there are still steps you need to complete. '
    'Please read the details below.',
    '',
    'As there is a late submission fine, you are required to settle the payment.',
    'The invoice for the fine can be printed from the system, and payment can be made through one of the following three methods:',
    '1. QR Code',
    '2. Invoice',
    '3. Credit Card',
    '',
    'Note: The system will verify your payment within 48 hours.',
    'If you choose to pay by credit card, the system will take up to 3 hours to verify your payment.',
    '',
    'This will allow our staff to verify the payment and update the status of your E-Thesis in the system accordingly.',
    '',
    'Next step: submitting the signature pages',
    'Once your E-Thesis status is shown as “Completed” in the system,',
    'please submit the signature pages (pages i - ii only),',
    'with all committee members’ signatures completed',
    'through the system, in the Sign off page submission tab,',
    'at https://graduate.mahidol.ac.th/ethesis/stu/login.php within 30 days',
    'from the date your E-Thesis status is shown as "Completed" in the system,',
    'so that they may be forwarded to the Dean of the FGS for signature.',
    '',
    'If you meet all graduation requirements,',
    'you may proceed to submit the GR.5 form (Requesting Degree)',
    'via the online system at the following link:',
    'https://graduate.mahidol.ac.th/e-graduate/main/formlogin.php',
    '',
    'Both processes can be carried out simultaneously.',
    '',
    'Academic Service Section',
    'We invite you to complete the satisfaction survey on the electronic file format review process,',
    'so that your feedback can help us improve our service. No individual respondent will be identified.',
    'Survey link: ' + SURVEY_URL,
    '',
    'If you have any further questions or need clarification,',
    'please feel free to contact Mr. Supawit at supawit.mar@mahidol.ac.th.',
])


# ---------- รายชื่อกรรมการบนหน้าลงนาม: ข้อที่เจ้าหน้าที่ติ๊กว่าผิด (อัปเดต 1.5) ----------
# เจ้าของสั่ง (20 ต.ค. 2569): ระบบนับจำนวนกรรมการให้แต่ไม่เทียบชื่อ เจ้าหน้าที่เทียบรายชื่อกับ บฑ.1 / บฑ.2
# เองในขั้นที่ 1 อยู่แล้ว จึงต้องมีช่องติ๊ก "รายชื่อไม่ถูกต้อง" / "รายชื่อไม่ครบตามที่ได้รับอนุมัติ" ด้วย
# ติ๊กแล้ว = จุดที่ต้องแก้ของหน้าลงนามนั้น (signature_name_issues) — ไม่ยกรายชื่อมาในข้อความ ให้นักศึกษา
# ตรวจกับเอกสาร บฑ. เอง (เจ้าของยืนยัน 20 ต.ค. 2569)
# (เลขข้อ, ชุดรายชื่อ, ปัญหา) — เลขข้อคือสิ่งเดียวที่หน้าเว็บส่งกลับมา
SIGNATURE_NAME_PROBLEMS = (
    (1, "advisory", "wrong"),
    (2, "advisory", "short"),
    (3, "exam", "wrong"),
    (4, "exam", "short"),
)
# ป้ายช่องติ๊กใต้รายชื่อแต่ละชุดในขั้นที่ 1 — ถ้อยคำของเจ้าของ (20 ต.ค. 2569)
SIGNATURE_NAME_PROBLEM_LABEL = {"wrong": "รายชื่อไม่ถูกต้อง",
                                "short": "รายชื่อไม่ครบตามที่ได้รับอนุมัติ"}
# ข้อเช็กลิสต์บนการ์ดหน้าผลตรวจ เลขข้อตรงกับ SIGNATURE_NAME_PROBLEMS
_SIGNATURE_NAMES_TEXT = ("(1) รายชื่อคณะกรรมการที่ปรึกษา (บฑ.1) ไม่ถูกต้อง"
                         "\n"
                         "(2) รายชื่อคณะกรรมการที่ปรึกษา (บฑ.1) ไม่ครบตามที่ได้รับอนุมัติ"
                         "\n"
                         "(3) รายชื่อคณะกรรมการสอบ (บฑ.2) ไม่ถูกต้อง"
                         "\n"
                         "(4) รายชื่อคณะกรรมการสอบ (บฑ.2) ไม่ครบตามที่ได้รับอนุมัติ")
_SIGNATURE_NAMES_TEXT_EN = ("(1) Advisory committee names (GR.1) are incorrect"
                            "\n"
                            "(2) Advisory committee list (GR.1) is incomplete compared with the approval"
                            "\n"
                            "(3) Examination committee names (GR.2) are incorrect"
                            "\n"
                            "(4) Examination committee list (GR.2) is incomplete compared with the approval")


STAFF_CHECKS = [
    {
        # ไม่บังคับตอบก่อนบันทึกลงชีท (must_answer) — ขั้นที่ 1 บังคับติ๊ก "ตรวจแล้ว" ทุกชุดอยู่แล้ว
        # และหน้าผลตรวจตั้งค่าให้ตามที่ติ๊กไว้ในขั้นที่ 1 เสมอ
        "id": "SIGNATURE_NAMES",
        "item": "รายชื่อกรรมการบนหน้าลงนาม",
        "item_en": "Committee names on the signature pages",
        # อัปเดต 1.24: ขั้นที่ 1 ติ้กให้ทุกชุด ผลเทียบชื่ออยู่ในหน้าสรุปผล (compare_committee_names)
        "why": "ระบบนับจำนวนกรรมการ และเทียบชื่อกับ บฑ.1 / บฑ.2 ให้เมื่ออ่านชื่อได้ชัดและเป็นภาษาเดียวกัน "
               "ผลอยู่ในหน้าสรุปผล (จำนวนไม่ตรงเป็นสีแดง ชื่อบางลำดับไม่ตรงเป็นสีส้ม) ขั้นที่ 1 ระบบติ้ก \"ตรวจแล้ว\" ให้ทุกชุด "
               "และแสดงข้อผิดของชุดนั้นใต้ช่อง "
               "ข้อที่ติ๊กว่าผิดจะเข้าข้อความสรุปเป็นจุดที่ต้องแก้",
        "why_en": "The system counts the committee members and compares the names with Forms GR.1 / GR.2 "
                  "when it can read them clearly in the same language. The results are on the summary page "
                  "(a wrong count is red, a name that differs is orange). In step 1 the system ticks "
                  "\"Checked\" for every set and shows that set's errors under it. "
                  "Each item ticked as wrong goes into the summary as a fix.",
        "rule_id": "FRONT.COMMITTEE",
        "placement": "section",
        "section": "หน้าลงนาม",
        "choices": [
            {
                "id": "SIGNATURE_NAMES_OK",
                "label": "ถูกต้อง",
                "label_en": "Correct",
                "tone": "pass",
                "text": "",
                "text_en": "",
            },
            {
                "id": "SIGNATURE_NAMES_WRONG",
                "label": "รายชื่อไม่ถูกต้อง / ไม่ครบ",
                "label_en": "Names wrong / incomplete",
                "tone": "fail",
                # ข้อเช็กลิสต์ ไม่ใช่ถ้อยคำที่ส่งนักศึกษา — ข้อความสรุปสร้างจาก signature_name_issues
                "text": _SIGNATURE_NAMES_TEXT,
                "text_en": _SIGNATURE_NAMES_TEXT_EN,
            },
        ],
    },
    {
        "id": "SIGNATURE_LAYOUT",
        "item": "โครงสร้างหน้าลงนาม",
        "item_en": "Signature page layout",
        "why": "ระบบตรวจโครงสร้างของหน้านี้ไม่ได้ กรุณาเทียบกับ template และคู่มือ "
               "ทั้งลำดับที่ชื่อกรรมการวางลงในช่อง กรอบตาราง ฟอนต์ "
               "และช่องที่เหลือซึ่งต้องถมด้วยตัวอักษรสีขาว",
        "why_en": "The system cannot check this page's layout. Compare it with the "
                  "template and the manual: the order the committee names are placed "
                  "in the table, the frames, the font, and the leftover slots that "
                  "must be filled with white text.",
        "rule_id": "FRONT.SIGNATURE_LAYOUT",
        # ต้องตอบเสมอก่อนบันทึกลงชีท แม้คำตอบจะไม่เปลี่ยนค่าที่เขียน (เจ้าหน้าที่สั่ง
        # ก.ย. 2569 "ต้องเช็คสีเหลืองสีส้มให้หมด + โครงสร้างหน้าลงนามจึงจะกดได้")
        # เป็นการยืนยันว่าเจ้าหน้าที่ตรวจหน้านี้ด้วยตาแล้ว ไม่ใช่แค่ค่าที่ลงชีท
        "must_answer": True,
        "placement": "section",
        # ถ้อยคำบอกตำแหน่งไว้ในประโยคแรกอยู่แล้ว จึงไม่พิมพ์บรรทัดตำแหน่งซ้ำ
        # ชื่อนี้ใช้จัดกลุ่มในข้อความสรุปเท่านั้น
        "section": "หน้าลงนาม",
        "choices": [
            {
                "id": "SIGNATURE_LAYOUT_OK",
                "label": "ถูกต้อง",
                "label_en": "Correct",
                "tone": "pass",
                "text": "",
                "text_en": "",
            },
            {
                "id": "SIGNATURE_LAYOUT_WRONG",
                "label": "โครงสร้างหน้าลงนามผิด",
                "label_en": "Layout is wrong",
                "tone": "fail",
                # ถ้อยคำชุดใหม่ที่เจ้าหน้าที่เกลาและอนุมัติเอง (19 ต.ค. 2569) แทนชุดเดิม ก.ย. 2569
                # บรรทัดแรกคือ "ตำแหน่ง" แยกออกมาให้เหมือนข้ออื่นในสรุป · ข้อ (1)-(5) คือสิ่งที่ต้องแก้
                # ใช้ "(1)" ไม่ใช่ "1." เพราะเลขข้อหลักของข้อความสรุปเป็น "5." อยู่แล้ว
                # บรรทัดว่างก่อน "ดูตัวอย่าง..." เจ้าหน้าที่ใส่เอง ข้อความสรุปคงไว้ (_summary_sentence)
                #
                # จำนวนบรรทัดที่มีข้อความของสองภาษาต้องเท่ากันเสมอ (สิบต่อสิบ ตั้งแต่ 1.34) เพราะหน้ารายงานแปล
                # ด้วยการเทียบทีละบรรทัด (ไม่นับบรรทัดว่าง) บรรทัดตำแหน่งก็อยู่ในคู่แปลด้วย
                # ลิงก์คู่มืออยู่บรรทัดของตัวเอง อีเมล/แชทจะได้ไม่ตัดกลางลิงก์
                #
                # ข้อ (2): ฝั่งขวาใส่กรรมการได้ 5 ช่อง (ช่องที่ 6 ของฝั่งขวาคือผู้อำนวยการหลักสูตร)
                # รายชื่อที่ 6 เป็นต้นไปจึงไปฝั่งซ้าย เริ่มช่องเหนือคณบดีไล่ขึ้น (ตรงกับ _SIG ข้างบน)
                "text": ("ในหน้าลงนาม (หน้า i - ii หรือ ก - ข)"
                         "\n"
                         "กรุณาปรับโครงสร้างหน้าลงนามให้ตรงตาม template "
                         "ใช้ฟอนต์และกรอบตารางตามที่กำหนด โดยไม่เลื่อนช่องชื่อ "
                         "และไม่ย่อหรือขยายกรอบให้พอดีกับจำนวนชื่อ"
                         "\n"
                         # ข้อ (1) ถ้อยคำเจ้าของ ตรงตัว (20 ต.ค. 2569) — ครอบทั้งรายชื่อและลำดับ
                         "(1) รายชื่อคณะกรรมการแต่ละชุด และการเรียงตามลำดับตามเอกสารที่ได้รับอนุมัติ "
                         "เริ่มจากช่องด้านขวาบนสุดไล่ลงมาด้านล่าง"
                         "\n"
                         "(2) หากมีคณะกรรมการเกิน 5 ท่าน ให้ใส่รายชื่อที่ 6 เป็นต้นไป"
                         "ในช่องด้านซ้ายของรายชื่อที่ 5 (ช่องเหนือรายชื่อคณบดีบัณฑิตวิทยาลัย) "
                         "แล้วไล่ขึ้นไปหาชื่อนักศึกษา"
                         "\n"
                         "(3) ช่องที่ไม่มีรายชื่อ ให้คงข้อความตัวอย่างไว้และเปลี่ยนสีตัวอักษรเป็นสีขาว "
                         "ห้ามลบช่องหรือกรอบตาราง"
                         "\n"
                         "(4) ลบตำแหน่งที่อยู่ใต้คุณวุฒิของกรรมการออกทั้งหมด (เช่น Co-advisor, Member)"
                         "\n"
                         "(5) คุณวุฒิของอาจารย์ทุกท่าน ให้ใส่เพียงคุณวุฒิสูงสุด เพียง 1 รายการเท่านั้น"
                         "\n"
                         # ข้อ (6) อัปเดต 1.34 — ที่มา: คู่มือการจัดรูปแบบ หน้า 12 (ไทย) / หน้า 88 (อังกฤษ) ที่เจ้าของชี้
                         # ถ้อยคำเจ้าของแก้เอง ตรงตัว (17 ธ.ค. 2569) "...เพียงท่านเดียวเท่านั้น"
                         # เข้าข้อความเฉพาะเมื่อติ๊กข้อนี้เอง (SIGNATURE_LAYOUT_OPT_IN) — เล่มที่ไม่ใช่โครงการร่วมไม่ควรเห็น
                         "(6) สำหรับโครงการร่วม ช่องหัวหน้าส่วนงาน (คณบดี/ผู้อำนวยการ) ในหน้าลงนาม 2 "
                         "ให้ใส่เฉพาะหัวหน้าส่วนงานที่อาจารย์ที่ปรึกษาสังกัดเพียงท่านเดียวเท่านั้น"
                         "\n"
                         # ข้อ (7) อัปเดต 2.10 — ถ้อยคำเดียวกับข้อแดง "นักศึกษาอยู่ผิดช่อง" (STUDENT_SLOT_FIX อัปเดต 2.9) ·
                         # เข้าข้อความเฉพาะเมื่อตอบไม่ผ่าน (SIGNATURE_LAYOUT_OPT_IN) · ระบบตอบล่วงหน้าได้ (signature_layout_auto)
                         "(7) ช่องลงนามของนักศึกษาต้องอยู่ช่องซ้ายบนสุด และเลื่อนรายชื่ออาจารย์ฝั่งขวาขึ้น "
                         "ให้คนแรกอยู่แถวเดียวกับนักศึกษา"
                         "\n\n"
                         "ดูตัวอย่างการเรียงรายชื่อได้ในคู่มือการจัดรูปแบบ (เรียงตามลูกศรสีเหลือง)"
                         "\n"
                         "https://bit.ly/4jXLjgw"),
                "text_en": ("Signature pages (Pages i - ii)"
                            "\n"
                            "Please restructure the signature pages to match the template, "
                            "using the designated font and table frames. Do not move the "
                            "name slots or resize the frames to fit the number of names."
                            "\n"
                            "(1) The names in each committee and their order as in the approved "
                            "document, starting from the top-right slot and going down"
                            "\n"
                            "(2) If there are more than 5 committee members, place the 6th "
                            "name onward in the slot to the left of the 5th name (the slot "
                            "above the Dean of the Faculty of Graduate Studies), then continue "
                            "upward toward the student's name."
                            "\n"
                            "(3) For any slots without a name, keep the sample text and change "
                            "its font color to white. Do not delete the slots or table frames."
                            "\n"
                            "(4) Remove all positions listed below the committee members' "
                            "degrees (for example, Co-advisor, Member)."
                            "\n"
                            "(5) For every committee member, list only their highest degree "
                            "(one entry only)."
                            "\n"
                            "(6) For joint programmes, the Head of the Work Unit (Dean/Director) "
                            "box on signature page 2 must name only one person: the head of the unit "
                            "to which the major advisor is affiliated."
                            "\n"
                            "(7) The student's signature slot must be the top-left slot. Move the "
                            "committee names on the right up so that the first name is on the same "
                            "row as the student."
                            "\n\n"
                            "See the formatting manual for how to order the names "
                            "(follow the yellow arrows)."
                            "\n"
                            "https://bit.ly/4jXLjgw"),
            },
        ],
    },
    {
        "id": "LATE_FEE",
        "item": "เล่มไม่ผ่าน: มีค่าปรับไหม",
        "item_en": "Not passed: is there a late fine?",
        "why": "ระบบไม่รู้เรื่องค่าปรับ เลือกให้ตรงกับข้อมูลของนักศึกษา "
               "ข้อความปิดท้าย (ค่าปรับ วิธีส่งกลับ และช่องทางติดต่อ) "
               "จะถูกต่อท้ายข้อความสรุป",
        "why_en": "The system knows nothing about fines. Pick the one that matches "
                  "the student's record. The closing text (the fine, how to "
                  "resubmit, and who to contact) is appended to the summary.",
        "rule_id": "FORM.LATE_FEE_NOTE",
        "placement": "closing",
        "applies_to": "not_pass",
        "choices": [
            {
                "id": "LATE_FEE_NONE",
                "label": "ไม่มีค่าปรับ",
                "label_en": "No fine",
                "tone": "pass",
                "text": ("นักศึกษาไม่มีค่าปรับในการส่งเล่มล่าช้า "
                         "และระหว่างการแก้ไขไฟล์จะไม่มีการคำนวณค่าปรับเพิ่มเติม"
                         "\n"
                         "\n"
                         "หากดำเนินการแก้ไขตามรายละเอียดที่เจ้าหน้าที่แจ้งใน Remarks "
                         "เสร็จสิ้นแล้ว กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง "
                         "ในกรณีนักศึกษามีข้อสงสัยเกี่ยวกับการแก้ไขไฟล์ e-Thesis "
                         "หรือประสงค์จะสอบถามข้อมูลเพิ่มเติมเกี่ยวกับกระบวนการส่งไฟล์ "
                         "e-Thesis กรุณาติดต่อเจ้าหน้าที่งานบริการการศึกษา ผ่านช่องทาง "
                         "Line Official Account ID: @600qubzh "
                         "เพื่อให้เจ้าหน้าที่ดำเนินการตรวจสอบและให้ข้อมูลแก่นักศึกษาต่อไป"
                         "\n"
                         "\n"
                         "หากนักศึกษาไม่สามารถ Resubmit ผ่านระบบได้ "
                         "ขอให้นักศึกษาติดต่อเจ้าหน้าที่งานเทคโนโลยีสารสนเทศ ผ่าน Line "
                         "Offical Account ID @322wjrbo หรือผ่านลิ้งค์ "
                         "https://line.me/R/ti/p/@322wjrbo "
                         "เพื่อให้เจ้าหน้าที่ดำเนินการตรวจสอบต่อไป"
                         "\n"
                         "\n"
                         "สอบถามข้อมูลเพิ่มเติม"
                         "\n"
                         "supawit.mar@mahidol.ac.th"),
                "text_en": ("You have no fine for late submission, and no additional fees "
                            "are charged during the checking process."
                            "\n"
                            "\n"
                            "Please resubmit the document to the system once you have "
                            "made the corrections listed in the Remarks provided by the "
                            "staff. If students have any inquiries regarding the "
                            "correction of e-Thesis files or wish to obtain further "
                            "information about the e-Thesis submission process, please "
                            "contact the Academic Services staff via the Line Official "
                            "Account ID: @600qubzh. The staff will review the matter and "
                            "provide appropriate assistance accordingly."
                            "\n"
                            "\n"
                            "If you are unable to submit the revised file through the "
                            "system, please contact the IT staff via Line Offical Account "
                            "ID @322wjrbo or link: https://line.me/R/ti/p/@322wjrbo"
                            "\n"
                            "\n"
                            "For more information"
                            "\n"
                            "supawit.mar@mahidol.ac.th"),
            },
            {
                "id": "LATE_FEE_YES",
                "label": "มีค่าปรับ",
                "label_en": "Has a fine",
                "tone": "fail",
                # ตัด "กรณีที่นักศึกษามีค่าปรับ" ออก (เจ้าหน้าที่สั่ง ก.ย. 2569 ว่าให้
                # สองภาษาเท่ากัน) ประโยคแรกยืนยันไปแล้วว่ามีค่าปรับ จะพูดเป็นเงื่อนไข
                # ซ้ำอีกไม่ได้ — ฝั่งอังกฤษเขียนตรงแบบนี้อยู่แล้วตั้งแต่แรก
                "text": ("นักศึกษามีค่าปรับในการส่งเล่มล่าช้า "
                         "และระหว่างการแก้ไขไฟล์จะไม่มีการคำนวณค่าปรับเพิ่มเติม "
                         "จะได้รับเอกสารแจ้งค่าปรับ(Invoice)ผ่านระบบเมื่อ "
                         "กระบวนการตรวจสอบเสร็จสิ้นแล้ว"
                         "\n"
                         "\n"
                         "หากดำเนินการแก้ไขตามรายละเอียดที่เจ้าหน้าที่แจ้งใน Remarks "
                         "เสร็จสิ้นแล้ว กรุณาส่งกลับเข้าสู่ระบบอีกครั้ง "
                         "ในกรณีนักศึกษามีข้อสงสัยเกี่ยวกับการแก้ไขไฟล์ e-Thesis "
                         "หรือประสงค์จะสอบถามข้อมูลเพิ่มเติมเกี่ยวกับกระบวนการส่งไฟล์ "
                         "e-Thesis กรุณาติดต่อเจ้าหน้าที่งานบริการการศึกษา ผ่านช่องทาง "
                         "Line Official Account ID: @600qubzh "
                         "เพื่อให้เจ้าหน้าที่ดำเนินการตรวจสอบและให้ข้อมูลแก่นักศึกษาต่อไป"
                         "\n"
                         "\n"
                         "หากนักศึกษาไม่สามารถ Resubmit ผ่านระบบได้ "
                         "ขอให้นักศึกษาติดต่อเจ้าหน้าที่งานเทคโนโลยีสารสนเทศ ผ่าน Line "
                         "Offical Account ID @322wjrbo หรือผ่านลิ้งค์ "
                         "https://line.me/R/ti/p/@322wjrbo "
                         "เพื่อให้เจ้าหน้าที่ดำเนินการตรวจสอบต่อไป"
                         "\n"
                         "\n"
                         "สอบถามข้อมูลเพิ่มเติม"
                         "\n"
                         "supawit.mar@mahidol.ac.th"),
                "text_en": ("You have a fine for late submission, and no additional fees "
                            "are charged during the checking process. The invoice will be "
                            "issued through the system after the checking process is "
                            "completed."
                            "\n"
                            "\n"
                            "Please resubmit the document to the system once you have "
                            "made the corrections listed in the Remarks provided by the "
                            "staff. If students have any inquiries regarding the "
                            "correction of e-Thesis files or wish to obtain further "
                            "information about the e-Thesis submission process, please "
                            "contact the Academic Services staff via the Line Official "
                            "Account ID: @600qubzh. The staff will review the matter and "
                            "provide appropriate assistance accordingly."
                            "\n"
                            "\n"
                            "If you are unable to submit the revised file through the "
                            "system, please contact the IT staff via Line Offical Account "
                            "ID @322wjrbo or link: https://line.me/R/ti/p/@322wjrbo"
                            "\n"
                            "\n"
                            "For more information"
                            "\n"
                            "supawit.mar@mahidol.ac.th"),
            },
        ],
    },
    {
        # หัวข้อนี้ขึ้นเฉพาะเล่มที่ตรวจแล้วผ่าน — คนละคำถามกับ LATE_FEE ข้างบน ซึ่งถาม
        # เรื่องค่าปรับของเล่มที่ยังต้องแก้ ถ้อยคำสองชุดนี้ขัดกันเอง (ชุดหนึ่งบอกให้
        # ส่งกลับมาแก้ อีกชุดบอกว่าเสร็จสิ้นแล้ว) จึงต้องแยกหัวข้อ ไม่ใช่แค่แยกปุ่ม
        #
        # ยังไม่กด = ข้อความสรุปมีแค่ "ผลการตรวจ: ผ่าน" กับ "ไม่พบจุดที่ต้องแก้ไข"
        # เจ้าหน้าที่กำหนดไว้แบบนี้ (ก.ย. 2569) ขั้นตอนถัดไปทั้งชุดผูกกับการกดปุ่ม
        "id": "PASS_FEE",
        "item": "เล่มผ่าน: ผ่านแบบมีค่าปรับหรือไม่",
        "item_en": "Passed: with or without a late fine?",
        "why": "เลือกให้ตรงกับข้อมูลของนักศึกษา แล้วข้อความขั้นตอนถัดไป "
               "(ส่งหน้าลงนามภายใน 30 วัน ขออนุมัติปริญญา และแบบสอบถาม) "
               "จะถูกต่อท้ายข้อความสรุป ถ้าไม่กด นักศึกษาจะไม่ได้ข้อความชุดนี้เลย",
        "why_en": "Pick the one that matches the student's record. The next-step "
                  "text (submitting the signature pages within 30 days, requesting "
                  "the degree, and the survey) is then appended to the summary. "
                  "Without pressing, the student gets none of it.",
        "rule_id": "FORM.LATE_FEE_NOTE",
        "placement": "closing",
        "applies_to": "pass",
        "choices": [
            {
                "id": "PASS_FEE_NONE",
                "label": "ผ่าน ไม่มีค่าปรับ",
                "label_en": "Passed, no fine",
                "tone": "pass",
                "text": _PASS_NO_FEE_TH,
                "text_en": _PASS_NO_FEE_EN,
            },
            {
                "id": "PASS_FEE_YES",
                "label": "ผ่าน มีค่าปรับ",
                "label_en": "Passed, with a fine",
                "tone": "fail",
                "text": _PASS_FEE_TH,
                "text_en": _PASS_FEE_EN,
            },
        ],
    },
]
STAFF_CHECK_BY_ID = {check["id"]: check for check in STAFF_CHECKS}
# ตัวเลือกที่ "มีถ้อยคำจริง" เท่านั้นที่หาเจอจากตรงนี้ ปุ่มอย่าง "ถูกต้อง" จึงไม่เพิ่มอะไร
STAFF_CHOICE_BY_ID = {
    choice["id"]: (check, choice)
    for check in STAFF_CHECKS for choice in check["choices"] if choice["text"]
}

# ถ้อยคำไทยของเจ้าหน้าที่บอกเลขหน้าลงนามไว้ทั้งสองแบบ ("i - ii หรือ ก - ข" และ
# "ก - ข หรือ i - ii") เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้บอกเลขหน้าตามภาษาของเล่มแบบเดียวกับ
# กฎเลขหน้าหน้าลงนาม — เล่มหลักสูตรไทยได้ "ก - ข" เล่มอังกฤษได้ "i - ii"
# แก้เฉพาะท่อนเลขหน้า คำอื่นคงต้นฉบับทุกตัวอักษร ไม่รู้ภาษาเล่มคงถ้อยคำเดิมทั้งสองแบบ
# ฝั่งอังกฤษเขียน "i - ii" แบบเดียวอยู่แล้ว และห้ามมีอักษรไทย จึงไม่แตะ
_SIGNATURE_PAGES_BOTH = re.compile(r"i - ii หรือ ก - ข|ก - ข หรือ i - ii")
_SIGNATURE_PAGES_BY_STYLE = {"thai": "ก - ข", "roman": "i - ii"}


def staff_text_for_book(text, label_style):
    """ถ้อยคำไทยของเจ้าหน้าที่ที่บอกเลขหน้าลงนามเฉพาะแบบของภาษาเล่ม"""
    pages = _SIGNATURE_PAGES_BY_STYLE.get(label_style)
    return _SIGNATURE_PAGES_BOTH.sub(pages, text) if pages and text else text


# ---------- โครงสร้างหน้าลงนาม: ข้อความตามข้อที่เจ้าหน้าที่ติ้กไม่ผ่าน (อัปเดต 1.4) ----------
# เจ้าของสั่ง (19 ต.ค. 2569): หน้าต่างตรวจหน้าลงนามก่อนตรวจเล่มมีเช็กลิสต์ (1)-(5) (+ (6) โครงการร่วม 1.34) ข้อความที่แจ้ง
# นักศึกษามาจาก "ข้อที่ติ้กไม่ผ่านเท่านั้น" เรียงเลขใหม่ (1), (2), ... ประโยคนำ บรรทัดคู่มือ และลิงก์คงไว้
# ถ้อยคำทั้งหมดยังมาจาก text/text_en ฉบับเต็มของ SIGNATURE_LAYOUT_WRONG ที่เดียว ไม่แยกเก็บซ้ำ
SIGNATURE_LAYOUT_WRONG = "SIGNATURE_LAYOUT_WRONG"
SIGNATURE_LAYOUT_OK = "SIGNATURE_LAYOUT_OK"
SIGNATURE_ITEM_PREFIX = "SIGNATURE_LAYOUT_ITEM_"
_LAYOUT_ITEM_LINE = re.compile(r"^\((\d+)\)\s*")
# ข้อที่เข้าข้อความเฉพาะเมื่อติ๊กเอง — กด "โครงสร้างหน้าลงนามผิด" โดยไม่ติ๊กข้อใด (ทางเก่า = ทุกข้อ) ไม่ได้ข้อเหล่านี้
# ข้อ (6) โครงการร่วม (อัปเดต 1.34): นักศึกษาที่ไม่ใช่โครงการร่วมไม่ควรเห็นข้อนี้
# ข้อ (7) นักศึกษาอยู่ผิดช่อง (อัปเดต 2.10): เล่มส่วนใหญ่ไม่ผิดข้อนี้ และในขั้นที่ 1 เว้นไม่ตอบได้
SIGNATURE_LAYOUT_OPT_IN = frozenset({6, 7})
# ข้อที่ขั้นที่ 1 เว้นไม่ตอบได้ (อัปเดต 2.10 "เจ้าหน้าที่ไม่ตอบ = ไม่บังคับ") — ข้ออื่นต้องตอบครบเหมือนเดิม (main.precheck_answer)
# ไม่ตอบ = ข้อแดงอัตโนมัติ "นักศึกษาอยู่ผิดช่อง" (2.9) ขึ้นตามเดิม
SIGNATURE_LAYOUT_OPTIONAL = frozenset({7})


def signature_layout_items(text):
    """ข้อเช็กลิสต์ (เลข, ข้อความ) จากถ้อยคำฉบับเต็ม — ใช้แสดงในหน้าต่างและหน้ารายงาน"""
    out = []
    for line in (text or "").split("\n"):
        match = _LAYOUT_ITEM_LINE.match(line.strip())
        if match:
            out.append((int(match.group(1)), line.strip()[match.end():]))
    return out


def signature_failed_items(staff, prefix=SIGNATURE_ITEM_PREFIX):
    """เลขข้อเช็กลิสต์ที่ติ้กไม่ผ่าน จาก id "<prefix><n>" ในชุด staff (ค่าจากหน้าเว็บ เชื่อไม่ได้)"""
    found = set()
    for key in staff or ():
        key = str(key)
        if key.startswith(prefix) and key[len(prefix):].isdigit():
            found.add(int(key[len(prefix):]))
    return found


def signature_layout_text(text, failed_items):
    """ถ้อยคำโครงสร้างหน้าลงนามเฉพาะข้อที่ไม่ผ่าน เรียงเลขใหม่ — ไม่ระบุข้อเลย = ทุกข้อ

    "ไม่ระบุข้อ" คือหน้าเก่าหรือคำขอเก่าที่ส่งมาแค่ SIGNATURE_LAYOUT_WRONG ต้องได้ถ้อยคำเต็มแบบเดิม
    — ยกเว้นข้อใน SIGNATURE_LAYOUT_OPT_IN ที่เข้าเฉพาะเมื่อติ๊กเอง (ข้อ (6) โครงการร่วม อัปเดต 1.34)
    """
    numbers = [n for n, _line in signature_layout_items(text)]
    wanted = ({n for n in (failed_items or ()) if n in numbers}
              or {n for n in numbers if n not in SIGNATURE_LAYOUT_OPT_IN})
    out, k = [], 0
    for line in (text or "").split("\n"):
        match = _LAYOUT_ITEM_LINE.match(line.strip())
        if not match:
            out.append(line)
        elif int(match.group(1)) in wanted:
            k += 1
            out.append(f"({k}) " + line.strip()[match.end():])
    return "\n".join(out)


SIGNATURE_NAMES_WRONG = "SIGNATURE_NAMES_WRONG"
SIGNATURE_NAMES_OK = "SIGNATURE_NAMES_OK"
SIGNATURE_NAMES_ITEM_PREFIX = "SIGNATURE_NAMES_ITEM_"
# ข้อจำนวนกรรมการที่ระบบนับเองแล้วไม่ตรง (_report_committee_count) ขึ้นต้นด้วยถ้อยคำเหล่านี้
_COMMITTEE_COUNT_FOUND = ("รายชื่อไม่ครบตามที่ได้รับอนุมัติใน", "รายชื่อเกินจากที่ได้รับอนุมัติใน")
_SIGNATURE_NAME_LEAD = {
    frozenset({"wrong"}): "รายชื่อไม่ถูกต้อง",
    frozenset({"short"}): "รายชื่อไม่ครบ",
    frozenset({"wrong", "short"}): "รายชื่อไม่ถูกต้องและไม่ครบ",
}


def signature_name_items(staff):
    """เลขข้อรายชื่อที่ติ๊กว่าผิด จาก id "SIGNATURE_NAMES_ITEM_<n>" — เลขที่ไม่รู้จักทิ้งเงียบ ๆ"""
    known = {n for n, _kind, _problem in SIGNATURE_NAME_PROBLEMS}
    return signature_failed_items(staff, SIGNATURE_NAMES_ITEM_PREFIX) & known


def committee_names_by_kind(approved):
    """รายชื่อกรรมการตามข้อมูลอนุมัติ {"advisory": [...], "exam": [...]} ในรูปที่แสดงในรายงาน

    เก็บไว้ใน context ของผลตรวจ ข้อความสรุปที่สร้างใหม่ทุกครั้งที่เจ้าหน้าที่กด จึงบอกได้ว่า
    ควรมีชื่ออะไรบ้าง โดยไม่ต้องย้อนไปหาข้อมูลอนุมัติของงาน
    """
    committees = (approved or {}).get("committees") or {}
    return {kind: [_display_committee_name(name) for name in _committee_names(committees.get(kind) or [])
                   if name]
            for kind in SIGNATURE_PAGE_COMMITTEE}


def signature_name_issues(report, staff):
    """จุดที่ต้องแก้จากข้อรายชื่อที่เจ้าหน้าที่ติ๊กว่าผิด — หน้าลงนามละไม่เกินหนึ่งข้อ

    ตำแหน่ง / "รายชื่อไม่ถูกต้อง|ไม่ครบตามที่ได้รับอนุมัติใน บฑ.x" / "กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.x"
    ไม่ยกรายชื่อตาม บฑ. มาในข้อความ (เจ้าของยืนยัน 20 ต.ค. 2569) — ข้อที่ระบบนับจำนวนเองยังยกรายชื่อเหมือนเดิม
    ติ๊กทั้งสองข้อของหน้าเดียวกัน = ข้อเดียวว่า "ไม่ถูกต้องและไม่ครบ" (แก้ที่รายชื่อชุดเดียวกัน)

    ข้อ "ไม่ครบ" ของหน้าที่ระบบฟ้องจำนวนไม่ตรงไว้แล้ว ไม่แจ้งซ้ำ — นักศึกษาจะได้สองข้อที่พูดเรื่อง
    เดียวกัน ข้อของระบบบอกจำนวนที่นับได้ด้วย จึงเก็บข้อนั้นไว้
    """
    ticked = signature_name_items(staff)
    if not ticked:
        return []
    report = report or {}
    context = report.get("context") or {}
    refs = context.get("signature_refs") or []
    reds = (report.get("issues_by_zone") or {}).get("RED") or []
    out = []
    for k, kind in enumerate(SIGNATURE_PAGE_COMMITTEE, start=1):
        page = f"หน้าลงนาม {k}"
        problems = {problem for n, which, problem in SIGNATURE_NAME_PROBLEMS
                    if which == kind and n in ticked}
        counted = any(
            (str(issue.get("location") or "") == page
             or str(issue.get("location") or "").startswith(page + " ("))
            and str(issue.get("found") or "").startswith(_COMMITTEE_COUNT_FOUND)
            for issue in reds)
        if counted:
            problems.discard("short")
        if not problems:
            continue
        form = committee_source_form(kind)
        expected = f"กรุณาตรวจสอบรายชื่อตามเอกสาร {form}"
        ref = refs[k - 1] if len(refs) >= k and refs[k - 1] else ""
        out.append({
            "part": "front_matter",
            "location": f"{page} ({ref})" if ref else page,
            "found": f"{_SIGNATURE_NAME_LEAD[frozenset(problems)]}ตามที่ได้รับอนุมัติใน {form}",
            "expected": expected,
            "fix": "",
            "system_note": False,
            "staff_choice": SIGNATURE_NAMES_WRONG,
            **rule_reference("FRONT.COMMITTEE"),
        })
    return out


# ---------- ผลตรวจ Turnitin (อัปเดต 1.4) ----------
# เจ้าของสั่ง (19 ต.ค. 2569): แนบไฟล์ Turnitin ทุกเล่ม ดูที่แผ่น Overall Similarity ต้องไม่เกิน 25%
# เกิน = สีแดงเข้าข้อความสรุป · อ่านตัวเลขไม่ได้ = สีส้มให้เจ้าหน้าที่เปิดไฟล์ดูเอง
# รายงาน Turnitin รุ่นปัจจุบันพิมพ์ "28% Overall Similarity" ไว้หน้า 2 (ตัวอย่างจริง 2 ไฟล์ ต.ค. 2569)
TURNITIN_LIMIT = 25
_TURNITIN_OVERALL = re.compile(r"(\d{1,3})\s*%\s*Overall\s+Similarity", re.I)


def turnitin_similarity(pdf_path, max_pages=6):
    """ค่า Overall Similarity (เปอร์เซ็นต์ เต็มจำนวน) จากไฟล์รายงาน Turnitin — None ถ้าหาไม่เจอ/เปิดไม่ได้"""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pg in pdf.pages[:max_pages]:
                match = _TURNITIN_OVERALL.search(pg.extract_text() or "")
                if match and int(match.group(1)) <= 100:
                    return int(match.group(1))
    except Exception:
        return None
    return None


# เล่มรูปแบบ 2 (ตีพิมพ์) ไม่ต้องใช้บทที่ 2 (ผลงานตีพิมพ์) ในการตรวจ Turnitin — บรรทัดท้ายข้อเกินเกณฑ์
# (อัปเดต 1.25 ถ้อยคำเจ้าของ 3 ธ.ค. 2569) · รูปแบบ 1 ข้อความเหมือนเดิมทุกตัว
TURNITIN_FORMAT2_STEP = "(3) ไม่ต้องใช้บทที่ 2 ในการตรวจ"


def turnitin_book_format(approved, body_ch):
    """รูปแบบเล่มสำหรับข้อ Turnitin — format ในข้อมูลอนุมัติ (1/2) · ไม่มีค่า = รูปแบบที่ระบบอ่านจากเล่ม (ชื่อบทที่ 1)"""
    selected = str((approved or {}).get("format", "") or "")
    if selected in {"1", "2"}:
        return int(selected)
    return resolve_option(body_ch, None, "strict")


def _add_turnitin_format2_step(rep, book_format):
    """เล่มรูปแบบ 2: ต่อบรรทัด (3) ท้ายข้อ Turnitin เกินเกณฑ์ (อัปเดต 1.25) — ข้อ Turnitin ถูกแจ้งก่อนรู้รูปแบบเล่ม จึงเติมทีหลัง"""
    if book_format != 2:
        return
    for issue in rep.zones.get("RED") or []:
        if (issue.get("rule_id") == "TURNITIN.SIMILARITY" and str(issue.get("found", "")).startswith("ผลตรวจ Turnitin ที่แนบมา")
                and TURNITIN_FORMAT2_STEP not in (issue.get("notice") or "")):
            issue["notice"] = (issue.get("notice") or "") + "\n" + TURNITIN_FORMAT2_STEP


def _report_turnitin(rep, turnitin):
    """ข้อของไฟล์ Turnitin ในผลตรวจ — turnitin = {"similarity": int|None} หรือ None (ไม่ได้ส่งมา = ไม่ตรวจ)

    อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): ระบบอ่านค่าไม่ได้ เจ้าหน้าที่ตัดสินที่ขั้นที่ 1 (apply_turnitin_answer)
      by_staff=True    = ค่าที่เจ้าหน้าที่กรอกเอง ตัดสินเหมือนค่าที่ระบบอ่านได้ทุกอย่าง และรายงานบอกว่ากรอกเอง
      not_turnitin=True = ไฟล์ที่แนบไม่ใช่ผลตรวจ Turnitin = แดง
    """
    if not turnitin:
        return
    value = turnitin.get("similarity")
    # ถ้อยคำที่เจ้าหน้าที่รีวิวแล้ว (19 ต.ค. 2569) เกลาจากข้อความที่เคยใช้ "Please re-check the Turnitin report. ..."
    # เนื้อหาหลัก = บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย · ไม่บอกช่องทางส่ง (ส่งช่องทางเดิม) แต่บอกว่าติดต่อหอสมุดฯ
    # ขั้นตอน (1) (2) และบรรทัดหอสมุดฯ อยู่ใน notice ให้เป็นบรรทัดของตัวเองในข้อความสรุป
    main_content = "เนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย)"
    if turnitin.get("not_turnitin"):
        # ต่อยอดจากถ้อยคำที่เจ้าหน้าที่รีวิวแล้ว (19 ต.ค. 2569) — ถ้อยคำเจ้าของ 27 ต.ค. 2569
        rep.add("RED", "-", "ไฟล์ Turnitin", "ไฟล์ที่แนบมาไม่ใช่ผลตรวจ Turnitin",
                "กรุณาแนบไฟล์ผลตรวจ Turnitin ที่ถูกต้อง ดังนี้",
                "แนบไฟล์ผลตรวจ Turnitin ที่มีทั้งหน้าปกและหน้า Overall Similarity",
                "TURNITIN.SIMILARITY",
                notice=("(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity\n"
                        f"(2) ตรวจ{main_content} โดยค่า Overall Similarity ต้องไม่เกิน {TURNITIN_LIMIT}%"))
        return
    if value is not None and turnitin.get("by_staff"):
        rep.add_info("-", "ไฟล์ Turnitin",
                     f"ค่า Overall Similarity {value}% เจ้าหน้าที่กรอกเองที่ขั้นที่ 1 (ระบบอ่านค่าจากไฟล์ไม่ได้)")
    if value is None:
        rep.add("ORANGE", "-", "ไฟล์ Turnitin",
                "ระบบอ่านค่า Overall Similarity จากไฟล์ Turnitin ไม่ได้",
                "ไฟล์ผลตรวจ Turnitin ที่ส่งต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity "
                f"และค่า Overall Similarity ของ{main_content} ต้องไม่เกิน {TURNITIN_LIMIT}%",
                "เปิดไฟล์ Turnitin ดูค่า Overall Similarity ด้วยตา ถ้าไม่เกินเกณฑ์ให้กดผ่าน",
                "TURNITIN.SIMILARITY")
    elif value > TURNITIN_LIMIT:
        rep.add("RED", "-", "ไฟล์ Turnitin",
                f"ผลตรวจ Turnitin ที่แนบมามีค่า Overall Similarity {value}% "
                f"ซึ่งเกินเกณฑ์ที่กำหนด (ต้องไม่เกิน {TURNITIN_LIMIT}%)",
                "กรุณาดำเนินการดังนี้",
                f"ปรับเนื้อหาให้ค่า Overall Similarity ไม่เกิน {TURNITIN_LIMIT}% แล้วแนบผลตรวจ Turnitin ใหม่",
                "TURNITIN.SIMILARITY",
                notice=(f"(1) ปรับแก้เนื้อหาส่วนที่ซ้ำ แล้วตรวจ Turnitin ใหม่ ให้ค่า Overall Similarity "
                        f"ของ{main_content} ไม่เกิน {TURNITIN_LIMIT}%\n"
                        "(2) แนบไฟล์ผลตรวจ Turnitin ฉบับใหม่ โดยไฟล์ต้องมีทั้งหน้าปก (Cover page) "
                        "และหน้า Overall Similarity\n"
                        "กรณีที่ไม่สามารถปรับแก้ไขร้อยละการคัดลอกได้ กรุณาติดต่อหอสมุดฯ "
                        "เพื่อขอยกเว้น (Exclude) คำที่เป็นคำศัพท์เฉพาะได้"))


def turnitin_answer(raw):
    """คำตอบเรื่อง Turnitin จากหน้าขั้นที่ 1 -> {"choice": "value", "similarity": n} / {"choice": "not_turnitin"} / None

    None = ยังไม่เลือก (คงข้อส้มเดิม) · ValueError = ค่าที่ส่งมาใช้ไม่ได้ (ค่า % ต้องเป็นจำนวนเต็ม 0–100)
    """
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        raise ValueError("turnitin")
    choice = raw.get("choice")
    if choice == "not_turnitin":
        return {"choice": "not_turnitin"}
    if choice == "value":
        value = raw.get("similarity")
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError("similarity")
        return {"choice": "value", "similarity": value}
    raise ValueError("choice")


def apply_turnitin_answer(report, answer):
    """ผลตรวจหลังเจ้าหน้าที่ตัดสินไฟล์ Turnitin ที่ระบบอ่านค่าไม่ได้ ที่ขั้นที่ 1 (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)

    ใช้เฉพาะเมื่อผลตรวจมีข้อส้ม "ระบบอ่านค่า Overall Similarity ... ไม่ได้" — ระบบอ่านค่าได้ = คืนผลเดิม
    เอาข้อส้มนั้นออก แล้วใส่ผลตามที่เจ้าหน้าที่เลือกด้วยกฎเดียวกับตอนระบบอ่านได้ (_report_turnitin) จากนั้น
    สร้างผลตรวจใหม่ทั้งชุดผ่าน check_result (สี ตัวเลข ข้อความสรุป และชีทจึงตามไปทางเดียวกัน)
    """
    choice = (answer or {}).get("choice")
    zones = (report or {}).get("issues_by_zone") or {}
    unread = [issue for issue in zones.get("ORANGE") or []
              if issue.get("rule_id") == "TURNITIN.SIMILARITY"]
    if not unread or choice not in ("value", "not_turnitin"):
        return report
    rep = Report()
    rep.zones = {zone: [dict(issue) for issue in zones.get(zone) or []
                        if not (zone == "ORANGE" and issue in unread)]
                 for zone in ("RED", "ORANGE", "YELLOW")}
    rep.info = [dict(item) for item in report.get("info") or []]
    rep.human_checklist = [dict(item) for item in report.get("human_checklist") or []]
    rep.verification = [{**group, "checks": [dict(c) for c in group.get("checks") or []]}
                        for group in report.get("verification") or []]
    if choice == "value":
        _report_turnitin(rep, {"similarity": answer["similarity"], "by_staff": True})
        _add_turnitin_format2_step(rep, ((report or {}).get("context") or {}).get("book_format"))
    else:
        _report_turnitin(rep, {"similarity": None, "not_turnitin": True})
    return check_result(rep, report.get("context"), report.get("not_checked") or NOT_CHECKED)


# ---------- ค่าปรับส่งเล่มล่าช้า (อัปเดต 1.4) ----------
# เจ้าของสั่ง (19 ต.ค. 2569): วันครบกำหนด = วันที่สอบผ่าน + 20 วัน (วันปฏิทิน รวมวันหยุด)
# ส่งเข้าระบบหลังวันครบกำหนด = มีค่าปรับ · ส่งตรงวันครบกำหนดพอดี = ไม่มี
LATE_FEE_GRACE_DAYS = 20
_MONTHS_EN = {name.lower(): i for i, name in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"), start=1)}
_MONTHS_TH_SHORT = {name: i for i, name in enumerate(
    ("มค", "กพ", "มีค", "เมย", "พค", "มิย", "กค", "สค", "กย", "ตค", "พย", "ธค"), start=1)}
_MONTHS_TH = {name: i for i, name in enumerate(
    ("มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม",
     "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"), start=1)}


_FEE_ERA = re.compile(r"พ\.?\s*ศ\.?|ค\.?\s*ศ\.?|\bB\.\s*E\.|\bA\.\s*D\.")


def _month_number(word):
    word = (word or "").strip().rstrip(".,")
    if word in _MONTHS_TH:
        return _MONTHS_TH[word]
    if word.replace(".", "") in _MONTHS_TH_SHORT:
        return _MONTHS_TH_SHORT[word.replace(".", "")]
    word = word.lower()
    if word in _MONTHS_EN:
        return _MONTHS_EN[word]
    return next((i for name, i in _MONTHS_EN.items() if len(word) >= 3 and name.startswith(word)), None)


def parse_exam_date(text):
    """วันที่สอบผ่านจากช่องในแบบฟอร์ม → datetime.date หรือ None ถ้าอ่านไม่ได้

    รับ "30 November 2023" · "30 November, 2023" · "November 30, 2023" · "11 พฤษภาคม 2569"
    (พ.ศ. แปลงเป็น ค.ศ.) · มีคำ "พ.ศ." / "วันที่" นำหน้าได้
    """
    # ไม่ใช้ _ERA_PREFIX — ตัวนั้นไม่สนตัวพิมพ์และไม่บังคับจุด "be" ใน "November" จึงถูกตัดทิ้ง
    value = _FEE_ERA.sub(" ", re.sub(r"^\s*(?:วันที่|on)\s*", "", str(text or ""), flags=re.I))
    value = re.sub(r"\s+", " ", value.replace(",", " ")).strip()
    day_first = re.match(r"^(\d{1,2}) (\S+) (\d{4})$", value)
    month_first = re.match(r"^(\S+) (\d{1,2}) (\d{4})$", value)
    if day_first:
        day, month, year = int(day_first.group(1)), _month_number(day_first.group(2)), int(day_first.group(3))
    elif month_first:
        day, month, year = int(month_first.group(2)), _month_number(month_first.group(1)), int(month_first.group(3))
    else:
        return None
    return _calendar_date(day, month, year)


def _calendar_date(day, month, year):
    """datetime.date จากตัวเลข (ปี พ.ศ. แปลงเป็น ค.ศ.) — None ถ้าไม่ใช่วันที่มีจริง"""
    if year > 2400:
        year -= 543
    try:
        return datetime.date(year, month, day) if month else None
    except ValueError:
        return None


_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
_DATE_YEAR = r'((?:19|20|25)\d{2})(?!\d)'
_DATE_ERA = r'(?:(?:พ\.?\s*ศ\.?|ค\.?\s*ศ\.?|พุทธศักราช|คริสต์ศักราช|B\.?\s*E\.?|A\.?\s*D\.?|ปี)\s*)?'
_DATE_ORDINAL = r'(?:st|nd|rd|th)?'
_DATE_MONTH = r'([A-Za-z]{3,9}\.?|[ก-๙][ก-๙.]*?)'
_DATE_FORMS = (
    # 14 October 2026 · 14th of October, 2026 · 14-Oct-2026 · 14 ต.ค. พ.ศ. 2569 → วัน เดือน ปี
    (re.compile(rf'(?<![\d/.-])(\d{{1,2}}){_DATE_ORDINAL}[\s-]*(?:of\s+|เดือน\s*)?{_DATE_MONTH}[\s,-]*{_DATE_ERA}{_DATE_YEAR}', re.I),
     (1, 2, 3)),
    # October 14, 2026 · Oct. 14th 2026 — ต้องมีตัวคั่นก่อนปี ไม่งั้น "October 2026" อ่านเป็นวันที่ 20
    (re.compile(rf'(?<![A-Za-zก-๙]){_DATE_MONTH}\s*(\d{{1,2}}){_DATE_ORDINAL}(?:\s*,\s*|\s+){_DATE_ERA}{_DATE_YEAR}', re.I),
     (2, 1, 3)),
    # 14/10/2026 · 14-10-2569 · 14.10.2026 — ปีต้องครบ 4 หลัก
    (re.compile(rf'(?<![\d/.-])(\d{{1,2}})([/.-])(\d{{1,2}})\2{_DATE_YEAR}'), (1, 3, 4)),
    # 2026-10-14
    (re.compile(r'(?<![\d/.-])((?:19|20|25)\d{2})-(\d{1,2})-(\d{1,2})(?![\d-])'), (3, 2, 1)),
)


def dates_on_page(text):
    """วันที่ทุกตัวในข้อความ ไม่ว่าจะพิมพ์รูปแบบไหน เรียงตามที่พิมพ์ → [(datetime.date, ข้อความที่พิมพ์)]

    เลขล้วนอ่านเป็น วัน/เดือน/ปี ตามธรรมเนียมไทย อ่านเป็น เดือน/วัน/ปี เฉพาะตอนเลขตัวกลางเกิน 12 ("10/14/2026")
    """
    source = text or ""
    digits = source.translate(_THAI_DIGITS)
    found = []
    for pattern, (day_at, month_at, year_at) in _DATE_FORMS:
        for match in pattern.finditer(digits):
            day, month = int(match.group(day_at)), match.group(month_at)
            month = int(month) if month.isdigit() else _month_number(month)
            if month and month > 12 and day <= 12:
                day, month = month, day
            value = _calendar_date(day, month, int(match.group(year_at)))
            if value:
                found.append((match.start(), value, re.sub(r'\s+', ' ', source[match.start():match.end()]).strip()))
    return [(value, printed) for _start, value, printed in sorted(found, key=lambda item: item[0])]


def late_fee(exam_date_text, submitted_iso):
    """คิดค่าปรับจากวันที่สอบผ่านกับวันที่ส่งเข้าระบบ (yyyy-mm-dd จากช่องวันที่ในแบบฟอร์ม)

    คืน {"exam", "due", "submitted": date, "late": bool, "days_late": int} หรือ None ถ้าอ่านวันใดวันหนึ่งไม่ได้
    (None = ระบบคิดไม่ได้ ให้เจ้าหน้าที่เลือกค่าปรับเองแบบเดิม)
    """
    # ช่องวันที่สอบอาจกรอกสองภาษาคั่นด้วย "/" ("29 June 2026 / 29 มิถุนายน 2569") ใช้วันแรกที่อ่านได้
    exam = next((d for d in map(parse_exam_date, str(exam_date_text or "").split("/")) if d), None)
    try:
        submitted = datetime.date.fromisoformat(str(submitted_iso or "").strip())
    except ValueError:
        submitted = None
    if not exam or not submitted:
        return None
    due = exam + datetime.timedelta(days=LATE_FEE_GRACE_DAYS)
    days_late = max(0, (submitted - due).days)
    return {"exam": exam, "due": due, "submitted": submitted,
            "late": days_late > 0, "days_late": days_late}


def staff_checks_for_book(label_style):
    """ทะเบียน STAFF_CHECKS ที่ถ้อยคำไทยบอกเลขหน้าตามภาษาเล่ม (สำเนา ไม่แก้ทะเบียนกลาง)

    หน้ารายงานจับคู่คำแปลอังกฤษด้วยตัวข้อความไทยจากทะเบียนที่ได้รับ จึงต้องได้ถ้อยคำ
    ชุดเดียวกับที่ข้อความสรุปพิมพ์ ไม่งั้นบรรทัดที่เปลี่ยนเลขหน้าแล้วจะหาคู่แปลไม่เจอ
    """
    return [dict(check, choices=[dict(choice, text=staff_text_for_book(choice["text"], label_style))
                                 for choice in check["choices"]])
            for check in STAFF_CHECKS]


def report_label_style(report):
    """ชนิดเลขหน้าส่วนนำของเล่มที่ run_check เก็บไว้ ("thai" / "roman" / None)"""
    return ((report or {}).get("context") or {}).get("front_label_style")


def check_applies(check, verdict):
    """หัวข้อนี้ใช้กับผลตรวจนี้หรือไม่

    เรื่องค่าปรับถูกถามสองที่ ด้วยถ้อยคำที่ขัดกันเอง — ชุดของเล่มที่ยังต้องแก้บอกให้
    ส่งกลับเข้าระบบ ส่วนชุดของเล่มที่ผ่านบอกว่าเสร็จสิ้นแล้วให้ส่งหน้าลงนามต่อ ถ้าไม่กัน
    ตามผลตรวจ นักศึกษาจะได้ทั้งสองย่อหน้าพร้อมกันเมื่อหน้าเว็บส่ง id มาทั้งคู่
    (หน้าเก่าค้างไว้ หรือเจ้าหน้าที่กดตอนผลตรวจยังเป็นอีกอย่าง)
    "รอยืนยัน" ไม่ใช่ผ่าน จึงนับเป็น not_pass
    """
    scope = check.get("applies_to")
    if scope == "pass":
        return verdict == "ผ่าน"
    if scope == "not_pass":
        return verdict != "ผ่าน"
    return True


def staff_choices(keys, placement, verdict=None):
    """ตัวเลือกที่เจ้าหน้าที่กด เรียงตามลำดับในทะเบียน ไม่ใช่ตามลำดับที่กด

    ลำดับที่กดเป็นเรื่องบังเอิญของแต่ละคน ข้อความที่ส่งให้นักศึกษาต้องเรียงเหมือนกันทุกครั้ง
    id ที่ไม่รู้จักถูกทิ้งเงียบ ๆ เพราะค่านี้มาจากหน้าเว็บ เชื่อไม่ได้
    verdict = None คือไม่กรองตามผลตรวจ (ใช้ตอนอยากได้ทั้งทะเบียน)
    """
    picked = {str(key) for key in (keys or ())}
    out = []
    for check in STAFF_CHECKS:
        if check.get("placement") != placement:
            continue
        if verdict is not None and not check_applies(check, verdict):
            continue
        for choice in check["choices"]:
            if choice["text"] and choice["id"] in picked:
                # หนึ่งหัวข้อตอบได้คำตอบเดียว หน้าเว็บคุมให้อยู่แล้ว แต่ค่าที่ส่งมาเชื่อไม่ได้
                # (หน้าเก่าค้างไว้ กดรัวจนคำขอสวนกัน หรือคำขอถูกส่งซ้ำ) ถ้าไม่คุมตรงนี้
                # นักศึกษาจะได้ข้อความที่ขัดกันเอง "นักศึกษาไม่มีค่าปรับ" แล้วตามด้วย
                # "นักศึกษามีค่าปรับ" ในย่อหน้าถัดไป
                out.append((check, choice))
                break
    return out


def staff_issue(check, choice, label_style=None, staff=None):
    """แปลงตัวเลือกที่เจ้าหน้าที่กด ให้อยู่ในรูปเดียวกับข้ออื่นในข้อความสรุป

    summary_text = ถ้อยคำที่เจ้าหน้าที่กำหนดมาทั้งย่อหน้า ให้พิมพ์ตรงตัว ไม่ผ่านการ
    ประกอบประโยคแบบ "ตำแหน่ง / ที่พบ / ต้องแก้เป็น" เพราะถ้อยคำชุดนี้บอกตำแหน่งไว้
    ในประโยคแรกอยู่แล้ว และเป็นคำสั่งที่เจ้าหน้าที่เขียนมาเอง
    ยกเว้นท่อนเลขหน้าลงนามที่บอกตามภาษาเล่ม (ดู staff_text_for_book)
    """
    return {
        "part": "front_matter",
        "location": check["section"],
        "found": "",
        "expected": "",
        "fix": "",
        "system_note": False,
        "summary_text": staff_text_for_book(
            signature_layout_text(choice["text"], signature_failed_items(staff))
            if choice["id"] == SIGNATURE_LAYOUT_WRONG else choice["text"], label_style),
        "staff_choice": choice["id"],
        **rule_reference(check["rule_id"]),
    }


def staff_section_issues(report, staff=None):
    """จุดที่ต้องแก้จากหัวข้อที่เจ้าหน้าที่กดเอง (placement = section)

    หัวข้อส่วนใหญ่ได้หนึ่งข้อต่อหนึ่งคำตอบ ยกเว้นรายชื่อกรรมการ (อัปเดต 1.5) ที่ได้หน้าลงนามละข้อ
    ข้อความสรุปและตัวเลขกล่อง "ต้องแก้" ต้องนับจากรายการชุดนี้ชุดเดียวกัน (ดู zone_counts)
    """
    out = []
    for check, choice in staff_choices(staff, "section"):
        if choice["id"] == SIGNATURE_NAMES_WRONG:
            out += signature_name_issues(report, staff)
        else:
            out.append(staff_issue(check, choice, report_label_style(report), staff))
    return out


# อัปเดต 1.33 (เจ้าของเลือก 17 ธ.ค. 2569 ทางเลือก ค): ปุ่ม "ระบบตรวจผิด" บนการ์ดสีแดง — แดงผิด (false alarm) ที่เจ้าหน้าที่กด
# หายจากทุกอย่างที่คิดจากการ์ด: ตัวเลขกล่อง ข้อความสรุป ผลตรวจ และชีท (ผลการพิจารณา / Pass or not / ช่องติ๊ก / note /
# รายละเอียด) · ส่งเป็นรายการคีย์แยก false_alarms รูปแบบ "RED:<index>" ไม่ยัดลง passed (แยกสถิติได้ — false_alarm_log)
# คีย์ที่ไม่ใช่รูปแบบนี้ หรือ index เกินจำนวนการ์ดแดง = ถูกเมิน · รับไม่เกิน FALSE_ALARM_MAX รายการเหมือน failed/passed
FALSE_ALARM_MAX = 200
_FALSE_ALARM_KEY = re.compile(r"RED:(\d{1,4})")
# รายงานที่ตัดข้อ "ระบบตรวจผิด" แล้ว — ตัดซ้ำไม่ได้ (index ของการ์ดแดงเลื่อนหลังตัด) ฟังก์ชันชั้นในจึงไม่ตัดอีก
_FALSE_ALARMS_APPLIED = "_false_alarms_applied"


def false_alarm_indices(report, false_alarms=None):
    """ลำดับการ์ดแดง (ตำแหน่งจริงในโซน) ที่เจ้าหน้าที่กด "ระบบตรวจผิด" เรียงจากน้อยไปมาก ไม่ซ้ำ"""
    # รายการเท่านั้น — สตริงเดี่ยว / dict / ตัวเลขจากคำขอแปลก ๆ ไม่นับ
    if not isinstance(false_alarms, (list, tuple, set, frozenset)):
        return []
    reds = (report.get("issues_by_zone") or {}).get("RED") or []
    picked = set()
    for key in list(false_alarms)[:FALSE_ALARM_MAX]:
        match = _FALSE_ALARM_KEY.fullmatch(str(key))
        if match and int(match.group(1)) < len(reds):
            picked.add(int(match.group(1)))
    return sorted(picked)


def false_alarm_issues(report, false_alarms=None):
    """การ์ดแดงที่เจ้าหน้าที่กด "ระบบตรวจผิด" (ใช้บันทึกสถิติ)"""
    if report.get(_FALSE_ALARMS_APPLIED):
        return []
    reds = (report.get("issues_by_zone") or {}).get("RED") or []
    return [reds[index] for index in false_alarm_indices(report, false_alarms)]


def without_false_alarms(report, false_alarms=None):
    """รายงานชุดที่ตัดการ์ดแดงที่เจ้าหน้าที่กด "ระบบตรวจผิด" ออก — ไม่แตะรายงานตัวจริง

    ผลตรวจของระบบเป็น "ไม่ผ่าน" เพราะมีแดง ถ้าแดงหายหมดเพราะระบบตรวจผิด ต้องคิดใหม่แบบ Report.verdict
    (ยังมีส้ม = "รอยืนยัน" แล้ว summary_verdict ยกเป็น "ผ่าน" เมื่อเจ้าหน้าที่ตัดสินส้มครบ · ไม่มีส้ม = "ผ่าน")
    ไม่งั้นเล่มที่ไม่เหลือจุดต้องแก้จะค้าง "ไม่ผ่าน" และคำถามค่าปรับของเล่มผ่านไม่ขึ้น
    ข้อส้ม/เหลืองใช้ index เดิม (failed/passed ไม่เปลี่ยนความหมาย)
    """
    if report.get(_FALSE_ALARMS_APPLIED):
        return report
    picked = set(false_alarm_indices(report, false_alarms))
    if not picked:
        return report
    zones = dict(report.get("issues_by_zone") or {})
    zones["RED"] = [issue for index, issue in enumerate(zones.get("RED") or []) if index not in picked]
    view = {**report, "issues_by_zone": zones, _FALSE_ALARMS_APPLIED: True}
    if report.get("verdict") == "ไม่ผ่าน" and not zones["RED"]:
        view["verdict"] = "รอยืนยัน" if zones.get("ORANGE") else "ผ่าน"
    return view


def without_staff_duplicates(report, staff=None):
    """ตัดข้อแดงที่เรื่องเดียวกับเช็กลิสต์โครงสร้างหน้าลงนามข้อที่เจ้าหน้าที่ตอบไม่ผ่าน (อัปเดต 2.10)

    ข้อแดง "นักศึกษาอยู่ผิดช่อง" (LAYOUT_ITEM_KEY = 7) + เจ้าหน้าที่กด "โครงสร้างหน้าลงนามผิด" และติ๊กข้อ (7)
    = นักศึกษาได้ข้อความเรื่องนี้ครั้งเดียว (บรรทัด (7) ในข้อโครงสร้าง) ทั้งตัวเลข ข้อความสรุป และชีต · เอาข้อ (7) ออก
    หรือเปลี่ยนการ์ดโครงสร้างเป็นอย่างอื่น = ข้อแดงกลับมา · ไม่แตะรายงานตัวจริง · ข้อส้ม/เหลืองไม่แตะ (index เดิม)
    """
    staff = [str(k) for k in (staff or ())]
    if SIGNATURE_LAYOUT_WRONG not in staff:
        return report
    failed = signature_failed_items(staff)
    reds = (report.get("issues_by_zone") or {}).get("RED") or []
    keep = [issue for issue in reds if issue.get(LAYOUT_ITEM_KEY) not in failed]
    if len(keep) == len(reds):
        return report
    return {**report, "issues_by_zone": {**(report.get("issues_by_zone") or {}), "RED": keep}}


def _staff_view(report, staff=None, false_alarms=None):
    """รายงานชุดที่ใช้คิดทุกอย่างจากคำตัดสิน: ตัด "ระบบตรวจผิด" (index เดิม) ก่อน แล้วตัดข้อแดงซ้ำกับเช็กลิสต์ (2.10)"""
    if report.get(_FALSE_ALARMS_APPLIED):
        return report
    view = without_false_alarms(report, false_alarms)
    view = without_staff_duplicates(view, staff)
    return view if view.get(_FALSE_ALARMS_APPLIED) else {**view, _FALSE_ALARMS_APPLIED: True}


def issues_to_fix(report, failed=None, passed=None, staff=None, false_alarms=None):
    """รายการในกลุ่ม "กรุณาแก้ไข" ของข้อความสรุป — นับเท่ากับกล่อง "ต้องแก้" บนหัวรายงานเสมอ

    - สีแดง: เข้าเสมอ
    - สีส้ม / สีเหลือง: เข้าเมื่อเจ้าหน้าที่กด "ไม่ผ่าน" เท่านั้น (กลายเป็นสีแดงทันที)
    - สีส้มที่ยังไม่กด อยู่กลุ่ม "รอยืนยัน" แยกต่างหาก (ดู issues_pending) — เจ้าหน้าที่สั่ง
      (ก.ย. 2569) ของเดิมสีส้มที่ยังไม่กดปนอยู่กลุ่มนี้ หัวรายงานจึงเขียน "ต้องแก้ 0" คู่กับ
      ข้อความสรุปที่เขียนว่า "กรุณาแก้ไข 2 จุด" ทั้งที่เจ้าหน้าที่ยังไม่ได้ยืนยันสักข้อ

    ข้อที่ตั้ง system_note=True ไม่เข้าสรุป "โดยปริยาย" เพราะเป็นปัญหาฝั่งเจ้าหน้าที่
    (เช่น ยังไม่ได้กรอกข้อมูลอนุมัติ หรือเลือกไฟล์ eThesis คนละคนกับเล่ม) นักศึกษาแก้
    เล่มยังไงข้อนี้ก็ไม่หาย แต่ถ้าเจ้าหน้าที่กด "ไม่ผ่าน" ต้องเข้าสรุปเหมือนข้อสีส้มอื่น
    — เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่า "สีส้มกับสีเหลืองถ้ากด ต้องให้เป็นสีแดง = แก้ไข"
    ของเดิมกันข้อนี้ออกทุกกรณี ปุ่ม ✗ บนการ์ดสองใบนี้จึงกดแล้วไม่มีอะไรเกิดขึ้น

    failed/passed เป็นชุดคีย์รูปแบบ "ZONE:index" เช่น {"ORANGE:0", "YELLOW:2"}
    staff เป็นชุด id ของ "ตัวเลือก" ใน STAFF_CHECKS ที่เจ้าหน้าที่กด (เช่น
    {"SIGNATURE_LAYOUT_WRONG"}) — เรื่องพวกนี้ระบบตรวจเองไม่ได้ จึงไม่มีใน
    issues_by_zone ตัวเลือกที่ placement เป็น closing ไม่ใช่จุดผิด จึงไม่เข้ารายการนี้

    false_alarms = การ์ดแดงที่เจ้าหน้าที่กด "ระบบตรวจผิด" (อัปเดต 1.33 — ดู without_false_alarms)
    """
    report = _staff_view(report, staff, false_alarms)
    failed = set(failed or ())
    passed = set(passed or ())
    items = [it for it in (report["issues_by_zone"].get("RED") or [])
             if not it.get("system_note")]
    # จุดที่เจ้าหน้าที่กด "ผิด" เองมาก่อนข้ออื่น เพราะเป็นคำตัดสินของคน ไม่ใช่ของระบบ
    # (ลำดับในข้อความสรุปยังจัดตามส่วนของเล่มอยู่ดี ตรงนี้แค่กันไม่ให้ตกท้ายกลุ่ม)
    items += staff_section_issues(report, staff)
    for index, issue in enumerate(report["issues_by_zone"].get("ORANGE") or []):
        if f"ORANGE:{index}" in failed:
            items.append(_as_failed(issue))
    for index, issue in enumerate(report["issues_by_zone"].get("YELLOW") or []):
        if f"YELLOW:{index}" in failed:
            items.append(_as_failed(issue))
    return items


def _as_failed(issue):
    """ข้อส้ม/เหลืองที่เจ้าหน้าที่กด "ไม่ผ่าน" — ข้อที่มีถ้อยคำเมื่อไม่ผ่าน (fail_text) ใช้ถ้อยคำนั้นแทนบรรทัดที่ควรเป็น

    อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): เดิมกดไม่ผ่านแล้วข้อความสรุปใช้ถ้อยคำตอนรอยืนยันทั้งหมด ข้อหน้าว่าง
    กับข้อสารบัญระบุเลขหน้าเป็นช่วงต้องบอกนักศึกษาว่าต้องทำอะไร ("ลบหน้าว่างที่แผ่นที่ … ออก")
    """
    text = issue.get("fail_text")
    if not text:
        return issue
    return {**issue, "expected": text, "fix": text, "notice": "", "diff_tail": "", "fix_steps": []}


def issues_pending(report, failed=None, passed=None):
    """สีส้มที่เจ้าหน้าที่ยังไม่ได้กด — กลุ่ม "รอยืนยัน" ของข้อความสรุป

    นับเท่ากับกล่อง "รอยืนยัน" บนหัวรายงาน กด ✗ แล้วย้ายไปกลุ่ม "กรุณาแก้ไข" กด ✓ แล้วหายไป
    กดซ้ำปุ่มเดิมเพื่อยกเลิกได้ ข้อจะกลับมาอยู่กลุ่มนี้ (สลับไปมาได้ตามที่เจ้าหน้าที่สั่ง)
    """
    failed, passed = set(failed or ()), set(passed or ())
    return [issue for index, issue in enumerate(report["issues_by_zone"].get("ORANGE") or [])
            if f"ORANGE:{index}" not in failed and f"ORANGE:{index}" not in passed
            and not issue.get("system_note")]


def _corrected_value(issue):
    """ค่าที่ควรเป็น (ข้อความในเครื่องหมายคำพูดท้าย expected/fix) ถ้ามี

    ใช้ทั้งจัดประโยคให้กระชับ และเป็นกุญแจรวมรายการซ้ำ — ตำแหน่งเดียวกันและค่าที่
    ต้องแก้เหมือนกัน ถือเป็น "จุดเดียว" (การครอสเช็ค 3 ทางอาจรายงานชื่อบทเดียวกัน
    ทั้งตอนเทียบสารบัญและเทียบประกาศ ซึ่งสำหรับนักศึกษาคือการแก้จุดเดียว)
    """
    # "เล่มผิดภาษา" ไม่มีค่าเดี่ยวให้พิมพ์แก้ในเล่ม สิ่งที่ต้องทำคือจัดทำเล่มใหม่ทั้งเล่ม
    # ถ้าดึงค่าท้ายประโยคไป สรุปจะเหลือแค่ 'ต้องแก้เป็น "ภาษาอังกฤษ"' ซึ่งกลืนถ้อยคำ
    # ที่เจ้าหน้าที่กำหนดไว้ทั้งประโยคหายไป — ปล่อยให้ตกไปใช้ประโยค expected เต็ม ๆ
    #
    # เลขหน้าหน้าลงนามพิมพ์ประโยคเต็ม 'ต้องเป็นเลขหน้า "ก"' ตามแบบที่เจ้าหน้าที่เลือก (ก.ย. 2569
    # "เอาตามข้อ 2 ก็พอ") — ถ้าดึงค่าไป จะเหลือ 'ต้องแก้เป็น "ก"' ซึ่งไม่บอกว่าเป็นเลขหน้า
    #
    # ประเภทเล่มผิดต้องแก้หลายหน้า ค่าท้ายประโยคคือข้อความบนหน้าปกอย่างเดียว ถ้าดึงไป
    # สรุปจะบอกแค่ให้แก้ปก แล้วหน้าลงนามกับบทคัดย่อที่เขียนผิดอยู่ด้วยหายไปจากข้อความ
    if issue.get("rule_id") in ("FORM.BOOK_LANGUAGE", "PAGE.SIGNATURE_LABEL", "FORM.DOC_TYPE"):
        return ""
    # เลขบทรวมข้อเดียว (อัปเดต 2.2) มีหลายค่า ('ต้องแก้เป็น "CHAPTER 1", "CHAPTER 3"') — ถ้าดึงค่าท้ายไป สรุปจะเหลือบทสุดท้ายบทเดียว
    if issue.get("rule_id") == "BODY.CHAPTER_NUMBER":
        return ""
    # บรรทัดเหนือชื่อเรื่องสะกดผิดสองบรรทัด (อัปเดต 2.7) 'ต้องแก้เป็น "Thesis" และ "entitled"' — ดึงค่าท้ายจะเหลือ "entitled" ตัวเดียว
    # ใช้ประโยคเต็ม (ค่าเดียวได้ประโยคเดียวกับที่ดึงค่า) · ข้อ "ไม่มีข้อความ…" ของกฎเดียวกันไม่มีค่าท้ายประโยคให้ดึงอยู่แล้ว
    if issue.get("rule_id") == "FRONT.SIGNATURE_TYPE_LINES":
        return ""
    # ไม่พบชื่อผู้เขียนท้ายกิตติกรรมประกาศ ไม่มีอะไรให้ "แก้เป็น" — ใช้ประโยคเต็มของข้อ (อัปเดต 1.8.3)
    if issue.get("rule_id") == "FRONT.ACK_AUTHOR" and (issue.get("found") or "").startswith("ไม่พบชื่อผู้เขียน"):
        return ""
    # บรรทัดที่เขียนถึงเจ้าหน้าที่ไม่ใช่ค่าที่ต้องแก้ ข้ามไปใช้ช่องถัดไป (ดู is_staff_only_line)
    raw = next((text for text in (summary_tidy(issue.get("expected")),
                                  summary_tidy(issue.get("fix")))
                if text and not is_staff_only_line(text)), "")
    raw = _SUMMARY_LEAD.sub("", raw)
    match = re.search(r'"([^"]+)"\s*$', raw)
    return match.group(1) if match else ""


def _nonbold_heading_text(nonbold, limit=3):
    """ข้อความ "หัวข้อหลักไม่เป็นตัวหนา" — ไม่ไล่ชื่อทุกหัวข้อเมื่อทั้งหน้าไม่หนา

    เล่มที่ไม่ได้ตั้งตัวหนาเลย จะได้รายชื่อยาว 14 หัวข้อต่อกันเป็นพืด แล้วตามด้วย
    ประโยคกฎที่พูดเรื่องเดียวกันอีกรอบ เจ้าหน้าที่อ่านแล้ววนไปวนมา ถ้าไม่หนาแค่
    ไม่กี่หัวข้อ การบอกชื่อยังช่วยให้หาเจอ จึงบอกครบเมื่อไม่เกิน limit หัวข้อ

    ใส่เครื่องหมายคำพูดรอบชื่อหัวข้อ = "ข้อความที่คัดมาจากเล่ม" ไม่ใช่คำของระบบ
    (รายงานอังกฤษจะได้ไม่แปลชื่อหัวข้อของเล่ม)
    """
    if len(nonbold) > limit:
        return f"หัวข้อหลักในสารบัญไม่เป็นตัวหนา {len(nonbold)} หัวข้อ"
    return "หัวข้อหลักไม่เป็นตัวหนา: " + ", ".join(f'"{t}"' for t in nonbold)


def _prose_found(found):
    """ข้อความ "ที่พบ" สำหรับข้อความสรุป — ตัดค่าที่ถูกต้องที่ถูกบอกซ้ำอยู่แล้วออก

    describe_diff ต่อท้ายว่า 'ต่างที่ "A" ต้องเป็น "B"' ซึ่ง "B" คือค่าเดียวกับที่
    บรรทัด "ต้องแก้เป็น" บอกอยู่แล้ว จึงตัดออกให้เหลือแค่จุดที่ผิด
    """
    found = summary_tidy(found)
    found = re.sub(r'\s*ต้องเป็น\s*"[^"]*"', '', found)
    return re.sub(r'\s{2,}', ' ', found).strip()


def _found_and_steps(issue):
    """ข้อความ "ที่พบ" สำหรับข้อความสรุป + วิธีแก้เป็นข้อ ๆ (ถ้าข้อนั้นเทียบข้อความแล้วชี้จุดต่างได้)

    ของเดิมถอดแค่ 'ต้องเป็น "..."' ออก เหลือ 'ต่างที่ "A"' ซึ่งบอกว่าต่างตรงไหนแต่ไม่บอกว่า
    ต้องแก้ยังไง นักศึกษาต้องเอาข้อความยาวสองก้อนมาเทียบกันเอง (เจ้าหน้าที่สั่ง 6 ต.ค. 2569
    ว่าควรบอกด้วย รวมถึงกรณีเว้นวรรค) จึงถอดท่อนจุดต่างทั้งท่อนออกจากบรรทัดที่พบ แล้วเขียนเป็น
    คำสั่งทีละบรรทัดแทน เช่น 'ให้ลบ "การ" ที่อยู่หลัง "เทคโนโลยี" ออก'

    ข้อที่ไม่ได้มาจากการเทียบข้อความ (ไม่มี diff_tail/fix_steps) ใช้ของเดิมทุกอย่าง
    """
    found = summary_tidy(issue.get("found"))
    tail = summary_tidy(issue.get("diff_tail"))
    steps = [summary_tidy(step) for step in (issue.get("fix_steps") or ())]
    if tail and steps and found.endswith(tail):
        return found[:-len(tail)].rstrip(), [step for step in steps if step]
    return _prose_found(issue.get("found")), []


def _prose_location(location):
    """ทำตำแหน่งให้เป็นสำนวนคน ไม่ให้มีสัญลักษณ์ตกค้าง (↔ → ใช้คำเชื่อมแทน)"""
    loc = summary_tidy(location)
    loc = loc.replace("↔", "เทียบกับ").replace("→", "ถึง")
    return re.sub(r"\s{2,}", " ", loc).strip()


SUMMARY_INDENT = "   "


# บรรทัดที่เขียนถึงเจ้าหน้าที่ ไม่ใช่ถึงนักศึกษา — อยู่บนการ์ดในรายงานได้ แต่ห้ามติดไปกับข้อความ
# สรุปที่ส่งนักศึกษา เจ้าหน้าที่สั่ง (ก.ย. 2569): "ไม่ต้องเอาข้อความที่เขียนถึงเจ้าหน้าที่ไปแจ้ง
# นักศึกษา" รู้จักจากเนื้อความ ไม่ใช่รายการประโยค กฎใหม่ที่เขียนแบบเดียวกันจึงถูกกันด้วย
#   เอ่ยถึงเจ้าหน้าที่          "เจ้าหน้าที่ตรวจสอบว่าเป็นหน้าภาพ/หน้าว่าง ..."
#                             "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้"
#   บอกว่าเป็นข้อสังเกต/ผ่านได้   "หน้าลักษณะนี้ ... เป็นข้อสังเกตและผ่านได้" — ขัดกับการถูกสั่งให้แก้
#   สั่งให้ตรวจเอง              "ตรวจว่าเป็นหน้าภาพหรือหน้าว่าง..." / "ตรวจด้วยตา"
# ต้องกันทั้งช่อง "ควรเป็น" และช่อง "ต้องแก้" ที่เป็นตัวสำรอง ไม่งั้นตัดช่องแรกแล้วช่องหลังหลุดมาแทน
_STAFF_ONLY_WORDS = ("เจ้าหน้าที่", "ข้อสังเกต", "ผ่านได้")
_STAFF_ONLY_LEADS = ("ตรวจว่า", "ตรวจด้วยตา")


def is_staff_only_line(text):
    """บรรทัดนี้เขียนถึงเจ้าหน้าที่ (ไม่ใช่นักศึกษา) ไหม — ดู _STAFF_ONLY_WORDS"""
    text = (text or "").strip()
    return any(word in text for word in _STAFF_ONLY_WORDS) or text.startswith(_STAFF_ONLY_LEADS)


_PLAIN_EDIT = re.compile(r'แก้ "[^"]*" เป็น "[^"]*"')


def _joined_fix(steps):
    """วิธีแก้ทีละคำสั่งรวมเป็นท่อนเดียว: ['ให้แก้ "A" เป็น "B"', 'ให้แก้ "C" เป็น "D"']
    -> 'ต้องแก้ "A" เป็น "B" และ "C" เป็น "D"' (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)

    คำสั่ง "แก้ ... เป็น ..." ที่ต่อกันไม่พูดคำว่า "แก้" ซ้ำ · คำสั่งชนิดอื่น (เติม ลบ) คงคำกริยาไว้
    """
    clauses = []
    for step in steps:
        clause = step[len("ให้"):] if step.startswith("ให้") else step
        if clauses and _PLAIN_EDIT.fullmatch(clause) and _PLAIN_EDIT.fullmatch(clauses[-1][1]):
            clauses.append((f' และ {clause[len("แก้ "):]}', clause))
        else:
            clauses.append((f' และ{clause}' if clauses else clause, clause))
    return "ต้อง" + "".join(text for text, _clause in clauses)


# ถ้อยคำเจ้าของตรงตัว (3 พ.ย. 2569) — ครั้งเดียวทั้งข้อความสรุป ต่อจาก "ชื่อเรื่องที่ถูกต้อง" ของข้อชื่อเรื่องข้อแรกที่ชื่อในเล่มมีอยู่แต่ไม่ตรง
# (ไม่ใช่ข้อ "ไม่พบชื่อเรื่อง...") นักศึกษาอาจตั้งใจใช้ชื่อตามเล่ม ซึ่งแก้ได้ที่ระบบ e-Thesis แทนการแก้เล่ม
TITLE_EDIT_TOPIC_LINE = ('หากประสงค์ใช้ชื่อหัวข้อตามในรูปเล่ม ให้ดำเนินการอัปเดตชื่อหัวข้อปัจจุบันในระบบให้ถูกต้อง '
                         'โดยการกด "edit topic" ในระบบ e-Thesis submission')


TITLE_DIFFERS_LINE = "ชื่อเรื่องไม่ตรงกันกับในระบบ"
# 1.8.10 บอกเฉพาะผิดจุดเดียว · เล่มที่ 5 ผิด 2 จุดเลยไม่บอก เจ้าของถาม "ควรบอกไหม" หัวหน้าทีมแนะนำไม่เกิน 2 จุด
# เจ้าของตอบ "ตามที่แนะนำ" (11 พ.ย. 2569) · อัปเดต 2.1 (เจ้าของเลือก "ใช้แบบใหม่" 18 ธ.ค. 2569) ไล่ได้ถึง 3 จุด บรรทัดละจุด
TITLE_FIX_POINTS_MAX = 3
# ผิดเกิน 3 จุด ชี้จุดไม่ได้ หรือจุดแก้คลุมเกือบทั้งชื่อ (อัปเดต 2.1) — ข้อความสรุปใช้บรรทัดนี้แทนจุดแก้ · การ์ดต่อท้ายคำสั้น
# อัปเดต 2.4 (เจ้าของสั่ง): ตัด "ต่างกันหลายจุด" ออกจากบรรทัดในข้อความสรุป — การ์ดยังต่อท้าย "ต่างกันหลายจุด" (TITLE_MANY_POINTS_CARD)
TITLE_MANY_POINTS_LINE = "กรุณาแก้ทั้งชื่อเรื่องให้ตรงกับด้านล่าง"
TITLE_MANY_POINTS_CARD = "ต่างกันหลายจุด"
# จุดแก้ที่ยกข้อความยาวตั้งแต่สัดส่วนนี้ของชื่อเรื่อง = แก้ทั้งเรื่อง ไม่ใช่ "จุด" (เดิมได้ 'ต้องแก้ "<ทั้งชื่อ>" เป็น "<ทั้งชื่อ>"')
_TITLE_WHOLE_FIX = 0.6
_QUOTED = re.compile(r'"([^"]*)"')


def _diff_part_count(text):
    """จำนวนท่อนจุดต่างบนการ์ด ("ต่างที่ … และ มี … เกินมา") — นับ " และ " ที่อยู่นอกเครื่องหมายคำพูด (ชื่อเรื่องมีคำว่า "และ" ได้)"""
    if not text:
        return 0
    outside = _QUOTED.sub('""', text)
    return outside.count(" และ ") + 1


def title_fix_points(diff_tail, steps, printed, expected):
    """ข้อชื่อเรื่องที่ไม่ตรง ไล่จุดแก้ทีละจุดได้ไหม (อัปเดต 2.1 เจ้าของเลือก "ใช้แบบใหม่" 18 ธ.ค. 2569 ทั้งชื่อไทยและอังกฤษ)

    ได้เมื่อ: มีจุดแก้ 1 ถึง TITLE_FIX_POINTS_MAX จุด · ท่อนจุดต่างบนการ์ดไม่เกินเท่านั้น · ไม่มีจุดไหนยกข้อความยาวจนเกือบทั้งชื่อ
    การ์ด (title_mismatch_detail) กับข้อความสรุป (_title_summary_lines) ใช้การตัดสินเดียวกันนี้ — ไม่ได้ = "ต่างกันหลายจุด"
    """
    steps = [step for step in (steps or ()) if step]
    if not 0 < len(steps) <= TITLE_FIX_POINTS_MAX or _diff_part_count(diff_tail) > TITLE_FIX_POINTS_MAX:
        return False
    whole = _TITLE_WHOLE_FIX * max(len(printed or ""), len(expected or ""), 1)
    return not any(len(quoted) >= whole for step in steps for quoted in _QUOTED.findall(step))


_PRINTED_TITLE = re.compile(r'ไม่ตรงกับข้อมูลในระบบ: "(.*)"$', re.S)


def _title_printed(issue):
    """ชื่อเรื่องตามที่พิมพ์ในเล่มของข้อชื่อเรื่องไม่ตรง — ยกจากบรรทัด "ที่พบ" ของการ์ด ("" = ยกไม่ได้ เช่นเจ้าหน้าที่แก้ถ้อยคำ)"""
    found = summary_tidy(issue.get("found"))
    for tail in (summary_tidy(issue.get("diff_tail")), TITLE_MANY_POINTS_CARD):
        if tail and found.endswith(" " + tail):
            found = found[:-len(tail) - 1]
            break
    match = _PRINTED_TITLE.search(found)
    return match.group(1) if match else ""


def _title_summary_lines(issue, steps, value):
    """ข้อชื่อเรื่องในข้อความสรุป = สองบรรทัด (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)

        ชื่อเรื่องไม่ตรงกับข้อมูลในระบบ ต้องแก้ "ด้วย" เป็น "โดยใช้"
        ชื่อเรื่องที่ถูกต้อง: "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุ"

    (ตัวอย่างเดิม 27 ต.ค. 2569 'ต้องแก้ "สมองด้วยเกมกระดาน" เป็น "สมองโดยใช้เกมกระดาน"' — อัปเดต 2.0 ใช้ขอบคำจากตัวตัดคำ
    เจ้าของ "รับแบบใหม่" 17 ธ.ค. 2569 · ไม่มีตัวตัดคำยังได้แบบเดิม)

    ไม่ยกชื่อเรื่องเต็มที่ผิด (นักศึกษามีอยู่ในเล่มแล้ว) · ชี้จุดไม่ได้ (ต่างกันมาก) = บรรทัดแรกเหลือแค่ประโยคนำ
    """
    # ชื่อในเล่มมีอยู่แต่ไม่ตรง (เจ้าของ 6 พ.ย. 2569 "แจ้งว่า ชื่อเรื่องไม่ตรงกันกับในระบบ / แจ้งชื่อที่ถูก / ต้องแก้ไข")
    # 6 พ.ย. เลือก "ตัดจุดต่างออก" แล้วนักศึกษาไม่รู้ว่าผิดตรงไหน — เจ้าของ 11 พ.ย. 2569 ให้ใส่จุดที่ต้องแก้กลับมาต่อท้ายบรรทัดแรก
    #   ชื่อเรื่องไม่ตรงกันกับในระบบ ต้องแก้ "ด้วย" เป็น "โดยใช้"
    #   ต้องแก้ไขเป็น: "<ชื่อเรื่องเต็ม>"
    # บอกเมื่อผิดไม่เกิน TITLE_FIX_POINTS_MAX จุด — ผิดมากกว่านั้น (เจ้าของ 11 พ.ย. 2569 "ก็ไม่ต้องบอก ใช้แบบเดิม") หรือชี้จุดไม่ได้
    # (ต่างกันมาก) = บรรทัดแรกเหลือแค่ประโยคนำ · ข้อ "ไม่พบชื่อเรื่อง..." คงแบบเดิม
    # อัปเดต 2.1 (เจ้าของเลือก "ใช้แบบใหม่" 18 ธ.ค. 2569 — การ์ดอ่านง่ายกว่าเพราะยกชื่อที่พิมพ์ในเล่มมาให้ดู):
    #   ชื่อเรื่องไม่ตรงกันกับในระบบ ในเล่มเขียนว่า: "<ชื่อตามที่พิมพ์ในเล่ม>"
    #   - ต้องแก้ "EFFECT" เป็น "EFFECTS"          (บรรทัดละจุด ไม่เกิน TITLE_FIX_POINTS_MAX จุด)
    #   ต้องแก้ไขเป็น: "<ชื่อตามข้อมูลอนุมัติ>"
    # ไล่จุดไม่ได้ (title_fix_points) = บรรทัด TITLE_MANY_POINTS_LINE แทนจุดแก้ · ต้นบรรทัดแรกคงเดิม (แดชบอร์ดแยกหมวดตามถ้อยคำนี้)
    if issue.get("title_differs"):
        printed = _title_printed(issue)
        lines = [f'{TITLE_DIFFERS_LINE} ในเล่มเขียนว่า: "{printed}"' if printed else TITLE_DIFFERS_LINE]
        if title_fix_points(issue.get("diff_tail"), steps, printed, value):
            lines += [f"- {_joined_fix([step])}" for step in steps if step]
        else:
            lines.append(TITLE_MANY_POINTS_LINE)
        return lines + [f'ต้องแก้ไขเป็น: "{value}"']
    lead = issue["title_lead"]
    return [f"{lead} {_joined_fix(steps)}" if steps else lead,
            f'ชื่อเรื่องที่ถูกต้อง: "{value}"']


def _summary_sentence(issue, skip_location=False):
    """หนึ่งจุด = สามบรรทัด ตามที่เจ้าหน้าที่สั่ง: อยู่หน้าไหน / อะไรผิด / ต้องแก้เป็นอะไร

        3. สารบัญ (หน้า ฉ) บทที่ 3
           ชื่อบทในเล่มเขียนว่า "ระเบียบวิธีวิจัย"
           ต้องแก้เป็น "วิธีการดำเนินการวิจัย"

    ที่ต้องแยกบรรทัด ไม่ใช่แค่ความสวยงาม — ตัวแปลอังกฤษเทียบ "ทั้งข้อความ" กับกฎ
    ก่อนเสมอ ถ้ายัดสามท่อนไว้ในบรรทัดเดียว จะไม่มีกฎไหนตรงทั้งประโยค แล้วตกไปใช้
    การแทนที่แบบเศษคำซึ่งให้ผลเพี้ยน (เคยได้ "page after page 93 Change to:Page 94")
    พอแยกบรรทัด แต่ละบรรทัดกลายเป็นข้อความเดี่ยวที่มีกฎเต็มประโยครองรับอยู่แล้ว

    อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): ใต้ตำแหน่งเหลือสองบรรทัด "พบอะไร" + "ต้องแก้เป็นอะไร"
      - ชื่อเรื่อง = จุดที่ต้องแก้ + ชื่อเรื่องที่ถูกต้อง (_title_summary_lines)
      - ข้ออื่นที่มีค่าที่ถูกต้อง ('ต้องแก้เป็น "..."') ไม่มีคำสั่งแก้ทีละจุด ("ให้แก้ ... เป็น ...") แล้ว
        ข้อที่ไม่มีค่าให้ ยังคงคำสั่งแก้ไว้ ให้มีบรรทัดบอกวิธีแก้เสมอ
      - บรรทัดขั้นตอนเพิ่ม (notice) ยังต่อท้ายเหมือนเดิม · การ์ดบนหน้าผลตรวจแสดงครบเหมือนเดิม
    """
    # ถ้อยคำที่เจ้าหน้าที่กำหนดมาทั้งย่อหน้า (จุดที่กดเพิ่มเอง) พิมพ์ตรงตัวทุกคำ
    # ห้ามประกอบใหม่หรือย่อ และย่อหน้าบรรทัดต่อ ๆ ไปให้ตรงกับข้ออื่นในสรุป
    dictated = issue.get("summary_text")
    if dictated:
        # บรรทัดว่างที่เจ้าหน้าที่ใส่ไว้กลางถ้อยคำ (เช่นก่อนลิงก์คู่มือ 19 ต.ค. 2569) คงไว้หนึ่งบรรทัด
        # โดยไม่มีช่องว่างค้าง · บรรทัดว่างหัว/ท้ายและที่ซ้อนกันตัดทิ้ง
        out = []
        for line in dictated.strip().split("\n"):
            line = line.strip()
            if line or (out and out[-1]):
                out.append(line)
        return "\n".join(line and (SUMMARY_INDENT + line if i else line)
                         for i, line in enumerate(out))
    if issue.get("rule_id") == "FORMAT.FRONT_BOLD":
        # ตัวหนาส่วนนำ (อัปเดต 1.22.1 เจ้าของ 3 ธ.ค. 2569 เลือกแบบข้อย่อย): ตำแหน่งกับ "ใช้ตัวหนาไม่ตรงตาม template"
        # บรรทัดเดียวกัน (หน้าปกก็พิมพ์ตำแหน่งแม้ซ้ำกับหัวกลุ่ม) แล้วข้อย่อย "- …: เปลี่ยนเป็น…" ทีละบรรทัด
        subs = [line.strip() for line in (issue.get("expected") or "").split("\n") if line.strip()]
        head = f'{_prose_location(issue.get("location"))} {issue.get("found")}'
        return f"\n{SUMMARY_INDENT}".join([head] + subs)
    lines = [] if skip_location else [_prose_location(issue.get("location"))]
    found, steps = _found_and_steps(issue)
    value = _corrected_value(issue)
    if issue.get("title_lead") and value:
        lines += _title_summary_lines(issue, steps, value)
    elif value:
        # มีค่าที่ถูกต้องเต็ม ๆ แล้ว คำสั่งแก้ทีละจุดเป็นบรรทัดที่สาม ไม่ต้องมี (อัปเดต 1.7)
        lines += [found, f'ต้องแก้เป็น "{value}"']
    else:
        # วิธีแก้ทีละคำสั่ง (ให้ลบ ... ออก) ต่อจากบรรทัดที่พบ — แต่ละคำสั่งเป็นบรรทัดเดี่ยว ตัวแปลอังกฤษจึงมี
        # กฎเต็มประโยครองรับ (ดูหัวข้อของฟังก์ชันนี้ว่าทำไมต้องแยกบรรทัด)
        # ลำดับส่วนท้ายที่ผิดทั้งสารบัญและเนื้อหา (อัปเดต 2.2) — ลำดับของแต่ละที่คนละบรรทัด (การ์ดคั่นด้วย " · ")
        if issue.get("rule_id") == "END.STRUCTURE" and found.startswith("ลำดับที่พบในสารบัญ: ") and " · " in found:
            lines += found.split(" · ") + steps
        else:
            lines += [found] + steps
        # ไม่มีค่าเดี่ยวให้ดึง (เช่น มี 2 ตัวเลือก "ก/i") — ใช้ประโยค expected/fix เต็ม ๆ
        # ซึ่งเขียนไว้ในรูป "ต้องเป็น ..." อยู่แล้ว จึงไม่ต้องเติมคำนำอะไรอีก
        directive = next(
            (text for text in (summary_tidy(issue.get("expected")),
                               summary_tidy(issue.get("fix")))
             if text and not is_staff_only_line(text)), "")
        if directive:
            lines.append(directive)
        # หน้าแรกของบทไม่มีเลขหน้า (อัปเดต 2.11.1 เจ้าของอนุมัติ 1 ม.ค. 2570) — วิธีแก้บรรทัดละบท "บทที่ N หน้า M" ต้องถึงนักศึกษาครบ
        if issue.get("rule_id") == "PAGE.NUMBERING" and issue.get("expected") == CHAPTER_PAGE_NUMBER_EXPECTED:
            lines += [line.strip() for line in (issue.get("fix") or "").split("\n") if line.strip()]
    # ขั้นตอนที่นักศึกษาต้องไปทำต่อนอกเล่ม (เช่นยื่นขออนุมัติโครงบทที่ต่างจากประกาศ)
    # ต้องติดไปกับข้อนั้นเสมอ ไม่ใช่อยู่แต่บนการ์ดที่เจ้าหน้าที่เห็นคนเดียว
    #
    # **ไม่กรองด้วย is_staff_only_line** ถึงจะมีคำว่า "เจ้าหน้าที่" อยู่ในบรรทัดก็ตาม —
    # ตัวกรองนั้นมีไว้คัด "บรรทัดที่สั่งงานเจ้าหน้าที่" (เช่น "ตรวจด้วยตา") ออกจากข้อความ
    # ที่ส่งนักศึกษา ส่วนบรรทัดนี้เขียนถึงนักศึกษาโดยตรงและสั่งให้ไปติดต่อเจ้าหน้าที่
    # หลักสูตร (ถ้อยคำของเจ้าหน้าที่เอง ก.ย. 2569) ถ้าเอาตัวกรองมาครอบ ถ้อยคำทั้งย่อหน้า
    # จะหายไปจากข้อความที่ส่งนักศึกษาโดยไม่มีอะไรฟ้อง
    # ย่อหน้าขอคงโครงบทขึ้นครั้งเดียวท้ายรายการแทน (plain_summary · เจ้าของ 17 พ.ย. 2569 "แจ้งแค่ครั้งเดียวไม่ต้องซ้ำซ้อน")
    # การ์ดบนหน้ารายงานยังแสดง notice นี้ใต้ข้อจำนวนบทเหมือนเดิม
    notice = issue.get("notice") or ""
    if notice == CHAPTER_COUNT_NOTICE:
        notice = ""
    lines += [line.strip() for line in notice.split("\n") if line.strip()]
    kept = [line for line in lines if line]
    return f"\n{SUMMARY_INDENT}".join(kept)


def _dedupe_issues(items):
    """รวมรายการที่เป็นจุดเดียวกัน (ตำแหน่ง + ค่าที่ต้องแก้ ตรงกัน) ให้เหลือรายการเดียว

    เก็บรายการแรกที่พบ ยกเว้นถ้ารายการหลังอ้าง "ประกาศ" (แหล่งอำนาจสูงสุด) ให้ใช้แทน
    """
    kept = {}
    order = []
    for issue in items:
        # จุดที่เจ้าหน้าที่กดเพิ่มไม่มีทั้ง "ค่าที่ต้องแก้" และ "สิ่งที่พบ" ถ้าไม่ใช้ถ้อยคำ
        # เป็นกุญแจ ทุกจุดที่อยู่หน้าเดียวกันจะกลายเป็นกุญแจ ("หน้าลงนาม", "") เหมือนกัน
        # แล้วถูกยุบเหลือจุดเดียว
        value = (issue.get("summary_text") or _corrected_value(issue)
                 or _prose_found(issue.get("found")))
        key = (summary_tidy(issue.get("location")), value)
        if key not in kept:
            kept[key] = issue
            order.append(key)
        elif "ประกาศ" in (issue.get("expected") or "") \
                and "ประกาศ" not in (kept[key].get("expected") or ""):
            kept[key] = issue
    return [kept[key] for key in order]


def zone_counts(report, failed=None, passed=None, staff=None, false_alarms=None):
    """ตัวเลขสามกล่องบนหัวรายงาน หลังรวมผลพิจารณาของเจ้าหน้าที่แล้ว

    เจ้าหน้าที่แจ้ง (ก.ย. 2569) ว่ากด "ไม่ผ่าน" ที่ข้อสีส้ม/เหลือง แล้วตัวเลขต้องขยับ
    เพราะการกดไม่ผ่านคือตัดสินว่าข้อนั้น "เป็นจุดที่นักศึกษาต้องแก้" เหมือนสีแดง
    ของเดิมตัวเลขค้างที่ "สิ่งที่ระบบตรวจพบ" ไม่ว่าจะกดอะไร หัวรายงานจึงเขียน
    ต้องแก้ 0 ทั้งที่ข้อความสรุปข้างล่างเขียนว่า "กรุณาแก้ไขทั้งหมด 4 จุด"

    กติกาเดียวกับ issues_to_fix ทุกประการ ตัวเลขกล่องแรกจึงเท่ากับจำนวนจุดใน
    ข้อความสรุปเสมอ ห้ามคิดคนละทาง ไม่งั้นเจ้าหน้าที่เห็นสองตัวเลขที่ขัดกันเอง
        กด "ไม่ผ่าน"   ย้ายไปนับกับสีแดง
        กด "ผ่าน"      หายไปจากทุกกล่อง (เจ้าหน้าที่รับได้แล้ว)
        ยังไม่กด       อยู่กล่องเดิม

    ข้อ system_note ใช้กติกาเดียวกับข้อสีส้มอื่นทุกประการ — กด "ไม่ผ่าน" แล้วเป็น
    "ต้องแก้" และเข้าข้อความสรุปด้วย (เจ้าหน้าที่สั่ง ก.ย. 2569) ต่างกันแค่ตอนยังไม่กด
    ข้อนี้ไม่อยู่ในข้อความสรุป (ดู issues_to_fix)

    การ์ดแดงที่กด "ระบบตรวจผิด" (false_alarms) ไม่นับ (อัปเดต 1.33)
    """
    report = _staff_view(report, staff, false_alarms)
    failed, passed = set(failed or ()), set(passed or ())
    zones = report.get("issues_by_zone") or {}
    # จุดที่เจ้าหน้าที่กดเพิ่มเองเป็นคำตัดสินว่าเล่มผิด นับรวมกับสีแดงเหมือนใน
    # issues_to_fix (ตัวเลือก placement=closing เป็นข้อความปิดท้าย ไม่ใช่จุดผิด)
    red = len(zones.get("RED") or []) + len(staff_section_issues(report, staff))
    pending = notice = 0
    for index, issue in enumerate(zones.get("ORANGE") or []):
        key = f"ORANGE:{index}"
        if key in failed:
            red += 1
        elif key not in passed:
            pending += 1
    for index, issue in enumerate(zones.get("YELLOW") or []):
        key = f"YELLOW:{index}"
        if key in failed:
            red += 1
        elif key not in passed:
            notice += 1
    return {"RED": red, "ORANGE": pending, "YELLOW": notice}


def summary_verdict(report, failed=None, passed=None, staff=None, false_alarms=None):
    """ผลตรวจที่ใช้จริงในข้อความสรุป หลังรวมคำตัดสินของเจ้าหน้าที่แล้ว

    ผลตรวจของระบบเป็น "ผ่าน" ได้ทั้งที่มีจุดต้องแก้ เมื่อจุดนั้นมาจากคำตัดสินของ
    เจ้าหน้าที่ (กดไม่ผ่านข้อสังเกต หรือกดเพิ่มจุดที่ระบบตรวจเองไม่ได้) ข้อความที่
    ส่งให้นักศึกษาจะขัดกันเองทันที — "ผลการตรวจ: ผ่าน" แล้วตามด้วย "กรุณาแก้ไข 1 จุด"

    และของเดิมค้างที่ "รอยืนยัน" ตลอดไป เพราะปรับเฉพาะขา ผ่าน -> ไม่ผ่าน เท่านั้น
    เล่มที่ระบบว่ารอยืนยัน แล้วเจ้าหน้าที่กดไม่ผ่านครบทุกข้อ ยังได้ข้อความสรุปว่า
    "ผลการตรวจ: รอยืนยัน" ส่งไปถึงนักศึกษา ทั้งที่ตัดสินไปแล้วว่าไม่ผ่าน และเล่มที่
    กดผ่านครบทุกข้อก็ไม่เคยขึ้นเป็น "ผ่าน" — คิดจากตัวเลขสามกล่องหลังคำตัดสินแทน
    ซึ่งเป็นกติกาเดียวกับ Report.verdict() เมื่อยังไม่มีใครกดอะไร

    หน้ารายงานเรียกฟังก์ชันนี้ผ่าน /summary ด้วย เพื่อรู้ว่าควรโชว์หัวข้อค่าปรับอันไหน

    การ์ดแดงที่กด "ระบบตรวจผิด" ไม่นับ — แดงหายหมด = คิดผลตรวจใหม่ (ดู without_false_alarms · อัปเดต 1.33)
    """
    report = _staff_view(report, staff, false_alarms)
    verdict = report.get("verdict", "")
    counts = zone_counts(report, failed, passed, staff)
    if counts["RED"]:
        return "ไม่ผ่าน"
    # เล่มที่ระบบว่า "รอยืนยัน" ค้างอยู่อย่างนั้นตลอดไปในของเดิม เพราะปรับเฉพาะขา
    # ผ่าน -> ไม่ผ่าน เท่านั้น เจ้าหน้าที่กดครบทุกข้อแล้วนักศึกษายังได้ข้อความว่า
    # "ผลการตรวจ: รอยืนยัน" ทั้งที่ตัดสินไปแล้ว — ขึ้นเป็น "ผ่าน" เมื่อข้อรอยืนยัน
    # ถูกตัดสินครบทุกข้อและไม่มีข้อไหนกลายเป็นจุดต้องแก้
    #
    # ต้องเห็นว่า "เคยมีข้อรอยืนยันแล้วหมดไป" ไม่ใช่แค่ "ตอนนี้ไม่มี" เพราะผลตรวจ
    # ของระบบเป็นตัวตั้งเสมอ ผู้เรียกที่ส่ง report มาโดยไม่มีรายการในโซน (เช่นเทสต์
    # หรือทางออกก่อนกำหนดของ run_check) ต้องได้ผลตรวจเดิมกลับไปไม่ถูกยกระดับเอง
    if verdict == "รอยืนยัน" and not counts["ORANGE"]:
        pending_found = len((report.get("issues_by_zone") or {}).get("ORANGE") or [])
        if pending_found:
            return "ผ่าน"
    return verdict


def _summary_block(lines, items, number):
    """เติมรายการหนึ่งกลุ่มลงข้อความสรุป จัดตามส่วนของเล่ม คืนเลขข้อล่าสุด"""
    grouped = {}
    for issue in items:
        grouped.setdefault(summary_section(issue), []).append(issue)
    for section in SUMMARY_SECTION_ORDER:
        section_items = grouped.get(section)
        if not section_items:
            continue
        lines.append(f"\n{section}")
        for issue in section_items:
            number += 1
            # ตำแหน่งที่เป็นชื่อส่วนเปล่า ๆ (เช่น "ส่วนนำ") ซ้ำกับหัวข้อกลุ่มบรรทัดบน
            # จึงไม่ต้องพิมพ์อีก ให้ขึ้นต้นด้วยสิ่งที่พบเลย
            skip_loc = _prose_location(issue.get("location")) == section
            lines.append(f"{number}. {_summary_sentence(issue, skip_location=skip_loc)}")
    return number


# อัปเดต 1.6 (เจ้าของยืนยัน 22 ต.ค. 2569): ปุ่ม "แนบข้อกำหนดรูปเล่มอิเล็กทรอนิกส์" บนหน้าผลตรวจ
# กดแล้วย่อหน้านี้เข้าข้อความสรุปหลังจุดที่ต้องแก้ทั้งหมด เหนือถ้อยคำปิดท้าย (เรื่องค่าปรับ) ลิงก์อยู่บรรทัดของตัวเอง
# ไม่ใช่จุดที่ต้องแก้ จึงไม่นับ ไม่เปลี่ยนผลตรวจ และไม่ลงช่องรายละเอียดในชีท (ไปพร้อมถ้อยคำปิดท้าย)
# หน้าผลตรวจแปลอังกฤษทั้งก้อน (ลิงก์ฉบับอังกฤษคนละลิงก์) จึงต้องมีคู่ภาษาอังกฤษที่นี่ด้วย
REQUIREMENTS_TEXT = ("ศึกษาข้อกำหนดรูปเล่มอิเล็กทรอนิกส์ และดาวน์โหลด template ตัวอย่างเพื่อใช้ประกอบการแก้ไขได้ที่\n"
                     "https://grad-as.my.canva.site/electronic-file-requirements-th\n"
                     # บรรทัดท้าย: เจ้าหน้าที่เติมมือในเล่มจริง เจ้าของสั่งให้เติมให้เลย (อัปเดต 1.8.3 30 ต.ค. 2569)
                     "* กรุณาจัดรูปเล่มโดยใช้ template นี้เท่านั้น *")
REQUIREMENTS_TEXT_EN = ("The electronic file requirements and template are available at\n"
                        "https://grad-as.my.canva.site/electronic-file-requirements-en\n"
                        "* Please format your file using this template only. *")


def plain_summary(report, failed=None, passed=None, staff=None,
                  with_verdict=True, with_closing=True, requirements=False, false_alarms=None):
    """สรุปจุดที่ต้องแก้เป็นข้อความล้วน จัดกลุ่มตามส่วนของเล่ม (ไว้คัดลอก/ให้ AI เรียบเรียง)

    เขียนเป็นประโยคภาษาคน ใช้คำเชื่อม ไม่ใช้เครื่องหมาย - หรือ → และไล่เลขทุกจุด
    แยกสองกลุ่มตามหัวรายงาน (เจ้าหน้าที่สั่ง ก.ย. 2569):
      "กรุณาแก้ไขทั้งหมด N จุด"  = ข้อแดง + ข้อที่กดไม่ผ่าน   (เท่ากับกล่อง "ต้องแก้")
      "รอยืนยัน M จุด"           = ข้อส้มที่ยังไม่ได้กด         (เท่ากับกล่อง "รอยืนยัน")
    เลขข้อไล่ต่อกันข้ามสองกลุ่ม นักศึกษาอ้าง "ข้อ 3" ได้โดยไม่ซ้ำกัน

    เล่มที่มีจุดต้องแก้ขึ้นต้นด้วย "กรุณาแก้ไขทั้งหมด N จุด" เลย ไม่มีหัวเรื่อง
    "ผลการตรวจ: ไม่ผ่าน" (เจ้าหน้าที่สั่ง 7 ต.ค. 2569) เล่มที่ผ่านหรือรอยืนยันยังขึ้นต้น
    ด้วยบรรทัดผลตรวจเหมือนเดิม

    with_verdict / with_closing ปิดหัวเรื่อง "ผลการตรวจ: ..." และถ้อยคำปิดท้าย
    (ค่าปรับ วิธีส่งกลับ ช่องทางติดต่อ) ไว้สำหรับช่องรายละเอียดในชีท ซึ่งต้องการ
    เฉพาะ "จุดที่ต้องแก้" — ดู sheet_row()

    requirements = ปุ่มแนบข้อกำหนดรูปเล่มอิเล็กทรอนิกส์ (REQUIREMENTS_TEXT) ไปพร้อมถ้อยคำปิดท้าย
    false_alarms = การ์ดแดงที่กด "ระบบตรวจผิด" — ไม่อยู่ในข้อความ ไม่นับ (อัปเดต 1.33)
    """
    report = _staff_view(report, staff, false_alarms)
    items = _dedupe_issues(issues_to_fix(report, failed, passed, staff))
    pending = _dedupe_issues(issues_pending(report, failed, passed))
    verdict = summary_verdict(report, failed, passed, staff)
    # ข้อความปิดท้าย (เช่น เรื่องค่าปรับและช่องทางติดต่อ) ไม่ใช่จุดที่ต้องแก้ จึงไม่ถูกนับ
    # และต้องตามไปด้วยเสมอ แม้เล่มจะไม่มีจุดต้องแก้เลย
    # ต้องอ่านค่า verdict ที่ปรับแล้วข้างบน ไม่ใช่ค่าดิบจาก report — เล่มที่ระบบว่าผ่าน
    # แต่เจ้าหน้าที่กดเพิ่มจุด ยังต้องได้ถ้อยคำ "แก้แล้วส่งกลับ" ไม่ใช่ "เสร็จสิ้นแล้ว"
    picked = staff_choices(staff, "closing", verdict)
    closing = [staff_text_for_book(choice["text"], report_label_style(report))
               for _check, choice in picked]
    # ถ้อยคำชุด "ผ่าน" ขึ้นต้นด้วย "การส่ง E-thesis ... เสร็จสิ้นแล้ว" อยู่แล้ว
    finished = any(check.get("applies_to") == "pass" for check, _choice in picked)
    # เจ้าหน้าที่สั่ง (7 ต.ค. 2569) กรณีไม่ผ่าน "ตัดคำว่า ผลการตรวจ ไม่ผ่าน ออก ให้ขึ้นว่า
    # กรุณาแก้ไข.... ไปเลย" — มีจุดต้องแก้เมื่อไหร่ summary_verdict เป็น "ไม่ผ่าน" เสมอ
    # บรรทัด "กรุณาแก้ไขทั้งหมด N จุด" จึงบอกผลตรวจไปในตัว หน้ารายงานก็อ่านผลตรวจจาก
    # บรรทัดนี้แทน (REPORT_VERDICT ใน report.html)
    lines = [f"ผลการตรวจ: {verdict}"] if with_verdict and not items else []
    if not items and not pending:
        # "ผลการตรวจ: ผ่าน" ตามด้วย "ไม่พบจุดที่ต้องแก้ไข" อ่านรวมกันว่า "จบแล้ว
        # ไม่ต้องทำอะไร" นักศึกษาหยุดอ่านตรงนั้น แล้วพลาดกำหนดส่งหน้าลงนามภายใน
        # 30 วันที่อยู่ข้างล่าง (เจ้าหน้าที่รายงานพฤติกรรมนี้ ก.ย. 2569) เล่มที่มี
        # ถ้อยคำชุด "ผ่าน" ต่อท้ายอยู่แล้วจึงไม่ต้องพิมพ์บรรทัดนี้ซ้ำ
        if not finished:
            lines.append("\nไม่พบจุดที่ต้องแก้ไข")
    number = 0
    if items:
        lines.append(f"\nกรุณาแก้ไขทั้งหมด {len(items)} จุด ดังต่อไปนี้")
        number = _summary_block(lines, items, number)
    if pending:
        lines.append(f"\nรอยืนยัน {len(pending)} จุด ดังต่อไปนี้")
        number = _summary_block(lines, pending, number)
    # เจ้าของ 6 พ.ย. 2569: "แจ้ง edit topic ให้แยกออกมาเป็นลักษณะเหมือนกรณีพวกค่าปรับ แต่จะอยู่ด้านบนค่าปรับเสมอ"
    # ขึ้นเมื่อกลุ่ม "กรุณาแก้ไข" มีข้อชื่อเรื่องที่ชื่อในเล่มไม่ตรง (ไม่นับข้อไม่พบชื่อเรื่องและข้อที่ยังรอยืนยัน) · อยู่นอก
    # with_closing จึงไปถึงชีทด้วย
    if any(issue.get("title_differs") and issue.get("title_lead") and _corrected_value(issue) for issue in items):
        lines.append("\n" + TITLE_EDIT_TOPIC_LINE)
    # เจ้าของ 17 พ.ย. 2569: ย่อหน้าขอคงโครงบท "แจ้งแค่ครั้งเดียวไม่ต้องซ้ำซ้อน" และ "ให้แจ้ง ลักษณะเดียวกันกับ edit topic" —
    # ขึ้นเมื่อกลุ่ม "กรุณาแก้ไข" มีข้อจำนวนบทหรือชื่อบทไม่ตรงประกาศ (BODY.OPTION1/2 รวมข้อส้มที่เจ้าหน้าที่กดไม่ผ่าน)
    # ต่อจาก edit topic และเหนือข้อความปิดท้ายเสมอ · ข้อส้มที่ยังรอยืนยัน สารบัญกับเนื้อหาไม่ตรงกัน โหมดยกเว้นบท = ไม่ขึ้น
    if any(issue.get("rule_id") in CHAPTER_NOTICE_RULES for issue in items):
        lines.append("\n" + CHAPTER_COUNT_NOTICE)
    if with_closing:
        if requirements:
            lines.append("\n" + REQUIREMENTS_TEXT)
        for text in closing:
            lines.append("\n" + text.strip())
    return "\n".join(lines).strip()


# ---------- บันทึกผลตรวจลงชีท "บันทึกการตรวจ E-thesis" ----------
# เจ้าหน้าที่สั่ง (ก.ย. 2569) "ตรวจเล่มจากระบบแล้ว ต้องการบันทึก อยากให้ปุ่มนึงกดแล้ว
# ไปเติมในชีทให้เลย ด้วยไม่ต้องทำไรอีก" — ชีทมีช่องติ๊กว่าผิดตรงไหนของเล่มอยู่แล้ว
# ระบบจึงแปลง "ส่วนของเล่ม" ที่ใช้จัดกลุ่มข้อความสรุป ให้เป็นช่องของชีท
SHEET_COLUMNS = ("Cover", "Abstract", "LoC", "Main Content",
                 "Reference", "Appendix", "Biography", "Other")

# เจ้าหน้าที่กำหนดการจับคู่นี้เอง (24 ก.ย. 2569) — ส่วนนำทั้งหมดรวมถึงหน้าลงนาม
# กิตติกรรมประกาศ และเลขหน้าส่วนนำ นับเป็น Cover
SHEET_SECTION_COLUMN = {
    "ภาษาของเล่ม": "Other",
    "ไฟล์ Turnitin": "Other",   # ชีทไม่มีช่อง Turnitin (อัปเดต 1.4)
    "หน้าปก": "Cover",
    "หน้าลงนาม": "Cover",
    "กิตติกรรมประกาศ": "Cover",
    "บทคัดย่อ": "Abstract",
    "สารบัญ": "LoC",
    "ส่วนนำ": "Cover",
    "เนื้อหา (บท)": "Main Content",
    # ชีทเหมือนเดิม (อัปเดต 2.2): Main Content จากหมวด + LoC จากคำ "สารบัญ" ในตำแหน่ง (_SHEET_LOCATION_COLUMNS)
    "สารบัญและเนื้อหา (บท)": "Main Content",
    # "ส่วนท้ายเล่ม" แยกเป็นสามช่องด้วย _SHEET_END_COLUMNS ข้างล่าง
    "อื่น ๆ": "Other",
}

# ส่วนท้ายเล่มมีสามช่องในชีท ต้องดูจากถ้อยคำของข้อนั้นว่าพูดถึงส่วนไหน — ดูตำแหน่ง
# อย่างเดียวไม่พอ เพราะบางข้อระบุตำแหน่งเป็นเลขหน้าเฉย ๆ (เล่มจริง 6736605:
# 'หน้า 99 — หัวข้อในหน้านี้เลือกหลายคำ: "รายการอ้างอิง / บรรณานุกรม"')
_SHEET_END_COLUMNS = (
    ("Reference", re.compile(r"อ้างอิง|บรรณานุกรม|REFERENCE|BIBLIOGRAPH", re.I)),
    ("Appendix", re.compile(r"ภาคผนวก|APPENDIX|APPENDICES", re.I)),
    ("Biography", re.compile(r"ประวัติ|BIOGRAPHY", re.I)),
)

# ข้อเดียวที่ผิดหลายหน้าพร้อมกันต้องติ๊กทุกช่องที่เกี่ยวข้อง ไม่ใช่เฉพาะส่วนแรก
# (เล่มจริง 6838776 ข้อประเภทเล่มมีตำแหน่งว่า "หน้าปก, หน้าลงนาม 1, หน้าลงนาม 2
#  และ บทคัดย่ออังกฤษ" ซึ่งต้องติ๊กทั้ง Cover และ Abstract)
_SHEET_LOCATION_COLUMNS = (
    (re.compile(r"หน้าปก"), "Cover"),
    (re.compile(r"หน้าลงนาม|อาจารย์ที่ปรึกษา|กรรมการสอบ|ประธานหลักสูตร|คณบดี"), "Cover"),
    (re.compile(r"บทคัดย่อ"), "Abstract"),
    (re.compile(r"สารบัญ"), "LoC"),
)


# ตำแหน่งของข้อส่วนท้ายเล่มที่บอกว่าผิด "ในสารบัญ (…)" ด้วย (อัปเดต 1.17.3)
_SHEET_IN_TOC = re.compile(r"ในสารบัญ \(")


# ข้อ "จำนวนบทไม่เป็นไปตามประกาศ" รู้จากถ้อยคำที่พบ ไม่ใช่จากรหัสกฎ — รหัส BODY.OPTION1
# ใช้ร่วมกับข้อชื่อบทรายบทด้วย ถ้าแยกด้วยรหัสกฎ ข้อชื่อบททุกข้อจะติ๊ก Other ตามไปหมด
_CHAPTER_COUNT_FOUND = re.compile(r"^พบ \d+ บท")


def is_chapter_count_issue(issue):
    """ข้อที่ฟ้องว่าจำนวนบททั้งเล่มไม่ตรงประกาศ (ข้อเดียวที่ขึ้นต้นว่า "พบ N บท")"""
    return bool(_CHAPTER_COUNT_FOUND.match((issue.get("found") or "").strip()))


def sheet_columns_of(issue):
    """ช่องในชีทที่จุดผิดข้อนี้ต้องติ๊ก (ข้อเดียวติ๊กได้หลายช่อง)"""
    # จำนวนบทไม่ตรงประกาศ ต้องติ๊กสามช่อง (เจ้าหน้าที่สั่ง ก.ย. 2569 "ต้องติ้กที่ toc
    # และเนื้อหาพร้อมทั้ง other ด้วย") — บทที่เพิ่มหรือตัดกระทบทั้งสารบัญและเนื้อหา
    # ส่วน Other คือช่องที่สำนักงานใช้ทำสถิติเรื่องที่ไม่ใช่ความผิดของส่วนใดส่วนหนึ่ง
    if is_chapter_count_issue(issue):
        return {"LoC", "Main Content", "Other"}
    section = summary_section(issue)
    if section == "ส่วนท้ายเล่ม":
        blob = " ".join(str(issue.get(key) or "")
                        for key in ("location", "found", "expected"))
        found = {column for column, pattern in _SHEET_END_COLUMNS if pattern.search(blob)}
        # ข้อที่ต้องแก้ในสารบัญด้วย ("รายการอ้างอิง ในสารบัญ (…) และในเนื้อหา (…)") ติ๊ก LoC ด้วย (อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569
        # "กรณีที่เป็นหน้าควบแบบนี้ ควรต้องเพิ่มติ้กในส่วน ทั้งคู่ด้วย") — แบบเดียวกับข้อชื่อบท ดูจากตำแหน่งอย่างเดียว
        if _SHEET_IN_TOC.search(issue.get("location") or ""):
            found.add("LoC")
        return found or {"Other"}
    columns = {SHEET_SECTION_COLUMN.get(section, "Other")}
    location = issue.get("location") or ""
    for pattern, column in _SHEET_LOCATION_COLUMNS:
        if pattern.search(location):
            columns.add(column)
    return columns


def sheet_undecided(report, failed=None, passed=None):
    """ข้อสีส้ม/เหลืองที่เจ้าหน้าที่ยังไม่ได้กดผ่านหรือไม่ผ่าน

    เจ้าหน้าที่สั่ง (ก.ย. 2569) "ต้องตรวจสอบส่วนข้อสีส้ม ข้อสีเหลืองก่อน แล้วจึงค่อยกด
    ปุ่มส่งข้อมูลนี้เข้า sheet" — ถ้ายังมีข้อค้าง ชีทจะได้ผลที่ยังไม่ใช่ข้อสรุป
    """
    failed, passed = set(failed or ()), set(passed or ())
    left = []
    for zone in ("ORANGE", "YELLOW"):
        for index, issue in enumerate((report.get("issues_by_zone") or {}).get(zone) or []):
            if issue.get("system_note"):
                continue        # ปัญหาฝั่งเจ้าหน้าที่ ไม่ใช่จุดผิดของเล่ม
            if f"{zone}:{index}" not in failed and f"{zone}:{index}" not in passed:
                left.append(issue)
    return left


# ค่าที่เขียนได้ในช่อง "ผลการพิจารณา" ของชีท (เจ้าหน้าที่กำหนดถ้อยคำเอง ก.ย. 2569)
# เล่มที่ผ่านแยกสองแบบตามปุ่มค่าปรับ — ผ่านเฉย ๆ กับผ่านแล้วต้องแจ้งค่าปรับ
# ข้อความสั้นในช่องถัดจาก Other — บอกว่า "Other" ที่ติ๊กไว้คือเรื่องอะไร
# (เจ้าหน้าที่กำหนดถ้อยคำเอง: เล่มผิดภาษา ก.ย. 2569 · จำนวนบท ก.ย. 2569)
SHEET_NOTE_LANGUAGE = "ภาษาที่เขียนไม่ตรง"
SHEET_NOTE_CHAPTER_COUNT = "จำนวนบทไม่ตรงประกาศ"
# เจ้าหน้าที่แก้ข้อความถึงนักศึกษาด้วยมือก่อนบันทึก (อัปเดต 1.32 เจ้าของสั่ง 15 ธ.ค. 2569) — เครื่องหมายนี้ต่อท้ายช่องข้อความสั้น
# ถัดจาก Other · ตั้งแต่ 1.32.1 (เจ้าของ 17 ธ.ค. 2569) ช่องรายละเอียดได้ข้อความที่แก้ตามที่เห็นในกล่องสรุป (ดู main._sheet_details)
# ส่วนช่องอื่น (ผลการพิจารณา Pass or not ช่องติ๊ก) ยังคิดจากคำตัดสินเหมือนเดิม — ไม่เดาจากข้อความ
SHEET_NOTE_EDITED = "ข้อความถูกแก้ด้วยมือ"

SHEET_DECISION_FIX = "ส่งกลับแก้ไข"
SHEET_DECISION_DONE = "เสร็จสิ้น"
SHEET_DECISION_FEE = "แจ้งค่าปรับ"
# ปุ่มที่บอกว่าเล่มที่ผ่านมีค่าปรับ — id เดียวกับที่ใช้ต่อถ้อยคำปิดท้ายให้นักศึกษา
SHEET_FEE_CHOICE = "PASS_FEE_YES"


def _sheet_row_fingerprint(report, failed, passed, staff):
    """ค่าที่ "เขียนลงชีทจริง" ของคำตอบชุดหนึ่ง — ไม่นับข้อความรายละเอียด

    ข้อความรายละเอียดขยับได้จากคำตอบที่เพิ่ม/ตัดจุดต้องแก้ในส่วนที่ติ๊กไว้อยู่แล้ว
    ถ้านับด้วยจะกลายเป็นว่าหัวข้อพวกนั้นบังคับให้กด ซึ่งขัดกับสิ่งที่เจ้าหน้าที่สั่ง
    (ให้บังคับแค่ข้อสีส้ม/เหลือง โครงสร้างหน้าลงนาม และค่าปรับของเล่มที่ผ่าน)
    """
    row = sheet_row(report, failed, passed, staff)
    return (row["decision"], row["pass_or_not"],
            tuple(sorted(row["flags"].items())), row["note"])


def staff_choice_changes_sheet_row(report, check, failed=None, passed=None, staff=None):
    """คำตอบของหัวข้อนี้เปลี่ยนค่าที่เขียนลงชีทไหม

    ใช้แทนการไล่ชื่อหัวข้อในโค้ด — หัวข้อใหม่ที่เพิ่มทีหลังจะได้คำตอบถูกเองโดยไม่ต้อง
    กลับมาแก้ตรงนี้ เช่น ปุ่มค่าปรับของเล่มที่ผ่าน (เปลี่ยนช่องผลการพิจารณาเป็น
    "แจ้งค่าปรับ") บังคับให้กด ส่วนปุ่มค่าปรับของเล่มที่ไม่ผ่าน (ช่องผลยังเป็น
    "ส่งกลับแก้ไข" เหมือนกันทั้งสองคำตอบ) ไม่บังคับ
    """
    base = set(staff or ())
    seen = {_sheet_row_fingerprint(report, failed, passed,
                                   sorted(base | {choice["id"]}))
            for choice in check["choices"]}
    return len(seen) > 1


def staff_check_blocks_save(report, check, failed=None, passed=None, staff=None):
    """หัวข้อนี้ต้องกดก่อนจึงจะบันทึกลงชีทได้ไหม"""
    return bool(check.get("must_answer")) or staff_choice_changes_sheet_row(
        report, check, failed, passed, staff)


def sheet_staff_pending(report, failed=None, passed=None, staff=None, false_alarms=None):
    """หัวข้อของเจ้าหน้าที่ที่ต้องกดก่อนบันทึกลงชีท แต่ยังไม่ได้กด

    เจ้าหน้าที่สั่ง (ก.ย. 2569): "ต้องเคลียร์ สีส้ม สีเหลือง โครงสร้างหน้าลงนาม
    และกดว่ามีค่าปรับหรือไม่ก่อนเสมอที่จะส่งข้อมูล"

    ไม่กดปุ่มค่าปรับแล้วบันทึกได้ = ชีทได้ "เสร็จสิ้น" ทั้งที่อาจต้องเป็น "แจ้งค่าปรับ"
    ซึ่งเป็นค่าที่ผิดแบบเงียบ ๆ ไม่มีอะไรบอกว่าตกหล่น

    หัวข้อไหนต้องกดขึ้นกับผลตรวจ ณ ตอนนั้น (check_applies) — เล่มผ่านถามชุด PASS_FEE
    เล่มยังไม่ผ่านถามชุด LATE_FEE ถ้าเจ้าหน้าที่กดโครงสร้างหน้าลงนามว่าผิด ผลตรวจ
    เปลี่ยนเป็นไม่ผ่าน คำถามค่าปรับก็เปลี่ยนชุดตามไปเอง
    แดงหายหมดเพราะ "ระบบตรวจผิด" แล้วเล่มกลายเป็นผ่าน = ถามชุด PASS_FEE ตามกติกาเดิม (อัปเดต 1.33)
    """
    report = _staff_view(report, staff, false_alarms)
    verdict = summary_verdict(report, failed, passed, staff)
    pressed = set(staff or ())
    left = []
    for check in staff_checks_for_book(report_label_style(report)):
        if not check_applies(check, verdict):
            continue
        if any(choice["id"] in pressed for choice in check["choices"]):
            continue
        # เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าไม่ต้องกดค่าปรับก็บันทึกได้ ยกเว้นเล่มที่ผ่าน
        # (เล่มผ่านต้องกด เพราะช่องผลการพิจารณาเปลี่ยนระหว่าง "เสร็จสิ้น" กับ "แจ้งค่าปรับ")
        if not staff_check_blocks_save(report, check, failed, passed, staff):
            continue
        left.append(check)
    return left


def staff_blocks(report, failed=None, passed=None, staff=None, false_alarms=None):
    """{id หัวข้อ: ต้องกดก่อนบันทึกไหม} ตามคำตัดสินตอนนี้ — หน้ารายงานอัปเดต data-blocks จากค่านี้ (อัปเดต 1.33)

    ค่าตอนเปิดหน้า (check["blocks_save"]) คิดจากผลตรวจของระบบ เล่มที่ระบบว่าไม่ผ่านจึงได้ PASS_FEE = ไม่บังคับ
    ถ้าแดงหายหมดเพราะ "ระบบตรวจผิด" เล่มกลายเป็นผ่าน คำถามค่าปรับต้องกลับมาบังคับตอบเหมือนเล่มผ่านทั่วไป
    คิดเหมือน sheet_staff_pending (ตัดคำตอบของหัวข้อนั้นเองออกก่อน — กดอยู่หรือไม่ ค่าต้องเท่ากัน)
    """
    report = _staff_view(report, staff, false_alarms)
    pressed = [str(key) for key in (staff or ())]
    out = {}
    for check in staff_checks_for_book(report_label_style(report)):
        own = {choice["id"] for choice in check["choices"]}
        out[check["id"]] = staff_check_blocks_save(
            report, check, failed, passed, [key for key in pressed if key not in own])
    return out


def sheet_row(report, failed=None, passed=None, staff=None, false_alarms=None):
    """ค่าที่จะเขียนลงชีท — คิดจากรายการชุดเดียวกับข้อความสรุป จะได้ไม่ขัดกันเอง

    คืน dict: decision (ช่องผลการพิจารณา), pass_or_not (1/0), flags (ช่องติ๊ก),
    note (ข้อความสั้นของช่อง Other), details (รายละเอียดที่ต้องแก้ไข)
    และ verdict ที่ใช้ตัดสิน

    การ์ดแดงที่กด "ระบบตรวจผิด" (false_alarms) ไม่เข้าทุกช่อง (อัปเดต 1.33)
    """
    report = _staff_view(report, staff, false_alarms)
    items = _dedupe_issues(issues_to_fix(report, failed, passed, staff))
    flags = {column: False for column in SHEET_COLUMNS}
    # ช่อง Other ของชีทมีข้อความสั้นกำกับ — เล่มเดียวติ๊ก Other ได้จากหลายเรื่อง
    # (ผิดภาษา + จำนวนบท) จึงเก็บเป็นรายการแล้วต่อกัน ไม่ใช่เอาเรื่องแรกแล้วทิ้งที่เหลือ
    notes = []
    for issue in items:
        for column in sheet_columns_of(issue):
            flags[column] = True
        if issue.get("rule_id") == "FORM.BOOK_LANGUAGE":
            notes.append(SHEET_NOTE_LANGUAGE)
        elif is_chapter_count_issue(issue):
            notes.append(SHEET_NOTE_CHAPTER_COUNT)
    note = " / ".join(dict.fromkeys(notes))        # ตัดของซ้ำ เรียงตามที่เจอในเล่ม
    if items:
        decision = SHEET_DECISION_FIX
    elif SHEET_FEE_CHOICE in set(staff or ()):
        # เล่มผ่านแล้วแต่ยังมีค่าปรับค้าง — คนละช่องผลกับเล่มที่จบเรียบร้อย
        # ส่วน Pass or not ยังเป็น 0 เพราะรูปเล่มผ่านแล้ว ค่าปรับเป็นเรื่องการชำระเงิน
        decision = SHEET_DECISION_FEE
    else:
        decision = SHEET_DECISION_DONE
    # รายละเอียดที่ต้องส่งให้นักศึกษาแก้ไข — รายการจุดที่ต้องแก้ชุดเดียวกับปุ่ม
    # "คัดลอก" เป๊ะ ๆ จะได้ไม่มีทางที่ชีทกับข้อความที่ส่งนักศึกษาจะเป็นคนละเรื่องกัน
    # เขียนเฉพาะเล่มที่ "ส่งกลับแก้ไข" (เจ้าหน้าที่สั่ง ก.ย. 2569 "บันทึกแค่เฉพาะเล่ม
    # ที่ส่งกลับแก้ไข") เล่มที่จบแล้วไม่มีอะไรให้แก้ ช่องนี้จึงต้องว่าง ไม่ใช่เอา
    # ถ้อยคำปิดท้ายของเล่มที่ผ่านไปกองไว้ในช่องที่ชื่อว่า "รายละเอียดที่ต้องแก้ไข"
    # ตัดหัวเรื่อง "ผลการตรวจ: ไม่ผ่าน" กับย่อหน้าค่าปรับออก (เจ้าหน้าที่สั่ง ก.ย. 2569
    # "ข้อความที่เอาไปใส่ ในช่อง v ไม่เอาข้อความค่าปรับ กับ ผลการตรวจ: ไม่ผ่าน")
    # ช่องนี้อยู่แถวเดียวกับช่องผลการพิจารณาที่บอกไปแล้วว่าส่งกลับแก้ไข ส่วนค่าปรับ
    # กับช่องทางติดต่อเป็นถ้อยคำของอีเมล ไม่ใช่ "จุดที่ต้องแก้" ของเล่ม
    # ตั้งแต่ 7 ต.ค. 2569 ข้อความที่ส่งนักศึกษาก็ไม่มีหัวเรื่องนี้แล้ว (ดู plain_summary)
    # ช่องนี้จึงเท่ากับข้อความนั้นตัดย่อหน้าปิดท้ายพอดี
    details = (plain_summary(report, failed, passed, staff,
                             with_verdict=False, with_closing=False)
               if decision == SHEET_DECISION_FIX else "")
    return {
        "decision": decision,
        "pass_or_not": 1 if items else 0,
        "flags": flags,
        "note": note,
        "details": details,
        "verdict": summary_verdict(report, failed, passed, staff),
    }


def toc_page_mismatch_is_appendix_alt(section_kind, toc_label, appendix_labels):
    """เลขหน้าภาคผนวกในสารบัญชี้ไปหน้าเริ่มของภาคผนวก 'อีกชุด' ที่มีอยู่จริงในเล่ม

    ใช้เลือก 'ข้อความอธิบาย' เท่านั้น ไม่ได้ใช้ตัดสินสี — กติกา ส.ค. 2569 เลิกตรวจ
    เลขหน้าที่สารบัญอ้างถึงแล้ว ทุกกรณีเป็น 'เหลือง' (ข้อสังเกต ผ่านได้) กรณี
    ภาคผนวกหลายชุดนี้แค่ต้องอธิบายให้ชัดว่า 87 เป็นหน้าเริ่มของภาคผนวกอีกชุด
    ไม่ใช่เลขมั่ว
    """
    return section_kind == "appendix" and toc_label in appendix_labels


# จุดเริ่มของ "โซนรายชื่อกรรมการ" บนหน้าลงนามและหน้าบทคัดย่อ
# ใต้จุดนี้มีแต่ชื่อคนกับคุณวุฒิ ซึ่งเป็นตัวย่อชุดเดียวกับชื่อปริญญา (Ph.D. / ปร.ด.)
# ตำแหน่งนี้ตายตัวตาม template ทุกเล่ม จึงใช้เป็นขอบเขตได้โดยไม่ต้องเดา
# บรรทัดที่เป็นแต่จุดไข่ปลา/เส้นประ (ตรงกับกิ่งเส้นประของ _DEGREE_SEARCH_STOP)
_DOT_LEADER_LINE = re.compile(r'^[ \t]*(?:[…]{3,}|\.{6,})')
_DEGREE_SEARCH_STOP = re.compile(
    r'^[ \t]*(?:'
    r'[…]{3,}|\.{6,}'                                    # เส้นประสำหรับลงนาม
    # INDEPENDENT STUDY ด้วย (เล่มจริง ก.ย. 2569 "INDEPENDENT STUDY ADVISORY COMMITTEE:") — ของเดิม
    # รู้จักแค่ THESIS/THEMATIC PAPER โซนกรรมการของเล่มการค้นคว้าอิสระจึงไม่ถูกตัดทิ้ง
    r'|(?:THESIS\s+|THEMATIC\s+PAPER\s+|INDEPENDENT\s+STUDY\s+)?(?:ADVISORY|EXAMINATION)\s+COMMITTEE'
    r'|คณะกรรมการที่ปรึกษา|คณะกรรมการสอบ'
    r')', re.I | re.M)


# ตัวย่อคุณวุฒิที่มีจุดคั่นตั้งแต่สองท่อน เช่น Ph.D. / M.Sc. / ปร.ด. / วท.ม.
_DEGREE_ABBR_TOKEN = re.compile(r'(?:[A-Za-z]{1,4}\.){2,}|(?:[ก-๙]{1,4}\.){2,}')


# คำนำหน้าที่ template เขียนไว้เอง ไม่ใช่คำที่นักศึกษาเติมเกิน — ข้อมูลอนุมัติเก็บแต่
# ชื่อปริญญา ("ศิลปศาสตรมหาบัณฑิต (สังคมศาสตร์สิ่งแวดล้อม)") ส่วน template หน้าปกเล่มไทย
# เขียนเป็นประโยคว่า "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร ปริญญา<ชื่อปริญญา>"
# ถ้าไม่ตัดคำพวกนี้ก่อน เล่มที่ถูกต้องจะโดนฟ้องว่ามีข้อความเกิน — เล่มที่ประโยคขึ้นบรรทัดใหม่
# พอดีก่อนคำว่า "ปริญญา" เคยรอดมาได้ แต่เล่มที่ไม่ขึ้นบรรทัดใหม่โดนเต็ม ๆ
# (ที่มา: template ทางการ 2569 ส่วนนำ หน้าปก ทั้งเล่มไทยและเล่มอังกฤษ)
# ประโยคอังกฤษของ template ตัดบรรทัดตรงไหนก็ได้ แล้วแต่ความยาวของชื่อปริญญา บรรทัด
# ชื่อปริญญาจึงขึ้นต้นด้วย "หางประโยค" ท่อนใดก็ได้ ไม่ใช่แค่ "FOR THE DEGREE OF" ที่เคยดักไว้
# เล่มจริงของเจ้าหน้าที่ (ก.ย. 2569, 6738473 SISG/M) ตัดบรรทัดเป็น
#     A THESIS SUBMITTED IN PARTIAL FULFILLMENT
#     OF THE REQUIREMENTS FOR
#     THE DEGREE OF MASTER OF SCIENCE
#     (SURGICAL RESEARCH)
# เล่มนี้พิมพ์ถูกตาม template ทุกคำ แต่โดนฟ้องว่าบรรทัดชื่อปริญญามีคำเกิน
# ("THE DEGREE OF") เพราะหางท่อนนี้ไม่มีในรายการ
_DEGREE_SENTENCE_EN = ("SUBMITTED IN PARTIAL FULFILLMENT OF THE REQUIREMENTS "
                       "FOR THE DEGREE OF")
_DEGREE_SENTENCE_OPENERS = ("A THESIS", "A THEMATIC PAPER", "AN INDEPENDENT STUDY")


def _sentence_tails(sentence):
    """ทุกหางของประโยค (ตัดจากหัวทีละคำ) รวมท่อนคำเดียวท้ายสุด

    ท่อนคำเดียวคือ "OF" (เล่มที่ตัดบรรทัดคาระหว่าง "THE DEGREE" กับ "OF") ตัดทิ้งได้
    โดยไม่กลบความผิด เพราะหลังตัดแล้วยังต้องเท่ากับชื่อปริญญาทั้งท่อน คำเกินท้ายบรรทัด
    จึงยังโผล่อยู่ดี
    """
    words = sentence.split()
    return [" ".join(words[start:]) for start in range(len(words))]


_DEGREE_LINE_TEMPLATE_PREFIXES = tuple(norm(text).upper() for text in (
    "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
    "สารนิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
    "การค้นคว้าอิสระนี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
    "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
    "ปริญญา",
    *_DEGREE_SENTENCE_OPENERS,
    *_sentence_tails(_DEGREE_SENTENCE_EN),
))


# ถ้อยคำ template ที่ตามหลังชื่อปริญญาบนหน้าปก เรียงจาก "ท้ายสุด" เข้าหาชื่อปริญญา (ตัดจากท้ายตามลำดับนี้)
# เล่มจริง 19 พ.ย. 2569 ตัดบรรทัดเป็น "...DEGREE OF MASTER OF ENGINEERING" / "(BIOMEDICAL ENGINEERING) FACULTY OF GRADUATE
# STUDIES" / "MAHIDOL UNIVERSITY" ทุกคำตรง template แต่ได้แดง "มีข้อความเกิน" — เจ้าของ "จริงๆแล้วมันก็ไม่ได้ผิดอะไรนะ"
# หลักเดียวกับท่อนนำ (เจ้าหน้าที่ 28 ก.ย. 2569 "ข้อ 1 มันถูกแล้วนะ ตามโครงสร้าง")
_DEGREE_LINE_TEMPLATE_SUFFIXES = tuple(norm(text).upper() for text in (
    "MAHIDOL UNIVERSITY",
    "FACULTY OF GRADUATE STUDIES",
    "มหาวิทยาลัยมหิดล",
    "บัณฑิตวิทยาลัย",
))


def cover_degree_line_expected(expected, thai_book):
    """ถ้อยคำ "บรรทัดนี้ต้องเป็น" ของชื่อปริญญาบนหน้าปก ตาม template ไม่ใช่ชื่อเปล่า ๆ

    เจ้าหน้าที่สั่ง (ก.ย. 2569): "ต้องเป็น ปริญญาต่อด้วยชื่อปริญญาก็คือ
    ปริญญาพยาบาลศาสตรมหาบัณฑิต (การพยาบาลเวชปฏิบัติชุมชน) ภาษาอังกฤษก็คือ
    the degree of ........."

    ของเดิมบอกว่าบรรทัดนี้ต้องเป็นชื่อปริญญาเปล่า ๆ "ไม่มีคำอื่นนำหน้าหรือต่อท้าย"
    ซึ่งขัดกับ template ที่เขียนคำว่า "ปริญญา" นำหน้าไว้เอง เจ้าหน้าที่ที่ทำตามข้อความนี้
    จะสั่งให้นักศึกษาลบคำที่ template กำหนดไว้ออก
    """
    return f"ปริญญา{expected}" if thai_book else expected


_DEGREE_WORD = norm("ปริญญา")


def degree_line_missing_prefix(page_text, expected):
    """บรรทัดชื่อปริญญา (เล่มหลักสูตรไทย) ที่ชื่อตรงข้อมูลอนุมัติแต่ไม่มีคำว่า "ปริญญา" นำหน้า — คืนข้อความที่พิมพ์ · มี/หาไม่เจอ = ""

    อัปเดต 1.14 เจ้าของ 26 พ.ย. 2569: *"กรณี ที่ไม่มีคำว่า ปริญญา นำหน้าชื่อปริญญา สีส้ม"* — การเทียบชื่อปริญญาตัดถ้อยคำ template
    (รวมคำว่า "ปริญญา") ทิ้งก่อนเทียบ (_without_degree_template_words) "ศิลปศาสตรมหาบัณฑิต (การจัดการ)" เฉย ๆ จึงผ่านเหมือน
    "ปริญญาศิลปศาสตรมหาบัณฑิต (การจัดการ)"
    หาบรรทัดแบบเดียวกับ degree_line_extras (หน้าต่าง 1-3 บรรทัดที่ตัดถ้อยคำ template แล้วเท่ากับชื่อปริญญา) แล้วดูว่าข้อความ
    ก่อนชื่อปริญญา (รวมบรรทัดก่อนหน้า — ตัดบรรทัดตรงคำว่า "ปริญญา" ได้) ลงท้ายด้วย "ปริญญา" ไหม เทียบด้วย norm()
    ประโยค "...ตามหลักสูตรปริญญา..." บรรทัดเดียวกันก็ลงท้ายด้วยคำนี้ จึงนับว่ามี
    """
    want = norm(expected)
    if not want:
        return ""
    lines = [line for line in degree_line_search_text(page_text).splitlines() if soft(line)]
    for size in (1, 2, 3):
        for start in range(len(lines) - size + 1):
            chunk = " ".join(lines[start:start + size])
            if _without_degree_template_words(norm(chunk)) != want:
                continue
            before = norm(" ".join(lines[max(0, start - 1):start + size]))
            at = before.rfind(want)
            if at < 0 or before[:at].endswith(_DEGREE_WORD):
                return ""
            return soft(chunk)
    return ""


def _report_degree_prefix(rep, spot_name, spot_text, expected_degree, expected_line):
    """ส้ม FORM.DEGREE_PREFIX ข้อเดียวต่อตำแหน่ง (หน้าปก / หน้าลงนามแต่ละหน้า) — คืน True ถ้าแจ้ง (อัปเดต 1.14)

    แยกตามตำแหน่งแบบเดียวกับข้อชื่อปริญญาอื่น ข้อความสรุปจัดเป็นหมวด "หน้าปก" / "หน้าลงนาม" อยู่แล้ว นักศึกษาแก้ทีละหน้า
    """
    printed = degree_line_missing_prefix(spot_text, expected_degree)
    if not printed:
        return False
    rep.add_verification("ชื่อปริญญา", spot_name, "pending", f'ไม่มีคำว่า "ปริญญา" นำหน้า: {printed}')
    _add_degree_prefix(rep, spot_name, printed, "ปริญญา", expected_line)
    return True


def _degree_brackets_spot(rep, spot_name, spot_text, expected_degree, expected_line, thai_line):
    """หน้าปก / หน้าลงนาม: ชื่อปริญญาขาดวงเล็บ = แดง (อัปเดต 2.11) คืน True ถ้าแจ้ง

    เล่มไทยที่ขาดคำว่า "ปริญญา" ด้วย = ส้ม FORM.DEGREE_PREFIX อีกข้อตามเดิม (สีต่างกัน ไม่รวมการ์ด ข้อหนึ่งไม่กลบอีกข้อ)
    """
    missing = degree_missing_brackets(spot_text, expected_degree)
    if not missing:
        return False
    _report_degree_brackets(rep, spot_name, spot_name, missing, expected_line)
    if thai_line:
        printed = degree_line_missing_prefix(spot_text, expected_degree)
        if printed:
            _add_degree_prefix(rep, spot_name, printed, "ปริญญา", expected_line)
    return True


def _add_degree_prefix(rep, spot_name, printed, word, expected_line):
    """การ์ดส้ม FORM.DEGREE_PREFIX — word = คำนำหน้าชื่อปริญญาตาม template ("ปริญญา" / "for the degree of")"""
    rep.add(DEGREE_PREFIX_ZONE, "front_matter", spot_name,
            f'บรรทัดชื่อปริญญาไม่มีคำว่า "{word}" นำหน้า: "{printed}"',
            f'บรรทัดนี้ต้องเป็น "{expected_line}" ตาม template',
            f'เติมคำว่า "{word}" หน้าชื่อปริญญา', "FORM.DEGREE_PREFIX")


# คำนำหน้าชื่อปริญญาของ template อังกฤษ (หน้าลงนาม / หน้าปกตัวพิมพ์ใหญ่) — อัปเดต 1.17.3
ENGLISH_DEGREE_PREFIX = "for the degree of"


def english_degree_prefix_missing(page_text, sentence, degree):
    """เล่มอังกฤษ: ประโยค template ครบทุกคำ ยกเว้นขาดแค่ "for the degree of" แล้วต่อด้วยชื่อปริญญาที่ตรงข้อมูลอนุมัติทันที
    — คืนชื่อปริญญาตามที่พิมพ์ · ไม่ใช่กรณีนี้ = ""

    อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569: *"เป็นกรณีเดียวกันกับ เล่มภาษาไทย ที่ไม่มีคำว่า ปริญญานำหน้าชื่อปริญญา
    ซึ่งให้ใช้กติกาเดียวกัน"* (1.14 = ส้ม FORM.DEGREE_PREFIX) — เล่มจริงหน้าลงนามพิมพ์ "...Mahidol University" /
    "Master of ..." / "(…)" / "on <วันที่>" เดิมได้แดงข้อ template ใต้ชื่อหัวข้อหน้าละข้อ
    sentence = ประโยค template ที่ลงท้ายด้วย "for the degree of" · เทียบด้วย norm() (ไม่สนช่องว่าง ตัดบรรทัดตรงไหนก็ได้
    ไม่สนตัวพิมพ์) ว่า "ประโยคที่ตัดคำนำหน้าออก" ต่อด้วย "ชื่อปริญญา" ติดกันพอดี — ขาดคำอื่นด้วย หรือชื่อปริญญาไม่ตรง
    จึงไม่เข้ากรณีนี้ (แดงเดิม)
    """
    lead = re.sub(r"\s*" + re.escape(ENGLISH_DEGREE_PREFIX) + r"\s*$", "", sentence, flags=re.I)
    if lead == sentence or not norm(degree) or norm(lead) + norm(degree) not in norm(page_text):
        return ""
    run = _closest_run(page_text, degree, min_ratio=0.9)
    # ครบคำ (หน้าต่างตัดวงเล็บปิดท้ายทิ้งได้เพราะ norm ไม่นับวงเล็บ)
    return _whole_words_run(soft(page_text), run, degree) if run else soft(degree)


def degree_line_search_text(page_text, abstract=False):
    """ส่วนของหน้าที่บรรทัดชื่อปริญญาอยู่ได้: ก่อนโซนรายชื่อกรรมการ และไม่รวมบรรทัดชื่อ-รหัสนักศึกษา"""
    return "\n".join(line for line in _degree_search_text(page_text, abstract).splitlines()
                     if not _STUDENT_ID_SHAPE.search(line))


def _without_degree_template_words(nl):
    """ตัดถ้อยคำของ template ที่นำหน้าและตามหลังชื่อปริญญาออกให้หมดทุกชั้น (รับค่าที่ norm แล้ว)

    บรรทัดเดียวมีได้สองชั้น ("...ตามหลักสูตร" แล้วต่อด้วย "ปริญญา") ตัดชั้นเดียวแล้วหยุด
    ไม่พอ — เล่มที่ไม่ขึ้นบรรทัดใหม่พอดีก่อนคำว่า "ปริญญา" จะโดนฟ้องว่ามีข้อความเกิน
    ทั้งที่พิมพ์ตาม template
    """
    trimmed = True
    while trimmed:
        trimmed = False
        for prefix in _DEGREE_LINE_TEMPLATE_PREFIXES:
            if prefix and nl.upper().startswith(prefix):
                nl = nl[len(prefix):]
                trimmed = True
                break
    # ท่อนตาม: ตัดจากท้ายตามลำดับ template ทีละท่อน ตัดเฉพาะถ้อยคำเหล่านี้ ไม่ใช่ทั้งบรรทัด — คำเกินจริงที่อยู่
    # ระหว่างชื่อปริญญากับท่อนตาม ("(ภาคพิเศษ) FACULTY OF GRADUATE STUDIES") ยังเหลืออยู่และยังแดง
    for suffix in _DEGREE_LINE_TEMPLATE_SUFFIXES:
        if suffix and nl.upper().endswith(suffix) and len(nl) > len(suffix):
            nl = nl[:-len(suffix)]
    return nl


def degree_line_extras(page_text, expected, abstract=False):
    """ข้อความบนบรรทัดชื่อปริญญาที่ "เกิน" จากข้อมูลอนุมัติ — คืน "" ถ้าบรรทัดตรงพอดี

    เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าชื่อปริญญาต้องตรงเป๊ะและห้ามมีคำเกิน ส่วนการเว้นวรรค
    จะเว้นหรือไม่เว้นยอมรับได้ จึงเทียบด้วย norm() ซึ่งตัดวรรคตอนกับช่องว่างทิ้งก่อน

    เล่มจริงที่เจอ (ก.ย. 2569)
        หน้าปก      "DOCTOR OF PUBLIC HEALTH (INTERNATIONAL PROGRAM)"
                    ข้อมูลอนุมัติคือ "DOCTOR OF PUBLIC HEALTH"
        บทคัดย่อ    "Dr.PH (PUBLIC HEALTH)"  ข้อมูลอนุมัติคือ "Dr. P.H."
    ของเดิมปล่อยผ่านทั้งคู่ เพราะถามแค่ว่า "ข้อความที่อนุมัติอยู่บนหน้านี้ไหม"
    ไม่ได้ถามว่า "บรรทัดนั้นเท่ากับที่อนุมัติไหม"

    เลือก **บรรทัดที่สั้นที่สุด** ที่มีข้อความนั้นอยู่ — หน้าบทคัดย่อมีชื่อปริญญาโผล่ใน
    บรรทัดรายชื่อกรรมการด้วย ("... SUPA PENGPID, Dr.PH, ...") ถ้าเลือกบรรทัดแรกที่เจอ
    อาจไปยกบรรทัดกรรมการมาอ้างว่าเป็นบรรทัดชื่อปริญญา

    ใช้เฉพาะช่องที่ template วางชื่อปริญญาไว้ "บรรทัดของมันเอง" (หน้าปก และบรรทัด
    ชื่อย่อในบทคัดย่อ) — หน้าลงนามไม่ใช้ เพราะชื่อปริญญาอยู่กลางประโยค template
    ("for the degree of ...") ซึ่งมีคำอื่นล้อมรอบโดยชอบอยู่แล้ว

    **มีบรรทัดที่ตรงพอดีอยู่แล้ว = ไม่มีคำเกิน** (ก.ย. 2569 ตอนเพิ่ม M.C.T.M.) — ตัวย่อที่ไม่มี
    สาขาในวงเล็บสั้นมากหลัง norm() ("MCTM") จึงไปโผล่ในบรรทัดอื่นได้โดยบังเอิญ เช่นรหัส
    นักศึกษา "6700000 TMCT/M" (norm แล้ว "...TMCTM") หรือคุณวุฒิกรรมการ "M.D., M.C.T.M."
    ของเดิมข้ามบรรทัดที่ตรงพอดีแล้วคืนบรรทัดพวกนั้นแทน เล่มที่ถูกต้องจึงได้แดง "มีข้อความเกิน"
    บรรทัดชื่อ-รหัสนักศึกษาไม่มีวันเป็นบรรทัดชื่อปริญญา จึงข้ามไปเลย และตัดโซนรายชื่อกรรมการ
    ทิ้งก่อน (_degree_search_text ตัวเดียวกับที่ใช้หาบรรทัดปริญญา) ไม่งั้นเล่มที่พิมพ์ชื่อปริญญา
    ผิดจะได้ข้อความสั่งให้ "ลบข้อความเกิน" ที่ยกบรรทัดชื่อตัวเองหรือบรรทัดกรรมการมาอ้าง
    """
    want = norm(expected)
    if not want:
        return ""
    lines = degree_line_search_text(page_text, abstract).splitlines()
    # ดูทีละบรรทัดก่อน ถ้าไม่เจอค่อยต่อบรรทัดที่ติดกันเข้าด้วยกัน — เจ้าหน้าที่ทัก
    # (ก.ย. 2569) ว่า "อาจจะคนละบรรทัดนะ อยู่ที่แล้วแต่เล่ม" ประโยคของ template
    # ตัดบรรทัดไม่เหมือนกันทุกเล่ม บางเล่มตัดกลางชื่อปริญญาหรือก่อนวงเล็บสาขา
    # ถ้าดูทีละบรรทัดอย่างเดียว เล่มพวกนั้นจะไม่มีบรรทัดไหน "มีชื่อปริญญาอยู่" เลย
    # แล้วคำเกิน ("(ภาคพิเศษ)") จะหลุดไปเงียบ ๆ
    hits = []
    for size in (1, 2, 3):
        for start in range(len(lines) - size + 1):
            chunk = " ".join(lines[start:start + size])
            nl = _without_degree_template_words(norm(chunk))
            if nl == want:
                return ""
            if want in nl:
                hits.append(soft(chunk))
        # เจอในหน้าต่างขนาดนี้แล้ว ไม่ต้องขยายต่อ — ขยายไปก็ได้แต่ข้อความยาวขึ้นเปล่า ๆ
        if hits:
            break
    return min(hits, key=len) if hits else ""


# ---- ชื่อปริญญาขาดวงเล็บ (อัปเดต 2.11 เจ้าของ 30 ธ.ค. 2569 "ชื่อปริญญาที่ขาด "(" หรือ ")" ต้องแดง") ----
# ตัวเทียบชื่อปริญญา (norm) ไม่นับวงเล็บ ชื่อปริญญาที่ขาด ")" จึงผ่านเงียบบนหน้าปก/หน้าลงนาม และได้แค่เหลืองบนบทคัดย่อ (BUG-004)
# เทียบเฉพาะ "ตัวอักษรฐาน" (ตัดวรรณยุกต์/สระบน-ล่างทิ้ง เพราะตัวดึงข้อความไทยสลับที่ได้) ต้องตรงข้อมูลอนุมัติทุกตัว แล้วนับวงเล็บ
# ในช่วงนั้น (รวมตัวคั่นก่อนตัวแรกและหลังตัวสุดท้ายไปจนถึงตัวอักษรถัดไป ซึ่งข้ามบรรทัดได้ — วงเล็บที่ตัดไปอยู่บรรทัดอื่นจึงนับ)
# ขาด = วงเล็บชนิดนั้นในช่วงนี้น้อยกว่าข้อมูลอนุมัติ · จำนวนเท่ากันแต่อยู่ผิดที่ (ตัวดึงข้อความย้ายวงเล็บ) ไม่นับว่าขาด
# วงเล็บเต็มความกว้าง （ ） นับเป็นวงเล็บ · ข้อมูลอนุมัติไม่มีวงเล็บ = ไม่มีข้อนี้ · พบชื่อปริญญาครบวงเล็บที่ใดในโซน = ไม่มีข้อนี้
_DEGREE_OPEN = "(\uff08"
_DEGREE_CLOSE = ")\uff09"
_DEGREE_BASE_LETTER = re.compile('[A-Za-z0-9\u0e01-\u0e30\u0e32\u0e33\u0e3f-\u0e46\u0e4f-\u0e5b]')
_DEGREE_THAI_MARK = re.compile('[\u0e31\u0e34-\u0e3a\u0e47-\u0e4e]')
_DEGREE_WORD_SPLIT = re.compile('[\\s()\uff08\uff09]+')


def _degree_letters(text):
    """(ตัวอักษรฐาน, ตัวคั่น n+1 ช่อง, ตำแหน่งตัวอักษรใน text) — สระอำนับเป็น า (นิคหิตที่แยกตัวถูกตัดทิ้งเป็นวรรณยุกต์)"""
    letters, seps, pos = [], [''], []
    for i, ch in enumerate(text):
        if _DEGREE_BASE_LETTER.match(ch):
            letters.append('\u0e32' if ch == '\u0e33' else ch.upper())
            pos.append(i)
            seps.append('')
        elif not _DEGREE_THAI_MARK.match(ch):
            seps[-1] += ch
    return letters, seps, pos


def _bracket_count(seps, chars):
    return sum(sep.count(c) for sep in seps for c in chars)


def degree_missing_brackets(page_text, expected, abstract=False):
    """ชื่อปริญญาที่ตัวอักษรตรงข้อมูลอนุมัติแต่ขาดวงเล็บ — คืน (ข้อความที่พิมพ์, [(วงเล็บ, คำที่อ้าง), ...]) · ไม่ขาด/ตัดสินไม่ได้ = None

    คำที่อ้างมาจากข้อมูลอนุมัติ: ขาด ")" = คำก่อนตำแหน่งนั้น · ขาด "(" = คำหลังตำแหน่งนั้น
    หาในส่วนที่บรรทัดชื่อปริญญาอยู่ได้เท่านั้น (degree_line_search_text — ไม่รวมโซนกรรมการ/ช่องประธานหลักสูตร)
    """
    want = soft(expected)
    w_letters, w_seps, w_pos = _degree_letters(want)
    w_open, w_close = _bracket_count(w_seps, _DEGREE_OPEN), _bracket_count(w_seps, _DEGREE_CLOSE)
    if not w_letters or not (w_open or w_close):
        return None
    text = "\n".join(line for line in (soft(raw) for raw in degree_line_search_text(page_text, abstract).splitlines())
                     if line)
    letters, seps, pos = _degree_letters(text)
    n = len(w_letters)
    first = None
    for k in range(len(letters) - n + 1):
        if letters[k:k + n] != w_letters:
            continue
        got = seps[k:k + n + 1]
        if _bracket_count(got, _DEGREE_OPEN) >= w_open and _bracket_count(got, _DEGREE_CLOSE) >= w_close:
            return None
        if first is None:
            first = (k, got)
    if first is None:
        return None
    k, got = first
    points = []
    for chars, label in ((_DEGREE_OPEN, "("), (_DEGREE_CLOSE, ")")):
        short = (w_open if label == "(" else w_close) - _bracket_count(got, chars)
        for i, (g, w) in enumerate(zip(got, w_seps)):
            lack = sum(w.count(c) for c in chars) - sum(g.count(c) for c in chars)
            while lack > 0 and short > 0:
                if label == ")" and i:
                    end = w_pos[i - 1] + 1
                    while end < len(want) and _DEGREE_THAI_MARK.match(want[end]):
                        end += 1
                    word = _DEGREE_WORD_SPLIT.split(want[:end].strip())[-1]
                elif label == "(" and i < n:
                    word = _DEGREE_WORD_SPLIT.split(want[w_pos[i]:].strip())[0]
                else:
                    word = ""
                if not word:
                    return None
                points.append((label, word, i))
                lack -= 1
                short -= 1
    if not points:
        return None
    points.sort(key=lambda p: (p[2], p[0] == ")"))
    start = text.count("\n", 0, pos[k])
    end = text.count("\n", 0, pos[k + n - 1])
    printed = soft(" ".join(text.split("\n")[start:end + 1]))
    return printed, [(label, word) for label, word, _i in points]


def degree_brackets_found(printed, points):
    """ที่พบ ของข้อชื่อปริญญาขาดวงเล็บ — ขาดวงเล็บปิด / เปิด / ทั้งคู่"""
    kinds = {label for label, _word in points}
    if kinds == {")"}:
        return f'ชื่อปริญญาขาดวงเล็บปิด ")": "{printed}"'
    if kinds == {"("}:
        return f'ชื่อปริญญาขาดวงเล็บเปิด "(": "{printed}"'
    return f'ชื่อปริญญาขาดวงเล็บ "( )": "{printed}"'


def degree_brackets_fix(points):
    """ขั้นตอนให้นักศึกษา บรรทัดละวงเล็บที่ขาด — [ "ให้เติม ")" หลัง "<คำ>"" ...] อ้างคำในข้อมูลอนุมัติ/คุณวุฒิที่พิมพ์"""
    return [f'ให้เติม ")" หลัง "{word}"' if label == ")" else f'ให้เติม "(" หน้า "{word}"' for label, word in points]


def _report_degree_brackets(rep, box, vloc, missing, expected_line):
    """แดง FORM.APPROVED_MATCH ข้อเดียวต่อหน้า: ชื่อปริญญาขาดวงเล็บ (อัปเดต 2.11) — missing = ผลของ degree_missing_brackets"""
    printed, points = missing
    rep.add_verification("ชื่อปริญญา", vloc, "fail", degree_brackets_found(printed, points))
    rep.add("RED", "front_matter", box,
            degree_brackets_found(printed, points),
            f'ต้องเป็น "{expected_line}"',
            "\n".join(degree_brackets_fix(points)), "FORM.APPROVED_MATCH")


def degree_abbr_expected(abbr):
    """บรรทัด "ควรเป็น" ของข้อชื่อปริญญาแบบย่อในบทคัดย่อ

    ถ้อยคำเดียวทุกตัวย่อ ไม่พูดถึง "สาขาในวงเล็บ" — เจ้าหน้าที่ (ก.ย. 2569) สองรอบ
      1. "ตัวย่อปริญญาบางอัน ไม่มีวงเล็บ ถ้าใส่ข้อความวงเล็บจะสับสนได้" (เล่มจริง M.C.T.M.
         ได้ "...ตามรูปแบบชื่อย่อและสาขาในวงเล็บ" นักศึกษาจะไปหาสาขามาใส่เอง)
      2. "ถ้าเป็นชื่อปริญญาอื่นๆ ที่มีวงเล็บละ ก็ให้ใช้รูปแบบนี้" — ค่าในเครื่องหมายคำพูดแสดง
         สาขาในวงเล็บครบอยู่แล้ว และเมื่อเล่มผิดที่ตัวปริญญา (M.Sc. แทน Ph.D., วศ.บ. แทน วศ.ม.)
         คำว่า "และสาขาในวงเล็บ" ชี้ให้ไปดูวงเล็บซึ่งถูกอยู่แล้ว
    """
    return f'ต้องเป็น "{abbr}" ตามรูปแบบชื่อย่อ'


# ---- ชื่อปริญญาแบบย่อต่างจากข้อมูลอนุมัติเฉพาะจุด/ช่องว่าง (อัปเดต 1.29 เจ้าของ "Yes, yellow" 14 ธ.ค. 2569) ----
# ตัวเทียบชื่อย่อ (norm) ไม่สนวรรคตอนและช่องว่าง "M. Sc. (…)" กับ "วท.ม (…)" (ขาดจุดท้าย) จึงผ่านเงียบ ๆ — ตอนนี้บอกเป็นข้อสังเกต
# สีเหลือง FORM.DEGREE_SPACING หน้าละข้อ ชี้ว่าต่างตรงไหน · ตัวที่นับ = อักษร/เลข/อักษรไทยทั้งหมด ที่เหลือ (จุด ช่องว่าง วงเล็บ) คือ
# "ตัวคั่น" ที่เทียบทีละช่อง · ช่องว่างที่ต่างระหว่างอักษรไทยสองตัวไม่นับ (การดึงข้อความไทยแทรก/ตัดช่องว่างเองได้ แนวเดียวกับ
# ชื่อเรื่อง 1.25.4)
_ABBR_LETTER = '[A-Za-z0-9\u0e01-\u0e5b]'
_ABBR_THAI = re.compile('[\u0e01-\u0e5b]')


def _abbr_separators(text):
    """(ตัวที่นับ, ตัวคั่น) — ตัวคั่นมีมากกว่าตัวที่นับหนึ่งช่อง (หน้าตัวแรก ระหว่างแต่ละตัว หลังตัวสุดท้าย)"""
    letters = re.findall(_ABBR_LETTER, text)
    return letters, re.split(_ABBR_LETTER, text)


def degree_abbr_punctuation_diffs(page_text, abbr, skip_missing_brackets=False):
    """(ที่พิมพ์, [จุดที่ต่าง]) ของบรรทัดชื่อปริญญาแบบย่อที่ตัวอักษรตรงข้อมูลอนุมัติแต่จุด/ช่องว่าง/วงเล็บต่าง — ไม่ต่าง = None

    หาจากส่วนที่บรรทัดชื่อปริญญาอยู่ได้ (degree_line_search_text) ทีละบรรทัด แล้วสองบรรทัดติดกัน (ห่อคำ) · มีที่ไหนพิมพ์ตรงทุกตัว
    = ไม่มีข้อ · หลายที่ต่าง เลือกบรรทัดที่สั้นที่สุด (บรรทัดชื่อปริญญา ไม่ใช่บรรทัดคุณวุฒิกรรมการ)
    skip_missing_brackets = วงเล็บที่ขาดมีข้อแดงของมันแล้ว (อัปเดต 2.11) — ไม่นับเป็นจุดที่ต่าง ที่เหลือ (จุด ช่องว่าง วงเล็บเกิน)
    ยังเป็นเหลืองตามเดิม
    """
    abbr = soft(abbr)
    letters, want_seps = _abbr_separators(abbr)
    if not letters:
        return None
    sep = f'[^A-Za-z0-9\u0e01-\u0e5b\n]*'
    pattern = re.compile(f'(?<!{_ABBR_LETTER})' + sep.join(map(re.escape, letters)) + f'(?!{_ABBR_LETTER})' + sep)
    lines = degree_line_search_text(page_text, abstract=True).splitlines()
    found = []
    for size in (1, 2):
        for start in range(len(lines) - size + 1):
            line = soft(" ".join(lines[start:start + size]))
            for m in pattern.finditer(line):
                body = m.group(0)
                tail = re.split(_ABBR_LETTER, body)[-1]
                body = body[:len(body) - len(tail)]
                # ตัวคั่นหลังตัวสุดท้าย (")" "." ) เทียบเท่าที่ข้อมูลอนุมัติมี ข้อความที่ตามมาไม่ใช่ของชื่อย่อ
                last = want_seps[-1]
                tail = last if tail.startswith(last) else tail.rstrip()
                printed = want_seps[0] + body + tail if want_seps[0] else body + tail
                if printed == abbr:
                    return None
                found.append((len(line), printed))
        if found:
            break
    if not found:
        return None
    printed = min(found)[1]
    got_letters, got_seps = _abbr_separators(printed)
    if got_letters != letters:
        return None
    diffs = []
    for i, (got, want) in enumerate(zip(got_seps, want_seps)):
        if skip_missing_brackets:
            for chars in (_DEGREE_OPEN, _DEGREE_CLOSE):
                lack = sum(want.count(c) for c in chars) - sum(got.count(c) for c in chars)
                for c in chars:
                    while lack > 0 and c in want:
                        want = want.replace(c, '', 1)
                        lack -= 1
        if got == want:
            continue
        before = letters[i - 1] if i else ''
        after = letters[i] if i < len(letters) else ''
        # คำที่อยู่หน้าจุดที่ต่าง (ตามข้อมูลอนุมัติ) — "M" / "M.Sc" / "วท.ม"
        head = abbr[:sum(len(s) for s in want_seps[:i]) + i]
        word = head.split(' ')[-1] if head else ''
        common = 0
        while common < min(len(got), len(want)) and got[common] == want[common]:
            common += 1
        anchor = word + want[:common]
        if got.replace(' ', '') == want.replace(' ', ''):
            # ช่องว่างล้วนระหว่างอักษรไทยสองตัว = ตัวดึงข้อความไทยแทรก/ตัดเอง ไม่นับ (มีจุด/วงเล็บอยู่ด้วยยังนับ)
            if _ABBR_THAI.match(before) and _ABBR_THAI.match(after) and not got.strip() and not want.strip():
                continue
            more = got.count(' ') > want.count(' ')
            diffs.append(f'เกินช่องว่างหลัง "{anchor}"' if more else f'ขาดช่องว่างหลัง "{anchor}"')
        elif got.replace('.', '') == want.replace('.', ''):
            more = got.count('.') > want.count('.')
            diffs.append(f'เกินจุดหลัง "{anchor}"' if more else f'ขาดจุดหลัง "{anchor}"')
        else:
            diffs.append(f'"{soft(word + got)}" ต้องเป็น "{soft(word + want)}"')
    return (printed, diffs) if diffs else None


def degree_abbr_punctuation_text(printed, diffs):
    """ที่พบ ของข้อชื่อปริญญาแบบย่อต่างเฉพาะจุด/ช่องว่าง (อัปเดต 1.29)"""
    points = " · ".join(diffs)
    return f'ชื่อปริญญาแบบย่อเขียนว่า "{printed}" ต่างจากข้อมูลอนุมัติเฉพาะจุด วงเล็บ หรือช่องว่าง: {points}'


def _looks_like_degree_line(line):
    """บรรทัดนี้หน้าตาเป็น "ชื่อปริญญาแบบย่อ" หรือไม่

    ใช้แยก "เล่มพิมพ์ชื่อปริญญาผิด" ออกจาก "เล่มไม่มีบรรทัดชื่อปริญญาเลย" ซึ่งวิธีแก้
    คนละอย่างกัน — ถ้าไม่แยก ระบบจะยกบรรทัดที่ใกล้เคียงที่สุดบนหน้ามาอ้างว่าเป็น
    ชื่อปริญญา (เคยได้บรรทัดชื่อ-รหัสนักศึกษา) แล้วเจ้าหน้าที่นึกว่าระบบอ่านเพี้ยน

    ชื่อปริญญาแบบเต็มก็นับ (เล่มจริง ก.ย. 2569 พิมพ์ "MASTER OF CLINICAL TROPICAL MEDICINE"
    ตรงบรรทัดที่ต้องเป็น "M.C.T.M.") — มีบรรทัดปริญญาอยู่ แค่เขียนผิดรูป ต้องยกมาบอกว่าเล่มเขียน
    ว่าอะไร ไม่ใช่บอกว่า "ไม่พบบรรทัด" ซึ่งทำให้นักศึกษาไปเพิ่มบรรทัดใหม่ซ้อนอีกบรรทัด
    """
    text = soft(line)
    return bool(text) and bool(_ABS_DEGREE_HEAD.match(text)
                               or _DEGREE_ABBR_TOKEN.search(text)
                               or _FULL_DEGREE_NAME.search(text))


# "DEGREE OF" นำหน้า และระดับที่สะกดผิด ("DOCTORAL OF") ก็ยังเป็นบรรทัดชื่อปริญญา — เล่มจริง (อัปเดต 1.8.2 28 ต.ค. 2569)
# พิมพ์ "DEGREE OF DOCTORAL OF APPLIED THAI TRADITIONAL MEDICINE" ตรงบรรทัดที่ต้องเป็น "D.ATM." แล้วได้ "ไม่พบบรรทัด"
_FULL_DEGREE_NAME = re.compile(
    r'^\s*(?:DEGREE\s+OF\s+)?(?:MASTER|DOCTOR|BACHELOR)[A-Z]*\s+OF\s+\S|มหาบัณฑิต|ดุษฎีบัณฑิต', re.I)


def _degree_search_text(page_text, abstract=False):
    """ตัดโซนรายชื่อกรรมการทิ้งก่อนหาบรรทัดชื่อปริญญา

    คุณวุฒิใต้ชื่อกรรมการเขียนด้วยตัวย่อชุดเดียวกับชื่อปริญญา และมักมีสาขาในวงเล็บครบ
    ตัวกรอง "วงเล็บครบ" ข้างล่างจึงเลือกบรรทัดของกรรมการแทนบรรทัดปริญญาจริง โดยเฉพาะ
    เล่มที่บรรทัดปริญญาลืมปิดวงเล็บ (เจอในเล่มจริง: "for the degree of Doctor of
    Philosophy (Logistics and Engineering Management" ไม่มีวงเล็บปิด) ผลคือรายงาน
    ฟ้องว่าชื่อปริญญาในเล่มเขียนว่า "LIANGROKAPART, Ph.D., THANANYA WASUSRI, Ph.D."
    ซึ่งเป็นชื่ออาจารย์ ไม่ใช่ชื่อปริญญา
    """
    text = page_text or ""
    # กฎแยกตามชนิดหน้า ไม่เดาจากหน้าตาข้อความ: หน้าบทคัดย่อ (abstract=True) ไม่มีเส้นลงนามเลย
    # เส้นประ "………" บนหน้านี้เป็นเศษใต้ชื่อเรื่อง (เล่มจริง ต.ค. 2569 ทำให้หยุดค้นก่อนบรรทัด
    # "ส.ม." แล้วฟ้องผิดว่าไม่พบ) จึงไม่ใช่จุดตัด — โซนกรรมการของหน้านี้ตัดด้วยหัวข้อ
    # "คณะกรรมการที่ปรึกษา/ADVISORY COMMITTEE" เท่านั้น · เส้นประใต้ชื่อเรื่องฟ้องแยกเอง
    # (_report_abstract_title_dots) · หน้าลงนาม/หน้าปกใช้เส้นประเป็นจุดตัดตามเดิม
    # หน้าลงนาม (อัปเดต 1.11.1 เล่มจริง 25 พ.ย. 2569): เส้นประที่อยู่ "ก่อน" บรรทัดวันที่สอบหรือหัวข้อคณะกรรมการ เป็นเศษ template
    # ใต้ชื่อเรื่อง ไม่ใช่ช่องลงนาม (ช่องลงนามอยู่ใต้สองอย่างนี้เสมอ) — เดิมหยุดค้นที่เส้นประนั้น บรรทัด "ปริญญา..." หลุดออกจาก
    # โซนค้น แล้วระบบยกบรรทัดชื่อเรื่องมาฟ้องแดงว่าเป็นชื่อปริญญาทั้งสองหน้า · หน้าปกไม่มีทั้งสองอย่าง จึงหยุดที่เส้นประเหมือนเดิม
    matches = list(_DEGREE_SEARCH_STOP.finditer(text))
    stop = None
    for m in matches:
        if _DOT_LEADER_LINE.match(m.group(0)) and (abstract or _signature_block_follows(text, m.end(), matches)):
            continue
        stop = m
        break
    head = text[:stop.start()] if stop else text
    return head if soft(head) else text


def _signature_block_follows(text, pos, stops):
    """หลังตำแหน่ง pos ยังมีบรรทัดวันที่สอบหรือหัวข้อคณะกรรมการ — เส้นประก่อนหน้านั้นจึงยังไม่ใช่โซนลงนาม"""
    if any(m.start() >= pos and not _DOT_LEADER_LINE.match(m.group(0)) for m in stops):
        return True
    return any(_EXAM_DATE_LINE.match(soft(line)) for line in text[pos:].splitlines())


# บรรทัดวันที่สอบบนหน้าลงนามตาม template: ต่อจากบรรทัดชื่อปริญญาเสมอ และขึ้นต้นด้วย "on" (อังกฤษ)
# หรือ "วันที่" (ไทย) — ดูแค่คำขึ้นต้น ไม่ดูรูปแบบวันที่ เล่มเขียนวันที่แบบไหนก็แยกได้
_EXAM_DATE_LINE = re.compile(r'^(?:on\b|(?:เมื่อ|ณ)?\s*วันที่)', re.I)


# บรรทัด template ที่ตามหลังชื่อปริญญาบนหน้าปก ไม่ใช่ส่วนของชื่อปริญญา (เล่มจริง 31 ต.ค. 2569 ยกทั้งสามบรรทัดมาอ้างว่าเป็นชื่อปริญญา)
_DEGREE_LINE_TAIL = tuple(norm(words) for words in ("FACULTY OF GRADUATE STUDIES", "MAHIDOL UNIVERSITY",
                                                    "บัณฑิตวิทยาลัย", "มหาวิทยาลัยมหิดล"))


def closest_degree_line(page_text, expected, abstract=False):
    """หาข้อความชื่อปริญญาบนหน้านั้น รองรับกรณีถูกตัดขึ้นหลายบรรทัด

    ชื่อปริญญาบนหน้าปกมักถูกตัดเป็น 2-3 บรรทัด ได้หลายแบบ เช่น
      "MASTER OF SCIENCE" / "(INFORMATION TECHNOLOGY MANAGEMENT)"   (ขึ้นบรรทัดตรงวงเล็บ)
      "MASTER OF SCIENCE (WELL-BEING AND" / "SUSTAINABILITY)"        (วงเล็บเปิดค้าง)
    จึงสร้างตัวเลือกจาก "หน้าต่างบรรทัดต่อเนื่อง 1-3 บรรทัด" รอบบรรทัดที่มีคำบ่งชี้
    แล้วเลือกอันที่ใกล้เคียงข้อมูลอนุมัติที่สุด (เล่มไทยต้องมีคำบ่งชี้ไทยด้วย)
    """
    page_text = _degree_search_text(page_text, abstract)
    lines = [soft(line) for line in (page_text or '').splitlines() if soft(line)]
    markers = ('DEGREE', 'MASTER', 'DOCTOR', 'BACHELOR', 'MENG', 'MSC', 'PHD',
               norm('ปริญญา'), norm('มหาบัณฑิต'), norm('ดุษฎีบัณฑิต'))
    candidates = []
    for k, line in enumerate(lines):
        if not any(marker in norm(line) for marker in markers):
            continue
        for span in (1, 2, 3):
            if k + span > len(lines):
                break
            # บรรทัดวันที่สอบ ("on ..." / "วันที่ ...") ตามหลังบรรทัดปริญญาบนหน้าลงนามเสมอ (template)
            # ไม่ใช่ส่วนของชื่อปริญญา — เล่มจริง ต.ค. 2569 ได้ชื่อปริญญา "Doctor of ...
            # on 30 <เดือน>, <ปี>" (ต่อบรรทัดวันที่เข้ามา) แล้วเจ้าหน้าที่อ่านไม่ออกว่าผิดเรื่องปริญญา
            # หรือวันที่ (เจ้าหน้าที่ทัก 19 ต.ค. 2569)
            if span > 1 and (_EXAM_DATE_LINE.match(lines[k + span - 1])
                             or norm(lines[k + span - 1]).startswith(_DEGREE_LINE_TAIL)):
                break
            candidates.append(' '.join(lines[k:k + span]))
    if not candidates:
        return closest_text_line(page_text, expected)
    # ชื่อปริญญามีสาขาในวงเล็บเสมอ — ถ้ามีตัวเลือกที่วงเล็บครบให้ใช้ชุดนั้นก่อน
    balanced = [line for line in candidates if '(' in line and ')' in line]
    if balanced:
        candidates = balanced
    target = norm(expected)
    best = max(candidates,
               key=lambda line: difflib.SequenceMatcher(None, target, norm(line)).ratio())
    return _strip_degree_lead_in(best, abstract)


# คำนำหน้าชื่อปริญญาในประโยค template ของหน้าลงนาม — ไม่ใช่ส่วนหนึ่งของชื่อปริญญา
# ถ้าไม่ตัดออก ข้อความที่ยกมาจะเป็น "for the degree of Doctor of Philosophy (..."
# แล้วเจ้าหน้าที่ต้องไล่เทียบเองว่าต่างจากข้อมูลอนุมัติตรงไหน
_DEGREE_LEAD_IN = re.compile(
    r'^\s*(?:for\s+the\s+degree\s+of|เพื่อรับปริญญา|ปริญญา)\s*', re.I)
# หน้าปกตัดบรรทัดประโยคของ template ตรงไหนก็ได้ จึงตัดได้ทุกหางของประโยค (อัปเดต 1.8.3 — เล่มจริงได้ข้อ
# 'เขียนว่า "OF THE REQUIREMENTS FOR THE DEGREE OF Health Social Sciences"' ทั้งที่ชื่อปริญญาจริงคือ "Health Social Sciences")
# บทคัดย่อไม่มีประโยคนี้ใน template — "DEGREE OF DOCTORAL OF …" บนบทคัดย่อคือสิ่งที่นักศึกษาพิมพ์ ต้องยกมาครบ
_DEGREE_SENTENCE_LEAD_IN = re.compile(
    r'^\s*(?:(?:' + '|'.join(_DEGREE_SENTENCE_OPENERS).replace(' ', r'\s+') + r')\s+)?(?:'
    + '|'.join(tail.replace(' ', r'\s+') for tail in _sentence_tails(_DEGREE_SENTENCE_EN))
    + r')\s*', re.I)


def _strip_degree_lead_in(line, abstract=False):
    text = _DEGREE_LEAD_IN.sub('', soft(line)).strip()
    return text if abstract else _DEGREE_SENTENCE_LEAD_IN.sub('', text).strip()


def compare_values(actual, expected, rule_name):
    """Apply one centrally configured matching policy to two visible values."""
    rule = MATCH_RULES[rule_name]
    dashes = rule.get('dash_sensitive', False)
    actual, expected = soft(actual), soft(expected)
    # ขีดต่างแบบไม่นับเป็นความต่าง (fold_dashes) แต่ค่าที่ส่งกลับยังเป็นข้อความตามที่เล่มพิมพ์
    if rule['case_sensitive'] and fold_dashes(actual) == fold_dashes(expected):
        return {'status': 'exact', 'actual': actual, 'score': 1.0}
    if rule['case_sensitive']:
        if fold_dashes(actual).casefold() == fold_dashes(expected).casefold():
            return {'status': 'case', 'actual': actual, 'score': 1.0}
        if actual == expected:
            return {'status': 'exact', 'actual': actual, 'score': 1.0}
        if actual.casefold() == expected.casefold():
            return {'status': 'case', 'actual': actual, 'score': 1.0}
        # ภาษาไทยไม่มีตัวพิมพ์เล็ก-ใหญ่ และการดึงข้อความ PDF เรียงสระ/วรรณยุกต์เพี้ยนได้
        # จึงเทียบด้วยตัวเทียบที่เรียงตัวเล็กบน/ล่างให้ก่อน แต่ยังสะกดตรงทุกตัว (spelling_key)
        if re.search(r'[ก-๙]', expected) and same_spelling(actual, expected, dashes):
            return {'status': 'exact', 'actual': actual, 'score': 1.0}
    elif same_spelling(actual, expected, dashes):
        return {'status': 'exact', 'actual': actual, 'score': 1.0}
    if marks_only_difference(actual, expected):
        # ตัวอักษรครบทุกตัว ต่างเฉพาะวรรณยุกต์/สระบน-ล่าง/การันต์ หรือ ำ กับ า = สะกดผิด เป็นแดงเหมือนสะกดผิดอื่น
        # (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) ให้เป็น typo เสมอแม้คำสั้น ("บทนา") ข้อความจึงชี้จุดต่างให้ด้วย
        # marks_only บอกกฎปลายทางว่าถ้าฟอนต์ของเล่มเพี้ยน ตัวเล็กพวกนี้อาจเป็นระบบอ่านผิด (ดู Report.add)
        score = difflib.SequenceMatcher(None, _spelling_units(expected), _spelling_units(actual)).ratio()
        return {'status': 'typo', 'actual': actual, 'score': score, 'marks_only': True}
    score = difflib.SequenceMatcher(None, norm(expected), norm(actual)).ratio()
    status = 'typo' if score >= rule['typo_threshold'] else 'mismatch'
    if dashes:
        # บอก mismatch_detail ให้ชี้ขีดที่เกิน/ขาดด้วย (อัปเดต 2.4)
        return {'status': status, 'actual': actual, 'score': score, 'dashes': True}
    return {'status': status, 'actual': actual, 'score': score}


_LINE_END_HYPHEN = re.compile(r'([A-Za-z]+)-[ \t]*\n[ \t]*([A-Za-z]+)')


def join_line_end_hyphens(page_text, expected):
    """ต่อคำที่ตัดด้วยขีดท้ายบรรทัด ("IN-" / "TERACTIVE" → "INTERACTIVE") — เล่มจริง 5 พ.ย. 2569 จัดชื่อเรื่องแบบตัดคำอัตโนมัติ

    ขีดที่ข้อมูลอนุมัติมีอยู่แล้ว ("UPPER-LIMB") คงไว้แม้อยู่ท้ายบรรทัด — ตัดสินทีละจุดจากข้อมูลอนุมัติ ไม่ใช่ทิ้งขีดท้ายบรรทัดทุกตัว
    """
    want = re.sub(r'\s+', '', (expected or '').upper())

    def join(match):
        left, right = match.group(1), match.group(2)
        kept = f'{left}-{right}'
        return kept if kept.upper() in want else left + right
    return _LINE_END_HYPHEN.sub(join, page_text or '')


def compare_reference_text(page_text, expected, rule_name, degree_line=False, abstract=False):
    """Find the relevant PDF line, then classify exact/case/typo/mismatch.

    degree_line=True ค้นเฉพาะส่วนที่บรรทัดชื่อปริญญาอยู่ได้ (degree_line_search_text) — การค้น
    ทั้งหน้าเอาทุกบรรทัดมาต่อกัน ตัวย่อสั้นอย่าง "M.C.T.M." (norm แล้ว "MCTM") จึงไปเจอใน
    รหัสนักศึกษา "6700000 TMCT/M" หรือคุณวุฒิกรรมการ แล้วตอบว่า exact ทั้งที่เล่มพิมพ์ผิดเป็น
    "M.Sc." (เจอตอนเพิ่ม M.C.T.M. ก.ย. 2569)
    """
    rule = MATCH_RULES[rule_name]
    dashes = rule.get('dash_sensitive', False)
    page_text = _without_running_head(page_text)
    if rule_name == 'title':
        page_text = join_line_end_hyphens(page_text, expected)
    elif dashes:
        # ชื่อนักศึกษา: ขีดนับเป็นตัวอักษร (อัปเดต 2.4) — ขีดท้ายบรรทัดจากการตัดคำที่ต่อแล้วตรงระบบไม่นับ
        page_text = join_line_end_hyphens(fold_dashes(page_text), fold_dashes(expected))
    if degree_line:
        page_text = degree_line_search_text(page_text, abstract)
    if not rule['case_sensitive'] and spelled_in(expected, page_text, dashes):
        return {'status': 'exact', 'actual': soft(expected), 'score': 1.0}
    matched, reason = exact_reference_status(page_text, expected, dashes)
    if matched:
        return {'status': 'exact', 'actual': soft(expected), 'score': 1.0}
    actual = closest_degree_line(page_text, expected, abstract) if degree_line else closest_text_line(page_text, expected)
    compared = compare_values(actual, expected, rule_name)
    if reason == 'case':
        compared['status'] = 'case'
    return compared


# "ตัวอักษรที่คนมองเห็นหนึ่งตัว" ของภาษาไทย = พยัญชนะพร้อมสระบน/ล่างและวรรณยุกต์ของมัน
# (สระหน้าอย่าง เ แ โ ใ ไ พิมพ์ก่อนพยัญชนะ จึงนับรวมไปข้างหน้าด้วย)
_TH_ABOVE_BELOW = 'ัิ-ฺ็-๎'
_TH_LEAD_VOWEL = 'เ-ไ'
_GRAPHEME = re.compile(
    rf'[{_TH_LEAD_VOWEL}]?[^{_TH_ABOVE_BELOW}][{_TH_ABOVE_BELOW}]*'
    rf'|[{_TH_ABOVE_BELOW}]+')


def _graphemes(text):
    """แยกข้อความเป็นตัวอักษรที่คนมองเห็น ไม่ใช่ code point ทีละตัว

    ถ้าไล่ทีละ code point ตัวชี้จุดต่างจะตัดกลางพยางค์ไทย เล่มจริงที่ชื่อเรื่องขาดคำว่า
    "กีฬา" เคยรายงานว่า ขาด "ีฬาก" (สระอียกไปไว้หน้า และลาก ก ของคำถัดไปมาด้วย)
    ซึ่งอ่านไม่ออกว่าต้องเติมอะไร
    """
    return _GRAPHEME.findall(text or "")


# ---------- ชี้จุดต่าง + บอกวิธีแก้ ----------
# สระอำ (ำ) ผู้อ่านเห็นเป็นตัวเดียวกับพยัญชนะที่มันตามหลัง (นำ น้ำ จำ) แต่ _graphemes ข้างบนนับ ำ
# เป็นตัวอักษรอีกตัว จุดต่างที่เกี่ยวกับ ำ จึงอ่านออกมาเป็น 'ขาด "ำ"' ลอย ๆ ที่ไม่รู้ว่าอยู่ตรงไหน
# ชุดนี้ใช้เฉพาะตอนอธิบายจุดต่าง (ไม่แตะ _graphemes ที่ _closest_run ใช้อยู่)
_DISPLAY_GRAPHEME = re.compile(
    rf'[{_TH_LEAD_VOWEL}]?[^{_TH_ABOVE_BELOW}ำ][{_TH_ABOVE_BELOW}]*ำ?[{_TH_ABOVE_BELOW}]*'
    rf'|[{_TH_ABOVE_BELOW}ำ]+')
# ตัวที่ขึ้นต้นคำไม่ได้ — ถ้าจุดอ้างอิงเริ่มที่ตัวพวกนี้ แปลว่าตัดกลางคำ ให้ถอยไปอีกตัว
_NOT_A_WORD_START = re.compile(rf'^[ะาๆฯำ{_TH_ABOVE_BELOW}]')
_LEAD_VOWEL_START = re.compile(rf'^[{_TH_LEAD_VOWEL}]')
# อักษรต่ำเดี่ยวที่ ห นำได้ (หง หญ หน หม หย หร หล หว)
_LED_BY_HO = "งญนมยรลว"

# text = จุดต่างเป็นประโยคบอกเล่า (ต่อท้าย "ที่พบ" บนการ์ด)
# steps = วิธีแก้เป็นคำสั่งทีละบรรทัด ("ให้ลบ ... ออก") ที่ข้อความสรุปส่งนักศึกษาใช้
# marks_only = ตัวอักษรครบทุกตัว ต่างเฉพาะวรรณยุกต์/สระบน-ล่าง/การันต์/ำ (ดู marks_only_difference)
DiffAnalysis = namedtuple('DiffAnalysis', 'text steps marks_only', defaults=(False,))
_NO_DIFF = DiffAnalysis('', ())
# kind = delete / insert / replace / space_extra (ก้อนที่รวมหลายจุด = chunk) · pos, end = ตำแหน่งใน graphemes
# ของข้อความที่พบ · lo, hi = ช่วงที่ข้อความบอกวิธีแก้ยกมาอ้าง (ใช้เฉพาะช่องว่างเกิน ที่ต้องยกคำรอบ ๆ มาชี้)
# small = รวมมาจากจุดต่างเล็ก ๆ (ไม่เกินสองตัว) หลายจุดในคำเดียวกัน — บอกวิธีแก้แบบยกคำรอบข้างมาทั้งก้อน (typo_step)
_Edit = namedtuple('_Edit', 'kind got want pos end order lo hi small', defaults=(None, None, False))
# จุดต่างเกินนี้แปลว่าต่างกันมากจนไล่ทีละจุดไม่ช่วย ให้ดูข้อความที่ถูกต้องแทน
_MAX_STEPS = 6
# ความยาวของ "ตัวอ้างอิงตำแหน่ง" (กี่ตัวอักษรที่คนมองเห็น) — เริ่มสั้นแล้วยืดจนไม่ซ้ำกับที่อื่น
_ANCHOR_MIN, _ANCHOR_MAX = 4, 12


def _display_graphemes(text):
    out = []
    for grapheme in _DISPLAY_GRAPHEME.findall(text or ""):
        # ช่องว่างที่มีวรรณยุกต์/สระลอยตามหลัง (ข้อความที่สระหลุดจากพยัญชนะ) ไม่ใช่ตัวอักษรตัวเดียว
        if len(grapheme) > 1 and grapheme[0].isspace():
            out += [grapheme[0], grapheme[1:]]
        else:
            out.append(grapheme)
    return out


def _is_latin(unit):
    return bool(unit) and unit[0].isascii() and unit[0].isalnum()


def _grow_to_latin_words(fa, ea, fi, ei, lo, hi, lo2, hi2):
    """ขยายจุดต่างให้ครอบคำอังกฤษทั้งคำเมื่อไปแตะกลางคำ (ผู้อ่านเห็นคำ ไม่ใช่ตัวอักษรเดี่ยว)

    ได้ 'ต่างที่ "Recogniton" ต้องเป็น "Recognition"' แทน 'ขาด "i"' คำต้องติดกันจริงในต้นฉบับ
    (ไม่ข้ามช่องว่าง) ไม่งั้นคำถัดไปจะถูกกลืนเข้ามาด้วย
    """
    def starts_latin():
        return (lo < hi and _is_latin(fa[lo])) or (lo2 < hi2 and _is_latin(ea[lo2]))

    def ends_latin():
        return (lo < hi and _is_latin(fa[hi - 1])) or (lo2 < hi2 and _is_latin(ea[hi2 - 1]))

    while (lo > 0 and lo2 > 0 and starts_latin()
           and fi[lo] - fi[lo - 1] == 1 and ei[lo2] - ei[lo2 - 1] == 1
           and _is_latin(fa[lo - 1]) and _is_latin(ea[lo2 - 1])):
        lo, lo2 = lo - 1, lo2 - 1
    while (hi < len(fa) and hi2 < len(ea) and ends_latin()
           and fi[hi] - fi[hi - 1] == 1 and ei[hi2] - ei[hi2 - 1] == 1
           and _is_latin(fa[hi]) and _is_latin(ea[hi2])):
        hi, hi2 = hi + 1, hi2 + 1
    return lo, hi, lo2, hi2


def _grow_to_syllables(fa, ea, lo, hi, lo2, hi2):
    """ขยายจุดต่างไม่ให้เริ่มที่สระลอย ๆ ("าร") หรือจบที่พยางค์ที่ยังขาดตัวสะกด ("บั")

    ตัวที่ขยายไปครอบต้องตรงกันทั้งสองฝั่ง (อยู่ในช่วงที่ข้อความเหมือนกัน) ไม่ใช่การเดาเพิ่ม
    """
    def starts_bad():
        return ((lo < hi and _NOT_A_WORD_START.match(fa[lo]))
                or (lo2 < hi2 and _NOT_A_WORD_START.match(ea[lo2])))

    def ends_bad():
        return ((lo < hi and _needs_next(fa[hi - 1]))
                or (lo2 < hi2 and _needs_next(ea[hi2 - 1])))

    while lo > 0 and lo2 > 0 and starts_bad() and fa[lo - 1] == ea[lo2 - 1]:
        lo, lo2 = lo - 1, lo2 - 1
    while hi < len(fa) and hi2 < len(ea) and ends_bad() and fa[hi] == ea[hi2]:
        hi, hi2 = hi + 1, hi2 + 1
    return lo, hi, lo2, hi2


# ตัวอ้างอิงรอบข้างที่จบที่พยางค์หน้าของคำ (กระ ประ) ยืดไปถึงรอยต่อคำได้ไม่เกินกี่ตัว
_ANCHOR_WORD_REACH = 4


def _at_word_edge(seq, i):
    """ตำแหน่ง i ของลำดับตัวอักษรที่คนมองเห็นเป็นรอยต่อคำที่มองเห็นได้โดยไม่ต้องมีพจนานุกรม

    ต้น/ท้ายข้อความ · ช่องว่าง · ต้นพยางค์ที่ขึ้นด้วยสระหน้า (เ แ โ ใ ไ ซึ่งเริ่มพยางค์ใหม่เสมอ) · รอยต่ออักษรไทยกับอังกฤษ
    """
    if i <= 0 or i >= len(seq) or not seq[i].strip() or not seq[i - 1].strip():
        return True
    return bool(_LEAD_VOWEL_START.match(seq[i])) or _is_latin(seq[i]) != _is_latin(seq[i - 1])


def _thai_island(fa, fi, start, stop):
    """ข้อความเหมือนที่คั่นระหว่างจุดต่างสองจุด [start, stop) เป็นแค่ตัวเดียวกลางคำไทยไหม

    เล่มจริงเขียน "สมองด้วยเกมกระดาน" อนุมัติ "สมองโดยใช้เกมกระดาน" ตัวเทียบจับ "ย" ตัวเดียวที่บังเอิญตรงกัน
    แล้วแตกเป็น 'ต่างที่ "ด้ว" ต้องเป็น "โด" และ ขาด "ใช้"' ซึ่งตัดกลางคำ — ตัวเดียวที่คั่นอยู่แบบนี้ไม่ใช่ข้อความที่
    ตรงกันจริง ให้รวมสองจุดเป็นจุดเดียว 'ต่างที่ "ด้วย" ต้องเป็น "โดยใช้"' (อัปเดต 1.6.1 เจ้าของยืนยัน 26 ต.ค. 2569)
    ไม่รวมข้ามช่องว่าง (เป็นรอยต่อคำจริง) · ตัวที่คั่นและตัวสองข้างต้องเป็นอักษรไทย (อังกฤษมีตัวรวมเป็นคำของตัวเองแล้ว)
    · ตัวที่คั่นขึ้นด้วยสระหน้าไม่รวม เพราะสระหน้าเริ่มพยางค์ใหม่เสมอ ("กัช|แอ|พลิ" เป็นสองจุดจริง)
    """
    if stop - start != 1 or not (0 < start < len(fa)) or stop >= len(fa):
        return False
    if fi[start] - fi[start - 1] > 1 or fi[stop] - fi[stop - 1] > 1:
        return False
    if _LEAD_VOWEL_START.match(fa[start]):
        return False
    return all(_THAI_LETTER.search(fa[k]) for k in (start - 1, start, stop))


def _extra_gaps(fa, ea, fi, ei, i1, i2, j1):
    """ช่องว่างที่เล่มมีแต่ข้อมูลอนุมัติไม่มี ระหว่างอักษรไทยสองตัวในช่วงที่ข้อความตรงกัน

    ภาษาไทยไม่เว้นวรรคระหว่างคำ ช่องว่างกลางข้อความไทยที่ข้อมูลอนุมัติไม่มีจึงเป็นช่องว่างที่
    พิมพ์เกินจริง คืน index (ในลำดับที่ตัดช่องว่างทิ้ง) ของตัวที่อยู่หลังช่องว่าง
    """
    out = []
    for k in range(1, i2 - i1):
        p, q = i1 + k, j1 + k
        if (fi[p] - fi[p - 1] > 1 and ei[q] - ei[q - 1] == 1
                and _THAI_LETTER.search(fa[p - 1]) and _THAI_LETTER.search(fa[p])
                # ช่องว่างกลางพยางค์ ("กีฬ า") ผู้พิมพ์ไม่เคาะแบบนั้น เป็นช่องว่างที่ระบบอ่านเอง จึงไม่บอก
                and not _NOT_A_WORD_START.match(fa[p]) and not _needs_next(fa[p - 1])):
            out.append(p)
    return out


def _thai_edits(found_s, expected_s, spaces):
    """จุดแก้ของข้อความที่มีอักษรไทย: (graphemes ของข้อความที่พบ, รายการจุดแก้) หรือ None

    เทียบ "ตัวอักษรที่คนมองเห็น" โดยตัดช่องว่างทิ้งก่อน เพราะภาษาไทยไม่เว้นวรรคระหว่างคำ
    ช่องว่างที่ติดมาจึงเป็นเรื่องของการขึ้นบรรทัดใหม่ ไม่ใช่ความต่างของข้อความ (เล่มจริง
    ชื่อเรื่องไทยถูกตัดเป็นสองสามบรรทัด จุดตัดทุกจุดเคยกลายเป็นจุดต่างที่มองไม่เห็นว่าคืออะไร)

    spaces=True เปิดให้บอกช่องว่างที่ "เกินจริง" ระหว่างอักษรไทยด้วย (เจ้าหน้าที่สั่ง 6 ต.ค. 2569)
    ผู้เรียกต้องเป็นฝ่ายที่รู้ว่ารอยตัดบรรทัดไม่ได้ถูกต่อด้วยช่องว่าง (ดู _join_wrapped)
    """
    fg, eg = _display_graphemes(found_s), _display_graphemes(expected_s)
    fi = [i for i, g in enumerate(fg) if g.strip()]
    ei = [i for i, g in enumerate(eg) if g.strip()]
    fa, ea = [fg[i].upper() for i in fi], [eg[i].upper() for i in ei]
    matcher = difflib.SequenceMatcher(None, fa, ea, autojunk=False)
    if matcher.ratio() < 0.5:
        return None

    def grow(core):
        return _grow_to_syllables(fa, ea, *_grow_to_latin_words(fa, ea, fi, ei, *core))

    cores, spans, gaps, pieces = [], [], [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            if spaces:
                gaps += _extra_gaps(fa, ea, fi, ei, i1, i2, j1)
            continue
        core = (i1, i2, j1, j2)
        span = grow(core)
        # ขนาดของจุดต่างจริงแต่ละจุดที่รวมอยู่ในก้อนนี้ (ดู small ของ _Edit)
        piece = [max(i2 - i1, j2 - j1)]
        # จุดต่างสองจุดที่ขยายแล้วชนกัน ต้องรวมที่ "แกน" (ส่วนที่ต่างจริง + ข้อความเหมือนที่คั่นอยู่) แล้วขยายใหม่
        # ห้ามรวมปลายของแต่ละฝั่งแยกกัน: ขยายของจุดแรกอาจกลืนแกนของจุดหลังไปครึ่งหนึ่ง ปลายสองฝั่งจึงไม่
        # สอดคล้องกัน (เล่มจริงลักษณะ "vaccine ne booster" เคยทำให้ "ne" ที่เกินมาหายไปจากรายงานเงียบ ๆ)
        while spans and (span[0] <= spans[-1][1] or _thai_island(fa, fi, spans[-1][1], span[0])):
            prev = cores.pop()
            spans.pop()
            piece = pieces.pop() + piece
            core = (prev[0], core[1], prev[2], core[3])
            span = grow(core)
        cores.append(core)
        spans.append(span)
        pieces.append(piece)
    edits = []
    for (lo, hi, lo2, hi2), piece in zip(spans, pieces):
        got = ''.join(fg[fi[lo]:fi[hi - 1] + 1]) if lo < hi else ''
        want = ''.join(eg[ei[lo2]:ei[hi2 - 1] + 1]) if lo2 < hi2 else ''
        if lo < hi:
            pos, end = fi[lo], fi[hi - 1] + 1
        else:
            pos = fi[lo - 1] + 1 if lo > 0 else 0
            end = pos
        kind = 'replace' if got and want else ('delete' if got else 'insert')
        # จุดต่างเล็ก ๆ หลายจุดที่รวมเป็นคำเดียว ("ด้ว"→"โด" + ขาด "ใช้" = "ด้วย"→"โดยใช้") บอกวิธีแก้แบบยกคำรอบข้าง
        # เหมือนตอนที่แต่ละจุดยังแยกกัน (เจ้าของยืนยัน 26 ต.ค. 2569: 'ให้แก้ "สมองด้วยเกมกระดาน" เป็น "สมองโดยใช้เกมกระดาน"')
        # — ใช้เฉพาะทางสำรองตั้งแต่ 2.0: มีตัวตัดคำได้ 'ให้แก้ "ด้วย" เป็น "โดยใช้"' (เจ้าของ "รับแบบใหม่" 17 ธ.ค. 2569)
        small = len(piece) > 1 and max(piece) <= 2
        edits.append(_Edit(kind, got, want, pos, end, lo, small=small))
    for p in gaps:
        # คำรอบช่องว่างที่ยกมาบอก ไม่ให้ขึ้นต้นด้วยสระลอย ๆ หรือจบกลางพยางค์ (เหมือนตัวอ้างอิงตำแหน่ง)
        # และไม่ข้ามช่องว่างอื่น: ลบช่องว่างแรกไปแล้ว ข้อความที่อีกข้อยกมาอ้างซึ่งมีช่องว่างนั้นอยู่ก็หาไม่เจอ
        gap_start, gap_end = fi[p - 1] + 1, fi[p]
        lo = _snap_anchor_start(fg, fi[max(0, p - 5)])
        hi = _snap_anchor_end(fg, fi[min(len(fi) - 1, p + 4)] + 1)
        lo = max([lo] + [k + 1 for k in range(lo, gap_start) if not fg[k].strip()])
        hi = min([hi] + [k for k in range(gap_end, hi) if not fg[k].strip()])
        edits.append(_Edit('space_extra', ''.join(fg[lo:gap_start]), ''.join(fg[gap_end:hi]),
                           gap_start, gap_end, p, lo, hi))
    edits.sort(key=lambda e: (e.order, e.pos))
    return fg, edits


def _edit_phrase(edit):
    """จุดแก้หนึ่งจุดเป็นประโยคบอกเล่า — คำเชื่อมของแต่ละแบบไม่เหมือนกัน ต่อท้ายประโยคได้เลย"""
    if edit.kind == 'insert':
        return f'ขาด "{edit.want}"'
    if edit.kind == 'delete':
        return f'มี "{edit.got}" เกินมา'
    if edit.kind == 'space_extra':
        return f'มีช่องว่างเกินระหว่าง "{edit.got}" กับ "{edit.want}"'
    return f'ต่างที่ "{edit.got}" ต้องเป็น "{edit.want}"'


def _needs_next(grapheme):
    """พยางค์ที่ยังไม่จบ — ต้องมีตัวสะกด/ตัวตามอยู่ถัดไป (ไม้หันอากาศ ัเ หรือ เ-ีย เ-ือ)"""
    return 'ั' in grapheme or (grapheme[:1] == 'เ' and ('ี' in grapheme or 'ื' in grapheme))


def _snap_anchor_start(fg, start):
    """ขยับจุดเริ่มของตัวอ้างอิงตำแหน่งไม่ให้ตัดกลางคำจนอ่านไม่ออก

    ภาษาไทยไม่มีรอยต่อระหว่างคำให้ยึด จึงทำได้เท่าที่เดาจากตัวอักษร: ห้ามขึ้นต้นด้วยตัวที่เริ่มคำไม่ได้
    (ะ า ๆ) หรือตัวสะกดของพยางค์ก่อนหน้า (บั|ณ) และถ้ามีสระหน้า (เ แ โ ใ ไ) อยู่ถัดไปไม่เกินสองตัว
    ให้ครอบถึงพยางค์นั้น และคำอังกฤษไม่ถูกตัดกลางคำ ("ne bงoost" อ่านยากกว่า "vaccine bงooster" มาก)
    """
    while start > 0 and _is_latin(fg[start]) and _is_latin(fg[start - 1]):
        start -= 1
    while start > 0 and _NOT_A_WORD_START.match(fg[start]):
        start -= 1
    if start > 0 and _needs_next(fg[start - 1]):
        start -= 1
    # ห นำอักษรต่ำ (หล หน หม หญ ...) อยู่พยางค์เดียวกับตัวที่ตามมา — "ลักสูตร" ต้องเป็น "หลักสูตร" (อัปเดต 1.6.1)
    if start > 0 and fg[start - 1] == 'ห' and fg[start][:1] in _LED_BY_HO:
        start -= 1
    if not _LEAD_VOWEL_START.match(fg[start]):
        for extra in (1, 2):
            if start - extra >= 0 and _LEAD_VOWEL_START.match(fg[start - extra]):
                return start - extra
    return 0 if start <= 3 else start


def _past_karan(fg, stop):
    """ห้ามจบก่อนการันต์ หรือก่อนตัวที่ตามด้วยการันต์ (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569)

    ตัวการันต์อยู่พยางค์เดียวกับตัวหน้า — "ศาสต|ร์" ต้องเป็น "ศาสตร์" · "จัน|ทร์" ต้องเป็น "จันทร์"
    """
    while stop < len(fg):
        if '์' in fg[stop]:
            stop += 1
        elif (stop + 1 < len(fg) and '์' in fg[stop + 1]
              and re.fullmatch('[ก-ฮ]', fg[stop])):
            stop += 2
        else:
            break
    return min(stop, len(fg))


# คำเชื่อม/บุพบทที่ขึ้นต้นข้อความรอบจุดแก้ได้โดยไม่ช่วยชี้ตำแหน่ง — ตัดทิ้งถ้าที่เหลือยังชี้ตำแหน่งได้ไม่ซ้ำ (อัปเดต 1.7)
_LEADING_FILLERS = ("และ", "หรือ", "ของ", "ใน", "กับ", "ที่", "โดย", "เพื่อ", "ต่อ", "จาก", "แห่ง", "ตาม",
                    "สำหรับ", "ระหว่าง")


def _after_filler(fg, i):
    """ข้อความก่อนตำแหน่ง i ลงท้ายด้วยคำเชื่อม (ของ ใน และ ...) — หลังคำพวกนี้คือต้นคำใหม่"""
    before = ''.join(fg[max(0, i - 6):i])
    return any(before.endswith(word) for word in _LEADING_FILLERS)


def _clear_word_start(fg, i):
    """ตำแหน่ง i เป็นต้นคำที่มั่นใจได้: ต้นข้อความ หลังช่องว่าง รอยต่อไทย-อังกฤษ หรือหลังคำเชื่อม

    ต่างจาก _at_word_edge ตรงที่ไม่นับสระหน้า (สระหน้าเริ่มพยางค์ใหม่ ไม่จำเป็นต้องเป็นคำใหม่)
    """
    if i <= 0 or i >= len(fg) or not fg[i].strip() or not fg[i - 1].strip():
        return True
    return _is_latin(fg[i]) != _is_latin(fg[i - 1]) or _after_filler(fg, i)


def _widen_to_word_start(fg, start):
    """ถอยจุดเริ่มของตัวอ้างอิงไปถึงต้นคำที่มั่นใจได้ ถ้าอยู่ไม่เกิน _ANCHOR_WORD_REACH ตัว — ไม่เจอ = คงที่เดิม

    เล่มจริง 11 พ.ย. 2569: 'ต้องเติม "การจัดทำ" หลัง "ชาชนใน"' ตัดกลางคำ "ประชาชน" (ตัวอ้างอิงที่สั้นที่สุดที่ไม่ซ้ำ)
    ข้อความก่อนหน้าคือ "...ร่วมของ" จึงถอยไปเริ่มหลัง "ของ" ได้ "ประชาชนใน" · ยาวขึ้นแล้วยังไม่ซ้ำเหมือนเดิม
    """
    # ขึ้นด้วยสระหน้า ("เทคโนโลยี") ถือว่าต้นคำพอแล้ว — ถอยต่อจะลากคำหน้าที่ไม่จำเป็นมาด้วย ("การนำเทคโนโลยี")
    if _clear_word_start(fg, start) or _at_word_edge(fg, start):
        return start
    for step in range(1, _ANCHOR_WORD_REACH + 1):
        i = start - step
        if i < 0:
            break
        if _clear_word_start(fg, i) and not _NOT_A_WORD_START.match(fg[i]):
            return i
    return start


def _clear_word_end(fg, i, lead_vowel=True):
    """ตำแหน่ง i เป็นท้ายคำ: ท้ายข้อความ ก่อน/หลังช่องว่าง รอยต่อไทย-อังกฤษ หลังคำเชื่อม หรือก่อนสระหน้า

    lead_vowel=False ไม่นับก่อนสระหน้า — ใช้ตอน "ตัดให้สั้นลง" เพราะสระหน้ากลางคำมีมาก ("ประ|เมิน" "ตัว|เอง")
    ส่วนตอนคงขอบเดิมหรือยืดออก ก่อนสระหน้าดีกว่ากลางพยางค์ ("กระดาน|ใน" "ความดัน|โลหิต")
    """
    if i <= 0 or i >= len(fg) or not fg[i].strip() or not fg[i - 1].strip():
        return True
    return (_is_latin(fg[i]) != _is_latin(fg[i - 1]) or _after_filler(fg, i)
            or (lead_vowel and bool(_LEAD_VOWEL_START.match(fg[i]))))


def _widen_to_word_end(fg, stop):
    """ยืดจุดจบของข้อความรอบจุดแก้ไปถึงท้ายคำที่มั่นใจได้ ถ้าอยู่ไม่เกิน _ANCHOR_WORD_REACH ตัว — ไม่เจอ = คงที่เดิม

    'ให้แก้ "การดูแลตัวเองขอ" เป็น ...' ตัดกลาง "ของ" (11 พ.ย. 2569) → "การดูแลตัวเองของ"
    """
    if _clear_word_end(fg, stop):
        return stop
    for step in range(1, _ANCHOR_WORD_REACH + 1):
        i = stop + step
        if i >= len(fg):
            return len(fg)
        if _clear_word_end(fg, i) and not _NOT_A_WORD_START.match(fg[i]):
            return i
    return stop


def _drop_leading_filler(fg, lo, limit):
    """จุดเริ่มใหม่หลังตัดคำเชื่อมที่ขึ้นต้นข้อความรอบจุดแก้ (คืน lo เดิมถ้าไม่ได้ขึ้นต้นด้วยคำพวกนี้)

    จุดแก้ "ย์" ใน "และมนุษย์ศาสตร์" ถอยไปต้นพยางค์แล้วได้ 'ให้แก้ "และมนุษย์ศาสต" ...' ทั้งที่ "มนุษย์ศาสตร์" ก็ชี้
    ตำแหน่งได้แล้ว (เจ้าของยืนยัน 27 ต.ค. 2569: ไม่ลากคำนำหน้าที่ไม่จำเป็น) — ผู้เรียกตรวจเองว่าที่เหลือยังไม่ซ้ำ
    """
    for word in _LEADING_FILLERS:
        size = len(_display_graphemes(word))
        if lo + size < limit and ''.join(fg[lo:lo + size]) == word:
            return lo + size
    return lo


def _snap_anchor_end(fg, stop):
    """ขยับจุดสิ้นสุดของตัวอ้างอิงไม่ให้ลงท้ายกลางพยางค์ (เช่น "นามั" ที่ขาดตัวสะกด ย) หรือกลางคำอังกฤษ

    อัปเดต 1.6.1 (เจ้าของยืนยัน 26 ต.ค. 2569): ห้ามจบก่อนสระ/เครื่องหมายที่เริ่มคำไม่ได้ ("เกมกร|ะ") และพยางค์ที่ลงท้าย
    ด้วย ะ โดยไม่มีสระหน้า (กระ ประ ตระ) เป็นพยางค์หน้าของคำ ไม่ใช่ท้ายคำ — ยืดไปถึงรอยต่อคำที่มองเห็นได้ (_at_word_edge)
    ถ้าอยู่ไม่เกิน _ANCHOR_WORD_REACH ตัว: "เกมกระดาน" ไม่ใช่ "เกมกร" · พยางค์ที่จบแล้ว ("อนามัย") ยังจบตรงนั้น
    """
    while stop < len(fg) and _is_latin(fg[stop - 1]) and _is_latin(fg[stop]):
        stop += 1
    for _ in range(2):
        if stop >= len(fg) or not _needs_next(fg[stop - 1]):
            break
        stop += 1
    while stop < len(fg) and _NOT_A_WORD_START.match(fg[stop]):
        stop += 1
    stop = _past_karan(fg, stop)
    if (1 < stop < len(fg) and fg[stop - 1] == 'ะ' and not _LEAD_VOWEL_START.match(fg[stop - 2])
            and not _at_word_edge(fg, stop)):
        for step in range(1, _ANCHOR_WORD_REACH + 1):
            if _at_word_edge(fg, stop + step):
                return min(stop + step, len(fg))
    return min(stop, len(fg))


# ก้อนที่รวมจากจุดแก้หลายจุดยาวเกินนี้ (ตัวอักษรที่คนมองเห็น) ไม่ช่วยนักศึกษา ให้ดูข้อความที่ถูกต้องแทน
_MERGED_MAX = 36
# ตัวอ้างอิงฝั่งซ้ายของการลบ/เติมคำสั้นยาวเกินนี้ (ตัวอักษรที่มองเห็น) และฝั่งขวาสั้นกว่า = ใช้ฝั่งขวา (อัปเดต 1.34.1 แบบ ก)
_SHORT_WORD_ANCHOR_MAX = 30
# ตัวอ้างอิงตำแหน่งที่เป็นคำจากพจนานุกรม ("ที่อยู่หลัง/หน้า …" "เติม … หลัง/หน้า …") มีอย่างน้อยกี่คำ — อัปเดต 2.0
# เจ้าของเลือก "At least 2 words" (17 ธ.ค. 2569): 'ต้องลบ "ใน" ที่อยู่หลัง "ด้วยเกม" ออก' · 2 คำยังซ้ำ = ต่อทีละคำจนชี้ได้ที่เดียว ·
# ฝั่งนั้นมีไม่ถึง (จุดแก้อยู่หลังคำแรกของข้อความ) = ใช้ฝั่งตรงข้ามที่ได้ครบ · ไม่ครบทั้งสองฝั่ง = ใช้เท่าที่มี · ปรับได้จากค่านี้ที่เดียว
_WORD_ANCHOR_WORDS = 2


def _crosses(lo, hi, other):
    """ข้อความอ้างอิง [lo, hi) คร่อมจุดแก้ other อยู่หรือไม่

    คร่อมแล้วทำตามทีละข้อไม่ได้: ทำข้อของ other ไปแล้ว ข้อความที่อีกข้อยกมาอ้างก็ไม่ตรงกับตัวเล่มอีก
    """
    if other.pos == other.end:
        return lo < other.pos < hi
    return lo < other.end and other.pos < hi


def _replacement(edit):
    """ข้อความที่ต้องมีแทนที่ช่วงของจุดแก้นี้ในเล่ม — ช่องว่างเกินคือไม่มีอะไรเลย (want ของมันเป็นคำรอบข้าง)"""
    return '' if edit.kind == 'space_extra' else edit.want


def _merge_edits(fg, a, b):
    """รวมจุดแก้สองจุดที่อยู่ใกล้กันเป็นก้อนเดียว (ข้อความเหมือนที่คั่นอยู่ ใส่ไว้ทั้งสองฝั่ง)"""
    got = ''.join(fg[a.pos:b.end])
    if len(_display_graphemes(got)) > _MERGED_MAX:
        return None
    want = _replacement(a) + ''.join(fg[a.end:b.pos]) + _replacement(b)
    return _Edit('chunk', got, want, a.pos, b.end, a.order)


def _count_overlapping(text, needle):
    """จำนวนที่ needle ปรากฏใน text โดยนับที่ซ้อนทับกันด้วย ("จัดจ" ใน "จัดจัดจ" มีสองที่ ไม่ใช่ที่เดียว)"""
    count, at = 0, text.find(needle) if needle else -1
    while at != -1:
        count += 1
        at = text.find(needle, at + 1)
    return count


# ---------- ขอบคำจากพจนานุกรม (อัปเดต 2.0 · thai_words / PyThaiNLP newmm) ----------
# โทเค็นไทยตัวเดียวติดกันตั้งแต่กี่ตัว = ตัวตัดคำหาคำในพจนานุกรมไม่เจอแถวนั้น ใช้วิธีเดิม
_SINGLE_RUN_MAX = 3


class _Cuts:
    """รอยต่อคำของข้อความหนึ่งก้อนจากตัวตัดคำ (ตำแหน่งเป็นจำนวนตัวอักษร code point)"""

    def __init__(self, toks):
        self.toks = toks
        self.starts, off = [], 0
        for tok in toks:
            self.starts.append(off)
            off += len(tok)
        self.total = off
        self.index = {start: i for i, start in enumerate(self.starts)}

    def _plain(self, i):
        """โทเค็น i เป็นช่องว่าง/ไม่มีอักษรไทย (หรืออยู่นอกข้อความ) — รอยต่อข้างมันแน่นอนเสมอ"""
        return i < 0 or i >= len(self.toks) or not thai_words.has_thai(self.toks[i])

    def _solid(self, i):
        return i < 0 or i >= len(self.toks) or thai_words.solid(self.toks[i])

    def ok(self, c):
        """c เป็นรอยต่อคำที่เชื่อได้: ต้น/ท้ายข้อความ · ข้างหนึ่งเป็นช่องว่างหรือไม่ใช่อักษรไทย · สองข้างเป็นคำในพจนานุกรม"""
        if c == 0 or c == self.total:
            return True
        i = self.index.get(c)
        if i is None:
            return False
        before, after = self.toks[i - 1][-1], self.toks[i][0]
        # ตัวเลข/อังกฤษ/เครื่องหมายติดกันไม่มีช่องว่างคั่น ("0-5" "COVID-19") เป็นก้อนเดียว — ตัวตัดคำแยกทีละชนิดตัวอักษร
        if not (before.isspace() or after.isspace() or thai_words.has_thai(before) or thai_words.has_thai(after)):
            return False
        return self._plain(i - 1) or self._plain(i) or (self._solid(i - 1) and self._solid(i))

    def covering(self, a, b):
        """ดัชนีโทเค็นที่ทับช่วง [a, b) — ช่วงว่าง (จุดเดียว) = โทเค็นสองตัวที่ติดจุดนั้น"""
        out = []
        for i, start in enumerate(self.starts):
            end = start + len(self.toks[i])
            if (a < b and start < b and a < end) or (a == b and start <= a <= end):
                out.append(i)
        return out

    def splits_compound(self, c):
        """c แบ่งคำในพจนานุกรมหนึ่งคำเป็นสองคำที่มีในพจนานุกรมทั้งคู่ ("สนาม|กีฬา" "การ|วิจัย") — คำประสม"""
        for i, start in enumerate(self.starts):
            tok = self.toks[i]
            if start < c < start + len(tok):
                cut = c - start
                return thai_words.known(tok) and thai_words.known(tok[:cut]) and thai_words.known(tok[cut:])
        return False

    def edge(self, c, compound=False):
        """ขอบของสิ่งที่ลบ/เติม/แก้: รอยต่อคำที่เชื่อได้ หรือ (compound=True) รอยต่อในคำประสม"""
        return self.ok(c) or (compound and self.splits_compound(c))

    def mid_known_word(self, c):
        """c อยู่กลางคำไทยที่มีในพจนานุกรม (ตัดกลางคำแน่ ๆ)"""
        for i, start in enumerate(self.starts):
            tok = self.toks[i]
            if start < c < start + len(tok):
                return thai_words.has_thai(tok) and thai_words.known(tok)
        return False

    def reliable(self, idxs):
        """โทเค็นรอบจุดแก้เป็นคำที่เชื่อได้ทั้งหมด และไม่มีโทเค็นไทยตัวเดียวติดกันยาว"""
        if not idxs or not all(self._solid(i) for i in idxs):
            return False
        run = 0
        for tok in self.toks[max(0, min(idxs) - 2):max(idxs) + 3]:
            run = run + 1 if thai_words.has_thai(tok) and len(_display_graphemes(tok)) == 1 else 0
            if run >= _SINGLE_RUN_MAX:
                return False
        return True


def _known_words(text):
    """ข้อความนี้ตัดแล้วเป็นคำในพจนานุกรมทั้งหมด (ข้ามช่องว่างและส่วนที่ไม่ใช่อักษรไทย)"""
    toks = thai_words.tokens(text.strip())
    return bool(toks) and all(thai_words.solid(tok) for tok in toks)


class _DictEdges:
    """ขอบคำของข้อความที่พบ (graphemes fg) อ่านจาก "ข้อความที่แก้ครบทุกจุดแล้ว" — สะกดถูกตามข้อมูลในระบบ
    ตัวตัดคำจึงเจอคำในพจนานุกรม ไม่ใช่เศษคำที่สะกดผิด ("ษาบัณ|ทิต") · ช่วงที่ไม่ได้แก้เหมือนกันทั้งสองฝั่ง
    รอยต่อตรงนั้นจึงใช้กับข้อความที่พบได้เลย (อัปเดต 2.0)

    fmap[i] = ตำแหน่งในข้อความที่แก้แล้วของ grapheme i (ที่ไม่ได้แก้) ถ้ามาจากทางซ้ายผ่านจุดเติมที่ i มาแล้ว
    lmap[i] = รอยต่อหน้า grapheme i เมื่อมองจากทางซ้าย (ก่อนข้อความที่เติมตรง i) · span[k] = ช่วงของ want ของจุดแก้ k
    """

    def __init__(self, fg, edits):
        self.fg, self.edits = fg, edits
        self.fmap, self.lmap, self.span = {}, {}, {}
        pieces, off, at = [], 0, 0
        order = sorted((k for k, e in enumerate(edits) if e.kind != 'space_extra'), key=lambda k: edits[k].pos)
        for k in order:
            edit = edits[k]
            for i in range(at, edit.pos):
                self.lmap.setdefault(i, off)
                self.fmap[i] = off
                pieces.append(fg[i])
                off += len(fg[i])
            self.lmap.setdefault(edit.pos, off)
            self.span[k] = (off, off + len(edit.want))
            pieces.append(edit.want)
            off += len(edit.want)
            at = edit.end
        for i in range(at, len(fg)):
            self.lmap.setdefault(i, off)
            self.fmap[i] = off
            pieces.append(fg[i])
            off += len(fg[i])
        self.lmap.setdefault(len(fg), off)
        self.fmap[len(fg)] = off
        self.text = ''.join(pieces)
        toks = thai_words.tokens(self.text)
        self.cuts = _Cuts(toks) if toks else None
        self._local = {}

    def local(self, k):
        """รอยต่อคำของข้อความที่พบรอบจุดแก้ k = ข้อความที่แก้แล้วทุกจุด ยกเว้นจุดนี้ (None = ตัดไม่ได้)

        ขอบที่ยกมาต้องเป็นรอยต่อคำของทั้งสองฝั่ง: เล่มเขียน "พื้นที่" ข้อมูลในระบบ "พื้น" — ฝั่งที่ถูกมีรอยต่อหลัง "พื้น"
        แต่ฝั่งเล่มเป็นคำเดียว ถ้าดูฝั่งเดียวจะได้ 'ให้แก้ "ที่" เป็น ""'
        """
        if k not in self._local:
            edit = self.edits[k]
            ws, we = self.span[k]
            toks = thai_words.tokens(self.text[:ws] + edit.got + self.text[we:])
            self._local[k] = _Cuts(toks) if toks else None
        return self._local[k]

    def usable(self, k):
        """ตัวตัดคำเชื่อได้ตรงจุดแก้ k (คำรอบจุดแก้มีในพจนานุกรม) — ไม่ได้ = ใช้วิธีเดิม"""
        if self.cuts is None or k not in self.span:
            return False
        return self.cuts.reliable(self.cuts.covering(*self.span[k]))

    def whole_words(self, k):
        """สิ่งที่ต้องลบ/เติม/แก้ของจุดแก้ k เป็นคำทั้งคำทั้งสองฝั่ง (ข้อความที่พบกับข้อความที่ถูก)

        คำในพจนานุกรมมีคำประสมยาว ("สนามกีฬา" "การวิจัย" "พื้นที่") — ขาด/เกินคำหนึ่งในคำประสม นับเป็นคำทั้งคำ
        เมื่อสิ่งที่ขาด/เกินเป็นคำในพจนานุกรมเอง ('ขาด "กีฬา"' ไม่ใช่ 'ต่างที่ "สนาม" ต้องเป็น "สนามกีฬา"')
        """
        edit = self.edits[k]
        ws, we = self.span[k]
        # เฉพาะขาด/เกินทั้งคำ — แก้ตัวอักษรในคำประสม ("การนาเสนอ" → "การนำเสนอ") คือสะกดผิด ไม่ใช่แทนคำ
        # คำตัวเดียวในพจนานุกรม ("ณ" "ธ") ไม่นับ — ตก "ณ" ใน "คุณลักษณะ" คือสะกดผิด
        compound = (edit.kind in ('insert', 'delete') and len(_graphemes(edit.got or edit.want)) >= 2
                    and _known_words(edit.got or edit.want))
        if not (self.cuts.edge(ws, compound) and self.cuts.edge(we, compound)):
            return False
        # ฝั่งข้อความที่พบ: ข้อความที่แก้แล้วทุกจุดยกเว้นจุดนี้ (จุดอื่นสะกดถูกแล้ว) แล้วดูรอบ got
        cuts = self.local(k)
        if cuts is None:
            return False
        ge = ws + len(edit.got)
        if not (cuts.edge(ws, compound) and cuts.edge(ge, compound)):
            return False
        return ws == ge or all(cuts._solid(i) for i in cuts.covering(ws, ge))

    def left_cuts(self, k):
        """จุดเริ่มคำ (ดัชนีใน fg) จากจุดแก้ k ไล่ไปทางซ้าย ไม่ข้ามจุดแก้อื่น"""
        edit, local = self.edits[k], self.local(k)
        if local is None:
            return
        ws = self.span[k][0]
        if self.cuts.ok(ws) and not local.mid_known_word(ws):
            yield edit.pos
        for i in range(edit.pos - 1, -1, -1):
            if i not in self.fmap:
                return
            # ทางซ้ายของจุดแก้ ตำแหน่งในสองข้อความตรงกัน · ฝั่งเล่มห้ามเฉพาะกลางคำในพจนานุกรม (คำสะกดผิดไม่มีในพจนานุกรม
            # อยู่แล้ว ถ้าห้ามทุกโทเค็นที่ไม่รู้จัก วรรณยุกต์หายตัวเดียวใน "ให้" จะลากคำข้างเคียงมาทั้งก้อน)
            if self.cuts.ok(self.fmap[i]) and not local.mid_known_word(self.fmap[i]):
                yield i

    def right_cuts(self, k):
        """จุดจบคำ (ดัชนีใน fg) จากจุดแก้ k ไล่ไปทางขวา ไม่ข้ามจุดแก้อื่น"""
        edit, local = self.edits[k], self.local(k)
        if local is None:
            return
        ws, we = self.span[k]
        # ทางขวาของจุดแก้ ข้อความที่พบยาวต่างจากข้อความที่ถูกเท่ากับ got - want
        shift = len(edit.got) - len(edit.want)
        if self.cuts.ok(we) and not local.mid_known_word(we + shift):
            yield edit.end
        for i in range(edit.end + 1, len(self.fg) + 1):
            if (i - 1) not in self.fmap or i not in self.lmap:
                return
            if self.cuts.ok(self.lmap[i]) and not local.mid_known_word(self.lmap[i] + shift):
                yield i

    def cuts_a_word(self, lo, hi):
        """ข้อความที่ยกมา [lo, hi) ขึ้นหรือจบกลางคำในพจนานุกรม"""
        if self.cuts is None:
            return False
        return any(c is not None and self.cuts.mid_known_word(c) for c in (self.fmap.get(lo), self.lmap.get(hi)))


def _steps_once(fg, edits, words=False):
    """วิธีแก้ของจุดแก้ชุดนี้ -> (ข้อ ๆ, None) หรือ (None, ลำดับของจุดแก้ที่ต้องรวมกับจุดถัดไป)

    words=True (อัปเดต 2.0): ยกคำมาอ้างตามขอบคำจากพจนานุกรม (_DictEdges) เมื่อตัวตัดคำเชื่อได้ตรงจุดนั้น
    ไม่งั้นใช้วิธีเดิม (เดารอยต่อจากรูปตัวอักษร) · ไม่มีตัวตัดคำ = วิธีเดิมทุกจุด ผลเหมือนรุ่น 1.34.1 ทุกตัวอักษร
    """
    plain = ''.join(fg).replace(' ', '')
    dictionary = _DictEdges(fg, edits) if words and thai_words.available() else None
    if dictionary is not None and dictionary.cuts is None:
        dictionary = None
    # ข้อความต้องไม่ซ้ำทั้งตอนที่ยังไม่ได้แก้อะไรเลย และตอนที่แก้ข้ออื่นครบแล้ว (แก้คำผิดแล้วบังเอิญได้คำเดียวกับ
    # คำที่ต้องลบ "ของ" ก็ซ้ำขึ้นมาทันที) — ตั้งใหม่ทุกจุดแก้ใน states
    states = [plain]

    def clear_of_others(lo, hi):
        """ช่วง [lo, hi) ไม่คร่อมจุดแก้ใด — ใช้ก่อนยืดข้อความอ้างอิงให้ครบคำ (จุดแก้ของตัวเองอยู่ที่ขอบช่วง ไม่นับว่าคร่อม)"""
        return not any(_crosses(lo, hi, other) for other in edits)

    def others_applied(skip):
        out, at = [], 0
        for k, other in enumerate(edits):
            if k != skip and other.kind != 'space_extra':
                out += [''.join(fg[at:other.pos]), other.want]
                at = other.end
        out.append(''.join(fg[at:]))
        return ''.join(out).replace(' ', '')

    def occurs(text):
        needle = text.replace(' ', '')
        return max(_count_overlapping(state, needle) for state in states)

    def before(pos, need, alone=False):
        """ข้อความหน้าจุดแก้ที่ไม่ซ้ำ -> (ข้อความ, จุดเริ่ม) — alone=True ต้องไม่ซ้ำ "ด้วยตัวมันเอง"
        (ใช้กับการเติมคำ ที่บอกแค่ "หลัง ...")"""
        for size in range(_ANCHOR_MIN, _ANCHOR_MAX + 1):
            start = _snap_anchor_start(fg, max(0, pos - size))
            anchor = ''.join(fg[start:pos]).strip()
            if not anchor:
                return '', pos
            if occurs(anchor if alone else anchor + need) == 1:
                # ไม่ให้เริ่มกลางคำ (_widen_to_word_start) — ยาวขึ้นแล้วยังไม่ซ้ำเสมอ ไม่ต้องนับใหม่ · ห้ามคร่อมจุดแก้อื่น
                wide = _widen_to_word_start(fg, start)
                if wide != start and clear_of_others(wide, pos):
                    start = wide
                return ''.join(fg[start:pos]).strip(), start
        return '', pos

    def after(end, need, alone=False):
        """ข้อความหลังจุดแก้ที่ไม่ซ้ำ -> (ข้อความ, จุดสิ้นสุด)"""
        # จุดแก้จบกลางพยางค์ (ตัวถัดไปเป็นสระที่เริ่มคำไม่ได้) ยกข้อความหลังจุดนั้นมาเป็นตัวอ้างอิงไม่ได้
        if end < len(fg) and _NOT_A_WORD_START.match(fg[end]):
            return '', end
        for size in range(_ANCHOR_MIN, _ANCHOR_MAX + 1):
            stop = _snap_anchor_end(fg, min(len(fg), end + size))
            anchor = ''.join(fg[end:stop]).strip()
            if not anchor:
                return '', end
            if occurs(anchor if alone else need + anchor) == 1:
                return anchor, stop
        return '', end

    def word_bounds(edit, lo, hi):
        """ขอบของข้อความรอบจุดแก้ที่ไม่เริ่ม/ไม่จบกลางคำ (11 พ.ย. 2569) — ไม่มีพจนานุกรม จึงยึดรอยต่อที่มั่นใจได้
        (_clear_word_start / _clear_word_end) แล้วทำเท่าที่ทำได้ ไม่เจอรอยต่อ = คงขอบเดิม

        ขยับเข้าหาต้นคำก่อนถ้าข้อความที่สั้นลงยังไม่ซ้ำ ("ดานในผู้สุงอายุ" → "ผู้สุงอายุ") ไม่งั้นถอยออกไปหาต้นคำ
        ("งอายุชุมชน" → "ผู้สูงอายุชุมชน") · ท้ายข้อความทำแบบเดียวกัน ("ตัวเองขอ" → "ตัวเองของ") · ยืดออกต้องไม่คร่อมจุดแก้อื่น
        """
        def text(a, b):
            return (''.join(fg[a:edit.pos]) + edit.got + ''.join(fg[edit.end:b])).strip()

        if lo and not (_clear_word_start(fg, lo) or _at_word_edge(fg, lo)):
            inner = next((i for i in range(lo + 1, edit.pos + 1)
                          if _clear_word_start(fg, i) and text(i, hi) and occurs(text(i, hi)) == 1), None)
            if inner is not None:
                lo = inner
            else:
                wide = _widen_to_word_start(fg, lo)
                lo = wide if clear_of_others(wide, edit.pos) else lo
        if hi < len(fg) and not _clear_word_end(fg, hi):
            inner = next((i for i in range(hi - 1, edit.end - 1, -1)
                          if _clear_word_end(fg, i, lead_vowel=False) and text(lo, i) and occurs(text(lo, i)) == 1),
                         None)
            if inner is not None:
                hi = inner
            else:
                wide = _widen_to_word_end(fg, hi)
                hi = wide if clear_of_others(edit.end, wide) else hi
        return lo, hi

    def typo_step(edit):
        """ผิดทีละตัวอักษร (ตกตัว/เกินตัว/สะกดผิดตัวเดียว) หรือหลายจุดที่อยู่ติดกัน: ยกคำรอบจุดแก้มาทั้งก้อน
        แล้วบอกให้แก้เป็นอะไร

        'ให้ลบ "ฑ" ที่อยู่หลัง "หาบัณ"' ไม่ช่วยนักศึกษา เห็น "บัณทิต" → "บัณฑิต" ทั้งคำเทียบกันชัดกว่ามาก
        """
        for size in range(4, 10):
            lo = _snap_anchor_start(fg, max(0, edit.pos - size)) if edit.pos else 0
            hi = _snap_anchor_end(fg, min(len(fg), edit.end + size))
            left, right = ''.join(fg[lo:edit.pos]), ''.join(fg[edit.end:hi])
            found_part = (left + edit.got + right).strip()
            if found_part and occurs(found_part) == 1:
                lo, hi = word_bounds(edit, lo, hi)
                left, right = ''.join(fg[lo:edit.pos]), ''.join(fg[edit.end:hi])
                found_part = (left + edit.got + right).strip()
                trimmed = _drop_leading_filler(fg, lo, edit.pos)
                shorter = (''.join(fg[trimmed:edit.pos]) + edit.got + right).strip()
                if trimmed != lo and occurs(shorter) == 1:
                    lo, left, found_part = trimmed, ''.join(fg[trimmed:edit.pos]), shorter
                break
        fixed_part = (left + edit.want + right).strip()
        return f'ให้แก้ "{found_part}" เป็น "{fixed_part}"', lo, hi

    def visible(text):
        return len(_display_graphemes(text.replace(' ', '')))

    def short_word_step(edit):
        """ลบ/เติมคำสั้น (ไม่เกิน 2 ตัวอักษรที่มองเห็น เช่น "ใน") — อัปเดต 1.34.1 เจ้าของเลือก "แบบ ก" 17 ธ.ค. 2569

        เดิมไป typo_step ซึ่งยกข้อความรอบจุดนั้นข้างละ 4–9 ตัว แล้วหาต้นคำไม่เจอ ได้ 'ให้แก้ "วยเกมใน" เป็น "วยเกม"'
        ตอนนี้ใช้ถ้อยคำเดิมของ letter_step: 'ให้ลบ "X" ที่อยู่หลัง "ANCHOR" ออก' / 'ให้เติม "X" หลัง "ANCHOR"'
        ANCHOR = จากต้นชื่อเรื่องหรือช่องว่างทางซ้ายที่ใกล้ที่สุดจนถึงจุดแก้ (ไม่ขึ้นกลางคำ) ยังซ้ำ = ถอยไปช่องว่างก่อนหน้า
        ฝั่งขวา (จากจุดแก้ถึงช่องว่างถัดไปหรือท้ายชื่อ) ใช้เมื่อจุดแก้อยู่ต้นชื่อ / ANCHOR ยาวเกิน 30 ตัวและฝั่งขวาสั้นกว่า /
        ฝั่งซ้ายใช้ไม่ได้ · ยาวเกินทั้งคู่ = ฝั่งที่สั้นกว่า · ข้อความอ้างอิงต้องชี้ได้ที่เดียวและไม่คร่อมจุดแก้อื่น
        ใช้ไม่ได้ทั้งสองฝั่ง = None (กลับไปใช้ typo_step ตามเดิม)
        """
        need = edit.got if edit.kind == 'delete' else ''
        left = right = None
        for start in range(edit.pos, -1, -1):
            if start and fg[start - 1] != ' ':
                continue
            anchor = ''.join(fg[start:edit.pos]).strip()
            if anchor and occurs(anchor + need) == 1 and clear_of_others(start, edit.pos):
                left = (anchor, start)
                break
        if edit.end >= len(fg) or not _NOT_A_WORD_START.match(fg[edit.end]):
            for stop in range(edit.end + 1, len(fg) + 1):
                if stop < len(fg) and fg[stop] != ' ':
                    continue
                anchor = ''.join(fg[edit.end:stop]).strip()
                if anchor and occurs(need + anchor) == 1 and clear_of_others(edit.end, stop):
                    right = (anchor, stop)
                    break
        if left and right and visible(left[0]) > _SHORT_WORD_ANCHOR_MAX and visible(right[0]) < visible(left[0]):
            left = None
        if left:
            if edit.kind == 'delete':
                return f'ให้ลบ "{edit.got}" ที่อยู่หลัง "{left[0]}" ออก', left[1], edit.end
            return f'ให้เติม "{edit.want}" หลัง "{left[0]}"', left[1], edit.pos
        if right:
            if edit.kind == 'delete':
                return f'ให้ลบ "{edit.got}" ที่อยู่หน้า "{right[0]}" ออก', edit.pos, right[1]
            return f'ให้เติม "{edit.want}" หน้า "{right[0]}"', edit.pos, right[1]
        return None

    def word_anchor(cands, near, need, left_side, alone):
        """ตัวอ้างอิงตำแหน่งเป็นคำทั้งคำ ชี้ได้ที่เดียว และมีอย่างน้อย _WORD_ANCHOR_WORDS คำ -> (ข้อความ, ขอบไกล, ครบไหม) หรือ None

        ต่อทีละคำ (รอยต่อที่ cands ให้มา) · ยังไม่ครบจำนวนคำแต่ชี้ได้ที่เดียวแล้ว เก็บไว้เป็นตัวสำรอง (ครบ=False)
        เผื่อฝั่งนี้มีคำไม่พอ (ถึงต้น/ท้ายข้อความ หรือติดจุดแก้อื่น)
        """
        words, near_edge, short = 0, near, None
        for far in cands:
            lo, hi = (far, near) if left_side else (near, far)
            anchor = ''.join(fg[lo:hi]).strip()
            if far == near_edge:
                continue
            piece = ''.join(fg[far:near_edge] if left_side else fg[near_edge:far])
            near_edge = far
            if not piece.strip():
                continue
            if not clear_of_others(lo, hi):
                break
            words += 1
            if occurs(anchor if alone else (anchor + need if left_side else need + anchor)) == 1:
                if words >= _WORD_ANCHOR_WORDS:
                    return anchor, far, True
                short = short or (anchor, far, False)
        return short

    def word_typo_step(k, edit):
        """ยกคำทั้งคำที่มีจุดแก้อยู่ (ขยายทีละคำจนชี้ได้ที่เดียว) — 'ให้แก้ "บัณทิต" เป็น "บัณฑิต"'"""
        lefts, rights = list(dictionary.left_cuts(k)), list(dictionary.right_cuts(k))
        if not lefts or not rights:
            return None
        li = ri = 0
        grow_left = True
        while True:
            lo, hi = lefts[li], rights[ri]
            left, right = ''.join(fg[lo:edit.pos]), ''.join(fg[edit.end:hi])
            found_part = (left + edit.got + right).strip()
            if visible(found_part) > _MERGED_MAX:
                return None
            fixed_part = (left + edit.want + right).strip()
            if found_part and fixed_part and occurs(found_part) == 1:
                return f'ให้แก้ "{found_part}" เป็น "{fixed_part}"', lo, hi
            can_left = li + 1 < len(lefts) and clear_of_others(lefts[li + 1], edit.pos)
            can_right = ri + 1 < len(rights) and clear_of_others(edit.end, rights[ri + 1])
            if not (can_left or can_right):
                return None
            if can_left and (grow_left or not can_right):
                li += 1
            else:
                ri += 1
            grow_left = not grow_left

    def word_step(k, edit):
        """วิธีแก้จากขอบคำในพจนานุกรม -> (ข้อความ, จุดเริ่ม, จุดสิ้นสุด) หรือ None (ใช้วิธีเดิม)

        ลบ/เติม/แก้ "คำทั้งคำ" ใช้ถ้อยคำเดิมของ letter_step พร้อมตัวอ้างอิงที่เป็นคำทั้งคำ ('ให้ลบ "ใน" ที่อยู่หลัง "เกม" ออก')
        ไม่จำกัดแค่คำเชื่อม (_LEADING_FILLERS) อีก · ผิดกลางคำ (ตก/เกิน/สะกดผิดบางตัว) ยกคำนั้นมาทั้งคำ (word_typo_step)
        """
        if not dictionary.usable(k):
            return None
        if edit.kind == 'chunk' or not dictionary.whole_words(k):
            return word_typo_step(k, edit)
        if edit.kind != 'insert' and occurs(edit.got) == 1 and len(_display_graphemes(edit.got)) >= 3:
            if edit.kind == 'delete':
                return f'ให้ลบ "{edit.got}" ออก', edit.pos, edit.end
            return f'ให้แก้ "{edit.got}" เป็น "{edit.want}"', edit.pos, edit.end
        need, alone = ('', True) if edit.kind == 'insert' else (edit.got, False)
        left = word_anchor(dictionary.left_cuts(k), edit.pos, need, True, alone)
        right = word_anchor(dictionary.right_cuts(k), edit.end, need, False, alone)
        # ฝั่งที่มีคำครบมาก่อนฝั่งที่ไม่ครบ (เจ้าของ 17 ธ.ค. 2569) · ครบหรือไม่ครบเท่ากัน = กติกา 30 ตัวเดิม
        if left and right and left[2] != right[2]:
            left, right = (left, None) if left[2] else (None, right)
        if left and right and visible(left[0]) > _SHORT_WORD_ANCHOR_MAX and visible(right[0]) < visible(left[0]):
            left = None
        if left:
            if edit.kind == 'insert':
                return f'ให้เติม "{edit.want}" หลัง "{left[0]}"', left[1], edit.pos
            if edit.kind == 'delete':
                return f'ให้ลบ "{edit.got}" ที่อยู่หลัง "{left[0]}" ออก', left[1], edit.end
            return f'ให้แก้ "{edit.got}" ที่อยู่หลัง "{left[0]}" เป็น "{edit.want}"', left[1], edit.end
        if right:
            if edit.kind == 'insert':
                return f'ให้เติม "{edit.want}" หน้า "{right[0]}"', edit.pos, right[1]
            if edit.kind == 'delete':
                return f'ให้ลบ "{edit.got}" ที่อยู่หน้า "{right[0]}" ออก', edit.pos, right[1]
            return f'ให้แก้ "{edit.got}" ที่อยู่หน้า "{right[0]}" เป็น "{edit.want}"', edit.pos, right[1]
        return word_typo_step(k, edit)

    def card_step(edit):
        """ทางสำรองสุดท้าย: วิธีเดิมก็ยังยกท่อนที่ตัดกลางคำ — บอกแค่สิ่งที่ต้องลบ/แก้ (แบบการ์ด) เมื่อมีที่เดียว
        การเติมคำทำแบบนี้ไม่ได้ (ไม่มีตำแหน่งให้ทำตาม) จึงคงของเดิม"""
        if edit.kind == 'insert' or not edit.got or occurs(edit.got) != 1:
            return None
        if edit.kind == 'delete':
            return f'ให้ลบ "{edit.got}" ออก', edit.pos, edit.end
        return f'ให้แก้ "{edit.got}" เป็น "{edit.want}"', edit.pos, edit.end

    def letter_step(edit, k):
        """วิธีแก้ของจุดแก้หนึ่งจุด -> (ข้อความ, จุดเริ่ม, จุดสิ้นสุด) ของข้อความที่ข้อนี้ยกมาอ้างจากเล่ม"""
        if dictionary is None:
            return guessed_step(edit)
        step = word_step(k, edit)
        if step:
            return step
        text, lo, hi = guessed_step(edit)
        if dictionary.cuts_a_word(lo, hi):
            return card_step(edit) or (text, lo, hi)
        return text, lo, hi

    def guessed_step(edit):
        """วิธีเดิม (ก่อน 2.0) — เดารอยต่อคำจากรูปตัวอักษร ใช้เมื่อไม่มีตัวตัดคำหรือตัวตัดคำเชื่อไม่ได้ตรงจุดนั้น"""
        # เฉพาะคำเชื่อมใน _LEADING_FILLERS (ใน ที่ ต่อ กับ และ ...) — ไม่มีพจนานุกรม จึงแยก "คำสั้นเกิน/ขาด" กับ
        # "ตัวอักษรตก/เกินในคำ" ด้วยรายการนี้: "วิ" ที่ตกใน "ผู้วิจัย" หรือ "ณ" ใน "คุณลักษณะ" ยังยกคำทั้งก้อนแบบเดิม
        # ('ให้แก้ "ประวัติผู้จัย" เป็น "ประวัติผู้วิจัย"') ไม่งั้นได้ตัวอ้างอิงที่จบกลางคำ ("...ประวัติผู้" / "...และคุ")
        short = (edit.got or edit.want).strip()
        if (edit.kind in ('delete', 'insert') and not edit.small and short in _LEADING_FILLERS
                and max(len(_display_graphemes(edit.got)), len(_display_graphemes(edit.want))) <= 2):
            step = short_word_step(edit)
            if step:
                return step
        if edit.kind == 'chunk' or edit.small or max(len(_display_graphemes(edit.got)),
                                                     len(_display_graphemes(edit.want))) <= 2:
            return typo_step(edit)
        if edit.kind == 'insert':
            # "เติมหลัง L" ต้องชี้ตำแหน่งได้ด้วย L ตัวเดียว (ถ้า L มีหลายที่ นักศึกษาไม่รู้ว่าที่ไหน)
            left, start = before(edit.pos, '', alone=True)
            right, stop = ('', edit.pos) if left else after(edit.pos, '', alone=True)
            if left:
                return f'ให้เติม "{edit.want}" หลัง "{left}"', start, edit.pos
            if right:
                return f'ให้เติม "{edit.want}" หน้า "{right}"', edit.pos, stop
            # หาตัวอ้างอิงที่ไม่ซ้ำไม่ได้ (เช่น ติดสระที่เริ่มคำไม่ได้): ยกคำรอบจุดนั้นมาทั้งก้อนแทนการเติมลอย ๆ
            return typo_step(edit)
        alone = occurs(edit.got) == 1 and len(_display_graphemes(edit.got)) >= 3
        left, start = ('', edit.pos) if alone else before(edit.pos, edit.got)
        right, stop = ('', edit.end) if (alone or left) else after(edit.end, edit.got)
        if not (alone or left or right):
            # ข้อความที่จะลบ/แก้ซ้ำกับที่อื่น และหาตัวอ้างอิงตำแหน่งไม่ได้: ยกคำรอบจุดนั้นมาทั้งก้อน
            return typo_step(edit)
        lo, hi = (start, edit.end) if left else (edit.pos, stop if right else edit.end)
        if edit.kind == 'delete':
            if left:
                return f'ให้ลบ "{edit.got}" ที่อยู่หลัง "{left}" ออก', lo, hi
            if right:
                return f'ให้ลบ "{edit.got}" ที่อยู่หน้า "{right}" ออก', lo, hi
            return f'ให้ลบ "{edit.got}" ออก', lo, hi
        if left:
            return f'ให้แก้ "{edit.got}" ที่อยู่หลัง "{left}" เป็น "{edit.want}"', lo, hi
        if right:
            return f'ให้แก้ "{edit.got}" ที่อยู่หน้า "{right}" เป็น "{edit.want}"', lo, hi
        return f'ให้แก้ "{edit.got}" เป็น "{edit.want}"', lo, hi

    steps = []
    for k, edit in enumerate(edits):
        if edit.kind == 'space_extra':
            text, lo, hi = f'ให้ลบช่องว่างระหว่าง "{edit.got}" กับ "{edit.want}"', edit.lo, edit.hi
        else:
            states[:] = [plain, others_applied(k)]
            text, lo, hi = letter_step(edit, k)
        for j in (k - 1, k + 1):
            if 0 <= j < len(edits) and _crosses(lo, hi, edits[j]):
                return None, min(j, k)
        steps.append(text)
    return steps, None


def _edit_steps(fg, edits, words=False):
    """วิธีแก้เป็นข้อ ๆ — คำสั่งสั้น ๆ ที่นักศึกษาลงมือทำตามได้เลย พร้อมตัวอ้างอิงตำแหน่งเมื่อจำเป็น

    ของเดิมข้อความสรุปบอกแค่ว่า 'ต่างที่ "..."' แล้วให้นักศึกษาไปเทียบข้อความยาวสองก้อนเอง
    (เจ้าหน้าที่สั่ง 6 ต.ค. 2569: ควรบอกด้วยว่าต้องแก้ยังไง) ตัวอ้างอิงตำแหน่งใส่เฉพาะตอนที่ข้อความ
    ที่จะลบ/แก้ ไปซ้ำกับที่อื่นในชื่อเดียวกัน (ลบ "การ" ที่ไหน — ในชื่อเรื่องมี "การ" อยู่หลายที่)

    แต่ละข้อต้องทำตามเรียงลำดับหรือสลับลำดับก็ได้ผลเหมือนกัน: ถ้าข้อความที่ข้อหนึ่งยกมาอ้างไปคร่อมจุดแก้
    ของข้อข้างเคียง (พิมพ์ผิดสองที่ห่างกันไม่กี่ตัวอักษร) จะรวมสองจุดเป็นข้อเดียว ไม่ปล่อยให้ข้อแรกแก้ไป
    แล้วข้อที่สองหาข้อความที่อ้างไว้ไม่เจอ
    """
    if len(edits) > _MAX_STEPS:
        return []
    edits = list(edits)
    # จุดแก้ที่ช่วงซ้อนทับกันเองไม่ควรเกิด (ตัวขยายคำกลืนจุดอื่น) ถ้าเกิดแล้วรวมกันจะได้ข้อความผิด ไม่ตอบดีกว่าตอบผิด
    if any(left.end > right.pos for left, right in zip(edits, edits[1:])):
        return []
    while True:
        steps, clash = _steps_once(fg, edits, words)
        if clash is None:
            return steps
        merged = _merge_edits(fg, edits[clash], edits[clash + 1])
        if merged is None:
            return []
        edits[clash:clash + 2] = [merged]


def _analyze_thai(found_s, expected_s, spaces, words=False):
    # สระอำทุกแบบ (ำ · ํา · นํ้า) ตาเห็นเหมือนกันทุกประการ ถ้าไม่รวมก่อนเทียบ จุดต่างจะอ่านออกมาว่า
    # 'ต่างที่ "นํา" ต้องเป็น "นำ"' ซึ่งเจ้าหน้าที่และนักศึกษามองไม่เห็นว่าต่างตรงไหน (thai_text.fold_sara_am)
    # ตัวเล็กบน/ล่างที่เก็บคนละลำดับ ("ท่ี" กับ "ที่") ก็เช่นกัน — เรียงลำดับมาตรฐานก่อน (_canonical_marks)
    result = _thai_edits(_canonical_marks(fold_sara_am(found_s)),
                         _canonical_marks(fold_sara_am(expected_s)), spaces)
    if result is None or not result[1]:
        return _NO_DIFF
    fg, edits = result
    return DiffAnalysis(_edit_phrases(fg, edits, words), tuple(_edit_steps(fg, edits, words)))


def _edit_phrases(fg, edits, words=False):
    """จุดต่างทุกจุดเป็นประโยคบอกเล่า (ต่อท้าย "ที่พบ" บนการ์ด)

    words=True (อัปเดต 2.0): จุดที่ผิดกลางคำ (ตก/เกิน/สะกดผิดบางตัว) บอกเป็นคำทั้งคำ — 'ต่างที่ "บัณทิต" ต้องเป็น "บัณฑิต"'
    แทน 'ต่างที่ "ทิ" ต้องเป็น "ฑิ"' · จุดที่เป็นคำทั้งคำ ('มี "ใน" เกินมา') และจุดที่ตัวตัดคำเชื่อไม่ได้คงแบบเดิม
    จุดแก้หลายจุดที่ขยายแล้วอยู่ในคำเดียวกันรวมเป็นประโยคเดียว
    """
    plain = [_edit_phrase(e) for e in edits]
    if not (words and thai_words.available()):
        return ' และ '.join(plain)
    dictionary = _DictEdges(fg, edits)
    if dictionary.cuts is None:
        return ' และ '.join(plain)
    wide = {}
    for k, edit in enumerate(edits):
        if edit.kind == 'space_extra' or not dictionary.usable(k) or dictionary.whole_words(k):
            continue
        lo, hi = next(dictionary.left_cuts(k), None), next(dictionary.right_cuts(k), None)
        if lo is not None and hi is not None and (lo, hi) != (edit.pos, edit.end):
            wide[k] = (lo, hi)
    if not wide:
        return ' และ '.join(plain)
    groups = []
    for k in sorted(range(len(edits)), key=lambda k: (edits[k].pos, edits[k].end)):
        lo, hi = wide.get(k, (edits[k].pos, edits[k].end))
        if groups and lo < groups[-1]['hi'] and (k in wide or groups[-1]['wide']):
            groups[-1]['hi'] = max(groups[-1]['hi'], hi)
            groups[-1]['ks'].append(k)
            groups[-1]['wide'] = True
        else:
            groups.append({'lo': lo, 'hi': hi, 'ks': [k], 'wide': k in wide})
    out = []
    for group in groups:
        if not group['wide']:
            out.append(plain[group['ks'][0]])
            continue
        lo, hi, at, want = group['lo'], group['hi'], group['lo'], []
        for k in group['ks']:
            want += [''.join(fg[at:edits[k].pos]), _replacement(edits[k])]
            at = edits[k].end
        want.append(''.join(fg[at:hi]))
        out.append(f'ต่างที่ "{"".join(fg[lo:hi]).strip()}" ต้องเป็น "{"".join(want).strip()}"')
    return ' และ '.join(out)


def _word_steps(words, tag, i1, i2, got, want):
    """วิธีแก้ของจุดต่างระดับคำ (อังกฤษ) — ตัวอ้างอิงตำแหน่งคือคำที่อยู่ก่อนหน้า (ยืดจนไม่ซ้ำ)

    ใส่ตัวอ้างอิงเฉพาะเมื่อจำเป็น: ขาดคำ = ต้องบอกว่าเติมตรงไหนเสมอ ส่วนลบ/แก้ ใส่ต่อเมื่อคำนั้น
    มีซ้ำอยู่ในชื่อเรื่องเดียวกัน (ลบ "THE" ตัวไหน)
    """
    span = words[i1:i2]

    def count(seq):
        return sum(1 for k in range(len(words) - len(seq) + 1) if words[k:k + len(seq)] == seq)

    anchor = ''
    if i1 > 0 and (tag == 'insert' or (span and count(span) > 1)):
        for size in (1, 2, 3):
            before = words[max(0, i1 - size):i1]
            if count(before + span) == 1:
                break
        anchor = ' '.join(before)
    if tag == 'insert':
        if anchor:
            return f'ให้เติม "{want}" หลัง "{anchor}"'
        return f'ให้เติม "{want}" หน้า "{words[0]}"' if words else f'ให้เติม "{want}"'
    if tag == 'delete':
        return f'ให้ลบ "{got}" ที่อยู่หลัง "{anchor}" ออก' if anchor else f'ให้ลบ "{got}" ออก'
    if anchor:
        return f'ให้แก้ "{got}" ที่อยู่หลัง "{anchor}" เป็น "{want}"'
    return f'ให้แก้ "{got}" เป็น "{want}"'


def _case_word_entry(words, k, got, want):
    """คำที่ต่างแค่ตัวพิมพ์ (case=True ของ _legacy_diff) → (ประโยค, วิธีแก้)

    ตัดเครื่องหมายที่ติดคำซึ่งเหมือนกันทั้งสองฝั่งออก ("ANOPHELES:" → "ANOPHELES") ถ้อยคำเจ้าของไม่มีเครื่องหมายพวกนี้
    คำที่ตัดแล้วไปซ้ำกับส่วนอื่นของชื่อเรื่อง ใช้คำเต็มแทน คำสั่งแก้จึงยังชี้ได้ที่เดียว
    """
    head = len(got) - len(got.lstrip(_WORD_EDGE_MARKS))
    tail = len(got) - len(got.rstrip(_WORD_EDGE_MARKS))
    core_got, core_want = got[head:len(got) - tail], want[head:len(want) - tail]
    shared = got[:head] == want[:head] and got[len(got) - tail:] == want[len(want) - tail:]
    if not (shared and core_got and ' '.join(words).count(core_got) == 1):
        core_got, core_want = got, want
    return (f'ต่างที่ "{core_got}" ต้องเป็น "{core_want}"',
            _word_steps(words, 'replace', k, k + 1, core_got, core_want))


_WORD_EDGE_MARKS = ".,:;!?()[]{}\"'“”‘’"
_CASE_WORDS_MAX = 3


def _legacy_diff(a, b, keyfn, join, words, case=False):
    """จุดต่างของข้อความที่ไม่มีอักษรไทย: ระดับคำ (อังกฤษหลายคำ) หรือระดับตัวอักษร (คำเดียว/รหัส)"""
    matcher = difflib.SequenceMatcher(None, keyfn(a), keyfn(b))
    if matcher.ratio() < 0.5:
        return _NO_DIFF
    parts, steps = [], []
    # case=True (ข้อชื่อเรื่อง): คำที่ keyfn เทียบแล้วตรงแต่ตัวพิมพ์ต่าง ต้องบอกด้วย เมื่อมีคำผิดอื่นอยู่แล้ว (เจ้าของ 3 พ.ย. 2569
    # "ตัวพิมพ์ไม่ตรงแบบนี้ถือว่าผิดนะ" — เดิมบอกแค่ "FOR" เป็น "OF" นักศึกษาแก้ตามแล้วชื่อสามัญทางวิทยาศาสตร์ยังผิด)
    # ต่างแค่ตัวพิมพ์อย่างเดียวคงตามเดิม (analyze_case_diff) · เกินสามคำ = ทั้งประโยคเขียนคนละแบบ ไม่ไล่ทีละคำ (กติกาเดียวกับ _case_pairs)
    case_entries = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            if case and words:
                # ต่างแค่ชนิดขีด/อัญประกาศ (fold_dashes) ไม่ใช่ตัวพิมพ์ต่าง — อัปเดต 1.12.2
                case_entries += [(len(parts), _case_word_entry(a, i1 + k, a[i1 + k], b[j1 + k]))
                                 for k in range(i2 - i1) if fold_dashes(a[i1 + k]) != fold_dashes(b[j1 + k])]
            continue
        got, want = join(a[i1:i2]), join(b[j1:j2])
        # ช่องว่างล้วนไม่ต้องพูดถึง — ข้อความที่ถูกต้องมีให้อยู่แล้วในบรรทัดถัดมา
        if not got.strip() and not want.strip():
            continue
        # ต่างกันแค่ช่องว่างระหว่างคำอังกฤษหรือข้างขีด ("CUSTOMER-EVIDENCE-BASED" กับ "CUSTOMER- EVIDENCE-BASED" ·
        # "OFTHE" กับ "OF THE") ไม่เป็นจุดผิด: ไม่บอกทั้งการ์ดและข้อความสรุป และไม่นับรวมในเกณฑ์ชี้จุด
        # (เจ้าของ 18 พ.ย. 2569 "การเว้นวรรค ... ไม่น่าจะเป็นประเด็นที่ต้องแก้" · กติกาเดิม ต่างแค่ช่องว่างล้วนไม่เป็นจุดผิด)
        # บรรทัด "ต้องแก้ไขเป็น" ยังยกค่าจากระบบทั้งชื่อเหมือนเดิม · ช่องว่างเกินระหว่างไทย-ไทยอยู่อีกทาง (_thai_edits) คงเดิม
        if got.replace(' ', '') == want.replace(' ', ''):
            continue
        if not want:
            parts.append(f'มี "{got}" เกินมา')
            kind = 'delete'
        elif not got:
            parts.append(f'ขาด "{want}"')
            kind = 'insert'
        else:
            parts.append(f'ต่างที่ "{got}" ต้องเป็น "{want}"')
            kind = 'replace'
        if words:
            steps.append(_word_steps(a, kind, i1, i2, got, want))
    if not parts:
        return _NO_DIFF
    if case_entries and len(case_entries) <= _CASE_WORDS_MAX:
        # แทรกตามตำแหน่งในชื่อเรื่อง คำสั่งแก้จึงเรียงตามที่อ่าน
        for offset, (at, (part, step)) in enumerate(case_entries):
            parts.insert(at + offset, part)
            steps.insert(at + offset, step)
    if not words:
        # คำเดียวหรือรหัส: ไล่ทีละตัวอักษรอ่านยาก บอกให้แก้ทั้งคำเลย
        whole_a, whole_b = join(a), join(b)
        steps = [f'ให้แก้ "{whole_a}" เป็น "{whole_b}"'] if len(whole_a) <= 80 else []
    elif len(steps) > _MAX_STEPS:
        steps = []
    return DiffAnalysis(' และ '.join(parts), tuple(steps))


def _analyze_latin(found_s, expected_s, case=False):
    # อังกฤษหลายคำ: ลองเทียบระดับคำก่อน (อ่านง่าย เห็นเป็นคำ) ถ้าทุกคำต่างกัน
    # จนเทียบไม่ได้ ค่อยตกไปเทียบระดับตัวอักษร (เช่น "LITTERATURE" ต่าง T กับ S)
    if re.search(r'[A-Za-z]', expected_s) and ' ' in expected_s.strip():
        # ขีด/อัญประกาศต่างแบบไม่เป็นจุดต่าง (fold_dashes อัปเดต 1.12.2) — เดิมชี้ 'ต่างที่ "BONCHON'S" ต้องเป็น "BONCHON’S"'
        by_word = _legacy_diff(found_s.split(), expected_s.split(),
                               lambda xs: [fold_dashes(x).upper() for x in xs], ' '.join, True, case)
        if by_word.text:
            return by_word
    return _legacy_diff(_graphemes(found_s), _graphemes(expected_s),
                        lambda xs: [fold_dashes(x) for x in xs], ''.join, False)


def analyze_diff(found, expected, spaces=False, case=False, words=True, dashes=False):
    """ชี้ว่า 'ข้อความที่พบ' ต่างจาก 'ข้อความที่ถูกต้อง' ตรงไหน และต้องแก้ยังไง

    คืน DiffAnalysis(text, steps) — text = จุดต่างเป็นประโยคบอกเล่า steps = วิธีแก้ทีละคำสั่ง
    ว่างทั้งคู่เมื่อตรงกันอยู่แล้ว หรือต่างกันมากจนการชี้จุดไม่ช่วย (ให้ดูข้อความที่ถูกต้องแทน)

    - ข้อความที่มีอักษรไทย: เทียบระดับ "ตัวอักษรที่คนมองเห็น" โดยไม่สนช่องว่าง ชี้เป็นคำที่อ่านออก
      (ขาด "กีฬา") และบอกช่องว่างเกินระหว่างอักษรไทยเมื่อ spaces=True
    - อังกฤษที่มีช่องว่าง: เทียบระดับคำ (เช่น ต่างที่ "REQUIREMENT" ต้องเป็น "REQUIREMENTS")
    - dashes=True ขีดกลางนับเป็นตัวอักษร (ชื่อนักศึกษา อัปเดต 2.4) — ต่างแค่ขีดก็ชี้คำนั้น ("JAI-DEE" ต้องเป็น "JAIDEE")
    """
    found_s, expected_s = soft(found), soft(expected)
    # ตรงกันทุกตัวอักษรรวมวรรณยุกต์/สระ/ำ = ไม่มีอะไรต้องชี้ (ต่างแค่ช่องว่าง/วรรคตอนยังไม่นับเหมือนเดิม)
    if not found_s or not expected_s or same_spelling(found_s, expected_s, dashes):
        return _NO_DIFF
    if _THAI_LETTER.search(expected_s):
        analysis = _analyze_thai(found_s, expected_s, spaces, words)
    else:
        analysis = _analyze_latin(found_s, expected_s, case)
    if analysis.text and marks_only_difference(found_s, expected_s):
        return analysis._replace(marks_only=True)
    return analysis


def describe_diff(found, expected, spaces=False):
    """ชี้ว่า 'ข้อความที่พบ' ต่างจาก 'ข้อความที่ถูกต้อง' ตรงไหน อย่างไร

    คืน '' ถ้าต่างกันมากจนการชี้จุดไม่ช่วย (ให้ผู้ใช้ดูข้อความเต็มที่ให้ไว้แทน)

    เขียนเป็นคำพูด ไม่ใช้ลูกศร — เจ้าหน้าที่สั่งว่าคำอธิบายไม่ต้องใช้สัญลักษณ์เยอะ
    ข้อความที่คืนมา "ต่อท้ายประโยคได้เลย" คือมีคำเชื่อมของตัวเองมาพร้อม เพราะคำเชื่อม
    ที่เหมาะกับแต่ละกรณีไม่เหมือนกัน ("ต่างที่ ก ต้องเป็น ข" แต่ "ขาด ก" / "มี ก เกินมา"
    ซึ่งถ้าเอา "ต่างที่" ไปนำหน้าจะกลายเป็น "ต่างที่ มี S เกินมา" ที่อ่านไม่เป็นภาษาคน)

    เรื่องช่องว่าง (ถ้อยคำของเจ้าหน้าที่สองครั้งที่ดูเหมือนขัดกัน — ใช้ได้ทั้งคู่):
      - ก.ย. 2569 "ต่างกันแค่ช่องว่าง = ไม่ต้องพูดถึง" เพราะชื่อเรื่องไทยถูกตัดขึ้นบรรทัดใหม่
        2-3 บรรทัด การต่อบรรทัดด้วยช่องว่างทำให้จุดตัดทุกจุดกลายเป็น 'มี " " เกินมา' ที่มองไม่เห็น
        ว่าในเครื่องหมายคำพูดคืออะไร (เล่มจริง ก.ย. 2569) เจ้าหน้าที่ลบทิ้งทั้งหมดก่อนส่ง
      - 6 ต.ค. 2569 "กรณีที่เป็นเว้นวรรคก็ควรบอก" (เล่มจริง ต.ค. 2569 ที่ระบบบอก 'ต่างที่'
        ซึ่งส่วนหนึ่งคือรอยตัดบรรทัดล้วน ๆ ไม่มีช่องว่างจริงในเล่ม)
      จึงแก้ที่ต้นเหตุ: รอยตัดบรรทัดไม่ถูกต่อด้วยช่องว่างอีก (_join_wrapped) แล้วบอกช่องว่างเกินระหว่าง
      อักษรไทยด้วยถ้อยคำที่อ่านออก ("มีช่องว่างเกินระหว่าง "ในระบบ" กับ "บริหาร"") เมื่อผู้เรียก
      ส่ง spaces=True — ช่องว่างล้วน (ข้อความอื่นตรงกันทุกตัว) ยังไม่เป็นจุดผิดเหมือนเดิม
      เพราะ norm() ตัดช่องว่างทิ้งก่อนเทียบ
    """
    return analyze_diff(found, expected, spaces).text


def _case_pairs(found, expected):
    got, want = soft(found).split(), soft(expected).split()
    if len(got) != len(want):
        return []
    # คำที่ต่างกันแค่ชนิดขีดไม่นับ (fold_dashes) — ส่วนที่ต่างตัวพิมพ์ด้วยยังชี้ตามเดิม โดยยกคำตามที่เล่มพิมพ์
    pairs = [(a, b) for a, b in zip(got, want)
             if fold_dashes(a) != fold_dashes(b)
             and fold_dashes(a).casefold() == fold_dashes(b).casefold()]
    # เกินสามคำแปลว่าทั้งประโยคเขียนคนละแบบ (เล่มใช้ Sentence case ทั้งชื่อเรื่อง)
    # ไล่ทีละคำจะยาวจนไม่ช่วยอะไร ให้ดูข้อความที่ถูกต้องในบรรทัดถัดไปแทน
    return pairs if len(pairs) <= 3 else []


def analyze_case_diff(found, expected):
    """ชี้คำที่ต่างกัน "แค่ตัวพิมพ์เล็ก-ใหญ่" — analyze_diff มองไม่เห็นเพราะเทียบแบบตัวใหญ่หมด

    เจ้าหน้าที่ยืนยัน (ก.ย. 2569) ว่าตัวพิมพ์เล็ก-ใหญ่ที่ต่างกันถือว่า "ไม่ตรง" ต้องฟ้อง
    แต่ของเดิมฟ้องแล้วไม่บอกว่าต่างตรงไหน รายงานจึงขึ้นสองบรรทัดที่หน้าตาเหมือนกันเป๊ะ
    (เล่มจริง 6237391 EGCH/M: เล่มพิมพ์ "NI-BASED" ระบบมี "Ni-BASED" ซึ่งเป็นสัญลักษณ์
    ธาตุ) เจ้าหน้าที่กับนักศึกษาต้องไล่สายตาทีละตัวอักษรเอง

    ว่างเมื่อจำนวนคำไม่เท่ากัน หรือไม่มีคำไหนต่างแค่ตัวพิมพ์ — ให้ analyze_diff
    ที่เรียกก่อนหน้าเป็นคนอธิบายแทน
    """
    pairs = _case_pairs(found, expected)
    if not pairs:
        return _NO_DIFF
    # คำนำหน้าเขียนครั้งเดียว แล้วไล่คู่ต่อกันด้วย " และ " เหมือน describe_diff
    # (ซ้ำคำนำหน้าทุกคู่จะอ่านยากเมื่อต่างหลายคำ)
    body = " และ ".join(f'"{a}" ต้องเป็น "{b}"' for a, b in pairs)
    return DiffAnalysis(
        f"ต่างที่ตัวพิมพ์เล็ก-ใหญ่ {body}",
        tuple(f'ให้แก้ตัวพิมพ์เล็ก-ใหญ่ "{a}" เป็น "{b}"' for a, b in pairs))


def analyze_word_diff(found, expected):
    """ชี้คำที่พิมพ์ต่างจากข้อมูลอนุมัติ ทั้งตัวพิมพ์เล็ก-ใหญ่และวรรคตอนในคำ (ขีด/ขีดยาว)

    analyze_diff ไม่สนตัวพิมพ์และวรรคตอน ส่วน analyze_case_diff ดูแค่ตัวพิมพ์ คำที่ต่างทั้งสองอย่าง
    จึงไม่มีใครชี้ — เล่มจริง ต.ค. 2569 พิมพ์คำหนึ่งในชื่อเรื่องเป็นตัวใหญ่ทั้งคำ + ขีดยาว (–) แต่ระบบ
    เป็น "Xx-YYY" (ขีดสั้น) รายงานขึ้นชื่อเรื่องยาวสองก้อนที่ดูเหมือนกันโดยไม่บอกว่าต่างตรงไหน
    ใช้กติกาเดียวกับ analyze_case_diff: จำนวนคำต้องเท่ากัน และต่างไม่เกินสามคำ
    """
    got, want = soft(found).split(), soft(expected).split()
    if len(got) != len(want):
        return _NO_DIFF
    pairs = [(a, b) for a, b in zip(got, want) if fold_dashes(a) != fold_dashes(b)]
    if not pairs or len(pairs) > 3:
        return _NO_DIFF
    body = " และ ".join(f'"{a}" ต้องเป็น "{b}"' for a, b in pairs)
    return DiffAnalysis(f"ต่างที่ {body}",
                        tuple(f'ให้แก้ "{a}" เป็น "{b}"' for a, b in pairs))


def describe_case_diff(found, expected):
    return analyze_case_diff(found, expected).text


class DetailText(str):
    """ข้อความ "ที่พบ" ที่พกวิธีแก้เป็นข้อ ๆ มาด้วย — เป็น str ธรรมดาทุกประการ

    Report.add เก็บ diff_tail (ท่อนจุดต่างท้ายข้อความ) กับ fix_steps ไว้กับข้อนั้น ข้อความสรุป
    จึงถอดท่อนจุดต่างออกจากบรรทัดที่พบ แล้วเขียนวิธีแก้เป็นคำสั่งทีละบรรทัดแทน
    """
    diff_tail = ""
    fix_steps = ()
    # ต่างเฉพาะวรรณยุกต์/สระบน-ล่าง/การันต์/ำ — Report.add ใช้ตัดสินสีเมื่อฟอนต์ของเล่มเพี้ยน
    marks_only = False
    title_differs = False
    # ข้อชื่อเรื่อง: ประโยคนำของข้อความสรุป (title_mismatch_detail) — ข้ออื่นว่าง
    title_lead = ""

    def __new__(cls, text, diff_tail="", fix_steps=(), marks_only=False):
        obj = super().__new__(cls, text)
        obj.diff_tail = diff_tail
        obj.fix_steps = tuple(fix_steps)
        obj.marks_only = bool(marks_only)
        return obj


def found_with_diff(base, analysis):
    """ข้อความ "ที่พบ" ต่อท้ายด้วยจุดต่าง (ถ้ามี) พร้อมวิธีแก้ที่ข้อความสรุปจะใช้"""
    if not analysis.text:
        return DetailText(base, marks_only=analysis.marks_only)
    return DetailText(f"{base} {analysis.text}", analysis.text, analysis.steps,
                      marks_only=analysis.marks_only)


def _letters_keep_case(text):
    """ตัวอักษรและตัวเลขล้วน โดย "คงตัวพิมพ์เล็ก-ใหญ่ไว้" — norm() แปลงเป็นตัวใหญ่หมด

    คงตัวสะกดไทยครบด้วย (วรรณยุกต์ สระบน-ล่าง การันต์ ำ — ดู spelling_key) เพราะผู้เรียกใช้ตัดสินว่า
    "ต่างเฉพาะวรรคตอน/ช่องว่าง" ซึ่งผ่านได้ (สีเหลือง) — ถ้าตัดตัวเล็กทิ้ง ชื่อปริญญาที่สะกดวรรณยุกต์ผิด
    จะหลุดเป็นเหลืองผ่าน ทั้งที่เป็นสะกดผิด (เจ้าหน้าที่สั่ง 6 ต.ค. 2569 ให้เป็นแดง)
    """
    units = _spelling_units(text, keep_case=True)
    return _UNIT_SEP + _UNIT_SEP.join(units) + _UNIT_SEP if units else ''


def degree_differs_only_in_spacing(expected, page_text, abstract=False):
    """ชื่อปริญญาบนหน้านี้ต่างจากข้อมูลอนุมัติ "เฉพาะวรรคตอน/ช่องว่าง" หรือไม่

    เป็นเงื่อนไขของข้อสังเกตสีเหลือง "ต่างเฉพาะวรรคตอน/ช่องว่าง" ซึ่งผ่านได้ ของเดิมเทียบ
    ด้วย norm() ที่แปลงเป็นตัวใหญ่ทั้งหมด ชื่อปริญญาที่ต่างกันแค่ตัวพิมพ์เล็ก-ใหญ่
    ("MASTER OF SCIENCE" กับ "Master of Science") จึงตกกิ่งนี้ ได้สีเหลืองพร้อมคำอธิบาย
    ที่ผิด แล้วเล่มผ่านได้ — ตัวพิมพ์ผิดต้องเป็นแดงเหมือนเดิม (ดู mismatch_detail)

    ค้นเฉพาะส่วนที่บรรทัดชื่อปริญญาอยู่ได้ (degree_line_search_text) — เล่มจริง ก.ย. 2569 พิมพ์
    "MASTER OF CLINICAL TROPICAL MEDICINE" แทนตัวย่อ "M.C.T.M." แต่ค้นทั้งหน้าแล้วไปเจอ "MCTM"
    ในรหัสนักศึกษา "6838776 TMCT/M" จึงตอบว่าต่างแค่วรรคตอน ได้สีเหลืองผ่านทั้งที่ผิดคนละคำ
    """
    want = _letters_keep_case(expected)
    return bool(want) and want in _letters_keep_case(degree_line_search_text(page_text, abstract))


def mismatch_detail(label, compared, expected=''):
    """Make small differences visible instead of silently accepting fuzzy matches.

    ถ้าส่ง expected มาด้วย จะต่อท้ายว่า "ต่างที่ ..." ชี้ตำแหน่ง/วิธีที่ผิด และเก็บวิธีแก้เป็นข้อ ๆ
    ไว้ให้ข้อความสรุป (DetailText)
    """
    # เขียนให้เหมือนคนพูด: บอกว่า "ในเล่มเขียนว่าอะไร" ก่อน แล้วค่อยบอกว่าต่างยังไง
    # (ของเดิมขึ้นต้นด้วยคำตัดสินแบบระบบ เช่น "ชื่อบทข้อความไม่ตรง:" และมีคะแนน
    #  ความใกล้เคียงซึ่งเจ้าหน้าที่เอาไปใช้อะไรไม่ได้)
    detail = f'{label}ในเล่มเขียนว่า "{compared["actual"]}"'
    # ชี้จุดต่างเฉพาะเมื่อใกล้เคียงกัน (typo/ตัวพิมพ์) — ถ้าเป็นคนละข้อความ
    # (mismatch) การไล่ทีละตัวอักษรจะรกและสับสน ให้ดูข้อความที่ถูกต้องแทน
    analysis = analyze_diff(compared['actual'], expected, dashes=compared.get('dashes', False)) \
        if expected and compared['status'] in ('typo', 'case') else _NO_DIFF
    # ถ้าชี้จุดต่างได้แล้ว ไม่ต้องบอกซ้ำว่า "พิมพ์ผิดเล็กน้อย" — จุดต่างบอกอยู่ในตัว
    if analysis.text:
        return found_with_diff(detail, analysis)
    if compared['status'] == 'case':
        detail += ' ต่างกันแค่ตัวพิมพ์เล็ก-ใหญ่'
    elif compared['status'] == 'typo':
        detail += ' พิมพ์ผิดเล็กน้อย'
    return DetailText(detail, marks_only=compared.get('marks_only', False))


# ---------- "ชื่อเรื่องนี้เป็นภาษาอะไร" ----------
# ชื่อเรื่องภาษาไทยจำนวนมากมีอักษรอังกฤษปนอยู่จริง — ชื่อเทคโนโลยี ตัวย่อ ชื่อสารเคมี
# เช่น "การศึกษา COVID-19 mRNA vaccine booster ในผู้สูงอายุ" ซึ่งอักษรอังกฤษเกินครึ่ง
# บรรทัด ถ้าตัดสินด้วย "มีอักษรอังกฤษ = เป็นชื่อเรื่องภาษาอังกฤษ" หรือด้วยสัดส่วน
# ตัวอักษร จะตัดสินผิดทันที ส่วนชื่อเรื่องภาษาอังกฤษไม่มีอักษรไทยปนเลยสักตัว
# "การมีอักษรไทย" จึงเป็นตัวแยกสองภาษาที่เชื่อถือได้ทางเดียว
_THAI_LETTER = re.compile(r'[ก-๙]')
_LATIN_LETTER = re.compile(r'[A-Za-z]')


def title_script(text):
    """ภาษาของข้อความหนึ่งช่วง: "thai" / "en" / "" (ไม่มีตัวอักษรของภาษาใดเลย)"""
    if _THAI_LETTER.search(text or ""):
        return "thai"
    if _LATIN_LETTER.search(text or ""):
        return "en"
    return ""


def approved_title(approved, script):
    """ชื่อเรื่องภาษาที่ต้องการ เอาจากข้อมูลระบบ (eThesis/บฑ.1) เท่านั้น

    ไม่เดาชื่อเรื่องจากหน้ากระดาษเอง เพราะกฎนี้ตัดสินว่า "หน้านี้มีชื่อเรื่องอีกภาษา
    อยู่ด้วยหรือไม่" ถ้าเดาเองแล้วเดาผิด จะสั่งให้นักศึกษาลบข้อความที่ถูกต้องออก

    คืน "" เมื่อช่องนั้นกรอกเป็นภาษาอื่นหรือไม่ได้กรอก — หลักสูตรนานาชาติกรอก
    ช่องชื่อเรื่องภาษาไทยเป็น "-" ซึ่งไม่ใช่ชื่อเรื่องภาษาไทย จึงไม่มีอะไรให้เทียบ
    ถ้าข้อมูลระบบสลับช่องกันไว้ก็คืน "" เช่นกัน ดีกว่าเทียบผิดช่องแล้วฟ้องมั่ว
    """
    value = soft((approved or {}).get("title_th" if script == "thai" else "title_en", "") or "")
    return value if title_script(value) == script else ""


# เกณฑ์ตัดสินว่า "ชื่อเรื่องนี้ถูกพิมพ์อยู่บนหน้านี้จริง"
#
# วัดกับเล่มจริงสามเล่มและกับชื่อเรื่องไทยที่มีอักษรอังกฤษปน:
#   หน้าที่ไม่มีชื่อเรื่องอีกภาษาจริง ๆ ได้สูงสุด 0.21
#   หน้าที่พิมพ์ชื่อเรื่องอีกภาษาไว้จริง ได้ 0.69 ขึ้นไป (ครบทั้งชื่อได้ 1.0)
# ตั้งไว้กลางช่องว่างนั้น กฎนี้สั่งให้ "ลบข้อความออก" การฟ้องผิดจึงเสียหายกว่าการปล่อย
TITLE_ON_PAGE_MIN = 0.6


def title_printed_on_page(page_text, title, min_ratio=TITLE_ON_PAGE_MIN):
    """ข้อความบนหน้านี้ที่เป็นชื่อเรื่องดังกล่าว (คืน "" ถ้าไม่มี)

    เทียบเฉพาะช่วงข้อความที่เป็น "ภาษาเดียวกับชื่อเรื่องที่กำลังหา" — ชื่อเรื่องไทยที่มี
    อักษรอังกฤษปนจะไปคล้ายชื่อเรื่องภาษาอังกฤษของตัวเองเสมอ (วัดได้ 0.59 ในเล่มที่
    ชื่อไทยเป็น "การศึกษา COVID-19 mRNA vaccine booster ในผู้สูงอายุ") ถ้าไม่กรองภาษา
    ก่อน หน้าปกไทยที่ถูกต้องจะโดนฟ้องว่ามีชื่อเรื่องภาษาอังกฤษ ช่วงที่มีอักษรไทย
    ถือเป็นข้อความภาษาไทยเสมอ ต่อให้มีอักษรอังกฤษปนอยู่มากแค่ไหน
    """
    want = title_script(title)
    target = norm(title)
    if not want or not target:
        return ""
    lines = [soft(line) for line in (page_text or "").splitlines() if soft(line)]
    best, best_ratio = "", 0.0
    for start in range(len(lines)):
        for span in range(1, 5):
            if start + span > len(lines):
                break
            window = _join_wrapped(lines[start:start + span])
            if title_script(window) != want:
                continue
            ratio = difflib.SequenceMatcher(None, target, norm(window)).ratio()
            if ratio > best_ratio:
                best, best_ratio = window, ratio
    return best if best_ratio >= min_ratio else ""


def _loose_keys(*phrases):
    """ข้อความ template ภาษาไทยในรูปที่ใช้ "หา" — norm() ตัดวรรณยุกต์/สระบน-ล่าง ช่องว่างทิ้ง (ดู _starts_loosely)"""
    return tuple(norm(phrase) for phrase in phrases)


def _starts_loosely(line, keys):
    """บรรทัดขึ้นต้นด้วยข้อความ template ใน keys โดยไม่สนวรรณยุกต์ สระบน-ล่าง และช่องว่าง

    ใช้ "หา" ขอบเขตของบล็อกบนหน้า ไม่ใช่ตัดสินว่าสะกดถูก (ตัดสินด้วย spelled_in ที่อื่น) — ฟอนต์บางตัวทำ
    วรรณยุกต์หายจริง เล่มจริง ต.ค. 2569 อ่าน "ได้รับการพิจารณา" ได้ "ไดรับการพิจารณา" ตัวหาที่เทียบตรงตัวจึงไม่เจอ
    จุดจบของชื่อเรื่องบนหน้าลงนาม แล้วกินประโยค template ชื่อปริญญา วันที่ และหัวข้อกรรมการไปเป็นชื่อเรื่องด้วย
    กลายเป็นข้อแดง "ชื่อเรื่องไม่ตรง" ทั้งที่เล่มพิมพ์ชื่อเรื่องถูก
    """
    head = norm(line)
    return any(head.startswith(key) for key in keys)


# คำนำหน้าบล็อกชื่อเรื่องบนหน้าลงนาม — ชื่อเรื่องเริ่มบรรทัดถัดจากนี้ (ฝั่งไทยหาแบบไม่สนวรรณยุกต์ ดู _starts_loosely)
_TITLE_LEAD_IN = re.compile(r'^entitled$', re.I)
_TITLE_LEAD_IN_TH = _loose_keys('เรื่อง')
# บรรทัดที่บอกว่าบล็อกชื่อเรื่องจบแล้ว (ข้อความ template ที่ตามหลังชื่อเรื่องเสมอ)
_TITLE_STOP = re.compile(
    r'^(?:was\s+submitted\s+to'
    r'|A\s+(?:THESIS|THEMATIC\s+PAPER|DISSERTATION|MASTER|DOCTOR)'
    r'|ABSTRACT|FACULTY\s+OF)', re.I)
# "นับเป็นส่วนหนึ่งของการศึกษา" = ประโยค template หน้าลงนามที่ตกคำนำ "ได้รับการพิจารณาให้" (มีข้อแจ้งแยกที่ FRONT.APPROVAL)
# เล่มจริง 11 พ.ย. 2569: ไม่มีคำนี้ในรายการ ชื่อเรื่องบนการ์ดจึงยาวต่อไปถึงประโยค template ชื่อปริญญา และวันที่
# ใช้ท่อนยาวถึง "ของการศึกษา" ไม่ให้บรรทัดชื่อเรื่องที่บังเอิญขึ้นต้นด้วย "นับเป็น..." ถูกตัด
_TITLE_STOP_TH = _loose_keys('ได้รับการพิจารณา', 'นับเป็นส่วนหนึ่งของการศึกษา', 'วิทยานิพนธ์นี้เป็นส่วนหนึ่ง',
                             'สารนิพนธ์นี้เป็นส่วนหนึ่ง', 'การค้นคว้าอิสระนี้เป็นส่วนหนึ่ง',
                             'บทคัดย่อ', 'บัณฑิตวิทยาลัย')


def _other_language_title_line(line, title):
    """บรรทัดนี้เป็นชื่อเรื่องอีกภาษา ไม่ใช่ส่วนของชื่อเรื่องที่กำลังหา — ไม่รู้ชื่อเรื่อง = ตอบไม่ได้ ถือว่าไม่ใช่

    ชื่อเรื่องไทยที่มีคำอังกฤษตกบรรทัดเป็นของชื่อเรื่องเอง จึงต้องดูด้วยว่าบรรทัดนั้นไม่อยู่ในชื่อเรื่อง
    """
    if not title or bool(_THAI_LETTER.search(line)) == bool(_THAI_LETTER.search(title)):
        return False
    return norm(line) not in norm(title)


def printed_title(page_text, student_name="", title=""):
    """ชื่อเรื่อง "ตามที่พิมพ์จริง" บนหน้านั้น รวมบรรทัดที่ห่อคำมาให้ครบ

    ต้องหาจากโครงสร้างของหน้า ไม่ใช่หาช่วงที่ "ใกล้เคียงข้อมูลอนุมัติที่สุด" เพราะถ้า
    ชื่อในเล่มกับในระบบเป็นคนละเรื่องกันจริง ๆ การหาช่วงที่ใกล้เคียงจะได้เศษข้อความมั่ว
    เล่มจริงเคยได้บรรทัดเนื้อความบทคัดย่อ ("suitable for future implementation of
    Robotic Process Automation (RPA), and to establish a") มาอ้างว่าเป็นชื่อเรื่อง

    ขอบเขต: เริ่มหลังคำว่า "entitled"/"เรื่อง" (หน้าลงนาม) หรือบรรทัดแรกที่ยาวพอ
    (หน้าปก/หน้าบทคัดย่อ) จบเมื่อเจอข้อความ template ที่ตามหลังชื่อเรื่อง ชื่อนักศึกษา
    หรือบรรทัดชื่อ-รหัสนักศึกษา

    หน้าปก: template เรียง ชื่อเรื่อง → ชื่อนักศึกษา → "A THESIS SUBMITTED ..." /
    "วิทยานิพนธ์นี้เป็นส่วนหนึ่ง..." ตายตัว บรรทัดก่อนประโยคนั้นจึงเป็น "ช่องชื่อ" เสมอ ไม่ใช่ชื่อเรื่อง
    ไม่ว่าชื่อจะสะกดอย่างไร (เจ้าหน้าที่สั่ง 19 ต.ค. 2569 "ถ้าหัวข้อสะกดยังไงในเล่มไม่ตรงก็แค่แจ้ง
    อย่าไปเอาชื่อมารวม" — เดิมหยุดเฉพาะชื่อที่สะกดตรงข้อมูลอนุมัติ ชื่อที่สะกดผิดจึงถูกรวมเข้ามา)
    ยกเว้นเล่มที่ไม่ได้พิมพ์ชื่อไว้เลย ซึ่งบรรทัดในช่องนั้นเป็นท่อนหนึ่งของชื่อเรื่อง (title = ข้อมูลอนุมัติ)
    """
    return _printed_title_block(page_text, student_name, title)[0]


# ---------- หัวกระดาษเหนือบล็อกชื่อเรื่อง (อัปเดต 2.10.2) ----------
# เล่มจริง 30 ธ.ค. 2569: หน้าบทคัดย่อพิมพ์หัวกระดาษแบบย่อ "Fac. of Grad. Studies, Mahidol Univ. iv" ไม่มี "/" —
# _without_running_head ไม่ตัด (ต้องมี "/") และ _ABS_RUNNING_HEAD รู้จักแต่ชื่อเต็ม บล็อกจึงเริ่มที่หัวกระดาษ แล้ว 2.10.1 แจ้งว่า
# หัวกระดาษเป็นคำเกินของชื่อเรื่อง · ไฟล์ Turnitin มีหัวกระดาษ "Page 12 of 83 - Integrity Submission Submission ID ..." ทุกหน้า
# ถดถอยแบบเดียวกัน (หน้าปก) · ตัวนี้ใช้หาจุดเริ่มบล็อกเท่านั้น ไม่ใช่กฎใหม่เรื่องหัวกระดาษ
_PAGE_HEAD_INSTITUTION = re.compile(
    r'\bfac(?:ulty\b|\.|\b)[\s.,]*of[\s.,]*grad(?:uate\b|\.|\b)[\s.,]*stud(?:ies\b|\.|\b)'
    r'|\bmahidol[\s.,]*u(?:niv(?:ersity)?)?(?:\.|\b)|บัณฑิตวิทยาลัย|มหาวิทยาลัยมหิดล|ม\s*\.\s*มหิดล', re.I)
# เฉพาะหน้าของเล่ม ("Integrity Submission") — หน้าของ Turnitin เอง ("Cover Page" / "Integrity Overview") ไม่ใช่หน้าเล่ม คงผลเดิม
# เลขหน้าอาจมีเลขกำกับแหล่งที่ตรงกันของ Turnitin แทรก ("Page 9 9 of 120")
_PAGE_HEAD_TURNITIN = re.compile(r'^page\s+\d+(?:\s+\d+)*\s+of\s+\d+\s*-\s*integrity\s+submission\b.*\bsubmission\s+id\b', re.I)
# ส่วนที่ตามมาในหัวกระดาษได้: ประเภทเล่ม · ชื่อย่อปริญญา (คำที่มีจุด เช่น M.Sc. Ph.D. วท.ม.) และสาขาในวงเล็บ · เลขหน้า
_PAGE_HEAD_TYPE = re.compile(r'\b(?:thesis|thematic\s+paper|independent\s+study|dissertation)\b'
                             r'|วิทยานิพนธ์|สารนิพนธ์|การค้นคว้าอิสระ', re.I)
_PAGE_HEAD_BRACKET = re.compile(r'\([^()]{0,80}\)')   # ตัดก่อน — "M.Sc.(Tech. of Info.)" ไม่งั้นวงเล็บขาดครึ่ง
_PAGE_HEAD_DEGREE = re.compile(r'\S*\.\S*')
_PAGE_HEAD_LABEL = re.compile(r'(?:\d{1,4}|[ivxlcdm]{1,8}|[ก-ฮ])', re.I)
# มีชื่อมหาวิทยาลัยและลงท้ายด้วยเลขหน้าส่วนนำ (โรมันตัวเล็ก/อักษรไทยตัวเดียว) หรือทั้งบรรทัดเป็น "คณะ... มหาวิทยาลัยมหิดล" = หัวกระดาษ
# แม้มีคำอื่น ("Faculty of Medicine Example Hospital, Mahidol University iv") — โรมันตัวใหญ่ไม่นับ ("... MAHIDOL UNIVERSITY PHASE II")
_PAGE_HEAD_ENDS_IN_LABEL = re.compile(r'\s(?:[ivxl]{1,8}|[ก-ฮ])$')
_PAGE_HEAD_FACULTY = re.compile(r'^(?:fac(?:ulty)?\b|graduate\s+studies\b|คณะ|วิทยาลัย|สถาบัน).*'
                                r'(?:\bmahidol[\s.,]*u(?:niv(?:ersity)?)?\.?|มหาวิทยาลัยมหิดล|ม\s*\.\s*มหิดล)$', re.I)


def _title_page_head(line, title=""):
    """บรรทัดนี้เป็นหัวกระดาษ (ชื่อบัณฑิตวิทยาลัย/มหาวิทยาลัยแบบเต็มหรือย่อ + ประเภทเล่ม/ปริญญา/เลขหน้า หรือหัวกระดาษ Turnitin)

    ไม่ใช่หัวกระดาษเมื่อมีคำอื่นปนอยู่ ("QUIET GARDENS AT MAHIDOL UNIVERSITY") หรือเป็นท่อนหนึ่งของชื่อเรื่องที่อนุมัติ
    (ชื่อเรื่องที่ห่อให้ "MAHIDOL UNIVERSITY" อยู่บรรทัดแรก) — ชื่อเรื่องที่มีคำพวกนี้จริงต้องไม่ถูกตัดทิ้ง
    """
    line = (line or '').strip()
    if not line:
        return False
    if _PAGE_HEAD_TURNITIN.match(line):
        return True
    if not _PAGE_HEAD_INSTITUTION.search(line) or (title and norm(line) in norm(title)):
        return False
    if _PAGE_HEAD_ENDS_IN_LABEL.search(line) or _PAGE_HEAD_FACULTY.match(line):
        return True
    rest = _PAGE_HEAD_BRACKET.sub(' ', _PAGE_HEAD_INSTITUTION.sub(' ', line))
    rest = _PAGE_HEAD_DEGREE.sub(' ', _PAGE_HEAD_TYPE.sub(' ', rest)).replace('/', ' ')
    words = rest.split()
    # เลขหน้าอยู่หน้าหรือท้ายหัวกระดาษ
    if words and _PAGE_HEAD_LABEL.fullmatch(words[-1]):
        words.pop()
    if words and _PAGE_HEAD_LABEL.fullmatch(words[0]):
        words.pop(0)
    return not any(re.search(r'[^\W\d_]', word) for word in words)


def _short_title_start(lines, i, title):
    """บรรทัดสั้น (norm ไม่ถึง 8 ตัว) ที่ i เป็นต้นบล็อกชื่อเรื่องหรือไม่ (อัปเดต 2.11 · BUG-006)

    ชื่อเรื่องที่บรรทัดแรกสั้น ("THE" / "AI IN" / "การ") เดิมถูกข้ามเพราะบล็อกเริ่มที่บรรทัดแรกที่ยาวพอ แล้ว 2.10.1 อ่านบล็อกที่ขาด
    คำแรกเป็นชื่อเรื่องผิด · เริ่มที่บรรทัดสั้นได้เมื่อบรรทัดสั้นที่ติดกัน (หลายบรรทัดได้) ต่อกันเป็นต้นของชื่อเรื่องที่อนุมัติ และ
    บรรทัดยาวถัดไปขึ้นต้นตรงกับส่วนที่เหลือของชื่อเรื่อง (4 ตัวแรก) — เลขหน้า "i" "iv" "ก" "ง" ที่บังเอิญเป็นตัวแรกของชื่อเรื่อง
    ("IMPACT…" "การ…") ไม่ผ่าน เพราะบรรทัดถัดไปขึ้นต้นด้วยตัวนั้นซ้ำ · ทั้งชื่อเรื่องอยู่บนบรรทัดสั้นล้วน = ผ่านเมื่อต่อกันได้ครบพอดี
    ตัดสินไม่ได้ = คงผลเดิม (เริ่มที่บรรทัดยาว) · คำเกินที่เป็นบรรทัดสั้นเหนือชื่อเรื่องยังไม่แจ้ง (ข้อจำกัดเดิม)
    """
    want = norm(title)
    if not want:
        return False
    acc = ""
    for line in lines[i:i + 6]:
        if _title_page_head(line, title):
            return False
        letters = norm(line)
        if not letters:
            return False
        if len(letters) >= 8:
            return bool(acc) and want[len(acc):].startswith(letters[:4])
        acc += letters
        if not want.startswith(acc):
            return False
        if acc == want:
            return True
    return False


def _printed_title_block(page_text, student_name="", title=""):
    """printed_title พร้อมบอกว่าบล็อก "จบที่ขอบ" หรือไม่ → (ข้อความ, bounded) (อัปเดต 2.10.1)

    bounded = หยุดเพราะเจอข้อความ template ที่ตามหลังชื่อเรื่อง ชื่อ/บรรทัดชื่อ-รหัสนักศึกษา ช่องชื่อบนหน้าปก
    หรือหัวข้อกรรมการ — ไม่ใช่หมดบรรทัดหรือครบ 6 บรรทัด (กรณีนั้นไม่รู้ว่าบล็อกจบตรงไหนจริง)
    """
    lines = [soft(line) for line in (page_text or '').splitlines() if soft(line)]
    start = None
    for i, line in enumerate(lines):
        if _TITLE_LEAD_IN.match(line.strip()) or norm(line) in _TITLE_LEAD_IN_TH:
            start = i + 1
            break
    if start is None:
        start = next((i for i, line in enumerate(lines)
                      if (len(norm(line)) >= 8 or _short_title_start(lines, i, title))
                      and not _title_page_head(line, title)), None)
    if start is None:
        return "", False
    want_name = norm(_strip_student_title(student_name)) if student_name else ""
    name_slot = _cover_name_slot(lines)
    out = []
    bounded = False
    for i in range(start, min(start + 6, len(lines))):
        line = lines[i]
        if (_TITLE_STOP.match(line.strip()) or _starts_loosely(line, _TITLE_STOP_TH)
                or _ABS_STUDENT_LINE.search(line) or _ABS_COMMITTEE_HEADING.search(line)):
            bounded = True
            break
        if want_name and want_name in norm(line):
            bounded = True
            break
        if i == name_slot and not (title and norm(line) and norm(line) in norm(title)):
            bounded = True
            break
        # หน้าบทคัดย่อพิมพ์ชื่อเรื่องสองภาษาต่อกัน (เล่มจริง 31 ต.ค. 2569) — เดิมยกอีกภาษามารวม วรรณยุกต์เพี้ยนจึงกลายเป็นชื่อเรื่องผิด
        if _other_language_title_line(line, title):
            if out:
                bounded = True
                break
            continue
        out.append(line)
    return _join_wrapped(out).strip(), bounded


# ข้อความ template ที่พิมพ์ต่อจากชื่อนักศึกษาบนหน้าปกเสมอ ทุกภาษาและทุกประเภทเล่ม
# ใช้ชี้ "ช่องของชื่อ" บนหน้าปก ซึ่งไม่มีรหัสนักศึกษาให้ยึดแบบหน้าบทคัดย่อ
#
# ไล่ดูจาก template ครบทั้ง 18 ใบ (นานาชาติ / เล่มอังกฤษของหลักสูตรไทย / เล่มไทย
# คูณสามประเภทเล่ม คูณสองรูปแบบ) ได้ถ้อยคำ 7 แบบ — เล่มการค้นคว้าอิสระภาษาอังกฤษ
# ใช้ "AN INDEPENDENT STUDY" ไม่ใช่ "A ..." จึงต้องรับ "AN" ด้วย
_COVER_NAME_STOP = re.compile(
    r'^AN?\s+(?:THESIS|THEMATIC\s+PAPER|DISSERTATION|INDEPENDENT\s+STUDY)\s+SUBMITTED', re.I)
_COVER_NAME_STOP_TH = _loose_keys('วิทยานิพนธ์นี้เป็นส่วนหนึ่ง', 'สารนิพนธ์นี้เป็นส่วนหนึ่ง',
                                  'การค้นคว้าอิสระนี้เป็นส่วนหนึ่ง')


def _cover_name_slot(lines):
    """ดัชนีบรรทัด "ช่องชื่อนักศึกษา" บนหน้าปก (บรรทัดก่อน "A THESIS SUBMITTED ...") — None ถ้าไม่ใช่หน้าปก"""
    stop = next((i for i, line in enumerate(lines)
                 if _COVER_NAME_STOP.match(line.strip())
                 or _starts_loosely(line, _COVER_NAME_STOP_TH)), 0)
    return stop - 1 if stop >= 1 else None


def cover_printed_name(page_text, title=""):
    """ชื่อนักศึกษา "ตามที่พิมพ์จริง" บนหน้าปก — คืน "" ถ้าชี้ช่องไม่ได้

    template วางชื่อนักศึกษาไว้บรรทัดก่อน "A THESIS SUBMITTED IN PARTIAL FULFILLMENT"
    (หรือ "วิทยานิพนธ์นี้เป็นส่วนหนึ่งของการศึกษาตามหลักสูตร") ช่องของชื่อจึงชี้ได้จาก
    โครงสร้างของหน้า ไม่ใช่จาก "บรรทัดไหนก็ได้ทั้งหน้าที่คล้ายชื่อที่สุด"

    เล่มจริง (ก.ย. 2569) ที่ลืมแก้ placeholder เป็น "FIRSTNAME LASTNAME" ถูกรายงานว่า
    "ชื่อนักศึกษาในเล่มเขียนว่า OF PM2.5 IN NORTHERN THAILAND" ซึ่งเป็นบรรทัดสุดท้าย
    ของชื่อเรื่อง เพราะการวัดความคล้ายให้เศษชื่อเรื่องคะแนนสูงกว่าบรรทัดชื่อจริง
    """
    lines = [soft(line) for line in (page_text or "").splitlines() if soft(line)]
    stop = next((i for i, line in enumerate(lines)
                 if _COVER_NAME_STOP.match(line.strip())
                 or _starts_loosely(line, _COVER_NAME_STOP_TH)), 0)
    if stop < 1:
        return ""
    candidate = lines[stop - 1]
    # เล่มที่ไม่ได้พิมพ์ชื่อไว้เลย จะเหลือบรรทัดสุดท้ายของชื่อเรื่องยืนอยู่ตรงช่องนั้น
    # อย่ารายงานเศษชื่อเรื่องว่าเป็นชื่อนักศึกษา ให้ถอยไปใช้วิธีเดิมแทน
    if title and norm(candidate) and norm(candidate) in norm(title):
        return ""
    return candidate


# ป้ายบทบาทที่ template พิมพ์ไว้ "ใต้ชื่อนักศึกษา" บนหน้าลงนามเสมอ
_SIGNATURE_CANDIDATE_LABEL = re.compile(r'^Candidate', re.I)
_SIGNATURE_CANDIDATE_LABEL_TH = _loose_keys('ผู้วิจัย', 'ผู้เขียน')


def signature_printed_name(page_text):
    """ชื่อนักศึกษา "ตามที่พิมพ์จริง" บนหน้าลงนาม — คืน "" ถ้าชี้ช่องไม่ได้

    template พิมพ์ป้ายบทบาทไว้ใต้ชื่อนักศึกษาเสมอ ("Candidate" / "ผู้วิจัย") ช่องของชื่อ
    จึงคือบรรทัดเหนือป้ายนั้น การดึงข้อความรวมสองคอลัมน์เป็นบรรทัดเดียว ชื่อของ
    นักศึกษาอยู่คอลัมน์ซ้ายจึงเป็นท่อนแรกก่อนจุลภาค

    ถ้าปล่อยให้วัดความคล้ายทั้งหน้าแทน เล่มที่ชื่อไม่ตรงจะถูกรายงานว่าเล่มเขียนชื่อ
    นักศึกษาว่า "Mahidol University" หรือ "Management)" (วัดจากเล่มจริงสองเล่ม)
    """
    lines = [soft(line) for line in (page_text or "").splitlines() if soft(line)]
    for i, line in enumerate(lines):
        if i and (_SIGNATURE_CANDIDATE_LABEL.match(line.strip())
                  or _starts_loosely(line, _SIGNATURE_CANDIDATE_LABEL_TH)):
            return _strip_student_title(lines[i - 1].split(",")[0].strip())
    return ""


def _title_as_printed(compared, page_text, expected, student_name=""):
    """แทน "ช่วงที่ใกล้เคียงที่สุด" ด้วยชื่อเรื่องตามที่พิมพ์จริง เมื่อหาบล็อกชื่อเรื่องเจอ

    ใช้เฉพาะตอนที่ยังไม่ตรง — ถ้าตรงอยู่แล้วไม่ต้องแตะ
    ถ้าหาบล็อกไม่เจอ คงค่าเดิมไว้ ดีกว่าไม่มีอะไรให้เจ้าหน้าที่ดูเลย
    """
    printed = printed_title(page_text, student_name, expected)
    if not printed:
        return compared
    recheck = compare_values(printed, expected, 'title')
    # เทียบทั้งหน้าแล้วต่างแค่วรรณยุกต์/สระ ต้องไม่กลายเป็น "ผิด" เพราะยกบล็อกชื่อเรื่องมาไม่ตรง — ฟอนต์เพี้ยนเป็นส้ม ไม่ใช่แดง
    if compared.get('marks_only') and not recheck.get('marks_only') and recheck['status'] != 'exact':
        return compared
    return recheck


# ---------- ชื่อเรื่องมีคำเกินหน้า/หลังชื่อเรื่องที่อนุมัติ (อัปเดต 2.10.1) ----------
# เจ้าของ 30 ธ.ค. 2569: ระบบไม่แจ้งชื่อเรื่องผิดในหน้าบทคัดย่อ — เล่มจริงพิมพ์คำเกินไว้หน้าชื่อเรื่องบนหน้าบทคัดย่อภาษาไทย
# compare_reference_text ตอบ exact ทันทีที่พบชื่อเรื่องที่อนุมัติ "ที่ไหนก็ได้ในหน้า" จึงไม่เคยดูบล็อกชื่อเรื่องที่พิมพ์จริง
# ตัวนี้ดูบล็อก (printed_title) เฉพาะหน้าที่ตอบ exact แล้ว: หาชื่อเรื่องที่อนุมัติในบล็อกด้วย norm() (ไม่สนวรรณยุกต์/สระ
# ที่ระบบอ่านสลับที่ และช่องว่าง) ส่วนที่เหลือหน้า/หลังคือคำเกิน — ยกเว้นส่วนที่เป็นของ template หรือมีข้อแจ้งของตัวเองแล้ว
_TITLE_EDGE_PUNCT = ' \t.…·:;,-–—"\'“”‘’*_'
# ป้าย template ที่อาจติดหน้าชื่อเรื่องในบล็อก — หน้าลงนาม "วิทยานิพนธ์ / เรื่อง" "Thesis / entitled" · หน้าบทคัดย่อ
# "THESIS TITLE" / "หัวข้อวิทยานิพนธ์ภาษาไทย" (ช่องของ template ก่อนแทนด้วยชื่อเรื่อง) — ยาวก่อน สั้นทีหลัง
_TITLE_LABEL_KEYS = tuple(sorted(_loose_keys(
    'หัวข้อวิทยานิพนธ์ภาษาไทย', 'หัวข้อวิทยานิพนธ์ภาษาอังกฤษ', 'หัวข้อสารนิพนธ์ภาษาไทย', 'หัวข้อสารนิพนธ์ภาษาอังกฤษ',
    'หัวข้อการค้นคว้าอิสระภาษาไทย', 'หัวข้อการค้นคว้าอิสระภาษาอังกฤษ', 'หัวข้อวิทยานิพนธ์', 'หัวข้อสารนิพนธ์',
    'หัวข้อการค้นคว้าอิสระ', 'ชื่อเรื่อง', 'วิทยานิพนธ์', 'สารนิพนธ์', 'การค้นคว้าอิสระ', 'เรื่อง',
    'THESIS TITLE', 'THEMATIC PAPER TITLE', 'INDEPENDENT STUDY TITLE', 'DISSERTATION TITLE', 'TITLE', 'ENTITLED',
    'THESIS', 'THEMATIC PAPER', 'INDEPENDENT STUDY', 'DISSERTATION'), key=len, reverse=True))
# บรรทัดประเภทเล่ม + "เรื่อง"/"entitled" เหนือชื่อเรื่องบนหน้าลงนามที่สะกดผิด มีข้อแจ้งของตัวเอง (FRONT.SIGNATURE_TYPE_LINES
# อัปเดต 2.7) — ไม่ใช่คำเกินของชื่อเรื่อง · เทียบทั้งท่อนหน้าชื่อเรื่องกับคู่ "ประเภท + คำนำ" แบบใกล้เคียง
_TITLE_TYPE_KEYS = _loose_keys('วิทยานิพนธ์', 'สารนิพนธ์', 'การค้นคว้าอิสระ', 'THESIS', 'THEMATIC PAPER',
                               'INDEPENDENT STUDY', 'DISSERTATION', '')
_TITLE_LEAD_KEYS = _loose_keys('เรื่อง', 'ENTITLED', '')
_TITLE_LABEL_NEAR = 0.7


def _misspelt_title_label(text):
    """ท่อนหน้าชื่อเรื่องคือบรรทัดประเภทเล่ม/คำนำที่สะกดผิดเล็กน้อย (ต่างไม่เกิน 2 ตัว)"""
    head = norm(text)
    if not head:
        return False
    for kind in _TITLE_TYPE_KEYS:
        for lead in _TITLE_LEAD_KEYS:
            label = kind + lead
            if (label and abs(len(label) - len(head)) <= 2
                    and difflib.SequenceMatcher(None, head, label).ratio() >= _TITLE_LABEL_NEAR):
                return True
    return False


# เลขหน้า/อักษรหน้าที่ค้างอยู่ในบล็อก (ไม่ใช่คำ)
_TITLE_PAGE_LABEL = re.compile(r'^[(\[]?(?:\d{1,4}|[ivxlcdm]{1,6}|[ก-ฮ]{1,2})[)\]]?$', re.I)


def _norm_positions(text):
    """norm(text) พร้อมตำแหน่งในข้อความเดิมของแต่ละตัว — ''.join(ตัว) == norm(text)"""
    letters, where = [], []
    for i, ch in enumerate(text or ''):
        for letter in norm(ch):
            letters.append(letter)
            where.append(i)
    return ''.join(letters), where


def _cut_after_letters(text, count):
    """ตัด count ตัวแรกตามแบบ norm() ออกจาก text (พร้อมตัวเล็กบน/ล่างของตัวสุดท้าย)"""
    letters, where = _norm_positions(text)
    if count <= 0 or count > len(letters):
        return text
    end = where[count - 1] + 1
    while end < len(text) and _TH_MARKS.match(text[end]):
        end += 1
    return text[end:]


def _strip_title_labels(text):
    """ตัดป้าย template ที่ขึ้นต้นข้อความ (ซ้ำได้ เช่น "วิทยานิพนธ์ เรื่อง") — ป้ายอังกฤษต้องจบที่ขอบคำ"""
    while True:
        text = text.strip(_TITLE_EDGE_PUNCT)
        head = norm(text)
        for key in _TITLE_LABEL_KEYS:
            if head.startswith(key):
                rest = _cut_after_letters(text, len(key))
                if _THAI_LETTER.match(key) or not rest or not rest[0].isalnum():
                    text = rest
                    break
        else:
            return text


class _TitleBlockUnsure(Exception):
    """ส่วนที่เกินชี้ว่าบล็อกชื่อเรื่องไม่ได้จบตรงที่ควร — คงผลเดิม ไม่เดา"""


def _title_surplus_part(text, title, student_name, front):
    """ส่วนหน้า (front) หรือหลังชื่อเรื่องในบล็อก → คำเกินที่ต้องแจ้ง หรือ "" ถ้าไม่ใช่คำของชื่อเรื่อง"""
    text = _strip_title_labels(text) if front else text.strip(_TITLE_EDGE_PUNCT)
    if not norm(text) or _TITLE_PAGE_LABEL.match(text) or (front and _misspelt_title_label(text)):
        return ""
    if not norm(_ABS_RUNNING_HEAD.sub('', text)):
        return ""
    # อีกภาษา = ชื่อเรื่องอีกภาษา (มีข้อแจ้ง FRONT.TITLE_ONE_LANGUAGE ของมันเอง) ไม่ใช่คำเกินของชื่อเรื่องนี้
    if title_script(text) != title_script(title):
        return ""
    name = norm(_strip_student_title(student_name)) if student_name else ""
    if (name and name in norm(text)) or _ABS_STUDENT_LINE.search(text):
        raise _TitleBlockUnsure
    return text


# ข้อความหน้ารหัสนักศึกษาที่ไม่ใช่ชื่อ ("รหัสนักศึกษา 6000000 XXXX/M") — บรรทัดนี้ไม่มีชื่อ ชื่ออยู่บรรทัดก่อนหน้า
_STUDENT_ID_LABEL = re.compile(r'รหัส(?:ประจำตัว)?(?:นักศึกษา)?|(?:student|id|code|no)\b', re.I)
_STUDENT_NAME_NEAR = 0.7


def _mark_student_name_lines(page_text, title, student_name):
    """ให้บล็อกชื่อเรื่องจบก่อนชื่อนักศึกษาที่สะกดไม่ตรงข้อมูลอนุมัติ (อัปเดต 2.10.1)

    บล็อกหยุดเองเมื่อบรรทัดมีชื่อที่สะกดตรง หรือมีรหัสนักศึกษา — ชื่อที่สะกดผิดซึ่งอยู่คนละบรรทัดกับรหัสจึงถูกนับเป็น
    คำเกินของชื่อเรื่อง แล้วบอกให้นักศึกษาลบชื่อตัวเอง (ชื่อผิดมีข้อแจ้งของมันเองอยู่แล้ว) · สองทางที่รู้ว่าเป็นชื่อ:
    ใกล้เคียงชื่อที่อนุมัติ (บรรทัดเดียวหรือสองบรรทัดต่อกัน) หรือเป็นบรรทัดก่อนบรรทัดรหัสที่ไม่มีชื่อ เมื่อชื่อเรื่องครบก่อนหน้านั้นแล้ว
    """
    lines = [soft(line) for line in (page_text or '').splitlines() if soft(line)]
    wanted = norm(title)
    name = norm(_strip_student_title(student_name)) if student_name else ''

    def name_score(text):
        text = norm(_strip_student_title(text))
        return difflib.SequenceMatcher(None, name, text).ratio() if text and text not in wanted else 0.0

    for i, line in enumerate(lines[:12]):
        student_id = _ABS_STUDENT_LINE.search(line)
        if student_id:
            if (i and not norm(_STUDENT_ID_LABEL.sub('', line[:student_id.start()]))
                    and wanted in norm(''.join(lines[:i - 1]))):
                lines[i - 1:i + 1] = [f'{lines[i - 1]} {line}']
            break
        if not name:
            continue
        if name_score(line) >= _STUDENT_NAME_NEAR:
            lines[i] = student_name
            break
        # ชื่อกับนามสกุลคนละบรรทัด: บรรทัดแรกต้องไม่ใช่ส่วนของชื่อเรื่อง และต่อกันแล้วต้องใกล้ชื่อกว่าบรรทัดหลังเดี่ยว ๆ — ไม่งั้น
        # ท้ายชื่อเรื่องที่สั้น ("TOWNS" เหนือชื่อ) หรือคำเกินสั้น ๆ ถูกนับเป็นชื่อไปด้วย
        following = lines[i + 1] if i + 1 < len(lines) else ''
        if norm(line) not in wanted and name_score(f'{line} {following}') >= max(
                _STUDENT_NAME_NEAR, name_score(following) + 0.01):
            lines[i:i + 2] = [student_name]
            break
    return '\n'.join(lines)


def title_with_surplus(compared, page_text, expected, student_name=""):
    """ชื่อเรื่องที่พิมพ์มีคำเกินหน้า/หลัง/บรรทัดเกิน ทั้งที่มีชื่อเรื่องที่อนุมัติครบ → ผลเทียบที่ชี้คำเกิน (อัปเดต 2.10.1)

    ใช้กับผล exact ของ compare_reference_text เท่านั้น · คืน compared เดิมเมื่อ: หาบล็อกชื่อเรื่องไม่เจอ · ในบล็อกไม่มี
    ชื่อเรื่องที่อนุมัติ (ไม่สนวรรณยุกต์/สระ/ช่องว่าง) · ส่วนที่เกินเป็นป้าย template เลขหน้า หัวกระดาษ จุด อัญประกาศ
    หรืออีกภาษา · ส่วนที่เกินมีชื่อ/บรรทัดชื่อ-รหัสนักศึกษา หรือยาวกว่าชื่อเรื่อง (บล็อกจบผิดที่)
    ส่วนหลังนับเฉพาะเมื่อบล็อกจบที่ขอบ (_printed_title_block bounded) · ช่องว่างล้วนยังผ่าน
    ท่อนชื่อเรื่องในบล็อกที่ต่างแค่วรรณยุกต์/สระ (ระบบอ่านสลับที่) แสดงเป็นถ้อยคำที่อนุมัติ ข้อแจ้งจึงชี้เฉพาะคำเกิน

    กลับกัน: บล็อกที่จบที่ขอบแต่ไม่มีชื่อเรื่องที่อนุมัติเลย (คำขาด/ผิด) ต้องไม่ผ่านเพียงเพราะเนื้อความบทคัดย่อหรือ
    ส่วนอื่นของหน้ายกชื่อเรื่องที่ถูกไว้ — เทียบบล็อกตรง ๆ (ต่างแค่วรรณยุกต์/สระ = คงผลเดิม เพราะอาจเป็นระบบอ่านเพี้ยน)
    """
    if compared.get('status') != 'exact' or not expected:
        return compared
    page_text = join_line_end_hyphens(_without_running_head(page_text), expected)
    page_text = _mark_student_name_lines(page_text, expected, student_name)
    block, bounded = _printed_title_block(page_text, student_name, expected)
    letters, where = _norm_positions(block)
    target = norm(expected)
    at = letters.find(target) if target else -1
    if at < 0:
        if not (bounded and block and title_script(block) == title_script(expected)):
            return compared
        recheck = compare_values(block, expected, 'title')
        if recheck['status'] == 'exact' or recheck.get('marks_only'):
            return compared
        return recheck
    start, end = where[at], where[at + len(target) - 1] + 1
    while end < len(block) and _TH_MARKS.match(block[end]):
        end += 1
    try:
        before = _title_surplus_part(block[:start], expected, student_name, True)
        after = _title_surplus_part(block[end:], expected, student_name, False) if bounded else ""
    except _TitleBlockUnsure:
        return compared
    if not before and not after:
        return compared
    if len(norm(before + after)) > len(target):
        return compared
    part = block[start:end]
    check = compare_values(part, expected, 'title')
    if check['status'] == 'exact' or check.get('marks_only'):
        part = soft(expected)
    actual = before
    if before:
        actual += ' ' if block[:start].rstrip() != block[:start] else ''
    actual += part
    if after:
        actual += (' ' if block[end:].lstrip() != block[end:] else '') + after
    recheck = compare_values(actual, expected, 'title')
    if recheck['status'] == 'exact':
        return compared
    # คำเกินล้วน = ชี้คำที่ต้องลบได้เสมอ แม้ความคล้ายต่ำกว่า _TITLE_DIFF_SCORE (คำเกินยาวเมื่อเทียบกับชื่อเรื่องสั้น)
    recheck['surplus'] = True
    return recheck


_TITLE_NOT_FOUND_SCORE = 0.4
# ชื่อเรื่องที่คล้ายกันตั้งแต่ระดับนี้ชี้จุดต่างได้ แม้ต่ำกว่าเกณฑ์ "พิมพ์ผิด" (typo_threshold 0.90) — เล่มจริง 16 พ.ย. 2569
# มีคำว่า "อำเภอเมืองสุราษฎร์ธานี" เกินมาทั้งก้อน คล้าย 0.87 จึงเป็น mismatch แล้วไม่ไล่จุดต่างเลย ข้อความสรุปเหลือแค่
# "ชื่อเรื่องไม่ตรงกันกับในระบบ" ทั้งที่ผิดจุดเดียว · ต่ำกว่านี้ (ต่างกันมาก) ยังไม่ไล่ เพราะจุดต่างจะยาวจนอ่านไม่รู้เรื่อง
_TITLE_DIFF_SCORE = 0.8


def title_mismatch_detail(label, compared, expected=''):
    """ข้อความชื่อเรื่องที่ไม่ตรงข้อมูลในระบบ — บอกกลาง ๆ ว่า "ไม่ตรงกับข้อมูลในระบบ"

    ชื่อเรื่องที่เก็บใน eThesis เป็นตัวพิมพ์ใหญ่ทั้งหมด แต่ในเล่มอาจใช้ Sentence case
    ซึ่งไม่ควรตีความว่าเป็น "ตัวพิมพ์เล็ก-ใหญ่ผิด" — ประเด็นคือข้อความไม่ตรงกับที่
    อนุมัติในระบบเฉย ๆ จึงบอกกลาง ๆ แล้วชี้จุดต่างเฉพาะเมื่อใกล้เคียงกันพอ (typo)

    ช่องว่างเกินไม่ใช่จุดที่ต้องแก้ (อัปเดต 1.25.4 เจ้าของ 4 ธ.ค. 2569 "แค่เรื่องช่องว่างนี้ น่าจะไม่ต้องเป็นประเด็นที่ต้องแก้นะ
    ถ้าสะกดผิด หรือคำผิดมากกว่า") — กลับคำสั่ง 6 ต.ค. 2569 ที่เปิด spaces=True ให้บอกช่องว่างเกินในชื่อเรื่อง ·
    การ์ดและข้อความสรุปบอกเฉพาะคำผิด/เกิน/ขาด · ช่องว่างล้วนยังผ่าน (compare_values = exact) เหมือนเดิม
    """
    detail = f'{label}ไม่ตรงกับข้อมูลในระบบ: "{compared["actual"]}"'
    # ไม่ใกล้เคียงเลย = หน้านี้ไม่มีชื่อเรื่อง ไม่ใช่ชื่อเรื่องผิด — เดิมยกหัวกระดาษหรือประโยคในบทคัดย่อมาอ้าง (เล่มจริง 31 ต.ค. 2569)
    if compared['status'] == 'mismatch' and compared.get('score', 1.0) < _TITLE_NOT_FOUND_SCORE:
        detail = f'ไม่พบ{label.replace("ในรูปเล่ม", "").strip()}ที่ตรงกับข้อมูลในระบบบนหน้านี้'
    near = compared['status'] == 'mismatch' and (compared.get('score', 0.0) >= _TITLE_DIFF_SCORE
                                                 or compared.get('surplus', False))
    if expected and (compared['status'] in ('typo', 'case') or near):
        # ขอบคำจากพจนานุกรม (อัปเดต 2.0 — ใช้กับทุกจุดที่เรียก analyze_diff)
        analysis = analyze_diff(compared['actual'], expected, case=True, words=True)
        # ต่างกันแค่ตัวพิมพ์เล็ก-ใหญ่ analyze_diff คืนว่าง (มันเทียบแบบตัวใหญ่หมด)
        # ถ้าปล่อยไว้ รายงานจะขึ้นสองบรรทัดที่หน้าตาเหมือนกันเป๊ะโดยไม่บอกว่าต่างตรงไหน
        if not analysis.text and compared['status'] == 'case':
            analysis = analyze_case_diff(compared['actual'], expected)
        if not analysis.text:
            analysis = analyze_word_diff(compared['actual'], expected)
        found = found_with_diff(detail, analysis)
    else:
        found = DetailText(detail, marks_only=compared.get('marks_only', False))
    # ไล่จุดไม่ได้ (ผิดเกิน 3 จุด / คล้ายไม่ถึง _TITLE_DIFF_SCORE / จุดแก้คลุมเกือบทั้งชื่อ) — บอก "ต่างกันหลายจุด" แทนเศษตัวอักษร
    # ใช้การตัดสินเดียวกับข้อความสรุป (title_fix_points อัปเดต 2.1) · สีไม่เปลี่ยน: marks_only คงค่าเดิม · "ไม่พบชื่อเรื่อง" คงเดิม
    if not detail.startswith('ไม่พบ') and not title_fix_points(
            found.diff_tail, found.fix_steps, compared['actual'], expected):
        found = DetailText(f'{label}ไม่ตรงกับข้อมูลในระบบ: "{compared["actual"]}" {TITLE_MANY_POINTS_CARD}',
                           marks_only=found.marks_only)
    # ข้อความสรุปไม่ยกชื่อเรื่องเต็มที่ผิด (นักศึกษามีอยู่ในเล่มแล้ว) — ขึ้นด้วยประโยคนี้ต่อด้วยจุดที่ต้องแก้
    # แล้วตามด้วยชื่อเรื่องที่ถูกต้อง (อัปเดต 1.7 เจ้าของยืนยัน 27 ต.ค. 2569 ดู _title_summary_lines)
    found.title_lead = f'{label}ไม่ตรงกับข้อมูลในระบบ'
    # หน้ามีชื่อเรื่องแต่ไม่ตรง (ไม่ใช่ "ไม่พบ") — ข้อความสรุปเติมบรรทัด TITLE_EDIT_TOPIC_LINE ให้ข้อแรกแบบนี้
    found.title_differs = not detail.startswith('ไม่พบ')
    return found


def find_signature_date(text):
    """ดึงวันที่สอบผ่านที่พิมพ์บนหน้าลงนามออกมา (ถ้ามี) เพื่อบอกว่าที่พบต่างจากระบบอย่างไร

    รูปแบบที่พบ: อังกฤษ "on 26 June 2026" / ไทย "วันที่ 11 พฤษภาคม พ.ศ. 2569" / รูปแบบอื่นตาม dates_on_page
    คืน '' ถ้าหาไม่เจอ (ถือว่าไม่มีวันที่บนหน้าลงนาม ไม่ใช่แค่ไม่ตรง)
    """
    patterns = (
        r'\bon\s+(\d{1,2}\s+[A-Za-z]+\.?\s+\d{4})',
        r'วันท\S*\s*(\d{1,2}\s+\S+\s+(?:พ\.?\s*ศ\.?\s*)?\d{3,4})',
        r'(\d{1,2}\s+[A-Za-zก-๙]+\.?\s+(?:พ\.?\s*ศ\.?\s*)?\d{4})',
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return re.sub(r'\s+', ' ', match.group(1)).strip()
    other_forms = dates_on_page(text)
    return other_forms[0][1] if other_forms else ""


def _is_bold_font(fontname):
    font = (fontname or '').upper()
    return any(marker in font for marker in ('BOLD', 'BLACK', 'SEMIBOLD', 'DEMI'))


def bold_is_undetectable(pdf_page):
    """หน้านี้บอก "ตัวหนา" จากชื่อฟอนต์ไม่ได้เลยหรือไม่

    ถ้าบอกไม่ได้ ห้ามสรุปว่า "ไม่เป็นตัวหนา" — เล่มจริงที่หัวข้อสารบัญหนาครบทุกหัวข้อ
    เคยถูกฟ้องว่า "หัวข้อหลักในสารบัญไม่เป็นตัวหนา 13 หัวข้อ" ด้วยเหตุนี้

    **ไม่มีฟอนต์ไหนในหน้าที่ชื่อบอกว่าหนาเลย = บอกไม่ได้** เพราะยังมีอีกสองทางที่ทำให้
    ข้อความหนาโดยไม่มีฟอนต์ตัวหนาในไฟล์
      - ชื่อฟอนต์ย่อยแบบไม่มีความหมาย ("CIDFont+F1", "F2") ที่โปรแกรมแปลง PDF ตั้งไล่
        ตามลำดับที่พบในหน้านั้น ๆ เล่มจริงเจอ CIDFont+F1 บนหน้าสารบัญเป็นตัวหนา แต่
        CIDFont+F1 บนหน้าเนื้อหาเป็นตัวธรรมดา คือชื่อเดียวกันคนละฟอนต์
      - **ตัวหนาเทียม (faux bold)** — โปรแกรมทำเล่มวาดตัวอักษรเดิมซ้ำอีกรอบเป็นเส้นขอบ
        (text render mode 2) แทนการใช้ฟอนต์ตัวหนา ในไฟล์จึงมีแต่ฟอนต์ธรรมดาชื่อเดียว
        เล่มจริง 6736605 NSCN/M ทำแบบนี้ทั้งเล่ม (THSarabunNew ตัวเดียว หน้าสารบัญมีการ
        วาดเส้นทับ 104 จุด) หัวข้อในเล่มหนาครบ แต่ระบบฟ้องว่า "ไม่เป็นตัวหนา 11 หัวข้อ"
        เจ้าหน้าที่ต้องกดผ่านเอง — pdfplumber ไม่ได้ส่ง text render mode ออกมา จึงดูไม่ได้
        ว่าจุดไหนวาดเส้นทับ เหลือทางเดียวคือไม่ฟันธง แล้วให้เจ้าหน้าที่ดูด้วยตา

    วัดกับเล่มจริง 9 เล่ม: 8 เล่มมีฟอนต์ที่ชื่อบอกว่าหนาบนหน้าสารบัญ (ตรวจต่อตามปกติ)
    มีเล่ม 6736605 เล่มเดียวที่ไม่มี ซึ่งเป็นเล่มที่ทำตัวหนาเทียม
    """
    real_font_names(pdf_page)                  # อัปเดต 2.8.2: ชื่อจริงจากตาราง name ของฟอนต์ที่ฝังมา
    names = {(c.get('fontname') or '') for c in (pdf_page.chars or [])
             if (c.get('text') or '').strip()}
    if not names:
        return False
    return not any(_is_bold_font(name) for name in names)


# จุดนำสายตาในสารบัญ: จุดติดกันตั้งแต่ 2 ตัว หรือจุดไข่ปลาตัวเดียว (… ‥ ⋯) — จุดเดี่ยว ("1.1" "Ph.D.") ยังนับ · ช่องว่างไม่นับอยู่แล้ว
_LEADER_OR_SPACE = re.compile(r'[.\u00b7\u2024]{2,}|[\u2025\u2026\u22ef]+|\s+')
_TRAILING_TAIL = re.compile(r'[\s.\u00b7\u2024\u2025\u2026\u22ef]+(?:\d+|[ivxlcdm]+)?\s*$', re.I)
_ALL_DOTS = re.compile(r'[.\u00b7\u2024\u2025\u2026\u22ef]+')
_LEADER = re.compile(r'[.\u00b7\u2024]\s*[.\u00b7\u2024]|[\u2025\u2026\u22ef]')


def _heading_len(text):
    """จำนวนตัวของคำที่นับเป็นตัวหัวข้อ — ไม่นับช่องว่างและจุดนำสายตา · คำที่เป็นจุดล้วน (". . . ." แยกคำ) = 0"""
    text = text or ''
    if _ALL_DOTS.fullmatch(text.strip()):
        return 0
    return len(_LEADER_OR_SPACE.sub('', text))


def _strip_trailing_leader(text):
    """ตัดจุดนำสายตาท้ายชื่อหัวข้อ พร้อมเลขหน้าที่ติดกับจุด ("บทนำ........1") ถ้ามี (อัปเดต 1.25.5)

    ตัดเฉพาะท้ายที่มีจุดติดกันตั้งแต่ 2 ตัวหรือจุดไข่ปลา — จุดเดี่ยวท้ายคำ ("Ph.D.") ไม่ใช่จุดนำ
    """
    tail = _TRAILING_TAIL.search(text or '')
    return text[:tail.start()].rstrip() if tail and _LEADER.search(tail.group()) else text


def _font_lines(pdf_page, tolerance=2.5):
    """Group extracted PDF words into visual lines and calculate their bold ratio."""
    real_font_names(pdf_page)                  # อัปเดต 2.8.2: คำได้ชื่อฟอนต์จริงก่อนดูตัวหนา
    words = sorted(
        pdf_page.extract_words(extra_attrs=['fontname']) or [],
        key=lambda word: (float(word.get('top', 0)), float(word.get('x0', 0))),
    )
    grouped = []
    for word in words:
        top = float(word.get('top', 0))
        if not grouped or abs(grouped[-1]['top'] - top) > tolerance:
            grouped.append({'top': top, 'words': [word]})
        else:
            grouped[-1]['words'].append(word)
    # ข้อความที่ประกอบจาก extract_words ยังมีสระ/วรรณยุกต์ไทยหลุดตำแหน่งและนิคหิตที่
    # ฟอนต์ map เป็นช่องว่าง ("จำลอง" -> "จา ลอง") ถ้าเอาไปแสดงในรายงานเจ้าหน้าที่จะ
    # อ่านไม่ออกว่าหมายถึงข้อความไหนของเล่ม จึงประกอบข้อความใหม่จาก chars ด้วยตัวเดียว
    # กับ _page_text ส่วนการนับตัวหนายังใช้ words ตามเดิม (chars ไม่มี fontname ที่เชื่อได้)
    page_chars = _thai_chars(getattr(pdf_page, 'chars', None) or [],
                             _fonts_missing_sara_aa(pdf_page), _outline_glyph_codes(pdf_page))

    results = []
    for group in grouped:
        line_words = sorted(group['words'], key=lambda word: float(word.get('x0', 0)))
        text = ' '.join(word.get('text', '') for word in line_words).strip()
        if not text:
            continue
        row_chars = [c for c in page_chars
                     if abs(float(c.get('top', 0)) - group['top']) <= tolerance]
        text = _compose_thai_line(row_chars) or text
        heading_words = list(line_words)
        if heading_words and re.fullmatch(r'(?:\d+|[IVXLCDM]+)', heading_words[-1].get('text', ''), re.I):
            heading_words = heading_words[:-1]
        # จุดไข่ปลา/จุดนำสายตาไม่ใช่ตัวหัวข้อ (อัปเดต 1.25.5 เจ้าของ "Fix both" 4 ธ.ค. 2569) — เล่มจริงหัวข้อกับเลขหน้าหนาทั้งหมด
        # แต่จุดนำเป็นตัวธรรมดายาวกว่าหัวข้อ เดิมนับรวมแล้วได้ส้ม "หัวข้อหลักในสารบัญไม่เป็นตัวหนา" ทั้งที่หนาครบ
        total = sum(_heading_len(word.get('text', '')) for word in heading_words)
        bold = sum(
            _heading_len(word.get('text', ''))
            for word in heading_words if _is_bold_font(word.get('fontname'))
        )
        # ท่อนตัวหนาประกอบจาก chars ในช่วงของคำหนาเหมือนข้อความบรรทัด — คำจาก extract_words มีรหัส glyph
        # ของฟอนต์ไทย (U+F70x) และช่องว่างปลอม ("คำสำคัญ :", "พ . ศ .") ยกไปแสดงในรายงานแล้วอ่านไม่ออก
        runs, current = [], []
        for word in line_words + [None]:
            if word is not None and _is_bold_font(word.get('fontname')):
                current.append(word)
                continue
            if current:
                lo = float(current[0].get('x0', 0)) - 0.5
                hi = float(current[-1].get('x1', 0)) + 0.5
                piece = [c for c in row_chars
                         if float(c.get('x0', 0)) >= lo and float(c.get('x1', 0)) <= hi]
                runs.append(_compose_thai_line(piece) or ' '.join(w.get('text', '') for w in current))
                current = []
        results.append({'text': text, 'bold_ratio': (bold / total if total else 0.0),
                        'x0': min(float(w.get('x0', 0)) for w in line_words),
                        'bold_runs': [fold_sara_am(r).strip() for r in runs if r.strip()]})
    return results


# ---------- ตัวหนาส่วนนำ (อัปเดต 1.22 · FORMAT.FRONT_BOLD ส้ม หน้าละข้อ) ----------
# ยึด Electronic File template-2026 ทั้ง 18 ไฟล์ส่วนนำ (ไทย/อังกฤษ/นานาชาติ × 3 ประเภท × 2 รูปแบบ) อ่านจาก docx ตรง ๆ
# (ไทยใช้ w:bCs อังกฤษใช้ w:b) — ทุกไฟล์ตรงกัน: หน้าปกหนาทั้งหน้า · หน้าลงนาม: ประเภทเล่ม "entitled/เรื่อง" ประโยค
# "was submitted…/ได้รับการพิจารณา…" และวันที่ ไม่หนา · ชื่อเรื่อง หัวข้อคณะกรรมการ ป้ายบทบาทหนา · ชื่อ-คุณวุฒิในช่องไม่หนา
# (ไม่ตรวจ — บรรทัดสองคอลัมน์ถูกอ่านรวมกัน) · หัวข้อกิตติกรรมประกาศ/สารบัญ/สารบัญตาราง/รูปภาพ/คำย่อหนา · หน้าบทคัดย่อไม่มีตัวหนาเลย
# (รวมหัวข้อ "บทคัดย่อ"/"ABSTRACT" และ "คำสำคัญ:"/"KEYWORDS:")
_LINE_BOLD = 0.6        # บรรทัดที่ตัวอักษรหนาตั้งแต่ 60% = หนา
_LINE_PLAIN = 0.2       # ไม่เกิน 20% = ไม่หนา (จุลภาคหนาท้ายชื่อแบบ template ยังเป็น "ไม่หนา") · ระหว่างนั้น = ไม่ฟันธง
_SIG_DOC_TYPES = {norm(w) for w in ("Thesis", "Thematic paper", "Independent study", "Dissertation",
                                     "วิทยานิพนธ์", "สารนิพนธ์", "การค้นคว้าอิสระ")}
_SIG_ENTITLED = {"ENTITLED", norm("เรื่อง")}
_SIG_SUBMITTED = (norm("was submitted"), norm("ได้รับการพิจารณา"))
_SIG_DATE = re.compile(r'^\s*(?:on\s+\d|วันที่)', re.I)
_SIG_ROLE_HEADS = {norm(w) for w in ("Major Advisor", "Major advisor", "Chair", "Chairperson", "Chairman",
                                     "อาจารย์ที่ปรึกษาหลัก", "ประธานคณะกรรมการ", "ประธานกรรมการ")}
_SIG_COMMITTEE_HEAD = re.compile(r'COMMITTEES?\s*$|^\s*คณะกรรมการ(?:ที่ปรึกษา|สอบ)\S*\s*$', re.I)


def _bold_quote(text, limit=40):
    text = soft(text).replace('"', "'").strip()
    return f'"{text if len(text) <= limit else text[:limit].rstrip() + "…"}"'


def _bold_text_lines(lines):
    """บรรทัดที่เป็นข้อความจริง — ตัดเลขหน้า/อักษรเลขหน้า เส้นประ และบรรทัดสั้นเกินไป"""
    out = []
    for line in lines:
        text = soft(line['text'])
        bare = norm(text)
        if len(bare) < 2 or not re.search(r'[A-Za-zก-ฮ]', text) or _sig_is_dotted(text):
            continue
        out.append(line)
    return out


FRONT_BOLD_FOUND = "ใช้ตัวหนาไม่ตรงตาม template"
_TO_BOLD = "เปลี่ยนเป็นตัวหนา"
_TO_PLAIN = "เปลี่ยนเป็นตัวธรรมดา"

# หน้าปก — ชื่อส่วนของบรรทัดที่ผิด (หน้าปกไม่มีป้ายกำกับ จึงดูจากถ้อยคำบังคับ แล้วนับบรรทัดก่อนข้อความประเภทงาน:
# บรรทัดสุดท้ายก่อนหน้า = ชื่อนักศึกษา ก่อนหน้านั้น = ชื่อเรื่อง · หลังข้อความประเภทงาน = ชื่อปริญญา/สาขา)
_COVER_COPYRIGHT = (norm("COPYRIGHT"), norm("ลิขสิทธิ์"))
_COVER_WORK = (norm("SUBMITTED IN PARTIAL"), norm("OF THE REQUIREMENTS"), norm("FOR THE DEGREE OF"),
               norm("เป็นส่วนหนึ่งของการศึกษา"))
_COVER_SCHOOL = (norm("FACULTY OF GRADUATE"), norm("MAHIDOL UNIVERSITY"), norm("บัณฑิตวิทยาลัย"),
                 norm("มหาวิทยาลัยมหิดล"))
# ปีเลขล้วนของเล่มอังกฤษ ("2026") ไม่อยู่ในบรรทัดที่ตรวจ — _font_lines ตัดตัวเลขท้ายบรรทัดออกตอนนับตัวหนา (กันเลขหน้า)
# บรรทัดที่มีแต่ปีจึงได้สัดส่วนหนา 0 เสมอ แม้ฟอนต์หนา (regress เล่ม 1, 2)
_COVER_YEAR = re.compile(r'^\s*พ\s*\.?\s*ศ\s*\.?\s*\d{4}\s*$')


def _cover_part(i, key, text, work_first):
    if any(w in key for w in _COVER_COPYRIGHT):
        return "ข้อความลิขสิทธิ์"
    if any(w in key for w in _COVER_WORK):
        return "ข้อความประเภทงาน"
    if any(w in key for w in _COVER_SCHOOL):
        return "ชื่อบัณฑิตวิทยาลัยและมหาวิทยาลัย"
    if _COVER_YEAR.match(text):
        return "ปี พ.ศ."
    if work_first is None:
        return _bold_quote(text)
    if i < work_first - 1:
        return "ชื่อเรื่อง"
    if i == work_first - 1:
        return "ชื่อนักศึกษา"
    return "ชื่อปริญญา"


def front_bold_cover(lines):
    """หน้าปก (ต้องหนาทั้งหน้า) → [(ส่วนที่ผิด, ต้องหนาไหม)] ตามลำดับบนหน้า · ไม่หนาทั้งหน้า = [("ข้อความทั้งหน้า", True)]"""
    text_lines = _bold_text_lines(lines)
    plain = [i for i, l in enumerate(text_lines) if l['bold_ratio'] <= _LINE_PLAIN]
    if not text_lines or not plain:
        return []
    if len(plain) == len(text_lines):
        return [("ข้อความทั้งหน้า", True)]
    keys = [norm(soft(l['text'])) for l in text_lines]
    work = next((i for i, k in enumerate(keys) if any(w in k for w in _COVER_WORK)), None)
    return list(dict.fromkeys((_cover_part(i, keys[i], soft(text_lines[i]['text']), work), True) for i in plain))


def _sig_sentence_lead(text):
    """ต้นประโยครับรองตามที่พิมพ์ ("was submitted…") — ประโยคไทยใช้คำตาม template"""
    words = soft(text).split()
    if norm(" ".join(words[:2])) == norm("was submitted"):
        return '"' + " ".join(words[:2]) + '…"'
    return '"ได้รับการพิจารณา…"'


def front_bold_signature(lines):
    """หน้าลงนาม → [(ส่วนที่ผิด, ต้องหนาไหม)] — ตรวจเฉพาะส่วนที่อ่านตำแหน่งได้แน่นอน (ชื่อ-คุณวุฒิในช่องไม่ตรวจ)

    ลำดับตามตัวอย่างของเจ้าของ (3 ธ.ค. 2569): ชื่อเรื่อง → คำด้านบนชื่อเรื่อง → ประโยครับรอง/วันที่ → หัวข้อคณะกรรมการ
    → ป้ายบทบาท
    """
    text_lines = _bold_text_lines(lines)
    keys = [norm(l['text']) for l in text_lines]
    entitled = next((i for i, k in enumerate(keys) if k in _SIG_ENTITLED), None)
    submitted = next((i for i, k in enumerate(keys) if k.startswith(_SIG_SUBMITTED)), None)
    is_bold = lambda l: l['bold_ratio'] >= _LINE_BOLD
    is_plain = lambda l: l['bold_ratio'] <= _LINE_PLAIN
    parts = []
    if entitled is not None and submitted is not None and submitted > entitled + 1:
        if any(is_plain(l) for l in text_lines[entitled + 1:submitted]):
            parts.append(("ชื่อเรื่อง", True))
    stop = submitted if submitted is not None else len(text_lines)
    above = [l for l, k in zip(text_lines[:stop], keys[:stop])
             if (k in _SIG_DOC_TYPES or k in _SIG_ENTITLED) and is_bold(l)]
    if above:
        parts.append((", ".join(_bold_quote(l['text']) for l in above) + " ด้านบนชื่อเรื่อง", False))
    if submitted is not None:
        # ประโยค "was submitted…/ได้รับการพิจารณา…" ถึงบรรทัดวันที่ (ไม่เกิน 4 บรรทัด)
        end = next((j for j in range(submitted, min(submitted + 4, len(text_lines)))
                    if _SIG_DATE.match(soft(text_lines[j]['text']))), None)
        sentence = text_lines[submitted:end if end is not None else submitted + 1]
        sentence_bold = any(is_bold(l) for l in sentence)
        date_bold = end is not None and is_bold(text_lines[end])
        lead = _sig_sentence_lead(text_lines[submitted]['text'])
        if sentence_bold and date_bold:
            parts.append((f"ประโยค {lead} และวันที่", False))
        elif sentence_bold:
            parts.append((f"ประโยค {lead}", False))
        elif date_bold:
            parts.append(("วันที่", False))
    for line in text_lines:
        text = soft(line['text'])
        if is_plain(line) and _SIG_COMMITTEE_HEAD.search(text) and len(text) <= 60:
            parts.append(("หัวข้อคณะกรรมการ", True))
    # ป้ายบทบาทตาม template (อัปเดต 2.9 เจ้าของ 29 ธ.ค. 2569 '"Major advisor" และ "Chair" ที่อยู่ตาม template อันนี้ต้องหนา'):
    # ดูเฉพาะป้ายเหนือเส้นประแรก (ใต้หัวข้อคณะกรรมการ) — ป้ายใต้ชื่อ/คุณวุฒิของอาจารย์เป็นตัวบางตามปกติ และเป็นของ
    # เช็กลิสต์ข้อ (4) ไม่ใช่ข้อตัวหนา · อ่านเส้นประไม่ได้เลย = ดูทั้งหน้าแบบเดิม
    template_heads = {id(line) for line in _signature_template_label_zone(lines)}
    for line, key in zip(text_lines, keys):
        if is_plain(line) and key in _SIG_ROLE_HEADS and id(line) in template_heads:
            parts.append((_bold_quote(line['text']), True))
    return list(dict.fromkeys(parts))


def _signature_template_label_zone(lines):
    """บรรทัดตั้งแต่หัวข้อคณะกรรมการ (ไม่มี = ประโยครับรอง / ต้นหน้า) ถึงก่อนเส้นประแรกถัดจากนั้น (อัปเดต 2.9)"""
    lines = list(lines)
    keys = [norm(soft(l['text'])) for l in lines]
    start = next((i for i, l in enumerate(lines) if _SIG_COMMITTEE_HEAD.search(soft(l['text']))), None)
    if start is None:
        start = next((i for i, k in enumerate(keys) if k.startswith(_SIG_SUBMITTED)), 0)
    dot = next((i for i in range(start, len(lines)) if _sig_is_dotted(soft(lines[i]['text']))), None)
    return lines if dot is None else lines[start:dot]


def front_bold_heading(lines, heading):
    """หัวข้อหน้า (กิตติกรรมประกาศ/สารบัญ/…) ต้องหนา → [('หัวข้อ "…"', True)] หรือ []"""
    want = norm(without_continuation(heading))
    for line in _bold_text_lines(lines):
        if norm(without_continuation(soft(line['text']))) == want:
            return [(f"หัวข้อ {_bold_quote(line['text'])}", True)] if line['bold_ratio'] <= _LINE_PLAIN else []
    return []


ABSTRACT_NO_BOLD = ("หน้าบทคัดย่อต้องไม่มีตัวหนา", "เปลี่ยนทั้งหน้าเป็นตัวธรรมดา")


def front_bold_abstract(lines):
    """หน้าบทคัดย่อมีตัวหนา → ข้อย่อยข้อเดียวทั้งหน้า (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569)

    เจ้าของ: *"ข้อที่แจ้งอย่างหน้า abstract มันสามารถแจ้งเป็นทั้งหน้าได้มั้ย ว่าหน้า abstract ต้องไม่มีตัวหนา เพราะเงื่อนไขมัน
    ไม่ใช่ส่วนๆ เหมือนหน้าลงนาม"* — template ไม่มีตัวหนาเลยทั้งหน้า จึงไม่ต้องไล่ทีละท่อน (เดิม 1.22.1 ข้อย่อยละท่อนที่หนา)
    ท่อนที่ไม่มีตัวอักษร (เช่นจุลภาคหนา) ไม่นับ · คืน [("หน้าบทคัดย่อต้องไม่มีตัวหนา", "เปลี่ยนทั้งหน้าเป็นตัวธรรมดา")] หรือ []
    """
    for line in lines:
        for run in line.get('bold_runs') or ():
            if re.search(r'[A-Za-zก-ฮ]', run):
                return [ABSTRACT_NO_BOLD]
    return []


def front_bold_items(parts):
    """[(ส่วนที่ผิด, ต้องหนาไหม หรือวิธีแก้)] → ข้อย่อย "- ชื่อเรื่อง: เปลี่ยนเป็นตัวหนา" (ถ้อยคำเจ้าของ 3 ธ.ค. 2569)"""
    return [f"- {label}: {({True: _TO_BOLD, False: _TO_PLAIN}.get(bold, bold))}" for label, bold in parts]


def add_front_bold(rep, loc, parts):
    """หนึ่งหน้า = หนึ่งข้อ: พบ "ใช้ตัวหนาไม่ตรงตาม template" · ควรเป็น = ข้อย่อยทีละบรรทัด (ไม่มีบรรทัดวิธีแก้ซ้ำ)"""
    if parts:
        rep.add(FRONT_BOLD_ZONE, "front_matter", loc, FRONT_BOLD_FOUND, "\n".join(front_bold_items(parts)),
                "", "FORMAT.FRONT_BOLD")


def _report_front_bold(rep, pdf_path, pages, page_ref, cover_idx, sig_pages, abstract_pages,
                       ack_pages, toc_pages, list_pages, stranded=None, printed_headings=None):
    """ตัวหนาส่วนนำ หน้าปก → สารบัญ — ส้ม `FORMAT.FRONT_BOLD` หน้าละข้อ (อัปเดต 1.22 เจ้าของ 2 ธ.ค. 2569)

    เจ้าของ: *"เขียนแจ้งให้กระชับและมองเป็นหน้าๆ มากกว่าแจ้งเป็นจุดๆ เช่น หน้าปก ทั้งหน้าไม่เป็นตัวหนา"*
    abstract_pages = [(ชื่อบทคัดย่อ, ดัชนีหน้า)] รวมหน้าต่อ · ไฟล์ที่ไม่มีฟอนต์ชื่อบอกว่าหนาเลยในหน้าส่วนนำ (ตัวหนาเทียม
    หรือชื่อฟอนต์ไม่มีความหมาย) ไม่ฟันธง — ไม่แจ้งข้อนี้ (ข้อสารบัญ FORMAT.BOLD แจ้ง "ตรวจด้วยตา" อยู่แล้ว)
    stranded = {ดัชนีหน้า: หัวข้อที่ค้างท้ายหน้านั้น} (อัปเดต 1.26) — บรรทัดนั้นเป็นของหน้าถัดไป ไม่นับเป็นตัวหนาของหน้านี้
    printed_headings = {ดัชนีหน้า: บรรทัดหัวข้อที่เล่มพิมพ์จริง} ของหน้าที่หัวข้อใกล้ชื่อตาม template (อัปเดต 2.6) — ข้อความหน้านั้นใน pages
    ถูกเขียนเป็นชื่อตาม template แล้ว แต่บรรทัดใน PDF ยังเป็นคำที่พิมพ์ จึงหาบรรทัดหัวข้อด้วยคำที่พิมพ์
    ดูทั้งเล่ม ไม่ใช่ทีละหน้า: หน้าปกที่ไม่มีตัวหนาเลยมีฟอนต์ธรรมดาอย่างเดียวเสมอ ถ้าดูทีละหน้าจะไม่เคยแจ้งหน้าปก
    """
    checks = []                                  # (ดัชนีหน้า, ชนิด, ตำแหน่ง, ข้อมูลเสริม)
    # หน้าแรกที่ไม่มีชื่อมหาวิทยาลัยเลยไม่ใช่หน้าปกตาม template (เล่มจริงที่สั่งพิมพ์จาก Turnitin มีหน้าปกของ Turnitin
    # นำหน้า) — ไม่ตัดสินตัวหนา ข้อแดงข้อความบังคับบนหน้าปกแจ้งอยู่แล้ว
    if (pages and 0 <= cover_idx < len(pages) and cover_idx not in sig_pages
            and any(norm(w) in norm(pages[cover_idx])
                    for w in ("มหาวิทยาลัยมหิดล", "MAHIDOL UNIVERSITY"))):
        checks.append((cover_idx, "cover", "หน้าปก", None))
    for k, idx in enumerate(sig_pages):
        checks.append((idx, "signature", f"หน้าลงนาม {k + 1} ({page_ref(idx)})", None))
    printed_headings = printed_headings or {}
    for idx in ack_pages[:1]:
        checks.append((idx, "heading", f"กิตติกรรมประกาศ ({page_ref(idx)})",
                       printed_headings.get(idx) or front_section_kind(pages[idx])[1]))
    for label, idx in abstract_pages:
        checks.append((idx, "abstract", f"{label} ({page_ref(idx)})", None))
    for idx in toc_pages[:1]:
        checks.append((idx, "heading", f"สารบัญ ({page_ref(idx)})",
                       printed_headings.get(idx) or front_section_kind(pages[idx])[1]))
    for idx in list_pages:
        heading = front_section_kind(pages[idx])[1]
        if without_continuation(heading) != heading:
            continue                             # หน้าต่อ "(ต่อ)" — หัวข้อหลักอยู่หน้าแรกแล้ว
        checks.append((idx, "heading", f"{soft(heading)} ({page_ref(idx)})", heading))
    if not checks:
        return
    try:
        with pdfplumber.open(pdf_path) as pdf:
            wanted = sorted({idx for idx, *_ in checks if idx < len(pdf.pages)})
            for i in wanted:
                real_font_names(pdf.pages[i])      # อัปเดต 2.8.2
            has_bold_font = any(_is_bold_font(c.get('fontname')) for i in wanted
                                for c in (pdf.pages[i].chars or []) if (c.get('text') or '').strip())
            if not has_bold_font:
                return
            lines = {i: _font_lines(pdf.pages[i]) for i in wanted}
    except Exception:
        return
    for idx, kind, loc, extra in checks:
        page_lines = _without_heading_line(lines.get(idx) or [], (stranded or {}).get(idx))
        if kind == "cover":
            parts = front_bold_cover(page_lines)
        elif kind == "signature":
            parts = front_bold_signature(page_lines)
        elif kind == "heading":
            parts = front_bold_heading(page_lines, extra or "")
        else:
            parts = front_bold_abstract(page_lines)
        add_front_bold(rep, loc, parts)


_ABS_STUDENT_LINE = re.compile(r'\d{7}\s*\S*\s*/\s*\S')
# หัวกระดาษที่บางเล่มใส่ไว้เหนือชื่อเรื่องบนหน้าบทคัดย่อ (ไม่ใช่ส่วนของชื่อเรื่อง)
_ABS_RUNNING_HEAD = re.compile(
    r'มหาวิทยาลัยมหิดล|บัณฑิตวิทยาลัย|FACULTY OF GRADUATE|MAHIDOL UNIVERSITY', re.I)


def _report_abstract_title_format(rep, lines, loc):
    """ชื่อเรื่องบนหน้าบทคัดย่อต้องจัด "ชิดซ้าย"

    นโยบายเจ้าหน้าที่ (ส.ค. 2569): *"ไม่ควรชิดขวาหรือกึ่งกลาง ควรจัดชิดซ้าย"*
    ยืนยันด้วยเล่มจริง 10 เล่ม: 8 เล่มพิมพ์ชิดซ้าย · เล่มที่ 7 และ 9 ไม่ชิดซ้าย
    (สองเล่มนี้คือที่เจ้าหน้าที่ทักมา) · template ตั้ง `right` ไว้ก็จริง แต่เป็น
    บรรทัดจุดไข่ปลาเต็มความกว้าง ซึ่งจัดชิดไหนก็เห็นเหมือนกัน จึงไม่ใช่ข้อกำหนดจริง

    **ตัวหนาไม่ตรวจที่นี่** — กฎ `FORMAT.FRONT_BOLD` (1.22 · เดิม `FORMAT.ABSTRACT_BOLD` เหลือง) ฟ้องตัวหนา
    ทั้งหน้าบทคัดย่ออยู่แล้ว ถ้าตรวจซ้ำที่นี่จะได้สองข้อที่แก้จุดเดียวกัน

    ระบบตรวจ PDF ไม่ใช่ไฟล์ Word จึงไม่มีค่า "การจัดย่อหน้า" ให้อ่านตรง ๆ ต้องอนุมาน
    จากพิกัด: เทียบขอบซ้ายของบรรทัดชื่อเรื่องกับขอบซ้ายของ "เนื้อความ" ในหน้าเดียวกัน
    (ใช้บรรทัดยาวเป็นตัวอ้างอิง เพราะบรรทัดยาวย่อมเริ่มที่ขอบซ้ายจริงเสมอ)
    ลงเป็นสีส้ม ไม่ฟันธงแดง เพราะเป็นการอนุมานจากพิกัด ไม่ใช่ค่าที่อ่านได้ตรง ๆ
    """
    # ชื่อเรื่อง = บรรทัดที่อยู่ "ก่อนบรรทัดชื่อ-รหัสนักศึกษา" ตามโครงสร้างของ template
    # หาแบบนี้แทนการเทียบกับข้อมูลอนุมัติ เพราะเป็นกฎรูปแบบของ template ล้วน
    # ต้องตรวจได้แม้ยังไม่มีข้อมูล eThesis (หลักการเดียวกับกฎรูปแบบข้ออื่น)
    stop = next((i for i, l in enumerate(lines)
                 if _ABS_STUDENT_LINE.search(l['text'])), None)
    if stop is None:
        return
    # ไล่ขึ้นจากบรรทัดชื่อ-รหัสนักศึกษา เก็บเฉพาะบรรทัดที่ติดกันขึ้นไป (สูงสุด 4 บรรทัด)
    # แล้วหยุดเมื่อเจอหัวกระดาษ/เลขหน้า — บางเล่มมี running head ที่ไม่ใช่ชื่อเรื่อง
    # (เล่มที่ 4: "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล วิทยานิพนธ์ / ง")
    title_lines = []
    for l in reversed(lines[:stop][-4:]):
        if len(norm(l['text'])) < 8 or _ABS_RUNNING_HEAD.search(l['text']):
            break
        title_lines.append(l)
    body = [l for l in lines[stop:] if len(l['text']) > 60]
    if not title_lines or not body:
        return
    margin = min(l['x0'] for l in body)
    off = [l['text'] for l in title_lines if l['x0'] - margin > 6]
    if not off:
        return
    # บอกแค่ว่าไม่ชิดซ้าย ไม่ยกบรรทัดชื่อเรื่องมาทั้งหมด (เจ้าหน้าที่สั่ง ก.ย. 2569 "แจ้งแค่ว่า
    # หัวข้อไม่ได้ชิดซ้ายก็พอ ไม่ต้องเอาชื่อหัวข้อมาใส่") — ชื่อเรื่องยาวสามบรรทัดทำให้ข้อความ
    # สรุปยาวโดยไม่ช่วยอะไร ตำแหน่ง (หน้าบทคัดย่อ) บอกอยู่แล้วว่าต้องไปแก้ที่ไหน
    rep.add("ORANGE", "front_matter", loc,
            "ชื่อเรื่องบนหน้าบทคัดย่อไม่ได้จัดชิดซ้าย",
            "ชื่อเรื่องบนหน้าบทคัดย่อต้องจัดชิดซ้าย ไม่ใช่กึ่งกลางหรือชิดขวา",
            "แก้การจัดวางชื่อเรื่องบนหน้าบทคัดย่อให้ชิดซ้าย",
            "FORMAT.ABSTRACT_LAYOUT")


def _report_abstract_title_dots(rep, lines, loc):
    """ชื่อเรื่องบนหน้าบทคัดย่อต้องไม่มีเส้นประ/จุดไข่ปลาต่อท้าย

    เจ้าหน้าที่ (ต.ค. 2569): เล่มที่มีเส้นประ "………" ใต้ชื่อเรื่องบนบทคัดย่อ "ต้องผิดที่
    ชื่อหัวข้อมี ....." — เดิมเศษนี้ทำให้ระบบหยุดค้นก่อนถึงบรรทัด "ส.ม." แล้วฟ้องว่าไม่พบ
    ชื่อปริญญาแบบย่อทั้งที่มีอยู่ ดูเฉพาะส่วนก่อนบรรทัดชื่อ-รหัสนักศึกษา (บล็อกชื่อเรื่อง)
    """
    stop = next((i for i, l in enumerate(lines)
                 if _ABS_STUDENT_LINE.search(l['text'])), None)
    if stop is None:
        return
    if not any(_DOT_LEADER_LINE.match(soft(l['text']))
               or re.search(r'[…]{3,}|\.{6,}\s*$', l['text'])
               for l in lines[:stop]):
        return
    rep.add("RED", "front_matter", loc,
            "ชื่อเรื่องบนหน้าบทคัดย่อมีเส้นประหรือจุดไข่ปลา (.....) ต่อท้าย",
            "ชื่อเรื่องบนหน้าบทคัดย่อต้องมีเฉพาะชื่อเรื่อง ไม่มีเส้นประหรือจุดไข่ปลา",
            "ลบเส้นประหรือจุดไข่ปลาที่อยู่ใต้ชื่อเรื่องออก",
            "FRONT.ABSTRACT")


def _is_toc_major_heading(text):
    base = re.sub(r'\s+(?:\d+|[ivxlcdm]+)\s*$', '', soft(text), flags=re.I)
    normalized = norm(base)
    return (
        normalized in N_ACK + N_TOC + N_LISTS + N_BIO + [N_ABSTRACT_TH, 'ABSTRACT']
        or normalized.startswith(N_ABSTRACT_TH)
        or normalized.startswith('ABSTRACT')
        or normalized.startswith('LISTOF')
        or any(normalized.startswith(term) for term in N_REF)
        or bool(re.match(r'^(CHAPTER|บทท)\d{1,2}', normalized))
    )


# เลขหน้าในสารบัญเขียนได้ 3 แบบ: อารบิก / โรมัน / พยัญชนะไทย
_TOC_PAGE_TOKEN = r'(?:\d{1,4}|[ivxlcdm]+|[ก-ฮ])'


_TOC_ENTRY_TAIL = re.compile(
    rf'\s+{_TOC_PAGE_TOKEN}(?:\s*[-–—]\s*{_TOC_PAGE_TOKEN})?\s*$', re.I)


# "จุดไข่ปลา" (dot leader) ที่ลากเชื่อมชื่อหัวข้อกับเลขหน้า เป็นเส้นประของ template
# ไม่ใช่ตัวอักษรของหัวข้อ บางเล่มลากชนเลขหน้าโดยไม่มีช่องว่างคั่น
# ("CHAPTER 4 RESULTS.........45") ตัวอ่านบรรทัดสารบัญทุกตัวจึงต้องเห็นเป็นช่องว่าง
# เหมือนกันหมดตั้งแต่ต้นทาง ไม่งั้นพลาดเป็นลูกโซ่: อ่านชื่อบท/ชื่อหัวข้อติดจุดและ
# เลขหน้ามาด้วยแล้วฟ้องว่าสะกดผิด · หาเลขหน้าของรายการไม่เจอแล้วฟ้องว่าไม่ระบุเลขหน้า ·
# นับบรรทัดที่มีเลขหน้าไม่ถึงเกณฑ์แล้วมองไม่ออกว่าหน้านี้คือหน้าสารบัญ
#
# แทนที่เฉพาะชุดจุดที่ตามด้วยเลขหน้า (หรือไม่มีอะไรต่อ) แล้วจบบรรทัด จุดที่อยู่กลาง
# ชื่อหัวข้อและจุดในตัวย่อ ("U.S.") จึงไม่ถูกแตะ
_TOC_DOT_LEADER = re.compile(
    r'\s*(?:[.…]\s*){2,}'
    rf'(?=\s*(?:{_TOC_PAGE_TOKEN}(?:\s*[-–—]\s*{_TOC_PAGE_TOKEN})?)?\s*$)',
    re.I)


_TOC_RANGE_TAIL = re.compile(rf'\s({_TOC_PAGE_TOKEN})\s*[-–—]\s*({_TOC_PAGE_TOKEN})\s*$', re.I)
# คำบรรยายที่นำหน้าช่วงตัวเลข = ลำดับ/จำนวน ไม่ใช่เลขหน้า (อัปเดต 1.22 เจ้าของ 2 ธ.ค. 2569 "KI01–KI11 … ลำดับที่ 1–11
# ส่วนนี้มันไม่ใช่เลขหน้านะ")
_TOC_RANGE_NOT_PAGES_LEAD = re.compile(
    r'(?:ลำดับที่|ที่|คนที่|ข้อที่|ครั้งที่|รายที่|อันดับที่|ลำดับ|No\.?|Nos\.?|numbers?|items?|cases?)', re.I)


def toc_entry_page_range(line, n_pages):
    """หัวข้อในสารบัญที่ระบุเลขหน้าเป็นช่วง ("12-15" "12–15" "ก-ข" "xi-xii") → (หน้าแรก, หน้าสุดท้าย) หรือ None

    อัปเดต 1.7 (เจ้าของยืนยัน 27 ต.ค. 2569): เลขหน้าของหัวข้อต้องเป็นหน้าแรกของหัวข้อนั้นเท่านั้น
    นับเป็นช่วงเลขหน้าเฉพาะเมื่อสองข้างเป็นเลขหน้าชนิดเดียวกันและเรียงจากน้อยไปมาก และเลขอารบิกต้องไม่เกินจำนวน
    แผ่นของไฟล์ — ชื่อหัวข้อที่ห่อบรรทัดแล้วจบด้วยช่วงปี ("ปี พ.ศ. 2560-2565") จึงไม่ถูกนับ
    (_toc_page_label ยังอ่านช่วงเลขหน้าแบบเดิม คือยึดหน้าแรก)
    """
    text = space_dot_leader(line)
    match = _TOC_RANGE_TAIL.search(text)
    if not match:
        return None
    before = text[:match.start()].split()
    if before and _TOC_RANGE_NOT_PAGES_LEAD.fullmatch(before[-1]):
        return None
    first, last = match.group(1), match.group(2)
    (style, low), (style2, high) = [_page_label_order(str(int(t)) if t.isdigit() else t.lower())
                                    for t in (first, last)]
    if style is None or style != style2 or low >= high:
        return None
    if style == "arabic" and high > n_pages:
        return None
    return first, last


def _is_abbreviation_list_heading(heading):
    """หัวข้อหน้าคำอธิบายสัญลักษณ์/คำย่อ (LIST OF ABBREVIATIONS / SYMBOLS) — ไม่ใช่สารบัญ (อัปเดต 1.22)"""
    n = norm(heading)
    return any(word in n for word in (norm("คำย่อ"), norm("สัญลักษณ์"), "ABBREVIATION", "SYMBOL"))


def _report_toc_page_ranges(rep, sources, pages, page_ref, n_pages):
    """สารบัญ สารบัญตาราง สารบัญรูปภาพ ที่ระบุเลขหน้าของหัวข้อเป็นช่วง — ส้มข้อเดียว ระบุหัวข้อที่พบ (อัปเดต 1.7)

    sources = [(ชื่อส่วน, ดัชนีหน้า)] · กดไม่ผ่าน = "ให้ระบุเฉพาะเลขหน้าแรกของหัวข้อนั้น ๆ" (fail_text)
    """
    found, where = [], {}
    for name, idx in sources:
        for line in (pages[idx] if idx < len(pages) else "").split("\n"):
            if toc_entry_page_range(line, n_pages):
                found.append(space_dot_leader(line).strip())
                where.setdefault(name, idx)
    if not found:
        return
    shown = ", ".join(f'"{entry}"' for entry in found[:5])
    more = f" และอีก {len(found) - 5} หัวข้อ" if len(found) > 5 else ""
    location = " และ".join(f"{name} ({page_ref(idx)})" for name, idx in where.items())
    first_only = "ให้ระบุเฉพาะเลขหน้าแรกของหัวข้อนั้น ๆ"
    rep.add(TOC_RANGE_ZONE, "front_matter", location,
            f"หัวข้อในสารบัญระบุเลขหน้าเป็นช่วง: {shown}{more}",
            "เลขหน้าของหัวข้อในสารบัญต้องเป็นหน้าแรกของหัวข้อนั้นเท่านั้น",
            first_only, "FRONT.TOC_PAGE_RANGE", fail_text=first_only)


def space_dot_leader(text):
    """แทนจุดไข่ปลาด้วยช่องว่างเดียว เพื่อให้เลขหน้าแยกออกจากชื่อหัวข้อเสมอ"""
    return _TOC_DOT_LEADER.sub(' ', soft(text)).strip()


def looks_like_contents_page(text, min_entries=5):
    """หน้านี้เป็น "รายการสารบัญ" หรือไม่ — ดูจากสิ่งที่ควรอยู่บนหน้าสารบัญ

    ใช้แยกหน้าสารบัญออกจากหน้าหัวข้อจริง เพราะบรรทัดในสารบัญมีรูปเดียวกับหัวข้อที่มี
    เลขหน้าติดมาท้ายบรรทัดเป๊ะ ๆ ("ACKNOWLEDGEMENTS iii") ถ้าไม่แยก การยอมตัดเลขหน้า
    ท้ายบรรทัดจะทำให้หน้าสารบัญถูกนับเป็นหน้ากิตติกรรมประกาศ

    วัดกับเล่มจริงสามเล่ม: หน้าสารบัญได้ 13-20 บรรทัด หน้าสารบัญตาราง/รูปได้ 3-6
    ส่วนหน้าปก หน้าลงนาม หน้ากิตติกรรมประกาศ และหน้าบทคัดย่อได้ 0-1 บรรทัด
    """
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return sum(1 for line in lines
               if _TOC_ENTRY_TAIL.search(space_dot_leader(line))) >= min_entries


def _strip_toc_page_number(text):
    s = space_dot_leader(text)
    # ตัดเลขหน้าท้ายบรรทัดออกก่อน (อารบิก/โรมัน/อักษรไทย)
    # รองรับ "ช่วงหน้า" ด้วย เช่น "LIST OF TABLES xi-xii" / "สารบัญตาราง ฎ-ฏ"
    # เล่มที่หัวข้อกินสองหน้าเขียนแบบนี้ ถ้าไม่ตัดจะจำแนกหัวข้อไม่ออก แล้วฟ้องผิดว่า
    # "ไม่พบหัวข้อ LIST OF TABLES ในสารบัญ" ทั้งที่มีอยู่ (เล่มที่ 3)
    s = re.sub(rf'\s+{_TOC_PAGE_TOKEN}(?:\s*[-–—]\s*{_TOC_PAGE_TOKEN})?\s*$', '', s,
               flags=re.I)
    # ตัด "จุดไข่ปลา" (dot leader) ที่ลากเชื่อมชื่อหัวข้อกับเลขหน้า เช่น
    #   "LIST OF TABLES ......................" หรือ "ABSTRACT ………… ."
    # มันคือเส้นประของ template ไม่ใช่การสะกด ถ้าไม่ตัดจะทำให้ compare_values
    # (rule toc_heading เป็น case_sensitive จึงข้ามการเทียบแบบ norm) มองว่า
    # หัวข้อสะกดผิดทุกบรรทัด ทั้งที่ถูกต้อง — ตัดชุดจุด/ellipsis ตั้งแต่ 2 ตัวขึ้นไป
    s = re.sub(r'\s*(?:[.…]\s*){2,}$', '', s)
    return s.strip()


def _toc_page_label(text):
    """Return the page label printed at the end of one TOC entry.

    ถ้าเขียนเป็นช่วง ("xi-xii") ให้ยึด "หน้าแรก" เพราะกฎที่ใช้ค่านี้ถามว่า
    หัวข้อเริ่มหน้าไหน
    """
    spaced = space_dot_leader(text)
    match = re.search(rf'\s({_TOC_PAGE_TOKEN})\s*[-–—]\s*{_TOC_PAGE_TOKEN}\s*$',
                      spaced, re.I) or \
        re.search(r'\s(\d{1,4}|[ivxlcdm]+|[ก-ฮ])\s*$', spaced, re.I)
    if not match:
        return ""
    label = match.group(1)
    return str(int(label)) if label.isdigit() else label.lower()


# ชื่ออังกฤษต่อท้ายชื่อส่วนในข้อ "เล่มมี... แต่ไม่ปรากฏในสารบัญ" — ถ้อยคำเดิมของข้อภาคผนวก
# มี "(APPENDIX)" อยู่แล้ว นักศึกษาเล่มอังกฤษจะรู้ว่าต้องเพิ่มหัวข้อคำไหน
_TOC_SECTION_GLOSS = {"appendix": " (APPENDIX)", "biography": " (BIOGRAPHY)"}


def is_list_page_heading(line):
    """บรรทัดนี้เป็นหัวเรื่องของหน้าสารบัญ / สารบัญตาราง / สารบัญรูปภาพ / คำอธิบายสัญลักษณ์ เอง (มี "(ต่อ)" หรือไม่ก็ได้) (อัปเดต 1.17.2)

    เจ้าของ 27 พ.ย. 2569: *"หน้าที่เป็นหน้าที่ต่อไปของสารบัญ ก็สามารถใช้คำว่า สารบัญ (ต่อ) ได้ หรือจะใช้ สารบัญ ก็ได้ หลักการเดียวกันกับ
    สารบัญประเภทอื่นๆ หน้าที่ 2 เป็นต้นไป ก็ให้ใช้หลักการนี้ได้ ซึ่งถือว่าไม่ผิด"* — เล่มจริงหน้าที่สองของสารบัญขึ้นหัวว่า "สารบัญ (ต่อ)"
    บรรทัดนี้อยู่ในรายการบรรทัดสารบัญ (toc_lines) แล้วตัวหาหัวข้อสะกดผิดจับคู่กับ "สารบัญตาราง" (ที่สารบัญไม่ได้ลงไว้)
    ได้แดง 'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "สารบัญ (ต่อ)"' — หัวเรื่องของหน้าไม่ใช่รายการในสารบัญ จึงไม่นำมาเทียบ
    """
    head = without_continuation(line)
    return is_toc_heading(head) or bool(_toc_section_kind(head).startswith("list_"))


def _toc_misspelled_heading(toc_lines, want, min_ratio=0.7):
    """บรรทัดในสารบัญที่ "น่าจะใช่หัวข้อนี้แต่สะกดผิด" — คืน (หัวข้อที่พบ, ดัชนีหน้า)

    เล่มจริงพิมพ์ "ประวัติผู้จัย" ตก "วิ" จาก "ประวัติผู้วิจัย" ตัวจำแนกหัวข้อจึงไม่รู้จัก
    แล้วระบบฟ้องว่า "ไม่พบหัวข้อ ... ในสารบัญ" ทั้งที่บรรทัดพิมพ์อยู่ในสารบัญ
    เจ้าหน้าที่เห็นแล้วนึกว่าระบบอ่านไม่เจอ ทั้งที่ปัญหาจริงคือ "สะกดผิด"
    ซึ่งเป็นคนละวิธีแก้กัน (แก้ตัวสะกด ไม่ใช่เพิ่มบรรทัดใหม่)

    ข้ามบรรทัดที่จำแนกเป็นหัวข้ออื่นได้แล้ว เพื่อไม่ให้หัวข้อที่มีอยู่จริงถูกดึงมาตอบผิดที่
    """
    want_key = norm(want)
    best, best_ratio = None, min_ratio - 1e-9
    for page_idx, line in toc_lines:
        head = _strip_toc_page_number(line).strip()
        if not head or _toc_section_kind(line) or is_list_page_heading(head):
            continue
        ratio = difflib.SequenceMatcher(None, norm(head), want_key).ratio()
        if ratio > best_ratio:
            best, best_ratio = (head, page_idx), ratio
    return best


# คำที่ใช้บอกว่า "บรรทัดนี้คือหัวข้อเดิมที่ยกมาต่อ" ไม่ใช่หัวข้อใหม่
# เทียบด้วย norm() เพราะ PDF ทำวรรณยุกต์ของ "ต่อ" หลุดเป็นประจำ
_CONTINUATION_WORDS = {norm("ต่อ"), "CONT", "CONTD", "CONTINUED", "CONTINUE"}
_TRAILING_PAREN = re.compile(r"\(([^()]*)\)\s*$")


def is_continuation_heading(line):
    """บรรทัดสารบัญ/หัวบทนี้เป็นบรรทัด "(ต่อ)" ของหัวข้อเดิมหรือไม่

    เจ้าหน้าที่กำหนด (ส.ค. 2569): บางเล่มเขียนสารบัญเป็น

        บทที่ 3 วิธีดำเนินการวิจัย        21
        บทที่ 3 วิธีดำเนินการวิจัย (ต่อ)   25

    สองบรรทัดนี้คือ **บทที่ 3 บทเดียว** ไม่ผิด ถ้านับเป็นสองบทจะพังสองทาง:
    จำนวนบทในสารบัญเกินจากเนื้อหา (ฟ้องผิด) และ toc_map เก็บบรรทัดหลังไว้
    ทำให้ชื่อบทที่เอาไปเทียบกลายเป็น "วิธีดำเนินการวิจัย (ต่อ)" (ฟ้องผิดอีกข้อ)

    ตัดเลขหน้า/จุดไข่ปลาท้ายบรรทัดออกก่อน เพราะคำว่า (ต่อ) ไม่ได้อยู่ท้ายบรรทัดเสมอ
    ("บทที่ 3 วิธีดำเนินการวิจัย (ต่อ) 25")
    """
    head = _strip_toc_page_number(line or "")
    found = _TRAILING_PAREN.search(head)
    return bool(found and norm(found.group(1)) in _CONTINUATION_WORDS)


def without_continuation(line):
    """ตัดคำว่า "(ต่อ)" / "(Cont.)" / "(CONT)" ท้ายหัวข้อออก

    เจ้าหน้าที่กำหนด (ก.ย. 2569): "สารบัญ" กับ "สารบัญ (ต่อ)" และ
    "TABLE OF CONTENTS" กับ "TABLE OF CONTENTS (Cont.)" คือหัวข้อเดียวกัน
    """
    head = _strip_toc_page_number(line or "")
    found = _TRAILING_PAREN.search(head)
    if found and norm(found.group(1)) in _CONTINUATION_WORDS:
        return head[:found.start()].strip()
    return head


def is_toc_heading(line):
    """บรรทัดนี้เป็นหัวข้อหน้าสารบัญไหม (นับหน้าต่อด้วย)

    ต้องนับหน้าต่อเป็นหน้าสารบัญ ไม่งั้นรายการที่ตกไปอยู่หน้าถัดไป (มักเป็น
    ภาคผนวกกับประวัติผู้วิจัย) จะถูกฟ้องว่า "ไม่พบหัวข้อ ... ในสารบัญ" ทั้งที่พิมพ์ไว้ครบ
    """
    return norm(without_continuation(line)) in N_TOC


def _toc_section_kind(text):
    """Classify one non-chapter TOC entry using its visible heading."""
    normalized = norm(_strip_toc_page_number(text))
    if normalized in N_ACK:
        return "ack"
    if normalized.startswith(norm("บทคัดย่อภาษาอังกฤษ")):
        return "abstract_en"
    if normalized == N_ABSTRACT_TH or normalized.startswith(norm("บทคัดย่อภาษาไทย")):
        return "abstract_th"
    if any(normalized.startswith(term) for term in N_ABSTRACT_TH_EN):
        return "abstract_th"
    if normalized == "ABSTRACT" or any(normalized.startswith(term)
                                       for term in N_ABSTRACT_EN_EN):
        return "abstract_en"
    # เอกพจน์ "LIST OF TABLE" ฯลฯ = ส่วนเดียวกัน (อัปเดต 1.25) — สะกดผิดแจ้งแยก ไม่ใช่ "ไม่พบส่วน"
    if normalized in (norm("สารบัญตาราง"), "LISTOFTABLES", "LISTOFTABLE"):
        return "list_tables"
    if normalized in (norm("สารบัญรูป"), norm("สารบัญรูปภาพ"), norm("สารบัญภาพ"), "LISTOFFIGURES", "LISTOFILLUSTRATIONS",
                      "LISTOFFIGURE", "LISTOFILLUSTRATION"):
        return "list_figures"
    if normalized in (norm("คำย่อ"), norm("คำอธิบายสัญลักษณ์/คำย่อ"), "LISTOFABBREVIATIONS", "LISTOFABBREVIATION"):
        return "list_abbreviations"
    if any(normalized.startswith(term) for term in N_REF):
        return "references"
    if normalized in N_BIO or normalized == N_BIO_SHORT:
        return "biography"
    if any(normalized.startswith(term) for term in N_APPENDIX):
        return "appendix"
    return ""


def abstract_overflow_count(page_text):
    """จำนวนบรรทัดต้นหน้า (นับแบบ page_text.split("\\n")) ที่เป็นท้ายบทคัดย่ออีกภาษาซึ่งล้นมา — 0 ถ้าไม่มี (อัปเดต 2.2)

    เล่มจริง (18 ธ.ค. 2569): บทคัดย่ออังกฤษอยู่หน้า iv แต่ KEYWORDS กับ "64 pages" ล้นไปหน้า v แล้วบทคัดย่อไทยเริ่มต่อใต้
    บรรทัดนั้นในหน้าเดียวกัน — ระบบแดงว่าบทคัดย่ออังกฤษ "ไม่พบการระบุจำนวนหน้า" และบทคัดย่อไทยนับ KEYWORDS ของอังกฤษเป็นของตัวเอง
    หน้าแรกของบทคัดย่อเริ่มด้วยชื่อเรื่อง (หัว "บทคัดย่อ/ABSTRACT" อยู่ใต้ชื่อเรื่องและรายชื่อ) จึงดูเฉพาะบรรทัดก่อนหัวบทคัดย่อ
    สิ่งที่บอกว่าล้นมา = บรรทัด KEYWORDS/คำสำคัญ หรือบรรทัดจำนวนหน้า "N pages / N หน้า" ซึ่งปิดท้ายบทคัดย่อเสมอ
    ส่วนที่ล้น = ตั้งแต่ต้นหน้าถึงบรรทัดจำนวนหน้าตัวสุดท้าย (ไม่มีบรรทัดจำนวนหน้า = ถึงบรรทัด KEYWORDS)
    """
    kind, heading = front_section_kind(page_text or "")
    if kind not in ("abstract_en", "abstract_th"):
        return 0
    raws = (page_text or "").split('\n')
    head_at = next((k for k, raw in enumerate(raws) if soft(raw) == heading), None)
    if head_at is None:
        return 0
    last_count = last_keyword = None
    for k, raw in enumerate(raws[:head_at]):
        nl = norm(raw)
        if is_page_count_line(raw):
            last_count = k
        elif nl.startswith('KEYWORD') or nl.startswith(norm('คำสำคัญ')):
            last_keyword = k
    end = last_count if last_count is not None else last_keyword
    return 0 if end is None else end + 1


def _report_abstract_new_page(rep, thai_second, where):
    """บทคัดย่อที่เริ่มต่อใต้ท้ายบทคัดย่ออีกภาษาในหน้าเดียวกัน — แดง FRONT.ABSTRACT_NEW_PAGE (อัปเดต 2.2)

    ตรวจทั้งสองทาง (อังกฤษก่อนไทย และไทยก่อนอังกฤษ) · ถ้อยคำแบบ ก ของเจ้าของ (อัปเดต 2.2.1 — ถ้อยคำ 2.2 "ไม่ได้ขึ้นหน้าใหม่
    เริ่มต่อจาก…" ไม่มีประธาน เจ้าของว่า "แปลกๆ") ใช้ "บทคัดย่อภาษาไทย" — classify() จัดหมวดจากรหัสกฎ (โครงสร้างเล่ม)
    คำว่า "ภาษาไทย" จึงไม่พาข้อไปหมวดภาษาไม่ครบตามหลักสูตร · หมวดข้อความสรุป (บทคัดย่อ) และชีท (Abstract) ไม่เปลี่ยน
    เขียนถ้อยคำเต็มทั้งสองทาง ตัวอ่านโค้ดของหน้า /rules จะได้ไม่ประกอบคู่ที่เป็นไปไม่ได้ (ป้ายเดียวกันทั้งสองฝั่ง)
    """
    if thai_second:
        rep.add(ABSTRACT_NEW_PAGE_ZONE, "front_matter", f"บทคัดย่อภาษาไทย ({where})",
                "บทคัดย่อภาษาไทยเริ่มต่อท้ายบทคัดย่อภาษาอังกฤษในหน้าเดียวกัน",
                "บทคัดย่อภาษาไทยต้องเริ่มที่หน้าใหม่",
                "แทรกตัวแบ่งหน้า (Page Break) ก่อนบทคัดย่อภาษาไทย", "FRONT.ABSTRACT_NEW_PAGE")
    else:
        rep.add(ABSTRACT_NEW_PAGE_ZONE, "front_matter", f"บทคัดย่อภาษาอังกฤษ ({where})",
                "บทคัดย่อภาษาอังกฤษเริ่มต่อท้ายบทคัดย่อภาษาไทยในหน้าเดียวกัน",
                "บทคัดย่อภาษาอังกฤษต้องเริ่มที่หน้าใหม่",
                "แทรกตัวแบ่งหน้า (Page Break) ก่อนบทคัดย่อภาษาอังกฤษ", "FRONT.ABSTRACT_NEW_PAGE")


def abstract_page_label(start_idx, abs_en_pages, abs_th_pages):
    """ชื่อหน้าบทคัดย่อพร้อมภาษา เช่น "บทคัดย่อภาษาไทย"

    เล่มหลักสูตรไทยมีบทคัดย่อสองหน้า (ไทยและอังกฤษ) ถ้าตำแหน่งเขียนแค่ "บทคัดย่อ"
    เจ้าหน้าที่แยกไม่ออกว่าข้อไหนเป็นของหน้าไหน โดยเฉพาะเวลาสองหน้าฟ้องข้อความ
    เหมือนกัน (เล่มทดสอบ 3 ได้ "บทคัดย่อ (หน้า ง)" กับ "บทคัดย่อ (หน้า จ)")

    ใช้คำว่า "บทคัดย่อไทย" ไม่ใช่ "บทคัดย่อภาษาไทย" — สองเหตุผล: เป็นคำเดียวกับที่
    ระบบใช้อยู่แล้วใน _check_degree_abbr และเลี่ยงชนกับ classify() ที่จัดข้อความซึ่งมี
    คำว่า "ภาษาไทย"/"ภาษาอังกฤษ" เข้าหมวด "ภาษาไม่ครบตามหลักสูตร" ซึ่งจะทำให้
    ข้อของหน้าบทคัดย่อทุกข้อติดหมวดผิด

    รับ "หน้าเริ่ม" ของบทคัดย่อ ไม่ใช่หน้าใดก็ได้ในช่วง เพราะสองรายการนี้เก็บเฉพาะ
    หน้าเริ่ม — ผู้เรียกที่วนทีละหน้าในช่วงต้องส่งหน้าเริ่มของช่วงนั้นมา
    """
    if start_idx in set(abs_en_pages or ()):
        return "บทคัดย่ออังกฤษ"
    if start_idx in set(abs_th_pages or ()):
        return "บทคัดย่อไทย"
    return "บทคัดย่อ"


def _is_abstract_heading(text):
    """หัวเรื่อง 'บทคัดย่อ'/'ABSTRACT' เป็นตัวหนาตาม template อยู่แล้ว ไม่ใช่ข้อสังเกต"""
    nl = norm(_strip_toc_page_number(text))
    return (nl == 'ABSTRACT'
            or nl in N_ABSTRACT_TH_EN or nl in N_ABSTRACT_EN_EN
            or nl == N_ABSTRACT_TH
            or nl.startswith(norm('บทคัดย่อภาษา')))


def _toc_chapter_title(text):
    """Return only the visible chapter title, without chapter/page numbers.

    PDF ภาษาไทยมักดึง "บทที่ 1" ออกมาเป็น "บทท ี่ 1" (สระ/วรรณยุกต์หลุดจากตำแหน่ง)
    จึงยอมรับ combining mark และช่องว่างแทรกระหว่างคำนำหน้ากับเลขบท
    """
    return re.sub(
        # "CHAPTER I: INTRODUCTION" มีโคลอนหลังเลขบท (อัปเดต 2.4) — ตัดโคลอนออกด้วย ไม่ใช่ส่วนของชื่อบท
        r'^(?:CHAPTER|บทท)[ั-๎\s.]*(?:\d+\s*|[IVXL\u2160-\u217F]+(?=[\s:])\s*)(?::\s*)?',
        '',
        _strip_toc_page_number(text),
        flags=re.I,
    ).strip()


# บรรทัดสารบัญที่มีแต่ "CHAPTER 2" ไม่มีชื่อบท — _strip_toc_page_number อ่านเลขบท
# เป็นเลขหน้าแล้วตัดทิ้ง เหลือคำว่า CHAPTER ลอย ๆ ซึ่งไม่ใช่ชื่อบท ห้ามเอาไปแสดง
_TOC_CHAPTER_WORD_ONLY = re.compile(r'^(?:CHAPTER|บทท)\d*$', re.I)
_TOC_BARE_CHAPTER = re.compile(r'^\s*(?:CHAPTER|บทท[ั-๎\s]*)\s*(\d{1,2}|[IVXL\u2160-\u217F]+)[\s.…·_-]*(\d{1,3})?\s*$', re.I)


def toc_title_continuation(next_line):
    """บรรทัดถัดจากรายการบทในสารบัญ ถ้าเป็นส่วนต่อของชื่อบท — '' ถ้าเป็นรายการใหม่

    รายการใหม่ = หัวข้อย่อยที่ขึ้นต้นด้วยเลข ("6.1 ...") บทอื่น ส่วนอื่นของเล่ม (บรรณานุกรม ภาคผนวก ประวัติ ฯลฯ) หรือ LIST OF ...
    ตัดเลขหน้าท้ายบรรทัดออกก่อน
    """
    text = _strip_toc_page_number(next_line or "").strip()
    if not text or re.match(r'\d', text) or not re.search(r'[A-Za-zก-๙]', text):
        return ""
    head = norm(text)
    if head.startswith(("CHAPTER", norm("บทที่"), "LISTOF")) or _toc_section_kind(text):
        return ""
    return text


def join_wrapped_title(first, rest):
    """ต่อบรรทัดชื่อบทที่ตัดขึ้นบรรทัดใหม่ — บรรทัดที่จบด้วยขีด ("…AI-IN-" / "CLOUD USE …") ต่อแบบไม่เว้นวรรค (อัปเดต 2.2.1)

    เล่มจริงสารบัญบทที่ 3 ตัดกลางคำ "AI-IN-CLOUD" ที่ขีด · บรรทัดที่จบด้วยคำเต็มต่อด้วยวรรคเดียวเหมือนเดิม
    """
    first, rest = (first or "").rstrip(), (rest or "").strip()
    if not rest:
        return first
    if not first:
        return rest
    return f"{first}{rest}" if re.search(r'[-‐‑]$', first) else f"{first} {rest}"


def toc_title_joined(toc_title, next_line, target):
    """ชื่อบทในสารบัญรวมบรรทัดถัดไป เมื่อรวมแล้วตรง target (ชื่อบทในเนื้อหา) — ไม่งั้นคืนชื่อเดิม

    เล่มจริง 10 พ.ย. 2569 พิมพ์ "CHAPTER 6 EXPERIMENTAL STUDY AND PERFORMANCE 141" แล้ว "EVALUATION" ตกบรรทัดถัดไปหลังเลขหน้า
    ระบบอ่านแค่บรรทัดแรก จึงแจ้งแดงว่าชื่อบทในสารบัญกับในเนื้อหาไม่ตรง · รวมเฉพาะเมื่อรวมแล้วตรง ชื่อที่ขาดคำจริงจึงยังแจ้งเหมือนเดิม
    """
    rest = toc_title_continuation(next_line)
    if rest and target and norm(join_wrapped_title(toc_title, rest)) == norm(target):
        return join_wrapped_title(toc_title, rest)
    return toc_title


def chapter_title_wrapped_join(toc_title, toc_next, body_title, body_next):
    """ชื่อบทที่สารบัญกับเนื้อหาตรงกันเมื่อรวมบรรทัดต่อของแต่ละฝั่ง (ข้อความฝั่งเนื้อหา) — '' ถ้ารวมแล้วก็ไม่ตรง (อัปเดต 1.12.2)

    ไม่สนว่าแต่ละฝั่งตัดบรรทัดตรงคำไหน

    เล่มจริง (25 พ.ย. 2569) สารบัญ "CHAPTER 4 STRATEGIC RECOMMENDATIONS AND 44" / "IMPROVEMENT ALTERNATIVES"
    เนื้อหา "STRATEGIC RECOMMENDATIONS AND IMPROVEMENT" / "ALTERNATIVES" — รวมแล้วตรงกัน แต่ระบบเทียบบรรทัดแรกจึงแดง
    บรรทัดต่อต้องไม่ใช่หัวข้อย่อย บทอื่น หรือส่วนอื่นของเล่ม (toc_title_continuation) และต้องรวมแล้วตรงทุกตัว
    """
    if not toc_title or not body_title:
        return ""
    toc_rest, body_rest = toc_title_continuation(toc_next), toc_title_continuation(body_next)
    tocs = {norm(toc_title)} | ({norm(join_wrapped_title(toc_title, toc_rest))} if toc_rest else set())
    bodies = [body_title] + ([join_wrapped_title(body_title, body_rest)] if body_rest else [])
    return next((soft(b) for b in reversed(bodies) if norm(b) in tocs), "")


def toc_bare_chapter(line, next_line=""):
    """เลขบทของบรรทัดสารบัญที่มีแต่ "CHAPTER I" ไม่มีชื่อบท — None ถ้ามีชื่อบท หรือไม่ใช่บรรทัดบท

    เจ้าของตรวจเล่มจริง 31 ต.ค. 2569: "ชื่อบทในหน้าสารบัญ เขามีแค่ CHAPTER ไม่ใช่ชื่อบท" เดิมขึ้นว่า "ไม่พบรายการบทในสารบัญ"
    บรรทัดที่พิมพ์เลขหน้าแล้วคือรายการจบในตัว ส่วนบรรทัดที่ยังไม่มีเลขหน้า ชื่อบทอาจอยู่บรรทัดถัดไป
    (บรรทัดถัดไปที่เป็นหัวข้อย่อย "1.1 ..." บทอื่น หรือส่วนอื่นของเล่ม ไม่ใช่ชื่อบท)
    """
    found = _TOC_BARE_CHAPTER.match(line or "")
    if not found:
        return None
    following = (next_line or "").strip()
    if (not found.group(2) and following and not re.match(r'\d', following)
            and not _TOC_BARE_CHAPTER.match(following) and not _toc_section_kind(following)):
        return None
    token = found.group(1)
    return int(token) if token.isdigit() else _roman_to_int(token)


def toc_title_overflow(line, following, limit=2):
    """บรรทัดต่อของชื่อบทยาวในสารบัญ (ไม่เกิน 2 บรรทัด) → (ข้อความต่อรวมกัน, เลขหน้าบนบรรทัดต่อ หรือ None)

    อัปเดต 1.21 (เจ้าของ 2 ธ.ค. 2569 "หากชื่อบทยาวมากจนเกิน 1-2 บรรทัด มันจะแจ้งไหม ซึ่งถ้าแบบนั้นก็ไม่ผิด"):
    - บรรทัดบทยังไม่มีเลขหน้า ("CHAPTER 2 RESEARCH DESIGN AND METHODS" / "OF THE STUDY ..... 7") — ต่อจนถึงบรรทัดที่มีเลขหน้า
      แล้วใช้เลขหน้านั้น (เดิมได้เหลือง "ไม่มีเลขหน้า")
    - บรรทัดบทมีเลขหน้าแล้ว ("บทที่ 2 การทบทวน… 7" / "ที่เกี่ยวข้องกับ…") — ต่อเฉพาะบรรทัดที่ไม่มีเลขหน้า บรรทัดที่มีเลขหน้าคือรายการใหม่
    บรรทัดต่อต้องผ่าน toc_title_continuation (ไม่ใช่หัวข้อย่อย บทอื่น ส่วนอื่นของเล่ม LIST OF)
    """
    has_page = bool(re.search(r'\d\s*$', line or ""))
    parts, page = [], None
    for text in following[:limit]:
        text = (text or "").strip()
        if not toc_title_continuation(text):
            break
        ends = re.search(r'(\d{1,3})\s*$', text)
        if has_page and ends:
            break
        parts.append(text)
        if ends:
            page = int(ends.group(1))
            break
    joined = ""
    for part in parts:
        joined = join_wrapped_title(joined, part)
    return joined, page


def toc_split_chapter(line, next_line):
    """บรรทัดสารบัญ "บทที่ N" (ไม่มีชื่อบท ไม่มีเลขหน้า) ที่ชื่อบท+เลขหน้าอยู่บรรทัดถัดไป → บรรทัดรวม "บทที่ N <ชื่อบท> <หน้า>" หรือ ''

    อัปเดต 1.20.4 (เจ้าของ 2 ธ.ค. 2569 "ส่วนสารบัญ ระบบไม่สามารถอ่านชื่อบทได้เนื่องจากบรรทัด … ควรแก้ไขให้รองรับกรณีแบบนี้ด้วย"):
    เล่มจริงพิมพ์ "บทที่ 1" แล้ว "บทนำ ......... 1" บรรทัดถัดไปทุกบท — เดิมทิ้งทั้งสองบรรทัด ได้แดง "ไม่พบรายการบทในสารบัญ"
    บรรทัดถัดไปต้องเป็นชื่อบทจริง (toc_title_continuation: ไม่ใช่หัวข้อย่อย "1.1" บทอื่น ส่วนอื่นของเล่ม หรือ LIST OF)
    ไม่งั้นเป็นข้อเดิม "สารบัญมีแค่เลขบท" (toc_bare_chapter) · ไม่มีข้อแจ้งรูปแบบเพิ่ม
    """
    found = _TOC_BARE_CHAPTER.match(line or "")
    if not found or found.group(2) or not toc_title_continuation(next_line):
        return ""
    return f"{(line or '').strip()} {(next_line or '').strip()}"


def chapter_number_by_position(numbers):
    """{ตำแหน่ง: เลขบทที่ถูก} เมื่อเลขบทผิดตำแหน่งเดียวและเลขนั้นซ้ำกับบทอื่น — {} ถ้าไม่ชัด (ผิดหลายตำแหน่ง/บทอาจหายไปจริง)"""
    wrong = [k for k, number in enumerate(numbers) if number != k + 1]
    if len(wrong) == 1 and numbers.count(numbers[wrong[0]]) > 1:
        return {wrong[0]: wrong[0] + 1}
    return {}


def _toc_chapter_label(number, entries):
    """ป้ายบทที่ซ้ำ พร้อมชื่อบทตามที่เล่มพิมพ์ไว้ในสารบัญ

    เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าต้องบอกชื่อบทด้วย ไม่ใช่บอกแค่เลขบท เพราะสารบัญ
    ที่พิมพ์ซ้ำต้องเปิดไล่หาว่าบรรทัดไหน — ชื่อบทอ่านจากบรรทัดในสารบัญของเล่มเอง
    เล่มไทยจึงได้ชื่อไทย เล่มอังกฤษได้ชื่ออังกฤษ โดยไม่ต้องเดาภาษาของเล่ม
    ครอบด้วยเครื่องหมายคำพูดเพราะเป็น "ค่าที่อ่านได้จากเล่ม" ห้ามแปลเป็นอังกฤษ
    ถ้ารายการซ้ำใช้ชื่อคนละชื่อ ให้ยกมาทุกชื่อ เจ้าหน้าที่จะได้รู้ว่าซ้ำแบบไหน
    """
    titles = []
    for entry in entries:
        if entry[0] != number:
            continue
        title = soft(_toc_chapter_title(entry[3]))
        if _TOC_CHAPTER_WORD_ONLY.match(norm(title)):
            continue
        if title and title not in titles:
            titles.append(title)
    if not titles:
        return f"บทที่ {number}"
    return f'บทที่ {number} "' + '" / "'.join(titles) + '"'


# ---------- normalized heading keys ----------
N_ABSTRACT_TH = norm('บทคัดย่อ')
# หัวข้อบทคัดย่อ "ภาษาอังกฤษ" ของเล่มสองภาษา — template เขียน ABSTRACT (THAI)
# แต่เล่มจริงเขียน ABSTRACT IN THAI ด้วย (สำรวจ 11 เล่ม พบทั้งสองแบบ) ต้องรู้จักทั้งคู่
# ไม่งั้นสารบัญที่มีรายการนี้อยู่จริงจะถูกฟ้องว่า "ไม่พบหัวข้อบทคัดย่อภาษาไทยในสารบัญ"
# และหัวเรื่องบนหน้าถูกฟ้องเป็น "ข้อความตัวหนาที่ไม่ใช่หัวข้อ" ทั้งที่เป็นหัวข้อจริง
#
# ต่างจาก N_TOC_WRONG ตรงที่ "ไม่มีข้อฟ้องตามหลัง" — เจ้าหน้าที่ตัดสิน (ก.ย. 2569) ว่า
# ABSTRACT IN THAI ถือเป็นเรื่องเดียวกับ ABSTRACT (THAI) ปล่อยผ่านได้ ส่วน CONTENTS
# ยังต้องฟ้องให้แก้เป็น TABLE OF CONTENTS ความต่างนี้ตั้งใจ ห้ามไล่ให้เหมือนกัน
N_ABSTRACT_TH_EN = ('ABSTRACTTHAI', 'ABSTRACTINTHAI')
N_ABSTRACT_EN_EN = ('ABSTRACTENGLISH', 'ABSTRACTINENGLISH')
N_ACK = [norm('กิตติกรรมประกาศ'), 'ACKNOWLEDGEMENT', 'ACKNOWLEDGEMENTS']
# หัวข้อสารบัญตาม template คือ "TABLE OF CONTENTS" / "สารบัญ" เท่านั้น
# ส่วน CONTENT / CONTENTS เป็นคำที่เล่มจริงพิมพ์ผิดมา ต้องรู้จักไว้เพื่อ "หาหน้าสารบัญเจอ"
# (ไม่งั้นการตรวจสารบัญทั้งชุดเงียบไปทั้งเล่ม แล้วยังฟ้องผิดว่า "ไม่พบหน้าสารบัญ")
# แล้วค่อยฟ้องแยกว่าให้แก้หัวข้อเป็น TABLE OF CONTENTS
TOC_HEADING_CANONICAL = 'TABLE OF CONTENTS'
N_TOC_WRONG = ['CONTENTS', 'CONTENT']
N_TOC = [norm('สารบัญ'), 'TABLEOFCONTENTS'] + N_TOC_WRONG
N_LISTS = [norm('สารบัญตาราง'), norm('สารบัญรูป'), norm('สารบัญรูปภาพ'), norm('สารบัญภาพ'),
           norm('คำย่อ'), norm('คำอธิบายสัญลักษณ์/คำย่อ'),
           'LISTOFTABLES', 'LISTOFFIGURES', 'LISTOFABBREVIATIONS', 'LISTOFILLUSTRATIONS']
# หัวข้อ LIST OF … ที่เขียนเป็นเอกพจน์ → หัวข้อตาม template (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569 "ทำไมถึงผิด มันมีนะ ในหน้า ix")
# เล่มจริงพิมพ์หน้า "LIST OF ABBREVIATION" ระบบไม่นับเป็นหน้าคำย่อ จึงแดง "สารบัญระบุหัวข้อ ... แต่ไม่พบส่วนดังกล่าวในเล่ม"
# เกณฑ์ฟันธง: ตรงคำเอกพจน์ของหัวข้อ template ทั้ง 4 ตัวเท่านั้น ไม่ใช่ความใกล้เคียง — หน้านั้นนับเป็นหน้ารายการ และแจ้งส้มว่าหัวข้อสะกดผิด
LIST_HEADING_SINGULAR = {'LISTOFTABLE': 'LIST OF TABLES', 'LISTOFFIGURE': 'LIST OF FIGURES',
                         'LISTOFABBREVIATION': 'LIST OF ABBREVIATIONS', 'LISTOFILLUSTRATION': 'LIST OF ILLUSTRATIONS'}
N_ENTITLED = ['ENTITLED', norm('เรื่อง')]
# ข้อความที่ template หน้าลงนามพิมพ์ไว้เอง — ทางจับสำรองของหน้าลงนามที่ไม่มีบรรทัดหัวข้อ (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569)
# สำรวจเล่มจริง 10 เล่ม: ประโยคนี้ร่วมกับคำว่า committee/คณะกรรมการ อยู่เฉพาะบนหน้าลงนาม ไม่พบบนปก บทคัดย่อ หรือสารบัญ
N_SIG_TEMPLATE_SENTENCES = (norm("was submitted to the Faculty of Graduate Studies"), norm(SIGNATURE_TEMPLATE_TH_TAIL))
N_SIG_COMMITTEE_WORDS = ("COMMITTEE", norm("คณะกรรมการ"))
N_REF = ['REFERENCES', 'REFERENCE', 'BIBLIOGRAPHY', norm('รายการอ้างอิง'), norm('บรรณานุกรม')]
# ชื่ออื่นที่นักศึกษาใช้เรียกหน้ารายการอ้างอิง (อัปเดต 1.17.2) — ไม่ใช่ชื่อที่ถูก แต่คือส่วนเดียวกัน แจ้งแบบชื่อผิด ไม่ใช่ "ไม่พบ"
# เจ้าของ 27 พ.ย. 2569 *"จริงๆ ในเล่มมีส่วนนี้นะ แต่เขาเขียนผิดเป็น "เอกสารอ้างอิง" ซึ่งลักษณะการแจ้งให้แจ้ง น่าจะต้องเป็นเหมือน
# ที่แจ้งว่าชื่อบทผิด มากกว่า"* · เทียบทั้งบรรทัด (หลัง norm และตัด "(ต่อ)") ไม่ใช่คำที่ขึ้นต้น
N_REF_OTHER_NAMES = {norm(name) for name in (
    'เอกสารอ้างอิง', 'อ้างอิง', 'รายการเอกสารอ้างอิง', 'หนังสืออ้างอิง', 'เอกสารและสิ่งอ้างอิง',
    'LITERATURE CITED', 'LITERATURES CITED', 'WORKS CITED', 'REFERENCE LIST', 'LIST OF REFERENCES',
    'CITED REFERENCES', 'CITED LITERATURE')}


def toc_end_order(toc_lines, names):
    """[(ชื่อส่วน, ดัชนีหน้าสารบัญ)] ของส่วนท้ายเล่มตามลำดับบรรทัดในสารบัญ (อัปเดต 2.2) — เฉพาะชื่อใน names ครั้งแรกที่พบ

    ชื่อส่วนเป็นชื่อเดียวกับกฎลำดับส่วนท้ายในเนื้อหา ("รายการอ้างอิง/บรรณานุกรม" "ภาคผนวก" "ประวัติผู้วิจัย")
    อ่านหัวบรรทัด (ตัดเลขหน้าและ "(ต่อ)") ไม่ใช่คำที่ปนอยู่กลางบรรทัด — ชื่อบทหรือหัวข้อย่อยที่มีคำเหล่านี้อยู่ข้างในไม่นับ
    """
    found = {}
    for page_idx, line in toc_lines:
        key = norm(without_continuation(_strip_toc_page_number(line or "")))
        if not key:
            continue
        if any(key.startswith(w) for w in N_REF) or key in N_REF_OTHER_NAMES:
            name = "รายการอ้างอิง/บรรณานุกรม"
        elif any(key.startswith(w) for w in N_APPENDIX):
            name = "ภาคผนวก"
        elif any(key.startswith(w) for w in N_BIO) or key == N_BIO_SHORT:
            name = "ประวัติผู้วิจัย"
        else:
            continue
        if name in names and name not in found:
            found[name] = page_idx
    return list(found.items())


def is_misnamed_reference_heading(line):
    """หัวเรื่องที่ใช้ชื่ออื่นแทน "รายการอ้างอิง/บรรณานุกรม" (REFERENCES/BIBLIOGRAPHY) ไหม (อัปเดต 1.17.2)"""
    return norm(without_continuation(_strip_toc_page_number(line or ""))) in N_REF_OTHER_NAMES


def _report_misnamed_references(rep, printed, page_idx, toc_idx, page_ref, program_language):
    """แดงข้อเดียวแบบชื่อบทผิด — บอกตำแหน่งในสารบัญและ/หรือในเนื้อหาตามที่พบ (อัปเดต 1.17.2)

    expected ลงท้ายด้วยที่ที่ต้องแก้ ไม่ใช่เครื่องหมายคำพูด (อัปเดต 1.17.3 เจ้าของ 27 พ.ย. 2569 'เขียนเป็น "ต้องแก้เป็น "รายการอ้างอิง"
    หรือ "บรรณานุกรม" ทั้งในสารบัญและในเนื้อหา" สิ') — เดิมจบด้วยคำพูด _corrected_value ดึงตัวท้ายไป ข้อความสรุปจึงเหลือ
    'ต้องแก้เป็น "บรรณานุกรม"' ตัวเดียว
    """
    one, other = reference_term_choice(program_language, printed)
    places = []
    if toc_idx is not None:
        places.append(f"ในสารบัญ ({page_ref(toc_idx)})")
    if page_idx is not None:
        places.append(f"ในเนื้อหา ({page_ref(page_idx)})")
    where = " ทั้งในสารบัญและในเนื้อหา" if len(places) == 2 else (" ในสารบัญ" if toc_idx is not None else " ในเนื้อหา")
    rep.add("RED", "end_matter", "รายการอ้างอิง " + " และ".join(places),
            f'หัวข้อนี้ในเล่มเขียนว่า "{printed}"',
            f'ต้องแก้เป็น "{one}" หรือ "{other}"{where}',
            f'แก้หัวข้อเป็น "{one}" หรือ "{other}"{where}',
            "END.STRUCTURE")
N_BIO = ['BIOGRAPHY', norm('ประวัติผู้วิจัย'), norm('ประวัติผู้เขียน')]
# หัวข้อ "ประวัติ" เฉย ๆ — เล่มจริง 6538041 SHPP/D ตั้งหัวข้อหน้าสุดท้ายแบบนี้ ระบบเลยฟ้องผิดว่า
# "ไม่พบประวัติผู้วิจัย" (เจ้าหน้าที่: "ประวัติผู้วิจัย ... ในส่วนท้ายมีนะ") คำเดียวนี้อาจเป็นหัวข้อ
# ในเนื้อหาได้ หน้าเล่มจึงต้องมีช่องข้อมูลของประวัติด้วย (looks_like_biography) ส่วนในสารบัญ
# บรรทัด "ประวัติ <เลขหน้า>" คือรายการของหน้านี้แน่นอน
N_BIO_SHORT = norm('ประวัติ')
# ช่องข้อมูลที่หน้าประวัติผู้วิจัยของ template มีทุกเล่ม (วัดจากเล่มจริงไทย 2 เล่ม อังกฤษ 4 เล่ม)
_BIO_FIELDS = (norm('ชื่อ-สกุล'), norm('วัน เดือน ปีเกิด'), norm('สถานที่เกิด'),
               norm('ประวัติการศึกษา'), norm('วุฒิการศึกษา'),
               'DATEOFBIRTH', 'PLACEOFBIRTH', 'INSTITUTIONSATTENDED')


def looks_like_biography(page_text):
    """หน้านี้มีช่องข้อมูลของประวัติผู้วิจัยอย่างน้อยสองช่องไหม — ดูจากสิ่งที่ควรอยู่ในหน้า

    ชื่อ-สกุล / วัน เดือน ปีเกิด / สถานที่เกิด / ประวัติการศึกษา (อังกฤษ: DATE OF BIRTH /
    PLACE OF BIRTH / INSTITUTIONS ATTENDED) เทียบด้วย norm จึงรับ "ชื่อ – สกุล" และ
    "ประวิติการศึกษา" (สะกดผิดในเล่มจริง) ได้
    """
    text = norm(page_text)
    return sum(1 for field in _BIO_FIELDS if field in text) >= 2


def expected_biography_heading(program_language, printed=""):
    """หัวข้อหน้าประวัติผู้วิจัยที่ถูกต้อง: เล่มไทย "ประวัติผู้วิจัย" เล่มอังกฤษ "BIOGRAPHY"

    ประกาศฯ ข้อ 4.1.3.3 หน้า 6 และ 4.2.3.3 หน้า 7 เรียกส่วนนี้ว่า "ประวัติผู้วิจัย (Biography)"
    คู่มือใช้ "ประวัติผู้วิจัย" ในตัวอย่างเล่มไทยทุกหน้า และ "BIOGRAPHY" ในเล่มอังกฤษทุกหน้า
    ไทย-อังกฤษทำเล่มเป็นภาษาอังกฤษ จึงใช้ BIOGRAPHY เหมือนนานาชาติ
    ไม่รู้ภาษาเล่ม (ไม่มีข้อมูลอนุมัติ หรือไฟล์ eThesis เป็นของคนอื่น) ยึดอักษรของหัวข้อที่พิมพ์
    """
    if program_language == "thai":
        return "ประวัติผู้วิจัย"
    if program_language in ("international", "thai_english"):
        return "BIOGRAPHY"
    return "ประวัติผู้วิจัย" if re.search(r"[ก-๙]", printed or "") else "BIOGRAPHY"


def _report_biography_heading(rep, printed, want, loc):
    """หัวข้อหน้าประวัติผู้วิจัยต้องตรงตามประกาศฯ — เจ้าหน้าที่สั่ง (ก.ย. 2569)

    "หน้าประวัติเล่มนี้เขียนหัวข้อแค่ "ประวัติ" ไม่ใช่ "ประวัติผู้วิจัย" หัวข้อประวัติผู้วิจัย
    ก็ควรต้องถูก" (เล่มจริง 6538041 SHPP/D) — ระบบหาหน้านี้เจอได้จากหัวข้อ "ประวัติ" /
    "ประวัติผู้เขียน" ด้วย (is_biography_heading) แต่หาเจอไม่ได้แปลว่าหัวข้อถูก
    ไม่ฟ้องเรื่องตัวพิมพ์ ("Biography" กับ "BIOGRAPHY") หรือช่องว่าง แต่ตัวสะกดไทยต้องครบทุกตัวรวมวรรณยุกต์/สระ
    (same_spelling — เจ้าหน้าที่สั่ง 6 ต.ค. 2569) สีแดงแบบเดียวกับหัวข้อหน้าสารบัญที่ไม่ใช่ TABLE OF CONTENTS
    """
    if not printed or same_spelling(printed, want):
        return
    rep.add("RED", "end_matter", loc,
            DetailText(f'หัวข้อหน้าประวัติผู้วิจัยเขียนว่า "{soft(printed)}"',
                       marks_only=marks_only_difference(printed, want)),
            f'ต้องแก้เป็น "{want}"', "", "END.STRUCTURE")


def _report_toc_biography_heading(rep, raw, want, loc):
    """บรรทัดประวัติผู้วิจัยในสารบัญต้องใช้หัวข้อเดียวกับที่ประกาศฯ กำหนด

    สารบัญนับ "ประวัติ <เลขหน้า>" เป็นรายการประวัติผู้วิจัยได้ (ไม่ฟ้องว่าไม่มี) แต่หัวข้อยังผิด
    ถ้าไม่ฟ้องตรงนี้ นักศึกษาแก้หัวข้อในหน้าจริงแล้วสารบัญยังเขียนว่า "ประวัติ" อยู่
    """
    head = soft(_strip_toc_page_number(raw or ""))
    if not head or same_spelling(head, want):
        return
    rep.add("RED", "front_matter", loc,
            DetailText(f'สารบัญเขียนหัวข้อนี้ว่า "{head}"', marks_only=marks_only_difference(head, want)),
            f'หัวข้อในสารบัญต้องเป็น "{want}"',
            f'แก้หัวข้อในสารบัญเป็น "{want}"', "FRONT.TOC_CONTENT")


def is_biography_heading(line, page_text):
    """บรรทัดหัวหน้านี้คือหัวข้อประวัติผู้วิจัยไหม — "ประวัติ" เฉย ๆ ต้องมีช่องข้อมูลประวัติในหน้าด้วย"""
    nl = norm(line)
    return nl in N_BIO or (nl == N_BIO_SHORT and looks_like_biography(page_text))

# คำเรียกส่วนอ้างอิง — ต้องเลือกใช้ "คำเดียว" และสารบัญต้องใช้คำเดียวกับหน้าจริง
_REF_TERM_GROUPS = (
    ("REFERENCES", ("REFERENCES", "REFERENCE")),
    ("BIBLIOGRAPHY", ("BIBLIOGRAPHY",)),
    ("รายการอ้างอิง", (norm("รายการอ้างอิง"),)),
    ("บรรณานุกรม", (norm("บรรณานุกรม"),)),
)


def toc_major_headings_sentence(program_language):
    """ชื่อหัวข้อระดับหลักในสารบัญที่ต้องเป็นตัวหนา เขียนด้วยภาษาของเล่ม

    เจ้าหน้าที่สั่ง (ก.ย. 2569) "เล่มไทยควรใช้คำไทย" — เล่มไทยไม่มีหัวข้อชื่อ ACKNOWLEDGEMENTS
    หรือ BIOGRAPHY อยู่จริง บรรทัด "ควรเป็น" ที่ยกชื่ออังกฤษมาจึงบอกไม่ได้ว่าต้องทำอะไร
    """
    if program_language == "thai":
        return ("กิตติกรรมประกาศ, บทคัดย่อ, สารบัญตาราง/สารบัญรูปภาพ, ชื่อบท, "
                "รายการอ้างอิง และ ประวัติผู้วิจัย ต้องเป็นตัวหนา")
    return ("ACKNOWLEDGEMENTS, ABSTRACT, LIST OF ..., ชื่อบท, REFERENCE(S) และ BIOGRAPHY "
            "ต้องเป็นตัวหนา")


def reference_term_choice(program_language, printed=""):
    """สองคำที่เล่มนี้ต้องเลือกใช้คำใดคำหนึ่ง — เล่มไทย "รายการอ้างอิง"/"บรรณานุกรม"
    เล่มอังกฤษ REFERENCES/BIBLIOGRAPHY (เกณฑ์เดียวกับ expected_biography_heading)

    เจ้าหน้าที่สั่ง (ก.ย. 2569) — เล่มจริง 6736605 NSCN/M เป็นเล่มไทย พิมพ์หัวข้อว่า
    "รายการอ้างอิง / บรรณานุกรม" ระบบบอกให้ "เลือกคำเดียว: REFERENCES หรือ BIBLIOGRAPHY"
    เจ้าหน้าที่แก้เป็น "รายการอ้างอิง หรือ บรรณานุกรม" ก่อนส่งให้นักศึกษา เพราะเล่มไทย
    ใช้หัวข้อภาษาอังกฤษไม่ได้ คำที่สั่งให้เลือกต้องเป็นคำที่เล่มนั้นใช้ได้จริง
    ไม่รู้ภาษาเล่ม (ไม่มีข้อมูลอนุมัติ หรือไฟล์ eThesis เป็นของคนอื่น) ยึดอักษรของหัวข้อที่พิมพ์
    """
    if program_language == "thai":
        return "รายการอ้างอิง", "บรรณานุกรม"
    if program_language in ("international", "thai_english"):
        return "REFERENCES", "BIBLIOGRAPHY"
    if re.search(r"[ก-๙]", printed or ""):
        return "รายการอ้างอิง", "บรรณานุกรม"
    return "REFERENCES", "BIBLIOGRAPHY"


def reference_terms(heading):
    """คืนรายชื่อคำเรียกส่วนอ้างอิงที่ปรากฏในหัวข้อ (ตัดเลขหน้า/จุดไข่ปลาออกก่อน)

    ถ้าคืนมากกว่า 1 คำ แปลว่าเลือกหลายคำ (เช่น "REFERENCES/BIBLIOGRAPHY") ซึ่งผิด
    ใช้เทียบว่าคำในสารบัญตรงกับหัวข้อในหน้าจริงหรือไม่ด้วย
    """
    nl = norm(_strip_toc_page_number(heading))
    return [label for label, keys in _REF_TERM_GROUPS if any(k in nl for k in keys)]
N_APPENDIX = ['APPENDIX', 'APPENDICES', norm('ภาคผนวก')]


def is_appendix_heading(line, page=None, sentences=None):
    """บรรทัดนี้หน้าตาเป็นหัวข้อภาคผนวก — ขึ้นต้นด้วยคำ "ภาคผนวก" / "APPENDIX" / "APPENDICES" เอง (อัปเดต 1.25)

    รับ "ภาคผนวก" "ภาคผนวก ก" "ภาคผนวก ก ชื่อภาคผนวก" "ภาคผนวก (ก)" "APPENDIX A: ..." "APPENDICES" ·
    บรรทัดที่ขึ้นต้นด้วยวงเล็บ/เครื่องหมายไม่ใช่หัวข้อ: เล่มจริง (เจ้าของส่ง 3 ธ.ค. 2569) หน้าเนื้อหาบทที่ 4 มีบรรทัด
    "(ภาคผนวก จ) บริบทด้านราคาคือ..." เป็นบรรทัดที่ 2 ของหน้า norm ตัดวงเล็บทิ้งจึงเคยนับเป็นหัวข้อภาคผนวก
    แล้วฟ้องลำดับส่วนท้ายเล่มผิด · ตำแหน่งในเล่ม (หลังหน้าแรกของบทสุดท้าย) ตรวจที่ผู้เรียกใน run_check
    page + sentences (อัปเดต 2.11.1) = ดัชนีหน้าของบรรทัดนี้ กับผลของ appendix_sentence_lines(pages) — บรรทัดที่อ่านแล้ว
    เป็นประโยคในย่อหน้า ("Appendix C presents the …") ไม่ใช่หัวข้อ · ผู้เรียกทุกที่ส่งมาด้วย เกณฑ์จึงเหมือนกันทั้งเล่ม
    """
    text = soft(line or "").strip()
    if not text or not text[0].isalpha():
        return False
    if not any(norm(text).startswith(term) for term in N_APPENDIX):
        return False
    return not (sentences and (page, (line or "").strip()) in sentences)


# บรรทัดที่ขึ้นต้นด้วยป้ายภาคผนวกแต่เป็นประโยคในย่อหน้า (อัปเดต 2.11.1 · BUG-008 เจ้าของแจ้ง 31 ธ.ค. 2569 "สารบัญระบุหน้า 107
# ซึ่งเป็นหน้าเริ่มของภาคผนวกอีกชุดหนึ่ง (ภาคผนวกชุดแรกอยู่หน้า 91) … ระบบอ่านผิดนะ") — เล่มจริงหน้า 91 ยังเป็นบทสุดท้าย
# บรรทัดที่ 3 ของหน้าเป็นต้นย่อหน้า "Appendix C presents the …" จึงถูกนับเป็นภาคผนวกชุดแรก ได้เหลืองสารบัญและส้มลำดับส่วนท้ายผิด
# ป้าย = คำภาคผนวก + ตัวอักษร/เลขกำกับ (ถ้ามี) · คำที่ตามป้ายบอกว่าเป็นประโยค:
#   ชัด (2 คะแนน) = กริยา/คำเชื่อมตัวพิมพ์เล็ก "presents" "is" "and" … · วงเล็บปิดลอย/จุลภาคหลังป้าย ("Appendix C), which")
#                  · ไทย "แสดง" "ประกอบด้วย" "ซึ่ง" "และ" "เป็น" "คือ" …
#   อ่อน (1 คะแนน) = ต้นประโยคหลังป้าย "Appendix B. The results …" (หัวข้อแบบ sentence case "Appendix B. The interview guide"
#                  ก็หน้าตาแบบนี้) · ไทย "นำเสนอ" "ระบุ" "สรุป" …
# สัญญาณประกอบ (ข้อละ 1): บรรทัดต่อเป็นประโยคเดียวกับบรรทัดถัดไป (บรรทัดถัดไปขึ้นต้นตัวพิมพ์เล็ก หรือบรรทัดยาวแบบเนื้อหา)
#   · หน้านั้นอยู่ก่อนหน้ารายการอ้างอิง ขณะที่มีหัวข้อภาคผนวกจริงอยู่หลังรายการอ้างอิง
# ครบ 3 คะแนน = ประโยค · ไม่ถึง = นับเป็นหัวข้อเหมือนเดิม (ไม่แน่ใจไม่ตัด — เล่มที่วางภาคผนวกก่อนรายการอ้างอิงจริงยังส้ม)
# ตัวพิมพ์ใหญ่ล้วน ("APPENDIX A AND APPENDIX B") ไม่มีคำเล็กให้จับ จึงเป็นหัวข้อเสมอ
_APPENDIX_LABEL = re.compile(
    r'(?:(?i:APPENDIX|APPENDICES)|ภาคผนวก)\s*'
    r'(?:\(?(?:[A-Z]|[IVX]{1,4}|\d{1,2}|[ก-ฮ]|[๐-๙]{1,2})\)?(?![A-Za-zก-๙]))?\s*[.:\-–—]?\s*')
_APPENDIX_SENTENCE_STRONG = re.compile(
    r'(?:(?:presents?|shows?|contains?|provides?|lists|records|is|are|was|were|includes?|describes?|summari[sz]es?'
    r'|illustrates?|displays?|details|reports?|gives?|outlines?|explains?|consists?|has|have|demonstrates?|depicts?'
    r'|offers?|indicates?|documents|reproduces?|can|will|may|also|and|or|which|that|to|in|for|with|through)\b'
    r'(?!\s+of\b)'
    r'|[),;]'
    r'|(?:แสดง|ประกอบด้วย|ประกอบไปด้วย|ซึ่ง|และ|หรือ|นี้|จะ|เป็น|คือ|ได้แก่))')
_APPENDIX_SENTENCE_WEAK = re.compile(
    r'(?:(?:The|This|These|Those|It|Here|In|As|All|Each|We)\s+[a-z]'
    r'|(?:นำเสนอ|ระบุ|อธิบาย|รวบรวม|สรุป|มี|ได้|ให้|ใช้))')


def _appendix_sentence_words(line):
    """คะแนนจากคำที่ตามป้ายภาคผนวก: 2 = ชัดว่าเป็นประโยค · 1 = อาจเป็น · 0 = หน้าตาเป็นหัวข้อ (อัปเดต 2.11.1)"""
    text = soft(line)
    label = _APPENDIX_LABEL.match(text)
    if not label:
        return 0
    rest = text[label.end():]
    if ")" in label.group(0) and "(" not in label.group(0):       # "Appendix C), which" — วงเล็บปิดของประโยค
        return 2
    if _APPENDIX_SENTENCE_STRONG.match(rest):
        return 2
    return 1 if _APPENDIX_SENTENCE_WEAK.match(rest) else 0


def _appendix_line_continues(line, next_line):
    """บรรทัดนี้ต่อเป็นประโยคเดียวกับบรรทัดถัดไป — บรรทัดถัดไปขึ้นต้นตัวพิมพ์เล็ก หรือบรรทัดยาวแบบเนื้อหา
    (อังกฤษ 70 ตัว ไทย 40 ตัว ไม่จบด้วย ":") — หัวข้อสั้นกว่านี้ (อัปเดต 2.11.1)"""
    text = soft(line)
    if re.match(r'[a-z]', soft(next_line or "")):
        return True
    if text.endswith(":"):
        return False
    return len(text) >= (40 if re.search(r'[ก-๙]', text) else 70)


def appendix_sentence_lines(pages):
    """{(ดัชนีหน้า, บรรทัด)} ของบรรทัดต้นหน้า (4 บรรทัดแรก) ที่ขึ้นต้นด้วยป้ายภาคผนวกแต่เป็นประโยคในย่อหน้า (อัปเดต 2.11.1)

    ส่งให้ is_appendix_heading(line, page, sentences) · เกณฑ์อยู่ที่ความเห็นเหนือ _APPENDIX_LABEL
    หัวข้อภาคผนวกแรกหลังหน้ารายการอ้างอิงเป็นหัวข้อเสมอ (หัวหน้าทีมสั่ง 1 ม.ค. 2570): บรรทัดที่อยู่หลังหน้ารายการอ้างอิง และยังไม่มี
    หัวข้อภาคผนวกอื่นตั้งแต่หลังหน้านั้นถึงหน้าของบรรทัดนี้ (รวมหน้านี้) ไม่ถูกตัด — หัวข้อจริงชื่อยาว/สองบรรทัด
    ("ภาคผนวก ก แสดงผลการวิเคราะห์…" "ภาคผนวกและเอกสารประกอบ…" "Appendix A for the pilot study interview" + บรรทัดต่อ)
    ได้คะแนนครบ ถ้าตัดทิ้งเล่มจะไม่เหลือภาคผนวก แล้วแดงผิด "สารบัญระบุภาคผนวก แต่ไม่พบ" ซึ่งหนักกว่าส้มผิดเดิม ·
    ประโยคก่อนหน้ารายการอ้างอิง และประโยคในภาคผนวกที่เริ่มไปแล้ว ยังตัดได้ · หาหน้ารายการอ้างอิงไม่พบ = ใช้คะแนนอย่างเดียว
    """
    tops = [top_lines(text or "", 5) for text in pages]
    # หัวข้อรายการอ้างอิง = _is_reference_heading_line (เกณฑ์เดียวกับลูปส่วนท้ายใน run_check)
    ref_pages = [i for i, lines in enumerate(tops) if any(_is_reference_heading_line(l) for l in lines[:3])]
    entries, headings = [], set()          # (หน้า, ลำดับบรรทัด, บรรทัด, คะแนนคำ, บรรทัดถัดไป) · ตำแหน่งของบรรทัดที่เป็นหัวข้อ
    for i, lines in enumerate(tops):
        for k, line in enumerate(lines[:4]):
            if not is_appendix_heading(line):
                continue
            words = _appendix_sentence_words(line)
            entries.append((i, k, line, words, lines[k + 1] if k + 1 < len(lines) else ""))
            if not words:
                headings.add((i, k))
    heading_pages = sorted({i for i, _k in headings})
    out = set()
    for i, k, line, words, next_line in entries:
        if not words:
            continue
        ref = max((r for r in ref_pages if r < i), default=None)
        if ref is not None and not any(ref < j <= i and (j, kk) != (i, k) for j, kk in headings):
            headings.add((i, k))           # หัวข้อภาคผนวกแรกหลังรายการอ้างอิง
            continue
        before_refs = any(i < r and any(j > r for j in heading_pages) for r in ref_pages)
        if words + _appendix_line_continues(line, next_line) + before_refs >= 3:
            out.add((i, line))
        else:
            headings.add((i, k))
    return out


_PAGE_LABEL_LINE = re.compile(r'(?:\d{1,3}|[ivxlcdm]{1,7}|[ก-ฮ])', re.I)


def appendix_header_headings(pages, chapters, first_idx, bands=None):
    """ชื่อภาคผนวกที่หน้านั้นอยู่ ที่ยอมให้อยู่ในแถบหัวกระดาษได้ (อัปเดต 2.2 ข้อ 5 เจ้าของ "ไม่ผิด ไม่ต้องแจ้ง")

    คืน dict ดัชนีหน้า -> set ของ norm ข้อความ · เล่มจริงพิมพ์ "APPENDIX A" ซ้ำในแถบหัวกระดาษทุกหน้าของภาคผนวก ก
    แล้วถูกแจ้งส้ม PAGE.HEADER · เฉพาะภาคผนวก (หัวหน้าทีมแก้ 20 ธ.ค. 2569): ชื่อบท / REFERENCES / BIOGRAPHY ในแถบหัวกระดาษ
    คือ running head ที่กฎนี้จับ ยังแจ้งเหมือนเดิม — ส่วนเหล่านั้นใช้แค่บอกว่าภาคผนวกจบที่ไหน (ยอม = ว่าง)
    ส่วนท้ายเริ่มหลังหน้าแรกของบทสุดท้าย (chapters = body_ch) · หัวข้อหนึ่งเริ่มส่วนได้ครั้งเดียว ที่หน้าแรกที่พิมพ์ใต้แถบ
    หัวกระดาษ (bands = ข้อความในแถบต่อหน้า) — พิมพ์ในแถบอย่างเดียวทั้งเล่ม (เล่มจริง) ใช้หน้าแรกที่พบ ชื่อภาคผนวกอื่น
    (ก่อนหน้าหรือถัดไป) จึงยังถูกแจ้ง · ที่ยอม = "APPENDIX A" / "ภาคผนวก ก" ชื่อภาคผนวก (บรรทัดถัดไป) หรือทั้งสองต่อกัน
    """
    bands = bands or {}
    last_chapter = max((c[2] for c in chapters), default=first_idx)
    starts = [(last_chapter, set())]      # (ดัชนีหน้า, set ที่ยอม)
    found = {}                  # หัวข้อ -> (หน้าแรกใต้แถบ, หน้าแรกในแถบ, ที่ยอม)
    sentences = appendix_sentence_lines(pages)       # อัปเดต 2.11.1
    for i in range(last_chapter + 1, len(pages)):
        lines = [line for line in top_lines(pages[i], 4) if not _PAGE_LABEL_LINE.fullmatch(line)]
        for k, line in enumerate(lines[:3]):
            key = norm(line)
            appendix = is_appendix_heading(line, i, sentences)
            if not key or not (appendix or key in N_REF or is_biography_heading(line, pages[i])):
                continue
            in_band = key in norm(bands.get(i, ""))
            below, band, allowed = found.get(key, (None, None, None))
            if allowed is None or (below is None and not in_band):
                allowed = set()
                if appendix:
                    allowed = {key}
                    if k + 1 < len(lines):
                        allowed |= {norm(lines[k + 1]), key + norm(lines[k + 1])}
            if in_band:
                band = i if band is None else band
            else:
                below = i if below is None else below
            found[key] = (below, band, allowed)
    starts += [(below if below is not None else band, allowed) for below, band, allowed in found.values()]
    # ตัวอ่านหัวกระดาษตัดเลขอารบิกทุกตัวในแถบทิ้ง (นับเป็นเลขหน้า) "APPENDIX 2" จึงเหลือ "APPENDIX"
    starts = [(idx, allowed | {re.sub(r'[0-9]', '', a) for a in allowed} - {""}) for idx, allowed in starts]
    starts.sort(key=lambda s: s[0])
    out, current, s = {}, set(), 0
    for i in range(first_idx, len(pages)):
        while s < len(starts) and starts[s][0] <= i:
            current = starts[s][1]
            s += 1
        out[i] = current
    return out

# ขั้นตอนที่นักศึกษาต้องทำ ถ้าอยากคงโครงบทที่ไม่เป็นไปตามประกาศไว้ (เจ้าหน้าที่กำหนด
# ถ้อยคำเอง ก.ย. 2569) — ไม่ใช่ "วิธีแก้เล่ม" แต่เป็นเรื่องที่ต้องไปยื่นขออนุมัติต่างหาก
# จึงเขียนเป็น notice ต่อท้ายข้อ ไม่ใช่ fix (ซึ่งเป็นคำแนะนำสั้น ๆ บนการ์ด)
# ข้อที่ทำให้ย่อหน้าขอคงโครงบทขึ้นในข้อความสรุป (จำนวนบท + ชื่อบทเทียบประกาศ ใช้รหัสเดียวกัน)
CHAPTER_NOTICE_RULES = ("BODY.OPTION1", "BODY.OPTION2")

CHAPTER_COUNT_NOTICE = "\n".join([
    "หากประสงค์จะคงเนื้อหาที่ไม่เป็นไปตามประกาศ กรุณาติดต่อเจ้าหน้าที่หลักสูตร "
    "และกรอกแบบฟอร์มตามลิงก์ด้านล่าง แล้วส่งผ่านระบบ e-document "
    "มาเพื่อประกอบการพิจารณาโดยด่วน",
    "https://drive.google.com/drive/folders/1oa3oB6WfJlElB8s5QyEWsp9d2H_m7jqy",
    "ทั้งนี้ให้ชี้แจงเหตุผลและความจำเป็น พร้อมระบุชื่อบทและจำนวนบทที่ประสงค์จะคงไว้ในเอกสารด้วย",
])


def chapter_count_found(found, low, high):
    """บรรทัด "พบกี่บท" ที่บอกด้วยว่าต่างจากประกาศกี่บท

    ของเดิมเขียนแค่ "พบ 5 บท" แล้วให้ไปอ่านบรรทัดถัดไปเอง เจ้าหน้าที่สั่ง (ก.ย. 2569)
    ให้บอกให้ชัดว่า "มันผิดยังไง" — ขาดไปกี่บท หรือเกินมากี่บท
    """
    if found < low:
        return f"พบ {found} บท น้อยกว่าที่ประกาศกำหนด {low - found} บท"
    if found > high:
        return f"พบ {found} บท มากกว่าที่ประกาศกำหนด {found - high} บท"
    return f"พบ {found} บท"


def chapters_missing_number_line(body_ch, toc_ch, pages, printed):
    """บทที่เว้นเลขไปในเนื้อหา แต่หน้าตามสารบัญขึ้นต้นด้วยชื่อบทนั้น = มีบท แค่ไม่มีบรรทัด "บทที่ N" → [(เลขบท, ชื่อบท, ดัชนีหน้า, คำนำ)]

    ดูเฉพาะเลขที่อยู่ "ระหว่าง" เลขบทที่พบ (1, 2, 4 → 3) และสารบัญบอกเลขหน้าไว้ · บรรทัดบนสุดของหน้า (ไม่นับเลขหน้าและหัวกระดาษ)
    ต้องตรงชื่อบทในสารบัญ (หรือต่อกับบรรทัดถัดไปแล้วตรง) ไม่งั้นถือว่าบทนั้นขาดจริง
    """
    numbers = [c[0] for c in body_ch]
    if not numbers:
        return []
    found = []
    for chap_no, title_n, page_no, raw, _src, _next in toc_ch:
        if chap_no in numbers or page_no is None or not (min(numbers) < chap_no < max(numbers)):
            continue
        before = [c[2] for c in body_ch if c[0] < chap_no]
        after = [c[2] for c in body_ch if c[0] > chap_no]
        idx = next((i for i, label in sorted(printed.items()) if label == page_no
                    and (not before or i > max(before)) and (not after or i < min(after))), None)
        if idx is None or idx >= len(pages):
            continue
        lines = [line for line in top_lines(pages[idx], 5)
                 if line != str(page_no) and not _running_head_label(line) and _PAGE_LABEL_NOISE.sub('', line)]
        if not lines:
            continue
        joined = lines[0] + (lines[1] if len(lines) > 1 else "")
        if title_n and (norm(lines[0]) == title_n or norm(joined) == title_n):
            title = lines[0] if norm(lines[0]) == title_n else f"{lines[0]} {lines[1]}"
            word = "CHAPTER" if norm(raw).startswith("CHAPTER") else "บทที่"
            found.append((chap_no, title, idx, word))
    return found


def chapter_count_expected(found, canon, thai_book, numbers=None):
    """บอกว่าบทที่ยังไม่มีคือบทไหน (ชื่อตามประกาศ) ไม่ใช่บอกแค่จำนวนที่ต้องมี

    บทที่ขาดคือบทท้าย ๆ เสมอ เพราะการเทียบชื่อบทยึด "ลำดับที่" เป็นหลัก (บทที่ 1 ของ
    เล่มเทียบกับบทที่ 1 ของประกาศ) เล่มที่มี 5 บทจึงขาดบทที่ 6 ไม่ใช่ขาดบทกลาง ๆ
    ชื่อบทใส่ในเครื่องหมายคำพูด เพราะเป็นถ้อยคำตามประกาศ ฉบับอังกฤษต้องคงไว้ทั้งก้อน
    และต้อง **ไม่ลงท้ายประโยคด้วยชื่อในเครื่องหมายคำพูด** — ข้อความสรุปดึงค่าท้ายประโยค
    ไปเขียนว่า 'ต้องแก้เป็น "..."' ซึ่งจะกลายเป็นสั่งให้เปลี่ยนชื่อบท ทั้งที่ปัญหาคือ
    "บทนั้นยังไม่มีในเล่ม" คนละเรื่องกัน จึงเอาประโยคจำนวนบทไว้ท้ายเสมอ
    """
    # ไม่ใส่ปีของประกาศในประโยคนี้ (เจ้าหน้าที่แก้ถ้อยคำมาเอง ก.ย. 2569) — ข้อความ
    # ที่ส่งนักศึกษาอ้าง "ประกาศ" ลอย ๆ พอ เลขปีเป็นเรื่องของเจ้าหน้าที่กับแหล่งอ้างอิง
    tail = f"ตามประกาศ รูปแบบดั้งเดิมกำหนดให้มีครบ {len(canon)} บท"
    missing = list(range(found + 1, len(canon) + 1))
    # เลขบทในเนื้อหาเว้นเลขไป = บทที่ขาดคือเลขนั้น ไม่ใช่บทท้าย (เล่มจริง 10 พ.ย. 2569 เลขบท 1, 2, 4, 5, 6 แต่ระบบบอกว่ายังไม่มีบทที่ 6)
    if numbers and len(set(numbers)) == len(numbers) and all(1 <= n <= len(canon) for n in numbers):
        gaps = [n for n in range(1, len(canon) + 1) if n not in numbers]
        if gaps and gaps != missing:
            missing = gaps
    if not missing:
        return tail
    if len(missing) == 1:
        title = canon[missing[0] - 1][0 if thai_book else 1]
        return f'เล่มนี้ยังไม่มีบทที่ {missing[0]} คือ "{title}" {tail}'
    if missing == list(range(missing[0], missing[-1] + 1)):
        return f"เล่มนี้ยังไม่มีบทที่ {missing[0]}-{missing[-1]} {tail}"
    return f"เล่มนี้ยังไม่มีบทที่ {_join_and([str(n) for n in missing])} {tail}"


CANONICAL_OPT1 = CANONICAL_OPTION_1
CANONICAL_OPT2 = CANONICAL_OPTION_2


def compare_canonical_title(actual_title, canonical_pair):
    """เทียบชื่อบทกับชื่อมาตรฐานทั้ง 2 ภาษา แล้วรายงานด้วยภาษาที่ใกล้ที่สุด

    ชื่อบทมาตรฐานเป็นคู่ (ไทย, อังกฤษ) — เล่มไทยต้องเทียบชื่อไทย เล่มอังกฤษ
    เทียบชื่ออังกฤษ การเทียบข้างเดียวทำให้เล่มไทยถูกฟ้องว่า "ควรเป็น INTRODUCTION"
    """
    return max(
        ((compare_values(actual_title, candidate, 'toc_heading'), candidate)
         for candidate in canonical_pair),
        key=lambda pair: (pair[0]['status'] == 'exact', pair[0]['score']),
    )


def canonical_title_wrapped(title, next_line, candidates):
    """ชื่อบทถูกตัดขึ้นบรรทัดใหม่จริงไหม — บรรทัดถัดไปต่อให้ครบชื่อในประกาศพอดีหรือเปล่า

    หัวบทยาวถูกตัดขึ้นบรรทัดใหม่ได้จริง จึงต้องผ่อนให้ แต่ต้องผ่อนโดยดูของจริงว่า
    "บรรทัดถัดไปต่อให้ครบไหม" ไม่ใช่ยอมรับทุกชื่อที่เป็นต้นของชื่อในประกาศ

    ของเดิมยอมรับทุก prefix เล่มที่พิมพ์บทที่ 6 ว่า "CONCLUSION" เฉย ๆ จึงหลุด
    (ประกาศให้เป็น "CONCLUSION AND RECOMMENDATIONS") ทั้งที่บรรทัดถัดไปคือ
    "6.1 Conclusions" ซึ่งเป็นหัวข้อย่อย ไม่ใช่ส่วนที่เหลือของชื่อบท
    วัดกับเล่มจริง 11 เล่ม ข้อผ่อนผันแบบเดิมทำงานครั้งเดียว คือครั้งที่ปล่อยเล่มผิดให้ผ่าน
    """
    base = norm(title)
    joined = norm(f"{title} {_strip_toc_page_number(next_line)}")
    if not base or joined == base:
        return False
    return any(norm(candidate) == joined for candidate in candidates)


def canonical_title_status(actual_title, chapter_no, option):
    """จัดชั้นชื่อบทเทียบประกาศ: exact | variant (ตามคู่มือ = ส้ม) | wrong (= แดง)"""
    canon = CANONICAL_OPT1 if option == 1 else CANONICAL_OPT2
    compared, expected = compare_canonical_title(actual_title, canon[chapter_no - 1])
    if compared['status'] == 'exact':
        return 'exact', compared, expected
    for variant in CANONICAL_ACCEPTED_VARIANTS.get((option, chapter_no), ()):
        if same_spelling(actual_title, variant):
            return 'variant', compared, expected
    return 'wrong', compared, expected


def chapter_title_verdict(title, chapter_no, option, next_line=""):
    """สถานะของชื่อบทหนึ่งฝั่ง (สารบัญหรือเนื้อหา) เทียบประกาศ — None ถ้าใช้ได้ ไม่งั้น (kind, compared, expected)

    ชื่อที่เป็นแค่ต้นของชื่อในประกาศ ยอมรับได้ต่อเมื่อบรรทัดถัดไปต่อให้ครบจริง (ดู canonical_title_wrapped)
    และชื่อที่ต่อครบแล้วยังต้องสะกดตรงทุกตัวรวมวรรณยุกต์/สระ/ำ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) — ถ้าไม่ตรง
    ตัดสินจากชื่อที่ต่อครบ ข้อความจึงชี้จุดที่สะกดผิดได้ถูกที่ ไม่ใช่ยกมาแค่บรรทัดแรก
    """
    canon = CANONICAL_OPT1 if option == 1 else CANONICAL_OPT2
    kind, compared, expected = canonical_title_status(title, chapter_no, option)
    if kind == 'exact':
        return None
    if canonical_title_wrapped(title, next_line, canon[chapter_no - 1]):
        whole = join_wrapped_title(title, _strip_toc_page_number(next_line))
        if any(same_spelling(whole, candidate) for candidate in canon[chapter_no - 1]):
            return None
        return canonical_title_status(whole, chapter_no, option)
    return kind, compared, expected


# ชื่อบทที่ต่างจากประกาศแค่ "S" ท้ายคำ = ส้ม (รอยืนยัน) ถ้อยคำเดิมของข้อแดง (อัปเดต 1.25 เจ้าของ 3 ธ.ค. 2569
# "PUBLICATIONS หรือ PUBLICATION เอาเป็นสีส้มละกัน") — เฉพาะบทที่ระบุ ตรงตัวทั้งชื่อ ไม่ใช่ความใกล้เคียง · ชื่อบทอื่นคงเดิม
CHAPTER_TITLE_ORANGE_SPELLINGS = {(2, 2): ("PUBLICATIONS",)}


def chapter_title_orange_spelling(title, chapter_no, option):
    """ชื่อบทนี้เป็นแบบที่เจ้าของให้แจ้งส้มแทนแดงไหม (CHAPTER_TITLE_ORANGE_SPELLINGS) — ตรงตัวหลัง norm"""
    return norm(title or "") in {norm(s) for s in CHAPTER_TITLE_ORANGE_SPELLINGS.get((option, chapter_no), ())}


# ระดับความตรงกับประกาศ — ตรงเป๊ะ > ตัวสะกดที่คู่มือยอมรับ > ไม่ตรงเลย
_TITLE_RANK = {'exact': 2, 'variant': 1, 'wrong': 0}


def _toc_titles_differ_by_a_typo(toc_title, body_title):
    """ชื่อบทในสารบัญกับในเนื้อหาต่างกันแค่ระดับพิมพ์ผิด (อัปเดต 1.25.5) — เกณฑ์เดียวกับหัวข้อสารบัญ (toc_heading 0.90)

    ต่างแค่ตัวพิมพ์ใหญ่-เล็ก หรือแค่วรรณยุกต์/สระ (compare_values ให้ typo เสมอ) นับด้วย · ชื่อคนละชื่อ = ไม่ใช่
    """
    return compare_values(toc_title, body_title, "toc_heading")['status'] in ('typo', 'case')


def _correctly_spelled_side(body_title, toc_title, chapter_no, option):
    """ฝั่งไหนสะกดชื่อบทถูกตามประกาศ — คืน 'body' | 'toc' | None ถ้าบอกไม่ได้

    ใช้ตอนสารบัญกับเนื้อหาไม่ตรงกัน เพื่อไม่ให้ระบบสั่งแก้ฝั่งที่ถูกอยู่แล้ว
    เล่มจริงพิมพ์สารบัญว่า "LITURATURE REVIEW" ส่วนเนื้อหาว่า "LITERATURE REVIEW"
    ของเดิมยึดสารบัญเป็นหลักเสมอ จึงบอกให้แก้เนื้อหาเป็นคำที่สะกดผิด

    ใช้กับบทที่ประกาศไม่บังคับชื่อในโหมด strict — ถ้าฝั่งหนึ่งตรงประกาศมากกว่า อีกฝั่งคือฝั่งที่ผิด
    (โหมดยกเว้นบทใช้เฉพาะเมื่อสองฝั่งต่างกันแค่พิมพ์ผิด _toc_titles_differ_by_a_typo · อัปเดต 1.25.5 เจ้าของ 4 ธ.ค. 2569)

    เทียบกันด้วย "ระดับความตรงกับประกาศ" ไม่ใช่แค่ผ่าน/ไม่ผ่าน จึงตัดสินได้ด้วยว่า
    ฝั่งที่ตรงประกาศเป๊ะ ชนะฝั่งที่เป็นเพียงตัวสะกดที่คู่มือยอมรับ
    ถ้าทั้งสองฝั่งอยู่ระดับเดียวกัน = ประกาศชี้ขาดไม่ได้ จึงไม่ชี้ว่าฝั่งไหนผิด
    """
    try:
        body_rank = _TITLE_RANK[canonical_title_status(body_title, chapter_no, option)[0]]
        toc_rank = _TITLE_RANK[canonical_title_status(toc_title, chapter_no, option)[0]]
    except (IndexError, KeyError):
        return None
    if body_rank == toc_rank:
        return None
    return 'body' if body_rank > toc_rank else 'toc'


def _roman_to_int(text):
    """แปลงเลขโรมัน (I–XLIX) เป็นจำนวนเต็ม คืน None ถ้าไม่ใช่/เกินช่วงเลขบท

    บางเล่มใช้เลขโรมันในหัวบท/สารบัญ (CHAPTER II) แทนเลขอารบิก (CHAPTER 2)
    ทั้งสองแบบถูกต้องตามรูปแบบของบัณฑิตวิทยาลัย
    """
    values = {'I': 1, 'V': 5, 'X': 10, 'L': 50}
    s = text.translate(_ROMAN_NUMERAL_SYMBOLS).upper()
    if not s or any(ch not in values for ch in s):
        return None
    total, prev = 0, 0
    for ch in reversed(s):
        v = values[ch]
        total += -v if v < prev else v
        prev = v
    return total if 1 <= total <= 49 else None


# หัวบทที่เขียนเลขเป็นอารบิกล้วน — norm() ตัดช่องว่างกับจุดทิ้งไปแล้ว
# เลขไทย (๑-๙) รอดจาก norm() เพราะอยู่ในช่วง ก-๙ จึงต้องระบุ 0-9 ให้ชัด
_ARABIC_CHAPTER_HEAD = re.compile(r'(?:CHAPTER|บทท)[0-9]{1,2}')


def chapter_number_is_arabic(line):
    """หัวบทบรรทัดนี้ใช้เลขอารบิกไหม — "CHAPTER II" กับ "บทที่ ๒" คืน False

    เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าหัวบทต้องใช้เลขอารบิกเสมอ **ทั้งเล่มไทยและเล่มอังกฤษ**
    เล่มไทยก็ใช้เลขอารบิก ไม่ใช่เลขไทย

    ระบบรู้จักเลขโรมันกับเลขไทยไว้เพื่อ "หาบทให้เจอ" อยู่แล้ว (ดู _chapter_match)
    แต่เดิมรู้จักแล้วเงียบ ไม่เคยฟ้อง — เล่มจริงเล่มหนึ่งพิมพ์
    CHAPTER I, II, III, IV, 5, VI คือปนกันเองด้วยซ้ำ แล้วรายงานไม่มีข้อนี้เลย
    (กติกาเดียวกับ N_TOC_WRONG: รู้จักไว้ให้การตรวจเดินต่อได้ แล้วค่อยฟ้องแยก)
    """
    return bool(_ARABIC_CHAPTER_HEAD.fullmatch(norm(line)))


def _chapter_match(line):
    """Return chapter number if the (normalized) line is 'CHAPTER n' / 'บทที่ n'.

    รองรับทั้งเลขอารบิก (CHAPTER 2) และเลขโรมัน (CHAPTER II)
    """
    nl = norm(line)
    m = re.fullmatch(r'(CHAPTER|บทท)([IVXL]+|\d{1,2})', nl)
    if not m:
        return None
    num = m.group(2)
    return int(num) if num.isdigit() else _roman_to_int(num)


# บรรทัด "บทที่ N" ที่เริ่มเลยกึ่งกลางพื้นที่พิมพ์ไปทางขวาเกินครึ่งนิ้ว = เซลล์ตาราง ไม่ใช่หัวบท (อัปเดต 1.12.3)
_HEADING_RIGHT_SLACK = 36


def chapter_line_in_sentence(line, previous=""):
    """บรรทัด "Chapter N" / "บทที่ N" ที่เป็นท้ายประโยคในย่อหน้า ไม่ใช่หัวบท (อัปเดต 2.2.1 เจ้าของอนุมัติ)

    เล่มจริงหน้า 91 พิมพ์ "...discussed in Section 3.4.2.3 of" แล้วตัดบรรทัดเป็น "Chapter 3." — ถูกอ่านเป็นหัวบทที่ 3
    แทนบทที่ 3 จริง (หน้า 30) แล้วได้ 4 ข้อผิดตามมา · ตัดสินจากรูปแบบบรรทัด ไม่ใช่ตำแหน่งในหน้า (หัวบทจริงที่ไม่ขึ้นหน้าใหม่
    ยังเป็นหัวบท ข้อ BODY.CHAPTER_NEW_PAGE ยังแจ้ง):
    - บรรทัดจบด้วยวรรคตอนของประโยค (. , ; ! ?) — หัวบทไม่มี
    - บรรทัดก่อนหน้าเป็นประโยคภาษาอังกฤษที่ยังไม่จบ (คำสุดท้ายขึ้นต้นตัวพิมพ์เล็ก เช่น "of" "in" หรือจบด้วยจุลภาค/ขีด —
      คำขึ้นต้นตัวใหญ่อย่างหัวตาราง "Detail" ไม่นับ) และยาวแบบบรรทัดเนื้อหา (อย่างน้อย
      4 คำ 25 ตัวอักษร — เล่มจริงมีเศษข้อความ 2 ตัวอักษรเหนือหัวบทที่ 1 จริง) — previous = บรรทัดเนื้อหาก่อนหน้า ไม่ใช่เลขหน้า
      ("" = บรรทัดแรกของหน้า) · ภาษาไทยไม่มีจุดจบประโยค จึงไม่ใช้ข้อนี้
    """
    if re.search(r'[.,;!?]$', soft(line)):
        return True
    previous = soft(previous)
    return bool(len(previous) >= 25 and len(previous.split()) >= 4
                and re.search(r'(?:(?:^|\s)[a-z]+|[,\-–])$', previous))


def pick_chapter_headings(body_ch, toc_by_ch):
    """บทละหนึ่งตัวจาก body_ch (เรียงตามหน้า) — เลขบทซ้ำใช้ตัวที่ชื่อบทตรงชื่อในสารบัญ ไม่มีก็ตัวแรก (อัปเดต 2.2.1)

    toc_by_ch = {เลขบท: (ชื่อบทในสารบัญ, ...)} · ชื่อบทหลายบรรทัดในเนื้อหาเทียบแค่ต้นชื่อ (บรรทัดแรก)
    """
    chosen = {}
    for entry in body_ch:
        cn, title = entry[0], norm(entry[1])
        toc_title = norm((toc_by_ch.get(cn) or ("",))[0])
        if cn not in chosen:
            chosen[cn] = entry
        elif toc_title and title and toc_title.startswith(title) and not toc_title.startswith(norm(chosen[cn][1])):
            chosen[cn] = entry
    return [chosen[cn] for cn in sorted(chosen, key=lambda n: chosen[n][2])]


def _previous_content_line(lines, j):
    """บรรทัดก่อนบรรทัดที่ j ที่ไม่ใช่เลขหน้า ("" ถ้าไม่มี)"""
    for k in range(j - 1, -1, -1):
        if not _PAGE_LABEL_LINE.fullmatch(soft(lines[k])):
            return lines[k]
    return ""


def _word_rows(words):
    """คำบนหน้าจัดเป็นแถวตามแนวบรรทัด (ขอบบนห่างกันไม่เกิน 3 จุด) เรียงซ้ายไปขวา"""
    rows = []
    for word in sorted(words, key=lambda w: (round(float(w["top"])), float(w["x0"]))):
        if rows and abs(float(rows[-1][0]["top"]) - float(word["top"])) <= 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: float(w["x0"])) for row in rows]


def chapter_lines_far_right(words):
    """เลขบทที่บรรทัด "บทที่ N / CHAPTER N" บนหน้านี้ทุกบรรทัดเริ่มเลยกึ่งกลางพื้นที่พิมพ์ไปทางขวาเกินครึ่งนิ้ว

    เจ้าของ 25 พ.ย. 2569 *"เล่มนี้มี 5 บท เท่านั้นนะ เช็คอีกที"* — ตารางที่ขึ้นหัวตารางซ้ำบนหน้าต่อมีหัวคอลัมน์
    "องค์ประกอบที่ต้องดำเนินการใน" / "บทที่ 5" บรรทัดเซลล์ "บทที่ 5" (x0 = 370 กึ่งกลางพื้นที่พิมพ์ 298) ติดอยู่ในบรรทัดต้น ๆ
    ของหน้า ระบบจับเป็นหัวบท 5 จึงแดง "สารบัญมี 5 บท เนื้อหามี 6 บท" และ "ชื่อบทไม่ตรงกัน" ยกแถวข้อมูลตารางเป็นชื่อบท
    หัวบทจริงอยู่กึ่งกลาง (เริ่มก่อนกึ่งกลางเสมอ) หรือชิดซ้าย — เล่มจริงทั้งชุดหัวบทเริ่มเลยกึ่งกลางมากสุด 8 จุด
    """
    if not words:
        return set()
    left = min(float(w["x0"]) for w in words)
    right = max(float(w["x1"]) for w in words)
    middle = (left + right) / 2
    starts = {}
    for row in _word_rows(words):
        number = _chapter_match(" ".join(w["text"] for w in row))
        if number is not None:
            starts.setdefault(number, []).append(float(row[0]["x0"]))
    return {number for number, xs in starts.items()
            if all(x > middle + _HEADING_RIGHT_SLACK for x in xs)}


# หัวบทบรรทัดเดียว "บทที่ 1 บทนำ" / "CHAPTER 1 INTRODUCTION" (อัปเดต 1.15) — ข้อความหลังเลขบทเป็นชื่อบท
_ONE_LINE_CHAPTER = re.compile(r'^\s*(?:CHAPTER|บทท[ั-๎\s]*)\s*(\d{1,2}|[IVXL\u2160-\u217F]+)(?=[\s.:])[\s.:]+(\S.*)$', re.I)
# หัวบทจริงอยู่กึ่งกลาง: ศูนย์กลางบรรทัดห่างกึ่งกลางพื้นที่พิมพ์ไม่เกินครึ่งนิ้ว
_HEADING_CENTER_SLACK = 36


def one_line_chapter(line):
    """("บทที่ 1 บทนำ") → (1, "บทนำ", "บทที่ 1") · ไม่ใช่หัวบทบรรทัดเดียว = None

    ชื่อบทต้องมีตัวอักษร และไม่ขึ้นต้นด้วยตัวเลข (บรรทัด "บทที่ 1" เปล่า ๆ และ "บทที่ 1 1.1 ..." ไม่ใช่) · "(ต่อ)" = บทเดิม ไม่ใช่
    """
    match = _ONE_LINE_CHAPTER.match(soft(line))
    if not match:
        return None
    token, title = match.group(1), match.group(2).strip()
    number = int(token) if token.isdigit() else _roman_to_int(token.upper())
    if (number is None or re.match(r'\d', title) or not re.search(r'[A-Za-zก-๙]', title)
            or is_continuation_heading(line)):
        return None
    return number, title, soft(match.group(0)[:match.end(1)])


def styled_one_line_chapters(words, chars, left_aligned=None):
    """บรรทัด "บทที่ N <ชื่อบท>" บนหน้านี้ที่หน้าตาเป็นหัวบท: กึ่งกลางพื้นที่พิมพ์ และตัวหนาหรือใหญ่กว่าเนื้อหา (อัปเดต 1.15)

    คืน {เลขบท: {ข้อความบรรทัดนั้นหลัง norm()}} — ตอนสแกนหัวบทรับเฉพาะบรรทัดที่ข้อความตรงกัน ไม่ใช่ทุกบรรทัดที่เลขบทตรง
    (หน้าเดียวกันอาจมีประโยคเนื้อหา "บทที่ 2 จะ..." อยู่ก่อนหัวบทที่ 2 จริงที่ขึ้นกลางหน้า)

    เจ้าของ 26 พ.ย. 2569 *"เล่มที่ระบบแจ้งว่า ชื่อบท ในเนื้อหา = 0 เป็นเพราะชื่ออยู่ไม่ได้อยู่ 2 บรรทัดใช่ไหม ควรทำให้อ่านได้ด้วยไหม"*
    — เล่มจริง (IS ไทย 84 แผ่น) หัวบททุกบทเป็น "บทที่ 1 บทนำ" บรรทัดเดียว TH Sarabun New ตัวหนา 18 จุด กึ่งกลาง เนื้อหา 16 จุด
    ต้องไม่จับประโยคในเนื้อหาที่ขึ้นต้นด้วย "บทที่ N" (เล่มจริงอีกเล่ม "บทที่ 4 จึงรวมสาเหตุรากลำดับที่ 1 และ 2 ...") — ประโยคแบบนั้น
    ชิดซ้ายและขนาดเท่าเนื้อหา · บรรทัดสารบัญชิดซ้ายมีเลขหน้าต่อท้าย จึงไม่ผ่านเกณฑ์กึ่งกลาง

    อัปเดต 1.19.1 (เจ้าของ 1 ธ.ค. 2569): รับหัวบทบรรทัดเดียวที่ "ชิดซ้าย" ด้วย — เล่มจริง (IS ไทย 79 แผ่น) หัวบททุกบทเป็น
    "บทที่ N <ชื่อบท>" ตัวหนาขนาดเท่าเนื้อหา เริ่มที่ขอบซ้ายพื้นที่พิมพ์ เดิมได้ "สารบัญมี 5 บท เนื้อหามี 0 บท" · ชิดซ้ายต้องเป็น
    บรรทัดสั้นที่จบในบรรทัด (ไม่ถึงขอบขวา) และตัวหนา/ใหญ่กว่าเนื้อหา — ย่อหน้าธรรมดาที่ขึ้นต้น "บทที่ 2 ทบทวน..." (ไม่หนา ยาวตัดบรรทัด)
    ไม่นับ · left_aligned (ถ้าให้มา) ได้เลขบทที่รับเพราะชิดซ้าย
    """
    return _styled_heading_rows(words, chars, lambda text: (one_line_chapter(text) or (None,))[0],
                                left_aligned=left_aligned)


def styled_number_lines(words, chars):
    """บรรทัด "บทที่ N" / "CHAPTER N" (ทั้งบรรทัด — บรรทัดแรกของหัวบท 2 บรรทัด) ที่หน้าตาเป็นหัวบท (อัปเดต 1.17.1)

    เจ้าของ 27 พ.ย. 2569 "Yes, fix it" — ตัวหาหัวบท 2 บรรทัดเดิมดูแค่ 4 บรรทัดต้นหน้า (heading_scan_lines) หัวบทที่ขึ้นกลางหน้า
    ต่อจากเนื้อหาบทก่อนจึงหาไม่เจอ ได้แดง "สารบัญมี N บท เนื้อหามี N−1 บท" แทนแดงบทไม่ขึ้นหน้าใหม่ (1.17) · เกณฑ์เดียวกับ 1.15
    (กึ่งกลาง ±36 จุด ตัวหนาหรือใหญ่กว่าเนื้อหา) คืน {เลขบท: {ข้อความบรรทัดหลัง norm()}}
    """
    return _styled_heading_rows(words, chars, _chapter_match)


# หัวบทชิดซ้าย (อัปเดต 1.19.1): เริ่มห่างขอบซ้ายพื้นที่พิมพ์ไม่เกิน 2 จุด และจบก่อนขอบขวาอย่างน้อยครึ่งนิ้ว (ไม่ใช่บรรทัดย่อหน้าเต็ม)
_HEADING_LEFT_SLACK = 2
_HEADING_SHORT_GAP = 36


def _styled_heading_rows(words, chars, chapter_of, left_aligned=None):
    """แถวคำที่ chapter_of(ข้อความ) ให้เลขบท และอยู่กึ่งกลางพื้นที่พิมพ์ ตัวหนาหรือใหญ่กว่าขนาดที่พบมากที่สุดบนหน้า ≥ 1 จุด

    left_aligned เป็น set = รับแถวชิดซ้ายที่สั้นด้วย (หัวบทบรรทัดเดียว อัปเดต 1.19.1) แล้วเก็บเลขบทที่รับแบบนั้นไว้ในชุดนี้
    """
    if not words:
        return {}
    left = min(float(w["x0"]) for w in words)
    right = max(float(w["x1"]) for w in words)
    middle = (left + right) / 2
    sizes = [round(float(c.get("size") or 0), 1) for c in chars if str(c.get("text", "")).strip()]
    body_size = max(set(sizes), key=sizes.count) if sizes else 0
    found = {}
    rows = _word_rows(words)
    for at, row in enumerate(rows):
        text = " ".join(w["text"] for w in row)
        number = chapter_of(text)
        if number is None:
            continue
        x0, x1 = float(row[0]["x0"]), float(row[-1]["x1"])
        # บรรทัดเต็มความกว้าง (ขอบซ้ายถึงขอบขวา) ไม่ใช่หัวบทกึ่งกลาง แม้ศูนย์กลางตรงกลางหน้า — บรรทัดแรกของย่อหน้าตัวหนา (อัปเดต 1.19.1)
        full_width = x0 <= left + _HEADING_LEFT_SLACK and x1 >= right - _HEADING_SHORT_GAP
        centred = abs((x0 + x1) / 2 - middle) <= _HEADING_CENTER_SLACK and not full_width
        at_left = (left_aligned is not None and abs(x0 - left) <= _HEADING_LEFT_SLACK
                and x1 <= right - _HEADING_SHORT_GAP)
        if not centred and not at_left:
            continue
        top = min(float(w["top"]) for w in row) - 1
        bottom = max(float(w["bottom"]) for w in row) + 1
        own = [c for c in chars if str(c.get("text", "")).strip()
               and float(c["top"]) >= top and float(c["bottom"]) <= bottom
               and float(c["x0"]) >= x0 - 1 and float(c["x1"]) <= x1 + 1]
        if not own:
            continue
        bold = sum("bold" in str(c.get("fontname", "")).lower() for c in own) * 2 >= len(own)
        row_size = sorted(round(float(c.get("size") or 0), 1) for c in own)[len(own) // 2]
        # หัวบทชิดซ้ายที่ไม่หนาและขนาดเท่าเนื้อหา (อัปเดต 1.19.1 — เล่มจริงบทที่ 5 พิมพ์ตัวธรรมดา) รับเมื่อแถวถัดไปขึ้นต้นด้วย
        # หัวข้อย่อยของบทเดียวกัน "N.1" / "N.x" — ย่อหน้าที่ขึ้นต้น "บทที่ N ..." ไม่มีหัวข้อย่อยของบทนั้นตามมาทันที
        next_text = " ".join(w["text"] for w in rows[at + 1]) if at + 1 < len(rows) else ""
        sub_heading = not centred and re.match(rf'\s*{number}\.\d', next_text)
        if bold or (body_size and row_size >= body_size + 1) or sub_heading:
            found.setdefault(number, set()).update({norm(text), norm(fix_thai_pua(text))})
            if not centred:
                left_aligned.add(number)
    return found


def chapter_page_rows(words, height):
    """แถวข้อความของหน้า (ขอบบน, ข้อความ) เรียงบนลงล่าง + ขอบล่างของแถบหัวกระดาษ — ใช้ดูว่าหัวบทอยู่บนสุดของหน้าไหม (อัปเดต 1.17)

    ไม่นับคำที่ไม่ตั้งตรง (ลายน้ำแนวเฉียง/ข้อความหมุน) และข้อความสีขาว (มองไม่เห็น — เล่มจริงมีป้ายสีขาว 14 จุดซ่อนอยู่เหนือ
    "CHAPTER N" ทุกบท) · ตำแหน่งจริงจากพิกัด ไม่ใช่ลำดับบรรทัดของ extract_text · words ควรมี non_stroking_color
    """
    upright = [w for w in words or () if w.get("upright", True) and not _is_white_fill(w.get("non_stroking_color"))]
    rows = [(min(float(w["top"]) for w in row), fix_thai_pua(" ".join(w["text"] for w in row)))
            for row in _word_rows(upright)]
    return rows, header_band_bottom(upright, height)


def _chapter_head_row(rows, number, head_texts=()):
    """ดัชนีแถวหัวบทที่ N — มี head_texts (ข้อความหัวบทที่หน้าตาเป็นหัวบท หลัง norm) ใช้แถวที่ข้อความตรงก่อน (อัปเดต 1.19.1:
    ต้นหน้ามีย่อหน้า "บทที่ 2 ทบทวน..." ที่ไม่ใช่หัวบท เดิมจับแถวนั้นแล้วตัดสินว่าหัวบทอยู่บนสุดของหน้า) · None = หาไม่เจอ"""
    if head_texts:
        for k, (_top, text) in enumerate(rows):
            if norm(text) in head_texts:
                return k
    for k, (_top, text) in enumerate(rows):
        hit = one_line_chapter(text)
        if _chapter_match(text) == number or (hit and hit[0] == number):
            return k
    return None


def chapter_text_above(rows, header_bottom, number, head_texts=()):
    """ข้อความแถวแรกที่อยู่เหนือหัวบทที่ N บนหน้านี้ (ต่ำกว่าแถบหัวกระดาษ) — '' ถ้าไม่มี (อัปเดต 1.19.1)"""
    head = _chapter_head_row(rows, number, head_texts)
    if head is None:
        return ""
    return next((soft(t) for top, t in rows[:head]
                 if top >= header_bottom and len(re.findall(r'[A-Za-zก-๙]', t)) >= 2), "")


# ข้อความเหนือหัวบทที่ 1 ยกมาไม่เกินเท่านี้ (ตัดที่ช่องว่างแล้วต่อ "…")
_TEXT_ABOVE_MAX = 60


def _short_quote(text, limit=_TEXT_ABOVE_MAX):
    text = soft(text)
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[:cut if cut > limit // 2 else limit].rstrip() + "…"


def chapter_starts_mid_page(rows, header_bottom, number, head_texts=()):
    """หัวบทที่ N บนหน้านี้มีเนื้อหาอยู่เหนือ (ไม่ได้ขึ้นหน้าใหม่) ไหม (อัปเดต 1.17 เจ้าของ 26 พ.ย. 2569 เลือก "ก" = แดง)

    True = มีแถวข้อความที่เป็นเนื้อหา (มีตัวอักษรอย่างน้อย 2 ตัว) อยู่เหนือแถวหัวบท และต่ำกว่าแถบหัวกระดาษ
    False = หัวบทเป็นข้อความแรกของหน้า (เลขหน้า/หัวกระดาษไม่นับ) · None = หาแถวหัวบทไม่เจอ ไม่ตัดสิน
    แถวหัวบท = "บทที่ N" / "CHAPTER N" ทั้งแถว (หัวบท 2 บรรทัด) หรือ "บทที่ N <ชื่อบท>" (หัวบทบรรทัดเดียว อัปเดต 1.15)
    รูป เส้น กรอบเหนือหัวบท (ตกแต่ง) ไม่ใช่ข้อความ จึงไม่นับ
    """
    head = _chapter_head_row(rows, number, head_texts)
    if head is None:
        return None
    return any(top >= header_bottom and len(re.findall(r'[A-Za-zก-๙]', text)) >= 2
               for top, text in rows[:head])


def _chapter_list(numbers):
    """เลขบทเรียงเป็น "1–5" ถ้าต่อเนื่องเกิน 2 บท ไม่งั้น "1, 3" """
    numbers = sorted(set(numbers))
    if len(numbers) > 2 and numbers == list(range(numbers[0], numbers[-1] + 1)):
        return f"{numbers[0]}–{numbers[-1]}"
    return ", ".join(str(number) for number in numbers)


# "CHAPTER I" / "บทที่ ๒" ต้นบรรทัดสารบัญ — เลขบทตามที่พิมพ์ (อารบิก เลขไทย หรือโรมัน) ไม่กินตัวอักษรของชื่อบทที่ตามมา
_CHAPTER_HEAD_TOKEN = re.compile(r'^\s*((?:CHAPTER|บทที่|บทท[ั-๎]*)\s*([0-9๐-๙]{1,2}|[IVXL\u2160-\u217F]+))(?![A-Za-z0-9๐-๙])', re.I)


def toc_non_arabic_heads(toc_ch):
    """[(เลขบท, หัวบทตามที่พิมพ์ในสารบัญ, ดัชนีหน้าสารบัญ)] ของรายการบทในสารบัญที่ไม่ใช้เลขอารบิก (อัปเดต 2.2)

    เดิมตรวจเลขบทเฉพาะหัวบทในเนื้อหา สารบัญที่พิมพ์ "CHAPTER I" จึงไม่ถูกแจ้ง ทั้งที่ต้องแก้เหมือนกัน
    """
    out = []
    for chap_no, _title, _page, raw, source_page_idx, _next in toc_ch:
        head = _CHAPTER_HEAD_TOKEN.match(raw or "")
        if head and not chapter_number_is_arabic(head.group(1)):
            out.append((chap_no, soft(head.group(1)), source_page_idx))
    return out


def _pages_list(refs):
    """ตำแหน่งหลายหน้าในวงเล็บเดียว: "หน้า 1, 3, 6" — หน้าที่ไม่พิมพ์เลขยกตำแหน่งเต็ม"""
    refs = list(dict.fromkeys(refs))
    if not refs:
        return ""
    if all(ref.startswith("หน้า ") and not ref.startswith("หน้าไม่") for ref in refs):
        return "หน้า " + ", ".join(ref[len("หน้า "):] for ref in refs)
    return ", ".join(refs)


def chapter_number_issue(body_wrong, toc_wrong, body_numbers, toc_numbers, page_ref):
    """หัวบทที่ไม่ใช้เลขอารบิก ทั้งในสารบัญและในเนื้อหา = ข้อเดียวทั้งเล่ม (อัปเดต 2.2 เจ้าของอนุมัติ 18 ธ.ค. 2569)

    กลับคำสั่งเจ้าหน้าที่ ก.ย. 2569 ที่ให้แจ้งรายบท — เล่มที่พิมพ์ CHAPTER I ถึง VII ได้ 7 ข้อที่บอกเรื่องเดียวกัน
    body_wrong / toc_wrong = [(เลขบท, หัวบทตามที่พิมพ์, ดัชนีหน้า)] · body_numbers / toc_numbers = เลขของทุกบทที่พบ
    คืน (แบบตำแหน่ง, part, บทในสารบัญ, บทในเนื้อหา, หน้าสารบัญ, หน้าเนื้อหา, แบบเลข, หัวบท, ที่ต้องเป็น, หัวแรก, หัวท้าย,
    ที่ต้องเป็นแรก, ที่ต้องเป็นท้าย) หรือ None — run_check ประกอบถ้อยคำเองเป็นข้อความเต็มทุกแบบ หน้า /rules จะได้อ่านถ้อยคำได้
    แบบตำแหน่ง: "both" (ชุดบทเดียวกัน) / "both_apart" / "toc" / "body" · แบบเลข: "roman" / "thai" (ทุกบท เป็นช่วง) / "list"
    - ผิดทุกบท เลขโรมัน (หรือเลขไทย) ล้วน ต่อเนื่องตั้งแต่ 3 บท = 'หัวบทใช้เลขโรมัน "CHAPTER I" ถึง "CHAPTER VII"'
    - นอกนั้นไล่ครบทุกบท 'หัวบทเขียนว่า "CHAPTER I", "CHAPTER III"' (เล่มจริงปนกันได้ เช่น I, II, III, IV, 5, VI)
    - ผิดทั้งสองที่คนละชุดบท บอกบทของแต่ละที่ในตำแหน่ง (หัวหน้าทีม 18 ธ.ค. 2569)
    """
    if not body_wrong and not toc_wrong:
        return None
    heads = {}
    for number, head, _idx in sorted(toc_wrong) + sorted(body_wrong):   # หัวบทในเนื้อหาทับของสารบัญ
        heads[number] = head
    numbers = sorted(heads)
    want = {number: (f"CHAPTER {number}" if norm(head).startswith("CHAPTER") else f"บทที่ {number}")
            for number, head in heads.items()}
    body_set = sorted({number for number, _head, _idx in body_wrong})
    toc_set = sorted({number for number, _head, _idx in toc_wrong})
    body_where = _pages_list([page_ref(idx) for idx in sorted({idx for _n, _h, idx in body_wrong})])
    toc_idxs = sorted({idx for _n, _h, idx in toc_wrong})
    toc_where = page_span_text(page_ref(toc_idxs[0]), page_ref(toc_idxs[-1])) if toc_idxs else ""
    if body_wrong and toc_wrong:
        place, part = ("both" if body_set == toc_set else "both_apart"), "body"
    elif toc_wrong:
        place, part = "toc", "front_matter"
    else:
        place, part = "body", "body"
    tokens = [_CHAPTER_HEAD_TOKEN.match(heads[number]).group(2) for number in numbers]
    script = ("roman" if all(re.fullmatch(r'[IVXL\u2160-\u217F]+', t, re.I) for t in tokens)
              else "thai" if all(re.fullmatch(r'[๐-๙]+', t) for t in tokens) else "")
    every = ((not body_wrong or body_set == sorted(set(body_numbers)))
             and (not toc_wrong or toc_set == sorted(set(toc_numbers))))
    ranged = bool(script and every and len(numbers) > 2 and numbers == list(range(numbers[0], numbers[-1] + 1)))
    first, last = numbers[0], numbers[-1]
    return (place, part, _chapter_list(toc_set), _chapter_list(body_set), toc_where, body_where,
            script if ranged else "list",
            ", ".join(f'"{heads[number]}"' for number in numbers), ", ".join(f'"{want[number]}"' for number in numbers),
            heads[first], heads[last], want[first], want[last])


def _report_one_line_headings(rep, heads):
    """ส้มข้อเดียวทั้งเล่ม — หัวบทที่เขียน "บทที่ N" กับชื่อบทในบรรทัดเดียวกัน (อัปเดต 1.15)

    heads = [(เลขบท, ภาษาอังกฤษไหม[, ชิดซ้ายไหม[, ตำแหน่งหน้า page_ref]])] · หัวบทชิดซ้าย (อัปเดต 1.19.1) บอกในข้อเดียวกันว่าไม่อยู่กึ่งกลาง
    — ทุกบทชิดซ้าย = ต่อท้ายประโยค · บางบท = บอกเลขบทในวงเล็บ · template = 2 บรรทัด กึ่งกลาง
    ตำแหน่งบอกบทและหน้าของทุกบทที่เข้าข้อนี้ (อัปเดต 1.20.2 เจ้าของ 1 ธ.ค. 2569 "สามารถระบุ ตำแหน่งได้ไหม เช่นบทไหนบ้าง")
    เช่น "หัวบทในเนื้อหา: บทที่ 1 (หน้า 1), บทที่ 2 (หน้า 6)" — สิ่งที่พบจึงไม่ต่อท้ายรายการบทซ้ำอีก
    """
    if not heads:
        return
    numbers = sorted({head[0] for head in heads})
    word = "CHAPTER N" if all(head[1] for head in heads) else "บทที่ N"
    lefts = sorted({head[0] for head in heads if len(head) > 2 and head[2]})
    pages = {head[0]: head[3] for head in heads if len(head) > 3 and head[3]}
    location = "หัวบทในเนื้อหา: " + ", ".join(
        f"บทที่ {number} ({pages[number]})" if number in pages else f"บทที่ {number}" for number in numbers)
    if not lefts:
        rep.add(CHAPTER_HEADING_LINES_ZONE, "body", location,
                f'หัวบทเขียน "{word}" กับชื่อบทในบรรทัดเดียวกัน',
                f'ตาม template "{word}" กับชื่อบทต้องแยกเป็น 2 บรรทัด',
                f'แยกชื่อบทขึ้นบรรทัดใหม่ใต้ "{word}"', "BODY.CHAPTER_HEADING_LINES")
        return
    if lefts == numbers:
        found = f'หัวบทเขียน "{word}" กับชื่อบทในบรรทัดเดียวกัน และชิดซ้าย ไม่อยู่กึ่งกลาง'
    else:
        found = (f'หัวบทเขียน "{word}" กับชื่อบทในบรรทัดเดียวกัน '
                 f'(บทที่ {_chapter_list(lefts)} ชิดซ้าย ไม่อยู่กึ่งกลาง)')
    rep.add(CHAPTER_HEADING_LINES_ZONE, "body", location, found,
            f'ตาม template "{word}" กับชื่อบทต้องแยกเป็น 2 บรรทัด และอยู่กึ่งกลางหน้า',
            f'แยกชื่อบทขึ้นบรรทัดใหม่ใต้ "{word}" และจัดหัวบทให้อยู่กึ่งกลาง', "BODY.CHAPTER_HEADING_LINES")


def resolve_option(body_ch, approved, chapters_mode):
    """Resolve document option without forcing canonical titles in free mode.

    รูปแบบตีพิมพ์ (option 2) ขึ้นต้นเล่มด้วยบท "บทสรุป/SUMMARY" — ต้องดูเฉพาะ
    บทที่ 1 เท่านั้น เพราะเล่มรูปแบบดั้งเดิมจบด้วย "บทสรุปและข้อเสนอแนะ"
    ซึ่งขึ้นต้นเหมือนกัน หากกวาดทุกบทจะเดาเล่มไทยที่ถูกต้องเป็นรูปแบบ 2
    """
    first_chapter = next((c for c in body_ch if c[0] == 1), None)
    inferred = 2 if first_chapter is not None and (
        norm(first_chapter[1]).startswith(norm(CANONICAL_OPT2[0][0]))
        or norm(first_chapter[1]).startswith(norm(CANONICAL_OPT2[0][1]))
    ) else 1
    selected = str((approved or {}).get("format", ""))
    if chapters_mode == "free" and selected in {"1", "2"}:
        return int(selected)
    return inferred


def classify(issue):
    f, e, loc = issue.get("found", ""), issue.get("expected", ""), issue.get("location", "")
    text = f + " " + e + " " + loc
    # กฎ "ลำดับ/ตำแหน่งของส่วนประกอบ" จัดหมวดจากรหัสกฎ ไม่ใช่จากคำในข้อความ
    #
    # ข้อความของกฎพวกนี้เป็น "รายการชื่อส่วนทั้งเล่ม" จึงมีคำที่กฎข้างล่างจับได้เต็มไปหมด
    # (เช่น "บทคัดย่อภาษาไทย" ทำให้ลำดับส่วนนำตกไปหมวดภาษาไม่ครบตามหลักสูตร) และการที่
    # หน้าปกไม่ได้อยู่แผ่นแรกก็ไม่มีคำไหนตรงเลย เลยตกหมวด "อื่นๆ" ทั้งที่เป็นเรื่อง
    # โครงสร้างเล่มชัด ๆ
    # บทคัดย่อไม่ขึ้นหน้าใหม่ (อัปเดต 2.2.1) ถ้อยคำมี "บทคัดย่อภาษาไทย/ภาษาอังกฤษ" — หมวดเดิมของ 2.2 คือโครงสร้างเล่ม
    if issue.get("rule_id") in ("FRONT.COVER_FIRST", "FRONT.ORDER", "END.STRUCTURE", "FRONT.ABSTRACT_NEW_PAGE"):
        return "โครงสร้างเล่ม"
    # "หน้านี้มีชื่อเรื่องอีกภาษาอยู่ด้วย" ไม่ใช่ "ชื่อเรื่องไม่ตรง บฑ.1" — ชื่อเรื่องตรงทุกตัว
    # แต่มีชื่อเรื่องเกินมาอีกอัน ถ้าปล่อยให้ตกหมวดเดิมตามคำว่า "ชื่อเรื่อง" เจ้าหน้าที่จะ
    # ไปไล่เทียบตัวอักษรกับ บฑ.1 ทั้งที่วิธีแก้คือลบข้อความออก
    if issue.get("rule_id") == "FRONT.TITLE_ONE_LANGUAGE":
        return "ภาษาของชื่อเรื่อง"
    # "เล่มทำผิดภาษา" ไม่ใช่ "ภาษาไม่ครบตามหลักสูตร" (ซึ่งแปลว่าเล่มขาดบทคัดย่ออีกภาษา)
    if issue.get("rule_id") == "FORM.BOOK_LANGUAGE":
        return "ภาษาของเล่ม"
    # ตำแหน่งของข้อประเภทเล่มเป็นรายชื่อหน้า (หน้าปก หน้าลงนาม บทคัดย่อ) ถ้าปล่อยให้เดาจากคำ
    # จะตกหมวด "โครงสร้างเล่ม" ทั้งที่เป็นเรื่องเล่มไม่ตรงกับข้อมูลอนุมัติ
    if issue.get("rule_id") == "FORM.DOC_TYPE":
        return "ไม่ตรงข้อมูลอนุมัติ"
    # วันที่สอบบนหน้าลงนามไม่ตรง (อัปเดต 2.3.1 บอกส่วนที่ผิด) คงหมวดเดิมของข้อนี้ — ไม่งั้น "ชื่อเดือนสะกดผิด" พาไปหมวดสะกดผิด
    if issue.get("rule_id") == "FORM.APPROVED_MATCH" and f.startswith('พบวันที่สอบผ่าน "'):
        return "โครงสร้างเล่ม"
    # ข้อความประเภทงานบนปกเมื่อไม่มีข้อมูลอนุมัติ (อัปเดต 2.4 เจ้าของอนุมัติ: หมวด "โครงสร้างเล่ม" ของหน้าปก) — ถ้อยคำ found
    # ใช้ร่วมกับโหมดมีข้อมูล แยกด้วย expected "ต้องขึ้นต้นด้วย …" ซึ่งมีเฉพาะข้อนี้ · โหมดมีข้อมูลคงหมวดเดิม
    if issue.get("rule_id") == "FRONT.COVER_REQUIRED" and e.startswith('ต้องขึ้นต้นด้วย "'):
        return "โครงสร้างเล่ม"
    # ชื่อบทต้องมาก่อน "พิมพ์ผิดเล็กน้อย" — ไม่งั้นชื่อบทที่ต่างจากประกาศเพียงตัวเดียว
    # จะถูกจัดเป็นหมวด "สะกดผิด" ส่วนบทที่ต่างมากถูกจัดเป็น "ชื่อบทไม่ตรงประกาศ"
    # กลายเป็นปัญหาเดียวกันแต่โผล่คนละหมวด เจ้าหน้าที่เห็นเป็นสองเรื่อง (ซ้ำซ้อน)
    if "ชื่อบท" in text:
        return "ชื่อบทไม่ตรงประกาศ" if "ประกาศ" in text else "สะกดผิด (typo)"
    if "พิมพ์ผิดเล็กน้อย" in text or "typo" in text.lower():
        return "สะกดผิดเล็กน้อย (typo)"
    if "ตัวอักษรหนา" in text or "ตัวหนา" in text:
        return "รูปแบบตัวอักษร"
    if "รหัสนักศึกษา" in text:
        return "ข้อมูลนักศึกษาไม่ถูกต้อง"
    if "ชื่อปริญญา" in text:
        return "ชื่อปริญญาไม่ตรงข้อมูลอนุมัติ"
    if "คำนำหน้านาม" in text:
        return "คำนำหน้านาม"
    if "Keywords" in text or "คำสำคัญ" in text:
        return "เกินจำนวนที่กำหนด"
    if "กินพื้นที่" in text:
        return "เกินจำนวนหน้า"
    if "ระบุจำนวนหน้า" in text or "จำนวนหน้ารวม" in text:
        return "จำนวนหน้าไม่ตรง"
    if "เลขหน้า" in text:
        return "เลขหน้า"
    if "ชื่อเรื่อง" in text:
        return "ชื่อเรื่องไม่ตรง บฑ.1"
    if "สะกด" in text or "คะแนน" in f:
        return "สะกดผิด (typo)"
    if "ไม่พบ" in f or "หาหน้า" in f or "ไม่ได้กรอก" in f:
        return "ขาดหาย/ไม่พบ"
    if "บทคัดย่อ: EN" in f or "ภาษาไทย" in text or "ภาษาอังกฤษ" in text:
        return "ภาษาไม่ครบตามหลักสูตร"
    # จำนวน/รายชื่ออาจารย์ที่ไม่ตรงฟอร์มต้นทาง เป็นเรื่อง "ข้อมูลไม่ตรงที่อนุมัติไว้"
    # ไม่ใช่โครงสร้างเล่ม ต้องมาก่อนกฎโครงสร้างข้างล่าง
    if "รายชื่อ" in text and "อนุมัติ" in text:
        return "ไม่ตรงข้อมูลอนุมัติ"
    # หน้าลงนามถูกตั้งชื่อตามบทบาทของหน้า ไม่ได้เขียนคำว่า "หน้าลงนาม" ตรง ๆ เสมอ
    # (หน้าอาจารย์ที่ปรึกษา / หน้ากรรมการสอบ / ช่องประธานหลักสูตร / ช่องคณบดีคณะ)
    # ถ้าจับแค่คำว่า "หน้าลงนาม" ข้อของสองหน้านี้จะตกไปหมวด "อื่นๆ" ทั้งที่เป็น
    # เรื่องโครงสร้างเล่มเหมือนกัน — ปัญหาเดียวกับที่ SUMMARY_SECTIONS เคยเจอ
    if ("สารบัญ" in text or "บท" in text or "BIOGRAPHY" in text
            or re.search(r"หน้าลงนาม|อาจารย์ที่ปรึกษา|กรรมการสอบ|ประธานหลักสูตร|คณบดี",
                         text)):
        return "โครงสร้างเล่ม"
    if "รูปแบบ" in text or "ประเภท" in text:
        return "ไม่ตรงข้อมูลอนุมัติ"
    return "อื่นๆ"


class Report:
    def __init__(self):
        self.zones = {"RED": [], "ORANGE": [], "YELLOW": []}
        self.info = []
        self.human_checklist = []
        self.verification = []
        # เล่มที่ฟอนต์ในไฟล์ทำให้อ่านตัวอักษรเพี้ยน (font_damage_score) — ฟอนต์แบบนี้ทำวรรณยุกต์/สระหายหรือกลายเป็น
        # ตัวอื่นได้ ข้อที่ต่างกันแค่ตัวเล็กบน/ล่างหรือ ำ กับ า จึงแยกไม่ออกว่าเล่มพิมพ์ผิดหรือระบบอ่านผิด (ดู add)
        self.marks_unreliable = False

    def marks_doubtful(self, marks_only, read_text=""):
        """จุดที่ต่างเฉพาะวรรณยุกต์/สระ/ำ แต่ระบบยืนยันไม่ได้ว่าอ่านถูก — ฟอนต์ของเล่มเพี้ยน หรือข้อความที่อ่านมามีร่องรอยเพี้ยน"""
        return bool(marks_only) and (self.marks_unreliable or _has_read_defect(read_text))

    def mismatch_status(self, marks_only, read_text=""):
        """สถานะในตารางเทียบของจุดที่ไม่ตรง — ต้องตรงกับสีของการ์ดคู่กัน (ดู add)"""
        return "pending" if self.marks_doubtful(marks_only, read_text) else "fail"

    def add_verification(self, topic, location, status, detail=""):
        """บันทึกผลเทียบข้อมูลอนุมัติรายตำแหน่ง

        สถานะต้องตรงกับการ์ดที่คู่กับตำแหน่งนั้น (เจ้าหน้าที่สั่ง ก.ย. 2569 ให้กฎสัมพันธ์กัน)
          pass     ตรง
          fail     ไม่ตรง — มีการ์ดแดงคู่กัน
          pending  มีการ์ดส้มคู่กัน (รอเจ้าหน้าที่กด ✓/✗)
          notice   มีการ์ดเหลืองคู่กัน (ข้อสังเกต)
          skipped  ไม่มีการ์ดที่ตำแหน่งนี้ — ไม่มีหน้านั้นในเล่ม หรืออ่านไม่ได้ทั้งไฟล์
                   (หน้าที่ขาดถูกฟ้องแดงในกฎของมันเองอยู่แล้ว)
        """
        group = next((g for g in self.verification if g["topic"] == topic), None)
        if group is None:
            group = {"topic": topic, "checks": []}
            self.verification.append(group)
        group["checks"].append({"location": location, "status": status,
                                "detail": soft(detail)})

    def add(self, zone, part, loc, found, expected, fix="", rule_id=None,
            system_note=False, notice="", fail_text=""):
        """system_note=True = ข้อจำกัดของระบบ ไม่ใช่จุดที่นักศึกษาแก้ได้

        ยังแสดงในรายงานฝั่งเจ้าหน้าที่ตามปกติ แต่ไม่นับเป็น "จุดที่ต้องแก้" ในข้อความ
        สรุปที่ส่งให้นักศึกษา (เช่น ช่องข้อมูลอนุมัติที่เจ้าหน้าที่ยังไม่ได้กรอก ระบบจึง
        ข้ามการเทียบ — เป็นเรื่องของการกรอกฟอร์ม นักศึกษาทำอะไรกับเล่มก็ไม่หาย)

        fail_text = ถ้อยคำที่ใช้แทนบรรทัด "ควรเป็น" เมื่อเจ้าหน้าที่กด "ไม่ผ่าน" ข้อส้ม/เหลืองข้อนี้ (อัปเดต 1.7)
        ตอนรอยืนยันข้อความสรุปยังใช้บรรทัด "ควรเป็น" เดิม ดู issues_to_fix
        """
        rule_id = rule_id or DEFAULT_RULE_BY_PART.get(part, "FORM.REQUIRED")
        edited = {}
        line = _report_caller_line()
        if RULE_OVERRIDES is not None:
            # สี / เปิด-ปิด / ถ้อยคำที่เจ้าหน้าที่แก้ของกรณีนี้ (หากรณีจากบรรทัดที่เรียก — rules_page.report_call_sites)
            adjusted = RULE_OVERRIDES.adjust_issue(rule_id, zone, loc, found, expected, fix, line)
            if adjusted is None:
                return
            zone, found, expected, fix, edited = adjusted
        reason = ""
        if zone == "RED" and self.marks_doubtful(getattr(found, "marks_only", False), found):
            # สะกดต่างเฉพาะวรรณยุกต์/สระบน-ล่าง/การันต์/ำ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569 ให้เป็นแดง) แต่ฟอนต์ของเล่มเพี้ยน
            # หรือข้อความที่อ่านมามีร่องรอยเพี้ยน — "การอ่านที่เพี้ยนต้องไม่กลายเป็นคำตัดสินว่าเล่มไม่ผ่าน" จึงเป็นสีส้ม
            # ให้เจ้าหน้าที่เปิดหน้าดู (แนวเดียวกับข้อชื่อนักศึกษาบนหน้าที่อ่านตัวเลขไม่ออก ซึ่งเจ้าหน้าที่สั่งให้ฟอนต์เพี้ยน
            # เป็นสีส้ม ก.ย. 2569)
            zone, fix, rule_id = FONT_UNREADABLE_ZONE, MARKS_UNRELIABLE_FIX, "FORM.FONT_UNREADABLE"
            # ลดสีเพราะฟอนต์ของทั้งเล่ม = บอกเหตุผล (อัปเดต 1.24) · ลดเพราะข้อความตรงนั้นมีร่องรอยเพี้ยนอย่างเดียว ไม่มีบรรทัดนี้
            reason = FONT_MARKS_REASON if self.marks_unreliable else ""
        elif zone == "RED" and _UNREADABLE_GLYPH in str(found):
            # ข้อความที่ยกมามีอักษรที่ไฟล์ไม่บอกว่าเป็นตัวอะไร (_readable_cid_glyphs) — ห้ามฟันธงสิ่งที่ยืนยันไม่ได้
            zone, fix, rule_id = FONT_UNREADABLE_ZONE, GLYPH_UNREADABLE_FIX, "FORM.FONT_UNREADABLE"
        # ไม่เติม "แก้ไขให้เป็นไปตามข้อกำหนด: <expected>" อัตโนมัติอีกแล้ว — มันคือการ
        # พูดซ้ำบรรทัด "ควรเป็น" ที่อยู่เหนือมันคำต่อคำ ทำให้การ์ดยาวขึ้นโดยไม่ได้ข้อมูล
        # เพิ่ม ข้อที่มีวิธีแก้จริงจะส่ง fix มาเอง ข้อที่ไม่ส่งก็ไม่ต้องมีบรรทัดนี้
        self.zones[zone].append({
            "part": part,
            "location": loc,
            "found": str(found) if isinstance(found, DetailText) else found,
            "expected": expected,
            # ท่อนจุดต่างท้าย "ที่พบ" กับวิธีแก้เป็นข้อ ๆ (DetailText) ข้อความสรุปถอดท่อนจุดต่างออก
            # แล้วเขียนวิธีแก้เป็นคำสั่งทีละบรรทัดแทน — ข้อที่ไม่ได้มาจากการเทียบข้อความไม่มีสองช่องนี้
            "diff_tail": getattr(found, "diff_tail", ""),
            "fix_steps": list(getattr(found, "fix_steps", ())),
            # ข้อชื่อเรื่อง: ข้อความสรุปใช้ประโยคนี้ + จุดที่ต้องแก้ แทนบรรทัดที่พบ (อัปเดต 1.7)
            "title_lead": getattr(found, "title_lead", ""),
            "title_differs": getattr(found, "title_differs", False),
            "fix": fix,
            # ข้อความที่ต้องส่งถึง "นักศึกษา" ต่อท้ายข้อนั้น (คนละอย่างกับ fix ซึ่งเป็น
            # คำแนะนำสั้น ๆ บนการ์ด) — เช่นขั้นตอนขออนุมัติที่ต้องทำนอกเล่ม
            # ใส่ได้หลายบรรทัด แต่ละบรรทัดถูกแปลเป็นอังกฤษแยกกัน
            "notice": notice,
            "system_note": system_note,
            "fail_text": fail_text,
            # เหตุที่ข้อนี้เป็นสีส้มแทนแดง (FONT_MARKS_REASON) — มีคีย์เฉพาะการ์ดที่มีเหตุผล การ์ดอื่นหน้าตาเดิม
            **({"reason": reason} if reason else {}),
            # ข้อที่มาจากกติกาที่เจ้าหน้าที่แก้: วันที่แก้ (ป้ายเล็กบนการ์ด) + คำแปลของถ้อยคำใหม่ (อัปเดต 1.31)
            **edited,
            # บรรทัดที่เรียก Report.add ของการ์ดแดง — ใช้หารหัสกรณีตอนเจ้าหน้าที่กด "ระบบตรวจผิด" (อัปเดต 1.33
            # false_alarm_log.record → rule_overrides.case_of_issue) ไม่แสดงบนการ์ด ไม่เข้าข้อความสรุปหรือชีท
            **({"src_line": line} if zone == "RED" else {}),
            **rule_reference(rule_id),
        })

    def add_info(self, part, topic, detail):
        self.info.append({"part": part, "topic": topic, "detail": detail})

    def add_human(self, item, why, rule_id="FRONT.APPROVAL"):
        if RULE_OVERRIDES is not None and not RULE_OVERRIDES.human_enabled(rule_id, item, why, _report_caller_line()):
            return
        self.human_checklist.append({"item": item, "why": why, **rule_reference(rule_id)})

    def verdict(self):
        if self.zones["RED"]:
            return "ไม่ผ่าน"
        if self.zones["ORANGE"]:
            return "รอยืนยัน"
        return "ผ่าน"


# หัวข้อส่วนนำที่ค้างท้ายหน้า (อัปเดต 1.26 เจ้าของ 4 ธ.ค. 2569 เลือก "Orange") — เล่มจริงพิมพ์ "สารบัญ" เป็นบรรทัดสุดท้ายของหน้า
# บทคัดย่ออังกฤษ แล้วรายการเริ่มหน้าถัดไป ("สารบัญตาราง" / "สารบัญรูปภาพ" ก็ค้างท้ายหน้าก่อนเหมือนกัน) · front_section_kind อ่านหัวข้อ
# จากบรรทัดบนของหน้าเท่านั้น หน้ารายการจึงถูกนับเป็นหน้าต่อของบทคัดย่อ แล้วได้แดงผิดเป็นทอด (บทคัดย่อกินพื้นที่ 3 หน้า /
# ไม่พบหน้าสารบัญ / ภาคผนวกไม่ปรากฏในสารบัญ) · หัวคอลัมน์ของหน้ารายการ: "หน้า" / "ตาราง … หน้า" / "ภาพที่ … หน้า" / "Page"
_LIST_COLUMN_HEADER = re.compile(
    r'(?:(?:ตาราง|ภาพ|รูปภาพ|รูป|แผนภาพ|แผนภูมิ)(?:ที่)?|tables?|figures?|illustrations?)?\s*(?:หน้า|pages?)', re.I)
_BARE_PAGE_LABEL = re.compile(r'\d{1,4}|[ivxlcdm]{1,10}|[ก-ฮ]', re.I)


def _is_bare_page_label_line(line):
    """บรรทัดที่มีแต่เลขหน้า หรือหัวกระดาษแบบ "ข้อความ / เลข" — ไม่ใช่เนื้อหาของหน้า"""
    bare = _PAGE_LABEL_NOISE.sub('', (line or '').strip())
    return bool(_BARE_PAGE_LABEL.fullmatch(bare) or _running_head_label(line))


def _content_lines(page_text):
    """บรรทัดเนื้อหาของหน้า ไม่รวมบรรทัดว่างและบรรทัดเลขหน้าที่หัว/ท้ายหน้า"""
    lines = [line.strip() for line in (page_text or '').splitlines() if _PAGE_LABEL_NOISE.sub('', line.strip())]
    while lines and _is_bare_page_label_line(lines[0]):
        lines.pop(0)
    while lines and _is_bare_page_label_line(lines[-1]):
        lines.pop()
    return lines


def stranded_front_heading(page_text):
    """("toc" / "list", หัวข้อตามที่พิมพ์) เมื่อบรรทัดสุดท้ายของหน้าคือหัวข้อสารบัญ/สารบัญตาราง/สารบัญรูปภาพล้วน ๆ (อัปเดต 1.26)

    ต้องเป็นทั้งบรรทัด — คำว่า "สารบัญ" ในประโยค หรือรายการสารบัญที่มีเลขหน้าต่อท้าย ("สารบัญตาราง ฌ") ไม่ใช่หัวข้อ ·
    หน้าที่มีแต่หัวข้อ = หน้าของหัวข้อเอง ไม่ใช่หัวข้อค้าง · ไม่ใช่ = ("", "")
    """
    lines = _content_lines(page_text)
    if len(lines) < 2:
        return "", ""
    last = norm(lines[-1])
    if last in N_TOC:
        return "toc", soft(lines[-1])
    if last in N_LISTS or last in LIST_HEADING_SINGULAR:
        return "list", soft(lines[-1])
    return "", ""


def _starts_like_listing(page_text, header_only=False):
    """หน้านี้ขึ้นต้นด้วยรายการของหัวข้อที่ค้างท้ายหน้าก่อนไหม (อัปเดต 1.26)

    บรรทัดแรกเป็นหัวคอลัมน์ ("หน้า" / "ตาราง หน้า" / "Page") หรือ (header_only=False) ทั้งหน้าเป็นรายการ + เลขหน้า
    หน้าก่อนเป็นหน้ารายการเอง (หัวข้อถัดไปค้างท้ายหน้าสารบัญ) ใช้ header_only — หน้าต่อของสารบัญก็เป็นรายการ + เลขหน้า
    """
    lines = _content_lines(page_text)
    if not lines:
        return False
    if _LIST_COLUMN_HEADER.fullmatch(soft(lines[0])):
        return True
    return not header_only and looks_like_contents_page(page_text, min_entries=3)


def _drop_last_heading(page_text, heading):
    """ข้อความของหน้าโดยตัดบรรทัดหัวข้อตัวสุดท้ายที่ตรงกับ heading ออก — heading ว่าง = ไม่แตะ"""
    if not heading:
        return page_text
    lines = (page_text or '').split('\n')
    at = [k for k, line in enumerate(lines) if norm(line) == norm(heading)]
    return '\n'.join(lines[:at[-1]] + lines[at[-1] + 1:]) if at else page_text


# ขอบการสแกนส่วนนำ (อัปเดต 2.4.1) — เดิมตายตัว 20 แผ่นแรก เล่มจริงส่วนนำยาว 31 แผ่น (LIST OF FIGURES 14 แผ่น) หน้า
# LIST OF ABBREVIATIONS แผ่นที่ 28 จึงไม่ถูกจำแนก แล้วแดงว่า "สารบัญระบุหัวข้อ LIST OF ABBREVIATIONS แต่ไม่พบส่วนดังกล่าวในเล่ม"
# ตอนนี้สแกนถึงแผ่นก่อนบทที่ 1 · ไม่สั้นกว่า 20 แผ่นเดิม (เล่มที่บทที่ 1 อยู่ก่อนแผ่น 20 ได้ผลเหมือนเดิมทุกข้อ)
# · หาบทที่ 1 ไม่เจอ = 20 แผ่นเดิม (ไม่มีจุดยึด ห้ามเดาเข้าไปในเนื้อหา) · ค้นหาบทที่ 1 ไม่เกิน FRONT_SCAN_MAX แผ่น
FRONT_SCAN_MIN = 20
FRONT_SCAN_MAX = 80


# ---------- คำว่า CHAPTER สะกดผิด (อัปเดต 2.8 เจ้าของอนุมัติ 28 ธ.ค. 2569 "แดง") ----------
# เล่มจริง (อังกฤษ 389 แผ่น) สารบัญและหน้าแรกของทุกบทพิมพ์ "CAPTURE 1" … "CAPTURE 6" ระบบหาบทไม่เจอเลย ได้แดง
# "ไม่พบรายการบทในสารบัญ" และกฎของบททุกข้อเงียบ · หาคำที่ใกล้ CHAPTER (difflib) ต้นบรรทัดตามด้วยเลขบท แล้วเขียนบรรทัดนั้นใหม่
# เป็น CHAPTER ครั้งเดียวก่อนกฎอื่น (แบบ find_near_headings 2.6) ทุกกฎจึงนับเป็นบทจริง แล้วแจ้งแดงข้อเดียวทั้งเล่ม
CHAPTER_WORD = "CHAPTER"
CHAPTER_WORD_NEAR_MIN = 0.7          # CAPTURE 0.71 · CHAP 0.73 · CHART 0.67 ไม่ถึง
CHAPTER_WORD_SURE = 0.85             # CHAPTRE/CHARTER/CHEPTER 0.86 · CHAPER/CHATER 0.92 · CHAPTERS 0.93
CHAPTER_WORD_NEVER = frozenset({"CHAPTER", "CHART", "CAPTION", "CASE", "PHASE", "PART", "STAGE", "TABLE",
                                "SECTION", "FIGURE", "APPENDIX"})
_CHAPTER_WORD_LINE = re.compile(
    r'^(\s*)([A-Za-z]{3,10})(\.?)(\s+|(?=\d))(\d{1,2}|[IVXL]{1,6}|[ivxl]{1,6}|[\u2160-\u217F])(?=$|[\s.:])')


def misspelt_chapter_word(line):
    """บรรทัดที่ขึ้นต้นด้วยคำที่ใกล้ CHAPTER (ไม่ใช่ CHAPTER) ตามด้วยเลขบท → (คำตามที่พิมพ์, คำตัวใหญ่, เลขบท, ความเหมือน) หรือ None

    ไม่นับ: คำในรายการห้าม (CHART CAPTION CASE PHASE PART STAGE TABLE SECTION FIGURE APPENDIX) และคำที่เหมือนไม่ถึง 0.7 ·
    "CHAP. 1" = คำ "CHAP." (0.73) · "CHAPTERS 1" = คำ "CHAPTERS" (0.93) · เลขอารบิกหรือโรมัน ตัวใหญ่/เล็ก
    """
    found = _CHAPTER_WORD_LINE.match(soft(line))
    if not found:
        return None
    word = found.group(2).upper()
    if word in CHAPTER_WORD_NEVER:
        return None
    score = difflib.SequenceMatcher(None, word, CHAPTER_WORD).ratio()
    token = found.group(5)
    number = int(token) if token.isdigit() else _roman_to_int(token)
    if score < CHAPTER_WORD_NEAR_MIN or not number:
        return None
    return found.group(2) + found.group(3), word, number, score


def _chapter_word_like(printed):
    word = re.sub(r'\W', '', printed or '')
    if word.isupper():
        return CHAPTER_WORD
    return CHAPTER_WORD.title() if word[:1].isupper() else CHAPTER_WORD.lower()


def fix_chapter_line(line, spellings):
    """บรรทัดที่เปลี่ยนคำ CHAPTER ที่สะกดผิด (spellings = {คำตัวใหญ่}) เป็น CHAPTER ตามตัวใหญ่/เล็กเดิม — ไม่เข้า = บรรทัดเดิม"""
    hit = misspelt_chapter_word(line)
    if not hit or hit[1] not in spellings:
        return line
    return _CHAPTER_WORD_LINE.sub(lambda m: m.group(1) + _chapter_word_like(m.group(2)) + m.group(4) + m.group(5),
                                  line, count=1)


def fix_chapter_words(words, spellings):
    """คำของหน้า (extract_words) ที่เปลี่ยนคำแรกของแถว "<คำสะกดผิด> <เลขบท>" เป็น CHAPTER — ใช้กับตัวอ่านที่อ่านจากคำ ไม่ใช่ข้อความหน้า"""
    if not spellings or not words:
        return words
    fixed = {}
    for row in _word_rows(words):
        hit = misspelt_chapter_word(" ".join(w["text"] for w in row))
        if hit and hit[1] in spellings and row[0]["text"].startswith(hit[0]):
            fixed[id(row[0])] = _chapter_word_like(hit[0]) + row[0]["text"][len(hit[0]):]
    return [dict(w, text=fixed[id(w)]) if id(w) in fixed else w for w in words]


def chapter_page_reads(pdf_page, text, words, colour_words):
    """อ่านหัวบทจากคำ/ตัวอักษรของหน้าที่เขียนคำ CHAPTER ใหม่ (อัปเดต 2.8) — ทีละตัวอ่าน → ("cells"/"numbers"/"heads"/"rows", ค่า)

    ลำดับและเงื่อนไขเดียวกับลูปอ่านหน้าของ run_check (1.12.3 · 1.15 · 1.17 · 1.17.1 · 1.19.1) · คืนทีละตัว ผู้เรียกเก็บทันที —
    ตัวอ่านที่ล้มกลางหน้า ตัวก่อนหน้าเก็บไว้แล้ว ตัวที่เหลือใช้ของเดิม เหมือนลูปอ่านหน้า · "heads" = (หัวบท, ชิดซ้าย)
    """
    lines = text.splitlines()
    yield "cells", chapter_lines_far_right(words)
    if any(_chapter_match(line) is not None for line in lines):
        yield "numbers", styled_number_lines(words, pdf_page.chars)
    if any(one_line_chapter(line) for line in lines):
        left = set()
        yield "heads", (styled_one_line_chapters(words, pdf_page.chars, left_aligned=left), left)
    normed = norm(text)
    if "บทท" in normed or "CHAPTER" in normed:
        yield "rows", chapter_page_rows(colour_words, float(pdf_page.height or 0))


def _chapter_word_contents_pages(pages, limit):
    """หน้าสารบัญ (หน้าแรกที่ front_section_kind = "toc" + หน้าต่อ) ภายใน limit แผ่น — ยังไม่รู้ front_limit ตอนนี้"""
    end = min(limit, len(pages))
    starts = [i for i in range(end) if front_section_kind(pages[i])[0] == "toc"]
    if not starts:
        return []
    later = [i for i in range(starts[0] + 1, end) if front_section_kind(pages[i])[0] not in ("", "toc")]
    return _toc_continuation_pages(pages, starts[0], min(later) if later else end)


def _chapter_word_toc_entries(pages, contents):
    """บรรทัดบทของสารบัญ → ([(หน้า, แถว, hit)], {เลขบทที่พิมพ์ CHAPTER/บทที่ ถูก}) — บรรทัดหรือบรรทัดถัดไปต้องมีเลขหน้า

    ชื่อบทยาวที่ตัดขึ้นบรรทัดใหม่ เลขหน้าอยู่บรรทัดต่อ (toc_entry_page_label) — ไม่นับบทนั้นบทเดียว เลขบทจะขาดช่วง แล้วทั้งเล่มไม่แจ้ง
    """
    hits, correct = [], set()
    for idx in contents:
        rows = pages[idx].split('\n')
        filled = [k for k, row in enumerate(rows) if row.strip()]
        entries = []                                     # บรรทัดของหน้าที่คำสะกดผิดเป็น CHAPTER แล้ว = เห็นว่าเป็นรายการใหม่
        for k in filled:
            near = misspelt_chapter_word(rows[k])
            entries.append((idx, soft(fix_chapter_line(rows[k], {near[1]}) if near else rows[k])))
        for at, k in enumerate(filled):
            line = soft(rows[k])
            following = soft(rows[filled[at + 1]]) if at + 1 < len(filled) else ""
            hit = misspelt_chapter_word(line)
            head = _CHAPTER_WORD_LINE.match(line) if hit else _TOC_CHAPTER_NUMBER.match(line)
            if not head:
                continue
            rest = line[head.end():].strip()
            carries = (bool(re.search(r'[A-Za-zก-๙]', rest)) and bool(_toc_page_label(rest))) or (
                not rest and bool(_toc_page_label(following)) and not misspelt_chapter_word(following)
                and not _TOC_CHAPTER_NUMBER.match(following))
            if not carries and (not rest or re.search(r'[A-Za-zก-๙]', rest)):
                wrapped = entries[:at] + [(idx, rest or CHAPTER_WORD)] + entries[at + 1:]     # ไม่อ่านเลขบทเป็นเลขหน้า
                carries = bool(toc_entry_page_label(wrapped, at, limit=2 if rest else 3))
            if not carries:
                continue
            if hit:
                hits.append((idx, k, hit))
            else:
                token = head.group(1)
                number = int(token) if token.isdigit() else _roman_to_int(token)
                if number:
                    correct.add(number)
    return hits, correct


def _page_chapter_head(tls, j, line):
    """เลขบทของบรรทัด j ในบรรทัดต้นหน้า ถ้าเป็นหัวบท (กติกาเดียวกับ first_chapter_page) — None ถ้าไม่ใช่"""
    def toc_like(text):
        return _strip_toc_page_number(text).strip() != soft(text)
    if chapter_line_in_sentence(line, _previous_content_line(tls, j)) or is_continuation_heading(line):
        return None
    number = _chapter_match(line)
    if number is not None and j + 1 < len(tls) and not re.match(r'\d', tls[j + 1]) \
            and not is_continuation_heading(tls[j + 1]) and not toc_like(tls[j + 1]):
        return number
    hit = one_line_chapter(line)
    if hit and not toc_like(line):
        return hit[0]
    return None


def _chapter_word_page_heads(pages, contents):
    """หัวบทต้นหน้า (นอกสารบัญ/หน้ารายการ) → ([(หน้า, แถว, hit)], {เลขบทที่หัวบทพิมพ์ถูก})"""
    hits, correct = [], set()
    skip = set(contents)
    scan = BODY_RULES['heading_scan_lines']
    for i, text in enumerate(pages):
        if i in skip:
            continue
        rows = text.split('\n')
        filled = [k for k, row in enumerate(rows) if row.strip()][:scan]
        tls = [rows[k].strip() for k in filled]
        found, right = [], set()
        for j, line in enumerate(tls):
            hit = misspelt_chapter_word(line)
            if hit:
                if _page_chapter_head(tls[:j] + [fix_chapter_line(line, {hit[1]})] + tls[j + 1:], j,
                                      fix_chapter_line(line, {hit[1]})) == hit[2]:
                    found.append((i, filled[j], hit))
            elif (number := _page_chapter_head(tls, j, line)) is not None:
                right.add(number)
        if (found or right) and not (front_section_kind(text)[0] in ("toc", "list") or looks_like_contents_page(text)):
            hits += found
            correct |= right
    return hits, correct


def _chapter_word_place_ok(numbers, correct, others, other_place, sure):
    """คำนี้ในที่นี้ (สารบัญ/หน้าบท) เป็นคำ CHAPTER ที่สะกดผิดไหม

    numbers = เลขบทที่คำนี้นำ · correct = เลขบทที่พิมพ์ถูกในที่เดียวกัน · others = เลขบทของคำสะกดผิดคำอื่นในที่เดียวกัน ·
    other_place = เลขบททั้งหมดของอีกที่ · ต้อง: ไม่ซ้ำกับเลขที่พิมพ์ถูก · เลขบทรวมในที่นี้ไล่ 1, 2, 3 … ไม่ขาด · อีกที่มีบทเลขเดียวกันครบ ·
    ความเหมือนต่ำกว่า 0.85 (CAPTURE CHAP) ต้องเป็นคำเดียวกันอย่างน้อย 2 บทติดกันด้วย — บรรทัดเดียวพอเฉพาะคำที่ใกล้มาก (≥ 0.85)
    """
    if not numbers or numbers & correct:
        return False
    every = numbers | correct | others
    if every != set(range(1, max(every) + 1)) or not numbers <= other_place:
        return False
    return sure or (len(numbers) >= 2 and numbers == set(range(min(numbers), max(numbers) + 1)))


def find_chapter_word_spelling(pages, limit=FRONT_SCAN_MAX):
    """คำว่า CHAPTER ที่สะกดผิดในสารบัญและหน้าแรกของบท → ข้อมูลข้อแจ้ง หรือ None · เขียนบรรทัดใน pages ใหม่เป็น CHAPTER

    คืน {"spellings": {คำตัวใหญ่}, "printed": [คำตามที่พิมพ์], "toc_pages": [...], "toc_chapters": {...}, "page_chapters": {...},
    "chapters": {เลขบททั้งเล่ม}, "fixed_pages": {หน้าที่เขียนใหม่: {คำตัวใหญ่}}} · ภาษาไทย ("บทที่") ไม่มีกฎนี้
    """
    contents = _chapter_word_contents_pages(pages, limit)
    toc_hits, toc_correct = _chapter_word_toc_entries(pages, contents)
    page_hits, page_correct = _chapter_word_page_heads(pages, contents)
    if not toc_hits and not page_hits:
        return None
    toc_all = toc_correct | {hit[2] for _i, _k, hit in toc_hits}
    page_all = page_correct | {hit[2] for _i, _k, hit in page_hits}
    accepted = {"toc": set(), "pages": set()}
    for place, hits, correct, other in (("toc", toc_hits, toc_correct, page_all),
                                        ("pages", page_hits, page_correct, toc_all)):
        words = {}
        for _i, _k, hit in hits:
            words.setdefault(hit[1], (hit[3], set()))[1].add(hit[2])
        for word, (score, numbers) in words.items():
            others = set().union(*([n for w, (_s, n) in words.items() if w != word] or [set()]))
            if _chapter_word_place_ok(numbers, correct, others, other, score >= CHAPTER_WORD_SURE):
                accepted[place].add(word)
    if not accepted["toc"] and not accepted["pages"]:
        return None
    printed, fixed_pages, toc_pages, toc_chapters, page_chapters = {}, {}, [], set(), set()
    for place, hits in (("toc", toc_hits), ("pages", page_hits)):
        for idx, k, hit in hits:
            if hit[1] not in accepted[place]:
                continue
            printed.setdefault(hit[1], hit[0])
            rows = pages[idx].split('\n')
            rows[k] = fix_chapter_line(rows[k], {hit[1]})
            pages[idx] = '\n'.join(rows)
            fixed_pages.setdefault(idx, set()).add(hit[1])
            if place == "toc":
                toc_chapters.add(hit[2])
                if idx not in toc_pages:
                    toc_pages.append(idx)
            else:
                page_chapters.add(hit[2])
    return {"spellings": set(printed), "printed": list(printed.values()), "toc_pages": toc_pages,
            "toc_chapters": toc_chapters, "page_chapters": page_chapters, "chapters": toc_all | page_all,
            "fixed_pages": fixed_pages}


def _report_chapter_word_spelling(rep, found, page_ref):
    """ข้อเดียวทั้งเล่ม ถ้อยคำที่เจ้าของอนุมัติ 28 ธ.ค. 2569 — ตำแหน่งบอกเฉพาะที่ผิด (สารบัญ / หน้าแรกของบท / ทั้งสอง) และเฉพาะบทที่ผิด ·
    "ทุกบท" เมื่อผิดทุกบท · คำที่สะกดผิดหลายแบบยกมาทุกแบบ"""
    if not found:
        return
    wrong = found["toc_chapters"] | found["page_chapters"]
    every = wrong == found["chapters"]
    toc_ref = ", ".join(page_ref(i) for i in found["toc_pages"])
    toc_some = found["toc_chapters"] != found["chapters"]          # ผิดบางบทในสารบัญ = บอกเลขบท
    toc_list, pages_list = _chapter_list(found["toc_chapters"]), _chapter_list(found["page_chapters"])
    if found["toc_chapters"] and found["page_chapters"]:
        location = (f"สารบัญ ({toc_ref}) บทที่ {toc_list} และหน้าแรกของบทที่ {pages_list}" if toc_some
                    else f"สารบัญ ({toc_ref}) และหน้าแรกของบทที่ {pages_list}")
    elif found["toc_chapters"]:
        location = f"สารบัญ ({toc_ref}) บทที่ {toc_list}" if toc_some else f"สารบัญ ({toc_ref})"
    else:
        location = f"หน้าแรกของบทที่ {pages_list}"
    spellings = ", ".join(f'"{word}"' for word in found["printed"])
    rep.add(CHAPTER_WORD_ZONE, "body", location, f"คำว่า CHAPTER สะกดผิด เขียนว่า {spellings}",
            'ต้องแก้เป็น "CHAPTER" ทุกบท' if every else 'ต้องแก้เป็น "CHAPTER"', "", "BODY.CHAPTER_WORD")


def first_chapter_page(pages, limit):
    """ดัชนีแผ่นแรกที่ขึ้นบทที่ 1 (หัวบท 2 บรรทัด "CHAPTER 1"/"บทที่ 1" + ชื่อบท หรือบรรทัดเดียว) ภายใน limit แผ่น — None ถ้าไม่พบ

    ข้ามหน้าสารบัญ/หน้ารายการ (บรรทัด "CHAPTER 1 INTRODUCTION ..... 1" ไม่ใช่หัวบท) · กติกาเดียวกับที่ run_check หาหัวบทในเนื้อหา
    · ชื่อบทที่มีเลขหน้าท้ายบรรทัด ("INTRODUCTION 1" ใต้ "CHAPTER 1") คือบรรทัดสารบัญ — หน้าสารบัญต่อที่ไม่มีหัวข้อและมีรายการน้อย
    looks_like_contents_page ไม่จับ · พลาดทางนี้ = หาบทที่ 1 ไม่เจอ ได้ 20 แผ่นเดิม ไม่ใช่สแกนเลยเข้าไปในเนื้อหา
    """
    def toc_like(line):
        return _strip_toc_page_number(line).strip() != soft(line)

    for i in range(1, min(limit, len(pages))):
        if front_section_kind(pages[i])[0] in ("toc", "list") or looks_like_contents_page(pages[i]):
            continue
        tls = top_lines(pages[i], BODY_RULES['heading_scan_lines'])
        for j, line in enumerate(tls):
            if chapter_line_in_sentence(line, _previous_content_line(tls, j)) or is_continuation_heading(line):
                continue
            if _chapter_match(line) == 1 and j + 1 < len(tls) and not re.match(r'\d', tls[j + 1]) \
                    and not is_continuation_heading(tls[j + 1]) and not toc_like(tls[j + 1]):
                return i
            hit = one_line_chapter(line)
            if hit and hit[0] == 1 and not toc_like(line):
                return i
    return None


def front_scan_limit(pages):
    """จำนวนแผ่นต้นเล่มที่จำแนกเป็นส่วนนำ: ถึงแผ่นก่อนบทที่ 1 แต่ไม่น้อยกว่า FRONT_SCAN_MIN (อัปเดต 2.4.1)"""
    floor = min(len(pages), FRONT_SCAN_MIN)
    first = first_chapter_page(pages, FRONT_SCAN_MAX)
    return max(floor, first) if first is not None else floor


def move_stranded_front_headings(pages, limit):
    """ย้ายหัวข้อที่ค้างท้ายหน้าไปไว้บนสุดของหน้ารายการ (แก้ใน pages) → [(หน้าที่หัวข้อค้าง, หน้ารายการ, หัวข้อ)] (อัปเดต 1.26)

    หน้ารายการต้องไม่มีหัวข้อของตัวเอง (front_section_kind ว่าง) และขึ้นต้นด้วยรายการ (_starts_like_listing) ·
    ย้ายแล้วกฎอื่นทุกข้อเห็นหน้ารายการเป็นหน้าของหัวข้อนั้น และหน้าที่หัวข้อค้างไม่มีบรรทัดหัวข้อนั้นอีก ·
    บรรทัดหัวข้อแทรกหลังบรรทัดเลขหน้าที่หัวหน้า เลขหน้าของหน้ายังอ่านได้เหมือนเดิม
    """
    moved = []
    for i in range(1, min(limit, len(pages))):
        # ขึ้นต้นด้วยหัวคอลัมน์ = ไม่มีหัวข้อของตัวเอง (รายการ "ABSTRACT v" บนหน้าสารบัญสั้น ๆ ไม่ใช่หัวข้อบทคัดย่อ) ·
        # หัวข้อถัดไปที่ค้างท้ายหน้านี้เอง (สารบัญตาราง ท้ายหน้าสารบัญที่สั้น) ก็ไม่ใช่หัวข้อของหน้านี้
        first = _content_lines(pages[i])[:1]
        if not (first and _LIST_COLUMN_HEADER.fullmatch(soft(first[0]))) and front_section_kind(
                _drop_last_heading(pages[i], stranded_front_heading(pages[i])[1]))[0]:
            continue
        kind, heading = stranded_front_heading(pages[i - 1])
        if not kind or not _starts_like_listing(pages[i], header_only=looks_like_contents_page(pages[i - 1], 3)):
            continue
        pages[i - 1] = _drop_last_heading(pages[i - 1], heading)
        lines = pages[i].split('\n')
        at = 0
        while at < len(lines) and (not lines[at].strip() or _is_bare_page_label_line(lines[at])):
            at += 1
        pages[i] = '\n'.join(lines[:at] + [heading] + lines[at:])
        moved.append((i - 1, i, heading))
    return moved


def _without_heading_line(lines, heading):
    """บรรทัดจาก _font_lines โดยตัดบรรทัดหัวข้อที่ค้างท้ายหน้าออก — หัวข้อนั้นเป็นของหน้าถัดไป (อัปเดต 1.26)"""
    if not heading:
        return lines
    return [line for line in lines if norm(line.get('text', '')) != norm(heading)]


def front_section_kind(page_text):
    """หน้าส่วนนำหน้านี้เป็นชนิดไหน — ตัดสินจากเนื้อความบนหน้า ไม่ใช่บรรทัดเป๊ะบรรทัดเดียว

    คืน (ชนิด, บรรทัดหัวข้อที่พิมพ์จริง) ชนิดที่เป็นไปได้คือ
    signature / abstract_th / abstract_en / ack / toc / list และ "" เมื่อไม่ใช่ทั้งหมด

    รองรับหัวข้อที่มีเลขหน้าติดมาท้ายบรรทัด ("ACKNOWLEDGEMENTS iii") เพราะ PDF
    บางเล่มดึงหัวกระดาษมารวมกับบรรทัดหัวข้อ วัดกับเล่มจริงแล้วพบว่าถ้าไม่รองรับ
    เล่มที่ผ่านสะอาดจะกลายเป็นไม่ผ่านทันที 4 ข้อ (ไม่พบกิตติกรรมประกาศ ไม่พบสารบัญ
    ไม่พบบทคัดย่อ และภาคผนวกไม่อยู่ในสารบัญ) ทั้งที่เล่มถูกทุกอย่าง

    แต่ห้ามใช้รูปแบบที่ตัดเลขหน้าแล้วกับ "หน้าที่เป็นรายการสารบัญ" เพราะทุกบรรทัด
    ในสารบัญมีรูปเดียวกันเป๊ะ หน้าสารบัญจะถูกนับเป็นหน้ากิตติกรรมประกาศแทน
    """
    tls = top_lines(page_text, 12)
    nls = [norm(l) for l in tls]
    bare = [norm(_strip_toc_page_number(l)) for l in tls]
    alt = nls if looks_like_contents_page(page_text) else bare
    if any(x in N_ENTITLED for x in nls) or any(x in N_ENTITLED for x in alt):
        return "signature", soft(tls[0]) if tls else ""
    # หน้าลงนามที่ไม่มีบรรทัด "Thesis" / "เรื่อง" เดิมได้ "ไม่พบหน้าลงนามในเล่ม" ทั้งที่มี (อัปเดต 1.8.3)
    whole_page = norm(page_text)
    if (any(sentence in whole_page for sentence in N_SIG_TEMPLATE_SENTENCES)
            and any(word in whole_page for word in N_SIG_COMMITTEE_WORDS)):
        return "signature", soft(tls[0]) if tls else ""
    # สแกนหัวเรื่องให้ลึกพอ — เล่มที่ชื่อเรื่องยาว 3-4 บรรทัด คำว่า ABSTRACT
    # จะไปอยู่บรรทัดที่ 9-10 ของหน้า ถ้าสแกนตื้นจะหาหน้าบทคัดย่อไม่เจอ
    for j, nl in enumerate(nls[:12]):
        al = alt[j]
        if N_ABSTRACT_TH in (nl, al) or any(x in N_ABSTRACT_TH_EN for x in (nl, al)):
            return "abstract_th", soft(tls[j])
        # norm() ตัดวงเล็บทิ้งแล้ว "ABSTRACT (ENGLISH)" จึงเป็น ABSTRACTENGLISH — เดิมเทียบกับ "ABSTRACT(" ไม่มีวันตรง (2.5.1)
        if 'ABSTRACT' in (nl, al) or any(x in N_ABSTRACT_EN_EN for x in (nl, al)):
            return "abstract_en", soft(tls[j])
        if nl in N_ACK or al in N_ACK:
            return "ack", soft(tls[j])
        # หัวข้อสารบัญยอมให้ตัดเลขหน้าได้เสมอ แม้บนหน้าที่เป็นรายการสารบัญเอง
        # เพราะสารบัญไม่เคยมีบรรทัดที่ชื่อว่า "สารบัญ" อยู่ในรายการของตัวเอง
        # หัวข้อสารบัญยอมให้ตัดเลขหน้าได้เสมอ และยอมให้มีคำว่า "(ต่อ)" ต่อท้ายด้วย
        if nl in N_TOC or bare[j] in N_TOC or is_toc_heading(tls[j]):
            return "toc", soft(tls[j])
        if nl in N_LISTS or al in N_LISTS or nl in LIST_HEADING_SINGULAR or al in LIST_HEADING_SINGULAR:
            return "list", soft(tls[j])
    return "", ""


# ---------- หัวข้อส่วนที่ใกล้ชื่อตาม template (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569 "ทำเป็น 2.6" "ใช้แบบนี้") ----------
# หัวข้อของส่วนที่เล่มต้องมีซึ่งสะกดต่างจาก template เล็กน้อย ("ACKNOWLEDGMENTS" "TABLE OF CONTENT" "สารบาญ") เดิมหาหน้าไม่เจอ
# ได้แดง "ไม่พบ…" พร้อมข้อพ่วง (เล่มจริงที่หาบทคัดย่อไม่เจอได้ "กิตติกรรมประกาศมี 3 หน้า" อีกข้อ เพราะกิตติกรรมประกาศยาวไปถึงหน้าถัดไป)
# ตอนนี้: ส่วนที่กำลังจะถูกแจ้งว่าไม่พบ ค้นหาหน้าเดียวที่หัวข้อใกล้ชื่อตาม template → ส้มข้อเดียว และหน้านั้นนับเป็นส่วนนั้นทุกกฎ
# (เขียนบรรทัดหัวข้อในข้อความของหน้าเป็นชื่อตาม template ให้ทุกกฎเห็นเหมือนเล่มที่สะกดตรง) · ไม่ใกล้เลย = แดง "ไม่พบ…" เดิม
# คำพ้องความหมาย (คำขอบคุณ CURRICULUM VITAE INDEX) ไม่ใกล้พอ ยังแดง "ไม่พบ…" (แจ้งเจ้าของแล้ว)
NEAR_HEADING_TARGETS = {
    "ack": ("กิตติกรรมประกาศ", "ACKNOWLEDGEMENTS"),
    "abstract_th": ("บทคัดย่อ", "บทคัดย่อภาษาไทย", "ABSTRACT (THAI)", "ABSTRACT IN THAI"),
    "abstract_en": ("ABSTRACT", "บทคัดย่อภาษาอังกฤษ", "ABSTRACT (ENGLISH)", "ABSTRACT IN ENGLISH"),
    "toc": ("สารบัญ", "TABLE OF CONTENTS"),
    "references": ("รายการอ้างอิง", "บรรณานุกรม", "REFERENCES", "BIBLIOGRAPHY"),
    "biography": ("ประวัติผู้วิจัย", "ประวัติผู้เขียน", "BIOGRAPHY"),
}
_NEAR_KEYS = {kind: tuple(norm(target) for target in targets) for kind, targets in NEAR_HEADING_TARGETS.items()}
# คะแนนต่ำสุด (นับ 0.8 เอง: "BIOGRAPHIES" ได้ 0.8 พอดี) — เล่มจริง 8 เล่มทั้งเล่ม บรรทัดที่ไม่ใช่หัวข้อได้สูงสุด 0.65 (วัด 27 ธ.ค. 2569)
NEAR_HEADING_MIN = 0.8
_NEAR_KEY_MAX = 40              # หัวข้อยาวกว่านี้คือประโยค ไม่ใช่หัวข้อ
_NEAR_AFFIX_MAX = 16            # ขึ้นต้น/ลงท้ายด้วยชื่อตาม template และยาวกว่าไม่เกินเท่านี้ ("BIOGRAPHY OF AUTHOR" "THAI ABSTRACT")
# "สารบัญ" + คำต่อท้าย = หัวข้อหน้ารายการ (สารบัญภาพประกอบ สารบัญแผนภูมิ) ไม่ใช่หน้าสารบัญ — ไม่ใช้กติกาขึ้นต้น/ลงท้ายกับคำนี้
_NEAR_NO_AFFIX = (norm("สารบัญ"),)
# คำบอกภาษาตัดสินบทคัดย่อก่อนคะแนน — "THAI ABSTRACT" ลงท้ายด้วย ABSTRACT แต่คือบทคัดย่อไทย
_NEAR_LANGUAGE_WORDS = (("abstract_th", ("THAI", norm("ไทย"))), ("abstract_en", ("ENGLISH", norm("อังกฤษ"))))
_NEAR_FRONT_KINDS = ("ack", "abstract_th", "abstract_en", "toc")
# ชื่อส่วนในตำแหน่งของข้อ (ชื่อเดียวกับข้ออื่นของส่วนนั้น — ข้อความสรุปจัดกลุ่มตามชื่อนี้)
_NEAR_FRONT_NAMES = {"ack": "กิตติกรรมประกาศ", "abstract_th": "บทคัดย่อไทย", "abstract_en": "บทคัดย่ออังกฤษ",
                     "toc": "สารบัญ"}
NearHeading = namedtuple("NearHeading", "kind pages line printed canonical")


def _near_word_in(key, word):
    """คำบอกภาษาอยู่ในหัวข้อไหม — ยอมสะกดผิดหนึ่งตัวในคำยาว ("THIA" "ENGLSH") · คำสั้น ("ไทย") ต้องตรง"""
    if word in key:
        return True
    if len(word) < 4:
        return False
    return any(difflib.SequenceMatcher(None, key[start:start + size], word, autojunk=False).ratio() >= 0.75
               for size in (len(word) - 1, len(word), len(word) + 1)
               for start in range(max(1, len(key) - size + 1)))


def near_heading_kind(line):
    """บรรทัดนี้เป็นหัวข้อที่ใกล้ชื่อตาม template ของส่วนไหน → (ชนิด, คะแนน, ชื่อตาม template ที่ใกล้ที่สุด) หรือ None

    เทียบหลังตัดเลขหน้าท้ายบรรทัดและคำว่า (ต่อ) · คะแนน = SequenceMatcher หรือกติกาขึ้นต้น/ลงท้ายด้วยชื่อตาม template ·
    บทคัดย่อที่บอกภาษาไว้ (THAI / ENGLISH / ไทย / อังกฤษ) ได้ภาษานั้น บอกทั้งสองภาษา = ตัดสินไม่ได้ ไม่เดา
    """
    key = norm(without_continuation(_strip_toc_page_number(line or "")))
    if not key or len(key) > _NEAR_KEY_MAX:
        return None
    best = (0.0, "", "")
    for kind, targets in _NEAR_KEYS.items():
        for target in targets:
            score = difflib.SequenceMatcher(None, key, target, autojunk=False).ratio()
            if (key != target and target not in _NEAR_NO_AFFIX and (key.startswith(target) or key.endswith(target))
                    and len(key) - len(target) <= _NEAR_AFFIX_MAX):
                score = max(score, 0.8 + 0.19 * len(target) / len(key))
            if score > best[0]:
                best = (score, kind, target)
    score, kind, target = best
    if score < NEAR_HEADING_MIN:
        return None
    if kind in ("abstract_th", "abstract_en"):
        languages = {lang for lang, words in _NEAR_LANGUAGE_WORDS if any(_near_word_in(key, w) for w in words)}
        if len(languages) > 1:
            return None
        kind = languages.pop() if languages else kind
    return kind, score, target


def near_heading_canonical(kind, target, language, printed):
    """ชื่อหัวข้อตาม template ของส่วนนี้ ตามภาษาของเล่ม (ไม่รู้ภาษาเล่ม = ยึดอักษรของหัวข้อที่พิมพ์ แบบ expected_biography_heading)"""
    thai = language == "thai" or (language not in ("international", "thai_english")
                                  and bool(re.search(r"[ก-๙]", printed or "")))
    if kind == "ack":
        return "กิตติกรรมประกาศ" if thai else "ACKNOWLEDGEMENTS"
    if kind == "toc":
        return "สารบัญ" if thai else TOC_HEADING_CANONICAL
    if kind == "abstract_th":
        return "บทคัดย่อ"
    if kind == "abstract_en":
        return "ABSTRACT"
    if kind == "references":
        one, other = reference_term_choice(language, printed)
        return other if target in (norm("บรรณานุกรม"), "BIBLIOGRAPHY") else one
    return expected_biography_heading(language, printed)


def _is_reference_heading_line(line):
    """หัวข้อรายการอ้างอิงแบบที่ run_check นับ (คำเดียวตรง N_REF หรือหลายคำ) หรือชื่ออื่นที่กฎชื่อผิดแจ้งอยู่แล้ว"""
    nl = norm(line)
    terms = sum(1 for group in (('REFERENCES', 'REFERENCE'), ('BIBLIOGRAPHY',), (norm('รายการอ้างอิง'),),
                                (norm('บรรณานุกรม'),)) if any(w in nl for w in group))
    return bool(terms and (nl in N_REF or terms > 1)) or is_misnamed_reference_heading(line)


def near_heading_wanted(ack_pages, abs_th_pages, abs_en_pages, toc_pages, program_language, pages):
    """ส่วนที่กำลังจะถูกแจ้งว่า "ไม่พบ" — ค้นหัวข้อใกล้เฉพาะส่วนเหล่านี้

    บทคัดย่อ: แจ้งไม่พบเมื่อมีข้อมูลอนุมัติเท่านั้น — นานาชาติต้องมีอังกฤษ · ไทย/ไทย-อังกฤษ ต้องมีทั้งสองภาษา
    (เล่มนานาชาติจึงไม่ค้นบทคัดย่อไทย) · ส่วนท้าย: ไม่มีบรรทัดหัวข้อตรง (หรือชื่อผิดที่กฎเดิมแจ้ง) ใน 3 บรรทัดต้นหน้าไหนเลย
    """
    wanted = set()
    if not ack_pages:
        wanted.add("ack")
    if not toc_pages:
        wanted.add("toc")
    if program_language in ("international", "thai", "thai_english") and not abs_en_pages:
        wanted.add("abstract_en")
    if program_language in ("thai", "thai_english") and not abs_th_pages:
        wanted.add("abstract_th")
    tops = [top_lines(text, 3) for text in pages]
    if not any(_is_reference_heading_line(line) for lines in tops for line in lines):
        wanted.add("references")
    if not any(is_biography_heading(line, pages[i]) for i, lines in enumerate(tops) for line in lines):
        wanted.add("biography")
    return wanted


def _looks_like_toc_entry(line):
    """บรรทัดหน้าตาแบบรายการสารบัญ — มีเลขหน้า (หรือช่วงหน้า) ท้ายบรรทัด หรือมีจุดไข่ปลา"""
    spaced = space_dot_leader(line)
    return bool(_TOC_ENTRY_TAIL.search(spaced)) or spaced != soft(line).strip()


def _best_near_line(lines, kinds=None):
    """บรรทัดบนสุดของหน้าที่ใกล้หัวข้อ → (คะแนน, ชนิด, ชื่อตาม template, บรรทัด) หรือ None — บรรทัดบนสุดตัดสินแบบ front_section_kind

    บรรทัดที่มีเลขหน้า/จุดไข่ปลาท้ายบรรทัด ("ACKNOWLEDGMENTS iii" — หัวกระดาษติดมากับหัวข้อ ซึ่ง front_section_kind รับเมื่อสะกดตรง)
    นับได้เฉพาะเมื่อไม่มีบรรทัดอื่นในส่วนบนของหน้าที่หน้าตาเป็นรายการสารบัญ — หน้าสารบัญต่อที่มีรายการน้อย (ไม่ถึง 5 บรรทัด
    จึงไม่เข้า looks_like_contents_page) มีบรรทัดแบบเดียวกันหลายบรรทัด ไม่ใช่หน้ากิตติกรรมประกาศ (หัวหน้าทีม 28 ธ.ค. 2569) ·
    kinds = ดูเฉพาะส่วนเหล่านี้ (หน้ารายการสารบัญ: ดูเฉพาะหัวข้อสารบัญ)
    """
    entries = [_looks_like_toc_entry(line) for line in lines]
    for k, line in enumerate(lines):
        if entries[k] and any(entries[:k] + entries[k + 1:]):
            continue
        hit = near_heading_kind(line)
        if hit and (kinds is None or hit[0] in kinds):
            return hit[1], hit[0], hit[2], line
    return None


_NEAR_CONTINUED = re.compile(r"[(\[]\s*(?:ต่?อ|cont)", re.I)


def _pick_near_page(candidates):
    """หน้าเดียวของส่วนหนึ่ง จาก [(ดัชนีหน้า, คะแนน, ชื่อตาม template, บรรทัด)] → ([ดัชนีหน้า], ชื่อตาม template, บรรทัด) หรือ None

    คะแนนสูงสุดหน้าเดียว = หน้านั้น · หลายหน้าคะแนนเท่ากันที่หัวข้อเดียวกันและเป็นหน้าติดกัน = หน้าแรกกับหน้าต่อ
    (TABLE OF CONTENT / TABLE OF CONTENT (CONT.)) · นอกนั้นเลือกไม่ได้ว่าหน้าไหน = ไม่เลือก คงแดง "ไม่พบ" (ทางที่ปลอดภัย)
    หน้า "(ต่อ)" เป็นหน้าแรกของส่วนไม่ได้ — หน้าแรกสะกดผิดแต่หน้าต่อสะกดถูก คะแนนหน้าต่อสูงกว่า จึงเลือกจากหน้าที่ไม่ใช่หน้าต่อก่อน
    """
    starts = [c for c in candidates if not _NEAR_CONTINUED.search(c[3])]
    if not starts:
        return None
    top = max(score for _i, score, _t, _l in starts)
    first_at = min(c[0] for c in starts if c[1] == top)
    best = [c for c in candidates if c[1] == top and c[0] >= first_at]
    first = best[0]
    key = norm(without_continuation(_strip_toc_page_number(first[3])))
    for k, (idx, _score, _target, line) in enumerate(best):
        if idx != first[0] + k or norm(without_continuation(_strip_toc_page_number(line))) != key:
            return None
    return [c[0] for c in best], first[2], first[3]


def _rewrite_near_line(page_text, line, canonical, whole):
    """ข้อความหน้าที่เปลี่ยนบรรทัดหัวข้อเป็นชื่อตาม template — whole=False เปลี่ยนเฉพาะตัวหัวข้อ (เก็บเลขหน้า/(ต่อ) ไว้)"""
    rows = page_text.split('\n')
    for k, row in enumerate(rows):
        if row.strip() == line:
            core = soft(without_continuation(_strip_toc_page_number(line)))   # เก็บเลขหน้าท้ายบรรทัดไว้เหมือนเล่มที่สะกดตรง
            if whole or not core or core not in row:
                rows[k] = canonical
            else:
                rows[k] = row.replace(core, canonical, 1)
            return '\n'.join(rows)
    return page_text


def _near_counts_as(kind, page_text):
    """หน้าที่เขียนหัวข้อใหม่แล้ว กฎเดิมนับเป็นส่วนนี้จริงไหม (ตัวหาหน้าเดียวกับ run_check)"""
    if kind in _NEAR_FRONT_KINDS:
        return front_section_kind(page_text)[0] == kind
    tops = top_lines(page_text, 3)
    if kind == "references":
        return any(_is_reference_heading_line(line) and not is_misnamed_reference_heading(line) for line in tops)
    return any(is_biography_heading(line, page_text) for line in tops)


def find_near_headings(pages, front_limit, wanted, language="", cover_idx=None):
    """หัวข้อที่ใกล้ชื่อตาม template ของส่วนที่กำลังจะถูกแจ้งว่าไม่พบ → [NearHeading] และเขียนบรรทัดหัวข้อใน pages ใหม่

    ส่วนนำ: เฉพาะหน้าก่อนหน้าบทที่ 1 (ภายใน front_limit) ที่ front_section_kind ยังไม่รู้จัก ไม่ใช่หน้าปกหรือหน้ารายการสารบัญ ·
    12 บรรทัดต้นหน้า (เท่ากับ front_section_kind) · ส่วนท้าย: หลังหน้าแรกของบทสุดท้าย ไม่ใช่หน้าหัวข้อภาคผนวก · 3 บรรทัดต้นหน้า
    (เท่ากับลูปส่วนท้ายของ run_check) · รายการอ้างอิงต้องอยู่ก่อนภาคผนวกและประวัติ (แบบกฎชื่อผิด _report_misnamed_references)
    แต่ละหน้าเป็นได้ส่วนเดียว (ส่วนที่ใกล้ที่สุดของหน้า แม้ส่วนนั้นจะไม่ได้ค้น) · ส่วนที่ไม่ได้อยู่ใน wanted ไม่ค้นเลย
    """
    found = []
    front = [kind for kind in _NEAR_FRONT_KINDS if kind in wanted]
    if front:
        first = first_chapter_page(pages, FRONT_SCAN_MAX)
        stop = min(front_limit, first) if first is not None else min(front_limit, len(pages))
        hits = {}
        for i in range(stop):
            if i == cover_idx or front_section_kind(pages[i])[0]:
                continue
            # หน้ารายการสารบัญ: บรรทัดรายการ ("ACKNOWLEDGMENTS iii") ไม่ใช่หัวข้อของหน้า — ดูได้เฉพาะหัวข้อสารบัญ (แบบ front_section_kind)
            hit = _best_near_line(top_lines(pages[i], 12), ("toc",) if looks_like_contents_page(pages[i]) else None)
            if hit and hit[1] in front:
                hits.setdefault(hit[1], []).append((i, hit[0], hit[2], hit[3]))
        found += [(kind,) + picked for kind in front if (picked := _pick_near_page(hits.get(kind, [])))]
    end = [kind for kind in ("references", "biography") if kind in wanted]
    if end:
        tops = [top_lines(text, 3) for text in pages]
        last = max((i for i, lines in enumerate(tops) if any(_chapter_match(l) is not None for l in lines)), default=None)
        hits = {}
        sentences = appendix_sentence_lines(pages)       # อัปเดต 2.11.1
        if last is not None:
            for i in range(last + 1, len(pages)):
                if any(is_appendix_heading(line, i, sentences) for line in tops[i]):
                    continue
                hit = _best_near_line(tops[i])
                if hit and hit[1] in end:
                    hits.setdefault(hit[1], []).append((i, hit[0], hit[2], hit[3]))
        bio = _pick_near_page(hits.get("biography", [])) if "biography" in end else None
        if bio:
            found.append(("biography",) + bio)
        if "references" in end and last is not None:
            stops = [i for i in range(last + 1, len(pages))
                     if any(is_appendix_heading(line, i, sentences) or is_biography_heading(line, pages[i])
                            for line in tops[i])]
            stop = min(stops + ([bio[0][0]] if bio else []), default=len(pages))
            ref = _pick_near_page([c for c in hits.get("references", []) if c[0] < stop])
            if ref:
                found.append(("references",) + ref)
    result = []
    for kind, idxs, target, line in found:
        printed = soft(without_continuation(_strip_toc_page_number(line)))   # หัวข้อที่พิมพ์ ไม่รวมเลขหน้าท้ายบรรทัด
        canonical = near_heading_canonical(kind, target, language, printed)
        first_text = None
        for whole in (False, True):
            rewritten = _rewrite_near_line(pages[idxs[0]], line, canonical, whole)
            if _near_counts_as(kind, rewritten):
                first_text = rewritten
                break
        if first_text is None:
            continue                     # เขียนใหม่แล้วกฎเดิมยังไม่นับ = ไม่เปลี่ยนอะไร คงแดง "ไม่พบ" เดิม
        pages[idxs[0]] = first_text
        kept = [idxs[0]]
        for idx in idxs[1:]:
            # หน้าต่อ: เปลี่ยนเฉพาะตัวหัวข้อ ถ้ากฎเดิมไม่นับหน้าต่อแบบนี้ (เช่น "ACKNOWLEDGEMENTS (CONT.)") ก็ปล่อยไว้เหมือนเล่มที่สะกดตรง
            row = next((l for l in top_lines(pages[idx], 12 if kind in _NEAR_FRONT_KINDS else 3)
                        if norm(without_continuation(_strip_toc_page_number(l))) == norm(without_continuation(
                            _strip_toc_page_number(line)))), None)
            rewritten = _rewrite_near_line(pages[idx], row, canonical, False) if row else pages[idx]
            if row and _near_counts_as(kind, rewritten):
                pages[idx] = rewritten
                kept.append(idx)
        result.append(NearHeading(kind, tuple(kept), line, printed, canonical))
    return result


def _report_near_headings(rep, near_headings, page_ref):
    """ส้ม SECTION.HEADING_NEAR ข้อเดียวต่อส่วน (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569) — ถ้อยคำแบบหัวข้อ LIST OF … เอกพจน์ (1.25)

    อยู่ในฟังก์ชันของตัวเอง ไม่ใช่ใน run_check — รหัสกรณีของ rep.add เดิมใน run_check (ค่าที่เจ้าหน้าที่แก้ไว้) จึงไม่เลื่อน
    ส่วนนำกับส่วนท้ายแยกเป็นสองกรณี — หน้ากฎแสดงกฎนี้ทั้งในกลุ่มส่วนนำและส่วนท้ายเล่ม เจ้าหน้าที่ปรับแยกกันได้
    """
    for near in near_headings:
        found = found_with_diff(f'หัวข้อหน้านี้เขียนว่า "{near.printed}"', analyze_diff(near.printed, near.canonical))
        if near.kind in _NEAR_FRONT_KINDS:
            rep.add(SECTION_HEADING_NEAR_ZONE, "front_matter",
                    f"{_NEAR_FRONT_NAMES[near.kind]} ({page_ref(near.pages[0])})", found,
                    f'หัวข้อหน้านี้ต้องเป็น "{near.canonical}" ตาม template', f'แก้หัวข้อเป็น "{near.canonical}"',
                    "SECTION.HEADING_NEAR")
            continue
        if near.kind == "biography":
            section = "ประวัติผู้วิจัย"
        else:
            section = "บรรณานุกรม" if near.canonical in ("บรรณานุกรม", "BIBLIOGRAPHY") else "รายการอ้างอิง"
        rep.add(SECTION_HEADING_NEAR_ZONE, "end_matter", f"{section} ({page_ref(near.pages[0])})", found,
                f'หัวข้อหน้านี้ต้องเป็น "{near.canonical}" ตาม template', f'แก้หัวข้อเป็น "{near.canonical}"',
                "SECTION.HEADING_NEAR")


# ---------- หัวข้อที่มีอยู่แต่สะกดผิด: สารบัญ และหน้ารายการ (อัปเดต 2.7.1 เจ้าของพบในเล่มจริง 28 ธ.ค. 2569) ----------
# 1) หัวข้อส่วนในสารบัญสะกดผิด ("บรรณานุกรรม" "REFERENCS" "APENDIX") เดิมเทียบกับป้ายของส่วน ("รายการอ้างอิง/บรรณานุกรม" รวมสองคำ ·
#    ป้ายไทยในเล่มอังกฤษได้ความเหมือน 0) จึงแดง "เล่มมี… แต่ไม่ปรากฏในสารบัญ" → เทียบกับชื่อจริงของส่วนทั้งสองภาษา ส้มถ้อยคำเดิม
#    (FRONT.TOC_HEADING_SPELLING) คำที่ถูกเป็นคำเดียวตามภาษาเล่ม ไม่ใช่ป้ายรวม และไม่ใช่คำไทยในเล่มอังกฤษ
# 2) หัวข้อหน้ารายการสะกดผิด ("LISTS OF TABLES") เดิมรู้จักแค่ชื่อตรงและเอกพจน์สี่คำ จึงแดง "สารบัญระบุหัวข้อ … แต่ไม่พบส่วนดังกล่าว
#    ในเล่ม" → รายการที่สารบัญระบุแต่หาหน้าไม่เจอ หาหน้าที่หัวข้อใกล้ชื่อตาม template ส้มถ้อยคำแบบเอกพจน์ และหน้านั้นนับเป็นหน้ารายการทุกกฎ
#    (เจ้าของ: "จริงๆมันมีแค่สะกดผิด ซึ่งดุลยพินิจของเจ้าหน้าที่ขอให้เป็นสีส้ม")
# ชนิด → (ชื่อไทย, ชื่ออังกฤษ) ที่สารบัญใช้ได้ — คำที่แนะนำเลือกจากชื่อภาษาของเล่มที่ใกล้คำที่พิมพ์ที่สุด (รายการอ้างอิง/บรรณานุกรม ตามคำที่นักศึกษาใช้)
TOC_SECTION_NAMES = {
    "ack": (("กิตติกรรมประกาศ",), ("ACKNOWLEDGEMENTS",)),
    "abstract_th": (("บทคัดย่อภาษาไทย", "บทคัดย่อ"), ("ABSTRACT (THAI)", "ABSTRACT IN THAI")),
    "abstract_en": (("บทคัดย่อภาษาอังกฤษ",), ("ABSTRACT", "ABSTRACT (ENGLISH)", "ABSTRACT IN ENGLISH")),
    "references": (("รายการอ้างอิง", "บรรณานุกรม"), ("REFERENCES", "BIBLIOGRAPHY")),
    "appendix": (("ภาคผนวก",), ("APPENDIX", "APPENDICES")),
    "biography": (("ประวัติผู้วิจัย",), ("BIOGRAPHY",)),
}
# หัวข้อหน้ารายการตาม template — ชื่อที่ใกล้ที่สุดคือหัวข้อที่แนะนำ
LIST_NEAR_TARGETS = {
    "list_tables": ("สารบัญตาราง", "LIST OF TABLES"),
    "list_figures": ("สารบัญรูป", "สารบัญรูปภาพ", "สารบัญภาพ", "LIST OF FIGURES", "LIST OF ILLUSTRATIONS"),
    "list_abbreviations": ("คำย่อ", "คำอธิบายสัญลักษณ์/คำย่อ", "LIST OF ABBREVIATIONS"),
}
# ชื่อจริงของส่วนอื่น — บรรทัดที่ใกล้ชื่อเหล่านี้มากกว่า ไม่ใช่หัวข้อที่สะกดผิด ("สารบัญแผนภาพ" เป็นคำจริง ไม่ใช่ "สารบัญภาพ" สะกดผิด ·
# "สารบัญ" เองได้ 0.83 กับ "สารบัญภาพ" · LIST OF PUBLICATIONS / EQUATIONS 0.76 กับ TABLES/FIGURES — หัวหน้าทีมวัด 28 ธ.ค. 2569)
_NEAR_OTHER_NAMES = ("สารบัญ", "TABLE OF CONTENTS", "สารบัญแผนภาพ", "สารบัญแผนภูมิ", "LIST OF PUBLICATIONS",
                     "LIST OF EQUATIONS", "LIST OF APPENDICES", "LIST OF SYMBOLS", "LIST OF CHARTS", "LIST OF SCHEMES",
                     "ประวัติผู้เขียน")
TOC_SECTION_NEAR_MIN = 0.7      # เท่ากับ _toc_misspelled_heading เดิม — หัวข้อไทยที่เคยส้มยังส้ม
LIST_NEAR_MIN = 0.85            # ใกล้พอ: LIST OF TABEL 0.87 · ไม่พอ: สารบัญแผนภาพ 0.84 (มีชื่อจริงกันไว้อีกชั้น)


def _near_scores(key, include_lists=True):
    """{ชนิด: (คะแนนสูงสุด, ชื่อที่ได้คะแนนนั้น)} ของทุกส่วน (ส่วนนำ ส่วนท้าย หน้ารายการ และชื่อจริงของส่วนอื่น = "other")"""
    names = {kind: thai + english for kind, (thai, english) in TOC_SECTION_NAMES.items()}
    names["toc"] = NEAR_HEADING_TARGETS["toc"]
    names["other"] = _NEAR_OTHER_NAMES
    if include_lists:
        names.update(LIST_NEAR_TARGETS)
    scores = {}
    for kind, targets in names.items():
        for target in targets:
            score = difflib.SequenceMatcher(None, key, norm(target), autojunk=False).ratio()
            if score > scores.get(kind, (0.0, ""))[0]:
                scores[kind] = (score, target)
    return scores


def near_section_kind(line):
    """บรรทัดนี้ใกล้ชื่อจริงของส่วนไหนที่สุด → (ชนิด, คะแนน, ชื่อ) หรือ None — ไม่ใช่หัวข้อ (ยาวเกิน ขึ้นต้นด้วยเลขข้อ "2.1") = None"""
    key = norm(without_continuation(_strip_toc_page_number(line or "")))
    if not key or len(key) > _NEAR_KEY_MAX or re.match(r"[0-9๐-๙]", key):
        return None
    scores = _near_scores(key)
    if not scores:
        return None
    kind, (score, target) = max(scores.items(), key=lambda kv: kv[1][0])
    return kind, score, target


def toc_entry_page_label(toc_lines, k, limit=2):
    """เลขหน้าของรายการสารบัญบรรทัดที่ k — ชื่อหัวข้อยาวที่ตัดขึ้นบรรทัดใหม่ เลขหน้าอยู่บรรทัดต่อ (อัปเดต 2.7.1)

    เล่มจริง: "APPENDIX A: <ชื่อตอนต้น>" / "<ชื่อตอนท้าย> 154" ได้เหลือง "หัวข้อ ภาคผนวก ไม่มีเลขหน้า" เพราะอ่านแค่บรรทัดแรก ·
    ใช้กติกาเดียวกับชื่อบทยาว (toc_title_overflow 1.21): ต่อไม่เกิน 2 บรรทัดจนถึงบรรทัดที่มีเลขหน้า · บรรทัดต่อต้องอยู่หน้าเดียวกัน
    และไม่ใช่รายการใหม่ (toc_title_continuation: หัวข้อย่อยที่ขึ้นต้นด้วยเลข บท ส่วนอื่นของเล่ม LIST OF · และชื่อส่วนที่สะกดผิด
    ชื่ออื่นของรายการอ้างอิง หัวเรื่องหน้าสารบัญ/หน้ารายการ) — ไม่ยืมเลขหน้าของรายการถัดไป · ไม่มีเลขบนบรรทัดใดเลย = '' (ข้อเดิม)
    """
    source, line = toc_lines[k]
    label = _toc_page_label(line)
    if label:
        return label
    for j in range(k + 1, min(k + 1 + limit, len(toc_lines))):
        page_idx, text = toc_lines[j]
        text = (text or "").strip()
        head = _strip_toc_page_number(text).strip()
        near = near_section_kind(text)
        if (page_idx != source or not toc_title_continuation(text) or is_list_page_heading(head)
                or is_misnamed_reference_heading(head) or (near and near[1] > TOC_SECTION_NEAR_MIN)):
            return ""
        label = _toc_page_label(text)
        if label:
            return label
    return ""


def toc_section_misspelt(toc_lines, kind, taken=()):
    """บรรทัดสารบัญที่เป็นหัวข้อส่วนนี้แต่สะกดผิด → (หัวข้อที่พิมพ์, ดัชนีหน้า) หรือ None

    ข้ามบรรทัดที่จำแนกเป็นส่วนอื่นได้แล้ว หัวเรื่องของหน้าสารบัญ/หน้ารายการเอง ชื่ออื่นของรายการอ้างอิง (กฎชื่อผิดแจ้งอยู่แล้ว)
    บรรทัดบท และบรรทัดที่แจ้งไปแล้ว (taken = norm ของหัวข้อ) · ส่วนที่ใกล้ที่สุดของบรรทัดต้องเป็นส่วนนี้ (บทคัดย่อไทย/อังกฤษไม่สลับกัน)
    """
    best, best_score = None, TOC_SECTION_NEAR_MIN - 1e-9
    for page_idx, line in toc_lines:
        head = _strip_toc_page_number(line).strip()
        if (not head or _toc_section_kind(line) or is_list_page_heading(head) or is_misnamed_reference_heading(head)
                or _chapter_match(head) is not None or norm(head) in taken):
            continue
        hit = near_section_kind(head)
        if hit and hit[0] == kind and hit[1] > best_score:
            best, best_score = (head, page_idx), hit[1]
    return best


def toc_section_canonical(kind, language, printed):
    """หัวข้อที่ถูกของส่วนนี้ในสารบัญ ตามภาษาเล่ม (ไม่รู้ภาษา = อักษรของคำที่พิมพ์) — ชื่อที่ใกล้คำที่พิมพ์ที่สุด · จำแนกไม่ได้ = '' """
    thai = language == "thai" or (language not in ("international", "thai_english")
                                  and bool(re.search(r"[ก-๙]", printed or "")))
    names = TOC_SECTION_NAMES[kind][0 if thai else 1]
    if kind == "biography":
        names = (expected_biography_heading(language, printed),)
    key = norm(printed)
    best = max(names, key=lambda name: difflib.SequenceMatcher(None, key, norm(name), autojunk=False).ratio())
    return best if _toc_section_kind(best) == kind else ""


def _report_toc_section_spelling(rep, toc_lines, kind, language, page_ref, taken):
    """ส้ม FRONT.TOC_HEADING_SPELLING หัวข้อส่วนในสารบัญที่สะกดผิด (อัปเดต 2.7.1) — ถ้อยคำเดิมของกฎ · แจ้งแล้ว = True

    อยู่ในฟังก์ชันของตัวเอง ไม่ใช่ใน run_check — รหัสกรณีของ rep.add เดิมใน run_check ไม่เลื่อน · taken เก็บหัวข้อที่แจ้งแล้ว
    (กฎ LIST OF … ในสารบัญไม่แจ้งซ้ำ และบรรทัดหนึ่งแจ้งได้ส่วนเดียว)
    """
    hit = toc_section_misspelt(toc_lines, kind, taken)
    if not hit:
        return False
    head, idx = hit
    canonical = toc_section_canonical(kind, language, head)
    if not canonical:
        return False
    taken.add(norm(head))
    rep.add(TOC_HEADING_SPELLING_ZONE, "front_matter", f"สารบัญ ({page_ref(idx)})",
            found_with_diff(f'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "{head}"', analyze_diff(head, canonical)),
            f'หัวข้อในสารบัญต้องสะกดว่า "{canonical}"', f'แก้ตัวสะกดในสารบัญเป็น "{canonical}"',
            "FRONT.TOC_HEADING_SPELLING")
    return True


def near_list_kind(line):
    """หัวข้อหน้ารายการที่ใกล้ชื่อตาม template → (ชนิด list_*, คะแนน, ชื่อตาม template) หรือ None (ใกล้ส่วนอื่นมากกว่า = None)"""
    hit = near_section_kind(line)
    if not hit or not hit[0].startswith("list_") or hit[1] < LIST_NEAR_MIN:
        return None
    return hit


def find_near_list_headings(pages, front_limit, toc_pages, list_pages, front_pages, cover_idx=None):
    """หน้ารายการที่สารบัญระบุแต่หาหน้าไม่เจอ ซึ่งหัวข้อหน้าใกล้ชื่อตาม template → [(ดัชนีหน้า, หัวข้อที่พิมพ์, หัวข้อตาม template)]
    และเขียนบรรทัดหัวข้อใน pages ใหม่ (แบบ find_near_headings 2.6) ให้ทุกกฎนับหน้านั้นเป็นหน้ารายการ

    รายการที่สารบัญระบุ = บรรทัดที่มีเลขหน้า (หัวข้อของหน้าไม่มี) ที่จำแนกได้หรือใกล้ชื่อตาม template ·
    หน้าที่ดู: ก่อนหน้าบทที่ 1 ที่ front_section_kind ยังไม่รู้จัก ไม่ใช่ปกหรือหน้าสารบัญ · 3 บรรทัดบนสุด ·
    แต่ละชนิดได้หน้าเดียว (_pick_near_page — หน้าต่อหัวข้อเดียวกันติดกันได้) แต่ละหน้าเป็นได้ชนิดเดียว
    """
    if not toc_pages:
        return []
    later = [b for b in front_pages + list_pages if b > toc_pages[0]]
    toc_idx = _toc_continuation_pages(pages, toc_pages[0], min(later) if later else len(pages))
    named = set()
    for idx in toc_idx:
        for line in pages[idx].split("\n"):
            if not _toc_page_label(line):
                continue
            kind = _toc_section_kind(line)
            hit = near_list_kind(line) if not kind else None
            kind = kind or (hit[0] if hit else "")
            if kind.startswith("list_"):
                named.add(kind)
    for idx in list_pages:
        for heading in top_lines(pages[idx], 8):
            kind = _toc_section_kind(heading)
            if kind.startswith("list_"):
                named.discard(kind)
                break
    if not named:
        return []
    first = first_chapter_page(pages, FRONT_SCAN_MAX)
    stop = min(front_limit, first) if first is not None else min(front_limit, len(pages))
    hits = {}
    for i in range(stop):
        if i == cover_idx or i in toc_pages or i in list_pages or front_section_kind(pages[i])[0]:
            continue
        for line in top_lines(pages[i], 3):
            hit = near_list_kind(line)
            if hit:
                if hit[0] in named:
                    hits.setdefault(hit[0], []).append((i, hit[1], hit[2], line))
                break
    result, used = [], set()
    for kind in sorted(named):
        picked = _pick_near_page(hits.get(kind, []))
        if not picked or used & set(picked[0]):
            continue
        idxs, canonical, line = picked
        rewritten = _rewrite_near_line(pages[idxs[0]], line, canonical, False)
        if front_section_kind(rewritten)[0] != "list" or _toc_section_kind(canonical) != kind:
            continue                     # เขียนใหม่แล้วยังไม่นับ = ไม่เปลี่ยนอะไร คงแดงเดิม
        for idx in idxs:
            pages[idx] = _rewrite_near_line(pages[idx], line, canonical, False) if idx != idxs[0] else rewritten
        used |= set(idxs)
        result.append((idxs, soft(without_continuation(_strip_toc_page_number(line))), canonical))
    return result


def signature_preview(pdf_path, limit=20):
    """หน้าลงนามของเล่มแบบเร็ว สำหรับหน้าต่างตรวจหน้าลงนามก่อนตรวจเล่ม (อัปเดต 1.4)

    อ่านเฉพาะหน้าต้นเล่ม แล้วชี้หน้าลงนามด้วยตัวเดียวกับ run_check (front_section_kind)
    หน้าต่างจึงเห็นหน้าเดียวกับที่ผลตรวจอ้าง ไม่ต้องรอตรวจทั้งเล่มเสร็จ
    คืน [{"index": ดัชนีหน้าในไฟล์, "label": เลขหน้าที่พิมพ์}]
    ช่องประธานหลักสูตร/คณบดี-ผู้อำนวยการ ให้เจ้าหน้าที่ดูจากภาพ (ข้อความที่อ่านได้มีเส้นประลายเซ็นปนจนอ่านไม่รู้เรื่อง)
    แผ่นสแกนตรงตำแหน่งหน้าลงนาม (scanned_signature_pages) ได้ "scanned": True ด้วย — ระบบอ่านไม่ได้
    แต่เจ้าหน้าที่ยังดูรายชื่อจากภาพได้ ผลตรวจแจ้งให้แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม
    """
    texts, sig, images, full = [], [], set(), set()
    with pdfplumber.open(pdf_path) as pdf:
        for i, pg in enumerate(pdf.pages[:limit]):
            texts.append(_page_text(pg))
            kind, _heading = front_section_kind(texts[-1])
            if kind == "signature":
                sig.append(i)
            try:
                if pg.images:
                    images.add(i)
                    if full_page_image(pg):
                        full.add(i)
            except Exception:
                pass
            try:
                pg.flush_cache()
            except Exception:
                pass
    scanned = scanned_signature_pages(texts, find_cover_page(texts), sig, images, full)
    # แผ่นสแกนที่ข้อความ OCR อ่านออกเป็นหน้าลงนาม ได้ "scanned" เหมือนแผ่นสแกนอื่น (อัปเดต 1.8.2) — ไม่นับซ้ำ
    # เลขหน้าจากชั้น OCR ของแผ่นภาพเต็มหน้าเชื่อไม่ได้ ("1i") จึงไม่แสดง
    return [{"index": i, "label": "" if i in scanned and i in full else _extract_page_label(texts[i]),
             **({"scanned": True} if i in scanned else {})}
            for i in sorted(set(sig) | set(scanned))]


# ขั้นที่ 1 ข้อใต้ช่อง (อัปเดต 1.24.1 — ดู PRECHECK_SEE_SUMMARY) · ต้องอยู่หลัง class Report
class _BoxProbeReport(Report):
    """Report เปล่าของขั้นที่ 1 — จดไว้ว่ามีข้อแดงที่ต่างแค่วรรณยุกต์ไหม (สีของข้อแบบนี้ขึ้นกับฟอนต์ของทั้งเล่ม ดู Report.add)"""

    def __init__(self):
        super().__init__()
        self.font_sensitive = False

    def marks_doubtful(self, marks_only, read_text=""):
        if marks_only and not self.marks_unreliable:
            self.font_sensitive = True
        return super().marks_doubtful(marks_only, read_text)


def _book_fonts_damaged(pdf_path):
    """ฟอนต์ของเล่มทำตัวอักษรเพี้ยนสักหน้าไหม — ค่าเดียวกับ rep.marks_unreliable ของ run_check (หยุดที่หน้าแรกที่เพี้ยน)"""
    with pdfplumber.open(pdf_path) as pdf:
        for pg in pdf.pages:
            text = _page_text(pg)
            try:
                if font_damage_score(pg, text):
                    return True
            except Exception:
                pass
            try:
                pg.flush_cache()
            except Exception:
                pass
    return False


def _signature_box_checks(rep, approved, sig_pages, pages, pdf_path, page_ref, doc_type=None, page_labels=None):
    """ข้อของหน้าลงนามที่ขั้นที่ 1 แสดงใต้ช่อง — run_check เรียกสองตัวนี้ (ตำแหน่งต่างกันในโค้ด ผลเท่ากัน)"""
    _report_exam_page_advisory_heading(rep, sig_pages, pages, page_ref,
                                       (approved or {}).get("doc_type") or doc_type)
    # อัปเดต 2.9: นักศึกษาอยู่ช่องขวา — ข้อเดียวกับรายงาน (หน้าฟอนต์เพี้ยนไม่ฟันธงเหมือน run_check) ขึ้นใต้กล่องของหน้าแรกที่ระบุ
    _report_student_slot(rep, pdf_path, sig_pages, pages, page_ref, signature_student_names(approved or {}, pages),
                         _signature_pages_font_damaged(pdf_path, sig_pages, pages))
    if approved:
        _check_signature_boxes(rep, approved, sig_pages, pages, pdf_path, page_ref, page_labels)


def _signature_pages_font_damaged(pdf_path, sig_pages, pages):
    """หน้าลงนามที่ฟอนต์ทำข้อความเพี้ยน (font_damage_score ตัวเดียวกับ run_check) — ใช้ในขั้นที่ 1 เท่านั้น"""
    out = set()
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for idx in list(sig_pages)[:2]:
                if 0 <= idx < min(len(pdf.pages), len(pages)):
                    try:
                        if font_damage_score(pdf.pages[idx], pages[idx]):
                            out.add(idx)
                    except Exception:
                        pass
    except Exception:
        pass
    return out


def signature_box_of(location, sig_pages):
    """ข้อในรายงานอยู่ชุดไหนของขั้นที่ 1 — ดูจากตำแหน่งของข้อ · '' = ไม่ใช่ข้อของชุดใด

    ตำแหน่งมี "ประธานหลักสูตร" = ช่องประธานหลักสูตร · "คณบดีคณะ" = ช่องคณบดี/ผู้อำนวยการ ·
    ข้ออื่นบนหน้าลงนาม 1 / 2 (ตารางรายชื่อ) = บฑ.1 / บฑ.2 ตามลำดับหน้า (signature_page_committee ตัวเดียวกับรายงาน)
    """
    location = location or ""
    if "ประธานหลักสูตร" in location:
        return "program_head"
    if "คณบดีคณะ" in location:
        return "faculty_head"
    for idx in list(sig_pages)[:2]:
        label = signature_page_position(sig_pages, idx)
        if label and (location == label or location.startswith(label + " ")):
            kind = signature_page_committee(sig_pages, idx)
            return kind if kind in ("advisory", "exam") else ""
    return ""


def precheck_finding_text(issue):
    """ข้อความ "พบ" แบบสั้นของข้อ — ตัดท่อนจุดต่างท้ายข้อความ (diff_tail) ออก"""
    found = str(issue.get("found") or "")
    tail = issue.get("diff_tail") or ""
    if tail and found.endswith(tail):
        found = found[:-len(tail)].rstrip()
    return found


def signature_box_items(rep, sig_pages):
    """{ชุด: [{"zone": "red"/"orange"/"yellow", "found": ข้อความพบแบบสั้น}, ...]} — แดงก่อน แล้วส้ม เหลือง"""
    out = {}
    for zone in ("RED", "ORANGE", "YELLOW"):
        for issue in rep.zones.get(zone) or []:
            box = signature_box_of(issue.get("location"), sig_pages)
            if box:
                out.setdefault(box, []).append({"zone": zone.lower(), "found": precheck_finding_text(issue)})
    return out


def signature_box_findings(pdf_path, approved, preview):
    """ข้อผิดของแต่ละชุดในขั้นที่ 1 (อัปเดต 1.24.1) — คำนวณก่อนผลตรวจทั้งเล่มเสร็จ ผลเท่ากับรายงาน

    หน้าลงนามจาก signature_preview (front_section_kind ตัวเดียวกับ run_check) · มีแผ่นสแกน = ไม่มีข้อ (ไม่ติ้กอยู่แล้ว)
    ข้อความหน้าใช้ _page_text ตัวเดียวกับ run_check (ใช้เฉพาะหน้าลงนาม) · สีของข้อแดงที่ต่างแค่วรรณยุกต์ขึ้นกับฟอนต์
    ของทั้งเล่ม จึงอ่านฟอนต์ทั้งเล่มเฉพาะเมื่อมีข้อแบบนี้ (_BoxProbeReport)
    ข้อยกเว้นเดียว: เล่มที่ผิดภาษาทั้งเล่ม run_check หยุดตรวจก่อนถึงหน้าลงนาม (FORM.BOOK_LANGUAGE) แต่ขั้นที่ 1 ยังแสดงข้อ
    """
    preview = list(preview or [])
    if not preview or any(p.get("scanned") for p in preview):
        return {}
    sig_pages = [p["index"] for p in preview]
    with pdfplumber.open(pdf_path) as pdf:
        last = min(max(sig_pages[:2]) + 1, len(pdf.pages))
        pages = [""] * last
        for idx in sig_pages[:2]:
            if 0 <= idx < last:
                pages[idx] = _page_text(pdf.pages[idx])
        # ชื่อนักศึกษาบนหน้าปก ใช้รู้จักช่องนักศึกษาที่ไม่มีป้ายเมื่อข้อมูลอนุมัติไม่มีชื่อ (อัปเดต 2.9 — signature_student_names)
        if not signature_student_names(approved):
            for idx in range(min(sig_pages[0], 10, last)):
                pages[idx] = _page_text(pdf.pages[idx])
    labels = {i: _extract_page_label(text) for i, text in enumerate(pages) if text}

    def page_ref(page_index):
        label = labels.get(page_index, "")
        return f"หน้า {label}" if label else f"หน้าไม่ระบุเลข (แผ่นที่ {page_index + 1} ของไฟล์)"

    rep = _BoxProbeReport()
    _signature_box_checks(rep, approved, sig_pages, pages, pdf_path, page_ref)
    if rep.font_sensitive and _book_fonts_damaged(pdf_path):
        rep = Report()
        rep.marks_unreliable = True
        _signature_box_checks(rep, approved, sig_pages, pages, pdf_path, page_ref)
    return signature_box_items(rep, sig_pages)


# ---------- ขั้นที่ 1: ระบบตอบเช็กลิสต์โครงสร้างหน้าลงนามข้อ (4) และ (7) ล่วงหน้า (อัปเดต 2.10) ----------
# พบ = "fail" · อ่านหน้าลงนามได้ครบและไม่พบ = "pass" · มีแผ่นสแกน / ฟอนต์เพี้ยน / อ่านข้อความไม่ได้ / อ่านช่องกรรมการไม่ได้
# = ไม่ตอบ (ไม่มีคีย์) · เป็นแค่ค่าเริ่มต้นของหน้า เจ้าหน้าที่แก้ได้ และคำตอบที่บันทึกแล้วไม่ถูกทับ (main.precheck_page)
# ข้อ (4) = ป้ายบทบาทใต้คุณวุฒิ (signature_role_labels) · ข้อ (7) = ตัวเดียวกับข้อแดงนักศึกษาอยู่ผิดช่อง (student_slot_pages)
SIGNATURE_AUTO_ITEMS = (4, 7)


def signature_layout_auto(pdf_path, approved, preview):
    """คำตอบที่ระบบเสนอ {"4": {"answer": "fail"|"pass", "pages": ["หน้าลงนาม 1", ...], "labels": [...]}, "7": {...}}

    ข้อที่ไม่ฟันธงไม่มีคีย์ · "labels" (ข้อ (4) ที่ไม่ผ่าน) = ป้ายที่พบ ไม่ซ้ำ เรียงตามที่พบ ให้เจ้าหน้าที่เช็กได้เร็ว ·
    เสนอ "ผ่าน" เฉพาะเมื่ออ่านครบทั้งสองหน้าลงนาม (หน้าลงนามหน้าเดียว / อ่านได้หน้าเดียว = ไม่เสนอ)
    """
    preview = list(preview or [])
    if not preview or any(p.get("scanned") for p in preview):
        return {}
    sig_pages = [p["index"] for p in preview][:2]
    roles, labels, bad = [], [], set()
    with pdfplumber.open(pdf_path) as pdf:
        last = min(max(sig_pages) + 1, len(pdf.pages))
        pages = [""] * last
        for idx in sig_pages:
            if 0 <= idx < last:
                pages[idx] = _page_text(pdf.pages[idx])
        if not signature_student_names(approved):
            for idx in range(min(sig_pages[0], 10, last)):
                pages[idx] = _page_text(pdf.pages[idx])
        names = signature_student_names(approved or {}, pages)
        for idx in sig_pages:
            if not 0 <= idx < last or not pages[idx] or _has_read_defect(pages[idx]):
                bad.add(idx)
                continue
            pg = pdf.pages[idx]
            try:
                damaged = bool(font_damage_score(pg, pages[idx]))
            except Exception:
                damaged = True
            members = signature_committee_slots(pg, names)[0]
            if damaged or not any(members.values()):
                bad.add(idx)
                continue
            found = signature_role_labels(pg, names)
            if found:
                roles.append(idx)
                for _order, label in found:
                    if label not in labels:
                        labels.append(label)
    # ข้อ (7) ข้ามหน้าที่อ่านไม่ได้แบบเดียวกับข้อแดงในขั้นที่ 1 (_signature_box_checks) · พบบนหน้าที่อ่านได้ = ไม่ผ่านอยู่ดี
    hits = {4: roles, 7: student_slot_pages(pdf_path, sig_pages, pages, names, bad)}
    out = {}
    for item, found in hits.items():
        if found:
            out[str(item)] = {"answer": "fail", "pages": [signature_page_position(sig_pages, i) for i in found],
                              **({"labels": labels} if item == 4 else {})}
        elif not bad and len(sig_pages) == 2:
            out[str(item)] = {"answer": "pass", "pages": [signature_page_position(sig_pages, i) for i in sig_pages]}
    return out


_ROMAN_FRONT_LABELS = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")


def signature_tab_labels(pages, program_language):
    """ป้ายปุ่มสลับหน้าลงนามในขั้นที่ 1 — "หน้าลงนาม 1 (ก)" / "หน้าลงนาม 1 (i)" ตามภาษาเล่ม

    เจ้าของสั่ง (20 ต.ค. 2569): "ปรับเป็นช่องเดียว แต่กดเปลี่ยนหน้า หน้าลงนาม 1 (ก) หน้าลงนาม 2 (ข)
    เปลี่ยนไปตามภาษาของเล่ม" · หน้าลงนามคือหน้าแรก ๆ ของส่วนนำ (ปกไม่มีเลขหน้า) หน้าที่ k จึงได้เลขที่ k
    ของชนิดเลขหน้าตามภาษาเล่ม (_expected_front_label_style) · ไม่รู้ภาษาเล่ม = ใช้เลขหน้าที่พิมพ์ในเล่ม
    ไม่มีทั้งสองอย่าง = ไม่มีวงเล็บ
    """
    style = _expected_front_label_style(program_language)
    letters = (_THAI_PAGE_LETTERS if style == "thai" else
               _ROMAN_FRONT_LABELS if style == "roman" else ())
    out = []
    for k, page in enumerate(pages or [], start=1):
        label = letters[k - 1] if k <= len(letters) else (page.get("label") or "")
        out.append(f"หน้าลงนาม {k} ({label})" if label else f"หน้าลงนาม {k}")
    return out


def render_page_png(pdf_path, index, resolution=220):
    """ภาพหน้าเดียวของเล่มเป็น PNG (bytes) — ใช้แสดงหน้าลงนามในหน้าต่างตรวจก่อนตรวจเล่ม

    วาดทีละภาพเท่านั้น (_RENDER_LOCK) — ตัววาด (pdfium ใต้ pdfplumber.to_image) ใช้พร้อมกันหลายเธรดไม่ได้
    หน้าต่างขอภาพหน้าลงนามสองภาพพร้อมกัน ทดสอบจริงแล้วระบบดับทั้งระบบ (exit 0x80000003)
    """
    import io
    with _RENDER_LOCK, pdfplumber.open(pdf_path) as pdf:
        buf = io.BytesIO()
        pdf.pages[index].to_image(resolution=resolution).save(buf, format="PNG")
        return buf.getvalue()


_RENDER_LOCK = threading.Lock()


def check_result(rep, context=None, not_checked=NOT_CHECKED):
    """ผลตรวจหนึ่งชุด — **ทุกทางออกของ run_check ต้องผ่านฟังก์ชันนี้**

    หน้ารายงานอ่านคีย์ชุดนี้ครบทุกตัวเสมอ ทางออกไหนตกคีย์ไปหน้ารายงานพัง 500
    โดยตัวตรวจเองไม่มีอะไรฟ้องเลย เจอจริงตอนใช้งาน: ด่าน "ภาษาของเล่มไม่ตรงกับที่
    อนุมัติ" คืน dict ที่คัดลอกคีย์มาจาก result ตัวหลัก แต่ result ตัวหลักเติม
    plain_summary ทีหลัง (นอก dict literal) คีย์นั้นจึงหายไป แล้ว report.html พังที่
    {{ report.plain_summary | tojson }} — เล่มที่ภาษาไม่ตรงเปิดรายงานไม่ได้เลย

    ต้องเรียงข้อและจัดหมวดที่นี่ด้วย ไม่ใช่ให้ผู้เรียกทำเอง ด้วยเหตุผลเดียวกัน

    context["front_label_style"] = ชนิดเลขหน้าส่วนนำตามภาษาเล่ม ใช้เลือกเลขหน้าลงนาม
    ในถ้อยคำปุ่มเจ้าหน้าที่ (ดู staff_text_for_book) ทั้งทะเบียนที่ส่งให้หน้ารายงาน
    และข้อความสรุปที่สร้างใหม่ทุกครั้งที่กด
    """
    for zone in rep.zones:
        for issue in rep.zones[zone]:
            issue["category"] = classify(issue)
            issue["section"] = summary_section(issue)
        # เรียงตามลำดับที่เจ้าหน้าที่ไล่แก้เล่มจริง (ส่วนประกอบตามลำดับ แล้วเลขหน้า)
        rep.zones[zone].sort(key=issue_sort_key)
    result = {
        "context": dict(context or {}),
        "verdict": rep.verdict(),
        "summary": {z.lower(): len(v) for z, v in rep.zones.items()},
        "issues_by_zone": rep.zones,
        "info": rep.info,
        "human_checklist": rep.human_checklist,
        "not_checked": not_checked,
        "verification": rep.verification,
        # หน้ารายงานจัดกลุ่มการ์ดตามลำดับนี้ (Jinja groupby เรียงตามตัวอักษร ใช้ไม่ได้)
        "section_order": SUMMARY_SECTION_ORDER,
        # ส่งไปทั้งก้อนเพื่อให้หน้ารายงานสร้างปุ่มเอง และใช้ถ้อยคำอังกฤษชุดเดียวกัน
        # ตอนสลับภาษา — ไม่ใช่ให้หน้าเว็บเก็บถ้อยคำของตัวเองแล้วหลุดจากฝั่งเซิร์ฟเวอร์
        "staff_findings": staff_checks_for_book((context or {}).get("front_label_style")),
    }
    result["plain_summary"] = plain_summary(result)
    # หน้าเว็บกันไว้ก่อนยิงด้วยค่านี้ ต้องมาจากฝั่งเซิร์ฟเวอร์ชุดเดียวกับที่ตรวจซ้ำตอนบันทึก
    # ไม่ใช่ให้หน้าเว็บไล่ชื่อหัวข้อเอง (สองฝั่งจะหลุดจากกันเมื่อกฎเปลี่ยน)
    for check in result["staff_findings"]:
        check["blocks_save"] = staff_check_blocks_save(result, check)
    return result


def run_check(pdf_path, approved, chapters_mode="strict", progress=None,
              skip_identity_check=False, turnitin=None):
    """skip_identity_check=True ปิดด่าน "ไฟล์ eThesis กับเล่มคนละคน"

    ใช้เฉพาะเครื่องมือตรวจคำแปล (check_i18n --corpus) ที่จงใจจับคู่ข้อมูลอ้างอิง
    สมมติกับเล่มไหนก็ได้ เพื่อให้ทุกข้อความของระบบถูกสร้างออกมาให้ตรวจคำแปล
    """
    def _p(msg):
        if progress:
            try:
                progress(msg)
            except Exception:
                pass

    # ข้อมูลอนุมัติเข้าระบบทางนี้ทางเดียว (ไฟล์ eThesis หรือที่เจ้าหน้าที่พิมพ์/วางในฟอร์ม) คนเขียนสระอำได้
    # หลายแบบ (ำ · ํา · นํ้า) จึงรวมเป็น ำ ที่นี่ ให้ตรงกับข้อความที่อ่านจากเล่มเสมอ
    approved = fold_sara_am_in(approved)
    rep = Report()
    if not str(pdf_path).lower().endswith(".pdf"):
        rep.add("ORANGE", "-", Path(pdf_path).name, "ไม่ใช่ไฟล์ PDF", "ระบบตรวจ PDF เท่านั้น", "ส่งไฟล์ PDF")
        return check_result(rep)

    # ไฟล์ Turnitin อ่านไว้ตั้งแต่ตอนอัปโหลด (main /check) ส่งมาแค่ตัวเลข ไม่เกี่ยวกับตัวเล่ม
    _report_turnitin(rep, turnitin)

    _p("เปิดไฟล์ PDF")
    pages = []
    header_words = []    # คำในแถบหัวกระดาษต่อหน้า — ตัดสินทีหลังเมื่อรู้ว่าหน้าไหนเป็นส่วนนำ
    font_damaged = []          # ดัชนีหน้าที่ฟอนต์ในไฟล์ทำให้อ่านข้อความเพี้ยน
    # หน้าที่มีภาพ — แยกหน้าลงนามที่สแกนมาออกจาก "ไม่พบหน้าลงนาม" และเรียกหน้าที่มีแค่เลขหน้ากับภาพว่า
    # หน้ารูปภาพ/สแกน ไม่ใช่หน้าว่าง (อัปเดต 1.6.1 — เล่มจริงมีภาคผนวกเป็นภาพ 89 หน้า)
    image_pages = set()
    full_image_pages = set()   # แผ่นภาพเต็มหน้า (full_page_image) — หน้าลงนามสแกนที่มีชั้นข้อความ OCR (อัปเดต 1.8.2)
    empty_pages = set()        # หน้าว่างจริง — ข้อ PAGE.EMPTY (อัปเดต 1.7)
    edge_numbered = set()      # หน้าที่แถบหัว/ท้ายกระดาษมีสิ่งที่อาจเป็นเลขหน้า (edge_page_number_hint อัปเดต 1.8)
    rotated_labels = {}        # เลขหน้าที่พิมพ์เป็นอักษรหมุน (rotated_page_label อัปเดต 1.8)
    number_spots = {}          # ตำแหน่งเลขหน้าต่อหน้า (page_number_spot อัปเดต 2.4 PAGE.NUMBER_POSITION)
    mid_page_labels = set()    # หน้าที่เลขซึ่งอ่านได้อยู่กลางหน้า ไม่ใช่ขอบบน/ล่าง (label_word_mid_page อัปเดต 2.7.1)
    footers = []               # ข้อความในแถบท้ายกระดาษต่อหน้า — ข้อ PAGE.FOOTER_TEXT (อัปเดต 1.11)
    drawn_pages = set()        # หน้าส่วนนำที่ข้อความเป็นเส้นวาด ไม่ใช่ตัวอักษร (drawn_text_page อัปเดต 1.12.2)
    table_chapter_cells = {}   # ดัชนีหน้า → เลขบทที่ "บทที่ N" เป็นเซลล์ตาราง ไม่ใช่หัวบท (chapter_lines_far_right อัปเดต 1.12.3)
    # หัวกระดาษแบบแถบ 8% ตายตัวของแผ่นที่อาจเป็นหน้าปก (find_cover_page ดู 10 แผ่นแรก · อัปเดต 1.15)
    fixed_band_headers = {}
    # หัวกระดาษที่ตัดคำที่ถูกกล่องขาววาดทับซ่อนไว้ ของแผ่นที่อาจเป็นหน้าปก (hidden_header_words อัปเดต 2.4.2)
    visible_cover_headers = {}
    chapter_rows = {}          # ดัชนีหน้า → (แถวข้อความ, ขอบล่างแถบหัวกระดาษ) ของหน้าที่มี "บทที่/CHAPTER" (อัปเดต 1.17)
    number_line_heads = {}     # ดัชนีหน้า → {เลขบท: ข้อความ} ของบรรทัด "บทที่ N" ที่หน้าตาเป็นหัวบท (styled_number_lines อัปเดต 1.17.1)
    one_line_heads = {}        # ดัชนีหน้า → {เลขบท: ข้อความบรรทัด} ของหัวบทบรรทัดเดียวที่หน้าตาเป็นหัวบท (styled_one_line_chapters อัปเดต 1.15)
    one_line_left = {}         # ดัชนีหน้า → {เลขบท} ที่หัวบทบรรทัดเดียวชิดซ้าย ไม่อยู่กึ่งกลาง (อัปเดต 1.19.1)
    with pdfplumber.open(pdf_path) as _pdf:
        n = len(_pdf.pages)
        if n == 0:
            rep.add("ORANGE", "-", Path(pdf_path).name, "ไฟล์ PDF ไม่มีหน้าเอกสาร",
                    "ต้องเป็น PDF ที่มีเนื้อหาอย่างน้อย 1 หน้า", "สร้างไฟล์ PDF ใหม่แล้วลองอีกครั้ง")
            return check_result(rep, {"n_pages": 0})
        for _i, _pg in enumerate(_pdf.pages):
            if _i % 5 == 0 or _i == n - 1:
                _p(f"อ่านข้อความแบบละเอียด (หน้า {_i+1}/{n})")
            pages.append(_page_text(_pg))
            try:
                if font_damage_score(_pg, pages[-1]):
                    font_damaged.append(_i)
            except Exception:
                pass
            try:
                if _pg.images:
                    image_pages.add(_i)
                    if _i < 20 and full_page_image(_pg):      # ใช้เฉพาะตำแหน่งหน้าลงนามต้นเล่ม
                        full_image_pages.add(_i)
            except Exception:
                pass
            try:
                # หน้าว่างจริง (อัปเดต 1.7): ไม่มีข้อความ รูป เส้นหรือกราฟิก — ไม่มีเลขหน้าด้วยเพราะเลขหน้าก็เป็นข้อความ
                if not (pages[-1] or "").strip() and not (
                        _pg.chars or _pg.images or _pg.lines or _pg.rects or _pg.curves):
                    empty_pages.add(_i)
            except Exception:
                pass
            try:
                if _i < 20 and drawn_text_page(len(_pg.chars), len(_pg.curves)):
                    drawn_pages.add(_i)
            except Exception:
                pass
            _words = []                        # อ่านไม่ได้ = ไม่ใช้คำของแผ่นก่อน (hidden_header_words ด้านล่าง)
            try:
                _words = page_words(_pg)       # ช่องว่างที่วาดทับตัวเลขของเลขหน้าไม่นับ (อัปเดต 2.7.1)
                header_words.append(header_tokens(_pg, words=_words))
                if _i < 10:
                    fixed_band_headers[_i] = header_tokens(_pg, words=_words, widen=False)
                footers.append(footer_lines(_words, float(_pg.height or 0)))
                if edge_page_number_hint(_words, float(_pg.width or 0), float(_pg.height or 0)):
                    edge_numbered.add(_i)
                _rotated = rotated_page_label(_words, float(_pg.width or 0), float(_pg.height or 0))
                if _rotated:
                    rotated_labels[_i] = _rotated
                number_spots[_i] = page_number_spot(_words, float(_pg.width or 0), float(_pg.height or 0),
                                                    _extract_page_label(pages[-1]))
                if label_word_mid_page(_words, float(_pg.width or 0), float(_pg.height or 0),
                                       _extract_page_label(pages[-1])):
                    mid_page_labels.add(_i)
                _cells = chapter_lines_far_right(_words)
                if _cells:
                    table_chapter_cells[_i] = _cells
                if any(_chapter_match(line) is not None for line in pages[-1].splitlines()):
                    _numbers = styled_number_lines(_words, _pg.chars)
                    if _numbers:
                        number_line_heads[_i] = _numbers
                if any(one_line_chapter(line) for line in pages[-1].splitlines()):
                    _left = set()
                    _heads = styled_one_line_chapters(_words, _pg.chars, left_aligned=_left)
                    if _heads:
                        one_line_heads[_i] = _heads
                    if _left:
                        one_line_left[_i] = _left
                _normed = norm(pages[-1])
                if "บทท" in _normed or "CHAPTER" in _normed:
                    chapter_rows[_i] = chapter_page_rows(_pg.extract_words(extra_attrs=["non_stroking_color"]),
                                                         float(_pg.height or 0))
            except Exception:
                header_words.append([])
                del footers[_i:]
                footers.append([])
                edge_numbered.add(_i)          # อ่านแถบขอบไม่ได้ = ไม่ฟันธงว่าไม่มีเลขหน้า
            if _i < 10:
                try:
                    _hidden = hidden_header_words(_pg, _words)
                    if _hidden:
                        _visible = [w for w in _words if not any(w is h for h in _hidden)]
                        visible_cover_headers[_i] = (header_tokens(_pg, words=_visible),
                                                     header_tokens(_pg, words=_visible, widen=False))
                except Exception:
                    visible_cover_headers.pop(_i, None)    # อ่านลำดับการวาดไม่ได้ = ถือว่ามองเห็น (ผลเดิม)
            try:
                _pg.flush_cache()
            except Exception:
                pass
    # ฟอนต์ที่ทำตัวอักษรเพี้ยนหน้าหนึ่งก็ใช้ทั้งเล่ม — ตัวสะกดระดับวรรณยุกต์/สระของเล่มนี้เชื่อไม่ได้ (ดู Report.add)
    rep.marks_unreliable = bool(font_damaged)

    # คำว่า CHAPTER สะกดผิด (อัปเดต 2.8) — เขียนบรรทัดใหม่เป็น CHAPTER ก่อนกฎอื่นทุกข้อ แล้วอ่านหัวบทจากคำของหน้านั้นใหม่
    chapter_word = find_chapter_word_spelling(pages)
    if chapter_word:
        try:
            with pdfplumber.open(pdf_path) as _pdf:
                for _i, _spellings in sorted(chapter_word["fixed_pages"].items()):
                    try:                   # ทีละหน้า ทีละตัวอ่าน — ล้มที่ไหน ตัวที่ยังไม่ได้อ่านใช้ของเดิม หน้าอื่นอ่านต่อ
                        _pg = _pdf.pages[_i]
                        _words = fix_chapter_words(page_words(_pg), _spellings)
                        _colour = fix_chapter_words(_pg.extract_words(extra_attrs=["non_stroking_color"]), _spellings)
                        for _what, _value in chapter_page_reads(_pg, pages[_i], _words, _colour):
                            if _what == "heads":
                                _value, _left = _value
                                for _store, _got in ((one_line_heads, _value), (one_line_left, _left)):
                                    _store.pop(_i, None)
                                    if _got:
                                        _store[_i] = _got
                            elif _what == "rows":
                                chapter_rows[_i] = _value
                            else:
                                _store = table_chapter_cells if _what == "cells" else number_line_heads
                                _store.pop(_i, None)
                                if _value:
                                    _store[_i] = _value
                    except Exception:
                        pass
        except Exception:
            pass                       # เปิดไฟล์ซ้ำไม่ได้ = ใช้ของเดิม (ข้อความหน้าเขียนใหม่แล้ว)

    all_norm = norm("\n".join(pages))
    doc_type = next((t for t, ms in TYPE_MARKERS.items()
                     if any(norm(m) in all_norm for m in ms)), None)

    # ---------- แผนที่ section ส่วนนำ (จากหัวเรื่องบนหน้าเท่านั้น) ----------
    _p("ระบุตำแหน่ง section ส่วนนำ")
    front_limit = front_scan_limit(pages)          # อัปเดต 2.4.1: ถึงแผ่นก่อนบทที่ 1 (ไม่น้อยกว่า 20 แผ่นเดิม)
    # หัวข้อสารบัญ/สารบัญตาราง/สารบัญรูปภาพที่ค้างท้ายหน้า ย้ายไปหน้ารายการก่อนจำแนกหน้า (อัปเดต 1.26) — ส้มรายหัวข้อหลังรู้เลขหน้า
    stranded_headings = move_stranded_front_headings(pages, front_limit)
    sig_pages, abs_th_pages, abs_en_pages, ack_pages, toc_pages, list_pages = [], [], [], [], [], []
    toc_heading_wrong = []      # (ดัชนีหน้า, หัวข้อที่เล่มพิมพ์) เมื่อไม่ใช่ TABLE OF CONTENTS
    list_heading_typos = []     # (ดัชนีหน้า, หัวข้อที่เล่มพิมพ์, หัวข้อตาม template) หน้า LIST OF … เอกพจน์ (1.25)
    for i in range(front_limit):
        kind, heading = front_section_kind(pages[i])
        if kind == "signature":
            sig_pages.append(i)
        elif kind == "abstract_th":
            abs_th_pages.append(i)
        elif kind == "abstract_en":
            abs_en_pages.append(i)
        elif kind == "ack":
            ack_pages.append(i)
        elif kind == "toc":
            toc_pages.append(i)
            # ถ้อยคำผิดคือปัญหาเดียว ไม่ใช่ปัญหาละหน้า — หน้าต่อของสารบัญที่เขียน
            # "CONTENTS (ต่อ)" ต้องไม่ถูกฟ้องซ้ำอีกข้อ จึงฟ้องเฉพาะหน้าแรกของสารบัญ
            if norm(without_continuation(heading)) in N_TOC_WRONG and not toc_pages[:-1]:
                toc_heading_wrong.append((i, heading))
        elif kind == "list":
            list_pages.append(i)
            # หัวข้อเอกพจน์ (อัปเดต 1.25) — ส้มรอยืนยัน แบบหัวข้อ LIST OF … ในสารบัญสะกดผิด (1.21.2) · หน้านี้ยังนับเป็น
            # หน้ารายการ (ลำดับส่วนนำ เลขหน้าในสารบัญ) เหมือนหัวข้อที่สะกดถูก
            _canonical = LIST_HEADING_SINGULAR.get(norm(_strip_toc_page_number(heading)))
            if _canonical:
                list_heading_typos.append((i, _strip_toc_page_number(heading).strip(), _canonical))

    abs_th_idx = abs_th_pages[0] if abs_th_pages else None
    abs_en_idx = abs_en_pages[0] if abs_en_pages else None
    has_th_abs, has_en_abs = abs_th_idx is not None, abs_en_idx is not None

    # ไฟล์ eThesis เป็นของนักศึกษาคนเดียวกับเล่มไหม — ใช้ภายในเท่านั้น ไม่มีการ์ดแล้ว
    # (เจ้าหน้าที่สั่ง ก.ย. 2569: เลือกไฟล์ผิดคนก็ตรวจผิด ให้เจ้าหน้าที่ตรวจใหม่เอง)
    # ยังต้องรู้ไว้กันข้อสรุปที่ "หยุดตรวจทั้งเล่ม" หรือ "เดาโครงเล่ม" จากข้อมูลของคนอื่น
    # คือด่านภาษาของเล่ม ผังบท และชนิดเลขหน้าส่วนนำ ส่วนการเทียบข้อมูลอนุมัติทำตามปกติ
    same_student, _checked, _found = (
        ethesis_matches_book(approved, pages)
        if approved and not skip_identity_check else (True, [], []))
    # ภาษาของเล่มตามข้อมูลอนุมัติ ใช้ได้เฉพาะเมื่อไฟล์ eThesis เป็นของคนเดียวกับเล่ม
    # ถ้อยคำในรายงานต้องเป็นภาษาของเล่ม — เจ้าหน้าที่สั่ง (ก.ย. 2569) "เล่มไทยควรใช้คำไทย"
    book_wording_language = (approved or {}).get("program_language", "") if same_student else ""
    # ชนิดเลขหน้าส่วนนำตามภาษาเล่ม (ก ข ค / i ii iii) — ใช้ทั้งกฎเลขหน้าและถ้อยคำปุ่มเจ้าหน้าที่
    front_label_style = _expected_front_label_style(book_wording_language)
    # ---------- ภาษาของเล่มต้องตรงกับที่ได้รับอนุมัติ ----------
    # ต้องมาก่อน rep.add ตัวแรก เพราะเมื่อเล่มทำผิดภาษา กฎอื่นแทบทุกข้อจะฟ้องพร้อมกัน
    # หมด (ข้อความบังคับบนปก ประโยค template หน้าลงนาม ชนิดเลขหน้า ชื่อบททุกบท)
    # วัดกับเล่มจริง: เล่มไทยที่จับคู่กับข้อมูล "เล่มอังกฤษ" ได้แดง 24 ข้อ โดยไม่มีข้อไหน
    # บอกสาเหตุจริงเลย และบางข้ออ่านแล้วสับสน เช่นยกชื่อเรื่องมาอ้างว่าเป็นชื่อนักศึกษา
    cover_idx = find_cover_page(pages)
    cover_text = pages[cover_idx] if pages else ""
    # หัวข้อส่วนที่ใกล้ชื่อตาม template (อัปเดต 2.6 เจ้าของอนุมัติ 27 ธ.ค. 2569) — เฉพาะส่วนที่กำลังจะถูกแจ้งว่าไม่พบ ·
    # หน้าที่พบนับเป็นส่วนนั้นทุกกฎ (เขียนบรรทัดหัวข้อใน pages ใหม่) แจ้งส้มข้อเดียวหลังข้อหัวข้อสารบัญ (_report_near_headings)
    near_headings = find_near_headings(
        pages, front_limit,
        near_heading_wanted(ack_pages, abs_th_pages, abs_en_pages, toc_pages,
                            (approved or {}).get("program_language", ""), pages),
        book_wording_language, cover_idx)
    _near_lists = {"ack": ack_pages, "abstract_th": abs_th_pages, "abstract_en": abs_en_pages, "toc": toc_pages}
    for _near in near_headings:
        if _near.kind in _near_lists:
            _near_lists[_near.kind][:] = sorted(_near_lists[_near.kind] + list(_near.pages))
    # หัวข้อหน้ารายการที่ใกล้ชื่อตาม template (อัปเดต 2.7.1) — นับเป็นหน้ารายการ และแจ้งส้มแบบหัวข้อเอกพจน์ (list_heading_typos)
    for _list_at, _printed, _canonical in find_near_list_headings(
            pages, front_limit, toc_pages, list_pages, sig_pages + abs_th_pages + abs_en_pages + ack_pages, cover_idx):
        list_pages[:] = sorted(set(list_pages) | set(_list_at))
        list_heading_typos.append((_list_at[0], _printed, _canonical))
    abs_th_idx = abs_th_pages[0] if abs_th_pages else None
    abs_en_idx = abs_en_pages[0] if abs_en_pages else None
    has_th_abs, has_en_abs = abs_th_idx is not None, abs_en_idx is not None
    scanned_sig = scanned_signature_pages(pages, cover_idx, sig_pages, image_pages, full_image_pages)
    # แผ่นสแกนที่ชั้นข้อความ OCR อ่านออกเป็นหน้าลงนาม ไม่ตรวจเป็นหน้าลงนามที่อ่านได้ — แจ้งข้อเดียวว่าเป็นไฟล์สแกน
    # เหมือนแผ่นสแกนอื่น (อัปเดต 1.8.2) ข้อความ OCR เพี้ยนจะฟ้องชื่อ/กรรมการผิดทั้งหน้า
    sig_pages[:] = [i for i in sig_pages if i not in scanned_sig]
    want_language = (approved_book_language(approved)
                     if approved and same_student and not skip_identity_check else "")
    if want_language:
        language_signals = book_language_signals(pages, cover_idx, doc_type)
        found_language = book_language(language_signals)
        want_name = LANGUAGE_NAME[want_language]
        other_name = LANGUAGE_NAME["en" if want_language == "thai" else "thai"]
        must_be = (f'ภาษาที่ได้รับอนุมัติคือ "{want_name}" '
                   f'ต้องดำเนินการจัดทำเล่มเป็น "{want_name}"')
        wrong_parts = [BOOK_LANGUAGE_PARTS[key]
                       for key in ("cover", "signature", "chapter")
                       if language_signals[key] and language_signals[key] != want_language]
        for where, status, detail in book_language_rows(want_language, language_signals):
            rep.add_verification("ภาษาที่เขียน", where, status, detail)
        if found_language and found_language != want_language:
            # ทั้งเล่มผิดภาษา — เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้หยุดตรวจส่วนอื่นทั้งหมด
            # แล้วแจ้งจุดผิดข้อเดียว
            rep.add("RED", "front_matter", "ทั้งเล่ม",
                    "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ "
                    f"เล่มที่ส่งมาจัดทำเป็น{LANGUAGE_NAME[found_language]}",
                    must_be,
                    "ตรวจว่าช่องหลักสูตรบนหน้าอัปโหลดถูกต้องหรือไม่ "
                    "ถ้าถูกต้องแล้วจึงส่งกลับให้นักศึกษาจัดทำเล่มใหม่",
                    "FORM.BOOK_LANGUAGE")
            return check_result(
                rep,
                {"document_type": doc_type, "option": None,
                 "chapters_mode": chapters_mode, "n_pages": n,
                 "approved_data": bool(approved), "front_label_style": front_label_style,
                 "committees": committee_names_by_kind(approved)},
                (BOOK_LANGUAGE_STOPPED,) + tuple(NOT_CHECKED))
        if wrong_parts:
            # สัญญาณขัดกันเอง (เช่น ปกอังกฤษ แต่หัวบทเป็น "บทที่ 1") ตัดสินภาษาทั้งเล่ม
            # ไม่ได้ จึงไม่หยุดตรวจ แต่บางส่วนคนละภาษากับที่อนุมัติแน่นอน ต้องฟ้อง
            rep.add("RED", "front_matter", "ทั้งเล่ม",
                    "ภาษาในไฟล์รูปเล่มไม่ตรงกับที่ได้รับอนุมัติ "
                    f"ส่วนที่จัดทำเป็น{other_name}คือ {_join_and(wrong_parts)}",
                    must_be,
                    "ตรวจว่าช่องหลักสูตรบนหน้าอัปโหลดถูกต้องหรือไม่ "
                    "ถ้าถูกต้องแล้วจึงส่งกลับให้นักศึกษาจัดทำเล่มใหม่",
                    "FORM.BOOK_LANGUAGE")

    if not ack_pages:
        rep.add("RED", "front_matter", "ส่วนนำ", "ไม่พบกิตติกรรมประกาศ",
                "ส่วนนำต้องมีกิตติกรรมประกาศ", "เพิ่มกิตติกรรมประกาศก่อนบทคัดย่อ",
                "FRONT.ORDER")

    # ---------- เลขหน้า ----------
    _p("ตรวจเลขหน้าและความต่อเนื่อง")
    page_labels = {i: label for i, text in enumerate(pages)
                   if (label := _extract_page_label(text))}
    drop_unlikely_last_line_labels(page_labels, pages, mid_page_labels, len(pages))   # อัปเดต 2.7.1
    merge_rotated_labels(page_labels, rotated_labels, edge_numbered)
    drop_hidden_cover_header(header_words, fixed_band_headers, visible_cover_headers, cover_idx)
    drop_cover_non_header_label(page_labels, header_words, cover_idx)
    printed = {i: int(label) for i, label in page_labels.items() if label.isdigit()}

    def page_ref(page_index):
        """ตำแหน่งที่เจ้าหน้าที่เปิดไปดูได้จริง

        ถ้าอ่านเลขหน้าที่พิมพ์ในเล่มไม่ได้ ห้ามเดาเลขจากลำดับหน้าใน PDF เพราะจะกลาย
        เป็นการรายงานเลขที่ไม่มีอยู่จริง แต่ต้องบอก "แผ่นที่เท่าไรของไฟล์" กำกับไว้
        ไม่งั้นเจ้าหน้าที่หาหน้านั้นไม่เจอ แล้วข้อนั้นก็ตรวจต่อไม่ได้ทั้งข้อ
        """
        label = page_labels.get(page_index, "")
        if label:
            return f"หน้า {label}"
        return f"หน้าไม่ระบุเลข (แผ่นที่ {page_index + 1} ของไฟล์)"

    def order_ref(page_index):
        """ตำแหน่งสำหรับกฎ "ลำดับ" — ต้องเป็นแผ่นในไฟล์ ไม่ใช่เลขหน้าที่พิมพ์

        กฎลำดับพูดถึงลำดับจริงในไฟล์ ส่วนเลขหน้าที่พิมพ์เป็นสิ่งที่เล่มผิดลำดับมัก
        พิมพ์มาผิดอยู่แล้ว ถ้ารายงานด้วยเลขที่พิมพ์ เล่มที่รวมไฟล์สลับกันโดยไม่ได้
        ใส่เลขใหม่จะได้ข้อความที่ดูขัดกับตัวเอง เช่น
            "ภาคผนวก (หน้า 60) แล้ว รายการอ้างอิง (หน้า 52)"
        ซึ่งอ่านแล้วเหมือนระบบเรียงผิดเอง ทั้งที่ระบบเรียงตามไฟล์ถูกแล้ว
        แผ่นที่ของไฟล์มีเสมอ ไม่ซ้ำ และเป็นตัวที่เจ้าหน้าที่ใช้เปิดไปดูใน PDF จริง
        """
        return f"แผ่นที่ {page_index + 1} ของไฟล์"

    # ---------- หัวข้อส่วนนำค้างท้ายหน้า (อัปเดต 1.26 เจ้าของ 4 ธ.ค. 2569 "Orange") ----------
    for _held_at, _list_at, _held in stranded_headings:
        rep.add(HEADING_NEW_PAGE_ZONE, "front_matter", f"{_held} ({page_ref(_list_at)})",
                f'หัวข้อ "{_held}" อยู่ท้าย{page_ref(_held_at)} แต่รายการเริ่ม{page_ref(_list_at)}',
                "หัวข้อต้องขึ้นหน้าใหม่ อยู่บนหน้าเดียวกับรายการ",
                f'แทรกตัวแบ่งหน้าก่อนหัวข้อ "{_held}" ให้หัวข้อขึ้นไปอยู่บนสุดของ{page_ref(_list_at)}',
                "FRONT.HEADING_NEW_PAGE")

    # ---------- หน้าปกต้องเป็นแผ่นแรก ----------
    # (cover_idx / cover_text หาไว้ตั้งแต่ก่อนด่านภาษาของเล่มแล้ว)
    if cover_idx > 0:
        rep.add("RED", "front_matter", "หน้าปก",
                f"หน้าปกอยู่{order_ref(cover_idx)} ไม่ใช่แผ่นแรก",
                "หน้าปกต้องเป็นแผ่นแรกของไฟล์",
                "ลบหน้าที่อยู่ก่อนหน้าปกออก หรือย้ายหน้าปกขึ้นเป็นแผ่นแรก",
                "FRONT.COVER_FIRST")

    # หน้าปกต้องไม่มีเลขหน้า — ข้อเดียวที่หน้าปก ไม่นับเลขบนปกในลำดับเลขหน้าอารบิก/หัวกระดาษส่วนนำ (อัปเดต 1.6.1)
    cover_label = cover_page_label(page_labels, header_words, cover_idx)
    _report_cover_page_label(rep, cover_label)
    # เลขหน้าต้องอยู่มุมขวาบน (อัปเดต 2.4) — ไม่ตัดสินหน้าปกและหน้าตารางแนวนอนที่เลขหน้าเป็นอักษรหมุน
    _report_page_number_position(rep, *page_number_position_pages(number_spots, page_labels, cover_idx,
                                                                  skip=set(rotated_labels)), page_labels)
    seq = sorted((i, v) for i, v in printed.items() if not (cover_label and i == cover_idx))
    arabic_sequence_ok = bool(seq) and seq[0][1] == 1 and all(
        seq[k][1] == seq[k - 1][1] + 1 for k in range(1, len(seq))
    )
    # เลขแรกเป็น 2 เพราะหน้าแรกของบทที่ 1 ไม่มีเลข = ข้อหน้าแรกของบทแจ้งแทน (อัปเดต 2.11.1)
    _first_label_held = None
    if BODY_RULES['check_page_sequence'] and first_label_after_unnumbered_chapter_one(
            seq, first_chapter_page(pages, FRONT_SCAN_MAX), page_labels, pages, edge_numbered, empty_pages):
        _first_label_held = (page_ref(seq[0][0]), seq[0][1])
    if BODY_RULES['check_page_sequence']:
        if seq and seq[0][1] != 1 and not _first_label_held:
            rep.add("RED", "body", page_ref(seq[0][0]), f"เลขหน้าอารบิกแรกที่พบคือ {seq[0][1]}",
                    "เลขหน้าอารบิกต้องเริ่มที่ 1 ณ บทที่ 1", "แก้การตั้งเลขหน้า", "PAGE.NUMBERING")
        # หน้าที่คั่นอยู่แต่อ่านเลขไม่ได้ ยังนับเป็นหน้าของเล่ม — 71, (อ่านไม่ออก), 73 ต่อเนื่องแล้ว ·
        # หน้าว่างจริงไม่นับ (อัปเดต 1.7) · อัปเดต 1.8 (เจ้าของสั่ง 28 ต.ค. 2569): สีเหลือง ข้อเดียวของส่วนนี้แบบส่วนนำ
        # ตำแหน่งคือหน้าแรกที่พบ — เดิมส้มข้อละจุด เล่มจริงที่อ่านเลขหน้าแนวนอนผิดได้ 13 ข้อ ("หน้า 0" ซ้ำ 7 ข้อ)
        # ส่วนท้ายเริ่มเลขหน้า 1 ใหม่ = แดงข้อของตัวเอง (อัปเดต 1.34) — จุดเดียวกันไม่แจ้งซ้ำในข้อเหลืองนี้: ตรวจสองช่วงแยกกัน
        # จุดข้าม/ซ้ำอื่นยังเหลืองตามเดิม · rep.add ของกฎใหม่อยู่ในฟังก์ชันของตัวเอง ลำดับ rep.add ใน run_check (รหัสกรณี) ไม่เปลี่ยน
        back_restart = back_matter_restart(seq, back_matter_sections(pages), empty_pages)
        _report_back_matter_restart(rep, back_restart)
        _cut = back_restart["index"] if back_restart else len(seq)
        problems, first_bad = [], None
        for _part in (seq[:_cut], seq[_cut:]):
            _found, _first = _sequence_problems([(i, str(v), v) for i, v in _part], empty_pages)
            problems += _found
            first_bad = _first if first_bad is None else first_bad
        if problems:
            rep.add(PAGE_SEQUENCE_BODY_ZONE, "body/end", page_ref(first_bad),
                    sequence_found(problems),
                    "เลขหน้าต้องเรียงต่อเนื่องทีละหน้า ไม่ซ้ำ ไม่ข้าม", "",
                    "PAGE.NUMBERING_SEQUENCE_BODY")
    else:
        back_restart = None
    last_arabic = max(printed.values()) if printed else None

    # แผ่นสแกนตรงหน้าลงนามแจ้งไว้แล้วในข้อ "อ่านหน้าลงนามไม่ได้" — ไม่แจ้งซ้ำว่าดึงข้อความไม่ได้
    # หน้าว่างจริงแจ้งเป็นข้อ PAGE.EMPTY ข้อเดียวทั้งเล่ม ไม่ซ้อนกับ PAGE.BLANK บนแผ่นเดียวกัน (อัปเดต 1.7)
    # หน้าเส้นวาดมีข้อความ (เป็นเส้น) ไม่ใช่หน้าว่าง — แจ้งเป็นข้อบทคัดย่ออ่านไม่ได้แทน (อัปเดต 1.12.2)
    _report_blank_runs(rep, pages, printed, image_pages, arabic_sequence_ok, page_ref,
                       skip=list(scanned_sig) + sorted(empty_pages | drawn_pages),
                       sequence_reported=BODY_RULES['check_page_sequence'])
    _report_empty_pages(rep, empty_pages, page_labels)
    # อัปเดต 1.11 (เจ้าของ 25 พ.ย. 2569): หน้าสารบัญตาราง/รูปภาพที่มีแต่หัวคอลัมน์ · ข้อความท้ายกระดาษซ้ำ
    _report_list_header_only(rep, pages, front_limit, empty_pages | image_pages | set(scanned_sig), page_ref)
    _report_footer_text(rep, footers)

    # เลขหน้าลงนาม i/ii หรือ ก/ข
    _report_signature_page_count(rep, sig_pages, scanned_sig, front_label_style)
    _report_signature_dot_overflow(rep, pdf_path, sig_pages, page_ref)    # อัปเดต 1.11 (เจ้าของ 25 พ.ย. 2569)
    _report_signature_blank_lines(rep, pdf_path, sig_pages, page_ref)     # อัปเดต 1.27 (เจ้าของ 11 ธ.ค. 2569)
    _report_signature_qualification_brackets(rep, pdf_path, sig_pages, page_ref,      # อัปเดต 2.11 (เจ้าของ 30 ธ.ค. 2569)
                                             signature_student_names(approved or {}, pages))
    _report_signature_no_dots(rep, pdf_path, sig_pages, page_ref)         # อัปเดต 2.3 (เจ้าของอนุมัติ "แดง")
    _report_signature_title_dots(rep, pages, sig_pages, page_ref)         # อัปเดต 1.11.1 (เจ้าของ 25 พ.ย. 2569)
    sig_label_reported = _report_signature_page_labels(
        rep, sig_pages, pages, page_ref, label_style=front_label_style)

    # ---------- สารบัญ ↔ บท ----------
    _p("ตรวจสารบัญและชื่อบท")
    # สารบัญอาจยาวหลายหน้า — สแกนตั้งแต่หน้าแรกของสารบัญไปจนถึง section ถัดไป
    # ของส่วนนำ (เช่น LIST OF TABLES) ไม่ใช่แค่หน้าเดียวถัดจากหน้าสารบัญ
    if toc_pages:
        toc_start = toc_pages[0]
        front_boundaries = sorted(set(
            sig_pages + abs_th_pages + abs_en_pages + ack_pages + list_pages))
        after_toc = [b for b in front_boundaries if b > toc_start]
        toc_page_indices = _toc_continuation_pages(
            pages, toc_start, min(after_toc) if after_toc else n)
    else:
        toc_page_indices = []
    toc_lines = [(page_idx, line) for page_idx in toc_page_indices
                 for line in pages[page_idx].split('\n')]
    # สารบัญ สารบัญตาราง สารบัญรูปภาพ ระบุเลขหน้าเป็นช่วง (อัปเดต 1.7) — หน้าสารบัญตาราง/รูปภาพนับหน้าต่อด้วย
    range_sources = [("สารบัญ", idx) for idx in toc_page_indices]
    front_marks = sorted(set(sig_pages + abs_th_pages + abs_en_pages + ack_pages + toc_pages + list_pages))
    for list_start in list_pages:
        if any(idx == list_start for _name, idx in range_sources):
            continue
        name = soft(front_section_kind(pages[list_start])[1]) or "สารบัญตาราง/รูปภาพ"
        # หน้าคำอธิบายสัญลักษณ์/คำย่อไม่ใช่สารบัญ ไม่มีคอลัมน์เลขหน้า — ช่วงตัวเลขในคำอธิบายไม่ใช่เลขหน้า (อัปเดต 1.22)
        if _is_abbreviation_list_heading(name):
            continue
        later = [b for b in front_marks if b > list_start]
        for idx in _toc_continuation_pages(pages, list_start, min(later) if later else n):
            range_sources.append((name, idx))
    _report_toc_page_ranges(rep, range_sources, pages, page_ref, n)
    toc_text = "\n".join(line for _page_idx, line in toc_lines)
    toc_entries = []
    for _k, (source_page_idx, line) in enumerate(toc_lines):
        kind = _toc_section_kind(line)
        if kind:
            toc_entries.append({
                "kind": kind,
                "source_page_idx": source_page_idx,
                "raw": line.strip(),
                "page_label": toc_entry_page_label(toc_lines, _k),   # เลขหน้าบนบรรทัดต่อของชื่อยาว (อัปเดต 2.7.1)
            })
    # บทคัดย่อไทยที่ข้อความเป็นเส้นวาด (อัปเดต 1.12.2) — มีหน้าอยู่จริงแต่อ่านไม่ได้ ไม่ใช่ "ขาดบทคัดย่อ"
    abs_th_drawn = None if abs_th_pages else drawn_abstract_page(
        toc_entries, page_labels, drawn_pages, abs_en_idx,
        sorted(set(sig_pages + abs_en_pages + ack_pages + toc_pages + list_pages)))
    # บรรทัดถัดไปเก็บไว้ด้วย เพราะชื่อบทยาวถูกตัดขึ้นบรรทัดใหม่ได้ ต้องดูของจริง
    # ไม่ใช่ยอมรับทุกชื่อที่ "เป็นต้นของชื่อมาตรฐาน" (ดู _title_status)
    toc_ch = []   # (chap_no, title_norm, page_no, raw_line, source_page_idx, next_line)
    toc_bare = []  # เลขบทของบรรทัดสารบัญที่มีแต่เลขบท ไม่มีชื่อบท (toc_bare_chapter)
    _toc_title_lines = set()   # บรรทัดชื่อบทที่รวมกับบรรทัด "บทที่ N" ข้างบนแล้ว (อัปเดต 1.20.4)
    toc_split = []             # (เลขบท, "บทที่ N" ตามที่พิมพ์, หน้าสารบัญ) ที่เลขบทกับชื่อบทอยู่คนละบรรทัด (อัปเดต 1.21)
    _toc_repeat_heads = toc_repeated_chapter_lines(toc_lines)     # ชื่อบทเดิมพิมพ์ซ้ำต้นหน้าสารบัญต่อ (อัปเดต 1.26.1)
    for _k, (source_page_idx, line) in enumerate(toc_lines):
        if _k in _toc_title_lines or _k in _toc_repeat_heads:
            continue
        next_toc_line = toc_lines[_k + 1][1].strip() if _k + 1 < len(toc_lines) else ""
        raw = line.strip()
        if not raw:
            continue
        _split = toc_split_chapter(raw, next_toc_line)
        if _split:
            # เลขบทกับชื่อบทคนละบรรทัด — อ่านเป็นรายการเดียว · บรรทัดต่อของชื่อบท (ชื่อยาว) = บรรทัดหลังชื่อบท กติกาเดิม
            _split_head = _TOC_BARE_CHAPTER.match(raw)
            _split_token = _split_head.group(1)
            toc_split.append((int(_split_token) if _split_token.isdigit() else _roman_to_int(_split_token),
                              soft(raw[:_split_head.end(1)]), source_page_idx))
            _toc_title_lines.add(_k + 1)
            raw = _split
            next_toc_line = toc_lines[_k + 2][1].strip() if _k + 2 < len(toc_lines) else ""
            # ชื่อยาวที่เลขหน้าอยู่บรรทัดต่อ ("RESEARCH DESIGN AND" / "METHODS ..... 7") — รวมบรรทัดต่อด้วย ไม่งั้นรายการไม่มีเลขหน้า
            if (not re.search(r'\d\s*$', raw) and toc_title_continuation(next_toc_line)
                    and re.search(r'\d\s*$', next_toc_line)):
                _toc_title_lines.add(_k + 2)
                raw = f"{raw} {next_toc_line}"
                next_toc_line = toc_lines[_k + 3][1].strip() if _k + 3 < len(toc_lines) else ""
        _bare = toc_bare_chapter(raw, next_toc_line)
        if _bare is not None:
            toc_bare.append((_bare, soft(raw[:_TOC_BARE_CHAPTER.match(raw).end(1)])))
            continue
        # "บทที่ 3 ... (ต่อ)" คือบทเดิมที่ยกมาต่อ ไม่ใช่บทใหม่ (ดู is_continuation_heading)
        if is_continuation_heading(raw):
            continue
        m_pg = re.search(r'(\d{1,3})\s*$', raw)
        nl = norm(raw)
        m_ch = re.match(r'^(CHAPTER|บทท)(\d{1,2})', nl)
        if m_ch:
            chap_no = int(m_ch.group(2))
            title_n = nl[m_ch.end():]
            if m_pg:
                title_n = re.sub(r'\d+$', '', title_n)
        else:
            # เลขโรมัน (เช่น "CHAPTER II LITERATURE REVIEWS") — norm ตัดช่องว่างทำให้
            # เลขบทติดกับชื่อบท (II+INTRODUCTION) จึงต้องอ่านจากบรรทัดดิบที่ยังมี
            # ช่องว่างคั่นเลขบทกับชื่อบท
            head = raw[:m_pg.start()] if m_pg else raw
            # "CHAPTER I: INTRODUCTION" (โคลอนหลังเลขบท อัปเดต 2.4) อ่านได้เหมือนเว้นวรรค · สัญลักษณ์เลขโรมัน "Ⅳ" ด้วย
            m_r = re.match(r'^\s*(?:CHAPTER|บทท[ีิ่\s]*)\s*([IVXL\u2160-\u217F]+)(?:\s*:\s*|\s+)(.+)$',
                           head, re.I)
            chap_no = _roman_to_int(m_r.group(1)) if m_r else None
            if chap_no is None:
                continue
            title_n = norm(m_r.group(2))
        if not title_n:
            continue
        # ชื่อบทยาวต่อ 1-2 บรรทัด (อัปเดต 1.21): เลขหน้าบนบรรทัดสุดท้ายของชื่อ · บรรทัดต่อทั้งหมดใช้เทียบชื่อกับเนื้อหา
        _after = _k + 1 + sum(1 for _j in (_k + 1, _k + 2) if _j in _toc_title_lines)
        _overflow, _overflow_page = toc_title_overflow(raw, [t for _i, t in toc_lines[_after:_after + 2]])
        _page = int(m_pg.group(1)) if m_pg else _overflow_page
        toc_ch.append((chap_no, title_n, _page, raw, source_page_idx, _overflow or next_toc_line))

    body_ch = []  # (chap_no, title_raw, pdf_idx, printed_no, next_line)
    non_arabic_heads = []   # (เลขบท, บรรทัดหัวบทตามที่พิมพ์, ดัชนีหน้า)
    _toc_source_pages = {c[4] for c in toc_ch} | set(toc_pages)    # บรรทัดสารบัญไม่ใช่หัวบท
    for i, t in enumerate(pages):
        # หน้าสารบัญไม่ใช่หน้าแรกของบท (อัปเดต 1.20.4) — สารบัญที่เขียน "บทที่ 1" แล้วชื่อบทบรรทัดถัดไป หน้าตาเหมือนหัวบท 2 บรรทัด
        # ถ้าอยู่ต้นหน้า (หน้าสารบัญต่อ) จะถูกนับเป็นบทในเนื้อหา · หัวบทบรรทัดเดียว/กลางหน้าข้ามหน้าสารบัญอยู่แล้ว (1.15, 1.17.1)
        if i in _toc_source_pages:
            continue
        tls = top_lines(t, BODY_RULES['heading_scan_lines'])
        for j, l in enumerate(tls):
            cn = _chapter_match(l)
            # "บทที่ N" ในเซลล์ตาราง (หัวตารางซ้ำบนหน้าต่อ) ไม่ใช่หัวบท — อัปเดต 1.12.3
            if cn is not None and cn in table_chapter_cells.get(i, ()):
                continue
            # "...of / Chapter 3." ท้ายประโยคในย่อหน้า ไม่ใช่หัวบท (อัปเดต 2.2.1)
            if cn is not None and chapter_line_in_sentence(l, _previous_content_line(tls, j)):
                continue
            if cn is not None and j + 1 < len(tls):
                title = tls[j+1]
                # หัวบทที่เขียน "(ต่อ)" เป็นหน้าถัดไปของบทเดิม ไม่ใช่บทใหม่
                if is_continuation_heading(l) or is_continuation_heading(title):
                    break
                if not re.match(r'\d', title):
                    body_ch.append((cn, title, i, printed.get(i),
                                    tls[j + 2] if j + 2 < len(tls) else ""))
                    if not chapter_number_is_arabic(l):
                        non_arabic_heads.append((cn, soft(l), i))
                break
    # หัวบทบรรทัดเดียว "บทที่ N <ชื่อบท>" (อัปเดต 1.15) — เฉพาะหน้าที่บรรทัดนั้นหน้าตาเป็นหัวบท (กึ่งกลาง ตัวหนา/ใหญ่กว่าเนื้อหา)
    # ค้นทั้งหน้า ไม่ใช่แค่บรรทัดต้นหน้า: เล่มจริงขึ้นบทใหม่กลางหน้าต่อจากเนื้อหาบทก่อน · บทที่หาเจอแบบ 2 บรรทัดแล้วไม่นับซ้ำ
    # หัวบท 2 บรรทัดที่ขึ้นกลางหน้าลึกกว่า heading_scan_lines (อัปเดต 1.17.1) — เฉพาะบทที่วิธีเดิมหาไม่เจอ ค้นทั้งหน้า
    # รับเฉพาะบรรทัด "บทที่ N" ที่หน้าตาเป็นหัวบท (ข้อความตรงแถว) · ชื่อบท = บรรทัดถัดไป (กติกาเดิม) · ไม่ใช่เซลล์ตาราง ไม่ใช่ "(ต่อ)"
    for i in sorted(number_line_heads):
        if i in _toc_source_pages:
            continue
        page_lines = [soft(line) for line in pages[i].splitlines() if soft(line)]
        for j, line in enumerate(page_lines[:-1]):
            cn = _chapter_match(line)
            if (cn is None or norm(line) not in number_line_heads[i].get(cn, ())
                    or cn in table_chapter_cells.get(i, ()) or any(c[0] == cn for c in body_ch)
                    or chapter_line_in_sentence(line, _previous_content_line(page_lines, j))):
                continue
            title = page_lines[j + 1]
            if is_continuation_heading(line) or is_continuation_heading(title) or re.match(r'\d', title):
                continue
            body_ch.append((cn, title, i, printed.get(i), page_lines[j + 2] if j + 2 < len(page_lines) else ""))
            if not chapter_number_is_arabic(line):
                non_arabic_heads.append((cn, soft(line), i))
    one_line_found = []        # (เลขบท, หัวบทเป็นภาษาอังกฤษไหม, ชิดซ้ายไหม, หน้า — อัปเดต 1.20.2)
    for i in sorted(one_line_heads):
        if i in _toc_source_pages:
            continue
        page_lines = [soft(line) for line in pages[i].splitlines() if soft(line)]
        for j, line in enumerate(page_lines):
            hit = one_line_chapter(line)
            if (not hit or norm(line) not in one_line_heads[i].get(hit[0], ())
                    or any(c[0] == hit[0] for c in body_ch)):
                continue
            cn, title, head = hit
            body_ch.append((cn, title, i, printed.get(i), page_lines[j + 1] if j + 1 < len(page_lines) else ""))
            one_line_found.append((cn, norm(head).startswith("CHAPTER"), cn in one_line_left.get(i, ()), page_ref(i)))
            if not chapter_number_is_arabic(head):
                non_arabic_heads.append((cn, soft(head), i))
    _report_one_line_headings(rep, one_line_found)
    # บทที่พิมพ์แค่ชื่อบท ไม่มีบรรทัด "บทที่ N" (เล่มจริง 10 พ.ย. 2569: เลขบทในเนื้อหาเป็น 1, 2, 4, 5, 6 แล้วระบบแจ้งว่ายังไม่มีบทที่ 6)
    # นับว่าพบบทนั้น แล้วแจ้งที่หน้านั้นข้อเดียว — ไม่ให้ข้อจำนวนบทไม่เท่ากัน ข้อน้อยกว่าประกาศ และย่อหน้ายื่นขอคงโครงบทตามมา
    for _number, _title, _idx, _printed_word in chapters_missing_number_line(body_ch, toc_ch, pages, printed):
        body_ch.append((_number, _title, _idx, printed.get(_idx), ""))
        _line = f"{_printed_word} {_number}"
        # ถ้อยคำเจ้าของ (10 พ.ย. 2569): บอกตรง ๆ ว่าไม่พบอะไร ไม่ยกชื่อบท — "พบชื่อบท ... แต่ไม่มีบรรทัด ..." อ่านแล้วเหมือนชื่อบทไม่ครบ
        rep.add("RED", "body", f"บทที่ {_number} ({page_ref(_idx)})",
                f'ไม่พบบรรทัด "{_line}" เหนือชื่อบท',
                f'หน้าแรกของบทต้องมีบรรทัด "{_line}" อยู่เหนือชื่อบท ตาม template',
                f'เพิ่มบรรทัด "{_line}" เหนือชื่อบท', "BODY.CHAPTER_NUMBER")
    body_ch.sort(key=lambda c: c[2])
    # เลขบทไม่ใช่อารบิก = ข้อเดียวทั้งเล่ม รวมสารบัญกับเนื้อหา (อัปเดต 2.2 เจ้าของอนุมัติ 18 ธ.ค. 2569 — กลับคำสั่ง ก.ย. 2569
    # ที่ให้ฟ้องรายบท ดู chapter_number_issue) · เล่มจริงปนกันเองได้ (I, II, III, IV, 5, VI) จึงไล่ทุกบทที่ผิดในข้อเดียว
    # พิมพ์เลขบทผิดตัวเดียว (1, 2, 3, VI, 5, 6) บอกเลขตามลำดับจริง ไม่ใช่เลขที่พิมพ์ผิด (เล่มจริง 31 ต.ค. 2569 — เดิมสั่งให้แก้เป็น
    # "CHAPTER 6" นักศึกษาจะได้บทที่ 6 สองบท ไม่มีบทที่ 4)
    _position_fix = chapter_number_by_position([c[0] for c in body_ch])
    _position_of = {c[2]: k for k, c in enumerate(body_ch)}
    _numbering = chapter_number_issue(
        [(_position_fix.get(_position_of.get(_idx), _cn), _head, _idx) for _cn, _head, _idx in non_arabic_heads],
        toc_non_arabic_heads(toc_ch), [c[0] for c in body_ch], [c[0] for c in toc_ch], page_ref)
    if _numbering:
        (_cnum_place, _cnum_part, _cnum_toc_set, _cnum_body_set, _cnum_toc_at, _cnum_body_at, _cnum_form,
         _cnum_heads, _cnum_wants, _cnum_first, _cnum_last, _cnum_first_want, _cnum_last_want) = _numbering
        if _cnum_place == "both":
            _cnum_where = f"บทที่ {_cnum_body_set} ในสารบัญ ({_cnum_toc_at}) และในเนื้อหา ({_cnum_body_at})"
            _cnum_fix = "แก้เลขบทให้เป็นเลขอารบิก ทั้งในสารบัญและในเนื้อหา"
        elif _cnum_place == "both_apart":
            _cnum_where = (f"บทที่ {_cnum_toc_set} ในสารบัญ ({_cnum_toc_at}) "
                           f"และบทที่ {_cnum_body_set} ในเนื้อหา ({_cnum_body_at})")
            _cnum_fix = "แก้เลขบทให้เป็นเลขอารบิก ทั้งในสารบัญและในเนื้อหา"
        elif _cnum_place == "toc":
            _cnum_where = f"สารบัญ ({_cnum_toc_at}) บทที่ {_cnum_toc_set}"
            _cnum_fix = "แก้เลขบทในสารบัญให้เป็นเลขอารบิก"
        else:
            _cnum_where = f"บทที่ {_cnum_body_set} ({_cnum_body_at})"
            _cnum_fix = "แก้เลขบทให้เป็นเลขอารบิก"
        if _cnum_form == "roman":
            _cnum_found = f'หัวบทใช้เลขโรมัน "{_cnum_first}" ถึง "{_cnum_last}"'
            _cnum_expected = f'ต้องแก้เป็นเลขอารบิก "{_cnum_first_want}" ถึง "{_cnum_last_want}"'
        elif _cnum_form == "thai":
            _cnum_found = f'หัวบทใช้เลขไทย "{_cnum_first}" ถึง "{_cnum_last}"'
            _cnum_expected = f'ต้องแก้เป็นเลขอารบิก "{_cnum_first_want}" ถึง "{_cnum_last_want}"'
        else:
            _cnum_found = f"หัวบทเขียนว่า {_cnum_heads}"
            _cnum_expected = f"ต้องแก้เป็น {_cnum_wants}"
        rep.add("RED", _cnum_part, _cnum_where, _cnum_found, _cnum_expected, _cnum_fix, "BODY.CHAPTER_NUMBER")
    rep.add_info("body", "บทที่พบในเนื้อหา",
                 [f"บทที่ {c[0]}: {c[1]} ({page_ref(c[2])})" for c in body_ch])
    # บทต้องขึ้นหน้าใหม่ (อัปเดต 1.17) — แจ้งรายบท ทุกโหมด · หาแถวหัวบทไม่เจอ (เช่นบทที่ไม่มีบรรทัด "บทที่ N") ไม่ตัดสิน
    for _cn, _title, _idx, *_rest in body_ch:
        _rows = chapter_rows.get(_idx)
        _head_texts = one_line_heads.get(_idx, {}).get(_cn, set()) | number_line_heads.get(_idx, {}).get(_cn, set())
        if _rows and chapter_starts_mid_page(_rows[0], _rows[1], _cn, _head_texts):
            if _cn == 1:
                # บทแรกไม่มี "บทก่อน" — ข้อความเหนือหัวบทคืออย่างอื่น เช่น ชื่อเรื่อง (อัปเดต 1.19.1 เจ้าของ 1 ธ.ค. 2569)
                rep.add(CHAPTER_NEW_PAGE_ZONE, "body", f"บทที่ 1 ({page_ref(_idx)})",
                        f'มีข้อความอื่นอยู่ก่อนหัวบทที่ 1 บนหน้าเดียวกัน: '
                        f'"{_short_quote(chapter_text_above(_rows[0], _rows[1], 1, _head_texts))}"',
                        "หัวบทที่ 1 ต้องเป็นข้อความแรกของหน้า",
                        "ลบข้อความที่อยู่ก่อนหัวบท", "BODY.CHAPTER_NEW_PAGE")
                continue
            rep.add(CHAPTER_NEW_PAGE_ZONE, "body", f"บทที่ {_cn} ({page_ref(_idx)})",
                    f"บทที่ {_cn} ขึ้นต่อจากเนื้อหาของบทก่อนในหน้าเดียวกัน ไม่ได้ขึ้นหน้าใหม่",
                    "ตาม template ทุกบทต้องเริ่มที่หน้าใหม่",
                    "แทรกตัวแบ่งหน้า (Page Break) ก่อนหัวบท", "BODY.CHAPTER_NEW_PAGE")

    # แก้ก่อนตรวจสารบัญ↔เนื้อหา เพราะต้องรู้ว่าบทไหน "ประกาศบังคับชื่อ" — บทที่บังคับ
    # ให้ยึดประกาศเป็นหลัก (เทียบสารบัญกับประกาศ และเนื้อหากับประกาศ แยกกันด้านล่าง)
    # จึงไม่เทียบสารบัญ↔เนื้อหาซ้ำ ซึ่งจะแนะนำผิดทางเมื่อฝั่งสารบัญเป็นตัวสะกดผิด
    # ถ้าไฟล์ eThesis เป็นของคนอื่น ค่า "รูปแบบเล่ม" ในนั้นก็เป็นของคนอื่นด้วย
    # ปล่อยให้ระบบเดารูปแบบจากตัวเล่มเองแทน ไม่งั้นชื่อบทจะถูกเทียบกับผังบทผิดชุด
    # แล้วฟ้องแดงรัวทั้งเล่ม (เล่มที่ 3 คู่กับ eThesis คนอื่น: แดง 49 ข้อ)
    option = resolve_option(body_ch, approved if same_student else None, chapters_mode)
    enforced_chapters = CANONICAL_ENFORCED_COUNT.get(option, 0)
    # ข้อ Turnitin เกินเกณฑ์ของเล่มรูปแบบ 2 มีบรรทัด (3) เพิ่ม (อัปเดต 1.25) — รูปแบบจากข้อมูลอนุมัติ ไม่มีค่าใช้ที่อ่านจากเล่ม
    book_format = turnitin_book_format(approved if same_student else None, body_ch)
    _add_turnitin_format2_step(rep, book_format)

    # มีแค่เลขบท = ข้อเดียว (เจ้าของ 31 ต.ค. 2569) · บางบทมีชื่อบางบทไม่มี บอกว่าบทไหน · บทพวกนี้อยู่ในสารบัญแล้ว ไม่นับว่าขาด
    _toc_bare_numbers = {number for number, _printed in toc_bare}
    # เลขบทกับชื่อบทอยู่คนละบรรทัดในสารบัญ = ส้มข้อเดียว (อัปเดต 1.21 เจ้าของ 2 ธ.ค. 2569 "ให้แจ้งสีส้มไว้ก่อน")
    # ตำแหน่งบอกหน้าสารบัญทุกหน้าที่มีรายการแบบนี้ และเฉพาะบทที่แยกบรรทัด
    if toc_split:
        _english = all(norm(printed).startswith("CHAPTER") for _n, printed, _i in toc_split)
        _split_word = "CHAPTER N" if _english else "บทที่ N"
        _split_example = "CHAPTER 1 INTRODUCTION ..... 1" if _english else "บทที่ 1 บทนำ ..... 1"
        _split_pages = _join_and([page_ref(i) for i in sorted({i for _n, _p, i in toc_split})])
        # ถ้อยคำเจ้าของเกลา (2 ธ.ค. 2569) · expected จงใจไม่ลงท้ายด้วยเครื่องหมายคำพูด — ข้อความสรุปไม่ตัดเหลือแค่ตัวอย่าง
        rep.add(TOC_CHAPTER_LINES_ZONE, "front_matter",
                f"สารบัญ ({_split_pages}): " + ", ".join(f"บทที่ {n}" for n in sorted({n for n, _p, _i in toc_split})),
                f'ในสารบัญ เลขบท ("{_split_word}") กับชื่อบทถูกแยกไว้คนละบรรทัด',
                f'ตาม template สารบัญต้องเขียนเลขบท ชื่อบท และเลขหน้าไว้ในบรรทัดเดียวกัน (เช่น "{_split_example}")',
                f'ย้ายชื่อบทขึ้นไปต่อท้าย "{_split_word}" ให้อยู่บรรทัดเดียวกัน', "FRONT.TOC_CHAPTER_LINES")
    if toc_bare:
        # เจ้าของเกลาความ 31 ต.ค. 2569: เคสนี้คือมีแค่เลขบท ไม่ใช่ชื่อบทไม่เต็ม จึงยกตัวอย่างเลขบทตามที่เล่มพิมพ์
        _bare_list = _join_and([f'"{printed}"' for _number, printed in toc_bare])
        rep.add("RED", "front_matter", "สารบัญ",
                f"ชื่อบทในสารบัญมีเพียงเลขบท ไม่มีชื่อบท: {_bare_list}"
                if toc_ch else f'ชื่อบทในสารบัญมีเพียงเลขบท เช่น "{toc_bare[0][1]}" ไม่มีชื่อบท',
                "ทุกบทในสารบัญต้องมีทั้งเลขบทและชื่อบท",
                "เพิ่มชื่อบทต่อจากเลขบทในสารบัญให้ครบทุกบท", "FRONT.TOC_CONTENT")
    if toc_ch:
        # สารบัญที่พิมพ์บทซ้ำ ต้องบอกว่าซ้ำบทไหนและอยู่หน้าไหน — ของเดิมบอกแค่ว่า
        # "สารบัญมี 8 บท เนื้อหามี 6 บท" เจ้าหน้าที่เปิดเล่มเห็น 6 บทตามที่ควรเป็น
        # เลยนึกว่าระบบนับผิด ทั้งที่สารบัญพิมพ์ CHAPTER 2 กับ CHAPTER 3 ซ้ำจริง
        # (เล่มจริง ก.ย. 2569 — เรนเดอร์หน้า ix ออกมาดูแล้วยืนยัน)
        _toc_numbers = [c[0] for c in toc_ch]
        _dup = [n for n in sorted(set(_toc_numbers)) if _toc_numbers.count(n) > 1]
        if BODY_RULES['check_toc_chapter_presence'] and (
                _dup or len(toc_ch) + len(toc_bare) != len(body_ch)):
            # บอกทั้งจำนวนและชี้บทที่ซ้ำ "ในข้อเดียว" (เจ้าหน้าที่สั่ง ก.ย. 2569)
            # ของเดิมบอกแค่จำนวน เจ้าหน้าที่เปิดเล่มเห็น 6 บทตามที่ควรเป็น เลยนึกว่า
            # ระบบนับผิด ทั้งที่สารบัญพิมพ์ CHAPTER 2 กับ 3 ซ้ำจริง (เรนเดอร์หน้า ix
            # ออกมาดูแล้วยืนยัน) — แยกเป็นสองการ์ดไม่ได้ จะกลายเป็นฟ้องซ้ำเรื่องเดียว
            _counts = f"สารบัญมี {len(toc_ch) + len(toc_bare)} บท เนื้อหามี {len(body_ch)} บท"
            if _dup:
                _at = sorted({c[4] for c in toc_ch if _toc_numbers.count(c[0]) > 1})
                _where = f"สารบัญ ({page_ref(_at[-1])})"
                _found = (f"{_counts} เพราะสารบัญพิมพ์ซ้ำ: "
                          + _join_and([_toc_chapter_label(n, toc_ch)
                                       for n in _dup]))
                _want = "แต่ละบทต้องมีรายการเดียวในสารบัญ"
                _fix = "ลบรายการที่ซ้ำออกจากสารบัญ"
            else:
                _where, _found = "สารบัญ vs เนื้อหา", _counts
                _want, _fix = "จำนวนบทต้องเท่ากัน", "อัปเดตสารบัญหรือเนื้อหา"
            rep.add("RED", "body", _where, _found, _want, _fix, "FRONT.TOC")
        toc_map = {c[0]: (c[1], c[2], c[3], c[4], c[5]) for c in toc_ch}
        # ชื่อบทสารบัญ↔เนื้อหาไม่ตรงกัน: โหมด free ส้มรอยืนยัน (อัปเดต 1.21 เจ้าของ 2 ธ.ค. 2569 "ให้เจ้าหน้าที่เช็คด้วยตาก่อน")
        _toc_title_zone = TOC_TITLE_FREE_ZONE if chapters_mode == "free" else "RED"
        for cn, title, ppage, pno, _next_line in body_ch:
            if cn in toc_map:
                t_title_n, t_pno, t_raw, toc_page_idx, t_next = toc_map[cn]
                nb = norm(title)
                # ชื่อบทในสารบัญที่คำท้ายตกบรรทัดหลังเลขหน้า (toc_title_joined)
                if t_title_n != nb and norm(toc_title_joined(_toc_chapter_title(t_raw), t_next, title)) == nb:
                    t_title_n = nb
                # ตัดบรรทัดทั้งสองฝั่งคนละตำแหน่ง (chapter_title_wrapped_join อัปเดต 1.12.2)
                if t_title_n != nb and chapter_title_wrapped_join(_toc_chapter_title(t_raw), t_next, title, _next_line):
                    t_title_n = nb
                # บทที่ประกาศบังคับชื่อ (โหมด strict) ยึดประกาศเป็นหลัก ไม่เทียบสารบัญ↔
                # เนื้อหา — บทที่ประกาศไม่บังคับ (รูปแบบ 2 บทที่ 3 / โหมดยกเว้นบท) ยังเทียบ
                enforced_title = chapters_mode == "strict" and 1 <= cn <= enforced_chapters
                if BODY_RULES['check_toc_title_against_body'] and t_title_n != nb \
                        and not enforced_title:
                    toc_title = _toc_chapter_title(t_raw)
                    right = _correctly_spelled_side(title, toc_title, cn, option)
                    # โหมดยกเว้นบท: ชื่อต่างกันทั้งชื่อ = ข้อ "ไม่ตรงกัน" แบบเดียวกันทุกบท ไม่ยกชื่อตามประกาศมาตัดสิน (อัปเดต 1.25.5
                    # เจ้าของ "Add to 1.25.5" 4 ธ.ค. 2569: เล่มจริงบทที่ 3 เนื้อหาบังเอิญตรงชื่อประกาศ เลยได้ 'ต้องแก้เป็น <ชื่อประกาศ>'
                    # ที่สารบัญ) · ต่างแค่สะกดผิด (เกณฑ์พิมพ์ผิดเดิม toc_heading 0.90) ยังชี้ฝั่งที่ผิด (เจ้าของ "Point to the side"
                    # 4 ธ.ค. 2569: สารบัญพิมพ์ "RECOMMENDATONS" ต้องบอกว่าแก้ที่สารบัญ) · โหมด strict ไม่เปลี่ยน
                    if chapters_mode == "free" and not _toc_titles_differ_by_a_typo(toc_title, title):
                        right = None
                    if right is None:
                        # ไม่รู้ว่าฝั่งไหนถูก จึงห้ามชี้ว่า "ต้องเป็นเหมือนอีกฝั่ง"
                        # เพราะอาจไปสั่งให้แก้ฝั่งที่ถูกอยู่แล้ว
                        rep.add(_toc_title_zone, "body", f"บทที่ {cn} ({page_ref(ppage)})",
                                f'ชื่อบทในสารบัญกับในเนื้อหาไม่ตรงกัน: '
                                f'สารบัญพิมพ์ "{toc_title}" ส่วนเนื้อหาพิมพ์ "{title}"',
                                "ชื่อบทในสารบัญกับในเนื้อหาต้องสะกดตรงกัน",
                                "", "FRONT.TOC")
                    else:
                        # ฝั่งหนึ่งสะกดตรงประกาศ อีกฝั่งจึงเป็นฝั่งที่ต้องแก้ (โหมด strict บทที่ประกาศไม่บังคับชื่อ ·
                        # โหมดยกเว้นบทเฉพาะเมื่อต่างกันแค่พิมพ์ผิด ตั้งแต่ 1.25.5)
                        # ของเดิมยึดสารบัญเป็นหลักเสมอ เล่มที่สารบัญพิมพ์ผิดจึงถูกสั่งให้
                        # แก้เนื้อหาที่ถูกอยู่แล้วให้กลายเป็นคำที่ผิดตาม
                        wrong_side, wrong_text, loc = (
                            ("สารบัญ", toc_title, f"สารบัญ ({page_ref(toc_page_idx)}) บทที่ {cn}")
                            if right == "body" else
                            ("เนื้อหา", title, f"บทที่ {cn} ({page_ref(ppage)})"))
                        correct = title if right == "body" else toc_title
                        found_msg = found_with_diff(
                            f'ชื่อบทใน{wrong_side}เขียนว่า "{wrong_text}"',
                            analyze_diff(wrong_text, correct))
                        rep.add(_toc_title_zone, "body", loc, found_msg,
                                f'ต้องแก้เป็น "{correct}"', "", "FRONT.TOC")
                # เลิกตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว (กติกา ส.ค. 2569) — ยังบันทึก
                # ไว้เป็นข้อสังเกตสีเหลืองให้เจ้าหน้าที่เห็น แต่ไม่ทำให้เล่มไม่ผ่าน
                if BODY_RULES['check_toc_page_numbers'] and t_pno is None:
                    rep.add(TOC_PAGE_ZONE, "front_matter",
                            f"สารบัญ ({page_ref(toc_page_idx)}) บทที่ {cn}",
                            f"หัวข้อ \"{t_raw}\" ไม่มีเลขหน้า",
                            "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                            "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้", "FRONT.TOC_PAGE_REF")
                elif BODY_RULES['check_toc_page_numbers'] and pno is not None and t_pno != pno:
                    rep.add(TOC_PAGE_ZONE, "body",
                            f"สารบัญ ({page_ref(toc_page_idx)}) กับบทที่ {cn} ({page_ref(ppage)})",
                            f"สารบัญระบุหน้า {t_pno} แต่บทอยู่จริงหน้า {pno}",
                            "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                            "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้", "FRONT.TOC_PAGE_REF")
            elif BODY_RULES['check_toc_chapter_presence'] and cn not in _toc_bare_numbers:
                rep.add("RED", "body", f"บทที่ {cn} ({page_ref(ppage)})", "ไม่อยู่ในสารบัญ",
                        "ทุกบทต้องปรากฏในสารบัญ", "", "FRONT.TOC")
    elif not toc_bare:
        toc_problem = "ไม่พบรายการบทในสารบัญ" if toc_pages else "ไม่พบหน้าสารบัญ"
        rep.add("RED", "front_matter",
                f"สารบัญ ({page_ref(toc_pages[0])})" if toc_pages else "ส่วนนำ",
                toc_problem, "ส่วนนำต้องมีสารบัญและระบุบททุกบทพร้อมเลขหน้า",
                "เพิ่มหรืออัปเดตสารบัญให้ครบ", "FRONT.TOC_CONTENT")

    # หัวข้อหน้าสารบัญต้องเป็น "TABLE OF CONTENTS" ตาม template
    # เล่มจริงพิมพ์ "CONTENT" ซึ่งทำให้ระบบหาหน้าสารบัญไม่เจอทั้งชุด (ตอนนี้รู้จักแล้ว)
    for toc_idx, printed_heading in toc_heading_wrong:
        rep.add("RED", "front_matter", f"สารบัญ ({page_ref(toc_idx)})",
                f'หัวข้อหน้าสารบัญเขียนว่า "{printed_heading}"',
                f'ต้องแก้เป็น "{TOC_HEADING_CANONICAL}"', "", "FRONT.TOC")
    for list_idx, printed_heading, canonical in list_heading_typos:
        rep.add(TOC_HEADING_SPELLING_ZONE, "front_matter", page_ref(list_idx),
                found_with_diff(f'หัวข้อหน้านี้เขียนว่า "{printed_heading}"', analyze_diff(printed_heading, canonical)),
                f'หัวข้อหน้านี้ต้องเป็น "{canonical}" ตาม template', f'แก้หัวข้อเป็น "{canonical}"',
                "FRONT.TOC_HEADING_SPELLING")
    _report_near_headings(rep, near_headings, page_ref)          # อัปเดต 2.6 หัวข้อส่วนที่ใกล้ชื่อตาม template
    _report_chapter_word_spelling(rep, chapter_word, page_ref)    # อัปเดต 2.8 คำว่า CHAPTER สะกดผิด

    # หัวข้อระดับหลักในสารบัญต้องเป็นตัวหนา (ไม่บังคับหัวข้อย่อย 1.1, 1.2, ...)
    toc_scan_pages = toc_page_indices
    if toc_scan_pages:
        try:
            with pdfplumber.open(pdf_path) as _pl:
                # สารบัญยาวหลายหน้า แต่ฟอนต์เป็นของทั้งไฟล์ ถ้าบอกน้ำหนักไม่ได้ก็บอก
                # ไม่ได้ทุกหน้าเหมือนกัน จึงฟ้องข้อเดียว ไม่ใช่ซ้ำทีละหน้า
                if all(bold_is_undetectable(_pl.pages[i]) for i in toc_scan_pages):
                    rep.add(UNCERTAIN_ZONE, "front_matter",
                            f"สารบัญ ({page_ref(toc_scan_pages[0])})",
                            "ไฟล์นี้ไม่มีฟอนต์ที่บอกว่าเป็นตัวหนา ระบบจึงบอกไม่ได้ว่าหัวข้อเป็นตัวหนาหรือไม่",
                            "หัวข้อหลักในสารบัญต้องเป็นตัวหนา",
                            "ตรวจด้วยตา", "FORMAT.BOLD")
                    toc_scan_pages = []
                for toc_idx in toc_scan_pages:
                    if bold_is_undetectable(_pl.pages[toc_idx]):
                        continue
                    nonbold = []
                    for line in _font_lines(_pl.pages[toc_idx]):
                        # บรรทัดบทที่คำว่า CHAPTER สะกดผิดนับเป็นหัวข้อหลักด้วย (อัปเดต 2.8) — ยกมาตามที่พิมพ์
                        _major = (fix_chapter_line(line['text'], chapter_word["spellings"]) if chapter_word
                                  else line['text'])
                        if _is_toc_major_heading(_major) and line['bold_ratio'] < 0.8:
                            # ไม่ยกจุดนำสายตายาว ๆ ต่อท้ายชื่อหัวข้อ (อัปเดต 1.25.5)
                            nonbold.append(_strip_trailing_leader(re.sub(r'\s+(?:\d+|[ivxlcdm]+)\s*$', '',
                                                                         line['text'], flags=re.I)))
                    if nonbold:
                        rep.add(
                            BOLD_FAILURE_ZONE, "front_matter", f"สารบัญ ({page_ref(toc_idx)})",
                            _nonbold_heading_text(nonbold),
                            toc_major_headings_sentence(book_wording_language),
                            "ตั้งหัวข้อระดับหลักในสารบัญเป็นตัวหนา",
                            "FORMAT.BOLD",
                        )
        except Exception:
            rep.add("ORANGE", "front_matter", "สารบัญ",
                    "ระบบอ่านรูปแบบตัวหนาในสารบัญไม่ได้", "หัวข้อหลักในสารบัญต้องเป็นตัวหนา",
                    "ตรวจด้วยตา", "FORMAT.BOLD")

    # ชื่อบทตามประกาศ (option/enforced_chapters คำนวณไว้ก่อนหน้าแล้ว)
    # ตรวจ typo เฉพาะหัวข้อหลักในสารบัญ ไม่อ่านหรือพิสูจน์อักษรเนื้อหาแต่ละย่อหน้า
    # เก็บไว้ก่อน ยังไม่ฟ้อง — กฎ "หัวข้อบังคับหายจากสารบัญ" (FRONT.TOC_CONTENT)
    # ข้างล่างจับหัวข้อเดียวกันได้ด้วย และบอกได้ว่าเกินคำไหน ("มี (If any) เกินมา")
    # ถ้าฟ้องทั้งสองกฎ เจ้าหน้าที่เห็นการ์ดสองใบจากความผิดเดียว (เจ้าหน้าที่สั่งยุบ
    # ก.ย. 2569 ให้เหลือของ FRONT.TOC_CONTENT) — แต่กฎนี้ยังต้องอยู่ เพราะครอบคลุม
    # หัวข้อ LIST OF ... ที่ไม่มีส่วนนั้นอยู่ในเล่ม ซึ่งกฎข้างล่างไม่แตะ
    toc_list_typos = []
    for toc_page_idx, raw in toc_lines:
        visible = _strip_toc_page_number(raw)
        if norm(visible).startswith('LISTOF'):
            expected = max(
                TOC_ALLOWED_LIST_HEADINGS,
                key=lambda candidate: difflib.SequenceMatcher(None, norm(candidate), norm(visible)).ratio(),
            )
            compared = compare_values(visible, expected, 'toc_heading')
            if compared['status'] != 'exact':
                toc_list_typos.append((toc_page_idx, visible, expected, compared))

    if chapters_mode == "strict" and body_ch and BODY_RULES['check_body_chapter_count']:
        thai_book = book_wording_language == "thai"
        # ตำแหน่งต้องบอกว่าไปแก้ที่ไหน (เจ้าหน้าที่ทัก ก.ย. 2569) — บทที่เพิ่มหรือตัด
        # ต้องตรงกันทั้งในสารบัญและในเนื้อหา แก้ที่เดียวแล้วเล่มจะขัดกันเองทันที
        # ของเดิมเขียนแค่ "ทั้งเล่ม" ซึ่งไม่ได้บอกอะไรเลยว่าต้องไปทำอะไรตรงไหน
        where = "ทั้งเล่ม (สารบัญและเนื้อหา)"
        if option == 1 and len(body_ch) != 6:
            rep.add("RED", "body", where,
                    chapter_count_found(len(body_ch), 6, 6),
                    chapter_count_expected(len(body_ch), CANONICAL_OPT1, thai_book, [c[0] for c in body_ch]),
                    "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION1",
                    notice=CHAPTER_COUNT_NOTICE)
        if option == 2 and len(body_ch) not in (2, 3):
            rep.add("RED", "body", where,
                    chapter_count_found(len(body_ch), 2, 3),
                    "รูปแบบตีพิมพ์ต้องมี 2-3 บท",
                    "ปรับโครงบทตามประกาศ ทั้งในสารบัญและในเนื้อหา", "BODY.OPTION2",
                    notice=CHAPTER_COUNT_NOTICE)

    # ---------- ชื่อบทเทียบประกาศ (สารบัญ + เนื้อหา รวมเป็นข้อเดียวต่อบท) ----------
    #
    # ชื่อบทต้องตรงกันทั้ง 3 ทาง: ประกาศ ↔ สารบัญ ↔ เนื้อหา โดยยึดประกาศเป็นหลัก
    # จึงเทียบทั้งสองฝั่งกับประกาศเสมอ แม้สารบัญกับเนื้อหาจะต่างกันไปแล้ว
    #
    # เดิมแยกเป็นสองข้อ (ฝั่งสารบัญข้อหนึ่ง ฝั่งเนื้อหาอีกข้อหนึ่ง) ทั้งที่เป็น
    # "ชื่อบทเดียวกันผิดจากประกาศ" เรื่องเดียว เจ้าหน้าที่ต้องอ่านซ้ำสองรอบ
    # ยิ่งกว่านั้นสองข้อยังตกไปคนละหมวด (ฝั่งที่ต่างเล็กน้อยเข้าหมวด "สะกดผิด"
    # ฝั่งที่ต่างมากเข้าหมวด "ชื่อบทไม่ตรงประกาศ") จึงดูเหมือนเป็นคนละปัญหา
    # ตอนนี้รวมเป็นข้อเดียวต่อบท และบอกในข้อความว่าผิดที่ไหนบ้าง
    if chapters_mode == "strict":
        rule_id = "BODY.OPTION1" if option == 1 else "BODY.OPTION2"
        toc_by_ch = {c[0]: (_toc_chapter_title(c[3]), c[4], c[5]) for c in toc_ch}
        # เลขบทซ้ำ: ใช้ตัวที่ชื่อบทตรงสารบัญ ไม่มีก็ตัวแรก — เดิมตัวหลังแทนที่ตัวจริง (อัปเดต 2.2.1)
        body_by_ch = ({c[0]: (c[1], c[2], c[4]) for c in pick_chapter_headings(body_ch, toc_by_ch)}
                      if body_ch and BODY_RULES['check_body_title_against_canonical'] else {})

        def _title_status(title, cn, next_line=""):
            return chapter_title_verdict(title, cn, option, next_line)

        for cn in sorted(set(toc_by_ch) | set(body_by_ch)):
            if not (1 <= cn <= enforced_chapters):
                continue
            toc_title, toc_idx, toc_next = toc_by_ch.get(cn, (None, None, ""))
            body_title, body_idx, body_next = body_by_ch.get(cn, (None, None, ""))
            if toc_title is not None and body_title:
                toc_title = toc_title_joined(toc_title, toc_next, body_title)
                # ตัดบรรทัดทั้งสองฝั่งคนละตำแหน่ง = ชื่อเดียวกัน เทียบประกาศด้วยชื่อเต็ม (อัปเดต 1.12.2)
                # เดิมแจ้ง 'สารบัญพิมพ์ "... AND" ส่วนเนื้อหาพิมพ์ "... AND IMPROVEMENT"' ทั้งที่สองฝั่งพิมพ์เหมือนกัน
                if not same_spelling(toc_title, body_title):
                    full = chapter_title_wrapped_join(toc_title, toc_next, body_title, body_next)
                    if full:
                        toc_title = body_title = full
                        toc_next = body_next = ""
            toc_bad = _title_status(toc_title, cn, toc_next) if toc_title is not None else None
            body_bad = _title_status(body_title, cn, body_next) if body_title is not None else None
            if not toc_bad and not body_bad:
                continue

            expected_title = (toc_bad or body_bad)[2]
            both = bool(toc_bad and body_bad)
            same = both and same_spelling(toc_title, body_title)
            zone = ("ORANGE" if all(s[0] == 'variant' for s in (toc_bad, body_bad) if s)
                    else "RED")
            if both:
                where = f"บทที่ {cn} ในสารบัญ ({page_ref(toc_idx)}) และในเนื้อหา ({page_ref(body_idx)})"
                part = "front_matter"
            elif toc_bad:
                where, part = f"สารบัญ ({page_ref(toc_idx)}) บทที่ {cn}", "front_matter"
            else:
                where, part = f"บทที่ {cn} ({page_ref(body_idx)})", "body"

            if zone == "ORANGE":
                seen = (f'"{toc_title}"' if same or not both else
                        f'สารบัญพิมพ์ "{toc_title}" ส่วนเนื้อหาพิมพ์ "{body_title}"')
                rep.add("ORANGE", part, where,
                        f'ชื่อบทสะกดตามคู่มือ: {seen}',
                        f'ประกาศใช้ "{expected_title}" แต่คู่มือแสดงแบบที่พบ เจ้าหน้าที่ยืนยันได้',
                        "ยืนยันตามคู่มือ หรือแก้ให้ตรงประกาศ", rule_id)
                continue

            if both and not same:
                found = (f'ชื่อบทไม่ตรงประกาศ: สารบัญพิมพ์ "{toc_title}" '
                         f'ส่วนเนื้อหาพิมพ์ "{body_title}"')
            else:
                # ชื่อเดียวกันทั้งสองที่ (หรือผิดที่เดียว) — ชี้จุดต่างให้ด้วย
                bad = toc_bad or body_bad
                found = mismatch_detail("ชื่อบท", bad[1], expected_title)
            # "PUBLICATIONS" (บทที่ 2 รูปแบบ 2) = ส้ม ถ้อยคำเดิม (อัปเดต 1.25) — ทุกฝั่งที่ผิดต้องเป็นแบบนี้
            soft_spelling = all(chapter_title_orange_spelling(title, cn, option)
                                for title, bad in ((toc_title, toc_bad), (body_title, body_bad)) if bad)
            rep.add("ORANGE" if soft_spelling else "RED", part, where, found,
                    f'ตามประกาศ 2569 ควรเป็น "{expected_title}"',
                    "แก้ชื่อบทให้ตรงประกาศ" + (" ทั้งในสารบัญและในเนื้อหา" if both else ""),
                    rule_id)

    # ---------- ส่วนท้ายเล่ม ----------
    _p("ตรวจส่วนท้ายเล่ม (อ้างอิง/ภาคผนวก/ประวัติ)")
    ref_head = None
    ref_misnamed = False            # หน้ารายการอ้างอิงที่ใช้ชื่ออื่น แจ้งชื่อผิดแล้ว (อัปเดต 1.17.2)
    bio_page = None
    bio_heading = ""
    last_major = None
    has_appendix_body = False
    appendix_page = None
    appendix_pages = []
    # ส่วนท้ายเล่มอยู่ "หลังเนื้อหา" เสมอ จึงต้องไม่สแกนส่วนนำ/สารบัญ มิฉะนั้นบรรทัด
    # ในสารบัญ เช่น "APPENDIX D 90" จะถูกนับเป็นหัวบทภาคผนวกจริง ทำให้หน้าเริ่มของ
    # ภาคผนวกกลายเป็นหน้าส่วนนำ (เช่น "x") แล้วฟ้องเลขหน้าผิดทั้งที่เล่มถูก
    end_scan_start = min((c[2] for c in body_ch), default=0)

    # หัวกระดาษต้องมีเพียงเลขหน้าตามกฎของส่วนนั้นเท่านั้น (ไม่มี running head/ชื่อบท/ข้อความอื่น)
    #   ส่วนนำ (ก่อนบทแรก)          ก ข ค หรือ i ii iii
    #   ส่วนเนื้อหา/ส่วนท้าย         เลขอารบิกเท่านั้น (iv หรือ ก ในหัวกระดาษของบทก็นับเป็นข้อความอื่น)
    # รวมทุกหน้าที่พบข้อความอื่นของแต่ละช่วงเป็นรายการเดียว ให้เจ้าหน้าที่ยืนยัน (ส้ม)
    if body_ch:
        # ชื่อภาคผนวกที่หน้านั้นอยู่ในแถบหัวกระดาษ ไม่นับเป็นข้อความอื่น (อัปเดต 2.2 ข้อ 5 เฉพาะภาคผนวก) — ส่วนนำไม่เปลี่ยน
        section_headings = appendix_header_headings(
            pages, body_ch, end_scan_start, {i: " ".join(w) for i, w in enumerate(header_words)})

        def header_extra_at(i, front):
            extra = _header_extra_plain(i, front)
            if not front and extra and norm(extra) in section_headings.get(i, ()):
                return ""
            return extra

        def _header_extra_plain(i, front):
            words = header_words[i] if i < len(header_words) else []
            # หน้าปกไม่ขยายแถบหัวกระดาษ (อัปเดต 1.15): ชื่อเรื่องบนปกเล่มจริงขึ้นที่ 91 จุดจากขอบบน (11% ของหน้า A4 = 92.6)
            # ตัวอักษรเท่าบรรทัดอื่น และห่างบรรทัดถัดไปมาก จึงเข้าเกณฑ์ "หัวกระดาษที่อยู่ต่ำ" แล้วถูกแจ้งว่ามีข้อความอื่นในหัวกระดาษ
            # ข้อ "หน้าปกมีเลขหน้า" (cover_page_label) ยังอ่านจาก header_words เดิม
            if front and i == cover_idx and i in fixed_band_headers:
                words = fixed_band_headers[i]
            return header_extra_text(None, front=front, tokens=words,
                                     front_style=front_label_style)

        # เลขหน้าส่วนนำที่บอกในข้อความ ให้ตรงภาษาของเล่ม (ไม่รู้ภาษาเล่ม = บอกทั้งสองแบบ)
        front_labels = {"thai": "ก ข ค", "roman": "i ii iii"}.get(
            front_label_style, "ก ข ค หรือ i ii iii")
        # ถ้อยคำเจ้าของ (5 พ.ย. 2569) "ทุกหน้าในส่วนบทนำ ต้องมีเพียงเลขหน้าเป็นเลขโรมันเท่านั้น" — ไม่รู้ภาษาเล่มบอกทั้งสองแบบ
        front_header_rule = {
            "roman": "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมันเท่านั้น",
            "thai": "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นพยัญชนะไทย (ก ข ค) เท่านั้น",
        }.get(front_label_style, "ทุกหน้าในส่วนนำต้องมีเพียงเลขหน้าเป็นเลขโรมัน หรือพยัญชนะไทย (ก ข ค) เท่านั้น")

        header_spans = (
            ("front_matter", "หัวกระดาษส่วนนำ", range(0, end_scan_start), True,
             "พบข้อความอื่นนอกจากเลขหน้าในหัวกระดาษส่วนนำ",
             front_header_rule,
             f"ลบข้อความอื่นออกจากหัวกระดาษ ให้เหลือเฉพาะเลขหน้า ({front_labels})"),
            # ถ้อยคำของเจ้าหน้าที่ (15 ต.ค. 2569) พิมพ์ตรงตัว — สะกด "อารบิก" ตามราชบัณฑิตฯ (เจ้าหน้าที่ยืนยัน)
            ("body/end", "หัวกระดาษส่วนเนื้อหา และส่วนท้าย",
             range(end_scan_start, len(pages)), False,
             "พบข้อความอื่นนอกจากเลขหน้าในหัวกระดาษส่วนเนื้อหา และส่วนท้าย",
             "หัวกระดาษส่วนเนื้อหา และส่วนท้าย ต้องมีเพียงเลขหน้าอารบิก เท่านั้น",
             "ลบข้อความอื่น (เช่น ชื่อบท/running head) ออกจากหัวกระดาษ ให้เหลือเฉพาะเลขหน้าอารบิก"),
        )
        def header_reported_elsewhere(i, front):
            # หัวกระดาษปกที่มีแค่เลขหน้า แจ้งไว้แล้วในข้อ "หน้าปกมีเลขหน้า" (อัปเดต 1.6.1) — ไม่แจ้งซ้ำที่นี่
            # แผ่นสแกนตรงหน้าลงนามแจ้งเป็นข้อเดียวแล้ว — ข้อความ OCR บนหัวกระดาษไม่ใช่สิ่งที่เล่มพิมพ์ (อัปเดต 1.8.2)
            if i in scanned_sig:
                return True
            return front and cover_label and i == cover_idx and header_extra_at(i, front) == cover_label

        for part, label, span, front, found, expected, fix in header_spans:
            header_bad = [i for i in span if header_extra_at(i, front)
                          and not header_reported_elsewhere(i, front)]
            if not header_bad:
                continue
            # ส่วนนำผิดหน้าเดียวบอกหน้านั้น ผิดหลายหน้าบอกจำนวนทีเดียว (เจ้าของ 31 ต.ค. 2569 "แจ้งว่าผิดกี่หน้าและบอกทีเดียว"
            # — เดิมไล่เลขหน้า 5 หน้าแรก) ส่วนเนื้อหา/ส่วนท้ายบางเล่มเป็นร้อยหน้า บอกแค่จำนวนเสมอ (เจ้าหน้าที่สั่ง 15 ต.ค. 2569)
            location = f"{label} ({page_ref(header_bad[0])})" if front and len(header_bad) == 1 else label
            # ไม่ยกตัวอย่างข้อความที่พบ (เจ้าหน้าที่สั่ง 15 ต.ค. 2569) — ระบบอาจอ่านหัวกระดาษ
            # ได้ไม่ครบ/เพี้ยน ข้อความที่ยกมาจะอ่านไม่รู้เรื่อง บอกแค่หน้าและจำนวนหน้าพอ
            rep.add("ORANGE", part, location,
                    f'{found} {len(header_bad)} หน้า',
                    expected, fix, "PAGE.HEADER")

    # หัวข้อรายการอ้างอิงที่ใช้ชื่ออื่น (อัปเดต 1.17.2) — เฉพาะส่วนท้ายเล่ม: หลังหน้าแรกของบทสุดท้าย ก่อนภาคผนวก/ประวัติ
    last_chapter_idx = max((c[2] for c in body_ch), default=end_scan_start)
    ref_other = None                # (หัวเรื่องที่พิมพ์, ดัชนีหน้า)
    appendix_sentences = appendix_sentence_lines(pages)     # ประโยค "Appendix C presents …" ไม่ใช่หัวข้อ (อัปเดต 2.11.1)
    for i, t in enumerate(pages):
        if i < end_scan_start:
            continue
        for l in top_lines(t, 3):
            nl = norm(l)
            if (ref_other is None and i > last_chapter_idx and appendix_page is None and bio_page is None
                    and is_misnamed_reference_heading(l)):
                ref_other = (soft(without_continuation(l)), i)
            ref_groups = [
                ('REFERENCES', 'REFERENCE'), ('BIBLIOGRAPHY',),
                (norm('รายการอ้างอิง'),), (norm('บรรณานุกรม'),),
            ]
            n_ref_terms = sum(1 for group in ref_groups if any(w in nl for w in group))
            if n_ref_terms and (nl in N_REF or n_ref_terms > 1):
                ref_head = (l, i, n_ref_terms)
                last_major = ("REF", i)
            if is_biography_heading(l, t):
                bio_page = i
                bio_heading = l
                last_major = ("BIO", i)
            # หัวข้อภาคผนวก = หน้าตาเป็นหัวข้อ (is_appendix_heading) และอยู่หลังหน้าแรกของบทสุดท้าย (อัปเดต 1.25 เจ้าของ
            # "ไม่ควรอ่านผิด") — ภาคผนวกอยู่หลังเนื้อหาเสมอ บรรทัด "ภาคผนวก ง." ที่ตัดบรรทัดกลางย่อหน้าในบทก่อนบทสุดท้าย
            # (เล่มจริง) หน้าตาเหมือนหัวข้อทุกอย่าง จึงต้องดูตำแหน่งด้วย · เกณฑ์เดียวกันทั้ง has_appendix_body / appendix_pages /
            # appendix_page (ลำดับส่วนท้ายเล่ม สารบัญ) / last_major
            if i > last_chapter_idx and is_appendix_heading(l, i, appendix_sentences):
                has_appendix_body = True
                appendix_pages.append(i)
                appendix_page = i if appendix_page is None else appendix_page
                last_major = ("APP", i)
    if ref_head:
        if ref_head[2] > 1 or '/' in ref_head[0]:
            one, other = reference_term_choice(book_wording_language, ref_head[0])
            rep.add("RED", "end_matter", page_ref(ref_head[1]),
                    f'หัวข้อในหน้านี้เลือกหลายคำ: "{ref_head[0]}"',
                    f"เลือกคำเดียว: {one} หรือ {other}", "ลบคำที่ไม่ใช้")
    else:
        _ref_toc = next(((idx, line) for idx, line in toc_lines if is_misnamed_reference_heading(line)), None)
        if ref_other:
            # พบหน้านี้แต่ชื่อผิด — แจ้งแบบชื่อบทผิด แล้วนับหน้านี้เป็นหน้ารายการอ้างอิง (ลำดับส่วนท้ายเล่มตรวจต่อได้)
            _report_misnamed_references(rep, ref_other[0], ref_other[1], _ref_toc[0] if _ref_toc else None,
                                        page_ref, book_wording_language)
            ref_head = (ref_other[0], ref_other[1], 1)
            ref_misnamed = True
        else:
            if _ref_toc:
                # สารบัญใช้ชื่ออื่น แต่ไม่พบหน้านั้นในเล่ม — บอกชื่อผิดที่สารบัญ และยังแจ้งไม่พบหน้าตามเดิม
                _report_misnamed_references(rep, soft(without_continuation(_strip_toc_page_number(_ref_toc[1]))),
                                            None, _ref_toc[0], page_ref, book_wording_language)
            one, other = reference_term_choice(book_wording_language)
            rep.add("RED", "end_matter", "ส่วนท้ายเล่ม", "ไม่พบหน้ารายการอ้างอิง",
                    f"ต้องมีหัวข้อ {one} หรือ {other} เสมอ", "")
    bio_want = expected_biography_heading(book_wording_language, bio_heading)
    if bio_page is None:
        # ตำแหน่งเดียวกับชื่อหมวด ข้อความสรุปจึงไม่พิมพ์ซ้ำ · เดิม "ทั้งเล่ม" ตกหมวดเนื้อหา (เจ้าหน้าที่แก้มือ — อัปเดต 1.8.3)
        rep.add("RED", "end_matter", "ส่วนท้ายเล่ม", "ไม่พบประวัติผู้วิจัย (BIOGRAPHY)",
                "ต้องมีและเป็นหน้าสุดท้ายของเล่ม", "")
    else:
        _report_biography_heading(rep, bio_heading, bio_want,
                                  f"ประวัติผู้วิจัย ({page_ref(bio_page)})")
        # ลำดับส่วนท้ายเล่มตามประกาศ: รายการอ้างอิง แล้วภาคผนวก (ถ้ามี) แล้วประวัติผู้วิจัย
        #
        # เดิมตรวจแค่ "ต้องไม่มีอะไรต่อจากประวัติผู้วิจัย" ซึ่งจับได้เฉพาะกรณีที่ประวัติ
        # ไม่ได้อยู่ท้ายสุด เล่มที่วางภาคผนวกไว้ "ก่อน" รายการอ้างอิงจึงหลุดไป
        # ทั้งที่ผิดลำดับเหมือนกัน — ตรวจทั้งชุดทีเดียวแบบเดียวกับลำดับส่วนนำ
        end_sections = []
        if ref_head:
            # ใช้ชื่อรวมสองคำแบบเดียวกับกฎสารบัญ เพราะเล่มไทยใช้ได้ทั้ง "รายการอ้างอิง"
            # และ "บรรณานุกรม" ถ้าเลือกคำเดียวจะไปเรียกชื่อส่วนผิดจากที่พิมพ์ในเล่ม
            end_sections.append(("รายการอ้างอิง/บรรณานุกรม", ref_head[1]))
        if appendix_page is not None:
            end_sections.append(("ภาคผนวก", appendix_page))
        end_sections.append(("ประวัติผู้วิจัย", bio_page))
        actual_end = sorted(end_sections, key=lambda item: item[1])
        # ลำดับในสารบัญด้วย (อัปเดต 2.2 เจ้าของอนุมัติ 18 ธ.ค. 2569) — เดิมดูแค่เนื้อหา สารบัญที่เรียงผิดแบบเดียวกันไม่ถูกแจ้ง
        _end_names = [n for n, _i in end_sections]
        _toc_end = toc_end_order(toc_lines, set(_end_names))
        _toc_end_names = [n for n, _i in _toc_end]
        _end_body_wrong = [n for n, _i in actual_end] != _end_names
        _end_toc_wrong = len(_toc_end) > 1 and _toc_end_names != [n for n in _end_names if n in _toc_end_names]
        if _end_body_wrong or _end_toc_wrong:
            # ผิดฝั่งเดียว = ส้ม (รอยืนยัน) — เจ้าของ 3 ธ.ค. 2569 "ให้เจ้าหน้าที่ตัดสินดีกว่า (ส้ม) แต่ทั้งนี้ ก็ไม่ควรอ่านผิด" (อัปเดต 1.25)
            # ผิดทั้งสารบัญและเนื้อหา = ยืนยันแล้ว แดง แม้เรียงผิดคนละแบบ (อัปเดต 2.2 · หัวหน้าทีม Q2) — ข้อเดียว บอกลำดับของแต่ละที่
            # ข้ออื่นของ END.STRUCTURE (ไม่พบรายการอ้างอิง/ประวัติ หัวข้อผิด) และ FRONT.ORDER ยังแดงเหมือนเดิม
            _end_zone = "RED" if _end_body_wrong and _end_toc_wrong else "ORANGE"
            _toc_at = page_ref(_toc_end[0][1]) if _toc_end else ""     # หน้าสารบัญที่มีรายการส่วนท้ายรายการแรก
            _toc_text = "ลำดับที่พบในสารบัญ: " + _ORDER_JOIN.join(_toc_end_names)
            _body_text = "ลำดับที่พบในเนื้อหา: " + _ORDER_JOIN.join(
                f"{name} ({order_ref(idx)})" for name, idx in actual_end)
            if _end_body_wrong and _end_toc_wrong:
                _end_where = f"ส่วนท้ายเล่ม ในสารบัญ ({_toc_at}) และในเนื้อหา"
                _end_found = f"{_toc_text} · {_body_text}"
                _end_fix = "ย้ายแต่ละส่วนของส่วนท้ายเล่มให้เรียงตามลำดับที่กำหนด ทั้งในสารบัญและในเนื้อหา"
            elif _end_toc_wrong:
                _end_where = f"ส่วนท้ายเล่ม ในสารบัญ ({_toc_at})"
                _end_found = f"{_toc_text} (ในเนื้อหาเรียงถูกแล้ว)"
                _end_fix = "เรียงรายการส่วนท้ายเล่มในสารบัญตามลำดับที่กำหนด"
            else:
                _end_where = "ส่วนท้ายเล่ม"
                _end_found = _body_text + (" (ในสารบัญเรียงถูกแล้ว)" if len(_toc_end) > 1 else "")
                _end_fix = "ย้ายแต่ละส่วนของส่วนท้ายเล่มให้เรียงตามลำดับที่กำหนด"
            rep.add(_end_zone, "end_matter", _end_where, _end_found,
                    "ลำดับที่ต้องเป็น: " + _ORDER_JOIN.join(_end_names),
                    _end_fix, "END.STRUCTURE")

    appendix_toc_idx = next(
        (page_idx for page_idx, line in toc_lines if any(w in norm(line) for w in N_APPENDIX)),
        None,
    )
    toc_has_appendix = appendix_toc_idx is not None
    toc_location = f"สารบัญ ({page_ref(toc_pages[0])})" if toc_pages else "สารบัญ"
    # มีข้อมูลอนุมัติและมีหน้าสารบัญ = กฎหัวข้อบังคับในสารบัญ (FRONT.TOC_CONTENT) ฟ้องข้อนี้เอง
    # พร้อมแยกกรณี "สะกดผิด" ออกได้ — เดิมฟ้องทั้งสองกฎ เล่มจริง 6538041 SHPP/D จึงได้สองข้อ
    # เรื่องเดียวกัน ("เล่มมีภาคผนวก ... แต่ไม่ปรากฏในสารบัญ" กับ "ไม่พบหัวข้อ ภาคผนวก ในสารบัญ")
    if has_appendix_body and not toc_has_appendix and not (approved and toc_pages):
        rep.add("RED", "front_matter", toc_location, "เล่มมีภาคผนวก (APPENDIX) แต่ไม่ปรากฏในสารบัญ",
                "หัวข้อภาคผนวกต้องอยู่ในสารบัญ", "เพิ่ม APPENDIX/ภาคผนวก ในสารบัญ", "FRONT.TOC")
    # กันชั้นสอง (อัปเดต 1.12.1): หน้าที่สารบัญอ้างถึงมีอยู่แต่อ่านข้อความไม่ออก (ฟอนต์เข้ารหัสผิดปกติ) = ยืนยันไม่ได้ ไม่ใช่ "ไม่พบ"
    appendix_unreadable = (_toc_target_page(toc_lines, appendix_toc_idx, N_APPENDIX, printed, pages, image_pages)
                           if toc_has_appendix and not has_appendix_body else None)
    if appendix_unreadable is not None:
        # ถ้อยคำแยกตามสาเหตุ (อัปเดต 1.13): หน้าเป็นรูปภาพทั้งหน้า (ภาคผนวกที่สแกน/วางเป็นภาพ) หรือฟอนต์เข้ารหัสผิดปกติ (1.12.1)
        # เจ้าของตัดสิน 25 พ.ย. 2569 เรื่องหน้าที่ระบบอ่านไม่ได้ "ขึ้นว่าไม่สามารถอ่านได้ ให้ staff ตรวจ สีส้ม"
        if page_text_unreadable(pages[appendix_unreadable]):
            unreadable_found = ('ระบบอ่านข้อความหน้านี้ไม่ออก (ฟอนต์เข้ารหัสผิดปกติ) จึงยืนยันไม่ได้ว่ามี "ภาคผนวก" '
                                'ตามที่สารบัญระบุ')
        else:
            unreadable_found = ('ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะหน้านี้เป็นรูปภาพ จึงยืนยันไม่ได้ว่ามี "ภาคผนวก" '
                                'ตามที่สารบัญระบุ')
        rep.add(UNCERTAIN_ZONE, "end_matter", page_ref(appendix_unreadable), unreadable_found,
                "เจ้าหน้าที่ตรวจด้วยตาว่าหน้านี้เป็นหัวข้อตามสารบัญ", "ตรวจด้วยตา", "UNCERTAIN.REVIEW")
    elif toc_has_appendix and not has_appendix_body:
        rep.add("RED", "front_matter", f"สารบัญ ({page_ref(appendix_toc_idx)})", "สารบัญระบุภาคผนวก (APPENDIX) แต่ไม่พบในเนื้อหาเล่ม",
                "สารบัญต้องตรงกับเนื้อหาจริง", "ลบออกจากสารบัญ หรือเพิ่มภาคผนวกในเล่ม", "FRONT.TOC")

    # ---------- ขนาด section ส่วนนำ ----------
    _p("ตรวจบทคัดย่อและกิตติกรรมประกาศ")
    # หน้าเส้นวาดเป็นขอบเขตของส่วนด้วย ไม่นับเป็นหน้าต่อของส่วนก่อนหน้า (อัปเดต 1.12.2 — เดิมบทคัดย่ออังกฤษ "กินพื้นที่ 4 หน้า")
    boundaries = sorted(set(sig_pages + abs_th_pages + abs_en_pages + ack_pages + toc_pages + list_pages)
                        | drawn_pages)
    first_chapter = body_ch[0][2] if body_ch else front_limit

    # เลขหน้าส่วนนำทุกหน้า (ไม่ใช่แค่ 2 หน้าลงนาม) — ตรวจได้เมื่อรู้ว่าเนื้อหาเริ่มหน้าไหน
    _check_front_page_numbers(
        rep, page_labels, page_ref,
        sig_pages[0] if sig_pages else 1,
        body_ch[0][2] if body_ch else None,
        front_label_style,
        page_texts=pages, reported=list(sig_label_reported) + scanned_sig, ignore=empty_pages)
    # ส่วนเนื้อหาและส่วนท้าย: หน้าที่มีข้อความแต่ไม่ได้พิมพ์เลขหน้า (อัปเดต 1.8) · หน้าแรกของบทแยกเป็นข้อของตัวเอง (อัปเดต 2.11.1)
    # บทละหนึ่งหัวบทแบบเดียวกับกฎชื่อบท (เลขบทซ้ำ เช่นช่องตาราง "บทที่ 5" = ใช้ตัวที่ชื่อตรงสารบัญ — pick_chapter_headings)
    _chapter_unnumbered = unnumbered_chapter_first_pages(
        pages, page_labels, pick_chapter_headings(body_ch, {c[0]: (_toc_chapter_title(c[3]),) for c in toc_ch}),
        edge_numbered, empty_pages)
    _report_unnumbered_chapter_pages(rep, _chapter_unnumbered, _first_label_held)
    if body_ch:
        _report_unnumbered_body_pages(rep, pages, page_labels, body_ch[0][2], edge_numbered,
                                      skip=empty_pages | {i for _n, i, _w in _chapter_unnumbered})

    def span_of(start):
        nxt = [b for b in boundaries if b > start] + [first_chapter]
        return max(1, min(nxt) - start)

    def section_span(group):
        """จำนวนหน้าของส่วน นับจากหน้าแรกถึงขอบเขตถัดไปที่ "ไม่ใช่หน้าของส่วนเดียวกัน" (อัปเดต 1.18)

        span_of หยุดที่ขอบเขตถัดไปทุกชนิด — หน้าที่สองของกิตติกรรมประกาศที่พิมพ์หัวข้อซ้ำ (ACKNOWLEDGEMENTS บนทั้งสองหน้า)
        ก็เป็นขอบเขต จึงนับได้ 1 หน้าแล้วไม่แจ้ง · นับตามลำดับส่วน ไม่ใช่เลขหน้าที่พิมพ์ (เจ้าของ 1 ธ.ค. 2569)
        """
        own = set(group)
        nxt = [b for b in boundaries if b > group[0] and b not in own] + [first_chapter]
        return max(1, min(nxt) - group[0])

    for grp_pages, gname, gmax in ((ack_pages, "กิตติกรรมประกาศ", 1),
                                    (abs_en_pages, "บทคัดย่อ (อังกฤษ)", 2),
                                    (abs_th_pages, "บทคัดย่อ (ไทย)", 2)):
        if grp_pages and gname == "กิตติกรรมประกาศ":
            # ส้มรอยืนยัน บอกจำนวนหน้าและช่วงหน้าที่พิมพ์จริง (อัปเดต 1.18 เจ้าของ 1 ธ.ค. 2569 "ถ้าเกิน 1 หน้าให้สีส้ม
            # แจ้งเตือนไว้ ... แต่ก็ต้องแจ้งเลขหน้าด้วย") · เลขหน้าที่เลื่อนออกไปไม่ทำให้ข้ออื่นพลาด — ส่วนนำหาจากหัวข้อ
            sp = section_span(grp_pages)
            if sp > gmax:
                span = page_span_text(page_ref(grp_pages[0]), page_ref(grp_pages[0] + sp - 1))
                rep.add(ACK_LENGTH_ZONE, "front_matter", f"กิตติกรรมประกาศ ({span})",
                        f"กิตติกรรมประกาศมี {sp} หน้า ({span})", f"กิตติกรรมประกาศต้องไม่เกิน {gmax} หน้า",
                        f"ตัดเนื้อหาให้เหลือ {gmax} หน้า", "FRONT.ACKNOWLEDGEMENTS")
        elif grp_pages:
            sp = span_of(grp_pages[0])
            if sp > gmax:
                rep.add("RED", "front_matter", front_span_location(gname, page_ref(grp_pages[0])),
                        f"กินพื้นที่ {sp} หน้า", f"{gname}ต้องไม่เกิน {gmax} หน้า",
                        "ตัดเนื้อหาให้สั้นลง", "FRONT.ABSTRACT")
    if abs_th_drawn is not None:
        # ส้มให้เจ้าหน้าที่ดูเอง ไม่มีข้อให้นักศึกษาแก้ (เจ้าของตัดสิน 25 พ.ย. 2569 "ขึ้นว่าไม่สามารถอ่านได้ ให้ staff ตรวจ สีส้ม")
        rep.add(UNCERTAIN_ZONE, "front_matter", f"บทคัดย่อภาษาไทย ({page_ref(abs_th_drawn)})",
                "ระบบอ่านข้อความหน้านี้ไม่ได้ เพราะข้อความเป็นภาพหรือเส้น ไม่ใช่ตัวอักษร",
                "เจ้าหน้าที่ตรวจข้อมูลบทคัดย่อภาษาไทยด้วยตา", "ตรวจด้วยตา", "UNCERTAIN.REVIEW")

    # ---------- กฎหน้าบทคัดย่อ (ตรวจทั้งช่วงของบทคัดย่อ ไม่ใช่แค่หน้าแรก) ----------
    abstract_idxs = sorted(set(abs_en_pages + abs_th_pages))
    # ส่วนท้ายเริ่มเลขหน้า 1 ใหม่ (1.34) — จำนวนหน้าในบทคัดย่อเทียบกับเลขหน้าสุดท้าย "ถ้านับต่อเนื่อง"
    count_last = (continuous_last_page(seq, back_restart, empty_pages) if back_restart else last_arabic)
    # "จำนวนหน้ารวม" เป็นค่าเดียวของทั้งเล่ม แต่พิมพ์ไว้ทั้งบทคัดย่อไทยและอังกฤษ
    # เดิมฟ้องหน้าละข้อ = ข้อความเดียวกันสองข้อ จึงเก็บผลไว้ก่อนแล้วรวมเป็นข้อเดียว
    # (ตามที่เจ้าหน้าที่สั่ง: ยุบได้ แต่ต้องบอกว่าเป็นหน้าไหนบ้าง)
    count_missing, count_wrong = [], []
    # บทคัดย่ออีกภาษาเริ่มต่อในหน้าเดียวกับท้ายบทคัดย่อแรก (อัปเดต 2.2) — แดงข้อเดียว แล้วอ่านบรรทัดที่ล้นไป (KEYWORDS
    # และจำนวนหน้า) เป็นของบทคัดย่อแรก ตัดออกจากบทคัดย่อที่สอง · ตรวจทั้งสองทาง เฉพาะสองส่วนที่อยู่ติดกัน
    _abs_spill, _abs_cut = {}, {}
    _abs_starts = sorted(s for s in (abs_en_idx, abs_th_idx) if s is not None)
    if len(_abs_starts) == 2 and _abs_starts[0] + span_of(_abs_starts[0]) == _abs_starts[1]:
        _abs_first, _abs_second = _abs_starts
        _abs_overflow = abstract_overflow_count(pages[_abs_second])
        if _abs_overflow:
            _abs_spill[_abs_first] = (_abs_second, pages[_abs_second].split('\n')[:_abs_overflow])
            _abs_cut[_abs_second] = _abs_overflow
            _report_abstract_new_page(rep, _abs_second == abs_th_idx, page_ref(_abs_second))
    for ai in abstract_idxs:
        span_pgs = list(range(ai, min(ai + span_of(ai), n)))
        lbl = f"{abstract_page_label(ai, abs_en_pages, abs_th_pages)} ({page_ref(ai)})"
        # บรรทัดของแต่ละหน้าในช่วง — ส่วนที่ล้นมาจากบทคัดย่ออื่นตัดออก ส่วนที่ล้นไปหน้าถัดไปนับรวม (อัปเดต 2.2)
        span_lines = [(sp, pages[sp].split('\n')[_abs_cut.get(sp, 0):]) for sp in span_pgs]
        if ai in _abs_spill:
            span_lines.append(_abs_spill[ai])
        # จำนวนหน้า "xxx pages / xxx หน้า" — ค้นทุกหน้าในช่วง (มักอยู่หน้าสุดท้ายของบทคัดย่อ)
        stated = abstract_page_count([raw for _sp, raws in span_lines for raw in raws])
        if stated is None:
            count_missing.append(lbl)
        elif count_last is not None and stated != count_last:
            count_wrong.append((lbl, stated))
        # keywords ≤5 — ค้นทุกหน้าในช่วง
        for sp, raws in span_lines:
            done_kw = False
            for kw_idx, raw in enumerate(raws):
                nl = norm(raw)
                if nl.startswith('KEYWORD') or nl.startswith(norm('คำสำคัญ')):
                    tail = raw.split(':', 1)[1] if ':' in raw else raw
                    # รายการ keyword ยาวเกินบรรทัดเดียวได้ — เล่มจริง (ก.ย. 2569)
                    # ฝั่งอังกฤษมี 6 คำ แต่คำที่ 5-6 ตกไปบรรทัดถัดไป ระบบอ่านแค่
                    # บรรทัดแรกจึงนับได้ 4 แล้วปล่อยผ่าน ทั้งที่ฝั่งไทยของเล่มเดียวกัน
                    # โดนฟ้อง 6 คำ — ต่อบรรทัดถัดไปจนถึงบรรทัด "N pages / N หน้า"
                    # ซึ่งปิดท้ายบทคัดย่อเสมอ (สำรวจ 5 เล่ม ไม่มีเล่มไหนต่างออกไป)
                    for more in raws[kw_idx + 1:kw_idx + 4]:
                        if not soft(more) or is_page_count_line(more):
                            break
                        tail += " " + more
                    kws = [k for k in re.split(r'[,;/]', tail) if k.strip()]
                    if len(kws) > 5:
                        rep.add(KEYWORD_COUNT_ZONE, "front_matter",
                                f"{abstract_page_label(ai, abs_en_pages, abs_th_pages)}"
                                f" ({page_ref(sp)})",
                                f"Keywords {len(kws)} คำ", "ไม่เกิน 5 คำตามประกาศ",
                                "ตัดให้เหลือไม่เกิน 5 คำ", "FRONT.KEYWORD_COUNT")
                    done_kw = True
                    break
            if done_kw:
                break

    if count_missing:
        rep.add(FRONT_FAILURE_ZONE, "front_matter", " และ ".join(count_missing),
                "ระบบไม่พบการระบุจำนวนหน้า (เช่น 123 pages / 123 หน้า)",
                "ท้ายบทคัดย่อต้องระบุจำนวนหน้ารวมของเล่ม", "ตรวจด้วยตา", "FRONT.ABSTRACT")
    if count_wrong:
        zone, where, found_count = _page_count_issue(count_wrong, count_last, continuous=bool(back_restart))
        rep.add(zone, "front_matter", where, found_count,
                "จำนวนหน้าที่ระบุต้องเท่ากับเลขหน้าสุดท้ายของเล่ม",
                "เจ้าหน้าที่ยืนยันเลขหน้าสุดท้ายจากไฟล์จริง แล้วให้แก้ตัวเลขให้ตรงทุกหน้าที่ระบุไว้",
                "FRONT.ABSTRACT")

    # พบข้อความตัวหนาในบทคัดย่อ = ข้อสังเกตสีเหลือง แต่ยังผ่านได้
    _stranded_at = {held_at: held for held_at, _list_at, held in stranded_headings}   # หัวข้อค้างท้ายหน้า (1.26)
    if abstract_idxs:
        try:
            with pdfplumber.open(pdf_path) as _pl:
                for ai in abstract_idxs:
                    abs_label = abstract_page_label(ai, abs_en_pages, abs_th_pages)
                    for abs_page_idx in range(ai, min(ai + span_of(ai), n)):
                        lines = _without_heading_line(_font_lines(_pl.pages[abs_page_idx]),
                                                      _stranded_at.get(abs_page_idx))
                        # ชื่อเรื่องบนหน้านี้ต้องชิดซ้ายและไม่หนา (แยกจากข้อสังเกตตัวหนาทั่วไป
                        # เพราะเป็นกฎเฉพาะของบรรทัดชื่อเรื่อง ไม่ใช่ทั้งหน้า)
                        _report_abstract_title_format(
                            rep, lines, f"{abs_label} ({page_ref(abs_page_idx)})")
                        _report_abstract_title_dots(
                            rep, lines, f"{abs_label} ({page_ref(abs_page_idx)})")
                        # ตัวหนาบนหน้าบทคัดย่อ: ย้ายจากข้อเหลือง FORMAT.ABSTRACT_BOLD ไปกฎตัวหนาส่วนนำ
                        # FORMAT.FRONT_BOLD (ส้ม หน้าละข้อ · อัปเดต 1.22 เจ้าของเลือก "ก" รวมบทคัดย่อ) — _report_front_bold
        except Exception:
            rep.add(UNCERTAIN_ZONE, "front_matter", "บทคัดย่อ",
                    "ระบบอ่านรูปแบบตัวหนาในบทคัดย่อไม่ได้",
                    "เจ้าหน้าที่ตรวจสอบรูปแบบตัวหนาในบทคัดย่อ",
                    "ตรวจด้วยตา", "UNCERTAIN.REVIEW")
    # ตัวหนาส่วนนำ หน้าปก → สารบัญ หน้าละข้อ (อัปเดต 1.22 · FORMAT.FRONT_BOLD ส้ม) — บทคัดย่อนับหน้าต่อด้วย
    _report_front_bold(
        rep, pdf_path, pages, page_ref, cover_idx, sig_pages,
        [(abstract_page_label(ai, abs_en_pages, abs_th_pages), p)
         for ai in abstract_idxs for p in range(ai, min(ai + span_of(ai), n))],
        ack_pages, toc_pages, list_pages, {held_at: held for held_at, _list_at, held in stranded_headings},
        {idx: near.line for near in near_headings for idx in near.pages})

    # ---------- เทียบข้อมูลอนุมัติ ----------
    _p("เทียบข้อมูลอนุมัติ (ชื่อเรื่อง/ชื่อนักศึกษา)")
    # ไม่มีการ์ด "ไฟล์ eThesis คนละคนกับเล่ม" และ "ไม่ได้กรอกข้อมูลอนุมัติ" แล้ว
    # (เจ้าหน้าที่สั่ง ก.ย. 2569) สองเรื่องนี้เป็นงานของเจ้าหน้าที่ ไม่ใช่ความผิดของเล่ม
    #   - ช่องข้อมูลอนุมัติว่าง: หน้าเว็บบังคับกรอก และ /check ปฏิเสธก่อนสร้างงาน
    #     (ใช้รายการเดียวกัน FRONT_MATTER_RULES["required_form_fields"]) จึงมาไม่ถึงตรงนี้
    #   - ไฟล์ eThesis ผิดคน: เทียบตามข้อมูลที่ให้มาตามปกติ ชื่อ/รหัส/ชื่อเรื่องที่ไม่ตรง
    #     จะขึ้นแดงให้เห็นเองว่าเลือกไฟล์ผิด **ห้ามข้ามการเทียบเงียบ ๆ** — วัดกับเล่มจริง
    #     เล่ม 1 คู่กับไฟล์ของเล่ม 3 ถ้าข้ามโดยไม่มีการ์ด จะได้ "ผ่าน" ทั้งที่ไม่ได้เทียบอะไรเลย
    # หน้าลงนาม 2 ที่หัวข้อเป็นหน้าที่ปรึกษา (อัปเดต 1.21.3) — กฎ template ไม่ต้องใช้ข้อมูลอนุมัติ ประเภทเล่มใช้ค่าอนุมัติถ้ามี
    # (ขั้นที่ 1 แสดงข้อนี้ใต้ช่อง บฑ.2 ด้วย — _signature_box_checks อัปเดต 1.24.1)
    _report_exam_page_advisory_heading(rep, sig_pages, pages, page_ref,
                                       (approved or {}).get("doc_type") or doc_type)
    # อัปเดต 2.6: บรรทัดประเภทเล่ม/"entitled" เหนือชื่อเรื่องบนหน้าลงนาม (แดง) · หัวข้อ "Committees" (เหลือง ข้อเดียวต่อเล่ม)
    # ข้ามหน้าที่ฟอนต์ทำข้อความเพี้ยน (หน้าสแกน/OCR ไม่อยู่ใน sig_pages แล้ว — scanned_signature_pages)
    _report_signature_type_lines(rep, sig_pages, pages, page_ref,
                                 (approved or {}).get("doc_type") or doc_type, set(font_damaged))
    # อัปเดต 2.7: บรรทัดประเภทเล่ม/"entitled" ที่สะกดผิด (แดง หน้าละข้อ) · ชื่อเรื่องที่อนุมัติใช้ตัดบรรทัดในชื่อเรื่องออก
    # ชื่อเรื่องที่อนุมัติ + ชื่อเรื่องบนหน้าปก ใช้ตัดบรรทัดในชื่อเรื่องออก ("HYPOTHESIS" "เครื่อง…" ไม่ใช่บรรทัดประเภท/เรื่องที่สะกดผิด)
    _report_signature_type_spelling(rep, sig_pages, pages, page_ref, (approved or {}).get("doc_type") or doc_type,
                                    [t for t in [norm((approved or {}).get(k)) for k in ("title_en", "title_th")]
                                     + [cover_title_key(cover_text)] if t], set(font_damaged))
    _report_committee_heading_plural(rep, sig_pages, pages, page_ref, set(font_damaged))
    # อัปเดต 2.9: นักศึกษาอยู่ช่องขวาบนสุด ฝั่งซ้ายไม่มีนักศึกษา (แดง ข้อเดียวต่อเล่ม) — ไม่ต้องใช้ข้อมูลอนุมัติ (ไม่มี = ชื่อบนปก)
    _report_student_slot(rep, pdf_path, sig_pages, pages, page_ref, signature_student_names(approved, pages),
                         set(font_damaged))
    # ข้อความประเภทงานบนปกเมื่อไม่มีข้อมูลอนุมัติ (อัปเดต 2.4) — มีข้อมูลอนุมัติ ตรวจตามประเภทที่อนุมัติข้างล่างแทน ไม่แจ้งซ้ำ
    if not approved:
        _report_cover_type_unapproved(rep, cover_text)
    if approved:
        A = approved
        program_language = A.get("program_language", "")

        # ---- ประเภทเล่ม: ทุกจุดที่เล่มเขียนประเภทไว้ ต้องตรงกับที่ได้รับอนุมัติ ----
        # ประเภทที่ใช้ตรวจคือค่าที่เจ้าหน้าที่เลือกในแบบฟอร์ม (main.py) ค่าที่อ่านได้จากไฟล์ eThesis
        # เป็นข้อมูลประกอบเมื่อต่างกัน — "เจ้าหน้าที่เปลี่ยนด้วยมือ ให้เชื่อเจ้าหน้าที่" (ก.ย. 2569)
        approved_type = A.get("doc_type", "")
        type_spots = [("หน้าปก", cover_text)] + [
            (f"หน้าลงนาม {k + 1} ({page_ref(idx)})", pages[idx]) for k, idx in enumerate(sig_pages)
        ] + [
            (f"{abstract_page_label(idx, abs_en_pages, abs_th_pages)} ({page_ref(idx)})", pages[idx])
            for idx in sorted(i for i in (abs_th_idx, abs_en_idx) if i is not None)
        ]
        type_rows, type_issues, cover_type = doc_type_check(
            approved_type, program_language, type_spots, A.get("doc_type_ethesis", ""))
        for where, status, detail in type_rows:
            rep.add_verification("ประเภทเล่ม", where, status, detail)
        for zone, *type_item in type_issues:
            rep.add(zone, "front_matter", *type_item, "FORM.DOC_TYPE")
        missing_cover_items = [
            (label, expected_text)
            for label, expected_text in cover_required_items(cover_type, program_language)
            # ต้องสะกดตรงทุกตัวรวมวรรณยุกต์/สระ/ำ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569) — ดู spelling_key
            if expected_text and not spelled_in(expected_text, cover_text)
        ]
        for label, expected_text in missing_cover_items:
            # ปกอังกฤษขาดแค่ "FOR THE DEGREE OF" หน้าชื่อปริญญาที่ถูกต้อง = ส้ม FORM.DEGREE_PREFIX (อัปเดต 1.17.3)
            cover_degree_en = soft(A.get("degree_cover_en", ""))
            printed = (english_degree_prefix_missing(cover_text, expected_text, cover_degree_en)
                       if program_language != "thai" and label == "ข้อความประเภทงาน" else "")
            if printed:
                _add_degree_prefix(rep, "หน้าปก", printed, ENGLISH_DEGREE_PREFIX.upper(),
                                   f"{ENGLISH_DEGREE_PREFIX.upper()} {cover_degree_en}")
                continue
            snippet, ratio = _best_cover_match(expected_text, cover_text)
            # เกณฑ์ 0.8: ข้อความพิมพ์ผิดเล็กน้อย (ตก S/สลับคำ) จะได้คะแนนสูงกว่านี้
            # ส่วนการบังเอิญไปตรง substring คนละบรรทัด (โดยเฉพาะไทย) จะต่ำกว่า
            if ratio >= 0.8 and snippet:
                found_msg = found_with_diff(
                    f"หน้าปกพิมพ์ \"{snippet}\" ไม่ตรงข้อความบังคับ ({label})",
                    analyze_diff(snippet, expected_text))
            else:
                found_msg = f"ไม่พบข้อความบังคับ ({label}) บนหน้าปก"
            rep.add(
                "RED", "front_matter", "หน้าปก",
                found_msg,
                f"ข้อความที่ถูกต้อง: \"{expected_text}\"",
                "แก้ข้อความบนหน้าปกให้ตรง template ทางการทุกตัวอักษร",
                "FRONT.COVER_REQUIRED",
            )
        if chapters_mode == "strict" and A.get("format") and str(option) != str(A["format"]):
            # บอกให้ครบว่า "เล่มเป็นแบบไหน / ต้องเป็นแบบไหน / แก้ตรงไหนได้บ้าง"
            # ของเดิมบอกแค่สองค่าเทียบกัน คนอ่านไม่รู้ว่าต้องแก้ฝั่งไหน
            rep.add("RED", "body", "โครงบท", f"เล่มจัดบทตามรูปแบบ {option}",
                    f"ข้อมูลอนุมัติระบุรูปแบบ {A['format']}",
                    f"แก้เล่มให้เป็นรูปแบบ {A['format']} หรือแก้ข้อมูลอนุมัติให้เป็นรูปแบบ {option}",
                    "FORM.APPROVED_MATCH")
        # โหมด free ใช้รูปแบบตามที่เลือกตรวจต่อ (resolve_option) จึงไม่เคยเทียบกับเล่มเลย
        # ตรวจทุกช่องในแบบฟอร์ม (ก.ย. 2569): เลือกรูปแบบผิดในโหมด free แล้วไม่มีอะไรฟ้อง
        # ยังต้องแจ้ง แต่เป็นสีส้ม — โหมดนี้ไม่บังคับชื่อบท การดูรูปแบบจากชื่อบทที่ 1
        # ("บทสรุป/SUMMARY" = รูปแบบ 2) จึงเชื่อได้น้อยกว่าโหมด strict
        if chapters_mode == "free" and A.get("format") and any(c[0] == 1 for c in body_ch):
            book_option = resolve_option(body_ch, None, "strict")
            if str(book_option) != str(A["format"]):
                rep.add("ORANGE", "body", "โครงบท", f"เล่มจัดบทตามรูปแบบ {book_option}",
                        f"ข้อมูลอนุมัติระบุรูปแบบ {A['format']}",
                        "โหมด free ระบบดูรูปแบบจากชื่อบทที่ 1 เท่านั้น เปิดเล่มดูว่าจัดบทตามรูปแบบใด "
                        "ถ้าไม่ตรงกับข้อมูลอนุมัติให้กดไม่ผ่าน",
                        "FORM.APPROVED_MATCH")

        thai_book = A.get("program_language") == "thai"

        ordered_front_sections = []
        if sig_pages:
            ordered_front_sections.append(("หน้าลงนาม", max(sig_pages)))
        if ack_pages:
            ordered_front_sections.append(("กิตติกรรมประกาศ", ack_pages[0]))
        if program_language == "thai":
            if abs_th_idx is not None:
                ordered_front_sections.append(("บทคัดย่อภาษาไทย", abs_th_idx))
            if abs_en_idx is not None:
                ordered_front_sections.append(("บทคัดย่อภาษาอังกฤษ", abs_en_idx))
        else:
            if abs_en_idx is not None:
                ordered_front_sections.append(("บทคัดย่อภาษาอังกฤษ", abs_en_idx))
            if program_language == "thai_english" and abs_th_idx is not None:
                ordered_front_sections.append(("บทคัดย่อภาษาไทย", abs_th_idx))
        if toc_pages:
            ordered_front_sections.append(("สารบัญ", toc_pages[0]))
        for list_idx in sorted(set(list_pages)):
            list_heading = next((line for line in top_lines(pages[list_idx], 8)
                                 if _toc_section_kind(line).startswith("list_")), "LIST OF ...")
            ordered_front_sections.append((_strip_toc_page_number(list_heading), list_idx))
        if body_ch:
            ordered_front_sections.append(("บทที่ 1/ส่วนเนื้อหา", body_ch[0][2]))
        actual_front_sections = sorted(ordered_front_sections, key=lambda item: item[1])
        if [name for name, _idx in actual_front_sections] != [name for name, _idx in ordered_front_sections]:
            actual_order = _ORDER_JOIN.join(
                f"{name} ({order_ref(page_idx)})" for name, page_idx in actual_front_sections
            )
            expected_order = _ORDER_JOIN.join(name for name, _idx in ordered_front_sections)
            rep.add(
                "RED", "front_matter", "ส่วนนำ",
                f"ลำดับที่พบ: {actual_order}",
                f"ลำดับที่ต้องเป็น: {expected_order}",
                "ย้ายแต่ละส่วนของส่วนนำให้เรียงตามลำดับที่กำหนด",
                "FRONT.ORDER",
            )

        # ต้องรู้ชื่อนักศึกษาก่อนตรวจชื่อเรื่อง — printed_title ใช้ชื่อนักศึกษาเป็น
        # ขอบล่างของบล็อกชื่อเรื่องบนหน้าปก (บรรทัดถัดจากชื่อเรื่องคือชื่อผู้เขียน)
        student_name = strip_name_prefix(A.get("student_name", ""))
        student_name_th = strip_name_prefix(A.get("student_name_th", ""))
        primary_student_name = student_name_th if thai_book else student_name

        main_title = (A.get("title_th") if thai_book else A.get("title_en")) or ""
        alt_title = "" if A.get("program_language") == "international" else \
            ((A.get("title_en") if thai_book else A.get("title_th")) or "")

        if main_title:
            spots = [("หน้าปก", cover_text)]
            for k2, i2 in enumerate(sig_pages):
                spots.append((f"หน้าลงนาม {k2+1} ({page_ref(i2)})", pages[i2]))
            main_abs = abs_th_idx if thai_book else abs_en_idx
            if main_abs is not None:
                spots.append((f"{abstract_page_label(main_abs, abs_en_pages, abs_th_pages)}"
                              f" ({page_ref(main_abs)})", pages[main_abs]))
            for spot_name, spot_text in spots:
                compared = compare_reference_text(spot_text, main_title, 'title')
                if compared['status'] != 'exact':
                    compared = _title_as_printed(compared, spot_text,
                                                 main_title, primary_student_name)
                else:
                    # พบชื่อเรื่องครบ แต่บล็อกชื่อเรื่องอาจมีคำเกินหน้า/หลัง (อัปเดต 2.10.1)
                    compared = title_with_surplus(compared, spot_text, main_title, primary_student_name)
                rep.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", spot_name,
                                     "pass" if compared['status'] == 'exact'
                                     else rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                     "" if compared['status'] == 'exact' else compared['actual'])
                if compared['status'] != 'exact':
                    rep.add("RED", "front_matter", spot_name,
                            title_mismatch_detail("ชื่อเรื่อง", compared, main_title),
                            f"ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: \"{main_title}\"",
                            "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")
        if alt_title:
            alt_abs = abs_en_idx if thai_book else abs_th_idx
            alt_lbl = "บทคัดย่อภาษาอังกฤษ" if thai_book else "บทคัดย่อภาษาไทย"
            if alt_abs is not None:
                compared = compare_reference_text(pages[alt_abs], alt_title, 'title')
                if compared['status'] != 'exact':
                    # หน้าบทคัดย่ออีกภาษาพิมพ์ชื่อนักศึกษาภาษานั้น — เดิมส่งชื่อภาษาหลัก บล็อกชื่อเรื่องจึงไม่หยุดที่บรรทัดชื่อ
                    # กินชื่อ ปริญญา และรายชื่อกรรมการมาด้วย คล้ายแค่ 0.36 แล้วแจ้ง "ไม่พบชื่อเรื่องภาษาอังกฤษ..." (เล่มจริง 16 พ.ย. 2569)
                    alt_student_name = student_name if thai_book else student_name_th
                    compared = _title_as_printed(compared, pages[alt_abs],
                                                 alt_title, alt_student_name or primary_student_name)
                else:
                    compared = title_with_surplus(compared, pages[alt_abs], alt_title,
                                                  (student_name if thai_book else student_name_th) or primary_student_name)
                rep.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", f"{alt_lbl} ({page_ref(alt_abs)})",
                                     "pass" if compared['status'] == 'exact'
                                     else rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                     "" if compared['status'] == 'exact' else compared['actual'])
                if compared['status'] != 'exact':
                    # บอกภาษาตรง ๆ และบอกว่าเป็นค่าในเล่ม — เจ้าหน้าที่ (ต.ค. 2569): ให้เขียนว่า
                    # "ชื่อเรื่องภาษาไทยในรูปเล่ม ไม่ตรงกับข้อมูลในระบบ" (เดิม "ชื่อเรื่องอีกภาษา...")
                    # ช่องว่างท้ายป้ายตามถ้อยคำของเจ้าหน้าที่ title_mismatch_detail ต่อ "ไม่ตรงกับ..." ทันที
                    alt_word = ("ชื่อเรื่องภาษาอังกฤษในรูปเล่ม " if thai_book
                                else "ชื่อเรื่องภาษาไทยในรูปเล่ม ")
                    rep.add("RED", "front_matter", f"{alt_lbl} ({page_ref(alt_abs)})",
                            title_mismatch_detail(alt_word, compared, alt_title),
                            f"ต้องตรงข้อมูลอนุมัติทุกตัวอักษร: \"{alt_title}\"",
                            "แก้ชื่อเรื่องให้ตรงข้อมูลในระบบ", "FORM.APPROVED_MATCH")
            elif not thai_book and abs_th_drawn is not None:
                # หน้ามีอยู่แต่ข้อความเป็นเส้นวาด (อัปเดต 1.12.2)
                rep.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", f"{alt_lbl} ({page_ref(abs_th_drawn)})",
                                     "skipped", "ไม่ได้ตรวจ — ข้อความเป็นภาพ")
            else:
                # ไม่มีหน้าบทคัดย่อภาษานั้นในเล่ม = ถูกฟ้องเป็นสีแดงในกฎ "ภาษาครบตามหลักสูตร"
                # อยู่แล้ว จึงไม่ฟ้องซ้ำด้วยข้อความที่ฟังเหมือนระบบอ่านไม่ได้
                rep.add_verification("ชื่อเรื่อง (ตาม บฑ.1)", alt_lbl, "skipped",
                                     "เล่มไม่มีหน้าบทคัดย่อภาษานี้")

        # ---------- หน้าปกและหน้าลงนามต้องมีชื่อเรื่องภาษาเดียว ----------
        # เจ้าหน้าที่ระบุ (ก.ย. 2569): เล่มภาษาไทยให้มีเฉพาะชื่อเรื่องภาษาไทย
        # เล่มภาษาอังกฤษให้มีเฉพาะชื่อเรื่องภาษาอังกฤษ ตรวจทั้งหน้าปกและหน้าลงนาม ขึ้นทีละหน้า
        # (ถ้อยคำตัด "ทั้งบนหน้าปกและหน้าลงนาม" ออก — อัปเดต 1.22 เจ้าของ 2 ธ.ค. 2569 "ลบคำว่า ทั้งบนหน้าปกและหน้าลงนาม")
        # (หน้าบทคัดย่อไม่เข้ากฎนี้ — เล่มสองภาษาต้องมีบทคัดย่อทั้งสองภาษาอยู่แล้ว)
        other_script = "en" if thai_book else "thai"
        other_lang_title = approved_title(A, other_script)
        if other_lang_title:
            other_word = "ภาษาอังกฤษ" if other_script == "en" else "ภาษาไทย"
            book_word = "ภาษาไทย" if thai_book else "ภาษาอังกฤษ"
            one_language_spots = [("หน้าปก", cover_text)] + [
                (f"หน้าลงนาม {k2 + 1} ({page_ref(i2)})", pages[i2])
                for k2, i2 in enumerate(sig_pages)
            ]
            for spot_name, spot_text in one_language_spots:
                printed_other = title_printed_on_page(spot_text, other_lang_title)
                if not printed_other:
                    continue
                rep.add("RED", "front_matter", spot_name,
                        f"หน้านี้มีชื่อเรื่อง{other_word}อยู่ด้วย",
                        f"เล่ม{book_word}ต้องมีเฉพาะชื่อเรื่อง{book_word}",
                        f"ลบชื่อเรื่อง{other_word}ออกจากหน้านี้",
                        "FRONT.TITLE_ONE_LANGUAGE")

        # ---------- หน้าบทคัดย่อต้องมีชื่อเรื่องเฉพาะภาษาของหน้านั้น ----------
        # template วางชื่อเรื่องภาษาเดียวไว้หัวหน้าบทคัดย่อแต่ละภาษา — หน้าอังกฤษขึ้นต้น
        # ด้วย "THESIS TITLE" หน้าไทยขึ้นต้นด้วย "หัวข้อวิทยานิพนธ์ภาษาไทย" เจ้าหน้าที่
        # ยืนยัน (ก.ย. 2569) จากเล่มจริงที่พิมพ์ชื่อเรื่องทั้งสองภาษาซ้อนกันบนหน้าบทคัดย่อไทย
        #
        # กฎข้างบนครอบไม่ถึง เพราะกฎนั้นตัดสินจาก "ภาษาของเล่ม" ส่วนหน้าบทคัดย่อสองหน้า
        # ตั้งใจใช้คนละภาษากันอยู่แล้ว จึงต้องตัดสินจาก "ภาษาของหน้า" ทีละหน้าแทน
        abstract_title_spots = [
            (abs_en_idx, "บทคัดย่อภาษาอังกฤษ", "ภาษาอังกฤษ", "thai", "ภาษาไทย"),
            (abs_th_idx, "บทคัดย่อภาษาไทย", "ภาษาไทย", "en", "ภาษาอังกฤษ"),
        ]
        for spot_idx, spot_label, page_word, wrong_script, wrong_word in abstract_title_spots:
            wrong_title = approved_title(A, wrong_script)
            if spot_idx is None or not wrong_title:
                continue
            printed_wrong = title_printed_on_page(pages[spot_idx], wrong_title)
            if not printed_wrong:
                continue
            rep.add("RED", "front_matter", f"{spot_label} ({page_ref(spot_idx)})",
                    f"หน้านี้มีชื่อเรื่อง{wrong_word}อยู่ด้วย",
                    f"หน้าบทคัดย่อ{page_word}ต้องมีเฉพาะชื่อเรื่อง{page_word}",
                    f"ลบชื่อเรื่อง{wrong_word}ออกจากหน้านี้",
                    "FRONT.TITLE_ONE_LANGUAGE")

        if ack_pages and (student_name_th if thai_book else student_name):
            ack_start = ack_pages[0]
            ack_page_indices = range(ack_start, min(ack_start + section_span(ack_pages), n))
            ack_lines = [
                soft(line)
                for page_idx in ack_page_indices
                for line in pages[page_idx].splitlines()
                if soft(line)
                and norm(line) not in N_ACK
                and not re.fullmatch(r'(?:\d{1,4}|[ivxlcdm]+|[ก-ฮ])', soft(line), re.I)
            ]
            # ชื่อผู้เขียนท้ายกิตติกรรมประกาศก็คือชื่อนักศึกษา จึงเทียบแบบ
            # "ไม่เอาคำนำหน้า" ตามกติกาเดียวกัน (บฑ. มียศ แต่เล่มมักพิมพ์แค่ชื่อ-สกุล)
            expected_ack_name = _strip_student_title(
                student_name_th if thai_book else person_name_sentence_case(student_name))
            exact_at_end, name_elsewhere, misspelled_at_end = ack_author_spelling(
                ack_lines, expected_ack_name, thai_book)
            if not exact_at_end:
                if misspelled_at_end:
                    found_ack = found_with_diff(
                        f'ชื่อผู้เขียนท้ายกิตติกรรมประกาศเขียนว่า "{misspelled_at_end}"',
                        analyze_diff(misspelled_at_end, expected_ack_name, dashes=True))
                elif name_elsewhere:
                    found_ack = "พบชื่อผู้เขียนในกิตติกรรมประกาศ แต่ไม่อยู่ในส่วนท้าย"
                else:
                    found_ack = "ไม่พบชื่อผู้เขียนในส่วนท้ายของกิตติกรรมประกาศ"
                rep.add(
                    "RED", "front_matter", f"กิตติกรรมประกาศ ({page_ref(ack_start)})",
                    found_ack,
                    f"ท้ายกิตติกรรมประกาศต้องเป็นชื่อผู้เขียน \"{expected_ack_name}\"",
                    f"เพิ่มหรือแก้ชื่อผู้เขียนท้ายกิตติกรรมประกาศเป็น \"{expected_ack_name}\"",
                    "FRONT.ACK_AUTHOR",
                )
            else:
                # ชื่อถูกแล้วแต่มีคำนำหน้านาม = เหลือง เล่มผ่านได้ ถ้อยคำเดียวกับหน้าลงนาม (อัปเดต 2.5.2 เจ้าของ 27 ธ.ค. 2569
                # "เช็คที่ชื่อเป้นหลัก แต่ถ้ามีคำนำหน้านาม สีเหลือง") — ตัวพิมพ์เล็ก-ใหญ่ของชื่อหน้านี้ไม่ตรวจ (1.25.3)
                ack_title = ack_author_title(ack_lines, expected_ack_name)
                if ack_title:
                    printed_ack = _printed_student_name("\n".join(ack_lines[-8:]), expected_ack_name) or expected_ack_name
                    rep.add(
                        "YELLOW", "front_matter", f"กิตติกรรมประกาศ ({page_ref(ack_start)})",
                        f'ชื่อนักศึกษาบนหน้านี้พิมพ์ว่า "{ack_title} {printed_ack}" มีคำนำหน้านาม "{ack_title}" ซึ่งหน้านี้ต้องไม่มี',
                        f"ท้ายกิตติกรรมประกาศต้องเป็นชื่อผู้เขียน \"{expected_ack_name}\"",
                        f"แก้ชื่อนักศึกษาบนหน้านี้เป็น \"{expected_ack_name}\"",
                        "FRONT.ACK_AUTHOR",
                    )

        if primary_student_name:
            # เทียบ "ชื่อ-สกุล" อย่างเดียว ไม่เอาคำนำหน้า/ยศ ตามที่เจ้าหน้าที่กำหนด
            # (บฑ. ของเล่มที่ 9 เขียน "พ.จ.ต. ณัชนพ เพชรสุข" แต่เล่มพิมพ์แค่ชื่อ-สกุล
            #  เดิมฟ้องแดง 5 ตำแหน่งจากสาเหตุเดียวกันหมด)
            core_name = _strip_student_title(primary_student_name)
            name_spots = [("หน้าปก", cover_idx, "cover")] + [
                (f"หน้าลงนาม {k + 1} ({page_ref(idx)})", idx, "signature")
                for k, idx in enumerate(sig_pages)
            ]
            for spot_name, spot_idx, spot_kind in name_spots:
                compared = compare_reference_text(pages[spot_idx], core_name, 'student_name')
                if compared['status'] != 'exact':
                    # ช่องของชื่อชี้ได้จากโครงสร้างของหน้า — ต้องรายงานสิ่งที่พิมพ์อยู่
                    # ตรงนั้นจริง ไม่ใช่บรรทัดไหนก็ได้ทั้งหน้าที่คล้ายชื่อที่สุด
                    printed_name = (
                        cover_printed_name(pages[spot_idx],
                                           approved_title(A, "thai" if thai_book else "en"))
                        if spot_kind == "cover"
                        else signature_printed_name(pages[spot_idx]))
                    if printed_name:
                        compared = compare_values(printed_name, core_name, 'student_name')
                if compared['status'] != 'exact':
                    # ชื่อที่บอกให้แก้ต้องอยู่ในรูปแบบตัวพิมพ์ของหน้านั้น — หน้าลงนามเป็น
                    # Sentence Case ไม่ใช่ UPPERCASE ตามข้อมูลอนุมัติ (เจ้าหน้าที่สั่ง 19 ต.ค. 2569)
                    # ไม่งั้นนักศึกษาแก้ตัวสะกดแล้วกลายเป็นตัวพิมพ์ผิดแทน
                    shown_name = core_name
                    if re.search(r'[A-Za-z]', core_name):
                        shown_name = (core_name.upper()
                                      if _STUDENT_NAME_STYLE[spot_kind][0] == "upper"
                                      else person_name_sentence_case(core_name))
                    rep.add_verification("ชื่อนักศึกษา", spot_name,
                                         rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                         compared['actual'])
                    rep.add("RED", "front_matter", spot_name,
                            mismatch_detail("ชื่อนักศึกษา", compared, shown_name),
                            f"ต้องสะกดตรงข้อมูลอนุมัติทุกหน้า: \"{shown_name}\"",
                            "แก้การสะกดชื่อ", "FORM.APPROVED_MATCH")
                    continue
                _report_student_name_style(rep, pages[spot_idx], core_name, spot_name,
                                           "ชื่อนักศึกษา", spot_kind,
                                           "FORM.APPROVED_MATCH")

        # ---------- หน้าที่ระบบอ่านตัวเลขไม่ออก ----------
        # ฟอนต์ย่อยที่ตาราง ToUnicode ผิดทำให้ตัวเลขบนหน้ากลายเป็นตัวอักษรอังกฤษ
        # ถ้าปล่อยไว้ หน้านั้นจะโดนฟ้องแดงสองข้อพร้อมกัน (ชื่อสะกดผิด + ไม่พบรหัส)
        # แล้วสั่งให้นักศึกษาแก้ข้อความที่ถูกต้องอยู่แล้ว
        #
        # แต่ "หน้ากระดาษถูกต้องทุกตัวอักษร" — เรนเดอร์หน้านั้นออกมาดูแล้วเห็นรหัส
        # 6437028 ชัดเจน คนอ่านไม่มีทางเห็นความผิดปกติ เสียแค่การดึงข้อความ
        # (PyMuPDF ซึ่งเป็นคนละเอนจินกับ pdfplumber ก็ได้ JKLMNOP เหมือนกัน
        #  แปลว่าตาราง ToUnicode ในไฟล์ผิดจริง ไม่ใช่ตัวอ่านของเราเพี้ยน)
        # เจ้าหน้าที่จึงสั่ง (ก.ย. 2569) ว่า "ปล่อยผ่าน ทำเพียงแจ้งบอกว่าเกิดปัญหาอะไร
        # ให้เจ้าหน้าที่ทราบและต้องไปดูเอง" — บันทึกเป็นข้อมูลประกอบ ไม่ใช่จุดผิด
        # และต้องมีคำสั่งให้เปิดหน้านั้นดูด้วยตาอยู่ในบรรทัดเดียวกัน ไม่งั้นเจ้าหน้าที่
        # อ่านแล้วไม่รู้ว่าต้องทำอะไรต่อ ดู RULES_AND_SOURCES.md หัวข้อเดียวกัน
        unreadable_digit_pages = {}
        for _aidx in (abs_en_idx, abs_th_idx):
            if _aidx is None:
                continue
            _misread = unreadable_id_digits(pages[_aidx], soft(A.get("student_id", "")),
                                            (student_name, student_name_th))
            if _misread:
                unreadable_digit_pages[_aidx] = _misread
        # เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่า "หน้าไหนเพี้ยนควรแจ้ง" — เดิมบอกเฉพาะหน้า
        # บทคัดย่อที่อ่านรหัสนักศึกษาไม่ออก ส่วนหน้าอื่นเงียบสนิท เล่มจริงเล่มหนึ่ง
        # เพี้ยน 38 หน้า แต่รายงานพูดถึงหน้าเดียว
        if font_damaged:
            _shown = ", ".join(page_ref(i) for i in font_damaged[:12])
            if len(font_damaged) > 12:
                _shown += f" และอีก {len(font_damaged) - 12} หน้า"
            rep.add_info("-", f"ฟอนต์ในไฟล์ทำให้ระบบอ่านข้อความเพี้ยน {len(font_damaged)} หน้า",
                         f"หน้าที่พบคือ {_shown} "
                         "หน้ากระดาษแสดงผลถูกต้องตามปกติ เสียเฉพาะการดึงข้อความออกจากไฟล์ "
                         "กรุณาเปิดหน้าเหล่านี้ดูด้วยตาอีกครั้ง")
        for _aidx, _misread in sorted(unreadable_digit_pages.items()):
            _loc = (f"{abstract_page_label(_aidx, abs_en_pages, abs_th_pages)}"
                    f" ({page_ref(_aidx)})")
            # การ์ดสีส้ม มีปุ่ม ✓/✗ (เจ้าหน้าที่สั่ง ก.ย. 2569) — เดิมเป็นข้อมูลประกอบตามกติกา
            # "ฟอนต์เพี้ยนปล่อยผ่าน" แต่เจ้าหน้าที่ที่เปิดหน้าจริงแล้วพบว่ารหัสพิมพ์ผิดจริง
            # ไม่มีปุ่มส่งเข้าข้อความสรุป และตารางผลเทียบขึ้นสีส้มโดยไม่มีการ์ดคู่กัน
            rep.add(FONT_UNREADABLE_ZONE, "front_matter", _loc,
                    "ระบบอ่านรหัสนักศึกษาบนหน้านี้ไม่ออก เพราะฟอนต์ในไฟล์ทำให้ตัวเลข"
                    f'ถูกดึงออกมาเป็น "{_misread}"',
                    f'รหัสนักศึกษาต้องเป็น "{soft(A.get("student_id", ""))}"',
                    "เปิดหน้านี้ดูรหัสนักศึกษาด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน",
                    "FORM.FONT_UNREADABLE")

        # ชื่อนักศึกษาในบทคัดย่อ: ไม่พบ = 🔴, มีคำนำหน้า = 🟠
        if A.get("program_language") in ("thai", "thai_english"):
            name_checks = [
                (student_name_th, abs_th_idx, "บทคัดย่อภาษาไทย", "ชื่อภาษาไทย"),
                (student_name, abs_en_idx, "บทคัดย่อภาษาอังกฤษ", "ชื่อภาษาอังกฤษ"),
            ]
        else:
            name_checks = [(student_name, abs_en_idx, "บทคัดย่อ", "ชื่อนักศึกษา")]
        for nm3, aidx, albl, nlbl in name_checks:
            # ไม่มีชื่อให้เทียบ = ข้าม ไม่ขึ้นการ์ด — ช่องชื่อบังคับกรอกทั้งหน้าเว็บและ /check
            # (FRONT_MATTER_RULES["required_form_fields"]) เล่มจึงถูกปฏิเสธก่อนถึงตรงนี้
            # เดิมมีการ์ดแดง "ไม่ได้กรอก...ของนักศึกษาในฟอร์ม" ซึ่งขึ้นผ่านหน้าเว็บไม่ได้
            # เจ้าหน้าที่ยืนยันให้เอาออก (ก.ย. 2569) เหมือนการ์ด "ไม่ได้กรอกข้อมูลอนุมัติ"
            if not nm3:
                continue
            if aidx is None and albl == "บทคัดย่อภาษาไทย" and abs_th_drawn is not None:
                rep.add_verification("ชื่อนักศึกษา", f"{albl} ({page_ref(abs_th_drawn)})", "skipped",
                                     "ไม่ได้ตรวจ — ข้อความเป็นภาพ")
                continue
            if aidx is None:
                # เล่มไม่มีหน้าบทคัดย่อภาษานี้ — กฎ "ภาษาครบตามหลักสูตร" ฟ้องแดงไปแล้ว
                rep.add_verification("ชื่อนักศึกษา", albl, "skipped",
                                     f"เล่มไม่มีหน้า{albl}")
                continue
            core3 = _strip_student_title(nm3)
            compared = compare_reference_text(pages[aidx], core3, 'student_name')
            if aidx in unreadable_digit_pages and compared['status'] != 'exact':
                # หน้าที่ฟอนต์เสีย ตรวจ "สิ่งที่อ่านได้" ตามปกติ ชื่อที่ตรงก็ผ่าน (เล่มจริงเทียบ
                # ชื่อไทยได้ 1.00 เต็มบนหน้าเดียวกับที่อ่านตัวเลขไม่ออก) ส่วนชื่อที่เทียบไม่ตรง
                # แยกไม่ออกว่าเล่มพิมพ์ผิดหรือระบบอ่านมาไม่ครบ จึงเป็นการ์ดส้มให้เจ้าหน้าที่ดู
                # หน้าจริง ไม่ใช่แดง — เดิมข้ามเงียบ ๆ ไม่มีการ์ด (เจ้าหน้าที่สั่ง ก.ย. 2569
                # ให้ฟอนต์เพี้ยนเป็นสีส้ม และกฎทั้งหน้าต้องไปทางเดียวกัน)
                rep.add_verification("ชื่อนักศึกษา", f"{albl} ({page_ref(aidx)})",
                                     "pending", "ระบบอ่านข้อความบนหน้านี้ไม่ครบ")
                rep.add(FONT_UNREADABLE_ZONE, "front_matter", f"{albl} ({page_ref(aidx)})",
                        f'{nlbl}ที่ระบบอ่านได้คือ "{compared["actual"]}" '
                        "ซึ่งอาจเพี้ยนเพราะฟอนต์ในไฟล์",
                        f'{nlbl}ต้องเป็น "{core3}"',
                        "เปิดหน้านี้ดูชื่อด้วยตา ถ้าพิมพ์ถูกต้องให้กดผ่าน",
                        "FORM.FONT_UNREADABLE")
                continue
            if compared['status'] != 'exact':
                # ช่องของชื่อบนหน้าบทคัดย่อคือข้อความหน้ารหัสนักศึกษา ต้องรายงานสิ่งที่
                # พิมพ์อยู่ตรงนั้นจริง ไม่ใช่บรรทัดที่คล้ายชื่อที่สุดทั้งหน้า
                printed_name = abstract_printed_name(pages[aidx])
                if printed_name:
                    compared = compare_values(printed_name, core3, 'student_name')
                elif compared['status'] == 'mismatch':
                    # ไม่มีบรรทัดชื่อ-รหัส และไม่มีบรรทัดไหนคล้ายชื่อ = ไม่พบชื่อ ไม่ใช่ชื่อผิด — เดิมยกประโยคในบทคัดย่อ
                    # มาอ้างว่าเป็นชื่อนักศึกษา (เล่มจริง 31 ต.ค. 2569)
                    compared['not_found'] = True
            if compared['status'] != 'exact':
                rep.add_verification("ชื่อนักศึกษา", f"{albl} ({page_ref(aidx)})",
                                     rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                     f"ไม่พบ{nlbl}บนหน้านี้" if compared.get('not_found') else compared['actual'])
                rep.add("RED", "front_matter", f"{albl} ({page_ref(aidx)})",
                        mismatch_detail(f"{nlbl}", compared, core3) if not compared.get('not_found')
                        else f"ไม่พบ{nlbl}บนหน้านี้",
                        f"{nlbl}ของนักศึกษาในหน้า{albl}ต้องสะกดตรงข้อมูลอนุมัติ: \"{core3}\"",
                        "ตรวจการสะกด", "FORM.APPROVED_MATCH")
            else:
                _report_student_name_style(rep, pages[aidx], core3,
                                           f"{albl} ({page_ref(aidx)})", nlbl,
                                           "abstract", "FORM.APPROVED_MATCH")
                # ชื่อสะกดถูก แต่ต้องอยู่ "บรรทัดเดียวกับรหัส" ตาม template ด้วย
                # (template กำหนดบรรทัดเดียวว่า "ชื่อ นามสกุล  รหัส  รหัสหลักสูตร/ระดับ")
                _check_student_line_pairs_name_with_id(
                    rep, pages[aidx], core3, soft(A.get("student_id", "")),
                    f"{albl} ({page_ref(aidx)})", nlbl)

        # รหัสนักศึกษา = เลข 7 หลัก + รหัสหลักสูตร (เช่น "6838141 SHSS/M") ต้องตรวจทั้งชุด
        # และต้องปรากฏในบทคัดย่อ "ทุกภาษาที่เล่มมี" (นานาชาติมีเฉพาะอังกฤษ)
        student_id = soft(A.get("student_id", ""))
        if student_id:
            digits_only = re.sub(r'\D', '', student_id)
            cover_digits = re.sub(r'[^\d]', '', cover_text)
            if digits_only and digits_only in cover_digits:
                rep.add_verification("รหัสนักศึกษา", "หน้าปก (ต้องไม่มีรหัส)", "fail",
                                     "พบรหัสบนหน้าปก")
                rep.add("RED", "front_matter", "หน้าปก",
                        f"พบรหัสนักศึกษา {student_id} ต่อท้าย/อยู่ใกล้ชื่อนักศึกษา",
                        "หน้าปกต้องแสดงเฉพาะชื่อ-นามสกุล โดยไม่มีรหัสนักศึกษา",
                        "ลบรหัสนักศึกษาออกจากหน้าปก", "FRONT.COVER")
            else:
                rep.add_verification("รหัสนักศึกษา", "หน้าปก (ต้องไม่มีรหัส)", "pass")

            abstract_spots = [(abs_en_idx, "บทคัดย่ออังกฤษ"), (abs_th_idx, "บทคัดย่อไทย")]
            if not any(idx is not None for idx, _ in abstract_spots):
                rep.add_verification("รหัสนักศึกษา", "บทคัดย่อ", "skipped",
                                     "ระบบหาหน้าบทคัดย่อไม่เจอ")
            for abs_idx, abs_label in abstract_spots:
                if abs_idx is None and abs_label == "บทคัดย่อไทย" and abs_th_drawn is not None:
                    rep.add_verification("รหัสนักศึกษา", f"{abs_label} ({page_ref(abs_th_drawn)})", "skipped",
                                         "ไม่ได้ตรวจ — ข้อความเป็นภาพ")
                    continue
                if abs_idx is None:
                    continue
                loc = f"{abs_label} ({page_ref(abs_idx)})"
                if abs_idx in unreadable_digit_pages:
                    rep.add_verification("รหัสนักศึกษา", loc, "pending",
                                         "ระบบอ่านตัวเลขบนหน้านี้ไม่ออก")
                    continue
                if norm(student_id) in norm(pages[abs_idx]):
                    rep.add_verification("รหัสนักศึกษา", loc, "pass")
                else:
                    # เล่มพิมพ์รหัสมาแต่ผิดตัวเลข กับเล่มไม่มีรหัสเลย เป็นคนละเรื่องกัน
                    # ถ้าเจอรหัสบนหน้า ต้องบอกว่าเล่มพิมพ์ว่าอะไรและต่างตรงไหน ไม่ใช่
                    # บอกลอย ๆ ว่า "ไม่พบรหัสนักศึกษา" ซึ่งอ่านแล้วนึกว่าระบบหาไม่เจอ
                    printed = _closest_student_id(pages[abs_idx], student_id)
                    thai_digits = thai_numeral_student_id(printed, student_id, abs_label)
                    if thai_digits:
                        rep.add_verification("รหัสนักศึกษา", loc, "fail", printed)
                        rep.add("RED", "front_matter", loc, *thai_digits,
                                "FORM.APPROVED_MATCH")
                        continue
                    if printed:
                        # ถ้อยคำเจ้าของ (5 พ.ย. 2569): "รหัสนักศึกษาผิด ไม่ตรงกันกับในระบบ ให้แก้เป็น......." แทนการยกรหัสที่พิมพ์และชี้จุดต่าง
                        rep.add_verification("รหัสนักศึกษา", loc, "fail", printed)
                        rep.add("RED", "front_matter", loc, "รหัสนักศึกษาผิด ไม่ตรงกันกับในระบบ",
                                f'ให้แก้เป็น "{student_id}"', "", "FORM.APPROVED_MATCH")
                        continue
                    if printed:
                        # ชี้จุดต่างเฉพาะตอนที่ต่างกันจุดเดียว (พิมพ์ผิดหลักเดียว)
                        # ถ้าเป็นคนละรหัสกันคนละเรื่อง การไล่ทีละตัวอักษรจะได้
                        # "ต่างที่ 1 และ ขาด 35 และ มี 17 เกินมา" ซึ่งอ่านไม่รู้เรื่อง
                        # กว่าการดูรหัสเต็มสองอันเทียบกันเอง
                        analysis = analyze_diff(printed, student_id)
                        found_msg = f'บรรทัดชื่อนักศึกษาพิมพ์รหัสว่า "{printed}"'
                        if analysis.text and " และ " not in analysis.text:
                            found_msg = found_with_diff(found_msg, analysis)
                        detail = printed
                    else:
                        found_msg = ("ไม่พบรหัสนักศึกษาบนหน้านี้ "
                                     "(ต้องมีทั้งตัวเลขและรหัสหลักสูตร)")
                        detail = f"ไม่พบรหัส {student_id}"
                    rep.add_verification("รหัสนักศึกษา", loc, "fail", detail)
                    rep.add("RED", "front_matter", loc, found_msg,
                            f"บรรทัดชื่อนักศึกษาใน{abs_label}ต้องมีรหัส \"{student_id}\"",
                            "", "FORM.APPROVED_MATCH")

        # ชื่อปริญญาแยกตามตำแหน่งที่ใช้ตรวจ (ตามข้อมูลอนุมัติจาก eThesis):
        #   หน้าปก      = ต้นฉบับ eThesis ตรง ๆ (อังกฤษเป็นตัวพิมพ์ใหญ่)
        #   หน้าลงนาม   = Sentence case สำหรับเล่มอังกฤษ / ภาษาไทยคงเดิม
        #   บทคัดย่อ    = ตัวย่อ (ดู _check_degree_abbr ด้านล่าง)
        # เล่มหลักสูตรไทย ปก/หน้าลงนามเป็นภาษาไทย นอกนั้นใช้ชุดภาษาอังกฤษ
        cover_degree = soft(A.get("degree_cover_th" if thai_book else "degree_cover_en", ""))
        sig_degree = soft(A.get("degree_sig_th" if thai_book else "degree_sig_en", ""))

        # ประโยคตายตัวของ template หน้าลงนาม ต้องอยู่ครบ ไม่ใช่แค่ชื่อปริญญาถูก
        # template ทางการเขียนทั้งสองหน้าเป็น "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่ง..." ถูกต้องอันเดียว
        # (ดู ethesis_rules.py) เล่มที่พิมพ์แบบสั้นจึงไม่ตรง template
        sig_template = (SIGNATURE_TEMPLATE_TH if thai_book else SIGNATURE_TEMPLATE_EN)
        for k, idx in enumerate(sig_pages):
            _report_signature_template(
                rep, f"หน้าลงนาม {k + 1} ({page_ref(idx)})", pages[idx],
                sig_template, sig_degree, thai_book)
        if cover_degree or sig_degree:
            degree_spots = []
            if cover_degree:
                # หน้าปกวางชื่อปริญญาไว้บรรทัดของมันเอง จึงตรวจคำเกินได้
                degree_spots.append(("หน้าปก", cover_text, cover_degree, True,
                                     cover_degree_line_expected(cover_degree, thai_book)))
            if sig_degree:
                # เล่มอังกฤษวางชื่อปริญญาไว้กลางประโยค template ("for the degree of ...")
                # มีคำอื่นล้อมรอบโดยชอบ จึงตรวจคำเกินไม่ได้ · เล่มไทยวาง "ปริญญา..." ไว้
                # บรรทัดของมันเองเหมือนหน้าปก จึงตรวจคำเกินด้วยกฎเดียวกัน (เจ้าหน้าที่ ต.ค. 2569:
                # หน้าลงนามพิมพ์ "ปริญญาสาธารณสุขศาสตร์มหาบัณฑิต (ภาคพิเศษ)" "ต้องผิดกฎเดียวกับ"
                # หน้าปก — เดิมผ่านเพราะถามแค่ว่ามีชื่อปริญญาอยู่บนหน้าไหม)
                degree_spots.extend((f"หน้าลงนาม {k + 1} ({page_ref(idx)})", pages[idx],
                                     sig_degree, thai_book,
                                     cover_degree_line_expected(sig_degree, True)
                                     if thai_book else sig_degree)
                                    for k, idx in enumerate(sig_pages))
            for spot_name, spot_text, expected_degree, own_line, expected_line in degree_spots:
                compared = compare_reference_text(spot_text, expected_degree, 'degree', degree_line=True)
                extras = degree_line_extras(spot_text, expected_degree) if own_line else ""
                if extras:
                    # ตรงเป๊ะแต่มีคำเกิน = แดง (เจ้าหน้าที่สั่ง ก.ย. 2569) ต้องมาก่อน
                    # กิ่ง exact เพราะ exact ตอบแค่ว่า "มีข้อความนี้อยู่บนหน้า"
                    rep.add_verification("ชื่อปริญญา", spot_name, "fail",
                                         f"มีข้อความเกิน: {extras}")
                    # ยกทั้งบรรทัดมาให้ดู แล้วบอกว่าบรรทัดนี้ต้องเป็นอะไรตาม template
                    # (ของเดิมเรียกทั้งบรรทัดว่า "ข้อความเกิน" ทั้งที่ส่วนใหญ่ของบรรทัดถูกต้อง)
                    rep.add("RED", "front_matter", spot_name,
                            f'บรรทัดชื่อปริญญาในเล่มเขียนว่า "{extras}"',
                            f'บรรทัดนี้ต้องเป็น "{expected_line}" เท่านั้น '
                            "ไม่มีคำอื่นต่อท้าย",
                            "ลบข้อความเกินออกจากบรรทัดชื่อปริญญา", "FORM.APPROVED_MATCH")
                    continue
                # ตัวอักษรตรงทุกตัวแต่ขาดวงเล็บ = แดงข้อเดียวต่อหน้า (อัปเดต 2.11) · ขาดคำว่า "ปริญญา" ด้วย = ส้มเดิมอีกข้อ ไม่รวมกัน
                if compared['status'] == 'exact' and _degree_brackets_spot(
                        rep, spot_name, spot_text, expected_degree, expected_line, thai_book and own_line):
                    continue
                if compared['status'] == 'exact':
                    # เล่มหลักสูตรไทย: ชื่อตรงแต่ไม่มีคำว่า "ปริญญา" นำหน้า = ส้ม (อัปเดต 1.14) · เล่มอังกฤษ ("for the degree of") ไม่อยู่ในกฎนี้
                    if thai_book and own_line and _report_degree_prefix(rep, spot_name, spot_text,
                                                                        expected_degree, expected_line):
                        continue
                    rep.add_verification("ชื่อปริญญา", spot_name, "pass")
                    continue
                if degree_differs_only_in_spacing(expected_degree, spot_text):
                    # ตัวอักษรครบทุกตัว ต่างเฉพาะเครื่องหมายวรรคตอน/การเว้นวรรค
                    # (เช่น "M.Sc. ()" กับ "M.Sc.()") = ข้อสังเกตสีเหลือง ผ่านได้
                    # ตามที่เจ้าหน้าที่กำหนด ส.ค. 2569
                    rep.add_verification("ชื่อปริญญา", spot_name, "notice",
                                         "ต่างเฉพาะวรรคตอน/ช่องว่าง")
                    rep.add(DEGREE_SPACING_ZONE, "front_matter", spot_name,
                            f'พบชื่อปริญญาแต่เครื่องหมายวรรคตอน/ช่องว่างต่างจากข้อมูลอนุมัติ: "{compared["actual"]}"',
                            f"ข้อมูลอนุมัติ: \"{expected_degree}\"",
                            "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้", "FORM.DEGREE_SPACING")
                else:
                    rep.add_verification("ชื่อปริญญา", spot_name,
                                         rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                         compared['actual'])
                    rep.add("RED", "front_matter", spot_name,
                            mismatch_detail("ชื่อปริญญา", compared, expected_degree),
                            f"ต้องเป็น \"{expected_degree}\"",
                            "แก้ชื่อปริญญาให้ตรงข้อมูลอนุมัติ", "FORM.APPROVED_MATCH")

        # ตรวจชื่อปริญญาแบบย่อในบทคัดย่อ — เล่มหลักสูตรไทย/ไทย-อังกฤษ ต้องตรวจทั้ง
        # บทคัดย่ออังกฤษ (M.Sc./Ph.D.) และบทคัดย่อไทย (วท.ม./ปร.ด.) จึงทำเป็น helper
        # ตัวย่อ = ค่าที่เจ้าหน้าที่กรอกในฟอร์มเสมอ — ช่องว่างไม่ถึงตรงนี้ เพราะฟอร์มและ /check บังคับกรอกช่องตัวย่อของ
        # บทคัดย่อทุกภาษาที่หลักสูตรมี และทุกภาษาที่มีชื่อปริญญา (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569)
        def _check_degree_abbr(abbr, abstract_idx, lang):
            if abbr and abstract_idx is None and lang == "บทคัดย่อไทย" and abs_th_drawn is not None:
                rep.add_verification("ชื่อปริญญา", f"ชื่อย่อใน{lang} ({page_ref(abs_th_drawn)})", "skipped",
                                     "ไม่ได้ตรวจ — ข้อความเป็นภาพ")
                return
            if not abbr or abstract_idx is None:
                return
            abstract_text = _without_running_head(pages[abstract_idx])
            compared = compare_reference_text(abstract_text, abbr, 'degree', degree_line=True, abstract=True)
            vloc = f"ชื่อย่อใน{lang} ({page_ref(abstract_idx)})"
            box = f"{lang} ({page_ref(abstract_idx)})"
            # ต้องตรวจคำเกินก่อนทุกกิ่ง — ของเดิมตรวจเฉพาะตอนเทียบได้ exact และเทียบ
            # ด้วย substring ดิบ ๆ เล่มที่เว้นวรรคต่างด้วย ("Dr.PH (PUBLIC HEALTH)"
            # กับ "Dr. P.H.") จึงหลุดไปกิ่ง "ต่างเฉพาะวรรคตอน" แล้วได้เหลืองผ่าน
            extras = degree_line_extras(abstract_text, abbr, abstract=True)
            if extras:
                rep.add_verification("ชื่อปริญญา", vloc, "fail",
                                     f"มีข้อความเกิน: {extras}")
                rep.add("RED", "front_matter", box,
                        f'บรรทัดชื่อปริญญาแบบย่อมีข้อความเกิน: "{extras}"',
                        f"บรรทัดนี้ต้องเป็น \"{abbr}\" เท่านั้น ไม่มีคำอื่นนำหน้าหรือต่อท้าย",
                        "ลบข้อความเกินออกจากบรรทัดชื่อปริญญา", "FORM.APPROVED_MATCH")
            elif compared['status'] == 'exact':
                # ขาดวงเล็บ = แดง (อัปเดต 2.11) · จุด/ช่องว่าง/วงเล็บเกินที่ต่างด้วยยังเป็นเหลืองข้อเดิม ไม่ยกเรื่องวงเล็บซ้ำ
                brackets = degree_missing_brackets(abstract_text, abbr, abstract=True)
                if brackets:
                    _report_degree_brackets(rep, box, vloc, brackets, abbr)
                # ตัวอักษรตรงทุกตัว แต่จุด/ช่องว่างต่าง ("M. Sc." "วท.ม") = ข้อสังเกตสีเหลือง หน้าละข้อ (อัปเดต 1.29)
                punctuation = degree_abbr_punctuation_diffs(abstract_text, abbr, skip_missing_brackets=bool(brackets))
                if punctuation:
                    if not brackets:
                        rep.add_verification("ชื่อปริญญา", vloc, "notice", "ต่างเฉพาะวรรคตอน/ช่องว่าง")
                    rep.add(DEGREE_SPACING_ZONE, "front_matter", box,
                            degree_abbr_punctuation_text(*punctuation),
                            degree_abbr_expected(abbr),
                            "แก้จุด วงเล็บ และช่องว่างในชื่อปริญญาแบบย่อให้ตรงข้อมูลอนุมัติ", "FORM.DEGREE_SPACING")
                elif not brackets:
                    rep.add_verification("ชื่อปริญญา", vloc, "pass")
            elif degree_differs_only_in_spacing(abbr, abstract_text, abstract=True):
                # ตัวอักษรครบ ต่างเฉพาะวรรคตอน/ช่องว่าง = ข้อสังเกตสีเหลือง ผ่านได้
                rep.add_verification("ชื่อปริญญา", vloc, "notice", "ต่างเฉพาะวรรคตอน/ช่องว่าง")
                rep.add(DEGREE_SPACING_ZONE, "front_matter", box,
                        f'พบชื่อปริญญาแบบย่อแต่เครื่องหมายวรรคตอน/ช่องว่างต่างจากข้อมูลอนุมัติ: "{compared["actual"]}"',
                        f"ข้อมูลอนุมัติ: \"{abbr}\"",
                        "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้", "FORM.DEGREE_SPACING")
            elif not _looks_like_degree_line(compared['actual']):
                # หน้านี้ไม่มีบรรทัดชื่อปริญญาแบบย่อเลย (เจอในเล่มจริง: ข้ามจากบรรทัด
                # ชื่อ-รหัสนักศึกษาไป THESIS ADVISORY COMMITTEE เลย) ห้ามยกบรรทัดอื่น
                # มาอ้างว่า "ในเล่มเขียนว่า ..." เพราะเจ้าหน้าที่อ่านแล้วนึกว่าระบบอ่านเพี้ยน
                # ทั้งที่ของจริงคือบรรทัดนี้หายไป ซึ่งเป็นคนละวิธีแก้กัน (ต้องเพิ่มบรรทัด)
                rep.add_verification("ชื่อปริญญา", vloc, "fail", "ไม่พบบรรทัดชื่อปริญญาแบบย่อ")
                rep.add("RED", "front_matter", box,
                        "ไม่พบบรรทัดชื่อปริญญาแบบย่อในหน้านี้",
                        f'ต้องมีบรรทัด "{abbr}" อยู่ใต้บรรทัดชื่อและรหัสนักศึกษา',
                        "", "FORM.APPROVED_MATCH")
            else:
                rep.add_verification("ชื่อปริญญา", vloc,
                                     rep.mismatch_status(compared.get('marks_only'), compared['actual']),
                                     compared['actual'])
                rep.add("RED", "front_matter", box,
                        mismatch_detail("ชื่อปริญญาแบบย่อ", compared, abbr),
                        degree_abbr_expected(abbr),
                        "แก้ชื่อปริญญาแบบย่อให้ตรงข้อมูลอนุมัติ", "FORM.APPROVED_MATCH")

        _check_degree_abbr(soft(A.get("degree_abbr_en", "")), abs_en_idx, "บทคัดย่ออังกฤษ")
        _check_degree_abbr(soft(A.get("degree_abbr_th", "")), abs_th_idx, "บทคัดย่อไทย")

        if A.get("exam_date"):
            _check_exam_date(rep, A["exam_date"], sig_pages, pages, page_ref)
        if A.get("year"):
            _check_cover_year(rep, str(A["year"]), cover_text, unreadable=cover_idx in font_damaged)

        # ---------- รายชื่อกรรมการบนหน้าลงนาม ----------
        # ถ้ามีข้อมูลกรรมการจาก eThesis → นับจำนวนเทียบกับ บฑ.1 / บฑ.2 ของหน้านั้น
        # ไม่เทียบชื่อทั้งเล่มไทยและเล่มอังกฤษ (นโยบาย ส.ค. 2569 ดู
        # _report_committee_count) ภาษาของเล่มจึงไม่มีผลกับส่วนนี้
        committees = A.get("committees") or {}
        prog_lang = A.get("program_language", "")
        english_book = prog_lang in ("international", "thai_english")
        # ส่วนเดียวกับที่ขั้นที่ 1 ใช้แสดงข้อใต้ช่อง (signature_box_findings อัปเดต 1.24.1)
        checked_committee = _check_signature_boxes(rep, A, sig_pages, pages, pdf_path, page_ref, page_labels)
        # หน้าบทคัดย่อ: รูปแบบรายชื่อกรรมการ (ตัวพิมพ์ใหญ่/วงเล็บ/ตำแหน่งวิชาการ) เป็นกฎ
        # ของ template ล้วน จึงตรวจเสมอ ส่วนการนับจำนวนทำเมื่อมีข้อมูล eThesis
        _check_abstract_committees(rep, committees, abs_en_pages, abs_th_pages,
                                   pages, page_ref, A.get("doc_type", ""))

        # ช่องคงที่/รายการที่ระบบยังตรวจไม่ได้ → ให้เจ้าหน้าที่ตรวจเอง
        if not checked_committee:
            rep.add_human("รายชื่อกรรมการ ตำแหน่งวิชาการ และคุณวุฒิ บนหน้าลงนามทั้ง 2 หน้า",
                          "เทียบกับ บฑ.1 (หน้า 1) และ บฑ.2 (หน้า 2) ทีละคน รวมการสะกด")
            rep.add_human("ลำดับและตำแหน่งการวางชื่อในตารางลายเซ็น",
                          "ชื่อที่ 1 (Major Advisor/Chair) แถวเดียวกับนักศึกษา คอลัมน์ขวา, ชื่อ 2-5 ไล่ลงขวา, ชื่อ 6 แถวเดียวกับชื่อ 5 ฝั่งซ้าย, 7-9 ไล่ขึ้น, ช่องที่เหลือถมขาว")
        # คุณวุฒิใต้ชื่อกรรมการ: ระบบตรวจว่า "มี" ครบทุกคนแล้ว แต่ไม่ตรวจเนื้อหาคุณวุฒิ
        rep.add_human("ความถูกต้องของเนื้อหาคุณวุฒิ (Degree/Subject) ใต้ชื่อกรรมการ",
                      "เทียบกับ บฑ.1/บฑ.2 ระบบตรวจว่ามีบรรทัดคุณวุฒิครบทุกคน แต่ไม่ตรวจเนื้อหา")

        prog = A.get("program_language", "")
        if prog == "international":
            if not has_en_abs:
                rep.add(FRONT_FAILURE_ZONE, "front_matter", "บทคัดย่อ",
                        "ไม่พบบทคัดย่อภาษาอังกฤษ",
                        "หลักสูตรนานาชาติต้องมีบทคัดย่อภาษาอังกฤษ",
                        "เพิ่มบทคัดย่อภาษาอังกฤษ", "FRONT.ABSTRACT")
            if has_th_abs:
                # ถ้อยคำเจ้าหน้าที่ (19 ต.ค. 2569) แทน "หลักสูตรนานาชาติใช้บทคัดย่ออังกฤษเท่านั้น"
                rep.add("RED", "front_matter", "บทคัดย่อ", "มีบทคัดย่อภาษาไทย",
                        "ต้องมีเพียงบทคัดย่อภาษาอังกฤษเท่านั้น ให้ลบบทคัดย่อไทยออก",
                        "ลบบทคัดย่อไทยออก", "FRONT.ABSTRACT")
        if prog in ("thai", "thai_english"):
            # บทคัดย่อไทยที่เป็นเส้นวาดมีอยู่จริง — ส้มอ่านไม่ได้แทนแดง "ขาด" (อัปเดต 1.12.2)
            th_at = abs_th_idx if abs_th_idx is not None else abs_th_drawn
            _report_missing_abstract_language(
                rep, has_en_abs, th_at is not None,
                page_ref(abs_en_idx) if abs_en_idx is not None else "",
                page_ref(th_at) if th_at is not None else "")

        if toc_pages:
            actual_toc_sections = {}
            if ack_pages:
                actual_toc_sections["ack"] = ("กิตติกรรมประกาศ", ack_pages[0])
            if abs_en_idx is not None:
                actual_toc_sections["abstract_en"] = ("บทคัดย่อภาษาอังกฤษ", abs_en_idx)
            if abs_th_idx is not None:
                actual_toc_sections["abstract_th"] = ("บทคัดย่อภาษาไทย", abs_th_idx)
            for list_idx in list_pages:
                for heading in top_lines(pages[list_idx], 8):
                    list_kind = _toc_section_kind(heading)
                    if list_kind.startswith("list_"):
                        actual_toc_sections.setdefault(
                            list_kind, (_strip_toc_page_number(heading), list_idx)
                        )
                        break
            if ref_head:
                actual_toc_sections["references"] = ("รายการอ้างอิง/บรรณานุกรม", ref_head[1])
            if appendix_page is not None:
                actual_toc_sections["appendix"] = ("ภาคผนวก", appendix_page)
            if bio_page is not None:
                actual_toc_sections["biography"] = ("ประวัติผู้วิจัย", bio_page)

            toc_entries_by_kind = {}
            for entry in toc_entries:
                toc_entries_by_kind.setdefault(entry["kind"], []).append(entry)

            # เลขหน้าเริ่มของภาคผนวกทุกชุดที่มีอยู่จริงในเล่ม (ใช้แยกกรณีก้ำกึ่ง)
            appendix_labels = {page_labels.get(i, "") for i in appendix_pages}
            appendix_labels.discard("")

            # หัวข้อที่กฎนี้ฟ้องว่า "สะกดผิด" ไปแล้ว กฎ FRONT.TOC ข้างบนต้องไม่ฟ้องซ้ำ
            toc_typos_reported = set()
            for section_kind, (section_label, actual_page_idx) in actual_toc_sections.items():
                candidates = toc_entries_by_kind.get(section_kind, [])
                if section_kind == "references" and ref_misnamed and not candidates:
                    continue                # หัวข้อรายการอ้างอิงที่ใช้ชื่ออื่น แจ้งแบบชื่อผิดไปแล้ว (อัปเดต 1.17.2)
                if not candidates:
                    # หัวข้อที่ "มีอยู่แต่สะกดผิด" ต้องบอกว่าสะกดผิด ไม่ใช่บอกว่าไม่มี
                    # เพราะวิธีแก้คนละอย่างกัน (แก้ตัวสะกด ไม่ใช่เพิ่มบรรทัดใหม่)
                    # ส่วนนำ/ส่วนท้าย: เทียบกับชื่อจริงทั้งสองภาษา คำที่ถูกเป็นคำเดียวตามภาษาเล่ม (อัปเดต 2.7.1) ·
                    # หน้ารายการ: ป้ายคือหัวข้อที่หน้าพิมพ์จริง เทียบแบบเดิม
                    if not section_kind.startswith("list_") and _report_toc_section_spelling(
                            rep, toc_lines, section_kind, book_wording_language, page_ref, toc_typos_reported):
                        continue
                    typo = None
                    if section_kind.startswith("list_"):
                        typo = _toc_misspelled_heading(toc_lines, section_label)
                    if typo:
                        head, typo_idx = typo
                        found_msg = f'สารบัญสะกดหัวข้อนี้ผิด เขียนว่า "{head}"'
                        toc_typos_reported.add(norm(head))
                        found_msg = found_with_diff(found_msg, analyze_diff(head, section_label))
                        rep.add(
                            TOC_HEADING_SPELLING_ZONE, "front_matter", f"สารบัญ ({page_ref(typo_idx)})",
                            found_msg,
                            f'หัวข้อในสารบัญต้องสะกดว่า "{section_label}"',
                            f'แก้ตัวสะกดในสารบัญเป็น "{section_label}"',
                            "FRONT.TOC_HEADING_SPELLING",
                        )
                        continue
                    # หัวข้อทุกตัวในชุดนี้ "มีอยู่ในเล่ม" แล้ว (หาเจอจากหน้าจริง) จึงบอกแบบนั้น
                    # เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้แจ้งแบบข้อภาคผนวก "เล่มมี... แต่ไม่ปรากฏ
                    # ในสารบัญ" — คำว่า "ไม่พบหัวข้อ" อ่านเหมือนเล่มไม่มีส่วนนั้น
                    rep.add(
                        "RED", "front_matter", f"สารบัญ ({page_ref(toc_pages[0])})",
                        f"เล่มมี{section_label}{_TOC_SECTION_GLOSS.get(section_kind, '')} "
                        "แต่ไม่ปรากฏในสารบัญ",
                        f"สารบัญต้องมีหัวข้อ {section_label} พร้อมเลขหน้า",
                        f"เพิ่มหัวข้อ {section_label} และเลขหน้าจริงลงในสารบัญ",
                        "FRONT.TOC_CONTENT",
                    )
                    continue
                entry = candidates[0]
                if section_kind == "biography":
                    _report_toc_biography_heading(
                        rep, entry["raw"], bio_want,
                        f"สารบัญ ({page_ref(entry['source_page_idx'])})")
                if section_kind == "references":
                    # (1) สารบัญต้องเลือกคำเดียว: REFERENCES หรือ BIBLIOGRAPHY (ไม่ใช่ทั้งคู่)
                    toc_terms = reference_terms(entry["raw"])
                    if len(toc_terms) > 1 or '/' in entry["raw"]:
                        one, other = reference_term_choice(book_wording_language, entry["raw"])
                        rep.add(
                            "RED", "front_matter", f"สารบัญ ({page_ref(entry['source_page_idx'])})",
                            f'หัวข้ออ้างอิงในสารบัญเลือกหลายคำ: "{_strip_toc_page_number(entry["raw"])}"',
                            f"ต้องเลือกใช้คำเดียว: {one} หรือ {other} อย่างใดอย่างหนึ่ง",
                            "ลบคำที่ไม่ใช้ออกจากสารบัญ ให้เหลือคำเดียว", "FRONT.TOC_CONTENT",
                        )
                    # (2) คำที่เลือกในสารบัญ ต้องตรงกับหัวข้อในหน้าอ้างอิงจริง
                    # หน้าอ้างอิงจริงเลือกหลายคำ = กฎส่วนท้ายเล่มฟ้องที่หน้านั้นไปแล้ว
                    # ถ้ายังเทียบต่อจะได้ประโยคที่ขัดกันเอง (เล่มจริง ก.ย. 2569 ได้
                    # 'สารบัญใช้คำ "REFERENCES" แต่หน้าอ้างอิงจริงใช้ "REFERENCES"'
                    # เพราะเทียบกันเป็นเซตสองคำ แต่รายงานออกมาได้คำแรกคำเดียว) แล้วยัง
                    # สั่งให้แก้สารบัญที่ถูกอยู่แล้ว ทั้งที่ต้องไปแก้หัวข้อในหน้าอ้างอิง
                    elif toc_terms and ref_head:
                        page_terms = reference_terms(ref_head[0])
                        page_one_word = len(page_terms) == 1 and '/' not in ref_head[0]
                        if page_one_word and set(toc_terms) != set(page_terms):
                            rep.add(
                                "RED", "front_matter",
                                f"สารบัญ ({page_ref(entry['source_page_idx'])}) กับ"
                                f"{section_label} ({page_ref(actual_page_idx)})",
                                f'สารบัญใช้คำ "{toc_terms[0]}" แต่หน้าอ้างอิงจริงใช้ "{page_terms[0]}"',
                                f'คำในสารบัญต้องตรงกับหัวข้อในหน้าจริง คือ "{page_terms[0]}"',
                                f'แก้คำในสารบัญให้เป็น "{page_terms[0]}"', "FRONT.TOC_CONTENT",
                            )
                # เลิกตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว (กติกา ส.ค. 2569) — บันทึกเป็น
                # ข้อสังเกตสีเหลือง เล่มที่มีแต่ข้อเหล่านี้ผ่านได้
                if not entry["page_label"]:
                    rep.add(
                        TOC_PAGE_ZONE, "front_matter",
                        f"สารบัญ ({page_ref(entry['source_page_idx'])})",
                        f"หัวข้อ {section_label} ไม่มีเลขหน้า",
                        "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                        "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้",
                        "FRONT.TOC_PAGE_REF",
                    )
                    continue
                actual_label = page_labels.get(actual_page_idx, "")
                if actual_label and entry["page_label"] != actual_label:
                    location = (f"สารบัญ ({page_ref(entry['source_page_idx'])}) กับ"
                                f"{section_label} ({page_ref(actual_page_idx)})")
                    # กรณีภาคผนวกหลายชุดใช้ข้อความอธิบายต่างออกไป ว่าเลขที่ระบุเป็น
                    # หน้าเริ่มของภาคผนวกอีกชุด ไม่ใช่เลขมั่ว
                    if toc_page_mismatch_is_appendix_alt(section_kind, entry["page_label"],
                                                         appendix_labels):
                        rep.add(
                            TOC_PAGE_ZONE, "front_matter", location,
                            f"สารบัญระบุหน้า {entry['page_label']} ซึ่งเป็นหน้าเริ่มของภาคผนวกอีกชุดหนึ่ง "
                            f"(ภาคผนวกชุดแรกอยู่หน้า {actual_label})",
                            "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                            "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้",
                            "FRONT.TOC_PAGE_REF",
                        )
                    else:
                        rep.add(
                            TOC_PAGE_ZONE, "front_matter", location,
                            f"สารบัญระบุหน้า {entry['page_label']} แต่หัวข้อเริ่มจริงหน้า {actual_label}",
                            "เป็นข้อสังเกต ไม่ได้ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว",
                            "ไม่ต้องแก้ เว้นแต่เจ้าหน้าที่เห็นว่าควรแก้",
                            "FRONT.TOC_PAGE_REF",
                        )

            # เหลือเฉพาะหัวข้อที่กฎข้างล่างไม่ได้ฟ้อง
            toc_list_typos = [t for t in toc_list_typos
                              if norm(t[1]) not in toc_typos_reported]
            for optional_kind in ("list_tables", "list_figures", "list_abbreviations"):
                if optional_kind in toc_entries_by_kind and optional_kind not in actual_toc_sections:
                    entry = toc_entries_by_kind[optional_kind][0]
                    rep.add(
                        "RED", "front_matter", f"สารบัญ ({page_ref(entry['source_page_idx'])})",
                        f"สารบัญระบุหัวข้อ \"{_strip_toc_page_number(entry['raw'])}\" แต่ไม่พบส่วนดังกล่าวในเล่ม",
                        "หัวข้อในสารบัญต้องตรงกับส่วนที่มีอยู่จริงในเล่ม",
                        "ลบหัวข้อออกจากสารบัญ หรือเพิ่มส่วนดังกล่าวในเล่ม",
                        "FRONT.TOC_CONTENT",
                    )

    # ฟ้องหัวข้อ LIST OF ... ที่สะกดผิด เฉพาะที่กฎ FRONT.TOC_CONTENT ไม่ได้ฟ้องไปแล้ว
    # ต้องอยู่ท้ายสุด เพราะกฎนั้นทำงานหลังบล็อกที่เก็บรายการนี้ไว้
    # อัปเดต 1.21.2 (เจ้าของ 2 ธ.ค. 2569 "ส้มด้วย"): สะกดหัวข้อในสารบัญผิด เล่มอังกฤษก็ส้มรอยืนยันเหมือนเล่มไทย (1.21.1) ถ้อยคำเดิม
    for _idx, _visible, _expected, _compared in toc_list_typos:
        rep.add(TOC_HEADING_SPELLING_ZONE, "front_matter", f"สารบัญ ({page_ref(_idx)})",
                mismatch_detail("หัวข้อสารบัญ", _compared, _expected),
                f'ควรเป็น "{_expected}"', "แก้การสะกดหัวข้อสารบัญ", "FRONT.TOC_HEADING_SPELLING")

    _p("สรุปผล")
    return check_result(
        rep,
        {"document_type": doc_type, "option": option, "chapters_mode": chapters_mode, "book_format": book_format,
         "n_pages": n, "approved_data": bool(approved), "front_label_style": front_label_style,
         # ข้อรายชื่อกรรมการที่เจ้าหน้าที่ติ๊ก (อัปเดต 1.5) ต้องบอกหน้าและรายชื่อที่ได้รับอนุมัติ
         # ลำดับเดียวกับภาพในขั้นที่ 1 (signature_preview) — แผ่นสแกนก็เป็นภาพหน้าลงนามในขั้นนั้นด้วย
         "signature_refs": [page_ref(idx) for idx in sorted(sig_pages + scanned_sig)[:2]],
         "committees": committee_names_by_kind(approved)})
