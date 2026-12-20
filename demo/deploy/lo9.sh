#!/usr/bin/env bash
# Lưu / nạp lại trạng thái đường ống demo (ví dụ lô 9 sạch) để quay lại nhanh, không phải "Đặt lại và chạy".
#   ./lo9.sh luu   chụp các volume dữ liệu vào volume cg-m7-snap_<tên> (ghi đè bản chụp cũ)
#   ./lo9.sh nap   dừng đường ống, chép bản chụp đè lên dữ liệu hiện tại, khởi động lại
# Superset không bị đụng tới (chỉ giữ cấu hình dashboard). Trino được khởi động lại để bỏ bộ nhớ đệm metadata.
set -euo pipefail
cd "$(dirname "$0")"
P=cg-m7
VOLS=(appdata catalogpg cdcstate cgstate miniodata sourcepg)
SVCS=(app readguard cdc iceberg-rest catalog-db source-db minio trino)
IMG=postgres:16.14  # image có sẵn trên máy, chỉ dùng cho sh/cp
PYIMG=cg-m7-app:m18  # image có python, dùng để đồng bộ nhanh khi nạp

copy() {  # copy <từ volume> <tới volume>: chép toàn bộ (dùng khi lưu)
  docker run --rm -v "$1":/from:ro -v "$2":/to "$IMG" \
    sh -c 'find /to -mindepth 1 -delete && cp -a /from/. /to/'
}

# sync <từ volume> <tới volume>: chỉ chép file khác (cỡ hoặc giờ sửa), xóa file thừa. Nhanh vì sau lô 10 chỉ vài file đổi.
SYNC_PY='
import os, shutil
F, T = "/from", "/to"
keep = set()
for root, dirs, files in os.walk(F):
    rel = os.path.relpath(root, F)
    td = os.path.join(T, rel)
    if os.path.islink(td) or (os.path.exists(td) and not os.path.isdir(td)):
        os.remove(td)
    os.makedirs(td, exist_ok=True)
    keep.add(os.path.normpath(td))
    for n in files:
        s, d = os.path.join(root, n), os.path.join(td, n)
        keep.add(os.path.normpath(d))
        a = os.lstat(s)
        try:
            b = os.lstat(d)
            if b.st_size == a.st_size and int(b.st_mtime) == int(a.st_mtime) and not os.path.isdir(d):
                continue
            shutil.rmtree(d) if os.path.isdir(d) and not os.path.islink(d) else os.remove(d)
        except FileNotFoundError:
            pass
        if os.path.islink(s):
            os.symlink(os.readlink(s), d)
        else:
            shutil.copy2(s, d)
        os.lchown(d, a.st_uid, a.st_gid)
    st = os.stat(root); os.chown(td, st.st_uid, st.st_gid); os.chmod(td, st.st_mode)
for root, dirs, files in os.walk(T, topdown=False):
    for n in files + dirs:
        p = os.path.normpath(os.path.join(root, n))
        if p not in keep:
            shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
'
sync() {
  docker run --rm --user 0 --entrypoint python3 -v "$1":/from:ro -v "$2":/to "$PYIMG" -c "$SYNC_PY"
}

case "${1:-}" in
  luu)
    docker compose -p $P stop "${SVCS[@]}"
    for v in "${VOLS[@]}"; do echo "lưu $v"; docker volume create "$P-snap_$v" >/dev/null; copy "${P}_$v" "$P-snap_$v"; done
    docker compose -p $P up -d
    ;;
  nap)
    for v in "${VOLS[@]}"; do docker volume inspect "$P-snap_$v" >/dev/null || { echo "chưa có bản chụp $v"; exit 1; }; done
    docker compose -p $P stop "${SVCS[@]}"
    for v in "${VOLS[@]}"; do echo "nạp $v"; sync "$P-snap_$v" "${P}_$v"; done
    docker compose -p $P up -d
    ;;
  *) echo "dùng: $0 luu|nap"; exit 2 ;;
esac
echo "Xong. Đợi khoảng 1 phút cho các dịch vụ sẵn sàng rồi F5 các tab."
