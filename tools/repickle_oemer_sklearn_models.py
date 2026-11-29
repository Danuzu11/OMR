"""Re-pickle oemer sklearn models with the currently installed scikit-learn version.

oemer 0.1.8 ships SVC models pickled with scikit-learn 1.2.0. Loading them under a
newer sklearn triggers InconsistentVersionWarning and risks silent breakage, since
sklearn does not guarantee pickle compatibility across versions. sklearn 1.2 does
not support Python 3.13+, so downgrading is not an option there.

This script:
1. loads each model (ignoring the version warning),
2. verifies predictions on deterministic random inputs,
3. re-dumps the model dict with the current sklearn,
4. re-loads and verifies predictions still match,
5. keeps a `.v1.2.0.bak` backup of each original file.

Usage: python tools/repickle_oemer_sklearn_models.py [--dry-run]
"""

from __future__ import annotations

import argparse
import pickle
import shutil
import sys
import warnings
from pathlib import Path

import numpy as np

try:
    from oemer import MODULE_PATH
except ImportError:
    print("oemer not importable; run inside the OMR venv.")
    sys.exit(1)

MODEL_DIR = Path(MODULE_PATH) / "sklearn_models"
SEED = 42


def load_model(path: Path):
    from sklearn.exceptions import InconsistentVersionWarning

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InconsistentVersionWarning)
        with open(path, "rb") as fh:
            return pickle.load(fh)


def predict_batch(info: dict, x: np.ndarray) -> np.ndarray:
    return info["model"].predict(x)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="verify only, do not rewrite")
    args = parser.parse_args()

    import sklearn

    print(f"scikit-learn current version: {sklearn.__version__}")
    model_files = sorted(MODEL_DIR.glob("*.model"))
    if not model_files:
        print(f"No .model files found in {MODEL_DIR}")
        return 1

    rng = np.random.default_rng(SEED)
    failures = 0

    for path in model_files:
        info = load_model(path)
        w, h = info["w"], info["h"]
        x = rng.integers(0, 256, size=(8, w * h)).astype(float)

        before = predict_batch(info, x)

        if args.dry_run:
            print(f"[dry-run] {path.name}: loads and predicts OK")
            continue

        backup = path.with_suffix(path.suffix + ".v1.2.0.bak")
        if not backup.exists():
            shutil.copy2(path, backup)

        with open(path, "wb") as fh:
            pickle.dump(info, fh)

        reloaded = load_model(path)
        after = predict_batch(reloaded, x)

        if not np.array_equal(before, after):
            print(f"FAIL {path.name}: predictions differ after re-pickle")
            failures += 1
            shutil.copy2(backup, path)
            continue

        print(f"OK   {path.name}: re-pickled with sklearn {sklearn.__version__}, predictions match")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
