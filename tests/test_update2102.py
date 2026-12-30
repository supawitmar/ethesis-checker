"""อัปเดต 2.10.2 — หัวกระดาษเหนือบล็อกชื่อเรื่องไม่ใช่คำเกินของชื่อเรื่อง

2.10.1 นับหัวกระดาษแบบย่อ "Fac. of Grad. Studies, Mahidol Univ. iv" (ไม่มี "/") และหัวกระดาษของไฟล์ Turnitin เป็นคำเกิน
ของชื่อเรื่อง ได้แดง FORM.APPROVED_MATCH ผิด · ตอนนี้บล็อกชื่อเรื่องเริ่มหลังหัวกระดาษ (_title_page_head) ทั้งข้อแจ้งคำเกิน
และข้อความ "ชื่อเรื่องไม่ตรง…" ที่ยกบล็อกมาแสดง · คำเกินจริงยังแดง และชื่อเรื่องที่มีชื่อมหาวิทยาลัยอยู่จริงไม่ถูกตัด
ชื่อเรื่อง ชื่อคน และเล่มในเทสต์เป็นข้อความสมมุติทั้งหมด
"""
import unittest

from checker import _title_as_printed, _title_page_head, compare_reference_text, title_mismatch_detail
from test_update2101 import (NAME_EN, NAME_TH, RULE, abstract_en, abstract_th, check, cover_en, cover_th, detail,
                             items, run, sig_en, sig_th, title_rows)
from test_update26_signature import en_book, th_book

# ชื่อเรื่องยาวพอให้หัวกระดาษสั้นกว่าชื่อเรื่อง (ส่วนที่เกินยาวกว่าชื่อเรื่อง 2.10.1 คงผลเดิมอยู่แล้ว)
LONG_EN = "A MADE-UP STUDY OF QUIET GARDENS AND THE PEOPLE WHO VISIT THEM IN A SMALL TOWN"
LONG_EN_LINES = ("A MADE-UP STUDY OF QUIET GARDENS AND THE PEOPLE", "WHO VISIT THEM IN A SMALL TOWN")
LONG_TH = "การศึกษาสมมุติเรื่องสวนเงียบและผู้มาเยือนในเมืองเล็กตัวอย่างแห่งหนึ่ง"
LONG_TH_LINES = ("การศึกษาสมมุติเรื่องสวนเงียบและผู้มาเยือน", "ในเมืองเล็กตัวอย่างแห่งหนึ่ง")
TURNITIN = "Page 12 of 83 - Integrity Submission Submission ID trn:oid:::1111:22223333"

HEADS_EN = [
    "Fac. of Grad. Studies, Mahidol Univ. iv",           # แบบที่เจอในเล่มจริง: ย่อ เลขหน้าท้าย ไม่มี "/"
    "iv Fac. of Grad. Studies, Mahidol Univ.",           # เลขหน้าอยู่หน้า
    "Fac. of Grad. Studies, Mahidol Univ.",              # ไม่มีเลขหน้า
    "Fac. of Grad. Studies, Mahidol Univ. Thesis / iv",  # มี "/"
    "Fac. of Grad. Studies, Mahidol Univ. Thesis iv",    # มี "Thesis" คั่น
    "Fac. of Grad. Studies, Mahidol Univ. M.Sc. iv",     # มีชื่อปริญญาคั่น
    "Fac. of Grad. Studies, Mahidol Univ. M.Sc. (Made-up Science) / iv",
    "iv Fac. of Grad. Studies, Mahidol Univ. Ph.D. (Made-up Science)",
    "FAC. OF GRAD. STUDIES, MAHIDOL UNIV. IV",           # ตัวพิมพ์ใหญ่
    "fac. of grad. studies, mahidol univ. iv",           # ตัวพิมพ์เล็ก
    "Fac.of Grad.Studies,Mahidol Univ. iv",              # เว้นวรรคต่างกัน
    "Fac of Grad Studies Mahidol Univ iv",               # ไม่มีจุด
    "Faculty of Graduate Studies, Mahidol University iv",  # แบบเต็ม
    "Faculty of Graduate Studies, Mahidol University",
    "Graduate Studies, Mahidol University iv",           # ไม่มีคำว่า Faculty
    "Fac. of Graduate Studies, Mahidol U. iv",           # ย่อเหลือ "U."
    "Fac. of Grad. Studies, Mahidol Univ. M.Sc.(Tech. of Made-up Sys.) iv",  # มีจุดในวงเล็บติดชื่อปริญญา
    "Faculty of Example Medicine, Mahidol University iv",  # ชื่อคณะอื่น
    "Faculty of Example Medicine, Mahidol University",
    TURNITIN,
    "Page 12 13 of 83 - Integrity Submission Submission ID trn:oid:::1111:22223333",  # เลขกำกับของ Turnitin แทรก
]
HEADS_TH = [
    "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล ง",
    "ง บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล",
    "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล วิทยานิพนธ์ / ง",
    "บัณฑิตวิทยาลัย มหาวิทยาลัยมหิดล วิทยานิพนธ์ ง",
    "บัณฑิตวิทยาลัย ม.มหิดล วท.ม. ง",
    "บัณฑิตวิทยาลัย ม. มหิดล วท.ม. (วิทยาศาสตร์สมมุติ) / ง",
    "ม.มหิดล วท.ม. ง",                                  # ย่อทั้งชื่อมหาวิทยาลัย
    "ง ม.มหิดล",
    "คณะสมมุติศาสตร์ มหาวิทยาลัยมหิดล ง",                 # ชื่อคณะอื่น
    "คณะสมมุติศาสตร์ มหาวิทยาลัยมหิดล",
    TURNITIN,
]


