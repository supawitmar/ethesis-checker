"""คลังรูปแบบคุณวุฒิวิชาชีพ (แพทย์ ทันตแพทย์ พยาบาล เภสัช) — อัปเดต 2.9.1

เจ้าของ 29 ธ.ค. 2569: "สอนให้ระบบรู้จากคุณวุฒิหน่อย อันนี้มันเป็นของหมอ อว วว Thai board อะไรพวกนี้ … ทำ คลังไว้ให้รู้ก็ได้
จะได้ไม่มองพลาด"

ใช้ "รูปแบบ" ไม่ใช่รายชื่อสาขา สาขาใหม่จึงไม่ต้องเพิ่ม · ชื่อทางการจากเว็บทางการ (หัวหน้าทีมค้น 29 ธ.ค. 2569):
- ราชวิทยาลัยทันตแพทย์ฯ: อนุมัติบัตร/วุฒิบัตร = "Diplomate, Thai Board of …" (จุลภาคเป็นส่วนของชื่อคุณวุฒิ) ·
  หลักสูตร "Diploma of the Thai Board of …" ย่อ "Dip., Thai Board of …" · ไทย ว.ท.
- แพทย์: "Diploma of the Thai Board of …" · ไทย ว.ว. / อ.ว.
- พยาบาล: "Diplomate, Thai Board of Advanced Practice in …" · ไทย วพย. / อพย.
- เภสัช: "Board Certified Pharmacotherapy" ย่อ BCP · ไทย ว.ภ.

ไม่ตัดสินว่าคุณวุฒิใดสูงกว่า และไม่มีกฎของตัวเอง — ตัวแยกชื่อกับคุณวุฒิ (บทคัดย่อ หน้าลงนาม) ถามที่นี่ว่าช่องหนึ่งเป็นคุณวุฒิไหม
ชื่อคนต้องยังเป็นชื่อ: ทุกรูปแบบต้องมีคำบอกชนิดคุณวุฒิ "นำหน้า" ช่อง หรือ Board ตามด้วย of/in/(สาขา)/Certified
("ALPHA BOARD" "BRAVO FELLOW" "CHARLIE DIP" ยังเป็นชื่อ)
"""
import re

# คำนำคุณวุฒิที่ต้องมีชื่อ Board ตามมา ("Diplomate," / "Dip.," / "Diploma of the") — เล่มพิมพ์จุลภาคคั่นจึงอยู่คนละช่อง
_LEAD = r'(?:Diplomate|Diploma|Dip\.?)'
_LEAD_ONLY = re.compile(rf'^{_LEAD}\s*(?:of(?:\s+the)?)?\s*$', re.I)

# <Diplomate|Diploma|Dip.> [,] [of] [the] <ไม่เกิน 3 คำ: Thai / American / Sub-specialty …> Board <of|in|(…)|Certified> …
# สาขาที่มี AND/และ/& อยู่ในช่องเดียวกัน (ไม่ถูกตัด)
_BOARD = re.compile(
    rf'^(?:{_LEAD}\s*,?\s*(?:of\s+)?(?:the\s+)?)?'
    r"(?:[A-Za-z][\w.\-']*\s+){0,3}?"
    r'Board(?:\s*-?\s*Certified\b.*|\s+(?:of|in)\s+\S.*|\s*\([^)]+\).*)$', re.I)

# ตัวย่อ Board Certified ของเภสัช (BCP BCPS BCOP …) — ตัวพิมพ์ใหญ่ทั้งช่อง
_BOARD_CERTIFIED_ABBR = re.compile(r'^BC[A-Z]{1,4}\s*(?:\([^)]*\))?$')

# Fellow / Fellowship of|in … · Fellowship (สาขา)
_FELLOW = re.compile(r'^Fellow(?:ship)?\s*(?:,\s*)?(?:(?:of|in)\s+\S.*|\([^)]+\).*)$', re.I)

# Certificate / Cert. / Diploma / Dip. / Grad. Dip. / Graduate / Higher Graduate / Postgraduate Diploma in|of …
_CERTIFICATE = re.compile(
    r'^(?:(?:Higher|Advanced|Post-?\s*)\s*)?(?:Graduate\s+)?'
    r'(?:Certificate|Cert\.?|Diploma|Dip\.?|Grad\.\s*Dip\.?)\s*,?\s+(?:in|of)\s+\S.*$', re.I)

