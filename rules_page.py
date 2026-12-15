"""หน้า "กฎและกติกาการตรวจ" (/rules · อัปเดต 1.30 เจ้าของ 15 ธ.ค. 2569 "Phase 1 only")

ทุกอย่างบนหน้าสร้างจากโค้ดที่ใช้ตรวจจริง ไม่ใช่ตารางเขียนมือที่จะเพี้ยนจากโค้ด:
  - กฎ (ชื่อ ที่มา เงื่อนไขการตรวจ) = RULE_CATALOG ใน ethesis_rules.py
  - ข้อความที่แจ้งกลับ + สี = อ่าน checker.py ด้วย ast ทุกจุดที่เรียก rep.add(...) / rep.add_human(...)
    แล้วถอด ตำแหน่ง / ที่พบ / ที่ควรเป็น / วิธีแก้ ออกมาเป็นแม่แบบ ส่วนที่เป็นค่าจากเล่ม (ชื่อเรื่อง เลขหน้า …)
    กลายเป็นช่องตัวแปร ‹…› · สีที่เขียนเป็นค่าคงที่ระดับโมดูล (DEGREE_SPACING_ZONE = rule_zone(...)) อ่านค่าจริงจากโมดูล
  - ข้อที่เจ้าหน้าที่เลือกเอง = STAFF_CHECKS (มีถ้อยคำอังกฤษของตัวเองอยู่แล้ว)
  - ข้อแดงที่ Report.add ลดเป็นส้ม (FORM.FONT_UNREADABLE) = DOWNGRADES + ค่าคงที่ของวิธีแก้ใน checker.py
ตัวอักษรอังกฤษของแม่แบบใช้ตัวแปลเดิมของหน้ารายงาน (trEN ใน report.html) — แม่แบบส่งไปพร้อม "ค่าแทน" ของแต่ละช่อง
(เลขที่ไม่ซ้ำ) ให้ตัวแปลเห็นประโยคครบเหมือนข้อความจริง แล้วหน้าเว็บเปลี่ยนค่าแทนกลับเป็นช่อง ‹…› ทั้งสองภาษา
ตอนสร้างหน้า ค่าแทนแต่ละช่องลองได้หลายรูป (เลขหน้า ช่วงหน้า รายการหนึ่ง/สองค่า) ผ่านตัวจำลอง trEN
(tools/check_i18n.py) แล้วเลือกรูปที่แปลครบ · แบบที่เกิดจากการคูณค่าของตัวแปรอิสระแล้วแปลไม่ได้ ขณะที่แบบอื่น
ของช่องเดียวกันแปลได้ = การผสมที่โค้ดสร้างไม่ได้จริง ตัดทิ้งและนับไว้ใน PRUNED (ดู _templates)
เทสต์ทั้งหมดอยู่ใน tests/test_rules_page.py
ระยะ 2 (เจ้าหน้าที่แก้กติกาเอง 1.31) ต่อได้ทันที — ทุกข้อความมีรหัสกรณีที่คงที่ "case" = <rule_id>#<ฟังก์ชัน>.<ลำดับ>
(report_call_sites: ไม่ใช่เลขบรรทัด) + "fingerprint" ของถ้อยคำไทย ไว้บอกว่าโค้ดเปลี่ยนถ้อยคำหลังเจ้าหน้าที่แก้ค่า
"""
import ast
import builtins
import functools
import hashlib
import itertools
import re
from pathlib import Path

import checker
from ethesis_rules import DEFAULT_RULE_BY_PART, RULE_CATALOG

ZONES = ("RED", "ORANGE", "YELLOW")
_MAX_VARIANTS = 12
_MAX_DEPTH = 8
_SITE_DEPTH = 2          # ตามค่าพารามิเตอร์ขึ้นไปกี่ชั้นของจุดที่เรียก
_FILLER_BASE = 9101

# rep.add(zone, part, *item, rule_id) ที่ item มาจากฟังก์ชันอื่น — ast ตามไม่ถึง จึงบอกไว้ที่นี่ว่าแถวมาจากไหน
# {ชื่อตัวแปรที่กระจาย: (ฟังก์ชันที่สร้างแถว, ฟังก์ชันย่อยที่คืน tuple (zone, ตำแหน่ง, ที่พบ, ที่ควรเป็น, วิธีแก้))}
# — ลูปเป็นแบบ `for zone, *item in แถว` จึงใช้ตัวแรกของ tuple เป็นสี ที่เหลือเป็นค่าที่กระจาย
# เทสต์ (tests/test_rules_page.py) ฟ้องถ้ามี rep.add ที่ไม่ขึ้นบนหน้าหรือได้ rule_id นอกทะเบียน
STARRED_SOURCES = {"type_item": ("doc_type_check", "item")}

# ช่องตัวแปร: ชนิด → (ป้ายไทย, ป้ายอังกฤษ) · ค่าแทนเลข/หน้า ต้องผ่านตัวแปลได้เหมือนค่าจริง
SLOT_KINDS = {
    "page": ("หน้า", "page"),
    "pages": ("หน้า (หลายหน้า)", "pages"),
    "number": ("จำนวน", "number"),
    "book": ("ข้อความในเล่ม", "text in the book"),
    "approved": ("ข้อมูลอนุมัติ", "approved data"),
    "name": ("ชื่อ", "name"),
    "place": ("ตำแหน่งในเล่ม", "place in the book"),
    "list": ("รายการ", "list"),
    "detail": ("รายละเอียด", "details"),
}
_SLOT_RULES = (
    ("page", re.compile(r"^page_ref\(")),
    ("number", re.compile(r"^len\(|^TURNITIN_LIMIT$|\+ 1$|^counts\[|^numbers\[|^_number$|^sp$")),
    ("page", re.compile(r"^span$|page_span")),
    ("pages", re.compile(r"join\(.*page_ref\(|sheets|pages_text|_join_and\(|^shown$|page_list|_pages")),
    ("page", re.compile(r"(^|_)(lab|label|labels|lbl|albl)(_en|_th)?(\[|$)|page_label|^labels\.get|_lab$")),
    ("approved", re.compile(r"^A\[|^A\.get|approved|^want|expected|_want|^abbr|degree|^form$|FORM|^student|year")),
    ("number", re.compile(r"count|^n_|^n$|^k$|^gmax|number|_limit|LIMIT|^limit|percent|^pct|^total")),
    ("name", re.compile(r"name|^cn$|^_cn$|person")),
    ("book", re.compile(r"actual|printed|seen|snippet|got|found|^text|heading|title|wrong|_word|read|^one$|^other$|^value$|^line")),
    ("place", re.compile(r"^loc$|^where|spot|section|position|^kind")),
    ("list", re.compile(r"\.join\(")),
)


