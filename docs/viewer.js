/* Kedu static reader. No analytics, remote scripts, local storage, or service worker. */
(() => {
  "use strict";
  if (window.top !== window.self) return;
  const $ = id => document.getElementById(id);
  const maxSize = 32 * 1024 * 1024;
  const magic = new TextEncoder().encode("KEDULIB1");
  const repoId = /^[a-z\d](?:[a-z\d-]{0,37}[a-z\d])?\/Kedu-Sync-[a-f\d]{6}$/i;
  const clean = s => typeof s === "string" ? s : "";
  const list = a => Array.isArray(a) ? a : [];
  class Hint extends Error {}
  let cloud = false, picked = null, job = null, cards = [], chosen = null;
  let priorPrint = [], filterTimer, idle;

  const narrow = window.matchMedia("(max-width: 760px)");
  let sample = false, readingY = 0;
  function catalog(open, restore = false) {
    const toggle = $("catalogToggle");
    if (open) {
      if (!document.body.classList.contains("browsing")) readingY = window.scrollY;
      window.scrollTo(0,0);
    }
    document.body.classList.toggle("browsing",open);
    toggle.setAttribute("aria-expanded",String(open));
    if (!open && restore) {
      toggle.focus({preventScroll:true});
      window.scrollTo(0,readingY);
    }
  }

  function warn(message = "") {
    $("error").textContent = message;
    $("error").hidden = !message;
    if (message) $("error").scrollIntoView({block:"nearest"});
  }

  function clearSecrets() {
    $("token").value = "";
    $("key").value = "";
    $("file").value = "";
    $("repo").value = "";
    $("goRepo").removeAttribute("href");
    $("goRepo").hidden = true;
    picked = null;
    $("fileName").textContent = "選取 library.kedu";
  }

  function mode(useCloud) {
    if (job) return;
    clearSecrets();
    warn();
    cloud = useCloud;
    $("localMode").setAttribute("aria-pressed", String(!cloud));
    $("gitMode").setAttribute("aria-pressed", String(cloud));
    $("fromGit").hidden = !cloud;
    $("fromLocal").hidden = cloud;
  }

  function pick(file) {
    if (!file || job) return;
    picked = null;
    warn();
    $("fileName").textContent = "選取 library.kedu";
    if (!/\.kedu$/i.test(file.name) || file.size < 36 || file.size > maxSize) {
      warn("請選擇 32 MiB 以內的 .kedu 加密筆記檔。");
      return;
    }
    picked = file;
    $("fileName").textContent = "已選取　" + file.name;
  }

  function decode(s) {
    return Uint8Array.from(atob(s.replaceAll("-", "+").replaceAll("_", "/")), c => c.charCodeAt(0));
  }

  async function decrypt(bytes, key) {
    if (bytes.length < 36 || !magic.every((v, i) => bytes[i] === v)) {
      throw new Hint("無法辨識筆記庫版本。請下載 library.kedu，勿使用 notes.enc。");
    }
    let raw;
    try {
      raw = new Uint8Array(await crypto.subtle.decrypt({
        name: "AES-GCM", iv: bytes.subarray(8, 20), additionalData: magic
      }, key, bytes.subarray(20)));
      const data = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(raw));
      if (data.version !== 1 || !Array.isArray(data.cards) || !data.cards.length ||
          data.cards.length > 10000 || data.cards.some(c => !c || !clean(c.title))) {
        throw new Hint("這份檔案沒有可閱讀的筆記或需更新版本。");
      }
      return data.cards;
    } finally { if (raw) raw.fill(0); }
  }

  async function readGitHub(repo, token, signal) {
    if (!repoId.test(repo)) throw new Hint("請填入完整私人倉庫名稱，格式為 帳號/Kedu-Sync-xxxxxx。");
    if (!/^github_pat_[A-Za-z0-9_]{25,250}$/.test(token)) {
      throw new Hint("請使用限定此倉庫的 GitHub 精細授權權杖，或下載檔案後改用本機模式。");
    }
    const base = "https://api.github.com/repos/" + repo;
    async function get(suffix) {
      const response = await fetch(base + suffix, {
        method: "GET", mode: "cors", cache: "no-store", credentials: "omit",
        redirect: "error", referrerPolicy: "no-referrer", signal,
        headers: {Authorization: "Bearer " + token, Accept: "application/vnd.github+json"}
      });
      if (!response.ok) {
        if (response.status === 404) throw new Hint("找不到可讀取的私人筆記。請確認倉庫、存取權和雲端同步結果。");
        if (response.status === 401 || response.status === 403) throw new Hint("GitHub 拒絕讀取。請確認唯讀權杖尚未過期，或稍後再試。");
        throw new Hint("GitHub 讀取失敗，請稍後重試。");
      }
      if (Number(response.headers.get("content-length")) > maxSize * 1.6) throw new Hint("檔案過大。");
      return response.json();
    }
    const info = await get("");
    if (info.private !== true || clean(info.full_name).toLowerCase() !== repo.toLowerCase()) {
      throw new Hint("只能讀取已核對的私人倉庫。");
    }
    const meta = await get("/contents/library.kedu?ref=kedu-data");
    if (meta.type !== "file" || meta.path !== "library.kedu" || !/^[0-9a-f]{40}$/.test(meta.sha) ||
        !Number.isSafeInteger(meta.size) || meta.size < 36 || meta.size > maxSize) {
      throw new Hint("未取得有效的加密筆記檔，請檢查檔案大小與名稱。");
    }
    const blob = meta.encoding === "base64" ? meta : await get("/git/blobs/" + meta.sha);
    if (blob.sha !== meta.sha || blob.encoding !== "base64" || blob.size !== meta.size ||
        !clean(blob.content) || blob.content.length > maxSize * 1.5) throw new Hint("GitHub 未回傳完整檔案。");
    const bytes = decode(blob.content);
    if (bytes.length !== meta.size) throw new Hint("筆記檔下載不完整，請重新開啟。");
    return bytes;
  }

  function loading(running) {
    for (const e of $("gate").querySelectorAll("button,input")) e.disabled = running;
    $("call").textContent = running ? "正在開啟…" : "解密並開啟";
  }

  async function openLibrary() {
    if (job) return;
    warn();
    if (!window.crypto?.subtle) {
      clearSecrets();
      warn("此瀏覽器無法使用安全解密。請透過 HTTPS 或本機檔案開啟。");
      return;
    }
    const task = job = new AbortController();
    const timer = setTimeout(() => task.abort(), 60000);
    loading(true);
    let rawKey, token = $("token").value.trim(), encoded = $("key").value.trim();
    $("key").value = $("token").value = "";
    try {
      if (!cloud && !picked) throw new Hint("請先選擇或拖入加密筆記檔，再輸入金鑰。");
      if (!/^[A-Za-z0-9_-]{43}=?$/.test(encoded)) throw new Hint("請貼上完整的筆記庫金鑰，請勿輸入密碼。");
      rawKey = decode(encoded);
      encoded = "";
      const key = await crypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["decrypt"]);
      rawKey.fill(0);
      const bytes = cloud ? await readGitHub($("repo").value.trim(), token, task.signal) :
                            new Uint8Array(await picked.arrayBuffer());
      token = "";
      const data = await decrypt(bytes, key);
      if (job !== task || task.signal.aborted) return;
      clearSecrets();
      load(data);
    } catch (e) {
      if (task !== job) return;
      warn(e instanceof Hint ? e.message : task.signal.aborted || e instanceof TypeError ?
        "無法讀取檔案。請確認連線與授權，或改用本機檔案。" :
        "解密失敗，請確認檔案和金鑰是否相符。");
    } finally {
      if (rawKey) rawKey.fill(0);
      token = encoded = "";
      clearTimeout(timer);
      if (task === job) { job = null; loading(false); }
    }
  }

  function node(tag, text, cls) {
    const n = document.createElement(tag);
    if (text) n.textContent = clean(text);
    if (cls) n.className = cls;
    return n;
  }

  function textOf(c) {
    const parts = [c.course, c.title, c.kind, c.provider];
    for (const p of [...list(c.points), ...list(c.quiz)]) {
      parts.push(p?.heading, p?.text, p?.example, p?.question);
      for (const pair of list(p?.refs)) parts.push(pair?.[0], pair?.[1]);
    }
    for (const pair of list(c.notices)) parts.push(pair?.[0], pair?.[1]);
    for (const line of list(c.transcript)) parts.push(line?.t, line?.text);
    return parts.map(clean).join(" ").toLowerCase();
  }

  function passage(label, text, cls) {
    const p = node("p", "", cls);
    p.append(node("b", label), node("span", text));
    return p;
  }

  function references(parent, p) {
    if (!list(p.refs).length) return;
    const d = node("details", "", "source");
    d.append(node("summary", "核對來源　" + p.refs.map(row => clean(row?.[0])).filter(Boolean).join("、")));
    for (const row of p.refs) d.append(passage(row?.[0], row?.[1]));
    parent.append(d);
  }

  function highlight(root, term) {
    if (!term) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const matches = [];
    while (walker.nextNode() && matches.length < 150) {
      const t = walker.currentNode;
      const offset = t.data.toLowerCase().indexOf(term);
      if (offset >= 0) matches.push([t, offset]);
    }
    for (const [t, offset] of matches) {
      for (let ancestor = t.parentElement; ancestor && ancestor !== root; ancestor = ancestor.parentElement) {
        if (ancestor.tagName === "DETAILS") ancestor.open = true;
      }
      t.replaceWith(document.createTextNode(t.data.slice(0,offset)),
        node("mark",t.data.slice(offset,offset+term.length)),document.createTextNode(t.data.slice(offset+term.length)));
    }
  }

  function jumpButton(label, target, cls) {
    // Never put lesson titles or search terms in the URL or browser history.
    const button = node("button",label,cls);
    button.onclick = () => {
      if (target.tagName === "DETAILS") target.open = true;
      const focus = target.tagName === "DETAILS" ? target.querySelector("summary") : target;
      focus.tabIndex = -1;
      focus.focus({preventScroll:true});
      if (focus.tagName === "SUMMARY") focus.removeAttribute("tabindex");
      target.scrollIntoView({block:"start"});
    };
    return button;
  }

  function explanation(point, term) {
    const body = node("p", "", "explanation");
    const text = clean(point.text), key = clean(point.emphasis).trim();
    const at = key ? text.indexOf(key) : -1;
    // A search may straddle the edges of bold text. Let search take precedence.
    if (at < 0 || (term && text.toLowerCase().includes(term))) {
      body.textContent = text;
    } else {
      body.append(text.slice(0,at), node("strong",key), text.slice(at+key.length));
    }
    return body;
  }

  function show(c) {
    const article = $("article");
    article.replaceChildren();
    $("print").disabled = !c;
    if (!c) {
      article.append(node("h2","沒有符合的筆記"), node("p","試著換個關鍵字，或選擇所有課程。","empty"));
      return;
    }
    if (sample) article.append(node("p","試讀範例　·　虛構教材","demoLabel"));
    article.append(node("p",[c.course,c.kind,c.provider].map(clean).filter(Boolean).join("　·　"),"meta"),node("h1",c.title));
    if (c.partial) article.append(node("p","本次逐字稿可能不完整，請核對原始錄影。","warning"));
    const notices = list(c.notices).filter(row => clean(row?.[0]).trim() && clean(row?.[1]).trim());
    if (notices.length) {
      const n = node("section","","warning notices");
      n.append(node("h2","課程事項"),node("small","請以校方公告為準"));
      for (const row of notices) n.append(passage(row[0],row[1]));
      article.append(n);
    }
    const term = $("query").value.trim().toLowerCase();
    const points = list(c.points).filter(p => clean(p?.text).trim());
    const quiz = list(c.quiz).filter(q => clean(q?.question).trim());
    const bar = node("nav","","jumpbar");
    bar.setAttribute("aria-label","本篇導覽");
    const outline = node("details","","outline");
    const topics = node("div","","topics");
    outline.append(node("summary","本篇目錄"),topics);
    article.append(bar,outline);

    if (points.length) {
      const title = node("h2","課堂重點","sectionTitle");
      bar.append(jumpButton("重點 " + points.length,title));
      const ol = node("ol","","points");
      article.append(title,ol);
      for (const [i,point] of points.entries()) {
        const li = node("li");
        const counter = String(i+1).padStart(2,"0");
        const heading = clean(point.heading).trim();
        const num = node("span",counter,"ordinal");
        num.setAttribute("aria-hidden","true");
        li.append(num);
        if (heading && heading !== point.text) {
          const h = node("h3",heading);
          li.append(h);
          const link = jumpButton("",li);
          link.append(node("small",counter),node("span",heading));
          topics.append(link);
        }
        li.append(explanation(point,term));
        const example = clean(point.example).trim();
        if (example && !point.text.includes(example)) li.append(passage("例子",example,"example"));
        references(li,point);
        ol.append(li);
      }
    }
    if (topics.childElementCount < 2) outline.remove();
    if (quiz.length) {
      const title = node("h2","自我檢查","sectionTitle");
      bar.append(jumpButton("自測 " + quiz.length,title));
      article.append(title);
      for (const q of quiz) {
        const d = node("details","","quiz");
        d.append(node("summary",q.question),node("p",q.text));
        references(d,q);
        article.append(d);
      }
    }
    if (list(c.transcript).length) {
      const d = node("details","","transcript");
      d.append(node("summary","逐字稿　·　" + c.transcript.length + " 段"));
      for (const line of c.transcript) d.append(passage(line?.t,line?.text,"quote"));
      bar.append(jumpButton("逐字稿",d));
      article.append(d);
    }
    if (bar.childElementCount < 2) bar.remove();
    const end = node("nav","","pager");
    end.setAttribute("aria-label","切換筆記");
    const current = $("lessons").querySelector('[data-index="' + cards.indexOf(c) + '"]');
    function step(b, label) {
      if (!b) return;
      const go = node("button",label);
      go.setAttribute("aria-label",label + "　" + b.lastChild.textContent);
      go.onclick = () => choose(cards[b.dataset.index],true);
      end.append(go);
    }
    step(current?.previousElementSibling,"← 上一篇");
    end.append(jumpButton("回到篇首 ↑",article,"backTop"));
    step(current?.nextElementSibling,"下一篇 →");
    article.append(end);
    highlight(article,term);
  }

  function choose(card, focus) {
    if (focus) {
      clearTimeout(filterTimer);
      catalog(false);
    }
    chosen = card;
    show(card);
    for (const b of $("lessons").children) b.setAttribute("aria-current",String(cards[b.dataset.index]===chosen));
    if (focus) {
      if (!narrow.matches) $("lessons").querySelector('[aria-current=true]')?.scrollIntoView({block:"nearest"});
      $("article").focus({preventScroll:true});
      $("article").scrollIntoView({block:"start"});
    }
  }

  function filter() {
    const word = $("query").value.trim().toLowerCase();
    const sidebar = $("lessons");
    sidebar.replaceChildren();
    let first = null, keep = false;
    for (const [i,c] of cards.entries()) {
      if ($("course").value && $("course").value !== clean(c.course)) continue;
      if (word && !textOf(c).includes(word)) continue;
      if (!first) first = c;
      if (chosen === c) keep = true;
      const b = node("button");
      b.append(node("small",[c.course,c.kind].map(clean).filter(Boolean).join(" · ")),node("span",c.title));
      b.dataset.index = String(i);
      sidebar.append(b);
    }
    $("count").textContent = sidebar.childElementCount + " 份筆記";
    $("noResults").hidden = !!first;
    readingY = 0;
    choose(keep ? chosen : first,false);
    if (cards.length && !$("reader").hidden) window.scrollTo(0,0);
  }

  function activity() {
    clearTimeout(idle);
    if (cards.length) idle = setTimeout(lock, 15*60*1000);
  }

  function load(data, demo = false) {
    sample = demo;
    document.body.classList.add("reading");
    $("lockLabel").textContent = demo ? "結束" : "鎖定";
    $("lock").setAttribute("aria-label",demo ? "結束試讀，開啟我的筆記" : "鎖定筆記庫");
    cards = data;
    const courses = [...new Set(cards.map(c => clean(c.course)).filter(Boolean))];
    $("course").replaceChildren(new Option("所有課程",""),...courses.map(name=>new Option(name,name)));
    $("query").value = "";
    filter();
    $("gate").hidden = $("privacy").hidden = true;
    $("reader").hidden = $("actions").hidden = false;
    $("article").focus({preventScroll:true});
    window.scrollTo(0,0);
    activity();
  }

  function lock() {
    const wasReading = !$("reader").hidden;
    const wasDemo = sample;
    sample = false;
    readingY = 0;
    catalog(false);
    document.body.classList.remove("reading","largeText");
    $("fontSize").setAttribute("aria-pressed","false");
    if (job) job.abort();
    job = null;
    clearTimeout(filterTimer);
    clearTimeout(idle);
    cards = priorPrint = [];
    chosen = null;
    $("query").value = "";
    for (const id of ["course","lessons","article","count"]) $(id).replaceChildren();
    $("reader").hidden = $("actions").hidden = true;
    $("gate").hidden = $("privacy").hidden = false;
    loading(false);
    mode(false);
    if (wasReading) $(wasDemo ? "demo" : "drop").focus({preventScroll:true});
    window.scrollTo(0,0);
  }

  // Two fictional lessons are shipped with the page. A preview never opens user files.
  function preview() {
    if (job || !$("reader").hidden) return;
    clearSecrets();
    warn();
    load([
      {course:"普通心理學", kind:"記憶", title:"為什麼重讀很多遍，考試還是想不起來？",
       points:[
        {heading:"熟悉感和回想是兩件事",text:"看著課本覺得每句話都很熟，可能是因為眼前有提示。把書闔上，試著用自己的話說一遍，才能知道哪些地方還想不起來。",emphasis:"用自己的話說一遍",example:"看到選項能認出答案，拿到空白考卷時卻想不起名詞。",refs:[["投影片 p.3","再認有現成的線索。回憶需要自己把訊息提取出來。"]]},
        {heading:"先試著答，再翻書核對",text:"讀完一小段，先不看筆記回答問題，再針對漏掉的地方複習。這種主動回想的練習稱為提取練習。",emphasis:"提取練習",refs:[["00:42","先寫下你記得的內容，再回去對照講義，補上少掉的那一塊。"]]}
       ],
       quiz:[{question:"同學闔上講義，寫下剛學到的三個概念。這是在練習什麼？",text:"提取練習。他在沒有講義提示的情況下，主動從記憶中找出答案。",refs:[["00:42","先寫下你記得的內容，再回去對照講義。"]]}],
       transcript:[{t:"00:12",text:"看著選項認得答案，和自己把答案寫出來，這兩件事需要的提示不一樣。"},{t:"00:42",text:"先寫下你記得的內容，再回去對照講義，補上少掉的那一塊。"}]},
      {course:"普通心理學",kind:"學習",title:"半小時的複習，怎麼分配？",
       points:[{heading:"把練習分散在不同天",text:"把複習時間拆開，每次隔一段時間再回想，通常比一次連續讀完更有利於長期記憶。",emphasis:"隔一段時間再回想",example:"週一、週三、週五各練習十分鐘，最後一天再核對前兩次容易遺漏的地方。",refs:[["投影片 p.6","在練習之間保留間隔，稱為分散練習。"]]}],
       quiz:[{question:"三次複習都安排在同一個晚上，還能怎麼調整？",text:"保留總時數，把其中兩次移到之後幾天，並在每次開始前先回想上一回的重點。"}]}
    ],true);
  }
  $("demo").onclick = preview;
  $("catalogToggle").onclick = () => {
    const open = !document.body.classList.contains("browsing");
    catalog(open,!open);
    if (open) $("course").focus({preventScroll:true});
  };
  narrow.addEventListener("change",() => catalog(false));
  $("fontSize").onclick = () => {
    const large = document.body.classList.toggle("largeText");
    $("fontSize").setAttribute("aria-pressed",String(large));
  };
  document.addEventListener("keydown",e => {
    if ($("reader").hidden || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "Escape" && document.body.classList.contains("browsing") && !(e.target === $("query") && $("query").value)) {
      catalog(false,true);
    }
    if (e.key === "/" && !e.target.matches("input,select,textarea")) {
      e.preventDefault();
      if (narrow.matches) catalog(true);
      $("query").focus();
    }
  });
  $("localMode").onclick = () => { if (cloud) mode(false); };
  $("gitMode").onclick = () => { if (!cloud) mode(true); };
  $("repo").oninput = () => {
    const repo = $("repo").value.trim();
    $("goRepo").hidden = !repoId.test(repo);
    $("goRepo").removeAttribute("href");
    if (!$("goRepo").hidden) $("goRepo").href = "https://github.com/" + repo + "/blob/kedu-data/library.kedu";
  };
  $("drop").onclick = () => $("file").click();
  $("file").onchange = e => { pick(e.target.files[0]); e.target.value = ""; };
  document.ondragover = e => e.preventDefault();
  document.ondrop = e => e.preventDefault();
  $("drop").ondragover = () => $("drop").classList.add("hover");
  $("drop").ondragleave = () => $("drop").classList.remove("hover");
  $("drop").ondrop = e => { $("drop").classList.remove("hover"); pick(e.dataTransfer.files[0]); };
  $("unlock").onclick = openLibrary;
  $("key").onkeydown = e => { if(e.key === "Enter") openLibrary(); };
  $("course").onchange = () => { clearTimeout(filterTimer); filter(); };
  $("query").onkeydown = e => {
    if (e.key === "Enter" && !e.isComposing) {
      clearTimeout(filterTimer);
      filter();
      if (chosen) choose(chosen,true);
    }
  };
  $("query").oninput = () => { clearTimeout(filterTimer); filterTimer = setTimeout(filter,120); };
  $("lock").onclick = lock;
  $("lessons").onclick = e => {
    const b = e.target.closest("button");
    if (b) choose(cards[b.dataset.index],true);
  };
  $("print").onclick = () => window.print();
  window.addEventListener("beforeprint", () => {
    priorPrint = Array.from($("article").querySelectorAll("details:not([open])"));
    for (const d of priorPrint) d.open = true;
  });
  window.addEventListener("afterprint", () => { for (const d of priorPrint) d.open = false; priorPrint = []; });
  for (const event of ["pointerdown","keydown","scroll"]) window.addEventListener(event,activity,{passive:true});
  window.addEventListener("pagehide",lock);
  window.addEventListener("pageshow", e => { if (e.persisted) lock(); });
  const demoRequested = window.location.hash === "#demo" && !window.location.search;
  if (window.location.hash || window.location.search) {
    try { history.replaceState(null,"",window.location.pathname); } catch (_) {}
  }
  lock();
  $("app").hidden = false;
  if (demoRequested) preview();
})();
