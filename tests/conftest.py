"""Lets the tests import the project and keeps test data out of data/."""

import os
import sys
import tempfile
from pathlib import Path

# This must be set before config.py is imported for the first time.
os.environ["NETWORKPULSE_DATA_DIR"] = tempfile.mkdtemp(prefix="networkpulse_test_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
