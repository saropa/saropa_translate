"""Synthetic pipeline module that keeps its cache next to itself."""
from pathlib import Path

CACHE = Path(__file__).parent / ".cache"
