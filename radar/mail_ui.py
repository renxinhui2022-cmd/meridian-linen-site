"""Gmail 开发信中心的前端页面（独立文件，改版不用动业务代码）。"""

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>采购开发中心</title>
<style>
:root{--ink:#12333f;--muted:#6b8288;--line:#e2eaec;--bg:#f2f6f7;--card:#fff;--accent:#0f6b5c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 "Microsoft YaHei UI","Segoe UI",system-ui,sans-serif}
main{max-width:1560px;margin:auto;padding:26px 24px 48px}
header{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:18px}
h1{margin:0;font-size:24px;letter-spacing:.5px}
h1 span{color:var(--accent)}
.sub{color:var(--muted);font-size:13px;margin-top:4px}
.lights{display:flex;gap:8px;flex-wrap:wrap}
.light{display:flex;align-items:center;gap:7px;background:#fff;border:1px solid var(--line);border-radius:999px;padding:6px 13px;font-size:12.5px}
.light i{width:8px;height:8px;border-radius:50%;background:#c3ced1;display:block}
.light.on i{background:#12a06b;box-shadow:0 0 0 3px #12a06b22}
.light.warn i{background:#d99a2b;box-shadow:0 0 0 3px #d99a2b22}
.light.bad i{background:#c0453f;box-shadow:0 0 0 3px #c0453f22}
.banner{border-radius:12px;padding:12px 16px;margin-bottom:16px;font-size:13.5px;border:1px solid transparent}
.banner.warn{background:#fff7e2;border-color:#f2dfae;color:#7a5a10}
.banner.ok{background:#e6f6ee;border-color:#bfe6d2;color:#116244}
.banner.bad{background:#fdeceb;border-color:#f3cfcc;color:#8f342f}
.cats{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:16px}
.cat{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 16px 14px;position:relative;overflow:hidden;box-shadow:0 2px 10px #16343d0a}
.cat:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--accent)}
.cat.off{opacity:.62}
.cat-h{display:flex;align-items:center;gap:9px;margin-bottom:2px}
.cat-h h3{margin:0;font-size:16.5px;letter-spacing:.4px}
.pill{margin-left:auto;font-size:11.5px;padding:2px 9px;border-radius:999px;background:var(--tint);color:var(--accent);font-weight:700;white-space:nowrap}
.pill.done{background:#eef2f3;color:#6b8288}
.pill.off{background:#fdeceb;color:#a33b35}
.cat-d{color:var(--muted);font-size:12px;margin:0 0 11px}
.bar{height:7px;border-radius:6px;background:#eef3f4;overflow:hidden;margin-bottom:9px}
.bar i{display:block;height:100%;background:var(--accent);border-radius:6px;transition:width .4s}
.kv{display:grid;grid-template-columns:repeat(4,1fr);gap:6px 10px;margin-bottom:12px}
.kv div{background:#fafcfc;border:1px solid #eef3f4;border-radius:8px;padding:5px 8px}
.kv b{display:block;font-size:15.5px;line-height:1.3}
.kv small{color:var(--muted);font-size:11px}
.cfg{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding-top:10px;border-top:1px dashed var(--line);font-size:12px;color:var(--muted)}
.cfg input[type=number]{width:46px;padding:3px 5px;border:1px solid var(--line);border-radius:6px;font:inherit;font-size:12px;text-align:center;color:var(--ink)}
.sw{display:flex;align-items:center;gap:6px;margin-left:auto;font-weight:700;font-size:12px}
.sw button{border:0;border-radius:999px;padding:4px 11px;font:inherit;font-size:11.5px;font-weight:700;cursor:pointer;color:#fff;background:var(--accent)}
.sw button.rev{background:#a33b35}
.sw button.on{background:#12a06b}
.grid{display:grid;grid-template-columns:376px 1fr;gap:16px;align-items:start}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;box-shadow:0 2px 10px #16343d0a}
.card h2{margin:0 0 12px;font-size:15px;letter-spacing:.4px;display:flex;align-items:center;gap:8px}
.card h2 em{font-style:normal;font-weight:400;color:var(--muted);font-size:12px}
label{display:block;margin:10px 0 4px;font-size:12.5px;font-weight:600;color:#2c525c}
input[type=text],input[type=email],input[type=number],input[name]{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:8px;font:inherit;font-size:13px;background:#fbfdfd;color:var(--ink)}
input:focus{outline:2px solid var(--accent)33;border-color:var(--accent)}
.row2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
button{font:inherit;border:0;border-radius:8px;padding:9px 15px;background:var(--accent);color:#fff;cursor:pointer;font-size:13px;font-weight:600}
button.sec{background:#eaf1f2;color:#33555f}
button.danger{background:#a33b35}
button.ghost{background:transparent;border:1px solid var(--line);color:#33555f}
button:hover{filter:brightness(1.06)}
.acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.tabs{display:flex;gap:6px;margin-bottom:10px;flex-wrap:wrap}
.tabs button{background:#eef3f4;color:#33555f;padding:5px 12px;font-size:12px}
.tabs button.on{background:var(--accent);color:#fff}
.scroll{overflow:auto;max-height:60vh;border:1px solid var(--line);border-radius:10px}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:12px}
th,td{padding:8px 10px;border-bottom:1px solid #eff4f5;text-align:left;vertical-align:top;white-space:nowrap}
td:nth-child(7){white-space:normal;min-width:210px}
th{background:#f6fafb;color:#3c5f68;position:sticky;top:0;font-weight:700;font-size:11.5px;letter-spacing:.3px;z-index:1}
tbody tr:hover{background:#fafcfd}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700}
.st{font-weight:700;font-size:11.5px}
.st.ready{color:#0f6b5c}.st.sent{color:#18763c}.st.failed,.st.uncertain,.st.suppressed{color:#a33b35}
.st.review,.st.held{color:#8a6a12}.st.sending{color:#1f5f8b}
small{color:var(--muted)}
.funnel{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:14px}
.fstep{background:#f8fbfb;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.fstep b{display:block;font-size:19px}
.fstep small{font-size:11.5px}
footer{color:var(--muted);font-size:12px;margin-top:18px;text-align:center}
@media(max-width:1100px){.cats{grid-template-columns:1fr}.grid{grid-template-columns:1fr}}
</style></head><body><main>
<header>
  <div><h1>采购开发<span>中心</span></h1>
  <div class="sub">按品类独立配速 · 新买家自动开发 · 回信自动跟进到报价/PI</div></div>
  <div class="lights" id="lights"></div>
</header>
<div id="notice"></div>
<div class="cats" id="cats"></div>

<div class="grid">
  <section class="card">
    <h2>发件设置 <em>全局</em></h2>
    <form id="settings">
      <div class="row2">
        <div><label>发件人姓名 *</label><input name="sender_name" required placeholder="Alex Chen"></div>
        <div><label>公司名称 *</label><input name="company_name" required placeholder="真实公司/品牌"></div>
      </div>
      <label>公司官网</label><input name="website" placeholder="https://...">
      <label>WhatsApp</label><input name="whatsapp" placeholder="国家码 + 号码">
      <label>测试隔离收件箱（可选）</label><input name="test_recipient" type="email" placeholder="填写后只发到这个邮箱">
      <div class="row2">
        <div><label>全站每日上限</label><input name="daily_limit" type="number" min="1" max="50"></div>
        <div><label>最低买家分数</label><input name="minimum_score" type="number" min="0" max="100"></div>
      </div>
      <div class="row2">
        <div><label>开始小时</label><input name="start_hour" type="number" min="0" max="23"></div>
        <div><label>结束小时</label><input name="end_hour" type="number" min="1" max="24"></div>
      </div>
      <label style="margin-top:14px"><input name="weekdays_only" type="checkbox" style="width:auto"> 仅工作日发送</label>
      <label><input name="auto_send" type="checkbox" style="width:auto"> 开启自动发送总开关</label>
      <label><input name="reply_monitor" type="checkbox" style="width:auto"> 每 5 分钟检查客户回信</label>
      <label><input name="auto_followup" type="checkbox" style="width:auto"> 不限轮次自动回复，直到报价/PI</label>
      <label><input name="local_ai_enabled" type="checkbox" style="width:auto"> 本地 AI 语义理解与多语言起草</label>
      <div class="acts"><button type="submit">保存并应用</button></div>
    </form>
    <p style="margin-top:12px"><small>总开关只管"发不发"；每个品类发多少、隔多久、什么分数才发，在上方三张卡里分别设。价格、交期、付款条款和正式 PI 不自动承诺，到 PI 环节转你确认。</small></p>
    <hr style="border:0;border-top:1px dashed var(--line);margin:16px 0">
    <h2>退订名单</h2>
    <form id="suppress" class="row2" style="grid-template-columns:1fr auto">
      <input name="email" type="email" required placeholder="customer@example.com">
      <button class="sec" type="submit">加入</button>
    </form>
    <div id="suppressed" style="margin-top:8px;font-size:12px"></div>
  </section>

  <section class="card">
    <h2>发送队列 <em id="queueCount"></em></h2>
    <div class="acts" style="margin:0 0 10px">
      <button id="sync">同步雷达新买家</button>
      <button class="sec" id="reload">刷新</button>
      <a href="/api/mail/export" download="开发信发送日志.csv"><button class="sec">导出 CSV</button></a>
      <a href="/docs" target="_blank"><button class="sec">票据中心</button></a>
    </div>
    <div class="tabs" id="tabs"></div>
    <div class="scroll"><table>
      <thead><tr><th>状态</th><th>品类</th><th>分</th><th>企业</th><th>邮箱</th><th>语</th><th>主题</th><th>时间/备注</th></tr></thead>
      <tbody id="items"></tbody></table></div>
  </section>
</div>

<section class="card" style="margin-top:16px">
  <h2>分品类漏斗</h2>
  <div class="funnel" id="funnel"></div>
</section>

<section class="card" style="margin-top:16px">
  <h2>客户进展 <em>回信 → 二次回复 → 报价/PI</em></h2>
  <div class="scroll" style="max-height:320px"><table>
    <thead><tr><th>阶段</th><th>企业</th><th>邮箱</th><th>品类</th><th>回信/轮次</th><th>最近回信</th><th>PI 待办</th></tr></thead>
    <tbody id="conversations"></tbody></table></div>
</section>

<section class="card" style="margin-top:16px">
  <h2>最近回信</h2>
  <div class="scroll" style="max-height:320px"><table>
    <thead><tr><th>类型</th><th>客户</th><th>主题</th><th>摘要</th><th>时间</th><th>Gmail</th></tr></thead>
    <tbody id="replies"></tbody></table></div>
</section>
<footer>本机运行 · 每天 24 小时 · 数据不出本机</footer>
</main>
<script>
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let S=null, catFilter='', busy=false;
const STATUS_CN={ready:'待发送',sent:'已发送',sending:'发送中',uncertain:'结果待核',failed:'发送失败',
  suppressed:'已退订',review:'待复核',held:'低分搁置',off_category:'非目标品类'};
const statusCn=s=>STATUS_CN[s]||s;
async function api(path,method='GET',body){
  const r=await fetch(path,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  const j=await r.json();
  if(!r.ok||j.ok===false)throw new Error(j.error||('HTTP '+r.status));
  return j;
}
function pillCls(t){return t==='done'?'pill done':t==='off'?'pill off':'pill'}
function catCard(c){
  const pct=c.daily_limit?Math.min(100,Math.round(c.sent_today*100/c.daily_limit)):0;
  return `<article class="cat ${c.enabled?'':'off'}" style="--accent:${esc(c.accent)};--tint:${esc(c.tint)}">
    <div class="cat-h"><h3>${esc(c.label)}</h3><span class="${pillCls(c.status_tone)}">${esc(c.status_text)}</span>
      <span class="sw"><button class="${c.enabled?'':'on'}" data-toggle="${esc(c.key)}">${c.enabled?'停发':'恢复'}</button></span></div>
    <p class="cat-d">${esc(c.desc||'')}</p>
    <div class="bar"><i style="width:${pct}%"></i></div>
    <div class="kv">
      <div><b>${c.sent_today}<span style="font-size:11px;color:#9aa">/${c.daily_limit}</span></b><small>今日已发</small></div>
      <div><b>${c.ready}</b><small>待发送</small></div>
      <div><b>${c.lead_total}</b><small>雷达线索</small></div>
      <div><b>${c.replied}</b><small>回信客户</small></div>
      <div><b>${c.sent_total}</b><small>累计已发</small></div>
      <div><b>${c.collecting}</b><small>需求沟通中</small></div>
      <div><b>${c.pi_pending}</b><small>待报价/PI</small></div>
      <div><b>${c.held+c.review}</b><small>低分/复核</small></div>
    </div>
    <div class="cfg">
      <span>每日</span><input type="number" min="1" max="50" value="${c.daily_limit}" data-cfg="daily_limit" data-cat="${esc(c.key)}">
      <span>封 · 间隔</span><input type="number" min="0" max="240" value="${c.min_interval_minutes}" data-cfg="min_interval_minutes" data-cat="${esc(c.key)}">
      <span>分 · 门槛</span><input type="number" min="0" max="100" value="${c.minimum_score}" data-cfg="minimum_score" data-cat="${esc(c.key)}">
      <span>分</span>
      <button class="ghost" style="padding:4px 9px;font-size:11.5px" data-save="${esc(c.key)}">保存</button>
    </div>
  </article>`;
}
function render(){
  if(!S)return;
  const c=S.config, st=S.reply_stats||{};
  $('#lights').innerHTML = [
    `<div class="light ${S.extension_online?'on':'bad'}"><i></i>Gmail 扩展 ${S.extension_online?'在线':'未连接'}</div>`,
    `<div class="light ${(S.ai&&S.ai.status==='ready')?'on':'warn'}"><i></i>本地 AI ${(S.ai&&S.ai.status==='ready')?'就绪':(S.ai&&S.ai.status==='model_missing'?'模型下载中':'回退规则')}</div>`,
    `<div class="light ${c.auto_send?'warn':''}"><i></i>自动发送 ${c.auto_send?'已开启':'已关闭'}</div>`,
    `<div class="light"><i></i>今日 ${S.sent_today} / ${c.daily_limit}</div>`,
    `<div class="light"><i></i>待发 ${S.counts.ready||0}</div>`
  ].join('');
  $('#notice').innerHTML = S.missing_identity
    ? '<div class="banner warn">还差一步：填写真实发件人姓名和公司名称。资料没补齐前不会外发。</div>'
    : c.test_recipient
      ? '<div class="banner warn">测试隔离已开启：自动邮件只会发到 '+esc(c.test_recipient)+'，不会碰客户队列。</div>'
      : c.auto_send
        ? '<div class="banner ok">自动发送已开启。各启用品类按各自额度与间隔轮转，单品类每封之间至少隔 '+esc(c.min_interval_minutes||15)+' 分钟。请保持本程序和 Chrome 登录状态。</div>'
        : '<div class="banner bad">自动发送当前关闭，不会外发。</div>';
  $('#cats').innerHTML = (S.categories||[]).map(catCard).join('');
  $('#tabs').innerHTML = [`<button class="${catFilter===''?'on':''}" data-tab="">全部 ${(S.items||[]).length}</button>`]
    .concat((S.categories||[]).map(c=>{
      const n=(S.items||[]).filter(i=>i.category===c.key).length;
      return `<button class="${catFilter===c.key?'on':''}" data-tab="${esc(c.key)}" style="${catFilter===c.key?'background:'+esc(c.accent):''}">${esc(c.label)} ${n}</button>`;
    })).join('');
  const rows=(S.items||[]).filter(i=>!catFilter||i.category===catFilter);
  $('#queueCount').textContent=`显示 ${rows.length} 条`;
  $('#items').innerHTML=rows.map(x=>`<tr>
    <td class="st ${esc(x.status)}">${esc(statusCn(x.status))}</td>
    <td><span class="tag" style="background:${esc((S.categories.find(c=>c.key===x.category)||{}).tint||'#eef3f4')};color:${esc((S.categories.find(c=>c.key===x.category)||{}).accent||'#33555f')}">${esc(x.category_name)}</span></td>
    <td>${esc(x.score)}</td><td>${esc(x.company)}</td><td>${esc(x.email)}</td><td>${esc(x.language_name)}</td>
    <td>${esc(x.subject)}</td><td><small>${esc(x.sent_at||'')} ${esc(x.error||'')}</small></td></tr>`).join('')
    || '<tr><td colspan="8"><small>这个品类暂时没有队列记录</small></td></tr>';
  $('#funnel').innerHTML = (S.categories||[]).map(c=>`<div class="fstep">
      <small>${esc(c.label)}</small><b>${c.sent_total}</b>
      <small>累计已发 · 回信 ${c.replied} · 沟通中 ${c.collecting} · PI ${c.pi_pending} · 人工 ${c.needs_human}</small></div>`).join('');
  $('#conversations').innerHTML=(S.conversations||[]).map(x=>`<tr>
    <td class="st">${esc(x.stage)}</td><td>${esc(x.company)}</td><td>${esc(x.email)}</td>
    <td>${esc(x.category)}</td><td>${esc(x.reply_count)} 封 / ${esc(x.round_count)} 轮</td>
    <td><small>${esc(x.last_reply_at||'')}</small></td><td><small>${esc(x.pi_pending_at||'')}</small></td></tr>`).join('')
    || '<tr><td colspan="7"><small>还没有客户回信</small></td></tr>';
  $('#replies').innerHTML=(S.replies||[]).map(x=>`<tr><td>${esc(x.classification)}</td><td>${esc(x.email)}</td>
    <td>${esc(x.subject)}</td><td><small>${esc(x.snippet)}</small></td><td><small>${esc(x.received_at)}</small></td>
    <td>${x.thread_url?`<a href="${esc(x.thread_url)}" target="_blank" rel="noopener">打开</a>`:''}</td></tr>`).join('')
    || '<tr><td colspan="6"><small>暂无回信</small></td></tr>';
  $('#suppressed').innerHTML=(S.suppressed||[]).map(x=>`<div>${esc(x.email)} <small>${esc(x.created_at)}</small></div>`).join('')||'<small>空</small>';
  const f=$('#settings');
  for(const [k,v] of Object.entries(c)){
    const el=f.elements[k];
    if(!el||el===document.activeElement)continue;
    if(el.type==='checkbox')el.checked=!!v; else el.value=v;
  }
}
async function refresh(){
  if(busy)return;
  try{const s=await api('/api/mail/state');S=s;render();}
  catch(e){$('#notice').innerHTML='<div class="banner bad">读取失败：'+esc(e.message)+'</div>';}
}
document.addEventListener('click',async ev=>{
  const t=ev.target.closest('[data-tab],[data-toggle],[data-save]');
  if(!t)return;
  if(t.dataset.tab!==undefined){catFilter=t.dataset.tab;render();return;}
  busy=true;
  try{
    if(t.dataset.toggle){
      const c=S.categories.find(x=>x.key===t.dataset.toggle);
      const r=await api('/api/mail/category','POST',{category:t.dataset.toggle,enabled:!c.enabled});
      S.categories=r.categories;render();
    }else if(t.dataset.save){
      const key=t.dataset.save, body={category:key};
      document.querySelectorAll(`[data-cfg][data-cat="${key}"]`).forEach(i=>body[i.dataset.cfg]=Number(i.value));
      const r=await api('/api/mail/category','POST',body);
      S.categories=r.categories;render();
    }
  }catch(e){alert(e.message);}
  busy=false;
});
$('#settings').onsubmit=async e=>{
  e.preventDefault();
  const body={};
  for(const [k,v] of new FormData(e.target))body[k]=v;
  for(const k of ['daily_limit','minimum_score','start_hour','end_hour'])body[k]=Number(body[k]);
  for(const k of ['auto_send','auto_followup','reply_monitor','local_ai_enabled','weekdays_only'])body[k]=e.target.elements[k].checked;
  try{const r=await api('/api/mail/settings','POST',body);S=await api('/api/mail/state');render();
    if(r.config.auto_send)alert('设置已保存，自动发送已开启');}catch(err){alert(err.message)}
};
$('#suppress').onsubmit=async e=>{
  e.preventDefault();
  try{await api('/api/mail/suppress','POST',{email:e.target.email.value});e.target.reset();refresh();}catch(err){alert(err.message)}
};
$('#sync').onclick=async()=>{try{const r=await api('/api/mail/sync','POST',{});alert('同步完成，新增 '+r.inserted+' 条');refresh();}catch(e){alert(e.message)}};
$('#reload').onclick=refresh;
refresh();
setInterval(refresh,10000);
</script></body></html>"""