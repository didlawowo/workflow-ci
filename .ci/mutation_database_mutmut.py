"""Run Mutmut for a campaign with a database, on the planned sources only.

Two things differ from `mutation_scoped_mutmut.py`, which it completes. The
consumer configuration stays untouched, and Mutmut has no option for either.

- Nothing is shared between mutants. By default Mutmut forks each mutant from a
  process that already ran the tests: connections opened there are inherited, and
  closed when the database is reset for the mutant. Its tests would then fail
  whatever the mutation does. Here each mutant imports the project itself.
- A failure is confirmed. No reset covers everything a test can leave, and Mutmut
  runs a different part of the tests for each mutant. Once all the mutants ran,
  the tests that failed run again without a mutation, in a new process and on a
  server reset the same way: once for all the mutants that selected the same tests.
  If they do not pass, Mutmut's "suspicious" status replaces "killed".
"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SUSPICIOUS = 35
STATE = "MUTATION_DATABASE_STATE"


def isolate() -> None:
    from mutmut import configuration

    load = configuration._load_config

    def isolated_config():
        config = load()
        config.process_isolation = configuration.ProcessIsolation.FORKSERVER
        config.forkserver_warmup = configuration.ForkServerWarmup.NONE
        return config

    configuration._load_config = isolated_config


def replay(selection: Path) -> None:
    """Run a recorded pytest session; the arguments may not fit a command line."""
    import pytest

    recorded = json.loads(selection.read_text(encoding="utf-8"))
    sys.path[:] = recorded["path"]
    raise SystemExit(pytest.main(recorded["arguments"]))


def _passes(selection: Path, environ: dict[str, str]) -> bool:
    folder = json.loads(selection.read_text(encoding="utf-8"))["folder"]
    command = [sys.executable, __file__, "--replay", str(selection)]
    # A file, not a pipe: a process left by a test would keep the pipe open.
    with tempfile.TemporaryFile() as output:
        code = subprocess.run(command, cwd=folder, env=environ, stdout=output, stderr=output, check=False).returncode
        if code:
            output.seek(0)
            print(output.read()[-4000:].decode("utf-8", "replace"))
            print(f"These tests also fail without a mutation (exit {code}): the mutants they stopped are suspicious")
    return code == 0


def confirm(state: Path, environ: dict[str, str]) -> None:
    """Keep "killed" only for the mutants whose tests pass without the mutation."""
    passed: dict[str, bool] = {}
    for path in Path("mutants").rglob("*.meta"):
        meta = json.loads(path.read_text(encoding="utf-8"))
        codes = meta["exit_code_by_key"]
        for mutant, code in codes.items():
            if code != 1:
                continue
            # Written by the pytest plugin; absent when the session did not end.
            failure = state / f"{hashlib.sha256(mutant.encode()).hexdigest()}.failure"
            name = failure.read_text(encoding="utf-8") if failure.is_file() else ""
            if name and name not in passed:
                passed[name] = _passes(state / name, environ)
            if not passed.get(name):
                codes[mutant] = SUSPICIOUS
        path.write_text(json.dumps(meta, indent=4), encoding="utf-8")


def main() -> None:
    from mutation_scoped_mutmut import restrict

    separator = sys.argv.index("--")
    restrict(sys.argv[1:separator])
    isolate()
    sys.argv = ["mutmut", *sys.argv[separator + 1 :]]
    # The `mutmut` console script never exposes this directory to consumer tests.
    del sys.path[0]
    from mutmut.__main__ import cli

    with tempfile.TemporaryDirectory(prefix="mutation-database-") as state:
        os.environ[STATE] = state
        environ = {**os.environ, "MUTANT_UNDER_TEST": ""}
        try:
            cli()
        except SystemExit as stop:
            if stop.code:
                raise
        confirm(Path(state), environ)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--replay"]:
        replay(Path(sys.argv[2]))
    main()