def quoted(page, title, name):
    """ข้อความแดงแบบที่ run_check ทำทั้งสองทาง — ไม่ตรงทั้งหน้า: ยกบล็อกที่พิมพ์ (_title_as_printed) · ตรง: ดูคำเกิน"""
    compared = compare_reference_text(page, title, "title")
    compared = (_title_as_printed(compared, page, title, name) if compared["status"] != "exact"
                else check(page, title, name))
    return str(title_mismatch_detail("ชื่อเรื่อง", compared, title))


def headed(head, page):
    """แทนบรรทัดเลขหน้าบรรทัดแรกของหน้าด้วยหัวกระดาษ"""
    return head + "\n" + page.split("\n", 1)[1]


class RunningHeadsAreNotTitleWords(unittest.TestCase):
    """หัวกระดาษไม่ใช่ส่วนของชื่อเรื่อง — ชื่อเรื่องที่ถูกยังผ่าน"""

    def assertPasses(self, page, title, name):
        self.assertEqual("exact", check(page, title, name)["status"], page)

    def test_english_abstract_with_every_form_of_running_head(self):
        for head in HEADS_EN:
            with self.subTest(head=head):
                self.assertPasses(headed(head, abstract_en(*LONG_EN_LINES)), LONG_EN, NAME_EN)

    def test_english_cover_and_signature_pages(self):
        for head in HEADS_EN:
            with self.subTest(head=head):
                self.assertPasses(head + "\n" + cover_en(*LONG_EN_LINES), LONG_EN, NAME_EN)
                self.assertPasses(headed(head, sig_en("Thesis", "entitled", *LONG_EN_LINES)), LONG_EN, NAME_EN)

    def test_thai_abstract_cover_and_signature_pages(self):
        for head in HEADS_TH:
            with self.subTest(head=head):
                self.assertPasses(headed(head, abstract_th(*LONG_TH_LINES)), LONG_TH, NAME_TH)
                self.assertPasses(head + "\n" + cover_th(*LONG_TH_LINES), LONG_TH, NAME_TH)
                self.assertPasses(headed(head, sig_th("วิทยานิพนธ์", "เรื่อง", *LONG_TH_LINES)), LONG_TH, NAME_TH)

    def test_a_wrong_title_is_quoted_without_the_running_head(self):
        wrong = ("A MADE-UP STUDY OF GARDENS", "IN A SMALL TOWN")
        for head in HEADS_EN:
            with self.subTest(head=head):
                for page in (headed(head, abstract_en(*wrong)), head + "\n" + cover_en(*wrong)):
                    text = quoted(page, LONG_EN, NAME_EN)
                    self.assertIn('"A MADE-UP STUDY OF GARDENS IN A SMALL TOWN"', text)
                    self.assertNotIn("Fac", text)
                    self.assertNotIn("Page 12", text)
        wrong_th = ("การศึกษาสมมุติเรื่องสวน", "ในเมืองเล็กตัวอย่างแห่งหนึ่ง")
        for head in HEADS_TH:
            with self.subTest(head=head):
                text = quoted(headed(head, abstract_th(*wrong_th)), LONG_TH, NAME_TH)
                self.assertIn('"การศึกษาสมมุติเรื่องสวนในเมืองเล็กตัวอย่างแห่งหนึ่ง"', text)
                self.assertNotIn("มหิดล", text)


