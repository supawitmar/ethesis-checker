"""อัปเดต 2.8.2 — ฟอนต์ที่ไฟล์ซ่อนชื่อจริงเป็น "CIDFont+F6" (PDF จาก Microsoft Print to PDF) เจ้าของสั่ง 29 ธ.ค. 2569
"ทำให้ระบบสามารถอ่านฟ้อนประหลาดๆ แบบนี้ได้ด้วยสิ"

ก. ชื่อจริงจากตาราง name ของฟอนต์ที่ฝังมา ใช้ทั้งตัวถอดและการดูตัวหนา (ต่อหน้า · ชื่อซ้ำคนละฟอนต์/อ่านไม่ได้ = ชื่อเดิม)
ข. ฟอนต์ไทยแบบ Type0: "(cid:N)" ที่ ToUnicode ไม่มี ถอดด้วยรูปร่าง glyph (_THAI_FONT_OUTLINES)
ค. หรือด้วย GSUB แบบแทนตัวเดียวย้อนกลับ + ลำดับ glyph มาตรฐาน (glyph + 29 = ASCII) ที่ ToUnicode ยืนยัน · ห้ามเดา

ฟอนต์ในเทสต์สร้างจากไบต์ในไฟล์นี้ (รูปร่างสามเหลี่ยม/สี่เหลี่ยม ชื่อสมมุติ "DemoSerif" "DemoThai") ไม่มีไฟล์ฟอนต์ที่มีลิขสิทธิ์
และไม่มีข้อความ ชื่อ หรือรหัสจากเล่มจริง
"""
import io
import struct
import unittest
from types import SimpleNamespace
from unittest import mock

import pdfplumber

import checker as checker_module

TRIANGLE = [(0, 0), (100, 0), (50, 80)]
SQUARE = [(0, 0), (60, 0), (60, 60), (0, 60)]
DIAMOND = [(30, 0), (60, 30), (30, 60), (0, 30)]


def glyph(points):
    """glyph แบบเส้นเดียว ทุกจุดอยู่บนเส้น"""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    out = struct.pack(">hhhhh", 1, min(xs), min(ys), max(xs), max(ys))
    out += struct.pack(">H", len(points) - 1) + struct.pack(">H", 0) + bytes([1] * len(points))
    out += b"".join(struct.pack(">h", x - (xs[i - 1] if i else 0)) for i, x in enumerate(xs))
    out += b"".join(struct.pack(">h", y - (ys[i - 1] if i else 0)) for i, y in enumerate(ys))
    return out + b"\0" * (len(out) % 2)


def name_table(name, platform=3):
    raw = name.encode("utf-16-be") if platform == 3 else name.encode("latin-1")
    encoding, language = (1, 0x409) if platform == 3 else (0, 0)
    return struct.pack(">HHH", 0, 1, 18) + struct.pack(">6H", platform, encoding, language, 6, len(raw), 0) + raw


def gsub_table(pairs):
    """GSUB ที่มี lookup แทนตัวเดียวหนึ่งตัว (รูปแบบ 2) — pairs = [(glyph ต้นทาง, glyph รูปสำรอง)]"""
    pairs = sorted(pairs)
    n = len(pairs)
    coverage = struct.pack(">HH", 1, n) + struct.pack(f">{n}H", *[b for b, _a in pairs])
    sub = struct.pack(">HHH", 2, 6 + 2 * n, n) + struct.pack(f">{n}H", *[a for _b, a in pairs]) + coverage
    lookup = struct.pack(">HHHH", 1, 0, 1, 8) + sub
    return struct.pack(">HHHHH", 1, 0, 0, 0, 10) + struct.pack(">HH", 1, 4) + lookup


