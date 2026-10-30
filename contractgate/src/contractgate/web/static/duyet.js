// Khu duyet (/duyet, SPEC 3.2 muc 14): ho so dang cho duyet voi dong nghi loi, ghi chu, nut Tha.
// Khong co nut sua du lieu: ContractGate khong ghi vao Postgres nguon. Tha bat buoc ghi chu ly do va
// hop xac nhan; trang chi gui {"xac_nhan": true} sau khi nguoi duyet bam xac nhan trong hop.
"use strict";

const THA_CANH_BAO =
  "Chỉ bấm khi đã xác nhận với đội nguồn rằng đây không phải lỗi. Báo cáo sẽ hiện số mới ngay. " +
  "Nếu là lỗi thật, đừng bấm: hệ thống tự thả khi nguồn đã sửa.";
const drafts = {}; // ghi chu dang go, theo ho so: trang ve lai moi giay khong duoc xoa chu dang go
let lastSig = "";

function store(key, val) {
  try {
    if (val === undefined) return localStorage.getItem(key) || "";
    localStorage.setItem(key, val);
  } catch {
    return "";
  }
  return val;
}

function heldBy(st, id) {
  return st.reports.filter((r) => r.pin && r.pin.incident_ids.map(String).includes(String(id)));
}

function rowsBlock(i) {
  if (!i.n_row_keys) {
    return '<div class="note">Không chọn được dòng nghi lỗi nào: hồ sơ không tự đóng được, chỉ Thả hoặc hết hạn giữ.</div>';
  }
  const shown = i.rows_preview || [];
  const more = i.n_row_keys - shown.length;
  return `<div>Dòng nghi lỗi (${i.n_row_keys}), giá trị ở snapshot đã kiểm mới nhất:</div>
    ${shown.length ? resultTable(shown) : '<div class="note">Mọi dòng đã bị xóa ở nguồn.</div>'}
    ${more > 0 ? `<div class="note">và ${more} dòng nữa</div>` : ""}`;
}

function notesBlock(i) {
  if (!i.notes.length) return "";
  return `<ul class="notes">${i.notes
    .map((n) => `<li><span class="note">${esc(n.ts.slice(11, 16))}${n.nguoi_ghi ? ` · ${esc(n.nguoi_ghi)}` : ""}</span> “${esc(n.noi_dung)}”</li>`)
    .join("")}</ul>`;
}

function pendingCard(st, i) {
  const k = i.params && i.params.k ? ` (k=${fmt(i.params.k)})` : "";
  const nv = i.params && i.params.new_values ? ` (giá trị mới: ${i.params.new_values.join(", ")})` : "";
  const held = heldBy(st, i.id);
  const hold = held.filter((r) => r.status === "hold");
  const lo = hold.length && hold[0].tinh_den_lo != null ? ` · Giữ ở lô ${esc(hold[0].tinh_den_lo)}` : "";
  const miss = hold.length && hold[0].missing ? ` · thiếu ${hold[0].missing} lô` : "";
  return `<div class="inc ${esc(i.priority)}" data-inc="${i.id}">
    <div class="row"><b>#${i.id} ${esc(hold.map((r) => r.report_id).join(", ") || "(không báo cáo nào bị giữ)")} — ${esc(i.drift_type_vi)}${esc(k)}${esc(nv)}</b>
      <span class="prio ${esc(i.priority)}">Mức ${esc(i.priority_vi)}</span></div>
    <div>Cột: <b>${esc(i.columns.join(", ") || "cả bảng")}</b>${lo}${miss} · Báo cáo ảnh hưởng (bộ luật): ${esc(i.affected.join(", ") || "không")}
      ${held.length > hold.length ? ` · Cảnh báo: ${esc(held.filter((r) => r.status !== "hold").map((r) => r.report_id).join(", "))}` : ""}</div>
    ${rowsBlock(i)}
    ${notesBlock(i)}
    <div class="actions">
      <input class="note-input" data-note-for="${i.id}" type="text" maxlength="500" placeholder="ghi chú: ví dụ đã gọi đội app, bên đó xác nhận bug">
      <button data-save-note="${i.id}">Lưu ghi chú</button>
    </div>
    <div class="actions">
      <button class="danger" data-release="${i.id}">Thả: dữ liệu đúng</button>
      <button data-explain="${i.id}">Xem giải thích</button>
    </div>
    <div class="note">Lỗi thật: không cần bấm, hệ thống tự thả khi nguồn đã sửa.</div>
  </div>`;
}

