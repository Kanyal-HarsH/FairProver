#!/usr/bin/env python3
"""Generate report tables (Markdown + LaTeX) from bench CSVs in datasets/results/.

Every number in the report must trace to a CSV produced by the experiment harness;
this script is that trace. It never computes anything that is not derivable from
the CSVs themselves.

Usage:
  python make_tables.py                # writes tables to datasets/results/tables/
  python make_tables.py --dir <path>   # alternate results dir
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics as stats
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "datasets" / "results"

SUITE_RE = re.compile(r"^\d{8}-\d{6}-(?P<suite>.+?)-(?P<cfg>rerank_.+)\.csv$")


def load_rows(results_dir: Path):
    """Yield (suite, cfg, row_dict) for every data row in every bench CSV."""
    for p in sorted(results_dir.glob("*.csv")):
        m = SUITE_RE.match(p.name)
        if not m:
            continue
        with p.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                yield m.group("suite"), m.group("cfg"), r


def summarise(rows):
    """Per (suite, cfg): n, solved, pass rate, median time, median use_calls (solved)."""
    acc = defaultdict(list)
    for suite, cfg, r in rows:
        acc[(suite, cfg)].append(r)
    out = []
    for (suite, cfg), rs in sorted(acc.items()):
        n = len(rs)
        solved = [r for r in rs if str(r.get("success")).lower() == "true"]
        times = [float(r["elapsed_s"]) for r in rs if r.get("elapsed_s")]
        calls_solved = [int(r["use_calls"]) for r in solved if r.get("use_calls")]
        out.append({
            "suite": suite,
            "config": cfg,
            "n": n,
            "solved": len(solved),
            "pass_rate": f"{100.0 * len(solved) / n:.1f}%" if n else "-",
            "median_time_s": f"{stats.median(times):.1f}" if times else "-",
            "median_isa_calls_solved": (f"{stats.median(calls_solved):.0f}"
                                        if calls_solved else "-"),
        })
    return out


def to_markdown(summary) -> str:
    hdr = ["suite", "config", "n", "solved", "pass_rate",
           "median_time_s", "median_isa_calls_solved"]
    lines = ["| " + " | ".join(hdr) + " |",
             "|" + "|".join("---" for _ in hdr) + "|"]
    for row in summary:
        lines.append("| " + " | ".join(str(row[h]) for h in hdr) + " |")
    return "\n".join(lines) + "\n"


def to_latex(summary) -> str:
    lines = [r"\begin{tabular}{llrrrrr}", r"\hline",
             r"Suite & Config & $n$ & Solved & Pass@1 & Median $t$ (s) & Median Isa.\ calls \\",
             r"\hline"]
    for row in summary:
        cfg = row["config"].replace("_", r"\_")
        suite = row["suite"].replace("_", r"\_")
        lines.append(f"{suite} & {cfg} & {row['n']} & {row['solved']} & "
                     f"{row['pass_rate'].replace('%', r'\%')} & {row['median_time_s']} & "
                     f"{row['median_isa_calls_solved']} \\\\")
    lines += [r"\hline", r"\end{tabular}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(RESULTS))
    args = ap.parse_args()
    results_dir = Path(args.dir)
    out_dir = results_dir / "tables"
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = summarise(load_rows(results_dir))
    (out_dir / "summary.md").write_text(to_markdown(summary), encoding="utf-8")
    (out_dir / "summary.tex").write_text(to_latex(summary), encoding="utf-8")
    print(f"{len(summary)} suite/config cells -> {out_dir}")
    for row in summary:
        print(f"  {row['suite']:<24} {row['config'][:34]:<36} "
              f"{row['solved']}/{row['n']}  ({row['pass_rate']})")


if __name__ == "__main__":
    main()
