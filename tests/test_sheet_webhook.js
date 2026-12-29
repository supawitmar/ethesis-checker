// เทสต์สคริปต์ที่ติดอยู่กับชีทบันทึกการตรวจ (tools/sheet_webhook.gs) นอก Google
//
// สคริปต์นี้เป็นชิ้นที่พังแล้วเงียบที่สุด: มันรันอยู่ในชีท ไม่มี log ให้ดูในระบบตรวจ และ
// เจ้าหน้าที่ต้องเอาไปวางเองทุกครั้งที่แก้ ถ้าไม่มีเทสต์ ความผิดพลาดจะไปโผล่เอาที่ข้อมูลจริง
//
// ของจริงที่เจอ (ก.ย. 2569): แท็บเดือนล่าสุดใช้หัวตาราง "ToC" แต่สคริปต์รู้จักแค่ "LoC"
// ช่องสารบัญจึงถูกข้ามไปเงียบ ๆ ทั้งที่หน้าจอขึ้นว่าบันทึกแล้ว
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const source = fs.readFileSync(
  path.join(__dirname, '..', 'tools', 'sheet_webhook.gs'), 'utf8');

let failures = 0;
function check(label, actual, wanted) {
  if (String(actual) !== String(wanted)) {
    failures += 1;
    console.error(`FAIL ${label}\n  ได้   ${actual}\n  ต้องเป็น ${wanted}`);
  }
}

// ---- ชีทจำลอง: ตาราง 2 มิติ ที่จำได้ว่าถูกเขียนช่องไหนไปบ้าง ----
function fakeSheet(headers, rows) {
  const grid = [['สถิติ'], [], headers.slice()];      // หัวตารางอยู่แถวที่ 3
  rows.forEach((r) => grid.push(r.slice()));
  const width = Math.max(...grid.map((r) => r.length));
  grid.forEach((r) => { while (r.length < width) r.push(''); });
  const wrote = {};
  const clipped = {};
  const heights = [];
  const formats = {};
  return {
    grid, wrote, clipped, heights, formats,
    getName: () => 'กย69',
    // ของจริงมีสองเมธอด — setRowHeight ไม่ได้ปิด "ปรับสูงอัตโนมัติตามเนื้อหา"
    // ตัวจำลองจึงแยกจดว่าเรียกตัวไหน เพื่อตรึงว่าโค้ดใช้ตัวที่บังคับได้จริง
    setRowHeight: (row, px) => { heights.push(['auto', row, px]); },
    setRowHeightsForced: (row, n, px) => { heights.push(['forced', row, n, px]); },
    getLastRow: () => grid.length,
    getLastColumn: () => width,
    getRange(row, col, nRows, nCols) {
      return {
        getValues: () => grid.slice(row - 1, row - 1 + (nRows || 1))
          .map((r) => r.slice(col - 1, col - 1 + (nCols || 1))),
        getValue: () => grid[row - 1][col - 1],
        setValue: (v) => {
          grid[row - 1][col - 1] = v;
          wrote[headers[col - 1] || ('คอลัมน์ ' + col)] = v;
        },
        setWrapStrategy: (how) => {
          clipped[headers[col - 1] || ('คอลัมน์ ' + col)] = how;
        },
        setNumberFormat: (fmt) => {
          if (sheetNoFormat) throw new Error('setNumberFormat ใช้ไม่ได้');
          formats[headers[col - 1] || ('คอลัมน์ ' + col)] = fmt;
        },
      };
    },
  };
}

