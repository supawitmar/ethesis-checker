"""อัปเดต 2.9.1 — คลังคุณวุฒิวิชาชีพสุขภาพ (Thai Board / Diplomate / วว. / อว. …)

เจ้าของ 29 ธ.ค. 2569: "สอนให้ระบบรู้จากคุณวุฒิหน่อย อันนี้มันเป็นของหมอ อว วว Thai board อะไรพวกนี้ … ทำ คลังไว้ให้รู้ก็ได้
จะได้ไม่มองพลาด" · ไม่มีกฎ สี หรือถ้อยคำใหม่ — ตัวแยกชื่อกับคุณวุฒิอ่านถูกเท่านั้น · ชื่อทุกชื่อเป็นชื่อสมมุติ
"""
import unittest

import checker as checker_module
import qualifications
from checker import Report, _check_abstract_committees, abstract_committee_people, signature_committee_slots
from test_update29_slots import DOTS, _Page, line, page

EN_HEAD = "THESIS ADVISORY COMMITTEE: "
TH_HEAD = "คณะกรรมการที่ปรึกษาวิทยานิพนธ์: "


def people(block):
    return abstract_committee_people(block)


def names(block):
    return [name for name, _quals in people(block)]


def abstract_items(block, english=True, count=None):
    """ข้อทุกสีของหน้าบทคัดย่อสมมุติหน้าเดียว · count = จำนวนกรรมการใน บฑ.1 (None = ไม่มีข้อมูลอนุมัติ)"""
    text = (EN_HEAD if english else TH_HEAD) + block + ("\nABSTRACT\nMade-up abstract text." if english
                                                         else "\nบทคัดย่อ\nเนื้อความสมมุติ")
    committees = {"advisory": [{"name": f"Made Up {k}", "role": ""} for k in range(count)]} if count else {}
    rep = Report()
    _check_abstract_committees(rep, committees, [0] if english else [], [] if english else [0], [text],
                               lambda i: "หน้า iv")
    return [(zone, it["found"]) for zone in ("RED", "ORANGE", "YELLOW") for it in rep.zones[zone]]


class Update291TheLibrary(unittest.TestCase):
    QUALIFICATIONS = (
        "Diplomate, Thai Board of Pediatric Dentistry", "DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY",
        "Dip. Thai Board of Oral and Maxillofacial Surgery", "Dip., Thai Board of Orthodontics",
        "Diploma of the Thai Board of Periodontology", "THAI BOARD OF OBSTETRICS AND GYNECOLOGY",
        "Thai Board of Orthodontics and Dentofacial Orthopedics", "Thai Sub-specialty Board of Neonatology",
        "Thai Board (Pediatrics)", "Diplomate, American Board of Orthodontics",
        "Diplomate, Thai Board of Advanced Practice in Adult Nursing", "Board Certified Pharmacotherapy",
        "BCP", "BCPS", "FELLOWSHIP IN PEDIATRIC CARDIOLOGY", "Fellow of the Royal Made-up College",
        "CERT. IN CLINICAL EPIDEMIOLOGY", "Certificate in Made-up Studies", "Grad. Dip. in Made-up Science",
        "HIGHER GRADUATE DIPLOMA IN CLINICAL SCIENCE", "Graduate Diploma in Made-up Nursing",
        "วุฒิบัตร สาขากุมารเวชศาสตร์", "หนังสืออนุมัติ สาขาทันตกรรมจัดฟัน", "อนุมัติบัตร สาขาเวชศาสตร์ครอบครัว",
        "ประกาศนียบัตรบัณฑิตชั้นสูง สาขาวิทยาศาสตร์สมมุติ",
        "วว", "อว", "ว.ว.", "อ.ว.", "ว.ท.", "อ.ท.", "ว.ภ.", "อ.ภ.", "วพย.", "อพย.", "วพย", "อพย",
        "ว.ว. (กุมารเวชศาสตร์)", "วว (ศัลยศาสตร์)",
    )
    NAMES = ("ALPHA BOARD", "BRAVO FELLOW", "CHARLIE DIP", "DELTA DIPLOMATE", "BOARD SAMPLE", "FELLOW SAMPLE",
             "Echo Board", "THAI BOARD", "อัลฟา วว", "ว ว", "BC", "BCPX SAMPLE", "Diploma")

    def test_every_pattern_is_a_qualification(self):
        for text in self.QUALIFICATIONS:
            with self.subTest(text=text):
                self.assertTrue(qualifications.is_qualification(text))

    def test_names_stay_names(self):
        for text in self.NAMES:
            with self.subTest(text=text):
                self.assertFalse(qualifications.is_qualification(text))

    def test_the_lead_word_joins_only_a_board_name(self):
        self.assertEqual(["A B", "DIPLOMATE, THAI BOARD OF X", "C D"],
                         qualifications.join_tokens(["A B", "DIPLOMATE", "THAI BOARD OF X", "C D"]))
        self.assertEqual(["A B", "Dip., Thai Board of X"], qualifications.join_tokens(["A B", "Dip.", "Thai Board of X"]))
        self.assertEqual(["A B", "DIPLOMATE", "C D", "M.D."], qualifications.join_tokens(["A B", "DIPLOMATE", "C D", "M.D."]))


