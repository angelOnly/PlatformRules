"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s).replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const pop = $("pop");
let overview, timer, debounce, requestId = 0, keyRequest = 0;
let currentHits = [], version, authenticated = false;

function toast(message) {
  clearTimeout(timer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  timer = setTimeout(() => $("toast").hidden = true, 3000);
}

async function api(path, method = "GET", data) {
  let response;
  try {
    response = await fetch("/api/" + path, {
      method, credentials: "same-origin", cache: "no-store",
      headers: {"X-CreatorBrain": "web", "Content-Type": "application/json"},
      body: data === undefined ? undefined : JSON.stringify(data),
    });
  } catch {
    throw new Error("连接中断，请检查服务后重试。");
  }
  const result = await response.json().catch(() => null);
  if (response.status === 401) showLogin("login", "请用原密码重新登录。");
  if (!response.ok || !result) throw new Error(result?.error || "请求失败，请重试。");
  return result;
}

function showLogin(mode, message = "") {
  const first = mode === "setup", blocked = mode === "blocked";
  authenticated = false;
  ++requestId; ++keyRequest;
  clearTimeout(debounce);
  pop.close();
  for (const id of ["head", "keys", "book", "toast"]) $(id).hidden = true;
  for (const id of ["results", "body", "clients", "toc", "pop"]) $(id).replaceChildren();
  $("q").value = "";
  $("auth").reset();
  $("login").hidden = false;
  $("credentials").hidden = blocked;
  $("password").disabled = blocked;
  $("confirmLabel").hidden = !first;
  $("confirmPassword").disabled = !first || blocked;
  $("confirmPassword").required = first;
  $("password").autocomplete = first ? "new-password" : "current-password";
  $("authError").textContent = message;
  if (blocked) {
    $("authTitle").textContent = "等待首次设置";
    $("authHint").textContent = "请先在运行知识库的电脑或指定设备上设置管理员密码，再回到这里点「刷新」。";
    $("submitAuth").textContent = "刷新";
    return;
  }
  $("authTitle").textContent = first ? "设置管理员密码" : "管理员登录";
  $("authHint").textContent = first ? "以后用这个密码登录，无需定期更换。" : "此浏览器会记住登录状态 30 天。";
  $("submitAuth").textContent = first ? "设置密码并登录" : "登录";
  $("password").focus();
}

async function start() {
  try {
    const status = await api("session");
    if (!status.ready) return showLogin(status.can_setup ? "setup" : "blocked");
    if (!status.authenticated) return showLogin("login");
    overview = await api("overview");
    authenticated = true;
    $("login").hidden = true;
    $("head").hidden = false;
    $("platform").replaceChildren(new Option("全部平台", ""));
    for (const p of overview.platforms) $("platform").add(new Option(p, p));
    $("group").replaceChildren(new Option("仅公共资料", ""));
    for (const g of overview.groups) $("group").add(new Option("公共资料 + " + g, g));
    $("group").hidden = !overview.groups.length;
    $("address").textContent = location.origin + "/mcp";
    route();
  } catch (error) {
    showLogin("login", error.message + " 请刷新页面。");
  }
}

$("auth").onsubmit = async event => {
  event.preventDefault();
  if ($("credentials").hidden) return start();
  const first = !$("confirmLabel").hidden, password = $("password").value;
  if (first && password !== $("confirmPassword").value) {
    $("authError").textContent = "两次输入的密码不同。";
    return;
  }
  $("submitAuth").disabled = true;
  try {
    await api(first ? "setup" : "login", "POST", {password});
    $("auth").reset();
    await start();
  } catch (error) {
    if (first && (await api("session").catch(() => null))?.ready) {
      showLogin("login", "管理员已设置，请直接登录。");
    } else {
      $("authError").textContent = error.message;
    }
  } finally {
    $("submitAuth").disabled = false;
  }
};
$("logout").onclick = async () => {
  try {
    await api("logout", "POST", {});
    history.replaceState(null, "", location.pathname);
    location.reload();
  } catch (error) { toast(error.message); }
};

// 筛选和篇号存于片段，刷新与浏览器回退时按相同范围重新查询。
function filters() {
  return {query: $("q").value.trim(), platform: $("platform").value || null,
          kind: $("kind").value || null, group: $("group").value || null};
}

function url(code) {
  const params = new URLSearchParams();
  for (const [key, val] of Object.entries({...filters(), code})) if (val) params.set(key, val);
  return "#library" + (params.size ? "?" + params : "");
}

function syncKinds() {
  const personal = $("kind").querySelector('option[value="个人案例"]');
  if ($("group").value && !personal) $("kind").add(new Option("个人案例", "个人案例"));
  if (!$("group").value && personal) personal.remove();
}

function route() {
  if (!authenticated) return;
  clearTimeout(debounce);
  ++requestId; ++keyRequest;
  if (pop.open) pop.close();
  const keys = location.hash === "#keys";
  $("library").classList.toggle("on", !keys);
  $("access").classList.toggle("on", keys);
  $("book").hidden = keys;
  $("keys").hidden = !keys;
  if (keys) return refreshKeys();
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  $("q").value = params.get("query") || "";
  $("platform").value = params.get("platform") || "";
  $("group").value = params.get("group") || "";
  syncKinds();
  $("kind").value = params.get("kind") || "";
  search(params.get("code"));
}

function changed() {
  syncKinds();
  history.replaceState(null, "", url());
  search();
}

function empty(element, message, retry) {
  element.innerHTML = '<div class="empty">' + esc(message) +
    (retry ? '<br><button class="text">重新查询</button>' : "") + "</div>";
  if (retry) element.querySelector("button").onclick = retry;
}

async function search(code) {
  const id = ++requestId, input = filters();
  $("book").classList.toggle("reading", !!code);
  $("count").textContent = "正在查询…";
  $("toolbar").hidden = true;
  $("results").replaceChildren();
  $("body").replaceChildren();
  try {
    const result = await api("search", "POST", input);
    if (id !== requestId) return;
    currentHits = result.hits;
    version = result.version;
    $("count").textContent = (input.query || input.kind || input.platform || input.group ? "找到 " : "公共资料 · ") + result.count + " 篇";
    if (!currentHits.length) {
      $("book").classList.remove("reading");
      empty($("results"), "没有匹配资料，换个关键词或清空筛选。");
      return;
    }
    for (const hit of currentHits) {
      const button = document.createElement("button");
      button.className = "doc";
      button.dataset.code = hit.code;
      button.innerHTML = '<span class="between"><span>' + esc(hit.kind) + '　·　<i>' + esc(hit.code) +
        '</i></span><span>' + esc(hit.verified) + '</span></span><b>' + esc(hit.title) + '</b>' +
        (hit.heading !== hit.title ? '<em>匹配章节 · ' + esc(hit.heading) + '</em>' : "");
      button.onclick = () => {
        if (location.hash !== url(hit.code)) history.pushState(null, "", url(hit.code));
        $("book").classList.add("reading");
        openArticle(hit);
      };
      $("results").append(button);
    }
    const hit = currentHits.find(h => h.code === code) || currentHits[0];
    $("results").scrollTop = 0;
    await openArticle(hit);
  } catch (error) {
    if (id !== requestId) return;
    $("book").classList.remove("reading");
    $("count").textContent = "查询失败";
    empty($("results"), error.message, () => search(code));
  }
}

function highlight(words) {
  const walker = document.createTreeWalker($("body"), NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    const word = words.find(w => w && n.nodeValue.toLowerCase().includes(w.toLowerCase()));
    if (!word) continue;
    const pos = n.nodeValue.toLowerCase().indexOf(word.toLowerCase());
    const mark = document.createElement("mark");
    mark.textContent = n.nodeValue.slice(pos, pos + word.length);
    n.replaceWith(n.nodeValue.slice(0, pos), mark, n.nodeValue.slice(pos + word.length));
  }
}

async function openArticle(hit) {
  const id = ++requestId;
  for (const el of $("results").children) el.classList.toggle("current", el.dataset.code === hit.code);
  $("toolbar").hidden = true;
  $("body").textContent = "正在读取…";
  try {
    const doc = await api("read", "POST", {code: hit.code, version, group: filters().group});
    if (id !== requestId) return;
    $("toolbar").hidden = false;
    $("crumb").textContent = doc.kind + "　/　" + doc.code;
    $("toc").replaceChildren(new Option("本篇目录", ""));
    for (const s of doc.sections) $("toc").add(new Option(s.heading, s.section_id));
    // 正文和来源链接由服务端禁用原生 HTML 后渲染，其他字段按纯文本处理。
    $("body").innerHTML = doc.html;
    const names = doc.platforms.length > 2 ? "覆盖 " + doc.platforms.length + " 个平台" : doc.platforms.join(" · ");
    $("body").querySelector("h1").insertAdjacentHTML("afterend",
      '<div class="meta"><span class="pill">' + esc(doc.kind) + '</span><span>复核于 ' +
      esc(doc.verified) + '</span><span>' + esc(names) + '</span></div>');
    for (const table of $("body").querySelectorAll("table")) {
      const wrap = document.createElement("div");
      wrap.className = "scroll";
      table.replaceWith(wrap);
      wrap.append(table);
    }
    if (filters().query) highlight([filters().query, ...hit.matched]);
    $("body").insertAdjacentHTML("beforeend", '<h2 id="sources">依据与出处</h2>' +
      doc.sources.map(s => '<div class="source"><span>' + esc(s.mark) + '</span><div>' + s.location +
        '<small>' + esc(s.supports) + '</small><small>发布或更新 ' + esc(s.published) +
        '　·　事件或生效 ' + esc(s.event) + '</small></div></div>').join(""));
    $("read").scrollTop = 0;
    if (hit.heading !== hit.title) $(hit.section_id)?.scrollIntoView({block: "start"});
  } catch (error) {
    if (id === requestId) empty($("body"), error.message, () => search(hit.code));
  }
}

$("toc").onchange = event => {
  if (event.target.value) $(event.target.value)?.scrollIntoView();
  event.target.selectedIndex = 0;
};
$("ref").onclick = () => $("sources")?.scrollIntoView();
$("size").onclick = () => {
  const large = $("read").classList.toggle("large");
  $("size").textContent = large ? "字号 －" : "字号 ＋";
};
$("q").oninput = () => {
  ++requestId;
  clearTimeout(debounce);
  debounce = setTimeout(changed, 160);
};
for (const id of ["kind", "group", "platform"]) $(id).onchange = changed;
$("clear").onclick = () => {
  clearTimeout(debounce);
  for (const id of ["q", "platform", "kind", "group"]) $(id).value = "";
  changed();
};
document.addEventListener("keydown", event => {
  if (event.key === "/" && !$("book").hidden && document.activeElement !== $("q")) {
    event.preventDefault();
    $("book").classList.remove("reading");
    $("q").focus();
  }
});
$("library").onclick = $("back").onclick = () => {
  history.pushState(null, "", url());
  route();
};
$("access").onclick = () => {
  if (location.hash === "#keys") refreshKeys();
  else location.hash = "keys";
};
window.onhashchange = route;

const states = {active: "使用中", disabled: "已停用", revoked: "已撤销"};
function action(label, onclick, css = "") {
  const button = document.createElement("button");
  button.textContent = label;
  button.className = css;
  button.onclick = onclick;
  return button;
}

async function refreshKeys() {
  const id = ++keyRequest;
  $("keyTable").hidden = true;
  $("empty").hidden = false;
  $("empty").textContent = "正在读取授权…";
  try {
    const {clients} = await api("keys");
    if (id !== keyRequest) return;
    $("clients").replaceChildren();
    $("keyTable").hidden = !clients.length;
    $("empty").hidden = !!clients.length;
    $("empty").textContent = "还没有授权。点击「新建授权」为第一个客户端生成 API Key。";
    for (const c of clients) {
      const row = $("clients").insertRow();
      const time = c.last_used ? new Date(c.last_used * 1000).toLocaleString("zh-CN", {hour12: false}) : "尚未使用";
      row.innerHTML = '<td class="keyrow"><b class="keyname">' + esc(c.name) +
        '</b><small class="id">••••' + esc(c.suffix) + '</small></td><td>' +
        (c.groups.length ? "公共资料 + " + esc(c.groups.join("、")) : "仅公共资料") +
        '</td><td class="state"><span class="pill ' + (c.state === "active" ? "" : "off") + '">' +
        states[c.state] + '</span></td><td><small>' + esc(time) + '</small></td><td class="ops"><div class="acts"></div></td>';
      const acts = row.querySelector(".acts");
      if (c.state === "revoked") {
        acts.innerHTML = "<small>已永久失效</small>";
      } else {
        acts.append(action("编辑", () => edit(c)), action(c.state === "active" ? "停用" : "启用",
          event => toggle(c, event.target)), action("撤销", () => revoke(c), "danger"));
      }
    }
  } catch (error) {
    if (id === keyRequest) empty($("empty"), error.message, refreshKeys);
  }
}

async function toggle(c, button) {
  button.disabled = true;
  const state = c.state === "active" ? "disabled" : "active";
  try {
    await api("keys/" + c.id, "PATCH", {state});
    await refreshKeys();
    toast(state === "active" ? "已恢复访问" : "已停用，下次请求将被拒绝");
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
}

function promptForm(title, fields, submit, confirm, danger = false) {
  pop.innerHTML = '<form id="editor"><h2>' + title + '</h2>' + fields +
    '<div id="formError" class="error" role="alert"></div><footer><button type="button" id="cancel" class="btn">取消</button>' +
    '<button class="btn ' + (danger ? "warn" : "primary") + '" id="save">' + submit + '</button></footer></form>';
  let saving = false;
  $("cancel").onclick = () => pop.close();
  pop.oncancel = e => { if (saving) e.preventDefault(); };
  $("editor").onsubmit = async e => {
    e.preventDefault();
    if (saving) return;
    saving = true;
    $("save").disabled = $("cancel").disabled = true;
    try {
      await confirm();
    } catch (error) {
      if ($("formError")) {
        $("formError").textContent = error.message;
        $("save").disabled = $("cancel").disabled = false;
      }
    } finally { saving = false; }
  };
  pop.showModal();
}

async function copy(value, button) {
  try {
    await navigator.clipboard.writeText(value);
    const original = button.textContent;
    button.textContent = "已复制";
    setTimeout(() => button.textContent = original, 1800);
  } catch {
    button.textContent = "请手动选中并复制";
  }
}

function edit(client) {
  const groups = overview.groups.map(g => '<label><input type="checkbox" name="group" value="' + esc(g) +
    '"' + (client?.groups.includes(g) ? " checked" : "") + '>' + esc(g) + '</label>').join("");
  promptForm(client ? "编辑授权" : "新建授权",
    '<p>每把密钥仅允许调用知识库的只读工具。</p><label>客户端名称<input id="clientName" required autofocus ' +
    'placeholder="例如，工作室电脑" value="' + esc(client?.name || "") + '"></label>' +
    '<fieldset><legend>可读范围</legend><small>默认仅公共资料。按需勾选可额外查看的个人案例组。</small>' +
    groups + '</fieldset>', client ? "保存更改" : "生成 API Key", async () => {
      const name = $("clientName").value.trim();
      const groups = new FormData($("editor")).getAll("group");
      if (client) {
        await api("keys/" + client.id, "PATCH", {name, groups});
        pop.close();
        toast("授权已更新");
      } else {
        const {token} = await api("keys", "POST", {name, groups});
        if (!pop.open) return;
        pop.innerHTML = '<h2>API Key 已创建</h2><p>' + esc(name) + ' · ' +
          (groups.length ? "公共资料 + " + esc(groups.join("、")) : "仅公共资料") +
          '</p><div class="token" id="token"></div><p>完整密钥仅显示这一次，请现在复制并妥善保存。遗失后需新建授权。</p>' +
          '<footer><button class="btn" id="copy">复制密钥</button><button class="btn primary" id="done">完成</button></footer>';
        $("token").textContent = token;
        $("copy").onclick = e => copy(token, e.target);
        $("done").onclick = () => pop.close();
      }
      await refreshKeys();
    });
}

function revoke(c) {
  promptForm("撤销这把密钥？", "<p>" + esc(c.name) + " 使用的密钥（尾号 " + esc(c.suffix) +
    "）将永久失效。临时暂停访问可以选择停用。</p>", "确认撤销", async () => {
      await api("keys/" + c.id, "DELETE");
      pop.close();
      await refreshKeys();
      toast("密钥已撤销");
    }, true);
}
pop.onclose = () => pop.replaceChildren();
$("new").onclick = () => edit();
$("copyAddress").onclick = e => copy($("address").textContent, e.target);
start();
