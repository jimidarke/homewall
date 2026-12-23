import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "haku_stream_watch", Path(__file__).resolve().parents[1] / "haku-stream-watch.py")
watch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watch)


def playlist(*clips):
    return "#EXTM3U\n#EXT-X-TARGETDURATION:2\n" + "".join(
        f"#EXTINF:{c:.6f},\nx_seg_{i:05d}.ts\n" for i, c in enumerate(clips))


@pytest.mark.parametrize("clips, collapsed", [
    ((0.000333, 0.000333, 0.000333), True),   # front_steps, 2026-12-23
    ((2.0, 2.0, 2.0), False),
    ((4.0418, 4.079433, 4.127367), False),    # yard
    ((2.0, 0.000333, 0.000333), False),       # jump just started
    ((0.000333, 0.000333), False),            # window not full yet
    ((), False),
])
def test_is_collapsed(clips, collapsed):
    assert watch.is_collapsed(playlist(*clips)) is collapsed


@pytest.mark.parametrize("unit, name", [
    ("haku-hls.service", "mosaic.m3u8"),
    ("haku-hls@front_steps.service", "front_steps.m3u8"),
    ("haku-discovery.service", None),
])
def test_playlist_name(unit, name):
    assert watch.playlist_name(unit) == name


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Runs main() over front (healthy), side (collapsed) and yard (no playlist)."""
    (tmp_path / "front.m3u8").write_text(playlist(2, 2, 2))
    (tmp_path / "side.m3u8").write_text(playlist(0.0003, 0.0003, 0.0003))
    calls = []

    class Done:
        returncode = 0

    monkeypatch.setattr(watch, "active_units", lambda: [f"haku-hls@{c}.service" for c in ("front", "side", "yard")])
    monkeypatch.setattr(watch.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Done())

    def go(*args, during_wait=lambda: None):
        monkeypatch.setattr(watch.time, "sleep", lambda s: during_wait())
        assert watch.main(["--dir", str(tmp_path), *args]) == 0
        return calls
    go.dir = tmp_path
    return go


def test_restarts_only_the_collapsed_stream(run):
    assert run() == [["systemctl", "restart", "haku-hls@side.service"]]


def test_dry_run_restarts_nothing(run):
    assert run("--dry-run") == []


def test_leaves_a_stream_that_recovers_alone(run):
    assert run(during_wait=lambda: (run.dir / "side.m3u8").write_text(playlist(2, 2, 2))) == []
