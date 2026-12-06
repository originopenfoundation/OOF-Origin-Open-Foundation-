#!/usr/bin/env python3
"""Record a successful live verification for one public dataset revision.

The workflow calls this only after verify_global_interest_publication.py succeeds.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data" / "oof-global-interest-heat-map.json"
OUTPUT = ROOT / "data" / "oof-global-interest-publication.json"


def status_for(dataset: dict, verified_at: datetime) -> dict:
    revision = dataset.get("dataRevision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ValueError("A valid dataset revision is required")
    if verified_at.tzinfo is None:
        raise ValueError("Verification time must include a time zone")
    keys = ("windowStart", "windowEnd", "generatedAt", "lastSuccessfulCloudflareRetrievalAt")
    if any(not isinstance(dataset.get(key), str) or not dataset[key] for key in keys):
        raise ValueError("Dataset window and timestamps are required")
    return {"dataRevision": revision, **{key: dataset[key] for key in keys}, "verifiedAt": verified_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}


def main() -> None:
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    status = status_for(dataset, datetime.now(timezone.utc))
    OUTPUT.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
