#!/bin/bash
# on the board, as root: run_capture.sh PLAN OUT WARMUP_S HOST_UTC [extra capture options]; always restores the original image
cd "$(dirname "$0")"; plan=$1; out=$2; w=$3; h=$4; shift 4
mkdir "$out" || exit 1
trap 'python3 restore_orig.py | tee "$out/restore.json"' EXIT
python3 capture_multi_z7010.py --bit system_wrapper_multi.bit --expect-sha256 "$(cut -d" " -f1 bit.sha256)" --plan "$plan" --out "$out" --warmup-s "$w" --host-utc "$h" "$@"
