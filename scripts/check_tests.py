"""Run the project tests and reject empty or partially skipped runs."""
import sys
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
suite = unittest.defaultTestLoader.discover(str(root / "tests"))
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.testsRun or result.skipped:
    sys.exit("Alle Tests müssen ausgeführt werden.")
sys.exit(0 if result.wasSuccessful() else 1)
