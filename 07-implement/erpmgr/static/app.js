/* erpmgr 화면: 로그인 → 권한(좌) · 결과 HTML(가운데) · Claude 대화(우) · 저장 승인 */
"use strict";
const TOKEN = document.querySelector('meta[name="erpmgr-token"]').content;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const S = {sess: null, chat: {session: null, run: null, after: 0, busy: false}, reportId: null, reports: [], apShown: null};

async function api(method, path, body) {
  const r = await fetch("/api" + path, {method, headers: {"Content-Type": "application/json", "X-Erpmgr-Token": TOKEN},
    body: body === undefined ? undefined : JSON.stringify(body)});
  const txt = await r.text();
  let d = null;
  try { d = txt ? JSON.parse(txt) : null; } catch { d = txt; }
  if (!r.ok) {
    const e = new Error((d && d.message) || `HTTP ${r.status}`);
    e.code = d && d.code; e.status = r.status;
    if (e.code === "NOT_LOGGED_IN" && S.sess) { S.sess = null; showLogin(e.message); }
    throw e;
  }
  return d;
}
function toast(msg, bad) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : "");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add("hidden"), 3500);
}

/* ================= 로그인 ================= */
async function loadServers(selectId) {
  const list = await api("GET", "/servers");
  const sel = $("#lgServer"); const prev = selectId ?? sel.value;
  sel.innerHTML = list.map(s => `<option value="${s.id}" data-login="${esc(s.last_login_id || "")}">${esc(s.name)}${s.is_prod ? " (운영)" : ""} — ${esc(s.url)}</option>`).join("");
  if (prev && list.some(s => String(s.id) === String(prev))) sel.value = prev;
  const last = JSON.parse(localStorage.getItem("erpmgr.lastServer") || "null");
  if (!prev && last && list.some(s => s.id === last)) sel.value = last;
  fillLoginId();
  return list;
}
function fillLoginId() {
  const o = $("#lgServer").selectedOptions[0];
  if (o && o.dataset.login && !$("#lgId").value) $("#lgId").value = o.dataset.login;
}
function showLogin(msg) {
  $("#app").classList.add("hidden"); $("#login").classList.remove("hidden");
  $("#mfaForm").classList.add("hidden"); $("#loginForm").classList.remove("hidden");
  $("#lgErr").textContent = msg || ""; $("#lgPw").value = "";
  loadServers().then(() => ($("#lgId").value ? $("#lgPw") : $("#lgId")).focus());
}
$("#lgServer").addEventListener("change", () => { $("#lgId").value = ""; fillLoginId(); });
$("#loginForm").addEventListener("submit", async e => {
  e.preventDefault(); $("#lgErr").textContent = ""; $("#btnLogin").disabled = true;
  try {
    const sid = +$("#lgServer").value;
    const r = await api("POST", "/login", {server_id: sid, login_id: $("#lgId").value, password: $("#lgPw").value});
    localStorage.setItem("erpmgr.lastServer", JSON.stringify(sid));
    $("#lgPw").value = "";
    if (r.mfaRequired) { $("#loginForm").classList.add("hidden"); $("#mfaForm").classList.remove("hidden"); $("#lgMfa").focus(); return; }
    enterApp(r);
  } catch (err) { $("#lgErr").textContent = err.message; }
  finally { $("#btnLogin").disabled = false; }
});
$("#mfaForm").addEventListener("submit", async e => {
  e.preventDefault(); $("#lgErr").textContent = "";
  try { enterApp(await api("POST", "/login/mfa", {code: $("#lgMfa").value})); }
  catch (err) { $("#lgErr").textContent = err.message; }
});
$("#btnMfaBack").onclick = () => showLogin();
$("#btnLogout").onclick = async () => { try { await api("POST", "/logout"); } catch {} S.sess = null; resetChat(); showLogin("로그아웃했습니다."); };

