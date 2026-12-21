#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ตรวจว่าข้อความไทยที่เพิ่มใหม่มีคำแปลอังกฤษครบใน TR ของ report.html

จำลอง trEN() ของหน้ารายงาน (แทนที่ตามลำดับใน TR) แล้วรายงานว่าเหลืออักษรไทยไหม
ข้อความในเครื่องหมายคำพูดถือเป็น "ค่าจากเล่มจริง" ไม่นับว่าต้องแปล

    python tools/check_i18n.py "ข้อความที่หนึ่ง" "ข้อความที่สอง"
    python tools/check_i18n.py --file messages.txt   # บรรทัดละ 1 ข้อความ
    python tools/check_i18n.py --lint                # ตรวจโครงสร้าง TR อย่างเดียว (ไม่ต้องมีเล่มทดสอบ)
    python tools/check_i18n.py --corpus              # ใช้เล่มทดสอบมาตรฐาน
    python tools/check_i18n.py --corpus DIR          # ระบุโฟลเดอร์ PDF เอง

--corpus คือด่านสำคัญ: --lint ตรวจแค่ว่า regex ใน TR ใช้ได้ ไม่ได้ตรวจว่าข้อความจริง
แปลครบ เคยหลุดจนรายงานอังกฤษออกมาเป็นไทยปนอังกฤษ เช่น "Degree nameพิมพ์ผิดเล็กน้อย"
(เพราะ TR แทนที่แบบเศษคำ คำอังกฤษเลยไปโผล่กลางคำไทย)

หมายเหตุ: ตัวแทนที่จริงคือ JavaScript สคริปต์นี้ใช้ re ของ python จำลอง
regex ที่ python ไม่รองรับจะถูกข้าม (แจ้งเตือนด้วย --lint)
"""
import ast
import itertools
import os
import re
import sys
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

CODE = Path(__file__).resolve().parents[1]              # ...\code (git root)
PROJECT = CODE.parent                                   # ...\e-thesis checker
REPORT_HTML = CODE / "templates" / "report.html"
# เล่มทดสอบเป็นวิทยานิพนธ์จริงของนักศึกษา จึงไม่อยู่ใน repo — ตั้ง ETHESIS_TEST_DIR
# ชี้ไปที่อื่นได้ถ้าไม่ได้เก็บไว้ข้าง ๆ repo
DEFAULT_CORPUS = Path(os.environ.get("ETHESIS_TEST_DIR")
                      or (PROJECT / "test")) / "testing"

THAI_PAGE_LETTERS = set("กขคงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ")

# เดิมยกเว้น "บฑ" ไว้ (ถือว่าชื่อแบบฟอร์มคงเป็นไทยได้) แต่เจ้าหน้าที่กำหนด ส.ค. 2569
# ว่ารายงานอังกฤษต้องเรียกฟอร์มเดียวกันว่า GR.1 / GR.2 จึงต้องแปล ไม่ยกเว้นอีกต่อไป
KEEP_THAI = set()

# ข้อความในเครื่องหมายคำพูด = ค่าที่คัดมาจากเล่มหรือจากข้อมูลอนุมัติ (ชื่อเรื่อง ชื่อคน
# หัวข้อที่เล่มพิมพ์) กดสลับเป็นอังกฤษแล้วต้องคงไว้ทั้งก้อน ห้ามแปลทับ
_QUOTED = re.compile(r'"[^"]*"')


def translation_problems(th, en):
    """ข้อผิดของคำแปลหนึ่งข้อ — คืนรายการข้อความอธิบาย ('' = ไม่มีปัญหา)

    สองอย่างที่ต้องดู
      1. เหลือคำไทยนอกเครื่องหมายคำพูด = ยังไม่ได้แปล
      2. ข้อความในเครื่องหมายคำพูดหายไปหรือถูกแปลทับ — trWhole() คงค่าที่จับได้ไว้
         ตามเดิมเฉพาะเมื่อกลุ่มจับครอบเครื่องหมายคำพูดมาด้วย กฎที่เขียนว่า "(.+?)"
         จึงส่งข้อความจากเล่มไปแปลต่อ เล่มจริง 6736605 NSCN/M ได้คำแปลว่า
         multiple terms: "the reference list / บรรณานุกรม" ข้อ 1 มองไม่เห็นปัญหานี้
         เพราะมันตัดข้อความในเครื่องหมายคำพูดทิ้งก่อนตรวจ
    """
    problems = []
    left = [w for w in re.findall(r"[ก-๙]+", _QUOTED.sub("", en))
            if w not in THAI_PAGE_LETTERS and w not in KEEP_THAI]
    if left:
        problems.append(f"ยังไม่แปล: {left}")
    lost = [q for q in _QUOTED.findall(th) if q not in en]
    if lost:
        problems.append(f"ข้อความจากเล่มถูกแปลทับ: {lost}")
    return problems


# คำแปลเขียนได้ทั้ง '...' และ "..." (ใช้ "..." เมื่อในข้อความมี apostrophe)
_TR_ENTRY = re.compile(
    r"""\[/(.+?)/([gimsuy]*),\s*\n?\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")\s*\]""",
    re.S)


def load_tr():
    src = REPORT_HTML.read_text(encoding="utf-8")
    block = src[src.index("var TR = ["):]
    block = block[:block.index("\n];") + 3]
    pairs = [(m.group(1), m.group(2), m.group(3) if m.group(3) is not None else m.group(4))
             for m in _TR_ENTRY.finditer(block)]
    return block, pairs


def load_catmap():
    """CATMAP ของ report.html — ชื่อหมวด (.tr-cat) แปลด้วยการเทียบทั้งสตริง ไม่ใช่ TR"""
    src = REPORT_HTML.read_text(encoding="utf-8")
    block = src[src.index("var CATMAP = {"):]
    block = block[:block.index("};") + 2]
    return dict(re.findall(r"'((?:[^'\\]|\\.)*)'\s*:\s*'((?:[^'\\]|\\.)*)'", block))


