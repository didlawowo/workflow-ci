"""Optional PostgreSQL of a mutation campaign: absent by default, never a cause of a kill."""

import contextlib
import importlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".ci"))
runner = importlib.import_module("mutation_campaign_run")
limits = importlib.import_module("mutation_limits")
launcher = importlib.import_module("mutation_database_mutmut")
policy_environment = importlib.import_module("mutation_environment")


def test_nothing_changes_without_the_variable(monkeypatch):
    monkeypatch.delenv(limits.DATABASE_PORT, raising=False)
    monkeypatch.setattr(limits, "max_children", lambda: 4)
    assert runner.database_environment({"MUTATION_DATABASE_PORT": "5432"}) == {}
    assert runner.database_environment({"MUTATION_POSTGRES_IMAGE": ""}) == {}
    assert limits.bounded_command(["mutmut", "run"])[2:] == ["--max-children", "4"]
    assert "mutation_database" not in limits.bounded_environment({})["PYTEST_ADDOPTS"]


def test_no_database_address_comes_from_the_job():
    inherited = {
        "TEST_DATABASE_URL": "postgresql://user:secret@production/app",
        "MUTATION_DATABASE_PORT": "40001",
        "MUTATION_POSTGRES_IMAGE": "postgres:16-alpine",
    }
    # The shared allowlist still lets no database setting through.
    assert not inherited.keys() & policy_environment.execution_environment(inherited).keys()
    assert runner.database_environment(inherited) == {"MUTATION_DATABASE_PORT": "40001"}


@pytest.mark.parametrize("port", [None, "", "0", "65536", "5432@production", "²"])
def test_a_configured_but_unpublished_database_stops_the_campaign(port):
    environ = {"MUTATION_POSTGRES_IMAGE": "postgres:16-alpine"}
    if port is not None:
        environ["MUTATION_DATABASE_PORT"] = port
    with pytest.raises(SystemExit, match="not published"):
        runner.database_environment(environ)


def test_mutants_sharing_a_database_run_one_at_a_time(monkeypatch):
    monkeypatch.setenv(limits.DATABASE_PORT, "40001")
    monkeypatch.setattr(limits, "max_children", lambda: 4)
    assert limits.bounded_command(["mutmut", "run", "a"]) == ["mutmut", "run", "--max-children", "1", "a"]
    options = limits.bounded_environment({limits.DATABASE_PORT: "40001"})["PYTEST_ADDOPTS"]
    assert options == "-p mutation_memory_guard -p mutation_database"


def run_pytest(directory, environ, *arguments):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *arguments],
        cwd=directory,
        env=limits.bounded_environment(environ),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_an_unreachable_database_is_never_a_killed_mutant(tmp_path):
    """Exit 1 would count as killed, exit 0 as survived."""
    (tmp_path / "test_any.py").write_text("def test_any():\n    assert False\n")
    with socket.socket() as reserved:  # bound but not listening: refused
        reserved.bind(("127.0.0.1", 0))
        environ = {**os.environ, limits.DATABASE_PORT: str(reserved.getsockname()[1])}
        environ.pop("PYTEST_ADDOPTS", None)
        result = run_pytest(tmp_path, environ)
    assert result.returncode == 35, result.stdout + result.stderr


