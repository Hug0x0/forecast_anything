"""Hugging Face Space: run ``forecast-anything demo`` on a public series and show its receipt.

The Space computes nothing itself. Each request runs the same CLI command a
user runs locally, in a throwaway home folder, and shows the HTML receipt the
command writes. Results are cached per series and UTC day, because the
public sources publish once a day.
"""

from __future__ import annotations

import base64
import html
import inspect
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

import gradio as gr

REPO = "https://github.com/francescogabrieli/forecast_anything"
SOURCES = {
    "npm": ("npm", "vite"),
    "PyPI": ("pypi", "requests"),
    "Wikipedia": ("wikipedia", "en:Python_(programming_language)"),
}
TIMEOUT_SECONDS = 300
MAX_TARGET_LENGTH = 214
RECEIPTS = Path(tempfile.gettempdir()) / "forecast-anything-receipts"
RECEIPTS.mkdir(exist_ok=True)
# The pinned weights are preloaded into the Hub cache at build time. Requests run
# with a throwaway HOME, so the cache location is fixed here before that happens.
HF_HOME = os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface"))

_cache: dict[tuple[str, str, str], tuple[Path, str]] = {}
_lock = threading.Lock()


def _command(source: str, target: str) -> list[str]:
    # The interpreter running this app, so another install on PATH is never used.
    return [
        sys.executable,
        "-c",
        "from forecast_anything.cli import main; raise SystemExit(main())",
        "demo",
        source,
        target,
    ]


def _frame(receipt: Path) -> str:
    document = html.escape(receipt.read_text(encoding="utf-8"), quote=True)
    return (
        f'<iframe srcdoc="{document}" title="Forecast Anything receipt" '
        'sandbox="allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox" '
        'style="width:100%;height:1100px;border:0;border-radius:8px;background:#ece4d4">'
        "</iframe>"
    )


def _failure(log: str) -> str:
    """The command's own error line, or a generic note when it printed none."""
    errors = [
        line.removeprefix("forecast-anything demo: ")
        for line in log.splitlines()
        if line.startswith("forecast-anything demo: ")
    ]
    reason = errors[-1] if errors else "the command stopped before writing a receipt."
    return (
        '<div style="padding:16px;border-radius:8px;background:#ece4d4;color:#1a1a1a">'
        f'<strong style="color:#1a1a1a">No receipt.</strong> {html.escape(reason)}<br>'
        "Check the name, and note that a series needs about two years of daily data. "
        "The command output below has the full log.</div>"
    )


def run_demo(source_label: str, target: str):
    """Yield (log, receipt frame, receipt file) as the command runs."""
    source, _ = SOURCES[source_label]
    target = (target or "").strip()
    if not target:
        raise gr.Error("Enter a package, project or article name.")
    if len(target) > MAX_TARGET_LENGTH:
        raise gr.Error("That name is too long.")
    key = (source, target, datetime.now(UTC).date().isoformat())
    with _lock:
        cached = _cache.get(key)
    if cached:
        receipt, log = cached
        yield (
            log + "\n(cached result from earlier today)",
            _frame(receipt),
            str(receipt),
        )
        return
    log = f"$ forecast-anything demo {source} {target}\n"
    yield log, "", None
    with tempfile.TemporaryDirectory(prefix="fa-home-") as home:
        env = {**os.environ, "HOME": home, "HF_HOME": HF_HOME, "NO_COLOR": "1"}
        process = subprocess.Popen(
            _command(source, target),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            cwd=home,
        )
        timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
        timer.start()
        try:
            assert process.stdout is not None
            for line in process.stdout:
                if line.startswith("Receipt file:"):
                    continue
                log += line
                yield log, "", None
            code = process.wait()
        finally:
            timer.cancel()
        written = sorted(Path(home).glob("*.html"))
        if code != 0 or not written:
            yield log, _failure(log), None
            return
        # A folder per result keeps the command's own file name for the download.
        folder = Path(tempfile.mkdtemp(dir=RECEIPTS))
        receipt = folder / written[0].name
        shutil.copyfile(written[0], receipt)
    with _lock:
        _cache[key] = (receipt, log)
    yield log, _frame(receipt), str(receipt)


def _placeholder(source_label: str):
    return gr.update(value=SOURCES[source_label][1])


HERE = Path(__file__).parent
# The site's own font files, embedded so that visitors' browsers ask no third
# party for them. Publishing copies them to fonts/; a checkout reads the site's.
_LOCAL_FONTS = HERE / "fonts"
FONT_DIR = (
    _LOCAL_FONTS
    if _LOCAL_FONTS.is_dir()
    else HERE.parents[1] / "site" / "src" / "fonts"
)
FONT_FACES = (
    ("Anton", "normal", "400", "anton-400-latin.woff2"),
    ("Libre Caslon Text", "normal", "400", "libre-caslon-text-400-latin.woff2"),
    ("Libre Caslon Text", "italic", "400", "libre-caslon-text-400-italic-latin.woff2"),
    ("Libre Caslon Text", "normal", "700", "libre-caslon-text-700-latin.woff2"),
    ("JetBrains Mono", "normal", "400 500", "jetbrains-mono-latin.woff2"),
)


def _font_face(family: str, style: str, weight: str, name: str) -> str:
    data = base64.b64encode((FONT_DIR / name).read_bytes()).decode()
    return (
        f'@font-face{{font-family:"{family}";font-style:{style};font-weight:{weight};'
        f'font-display:swap;src:url("data:font/woff2;base64,{data}") format("woff2")}}'
    )


