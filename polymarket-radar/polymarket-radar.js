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
    if (Math.abs(val) < 0.05) return { text: '0.0pp', cls: 'pm-delta pm-delta-flat' };
    const sign = val > 0 ? '+' : '';
    const cls = val > 0 ? 'pm-delta pm-delta-up' : 'pm-delta pm-delta-down';
    return { text: `${sign}${val.toFixed(1)}pp`, cls };
  }

  function buildBadges(item) {
    const wrap = node('div', '', 'pm-badges');
    wrap.append(node('span', item.category, 'pm-badge'));
    const signalCls =
      item.signalType === '规则争议'
        ? 'pm-badge pm-badge-rule'
        : 'pm-badge pm-badge-signal';
    wrap.append(node('span', item.signalType, signalCls));
    const streakText = item.streakDays > 1 ? `连续第 ${item.streakDays} 天` : '新上榜';
    wrap.append(node('span', streakText, 'pm-badge pm-badge-streak'));
    return wrap;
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
    if (summaryEl) summaryEl.textContent = current.summary || '';

    const more = root.querySelector('[data-pm-link]');
    if (more) more.href = new URL(`polymarket-radar/?date=${current.reportDate}`, base);

    current.items.forEach(item => {
      const li = node('li');
      const row = node('a', '', 'pm-home-row');
      row.href = new URL(
        `polymarket-radar/?date=${current.reportDate}#${encodeURIComponent(item.id)}`,
        base
      );

      const main = node('div', '', 'pm-home-row-main');
      main.append(buildBadges(item));
      main.append(node('span', item.title, 'pm-home-title'));

      const snap = item.marketSnapshot || {};
      const metrics = node('div', '', 'pm-home-metrics');

      const probLine = node('div', '', 'pm-prob-line');
      if (snap.headlineOutcome) {
        probLine.append(node('span', snap.headlineOutcome, 'pm-prob-outcome'));
      }
      probLine.append(
        node('span', `${Number(snap.probability || 0).toFixed(1)}%`, 'pm-prob-value')
      );

      const sub = node('div', '', 'pm-sub-metrics');
      const delta = formatDelta(snap.change24h);
      sub.append(node('span', delta.text, delta.cls));
      sub.append(node('span', `24h ${formatVolumeUsd(snap.volume24hUsd)}`));

      metrics.append(probLine, sub);
      row.append(main, metrics);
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

      const head = node('div', '', 'pm-card-head');
      const num = node('span', String(index + 1).padStart(2, '0'), 'pm-number');
      num.setAttribute('aria-hidden', 'true');
      head.append(num, buildBadges(item));

      article.append(head, node('h2', item.title));

      // Market snapshot strip
      const snap = item.marketSnapshot || {};
      const snapEl = node('div', '', 'pm-snapshot');
      const left = node('div', '', 'pm-snapshot-primary');
      if (snap.headlineOutcome) {
        left.append(node('span', snap.headlineOutcome, 'pm-snapshot-outcome'));
      }
      left.append(
        node('span', `${Number(snap.probability || 0).toFixed(1)}%`, 'pm-snapshot-prob')
      );
      const delta = formatDelta(snap.change24h);
      left.append(node('span', `24h ${delta.text}`, delta.cls));
      left.append(
        node('span', `24h 成交 ${formatVolumeUsd(snap.volume24hUsd)}`, 'pm-snapshot-vol')
      );
      snapEl.append(left);

      if (item.polymarketUrl) {
        try {
          snapEl.append(externalLink('Polymarket 原盘 ↗', item.polymarketUrl, 'pm-snapshot-link'));
        } catch (_) {}
      }

      if (Array.isArray(snap.secondaryOutcomes) && snap.secondaryOutcomes.length) {
        const sec = node('div', '', 'pm-snapshot-secondary');
        sec.textContent =
          '其他档位：' +
          snap.secondaryOutcomes
            .map(o => `${o.label} ${Number(o.probability || 0).toFixed(1)}%`)
            .join(' · ');
        snapEl.append(sec);
      }
      article.append(snapEl);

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
        const pro = node('div', '', 'pm-view-box pm-view-pro');
        pro.append(node('h3', item.proView.label || '正方 / 押注 Yes 逻辑'));
        pro.append(node('p', item.proView.text));
        views.append(pro);
      }
      if (item.conView) {
        const con = node('div', '', 'pm-view-box pm-view-con');
        con.append(node('h3', item.conView.label || '反方 / 押注 No 逻辑'));
        con.append(node('p', item.conView.text));
        views.append(con);
      }
      article.append(views);

      // Sources footer
      if (Array.isArray(item.sources) && item.sources.length) {
        const footer = node('footer');
        footer.append(node('span', '参考报道：'));
        const sources = node('span', '', 'pm-sources');
        item.sources.forEach((src, i) => {
          if (i) sources.append(document.createTextNode(' · '));
          try {
            sources.append(externalLink(`${src.publisher} ↗`, src.url));
          } catch (_) {}
        });
        footer.append(sources);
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
