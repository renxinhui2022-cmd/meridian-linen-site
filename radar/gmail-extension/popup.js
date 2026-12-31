async function refresh() {
  try {
    const response = await fetch('http://127.0.0.1:8778/api/mail/state');
    const data = await response.json();
    const c = data.config;
    document.querySelector('#status').textContent = `自动发送：${c.auto_send ? '已开启' : '已关闭'}\n今日：${data.sent_today} / ${c.daily_limit}\n待发送：${data.counts.ready || 0}\n已发送：${data.counts.sent || 0}\n有效回信：${data.reply_stats.replies}\n需求沟通中：${data.reply_stats.collecting}\n待报价/PI：${data.reply_stats.pi_pending}\n${data.missing_identity ? '请先填写公司签名资料' : '签名资料已填写'}`;
  } catch (_) {
    document.querySelector('#status').textContent = '本机邮件助手未运行。\n请先启动“启动邮件助手.bat”。';
  }
}
document.querySelector('#open').onclick = () => chrome.tabs.create({url: 'http://127.0.0.1:8778/'});
document.querySelector('#run').onclick = () => chrome.runtime.sendMessage({type: 'MAILER_RUN_NOW'}, refresh);
refresh();
