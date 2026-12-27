"""Draw web/a/pipeline.svg, the diagram on the website.

python3 design/pipeline_diagram.py

Edit the lists below and run it again. Solid = built, dashed = planned.
Logos: Simple Icons (CC0 files); each mark belongs to its owner.
"""

import json
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).parent
OUT = HERE.parent / "web" / "a" / "pipeline.svg"
ICONS = json.loads((HERE / "pipeline_icons.json").read_text(encoding="utf-8"))

# brand colours, darkened where the original is unreadable on white
COLOUR = {
    "python": "#3776AB", "githubactions": "#2088FF", "git": "#F05032", "github": "#181717",
    "json": "#222222", "duckdb": "#8a6d00", "apacheparquet": "#2a7ab0", "apacheairflow": "#017CEE",
    "dbt": "#FF694B", "apachespark": "#E25A1C", "googlebigquery": "#4285F4",
    "googlecloudstorage": "#4285F4", "pytest": "#0A9EDC",
}

# (icon, title, second line, built?)
COLUMNS = [
    ("Sources", None, [
        ("cloud", "Open-Meteo API", "PM2.5 forecast", True),
        ("sensor", "OpenAQ API", "ground monitors", True),
        ("archive", "OpenAQ archive", "a year of history", False),
    ]),
    ("Ingestion", None, [
        ("python", "Python collectors", "retries, atomic writes", True),
        ("githubactions", "GitHub Actions", "daily schedule", True),
        ("apacheairflow", "Apache Airflow", "runs it locally", True),
    ]),
    ("Data lake", "#b0713a", [
        ("json", "Raw JSON", "never edited", True),
        ("git", "git data branch", "one file per fetch", True),
        ("googlecloudstorage", "Object storage", "date folders", False),
    ]),
    ("Processing", "#8d97a1", [
        ("check", "Contracts", "JSON Schema", True),
        ("duckdb", "DuckDB", "staging, pairs, scores", True),
        ("shield", "Quality gate", "8 rules, quarantine", True),
        ("apacheparquet", "Parquet", "clean tables", True),
        ("apachespark", "PySpark", "scale comparison", False),
    ]),
    ("Models", "#c99a2e", [
        ("dbt", "dbt", "tested SQL models", True),
        ("star", "Model tables", "facts, dimension, mart", True),
        ("googlebigquery", "BigQuery", "partitioned by date", False),
    ]),
    ("Serving", None, [
        ("json", "cities.json", "held to a contract", True),
        ("court", "Court website", "static, 3D", True),
        ("github", "GitHub Pages", "rebuilt daily", True),
    ]),
]
BANDS = [
    ("Orchestration", [("githubactions", "GitHub Actions collects daily, then rebuilds the site", True), ("apacheairflow", "Airflow runs the chain locally", True)]),
    ("Quality and testing", [("pytest", "pytest on every stage", True), ("check", "contracts in and out", True), ("shield", "rejected rows kept with reasons", True), ("dbt", "dbt tests", True)]),
    ("Security", [("key", "API key held in GitHub Secrets, never in the site", True)]),
]

# line drawings for things that have no logo, on the same 24 x 24 grid
SHAPES = {
    "cloud": "M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 9.5 4.3 4.3 0 0 0 7 18Z",
    "sensor": "M12 13a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm0 0v8M8 15a6 6 0 0 1 0-8m8 0a6 6 0 0 1 0 8M5 18a10 10 0 0 1 0-14m14 0a10 10 0 0 1 0 14",
    "archive": "M4 4h16v5H4Zm1 5v11h14V9M10 13h4",
    "check": "M6 3h9l4 4v14H6ZM9 14l2.5 2.5L16 11",
    "shield": "M12 3 20 6v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6ZM8.500 12l2.500 2.500 4.500-5",
    "star": "M9 9h6v6H9ZM2 2h5v5H2Zm15 0h5v5h-5ZM2 17h5v5H2Zm15 0h5v5h-5ZM7 7l2 2m8-2-2 2M7 17l2-2m8 2-2-2",
    "court": "M12 4v16M7 20h10M5 7l14 0M5 7l-3 7a3 3 0 0 0 6 0Zm14 0-3 7a3 3 0 0 0 6 0Z",
    "key": "M8 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm4-4h9m-3 0v4m3-4v3",
}

W, LEFT, COL, GAP, TOP, CARD, STEP = 1600, 28, 232, 30, 112, 74, 88
INK, SOFT, EDGE = "#14241d", "#56655d", "#2f6b54"
FONT = "font-family='Segoe UI,Helvetica,Arial,sans-serif'"


