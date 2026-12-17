// เทสต์การแก้ข้อความถึงนักศึกษาก่อนบันทึก (อัปเดต 1.32) — สคริปต์ของหน้ารายงานนอกเบราว์เซอร์ ด้วย DOM จำลองเล็ก ๆ
//   ปุ่มแก้ปิดเมื่อยังตัดสินไม่ครบ · แก้แล้วกดการ์ด = ถามก่อน · คืนข้อความจากระบบ · คัดลอก/พิมพ์ใช้ข้อความที่แก้
//   แยกไทย/อังกฤษ · รีเฟรชแล้วข้อความที่แก้ + คำตัดสินกลับมา · ชีทได้แค่เครื่องหมาย · กันยาวเกิน
// รัน:  node tests/test_summary_edit.js
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'report.html'), 'utf8');
const source = html.split('<script>')[1].split('</script>')[0];

let failures = 0;
function check(label, actual, wanted) {
  if (String(actual) !== String(wanted)) {
    failures += 1;
    console.error(`FAIL ${label}\n  ได้   ${actual}\n  ต้องเป็น ${wanted}`);
  }
}

function el(extra) {
  const classes = new Set((extra && extra.classes) || []);
  const node = Object.assign({
    hidden: false, textContent: '', value: '', readOnly: true, title: '', dataset: {}, attrs: {},
    classList: {
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
      contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); },
    },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    querySelector: () => null, querySelectorAll: () => [],
    closest: () => null, focus() {}, scrollIntoView() {}, select() {},
  }, extra || {});
  delete node.classes;
  return node;
}

function issueCard(zone, idx) {
  const card = el({ classes: ['issue', zone], attrs: { 'data-zone': zone, 'data-idx': String(idx) } });
  const pass = el({ classes: ['pf', 'pass'] });
  const fail = el({ classes: ['pf', 'fail'] });
  [pass, fail].forEach((b) => { b.closest = (sel) => (sel === '.hc, .issue' ? card : null); });
  card.querySelectorAll = (sel) => (sel === '.pf' ? [pass, fail] : []);
  card.querySelector = (sel) => (sel === '.pf.pass' ? pass : sel === '.pf.fail' ? fail : null);
  card.pass = pass; card.fail = fail;
  card.state = () => (card.classList.contains('state-pass') ? 'pass'
    : card.classList.contains('state-fail') ? 'fail' : '');
  return card;
}

function load(opts) {
  const cards = opts.cards;
  const ids = {};
  ['edit-btn', 'edit-bar', 'edit-badge', 'edit-reset', 'edit-warn', 'edit-note', 'copy-error', 'sheet-msg',
   'copy-btn'].forEach((id) => { ids[id] = el(); });
  ids['plain-summary-data'] = el({ textContent: JSON.stringify(opts.plain) });
  const ta = el({ classes: ['copy-text'] });
  ta.value = opts.plain;
  const printable = el({ textContent: opts.plain });
  const box = el({ attrs: { 'data-job': 'job-1' } });
  const by = (zones, state) => cards.filter((c) => zones.indexOf(c.getAttribute('data-zone')) !== -1
    && (!state || c.classList.contains('state-' + state)));
  const document = {
    body: { dataset: { job: 'job-1' } }, documentElement: {},
    getElementById: (id) => ids[id] || null,
    querySelector: (sel) => ({ '.copy-text': ta, '.copy-print': printable, '.copybox': box }[sel] || null),
    querySelectorAll: (sel) => {
      if (sel === '.issue[data-zone="ORANGE"], .issue[data-zone="YELLOW"]') return by(['ORANGE', 'YELLOW']);
      if (sel === '.issue[data-zone="ORANGE"]') return by(['ORANGE']);
      if (sel === '.issue[data-zone="YELLOW"]') return by(['YELLOW']);
      if (sel === '.issue.state-fail[data-zone]') return by(['RED', 'ORANGE', 'YELLOW'], 'fail');
      if (sel === '.issue.state-pass[data-zone="ORANGE"], .issue.state-pass[data-zone="YELLOW"]')
        return by(['ORANGE', 'YELLOW'], 'pass');
      return [];
    },
    addEventListener: () => {}, createElement: () => el(),
  };
  const store = new Map(Object.entries(opts.storage || {}));
  const calls = { confirm: [], copied: [], fetch: [] };
  const sandbox = {
    document, console, clearTimeout: () => {}, setTimeout: (fn) => { calls.timer = fn; return 1; },
    addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    location: { href: '' }, localStorage: { getItem: () => null, setItem: () => {} },
    sessionStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v),
                      removeItem: (k) => store.delete(k) },
    confirm: (msg) => { calls.confirm.push(msg); return calls.answer; },
    navigator: { clipboard: { writeText: (t) => { calls.copied.push(t); return Promise.resolve(); } } },
    fetch: (url, init) => {
      calls.fetch.push({ url, body: JSON.parse((init && init.body) || '{}') });
      return Promise.resolve({ status: 200, ok: true,
        json: () => Promise.resolve(url.indexOf('/sheet/') === 0 ? { ok: true, decision: 'x' }
                                                                  : { plain: opts.plain, verdict: 'ผ่าน',
                                                                      details: opts.details || '' }) });
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: 'report.html' });
  sandbox.renderSummary();
  return { sandbox, ids, ta, printable, store, calls };
}
const ev = { preventDefault() {} };
const tick = () => new Promise((r) => setImmediate(r));
const PLAIN = 'รอยืนยัน 1 จุด ดังต่อไปนี้\n\nส่วนนำ\n1. หน้า 2';

