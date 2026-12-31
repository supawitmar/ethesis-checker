#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-Thesis Staff Checker — standalone web app (no Claude/LLM required).
Run:  ดับเบิลคลิก เปิดระบบตรวจเล่ม.bat (หรือ uvicorn main:app --host 127.0.0.1 --port 8000)
"""
import atexit
import json
import logging
import platform
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
import os
import asyncio
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import pdfplumber
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.middleware.trustedhost import TrustedHostMiddleware

# รันเบื้องหลัง stdout/stderr เป็นไฟล์ log — ถ้าไม่ใช่ UTF-8 (Windows ภาษาอังกฤษ = cp1252) print ภาษาไทยจะ error
# เจอ 21 ต.ค. 2569 · ตัวเปิดระบบตั้ง PYTHONUTF8 ให้แล้ว นี่คือกันซ้ำเมื่อเปิดด้วยวิธีอื่น (หน้าต่าง console ไม่แตะ)
for _stream in (sys.stdout, sys.stderr):
    try:
        if not _stream.isatty():
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass

from checker import (
    STAFF_CHOICE_BY_ID,
    SIGNATURE_LAYOUT_OPTIONAL,
    SIGNATURE_LAYOUT_WRONG,
    SIGNATURE_NAMES_WRONG,
    SIGNATURE_NAME_PROBLEMS,
    SIGNATURE_NAME_PROBLEM_LABEL,
    REQUIREMENTS_TEXT,
    REQUIREMENTS_TEXT_EN,
    apply_turnitin_answer,
    late_fee,
    turnitin_answer,
    TURNITIN_LIMIT,
    turnitin_similarity,
    plain_summary,
    render_page_png,
    run_check,
    signature_layout_items,
    signature_preview,
    precheck_auto_ticks,
    signature_box_findings,
    signature_layout_auto,
    signature_tab_labels,
    sheet_row,
    SHEET_NOTE_EDITED,
    sheet_staff_pending,
    sheet_undecided,
    staff_blocks,
    false_alarm_issues,
    summary_verdict,
    zone_counts,
    FALSE_ALARM_MAX,
)
from ethesis_import import parse_ethesis_pdf, parse_mis_profile
from ethesis_rules import FORM_FIELD_LABELS, FRONT_MATTER_RULES, ZONE_DEFINITIONS
import false_alarm_log
import release_check
import rule_overrides
import rules_page

BASE = Path(__file__).parent
app = FastAPI(title="E-Thesis Staff Checker")

STATIC_DIR = BASE / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


class QuietFontBBoxWarning(logging.Filter):
    """ปิดคำเตือนของ pdfminer ข้อเดียว: "Could not get FontBBox from font descriptor…" (อัปเดต 2.5)

    pdfminer 20260107 (มากับ pdfplumber 0.11.11 รุ่น 2.4.3) เตือนทุกครั้งที่ฟอนต์ในเล่มไม่มีกรอบตัวอักษรที่อ่านได้
    บางเล่มขึ้นหลายร้อยบรรทัดจน log ของเซิร์ฟเวอร์อ่านไม่ออก · ผลตรวจไม่เปลี่ยน (เทียบ 101 เล่ม รุ่น 2.4.3)
    ปิดเฉพาะข้อความนี้ คำเตือนอื่นของ pdfminer ยังขึ้นตามเดิม
    """
    def filter(self, record):
        return not str(record.msg).startswith("Could not get FontBBox from font descriptor")


logging.getLogger("pdfminer.pdffont").addFilter(QuietFontBBoxWarning())


# เวอร์ชันของโค้ดที่ระบบกำลังรันอยู่ — โชว์ท้ายหน้าอัปโหลด/หน้ารายงานและใน /health เพื่อให้
# เห็นเองว่าระบบจริงตรงกับ commit ล่าสุดที่ push หรือยัง (2 ต.ค. 2569 รายงานบนระบบจริงยังเป็น
# โค้ดเก่าโดยไม่มีอะไรบอก จนแจ้งนักศึกษาผิดถ้อยคำ)
#
# ค่าที่แสดงมีแบบเดียวคือรหัส commit 7 ตัว (เลขฐานสิบหก) หรือ "unknown" — ไม่เอาข้อความจาก
# ตัวแปรสภาพแวดล้อมไปแสดงตรง ๆ จึงไม่มีข้อความแปลกปลอมหลุดลงหน้าเว็บหรือ JSON
# Render ใส่ RENDER_GIT_COMMIT ให้เอง · โฮสต์/Docker อื่นส่ง GIT_COMMIT เข้ามา (ดู Dockerfile)
# เครื่องที่พัฒนาไม่มีตัวแปรทั้งสอง จึงถาม git ตรง ๆ
APP_VERSION_UNKNOWN = "unknown"
_COMMIT_ENV_NAMES = ("GIT_COMMIT", "RENDER_GIT_COMMIT")
_COMMIT_HEX = re.compile(r"^[0-9a-f]{7,40}$", re.IGNORECASE)


def _resolve_app_version(environ=None, repo_dir=None):
    """รหัส commit 7 ตัวของโค้ดที่รันอยู่ — ตัวแปรสภาพแวดล้อมก่อน แล้วค่อยถาม git"""
    environ = os.environ if environ is None else environ
    for name in _COMMIT_ENV_NAMES:
        value = str(environ.get(name, "")).strip()
        if _COMMIT_HEX.match(value):
            return value[:7].lower()
    repo_dir = Path(repo_dir or BASE)
    # image Docker ไม่มี .git (.dockerignore ตัดออก) ไม่ต้องเสียเวลาเรียก git
    if (repo_dir / ".git").exists():
        try:
            run = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=repo_dir,
                                 capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            return APP_VERSION_UNKNOWN
        value = run.stdout.strip()
        if run.returncode == 0 and _COMMIT_HEX.match(value):
            return value[:7].lower()
        return APP_VERSION_UNKNOWN
    # ติดตั้งจาก ZIP: รหัส commit ที่ตัวติดตั้งอ่านจาก ZIP ของ GitHub (release_check.install_zip)
    return release_check.installed_commit(repo_dir) or APP_VERSION_UNKNOWN



# เลขอัปเดตที่เจ้าหน้าที่เห็น (เช่น "1.0") = แท็ก v<หลัก>.<รอง> ล่าสุดที่โค้ดนี้มีอยู่ — ออกรุ่นด้วย
# tools/release.py (เจ้าของขอ 9 ต.ค. 2569 ให้อัปเดตมีเลขรุ่นและวันที่) · ไม่มี git/แท็ก = "" ไม่แสดง
_RELEASE_TAG = re.compile(r"^v(\d+\.\d+(?:\.\d+)?)$")


def _resolve_app_release(repo_dir=None):
    repo_dir = Path(repo_dir or BASE)
    if not (repo_dir / ".git").exists():
        # เครื่องที่ติดตั้งจาก ZIP (ลง Git ไม่ได้ — เครื่องที่ทำงาน 16 ต.ค. 2569): รุ่นที่ตัวติดตั้งบันทึกไว้
        # หรือหัวข้อบนสุดของ CHANGELOG.md · image Docker ไม่มีทั้งสองอย่าง = "" ไม่แสดง
        return release_check.installed_release(repo_dir)
    try:
        run = subprocess.run(["git", "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*"],
                             cwd=repo_dir, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return ""
    match = _RELEASE_TAG.match(run.stdout.strip()) if run.returncode == 0 else None
    return match.group(1) if match else ""

# เวลาไทย (UTC+7 ไม่มีเวลาออมแสง) — เวลาที่ process นี้เริ่มทำงาน บอกใน /health เท่านั้น
# (เดิมขึ้นท้ายหน้าเว็บด้วย เจ้าของให้เอาออก 16 ต.ค. 2569 — ระบบเปิด/ปิดเองบ่อยจนเวลานี้ไม่มีความหมายกับเจ้าหน้าที่)
_BANGKOK = timezone(timedelta(hours=7))
APP_STARTED_AT = datetime.now(_BANGKOK)
APP_VERSION = _resolve_app_version()
APP_RELEASE = _resolve_app_release()
templates.env.globals["app_version"] = APP_VERSION
templates.env.globals["app_release"] = APP_RELEASE
# ความหมายของแต่ละสี (อัปเดต 1.31.1) — หน้ากฎกับรายงานดึงจากที่เดียว (templates/_zone_definitions.html)
templates.env.globals["zone_definitions"] = ZONE_DEFINITIONS

APP_PASSWORD = os.getenv("APP_PASSWORD", "")
SESSION_COOKIE = "ethesis_session"
SESSION_MAX_AGE = 8 * 60 * 60
# คุกกี้เข้าสู่ระบบ = "เวลาที่ออก.ค่าสุ่ม.ลายเซ็น" เซิร์ฟเวอร์ตรวจลายเซ็นและอายุเองทุกครั้ง
#
# ของเดิมเป็นค่าตายตัวค่าเดียวที่คำนวณจาก APP_PASSWORD ตรง ๆ จึงมีปัญหาสามอย่าง
#   - ทุกคนได้คุกกี้ค่าเดียวกัน และเซิร์ฟเวอร์ไม่เคยดูอายุ — 8 ชั่วโมงกับการออกจากระบบ
#     มีผลแค่ในเบราว์เซอร์ คุกกี้ที่หลุดไปใช้ได้ตลอดจนกว่าจะเปลี่ยนรหัสผ่าน
#   - เอาคุกกี้ที่หลุดไปเดารหัสผ่านแบบออฟไลน์ได้ (ลอง HMAC ทีละรหัสจนตรง)
#
# ที่ยังต้องคงไว้: ต้องไม่เก็บเซสชันไว้ในหน่วยความจำ บน Render บริการจะ sleep แล้ว cold
# start ใหม่ ถ้าเซสชันหายตามไปด้วย เจ้าหน้าที่ที่กรอกฟอร์มค้างไว้จะกด "ตรวจเล่ม" ไม่ได้
# กุญแจเซ็นจึงคำนวณได้เท่าเดิมทุกครั้งที่ process เริ่ม และเปลี่ยนรหัสผ่าน = เตะทุกคนออก
#
# กุญแจผ่าน PBKDF2 200,000 รอบ การเดารหัสผ่านจากคุกกี้ที่หลุดจึงช้าลงราวสองแสนเท่า
# ถ้าตั้ง SESSION_SECRET ไว้ด้วย (ค่าสุ่มยาว ๆ เก็บเป็น secret บน Render) จะเดาไม่ได้เลย
_SESSION_KDF_ROUNDS = 200_000


def derive_session_key(password, secret=""):
    salt = ("ethesis-session-v2:" + (secret or "")).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _SESSION_KDF_ROUNDS)


SESSION_KEY = (derive_session_key(APP_PASSWORD, os.getenv("SESSION_SECRET", ""))
               if APP_PASSWORD else secrets.token_bytes(32))


def _session_signature(payload):
    return hmac.new(SESSION_KEY, payload.encode("utf-8"), hashlib.sha256).hexdigest()


def new_session_token(now=None):
    issued = int(time.time() if now is None else now)
    payload = f"{issued}.{secrets.token_urlsafe(12)}"
    return f"{payload}.{_session_signature(payload)}"


def session_token_valid(token, now=None):
    try:
        issued_text, nonce, signature = (token or "").split(".")
        issued = int(issued_text)
    except ValueError:
        return False
    if not hmac.compare_digest(signature, _session_signature(f"{issued_text}.{nonce}")):
        return False
    age = (time.time() if now is None else now) - issued
    # เผื่อนาฬิกาเครื่องเหลื่อมกันเล็กน้อยหลัง cold start
    return -60 <= age < SESSION_MAX_AGE
# คุกกี้ต้องเป็น Secure เมื่อเสิร์ฟผ่าน HTTPS — Render ตั้งให้อัตโนมัติ ส่วน host อื่น
# ให้ตั้ง COOKIE_SECURE=1 เอง (ถ้ารันในเครื่องด้วย http ต้องเป็น 0 ไม่งั้นล็อกอินไม่ติด)
COOKIE_SECURE = (os.getenv("COOKIE_SECURE", "").lower() in ("1", "true", "yes")
                 or bool(os.getenv("RENDER")))

ZONE_LABEL = {"RED": "🔴 ไม่ผ่าน", "ORANGE": "🟠 รอยืนยัน", "YELLOW": "🟡 ข้อสังเกต"}

# ปุ่ม "บันทึกลงชีท" บนหน้ารายงาน — ยิงไปที่ Apps Script ที่ติดอยู่กับชีทบันทึกการตรวจ
# ไม่ตั้งสองค่านี้ = ปุ่มไม่ขึ้น และระบบทำงานเหมือนเดิมทุกอย่าง
# ค่าทั้งสองเป็นความลับ ห้ามส่งกลับไปให้หน้าเว็บหรือเขียนลง log
def _clean_url(value):
    """ค่าที่วางมาจากช่องตั้งค่ามักติดช่องว่าง เครื่องหมายคำพูด หรือ / ปิดท้ายมาด้วย"""
    return str(value or "").strip().strip('"\'').rstrip("/")


SHEET_WEBHOOK_URL = _clean_url(os.getenv("SHEET_WEBHOOK_URL", ""))
SHEET_WEBHOOK_TOKEN = os.getenv("SHEET_WEBHOOK_TOKEN", "").strip()
SHEET_ENABLED = bool(SHEET_WEBHOOK_URL and SHEET_WEBHOOK_TOKEN)
# Apps Script ที่ไม่ได้ถูกเรียกมานานต้องตื่นก่อน ครั้งแรกของวันจึงช้ากว่าปกติมาก
SHEET_TIMEOUT = 25


def _sheet_script_version():
    """เลขเวอร์ชันของสคริปต์ชีทที่อยู่ใน repo — เอาไว้เทียบกับที่ชีทตอบกลับมา

    Apps Script ไม่อัปเดต URL เดิมให้เอง: กด Save เฉย ๆ URL เดิมยังรันโค้ดเก่า และการกด
    "New deployment" ก็ได้ URL ใหม่ ส่วนระบบยังเรียก URL เดิม ทั้งสองกรณีหน้าตาเหมือน
    "แก้แล้วแต่ไม่มีอะไรเปลี่ยน" (เจ้าหน้าที่เจอจริง ก.ย. 2569 ตอนแก้เรื่องความสูงแถว)
    ระบบจึงเทียบให้เองตอนบันทึก แล้วเตือนบนหน้าจอ ไม่ต้องให้เปิด URL ดูเอง
    """
    try:
        text = (BASE / "tools" / "sheet_webhook.gs").read_text(encoding="utf-8")
    except Exception:                               # noqa: BLE001 — ไม่มีไฟล์ก็ไม่ต้องเตือน
        return ""
    found = re.search(r"var SCRIPT_VERSION = '([^']+)'", text)
    return found.group(1) if found else ""


SHEET_SCRIPT_VERSION = _sheet_script_version()
# ช่องวันที่บนหน้าแบบฟอร์มส่งมาเป็น yyyy-mm-dd ค.ศ. เสมอ (อัปเดต 1.6.2: หน้าเว็บให้พิมพ์ วว/ดด/ปปปป พ.ศ.
# แล้วแปลงลงช่องซ่อนชื่อเดิมก่อนส่ง — ตรงนี้จึงไม่เปลี่ยน) ค่าที่ผิดรูปแบบทิ้งไปเงียบ ๆ ดีกว่าส่งขยะไปให้ชีทตีความเอง
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _iso_date(value):
    text = str(value or "").strip()
    return text if _ISO_DATE.match(text) else ""


def _date_label(value):
    """yyyy-mm-dd ค.ศ. -> วว/ดด/ปปปป พ.ศ. สำหรับแสดงบนหัวรายงานและหน้าขั้นที่ 1 (ค่าว่างหรือผิดรูป = "")

    อัปเดต 1.6.2 (เจ้าของยืนยัน 26 ต.ค. 2569): แสดงเป็น พ.ศ. แบบเดียวกับช่องกรอกในหน้าแบบฟอร์ม (เดิมเป็น ค.ศ.)
    ใช้แสดงผลเท่านั้น — ค่าที่ส่งชีทและคิดค่าปรับใช้ _iso_date / วันที่จริงเหมือนเดิม
    """
    iso = _iso_date(value)
    if not iso:
        return ""
    year, month, day = iso.split("-")
    return f"{day}/{month}/{int(year) + 543}"

# in-memory job store — {job_id: {stage, done, error, report, pdf_name, ts}}
JOBS = {}
# ผลตรวจต้องอยู่ให้ครบวันทำงาน ไม่ใช่ครึ่งชั่วโมง — ปุ่ม "โครงสร้างหน้าลงนาม" กับ
# "ค่าปรับ" ต้องยิง /summary กลับมาที่ job เดิม เจ้าหน้าที่เปิดรายงานเล่มหนึ่งค้างไว้
# ไล่ดูทีละข้อ (เล่มร้อยกว่าหน้ามีหลายสิบข้อ) แล้วค่อยกดปุ่มตอนท้าย ของเดิมตั้งไว้
# 30 นาที พอเริ่มตรวจเล่มถัดไป job เก่าถูกลบ ปุ่มบนรายงานเล่มก่อนจึงตายเงียบ ๆ
JOB_TTL = 12 * 3600
# กันหน่วยความจำด้วย "จำนวนที่เก็บ" แทนการตั้งเวลาให้สั้น — รายงานเล่ม 140 หน้าหนัก
# 56 KB เก็บ 40 เล่มก็ราว 2 MB ซึ่งถูกกว่าการทำให้ปุ่มบนรายงานที่เปิดค้างไว้ใช้ไม่ได้
MAX_KEPT_JOBS = 40
JOBS_LOCK = threading.Lock()
DOC_TYPES = {"THESIS", "THEMATIC PAPER", "INDEPENDENT STUDY"}

# ---------- ถอยกลับไปแก้ไขจากขั้นที่ 1 (อัปเดต 1.13 เจ้าของสั่ง 26 พ.ย. 2569) ----------
# "เพิ่มปุ่ม ถอยกลับ ในหน้า ตรวจหน้าลงนาม เผื่ออัปโหลดไฟล์ผิด จะได้ถอยกลับมาแก้ไขไฟล์หรืออัปโหลดใหม่ได้"
# กดถอยกลับ = ทิ้งงานตรวจเดิม (cancelled) แล้วย้ายค่าที่กรอกกับไฟล์ที่อัปโหลดไว้มาเก็บเป็น "ฉบับร่าง" ใต้รหัสสุ่ม
# หน้าแบบฟอร์ม /?restore=<รหัส> เติมค่ากลับครบทุกช่อง ไฟล์ที่ไม่เปลี่ยนใช้ของเดิมจากฝั่งเซิร์ฟเวอร์ ส่งใหม่ = งานใหม่
# ฉบับร่างใช้ได้ครั้งเดียว (/check ที่สำเร็จรับไป) และหมดอายุพร้อมกติกาเดียวกับผลตรวจ (JOB_TTL) ไฟล์ถูกลบตาม
# เข้า "/" ตามปกติยังล้างฟอร์มเหมือนเดิมทุกอย่าง (resetCheckForm เจ้าหน้าที่สั่ง ก.ย. 2569)
DRAFTS = {}
MAX_KEPT_DRAFTS = 40
# ช่องของแบบฟอร์มที่เติมกลับ — ชื่อเดียวกับ name ในหน้า index.html (วันที่ = ช่องซ่อน yyyy-mm-dd ค.ศ.)
RESTORE_FIELDS = (
    "doc_type", "format", "program_language", "chapters_mode", "title_en", "title_th",
    "student_id", "student_name", "student_name_th", "degree_cover_en", "degree_cover_th",
    "degree_sig_en", "degree_sig_th", "degree_abbr_en", "degree_abbr_th", "exam_date", "year",
    "faculty", "program", "committees_json", "ethesis_doc_type",
    "submitted_date", "queue_date", "checked_date",
)


class JobCancelled(Exception):
    """งานตรวจถูกทิ้งเพราะเจ้าหน้าที่ถอยกลับไปแก้ไข (อัปเดต 1.13) — หยุดตรวจเบื้องหลังที่จุดรายงานความคืบหน้าถัดไป"""


def _job_cancelled(job_id):
    with JOBS_LOCK:
        return bool((JOBS.get(job_id) or {}).get("cancelled"))


def _form_state(raw):
    """สภาพของหน้าแบบฟอร์มที่ไม่ได้ใช้ตรวจ (ช่องที่เติมจากไฟล์ eThesis ชื่อไฟล์ eThesis ช่องตัวย่อที่ระบบไม่มี)

    เก็บไว้เติมกลับตอนถอยกลับไปแก้ไขเท่านั้น — ค่าผิดรูปทิ้งไป ไม่ปฏิเสธการตรวจ
    """
    try:
        data = json.loads(raw) if raw and len(raw) <= 8192 else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data:
        return {}
    names = data.get("autofilled")
    abbr = data.get("abbr_not_found")
    abbr = abbr if isinstance(abbr, dict) else {}
    state = {
        "autofilled": [n for n in names if n in RESTORE_FIELDS][:40] if isinstance(names, list) else [],
        "ethesis_name": str(data.get("ethesis_name") or "")[:200],
        "abbr_not_found": {"en": abbr.get("en") is True, "th": abbr.get("th") is True},
    }
    variants = _exam_date_variants(data.get("exam_date_variants"))
    if variants:
        state["exam_date_variants"] = variants
    return state


def _exam_date_variants(raw):
    """วันที่สอบสองรูปจากหน้า MIS (อัปเดต 1.16) — ถอยกลับมาแก้ไขแล้วเปลี่ยนภาษาหลักสูตรยังปรับรูปได้ · ผิดรูป = ไม่มี"""
    if not isinstance(raw, dict):
        return None
    out = {}
    for lang in ("thai", "english"):
        item = raw.get(lang)
        if not isinstance(item, dict):
            return None
        out[lang] = {key: str(item.get(key) or "")[:80] for key in ("exam_date", "year")
                     if isinstance(item.get(key, ""), str)}
        if len(out[lang]) != 2:
            return None
    return out


def _draft_view(token):
    """ฉบับร่างในรูปที่หน้าแบบฟอร์มใช้เติมกลับ — None ถ้าไม่มี (หมดอายุ/ใช้ไปแล้ว)"""
    with JOBS_LOCK:
        draft = DRAFTS.get(token)
        draft = dict(draft) if draft else None
    if not draft:
        return None
    files = {}
    for key, path, name in (("book", draft.get("pdf_path"), draft.get("pdf_name")),
                            ("turnitin", draft.get("turnitin_path"), (draft.get("turnitin") or {}).get("name"))):
        try:
            size = Path(path).stat().st_size if path else None
        except OSError:
            size = None
        if size is not None:
            files[key] = {"name": name or "", "size": size}
    return {"token": token, "form": draft.get("form") or {}, "state": draft.get("state") or {}, "files": files}


def _return_draft(token, draft):
    """คืนฉบับร่างที่ /check หยิบไปแล้วตรวจไม่สำเร็จ เจ้าหน้าที่จะได้แก้แล้วส่งใหม่ได้อีก"""
    if token and draft:
        with JOBS_LOCK:
            DRAFTS.setdefault(token, draft)


def _positive_env_int(name, default):
    try:
        return max(1, int(os.getenv(name, str(default))))
    except ValueError:
        return default


MAX_UPLOAD_BYTES = _positive_env_int("MAX_UPLOAD_MB", 25) * 1024 * 1024
MAX_ACTIVE_JOBS = _positive_env_int("MAX_ACTIVE_JOBS", 2)
UPLOAD_CHUNK_BYTES = 1024 * 1024
JOB_SLOTS = threading.BoundedSemaphore(MAX_ACTIVE_JOBS)

# ไฟล์รูปเล่มที่ตรวจแล้ว เก็บไว้ให้เปิดดูจากหน้ารายงาน (เจ้าหน้าที่ขอ ก.ย. 2569
# "ในหน้าสรุปผล สามารถเพิ่มให้ดูไฟล์รูปเล่มที่แนบได้ไหม") ของเดิมลบทิ้งทันทีที่ตรวจเสร็จ
#
# อายุไฟล์ผูกกับผลตรวจ — ผลตรวจถูกทิ้งเมื่อไหร่ ไฟล์ถูกลบตาม (JOB_TTL / MAX_KEPT_JOBS)
# และกันพื้นที่ดิสก์ด้วยงบรวม MAX_KEPT_BOOKS_MB: เกินงบให้ลบไฟล์ของเล่มเก่าก่อน รายงาน
# ยังเปิดได้ แค่ไม่มีปุ่มเปิดไฟล์ (ไม่ตั้งงบ เล่ม 25 MB x 40 เล่ม = 1 GB)
# แต่ละ process มีโฟลเดอร์ของตัวเอง (run-xxxx ใต้ ethesis-books) ไฟล์ชื่อขึ้นต้น "book-"
# (bug test ก.ย. 2569: เดิมทุก process ใช้โฟลเดอร์เดียวกัน แล้วตอนเริ่มลบ book-*.pdf ทิ้งทั้งหมด
# รันเทสต์ขณะเซิร์ฟเวอร์เปิดอยู่ ไฟล์ของเล่มที่เซิร์ฟเวอร์เก็บไว้หายไปด้วย วัดได้จริง 2 ใน 3 ไฟล์)
# โฟลเดอร์ของ process ที่จบไปแล้วถูกลบเมื่อเงียบเกิน ORPHAN_BOOK_SECONDS — process ที่ยังทำงาน
# แตะโฟลเดอร์ตัวเองทุกรอบของตัวกวาด (heartbeat) จึงไม่ถูกนับว่าจบ แม้จะไม่มีใครอัปโหลดเลย
# (ผลตรวจอยู่ในหน่วยความจำ restart แล้วหายหมด ไฟล์ของรอบก่อนจึงไม่มีรายงานไหนชี้ถึงแล้ว)
#
# ต้องมีตัวกวาดตามเวลาด้วย ไม่ใช่รอให้มีคนตรวจเล่มถัดไป (bug test ก.ย. 2569): เดิม
# _prune_jobs ถูกเรียกจาก /check ที่เดียว ถ้าไม่มีใครตรวจเล่มใหม่ ไฟล์วิทยานิพนธ์ที่ยังไม่
# เผยแพร่ค้างบนเซิร์ฟเวอร์และเปิดผ่าน /book ได้เกิน 12 ชั่วโมงที่บอกไว้ (บน Render แบบ
# ไม่ sleep ค้างได้เป็นวัน ๆ) — ตัวกวาดทำงานทุก BOOK_SWEEP_SECONDS และ /book กับ /result
# ทิ้งของหมดอายุก่อนตอบเสมอ
BOOKS_ROOT = Path(tempfile.gettempdir()) / "ethesis-books"
BOOKS_ROOT.mkdir(parents=True, exist_ok=True)
BOOKS_DIR = Path(tempfile.mkdtemp(prefix="run-", dir=BOOKS_ROOT))
BOOK_PREFIX = "book-"
MAX_KEPT_BOOKS_BYTES = _positive_env_int("MAX_KEPT_BOOKS_MB", 500) * 1024 * 1024
BOOK_SWEEP_SECONDS = 10 * 60
# ไฟล์ที่ไม่มีผลตรวจไหนชี้ถึง (เช่น Windows ลบไม่ได้เพราะกำลังเปิดอ่านอยู่) ลบเมื่อเก่ากว่านี้
# ต้องนานพอไม่ให้ไปโดนไฟล์ที่กำลังอัปโหลด ซึ่งยังไม่ได้ผูกกับ job จนกว่าจะอ่านเสร็จ
ORPHAN_BOOK_SECONDS = 60 * 60


def _remove_book(path):
    """ลบไฟล์รูปเล่ม — ไฟล์ที่กำลังถูกเปิดอ่านอยู่ (Windows) ลบไม่ได้ ปล่อยไว้ก่อน"""
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


def _remove_book_folder(folder):
    for path in folder.glob(f"{BOOK_PREFIX}*.pdf"):
        _remove_book(path)
    try:
        folder.rmdir()
    except OSError:
        pass


def _last_touched(folder):
    times = [folder.stat().st_mtime]
    for path in folder.iterdir():
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times)


def _heartbeat():
    """บอก process อื่นว่าโฟลเดอร์นี้ยังมีเจ้าของอยู่"""
    try:
        BOOKS_DIR.mkdir(parents=True, exist_ok=True)
        os.utime(BOOKS_DIR)
    except OSError:
        pass


def _clear_leftover_books(now=None):
    """ลบโฟลเดอร์ของ process ที่จบไปแล้ว (เงียบเกิน ORPHAN_BOOK_SECONDS) — ของตัวเองและของ
    process ที่ยังทำงานอยู่ห้ามแตะ รวมถึงไฟล์แบบเก่าที่วางตรงใต้ BOOKS_ROOT (ก่อนแยกโฟลเดอร์)"""
    now = time.time() if now is None else now
    for folder in BOOKS_ROOT.glob("run-*"):
        if folder == BOOKS_DIR or not folder.is_dir():
            continue
        try:
            if now - _last_touched(folder) <= ORPHAN_BOOK_SECONDS:
                continue
        except OSError:
            continue
        _remove_book_folder(folder)
    for path in BOOKS_ROOT.glob(f"{BOOK_PREFIX}*.pdf"):
        _remove_book(path)


def _sweep_orphan_books(referenced, now):
    """ลบไฟล์ของเราที่ไม่มีผลตรวจไหนชี้ถึงแล้ว และเก่ากว่า ORPHAN_BOOK_SECONDS"""
    for path in BOOKS_DIR.glob(f"{BOOK_PREFIX}*.pdf"):
        try:
            old = now - path.stat().st_mtime > ORPHAN_BOOK_SECONDS
        except OSError:
            continue
        if old and str(path) not in referenced:
            _remove_book(path)


def _sweep_books_forever():
    while True:
        time.sleep(BOOK_SWEEP_SECONDS)
        try:
            _heartbeat()
            _prune_jobs()
            _clear_leftover_books()
        except Exception:
            traceback.print_exc()


_clear_leftover_books()
threading.Thread(target=_sweep_books_forever, name="book-sweeper", daemon=True).start()
# ปิด process ตามปกติ (Render ส่ง SIGTERM ตอน deploy ใหม่) ลบไฟล์ของตัวเองทิ้งเลย ไม่ต้องรอ
atexit.register(_remove_book_folder, BOOKS_DIR)


def _is_authenticated(request):
    return session_token_valid(request.cookies.get(SESSION_COOKIE, ""))


def _safe_next(path):
    return path if path.startswith("/") and not path.startswith("//") else "/"


# ปลายทางที่หน้าเว็บเรียกด้วย fetch เท่านั้น (ไม่ใช่การเปิดหน้าเว็บตรง ๆ)
JSON_ENDPOINTS = ("/check", "/parse-ethesis", "/parse-mis", "/summary/", "/progress/", "/sheet/", "/update/")


def _wants_json(request):
    path = request.url.path
    if any(path == p.rstrip("/") or path.startswith(p) for p in JSON_ENDPOINTS):
        return True
    return "application/json" in request.headers.get("accept", "")


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if path in {"/health", "/login", "/local-stop", "/alive"} or path.startswith("/static/"):
        return await call_next(request)
    if not APP_PASSWORD:
        return HTMLResponse(
            "<h2>ระบบยังไม่ได้ตั้งรหัสผ่าน</h2>"
            "<p>กรุณากำหนด Environment Variable ชื่อ APP_PASSWORD แล้ว restart ระบบ</p>",
            status_code=503,
        )
    if not _is_authenticated(request):
        # คำขอที่หน้าเว็บยิงด้วย fetch (ตรวจเล่ม/อ่านไฟล์ eThesis/สรุปใหม่) ต้องได้ JSON
        # ไม่ใช่ redirect ไปหน้า login เพราะ fetch จะตาม redirect แล้วได้ HTML กลับมา
        # ทำให้ resp.json() พังเป็น "Unexpected token '<'" ซึ่งผู้ใช้อ่านไม่รู้เรื่อง
        if _wants_json(request):
            return JSONResponse(
                {"detail": "เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่", "login_required": True},
                status_code=401,
            )
        return RedirectResponse(url=f"/login?next={path}", status_code=303)
    return await call_next(request)


# ---------- ความปลอดภัยของหน้าเว็บ (อัปเดต 2.4.3 · เจ้าของสั่ง 23 ธ.ค. 2569 "ความปลอดภัยเป็น 2.4.3") ----------
# header ทุกหน้า HTML: ห้ามเว็บอื่นฝังหน้านี้ในกรอบ (กันหลอกให้กดปุ่ม) · โหลดสคริปต์/สไตล์/ฟอนต์ได้เฉพาะจากระบบนี้กับ
# Google Fonts (ฟอนต์ IBM Plex Sans Thai ทุกหน้า) · ฟอร์มส่งได้เฉพาะกลับมาที่ระบบนี้ · ปิดกล้อง ไมค์ ตำแหน่ง
# script-src / style-src ยัง 'unsafe-inline' เพราะทุกหน้ามีสคริปต์และ onclick ในหน้า (ย้ายเป็น nonce = งานแยก)
# รูปหน้าลงนาม (precheck) เสิร์ฟจาก /precheck/.../page/N.png · ไอคอน select เป็น data:image/svg+xml
CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com data:",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
))
HTML_SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
# ทุกคำตอบ (รวม JSON รูป PDF) — ไม่ให้เบราว์เซอร์เดาชนิดไฟล์เอง และไม่ส่งที่อยู่หน้าไปให้เว็บอื่น (รหัสงานอยู่ใน URL)
COMMON_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class SecurityHeadersMiddleware:
    """ใส่ security header ตอนเริ่มส่งคำตอบ (ASGI ตรง ไม่อ่านเนื้อหา ไฟล์ใหญ่ส่งแบบ stream ได้เหมือนเดิม)
    header ที่ปลายทางตั้งเองแล้วไม่ทับ · CSP / X-Frame-Options / Permissions-Policy ใส่เฉพาะ text/html — PDF ที่เปิดดูในแท็บ
    (/book) ไม่โดน CSP ของหน้าเว็บ"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                extra = dict(COMMON_SECURITY_HEADERS)
                if headers.get("content-type", "").lower().startswith("text/html"):
                    extra.update(HTML_SECURITY_HEADERS)
                for name, value in extra.items():
                    if name not in headers:
                        headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)