class SurplusWordsBesideARunningHeadAreStillRed(unittest.TestCase):
    """คำเกินจริงยังแดง และชี้เฉพาะคำเกิน ไม่รวมหัวกระดาษ"""

    def test_surplus_in_front_and_behind_with_a_running_head(self):
        for head in HEADS_EN:
            with self.subTest(head=head):
                front = detail(headed(head, abstract_en("PILOT " + LONG_EN_LINES[0], LONG_EN_LINES[1])),
                               LONG_EN, NAME_EN)
                self.assertIn('"PILOT" เกินมา', front)
                self.assertNotIn("Fac", front)
                behind = detail(headed(head, abstract_en(LONG_EN_LINES[0], LONG_EN_LINES[1] + " IN SPRING")),
                                LONG_EN, NAME_EN)
                self.assertIn('"IN SPRING" เกินมา', behind)
                self.assertNotIn("Fac", behind)

    def test_thai_surplus_with_a_running_head(self):
        for head in HEADS_TH:
            with self.subTest(head=head):
                text = detail(headed(head, abstract_th("ผลกระทบของ" + LONG_TH_LINES[0], LONG_TH_LINES[1])),
                              LONG_TH, NAME_TH)
                self.assertIn('"ผลกระทบของ" เกินมา', text)
                self.assertNotIn("บัณฑิตวิทยาลัย", text)

    def test_surplus_on_a_turnitin_cover(self):
        text = detail(TURNITIN + "\n" + cover_en(*LONG_EN_LINES[:1], LONG_EN_LINES[1] + " IN SPRING"), LONG_EN, NAME_EN)
        self.assertIn('"IN SPRING" เกินมา', text)
        self.assertNotIn("Page 12", text)

    def test_surplus_that_names_the_university_is_still_red(self):
        # ชื่อเรื่องบรรทัดเดียวที่มีคำเกิน — 2.10.1 ข้ามบรรทัดนี้เพราะมีชื่อมหาวิทยาลัย บล็อกจึงว่าง แล้วผ่านเงียบ
        page = abstract_en(LONG_EN + " AT MAHIDOL UNIVERSITY")
        self.assertIn('"AT MAHIDOL UNIVERSITY" เกินมา', detail(page, LONG_EN, NAME_EN))
        page = abstract_th(LONG_TH + "ในมหาวิทยาลัยมหิดล")
        self.assertIn('"ในมหาวิทยาลัยมหิดล" เกินมา', detail(page, LONG_TH, NAME_TH))
        page = abstract_en(LONG_EN_LINES[0], LONG_EN_LINES[1] + " AT MAHIDOL UNIVERSITY")
        self.assertIn('"AT MAHIDOL UNIVERSITY" เกินมา', detail(page, LONG_EN, NAME_EN))
        page = headed(HEADS_EN[0], abstract_en(*LONG_EN_LINES, "AT MAHIDOL UNIVERSITY"))
        self.assertIn('"AT MAHIDOL UNIVERSITY" เกินมา', detail(page, LONG_EN, NAME_EN))
        page = abstract_th(LONG_TH_LINES[0], LONG_TH_LINES[1] + "ในมหาวิทยาลัยมหิดล")
        self.assertIn('"ในมหาวิทยาลัยมหิดล" เกินมา', detail(page, LONG_TH, NAME_TH))


