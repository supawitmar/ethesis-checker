"""ความปลอดภัยของหน้าเว็บ (อัปเดต 2.4.3 · เจ้าของสั่ง 23 ธ.ค. 2569 "ความปลอดภัยเป็น 2.4.3") · รหัสผ่านสมมุติทั้งหมด

S1 แพ็กเกจเว็บไม่มีช่องโหว่ที่รู้จัก + pip-audit ใน CI · S3 จำกัดการเดารหัสหน้าเข้าสู่ระบบ ·
S4 ตรวจ Host header (กัน DNS rebinding) · S5 security header ทุกหน้า HTML
"""
import os
import re
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

os.environ.setdefault("MAX_UPLOAD_MB", "1")
os.environ.setdefault("APP_PASSWORD", "test-password")

from fastapi.testclient import TestClient

import main

ROOT = Path(main.__file__).parent
sys.path.insert(0, str(ROOT / "tools"))
import run_local  # noqa: E402


def _reset_login_fails():
    with main._LOGIN_LOCK:
        main._LOGIN_FAILS.update(count=0, until=0.0)


def _version(text):
    return tuple(int(part) for part in re.findall(r"\d+", text))


class Update243Packages(unittest.TestCase):
    """S1 — รุ่นที่ตรึงไว้ต้องไม่ต่ำกว่ารุ่นที่แก้ช่องโหว่ที่เปิดเผยแล้ว · ตัวเลขรุ่นจริงมาจาก pip-audit (ดู QA)"""

    MINIMUM = {"starlette": "0.40.0", "python-multipart": "0.0.18", "jinja2": "3.1.6", "pdfplumber": "0.11.8"}

    def _pins(self):
        pins = {}
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==(\S+)", line.strip())
            if m:
                pins[m.group(1).lower()] = m.group(2)
        return pins

    def test_web_packages_are_past_the_known_fixes(self):
        pins = self._pins()
        for name, minimum in self.MINIMUM.items():
            self.assertIn(name, pins, name)
            self.assertGreaterEqual(_version(pins[name]), _version(minimum), name)

    def test_ci_fails_on_a_known_vulnerability(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertRegex(ci, r"pip-audit[^\n]*-r requirements\.txt")
        self.assertIn("pip install pip-audit==", ci)

    def test_requirements_files_are_ascii_only(self):
        """pip 24 ของ Python 3.11 บน Windows อ่านไฟล์ด้วย encoding ของเครื่อง — อักษรไทยในคอมเมนต์ทำติดตั้งพังทุกครั้ง (มีมาตั้งแต่ 2.0)"""
        for name in ("requirements.txt", "requirements-dev.txt"):
            data = (ROOT / name).read_bytes()
            self.assertTrue(data.isascii(), name)

    def test_the_launcher_reinstalls_when_requirements_change(self):
        """เครื่องที่กดอัปเดตติดตั้งแพ็กเกจใหม่เอง (ensure_venv ดูลายนิ้วมือ requirements.txt)"""
        old = "fastapi==0.115.0\nuvicorn[standard]==0.30.6\npdfplumber==0.11.4\n"
        self.assertNotEqual(run_local.requirements_hash(), __import__("hashlib").sha256(old.encode()).hexdigest())

    def test_the_offline_fallback_accepts_old_and_new_multipart(self):
        """ติดตั้งไม่สำเร็จ (ไม่มีเน็ต) แต่แพ็กเกจหลักมีอยู่ = เปิดระบบต่อ — ชื่อ python_multipart (ใหม่) หรือ multipart (เก่า)"""
        self.assertIn("python_multipart", run_local.CORE_IMPORTS)
        self.assertIn("import multipart", run_local.CORE_IMPORTS)
        exec(compile(run_local.CORE_IMPORTS, "<core>", "exec"), {})


class Update243LoginThrottle(unittest.TestCase):
    """S3 — ผิดครบ 5 ครั้ง = รอ 30 วินาที แล้วเท่าตัว สูงสุด 15 นาที · นับครบแม้ยิงพร้อมกัน · ถูก = นับใหม่ · ไม่ล็อกถาวร"""

    def setUp(self):
        _reset_login_fails()
        self.addCleanup(_reset_login_fails)

    def test_the_wait_doubles_up_to_the_cap_and_a_correct_password_resets(self):
        t = 1000.0
        for _ in range(main.LOGIN_FREE_TRIES - 1):
            self.assertEqual((False, 0), main.login_attempt("made-up-wrong", now=t))
        self.assertEqual((False, 0), main.login_attempt("made-up-wrong", now=t))    # ครั้งที่ 5 ยังตอบว่าผิดตามปกติ
        self.assertEqual((False, 30), main.login_attempt(main.APP_PASSWORD, now=t))  # ระหว่างรอ รหัสถูกก็ไม่เทียบ
        waits = []
        for _ in range(8):
            t += 2000
            main.login_attempt("made-up-wrong", now=t)
            waits.append(main.login_attempt("made-up-wrong", now=t)[1])
        self.assertEqual([60, 120, 240, 480, 900, 900, 900, 900], waits)
        t += 1000
        self.assertEqual((True, 0), main.login_attempt(main.APP_PASSWORD, now=t))
        self.assertEqual({"count": 0, "until": 0.0}, main._LOGIN_FAILS)

    def test_concurrent_wrong_passwords_are_all_counted(self):
        """ของเดิม: ผิดพร้อมกัน 10 ครั้งเสร็จใน 0.8 วินาที ไม่มีครั้งไหนโดนหน่วง"""
        client = TestClient(main.app)

        def wrong(_):
            return client.post("/login", data={"password": "made-up-wrong", "next": "/"}, follow_redirects=False)

        with ThreadPoolExecutor(max_workers=10) as pool:
            codes = sorted(r.status_code for r in pool.map(wrong, range(10)))
        self.assertEqual([401] * main.LOGIN_FREE_TRIES + [429] * (10 - main.LOGIN_FREE_TRIES), codes)
        self.assertEqual(main.LOGIN_FREE_TRIES, main._LOGIN_FAILS["count"])

    def test_the_blocked_page_says_how_long_to_wait(self):
        client = TestClient(main.app)
        for _ in range(main.LOGIN_FREE_TRIES):
            last = client.post("/login", data={"password": "made-up-wrong", "next": "/"}, follow_redirects=False)
        self.assertEqual(401, last.status_code)
        self.assertIn("กรุณารอ 30 วินาทีแล้วลองใหม่", last.text)
        blocked = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        self.assertEqual(429, blocked.status_code)
        self.assertIn("ใส่รหัสผ่านผิดหลายครั้ง กรุณารอ", blocked.text)
        self.assertTrue(blocked.headers["Retry-After"].isdigit())
        self.assertNotIn("ethesis_session", blocked.headers.get("set-cookie", ""))

    def test_the_wait_ends_by_itself(self):
        client = TestClient(main.app)
        for _ in range(main.LOGIN_FREE_TRIES):
            client.post("/login", data={"password": "made-up-wrong", "next": "/"}, follow_redirects=False)
        with mock.patch.object(main.time, "time", return_value=time.time() + main.LOGIN_FIRST_WAIT + 1):
            ok = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        self.assertEqual(303, ok.status_code)

    def test_another_site_cannot_lock_the_owner_out(self):
        """เว็บภายนอกที่เปิดในเบราว์เซอร์เดียวกันส่งฟอร์มรหัสผิดมาได้ — ต้องถูกปฏิเสธก่อนนับ (รหัสถูกที่มาข้ามเว็บก็ปฏิเสธ)"""
        client = TestClient(main.app)
        for site in ("cross-site", "same-site", "Cross-Site"):
            for _ in range(20):
                response = client.post("/login", data={"password": "made-up-wrong", "next": "/"},
                                       headers={"sec-fetch-site": site}, follow_redirects=False)
                self.assertEqual(403, response.status_code, site)
            self.assertIn(main.LOGIN_CROSS_SITE_MESSAGE, response.text)
            self.assertEqual({"count": 0, "until": 0.0}, main._LOGIN_FAILS, site)
            correct = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"},
                                  headers={"sec-fetch-site": site}, follow_redirects=False)
            self.assertEqual(403, correct.status_code, site)
            self.assertNotIn("ethesis_session", correct.headers.get("set-cookie", ""))
        self.assertEqual(303, client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"},
                                          headers={"sec-fetch-site": "same-origin"}, follow_redirects=False).status_code)

    def test_our_own_form_typed_urls_and_old_clients_count_as_before(self):
        """same-origin = ฟอร์มของระบบ · none = พิมพ์เอง · ไม่มี header = เบราว์เซอร์เก่า/TestClient/curl — นับตามเดิม
        (ฟอร์มของระบบส่ง Origin: null เพราะ Referrer-Policy: no-referrer — ห้ามใช้ Origin ตัดสิน)"""
        client = TestClient(main.app)
        for count, headers in enumerate(({"sec-fetch-site": "same-origin", "origin": "null"}, {"sec-fetch-site": "none"}, {}), 1):
            response = client.post("/login", data={"password": "made-up-wrong", "next": "/"},
                                   headers=headers, follow_redirects=False)
            self.assertEqual(401, response.status_code, headers)
            self.assertEqual(count, main._LOGIN_FAILS["count"], headers)
        ok = client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"},
                         headers={"sec-fetch-site": "same-origin", "origin": "null"}, follow_redirects=False)
        self.assertEqual(303, ok.status_code)

    def test_the_password_is_not_logged(self):
        import inspect
        source = inspect.getsource(main.login) + inspect.getsource(main.login_attempt)
        for call in ("print(", "logging.", "logger.", "_log_install(", "traceback."):
            self.assertNotIn(call, source)


