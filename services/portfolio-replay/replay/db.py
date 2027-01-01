"""읽기 전용 DuckDB를 에이전트가 쓰던 연결처럼 보이게 한다.

에이전트 SQL은 PostgreSQL용이다. 자리표시자와 COLLATE만 바꾸면 같은 행이 나온다(질의 8,393건 대조).
재생 시각 뒤의 측정값은 DB 뷰가 replay_latest 변수로 숨긴다(store.py).
"""
from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import duckdb

_PLACEHOLDER = re.compile(r"(?<!%)%s")
_COLLATE = re.compile(r'COLLATE "(?:default|C)"')


def to_duckdb(sql: str) -> str:
    return _PLACEHOLDER.sub("?", _COLLATE.sub("", sql)).replace("%%", "%")


class ReplayConn:
    """쓰기는 없다. 에이전트가 conn으로 직접 하는 일은 transaction()뿐이고, 저장 시도(대화 기록, 요약 캐시)는 예외로 건너뛴다."""

    autocommit = True

    def __init__(self, path: str) -> None:
        self._con = duckdb.connect(path, read_only=True, config={"threads": "2", "autoinstall_known_extensions": "false"})
        self._con.execute("SET enable_external_access = false")
        self._con.execute("SET lock_configuration = true")
        self._lock = threading.Lock()

    def set_latest(self, latest: datetime) -> None:
        with self._lock:
            self._con.execute("SET VARIABLE replay_latest = ?::TIMESTAMP", [latest])

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        with self._lock:
            cur = self._con.execute(to_duckdb(sql), list(params))
            names = [d[0] for d in cur.description]
            is_json = [str(d[1]) == "JSON" for d in cur.description]
            rows = cur.fetchall()
        if any(is_json):
            rows = [[json.loads(v) if j and isinstance(v, str) else v for v, j in zip(r, is_json, strict=True)] for r in rows]
        return [dict(zip(names, r, strict=True)) for r in rows]

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield

    def cursor(self, **_kw: Any) -> Any:
        raise RuntimeError("기록 재생에서는 쓰지 않는다")

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass


class ReplayDb:
    """app.tools.core.PsycopgDb 대신 쓴다."""

    def __init__(self, conn: ReplayConn) -> None:
        self.conn = conn

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        return self.conn.query(sql, params)
