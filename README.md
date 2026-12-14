# Resumable Queen Domination SAT / MIP & Cube-and-Conquer Toolkit

Built to test **$24 \times 34$ with $Q = 16$ queens** (and any general $M \times N, Q$ board) on your own machine—with **crash-safe, Ctrl+C-resumable checkpointing**—before ever spending money on cloud compute.

## What's Inside
- `generate_model.py`: Builds both a **line-variable DIMACS CNF** (Rostami & Bright geometric encoding) and a **CPLEX `.lp` MIP** file, with exact lossless reductions:
  1. 172 auxiliary line variables (4-literal square covering clauses)
  2. Exact $D_2$ symmetry breaking
  3. Exact convex-perimeter line-collision cut ($r_{\text{occ}} + c_{\text{occ}} + d_{\text{occ}} + a_{\text{occ}} \ge M + N - 2$; for $24\times 34$, $\ge 56$)
  4. Exact color-parity lower bounds (for $24\times 34, Q=16$: $4 \le q_W, q_B \le 12$)
  5. Deterministic, shuffled geometric cube partition (`cubes.txt`) for unbiased Cube-and-Conquer sampling
- `run_resumable.py`: Multi-process runner with per-cube atomic JSONL checkpointing (`progress.jsonl`), clean `Ctrl+C` shutdown, instant resume, independent solution verification, and live 12-core / 128-core runtime projections.

---

## 1. Install a Free Solver (1 minute)

Pick either Python packages (easiest) or native binaries:

```bash
# Easiest — installs CaDiCaL 1.9.5 (SAT) and HiGHS (MIP) in one command:
pip install python-sat highspy
```

*(Optional: for maximum speed, compile native `cadical` or `kissat` and put it on your `PATH`; `run_resumable.py` auto-detects CLI binaries first and falls back to `python-sat`.)*

---

## 2. Generate the Reduced $24 \times 34, Q = 16$ Models

```bash
cd /home/gals/dev/queen_24x34
python3 generate_model.py --M 24 --N 34 --Q 16 --mode lossless --cube-depth 14 --out work_24x34_Q16
```

You can also generate fast structured subspaces to certify in minutes–hours:
- `--mode symmetric-180` ($180^\circ$ rotationally symmetric covers)
- `--mode independent` (mutually non-attacking queens, $i(Q_{24 \times 34})$)
- `--mode full-row-parity` (Case-2 slice: all 12 odd rows occupied)

---

## 3. Run the Resumable Smoke Test (Stop & Resume Anytime!)

### Step A — Quick Direct Checks (1 hour each, optional)
```bash
# Direct SAT (CaDiCaL / Kissat) for 1 hour:
python3 run_resumable.py direct-sat --work work_24x34_Q16 --time-limit 3600

# Direct MIP (HiGHS across 12 threads) for 1 hour:
python3 run_resumable.py direct-mip --work work_24x34_Q16 --workers 12 --time-limit 3600
```

### Step B — Resumable Cube-and-Conquer Sampling (Recommended!)
```bash
# Sample 100 random cubes across 12 cores (120s per-cube timeout):
python3 run_resumable.py sample-cubes \
  --work work_24x34_Q16 \
  --workers 12 \
  --max-cubes 100 \
  --cube-timeout 120
```

- **Stopping safely:** Press **`Ctrl+C`** once (or pass `--time-limit 7200` for a 2-hour session). Every completed cube is already flushed and `fsync`ed to `work_24x34_Q16/progress.jsonl`.
- **Resuming later:** Run the **exact same command** again. It automatically skips all completed cubes and picks up where you left off.
- **Checking live progress & cloud runtime forecast anytime:**
  ```bash
  python3 run_resumable.py status --work work_24x34_Q16
  ```
- **If a 16-queen solution is ever found:** All workers stop immediately, the solution is independently verified against all $24 \times 34 = 816$ squares, and the 1-indexed queen coordinates are saved to `work_24x34_Q16/FOUND_SOLUTION.json`.
- **Scaling to the full proof** (if the forecast looks feasible!): just pass `--max-cubes 0` (meaning all cubes) and increase `--cube-timeout` with `--retry-timeouts` for any timed-out cubes.