class Update291AbstractPeople(unittest.TestCase):
    def test_the_lead_example_is_three_people(self):
        block = ("ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY, BRAVO SAMPLE, M.Sc., "
                 "CHARLIE SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY")
        self.assertEqual([("ALPHA SAMPLE", ["DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY"]),
                          ("BRAVO SAMPLE", ["M.Sc."]),
                          ("CHARLIE SAMPLE", ["DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY"])], people(block))

    def test_a_board_after_another_degree_belongs_to_the_same_person(self):
        for qual in ("Dip. Thai Board of Oral and Maxillofacial Surgery", "THAI BOARD OF OBSTETRICS AND GYNECOLOGY",
                     "DIP., THAI BOARD OF ORTHODONTICS", "DIPLOMATE, AMERICAN BOARD OF ORTHODONTICS",
                     "FELLOWSHIP IN PEDIATRIC CARDIOLOGY", "CERT. IN CLINICAL EPIDEMIOLOGY", "BCP",
                     "Diploma of the Thai Board of Periodontology", "HIGHER GRADUATE DIPLOMA IN CLINICAL SCIENCE",
                     "Diplomate, Thai Board of Advanced Practice in Adult Nursing"):
            with self.subTest(qual=qual):
                block = f"ALPHA SAMPLE, M.D., {qual}, BRAVO SAMPLE, Ph.D."
                self.assertEqual([("ALPHA SAMPLE", ["M.D.", qual]), ("BRAVO SAMPLE", ["Ph.D."])], people(block))

    def test_thai_qualifications(self):
        for qual in ("หนังสืออนุมัติ สาขาทันตกรรมจัดฟัน", "วว", "อว", "ว.ว. (กุมารเวชศาสตร์)", "วุฒิบัตร สาขาสมมุติ",
                     "วพย.", "อพย"):
            with self.subTest(qual=qual):
                block = f"อัลฟา ตัวอย่าง, พ.บ., {qual}, บราโว ตัวอย่าง, ปร.ด."
                self.assertEqual([("อัลฟา ตัวอย่าง", ["พ.บ.", qual]), ("บราโว ตัวอย่าง", ["ปร.ด."])], people(block))

    def test_two_people_with_two_boards_are_not_merged(self):
        block = ("ALPHA SAMPLE, D.D.S., DIPLOMATE, THAI BOARD OF ORTHODONTICS, "
                 "BRAVO SAMPLE, DIPLOMATE, THAI BOARD OF PERIODONTOLOGY")
        self.assertEqual(["ALPHA SAMPLE", "BRAVO SAMPLE"], names(block))

    def test_names_that_look_like_qualification_words_stay_people(self):
        self.assertEqual(["ALPHA BOARD", "BRAVO FELLOW", "CHARLIE DIP"],
                         names("ALPHA BOARD, Ph.D., BRAVO FELLOW, M.D., CHARLIE DIP, Ph.D."))

    def test_a_person_without_a_qualification_is_still_without_one(self):
        self.assertEqual([("ALPHA SAMPLE", []), ("BRAVO SAMPLE", ["Ph.D."])], people("ALPHA SAMPLE, BRAVO SAMPLE, Ph.D."))
        self.assertEqual([("ALPHA SAMPLE", ["Ph.D."]), ("BRAVO SAMPLE", [])],
                         people("ALPHA SAMPLE, Ph.D., BRAVO SAMPLE"))

    def test_a_board_name_wrapped_over_two_lines(self):
        page_text = (EN_HEAD + "ALPHA SAMPLE, M.D., THAI BOARD OF OBSTETRICS AND\n"
                     "GYNECOLOGY, BRAVO SAMPLE, Ph.D.\nABSTRACT\nMade-up text.")
        _english, block = checker_module.abstract_committee_block(page_text)
        self.assertEqual([("ALPHA SAMPLE", ["M.D.", "THAI BOARD OF OBSTETRICS AND GYNECOLOGY"]),
                          ("BRAVO SAMPLE", ["Ph.D."])], people(block))
        page_text = (EN_HEAD + "ALPHA SAMPLE, M.D., DIPLOMATE,\nTHAI BOARD OF PEDIATRICS\n"
                     "ABSTRACT\nMade-up text.")
        _english, block = checker_module.abstract_committee_block(page_text)
        self.assertEqual([("ALPHA SAMPLE", ["M.D.", "DIPLOMATE, THAI BOARD OF PEDIATRICS"])], people(block))


