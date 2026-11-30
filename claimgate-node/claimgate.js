#!/usr/bin/env node
/**
 * claimgate-node v0.2.0 —— claimgate 的第二实现（独立代码库、零依赖）
 *
 * 目的：证明 claimgate 的判定语义可以被另一套代码在公开语料上逐字节复现。
 * 语义与 Python 版一致：PASS / FAIL / SKIP 三态；SKIP 绝不当 PASS。
 * 退出码：0 全 PASS ／ 1 有 FAIL ／ 3 无 FAIL 但有 SKIP ／ 2 输入错误
 *
 * 用法： node claimgate.js check claims.json [--seal r.json] [--md out.md] [--verbose]
 */
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const VERSION = 'claimgate-node/0.2.0';
const OPS = ['eq', 'gte', 'lte', 'approx_rel', 'sum_eq', 'count_eq', 'exists',
             'count_where', 'select', 'pct_of', 'delta_pct'];
const AGG = ['sum', 'count', 'max', 'min', 'mean', 'len'];
const WHERE_OPS = ['eq', 'gte', 'lte', 'gt', 'lt'];

function sha256File(p) {
  return 'sha256:' + crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
}

function safePath(cdir, f) {
  if (!f || f.startsWith('/') || f.startsWith('\\') || f.includes(':') ||
      f.replace(/\\/g, '/').split('/').includes('..')) return null;
  return path.normalize(path.join(cdir, f));
}

function resolve(obj, pointer) {
  if (!pointer) return [true, obj];
  const parts = [];
  let buf = '', i = 0;
  while (i < pointer.length) {
    const ch = pointer[i];
    if (ch === '.') { if (buf) { parts.push(buf); buf = ''; } }
    else if (ch === '[') {
      if (buf) { parts.push(buf); buf = ''; }
      const j = pointer.indexOf(']', i);
      parts.push(pointer.slice(i, j + 1));
      i = j + 1;
      continue;
    } else buf += ch;
    i++;
  }
  if (buf) parts.push(buf);

  let cur = [obj], wild = false;
  for (const p of parts) {
    const nxt = [];
    for (const v of cur) {
      if (p.startsWith('[') && p.endsWith(']')) {
        const k = p.slice(1, -1);
        if (!Array.isArray(v)) continue;
        if (k === '*') { wild = true; v.forEach(x => nxt.push(x)); }
        else { const n = parseInt(k, 10); if (!isNaN(n) && n < v.length) nxt.push(v[n]); }
      } else if (v && typeof v === 'object' && !Array.isArray(v) && Object.prototype.hasOwnProperty.call(v, p)) {
        nxt.push(v[p]);
      }
    }
    cur = nxt;
    if (cur.length === 0) return wild ? [true, []] : [false, null];
  }
  return [true, cur.length === 1 ? cur[0] : cur];
}

const num = x => typeof x === 'number' && isFinite(x) && !Number.isNaN(x);

function strictEq(a, b) {
  if (typeof a === 'boolean' || typeof b === 'boolean') return typeof a === 'boolean' && typeof b === 'boolean' && a === b;
  if (typeof a === 'number' && typeof b === 'number') return a === b;
  if (typeof a !== typeof b) return false;
  if (a === null || b === null) return a === b;
  if (typeof a === 'object') return JSON.stringify(a) === JSON.stringify(b);
  return a === b;
}