def unparsed_entries(block):
    """entry ที่ขึ้นต้นด้วย '[/' แต่ _TR_ENTRY แยกไม่ออก — คืน [(บรรทัด, ข้อความ, สาเหตุ)]

    สาเหตุที่เจอจริง: คำแปลที่คร่อมด้วย '...' แล้วมี apostrophe อยู่ข้างใน
    (เช่น "the student's English name") JS จะปิดสตริงตรง apostrophe แล้ว
    <script> พังทั้งบล็อกแบบเงียบ ๆ — ไม่มี error ในหน้าเว็บให้เห็น รู้อีกทีคือ
    ปุ่มสลับภาษาไม่ทำงานและกล่องสรุปว่างเปล่า
    """
    # ต้องตัดเป็นก้อนทีละ entry ก่อนแล้วค่อย match — ถ้าปล่อยให้ finditer วิ่งทั้งบล็อก
    # entry ที่สตริงขาดจะ "กลืน" entry ถัดไปเข้าไปเป็นก้อนเดียวจนแมตช์ผ่าน แล้วด่าน
    # จะไปชี้ entry ถัดไปว่าผิดแทนตัวจริง (คนแก้จะไล่หาผิดบรรทัด)
    starts = [m.start() for m in re.finditer(r"\[/", block)]
    out = []
    for i, start in enumerate(starts):
        stop = starts[i + 1] if i + 1 < len(starts) else len(block)
        if _TR_ENTRY.match(block[start:stop]):
            continue
        end = block.find("\n", start)
        text = block[start:end if end > 0 else len(block)].strip()
        # หาเครื่องหมายคำพูดที่ปิดสตริงกลางคัน: <คำคั่น>'...'<ตัวอักษร>
        quote = re.search(r",\s*(['\"])(?:[^'\"\\]|\\.)*\1\s*[A-Za-z]", text)
        reason = (f"คำแปลมีเครื่องหมาย {quote.group(1)} อยู่ข้างในทั้งที่คร่อมด้วย "
                  f"{quote.group(1)} เอง — ให้สลับไปคร่อมด้วยอีกแบบ หรือเลี่ยงคำนั้น"
                  if quote else "รูปแบบ entry ต่างจากปกติ")
        out.append((block.count("\n", 0, start) + 1, text, reason))
    return out


def entry_separator_problems(block):
    """ตัวคั่นระหว่าง entry ของ TR ต้องเป็นคอมมาพอดีหนึ่งตัว

    JS ยอมให้เขียน [a, , b] ได้ โดยช่องกลางเป็น "hole" ที่มีค่า undefined
    ถ้าเผลอลบ entry ทิ้งแต่ทิ้งคอมมาไว้ จะได้ hole แล้ว trWhole พังตอนอ่าน TR[i][0]
    ("Cannot read properties of undefined") ทั้งก้อน — หน้าเว็บไม่ขึ้น error ให้เห็น
    รู้อีกทีคือกดปุ่ม EN แล้วข้อความสรุปไม่ยอมแปล (เจอจริง ส.ค. 2569)

    ด่านเดิมจับไม่ได้ เพราะจำนวน entry กับจำนวน "[/" ลดลงเท่ากัน และวงเล็บก็ยังสมดุล
    คืนรายการ (บรรทัดที่, อาการ, ข้อความรอบ ๆ)
    """
    problems = []
    spans = [m.span() for m in _TR_ENTRY.finditer(block)]
    if not spans:
        return problems

    def where(pos):
        return block.count("\n", 0, pos) + 1

    # ก่อน entry แรก: ต้องไม่มีคอมมาคั่นจาก "var TR = ["
    head = _strip_js_comments(block[:spans[0][0]])
    if head.count(","):
        problems.append((where(spans[0][0]), "มีคอมมาก่อน entry แรก",
                         block[:spans[0][0]][-60:]))
    for (a_start, a_end), (b_start, _b_end) in zip(spans, spans[1:]):
        gap = _strip_js_comments(block[a_end:b_start])
        commas = gap.count(",")
        if commas == 1 and not gap.replace(",", "").strip():
            continue
        why = ("ไม่มีคอมมาคั่น" if commas == 0
               else f"มีคอมมา {commas} ตัว (ช่องว่างในอาร์เรย์)"
               if commas > 1 else "มีอย่างอื่นคั่นนอกจากคอมมา")
        problems.append((where(a_end), why, block[a_end:b_start][:60]))
    return problems


def _strip_js_comments(text):
    """ตัดคอมเมนต์ // ออก เพื่อให้เหลือแต่ตัวคั่นจริง"""
    return re.sub(r"//[^\n]*", "", text)


def lint(block, pairs):
    """ตรวจโครงสร้างบล็อก TR — คืน "จำนวนปัญหา" เพื่อให้ผู้เรียกใช้เป็น exit code

    ทุกอย่างที่นับเป็นปัญหาในนี้ทำให้ <script> พังเงียบ ๆ ทั้งก้อน หน้าเว็บไม่ขึ้น
    error ให้เห็น รู้อีกทีคือกดปุ่ม EN แล้วบางส่วนไม่ยอมแปล จึงต้องให้ด่านนี้ fail
    ไม่ใช่แค่พิมพ์เตือนแล้วผ่าน (ของเดิมคืน 0 เสมอ ด่านนี้จึงไม่เคยฟ้องจริง)
    """
    starts = len(re.findall(r"\[/", block))
    print(f"TR entries: {len(pairs)} / '[/' ที่พบ: {starts}")
    broken_entries = unparsed_entries(block)
    if broken_entries:
        print(f"  !! entry ที่แยกไม่ออก {len(broken_entries)} รายการ — JS จะพังทั้งบล็อก")
        for line_no, text, reason in broken_entries[:5]:
            print(f"     บรรทัดที่ {line_no} ของบล็อก TR: {text[:90]}")
            print(f"        เหตุ: {reason}")
    print(f"entry ที่แยกไม่ออก: {len(broken_entries)}")

    # CATMAP เป็นสตริง JS เดี่ยวชุดเดียวกัน จึงพังได้ด้วยเหตุเดียวกัน
    src = REPORT_HTML.read_text(encoding="utf-8")
    cat_block = src[src.index("var CATMAP = {"):]
    cat_block = cat_block[:cat_block.index("};") + 2]
    cat_pairs = len(re.findall(r"'((?:[^'\\]|\\.)*)'\s*:\s*'((?:[^'\\]|\\.)*)'", cat_block))
    cat_colons = len(re.findall(r"'\s*:\s*'", cat_block))
    if cat_pairs != cat_colons:
        print(f"  !! CATMAP แยกได้ {cat_pairs} คู่ แต่มีตัวคั่น {cat_colons} — "
              f"น่าจะมีเครื่องหมายคำพูดปิดสตริงกลางคัน JS จะพังทั้งบล็อก")
    print(f"CATMAP: {cat_pairs} คู่ / {cat_colons} ตัวคั่น")
    if block.count("[") != block.count("]"):
        print(f"  !! วงเล็บไม่สมดุล: [ = {block.count('[')}, ] = {block.count(']')}")
    broken = 0
    for pat, _flags, _rep in pairs:
        try:
            re.compile(pat.replace("\n", "").replace(r"\/", "/"))
        except re.error as exc:
            broken += 1
            print(f"  !! python ใช้ regex นี้ไม่ได้ (JS อาจใช้ได้): {pat[:50]} — {exc}")
    print(f"regex ที่ python ใช้ไม่ได้: {broken}")

    # ด่านสำคัญ: JS อ่าน [/.../] เป็น regex literal ถ้ามี \\/ จะแปลว่า "backslash
    # แล้วปิด regex ตรงนั้น" ที่เหลือกลายเป็นขยะ ทั้ง <script> พังเงียบ ๆ ไม่มี error
    # ในหน้าเว็บให้เห็น รู้อีกทีคือกล่องสรุปในรายงานว่างเปล่า
    # python คอมไพล์ผ่านปกติ ด่านข้างบนจึงจับไม่ได้ ต้องเช็คตรง ๆ แบบนี้
    doubled = [pat for pat, _f, _r in pairs if "\\\\/" in pat]
    if doubled:
        print(f"  !! escape เครื่องหมาย / ซ้ำ {len(doubled)} รายการ — JS จะพังทั้งบล็อก")
        for pat in doubled[:5]:
            print(f"     {pat[:60]}")
    print(f"escape / ซ้ำ: {len(doubled)}")

    # ด่านสำคัญอีกตัว: JS ยอมให้มี "ช่องว่าง" ในอาร์เรย์ ([a, , b]) โดยไม่ error
    # ตอนโหลด แต่ TR[i] ของช่องนั้นเป็น undefined แล้ว trWhole พังทั้งก้อนตอนแปล
    separators = entry_separator_problems(block)
    if separators:
        print(f"  !! ตัวคั่นระหว่าง entry ผิด {len(separators)} จุด — TR จะมีช่องว่าง "
              f"(undefined) แล้วการแปลพังทั้งก้อน")
        for line_no, why, text in separators[:5]:
            print(f"     บรรทัดที่ {line_no} ของบล็อก TR: {why}")
            print(f"        {text.strip()[:60]!r}")
    print(f"ตัวคั่นระหว่าง entry ผิด: {len(separators)}")

    return (len(broken_entries) + broken + len(doubled) + len(separators)
            + (1 if cat_pairs != cat_colons else 0)
            + (1 if block.count("[") != block.count("]") else 0)
            + (1 if len(pairs) != starts else 0))


