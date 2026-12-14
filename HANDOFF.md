# Agent Handoff: Proving Non-Monotonicity of Queen Domination at $24 \times 34 \to 25 \times 34$

## 1. Objective & Mathematical Context

We are investigating **non-monotonicity of the standard queen domination number** $\gamma(Q_{m \times n})$ on rectangular chessboards (where a queen attacks its own square plus its row, column, and both diagonals).

- **Literature baseline:** Bozóki, Gál, Marosi, and Weakley (*Electronic Journal of Combinatorics*, 2019; `arXiv:1606.02060`) computed exact values for $4 \le m \le n \le 18$ and found **only one** monotonicity failure for $\gamma$:
  $$\gamma(Q_{8 \times 11}) = 6 \;>\; 5 = \gamma(Q_{9 \times 11}) = \gamma(Q_{10 \times 11}) = \gamma(Q_{11 \times 11})$$
  (and a second failure for *independent* queen domination at $i(Q_{11 \times 18}) = 9 > 8 = i(Q_{12 \times 18})$).
- **Our candidate discovery above $20 \times 20$:** Across a 159-board heuristic sweep beyond $18 \times 18$ ($N = 19\text{–}22$ with $M \ge 11$, and $N = 23\text{–}35$ with $M \ge 21$), **one single candidate monotonicity drop survived**:
  - **Strictly larger board (`25 × 34`):** **PROVED & INDEPENDENTLY VERIFIED** $\gamma(Q_{25 \times 34}) \le 16$ (`0` uncovered squares out of 850):
    ```
    1-indexed (row, col):
    (1,25) (2,30) (4,13) (4,19) (5,2) (7,7) (10,1) (13,31)
    (13,34) (16,4) (19,22) (21,33) (22,16) (22,28) (24,5) (25,10)
    ```
  - **Smaller board (`24 × 34`):** $\gamma(Q_{24 \times 34}) \le 17$ is verified. We want to **prove $\gamma(Q_{24 \times 34}) \ge 17$** (i.e., `24 × 34` with $Q = 16$ queens is **UNSAT**) — or find a hidden 16-queen cover if one exists.
  - Note: Removing `(25, 10)` from the `25 × 34` cover leaves 26 uncovered squares in `24 × 34` along three lines ($c=10$, $r+c=35$, $r-c=15$) whose unique intersection is `(25, 10)`.
  - Evidence so far: `24 × 34` at $Q = 16$ resisted ~590M multi-strategy local-search steps (`550,629` visits to `uncov = 1`, `0` hits), **100% of $180^\circ$-symmetric covers** (`1,024/1,024` cubes UNSAT), and **78/100** randomly sampled lossless v1 SAT cubes (0 SAT).

---

## 2. Environment & User Preferences

- **Hardware:** Linux workstation with **12 CPU threads** (`nproc = 12`).
- **Installed tools:**
  - `/home/gals/.local/bin/kissat` (**Kissat 4.0.4**) — fastest solver on this problem (~2× faster than CaDiCaL)
  - `/home/gals/.local/bin/cadical` (**CaDiCaL 3.1.0**)
  - `gcc`, `g++`, `python3`, `numpy`
  - *(Note: `march_cu`, `highspy`, `pysat`, `gurobi` are NOT installed locally; remember to include `export PATH="$HOME/.local/bin:$PATH"` when invoking `kissat`/`cadical`.)*
- **CRITICAL USER PREFERENCES:**
  1. **Always give a runtime estimate and get explicit approval before running long computations.**
  2. **Everything must be cleanly pausable (`Ctrl+C`) and resumable** across arbitrary sessions (and ideally portable/shardable if moved to a cloud VM later).

---

## 3. Workspace Inventory (`/home/gals/dev/queen_24x34/`)

| Path | Description & Current Status |
| :--- | :--- |
| `generate_model.py` | v1 generator (Sinz sequential counters, `half-count` $D_2$ symmetry, `AtMost-116` perimeter cut, LP export, depth-14 cube splitter). Produces 34,233 vars / 85,217 clauses. |
| `generate_model_v2.py` | **v2 optimized lossless SAT generator** (see Section 4). Unit-tested 100% against `8×11` UNSAT, `9×11` SAT, `25×34` SAT, and exhaustive 256/256 `add_lex_geq` check. |
| `run_resumable.py` | Multi-threaded CLI (`ThreadPoolExecutor` + tracked `Popen` for instant clean `Ctrl+C` kill) & `pysat` Cube-and-Conquer runner with atomic `fsync` JSONL checkpointing (`progress.jsonl`). **Does NOT yet pass `--unsat` to Kissat or support adaptive sub-cubing / shard ranges.** |
| `benchmark_v2.py` | 30-minute head-to-head benchmark script (already completed; results in Section 4). |
| `README.md` | User-facing usage guide (currently documents v1 workflow; update after building `v2_final`). |
| `work_24x34_Q16/` | v1 lossless model (16,384 cubes). `progress.jsonl` has **100/16,384** cubes sampled up to 7,200s cap: **78 UNSAT, 22 TIMEOUT, 0 SAT**. |
| `work_24x34_Q16_sym180/` | **COMPLETE EXACT PROOF:** 1,024/1,024 cubes UNSAT (0 timeouts, 0.7 core-hours) $\implies$ **no $180^\circ$-symmetric 16-queen cover of $24 \times 34$ exists.** |
| `work_24x34_Q16_indep/` | Pre-generated independent domination model ($i(Q_{24\times 34})$, 4,096 cubes). Not yet run. |
| `work_24x34_Q16_v2_half/` | v2 `half-count` CNF (`9,840` vars, `37,041` clauses). Generated for benchmarking. |
| `work_24x34_Q16_v2_lex/` | **v2 `lex-rc` CNF (`6,619` vars, `26,620` clauses)** — the benchmark winner! Currently only has `model.cnf` + `meta.json` (no `cubes.txt` yet). |

