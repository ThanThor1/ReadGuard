// Ham dung chung cho khu xem (app.js) va khu duyet (duyet.js). Moi trang tu dinh nghia refresh().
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


function resultTable(rows) {
  if (!rows.length) return '<div class="note">Chưa có kết quả</div>';
  const cols = Object.keys(rows[0]);
  const head = cols.map((c) => `<th>${esc(c)}</th>`).join("");
  const body = rows
    .map((r) => "<tr>" + cols.map((c) => `<td class="${typeof r[c] === "number" ? "num" : ""}">${esc(fmt(r[c]))}</td>`).join("") + "</tr>")
    .join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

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

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  if (t.id === "modal-close") $("#modal").close();
  else if (t.dataset.explain) showExplain(t.dataset.explain).catch((err) => toast(err.message, true));
});
