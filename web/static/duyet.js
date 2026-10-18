// Khu duyet (/duyet): ho so dang cho duyet, nut Sua / Chap nhan / Bo. Sua va Bo ghi UPDATE/DELETE vao
// Postgres nguon nen luon hoi xac nhan truoc, roi moi gui {"xac_nhan": true} (SPEC 3.1 muc 14).
"use strict";

const XAC_NHAN = "Việc này ghi UPDATE/DELETE vào Postgres nguồn, không hoàn tác được qua giao diện. Tiếp tục?";

function incCard(i) {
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
      ${done ? "" : `<button data-fix="${i.id}" ${!i.can_fix ? "disabled" : ""} title="${esc(i.fix_note)}">Sửa</button>
      <button data-accept="${i.id}">Chấp nhận</button>
      <button data-drop="${i.id}" ${i.drift_type === "structural" ? "disabled" : ""}>Bỏ</button>`}
      <button data-explain="${i.id}">Xem giải thích</button>
    </div>
    ${i.can_review && !i.can_fix ? `<div class="note">${esc(i.fix_note)}</div>` : ""}
  </div>`;
}

function render(st) {
  lastState = st;
  const pending = st.incidents.filter((i) => i.can_review);
  const done = st.incidents.filter((i) => !i.can_review);
  $("#incidents").innerHTML = pending.length
    ? pending.map(incCard).join("")
    : '<div class="note">Không có hồ sơ nào đang chờ duyệt.</div>';
  $("#incidents-done").innerHTML = done.length ? done.map(incCard).join("") : '<div class="note">(chưa có)</div>';
}

async function refresh() {
  try {
    render(await api("GET", "/api/state"));
  } catch (e) {
    toast(e.message, true);
  }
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

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  const d = t.dataset;
  if (d.fix) {
    const inc = lastState.incidents.find((i) => String(i.id) === d.fix);
    act(
      (r) => `${r.message}\n${r.sql}`,
      async () => {
        const body = { xac_nhan: true };
        if (inc.drift_type === "new_value") {
          const v = await askMapTo(inc);
          if (!v) throw new Error("Đã hủy");
          body.map_to = v;
        }
        if (!confirm(`Sửa hồ sơ #${inc.id}. ${XAC_NHAN}`)) throw new Error("Đã hủy, không ghi gì");
        toast("Đang chạy UPDATE ở Postgres nguồn, chờ CDC tạo snapshot sửa…", false, 30000);
        return api("POST", `/api/incidents/${d.fix}/fix`, body);
      },
    );
  } else if (d.accept) {
    act((r) => `${r.message}. ${r.notes.join(" ")}`, () => api("POST", `/api/incidents/${d.accept}/accept`));
  } else if (d.drop) {
    if (!confirm(`Bỏ hồ sơ #${d.drop}: XÓA các đơn đó ở Postgres nguồn, dữ liệu sẽ mất. ${XAC_NHAN}`)) return;
    act((r) => `${r.message}\n${r.sql}`, () => api("POST", `/api/incidents/${d.drop}/drop`, { xac_nhan: true }));
  }
});

refresh();
setInterval(() => {
  if (!$("#modal").open) refresh();
}, 1000);
