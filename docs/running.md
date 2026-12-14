# Run a local check

[Main guide](../README.md) · [Search notes](search.md) · [Agent guide](../AGENTS.md)

Use a shell in the repository root. The examples use Bash and Python 3.
We tested the small SAT examples on Linux with Python 3.14 and Kissat 4.0.4.

## Read the saved results

These commands need only the Python standard library. They do not start a search.

```bash
python3 tools/check_evidence.py
python3 solver/run_resumable.py status --work evidence/runs/v1-general
python3 solver/run_resumable.py status --work evidence/runs/v1-half-turn
```

The first command checks the two covers and the three v1 case lists.
The other commands show the latest result for each case ID.
The time estimates assume that other cases take similar times. A timeout can make the estimate too low.

## Try a small board

Use the SAT solver Kissat for this test.
A SAT solver checks whether a set of true or false conditions has a solution.
Put the `kissat` executable on your `PATH`. Check that the shell can find it.

```bash
command -v kissat
kissat --version
```

1. Make a new directory for the test.

   ```bash
   mkdir -p runs
   trial=$(mktemp -d runs/test.XXXXXX)
   ```

2. Make two models. Use five queens as the upper limit.

   ```bash
   python3 solver/generate_model.py --M 8 --N 11 --Q 5 --cube-depth 2 --out "$trial/8"
   python3 solver/generate_model.py --M 9 --N 11 --Q 5 --cube-depth 2 --out "$trial/9"
   ```

3. Run each model with a limit of 10 seconds.

   ```bash
   python3 solver/run_resumable.py direct-sat --solver kissat --time-limit 10 --work "$trial/8"
   python3 solver/run_resumable.py direct-sat --solver kissat --time-limit 10 --work "$trial/9"
   ```

4. Compare the results with this table.

   | Board | Expected result | Meaning |
   | --- | --- | --- |
   | 8 × 11 | `UNSAT` | Five queens cannot cover the board. |
   | 9 × 11 | `SAT`, `Verified=True`, `uncov=0` | Five queens cover the board. The runner saves `FOUND_SOLUTION.json`. |

A timeout leaves the question open. A direct run has no checkpoint.

## Try a restart

Use the 8 × 11 model from the test. The generator made four cases, also called **cubes**.
Each case fixes two yes-or-no choices about rows.

```bash
python3 solver/run_resumable.py sample-cubes --work "$trial/8" --solver kissat --workers 1 --max-cubes 2 --cube-timeout 10
python3 solver/run_resumable.py sample-cubes --work "$trial/8" --solver kissat --workers 1 --max-cubes 4 --cube-timeout 10
```

The first command tries the first two cases. The second command extends the target to four cases.
It skips the IDs that already have a record. All four should give `UNSAT`.

## Continue the 24 × 34 search

**Keep the saved runs unchanged.** Use a copy for new results.
Do not generate a model in a directory that contains a checkpoint.
An ID has meaning only with the same model and the same case list.

1. Copy the general search to a new directory.

   ```bash
   mkdir -p runs
   work=$(mktemp -d runs/general.XXXXXX)
   cp -R evidence/runs/v1-general/. "$work/"
   echo "$work"
   ```

2. Save the directory name for the next session.
3. Check that the runner finds 100 attempted cases.

   ```bash
   python3 solver/run_resumable.py status --work "$work"
   ```

4. To try the next two cases, run this command. Allow about one minute for one worker.

   ```bash
   python3 solver/run_resumable.py sample-cubes --work "$work" --solver kissat \
     --workers 1 --max-cubes 102 --cube-timeout 30 --time-limit 60
   ```

5. To stop early, press **Ctrl+C** once. Wait for the process to exit.
6. To resume, set `work` to the saved directory name. Run the same command again.

The runner adds each result to `progress.jsonl`. A case in progress can start again from the beginning.
Git ignores `runs/`. Back up the entire working directory before you move it or remove it.

| Option | Effect |
| --- | --- |
| `--max-cubes K` | Select the first K cases in the file, including previous attempts. Zero selects all cases. |
| `--retry-timeouts` | Include cases whose last result was `TIMEOUT`. Increase `--cube-timeout` for a useful retry. |
| `--cube-timeout S` | Give each case S seconds. |
| `--time-limit S` | Stop the session after about S seconds. Zero gives no session limit for `sample-cubes`. |
| `--workers K` | Run up to K solvers at a time. |

If the runner finds a solution, inspect `FOUND_SOLUTION.json`.
Check the board size, queen count, positions, and number of uncovered squares.
A file with `verified: false` needs investigation.

## Make new models

Use new paths for each run. These commands create input files only.

```bash
python3 solver/generate_model.py --M 24 --N 34 --Q 16 --mode lossless \
  --cube-depth 14 --seed 2026 --out runs/v1-general
python3 solver/generate_model_v2.py --M 24 --N 34 --Q 16 --sym-mode lex-rc --out runs/v2-lex
```

- **v1** makes `model.cnf` for SAT, `model.lp` for mixed integer programming (MIP), `meta.json`, and `cubes.txt`.
- **v2** makes only `model.cnf` and `meta.json`. It uses a different metadata format.
  Use a solver directly on the CNF. The v1 runner expects other fields and files.

The runner also accepts `--solver cadical` for SAT.
The optional Python backends are `python-sat` for SAT and `highspy` for HiGHS.
For a direct MIP test, install `highspy` in your Python environment.
This optional example uses the small test directory above. We have not tested the MIP example.

```bash
python3 solver/run_resumable.py direct-mip --solver highspy --workers 1 --time-limit 10 --work "$trial/8"
```

See the [model table](search.md#saved-models) before you change the mode.