def _py(pat):
    return pat.replace("\n", "").replace(r"\/", "/")


def _rep_text(rep):
    return rep.replace("\\'", "'").replace('\\"', '"')


_COMPILED = {}


def _compiled(pairs):
    """คอมไพล์ทุก pattern ครั้งเดียว — จำเป็นจริง ๆ ไม่ใช่แค่ให้เร็วขึ้นเฉย ๆ

    แคชภายในของ re เก็บได้ 512 รูปแบบ ตอนนี้ TR มีมากกว่านั้น พอเรียกวนทุกข้อความ
    แคชจึงล้นแล้วคอมไพล์ใหม่ทุกครั้ง ด่าน --corpus ช้าจนรันก่อน commit ไม่ไหว
    """
    key = id(pairs)
    if key not in _COMPILED:
        out = []
        for pat, flags, rep in pairs:
            f = re.I if "i" in flags else 0
            try:
                whole = re.compile("(?:%s)$" % _py(pat), f)
            except re.error:
                whole = None
            try:
                part = re.compile(_py(pat), f)
            except re.error:
                part = None
            out.append((whole, part, rep))
        _COMPILED[key] = out
    return _COMPILED[key]


_SUMMARY_PREFIX = re.compile(r"^\s*(?:\d+\.\s*)?")


def summary_line_body(line):
    """เนื้อบรรทัดของข้อความสรุป หลังถอดเลขข้อและย่อหน้าออก

    ต้องตรงกับ trSummary() ใน report.html ที่แปลสรุป "ทีละบรรทัด" — ถ้าเครื่องมือนี้
    ตรวจทั้งบรรทัดพร้อมเลขข้อ จะไม่มีกฎเต็มประโยคไหนแมตช์ แล้วรายงานผิดว่าไม่ได้แปล
    """
    return _SUMMARY_PREFIX.sub("", line or "")


def whole_rule(text, pairs):
    """กฎที่กิน text ทั้งสตริง (ชั้น 1 ของ trEN) — คืน (ดัชนี, match) หรือ None"""
    stripped = text.strip()
    for i, (whole, _part, _rep) in enumerate(_compiled(pairs)):
        if whole is None:
            continue
        m = whole.match(stripped)
        if m:
            return i, m
    return None


def tr_whole(text, pairs):
    """ชั้น 1 อย่างเดียว — ไม่มีกฎไหนกินทั้งสตริงคืน None (ต้องตรงกับ trWhole ใน JS)"""
    text = (text or "").strip()
    if not text:
        return text
    hit = whole_rule(text, pairs)
    if not hit:
        return None

    def sub(g):
        raw = hit[1].group(int(g.group(1))) or ""
        # ค่าที่คร่อมด้วยเครื่องหมายคำพูดทั้งก้อน = ค่าที่อ่านได้จากเล่ม คงเป็นไทยเสมอ
        # รายการค่าจากเล่มคั่นด้วยจุลภาค (อัปเดต 2.2) ก็คงไว้ทั้งก้อน — ตรงกับ trWhole ใน JS
        if re.fullmatch(r'"[^"]*"(?:, "[^"]*")*', raw.strip()):
            return raw
        # เลขข้อย่อย "(1) " คงไว้ทั้งช่องว่าง (ตรงกับ trWhole ใน JS)
        if re.fullmatch(r"\(\d+\)\s*", raw):
            return raw
        return tr_en(raw, pairs)

    return re.sub(r"\$(\d)", sub, _rep_text(pairs[hit[0]][2]))


def tr_en(text, pairs):
    """จำลอง trEN() ของหน้ารายงาน — ต้องเหมือนกันเป๊ะ ไม่งั้นด่านนี้ตรวจคนละอย่างกับของจริง

    ชั้น 1 กฎเต็มประโยค (เจอแล้วหยุด) · ชั้น 2 เศษคำแบบสะสม (ใช้เมื่อชั้น 1 ไม่แมตช์)
    """
    text = (text or "").strip()
    if not text:
        return text
    whole = tr_whole(text, pairs)
    if whole is not None:
        return whole
    for _whole, part, rep in _compiled(pairs):
        if part is None:
            continue
        # ไม่แมตช์ = ข้าม ก่อนสร้างแม่แบบแทนที่ (re แปลงแม่แบบใหม่ทุกครั้ง แคชไม่พอกับ TR ทั้งชุด — ผลเหมือนเดิม)
        if not part.search(text):
            continue
        py_rep = re.sub(r"\$(\d)", r"\\\1", _rep_text(rep))
        try:
            text = part.sub(py_rep, text)
        except re.error:
            pass
    return text


