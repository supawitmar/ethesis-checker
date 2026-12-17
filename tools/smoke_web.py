#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ไล่ใช้งานจริงผ่าน HTTP ทั้งเส้นทาง แล้วยืนยันว่าปุ่มบนหน้ารายงานยังทำงาน

ด่านที่ห้า (เจ้าหน้าที่สั่งเพิ่ม ก.ย. 2569) — สี่ด่านเดิมตรวจ "กฎ" กับ "คำแปล"
แต่ไม่มีด่านไหนกดปุ่มจริง บั๊กที่หลุดมาแล้วทั้งหมดอยู่ตรงรอยต่อระหว่างหน้าเว็บกับ
เซิร์ฟเวอร์ ซึ่งเทสต์ระดับหน่วยมองไม่เห็น

    python tools/smoke_web.py           # ใช้เล่มทดสอบเล่มแรกที่หาเจอ
    python tools/smoke_web.py 3         # ระบุเล่ม

สิ่งที่ไล่จริง
    เข้าสู่ระบบ -> อ่านไฟล์ eThesis -> สั่งตรวจ -> รอจนเสร็จ -> เปิดหน้ารายงาน
    -> กดปุ่มของเจ้าหน้าที่ผ่าน POST /summary แล้วตรวจว่าผลที่ได้ขยับตามที่กด