/* ================= 서버 관리 ================= */
async function renderServers() {
  const list = await api("GET", "/servers");
  $("#srvTable").innerHTML = "<tr><th>이름</th><th>주소</th><th>운영</th><th></th></tr>" + list.map(s =>
    `<tr><td>${esc(s.name)}</td><td>${esc(s.url)}</td><td>${s.is_prod ? "●" : ""}</td>
     <td><button class="ghost" data-ed="${s.id}">수정</button><button class="ghost" data-del="${s.id}">삭제</button></td></tr>`).join("");
  $$("[data-ed]", $("#srvTable")).forEach(b => b.onclick = () => {
    const s = list.find(x => x.id === +b.dataset.ed);
    $("#srvId").value = s.id; $("#srvName").value = s.name; $("#srvUrl").value = s.url; $("#srvProd").checked = !!s.is_prod;
  });
  $$("[data-del]", $("#srvTable")).forEach(b => b.onclick = async () => {
    if (!confirm("이 서버를 목록에서 지울까요?")) return;
    await api("DELETE", "/servers/" + b.dataset.del); renderServers(); loadServers();
  });
}
$("#btnServers").onclick = () => { $("#serversDlg").classList.remove("hidden"); renderServers(); };
$("#srvClose").onclick = () => $("#serversDlg").classList.add("hidden");
$("#srvForm").addEventListener("submit", async e => {
  e.preventDefault();
  const b = {name: $("#srvName").value, url: $("#srvUrl").value, is_prod: $("#srvProd").checked};
  try {
    const id = $("#srvId").value;
    const r = id ? await api("PUT", "/servers/" + id, b) : await api("POST", "/servers", b);
    $("#srvForm").reset(); $("#srvId").value = ""; renderServers(); loadServers(r.id);
  } catch (err) { toast(err.message, true); }
});

/* ================= 메인 / 권한 ================= */
function enterApp(sess) {
  S.sess = sess;
  $("#login").classList.add("hidden"); $("#app").classList.remove("hidden");
  renderSession();
  refreshReports(true).then(loadWindows);
  claudeStatusLine();
}
function renderSession() {
  const {me, server, menuIndex, apiCounts, claudeWrite} = S.sess;
  $("#topServer").textContent = server.name + (server.is_prod && !server.name.includes("운영") ? " · 운영" : "");
  $("#topServer").className = "chip" + (server.is_prod ? " prod" : "");
  $("#topUser").textContent = `${me.userName} (${me.loginId})`;
  $("#meAvatar").textContent = (me.userName || "?").slice(0, 1);
  $("#meName").textContent = me.userName;
  $("#meCompany").textContent = (me.company && me.company.name) || "";
  $("#respSel").innerHTML = (me.responsibilities || []).map(r =>
    `<option value="${esc(r.code)}" ${r.code === me.activeRole ? "selected" : ""}>${esc(r.name)} (${esc(r.code)})</option>`).join("");
  $("#meCorps").textContent = me.allowedCorps && me.allowedCorps.length ? me.allowedCorps.join(", ") : "전체";
  $("#meMode").textContent = me.readOnly ? "읽기 전용" : "조회·저장";
  $$("#writeSeg button").forEach(b => b.classList.toggle("on", b.dataset.v === claudeWrite));
  renderTree(me.menus || [], apiCounts || {});
  renderSamples(menuIndex);
}
function renderTree(menus, counts) {
  const f = $("#menuFilter").value.trim().toLowerCase();
  const out = [];
  const leafHtml = (n, depth) => {
    const c = counts[n.code] || {read: 0, write: 0};
    const none = !c.read && !c.write;
    return `<div class="item ${none ? "none" : ""}" data-code="${esc(n.code)}" data-name="${esc(n.name)}" style="padding-left:${10 + depth * 12}px"
      title="${esc(n.code)} · 조회 API ${c.read} · 저장 API ${c.write}"><span class="nm">${esc(n.name)}</span>
      <span class="cnt">${c.read ? `<b>${c.read}</b>` : ""}${c.write ? ` / <i>${c.write}</i>` : ""}</span></div>`;
  };
  const walk = (nodes, depth) => {
    for (const n of nodes) {
      const kids = n.children || [];
      if (kids.length) {
        const inner = []; const save = out.length;
        walk(kids, depth + 1);
        const chunk = out.splice(save);
        if (chunk.length) out.push(`<div class="grp" style="padding-left:${6 + depth * 12}px">${esc(n.name)}</div><div class="kids">${chunk.join("")}</div>`);
        void inner;
      } else if (!f || n.name.toLowerCase().includes(f) || n.code.includes(f)) {
        out.push(leafHtml(n, depth));
      }
    }
  };
  walk(menus, 0);
  const self = counts.self;
  if (self && (!f || "본인 업무".includes(f)))
    out.push(`<div class="grp">본인 업무</div><div class="kids"><div class="item" data-code="self" data-name="본인 업무(결재·근태·신청)" style="padding-left:10px">
      <span class="nm">결재함·내 근태·신청</span><span class="cnt"><b>${self.read}</b>${self.write ? ` / <i>${self.write}</i>` : ""}</span></div></div>`);
  $("#menuTree").innerHTML = out.join("") || `<p class="hint">이 권한에는 쓸 수 있는 메뉴가 없습니다.</p>`;
  $$("#menuTree .grp").forEach(g => g.onclick = () => { g.classList.toggle("closed"); g.nextElementSibling.classList.toggle("hidden"); });
  $$("#menuTree .item").forEach(it => it.onclick = () => {
    const t = $("#chatText");
    t.value = `[${it.dataset.name}] 메뉴에서 `; t.focus(); t.setSelectionRange(t.value.length, t.value.length);
  });
}
$("#menuFilter").addEventListener("input", () => S.sess && renderTree(S.sess.me.menus || [], S.sess.apiCounts || {}));
function renderSamples(idx) {
  const names = Object.values(idx || {}).filter(m => m.path).map(m => m.name);
  const pick = [];
  const want = [["사원", "재직 중인 사원 수를 부서별로 막대 차트로 보여줘"], ["부서", "부서 목록과 인원을 표로 보여줘"],
    ["급여대장", "지난달 급여대장 합계를 항목별로 요약해줘"], ["휴가", "이번 달 휴가 신청 현황을 보여줘"],
    ["근태", "이번 주 근태 이상자를 보여줘"], ["공통코드", "공통코드 그룹 목록을 보여줘"]];
  for (const [k, q] of want) if (names.some(n => n.includes(k))) pick.push(q);
  pick.push("내 권한으로 할 수 있는 일을 정리해줘");
  $("#samples").innerHTML = pick.slice(0, 6).map(q => `<button>${esc(q)}</button>`).join("");
  $$("#samples button").forEach(b => b.onclick = () => { $("#chatText").value = b.textContent; sendChat(); });
}
$("#respSel").addEventListener("change", async e => {
  try { S.sess = await api("PUT", "/session/responsibility", {role_code: e.target.value}); renderSession();
    toast("권한을 바꿨습니다: " + e.target.selectedOptions[0].textContent + " — Claude 도 이 권한으로만 동작합니다."); }
  catch (err) { toast(err.message, true); renderSession(); }
});
$$("#writeSeg button").forEach(b => b.onclick = async () => {
  if (b.dataset.v === "auto" && !confirm("자동 저장: Claude 가 승인 없이 ERP 데이터를 바로 저장합니다. 켤까요?")) return;
  const r = await api("PUT", "/settings", {claude_write: b.dataset.v});
  S.sess.claudeWrite = r.claude_write; renderSession();
});
setInterval(async () => { if (S.sess) { try { S.sess = await api("GET", "/session?refresh=true"); } catch {} } }, 4 * 60 * 1000);