function doneLine(i) {
  return `<div class="inc done ${esc(i.priority)}"><b>#${i.id}</b> ${esc(i.drift_type_vi)} trên ${esc(i.columns.join(", ") || "cả bảng")}
    — ${esc(i.closed_vi)}${i.closed_at ? ` <span class="note">(${esc(i.closed_at.replace("T", " "))})</span>` : ""}
    ${notesBlock(i)}<div><button class="linkish" data-explain="${i.id}">Xem giải thích</button></div></div>`;
}

function render(st) {
  lastState = st;
  const pending = st.incidents.filter((i) => i.can_review);
  const done = st.incidents
    .filter((i) => !i.can_review)
    .sort((a, b) => String(b.closed_at || "").localeCompare(String(a.closed_at || "")))
    .slice(0, 10);
  // Ve lai chi khi du lieu doi: tranh lam mat con tro va chu dang go trong o ghi chu.
  const sig = JSON.stringify([pending, done.map((i) => [i.id, i.closed_vi, i.notes.length]),
    st.reports.map((r) => [r.report_id, r.status, r.missing, r.pin && r.pin.incident_ids])]);
  if (sig === lastSig) return;
  lastSig = sig;
  const focus = document.activeElement && document.activeElement.dataset.noteFor;
  $("#incidents").innerHTML = pending.length
    ? pending.map((i) => pendingCard(st, i)).join("")
    : '<div class="note">Không có hồ sơ nào đang chờ duyệt.</div>';
  $("#incidents-done").innerHTML = done.length ? done.map(doneLine).join("") : '<div class="note">(chưa có)</div>';
  for (const el of document.querySelectorAll("[data-note-for]")) {
    el.value = drafts[el.dataset.noteFor] || "";
    if (el.dataset.noteFor === focus) el.focus();
  }
}

async function refresh() {
  try {
    render(await api("GET", "/api/state"));
  } catch (e) {
    toast(e.message, true);
  }
}

function askRelease(inc) {
  openModal(
    `Thả hồ sơ #${inc.id}: dữ liệu đúng`,
    `<p class="warn-box">${esc(THA_CANH_BAO)}</p>
     <label>Ghi chú lý do (bắt buộc):<br>
       <textarea id="tha-ly-do" rows="3" maxlength="500" placeholder="ví dụ: Đội nguồn xác nhận chủ động thêm trạng thái hoàn một phần"></textarea></label>
     <div class="actions"><button id="tha-ok" class="danger" disabled>Xác nhận thả</button>
       <button id="tha-huy">Hủy</button></div>`,
  );
  const box = $("#tha-ly-do");
  box.value = drafts[inc.id] || "";
  $("#tha-ok").disabled = !box.value.trim();
  box.addEventListener("input", () => ($("#tha-ok").disabled = !box.value.trim()));
  box.focus();
  $("#tha-huy").onclick = () => $("#modal").close();
  $("#tha-ok").onclick = () => {
    const ly_do = box.value.trim();
    if (!ly_do) return; // thieu ghi chu thi khong gui
    $("#modal").close();
    act(
      (r) => `${r.message}. ${r.notes.join(" ")}`,
      async () => {
        const r = await api("POST", `/api/incidents/${inc.id}/release`, {
          ghi_chu: ly_do, xac_nhan: true, nguoi_ghi: $("#nguoi-ghi").value.trim(),
        });
        delete drafts[inc.id];
        return r;
      },
    );
  };
}

document.addEventListener("input", (e) => {
  if (e.target.dataset && e.target.dataset.noteFor) drafts[e.target.dataset.noteFor] = e.target.value;
  if (e.target.id === "nguoi-ghi") store("cg_nguoi_ghi", e.target.value);
});

document.addEventListener("click", (e) => {
  const t = e.target.closest("button");
  if (!t) return;
  const d = t.dataset;
  if (d.saveNote) {
    const text = (drafts[d.saveNote] || "").trim();
    if (!text) return toast("Ghi chú trống", true);
    act(
      () => "Đã lưu ghi chú (hồ sơ vẫn chờ duyệt, báo cáo vẫn giữ)",
      async () => {
        const r = await api("POST", `/api/incidents/${d.saveNote}/notes`, {
          nguoi_ghi: $("#nguoi-ghi").value.trim(), noi_dung: text,
        });
        delete drafts[d.saveNote];
        lastSig = "";
        return r;
      },
    );
  } else if (d.release) {
    const inc = lastState.incidents.find((i) => String(i.id) === d.release);
    if (inc) askRelease(inc);
  }
});

$("#nguoi-ghi").value = store("cg_nguoi_ghi");
refresh();
setInterval(() => {
  if (!$("#modal").open) refresh();
}, 1000);
