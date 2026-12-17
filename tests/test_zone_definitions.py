"""ความหมายของแต่ละสี (อัปเดต 1.31.1) — ถ้อยคำที่เจ้าของยืนยัน 15 ธ.ค. 2569 อยู่ที่เดียว ขึ้นทั้งหน้ากฎและรายงาน"""
import html
import os
import time
import unittest

os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import checker
import main
from ethesis_rules import ZONE_DEFINITIONS

# ถ้อยคำไทยตามที่เจ้าของยืนยัน — ห้ามแต่งเพิ่ม (แก้ต้องผ่านเจ้าของ)
# สีแดงชุดใหม่ (ปุ่ม "ระบบตรวจผิด" อัปเดต 1.33) เจ้าของอนุมัติ 17 ธ.ค. 2569 — สองบรรทัด
OWNER_TH = {
    "RED": 'ผิดชัดเจนตามประกาศ คู่มือ หรือข้อมูลอนุมัติ ผลรวมเป็น "ไม่ผ่าน" และเข้าข้อความสรุปถึงนักศึกษา\n'
           'ถ้าเจ้าหน้าที่ตรวจแล้วว่าระบบเข้าใจผิด ให้กด "ระบบตรวจผิด" ข้อนั้นจะไม่ถูกนับและไม่ลงชีต',
    "ORANGE": 'อาจผิด แต่ระบบตัดสินเองไม่ได้ (เช่น อ่านตัวอักษรจากฟอนต์ไม่ออก) หรือผิดรูปแบบเล็กน้อยที่ให้เจ้าหน้าที่ตัดสิน · '
              'ผลรวมเป็น "รอยืนยัน" จนกว่าเจ้าหน้าที่จะกด และอยู่ในข้อความสรุปในกลุ่ม "รอยืนยัน" · '
              'กด "ไม่ผ่าน" = นับเป็นแดงและย้ายไปกลุ่ม "กรุณาแก้ไข" · กด "ผ่าน" = ข้อนั้นหายจากข้อความสรุปและผลรวม',
    "YELLOW": 'จุดที่ควรรู้หรือแนะนำให้แก้ แต่ไม่ถือว่าผิด · '
              'ไม่กระทบผลรวมและไม่เข้าข้อความสรุป เล่มที่มีแต่สีเหลืองยังได้ "ผ่าน" · '
              'เว้นแต่เจ้าหน้าที่กด "ไม่ผ่าน" = นับเป็นแดงและเข้าข้อความสรุป',
    "STAFF": 'เรื่องที่ระบบตรวจจากไฟล์ไม่ได้ ต้องดูด้วยตา · ขึ้นเป็นรายการให้เจ้าหน้าที่ติ๊ก ไม่นับเป็นสี · '
             'เว้นแต่เลือกว่า "ผิด" = นับเป็นแดงและเข้าข้อความสรุป',
}
OWNER_LABEL = {"RED": "ไม่ผ่าน", "ORANGE": "รอยืนยัน", "YELLOW": "ข้อสังเกต", "STAFF": "เจ้าหน้าที่ตรวจเอง"}


def _report():
    rep = checker.Report()
    rep.add("RED", "front_matter", "หน้า 1", "พบตัวอย่างหนึ่ง", "ควรเป็นตัวอย่างสอง", "แก้ให้ตรง", "FRONT.STRUCTURE")
    rep.add("YELLOW", "front_matter", "หน้า 2", "พบตัวอย่างสาม", "ควรเป็นตัวอย่างสี่", "แก้ให้ตรง", "FRONT.STRUCTURE")
    return checker.check_result(rep)