function loadVal(cdir, ev) {
  if (!ev || typeof ev !== 'object' || Array.isArray(ev)) return ['no-evidence', null];
  const p = safePath(cdir, ev.file || '');
  if (p === null) return ['traversal', null];
  if (!fs.existsSync(p) || !fs.statSync(p).isFile()) return ['missing', null];
  let data;
  try {
    const buf = fs.readFileSync(p);
    // 严格 UTF-8：解码后再编回必须逐字节一致，否则视为不可读（不允许有损乱码静默通过）
    const txt = buf.toString('utf8');
    if (Buffer.compare(Buffer.from(txt, 'utf8'), buf) !== 0) return ['badjson', null];
    data = JSON.parse(txt);
  } catch (e) { return ['badjson', null]; }
  let [found, val] = resolve(data, ev.pointer || '');
  if (!found) return ['nopointer', null];

  if (ev.where) {
    const w = ev.where;
    if (!WHERE_OPS.includes(w.op) || w.field === undefined) return ['badwhere', null];
    if (!Array.isArray(val)) return ['where-not-list', null];
    const rows = val.filter(r => r && typeof r === 'object' && !Array.isArray(r) && Object.prototype.hasOwnProperty.call(r, w.field));
    if (rows.length === 0) return ['nofield', null];
    const t = w.value;
    const fns = {
      eq: x => strictEq(x, t),
      gte: x => num(x) && x >= t,
      lte: x => num(x) && x <= t,
      gt: x => num(x) && x > t,
      lt: x => num(x) && x < t,
    };
    val = val.filter(r => r && typeof r === 'object' && fns[w.op](r[w.field]));
  }

  if (ev.select) {
    const s = ev.select;
    if (!Array.isArray(val) || s.field === undefined || s.value === undefined) return ['badselect', null];
    const hit = val.filter(r => r && typeof r === 'object' && strictEq(r[s.field], s.value));
    if (hit.length === 0) return ['select-miss', null];
    if (hit.length > 1) return ['select-ambiguous', null];
    let v = hit[0];
    if (s.pick) {
      const [f2, v2] = resolve(v, s.pick);
      if (!f2) return ['pick-missing', null];
      v = v2;
    }
    val = v;
  }

  const agg = ev.aggregate;
  if (agg) {
    if (!AGG.includes(agg)) return ['badagg', null];
    if (!Array.isArray(val)) val = [val];
    const nums = val.filter(num);
    if (['sum', 'max', 'min', 'mean'].includes(agg) && nums.length === 0) return ['noaggdata', null];
    const fns = {
      sum: () => nums.reduce((a, b) => a + b, 0),
      max: () => Math.max(...nums),
      min: () => Math.min(...nums),
      mean: () => nums.reduce((a, b) => a + b, 0) / nums.length,
      count: () => val.length,
      len: () => val.length,
    };
    val = fns[agg]();
  }
  return ['ok', val];
}

function evOf(c, src) {
  const ev = Object.assign({}, src || {});
  for (const k of ['where', 'select']) if (c[k] !== undefined && ev[k] === undefined) ev[k] = c[k];
  return ev;
}

function compute(c, cdir) {
  const op = c.op;
  if (op === 'count_where') {
    const ev = evOf(c, c.evidence); ev.aggregate = 'count';
    return loadVal(cdir, ev);
  }
  if (op === 'select') return loadVal(cdir, evOf(c, c.evidence));
  if (op === 'pct_of') {
    const [s1, rawPart] = loadVal(cdir, evOf(c, c.evidence));
    if (s1 !== 'ok') return [s1, null];
    const part = Array.isArray(rawPart) ? rawPart.length : rawPart;  // 筛选行集按行数计
    const ev2 = Object.assign({}, c.of || {});
    ev2.aggregate = ev2.aggregate || 'sum';
    const [s2, total] = loadVal(cdir, ev2);
    if (s2 !== 'ok') return ['denominator-' + s2, null];
    if (!num(part) || !num(total) || total === 0) return ['denominator-zero', null];
    return ['ok', part / total * 100];
  }
  if (op === 'delta_pct') {
    const [s1, before] = loadVal(cdir, c.before || {});
    const [s2, after] = loadVal(cdir, c.after || {});
    if (s1 !== 'ok') return ['before-' + s1, null];
    if (s2 !== 'ok') return ['after-' + s2, null];
    if (!num(before) || !num(after)) return ['delta-not-numeric', null];
    if (before === 0) return ['before-zero', null];
    return ['ok', (after - before) / before * 100];
  }
  return loadVal(cdir, evOf(c, c.evidence));
}

