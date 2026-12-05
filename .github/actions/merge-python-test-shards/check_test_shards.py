"""Check that the Python test shards cover the whole suite.

Usage: python3 check_test_shards.py <shard-count> <manifest>...

Fails when a manifest is missing, when the shards did not collect the same
suite, or when the union of their files differs from the suite (gap or
duplicate).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def check(expected_count: int, manifests: list[dict[str, object]]) -> list[str]:
    errors: list[str] = []
    shards = sorted(int(str(m["shard"])) for m in manifests)
    if shards != list(range(1, expected_count + 1)):
        errors.append(f"received shards {shards}, expected 1..{expected_count}")
    suites = {tuple(m["all"]) for m in manifests}  # type: ignore[arg-type]
    if len(suites) != 1:
        errors.append("shards did not collect the same suite")
        return errors
    full = list(suites.pop())
    if not full:
        errors.append("empty suite")
    seen: list[str] = []
    for manifest in manifests:
        seen.extend(manifest["selected"])  # type: ignore[arg-type]
    if sorted(seen) != sorted(full):
        missing = sorted(set(full) - set(seen))
        duplicated = sorted({path for path in seen if seen.count(path) > 1})
        errors.append(f"incomplete split: missing {missing}, duplicated {duplicated}")
    return errors


def main(argv: list[str]) -> int:
    expected_count = int(argv[1])
    manifests = [json.loads(Path(path).read_text(encoding="utf-8")) for path in argv[2:]]
    errors = check(expected_count, manifests)
    for error in errors:
        print(f"::error::{error}")
    if errors:
        return 1
    files = len(manifests[0]["all"])
    items = sum(int(m["items"]) for m in manifests)
    print(f"Suite covered: {files} files, {items} tests in {expected_count} shards.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
