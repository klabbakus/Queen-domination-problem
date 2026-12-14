"""Draw the row removal and the two replacements from the saved coordinates."""

import json
from pathlib import Path

from check_evidence import EVIDENCE, gaps, squares

OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "figures" / "row-25.svg"
INK, RED, TEAL = "#162e49", "#ba3a19", "#006e61"
CELL = 16


def point(row, col):
    return (col - 1) * CELL + 8, (row - 1) * CELL + 8


def panel(x, fixed, missing, changed, removed):
    color = RED if removed else TEAL
    title = "Remove row 25" if removed else "Add two queens"
    subtitle = "15 queens remain  ·  26 gaps" if removed else "17 queens cover all 816 squares"
    height = 24 * CELL
    yield f'<g transform="translate({x} 116)">'
    yield f'<text y="-71" font-size="29" font-weight="bold">{title}</text>'
    yield f'<text y="-40" font-size="21" fill="{color}">{subtitle}</text>'
    yield f'<rect width="544" height="{height}" fill="url(#grid)" stroke="#abc0cc"/>'
    for i in [1, 5, 10, 15, 20, 25, 30, 34]:
        yield f'<text x="{point(1, i)[0]}" y="-10" text-anchor="middle">{i}</text>'
    for i in [1, 5, 10, 15, 18, 20, 23, 24]:
        yield f'<text x="-9" y="{point(i, 1)[1] + 5}" text-anchor="end">{i}</text>'

    if removed:
        yield '<rect y="384" width="544" height="16" fill="#ffe5d7"/>'
        yield f'<text x="-9" y="399" fill="{RED}" text-anchor="end">25</text>'
        yield f'<path d="M0 384 H544" stroke="{RED}" stroke-dasharray="6 4"/>'
        paths = "M8 248 L152 392 V8 M152 392 L536 8"
    else:
        # The two horizontal segments reach the short diagonal's two gaps.
        paths = "M152 8 V376 M40 280 H152 M120 360 H184 L536 8"
    yield f'<path d="{paths}" fill="none" stroke="{color}" stroke-width="3" opacity=".55"/>'
    for q in sorted(fixed):
        a, b = point(*q)
        yield f'<use xlink:href="#queen" x="{a}" y="{b}"/>'
    for q in sorted(missing - changed):
        a, b = point(*q)
        if removed:
            yield f'<use xlink:href="#gap" x="{a}" y="{b}"/>'
        else:
            yield f'<circle cx="{a}" cy="{b}" r="4" fill="white" stroke="{TEAL}" stroke-width="2.5"/>'
    for q in sorted(changed):
        a, b = point(*q)
        yield f'<use xlink:href="#change" x="{a}" y="{b}" fill="{color}"/>'
    yield '</g>'


def draw():
    large, small = json.loads((EVIDENCE / "covers.json").read_text())
    original, repaired = (set(map(tuple, data["queens"])) for data in (large, small))
    fixed = original & repaired
    missing = gaps(squares(24, 34), fixed)
    yield f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
 width="1200" height="595" viewBox="0 0 1200 595" role="img" aria-labelledby="title desc">
<title id="title">How row 25 changes the cover</title>
<desc id="desc">The queen at row 25, column 10 covers 26 gaps along three lines.
With row 25 gone, queens at (18, 10) and (23, 12) cover those gaps.</desc>
<defs>
 <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
  <rect width="32" height="32" fill="#f3f7fa"/>
  <path d="M0 0h16v16H0zM16 16h16v16H16z" fill="#dbe6ef"/>
 </pattern>
 <path id="queen" d="M-7 -5L-3 -2 0 -7 3 -2 7 -5 5 3H-5ZM-5 4H5V6H-5Z"/>
 <path id="gap" d="M-4 -4L4 4M-4 4L4 -4" stroke="{RED}" stroke-width="3.5" stroke-linecap="round"/>
 <g id="change"><circle r="10" stroke="white" stroke-width="1.5"/><use xlink:href="#queen" fill="white"/></g>
</defs>
<rect width="1200" height="595" fill="white"/>
<g font-family="DejaVu Sans, sans-serif" font-size="14" fill="{INK}">"""
    yield from panel(46, fixed, missing, original - fixed, True)
    yield from panel(634, fixed, missing, repaired - fixed, False)
    yield f"""<g transform="translate(0 557)" font-size="18">
<use xlink:href="#queen" x="55"/><text x="73" y="6">Fixed queen</text>
<use xlink:href="#change" x="225" fill="{RED}"/><text x="245" y="6">Removed queen</text>
<use xlink:href="#gap" x="430"/><text x="446" y="6">Gap</text>
<use xlink:href="#change" x="644" fill="{TEAL}"/><text x="664" y="6">New queen</text>
<circle cx="813" r="5" fill="white" stroke="{TEAL}" stroke-width="3"/><text x="830" y="6">Gap that a new queen covers</text>
</g></g></svg>"""


if __name__ == "__main__":
    OUTPUT.write_text("\n".join(draw()) + "\n", encoding="utf-8")