class Update291WrappedBlock(unittest.TestCase):
    """ชื่อสาขาที่ห่อบรรทัด — อ่านรายชื่อต่อจนครบ และไม่ลากเนื้อความบทคัดย่อเข้ามา"""
    def names(self, text, tail="\n\nABSTRACT\nMade-up abstract text."):
        return names(checker_module.abstract_committee_block(text + tail)[1])

    def test_a_wrapped_subject_does_not_end_the_list(self):
        three = ["ALPHA SAMPLE", "BRAVO SAMPLE", "CHARLIE SAMPLE"]
        for body in ("ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC\nDENTISTRY, BRAVO SAMPLE, DIPLOMATE, THAI BOARD OF ORAL\n"
                     "MEDICINE, CHARLIE SAMPLE, Ph.D.",
                     "ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC\nDENTISTRY, BRAVO\nSAMPLE, M.Sc., CHARLIE SAMPLE, Ph.D.",
                     "ALPHA SAMPLE, DIPLOMATE, THAI\nBOARD OF PEDIATRIC DENTISTRY, BRAVO SAMPLE, M.Sc.,\n"
                     "CHARLIE SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY"):
            with self.subTest(body=body):
                self.assertEqual(three, self.names(EN_HEAD + body))
        self.assertEqual(["สมมุติ ตัวอย่าง", "สมมาตร ตัวอย่าง"],
                         self.names(TH_HEAD + "สมมุติ ตัวอย่าง, วุฒิบัตร สาขาทันตกรรม\nสำหรับเด็ก, สมมาตร ตัวอย่าง, วว",
                                    "\n\nบทคัดย่อ\nเนื้อความสมมุติ"))

    def test_the_last_subject_is_read_whole(self):
        block = checker_module.abstract_committee_block(
            EN_HEAD + "ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC\nDENTISTRY\n\nABSTRACT\nMade-up text.")[1]
        self.assertTrue(block.endswith("PEDIATRIC DENTISTRY"), block)

    def test_the_abstract_text_is_not_read_when_its_heading_is_unreadable(self):
        block = checker_module.abstract_committee_block(
            EN_HEAD + "ALPHA SAMPLE, Ph.D., BRAVO SAMPLE, DIPLOMATE, THAI BOARD OF SURGERY\n"
            "This made-up study, in two parts, tests the system.")[1]
        self.assertTrue(block.endswith("BOARD OF SURGERY"), block)


