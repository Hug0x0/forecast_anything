"""The app-only save tool: strict PNG checks, fixed names, no overwrite, Downloads only.

Every test points the Downloads folder at pytest's tmp_path. The real
~/Downloads is never written.
"""

import asyncio
import base64
import json
import os
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest
from mcp_tool_fixtures import connected, payload

from forecast_anything.mcp_adapter import receipt_image
from forecast_anything.mcp_adapter.catalog import APP_ONLY, CATALOG, PROFILES
from forecast_anything.mcp_adapter.config import McpConfigError
from forecast_anything.mcp_adapter.receipt_image import (
    MAX_IMAGE_BYTES,
    downloads_folder,
)

ROOT = Path(__file__).resolve().parents[2]
SIGNATURE = b"\x89PNG\r\n\x1a\n"
RECORD = "a1b2c3d4e5f6abc"
FILE = "forecast-anything-report-a1b2c3d4e5f6.png"


def chunk(kind: bytes, body: bytes, crc: int | None = None) -> bytes:
    checksum = zlib.crc32(kind + body) if crc is None else crc
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", checksum)


def ihdr(width: int = 2, height: int = 2) -> bytes:
    return struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)


def png(width: int = 2, height: int = 2) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (
        SIGNATURE
        + chunk(b"IHDR", ihdr(width, height))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(
        receipt_image, "downloads_folder", lambda: (folder, "Downloads")
    )
    return folder


def save(monkeypatch, data: bytes | str, record_id: str = RECORD, kind: str = "report"):
    """Call the tool through the in-process client. The core must never be reached."""
    text = data if isinstance(data, str) else encode(data)
    arguments = {"kind": kind, "record_id": record_id, "png_base64": text}

    async def run():
        async with connected(
            monkeypatch,
            lambda request: pytest.fail("the save tool reached the core"),
        ) as client:
            return await client.call_tool("save_receipt_image", arguments)

    return payload(asyncio.run(run()))


def test_valid_png_is_saved_under_a_fixed_name(monkeypatch, downloads):
    data = png()

    value = save(monkeypatch, data)

    assert value == {"ok": True, "data": {"file_name": FILE, "folder": "Downloads"}}
    saved = downloads / FILE
    assert saved.read_bytes() == data
    if os.name == "posix":
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert sorted(item.name for item in downloads.iterdir()) == [FILE]


def test_a_second_save_gets_a_suffix_and_never_overwrites(monkeypatch, downloads):
    first = png(2, 2)
    second = png(3, 3)
    third = png(4, 4)

    assert save(monkeypatch, first)["data"]["file_name"] == FILE
    assert save(monkeypatch, second)["data"]["file_name"] == FILE.replace(
        ".png", "-2.png"
    )
    assert save(monkeypatch, third)["data"]["file_name"] == FILE.replace(
        ".png", "-3.png"
    )

    assert (downloads / FILE).read_bytes() == first
    assert (downloads / FILE.replace(".png", "-2.png")).read_bytes() == second
    assert (downloads / FILE.replace(".png", "-3.png")).read_bytes() == third


def _invalid_pngs() -> dict[str, bytes]:
    good = png()
    return {
        "empty payload": b"",
        "plain text": b"not a png at all",
        "wrong signature": b"\x89PNX" + good[4:],
        "bad IHDR crc": SIGNATURE
        + chunk(b"IHDR", ihdr(), crc=0)
        + chunk(b"IDAT", zlib.compress(b"x"))
        + chunk(b"IEND", b""),
        "IDAT before IHDR": SIGNATURE
        + chunk(b"IDAT", zlib.compress(b"x"))
        + chunk(b"IHDR", ihdr())
        + chunk(b"IEND", b""),
        "missing IEND": SIGNATURE
        + chunk(b"IHDR", ihdr())
        + chunk(b"IDAT", zlib.compress(b"x")),
        "no IDAT": SIGNATURE + chunk(b"IHDR", ihdr()) + chunk(b"IEND", b""),
        "bytes after IEND": good + b"junk",
        "chunk after IEND": good + chunk(b"tEXt", b"a\x00b"),
        "second IHDR": SIGNATURE
        + chunk(b"IHDR", ihdr())
        + chunk(b"IHDR", ihdr())
        + chunk(b"IDAT", zlib.compress(b"x"))
        + chunk(b"IEND", b""),
        "zero width": png(width=0),
        "IHDR wrong length": SIGNATURE
        + chunk(b"IHDR", ihdr() + b"\x00")
        + chunk(b"IDAT", zlib.compress(b"x"))
        + chunk(b"IEND", b""),
        "non-letter chunk type": SIGNATURE
        + chunk(b"IHDR", ihdr())
        + chunk(b"ID4T", zlib.compress(b"x"))
        + chunk(b"IEND", b""),
        "chunk length past end": SIGNATURE
        + chunk(b"IHDR", ihdr())
        + struct.pack(">I", 999999)
        + b"IDAT",
    }


@pytest.mark.parametrize("name", sorted(_invalid_pngs()))
def test_invalid_png_is_rejected_and_nothing_is_written(monkeypatch, downloads, name):
    value = save(monkeypatch, _invalid_pngs()[name])

    assert value == {"ok": False, "code": "invalid_image"}
    assert list(downloads.iterdir()) == []


def test_undecodable_base64_is_rejected(monkeypatch, downloads):
    value = save(monkeypatch, "not base64!")

    assert value["ok"] is False
    assert value["code"] == "validation_error"
    assert list(downloads.iterdir()) == []


def test_payload_over_the_decoded_cap_is_rejected(monkeypatch, downloads):
    # Too long to encode within the cap, so the schema refuses it before decoding.
    too_long = encode(SIGNATURE + b"0" * MAX_IMAGE_BYTES)

    value = save(monkeypatch, too_long)

    assert value["ok"] is False
    assert value["code"] == "validation_error"
    assert list(downloads.iterdir()) == []


def test_decoded_size_is_capped_at_eight_mebibytes():
    over = encode(SIGNATURE + b"0" * MAX_IMAGE_BYTES)
    with pytest.raises(McpConfigError) as error:
        receipt_image._decode(over)
    assert error.value.code == "image_too_large"


def test_an_image_of_exactly_the_cap_is_accepted(monkeypatch, downloads):
    # Signature 8, IHDR 25, IDAT chunk 12 + body, IEND 12: the body fills the cap.
    body = MAX_IMAGE_BYTES - 8 - 25 - 12 - 12
    data = (
        SIGNATURE
        + chunk(b"IHDR", ihdr())
        + chunk(b"IDAT", b"\x00" * body)
        + chunk(b"IEND", b"")
    )
    assert len(data) == MAX_IMAGE_BYTES

    value = save(monkeypatch, data)

    assert value["ok"] is True
    assert (downloads / FILE).stat().st_size == MAX_IMAGE_BYTES


@pytest.mark.parametrize(
    "record_id",
    ["../escape", "a/b", "a/../b", "..", ".", "a\\b", ".hidden", "", "a b", "x" * 129],
)
def test_bad_or_path_like_record_id_is_rejected(monkeypatch, downloads, record_id):
    value = save(monkeypatch, png(), record_id=record_id)

    assert value["ok"] is False
    assert value["code"] == "validation_error"
    assert list(downloads.iterdir()) == []


def test_unknown_kind_is_rejected(monkeypatch, downloads):
    value = save(monkeypatch, png(), kind="forecast")

    assert value["ok"] is False
    assert value["code"] == "validation_error"
    assert list(downloads.iterdir()) == []


def test_file_name_never_follows_a_symlink_or_leaves_downloads(
    monkeypatch, tmp_path, downloads
):
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"keep")
    (downloads / FILE).symlink_to(outside)
    siblings_before = sorted(item.name for item in tmp_path.iterdir())

    value = save(monkeypatch, png())

    assert value == {
        "ok": True,
        "data": {"file_name": FILE.replace(".png", "-2.png"), "folder": "Downloads"},
    }
    assert outside.read_bytes() == b"keep"
    assert (downloads / FILE).is_symlink()
    assert sorted(item.name for item in tmp_path.iterdir()) == siblings_before
    assert sorted(item.name for item in downloads.iterdir()) == sorted(
        [FILE, FILE.replace(".png", "-2.png")]
    )