def demo_font(glyph_count=400, outlines=None, name="DemoSerif", platform=3, gsub=(), with_name=True):
    """ฟอนต์ TrueType เล็ก ๆ: head (loca 4 ไบต์) maxp loca glyf [name] [GSUB] — glyph ที่ไม่ระบุไม่มีเส้นขอบ"""
    outlines = outlines or {}
    glyf, loca = b"", [0]
    for g in range(glyph_count):
        glyf += outlines.get(g, b"")
        loca.append(len(glyf))
    tables = {"glyf": glyf, "head": b"\0" * 50 + struct.pack(">hh", 1, 0),
              "loca": struct.pack(f">{len(loca)}I", *loca), "maxp": struct.pack(">IH", 0x00005000, glyph_count)}
    if with_name:
        tables["name"] = name_table(name, platform)
    if gsub:
        tables["GSUB"] = gsub_table(gsub)
    out, offset, body = struct.pack(">IHHHH", 0x00010000, len(tables), 0, 0, 0), 12 + 16 * len(tables), b""
    for tag in sorted(tables):
        data = tables[tag]
        out += struct.pack(">4sIII", tag.encode("ascii"), 0, offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return out + body


def to_unicode(pairs):
    body = "".join(f"<{cid:04X}> <{''.join(f'{ord(ch):04X}' for ch in text)}>\n" for cid, text in sorted(pairs.items()))
    return ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Demo def "
            "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
            f"{len(pairs)} beginbfchar\n{body}endbfchar endcmap CMapName currentdict /CMap defineresource pop end end"
            ).encode("ascii")


def demo_pdf(pages):
    """PDF ที่ฝังฟอนต์ Type0 (CIDFontType2 Identity-H) — pages = [{"fonts": {ชื่อ resource: (BaseFont, ไบต์ฟอนต์, ToUnicode,
    เลข CID ที่กว้างศูนย์)}, "runs": [(ชื่อ resource, [เลข CID], x, y)]}]"""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None]

    def add(obj):
        objects.append(obj)
        return len(objects)

    def stream(data, extra=b""):
        return add(b"<< /Length " + str(len(data)).encode() + extra + b" >>\nstream\n" + data + b"\nendstream")

    kids = []
    for page in pages:
        refs = []
        for res, (base, data, pairs, zero) in page["fonts"].items():
            font_file = stream(data, b" /Length1 " + str(len(data)).encode())
            descriptor = add(f"<< /Type /FontDescriptor /FontName /{base} /Flags 32 /FontBBox [0 0 1000 1000] "
                             f"/ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 "
                             f"/FontFile2 {font_file} 0 R >>".encode())
            widths = " ".join(f"{cid} [0]" for cid in sorted(zero))
            cid_font = add(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{base} /CIDSystemInfo << /Registry (Adobe) "
                           f"/Ordering (Identity) /Supplement 0 >> /FontDescriptor {descriptor} 0 R "
                           f"/CIDToGIDMap /Identity /DW 500 /W [{widths}] >>".encode())
            cmap = stream(to_unicode(pairs))
            font = add(f"<< /Type /Font /Subtype /Type0 /BaseFont /{base} /Encoding /Identity-H "
                       f"/DescendantFonts [{cid_font} 0 R] /ToUnicode {cmap} 0 R >>".encode())
            refs.append(f"/{res} {font} 0 R")
        text = " ".join(f"BT /{res} 14 Tf {x} {y} Td <{''.join(f'{cid:04X}' for cid in cids)}> Tj ET"
                        for res, cids, x, y in page["runs"]).encode()
        contents = stream(text)
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << {' '.join(refs)} >> >> "
                        f"/Contents {contents} 0 R >>".encode()))
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
    pdf, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    pdf.extend("".join(f"{o:010d} 00000 n \n" for o in offsets).encode())
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return io.BytesIO(bytes(pdf))


# ฟอนต์ไทยสมมุติแบบเล่มจริง: glyph 3-97 เรียงตามลำดับมาตรฐาน (glyph + 29 = ASCII) · อักษรไทย 132+ · ToUnicode มีเฉพาะตัวที่ใช้
LATIN = {g: chr(g + 29) for g in (3, 11, 12, 15, 17, 36, 37, 40, 44, 48, 68, 72, 76, 81, 82)}   # ช่องว่าง ( ) , . A B E I M a e i n o
THAI = {154: "ท", 184: "ี", 110: "\u0e48", 111: "\u0e49", 164: "ม"}
THAI_GSUB = [(110, 201), (111, 202)] + [(19 + k, 344 + k) for k in range(10)]   # วรรณยุกต์ตัวต่ำ · เลขรูปสำรอง
ZERO = {184, 110, 111, 201, 202}


