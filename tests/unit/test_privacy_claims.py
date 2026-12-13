"""What docs/privacy.md says about the network holds for the files that ship."""

import re
from pathlib import Path

from forecast_anything.connectors.public import _HOSTS as PUBLIC_HOSTS

ROOT = Path(__file__).resolve().parents[2]
PRIVACY = (ROOT / "docs" / "privacy.md").read_text(encoding="utf-8")
PAGE_SOURCES = [
    path
    for pattern in (
        "site/index.html",
        "site/src/**/*",
        "site/public/**/*",
        "packaging/huggingface-space*/*",
        "apps/console/index.html",
        "src/forecast_anything/demo_receipt.py",
    )
    for path in ROOT.glob(pattern)
    if path.suffix in {".html", ".css", ".ts", ".tsx", ".js", ".mjs", ".py"}
]
THIRD_PARTY = re.compile(
    r"fonts\.googleapis|fonts\.gstatic|google-analytics|googletagmanager"
    r"|/_vercel/insights|plausible\.io|posthog"
)


def test_the_privacy_page_names_every_public_series_host():
    for host in PUBLIC_HOSTS:
        assert f"`{host}`" in PRIVACY


def test_the_privacy_page_names_the_optional_connections():
    for connection in ("Webhooks", "discovery agent", "JSON web address"):
        assert connection in PRIVACY


def test_public_pages_load_no_third_party_fonts_or_analytics():
    assert len(PAGE_SOURCES) > 5
    for path in PAGE_SOURCES:
        assert not THIRD_PARTY.search(path.read_text(encoding="utf-8")), path


def test_the_site_stores_nothing_in_the_browser():
    storage = re.compile(r"document\.cookie|localStorage|sessionStorage|indexedDB")
    for path in (ROOT / "site" / "src").rglob("*.ts*"):
        assert not storage.search(path.read_text(encoding="utf-8")), path