def report_coverage(messages, pairs):
    """บอกว่าข้อความจริงกี่ข้อความแปลด้วย "กฎเต็มประโยค" กี่ข้อความยังพึ่ง "เศษคำ"

    ตัวเลข "พึ่งเศษคำ" คือหนี้ทางเทคนิคที่วัดได้ — ควรลดลงเรื่อย ๆ ห้ามเพิ่ม
    เพราะข้อความกลุ่มนี้คือกลุ่มเดียวที่กฎใหม่ที่เพิ่มทีหลังยังฉีกได้อยู่
    """
    thai = [m for m in messages if re.search(r"[ก-๙]", m)]
    whole = [m for m in thai if whole_rule(m, pairs)]
    print(f"  แปลด้วยกฎเต็มประโยค: {len(whole)}/{len(thai)} "
          f"· ยังพึ่งเศษคำ: {len(thai) - len(whole)}")


# รูปตำแหน่งที่ checker.py ประกอบจาก page_ref — {ref} = "หน้า 5" หรือ "หน้าไม่ระบุเลข (แผ่นที่ N ของไฟล์)"
COMPOSED_LOCATIONS = (
    "{ref} ถึง {ref} (5 หน้า)",
    "หน้าลงนาม 1 ({ref})", "หน้าลงนาม 2 ({ref})",
    "หน้าลงนาม 1 ประธานหลักสูตร ({ref})", "หน้าลงนาม 2 คณบดีคณะ ({ref})",
    "กิตติกรรมประกาศ ({ref})",
    "บทคัดย่ออังกฤษ ({ref})", "บทคัดย่อไทย ({ref})",
    "บทคัดย่ออังกฤษ ({ref}) และ บทคัดย่อไทย ({ref})",
    "สารบัญ ({ref}) และสารบัญตาราง ({ref})", "สารบัญ ({ref}) และสารบัญรูปภาพ ({ref})",
    "บทคัดย่ออังกฤษ ({ref}) รายชื่อคณะกรรมการที่ปรึกษา", "บทคัดย่อไทย ({ref}) รายชื่อคณะกรรมการที่ปรึกษา",
    "ชื่อย่อในบทคัดย่ออังกฤษ ({ref})", "ชื่อย่อในบทคัดย่อไทย ({ref})",
    "สารบัญ ({ref})", "สารบัญ ({ref}) บทที่ 2", "สารบัญ ({ref}) กับบทที่ 2 ({ref})",
    "สารบัญ ({ref}) กับLIST OF TABLES ({ref})", "สารบัญ ({ref}) กับLIST OF TABLES (หน้า 5)",
    "สารบัญ (หน้า 5) กับกิตติกรรมประกาศ ({ref})",
    "สารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)) กับบทที่ 2 ({ref})", "สารบัญ ({ref}) กับบทที่ 2 (หน้า 11)",
    "บทที่ 2 ({ref})", "บทที่ 2 ในสารบัญ ({ref}) และในเนื้อหา ({ref})",
    "บทที่ 2 ในสารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 9 ของไฟล์)) และในเนื้อหา ({ref})",
    "บทที่ 2 ในสารบัญ ({ref}) และในเนื้อหา (หน้า 11)",
    "ประวัติผู้วิจัย ({ref})",
    # อัปเดต 1.18 กิตติกรรมประกาศเกิน 1 หน้า (page_span_text)
    "กิตติกรรมประกาศ ({ref} ถึง {ref})", "กิตติกรรมประกาศมี 2 หน้า ({ref} ถึง {ref})",
    "กิตติกรรมประกาศ (หน้า iii - iv)", "กิตติกรรมประกาศ (หน้า ค - ง)", "กิตติกรรมประกาศมี 2 หน้า (หน้า iii - iv)",
    # อัปเดต 1.20.2 หัวบทบรรทัดเดียว — ตำแหน่งบอกทุกบทพร้อมหน้า
    "หัวบทในเนื้อหา: บทที่ 1 ({ref})", "หัวบทในเนื้อหา: บทที่ 1 ({ref}), บทที่ 2 ({ref}), บทที่ 3 (หน้า 17)",
    # อัปเดต 1.21 สารบัญเขียนเลขบทแยกบรรทัด — หน้าสารบัญ (หลายหน้าได้) + บทที่แยกบรรทัด
    "สารบัญ ({ref}): บทที่ 1", "สารบัญ ({ref}): บทที่ 1, บทที่ 2, บทที่ 3",
    "สารบัญ ({ref} และ {ref}): บทที่ 5, บทที่ 6", "สารบัญ ({ref}, {ref} และ หน้า ฌ): บทที่ 1, บทที่ 2",
)


