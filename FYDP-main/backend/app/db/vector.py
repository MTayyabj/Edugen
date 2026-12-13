"""Small pgvector-compatible SQLAlchemy type with a SQLite test representation."""

import json
from typing import Any

from sqlalchemy import Float
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.types import UserDefinedType


def serialize_vector(values: list[float]) -> str:
    return "[" + ",".join(format(float(value), ".9g") for value in values) + "]"


class EmbeddingVector(UserDefinedType):
    """Stores native pgvector values in PostgreSQL and JSON text in SQLite tests."""

    cache_ok = True

    def __init__(self, dimensions: int):
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return f"VECTOR({self.dimensions})"

    def bind_processor(self, dialect):
        if dialect.name == "sqlite":
            return lambda value: json.dumps(value) if value is not None else None
        return lambda value: serialize_vector(value) if value is not None else None

    def result_processor(self, dialect, coltype):
        def decode(value):
            if value is None:
                return None
            if isinstance(value, str):
                parsed = json.loads(value) if value.startswith("[") else value
                if isinstance(parsed, list):
                    return [float(item) for item in parsed]
            return [float(item) for item in value]

        return decode


@compiles(EmbeddingVector, "sqlite")
def compile_sqlite_vector(type_, compiler, **kw):
    return "JSON"


@compiles(EmbeddingVector, "postgresql")
def compile_postgres_vector(type_, compiler, **kw):
    return f"VECTOR({type_.dimensions})"