# ชื่อเครื่องที่ยอมรับใน Host header — กันเว็บภายนอกใช้ DNS rebinding ยิงเข้าระบบที่ 127.0.0.1
# ตั้งต้น: 127.0.0.1 และ localhost ทุกพอร์ต (ระบบในเครื่องฟัง 127.0.0.1 เท่านั้น) + "testserver" ของ TestClient ในเทสต์/smoke
# (ชื่อคำเดียวไม่มีโดเมน จดทะเบียนสาธารณะไม่ได้ จึงใช้ทำ DNS rebinding ไม่ได้)
# · บน Render รับ RENDER_EXTERNAL_HOSTNAME ที่แพลตฟอร์มใส่ให้เอง · โฮสต์อื่น / โดเมนของตัวเอง = ตั้ง ALLOWED_HOSTS
# (คั่นด้วยจุลภาคหรือช่องว่าง รองรับ *.example.org) · ไม่ต้องตั้งอะไรเพิ่มถึงจะเปิดระบบในเครื่องได้
DEFAULT_ALLOWED_HOSTS = ("127.0.0.1", "localhost", "testserver")


def allowed_hosts(env=None):
    env = os.environ if env is None else env
    hosts = list(DEFAULT_ALLOWED_HOSTS)
    for raw in re.split(r"[,\s]+", env.get("ALLOWED_HOSTS", "") or "") + [env.get("RENDER_EXTERNAL_HOSTNAME", "") or ""]:
        host = raw.strip().lower()
        host = re.sub(r"^[a-z]+://", "", host).split("/")[0]
        if host != "*" and not host.startswith("["):
            host = host.split(":")[0]          # Host header เทียบโดยไม่ดูพอร์ต
        if host and host not in hosts:
            hosts.append(host)
    return hosts


