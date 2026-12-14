#!/usr/bin/env python3
"""
30-minute apples-to-apples optimization benchmark for 24x34 Q=16.
Tests:
  1A. v1 (original)        + kissat --unsat   on 12 known R+=3,4,5 cubes
  1B. v2 (half-count)      + kissat --unsat   on the same 12 cubes
  1C. v2 (half-count)      + cadical --unsat  on the same 12 cubes
  2.  v2 (lex-rc)          + kissat --unsat   on unbiased cubes 0..23
  3.  Adaptive sub-cubing  of cid=4 (v1 baseline 5654s) into 16 row-split sub-cubes
"""

import concurrent.futures
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Tuple


def load_v1_baseline(wd: Path) -> Tuple[Dict[int, List[int]], Dict[int, Dict]]:
    cubes = {}
    for ln in (wd / "cubes.txt").read_text().splitlines():
        p = ln.split()
        cubes[int(p[0])] = [int(x) for x in p[1:]]
    done = {}
    for ln in (wd / "progress.jsonl").read_text().splitlines():
        if ln.strip():
            r = json.loads(ln)
            done[int(r["cid"])] = r
    return cubes, done


def solve_one(
    solver_cmd: List[str],
    cnf_bytes: bytes,
    num_vars: int,
    num_clauses: int,
    cube: List[int],
    timeout_sec: float,
    cid: int,
) -> Dict:
    t0 = time.monotonic()
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".cnf", delete=False) as tf:
        tmp_path = tf.name
        header = f"p cnf {num_vars} {num_clauses + len(cube)}\n".encode("ascii")
        wrote = False
        for ln in cnf_bytes.splitlines(keepends=True):
            if not wrote and ln.startswith(b"p cnf"):
                tf.write(header)
                wrote = True
            else:
                tf.write(ln)
        for lit in cube:
            tf.write(f"{lit} 0\n".encode("ascii"))
    try:
        proc = subprocess.run(
            solver_cmd + [tmp_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_sec + 5.0,
        )
        elapsed = time.monotonic() - t0
        status = "SAT" if proc.returncode == 10 else ("UNSAT" if proc.returncode == 20 else "TIMEOUT")
        return {"cid": cid, "status": status, "sec": round(elapsed, 2)}
    except subprocess.TimeoutExpired:
        return {"cid": cid, "status": "TIMEOUT", "sec": round(time.monotonic() - t0, 2)}
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def run_batch(
    label: str,
    cnf_path: Path,
    meta_path: Path,
    solver_cmd: List[str],
    cube_items: List[Tuple[int, List[int]]],
    timeout_sec: float,
    baseline: Dict[int, Dict],
    workers: int = 12,
) -> List[Dict]:
    meta = json.loads(meta_path.read_text())
    cnf_bytes = cnf_path.read_bytes()
    print(f"\n=== {label} (n={len(cube_items)}, cap={timeout_sec}s) ===", flush=True)
    t0 = time.monotonic()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [
            ex.submit(solve_one, solver_cmd, cnf_bytes, meta["num_vars"], meta["num_clauses"], cube, timeout_sec, cid)
            for cid, cube in cube_items
        ]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())
    wall = time.monotonic() - t0
    results.sort(key=lambda r: r["cid"])

    tot_new = sum(r["sec"] for r in results)
    tot_base = sum(baseline[r["cid"]]["sec"] for r in results if r["cid"] in baseline)
    unsat_cnt = sum(1 for r in results if r["status"] == "UNSAT")
    sat_cnt = sum(1 for r in results if r["status"] == "SAT")
    to_cnt = sum(1 for r in results if r["status"] == "TIMEOUT")

    # Apples-to-apples speedup on cubes that finished UNSAT in BOTH
    both_new, both_base = 0.0, 0.0
    both_n = 0
    for r in results:
        b = baseline.get(r["cid"])
        b_str = f"{b['sec']:7.1f}s ({b['status']})" if b else "-"
        ratio_str = ""
        if b and r["status"] == "UNSAT" and b["status"] == "UNSAT":
            both_new += r["sec"]
            both_base += b["sec"]
            both_n += 1
            ratio_str = f" -> {b['sec'] / max(0.01, r['sec']):5.2f}x"
        print(f"  cid={r['cid']:3d}: {r['status']:7s} {r['sec']:7.2f}s | v1={b_str}{ratio_str}", flush=True)

    print(f"Summary [{label}]: wall={wall:.1f}s | UNSAT={unsat_cnt} TO={to_cnt} SAT={sat_cnt}", flush=True)
    if both_n > 0:
        print(f"  Head-to-head on {both_n} mutually-UNSAT cubes: v1={both_base:.1f}s vs new={both_new:.1f}s => {both_base / max(0.01, both_new):.2f}x speedup", flush=True)
    if tot_base > 0:
        print(f"  All {len(results)} cubes (censored): v1={tot_base:.1f}s vs new={tot_new:.1f}s => {tot_base / max(0.01, tot_new):.2f}x", flush=True)
    return results