def test_downloads_folder_falls_back_to_home_without_leaking_the_path(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    assert downloads_folder(home) == (home.resolve(), "home folder")

    (home / "Downloads").mkdir()
    assert downloads_folder(home) == ((home / "Downloads").resolve(), "Downloads")


def test_save_tool_is_app_only_and_outside_every_count():
    tool = CATALOG["save_receipt_image"]
    schema = tool.schema()

    assert {"save_receipt_image"} == APP_ONLY
    assert schema.meta == {"ui": {"visibility": ["app"]}}
    assert tool.model_visible is False
    assert schema.annotations.read_only_hint is False
    assert schema.annotations.idempotent_hint is False
    # Counts shown to users: 19 essential and 63 full, as docs/reference.md states.
    assert sum(item.model_visible for item in PROFILES["essential"]) == 19
    assert sum(item.model_visible for item in PROFILES["full"]) == 63
    assert len(PROFILES["essential"]) == 20
    # The view itself keeps its existing metadata.
    view = CATALOG["open_context_view"].schema()
    assert view.meta == {
        "ui": {"resourceUri": "ui://forecast-anything/context.html"},
        "ui/resourceUri": "ui://forecast-anything/context.html",
    }


def test_stdio_transport_accepts_a_full_size_image(tmp_path):
    pytest.importorskip("mcp")
    if os.name != "posix":
        pytest.skip("HOME selects the Downloads folder on POSIX only")
    downloads_dir = tmp_path / "Downloads"
    downloads_dir.mkdir()
    body = MAX_IMAGE_BYTES - 8 - 25 - 12 - 12
    data = (
        SIGNATURE
        + chunk(b"IHDR", ihdr())
        + chunk(b"IDAT", b"\x00" * body)
        + chunk(b"IEND", b"")
    )
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "save_receipt_image",
                "arguments": {
                    "kind": "report",
                    "record_id": RECORD,
                    "png_base64": encode(data),
                },
            },
        },
    ]
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "FORECAST_ANYTHING_WORKSPACE_TOKEN": "private-token",
    }
    result = subprocess.run(
        [sys.executable, "-m", "forecast_anything.cli", "mcp"],
        input="".join(json.dumps(item) + "\n" for item in messages).encode(),
        capture_output=True,
        env=env,
        timeout=120,
    )
    replies = {
        item["id"]: item
        for item in map(json.loads, result.stdout.splitlines())
        if "id" in item
    }
    assert result.returncode == 0, result.stderr.decode()
    assert replies[2]["result"]["structuredContent"] == {
        "ok": True,
        "data": {"file_name": FILE, "folder": "Downloads"},
    }
    assert (downloads_dir / FILE).stat().st_size == MAX_IMAGE_BYTES
    assert b"private-token" not in result.stdout + result.stderr
