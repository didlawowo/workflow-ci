"""Contract checks for the optional pytest matrix."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ACTIONS = Path(__file__).resolve().parents[1] / ".github/actions"
PLUGIN = ACTIONS / "python-test-shard"
CHECKER = ACTIONS / "merge-python-test-shards/check_test_shards.py"


def test_reject_incomplete_or_different_shard_evidence():
    check = runpy.run_path(str(CHECKER))["check"]
    files = ["a.py", "b.py"]
    common = dict(all=files, count=2, items=1, nodeids=["a.py::a", "b.py::b"])
    first = dict(common, shard=1, selected=["a.py"])
    second = dict(common, shard=2, selected=["b.py"])
    check(2, [first, second])
    for change in (
        dict(items=0),
        dict(selected=["a.py"]),
        dict(shard=1),
        dict(nodeids=["b.py::c"]),
        dict(count=3),
    ):
        with pytest.raises(ValueError):
            check(2, [first, second | change])


def test_merge_multiple_workspaces_and_empty_partition(tmp_path):
    pytest.importorskip("pytest_cov")
    from coverage import CoverageData

    reports = tmp_path / "results"
    reports.mkdir()
    for i in range(1, 4):
        root = tmp_path / str(i)
        root.mkdir()
        (root / "app.py").write_text("def f(x):\n    if x: return 1\n    return 0\n")
        for value in (0, 1):
            (root / f"test_{value}.py").write_text(
                f"import app\ndef test_f(): assert app.f({value}) == {value}\n"
            )
        env = dict(
            os.environ,
            CI_TEST_SHARD=f"{i}/3",
            PYTHONPATH=str(PLUGIN),
            CI_TEST_SHARD_MANIFEST=str(reports / f"manifest-{i}.json"),
            COVERAGE_FILE=str(reports / f"coverage-data-{i}"),
            PYTEST_ADDOPTS="-p ci_pytest_shard",
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--cov=app",
                f"--junitxml={reports}/pytest-report-{i}.xml",
            ],
            cwd=root,
            env=env,
            check=True,
        )
    command = [sys.executable, str(CHECKER), "3", str(reports)]
    subprocess.run(command, cwd=root, check=True)
    data = CoverageData(basename=str(root / ".coverage"))
    data.read()
    assert set(data.lines(str(root / "app.py"))) == {1, 2, 3}
    (reports / "pytest-report-1.xml").write_text('<testsuite tests="0"/>')
    assert subprocess.run(command, cwd=root).returncode != 0
    (reports / "manifest-2.json").write_text(json.dumps({}))
    result = subprocess.run(command, cwd=root, text=True, capture_output=True)
    assert result.returncode != 0 and "::error::" in result.stdout