# ไทยแบบคำเต็ม: วุฒิบัตร… หนังสืออนุมัติ… อนุมัติบัตร… ประกาศนียบัตรบัณฑิต(ชั้นสูง)…
_THAI_WORDS = re.compile(r'^(?:วุฒิบัตร|หนังสืออนุมัติ|อนุมัติบัตร|ประกาศนียบัตรบัณฑิต(?:ชั้นสูง)?|ประกาศนียบัตร)')

# ไทยแบบตัวย่อ: ว.ว. อ.ว. ว.ท. อ.ท. ว.ภ. อ.ภ. วพย. อพย. มีหรือไม่มีจุด (ไม่มีจุด = ต้องเป็นทั้งช่อง) · สาขาในวงเล็บต่อได้
_THAI_ABBR = re.compile(
    r'^(?:[วอ](?:\.\s*)?[วทภ]\.?|[วอ]พย\.?)'      # ช่องว่างคั่นได้เฉพาะหลังจุด ("ว. ว.") — "ว ว" ไม่ใช่
    r'\s*(?:\([^)]*\))?\s*$')

_PATTERNS = (_BOARD, _BOARD_CERTIFIED_ABBR, _FELLOW, _CERTIFICATE, _THAI_WORDS, _THAI_ABBR)


def _clean(text):
    return re.sub(r'\s+', ' ', (text or '')).strip(' ,;')


def is_qualification(text):
    """ทั้งช่องเป็นคุณวุฒิวิชาชีพตามรูปแบบในคลังนี้หรือไม่ ("Diplomate, Thai Board of X" "วว" "BCP" "Cert. in X")"""
    s = _clean(text)
    return bool(s) and any(p.match(s) for p in _PATTERNS)


def is_lead_word(text):
    """ช่องนี้เป็นคำนำคุณวุฒิที่ยังขาดชื่อ Board ("Diplomate" "Dip." "Diploma of the") — ต้องต่อกับช่องถัดไป"""
    return bool(_LEAD_ONLY.match(_clean(text)))


def join_tokens(tokens):
    """รวม "Diplomate" / "Dip." กับช่อง Board ที่ตามมา ("Thai Board of X") เป็นช่องเดียว — ช่องอื่นคงเดิมทุกตัว

    รวมเฉพาะเมื่อช่องถัดไปเป็นชื่อ Board ตามรูปแบบ — คำนำที่ตามด้วยชื่อคนไม่ถูกรวม (คนคนละคนไม่ปนกัน)
    """
    tokens = list(tokens or ())
    out, k = [], 0
    while k < len(tokens):
        tok = tokens[k]
        nxt = tokens[k + 1] if k + 1 < len(tokens) else None
        if nxt is not None and is_lead_word(tok) and _BOARD.match(_clean(nxt)):
            out.append(f'{tok.strip()}, {nxt.strip()}')
            k += 2
            continue
        out.append(tok)
        k += 1
    return out


def _comma_tokens(text):
    return [t for t in (part.strip() for part in re.split(r',(?![^()]*\))', text or '')) if t]


def starts_with_qualification(text):
    """ข้อความ (หนึ่งบรรทัดใต้ชื่อบนหน้าลงนาม) ขึ้นต้นด้วยคุณวุฒิวิชาชีพหรือคำนำคุณวุฒิ — ไม่ใช่ส่วนต่อของชื่อ"""
    tokens = join_tokens(_comma_tokens(text))
    return bool(tokens) and (is_qualification(tokens[0]) or is_lead_word(tokens[0]))


def has_qualification(text):
    """ในข้อความมีช่อง (คั่นจุลภาค) ที่เป็นคุณวุฒิวิชาชีพทั้งช่องไหม"""
    return any(is_qualification(t) for t in join_tokens(_comma_tokens(text)))


def is_capitals(text):
    """บรรทัดอังกฤษตัวพิมพ์ใหญ่ล้วน — รายชื่อกรรมการในบทคัดย่อ ไม่ใช่เนื้อความ"""
    s = text or ''
    return bool(re.search(r'[A-Z]{2}', s)) and s == s.upper()


def ends_mid_qualification(text):
    """ข้อความจบกลางชื่อคุณวุฒิ (คำสุดท้ายเป็น of / in / and / the / & / และ) — สาขาถูกตัดไปบรรทัดถัดไป"""
    return bool(re.search(r'(?:\b(?:of|in|and|the)|&|และ)\s*$', (text or '').strip(), re.I))
