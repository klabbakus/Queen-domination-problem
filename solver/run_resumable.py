#!/usr/bin/env python3
"""
Resumable, Ctrl+C-safe Cube-and-Conquer & direct SAT/MIP runner for Queen Domination.

Supports:
  - Automatic solver detection:
      SAT: `cadical`, `kissat` CLI binaries OR Python `python-sat` (`pysat`)
      MIP: `highs`, `gurobi_cl`, `cbc` CLI binaries OR Python `highspy`
  - Crash-safe, line-atomic JSONL checkpointing (`progress.jsonl`)
  - Graceful Ctrl+C shutdown & instant resume (re-run the exact same command)
  - Automatic independent verification if any SAT solution is found
  - Live statistical runtime forecasts for both local (12-core) and cloud (128-core) machines
"""

import argparse
import concurrent.futures
import json
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Independent verification
# ---------------------------------------------------------------------------

def verify_queens(M: int, N: int, queens_1idx: List[Tuple[int, int]]) -> Tuple[bool, int]:
    """Independently verify that `queens_1idx` dominates every square of M x N."""
    uncov = 0
    for r in range(1, M + 1):
        for c in range(1, N + 1):
            if not any(r == qr or c == qc or abs(r - qr) == abs(c - qc) for qr, qc in queens_1idx):
                uncov += 1
    return (uncov == 0), uncov


def decode_sat_model(M: int, N: int, pos_lits: List[int]) -> List[Tuple[int, int]]:
    """Decode positive DIMACS variable IDs (1..M*N) into 1-indexed (row, col) queens."""
    queens = []
    pos_set = set(pos_lits)
    for r in range(M):
        for c in range(N):
            var_id = r * N + c + 1
            if var_id in pos_set:
                queens.append((r + 1, c + 1))
    return queens


# ---------------------------------------------------------------------------
# Solver detection & single-instance execution
# ---------------------------------------------------------------------------

def detect_sat_backend(preferred: str = "auto") -> Tuple[str, str]:
    """Return (kind, path_or_name) where kind in {'cli', 'pysat'}."""
    cli_order = ["cadical", "kissat"] if preferred == "auto" else [preferred]
    if preferred != "pysat":
        for name in cli_order:
            p = shutil.which(name)
            if p:
                return ("cli", p)
    if preferred in ("auto", "pysat"):
        try:
            import pysat.solvers  # noqa: F401
            return ("pysat", "Cadical195")
        except ImportError:
            pass
    raise RuntimeError(
        "No SAT solver found!\n"
        "Install one of:\n"
        "  pip install python-sat          (easiest — includes CaDiCaL 1.9.5)\n"
        "  or install `cadical` / `kissat` binary into your PATH."
    )


def detect_mip_backend(preferred: str = "auto") -> Tuple[str, str]:
    """Return (kind, path_or_name) where kind in {'cli', 'highspy'}."""
    cli_order = ["highs", "gurobi_cl", "cbc"] if preferred == "auto" else [preferred]
    if preferred != "highspy":
        for name in cli_order:
            p = shutil.which(name)
            if p:
                return ("cli", p)
    if preferred in ("auto", "highspy"):
        try:
            import highspy  # noqa: F401
            return ("highspy", "highspy")
        except ImportError:
            pass
    raise RuntimeError(
        "No MIP solver found!\n"
        "Install one of:\n"
        "  pip install highspy             (easiest — free, fast open-source HiGHS)\n"
        "  or install `highs` / `gurobi_cl` / `cbc` binary into your PATH."
    )


