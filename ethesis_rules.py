"""Central rule registry for the deterministic e-thesis checker.

Keep policy decisions here.  ``checker.py`` implements these rules but should
not silently invent a different threshold or expand the body-content scope.
"""

# Source precedence is intentional.  The manual contains illustrative text
# that occasionally conflicts with the announcement (for example,
# "LITERATURE REVIEWS" vs. "LITERATURE REVIEW").  In a conflict, use the
# higher-ranked source and record the discrepancy instead of silently choosing.
SOURCE_PRECEDENCE = (
    "announcement_2569",
    "formatting_manual_2569",
    "official_template_2026",
    "approved_ethesis_data",
    "staff_operational_policy",
)

SOURCE_DOCUMENTS = {
    "announcement_2569": {
        "title": "ประกาศบัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล เรื่องข้อกำหนดและแนวปฏิบัติสำหรับการจัดทำรูปเล่มอิเล็กทรอนิกส์ พ.ศ. 2569",
        "file": "../PR07283.pdf",
        "effective": "2 มีนาคม 2569",
        "authority": 1,
    },
    "formatting_manual_2569": {
        "title": "คู่มือการจัดรูปแบบรูปเล่มอิเล็กทรอนิกส์",
        "file": "../คู่มือ_การจัดรูปแบบรูปเล่มอิเล็กทรอนิกส์.pdf",
        "authority": 2,
    },
    "official_template_2026": {
        "title": "Electronic File template-2026",
        "file": "../Electronic File template-2026/",
        "authority": 3,
    },
    "approved_ethesis_data": {
        "title": "ข้อมูลอนุมัติจากระบบ eThesis/เอกสาร บฑ.1",
        "file": "ข้อมูลที่เจ้าหน้าที่กรอกในแบบฟอร์ม",
        "authority": 4,
    },
    "staff_operational_policy": {
        "title": "กติกาปฏิบัติงานตรวจอย่างเข้มของเจ้าหน้าที่",
        "file": "กฎภายในระบบ",
        "authority": 5,
    },
}

# ความหมายของแต่ละสี (อัปเดต 1.31.1 · เจ้าของยืนยันถ้อยคำไทย 15 ธ.ค. 2569 "Use these" — ห้ามแต่งเพิ่ม)
# อัปเดต 1.33: ถ้อยคำสีแดงชุดใหม่ (ปุ่ม "ระบบตรวจผิด") เจ้าของอนุมัติ 17 ธ.ค. 2569 — สองบรรทัด (\n) หน้าเว็บแสดงการขึ้นบรรทัด
# แสดงส่วนบนหน้ากฎ (/rules) และส่วนบนรายงานฝั่งเจ้าหน้าที่ ผ่าน templates/_zone_definitions.html ที่เดียว
# ไม่เข้าการพิมพ์รายงาน ไม่เข้าข้อความสรุปถึงนักศึกษา และไม่เข้าชีท · ถ้อยคำต้องตรงพฤติกรรมของ Report.verdict /
# summary_verdict / zone_counts / issues_to_fix / issues_pending — แก้พฤติกรรมเมื่อไหร่ต้องแก้ถ้อยคำนี้ด้วย
ZONE_DEFINITIONS = (
    {"zone": "RED", "icon": "🔴", "label_th": "ไม่ผ่าน", "label_en": "Must fix",
     "th": "ผิดชัดเจนตามประกาศ คู่มือ หรือข้อมูลอนุมัติ ผลรวมเป็น \"ไม่ผ่าน\" และเข้าข้อความสรุปถึงนักศึกษา\n"
           "ถ้าเจ้าหน้าที่ตรวจแล้วว่าระบบเข้าใจผิด ให้กด \"ระบบตรวจผิด\" ข้อนั้นจะไม่ถูกนับและไม่ลงชีต",
     "en": "Clearly wrong under the announcement, the manual or the approved data. The overall result is "
           "\"Not passed\" and the item goes into the summary to the student.\n"
           "If staff check and find the system got it wrong, press \"False alarm\": the item is not counted "
           "and does not go to the sheet."},
    {"zone": "ORANGE", "icon": "🟠", "label_th": "รอยืนยัน", "label_en": "Pending confirmation",
     "th": "อาจผิด แต่ระบบตัดสินเองไม่ได้ (เช่น อ่านตัวอักษรจากฟอนต์ไม่ออก) หรือผิดรูปแบบเล็กน้อยที่ให้เจ้าหน้าที่ตัดสิน · "
           "ผลรวมเป็น \"รอยืนยัน\" จนกว่าเจ้าหน้าที่จะกด และอยู่ในข้อความสรุปในกลุ่ม \"รอยืนยัน\" · "
           "กด \"ไม่ผ่าน\" = นับเป็นแดงและย้ายไปกลุ่ม \"กรุณาแก้ไข\" · "
           "กด \"ผ่าน\" = ข้อนั้นหายจากข้อความสรุปและผลรวม",
     "en": "May be wrong, but the system cannot decide by itself (e.g. it cannot read the letters from the font), "
           "or a minor format issue left to staff to decide · The overall result is \"Pending confirmation\" until "
           "staff press a button, and the item is in the summary under \"awaiting confirmation\" · "
           "Press \"Fail\" = counted as red and moved to the \"Please fix\" group · "
           "Press \"Pass\" = the item leaves the summary and the overall result"},
    {"zone": "YELLOW", "icon": "🟡", "label_th": "ข้อสังเกต", "label_en": "Notice",
     "th": "จุดที่ควรรู้หรือแนะนำให้แก้ แต่ไม่ถือว่าผิด · "
           "ไม่กระทบผลรวมและไม่เข้าข้อความสรุป เล่มที่มีแต่สีเหลืองยังได้ \"ผ่าน\" · "
           "เว้นแต่เจ้าหน้าที่กด \"ไม่ผ่าน\" = นับเป็นแดงและเข้าข้อความสรุป",
     "en": "Worth knowing or recommended to fix, but not counted as wrong · Does not affect the overall result "
           "and is not in the summary; a document with only yellow items still gets \"Passed\" · "
           "Unless staff press \"Fail\" = counted as red and added to the summary"},
    {"zone": "STAFF", "icon": "🟣", "label_th": "เจ้าหน้าที่ตรวจเอง", "label_en": "Staff checks",
     "th": "เรื่องที่ระบบตรวจจากไฟล์ไม่ได้ ต้องดูด้วยตา · ขึ้นเป็นรายการให้เจ้าหน้าที่ติ๊ก ไม่นับเป็นสี · "
           "เว้นแต่เลือกว่า \"ผิด\" = นับเป็นแดงและเข้าข้อความสรุป",
     "en": "Things the system cannot check from the file and that must be checked by eye · Listed for staff to "
           "tick, not counted as a colour · Unless \"wrong\" is chosen = counted as red and added to the summary"},
)

