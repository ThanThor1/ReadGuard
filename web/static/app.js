// Trang quan tri ContractGate: goi /api/state moi giay va ve lai cac khung.
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const shortId = (id) => (id == null ? "—" : "…" + String(id).slice(-6));
const fmt = (v) => {
  if (typeof v === "number") return v.toLocaleString("vi-VN", { maximumFractionDigits: 4 });
  if (v === null || v === undefined) return "NULL";
  return String(v);
};
let busy = false;
let lastState = null;

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  if (!res.ok) {
    const msg = (data && (data.detail || data.message)) || `Lỗi ${res.status}`;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

function toast(msg, err = false, ms = 5000) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (err ? " err" : "");
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

async function act(label, fn) {
  if (busy) return;
  busy = true;
  document.body.style.cursor = "progress";
  try {
    const r = await fn();
    if (label) toast(label(r));
  } catch (e) {
    toast(e.message, true, 9000);
  } finally {
    busy = false;
    document.body.style.cursor = "";
    refresh();
  }
}

// ---- ve giao dien ---------------------------------------------------------------------------
function renderTimeline(st) {
  $("#tbl").textContent = st.table;
  const parts = [];
  for (const s of st.timeline) {
    const title = `snapshot ${s.id}\n${s.note || ""}${s.rows_changed != null ? `\n${s.rows_changed} dòng thay đổi` : ""}`;
    parts.push(`<i class="dot ${esc(s.status)}" title="${esc(title)}"></i>`);
    if (s.is_mark) parts.push(`<b class="markbar" title="mốc đã kiểm">┃</b>`);
  }
  $("#timeline").innerHTML = parts.join("") || '<span class="note">Chưa có snapshot (bấm Reset)</span>';
}

function resultTable(rows) {
  if (!rows.length) return '<div class="note">Chưa có kết quả</div>';
  const cols = Object.keys(rows[0]);
  const head = cols.map((c) => `<th>${esc(c)}</th>`).join("");
  const body = rows
    .map((r) => "<tr>" + cols.map((c) => `<td class="${typeof r[c] === "number" ? "num" : ""}">${esc(fmt(r[c]))}</td>`).join("") + "</tr>")
    .join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

function compareBlock(cmp) {
  if (!cmp) return "";
  const line = (label, v) =>
    `<tr class="${v.wrong ? "bad" : ""}"><td>${label}</td><td>${esc(v.summary)}${v.wrong ? " ✘" : ""}</td></tr>`;
  return `<table class="cmp"><tbody>
    ${line("ContractGate cho xem", cmp.shown)}
    ${line("Nếu không có ContractGate", cmp.without)}
    <tr><td>Đáp án thật</td><td>${esc(cmp.truth.summary)}</td></tr>
  </tbody></table>`;
}

function predictionBlock(card) {
  const p = card.prediction;
  const actual = card.compare ? card.compare.without.wrong : null;
  if (!p && actual === null) return "";
  let html = '<div class="pred">';
  if (p) html += `Dự đoán (hồ sơ #${p.incident_id}): <span class="v-${p.verdict}">${esc(p.verdict_vi)}</span> <span class="note">(${esc(p.rule_ids.join(", "))})</span>`;
  if (actual !== null) {
    html += ` · Thực tế: <b>${actual ? "sai" : "không sai"}</b>`;
    if (p && p.verdict !== "khong_chac") {
      const ok = (p.verdict === "sai") === actual;
      html += ok ? ' <span class="ok-mark">✔</span>' : ' <span class="bad-mark">✘</span>';
    } else if (p) {
      html += ' <span class="note">(cần người xem)</span>';
    }
  }
  return html + "</div>";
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
      ${compareBlock(r.compare)}
      ${predictionBlock(r)}
      <div><button class="linkish" data-sql="${esc(r.report_id)}">Xem SQL</button>
      ${r.prediction ? ` · <button class="linkish" data-trace="${esc(r.report_id)}">Vì sao?</button>` : ""}</div>
    </div>`,
    )
    .join("");
}

function renderIncidents(st) {
  if (!st.incidents.length) {
    $("#incidents").innerHTML = '<div class="note">Chưa có hồ sơ drift nào.</div>';
    return;
  }
  $("#incidents").innerHTML = st.incidents
    .map((i) => {
      const done = !i.can_review;
      const k = i.params && i.params.k ? ` (k = ${fmt(i.params.k)})` : "";
      const nv = i.params && i.params.new_values ? ` (giá trị mới: ${i.params.new_values.join(", ")})` : "";
      return `<div class="inc ${esc(i.priority)} ${done ? "done" : ""}">
        <div class="row"><b>#${i.id} · ${esc(i.drift_type_vi)}${esc(k)}${esc(nv)}</b>
          <span class="prio ${esc(i.priority)}">Mức ${esc(i.priority_vi)}</span></div>
        <div>Cột: <b>${esc(i.columns.join(", ") || "cả bảng")}</b> · Snapshot ${esc(shortId(i.snapshot_id))} · <b>${esc(i.status_vi)}</b>
          ${i.fix_snapshot ? ` · snapshot sửa ${esc(shortId(i.fix_snapshot))}` : ""}</div>
        <div>Báo cáo ảnh hưởng: ${i.affected.length ? esc(i.affected.join(", ")) : '<span class="note">không báo cáo nào</span>'}</div>
        <div class="actions">
          <button data-fix="${i.id}" ${!i.can_fix || done ? "disabled" : ""} title="${esc(i.fix_note)}">Sửa</button>
          <button data-accept="${i.id}" ${done ? "disabled" : ""}>Chấp nhận</button>
          <button data-drop="${i.id}" ${done || i.drift_type === "structural" ? "disabled" : ""}>Bỏ</button>
          <button data-explain="${i.id}">Xem giải thích</button>
        </div>
        ${i.can_review && !i.can_fix ? `<div class="note">${esc(i.fix_note)}</div>` : ""}
      </div>`;
    })
    .join("");
}

function renderEvents(st) {
  const box = $("#events");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  box.innerHTML = st.events
    .map(
      (e) => `<div class="ev ${/LỖI|lỗi/.test(e.message) ? "err" : ""}"><span>${esc(e.ts.slice(11, 19))}</span><span class="step">${esc(e.step)}</span><span class="msg">${esc(e.message)}</span></div>`,
    )
    .join("");
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function render(st) {
  lastState = st;
  for (const r of document.querySelectorAll('input[name="mode"]')) r.checked = (r.value === "auto") === st.auto;
  const p = st.pipeline || {};
  $("#pipe-status").textContent =
    p.ok === false ? "⚠ Bộ nạp CDC không phản hồi" : p.pending != null ? `CDC: ${p.pending} sự kiện chờ ghi · ${p.flushes ?? 0} lần ghi` : "";
  renderTimeline(st);
  renderReports(st);
  renderIncidents(st);
  renderEvents(st);
  $("#btn-check").disabled = st.busy;
  $("#btn-reset").disabled = st.busy;
}

async function refresh() {
  try {
    render(await api("GET", "/api/state"));
  } catch (e) {
    $("#pipe-status").textContent = "⚠ " + e.message;
  }
}

// ---- hop thoai ------------------------------------------------------------------------------
function openModal(title, html) {
  $("#modal-title").textContent = title;
  $("#modal-body").innerHTML = html;
  $("#modal").showModal();
}

function verdictCell(v) {
  return `<span class="v-${esc(v.verdict)}">${esc(v.verdict_vi)}</span>`;
}

async function showExplain(id) {
  const d = await api("GET", `/api/incidents/${id}/explain`);
  const ev = Object.entries(d.evidence || {})
    .map(([col, e]) => `<tr><td><b>${esc(col)}</b></td><td>${esc(Object.entries(e).map(([k, v]) => `${k} = ${typeof v === "object" ? JSON.stringify(v) : fmt(v)}`).join(" · "))}</td></tr>`)
    .join("");
  const vs = d.verdicts
    .map((v) => `<tr><td>${esc(v.name)}</td><td>${verdictCell(v)}</td><td>${esc(v.rule_ids.join(", "))}</td><td class="trace">${esc(v.trace)}</td></tr>`)
    .join("");
  let base = "";
  if (d.baselines) {
    base = `<h3>So sánh với cách làm khác</h3><table><thead><tr><th>Cách</th><th>Giữ</th><th>Giữ oan</th><th>Lọt</th><th>Báo cáo bị giữ</th></tr></thead><tbody>
      ${d.baselines.rows.map((b) => `<tr><td>${esc(b.name)}</td><td class="num">${b.held}</td><td class="num">${b.false_hold}</td><td class="num">${b.missed}</td><td>${esc(b.held_reports.join(", "))}</td></tr>`).join("")}
      </tbody></table><div class="note">"Giữ" tính cả tạm giữ lẫn gắn cờ. Thật sự sai: ${esc(d.baselines.truly_wrong.join(", ") || "không báo cáo nào")}.</div>`;
  }
  openModal(
    `Hồ sơ #${id}: ${d.incident.drift_type_vi} trên ${d.incident.columns.join(", ") || "cả bảng"}`,
    `<h3>Bằng chứng drift</h3><table><tbody>${ev}</tbody></table>
     <h3 style="margin-top:1rem">Kết luận từng báo cáo</h3>
     <table><thead><tr><th>Báo cáo</th><th>Kết luận</th><th>Mã luật</th><th>Trace</th></tr></thead><tbody>${vs}</tbody></table>
     <div style="margin-top:1rem">${base}</div>`,
  );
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

function askMapTo(inc) {
  return new Promise((resolve) => {
    const opts = inc.map_choices.map((a) => `<button data-map="${esc(a)}">${esc(a)}</button>`).join(" ");
    openModal(
      `Sửa hồ sơ #${inc.id}: đổi ${inc.params.new_values.join(", ")} thành…`,
      `<p>Chọn giá trị hợp lệ thay cho giá trị mới. Lệnh UPDATE chạy ở <b>Postgres nguồn</b>.</p><p>${opts}</p>`,
    );
    $("#modal-body").onclick = (e) => {
      const v = e.target.dataset.map;
      if (v) { $("#modal").close(); resolve(v); }
    };
    $("#modal").addEventListener("close", () => resolve(null), { once: true });
  });
}

async function showInternals() {
  const d = await api("GET", "/api/internals");
  const tbl = (name, rows) => `<h3>${esc(name)}</h3>${rows.length ? resultTable(rows) : '<div class="note">(rỗng)</div>'}`;
  $("#internals").innerHTML = `<div class="raw">
    ${tbl("state", d.state)}${tbl("pins", d.pins)}${tbl("incidents", d.incidents)}
    ${tbl("Snapshot Iceberg (raw.orders, cha → con)", d.iceberg_snapshots)}
    ${tbl("snapshots_seen", d.snapshots_seen)}${tbl("profiles", d.profiles)}${tbl("published", d.published)}
    ${tbl("groups", d.groups)}${tbl("renders (gần nhất)", d.renders.slice(-25))}</div>`;
}

// ---- su kien --------------------------------------------------------------------------------
document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  const d = t.dataset;
  if (d.batch) {
    act((r) => `Bộ sinh đã ghi lô ${r.n_orders} đơn vào Postgres. Chờ CDC tạo snapshot…`, () => api("POST", "/api/batch", { scenario: d.batch }));
  } else if (t.id === "btn-check") {
    act((r) => r.message, () => api("POST", "/api/check-step"));
  } else if (t.id === "btn-reset") {
    if (!confirm("Xóa toàn bộ dữ liệu demo (Postgres, truth, Iceberg, sổ sách) và khởi tạo lại?")) return;
    toast("Đang reset: gửi 5 lô bình thường và chờ CDC… (khoảng 30 giây)", false, 60000);
    act(() => "Reset xong", () => api("POST", "/api/reset"));
  } else if (d.fix) {
    const inc = lastState.incidents.find((i) => String(i.id) === d.fix);
    act(
      (r) => `${r.message}\n${r.sql}`,
      async () => {
        let body = null;
        if (inc.drift_type === "new_value") {
          const v = await askMapTo(inc);
          if (!v) throw new Error("Đã hủy");
          body = { map_to: v };
        }
        toast("Đang chạy UPDATE ở Postgres nguồn, chờ CDC tạo snapshot sửa…", false, 30000);
        return api("POST", `/api/incidents/${d.fix}/fix`, body);
      },
    );
  } else if (d.accept) {
    act((r) => `${r.message}. ${r.notes.join(" ")}`, () => api("POST", `/api/incidents/${d.accept}/accept`));
  } else if (d.drop) {
    if (!confirm("Bỏ là XÓA đơn thật ở Postgres nguồn, dữ liệu sẽ mất. Tiếp tục?")) return;
    act((r) => `${r.message}\n${r.sql}`, () => api("POST", `/api/incidents/${d.drop}/drop`));
  } else if (d.explain) {
    showExplain(d.explain).catch((err) => toast(err.message, true));
  } else if (d.sql) {
    showSql(d.sql);
  } else if (d.trace) {
    showTrace(d.trace);
  } else if (d.tab) {
    for (const b of document.querySelectorAll(".tab")) b.classList.toggle("active", b === t);
    $("#tab-main").hidden = d.tab !== "main";
    $("#tab-inside").hidden = d.tab !== "inside";
    if (d.tab === "inside") showInternals().catch((err) => toast(err.message, true));
  } else if (t.id === "modal-close") {
    $("#modal").close();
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
