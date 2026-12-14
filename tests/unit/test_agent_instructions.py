"""The assistant must read the default model, not assume Timestral (review B1)."""

from pathlib import Path

from forecast_anything.mcp_adapter import agent_descriptions

INSTRUCTIONS = (
    Path(__file__).resolve().parents[2]
    / "src/forecast_anything/mcp_adapter/instructions.md"
).read_text()


def test_instructions_do_not_assume_timestral_as_the_default():
    assert "Timestral is the default" not in INSTRUCTIONS
    assert "default_model" in INSTRUCTIONS


def test_no_description_hard_codes_timestral_as_the_provider():
    text = " ".join(str(value) for value in agent_descriptions.DESCRIPTIONS.values())
    assert '"provider": "timestral"' not in text
    assert "default_model" in text
