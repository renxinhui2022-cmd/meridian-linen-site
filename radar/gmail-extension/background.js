const API = 'http://127.0.0.1:8778';
const ALARM = 'buyer-mailer-poll';
let polling = false;

async function request(path, body) {
  const response = await fetch(API + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + response.status));
  return data;
}

async function queuePendingReport(result) {
  const saved = (await chrome.storage.local.get('pendingMailReports')).pendingMailReports || [];
  if (!saved.some(x => x.id === result.id && x.outcome === result.outcome)) saved.push(result);
  await chrome.storage.local.set({pendingMailReports: saved});
}

async function flushReports() {
  const saved = (await chrome.storage.local.get('pendingMailReports')).pendingMailReports || [];
  if (!saved.length) return;
  await request('/api/mail/result', saved[0]);
  await chrome.storage.local.set({pendingMailReports: saved.slice(1)});
}

async function activeJob() {
  return (await chrome.storage.session.get('activeMailTab')).activeMailTab || null;
}

async function closeJob(tabId) {
  try { await chrome.tabs.remove(tabId); } catch (_) {}
  try {
    await chrome.storage.session.remove('mail_' + tabId);
    await chrome.storage.session.remove('activeMailTab');
  } catch (_) {}
}

async function finishSend(tabId, result) {
  try { await request('/api/mail/result', result); }
  catch (_) { await queuePendingReport(result); }
  await closeJob(tabId);
}

async function finishRead(tabId, result) {
  try { await request('/api/mail/replies/read_result', result); } catch (_) {}
  await closeJob(tabId);
}

async function createJob(url, item, kind, extra = {}) {
  if (await activeJob()) return null;
  const tab = await chrome.tabs.create({url, active: false});
  const job = {item, kind, stage: 'loading', started: Date.now(), ...extra};
  await chrome.storage.session.set({['mail_' + tab.id]: job, activeMailTab: {tabId: tab.id, kind, started: job.started}});
  setTimeout(() => expireJob(tab.id), 120000);
  return tab;
}

async function expireJob(tabId) {
  const key = 'mail_' + tabId;
  const job = (await chrome.storage.session.get(key))[key];
  if (!job) return;
  if (job.kind === 'send') {
    const clicked = job.stage === 'clicked';
    await finishSend(tabId, {id: job.item.id, outcome: clicked ? 'uncertain' : 'failed',
      error: clicked ? '点击发送后结果超时，请到 Gmail 已发送中核验；系统已暂停。' : 'Gmail 页面或写信窗口加载超时，未确认执行发送。'});
  } else if (job.kind === 'read_thread') {
    await finishRead(tabId, {id: job.item.id, full_text: '', error: '会话正文读取超时，将使用收件箱摘要兜底。'});
  } else {
    await closeJob(tabId);
  }
}

async function scanInboxIfDue() {
  const stored = await chrome.storage.local.get('lastInboxScan');
  if (Date.now() - (stored.lastInboxScan || 0) < 5 * 60 * 1000) return false;
  const data = await request('/api/mail/replies/watchlist');
  await chrome.storage.local.set({lastInboxScan: Date.now()});
  if (!data.monitor || !data.emails?.length) return false;
  const tab = await createJob('https://mail.google.com/mail/#inbox', null, 'inbox_scan', {watchlist: data.emails});
  return !!tab;
}

async function readNextReply() {
  const data = await request('/api/mail/replies/next_read', {});
  if (!data.item) return false;
  const tab = await createJob(data.item.thread_url, data.item, 'read_thread');
  return !!tab;
}

async function sendNext() {
  const data = await request('/api/mail/next', {});
  if (!data.send) return false;
  const item = data.item;
  const url = item.kind === 'followup' && item.thread_url ? item.thread_url :
    'https://mail.google.com/mail/?view=cm&fs=1&to=' + encodeURIComponent(item.to) +
    '&su=' + encodeURIComponent(item.subject) + '&body=' + encodeURIComponent(item.body);
  const tab = await createJob(url, item, 'send');
  return !!tab;
}

async function poll() {
  if (polling) return;
  polling = true;
  try {
    const active = await activeJob();
    if (active) {
      if (Date.now() - active.started > 180000) await expireJob(active.tabId);
      return;
    }
    await flushReports();
    if (await scanInboxIfDue()) return;
    if (await readNextReply()) return;
    await sendNext();
  } catch (_) {
    // 服务或网络暂不可用时下一轮继续；扩展不会绕过本机服务自行发送。
  } finally {
    polling = false;
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await chrome.alarms.create(ALARM, {periodInMinutes: 0.5});
  setTimeout(poll, 3000);
});
chrome.runtime.onStartup.addListener(async () => {
  await chrome.alarms.create(ALARM, {periodInMinutes: 0.5});
  setTimeout(poll, 5000);
});
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === ALARM) poll(); });
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  const tabId = sender.tab?.id;
  if (msg.type === 'GMAIL_GET_JOB') {
    if (!tabId) { sendResponse({job: null}); return false; }
    chrome.storage.session.get('mail_' + tabId).then(data => sendResponse({job: data['mail_' + tabId] || null}));
    return true;
  }
  if (msg.type === 'GMAIL_PROGRESS') {
    if (!tabId) { sendResponse({ok: false}); return false; }
    const key = 'mail_' + tabId;
    chrome.storage.session.get(key).then(async data => {
      const job = data[key];
      if (job) { job.stage = msg.stage || job.stage; await chrome.storage.session.set({[key]: job}); }
      sendResponse({ok: true});
    });
    return true;
  }
  if (msg.type === 'GMAIL_RESULT') {
    if (!tabId) { sendResponse({ok: false}); return false; }
    chrome.storage.session.get('mail_' + tabId).then(async data => {
      const job = data['mail_' + tabId];
      if (!job || job.kind !== 'send') { sendResponse({ok: false, ignored: true}); return; }
      await finishSend(tabId, {id: job.item.id, outcome: msg.outcome, error: msg.error || ''});
      sendResponse({ok: true});
    });
    return true;
  }
  if (msg.type === 'GMAIL_INBOX_RESULTS') {
    if (!tabId) { sendResponse({ok: false}); return false; }
    request('/api/mail/replies/ingest', {replies: msg.replies || []}).catch(() => ({})).then(async () => {
      await closeJob(tabId); sendResponse({ok: true});
    });
    return true;
  }
  if (msg.type === 'GMAIL_THREAD_RESULT') {
    if (!tabId) { sendResponse({ok: false}); return false; }
    chrome.storage.session.get('mail_' + tabId).then(async data => {
      const job = data['mail_' + tabId];
      if (!job || job.kind !== 'read_thread') { sendResponse({ok: false, ignored: true}); return; }
      await finishRead(tabId, {id: job.item.id, full_text: msg.full_text || '', error: msg.error || ''});
      sendResponse({ok: true});
    });
    return true;
  }
  if (msg.type === 'MAILER_RUN_NOW') {
    chrome.storage.local.set({lastInboxScan: 0}).then(poll).then(() => sendResponse({ok: true}));
    return true;
  }
});