---

## 4. Verified Reductions & Benchmark Results (Why `v2_lex` + `kissat --unsat` + Row Sub-Cubing Wins)

### Exact Lossless Cuts in `generate_model_v2.py` (`--sym-mode lex-rc`)
1. **Rostami & Bright geometric line-variable encoding:** 816 square vars `x[r][c]` (IDs `1..816`) + 172 line vars `R[0..23]` (`817..840`), `C[0..33]` (`841..874`), `D[0..56]`, `A[0..56]`; 4-literal covering clauses `R[r] | C[c] | D[r-c+33] | A[r+c]`.
2. **Shared binary-tree Totalizer** for white queens (`qW`), black queens (`qB`), and total (`qW + qB <= 16`) — cuts depth from 816 to 9 and cuts total variables **5.2×** (`34,233 -> 6,619`).
3. **Compact positive downward Totalizer** for the exact convex-perimeter cut:
   $$r_{\text{occ}} + c_{\text{occ}} + d_{\text{occ}} + a_{\text{occ}} \ge 24 + 34 - 2 = 56$$
4. **Exact Case-1 / Case-2 conditional color-parity cascade** (36 clauses):
   - Globally: $4 \le q_W, q_B \le 12$.
   - Whenever both an empty odd row and an empty even row exist (Case 1): $\min(c_0, c_1) \ge 1$, $5 \le q_W, q_B \le 11$, and conditional tightening ($c_i \le 6 \Rightarrow q_W, q_B \le 10$; $c_i \le 4 \Rightarrow q_W, q_B \le 9$; $c_i \le 2 \Rightarrow q_W, q_B \le 8$).
5. **Exact $D_2$ lex-leader symmetry breaking (`lex-rc`):**
   - `R[0..11] >=_lex R[23..12]` AND `C[0..16] >=_lex C[33..17]`.
   - Since vertical flip only permutes `R` (leaving `C` fixed) and horizontal flip only permutes `C` (leaving `R` fixed), enforcing both simultaneously is **100% lossless**.
   - On the 14 outer branching variables (`R[0..3], R[20..23], C[0..2], C[31..33]`), this **provably eliminates 11,488 / 16,384 (70.12%) of cubes immediately**, leaving **exactly `136 * 36 = 4,896` surviving outer cubes**!

### Measured 30-Minute Benchmark Results (`benchmark_v2.py`)
- **`kissat --unsat` vs. default `kissat`** (on 11 mutually-UNSAT `R+=3,4,5` cubes): **2.94× speedup** (up to **3.81×** on hard `R+=5` cubes).
- **`v2 (lex-rc)` + `kissat --unsat`** (on 24 unbiased cubes `0..23`): **3.35× fewer cubes** (only 8/24 survived `lex-rc`, matching `29.88%` theory) **AND** faster on surviving cubes (`cid 0: 142s vs 189s`, `cid 3: 37s vs 67s`) $\implies$ **~10×–12× true unbiased speedup**.
- **Adaptive 16-way row sub-cubing** on hard `R+=5` cube `cid=4` (v1 baseline `5,653.8s`): splitting by 4 more rows (`R[4], R[5], R[18], R[19]`) + `kissat --unsat` proved **all 16/16 sub-cubes UNSAT in `1,266.1s` total CPU** (`257.8s` wall on 12 cores, max sub-cube `223.9s`) $\implies$ **4.47× total CPU speedup** (`~1.5×` extra superlinear gain on top of `kissat --unsat`).
- **Combined realistic speedup:** **~12×–18×** over v1 baseline (`45,000–85,000` core-hours) $\implies$ **~3,000 to 7,000 core-hours total**:
  - **Local 12-core PC (24/7):** ~10–24 days (~1.5–3.5 weeks)
  - **Local 12-core PC (10 hrs/night):** ~3.5–8 weeks
  - **128-core cloud VM (AWS/GCP Spot):** ~1.0–2.3 days (~$60–$220, or free with a $300 GCP trial)

---

## 5. Exact Next Tasks for the Incoming Agent