/* ================= 결과(HTML 보고서) ================= */
$$(".tab").forEach(t => t.onclick = () => {
  $$(".tab").forEach(x => x.classList.toggle("on", x === t));
  $("#paneResult").classList.toggle("hidden", t.dataset.tab !== "result");
  $("#paneHistory").classList.toggle("hidden", t.dataset.tab !== "history");
  if (t.dataset.tab === "history") loadHistory();
});
/* 결과 '창': 결과가 생길 때마다 지금 창 아래에 쌓는다. '＋ 새 창'을 누르면 빈 창에서 다시 시작한다.
   창 목록은 서버 설정(result_windows)에 저장 → 다시 실행해도 이어진다. */
S.win = {current: null, items: []}; S.html = {};
const curWin = () => S.win.items.find(w => w.id === S.win.current);
function saveWindows() { api("PUT", "/settings", {result_windows: S.win}).catch(() => {}); }
function makeWindow() {
  const w = {id: "w" + Date.now().toString(36), created: Date.now() / 1000, reports: []};
  S.win.items.push(w); S.win.items = S.win.items.slice(-50); S.win.current = w.id; return w;
}
function newWindow() {
  const c = curWin();
  if (!(c && !c.reports.length)) makeWindow();          // 지금 창이 비어 있으면 그대로 쓴다
  saveWindows(); renderWindow(); renderWinSel();
  $$(".tab")[0].click();
  toast("새 창을 열었습니다. 이후 결과는 이 창에 쌓입니다.");
}
$("#btnNewWin").onclick = newWindow;
async function loadWindows() {
  try { const st = await api("GET", "/settings"); S.win = st.result_windows || {current: null, items: []}; } catch {}
  if (!curWin()) makeWindow();
  renderWindow(); renderWinSel();
}
const reportMeta = id => S.reports.find(r => r.id === id);
const fmtTime = sec => { const t = new Date(sec * 1000); return `${t.toLocaleDateString()} ${t.toLocaleTimeString().slice(0, -3)}`; };
function winLabel(w, i) {
  const first = w.reports.length ? (reportMeta(w.reports[0]) || {}).title || "" : "비어 있음";
  return `창 ${i + 1} · ${fmtTime(w.created)} · ${first}${w.reports.length > 1 ? ` 외 ${w.reports.length - 1}건` : ""}`;
}
function renderWinSel() {
  const sel = $("#winSel");
  const wins = S.win.items.map((w, i) => ({w, i})).reverse();
  const html = `<optgroup label="결과 창 (${wins.length})">` + wins.map(({w, i}) =>
      `<option value="win:${esc(w.id)}">${w.id === S.win.current ? "▶ " : ""}${esc(winLabel(w, i))}</option>`).join("") + "</optgroup>" +
    `<optgroup label="이전 결과 — 고르면 지금 창에 추가">` + S.reports.slice(0, 50).map(r =>
      `<option value="rep:${esc(r.id)}">${fmtTime(r.created)} · ${esc(r.title)}</option>`).join("") + "</optgroup>";
  if (html !== S.winSelHtml) { S.winSelHtml = html; sel.innerHTML = html; }   // 그대로면 다시 그리지 않는다(펼친 목록이 닫히지 않게)
  sel.value = "win:" + S.win.current;
}
$("#winSel").addEventListener("change", e => {
  const k = e.target.value.slice(0, 3), id = e.target.value.slice(4);
  if (k === "win") { S.win.current = id; saveWindows(); renderWindow(); renderWinSel(); }
  else if (k === "rep") { addToWindow(id); }
});
async function refreshReports(initial) {
  let d; try { d = await api("GET", "/reports"); } catch { return; }
  S.reports = d.items;
  const lid = d.latest && d.latest.id;
  if (initial) { S.latestSeen = lid; renderWinSel(); return; }
  if (lid && lid !== S.latestSeen) { S.latestSeen = lid; addToWindow(lid); }   // 새 결과 → 지금 창 아래에 쌓기
  else renderWinSel();
}
async function fetchReport(id) {
  if (S.html[id] != null) return S.html[id];
  const r = await fetch("/api/reports/" + encodeURIComponent(id), {headers: {"X-Erpmgr-Token": TOKEN}});
  if (!r.ok) return null;
  return (S.html[id] = await r.text());
}
/* sandbox iframe(다른 출처)은 높이를 직접 못 읽으므로, 문서 안에서 높이를 알려 주게 한다 */
const SIZER = `<script>(function(){var l=0;function s(){var h=Math.max(document.documentElement.scrollHeight,document.body?document.body.scrollHeight:0);if(h!==l){l=h;parent.postMessage({erpmgrH:h},"*");}}addEventListener("load",s);try{new ResizeObserver(s).observe(document.documentElement);}catch(e){}setTimeout(s,200);setTimeout(s,1000);})();<\/script>`;
window.addEventListener("message", e => {
  if (!e.data || typeof e.data.erpmgrH !== "number") return;
  const f = $$("#reportStack iframe").find(x => x.contentWindow === e.source);
  if (!f) return;
  const h = Math.min(Math.max(Math.ceil(e.data.erpmgrH), 120), 20000);
  if (h !== f.clientHeight) f.style.height = h + "px";    // 100% 높이 문서는 같은 값이 와서 더 늘지 않는다
});
function blockEl(id) {
  const m = reportMeta(id) || {title: id, created: Date.now() / 1000};
  const el = document.createElement("div"); el.className = "rblock"; el.dataset.id = id;
  el.innerHTML = `<div class="rhead"><b>${esc(m.title)}</b><small>${fmtTime(m.created)}</small><span class="grow"></span>
    <button class="ghost" data-a="open" title="브라우저로 열기">↗ 열기</button><button class="ghost" data-a="save" title="HTML 저장">⤓ 저장</button>
    <button class="ghost" data-a="del" title="이 창에서 빼기">✕</button></div>
    <iframe sandbox="allow-scripts" title="${esc(m.title)}"></iframe>`;
  fetchReport(id).then(h => {
    if (h == null) { $("iframe", el).outerHTML = `<p class="hint pad">결과 파일을 찾지 못했습니다(오래되어 정리되었을 수 있습니다).</p>`; return; }
    $("iframe", el).srcdoc = /<\/body>/i.test(h) ? h.replace(/<\/body>(?![\s\S]*<\/body>)/i, SIZER + "</body>") : h + SIZER;
  });
  $("[data-a=open]", el).onclick = () => openReport(id);
  $("[data-a=save]", el).onclick = () => saveReport(id);
  $("[data-a=del]", el).onclick = () => {
    const w = curWin(); w.reports = w.reports.filter(x => x !== id);
    el.parentNode.removeChild(el); saveWindows(); renderWinSel(); updEmpty();
  };
  return el;
}
function updEmpty() { $("#reportEmpty").classList.toggle("hidden", !!(curWin() && curWin().reports.length)); }
function renderWindow() {
  const st = $("#reportStack"); st.innerHTML = "";
  for (const id of (curWin() || {reports: []}).reports) st.appendChild(blockEl(id));
  updEmpty(); setTimeout(() => { st.scrollTop = st.scrollHeight; }, 300);
}
function addToWindow(id) {
  if (!id) return;
  const w = curWin() || makeWindow();
  $$(".tab")[0].click();
  const st = $("#reportStack");
  let el = $$(".rblock", st).find(x => x.dataset.id === id);
  if (!el) { w.reports.push(id); el = blockEl(id); st.appendChild(el); saveWindows(); }
  updEmpty(); renderWinSel();
  setTimeout(() => el.scrollIntoView({behavior: "smooth", block: "start"}), 60);
}
const showReport = addToWindow;
async function openReport(id) {
  const r = reportMeta(id);
  if (window.pywebview && r) return window.pywebview.api.open_path(r.file);
  const h = await fetchReport(id); if (h == null) return toast("열 결과가 없습니다.");
  window.open("about:blank").document.write(h);
}
async function saveReport(id) {
  const h = await fetchReport(id); if (h == null) return toast("저장할 결과가 없습니다.");
  const name = id + ".html";
  if (window.pywebview) {
    const b64 = btoa(unescape(encodeURIComponent(h)));
    const p = await window.pywebview.api.save_file(name, b64); if (p) toast("저장했습니다: " + p);
  } else {
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([h], {type: "text/html"})); a.download = name; a.click();
  }
}
setInterval(() => { if (S.sess) refreshReports(false); }, 2000);