function judge(c, cdir) {
  const cid = c.id || '<no-id>';
  const op = c.op;
  if (!OPS.includes(op)) return [cid, 'FAIL', 'unknown-op', null];
  if (op === 'delta_pct') {
    if (!(c.before && c.before.file) || !(c.after && c.after.file)) return [cid, 'FAIL', 'no-evidence', null];
  } else if (op === 'pct_of') {
    if (!(c.evidence && c.evidence.file) || !(c.of && c.of.file)) return [cid, 'FAIL', 'no-evidence', null];
  } else if (!(c.evidence && c.evidence.file)) return [cid, 'FAIL', 'no-evidence', null];

  const [st, val] = compute(c, cdir);
  if (st !== 'ok') return [cid, 'SKIP', st, null];
  const exp = c.expect, tol = c.tol;

  if (op === 'exists') return [cid, 'PASS', 'resolved', val];
  if (op === 'eq') {
    const ok = strictEq(val, exp);
    return [cid, ok ? 'PASS' : 'FAIL', ok ? 'eq-match' : 'eq-mismatch', val];
  }
  if (op === 'gte' || op === 'lte') {
    if (!num(val)) return [cid, 'FAIL', 'not-numeric', val];
    const ok = op === 'gte' ? val >= exp : val <= exp;
    return [cid, ok ? 'PASS' : 'FAIL', op + (ok ? '-ok' : '-violated'), val];
  }
  if (op === 'approx_rel') {
    if (!num(val) || !num(exp) || !tol) return [cid, 'FAIL', 'not-numeric-or-no-tol', val];
    const ok = Math.abs(val - exp) <= Math.abs(exp) * tol;
    return [cid, ok ? 'PASS' : 'FAIL', ok ? 'within-tol' : 'beyond-tol', val];
  }
  if (op === 'sum_eq' || op === 'count_eq' || op === 'count_where') {
    if (!num(val)) return [cid, 'FAIL', 'agg-not-numeric', val];
    const ok = val === exp;
    return [cid, ok ? 'PASS' : 'FAIL', op + (ok ? '-ok' : '-mismatch'), val];
  }
  if (op === 'select') {
    if (typeof exp === 'string') {
      const ok = strictEq(val, exp);
      return [cid, ok ? 'PASS' : 'FAIL', ok ? 'eq-match' : 'eq-mismatch', val];
    }
    if (!num(val) || !num(exp)) return [cid, 'FAIL', 'compare-not-numeric', val];
    const t = tol || 0.001;
    const ok = exp ? Math.abs(val - exp) <= Math.abs(exp) * t : Math.abs(val) <= t;
    return [cid, ok ? 'PASS' : 'FAIL', ok ? 'within-tol' : 'beyond-tol', val];
  }
  if (op === 'pct_of' || op === 'delta_pct') {
    if (!num(val) || !num(exp)) return [cid, 'FAIL', 'compare-not-numeric', val];
    const t = tol || 0.002;
    const ok = exp ? Math.abs(val - exp) <= Math.abs(exp) * t : Math.abs(val) <= t;
    return [cid, ok ? 'PASS' : 'FAIL', ok ? 'within-tol' : 'beyond-tol', val];
  }
  return [cid, 'FAIL', 'unreachable', val];
}

