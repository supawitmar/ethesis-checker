// เทสต์ชิปความพร้อมและการพับการ์ดของหน้าแบบฟอร์ม (templates/index.html อัปเดต 2.5) นอกเบราว์เซอร์
//
// ดึงฟังก์ชันจริงจากไฟล์หน้าเว็บมารัน (ไม่ใช่สำเนาในเทสต์) บน DOM จำลองขนาดเล็กที่จัดผังเหมือนหน้าจริง:
// การ์ด 4 ใบ (sec-files มีบล็อก sec-dates ซ้อนอยู่ข้างใน) ชิป 5 ชิป ช่องชื่อเดียวกับหน้าจริง
// (ตอนต้นเทสต์ตรวจว่าหน้าจริงยังมี id/ชื่อช่องชุดนี้อยู่ ผังจำลองจึงไม่หลุดจากหน้าจริงโดยไม่รู้ตัว)
//
// สิ่งที่ล็อกไว้:
//   ชิป — ไปที่ช่องแรกที่ยังขาดของขั้นนั้นและโฟกัส · ไม่มีช่องขาดไปที่ขั้นเหมือนเดิม · เป็นปุ่มจริงในหน้า
//   พับ — พับได้เมื่อช่องบังคับครบเท่านั้น · ไม่พับเอง · พับแล้วมีป้าย "กรอกครบแล้ว" และปุ่มเปิด
//   เปิดเอง — แก้ช่อง (updateProgress) · นำเข้า eThesis/MIS (clearImportedFields + applyParsed) ·
//            เปลี่ยนหลักสูตร (updateConditionalRequirements) · กดตรวจเล่ม (readyToCheck + ตัวดัก invalid) ·
//            ถอยกลับมาแก้ไข (resetCheckForm + applyRestore อัปเดต 1.13)
//   ช่องบังคับที่ยังไม่ผ่านต้องไม่ถูกซ่อนในการ์ดที่พับ — ตรวจหลังทุกขั้นตอน
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const script = html.split('<script>')[1].split('</script>')[0];

