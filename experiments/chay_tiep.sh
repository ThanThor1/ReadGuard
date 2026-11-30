#!/bin/bash
# Chạy (hoặc chạy TIẾP sau khi tắt máy) thực nghiệm profile full. Lần chạy nào đã xong thì được bỏ qua.
#   bash experiments/chay_tiep.sh            # 5 tiến trình
#   JOBS=3 bash experiments/chay_tiep.sh     # ít tiến trình hơn, máy nhẹ hơn
#   bash experiments/chay_tiep.sh xem        # xem tiến độ
#   bash experiments/chay_tiep.sh dung       # dừng (chạy tiếp được sau)
# Chạy tách khỏi terminal: đóng VS Code hay terminal thì vẫn chạy.
set -euo pipefail
cd "$(dirname "$0")/.."
LOG=experiments/results/run_all.log
MAU='python.* experiments/run_all\.py --profile full'

case "${1:-chay}" in
  xem)
    pgrep -f "$MAU" >/dev/null && echo "Trạng thái: ĐANG CHẠY" || echo "Trạng thái: đang dừng"
    echo "Số lần mô phỏng đã xong: $(find experiments/results/runs -name '*.pairs.parquet' | wc -l) / 1560"
    tail -n 3 "$LOG" | cut -c1-200
    ;;
  dung)
    for p in $(pgrep -f "$MAU" || true); do
      kill -TERM -- "-$(ps -o pgid= -p "$p" | tr -d ' ')" 2>/dev/null || true
    done
    echo "Đã dừng. Chạy tiếp: bash experiments/chay_tiep.sh"
    ;;
  chay)
    if pgrep -f "$MAU" >/dev/null; then
      echo "Đang chạy rồi, không bật thêm bản thứ hai. Xem tiến độ: bash experiments/chay_tiep.sh xem"
      exit 0
    fi
    mkdir -p experiments/results
    setsid nohup .venv-cg/bin/python experiments/run_all.py --profile full --jobs "${JOBS:-5}" \
      >> experiments/results/chay_tiep.out 2>&1 < /dev/null &
    echo "Đã bật. Xem tiến độ: bash experiments/chay_tiep.sh xem"
    ;;
  *) echo "Dùng: bash experiments/chay_tiep.sh [chay|xem|dung]" >&2; exit 2 ;;
esac