let sheetNoFormat = false;
let tzSeen = [];
let parseTz = [];
let noParseDate = false;
function run(sheet, body, token, storedToken, asGet) {
  tzSeen = [];
  parseTz = [];
  const sandbox = {
    console,
    // โทเค็นที่เก็บใน Script properties ของโปรเจกต์ (undefined = ยังไม่เคยตั้ง)
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (name) => (name === 'TOKEN' && storedToken !== undefined
          ? storedToken : null),
      }),
    },
    ContentService: {
      MimeType: { JSON: 'json' },
      createTextOutput: (text) => ({ text, setMimeType: () => ({ text }) }),
    },
    LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
    // เขตเวลาของสเปรดชีตกับของโปรเจกต์สคริปต์ตั้งแยกกัน และมักไม่ตรงกัน
    // (โปรเจกต์ใหม่ของ Apps Script ตั้งต้นเป็นเขตเวลาอเมริกา)
    SpreadsheetApp: {
      getActiveSpreadsheet: () => ({
        getSheets: () => [sheet],
        getSpreadsheetTimeZone: () => 'Asia/Bangkok',
      }),
      flush() {},
      WrapStrategy: { CLIP: 'CLIP', WRAP: 'WRAP', OVERFLOW: 'OVERFLOW' },
    },
    Session: { getScriptTimeZone: () => 'America/New_York' },
    Utilities: {
      formatDate: (d, tz) => {
        tzSeen.push(tz);
        return [d.getFullYear(),
                ('0' + (d.getMonth() + 1)).slice(-2),
                ('0' + d.getDate()).slice(-2)].join('-');
      },
      // ของจริงแปลงข้อความเป็นเวลาจริงตามเขตเวลาที่ระบุ ตัวจำลองแค่จำว่าใช้เขตเวลาไหน
      parseDate: (text, tz) => {
        parseTz.push(tz);
        if (noParseDate) throw new Error('parseDate ใช้ไม่ได้');
        const m = String(text).match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}):/);
        return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]));
      },
    },
  };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: 'sheet_webhook.gs' });
  sandbox.TOKEN = token === undefined ? 'test-token' : token;
  const answer = vm.runInContext(asGet ? 'doGet()' : 'doPost(__e__)',
    Object.assign(sandbox, { __e__: { postData: { contents: JSON.stringify(body) } } }));
  return JSON.parse(answer.text);
}

function runGet(sheet, token, storedToken) {
  const answer = run(sheet, { token: '__ไม่ใช้__' }, token, storedToken, true);
  return answer;
}

const HEADERS_NEW = ['ลำดับ', 'ชื่อ-สกุล', 'รหัส', 'Queue', 'วันที่ตรวจ', 'รูปแบบไฟล์เล่ม',
                     'Template', 'ผลการพิจารณา', 'จำนวนวันที่ใช้ตรวจ', '', '', 'Pass or not',
                     'Cover', 'Abstract', 'ToC', 'Main Content', 'Reference', 'Appendix',
                     'Biography', 'Other', '', 'รายละเอียดที่ต้องแก้ไข'];
const HEADERS_OLD = HEADERS_NEW.map((h) => (h === 'ToC' ? 'LoC' : h));

function rowFor(id, queue) {
  const r = new Array(HEADERS_NEW.length).fill('');
  r[2] = id;
  r[3] = queue;
  return r;
}

const SAVE = {
  token: 'test-token', student_id: '6736605 NSCN/M', queue_date: '2026-09-20',
  checked_date: '2026-09-24', decision: 'ส่งกลับแก้ไข', pass_or_not: 1,
  flags: { Cover: true, Abstract: false, LoC: true, 'Main Content': false,
           Reference: false, Appendix: false, Biography: false, Other: false },
  note: '', overwrite: false,
};

// ---- แท็บที่ใช้หัวตาราง "ToC" ต้องติ๊กช่องสารบัญลงจริง ----
let sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
let out = run(sheet, SAVE);
check('บันทึกสำเร็จ', out.ok, true);
check('ติ๊กช่องสารบัญที่หัวว่า ToC', sheet.wrote.ToC, true);
check('ติ๊กช่อง Cover', sheet.wrote.Cover, true);
check('ช่องที่ไม่ผิดต้องเป็น false', sheet.wrote.Abstract, false);
check('เขียนผลการพิจารณา', sheet.wrote['ผลการพิจารณา'], 'ส่งกลับแก้ไข');
check('เขียน Pass or not', sheet.wrote['Pass or not'], 1);
check('ไม่มีช่องไหนติ๊กไม่ลง', (out.missing || []).length, 0);
check('ไม่แตะช่องจำนวนวันที่ใช้ตรวจ',
      Object.prototype.hasOwnProperty.call(sheet.wrote, 'จำนวนวันที่ใช้ตรวจ'), false);

