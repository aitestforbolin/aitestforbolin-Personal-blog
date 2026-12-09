// 用途：读取全球热点雷达当期或归档数据，渲染首页简讯与栏目详情。
(() => {
  const script = document.currentScript;
  const base = new URL('../', script.src);
  const root = document.querySelector('[data-polymarket-radar]');
  if (!root) return;

  const mode = root.dataset.polymarketRadar;
  const list = root.querySelector('[data-pm-items]');
  const dateLabel = root.querySelector('[data-pm-date]');
  const countLabel = root.querySelector('[data-pm-count]');
  const summaryEl = root.querySelector('[data-pm-summary]');
  const archiveSelect = root.querySelector('[data-pm-archive]');

  let current = null;
  let generation = 0;

  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (className) el.className = className;
    return el;
  };

  function externalLink(text, url, className) {
    const el = node('a', text, className);
    const target = new URL(url, base);
    if (!['https:', 'http:'].includes(target.protocol)) {
      throw new Error('Invalid external URL');
    }
    el.href = target.href;
    el.target = '_blank';
    el.rel = 'noopener noreferrer';
    return el;
  }

  function formatVolumeUsd(usd) {
    const num = Number(usd) || 0;
    if (num >= 1e8) return `$${(num / 1e8).toFixed(2)}亿`;
    if (num >= 1e4) {
      const wan = num / 1e4;
      return `$${wan >= 100 ? Math.round(wan) : wan.toFixed(1)}万`;
    }
    return `$${Math.round(num).toLocaleString('en-US')}`;
  }

  function formatDelta(change) {
    const val = Number(change) || 0;
    if (Math.abs(val) < 0.05) return { text: '0.0pp', cls: 'pm-delta-flat' };
    const sign = val > 0 ? '+' : '';
    const cls = val > 0 ? 'pm-delta-up' : 'pm-delta-down';
    return { text: `${sign}${val.toFixed(1)}pp`, cls };
  }

  async function read(path) {
    const response = await fetch(new URL(path, base), { cache: 'no-store' });
    if (!response.ok) throw new Error('读取失败');
    return response.json();
  }

  function renderHome() {
    list.replaceChildren();
    dateLabel.textContent = current.reportDate;
    if (countLabel) countLabel.textContent = `${current.items.length} 条焦点`;

    const more = root.querySelector('[data-pm-link]');
    if (more) more.href = new URL(`polymarket-radar/?date=${current.reportDate}`, base);

    current.items.forEach(item => {
      const li = node('li');
      const row = node('a', '', 'pm-home-row');
      row.href = new URL(
        `polymarket-radar/?date=${current.reportDate}#${encodeURIComponent(item.id)}`,
        base
      );

      const titleWrap = node('span', '', 'pm-home-title-wrap');
      const dot = node('span', '•', 'pm-home-dot');
      dot.setAttribute('aria-hidden', 'true');
      titleWrap.append(dot, node('span', item.title, 'pm-home-title'));

      const snap = item.marketSnapshot || {};
      const stat = node('span', '', 'pm-home-stat');
      if (item.streakDays > 1) {
        stat.append(node('strong', `连续第 ${item.streakDays} 天上榜`, 'pm-streak pm-home-streak'));
      }
      const marketStat = node('span', '', 'pm-home-market-stat');
      marketStat.append(node('span', `${Math.round(Number(snap.probability || 0))}%`, 'pm-home-prob'));

      // Only show 24h delta on homepage when the swing is genuinely notable (>= 5pp)
      const changeVal = Number(snap.change24h) || 0;
      if (Math.abs(changeVal) >= 5) {
        const delta = formatDelta(changeVal);
        marketStat.append(node('span', delta.text, `pm-home-swing ${delta.cls}`));
      }
      stat.append(marketStat);

      row.append(titleWrap, stat);
      li.append(row);
      list.append(li);
    });
  }

  function renderPage() {
    list.replaceChildren();
    dateLabel.textContent = current.reportDate;
    if (countLabel) countLabel.textContent = `${current.items.length} 条全球焦点`;
    if (summaryEl) summaryEl.textContent = current.summary || '';

    current.items.forEach((item, index) => {
      const article = node('article', '', 'pm-card');
      article.id = item.id;

      // 标题上方显示分类、规则争议提示，以及加粗着色的连续上榜天数。
      const kicker = node('div', '', 'pm-card-kicker');
      const num = node('span', String(index + 1).padStart(2, '0'), 'pm-number');
      num.setAttribute('aria-hidden', 'true');
      kicker.append(num, document.createTextNode(` · ${item.category}`));
      if (item.signalType === '规则争议') {
        kicker.append(document.createTextNode(' · '), node('span', '规则争议', 'pm-kicker-rule'));
      }
      if (item.streakDays > 1) {
        kicker.append(document.createTextNode(' · '), node('strong', `连续第 ${item.streakDays} 天上榜`, 'pm-streak'));
      }
      article.append(kicker, node('h2', item.title));

      // Clean key-value facts row (only primary probability + 24h volume + link)
      const snap = item.marketSnapshot || {};
      const facts = node('div', '', 'pm-facts');

      const probFact = node('div', '', 'pm-fact');
      probFact.append(node('span', snap.headlineOutcome || '当前概率', 'pm-fact-label'));
      const probVal = node('span', `${Number(snap.probability || 0).toFixed(1)}%`, 'pm-fact-value');
      const changeVal = Number(snap.change24h) || 0;
      if (Math.abs(changeVal) >= 0.5) {
        const delta = formatDelta(changeVal);
        probVal.append(node('span', delta.text, `pm-fact-delta ${delta.cls}`));
      }
      probFact.append(probVal);
      facts.append(probFact);

      const volFact = node('div', '', 'pm-fact');
      volFact.append(node('span', '24h 成交', 'pm-fact-label'));
      volFact.append(node('span', formatVolumeUsd(snap.volume24hUsd), 'pm-fact-value'));
      facts.append(volFact);

      if (item.polymarketUrl) {
        try {
          facts.append(externalLink('查看原盘 ↗', item.polymarketUrl, 'pm-fact-link'));
        } catch (_) {}
      }
      article.append(facts);

      // Why hot today
      const whyBlock = node('div', '', 'pm-block');
      whyBlock.append(node('span', '今天为什么热', 'pm-block-label'));
      whyBlock.append(node('p', item.whyHotToday));
      article.append(whyBlock);

      // Background
      const bgBlock = node('div', '', 'pm-block');
      bgBlock.append(node('span', '事件背景', 'pm-block-label'));
      bgBlock.append(node('p', item.background));
      article.append(bgBlock);

      // Pro vs Con views
      const views = node('div', '', 'pm-views');
      if (item.proView) {
        const pro = node('div', '', 'pm-view-box');
        pro.append(node('h3', item.proView.label || '正方逻辑'));
        pro.append(node('p', item.proView.text));
        views.append(pro);
      }
      if (item.conView) {
        const con = node('div', '', 'pm-view-box');
        con.append(node('h3', item.conView.label || '反方逻辑'));
        con.append(node('p', item.conView.text));
        views.append(con);
      }
      article.append(views);

      // Footer: secondary outcomes (quiet text) + sources
      const footer = node('footer');
      if (Array.isArray(snap.secondaryOutcomes) && snap.secondaryOutcomes.length) {
        const secText = snap.secondaryOutcomes
          .map(o => `${o.label} ${Number(o.probability || 0).toFixed(1)}%`)
          .join(' · ');
        footer.append(node('span', `其他档位：${secText}`));
      }
      if (Array.isArray(item.sources) && item.sources.length) {
        const sources = node('span', '', 'pm-sources');
        item.sources.forEach((src, i) => {
          if (i) sources.append(document.createTextNode(' · '));
          try {
            sources.append(externalLink(`${src.publisher} ↗`, src.url));
          } catch (_) {}
        });
        footer.append(sources);
      }
      if (footer.childNodes.length) {
        article.append(footer);
      }

      list.append(article);
    });
  }

  function render() {
    if (!current || !Array.isArray(current.items)) return;
    if (mode === 'home') {
      renderHome();
    } else {
      renderPage();
    }
  }

  async function load(date) {
    const request = ++generation;
    try {
      const path = date
        ? `data/polymarket-radar/archive/${date}.json`
        : 'data/polymarket-radar.json';
      const data = await read(path);
      if (request !== generation) return;
      if (!Array.isArray(data.items)) throw new Error('数据格式异常');
      current = data;
      render();
      if (mode === 'page' && location.hash) {
        const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
        if (target && list.contains(target)) {
          target.scrollIntoView({ behavior: 'instant', block: 'start' });
        }
      }
    } catch (_) {
      if (request === generation && dateLabel) {
        dateLabel.textContent = '暂时无法读取，请刷新重试。';
      }
    }
  }

  const requested = new URLSearchParams(location.search).get('date');
  const date = /^\d{4}-\d{2}-\d{2}$/.test(requested || '') ? requested : null;
  load(date);

  if (archiveSelect) {
    read('data/polymarket-radar/index.json')
      .then(index => {
        archiveSelect.replaceChildren(new Option('最新一期', ''));
        (index.dates || []).forEach(d => archiveSelect.add(new Option(d, d)));
        archiveSelect.value = date || '';
      })
      .catch(() => {});

    archiveSelect.addEventListener('change', () => {
      const nextDate = archiveSelect.value;
      history.replaceState(null, '', nextDate ? `?date=${nextDate}` : location.pathname);
      load(nextDate || null);
    });
  }
})();