class Update243TrustedHost(unittest.TestCase):
    """S4 — Host แปลก = 400 · 127.0.0.1 / localhost ทุกพอร์ต · testserver ของ TestClient · ALLOWED_HOSTS · Render"""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

    def test_a_strange_host_gets_400(self):
        for path in ("/login", "/", "/rules", "/static/none.css"):
            response = self.client.get(path, headers={"host": "attacker.example"}, follow_redirects=False)
            self.assertEqual(400, response.status_code, path)
        response = self.client.post("/login", data={"password": main.APP_PASSWORD}, headers={"host": "attacker.example"})
        self.assertEqual(400, response.status_code)

    def test_local_hosts_on_any_port_work(self):
        for host in ("127.0.0.1", "127.0.0.1:8765", "localhost:51234", "testserver"):
            self.assertEqual(200, self.client.get("/login", headers={"host": host}).status_code, host)

    def test_health_and_local_stop_still_reach_the_app(self):
        """ตัวอัปเดตเรียก /health · ตัวปิดระบบยิง /local-stop ที่ 127.0.0.1 (ไม่มีกุญแจ = 403/404 ของเดิม ไม่ใช่ 400)"""
        self.assertEqual(200, self.client.get("/health", headers={"host": "127.0.0.1:8765"}).status_code)
        self.assertEqual(200, self.client.get("/health", headers={"host": "internal.example"}).status_code)
        stop = self.client.post("/local-stop", headers={"host": "127.0.0.1:8765"})
        self.assertIn(stop.status_code, (403, 404))

    def test_extra_hosts_from_the_environment(self):
        hosts = main.allowed_hosts({"ALLOWED_HOSTS": "Checker.Example.org:443, *.made-up.test https://x.example.net/",
                                    "RENDER_EXTERNAL_HOSTNAME": "made-up.onrender.com"})
        self.assertEqual(["127.0.0.1", "localhost", "testserver", "checker.example.org", "*.made-up.test",
                          "x.example.net", "made-up.onrender.com"], hosts)
        self.assertEqual(list(main.DEFAULT_ALLOWED_HOSTS), main.allowed_hosts({}))


