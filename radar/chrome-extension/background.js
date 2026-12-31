const ENDPOINT = 'http://127.0.0.1:8777/api/browser_ingest';
const ALARM = 'buyer-radar-tick';
const INTERVAL_MINUTES = 3;

const QUERIES = [
  {cat:'laundry_rental', q:'hotel linen rental industrial laundry', hl:'en'},
  {cat:'film_wholesale', q:'Autofolien Großhandel Händler', hl:'de'},
  {cat:'hotel_supply', q:'Hoteltextilien Bettwäsche Großhandel Lieferant', hl:'de'},
  {cat:'boiler_distribution', q:'industrial boiler distributor supplier', hl:'en'},
  {cat:'laundry_rental', q:'Mietwäsche Hotel Textilservice', hl:'de'},
  {cat:'film_wholesale', q:'Car Wrapping Folien Großhandel', hl:'de'},
  {cat:'hotel_supply', q:'hotel linen wholesale distributor', hl:'en'},
  {cat:'boiler_distribution', q:'дистрибьютор промышленных котлов', hl:'ru'},
  {cat:'laundry_rental', q:'location linge hôtel blanchisserie industrielle', hl:'fr'},
  {cat:'film_wholesale', q:'window film wholesale distributor', hl:'en'},
  {cat:'hotel_supply', q:'fournisseur linge hôtel grossiste', hl:'fr'},
  {cat:'boiler_distribution', q:'Industriekessel Händler Lieferant', hl:'de'},
  {cat:'laundry_rental', q:'noleggio biancheria alberghi lavanderia industriale', hl:'it'},
  {cat:'film_wholesale', q:'PPF film wholesale distributor', hl:'en'},
  {cat:'hotel_supply', q:'fornitore biancheria alberghiera ingrosso', hl:'it'},
  {cat:'boiler_distribution', q:'chaudière industrielle distributeur', hl:'fr'},
  {cat:'laundry_rental', q:'alquiler ropa hotel lavandería industrial', hl:'es'},
  {cat:'film_wholesale', q:'film solaire automobile grossiste distributeur', hl:'fr'},
  {cat:'hotel_supply', q:'proveedor ropa cama hoteles mayorista', hl:'es'},
  {cat:'boiler_distribution', q:'calderas industriales distribuidor proveedor', hl:'es'},
  {cat:'laundry_rental', q:'аренда белья для гостиниц прачечная', hl:'ru'},
  {cat:'film_wholesale', q:'оптовая продажа тонировочной пленки дистрибьютор', hl:'ru'},
  {cat:'hotel_supply', q:'поставщик гостиничного текстиля оптом', hl:'ru'},
  {cat:'boiler_distribution', q:'промышленные котлы дилер поставщик Казахстан', hl:'ru'},
  {cat:'laundry_rental', q:'hotel textile rental service UK linen', hl:'en'},
  {cat:'film_wholesale', q:'building window film distributor wholesale', hl:'en'},
  {cat:'hotel_supply', q:'Hotelbedarf Großhandel Bettwäsche Handtücher', hl:'de'},
  {cat:'boiler_distribution', q:'steam boiler dealer industrial heating supplier', hl:'en'},
  {cat:'laundry_rental', q:'linge hôtel location blanchisserie location linge', hl:'fr'},
  {cat:'film_wholesale', q:'pellicole oscuranti auto ingrosso distributore', hl:'it'},
  {cat:'hotel_supply', q:'grossiste linge de lit hôtellerie fournisseur', hl:'fr'},
  {cat:'boiler_distribution', q:'промышленные котлы поставщик Узбекистан', hl:'ru'}
];

const DEFAULTS = {
  enabled: true, index: 0, current: '', inFlight: 0, pausedUntil: 0,
  queries: 0, inserted: 0, rejected: 0, duplicates: 0,
  message: '插件已就绪，将每 3 分钟自动搜索。', pending: []
};
async function state() { return {...DEFAULTS, ...(await chrome.storage.local.get('radarState')).radarState}; }
async function save(s) { await chrome.storage.local.set({radarState: s}); }
function sleep(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

async function postPayload(payload) {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 15000);
      const response = await fetch(ENDPOINT, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload), signal: controller.signal
      });
      clearTimeout(timer);
      if (!response.ok) throw new Error('HTTP ' + response.status);
      return await response.json();
    } catch (e) {
      if (attempt) throw e;
      await sleep(1200);
    }
  }
}

async function finish(tabId, patch = {}) {
  try { await chrome.tabs.remove(tabId); } catch (_) {}
  try { await chrome.storage.session.remove('job_' + tabId); } catch (_) {}
  const s = await state();
  Object.assign(s, patch, {inFlight: 0});
  await save(s);
}

