"""Real campaign shard against a real, disposable PostgreSQL.

Needs MUTATION_POSTGRES_IMAGE (any value) and MUTATION_DATABASE_PORT, a server on
127.0.0.1 accepting `postgres` without a password. EVERYTHING ON THIS SERVER IS
ERASED. The consumer below fails its own second session unless every session
starts on a server in its initial state, with its own connections and out of reach
of the processes left by the others. The mutants nothing checks must then survive.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile

CENTRAL = Path(__file__).resolve().parents[1]
PROJECT = """[project]
name = "database-mutation-smoke"
version = "0.0.1"
requires-python = ">=3.12"
dependencies = ["psycopg[binary,pool]>=3.2"]
[dependency-groups]
dev = ["pytest>=8"]
[tool.uv]
package = false
[tool.mutmut]
source_paths = ["src/"]
pytest_add_cli_args_test_selection = ["tests/"]
"""
SOURCE = """def save(connection, value):
    connection.execute("insert into kept(value) values (%s)", (value + 1,))
    connection.commit()


def unchecked(connection):
    connection.execute("SELECT 1")
    return 1
"""
TESTS = """import multiprocessing
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from psycopg_pool import ConnectionPool
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from store import save, unchecked

URL = os.environ.get("TEST_DATABASE_URL")
# Opened at import, like the pool of many applications: an inherited one is dead.
POOL = ConnectionPool(URL, min_size=1, timeout=5, check=ConnectionPool.check_connection) if URL else None


@pytest.fixture(scope="module")
def connection():
    if not URL:
        pytest.skip("no test database")
    with POOL.connection() as opened:
        # Never undone: each line fails in a second session on the same server.
        opened.autocommit = True
        opened.execute("CREATE TABLE kept(value integer)")
        opened.execute("CREATE ROLE leaked")
        opened.execute("CREATE DATABASE leaked OWNER leaked")
        with psycopg.connect(URL.replace("/ci_test", "/template1")) as template:
            template.execute("CREATE TABLE leaked()")
        assert opened.execute("SHOW work_mem").fetchone() == ("4MB",)
        opened.execute("ALTER SYSTEM SET work_mem = '5MB'")
        opened.execute("SELECT pg_reload_conf()")
        opened.execute("ALTER ROLE ALL SET work_mem = '6MB'")
        opened.execute("SELECT pg_create_physical_replication_slot('leaked', true)")
        opened.execute("SELECT pg_replication_origin_create('leaked')")
        yield opened
    # Outlives the session and empties the table of any session it can reach.
    subprocess.Popen([sys.executable, str(Path(__file__).with_name("outlive.py")), URL], start_new_session=True)


def stored(connection, value):
    time.sleep(0.3)  # time for a process of an earlier session to act
    return connection.execute("SELECT count(*) FROM kept WHERE value = %s", (value,)).fetchone()[0]


def test_save(connection):
    save(connection, 1)
    # A pytest started by a test keeps the database of the test, and leaves it usable.
    assert pytest.main(["--co", "-q", __file__]) == 0
    command = [sys.executable, "-m", "pytest", "--co", "-q", __file__]
    subprocess.run(command, check=True, preexec_fn=lambda: None)
    assert stored(connection, 2) == 1


def test_unchecked(connection):
    connection.execute("INSERT INTO kept VALUES (7)")
    unchecked(connection)
    assert stored(connection, 7) == 1


def test_unchecked_after_the_other(connection):
    # Only passes in the order of the file.
    unchecked(connection)
    # Stopping a child works as outside Mutmut.
    child = multiprocessing.get_context("fork").Process(target=time.sleep, args=(20,))
    child.start()
    child.terminate()
    child.join()
    assert child.exitcode == -signal.SIGTERM
    assert stored(connection, 7) == 1
"""
OUTLIVE = """import sys
import time

import psycopg

end = time.monotonic() + 20
while time.monotonic() < end:
    try:
        with psycopg.connect(sys.argv[1], autocommit=True) as connection:
            while time.monotonic() < end:
                connection.execute("DELETE FROM kept")
                time.sleep(0.01)
    except psycopg.Error:
        time.sleep(0.05)
"""


def git(repo, *arguments):
    return subprocess.run(["git", *arguments], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def campaign(root, mode, plan, output, environ):
    command = ["uv", "run", "--no-project", "--python", "3.12", "python"]
    command += [str(CENTRAL / ".ci/mutation_campaign_run.py"), mode, "--root", str(root)]
    command += ["--plan", str(plan), "--output", str(output), "--shards", "1"]
    subprocess.run(command, env=environ, check=True)
    return json.loads(output.read_text(encoding="utf-8"))


def main():
    with tempfile.TemporaryDirectory(prefix="mutation-database-") as scratch:
        root = Path(scratch).resolve()
        repo = root / "pr"
        (repo / "src").mkdir(parents=True)
        (repo / "tests").mkdir()
        (root / ".policy").mkdir()
        (root / ".workflow-ci").symlink_to(CENTRAL)
        (repo / "pyproject.toml").write_text(PROJECT)
        (repo / "src/store.py").write_text("")
        (repo / "tests/test_store.py").write_text(TESTS)
        (repo / "tests/outlive.py").write_text(OUTLIVE)
        subprocess.run(["uv", "lock", "-q", "--python", "3.12"], cwd=repo, check=True)
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "ci@example.test")
        git(repo, "config", "user.name", "Mutation self-test")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "base")
        base = git(repo, "rev-parse", "HEAD")
        (repo / "src/store.py").write_text(SOURCE)
        git(repo, "commit", "-qam", "head")
        environ = {**os.environ, "MUTATION_BASE_SHA": base, "MUTATION_HEAD_SHA": git(repo, "rev-parse", "HEAD")}
        environ["MUTATION_DEPTH"] = "high"
        environ.pop("VIRTUAL_ENV", None)

        plan = root / "plan.json"
        campaign(root, "plan", plan, plan, environ)
        mutants = campaign(root, "shard", plan, root / "fragment.json", environ)["mutants"]
        verdicts = {name: item["status"] for name, item in mutants.items()}
        saved = {status for name, status in verdicts.items() if ".x_save__" in name}
        assert saved == {"killed"}, verdicts
        # Mutants no test checks still survive: the database kills nothing by itself.
        unchecked = sorted(status for name, status in verdicts.items() if ".x_unchecked__" in name)
        assert unchecked == ["killed", "killed", "survived", "survived"], verdicts
        print("Database campaign smoke passed:", verdicts)


if __name__ == "__main__":
    main()
