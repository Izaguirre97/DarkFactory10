// walk.js : screens of a running page for a blind user walk. Input JSON on stdin:
// {url, actions:[{fill:{selector,value}}|{click:SEL}|{select:{selector,value}}|{wait:MS|SEL}], ready?:SEL, out, max?:12, depth2?:3}
// Captures: before the entry actions, the opened page, every view one click away (links, tabs, buttons in nav),
// the first item of each such view one click further (depth2 views), a search box filled with a word taken from the page,
// and the opened page at 375 px. Prints one JSON line per screen {file,label,text}.
// Split (MODELO_V12 R-06): with "part" the run does one piece, so that each is a take of the machine lock of a minute at
// most: "list" prints {"targets": K} (the views one click away), "before", "first", "t<i>" (the view i and its item),
// "search", "phone"; "n" numbers its screens. The job is read from the file named as the first argument, else stdin.
const { chromium } = require('playwright'); const fs = require('fs');
const job = JSON.parse(fs.readFileSync(process.argv[2] || 0, 'utf8'));
const want = p => !job.part || job.part === p;
const MAX = job.max || 12, D2 = job.depth2 === undefined ? 3 : job.depth2;
const SEL = 'nav a, nav button, header a, header button, [role=tab], [role=navigation] a, a[href^="#"], main a[href], aside a';
const out = [];
(async () => {
  fs.mkdirSync(job.out, { recursive: true });
  const browser = await chromium.launch(); let n = job.n || 1;
  const lab = s => String(n++).padStart(2, '0') + ' ' + s;
  const run = async (page, acts) => { for (const a of acts || []) {
    if (a.fill) await page.fill(a.fill.selector, a.fill.value);
    else if (a.click) await page.click(a.click, { timeout: 5000 });
    else if (a.select) await page.selectOption(a.select.selector, a.select.value);
    else if (a.wait !== undefined) { if (typeof a.wait === 'number') await page.waitForTimeout(a.wait); else await page.waitForSelector(a.wait, { state: 'visible', timeout: 15000 }); } } };
  const open = async (w, enter) => { const page = await browser.newPage({ viewport: { width: w, height: 900 } });
    await page.goto(job.url, { waitUntil: 'load', timeout: 20000 }); await page.waitForTimeout(300);
    if (enter) { await run(page, job.actions); if (job.ready) await page.waitForSelector(job.ready, { state: 'visible', timeout: 15000 }).catch(() => {});
      await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(700); }
    return page; };
  const text = p => p.evaluate(() => document.body.innerText.replace(/\d\d:\d\d(:\d\d)?/g, ''));
  const cap = async (page, label, h) => { const f = `${job.out}/${lab(label)}.png`;
    await page.screenshot({ path: f, fullPage: true }); const t = (await text(page)).slice(0, 6000);
    out.push({ file: f, label, text: t }); };
  const mark = p => p.evaluate(([S, M]) => { const seen = new Set(), r = [];
    for (const e of document.querySelectorAll(S)) { const b = e.getBoundingClientRect(); const t = (e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ');
      if (!t || !b.width || !b.height || seen.has(t) || t.length > 48) continue; seen.add(t); e.setAttribute('data-walk', String(r.length)); r.push(t); if (r.length >= M) break; }
    return r; }, [SEL, MAX]);
  let page;
  if (want('before')) { page = await open(1280, false); await cap(page, 'before entering, 1280 px'); await page.close(); }
  page = await open(1280, true); if (want('first')) await cap(page, 'first screen after entering (whole page), 1280 px');
  const seen = new Set([await text(page)]);
  const targets = await mark(page);
  if (job.part === 'list') { await browser.close(); console.log(JSON.stringify({ targets: targets.length })); return; }
  let d2 = job.part ? 0 : 0;
  for (let i = 0; i < targets.length; i++) {
    if (!want('t' + i)) continue;
    const p2 = await open(1280, true); await mark(p2);
    try { await p2.click(`[data-walk="${i}"]`, { timeout: 3000 }); await p2.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {}); await p2.waitForTimeout(900);
      const t = await text(p2); if (seen.has(t)) { await p2.close(); continue; } seen.add(t);
      const name = targets[i].replace(/[^\w .,'-]/g, '').slice(0, 40);
      await cap(p2, `after clicking '${name}' on the first screen, 1280 px`);
      if (d2 < D2) { // one item further: the first link of the view that the first screen did not have
        const before = new Set(targets);
        const nxt = await p2.evaluate(([S, B]) => { for (const e of document.querySelectorAll('main a[href], table a, li a, [role=row] a, a[href^="#"]')) {
          const b = e.getBoundingClientRect(); const t = (e.innerText || '').trim().replace(/\s+/g, ' ');
          if (!t || !b.width || !b.height || B.includes(t) || t.length > 48) continue; e.setAttribute('data-walk2', '1'); return t; } return null; }, [SEL, [...before]]);
        if (nxt) { await p2.click('[data-walk2="1"]', { timeout: 3000 }).catch(() => {}); await p2.waitForLoadState('networkidle', { timeout: 8000 }).catch(() => {}); await p2.waitForTimeout(800);
          const t2 = await text(p2); if (!seen.has(t2)) { seen.add(t2); d2++; await cap(p2, `then clicking '${nxt.replace(/[^\w .,'-]/g, '').slice(0, 40)}' in that view, 1280 px`); } } }
    } catch (e) { }
    await p2.close();
  }
  const s = want('search') ? await page.$('input[type=search]:visible, input[placeholder*="earch" i]:visible') : null;
  if (s) { const w = await page.evaluate(() => { const m = document.body.innerText.match(/\b[a-z][a-z0-9_-]{3,}\b/g) || []; const c = m.filter(x => /\d/.test(x)); return (c[0] || m[0] || 'a').slice(0, 5); });
    await s.fill(w); await page.waitForTimeout(800); await cap(page, `typing '${w}' in the page's search box, 1280 px`); }
  await page.close();
  if (want('phone')) { page = await open(375, true); await cap(page, 'first screen after entering on a phone, 375 px'); }
  await browser.close();
  for (const o of out) console.log(JSON.stringify(o));
})().catch(e => { console.error(String(e)); process.exit(2); });
