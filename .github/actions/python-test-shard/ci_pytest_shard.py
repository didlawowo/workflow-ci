"""pytest plugin: run one shard of the suite in CI.

Loaded only by the python-test-shard action (`-p ci_pytest_shard` through
PYTEST_ADDOPTS). With `CI_TEST_SHARD=<i>/<n>`, every shard collects the whole
suite, then keeps the test files whose rank in the sorted list of collected
files equals i-1 modulo n. The split starts from pytest's own collection, so a
collected file belongs to exactly one shard.

The shard writes to `CI_TEST_SHARD_MANIFEST` the full list of collected files
and its own; the merge step checks that every shard saw the same suite and
that their union covers it with no gap and no duplicate.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


def parse_shard(value: str) -> tuple[int, int]:
    """`"2/3"` -> `(2, 3)`; rejects any shard outside 1..n."""
    index_text, _, count_text = value.partition("/")
    index, count = int(index_text), int(count_text)
    if count < 1 or not 1 <= index <= count:
        raise pytest.UsageError(f"invalid CI_TEST_SHARD: {value!r}")
    return index, count


def shard_files(files: list[str], index: int, count: int) -> list[str]:
    """Files of shard `index` (1..count): sorted rank modulo `count`."""
    ordered = sorted(set(files))
    return [path for rank, path in enumerate(ordered) if rank % count == index - 1]


def _file_of(item: pytest.Item) -> str:
    return item.nodeid.split("::", 1)[0]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    value = os.environ.get("CI_TEST_SHARD", "")
    if not value:
        return
    index, count = parse_shard(value)
    all_files = sorted({_file_of(item) for item in items})
    selected = set(shard_files(all_files, index, count))
    kept = [item for item in items if _file_of(item) in selected]
    dropped = [item for item in items if _file_of(item) not in selected]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = kept
    config._ci_empty_partition = bool(all_files) and not selected

    manifest = os.environ.get("CI_TEST_SHARD_MANIFEST", "")
    # Under xdist every worker collects the same suite: only one writes.
    if manifest and os.environ.get("PYTEST_XDIST_WORKER", "gw0") == "gw0":
        Path(manifest).write_text(
            json.dumps(
                {
                    "root": str(Path.cwd().resolve()),
                    "nodeids": sorted(item.nodeid for item in kept + dropped),
                    "shard": index,
                    "count": count,
                    "all": all_files,
                    "selected": sorted(selected),
                    "items": len(kept),
                },
                indent=1,
            ),
            encoding="utf-8",
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # Only an intentionally empty partition of a nonempty collection can pass.
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and getattr(
        session.config, "_ci_empty_partition", False
    ):
        session.exitstatus = pytest.ExitCode.OK
