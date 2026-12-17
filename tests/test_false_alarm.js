// เทสต์ปุ่ม "ระบบตรวจผิด" บนการ์ดสีแดง (อัปเดต 1.33) — สคริปต์ของหน้ารายงานนอกเบราว์เซอร์ ด้วย DOM จำลองเล็ก ๆ
//   กด/กดซ้ำ = ยกเลิก · ป้ายปุ่มสองภาษา · ส่ง false_alarms ไป /summary และ /sheet (ไม่ปนกับ passed)
//   แก้ข้อความแล้วกด = ถามก่อน (เหมือนผ่าน/ไม่ผ่าน) · รีเฟรชแล้วสถานะกลับมา · คำถามค่าปรับกลับมาบังคับ (data-blocks)
// รัน:  node tests/test_false_alarm.js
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

function redCard(idx) {
  const card = el({ classes: ['issue', 'RED'], attrs: { 'data-zone': 'RED', 'data-idx': String(idx) } });
  const btn = el({ classes: ['fa-btn'], attrs: { 'aria-pressed': 'false' } });
  btn.dataset = { th: 'ระบบตรวจผิด', en: 'False alarm' };
  btn.textContent = 'ระบบตรวจผิด';
  btn.closest = (sel) => (sel === '.issue' ? card : null);
  card.querySelector = (sel) => (sel === '.fa-btn' ? btn : null);
  card.btn = btn;
  return card;
}

function orangeCard(idx) {
  const card = el({ classes: ['issue', 'ORANGE'], attrs: { 'data-zone': 'ORANGE', 'data-idx': String(idx) } });
  const pass = el({ classes: ['pf', 'pass'] });
  const fail = el({ classes: ['pf', 'fail'] });
  [pass, fail].forEach((b) => { b.closest = (sel) => (sel === '.hc, .issue' ? card : null); });
  card.querySelectorAll = (sel) => (sel === '.pf' ? [pass, fail] : []);
  card.querySelector = (sel) => (sel === '.pf.pass' ? pass : sel === '.pf.fail' ? fail : null);
  card.pass = pass;
  return card;
}

function load(opts) {
  const cards = opts.cards;
  const staffCards = opts.staffCards || [];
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
      if (sel === '.issue[data-zone="RED"]') return by(['RED']);
      if (sel === '.issue.state-false[data-zone="RED"]') return by(['RED'], 'false');
      if (sel === '.issue.state-fail[data-zone]') return by(['RED', 'ORANGE', 'YELLOW'], 'fail');
      if (sel === '.issue.state-pass[data-zone="ORANGE"], .issue.state-pass[data-zone="YELLOW"]')
        return by(['ORANGE', 'YELLOW'], 'pass');
      if (sel === '.sf[data-staff]') return staffCards;
      if (sel === '.sf:not([hidden])[data-blocks="1"]')
        return staffCards.filter((c) => !c.hidden && c.getAttribute('data-blocks') === '1');
      return [];
    },
    addEventListener: () => {}, createElement: () => el(),
  };
  const store = new Map(Object.entries(opts.storage || {}));
  const calls = { confirm: [], fetch: [], answer: true };
  const sandbox = {
    document, console, clearTimeout: () => {}, setTimeout: (fn) => { calls.timer = fn; return 1; },
    addEventListener: () => {}, matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    location: { href: '' }, localStorage: { getItem: () => null, setItem: () => {} },
    sessionStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v),
                      removeItem: (k) => store.delete(k) },
    confirm: (msg) => { calls.confirm.push(msg); return calls.answer; },
    navigator: { clipboard: { writeText: () => Promise.resolve() } },
    fetch: (url, init) => {
      calls.fetch.push({ url, body: JSON.parse((init && init.body) || '{}') });
      return Promise.resolve({ status: 200, ok: true,
        json: () => Promise.resolve(url.indexOf('/sheet/') === 0 ? { ok: true, decision: 'x' }
                                                                  : { plain: opts.plain, verdict: 'ผ่าน', details: '',
                                                                      blocks: opts.blocks }) });
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: 'report.html' });
  sandbox.renderSummary();
  return { sandbox, ids, ta, store, calls };
}
const ev = { preventDefault() {} };
const tick = () => new Promise((r) => setImmediate(r));
const PLAIN = 'กรุณาแก้ไขทั้งหมด 1 จุด ดังต่อไปนี้\n\nส่วนนำ\n1. หน้า 1';

