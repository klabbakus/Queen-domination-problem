# Queen domination on 24 × 34 and 25 × 34 boards

**Can one more row reduce the number of queens we need?**

We can cover a 25 × 34 board with 16 queens. Can we cover a 24 × 34 board with 16 queens too?

**The question is open.** We have a cover with 17 queens on the smaller board.
If 16 queens cannot cover it, the extra row lets us use fewer queens.

[Why row 25 matters](#why-row-25-matters) · [Search progress](#search-progress) · [Check the results](#check-the-results) · [Run the solver](docs/running.md) · [Agent guide](AGENTS.md)

## The rule

A queen covers its own square, its row, its column, and both diagonals.
A **cover** is a set of queens that covers every square.
Queens can attack each other.

The **domination number** is the smallest number of queens in a cover.
We write it as **γ(rows, columns)**.

**Monotonicity** would mean that the minimum stays the same or increases when we add a row.
We already know one exception.
Bozóki, Gál, Marosi, and Weakley [found a drop from 6 to 5 queens](https://arxiv.org/pdf/1606.02060#page=4).

| Board change | Before the extra row | After the extra row | What we know |
| --- | --- | --- | --- |
| 8 × 11 → 9 × 11 | 6 | 5 | Both numbers are exact. |
| 24 × 34 → 25 × 34 | At most 17 | At most 16 | We have yet to prove either minimum. |

## Why row 25 matters

An extra row gives us more squares to cover. It also gives us new places to put a queen.

In our [25 × 34 cover](evidence/covers.json), one queen is at **(25, 10)**.
The first number is the row, from the top. The second is the column, from the left.
Both start at 1.

Remove row 25 and its queen. Keep the other 15 queens in place.
This leaves **26 gaps**. A gap is a square with no cover. The gaps lie on three lines that meet just outside the smaller board.

![Left board. The 26 gaps lie on column 10 and two diagonals through the removed queen. Right board. Two new queens cover all the gaps.](docs/figures/row-25.svg)

**Can one queen cover all 26 gaps?**
We tried all 801 free squares. The best positions, (11, 10) and (18, 17), each leave 11 gaps.
This test keeps 15 queens fixed. A different set of 16 queens could still work.

**How can we cover the board with 17 queens?** Keep the same 15 queens.

1. Put a queen at **(18, 10)**. It covers column 10 and the gap at (18, 3).
2. Put a queen at **(23, 12)**. It covers the long diagonal and the gap at (23, 8).

The two short horizontal lines in the diagram show how the queens reach the two gaps on the short diagonal.

## Search progress

The [earlier search notes](docs/search.md#earlier-searches) give two more reasons to study this pair.

- A search of 159 boards found only one possible drop in that group. It was this pair.
- The search on 24 × 34 tried about 590 million steps with 16 queens.
  It reached positions with one gap 550,629 times. It found no full cover.

A search can miss a cover. To rule out all covers, we split the problem into cases.
For each of eight outer rows and six outer columns, a case specifies whether it contains a queen.
The solver calls a case **UNSAT** if it rules out every cover in that case.

| Search on 24 × 34 with at most 16 queens | Total cases | Ruled out | Timeouts | Untried |
| --- | ---: | ---: | ---: | ---: |
| [All placements](evidence/runs/v1-general/progress.jsonl) | 16,384 | 78 | 22 | 16,284 |
| [Only placements that stay the same after a 180° turn](evidence/runs/v1-half-turn/progress.jsonl) | 1,024 | 1,024 | 0 | 0 |

**16,306 general cases remain open.** That includes the 22 cases that reached the time limit.
The two searches use different cases. We cannot add their counts.
The second search rules out covers with half-turn symmetry only.

### What would settle the question?

| Result on 24 × 34 | Conclusion |
| --- | --- |
| We rule out every cover with at most 16 queens. | Then **γ(24, 34) = 17 > γ(25, 34)**. The extra row reduces the minimum. |
| We find a cover with at most 16 queens. | The smaller board needs at most 16. The larger board might need even fewer. |

We can prove a drop without finding the exact minimum for 25 × 34.
The cover with 16 queens already gives the upper bound we need.

## Check the results

Run this command from the repository root with Python 3. No solver is necessary.

```bash
python3 tools/check_evidence.py
```

The check tests all **850** squares on the larger board and all **816** squares on the smaller board.
It repeats the 801 trials and checks the case lists and result counts.
It does not repeat the solver runs or verify a mathematical proof of each UNSAT result.

## Continue the work

- [Local guide](docs/running.md) — Run a small test, read the logs, or resume a copy of the search.
- [Search notes](docs/search.md) — See the evidence, the model versions, and the proposed next search.
- [Agent guide](AGENTS.md) — Start here to change the code or continue the investigation.
- [Solver programs](solver/) and [saved runs](evidence/runs/) — Keep new work in a separate `runs/` directory.

The current tools run on one computer. A separate brute-force program for local and cloud use is a future option.