(async () => {
  // ---- ยังตัดสินไม่ครบ = ปุ่มปิด กดแล้วบอกเหตุ ไม่เข้าโหมดแก้ ----
  const cards = [issueCard('ORANGE', 0)];
  const page = load({ cards, plain: PLAIN });
  const { sandbox, ids, ta, printable, store, calls } = page;
  check('ยังไม่ตัดสิน: ปุ่มปิด', ids['edit-btn'].getAttribute('aria-disabled'), 'true');
  sandbox.toggleSummaryEdit(ev, ids['edit-btn']);
  check('ยังไม่ตัดสิน: ไม่เข้าโหมดแก้', sandbox.SUMMARY_EDITING, false);
  check('ยังไม่ตัดสิน: textarea ยังอ่านอย่างเดียว', ta.readOnly, true);
  check('ยังไม่ตัดสิน: บอกเหตุ', /ตัดสินให้ครบก่อน/.test(ids['edit-note'].textContent), true);

  // ---- ตัดสินครบ = ปุ่มเปิด แก้แล้วคัดลอก/พิมพ์ใช้ข้อความที่แก้ ----
  sandbox.setPF(cards[0].pass, 'pass');
  sandbox.renderSummary();
  check('ตัดสินครบ: ปุ่มเปิด', ids['edit-btn'].getAttribute('aria-disabled'), 'false');
  sandbox.toggleSummaryEdit(ev, ids['edit-btn']);
  check('เข้าโหมดแก้', ta.readOnly, false);
  check('ป้ายปุ่มตอนแก้', ids['edit-btn'].textContent, '✓ แก้เสร็จ');
  check('คำเตือนขึ้นตอนแก้', ids['edit-warn'].hidden, false);
  ta.value = 'ข้อความที่เจ้าหน้าที่แก้เอง';
  sandbox.summaryTyped(ta);
  check('ป้าย "ข้อความถูกแก้ด้วยมือ"', ids['edit-badge'].hidden, false);
  check('ปุ่มคืนข้อความ', ids['edit-reset'].hidden, false);
  check('พิมพ์ใช้ข้อความที่แก้', printable.textContent, 'ข้อความที่เจ้าหน้าที่แก้เอง');
  sandbox.copySummary(ev, ids['copy-btn']);
  check('คัดลอกใช้ข้อความที่แก้', calls.copied[0], 'ข้อความที่เจ้าหน้าที่แก้เอง');
  check('เก็บไว้ในแท็บ', JSON.parse(store.get('ethesis-summary-edit:job-1')).edits.th, 'ข้อความที่เจ้าหน้าที่แก้เอง');
  sandbox.renderSummary();     // ผลตอบกลับของการอัปเดตที่มาถึงทีหลัง ต้องไม่เขียนทับ
  check('ไม่ถูกเขียนทับเงียบ ๆ', ta.value, 'ข้อความที่เจ้าหน้าที่แก้เอง');

  // ---- สลับภาษา: อีกฝั่งเป็นข้อความจากระบบ และบอกชัด · กลับมาแล้วข้อความที่แก้ยังอยู่ ----
  sandbox.LANG = 'en';
  sandbox.renderSummary();
  check('EN = ข้อความจากระบบ', ta.value, sandbox.trSummary(PLAIN));
  check('EN บอกว่าที่แก้อยู่ฉบับไทย', /edited by hand is in the Thai version/.test(ids['edit-note'].textContent), true);
  check('EN ไม่มีป้ายแก้', ids['edit-badge'].hidden, true);
  sandbox.LANG = 'th';
  sandbox.renderSummary();
  check('กลับไทย ข้อความที่แก้ยังอยู่', ta.value, 'ข้อความที่เจ้าหน้าที่แก้เอง');

  // ---- กดการ์ดหลังแก้ = ถาม · ยกเลิก = ไม่เปลี่ยนอะไร ----
  calls.answer = false;
  sandbox.setPF(cards[0].fail, 'fail');
  check('ถามก่อน', calls.confirm.length, 1);
  check('ยกเลิก: การ์ดคงเดิม', cards[0].state(), 'pass');
  check('ยกเลิก: ข้อความที่แก้ยังอยู่', ta.value, 'ข้อความที่เจ้าหน้าที่แก้เอง');
  sandbox.passAll('ORANGE');
  check('ผ่านทั้งหมดก็ถาม', calls.confirm.length, 2);
  calls.answer = true;
  sandbox.setPF(cards[0].fail, 'fail');
  check('ตกลง: การ์ดเปลี่ยน', cards[0].state(), 'fail');
  check('ตกลง: ทิ้งข้อความที่แก้', sandbox.summaryEdited(), false);
  check('ตกลง: ข้อความจากระบบกลับมา', ta.value, PLAIN);
  check('ตกลง: ลบที่เก็บในแท็บ', store.has('ethesis-summary-edit:job-1'), false);
  check('ตกลง: ออกจากโหมดแก้', ta.readOnly, true);

  // ---- คืนข้อความจากระบบ ----
  sandbox.toggleSummaryEdit(ev, ids['edit-btn']);
  ta.value = 'แก้อีกรอบ';
  sandbox.summaryTyped(ta);
  calls.answer = true;
  sandbox.restoreSystemSummary();
  check('คืนข้อความจากระบบ', ta.value, PLAIN);
  check('คืนแล้วไม่มีป้าย', ids['edit-badge'].hidden, true);
  ta.value = PLAIN;
  sandbox.summaryTyped(ta);
  check('แก้กลับจนเท่าของระบบ = ไม่ถือว่าแก้', sandbox.summaryEdited(), false);

  // ---- กันยาวเกิน ----
  ta.value = 'ก'.repeat(25000);
  sandbox.summaryTyped(ta);
  check('ยาวสุด 20,000 ตัว', sandbox.SUMMARY_EDITS.th.length, 20000);

  // ---- ชีท (1.32.1): ข้อความที่แก้ของภาษานี้ไปช่องรายละเอียด + เครื่องหมาย · คำตัดสินเท่าเดิม ----
  sandbox.saveToSheet(ev, el());
  await tick(); await tick(); await tick();
  const sent = calls.fetch.filter((c) => c.url.indexOf('/sheet/') === 0)[0];
  check('ชีท: เครื่องหมายแก้ด้วยมือ', sent && sent.body.summary_edited, true);
  check('ชีท: ข้อความที่แก้ไปช่องรายละเอียด', sent && sent.body.summary_text, 'ก'.repeat(20000));
  check('ชีท: ไม่ใช่ทางคำแปลเดิม', sent && sent.body.details_en, undefined);
  check('ชีท: คำตัดสินเท่าเดิม', JSON.stringify(sent && sent.body.failed), '["ORANGE:0"]');

  // ---- ชีท: ตัดย่อหน้าปิดท้ายที่ไม่ได้แก้ออก · แก้ในย่อหน้าปิดท้าย = ส่งทั้งก้อน · ไม่แก้ = ไม่ส่งข้อความ ----
  {
    const DETAILS = 'กรุณาแก้ไขทั้งหมด 2 จุด ดังต่อไปนี้\n\nส่วนนำ\n1. หน้า 1\n2. หน้า 2';
    const FULL = DETAILS + '\n\nนศ. ไม่มีค่าปรับ\nกรุณาส่งกลับเข้าสู่ระบบอีกครั้ง';
    const one = [issueCard('YELLOW', 0)];
    const p = load({ cards: one, plain: FULL, details: DETAILS });
    p.sandbox.setPF(one[0].fail, 'fail');
    const save = async () => {
      p.calls.fetch.length = 0;
      p.sandbox.saveToSheet(ev, el());
      await tick(); await tick(); await tick();
      return p.calls.fetch.filter((c) => c.url.indexOf('/sheet/') === 0)[0].body;
    };
    let body = await save();
    check('ไม่แก้: ไม่ส่งข้อความ', body.summary_text, undefined);
    check('ไม่แก้: ไม่มีเครื่องหมาย', body.summary_edited, false);
    p.sandbox.toggleSummaryEdit(ev, p.ids['edit-btn']);
    p.ta.value = FULL.replace('\n2. หน้า 2', '');            // ลบข้อ 2 ที่ระบบแจ้งผิด
    p.sandbox.summaryTyped(p.ta);
    body = await save();
    check('แก้: ช่องรายละเอียดไม่มีย่อหน้าค่าปรับ', body.summary_text,
          'กรุณาแก้ไขทั้งหมด 2 จุด ดังต่อไปนี้\n\nส่วนนำ\n1. หน้า 1');
    p.ta.value = FULL.replace('\n2. หน้า 2', '').replace('ไม่มีค่าปรับ', 'ไม่มีค่าปรับครับ');
    p.sandbox.summaryTyped(p.ta);
    body = await save();
    check('แก้ย่อหน้าปิดท้ายด้วย: ส่งทั้งก้อนตามที่เห็น', /ไม่มีค่าปรับครับ/.test(body.summary_text), true);
    p.sandbox.LANG = 'en';
    p.sandbox.renderSummary();
    body = await save();
    check('แก้ไว้ฉบับไทย หน้าเป็นอังกฤษ: ไม่ส่งข้อความที่แก้', body.summary_text, undefined);
    check('แก้ไว้ฉบับไทย หน้าเป็นอังกฤษ: ใช้คำแปลระบบตามเดิม', body.details_en, p.sandbox.trSummary(DETAILS));
    check('แก้ไว้ฉบับไทย หน้าเป็นอังกฤษ: ยังมีเครื่องหมาย', body.summary_edited, true);
  }

  // ---- รีเฟรชหน้า: ข้อความที่แก้ + คำตัดสินชุดนั้นกลับมา ----
  const saved = { v: 1, edits: { th: 'ข้อความที่แก้ก่อนรีเฟรช', en: null },
                  failed: [], passed: ['ORANGE:0'], staff: [], requirements: false };
  const fresh = [issueCard('ORANGE', 0)];
  const again = load({ cards: fresh, plain: PLAIN,
                       storage: { 'ethesis-summary-edit:job-1': JSON.stringify(saved) } });
  check('รีเฟรช: โหลดกลับ', again.sandbox.loadSummaryEdits(), true);
  again.sandbox.renderSummary();
  check('รีเฟรช: คำตัดสินกลับมา', fresh[0].state(), 'pass');
  check('รีเฟรช: ข้อความที่แก้กลับมา', again.ta.value, 'ข้อความที่แก้ก่อนรีเฟรช');
  check('รีเฟรช: สำเนาพิมพ์ด้วย', again.printable.textContent, 'ข้อความที่แก้ก่อนรีเฟรช');

  // ---- ข้อความแสดงด้วย textContent / value เท่านั้น ----
  check('ไม่มี innerHTML ในส่วนแก้ข้อความ',
        /innerHTML/.test(source.slice(source.indexOf('var SUMMARY_EDIT_MAX'), source.indexOf('function loadSummaryEdits'))),
        false);

  if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
  console.log('summary edit tests passed');
})();
