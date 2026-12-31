# -*- coding: utf-8 -*-
"""ข้อความไทยที่หลายโมดูลใช้ร่วมกัน (checker.py อ่านเล่ม · ethesis_import.py อ่านข้อมูลอนุมัติ)"""
import re

# ฟอนต์ไทยรุ่นเก่าวาดตัวที่ต้อง "ขยับที่" ด้วย glyph สำรองที่มีรหัสในช่วง Private Use Area (PUA) U+F700-F71D
#   วรรณยุกต์/การันต์ลดต่ำเมื่อไม่มีสระบน ("ต่อ" "ได้" "วิทยานิพนธ์") · สระบน/วรรณยุกต์เยื้องซ้ายบนพยัญชนะหางสูง
#   (ป ฝ ฟ ฬ: "เป็น" "ปัจจุบัน") · สระล่างลดต่ำ · พยัญชนะตัดเชิงเมื่อมีสระล่าง (ญ ฐ ฎ ฏ) และ ฬ
# โปรแกรมทำ PDF บางตัวเก็บรหัส PUA นี้ไว้แทนอักษรจริง ถ้าไม่แปลงกลับ ระบบจะอ่านวรรณยุกต์หายทั้งเล่ม
# (เล่มจริง ต.ค. 2569: 10,134 ตัวใน 119 หน้า "ได้รับ" กลายเป็น "ไดรับ") และไฟล์ eThesis ทุกไฟล์ก็ใช้รหัสชุดนี้
# ตารางอ่านมาจากไฟล์ฟอนต์ TH Sarabun PSK และ TH Sarabun New เอง: ทุกรหัสชี้ไป glyph ชื่อ "uniXXXX.altN"
# คือ "ตัวสำรองของอักษร U+XXXX" จึงแปลงกลับได้ตรงตัว ไม่ต้องเดา — ตัวเลขขวาคือรหัสอักษรไทยที่ชื่อ glyph บอก
_PUA_GLYPH_OF = {
    0xF700: 0x0E10,                                                                 # ฐ ตัดเชิง
    0xF701: 0x0E34, 0xF702: 0x0E35, 0xF703: 0x0E36, 0xF704: 0x0E37,                 # ิ ี ึ ื เยื้องซ้าย
    0xF705: 0x0E48, 0xF706: 0x0E49, 0xF707: 0x0E4A, 0xF708: 0x0E4B, 0xF709: 0x0E4C,  # ่ ้ ๊ ๋ ์ ต่ำและเยื้องซ้าย
    0xF70A: 0x0E48, 0xF70B: 0x0E49, 0xF70C: 0x0E4A, 0xF70D: 0x0E4B, 0xF70E: 0x0E4C,  # ่ ้ ๊ ๋ ์ ต่ำ
    0xF70F: 0x0E0D,                                                                 # ญ ตัดเชิง
    0xF710: 0x0E31, 0xF711: 0x0E4D, 0xF712: 0x0E47,                                 # ั ํ ็ เยื้องซ้าย
    0xF713: 0x0E48, 0xF714: 0x0E49, 0xF715: 0x0E4A, 0xF716: 0x0E4B, 0xF717: 0x0E4C,  # ่ ้ ๊ ๋ ์ เยื้องซ้าย
    0xF718: 0x0E38, 0xF719: 0x0E39, 0xF71A: 0x0E3A,                                 # ุ ู ฺ ต่ำ
    0xF71B: 0x0E0E, 0xF71C: 0x0E0F, 0xF71D: 0x0E2C,                                 # ฎ ฏ ฬ
}
_THAI_PUA = {code: chr(thai) for code, thai in _PUA_GLYPH_OF.items()}


def fix_thai_pua(text):
    """แปลงรหัส PUA ของฟอนต์ไทยกลับเป็นอักษรไทยปกติ: "ได" + U+F70B + "รับ" → "ได้รับ" (ดูตารางข้างบน)"""
    return (text or '').translate(_THAI_PUA)