RULE_CATALOG = {
    "FILE.PDF": {
        "title": "ไฟล์เดียวและเป็น PDF ที่อ่านได้",
        "title_en": "One readable PDF file",
        "checks": "ส่งไฟล์เดียว เป็น PDF และระบบเปิดอ่านได้",
        "checks_en": "A single file, in PDF format, that the system can open and read",
        "basis": "ข้อกำหนดทางการ",
        "references": ("ประกาศฯ ข้อ 5.1 หน้า 7",),
    },
    "PAGE.NUMBERING": {
        "title": "การลำดับเลขหน้าและความต่อเนื่อง",
        "title_en": "Page numbering and continuity",
        "checks": (
            "ส่วนนำทุกหน้าใช้เลขหน้าตามภาษาของเล่ม (เล่มอังกฤษ = เลขโรมัน i ii iii · เล่มหลักสูตรไทย "
            "= พยัญชนะไทย ก ข ค) เรียงต่อเนื่อง ไม่ซ้ำ ไม่ข้าม · ส่วนเนื้อหาเริ่มที่ 1 "
            "และส่วนท้ายต่อเนื่อง · หน้าที่มีข้อความต้องพิมพ์เลขหน้าทุกส่วน"
        ),
        "checks_en": (
            "Every front-matter page uses the page-number style of the document's language (English "
            "document = roman numerals i ii iii; Thai-program document = Thai letters ก ข ค), in "
            "order with no repeats or gaps; the body starts at 1 and the end matter continues; every "
            "page with text must carry a page number"
        ),
        "basis": "ประกาศฯ และคู่มือ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4 และข้อ 4.2.2.2 หน้า 7",
            "คู่มือ หน้า 6, 16-21, 23, 42, 59, 82 และ 98",
            "กติกาปฏิบัติงาน (เจ้าของสั่ง 28 ต.ค. 2569 อัปเดต 1.8): หน้าส่วนเนื้อหาและส่วนท้ายที่มีข้อความ"
            "แต่ไม่ได้พิมพ์เลขหน้า = สีแดงข้อเดียว แบบเดียวกับส่วนนำ",
            "เจ้าของ 1 ม.ค. 2570 (อัปเดต 2.11.1): \"หน้าแรกของแต่ละบทมันไม่มีเลขหน้า อยากให้ปรับการแจ้ง\" แล้วอนุมัติร่าง "
            "\"ใช้แบบนี้\" — หน้าแรกของบทไม่มีเลขหน้า = แดงข้อเดียว บอกบทและเลขที่ต้องเติมบรรทัดละบท",
        ),
    },
    "PAGE.NUMBERING_SEQUENCE": {
        "title": "ความต่อเนื่องของเลขหน้า (ส่วนนำ)",
        "title_en": "Page-number continuity (front matter)",
        "checks": "เลขหน้าส่วนนำต้องเรียงต่อเนื่อง ไม่ซ้ำ ไม่ข้าม",
        "checks_en": "Front-matter page numbers must run in order with no repeats or gaps",
        "basis": "ประกาศฯ คู่มือ และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4",
            "คู่มือ หน้า 6, 16-21",
            "กติกาปฏิบัติงาน (ก.ย. 2569): เจ้าหน้าที่กำหนดให้เป็นสีส้ม",
        ),
        # แยกจาก PAGE.NUMBERING เพราะกฎนั้นคุมหลายเรื่องที่ยังเป็นสีแดงอยู่
        # (ชนิดเลขหน้าผิด / ไม่มีเลขหน้า / เลขหน้าอารบิกไม่เริ่มที่บทที่ 1)
        # อัปเดต 1.8: เหลือเฉพาะส่วนนำ — ส่วนเนื้อหา/ส่วนท้ายย้ายไป PAGE.NUMBERING_SEQUENCE_BODY (เหลือง)
        "failure_zone": "ORANGE",
    },
    "PAGE.NUMBERING_SEQUENCE_BODY": {
        "title": "ความต่อเนื่องของเลขหน้า ส่วนเนื้อหาและส่วนท้าย (ข้อสังเกต)",
        "title_en": "Page-number continuity, body and end matter (note)",
        "checks": "เลขหน้าส่วนเนื้อหาและส่วนท้ายควรเรียงต่อเนื่อง แจ้งข้อเดียวของส่วนนี้ บอกหน้าแรกที่พบ",
        "checks_en": (
            "Body and end-matter page numbers should run in order; one item for the whole part, "
            "naming the first page found"
        ),
        "basis": "ประกาศฯ คู่มือ และกติกาปฏิบัติงาน (เจ้าของสั่ง 28 ต.ค. 2569 อัปเดต 1.8)",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4",
            "คู่มือ หน้า 6, 16-21",
            "กติกาปฏิบัติงาน (เจ้าของสั่ง 28 ต.ค. 2569): เลขหน้าไม่ต่อเนื่องในส่วนเนื้อหาและส่วนท้าย = สีเหลือง "
            "ข้อเดียวของส่วนนี้ บอกหน้าแรกที่พบ (ส่วนนำยังเป็นสีส้ม)",
        ),
        "failure_zone": "YELLOW",
    },
    "PAGE.BACK_MATTER_RESTART": {
        "title": "ส่วนท้ายเล่มเริ่มเลขหน้าใหม่",
        "title_en": "End matter restarts the page numbers",
        "checks": (
            "เลขหน้าของส่วนท้าย (รายการอ้างอิง/บรรณานุกรม ภาคผนวก ประวัติผู้วิจัย) ต้องต่อเนื่องจากหน้าสุดท้ายของเนื้อหา "
            "ส่วนท้ายที่กลับไปเริ่มเลขใหม่ (เลขไม่เกินหน้าสุดท้ายของเนื้อหา ปกติคือ 1) = สีแดง · "
            "เลขที่ข้าม/ซ้ำจุดอื่นยังเป็นข้อสังเกตของความต่อเนื่องของเลขหน้าเหมือนเดิม · อ่านเลขหน้าไม่ได้ = ไม่แจ้ง"
        ),
        "checks_en": (
            "The page numbers of the end matter (references/bibliography, appendix, biography) must continue from "
            "the last page of the body. End matter that starts its numbers again (at or below the last page of the "
            "body, usually 1) is red. Other skips or repeats stay a note under page-number continuity. Pages whose "
            "numbers cannot be read are not reported."
        ),
        "basis": "ประกาศฯ คู่มือ และกติกาปฏิบัติงาน (เจ้าของเลือก \"Red\" 17 ธ.ค. 2569 อัปเดต 1.34)",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4",
            "คู่มือ หน้า 6, 16-21",
            "กติกาปฏิบัติงาน (เจ้าของเลือก 17 ธ.ค. 2569): ส่วนท้ายที่เริ่มเลขหน้า 1 ใหม่หลังเนื้อหา = สีแดง "
            "จุดเดียวกันไม่แจ้งซ้ำเป็นข้อสังเกตความต่อเนื่องของเลขหน้า",
        ),
    },
    "PAGE.SIGNATURE_LABEL": {
        "title": "เลขหน้าของหน้าลงนามต้องเป็น ก/ข (ไทย) หรือ i/ii (อังกฤษ)",
        "title_en": "Signature-page numbers must be ก/ข (Thai) or i/ii (English)",
        "checks": "เลขหน้าของหน้าลงนามต้องเป็น ก/ข (เล่มไทย) หรือ i/ii (เล่มอังกฤษ)",
        "checks_en": "The signature pages must be numbered ก/ข (Thai document) or i/ii (English document)",
        "basis": "ประกาศฯ คู่มือ และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "ORANGE",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4 (การลำดับเลขหน้าส่วนนำ)",
            "คู่มือ หน้า 11-12 (หน้าลงนามสองหน้าแรกของส่วนนำ)",
            "กติกาปฏิบัติงาน (ส.ค. 2569): เลขหน้าลงนามที่ผิดทำให้การเรียงเลขหน้า"
            "หน้าอื่นผิดตามไปด้วย จึงแจ้งเป็นสีส้มให้เจ้าหน้าที่ยืนยัน "
            "ไม่ฟ้องแดงซ้ำกับข้อ 'เลขหน้าไม่ต่อเนื่อง' ที่เกิดจากต้นเหตุเดียวกัน",
        ),
    },
    "FORM.LATE_FEE_NOTE": {
        "title": "ข้อความปิดท้าย: ค่าปรับส่งล่าช้า วิธีส่งกลับ และช่องทางติดต่อ",
        "title_en": "Closing note: late fee, how to resubmit, and contacts",
        "checks": (
            "ข้อความปิดท้ายของผลตรวจ แยกตามผล — เล่มไม่ผ่าน: ค่าปรับ วิธีส่งกลับ และช่องทางติดต่อ · "
            "เล่มผ่าน: ขั้นตอนหลังผ่านการตรวจ · เจ้าหน้าที่เลือกเอง ไม่ใช่จุดที่ต้องแก้"
        ),
        "checks_en": (
            "The closing note of the result, by outcome: not passed = late fee, how to resubmit and "
            "contacts; passed = the steps after passing. Chosen by staff; not an item to fix"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "กติกาปฏิบัติงาน (ก.ย. 2569): ระบบไม่รู้เรื่องค่าปรับ เจ้าหน้าที่เลือกเอง "
            "ว่านักศึกษามีค่าปรับหรือไม่ แล้วข้อความปิดท้ายชุดที่กำหนดไว้จะต่อท้าย "
            "ข้อความสรุป ไม่นับเป็นจุดที่ต้องแก้",
        ),
    },
    "FRONT.SIGNATURE_LAYOUT": {
        "title": "โครงสร้างหน้าลงนาม (กรอบตาราง ลำดับการวางชื่อ ฟอนต์ ช่องที่ต้องถมขาว)",
        "title_en": "Signature-page layout (table frame, name order, font, blanked cells)",
        "checks": (
            "โครงสร้างหน้าลงนาม (กรอบตาราง ลำดับการวางชื่อ ฟอนต์ ช่องที่ต้องถมขาว) — ระบบอ่านไม่ได้ "
            "เจ้าหน้าที่เลือกผลเองแล้วถ้อยคำเข้าข้อความสรุป"
        ),
        "checks_en": (
            "The signature-page layout (table frame, name order, font, cells to blank out). The "
            "system cannot read it; staff choose the result and the wording goes into the summary"
        ),
        "basis": "คู่มือและกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "คู่มือ หน้า 11-12 (หน้าลงนามสองหน้าแรกของส่วนนำ) "
            "และลูกศรสีเหลืองในคู่มือที่แสดงลำดับการวางชื่อกรรมการลงในตาราง",
            "กติกาปฏิบัติงาน (ก.ย. 2569): ระบบอ่านโครงสร้างของหน้านี้ไม่ได้ "
            "เจ้าหน้าที่เป็นผู้ตัดสินแล้วกดเพิ่มถ้อยคำชุดที่กำหนดไว้เข้าข้อความสรุป",
        ),
    },
    "FRONT.STRUCTURE": {
        "title": "องค์ประกอบและลำดับของส่วนนำ",
        "title_en": "Front-matter components and order",
        "checks": "องค์ประกอบและลำดับของส่วนนำ (รหัสกฎตั้งต้นของข้อที่อยู่ในส่วนนำ)",
        "checks_en": "Front-matter components and order (the default rule for items in the front matter)",
        "basis": "ประกาศฯ และคู่มือ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1 หน้า 3-4 และข้อ 4.2.1 หน้า 6",
            "คู่มือ หน้า 7-17, 24-34, 83-91 และ 99-107",
        ),
    },
    "FRONT.COVER": {
        # ข้อมูลที่ต้องตรงข้อมูลอนุมัติ (ชื่อเรื่อง/ชื่อผู้เขียน/ปริญญา) อยู่ที่
        # FORM.APPROVED_MATCH — รหัสนี้ใช้กับ "รูปแบบเฉพาะของหน้าปก" เท่านั้น
        "title": "รูปแบบเฉพาะของหน้าปก (บรรทัดปี / ห้ามมีรหัสนักศึกษา)",
        "title_en": "Cover-page specifics (year line, no student ID)",
        "checks": "หน้าปกต้องมีบรรทัดปีที่เป็นปีอย่างเดียว และต้องไม่มีรหัสนักศึกษา",
        "checks_en": "The cover must have a year line holding only the year, and must not show the student ID",
        "basis": "ประกาศฯ คู่มือ และข้อมูลอนุมัติ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.1 หน้า 3",
            "คู่มือ หน้า 10 และ 27 (ตัวอย่างรูปเล่มอังกฤษ)",
            "ข้อมูลอนุมัติจาก eThesis/บฑ.1",
        ),
    },
    "FRONT.COVER_FIRST": {
        "title": "หน้าปกต้องเป็นแผ่นแรกของไฟล์",
        "title_en": "The cover must be the first sheet of the file",
        "checks": "หน้าปกต้องเป็นแผ่นแรกของไฟล์ (ระบบหาหน้าปกจากบรรทัดลิขสิทธิ์ ซึ่งมีเฉพาะบนหน้าปก)",
        "checks_en": (
            "The cover must be the first sheet of the file (the system finds the cover by its "
            "copyright line, which only the cover has)"
        ),
        "basis": "ประกาศฯ คู่มือ และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "ประกาศฯ ข้อ 4.1 หน้า 3 (ลำดับส่วนประกอบของเล่ม)",
            "กติกาปฏิบัติงาน (ก.ย. 2569): ลำดับของไฟล์คือ หน้าปก หน้าลงนาม 1 "
            "หน้าลงนาม 2 กิตติกรรมประกาศ บทคัดย่อ สารบัญ เนื้อหารายบท "
            "รายการอ้างอิง ภาคผนวก (ถ้ามี) และประวัติผู้วิจัย "
            "หน้าปกต้องอยู่แผ่นแรกเสมอ",
        ),
    },
    "FORM.BOOK_LANGUAGE": {
        "title": "ภาษาของเล่มต้องตรงกับหลักสูตรที่ได้รับอนุมัติ",
        "title_en": "The document's language must match the approved program",
        "checks": (
            "ภาษาของเล่มต้องตรงกับหลักสูตรที่ได้รับอนุมัติ — ไม่ตรงทั้งเล่ม = หยุดตรวจส่วนอื่น "
            "แจ้งข้อเดียว"
        ),
        "checks_en": (
            "The document's language must match the approved program; if the whole document is in "
            "the other language, nothing else is checked and one item is reported"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่ และ template ที่แยกตามภาษาของเล่ม",
        "references": (
            "กติกาปฏิบัติงาน (ก.ย. 2569): ถ้าภาษาของเล่มไม่ตรงกับที่ได้รับอนุมัติ "
            "ให้หยุดตรวจส่วนอื่นทั้งหมด แล้วแจ้งจุดผิดข้อเดียวว่าเล่มผิดภาษา "
            "และให้ข้อนี้อยู่บนสุดของรายงาน",
            "Electronic File template-2026: หน้าปกและหน้าลงนามของเล่มไทยกับเล่มอังกฤษ "
            "ใช้ข้อความบังคับคนละชุดกัน",
            "ข้อมูลอนุมัติจาก eThesis/บฑ.1 (ช่องหลักสูตร และบรรทัด \"ภาษาที่เขียน\")",
        ),
    },
    "FORM.DOC_TYPE": {
        "title": "ประเภทเล่มที่เล่มเขียนไว้ต้องตรงกับที่ได้รับอนุมัติ",
        "title_en": "The document type written in the document must match the approved type",
        "checks": (
            "ประเภทเล่มที่เขียนในเล่ม (หน้าปก หน้าลงนาม บรรทัดคณะกรรมการในบทคัดย่อ) "
            "ต้องตรงกับที่ได้รับอนุมัติ เทียบทั้งค่าในไฟล์ eThesis และค่าที่เลือกในแบบฟอร์ม"
        ),
        "checks_en": (
            "The document type written in the document (cover, signature pages, committee line of "
            "the abstract) must match the approved type, compared with both the eThesis file and the "
            "value chosen in the form"
        ),
        "basis": "ข้อมูลอนุมัติ template ทางการ และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "กติกาปฏิบัติงาน (ก.ย. 2569): eThesis อนุมัติเป็นสารนิพนธ์ แต่เล่มเขียน "
            "INDEPENDENT STUDY \"ให้ฟ้องด้วย\" — ประเภทที่อนุมัติยึดตามไฟล์ eThesis "
            "ก่อนช่องประเภทเล่มที่เลือกบนหน้าอัปโหลด",
            "Electronic File template-2026: คำระบุประเภทเล่มบนหน้าปก หน้าลงนาม "
            "และบรรทัดคณะกรรมการที่ปรึกษาในบทคัดย่อ",
            "ข้อมูลอนุมัติจาก eThesis (แผนการศึกษา: วิทยานิพนธ์ / สารนิพนธ์ / การค้นคว้าอิสระ)",
        ),
    },
    "FRONT.TITLE_ONE_LANGUAGE": {
        "title": "หน้าปกและหน้าลงนามต้องมีชื่อเรื่องภาษาเดียว",
        "title_en": "The cover and signature pages carry the title in one language",
        "checks": (
            "หน้าปกและหน้าลงนามต้องมีชื่อเรื่องภาษาเดียวตามภาษาของเล่ม "
            "และหน้าบทคัดย่อแต่ละหน้ามีชื่อเรื่องเฉพาะภาษาของหน้านั้น "
            "(เทียบกับชื่อเรื่องไทย/อังกฤษในข้อมูลอนุมัติ)"
        ),
        "checks_en": (
            "The cover and signature pages must carry the title only in the document's language, and "
            "each abstract page only in its own language (compared with the approved Thai/English "
            "titles)"
        ),
        "basis": "template ทางการแยกตามภาษาของเล่ม และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.1-4.1.1.2 หน้า 3-4",
            "Electronic File template-2026: หน้าปกและหน้าลงนามของแต่ละภาษามีช่อง"
            "ชื่อเรื่องช่องเดียว",
            "กติกาปฏิบัติงาน (ก.ย. 2569): เล่มภาษาไทยให้มีเฉพาะชื่อเรื่องภาษาไทย "
            "เล่มภาษาอังกฤษให้มีเฉพาะชื่อเรื่องภาษาอังกฤษ และต้องเทียบกับชื่อเรื่อง"
            "ที่ดึงจากข้อมูลระบบเท่านั้น",
            "ข้อมูลอนุมัติจาก eThesis/บฑ.1 (ช่องชื่อหัวข้อภาษาไทย และภาษาอังกฤษ)",
        ),
    },
    "FRONT.COVER_REQUIRED": {
        "title": "ข้อความบังคับบนหน้าปก",
        "title_en": "Required text on the cover",
        "checks": (
            "หน้าปกต้องมีข้อความประเภทงาน ชื่อบัณฑิตวิทยาลัย/มหาวิทยาลัย และข้อความลิขสิทธิ์ ตาม "
            "template · ไม่มีข้อมูลอนุมัติ: ข้อความประเภทงานต้องตรงข้อใดข้อหนึ่งของสามประเภท (ไทย/อังกฤษ) — อัปเดต 2.4"
        ),
        "checks_en": (
            "The cover must have the document-type sentence, the Faculty of Graduate "
            "Studies/university name and the copyright line, as in the template. Without approval "
            "data, the document-type sentence must match one of the three document types (Thai/English)"
        ),
        "basis": "ประกาศฯ คู่มือ และ template ทางการ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.1 หน้า 3",
            "คู่มือ หน้า 8, 10, 25, 27, 45, 47, 85, 87, 101 และ 103",
            "Electronic File template-2026 ตามประเภทและภาษาของเล่ม",
        ),
    },
    "TURNITIN.SIMILARITY": {
        "title": "ผลตรวจ Turnitin (Overall Similarity) ไม่เกิน 25%",
        "title_en": "Turnitin Overall Similarity no more than 25%",
        "checks": "ต้องแนบไฟล์ Turnitin ทุกเล่ม และค่า Overall Similarity ต้องไม่เกิน 25%",
        "checks_en": (
            "A Turnitin file must be attached to every document, and its Overall Similarity must not "
            "exceed 25%"
        ),
        "basis": "เจ้าของระบบกำหนด (อัปเดต 1.4)",
        "failure_zone": "RED",
        "references": (
            "เจ้าของสั่ง 19 ต.ค. 2569: ตรวจไฟล์ Turnitin ที่แผ่น Overall Similarity กำหนดไม่เกิน 25%",
            "เจ้าของยืนยัน 27 ต.ค. 2569 (อัปเดต 1.7): ระบบอ่านค่าไม่ได้ เจ้าหน้าที่ตัดสินที่ขั้นที่ 1 — กรอกค่าเอง "
            "(ตัดสินเหมือนค่าที่อ่านได้) หรือ \"ไม่ใช่ไฟล์ผลตรวจ Turnitin\" = แดง · ไม่เลือก = ส้ม",
            "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.25): เล่มรูปแบบ 2 ที่เกินเกณฑ์ ต่อบรรทัด \"(3) ไม่ต้องใช้บทที่ 2 ในการตรวจ\" "
            "(รูปแบบจากข้อมูลอนุมัติ ไม่มีค่าใช้ที่อ่านจากเล่ม) · รูปแบบ 1 ข้อความเดิม",
        ),
    },
    "FRONT.APPROVAL": {
        "title": "หน้าลงนาม/หน้าอนุมัติ",
        "title_en": "Signature/approval pages",
        "checks": "มีหน้าลงนาม 2 หน้าต่อจากหน้าปก พร้อมชื่อเรื่อง ผู้เขียน วันที่ และเลขหน้า",
        "checks_en": "Two signature pages right after the cover, with the title, author, date and page numbers",
        "basis": "ประกาศฯ คู่มือ และข้อมูลอนุมัติ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.2 หน้า 3-4",
            "คู่มือ หน้า 11-12 และหน้าตัวอย่างของรูปแบบที่เลือก",
            "ข้อมูลอนุมัติจาก eThesis/บฑ.1 และ บฑ.2",
            "กติกาปฏิบัติงาน (เจ้าของสั่ง 21 ต.ค. 2569): หน้าลงนามที่สแกนมาเป็นภาพ ระบบอ่านไม่ได้ "
            "ให้แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม (ตั้งแต่อัปเดต 1.8.2 แยกเป็น FRONT.APPROVAL_SCANNED สีส้ม)",
        ),
    },
    "FRONT.APPROVAL_SCANNED": {
        "title": "หน้าลงนามเป็นไฟล์สแกน",
        "title_en": "Signature pages are scanned images",
        "checks": (
            "หน้าลงนามเป็นภาพสแกน (แผ่นถัดจากปกที่มีภาพแต่ไม่มีข้อความ หรือภาพเต็มหน้า) "
            "ให้แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม"
        ),
        "checks_en": (
            "The signature pages are scanned images (a sheet after the cover with an image and no "
            "text, or a full-page image); attach the original unsigned signature pages instead"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของสั่ง)",
        "failure_zone": "ORANGE",
        "references": (
            "กติกาปฏิบัติงาน (เจ้าของสั่ง 21 ต.ค. 2569 · อัปเดต 1.5.2): หน้าลงนามที่สแกนมาเป็นภาพ ระบบอ่านไม่ได้ "
            "ให้แนบหน้าลงนามแบบต้นฉบับที่ยังไม่ลงนาม — เดิมเป็นสีแดง",
            "เจ้าของสั่ง 28 ต.ค. 2569 (อัปเดต 1.8.2): \"มีหน้าลงนาม แต่เป็นไฟล์สแกน สีส้ม\" กดไม่ผ่าน = จุดที่ต้องแก้ "
            "· แผ่นภาพเต็มหน้าต่อจากปกที่มีชั้นข้อความ OCR ก็นับเป็นแผ่นสแกน",
        ),
    },
    "FRONT.COMMITTEE": {
        "title": "รายชื่อและตำแหน่งกรรมการบนหน้าลงนาม",
        "title_en": "Committee names and positions on the signature pages",
        "checks": (
            "จำนวนรายชื่ออาจารย์บนหน้าลงนามตาม บฑ.1/บฑ.2 (ระบบไม่เทียบตัวชื่อ เจ้าหน้าที่เทียบเอง) "
            "คุณวุฒิใต้ชื่อต้องมี ชื่อหลักสูตร/คณะในช่องสถาบัน และตำแหน่งมุมล่างขวาของหน้าลงนาม 2"
        ),
        "checks_en": (
            "The number of committee names on the signature pages, per Form GR.1/GR.2 (the system "
            "does not compare the names themselves; staff do); a qualification under each name; the "
            "program/faculty name in the institution box; and the position at the bottom right of "
            "signature page 2"
        ),
        "basis": "ข้อมูลอนุมัติจาก eThesis/บฑ.1 และ บฑ.2 + คู่มือรูปแบบตารางลายเซ็น",
        "references": (
            "ข้อมูลอนุมัติจาก eThesis (คณะกรรมการที่ปรึกษา/คณะกรรมการสอบ)",
            "คู่มือ หน้า 11-12 และ template ส่วนนำ (ตารางลายเซ็น 2 คอลัมน์)",
            "กติกาปฏิบัติงาน (20 ต.ค. 2569): ระบบนับจำนวนให้แต่ไม่เทียบชื่อ เจ้าหน้าที่เทียบรายชื่อ"
            "ในขั้นที่ 1 แล้วติ๊ก \"รายชื่อไม่ถูกต้อง\" / \"รายชื่อไม่ครบตามที่ได้รับอนุมัติ\" "
            "ข้อที่ติ๊กเป็นจุดที่ต้องแก้ · จำนวนขาดหรือเกินเป็นสีแดงทั้งสองทาง",
            "กติกาปฏิบัติงาน (2 ธ.ค. 2569 อัปเดต 1.21.3 เจ้าของ \"ก. แดง ตามร่าง\"): หน้าลงนาม 2 ที่เป็นหน้ากรรมการสอบ "
            "(มี \"ประธานคณะกรรมการ\"/\"ประธานกรรมการ\") แต่หัวข้อพิมพ์ \"คณะกรรมการที่ปรึกษา…\" = แดง เฉพาะเล่มไทย",
            "เจ้าของ 27 ธ.ค. 2569 (อัปเดต 2.6 \"แดง รวมใน 2.6\"): กฎเดียวกันกับเล่มอังกฤษ — หน้าลงนาม 2 ที่มีป้าย \"Chair\" "
            "แต่หัวข้อพิมพ์ \"<ประเภท> Advisory Committee(s)\" = แดง · ชื่อที่ให้แก้เป็น \"<ประเภท> Examination Committee\" "
            "เอกพจน์ตามเจ้าของ (\"ต้องไม่มี s เป็น Committee\") ต่างจาก template ที่พิมพ์ Committees",
            "เจ้าของ 29 ธ.ค. 2569 (อัปเดต 2.9): \"หน้าลงนาม 1 เขียนเป็นชุด Examination = แดง\" — ด้านกลับ หน้าลงนาม 1 ที่เป็นหน้าที่ปรึกษาจริง "
            "(อังกฤษ มีบรรทัด \"Major Advisor\" ไม่มีบรรทัด Chair · ไทย มี \"อาจารย์ที่ปรึกษาหลัก\" ไม่มีประธานคณะกรรมการ/ประธานกรรมการ) "
            "แต่หัวข้อพิมพ์ \"<ประเภท> Examination Committee(s)\" / \"คณะกรรมการสอบ…\" = แดง · หน้าที่สลับกันทั้งหน้ายังเป็นรายการม่วง · "
            "หน้าที่อ่านข้อความเชื่อไม่ได้ไม่ตัดสิน · \"ผิดชุดและมี s ด้วย แดง ชุดที่ผิด และให้ ตัวอย่างที่ถูกทั้งสองหน้า (แบบไม่มี s)\" — "
            "ข้อแดงหัวข้อผิดชุดทุกข้อ (หน้า 1 และ 2 ไทยและอังกฤษ) มีบรรทัด \"ตัวอย่างที่ถูก\" ของทั้งสองหน้าแบบไม่มี s · "
            "หน้าที่ติดแดงข้อนี้ ข้อเหลือง \"Committees\" (FRONT.COMMITTEE_HEADING_PLURAL) ไม่นับหน้านั้น อีกหน้าที่ต่างแค่ s ยังเหลืองตามปกติ",
            "เจ้าของ 29 ธ.ค. 2569 (อัปเดต 2.9): \"มันจะมีบางเคสที่ใส่ชื่อนักศึกษาในลงชื่อแรกฝั่งขวา ไม่มีชื่อนักศึกษาฝั่งซ้ายและทำให้ระบบอ่านจำนวนอาจารย์ ผิดด้วย\" — "
            "ช่องนักศึกษารู้จากป้าย (Candidate/ผู้วิจัย/Student/นักศึกษา และสะกดผิดเล็กน้อย) หรือชื่อตรงกับชื่อนักศึกษาทั้งชื่อ (ข้อมูลอนุมัติ ไม่มี = หน้าปก) · "
            "นักศึกษาช่องขวาบนสุด = คอลัมน์ขวาเลื่อนลงหนึ่งแถว แถวนักศึกษาไม่กินโควตา 5 แถว กรรมการคนแรกเป็นลำดับ 1 · "
            "ขวาบนสุดเป็นนักศึกษาและฝั่งซ้ายที่มองเห็นไม่มีนักศึกษา = แดงข้อเดียวต่อเล่ม \"ช่องลงนามของนักศึกษาอยู่ฝั่งขวา ต้องอยู่ฝั่งซ้าย\" "
            "(เจ้าของเลือก \"แดง\" ตามร่าง) · หน้าอ่านไม่ได้/สแกน = ไม่ฟันธง",
            "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.24): \"เงื่อนไขครบไม่ครบ ก็ให้ไปแจ้งในหน้าสรุปผล\" — ระบบเทียบชื่อตรงตัวตามลำดับ "
            "เมื่ออ่านชัดและเป็นอักษรเดียวกัน จำนวนเท่ากันแต่บางลำดับไม่ตรง = ส้ม (เจ้าของเลือก) · จำนวนไม่ตรง = แดงข้อเดิม",
            "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.25): \"ถ้าหายไปเลยแบบนี้ แดงไปเลย\" — ช่องลงนามแถวล่าง (คณบดีบัณฑิตวิทยาลัย มุมล่างซ้าย · "
            "ประธานหลักสูตร/คณบดีคณะ มุมล่างขวา) ที่หายทั้งช่อง = แดง เมื่อหน้าอ่านได้และไม่มีคำตำแหน่งของช่องนั้นทั้งหน้า · "
            "หายสองช่องบนหน้าเดียวกัน = ข้อเดียว · ไม่แจ้งส้มชื่อหลักสูตร/ชื่อคณะของช่องที่หายซ้ำ",
            "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.25.2): \"คุณต้องรู้สิต่อจากหน้าปกต้องเป็นหน้าลงนาม 1 เสมอ\" — หน้าลงนามยึดลำดับหน้าเสมอ "
            "หัวข้อ/บทบาทบนหน้าไม่ทำให้ข้อตรวจใดถูกข้าม · ช่องประธานหลักสูตรใช้ตำแหน่งอื่น (แดง) = ไม่แจ้งส้มชื่อหลักสูตรของช่องเดียวกันซ้ำ",
            "เจ้าของ 30 ธ.ค. 2569 (อัปเดต 2.11): คุณวุฒิใต้ชื่ออาจารย์บนหน้าลงนามที่วงเล็บไม่ครบคู่ = ส้มหน้าละข้อ รวมทุกคนบนหน้า "
            "(กรรมการ ประธานหลักสูตร คณบดี) เรียงตามตำแหน่งบนหน้า · คุณวุฒิไม่มีวงเล็บ ตัดบรรทัด วงเล็บที่ตัวดึงข้อความย้ายไปอีกคอลัมน์ "
            "และข้อความถมขาวของ template ไม่แจ้ง · รายชื่อกรรมการบนบทคัดย่ออยู่นอกข้อนี้",
        ),
    },
    "FRONT.ACKNOWLEDGEMENTS": {
        "title": "กิตติกรรมประกาศ",
        "title_en": "Acknowledgements",
        "checks": "กิตติกรรมประกาศยาวไม่เกิน 1 หน้า",
        "checks_en": "The acknowledgements must not exceed 1 page",
        "basis": "ประกาศฯ และคู่มือ",
        # อัปเดต 1.18 (เจ้าของ 1 ธ.ค. 2569): "ถ้าเกิน 1 หน้าให้สีส้มแจ้งเตือนไว้" — เดิมแดง
        "failure_zone": "ORANGE",
        "references": ("ประกาศฯ ข้อ 4.1.1.3 หน้า 4", "คู่มือ หน้า 13 และหน้าตัวอย่างของรูปแบบที่เลือก",
                       "กติกาปฏิบัติงาน (1 ธ.ค. 2569): \"ถ้าเกิน 1 หน้าให้สีส้มแจ้งเตือนไว้ ... ให้การตรวจเป็นลักษณะ"
                       "ลำดับส่วน ไม่ใช่ได้อิงจากเลขหน้าเป็นหลัก แต่ก็ต้องแจ้งเลขหน้าด้วย\""),
    },
    "FRONT.ACK_AUTHOR": {
        "title": "ชื่อผู้เขียนท้ายกิตติกรรมประกาศ",
        "title_en": "Author name at the end of the acknowledgements",
        "checks": "ท้ายกิตติกรรมประกาศต้องมีชื่อผู้เขียนตรงกับแบบฟอร์ม",
        "checks_en": "The end of the acknowledgements must carry the author's name as in the form",
        "basis": "คู่มือและ template ทางการ",
        "references": (
            "คู่มือ หน้า 13 และหน้าตัวอย่างกิตติกรรมประกาศของรูปแบบที่เลือก",
            "ข้อมูลชื่อผู้เขียนจากแบบฟอร์ม",
            "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.25.3): \"มันมีชื่อนักศึกษานะ แค่มันเป็นตัวพิมพ์ใหญ่ แต่ก็มี ดังนั้นต้องไม่ผิดสิ\" "
            "— เล่มอังกฤษเทียบชื่อแบบไม่สนตัวพิมพ์",
            "เจ้าของ 27 ธ.ค. 2569 (อัปเดต 2.5.2): \"เช็คที่ชื่อเป้นหลัก แต่ถ้ามีคำนำหน้านาม สีเหลือง\"",
            "เจ้าของ 30 ธ.ค. 2569 (อัปเดต 2.11): \"สั่งให้ระบบไม่ต้องเช็คคำนำหน้านาม ของนักศึกษาในกรณีที่มันไม่ใช่ นาย นาง นางสาว หน่อย เช็คแค่ชื่อก็พอ\" แล้วเลือก \"เหลืองทุกหน้า\" — คำนำหน้าทุกแบบบนหน้านี้ = เหลือง",
        ),
    },
    "FRONT.ABSTRACT": {
        "title": "ภาษา องค์ประกอบ และความยาวของบทคัดย่อ",
        "title_en": "Abstract language, components and length",
        "checks": (
            "บทคัดย่อครบตามภาษาของหลักสูตร แต่ละภาษาไม่เกิน 2 หน้า มีข้อมูลครบ "
            "และจำนวนหน้ารวมตรงกับเลขหน้าสุดท้ายของเล่ม"
        ),
        "checks_en": (
            "Abstracts in every language the program requires, each no more than 2 pages, with all "
            "the required details, and a total page count that matches the last page number"
        ),
        "basis": "ประกาศฯ และคู่มือ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.4 หน้า 4", "คู่มือ หน้า 14-15 และหน้าตัวอย่างของรูปแบบที่เลือก",
            "กติกาปฏิบัติงาน (ส.ค. 2569 · เจ้าของยืนยัน 21 ต.ค. 2569): จำนวนหน้ารวมที่ระบุไม่ตรงกับ"
            "เลขหน้าสุดท้าย = สีส้มเสมอ ไม่ว่าต่างกี่หน้า ให้เจ้าหน้าที่ยืนยัน",
        ),
    },
    # อัปเดต 2.2 (เจ้าของอนุมัติสเปก 18 ธ.ค. 2569 · rule ใหม่ตามหัวหน้าทีม Q3)
    "FRONT.ABSTRACT_NEW_PAGE": {
        "title": "บทคัดย่อแต่ละภาษาต้องเริ่มที่หน้าใหม่",
        "title_en": "Each abstract must start on a new page",
        "checks": (
            "บทคัดย่ออีกภาษาต้องขึ้นหน้าใหม่ ไม่เริ่มต่อใต้ท้ายบทคัดย่อแรก (KEYWORDS / จำนวนหน้า) ในหน้าเดียวกัน "
            "— ตรวจทั้งไทยก่อนอังกฤษและอังกฤษก่อนไทย"
        ),
        "checks_en": (
            "The second abstract must start on a new page, not continue below the end of the first "
            "abstract (its keywords and page count) on the same page; checked in both orders"
        ),
        "basis": "template ส่วนนำ (บทคัดย่อแต่ละภาษาเริ่มหน้าใหม่) + กติกาปฏิบัติงาน (เจ้าของ 18 ธ.ค. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (18 ธ.ค. 2569 อัปเดต 2.2): บทคัดย่ออังกฤษที่ KEYWORDS กับจำนวนหน้าล้นไปหน้าถัดไป "
                       "แล้วบทคัดย่อไทยเริ่มต่อใต้บรรทัดนั้นในหน้าเดียวกัน = แดง · ระบบอ่านส่วนที่ล้นเป็นของบทคัดย่อแรก",),
    },
    # อัปเดต 1.12 (เจ้าของ 25 พ.ย. 2569 "บอกให้เขาทำ format ที่ถูกสิ สีส้ม")
    "BODY.CHAPTER_NEW_PAGE": {
        "title": "ทุกบทต้องเริ่มที่หน้าใหม่",
        "title_en": "Every chapter must start on a new page",
        "checks": "หัวบทต้องขึ้นหน้าใหม่ ไม่พิมพ์ต่อท้ายเนื้อหาของบทก่อนในหน้าเดียวกัน — แจ้งรายบท",
        "checks_en": (
            "Each chapter heading must start a new page, not follow the previous chapter's text on "
            "the same page; reported per chapter"
        ),
        "basis": "template ส่วนเนื้อหา (หัวบทอยู่บนสุดของหน้า) + กติกาปฏิบัติงาน (เจ้าของ 26 พ.ย. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (26 พ.ย. 2569): หัวบทที่พิมพ์ต่อท้ายเนื้อหาของบทก่อนในหน้าเดียวกัน (ไม่ขึ้นหน้าใหม่) "
                       "แจ้งแดงรายบท — เจ้าของเลือก \"ก\" = แดง",),
    },
    "BODY.CHAPTER_WORD": {
        "title": "คำว่า CHAPTER ในสารบัญและหน้าแรกของบทต้องสะกดถูก",
        "title_en": "The word CHAPTER in the table of contents and on chapter pages must be spelt correctly",
        "checks": "คำว่า CHAPTER หน้าเลขบทในสารบัญและหน้าแรกของบทต้องสะกดถูก — แจ้งข้อเดียวทั้งเล่ม",
        "checks_en": (
            "The word CHAPTER before the chapter number, in the table of contents and on the first page of each "
            "chapter, must be spelt correctly; one item for the whole document"
        ),
        "basis": "template ส่วนเนื้อหา (\"CHAPTER N\") + กติกาปฏิบัติงาน (เจ้าของ 28 ธ.ค. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (28 ธ.ค. 2569 อัปเดต 2.8): เล่มจริงพิมพ์ \"CAPTURE 1\" … \"CAPTURE 6\" ทั้งสารบัญและหน้าแรกของบท "
                       "ระบบหาบทไม่เจอ ได้แดง \"ไม่พบรายการบทในสารบัญ\" → อ่านเป็นบทจริงทุกกฎ แล้วแจ้งแดงข้อเดียว "
                       "\"คำว่า CHAPTER สะกดผิด\" — เจ้าของอนุมัติถ้อยคำและสี \"แดง\"",),
    },
    "BODY.CHAPTER_HEADING_LINES": {
        "title": "หัวบทต้องแยก \"บทที่ N\" กับชื่อบทเป็น 2 บรรทัดตาม template",
        "title_en": "Chapter headings put \"บทที่ N\"/\"CHAPTER N\" and the title on 2 lines, as in the template",
        "checks": "หัวบทต้องแยก \"บทที่ N\" กับชื่อบทเป็น 2 บรรทัดตาม template — แจ้งข้อเดียวทั้งเล่ม",
        "checks_en": (
            "Chapter headings must put the chapter number and the chapter title on 2 separate lines, "
            "as in the template; one item for the whole document"
        ),
        "basis": "template ส่วนเนื้อหา (หัวบท 2 บรรทัด) + กติกาปฏิบัติงาน (เจ้าของ 26 พ.ย. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (26 พ.ย. 2569): หัวบทที่เขียน \"บทที่ N\" กับชื่อบทในบรรทัดเดียวกัน ระบบอ่านบทได้ "
                       "แต่แจ้งส้มว่าไม่ถูก format ที่ควรเป็น 2 บรรทัด — ข้อเดียวทั้งเล่ม",),
    },
    "FORM.DEGREE_PREFIX": {
        "title": "บรรทัดชื่อปริญญาของเล่มหลักสูตรไทยต้องมีคำว่า \"ปริญญา\" นำหน้าตาม template",
        "title_en": "The Thai degree line must begin with \"ปริญญา\", as in the template",
        "checks": "บรรทัดชื่อปริญญาบนหน้าปกและหน้าลงนามของเล่มหลักสูตรไทยต้องมีคำว่า \"ปริญญา\" นำหน้า",
        "checks_en": (
            "The degree line on the cover and signature pages of a Thai-program document must begin "
            "with the word \"ปริญญา\""
        ),
        "basis": "template หน้าปก/หน้าลงนาม (\"ปริญญา...\") + กติกาปฏิบัติงาน (เจ้าของ 26 พ.ย. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (26 พ.ย. 2569): \"กรณี ที่ไม่มีคำว่า ปริญญา นำหน้าชื่อปริญญา สีส้ม\" "
                       "— ชื่อปริญญาตรงข้อมูลอนุมัติแต่ไม่มีคำนำหน้า หน้าปกและหน้าลงนามของเล่มไทย",),
    },
    "FRONT.ABSTRACT_QUALIFICATION": {
        "title": "คุณวุฒิของกรรมการบนหน้าบทคัดย่อต้องเป็นวุฒิการศึกษา ไม่ใช่ตำแหน่งทางวิชาการ",
        "title_en": "Committee qualifications on the abstract must be degrees, not academic ranks",
        "checks": (
            "ช่องคุณวุฒิของกรรมการบนหน้าบทคัดย่อต้องเป็นวุฒิการศึกษา "
            "ไม่ใช่ตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) — ข้อเดียวต่อหน้า"
        ),
        "checks_en": (
            "Each committee member's qualification on the abstract page must be a degree, not an "
            "academic rank or a title such as Dr.; one item per page"
        ),
        "basis": "template ส่วนนำ (รูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ') + กติกาปฏิบัติงาน (เจ้าของ 25 พ.ย. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (25 พ.ย. 2569): ช่องคุณวุฒิเป็นตำแหน่งทางวิชาการ/คำนำหน้าล้วน (รศ. ดร., Assoc. Prof. Dr.) "
                       "= ส้ม ข้อเดียวต่อหน้า บอกรูปแบบที่ถูก ยกคุณวุฒิจากบทคัดย่ออีกภาษาเมื่อยกได้",
                       "เจ้าของ 3 ธ.ค. 2569 (อัปเดต 1.25.1): \"ใช้ถ้อยคำใหม่ของทีม\" — ช่องคุณวุฒิมี \"ดร.\" / \"Dr.\" "
                       "= \"คุณวุฒิของกรรมการเป็นตำแหน่งทางวิชาการหรือคำนำหน้าชื่อ (เช่น ดร.) ไม่ใช่วุฒิการศึกษา\" "
                       "(\"ดร.\" เป็นคำนำหน้าชื่อ ไม่ใช่ตำแหน่งทางวิชาการ) · ตำแหน่งทางวิชาการล้วนใช้ถ้อยคำเดิม",),
    },
    "FRONT.ABSTRACT_COMMA": {
        "title": "จุลภาคคั่นชื่อกับคุณวุฒิในรายชื่อกรรมการ (รอยืนยัน)",
        "title_en": "Comma between name and qualification in the committee list (to confirm)",
        "checks": (
            "รายชื่อกรรมการในบทคัดย่อ: จุลภาคระหว่างชื่อกับคุณวุฒิ และหน้าชื่อคนถัดไป (ไม่ใช้ ; "
            "คั่นชื่อ) — ให้เจ้าหน้าที่ยืนยัน"
        ),
        "checks_en": (
            "Committee list in the abstract: a comma between each name and qualification and before "
            "the next name (no ; between names); staff to confirm"
        ),
        "basis": "คู่มือ (รูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ') + กติกาปฏิบัติงาน (เจ้าของ 13 ธ.ค. 2569)",
        "failure_zone": "ORANGE",
        "references": (
            "กติกาปฏิบัติงาน (13 ธ.ค. 2569 อัปเดต 1.28): เจ้าของ \"การไม่มี , ก็ควรแจ้งเป็นส้มมากกว่าถือว่าเป็นการผิด format "
            "เล็กน้อย\" และเลือก \"ทุกกรณี\" — ชื่อกับคุณวุฒิไม่มีจุลภาค · ไม่มีจุลภาคคั่นหน้าชื่อคนถัดไป · ใช้ ; คั่นชื่อ "
            "= ส้มรอยืนยัน เล่มที่มีแต่ข้อนี้ไม่ผ่านอัตโนมัติ (แทนกติกา ส.ค. 2569 ที่ให้เป็นข้อสังเกตสีเหลือง ผ่านได้)",
            "คู่มือ หน้า 14-15 (รูปแบบ 'ชื่อ นามสกุล, คุณวุฒิ')",
        ),
    },
    "FRONT.TOC": {
        # ไม่ตรวจเลขหน้าที่สารบัญอ้างถึงแล้ว (ส.ค. 2569 ย้ายไป FRONT.TOC_PAGE_REF สีเหลือง) — ชื่อเดิม "สารบัญและเลขหน้าที่อ้างถึง"
        "title": "สารบัญ: บทและหัวข้อตรงกับเนื้อหา (ไม่ตรวจเลขหน้าที่อ้างถึง)",
        "title_en": (
            "Table of contents: chapters and headings match the body (cited page numbers are not "
            "checked)"
        ),
        "checks": "สารบัญมีส่วนสำคัญครบและเรียงตามลำดับ (ไม่ตรวจเลขหน้าที่สารบัญอ้างถึง)",
        "checks_en": (
            "The table of contents lists every main part in order (the page numbers it cites are not "
            "checked)"
        ),
        "basis": "ประกาศฯ และคู่มือ",
        "references": ("ประกาศฯ ข้อ 4.1.1.5-4.1.1.6 หน้า 4", "คู่มือ หน้า 16-17 และหน้าตัวอย่างของรูปแบบที่เลือก",
                       "กติกาปฏิบัติงาน (เจ้าของ 2 ธ.ค. 2569 อัปเดต 1.21): \"ส่วนการที่ชื่อบทไม่ตรงกันในเล่ม สำหรับกลุ่มที่ตรวจด้วยเงื่อนไข free ให้ส้มก่อน ให้เจ้าหน้าที่เช็คด้วยตาก่อน\" — ชื่อบทในสารบัญกับในเนื้อหา"
                       "ไม่ตรงกัน โหมด free = ส้มรอยืนยัน · โหมด strict และข้ออื่นของกฎนี้ (จำนวนบท บทไม่อยู่ในสารบัญ) = แดง"),
    },
    "FRONT.TOC_HEADING_SPELLING": {
        "title": "หัวข้อส่วนนำ/ส่วนท้ายในสารบัญต้องสะกดตรงหัวข้อมาตรฐาน",
        "title_en": "Front/end-matter headings in the table of contents must match the standard spelling",
        "checks": (
            "หัวข้อส่วนนำ/ส่วนท้ายในสารบัญ และหัวข้อหน้า LIST OF … ต้องสะกดตรงหัวข้อมาตรฐาน — "
            "ให้เจ้าหน้าที่ยืนยัน"
        ),
        "checks_en": (
            "Front/end-matter headings in the table of contents, and LIST OF … page headings, must "
            "match the standard spelling; staff to confirm"
        ),
        "basis": "template ส่วนนำ (สารบัญ) + กติกาปฏิบัติงาน (เจ้าของ 2 ธ.ค. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (2 ธ.ค. 2569 อัปเดต 1.21.1): \"ในความเห็นของผม ข้อ 1 ปรับเป็นสีส้มดีกว่าไหม … ความหมายมันก็เหมือนกัน\" — หัวข้อในสารบัญที่สะกดต่างจาก"
                       "หัวข้อมาตรฐาน (เช่นสารบัญ \"คำอธิบายสัญลักษณ์และคำย่อ\" หน้าหัวข้อ \"คำอธิบายสัญลักษณ์/คำย่อ\") = ส้มรอยืนยัน "
                       "ให้เจ้าหน้าที่ดูด้วยตา ถ้อยคำเดิม · เดิมเป็นแดงภายใต้ FRONT.TOC_CONTENT · หัวข้อที่ไม่มีในสารบัญยังแดง",
                       "กติกาปฏิบัติงาน (2 ธ.ค. 2569 อัปเดต 1.21.2): เจ้าของตอบ \"ส้มด้วย\" — หัวข้อ LIST OF … ในสารบัญที่สะกดผิด "
                       "(เล่มอังกฤษ \"LIST OF TABEL\" / \"LIST OF TABLES (If any)\" ข้อ 'หัวข้อสารบัญในเล่มเขียนว่า …') "
                       "ส้มรอยืนยันด้วย ถ้อยคำเดิม · เดิมแดงภายใต้ FRONT.TOC",
                       "กติกาปฏิบัติงาน (3 ธ.ค. 2569 อัปเดต 1.25): เจ้าของ \"ทำไมถึงผิด มันมีนะ ในหน้า ix\" — หน้า LIST OF … ที่หัวข้อเป็น"
                       "เอกพจน์ (\"LIST OF ABBREVIATION\") นับเป็นหน้ารายการ และแจ้งหัวข้อสะกดผิดบนหน้านั้น ส้มรอยืนยัน (เจ้าของยืนยันส้ม) "
                       "· เดิมแดง \"สารบัญระบุหัวข้อ ... แต่ไม่พบส่วนดังกล่าวในเล่ม\"",
                       "กติกาปฏิบัติงาน (28 ธ.ค. 2569 อัปเดต 2.7.1): เจ้าของพบในเล่มจริง — หัวข้อในสารบัญสะกดผิด (\"บรรณานุกรรม\" "
                       "\"REFERENCS\" \"APENDIX\") เดิมแดง \"เล่มมี… แต่ไม่ปรากฏในสารบัญ\" เพราะเทียบกับป้ายรวม/ป้ายไทย → เทียบกับชื่อจริงทั้งสองภาษา "
                       "ส้มถ้อยคำเดิม คำที่ถูกเป็นคำเดียวตามภาษาเล่ม · หัวข้อหน้ารายการสะกดผิด (\"LISTS OF TABLES\") ที่สารบัญระบุ เดิมแดง "
                       "\"สารบัญระบุหัวข้อ … แต่ไม่พบส่วนดังกล่าวในเล่ม\" → นับเป็นหน้ารายการ ส้มถ้อยคำแบบหัวข้อเอกพจน์ — เจ้าของ \"จริงๆมันมีแค่"
                       "สะกดผิด ซึ่งดุลยพินิจของเจ้าหน้าที่ขอให้เป็นสีส้ม\" · ไม่มีในสารบัญเลย / ชื่อจริงของส่วนอื่น = แดงเดิม"),
    },
    # อัปเดต 2.6 (เจ้าของอนุมัติ 27 ธ.ค. 2569 "ทำเป็น 2.6" "ใช้แบบนี้")
    "SECTION.HEADING_NEAR": {
        "title": "หัวข้อส่วนนำ/ส่วนท้ายที่สะกดใกล้เคียงชื่อตาม template",
        "title_en": "Front/end-matter headings spelled close to the template name",
        "checks": (
            "หน้ากิตติกรรมประกาศ บทคัดย่อภาษาไทย/ภาษาอังกฤษ สารบัญ รายการอ้างอิง/บรรณานุกรม และประวัติผู้วิจัย "
            "ที่หัวข้อสะกดต่างจากชื่อตาม template เล็กน้อย (เช่น ACKNOWLEDGMENTS, TABLE OF CONTENT, สารบาญ) "
            "นับเป็นส่วนนั้น และให้เจ้าหน้าที่ยืนยันการแก้หัวข้อ — หัวข้อที่ไม่ใกล้ชื่อตาม template ยังแจ้งว่าไม่พบส่วนนั้น"
        ),
        "checks_en": (
            "Acknowledgements, Thai/English abstract, table of contents, references/bibliography and biography "
            "pages whose heading is spelled slightly differently from the template name (e.g. ACKNOWLEDGMENTS, "
            "TABLE OF CONTENT, or a misspelt Thai heading) count as that section; staff to confirm the heading fix. A heading that is "
            "not close to the template name is still reported as a missing section"
        ),
        "basis": "template ส่วนนำและส่วนท้าย + กติกาปฏิบัติงาน (เจ้าของ 27 ธ.ค. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (27 ธ.ค. 2569 อัปเดต 2.6): เจ้าของอนุมัติ \"ทำเป็น 2.6\" \"ใช้แบบนี้\" — หัวข้อส่วนที่ใกล้"
                       "ชื่อตาม template (เดิมแดง \"ไม่พบ…\" พร้อมข้อพ่วงจากหน้าที่หาไม่เจอ) = ส้มรอยืนยันข้อเดียว หน้านั้นนับเป็น"
                       "ส่วนนั้นทุกกฎ · ไม่ใกล้ = แดง \"ไม่พบ…\" เดิม · คำพ้องความหมาย (คำขอบคุณ CURRICULUM VITAE INDEX) "
                       "ยังแดง \"ไม่พบ…\" · ถ้อยคำแบบหัวข้อ LIST OF … เอกพจน์ (อัปเดต 1.25)",),
    },
    "FRONT.SIGNATURE_TYPE_LINES": {
        "title": "บรรทัดประเภทเล่มและ \"entitled\"/\"เรื่อง\" เหนือชื่อเรื่องบนหน้าลงนาม",
        "title_en": "The document-type line and \"entitled\" above the title on the signature pages",
        "checks": (
            "หน้าลงนามทั้งสองหน้าต้องขึ้นด้วยสองบรรทัดเหนือชื่อเรื่องตาม template: ประเภทเล่ม (Thesis / Thematic paper / "
            "Independent study หรือ วิทยานิพนธ์ / สารนิพนธ์ / การค้นคว้าอิสระ) และ \"entitled\" / \"เรื่อง\" — "
            "บรรทัดที่เลื่อนไปอยู่ท้ายหน้าก่อนบอกไว้ในข้อเดียวกัน · บรรทัดที่สะกดผิด (\"Thematc paper\" \"entilted\") "
            "แจ้งแยกหน้าละข้อ บอกคำที่พิมพ์และคำที่ต้องแก้ (อัปเดต 2.7)"
        ),
        "checks_en": (
            "Both signature pages must start with two lines above the title, as in the template: the document type "
            "(Thesis / Thematic paper / Independent study, or the Thai name) and \"entitled\" (Thai: the word for "
            "\"entitled\"); lines that slid to the end of the previous page are noted in the same item; "
            "misspelt lines (\"Thematc paper\", \"entilted\") get one item per page naming the printed and the correct words "
            "(update 2.7)"
        ),
        "basis": "template ส่วนนำ (หน้าลงนาม) + กติกาปฏิบัติงาน (เจ้าของ 27 ธ.ค. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (27 ธ.ค. 2569 อัปเดต 2.6): เจ้าของอนุมัติ \"แดง รวมใน 2.6\" — template ทั้ง 18 ไฟล์ส่วนนำ"
                       "ขึ้นหน้าลงนามด้วยประเภทเล่ม + entitled/เรื่อง · เล่มจริงที่สองบรรทัดเลื่อนไปท้ายหน้า i เดิมผ่าน · "
                       "ไม่ฟ้อง: หน้าสแกน/OCR/ฟอนต์เพี้ยน · ประเภทผิด (FORM.DOC_TYPE) · บรรทัดรวม \"Thesis entitled\" · "
                       "บรรทัดเลขหน้า/หัวกระดาษด้านบน · บรรทัดที่สะกดผิด (ข้อนี้ไม่ฟ้องว่าขาด — แจ้งเป็นสะกดผิดตั้งแต่ 2.7)",
                       "กติกาปฏิบัติงาน (28 ธ.ค. 2569 อัปเดต 2.7): เจ้าของอนุมัติ \"แดง ทำเป็น 2.7\" — บรรทัดประเภทเล่ม/entitled/เรื่อง "
                       "ที่สะกดผิด = แดง หน้าละข้อ \"บรรทัดเหนือชื่อเรื่องเขียนว่า …\" / \"ต้องแก้เป็น …\" · คำที่ถูกตามประเภทที่อนุมัติ · "
                       "ไม่ฟ้อง: ตัวพิมพ์/ช่องว่าง/วรรณยุกต์ที่ตัวอ่านทำหาย · บรรทัดในชื่อเรื่อง (ดูตำแหน่ง + ชื่อเรื่องที่อนุมัติ/บนปก) · "
                       "ประเภทผิดแต่สะกดถูก (FORM.DOC_TYPE) · บรรทัดที่ขาด (ข้อ \"ไม่มีข้อความ…\")"),
    },
    "FRONT.COMMITTEE_HEADING_PLURAL": {
        "title": "หัวข้อคณะกรรมการบนหน้าลงนามเล่มอังกฤษใช้ \"Committee\" ไม่มี s",
        "title_en": "The committee heading on English signature pages uses \"Committee\" without the s",
        "checks": (
            "หัวข้อ \"<ประเภท> Advisory Committees\" / \"<ประเภท> Examination Committees\" บนหน้าลงนาม 1 และ 2 "
            "ต้องเป็นเอกพจน์ \"Committee\" — ข้อสังเกต เล่มยังผ่านได้ แจ้งข้อเดียวต่อเล่ม"
        ),
        "checks_en": (
            "The headings \"<type> Advisory Committees\" / \"<type> Examination Committees\" on signature pages 1 and 2 "
            "should use the singular \"Committee\"; a notice only, the book can still pass, one item per book"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของ 27 ธ.ค. 2569) — ต่างจาก template ทางการ",
        "failure_zone": "YELLOW",
        "references": ("กติกาปฏิบัติงาน (27 ธ.ค. 2569 อัปเดต 2.6): เจ้าของ \"ต้องไม่มี s เป็น Committee\" และ \"แจ้งเป็นสีเหลือง\" — "
                       "template อังกฤษทางการทั้ง 12 ไฟล์พิมพ์ \"Committees\" (พหูพจน์) แต่เจ้าของเลือกเอกพจน์ อย่าแก้กลับ · "
                       "หน้าลงนาม 2 ที่กฎหัวข้อหน้ากรรมการสอบ (FRONT.COMMITTEE) แจ้งแล้วไม่นับซ้ำ · หัวข้อบนหน้าบทคัดย่อ"
                       "มีกฎของตัวเอง ไม่อยู่ในข้อนี้",),
    },
    "FRONT.TOC_CHAPTER_LINES": {
        "title": "สารบัญต้องพิมพ์ \"บทที่ N\" ชื่อบท และเลขหน้าในบรรทัดเดียวกันตาม template",
        "title_en": "The table of contents puts the chapter number, title and page on one line",
        "checks": (
            "สารบัญต้องพิมพ์ \"บทที่ N\" ชื่อบท และเลขหน้าในบรรทัดเดียวกันตาม template — "
            "ข้อเดียวต่อสารบัญ"
        ),
        "checks_en": (
            "The table of contents must put the chapter number, chapter title and page number on one "
            "line, as in the template; one item per table of contents"
        ),
        "basis": "template ส่วนนำ (สารบัญ) + กติกาปฏิบัติงาน (เจ้าของ 2 ธ.ค. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (2 ธ.ค. 2569 อัปเดต 1.21): \"การที่ชื่อบทในหน้าสารบัญแบ่งออกเป็น 2 บรรทัดตามกรณีนี้ ให้แจ้งสีส้มไว้ก่อน\" — สารบัญที่เขียน \"บทที่ N\" "
                       "บรรทัดหนึ่ง แล้วชื่อบทกับเลขหน้าบรรทัดถัดไป ระบบอ่านได้ (1.20.4) แต่แจ้งส้มข้อเดียวต่อสารบัญ",),
    },
    "FRONT.HEADING_NEW_PAGE": {
        "title": "หัวข้อสารบัญ สารบัญตาราง และสารบัญรูปภาพต้องขึ้นหน้าใหม่ อยู่บนหน้าเดียวกับรายการ",
        "title_en": "Contents/list headings start a new page with their entries",
        "checks": (
            "หัวข้อสารบัญ สารบัญตาราง และสารบัญรูปภาพต้องขึ้นหน้าใหม่ อยู่หน้าเดียวกับรายการ "
            "ไม่ค้างเป็นบรรทัดสุดท้ายของหน้าก่อน"
        ),
        "checks_en": (
            "The table of contents, list of tables and list of figures headings must start a new "
            "page together with their entries, not sit as the last line of the previous page"
        ),
        "basis": "template ส่วนนำ (สารบัญ) + กติกาปฏิบัติงาน (เจ้าของ 4 ธ.ค. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (4 ธ.ค. 2569 อัปเดต 1.26): เจ้าของเลือก \"Orange\" — หัวข้อ \"สารบัญ\" พิมพ์เป็นบรรทัดสุดท้าย"
                       "ของหน้าบทคัดย่อ แต่รายการเริ่มหน้าถัดไป (สารบัญตาราง/สารบัญรูปภาพก็เช่นกัน) = ส้มรอยืนยันข้อละหัวข้อ "
                       "ระบบอ่านหน้าถัดไปเป็นหน้าของหัวข้อนั้นแล้วตรวจต่อตามปกติ · เดิมหน้ารายการถูกนับเป็นหน้าต่อของบทคัดย่อ "
                       "แล้วได้แดงผิด \"บทคัดย่อกินพื้นที่ 3 หน้า\" \"ไม่พบหน้าสารบัญ\" \"ภาคผนวกไม่ปรากฏในสารบัญ\"",),
    },
    "FRONT.TOC_PAGE_RANGE": {
        "title": "เลขหน้าในสารบัญต้องเป็นหน้าแรกของหัวข้อ ไม่ใช่ช่วงหน้า",
        "title_en": "Table-of-contents page numbers must be the first page, not a range",
        "checks": "หัวข้อในสารบัญ สารบัญตาราง และสารบัญรูปภาพต้องระบุเลขหน้าแรกของหัวข้อ ไม่ใช่ช่วงหน้า",
        "checks_en": (
            "Entries in the table of contents, list of tables and list of figures must give the "
            "first page of the entry, not a page range"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของยืนยัน 27 ต.ค. 2569 อัปเดต 1.7)",
        "failure_zone": "ORANGE",
        "references": (
            "กติกาปฏิบัติงาน (27 ต.ค. 2569): หัวข้อในสารบัญ สารบัญตาราง และสารบัญรูปภาพที่ระบุเลขหน้าเป็นช่วง "
            "(12-15, ก-ข, xi-xii) = ส้มข้อเดียว เจ้าหน้าที่กดไม่ผ่าน = ให้ระบุเฉพาะเลขหน้าแรกของหัวข้อนั้น ๆ",
        ),
    },
    "FRONT.TOC_PAGE_REF": {
        "title": "เลขหน้าที่สารบัญอ้างถึง (ข้อสังเกต ไม่ใช่จุดตัดสิน)",
        "title_en": "Page numbers cited in the table of contents (note only)",
        "checks": "เลขหน้าที่สารบัญอ้างถึง — เลิกตรวจแล้ว บันทึกเป็นข้อสังเกตเท่านั้น",
        "checks_en": (
            "Page numbers cited in the table of contents are no longer checked; recorded as a note "
            "only"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "YELLOW",
        "references": (
            "กติกาปฏิบัติงาน (ส.ค. 2569): เลิกตรวจเทียบเลขหน้าในสารบัญกับหน้าจริง "
            "และเลิกตรวจการเรียงเลขหน้าของรายการในสารบัญ ถ้าพบให้บันทึกเป็น"
            "ข้อสังเกตสีเหลือง เล่มที่มีแต่ข้อนี้ผ่านได้",
            "กติกาปฏิบัติงาน (28 ธ.ค. 2569 อัปเดต 2.7.1): เจ้าของพบในเล่มจริง — หัวข้อภาคผนวกชื่อยาวที่เลขหน้าอยู่บรรทัดต่อ "
            "ได้เหลือง \"หัวข้อ ภาคผนวก ไม่มีเลขหน้า\" → อ่านเลขหน้าจากบรรทัดต่อแบบชื่อบทยาว (1.21) ไม่เกิน 2 บรรทัด "
            "ไม่ยืมเลขของรายการถัดไป · ไม่มีเลขบนบรรทัดใดเลย = เหลืองเดิม",
        ),
    },
    "FRONT.ORDER": {
        "title": "ความครบถ้วนและลำดับของส่วนนำ",
        "title_en": "Front-matter completeness and order",
        "checks": "ส่วนนำครบและเรียง กิตติกรรมประกาศ → บทคัดย่อ → สารบัญ → สารบัญตาราง/รูปภาพ (LIST OF …)",
        "checks_en": (
            "The front matter is complete and in order: acknowledgements → abstract → table of "
            "contents → lists of tables/figures (LIST OF …)"
        ),
        "basis": "ประกาศฯ คู่มือ และ template ทางการ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1 หน้า 3-4 และข้อ 4.2.1 หน้า 6",
            "คู่มือ หน้า 7, 24, 44, 61, 83 และ 99",
        ),
    },
    "FRONT.TOC_CONTENT": {
        # ชื่อเดิม "หัวข้อสำคัญและเลขหน้าในสารบัญ" — เลขหน้าที่อ้างถึงแจ้งเป็น FRONT.TOC_PAGE_REF (เหลือง) ตั้งแต่ ส.ค. 2569
        "title": "หัวข้อสำคัญในสารบัญ (ไม่ตรวจเลขหน้าที่อ้างถึง)",
        "title_en": "Main headings in the table of contents (cited page numbers are not checked)",
        "checks": "หัวข้อสำคัญทุกส่วนต้องอยู่ในสารบัญ (ไม่ตรวจเลขหน้าที่สารบัญอ้างถึง)",
        "checks_en": (
            "Every main heading must appear in the table of contents (the page numbers it cites are "
            "not checked)"
        ),
        "basis": "ประกาศฯ คู่มือ และ template ทางการ",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5-4.1.1.6 หน้า 4",
            "คู่มือ หน้า 16-17, 33-34 และหน้าตัวอย่างของรูปแบบที่เลือก",
        ),
    },
    "BODY.OPTION1": {
        "title": "โครงสร้างแบบดั้งเดิม",
        "title_en": "Traditional format structure",
        "checks": "วิทยานิพนธ์รูปแบบดั้งเดิมต้องมีบทครบตามประกาศฯ",
        "checks_en": "A traditional-format thesis must have every chapter the regulation requires",
        "basis": "ประกาศฯ (ใช้เป็นหลักเมื่อข้อความในคู่มือขัดกัน)",
        "references": ("ประกาศฯ ข้อ 4.1.2 หน้า 4-5", "คู่มือ หน้า 7, 16, 18 และ 83-93"),
    },
    "FRONT.KEYWORD_COUNT": {
        "title": "จำนวน keyword ท้ายบทคัดย่อ",
        "title_en": "Number of keywords at the end of the abstract",
        "checks": "จำนวนคำสำคัญ (keywords) ท้ายบทคัดย่อไม่ควรเกิน 5 คำ (ข้อสังเกต)",
        "checks_en": "The keywords at the end of the abstract should be no more than 5 (note)",
        "basis": "ประกาศฯ และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.7 หน้า 5",
            "กติกาปฏิบัติงาน (ก.ย. 2569): เกิน 5 คำได้ ให้เป็นข้อสังเกตสีเหลือง",
        ),
        # แยกจาก FRONT.ABSTRACT เพราะกฎนั้นคุมอีกหลายเรื่องที่ยังเป็นสีแดง
        "failure_zone": "YELLOW",
    },
    "FORM.FONT_UNREADABLE": {
        "title": "รหัส/ชื่อนักศึกษาที่ระบบอ่านไม่ออกเพราะฟอนต์ในไฟล์",
        "title_en": "Student ID/name the system cannot read because of the file's font",
        "checks": (
            "ฟอนต์ที่ฝังในไฟล์ทำให้ระบบอ่านรหัสหรือชื่อนักศึกษาเพี้ยน — "
            "ให้เจ้าหน้าที่เปิดหน้าจริงดูแล้วยืนยัน"
        ),
        "checks_en": (
            "The font embedded in the file makes the student ID or name read wrongly; staff open the "
            "real page and confirm"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "กติกาปฏิบัติงาน (ก.ย. 2569): ฟอนต์ที่ฝังในไฟล์ทำให้ตัวเลขหรือชื่อเพี้ยน "
            "เป็นสีส้ม ให้เจ้าหน้าที่เปิดหน้าจริงดูแล้วกดยืนยัน",
        ),
        "failure_zone": "ORANGE",
    },
    "BODY.CHAPTER_NUMBER": {
        "title": "เลขบทในหัวบทต้องเป็นเลขอารบิก",
        "title_en": "Chapter numbers in chapter headings must be Arabic numerals",
        "checks": (
            "เลขบทในหัวบทและในสารบัญต้องเป็นเลขอารบิก ทั้งเล่มไทยและเล่มอังกฤษ (ไม่ใช่เลขไทยหรือเลขโรมัน) "
            "— แจ้งข้อเดียวทั้งเล่ม บอกทุกบทที่ผิดทั้งในสารบัญและในเนื้อหา"
        ),
        "checks_en": (
            "Chapter numbers in chapter headings and in the table of contents must be Arabic numerals in "
            "both Thai and English documents (not Thai digits or Roman numerals); one item for the whole "
            "document naming every wrong chapter in the table of contents and in the body"
        ),
        "basis": "template และกติกาปฏิบัติงานของเจ้าหน้าที่",
        "references": (
            "คู่มือ หน้า 7, 16, 18 และ 83-93",
            "กติกาปฏิบัติงาน (ก.ย. 2569): เลขอารบิกทั้งเล่มไทยและเล่มอังกฤษ "
            "เล่มไทยใช้เลขอารบิก ไม่ใช่เลขไทย",
            "กติกาปฏิบัติงาน (18 ธ.ค. 2569 อัปเดต 2.2): รวมเป็นข้อเดียวทั้งเล่ม (เดิมแจ้งรายบท) และตรวจเลขบทในสารบัญด้วย",
        ),
    },
    "BODY.OPTION2": {
        "title": "โครงสร้างแบบจากผลงานตีพิมพ์",
        "title_en": "Publication-based format structure",
        "checks": "รูปแบบจากผลงานตีพิมพ์ต้องมี Summary, Publication และ Additional Context เมื่อจำเป็น",
        "checks_en": (
            "The publication-based format must have the Summary, the Publications and, when needed, "
            "the Additional Context"
        ),
        "basis": "ประกาศฯ (ใช้เป็นหลักเมื่อข้อความในคู่มือขัดกัน)",
        "references": ("ประกาศฯ ข้อ 4.2.2 หน้า 6-7", "คู่มือ หน้า 24, 33-37 และ 99-111",
                       "กติกาปฏิบัติงาน (เจ้าของ 3 ธ.ค. 2569 อัปเดต 1.25): \"PUBLICATIONS หรือ PUBLICATION เอาเป็นสีส้มละกัน\" — "
                       "ชื่อบทที่ 2 พิมพ์ \"PUBLICATIONS\" = ส้มรอยืนยัน ถ้อยคำเดิม · ชื่อบทอื่นที่ไม่ตรงประกาศยังแดง"),
    },
    "END.STRUCTURE": {
        "title": "รายการอ้างอิง ภาคผนวก และประวัติผู้วิจัย",
        "title_en": "References, appendices and biography",
        "checks": (
            "ส่วนท้ายเล่มเรียง รายการอ้างอิง/บรรณานุกรม → ภาคผนวก (ถ้ามี) → "
            "ประวัติผู้วิจัยเป็นส่วนสุดท้าย และหัวข้อหน้าประวัติเป็น ประวัติผู้วิจัย (เล่มไทย) / "
            "BIOGRAPHY (เล่มอังกฤษ)"
        ),
        "checks_en": (
            "The end matter runs references/bibliography → appendices (if any) → biography last, and "
            "the biography heading is ประวัติผู้วิจัย (Thai document) / BIOGRAPHY (English document)"
        ),
        "basis": "ประกาศฯ และคู่มือ",
        "references": ("ประกาศฯ ข้อ 4.1.3 หน้า 6 และข้อ 4.2.3 หน้า 7", "คู่มือ หน้า 19-21, 38-40, 94-96 และ 112-114",
                       "กติกาปฏิบัติงาน (18 ธ.ค. 2569 อัปเดต 2.2): ลำดับส่วนท้ายดูทั้งในสารบัญและในเนื้อหา "
                       "— ผิดทั้งสองที่ = แดง ผิดที่เดียว = ส้มรอยืนยัน บอกว่าผิดที่ไหน",
                       "เจ้าของ 31 ธ.ค. 2569 (อัปเดต 2.11.1): \"สารบัญระบุหน้า 107 ซึ่งเป็นหน้าเริ่มของภาคผนวกอีกชุดหนึ่ง "
                       "(ภาคผนวกชุดแรกอยู่หน้า 91) … ระบบอ่านผิดนะ\" — ประโยคในย่อหน้าที่ขึ้นต้นด้วย \"Appendix C …\" / "
                       "\"ภาคผนวก ก …\" ไม่ใช่หัวข้อภาคผนวก · ไม่แน่ใจ = นับเป็นหัวข้อเหมือนเดิม"),
    },
    "FORMAT.BOLD": {
        "title": "หัวข้อหลักในสารบัญต้องเป็นตัวหนา",
        "title_en": "Main table-of-contents headings must be bold",
        "checks": "หัวข้อหลักในสารบัญต้องเป็นตัวหนา — ไฟล์ที่ไม่มีฟอนต์ตัวหนาเลย ระบบไม่ฟันธง ให้ตรวจด้วยตา",
        "checks_en": (
            "The main headings in the table of contents must be bold; if the file has no bold font "
            "at all, the system does not decide and staff check by eye"
        ),
        "basis": "คู่มือและตัวอย่างทางการ",
        "failure_zone": "ORANGE",
        "references": ("คู่มือ หน้า 6, 16, 23, 82 และ 98", "Electronic File template-2026 ตามประเภท/ภาษา/รูปแบบ"),
    },
    "FORMAT.FRONT_BOLD": {
        "title": "ตัวหนาในส่วนนำ (หน้าปก หน้าลงนาม กิตติกรรมประกาศ บทคัดย่อ สารบัญ) ตาม template",
        "title_en": "Bold text in the front matter, as in the template",
        "checks": (
            "ตัวหนาในส่วนนำ (หน้าปก หน้าลงนาม หัวข้อกิตติกรรมประกาศ/สารบัญ บทคัดย่อ) ตาม template — "
            "แจ้งหน้าละข้อ พร้อมข้อย่อยว่าส่วนใดต้องเปลี่ยนเป็นตัวหนาหรือตัวธรรมดา"
        ),
        "checks_en": (
            "Bold text in the front matter (cover, signature pages, acknowledgements/contents "
            "headings, abstract) as in the template; one item per page, with sub-items saying what "
            "to change to bold or regular"
        ),
        "basis": "Electronic File template-2026 + เจ้าของยืนยัน",
        "failure_zone": "ORANGE",
        "references": ("Electronic File template-2026 ส่วนนำทั้ง 18 ไฟล์ (ไทย/อังกฤษ/นานาชาติ × 3 ประเภท × 2 รูปแบบ): "
                       "หน้าปกหนาทั้งหน้า · หน้าลงนาม ชื่อเรื่อง หัวข้อคณะกรรมการ ป้ายบทบาทหนา ประเภทเล่ม "
                       "\"entitled/เรื่อง\" ประโยครับรองและวันที่ไม่หนา · หัวข้อกิตติกรรมประกาศ/สารบัญหนา · บทคัดย่อไม่มีตัวหนา",
                       "เจ้าของ 2 ธ.ค. 2569: \"เอาข้อ ก แต่เขียนแจ้งให้กระชับและมองเป็นหน้าๆ\" — ส้ม หน้าละข้อ (อัปเดต 1.22)",
                       "เจ้าของ 29 ธ.ค. 2569 (อัปเดต 2.9): '\"Major advisor\" และ \"Chair\" ที่อยู่ใต้ degree อาจารย์ ตรงนี้ต้องไม่มีเลย "
                       "แต่ \"Major advisor\" และ \"Chair\" ที่อยู่ตาม template อันนี้ต้องหนา' — ข้อตัวหนาดูเฉพาะป้ายเหนือเส้นประแรก "
                       "(ใต้หัวข้อคณะกรรมการ) · ป้ายใต้คุณวุฒิเป็นของเช็กลิสต์โครงสร้างหน้าลงนามข้อ (4) ไม่ใช่ข้อตัวหนา"),
    },
    "FORMAT.ABSTRACT_BOLD": {
        # ไม่ใช้ตั้งแต่ 1.22 — ย้ายเข้า FORMAT.FRONT_BOLD (คงไว้ให้ผลตรวจเก่าที่บันทึกไว้ยังอ้างอิงได้)
        "title": "พบข้อความตัวหนาในบทคัดย่อ",
        "title_en": "Bold text found in the abstract (retired)",
        "checks": "พบข้อความตัวหนาในบทคัดย่อ — เลิกใช้แล้ว รวมเข้ากับกฎตัวหนาในส่วนนำ (FORMAT.FRONT_BOLD)",
        "checks_en": (
            "Bold text found in the abstract; retired and merged into the front-matter bold rule "
            "(FORMAT.FRONT_BOLD)"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "YELLOW",
        "references": ("กติกาปฏิบัติงาน (ส.ค. 2569): หน้าบทคัดย่อไม่ควรมีตัวหนา "
                       "แต่พอรับได้ จึงเป็นข้อสังเกตสีเหลือง ผ่านได้",),
    },
    "FORMAT.ABSTRACT_LAYOUT": {
        "title": "การจัดวางชื่อเรื่องบนหน้าบทคัดย่อ",
        "title_en": "Title layout on the abstract page",
        "checks": "ชื่อเรื่องบนหน้าบทคัดย่อต้องจัดชิดซ้าย",
        "checks_en": "The title on the abstract page must be left-aligned",
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่ + รูปแบบที่พบในเล่มจริง",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (ส.ค. 2569): ชื่อเรื่องต้องชิดซ้าย "
                       "ไม่ใช่กึ่งกลางหรือชิดขวา",
                       "เล่มจริง 10 เล่ม: 8 เล่มพิมพ์ชิดซ้าย"),
    },
    "PAGE.BLANK": {
        "title": "หน้าว่างและความต่อเนื่องของเลขหน้า",
        "title_en": "Blank pages with continuous numbering",
        "checks": "พบหน้าว่างแต่เลขหน้ายังเรียงต่อเนื่องถูกต้อง (ข้อสังเกต)",
        "checks_en": "A blank page was found but the page numbers still run correctly (note)",
        "basis": "คู่มือและกติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "YELLOW",
        "references": ("คู่มือ หน้า 6, 23, 42, 59, 82 และ 98", "กติกาปฏิบัติงาน: หน้าว่างที่เลขหน้าเรียงถูกต้องผ่านได้"),
    },
    "PAGE.EMPTY": {
        "title": "หน้าว่างจริง (ไม่มีข้อความ รูป หรือเลขหน้า)",
        "title_en": "Truly empty pages (no text, image or page number)",
        "checks": "หน้าว่างจริง (ไม่มีข้อความ รูป หรือเลขหน้า) ในทุกส่วนของเล่ม แจ้งข้อเดียวทั้งเล่ม",
        "checks_en": (
            "Truly empty pages (no text, image or page number) anywhere in the document; one item "
            "for the whole document"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของยืนยัน 27 ต.ค. 2569 อัปเดต 1.7)",
        "failure_zone": "ORANGE",
        "references": (
            "กติกาปฏิบัติงาน (27 ต.ค. 2569): หน้าว่างจริงทุกส่วนของเล่ม = ส้มข้อเดียวทั้งเล่ม บอกแผ่นที่ของไฟล์ PDF "
            "เจ้าหน้าที่กดไม่ผ่าน = ลบหน้าว่างที่แผ่นนั้นออก · ต่างจาก PAGE.BLANK (หน้าภาพ/สแกน หรือมีแค่เลขหน้า)",
        ),
    },
    # อัปเดต 1.11 (เจ้าของ 25 พ.ย. 2569 "ก ข แดง ง ส้ม"): เส้นประลงนามล้น = แดง · หน้าสารบัญตาราง/รูปภาพมีแต่หัวคอลัมน์ = แดง
    # ข้อความท้ายกระดาษซ้ำ = ส้ม
    # อัปเดต 1.11.1 (เจ้าของ 25 พ.ย. 2569 "เส้นประที่น่าจะลืมลบ") — แดง เหมือนข้อบทคัดย่อ (เจ้าของยืนยันสี "แดง")
    "FRONT.APPROVAL_TITLE_DOTS": {
        "title": "ใต้ชื่อเรื่องบนหน้าลงนามต้องไม่มีเส้นประหรือจุดไข่ปลา",
        "title_en": "No dotted lines under the title on the signature pages",
        "checks": "ใต้ชื่อเรื่องบนหน้าลงนามต้องไม่มีเส้นประหรือจุดไข่ปลาที่เหลือจาก template",
        "checks_en": (
            "There must be no dotted lines left over from the template under the title on the "
            "signature pages"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของ 25 พ.ย. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (25 พ.ย. 2569): เส้นประ/จุดไข่ปลาใต้ชื่อเรื่องบนหน้าลงนาม (ก่อนบรรทัดวันที่สอบ/หัวข้อ "
                       "คณะกรรมการ ไม่ใช่ช่องลงนาม) = เศษ template ที่ต้องลบ แบบเดียวกับหน้าบทคัดย่อ",),
    },
    "PAGE.SIGNATURE_DOTS": {
        "title": "เส้นประสำหรับลงนามต้องอยู่ในบรรทัดเดียว",
        "title_en": "Signature dotted lines must fit on one line",
        "checks": "เส้นประสำหรับลงนามต้องอยู่ในบรรทัดเดียว ไม่ล้นบรรทัด — ข้อเดียวต่อหน้าลงนาม",
        "checks_en": (
            "Each signature dotted line must fit on one line without spilling over; one item per "
            "signature page"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของ 25 พ.ย. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (25 พ.ย. 2569): เส้นประบนหน้าลงนามล้นเกินหนึ่งบรรทัด = แดง ข้อเดียวต่อหน้าลงนาม "
                       "บอกจำนวนช่องที่ล้น",),
    },
    "FRONT.SIGNATURE_BLANK_LINE": {
        "title": "หน้าลงนามต้องไม่มีเส้นลงนามที่ไม่มีชื่อ",
        "title_en": "No signature lines without a name",
        "checks": (
            "หน้าลงนามต้องไม่มีเส้นลงนามที่ใต้เส้นไม่มีชื่อ จำนวนเส้นเท่ากับผู้ลงนามที่ได้รับอนุมัติ "
            "— ข้อเดียวต่อหน้า บอกคอลัมน์และแถว (ช่องสถาบันและเส้นประใต้ชื่อเรื่องไม่นับ)"
        ),
        "checks_en": (
            "The signature pages must have no signature line without a name under it; the number of "
            "lines equals the approved signers. One item per page, naming the column and row "
            "(institution boxes and the dotted line under the title are not counted)"
        ),
        "basis": "template หน้าลงนาม + กติกาปฏิบัติงาน (เจ้าของ 11 ธ.ค. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (11 ธ.ค. 2569 อัปเดต 1.27): เจ้าของเลือก \"Red\" — เส้นประลงนามที่ใต้เส้นไม่มีชื่อ "
                       "\"ต้องไม่มีเส้นประในตำแหน่งนั้น ๆ\" จำนวนเส้นต้องเท่าผู้ลงนามที่ได้รับอนุมัติ · ข้อเดียวต่อหน้าลงนาม "
                       "บอกคอลัมน์และแถว · ช่องสถาบัน (คณบดี/ประธานหลักสูตร) และเส้นประใต้ชื่อเรื่องไม่นับ",),
    },
    "FRONT.SIGNATURE_NO_DOTS": {
        "title": "ทุกช่องบนหน้าลงนามต้องมีเส้นประเหนือชื่อ ไม่ลงลายมือชื่อ",
        "title_en": "Every signature box needs a dotted line above the name, with no handwritten signature",
        "checks": (
            "ทุกช่องบนหน้าลงนาม (นักศึกษา อาจารย์ที่ปรึกษา กรรมการสอบ คณบดี ประธานหลักสูตร/ผู้อำนวยการ) ต้องมีเส้นประเหนือชื่อ "
            "ตาม template — ข้อเดียวต่อหน้า ระบุทุกช่องที่ขาด · มีรูปภาพวางแทนเส้นประ = พบลายมือชื่อแทน"
        ),
        "checks_en": (
            "Every box on the signature pages (candidate, advisors, examination committee, dean, program director/"
            "director) must have a dotted line above the name as in the template. One item per page, naming every "
            "box without one; a picture placed where the dotted line should be is reported as a handwritten signature"
        ),
        "basis": "template หน้าลงนาม + กติกาปฏิบัติงาน (เจ้าของอนุมัติสเปก 2.3)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (อัปเดต 2.3): เจ้าของอนุมัติ \"แดง\" — ช่องลงนามที่ไม่มีเส้นประเหนือชื่อ หรือมีรูปลายมือชื่อ"
                       "แทน · ข้อเดียวต่อหน้าลงนาม รวมทุกช่องที่ขาด · หน้าลงนามที่เป็นภาพสแกนทั้งหน้ามีข้อของตัวเอง ไม่แจ้งซ้ำ",),
    },
    "FRONT.LIST_HEADER_ONLY": {
        "title": "หน้าสารบัญตาราง/รูปภาพที่มีแต่หัวคอลัมน์ ไม่มีรายการ",
        "title_en": "List-of-tables/figures pages with only column headers",
        "checks": "หน้าต่อของสารบัญตาราง/สารบัญรูปภาพที่มีเพียงหัวคอลัมน์และเลขหน้า ไม่มีรายการ ต้องลบออก",
        "checks_en": (
            "A continuation page of the list of tables/figures that has only the column headers and "
            "a page number, with no entries, must be removed"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของ 25 พ.ย. 2569)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (25 พ.ย. 2569): หน้าต่อของสารบัญตาราง/รูปภาพที่มีเพียงหัวคอลัมน์และเลขหน้า "
                       "= แดง วิธีแก้ ลบหน้านี้ออก",),
    },
    "PAGE.NUMBER_POSITION": {
        "title": "เลขหน้าต้องอยู่มุมขวาบน",
        "title_en": "The page number must be in the top-right corner",
        "checks": (
            "ทุกหน้าที่พิมพ์เลขหน้า (ส่วนนำ เนื้อหา ส่วนท้าย ยกเว้นหน้าปก) เลขหน้าต้องอยู่หัวกระดาษชิดขวา — อยู่ด้านล่าง "
            "หรืออยู่ด้านบนแต่ไม่ชิดขวา (กึ่งกลาง/ซ้าย) = ผิด ข้อเดียวทั้งเล่ม แยกสองตำแหน่ง ระบุหน้าเป็นช่วง · "
            "ไม่ตัดสินหน้าตารางแนวนอน (เลขหน้าแนวตั้งที่ขอบขวา) และหน้าที่ไม่มีเลขหน้า (ข้อเลขหน้าเดิมดูแล)"
        ),
        "checks_en": (
            "On every page that carries a page number (front matter, body and end matter, except the cover) the "
            "number must be in the header, aligned right. A number at the bottom, or at the top but not aligned "
            "right (centered/left), is wrong: one item for the whole document, the two positions listed apart, "
            "with the pages as ranges. Landscape table pages (a vertical number at the right edge) and pages "
            "without a page number (covered by the page-numbering rule) are not judged"
        ),
        "basis": "template ทางการ + กติกาปฏิบัติงาน (เจ้าของอนุมัติสเปก 2.4)",
        "failure_zone": "RED",
        "references": ("กติกาปฏิบัติงาน (อัปเดต 2.4): เจ้าของอนุมัติ \"แดง\" — เลขหน้าต้องอยู่มุมขวาบน · ข้อเดียวทั้งเล่ม "
                       "แยก \"ด้านล่าง\" กับ \"ด้านบนแต่ไม่ชิดขวา\" · ชิดขวา = ขอบขวาของเลขเลย 75% ของความกว้างหน้า",),
    },
    "PAGE.FOOTER_TEXT": {
        "title": "ท้ายกระดาษต้องไม่มีข้อความ",
        "title_en": "The footer must carry no text",
        "checks": (
            "ท้ายกระดาษต้องไม่มีข้อความ — ข้อความเดียวกันซ้ำในท้ายกระดาษตั้งแต่ 3 หน้าขึ้นไป "
            "แจ้งข้อเดียวทั้งเล่ม"
        ),
        "checks_en": (
            "The footer must carry no text; the same text repeated in the footer on 3 or more pages "
            "is one item for the whole document"
        ),
        "basis": "กติกาปฏิบัติงาน (เจ้าของ 25 พ.ย. 2569)",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน (25 พ.ย. 2569): ข้อความเดียวกันซ้ำในท้ายกระดาษตั้งแต่ 3 หน้า เช่นป้ายระดับความลับ "
                       "\"## RESTRICTED ##\" ที่ Office ใส่ให้เอง = ส้ม ข้อเดียวทั้งเล่ม",),
    },
    "PAGE.HEADER": {
        "title": "หัวกระดาษมีเพียงเลขหน้า (ส่วนนำ ก/i · ส่วนเนื้อหาและส่วนท้าย เลขอารบิก)",
        "title_en": "The header carries only the page number",
        "checks": (
            "หัวกระดาษมีได้เพียงเลขหน้า (ไม่มีชื่อบทหรือข้อความอื่น) — ส่วนนำตามภาษาของเล่ม (ก ข ค / "
            "i ii iii) · ส่วนเนื้อหาและส่วนท้ายเลขอารบิกเท่านั้น · ชื่อภาคผนวกที่หน้านั้นอยู่ในแถบหัวกระดาษไม่นับเป็นข้อความอื่น "
            "(ชื่อบทยังนับ)"
        ),
        "checks_en": (
            "The header may carry only the page number (no chapter title or other text): front "
            "matter in the document's style (ก ข ค / i ii iii); body and end matter in Arabic "
            "numerals only. The heading of the appendix the page belongs to does not count as other text "
            "in the header (chapter titles still do)"
        ),
        "basis": "ประกาศฯ และคู่มือ",
        "failure_zone": "ORANGE",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.5 หน้า 4 (การวางเลขหน้า)",
            "คู่มือ หน้า 6, 16-21 (หัวกระดาษมีเฉพาะเลขหน้า ไม่มี running head)",
            "เจ้าของตัดสิน (อัปเดต 2.2 ข้อ 5 ผ่านหัวหน้าทีม): ชื่อภาคผนวกที่หน้านั้นอยู่ในแถบหัวกระดาษ \"ไม่ผิด ไม่ต้องแจ้ง\" (เฉพาะภาคผนวก)",
        ),
    },
    "UNCERTAIN.REVIEW": {
        "title": "ผลที่ระบบยืนยันไม่ได้ ต้องให้เจ้าหน้าที่ตรวจสอบ",
        "title_en": "Results the system cannot confirm; staff to check",
        "checks": "ระบบยืนยันข้อเท็จจริงไม่ได้ ให้เจ้าหน้าที่ตรวจสอบ",
        "checks_en": "The system cannot confirm the fact; staff to check",
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "ORANGE",
        "references": ("กติกาปฏิบัติงาน: ข้อมูลไม่แน่ชัดให้แจ้งเจ้าหน้าที่ตรวจสอบ",),
    },
    "FORM.REQUIRED": {
        "title": "ข้อมูลอ้างอิงในแบบฟอร์มต้องครบ",
        "title_en": "The form must have all the reference data",
        "checks": "แบบฟอร์มต้องมีข้อมูลอ้างอิงครบก่อนตรวจ",
        "checks_en": "The form must have all the reference data before checking",
        "basis": "กติกาปฏิบัติงานของระบบ",
        "references": ("ข้อมูลอนุมัติจาก eThesis/บฑ.1", "กติกาตรวจอย่างเข้มของเจ้าหน้าที่"),
    },
    "FORM.DEGREE_SPACING": {
        "title": "ชื่อปริญญาต่างจากข้อมูลอนุมัติเฉพาะวรรคตอน/ช่องว่าง (ข้อสังเกต)",
        "title_en": "Degree name differs from the approved data only in punctuation/spacing (note)",
        "checks": "ชื่อปริญญาหรือชื่อย่อปริญญาต่างจากข้อมูลอนุมัติเฉพาะจุด วงเล็บ หรือช่องว่าง (ข้อสังเกต)",
        "checks_en": (
            "The degree name or abbreviation differs from the approved data only in dots, brackets "
            "or spacing (note)"
        ),
        "basis": "กติกาปฏิบัติงานของเจ้าหน้าที่",
        "failure_zone": "YELLOW",
        "references": (
            "กติกาปฏิบัติงาน (ส.ค. 2569): ชื่อปริญญาที่ตัวอักษรครบทุกตัว ต่างแค่ "
            "ช่องว่างหรือเครื่องหมายวรรคตอน เช่น \"M.Sc. ()\" กับ \"M.Sc.()\" "
            "ให้แจ้งเป็นข้อสังเกตสีเหลือง เล่มที่มีแต่ข้อนี้ผ่านได้",
            "อัปเดต 1.29 (เจ้าของ 14 ธ.ค. 2569 \"Yes, yellow\"): ชื่อปริญญาแบบย่อบนหน้าบทคัดย่อที่ตัวอักษรตรง "
            "แต่จุด วงเล็บ หรือช่องว่างต่าง (\"M. Sc.\" \"วท.ม\") ซึ่งเดิมผ่านเงียบ ๆ แจ้งเหลืองหน้าละข้อ ชี้จุดที่ต่าง",
        ),
    },
    "FORM.APPROVED_MATCH": {
        "title": "ข้อมูลส่วนบุคคลและข้อมูลอนุมัติต้องตรงทุกตำแหน่งที่กำหนด",
        "title_en": "Personal and approved data must match in every required place",
        "checks": (
            "ข้อมูลตั้งแต่หน้าปกถึงบทคัดย่อต้องตรงข้อมูลอนุมัติทุกตำแหน่ง ตัวสะกดไทยครบทุกตัว (สระ "
            "วรรณยุกต์ การันต์)"
        ),
        "checks_en": (
            "Data from the cover to the abstract must match the approved data in every place, with "
            "every Thai character exact (vowels, tone marks, silent-letter marks)"
        ),
        "basis": "ประกาศฯ คู่มือ ข้อมูลอนุมัติ และกติกาปฏิบัติงาน",
        "references": (
            "ประกาศฯ ข้อ 4.1.1.1-4.1.1.4 หน้า 3-4",
            "คู่มือ หน้า 10-16 และหน้าตัวอย่างของรูปแบบที่เลือก",
            "ข้อมูลอนุมัติจาก eThesis/บฑ.1",
            "กติกาตรวจอย่างเข้มของเจ้าหน้าที่: ผิด/ขาด/typo = สีแดง",
            "กติกาเจ้าของ 31 ต.ค. 2569: วันที่สอบเทียบที่วัน ไม่ใช่รูปแบบที่พิมพ์",
            "เจ้าของ 30 ธ.ค. 2569 (อัปเดต 2.11): ชื่อปริญญาที่ตัวอักษรตรงแต่ขาดวงเล็บเปิด/ปิด = แดงหน้าละข้อ ทุกตำแหน่ง "
            "(หน้าปก หน้าลงนาม 1–2 ชื่อย่อในบทคัดย่อไทย/อังกฤษ) · ขาดคำว่า \"ปริญญา\" ด้วย = แดงวงเล็บ 1 + ส้ม FORM.DEGREE_PREFIX 1 · "
            "บทคัดย่อ: จุด/ช่องว่าง/วงเล็บเกินยังเหลือง FORM.DEGREE_SPACING · ตัดบรรทัด วงเล็บเต็มความกว้าง ชื่ออนุมัติไม่มีวงเล็บ "
            "และช่องประธานหลักสูตร ไม่ใช่ข้อนี้",
            "เจ้าของ 30 ธ.ค. 2569 (อัปเดต 2.11): \"สั่งให้ระบบไม่ต้องเช็คคำนำหน้านาม ของนักศึกษาในกรณีที่มันไม่ใช่ นาย นาง นางสาว หน่อย เช็คแค่ชื่อก็พอ\" — ตัดคำนำหน้า/ยศ/ฐานันดร/สมณศักดิ์ทุกแบบก่อนเทียบชื่อ (ต้องเหลือชื่อ-สกุลอย่างน้อย 2 คำ) · คำนำหน้าในเล่ม "
            "นาย/นาง/นางสาว/น.ส./Mr./Mrs./Miss/Ms. หน้าปก/บทคัดย่อ = ส้ม หน้าลงนาม = เหลือง · อย่างอื่น (ยศ ว่าที่ ดร. นพ. ม.ล. ฯลฯ) เหลืองทุกหน้า",
        ),
    },
}

