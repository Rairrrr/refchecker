"""Diagnostic probe: identifies the code path that mutates
tests/data/benchmark_refs.bib during a verify_reference benchmark run.

Monkey-patches builtins.open and pathlib.Path.write_text BEFORE running
the benchmark, captures the full stack frame on any write to any .bib
file, and writes the captures to docs/probe-trace.log.

After running:
  - `git diff tests/data/benchmark_refs.bib` should show the mutation
  - `docs/probe-trace.log` will name the writer (file:line + caller chain)

Usage:
    python benchmarks/probe_bib_writers.py
"""
from __future__ import annotations

import builtins
import os
import pathlib
import runpy
import sys
import traceback
from typing import Any, List

REPO = pathlib.Path(__file__).resolve().parents[1]
CAPTURES: List[str] = []


def _is_bib_target(path: Any) -> bool:
    s = str(path)
    if not s.lower().endswith(".bib"):
        return False
    # Only interested in writes that touch the source fixture path or any
    # other tracked .bib. Ignore writes inside a temp / cache directory.
    return True


def _capture(label: str, target: Any, mode: Any) -> None:
    stack = "".join(traceback.format_stack())
    CAPTURES.append(
        f"\n{'=' * 78}\n"
        f"{label} -> {target!r} (mode={mode!r})\n"
        f"{'-' * 78}\n"
        f"{stack}"
    )


_real_open = builtins.open


def open_probe(file, mode="r", *args, **kwargs):
    if isinstance(mode, str) and ("w" in mode or "a" in mode or "+" in mode):
        if _is_bib_target(file):
            _capture("builtins.open", file, mode)
    return _real_open(file, mode, *args, **kwargs)


_real_write_text = pathlib.Path.write_text


def write_text_probe(self: pathlib.Path, *args, **kwargs):
    if _is_bib_target(self):
        _capture("pathlib.Path.write_text", self, "w")
    return _real_write_text(self, *args, **kwargs)


_real_write_bytes = pathlib.Path.write_bytes


def write_bytes_probe(self: pathlib.Path, *args, **kwargs):
    if _is_bib_target(self):
        _capture("pathlib.Path.write_bytes", self, "wb")
    return _real_write_bytes(self, *args, **kwargs)


_real_os_replace = os.replace


def os_replace_probe(src, dst, *args, **kwargs):
    if _is_bib_target(src) or _is_bib_target(dst):
        _capture("os.replace", f"src={src!r}, dst={dst!r}", "replace")
    return _real_os_replace(src, dst, *args, **kwargs)


_real_os_rename = os.rename


def os_rename_probe(src, dst, *args, **kwargs):
    if _is_bib_target(src) or _is_bib_target(dst):
        _capture("os.rename", f"src={src!r}, dst={dst!r}", "rename")
    return _real_os_rename(src, dst, *args, **kwargs)


# Hook os._exit too — the benchmark's main() calls it at the end which
# bypasses atexit and would lose our log. We dump the log first, then
# delegate to the real exit.
_real_os_exit = os._exit


def os_exit_probe(code):
    log_path = REPO / "docs" / "probe-trace.log"
    log_path.parent.mkdir(exist_ok=True)
    with _real_open(log_path, "w", encoding="utf-8") as fh:
        fh.write(f"Total .bib write attempts captured: {len(CAPTURES)}\n")
        fh.writelines(CAPTURES)
    _real_os_exit(code)


# Install probes BEFORE benchmark imports anything
builtins.open = open_probe
pathlib.Path.write_text = write_text_probe
pathlib.Path.write_bytes = write_bytes_probe
os.replace = os_replace_probe
os.rename = os_rename_probe
os._exit = os_exit_probe

# Set up CLI args for the benchmark
sys.argv = [
    str(REPO / "benchmarks" / "verify_reference_baseline.py"),
    "--allow-public-semantic-scholar",
    "--report", str(REPO / "docs" / "perf-probe.md"),
    "--json", str(REPO / "docs" / "perf-probe.json"),
]

print(f"[probe] Probes installed. Running benchmark with {sys.argv[2:]}...")

try:
    runpy.run_path(
        str(REPO / "benchmarks" / "verify_reference_baseline.py"),
        run_name="__main__",
    )
except SystemExit as e:
    print(f"[probe] benchmark exited with code {e.code}")

log_path = REPO / "docs" / "probe-trace.log"
log_path.parent.mkdir(exist_ok=True)
with _real_open(log_path, "w", encoding="utf-8") as fh:
    fh.write(f"Total .bib write attempts captured: {len(CAPTURES)}\n")
    fh.writelines(CAPTURES)

print(f"[probe] Captured {len(CAPTURES)} .bib write attempts.")
print(f"[probe] Trace written to {log_path}")
print(f"[probe] Now run: git diff tests/data/benchmark_refs.bib  # to see mutation")
