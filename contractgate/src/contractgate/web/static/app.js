// Khu xem (/): dong thoi gian snapshot, the bao cao, nhat ky. Khong co thao tac duyet (SPEC 3.2 muc 14).
// Chi co hai dieu khien van hanh khong doi du lieu: che do Tung buoc/Tu dong va Chay buoc kiem (SPEC 3.3).
"use strict";

function renderTimeline(st) {
  $("#tbl").textContent = st.table;
  const parts = [];
  for (const s of st.timeline) {
    const title = `snapshot ${s.id}\n${s.note || ""}${s.rows_changed != null ? `\n${s.rows_changed} dòng thay đổi` : ""}`;
    parts.push(`<i class="dot ${esc(s.status)}" title="${esc(title)}"></i>`);
    if (s.is_mark) parts.push(`<b class="markbar" title="mốc đã kiểm">┃</b>`);
  }
  $("#timeline").innerHTML = parts.join("") || `<span class="note">Bảng ${esc(st.table)} chưa có snapshot nào</span>`;
}

function predictionBlock(card) {
  const p = card.prediction;
  if (!p) return "";
  return `<div class="pred">Kết luận của bộ luật (hồ sơ #${p.incident_id}): <span class="v-${p.verdict}">${esc(p.verdict_vi)}</span> <span class="note">(${esc(p.rule_ids.join(", "))})</span></div>`;
}

function renderReports(st) {
  $("#reports").innerHTML = st.reports
    .map(
      (r) => `<div class="card ${esc(r.status)}">
      <div class="head"><span class="name">${esc(r.name)}</span>
        <span class="badge ${esc(r.status)}">${{ ok: "✅", hold: "⏸", warn: "⚠️" }[r.status] || ""} ${esc(r.status_vi)}</span></div>
      <div class="meta">Chính sách: <b>${r.policy === "hold" ? "Tạm giữ" : "Cảnh báo"}</b> · Snapshot dùng: <b title="${esc(r.snapshot_used)}">${esc(shortId(r.snapshot_used))}</b>
        ${r.tinh_den_lo != null ? ` · Số tính đến lô <b>${esc(r.tinh_den_lo)}</b>${r.status === "hold" ? " (trước lỗi)" : ""}` : ""}
        ${r.missing ? ` · <b class="bad-mark">thiếu ${r.missing} lô</b>` : ""}
        ${r.group_id ? ` · Nhóm <b>${esc(r.group_id)}</b>${r.held_by_group ? " (giữ theo nhóm)" : ""}` : ""}</div>
      ${r.reason ? `<div class="reason">${esc(r.reason)}</div>` : ""}
      ${resultTable(r.rows)}${r.n_rows > r.rows.length ? `<div class="note">… ${r.n_rows} dòng</div>` : ""}
      ${predictionBlock(r)}
      <div><button class="linkish" data-sql="${esc(r.report_id)}">Xem SQL</button>
      ${r.prediction ? ` · <button class="linkish" data-trace="${esc(r.report_id)}">Vì sao?</button>` : ""}</div>
    </div>`,
    )
    .join("");
}

function renderEvents(st) {
  const box = $("#events");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  box.innerHTML = st.events
    .map(
      (e) => `<div class="ev ${/LỖI/.test(e.message) ? "err" : ""}"><span>${esc(e.ts.slice(11, 19))}</span><span class="step">${esc(e.step)}</span><span class="msg">${esc(e.message)}</span></div>`,
    )
    .join("");
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function render(st) {
  lastState = st;
  for (const r of document.querySelectorAll('input[name="mode"]')) r.checked = (r.value === "auto") === st.auto;
  $("#status-note").textContent = st.initialized
    ? ""
    : `Chưa khởi tạo: chờ bảng ${st.table} có dữ liệu (ContractGate học từ dữ liệu đang có, không xóa gì)`;
  renderTimeline(st);
  renderReports(st);
  renderEvents(st);
  $("#link-duyet").hidden = !st.khu_duyet;
}

async function refresh() {
  try {
    render(await api("GET", "/api/state"));
  } catch (e) {
    $("#status-note").textContent = "⚠ " + e.message;
  }
}

function showSql(rid) {
  const r = lastState.reports.find((x) => x.report_id === rid);
  openModal(`SQL: ${r.name}`, `<pre class="sql">${esc(r.sql)}</pre><div class="note">Chủ báo cáo: ${esc(r.owner)}</div>`);
}

function showTrace(rid) {
  const r = lastState.reports.find((x) => x.report_id === rid);
  const p = r.prediction;
  openModal(`Vì sao: ${r.name}`, `<p>${verdictCell(p)} · ${esc(p.rule_ids.join(", "))}</p><p class="trace">${esc(p.trace)}</p>`);
}

async function showInternals() {
  const d = await api("GET", "/api/internals");
  const tbl = (name, rows) => `<h3>${esc(name)}</h3>${rows.length ? resultTable(rows) : '<div class="note">(rỗng)</div>'}`;
  $("#internals").innerHTML = `<div class="raw">
    ${tbl("state", d.state)}${tbl("pins", d.pins)}${tbl("incidents", d.incidents)}
    ${tbl("incident_notes", d.incident_notes)}
    ${tbl(`Snapshot Iceberg (${lastState ? lastState.table : ""}, cha → con)`, d.iceberg_snapshots)}
    ${tbl("snapshots_seen", d.snapshots_seen)}${tbl("profiles", d.profiles)}${tbl("published", d.published)}
    ${tbl("groups", d.groups)}${tbl("renders (gần nhất)", d.renders.slice(-25))}</div>`;
}

// ---- su kien --------------------------------------------------------------------------------
document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  const d = t.dataset;
  if (t.id === "btn-check") {
    act((r) => r.message, () => api("POST", "/api/check-step"));
  } else if (d.sql) {
    showSql(d.sql);
  } else if (d.trace) {
    showTrace(d.trace);
  } else if (d.tab) {
    for (const b of document.querySelectorAll(".tab")) b.classList.toggle("active", b === t);
    $("#tab-main").hidden = d.tab !== "main";
    $("#tab-inside").hidden = d.tab !== "inside";
    if (d.tab === "inside") showInternals().catch((err) => toast(err.message, true));
  }
});

for (const r of document.querySelectorAll('input[name="mode"]')) {
  r.addEventListener("change", () => act(null, () => api("POST", "/api/auto", { on: r.value === "auto" })));
}

refresh();
setInterval(() => {
  if (!$("#modal").open) refresh();
  if (!$("#tab-inside").hidden) showInternals().catch(() => {});
}, 1000);
