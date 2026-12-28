"""Pytest plugin loaded by a campaign that has a disposable PostgreSQL.

A mutant failed by anything but its own change would wrongly count as killed.
Every pytest session, hence every mutant, therefore starts on a server put back
to its initial state: no database, role or server setting of an earlier session
is left. It also gets its own role. A process that outlived an earlier mutant
only knows a role that no longer exists, and cannot connect again.

For the same reason, a session whose database cannot be prepared, or was
interrupted before the tests failed, exits with Mutmut's "suspicious" code:
every central gate reads it as not killed. The other failures are recorded, and
`mutation_database_mutmut.py` confirms them once all the mutants ran.

The few protocol messages needed are spoken here, because the plugin runs in the
environment of the consumer, whose PostgreSQL driver is unknown.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePath
import secrets
import signal
import socket
import struct
import sys

import pytest

SUSPICIOUS = 35
URL = "TEST_DATABASE_URL"
_READY = "MUTATION_DATABASE_READY"
_TIMEOUT_SECONDS = 60
# Mutmut sessions that receive the selection of the project, not a list of tests.
_WHOLE_SUITE = ("list_all_tests", "stats", "fail")
_ROLES = "SELECT format('%I', rolname) FROM pg_roles WHERE rolname <> 'postgres' AND rolname !~ '^pg_'"
_DATABASES = "SELECT format('%I', datname) FROM pg_database WHERE datname NOT IN ('template0', 'template1')"
_OVERRIDES = "SELECT name FROM pg_settings WHERE sourcefile LIKE '%postgresql.auto.conf'"
_DISCONNECT_OTHERS = (
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
    " WHERE pid <> pg_backend_pid() AND backend_type IN ('client backend', 'walsender')"
)
_DROP_SLOTS = "SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots"
_DROP_ORIGINS = "SELECT pg_replication_origin_drop(roname) FROM pg_replication_origin"
# Unlike ALTER DATABASE, also accepted for a database whose removal was interrupted.
_UNPROTECT = "UPDATE pg_database SET datistemplate = false WHERE datname <> 'template0'"
_CREATE_TEMPLATE1 = "CREATE DATABASE template1 TEMPLATE template0 IS_TEMPLATE true"


class _Connection:
    """Administration connection: simple queries, first column of the rows."""

    def __init__(self, database: str) -> None:
        port = int(os.environ["MUTATION_DATABASE_PORT"])
        self._socket = socket.create_connection(("127.0.0.1", port), timeout=_TIMEOUT_SECONDS)
        startup = f"user\0postgres\0database\0{database}\0\0".encode()
        # 3.0 is the protocol version, sent as two 16-bit integers.
        self._socket.sendall(struct.pack("!ihh", len(startup) + 8, 3, 0) + startup)
        self._until_ready()

    def close(self) -> None:
        self._socket.close()

    def execute(self, statement: str) -> list[str]:
        query = statement.encode() + b"\0"
        self._socket.sendall(struct.pack("!ci", b"Q", len(query) + 4) + query)
        return self._until_ready()

    def _receive(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            chunk = self._socket.recv(size - len(data))
            if not chunk:
                raise OSError("connection closed by the test database")
            data += chunk
        return data

    def _until_ready(self) -> list[str]:
        """Read messages until the server waits for a query, or raise its error."""
        error = None
        rows = []
        while True:
            kind, length = struct.unpack("!ci", self._receive(5))
            payload = self._receive(length - 4)
            if kind == b"D":  # column count, then size and value of each column
                size = struct.unpack("!i", payload[2:6])[0]
                rows.append(payload[6 : 6 + size].decode())
            elif kind == b"E":
                fields = {field[:1]: field[1:] for field in payload.split(b"\0")}
                error = fields.get(b"M", b"unknown error").decode("utf-8", "replace")
                if fields.get(b"S") == b"FATAL":
                    raise OSError(error)
            elif kind == b"R" and payload[:4] != b"\0\0\0\0":
                raise OSError("the test database asks for a password")
            elif kind == b"Z":
                if error is not None:
                    raise OSError(error)
                return rows


def _reset_server(role: str) -> _Connection:
    """Put the server back to its initial state, return the connection to keep.

    A database cannot be dropped from inside: `postgres` is replaced from
    `template1`, then `template1` from the new `postgres`."""
    try:
        admin = _Connection("template1")
    except OSError:
        # An earlier reset was killed between the two statements that replace it.
        repair = _Connection("postgres")
        try:
            repair.execute(_UNPROTECT)
            repair.execute("DROP DATABASE IF EXISTS template1 WITH (FORCE)")
            repair.execute(_CREATE_TEMPLATE1)
        finally:
            repair.close()
        admin = _Connection("template1")
    try:
        # No new connection first, then no connection left, then no data left.
        for name in admin.execute(_ROLES):
            admin.execute(f"ALTER ROLE {name} NOLOGIN")
        admin.execute(_DISCONNECT_OTHERS)
        admin.execute(_DROP_SLOTS)
        admin.execute(_UNPROTECT)
        for name in admin.execute(_DATABASES):
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
        admin.execute("ALTER SYSTEM RESET ALL")
        admin.execute("SELECT pg_reload_conf()")
        admin.execute("CREATE DATABASE postgres TEMPLATE template0")
    finally:
        admin.close()
    kept = _Connection("postgres")
    try:
        if overrides := kept.execute(_OVERRIDES):
            raise OSError(f"server settings still changed: {', '.join(overrides)}")
        kept.execute(_UNPROTECT)
        kept.execute("DROP DATABASE template1 WITH (FORCE)")
        kept.execute(_CREATE_TEMPLATE1)
        for name in kept.execute(_ROLES):
            kept.execute(f"DROP OWNED BY {name}")
            kept.execute(f"DROP ROLE {name}")
        kept.execute(_DROP_ORIGINS)
        kept.execute("ALTER ROLE postgres RESET ALL")
        kept.execute("ALTER ROLE ALL RESET ALL")
        kept.execute(f"CREATE ROLE {role} SUPERUSER LOGIN")
        kept.execute(f"CREATE DATABASE ci_test OWNER {role}")
    except BaseException:
        kept.close()
        raise
    return kept


def _check_isolation() -> None:
    """Refuse a Mutmut whose mutants inherit connections of their parent.

    The reset closes them, and tests that work without the mutation would fail.
    """
    configuration = sys.modules.get("mutmut.configuration")
    if configuration is None:
        return
    config = configuration.config()
    if (config.process_isolation, config.forkserver_warmup) != ("forkserver", "none"):
        raise OSError("Mutmut must start each mutant without inherited connections")


class _Session:
    """The session that owns the database; empty in a process it started."""

    config: pytest.Config | None = None
    kept: _Connection | None = None
    owner = 0
    error: str | None = None
    selected: frozenset[str] = frozenset()
    # Read before the tests, which may change them.
    mutant = ""
    path: list[str] = []
    state: Path | None = None

    @classmethod
    def owned_by(cls, config: pytest.Config) -> bool:
        # A test may run pytest in this process, or fork it.
        return cls.config is config and cls.owner == os.getpid()


def _restore_signals() -> None:
    """Drop the handlers a mutant inherits from the Mutmut process that forks it.

    A child process forked by a test would run them: stopping it would not work,
    and the test would fail whatever the mutation does."""
    signal.set_wakeup_fd(-1)
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.default_int_handler)


def _prepare(config: pytest.Config) -> None:
    # A pytest started by a test, or a worker of a distributed run, inherits the
    # mark and keeps the database of the session that started it.
    if os.environ.get(_READY):
        return
    _Session.config, _Session.owner = config, os.getpid()
    # Set by Mutmut; empty or absent when the original code runs.
    _Session.mutant = os.environ.get("MUTANT_UNDER_TEST", "")
    _Session.path = [entry or os.getcwd() for entry in sys.path]
    state = os.environ.get("MUTATION_DATABASE_STATE")
    _Session.state = Path(state) if state else None
    if _Session.mutant:
        _restore_signals()
    role = f"ci_{secrets.token_hex(8)}"
    try:
        _check_isolation()
        _Session.kept = _reset_server(role)
    except OSError as error:
        # Pytest only turns an exit into a status once it is configured.
        _Session.error = str(error)
        os.environ.pop(URL, None)
        return
    port = os.environ["MUTATION_DATABASE_PORT"]
    os.environ[URL] = f"postgresql://{role}:postgres@127.0.0.1:{port}/ci_test"
    os.environ[_READY] = "1"


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_load_initial_conftests(early_config):
    # Before any conftest.py, which may read the address when it is imported, and
    # as a wrapper before the plugins of the consumer, such as pytest-env.
    _prepare(early_config)
    yield


def _file(nodeid: str) -> str:
    return nodeid.split("::", 1)[0]


def _names(nodeid: str) -> set[str]:
    """What selects this test: its identifier, its function without parameters, its classes."""
    file, _, test = nodeid.partition("::")
    parts = test.partition("[")[0].split("::")
    return {nodeid, *("::".join([file, *parts[:end]]) for end in range(1, len(parts) + 1))}


def _normal_order() -> list[str]:
    """Files in the order of the first run of the whole suite, by this campaign."""
    order = _Session.state and _Session.state / "order.json"
    return json.loads(order.read_text(encoding="utf-8")) if order and order.is_file() else []


def pytest_configure(config):
    if not _Session.owned_by(config):
        return
    if _Session.error is not None:
        pytest.exit(f"Test database not prepared: {_Session.error}", returncode=SUSPICIOUS)
    # Mutmut passes the tests one by one, in an order that changes. Those sharing
    # a table need the order of a normal run: collect the files, then filter.
    listed = config.args and all("::" in argument for argument in config.args)
    if listed and _Session.mutant not in _WHOLE_SUITE:
        _Session.selected = frozenset(config.args)
        rank = {file: position for position, file in enumerate(_normal_order())}
        files = {_file(argument) for argument in config.args}
        config.args = sorted(files, key=lambda file: (rank.get(file, len(rank)), PurePath(file).parts))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    if not _Session.owned_by(config) or not _Session.selected:
        return
    found = [(item, _names(item.nodeid) & _Session.selected) for item in items]
    items[:] = [item for item, names in found if names]
    if missing := _Session.selected.difference(*(names for _, names in found)):
        raise pytest.UsageError(f"not found: {min(missing)}")


def pytest_collection_finish(session):
    if not _Session.owned_by(session.config) or not _Session.state or _Session.mutant not in _WHOLE_SUITE:
        return
    # The first one only: the "fail" session may stop before it collected everything.
    order = _Session.state / "order.json"
    if not order.exists():
        files = list(dict.fromkeys(_file(item.nodeid) for item in session.items))
        order.write_text(json.dumps(files), encoding="utf-8")


def _record_failure(config: pytest.Config) -> None:
    """Describe the session once for all the mutants that select the same tests."""
    arguments = [str(argument) for argument in config.invocation_params.args]
    # The selected tests come in an order that changes, and are sorted again.
    options = [argument for argument in arguments if argument not in _Session.selected]
    session = {
        "folder": str(config.invocation_params.dir),
        "path": _Session.path,
        "arguments": [*options, *sorted(_Session.selected)],
    }
    content = json.dumps(session)
    name = f"{hashlib.sha256(content.encode()).hexdigest()}.json"
    (_Session.state / name).write_text(content, encoding="utf-8")
    mutant = hashlib.sha256(_Session.mutant.encode()).hexdigest()
    (_Session.state / f"{mutant}.failure").write_text(name, encoding="utf-8")


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session):
    if session.exitstatus != 1 or _Session.kept is None or not _Session.owned_by(session.config):
        return
    try:
        # Open since before the tests: a server that stopped, even briefly, or a
        # network cut has closed it.
        _Session.kept.execute("SELECT 1")
    except OSError:
        session.exitstatus = SUSPICIOUS
        return
    if _Session.mutant and _Session.state:
        _record_failure(session.config)


def pytest_unconfigure(config):
    if _Session.kept is not None and _Session.owned_by(config):
        _Session.kept.close()
        _Session.kept = None
        os.environ.pop(_READY, None)
        os.environ.pop(URL, None)