class Wording(unittest.TestCase):
    def test_four_colours_in_one_place_with_the_owner_wording(self):
        self.assertEqual([d["zone"] for d in ZONE_DEFINITIONS], ["RED", "ORANGE", "YELLOW", "STAFF"])
        for d in ZONE_DEFINITIONS:
            self.assertEqual(d["th"], OWNER_TH[d["zone"]])
            self.assertEqual(d["label_th"], OWNER_LABEL[d["zone"]])
            self.assertTrue(d["en"] and d["label_en"])
            self.assertNotRegex(d["en"] + d["label_en"], r"[ก-๙]")
            self.assertNotRegex(d["th"] + d["en"], r"[<>]")

    def test_wording_matches_the_behaviour(self):
        """ทุกประโยคของถ้อยคำต้องจริงกับโค้ด — ถ้าเทสต์นี้ตก ต้องแก้ถ้อยคำผ่านเจ้าของ ไม่ใช่แก้เทสต์"""
        report = _report()
        self.assertEqual(report["verdict"], "ไม่ผ่าน")                                # แดง = ไม่ผ่าน
        self.assertIn("ตัวอย่างสอง", checker.plain_summary(report))                   # แดงอยู่ในสรุปเสมอ
        self.assertNotIn("ตัวอย่างสี่", checker.plain_summary(report))                # เหลืองไม่เข้าสรุป
        # กด "ระบบตรวจผิด" = ไม่ถูกนับและไม่ลงชีต (อัปเดต 1.33)
        self.assertEqual(checker.zone_counts(report, false_alarms=["RED:0"])["RED"], 0)
        self.assertNotIn("ตัวอย่างสอง", checker.plain_summary(report, false_alarms=["RED:0"]))
        row = checker.sheet_row(report, false_alarms=["RED:0"])
        self.assertEqual((row["pass_or_not"], row["details"], any(row["flags"].values())), (0, "", False))
        rep = checker.Report()
        rep.add("YELLOW", "front_matter", "หน้า 2", "พบตัวอย่างสาม", "ควรเป็นตัวอย่างสี่", "แก้", "FRONT.STRUCTURE")
        yellow = checker.check_result(rep)
        self.assertEqual(yellow["verdict"], "ผ่าน")                                   # มีแต่เหลือง = ผ่าน
        self.assertEqual(checker.summary_verdict(yellow, failed=["YELLOW:0"]), "ไม่ผ่าน")
        self.assertEqual(checker.zone_counts(yellow, failed=["YELLOW:0"])["RED"], 1)
        self.assertIn("ตัวอย่างสี่", checker.plain_summary(yellow, failed=["YELLOW:0"]))
        rep = checker.Report()
        rep.add("ORANGE", "front_matter", "หน้า 3", "พบตัวอย่างห้า", "ควรเป็นตัวอย่างหก", "แก้", "FRONT.STRUCTURE")
        orange = checker.check_result(rep)
        self.assertEqual(orange["verdict"], "รอยืนยัน")
        self.assertIn("รอยืนยัน 1 จุด", checker.plain_summary(orange))                # อยู่ในกลุ่มรอยืนยัน
        self.assertIn("กรุณาแก้ไขทั้งหมด 1 จุด", checker.plain_summary(orange, failed=["ORANGE:0"]))
        self.assertEqual(checker.zone_counts(orange, failed=["ORANGE:0"])["RED"], 1)
        self.assertNotIn("ตัวอย่างหก", checker.plain_summary(orange, passed=["ORANGE:0"]))
        self.assertEqual(checker.summary_verdict(orange, passed=["ORANGE:0"]), "ผ่าน")
        empty = checker.check_result(checker.Report())                                 # เจ้าหน้าที่เลือก "ผิด"
        self.assertEqual(checker.zone_counts(empty, staff=["SIGNATURE_LAYOUT_WRONG"])["RED"], 1)
        self.assertEqual(checker.summary_verdict(empty, staff=["SIGNATURE_LAYOUT_WRONG"]), "ไม่ผ่าน")


class Pages(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)

    def assert_definitions(self, page):
        self.assertEqual(page.count('class="zone-defs"'), 1)
        block = html.unescape(page[page.index('class="zone-defs"'):page.index("</details>", page.index('class="zone-defs"'))])
        self.assertNotIn(" open", block.split(">", 1)[0])                              # พับไว้ตั้งต้น
        for d in ZONE_DEFINITIONS:
            self.assertIn(d["th"], block)
            self.assertIn(d["en"], block)
            self.assertIn(d["label_en"], block)
            self.assertIn(d["icon"], block)
        self.assertIn("@media print { .zone-defs { display:none !important; } }", page)
        self.assertIn("white-space:pre-line", page)                                # \n ของสีแดงขึ้นบรรทัดใหม่
        red = next(d for d in ZONE_DEFINITIONS if d["zone"] == "RED")
        self.assertEqual((red["th"].count("\n"), red["en"].count("\n")), (1, 1))

    def test_rules_page(self):
        self.assert_definitions(self.client.get("/rules").text)

    def test_staff_report(self):
        report = _report()
        with main.JOBS_LOCK:
            main.JOBS["zones"] = {"stage": "เสร็จ", "done": True, "error": None, "report": report,
                                  "pdf_name": "book.pdf", "approved": {}, "ts": time.time()}
        try:
            page = self.client.get("/result/zones").text
            summary = self.client.post("/summary/zones", json={}).json()
        finally:
            with main.JOBS_LOCK:
                main.JOBS.pop("zones", None)
        self.assert_definitions(page)
        # ไม่เข้าข้อความสรุปถึงนักศึกษา / ช่องรายละเอียดของชีท
        for text in (report["plain_summary"], summary.get("plain", ""), summary.get("details", "")):
            self.assertNotIn("ความหมายของสี", text)
            for d in ZONE_DEFINITIONS:
                self.assertNotIn(d["th"], text)


if __name__ == "__main__":
    unittest.main()
