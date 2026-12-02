import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "experiments" / "retrieval-it.md"

SECTIONS = [
    "## 1. Scopo e metriche",
    "## 2. Set di dati",
    "### A.",
    "### B.",
    "### C.",
    "### D.",
    "### E.",
    "## 4. Registro degli usi del set cieco",
    "## 5. Stato e prossimi passi",
    "## 6. File e artefatti",
]


def _text():
    return DOC.read_text(encoding="utf-8")


def test_required_sections():
    text = _text()
    for s in SECTIONS:
        assert s in text, s


def test_key_numbers():
    text = _text()
    for n in ("25/47", "39/47", "28/47", "0.880"):
        assert n in text, n


def test_cited_repo_paths_exist():
    text = _text()
    paths = set(re.findall(r"`((?:scripts|tests|docs)/[^`\s]+)`", text))
    assert paths
    for p in paths:
        assert (ROOT / p).exists(), p