def slot_kind(expr):
    for kind, pattern in _SLOT_RULES:
        if pattern.search(expr):
            return kind
    return "detail"


class _TupleElt(ast.expr):
    """ค่าตำแหน่งที่ index ของ tuple ที่ฟังก์ชันคืน (a, b = helper(...))"""
    _fields = ()

    def __init__(self, call, index, lineno):
        super().__init__()
        self.call, self.index, self.lineno = call, index, lineno


def _unpack(value, index, lineno):
    """ค่าของตัวที่ index เมื่อแตก tuple: (x, y) / (… if … else …) / helper(...) — แตกไม่ได้ = None"""
    if isinstance(value, (ast.Tuple, ast.List)):
        return value.elts[index] if index < len(value.elts) and not any(
            isinstance(e, ast.Starred) for e in value.elts) else None
    if isinstance(value, ast.IfExp):
        body, orelse = _unpack(value.body, index, lineno), _unpack(value.orelse, index, lineno)
        if body is None or orelse is None:
            return None
        node = ast.IfExp(test=value.test, body=body, orelse=orelse)
        node.lineno = lineno
        return node
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
        return _TupleElt(value, index, lineno)
    return None


class _Slot:
    __slots__ = ("expr",)

    def __init__(self, expr):
        self.expr = expr

    def __eq__(self, other):
        return isinstance(other, _Slot) and other.expr == self.expr

    def __hash__(self):
        return hash(("slot", self.expr))


def _norm(parts):
    out = []
    for p in parts:
        if isinstance(p, str):
            if not p:
                continue
            if out and isinstance(out[-1], str):
                out[-1] += p
                continue
        out.append(p)
    return tuple(out)


def _product(lists):
    combos = []
    for combo in itertools.product(*lists):
        combos.append(_norm([p for v in combo for p in v]))
        if len(combos) >= _MAX_VARIANTS:
            break
    return list(dict.fromkeys(combos))


def _strings(variants):
    return [p for v in variants for p in v if isinstance(p, str)]