// ---- แท็บเก่าที่ใช้ "LoC" ต้องยังทำงานเหมือนเดิม ----
sheet = fakeSheet(HEADERS_OLD, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE);
check('แท็บเก่าหัว LoC ก็ติ๊กลง', sheet.wrote.LoC, true);
check('แท็บเก่าไม่มีช่องไหนตกหล่น', (out.missing || []).length, 0);

// ---- หัวตารางที่พิมพ์ตัวเล็กใหญ่หรือเว้นวรรคไม่เหมือนกัน ต้องยังหาเจอ ----
// (แท็บทำมือ 34 แท็บ พิมพ์ไม่เหมือนกันทุกแท็บอยู่แล้ว)
sheet = fakeSheet(HEADERS_NEW.map(function (h) {
  if (h === 'ToC') return 'TOC ';
  if (h === 'Main Content') return 'Main content';
  if (h === 'Pass or not') return 'Pass Or Not';
  return h;
}), [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE);
check('หัวตารางพิมพ์ต่างกันก็ยังหาเจอ', (out.missing || []).join(','), '');
check('ติ๊กลงช่องที่หัวว่า "TOC "', sheet.wrote['TOC '], true);
check('เขียน Pass or not ที่พิมพ์ต่างกัน', sheet.wrote['Pass Or Not'], 1);

// ---- แท็บที่ไม่มีช่องนั้นเลย ต้องบอก ไม่ใช่ข้ามเงียบ ๆ ----
sheet = fakeSheet(HEADERS_NEW.map((h) => (h === 'Biography' ? '' : h)),
                  [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE);
check('บอกชื่อช่องที่ติ๊กไม่ลง', (out.missing || []).join(','), 'Biography');

// ---- วันที่เข้าคิวใช้ชี้แถว และวันที่ตรวจเขียนเป็นวันที่จริง ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '2/9/2026'),
                                rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE);
check('เลือกแถวตามวันที่เข้าคิว', out.row, 5);          // หัวตารางแถว 3 → แถวที่สองของข้อมูล
// instanceof ใช้ไม่ได้ข้ามแซนด์บ็อกซ์ (Date คนละตัว) จึงดูจากชนิดที่แท้จริงแทน
check('วันที่ตรวจเขียนเป็นวันที่จริง ไม่ใช่ข้อความ',
      Object.prototype.toString.call(sheet.wrote['วันที่ตรวจ']), '[object Date]');

// ---- วันที่ต้องแสดงเป็น วัน/เดือน/ปี ทุกแถว ----
// ของจริง (29 ธ.ค. 2569): ช่องที่ไม่มีรูปแบบวันที่แสดงตามภูมิภาคของชีท (สหรัฐฯ) เป็น 12/29/2026
check('ตั้งรูปแบบวันที่ตรวจเป็น วัน/เดือน/ปี', sheet.formats['วันที่ตรวจ'], 'd"/"m"/"yyyy');
check('ไม่แตะรูปแบบของวันที่เข้าคิว', 'Queue' in sheet.formats, false);
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
sheetNoFormat = true;
out = run(sheet, SAVE);
sheetNoFormat = false;
check('ตั้งรูปแบบไม่ได้ ก็ยังบันทึกสำเร็จ', out.ok, true);
check('ตั้งรูปแบบไม่ได้ ก็ยังเขียนวันที่จริง',
      Object.prototype.toString.call(sheet.wrote['วันที่ตรวจ']), '[object Date]');
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { checked_date: '' }));
check('ไม่มีวันที่ตรวจส่งมา ต้องไม่แตะรูปแบบช่อง', 'วันที่ตรวจ' in sheet.formats, false);