เล่มทดสอบเป็นวิทยานิพนธ์จริงของนักศึกษา จึงไม่อยู่ใน repo — เครื่องที่ไม่มีข้อมูล
ทดสอบจะข้ามด่านนี้พร้อมบอกวิธีเตรียม ไม่พัง (กติกาเดียวกับ regress_books.py)
"""
import json
import os
import sys
import time
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
PROJECT = CODE.parent
TESTDATA = Path(os.environ.get("ETHESIS_TEST_DIR") or (PROJECT / "test"))
BOOKS = TESTDATA / "testing"
ETHESIS = TESTDATA / "ethesis"

# รหัสผ่านของด่านนี้เท่านั้น ไม่เกี่ยวกับรหัสจริงของระบบ — ตั้งก่อน import main
os.environ.setdefault("APP_PASSWORD", "smoke-test-password")
os.environ.setdefault("MAX_UPLOAD_MB", "50")
sys.path.insert(0, str(CODE))
os.chdir(CODE)


def available_books():
    return [p.stem for p in sorted(BOOKS.glob("*.pdf"))
            if (ETHESIS / f"{p.stem}.pdf").exists()] if BOOKS.exists() else []


def check(label, ok, detail=""):
    print(f"   {'ผ่าน ' if ok else 'ตก   '} {label}" + (f" — {detail}" if detail else ""))
    return ok


def main():
    wanted = next((a for a in sys.argv[1:] if a.isdigit()), None)
    books = available_books()
    if not books:
        print("ข้ามด่านนี้ — ไม่มีเล่มทดสอบในเครื่องนี้")
        print(f"  มองหาที่: {BOOKS}  และ  {ETHESIS}")
        print("  เล่มทดสอบเป็นวิทยานิพนธ์จริงของนักศึกษา จึงไม่อยู่ใน repo")
        return 0
    book = wanted if wanted in books else books[0]

    from fastapi.testclient import TestClient          # noqa: E402
    import main as app_main                            # noqa: E402
    import ethesis_import                              # noqa: E402

    client = TestClient(app_main.app, raise_server_exceptions=False)
    passed = []
    print(f"ไล่เส้นทางการใช้งานจริงด้วยเล่มทดสอบ {book}")

    login = client.post("/login",
                        data={"password": os.environ["APP_PASSWORD"], "next": "/"},
                        follow_redirects=False)
    passed.append(check("เข้าสู่ระบบ", login.status_code == 303, str(login.status_code)))

    # ---- หน้ากฎและกติกาการตรวจ (อัปเดต 1.30) — ต้องเข้าสู่ระบบ · เปิดได้ · มีทุก rule_id ----
    from ethesis_rules import RULE_CATALOG             # noqa: E402
    anonymous = TestClient(app_main.app, raise_server_exceptions=False).get("/rules", follow_redirects=False)
    passed.append(check("หน้ากฎต้องเข้าสู่ระบบก่อน", anonymous.status_code == 303
                        and "/login" in anonymous.headers.get("location", ""), str(anonymous.status_code)))
    rules = client.get("/rules")
    passed.append(check("เปิดหน้ากฎและกติกาการตรวจได้", rules.status_code == 200, str(rules.status_code)))
    missing = [rule_id for rule_id in RULE_CATALOG if f'data-rule="{rule_id}"' not in rules.text]
    passed.append(check("หน้ากฎมีทุก rule_id", not missing, ", ".join(missing)))

    eth = ETHESIS / f"{book}.pdf"
    with open(eth, "rb") as fh:
        parsed = client.post("/parse-ethesis",
                             files={"pdf": (eth.name, fh, "application/pdf")})
    passed.append(check("อ่านไฟล์ eThesis", parsed.status_code == 200,
                        str(parsed.status_code)))
    fields = parsed.json().get("data") or {}
    passed.append(check("ได้ชื่อนักศึกษาจากไฟล์ eThesis", bool(fields.get("student_name")),
                        str(fields.get("student_name"))))

    real = ethesis_import.parse_ethesis_pdf(str(eth))
    form = {k: ("" if v is None else str(v)) for k, v in fields.items()
            if not isinstance(v, (dict, list))}
    form["committees_json"] = json.dumps(fields.get("committees") or {},
                                         ensure_ascii=False)
    form["doc_type"] = real.get("doc_type") or "THESIS"
    form["program_language"] = real.get("program_language") or "thai_english"
    form["format"] = str(fields.get("format") or "1")
    form["chapters_mode"] = "strict"
    # วันดำเนินการ: ไม่กรอก = ระบบไม่ตรวจ (เจ้าหน้าที่สั่ง ก.ย. 2569)
    form["queue_date"] = "2026-09-20"
    form["checked_date"] = "2026-09-24"
    # อัปเดต 1.4: วันที่ส่งเข้าระบบ (คิดค่าปรับ) + ไฟล์ Turnitin บังคับทั้งคู่
    form["submitted_date"] = "2026-09-15"
    sys.path.insert(0, str(CODE / "tests"))
    from test_web import make_pdf          # PDF เล็ก ๆ ที่มีบรรทัด Overall Similarity
    turnitin = {"turnitin": ("turnitin.pdf", make_pdf("31% Overall Similarity"), "application/pdf")}

    with open(BOOKS / f"{book}.pdf", "rb") as fh:
        started = client.post("/check", data=form,
                              files={"pdf": (f"{book}.pdf", fh, "application/pdf"), **turnitin})
    passed.append(check("สั่งตรวจ", started.status_code == 200, str(started.status_code)))
    job = started.json().get("job_id")
    passed.append(check("ได้รหัสงาน", bool(job)))
    if not job:
        return 1

    # ---- ขั้นที่ 1: ตรวจหน้าลงนาม ค่าปรับ และ Turnitin ก่อนหน้าผลตรวจ (อัปเดต 1.4) ----
    early = client.get(f"/result/{job}", follow_redirects=False)
    passed.append(check("หน้าผลตรวจรอให้ตรวจหน้าลงนามก่อน", early.status_code == 303,
                        str(early.status_code)))
    pre = client.get(f"/precheck/{job}")
    passed.append(check("เปิดหน้าตรวจหน้าลงนามได้", pre.status_code == 200, str(pre.status_code)))
    passed.append(check("หน้าตรวจหน้าลงนามมีภาพหน้าลงนาม 2 หน้า",
                        pre.text.count(f'src="/precheck/{job}/page/') == 2))
    # ช่องดูภาพช่องเดียว กดสลับหน้า (เจ้าของสั่ง 20 ต.ค. 2569) — แสดงหน้าแรก อีกหน้าซ่อนรอไว้
    passed.append(check("ช่องดูภาพหน้าลงนามช่องเดียวมีปุ่มสลับ 2 หน้า",
                        pre.text.count('role="tab"') == 2 and 'id="sig-page-1" role="tabpanel"' in pre.text
                        and 'aria-labelledby="sig-tab-1" hidden' in pre.text))
    image = client.get(f"/precheck/{job}/page/0.png")
    passed.append(check("ภาพหน้าลงนามเป็น PNG",
                        image.status_code == 200 and image.content[:4] == b"\x89PNG",
                        str(image.status_code)))
    passed.append(check("หน้าตรวจหน้าลงนามบอกค่า Turnitin เกินเกณฑ์",
                        "31%" in pre.text and "เกินเกณฑ์" in pre.text))
    # ---- ถอยกลับไปแก้ไข (อัปเดต 1.13) — ทิ้งงานเดิม แบบฟอร์มได้ค่าเดิม ส่งใหม่ด้วยไฟล์เดิมโดยไม่แนบใหม่ ----
    passed.append(check("หน้าตรวจหน้าลงนามมีปุ่มถอยกลับไปแก้ไข 2 ที่", pre.text.count("data-back>") == 2))
    back = client.post(f"/precheck/{job}/back")
    url = (back.json() if back.status_code == 200 else {}).get("url", "")
    passed.append(check("ถอยกลับไปแก้ไขได้", url.startswith("/?restore="), str(back.status_code)))
    restored = client.get(url) if url else None
    passed.append(check("แบบฟอร์มได้ค่าและไฟล์เดิมกลับมา",
                        restored is not None and f'"name": "{book}.pdf"' in restored.text
                        and json.dumps(form.get("student_id", "")) in restored.text))
    passed.append(check("ลิงก์งานเดิมบอกว่ายกเลิกแล้ว", client.get(f"/precheck/{job}").status_code == 410))
    again = client.post("/check", data={**form, "restore_token": url.split("=", 1)[-1]})
    job = (again.json() if again.status_code == 200 else {}).get("job_id")
    passed.append(check("ส่งใหม่ด้วยไฟล์เดิมได้งานใหม่", bool(job), str(again.status_code)))
    if not job:
        return 1
    # อัปเดต 1.5: ติ้กว่ารายชื่อคณะกรรมการสอบ (บฑ.2) ไม่ถูกต้อง = ข้อ 3
    answer = {"sections_ok": ["advisory", "exam", "program_head", "faculty_head"],
              "name_items": [3],
              "items": {"1": "pass", "2": "fail", "3": "pass", "4": "pass", "5": "pass", "6": "pass"}}
    saved = client.post(f"/precheck/{job}", json=answer)
    passed.append(check("บันทึกคำตอบหน้าลงนาม", saved.status_code == 200, saved.text[:120]))

    for _ in range(3000):
        if client.get(f"/progress/{job}").json().get("done"):
            break
        time.sleep(0.1)
    else:
        return 1 if not check("ตรวจเสร็จ", False, "หมดเวลารอ") else 0
    passed.append(check("ตรวจเสร็จ", True))

    page = client.get(f"/result/{job}")
    html = page.text
    passed.append(check("เปิดหน้ารายงานได้", page.status_code == 200,
                        str(page.status_code)))
    for box in ("stat-red", "stat-orange", "stat-yellow"):
        passed.append(check(f"หน้ารายงานมีช่องตัวเลข {box}",
                            f'<b id="{box}">' in html))
    passed.append(check("หน้ารายงานเขียนตัวเลขจากเซิร์ฟเวอร์",
                        "renderZoneCounts(data.counts)" in html))
    passed.append(check("หน้าผลตรวจได้คำตอบหน้าลงนามไปตั้งค่า",
                        '{"failed_items": [2], "name_items": [3]}' in html))
    names = client.post(f"/summary/{job}", json={
        "failed": [], "passed": [],
        "staff": ["SIGNATURE_NAMES_WRONG", "SIGNATURE_NAMES_ITEM_3"]}).json()["plain"]
    passed.append(check("ข้อรายชื่อที่ติ้กเข้าข้อความสรุป ให้ตรวจกับเอกสาร บฑ.2 (ไม่ยกรายชื่อ)",
                        "รายชื่อไม่ถูกต้องตามที่ได้รับอนุมัติใน บฑ.2" in names
                        and "กรุณาตรวจสอบรายชื่อตามเอกสาร บฑ.2" in names))
    layout = client.post(f"/summary/{job}", json={
        "failed": [], "passed": [],
        "staff": ["SIGNATURE_LAYOUT_WRONG", "SIGNATURE_LAYOUT_ITEM_2"]}).json()["plain"]
    passed.append(check("ข้อความโครงสร้างหน้าลงนามมีเฉพาะข้อที่ไม่ผ่าน",
                        "(1) หากมีคณะกรรมการเกิน 5 ท่าน" in layout
                        and "คุณวุฒิสูงสุด" not in layout and "เรียงรายชื่อคณะกรรมการ" not in layout))
    passed.append(check("ข้อความสรุปแจ้ง Turnitin เกินเกณฑ์",
                        "Overall Similarity 31% ซึ่งเกินเกณฑ์ที่กำหนด" in layout))
    passed.append(check("ปุ่มผ่านของข้อสังเกตถูกส่งไปด้วย",
                        '[data-zone="YELLOW"]' in html.split("function collectPassed()", 1)[-1][:400]))

    base = client.post(f"/summary/{job}",
                       json={"failed": [], "passed": [], "staff": []})
    passed.append(check("ปลายทางข้อความสรุปตอบกลับ", base.status_code == 200,
                        str(base.status_code)))
    body = base.json()
    passed.append(check("ส่งตัวเลขสามกล่องกลับมา", isinstance(body.get("counts"), dict),
                        str(body.get("counts"))))
    # เล่มที่ไม่ผ่านขึ้นต้นด้วย "กรุณาแก้ไขทั้งหมด N จุด" ไม่มีบรรทัดผลตรวจ (เจ้าหน้าที่สั่ง 7 ต.ค. 2569)
    first = body["plain"].split("\n")[0]
    passed.append(check("ผลตรวจตรงกับบรรทัดแรกของข้อความสรุป",
                        first.startswith("กรุณาแก้ไขทั้งหมด ") if body["verdict"] == "ไม่ผ่าน"
                        else first == "ผลการตรวจ: " + body["verdict"], first))

    pressed = client.post(f"/summary/{job}",
                          json={"failed": [], "passed": [],
                                "staff": ["SIGNATURE_LAYOUT_WRONG"]}).json()
    passed.append(check("กดปุ่มเจ้าหน้าที่แล้วถ้อยคำเข้าข้อความสรุป",
                        "ในหน้าลงนาม" in pressed["plain"]))
    passed.append(check("เล่มที่ต้องแก้ขึ้นต้นด้วย กรุณาแก้ไข ไม่มี ผลการตรวจ: ไม่ผ่าน",
                        pressed["verdict"] == "ไม่ผ่าน"
                        and pressed["plain"].startswith("กรุณาแก้ไขทั้งหมด ")
                        and "ผลการตรวจ" not in pressed["plain"],
                        pressed["plain"].split("\n")[0]))
    passed.append(check("กดปุ่มเจ้าหน้าที่แล้วตัวเลขต้องแก้เพิ่มขึ้น",
                        pressed["counts"]["RED"] > body["counts"]["RED"],
                        f'{body["counts"]["RED"]} -> {pressed["counts"]["RED"]}'))

    zones = app_main.JOBS[job]["report"]["issues_by_zone"]
    if zones.get("YELLOW"):
        ok = client.post(f"/summary/{job}",
                         json={"failed": [], "passed": ["YELLOW:0"], "staff": []}).json()
        passed.append(check("กดผ่านข้อสังเกตแล้วตัวเลขข้อสังเกตลดลง",
                            ok["counts"]["YELLOW"] < body["counts"]["YELLOW"],
                            f'{body["counts"]["YELLOW"]} -> {ok["counts"]["YELLOW"]}'))
        fail = client.post(f"/summary/{job}",
                           json={"failed": ["YELLOW:0"], "passed": [], "staff": []}).json()
        passed.append(check("กดไม่ผ่านข้อสังเกตแล้วนับเป็นต้องแก้",
                            fail["counts"]["RED"] > body["counts"]["RED"],
                            f'{body["counts"]["RED"]} -> {fail["counts"]["RED"]}'))

    # ช่องข้อมูลอนุมัติว่าง = ระบบไม่ให้กดตรวจ (เจ้าหน้าที่สั่ง ก.ย. 2569) ต้องปฏิเสธก่อน
    # สร้างงาน และบอกชื่อช่องที่ขาด ไม่ใช่ตรวจไปแล้วค่อยขึ้นการ์ดในรายงาน
    short = dict(form, title_en="")
    with open(BOOKS / f"{book}.pdf", "rb") as fh:
        refused = client.post("/check", data=short,
                              files={"pdf": (f"{book}.pdf", fh, "application/pdf"), **turnitin})
    passed.append(check("ช่องข้อมูลอนุมัติว่าง ระบบไม่ให้ตรวจ",
                        refused.status_code == 400, str(refused.status_code)))
    passed.append(check("บอกชื่อช่องที่ยังไม่ได้กรอก",
                        "ชื่อเรื่องภาษาอังกฤษ" in (refused.json().get("detail") or ""),
                        refused.json().get("detail")))

    # วันดำเนินการว่าง = ไม่ตรวจ และต้องปฏิเสธก่อนสร้างงาน เหมือนช่องข้อมูลอนุมัติ
    undated = {k: v for k, v in form.items() if k != "queue_date"}
    with open(BOOKS / f"{book}.pdf", "rb") as fh:
        refused_date = client.post("/check", data=undated,
                                   files={"pdf": (f"{book}.pdf", fh, "application/pdf"), **turnitin})
    passed.append(check("ไม่กรอกวันดำเนินการ ระบบไม่ให้ตรวจ",
                        refused_date.status_code == 400, str(refused_date.status_code)))
    passed.append(check("บอกว่าขาดวันดำเนินการ",
                        "วันดำเนินการ" in (refused_date.json().get("detail") or ""),
                        refused_date.json().get("detail")))

    gone = client.post("/summary/ไม่มีงานนี้", json={})
    passed.append(check("งานที่ไม่มีอยู่ต้องได้ 404 ไม่ใช่ 500",
                        gone.status_code == 404, str(gone.status_code)))

    print()
    if all(passed):
        print(f"ผ่านครบ {len(passed)} ข้อ")
        return 0
    print(f"ตก {passed.count(False)} ข้อ จาก {len(passed)} ข้อ")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