class _Resolver:
    """ตามค่าของนิพจน์ใน checker.py: ข้อความคงที่ f-string การบวกข้อความ ทางเลือก if/else ตัวแปรในฟังก์ชัน
    ค่าคงที่ระดับโมดูล และฟังก์ชันช่วยที่คืนข้อความ — ที่ตามไม่ได้กลายเป็นช่องตัวแปร"""

    def __init__(self, tree, module):
        self.tree = tree
        self.module = module
        self.functions = {}
        self.parents = {}
        self.calls = {}          # ชื่อฟังก์ชัน → ทุกจุดที่เรียกด้วยชื่อตรง
        self._assigns = {}       # ฟังก์ชัน → {ชื่อ: [(บรรทัด, ค่า)]} (เฉพาะที่อยู่ในฟังก์ชันนั้นเอง ไม่รวมฟังก์ชันซ้อน)
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parents[child] = node
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions.setdefault(node.name, node)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.calls.setdefault(node.func.id, []).append(node)
        self.appends = {}        # (ฟังก์ชัน, ชื่อรายการ) → ค่าที่ .append(...) เข้าไป
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append" \
                    and isinstance(node.func.value, ast.Name) and len(node.args) == 1:
                key = (self.enclosing(node), node.func.value.id)
                self.appends.setdefault(key, []).append(node.args[0])
        for node in ast.walk(tree):
            pairs = []
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        pairs.append((target.id, node.value))
                    elif isinstance(target, ast.Tuple):
                        for i, elt in enumerate(target.elts):
                            value = _unpack(node.value, i, node.lineno)
                            if isinstance(elt, ast.Name) and value is not None:
                                pairs.append((elt.id, value))
            elif isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Add) and isinstance(node.target, ast.Name):
                # detail += " (…)" → อีกแบบหนึ่งของ detail (ต่อท้ายค่าก่อนหน้า)
                before = ast.Name(id=node.target.id, ctx=ast.Load())
                before.lineno = node.lineno
                value = ast.BinOp(left=before, op=ast.Add(), right=node.value)
                value.lineno = node.lineno
                pairs.append((node.target.id, value))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                pairs.append((node.target.id, node.value))
            if not pairs:
                continue
            table = self._assigns.setdefault(self.enclosing(node), {})
            for name, value in pairs:
                table.setdefault(name, []).append((node.lineno, value))

    def enclosing(self, node):
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return node
        return None

    def assignments(self, func, name, before_line, env=None):
        """ค่าที่กำหนดให้ชื่อนี้ก่อนบรรทัดที่ใช้ ในฟังก์ชันนี้ หรือฟังก์ชันที่ครอบอยู่ (ฟังก์ชันซ้อน)

        ชื่อที่เป็นตัวแปรของ for ที่ครอบอยู่ (env["@after"]) นับเฉพาะที่กำหนดใหม่หลังบรรทัด for
        """
        after = (env or {}).get("@after", {}).get(name, 0)
        scope = func
        while scope is not None:
            found = [value for line, value in self._assigns.get(scope, {}).get(name, ())
                     if after < line < before_line]
            if found:
                return found
            scope = self.enclosing(scope)
        return []

    def resolve(self, node, func, env=None, depth=0):
        env = env or {}
        if node is None:
            return [()]
        if depth > _MAX_DEPTH:
            return [(_Slot(ast.unparse(node)),)]
        if isinstance(node, ast.Constant):
            return [_norm(["" if node.value is None else str(node.value)])]
        if isinstance(node, ast.JoinedStr):
            # ตัวแปรเดียวกันในประโยคเดียวต้องได้ค่าเดียวกัน ("…{page_word}…{page_word}", "{lead.format(form=form)} … {form}")
            # ตัวแปรที่แตกจาก tuple ของการเรียกเดียวกัน (one, other = f(...)) ต้องมาจาก return เดียวกัน
            return self.joined(node, func, env, depth)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return _product([self.resolve(node.left, func, env, depth + 1),
                             self.resolve(node.right, func, env, depth + 1)])
        if isinstance(node, ast.BoolOp):
            out = [v for value in node.values for v in self.resolve(value, func, env, depth + 1)]
            return [v for v in dict.fromkeys(out) if v][:_MAX_VARIANTS] or [()]
        if isinstance(node, ast.IfExp):
            return list(dict.fromkeys(self.resolve(node.body, func, env, depth + 1)
                                      + self.resolve(node.orelse, func, env, depth + 1)))[:_MAX_VARIANTS]
        if isinstance(node, ast.Name):
            local = self.assignments(func, node.id, getattr(node, "lineno", 10 ** 9), env) if func else []
            if local:
                out = []
                for v in local:
                    out += self.resolve(v, func, env, depth + 1)
                return list(dict.fromkeys(out))[:_MAX_VARIANTS]
            if node.id in env:
                return env[node.id]
            value = getattr(self.module, node.id, None)
            if isinstance(value, str):
                return [_norm([value])]
            return [(_Slot(node.id),)]
        if isinstance(node, _TupleElt):
            target = self.functions.get(node.call.func.id)
            if target is None:
                return [(_Slot(f"{ast.unparse(node.call)}[{node.index}]"),)]
            bound = _bind(self, target, node.call, func, env, depth + 1)
            out = []
            for ret in ast.walk(target):
                if isinstance(ret, ast.Return) and self.enclosing(ret) is target and ret.value is not None:
                    elt = _unpack(ret.value, node.index, ret.lineno)
                    if elt is not None:
                        out += self.resolve(elt, target, bound, depth + 1)
            return [v for v in dict.fromkeys(out) if v][:_MAX_VARIANTS] or \
                [(_Slot(f"{ast.unparse(node.call)}[{node.index}]"),)]
        if isinstance(node, ast.Call):
            return self.resolve_call(node, func, env, depth)
        if isinstance(node, ast.Subscript):
            values = self.table_values(node.value, func, env)
            if values:
                return values
        return [(_Slot(ast.unparse(node)),)]

    def list_values(self, node):
        """รายการที่เป็นไปได้ของนิพจน์ list ([…], a + b, x if c else y) → [[โหนดสมาชิก]] — ไม่ใช่ list คืน None"""
        if isinstance(node, ast.List):
            return [list(node.elts)] if not any(isinstance(e, ast.Starred) for e in node.elts) else None
        if isinstance(node, ast.IfExp):
            body, orelse = self.list_values(node.body), self.list_values(node.orelse)
            return None if body is None or orelse is None else body + orelse
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.list_values(node.left), self.list_values(node.right)
            if left is None or right is None:
                return None
            return [a + b for a in left for b in right][:_MAX_VARIANTS]
        return None

    def joined(self, node, func, env, depth):
        line = getattr(node, "lineno", 10 ** 9)
        free = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                for sub in ast.walk(value.value):
                    if isinstance(sub, ast.Name) and sub.id not in free and isinstance(sub.ctx, ast.Load) \
                            and sub.id not in self.functions and not hasattr(builtins, sub.id):
                        free.append(sub.id)
        # ชื่อที่แตกจาก tuple → แถวของ return ที่ไปด้วยกัน
        unpacked = {}
        for name in free:
            local = self.assignments(func, name, line, env) if func else []
            if local and all(isinstance(v, _TupleElt) for v in local):
                unpacked[name] = local
        choices = []
        if len(unpacked) >= 2:
            calls = {}
            for name, elts in unpacked.items():
                for elt in elts:
                    calls.setdefault(id(elt.call), (elt.call, {}))[1][name] = elt
            rows = []
            for call, members in calls.values():
                if set(members) == set(unpacked):
                    rows += self.tuple_rows(call, members, func, env, depth) or []
            if rows:
                choices.append([{n: [v] for n, v in r.items()} for r in
                                {tuple(sorted(r.items(), key=lambda kv: kv[0])): r for r in rows}.values()])
                free = [n for n in free if n not in unpacked]
        # ชื่อที่มีหลายค่า → ตรึงทีละค่า (ชื่อที่มีค่าเดียวหรือเป็นช่องตัวแปร ไม่ต้องตรึง)
        for name in free:
            fake = ast.Name(id=name, ctx=ast.Load())
            fake.lineno = line
            values = [v for v in self.resolve_inner(fake, func, env, depth) if v]
            if len(values) > 1:
                choices.append([{name: [v]} for v in values])
        out = []
        for combo in itertools.product(*choices):
            fixed = dict(env)
            after = dict(env.get("@after", {}))
            for part in combo:
                fixed.update(part)
                after.update({n: line for n in part})
            fixed["@after"] = after
            lists = []
            for value in node.values:
                if isinstance(value, ast.Constant):
                    lists.append([(value.value,)])
                elif isinstance(value, ast.FormattedValue):
                    lists.append(self.resolve_inner(value.value, func, fixed, depth))
            out += _product(lists)
            if len(out) >= _MAX_VARIANTS:
                break
        return list(dict.fromkeys(out))[:_MAX_VARIANTS]

    def tuple_rows(self, call, members, func, env, depth):
        """[{ชื่อ: แบบ}] หนึ่งแถวต่อ return ของฟังก์ชันที่คืน tuple — ค่าในแถวเดียวกันไปด้วยกัน"""
        target = self.functions.get(call.func.id)
        if target is None:
            return None
        bound = _bind(self, target, call, func, env, depth + 1)
        rows = []
        for ret in ast.walk(target):
            if not (isinstance(ret, ast.Return) and self.enclosing(ret) is target and ret.value is not None):
                continue
            per_name = {}
            for name, elt in members.items():
                node = _unpack(ret.value, elt.index, ret.lineno)
                if node is None:
                    break
                per_name[name] = self.resolve(node, target, bound, depth + 1)
            else:
                names = list(per_name)
                for combo in itertools.product(*(per_name[n] for n in names)):
                    rows.append(dict(zip(names, combo)))
        return rows[:_MAX_VARIANTS] or None

    def table_values(self, node, func, env):
        """ตารางคงที่ (dict ระดับโมดูล / dict ในโค้ด) ที่ค่าเป็นข้อความ → ทุกค่าเป็นทางเลือก"""
        table = None
        if isinstance(node, ast.Name) and not (func and self.assignments(func, node.id, getattr(node, "lineno", 10 ** 9))):
            table = getattr(self.module, node.id, None)
        elif isinstance(node, ast.Dict) and all(isinstance(v, ast.Constant) for v in node.values):
            table = {i: v.value for i, v in enumerate(node.values)}
        if isinstance(table, dict) and table and all(isinstance(v, str) for v in table.values()):
            return [_norm([v]) for v in dict.fromkeys(table.values())][:_MAX_VARIANTS]
        return None

    def string_method(self, node, func, env, depth):
        """.upper() .strip() .replace(ค่าคงที่) .format(...) .get(...) บนข้อความที่รู้ค่า → ทำกับส่วนที่เป็นข้อความ"""
        method = node.func.attr
        owner = node.func.value
        if method == "get":
            values = self.table_values(owner, func, env)
            if values is None:
                return None
            if len(node.args) > 1:
                values += self.resolve(node.args[1], func, env, depth + 1)
            return list(dict.fromkeys(values))[:_MAX_VARIANTS]
        simple = {"upper": str.upper, "lower": str.lower, "strip": str.strip, "title": str.title,
                  "capitalize": str.capitalize, "rstrip": str.rstrip, "lstrip": str.lstrip}
        if method in simple and not node.args:
            base = self.resolve(owner, func, env, depth + 1)
            return [_norm([simple[method](p) if isinstance(p, str) else p for p in v]) for v in base]
        if method == "replace" and len(node.args) == 2 and all(isinstance(a, ast.Constant) for a in node.args):
            old, new = node.args[0].value, node.args[1].value
            base = self.resolve(owner, func, env, depth + 1)
            return [_norm([p.replace(old, new) if isinstance(p, str) else p for p in v]) for v in base]
        if method == "join" and isinstance(owner, ast.Constant) and len(node.args) == 1 \
                and isinstance(node.args[0], ast.Name):
            # " และ ".join(reasons) — รายการที่สร้างด้วย .append(ข้อความ) ในฟังก์ชันนี้ → แต่ละข้อเป็นทางเลือก (ข้อเดียว)
            # รายการที่เขียนเป็นนิพจน์ (missing = ([] if a else ["ภาษาไทย"]) + (…)) → ทุกรายการที่เป็นไปได้
            local = self.assignments(func, node.args[0].id, getattr(node, "lineno", 10 ** 9), env) if func else []
            lists = []
            for value in local:
                got = self.list_values(value)
                if got is None:
                    lists = None
                    break
                lists += got
            if lists:
                sep = owner.value
                out = []
                for items in lists:
                    if items:
                        out += _product([self.resolve_inner(i, func, env, depth + 1) for i in
                                         [x for pair in zip(items, [ast.Constant(sep)] * len(items)) for x in pair][:-1]])
                out = [v for v in dict.fromkeys(out) if v]
                if out:
                    return out[:_MAX_VARIANTS]
            scope, items = func, []
            while scope is not None and not items:
                items = self.appends.get((scope, node.args[0].id), [])
                scope = self.enclosing(scope)
            if not items:
                return None
            out = []
            for item in items:
                append_func = self.enclosing(item)
                for row in _loop_envs(self, item, append_func):
                    out += self.resolve_inner(item, append_func, {**env, **row} if append_func is func else row,
                                              depth + 1)
            out = [v for v in dict.fromkeys(out) if v]
            # รายการชื่อ/รหัส (ค่าจากเล่ม) ไม่ใช่ถ้อยคำ — ให้เป็นช่องตัวแปรเหมือนเดิม
            if not out or all(any(isinstance(p, _Slot) for p in v) and not any(
                    isinstance(p, str) and p.strip() for p in v) for v in out):
                return None
            return out[:_MAX_VARIANTS]
        if method == "format" and not node.args:
            out = []
            for template in self.resolve(owner, func, env, depth + 1):
                if not all(isinstance(p, str) for p in template):
                    return None
                text = "".join(template)
                pieces = re.split(r"\{(\w+)\}", text)
                lists = []
                for i, piece in enumerate(pieces):
                    if i % 2 == 0:
                        lists.append([(piece,)])
                        continue
                    kw = next((k.value for k in node.keywords if k.arg == piece), None)
                    lists.append(self.resolve_inner(kw, func, env, depth + 1) if kw is not None
                                 else [(_Slot(piece),)])
                out += _product(lists)
            return out or None
        return None

    def resolve_inner(self, node, func, env, depth):
        """ค่าใน {…} ของ f-string — ข้อความที่รู้ค่าแทนได้ · ที่เหลือเป็นช่องตัวแปร
        ค่าว่าง (ค่าตั้งต้น None/"") ไม่ใช่ข้อความจริงที่แจ้ง — ถ้ามีทางเลือกอื่นทิ้งไป ถ้ามีแต่ค่าว่างเป็นช่องตัวแปร"""
        out = self._resolve_inner(node, func, env, depth)
        kept = [v for v in out if v]
        return kept or [(_Slot(ast.unparse(node)),)]

    def _resolve_inner(self, node, func, env, depth):
        if isinstance(node, ast.Name):
            local = self.assignments(func, node.id, getattr(node, "lineno", 10 ** 9), env) if func else []
            if local:
                if all(isinstance(v, (ast.Constant, ast.JoinedStr, ast.IfExp, ast.Subscript, ast.BoolOp, _TupleElt))
                       or (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute))
                       or (isinstance(v, ast.BinOp) and isinstance(v.op, ast.Add)) for v in local):
                    return self.resolve(node, func, env, depth + 1)
                # form = committee_source_form(kind) — ฟังก์ชันในโมดูลที่คืนข้อความคงที่ → ทุกค่าที่คืนได้
                if all(isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in self.functions
                       for v in local):
                    out = self.resolve(node, func, env, depth + 1)
                    if out and not any(isinstance(p, _Slot) for v in out for p in v):
                        return out
                return [(_Slot(node.id),)]
            if node.id in env:
                return env[node.id]
            value = getattr(self.module, node.id, None)
            if isinstance(value, str):
                return [_norm([value])]
            return [(_Slot(node.id),)]
        if isinstance(node, (ast.Constant, ast.IfExp, ast.JoinedStr, ast.Subscript)):
            return self.resolve(node, func, env, depth + 1)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            done = self.string_method(node, func, env, depth)
            if done:
                return done
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in self.functions and node.func.id != "page_ref":
            return self.resolve_call(node, func, env, depth)
        return [(_Slot(ast.unparse(node)),)]

    def resolve_call(self, node, func, env, depth):
        if isinstance(node.func, ast.Attribute):
            done = self.string_method(node, func, env, depth)
            if done:
                return done
        name = node.func.id if isinstance(node.func, ast.Name) else None
        if name in ("DetailText", "str") and node.args:
            return self.resolve(node.args[0], func, env, depth + 1)
        target = self.functions.get(name) if name else None
        if target is None or name == "page_ref":
            return [(_Slot(ast.unparse(node)),)]
        bound = _bind(self, target, node, func, env, depth + 1)
        out = []
        for ret in ast.walk(target):
            if isinstance(ret, ast.Return) and ret.value is not None and self.enclosing(ret) is target:
                if isinstance(ret.value, ast.Constant) and not ret.value.value:
                    continue
                if isinstance(ret.value, ast.Tuple):
                    continue
                out += self.resolve(ret.value, target, bound, depth + 1)
        out = [v for v in dict.fromkeys(out) if v]
        return out[:_MAX_VARIANTS] or [(_Slot(ast.unparse(node)),)]