class TitlesThatNameTheUniversity(unittest.TestCase):
    """ชื่อเรื่องที่มีคำว่า Mahidol University / มหาวิทยาลัยมหิดล / Faculty อยู่จริง ไม่ถูกตัดทิ้ง"""

    TITLES_EN = [
        ("QUIET GARDENS AND THE PEOPLE WHO VISIT THEM AT MAHIDOL UNIVERSITY",
         ("QUIET GARDENS AND THE PEOPLE WHO VISIT THEM AT", "MAHIDOL UNIVERSITY")),
        ("MAHIDOL UNIVERSITY STAFF AND THE QUIET GARDENS THEY VISIT",
         ("MAHIDOL UNIVERSITY", "STAFF AND THE QUIET GARDENS THEY VISIT")),
        ("MAHIDOL UNIVERSITY STAFF AND THE QUIET GARDENS THEY VISIT",
         ("MAHIDOL UNIVERSITY STAFF AND THE", "QUIET GARDENS THEY VISIT")),
        ("FACULTY OF GRADUATE STUDIES STAFF AND THE QUIET GARDENS THEY VISIT",
         ("FACULTY OF GRADUATE STUDIES", "STAFF AND THE QUIET GARDENS THEY VISIT")),
    ]
    TITLES_TH = [
        ("สวนเงียบและผู้มาเยือนในมหาวิทยาลัยมหิดล", ("สวนเงียบและผู้มาเยือนใน", "มหาวิทยาลัยมหิดล")),
        ("มหาวิทยาลัยมหิดลกับสวนเงียบและผู้มาเยือน", ("มหาวิทยาลัยมหิดล", "กับสวนเงียบและผู้มาเยือน")),
        ("บัณฑิตวิทยาลัยกับสวนเงียบและผู้มาเยือน", ("บัณฑิตวิทยาลัย", "กับสวนเงียบและผู้มาเยือน")),
    ]

    def test_english_titles_on_every_page(self):
        for title, lines in self.TITLES_EN:
            for page in (abstract_en(*lines), cover_en(*lines), sig_en("Thesis", "entitled", *lines),
                         abstract_en(title), headed(HEADS_EN[0], abstract_en(*lines))):
                with self.subTest(page=page):
                    self.assertEqual("exact", check(page, title, NAME_EN)["status"])

    def test_thai_titles_on_every_page(self):
        for title, lines in self.TITLES_TH:
            for page in (abstract_th(*lines), cover_th(*lines), sig_th("วิทยานิพนธ์", "เรื่อง", *lines),
                         abstract_th(title), headed(HEADS_TH[0], abstract_th(*lines))):
                with self.subTest(page=page):
                    self.assertEqual("exact", check(page, title, NAME_TH)["status"])

    def test_surplus_beside_such_a_title_is_still_red(self):
        title, lines = self.TITLES_EN[1]
        self.assertIn('"PILOT" เกินมา', detail(abstract_en("PILOT " + lines[0], lines[1]), title, NAME_EN))
        title, lines = self.TITLES_TH[1]
        self.assertIn('"ผลกระทบของ" เกินมา', detail(abstract_th("ผลกระทบของ" + lines[0], lines[1]), title, NAME_TH))


class TheRecogniserItself(unittest.TestCase):
    def test_heads(self):
        for head in HEADS_EN + HEADS_TH:
            with self.subTest(head=head):
                self.assertTrue(_title_page_head(head))

    def test_not_heads(self):
        for line in ("QUIET GARDENS AT MAHIDOL UNIVERSITY", "MAHIDOL UNIVERSITY STAFF AND", "สวนเงียบในมหาวิทยาลัยมหิดล",
                     "QUIET GARDENS AT MAHIDOL UNIVERSITY PHASE II", "FACULTY GARDENS AT MAHIDOL UNIVERSITY SCHOOLS",
                     "A MADE-UP STUDY OF QUIET GARDENS", "iv", "Page 12 of 83", "",
                     # หน้าของ Turnitin เอง ไม่ใช่หน้าเล่ม
                     "Page 1 of 83 - Cover Page Submission ID trn:oid:::1111:22223333",
                     "Page 3 of 83 - Integrity Overview Submission ID trn:oid:::1111:22223333"):
            with self.subTest(line=line):
                self.assertFalse(_title_page_head(line))
        # ท่อนหนึ่งของชื่อเรื่องที่อนุมัติ ไม่ใช่หัวกระดาษ
        self.assertTrue(_title_page_head("MAHIDOL UNIVERSITY"))
        self.assertFalse(_title_page_head("MAHIDOL UNIVERSITY", "MAHIDOL UNIVERSITY STAFF AND THE QUIET GARDENS"))