DEFAULT_RULE_BY_PART = {
    "front_matter": "FRONT.STRUCTURE",
    "body": "BODY.OPTION1",
    "body/end": "PAGE.NUMBERING",
    "end_matter": "END.STRUCTURE",
    "-": "FILE.PDF",
}


def rule_reference(rule_id):
    """Return stable, display-ready provenance for one rule."""
    rule = RULE_CATALOG.get(rule_id) or RULE_CATALOG["FORM.REQUIRED"]
    return {
        "rule_id": rule_id,
        "rule_title": rule["title"],
        "rule_basis": rule["basis"],
        "rule_references": list(rule["references"]),
    }


def rule_zone(rule_id, fallback="RED"):
    """Return the centrally assigned result zone for a rule."""
    return RULE_CATALOG.get(rule_id, {}).get("failure_zone", fallback)

MATCH_RULES = {
    "title": {
        "case_sensitive": True,
        "typo_threshold": 0.90,
        "description": "ตรงข้อมูลอนุมัติทุกตัวอักษร รวมตัวพิมพ์เล็ก-ใหญ่",
    },
    "student_name": {
        "case_sensitive": False,
        "typo_threshold": 0.92,
        # อัปเดต 2.4 (เจ้าของแจ้ง "แจ้งชื่อนักศึกษาผิดแค่ทีเดียว แจ้งไม่ครบ"): ขีดกลางในชื่อนับเป็นตัวอักษร — ระบบ "XXXIINKHAM"
        # เล่ม "XXX-INKHAM" เดิมผ่านทุกหน้าเพราะตัวเทียบตัดขีดทิ้ง · ขีดทุกแบบยังนับเป็นตัวเดียวกัน (fold_dashes)
        # · ขีดท้ายบรรทัดจากการตัดคำที่ต่อแล้วตรงระบบไม่นับ (join_line_end_hyphens)
        "dash_sensitive": True,
        "description": "สะกดตรงข้อมูลอนุมัติ ไม่รวมคำนำหน้านาม (ขีดกลางในชื่อต้องตรงด้วย)",
    },
    "degree": {
        "case_sensitive": True,
        "typo_threshold": 0.90,
        "description": "ตรงชื่อปริญญาที่กำหนดสำหรับหน้าประเภทนั้น",
    },
    "toc_heading": {
        "case_sensitive": True,
        "typo_threshold": 0.90,
        "description": "หัวข้อหลักในสารบัญต้องสะกดตรงกฎกลาง",
    },
}

