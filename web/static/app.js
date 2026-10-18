// Khu xem (/): dong thoi gian snapshot, the bao cao, nhat ky. Khong co thao tac duyet (SPEC 3.2 muc 14).
// Nut "Mo phong doi nguon" o day dong vai doi nguon sua o Postgres nguon (qua pipeline/, ngoai
// ContractGate): ContractGate chi biet ket qua qua CDC va buoc B8.
"use strict";

const SIM_VI = { sua: "Sửa", xoa: "Xóa", sua_mot_phan: "Sửa một phần", sua_nham: "Sửa nhầm" };

function renderSim(st) {
  const sel = $("#sim-inc");
  const open = st.incidents.filter((i) => i.can_review && i.n_row_keys > 0);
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
    b.disabled = !cur || (b.dataset.srcfix === "sua_nham" && cur.drift_type !== "unit_change");
  }
}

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
  const p = st.pipeline || {};
  $("#pipe-status").textContent =
    p.ok === false ? "⚠ Bộ nạp CDC không phản hồi" : p.pending != null ? `CDC: ${p.pending} sự kiện chờ ghi · ${p.flushes ?? 0} lần ghi` : "";
  renderTimeline(st);
  renderReports(st);
  renderEvents(st);
  renderSim(st);
  $("#link-duyet").hidden = !st.khu_duyet;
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
  } else if (d.srcfix) {
    const iid = $("#sim-inc").value;
    if (!iid) return;
    act(
      (r) => `Đội nguồn (mô phỏng): ${r.message}. Chờ CDC tạo snapshot rồi bấm "Chạy bước kiểm".`,
      () => api("POST", "/api/sim/source-fix", { incident_id: Number(iid), mode: d.srcfix }),
    );
  } else if (t.id === "btn-check") {
    act((r) => r.message, () => api("POST", "/api/check-step"));
  } else if (t.id === "btn-reset") {
    if (!confirm("Xóa toàn bộ dữ liệu demo (Postgres, truth, Iceberg, sổ sách) và khởi tạo lại?")) return;
    toast("Đang reset: gửi 5 lô bình thường và chờ CDC… (khoảng 30 giây)", false, 60000);
    act(() => "Reset xong", () => api("POST", "/api/reset"));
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

$("#sim-inc").addEventListener("change", () => lastState && renderSim(lastState));