def _bind(resolver, target, call, caller, caller_env, depth=0):
    """ค่าพารามิเตอร์ของ target ตามจุดที่เรียก — ไม่ได้ส่ง = ค่าตั้งต้น · ไม่มีค่าตั้งต้น = ช่องตัวแปร"""
    params = [a.arg for a in target.args.args]
    defaults = dict(zip(params[len(params) - len(target.args.defaults):], target.args.defaults))
    env = {}
    for param, arg in zip(params, call.args):
        if isinstance(arg, ast.Starred):
            break
        env[param] = resolver.resolve(arg, caller, caller_env, depth)
    for kw in call.keywords:
        if kw.arg in params:
            env[kw.arg] = resolver.resolve(kw.value, caller, caller_env, depth)
    for param in params:
        if param not in env:
            env[param] = resolver.resolve(defaults[param], caller, caller_env, depth) \
                if param in defaults else [(_Slot(param),)]
    return env


def _zone_values(node, resolver, func, env=None):
    env = env or {}
    if isinstance(node, ast.Constant):
        return [node.value] if node.value in ZONES else []
    if isinstance(node, ast.IfExp):
        return _zone_values(node.body, resolver, func, env) + _zone_values(node.orelse, resolver, func, env)
    if isinstance(node, ast.BoolOp):
        return [z for v in node.values for z in _zone_values(v, resolver, func, env)]
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Dict):
        return [v.value for v in node.value.values if isinstance(v, ast.Constant) and v.value in ZONES]
    if isinstance(node, ast.Name):
        # กำหนดค่าใหม่ในฟังก์ชันก่อนบรรทัดนี้ ชนะค่าพารามิเตอร์ (zone = zone or SIG_LABEL_ZONE)
        local = resolver.assignments(func, node.id, node.lineno, env) if func else []
        if local:
            return [z for v in local for z in _zone_values(v, resolver, func, env)]
        if node.id in env:
            return [p for p in _strings(env[node.id]) if p in ZONES]
        value = getattr(resolver.module, node.id, None)
        return [value] if isinstance(value, str) and value in ZONES else []
    return []