// ---- วันที่ต้องไม่เลื่อนไปหนึ่งวันเพราะเขตเวลา ----
// ของจริง (ก.ย. 2569): เจ้าหน้าที่กรอกวันที่ตรวจ 25/9/2026 แต่ชีทได้ 24/9/2026
// ต้นเหตุคือเขียนเป็นเที่ยงคืนของเขตเวลาหนึ่ง แล้วชีทอ่านด้วยอีกเขตเวลาหนึ่ง
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { checked_date: '2026-09-25' }));
const written = sheet.wrote['วันที่ตรวจ'];
check('เขียนวันที่ตรงกับที่กรอก', written.getDate(), 25);
check('เขียนเดือนตรงกับที่กรอก', written.getMonth() + 1, 9);
// ห้ามมีเวลาติดไปด้วย — ชีทเก็บวันที่เป็นตัวเลขวัน เวลาที่ติดมากลายเป็นเศษของวัน
// ช่อง "จำนวนวันที่ใช้ตรวจ" ที่ลบวันที่กันจะได้ 0.5 แทนที่จะเป็น 0 (เจ้าหน้าที่แจ้ง ก.ย. 2569)
check('ไม่มีชั่วโมงติดมา', written.getHours(), 0);
check('ไม่มีนาทีติดมา', written.getMinutes(), 0);
check('ไม่มีวินาทีติดมา', written.getSeconds(), 0);
// สร้างวันที่ "ในเขตเวลาของสเปรดชีต" ตรง ๆ ไม่ใช่หวังว่าสองเขตเวลาจะห่างกันไม่เกินครึ่งวัน
// (ของจริงห่างกันได้ถึง 25 ชั่วโมง: GMT-11 ถึง GMT+14)
check('สร้างวันที่ด้วยเขตเวลาของสเปรดชีต', parseTz.join(','), 'Asia/Bangkok');

// ---- ถ้าตัวแปลงวันที่ใช้ไม่ได้ ก็ยังต้องเขียนวันที่ถูกวัน ----
noParseDate = true;
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { checked_date: '2026-09-25' }));
noParseDate = false;
check('ตัวแปลงพังก็ยังเขียนวันที่ถูก', sheet.wrote['วันที่ตรวจ'].getDate(), 25);
check('ตัวแปลงพังก็ยังไม่มีเวลาติดมา', sheet.wrote['วันที่ตรวจ'].getHours(), 0);
check('ตัวแปลงพังก็ยังบันทึกสำเร็จ', out.ok, true);

// ---- อ่านช่องวันที่จริงในชีท ต้องใช้เขตเวลาของสเปรดชีต ----
// ถ้าใช้เขตเวลาของโปรเจกต์สคริปต์ (คนละค่า) วันที่ในชีทจะอ่านได้เป็นวันก่อนหน้า
// แล้วหาแถวตามวันที่เข้าคิวไม่เจอทั้งที่ข้อมูลถูก
const realDate = rowFor('6736605 NSCN/M', new Date(2026, 8, 20, 12, 0, 0));
sheet = fakeSheet(HEADERS_NEW, [realDate]);
out = run(sheet, SAVE);
check('หาแถวจากช่องวันที่จริงได้', out.ok, true);
check('อ่านวันที่ด้วยเขตเวลาของสเปรดชีต', tzSeen.indexOf('Asia/Bangkok') >= 0, true);
check('ไม่ใช้เขตเวลาของโปรเจกต์สคริปต์', tzSeen.indexOf('America/New_York'), -1);

// ---- รหัสซ้ำแต่ไม่ได้ระบุวันที่เข้าคิว = ไม่เดา ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '2/9/2026'),
                                rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { queue_date: '' }));
check('รหัสซ้ำต้องไม่เดาแถว', out.code, 'many_rows');
check('บอกวันที่เข้าคิวที่มีให้เลือก', (out.queues || []).join(','), '2026-09-02,2026-09-20');
check('ยังไม่เขียนอะไรลงชีท', Object.keys(sheet.wrote).length, 0);

