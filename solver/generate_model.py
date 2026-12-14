#!/usr/bin/env python3
"""
Generate reduced SAT (DIMACS CNF) and MIP (CPLEX LP) models for the
M x N Queen Domination problem with Q queens (default: 24x34, Q=16).

Includes:
  1. Rostami & Bright (2025/2026) geometric line-variable encoding (4-literal square clauses)
  2. Exact D2 symmetry breaking (vertical + horizontal reflection)
  3. Exact convex-perimeter line-collision cut: r_occ + c_occ + d_occ + a_occ >= M + N - 2
  4. Exact color-parity lower bounds on white/black queen counts
  5. Optional structured subspace modes (symmetric-180, independent, full-row-parity)
  6. Deterministic geometric cube generator for resumable Cube-and-Conquer sampling
"""

import argparse
import json
import math
import os
import random
from pathlib import Path
from typing import Dict, List, Tuple


def compute_exact_color_bound(M: int, N: int, Q: int) -> int:
    """
    Compute the provably lossless lower bound on min(q_W, q_B) across ALL valid
    Q-queen dominating sets of an M x N board.

    Proof:
      Let r_o, r_e be occupied odd/even rows (0-indexed: even index = 1-indexed odd row),
      c_o, c_e be occupied odd/even cols, with r_o + r_e <= Q and c_o + c_e <= Q.
      Let R0 = ceil(M/2), R1 = floor(M/2), C0 = ceil(N/2), C1 = floor(N/2).
      - If an empty row of parity 0 exists (r0 < R0):
          uncovered white squares = C0 - c0, uncovered black = C1 - c1
          => 2*qW >= C0 - c0 and 2*qB >= C1 - c1
      - If an empty row of parity 1 exists (r1 < R1):
          uncovered white squares = C1 - c1, uncovered black = C0 - c0
          => 2*qW >= C1 - c1 and 2*qB >= C0 - c0
      - Symmetrically for empty columns of parity 0 and parity 1.
    Returns the minimum feasible value of min(qW, qB) over all (r0, r1, c0, c1).
    """
    R0, R1 = (M + 1) // 2, M // 2
    C0, C1 = (N + 1) // 2, N // 2
    best_min_color = Q  # will take min over all feasible profiles

    for r0 in range(min(R0, Q) + 1):
        for r1 in range(min(R1, Q - r0) + 1):
            for c0 in range(min(C0, Q) + 1):
                for c1 in range(min(C1, Q - c0) + 1):
                    lb_w = 0
                    lb_b = 0
                    if r0 < R0:
                        lb_w = max(lb_w, math.ceil((C0 - c0) / 2))
                        lb_b = max(lb_b, math.ceil((C1 - c1) / 2))
                    if r1 < R1:
                        lb_w = max(lb_w, math.ceil((C1 - c1) / 2))
                        lb_b = max(lb_b, math.ceil((C0 - c0) / 2))
                    if c0 < C0:
                        lb_w = max(lb_w, math.ceil((R0 - r0) / 2))
                        lb_b = max(lb_b, math.ceil((R1 - r1) / 2))
                    if c1 < C1:
                        lb_w = max(lb_w, math.ceil((R1 - r1) / 2))
                        lb_b = max(lb_b, math.ceil((R0 - r0) / 2))
                    if lb_w + lb_b <= Q:
                        best_min_color = min(best_min_color, lb_w, lb_b)
    return max(0, best_min_color)


