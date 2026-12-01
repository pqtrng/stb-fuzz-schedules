# stb-fuzz-schedules

## What

A small experiment comparing two AFL++ power schedules, `explore` and `fast`, on
[stb_image](https://github.com/nothings/stb), seeded with PNG files. The harnesses
do not restrict the input format, so mutated inputs can also reach stb's other
decoders.

**Status: work in progress, no results yet.**

## Layout

| Path             | Contents                                                     |
|------------------|--------------------------------------------------------------|
| `harness/`       | Fuzzing harnesses (see [Harnesses](#harnesses))              |
| `seeds/`         | 8 PNG seed files (see [Seeds](#seeds))                       |
| `third_party/stb`| Git submodule, pinned to commit `6199bf7` (stb_image v2.28)  |
| `Makefile`       | Builds all binaries into `build/`; runs inside the container |

## Requirements

- Docker.
- The AFL++ image, pinned by digest (AFL++ 5.04a, clang 20.1.2). Do not use `latest`:

  ```
  sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825
  ```

The binaries are Linux ELF files, so building happens inside the container, not on
the host.

## Build & run

Clone with the submodule:

```sh
git clone --recursive https://github.com/pqtrng/stb-fuzz-schedules.git
cd stb-fuzz-schedules
```

If you cloned without `--recursive`, run `git submodule update --init`.

Start the container with the repository mounted at `/src`:

```sh
AFL_DIGEST=sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825
docker run -it --rm -v "$PWD":/src -w /src "aflplusplus/aflplusplus@$AFL_DIGEST" bash
```

Inside the container:

```sh
make          # builds build/fuzz_read, build/fuzz_persistent, build/read_image
make check    # decodes every seed with build/read_image; fails on any ASan report
```

Fuzz the file-mode harness (input passed as a file path via `@@`):

```sh
afl-fuzz -i seeds -o out_file -- ./build/fuzz_read @@
```

Fuzz the persistent harness (input delivered through shared memory, no `@@`):

```sh
afl-fuzz -i seeds -o out_persist -- ./build/fuzz_persistent
```

Add `-p explore` or `-p fast` to choose the power schedule (`explore` is the default
in this AFL++ version). Use a fresh `-o` directory for each run. `make clean` removes
only `build/` and never touches `out*/`.

## Plotting coverage (on the host)

`scripts/plot_coverage.py` reads `out_exp/NN_<schedule>/default/plot_data` and writes
`coverage_time.png`, `coverage_execs.png` and `final_edges.csv` to `results/`. Its
dependencies are declared inline (PEP 723), so `uv` installs them:

```sh
uv run scripts/plot_coverage.py out_exp results
```

`final_edges.csv` also has `edges_at_cut`: each run's `edges_found` at the exec count
where the median on `coverage_execs.png` is cut (the shortest run's `total_execs`).

## Comparing schedules (on the host)

`scripts/compare_schedules.py` reads `final_edges.csv` and, for `edges_found` and
`edges_at_cut`, writes the median per schedule, a two-sided exact Mann-Whitney U
test of fast vs explore, and the Vargha-Delaney A12 of fast vs explore to
`results/stats.csv`. It stops if a value appears in both schedules, since the exact
test does not handle ties:

```sh
uv run scripts/compare_schedules.py results/final_edges.csv results
```

Editor setup: `pyrightconfig.json` points basedpyright at `.venv/`. Create it once
on the host, not in the container:

```sh
uv venv
uv pip install --python .venv pandas pandas-stubs matplotlib scipy scipy-stubs
```

## Crash triage

AFL++ saves one crash file per new path to a crash, not per bug. Triage replays each
file in a fresh process and groups them by ASan signature.

Inside the container, replay every file in a `crashes/` directory with
`build/read_image`:

```sh
./scripts/replay_crashes.sh out_exp/05_explore/default/crashes
```

This writes each file's stderr and exit code to `out_exp/05_explore/triage/<id>.log`
and `<id>.exit`. It uses `ASAN_OPTIONS=detect_leaks=0:handle_abort=1`, so a failed
`assert()` also gets a stack trace. On the host, group the results:

```sh
uv run scripts/group_crashes.py out_exp/05_explore/default/crashes \
    out_exp/05_explore/triage results
```

`results/crash_triage.csv` has one row per crash file, `results/crash_bugs.csv` one
row per bug. A bug is the ASan error type, the access, and the first 3 frames in
`stb_image.h`. `results/crash_notes.md` matches each bug to an upstream issue.

## Harnesses

Both fuzzing harnesses call `stbi_load_from_memory` with the same arguments and are
built the same way (`afl-clang-fast`, AddressSanitizer). Only the input path differs.

- `harness/read_image.c` → `build/fuzz_read`: file mode, the baseline. AFL++ writes
  each test case to a file and starts the target with its path.
- `harness/fuzz_persistent.c` → `build/fuzz_persistent`: persistent mode with
  shared-memory test cases. One process decodes up to 1000 inputs in a loop.
  Each input is copied into a heap buffer of exactly its length before decoding. The
  shared-memory buffer is larger than the input, so without the copy a read past
  the end of the input would land in valid memory and ASan would not report it.

`build/read_image` is built from `harness/read_image.c` with plain `clang` and
`-fsanitize=address -g`, with no AFL++ instrumentation. Use it to replay a crash
file by hand:

```sh
./build/read_image out_persist/default/crashes/<file>
```

## Limitations

- Both harnesses pass `&channels` to `stbi_load_from_memory` without initialising it
  (`harness/read_image.c:46`, `harness/fuzz_persistent.c:24`). In the PIC decoder,
  stb can read it back as `req_comp` before setting it, so whether a crash lands in
  bug B1 (NULL read) or B2 (assertion) depends on stack garbage, not only on the
  input (see `results/crash_notes.md`). The harnesses are left unchanged so the
  binaries match the experiment's `target_hash`; the next run should initialise
  `channels = 0` in both.

## Seeds

The 8 seeds in `seeds/` are byte-identical copies of files from **PngSuite** by
Willem van Schaik. They come from the copy stb ships in
`third_party/stb/tests/pngsuite/primary/`.

> Permission to use, copy, modify and distribute these images for any purpose and
> without fee is hereby granted. (c) Willem van Schaik, 1996, 2011

The license file is at `third_party/stb/tests/pngsuite/PngSuite.LICENSE`.