/* ================= 호출 이력 ================= */
async function loadHistory() {
  const rows = await api("GET", "/history?limit=300" + ($("#histActor").value ? "&actor=" + $("#histActor").value : ""));
  $("#histTable").innerHTML = "<tr><th>시각</th><th>주체</th><th>권한</th><th>메서드</th><th>경로</th><th>상태</th><th>ms</th><th>메모</th></tr>" +
    rows.map(r => `<tr><td>${esc(r.ts.replace("T", " "))}</td><td>${r.actor === "claude" ? "Claude" : "사용자"}</td><td>${esc(r.role || "")}</td>
      <td>${esc(r.method)}</td><td>${esc(r.path)}</td><td class="${r.ok ? "ok" : "bad"}">${r.status ?? "차단"}</td><td>${r.ms ?? ""}</td>
      <td title="${esc(r.note || "")}">${esc((r.note || "").slice(0, 60))}</td></tr>`).join("");
}
$("#btnHistReload").onclick = loadHistory; $("#histActor").onchange = loadHistory;

/* ================= 저장 승인 ================= */
async function pollApprovals() {
  if (!S.sess) return;
  let list; try { list = await api("GET", "/approvals"); } catch { return; }
  const a = list[0];
  if (!a) { $("#approval").classList.add("hidden"); S.apShown = null; return; }
  $("#apLeft").textContent = `${Math.floor(a.left / 60)}분 ${a.left % 60}초 안에 승인하지 않으면 취소됩니다` + (list.length > 1 ? ` · 대기 ${list.length}건` : "");
  if (S.apShown === a.id) return;
  S.apShown = a.id;
  const op = a.op;
  const q = Object.keys(op.query || {}).length ? JSON.stringify(op.query) : "";
  $("#apBody").innerHTML = `<div class="ap-row">
    <span>요청</span><div><span class="ap-m ${esc(op.method)}">${esc(op.method)}</span><code>${esc(op.path)}</code></div>
    <span>메뉴</span><div>${esc((op.menuNames || []).join(", ") || "본인 업무")}</div>
    <span>ERP</span><div>${esc(op.server)}${op.isProd ? ' <span class="chip prod">운영</span>' : ""}</div>
    ${op.note ? `<span>내용</span><div><b>${esc(op.note)}</b></div>` : ""}
    ${q ? `<span>인자</span><div><code>${esc(q)}</code></div>` : ""}</div>
    ${op.body != null ? `<pre class="code">${esc(JSON.stringify(op.body, null, 2))}</pre>` : ""}`;
  $("#approval").classList.remove("hidden");
  $("#apApprove").onclick = () => decide(a.id, true);
  $("#apReject").onclick = () => decide(a.id, false);
}
async function decide(id, ok) {
  try { await api("POST", "/approvals/" + id, {approve: ok}); } catch (e) { toast(e.message, true); }
  S.apShown = null; $("#approval").classList.add("hidden"); pollApprovals();
}
setInterval(pollApprovals, 1200);

