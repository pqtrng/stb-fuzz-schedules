#!/usr/bin/env bash
# Replays every file in an AFL++ crashes/ directory with build/read_image (plain
# clang + ASan, no AFL instrumentation), one fresh process per file.
# Runs inside the AFL++ container, from the repo root (/src).
#
# Usage:  ./scripts/replay_crashes.sh <crashes_dir> [out_dir]
# Default out_dir: <run>/triage, e.g. out_exp/05_explore/triage for
#   out_exp/05_explore/default/crashes.
# Writes <out_dir>/<id>.log (stderr) and <out_dir>/<id>.exit (exit code).
#
# ASAN_OPTIONS:
#   detect_leaks=0  leaks are a different kind of finding, not part of triage.
#   handle_abort=1  stb_image uses assert(); without this a failed assert aborts
#                   with no stack trace. With it ASan prints an ABRT report.

set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

[ $# -ge 1 ] && [ $# -le 2 ] || die "usage: $0 <crashes_dir> [out_dir]"
CRASHES="${1%/}"
OUT="${2:-$(dirname "$(dirname "$CRASHES")")/triage}"
BIN=./build/read_image

[ -d "$CRASHES" ] || die "$CRASHES is not a directory"
[ -x "$BIN" ] || die "$BIN missing; run 'make read_image' first"
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT")" ]; then
  die "$OUT is not empty; refusing to mix runs (remove it first)"
fi
mkdir -p "$OUT"

if [ -z "${ASAN_SYMBOLIZER_PATH:-}" ]; then
  ASAN_SYMBOLIZER_PATH="$(command -v llvm-symbolizer || true)"
  : "${ASAN_SYMBOLIZER_PATH:=/usr/lib/llvm-20/bin/llvm-symbolizer}"
fi
[ -x "$ASAN_SYMBOLIZER_PATH" ] || die "no llvm-symbolizer at $ASAN_SYMBOLIZER_PATH"
export ASAN_SYMBOLIZER_PATH
export ASAN_OPTIONS=detect_leaks=0:handle_abort=1

n=0
for f in "$CRASHES"/*; do
  name="$(basename "$f")"
  [ "$name" = README.txt ] && continue
  case "$name" in
    id:[0-9]*) ;;
    *) die "unexpected file in $CRASHES: $name" ;;
  esac
  id="${name#id:}"
  id="${id%%,*}"

  rc=0
  timeout 10 "$BIN" "$f" 2> "$OUT/$id.log" || rc=$?
  echo "$rc" > "$OUT/$id.exit"
  n=$((n + 1))

  # An ASan report must name stb_image.h:<line>; bare hex frames mean the
  # symbolizer did not run.
  if grep -q 'ERROR: AddressSanitizer' "$OUT/$id.log" \
     && ! grep -qE 'stb_image\.h:[0-9]+' "$OUT/$id.log"; then
    die "$id: ASan report without stb_image.h:<line>; symbolizer not working"
  fi
  printf '%s exit=%s\n' "$id" "$rc"
done

[ "$n" -gt 0 ] || die "no crash files in $CRASHES"
echo "done: $n files -> $OUT"
