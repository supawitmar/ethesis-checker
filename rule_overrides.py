"""กติกาที่เจ้าหน้าที่แก้เอง (อัปเดต 1.31 เจ้าของ 15 ธ.ค. 2569: "ถ้าจะ edit กฎ เปลี่ยนสี เปลี่ยนคำแจ้ง ... ต้องใส่รหัสผ่านเพิ่ม")

แก้ได้ต่อ "กรณี" ของข้อความ (รหัส case ของหน้า /rules — rules_page.py) เท่านั้น:
  - สี แดง/ส้ม/เหลือง · เปิด/ปิดการแจ้งของกรณีนั้น
  - ถ้อยคำ "ที่พบ" / "ที่ควรเป็น" / "วิธีแก้" ไทย + อังกฤษ — ช่องตัวแปร {1} {2} … (ค่าจากเล่ม) ต้องอยู่ครบ
  - ข้อที่ให้เจ้าหน้าที่ตรวจ (add_human): เปิด/ปิดเท่านั้น
ไม่เปิดให้แก้วิธีตรวจจับ/ตรรกะ — ยังเป็นโค้ด ผ่านทีม + QA

การเก็บ: ไฟล์ JSON แยกจากโค้ด (ค่าเริ่มต้น .data/rule_overrides.json ไม่อยู่ใน git อัปเดตรุ่นใหม่ไม่ทับ)
ลงลายเซ็น HMAC-SHA256 ด้วยกุญแจที่ได้จาก ADMIN_PASSWORD (PBKDF2) — ไฟล์ถูกแก้จากภายนอกหรือรหัสผู้ดูแลเปลี่ยน
= ลายเซ็นไม่ตรง ระบบไม่ใช้ค่าในไฟล์ (กลับไปใช้ค่าเริ่มต้นทั้งหมด) และหน้ากฎขึ้นคำเตือน · ไม่เข้ารหัสเนื้อหา
(ไม่เพิ่มไลบรารี) แต่ไม่มีอะไรลับในไฟล์ — มีแต่สี/ถ้อยคำ/บันทึกการเปลี่ยน · รหัสผ่านไม่ถูกเก็บหรือเขียน log ที่ใด

ผลต่อการตรวจ: main.py เรียก activate() ตอนเปิดระบบ (startup ของ uvicorn) แล้วตั้ง checker.RULE_OVERRIDES —
Report.add ถามที่นี่ทุกข้อ (adjust_issue) ว่ากรณีนั้นถูกแก้ไหม · เทสต์ / regress / check_i18n / smoke ไม่ผ่าน startup
จึงใช้ค่าเริ่มต้นเสมอ (ไม่อ่านไฟล์นี้)
"""
import datetime
import hashlib
import hmac
import json
import os
import re
import threading
import time
from pathlib import Path

ZONES = ("RED", "ORANGE", "YELLOW")
FIELDS = ("found", "expected", "fix")
FORMAT = "ethesis-rule-overrides"
VERSION = 1
DEFAULT_PATH = Path(__file__).resolve().parent / ".data" / "rule_overrides.json"
ADMIN_MINUTES = 30
MAX_TEXT = 600
MAX_NOTE = 300
SLOT = re.compile(r"\{(\d+)\}")
# ห้าม HTML/สคริปต์ และอักขระควบคุม — ถ้อยคำไปอยู่ในรายงาน ข้อความสรุปถึงนักศึกษา และชีท
_FORBIDDEN = re.compile(r"[<>\x00-\x08\x0b\x0c\x0e-\x1f\x7f]|javascript:|&#", re.IGNORECASE)
_SALT = b"ethesis-rule-overrides-v1"
_THAI_MONTHS = ("ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.")
_EN_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class OverrideError(ValueError):
    """ค่าที่ส่งมาแก้ไม่ผ่านการตรวจ — ข้อความเป็นภาษาไทยสำหรับแสดงบนหน้าเว็บ"""


def admin_password():
    """รหัสผู้ดูแล — ตั้งที่เครื่องเท่านั้น (ADMIN_PASSWORD ใน .env) ไม่มีค่าเริ่มต้นในโค้ด"""
    return os.getenv("ADMIN_PASSWORD", "")


_KEYS = {}


def _key(password):
    digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
    if digest not in _KEYS:
        _KEYS.clear()
        _KEYS[digest] = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _SALT, 200_000)
    return _KEYS[digest]