def used_outlines(glyphs=(201, 202, 300, *range(344, 354))):
    """รูปร่างของ glyph รูปสำรองที่เล่มใช้ (สามเหลี่ยมเลื่อนตามเลข glyph — ไม่ซ้ำกันและไม่อยู่ในตารางรูปร่างจริง)"""
    return {g: glyph([(g, 0), (g + 100, 0), (g + 50, 80)]) for g in glyphs}


def thai_font(**kwargs):
    kwargs.setdefault("name", "DemoThai")
    kwargs.setdefault("gsub", THAI_GSUB)
    kwargs["outlines"] = used_outlines() | kwargs.get("outlines", {})
    return demo_font(**kwargs)


def open_page(pages, index=0):
    pdf = pdfplumber.open(demo_pdf(pages))
    return pdf, pdf.pages[index]


class Update282RealFontNames(unittest.TestCase):
    """ก. ชื่อจริงจากตาราง name (nameID 6) ของฟอนต์ที่ฝังมา"""

    def test_the_postscript_name_is_read(self):
        self.assertEqual(checker_module._sfnt_postscript_name(demo_font(4, name="DemoSerif-Bold")), "DemoSerif-Bold")
        self.assertEqual(checker_module._sfnt_postscript_name(demo_font(4, name="ABCDEF+DemoSerif")), "DemoSerif")
        self.assertEqual(checker_module._sfnt_postscript_name(demo_font(4, name="DemoSerif", platform=1)), "DemoSerif")

    def test_no_name_or_a_meaningless_name_gives_nothing(self):
        self.assertIsNone(checker_module._sfnt_postscript_name(demo_font(4, with_name=False)))
        self.assertIsNone(checker_module._sfnt_postscript_name(demo_font(4, name="F3")))
        self.assertIsNone(checker_module._sfnt_postscript_name(demo_font(4, name="CIDFont+F3")))
        self.assertIsNone(checker_module._sfnt_postscript_name(b"not a font at all"))

    def test_only_meaningless_names_are_looked_up(self):
        for name in ("CIDFont+F1", "CIDFont+F12", "F2", "ABCDEF+CIDFont+F6", "ABCDEF+F3"):
            self.assertTrue(checker_module._UNNAMED_FONT.fullmatch(name), name)
        for name in ("ABCDEF+DemoSerif", "TimesNewRomanPSMT", "CIDFont+F1-Bold", "Font1", "F1a"):
            self.assertFalse(checker_module._UNNAMED_FONT.fullmatch(name), name)

    def test_page_chars_get_the_real_name(self):
        bold = (demo_font(4, name="DemoSerif-Bold"), {3: " ", 36: "A"})
        plain = (demo_font(4, name="DemoSerif"), {3: " ", 36: "A"})
        pdf, page = open_page([{"fonts": {"F1": ("CIDFont+F1", bold[0], bold[1], ()),
                                          "F2": ("CIDFont+F2", plain[0], plain[1], ())},
                                "runs": [("F1", [36], 72, 700), ("F2", [36], 72, 600)]}])
        with pdf:
            names = checker_module.real_font_names(page)
            self.assertEqual(names, {"CIDFont+F1": "CIDFont+F1+DemoSerif-Bold", "CIDFont+F2": "CIDFont+F2+DemoSerif"})
            self.assertEqual([c["fontname"] for c in page.chars], ["CIDFont+F1+DemoSerif-Bold", "CIDFont+F2+DemoSerif"])
            self.assertIs(checker_module.real_font_names(page), names)          # จำผลไว้กับหน้า ไม่เปลี่ยนชื่อซ้ำ
            self.assertEqual([c["fontname"] for c in page.chars], ["CIDFont+F1+DemoSerif-Bold", "CIDFont+F2+DemoSerif"])
            self.assertEqual({w["fontname"] for w in checker_module.page_words(page, extra_attrs=["fontname"])},
                             {"CIDFont+F1+DemoSerif-Bold", "CIDFont+F2+DemoSerif"})

    def test_a_page_read_again_after_its_cache_is_cleared_gets_the_name_again(self):
        """QA 2.8.2: flush_cache ทิ้งตัวอักษรที่เปลี่ยนชื่อแล้ว อ่านใหม่ได้ชื่อเดิมในไฟล์ — ต้องเปลี่ยนให้อีก"""
        pdf, page = open_page([{"fonts": {"F1": ("CIDFont+F1", demo_font(4, name="DemoSerif-Bold"), {36: "A"}, ())},
                                "runs": [("F1", [36], 72, 700)]}])
        with pdf:
            self.assertFalse(checker_module.bold_is_undetectable(page))
            page.flush_cache()
            self.assertFalse(checker_module.bold_is_undetectable(page))
            self.assertEqual(page.chars[0]["fontname"], "CIDFont+F1+DemoSerif-Bold")

    def test_a_normal_name_is_kept(self):
        pdf, page = open_page([{"fonts": {"F1": ("ABCDEF+DemoSerif", demo_font(4, name="Other"), {36: "A"}, ())},
                                "runs": [("F1", [36], 72, 700)]}])
        with pdf:
            self.assertEqual(checker_module.real_font_names(page), {})
            self.assertEqual(page.chars[0]["fontname"], "ABCDEF+DemoSerif")

    def test_one_name_for_two_different_fonts_on_a_page_is_not_touched(self):
        pdf, page = open_page([{"fonts": {"F1": ("CIDFont+F1", demo_font(4, name="DemoSerif-Bold"), {36: "A"}, ()),
                                          "F2": ("CIDFont+F1", demo_font(4, name="DemoSerif"), {36: "A"}, ())},
                                "runs": [("F1", [36], 72, 700), ("F2", [36], 72, 600)]}])
        with pdf:
            self.assertEqual(checker_module.real_font_names(page), {})
            self.assertEqual({c["fontname"] for c in page.chars}, {"CIDFont+F1"})

    def test_the_same_name_on_two_pages_may_be_two_fonts(self):
        pages = [{"fonts": {"F1": ("CIDFont+F1", demo_font(4, name="DemoSerif-Bold"), {36: "A"}, ())},
                  "runs": [("F1", [36], 72, 700)]},
                 {"fonts": {"F1": ("CIDFont+F1", demo_font(4, name="DemoSerif"), {36: "A"}, ())},
                  "runs": [("F1", [36], 72, 700)]}]
        with pdfplumber.open(demo_pdf(pages)) as pdf:
            self.assertEqual(checker_module.real_font_names(pdf.pages[0])["CIDFont+F1"], "CIDFont+F1+DemoSerif-Bold")
            self.assertEqual(checker_module.real_font_names(pdf.pages[1])["CIDFont+F1"], "CIDFont+F1+DemoSerif")

    def test_no_name_table_or_a_broken_font_keeps_the_old_name(self):
        broken = demo_font(4, name="DemoSerif-Bold")[:30]             # ตัดไฟล์ฟอนต์กลางตาราง
        for data in (demo_font(4, with_name=False), broken, b"junk"):
            pdf, page = open_page([{"fonts": {"F1": ("CIDFont+F1", data, {36: "A"}, ())}, "runs": [("F1", [36], 72, 700)]}])
            with pdf:
                self.assertEqual(checker_module.real_font_names(page), {})
                self.assertEqual(page.chars[0]["fontname"], "CIDFont+F1")

    def test_a_page_without_a_font_table_is_left_alone(self):
        page = SimpleNamespace(chars=[{"fontname": "CIDFont+F1", "text": "A"}])
        self.assertEqual(checker_module.real_font_names(page), {})
        self.assertEqual(page.chars[0]["fontname"], "CIDFont+F1")


