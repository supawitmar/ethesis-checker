"""ขอบคำไทยจากพจนานุกรม — PyThaiNLP ตัวตัดคำ newmm (อัปเดต 2.0 เจ้าของอนุมัติขอบเขต 17 ธ.ค. 2569)

ทำไมต้องมี: ภาษาไทยไม่เว้นวรรคระหว่างคำ ข้อความสรุปที่ยกคำจากเล่มมาอ้างเคยตัดกลางคำ ("ษาบัณทิตวิทยาลัย",
'หลัง "…เขตพื้น"') เพราะก่อน 2.0 ระบบเดารอยต่อคำจากรูปตัวอักษรอย่างเดียว

กติกา:
- ใช้ engine "newmm" กับพจนานุกรมที่มากับแพ็กเกจเท่านั้น ระหว่างตรวจไม่โหลดอะไรจากอินเทอร์เน็ต
  (ตั้ง PYTHAINLP_OFFLINE / PYTHAINLP_READ_ONLY ก่อน import — ไม่สร้างโฟลเดอร์ข้อมูลในเครื่องและไม่ดาวน์โหลด corpus)
- import แบบมีทางสำรอง: ไม่มีแพ็กเกจหรือ import ไม่ได้ = ทุกฟังก์ชันคืน None/False แล้วระบบใช้วิธีเดิม (ไม่มีพจนานุกรม) ทุกอย่าง
- โหลดครั้งแรกที่มีคนเรียกใช้ ไม่ใช่ตอนเปิดระบบ (เปิดระบบเร็วเท่าเดิม)
- ใช้กับข้อความที่จะยกมาอ้างในข้อความสรุปเท่านั้น ไม่ใช้กับการอ่าน PDF การแปลงฟอนต์ หรือการต่อบรรทัด
"""
import os
import re
import sys
import threading
from functools import lru_cache

ENGINE = "newmm"
_THAI = re.compile("[ก-๏]")

_lock = threading.Lock()
_loaded = False
_tokenize = None
_dictionary = frozenset()


def _load():
    """import PyThaiNLP ครั้งเดียว — ไม่ได้ = ใช้วิธีเดิม"""
    global _loaded, _tokenize, _dictionary
    if _loaded:
        return _tokenize
    with _lock:
        if _loaded:
            return _tokenize
        # ไม่ทับค่าที่ผู้ดูแลตั้งเองไว้
        os.environ.setdefault("PYTHAINLP_OFFLINE", "1")
        os.environ.setdefault("PYTHAINLP_READ_ONLY", "1")
        try:
            from pythainlp.corpus import thai_words
            from pythainlp.tokenize import word_tokenize
            _dictionary = frozenset(thai_words())
            word_tokenize("ทดสอบ", engine=ENGINE)
            _tokenize = word_tokenize
        except Exception as error:
            _tokenize, _dictionary = None, frozenset()
            # ลง log ของระบบ (.run/server.log) ครั้งเดียว — ระบบยังทำงานต่อด้วยวิธีเดิม
            print(f"thai_words: ใช้ตัวตัดคำไทยไม่ได้ ({error.__class__.__name__}) — ข้อความสรุปใช้วิธีเดิม",
                  file=sys.stderr, flush=True)
        _loaded = True
    return _tokenize


def available():
    """มีตัวตัดคำให้ใช้ไหม (False = ระบบใช้วิธีเดิม)"""
    return _load() is not None


def version():
    """เวอร์ชัน PyThaiNLP ที่ใช้อยู่ ('' = ไม่มี)"""
    if not available():
        return ""
    try:
        import pythainlp
        return getattr(pythainlp, "__version__", "")
    except Exception:
        return ""


@lru_cache(maxsize=4096)
def tokens(text):
    """ข้อความเป็นคำ ๆ (tuple ของสตริง ต่อกันได้ข้อความเดิมพอดี รวมช่องว่าง) — None = ไม่มีตัวตัดคำ/ตัดไม่ได้"""
    tokenize = _load()
    if tokenize is None or not text:
        return None
    try:
        out = tuple(tokenize(text, engine=ENGINE, keep_whitespace=True))
    except Exception:
        return None
    return out if "".join(out) == text else None


def has_thai(token):
    return bool(_THAI.search(token or ""))


def known(token):
    """เป็นคำไทยในพจนานุกรม"""
    _load()
    return token in _dictionary


def solid(token):
    """ขอบสองข้างของโทเค็นนี้เชื่อได้: ช่องว่าง · ไม่มีอักษรไทย (อังกฤษ ตัวเลข วงเล็บ) · คำไทยที่มีในพจนานุกรม

    โทเค็นไทยที่ไม่มีในพจนานุกรม (ชื่อเฉพาะ คำสะกดผิด) ตัวตัดคำแบ่งตามพยางค์เอง ขอบของมันจึงไม่ใช่ขอบคำที่แน่นอน
    """
    return not token.strip() or not has_thai(token) or known(token)