def collect_corpus(folder):
    """รันตรวจ PDF ทุกไฟล์ในโฟลเดอร์ แล้วคืนข้อความรายงานทุกบรรทัดที่ไม่ซ้ำ

    ชื่อคนไทยจาก eThesis ไม่นับว่าต้องแปล (เป็นข้อมูลของเล่ม ไม่ใช่ข้อความ UI)
    จึงตัดส่วนหลัง "บฑ. คือ" / "บฑ.1 คือ" ออกก่อนตรวจ
    """
    sys.path.insert(0, str(CODE))
    import checker                                    # noqa: E402

    # ต้องรันทั้ง 2 แบบ: ไม่มีข้อมูลอ้างอิง กับมีครบ เพราะกฎคนละชุดกันทำงาน
    # (เคยตรวจแค่แบบแรก ข้อความของกฎที่ต้องใช้ข้อมูลอนุมัติจึงไม่เคยถูกตรวจคำแปล)
    REFERENCE = {
        "doc_type": "THESIS", "format": "1", "program_language": "international",
        "title_en": "A TITLE USED ONLY FOR CHECKING TRANSLATIONS",
        "title_th": "ชื่อเรื่องสำหรับตรวจคำแปล",
        "student_name": "TEST STUDENT", "student_name_th": "นักศึกษาทดสอบ",
        "student_id": "6236350 NSNS/D",
        "degree_cover_en": "DOCTOR OF PHILOSOPHY (NURSING)",
        "degree_cover_th": "ปรัชญาดุษฎีบัณฑิต (การพยาบาล)",
        "degree_sig_en": "Doctor of Philosophy (Nursing)",
        "degree_sig_th": "ปรัชญาดุษฎีบัณฑิต (การพยาบาล)",
        "degree_abbr_en": "Ph.D. (NURSING)", "degree_abbr_th": "ปร.ด. (การพยาบาล)",
        "exam_date": "1 June 2026", "year": "2026",
        "faculty": "คณะพยาบาลศาสตร์", "program": "ปรัชญาดุษฎีบัณฑิต สาขาวิชาการพยาบาล",
        "committees": {"advisory": [{"name": "ยอด สุขะมงคล"}],
                       "exam": [{"name": "ทวีศักดิ์ สมานชื่น"}]},
    }
    # แบบที่ 3: รู้ว่าเป็นหลักสูตรอะไร แต่ช่องข้อมูลอ้างอิงว่าง — หน้าเว็บส่งแบบนี้มาไม่ได้
    # (บังคับกรอกทั้งสองฝั่ง) แต่เครื่องตรวจต้องไม่พังและข้ามเฉพาะข้อที่ไม่มีข้อมูลให้เทียบ
    PARTIAL = {"doc_type": "THESIS", "format": "1", "program_language": "thai"}
    # (ข้อมูลอนุมัติ, ผล Turnitin, ฟังก์ชันที่สลับเพื่อจำลองเล่มแบบที่เล่มทดสอบไม่มี)
    # เล่มทดสอบพิมพ์เลขหน้าครบและมีหน้าลงนามทุกเล่ม ข้อความที่ประกอบจาก "หน้าไม่ระบุเลข (แผ่นที่ N ของไฟล์)" และข้อความตอน
    # หาหน้าลงนามไม่เจอจึงไม่เคยเข้าด่าน — เล่มจริงได้ "(เริ่มpage with no page number …)" ในรายงานอังกฤษ ทั้งที่ด่าน
    # รายงาน UNTRANSLATED 0 (อัปเดต 1.8.3 เจ้าของสั่ง 30 ต.ค. 2569) จึงรันเพิ่มแบบอ่านเลขหน้าไม่ได้ทั้งเล่ม และแบบไม่มีหน้าลงนาม
    real_section_kind = checker.front_section_kind

    def without_signature_pages(page_text):
        kind = real_section_kind(page_text)
        return ("", "") if kind[0] == "signature" else kind

    runs = [
        # ผลตรวจ Turnitin (อัปเดต 1.4) เกินเกณฑ์ / อ่านไม่ได้ / ไม่ได้ส่ง ให้ข้อความครบทุกแบบเข้าด่านคำแปล
        ({"doc_type": "THESIS", "format": "1"}, {"similarity": 31}, {}),
        (PARTIAL, {"similarity": None}, {}),
        (REFERENCE, None, {}),
        (REFERENCE, None, {"_extract_page_label": lambda page_text: ""}),
        (REFERENCE, None, {"front_section_kind": without_signature_pages}),
    ]

    messages, seen, cats = [], set(), set()
    for path in sorted(Path(folder).glob("*.pdf")):
        for approved, turnitin, swapped in runs:
            try:
                # ปิดด่านภาษาของเล่ม เพราะเครื่องมือนี้จับคู่ข้อมูลสมมติกับเล่มไหนก็ได้
                # ถ้าไม่ปิด เล่มที่ภาษาไม่ตรงข้อมูลสมมติจะหยุดตรวจ ข้อความอีกครึ่งไม่ถูกตรวจคำแปล
                with mock.patch.multiple(checker, **swapped) if swapped else nullcontext():
                    report = checker.run_check(str(path), dict(approved),
                                               skip_identity_check=True, turnitin=turnitin)
            except Exception as exc:                   # เล่มที่อ่านไม่ได้ ข้ามไป
                print(f"  ({path.name}: ตรวจไม่ได้ {type(exc).__name__})")
                continue
            texts = []
            for zone in ("RED", "ORANGE", "YELLOW"):
                for issue in report["issues_by_zone"][zone]:
                    # "category" ไม่ได้แปลผ่าน TR แต่ใช้ CATMAP (เทียบทั้งสตริง)
                    # จึงเก็บแยก แล้วตรวจว่ามีคีย์ใน CATMAP ครบไหม
                    texts += [issue.get(f) or "" for f in
                              ("location", "found", "expected", "fix")]
                    # "notice" (ขั้นตอนที่นักศึกษาต้องไปทำต่อ) แสดงทีละบรรทัด
                    # แต่ละบรรทัดจึงต้องมีคำแปลเต็มบรรทัดของตัวเอง
                    texts += [line for line in (issue.get("notice") or "").split("\n")
                              if line.strip()]
                    # "category" (ป้ายบนการ์ด) และ "section" (ชื่อกลุ่มการ์ด)
                    # ไม่ได้แปลผ่าน TR แต่ใช้ CATMAP (เทียบทั้งสตริง)
                    cats.add(issue.get("category") or "")
                    cats.add(issue.get("section") or "")
            # ตาราง "ผลเทียบข้อมูลอนุมัติรายตำแหน่ง" ก็แสดงผ่าน trEN (class tr-dyn)
            # เก็บ topic/location ซึ่งเป็นข้อความของระบบ — detail ส่วนใหญ่คือ "ค่าที่พบในเล่ม" (ชื่อเรื่อง ชื่อปริญญา วันที่)
            # ต้องคงเป็นไทย ยกเว้นสถานะ "ไม่ได้ตรวจ" และ "ข้อสังเกต" ที่ระบบเขียนเอง (อัปเดต 1.8.3 — เคยหลุด
            # "ระบบหาSignature pagesไม่เจอ")
            for group in report.get("verification") or []:
                texts.append(group.get("topic") or "")
                texts += [c.get("location") or "" for c in group.get("checks") or []]
                texts += [c.get("detail") or "" for c in group.get("checks") or []
                          if c.get("status") in ("skipped", "notice")]
            # กล่อง "ข้อมูลประกอบ" ก็แสดงผ่าน trEN (class tr-dyn) เหมือนกัน
            # เก็บเฉพาะ topic — detail คือค่าที่อ่านได้จากเล่ม (เช่นรายชื่อกรรมการ)
            # ต้องคงเป็นไทย เคยหลุดมาแล้ว: "รายชื่อที่ระบบอ่านได้จาก..." ไม่เคยถูกตรวจ
            for item in report.get("info") or []:
                texts.append(item.get("topic") or "")
            for item in report.get("not_checked") or []:
                texts.append(item.get("topic") or "" if isinstance(item, dict)
                             else str(item))
            # ต้องตรวจ "บรรทัดในข้อความสรุป" ด้วย ไม่ใช่แค่ทีละฟิลด์ — สรุปมีบรรทัด
            # ของตัวเอง (หัวข้อกลุ่ม, "ต้องแก้เป็น ...") ที่ไม่ใช่ฟิลด์ไหนตรง ๆ
            # ถอดเลขข้อ/ย่อหน้าออกก่อนให้ตรงกับที่ trSummary ใน report.html ทำ
            texts += [summary_line_body(line)
                      for line in (checker.plain_summary(report) or "").splitlines()]
            # รายการสีม่วง (ให้เจ้าหน้าที่ตรวจเอง) ก็แสดงผลผ่าน trEN เหมือนกัน
            for hc in report.get("human_checklist") or []:
                texts += [hc.get("item") or "", hc.get("why") or ""]

            for text in texts:
                # ตัด "รายชื่อคน" ที่ต่อท้ายออก (เป็นข้อมูลจาก eThesis ไม่ใช่ข้อความ UI)
                # แต่ต้องคงวงเล็บปิดไว้ ไม่งั้นประโยคเพี้ยนจนคำแปลไม่แมตช์
                text = re.sub(r"(บฑ\.\d?\)?) คือ.*$", r"\1 คือ", (text or "").strip())
                if text and text not in seen:
                    seen.add(text)
                    messages.append(text)
    # ตำแหน่งที่ประกอบจาก page_ref แต่เล่มทดสอบไม่เข้าเงื่อนไข (กิตติกรรมประกาศ/บทคัดย่อยาวเกิน ช่องคณบดีผิด ฯลฯ) — แปลรูปที่
    # ประกอบจริงทุกแบบ ทั้งมีเลขหน้าและไม่มีเลขหน้า (อัปเดต 1.8.3) เพิ่มตำแหน่งใหม่ใน checker ต้องเพิ่มที่ COMPOSED_LOCATIONS ด้วย
    composed = [checker.front_span_location(name, "{ref}")
                for name in ("กิตติกรรมประกาศ", "บทคัดย่อ (อังกฤษ)", "บทคัดย่อ (ไทย)")] + list(COMPOSED_LOCATIONS)
    for shape in composed:
        for ref in ("หน้า 5", "หน้า iv", "หน้า ก", "หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)"):
            text = shape.replace("{ref}", ref)
            if text not in seen:
                seen.add(text)
                messages.append(text)
    return messages, sorted(c for c in cats if c)