def parse_dimacs_cnf(cnf_path: Path) -> Tuple[int, List[List[int]]]:
    num_vars = 0
    clauses: List[List[int]] = []
    with open(cnf_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("c"):
                continue
            if line.startswith("p cnf"):
                parts = line.split()
                num_vars = int(parts[2])
                continue
            lits = [int(tok) for tok in line.split() if tok != "0"]
            if lits:
                clauses.append(lits)
    return num_vars, clauses


_ACTIVE_PROCS_LOCK = threading.Lock()
_ACTIVE_PROCS: set = set()


def _kill_all_active_procs() -> None:
    """Terminate all active CLI solver subprocesses cleanly on Ctrl+C / exit."""
    with _ACTIVE_PROCS_LOCK:
        procs = list(_ACTIVE_PROCS)
    for p in procs:
        try:
            p.terminate()
        except OSError:
            pass
    deadline = time.monotonic() + 1.5
    for p in procs:
        rem = max(0.0, deadline - time.monotonic())
        try:
            p.wait(timeout=rem)
        except Exception:
            try:
                p.kill()
            except OSError:
                pass


def solve_cube_cli(
    solver_path: str,
    base_cnf_bytes: bytes,
    base_num_vars: int,
    base_num_clauses: int,
    cube: List[int],
    timeout_sec: float,
    stop_event: Optional[threading.Event] = None,
) -> Tuple[str, float, List[int]]:
    """Run cadical/kissat CLI on base CNF + cube unit clauses with clean Ctrl+C abort."""
    t0 = time.monotonic()
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".cnf", delete=False) as tf:
        tmp_path = tf.name
        header = f"p cnf {base_num_vars} {base_num_clauses + len(cube)}\n".encode("ascii")
        lines = base_cnf_bytes.splitlines(keepends=True)
        wrote_header = False
        for ln in lines:
            if not wrote_header and ln.startswith(b"p cnf"):
                tf.write(header)
                wrote_header = True
            else:
                tf.write(ln)
        for lit in cube:
            tf.write(f"{lit} 0\n".encode("ascii"))

    proc = None
    try:
        cmd = [solver_path, tmp_path]
        if "cadical" in Path(solver_path).name:
            cmd = [solver_path, "-t", str(max(1, int(timeout_sec))), tmp_path]
        elif "kissat" in Path(solver_path).name:
            cmd = [solver_path, f"--time={max(1, int(timeout_sec))}", tmp_path]

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with _ACTIVE_PROCS_LOCK:
            _ACTIVE_PROCS.add(proc)

        stdout_data, _ = proc.communicate(timeout=timeout_sec + 5.0)
        elapsed = time.monotonic() - t0
        if stop_event is not None and stop_event.is_set():
            return ("ABORTED", elapsed, [])
        rc = proc.returncode
        if rc == 10:  # SAT
            pos_lits = []
            for ln in stdout_data.splitlines():
                if ln.startswith("v "):
                    for tok in ln[2:].split():
                        v = int(tok)
                        if v > 0:
                            pos_lits.append(v)
            return ("SAT", elapsed, pos_lits)
        elif rc == 20:  # UNSAT
            return ("UNSAT", elapsed, [])
        else:
            return ("TIMEOUT", elapsed, [])
    except subprocess.TimeoutExpired:
        if proc is not None:
            proc.kill()
            proc.communicate()
        return ("TIMEOUT", time.monotonic() - t0, [])
    finally:
        if proc is not None:
            with _ACTIVE_PROCS_LOCK:
                _ACTIVE_PROCS.discard(proc)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


# Global per-process pysat cache so each worker loads CNF once!
_PYSAT_SOLVER = None
_PYSAT_CNF_PATH = None


def _worker_init_pysat(cnf_path_str: str, solver_name: str):
    global _PYSAT_SOLVER, _PYSAT_CNF_PATH
    # Ignore SIGINT in worker processes so parent handles graceful shutdown
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    from pysat.solvers import Solver
    _, clauses = parse_dimacs_cnf(Path(cnf_path_str))
    _PYSAT_SOLVER = Solver(name=solver_name, bootstrap_with=clauses)
    _PYSAT_CNF_PATH = cnf_path_str