// ---- แถวที่กรอกผลไว้แล้ว ต้องถามก่อนเขียนทับ ----
const filled = rowFor('6736605 NSCN/M', '20/9/2026');
filled[7] = 'เสร็จสิ้น';
sheet = fakeSheet(HEADERS_NEW, [filled]);
out = run(sheet, SAVE);
check('ไม่เขียนทับทันที', out.code, 'already_filled');
check('บอกว่าต้องยืนยัน', out.needs_overwrite, true);
check('ยังไม่เขียนอะไรลงชีท', Object.keys(sheet.wrote).length, 0);
out = run(sheet, Object.assign({}, SAVE, { overwrite: true }));
check('ยืนยันแล้วจึงเขียนทับ', sheet.wrote['ผลการพิจารณา'], 'ส่งกลับแก้ไข');

// ---- หารหัสไม่เจอ = ไม่เขียนอะไรเลย ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6000000 AAAA/M', '20/9/2026')]);
out = run(sheet, SAVE);
check('หารหัสไม่เจอ', out.code, 'row_not_found');
check('ไม่เขียนอะไรเลย', Object.keys(sheet.wrote).length, 0);

// ---- โทเค็นผิด = ไม่แตะชีท ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { token: 'wrong' }));
check('โทเค็นผิดต้องไม่ผ่าน', out.code, 'bad_token');
check('โทเค็นผิดต้องไม่เขียนอะไร', Object.keys(sheet.wrote).length, 0);

// ---- โทเค็นเก็บใน Script properties ต้องใช้ได้ ----
// วางสคริปต์ฉบับใหม่ทับ = บรรทัด TOKEN ในไฟล์กลับเป็นค่าว่างทุกครั้ง (เจอจริง ก.ย. 2569
// เจ้าหน้าที่ได้ "โทเค็นไม่ถูกต้อง" หลังวางสคริปต์ใหม่) ค่าที่เก็บนอกไฟล์จึงต้องใช้ได้
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE, '', 'test-token');
check('โทเค็นจาก Script properties ใช้ได้ทั้งที่ในไฟล์ว่าง', out.ok, true);

sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE, 'ของเก่าในไฟล์', 'test-token');
check('ค่าใน Script properties มาก่อนค่าในไฟล์', out.ok, true);

// ---- รายละเอียดที่ส่งให้นักศึกษาแก้ไข ลงช่องของมันเอง ----
// เจ้าหน้าที่สั่ง (ก.ย. 2569) ให้เก็บข้อความเต็มที่ส่งให้นักศึกษาไว้ในชีทด้วย
// เพิ่มเป็นคอลัมน์ V ต่อท้ายตาราง — หาจากชื่อหัวตาราง ไม่ใช่ฝังตัวอักษรคอลัมน์ไว้
const DETAILS = ['ผลการตรวจ: ไม่ผ่าน', '', 'กรุณาแก้ไขทั้งหมด 2 จุด ดังต่อไปนี้',
                 '1. หน้าปก ...'].join(String.fromCharCode(10));
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { details: DETAILS }));
check('เขียนรายละเอียดลงช่องของมัน', sheet.wrote['รายละเอียดที่ต้องแก้ไข'], DETAILS);
check('เขียนรายละเอียดแล้วยังสำเร็จ', out.ok, true);
check('ไม่มีช่องไหนตกหล่น', (out.missing || []).join(','), '');
// ข้อความยาวหลายบรรทัด ถ้าปล่อยให้ตัดข้อความ แถวจะสูงเป็นสิบบรรทัด ตารางอ่านไม่ได้
check('ตั้งช่องให้ตัดส่วนเกิน', sheet.clipped['รายละเอียดที่ต้องแก้ไข'], 'CLIP');
// ข้อความมีการขึ้นบรรทัดใหม่อยู่ข้างใน CLIP กันได้แค่ความกว้าง ไม่กันบรรทัดใหม่
// แถวจึงยืดสูงตามจำนวนข้อ (เจ้าหน้าที่แจ้ง ก.ย. 2569) ต้องสั่งความสูงกลับทุกครั้ง
// setRowHeight เฉย ๆ ไม่พอ ชีทจะดันแถวสูงกลับมาตามเนื้อหา (เจอจริง ก.ย. 2569)
check('ล็อกความสูงแถวแบบบังคับ', JSON.stringify(sheet.heights), '[["forced",4,1,21]]');
check('ไม่ไปตั้งการตัดข้อความให้ช่องอื่น', Object.keys(sheet.clipped).length, 1);
check('ไม่ไปเขียนทับช่อง Other', sheet.wrote.Other, false);

