"""หน้า "กฎและกติกาการตรวจ" (/rules อัปเดต 1.30) — ด่านกันหน้าเพี้ยนจากโค้ด

หน้านี้สร้างจากโค้ดทั้งหมด (rules_page.py) เทสต์จึงยืนยันว่า
  - ทุก rep.add / rep.add_human ใน checker.py อยู่บนหน้า และมี rule_id ที่อยู่ในทะเบียน
  - สีบนหน้าตรงกับสีที่รายงานจริงใช้ (เก็บจาก Report.add ระหว่างเทสต์ชุดอื่นที่รันก่อน)
  - ทุกข้อความแปลอังกฤษได้ด้วยตัวแปลของรายงาน (ยังไม่แปล 0)
  - ไม่มีข้อมูลนักศึกษาบนหน้า และต้องเข้าสู่ระบบก่อนเปิด
"""
import ast
import json
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("APP_PASSWORD", "test-password")

import checker
import rules_page
from ethesis_rules import RULE_CATALOG

CODE = Path(__file__).resolve().parents[1]

# (rule_id, สี, บรรทัดที่เรียก) ที่ Report.add ใส่ลงรายงานจริง — เก็บตลอดการรัน unittest discover
# (test_checker.py รันก่อนไฟล์นี้ตามลำดับชื่อ จึงได้ข้อจากเทสต์เป็นพันข้อ) · เฉพาะที่ checker.py เรียกเอง
# เทสต์ที่เรียก Report.add ตรง ๆ ด้วยสีสมมติไม่นับ
SEEN = set()
_original_add = checker.Report.add
_CHECKER_FILE = os.path.normcase(os.path.abspath(checker.__file__))


def _recording_add(self, *args, **kwargs):
    caller = sys._getframe(1)
    before = {zone: len(items) for zone, items in self.zones.items()}
    result = _original_add(self, *args, **kwargs)
    # ข้อที่เกิดตอนเปิดกติกาที่แก้ (tests/test_rule_overrides.py) ไม่ใช่สีตั้งต้นของโค้ด — ไม่นับ
    if checker.RULE_OVERRIDES is None and os.path.normcase(os.path.abspath(caller.f_code.co_filename)) == _CHECKER_FILE:
        for zone, items in self.zones.items():
            if len(items) > before.get(zone, 0):
                SEEN.add((items[-1]["rule_id"], zone, caller.f_lineno))
    return result


checker.Report.add = _recording_add


def _report_calls():
    tree = ast.parse((CODE / "checker.py").read_text(encoding="utf-8"))
    return {node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "rep"
            and node.func.attr in ("add", "add_human")}


def _templates(data):
    for rule in data["rules"]:
        for message in rule["messages"]:
            for key in ("location", "found", "expected", "fix", "reason"):
                for template in message.get(key) or ():
                    yield rule["id"], key, template


class RulesPageDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = rules_page.rules_page_data()

    def test_every_report_call_in_the_checker_is_on_the_page(self):
        shown = {line for rule in self.data["rules"] for m in rule["messages"] for line in m.get("lines", ())}
        self.assertEqual(_report_calls() - shown, set())

    def test_every_rule_id_is_in_the_catalog_and_every_catalog_rule_is_shown(self):
        self.assertEqual(self.data["unknown_rules"], [])
        self.assertEqual([r["id"] for r in self.data["rules"]], list(RULE_CATALOG))
        for rule in self.data["rules"]:
            for m in rule["messages"]:
                self.assertEqual(m["rule_id"], rule["id"])
                self.assertTrue(set(m.get("zones", ())) <= {"RED", "ORANGE", "YELLOW"}, m)
                if m["kind"] in ("issue", "downgrade"):
                    self.assertTrue(m["zones"], (rule["id"], m.get("line")))

    def test_every_catalog_rule_has_conditions_and_english(self):
        allowed_thai = r'"[^"]*"|ก ข ค|ก/ข|ก - ข|ประวัติผู้วิจัย|ปริญญา'
        for rule_id, rule in RULE_CATALOG.items():
            with self.subTest(rule=rule_id):
                for field in ("title_en", "checks", "checks_en"):
                    self.assertTrue(rule.get(field), field)
                english = re.sub(allowed_thai, "", rule["title_en"] + " " + rule["checks_en"])
                self.assertNotRegex(english, r"[ก-๙]")

    def test_every_message_has_english_from_the_report_translator(self):
        from tools import check_i18n
        _block, pairs = check_i18n.load_tr()
        untranslated = []
        for rule_id, key, template in _templates(self.data):
            english = check_i18n.tr_en(template["text"], pairs)
            if any(p.startswith("ยังไม่แปล") for p in check_i18n.translation_problems(template["text"], english)):
                untranslated.append((rule_id, key, template["text"], english))
        self.assertEqual(untranslated, [])

    def test_only_a_few_impossible_combinations_are_dropped(self):
        """ตัดเฉพาะแบบที่โค้ดสร้างไม่ได้จริง (ค่าของตัวแปรอิสระคูณกัน) — ถ้าจำนวนพุ่งแปลว่าตัวอ่านโค้ดเพี้ยน
        หรือรายงานมีประโยคใหม่ที่ยังไม่มีคำแปล (ตอนนั้นต้องเพิ่ม TR ใน report.html ไม่ใช่ขยับเลขนี้)"""
        self.assertLessEqual(len(rules_page.PRUNED), 12, rules_page.PRUNED)

    def test_slot_placeholders_are_the_only_variable_parts(self):
        for _rule_id, _key, template in _templates(self.data):
            rebuilt = "".join(part if isinstance(part, str) else template["slots"][part]["token"]
                              for part in template["parts"])
            self.assertEqual(rebuilt, template["text"])
            for slot in template["slots"]:
                self.assertIn(slot["kind"], rules_page.SLOT_KINDS)

    def test_no_student_data_on_the_page(self):
        shown = [self.data["sections"]]
        for rule in self.data["rules"]:
            shown += [rule[k] for k in ("title", "title_en", "checks", "checks_en", "references")]
            shown += [t["text"] for _rule_id, _key, t in _templates({"rules": [rule]})]
            shown += [m.get(k) for m in rule["messages"] for k in ("item_th", "item_en", "why_th", "why_en", "choices")]
        text = json.dumps(shown, ensure_ascii=False)
        self.assertNotRegex(text, r"(?<!\d)\d{7}(?!\d)")          # รหัสนักศึกษา 7 หลัก
        self.assertNotRegex(text, r"\d{7}\s*[A-Z]{4}/[MD]")

    def test_colours_on_the_page_match_what_real_reports_use(self):
        if not SEEN:
            self.skipTest("รันไฟล์นี้ไฟล์เดียว — ไม่มีรายงานจริงให้เทียบ (ใช้ unittest discover)")
        sites = rules_page.report_call_sites()
        shown = {(rule["id"], zone, site) for rule in self.data["rules"] for m in rule["messages"]
                 for zone in m.get("zones", ()) for site in m.get("sites", ())}
        downgraded = {zone for rule in self.data["rules"] for m in rule["messages"]
                      if m["kind"] == "downgrade" for zone in m["zones"]}
        missing = set()
        for rule_id, zone, line in SEEN:
            if rule_id == "FORM.FONT_UNREADABLE" and zone in downgraded:
                continue                     # Report.add ลดข้อแดงลงเป็นส้ม — มีข้อแสดงแยก
            if (rule_id, zone, sites.get(line)) not in shown:
                missing.add((rule_id, zone, sites.get(line), line))
        self.assertEqual(missing, set())

    def test_every_message_has_a_stable_case_id(self):
        """ระยะ 2 ผูกสี/ถ้อยคำที่เจ้าหน้าที่แก้กับรหัสกรณี — รหัสต้องไม่ซ้ำ และไม่เลื่อนตามเลขบรรทัด"""
        cases = [m["case"] for rule in self.data["rules"] for m in rule["messages"]]
        self.assertEqual(len(cases), len(set(cases)))
        for rule in self.data["rules"]:
            for m in rule["messages"]:
                self.assertTrue(m["case"].startswith(rule["id"] + "#"), m["case"])
                self.assertNotRegex(m["case"], r"#\d")
        source = (CODE / "checker.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        shifted = ast.parse("\n" * 25 + source)
        self.assertEqual(list(rules_page.report_call_sites(tree).values()),
                         list(rules_page.report_call_sites(shifted).values()))
        self.assertEqual(set(rules_page.report_call_sites(tree)), _report_calls())

    def test_a_retired_or_default_rule_says_it_has_no_message(self):
        empty = sorted(r["id"] for r in self.data["rules"] if not r["messages"])
        self.assertEqual(empty, ["FORM.REQUIRED", "FORMAT.ABSTRACT_BOLD", "FRONT.STRUCTURE"])


class RulesPageWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        import main
        cls.main = main
        cls.anonymous = TestClient(main.app)
        cls.client = TestClient(main.app)
        response = cls.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"},
                                   follow_redirects=False)
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def test_the_page_needs_a_login(self):
        response = self.anonymous.get("/rules", follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertIn("/login", response.headers["location"])

    def test_the_page_shows_every_rule_and_uses_the_report_translator(self):
        html = self.client.get("/rules").text
        for rule_id in RULE_CATALOG:
            self.assertIn(f'data-rule="{rule_id}"', html)
        report = (CODE / "templates" / "report.html").read_text(encoding="utf-8")
        tr_block = report[report.index("var TR = ["):report.index("function applyLang(){")]
        self.assertIn(tr_block, html)
        self.assertIn('id="langbtn"', html)

    def test_the_upload_page_links_to_it(self):
        self.assertIn('href="/rules"', self.client.get("/").text)


if __name__ == "__main__":
    unittest.main()