# ---- ด่านสแกนประโยคจากโค้ด: --corpus เห็นเฉพาะประโยคที่เล่มทดสอบทำให้เกิด ประโยคของเล่มแบบอื่นจึงหลุดไปถึงผู้ใช้
# (เล่มจริง 31 ต.ค. 2569: ข้อรหัสนักศึกษาบนหน้าปกมีคำไทยปนในรายงานอังกฤษ) ด่านนี้อ่านประโยคจาก checker.py โดยตรง ไม่ต้องมีเล่ม
LITERAL_CALLS = ("add", "add_info", "add_human", "add_verification")
LITERAL_FILLS = ("5", "X", '"X"', "หน้า 5", "หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)", "ชื่อนักศึกษา", "บทคัดย่ออังกฤษ", "สารบัญ", "",
                 "ภาษาไทย", "ภาษาอังกฤษ", "บฑ.1", "ชื่อปริญญา", "หน้าลงนาม 1", "บทคัดย่อ (อังกฤษ)", "REFERENCES",
                 "รายการอ้างอิง", "หน้าปก")
# ประโยคที่ค่าในช่องเดาจาก LITERAL_FILLS ไม่ได้ — ใส่ตัวอย่างค่าจริงไว้ ทุกตัวอย่างต้องแปลได้ครบ ด่านไม่ได้ข้ามประโยคพวกนี้
_MAIN_CONTENT = "เนื้อหาหลัก (บทคัดย่อ และบทที่ 1 ถึงบทสุดท้าย)"
LITERAL_SAMPLES = {
    "\0 รายชื่อตาม \0 คือ \0": (
        "ระบบนับจำนวนอาจารย์เทียบกับ บฑ.1 ให้แล้ว แต่ไม่ได้เทียบชื่อ โปรดทานรายชื่อเอง รายชื่อตาม บฑ.1 คือ 1. Jane Doe",
        "ระบบอ่านรายชื่อบนหน้านี้ได้ไม่ชัด จึงนับจำนวนเทียบกับ บฑ.2 ไม่ได้ โปรดทานรายชื่อเอง "
        "และดูรายชื่อที่ระบบอ่านได้ในข้อมูลประกอบ รายชื่อตาม บฑ.2 คือ 1. Jane Doe"),
    "\0: หน้านี้มี \0 ชื่อ แต่อนุมัติไว้ \0 ชื่อ": (
        "รายชื่อไม่ครบตามที่ได้รับอนุมัติใน บฑ.1: หน้านี้มี 2 ชื่อ แต่อนุมัติไว้ 3 ชื่อ",
        "รายชื่อเกินจากที่ได้รับอนุมัติใน บฑ.2: หน้านี้มี 5 ชื่อ แต่อนุมัติไว้ 3 ชื่อ"),
    "เพิ่มบทคัดย่อ": ("เพิ่มบทคัดย่อภาษาไทย", "เพิ่มบทคัดย่อภาษาอังกฤษ", "เพิ่มบทคัดย่อภาษาไทยและภาษาอังกฤษ"),
    # ส่วนท้ายเริ่มเลขหน้า 1 ใหม่ (อัปเดต 1.34 PAGE.BACK_MATTER_RESTART) — ชื่อส่วนมีสี่ชื่อ ท่อนท้ายมี/ไม่มี "ซึ่งเป็นหน้าสุดท้ายของเนื้อหา"
    "เลขหน้าของ\0เริ่มที่ \0 ใหม่ หลังหน้า \0\0": tuple(
        f"เลขหน้าของ{name}เริ่มที่ 1 ใหม่ หลังหน้า 41{after}"
        for name in ("รายการอ้างอิง", "บรรณานุกรม", "ภาคผนวก", "ประวัติผู้วิจัย")
        for after in ("", " ซึ่งเป็นหน้าสุดท้ายของเนื้อหา")),
    "\0 หน้า\0 คือแผ่นที่ \0 ของไฟล์\0": (
        "3 หน้าไม่ได้พิมพ์เลขหน้าไว้ คือแผ่นที่ 2, 3, 4 ของไฟล์",
        "2 หน้าระบบอ่านเลขหน้าไม่ได้ (อาจเป็นหน้าภาพ/สแกน) คือแผ่นที่ 2, 3 ของไฟล์"),
    "(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity\n"
    "(2) ตรวจ\0 โดยค่า Overall Similarity ต้องไม่เกิน \0%": (
        "(1) ไฟล์ผลตรวจ Turnitin ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity\n"
        f"(2) ตรวจ{_MAIN_CONTENT} โดยค่า Overall Similarity ต้องไม่เกิน 25%",),
    "ไฟล์ผลตรวจ Turnitin ที่ส่งต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity "
    "และค่า Overall Similarity ของ\0 ต้องไม่เกิน \0%": (
        "ไฟล์ผลตรวจ Turnitin ที่ส่งต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity "
        f"และค่า Overall Similarity ของ{_MAIN_CONTENT} ต้องไม่เกิน 25%",),
    "(1) ปรับแก้เนื้อหาส่วนที่ซ้ำ แล้วตรวจ Turnitin ใหม่ ให้ค่า Overall Similarity ของ\0 ไม่เกิน \0%\n"
    "(2) แนบไฟล์ผลตรวจ Turnitin ฉบับใหม่ โดยไฟล์ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity\n"
    "กรณีที่ไม่สามารถปรับแก้ไขร้อยละการคัดลอกได้ กรุณาติดต่อหอสมุดฯ เพื่อขอยกเว้น (Exclude) คำที่เป็นคำศัพท์เฉพาะได้": (
        f"(1) ปรับแก้เนื้อหาส่วนที่ซ้ำ แล้วตรวจ Turnitin ใหม่ ให้ค่า Overall Similarity ของ{_MAIN_CONTENT} ไม่เกิน 25%\n"
        "(2) แนบไฟล์ผลตรวจ Turnitin ฉบับใหม่ โดยไฟล์ต้องมีทั้งหน้าปก (Cover page) และหน้า Overall Similarity\n"
        "กรณีที่ไม่สามารถปรับแก้ไขร้อยละการคัดลอกได้ กรุณาติดต่อหอสมุดฯ เพื่อขอยกเว้น (Exclude) คำที่เป็นคำศัพท์เฉพาะได้",),
    "สารบัญ (\0) กับบทที่ \0 (\0)": ("สารบัญ (หน้า iv) กับบทที่ 3 (หน้า 35)",
                                        "สารบัญ (หน้าไม่ระบุเลข (แผ่นที่ 4 ของไฟล์)) กับบทที่ 3 (หน้า 35)"),
    "\0 \0 หน้า": ("พบข้อความอื่นนอกจากเลขหน้าในหัวกระดาษส่วนนำ 10 หน้า",
                   "พบข้อความอื่นนอกจากเลขหน้าในหัวกระดาษส่วนเนื้อหา และส่วนท้าย 146 หน้า"),
    "เลือกคำเดียว: \0 หรือ \0": ("เลือกคำเดียว: REFERENCES หรือ BIBLIOGRAPHY", "เลือกคำเดียว: รายการอ้างอิง หรือ บรรณานุกรม"),
    "ต้องมีหัวข้อ \0 หรือ \0 เสมอ": ("ต้องมีหัวข้อ REFERENCES หรือ BIBLIOGRAPHY เสมอ",
                                     "ต้องมีหัวข้อ รายการอ้างอิง หรือ บรรณานุกรม เสมอ"),
    "ต้องเลือกใช้คำเดียว: \0 หรือ \0 อย่างใดอย่างหนึ่ง": (
        "ต้องเลือกใช้คำเดียว: REFERENCES หรือ BIBLIOGRAPHY อย่างใดอย่างหนึ่ง",
        "ต้องเลือกใช้คำเดียว: รายการอ้างอิง หรือ บรรณานุกรม อย่างใดอย่างหนึ่ง"),
    "ลำดับที่พบ: ": ("ลำดับที่พบ: ประวัติผู้วิจัย (หน้า 90) → รายการอ้างอิง/บรรณานุกรม (หน้า 95) → ภาคผนวก (หน้า 99)",),
    "ลำดับที่ต้องเป็น: ": ("ลำดับที่ต้องเป็น: รายการอ้างอิง/บรรณานุกรม → ภาคผนวก → ประวัติผู้วิจัย",),
    '\0ของนักศึกษาในหน้า\0ต้องสะกดตรงข้อมูลอนุมัติ: "\0"': (
        'ชื่อนักศึกษาของนักศึกษาในหน้าบทคัดย่อต้องสะกดตรงข้อมูลอนุมัติ: "JANE DOE"',
        'ชื่อภาษาไทยของนักศึกษาในหน้าบทคัดย่อภาษาไทยต้องสะกดตรงข้อมูลอนุมัติ: "X"',
        'ชื่อภาษาอังกฤษของนักศึกษาในหน้าบทคัดย่อภาษาอังกฤษต้องสะกดตรงข้อมูลอนุมัติ: "JANE DOE"'),
    # FORM.DEGREE_PREFIX ไทย (1.14) / อังกฤษ (1.17.3) — ช่องแรกเป็นคำนำหน้าชื่อปริญญาตาม template สามค่าเท่านั้น
    'บรรทัดชื่อปริญญาไม่มีคำว่า "\0" นำหน้า: "\0"': (
        'บรรทัดชื่อปริญญาไม่มีคำว่า "ปริญญา" นำหน้า: "ศิลปศาสตรมหาบัณฑิต (การจัดการ)"',
        'บรรทัดชื่อปริญญาไม่มีคำว่า "for the degree of" นำหน้า: "Master of Science (Biology)"',
        'บรรทัดชื่อปริญญาไม่มีคำว่า "FOR THE DEGREE OF" นำหน้า: "MASTER OF SCIENCE (BIOLOGY)"'),
    'เติมคำว่า "\0" หน้าชื่อปริญญา': ('เติมคำว่า "ปริญญา" หน้าชื่อปริญญา',
                                   'เติมคำว่า "for the degree of" หน้าชื่อปริญญา',
                                   'เติมคำว่า "FOR THE DEGREE OF" หน้าชื่อปริญญา'),
    'ไม่มีคำว่า "\0" นำหน้า: \0': ('ไม่มีคำว่า "for the degree of" นำหน้า: Master of Science (Biology)',),
    # อัปเดต 1.18 กิตติกรรมประกาศเกิน 1 หน้า — ช่องที่สองคือช่วงหน้าจาก page_span_text
    # อัปเดต 2.3.1 วันที่สอบบนหน้าลงนามบอกส่วนที่ผิด — ช่องที่สองคือถ้อยคำจาก _EXAM_DATE_WRONG_TEXT ทุกแบบ + แยกส่วนไม่ได้
    'พบวันที่สอบผ่าน "\0" \0': tuple(
        f'พบวันที่สอบผ่าน "{date}" {part}'
        for date in ("8 สิงหาคม 2570", "8 August 2027")
        for part in ("วันไม่ตรงกับในระบบ", "เดือนไม่ตรงกับในระบบ", "ปีไม่ตรงกับในระบบ", "วันและเดือนไม่ตรงกับในระบบ",
                     "วันและปีไม่ตรงกับในระบบ", "เดือนและปีไม่ตรงกับในระบบ", "วัน เดือน และปีไม่ตรงกับในระบบ",
                     "ชื่อเดือนสะกดผิด", "วันไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด",
                     "ปีไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด", "วันและปีไม่ตรงกับในระบบ และชื่อเดือนสะกดผิด",
                     "ไม่ตรงกับในระบบ")),
    # อัปเดต 2.4 PAGE.NUMBER_POSITION ข้อรวมสองตำแหน่ง — ช่องเป็นจำนวนหน้าและช่วงหน้าจาก page_label_runs
    'เลขหน้าอยู่ด้านล่างของหน้า \0 หน้า: \0 และอยู่ด้านบนแต่ไม่ชิดขวา \0 หน้า: \0': (
        "เลขหน้าอยู่ด้านล่างของหน้า 120 หน้า: หน้า 7–126 และอยู่ด้านบนแต่ไม่ชิดขวา 6 หน้า: หน้า i–iii, 1–3",
        "เลขหน้าอยู่ด้านล่างของหน้า 1 หน้า: หน้า 5 และอยู่ด้านบนแต่ไม่ชิดขวา 1 หน้า: หน้า ii"),
    'กิตติกรรมประกาศมี \0 หน้า (\0)': ('กิตติกรรมประกาศมี 2 หน้า (หน้า iii - iv)', 'กิตติกรรมประกาศมี 2 หน้า (หน้า ค - ง)',
                                    'กิตติกรรมประกาศมี 3 หน้า (หน้า iii ถึง หน้าไม่ระบุเลข (แผ่นที่ 6 ของไฟล์))'),
}