class Update282Bold(unittest.TestCase):
    """ก. การดูตัวหนาใช้ชื่อจริง — เดิมได้ส้ม "ไฟล์นี้ไม่มีฟอนต์ที่บอกว่าเป็นตัวหนา" ทั้งที่หัวข้อหนาครบ"""

    def page(self, bold_name="DemoSerif-Bold"):
        latin = {g: chr(g + 29) for g in range(36, 62)}
        return open_page([{"fonts": {"F1": ("CIDFont+F1", demo_font(64, name=bold_name), latin, ()),
                                     "F2": ("CIDFont+F2", demo_font(64, name="DemoSerif"), latin, ())},
                           "runs": [("F1", [38, 50, 49, 55, 40, 49, 55, 54], 72, 700),      # CONTENTS
                                    ("F2", [36, 37, 38], 72, 600)]}])

    def test_a_hidden_bold_font_is_seen(self):
        pdf, page = self.page()
        with pdf:
            self.assertFalse(checker_module.bold_is_undetectable(page))
            lines = checker_module._font_lines(page)
            self.assertEqual([(line["text"], line["bold_ratio"]) for line in lines], [("CONTENTS", 1.0), ("ABC", 0.0)])

    def test_still_undetectable_when_no_font_says_bold(self):
        pdf, page = self.page(bold_name="DemoSerif")
        with pdf:
            self.assertTrue(checker_module.bold_is_undetectable(page))