class Update291AbstractRules(unittest.TestCase):
    """ข้อของหน้าบทคัดย่อ: ถูกรูปแบบ = ไม่มีข้อเลย · ข้อที่ผิดจริงยังขึ้นเหมือนเดิม"""

    def test_a_correct_list_with_boards_has_no_item(self):
        blocks = (
            "ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY, BRAVO SAMPLE, M.Sc., "
            "CHARLIE SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRIC DENTISTRY",
            "ALPHA SAMPLE, D.D.S., Dip. Thai Board of Oral and Maxillofacial Surgery, BRAVO SAMPLE, Ph.D., "
            "CHARLIE SAMPLE, M.D., FELLOWSHIP IN PEDIATRIC CARDIOLOGY",
            "ALPHA SAMPLE, M.D., CERT. IN CLINICAL EPIDEMIOLOGY, BRAVO SAMPLE, Pharm.D., BCP, CHARLIE SAMPLE, Ph.D.",
        )
        for block in blocks:
            with self.subTest(block=block[:40]):
                self.assertEqual([], abstract_items(block, count=3))
        self.assertEqual([], abstract_items("อัลฟา ตัวอย่าง, พ.บ., วว, บราโว ตัวอย่าง, ท.บ., หนังสืออนุมัติ สาขาทันตกรรมจัดฟัน, "
                                            "ชาร์ลี ตัวอย่าง, ปร.ด.", english=False, count=3))

    def test_a_missing_qualification_is_still_red(self):
        found = abstract_items("ALPHA SAMPLE, DIPLOMATE, THAI BOARD OF PEDIATRICS, BRAVO SAMPLE", count=2)
        self.assertTrue(any(zone == "RED" and "BRAVO SAMPLE" in text for zone, text in found), found)
        self.assertFalse(any("ALPHA SAMPLE" in text or "THAI BOARD" in text for _zone, text in found), found)

    def test_a_board_qualification_is_not_a_bare_subject(self):
        block = "ALPHA SAMPLE, M.D. THAI BOARD OF PEDIATRICS, BRAVO SAMPLE, Ph.D."
        self.assertEqual([], checker_module.abstract_committee_bare_subjects(block))
        self.assertEqual(["Ph.D. Management Science"],
                         checker_module.abstract_committee_bare_subjects("ALPHA SAMPLE, Ph.D. Management Science"))

    def test_a_lowercase_name_is_still_reported(self):
        found = abstract_items("Alpha Sample, DIPLOMATE, THAI BOARD OF PEDIATRICS, BRAVO SAMPLE, Ph.D.", count=2)
        self.assertTrue(any("ตัวพิมพ์ใหญ่" in text and "Alpha Sample" in text for _zone, text in found), found)
        self.assertFalse(any("THAI BOARD" in text for _zone, text in found), found)

    def test_the_count_matches_the_approved_committee(self):
        block = "ALPHA SAMPLE, M.D., THAI BOARD OF OBSTETRICS AND GYNECOLOGY, BRAVO SAMPLE, Ph.D."
        self.assertEqual([], abstract_items(block, count=2))
        self.assertTrue(abstract_items(block, count=3))


class Update291SignaturePage(unittest.TestCase):
    def test_diplomate_under_a_name_is_not_part_of_the_name(self):
        words = []
        for top, right in ((100, DOTS), (130, "Assoc. Prof. Teacher1 Madeup"), (143, "Diplomate,"),
                           (156, "Thai Board of Made-up Surgery"), (180, DOTS), (210, "Prof. Dean Madeup,"),
                           (223, "Dean")):
            words += line(top, "", right)
        members, quals, _bottom, _raw = signature_committee_slots(_Page(words))
        self.assertEqual("Teacher1 Madeup", members[1])
        self.assertTrue(quals[1].startswith("Diplomate"))

    def test_a_plain_name_continuation_still_joins(self):
        words = []
        for top, right in ((100, DOTS), (130, "Assoc. Prof. Teacher1"), (143, "Madeup,"), (156, "Ph.D. (Field 1)"),
                           (180, DOTS), (210, "Prof. Dean Madeup,"), (223, "Dean")):
            words += line(top, "", right)
        members = signature_committee_slots(_Page(words))[0]
        self.assertEqual("Teacher1 Madeup", members[1].rstrip(","))

    def test_a_last_visible_row_with_a_board_qualification_is_a_member(self):
        """แถวที่มองเห็นแถวสุดท้ายเป็นกรรมการ (แถวสถาบันถมขาว) — คุณวุฒิไม่มีจุดก็นับ (เดิมรับแค่ตัวย่อมีจุด)"""
        cells = [("Miss Student Madeup", "Assoc. Prof. Teacher1 Madeup,", "Candidate", "Ph.D. (Field 1)"),
                 ("", "Asst. Prof. Teacher2 Madeup,", "", "Diplomate, Thai Board of Made-up Surgery")]
        members = signature_committee_slots(page(cells, institution=None))[0]
        self.assertEqual(["Teacher1 Madeup", "Teacher2 Madeup"], checker_module.committee_name_list(members))

    def test_a_blank_name_line_with_a_qualification_below_has_no_name(self):
        words = []
        for top, left, right in ((100, DOTS, DOTS), (130, "Miss Student Madeup", ""),
                                 (143, "Candidate", "Diplomate, Thai Board of Made-up Surgery"),
                                 (180, DOTS, DOTS), (210, "Prof. Dean Madeup,", "Prof. Head Madeup,"),
                                 (223, "Dean", "Program Director")):
            words += line(top, left, right)
        self.assertEqual([], checker_module.committee_name_list(signature_committee_slots(_Page(words))[0]))


if __name__ == "__main__":
    unittest.main()