function take(kind, name) {
  const head = kind === 'function' ? 'function ' + name + '(' : kind + ' ' + name + ' = ';
  const at = script.indexOf(head);
  if (at < 0) throw new Error('หา ' + name + ' ในหน้าแบบฟอร์มไม่เจอ');
  if (kind !== 'function' && !/[{[]/.test(script[at + head.length])) {
    return script.slice(at, script.indexOf(';', at) + 1);
  }
  const open = kind === 'function' ? script.indexOf('{', at) : at + head.length;
  const pair = script[open] === '[' ? ['[', ']'] : ['{', '}'];
  let depth = 0;
  for (let i = open; i < script.length; i += 1) {
    if (script[i] === pair[0]) depth += 1;
    if (script[i] === pair[1]) {
      depth -= 1;
      if (depth === 0) return script.slice(at, i + 1) + (kind === 'function' ? '' : ';');
    }
  }
  throw new Error(name + ' ไม่จบ');
}

let failures = 0;
function check(label, actual, wanted) {
  if (String(actual) !== String(wanted)) {
    failures += 1;
    console.error(`FAIL ${label}\n  ได้   ${actual}\n  ต้องเป็น ${wanted}`);
  }
}

// ---- หน้าจริงยังเป็นผังนี้อยู่ ----
['sec-files', 'sec-dates', 'sec-type', 'sec-title', 'sec-student', 'book-pdf', 'turnitin-pdf', 'ethesis-pdf',
 'submitted-date', 'queue-date', 'checked-date', 'doc-type', 'book-format', 'program-language', 'chapters-mode',
 'title-en', 'title-th', 'student-id', 'student-name', 'student-name-th', 'exam-date', 'cover-year', 'progress',
 'progress-msg', 'restore-token', 'form-state'].forEach(function(id){
  check('หน้าจริงมี id ' + id, html.includes('id="' + id + '"'), true);
});
check('การ์ดวันดำเนินการซ้อนอยู่ในการ์ดไฟล์',
  html.indexOf('id="sec-files"') < html.indexOf('id="sec-dates"') && html.indexOf('id="sec-dates"') < html.indexOf('id="sec-type"'), true);
// ชิปเป็นปุ่มจริง (กดด้วยแป้นพิมพ์ได้) และยังเป็น li[data-sec] ที่ updateProgress/markMissing/stepSelector ใช้
const chips = html.match(/<li data-sec="[^"]+"><button type="button">[^<]+<\/button><\/li>/g) || [];
check('ชิป 5 ชิปเป็น <li data-sec><button type="button">', chips.length, 5);
check('ไม่มีชิปที่เป็น li เปล่า ๆ เหลือ', /<li data-sec="[^"]+">[^<]/.test(html), false);
check('ชิปมีกรอบโฟกัส', /\.progress li > button:focus-visible::after \{ box-shadow:var\(--ring\); \}/.test(html), true);
check('ปุ่มพับมีกรอบโฟกัส', /\.fold-btn:focus-visible \{ outline:none; box-shadow:var\(--ring\); \}/.test(html), true);
check('การ์ดที่พับซ่อนทุกอย่างยกเว้นหัวการ์ด', html.includes('.panel.folded > :not(.panel-head) { display:none !important; }'), true);

// ---- DOM จำลอง ----
class El {
  constructor(tag, attrs, kids) {
    attrs = attrs || {};
    this.tagName = tag.toUpperCase();
    this.attrs = {};
    this.dataset = {};
    this.style = {};
    this.children = [];
    this.parentElement = null;
    this.listeners = {};
    this._text = '';
    this._classes = new Set();
    this.value = '';
    this.required = false;
    this.hidden = false;
    this.disabled = false;
    this.type = tag === 'input' ? 'text' : (tag === 'button' ? 'submit' : undefined);
    this.customError = '';
    this.focusCount = 0;
    this.scrolled = 0;
    Object.keys(attrs).forEach((k) => {
      const v = attrs[k];
      if (k === 'class') v.split(/\s+/).filter(Boolean).forEach((c) => this._classes.add(c));
      else if (k === 'required') this.required = true;
      else if (k === 'hidden') this.hidden = true;
      else if (k === 'type') this.type = v;
      else if (k === 'value') this.value = v;
      else if (k === 'text') this._text = v;
      else if (k.startsWith('data-')) this.dataset[k.slice(5).replace(/-(\w)/g, (m, c) => c.toUpperCase())] = v;
      else this.attrs[k] = v;
    });
    const self = this;
    this.classList = {
      add(c) { self._classes.add(c); },
      remove(c) { self._classes.delete(c); },
      contains(c) { return self._classes.has(c); },
      toggle(c, force) {
        const on = force === undefined ? !self._classes.has(c) : !!force;
        if (on) self._classes.add(c); else self._classes.delete(c);
        return on;
      },
    };
    (kids || []).forEach((k) => this.appendChild(k));
  }
  get id() { return this.attrs.id || ''; }
  get name() { return this.attrs.name || ''; }
  get className() { return Array.from(this._classes).join(' '); }
  set className(v) { this._classes = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this._text = String(v); this.children = []; }
  get options() { return this.children.filter((c) => c.tagName === 'OPTION'); }
  set selectedIndex(i) { this.value = this.options[i] ? this.options[i].value : ''; }
  get willValidate() {
    return ['INPUT', 'SELECT', 'TEXTAREA'].includes(this.tagName) && this.type !== 'hidden' && !this.disabled;
  }
  get validity() { return {valid: !(this.required && !this.value) && !this.customError}; }
  setCustomValidity(msg) { this.customError = msg; }
  setAttribute(k, v) { if (k === 'class') this.className = v; else this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  appendChild(c) { c.parentElement = this; this.children.push(c); return c; }
  contains(o) { for (let e = o; e; e = e.parentElement) if (e === this) return true; return false; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  dispatchEvent(ev) {
    for (let e = this; e; e = e.parentElement) {
      (e.listeners[ev.type] || []).forEach((fn) => fn.call(e, Object.assign(ev, {target: this})));
      if (!ev.bubbles) break;
    }
    return true;
  }
  click() { this.dispatchEvent({type: 'click', bubbles: true}); }
  focus() { this.focusCount += 1; doc.activeElement = this; }
  scrollIntoView() { this.scrolled += 1; doc.lastScrolled = this; }
  all() { const out = []; this.children.forEach((c) => { out.push(c); out.push(...c.all()); }); return out; }
  get elements() { return this.all().filter((e) => ['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON'].includes(e.tagName)); }
  matchesOne(compound) {
    const m = compound.match(/^([a-z0-9]*)((?:[#.][\w-]+|\[[^\]]+\])*)$/i);
    if (!m) throw new Error('ตัวเลือกที่ DOM จำลองไม่รู้จัก: ' + compound);
    if (m[1] && this.tagName !== m[1].toUpperCase()) return false;
    const parts = m[2].match(/[#.][\w-]+|\[[^\]]+\]/g) || [];
    return parts.every((p) => {
      if (p[0] === '#') return this.id === p.slice(1);
      if (p[0] === '.') return this._classes.has(p.slice(1));
      const a = p.slice(1, -1).match(/^([\w-]+)(?:="([^"]*)")?$/);
      const key = a[1], want = a[2];
      let have;
      if (key === 'required') have = this.required ? '' : undefined;
      else if (key === 'name') have = this.name || undefined;
      else if (key === 'id') have = this.id || undefined;
      else if (key.startsWith('data-')) have = this.dataset[key.slice(5).replace(/-(\w)/g, (x, c) => c.toUpperCase())];
      else have = this.attrs[key];
      return want === undefined ? have !== undefined : have === want;
    });
  }
  matches(sel) {
    return sel.split(',').some((one) => {
      const chain = one.trim().split(/\s+/);
      if (!this.matchesOne(chain[chain.length - 1])) return false;
      let e = this.parentElement;
      for (let i = chain.length - 2; i >= 0; i -= 1) {
        while (e && !e.matchesOne(chain[i])) e = e.parentElement;
        if (!e) return false;
        e = e.parentElement;
      }
      return true;
    });
  }
  querySelectorAll(sel) { return this.all().filter((e) => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { for (let e = this; e; e = e.parentElement) if (e.matches(sel)) return e; return null; }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids);
function select(attrs, values) {
  return h('select', attrs, h('option', {value: '', text: 'เลือก'}), ...values.map((v) => h('option', {value: v, text: v})));
}

let doc;
function buildPage() {
  const head = (n, title) => h('div', {class: 'panel-head'}, h('span', {class: 'step', text: n}), h('div', {}, h('h2', {text: title})));
  const page = h('main', {},
    h('form', {id: 'f'},
      h('div', {class: 'main'},
        h('section', {class: 'panel', id: 'sec-files'}, head('1', 'ไฟล์'),
          h('label', {class: 'drop', id: 'drop-ethesis'}, h('input', {type: 'file', id: 'ethesis-pdf'})),
          h('label', {class: 'drop', id: 'drop-book'}, h('input', {type: 'file', id: 'book-pdf', name: 'pdf', required: ''})),
          h('label', {class: 'drop', id: 'drop-turnitin'}, h('input', {type: 'file', id: 'turnitin-pdf', name: 'turnitin', required: ''})),
          h('div', {class: 'degree-block', id: 'sec-dates'},
            h('input', {id: 'submitted-date', class: 'date-text', required: ''}),
            h('input', {type: 'hidden', name: 'submitted_date', id: 'submitted-date-iso'}),
            h('input', {id: 'queue-date', class: 'date-text', required: ''}),
            h('input', {type: 'hidden', name: 'queue_date', id: 'queue-date-iso'}),
            h('input', {id: 'checked-date', class: 'date-text', required: ''}),
            h('input', {type: 'hidden', name: 'checked_date', id: 'checked-date-iso'}))),
        h('section', {class: 'panel', id: 'sec-type'}, head('2', 'ประเภทและรูปแบบเล่ม'),
          select({name: 'doc_type', id: 'doc-type', required: ''}, ['THESIS', 'THEMATIC PAPER']),
          h('p', {id: 'doc-type-note', hidden: ''}),
          select({name: 'format', id: 'book-format', required: ''}, ['1', '2']),
          select({name: 'program_language', id: 'program-language', required: ''}, ['international', 'thai', 'thai_english']),
          select({name: 'chapters_mode', id: 'chapters-mode', required: ''}, ['strict', 'free'])),
        h('section', {class: 'panel', id: 'sec-title'}, head('3', 'ชื่อเรื่อง (ตาม บฑ.1)'),
          h('textarea', {name: 'title_en', id: 'title-en', required: ''}),
          h('textarea', {name: 'title_th', id: 'title-th'})),
        h('section', {class: 'panel', id: 'sec-student'}, head('4', 'นักศึกษาและปริญญา'),
          h('input', {name: 'student_id', id: 'student-id', required: ''}),
          h('input', {name: 'student_name', id: 'student-name', required: ''}),
          h('input', {name: 'student_name_th', id: 'student-name-th'}),
          ...['cover', 'sig', 'abbr'].flatMap((p) => ['en', 'th'].map((l) => h('input', {name: `degree_${p}_${l}`, id: `degree-${p}-${l}`}))),
          h('small', {id: 'degree-abbr-en-hint', hidden: ''}), h('small', {id: 'degree-abbr-th-hint', hidden: ''}),
          h('input', {name: 'exam_date', id: 'exam-date', required: ''}),
          h('input', {name: 'year', id: 'cover-year', required: ''}),
          h('input', {type: 'hidden', name: 'faculty', id: 'faculty-field'}),
          h('input', {type: 'hidden', name: 'program', id: 'program-field'}),
          h('input', {type: 'hidden', name: 'committees_json', id: 'committees-json'}),
          h('input', {type: 'hidden', name: 'ethesis_doc_type', id: 'ethesis-doc-type'}),
          h('input', {type: 'hidden', name: 'restore_token', id: 'restore-token'}),
          h('input', {type: 'hidden', name: 'form_state', id: 'form-state'}),
          h('div', {id: 'committee-box', class: 'committee-box'})),
        h('div', {class: 'panel final-notes'}),
        h('div', {id: 'overlay'})),
      h('div', {class: 'actionbar'},
        h('p', {class: 'bar-msg', id: 'progress-msg', hidden: ''}),
        h('span', {id: 'progress-count'}),
        h('ol', {class: 'progress', id: 'progress'},
          ...[['sec-files', 'รูปเล่มอิเล็กทรอนิกส์'], ['sec-type', 'โหมดการตรวจ'], ['sec-title', 'ชื่อเรื่อง'],
              ['sec-student', 'นักศึกษาและปริญญา'], ['sec-dates', 'วันดำเนินการ']]
            .map(([sec, name]) => h('li', {'data-sec': sec}, h('button', {type: 'button', text: name})))))));
  doc = {
    body: page, activeElement: null, lastScrolled: null,
    getElementById: (id) => page.all().find((e) => e.id === id) || null,
    querySelectorAll: (sel) => page.querySelectorAll(sel),
    querySelector: (sel) => page.querySelector(sel),
    createElement: (tag) => new El(tag),
  };
  return doc;
}

const NAMES = ['stepSelector', 'stepFields', 'updateProgress', 'missingFields', 'markMissing', 'readyToCheck',
  'foldCards', 'foldComplete', 'setFolded', 'syncFolds', 'unfoldAll', 'openFoldFor', 'toggleFold', 'setupFolds',
  'firstMissingInStep', 'goToStep', 'hasDegreeName', 'updateConditionalRequirements', 'clearField',
  'clearImportedFields', 'updateAbbrHints', 'updateDocTypeNote', 'applyParsed', 'setKeptFile', 'applyRestore',
  'resetCheckForm'];
const SOURCE = [
  take('const', 'KEPT_FILES'), take('const', 'FILE_REQUIRED'), take('const', 'IMPORT_LABELS'),
  take('const', 'HIDDEN_IMPORT_FIELDS'), take('const', 'RESTORE_DATE_IDS'),
  'let abbrNotFound = {en: false, th: false}; let examDateVariants = null; let RESTORE = null; let RESTORE_MISSING = false;',
  'const IMPORT_STATUS_DEFAULT = "";',
].concat(NAMES.map((n) => take('function', n))).join('\n');
// ตัวผูกชิปกับ goToStep ของหน้าจริง (คลิก/Enter/Space ที่ปุ่มในชิปไหลขึ้นมาที่ li)
const CHIP_WIRING = "document.querySelectorAll('#progress li').forEach(function(li){\n" +
  "  li.addEventListener('click', function(){ goToStep(li); });\n});";
check('หน้าจริงผูกชิปกับ goToStep', script.replace(/\r\n/g, '\n').includes(CHIP_WIRING), true);

// ช่องจำลองของหน้า — ตัวช่วยที่ไม่เกี่ยวกับการพับเป็นตัวว่าง (วันที่ สถานะนำเข้า รายชื่อกรรมการ)
function boot() {
  const d = buildPage();
  const sandbox = {
    document: d, console,
    Event: function Event(type, opts) { this.type = type; this.bubbles = !!(opts && opts.bubbles); },
    setStatus() {}, renderCommitteeSummary() {}, syncAllDateFields() {},
    setDateFromIso(id, iso) { const f = d.getElementById(id); f.value = iso ? 'x' : ''; },
  };
  d.getElementById('f').reset = function () {
    this.all().forEach((e) => { if (e.type !== 'hidden') e.value = ''; });
  };
  vm.createContext(sandbox);
  // ลำดับเดียวกับหน้าจริง: ตั้งช่องบังคับตามหลักสูตรตั้งแต่ต้นสคริปต์ แล้วค่อยสร้างปุ่มพับและผูกชิป
  vm.runInContext(SOURCE + '\nupdateConditionalRequirements();\nsetupFolds();\n' + CHIP_WIRING, sandbox, {filename: 'index.html'});
  const run = (code) => vm.runInContext(code, sandbox);
  return {d, run, el: (id) => d.getElementById(id)};
}
function fillAll(p) {
  p.d.body.all().forEach((e) => e.setCustomValidity(''));
  p.el('book-pdf').value = 'C:\\fakepath\\made-up.pdf';
  p.el('turnitin-pdf').value = 'C:\\fakepath\\made-up-turnitin.pdf';
  ['submitted-date', 'queue-date', 'checked-date'].forEach((id) => { p.el(id).value = '01/12/2569'; });
  p.el('doc-type').value = 'THESIS'; p.el('book-format').value = '1';
  p.el('program-language').value = 'international'; p.el('chapters-mode').value = 'strict';
  p.el('title-en').value = 'A MADE-UP TITLE';
  p.el('student-id').value = '6000000'; p.el('student-name').value = 'MADEUP PERSON';
  p.el('degree-cover-en').value = 'MASTER OF SCIENCE (MADE-UP)';
  p.el('degree-sig-en').value = 'Master of Science (Made-up)';
  p.el('degree-abbr-en').value = 'M.Sc. (MADE-UP)';
  p.el('exam-date').value = '1 December 2026'; p.el('cover-year').value = '2026';
  p.run('updateConditionalRequirements(); updateProgress();');
}
const folded = (p, id) => p.el(id).classList.contains('folded');
const btnOf = (p, id) => p.el(id).querySelector('.fold-btn');
const doneOf = (p, id) => p.el(id).querySelector('.fold-done');
// ช่องบังคับที่ยังไม่ผ่านต้องไม่อยู่ในการ์ดที่พับ — เรียกหลังทุกขั้นตอน
function noHiddenInvalid(p, label) {
  const bad = p.d.querySelectorAll('section.panel.folded').flatMap((card) =>
    card.querySelectorAll('input[required], select[required], textarea[required]')
      .filter((f) => f.dataset.kept !== '1' && !f.validity.valid).map((f) => f.id));
  check('ไม่มีช่องที่ยังไม่ผ่านซ่อนในการ์ดที่พับ: ' + label, bad.join(','), '');
}
const CARDS = ['sec-files', 'sec-type', 'sec-title', 'sec-student'];

// ---- ปุ่มพับ ----
{
  const p = boot();
  CARDS.forEach((id) => {
    check('การ์ด ' + id + ' มีปุ่มพับและป้าย', !!btnOf(p, id) && !!doneOf(p, id), true);
    check('ฟอร์มว่าง: ปุ่มพับ ' + id + ' ซ่อน', btnOf(p, id).hidden, true);
    check('ปุ่มพับเป็น type=button (ไม่ส่งฟอร์ม)', btnOf(p, id).type, 'button');
  });
  check('ไม่มีปุ่มพับในกล่องหมายเหตุท้ายฟอร์ม', p.d.querySelector('.final-notes').querySelectorAll('.fold-btn').length, 0);
  check('บล็อกวันดำเนินการไม่มีปุ่มพับของตัวเอง', p.el('sec-dates').querySelectorAll('.fold-btn').length, 0);
  // กรอกยังไม่ครบ = พับไม่ได้แม้เรียกตรง ๆ
  p.run("toggleFold(document.getElementById('sec-title'))");
  check('ช่องบังคับยังว่าง พับไม่ได้', folded(p, 'sec-title'), false);
  // กรอกชื่อเรื่องครบ → ปุ่มขึ้น แต่ไม่พับเอง
  p.el('title-en').value = 'A MADE-UP TITLE'; p.run('updateProgress()');
  check('ครบแล้วปุ่มพับขึ้น', btnOf(p, 'sec-title').hidden, false);
  check('ครบแล้วไม่พับเอง', folded(p, 'sec-title'), false);
  check('ปุ่มบอกว่ากางอยู่', btnOf(p, 'sec-title').getAttribute('aria-expanded'), 'true');
  check('ปุ่มมีชื่อบอกการ์ด', btnOf(p, 'sec-title').getAttribute('aria-label'), 'พับเก็บ ขั้น ชื่อเรื่อง (ตาม บฑ.1)');
  btnOf(p, 'sec-title').click();
  check('กดปุ่มแล้วพับ', folded(p, 'sec-title'), true);
  check('พับแล้วป้าย "กรอกครบแล้ว" ขึ้น', doneOf(p, 'sec-title').hidden + '|' + doneOf(p, 'sec-title').textContent, 'false|✓ กรอกครบแล้ว');
  check('พับแล้วปุ่มเปลี่ยนเป็น "แสดง"', btnOf(p, 'sec-title').textContent + '|' + btnOf(p, 'sec-title').getAttribute('aria-expanded'), 'แสดง|false');
  check('ปุ่มเปิดยังกดได้ (ไม่ซ่อน)', btnOf(p, 'sec-title').hidden, false);
  btnOf(p, 'sec-title').click();
  check('กดอีกครั้งเปิด', folded(p, 'sec-title') + '|' + doneOf(p, 'sec-title').hidden, 'false|true');
  btnOf(p, 'sec-title').click();
  p.el('sec-title').querySelector('h2').click();
  check('กดที่หัวการ์ดที่พับไว้ก็เปิด', folded(p, 'sec-title'), false);
  p.el('sec-title').querySelector('h2').click();
  check('กดหัวการ์ดที่กางอยู่ไม่พับ (พับจากปุ่มเท่านั้น)', folded(p, 'sec-title'), false);
  // การ์ดขั้นที่ 1 รวมวันดำเนินการที่ซ้อนอยู่ — ไฟล์ครบแต่วันยังไม่ครบ = พับไม่ได้
  p.el('book-pdf').value = 'x.pdf'; p.el('turnitin-pdf').value = 'y.pdf'; p.run('updateProgress()');
  check('ไฟล์ครบแต่วันไม่ครบ การ์ดขั้นที่ 1 ยังพับไม่ได้', btnOf(p, 'sec-files').hidden, true);
  ['submitted-date', 'queue-date', 'checked-date'].forEach((id) => { p.el(id).value = '01/12/2569'; });
  p.run('updateProgress()');
  check('ไฟล์และวันครบ การ์ดขั้นที่ 1 พับได้', btnOf(p, 'sec-files').hidden, false);
  // วันที่พิมพ์ผิด (setCustomValidity) = ยังไม่ผ่าน
  p.el('queue-date').setCustomValidity('กรอกวันที่เป็น วว/ดด/ปปปป'); p.run('updateProgress()');
  check('วันที่ผิดรูป การ์ดขั้นที่ 1 พับไม่ได้', btnOf(p, 'sec-files').hidden, true);
}

// ---- ชิป: ไปที่ช่องแรกที่ยังขาดของขั้นนั้น ----
{
  const p = boot();
  const li = (sec) => p.d.querySelector(`#progress li[data-sec="${sec}"]`);
  li('sec-student').querySelector('button').click();
  check('ชิปนักศึกษา ฟอร์มว่าง → โฟกัสรหัสนักศึกษา', p.d.activeElement && p.d.activeElement.id, 'student-id');
  check('ชิปนักศึกษา เลื่อนไปที่ช่องนั้น', p.d.lastScrolled && p.d.lastScrolled.id, 'student-id');
  p.el('student-id').value = '6000000';
  li('sec-student').querySelector('button').click();
  check('กรอกรหัสแล้ว ชิปพาไปช่องถัดไปที่ขาด', p.d.activeElement.id, 'student-name');
  p.el('student-name').value = 'MADEUP PERSON';
  li('sec-student').querySelector('button').click();
  check('ข้ามช่องที่ไม่บังคับ ไปช่องบังคับถัดไป', p.d.activeElement.id, 'degree-cover-en');
  li('sec-files').querySelector('button').click();
  check('ชิปไฟล์เล่ม → โฟกัสช่องไฟล์เล่ม', p.d.activeElement.id, 'book-pdf');
  check('ชิปไฟล์เล่ม เลื่อนไปที่กล่องลากวาง', p.d.lastScrolled.id, 'drop-book');
  p.el('book-pdf').value = 'x.pdf';
  li('sec-files').querySelector('button').click();
  check('แนบเล่มแล้ว ชิปไฟล์ไปที่ Turnitin', p.d.activeElement.id, 'turnitin-pdf');
  li('sec-dates').querySelector('button').click();
  check('ชิปวันดำเนินการ → ช่องวันแรกที่ขาด (ไม่ปนกับไฟล์)', p.d.activeElement.id, 'submitted-date');
  p.el('submitted-date').value = '01/12/2569';
  p.el('queue-date').setCustomValidity('ผิดรูป'); p.el('queue-date').value = '1/1';
  li('sec-dates').querySelector('button').click();
  check('วันที่ผิดรูปนับเป็นช่องที่ขาด', p.d.activeElement.id, 'queue-date');
  li('sec-type').querySelector('button').click();
  check('ชิปโหมดการตรวจ → select แรกที่ยังไม่เลือก', p.d.activeElement.id, 'doc-type');
  // ครบแล้ว = เลื่อนไปที่ขั้นเหมือนเดิม ไม่โฟกัสช่องใด
  p.el('title-en').value = 'A MADE-UP TITLE'; p.run('updateProgress()');
  const before = p.d.activeElement;
  li('sec-title').querySelector('button').click();
  check('ขั้นที่ครบแล้ว เลื่อนไปที่การ์ด', p.d.lastScrolled.id, 'sec-title');
  check('ขั้นที่ครบแล้ว ไม่ย้ายโฟกัส', p.d.activeElement === before, true);
  // การ์ดที่พับไว้คงพับ เลื่อนไปที่หัวการ์ด
  btnOf(p, 'sec-title').click();
  li('sec-title').querySelector('button').click();
  check('ชิปของการ์ดที่พับ: คงพับ', folded(p, 'sec-title'), true);
  check('ชิปของการ์ดที่พับ: เลื่อนไปที่การ์ด', p.d.lastScrolled.id, 'sec-title');
  // บล็อกวันดำเนินการในการ์ดขั้นที่ 1 ที่พับอยู่ → เลื่อนไปที่หัวการ์ดขั้นที่ 1 (บล็อกถูกซ่อน)
  fillAll(p);
  btnOf(p, 'sec-files').click();
  li('sec-dates').querySelector('button').click();
  check('ชิปวันดำเนินการเมื่อการ์ดขั้นที่ 1 พับ → ไปที่การ์ดขั้นที่ 1', p.d.lastScrolled.id + '|' + folded(p, 'sec-files'), 'sec-files|true');
  // ไฟล์เดิมจากการถอยกลับมาแก้ไขนับว่าครบ
  p.run("setKeptFile('book-pdf', {name: 'made-up.pdf'})"); p.el('book-pdf').value = '';
  check('ไฟล์เดิม (ถอยกลับมาแก้ไข) ไม่ใช่ช่องที่ขาด', p.run("firstMissingInStep(document.getElementById('sec-files'))"), null);
}

// ---- เปิดเอง: แก้ช่อง ----
{
  const p = boot(); fillAll(p);
  CARDS.forEach((id) => btnOf(p, id).click());
  check('ครบทุกใบ พับได้ทุกใบ', CARDS.map((id) => folded(p, id)).join(), 'true,true,true,true');
  noHiddenInvalid(p, 'พับครบทุกใบ');
  p.el('exam-date').value = ''; p.run('updateProgress()');   // เช่น ล้างค่าจากที่อื่น แล้วเหตุการณ์ input/change มาถึง
  check('ช่องว่างลง การ์ดนักศึกษาเปิดเอง', folded(p, 'sec-student'), false);
  check('การ์ดอื่นยังพับ', ['sec-files', 'sec-type', 'sec-title'].map((id) => folded(p, id)).join(), 'true,true,true');
  check('การ์ดที่ไม่ครบ ปุ่มพับหาย', btnOf(p, 'sec-student').hidden, true);
  noHiddenInvalid(p, 'แก้ช่อง');
  p.el('exam-date').value = '1 December 2026'; p.run('updateProgress()');
  check('กลับมาครบ ไม่พับเอง', folded(p, 'sec-student'), false);
  p.el('checked-date').setCustomValidity('ผิดรูป'); p.run('updateProgress()');
  check('วันที่ในบล็อกซ้อนผิดรูป การ์ดขั้นที่ 1 เปิดเอง', folded(p, 'sec-files'), false);
  noHiddenInvalid(p, 'วันที่ผิดรูป');
}

// ---- เปิดเอง: เปลี่ยนหลักสูตร (updateConditionalRequirements) ----
{
  const p = boot(); fillAll(p);
  CARDS.forEach((id) => btnOf(p, id).click());
  p.el('program-language').value = 'thai';
  p.run('updateConditionalRequirements()');     // ไม่ผ่าน updateProgress — ฟังก์ชันนี้ต้องเปิดการ์ดเอง
  check('หลักสูตรไทย: ชื่อเรื่องไทยกลายเป็นช่องบังคับ', p.el('title-th').required, true);
  check('การ์ดชื่อเรื่องเปิดเอง', folded(p, 'sec-title'), false);
  check('การ์ดนักศึกษาเปิดเอง (ชื่อไทย/ปริญญาไทยบังคับ)', folded(p, 'sec-student'), false);
  check('การ์ดที่ยังครบคงพับ', folded(p, 'sec-files') + '|' + folded(p, 'sec-type'), 'true|true');
  noHiddenInvalid(p, 'เปลี่ยนหลักสูตร');
}

// ---- เปิดเอง: นำเข้า eThesis/MIS ----
{
  const p = boot(); fillAll(p);
  CARDS.forEach((id) => btnOf(p, id).click());
  // MIS ไม่ให้ประเภท/รูปแบบเล่ม — applyParsed ล้างช่องที่นำเข้าก่อน แล้วเติมเท่าที่อ่านได้
  p.run(`applyParsed({student_id: '6000001', student_name: 'ANOTHER MADEUP', title_en: 'ANOTHER MADE-UP TITLE',
          degree_cover_en: 'MASTER OF SCIENCE (MADE-UP)', degree_sig_en: 'Master of Science (Made-up)',
          exam_date: '2 December 2026', year: '2026'})`);
  check('นำเข้าแล้วประเภทเล่มว่าง การ์ดโหมดเปิดเอง', folded(p, 'sec-type'), false);
  check('ตัวย่อปริญญาว่างหลังนำเข้า การ์ดนักศึกษาเปิดเอง', folded(p, 'sec-student'), false);
  check('การ์ดชื่อเรื่องที่มีช่องถูกล้างแล้วเติมใหม่ เปิดให้ตรวจทาน', folded(p, 'sec-title'), false);
  check('การ์ดไฟล์ (ไม่มีช่องที่นำเข้า) คงพับ', folded(p, 'sec-files'), true);
  noHiddenInvalid(p, 'นำเข้า');
  // นำเข้าซ้ำโดยตรงผ่าน clearImportedFields (เริ่มของทั้งสองทาง) ก็เปิด
  const q = boot(); fillAll(q);
  CARDS.forEach((id) => btnOf(q, id).click());
  q.run('clearImportedFields()');
  check('ล้างช่องที่นำเข้า การ์ดที่มีช่องบังคับว่างลงเปิดเอง',
    ['sec-type', 'sec-title', 'sec-student'].map((id) => folded(q, id)).join(), 'false,false,false');
  noHiddenInvalid(q, 'ล้างช่องที่นำเข้า');
}

// ---- เปิดเอง: กดตรวจเล่ม ----
{
  const p = boot(); fillAll(p);
  CARDS.forEach((id) => btnOf(p, id).click());
  check('ครบทุกช่อง กดตรวจเล่มผ่าน', p.run('readyToCheck()'), true);
  check('กดตรวจเล่มตอนครบ การ์ดคงพับ', CARDS.map((id) => folded(p, id)).join(), 'true,true,true,true');
  // ช่องถูกเปลี่ยนเป็นไม่ผ่านโดยไม่มีเหตุการณ์ใดเลย (กรณีเลวร้ายสุด) — กดตรวจเล่มต้องเปิดการ์ดก่อนเลื่อน/โฟกัส
  p.el('cover-year').value = '';
  check('ไม่ครบ กดตรวจเล่มไม่ผ่าน', p.run('readyToCheck()'), false);
  check('กดตรวจเล่ม การ์ดที่มีช่องขาดเปิดเอง', folded(p, 'sec-student'), false);
  check('กดตรวจเล่ม โฟกัสช่องที่ขาด', p.d.activeElement.id, 'cover-year');
  check('ข้อความ "ยังกรอกไม่ครบ" ขึ้น', p.el('progress-msg').hidden, false);
  noHiddenInvalid(p, 'กดตรวจเล่ม');
  // ตัวดัก invalid ของเบราว์เซอร์ (ช่องที่ซ่อนอยู่เบราว์เซอร์โฟกัสไม่ได้) — openFoldFor เปิดการ์ดของช่องนั้น
  const q = boot(); fillAll(q);
  btnOf(q, 'sec-title').click();
  q.el('title-en').value = '';
  q.run("openFoldFor(document.getElementById('title-en'))");
  check('ตัวดัก invalid เปิดการ์ดของช่อง', folded(q, 'sec-title'), false);
  check('ตัวดัก invalid ในหน้าจริงเรียก openFoldFor',
    /addEventListener\('invalid', function\(e\)\{\s*e\.preventDefault\(\);\s*openFoldFor\(e\.target\);/.test(script), true);
}

// ---- ถอยกลับมาแก้ไข (อัปเดต 1.13) ----
{
  const p = boot(); fillAll(p);
  CARDS.forEach((id) => btnOf(p, id).click());
  // pageshow → resetCheckForm: การ์ดเปิดทุกใบ แล้วเติมฉบับร่าง (ไฟล์เดิมเก็บที่เซิร์ฟเวอร์)
  p.run(`RESTORE = {token: 'made-up-token', files: {book: {name: 'made-up.pdf', size: 1}, turnitin: {name: 't.pdf', size: 1}},
          state: {}, form: {doc_type: 'THESIS', format: '1', program_language: 'international', chapters_mode: 'strict',
          title_en: 'A MADE-UP TITLE', student_id: '6000000', student_name: 'MADEUP PERSON',
          degree_cover_en: 'MASTER OF SCIENCE (MADE-UP)', degree_sig_en: 'Master of Science (Made-up)',
          degree_abbr_en: 'M.Sc. (MADE-UP)', exam_date: '1 December 2026', year: '',
          submitted_date: '2026-12-01', queue_date: '2026-12-01', checked_date: '2026-12-01'}};
          resetCheckForm(); updateProgress();`);
  check('ถอยกลับมาแก้ไข: การ์ดเปิดทุกใบ', CARDS.map((id) => folded(p, id)).join(), 'false,false,false,false');
  check('ไฟล์เดิมนับว่าครบ การ์ดขั้นที่ 1 พับได้', btnOf(p, 'sec-files').hidden, false);
  check('ปีบนหน้าปกว่างในฉบับร่าง การ์ดนักศึกษาพับไม่ได้', btnOf(p, 'sec-student').hidden, true);
  btnOf(p, 'sec-files').click();
  check('พับการ์ดที่ใช้ไฟล์เดิมได้', folded(p, 'sec-files'), true);
  noHiddenInvalid(p, 'ถอยกลับมาแก้ไข');
  // resetCheckForm เปิดทุกใบเองตั้งแต่บรรทัดแรก (ไม่พึ่งว่าการล้างฟอร์มจะทำให้ทุกใบไม่ครบ)
  check('resetCheckForm เรียก unfoldAll ก่อนอย่างอื่น', /function resetCheckForm\(\) \{\s*unfoldAll\(\);/.test(script), true);
  const q = boot(); fillAll(q);
  CARDS.forEach((id) => btnOf(q, id).click());
  q.run('unfoldAll()');
  check('unfoldAll เปิดทุกใบแม้ช่องยังครบ', CARDS.map((id) => folded(q, id)).join(), 'false,false,false,false');
  check('unfoldAll แล้วปุ่มกลับเป็น "พับเก็บ"', btnOf(q, 'sec-type').textContent + '|' + doneOf(q, 'sec-type').hidden, 'พับเก็บ|true');
  // ล้างไฟล์เดิม (เลือกไฟล์ใหม่แล้วยกเลิก) → ช่องไฟล์กลับเป็นบังคับและว่าง → เปิดเอง
  p.run("setKeptFile('book-pdf', null); updateProgress();");
  check('ไฟล์เดิมถูกล้าง การ์ดขั้นที่ 1 เปิดเอง', folded(p, 'sec-files'), false);
  noHiddenInvalid(p, 'ล้างไฟล์เดิม');
}

if (failures) {
  console.error(`\nindex.html fold/chip tests: ${failures} ข้อไม่ผ่าน`);
  process.exit(1);
}
console.log('index.html fold/chip tests passed');
