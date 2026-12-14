# Agent guide

## Start here

Read the [main guide](README.md) for the question and the [search notes](docs/search.md) for the evidence.
The [local guide](docs/running.md) has commands for a small SAT test and a restart.

The open problem is **24 × 34 with at most 16 queens**, with no restrictions on attacks between queens.
A verified cover settles feasibility. A complete UNSAT result would prove a drop when row 25 is added.

1. Run `git status --short --branch` from the repository root.
2. Run `python3 tools/check_evidence.py`. This needs no solver.
3. Read the general checkpoint with `python3 solver/run_resumable.py status --work evidence/runs/v1-general`.
4. Check for newer work in `runs/` and in the current Git branch.

The saved general search has **78 UNSAT, 22 TIMEOUT, and 16,284 untried** cases.
The half-turn result covers one restricted model. The two v2 models have no saved case lists.
The old local search counts and benchmark times come from the earlier handoff.

Before a long computation, give the user a time estimate and get explicit approval.
Include the cost estimate for cloud work. Keep long jobs interruptible and resumable.
The benchmark uses 12 workers and can take about 30 minutes or more.

## Files and contracts

| Path | Purpose |
| --- | --- |
| [solver/generate_model.py](solver/generate_model.py) | v1 SAT and MIP models, sequential counters, and fixed-depth cubes |
| [solver/generate_model_v2.py](solver/generate_model_v2.py) | v2 SAT model, tree counters, color bounds, and a choice of reflection rules |
| [solver/run_resumable.py](solver/run_resumable.py) | v1 runner, solver interfaces, decoding, checkpoint I/O, and status |
| [solver/benchmark_v2.py](solver/benchmark_v2.py) | Historical benchmark. Reads the saved runs. Needs `kissat` and `cadical` on `PATH`. |
| [evidence/covers.json](evidence/covers.json) | Positions in one-based `[row, column]` order |
| [evidence/runs/](evidence/runs/) | Original model inputs, cases, metadata, and logs |
| [tools/check_evidence.py](tools/check_evidence.py) | Independent checks of coordinates, case partitions, and recorded counts |
| [tools/draw_boards.py](tools/draw_boards.py) | Rebuilds the [board diagram](docs/figures/row-25.svg) from the two covers |

Keep `evidence/runs/` as a reference. Use a new directory under `runs/` for each experiment.
Only resume against the same formula, metadata, and ordered case list.
The runner checks IDs only. It cannot detect a change of formula or case order.
Do not transfer v1 results to v2 by ID.

- The original v1 runs used seed 2026. Depths were 14 for general, 10 for half-turn, and 12 for independent.
- In `cubes.txt`, the first integer is the zero-based case ID. The remaining integers are signed DIMACS literals. There is no final zero.
- In `progress.jsonl`, the last record for each `cid` gives its status. A timeout is unresolved.
- The runner expects v1 metadata such as `mode` and, for cubes, `num_cubes`. The current v2 generator supplies `sym_mode` instead.
- For a SAT result, check the queen count, unique positions, board limits, and coverage independently.
  The runner's `verify_queens` checks coverage only. Check any mode restrictions separately.
- For an UNSAT claim, check the encoding and the entire partition. Account for every ID.
  Keep timeouts, missing cases, and solver errors open. Preserve proof files if available.

## Model rules

Use zero-based indices inside the generators. Keep square variables at `r*N + c + 1`.
The decoder expects IDs 1 through 816 for this board. Read the line IDs from `meta.json`.

```text
Square (r, c) has cover if any of these variables is true

R[r]     C[c]     D[r - c + 33]     A[r + c]
row      column   diagonal          diagonal
```

A line variable is true exactly when a queen occupies that line.
The model uses 24 rows, 34 columns, and 57 diagonals in each direction.

- **Perimeter bound.** At least 56 lines must be occupied.
  Let E and F count empty rows and columns. Both counts are at least two.
  The outermost empty rows and columns form a rectangle.
  Its boundary contains `2E + 2F - 4` intersections of empty rows and columns.
  Each occupied diagonal covers at most two of them.
  Add the required `E + F - 2` diagonals to the `24 - E` rows and `34 - F` columns.
- **Color bounds.** A queen can cover at most two squares by diagonal in any empty row.
  Both squares have the queen's color. The same rule applies in an empty column.
  See `compute_exact_color_bound` for the occupancy counts.
  For this board each color needs 4 to 12 queens.
  With an empty odd row and an empty even row, the range is 5 to 11.
  If either column parity has at most 6, 4, or 2 occupied columns, the upper limits are 10, 9, or 8 respectively.
- **Reflections.** Choose either `half-count` or `lex-rc`. Never combine them.
  They can select different orientations of the same cover. A combination could remove all its orientations.
  Do not require a queen on the first or last row of 24 × 34.

## Next search

The proposed next task is to build and test a v2 `lex-rc` partition.
These steps describe future work. There is no production v2 runner yet.

1. Generate a fresh v2 `lex-rc` model with the [local commands](docs/running.md#make-new-models).
2. Compare opposite edges from the outside inward. Use 1 for occupied and 0 for empty.
   Keep the top sequence if it is lexicographically greater than or equal to the bottom sequence.
   Apply the same rule to the left and right sequences.
   In each comparison, the first unequal bit decides. Equal sequences pass.
3. Start with the following outer comparisons. Indices below are zero-based and inclusive.

   ```text
   R[0,1,2,3] >= R[23,22,21,20]    136 of 256 patterns
   C[0,1,2]   >= C[33,32,31]        36 of  64 patterns
                                   136 × 36 = 4,896 outer cases
   ```

4. Count the occupied rows among the eight outer rows. Split each case according to this table.

   | Occupied outer rows | More row indices to compare | Total depth | Expected final cases |
   | --- | --- | ---: | ---: |
   | 0 to 4 | None | 14 | 3,132 |
   | 5 | `[4,5]` against `[19,18]` | 18 | 16,128 |
   | 6 to 8 | `[4,5,6]` against `[19,18,17]` | 20 | 43,344 |

   Apply the inner comparison **only if the outer row sequences are equal**.
   If the top already wins, keep every inner pattern.
   Never discard an outer tie. The full CNF handles the untested inner rows and columns.

5. Check the expected total of **62,604 cases** before any additional pruning.
   Counts alone cannot prove completeness.
   Enumerate assignments to the 14 row bits and 6 column bits with an independent test.
   Each assignment that passes the prefix comparisons must match exactly one case.
   Shorter cases can also contain assignments that the full CNF rejects.
6. Adapt the split for smaller boards. Avoid duplicate indices when opposite edges meet.
   Test 8 × 11 with five queens for UNSAT and 9 × 11 with five for SAT.
   Test the known 25 × 34 cover after the necessary reflections.
7. Add v2 metadata support and explicit solver error handling. Test stop, resume, and timeout retries.
   Measure `kissat --unsat` against the default. The current runner does not set this flag.
8. Sample each depth and occupied-row count before estimating a full run.
   Multiply each group's mean time by its remaining case count.
   Report unresolved cases separately. A short sample cannot give an exact forecast.

## Future local and cloud work

A separate brute-force program could use the same positions and independent cover check.
Keep its search logic separate from job scheduling.
Use stable task IDs and record the board, rules, program version, and input hashes.
Give each worker its own result file. Test a merge that detects duplicate, conflicting, and missing IDs.
Compare one local run with the same work split across workers before using cloud resources.

No cloud deployment, distributed merge, or proof logging is included.
When changing the search status, update the main guide, the evidence, and the checks together.
Use short sentences and define new domain terms in the human guide.
