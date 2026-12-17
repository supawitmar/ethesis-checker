"""ลบ/เติมคำสั้นในชื่อเรื่องไทย — ข้อความสรุปไม่ตัดกลางคำ (อัปเดต 1.34.1 เจ้าของเลือก "แบบ ก" 17 ธ.ค. 2569)

ชื่อเรื่องสมมุติทั้งหมด — ไม่ใช้ชื่อเรื่องจากเล่มจริง
เดิม 'ต้องแก้ "วยเกมใน" เป็น "วยเกม"' (typo_step ยกข้อความข้างละ 4–9 ตัว หาต้นคำไม่เจอ)
"""
import unittest
from unittest import mock

import checker
import thai_words


def setUpModule():
    """ทั้งไฟล์นี้คือวิธีเดิม (อัปเดต 1.34.1) ซึ่งยังใช้เมื่อไม่มีตัวตัดคำไทย — แบบใช้พจนานุกรม (อัปเดต 2.0) อยู่ใน test_thai_words"""
    patcher = mock.patch.object(thai_words, "available", return_value=False)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def steps(found, expected):
    return checker.analyze_diff(found, expected, spaces=True).steps


def summary(found, expected):
    return checker._joined_fix(steps(found, expected))


GAME = "ผลของโปรแกรมการฝึกสมองด้วยเกมผู้สูงอายุ"
GAME_IN = "ผลของโปรแกรมการฝึกสมองด้วยเกมในผู้สูงอายุ"


