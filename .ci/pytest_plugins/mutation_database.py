"""Pytest plugin loaded by a campaign that has a disposable PostgreSQL.

A mutant failed by anything but its own change would wrongly count as killed.
Every pytest session, hence every mutant, therefore starts on a server put back
to its initial state: no database, role or server setting of an earlier session
is left. It also gets its own role. A process that outlived an earlier mutant
only knows a role that no longer exists, and cannot connect again.

No reset covers everything a test can leave, and Mutmut runs a different part of
the tests for each mutant. So a failure only counts once the same tests passed
without the mutation, in a new process, on a server reset the same way.

A session that fails this check, whose database cannot be prepared, or was
interrupted before the tests failed, exits with Mutmut's "suspicious" code:
every central gate reads it as not killed.

The few protocol messages needed are spoken here, because the plugin runs in the
environment of the consumer, whose PostgreSQL driver is unknown.
"""

from __future__ import annotations

import os
from pathlib import PurePath
import secrets
import socket
import struct
import subprocess
import sys

import pytest

SUSPICIOUS = 35
URL = "TEST_DATABASE_URL"
_READY = "MUTATION_DATABASE_READY"
# Set by Mutmut; empty or absent when the original code runs.
_MUTANT = "MUTANT_UNDER_TEST"
_TIMEOUT_SECONDS = 60
_ROLES = "SELECT format('%I', rolname) FROM pg_roles WHERE rolname <> 'postgres' AND rolname !~ '^pg_'"
_DATABASES = "SELECT format('%I', datname) FROM pg_database WHERE datname NOT IN ('template0', 'template1')"
_OVERRIDES = "SELECT name FROM pg_settings WHERE sourcefile LIKE '%postgresql.auto.conf'"
_DISCONNECT_OTHERS = (
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
    " WHERE pid <> pg_backend_pid() AND backend_type IN ('client backend', 'walsender')"
)
_DROP_SLOTS = "SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots"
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

    @classmethod
    def owned_by(cls, config: pytest.Config) -> bool:
        # A test may run pytest in this process, or fork it.
        return cls.config is config and cls.owner == os.getpid()


def _prepare(config: pytest.Config) -> None:
    # A pytest started by a test, or a worker of a distributed run, inherits the
    # mark and keeps the database of the session that started it.
    if os.environ.get(_READY):
        return
    _Session.config, _Session.owner = config, os.getpid()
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


def pytest_configure(config):
    if not _Session.owned_by(config):
        return
    if _Session.error is not None:
        pytest.exit(f"Test database not prepared: {_Session.error}", returncode=SUSPICIOUS)
    # Mutmut passes the tests one by one, in an order that changes. Those sharing
    # a table need the order of a normal run: collect the files, then filter.
    if config.args and all("::" in argument for argument in config.args):
        _Session.selected = frozenset(config.args)
        files = {argument.split("::", 1)[0] for argument in config.args}
        config.args = sorted(files, key=lambda file: PurePath(file).parts)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    if not _Session.owned_by(config) or not _Session.selected:
        return
    items[:] = [item for item in items if item.nodeid in _Session.selected]
    if missing := _Session.selected - {item.nodeid for item in items}:
        raise pytest.UsageError(f"not found: {min(missing)}")


def _passes_without_mutation(config: pytest.Config) -> bool:
    environ = {name: value for name, value in os.environ.items() if name not in (_READY, URL)}
    environ[_MUTANT] = ""
    environ["PYTHONPATH"] = os.pathsep.join(path or os.getcwd() for path in sys.path)
    command = [sys.executable, "-m", "pytest", *map(str, config.invocation_params.args)]
    result = subprocess.run(
        command,
        cwd=config.invocation_params.dir,
        env=environ,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        # Mutmut silences sys.stderr in the process of a mutant.
        print(
            f"{result.stdout[-2000:]}\nThe tests of {os.environ[_MUTANT]} also fail without the mutation",
            file=sys.__stderr__,
        )
    return result.returncode == 0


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
    if os.environ.get(_MUTANT) and not _passes_without_mutation(session.config):
        session.exitstatus = SUSPICIOUS


def pytest_unconfigure(config):
    if _Session.kept is not None and _Session.owned_by(config):
        _Session.kept.close()
        _Session.kept = None
        os.environ.pop(_READY, None)
        os.environ.pop(URL, None)