async function handleResults(msg, sender) {
  const tabId = sender.tab?.id;
  if (!tabId) return {ok: false};
  const job = (await chrome.storage.session.get('job_' + tabId))['job_' + tabId];
  if (!job) return {ok: false, ignored: true}; // 用户手动搜索时不处理、不关标签页
  const norm = x => (x || '').trim().replace(/\s+/g, ' ').toLowerCase();
  if (norm(msg.actualQuery) !== norm(job.q)) {
    await finish(tabId, {message: '结果页关键词不一致，已丢弃，防止旧页污染。'});
    return {ok: false, stale: true};
  }
  if (msg.captcha) {
    await finish(tabId, {pausedUntil: Date.now() + 60 * 60 * 1000,
      message: '谷歌出现人机验证，已自动休息 60 分钟，不继续请求。'});
    return {ok: false, captcha: true};
  }
  const payload = {cat: job.cat, query: job.q, searchUrl: msg.pageUrl, results: msg.results || []};
  try {
    const result = await postPayload(payload);
    const s = await state();
    s.queries += 1;
    s.inserted += result.inserted || 0;
    s.rejected += result.rejected || 0;
    s.duplicates += result.duplicate || 0;
    s.message = `上次：新增 ${result.inserted || 0}，重复 ${result.duplicate || 0}，过滤 ${result.rejected || 0}。`;
    s.pending = (s.pending || []).slice(-10);
    await save(s);
    await finish(tabId);
    return {ok: true, result};
  } catch (e) {
    const s = await state();
    s.pending = [...(s.pending || []), payload].slice(-12);
    s.message = '本地雷达暂未响应，结果已暂存，下次自动重试。';
    await save(s);
    await finish(tabId);
    return {ok: false, savedLocally: true};
  }
}

async function flushPending() {
  const s = await state();
  if (!s.pending?.length) return;
  const payload = s.pending[0];
  try {
    const result = await postPayload(payload);
    const fresh = await state();
    fresh.pending = (fresh.pending || []).slice(1);
    fresh.queries += 1;
    fresh.inserted += result.inserted || 0;
    fresh.rejected += result.rejected || 0;
    fresh.duplicates += result.duplicate || 0;
    fresh.message = '已补交上次暂存结果。';
    await save(fresh);
  } catch (_) {}
}

async function runNext() {
  let s = await state();
  if (!s.enabled || s.pausedUntil > Date.now()) return {ok: false, paused: true};
  if (s.inFlight && Date.now() - s.inFlight < 90000) return {ok: false, busy: true};
  await flushPending();
  s = await state();
  const job = QUERIES[s.index % QUERIES.length];
  s.index = (s.index + 1) % QUERIES.length;
  s.current = job.q;
  s.inFlight = Date.now();
  s.message = '后台搜索中：' + job.q;
  await save(s);
  const url = 'https://www.google.com/search?q=' + encodeURIComponent(job.q) + '&num=10&hl=' + job.hl;
  try {
    const tab = await chrome.tabs.create({url, active: false});
    await chrome.storage.session.set({['job_' + tab.id]: job});
    setTimeout(async () => {
      const current = (await chrome.storage.session.get('job_' + tab.id))['job_' + tab.id];
      if (current) await finish(tab.id, {message: '本次页面加载超时，已跳过，不影响下一轮。'});
    }, 60000);
    return {ok: true, query: job.q};
  } catch (e) {
    await save({...s, inFlight: 0, message: '无法创建搜索标签页：' + e.message});
    return {ok: false, error: e.message};
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await chrome.alarms.create(ALARM, {periodInMinutes: INTERVAL_MINUTES});
  const s = await state();
  if (!s.current) await save(s);
  setTimeout(runNext, 4000);
});
chrome.runtime.onStartup.addListener(async () => {
  await chrome.alarms.create(ALARM, {periodInMinutes: INTERVAL_MINUTES});
});
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === ALARM) runNext(); });
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === 'RADAR_RESULTS') { handleResults(msg, sender).then(sendResponse); return true; }
  if (msg.type === 'RADAR_STATUS') { state().then(sendResponse); return true; }
  if (msg.type === 'RADAR_TOGGLE') {
    state().then(async s => {
      s.enabled = !s.enabled;
      if (s.enabled) s.pausedUntil = 0;
      s.message = s.enabled ? '已开启自动采集。' : '已暂停，不会继续创建搜索标签页。';
      await save(s); sendResponse(s);
    });
    return true;
  }
  if (msg.type === 'RADAR_RUN_NOW') { runNext().then(sendResponse); return true; }
});