def _worker_solve_cube_pysat(args: Tuple[int, List[int], float]) -> Dict:
    cid, cube, timeout_sec = args
    t0 = time.monotonic()

    timed_out = threading.Event()
    def _interrupt():
        timed_out.set()
        _PYSAT_SOLVER.interrupt()

    timer = threading.Timer(timeout_sec, _interrupt)
    timer.start()
    try:
        _PYSAT_SOLVER.clear_interrupt()
        res = _PYSAT_SOLVER.solve_limited(assumptions=cube, expect_interrupt=True)
    finally:
        timer.cancel()

    elapsed = time.monotonic() - t0
    if res is True:
        model = _PYSAT_SOLVER.get_model() or []
        pos_lits = [v for v in model if v > 0]
        return {"cid": cid, "status": "SAT", "sec": round(elapsed, 4), "pos_lits": pos_lits}
    elif res is False:
        return {"cid": cid, "status": "UNSAT", "sec": round(elapsed, 4)}
    else:
        return {"cid": cid, "status": "TIMEOUT", "sec": round(elapsed, 4)}


def _worker_solve_cube_cli(
    cid: int,
    cube: List[int],
    timeout_sec: float,
    solver_path: str,
    base_bytes: bytes,
    num_vars: int,
    num_clauses: int,
    stop_event: threading.Event,
) -> Dict:
    if stop_event.is_set():
        return {"cid": cid, "status": "ABORTED", "sec": 0.0}
    status, elapsed, pos_lits = solve_cube_cli(
        solver_path, base_bytes, num_vars, num_clauses, cube, timeout_sec, stop_event
    )
    out = {"cid": cid, "status": status, "sec": round(elapsed, 4)}
    if status == "SAT":
        out["pos_lits"] = pos_lits
    return out


# ---------------------------------------------------------------------------
# Checkpoint I/O & forecasting
# ---------------------------------------------------------------------------

def load_progress(progress_path: Path) -> Dict[int, Dict]:
    """Load completed cube records from JSONL, ignoring any truncated final line."""
    done: Dict[int, Dict] = {}
    if not progress_path.exists():
        return done
    with open(progress_path, "r") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
                done[int(rec["cid"])] = rec
            except (json.JSONDecodeError, KeyError, ValueError):
                # Safely ignore incomplete line from an unclean power-off
                continue
    return done


def append_progress(progress_path: Path, rec: Dict) -> None:
    """Atomically append one finished cube record and fsync."""
    with open(progress_path, "a") as f:
        f.write(json.dumps(rec) + "\n")
        f.flush()
        os.fsync(f.fileno())


def load_cubes(cubes_path: Path) -> List[Tuple[int, List[int]]]:
    cubes = []
    with open(cubes_path, "r") as f:
        for ln in f:
            parts = ln.strip().split()
            if not parts:
                continue
            cid = int(parts[0])
            lits = [int(x) for x in parts[1:]]
            cubes.append((cid, lits))
    return cubes


