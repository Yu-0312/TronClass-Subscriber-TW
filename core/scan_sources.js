() => {
  // Drop-in for scan_dom.js. The caller checks the signed-in course URL.
  // This is a pure DOM observation. A fifth field identifies a video only.
  const types = /^(影音教材|線上連結|錄播教材|錄播|互動教材|參考檔案|影音|線上影片)$/;
  const host = /^(?:(?:www\.|m\.)?youtube\.com|(?:www\.)?youtube-nocookie\.com|youtu\.be)$/i;
  const validID = /^[A-Za-z0-9_-]{11}$/;
  const player = /^(?:video-player|player|activity-video|activity-player|video-container|media-container)$/;
  const resource = /^(?:activity-source|activity-link|web-link|video-link|courseware-link|external-link|material-link)$/;
  const structure = /^(?:clickable-area|activity-summary|activity-header|activity-title|activity-operations-container|activity-operations|title)$/;
  const excluded = /(?:comment|discussion|forum|reply|recommend|related|suggest|description|rich[-_]?text|detail|editor|message|post|notes?|content|preview-list|carousel|popover|tooltip|menu|sidebar)/i;
  const label = /^(?:另開新分頁|開啟連結|外部連結|線上連結|開啟教材|查看教材|教材連結|影音教材|影片連結|觀看影片|Open (?:video|material|link|in new tab))$/i;

  function video(raw, iframe) {
    // Parse locally and never export the URL, query, tracking flags or iframe content.
    if (!/^https:\/\/[a-z0-9.-]+\//i.test(raw) || /[\s\\]/.test(raw) ||
        /\/\.{1,2}\/|%2e/i.test(raw)) return null;
    let u;
    try { u = new URL(raw); } catch { return null; }
    if (!host.test(u.hostname) || u.username || u.password || u.port) return null;
    const path = u.pathname.replace(/\/$/, '');
    let id;
    const ids = u.searchParams.getAll('v');
    if (u.hostname === 'youtu.be') {
      if (iframe) return null;
      id = path.slice(1);
    } else if (path === '/watch' && !iframe) {
      if (ids.length !== 1) return null;
      id = ids[0];
    } else {
      const match = path.match(/^\/(embed|shorts|live)\/([A-Za-z0-9_-]{11})$/);
      if (!match || (iframe && match[1] !== 'embed')) return null;
      id = match[2];
    }
    return validID.test(id || '') && ids.every(x => x === id) ? id : null;
  }

  function visible(el) {
    const box = el.getBoundingClientRect();
    if (!(box.height > 0 && box.width > 0)) return false;
    for (let p = el; p; p = p.parentElement) {
      if (p.hasAttribute('hidden') || p.getAttribute('aria-hidden') === 'true') return false;
      const s = getComputedStyle(p);
      if (s.display === 'none' || s.visibility === 'hidden' || s.visibility === 'collapse' ||
          s.opacity === '0' || s.contentVisibility === 'hidden') return false;
    }
    return true;
  }

  function roles(el) {
    return (el.getAttribute('class') || '').split(/\s+/);
  }

  function trusted(el, card) {
    // Explicit allow-list for wrappers. A link in an arbitrary body is not evidence.
    if (el.closest('.learning-activity') !== card || !visible(el)) return false;
    for (let p = el; p && p !== card; p = p.parentElement) {
      const names = roles(p);
      if (names.some(n => excluded.test(n)) || excluded.test(p.id || '') ||
          p.getAttribute('contenteditable') === 'true') return false;
      if (p !== el && !names.some(n => structure.test(n) || player.test(n) || resource.test(n))) {
        return false;
      }
    }
    return true;
  }

  function display(text) {
    // An instructor may put a share URL in the displayed activity/module title.
    return (text || '').trim().replace(/(?:https?:\/\/|www\.|youtu\.be\/|youtube\.com\/)[^\s]+/gi,
      s => s.split(/[?#]/, 1)[0]);
  }

  function identify(card, title) {
    const found = new Set();
    let conflict = false;
    const add = (raw, iframe = false) => {
      const id = video(raw, iframe);
      if (id) found.add(id);
      else if (/^(?:https?:|\/\/)/i.test(raw)) conflict = true;
    };
    const textLink = s => /^(?:(?:影片|教材)(?:連結)?[：:]\s*)?(https:\/\/\S+)$/i.exec(s.trim())?.[1];
    const titleText = textLink(title.innerText || '');
    if (titleText && !title.children.length) add(titleText);
    for (const el of card.querySelectorAll('a[href], iframe[src], .activity-source, .activity-link, .web-link, .video-link, .courseware-link, .external-link, .material-link')) {
      if (!trusted(el, card)) continue;
      if (el.tagName === 'IFRAME') {
        if (!el.hasAttribute('srcdoc')) add((el.getAttribute('src') || '').trim(), true);
        continue;
      }
      const shown = (el.innerText || '').trim();
      const explicit = roles(el).some(n => resource.test(n)) ||
        roles(el.parentElement).some(n => resource.test(n));
      const inTitle = el === title || el.contains(title) || title.contains(el);
      const caption = shown.replace(/[\uE000-\uF8FF]/g, '').trim();
      const href = (el.getAttribute('href') || '').trim();
      const typed = textLink(shown);
      if (!(inTitle || explicit || label.test(caption))) continue;
      if (href && !/^(?:#|javascript:void\(0\);?)$/.test(href)) {
        if (!/^https:\/\//i.test(href)) conflict = true;
        else add(href);
      }
      if (typed && !el.children.length) add(typed);
    }
    return !conflict && found.size === 1 ? found.values().next().value : null;
  }

  const rows = [];
  for (const card of document.querySelectorAll('.learning-activity[id]')) {
    if (!/^learning-activity-\d{1,12}$/.test(card.id) || !visible(card) ||
        card.parentElement?.closest('.learning-activity')) continue;
    const own = selector => Array.from(card.querySelectorAll(selector))
      .find(el => el.closest('.learning-activity') === card);
    const kind = own('.activity-icon i')?.title;
    const title = own('.activity-title .title');
    if (!types.test(kind) || !title || !visible(title)) continue;
    const mod = card.closest('[id^=module-]')?.innerText?.split('\n')[0];
    const row = [card.id.split('-').pop(), display(mod), kind, display(title.innerText)];
    if (kind !== '參考檔案' && trusted(title, card)) {
      const id = identify(card, title);
      if (id) row.push(id);
    }
    rows.push(row);
  }
  return rows;
}