class ShortWordSteps(unittest.TestCase):
    def test_the_reported_case_names_the_word_from_the_title_start(self):
        self.assertEqual(steps(GAME_IN, GAME), ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม" ออก',))
        self.assertEqual(summary(GAME_IN, GAME), 'ต้องลบ "ใน" ที่อยู่หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม" ออก')
        # การ์ดไม่เปลี่ยน
        self.assertEqual(checker.analyze_diff(GAME_IN, GAME, spaces=True).text, 'มี "ใน" เกินมา')

    def test_a_missing_word_is_added_after_the_anchor(self):
        self.assertEqual(steps(GAME, GAME_IN), ('ให้เติม "ใน" หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม"',))
        self.assertEqual(summary(GAME, GAME_IN), 'ต้องเติม "ใน" หลัง "ผลของโปรแกรมการฝึกสมองด้วยเกม"')

    def test_a_word_used_twice_points_at_the_right_one(self):
        want = "ผลของการฝึกในบ้านต่อความจำผู้สูงอายุ"
        # "ใน" ตัวที่สองเกิน — ตัวอ้างอิงต้องยาวถึงตัวที่สอง ไม่ใช่หยุดที่ "ผลของการฝึก"
        self.assertEqual(steps("ผลของการฝึกในบ้านต่อความจำในผู้สูงอายุ", want),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของการฝึกในบ้านต่อความจำ" ออก',))
        # "ใน" ตัวแรกเกิน
        self.assertEqual(steps("ผลของการฝึกในบ้านต่อความจำในผู้สูงอายุ", "ผลของการฝึกบ้านต่อความจำในผู้สูงอายุ"),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของการฝึก" ออก',))

    def test_a_word_at_the_title_start_uses_the_right_side(self):
        self.assertEqual(steps("ในผลของโปรแกรมการฝึกสมอง", "ผลของโปรแกรมการฝึกสมอง"),
                         ('ให้ลบ "ใน" ที่อยู่หน้า "ผลของโปรแกรมการฝึกสมอง" ออก',))
        self.assertEqual(steps("ผลของโปรแกรม การฝึกสมอง", "ในผลของโปรแกรม การฝึกสมอง"),
                         ('ให้เติม "ใน" หน้า "ผลของโปรแกรม"',))

    def test_an_anchor_over_thirty_characters_uses_the_shorter_right_side(self):
        want = "การศึกษาปัจจัยที่เกี่ยวข้องกับคุณภาพชีวิตของผู้ดูแลครอบครัว"
        found = "การศึกษาปัจจัยที่เกี่ยวข้องกับคุณภาพชีวิตของผู้ดูแลในครอบครัว"
        self.assertEqual(steps(found, want), ('ให้ลบ "ใน" ที่อยู่หน้า "ครอบครัว" ออก',))
        # ฝั่งซ้ายไม่เกิน 30 ตัว = ใช้ฝั่งซ้ายตามเดิม แม้ฝั่งขวาจะสั้นกว่า
        self.assertEqual(steps("ผลของการฝึกในบ้าน", "ผลของการฝึกบ้าน"), ('ให้ลบ "ใน" ที่อยู่หลัง "ผลของการฝึก" ออก',))

    def test_both_sides_too_long_take_the_shorter(self):
        left = "การศึกษาปัจจัยที่เกี่ยวข้องกับคุณภาพชีวิต"          # เกิน 30 ตัว
        right = "ของผู้ดูแลผู้ป่วยโรคเรื้อรังระยะยาวในครอบครัวไทยทั้งหมด"   # ยาวกว่า left
        self.assertEqual(steps(left + "ใน" + right, left + right), (f'ให้ลบ "ใน" ที่อยู่หลัง "{left}" ออก',))

    def test_a_title_with_spaces_starts_the_anchor_after_the_space(self):
        self.assertEqual(steps("ผลของโปรแกรม การฝึกในผู้สูงอายุ ระยะยาว", "ผลของโปรแกรม การฝึกผู้สูงอายุ ระยะยาว"),
                         ('ให้ลบ "ใน" ที่อยู่หลัง "การฝึก" ออก',))
        self.assertEqual(steps("ผลของโปรแกรม การฝึกผู้สูงอายุ ระยะยาว", "ผลของโปรแกรม การฝึกในผู้สูงอายุ ระยะยาว"),
                         ('ให้เติม "ใน" หลัง "การฝึก"',))

    def test_no_step_starts_in_the_middle_of_a_word(self):
        for found, want in ((GAME_IN, GAME), (GAME, GAME_IN)):
            for step in steps(found, want):
                quoted = step.split('"')[3]
                self.assertTrue(want.startswith(quoted) or found.startswith(quoted) or (" " + quoted) in found, step)


class OtherKindsUnchanged(unittest.TestCase):
    def test_letters_missing_inside_a_word_still_quote_the_whole_word(self):
        """"วิ" ตกใน "ผู้วิจัย" ไม่ใช่คำเชื่อม — ยกคำทั้งก้อนแบบเดิม (ไม่ใช่ 'ให้เติม "วิ" หลัง "ประวัติผู้"')"""
        self.assertEqual(steps("ประวัติผู้จัยในชุมชน", "ประวัติผู้วิจัยในชุมชน")[0].startswith('ให้แก้ "'), True)

    def test_the_anchor_is_printed_with_the_standard_sara_am(self):
        for form in ("\u0e19\u0e4d\u0e49\u0e32", "\u0e19\u0e49\u0e4d\u0e32"):
            self.assertEqual(steps("ค่า" + form + "ในประปา", "ค่าน้ำประปา"), ('ให้ลบ "ใน" ที่อยู่หลัง "ค่าน้ำ" ออก',))

    def test_a_single_letter_typo_still_quotes_the_whole_word(self):
        """ตัวอักษรเดียวที่ตก/เกินในคำ ("ณ" ใน "คุณลักษณะ") ไม่ใช่คำสั้น — ยกคำทั้งก้อนแบบเดิม"""
        self.assertEqual(steps("ผลของคุลักษณะผู้นำต่อทีมงาน", "ผลของคุณลักษณะผู้นำต่อทีมงาน"),
                         ('ให้แก้ "ผลของคุลักษณะผู้นำต่อ" เป็น "ผลของคุณลักษณะผู้นำต่อ"',))

    def test_a_longer_word_still_uses_the_old_wording(self):
        self.assertEqual(steps("ผลของโปรแกรมการฝึกสมองด้วยเกมกระดานผู้สูงอายุ", GAME),
                         ('ให้ลบ "กระดาน" ออก',))

    def test_the_english_wording_exists_for_the_new_steps(self):
        from tools import check_i18n
        _block, pairs = check_i18n.load_tr()
        for found, want in ((GAME_IN, GAME), (GAME, GAME_IN), ("ในผลของโปรแกรม", "ผลของโปรแกรม"),
                            ("ผลของโปรแกรม", "ในผลของโปรแกรม")):
            # บรรทัดจริงในข้อความสรุป = ประโยคนำ + ท่อนวิธีแก้ (checker._title_summary_lines)
            line = "ชื่อเรื่องภาษาไทยในรูปเล่ม ไม่ตรงกับข้อมูลในระบบ " + summary(found, want)
            english = check_i18n.tr_en(line, pairs)
            self.assertFalse(any(p.startswith("ยังไม่แปล") for p in check_i18n.translation_problems(line, english)),
                             english)
            self.assertRegex(english, r"(that follows|after|before) \"")


if __name__ == "__main__":
    unittest.main()