def long_en_book():
    return [page.replace("A MADE-UP STUDY OF QUIET GARDENS", LONG_EN) for page in en_book()]


def long_th_book():
    return [page.replace("การศึกษาสมมุติเรื่องสวนเงียบ", LONG_TH).replace("A MADE-UP STUDY OF QUIET GARDENS", LONG_EN)
            for page in th_book()]


EN_APPROVED = {"program_language": "international", "doc_type": "THESIS", "title_en": LONG_EN}
TH_APPROVED = {"program_language": "thai", "doc_type": "THESIS", "title_th": LONG_TH, "title_en": LONG_EN}


class WholeBook(unittest.TestCase):
    """ผ่าน run_check ทั้งเล่ม: หัวกระดาษบนหน้าบทคัดย่อ/หน้าปกไม่ได้แดงชื่อเรื่อง · ตารางเทียบผ่านทุกหน้า"""

    def assertNoTitleFinding(self, texts, approved):
        result = run(texts, approved)
        self.assertEqual([], [i for i in items(result) if i[1] == RULE])
        self.assertTrue(all(v == "pass" for v in title_rows(result).values()), title_rows(result))

    def test_english_book_with_an_abbreviated_running_head_on_the_abstract(self):
        texts = long_en_book()
        texts[4] = headed("Fac. of Grad. Studies, Mahidol Univ. iv", texts[4])
        self.assertNoTitleFinding(texts, EN_APPROVED)

    def test_thai_book_with_running_heads_on_both_abstracts(self):
        texts = long_th_book()
        texts[4] = headed("ม.มหิดล วท.ม. ง", texts[4])
        texts[5] = headed("Fac. of Grad. Studies, Mahidol Univ. M.Sc. จ", texts[5])
        self.assertNoTitleFinding(texts, TH_APPROVED)

    def test_a_turnitin_export_of_the_front_pages(self):
        for book, approved in ((long_en_book(), EN_APPROVED), (long_th_book(), TH_APPROVED)):
            texts = [f"Page {k + 12} of 83 - Integrity Submission Submission ID trn:oid:::1111:22223333\n{page}"
                     for k, page in enumerate(book)]
            with self.subTest(approved=approved["program_language"]):
                self.assertNoTitleFinding(texts, approved)

    def test_surplus_on_a_page_with_a_running_head_is_still_one_red(self):
        clean = long_en_book()
        clean[4] = headed("Fac. of Grad. Studies, Mahidol Univ. iv", clean[4])
        changed = list(clean)
        changed[4] = changed[4].replace(LONG_EN, "PILOT " + LONG_EN, 1)
        before, after = run(clean, EN_APPROVED), run(changed, EN_APPROVED)
        new = sorted(set(items(after)) - set(items(before)))
        self.assertEqual(1, len(new), new)
        self.assertEqual(("RED", RULE), new[0][:2])
        self.assertIn('"PILOT" เกินมา', new[0][3])
        self.assertNotIn("Fac", new[0][3])

    def test_a_wrong_title_under_a_running_head_is_quoted_without_it(self):
        texts = long_en_book()
        texts[4] = headed("Fac. of Grad. Studies, Mahidol Univ. iv",
                          texts[4].replace(LONG_EN, "A MADE-UP STUDY OF GARDENS IN A SMALL TOWN", 1))
        found = [i[3] for i in items(run(texts, EN_APPROVED)) if i[1] == RULE]
        self.assertEqual(1, len(found), found)
        self.assertIn('"A MADE-UP STUDY OF GARDENS IN A SMALL TOWN"', found[0])
        self.assertNotIn("Fac", found[0])


if __name__ == "__main__":
    unittest.main()
