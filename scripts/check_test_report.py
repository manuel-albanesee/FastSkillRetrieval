"""Reject a JUnit XML report that is empty, failing or has unexpected skips."""

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MESSAGE_LINES = 15


def reason(failure: ET.Element) -> list[str]:
    """The first lines of what the report says about a failure, marked so CI shows them as text."""
    text = (failure.get("message") or failure.text or "").strip()
    return [f"    | {line}" for line in text.splitlines()[:MESSAGE_LINES]]


def problems(root: ET.Element, allowed: list[str], required: list[str]) -> list[str]:
    result = []
    executed = []
    skipped = []
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}.{case.get('name', '')}"
        if case.find("skipped") is not None:
            skipped.append(name)
            if not any(part in name for part in allowed):
                result.append(f"unexpected skip: {name}")
            continue
        executed.append(name)
        failures = case.findall("failure") + case.findall("error")
        if failures:
            result.append(f"failed: {name}")
            result.extend(reason(failures[0]))
    if not executed:
        result.append("no test was executed")
    # A collection error can be reported on the suite without any testcase child.
    for suite in root.iter("testsuite"):
        if int(suite.get("errors", 0) or 0) or int(suite.get("failures", 0) or 0):
            if not any(line.startswith("failed:") for line in result):
                result.append(f"suite reports errors or failures: {suite.get('name', '')}")
    for part in required:
        if not any(part in name for name in executed) or any(part in name for name in skipped):
            result.append(f"required test not executed: {part}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--allow-skip", action="append", default=[], metavar="SUBSTRING")
    parser.add_argument("--require", action="append", default=[], metavar="SUBSTRING")
    args = parser.parse_args(argv)
    # A Windows runner prints in cp1252: a message with other characters must not stop the gate.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(errors="backslashreplace")
    try:
        root = ET.parse(args.report).getroot()
    except (OSError, ET.ParseError) as error:
        print(f"cannot read report: {error}")
        return 1
    found = problems(root, args.allow_skip, args.require)
    for line in found:
        print(line)
    print(f"{args.report}: {'FAIL' if found else 'ok'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
