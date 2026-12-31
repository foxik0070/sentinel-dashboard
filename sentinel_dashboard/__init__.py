"""Sentinel Dashboard: a read-only picture of one or more Sentinels for a TV, a tablet or a browser."""
from pathlib import Path

try:
    VERSION = (Path(__file__).resolve().parent.parent / "VERSION").read_text().strip()
except OSError:
    VERSION = "unknown"