FONTS = f"<style>{''.join(_font_face(*face) for face in FONT_FACES)}</style>"

# The site's three-ink print palette (DESIGN.md). The page is paper in every
# colour scheme, so each value is set for dark mode too.
PAPER, INK, INK_SOFT, RED, RED_PRESS, BLUE = (
    "#efe7d6",
    "#151310",
    "#4a443b",
    "#b8301c",
    "#9a2615",
    "#2140a8",
)
PALETTE = {
    "body_background_fill": PAPER,
    "body_text_color": INK,
    "body_text_color_subdued": INK_SOFT,
    "background_fill_primary": PAPER,
    "background_fill_secondary": PAPER,
    "block_background_fill": "transparent",
    "block_border_color": INK,
    "block_label_text_color": INK,
    "block_title_text_color": INK,
    "border_color_primary": INK,
    "input_background_fill": "#fff8ee",
    "input_border_color": INK,
    "input_border_color_focus": BLUE,
    "input_placeholder_color": INK_SOFT,
    "button_primary_background_fill": RED,
    "button_primary_background_fill_hover": RED_PRESS,
    "button_primary_text_color": "#fff8ee",
    "button_primary_border_color": RED,
    "button_secondary_background_fill": INK,
    "button_secondary_text_color": PAPER,
    "link_text_color": INK,
    "link_text_color_hover": RED,
    "color_accent": RED,
    "color_accent_soft": "#e6dcc6",
    "shadow_drop": "none",
    "shadow_drop_lg": "none",
    "block_shadow": "none",
}
THEME = gr.themes.Base(
    radius_size=gr.themes.sizes.radius_none,
    font=[gr.themes.Font("Libre Caslon Text"), "Iowan Old Style", "Georgia", "serif"],
    font_mono=[gr.themes.Font("JetBrains Mono"), "ui-monospace", "Menlo", "monospace"],
)
_SETTABLE = set(inspect.signature(THEME.set).parameters)
THEME.set(
    **PALETTE,
    **{
        f"{name}_dark": value
        for name, value in PALETTE.items()
        if f"{name}_dark" in _SETTABLE
    },
)

MASTHEAD = f"""
<header class="fa-masthead">
  <span class="fa-brand">Forecast Anything</span>
  <a class="fa-quiet" href="{REPO}" target="_blank" rel="noopener">GitHub</a>
</header>
<h1 class="fa-headline">See what comes next.<br>Check it later.</h1>
<p class="fa-lede">Name an npm package, a PyPI project or a Wikipedia article.
Mistral's <a href="https://huggingface.co/mistralai/Timestral-28M" target="_blank"
rel="noopener">Timestral 28M</a> forecasts its next days on CPU, and a backtest on
the past two years shows how often the same model's 10&ndash;90% band held.</p>
"""

COLOPHON = f"""
<section class="fa-colophon">
  <p class="fa-caption"><span class="fa-fig">Receipt.</span> The forecast comes
  first, then the backtest against a weekly seasonal baseline. Past coverage
  describes past days only; it does not promise future accuracy.</p>
  <h2 class="fa-title">Run it on your machine</h2>
  <p>This page runs <code>forecast-anything demo</code>. The full tool connects the
  model to Claude, Codex or any MCP client, records every forecast and scores it
  when the real values arrive.</p>
  <pre class="fa-command">uv tool install --python 3.12 "forecast-anything[mcp]"
forecast-anything model prepare
forecast-anything demo npm &lt;your-package&gt;</pre>
  <p class="fa-note">Source and documentation:
  <a href="{REPO}" target="_blank" rel="noopener">github.com/francescogabrieli/forecast_anything</a>.
  A run takes a few seconds and is cached per series for the UTC day; a series
  needs about two years of daily data. Timestral's weights are under Mistral's
  <a href="https://huggingface.co/mistralai/Timestral-28M/blob/main/LICENSE"
  target="_blank" rel="noopener">Modified MIT license</a>.</p>
</section>
"""

with gr.Blocks(title="Forecast Anything") as demo:
    with gr.Column(elem_classes="fa-sheet"):
        gr.HTML(MASTHEAD)
        with gr.Row(elem_classes="fa-form", equal_height=True):
            source = gr.Dropdown(list(SOURCES), value="npm", label="Series", scale=1)
            target = gr.Textbox(
                value="vite",
                label="Name",
                placeholder="vite, @vue/cli, requests, en:Title",
                scale=2,
            )
            button = gr.Button(
                "Forecast", variant="primary", scale=1, elem_classes="fa-go"
            )
        receipt = gr.HTML(elem_classes="fa-receipt")
        with gr.Accordion("Command output", open=False, elem_classes="fa-log"):
            log = gr.Textbox(lines=16, max_lines=40, show_label=False)
        download = gr.File(label="Receipt file (HTML)", elem_classes="fa-file")
        gr.HTML(COLOPHON)

    source.change(_placeholder, source, target)
    for trigger in (button.click, target.submit):
        trigger(run_demo, [source, target], [log, receipt, download])
    # The first visitor of the day computes vite once; everyone else gets the cache.
    demo.load(run_demo, [source, target], [log, receipt, download])

demo.queue(default_concurrency_limit=2, max_size=32)

if __name__ == "__main__":
    demo.launch(theme=THEME, css_paths=[HERE / "style.css"], head=FONTS)
