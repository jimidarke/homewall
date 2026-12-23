#!/usr/bin/env python3
"""Restart an HLS remux whose clip lengths have collapsed to near zero.

When a source's timestamps jump backwards, ffmpeg clamps every packet to "previous + 1"
until the source catches up, which can take hours. It keeps running and keeps writing
segments, so systemd sees nothing wrong, but the playlist lists ~0 s clips that a Roku
can't play. A restart makes ffmpeg take the new timestamps as its base.

Run by haku-stream-watch.timer. Quiet unless it finds a broken stream.
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

HLS_DIR = Path("/run/haku-hls")
MIN_CLIP_SEC = 0.5   # healthy clips are 2 s (yard ~4 s); collapsed ones are ~0.0003 s
MIN_CLIPS = 3        # a full window: a stream that has only just started is left alone
RECHECK_SEC = 10     # a short jump clears itself, so it must still be broken after this
UNIT_RE = re.compile(r"^haku-hls(?:@([A-Za-z0-9_]+))?\.service$")


def clip_lengths(playlist):
    return [float(s) for s in re.findall(r"^#EXTINF:([0-9.]+)", playlist, re.M)]


def is_collapsed(playlist):
    clips = clip_lengths(playlist)
    return len(clips) >= MIN_CLIPS and max(clips) < MIN_CLIP_SEC


def playlist_name(unit):
    """The playlist a remux unit writes, or None if it isn't a remux unit."""
    m = UNIT_RE.match(unit)
    return f"{m.group(1) or 'mosaic'}.m3u8" if m else None


def active_units():
    out = subprocess.run(
        ["systemctl", "list-units", "--state=active", "--plain", "--no-legend", "haku-hls*.service"],
        check=True, capture_output=True, text=True).stdout
    return [line.split()[0] for line in out.splitlines() if line.strip()]


def collapsed_units(units, hls_dir):
    bad = []
    for unit in units:
        name = playlist_name(unit)
        try:
            if name and is_collapsed((hls_dir / name).read_text()):
                bad.append(unit)
        except FileNotFoundError:
            pass   # just (re)started: no playlist yet
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=HLS_DIR)
    ap.add_argument("--dry-run", action="store_true", help="report, don't restart")
    args = ap.parse_args(argv)

    bad = collapsed_units(active_units(), args.dir)
    if bad:
        time.sleep(RECHECK_SEC)
        bad = collapsed_units(bad, args.dir)
    failed = False
    for unit in bad:
        print(f"{unit}: clip lengths collapsed, {'would restart' if args.dry_run else 'restarting'}", flush=True)
        if not args.dry_run:
            failed |= subprocess.run(["systemctl", "restart", unit]).returncode != 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