# ประโยคตายตัวใน template หน้าลงนาม (นำหน้าชื่อปริญญา) ต้องปรากฏครบ — **ถูกต้องอันเดียวต่อภาษา**
# (เจ้าหน้าที่ 2 ต.ค. 2569: "template มันต้องมีที่ถูกต้องอันเดียวสิ")
#
# เล่มไทย: template ทางการ (Electronic File template-2026 เล่มไทยทั้ง 6 ไฟล์: วิทยานิพนธ์/สารนิพนธ์/
# การค้นคว้าอิสระ x รูปแบบที่ 1/2 และคู่มือการจัดรูปแบบ หน้า 47, 48, 64, 65) เขียนทั้งสองหน้าลงนาม
# (หน้าอาจารย์ที่ปรึกษา และหน้ากรรมการสอบ) เหมือนกันทุกตัวอักษรว่า
#     ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตรปริญญา<ชื่อปริญญา (สาขาวิชา)>
#     วันที่ <วันที่>
# (ไม่มีบรรทัด "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล" คั่น — บรรทัดนั้นอยู่ที่หน้าปก)
SIGNATURE_TEMPLATE_TH = "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
# ท่อนท้ายของประโยคข้างบน — **ไม่ใช่ข้อความที่ถูกต้อง** ใช้สองอย่างเท่านั้น: เป็นสัญญาณภาษาของเล่ม
# (book_language_signals: หน้าลงนามเล่มไทยพิมพ์ท่อนนี้แม้ตกคำนำ) และบอกว่าหน้านั้นพิมพ์ประโยคมาแต่ตก
# "ได้รับการพิจารณาให้" (ไม่ใช่ "ไม่พบข้อความ template") — ของเดิม (23 ก.ค. 2569) เทียบแค่ท่อนนี้เพราะ
# เล่มทดสอบไทยเล่มที่ 3 พิมพ์หน้าอาจารย์ที่ปรึกษาแบบสั้น ซึ่งผิดจาก template ทางการ
SIGNATURE_TEMPLATE_TH_TAIL = "นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร"
SIGNATURE_TEMPLATE_EN = ("was submitted to the Faculty of Graduate Studies, "
                         "Mahidol University for the degree of")

