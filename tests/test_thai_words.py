"""ตัวตัดคำไทย (thai_words / PyThaiNLP newmm) — อัปเดต 2.0 เจ้าของอนุมัติขอบเขต 17 ธ.ค. 2569

ชื่อเรื่องสมมุติทั้งหมด — ไม่ใช้ชื่อเรื่องจากเล่มจริง
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import checker
import thai_words

CODE = Path(__file__).resolve().parent.parent
HAS_WORDS = thai_words.available()


def steps(found, expected, words=True):
    return checker.analyze_diff(found, expected, case=True, words=words).steps


def run_python(code, home):
    """รัน python แยก process (-I ไม่อ่าน PYTHONPATH/โฟลเดอร์ปัจจุบัน) โดยให้ HOME เป็นโฟลเดอร์ว่าง"""
    env = dict(os.environ, HOME=home, USERPROFILE=home)
    for key in ("PYTHAINLP_DATA", "PYTHAINLP_DATA_DIR", "PYTHAINLP_OFFLINE", "PYTHAINLP_READ_ONLY"):
        env.pop(key, None)
    prelude = f"import sys; sys.path.insert(0, {str(CODE)!r})\n"
    return subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", prelude + code], env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


class ThePackageIsPinned(unittest.TestCase):
    def test_requirements_pin_one_exact_version(self):
        lines = [l.strip() for l in (CODE / "requirements.txt").read_text(encoding="utf-8").splitlines()]
        pins = [l for l in lines if l.lower().startswith("pythainlp")]
        self.assertEqual(len(pins), 1)
        self.assertRegex(pins[0], r"^pythainlp==\d+\.\d+\.\d+$")

    @unittest.skipUnless(HAS_WORDS, "ไม่มี PyThaiNLP ในเครื่องนี้")
    def test_the_installed_version_is_the_pinned_one(self):
        pin = next(l for l in (CODE / "requirements.txt").read_text(encoding="utf-8").splitlines()
                   if l.startswith("pythainlp=="))
        self.assertEqual(thai_words.version(), pin.split("==")[1])


@unittest.skipUnless(HAS_WORDS, "ไม่มี PyThaiNLP ในเครื่องนี้")
class NothingIsDownloadedOrWritten(unittest.TestCase):
    def test_segmenting_uses_no_network_and_writes_no_data_folder(self):
        with tempfile.TemporaryDirectory() as home:
            result = run_python(
                "import socket\n"
                "def refuse(*a, **k): raise RuntimeError('network used')\n"
                "socket.socket.connect = refuse\n"
                "socket.create_connection = refuse\n"
                "import thai_words\n"
                "print(thai_words.available(), '|'.join(thai_words.tokens('ผลของโปรแกรมในผู้สูงอายุ')))\n", home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("True ผล|ของ|โปรแกรม|ใน|ผู้สูงอายุ", result.stdout)
            self.assertEqual(os.listdir(home), [])

    def test_loading_is_lazy(self):
        """เปิดระบบไม่โหลดตัวตัดคำ — โหลดครั้งแรกที่ตรวจเล่ม"""
        with tempfile.TemporaryDirectory() as home:
            result = run_python("import sys, checker\nprint('pythainlp' in sys.modules)\n", home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "False")


class WithoutThePackageEverythingWorksAsBefore(unittest.TestCase):
    CASES = (("ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ", "ผลของโปรแกรมการฝึกสมองด้วยเกมผู้สูงอายุ"),
             ("ประวัติผู้จัยในชุมชน", "ประวัติผู้วิจัยในชุมชน"),
             ("การศึกษาในพื้นที่ชายแดน", "การศึกษาในพื้นชายแดน"))

    def test_an_import_failure_falls_back(self):
        with tempfile.TemporaryDirectory() as home:
            result = run_python(
                "sys.modules['pythainlp'] = None\n"
                "import thai_words, checker\n"
                f"cases = {self.CASES!r}\n"
                "print(thai_words.available(), thai_words.tokens('ทดสอบ'))\n"
                "print(all(checker.analyze_diff(f, e, case=True)"
                " == checker.analyze_diff(f, e, case=True, words=False) for f, e in cases))\n", home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.split(), ["False", "None", "True"])
            # เตือนลง log ของระบบครั้งเดียว (stderr ของ server ไปลง .run/server.log)
            self.assertEqual(result.stderr.count("thai_words: ใช้ตัวตัดคำไทยไม่ได้"), 1, result.stderr)

    def test_words_false_is_the_old_way(self):
        """words=False (และเมื่อไม่มีตัวตัดคำ) ได้ผลเหมือน 1.34.1"""
        self.assertEqual(steps(*self.CASES[0], words=False),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม" ออก',))


@unittest.skipUnless(HAS_WORDS, "ไม่มี PyThaiNLP ในเครื่องนี้")
class WholeWordsFromTheDictionary(unittest.TestCase):
    def test_an_extra_word_is_named_after_the_word_before_it(self):
        self.assertEqual(steps("ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ", "ผลของโปรแกรมการฝึกสมองด้วยเกมผู้สูงอายุ"),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "ด้วยเกม" ออก',))       # ตัวอย่างของเจ้าของ 17 ธ.ค. 2569

    def test_a_missing_word(self):
        self.assertEqual(steps("ผลของโปรแกรมการฝึกสมองด้วยเกมผู้สูงอายุ", "ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ"),
                         ('ให้เติม "ใน" หลัง "ด้วยเกม"',))

    def test_a_word_used_twice_points_at_the_right_one(self):
        self.assertEqual(steps("ผลของการฝึกในบ้านต่อความจำในผู้สูงอายุ", "ผลของการฝึกในบ้านต่อความจำผู้สูงอายุ"),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "ต่อความจำ" ออก',))

    def test_any_short_word_not_only_joining_words(self):
        """1.34.1 จำกัดแค่คำเชื่อม (_LEADING_FILLERS) — มีพจนานุกรมแล้ว "ใหม่" ก็เป็นคำทั้งคำ"""
        self.assertEqual(steps("ผลของโปรแกรมใหม่การฝึกสมอง", "ผลของโปรแกรมการฝึกสมอง"),
                         ('ให้ลบ "ใหม่" ที่อยู่หลัง "ของโปรแกรม" ออก',))

    def test_a_word_at_the_title_start(self):
        self.assertEqual(steps("ในผลของโปรแกรมการฝึกสมอง", "ผลของโปรแกรมการฝึกสมอง"),
                         ('ให้ลบ "ใน" ที่อยู่หน้า "ผลของ" ออก',))

    def test_letters_missing_inside_a_word_quote_that_word_only(self):
        self.assertEqual(steps("ประวัติผู้จัยในชุมชน", "ประวัติผู้วิจัยในชุมชน"), ('ให้แก้ "ผู้จัย" เป็น "ผู้วิจัย"',))
        self.assertEqual(steps("ผลของคุลักษณะผู้นำต่อทีมงาน", "ผลของคุณลักษณะผู้นำต่อทีมงาน"),
                         ('ให้แก้ "คุลักษณะ" เป็น "คุณลักษณะ"',))

    def test_a_misspelled_word_is_quoted_whole(self):
        """เดิม 'ให้แก้ "ษาบัณทิตวิทยาลัย" ...' ขึ้นกลางคำ"""
        found = steps("หลักสูตรศิลปศาสตรมหาบัณทิต บัณฑิตวิทยาลัย", "หลักสูตรศิลปศาสตรมหาบัณฑิต บัณฑิตวิทยาลัย")
        self.assertEqual(len(found), 1)
        quoted = re.findall(r'"([^"]*)"', found[0])
        self.assertTrue(quoted[0].endswith("บัณทิต") and quoted[1].endswith("บัณฑิต"), found)
        self.assertNotIn("ษาบัณ", quoted[0][:4])

    def test_a_word_that_is_the_end_of_a_longer_word(self):
        """"ที่" ท้าย "พื้นที่" — ต้องดูขอบคำทั้งฝั่งเล่มและฝั่งที่ถูก ไม่งั้นได้ 'ให้แก้ "ที่" เป็น ""' """
        self.assertEqual(steps("การศึกษาในพื้นที่ชายแดน", "การศึกษาในพื้นชายแดน"), ('ให้แก้ "พื้นที่" เป็น "พื้น"',))
        self.assertEqual(steps("การศึกษาในพื้นชายแดน", "การศึกษาในพื้นที่ชายแดน"), ('ให้แก้ "พื้น" เป็น "พื้นที่"',))

    def test_a_replaced_word(self):
        self.assertEqual(steps("ผลของโปรแกรมฝึกสมองด้วยเกมกระดานในผู้สูงอายุ", "ผลของโปรแกรมฝึกสมองโดยใช้เกมกระดานในผู้สูงอายุ"),
                         ('ให้แก้ "ด้วย" เป็น "โดยใช้"',))

    def test_a_word_not_in_the_dictionary_uses_the_old_way(self):
        """ชื่อเฉพาะที่ไม่มีในพจนานุกรม (สมมุติ) — ตัวตัดคำเชื่อไม่ได้ตรงนั้น จึงใช้วิธีเดิม"""
        found, want = "การพัฒนาตำบลซ็อกฌะญุ", "การพัฒนาตำบลซ็อกฌะญิ"
        self.assertFalse(thai_words.known("ซ็อกฌะญุ"))
        self.assertEqual(steps(found, want), steps(found, want, words=False))

    def test_every_step_can_be_followed(self):
        from test_diff_steps import apply_all, same_letters
        for found, want in (("ผลของการฝึกในบ้านต่อความจำในผู้สูงอายุ", "ผลของการฝึกในบ้านต่อความจำผู้สูงอายุ"),
                            ("การศึกษาในพื้นที่ชายแดน", "การศึกษาในพื้นชายแดน"),
                            ("ประวัติผู้จัยในชุมชน", "ประวัติผู้วิจัยในชุมชน"),
                            ("ผลของโปรแกรมใหม่การฝึกสมองด้วยเกมผู้สูงอายุ", "ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ")):
            result = apply_all(found, list(steps(found, want)))
            self.assertIsNotNone(result, found)
            self.assertTrue(same_letters(result, want), result)


@unittest.skipUnless(HAS_WORDS, "ไม่มี PyThaiNLP ในเครื่องนี้")
class EveryDiffPointUsesWholeWords(unittest.TestCase):
    """อัปเดต 2.0 ขั้น B: ทุกจุดที่ชี้ความต่าง (ชื่อเรื่อง ชื่อบท ชื่อกรรมการ ข้อความ template ฯลฯ) ใช้ขอบคำจากพจนานุกรม

    ข้อความเดียวกับเทสต์วิธีเดิมใน test_checker / test_diff_steps / test_thai_spelling / test_title_short_words
    (ที่นั่นปิดตัวตัดคำ ใช้เป็นเทสต์ของวิธีเดิม) — ทั้งข้อความบนการ์ดและวิธีแก้ทีละข้อ
    """

    CASES = (
        # (ที่พบ, ที่ถูก, ข้อความบนการ์ด, วิธีแก้)
        ("ประวัติผู้จัย", "ประวัติผู้วิจัย", 'ต่างที่ "ผู้จัย" ต้องเป็น "ผู้วิจัย"', ('ให้แก้ "ผู้จัย" เป็น "ผู้วิจัย"',)),
        ("อาชีวนามัย", "อาชีวอนามัย", 'ต่างที่ "นามัย" ต้องเป็น "อนามัย"', ('ให้แก้ "นามัย" เป็น "อนามัย"',)),
        ("ศิลปศาสตรมหาบัณทิต", "ศิลปศาสตรมหาบัณฑิต", 'ต่างที่ "ศิลปศาสตรมหาบัณทิต" ต้องเป็น "ศิลปศาสตรมหาบัณฑิต"',
         ('ให้แก้ "ศิลปศาสตรมหาบัณทิต" เป็น "ศิลปศาสตรมหาบัณฑิต"',)),
        ("ร่วมกัชแอพลิเคชัน", "ร่วมกับแอปพลิเคชัน",
         'ต่างที่ "ร่วมกัช" ต้องเป็น "ร่วมกับ" และ ต่างที่ "แอพลิเคชัน" ต้องเป็น "แอปพลิเคชัน"',
         ('ให้แก้ "ร่วมกัช" เป็น "ร่วมกับ"', 'ให้แก้ "แอพลิเคชัน" เป็น "แอปพลิเคชัน"')),
        ("การนาเทคโนโลยีจดจำ", "การนำเทคโนโลยีจดจำใบหน้า", 'ต่างที่ "การนา" ต้องเป็น "การนำ" และ ขาด "ใบหน้า"',
         ('ให้แก้ "การนา" เป็น "การนำ"', 'ให้เติม "ใบหน้า" หลัง "เทคโนโลยีจดจำ"')),
        ("การนาเสนอข้อมูล", "การนำเสนอข้อมูล", 'ต่างที่ "นาเสนอ" ต้องเป็น "นำเสนอ"', ('ให้แก้ "นาเสนอ" เป็น "นำเสนอ"',)),
        ("คุลักษณะผู้นำ", "คุณลักษณะผู้นำ", 'ต่างที่ "คุลักษณะ" ต้องเป็น "คุณลักษณะ"', ('ให้แก้ "คุลักษณะ" เป็น "คุณลักษณะ"',)),
        ("การศึกษา COVID-19 mRNA vaccine bงooster ในผู้สูงอายุ", "การศึกษา COVID-19 mRNA vaccine booster ในผู้สูงอายุ",
         'ต่างที่ "bงooster" ต้องเป็น "booster"', ('ให้แก้ "bงooster" เป็น "booster"',)),
        ("นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร", "ได้รับการพิจารณาให้นับเป็นส่วนหนึ่งของการศึกษาตามหลักสูตร",
         'ขาด "ได้รับการพิจารณาให้"', ('ให้เติม "ได้รับการพิจารณาให้" หน้า "นับเป็น"',)),
        ("ปัจจัยที่มีความสัมพันธ์กับพฤติกรรมการดูแลตัวเองของผู้สูงอายุ", "ปัจจัยที่มีความสัมพันธ์กับพฤติกรรมการดูแลตนเองของผู้สูงอายุ",
         'ต่างที่ "ดูแลตัวเอง" ต้องเป็น "ดูแลตนเอง"', ('ให้แก้ "ดูแลตัวเอง" เป็น "ดูแลตนเอง"',)),
        # คำในพจนานุกรมเป็นคำประสม ("สนามกีฬา" "การวิจัย") — ขาด/เกินคำหนึ่งในนั้นยังบอกเป็นคำ ไม่ลากทั้งคำประสม
        ("สิ่งอำนวยความสะดวกสนามกรีฑา", "สิ่งอำนวยความสะดวกสนามกีฬากรีฑา", 'ขาด "กีฬา"',
         ('ให้เติม "กีฬา" หลัง "สิ่งอำนวยความสะดวกสนาม"',)),
        # สองฝั่งมีไม่ถึง 2 คำ ("ระเบียบวิธี" | "วิจัย") = ใช้เท่าที่มี
        ("ระเบียบวิธีวิจัย", "ระเบียบวิธีการวิจัย", 'ขาด "การ"', ('ให้เติม "การ" หลัง "ระเบียบวิธี"',)),
        ("ระเบียบวิธีการวิจัย", "ระเบียบวิธีวิจัย", 'มี "การ" เกินมา', ('ให้ลบ "การ" ออก',)),
        # คำตัวเดียวที่บังเอิญมีในพจนานุกรม ("ณ") ไม่นับเป็นคำในคำประสม — ยังเป็นสะกดผิด
        ("คุลักษณะ", "คุณลักษณะ", 'ต่างที่ "คุลักษณะ" ต้องเป็น "คุณลักษณะ"', ('ให้แก้ "คุลักษณะ" เป็น "คุณลักษณะ"',)),
    )

    def test_the_card_and_the_steps(self):
        for found, want, text, fix in self.CASES:
            with self.subTest(found=found):
                analysis = checker.analyze_diff(found, want)
                self.assertEqual((analysis.text, analysis.steps), (text, fix))

    def test_every_case_can_be_followed(self):
        from test_diff_steps import apply_all, same_letters
        for found, want, _, fix in self.CASES:
            with self.subTest(found=found):
                for reverse in (False, True):
                    result = apply_all(found, list(fix), reverse)
                    self.assertIsNotNone(result, fix)
                    self.assertTrue(same_letters(result, want), result)

    def test_every_caller_uses_the_dictionary_by_default(self):
        """ไม่มีจุดไหนส่ง words=False เอง — ปิดได้ทางเดียวคือไม่มีตัวตัดคำ"""
        source = (CODE / "checker.py").read_text(encoding="utf-8")
        self.assertIn("def analyze_diff(found, expected, spaces=False, case=False, words=True, dashes=False)", source)
        calls = re.findall(r"(?<!def )(?:analyze_diff|describe_diff)\(.*", source)
        self.assertTrue(calls)
        self.assertEqual([call for call in calls if "words=False" in call], [])

    def test_the_card_quotes_a_whole_word_on_real_check_paths(self):
        """ช่องคณะบนหน้าลงนามตกการันต์ (ข้อมูลสมมุติ) — ยังแดงข้อเดียวเหมือนเดิม แต่บอกทั้งคำ"""
        rep = checker.Report()
        checker._check_signature_institution(
            rep, "exam", "คณบดี บัณฑิตวิทยาลัย คณบดี คณะสาธารณสุขศาสตร", {"faculty": "คณะสาธารณสุขศาสตร์"},
            False, "หน้าลงนาม 2 ", " (หน้า ข)")
        self.assertEqual((len(rep.zones["RED"]), len(rep.zones["ORANGE"])), (1, 0))
        self.assertEqual(rep.zones["RED"][0]["diff_tail"], 'ต่างที่ "ศาสตร" ต้องเป็น "ศาสตร์"')


@unittest.skipUnless(HAS_WORDS, "ไม่มี PyThaiNLP ในเครื่องนี้")
class AnAnchorHasAtLeastTwoWords(unittest.TestCase):
    """ตัวอ้างอิงตำแหน่งมีอย่างน้อย 2 คำตามตัวตัดคำ (เจ้าของเลือก "At least 2 words" 17 ธ.ค. 2569) — ชื่อเรื่องสมมุติ

    2 คำยังซ้ำ = ต่อทีละคำ · ฝั่งนั้นมีไม่ถึง 2 คำ = ใช้ฝั่งตรงข้ามที่ได้ครบ · ไม่ครบทั้งสองฝั่ง = ใช้เท่าที่มี ·
    กติกา 30 ตัวเหมือนเดิม · ค่าอยู่ที่ _WORD_ANCHOR_WORDS ที่เดียว
    """

    WANT = "กระบวนการสื่อสารเพื่อส่งเสริมการมีส่วนร่วมของประชาชนในการจัดทำรายงานโครงการตัวอย่าง"

    def _step(self):
        return steps(self.WANT.replace("การจัดทำ", ""), self.WANT)

    def test_the_setting(self):
        self.assertEqual(checker._WORD_ANCHOR_WORDS, 2)

    def test_two_words_even_when_one_word_already_points_at_one_place(self):
        """ "ใน" คำเดียวก็ชี้ได้ที่เดียว แต่ต้องมี 2 คำ"""
        self.assertEqual(self._step(), ('ให้เติม "การจัดทำ" หลัง "ประชาชนใน"',))

    def test_two_words_that_repeat_grow_one_word_at_a_time(self):
        """ "ด้วยเกม" ตามด้วย "ใน" มีสองที่ — ต่อเป็นสามคำ"""
        found = "ผลของการฝึกด้วยเกมในบ้านต่อความจำด้วยเกมในผู้สูงอายุ"
        want = "ผลของการฝึกด้วยเกมในบ้านต่อความจำด้วยเกมผู้สูงอายุ"
        self.assertEqual(steps(found, want), ('ให้ลบ "ใน" ที่อยู่หลัง "ความจำด้วยเกม" ออก',))

    def test_a_side_with_one_word_hands_over_to_the_other_side(self):
        """จุดแก้อยู่หลังคำแรกของชื่อเรื่อง ฝั่งซ้ายมีแค่ "ผล" — ใช้ฝั่งขวาที่ได้ 2 คำ"""
        self.assertEqual(steps("ผลในของโปรแกรม", "ผลของโปรแกรม"), ('ให้ลบ "ใน" ที่อยู่หน้า "ของโปรแกรม" ออก',))

    def test_neither_side_has_two_words_uses_what_there_is(self):
        self.assertEqual(steps("ผลใน", "ผล"), ('ให้ลบ "ใน" ที่อยู่หลัง "ผล" ออก',))

    def test_the_thirty_letter_rule_still_applies(self):
        found = "การศึกษาปัจจัยที่เกี่ยวข้องกับคุณภาพชีวิตในของผู้ดูแลผู้ป่วยโรคเรื้อรังระยะยาวในครอบครัวไทยทั้งหมด"
        want = found.replace("ชีวิตในของ", "ชีวิตของ")
        [step] = steps(found, want)
        anchor = step.split('"')[3]
        self.assertTrue(len(checker._display_graphemes(anchor)) <= checker._SHORT_WORD_ANCHOR_MAX
                        or "ที่อยู่หน้า" in step, step)

    def test_digits_and_signs_stay_one_piece(self):
        """ตัวตัดคำแยก "0" "-" "5" — ตัวอ้างอิงต้องไม่เหลือ "-5" (corpus 17 ธ.ค. 2569 · ชื่อเรื่องสมมุติ)"""
        self.assertEqual(steps("การศึกษาอายุ 0-5 ผู้สูงอายุ", "การศึกษาอายุ 0-5 ในผู้สูงอายุ"),
                         ('ให้เติม "ใน" หลัง "อายุ 0-5"',))
        self.assertEqual(steps("การฝึกเด็กอายุ 0-5 ปีผู้สูงอายุ", "การฝึกเด็กอายุ 0-5 ปีในผู้สูงอายุ"),
                         ('ให้เติม "ใน" หลัง "0-5 ปี"',))

    def test_the_setting_changes_the_count(self):
        for words, anchor in ((1, "ใน"), (3, "ของประชาชนใน")):
            with self.subTest(words=words), mock.patch.object(checker, "_WORD_ANCHOR_WORDS", words):
                self.assertEqual(self._step(), (f'ให้เติม "การจัดทำ" หลัง "{anchor}"',))

    def test_the_old_way_is_unchanged(self):
        """ทางสำรอง (ไม่มีตัวตัดคำ) ไม่ใช้กติกานี้"""
        with mock.patch.object(thai_words, "available", return_value=False):
            self.assertEqual(self._step(), ('ให้เติม "การจัดทำ" หลัง "ประชาชนใน"',))
            self.assertEqual(steps("ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ", "ผลของโปรแกรมการฝึกสมองด้วยเกมผู้สูงอายุ"),
                             ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม" ออก',))


if __name__ == "__main__":
    unittest.main()
