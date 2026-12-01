# /// script
# requires-python = ">=3.10"
# dependencies = ["pandas"]
# ///
"""Group replayed crashes into bugs by ASan signature.

Usage:
    uv run scripts/group_crashes.py out_exp/05_explore/default/crashes \
        out_exp/05_explore/triage results

Reads <id>.log and <id>.exit written by replay_crashes.sh. A crash is
reproduced when the log has an ASan report. Its signature is the error type,
the access (e.g. READ 1) and the first 3 frames in stb_image.h (function:line)
of the first stack trace. Crashes with the same signature are one bug.

A failed assert() shows up as an ASan ABRT report (handle_abort=1); its error
type is recorded as assertion-failure.

Writes crash_triage.csv (one row per crash file) and crash_bugs.csv (one row
per bug) to the output directory.
"""

import re
import sys
from pathlib import Path

import pandas as pd

N_FRAMES = 3
NAME_RE = re.compile(r"^id:(\d+),sig:(\d+),")
ERROR_RE = re.compile(r"ERROR: AddressSanitizer: ([\w-]+)")
SIZED_ACCESS_RE = re.compile(r"\b(READ|WRITE) of size (\d+)")
SIGNAL_ACCESS_RE = re.compile(r"caused by a (READ|WRITE) memory access")
FRAME_RE = re.compile(r"^\s*#(\d+) ")
STB_FRAME_RE = re.compile(r" in (\S+) \S*stb_image\.h:(\d+)")


def first_stack(log: str) -> list[str]:
    """Lines of the first stack trace (heap reports add alloc/free traces)."""
    frames: list[str] = []
    for line in log.splitlines():
        m = FRAME_RE.match(line)
        if m:
            if m.group(1) == "0" and frames:
                break
            frames.append(line)
        elif frames:
            break
    return frames


def parse(log: str) -> dict[str, object]:
    err = ERROR_RE.search(log)
    if err is None:
        return {"reproduced": False, "error_type": "", "access": "", "frames": ""}
    error_type = err.group(1)
    if error_type == "ABRT" and "Assertion `" in log:
        error_type = "assertion-failure"
    access = ""
    if m := SIZED_ACCESS_RE.search(log):
        access = f"{m.group(1)} {m.group(2)}"
    elif m := SIGNAL_ACCESS_RE.search(log):
        access = m.group(1)
    stb = [STB_FRAME_RE.search(line) for line in first_stack(log)]
    frames = [f"{m.group(1)}:{m.group(2)}" for m in stb if m][:N_FRAMES]
    return {
        "reproduced": True,
        "error_type": error_type,
        "access": access,
        "frames": "|".join(frames),
    }


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    crashes, triage, out = (Path(a) for a in sys.argv[1:])
    files = sorted(p for p in crashes.iterdir() if p.name != "README.txt")
    n_files = len(files)
    assert n_files > 0, f"no crash files in {crashes}"

    rows: list[dict[str, object]] = []
    for p in files:
        m = NAME_RE.match(p.name)
        assert m, f"unexpected file name: {p.name}"
        cid, sig = m.group(1), m.group(2)
        log = (triage / f"{cid}.log").read_text(errors="replace")
        exit_code = int((triage / f"{cid}.exit").read_text().strip())
        rows.append(
            {
                "id": cid,
                "sig": sig,
                "size": p.stat().st_size,
                "exit": exit_code,
                **parse(log),
                "file": p.name,
            }
        )
    df = pd.DataFrame(rows)

    rep = df[df["reproduced"]]
    n_rep, n_not = len(rep), int((~df["reproduced"]).sum())
    assert len(df) == n_files, f"{len(df)} rows != {n_files} crash files"
    assert n_rep + n_not == n_files, f"{n_rep} + {n_not} != {n_files}"
    assert (rep["error_type"] != "").all(), "reproduced crash without error_type"
    assert (rep["frames"] != "").all(), "reproduced crash without stb frame"

    # Bug ids: largest group first, ties broken by signature, so ids are stable.
    key = ["error_type", "access", "frames"]
    groups = rep.groupby(key).size().reset_index(name="count")
    groups = groups.sort_values(["count", *key], ascending=[False, True, True, True])
    groups["bug"] = [f"B{i}" for i in range(1, len(groups) + 1)]
    df = df.merge(groups[[*key, "bug"]], on=key, how="left")
    df.loc[~df["reproduced"], "bug"] = ""
    df = df.sort_values("id").reset_index(drop=True)
    assert (df.loc[df["reproduced"], "bug"] != "").all(), "ungrouped crash"

    smallest = (
        df[df["reproduced"]]
        .sort_values(["size", "id"])
        .groupby("bug", as_index=False)
        .first()[["bug", "file"]]
        .rename(columns={"file": "smallest_file"})
    )
    bugs = groups.merge(smallest, on="bug")[["bug", "count", *key, "smallest_file"]]
    assert bugs["count"].sum() == n_rep, "bug counts do not add up"

    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "crash_triage.csv", index=False)
    bugs.to_csv(out / "crash_bugs.csv", index=False)
    print(f"{n_files} crash files: {n_rep} reproduced, {n_not} not reproduced")
    print(bugs.to_string(index=False))


if __name__ == "__main__":
    main()