FRONT_MATTER_RULES = {
    "strict": True,
    "failure_zone": "RED",
    "required_form_fields": {
        # ชื่อปริญญาแยกตามตำแหน่งที่ใช้ตรวจ: ปก = ต้นฉบับ eThesis, หน้าลงนาม =
        # Sentence case (อังกฤษ) / ไทยคงเดิม, บทคัดย่อ = ตัวย่อ
        "international": (
            "title_en", "student_name", "student_id",
            "degree_cover_en", "degree_sig_en", "degree_abbr_en", "exam_date", "year",
        ),
        "thai": (
            "title_en", "title_th", "student_name", "student_name_th", "student_id",
            "degree_cover_th", "degree_sig_th", "degree_abbr_en", "degree_abbr_th",
            "exam_date", "year",
        ),
        "thai_english": (
            "title_en", "title_th", "student_name", "student_name_th", "student_id",
            "degree_cover_en", "degree_sig_en", "degree_abbr_en", "degree_abbr_th",
            "exam_date", "year",
        ),
    },
}

FORM_FIELD_LABELS = {
    "title_en": "ชื่อเรื่องภาษาอังกฤษ",
    "title_th": "ชื่อเรื่องภาษาไทย",
    "student_name": "ชื่อนักศึกษาภาษาอังกฤษ",
    "student_name_th": "ชื่อนักศึกษาภาษาไทย",
    "student_id": "รหัสนักศึกษา",
    "degree_cover_en": "ชื่อปริญญาต้นฉบับจาก eThesis (อังกฤษ) — ใช้ตรวจหน้าปก",
    "degree_cover_th": "ชื่อปริญญาต้นฉบับจาก eThesis (ไทย) — ใช้ตรวจหน้าปก",
    "degree_sig_en": "ชื่อปริญญาที่ใช้ตรวจหน้าลงนาม (อังกฤษ)",
    "degree_sig_th": "ชื่อปริญญาที่ใช้ตรวจหน้าลงนาม (ไทย)",
    "degree_abbr_en": "ชื่อปริญญาแบบย่อในบทคัดย่อ (อังกฤษ)",
    "degree_abbr_th": "ชื่อปริญญาแบบย่อในบทคัดย่อ (ไทย)",
    "exam_date": "วันที่สอบผ่าน",
    "year": "ปีบนหน้าปก",
}