def _literal_shapes(node):
    """รูปประโยคของ argument — ช่องค่าเป็น \0 · None ถ้าไม่ใช่ข้อความในโค้ด"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return ["".join(part.value if isinstance(part, ast.Constant) else "\0" for part in node.values)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _literal_shapes(node.left), _literal_shapes(node.right)
        if left and right:
            return [a + b for a in left for b in right]
        return left or right
    if isinstance(node, ast.IfExp):
        return (_literal_shapes(node.body) or []) + (_literal_shapes(node.orelse) or [])
    return None


def literal_problems(pairs):
    """ประโยคไทยใน rep.add(...) ที่แปลแล้วยังมีคำไทยปน — คืน [(บรรทัด, รูปประโยค, คำแปล)]"""
    tree = ast.parse((CODE / "checker.py").read_text(encoding="utf-8"))
    seen, problems = set(), []
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr in LITERAL_CALLS):
            continue
        for arg in call.args + [k.value for k in call.keywords]:
            for shape in _literal_shapes(arg) or []:
                if shape in seen or not re.search(r"[ก-๙]", shape):
                    continue
                seen.add(shape)
                samples = LITERAL_SAMPLES.get(shape)
                if samples:
                    leaks = [leak for leak in (_literal_leak(sample, pairs) for sample in samples) if leak]
                    problems.extend((call.lineno, shape.replace("\0", "{…}"), leak) for leak in leaks)
                    continue
                holes = shape.count("\0")
                fills = (itertools.product(LITERAL_FILLS, repeat=holes) if holes <= 2
                         else ((fill,) * holes for fill in LITERAL_FILLS))
                last = ""
                for fill in fills:
                    last = _literal_leak(_fill_holes(shape, fill), pairs)
                    if not last:
                        break
                if last:
                    problems.append((call.lineno, shape.replace("\0", "{…}"), last))
    return sorted(problems)


def _fill_holes(shape, fill):
    for value in fill:
        shape = shape.replace("\0", value, 1)
    return shape


def _literal_leak(text, pairs):
    """คำแปลที่ยังมีคำไทยปน ('' ถ้าแปลครบ) — ข้อความหลายบรรทัดแปลทีละบรรทัดเหมือนในรายงาน"""
    for line in text.split("\n"):
        english = tr_en(line, pairs)
        if line.strip() and translation_problems(line, english):
            return english
    return ""


def main():
    args = sys.argv[1:]
    block, pairs = load_tr()

    if "--literals" in args:
        problems = literal_problems(pairs)
        for line, shape, sample in problems:
            print(f"checker.py:{line}: {shape[:100]}\n    -> {sample[:110]}")
        print(f"ประโยคในโค้ดที่ยังมีคำไทยปนเมื่อแปล: {len(problems)}")
        return 1 if problems else 0

    if "--lint" in args:
        problems = lint(block, pairs)
        if problems:
            print(f"\nLINT FAILED: {problems} ปัญหา — แก้ก่อน commit")
        return 1 if problems else 0

    if "--corpus" in args:
        # ไม่ใส่ path มาก็ได้ ให้ใช้โฟลเดอร์เล่มทดสอบมาตรฐาน
        nxt = args.index("--corpus") + 1
        folder = Path(args[nxt]) if nxt < len(args) and not args[nxt].startswith("-") \
            else DEFAULT_CORPUS
        if not folder.is_dir() or not any(folder.glob("*.pdf")):
            print(f"ข้ามด่านนี้ — ไม่มีเล่มทดสอบในเครื่องนี้ (มองหาที่ {folder})")
            print("  เล่มทดสอบเป็นวิทยานิพนธ์จริงของนักศึกษา จึงไม่อยู่ใน repo")
            print("  วางไฟล์ PDF ไว้ในโฟลเดอร์นั้น หรือตั้ง ETHESIS_TEST_DIR / "
                  "ส่ง path ต่อท้าย --corpus")
            print("  (--lint ยังใช้ได้ตามปกติ ไม่ต้องใช้เล่มทดสอบ)")
            return 0
        messages, cats = collect_corpus(folder)
        print(f"เก็บข้อความจากเล่มจริงได้ {len(messages)} ข้อความ "
              f"+ {len(cats)} ชื่อหมวด")
        report_coverage(messages, pairs)
        bad = 0
        catmap = load_catmap()
        for cat in cats:
            if cat not in catmap:
                bad += 1
                print(f"\n  ชื่อหมวดไม่มีใน CATMAP: {cat}")
        for th in messages:
            en = tr_en(th, pairs)
            for problem in translation_problems(th, en):
                bad += 1
                print(f"\n  {problem}\n  TH: {th}\n  EN: {en}")
        print(f"\nUNTRANSLATED: {bad}")
        return 1 if bad else 0

    if "--file" in args:
        path = Path(args[args.index("--file") + 1])
        messages = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
                    if ln.strip()]
    else:
        messages = [a for a in args if not a.startswith("--")]

    if not messages:
        print(__doc__)
        return 2

    bad = 0
    for th in messages:
        en = tr_en(th, pairs)
        for problem in translation_problems(th, en):
            bad += 1
            print(f"  {problem}")
        print(f"  TH: {th}")
        print(f"  EN: {en}\n")
    print(f"UNTRANSLATED: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