# สระอำเขียนในไฟล์ได้หลายแบบ แต่ตาเห็นเป็นสระอำเหมือนกันทุกแบบ (เจ้าหน้าที่สั่ง 6 ต.ค. 2569: นับทุกแบบเป็นสระอำ)
#   ำ            อักขระเดียว (U+0E33)  เล่มหลายเล่มเก็บแบบนี้
#   ํ + า        นิคหิตกับสระอา       ไฟล์ eThesis ทุกไฟล์ที่ตรวจดู และเล่มบางเล่ม
#   ํ + ่ + า     เมื่อมีวรรณยุกต์ นิคหิตมาก่อนวรรณยุกต์ (นํ้า) นี่คือลำดับที่ระบบอ่านได้จาก PDF จริง
#                 ส่วนลำดับมาตรฐานของ "น้ำ" คือ วรรณยุกต์ + ำ
#   ํ + ช่องว่าง + า  ระบบอ่าน PDF แล้วแทรกช่องว่างเองเมื่อตัว า วางห่างจากพยัญชนะเกินเกณฑ์ (เล่มจริงเล่มหนึ่ง 43 ที่)
#                 า ขึ้นต้นคำไม่ได้ ช่องว่างตรงนั้นจึงไม่มีอยู่จริงแน่นอน
# (ฟอนต์บางตัวเก็บนิคหิตเป็นช่องว่างกว้างศูนย์ — checker._thai_chars แปลงกลับเป็นนิคหิตก่อน แล้วจึงมาถึงที่นี่)
# รวมทุกแบบเป็น ำ ตัวเดียว (วรรณยุกต์ย้ายมาไว้หน้า ำ) — นิคหิตที่ไม่ได้ตามด้วยสระอา (สํสกฤต) ไม่ถูกแตะ
# และ า ที่ไม่มีนิคหิตนำหน้าก็ไม่ถูกแตะ (น้า คือสระอา ไม่ใช่สระอำ)
_SARA_AM_PARTS = re.compile('ํ([่-๋]*) *[าำ]')


def fold_sara_am(text):
    """รวมสระอำทุกแบบเป็น ำ ตัวเดียว: ํา → ำ · ํำ → ำ · นํ้า → น้ำ · จํ า → จำ"""
    return _SARA_AM_PARTS.sub(lambda m: m.group(1) + 'ำ', text or '')


def fold_sara_am_in(value):
    """fold_sara_am กับข้อความทุกตัวในโครงข้อมูล (str / list / tuple / dict) — ใช้กับข้อมูลอนุมัติทั้งชุด

    คืนโครงใหม่ ไม่แก้ของเดิม ค่าที่ไม่ใช่ข้อความ (ตัวเลข None) คงเดิม
    """
    if isinstance(value, str):
        return fold_sara_am(value)
    if isinstance(value, dict):
        return {key: fold_sara_am_in(item) for key, item in value.items()}
    if isinstance(value, list):
        return [fold_sara_am_in(item) for item in value]
    if isinstance(value, tuple):
        return tuple(fold_sara_am_in(item) for item in value)
    return value


