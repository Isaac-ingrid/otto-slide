"""Resolve assets from either the source tree or a PyInstaller bundle."""
from pathlib import Path
import sys

ASSETS = (Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]) / "assets"