# The body is not proofread semantically.  Only the first few lines are used
# to locate chapter openings, plus the top/bottom line used for page numbers.
BODY_RULES = {
    "heading_scan_lines": 4,
    "check_page_sequence": True,
    "check_toc_chapter_presence": True,
    # เปิดไว้เพื่อ "บันทึกเป็นข้อสังเกต" เท่านั้น ไม่ใช่จุดตัดสินอีกแล้ว
    # (กติกา ส.ค. 2569: เลิกตรวจเลขหน้าที่สารบัญอ้างถึง → FRONT.TOC_PAGE_REF สีเหลือง)
    "check_toc_page_numbers": True,
    "check_body_chapter_count": True,
    "check_toc_title_against_body": True,
    # เปิดตรวจชื่อบทในเนื้อหากับประกาศด้วย — จับกรณีสารบัญและเนื้อหาสะกดผิด
    # "ตรงกัน" ซึ่งการเทียบ body↔TOC มองไม่เห็น (นโยบายเจ้าหน้าที่: สะกดผิด
    # จนไม่ตรงประกาศ = แดงทุกตำแหน่ง ยกเว้นคำที่คู่มือรองรับ = ส้ม)
    "check_body_title_against_canonical": True,
}

CANONICAL_OPTION_1 = [
    ("บทนำ", "INTRODUCTION"),
    ("วรรณกรรมและงานวิจัยที่เกี่ยวข้อง", "LITERATURE REVIEW"),
    ("วิธีการดำเนินการวิจัย", "RESEARCH METHODOLOGY"),
    ("ผลการวิจัย", "RESULTS"),
    ("การอภิปรายผล", "DISCUSSION"),
    ("บทสรุปและข้อเสนอแนะ", "CONCLUSION AND RECOMMENDATIONS"),
]