// ---- หัวตารางพิมพ์ต่างกัน ก็ยังต้องหาเจอ ----
sheet = fakeSheet(HEADERS_NEW.map(function (h) {
  return h === 'รายละเอียดที่ต้องแก้ไข' ? 'รายละเอียด' : h;
}), [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { details: DETAILS }));
check('หัวตารางชื่อ "รายละเอียด" ก็เขียนลง', sheet.wrote['รายละเอียด'], DETAILS);

// ---- เล่มที่ไม่ได้ส่งกลับแก้ไข ระบบส่งข้อความว่างมา ต้องไม่ไปล้างของเดิม ----
// (เจ้าหน้าที่สั่ง "บันทึกแค่เฉพาะเล่มที่ส่งกลับแก้ไข")
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { details: '', decision: 'เสร็จสิ้น', pass_or_not: 0 }));
check('ไม่มีข้อความ = ไม่แตะช่องรายละเอียด',
      Object.prototype.hasOwnProperty.call(sheet.wrote, 'รายละเอียดที่ต้องแก้ไข'), false);
check('ไม่มีข้อความ = ไม่ตั้งรูปแบบช่องนั้น', Object.keys(sheet.clipped).length, 0);
check('ไม่มีข้อความ = ไม่ไปยุ่งกับความสูงแถว', sheet.heights.length, 0);
check('เล่มที่เสร็จสิ้นยังบันทึกได้ตามปกติ', out.ok, true);

// ---- แท็บที่ยังไม่ได้เพิ่มคอลัมน์นี้ ต้องบอก ไม่ใช่ทิ้งข้อความหายเงียบ ๆ ----
// (แท็บเดือนเก่ากว่ามี 34 แท็บ ส่วนใหญ่ยังไม่มีช่องนี้)
sheet = fakeSheet(HEADERS_NEW.slice(0, HEADERS_NEW.length - 1),
                  [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { details: DETAILS }));
check('แท็บที่ไม่มีช่องรายละเอียดต้องฟ้อง',
      (out.missing || []).join(','), 'รายละเอียดที่ต้องแก้ไข');
check('แต่ช่องอื่นยังเขียนลงตามปกติ', sheet.wrote['ผลการพิจารณา'], 'ส่งกลับแก้ไข');

// ---- ข้อความที่ขึ้นต้นด้วย = ต้องไม่กลายเป็นสูตร ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, Object.assign({}, SAVE, { details: '=SUM(A1:A9)' }));
check('ข้อความขึ้นต้นด้วย = ต้องเก็บเป็นข้อความ',
      sheet.wrote['รายละเอียดที่ต้องแก้ไข'], "'=SUM(A1:A9)");

// ---- หน้าสถานะต้องบอกว่าแท็บนี้มีช่องรายละเอียดหรือยัง ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
check('doGet บอกว่ามีช่องรายละเอียด', runGet(sheet).details_column, true);
sheet = fakeSheet(HEADERS_NEW.slice(0, HEADERS_NEW.length - 1),
                  [rowFor('6736605 NSCN/M', '20/9/2026')]);
check('doGet บอกว่ายังไม่มีช่องรายละเอียด', runGet(sheet).details_column, false);

// ---- ชีทรุ่นเก่าที่ไม่มี setRowHeightsForced ต้องยังบันทึกได้ ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
delete sheet.setRowHeightsForced;
out = run(sheet, Object.assign({}, SAVE, { details: DETAILS }));
check('ไม่มีเมธอดบังคับ ก็ยังบันทึกสำเร็จ', out.ok, true);
check('และตกไปใช้ของเดิมแทน', JSON.stringify(sheet.heights), '[["auto",4,21]]');

