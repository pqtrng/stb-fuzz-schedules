#!/usr/bin/env bash
# Runs the explore-vs-fast experiment: 10 AFL++ runs, order E F F E E F F E E F.
# Runs on the host (macOS), not in the container: the image digest and commit SHA
# are only visible from here. Each run is its own `docker run`.
#
# Start with: caffeinate -i ./scripts/run_experiment.sh
# Quick smoke test: DURATION=10 OUT=out_smoke ./scripts/run_experiment.sh

set -euo pipefail

# --- Inputs (override via environment) ---------------------------------------
DURATION="${DURATION:-3600}"   # seconds per run (afl-fuzz -V)
OUT="${OUT:-out_exp}"          # result root, relative to the repo root
DIGEST=sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825
IMAGE="${IMAGE:-aflplusplus/aflplusplus@$DIGEST}"

SCHEDULES="explore fast fast explore explore fast fast explore explore fast"

die() { echo "error: $*" >&2; exit 1; }
now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"

# --- 1. Pre-flight -----------------------------------------------------------
case "$IMAGE" in
  *@sha256:*) ;;
  *) die "IMAGE must be pinned by digest (…@sha256:…), got: $IMAGE" ;;
esac
case "$DURATION" in
  ''|*[!0-9]*) die "DURATION must be a positive integer, got: $DURATION" ;;
esac
[ "$DURATION" -gt 0 ] || die "DURATION must be > 0"
# OUT is mounted into the container via the repo, so it must stay inside it.
case "$OUT" in
  ''|/*|..|../*|*/..|*/../*)
    die "OUT must be a relative path inside the repo, got: $OUT" ;;
esac

if [ -n "$(git status --porcelain --ignore-submodules=none)" ]; then
  git status --short >&2
  die "working tree is not clean; commit first so the logged SHA matches the code"
fi
[ ! -e "$OUT" ] || die "$OUT already exists; refusing to overwrite old results"

SHA="$(git rev-parse HEAD)"
STB_SHA="$(git -C third_party/stb rev-parse HEAD)"

docker image inspect "$IMAGE" >/dev/null 2>&1 || docker pull "$IMAGE"
IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"

DOCKER=(docker run --rm -e AFL_NO_UI=1 -v "$PWD":/src -w /src "$IMAGE")

# --- 2. Build once -----------------------------------------------------------
# clean first: build/ is gitignored, so a stale binary would not show up in
# `git status` and could silently differ from $SHA.
"${DOCKER[@]}" sh -c 'make clean && make'
[ -x build/fuzz_persistent ] || die "build/fuzz_persistent missing after build"

# --- 3. Log header -----------------------------------------------------------
mkdir "$OUT"
LOG="$OUT/runs.tsv"
{
  printf '# image\t%s\n' "$IMAGE"
  printf '# image_id\t%s\n' "$IMAGE_ID"
  printf '# commit\t%s\n' "$SHA"
  printf '# stb_commit\t%s\n' "$STB_SHA"
  printf '# duration_s\t%s\n' "$DURATION"
  printf 'run\tschedule\tout_dir\tstart_utc\tend_utc\texit\tcommand\n'
} > "$LOG"

# --- 4. Runs -----------------------------------------------------------------
i=0
for sched in $SCHEDULES; do
  i=$((i + 1))
  dir="$OUT/$(printf '%02d' "$i")_$sched"
  cmd=("${DOCKER[@]}" afl-fuzz -i seeds -o "$dir" -p "$sched" \
       -V "$DURATION" -t 20 -- ./build/fuzz_persistent)
  cmd_str="$(printf '%q ' "${cmd[@]}")"
  cmd_str="${cmd_str% }"

  echo "[$i/10] $sched -> $dir ($(now))"
  start="$(now)"
  rc=0
  "${cmd[@]}" || rc=$?
  end="$(now)"

  printf '%d\t%s\t%s\t%s\t%s\t%d\t%s\n' \
    "$i" "$sched" "$dir" "$start" "$end" "$rc" "$cmd_str" >> "$LOG"

  # --- 5. Stop on first failure ----------------------------------------------
  [ "$rc" -eq 0 ] || die "run $i ($sched) exited with $rc; stopping"
  [ -s "$dir/default/fuzzer_stats" ] || die "run $i: no $dir/default/fuzzer_stats"
done

echo "done: $LOG"
