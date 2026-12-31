(() => {
  if (window.__buyerRadarRead) return;
  window.__buyerRadarRead = true;

  function collect() {
    const url = new URL(location.href);
    const actualQuery = (document.querySelector('textarea[name="q"], input[name="q"]')?.value || url.searchParams.get('q') || '').trim();
    const bodyText = document.body?.innerText || '';
    const captcha = /unusual traffic|not a robot|recaptcha|captcha|异常流量|我不是机器人|系统检测到/i.test(bodyText);
    const results = [];
    const hosts = new Set();

    document.querySelectorAll('a').forEach(a => {
      const h3 = a.querySelector('h3');
      if (!h3 || !a.href || results.length >= 15) return;
      try {
        const target = new URL(a.href);
        if (!/^https?:$/.test(target.protocol) || /google\./i.test(target.hostname)) return;
        const host = target.hostname.replace(/^www\./, '').toLowerCase();
        if (hosts.has(host)) return;
        hosts.add(host);
        const block = a.closest('.MjjYud') || a.parentElement?.parentElement?.parentElement || a.parentElement;
        results.push({
          url: target.href,
          title: (h3.innerText || '').trim(),
          snippet: (block?.innerText || '').trim().slice(0, 1200)
        });
      } catch (_) {}
    });

    chrome.runtime.sendMessage({
      type: 'RADAR_RESULTS',
      actualQuery,
      captcha,
      pageTitle: document.title,
      pageUrl: location.href,
      results
    });
  }

  // 谷歌偶尔会延后渲染结果；首次为空时等待一次，避免误收空页。
  if (!document.querySelector('a h3')) setTimeout(collect, 3500);
  else setTimeout(collect, 900);
})();
