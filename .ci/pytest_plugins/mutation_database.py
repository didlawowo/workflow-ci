"""Pytest plugin loaded by a campaign that has a disposable PostgreSQL.

A mutant failed by anything but its own change would wrongly count as killed.
Every pytest session, hence every mutant, therefore starts on a server put back
to its initial state: no database, role or server setting of an earlier session
is left. It also gets its own role. A process that outlived an earlier mutant
only knows a role that no longer exists, and cannot connect again.

For the same reason, a session whose database cannot be prepared, or was
interrupted before the tests failed, exits with Mutmut's "suspicious" code:
every central gate reads it as not killed.

The few protocol messages needed are spoken here, because the plugin runs in the
environment of the consumer, whose PostgreSQL driver is unknown.
"""

from __future__ import annotations

import os
import secrets
import socket
import struct
import sys

import pytest

SUSPICIOUS = 35
URL = "TEST_DATABASE_URL"
_READY = "MUTATION_DATABASE_READY"
_TIMEOUT_SECONDS = 60
_ROLES = "SELECT format('%I', rolname) FROM pg_roles WHERE rolname <> 'postgres' AND rolname !~ '^pg_'"
_DATABASES = "SELECT format('%I', datname) FROM pg_database WHERE datname NOT IN ('template0', 'template1')"
_OVERRIDES = "SELECT name FROM pg_settings WHERE sourcefile LIKE '%postgresql.auto.conf'"
_DISCONNECT_OTHERS = (
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
    " WHERE pid <> pg_backend_pid() AND backend_type = 'client backend'"
)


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
    admin = _Connection("template1")
    try:
        # No new connection first, then no connection left, then no data left.
        for name in admin.execute(_ROLES):
            admin.execute(f"ALTER ROLE {name} NOLOGIN")
        admin.execute(_DISCONNECT_OTHERS)
        for name in admin.execute(_DATABASES):
            admin.execute(f"ALTER DATABASE {name} IS_TEMPLATE false")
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
        kept.execute("ALTER DATABASE template1 IS_TEMPLATE false")
        kept.execute("DROP DATABASE template1 WITH (FORCE)")
        kept.execute("CREATE DATABASE template1 TEMPLATE template0 IS_TEMPLATE true")
        for name in kept.execute(_ROLES):
            kept.execute(f"DROP OWNED BY {name}")
            kept.execute(f"DROP ROLE {name}")
        kept.execute("ALTER ROLE postgres RESET ALL")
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
    """State of the session that owns the database; empty in a nested one."""

    kept: _Connection | None = None
    owner = 0
    error: str | None = None


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests():
    # Before any conftest.py, which may read the address when it is imported. A
    # pytest started by a test, or a worker of a distributed run, inherits the
    # mark and keeps the database of the session that started it.
    if os.environ.get(_READY):
        return
    role = f"ci_{secrets.token_hex(8)}"
    try:
        _check_isolation()
        _Session.kept = _reset_server(role)
    except OSError as error:
        # Pytest only turns an exit into a status once it is configured.
        _Session.error = str(error)
        os.environ.pop(URL, None)
        return
    _Session.owner = os.getpid()
    port = os.environ["MUTATION_DATABASE_PORT"]
    os.environ[URL] = f"postgresql://{role}:postgres@127.0.0.1:{port}/ci_test"
    os.environ[_READY] = "1"


def pytest_configure():
    if _Session.error is not None:
        pytest.exit(f"Test database not prepared: {_Session.error}", returncode=SUSPICIOUS)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session):
    if session.exitstatus != 1 or _Session.kept is None or _Session.owner != os.getpid():
        return
    try:
        # Open since before the tests: a server that stopped, even briefly, or a
        # network cut has closed it.
        _Session.kept.execute("SELECT 1")
    except OSError:
        session.exitstatus = SUSPICIOUS


def pytest_unconfigure():
    if _Session.kept is not None and _Session.owner == os.getpid():
        _Session.kept.close()
        _Session.kept = None
        os.environ.pop(_READY, None)
        os.environ.pop(URL, None)
