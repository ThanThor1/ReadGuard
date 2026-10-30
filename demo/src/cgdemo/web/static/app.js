// Trang Dieu khien demo (SPEC 3.3 muc 14.2): nut gui lo, mo phong doi nguon, Reset, doi chieu dap an.
// Khong thuoc ContractGate: moi thong tin ve ContractGate lay qua /api/state cua no (server demo goi ho).
"use strict";

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let busy = false;
let last = null;

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  if (!res.ok) throw new Error((data && data.detail) || `Lỗi ${res.status}`);
  return data;
}

function toast(msg, err = false, ms = 6000) {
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

function renderSim(d) {
  const sel = $("#sim-inc");
  const open = (d.incidents || []).filter((i) => i.can_review && i.n_row_keys > 0);
  const keep = sel.value;
  const opts = open
    .map((i) => `<option value="${i.id}">#${i.id} ${esc(i.drift_type_vi)} (${i.n_row_keys} dòng)</option>`)
    .join("");
  if (sel.dataset.opts !== opts) {
    sel.innerHTML = opts || '<option value="">(không có hồ sơ chờ)</option>';
    sel.dataset.opts = opts;
    if (open.some((i) => String(i.id) === keep)) sel.value = keep;
  }
  const cur = open.find((i) => String(i.id) === sel.value);
  for (const b of document.querySelectorAll("[data-srcfix]")) {
    b.disabled = d.busy || !cur || (b.dataset.srcfix === "sua_nham" && cur.drift_type !== "unit_change");
  }
}

function compareBlock(cmp) {
  if (!cmp) return '<div class="note">Chưa đối chiếu được</div>';
  const line = (label, v) =>
    `<tr class="${v.wrong ? "bad" : ""}"><td>${label}</td><td>${esc(v.summary)}${v.wrong ? " ✘" : ""}</td></tr>`;
  return `<table class="cmp"><tbody>
    ${line("ContractGate cho xem", cmp.shown)}
    ${line("Nếu không có ContractGate", cmp.without)}
    <tr><td>Đáp án thật</td><td>${esc(cmp.truth.summary)}</td></tr>
  </tbody></table>`;
}

function predictionBlock(r) {
  const p = r.prediction;
  const actual = r.compare ? r.compare.without.wrong : null;
  if (!p && actual === null) return "";
  let html = '<div class="pred">';
  if (p) html += `Bộ luật dự đoán (hồ sơ #${p.incident_id}): <span class="v-${p.verdict}">${esc(p.verdict_vi)}</span>`;
  if (actual !== null) {
    html += ` · Thực tế: <b>${actual ? "sai" : "không sai"}</b>`;
    if (p && p.verdict !== "khong_chac") {
      html += (p.verdict === "sai") === actual ? ' <span class="ok-mark">✔</span>' : ' <span class="bad-mark">✘</span>';
    } else if (p) {
      html += ' <span class="note">(cần người xem)</span>';
    }
  }
  return html + "</div>";
}

function renderReports(d) {
  $("#reports").innerHTML = (d.reports || [])
    .map(
      (r) => `<div class="card ${esc(r.status)}">
      <div class="head"><span class="name">${esc(r.name)}</span>
        <span class="badge ${esc(r.status)}">${{ ok: "✅", hold: "⏸", warn: "⚠️" }[r.status] || ""} ${esc(r.status_vi)}</span></div>
      ${compareBlock(r.compare)}
      ${predictionBlock(r)}
    </div>`,
    )
    .join("");
}

function renderBaselines(d) {
  const incs = d.incidents || [];
  const parts = incs
    .filter((i) => d.baselines && d.baselines[String(i.id)])
    .map((i) => {
      const b = d.baselines[String(i.id)];
      return `<h3>Hồ sơ #${i.id}: ${esc(i.drift_type_vi)} trên ${esc(i.columns.join(", ") || "cả bảng")} <span class="note">(${esc(i.status_vi)})</span></h3>
        <table><thead><tr><th>Cách</th><th>Giữ</th><th>Giữ oan</th><th>Lọt</th><th>Báo cáo bị giữ</th></tr></thead><tbody>
        ${b.rows.map((x) => `<tr><td>${esc(x.name)}</td><td class="num">${x.held}</td><td class="num">${x.false_hold}</td><td class="num">${x.missed}</td><td>${esc(x.held_reports.join(", "))}</td></tr>`).join("")}
        </tbody></table><div class="note">Thật sự sai: ${esc(b.truly_wrong.join(", ") || "không báo cáo nào")}.</div>`;
    });
  $("#baselines").innerHTML = parts.join("") || '<div class="note">(chưa có hồ sơ)</div>';
}

function render(d) {
  last = d;
  $("#link-cg").href = d.links.contractgate + "/";
  $("#link-duyet").href = d.links.contractgate + "/duyet";
  $("#link-superset").href = d.links.superset;
  const p = d.cdc || {};
  const cdc = p.ok === false ? "⚠ Bộ nạp CDC không phản hồi" : `CDC: ${p.pending ?? "?"} sự kiện chờ ghi · ${p.flushes ?? 0} lần ghi`;
  const cg = d.contractgate || {};
  const cgTxt = !cg.ok ? `⚠ Chưa gọi được ContractGate: ${cg.error || ""}` : cg.initialized ? "" : "ContractGate chưa khởi tạo";
  $("#status-line").textContent = [d.busy ? "Đang Reset…" : "", cdc, cgTxt, d.doi_chieu_loi ? `⚠ Đối chiếu lỗi: ${d.doi_chieu_loi}` : ""].filter(Boolean).join(" · ");
  for (const b of document.querySelectorAll("[data-batch]")) b.disabled = d.busy;
  $("#btn-reset").disabled = d.busy;
  renderSim(d);
  renderReports(d);
  renderBaselines(d);
}

async function refresh() {
  try {
    render(await api("GET", "/api/demo"));
  } catch (e) {
    $("#status-line").textContent = "⚠ " + e.message;
  }
}

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  const d = t.dataset;
  if (d.batch) {
    act((r) => `Ứng dụng nguồn đã ghi lô ${r.n_orders} đơn vào Postgres. Chờ CDC tạo snapshot, rồi bấm "Chạy bước kiểm" ở ContractGate.`, () => api("POST", "/api/lo", { scenario: d.batch }));
  } else if (d.srcfix) {
    const iid = $("#sim-inc").value;
    if (!iid) return;
    act(
      (r) => `${r.message}. Chờ CDC tạo snapshot rồi bấm "Chạy bước kiểm" ở ContractGate.`,
      () => api("POST", "/api/sua-nguon", { incident_id: Number(iid), mode: d.srcfix }),
    );
  } else if (t.id === "btn-reset") {
    if (!confirm("Xóa toàn bộ dữ liệu demo (Postgres nguồn, truth, raw.orders, bao_cao.*), gửi 5 lô bình thường, rồi ContractGate khởi tạo lại sổ sách?")) return;
    toast("Đang Reset: gửi 5 lô bình thường và chờ CDC… (khoảng 30 giây)", false, 60000);
    act(() => "Reset xong", () => api("POST", "/api/reset"));
  }
});

$("#sim-inc").addEventListener("change", () => last && renderSim(last));
refresh();
setInterval(refresh, 2000);
