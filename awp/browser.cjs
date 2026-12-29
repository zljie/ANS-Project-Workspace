// Recipes describe actions, never arbitrary evaluation or shell commands.
'use strict';
const fs = require('node:fs');
const {resolve, sep} = require('node:path');
const {pathToFileURL, fileURLToPath} = require('node:url');
const {createHash} = require('node:crypto');
const {chromium} = require(process.argv[2]);
const plan = JSON.parse(fs.readFileSync(0, 'utf8'));
const host = resolve('code') + sep;
const result = {browser:null, observations:[], errors:[]};
const hash = value => createHash('sha256').update(value).digest('hex');
const fail = message => { throw new Error(message); };
function local(url) {
  if (url.startsWith('data:') || url === 'about:blank') return true;
  try { return url.startsWith('file:') && fileURLToPath(url).startsWith(host); }
  catch { return false; }
}
async function capture(page, name) {
  const layout = await page.evaluate(() => {
    const rect = document.body.getBoundingClientRect();
    return {width:innerWidth, height:innerHeight, scroll:document.documentElement.scrollWidth,
      rendered:rect.width>0 && rect.height>0};
  });
  if (!layout.rendered || layout.scroll > layout.width + 1) fail('empty or horizontally overflowing view');
  const file = name + '.png';
  const bytes = await page.screenshot({animations:'disabled', path:file});
  return {file, hash:hash(bytes), ...layout};
}
async function observe(page, step) {
  const el = page.locator('css=' + step.expect);
  await el.waitFor({state:'visible'});
  const value = step.attribute ? await el.getAttribute(step.attribute) : (await el.innerText()).trim();
  if (typeof value !== 'string' ||
      (step.contains !== undefined ? !value.includes(step.contains) : value !== step.equals))
    throw Object.assign(new Error('assertion mismatch'), {observed: typeof value === 'string' ?
      value.slice(0,120) : '[missing]'});
  const visible = await el.evaluate(e=>{
    const r=e.getBoundingClientRect(), style=getComputedStyle(e);
    const x=Math.max(0,r.x)+Math.min(innerWidth-Math.max(0,r.x),r.width)/2;
    const y=Math.max(0,r.y)+Math.min(innerHeight-Math.max(0,r.y),r.height)/2;
    return style.visibility==='visible' && Number(style.opacity)>0 &&
      r.left>=-1 && r.right<=innerWidth+1 && r.bottom>0 && r.top<innerHeight &&
      e.contains(document.elementFromPoint(x,y));
  });
  if (!visible && !step.attribute) fail('asserted text hidden or occluded');
  const text = plan.observe && !step.attribute && value.length <= 300 ? value : undefined;
  return {hash:hash(value), visible, text};
}
async function replay(browser, flow, viewport, mobile) {
  const context = await browser.newContext({
    viewport, hasTouch:mobile, deviceScaleFactor:1, offline:true, serviceWorkers:'block',
    locale:'zh-CN', timezoneId:'UTC', reducedMotion:'reduce', acceptDownloads:false
  });
  let page;
  const prefix = String(result.observations.length);
  const row = {id:flow.id, ...viewport, actions:0, assertions:[], complete:false};
  result.observations.push(row);
  let index = -1;
  const bad = (reason,observed) => result.errors.push({id:flow.id,index,reason,...viewport,observed});
  try {
    await context.route('**/*', route=>{
      if (local(route.request().url())) return route.continue();
      bad('non-local request'); return route.abort();
    });
    const url = pathToFileURL(resolve('code',plan.entry));
    url.search = new URLSearchParams(flow.query).toString();
    async function openEntry() {
      const tab = await context.newPage();
      tab.setDefaultTimeout(2800);
      tab.on('console', m=>{if(m.type()==='error')bad('console error')});
      tab.on('pageerror', ()=>bad('page error'));
      tab.on('request', r=>{if(!local(r.url()))bad('unexpected request')});
      tab.on('popup', popup=>{bad('popup'); popup.close().catch(()=>{})});
      tab.on('download', ()=>bad('download'));
      tab.on('websocket', ()=>bad('websocket'));
      tab.on('dialog', d=>{bad('unexpected dialog');d.dismiss().catch(()=>{})});
      await tab.goto(url.href,{waitUntil:'load'});
      return tab;
    }
    page = await openEntry();
    row.before = await capture(page,prefix+'-before');
    const originals = new Map();
    for (const step of flow.steps) {
      if (!step.expect) continue;
      const key = JSON.stringify([step.expect, step.attribute || '']);
      if (originals.has(key)) continue;
      const el = page.locator('css=' + step.expect);
      originals.set(key, (await el.count()) === 1 && await el.isVisible() ?
        (step.attribute ? await el.getAttribute(step.attribute) : (await el.innerText()).trim()) : null);
    }
    let changed = false;
    for (const step of flow.steps) {
      index++;
      if (step.expect) {
        const observation=await observe(page,step);
        const original = originals.get(JSON.stringify([step.expect, step.attribute || '']));
        if (row.actions && (original === null || hash(original)!==observation.hash)) changed = true;
        row.assertions.push({index, ...observation});
      } else {
        if (step.key) await page.keyboard.press(step.key);
        if (step.reload) await page.reload({waitUntil:'load'});
        if (step.reopen) {
          // Same browser profile, new top-level browsing context. Tab-only storage must disappear.
          await page.close();
          page = await openEntry();
        }
        if (step.click) {
          const btn = page.locator('css=' + step.click);
          if (mobile) {
            const box = await btn.boundingBox();
            if (!box || box.width<40 || box.height<40) fail('touch target below 40px');
            await btn.tap();
          } else await btn.click();
        }
        row.actions++;
      }
      if (!local(page.url())) fail('navigation outside checkout');
    }
    row.after = await capture(page,prefix+'-after');
    if (!changed || row.before.hash === row.after.hash) fail('no rendered change');
    row.complete = true;
  } catch (e) {
    const safe = ['no rendered change','assertion mismatch','touch target below 40px',
      'empty or horizontally overflowing view','navigation outside checkout','asserted text hidden or occluded'];
    bad(safe.includes(e.message) ? e.message : 'browser action failed or timed out',e.observed);
  } finally { await context.close(); }
}
(async()=>{
  const browser = await chromium.launch({headless:true});
  const timer=setTimeout(()=>browser.close().catch(()=>{}),70000);
  try {
    result.browser=browser.version();
    for(const flow of plan.journeys)
      for(const [width,height] of [[1440,900],[390,844]])
        await replay(browser,flow,{width,height},width===390);
  } finally {clearTimeout(timer);await browser.close()}
  process.stdout.write(JSON.stringify(result));
})().catch(()=>{process.stderr.write('isolated browser execution unavailable');process.exitCode=1});
