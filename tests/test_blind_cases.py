import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLIND = ROOT / "scripts" / "hook_eval_cases_it_blind.json"
OLD = ROOT / "scripts" / "hook_eval_cases_it.json"


def _cases(path):
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def test_blind_cases_structure():
    cases = _cases(BLIND)
    seen = set()
    old = {c["prompt"].strip().lower() for c in _cases(OLD)} if OLD.exists() else set()
    for c in cases:
        assert c["split"] == "holdout"
        assert isinstance(c["expect"], list)
        assert all(isinstance(n, str) and n for n in c["expect"])
        p = c["prompt"].strip().lower()
        assert p, "empty prompt"
        assert p not in seen, f"duplicate: {p}"
        assert p not in old, f"duplicate of existing set: {p}"
        seen.add(p)
    pos = sum(1 for c in cases if c["expect"])
    assert pos >= 40
    assert len(cases) - pos >= 30
