"""Check the saved boards and v1 case counts without running a solver."""

import json
from collections import Counter
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def attacks(queen, square):
    r, c = queen
    i, j = square
    return r == i or c == j or abs(r - i) == abs(c - j)


def squares(rows, cols):
    return {(r, c) for r in range(1, rows + 1) for c in range(1, cols + 1)}


def gaps(board, queens):
    return {s for s in board if not any(attacks(q, s) for q in queens)}


def check_cover(data, rows, cols, count):
    label = f"{rows} × {cols}"
    board = squares(rows, cols)
    queens = {tuple(q) for q in data["queens"]}
    require((data["M"], data["N"], data["Q"]) == (rows, cols, count), label)
    require(len(queens) == len(data["queens"]) == count, f"{label} queen count")
    require(all(type(i) is int for q in queens for i in q) and queens <= board,
            f"{label} invalid square")
    missing = gaps(board, queens)
    require(not missing, f"{label} uncovered squares {sorted(missing)}")
    print(f"{label}   {count} queens cover all {len(board)} squares")
    return queens


def check_boards():
    large, small = json.loads((EVIDENCE / "covers.json").read_text())
    original = check_cover(large, 25, 34, 16)
    repaired = check_cover(small, 24, 34, 17)
    fixed = original & repaired
    require(original - fixed == {(25, 10)}, "Wrong queen in row 25")
    require(repaired - fixed == {(18, 10), (23, 12)}, "Wrong replacement queens")

    board = squares(24, 34)
    missing = gaps(board, fixed)
    require(len(missing) == 26, "Expected 26 gaps after removal")
    lines = (sum(c == 10 for r, c in missing),
             sum(r + c == 35 for r, c in missing),
             sum(r - c == 15 for r, c in missing))
    require(lines == (12, 12, 2), "Unexpected distribution of gaps")
    options = {q: len(gaps(missing, [q])) for q in board - fixed}
    best = min(options.values())
    positions = sorted(q for q, n in options.items() if n == best)
    require(best == 11 and positions == [(11, 10), (18, 17)], "Relocation mismatch")
    print(f"With 15 queens fixed, {len(missing)} squares need cover.")
    print(f"Tested {len(options)} positions. Best positions {positions} leave {best} gaps.")


def check_run(name, mode, depth, expected):
    folder = EVIDENCE / "runs" / name
    meta = json.loads((folder / "meta.json").read_text())
    require((meta["M"], meta["N"], meta["Q"], meta["mode"]) == (24, 34, 16, mode), name)
    require(meta["cube_depth"] == depth and meta["num_cubes"] == 2**depth, name)

    # Each sign pattern must occur once on the same ordered list of line IDs.
    variables = None
    patterns = set()
    with (folder / "cubes.txt").open() as cubes:
        for index, line in enumerate(cubes):
            cid, *cube = map(int, line.split())
            ids = list(map(abs, cube))
            if variables is None:
                variables = ids
                require(len(set(ids)) == depth and set(ids) <= set(meta["R_vars"] + meta["C_vars"]), name)
            require(index == cid and len(ids) == depth and ids == variables, f"{name} cube {cid}")
            pattern = tuple(cube)
            require(pattern not in patterns, f"{name} duplicate cube {cid}")
            patterns.add(pattern)
    require(len(patterns) == 2**depth, f"{name} incomplete partition")

    latest = {}
    progress = folder / "progress.jsonl"
    if progress.exists():
        for line in progress.read_text().splitlines():
            record = json.loads(line)
            cid = record["cid"]
            require(type(cid) is int and 0 <= cid < len(patterns), f"{name} bad ID {cid}")
            latest[cid] = record["status"]
    counts = Counter(latest.values())
    require(counts == expected, f"{name} unexpected results {counts}")
    print(f"{name}   {counts['UNSAT']} UNSAT, {counts['TIMEOUT']} TIMEOUT, "
          f"{counts['SAT']} SAT, {len(patterns) - len(latest)} untried")


if __name__ == "__main__":
    check_boards()
    check_run("v1-general", "lossless", 14, {"UNSAT": 78, "TIMEOUT": 22})
    check_run("v1-half-turn", "symmetric-180", 10, {"UNSAT": 1024})
    check_run("v1-independent", "independent", 12, {})
