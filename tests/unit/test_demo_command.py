"""``forecast-anything demo``: arguments, target validation, the model gate, and one offline run.

Every test replaces the public fetch and the pinned model, so nothing reads the
network or the Hugging Face cache, and the real Downloads folder is never written.
"""

import json
import re
import sys
from types import SimpleNamespace

import pytest
from demo_fixtures import QuantileNaive, fetch_nothing, synthetic_rows

from forecast_anything import demo
from forecast_anything.cli import main
from forecast_anything.cli_arguments import build_parser
from forecast_anything.connectors import public
from forecast_anything.contracts import DomainError
from forecast_anything.demo_receipt import STATIC_SCHEMA
from forecast_anything.providers.configuration import TIMESTRAL_MODELS

EMBED = re.compile(
    r'<script type="application/json" id="fa-static-receipt">(.*?)</script>', re.S
)


@pytest.fixture
def offline(tmp_path, monkeypatch):
    """Route the demo to a temporary Downloads folder, the offline series and model."""
    folder = tmp_path / "Downloads"
    folder.mkdir()
    opened = []
    monkeypatch.setattr(public, "fetch_json", fetch_nothing)
    monkeypatch.setattr(demo, "downloads_folder", lambda: (folder, "Downloads"))
    monkeypatch.setattr(
        demo, "pinned_timestral_provider", lambda model: QuantileNaive(7)
    )
    monkeypatch.setattr(demo, "load_public_series", lambda spec: synthetic_rows())
    monkeypatch.setattr(demo.webbrowser, "open", lambda url: opened.append(url) or True)
    return SimpleNamespace(folder=folder, opened=opened)


def run_cli(monkeypatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["forecast-anything", "demo", *argv])
    return main()


@pytest.mark.parametrize(
    ("argv", "source", "target", "open_"),
    [
        ([], None, None, False),
        (["--open"], None, None, True),
        (["npm"], "npm", "vite", False),
        (["npm", "react"], "npm", "react", False),
        (["npm", "@vue/cli", "--open"], "npm", "@vue/cli", True),
        (["--open", "pypi", "requests"], "pypi", "requests", True),
        (["wikipedia", "en:Christmas"], "wikipedia", "en:Christmas", False),
    ],
)
def test_demo_arguments_select_the_source_and_target(argv, source, target, open_):
    args = build_parser(TIMESTRAL_MODELS).parse_args(["demo", *argv])
    assert (args.demo_source, args.target, args.open) == (source, target, open_)


def test_an_unknown_source_is_refused_by_the_parser(capsys):
    with pytest.raises(SystemExit) as refused:
        build_parser(TIMESTRAL_MODELS).parse_args(["demo", "bogus", "x"])
    assert refused.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_the_default_target_is_npm_vite():
    target = demo.demo_target(None, None)
    assert (target.source, target.name) == ("npm", "vite")
    assert target.label == "npm downloads of vite"
    assert target.stem == "forecast-anything-demo-npm-vite"


@pytest.mark.parametrize(
    ("source", "value", "name", "stem"),
    [
        ("npm", "@vue/cli", "@vue/cli", "forecast-anything-demo-npm-vue-cli"),
        (
            "pypi",
            "Requests_Lib",
            "requests-lib",
            "forecast-anything-demo-pypi-requests-lib",
        ),
        (
            "wikipedia",
            "en:christmas",
            "en:Christmas",
            "forecast-anything-demo-wikipedia-en-christmas",
        ),
        (
            "wikipedia",
            "en:Super Bowl",
            "en:Super_Bowl",
            "forecast-anything-demo-wikipedia-en-super-bowl",
        ),
    ],
)
def test_targets_are_normalised_by_the_connector_rules(source, value, name, stem):
    target = demo.demo_target(source, value)
    assert target.name == name
    assert target.stem == stem


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("npm", "React"),
        ("npm", "../etc"),
        ("npm", ""),
        ("pypi", "not a project"),
        ("wikipedia", "Christmas"),
        ("wikipedia", "xx-yy-zz:Title"),
        ("wikipedia", "en:Bad#Title"),
    ],
)
def test_invalid_targets_are_refused(source, value):
    with pytest.raises(demo.DemoError, match="is not"):
        demo.demo_target(source, value)


def test_an_invalid_target_exits_2_before_any_network_or_model_work(
    monkeypatch, capsys, offline
):
    monkeypatch.setattr(demo, "pinned_timestral_provider", fetch_nothing)
    assert run_cli(monkeypatch, "wikipedia", "Christmas") == 2
    err = capsys.readouterr().err
    assert "forecast-anything demo: 'Christmas' is not a Wikipedia article" in err
    assert offline.opened == []