class Update243SecurityHeaders(unittest.TestCase):
    """S5 — header ครบทุกหน้า HTML · JSON/รูป/PDF ได้ nosniff + no-referrer แต่ไม่โดน CSP"""

    EXPECTED = {
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
        "x-content-type-options": "nosniff",
        "permissions-policy": "camera=(), microphone=(), geolocation=()",
    }

    @classmethod
    def setUpClass(cls):
        _reset_login_fails()
        cls.client = TestClient(main.app)
        response = cls.client.post("/login", data={"password": main.APP_PASSWORD, "next": "/"}, follow_redirects=False)
        if response.status_code != 303:
            raise RuntimeError("Test login failed")

    def tearDown(self):
        with main.JOBS_LOCK:
            main.JOBS.pop("made-up-job", None)

    def _assert_html_headers(self, response, label):
        self.assertTrue(response.headers.get("content-type", "").startswith("text/html"), label)
        for name, value in self.EXPECTED.items():
            self.assertEqual(value, response.headers.get(name), f"{label}: {name}")
        csp = response.headers.get("content-security-policy", "")
        for directive in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'self'", "form-action 'self'"):
            self.assertIn(directive, csp, label)

    def test_every_html_page_has_the_headers(self):
        import checker
        with main.JOBS_LOCK:
            main.JOBS["made-up-job"] = {"stage": "เสร็จ", "done": True, "error": None,
                                        "report": checker.check_result(checker.Report()),
                                        "pdf_name": "made-up.pdf", "approved": {}, "ts": time.time()}
        anonymous = TestClient(main.app)
        pages = {"login": anonymous.get("/login"), "index": self.client.get("/"), "rules": self.client.get("/rules"),
                 "result": self.client.get("/result/made-up-job"), "precheck": self.client.get("/precheck/made-up-job"),
                 "missing job": self.client.get("/result/no-such-job")}
        for label, response in pages.items():
            self._assert_html_headers(response, label)

    def test_other_responses_get_only_the_common_headers(self):
        response = self.client.get("/health")
        self.assertEqual("nosniff", response.headers["x-content-type-options"])
        self.assertEqual("no-referrer", response.headers["referrer-policy"])
        self.assertNotIn("content-security-policy", response.headers)

    def test_every_outside_stylesheet_or_script_is_allowed_by_the_policy(self):
        """ฟอนต์/ทรัพยากรภายนอกในเทมเพลตต้องอยู่ใน allow-list ของ CSP ไม่งั้นหน้าเพี้ยนโดยไม่มีใครเห็น"""
        csp = main.CONTENT_SECURITY_POLICY
        for template in (ROOT / "templates").glob("*.html"):
            text = template.read_text(encoding="utf-8")
            for tag, url in re.findall(r"<(link|script)\b[^>]*?(?:href|src)=\"(https?://[^\"/]+)", text):
                if 'rel="preconnect"' in text[text.find(url) - 60:text.find(url)]:
                    continue
                directive = "style-src" if tag == "link" else "script-src"
                rule = next(d for d in csp.split("; ") if d.startswith(directive))
                self.assertIn(url, rule, f"{template.name}: {url}")
        self.assertIn("https://fonts.gstatic.com", next(d for d in csp.split("; ") if d.startswith("font-src")))

    def test_headers_set_by_a_route_are_kept(self):
        import asyncio

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"text/html"), (b"x-frame-options", b"SAMEORIGIN")]})
            await send({"type": "http.response.body", "body": b"<p>made-up</p>"})

        sent = []

        async def send(message):
            sent.append(message)

        async def receive():
            return {"type": "http.request"}

        asyncio.run(main.SecurityHeadersMiddleware(app)({"type": "http"}, receive, send))
        headers = {k.decode(): v.decode() for k, v in sent[0]["headers"]}
        self.assertEqual("SAMEORIGIN", headers["x-frame-options"])
        self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])


if __name__ == "__main__":
    unittest.main()