def main():
    base_dir = Path(__file__).resolve().parents[1] / "evidence" / "runs"
    v1_dir = base_dir / "v1-general"
    v2_half_dir = base_dir / "v2-half-count"
    v2_lex_dir = base_dir / "v2-lex-rc"

    cubes, baseline = load_v1_baseline(v1_dir)
    kissat = shutil.which("kissat")
    cadical = shutil.which("cadical")
    if not kissat or not cadical:
        raise SystemExit("Add both kissat and cadical to PATH before the benchmark.")

    # 12 representative cubes across R+=3, 4, 5 (v1 baseline sum = 10,815s, all UNSAT in v1!)
    bench12_ids = [1, 3, 0, 20, 5, 8, 9, 33, 71, 94, 66, 81]
    bench12 = [(cid, cubes[cid]) for cid in bench12_ids]

    t_all = time.monotonic()

    # 1A: v1 + kissat --unsat
    r1a = run_batch(
        "1A: v1 + kissat --unsat",
        v1_dir / "model.cnf",
        v1_dir / "meta.json",
        [kissat, "--unsat", "--time=420"],
        bench12,
        420.0,
        baseline,
    )

    # 1B: v2 (half-count) + kissat --unsat
    r1b = run_batch(
        "1B: v2(half-count) + kissat --unsat",
        v2_half_dir / "model.cnf",
        v2_half_dir / "meta.json",
        [kissat, "--unsat", "--time=420"],
        bench12,
        420.0,
        baseline,
    )

    # 1C: v2 (half-count) + cadical --unsat
    r1c = run_batch(
        "1C: v2(half-count) + cadical --unsat",
        v2_half_dir / "model.cnf",
        v2_half_dir / "meta.json",
        [cadical, "--unsat", "-t", "360"],
        bench12,
        360.0,
        baseline,
    )

    # 2: Unbiased cid 0..23 on v2 (lex-rc) + kissat --unsat
    # (Remember: v1 and v2_lex share the exact same R_vars/C_vars IDs!)
    unbiased24 = [(cid, cubes[cid]) for cid in range(24)]
    r2 = run_batch(
        "2: v2(lex-rc) + kissat --unsat (unbiased cid 0..23)",
        v2_lex_dir / "model.cnf",
        v2_lex_dir / "meta.json",
        [kissat, "--unsat", "--time=360"],
        unbiased24,
        360.0,
        baseline,
    )

    # 3: Adaptive sub-cubing of cid=4 (R+=5, v1 baseline = 5653.8s!) into 16 sub-cubes
    # Pick the best solver/encoding from 1A/1B/1C based on UNSAT count & total time!
    def score(res):
        return (sum(1 for r in res if r["status"] == "UNSAT"), -sum(r["sec"] for r in res))

    winner_label, winner_dir, winner_cmd = max(
        [
            ("v1 + kissat --unsat", v1_dir, [kissat, "--unsat", "--time=300"]),
            ("v2(half) + kissat --unsat", v2_half_dir, [kissat, "--unsat", "--time=300"]),
            ("v2(half) + cadical --unsat", v2_half_dir, [cadical, "--unsat", "-t", "300"]),
        ],
        key=lambda item: score(r1a if "v1" in item[0] else (r1b if "kissat" in item[0] else r1c)),
    )
    meta_w = json.loads((winner_dir / "meta.json").read_text())
    R = meta_w["R_vars"]
    extra_rows = [R[4], R[5], R[18], R[19]]  # next 4 outer rows inward!
    base_cube4 = cubes[4]
    sub_cubes = []
    for mask in range(16):
        sc = list(base_cube4)
        for b, rv in enumerate(extra_rows):
            sc.append(rv if ((mask >> b) & 1) else -rv)
        sub_cubes.append((mask, sc))

    print(f"\n=== 3: Adaptive 16-way row sub-cubing of cid=4 (v1 baseline = 5653.8s) using {winner_label} ===", flush=True)
    r3 = run_batch(
        f"3: cid=4 split x16 ({winner_label})",
        winner_dir / "model.cnf",
        winner_dir / "meta.json",
        winner_cmd,
        sub_cubes,
        300.0,
        {},
    )
    sub_sum = sum(r["sec"] for r in r3)
    sub_unsat = sum(1 for r in r3 if r["status"] == "UNSAT")
    print(f"  cid=4 baseline (1 cube): 5653.8s | 16 sub-cubes sum: {sub_sum:.1f}s (UNSAT={sub_unsat}/16) => {5653.8 / max(0.1, sub_sum):.2f}x CPU speedup!", flush=True)
    print(f"\nTotal benchmark elapsed: {time.monotonic() - t_all:.1f}s", flush=True)


if __name__ == "__main__":
    main()
