(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const {pages, lexicon} = JSON.parse(byId("search-data").textContent);
  const form = byId("search-form"), query = byId("query"), count = byId("count");
  const output = byId("results"), back = byId("back-search");
  const filters = ["platform", "stage", "kind", "topic", "month"].map(byId);
  const clean = s => s.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
  const unique = xs => Array.from(new Set(xs));
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function link(ref, text, cls) {
    const el = node("a", text, cls);
    el.href = "#" + ref;
    return el;
  }
  const dimensions = ["platforms", "stages", "kind", "topics", "months"];
  for (let i=0; i<dimensions.length; i++) {
    const key = dimensions[i];
    const values = unique(pages.flatMap(p => p[key]));
    if (key === "months") values.sort().reverse();
    if (key === "topics") values.sort((a,b) => a.localeCompare(b,"zh-CN"));
    for (const v of values) {
      const option = node("option", v);
      option.value = v;
      filters[i].append(option);
    }
  }
  // 在本机只读一次正文。依据表、跨篇导航和非在用附录不参与全文检索。
  let total = 0;
  for (const p of pages) {
    p.tagKeys = new Set(p.topics.map(clean));
    p.parts = p.refs.map(ref => {
      const head = byId(ref);
      const lines = [];
      for (let el=head.nextElementSibling; el && !/^(H[12]|FOOTER)$/.test(el.tagName); el=el.nextElementSibling) {
        const blocks = el.matches("table,ul,ol") ? el.querySelectorAll("tr,li") : [el];
        for (const block of blocks) {
          const row = block.tagName === "TR";
          const first = block.firstElementChild;
          const label = row || first?.tagName === "STRONG" ? first?.textContent.trim() : "";
          const scope = Object.hasOwn(lexicon.platforms,label) ? label : null;
          const text = block.textContent.replace(/〔\d+〕/g,"").replace(/\s+/g," ").trim();
          const chunks = row || scope ? [text] : text.split(/(?<=[。！？])/);
          for (const chunk of chunks) {
            if (chunk.trim()) lines.push({text:chunk.trim(), key:clean(chunk), scope});
          }
        }
      }
      total++;
      return {ref, heading:head.textContent, key:clean(head.textContent), lines,
              body:lines.map(l=>l.key).join(""), scoped:lines.some(l=>l.scope)};
    });
  }
  byId("size").textContent = pages.length + " 篇在用　·　" + total + " 个小节　·　离线检索";
  const aliases = Object.entries(lexicon.platforms).flatMap(([k,a]) => a.map(v => [v,k]));
  aliases.sort((a,b) => b[0].length-a[0].length);
  const names = new Map(aliases);
  const platformRE = new RegExp(aliases.map(([a]) => /^[a-z0-9]+$/.test(a)
    ? "(?<![a-z0-9])"+a+"(?![a-z0-9])" : a).join("|"), "g");
  function plan(text, platform) {
    const inferred = new Set();
    let rest = text.normalize("NFKC").toLowerCase().replace(/b\s+站/g,"b站").replace(platformRE, match => {
      inferred.add(names.get(match)); return " ";
    });
    if (inferred.size>1 && lexicon.connectors.includes(rest.trim())) rest="";
    let compact = clean(rest);
    const literal = s => s.match(/[a-z0-9\u3400-\u9fff]+/g)||[];
    let words = unique(literal(rest));
    if (words.length>1) words=[...words.filter(t=>t.length>1 && t!=="ai" && !/^\d+$/.test(t)
      && !lexicon.fillers.includes(t)),...literal(compact)];
    const direct = unique([...words,...(compact.match(new RegExp(lexicon.measures,"g"))||[]),
                           ...(rest.match(/[a-z][a-z0-9]*/g)||[]).filter(x => x.length>2)]);
    if (new RegExp(lexicon.few_views).test(compact)) compact+="没流量";
    const extra = new Set();
    for (const [triggers,words] of lexicon.intents) {
      const match = triggers.filter(w => compact.includes(w));
      if (match.length) [...match.filter(w=>!lexicon.generic.includes(w)),...words].forEach(w => extra.add(w));
    }
    const terms = [...direct, ...Array.from(extra).filter(w => !direct.includes(w))];
    return {direct, terms, scope:platform ? [platform] : [...inferred],
            invalid:!!(text.trim() && !direct.length && !inferred.size)};
  }
  function rank(p, s, request) {
    const {terms,direct,scope} = request;
    const only = p.dedicated[s.ref];
    if (only && scope.length && !scope.includes(only)) return null;
    const filtered = scope.length && s.scoped && p.kind==="平台规范";
    const lines = filtered ? s.lines.filter(l=>!l.scope || scope.includes(l.scope)) : s.lines;
    const body = filtered ? lines.map(l=>l.key).join("") : s.body;
    const overview = s.ref===p.refs[0];
    let score = 0;
    const matched = [];
    for (const word of terms) {
      const weight = Math.max(s.key.includes(word)?7:0, overview && p.tagKeys.has(word)?4:0,
        body.includes(word)?3:0, overview && word===p.code.toLowerCase()?12:0);
      if (weight) {
        score += weight * (direct.includes(word)?3:1);
        matched.push(word);
      }
    }
    if (!matched.length && terms.length) return null;
    if (scope.length && p.platforms.length===1) score+=3;
    if (scope.some(name => s.key.includes(clean(name)))) score+=2;
    return {s,score,matched,lines,scope};
  }
  function bestLine({lines,matched,scope}) {
    let best="", value=-1;
    for (const line of lines) {
      const hits = matched.filter(w => line.key.includes(w)).length * 2 + Number(scope.includes(line.scope));
      if (hits>value) {best=line.text; value=hits;}
    }
    return best;
  }
  function excerpt(line, words) {
    const para = node("p");
    if (!words.length) {para.textContent=line;return para;}
    // 允许“AI 配音”和“5 秒完播率”中间有空格。原文只用文本节点显示。
    const patterns = [...words].sort((a,b)=>b.length-a.length).map(word =>
      Array.from(word, char => char==="." ? "\\." : char).join("\\s*"));
    const parts = line.split(new RegExp("("+patterns.join("|")+")","ig"));
    parts.forEach((bit,i) => para.append(i%2 ? node("mark",bit) : document.createTextNode(bit)));
    return para;
  }
  function renderHit({page,parts}) {
    const card = node("div", "", "hit"), top = parts[0], s = top.s;
    card.dataset.kind = page.kind;
    const label = node("div","","hit-label");
    label.append(node("b",page.kind), node("span",page.platforms.join(" · ")),
                 node("span","复核 "+page.verified), node("span",page.code));
    const title = node("h3");
    title.append(link(s.ref,page.title));
    card.append(label,title);
    if (page.title !== s.heading) card.append(link(s.ref,"定位到「"+s.heading+"」","section-link"));
    card.append(excerpt(bestLine(top),top.matched));
    if (parts.length>1) {
      const more = node("details");
      more.append(node("summary","另有 "+(parts.length-1)+" 个相关小节"));
      for (const {s:part} of parts.slice(1)) more.append(link(part.ref,part.heading));
      card.append(more);
    }
    return card;
  }
  function render() {
    output.replaceChildren();
    const values = filters.map(el=>el.value||"");
    filters.forEach(el=>el.classList.toggle("active",Boolean(el.value)));
    if (!query.value.trim() && !values.some(Boolean)) {
      count.textContent="只查在用篇目。可按 / 开始，按 Esc 清空。待生效与历史记录请看附录。";
      back.hidden=true;
      return;
    }
    const req = plan(query.value,values[0]);
    const items = [];
    for (const page of pages) {
      if (req.invalid || (req.scope.length && !req.scope.some(name=>page.platforms.includes(name)))) continue;
      if (values.some((val,i) => val && ![page[dimensions[i]]].flat().includes(val))) continue;
      const candidates = req.terms.length ? page.parts : [page.parts[0]];
      const parts = candidates.map(s=>rank(page,s,req)).filter(Boolean).sort((a,b)=>b.score-a.score);
      if (parts.length) items.push({page,parts});
    }
    items.sort((a,b) => b.parts[0].score - a.parts[0].score || a.page.code.localeCompare(b.page.code));
    const prefix = req.scope.length ? req.scope.join("、")+"　·　" : "";
    count.textContent=prefix+(items.length
      ? "找到 "+items.length+" 篇　·　点标题直达原文。按相关性排序，案例不能单独证明违规。"
      : "没有匹配的在用篇目。试试换个说法或清空筛选。查不到不能证明平台允许。");
    const fragment=document.createDocumentFragment();
    for (const item of items) fragment.append(renderHit(item));
    output.append(fragment);
    updateBack();
  }
  function updateBack() {
    back.hidden = !output.childElementCount || byId("find").getBoundingClientRect().bottom>0;
  }
  function focusSearch() {
    byId("find").scrollIntoView({block:"start"});
    query.focus({preventScroll:true});
    query.select();
  }
  form.addEventListener("submit", event => {event.preventDefault();render();});
  // 原生 reset 事件触发时，浏览器尚未重置表单值。
  form.addEventListener("reset", event => {
    event.preventDefault();
    query.value="";
    for (const field of filters) field.selectedIndex=0;
    render();
  });
  query.addEventListener("input", event => {if (!event.isComposing) render();});
  query.addEventListener("compositionend", render);
  filters.forEach(el=>el.addEventListener("change",render));
  document.querySelectorAll(".sample-queries button").forEach(button => button.addEventListener("click", () => {
    form.reset();query.value=button.textContent;render();query.focus();
  }));
  byId("find-link").addEventListener("click",focusSearch);
  window.addEventListener("scroll", updateBack, {passive:true});
  document.addEventListener("keydown", event => {
    if (event.isComposing || event.ctrlKey || event.altKey || event.metaKey) return;
    if (event.key==="/" && !event.target.matches("input,textarea,select")) {
      event.preventDefault();focusSearch();
    } else if (event.key==="Escape" && form.contains(document.activeElement)) {
      event.preventDefault();form.reset();query.focus();
    }
  });
  render();
})();