function main() {
  const args = process.argv.slice(2);
  if (args[0] !== 'check' || !args[1]) {
    console.error('用法：node claimgate.js check claims.json [--seal r.json] [--md out.md] [--verbose]');
    process.exit(2);
  }
  const claimsPath = args[1];
  if (!fs.existsSync(claimsPath)) { console.log('[输入错误] claims 文件不存在：' + claimsPath); process.exit(2); }
  let doc;
  try { doc = JSON.parse(fs.readFileSync(claimsPath, 'utf8')); }
  catch (e) { console.log('[输入错误] claims JSON 解析失败：' + e.message); process.exit(2); }
  const claims = doc && doc.claims;
  if (!Array.isArray(claims) || claims.length === 0) { console.log('[输入错误] claims 为空或结构不对'); process.exit(2); }
  const ids = claims.map(c => c.id);
  if (ids.some(x => !x) || new Set(ids).size !== ids.length) { console.log('[输入错误] id 缺失或重复'); process.exit(2); }

  const cdir = path.dirname(path.resolve(claimsPath));
  const verdicts = [], digest = {};
  for (const c of claims) {
    const [cid, v, reason, val] = judge(c, cdir);
    verdicts.push({ id: cid, statement: c.statement || '', verdict: v, reason, recomputed: val === undefined ? null : val, expect: c.expect === undefined ? null : c.expect });
    for (const key of ['evidence', 'of', 'before', 'after']) {
      const ev = c[key];
      if (ev && ev.file) {
        const fp = safePath(cdir, ev.file);
        if (fp && fs.existsSync(fp)) digest[ev.file] = sha256File(fp);
      }
    }
  }

  const overall = verdicts.some(v => v.verdict === 'FAIL') ? 'FAIL'
                : verdicts.some(v => v.verdict === 'SKIP') ? 'SKIP' : 'PASS';
  const counts = { PASS: 0, FAIL: 0, SKIP: 0 };
  verdicts.forEach(v => counts[v.verdict]++);

  console.log(`${VERSION}  ${doc.subject || ''}`);
  console.log(`主张 ${claims.length} 条   总判定 ${overall}`);
  console.log('-'.repeat(96));
  const order = { FAIL: 0, SKIP: 1, PASS: 2 };
  verdicts.slice().sort((a, b) => order[a.verdict] - order[b.verdict]).forEach(v => {
    const rv = typeof v.recomputed === 'number' ? Math.round(v.recomputed * 100) / 100 : v.recomputed;
    console.log(`  ${v.verdict.padEnd(4)} ${String(v.id).padEnd(5)} ${v.reason.padEnd(20)} 复算=${JSON.stringify(rv).padEnd(20)} 声称=${JSON.stringify(v.expect)}`);
  });
  console.log('-'.repeat(96));
  console.log(`  PASS ${counts.PASS} / FAIL ${counts.FAIL} / SKIP ${counts.SKIP}`);

  const mdIdx = args.indexOf('--md');
  if (mdIdx > -1 && args[mdIdx + 1]) {
    const lines = [`# 判定回执：${doc.subject || ''}`, '', `- 工具：${VERSION}`,
                   `- 主张 ${claims.length} 条，总判定 **${overall}**`.replace('条，', ' 条，'), '',
                   '| # | 结论 | 主张 | 复算 | 原因 |', '|---|---|---|---|---|'];
    verdicts.forEach(v => lines.push(`| ${v.id} | ${v.verdict} | ${v.statement} | ${JSON.stringify(v.recomputed)} | ${v.reason} |`));
    fs.writeFileSync(args[mdIdx + 1], lines.join('\n') + '\n');
    console.log('  已写 Markdown：' + args[mdIdx + 1]);
  }

  const sealIdx = args.indexOf('--seal');
  if (sealIdx > -1 && args[sealIdx + 1]) {
    const receipt = { tool: VERSION, claims_file: path.basename(claimsPath),
                      claims_sha256: sha256File(claimsPath), evidence_sha256: digest,
                      verdict: overall, counts, verdicts };
    receipt.receipt_sha256 = 'sha256:' + crypto.createHash('sha256')
      .update(JSON.stringify(receipt)).digest('hex');
    fs.writeFileSync(args[sealIdx + 1], JSON.stringify(receipt, null, 1));
    console.log('  已封条：' + args[sealIdx + 1]);
  }
  process.exit(overall === 'PASS' ? 0 : overall === 'FAIL' ? 1 : 3);
}

main();