def print_status(work_dir: Path) -> None:
    meta = json.loads((work_dir / "meta.json").read_text())
    progress_path = work_dir / "progress.jsonl"
    done = load_progress(progress_path)
    total_cubes = meta["num_cubes"]

    unsat_times = [r["sec"] for r in done.values() if r["status"] == "UNSAT"]
    to_times = [r["sec"] for r in done.values() if r["status"] == "TIMEOUT"]
    sat_recs = [r for r in done.values() if r["status"] == "SAT"]
    all_times = [r["sec"] for r in done.values()]

    print(f"\n=== STATUS: {meta['M']}x{meta['N']} Q={meta['Q']} ({meta['mode']}) ===")
    print(f"Work dir       : {work_dir}")
    print(f"Cubes attempted: {len(done)} / {total_cubes} ({100.0 * len(done) / max(1, total_cubes):.2f}%)")
    print(f"  UNSAT        : {len(unsat_times)}")
    print(f"  TIMEOUT      : {len(to_times)}")
    print(f"  SAT          : {len(sat_recs)}")

    sol_path = work_dir / "FOUND_SOLUTION.json"
    if sol_path.exists():
        sol = json.loads(sol_path.read_text())
        print(f"\n*** SAT SOLUTION FOUND & VERIFIED ({sol['verified']}) ***")
        print(f"  Queens (1-indexed): {sol['queens']}")
        return

    if not all_times:
        print("No cubes completed yet.")
        return

    mean_sec = statistics.mean(all_times)
    med_sec = statistics.median(all_times)
    p95 = sorted(all_times)[int(0.95 * (len(all_times) - 1))]
    total_cpu_hours_est = (mean_sec * total_cubes) / 3600.0
    qualifier = " (rough estimate, includes timeouts)" if to_times else ""

    print(f"\nPer-cube timing (across {len(all_times)} sampled cubes):")
    print(f"  Mean   : {mean_sec:.3f} s")
    print(f"  Median : {med_sec:.3f} s")
    print(f"  95th % : {p95:.3f} s")
    print(f"\nProjected full-tree UNSAT effort{qualifier}:")
    print(f"  Total CPU-hours      : {total_cpu_hours_est:,.1f} core-hours")
    print(f"  Wall time @ 12 cores : {total_cpu_hours_est / 12.0:,.1f} hours ({total_cpu_hours_est / 288.0:,.2f} days)")
    print(f"  Wall time @ 128 cores: {total_cpu_hours_est / 128.0:,.1f} hours ({total_cpu_hours_est / 3072.0:,.2f} days)")
    if (total_cubes > 0 and len(unsat_times) == total_cubes
            and done.keys() == set(range(total_cubes))):
        print(f"\nAll cubes returned UNSAT for mode '{meta['mode']}'.")


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