class CNFBuilder:
    def __init__(self):
        self.num_vars = 0
        self.clauses: List[List[int]] = []

    def new_var(self) -> int:
        self.num_vars += 1
        return self.num_vars

    def add_clause(self, lits: List[int]) -> None:
        self.clauses.append(lits)

    def add_at_most_seq(self, lits: List[int], k: int) -> None:
        """Sinz sequential counter encoding for sum(lits) <= k."""
        n = len(lits)
        if k >= n:
            return
        if k == 0:
            for x in lits:
                self.add_clause([-x])
            return
        if k == 1 and n <= 8:
            # Pairwise is tiny for small groups
            for i in range(n):
                for j in range(i + 1, n):
                    self.add_clause([-lits[i], -lits[j]])
            return
        # s[i][j] means at least (j+1) of lits[0..i] are true, for 0 <= i < n-1, 0 <= j < k
        s = [[self.new_var() for _ in range(k)] for _ in range(n - 1)]
        # i = 0
        self.add_clause([-lits[0], s[0][0]])
        for j in range(1, k):
            self.add_clause([-s[0][j]])
        # 1 <= i < n - 1
        for i in range(1, n - 1):
            self.add_clause([-lits[i], s[i][0]])
            self.add_clause([-s[i - 1][0], s[i][0]])
            for j in range(1, k):
                self.add_clause([-lits[i], -s[i - 1][j - 1], s[i][j]])
                self.add_clause([-s[i - 1][j], s[i][j]])
            self.add_clause([-lits[i], -s[i - 1][k - 1]])
        # i = n - 1
        self.add_clause([-lits[n - 1], -s[n - 2][k - 1]])

    def add_at_least_totalizer(self, lits: List[int], k: int) -> None:
        """
        Binary-tree totalizer for sum(lits) >= k (equivalently sum(-lits) <= n - k).
        Compact and arc-consistent even for larger k (like k=56 out of 172).
        """
        n = len(lits)
        if k <= 0:
            return
        if k > n:
            self.add_clause([])  # UNSAT
            return
        # Encode AtMost(n - k) on negated literals using a bounded totalizer
        ub = n - k
        neg_lits = [-x for x in lits]

        def build(sub: List[int]) -> List[int]:
            m = len(sub)
            if m == 1:
                return sub
            mid = m // 2
            left = build(sub[:mid])
            right = build(sub[mid:])
            out_len = min(m, ub + 1)
            out = [self.new_var() for _ in range(out_len)]
            # For every a in 0..len(left), b in 0..len(right) with 1 <= a + b <= out_len:
            # left[a-1] & right[b-1] -> out[a+b-1]
            # (If a+b == ub+1, out[ub] is forbidden!)
            for a in range(len(left) + 1):
                for b in range(len(right) + 1):
                    s = a + b
                    if s == 0:
                        continue
                    if s > ub + 1:
                        continue
                    clause = []
                    if a > 0:
                        clause.append(-left[a - 1])
                    if b > 0:
                        clause.append(-right[b - 1])
                    if s <= ub:
                        clause.append(out[s - 1])
                        self.add_clause(clause)
                    else:
                        # s == ub + 1: forbid directly!
                        self.add_clause(clause)
            return out[:ub]

        build(neg_lits)