/* ================= Claude 대화 ================= */
function md(src) {
  const blocks = []; let s = String(src || "");
  s = s.replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) => { blocks.push({lang, code}); return `\u0000${blocks.length - 1}\u0000`; });
  s = esc(s);
  s = s.replace(/^### (.*)$/gm, "<h4>$1</h4>").replace(/^## (.*)$/gm, "<h4>$1</h4>").replace(/^# (.*)$/gm, "<h3>$1</h3>");
  s = s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
  // 표
  s = s.replace(/((?:^\|.*\|\s*$\n?)+)/gm, tbl => {
    const rows = tbl.trim().split("\n").filter(r => !/^\|\s*:?-+/.test(r));
    return "<table>" + rows.map((r, i) => "<tr>" + r.trim().replace(/^\||\|$/g, "").split("|").map(c => i ? `<td>${c.trim()}</td>` : `<th>${c.trim()}</th>`).join("") + "</tr>").join("") + "</table>";
  });
  s = s.replace(/((?:^[-*] .*$\n?)+)/gm, l => "<ul>" + l.trim().split("\n").map(x => `<li>${x.replace(/^[-*] /, "")}</li>`).join("") + "</ul>");
  s = s.split(/\n{2,}/).map(p => /^\s*<(table|ul|h3|h4)/.test(p) || p.includes("\u0000") ? p : `<p>${p.replace(/\n/g, "<br>")}</p>`).join("");
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => {
    const b = blocks[+i];
    if (b.lang === "html") {
      const key = "h" + (++md.seq); md.html[key] = b.code;
      return `<div><button class="ghost" data-html="${key}">결과 영역에 표시</button></div><pre><code>${esc(b.code.slice(0, 600))}${b.code.length > 600 ? "\n…" : ""}</code></pre>`;
    }
    return `<pre><code>${esc(b.code)}</code></pre>`;
  });
}
md.seq = 0; md.html = {};
function chatAdd(cls, html) {
  const d = document.createElement("div"); d.className = "msg " + cls; d.innerHTML = html;
  $("#chatLog").appendChild(d); $("#chatLog").scrollTop = 1e9; return d;
}
function resetChat() {
  S.chat = {session: null, run: null, after: 0, busy: false};
  $("#chatLog").innerHTML = ""; setBusy(false);
  chatAdd("sys", "현재 권한 안에서 ERP 데이터를 조회·저장합니다. 저장은 '확인 후' 모드에서 승인 카드가 뜹니다.");
}
function setBusy(b) {
  S.chat.busy = b; $("#btnSend").disabled = b; $("#btnStop").classList.toggle("hidden", !b);
  $("#chatHint").textContent = b ? "Claude 가 작업 중…" : "";
}
async function claudeStatusLine() {
  try { const st = await api("GET", "/claude/status");
    $("#chatStatus").textContent = st.claude ? (st.version || "Claude Code") : "Claude Code 없음 — 플러그인 버튼 참고";
    S.claude = st; } catch {}
}
$("#btnNewChat").onclick = resetChat;
$("#chatText").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
$("#chatForm").addEventListener("submit", e => { e.preventDefault(); sendChat(); });
$("#btnStop").onclick = () => S.chat.run && api("POST", `/claude/chat/${S.chat.run}/stop`).catch(() => {});

