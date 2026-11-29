"""pytest entry: apply the process-wide cache isolation before any test module loads.

unittest runs get the same isolation from the ``import _isolation`` line at
the top of each test file; this covers pytest collection order as well.
"""
import os
import sys

# The tests folder holds _isolation.py; put it on sys.path for pytest.
sys.path.insert(0, os.path.dirname(__file__))
import _isolation  # noqa: E402,F401