def cmd_sample_cubes(args) -> None:
    work_dir = Path(args.work)
    meta = json.loads((work_dir / "meta.json").read_text())
    cnf_path = work_dir / "model.cnf"
    cubes_path = work_dir / "cubes.txt"
    progress_path = work_dir / "progress.jsonl"
    sol_path = work_dir / "FOUND_SOLUTION.json"

    if sol_path.exists():
        print("Solution already found in this work directory!")
        print_status(work_dir)
        return

    kind, backend = detect_sat_backend(args.solver)
    cubes = load_cubes(cubes_path)
    done = load_progress(progress_path)

    # Optionally re-run previously timed-out cubes if --retry-timeouts is set
    if args.retry_timeouts:
        done = {cid: r for cid, r in done.items() if r["status"] != "TIMEOUT"}

    target_total = args.max_cubes if args.max_cubes > 0 else len(cubes)
    pending = [(cid, c) for cid, c in cubes[:target_total] if cid not in done]

    print(f"Resuming {work_dir}: backend={kind}:{backend}, workers={args.workers}, cube_timeout={args.cube_timeout}s")
    print(f"Already completed: {len(done)} | Remaining toward target ({target_total}): {len(pending)}")
    if not pending:
        print_status(work_dir)
        return

    stop_event = threading.Event()

    def _sig_handler(signum, frame):
        if not stop_event.is_set():
            stop_event.set()
            print("\n[Ctrl+C received] Terminating in-flight solvers cleanly (all completed cubes are saved)...", flush=True)
            _kill_all_active_procs()
        else:
            print("\n[Second Ctrl+C] Exiting immediately.", flush=True)
            _kill_all_active_procs()
            sys.exit(130)

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)

    t_run_start = time.monotonic()
    completed_this_session = 0

    if kind == "pysat":
        executor = concurrent.futures.ProcessPoolExecutor(
            max_workers=args.workers,
            initializer=_worker_init_pysat,
            initargs=(str(cnf_path), backend),
        )
        submit_fn = lambda cid, cube: executor.submit(_worker_solve_cube_pysat, (cid, cube, args.cube_timeout))
    else:
        base_cnf_bytes = cnf_path.read_bytes()
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=args.workers)
        submit_fn = lambda cid, cube: executor.submit(
            _worker_solve_cube_cli,
            cid,
            cube,
            args.cube_timeout,
            backend,
            base_cnf_bytes,
            meta["num_vars"],
            meta["num_clauses"],
            stop_event,
        )

    pending_iter = iter(pending)
    in_flight = {}

    try:
        # Prime worker queue (exact worker count so Ctrl+C stops cleanly with minimal wasted work)
        for _ in range(args.workers):
            try:
                cid, cube = next(pending_iter)
                in_flight[submit_fn(cid, cube)] = cid
            except StopIteration:
                break

        while in_flight:
            done_futs, _ = concurrent.futures.wait(
                in_flight.keys(), timeout=1.0, return_when=concurrent.futures.FIRST_COMPLETED
            )
            if args.time_limit > 0 and (time.monotonic() - t_run_start) >= args.time_limit:
                if not stop_event.is_set():
                    print(f"\n[Time limit {args.time_limit}s reached] Stopping cleanly...", flush=True)
                    stop_event.set()
                    _kill_all_active_procs()

            for fut in done_futs:
                in_flight.pop(fut)
                try:
                    rec = fut.result()
                except Exception as exc:
                    print(f"  [worker error: {exc}]", flush=True)
                    continue

                if rec["status"] == "ABORTED":
                    continue

                if rec["status"] == "SAT":
                    queens = decode_sat_model(meta["M"], meta["N"], rec.pop("pos_lits", []))
                    ok, uncov = verify_queens(meta["M"], meta["N"], queens)
                    sol_data = {
                        "M": meta["M"],
                        "N": meta["N"],
                        "Q": meta["Q"],
                        "mode": meta["mode"],
                        "cube_id": rec["cid"],
                        "verified": ok,
                        "uncovered": uncov,
                        "queens": queens,
                    }
                    sol_path.write_text(json.dumps(sol_data, indent=2))
                    append_progress(progress_path, rec)
                    print(f"\n*** FOUND SAT SOLUTION on cube {rec['cid']}! Verified={ok} (uncov={uncov}) ***")
                    print(f"Queens (1-indexed): {queens}")
                    stop_event.set()
                    _kill_all_active_procs()
                    break

                append_progress(progress_path, rec)
                completed_this_session += 1
                total_done = len(done) + completed_this_session

                if completed_this_session % max(1, args.report_every) == 0:
                    print(
                        f"  [{total_done}/{target_total}] last cube {rec['cid']}: "
                        f"{rec['status']} in {rec['sec']:.2f}s (session elapsed {time.monotonic()-t_run_start:.0f}s)",
                        flush=True,
                    )

                if not stop_event.is_set():
                    try:
                        cid, cube = next(pending_iter)
                        in_flight[submit_fn(cid, cube)] = cid
                    except StopIteration:
                        pass

            if stop_event.is_set():
                for f in list(in_flight.keys()):
                    f.cancel()
                break
    finally:
        _kill_all_active_procs()
        executor.shutdown(wait=False, cancel_futures=True)

    print_status(work_dir)