// ---- เลขเวอร์ชันของสคริปต์ต้องรายงานออกมา ----
// Apps Script ไม่อัปเดต URL เดิมให้เอง กด Save เฉย ๆ URL เดิมยังรันโค้ดเก่า และการกด
// "New deployment" ก็ได้ URL ใหม่ ทั้งสองแบบหน้าตาเหมือน "แก้แล้วแต่ไม่มีอะไรเปลี่ยน"
// (เจ้าหน้าที่เจอจริง ก.ย. 2569) ต้องมีเลขให้เทียบได้ว่า URL นั้นรันโค้ดเวอร์ชันไหน
const VERSION_IN_FILE = (source.match(/var SCRIPT_VERSION = '([^']+)'/) || [])[1];
check('ไฟล์มีเลขเวอร์ชัน', /^\d{4}-\d{2}-\d{2}\.\d+$/.test(VERSION_IN_FILE || ''), true);
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
check('หน้าสถานะบอกเลขเวอร์ชัน', runGet(sheet).script_version, VERSION_IN_FILE);
out = run(sheet, Object.assign({}, SAVE, { details: DETAILS }));
check('คำตอบตอนบันทึกสำเร็จก็บอกเลขเวอร์ชัน', out.script_version, VERSION_IN_FILE);

// ---- ยังไม่ได้ตั้งโทเค็นเลย ต้องบอกคนละอย่างกับโทเค็นไม่ตรง ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE, '');
check('ยังไม่ได้ตั้งโทเค็น', out.code, 'no_token');
check('บอกว่าไปตั้งที่ไหน', /Script properties/.test(out.error || ''), true);
check('ยังไม่ได้ตั้งโทเค็นต้องไม่เขียนอะไร', Object.keys(sheet.wrote).length, 0);

sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
out = run(sheet, SAVE, 'PUT-YOUR-SHARED-TOKEN-HERE');
check('ค่าตั้งต้นในไฟล์ไม่นับว่าตั้งแล้ว', out.code, 'no_token');

// ---- หน้าตรวจสถานะ (doGet) ต้องบอกว่าตั้งโทเค็นหรือยัง แต่ห้ามบอกค่า ----
sheet = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
let status = runGet(sheet, '', 'test-token');
check('บอกว่าตั้งโทเค็นแล้ว', status.token_set, true);
check('พร้อมใช้งาน', status.ok, true);
check('ไม่ส่งค่าโทเค็นออกมา', JSON.stringify(status).indexOf('test-token'), -1);
status = runGet(sheet, '');
check('ยังไม่ตั้งโทเค็นต้องบอกว่ายังไม่พร้อม', status.ok, false);
check('บอกว่ายังไม่ได้ตั้งโทเค็น', status.token_set, false);
status = runGet(fakeSheet(HEADERS_NEW.map((h) => (h === 'Biography' ? '' : h)), []),
                'test-token');
check('บอกชื่อช่องที่แท็บนี้ไม่มี', (status.missing_columns || []).join(','), 'Biography');

// ---- ข้อความที่ขึ้นต้นด้วย = + - @ ต้องเป็นข้อความธรรมดา ไม่ใช่สูตร (อัปเดต 1.32.1: ข้อความที่เจ้าหน้าที่แก้เองลงชีท) ----
{
  const ctx = { console };
  vm.createContext(ctx);
  vm.runInContext(source, ctx, { filename: 'sheet_webhook.gs' });
  ['=SUM(A1)', '+66 1', '-1', '@x'].forEach((text) => {
    check('asText_ กันสูตร ' + text, ctx.asText_(text), "'" + text);
  });
  check('asText_ ข้อความธรรมดาไม่แตะ', ctx.asText_('กรุณาแก้ไข\n1. หน้า 1'), 'กรุณาแก้ไข\n1. หน้า 1');
}

