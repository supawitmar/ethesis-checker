"""สถิติปุ่ม "ระบบตรวจผิด" บนการ์ดสีแดง (อัปเดต 1.33 — เจ้าของเลือก 17 ธ.ค. 2569 ทางเลือก ค)

บันทึกตอนบันทึกชีทสำเร็จเท่านั้น (main.save_to_sheet) หนึ่งบรรทัดต่อการ์ดแดงที่เจ้าหน้าที่กด ลงไฟล์ JSON Lines
แยกจากโค้ด (ค่าเริ่มต้น .data/false_alarms.jsonl ไม่อยู่ใน git อัปเดตรุ่นใหม่ไม่ทับ) — มีแค่ 4 ช่อง:
  date     วันที่บันทึก (YYYY-MM-DD)
  rule_id  รหัสกฎของการ์ด
  case     รหัสกรณี <rule_id>#<ฟังก์ชัน>.<ลำดับ> ของหน้า /rules ("" = หาไม่ได้ — rule_overrides.case_of_issue)
  version  รุ่นระบบที่ตรวจ
ห้ามมีชื่อ รหัสนักศึกษา job id หรือข้อความในเล่ม · ไม่ลงชีท (ยังไม่รู้ว่าแดชบอร์ดนับช่อง Other อย่างไร)

หน้า /rules แสดง "ระบบตรวจผิด N ครั้ง" ข้างข้อความของแต่ละกรณี (counts) · ไฟล์ไม่มี/อ่านไม่ได้/บรรทัดเสีย = ข้ามเงียบ
หน้าไม่พัง · เขียนไม่ได้ = ไม่ทำให้การบันทึกชีทล้ม (ชีทบันทึกไปแล้ว)

ที่เก็บ: FALSE_ALARMS_PATH ถ้าตั้งไว้ · ไม่งั้นโฟลเดอร์เดียวกับ RULE_OVERRIDES_PATH ถ้าตั้งไว้ (เซิร์ฟเวอร์ทดสอบที่ชี้กติกาที่แก้
ไปที่อื่นจะไม่เขียนลง .data จริง) · ไม่งั้น .data/false_alarms.jsonl ข้างโค้ด
"""
import datetime
import json
import os
import threading
from collections import Counter
from pathlib import Path

import rule_overrides

FILE_NAME = "false_alarms.jsonl"
DEFAULT_PATH = Path(__file__).resolve().parent / ".data" / FILE_NAME
# อ่านไม่เกินนี้ต่อบรรทัด — บรรทัดที่ยาวผิดปกติไม่ใช่ของที่ระบบเขียน
_LINE_MAX = 2000
_LOCK = threading.Lock()


def log_path():
    explicit = os.getenv("FALSE_ALARMS_PATH")
    if explicit:
        return Path(explicit)
    overrides = os.getenv("RULE_OVERRIDES_PATH")
    if overrides:
        return Path(overrides).parent / FILE_NAME
    return DEFAULT_PATH


def entries(issues, version, today=None):
    """บรรทัดที่จะเขียน — เฉพาะ 4 ช่องที่อนุญาต"""
    day = (today or datetime.date.today()).isoformat()
    return [{"date": day,
             "rule_id": str(issue.get("rule_id") or ""),
             "case": rule_overrides.case_of_issue(issue),
             "version": str(version or "")}
            for issue in issues if isinstance(issue, dict)]


def record(issues, version, today=None, path=None):
    """ต่อท้ายไฟล์ คืนจำนวนบรรทัดที่เขียน (0 = ไม่มีอะไรให้เขียน หรือเขียนไม่ได้)"""
    rows = entries(issues or (), version, today)
    if not rows:
        return 0
    target = Path(path) if path else log_path()
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    try:
        with _LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
    except OSError as err:
        print(f"[false-alarm] เขียนสถิติไม่ได้: {type(err).__name__}", flush=True)
        return 0
    return len(rows)


def counts(path=None):
    """{case: จำนวนครั้ง} — ไฟล์ไม่มี / อ่านไม่ได้ = {} · บรรทัดที่อ่านไม่ได้หรือไม่มี case ถูกข้าม"""
    target = Path(path) if path else log_path()
    total = Counter()
    try:
        with open(target, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if len(line) > _LINE_MAX:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                case = row.get("case") if isinstance(row, dict) else None
                if isinstance(case, str) and case:
                    total[case] += 1
    except OSError:
        return {}
    return dict(total)