def _deps(resolver, func, node):
    """ชื่อทั้งหมดที่นิพจน์นี้พึ่ง รวมตัวแปรในฟังก์ชันที่ป้อนค่าให้ทางอ้อม (detail = f"…{label}…" → label)"""
    seen, todo = set(), [node]
    while todo:
        current = todo.pop()
        for n in ast.walk(current):
            if isinstance(n, ast.Name) and n.id not in seen:
                seen.add(n.id)
                todo += resolver.assignments(func, n.id, getattr(n, "lineno", 10 ** 9)) if func else []
    return seen


def _site_envs(resolver, func, used, level=0):
    """ฟังก์ชันช่วยที่รับสี/รหัสกฎ/ชื่อช่องเป็นพารามิเตอร์ → หนึ่ง env ต่อจุดที่เรียก (ตามขึ้นไป _SITE_DEPTH ชั้น)"""
    if func is None or not used or level >= _SITE_DEPTH:
        return [{}]
    envs = []
    for node in resolver.calls.get(func.name, ()):
        caller = resolver.enclosing(node)
        caller_params = {a.arg for a in caller.args.args} if caller else set()
        args = set()
        for a in list(node.args) + [k.value for k in node.keywords]:
            args |= _deps(resolver, caller, a)
        for caller_env in _site_envs(resolver, caller, args & caller_params, level + 1):
            # จุดที่เรียกอยู่ใน for ตารางคงที่ (for nm3, aidx, albl, nlbl in name_checks) → หนึ่ง env ต่อแถว
            for row in _loop_envs(resolver, node, caller):
                envs.append(_bind(resolver, func, node, caller, {**caller_env, **row}))
    return envs or [{}]


def _loop_envs(resolver, node, func):
    """for (a, b, …) in ((…), (…)) ที่ครอบ rep.add — แต่ละแถวเป็นข้อความแยก ค่าในแถวเดียวกันไปด้วยกัน"""
    envs = [{}]
    parent = node
    while parent in resolver.parents and parent is not func:
        parent = resolver.parents[parent]
        if not (isinstance(parent, ast.For) and isinstance(parent.target, ast.Tuple)):
            continue
        table = parent.iter
        # ตารางที่กำหนดไว้หลายแบบ (if … name_checks = [...] else name_checks = [...]) → ทุกแถวของทุกแบบ
        tables = resolver.assignments(func, table.id, parent.lineno) if isinstance(table, ast.Name) else [table]
        row_nodes = []
        for table in tables:
            if isinstance(table, (ast.Tuple, ast.List)) and table.elts and all(isinstance(e, ast.Tuple) for e in table.elts):
                row_nodes += table.elts
            else:
                row_nodes = []
                break
        if not row_nodes:
            continue
        names = [e.id if isinstance(e, ast.Name) else None for e in parent.target.elts]
        after = {n: parent.lineno for n in names if n}
        row_nodes = [row for row in row_nodes if _row_allowed(resolver, node, parent, names, row)]
        rows = [{n: resolver.resolve(v, func) for n, v in zip(names, row.elts) if n} for row in row_nodes]
        envs = [{**e, **r, "@after": {**e.get("@after", {}), **after}} for e in envs for r in rows]
    return envs


def _guard_value(test, consts):
    """ค่าจริง/เท็จของเงื่อนไข if ที่รู้ได้จากค่าคงที่ของแถว (name == "…", name != "…", and/or/not) — ไม่รู้ = None"""
    if isinstance(test, ast.BoolOp):
        values = [_guard_value(v, consts) for v in test.values]
        if isinstance(test.op, ast.And):
            return False if False in values else (True if all(v is True for v in values) else None)
        return True if True in values else (False if all(v is False for v in values) else None)
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        value = _guard_value(test.operand, consts)
        return None if value is None else not value
    if (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], (ast.Eq, ast.NotEq))
            and isinstance(test.left, ast.Name) and test.left.id in consts
            and isinstance(test.comparators[0], ast.Constant)):
        same = consts[test.left.id] == test.comparators[0].value
        return same if isinstance(test.ops[0], ast.Eq) else not same
    return None


def _row_allowed(resolver, node, loop, names, row):
    """แถวของ for ที่ rep.add อยู่ใต้ if ที่ขัดกับค่าในแถว (if gname == "กิตติกรรมประกาศ": …) = แถวที่ไม่มีทางแจ้ง"""
    consts = {n: v.value for n, v in zip(names, row.elts) if n and isinstance(v, ast.Constant)}
    child = node
    while child in resolver.parents and child is not loop:
        parent = resolver.parents[child]
        if isinstance(parent, ast.If):
            value = _guard_value(parent.test, consts)
            in_body = child in parent.body
            if value is not None and value != in_body:
                return False
        child = parent
    return True


