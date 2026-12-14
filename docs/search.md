# How the search works

[Main guide](../README.md) · [Local guide](running.md) · [Agent guide](../AGENTS.md)

## Earlier searches

Bozóki, Gál, Marosi, and Weakley studied boards with 4 to 18 rows and columns.
They found one drop in the ordinary domination number in that range.
On 8 × 11, five queens can cover all but one square. On 9 × 11, five can cover all squares.
See [Question 1 and Figure 1 of their paper](https://arxiv.org/pdf/1606.02060#page=4).

Our earlier project notes report a similar pattern at 24 × 34.
The first search tried 159 boards. It used a heuristic, a method that tries promising placements first.

| Columns | Rows for each column count | Boards |
| --- | --- | ---: |
| 19 through 22 | 11 through the column count | 42 |
| 23 through 35 | 21 through the column count | 117 |

The only remaining candidate in that search was 24 × 34 → 25 × 34.
The notes report about 590 million local search steps on the smaller board with 16 queens.
There were 550,629 visits to a placement with one gap. Visits can include repeats.

The original handoff records those counts. The raw search logs are unavailable.
To read the original account in the local Git history, run `git show 60b2a45:HANDOFF.md`.
Use the current guide for paths and commands.

The handoff gives the 16 positions on 25 × 34. It also reports a 17-queen cover on 24 × 34 without coordinates.
The [saved 17-queen example](../evidence/covers.json) comes from the two replacements in the [main guide](../README.md#why-row-25-matters).

## What the row test measures

In the larger cover, remove the queen at (25, 10). Ignore row 25.
For a gap at row `r` and column `c`, one of these equations holds.

| Line through (25, 10) | Equation | Gaps on the smaller board |
| --- | --- | ---: |
| Column | `c = 10` | 12 |
| Long diagonal | `r + c = 35` | 12 |
| Short diagonal | `r - c = 15` | 2 |

The three lines meet only at (25, 10).
A queen outside column 10 can cover at most three of its gaps, one by row and two by diagonal.
A queen outside the long diagonal can also cover at most three gaps on that diagonal.
It would need to stand on both lines to cover all 26 gaps. Their intersection is outside the smaller board.

This argument applies to the 15 fixed queens.
[The checker](../tools/check_evidence.py) also tries every free square and counts the gaps that remain.

## From board to solver

For each square the SAT model asks a yes-or-no question. Does the square contain a queen?
It also records which lines contain a queen. We call such a line **occupied**.

```text
             column
    diagonal   |   diagonal
             \ | /
   row  ------ + ------  row
             / | \
            /  |  \
```

A square at the center of this diagram has cover if at least one of the four lines is occupied.
The model requires cover at every square. It allows **at most** 16 queens.

A **cube** fixes some of the answers before the solver starts.
For example, the first two choices in v1 give four cases.

```text
Does row 1 contain a queen?
├── No
│   ├── Row 24 empty
│   └── Row 24 occupied
└── Yes
    ├── Row 24 empty
    └── Row 24 occupied
```

The general v1 search uses eight rows and six columns. That gives 2¹⁴ = 16,384 cases.
Each placement gives exactly one pattern of answers.
A case can include many placements. The hardest cases can take much longer than the others.

## Saved models

Each directory contains a SAT formula in `model.cnf` and settings in `meta.json`.
The v1 directories also contain the MIP model and the case list.
All five models use 24 × 34 and a limit of 16 queens.

| Directory | Mode | Variables | Clauses | Scope and state |
| --- | --- | ---: | ---: | --- |
| [v1-general](../evidence/runs/v1-general/) | `lossless` | 34,233 | 85,217 | General search. 78 cases ruled out. |
| [v1-half-turn](../evidence/runs/v1-half-turn/) | `symmetric-180` | 30,977 | 79,122 | The solver ruled out all 1,024 cases with half-turn symmetry. |
| [v1-independent](../evidence/runs/v1-independent/) | `independent` | 37,213 | 94,353 | Queens cannot attack each other. 4,096 cases. No results on file. |
| [v2-half-count](../evidence/runs/v2-half-count/) | `half-count` | 9,840 | 37,041 | General model for timing tests. No case list. |
| [v2-lex-rc](../evidence/runs/v2-lex-rc/) | `lex-rc` | 6,619 | 26,620 | General model for the proposed next search. No case list. |

A **half-turn** requires the same pattern after a 180° rotation.
**Half-count** chooses one orientation of a placement by counting queens in each half.
These are different conditions. Half-count can keep placements without half-turn symmetry.

The v1 generator also offers `full-row-parity`. This mode requires a queen in each odd row.
A negative result in a restricted mode applies only to that mode.

## How to read the records

One line of `cubes.txt` contains an ID and a list of signed variable numbers.
A positive number means occupied. A negative number means empty.
The line `0 -817 -840 …` starts case 0 with rows 1 and 24 empty.

The runner adds one line to `progress.jsonl` after each attempt.
For example, [general case 4](../evidence/runs/v1-general/progress.jsonl) has three records.

| Attempt | Seconds | Result |
| ---: | ---: | --- |
| 1 | 120.04 | TIMEOUT |
| 2 | 1,800.04 | TIMEOUT |
| 3 | 5,653.76 | UNSAT |

Count the last record for each ID. The 200 records describe 100 distinct cases.
The latest results give 78 UNSAT, 22 TIMEOUT, and 0 SAT.
The runner also uses TIMEOUT for some unexpected solver exits. Check the solver before a large run.

The [half-turn log](../evidence/runs/v1-half-turn/progress.jsonl) has one UNSAT result for each ID.
The recorded times add up to about 0.70 hours across workers.
We have solver reports for these runs. We have no proof certificates to check independently.

## Why test v2 next?

Version 2 uses a tree of counters to limit the number of queens.
The `lex-rc` model also compares the occupied rows and columns from opposite edges.
This comparison removes many mirror copies early.

The original notes report the following results from [the benchmark](../solver/benchmark_v2.py).

- On 11 cases, `kissat --unsat` used about 34% of the baseline time.
- Eight of the first 24 cases passed the outer comparisons in `lex-rc`.
- In a separate test, the benchmark split general case 4 into 16 cases. It ruled out all 16.
  The times totaled 1,266 seconds across workers. The elapsed time was about 258 seconds.

The raw benchmark output is unavailable. The split test used the best of the v1 and v2 half-count trials.
It did not test the proposed split with `lex-rc`.
The old estimate of 3,000 to 7,000 core-hours depends on that combination.
Measure it before planning a long run or a cloud budget.

[The agent guide](../AGENTS.md#next-search) gives the proposed split and its tests.
