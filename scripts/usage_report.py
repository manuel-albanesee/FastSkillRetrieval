"""Print the usage report of a study from local telemetry exports and paired observations.

Usage: python scripts/usage_report.py --telemetry metrics.jsonl --observations obs.json
The observations file is {"observations": [{task, family, language, arm, repetition,
run_id, success, telemetry_complete}]}. No client is started and nothing is sent.
"""

import argparse
import hashlib
import json
from pathlib import Path

from fastskillretrieval.usage_telemetry import balance, parse_telemetry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--telemetry", required=True, nargs="+", type=Path)
    parser.add_argument("--observations", required=True, type=Path)
    args = parser.parse_args(argv)
    texts = [path.read_text(encoding="utf-8") for path in args.telemetry]
    runs = parse_telemetry(*texts)
    raw = args.observations.read_bytes()
    result = {
        "inputs_sha256": [hashlib.sha256(t.encode()).hexdigest() for t in texts],
        "observations_sha256": hashlib.sha256(raw).hexdigest(),
        "runs": runs,
        "balance": balance(json.loads(raw)["observations"], runs),
    }
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
