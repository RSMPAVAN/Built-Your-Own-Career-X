/**
 * Navura Media - The Encounter - Logs (spec §15).
 *
 * Paste into the workbook: Extensions -> Apps Script. Then:
 *   Project Settings -> Script Properties: LOG_SECRET = <same as SHEETS_LOG_SECRET in .env>
 *                                          SITE_URL   = http://127.0.0.1:8787   (optional)
 *   Deploy -> New deployment -> Web app, execute as Me, access "Anyone with the link".
 *   Put the web app URL in .env as SHEETS_LOG_URL.
 *
 * Request (from navura_core/sheets_log/writer.py), JSON:
 *   {secret, columns: [...10 names], rows: [{seq, day: "YYYY-MM-DD" (IST), cells: [10 values],
 *                                             usd?, gpu_seconds?}]}
 * Reply: {ok: true, written: n, last_seq: n} or {ok: false, error: "..."}.
 * Rows with seq <= LAST_SEQ were written before and are skipped, so a resend is harmless.
 */

var SUMMARY = 'Daily summary';
var README = 'README';
var COLUMNS = ['Time (IST)', 'Episode', 'Stage', 'Event type', 'Actor', 'Status', 'Summary',
               'Duration (s)', 'Artifacts', 'Event ID'];
var SUMMARY_COLUMNS = ['Day (IST)', 'Events', 'Errors', 'Episodes advanced', 'Gates decided',
                       'Claude tasks done', 'GPU seconds', 'USD spent', 'First event', 'Last event'];
var STATUS_COLOURS = {ok: '#d9ead3', warn: '#fff2cc', error: '#f4cccc'};
var STATUS_COL = 6;   // 1-based column of Status
var ID_COL = 10;      // 1-based column of Event ID

function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  var body;
  try {
    body = JSON.parse(e.postData.contents);
  } catch (err) {
    return reply_({ok: false, error: 'bad json'});
  }
  var props = PropertiesService.getScriptProperties();
  var secret = props.getProperty('LOG_SECRET');
  if (!secret || body.secret !== secret) {
    return reply_({ok: false, error: 'unauthorised'});
  }
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) {
    return reply_({ok: false, error: 'busy'});
  }
  try {
    var lastSeq = Number(props.getProperty('LAST_SEQ') || 0);
    var rows = (body.rows || []).filter(function (r) { return Number(r.seq) > lastSeq; });
    rows.sort(function (a, b) { return a.seq - b.seq; });
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    ensureReadme_(ss, props.getProperty('SITE_URL'));
    var byDay = {};
    var order = [];
    rows.forEach(function (r) {
      if (!byDay[r.day]) { byDay[r.day] = []; order.push(r.day); }
      byDay[r.day].push(r);
    });
    var site = props.getProperty('SITE_URL') || 'http://127.0.0.1:8787';
    order.forEach(function (day) {
      var sheet = dayTab_(ss, day);
      var values = byDay[day].map(function (r) {
        var cells = r.cells.slice(0, COLUMNS.length);
        while (cells.length < COLUMNS.length) cells.push('');
        var id = String(cells[ID_COL - 1]);
        cells[ID_COL - 1] = '=HYPERLINK("' + site + '/api/events/' + id + '","' + id + '")';
        return cells;
      });
      var start = sheet.getLastRow() + 1;
      sheet.getRange(start, 1, values.length, COLUMNS.length).setValues(values);  // one call per day
      colourStatus_(sheet, start, values);
      updateSummary_(ss, day, byDay[day]);
    });
    var newLast = rows.length ? Number(rows[rows.length - 1].seq) : lastSeq;
    var maxSent = (body.rows || []).reduce(function (m, r) { return Math.max(m, Number(r.seq)); }, lastSeq);
    newLast = Math.max(newLast, maxSent);
    props.setProperty('LAST_SEQ', String(newLast));
    return reply_({ok: true, written: rows.length, last_seq: newLast});
  } catch (err) {
    return reply_({ok: false, error: String(err).slice(0, 200)});
  } finally {
    lock.releaseLock();
  }
}