class HostCheckMiddleware(TrustedHostMiddleware):
    """Host แปลก = 400 "Invalid host header" · ยกเว้น /health (อ่านอย่างเดียว ไม่ต้องล็อกอิน) ให้ตัวอัปเดต/ตัวตรวจสุขภาพ
    ของแพลตฟอร์มเรียกได้เสมอ"""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/health":
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


# ลำดับ: ตัวที่เพิ่มทีหลังอยู่นอกสุด — ตรวจ Host ก่อนทุกอย่าง แล้วจึงใส่ header ให้คำตอบทุกแบบ (รวม redirect ไปหน้าเข้าสู่ระบบ)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(HostCheckMiddleware, allowed_hosts=allowed_hosts(), www_redirect=False)


def _pdf_readability_issue(pdf_path):
    """Return a user-facing issue when the PDF cannot support text-based checks."""
    try:
        with pdfplumber.open(pdf_path) as document:
            n_pages = len(document.pages)
            if n_pages == 0:
                return "ไฟล์ PDF ไม่มีหน้าเอกสาร"

            sample_indexes = set(range(min(5, n_pages)))
            sample_indexes.update({n_pages // 2, n_pages - 1})
            for index in sorted(sample_indexes):
                if (document.pages[index].extract_text() or "").strip():
                    return None
            return "ไฟล์ PDF เปิดได้ แต่ระบบไม่สามารถอ่านข้อความได้ อาจเป็นเอกสารสแกนหรือรูปภาพ"
    except Exception:
        return "ไฟล์ PDF เปิดอ่านไม่ได้ ไฟล์อาจเสียหายหรือมีรหัสผ่าน"


def _update_job(job_id, **values):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job:
            job.update(values)


def _get_job(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        return dict(job) if job else None


def _settle_turnitin(job_id):
    """ผลตรวจที่ใช้แสดง สรุป และลงชีท = ผลของระบบ (report_system) + คำตอบเรื่อง Turnitin จากขั้นที่ 1 (อัปเดต 1.7)

    การตรวจเบื้องหลังกับการตอบขั้นที่ 1 เสร็จก่อนหลังกันได้ทั้งสองทาง จึงเรียกจากทั้งสองที่ และทำใต้ JOBS_LOCK
    สร้างจาก report_system ทุกครั้ง ตอบขั้นที่ 1 ใหม่กี่รอบก็ไม่ซ้อนผลกัน
    """
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job or not job.get("report_system"):
            return
        answer = (job.get("precheck") or {}).get("turnitin")
        job["report"] = apply_turnitin_answer(job["report_system"], answer)


def _prune_jobs():
    """ทิ้งผลตรวจเก่า โดยเก็บ "เล่มล่าสุด" ไว้เสมอ

    ทิ้งเฉพาะงานที่ตรวจเสร็จแล้ว งานที่ยังตรวจอยู่ห้ามแตะ
    """
    now = time.time()
    remove = []
    with JOBS_LOCK:
        done = [(v["ts"], k) for k, v in JOBS.items() if v.get("done")]
        drop = {k for ts, k in done if now - ts > JOB_TTL}
        # เกินจำนวนที่เก็บได้ ให้ทิ้งของเก่าที่สุดก่อน
        keep = sorted((pair for pair in done if pair[1] not in drop), reverse=True)
        drop.update(k for _ts, k in keep[MAX_KEPT_JOBS:])
        for k in drop:
            gone = JOBS.pop(k, {})
            remove += [gone.get("pdf_path"), gone.get("turnitin_path")]
        # ไฟล์รูปเล่มรวมกันเกินงบดิสก์ ลบไฟล์ของเล่มเก่าก่อน ผลตรวจยังอยู่
        used = 0
        for _ts, k in keep[:MAX_KEPT_JOBS]:
            job = JOBS[k]
            path = job.get("pdf_path")
            if not path:
                continue
            try:
                used += Path(path).stat().st_size
            except OSError:
                job["pdf_path"] = None
                continue
            # ไฟล์ Turnitin นับรวมในงบเดียวกัน และหายไปพร้อมไฟล์เล่ม (อัปเดต 1.4)
            try:
                used += Path(job["turnitin_path"]).stat().st_size if job.get("turnitin_path") else 0
            except OSError:
                job["turnitin_path"] = None
            if used > MAX_KEPT_BOOKS_BYTES:
                remove += [path, job.get("turnitin_path")]
                job["pdf_path"] = None
                job["turnitin_path"] = None
        # ฉบับร่างที่ถอยกลับมาแก้ไข (อัปเดต 1.13) หมดอายุตามกติกาเดียวกับผลตรวจ ไฟล์ถูกลบตาม
        old_drafts = sorted(((d["ts"], k) for k, d in DRAFTS.items()), reverse=True)
        for ts, k in old_drafts:
            if now - ts > JOB_TTL or k in {key for _ts, key in old_drafts[MAX_KEPT_DRAFTS:]}:
                gone = DRAFTS.pop(k, {})
                remove += [gone.get("pdf_path"), gone.get("turnitin_path")]
        referenced = {str(Path(j[key])) for j in list(JOBS.values()) + list(DRAFTS.values())
                      for key in ("pdf_path", "turnitin_path") if j.get(key)}
    for path in remove:
        _remove_book(path)
    _sweep_orphan_books(referenced, now)


def _run_job(job_id, tmp_path, approved, chapters_mode, turnitin=None):
    turnitin_copy = (_get_job(job_id) or {}).get("turnitin_path")

    def progress(msg):
        # ถอยกลับไปแก้ไขแล้ว (อัปเดต 1.13) = หยุดตรวจที่จุดนี้ ไม่กินช่องงานตรวจต่อ
        if _job_cancelled(job_id):
            raise JobCancelled()
        _update_job(job_id, stage=msg)

    try:
        report = run_check(tmp_path, approved, chapters_mode=chapters_mode, progress=progress,
                           turnitin=turnitin)
        if _job_cancelled(job_id):
            raise JobCancelled()
        _update_job(job_id, report=report, report_system=report, stage="เสร็จสิ้น")
        _settle_turnitin(job_id)        # ตอบขั้นที่ 1 เรื่อง Turnitin ไว้ก่อนตรวจเสร็จ (อัปเดต 1.7)
    except JobCancelled:
        # ไฟล์ย้ายไปอยู่กับฉบับร่างแล้ว ห้ามลบ · ไม่เก็บผลตรวจ
        _update_job(job_id, stage="ยกเลิกแล้ว")
    except Exception:
        if _job_cancelled(job_id):
            _update_job(job_id, stage="ยกเลิกแล้ว")
            return
        tb = traceback.format_exc()
        print(f"job {job_id} failed\n{tb}", flush=True)
        # ตรวจไม่สำเร็จ = ไม่มีหน้ารายงานให้เปิดไฟล์ ไม่ต้องเก็บไว้
        _update_job(job_id, error="ระบบไม่สามารถอ่านหรือตรวจไฟล์นี้ได้", pdf_path=None,
                    turnitin_path=None)
        _remove_book(tmp_path)
        _remove_book((_get_job(job_id) or {}).get("turnitin_path") or turnitin_copy)
    finally:
        # ตรวจสำเร็จ ไฟล์อยู่ต่อให้เปิดดูจากหน้ารายงาน จนผลตรวจถูกทิ้ง (ดู _prune_jobs)
        _update_job(job_id, done=True, ts=time.time())
        JOB_SLOTS.release()


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/"):
    if APP_PASSWORD and _is_authenticated(request):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={
        "error": "",
        "configured": bool(APP_PASSWORD),
        "next_path": _safe_next(next),
    })


# จำกัดการเดารหัสผ่านหน้าเข้าสู่ระบบ (อัปเดต 2.4.3) — แนวเดียวกับรหัสผู้ดูแล (_check_admin_password)
# ผิดครบ LOGIN_FREE_TRIES ครั้ง = รอ 30 วินาที แล้วเท่าตัวทุกครั้งที่ผิดต่อ สูงสุด 15 นาที (ไม่ล็อกถาวร) · ถูก = นับใหม่
# ตรวจ "ต้องรอไหม" + เทียบรหัส + นับ ในล็อกเดียวไม่มี await คั่น — คำขอที่เข้ามาพร้อมกันนับครบทุกครั้ง
# (ของเดิมหน่วง 0.5 วินาทีต่อคำขอ ยิงพร้อมกัน 10 ครั้งเสร็จใน 0.8 วินาที) · ระหว่างรอ ไม่เทียบรหัสเลยแม้รหัสถูก
# · รหัสที่ใส่ไม่ถูกเขียน log ที่ใด · นับรวมทั้งระบบ (เครื่องเดียวใช้คนเดียว / บน Render IP ที่เห็นเป็นของ proxy)
LOGIN_FREE_TRIES = 5
LOGIN_FIRST_WAIT = 30
LOGIN_MAX_WAIT = 900
_LOGIN_FAILS = {"count": 0, "until": 0.0}
_LOGIN_LOCK = threading.Lock()


def _seconds_left(until, now):
    return max(0, int(until - now + 0.999))


def login_attempt(password, now=None):
    """(ถูกไหม, วินาทีที่ต้องรอ) — รอ > 0 ทั้งที่ถูก = ถูกบล็อกอยู่ ไม่ได้เทียบรหัส"""
    now = time.time() if now is None else now
    with _LOGIN_LOCK:
        wait = _seconds_left(_LOGIN_FAILS["until"], now)
        if wait:
            return False, wait
        if hmac.compare_digest(password.encode("utf-8"), APP_PASSWORD.encode("utf-8")):
            _LOGIN_FAILS.update(count=0, until=0.0)
            return True, 0
        _LOGIN_FAILS["count"] += 1
        if _LOGIN_FAILS["count"] >= LOGIN_FREE_TRIES:
            _LOGIN_FAILS["until"] = now + min(LOGIN_MAX_WAIT,
                                              LOGIN_FIRST_WAIT * 2 ** (_LOGIN_FAILS["count"] - LOGIN_FREE_TRIES))
        return False, 0


def login_wait_message(seconds):
    return f"ใส่รหัสผ่านผิดหลายครั้ง กรุณารอ {seconds} วินาทีแล้วลองใหม่"


# กันเว็บภายนอกล็อกเจ้าของออกจากระบบ (อัปเดต 2.4.3) — ตัวนับข้างบนรวมทั้งระบบ เว็บใดก็ได้ที่เปิดในเบราว์เซอร์เดียวกัน
# ส่งฟอร์มรหัสผิดมาที่ 127.0.0.1 เองได้ จึงปฏิเสธคำขอข้ามเว็บ "ก่อน" นับ/เทียบรหัส (รหัสถูกที่มาข้ามเว็บก็ปฏิเสธ)
# · ดูจาก Sec-Fetch-Site ที่เบราว์เซอร์ใส่เอง (หน้าเว็บปลอมไม่ได้): same-origin = ฟอร์มของระบบ · none = ผู้ใช้พิมพ์/บุ๊กมาร์ก
# · ไม่มี header นี้ (เบราว์เซอร์เก่า / TestClient / curl) ทำงานเหมือนเดิม
# · ห้ามใช้ Origin แทน — Referrer-Policy: no-referrer ทำให้ฟอร์มของระบบเองส่ง "Origin: null"
LOGIN_CROSS_SITE_MESSAGE = "คำขอเข้าสู่ระบบไม่ได้มาจากหน้านี้ — เปิดหน้าเข้าสู่ระบบของระบบตรวจเล่มแล้วลองใหม่"


def is_cross_site(request):
    site = request.headers.get("sec-fetch-site")
    return site is not None and site.strip().lower() not in ("same-origin", "none")


@app.post("/login", response_class=HTMLResponse)
async def login(request: Request, password: str = Form(...), next: str = Form("/")):
    if is_cross_site(request):
        return templates.TemplateResponse(request=request, name="login.html", context={
            "error": LOGIN_CROSS_SITE_MESSAGE,
            "configured": bool(APP_PASSWORD),
            "next_path": "/",
        }, status_code=403)
    if not APP_PASSWORD:
        return templates.TemplateResponse(request=request, name="login.html", context={
            "error": "ระบบยังไม่ได้ตั้งค่า APP_PASSWORD",
            "configured": False,
            "next_path": "/",
        }, status_code=503)
    ok, blocked = login_attempt(password)
    if blocked:
        return templates.TemplateResponse(request=request, name="login.html", context={
            "error": login_wait_message(blocked),
            "configured": True,
            "next_path": _safe_next(next),
        }, status_code=429, headers={"Retry-After": str(blocked)})
    if not ok:
        await asyncio.sleep(0.5)
        with _LOGIN_LOCK:
            wait = _seconds_left(_LOGIN_FAILS["until"], time.time())
        return templates.TemplateResponse(request=request, name="login.html", context={
            "error": "รหัสผ่านไม่ถูกต้อง" + (f" · {login_wait_message(wait)}" if wait else ""),
            "configured": True,
            "next_path": _safe_next(next),
        }, status_code=401)

    response = RedirectResponse(url=_safe_next(next), status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        new_session_token(),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",
    )
    return response


@app.post("/logout")
def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


@app.get("/", response_class=HTMLResponse)
def index(request: Request, restore: str = ""):
    # /?restore=<รหัส> = ถอยกลับมาแก้ไขจากขั้นที่ 1 (อัปเดต 1.13) · ไม่มีรหัส = ฟอร์มว่างเหมือนเดิม
    view = _draft_view(restore.strip()) if restore.strip() else None
    return templates.TemplateResponse(request=request, name="index.html", context={
        "restore": view, "restore_missing": bool(restore.strip()) and view is None})


# หน้า "กฎและกติกาการตรวจ" (อัปเดต 1.30) — อ่านอย่างเดียว ทุกอย่างบนหน้าสร้างจากโค้ด (rules_page.py)
# ตัวแปลไทย→อังกฤษใช้ชุดเดียวกับหน้ารายงาน: ตัดช่วง CATMAP … trEN ของ report.html มาใส่ ไม่คัดคำแปลซ้ำ
_REPORT_TRANSLATOR = []


def _report_translator_js():
    if not _REPORT_TRANSLATOR:
        src = (BASE / "templates" / "report.html").read_text(encoding="utf-8")
        _REPORT_TRANSLATOR.append(src[src.index("var CATMAP = {"):src.index("function applyLang(){")])
    return _REPORT_TRANSLATOR[0]


@app.get("/rules", response_class=HTMLResponse)
def rules_view(request: Request):
    data = rules_page.rules_page_data()   # สร้างครั้งแรกที่เปิด แล้วเก็บไว้ทั้งโปรเซส
    return templates.TemplateResponse(request=request, name="rules.html", context={
        "data": data, "counts": rules_page.counts(data), "translator_js": _report_translator_js(),
        "admin": _rules_admin_view(request),
        # อัปเดต 1.33: "ระบบตรวจผิด N ครั้ง" ต่อกรณี — อ่านใหม่ทุกครั้งที่เปิด ไฟล์ไม่มี/เสีย = {}
        "false_alarms": false_alarm_log.counts()})


# ---- คู่มือการใช้งาน (อัปเดต 2.11 เจ้าของสั่ง "ใส่ใน 2.11") — ไฟล์ HTML ไฟล์เดียวในโฟลเดอร์ manual/ (ไม่อยู่ใน static/ ซึ่งเปิดได้
# โดยไม่ต้องล็อกอิน) · ต้องล็อกอินเหมือนหน้าอื่น (require_login) · ไม่มีไฟล์ = 404 ข้อความไทย ไม่ใช่ 500
# ไฟล์คู่มือใช้ <style> ในหน้าและรูป data: เท่านั้น ไม่มีสคริปต์ จึงตั้ง CSP ของสองหน้านี้ให้แคบกว่าหน้าอื่น (ไม่เปิดสคริปต์
# ไม่โหลดอะไรจากภายนอก) — หน้าอื่นใช้ CONTENT_SECURITY_POLICY เดิม · หน้าคู่มือไม่มีสัญญาณ /alive จึงไม่นับเป็นหน้าของระบบ
# ตอนปิดระบบอัตโนมัติ และเปิดในแท็บใหม่ แท็บเดิมไม่ได้ปิด (ไม่ส่ง pagehide) ระบบจึงยังนับแท็บเดิม
MANUAL_DIR = BASE / "manual"
MANUAL_PAGES = {"staff": "staff.html", "admin": "admin.html"}
MANUAL_SECURITY_POLICY = "; ".join((
    "default-src 'none'",
    "style-src 'unsafe-inline'",
    "img-src data:",
    "font-src data:",
    "script-src 'none'",
    "frame-ancestors 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
))


def _manual_page(kind):
    name = MANUAL_PAGES[kind]
    try:
        html = (MANUAL_DIR / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return HTMLResponse(
            "<h2>ไม่พบไฟล์คู่มือ</h2>"
            f"<p>เครื่องนี้ไม่มีไฟล์ manual/{name} กรุณาอัปเดตระบบเป็นรุ่นล่าสุด หรือแจ้งผู้ดูแลระบบ</p>",
            status_code=404)
    return HTMLResponse(html, headers={"Content-Security-Policy": MANUAL_SECURITY_POLICY})


@app.get("/manual", response_class=HTMLResponse)
def manual_staff():
    return _manual_page("staff")


@app.get("/manual/admin", response_class=HTMLResponse)
def manual_admin():
    return _manual_page("admin")


# ---- โหมดแก้กติกา (อัปเดต 1.31) — รหัสผู้ดูแล ADMIN_PASSWORD แยกจาก APP_PASSWORD ตั้งที่เครื่องเท่านั้น ----
# เปิดได้ชั่วคราว RULES_ADMIN_MINUTES นาที (คุกกี้เซ็นชื่อ ผูกกับรหัสผู้ดูแล — เปลี่ยนรหัส = คุกกี้เดิมใช้ไม่ได้)
# ใส่ผิดติดกัน 3 ครั้ง = หน่วงเวลา 30 วิ แล้วเท่าตัวทุกครั้งที่ผิดต่อ (สูงสุด 15 นาที) · รหัสไม่ถูกเขียน log ที่ใด
RULES_ADMIN_COOKIE = "ethesis_rules_admin"
RULES_ADMIN_MINUTES = rule_overrides.ADMIN_MINUTES
_ADMIN_FAILS = {"count": 0, "until": 0.0}
_ADMIN_LOCK = threading.Lock()


def _activate_rule_overrides():
    # ตอนเปิดระบบจริง (uvicorn startup) เท่านั้น — เทสต์/smoke ไม่ผ่าน startup จึงไม่อ่านไฟล์กติกาที่แก้
    rule_overrides.activate()


app.router.on_startup.append(_activate_rule_overrides)


def _admin_signature(expires):
    secret = hashlib.sha256(rule_overrides.admin_password().encode("utf-8")).hexdigest()
    return _session_signature(f"rules-admin.{expires}.{secret}")


def _rules_admin_until(request):
    """เวลาหมดอายุของโหมดแก้ (วินาที) — 0 = ยังไม่ได้เปิดโหมดแก้"""
    if not rule_overrides.admin_password():
        return 0
    try:
        expires_text, signature = (request.cookies.get(RULES_ADMIN_COOKIE) or "").split(".")
        expires = int(expires_text)
    except ValueError:
        return 0
    if not hmac.compare_digest(signature, _admin_signature(expires)) or expires <= time.time():
        return 0
    return expires


def _same_origin(request):
    origin = request.headers.get("origin")
    return not origin or urlsplit(origin).netloc == request.headers.get("host", "")


def _admin_error(message, status=400):
    return JSONResponse({"ok": False, "detail": message}, status_code=status)


def _admin_guard(request):
    if not _same_origin(request):
        return _admin_error("คำขอไม่ได้มาจากหน้านี้", 403)
    if rule_overrides.current() is None:
        return _admin_error("ระบบนี้ไม่ได้เปิดใช้กติกาที่แก้ (เปิดระบบด้วยตัวเปิดระบบตามปกติ)", 503)
    if not _rules_admin_until(request):
        return _admin_error("โหมดแก้หมดเวลาหรือยังไม่ได้เปิด กรุณาใส่รหัสผู้ดูแลใหม่", 401)
    return None


def _rules_admin_view(request):
    store = rule_overrides.current()
    if store is not None:
        store.refresh(every=0)
    view = {"configured": bool(rule_overrides.admin_password()), "available": store is not None,
            "until": _rules_admin_until(request), "minutes": RULES_ADMIN_MINUTES,
            "status": store.status if store else "", "problem": store.problem if store else "",
            "dropped": list(store.dropped) if store else [], "overrides": {}, "log": [], "cases": {}}
    if store is None:
        return view
    view["overrides"] = {case: {**entry, "dates": rule_overrides.date_labels(entry.get("updated"))}
                         for case, entry in store.overrides.items()}
    view["log"] = [{**entry, "dates": rule_overrides.date_labels(entry.get("at"))} for entry in reversed(store.log[-300:])]
    if view["until"]:
        # ถ้อยคำตั้งต้นที่แก้ได้ ({1} {2} …) + คำแปลตั้งต้น — ส่งเฉพาะตอนเปิดโหมดแก้ (หน้าอ่านอย่างเดียวไม่ต้องใช้)
        view["cases"] = {case: {"kind": info["kind"], "zones": info["zones"], "variants": {
            field: [{k: v[k] for k in ("key", "slots", "labels", "labels_en", "en")} for v in variants]
            for field, variants in info["variants"].items()}}
            for case, info in rule_overrides.case_table().items()}
    return view


def admin_attempt(password, now=None):
    """(ถูกไหม, วินาทีที่ต้องรอ) — แนวเดียวกับ login_attempt (อัปเดต 2.5)

    เดิมดู "ต้องรอไหม" แล้วหน่วง 0.5 วินาทีก่อนนับ คำขอที่ยิงพร้อมกันจึงผ่านด่านรอไปได้ทั้งหมดก่อนตัวแรกจะนับ
    ตอนนี้ดูการรอ + เทียบรหัส + นับ ในล็อกเดียวไม่มี await คั่น · ระหว่างรอไม่เทียบรหัสเลยแม้รหัสถูก · เวลารอเท่าเดิม
    """
    now = time.time() if now is None else now
    with _ADMIN_LOCK:
        wait = _ADMIN_FAILS["until"] - now
        if wait > 0:
            return False, int(wait) + 1
        if rule_overrides.password_matches(password):
            _ADMIN_FAILS.update(count=0, until=0.0)
            return True, 0
        _ADMIN_FAILS["count"] += 1
        if _ADMIN_FAILS["count"] >= 3:
            _ADMIN_FAILS["until"] = now + min(900, 30 * 2 ** (_ADMIN_FAILS["count"] - 3))
        return False, 0


async def _check_admin_password(password):
    """None = รหัสถูก · ไม่งั้นคำตอบที่ส่งกลับ (ผิด / ต้องรอ) — ใช้ทั้งเปิดโหมดแก้และนำเข้าไฟล์"""
    ok, wait = admin_attempt(password)
    if wait:
        return _admin_error(f"ใส่รหัสผิดหลายครั้ง กรุณารอ {wait} วินาที", 429)
    if not ok:
        await asyncio.sleep(0.5)
        return _admin_error("รหัสผู้ดูแลไม่ถูกต้อง", 401)
    return None


@app.post("/rules/admin/login")
async def rules_admin_login(request: Request, password: str = Form("")):
    if not _same_origin(request):
        return _admin_error("คำขอไม่ได้มาจากหน้านี้", 403)
    if not rule_overrides.admin_password():
        return _admin_error("ยังไม่ได้ตั้งรหัสผู้ดูแล — เพิ่มบรรทัด ADMIN_PASSWORD=<รหัส> ในไฟล์ .env "
                            "ของโฟลเดอร์ระบบ แล้วเปิดระบบใหม่", 503)
    refused = await _check_admin_password(password)
    if refused:
        return refused
    expires = int(time.time()) + RULES_ADMIN_MINUTES * 60
    response = JSONResponse({"ok": True, "until": expires})
    response.set_cookie(RULES_ADMIN_COOKIE, f"{expires}.{_admin_signature(expires)}",
                        max_age=RULES_ADMIN_MINUTES * 60, httponly=True, secure=COOKIE_SECURE, samesite="strict")
    return response


@app.post("/rules/admin/logout")
def rules_admin_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(RULES_ADMIN_COOKIE)
    return response


async def _admin_json(request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    return body if isinstance(body, dict) else {}


@app.post("/rules/admin/case")
async def rules_admin_case(request: Request):
    blocked = _admin_guard(request)
    if blocked:
        return blocked
    body = await _admin_json(request)
    try:
        entry = rule_overrides.current().set_case(str(body.get("case", "")), body.get("changes") or {}, body.get("note"))
    except rule_overrides.OverrideError as err:
        return _admin_error(str(err))
    return JSONResponse({"ok": True, "entry": entry})


@app.post("/rules/admin/reset")
async def rules_admin_reset(request: Request):
    blocked = _admin_guard(request)
    if blocked:
        return blocked
    body = await _admin_json(request)
    try:
        rule_overrides.current().reset(str(body.get("case") or "") or None, body.get("note"))
    except rule_overrides.OverrideError as err:
        return _admin_error(str(err))
    return JSONResponse({"ok": True})


@app.get("/rules/admin/export")
def rules_admin_export(request: Request):
    blocked = _admin_guard(request)
    if blocked:
        return blocked
    stamp = time.strftime("%Y%m%d-%H%M")
    return Response(json.dumps(rule_overrides.current().document(), ensure_ascii=False, indent=1),
                    media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="ethesis-rules-{stamp}.json"'})


@app.post("/rules/admin/import")
async def rules_admin_import(request: Request, file: UploadFile = File(...),
                             password: str = Form(""), note: str = Form("")):
    blocked = _admin_guard(request)
    if blocked:
        return blocked
    refused = await _check_admin_password(password)
    if refused:
        return refused
    raw = await file.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        return _admin_error("ไฟล์กติกาใหญ่เกิน 1 MB")
    try:
        count = rule_overrides.current().import_document(raw, note)
    except rule_overrides.OverrideError as err:
        return _admin_error(str(err))
    return JSONResponse({"ok": True, "cases": count})


@app.post("/parse-ethesis")
async def parse_ethesis(pdf: UploadFile = File(...)):
    """อ่านไฟล์ eThesis PDF แล้วคืนค่าที่ดึงได้เพื่อเติมแบบฟอร์ม (ตัวช่วยเท่านั้น)

    ค่าที่คืนไม่ถูกนำไปตรวจโดยตรง — เจ้าหน้าที่ต้องตรวจทานทุกช่องก่อนกดตรวจเล่ม
    """
    tmp_path = None
    try:
        total, header = 0, b""
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp_path = tmp.name
            while chunk := await pdf.read(UPLOAD_CHUNK_BYTES):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"ไฟล์มีขนาดเกิน {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
                    )
                if len(header) < 1024:
                    header += chunk[:1024 - len(header)]
                tmp.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่มีข้อมูล")
        if b"%PDF-" not in header:
            raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่ใช่ไฟล์ PDF")
        try:
            data = await asyncio.to_thread(parse_ethesis_pdf, tmp_path)
        except Exception:
            raise HTTPException(status_code=422, detail="อ่านไฟล์ข้อมูลนักศึกษา (pdf. จากระบบ) ไม่สำเร็จ")
        return JSONResponse({"data": data})
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)


# ข้อความที่วางจากหน้าประวัตินักศึกษา MIS ยาวไม่เกินนี้ (หน้าจริงราว 3-5 พันตัวอักษร) — เกินนี้ไม่ใช่หน้านั้นแน่นอน
MIS_TEXT_MAX_CHARS = 200_000
MIS_NOT_FOUND = "ไม่พบข้อมูลประวัตินักศึกษาในข้อความที่วาง"


@app.post("/parse-mis")
async def parse_mis(text: str = Form("")):
    """ข้อความที่คัดลอกจากหน้าประวัตินักศึกษา (MIS) → ค่าที่เติมแบบฟอร์ม (อัปเดต 1.16 เจ้าของ 26 พ.ย. 2569)

    ใช้เมื่อนักศึกษายังไม่ส่ง eThesis — ตัวช่วยกรอกเท่านั้นเหมือน /parse-ethesis · ข้อความไม่ถูกเก็บลงไฟล์ ชีท หรือ log
    """
    if len(text) > MIS_TEXT_MAX_CHARS:
        raise HTTPException(status_code=413, detail="ข้อความที่วางยาวเกินไป — คัดลอกเฉพาะหน้าประวัตินักศึกษา")
    try:
        data = parse_mis_profile(text) if text.strip() else {}
    except Exception:
        data = {}
    if not data:
        raise HTTPException(status_code=422, detail=MIS_NOT_FOUND)
    return JSONResponse({"data": data})


@app.post("/check")
async def check(
    # ไม่แนบไฟล์เล่ม/Turnitin มาได้เมื่อส่งจากฟอร์มที่ถอยกลับมาแก้ไข (restore_token) — ใช้ไฟล์เดิมจากฝั่งเซิร์ฟเวอร์ (อัปเดต 1.13)
    pdf: UploadFile = File(None),
    # ไฟล์รายงาน Turnitin บังคับแนบทุกเล่ม (อัปเดต 1.4) — รับเป็น None ก่อน แล้วตอบข้อความไทยเองถ้าไม่ได้แนบ
    turnitin: UploadFile = File(None),
    doc_type: str = Form(...),
    format: str = Form(...),
    program_language: str = Form(...),
    title_en: str = Form(""),
    title_th: str = Form(""),
    student_name: str = Form(""),
    student_name_th: str = Form(""),
    student_id: str = Form(""),
    degree_cover_en: str = Form(""),
    degree_cover_th: str = Form(""),
    degree_sig_en: str = Form(""),
    degree_sig_th: str = Form(""),
    degree_abbr_en: str = Form(""),
    degree_abbr_th: str = Form(""),
    exam_date: str = Form(""),
    year: str = Form(""),
    faculty: str = Form(""),
    program: str = Form(""),
    committees_json: str = Form(""),
    chapters_mode: str = Form("strict"),
    ethesis_doc_type: str = Form(""),
    queue_date: str = Form(""),
    checked_date: str = Form(""),
    submitted_date: str = Form(""),
    restore_token: str = Form(""),
    form_state: str = Form(""),
):
    _prune_jobs()
    if doc_type not in DOC_TYPES or (ethesis_doc_type and ethesis_doc_type not in DOC_TYPES):
        raise HTTPException(status_code=400, detail="ประเภทเล่มไม่ถูกต้อง")
    if format not in {"1", "2"}:
        raise HTTPException(status_code=400, detail="รูปแบบเล่มไม่ถูกต้อง")
    if program_language not in {"international", "thai", "thai_english"}:
        raise HTTPException(status_code=400, detail="ประเภทหลักสูตรไม่ถูกต้อง")
    if chapters_mode not in {"strict", "free"}:
        raise HTTPException(status_code=400, detail="โหมดตรวจชื่อบทไม่ถูกต้อง")
    # วันดำเนินการ: เจ้าหน้าที่สั่ง (ก.ย. 2569) ว่าไม่กรอกสองช่องนี้ = ไม่ตรวจ
    # ตรวจซ้ำฝั่งเซิร์ฟเวอร์ ไม่เชื่อ required ในหน้าเว็บอย่างเดียว
    # วันที่ใช้คำนวณค่าปรับ (อัปเดต 1.4 เจ้าของสั่ง 19 ต.ค. 2569 · ชื่อใหม่ 1.6.2) บังคับกรอกเหมือนสองช่องเดิม
    queue_date, checked_date = _iso_date(queue_date), _iso_date(checked_date)
    submitted_date = _iso_date(submitted_date)
    if not queue_date or not checked_date or not submitted_date:
        raise HTTPException(status_code=400,
                            detail="กรุณาระบุวันดำเนินการให้ครบ: วันที่ใช้คำนวณค่าปรับ, วันที่เข้าคิว, วันที่ตรวจ")

    form_values = {
        "title_en": title_en.strip(), "title_th": title_th.strip(),
        "student_name": student_name.strip(), "student_name_th": student_name_th.strip(),
        "student_id": student_id.strip(),
        "degree_cover_en": degree_cover_en.strip(), "degree_cover_th": degree_cover_th.strip(),
        "degree_sig_en": degree_sig_en.strip(), "degree_sig_th": degree_sig_th.strip(),
        "degree_abbr_en": degree_abbr_en.strip(), "degree_abbr_th": degree_abbr_th.strip(),
        "exam_date": exam_date.strip(), "year": year.strip(),
    }
    required_fields = FRONT_MATTER_RULES["required_form_fields"][program_language]
    missing = [FORM_FIELD_LABELS[name] for name in required_fields if not form_values[name]]
    # มีชื่อปริญญาภาษาไหน ตัวย่อภาษานั้นต้องกรอกด้วย — หน้าฟอร์มบังคับแบบเดียวกัน (อัปเดต 1.8.2 เจ้าของสั่ง 28 ต.ค. 2569:
    # ระบบไม่มีตัวย่อของปริญญานั้น ช่องว่างหลังนำเข้า "เจ้าหน้าที่จะ input เข้าไปให้")
    for lang in ("en", "th"):
        abbr = f"degree_abbr_{lang}"
        if ((form_values[f"degree_cover_{lang}"] or form_values[f"degree_sig_{lang}"])
                and not form_values[abbr] and FORM_FIELD_LABELS[abbr] not in missing):
            missing.append(FORM_FIELD_LABELS[abbr])
    if missing:
        raise HTTPException(
            status_code=400,
            detail="กรุณากรอกข้อมูลอ้างอิงให้ครบก่อนตรวจ: " + ", ".join(missing),
        )
    # ฉบับร่างที่ถอยกลับมาแก้ไข (อัปเดต 1.13) — หยิบออกก่อน ตรวจไม่สำเร็จแล้วคืน (_return_draft)
    restore_token = restore_token.strip()
    with JOBS_LOCK:
        draft = DRAFTS.pop(restore_token, None) if restore_token else None
    pdf_given = pdf is not None and bool((pdf.filename or "").strip())
    tii_given = turnitin is not None and bool((turnitin.filename or "").strip())
    kept_pdf = (draft or {}).get("pdf_path") if not pdf_given else None
    kept_tii = (draft or {}).get("turnitin_path") if not tii_given else None
    if not pdf_given and not (kept_pdf and Path(kept_pdf).exists()):
        _return_draft(restore_token, draft)
        raise HTTPException(status_code=400, detail="กรุณาแนบไฟล์รูปเล่มอิเล็กทรอนิกส์ (PDF) ก่อนตรวจเล่ม")
    if kept_tii and not Path(kept_tii).exists():
        kept_tii = None
    if not JOB_SLOTS.acquire(blocking=False):
        _return_draft(restore_token, draft)
        raise HTTPException(status_code=429, detail="มีงานตรวจเต็มจำนวน กรุณารอสักครู่แล้วลองใหม่")

    # ประเภทเล่มที่อนุมัติ = ค่าที่เจ้าหน้าที่เลือกในแบบฟอร์มเสมอ (เจ้าหน้าที่สั่ง ก.ย. 2569
    # "ถ้าข้อมูลที่อ่านมา แล้วเจ้าหน้าที่เปลี่ยนด้วยมือ ให้เชื่อเจ้าหน้าที่ และดำเนินการตรวจ")
    # ค่าจากไฟล์ eThesis ใช้เติมฟอร์มเท่านั้น ถ้าต่างจากที่เลือก จะขึ้นเป็นข้อมูลประกอบในรายงาน
    # ให้เจ้าหน้าที่เห็นว่าไฟล์เขียนอะไร แต่ไม่ใช้ตัดสินเล่ม
    approved = {
        "doc_type": doc_type, "doc_type_ethesis": ethesis_doc_type, "format": format,
        "program_language": program_language, **form_values,
    }
    if faculty.strip():
        approved["faculty"] = faculty.strip()
    # ชื่อหลักสูตร: ไม่ได้ใช้ตรวจ แต่แสดงบนหัวรายงานให้เจ้าหน้าที่อ้างอิงได้
    if program.strip():
        approved["program"] = program.strip()
    # committees_json = ข้อมูลกรรมการที่ดึงจาก eThesis (แปลงเป็น JSON ในฟอร์ม) — กันพัง
    if committees_json.strip():
        try:
            committees = json.loads(committees_json)
            if isinstance(committees, dict) and (committees.get("advisory") or committees.get("exam")):
                approved["committees"] = committees
        except (ValueError, TypeError):
            pass

    tmp_path = None
    turnitin_path = None
    own_pdf = own_tii = False       # ไฟล์ที่อัปโหลดรอบนี้ (ลบได้เมื่อล้ม) — ไฟล์เดิมของฉบับร่างห้ามลบ
    pdf_name = pdf.filename if pdf_given else (draft or {}).get("pdf_name") or ""
    try:
        if pdf_given:
            total = 0
            header = b""
            BOOKS_DIR.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(prefix=BOOK_PREFIX, suffix=".pdf",
                                             dir=BOOKS_DIR, delete=False) as tmp:
                tmp_path, own_pdf = tmp.name, True
                while chunk := await pdf.read(UPLOAD_CHUNK_BYTES):
                    total += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=f"ไฟล์มีขนาดเกิน {MAX_UPLOAD_BYTES // (1024 * 1024)} MB",
                        )
                    if len(header) < 1024:
                        header += chunk[:1024 - len(header)]
                    tmp.write(chunk)

            if total == 0:
                raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่มีข้อมูล")
            if b"%PDF-" not in header:
                raise HTTPException(status_code=400, detail="ไฟล์ที่อัปโหลดไม่ใช่ไฟล์ PDF")
        else:
            tmp_path = kept_pdf

        if kept_tii:
            turnitin_info, turnitin_path = dict(draft.get("turnitin") or {}), kept_tii
        else:
            turnitin_info, turnitin_path = await _read_turnitin(turnitin)
            own_tii = True

        # โพรบว่าอ่านข้อความได้ไหม (สุ่มไม่กี่หน้า เร็วแม้ไฟล์ใหญ่) แล้วปฏิเสธทันที
        readability_issue = await asyncio.to_thread(_pdf_readability_issue, tmp_path)
        if readability_issue:
            raise HTTPException(status_code=422, detail=readability_issue)

        job_id = uuid.uuid4().hex
        # ค่าที่กรอกตามชื่อช่องในแบบฟอร์ม — ใช้เติมกลับตอนถอยกลับไปแก้ไขเท่านั้น (อัปเดต 1.13)
        form = {**form_values, "doc_type": doc_type, "format": format, "program_language": program_language,
                "chapters_mode": chapters_mode, "faculty": faculty.strip(), "program": program.strip(),
                "committees_json": committees_json.strip(), "ethesis_doc_type": ethesis_doc_type,
                "submitted_date": submitted_date, "queue_date": queue_date, "checked_date": checked_date}
        with JOBS_LOCK:
            JOBS[job_id] = {
                "stage": "รอเริ่มตรวจ...", "done": False, "error": None,
                "report": None, "pdf_name": pdf_name, "approved": approved,
                "form": {key: form.get(key, "") for key in RESTORE_FIELDS},
                "form_state": _form_state(form_state),
                # เก็บไว้กับงาน ไม่ปนกับข้อมูลอนุมัติที่ใช้ตัดสินเล่ม — ใช้ตอนบันทึกลงชีท
                "queue_date": queue_date, "checked_date": checked_date,
                "submitted_date": submitted_date,
                # ค่าปรับคิดจากแบบฟอร์มล้วน ไม่ขึ้นกับเล่ม (None = อ่านวันที่สอบผ่านไม่ได้ ให้เจ้าหน้าที่เลือกเอง)
                "late_fee": late_fee(form_values["exam_date"], submitted_date),
                # คำตอบจากหน้าต่างตรวจหน้าลงนามก่อนตรวจเล่ม (POST /precheck) — None = ยังไม่ได้ตรวจ
                "precheck": None,
                "turnitin": turnitin_info, "turnitin_path": turnitin_path,
                "pdf_path": tmp_path, "ts": time.time(),
            }
        threading.Thread(
            target=_run_job,
            args=(job_id, tmp_path, approved, chapters_mode, turnitin_info),
            daemon=True,
        ).start()
        # ไฟล์เดิมที่เปลี่ยนแล้ว (อัปโหลดไฟล์ใหม่แทน) ไม่มีใครใช้อีก ลบเลย
        for path in ((draft or {}).get("pdf_path"), (draft or {}).get("turnitin_path")):
            if path and path not in (tmp_path, turnitin_path):
                _remove_book(path)
        return JSONResponse({"job_id": job_id})
    except Exception:
        if tmp_path and own_pdf:
            Path(tmp_path).unlink(missing_ok=True)
        if own_tii:
            _remove_book(turnitin_path)     # อัปโหลดล้มหลังเก็บไฟล์ Turnitin แล้ว (เช่น เล่มอ่านข้อความไม่ได้)
        _return_draft(restore_token, draft)
        JOB_SLOTS.release()
        raise


# ---------- ตรวจหน้าลงนามและค่าปรับก่อนตรวจเล่ม (อัปเดต 1.4) ----------
# เจ้าของสั่ง (19 ต.ค. 2569): กดตรวจเล่มแล้วขึ้นหน้าต่างให้ดูภาพหน้าลงนามคู่รายชื่อที่อนุมัติ ติ้กยืนยันรายชื่อ
# ทีละชุด และเช็กลิสต์โครงสร้าง (1)-(5) (+ (6) โครงการร่วม ตั้งแต่ 1.34) ให้ครบก่อน ระหว่างนั้นระบบตรวจส่วนอื่นอยู่เบื้องหลัง
# คำตอบเก็บกับงาน แล้วหน้ารายงานตั้งค่าหัวข้อรายชื่อกรรมการ โครงสร้างหน้าลงนาม และค่าปรับให้เอง (แก้ได้)
# ติ้ก "ตรวจแล้ว" ทุกชุด = ยืนยันว่าดูแล้ว · มีช่องติ้ก "รายชื่อไม่ถูกต้อง" / "รายชื่อไม่ครบตามที่ได้รับอนุมัติ"
# ใต้รายชื่อ บฑ.1 / บฑ.2 (อัปเดต 1.5 เจ้าของสั่ง 20 ต.ค. 2569)
# อัปเดต 1.23/1.24 (เจ้าของ 3 ธ.ค. 2569): ระบบติ้ก "ตรวจแล้ว" ให้ทุกชุดที่มีหน้าลงนามเป็นค่าเริ่มต้น ผลเทียบอยู่ในหน้าสรุปผล
# (checker.precheck_auto_ticks) — ไม่ติ้กทับคำตอบเดิม และไม่ติ้กช่องปัญหาให้เอง
PRECHECK_SECTIONS = (
    ("advisory", "รายชื่อคณะกรรมการที่ปรึกษา (บฑ.1)"),
    ("exam", "รายชื่อคณะกรรมการสอบ (บฑ.2)"),
    ("program_head", "ช่องประธานหลักสูตร (มุมล่างขวาของหน้าลงนาม 1)"),
    ("faculty_head", "ช่องคณบดี/ผู้อำนวยการ (มุมล่างขวาของหน้าลงนาม 2)"),
)
# ช่องติ้กปัญหาของรายชื่อแต่ละชุด {ชุด: [(เลขข้อ, ป้าย, ปัญหา), ...]} — เลขข้อตรงกับ checker.SIGNATURE_NAME_PROBLEMS
# ปัญหา ("wrong"/"short") ไว้ให้หน้าเว็บรู้ว่าช่องไหนคือ "รายชื่อไม่ถูกต้อง" (ติ๊กแล้วเช็กลิสต์ข้อ (1) ไม่ผ่านทันที)
PRECHECK_NAME_PROBLEMS = {}
for _n, _kind, _problem in SIGNATURE_NAME_PROBLEMS:
    PRECHECK_NAME_PROBLEMS.setdefault(_kind, []).append(
        (_n, SIGNATURE_NAME_PROBLEM_LABEL[_problem], _problem))


def _fee_view(fee):
    """ค่าปรับที่คิดไว้ ในรูปที่หน้าเว็บแสดงได้เลย (วันที่ dd/mm/yyyy) — None ถ้าคิดไม่ได้"""
    if not fee:
        return None
    return {"exam": _date_label(fee["exam"].isoformat()), "due": _date_label(fee["due"].isoformat()),
            "submitted": _date_label(fee["submitted"].isoformat()),
            "late": fee["late"], "days_late": fee["days_late"]}


async def _read_turnitin(upload):
    """เก็บไฟล์ Turnitin ที่แนบมาไว้คู่กับไฟล์เล่ม แล้วอ่านค่า Overall Similarity — คืน (ข้อมูล, ที่อยู่ไฟล์)

    ไม่ได้แนบ / ไม่ใช่ PDF = ปฏิเสธการตรวจ (บังคับแนบทุกเล่ม เจ้าของสั่ง 19 ต.ค. 2569)
    เก็บไฟล์ไว้ให้เปิดดูจากหน้าผลตรวจข้างไฟล์เล่ม (เจ้าของสั่ง 19 ต.ค. 2569 — เดิมลบทันที)
    ใช้คำนำหน้าชื่อไฟล์เดียวกับไฟล์เล่ม จึงถูกลบตามกติกาเดียวกันทุกทาง (หมดอายุ เกินงบดิสก์ ปิดระบบ)
    """
    if upload is None or not (upload.filename or "").strip():
        raise HTTPException(status_code=400, detail="กรุณาแนบไฟล์ Turnitin (PDF) ก่อนตรวจเล่ม")
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(prefix=BOOK_PREFIX, suffix=".pdf",
                                         dir=BOOKS_DIR, delete=False) as tmp:
            path = tmp.name
            total, header = 0, b""
            while chunk := await upload.read(UPLOAD_CHUNK_BYTES):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="ไฟล์ Turnitin มีขนาดใหญ่เกินไป")
                if len(header) < 1024:
                    header += chunk[:1024 - len(header)]
                tmp.write(chunk)
        if b"%PDF-" not in header:
            raise HTTPException(status_code=400, detail="ไฟล์ Turnitin ที่แนบไม่ใช่ไฟล์ PDF")
        value = await asyncio.to_thread(turnitin_similarity, path)
        return {"similarity": value, "name": upload.filename, "limit": TURNITIN_LIMIT}, path
    except BaseException:
        _remove_book(path)
        raise


def _layout_items(choice_id=SIGNATURE_LAYOUT_WRONG):
    """ข้อเช็กลิสต์ของหัวข้อเจ้าหน้าที่สองภาษา [{n, th, en}] จากถ้อยคำฉบับเต็มที่เดียว
    (โครงสร้างหน้าลงนาม หรือรายชื่อกรรมการ)"""
    _check, wrong = STAFF_CHOICE_BY_ID[choice_id]
    english = dict(signature_layout_items(wrong["text_en"]))
    return [{"n": n, "th": text, "en": english.get(n, "")}
            for n, text in signature_layout_items(wrong["text"])]


def _cancelled_page(job):
    """งานที่ถอยกลับไปแก้ไขแล้ว (อัปเดต 1.13) — ลิงก์ /precheck หรือ /result เดิมไม่พาไปผลเก่า"""
    token = job.get("restore_token") or ""
    with JOBS_LOCK:
        draft_alive = token in DRAFTS
    again = (f"<a href='/?restore={token}'>← กลับไปแก้ไขข้อมูลต่อ</a> · " if draft_alive else "")
    return HTMLResponse("<h3>งานตรวจนี้ถูกยกเลิกแล้ว เพราะถอยกลับไปแก้ไขข้อมูลหรือไฟล์</h3>"
                        f"<p>{again}<a href='/'>ตรวจเล่มใหม่</a></p>", status_code=410)


def _sig_preview(job_id, job):
    """หน้าลงนามของเล่ม (อ่านครั้งเดียวแล้วเก็บกับงาน)"""
    if job.get("sig_preview") is not None:
        return job["sig_preview"]
    path = _book_path(job)
    try:
        preview = signature_preview(str(path)) if path else []
    except Exception:
        preview = []
    _update_job(job_id, sig_preview=preview)
    return preview


def _sig_auto(job_id, job, preview):
    """ค่าเริ่มต้นของช่อง "ตรวจแล้ว" ที่ระบบติ้กให้ (อัปเดต 1.23 · 1.24 ทุกชุดที่มีหน้าลงนาม) — คำนวณครั้งเดียวแล้วเก็บกับงาน

    อัปเดต 1.24.1: ข้อผิดของแต่ละชุดใต้ช่อง (checker.signature_box_findings — ฟังก์ชันชุดเดียวกับ run_check)
    อ่านข้อผิดไม่ได้ = ยังติ้กพร้อมบรรทัด "ระบบตรวจแล้ว" ตามเดิม
    """
    if job.get("sig_auto") is not None:
        return job["sig_auto"]
    path = _book_path(job)
    try:
        findings = signature_box_findings(str(path), job.get("approved") or {}, preview) if path else {}
    except Exception:
        findings = {}
    try:
        auto = precheck_auto_ticks(preview, findings)
    except Exception:
        auto = {}
    _update_job(job_id, sig_auto=auto)
    return auto


def _layout_auto(job_id, job, preview):
    """คำตอบที่ระบบเสนอของเช็กลิสต์ข้อ (4) และ (7) (อัปเดต 2.10 checker.signature_layout_auto) — คำนวณครั้งเดียวแล้วเก็บกับงาน

    อ่านไม่ได้ / ไม่มีไฟล์ = ไม่เสนอสักข้อ ({}) · ใช้เป็นค่าเริ่มต้นเฉพาะตอนที่ยังไม่เคยตอบ (precheck.html)
    อ่านพร้อมกับ _sig_auto (ไม่ขึ้นต่อกัน) — เล่มจริง 39 เล่ม ตัวนี้ใช้ราว 0.45 วินาที (มัธยฐาน) จึงไม่ทำให้ขั้นที่ 1 ช้าลงเพิ่ม
    """
    if job.get("layout_auto") is not None:
        return job["layout_auto"]
    path = _book_path(job)
    try:
        auto = signature_layout_auto(str(path), job.get("approved") or {}, preview) if path else {}
    except Exception:
        auto = {}
    _update_job(job_id, layout_auto=auto)
    return auto


@app.get("/precheck/{job_id}", response_class=HTMLResponse)
async def precheck_page(request: Request, job_id: str):
    job = _get_job(job_id)
    if not job:
        return HTMLResponse("<h3>ไม่พบงานตรวจ (อาจหมดอายุ)</h3><a href='/'>← ตรวจใหม่</a>", status_code=404)
    if job.get("cancelled"):
        return _cancelled_page(job)
    preview = await asyncio.to_thread(_sig_preview, job_id, job)
    auto, layout_auto = await asyncio.gather(asyncio.to_thread(_sig_auto, job_id, job, preview),
                                             asyncio.to_thread(_layout_auto, job_id, job, preview))
    approved = job.get("approved") or {}
    _check, wrong = STAFF_CHOICE_BY_ID[SIGNATURE_LAYOUT_WRONG]
    return templates.TemplateResponse(request=request, name="precheck.html", context={
        "job_id": job_id, "pdf_name": job.get("pdf_name") or "",
        "student": approved, "committees": approved.get("committees") or {},
        "pages": preview, "sections": PRECHECK_SECTIONS,
        # ช่อง "ตรวจแล้ว" ที่ระบบติ้กให้ + บรรทัดใต้ช่อง (อัปเดต 1.23) — ใช้เมื่อยังไม่เคยตอบเท่านั้น
        "auto": auto,
        # ปุ่มสลับหน้าลงนาม "หน้าลงนาม 1 (ก)" ตามภาษาเล่ม (เจ้าของสั่ง 20 ต.ค. 2569)
        "tab_labels": signature_tab_labels(preview, approved.get("program_language")),
        "name_problems": PRECHECK_NAME_PROBLEMS,
        "items": signature_layout_items(wrong["text"]),
        # คำตอบที่ระบบเสนอของข้อ (4)/(7) (อัปเดต 2.10) และข้อที่เว้นไม่ตอบได้
        "layout_auto": layout_auto,
        "optional_items": sorted(SIGNATURE_LAYOUT_OPTIONAL),
        "fee": _fee_view(job.get("late_fee")),
        "turnitin": job.get("turnitin"),
        "has_turnitin": _turnitin_path(job) is not None,
        "answered": job.get("precheck"),
        "has_book": _book_path(job) is not None,
    })


@app.get("/precheck/{job_id}/page/{k}.png")
async def precheck_page_image(job_id: str, k: int):
    job = _get_job(job_id)
    path = _book_path(job) if job else None
    preview = (job or {}).get("sig_preview") or []
    if not path or not 0 <= k < len(preview):
        return JSONResponse({"error": "not found"}, status_code=404)
    # 220 dpi: ภาพคมพอซูม 300% ได้ (เจ้าของทักว่าภาพ 110 dpi จาง 19 ต.ค. 2569) วาดหน้าละราว 0.2 วินาที
    png = await asyncio.to_thread(render_page_png, str(path), preview[k]["index"])
    # ภาพหน้าของเล่มจริง (มีชื่อนักศึกษา/กรรมการ) ห้ามเก็บแคชไว้ในเบราว์เซอร์
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/precheck/{job_id}/back")
def precheck_back(job_id: str):
    """ถอยกลับไปแก้ไข (อัปเดต 1.13) — ทิ้งงานตรวจนี้ ย้ายค่าที่กรอกกับไฟล์ไปเป็นฉบับร่าง แล้วบอกที่อยู่หน้าแบบฟอร์ม

    กดซ้ำได้ (ปุ่มสองที่ / กดสองครั้ง) ได้ฉบับร่างเดิม · ไม่มีอะไรลงชีท
    """
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job or "form" not in job:
            return JSONResponse({"error": "ไม่พบงานตรวจ (อาจหมดอายุ) กรุณาเริ่มตรวจเล่มใหม่"}, status_code=404)
        token = job.get("restore_token")
        if not (token and token in DRAFTS):
            token = uuid.uuid4().hex
            DRAFTS[token] = {"form": dict(job["form"]), "state": dict(job.get("form_state") or {}),
                             "pdf_path": job.get("pdf_path"), "pdf_name": job.get("pdf_name") or "",
                             "turnitin_path": job.get("turnitin_path"), "turnitin": job.get("turnitin"),
                             "ts": time.time()}
            # ไฟล์ย้ายไปอยู่กับฉบับร่าง — งานเดิมไม่ชี้ถึงแล้ว (/book /turnitin ของงานเดิมเปิดไม่ได้) และไม่มีผลตรวจให้เปิด
            job.update(cancelled=True, restore_token=token, pdf_path=None, turnitin_path=None,
                       report=None, report_system=None)
    return {"url": f"/?restore={token}"}


@app.post("/precheck/{job_id}")
async def precheck_answer(job_id: str, request: Request):
    job = _get_job(job_id)
    if not job:
        return JSONResponse({"error": "job not found"}, status_code=404)
    if job.get("cancelled"):
        return JSONResponse({"error": "งานตรวจนี้ถูกยกเลิกแล้ว (ถอยกลับไปแก้ไข)", "cancelled": True}, status_code=410)
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    sections = {str(k) for k in (payload.get("sections_ok") or [])}
    if sections != {key for key, _label in PRECHECK_SECTIONS}:
        return JSONResponse({"error": "กรุณาติ้กยืนยันรายชื่อให้ครบทุกชุดก่อน"}, status_code=400)
    _check, wrong = STAFF_CHOICE_BY_ID[SIGNATURE_LAYOUT_WRONG]
    numbers = {n for n, _line in signature_layout_items(wrong["text"])}
    answers = payload.get("items") or {}
    # ข้อ (7) เว้นไม่ตอบได้ (อัปเดต 2.10 SIGNATURE_LAYOUT_OPTIONAL) — คำขอที่ตอบแค่ (1)-(6) แบบเดิมยังรับ
    if isinstance(answers, dict):
        answers = {k: v for k, v in answers.items() if v is not None}
    given = {int(k) for k in answers if str(k).isdigit()} if isinstance(answers, dict) else set()
    if (not isinstance(answers, dict)
            or not numbers - SIGNATURE_LAYOUT_OPTIONAL <= given <= numbers
            or len(given) != len(answers)
            or any(v not in ("pass", "fail") for v in answers.values())):
        return JSONResponse({"error": "กรุณาตอบเช็กลิสต์โครงสร้างหน้าลงนามให้ครบทุกข้อก่อน"}, status_code=400)
    failed = sorted(int(k) for k, v in answers.items() if v == "fail")
    # ข้อรายชื่อที่ติ้กว่าผิด (อัปเดต 1.5) — ไม่ส่งมาเลย = ไม่มีข้อไหนผิด ค่าที่ไม่รู้จัก = ปฏิเสธ
    names = payload.get("name_items") or []
    known = {n for n, _kind, _problem in SIGNATURE_NAME_PROBLEMS}
    if (not isinstance(names, list)
            or any(not str(n).isdigit() or int(n) not in known for n in names)):
        return JSONResponse({"error": "ข้อรายชื่อที่ติ้กไม่ถูกต้อง กรุณาโหลดหน้าใหม่แล้วติ้กอีกครั้ง"},
                            status_code=400)
    name_items = sorted({int(n) for n in names})
    # ไฟล์ Turnitin ที่ระบบอ่านค่าไม่ได้ เจ้าหน้าที่ตัดสินที่นี่ (อัปเดต 1.7) — ไม่เลือก = คงข้อส้มเดิม
    # ระบบอ่านค่าได้อยู่แล้ว = ไม่มีส่วนนี้บนหน้า คำตอบที่ส่งมาก็ไม่ใช้
    try:
        turnitin = turnitin_answer(payload.get("turnitin"))
    except ValueError:
        return JSONResponse({"error": "ค่า Overall Similarity ต้องเป็นจำนวนเต็ม 0–100 กรุณากรอกใหม่"},
                            status_code=400)
    if (job.get("turnitin") or {}).get("similarity") is not None or not job.get("turnitin"):
        turnitin = None
    answer = {"failed_items": failed, "name_items": name_items}
    # ข้อที่เว้นไม่ตอบได้ซึ่งตอบแล้ว (อัปเดต 2.10) — ไม่มีคีย์ = ไม่ได้ตอบ (คำตอบหน้าตาเดิม) · ข้อแดงอัตโนมัติขึ้นตามเดิม
    answered_optional = sorted(SIGNATURE_LAYOUT_OPTIONAL & given)
    if answered_optional:
        answer["answered_optional"] = answered_optional
    if turnitin:
        answer["turnitin"] = turnitin
    # ชุดที่ระบบติ้ก "ตรวจแล้ว" ให้ (อัปเดต 1.23) ไว้ตรวจย้อนหลัง — ตอบซ้ำ (ย้อนกลับมาแก้) หน้าใช้คำตอบเดิม ไม่ติ้กทับ
    # จึงคงรายการเดิมไว้ · ไม่มีชุดไหน = ไม่มีคีย์นี้ (คำตอบหน้าตาเดิม)
    previous = job.get("precheck")
    auto_ticks = (list(previous.get("auto_ticks") or []) if previous else
                  sorted(key for key, value in (job.get("sig_auto") or {}).items() if value.get("tick")))
    if auto_ticks:
        answer["auto_ticks"] = auto_ticks
    # คำตอบที่ระบบเสนอของข้อ (4)/(7) ตอนตอบครั้งแรก (อัปเดต 2.10) ไว้ตรวจย้อนหลัง — ตอบซ้ำคงรายการเดิมเหมือน auto_ticks
    auto_items = (dict(previous.get("auto_items") or {}) if previous else
                  {k: v["answer"] for k, v in sorted((job.get("layout_auto") or {}).items())})
    if auto_items:
        answer["auto_items"] = auto_items
    _update_job(job_id, precheck=answer)
    _settle_turnitin(job_id)
    return {"ok": True, **answer}


@app.get("/progress/{job_id}")
def progress(job_id: str):
    job = _get_job(job_id)
    if not job:
        return JSONResponse({"error": "job not found"}, status_code=404)
    if job.get("cancelled"):
        return {"stage": "ยกเลิกแล้ว", "done": True, "error": False, "cancelled": True}
    return {"stage": job["stage"], "done": job["done"],
            "error": bool(job["error"])}


@app.post("/summary/{job_id}")
async def rebuild_summary(job_id: str, request: Request):
    """สร้างข้อความสรุปใหม่ตามผลพิจารณาของเจ้าหน้าที่

    ส้ม/เหลืองที่เจ้าหน้าที่กด "ไม่ผ่าน" จะถูกรวมเข้าไปเป็นรายการที่ต้องแก้ด้วย
    """
    job = _get_job(job_id)
    if not job or not job.get("report"):
        return JSONResponse({"error": "job not found"}, status_code=404)
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    failed = [str(k) for k in (payload.get("failed") or [])][:200]
    passed = [str(k) for k in (payload.get("passed") or [])][:200]
    # จุดที่ระบบตรวจเองไม่ได้ แล้วเจ้าหน้าที่กด "ผิด" (เช่น โครงสร้างหน้าลงนาม)
    staff = [str(k) for k in (payload.get("staff") or [])][:50]
    # ปุ่มแนบข้อกำหนดรูปเล่มอิเล็กทรอนิกส์ (อัปเดต 1.6) — เข้าเฉพาะข้อความสรุป ไม่แตะชีท ผลตรวจ และตัวเลข
    requirements = payload.get("requirements") is True
    # การ์ดแดงที่เจ้าหน้าที่กด "ระบบตรวจผิด" (อัปเดต 1.33) — หายจากข้อความ ตัวเลข และผลตรวจ
    false_alarms = _false_alarm_keys(payload)
    report = job["report"]
    # ส่งผลตรวจที่ปรับแล้วกลับไปด้วย หน้ารายงานใช้เลือกว่าจะโชว์หัวข้อค่าปรับอันไหน
    # (เล่มผ่านกับเล่มที่ต้องแก้ใช้ถ้อยคำคนละชุด) คำนวณฝั่งเดียวกับข้อความสรุปเสมอ
    # ตัวเลขสามกล่องบนหัวรายงานต้องตามคำตัดสินด้วย ไม่ใช่ค้างที่ผลของระบบ —
    # คิดฝั่งเซิร์ฟเวอร์ที่เดียวกับข้อความสรุป ไม่ให้หน้าเว็บนับเอง (นับคนละทางเมื่อไหร่
    # เจ้าหน้าที่จะเห็นตัวเลขที่ขัดกับข้อความสรุปโดยไม่มีอะไรบอกว่าอันไหนถูก)
    return {"plain": plain_summary(report, failed, passed, staff, requirements=requirements,
                                   false_alarms=false_alarms),
            # ข้อความชุดที่จะลงช่องรายละเอียดในชีท (ไม่มีหัวเรื่องกับค่าปรับ) — หน้ารายงาน
            # ที่เปิดเป็นภาษาอังกฤษเอาไปแปลแล้วส่งกลับมาตอนกดบันทึก (ดู _sheet_details)
            "details": sheet_row(report, failed, passed, staff, false_alarms)["details"],
            "verdict": summary_verdict(report, failed=failed, passed=passed,
                                       staff=staff, false_alarms=false_alarms),
            "counts": zone_counts(report, failed=failed, passed=passed,
                                  staff=staff, false_alarms=false_alarms),
            # หัวข้อของเจ้าหน้าที่ที่ต้องกดก่อนบันทึก ตามคำตัดสินตอนนี้ (data-blocks · อัปเดต 1.33)
            "blocks": staff_blocks(report, failed, passed, staff, false_alarms)}


def _false_alarm_keys(payload):
    """คีย์ "RED:<index>" ของปุ่ม "ระบบตรวจผิด" จากหน้าเว็บ — ค่าที่ไม่ใช่รายการถูกเมิน (คีย์แปลกถูกกรองใน checker)"""
    value = payload.get("false_alarms")
    if not isinstance(value, list):
        return []
    return [str(k) for k in value][:FALSE_ALARM_MAX]


def _post_to_sheet(payload):
    """ยิงข้อมูลหนึ่งแถวไปที่ Apps Script แล้วคืนคำตอบที่แปลงเป็น dict แล้ว

    Apps Script ตอบกลับผ่าน redirect เสมอ (302 ไป script.googleusercontent.com)
    urllib ตามให้เองอยู่แล้ว ข้อความผิดพลาดที่คืนไปหน้าเว็บต้องไม่มี URL หรือโทเค็น
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        SHEET_WEBHOOK_URL, data=body,
        # ต้องบอกชื่อผู้เรียก — ปลายทางของ Google ปฏิเสธคำขอที่ไม่มี User-Agent บางกรณี
        headers={"Content-Type": "application/json; charset=utf-8",
                 "User-Agent": "ethesis-checker"})
    with urllib.request.urlopen(request, timeout=SHEET_TIMEOUT) as response:
        raw = response.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except ValueError:
        # ชีทตอบเป็นหน้า HTML = ส่วนใหญ่คือ deploy ผิดแบบ หรือสิทธิ์ไม่ถึง
        return {"ok": False, "code": "bad_answer",
                "error": "ชีทตอบกลับมาในรูปแบบที่อ่านไม่ได้ "
                         "กรุณาตรวจการ deploy ของสคริปต์ในชีท"}


def _sheet_url_problem(url=None):
    """ค่า SHEET_WEBHOOK_URL ผิดรูปตั้งแต่แรกหรือไม่ (คืนข้อความบอกทางแก้ ไม่งั้นคืน "")

    Web app URL ของ Apps Script หน้าตาเป็น
        https://script.google.com/macros/s/<รหัส deployment>/exec
    ค่าที่หยิบมาผิดช่องบ่อยที่สุดคือ "Deployment ID" (ไม่ใช่ลิงก์) ลิงก์หน้าแก้สคริปต์
    และลิงก์ทดสอบที่ลงท้าย /dev ทั้งสามแบบยิงไปแล้วได้ 404 หรือหน้าล็อกอิน
    ซึ่งอ่านแล้วเดาไม่ออกว่าตั้งค่าผิดตรงไหน — ห้ามใส่ค่าจริงลงในข้อความ
    """
    text = SHEET_WEBHOOK_URL if url is None else _clean_url(url)
    if not text.lower().startswith("https://"):
        return "ค่า SHEET_WEBHOOK_URL ต้องเป็นลิงก์ที่ขึ้นต้นด้วย https://"
    if "/macros/s/" not in text:
        return ("ค่า SHEET_WEBHOOK_URL ไม่ใช่ Web app URL ของ Apps Script — ต้องเป็น "
                "https://script.google.com/macros/s/.../exec (คัดลอกจาก Deploy > "
                "Manage deployments ช่อง Web app URL ไม่ใช่ช่อง Deployment ID)")
    if text.endswith("/dev"):
        return ("ค่า SHEET_WEBHOOK_URL เป็นลิงก์ทดสอบที่ลงท้าย /dev ซึ่งต้องล็อกอินก่อน "
                "ให้ใช้ลิงก์ที่ลงท้าย /exec จาก Deploy > Manage deployments")
    if not text.endswith("/exec"):
        return "ค่า SHEET_WEBHOOK_URL ต้องลงท้ายด้วย /exec"
    return ""


def _sheet_failure(err):
    """แปลงข้อผิดพลาดตอนยิงไปหาชีทเป็น (ข้อความ, รหัส) ที่บอกได้ว่าต้องไปแก้ตรงไหน

    เดิมทุกกรณีได้ข้อความเดียวกันว่า "ติดต่อชีทไม่ได้" ซึ่งแยกไม่ออกว่า deploy ผิดแบบ
    ตั้ง URL ผิด หรือเน็ตมีปัญหา — คนละทางแก้กันทั้งนั้น

    ห้ามใส่ URL หรือโทเค็นลงในข้อความ (ข้อความนี้ทั้งขึ้นหน้าจอและลง log)
    """
    tail = " ผลตรวจยังอยู่ กดบันทึกใหม่ได้"
    if isinstance(err, urllib.error.HTTPError):
        status = getattr(err, "code", 0)
        if status in (401, 403):
            return (f"ชีทปฏิเสธคำขอ (รหัส {status}) — ตอน Deploy ต้องตั้ง Who has access "
                    "เป็น Anyone และใช้ URL ที่ลงท้าย /exec ไม่ใช่ /dev", "sheet_denied")
        if status == 404:
            return (f"ไม่พบสคริปต์ตาม URL ที่ตั้งไว้ (รหัส {status}) — ลิงก์ถูกรูปแบบแล้ว "
                    "แต่ Google ไม่รู้จัก มักเกิดจากลบ deployment ทิ้งหรือคัดลอกลิงก์ของ "
                    "deployment เก่า ให้ไป Deploy > Manage deployments แล้วคัดลอก "
                    "Web app URL อันปัจจุบันมาตั้งใหม่", "sheet_not_found")
        return (f"ชีทตอบกลับด้วยรหัส {status}" + tail, "sheet_http")
    if isinstance(err, TimeoutError) or isinstance(getattr(err, "reason", None), TimeoutError):
        return (f"ชีทไม่ตอบภายใน {SHEET_TIMEOUT} วินาที" + tail, "timeout")
    if isinstance(err, ValueError):
        # urlopen โยน ValueError เมื่อ URL ไม่ใช่ลิงก์ (เช่นติดเครื่องหมายคำพูดมาด้วย)
        return ("ค่า SHEET_WEBHOOK_URL ไม่ใช่ลิงก์ที่ถูกต้อง ต้องขึ้นต้นด้วย https:// "
                "และลงท้ายด้วย /exec", "bad_url")
    return ("ติดต่อชีทไม่ได้ (เครือข่ายมีปัญหา)" + tail, "network")


SHEET_DETAILS_MAX = 45000          # ช่องของ Google Sheets รับได้ 50,000 ตัวอักษร
# ข้อความที่เจ้าหน้าที่แก้ด้วยมือ (อัปเดต 1.32.1) — เพดานเดียวกับกล่องแก้ในหน้ารายงาน (SUMMARY_EDIT_MAX)
SHEET_EDITED_MAX = 20000
# อักขระควบคุมทุกตัวยกเว้นขึ้นบรรทัด (\n) — รวม tab, C0, DEL และ C1
_CONTROL_CHARS = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")


def _sheet_edited_text(value):
    """ข้อความที่แก้ด้วยมือจากหน้ารายงาน → ข้อความธรรมดาที่ลงชีทได้ ("" = ใช้ไม่ได้)

    รับเฉพาะ str · \r\n / \r → \n · ตัดอักขระควบคุม · ตัดช่องว่างหัวท้าย · ยาวสุด SHEET_EDITED_MAX
    ข้อความที่ขึ้นต้นด้วย = + - @ ไม่กลายเป็นสูตร — สคริปต์ในชีทเขียนผ่าน asText_ (เติม ' นำหน้า) อยู่แล้ว
    """
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL_CHARS.sub("", text).strip()[:SHEET_EDITED_MAX].strip()
_NUMBERED_LINE = re.compile(r"(?m)^\d+\. ")


def _sheet_details(thai, payload):
    """ข้อความที่จะลงช่องรายละเอียดในชีท ตามภาษาที่หน้ารายงานเปิดอยู่ตอนกดบันทึก

    เจ้าหน้าที่เจอจริง (ก.ย. 2569): เปิดรายงานเป็นภาษาอังกฤษ คัดลอกข้อความอังกฤษ
    ส่งนักศึกษา แต่ช่องในชีทได้ภาษาไทย — คำแปลอังกฤษทำที่หน้าเว็บ (ตาราง TR ใน
    report.html) เซิร์ฟเวอร์มีแต่ฉบับไทย จึงต้องให้หน้าเว็บส่งฉบับที่แปลแล้วมาด้วย

    ยังยึดหลักเดิมว่าชีทกับข้อความที่ส่งนักศึกษาต้องไม่ขัดกัน: รับฉบับอังกฤษต่อเมื่อ
    เล่มถูกส่งกลับแก้ไขจริง (ฉบับไทยไม่ว่าง) และจำนวนข้อเท่ากับฉบับไทยที่เซิร์ฟเวอร์คิดเอง
    ไม่ตรงเมื่อไหร่ใช้ฉบับไทย ไม่ใช่เขียนข้อความที่ตรวจสอบไม่ได้ลงชีท

    อัปเดต 1.32.1 (เจ้าของสั่ง 17 ธ.ค. 2569 "ข้อมูลที่ถูกบันทึกลงชีท ควรจะเป็นข้อความที่แจ้งนักศึกษาที่ปรากฏในระบบ
    ไม่ว่าจะผ่านการแก้ไขมาหรือไม่ก็ตาม"): เจ้าหน้าที่แก้ข้อความของภาษาที่หน้าเปิดอยู่ (summary_edited is True + summary_text)
    = ช่องนี้ได้ข้อความที่แก้ (หน้าเว็บตัดย่อหน้าปิดท้ายที่ไม่ได้แก้ออกให้แล้ว ให้เท่ากับรูปแบบเดิมของช่องนี้)
    ยังเขียนเฉพาะเล่มที่ส่งกลับแก้ไข (ฉบับไทยของระบบไม่ว่าง) เหมือนเดิม · ไม่แก้ = ทางเดิมทุกตัวอักษร
    """
    if not thai:
        return thai
    if payload.get("summary_edited") is True:
        edited = _sheet_edited_text(payload.get("summary_text"))
        if edited:
            return edited
    if str(payload.get("lang") or "") != "en":
        return thai
    english = str(payload.get("details_en") or "").strip()
    if not english or len(english) > SHEET_DETAILS_MAX:
        return thai
    if len(_NUMBERED_LINE.findall(english)) != len(_NUMBERED_LINE.findall(thai)):
        return thai
    return english


@app.post("/sheet/{job_id}")
async def save_to_sheet(job_id: str, request: Request):
    """บันทึกผลตรวจลงชีท "บันทึกการตรวจ E-thesis" (เจ้าหน้าที่กดเอง ไม่บังคับ)

    เซิร์ฟเวอร์คิดค่าทุกช่องเอง หน้าเว็บส่งมาได้แค่คำตัดสินของเจ้าหน้าที่ (ชุดเดียวกับ
    ที่ใช้สร้างข้อความสรุป) จะได้ไม่มีทางที่ชีทกับข้อความที่ส่งนักศึกษาจะขัดกันเอง
    ยกเว้นช่องรายละเอียด: คำแปลอังกฤษ ซึ่งทำได้ที่หน้าเว็บเท่านั้น และข้อความที่เจ้าหน้าที่แก้ด้วยมือ
    (อัปเดต 1.32.1) — ดู _sheet_details
    """
    if not SHEET_ENABLED:
        return JSONResponse({"error": "ระบบยังไม่ได้ตั้งค่าการเชื่อมกับชีท",
                             "code": "not_configured"}, status_code=503)
    # ค่าผิดรูปตั้งแต่แรก = ยิงไปกี่ครั้งก็ไม่ผ่าน บอกตั้งแต่ยังไม่ยิงจะได้ไม่เดาจากรหัส HTTP
    url_problem = _sheet_url_problem()
    if url_problem:
        return JSONResponse({"error": url_problem, "code": "bad_url"}, status_code=503)
    job = _get_job(job_id)
    if not job or not job.get("report"):
        return JSONResponse({"error": "ไม่พบผลตรวจ (อาจหมดอายุ) กรุณาตรวจเล่มใหม่",
                             "code": "gone"}, status_code=404)
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    failed = [str(k) for k in (payload.get("failed") or [])][:200]
    passed = [str(k) for k in (payload.get("passed") or [])][:200]
    staff = [str(k) for k in (payload.get("staff") or [])][:50]
    false_alarms = _false_alarm_keys(payload)
    report = job["report"]

    # เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้ตัดสินข้อสีส้ม/เหลืองให้ครบก่อน แล้วค่อยกดปุ่มนี้
    left = sheet_undecided(report, failed, passed)
    if left:
        return JSONResponse({"error": f"ยังมีข้อที่ยังไม่ได้ตัดสิน {len(left)} ข้อ "
                                      "กรุณากดผ่านหรือไม่ผ่านให้ครบก่อนบันทึกลงชีท",
                             "code": "undecided", "undecided": len(left)}, status_code=400)
    # หัวข้อที่ระบบตรวจเองไม่ได้ (โครงสร้างหน้าลงนาม และค่าปรับ) ต้องกดให้ครบเช่นกัน
    # ไม่งั้นช่องผลการพิจารณาจะได้ "เสร็จสิ้น" ทั้งที่อาจต้องเป็น "แจ้งค่าปรับ"
    pending = sheet_staff_pending(report, failed, passed, staff, false_alarms)
    if pending:
        names = ", ".join(str(check.get("item") or "") for check in pending)
        return JSONResponse({"error": f"ยังไม่ได้เลือกหัวข้อของเจ้าหน้าที่: {names} "
                                      "กรุณาเลือกให้ครบก่อนบันทึกลงชีท",
                             "code": "staff_pending",
                             "pending": [str(check.get("item") or "") for check in pending]},
                            status_code=400)

    student_id = str((job.get("approved") or {}).get("student_id") or "").strip()
    if not student_id:
        return JSONResponse({"error": "ไม่มีรหัสนักศึกษาในข้อมูลอนุมัติ จึงหาแถวในชีทไม่ได้",
                             "code": "no_student_id"}, status_code=400)
    # การ์ดแดงที่กด "ระบบตรวจผิด" ไม่เข้าผลการพิจารณา / Pass or not / ช่องติ๊ก / note / รายละเอียด (อัปเดต 1.33)
    row = sheet_row(report, failed, passed, staff, false_alarms)
    # อัปเดต 1.32: ข้อความถึงนักศึกษาถูกแก้ด้วยมือบนหน้ารายงาน — เครื่องหมายในช่องข้อความสั้นถัดจาก Other
    # (ช่องเดิม ไม่ต้องแก้สคริปต์ในชีท) · ผลการพิจารณา / Pass or not / ช่องติ๊ก ยังคิดจากคำตัดสิน (row เดิม)
    # ช่องรายละเอียดได้ข้อความที่แก้ตั้งแต่ 1.32.1 (ดู _sheet_details ข้างล่าง)
    if payload.get("summary_edited") is True:
        row = {**row, "note": " / ".join(part for part in (row["note"], SHEET_NOTE_EDITED) if part)}
    try:
        answer = await asyncio.to_thread(_post_to_sheet, {
            "token": SHEET_WEBHOOK_TOKEN,
            "student_id": student_id,
            # กรอกไว้ตั้งแต่หน้าแบบฟอร์มแล้ว (ขั้น "วันดำเนินการ") หน้ารายงานส่งมาไม่ได้
            # วันที่เข้าคิวใช้ชี้ว่าแถวไหน (นักศึกษาคนเดียวส่งได้หลายรอบในเดือนเดียวกัน)
            # ส่วนวันที่ตรวจเขียนลงชีทให้เลย ตามที่เจ้าหน้าที่กรอก
            "queue_date": _iso_date(job.get("queue_date")),
            "checked_date": _iso_date(job.get("checked_date")),
            "decision": row["decision"],
            "pass_or_not": row["pass_or_not"],
            "flags": row["flags"],
            "note": row["note"],
            # รายละเอียดที่ส่งให้นักศึกษาแก้ไข — ว่างเมื่อเล่มไม่ได้ถูกส่งกลับแก้ไข
            # และช่องว่างแปลว่า "ไม่ต้องเขียน" ไม่ใช่ "เขียนทับด้วยค่าว่าง"
            # ภาษาเดียวกับที่หน้ารายงานเปิดอยู่ (เจ้าหน้าที่คัดลอกฉบับนั้นส่งนักศึกษา)
            "details": _sheet_details(row["details"], payload),
            "overwrite": bool(payload.get("overwrite")),
            # รุ่นระบบที่บันทึกแถวนี้ (อัปเดต 2.5 เจ้าของเลือก 24 ธ.ค. 2569 = คอลัมน์ "รุ่นระบบ" ท้ายตาราง)
            # ไม่มีเลขรุ่น (ติดตั้งแบบไม่มีแท็ก) ใช้เลข commit แทน · สคริปต์ในชีทรุ่นเก่าไม่รู้จักคีย์นี้ = ข้ามไปเอง
            "app_release": APP_RELEASE or APP_VERSION,
        })
    except Exception as err:                      # noqa: BLE001 — ต้องไม่ล้มทั้งหน้า
        message, code = _sheet_failure(err)
        # ลง log ของเซิร์ฟเวอร์ด้วย เจ้าหน้าที่จะได้ส่งสาเหตุมาได้โดยไม่ต้องส่ง URL
        print(f"[sheet] {code}: {type(err).__name__}", flush=True)
        return JSONResponse({"error": message, "code": code}, status_code=502)
    if not answer.get("ok"):
        return JSONResponse({"error": str(answer.get("error") or "บันทึกลงชีทไม่สำเร็จ"),
                             "code": str(answer.get("code") or "sheet_error"),
                             "needs_overwrite": bool(answer.get("needs_overwrite")),
                             "queues": [str(q) for q in (answer.get("queues") or [])][:20],
                             "current": str(answer.get("current") or "")}, status_code=409
                            if answer.get("needs_overwrite") else 400)
    # สคริปต์ในชีทเป็นคนละเวอร์ชันกับที่ repo มี = ยังไม่ได้ deploy ตัวล่าสุด
    # (หรือ deploy เป็น URL ใหม่แล้วลืมแก้ค่าในระบบ) ต้องบอกตอนที่กด ไม่ใช่ให้ไปเจอเอง
    # สถิติ "ระบบตรวจผิด" (อัปเดต 1.33) — บันทึกเมื่อชีทบันทึกสำเร็จเท่านั้น · แค่วันที่ rule_id case รุ่นระบบ (false_alarm_log)
    false_alarm_log.record(false_alarm_issues(report, false_alarms), APP_RELEASE or APP_VERSION)
    live = str(answer.get("script_version") or "")
    stale = bool(live and SHEET_SCRIPT_VERSION and live != SHEET_SCRIPT_VERSION)
    return {"ok": True, "tab": str(answer.get("tab") or ""), "row": answer.get("row"),
            "queue": str(answer.get("queue") or ""),
            "script_version": live, "expected_script_version": SHEET_SCRIPT_VERSION,
            "stale_script": stale,
            # ช่องที่แท็บนั้นไม่มีหัวตาราง = ติ๊กไม่ลง ต้องบอก ไม่ใช่ปล่อยให้หายเงียบ ๆ
            "missing": [str(name) for name in (answer.get("missing") or [])][:20],
            "decision": row["decision"], "flags": row["flags"], "note": row["note"]}


@app.get("/result/{job_id}", response_class=HTMLResponse)
def result(request: Request, job_id: str):
    _prune_jobs()   # รายงานหมดอายุแล้วต้องไม่เปิดได้ แม้ตัวกวาดยังไม่ถึงรอบ
    job = _get_job(job_id)
    if not job:
        return HTMLResponse("<h3>ไม่พบผลตรวจ (อาจหมดอายุ)</h3><a href='/'>← ตรวจใหม่</a>", status_code=404)
    if job.get("cancelled"):
        return _cancelled_page(job)
    # ต้องตรวจหน้าลงนามก่อนเสมอ (อัปเดต 1.4) — เปิดลิงก์ผลตรวจตรง ๆ โดยยังไม่ได้ตรวจ ถูกพาไปหน้าต่างนั้น
    # งานจาก /check รุ่น 1.4 มีคีย์ "precheck" ตั้งต้นเป็น None — งานที่ไม่มีคีย์นี้ (ผลตรวจที่ระบบอื่นสร้างไว้) เปิดได้ตามเดิม
    if "precheck" in job and job["precheck"] is None and not job["error"]:
        return RedirectResponse(url=f"/precheck/{job_id}", status_code=303)
    if not job["done"]:
        return HTMLResponse("<h3>ยังตรวจไม่เสร็จ</h3><a href='javascript:history.back()'>← กลับ</a>", status_code=202)
    if job["error"]:
        return HTMLResponse(
            "<h2>เกิดข้อผิดพลาดระหว่างตรวจ</h2>"
            "<p>ระบบไม่สามารถอ่านหรือตรวจไฟล์นี้ได้ กรุณาตรวจว่าไฟล์ PDF เปิดได้ตามปกติแล้วลองใหม่</p>"
            f"<p>รหัสงาน: <code>{job_id}</code></p>"
            "<a href='/'>&larr; กลับไปตรวจใหม่</a>", status_code=500)
    # คำแปลของถ้อยคำที่เจ้าหน้าที่แก้ (อัปเดต 1.31) — ตัวแปลของหน้ารายงานใช้ก่อนตาราง TR
    en_overrides = {}
    for zone_items in (job["report"].get("issues_by_zone") or {}).values():
        for issue in zone_items:
            en_overrides.update(issue.get("en_overrides") or {})
    return templates.TemplateResponse(request=request, name="report.html", context={
        "report": job["report"], "zone_label": ZONE_LABEL, "job_id": job_id, "en_overrides": en_overrides,
        "pdf_name": job["pdf_name"], "student": job.get("approved") or {},
        # วันดำเนินการที่เจ้าหน้าที่กรอกไว้ตอนสั่งตรวจ — แสดงบนหัวรายงานให้เทียบกับชีทได้
        "queue_date": _date_label(job.get("queue_date")),
        "checked_date": _date_label(job.get("checked_date")),
        "submitted_date": _date_label(job.get("submitted_date")),
        "precheck": job.get("precheck") or {},
        "fee": _fee_view(job.get("late_fee")),
        "layout_items": _layout_items(),
        "name_items": _layout_items(SIGNATURE_NAMES_WRONG),
        "has_book": _book_path(job) is not None,
        "has_turnitin": _turnitin_path(job) is not None,
        "sheet_enabled": SHEET_ENABLED,
        # ย่อหน้าของปุ่มแนบข้อกำหนด สองภาษา — หน้าผลตรวจใช้คู่นี้แปลทั้งก้อนตอนสลับภาษา
        "requirements": {"th": REQUIREMENTS_TEXT, "en": REQUIREMENTS_TEXT_EN},
    })


def _book_path(job):
    """ไฟล์รูปเล่มของผลตรวจนี้ที่ยังอยู่บนดิสก์ หรือ None"""
    path = (job or {}).get("pdf_path")
    return Path(path) if path and Path(path).is_file() else None


@app.get("/book/{job_id}")
def book_file(job_id: str):
    """เปิดไฟล์รูปเล่มที่ตรวจ ในแท็บใหม่ด้วยตัวอ่าน PDF ของเบราว์เซอร์

    อยู่หลังด่านล็อกอินเหมือนทุกหน้า (require_login) และหาไฟล์จาก job เท่านั้น ไม่รับ
    ชื่อไฟล์จากคำขอ จึงเปิดไฟล์อื่นบนเครื่องไม่ได้ ห้ามแคช เพราะเป็นงานที่ยังไม่เผยแพร่
    """
    _prune_jobs()   # ไฟล์หมดอายุแล้วต้องไม่เปิดได้ แม้ตัวกวาดยังไม่ถึงรอบ
    job = _get_job(job_id)
    path = _book_path(job)
    if path is None:
        return HTMLResponse(
            "<h3>ไม่พบไฟล์รูปเล่มแล้ว</h3>"
            f"<p>ระบบเก็บไฟล์ไว้ไม่เกิน {JOB_TTL // 3600} ชั่วโมงหลังตรวจ และเก็บเฉพาะเล่มล่าสุด "
            "กรุณาตรวจเล่มนี้ใหม่อีกครั้งเพื่อเปิดดูไฟล์</p>"
            "<a href='/'>&larr; กลับไปตรวจใหม่</a>", status_code=404)
    return FileResponse(
        path, media_type="application/pdf",
        filename=job.get("pdf_name") or "book.pdf", content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def _turnitin_path(job):
    """ไฟล์ Turnitin ของผลตรวจนี้ที่ยังอยู่บนดิสก์ หรือ None"""
    path = (job or {}).get("turnitin_path")
    return Path(path) if path and Path(path).is_file() else None


@app.get("/turnitin/{job_id}")
def turnitin_file(job_id: str):
    """เปิดไฟล์ผลตรวจ Turnitin ที่แนบมา ในแท็บใหม่ — กติกาเดียวกับ /book (หาไฟล์จาก job เท่านั้น ห้ามแคช)"""
    _prune_jobs()
    job = _get_job(job_id)
    path = _turnitin_path(job)
    if path is None:
        return HTMLResponse(
            "<h3>ไม่พบไฟล์ Turnitin แล้ว</h3>"
            f"<p>ระบบเก็บไฟล์ไว้ไม่เกิน {JOB_TTL // 3600} ชั่วโมงหลังตรวจ และเก็บเฉพาะเล่มล่าสุด "
            "กรุณาตรวจเล่มนี้ใหม่อีกครั้งเพื่อเปิดดูไฟล์</p>"
            "<a href='/'>&larr; กลับไปตรวจใหม่</a>", status_code=404)
    return FileResponse(
        path, media_type="application/pdf",
        filename=((job.get("turnitin") or {}).get("name") or "turnitin.pdf"),
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# ปิดระบบที่รันเบื้องหลังในเครื่อง (ปิดระบบตรวจเล่ม.bat → tools/run_local.py --stop) — เจ้าของขอ 15 ต.ค. 2569
# ให้ระบบรันโดยไม่มีหน้าต่างดำ จึงไม่มีหน้าต่างให้ปิด · เปิดใช้เฉพาะเมื่อตัวเปิดระบบส่ง ETHESIS_STOP_TOKEN
# (สุ่มใหม่ทุกครั้งที่เปิด เก็บใน .run/server.json ของเครื่องนั้น) ไม่มีค่านี้ = 404 เหมือนไม่มีเส้นทางนี้
# ลบไฟล์เล่มที่เก็บไว้ก่อนออกทันที — os._exit ข้าม atexit จึงต้องลบเอง
LOCAL_STOP_TOKEN = os.getenv("ETHESIS_STOP_TOKEN", "")


@app.post("/local-stop")
def local_stop(request: Request):
    if not LOCAL_STOP_TOKEN:
        raise HTTPException(status_code=404)
    if not hmac.compare_digest(request.headers.get("X-Stop-Token", ""), LOCAL_STOP_TOKEN):
        raise HTTPException(status_code=403)
    _remove_book_folder(BOOKS_DIR)
    threading.Timer(0.3, os._exit, args=(0,)).start()
    return {"stopping": True}


# ปิดตัวเองเมื่อปิดหน้าระบบหมดแล้ว (เจ้าของตกลง 15 ต.ค. 2569 · ปิดหน้าแล้ว 1 นาที) — ผู้ใช้ปิดเบราว์เซอร์แล้ว
# นึกว่าระบบปิดแล้ว ไฟล์เล่มจึงค้างอยู่ในเครื่อง · ปิดแบบเดียวกับ /local-stop (ลบไฟล์เล่มก่อนออก)
# ทุกหน้าของระบบ (templates/_alive.html) มีรหัสหน้าของตัวเอง ยิง /alive?page=<รหัส> ทุก 60 วินาที และตอนปิด/ออก
# จากหน้ายิง /alive?page=<รหัส>&bye=1 · ระบบจำว่าหน้าไหนยังเปิดอยู่ — ยังมีหน้าเปิด = ไม่ปิด ไม่มีหน้าเปิดแล้ว
# และไม่มีคำขอใดเข้ามาครบ IDLE_STOP_SECONDS = ปิด
# ทำไมไม่ใช้แค่ "เงียบครบ 1 นาที": แท็บที่ซ่อนอยู่นาน เบราว์เซอร์หน่วงตัวจับเวลาเหลือนาทีละครั้ง สัญญาณช้าไม่กี่วินาที
# ระบบจะปิดใส่เจ้าหน้าที่ที่แค่สลับไปทำงานแท็บอื่น จึงนับ "หน้าที่ยังเปิด" แทน · หน้าที่หายไปโดยไม่บอกลา
# (เบราว์เซอร์ค้าง/ถูกฆ่า แท็บถูกพัก) ถือว่าปิดแล้วเมื่อเงียบเกิน PAGE_LOST_SECONDS
# ห้ามปิดระหว่างตรวจ/อัปโหลด: งานที่ยังตรวจไม่เสร็จหรือคำขอที่ยังไม่จบ นับเป็นการใช้งานตลอด
# ทำงานเฉพาะตอนรันเบื้องหลังจากตัวเปิดระบบ (มี ETHESIS_STOP_TOKEN) — แบบ --foreground ปิดที่หน้าต่างเหมือนเดิม
IDLE_STOP_SECONDS = _positive_env_int("ETHESIS_IDLE_MINUTES", 1) * 60
PAGE_LOST_SECONDS = 10 * 60
IDLE_CHECK_SECONDS = 10
# รอบตรวจห่างกันเกินนี้ = เครื่องเพิ่งตื่นจาก sleep ให้นับใหม่ ไม่ปิดใส่หน้าเว็บที่ยังไม่ทันส่งสัญญาณ
IDLE_WAKE_GAP_SECONDS = 60
# /health ตัวเปิดระบบใช้เช็กว่าระบบขึ้นหรือยัง ไม่ใช่คนใช้งาน
IDLE_QUIET_PATHS = {"/health", "/local-stop"}
MAX_OPEN_PAGES = 200
_PAGE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_ACTIVITY_LOCK = threading.Lock()
_activity = {"last": time.monotonic(), "in_flight": 0}
_open_pages = {}      # รหัสหน้า -> เวลาที่ส่งสัญญาณล่าสุด


def _mark_alive(now=None):
    """เริ่มนับใหม่ทั้งหมด — หน้าที่เปิดอยู่ทุกหน้านับว่าเพิ่งส่งสัญญาณ"""
    now = time.monotonic() if now is None else now
    with _ACTIVITY_LOCK:
        _activity["last"] = now
        for page in _open_pages:
            _open_pages[page] = now


@app.middleware("http")
async def track_activity(request: Request, call_next):
    if request.url.path in IDLE_QUIET_PATHS:
        return await call_next(request)
    with _ACTIVITY_LOCK:
        _activity["in_flight"] += 1
        _activity["last"] = time.monotonic()
    try:
        return await call_next(request)
    finally:
        with _ACTIVITY_LOCK:
            _activity["in_flight"] -= 1
            _activity["last"] = time.monotonic()


@app.post("/alive")
def alive(page: str = "", bye: str = ""):
    """หน้าเว็บบอกว่ายังเปิดอยู่ (หรือกำลังปิด เมื่อ bye=1) — ไม่ต้องล็อกอิน (หน้าล็อกอินก็ต้องส่งได้)
    และไม่บอกอะไรเกี่ยวกับเล่ม"""
    if _PAGE_ID.fullmatch(page):
        now = time.monotonic()
        with _ACTIVITY_LOCK:
            if bye:
                _open_pages.pop(page, None)
            elif page in _open_pages or len(_open_pages) < MAX_OPEN_PAGES:
                _open_pages[page] = now
    return {"alive": True}


def _checks_running():
    with JOBS_LOCK:
        return any(not job.get("done") for job in JOBS.values())


def _idle_should_stop(now):
    """ถึงเวลาปิดหรือยัง: ไม่มีหน้าเปิดอยู่ และไม่มีคำขอใดเข้ามาครบ IDLE_STOP_SECONDS
    ระหว่างตรวจ/อัปโหลดนับเป็นการใช้งานตลอด จึงนับเวลาต่อจากตรวจเสร็จ ไม่ใช่ปิดทันทีที่เสร็จ"""
    with _ACTIVITY_LOCK:
        for page, seen in list(_open_pages.items()):
            if now - seen > PAGE_LOST_SECONDS:
                del _open_pages[page]
        if _activity["in_flight"] > 0 or _checks_running():
            _activity["last"] = now
            return False
        if _open_pages:
            return False
        return now - _activity["last"] >= IDLE_STOP_SECONDS


def _idle_tick(previous, now):
    """หนึ่งรอบของตัวเฝ้า: คืน True เมื่อถึงเวลาปิด"""
    if now - previous > IDLE_WAKE_GAP_SECONDS:
        _mark_alive(now)
        return False
    return _idle_should_stop(now)


def _stop_when_idle():
    try:
        print("ปิดระบบอัตโนมัติ: ไม่มีหน้าเว็บของระบบเปิดอยู่", flush=True)
    except Exception:
        pass  # เขียน log ไม่ได้ต้องไม่ขวางการลบเล่มและการปิดระบบ
    _remove_book_folder(BOOKS_DIR)
    os._exit(0)


def _watch_idle_forever(sleep=time.sleep, clock=time.monotonic, stop=_stop_when_idle):
    previous = clock()
    while True:
        sleep(IDLE_CHECK_SECONDS)
        now = clock()
        try:
            if _idle_tick(previous, now):
                stop()
                return
        except Exception:
            traceback.print_exc()
        previous = now


if LOCAL_STOP_TOKEN:
    threading.Thread(target=_watch_idle_forever, name="idle-stop", daemon=True).start()


# อัปเดตจากหน้าเว็บ (เจ้าของขอ 16 ต.ค. 2569 ให้เหมือนระบบปรับเอกสาร): หน้าแรกถาม /update/check ว่ามีรุ่นที่ออกแล้ว
# แต่เครื่องนี้ยังไม่มีไหม (release_check.py · git fetch แท็กจาก GitHub · จำผลไว้ UPDATE_CHECK_SECONDS)
# กด "อัปเดตเลย" = /update/apply เปิดตัวอัปเดตตัวเดียวกับ อัปเดตระบบตรวจเล่ม.bat (tools/run_local.py --update
# --from-app) เป็น process ไม่มีหน้าต่าง — ตัวอัปเดตปิดระบบนี้ (/local-stop) ติดตั้ง แล้วเปิดรุ่นใหม่เอง
# หน้าเว็บรอจน /health บอกเลขรุ่นใหม่แล้วโหลดหน้าใหม่ · ผลของตัวอัปเดตอยู่ที่ .run/update.json (/update/status)
# สั่งอัปเดตได้เฉพาะตอนรันเบื้องหลังจากตัวเปิดระบบ (มี LOCAL_STOP_TOKEN) และไม่มีเล่มกำลังตรวจอยู่
UPDATE_CHECK_SECONDS = 30 * 60
UPDATE_STATE = BASE / ".run" / "update.json"
_update_cache = {"at": None, "result": None}
_UPDATE_LOCK = threading.Lock()


def _update_flags():
    """ตัวอัปเดตไม่มีหน้าต่าง และไม่อยู่กลุ่มเดียวกับระบบ — ระบบปิดแล้วตัวอัปเดตยังทำงานต่อได้"""
    if os.name != "nt":
        return {"start_new_session": True}
    return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}


@app.get("/update/check")
def update_check():
    now = time.monotonic()
    with _UPDATE_LOCK:
        cached = _update_cache["result"]
        if cached is None or now - _update_cache["at"] > UPDATE_CHECK_SECONDS:
            cached = release_check.check(BASE)
            _update_cache.update(at=now, result=cached)
    return {**cached, "can_apply": bool(LOCAL_STOP_TOKEN)}


@app.post("/update/apply")
def update_apply():
    if not LOCAL_STOP_TOKEN:
        raise HTTPException(status_code=409,
                            detail="ระบบนี้ไม่ได้เปิดด้วยตัวเปิดระบบ — ดับเบิลคลิก อัปเดตระบบตรวจเล่ม.bat เพื่ออัปเดต")
    if _checks_running():
        raise HTTPException(status_code=409, detail="มีเล่มกำลังตรวจอยู่ รอตรวจเสร็จก่อนแล้วกดอัปเดตอีกครั้ง")
    UPDATE_STATE.parent.mkdir(exist_ok=True)
    UPDATE_STATE.write_text(json.dumps({"state": "running", "message": ""}), encoding="utf-8")
    with open(UPDATE_STATE.parent / "update.log", "w", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, str(BASE / "tools" / "run_local.py"), "--update", "--from-app"],
                         cwd=BASE, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         close_fds=True, **_update_flags())
    return {"started": True}


@app.get("/update/status")
def update_status():
    try:
        data = json.loads(UPDATE_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"state": "", "message": ""}
    return {"state": str(data.get("state", "")), "message": str(data.get("message", ""))}


@app.get("/health")
def health():
    # เปิดได้โดยไม่ต้องล็อกอิน — Render ใช้เช็กว่าบริการขึ้น และหลัง deploy เปิดดูเองได้เลย
    # version คือรหัส commit 7 ตัว (ไม่ใช่ความลับ) ไว้เทียบกับ commit ที่ push · python คือเวอร์ชัน
    # ที่เครื่องจริงใช้รันอยู่ ไว้เทียบกับที่ CI ทดสอบ · started คือเวลาที่ process นี้เริ่มทำงาน
    # release คือเลขอัปเดตที่ติดตั้งอยู่ ("1.0" · ว่าง = ไม่มีแท็ก v*) ไว้เทียบระหว่างเครื่อง
    return {"status": "ok", "version": APP_VERSION, "release": APP_RELEASE,
            "python": platform.python_version(),
            "started": APP_STARTED_AT.isoformat(timespec="seconds")}