async function sendChat() {
  const text = $("#chatText").value.trim();
  if (!text || S.chat.busy) return;
  $("#chatText").value = "";
  chatAdd("user", esc(text));
  setBusy(true);
  try {
    const r = await api("POST", "/claude/chat", {message: text, session: S.chat.session});
    S.chat.run = r.run; S.chat.after = 0; S.chat.cur = null; S.chat.tools = {};
    pollChat();
  } catch (e) { chatAdd("err", esc(e.message)); setBusy(false); }
}
async function pollChat() {
  const rid = S.chat.run;
  let d;
  try { d = await api("GET", `/claude/chat/${rid}?after=${S.chat.after}`); }
  catch (e) { chatAdd("err", esc(e.message)); setBusy(false); return; }
  for (const ev of d.events) handleEv(ev);
  S.chat.after = d.next;
  if (d.session) S.chat.session = d.session;
  if (d.done) { finishText(); setBusy(false); refreshReports(false); return; }
  setTimeout(pollChat, 350);
}
function finishText() {
  const c = S.chat.cur; if (!c) return;
  c.el.classList.remove("cursor"); c.el.innerHTML = md(c.text); bindHtmlButtons(c.el); S.chat.cur = null;
}
function handleEv(ev) {
  if (ev.t === "text") {
    if (!S.chat.cur) S.chat.cur = {el: chatAdd("bot cursor", ""), text: ""};
    S.chat.cur.text += ev.d; S.chat.cur.el.innerHTML = md(S.chat.cur.text); $("#chatLog").scrollTop = 1e9;
  } else if (ev.t === "turn") {
    finishText();
  } else if (ev.t === "tool") {
    finishText();
    const el = document.createElement("details"); el.className = "tool";
    el.innerHTML = `<summary><span class="tn">${esc(toolLabel(ev.name))}</span><span class="ta">${esc(toolArg(ev.name, ev.input))}</span><span class="st run">실행 중</span></summary><div class="tb"><pre>${esc(ev.input)}</pre></div>`;
    $("#chatLog").appendChild(el); $("#chatLog").scrollTop = 1e9;
    S.chat.tools[ev.id] = {el, name: ev.name, input: ev.input};
  } else if (ev.t === "tool_result") {
    const t = S.chat.tools[ev.id]; if (!t) return;
    const st = $(".st", t.el); st.className = "st " + (ev.error ? "bad" : "ok"); st.textContent = ev.error ? "실패" : "완료";
    $(".tb", t.el).innerHTML = renderToolResult(t, ev.text, ev.error);
    if (ev.error) t.el.open = true;
    bindToolActs(t.el);
    if (t.name === "erp_show_html") refreshReports(false);
  } else if (ev.t === "result") {
    finishText();
    if (!ev.ok && ev.text) chatAdd("err", esc(ev.text));
  }
}
const LABELS = {erp_whoami: "권한 확인", erp_find_apis: "API 찾기", erp_describe_api: "API 확인", erp_get: "조회", erp_save: "저장", erp_show_html: "결과 표시"};
function toolLabel(n) { return LABELS[n] || n; }
function toolArg(n, input) {
  try { const a = JSON.parse(input);
    if (n === "erp_get" || n === "erp_save") return `${a.method || "GET"} ${a.path}${a.query ? " " + JSON.stringify(a.query) : ""}`;
    if (n === "erp_find_apis") return [a.query, a.menu].filter(Boolean).join(" · ");
    if (n === "erp_show_html") return a.title || "";
    return a.path || "";
  } catch { return ""; }
}
/* 조회 결과 JSON → 미니 표 + '결과 영역에 표로' */
function extractRows(data) {
  if (Array.isArray(data)) return data;
  if (data && typeof data === "object") {
    for (const k of ["content", "items", "rows", "list", "data", "results", "records"]) if (Array.isArray(data[k])) return data[k];
    for (const v of Object.values(data)) if (Array.isArray(v) && v.length && typeof v[0] === "object") return v;
  }
  return null;
}
function renderToolResult(t, text, err) {
  let html = "";
  if (!err && t.name === "erp_get") {
    const nl = text.indexOf("\n");
    try {
      const data = JSON.parse(text.slice(nl + 1));
      const rows = extractRows(data);
      if (rows && rows.length && typeof rows[0] === "object") {
        t.rows = rows; t.title = text.slice(0, nl);
        const cols = Object.keys(rows[0]).slice(0, 8);
        html += `<div class="hint">${rows.length}행</div><table class="mini"><tr>${cols.map(c => `<th>${esc(c)}</th>`).join("")}</tr>` +
          rows.slice(0, 15).map(r => `<tr>${cols.map(c => `<td>${esc(fmtCell(r[c]))}</td>`).join("")}</tr>`).join("") + "</table>" +
          `<div class="acts"><button data-act="table">결과 영역에 표로 보기</button></div>`;
      }
    } catch {}
  }
  return html + `<pre>${esc(text.length > 6000 ? text.slice(0, 6000) + "\n…" : text)}</pre>`;
}
function fmtCell(v) { return v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v); }
function bindToolActs(el) {
  $$("[data-act=table]", el).forEach(b => b.onclick = async () => {
    const t = Object.values(S.chat.tools).find(x => x.el === el);
    const rows = t.rows; const cols = [...new Set(rows.flatMap(r => Object.keys(r)))];
    const num = c => rows.every(r => r[c] == null || typeof r[c] === "number");
    const html = `<h1>${esc(t.title.replace(/^HTTP \d+ /, ""))}</h1><div class="sub">${rows.length}행 · ${new Date().toLocaleString()}</div>
      <table><tr>${cols.map(c => `<th class="${num(c) ? "num" : ""}">${esc(c)}</th>`).join("")}</tr>${rows.map(r => `<tr>${cols.map(c =>
      `<td class="${num(c) ? "num" : ""}">${esc(typeof r[c] === "number" ? r[c].toLocaleString() : fmtCell(r[c]))}</td>`).join("")}</tr>`).join("")}</table>`;
    const r = await api("POST", "/mcp/html", {title: "조회 결과", html}); showReport(r.id); refreshReports(false);
  });
}
function bindHtmlButtons(el) {
  $$("[data-html]", el).forEach(b => b.onclick = async () => {
    const r = await api("POST", "/mcp/html", {title: "Claude 결과", html: md.html[b.dataset.html]}); showReport(r.id);
  });
}

