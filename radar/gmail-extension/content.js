(() => {
  if (window.__buyerMailerLoaded) return;
  window.__buyerMailerLoaded = true;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const normalized = value => (value || '').replace(/\s+/g, ' ').trim();
  const sendMessage = msg => new Promise(resolve => chrome.runtime.sendMessage(msg, resolve));
  const progress = stage => sendMessage({type: 'GMAIL_PROGRESS', stage});
  const result = (outcome, error = '') => sendMessage({type: 'GMAIL_RESULT', outcome, error});
  const getJob = async () => (await sendMessage({type: 'GMAIL_GET_JOB'}))?.job || null;

  function bodyEditor() {
    return document.querySelector('div[aria-label="Message Body"][contenteditable="true"],div[aria-label="邮件正文"][contenteditable="true"],div[contenteditable="true"][aria-label*="Body"],div[g_editable="true"][role="textbox"]');
  }
  function composeRoot(editor) {
    return editor?.closest('div[role="dialog"]') || editor?.closest('div[role="main"]') || document;
  }
  function setNativeValue(element, value) {
    const prototype = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(prototype, 'value')?.set;
    if (setter) setter.call(element, value); else element.value = value;
    element.dispatchEvent(new Event('input', {bubbles: true}));
    element.dispatchEvent(new Event('change', {bubbles: true}));
  }
  function recipientPresent(root, expected) {
    const target = expected.trim().toLowerCase();
    const chipEmails = [...root.querySelectorAll('[email]')].map(el => (el.getAttribute('email') || '').toLowerCase());
    if (chipEmails.includes(target)) return true;
    const fields = [...root.querySelectorAll('textarea[name="to"],input[name="to"]')];
    if (fields.some(el => (el.value || '').toLowerCase().includes(target))) return true;
    return (root.innerText || '').toLowerCase().includes(target);
  }
  function findSendButton(root) {
    return [...root.querySelectorAll('div[role="button"],button')].find(el => {
      const label = [el.innerText, el.getAttribute('aria-label'), el.getAttribute('data-tooltip')].filter(Boolean).join(' ').trim();
      return /(^|\s)(Send|发送|Envoyer|Senden|Отправить|Enviar|Invia)(\s|$)/i.test(label) && !/schedule|预约|预定|geplant|programmer/i.test(label);
    });
  }

  function findReplyButton() {
    return [...document.querySelectorAll('div[role="button"],span[role="link"],button')].filter(el => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return false;
      const label = [el.innerText, el.getAttribute('aria-label'), el.getAttribute('data-tooltip')].filter(Boolean).join(' ').trim();
      return /^(Reply|回复|Répondre|Antworten|Ответить|Responder|Rispondi)$/i.test(label);
    }).at(-1) || null;
  }

  async function composeAndSend(job) {
    const item = job.item;
    let editor = null;
    for (let i = 0; i < 90; i++) {
      editor = bodyEditor();
      if (editor) break;
      if (/accounts\.google\.com/.test(location.href) || /sign in|登录/i.test(document.body?.innerText?.slice(0, 1500) || '')) {
        await result('failed', 'Gmail 需要重新登录，未发送；自动发送已暂停。');
        return;
      }
      await sleep(1000);
    }
    if (!editor) { await result('failed', '没有找到 Gmail 写信窗口，未点击发送。'); return; }
    await progress('compose_found');
    const root = composeRoot(editor);
    const subjectField = root.querySelector('input[name="subjectbox"]') || document.querySelector('input[name="subjectbox"]');
    if (subjectField && subjectField.value !== item.subject) setNativeValue(subjectField, item.subject);
    if (!recipientPresent(root, item.to)) {
      const toField = root.querySelector('textarea[name="to"],input[name="to"]');
      if (toField) {
        setNativeValue(toField, item.to);
        toField.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', bubbles: true}));
        toField.blur();
        await sleep(800);
      }
    }
    if (!recipientPresent(root, item.to)) { await result('failed', '收件人校验失败，未发送：' + item.to); return; }
    if ((editor.innerText || '').trim() !== item.body.trim()) {
      editor.focus();
      document.execCommand('selectAll', false, null);
      document.execCommand('insertText', false, item.body);
      await sleep(500);
    }
    if (!subjectField || subjectField.value.trim() !== item.subject.trim()) { await result('failed', '邮件主题校验失败，未发送。'); return; }
    if (!(editor.innerText || '').includes(item.body.trim().slice(0, Math.min(60, item.body.trim().length)))) { await result('failed', '邮件正文校验失败，未发送。'); return; }
    const sendButton = findSendButton(root) || findSendButton(document);
    if (!sendButton) { await result('failed', '没有找到 Gmail 发送按钮，未发送。'); return; }
    await progress('clicked');
    sendButton.click();
    for (let i = 0; i < 40; i++) {
      await sleep(750);
      if (!document.contains(editor) || !editor.isConnected) { await result('sent'); return; }
      const text = document.body?.innerText || '';
      if (/Message sent|邮件已发送|已发送邮件|Message envoyé|Nachricht gesendet|Сообщение отправлено|Mensaje enviado|Messaggio inviato/i.test(text)) { await result('sent'); return; }
      if (/error.*send|couldn't send|无法发送|发送失败|not sent/i.test(text)) { await result('uncertain', 'Gmail 提示发送异常，请到已发送中核验；系统已暂停。'); return; }
    }
    await result('uncertain', '已点击发送，但 Gmail 未返回明确成功状态；请到已发送中核验。');
  }

  async function replyInThread(job) {
    const item = job.item;
    for (let i = 0; i < 90; i++) {
      if (document.querySelector('.a3s')) break;
      if (/accounts\.google\.com/.test(location.href)) { await result('failed', 'Gmail 需要重新登录，原会话回复未发送。'); return; }
      await sleep(1000);
    }
    const replyButton = findReplyButton();
    if (!replyButton) { await result('failed', '没有找到原会话“回复”按钮，未发送，已暂停以避免改发新邮件。'); return; }
    replyButton.click();
    let editor = null;
    for (let i = 0; i < 30; i++) {
      editor = bodyEditor();
      if (editor) break;
      await sleep(700);
    }
    if (!editor) { await result('failed', '原会话回复编辑器未打开，未发送。'); return; }
    await progress('compose_found');
    const root = editor.closest('.adn.ads,.adn') || composeRoot(editor);
    if (!recipientPresent(root, item.to)) { await result('failed', '原会话回复收件人校验失败，未发送：' + item.to); return; }
    editor.focus();
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(editor);
    selection.removeAllRanges();
    selection.addRange(range);
    document.execCommand('insertText', false, item.body);
    await sleep(400);
    const expected = normalized(item.body).slice(0, 80);
    if (!normalized(editor.innerText || editor.textContent).includes(expected)) {
      editor.innerText = item.body;
      editor.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: item.body}));
      await sleep(400);
    }
    if (!normalized(editor.innerText || editor.textContent).includes(expected)) {
      await result('failed', '原会话回复正文校验失败，未发送。编辑器内容：' + (editor.innerText || editor.textContent || '').slice(0, 180)); return;
    }
    const sendButton = findSendButton(root) || findSendButton(document);
    if (!sendButton) { await result('failed', '没有找到原会话发送按钮，未发送。'); return; }
    await progress('clicked');
    sendButton.click();
    for (let i = 0; i < 40; i++) {
      await sleep(750);
      if (!document.contains(editor) || !editor.isConnected) { await result('sent'); return; }
      const text = document.body?.innerText || '';
      if (/Message sent|邮件已发送|已发送邮件|Message envoyé|Nachricht gesendet|Сообщение отправлено|Mensaje enviado|Messaggio inviato/i.test(text)) { await result('sent'); return; }
      if (/error.*send|couldn't send|无法发送|发送失败|not sent/i.test(text)) { await result('uncertain', '原会话回复结果异常，请到 Gmail 已发送中核验。'); return; }
    }
    await result('uncertain', '已点击原会话发送，但未获得明确成功状态，请核验。');
  }

  async function scanInbox(job) {
    const watch = new Set((job.watchlist || []).map(x => x.toLowerCase()));
    let rows = [];
    for (let i = 0; i < 75; i++) {
      rows = [...document.querySelectorAll('tr.zA')];
      if (rows.length) break;
      await sleep(1000);
    }
    await sleep(1200);
    rows = [...document.querySelectorAll('tr.zA')];
    const replies = [];
    for (const row of rows) {
      const emails = [...row.querySelectorAll('[email]')].map(el => (el.getAttribute('email') || '').trim().toLowerCase()).filter(Boolean);
      const bounceSender = emails.find(value => value.startsWith('mailer-daemon@') || value.startsWith('postmaster@'));
      const email = emails.find(value => watch.has(value)) || bounceSender;
      if (!email) continue;
      const rowText = (row.innerText || row.textContent || '').trim();
      const subject = (row.querySelector('.y6')?.innerText || row.querySelector('.bog')?.innerText || row.querySelector('.bog')?.textContent || '').trim();
      const snippet = (row.querySelector('.y2')?.innerText || rowText).trim().slice(0, 2000);
      const threadId = row.getAttribute('data-legacy-thread-id') || row.querySelector('[data-legacy-thread-id]')?.getAttribute('data-legacy-thread-id') || '';
      const href = row.querySelector('a[href*="#"]')?.href || '';
      const threadUrl = threadId ? `https://mail.google.com/mail/u/0/#inbox/${threadId}` : href;
      const receivedAt = row.querySelector('.xY span[title]')?.getAttribute('title') || row.querySelector('.xY')?.innerText || '';
      replies.push({email, subject, snippet, thread_id: threadId, thread_url: threadUrl, received_at: receivedAt});
    }
    await sendMessage({type: 'GMAIL_INBOX_RESULTS', replies});
  }

  function cleanMessageText(body) {
    const clone = body.cloneNode(true);
    clone.querySelectorAll('.gmail_quote,blockquote,.yj6qo,.adL').forEach(el => el.remove());
    return (clone.innerText || clone.textContent || '').trim();
  }

  async function readThread(job) {
    const target = job.item.email.toLowerCase();
    for (let i = 0; i < 75; i++) {
      if (document.querySelector('.a3s')) break;
      await sleep(1000);
    }
    const candidates = [];
    for (const container of document.querySelectorAll('.adn.ads,.adn')) {
      const senders = [...container.querySelectorAll('.gD[email]')].map(el => (el.getAttribute('email') || '').toLowerCase());
      if (!senders.includes(target)) continue;
      for (const body of container.querySelectorAll('.a3s')) {
        const text = cleanMessageText(body);
        if (text) candidates.push(text);
      }
    }
    if (!candidates.length) {
      for (const sender of [...document.querySelectorAll('.gD[email]')].filter(el => (el.getAttribute('email') || '').toLowerCase() === target)) {
        const container = sender.closest('.adn,.gs');
        const body = container?.querySelector('.a3s');
        const text = body ? cleanMessageText(body) : '';
        if (text) candidates.push(text);
      }
    }
    const fullText = candidates.at(-1) || '';
    await sendMessage({type: 'GMAIL_THREAD_RESULT', full_text: fullText,
      error: fullText ? '' : '未能从会话中分离客户最新正文，将重试或仅使用摘要。'});
  }

  setTimeout(async () => {
    const job = await getJob();
    if (!job) return; // 不碰用户自己打开的 Gmail、收件箱或写信窗口
    try {
      if (job.kind === 'inbox_scan') await scanInbox(job);
      else if (job.kind === 'read_thread') await readThread(job);
      else if (job.kind === 'send' && job.item.kind === 'followup' && job.item.thread_url) await replyInThread(job);
      else if (job.kind === 'send') await composeAndSend(job);
    } catch (error) {
      if (job.kind === 'inbox_scan') await sendMessage({type: 'GMAIL_INBOX_RESULTS', replies: []});
      else if (job.kind === 'read_thread') await sendMessage({type: 'GMAIL_THREAD_RESULT', full_text: '', error: error.message});
      else await result('uncertain', '自动发送脚本异常，请核验 Gmail：' + error.message);
    }
  }, 1500);
})();
