"""PostgreSQL connection pool adapter.

The application uses qmark placeholders so existing SQLite queries remain
portable. PostgreSQL support is loaded lazily and is optional for local demos.
"""
from contextlib import contextmanager
from pathlib import Path
import re

from backend.database import ROOT


class PostgresDatabase:
    def __init__(self, dsn, min_size=1, max_size=10):
        try:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as error:
            raise RuntimeError('Install requirements-postgres.txt to use PostgreSQL') from error
        self.path = dsn
        self._dict_row = dict_row
        self.pool = ConnectionPool(conninfo=dsn, min_size=min_size, max_size=max_size, open=False)
        self.pool.open(wait=True)

    @staticmethod
    def _sql(statement):
        return re.sub(r'\?', '%s', statement)

    @contextmanager
    def connect(self, write=False):
        with self.pool.connection() as connection:
            connection.row_factory = self._dict_row
            with connection.transaction():
                yield _PostgresConnection(connection)

    def initialize(self):
        with self.connect(True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)')
            applied = {row['version'] for row in db.execute('SELECT version FROM schema_migrations').fetchall()}
            for version in (1, 2, 3, 4, 5, 6, 7, 8, 9):
                if version in applied:
                    continue
                migration = (ROOT / 'backend' / 'migrations' / f'{version:03d}_postgres.sql').read_text(encoding='utf-8')
                db.executescript(migration)
                db.execute('INSERT INTO schema_migrations(version) VALUES(?)', (version,))

    def close(self):
        self.pool.close()


class _PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, params=()):
        return self.connection.execute(PostgresDatabase._sql(statement), params)

    def executemany(self, statement, params):
        with self.connection.cursor() as cursor:
            return cursor.executemany(PostgresDatabase._sql(statement), params)

    def executescript(self, script):
        for statement in script.split(';'):
            statement = statement.strip()
            if statement and not statement.startswith('--'):
                self.execute(statement)