/* ================= 플러그인 ================= */
$("#btnPlugin").onclick = async () => {
  $("#pluginDlg").classList.remove("hidden"); $("#plOut").classList.add("hidden");
  $("#plStatus").textContent = "확인 중…";
  try {
    const [st, cfg] = await Promise.all([api("GET", "/claude/status"), api("GET", "/settings")]);
    $("#plDir").textContent = st.plugin_dir; fillModels(cfg.claude_models || [], cfg.claude_model || "");
    $("#plStatus").innerHTML = `Claude Code: ${st.claude ? "✅ " + esc(st.version || st.claude) : "❌ 없음 — <code>npm i -g @anthropic-ai/claude-code</code> 또는 claude.ai/code 에서 설치 후 터미널에서 <code>claude</code> 로그인"}<br>
      플러그인: ${st.plugin_installed ? "✅ 설치됨" : st.plugin_installed === false ? "미설치" : "알 수 없음"} · MCP 서버: ${st.mcp ? "✅" : "❌"}`;
  } catch (e) { $("#plStatus").textContent = e.message; }
};
function fillModels(list, cur) {
  const opts = list.slice();
  if (cur && !opts.some(m => m.id === cur)) opts.push({id: cur, name: cur + " (이전에 입력한 값)"});
  $("#plModel").innerHTML = opts.map(m => `<option value="${esc(m.id)}">${esc(m.name)}${m.id ? " — " + esc(m.id) : ""}</option>`).join("");
  $("#plModel").value = cur;
}
$("#plClose").onclick = () => $("#pluginDlg").classList.add("hidden");
$("#plSave").onclick = async () => {
  try { await api("PUT", "/settings", {claude_model: $("#plModel").value});
    toast("모델을 저장했습니다: " + $("#plModel").selectedOptions[0].textContent + " — 다음 요청부터 적용됩니다."); }
  catch (e) { toast(e.message, true); }
};
$("#plInstall").onclick = async () => {
  $("#plInstall").disabled = true; $("#plOut").classList.remove("hidden"); $("#plOut").textContent = "설치 중…";
  try { const r = await api("POST", "/claude/install");
    $("#plOut").textContent = r.steps.map(s => `${s.ok ? "✔" : "✖"} ${s.step}\n${s.output}`).join("\n\n");
    toast(r.ok ? "플러그인을 설치했습니다. Claude Code 를 다시 시작하세요." : "설치하지 못했습니다.", !r.ok);
  } catch (e) { $("#plOut").textContent = e.message; }
  finally { $("#plInstall").disabled = false; }
};

/* ================= 테마 ================= */
const darkMq = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(t) {
  S.theme = t; $("#themeSel").value = t;
  document.documentElement.dataset.theme = t === "system" ? (darkMq.matches ? "dark" : "light") : t;
  try { localStorage.setItem("erpmgr.theme", t); } catch {}
}
darkMq.addEventListener("change", () => S.theme === "system" && applyTheme("system"));
$("#themeSel").addEventListener("change", async e => {
  applyTheme(e.target.value);
  try { await api("PUT", "/settings", {theme: e.target.value}); } catch (err) { toast(err.message, true); }
});

/* ================= 시작 ================= */
(async () => {
  resetChat();
  api("GET", "/settings").then(st => applyTheme(st.theme || "light")).catch(() => {});
  try { enterApp(await api("GET", "/session")); }
  catch { showLogin(); }
})();