def _only_timestral(monkeypatch, provider):
    """Chronos-3 Small (the default) is unready, so these tests exercise the Timestral path."""

    class Unready:
        def check_model(self):
            return {
                "status": "weights_missing",
                "weights_license": "Modified MIT; see the model licence",
            }

    monkeypatch.setattr(
        demo,
        "_provider",
        lambda model_id: provider if model_id == "timestral" else Unready(),
    )


def test_a_missing_model_prints_the_prepare_command_and_exits_nonzero(
    monkeypatch, capsys, offline
):
    class Unprepared:
        def check_model(self):
            return {
                "status": "weights_missing",
                "weights_license": "Modified MIT; global consolidated monthly revenue above USD 20 million requires a separate license",
            }

    _only_timestral(monkeypatch, Unprepared())
    monkeypatch.setattr(demo, "load_public_series", fetch_nothing)

    assert run_cli(monkeypatch) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "  forecast-anything model prepare" in captured.err
    assert "Weights license: Modified MIT" in captured.err
    assert "(see forecast-anything model status)" in captured.err
    assert "Traceback" not in captured.err
    assert list(offline.folder.iterdir()) == []


def test_a_cached_model_that_cannot_load_exits_nonzero_with_the_recovery(
    monkeypatch, capsys, offline
):
    class Broken(QuantileNaive):
        def verify_cached_model(self):
            raise DomainError("model_load_failed", {})

    _only_timestral(monkeypatch, Broken(7))
    monkeypatch.setattr(demo, "load_public_series", fetch_nothing)

    assert run_cli(monkeypatch) == 1
    assert "model_load_failed" in capsys.readouterr().err


def test_the_demo_prints_the_receipt_and_writes_one_self_contained_file(
    monkeypatch, capsys, offline
):
    assert run_cli(monkeypatch, "npm", "vite") == 0

    captured = capsys.readouterr()
    text = captured.out
    path = offline.folder / "forecast-anything-demo-npm-vite.html"
    assert text.startswith("Forecast Anything demo: npm downloads of vite\n")
    assert "Verdict" in text and "Relative MAE" in text and "10-90% band" in text
    for partition in ("exploration", "selection", "final", "overall"):
        assert re.search(rf"^{partition}\s", text, re.M), partition
    assert "describe only the recorded matched cells" in text
    assert f"Receipt file: {path}" in text
    assert text.isascii() and "\x1b" not in text
    assert offline.opened == []

    html = path.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    [embedded] = EMBED.findall(html)
    payload = json.loads(embedded)
    assert payload["schema_version"] == STATIC_SCHEMA
    assert payload["presentation"]["summary"]["status"] == "completed"
    assert payload["presentation"]["summary"]["source_id"] == "npm-vite"
    final = next(
        item
        for item in payload["presentation"]["summary"]["partitions"]
        if item["partition"] == "final"
    )
    assert len(payload["final_origins"]) == final["evaluated"] > 0
    assert all(origin["partition"] == "final" for origin in payload["final_origins"])
    assert payload["forecast"]["primary_node_id"] == "model"
    assert text.index("Next ") < text.index("Backtest on past days")


def test_progress_goes_to_stderr_and_counts_every_origin(monkeypatch, capsys, offline):
    assert run_cli(monkeypatch, "npm", "vite") == 0
    err = capsys.readouterr().err
    assert "fetching npm downloads of vite..." in err
    assert "forecasting the next days..." in err
    total = int(re.search(r"backtesting (\d+) origins\.\.\.", err).group(1))
    assert total > 0
    assert f"  {total} of {total} origins" in err
    assert "done in" in err


def test_a_second_run_never_overwrites_the_first_receipt(monkeypatch, capsys, offline):
    assert run_cli(monkeypatch, "npm", "vite") == 0
    first = (offline.folder / "forecast-anything-demo-npm-vite.html").read_bytes()
    capsys.readouterr()

    assert run_cli(monkeypatch, "npm", "vite") == 0

    assert "forecast-anything-demo-npm-vite-2.html" in capsys.readouterr().out
    assert (
        offline.folder / "forecast-anything-demo-npm-vite.html"
    ).read_bytes() == first
    assert (offline.folder / "forecast-anything-demo-npm-vite-2.html").is_file()


def test_open_launches_the_file_only_when_asked(monkeypatch, capsys, offline):
    assert run_cli(monkeypatch, "--open", "npm", "vite") == 0
    capsys.readouterr()
    assert len(offline.opened) == 1
    assert offline.opened[0].startswith("file://")
    assert offline.opened[0].endswith("forecast-anything-demo-npm-vite.html")