(async () => {
  // ---- กด = ระบบตรวจผิด · กดซ้ำ = ยกเลิก · ส่งไป /summary แยกจาก passed ----
  {
    const cards = [redCard(0), redCard(1), orangeCard(0)];
    const p = load({ cards, plain: PLAIN });
    p.sandbox.toggleFalseAlarm(cards[1].btn);
    check('กดแล้วการ์ดเป็นระบบตรวจผิด', cards[1].classList.contains('state-false'), true);
    check('ปุ่มบอกว่ากดอยู่', cards[1].btn.getAttribute('aria-pressed'), 'true');
    check('ป้ายปุ่มตอนกด', cards[1].btn.textContent, '↺ ยกเลิกระบบตรวจผิด');
    check('อีกใบไม่โดน', cards[0].classList.contains('state-false'), false);
    check('คีย์ที่ส่ง', JSON.stringify(p.sandbox.collectFalseAlarms()), '["RED:1"]');
    check('ไม่ปนกับ passed', JSON.stringify(p.sandbox.collectPassed()), '[]');
    check('ไม่ปนกับ failed', JSON.stringify(p.sandbox.collectFailed()), '[]');
    check('ไม่ถามเมื่อยังไม่แก้ข้อความ', p.calls.confirm.length, 0);
    p.calls.timer();
    await tick();
    const sent = p.calls.fetch.filter((c) => c.url.indexOf('/summary/') === 0).pop();
    check('/summary ได้ false_alarms', JSON.stringify(sent && sent.body.false_alarms), '["RED:1"]');
    p.sandbox.LANG = 'en';
    p.sandbox.renderFalseAlarm(cards[1]);
    check('ป้ายอังกฤษตอนกด', cards[1].btn.textContent, '↺ Undo false alarm');
    p.sandbox.LANG = 'th';
    p.sandbox.toggleFalseAlarm(cards[1].btn);
    check('กดซ้ำ = ยกเลิก', cards[1].classList.contains('state-false'), false);
    check('ป้ายกลับเป็นเดิม', cards[1].btn.textContent, 'ระบบตรวจผิด');
    check('aria กลับเป็น false', cards[1].btn.getAttribute('aria-pressed'), 'false');
    check('ยกเลิกแล้วไม่มีคีย์', JSON.stringify(p.sandbox.collectFalseAlarms()), '[]');
    p.sandbox.toggleFalseAlarm(cards[2].pass);          // ปุ่มนี้ไม่ได้อยู่ในการ์ดแดง = ไม่ทำอะไร
    check('การ์ดส้มไม่มีระบบตรวจผิด', cards[2].classList.contains('state-false'), false);
  }

  // ---- แก้ข้อความแล้วกด = ถามก่อน · ยกเลิก = ไม่เปลี่ยน · ตกลง = ทิ้งข้อความที่แก้แล้วกด ----
  {
    const cards = [redCard(0)];
    const p = load({ cards, plain: PLAIN });
    p.sandbox.toggleSummaryEdit(ev, p.ids['edit-btn']);
    p.ta.value = 'ข้อความที่เจ้าหน้าที่แก้เอง';
    p.sandbox.summaryTyped(p.ta);
    p.calls.answer = false;
    p.sandbox.toggleFalseAlarm(cards[0].btn);
    check('แก้แล้ว: ถามก่อน', p.calls.confirm.length, 1);
    check('ยกเลิก: การ์ดคงเดิม', cards[0].classList.contains('state-false'), false);
    check('ยกเลิก: ข้อความที่แก้ยังอยู่', p.ta.value, 'ข้อความที่เจ้าหน้าที่แก้เอง');
    p.calls.answer = true;
    p.sandbox.toggleFalseAlarm(cards[0].btn);
    check('ตกลง: การ์ดเปลี่ยน', cards[0].classList.contains('state-false'), true);
    check('ตกลง: ทิ้งข้อความที่แก้', p.sandbox.summaryEdited(), false);
  }

  // ---- ชีท: ส่ง false_alarms · คำถามค่าปรับที่เซิร์ฟเวอร์บอกว่าต้องกด = กันบันทึก ----
  {
    const cards = [redCard(0)];
    const fee = el({ classes: ['hc', 'sf'], attrs: { 'data-staff': 'PASS_FEE', 'data-blocks': '0' } });
    const other = el({ classes: ['hc', 'sf'], attrs: { 'data-staff': 'LATE_FEE', 'data-blocks': '0' } });
    const p = load({ cards, plain: PLAIN, staffCards: [fee, other], blocks: { PASS_FEE: true } });
    p.sandbox.toggleFalseAlarm(cards[0].btn);
    p.calls.timer();
    await tick(); await tick();
    check('ค่าปรับของเล่มผ่านกลับมาบังคับ', fee.getAttribute('data-blocks'), '1');
    check('หัวข้อที่ไม่ได้ส่งมาไม่เปลี่ยน', other.getAttribute('data-blocks'), '0');
    p.calls.fetch.length = 0;
    p.sandbox.saveToSheet(ev, el());
    await tick();
    check('ยังไม่ตอบค่าปรับ = ไม่บันทึก', p.calls.fetch.filter((c) => c.url.indexOf('/sheet/') === 0).length, 0);
    check('บอกให้ตอบก่อน', /ยังไม่ได้เลือกหัวข้อของเจ้าหน้าที่ 1 หัวข้อ/.test(p.ids['sheet-msg'].textContent), true);
    p.sandbox.applyStaffBlocks({ PASS_FEE: false });
    p.sandbox.saveToSheet(ev, el());
    await tick(); await tick(); await tick();
    const sent = p.calls.fetch.filter((c) => c.url.indexOf('/sheet/') === 0)[0];
    check('ชีทได้ false_alarms', JSON.stringify(sent && sent.body.false_alarms), '["RED:0"]');
    check('ชีท: failed ไม่มีคีย์แดง', JSON.stringify(sent && sent.body.failed), '[]');
    p.sandbox.applyStaffBlocks(null);
    p.sandbox.applyStaffBlocks('x');
    check('ค่าแปลกไม่ทำอะไร', fee.getAttribute('data-blocks'), '0');
  }

  // ---- รีเฟรชหน้า: ระบบตรวจผิดกลับมาพร้อมข้อความที่แก้ · ที่เก็บรุ่นก่อน (ไม่มีคีย์) = ไม่มีการ์ดที่กด ----
  {
    const cards = [redCard(0), redCard(1)];
    const p = load({ cards, plain: PLAIN });
    p.sandbox.toggleFalseAlarm(cards[0].btn);
    p.sandbox.toggleSummaryEdit(ev, p.ids['edit-btn']);
    p.ta.value = 'แก้หลังกดระบบตรวจผิด';
    p.sandbox.summaryTyped(p.ta);
    const saved = JSON.parse(p.store.get('ethesis-summary-edit:job-1'));
    check('เก็บไว้ในแท็บ', JSON.stringify(saved.false_alarms), '["RED:0"]');
    const fresh = [redCard(0), redCard(1)];
    const again = load({ cards: fresh, plain: PLAIN,
                         storage: { 'ethesis-summary-edit:job-1': JSON.stringify(saved) } });
    check('รีเฟรช: โหลดกลับ', again.sandbox.loadSummaryEdits(), true);
    check('รีเฟรช: การ์ดที่กดกลับมา', fresh[0].classList.contains('state-false'), true);
    check('รีเฟรช: ป้ายปุ่ม', fresh[0].btn.textContent, '↺ ยกเลิกระบบตรวจผิด');
    check('รีเฟรช: ใบอื่นไม่โดน', fresh[1].classList.contains('state-false'), false);
    const old = { v: 1, edits: { th: 'ข้อความเก่า', en: null }, failed: [], passed: [], staff: [], requirements: false };
    const older = [redCard(0)];
    const back = load({ cards: older, plain: PLAIN, storage: { 'ethesis-summary-edit:job-1': JSON.stringify(old) } });
    check('ที่เก็บรุ่นก่อน: โหลดได้', back.sandbox.loadSummaryEdits(), true);
    check('ที่เก็บรุ่นก่อน: ไม่มีการ์ดที่กด', older[0].classList.contains('state-false'), false);
  }

  if (failures) { console.error(`${failures} failure(s)`); process.exit(1); }
  console.log('false alarm tests passed');
})();