# นโยบายเจ้าหน้าที่ล่าสุด: ยึด "ประกาศ" เป็นหลักเสมอ ชื่อบทที่ต่างจากประกาศแม้แต่
# ตัวเดียว (เช่น บทที่ 2 "LITERATURE REVIEW" เกิน S เป็น "LITERATURE REVIEWS")
# ถือเป็น "ชื่อบทพิมพ์ผิดเล็กน้อย" = แดง เหมือนบทอื่น ๆ ไม่ยกเว้นให้เป็นส้มอีก
# (เดิมเคยยกเว้นตามคู่มือ) — key คือ (option, chapter_no)
CANONICAL_ACCEPTED_VARIANTS = {}

CANONICAL_OPTION_2 = [
    ("บทสรุป", "SUMMARY"),
    ("ผลงานตีพิมพ์", "PUBLICATION"),
    ("เนื้อหาเพิ่มเติม", "ADDITIONAL CONTEXT"),
]

# จำนวนบทที่ "ประกาศบังคับชื่อ" ของแต่ละรูปแบบ
#   รูปแบบ 1 = ครบทั้ง 6 บท
#   รูปแบบ 2 = เฉพาะบทที่ 1 (บทสรุป) และบทที่ 2 (ผลงานตีพิมพ์)
#              บทที่ 3 มีได้แต่ไม่บังคับชื่อ — ตรวจแค่สารบัญตรงกับเนื้อหา
CANONICAL_ENFORCED_COUNT = {1: 6, 2: 2}