@pytest.fixture
def database():
    """Server that accepts every query; `cut` closes the connections left open."""
    server = socket.create_server(("127.0.0.1", 0))
    connections = []

    def answer(connection):
        try:
            connection.recv(1024)
            connection.sendall(b"R\0\0\0\x08\0\0\0\0Z\0\0\0\x05I")
            while query := connection.recv(1024):
                if b"cut" in query:
                    break
                connection.sendall(b"Z\0\0\0\x05I")
        except OSError:
            return
        if query:
            for opened in connections:
                with contextlib.suppress(OSError):  # already closed
                    opened.shutdown(socket.SHUT_RDWR)

    def serve():
        while True:
            try:
                connection, _ = server.accept()
            except OSError:
                return
            connections.append(connection)
            threading.Thread(target=answer, args=(connection,), daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    yield {**os.environ, "PYTEST_ADDOPTS": "", limits.DATABASE_PORT: str(server.getsockname()[1])}
    server.close()


PLUGIN_CONNECTION = "from mutation_database import _Connection\n"


def test_an_interrupted_database_is_never_a_killed_mutant(tmp_path, database):
    """Even when it answers again before the end of the tests."""
    (tmp_path / "test_any.py").write_text(
        PLUGIN_CONNECTION
        + """
def test_any():
    try:
        _Connection("postgres").execute("cut")
    except OSError:
        pass
    _Connection("postgres").execute("SELECT 1")
    assert False
"""
    )
    result = run_pytest(tmp_path, database)
    assert "1 failed" in result.stdout
    assert result.returncode == 35, result.stdout + result.stderr


def test_an_ordinary_failure_still_kills_the_mutant(tmp_path, database):
    (tmp_path / "test_any.py").write_text("def test_any():\n    assert False\n")
    assert run_pytest(tmp_path, database).returncode == 1


def test_a_kill_counts_only_when_the_tests_pass_without_the_mutation(tmp_path, monkeypatch, database):
    """Each mutant below failed; `unknown` left no record of its tests."""
    state = tmp_path / "state"
    state.mkdir()
    (tmp_path / "test_any.py").write_text(
        "import os\n"
        "open('runs', 'a').write('x')\n"
        "def test_mutation(): assert not os.environ['MUTANT_UNDER_TEST']\n"
        "def test_broken(): assert False\n"
    )
    chosen = {"caught": "test_mutation", "caught_too": "test_mutation", "unrelated": "test_broken"}
    for mutant, name in chosen.items():
        environ = {**database, launcher.STATE: str(state), "MUTANT_UNDER_TEST": mutant}
        assert run_pytest(tmp_path, environ, f"test_any.py::{name}").returncode == 1
    (tmp_path / "mutants").mkdir()
    meta = tmp_path / "mutants/any.py.meta"
    codes = {**dict.fromkeys([*chosen, "unknown"], 1), "survived": 0, "slow": -24}
    meta.write_text(json.dumps({"exit_code_by_key": codes, "durations_by_key": {}}))
    (tmp_path / "runs").unlink()
    monkeypatch.chdir(tmp_path)
    environ = limits.bounded_environment({**database, launcher.STATE: str(state), "MUTANT_UNDER_TEST": ""})
    launcher.confirm(state, environ)
    confirmed = json.loads(meta.read_text())
    assert confirmed["exit_code_by_key"] == {**codes, "unrelated": 35, "unknown": 35}
    assert confirmed["durations_by_key"] == {}
    assert len((tmp_path / "runs").read_text()) == 2  # once for the two mutants with the same tests


def test_a_mutant_does_not_inherit_the_signal_handlers_of_mutmut(tmp_path, database):
    (tmp_path / "early.py").write_text(
        "import signal\n"
        "for name in (signal.SIGTERM, signal.SIGCHLD, signal.SIGINT):\n"
        "    signal.signal(name, lambda *_: None)\n"
    )
    (tmp_path / "test_any.py").write_text(
        "import signal\n"
        "def test_any():\n"
        "    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL\n"
        "    assert signal.getsignal(signal.SIGCHLD) is signal.SIG_DFL\n"
        "    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler\n"
    )
    environ = {**database, "PYTHONPATH": str(tmp_path), "PYTEST_ADDOPTS": "-p early", "MUTANT_UNDER_TEST": "any"}
    result = run_pytest(tmp_path, environ)
    assert result.returncode == 0, result.stdout


def test_selected_tests_run_in_the_order_of_a_normal_run(tmp_path, database):
    (tmp_path / "test_b.py").write_text(
        "import pytest\n@pytest.mark.parametrize('v', ['z', 'a'])\ndef test_two(v): pass\ndef test_one(): pass\n"
    )
    (tmp_path / "test_a.py").write_text("def test_last(): pass\ndef test_other(): pass\n")
    chosen = ["test_b.py::test_one", "test_b.py::test_two[a]", "test_a.py::test_last", "test_b.py::test_two[z]"]
    ran = re.findall(r"^(\S+::\S+) PASSED", run_pytest(tmp_path, database, "-vv", *chosen).stdout, re.M)
    assert ran == ["test_a.py::test_last", "test_b.py::test_two[z]", "test_b.py::test_two[a]", "test_b.py::test_one"]
    assert run_pytest(tmp_path, database, "test_a.py::test_gone").returncode == 4
    # The files follow the order of the first run of the whole suite, when there is one.
    environ = {**database, launcher.STATE: str(tmp_path)}
    for session, files in (("stats", ["test_b.py", "test_a.py"]), ("fail", ["test_a.py"])):
        assert run_pytest(tmp_path, {**environ, "MUTANT_UNDER_TEST": session}, *files).returncode == 0
    output = run_pytest(tmp_path, environ, "-vv", *chosen).stdout
    assert output.index("test_b.py::test_one PASSED") < output.index("test_a.py::test_last PASSED")


@pytest.mark.parametrize("session", ["stats", ""])
def test_a_project_may_select_classes_or_parametrized_functions(tmp_path, database, session):
    (tmp_path / "test_any.py").write_text(
        "import pytest\nclass TestK:\n    def test_in(self): pass\nclass TestKept:\n    def test_out(self): pass\n"
        "@pytest.mark.parametrize('v', ['a::b', 'c'])\ndef test_two(v): pass\ndef test_two_out(): pass\n"
    )
    chosen = ["test_any.py::TestK", "test_any.py::test_two"]
    result = run_pytest(tmp_path, {**database, "MUTANT_UNDER_TEST": session}, *chosen)
    assert result.returncode == 0 and "3 passed" in result.stdout, result.stdout


def test_a_pytest_run_inside_a_test_leaves_the_database_to_the_session(tmp_path, database):
    (tmp_path / "test_any.py").write_text(
        PLUGIN_CONNECTION
        + """
import os
import pytest

def test_any():
    address = os.environ["TEST_DATABASE_URL"]
    assert pytest.main(["--co", "-q", __file__]) == 0
    assert os.environ["TEST_DATABASE_URL"] == address
"""
    )
    result = run_pytest(tmp_path, database)
    assert result.returncode == 0, result.stdout


def test_the_address_is_known_before_the_first_conftest_and_new_each_time(tmp_path, database):
    (tmp_path / "conftest.py").write_text(
        "import os\nprint(os.environ['TEST_DATABASE_URL'], file=open('addresses', 'a'))\n"
    )
    (tmp_path / "test_any.py").write_text("def test_any():\n    pass\n")
    for _ in range(2):
        assert run_pytest(tmp_path, database).returncode == 0
    first, second = (tmp_path / "addresses").read_text().splitlines()
    port = database[limits.DATABASE_PORT]
    assert re.fullmatch(rf"postgresql://ci_\w+:postgres@127\.0\.0\.1:{port}/ci_test", first)
    assert first != second


def test_mutants_with_inherited_connections_are_refused(tmp_path, database):
    (tmp_path / "mutmut").mkdir()
    (tmp_path / "mutmut/__init__.py").write_text("")
    (tmp_path / "mutmut/configuration.py").write_text(
        "from types import SimpleNamespace\n"
        "def config():\n"
        "    return SimpleNamespace(process_isolation='fork', forkserver_warmup='collect')\n"
    )
    (tmp_path / "early.py").write_text("import mutmut.configuration\n")
    (tmp_path / "test_any.py").write_text("def test_any():\n    assert False\n")
    environ = {**database, "PYTHONPATH": str(tmp_path), "PYTEST_ADDOPTS": "-p early"}
    result = run_pytest(tmp_path, environ)
    assert result.returncode == 35, result.stdout + result.stderr
    assert "inherited connections" in result.stdout + result.stderr


def test_the_service_depends_on_the_repository_variable_only():
    jobs = yaml.safe_load((ROOT / ".github/workflows/mutation-campaign.yml").read_text())["jobs"]
    assert [name for name, job in jobs.items() if "services" in job] == ["shard"]
    assert jobs["shard"]["services"]["postgres"]["image"] == "${{ vars.MUTATION_POSTGRES_IMAGE }}"


@pytest.mark.parametrize(
    "workflow",
    [
        ".github/workflows/mutation-campaign.yml",
        ".github/workflows/mutation-delegation-selftest.yml",
        ".forgejo/workflows/python-postgres.yaml",
    ],
)
def test_an_init_process_shields_the_server_from_orphan_health_probes(workflow):
    jobs = yaml.safe_load((ROOT / workflow).read_text())["jobs"]
    options = [job["services"]["postgres"]["options"].split() for job in jobs.values() if "services" in job]
    assert options and all("--init" in option for option in options)


@pytest.mark.parametrize(
    "workflow, job", [("mutation-campaign", "shard"), ("mutation-delegation-selftest", "database-central-runner")]
)
def test_campaign_database_lives_in_bounded_memory(workflow, job):
    jobs = yaml.safe_load((ROOT / f".github/workflows/{workflow}.yml").read_text())["jobs"]
    service = jobs[job]["services"]["postgres"]
    assert f"--tmpfs {service['env']['PGDATA']}:size=1g" in " ".join(service["options"].split())
