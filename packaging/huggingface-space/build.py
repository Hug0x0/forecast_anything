"""Build the static Hugging Face Space: a gallery of real demo receipts.

Hugging Face hosts Gradio Spaces only on a paid plan, so the free Space is a
static page. This script runs ``forecast-anything demo`` on a fixed list of
public series, keeps each HTML receipt, and writes a one-page gallery in the
style of DESIGN.md. Every number on the page is read from the command's own
output; nothing is computed here.

Run from the repository root with the model prepared:

    uv run --locked --extra timestral python packaging/huggingface-space/build.py

The result goes to ``.local/hf-space/`` (ignored), ready for ``hf upload``.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FONTS = ROOT / "site" / "src" / "fonts"
REPO = "https://github.com/francescogabrieli/forecast_anything"
MODEL = "https://huggingface.co/mistralai/Timestral-28M"

# A fixed list chosen for recognisability, not for results: wins and losses both stay.
SERIES = (
    ("npm", "vite", "npm downloads"),
    ("npm", "react", "npm downloads"),
    ("npm", "typescript", "npm downloads"),
    ("npm", "express", "npm downloads"),
    ("pypi", "numpy", "PyPI downloads"),
    ("pypi", "pandas", "PyPI downloads"),
    ("pypi", "requests", "PyPI downloads"),
    ("wikipedia", "en:Python_(programming_language)", "English Wikipedia pageviews"),
)
FONT_FILES = (
    "anton-400-latin.woff2",
    "libre-caslon-text-400-latin.woff2",
    "libre-caslon-text-400-italic-latin.woff2",
    "jetbrains-mono-latin.woff2",
    "OFL.txt",
)


@dataclass(frozen=True)
class Receipt:
    source: str
    target: str
    noun: str
    file: str
    verdict: str
    relative_mae: str
    coverage: str
    next_day: str
    next_median: str
    next_band: str
    data: str

    @property
    def label(self) -> str:
        if self.source == "wikipedia":
            return self.target.split(":", 1)[1].replace("_", " ")
        return self.target


def _line(output: str, pattern: str) -> re.Match[str]:
    match = re.search(pattern, output, re.MULTILINE)
    if match is None:
        raise ValueError(f"demo output has no line matching {pattern!r}")
    return match


def _parse(output: str, source: str, target: str, noun: str, file: str) -> Receipt:
    """Read the terminal receipt the command printed; never recompute a number."""
    verdict = _line(output, r"^Verdict\s+(.+)$").group(1).strip()
    final = _line(output, r"^final\s+\d+\s+\d+\s+\d+\s+(\S+)\s").group(1)
    coverage = _line(output, r"^overall\s+\d+\s+\d+\s+\d+\s+-\s+(.+)$").group(1).strip()
    data = _line(output, r"^Data\s+(.+)$").group(1).strip()
    first = _line(output, r"^(\w{3} \d{4}-\d{2}-\d{2})\s+(\S+)\s+(\S+ to \S+)\s*$")
    return Receipt(
        source=source,
        target=target,
        noun=noun,
        file=file,
        verdict=verdict,
        relative_mae=final,
        coverage=coverage,
        next_day=first.group(1),
        next_median=first.group(2),
        next_band=first.group(3),
        data=data,
    )


def _run(source: str, target: str) -> tuple[str, Path, Path]:
    """Run the demo in a throwaway home; return its output and the receipt path."""
    home = Path(tempfile.mkdtemp(prefix="fa-space-"))
    env = {
        **os.environ,
        "HOME": str(home),
        "HF_HOME": os.environ.get(
            "HF_HOME", str(Path.home() / ".cache" / "huggingface")
        ),
        "NO_COLOR": "1",
    }
    command = [
        sys.executable,
        "-c",
        "from forecast_anything.cli import main; raise SystemExit(main())",
        "demo",
        source,
        target,
    ]
    result = subprocess.run(
        command, env=env, cwd=home, capture_output=True, text=True, timeout=600
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip().splitlines()[-1])
    written = sorted(home.glob("*.html"))
    if not written:
        raise RuntimeError("the demo wrote no receipt")
    return result.stdout, written[0], home


def _row(receipt: Receipt, index: int) -> str:
    e = html.escape
    # "78.5% (544 of 693)" as printed by the command: the share, then its counts.
    share, _, counts = receipt.coverage.partition(" ")
    counts = counts.strip("()")
    return f"""
        <tr data-receipt="receipts/{e(receipt.file)}" data-label="{e(receipt.label)}" data-noun="{e(receipt.noun)}"{' aria-current="true"' if index == 0 else ""}>
          <th scope="row"><a class="series" href="receipts/{e(receipt.file)}">{e(receipt.label)}</a><span class="sub">{e(receipt.noun)}</span></th>
          <td data-label="Verdict" class="verdict">{e(receipt.verdict)}<span class="sub">Relative MAE {e(receipt.relative_mae)}, final partition</span></td>
          <td data-label="Next day" class="num">{e(receipt.next_median)}<span class="sub">{e(receipt.next_day)}, band {e(receipt.next_band)}</span></td>
          <td data-label="Band held" class="num">{e(share)}<span class="sub">{e(counts)} past periods</span></td>
        </tr>"""


def _page(receipts: list[Receipt], built: datetime) -> str:
    rows = "".join(_row(item, index) for index, item in enumerate(receipts))
    first = receipts[0]
    day = built.strftime("%b %-d, %Y")
    count = len(receipts)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Forecast Anything: real forecasts, next to their track record</title>
<meta name="description" content="{count} public series forecast by Mistral's Timestral 28M, each next to a backtest of the same model against a weekly seasonal baseline.">
<meta name="theme-color" content="#efe7d6">
<link rel="preload" href="fonts/anton-400-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="style.css">
</head>
<body>
<main class="sheet">
  <header class="masthead">
    <span class="brand">Forecast Anything</span>
    <a class="quiet" href="{REPO}" target="_blank" rel="noopener">GitHub</a>
  </header>

  <h1 class="headline">See what comes next.<br>Check it later.</h1>
  <p class="lede">{count} public series, forecast on {day} by Mistral's
  <a href="{MODEL}" target="_blank" rel="noopener">Timestral 28M</a> on CPU.
  Each receipt puts the next seven days beside a backtest of the same model
  against a weekly seasonal baseline, so you can see how often its band held
  before you trust it. Where the model loses, the receipt says so.</p>

  <section class="gallery" aria-labelledby="receipts-title">
    <h2 id="receipts-title" class="section-title">The receipts</h2>
    <table class="results">
      <thead>
        <tr><th scope="col">Series</th><th scope="col">Verdict</th><th scope="col">Next day</th><th scope="col">Band held</th></tr>
      </thead>
      <tbody>{rows}
      </tbody>
    </table>
    <p class="caption"><span class="fig">Table 1.</span> Next day is the
    forecast median for the first day not yet under way, with its 10&ndash;90%
    band. Band held is the share of past periods whose actual value fell inside
    the model's band; the nominal share is 80%. Pick a row to open its receipt.</p>

    <figure class="receipt">
      <iframe id="receipt-frame" src="receipts/{html.escape(first.file)}" title="Receipt for {html.escape(first.label)}" loading="lazy"></iframe>
      <figcaption class="caption"><span class="fig">Fig. 1.</span>
      <span id="receipt-caption">Receipt for {html.escape(first.label)}, {html.escape(first.noun)}.</span>
      <a id="receipt-open" href="receipts/{html.escape(first.file)}" target="_blank" rel="noopener">Open it on its own</a>.</figcaption>
    </figure>
  </section>

  <section class="run" aria-labelledby="run-title">
    <h2 id="run-title" class="section-title">Run it on your own package</h2>
    <p>The receipts above come from one command, <code>demo</code>. It runs on
    your machine, with no account and no assistant. You need git and
    <a href="https://docs.astral.sh/uv/getting-started/installation/">uv</a>
    first; the second line downloads the model once:</p>
    <pre class="command"><code>uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare
forecast-anything demo npm &lt;your-package&gt;</code></pre>
    <p>It also takes <code>pypi &lt;project&gt;</code> and
    <code>wikipedia &lt;lang:Title&gt;</code>. The full tool connects the model
    to Claude, Codex or any MCP client, records every forecast and scores it
    when the real values arrive.</p>
  </section>

  <footer class="colophon">
    <p>Receipts built {built.strftime("%Y-%m-%d %H:%M")} UTC with
    <code>forecast-anything demo</code>. Past coverage describes past days only;
    it does not promise future accuracy. Timestral's weights are under Mistral's
    <a href="{MODEL}/blob/main/LICENSE" target="_blank" rel="noopener">Modified MIT license</a>.
    Fonts under the SIL Open Font License.</p>
    <p><a href="{REPO}" target="_blank" rel="noopener">github.com/francescogabrieli/forecast_anything</a></p>
  </footer>
</main>
<script>
(() => {{
  const frame = document.getElementById("receipt-frame");
  const caption = document.getElementById("receipt-caption");
  const open = document.getElementById("receipt-open");
  const rows = [...document.querySelectorAll("tr[data-receipt]")];
  const fit = () => {{
    try {{
      const doc = frame.contentDocument;
      if (doc) frame.style.height = doc.documentElement.scrollHeight + "px";
    }} catch (error) {{}}
  }};
  frame.addEventListener("load", () => {{
    fit();
    try {{ new ResizeObserver(fit).observe(frame.contentDocument.documentElement); }} catch (error) {{}}
  }});
  const show = (row, scroll) => {{
    rows.forEach((item) => item.removeAttribute("aria-current"));
    row.setAttribute("aria-current", "true");
    frame.src = row.dataset.receipt;
    frame.title = "Receipt for " + row.dataset.label;
    caption.textContent = "Receipt for " + row.dataset.label + ", " + row.dataset.noun + ".";
    open.href = row.dataset.receipt;
    if (scroll) frame.scrollIntoView({{ behavior: "smooth", block: "start" }});
  }};
  rows.forEach((row) => {{
    row.querySelector("a.series").addEventListener("click", (event) => {{
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      show(row, true);
    }});
  }});
}})();
</script>
</body>
</html>
"""