function ensureReadme_(ss, site) {
  if (ss.getSheetByName(README)) return;
  var s = ss.insertSheet(README, 0);
  s.getRange(1, 1, 6, 1).setValues([
    ['Navura Media - The Encounter - Logs'],
    ['A readable mirror of the event log. SQLite (data/encounter.db) is the source of truth.'],
    ['Times are IST (UTC+05:30). One tab per IST day, newest first, after "Daily summary".'],
    ['Columns: ' + COLUMNS.join(' | ')],
    ['Status colours: ok green, warn yellow, error red. Event ID links to the website.'],
    ['Website: ' + (site || 'http://127.0.0.1:8787')]
  ]);
}

function summarySheet_(ss) {
  var s = ss.getSheetByName(SUMMARY);
  if (!s) {
    var readme = ss.getSheetByName(README);
    s = ss.insertSheet(SUMMARY, readme ? readme.getIndex() : 0);
    s.getRange(1, 1, 1, SUMMARY_COLUMNS.length).setValues([SUMMARY_COLUMNS]).setFontWeight('bold');
    s.setFrozenRows(1);
  }
  return s;
}

function dayTab_(ss, day) {
  var s = ss.getSheetByName(day);
  if (s) return s;
  var summary = summarySheet_(ss);
  s = ss.insertSheet(day, summary.getIndex());  // right after Daily summary: newest first
  s.getRange(1, 1, 1, COLUMNS.length).setValues([COLUMNS]).setFontWeight('bold');
  s.setFrozenRows(1);
  return s;
}

function colourStatus_(sheet, start, values) {
  var colours = values.map(function (v) { return [STATUS_COLOURS[v[STATUS_COL - 1]] || null]; });
  sheet.getRange(start, STATUS_COL, values.length, 1).setBackgrounds(colours);
}

function updateSummary_(ss, day, rows) {
  var s = summarySheet_(ss);
  var last = s.getLastRow();
  var rowIdx = -1;
  if (last >= 2) {
    var days = s.getRange(2, 1, last - 1, 1).getDisplayValues();
    for (var i = 0; i < days.length; i++) {
      if (days[i][0] === day) { rowIdx = i + 2; break; }
    }
  }
  var cur;
  if (rowIdx === -1) {
    s.insertRowBefore(2);  // newest day on top
    rowIdx = 2;
    cur = [day, 0, 0, '', 0, 0, 0, 0, '', ''];
    s.getRange(rowIdx, 1).setNumberFormat('@');
  } else {
    cur = s.getRange(rowIdx, 1, 1, SUMMARY_COLUMNS.length).getValues()[0];
  }
  var advanced = [];
  rows.forEach(function (r) {
    var c = r.cells;
    cur[1] = Number(cur[1]) + 1;
    if (c[5] === 'error') cur[2] = Number(cur[2]) + 1;
    if (c[3] === 'stage.completed' && c[1] && advanced.indexOf(c[1]) === -1) advanced.push(c[1]);
    if (c[3] === 'gate.decided') cur[4] = Number(cur[4]) + 1;
    if (c[3] === 'claude.task_completed') cur[5] = Number(cur[5]) + 1;
    if (r.gpu_seconds) cur[6] = Number(cur[6]) + Number(r.gpu_seconds);
    if (r.usd) cur[7] = Math.round((Number(cur[7]) + Number(r.usd)) * 10000) / 10000;
    if (!cur[8]) cur[8] = c[0];
    cur[9] = c[0];
  });
  // "Episodes advanced" is stored as a count; the ids live in a note so the cell stays a number.
  var cell = s.getRange(rowIdx, 4);
  var noted = String(cell.getNote() || '').split(',').filter(function (x) { return x; });
  advanced.forEach(function (a) { if (noted.indexOf(a) === -1) noted.push(a); });
  cur[3] = noted.length;
  s.getRange(rowIdx, 1, 1, SUMMARY_COLUMNS.length).setValues([cur]);
  cell.setNote(noted.join(','));
}

/** Manual test from the Apps Script editor (Run -> testRow). */
function testRow() {
  var props = PropertiesService.getScriptProperties();
  var e = {postData: {contents: JSON.stringify({
    secret: props.getProperty('LOG_SECRET'),
    rows: [{seq: Number(props.getProperty('LAST_SEQ') || 0) + 1,
            day: Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd'),
            cells: [Utilities.formatDate(new Date(), 'Asia/Kolkata', 'HH:mm:ss'), '', '', 'system.test',
                    'system', 'ok', 'Sheets mirror test row', '', '', 'TEST']}]
  })}};
  Logger.log(doPost(e).getContent());
}
