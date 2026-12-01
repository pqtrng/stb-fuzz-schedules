# Crash triage notes (run 05_explore)

stb commit: `6199bf77130da41fd424722eeb7a8db4d766c4c6` (stb_image v2.28).

27 crash files, 27 reproduced with `build/read_image`, 2 signatures
(`crash_bugs.csv`) from **one root cause** in the PIC decoder: when
`stbi__pic_load_core` fails, `stbi__pic_load` frees `result`, sets it to NULL and
still calls `stbi__convert_format(result, 4, req_comp, ...)` (stb_image.h:6527-6534).

Why one root cause gives two signatures: the harness passes `req_comp=0`, so
`stbi__pic_load` uses `req_comp = *comp`. `stbi__pic_load_core` sets `*comp` only
after reading the packet headers (stb_image.h:6414); if it fails before that,
`*comp` is the harness's uninitialised `channels` (harness/read_image.c:46-47).
That stack value decides the outcome: 1-3 reads NULL (B1), anything outside 1-4
hits the assert (B2), 4 returns NULL without a crash. So the B1/B2 split depends on
the harness, not only on the input. Replaying twice cannot show this: the same
binary gives the same stack contents.

| Bug | Count | Top frames | Error | Issue |
|-----|-------|------------|-------|-------|
| B1 | 21 | `convert_format:1786` ← `pic_load:6534` | SEGV, NULL READ | [#1452] |
| B2 | 6 | `convert_format:1758` ← `pic_load:6534` | assertion failure | [#1952] |

Function names drop the `stbi__` prefix. Issue matches:

- B1 matches issue [#1452]. [#1546] reports the same lines (1786, 6528-6531).
  CVE-2023-43898 is linked in the issue thread (comment by NBickford-NV, tracked in
  [#1521]); not verified here beyond that link.
- B2 (`req_comp >= 1 && req_comp <= 4`) matches issue [#1952], the only issue that
  names this assert. Weak match: closed by its author, and its repro uses
  `-DNDEBUG`. Root cause is the same as #1452.

[#1452]: https://github.com/nothings/stb/issues/1452
[#1521]: https://github.com/nothings/stb/issues/1521
[#1546]: https://github.com/nothings/stb/issues/1546
[#1952]: https://github.com/nothings/stb/issues/1952

Notes:

- Upstream status (as read on 2026-12-01): #1452 and #1546 are closed as completed;
  the maintainers say it is fixed in the dev branch by removing the PIC loader.
- B2 is an `assert()`, not a memory error. `read_image` is built without `-DNDEBUG`,
  so `STBI_ASSERT` fires before the NULL read. Replay uses ASan `handle_abort=1` to
  get a stack trace for it.
- File names are only hints: `id:000002`, `000004` and `000005` are `sig:11` in
  the fuzzer but replay as B2 (assertion), not B1, consistent with the
  uninitialised `*comp` above (different harness, different stack contents).
- All 16 files of 112 bytes fall into B1.
- Two replays gave identical `crash_triage.csv` and `crash_bugs.csv`.