# คำนำหน้าชื่อ "นักศึกษา" — ตัดออกก่อนเทียบเสมอ (เจ้าหน้าที่ ก.ค. 2569: "ชื่อนักศึกษา ให้ตรวจแบบไม่มีคำนำหน้า ถ้ามีให้เตือนส้ม")
# และตัดตั้งแต่ตอนอ่านไฟล์ eThesis เข้าฟอร์ม (เจ้าหน้าที่ 6 ต.ค. 2569: "หลักการเขียนในเล่ม มันต้องเขียนแบบไม่มี คำนำหน้า
# ถ้างั้นแก้ไข ให้การอ่านฟอร์มจากไฟล์ ที่แนบเข้าไปให้ตัดคำนำหน้านามทิ้งไปก่อนตรวจเลย") — ตัวเดียวกันทั้ง checker และ ethesis_import
#
# ยศทหาร/ตำรวจเขียนย่อได้หลายสิบแบบ (พ.จ.ต. จ.ส.อ. ร.ต.อ. น.ท. พล.ต.ต. ก.ท. ทพญ. ...) ไล่รายคำไม่มีวันครบ จึงจับ
# "อักษรไทย 1-4 ตัวคั่นด้วยจุด" เป็นรูปแบบเดียว — ชื่อคนไทยไม่มีจุดอยู่แล้ว จึงไม่ไปโดนชื่อจริง
# ฝั่งอังกฤษยศมักตามด้วยเลขชั้น ("CPO 3 ...") จึงเผื่อเลขท้ายคำนำหน้าไว้ด้วย · หน่วยที่นำหน้ายศตัดไปพร้อมยศ
# (Pol. = ตำรวจ · VDC = กองอาสารักษาดินแดน ไฟล์ eThesis เขียน "VDC Lt Col ..." ต.ค. 2569)
#
# อัปเดต 2.11 (เจ้าของ 30 ธ.ค. 2569 "สั่งให้ระบบไม่ต้องเช็คคำนำหน้านาม ของนักศึกษาในกรณีที่มันไม่ใช่ นาย นาง นางสาว หน่อย
# เช็คแค่ชื่อก็พอ" · BUG-007): ข้อมูลอนุมัติ "Acting SUB LT <ชื่อ> <สกุล>" ตัดเหลือ "SUB LT ..." แล้วแดงผิด — เพิ่มยศเต็ม/ย่อ
# ทุกเหล่า (ว่าที่/Acting + ยศใดก็ได้ · ตำรวจ · อากาศ · เรือ) ฐานันดร สมณศักดิ์ และตำแหน่งวิชาการ · ตัดทีละคำจากหน้าสุด
# และต้องเหลือชื่อ-สกุลอย่างน้อย 2 คำ (strip_student_title) · คำไทยที่เป็นต้นชื่อจริงได้ (พระ/พระมหา) ต้องมีเว้นวรรคตามหลัง
_THAI_RANK = (r'(?:พลเรือ|พล|พัน|ร้อย|นาวา|เรือ|พันจ่า|จ่าสิบ|จ่า|สิบ)(?:ตำรวจ|อากาศ|เรือ)?(?:เอก|โท|ตรี|จัตวา)'
              r'|(?:จ่าสิบ|ดาบ|พล)ตำรวจ')
_THAI_ABBR = r'(?:[ก-๙]{1,4}\.\s*){1,4}'
# คำนำหน้าอังกฤษหนึ่งคำ (หรือคำคู่ที่แยกกันไม่ได้) — ตัดทีละคำ ยศหลายคำ ("Lieutenant Colonel" "Pol. Snr. Sgt. Maj.") จึงหมดเอง
_EN_TITLE_WORD = (
    r'(?:Acting|Sub-?\s*(?:Lt|Lieut|Lieutenant)|Sub|(?:1st|2nd|First|Second)\s*(?:Lt|Lieut|Lieutenant)\b'
    r'|First\s+Class|Lt\.?\s*\(?JG\)?|\(?JG\)?'
    r'|(?:Rear|Vice)\s+Admiral|Special(?=\s+Col)|Lance(?=\s+Corporal)|Leading\s+Aircraftman|Gen|General|Lt|Lieut|Lieutenant|Col|Colonel|Maj|Major|Capt|Cpt|Captain|Sgt|Sergeant|Snr|Sen|Sr|Cpl|Corporal'
    r'|Pvt|Private|Cdr|Commander|Adm|Admiral|Brig|Brigadier|Ens|Ensign|C?PO\d*|Pol|Police|VDC|Mom\s+(?:Luang|Rajawongse|Chao)'
    r'|Flying\s+Officer|Pilot\s+Officer|Plt\.?\s*Off|Flight\s+Lieutenant|Flt|Squadron\s+Leader|Sqn\.?\s*Ldr'
    r'|Wing\s+Commander|Wg\.?\s*Cdr|Group\s+Captain|Gp\.?\s*Capt|Air(?:\s+(?:Vice|Chief))?\s+Marshal'
    r'|(?:Chief\s+)?Petty\s+Officer|Warrant\s+Officer|(?:Master|Staff)\s+Sergeant'
    r'|Phra\s*Maha|Phra|Ven|Venerable|Rev|Reverend|Sister|Prof|Professor|Asst|Assistant|Assoc|Associate|Pharm'
    r'|Mr|Mrs|Miss|Ms|Dr)')