def _canonical(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(body, password):
    return hmac.new(_key(password), _canonical(body), hashlib.sha256).hexdigest()


def password_matches(given):
    expected = admin_password()
    return bool(expected) and hmac.compare_digest(str(given or "").encode("utf-8"), expected.encode("utf-8"))


def date_labels(stamp):
    """เวลาที่บันทึก (ISO) → {"th": "15 ธ.ค. 2569", "en": "15 Dec 2026"}"""
    try:
        day = datetime.datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return {"th": "", "en": ""}
    return {"th": f"{day.day} {_THAI_MONTHS[day.month - 1]} {day.year + 543}",
            "en": f"{day.day} {_EN_MONTHS[day.month - 1]} {day.year}"}


def _now():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- กรณีที่แก้ได้ (จาก rules_page)

def edit_text(template):
    """แม่แบบของหน้ากฎ → ถ้อยคำที่แก้ได้ ช่องตัวแปรเป็น {1} {2} … ตามลำดับช่อง"""
    return "".join(p if isinstance(p, str) else "{%d}" % (p + 1) for p in template["parts"])


def _default_en(template):
    """คำแปลอังกฤษตั้งต้นของถ้อยคำ (ตัวแปลเดียวกับรายงาน) ช่องตัวแปรเป็น {n} — ไม่มีตัวแปล = ว่าง"""
    import rules_page
    tr = rules_page._translator()
    if tr is None:
        return ""
    module, pairs = tr
    en = module.tr_en(template["text"], pairs)
    for i, slot in enumerate(template["slots"]):
        whole = module.tr_en(slot["filler"], pairs)
        en = en.replace(whole, "{%d}" % (i + 1)) if whole and whole in en else en.replace(slot["token"], "{%d}" % (i + 1))
    return en


def _pattern(template):
    pieces = [re.escape(p) if isinstance(p, str) else "(.+?)" for p in template["parts"]]
    return re.compile("^" + "".join(pieces) + "$", re.DOTALL)


_CASES = []
_CASES_LOCK = threading.Lock()


def cases():
    """{case: ข้อมูลกรณี} สร้างครั้งเดียวต่อโปรเซสจากข้อมูลหน้ากฎ (ค่าเริ่มต้นจากโค้ด)"""
    with _CASES_LOCK:
        if not _CASES:
            import rules_page
            table, by_site = {}, {}
            for rule in rules_page.rules_page_data()["rules"]:
                for m in rule["messages"]:
                    if m["kind"] not in ("issue", "human"):
                        continue
                    info = {"case": m["case"], "rule_id": m["rule_id"], "kind": m["kind"],
                            "fingerprint": m.get("fingerprint", ""), "zones": list(m.get("zones", ())),
                            "variants": {}, "patterns": {}}
                    for field in ("location",) + FIELDS:
                        info["patterns"][field] = [_pattern(t) for t in m.get(field, ())]
                    if m["kind"] == "issue":
                        for field in FIELDS:
                            info["variants"][field] = [
                                {"key": edit_text(t), "slots": len(t["slots"]),
                                 "labels": [s["th"] for s in t["slots"]], "labels_en": [s["en"] for s in t["slots"]],
                                 "en": _default_en(t), "pattern": _pattern(t)}
                                for t in m.get(field, ())]
                    table[m["case"]] = info
                    for site in m.get("sites", ()):
                        by_site.setdefault((site, m["rule_id"], m["kind"]), []).append(info)
            _CASES.append((table, by_site, rules_page.report_call_sites()))
    return _CASES[0]


def case_table():
    return cases()[0]


def _case_for(line, rule_id, kind, values):
    """ข้อมูลกรณีของข้อความหนึ่งข้อ จากบรรทัดที่เรียก Report.add + ค่าที่ส่งมา (None = หาไม่ได้)"""
    table, by_site, sites = cases()
    candidates = by_site.get((sites.get(line), rule_id, kind), [])
    if len(candidates) <= 1:
        return candidates[0] if candidates else None

    def score(info):
        return sum(any(p.match(str(v)) for p in info["patterns"].get(field, ()))
                   for field, v in values.items() if v is not None)
    return max(candidates, key=score)


def case_of_issue(issue):
    """รหัสกรณีของการ์ดในรายงาน ("" = หาไม่ได้) — ใช้บันทึกสถิติ "ระบบตรวจผิด" (อัปเดต 1.33)

    การ์ดที่มาจากกติกาที่เจ้าหน้าที่แก้มี rule_case อยู่แล้ว · การ์ดแดงอื่นหาจากบรรทัดที่เรียก (src_line ที่ Report.add ใส่ให้)
    หาไม่ได้หรือพัง = "" ไม่ทำให้การบันทึกชีทล้ม
    """
    if not isinstance(issue, dict):
        return ""
    if issue.get("rule_case"):
        return str(issue["rule_case"])
    try:
        info = _case_for(issue.get("src_line"), issue.get("rule_id"), "issue",
                         {field: issue.get(field) for field in ("location", "found", "expected", "fix")})
    except Exception:                                    # noqa: BLE001 — สถิติต้องไม่ทำให้งานหลักล้ม
        return ""
    return str(info["case"]) if info else ""


def _validate_text(text, slots, what, required_slots=None):
    if not isinstance(text, str) or not text.strip():
        raise OverrideError(f"{what}: ต้องกรอกถ้อยคำ")
    if len(text) > MAX_TEXT:
        raise OverrideError(f"{what}: ยาวเกิน {MAX_TEXT} ตัวอักษร")
    if _FORBIDDEN.search(text):
        raise OverrideError(f"{what}: ห้ามใส่ HTML/สคริปต์ (เครื่องหมาย < > หรือรหัสพิเศษ)")
    used = {int(n) for n in SLOT.findall(text)}
    unknown = sorted(n for n in used if not 1 <= n <= slots)
    if unknown:
        raise OverrideError(f"{what}: ไม่มีช่องตัวแปร " + ", ".join("{%d}" % n for n in unknown))
    need = set(range(1, slots + 1)) if required_slots is None else set(required_slots)
    missing = sorted(need - used)
    if missing:
        raise OverrideError(f"{what}: ช่องตัวแปรหาย " + ", ".join("{%d}" % n for n in missing))
    return text.strip()


def _validate_note(note):
    note = (note or "").strip() if isinstance(note, str) or note is None else ""
    if not note:
        raise OverrideError("ต้องกรอกเหตุผลของการเปลี่ยน")
    if len(note) > MAX_NOTE or _FORBIDDEN.search(note):
        raise OverrideError(f"เหตุผลต้องไม่เกิน {MAX_NOTE} ตัวอักษรและไม่มี HTML")
    return note


def validate_entry(case, entry):
    """ค่าที่แก้ของหนึ่งกรณี → ค่าที่ผ่านการตรวจแล้ว (ใช้ทั้งตอนบันทึก นำเข้า และตอนอ่านไฟล์)"""
    info = case_table().get(case)
    if info is None:
        raise OverrideError(f"ไม่มีกรณี {case} ในระบบรุ่นนี้")
    if not isinstance(entry, dict):
        raise OverrideError(f"{case}: รูปแบบไม่ถูกต้อง")
    clean = {"rule_id": info["rule_id"], "kind": info["kind"], "fingerprint": info["fingerprint"]}
    if "zone" in entry:
        if info["kind"] != "issue" or entry["zone"] not in ZONES:
            raise OverrideError(f"{case}: สีต้องเป็น RED / ORANGE / YELLOW")
        clean["zone"] = entry["zone"]
    if "enabled" in entry:
        if not isinstance(entry["enabled"], bool):
            raise OverrideError(f"{case}: เปิด/ปิด ต้องเป็นจริง/เท็จ")
        clean["enabled"] = entry["enabled"]
    wording = entry.get("wording") or {}
    if wording and info["kind"] != "issue":
        raise OverrideError(f"{case}: ข้อที่ให้เจ้าหน้าที่ตรวจแก้ได้เฉพาะเปิด/ปิด")
    if not isinstance(wording, dict):
        raise OverrideError(f"{case}: รูปแบบถ้อยคำไม่ถูกต้อง")
    out = {}
    for field, variants in wording.items():
        if field not in FIELDS or not isinstance(variants, dict):
            raise OverrideError(f"{case}: แก้ได้เฉพาะ ที่พบ / ที่ควรเป็น / วิธีแก้")
        known = {v["key"]: v for v in info["variants"].get(field, ())}
        for key, value in variants.items():
            variant = known.get(key)
            if variant is None:
                raise OverrideError(f"{case}: ไม่มีถ้อยคำตั้งต้น \"{key}\" ในระบบรุ่นนี้")
            if not isinstance(value, dict):
                raise OverrideError(f"{case}: รูปแบบถ้อยคำไม่ถูกต้อง")
            th = _validate_text(value.get("th"), variant["slots"], f"{case} ({field}) ไทย")
            en_need = {int(n) for n in SLOT.findall(variant["en"])}
            en = _validate_text(value.get("en"), variant["slots"], f"{case} ({field}) อังกฤษ", en_need)
            if th == key and en == variant["en"]:
                continue                                  # เท่าค่าเริ่มต้น = ไม่ต้องเก็บ
            out.setdefault(field, {})[key] = {"th": th, "en": en}
    if out:
        clean["wording"] = out
    if "updated" in entry:
        clean["updated"] = str(entry["updated"])
    if clean.get("enabled") is True:
        del clean["enabled"]                              # เปิด = ค่าเริ่มต้น
    if clean.get("zone") and len(info["zones"]) == 1 and clean["zone"] == info["zones"][0]:
        del clean["zone"]
    return clean


def _changed(entry):
    return any(k in entry for k in ("zone", "enabled", "wording"))


def _check_document(doc, password):
    """เอกสารไฟล์กติกา → (overrides, log) · ลายเซ็น/รูปแบบผิด = OverrideError"""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT or doc.get("version") != VERSION:
        raise OverrideError("ไม่ใช่ไฟล์กติกาของระบบตรวจเล่ม (หรือรุ่นไฟล์ไม่ตรง)")
    body, signature = doc.get("body"), doc.get("signature")
    if not isinstance(body, dict) or not isinstance(signature, str):
        raise OverrideError("ไฟล์กติกาไม่ครบ")
    if not hmac.compare_digest(signature, sign(body, password)):
        raise OverrideError("ลายเซ็นของไฟล์กติกาไม่ตรง — ไฟล์ถูกแก้จากภายนอก หรือรหัสผู้ดูแลไม่ตรงกับที่ใช้บันทึก")
    overrides, log = body.get("overrides"), body.get("log")
    if not isinstance(overrides, dict) or not isinstance(log, list):
        raise OverrideError("ไฟล์กติกาไม่ครบ")
    return overrides, log


def _fill(text, values):
    return SLOT.sub(lambda m: values[int(m.group(1)) - 1] if int(m.group(1)) <= len(values) else "", text)


def _keep_kind(original, text):
    """ถ้อยคำใหม่ของ "ที่พบ" คงคุณสมบัติของ DetailText เดิม (จุดต่าง วิธีแก้เป็นข้อ ๆ ข้อชื่อเรื่อง)"""
    if type(original) is str or not isinstance(original, str):
        return text
    copy = type(original)(text, diff_tail=getattr(original, "diff_tail", ""),
                          fix_steps=getattr(original, "fix_steps", ()),
                          marks_only=getattr(original, "marks_only", False))
    for name in ("title_differs", "title_lead"):
        if hasattr(original, name):
            setattr(copy, name, getattr(original, name))
    return copy


class Store:
    """ไฟล์กติกาที่แก้ของเครื่องนี้ — status: empty / ok / no_key / tampered / broken"""

    def __init__(self, path=None):
        self.path = Path(path) if path else DEFAULT_PATH
        self.lock = threading.RLock()
        self.overrides, self.log = {}, []
        self.status, self.problem, self.dropped = "empty", "", []
        self._stamp, self._checked = None, 0.0
        self.load()

    def _file_stamp(self):
        try:
            info = self.path.stat()
        except OSError:
            return None
        return (info.st_mtime_ns, info.st_size)

    def refresh(self, every=2.0):
        """ไฟล์เปลี่ยนจากภายนอกระหว่างที่ระบบเปิดอยู่ = อ่านใหม่ (ลายเซ็นเสีย → ค่าเริ่มต้น + คำเตือน) — ดูไม่เกินทุก every วินาที"""
        now = time.monotonic()
        if now - self._checked < every:
            return
        self._checked = now
        if self._file_stamp() != self._stamp:
            self.load()

    # ---- อ่าน/เขียนไฟล์
    def load(self):
        with self.lock:
            self._stamp, self._checked = self._file_stamp(), time.monotonic()
            self.overrides, self.log, self.dropped = {}, [], []
            if not self.path.is_file():
                self.status, self.problem = ("empty" if admin_password() else "no_key"), ""
                return
            if not admin_password():
                self.status, self.problem = "no_key", "ยังไม่ได้ตั้งรหัสผู้ดูแล — ใช้ค่าเริ่มต้นทั้งหมด"
                return
            try:
                doc = json.loads(self.path.read_text(encoding="utf-8"))
                overrides, log = _check_document(doc, admin_password())
            except (OSError, ValueError) as err:
                self.status = "tampered" if isinstance(err, OverrideError) else "broken"
                self.problem = str(err) if isinstance(err, OverrideError) else "อ่านไฟล์กติกาไม่ได้"
                return
            for case, entry in overrides.items():
                try:
                    clean = validate_entry(case, entry)
                except OverrideError as err:
                    self.dropped.append(str(err))           # กรณีที่รุ่นนี้ไม่มีแล้ว — ไม่ใช้ แต่บอกบนหน้ากฎ
                    continue
                if _changed(clean):
                    self.overrides[case] = clean
            self.log = [e for e in log if isinstance(e, dict)]
            self.status, self.problem = "ok", ""

    def document(self):
        body = {"overrides": self.overrides, "log": self.log}
        return {"format": FORMAT, "version": VERSION, "body": body, "signature": sign(body, admin_password())}

    def _save(self):
        if not admin_password():
            raise OverrideError("ยังไม่ได้ตั้งรหัสผู้ดูแล")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.status in ("tampered", "broken") and self.path.is_file():
            # ไฟล์เดิมที่ลายเซ็นเสียเก็บไว้ดู ไม่ลบทิ้ง
            self.path.replace(self.path.with_name(self.path.name + f".invalid-{_now().replace(':', '')}"))
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.document(), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        self.status, self.problem = "ok", ""
        self._stamp = self._file_stamp()

    # ---- แก้ / คืนค่า / นำเข้า
    def _log(self, case, item, before, after, note, stamp):
        info = case_table().get(case, {})
        self.log.append({"at": stamp, "case": case, "rule_id": info.get("rule_id", ""),
                         "item": item, "before": before, "after": after, "note": note})

    def set_case(self, case, changes, note):
        """แทนค่าที่แก้ของกรณีนี้ทั้งชุดด้วย changes (zone / enabled / wording) แล้วบันทึกการเปลี่ยน"""
        note = _validate_note(note)
        with self.lock:
            clean = validate_entry(case, {k: v for k, v in (changes or {}).items() if k in ("zone", "enabled", "wording")})
            before = self.overrides.get(case, {})
            stamp = _now()
            diffs = _diff(case, before, clean)
            if not diffs:
                raise OverrideError("ไม่มีอะไรเปลี่ยนจากค่าปัจจุบัน")
            for item, old, new in diffs:
                self._log(case, item, old, new, note, stamp)
            if _changed(clean):
                clean["updated"] = stamp
                self.overrides[case] = clean
            else:
                self.overrides.pop(case, None)
            self._save()
            return self.overrides.get(case, {})

    def reset(self, case, note):
        """คืนค่าเริ่มต้นของกรณีเดียว (case) หรือทั้งหมด (case=None)"""
        note = _validate_note(note)
        with self.lock:
            targets = [case] if case else list(self.overrides)
            if case and case not in self.overrides:
                raise OverrideError("กรณีนี้ใช้ค่าเริ่มต้นอยู่แล้ว")
            if not targets and self.status not in ("tampered", "broken"):
                raise OverrideError("ไม่มีกรณีที่ถูกแก้")
            stamp = _now()
            for target in targets:
                for item, old, new in _diff(target, self.overrides.pop(target), {}):
                    self._log(target, item, old, new, note, stamp)
            if not targets:
                self._log("*", "reset", self.problem, "ค่าเริ่มต้น", note, stamp)
            self._save()

    def import_document(self, raw, note):
        """นำเข้าไฟล์ที่ส่งออกจากเครื่องอื่น — ลายเซ็นต้องตรง (เครื่องที่ส่งออกใช้รหัสผู้ดูแลเดียวกัน)
        main.py ตรวจรหัสผู้ดูแลที่ใส่ซ้ำก่อนเรียก (นับรวมกับการหน่วงเวลาเมื่อใส่ผิด)"""
        note = _validate_note(note)
        try:
            doc = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        except (UnicodeDecodeError, ValueError):
            raise OverrideError("ไฟล์ที่นำเข้าไม่ใช่ JSON") from None
        overrides, _log = _check_document(doc, admin_password())
        incoming = {}
        for case, entry in overrides.items():
            clean = validate_entry(case, entry)           # กรณีที่รุ่นนี้ไม่มี = ไม่นำเข้าทั้งไฟล์ บอกชื่อกรณี
            if _changed(clean):
                incoming[case] = clean
        with self.lock:
            stamp = _now()
            for case in sorted(set(self.overrides) | set(incoming)):
                for item, old, new in _diff(case, self.overrides.get(case, {}), incoming.get(case, {})):
                    self._log(case, item, old, new, f"นำเข้าไฟล์กติกา: {note}", stamp)
            self.overrides = incoming
            self._save()
            return len(incoming)

    # ---- ใช้ตอนตรวจจริง (Report.add)
    def _case_for(self, line, rule_id, kind, values):
        return _case_for(line, rule_id, kind, values)

    def active(self):
        self.refresh()
        return self.status == "ok" and bool(self.overrides)

    def adjust_issue(self, rule_id, zone, loc, found, expected, fix, line):
        """ค่าที่เจ้าหน้าที่แก้ของข้อนี้ → None = ปิดการแจ้ง · ไม่งั้น (zone, found, expected, fix, ข้อมูลเพิ่มของการ์ด)"""
        if not self.active():
            return zone, found, expected, fix, {}
        info = self._case_for(line, rule_id, "issue",
                              {"location": loc, "found": found, "expected": expected, "fix": fix})
        entry = self.overrides.get(info["case"]) if info else None
        if not entry:
            return zone, found, expected, fix, {}
        if entry.get("enabled") is False:
            return None
        zone = entry.get("zone", zone)
        values = {"found": found, "expected": expected, "fix": fix}
        english = {}
        for field, variants in (entry.get("wording") or {}).items():
            current = values[field]
            for variant in info["variants"].get(field, ()):
                new = variants.get(variant["key"])
                match = new and isinstance(current, str) and variant["pattern"].match(current)
                if not match:
                    continue
                slots = list(match.groups())
                text = _fill(new["th"], slots)
                english[text] = {"t": new["en"], "v": slots}
                values[field] = _keep_kind(current, text) if field == "found" else text
                break
        extra = {"rule_edited": date_labels(entry.get("updated")), "rule_case": info["case"]}
        if english:
            extra["en_overrides"] = english
        return zone, values["found"], values["expected"], values["fix"], extra

    def human_enabled(self, rule_id, item, why, line):
        if not self.active():
            return True
        info = self._case_for(line, rule_id, "human", {"location": item, "found": why})
        entry = self.overrides.get(info["case"]) if info else None
        return not (entry and entry.get("enabled") is False)


def _diff(case, before, after):
    """[(รายการ, ก่อน, หลัง)] — ค่าเริ่มต้นแสดงเป็น "ค่าเริ่มต้น" """
    out = []
    info = case_table().get(case, {})
    default_zone = "/".join(info.get("zones", ())) or "-"
    if before.get("zone") != after.get("zone"):
        out.append(("สี", before.get("zone") or f"ค่าเริ่มต้น ({default_zone})",
                    after.get("zone") or f"ค่าเริ่มต้น ({default_zone})"))
    if before.get("enabled", True) != after.get("enabled", True):
        label = {True: "เปิดการแจ้ง", False: "ปิดการแจ้ง"}
        out.append(("เปิด/ปิด", label[before.get("enabled", True)], label[after.get("enabled", True)]))
    for field in FIELDS:
        old_variants = (before.get("wording") or {}).get(field, {})
        new_variants = (after.get("wording") or {}).get(field, {})
        for key in sorted(set(old_variants) | set(new_variants)):
            old, new = old_variants.get(key), new_variants.get(key)
            if old != new:
                show = lambda v: f"{v['th']} | {v['en']}" if v else f"ค่าเริ่มต้น: {key}"
                out.append((field, show(old), show(new)))
    return out


ACTIVE = []


def activate(path=None):
    """เปิดใช้ไฟล์กติกาที่แก้ (main.py ตอนเปิดระบบ) — คืน Store"""
    store = Store(path or os.getenv("RULE_OVERRIDES_PATH") or DEFAULT_PATH)
    ACTIVE[:] = [store]
    import checker
    checker.RULE_OVERRIDES = store
    return store


def deactivate():
    ACTIVE[:] = []
    import checker
    checker.RULE_OVERRIDES = None


def current():
    return ACTIVE[0] if ACTIVE else None