// ---- ช่อง "รุ่นระบบ" (อัปเดต 2.5) — เลขรุ่นต้องลงเป็นข้อความ 2.10 ห้ามกลายเป็น 2.1 ----
{
  const HEADERS_REL = HEADERS_NEW.concat(['รุ่นระบบ']);
  const relRow = (id, queue) => rowFor(id, queue).concat(['']);
  let s = fakeSheet(HEADERS_REL, [relRow('6736605 NSCN/M', '20/9/2026')]);
  let o = run(s, Object.assign({}, SAVE, { app_release: '2.10' }));
  check('มีหัวรุ่นระบบ บันทึกสำเร็จ', o.ok, true);
  check('รุ่นระบบเขียนเป็นข้อความ 2.10', s.wrote['รุ่นระบบ'], '2.10');
  check('รุ่นระบบเป็นชนิดข้อความ ไม่ใช่ตัวเลข', typeof s.wrote['รุ่นระบบ'], 'string');
  check('ตั้งรูปแบบช่องเป็นข้อความก่อนเขียน', s.formats['รุ่นระบบ'], '@');
  check('มีหัวรุ่นระบบ ไม่มีช่องตกหล่น', (o.missing || []).length, 0);
  check('หน้าสถานะบอกว่ามีช่องรุ่นระบบ', runGet(s).release_column, true);

  sheetNoFormat = true;
  s = fakeSheet(HEADERS_REL, [relRow('6736605 NSCN/M', '20/9/2026')]);
  o = run(s, Object.assign({}, SAVE, { app_release: '2.10' }));
  sheetNoFormat = false;
  check('ตั้งรูปแบบไม่ได้ ใช้ \' นำหน้าให้ชีทเก็บเป็นข้อความ', s.wrote['รุ่นระบบ'], "'2.10");
  check('ตั้งรูปแบบไม่ได้ก็ยังบันทึกสำเร็จ', o.ok, true);

  // แท็บที่ยังไม่ได้เพิ่มหัว "รุ่นระบบ" — ข้ามช่องนี้ บอกใน missing ส่วนอื่นบันทึกครบ
  s = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
  o = run(s, Object.assign({}, SAVE, { app_release: '2.5' }));
  check('ไม่มีหัวรุ่นระบบ ยังบันทึกสำเร็จ', o.ok, true);
  check('ไม่มีหัวรุ่นระบบ บอกใน missing', (o.missing || []).join(','), 'รุ่นระบบ');
  check('ไม่มีหัวรุ่นระบบ ผลการพิจารณายังลง', s.wrote['ผลการพิจารณา'], 'ส่งกลับแก้ไข');
  check('ไม่มีหัวรุ่นระบบ ช่องติ๊กยังลง', s.wrote.ToC, true);
  check('ไม่มีหัวรุ่นระบบ ไม่ไปเขียนช่องอื่นแทน', Object.values(s.wrote).indexOf('2.5'), -1);
  check('หน้าสถานะบอกว่ายังไม่มีช่องรุ่นระบบ', runGet(s).release_column, false);

  // ระบบรุ่นเก่า (ไม่ส่ง app_release) + สคริปต์ใหม่ — บันทึกได้เหมือนเดิม ไม่แตะช่องรุ่นระบบ ไม่ฟ้องว่าขาด
  s = fakeSheet(HEADERS_REL, [relRow('6736605 NSCN/M', '20/9/2026')]);
  o = run(s, SAVE);
  check('ระบบเก่า + สคริปต์ใหม่ บันทึกสำเร็จ', o.ok, true);
  check('ระบบเก่าไม่ส่งรุ่น = ไม่แตะช่องรุ่นระบบ', 'รุ่นระบบ' in s.wrote, false);
  check('ระบบเก่าไม่ส่งรุ่น = ไม่ฟ้องว่าขาด', (o.missing || []).length, 0);
  s = fakeSheet(HEADERS_NEW, [rowFor('6736605 NSCN/M', '20/9/2026')]);
  check('ระบบเก่า + แท็บไม่มีหัวรุ่นระบบ ไม่ฟ้อง', (run(s, SAVE).missing || []).length, 0);
}

if (failures) {
  console.error(`\nsheet_webhook.gs tests: ${failures} ข้อไม่ผ่าน`);
  process.exit(1);
}
console.log('sheet_webhook.gs tests passed');