STUDENT_TITLE_PREFIX = re.compile(
    r'^\s*(?:'
    # "หญิง" ต่อท้ายยศได้ เช่น "ร.ต.อ.หญิง" / "พันเอกหญิง" ต้องตัดไปด้วย
    + _THAI_ABBR + r'(?:หญิง)?'
    r'|ว่าที่\s*(?=' + _THAI_RANK + r'|' + _THAI_ABBR + r')|'
    r'นายแพทย์|แพทย์หญิง|ทันตแพทย์หญิง|ทันตแพทย์|สัตวแพทย์หญิง|สัตวแพทย์|เภสัชกรหญิง|เภสัชกร|'   # ต้องมาก่อน "นาย"
    r'(?:' + _THAI_RANK + r')(?:หญิง)?|'
    r'หม่อมราชวงศ์|หม่อมหลวง|หม่อมเจ้า|พระมหา(?=\s)|พระครู(?:ปลัด|สังฆรักษ์|สมุห์|ใบฎีกา|วินัยธร|ธรรมธร)?|พระ(?=\s)|สามเณร|แม่ชี|'
    r'เด็กชาย|เด็กหญิง|พลทหาร|อาสาสมัครทหารพราน|(?:ผู้ช่วย|รอง)?ศาสตราจารย์|อาจารย์|'
    r'นางสาว|นาง(?=\s|[ก-ฮเ-ไ])|นาย(?=\s|[ก-ฮเ-ไ])|'
    r'(?:[A-Z]\.){2,4}'
    r'|Dental\s+Surgeon\b|Dentist\b|Pharmacist\b'
    r'|' + _EN_TITLE_WORD + r'(?![A-Za-z])\.?'
    r')\s*\.?\s*(?:\d+(?![A-Za-z0-9]))?\s*', re.I)   # เลขชั้น "CPO 3" แต่ไม่กิน "2" ของ "2nd Lt."
# นาย/นาง/นางสาว ไม่ซ้อนกัน จึงตัดได้ครั้งเดียว — ไม่งั้นชื่อที่ขึ้นต้นด้วยคำเดียวกัน ("นางสาว นางนวล ...") ถูกกินต่อ
_HONORIFIC_TH = re.compile(r'^\s*(?:นางสาว|นาง|นาย)')


def student_title_parts(name):
    """(คำนำหน้าที่ตัดออกทีละคำ, ชื่อ-สกุลที่เหลือ) — ตัดซ้ำจนหมด ("VDC Lt Col ..." "ว่าที่ ร.ต. ดร. ...")

    อัปเดต 2.11: หยุดก่อนตัดถ้าจะเหลือชื่อไม่ถึง 2 คำ ทั้งที่ก่อนตัดมีอย่างน้อย 2 คำ ("Major Smith" / "Sister Jones" เป็นชื่อ-สกุล)
    """
    s = (name or "").strip()
    parts, honorific_done = [], False
    while s:
        if _HONORIFIC_TH.match(s):
            if honorific_done:
                break
            honorific_done = True
        nxt = STUDENT_TITLE_PREFIX.sub('', s, count=1).strip()
        if nxt == s or not nxt or (len(s.split()) >= 2 and len(nxt.split()) < 2):
            break
        parts.append(s[:len(s) - len(nxt)].strip())
        s = nxt
    return parts, s


def strip_student_title(name):
    """ตัดคำนำหน้า/ยศออกจากชื่อนักศึกษา เหลือเฉพาะชื่อ-สกุล (ดู student_title_parts)"""
    return student_title_parts(name)[1] or (name or "").strip()


# คำนำหน้าทั่วไปบนหน้าปก/บทคัดย่อ = ส้ม (อัปเดต 2.11 เจ้าของ 30 ธ.ค. 2569) — นอกจากนี้ (ยศ ว่าที่ ดร. นพ. ม.ล. ฯลฯ)
# เหลืองทุกหน้า · "นายแพทย์" ไม่ใช่ "นาย" · "น.ส." อาจติดอยู่ท้ายยศย่อในก้อนเดียว ("ร.ต.น.ส.")
_PLAIN_HONORIFIC = re.compile(r'(?<![ก-๙])(?:นางสาว|นาง|นาย)(?!แพทย์)|(?<![ก-๙])น\.\s*ส\.'
                              r'|(?<![A-Za-z])(?:Mrs|Mr|Miss|Ms)(?![A-Za-z])\.?', re.I)


def plain_honorifics(title):
    """คำนำหน้าทั่วไป (นาย/นาง/นางสาว/น.ส./Mr./Mrs./Miss/Ms.) ที่อยู่ในคำนำหน้าที่ตัดออกมา — '' ถ้าไม่มี"""
    return ' '.join(m.group(0) for m in _PLAIN_HONORIFIC.finditer(title or ''))