def cmd_direct_sat(args) -> None:
    work_dir = Path(args.work)
    meta = json.loads((work_dir / "meta.json").read_text())
    cnf_path = work_dir / "model.cnf"
    kind, backend = detect_sat_backend(args.solver)
    print(f"Running direct SAT ({kind}:{backend}) on {cnf_path} (time_limit={args.time_limit}s)...")
    t0 = time.monotonic()

    if kind == "cli":
        cmd = [backend, str(cnf_path)]
        if args.time_limit > 0:
            if "cadical" in Path(backend).name:
                cmd = [backend, "-t", str(int(args.time_limit)), str(cnf_path)]
            elif "kissat" in Path(backend).name:
                cmd = [backend, f"--time={int(args.time_limit)}", str(cnf_path)]
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        except KeyboardInterrupt:
            print(f"\nStopped by user after {time.monotonic() - t0:.1f}s.")
            return
        elapsed = time.monotonic() - t0
        if proc.returncode == 10:
            pos_lits = [int(t) for ln in proc.stdout.splitlines() if ln.startswith("v ") for t in ln[2:].split() if int(t) > 0]
            queens = decode_sat_model(meta["M"], meta["N"], pos_lits)
            ok, uncov = verify_queens(meta["M"], meta["N"], queens)
            (work_dir / "FOUND_SOLUTION.json").write_text(json.dumps({
                "M": meta["M"], "N": meta["N"], "Q": meta["Q"], "mode": meta["mode"],
                "verified": ok, "uncovered": uncov, "queens": queens, "elapsed_sec": elapsed,
            }, indent=2))
            print(f"SAT in {elapsed:.2f}s! Verified={ok} (uncov={uncov})\nQueens: {queens}")
        elif proc.returncode == 20:
            print(f"UNSAT in {elapsed:.2f}s for mode '{meta['mode']}' (Q <= {meta['Q']}).")
        else:
            print(f"Stopped / Timeout after {elapsed:.2f}s (exit code {proc.returncode}).")
    else:
        from pysat.solvers import Solver
        _, clauses = parse_dimacs_cnf(cnf_path)
        s = Solver(name=backend, bootstrap_with=clauses)
        timer = None
        if args.time_limit > 0:
            timer = threading.Timer(args.time_limit, s.interrupt)
            timer.start()
        try:
            res = s.solve_limited(expect_interrupt=True)
        except KeyboardInterrupt:
            s.interrupt()
            print(f"\nStopped by user after {time.monotonic() - t0:.1f}s.")
            s.delete()
            return
        finally:
            if timer:
                timer.cancel()
        elapsed = time.monotonic() - t0
        if res is True:
            pos_lits = [v for v in (s.get_model() or []) if v > 0]
            queens = decode_sat_model(meta["M"], meta["N"], pos_lits)
            ok, uncov = verify_queens(meta["M"], meta["N"], queens)
            (work_dir / "FOUND_SOLUTION.json").write_text(json.dumps({
                "M": meta["M"], "N": meta["N"], "Q": meta["Q"], "mode": meta["mode"],
                "verified": ok, "uncovered": uncov, "queens": queens, "elapsed_sec": elapsed,
            }, indent=2))
            print(f"SAT in {elapsed:.2f}s! Verified={ok} (uncov={uncov})\nQueens: {queens}")
        elif res is False:
            print(f"UNSAT in {elapsed:.2f}s for mode '{meta['mode']}' (Q <= {meta['Q']}).")
        else:
            print(f"Timeout after {elapsed:.2f}s.")
        s.delete()