class Update282ThaiType0(unittest.TestCase):
    """ข./ค. ฟอนต์ไทยแบบ Type0 ที่ ToUnicode ไม่มีรูปสำรอง"""

    def setUp(self):
        checker_module._OUTLINE_CODES_CACHE.clear()
        self.addCleanup(checker_module._OUTLINE_CODES_CACHE.clear)

    def text(self, cids, font=None, pairs=None, base="CIDFont+F6"):
        pairs = dict(LATIN | THAI) if pairs is None else pairs
        pdf, page = open_page([{"fonts": {"F1": (base, font or thai_font(), pairs, ZERO)}, "runs": [("F1", cids, 72, 700)]}])
        with pdf:
            return checker_module._page_text(page), checker_module.font_damage_score(page)

    def test_a_low_tone_mark_comes_back_through_gsub(self):
        self.assertEqual(self.text([154, 184, 201]), ("ที่", 0))         # ท ี + ่ ตัวต่ำ (glyph 201 = รูปสำรองของ 110)
        self.assertEqual(self.text([164, 202]), ("ม้", 0))

    def test_digits_come_back_through_the_standard_glyph_order(self):
        self.assertEqual(self.text([346, 349, 350, 353]), ("2569", 0))

    def test_the_order_rule_needs_enough_agreeing_labels(self):
        few = {g: chr(g + 29) for g in (36, 40, 44)} | THAI
        text, damage = self.text([154, 346, 164], pairs=few)
        self.assertEqual(text, "ท" + checker_module._UNREADABLE_GLYPH + "ม")
        self.assertGreater(damage, 0)

    def test_one_label_against_the_order_stops_the_rule(self):
        against = dict(LATIN | THAI)
        against[50] = "x"                                                # glyph 50 ควรเป็น "O"
        text, damage = self.text([154, 346, 164], pairs=against)
        self.assertEqual(text, "ท" + checker_module._UNREADABLE_GLYPH + "ม")
        self.assertGreater(damage, 0)
        self.assertEqual(self.text([154, 184, 201], pairs=against)[0], "ที่")   # วรรณยุกต์ยังถอดได้ (ToUnicode บอกต้นทาง)

    def test_an_unknown_source_is_not_guessed(self):
        font = thai_font(gsub=THAI_GSUB + [(250, 300)])                   # glyph 250 ไม่มีใน ToUnicode
        text, damage = self.text([154, 300, 164], font=font)
        self.assertEqual(text, "ท" + checker_module._UNREADABLE_GLYPH + "ม")
        self.assertGreater(damage, 0)

    def test_two_sources_with_different_letters_are_not_decoded(self):
        font = thai_font(gsub=[(110, 201), (164, 201)] + [(19 + k, 344 + k) for k in range(10)])
        text, _damage = self.text([154, 184, 201], font=font)
        self.assertNotIn("\u0e48", text)

    def test_shape_table_decodes_and_wins_ties(self):
        outlines = {201: glyph(TRIANGLE), 202: glyph(SQUARE)}
        font = thai_font(outlines=outlines, gsub=[(19 + k, 344 + k) for k in range(10)])      # ไม่มี GSUB ของวรรณยุกต์
        data = font
        tables = checker_module._sfnt_tables(data)
        shapes = {checker_module._sfnt_outline_key(data, tables, 201): "\u0e48",
                  checker_module._sfnt_outline_key(data, tables, 202): "\u0e49"}
        with mock.patch.dict(checker_module._THAI_FONT_OUTLINES, shapes):
            self.assertEqual(self.text([154, 184, 201], font=font)[0], "ที่")
            self.assertEqual(self.text([164, 202], font=font)[0], "ม้")

    def test_shape_and_gsub_disagreeing_is_not_decoded(self):
        font = thai_font(outlines={201: glyph(DIAMOND)})
        tables = checker_module._sfnt_tables(font)
        with mock.patch.dict(checker_module._THAI_FONT_OUTLINES,
                             {checker_module._sfnt_outline_key(font, tables, 201): "\u0e4b"}):   # รูปร่างว่า ๋ GSUB ว่า ่
            text, _damage = self.text([154, 184, 201], font=font)
        self.assertNotIn("\u0e48", text)
        self.assertNotIn("\u0e4b", text)

    def test_a_font_without_thai_is_not_touched(self):
        font = demo_font(gsub=[(19 + k, 344 + k) for k in range(10)], outlines=used_outlines())
        text, damage = self.text([36, 346, 37], font=font, pairs=dict(LATIN))
        self.assertEqual(text, "A" + checker_module._UNREADABLE_GLYPH + "B")
        self.assertGreater(damage, 0)

    def test_without_gsub_nothing_changes(self):
        font = demo_font(name="DemoThai", outlines=used_outlines())
        text, damage = self.text([154, 201, 164], font=font)
        self.assertEqual(text, "ทม")                 # รหัสกว้างศูนย์ที่อ่านไม่ได้ถูกทิ้งเหมือน 2.8.1 · ยังนับเป็นฟอนต์เพี้ยน
        self.assertGreater(damage, 0)

    def test_a_glyph_without_an_outline_is_not_decoded(self):
        """glyph ว่าง (วาดแล้วไม่เห็นอะไร) ไม่ถอดแม้ GSUB บอกว่าเป็นวรรณยุกต์ — ไม่ให้กลายเป็นนิคหิต/วรรณยุกต์ที่ไม่มีในหน้า"""
        font = demo_font(name="DemoThai", gsub=THAI_GSUB)
        text, damage = self.text([154, 201, 164], font=font)
        self.assertEqual(text, "ทม")                 # รหัสกว้างศูนย์ที่อ่านไม่ได้ถูกทิ้งเหมือน 2.8.1 · ยังนับเป็นฟอนต์เพี้ยน
        self.assertGreater(damage, 0)

    def test_the_reader_works_whatever_the_font_is_called(self):
        """ข./ค. อาศัยหลักฐานในฟอนต์ ไม่ใช่ชื่อ — ฟอนต์ชื่อปกติได้ผลเดียวกัน"""
        self.assertEqual(self.text([154, 184, 201], base="ABCDEF+DemoThai"), ("ที่", 0))

    def test_text_the_file_labels_is_never_changed(self):
        self.assertEqual(self.text([36, 72, 154, 184, 110])[0], "Aeที่")

    def test_gsub_single_substitutions_are_read(self):
        font = demo_font(8, gsub=[(1, 5), (2, 6), (3, 5)])
        self.assertEqual(checker_module._sfnt_single_substitutes(font, checker_module._sfnt_tables(font)),
                         {5: {1, 3}, 6: {2}})
        no_gsub = demo_font(8)
        self.assertEqual(checker_module._sfnt_single_substitutes(no_gsub, checker_module._sfnt_tables(no_gsub)), {})

    def test_the_result_is_kept_per_font(self):
        font = thai_font()
        pdf, page = open_page([{"fonts": {"F1": ("CIDFont+F6", font, dict(LATIN | THAI), ZERO)},
                                "runs": [("F1", [154, 184, 201], 72, 700)]}])
        with pdf:
            checker_module._page_text(page)
            with mock.patch.object(checker_module, "_sfnt_single_substitutes",
                                   side_effect=AssertionError("ต้องใช้ผลที่จำไว้")):
                page._real_font_names = None
                self.assertEqual(checker_module._outline_glyph_codes(page)["CIDFont+F6+DemoThai"]["(cid:201)"], "\u0e48")


if __name__ == "__main__":
    unittest.main()