def _arg(call, index, name):
    if len(call.args) > index and not any(isinstance(a, ast.Starred) for a in call.args[:index + 1]):
        return call.args[index]
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _tuple_sources(resolver, name, func, line):
    """แถว (tuple) ที่ตัวแปร name กระจายออก → [(ค่าในแถว, ฟังก์ชันที่ใช้อ่านค่า, env)]"""
    if name in STARRED_SOURCES:
        outer_name, inner_name = STARRED_SOURCES[name]
        outer = resolver.functions[outer_name]
        inner = next(n for n in ast.walk(outer) if isinstance(n, ast.FunctionDef) and n.name == inner_name)
        rows = []
        for site in resolver.calls.get(inner_name, ()):
            env = _bind(resolver, inner, site, outer, {})
            rows += [(("zone",) + tuple(ret.value.elts), inner, env) for ret in ast.walk(inner)
                     if isinstance(ret, ast.Return) and isinstance(ret.value, ast.Tuple)
                     and resolver.enclosing(ret) is inner]
        return rows
    rows = []
    for value in resolver.assignments(func, name, line):
        if isinstance(value, ast.Tuple):
            rows.append((value.elts, func, {}))
        elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in resolver.functions:
            target = resolver.functions[value.func.id]
            env = _bind(resolver, target, value, func, {})
            rows += [(ret.value.elts, target, env) for ret in ast.walk(target)
                     if isinstance(ret, ast.Return) and isinstance(ret.value, ast.Tuple)
                     and resolver.enclosing(ret) is target]
    return rows


def _starred_rows(resolver, call, func):
    """rep.add(…, *item, …) → [[(ค่า, ฟังก์ชัน, env) ของแต่ละอาร์กิวเมนต์ตามตำแหน่ง]] · อ่านไม่ได้ = None"""
    star = next(a for a in call.args if isinstance(a, ast.Starred))
    if not isinstance(star.value, ast.Name):
        return None
    head = call.args[:call.args.index(star)]
    tail = call.args[call.args.index(star) + 1:]
    out = []
    for elts, where, env in _tuple_sources(resolver, star.value.id, func, call.lineno):
        row_head = [(a, func, {}) for a in head]
        if elts and elts[0] == "zone":          # STARRED_SOURCES: สีมาจากตัวแรกของแถว
            row_head[0] = (elts[1], where, env)
            elts = elts[2:]
        out.append(row_head + [(e, where, env) for e in elts] + [(a, func, {}) for a in tail])
    return out or None


def _filler_choices(expr, token):
    """ค่าแทนที่ลองได้ของช่องตัวแปร (ตัวแรก = ค่าตั้งต้น) — ให้ตัวแปลเห็นรูปเดียวกับค่าจริง

    เลขหน้า = "หน้า N" · ช่วงหน้า = "หน้า N - N" · รายการที่ต่อด้วย join = หนึ่งหรือสองค่า
    (ตัวแปลบางข้อจับเฉพาะรูป "ก" หรือ "ข" ตามภาษาของหน้า) · ค่าในเครื่องหมายคำพูด
    """
    if expr.startswith("page_ref("):
        return [f"หน้า {token}"]
    if re.match(r"^(span\b|page_span_text\()", expr):
        return [f"หน้า {token} - {token}", f"หน้า {token}"]
    item = f'"{token}"' if ("'\"'" in expr or "f'\"{" in expr) else token
    joined = re.match(r"^(['\"])(.*?)\1\.join\(", expr)
    if joined:
        sep = joined.group(2)
        return [item, f"{item}{sep}{item}"]
    if expr.startswith("_join_and("):
        return [token, f"{token} และ {token}", f"{token}, {token} และ {token}"]
    return [item] if item != token else [token, f'"{token}"']


_TRANSLATOR = []


def _translator():
    """ตัวจำลอง trEN() ของหน้ารายงาน (tools/check_i18n.py) — None ถ้าไม่มีไฟล์นี้"""
    if not _TRANSLATOR:
        try:
            from tools import check_i18n
            _block, pairs = check_i18n.load_tr()
            _TRANSLATOR.append((check_i18n, pairs))
        except (ImportError, OSError, ValueError):
            _TRANSLATOR.append(None)
    return _TRANSLATOR[0]


def _en_score(text, tokens):
    """(คำไทยที่ยังไม่แปล, ช่องตัวแปรที่หายจากคำแปล) — (0, 0) = แปลครบ"""
    tr = _translator()
    if tr is None:
        return (0, 0)
    module, pairs = tr
    en = module.tr_en(text, pairs)
    left = sum(1 for p in module.translation_problems(text, en) if p.startswith("ยังไม่แปล"))
    return (left, sum(1 for tok in tokens if tok not in en))


# ข้อความที่ตัดทิ้งเพราะเป็นการผสมค่าที่โค้ดไม่มีทางสร้าง (ดู _templates) — เก็บไว้ให้เทสต์/รายงานนับ
PRUNED = []


def _templates(variants, where=""):
    """แม่แบบหนึ่งช่อง (ที่พบ/ที่ควรเป็น/…) → [{"text": ข้อความไทยพร้อมค่าแทน, "slots": [...]}]

    ทางเลือกของข้อความมาจากการคูณค่าของตัวแปรที่อิสระต่อกัน บางแบบโค้ดไม่มีทางสร้างจริง
    (เช่น "เลขหน้าส่วนนำของเล่มภาษาอังกฤษต้องเป็นพยัญชนะไทย") แบบที่ตัวแปลรายงานแปลไม่ได้
    ขณะที่แบบอื่นของช่องเดียวกันแปลได้ จึงถือเป็นการผสมที่ไม่มีจริงและตัดทิ้ง (นับไว้ใน PRUNED)
    ถ้าไม่มีแบบไหนแปลได้เลย เก็บไว้ทั้งหมด — เทสต์จะจับว่าข้อความนั้นยังไม่มีคำแปล
    """
    out = []
    for variant in variants:
        if not variant:
            continue
        pieces, slots, n = [], [], 0
        for part in variant:
            if isinstance(part, str):
                pieces.append(part)
                continue
            n += 1
            token = str(_FILLER_BASE + n - 1)
            kind = slot_kind(part.expr)
            label_th, label_en = SLOT_KINDS[kind]
            slots.append({"token": token, "kind": kind, "th": label_th, "en": label_en, "expr": part.expr,
                          "choices": _filler_choices(part.expr, token)})
            pieces.append(len(slots) - 1)
        best = None
        for combo in itertools.islice(itertools.product(*(s["choices"] for s in slots)), 64):
            text = "".join(combo[p] if isinstance(p, int) else p for p in pieces).strip()
            if not text:
                break
            score = _en_score(text, [s["token"] for s in slots])
            if best is None or score < best[0]:
                best = (score, text, combo)
            if score == (0, 0):
                break
        if best is None:
            continue
        score, text, combo = best
        for slot, filler in zip(slots, combo):
            slot["filler"] = filler
            del slot["choices"]
        out.append({"text": text, "slots": slots, "translated": score[0] == 0})
    seen, unique = set(), []
    for t in out:
        if t["text"] not in seen:
            seen.add(t["text"])
            unique.append(t)
    if any(t["translated"] for t in unique):
        PRUNED.extend({"where": where, "text": t["text"]} for t in unique if not t["translated"])
        unique = [t for t in unique if t["translated"]]
    for t in unique:
        del t["translated"]
        t["parts"] = _parts(t["text"], t["slots"])
    return unique