def cmd_direct_mip(args) -> None:
    work_dir = Path(args.work)
    meta = json.loads((work_dir / "meta.json").read_text())
    lp_path = work_dir / "model.lp"
    kind, backend = detect_mip_backend(args.solver)
    print(f"Running direct MIP ({kind}:{backend}, threads={args.workers}, time_limit={args.time_limit}s) on {lp_path}...")

    if kind == "highspy":
        import highspy
        h = highspy.Highs()
        h.setOptionValue("threads", args.workers)
        if args.time_limit > 0:
            h.setOptionValue("time_limit", float(args.time_limit))
        h.readModel(str(lp_path))
        h.run()
        status = h.modelStatusToString(h.getModelStatus())
        print(f"HiGHS finished with status: {status}")
        sol = h.getSolution()
        if sol.value_valid:
            lp = h.getLp()
            queens = []
            for idx, val in enumerate(sol.col_value):
                if val > 0.5:
                    name = lp.col_names_[idx]
                    if name.startswith("x_"):
                        _, r, c = name.split("_")
                        queens.append((int(r) + 1, int(c) + 1))
            queens.sort()
            ok, uncov = verify_queens(meta["M"], meta["N"], queens)
            print(f"Found {len(queens)} queens | Verified={ok} (uncov={uncov})\nQueens: {queens}")
            if ok and len(queens) <= meta["Q"]:
                (work_dir / "FOUND_SOLUTION.json").write_text(json.dumps({
                    "M": meta["M"], "N": meta["N"], "Q": meta["Q"], "mode": meta["mode"],
                    "verified": ok, "uncovered": uncov, "queens": queens,
                }, indent=2))
    else:
        name = Path(backend).name
        if "highs" in name:
            cmd = [backend, str(lp_path), f"--threads={args.workers}"]
            if args.time_limit > 0:
                cmd.append(f"--time_limit={args.time_limit}")
        elif "gurobi" in name:
            cmd = [backend, f"Threads={args.workers}", str(lp_path)]
            if args.time_limit > 0:
                cmd.insert(1, f"TimeLimit={args.time_limit}")
        else:
            cmd = [backend, str(lp_path), "threads", str(args.workers), "solve"]
        subprocess.run(cmd)


def main():
    p = argparse.ArgumentParser(description="Resumable SAT/MIP & Cube-and-Conquer runner for Queen Domination")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_sc = sub.add_parser("sample-cubes", help="Resumable parallel Cube-and-Conquer sampling / solving")
    p_sc.add_argument("--work", type=str, default="runs/v1-general", help="Work directory created by generate_model.py")
    p_sc.add_argument("--workers", type=int, default=os.cpu_count() or 12, help="Parallel worker processes")
    p_sc.add_argument("--max-cubes", type=int, default=100, help="Target number of cubes to complete (0 = ALL cubes)")
    p_sc.add_argument("--cube-timeout", type=float, default=120.0, help="Per-cube timeout in seconds (default: 120s)")
    p_sc.add_argument("--time-limit", type=float, default=0.0, help="Overall session time limit in seconds (0 = unlimited)")
    p_sc.add_argument("--solver", type=str, default="auto", help="SAT solver: auto, cadical, kissat, pysat")
    p_sc.add_argument("--retry-timeouts", action="store_true", help="Re-attempt previously timed-out cubes")
    p_sc.add_argument("--report-every", type=int, default=5, help="Print progress every N completed cubes")

    p_ds = sub.add_parser("direct-sat", help="Run SAT solver directly on full model.cnf")
    p_ds.add_argument("--work", type=str, default="runs/v1-general")
    p_ds.add_argument("--time-limit", type=float, default=3600.0, help="Time limit in seconds (default: 3600s)")
    p_ds.add_argument("--solver", type=str, default="auto", help="SAT solver: auto, cadical, kissat, pysat")

    p_dm = sub.add_parser("direct-mip", help="Run MIP solver (HiGHS/Gurobi/CBC) directly on model.lp")
    p_dm.add_argument("--work", type=str, default="runs/v1-general")
    p_dm.add_argument("--workers", type=int, default=os.cpu_count() or 12)
    p_dm.add_argument("--time-limit", type=float, default=3600.0)
    p_dm.add_argument("--solver", type=str, default="auto", help="MIP solver: auto, highs, highspy, gurobi_cl, cbc")

    p_st = sub.add_parser("status", help="Show progress and live runtime projection")
    p_st.add_argument("--work", type=str, default="runs/v1-general")

    args = p.parse_args()
    if args.cmd == "sample-cubes":
        cmd_sample_cubes(args)
    elif args.cmd == "direct-sat":
        cmd_direct_sat(args)
    elif args.cmd == "direct-mip":
        cmd_direct_mip(args)
    elif args.cmd == "status":
        print_status(Path(args.work))


if __name__ == "__main__":
    main()