TOC_ALLOWED_LIST_HEADINGS = (
    "LIST OF TABLES",
    "LIST OF FIGURES",
    "LIST OF ABBREVIATIONS",
    "LIST OF ILLUSTRATIONS",
)

TYPE_MARKERS = {
    "THESIS": ("A THESIS SUBMITTED", "วิทยานิพนธ์นี้เป็นส่วนหนึ่ง"),
    "THEMATIC PAPER": ("A THEMATIC PAPER SUBMITTED", "สารนิพนธ์นี้เป็นส่วนหนึ่ง"),
    "INDEPENDENT STUDY": ("AN INDEPENDENT STUDY SUBMITTED", "การค้นคว้าอิสระนี้เป็นส่วนหนึ่ง"),
}

NOT_CHECKED = (
    "ขนาดกระดาษ ระยะขอบ ระยะบรรทัด ชนิดและขนาดฟอนต์",
    "การตรวจ Plagiarism ในเนื้อหาเล่ม (ระบบอ่านเฉพาะค่า Overall Similarity จากไฟล์ Turnitin ที่แนบ)",
    "มาตรฐาน PDF/A, embedded fonts และความคมชัดของภาพ",
    "เนื้อหาของคุณวุฒิ (Degree/Subject) ใต้ชื่อกรรมการ "
    "(ระบบตรวจว่ามีบรรทัดคุณวุฒิครบทุกคน แต่ไม่ตรวจว่าคุณวุฒิถูกต้องหรือไม่)",
    "ชื่อ-สกุลและตัวสะกดของกรรมการ ทั้งบนหน้าลงนามและหน้าบทคัดย่อ "
    "(ระบบนับให้ว่าจำนวนครบตามฟอร์มต้นทางหรือไม่ ส่วนชื่อให้เจ้าหน้าที่เทียบเอง: "
    "หน้าลงนามในขั้นที่ 1 และหน้าบทคัดย่อจากรายการสีม่วง)",
    "ตำแหน่งการวางชื่อกรรมการในตาราง (แต่ละเล่มจัดหน้าไม่เหมือนกัน)",
    "การมี/ไม่มีลายเซ็นและการตรวจความแท้จริงของลายเซ็น",
    "ขั้นตอนส่งเล่มและสิทธิ์การเผยแพร่ (ค่าปรับระบบคำนวณจากวันที่ในแบบฟอร์ม เจ้าหน้าที่แก้ได้)",
    "การสะกด ไวยากรณ์ หรือความถูกต้องเชิงวิชาการของเนื้อหาแต่ละย่อหน้า",
    "เลขหน้าที่สารบัญอ้างถึงตรงกับหน้าจริงหรือไม่ "
    "(ถ้าพบว่าไม่ตรง ระบบบันทึกไว้เป็นข้อสังเกตสีเหลือง เล่มที่มีแต่ข้อนี้ผ่านได้)",
)