def _parts(text, slots):
    """ข้อความแบ่งเป็นท่อน: ["ข้อความ", 0, "ข้อความ"] — ตัวเลขคือลำดับช่องตัวแปร (หน้าเว็บวาดเป็นป้าย ‹…›)"""
    index = {s["token"]: i for i, s in enumerate(slots)}
    if not index:
        return [text]
    return [index.get(piece, piece) for piece in re.split("(%s)" % "|".join(index), text) if piece]


def _section(location, part, rule_id):
    """ส่วนของเล่มตามกติกาเดียวกับรายงาน — ตัดค่าแทนของช่องตัวแปรออกก่อน (เลข 9101 ไม่ใช่เลขหน้าจริง)"""
    sample = location[0]["text"] if location else ""
    for slot in (location[0]["slots"] if location else ()):
        sample = sample.replace(slot["filler"], "")
    return checker.summary_section({"location": sample, "part": part, "rule_id": rule_id})


def extract(source=None):
    """ทุกข้อความที่ checker.py แจ้งได้ → [{rule_id, zones, kind, section, location, found, expected, fix, line}]"""
    source = source if source is not None else Path(checker.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    resolver = _Resolver(tree, checker)
    messages = []

    sites = report_call_sites(tree)

    def emit(line, zones, rule_ids, part, fields, kind="issue"):
        for rule_id in dict.fromkeys(rule_ids):
            location = _templates(fields.get("location", [()]), f"{rule_id}:{line}:location")
            messages.append({
                "line": line, "site": sites[line], "kind": kind, "rule_id": rule_id, "zones": list(dict.fromkeys(zones)),
                "part": part, "section": _section(location, part, rule_id), "location": location,
                **{key: _templates(fields.get(key, [()]), f"{rule_id}:{line}:{key}")
                   for key in ("found", "expected", "fix")},
            })

    for node in ast.walk(tree):
        if not _is_report_call(node):
            continue
        func = resolver.enclosing(node)
        params = {a.arg for a in func.args.args} if func else set()
        used = _deps(resolver, func, node) & params
        envs = [{**e, **row} for e in _site_envs(resolver, func, used) for row in _loop_envs(resolver, node, func)]
        if node.func.attr == "add_human":
            for env in envs:
                rid = _arg(node, 2, "rule_id")
                rule_ids = _strings(resolver.resolve(rid, func, env)) if rid is not None else ["FRONT.APPROVAL"]
                emit(node.lineno, [], rule_ids, "", {
                    "location": resolver.resolve(_arg(node, 0, "item"), func, env),
                    "found": resolver.resolve(_arg(node, 1, "why"), func, env)}, kind="human")
            continue
        if any(isinstance(a, ast.Starred) for a in node.args):
            rows = _starred_rows(resolver, node, func)
            if not rows:
                emit(node.lineno, [], ["?"], "", {})
                continue
            for args in rows:
                def value(index, args=args):
                    return resolver.resolve(args[index][0], args[index][1], args[index][2]) \
                        if index < len(args) else [()]
                zone_node, zone_func, zone_env = args[0]
                rule_ids = _strings(value(6)) if len(args) > 6 else \
                    [DEFAULT_RULE_BY_PART.get(p, "FORM.REQUIRED") for p in _strings(value(1))]
                fields = {key: value(index) for key, index in (("location", 2), ("found", 3), ("expected", 4), ("fix", 5))}
                emit(node.lineno, _zone_values(zone_node, resolver, zone_func, zone_env), rule_ids,
                     (_strings(value(1)) or [""])[0], fields)
            continue
        for env in envs:
            zone_node, part_node = _arg(node, 0, "zone"), _arg(node, 1, "part")
            zones = _zone_values(zone_node, resolver, func, env)
            parts = _strings(resolver.resolve(part_node, func, env))
            rid_node = _arg(node, 6, "rule_id")
            rule_ids = _strings(resolver.resolve(rid_node, func, env)) if rid_node is not None \
                else [DEFAULT_RULE_BY_PART.get(p, "FORM.REQUIRED") for p in (parts or ["?"])]
            fields = {key: resolver.resolve(_arg(node, index, key), func, env)
                      for key, index in (("location", 2), ("found", 3), ("expected", 4), ("fix", 5))}
            emit(node.lineno, zones, rule_ids, parts[0] if parts else "", fields)
    return _assign_cases(_merge(messages))


def _is_report_call(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "rep"
            and node.func.attr in ("add", "add_human"))


def report_call_sites(tree=None):
    """เลขบรรทัดของทุก rep.add / rep.add_human → รหัสจุดเรียกที่คงที่ "<ฟังก์ชัน>.<ลำดับในฟังก์ชัน>"

    ไม่ใช้เลขบรรทัดเป็นรหัส — แก้โค้ดส่วนอื่นของไฟล์แล้วบรรทัดเลื่อน แต่รหัสไม่เปลี่ยน (ระยะ 2 ผูกค่าที่เจ้าหน้าที่แก้
    กับรหัสนี้ แล้วตอนตรวจจริงหารหัสจากบรรทัดของผู้เรียก Report.add ด้วยตารางนี้)"""
    if tree is None:
        tree = ast.parse(Path(checker.__file__).read_text(encoding="utf-8"))
    sites, seen = {}, {}

    def visit(node, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                visit(child, child.name if owner == "<module>" else f"{owner}.{child.name}")
                continue
            if isinstance(child, ast.ClassDef):
                visit(child, child.name)
                continue
            if _is_report_call(child):
                seen[owner] = seen.get(owner, 0) + 1
                sites[child.lineno] = f"{owner}.{seen[owner]}"
            visit(child, owner)
    visit(tree, "<module>")
    return sites


def _fingerprint(message):
    """ลายนิ้วมือถ้อยคำไทยของข้อความ — ระยะ 2 ใช้บอกว่าโค้ดเปลี่ยนถ้อยคำไปแล้วหลังเจ้าหน้าที่แก้ค่า"""
    text = "\x1f".join(t["text"] for k in ("location", "found", "expected", "fix") for t in message.get(k, ()))
    return hashlib.sha1(f"{message['kind']}\x1e{text}".encode("utf-8")).hexdigest()[:10]


def _assign_cases(messages):
    """รหัสกรณีที่คงที่ของแต่ละข้อความ: <rule_id>#<จุดเรียกแรก>[~ลำดับแบบ] — ไม่ขึ้นกับเลขบรรทัด"""
    count = {}
    for m in messages:
        base = f"{m['rule_id']}#{m['sites'][0]}"
        count[base] = count.get(base, 0) + 1
        m["case"] = base if count[base] == 1 else f"{base}~{count[base]}"
        m["fingerprint"] = _fingerprint(m)
    return messages


def _merge(messages):
    """ข้อความเดียวกันจากหลายจุดเรียก (แม่แบบเท่ากันทุกช่อง) รวมเป็นข้อเดียว สีรวมกัน"""
    merged = {}
    for m in messages:
        key = (m["rule_id"], m["kind"], m["section"],
               *(tuple(t["text"] for t in m[k]) for k in ("location", "found", "expected", "fix")))
        if key in merged:
            merged[key]["zones"] = list(dict.fromkeys(merged[key]["zones"] + m["zones"]))
            merged[key]["lines"].append(m["line"])
            merged[key]["sites"].append(m["site"])
        else:
            merged[key] = {**m, "lines": [m["line"]], "sites": [m["site"]]}
    for m in merged.values():
        m["sites"] = list(dict.fromkeys(m["sites"]))
    return list(merged.values())


def staff_messages():
    """ข้อที่เจ้าหน้าที่ตอบเองในหน้ารายงาน (STAFF_CHECKS) — ถ้อยคำอังกฤษมีในตารางอยู่แล้ว"""
    out = []
    for check in checker.STAFF_CHECKS:
        choices = [{"th": c.get("label", ""), "en": c.get("label_en", ""),
                    "text_th": c.get("text", ""), "text_en": c.get("text_en", "")} for c in check.get("choices", [])]
        out.append({"rule_id": check["rule_id"], "kind": "staff", "case": f"{check['rule_id']}#staff.{check['id']}",
                    "section": check.get("section") or "อื่น ๆ",
                    "item_th": check.get("item", ""), "item_en": check.get("item_en", ""),
                    "why_th": check.get("why", ""), "why_en": check.get("why_en", ""), "choices": choices})
    return out


# Report.add ลดข้อแดงเป็นส้มภายใต้ FORM.FONT_UNREADABLE เมื่อยืนยันการอ่านไม่ได้ — ไม่ได้มาจาก rep.add ข้อใดข้อหนึ่ง
# จึงแสดงแยก วิธีแก้/เหตุผลดึงจากค่าคงที่ใน checker.py (ถ้อยคำเดียวกับการ์ดจริง) · เงื่อนไขเขียนตาม Report.add
DOWNGRADES = (
    ("ข้อสีแดงที่ข้อความต่างเฉพาะวรรณยุกต์ สระบน-ล่าง การันต์ หรือ ำ/า แต่ฟอนต์ของเล่มเพี้ยน "
     "หรือข้อความที่อ่านมามีร่องรอยเพี้ยน",
     "A red item whose text differs only in tone marks, upper/lower vowels, silent-letter marks or ำ/า, "
     "while the document's font is unreliable or the text read shows signs of damage",
     "MARKS_UNRELIABLE_FIX", "FONT_MARKS_REASON"),
    ("ข้อสีแดงที่ข้อความที่ยกมามีอักษรที่ไฟล์ไม่บอกว่าเป็นตัวอะไร (แสดงเป็น \ufffd)",
     "A red item whose quoted text has characters the file does not identify (shown as \ufffd)",
     "GLYPH_UNREADABLE_FIX", None),
)


def downgrade_messages():
    rule_id = "FORM.FONT_UNREADABLE"
    out = []
    for when_th, when_en, fix_name, reason_name in DOWNGRADES:
        out.append({"rule_id": rule_id, "kind": "downgrade", "case": f"{rule_id}#Report.add.{fix_name}", "zones": [checker.FONT_UNREADABLE_ZONE],
                    "section": "อื่น ๆ", "when_th": when_th, "when_en": when_en,
                    "fix": _templates([(getattr(checker, fix_name),)], f"{rule_id}:{fix_name}"),
                    "reason": _templates([(getattr(checker, reason_name),)], f"{rule_id}:{reason_name}")
                    if reason_name else []})
    return out


# ส่วนของเล่ม — ลำดับเดียวกับรายงาน (SUMMARY_SECTION_ORDER) · ชื่ออังกฤษตาม CATMAP ของ report.html
def section_order():
    return list(checker.SUMMARY_SECTION_ORDER)


@functools.lru_cache(maxsize=1)
def rules_page_data():
    """ข้อมูลทั้งหน้า (เก็บครั้งเดียวต่อโปรเซส) — ส่งเป็น JSON ให้ templates/rules.html"""
    messages = extract() + downgrade_messages() + staff_messages()
    sections = section_order()
    by_rule = {}
    for m in messages:
        by_rule.setdefault(m["rule_id"], []).append(m)
    rules = []
    for rule_id, rule in RULE_CATALOG.items():
        own = by_rule.get(rule_id, [])
        zones = [z for z in ZONES if any(z in m.get("zones", ()) for m in own)]
        if not own and rule.get("failure_zone"):
            zones = [rule["failure_zone"]]
        # กลุ่มของกฎ = ส่วนของเล่มที่ข้อความส่วนใหญ่ของกฎนี้ไปอยู่ (เสมอกัน = มาก่อนในลำดับรายงาน)
        tally = {}
        for m in own:
            tally[m["section"]] = tally.get(m["section"], 0) + 1
        order = lambda s: sections.index(s) if s in sections else len(sections)
        home = min(tally, key=lambda s: (-tally[s], order(s))) if tally else "อื่น ๆ"
        rules.append({
            "id": rule_id, "title": rule["title"], "title_en": rule.get("title_en", ""),
            "checks": rule.get("checks", ""), "checks_en": rule.get("checks_en", ""),
            "basis": rule["basis"], "references": list(rule["references"]),
            "zones": zones, "messages": own,
            "section": home, "sections": sorted(tally or {"อื่น ๆ"}, key=order),
        })
    unknown = sorted(set(by_rule) - set(RULE_CATALOG))
    return {"sections": sections, "rules": rules, "unknown_rules": unknown,
            "slot_kinds": {k: {"th": th, "en": en} for k, (th, en) in SLOT_KINDS.items()}}


def counts(data=None):
    data = data or rules_page_data()
    messages = [m for r in data["rules"] for m in r["messages"]]
    zone_count = {z: sum(z in m.get("zones", ()) for m in messages) for z in ZONES}
    return {"rules": len(data["rules"]), "messages": len(messages),
            "issue_messages": sum(m["kind"] == "issue" for m in messages),
            "human_messages": sum(m["kind"] == "human" for m in messages),
            "staff_messages": sum(m["kind"] == "staff" for m in messages),
            "downgrade_messages": sum(m["kind"] == "downgrade" for m in messages),
            "zones": zone_count, "unknown_rules": data["unknown_rules"]}
