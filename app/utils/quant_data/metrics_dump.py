"""Side-effect helper: dump quant metrics snapshot to project root.

Produces files like: example_META_20260915_210700.json
Does not affect agent flow; failures must never break the run.
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
import json


def _project_root() -> Path:
    # .../app/utils/quant_data/metrics_dump.py -> parents[3] == project root
    return Path(__file__).resolve().parents[3]


def dump_metrics_snapshot(metrics: Dict, root: Optional[Path] = None) -> Optional[str]:
    """Write `metrics` as JSON into the project root. Returns filepath or None."""
    try:
        dest_dir = Path(root) if root is not None else _project_root()
        dest_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if isinstance(metrics, dict) and len(metrics) == 1:
            only_key = next(iter(metrics))
            safe_ticker = "".join(c for c in str(only_key).upper() if c.isalnum()) or "SNAPSHOT"
            filename = f"example_{safe_ticker}_{timestamp}.json"
        else:
            filename = f"example_snapshot_{timestamp}.json"

        filepath = dest_dir / filename
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2, default=str)
        return str(filepath)
    except Exception as e:
        print(f"[metrics_dump] skipped snapshot: {e}")
        return None