def build_models(
    M: int,
    N: int,
    Q: int,
    mode: str,
    out_dir: Path,
    num_cubes: int,
    cube_depth: int,
    seed: int,
) -> Dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    cnf = CNFBuilder()

    # 1. Square variables x[r][c] (0-indexed)
    x = [[cnf.new_var() for _ in range(N)] for _ in range(M)]
    all_x = [x[r][c] for r in range(M) for c in range(N)]

    # 2. Auxiliary geometric line variables (Rostami & Bright encoding)
    R = [cnf.new_var() for _ in range(M)]
    C = [cnf.new_var() for _ in range(N)]
    num_d = M + N - 1
    D = [cnf.new_var() for _ in range(num_d)]  # index = r - c + (N - 1)
    A = [cnf.new_var() for _ in range(num_d)]  # index = r + c

    # Group squares by line
    row_sq = [[x[r][c] for c in range(N)] for r in range(M)]
    col_sq = [[x[r][c] for r in range(M)] for c in range(N)]
    d1_sq: List[List[int]] = [[] for _ in range(num_d)]
    d2_sq: List[List[int]] = [[] for _ in range(num_d)]
    for r in range(M):
        for c in range(N):
            d1_sq[r - c + (N - 1)].append(x[r][c])
            d2_sq[r + c].append(x[r][c])

    # Line equivalence clauses: L <-> OR_{v in line} v
    for r in range(M):
        cnf.add_clause([-R[r]] + row_sq[r])
        for v in row_sq[r]:
            cnf.add_clause([-v, R[r]])
    for c in range(N):
        cnf.add_clause([-C[c]] + col_sq[c])
        for v in col_sq[c]:
            cnf.add_clause([-v, C[c]])
    for d in range(num_d):
        cnf.add_clause([-D[d]] + d1_sq[d])
        for v in d1_sq[d]:
            cnf.add_clause([-v, D[d]])
        cnf.add_clause([-A[d]] + d2_sq[d])
        for v in d2_sq[d]:
            cnf.add_clause([-v, A[d]])

    # 3. 4-literal square domination clauses
    for r in range(M):
        for c in range(N):
            cnf.add_clause([R[r], C[c], D[r - c + (N - 1)], A[r + c]])

    # 4. Global cardinality: at most Q queens (and redundant line caps <= Q)
    cnf.add_at_most_seq(all_x, Q)
    cnf.add_at_most_seq(R, Q)
    cnf.add_at_most_seq(C, Q)
    cnf.add_at_most_seq(D, Q)
    cnf.add_at_most_seq(A, Q)

    # 5. Exact lossless D2 symmetry breaking:
    #    Flip vertically so lower half has <= floor(Q/2) queens
    #    Flip horizontally so right half has <= floor(Q/2) queens
    lower_x = [x[r][c] for r in range((M + 1) // 2, M) for c in range(N)]
    right_x = [x[r][c] for r in range(M) for c in range((N + 1) // 2, N)]
    if mode != "symmetric-180":
        cnf.add_at_most_seq(lower_x, Q // 2)
        cnf.add_at_most_seq(right_x, Q // 2)

    # 6. Exact lossless convex-perimeter line-collision cut (valid when M - Q >= 2 and N - Q >= 2)
    perimeter_lb = None
    if M - Q >= 2 and N - Q >= 2:
        perimeter_lb = M + N - 2
        all_lines = R + C + D + A
        cnf.add_at_least_totalizer(all_lines, perimeter_lb)

    # 7. Exact lossless color-parity cut: min(qW, qB) >= min_color => qW, qB <= Q - min_color
    min_color = compute_exact_color_bound(M, N, Q)
    white_x = [x[r][c] for r in range(M) for c in range(N) if (r + c) % 2 == 0]
    black_x = [x[r][c] for r in range(M) for c in range(N) if (r + c) % 2 == 1]
    if min_color > 0:
        cnf.add_at_most_seq(white_x, Q - min_color)
        cnf.add_at_most_seq(black_x, Q - min_color)

    # 8. Optional structured subspace restrictions
    if mode == "symmetric-180":
        # 180-degree rotational symmetry: x[r][c] <-> x[M-1-r][N-1-c]
        for r in range(M):
            for c in range(N):
                r2, c2 = M - 1 - r, N - 1 - c
                if (r, c) < (r2, c2):
                    cnf.add_clause([-x[r][c], x[r2][c2]])
                    cnf.add_clause([x[r][c], -x[r2][c2]])
        # Still allow vertical flip symmetry breaking (horizontal flip = V + rot180)
        cnf.add_at_most_seq(lower_x, Q // 2)
    elif mode == "independent":
        # Mutually non-attacking queens: at most 1 queen per row, col, diag, anti-diag
        for grp in row_sq + col_sq + d1_sq + d2_sq:
            if len(grp) > 1:
                cnf.add_at_most_seq(grp, 1)
    elif mode == "full-row-parity":
        # Case 2 slice: all rows of parity 0 (1-indexed odd rows) are occupied
        for r in range(0, M, 2):
            cnf.add_clause([R[r]])
    elif mode != "lossless":
        raise ValueError(f"Unknown mode: {mode}")

    # Write DIMACS CNF
    cnf_path = out_dir / "model.cnf"
    with open(cnf_path, "w") as f:
        f.write(f"c Queen Domination {M}x{N} Q={Q} mode={mode}\n")
        f.write(f"c Lossless cuts: perimeter_lb={perimeter_lb}, min_color={min_color}\n")
        f.write(f"p cnf {cnf.num_vars} {len(cnf.clauses)}\n")
        for cl in cnf.clauses:
            f.write(" ".join(map(str, cl)) + " 0\n")

    # Write CPLEX LP file (exact MIP formulation for HiGHS / Gurobi / CBC)
    lp_path = out_dir / "model.lp"
    write_lp_file(lp_path, M, N, Q, mode, perimeter_lb, min_color)

    # Generate deterministic Cube-and-Conquer cubes
    # We branch on the highest-impact geometric line variables (outer rows/cols/corner lines)
    # so every cube partitions the exact search space cleanly!
    cubes = generate_geometric_cubes(M, N, Q, R, C, D, A, num_cubes, cube_depth, seed)
    cubes_path = out_dir / "cubes.txt"
    with open(cubes_path, "w") as f:
        for cid, cube in enumerate(cubes):
            f.write(f"{cid} " + " ".join(map(str, cube)) + "\n")

    meta = {
        "M": M,
        "N": N,
        "Q": Q,
        "mode": mode,
        "num_vars": cnf.num_vars,
        "num_clauses": len(cnf.clauses),
        "perimeter_lb": perimeter_lb,
        "min_color_bound": min_color,
        "num_cubes": len(cubes),
        "cube_depth": cube_depth,
        "x_var_start": 1,
        "x_var_end": M * N,
        "R_vars": R,
        "C_vars": C,
        "D_vars": D,
        "A_vars": A,
    }
    meta_path = out_dir / "meta.json"
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    return meta


def write_lp_file(
    lp_path: Path,
    M: int,
    N: int,
    Q: int,
    mode: str,
    perimeter_lb: int,
    min_color: int,
) -> None:
    """Write a clean CPLEX .lp MIP file usable directly by HiGHS, Gurobi, or CBC."""
    def xname(r, c): return f"x_{r}_{c}"
    def rname(r): return f"R_{r}"
    def cname(c): return f"C_{c}"
    def dname(d): return f"D_{d}"
    def aname(a): return f"A_{a}"

    num_d = M + N - 1
    lines: List[str] = []
    lines.append(f"\\ Queen Domination {M}x{N} Q={Q} mode={mode}")
    lines.append("Minimize")
    lines.append("  obj: " + " + ".join(xname(r, c) for r in range(M) for c in range(N)))
    lines.append("Subject To")

    # Max Q queens
    lines.append("  max_q: " + " + ".join(xname(r, c) for r in range(M) for c in range(N)) + f" <= {Q}")

    # Line definitions: R_r <= sum_c x_{r,c} (sufficient for feasibility/covering)
    for r in range(M):
        lines.append(f"  def_R_{r}: " + " + ".join(xname(r, c) for c in range(N)) + f" - {rname(r)} >= 0")
    for c in range(N):
        lines.append(f"  def_C_{c}: " + " + ".join(xname(r, c) for r in range(M)) + f" - {cname(c)} >= 0")
    d1_sq: List[List[str]] = [[] for _ in range(num_d)]
    d2_sq: List[List[str]] = [[] for _ in range(num_d)]
    for r in range(M):
        for c in range(N):
            d1_sq[r - c + (N - 1)].append(xname(r, c))
            d2_sq[r + c].append(xname(r, c))
    for d in range(num_d):
        lines.append(f"  def_D_{d}: " + " + ".join(d1_sq[d]) + f" - {dname(d)} >= 0")
        lines.append(f"  def_A_{d}: " + " + ".join(d2_sq[d]) + f" - {aname(d)} >= 0")

    # Square covering: R_r + C_c + D_{r-c+N-1} + A_{r+c} >= 1
    for r in range(M):
        for c in range(N):
            lines.append(f"  cov_{r}_{c}: {rname(r)} + {cname(c)} + {dname(r - c + N - 1)} + {aname(r + c)} >= 1")

    # D2 symmetry breaking: upper >= lower and left >= right
    upper = [xname(r, c) for r in range(M // 2) for c in range(N)]
    lower = [xname(r, c) for r in range((M + 1) // 2, M) for c in range(N)]
    left = [xname(r, c) for r in range(M) for c in range(N // 2)]
    right = [xname(r, c) for r in range(M) for c in range((N + 1) // 2, N)]
    if mode != "symmetric-180":
        lines.append("  sym_v: " + " + ".join(upper) + " - " + " - ".join(lower) + " >= 0")
        lines.append("  sym_h: " + " + ".join(left) + " - " + " - ".join(right) + " >= 0")

    # Convex-perimeter line-collision cut
    if perimeter_lb is not None:
        all_line_names = (
            [rname(r) for r in range(M)]
            + [cname(c) for c in range(N)]
            + [dname(d) for d in range(num_d)]
            + [aname(a) for a in range(num_d)]
        )
        lines.append("  perim_cut: " + " + ".join(all_line_names) + f" >= {perimeter_lb}")

    # Color-parity cuts
    white = [xname(r, c) for r in range(M) for c in range(N) if (r + c) % 2 == 0]
    black = [xname(r, c) for r in range(M) for c in range(N) if (r + c) % 2 == 1]
    if min_color > 0:
        lines.append("  color_w_lb: " + " + ".join(white) + f" >= {min_color}")
        lines.append("  color_b_lb: " + " + ".join(black) + f" >= {min_color}")

    # Exact linear column-empty color cuts (whenever Q < floor(N/2))
    if Q < N // 2:
        r0_tot, r1_tot = (M + 1) // 2, M // 2
        r0_vars = [rname(r) for r in range(0, M, 2)]
        r1_vars = [rname(r) for r in range(1, M, 2)]
        # 2*qW + sum_{r even_idx} R_r >= r0_tot
        lines.append("  cpar_w0: " + " + ".join(f"2 {w}" for w in white) + " + " + " + ".join(r0_vars) + f" >= {r0_tot}")
        lines.append("  cpar_w1: " + " + ".join(f"2 {w}" for w in white) + " + " + " + ".join(r1_vars) + f" >= {r1_tot}")
        lines.append("  cpar_b0: " + " + ".join(f"2 {b}" for b in black) + " + " + " + ".join(r0_vars) + f" >= {r0_tot}")
        lines.append("  cpar_b1: " + " + ".join(f"2 {b}" for b in black) + " + " + " + ".join(r1_vars) + f" >= {r1_tot}")

    # Subspace modes
    if mode == "symmetric-180":
        for r in range(M):
            for c in range(N):
                r2, c2 = M - 1 - r, N - 1 - c
                if (r, c) < (r2, c2):
                    lines.append(f"  rot_{r}_{c}: {xname(r, c)} - {xname(r2, c2)} = 0")
        lines.append("  sym_v: " + " + ".join(upper) + " - " + " - ".join(lower) + " >= 0")
    elif mode == "independent":
        for r in range(M):
            lines.append(f"  ind_R_{r}: " + " + ".join(xname(r, c) for c in range(N)) + " <= 1")
        for c in range(N):
            lines.append(f"  ind_C_{c}: " + " + ".join(xname(r, c) for r in range(M)) + " <= 1")
        for d in range(num_d):
            if len(d1_sq[d]) > 1:
                lines.append(f"  ind_D_{d}: " + " + ".join(d1_sq[d]) + " <= 1")
            if len(d2_sq[d]) > 1:
                lines.append(f"  ind_A_{d}: " + " + ".join(d2_sq[d]) + " <= 1")
    elif mode == "full-row-parity":
        for r in range(0, M, 2):
            lines.append(f"  frp_{r}: {rname(r)} = 1")

    lines.append("Binary")
    all_vars = (
        [xname(r, c) for r in range(M) for c in range(N)]
        + [rname(r) for r in range(M)]
        + [cname(c) for c in range(N)]
        + [dname(d) for d in range(num_d)]
        + [aname(a) for a in range(num_d)]
    )
    # Wrap cleanly at 12 vars per line
    for i in range(0, len(all_vars), 12):
        lines.append("  " + " ".join(all_vars[i : i + 12]))
    lines.append("End")

    with open(lp_path, "w") as f:
        f.write("\n".join(lines) + "\n")


def generate_geometric_cubes(
    M: int,
    N: int,
    Q: int,
    R: List[int],
    C: List[int],
    D: List[int],
    A: List[int],
    max_cubes: int,
    depth: int,
    seed: int,
) -> List[List[int]]:
    """
    Create a complete, disjoint partition of the search space into 2^depth cubes
    by branching on high-impact geometric line variables (outer rows, outer cols,
    and center rows/cols), then optionally shuffle deterministically for unbiased
    Monte Carlo runtime estimation.
    """
    # Select `depth` distinct high-impact line variables spanning top/bottom rows & outer cols
    branch_vars: List[int] = []
    # Interleave outer rows, outer cols, and central rows/cols
    candidates = []
    lo_r, hi_r = 0, M - 1
    lo_c, hi_c = 0, N - 1
    while len(candidates) < depth * 2:
        if lo_r <= hi_r:
            candidates.append(R[lo_r])
            if lo_r != hi_r:
                candidates.append(R[hi_r])
            lo_r += 1
            hi_r -= 1
        if lo_c <= hi_c:
            candidates.append(C[lo_c])
            if lo_c != hi_c:
                candidates.append(C[hi_c])
            lo_c += 1
            hi_c -= 1
        if lo_r > hi_r and lo_c > hi_c:
            break
    branch_vars = candidates[:depth]

    # Enumerate all 2^depth truth assignments; prune trivially impossible ones
    # (more than Q rows true or more than Q cols true)
    r_set = set(R)
    c_set = set(C)
    cubes: List[List[int]] = []
    total = 1 << len(branch_vars)
    for mask in range(total):
        cube = []
        r_true = 0
        c_true = 0
        for bit, v in enumerate(branch_vars):
            if (mask >> bit) & 1:
                cube.append(v)
                if v in r_set:
                    r_true += 1
                elif v in c_set:
                    c_true += 1
            else:
                cube.append(-v)
        if r_true <= Q and c_true <= Q:
            cubes.append(cube)

    # Deterministic shuffle so solving the first K cubes is an unbiased random sample!
    rng = random.Random(seed)
    rng.shuffle(cubes)
    if max_cubes > 0 and len(cubes) > max_cubes:
        # Note: if truncated, total_cubes in estimation uses len(cubes_before_trunc)
        # Better: keep ALL cubes for depth <= 16 (at most 65,536 cubes, ~4 MB file).
        pass
    return cubes


def main():
    p = argparse.ArgumentParser(description="Generate reduced SAT/MIP models for MxN Queen Domination")
    p.add_argument("--M", type=int, default=24, help="Number of rows (default: 24)")
    p.add_argument("--N", type=int, default=34, help="Number of cols (default: 34)")
    p.add_argument("--Q", type=int, default=16, help="Number of queens (default: 16)")
    p.add_argument(
        "--mode",
        choices=["lossless", "symmetric-180", "independent", "full-row-parity"],
        default="lossless",
        help="Search space mode (default: lossless)",
    )
    p.add_argument("--cube-depth", type=int, default=14, help="Cube split depth (2^depth cubes, default: 14 => 16,384 cubes)")
    p.add_argument("--seed", type=int, default=2026, help="Deterministic shuffle seed for unbiased cube sampling")
    p.add_argument("--out", type=str, default="runs/v1-general", help="Output directory")
    args = p.parse_args()

    out_dir = Path(args.out)
    meta = build_models(args.M, args.N, args.Q, args.mode, out_dir, 0, args.cube_depth, args.seed)
    print(f"Generated {args.M}x{args.N} Q={args.Q} ({args.mode}) in: {out_dir}")
    print(f"  SAT CNF : {meta['num_vars']} vars, {meta['num_clauses']} clauses -> {out_dir / 'model.cnf'}")
    print(f"  MIP LP  : {out_dir / 'model.lp'}")
    print(f"  Cubes   : {meta['num_cubes']} disjoint cubes (depth {meta['cube_depth']}, deterministically shuffled) -> {out_dir / 'cubes.txt'}")
    print(f"  Cuts    : perimeter_lb={meta['perimeter_lb']}, min_color_bound={meta['min_color_bound']}")


if __name__ == "__main__":
    main()
