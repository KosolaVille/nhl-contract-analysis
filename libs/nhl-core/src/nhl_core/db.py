from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


@contextmanager
def connect(url: str, autocommit: bool = False) -> Iterator[psycopg.Connection]:
    """Open a connection that returns rows as dicts."""
    with psycopg.connect(url, row_factory=dict_row, autocommit=autocommit) as conn:
        yield conn