def icon(name: str, x: float, y: float, size: float, planned: bool) -> str:
    scale = size / 24
    if name in ICONS:
        paint = f"fill='{COLOUR[name]}'"
        path = ICONS[name]
    else:
        paint = f"fill='none' stroke='{EDGE}' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'"
        path = SHAPES[name]
    fade = " opacity='.7'" if planned else ""
    return f"<g transform='translate({x} {y}) scale({scale})' {paint}{fade}><path d='{path}'/></g>"


def text(x: float, y: float, words: str, size: int, colour: str = INK, extra: str = "") -> str:
    return f"<text x='{x}' y='{y}' {FONT} font-size='{size}' fill='{colour}' {extra}>{escape(words)}</text>"


def box(x, y, w, h, planned: bool, fill: str = "#ffffff") -> str:
    look = "stroke='#9aa79f' stroke-dasharray='6 5'" if planned else f"stroke='{EDGE}'"
    paint = "#f7f3e8" if planned else fill
    return f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='8' fill='{paint}' stroke-width='1.5' {look}/>"


def draw() -> str:
    tallest = max(len(cards) for _, _, cards in COLUMNS)
    bands_top = TOP + tallest * STEP + 30
    height = bands_top + len(BANDS) * 62 + 62
    out = [
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {height}' width='{W}' height='{height}'>",
        "<title>Air Quality Court data pipeline: sources, ingestion, data lake, processing, models, serving</title>",
        f"<defs><marker id='a' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='7' markerHeight='7' orient='auto'><path d='M0 0 10 5 0 10Z' fill='{INK}'/></marker></defs>",
        f"<rect width='{W}' height='{height}' fill='#fdfbf5'/>",
        text(LEFT, 40, "The Air Quality Court: data pipeline", 26, INK, "font-weight='700'"),
        text(W - LEFT, 40, "solid = built  ·  dashed = planned", 15, SOFT, "text-anchor='end'"),
    ]
    for i, (title, medal, cards) in enumerate(COLUMNS):
        x = LEFT + i * (COL + GAP)
        out.append(text(x + COL / 2, 88, title, 20, INK, "font-weight='700' text-anchor='middle'"))
        if medal:
            out.append(f"<rect x='{x + 30}' y='96' width='{COL - 60}' height='5' rx='2.5' fill='{medal}'/>")
        for j, (name, label, note, built) in enumerate(cards):
            y = TOP + j * STEP
            out.append(box(x, y, COL, CARD, not built))
            out.append(icon(name, x + 14, y + 19, 36, not built))
            colour = INK if built else SOFT
            out.append(text(x + 62, y + 32, label, 16, colour, "font-weight='700'"))
            out.append(text(x + 62, y + 54, note, 13, SOFT))
        if i:
            # the site does not read the dbt tables yet, so the arrow from them is dashed
            later = " stroke-dasharray='5 4' opacity='.45'" if COLUMNS[i - 1][0] == "Models" else ""
            out.append(f"<path d='M{x - GAP + 4} {TOP + CARD / 2}H{x - 4}' stroke='{INK}' stroke-width='2' marker-end='url(#a)'{later}/>")
    # what happens today: the scored tables are published straight to the website
    start = LEFT + 3 * (COL + GAP) + COL
    turn = LEFT + 5 * (COL + GAP) - GAP / 2
    low = TOP + 3 * STEP + CARD / 2
    out.append(f"<path d='M{start} {low}H{turn}V{TOP + CARD / 2 + 18}H{turn + GAP / 2 - 4}' fill='none' stroke='{INK}' stroke-width='2' marker-end='url(#a)'/>")
    out.append(text((start + turn) / 2, low - 10, "publish today: scores to cities.json", 14, INK, "text-anchor='middle'"))
    for k, (title, items) in enumerate(BANDS):
        y = bands_top + k * 62
        out.append(box(LEFT, y, W - 2 * LEFT, 50, False, "#eef3ee"))
        out.append(text(LEFT + 18, y + 31, title, 16, INK, "font-weight='700'"))
        x = LEFT + 220
        for name, label, built in items:
            out.append(icon(name, x, y + 13, 24, not built))
            words = label if built else f"{label} (planned)"
            out.append(text(x + 34, y + 31, words, 15, INK if built else SOFT))
            x += 90 + len(words) * 7.6
    out.append(text(LEFT, height - 18, "Logos are trademarks of their owners.", 12, SOFT))
    out.append("</svg>")
    return "\n".join(out)


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(draw() + "\n", encoding="utf-8")
    print(f"written: {OUT}")
