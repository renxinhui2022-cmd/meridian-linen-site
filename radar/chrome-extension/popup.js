const $ = id => document.getElementById(id);
async function refresh() {
  const s = await chrome.runtime.sendMessage({type: 'RADAR_STATUS'});
  $('state').textContent = s.enabled ? (s.pausedUntil > Date.now() ? '验证码保护，暂时休息' : '自动运行中') : '已暂停';
  $('dot').className = 'dot' + (s.enabled && !(s.pausedUntil > Date.now()) ? '' : ' off');
  $('toggle').textContent = s.enabled ? '暂停' : '开始';
  $('queries').textContent = s.queries || 0;
  $('inserted').textContent = s.inserted || 0;
  $('rejected').textContent = s.rejected || 0;
  $('current').textContent = s.current ? '当前：' + s.current : '暂无任务';
  $('msg').textContent = s.message || '每 3 分钟自动搜索一个关键词；遇到验证码自动暂停 60 分钟。';
}
$('toggle').onclick = async () => { await chrome.runtime.sendMessage({type: 'RADAR_TOGGLE'}); refresh(); };
$('now').onclick = async () => { await chrome.runtime.sendMessage({type: 'RADAR_RUN_NOW'}); $('msg').textContent = '已启动一次后台搜索…'; setTimeout(refresh, 1500); };
$('dashboard').onclick = () => chrome.tabs.create({url: 'http://127.0.0.1:8777/'});
refresh();