def build(out: Path) -> list[Receipt]:
    if out.exists():
        shutil.rmtree(out)
    (out / "receipts").mkdir(parents=True)
    (out / "fonts").mkdir()
    receipts: list[Receipt] = []
    for source, target, noun in SERIES:
        print(f"demo {source} {target}...", file=sys.stderr, flush=True)
        try:
            output, path, home = _run(source, target)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"  skipped: {error}", file=sys.stderr)
            continue
        shutil.copyfile(path, out / "receipts" / path.name)
        shutil.rmtree(home, ignore_errors=True)
        receipt = _parse(output, source, target, noun, path.name)
        print(f"  {receipt.verdict}; band held {receipt.coverage}", file=sys.stderr)
        receipts.append(receipt)
    if not receipts:
        raise SystemExit("no receipt was built")
    built = datetime.now(UTC)
    (out / "index.html").write_text(_page(receipts, built), encoding="utf-8")
    shutil.copyfile(HERE / "style.css", out / "style.css")
    shutil.copyfile(HERE / "README.md", out / "README.md")
    for name in FONT_FILES:
        shutil.copyfile(FONTS / name, out / "fonts" / name)
    return receipts


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".local" / "hf-space"
    built = build(target)
    print(f"{len(built)} receipts in {target}", file=sys.stderr)
