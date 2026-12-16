"""The installed-release check can prove any default model; Timestral stays a separate path (B8)."""

import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

from forecast_anything.providers.models import MODELS

ROOT = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location(
        "check_release", ROOT / "scripts" / "check_release.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_model_under_test_is_a_parameter_defaulting_to_chronos():
    module = _load()
    import inspect

    default = inspect.signature(module.check_release).parameters["model"].default
    assert default == "chronos_3_small"
    assert default in MODELS


def test_the_example_graph_is_rewritten_for_the_model_under_test(tmp_path):
    module = _load()
    graph = module.minimal_graph_for(
        "chronos_3_small", ROOT / "examples" / "minimal" / "graph.json"
    )
    providers = [
        n["config"].get("provider")
        for n in json.loads(graph)["nodes"]
        if n["kind"] == "forecast"
    ]
    assert providers == ["chronos_3_small"]


def test_an_artifact_check_for_another_model_still_flags_bad_wheels(tmp_path):
    module = _load()
    dist = tmp_path / "dist"
    dist.mkdir()
    with ZipFile(dist / "forecast_anything-0.1.0-py3-none-any.whl", "w") as wheel:
        wheel.writestr("forecast_anything/models/example.safetensors", b"weights")
    report = module.check_release(dist, artifact_only=True, model="chronos_3_small")
    assert report["passed"] is False
    assert report["model_weights"] == ["forecast_anything/models/example.safetensors"]