### Task 1: Build `work_24x34_Q16_v2_final` (Lossless, Adaptive, Complete Partition)
Create a generator (either extending `generate_model_v2.py` or a dedicated `build_v2_final.py`) that outputs `work_24x34_Q16_v2_final/` containing:
1. `model.cnf` + `meta.json` from `generate_model_v2.py --M 24 --N 34 --Q 16 --sym-mode lex-rc`.
2. **Pre-filtered + adaptively sub-cubed `cubes.txt`:**
   - Start from the **exact 4,896 surviving outer cubes** on `R[0..3], R[20..23], C[0..2], C[31..33]` satisfying:
     - `[R[0], R[1], R[2], R[3]] >=_lex [R[23], R[22], R[21], R[20]]` (136 of 256)
     - `[C[0], C[1], C[2]] >=_lex [C[33], C[32], C[31]]` (36 of 64)
   - **Adaptive row sub-splitting (respecting `lex-rc` on inner rows too!):**
     - For `R+ <= 4`: keep as 1 cube (already fast: seconds to ~10 min with `kissat --unsat`).
     - For `R+ == 5`: split on 4 more inward rows `R[4], R[5], R[18], R[19]` (16 sub-cubes; note: if the outer 4 row pairs were a palindrome `R[0..3] == R[23..20]`, also prune `[R[4], R[5]] <_lex [R[19], R[18]]`!).
     - For `R+ >= 6`: split on 6 more inward rows `R[4], R[5], R[6], R[17], R[18], R[19]` (64 sub-cubes, pruning palindrome violations as above — also prune any sub-cube with `> 16` positive `R` literals!).
   - **Shuffle deterministically** (or store cube weight `2^(-depth)` in metadata!) so **early sampling gives an exact unbiased full-proof runtime forecast** even with variable-depth cubes!
   - **CRITICAL VERIFICATION STEP:** Write an automated unit test proving that:
     1. Every truth assignment to all branched variables that satisfies `R_top >=_lex R_bot`, `C_left >=_lex C_right`, and `sum(R) <= 16` matches **at least one** (in fact **exact 1**) cube in `cubes.txt` (100% disjoint & complete partition — zero missing cases!).
     2. Running the exact same partition logic on `9×11 Q=5` finds SAT, and on `8×11 Q=5` proves every single cube UNSAT.

### Task 2: Upgrade `run_resumable.py` for `v2_final` Production Runs
1. **Pass `--unsat` to `kissat` (and `cadical`)** by default (or via `--unsat` flag enabled by default for UNSAT proofs).
2. **Weighted runtime projection in `status`:** Since adaptive sub-cubes have different depths (weights `w_i = 2^(-depth_i)`), compute **both** the exact remaining-cube projection AND a stratified projection by `depth` / `R+`, so early progress reports stay accurate even when cubes are shuffled.
3. **Cloud / multi-machine sharding support:** Add `--start-idx` / `--end-idx` (or `--shard K/M`) and a `merge-progress` subcommand so the user can run locally, move to a cloud VM, or split across local + cloud and merge `progress.jsonl` files seamlessly without losing a single completed cube.
4. **Optional DRAT proof logging flag (`--proof-dir`):** In case the user eventually wants independently verifiable DRAT certificates (matching Rostami & Bright's publication standard), allow optional `--proof-dir` for `kissat`.

### Task 3: Calibrate & Execute (With User Approval!)
1. **Quick 15–30 min calibration** on `work_24x34_Q16_v2_final` (e.g., 50–100 shuffled cubes across 12 cores, after giving the user the runtime estimate and getting approval) to measure the **exact** uncensored mean time on the new adaptive `v2_final` partition (including the split `R+ = 6, 7, 8` cubes!).
2. Use that exact calibration to decide with the user:
   - Run full proof locally overnight over ~2–4 weeks, **OR**
   - Spin up a 128–192 core AWS/GCP Spot VM for ~1–2 days to finish the entire lossless proof cleanly.
3. *(Optional side quest if user wants another quick local win:)* `work_24x34_Q16_indep/` is already generated and ready to prove $i(Q_{24 \times 34}) \ge 17$.

---

## 6. Critical Gotchas & Invariants (Do Not Break!)

1. **NEVER combine `half-count` (`lower <= 8`) with `lex-rc` (`R_top >=_lex R_bot`)** in the same CNF — they use different $D_2$ symmetry representatives and combining both would be **unsound** (could falsely return UNSAT!). Use `lex-rc` alone.
2. **NEVER prune palindrome sub-cubes (`R[4..5] <_lex R[19..18]`) unless the outer prefix `R[0..3]` strictly equals `R[23..20]`.** If `R[0..3] >_lex R[23..20]`, then all 16 combinations of `R[4..5], R[18..19]` are valid and MUST be kept!
3. **Do NOT assume `R[0]=1` or `R[23]=1` on `24 × 34`** — full-span anchoring is a necessary condition for the *larger* board (`25 × 34`), NOT for `24 × 34`!
4. **If ANY cube ever returns SAT:** `run_resumable.py` decodes variables `1..816` into 1-indexed `(row, col)` queens, independently verifies all 816 squares are attacked, saves `FOUND_SOLUTION.json`, and halts all workers. Keep `x[r][c]` strictly at variable IDs `1..M*N` in `model.cnf`!
