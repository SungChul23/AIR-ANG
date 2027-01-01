"""기록 재생 사이트(포폴용)의 챗봇과 보고서 Lambda.

운영 에이전트(services/dashboard-agent/app)를 그대로 불러 쓰고, 여기서는 서버에 붙어 있던 것만 바꿔 끼운다.
- RDS → S3에서 받은 읽기 전용 DuckDB. 재생 시각 뒤의 기록은 숨긴다
- OpenSearch 지식 기반 → 함께 넣은 법령 조각 검색
- Cognito 로그인 → 브라우저가 만든 임의 번호. 대화 기록은 저장하지 않는다
- 사용자별 한도 → DynamoDB의 하루 전체, IP별 한도
"""
from __future__ import annotations

import asyncio
import base64
import gzip
import hashlib
import hmac
import json
import os
import re
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if (HERE.parent / "dashboard-agent/app").is_dir():  # 저장소에서 시험할 때. 배포 묶음에는 app이 옆에 있다
    sys.path.insert(0, str(HERE.parent / "dashboard-agent"))

os.environ.update({"AGENT_LOOP": "1", "AGENT_CONVERSATION_STORE": "0", "GUARDRAIL_ENABLED": "0"})
os.environ.setdefault("AGENT_MODEL_ID", "global.amazon.nova-2-lite-v1:0")
os.environ.setdefault("AGENT_TIME_BUDGET", "13")  # API Gateway는 30초에 끊는다
os.environ["RAG_MODEL"] = os.environ["AGENT_MODEL_ID"]

from fastapi import Header, HTTPException  # noqa: E402
from mangum import Mangum  # noqa: E402

from app import chat, docs_search, form_chain, loop_agent, main, pricing, ratelimit  # noqa: E402
from app.auth import require_user  # noqa: E402
from app.tools import core, report_snapshot  # noqa: E402
from replay import clock, law_answers  # noqa: E402
from replay.db import ReplayConn, ReplayDb  # noqa: E402
from replay.law_search import LawIndex  # noqa: E402
from replay.limits import Limits, Model  # noqa: E402
from replay.mend import must_say_more  # noqa: E402

REGION = "ap-northeast-2"
ORIGIN_SECRET = os.environ.get("ORIGIN_SECRET", "")
NOTE = ("이 화면은 수집이 끝난 뒤 지난 기록을 되풀이해 보여 주는 포트폴리오 사이트다. AI 예측과 AI 판정 결과는 보관돼 있지 않다: "
        "예측을 물으면 저장된 예측이 없어 답할 수 없다고 하고, 예측 화면의 내용은 예시라고 알린다. "
        "굴뚝 측정, 대기 법령, 이 서비스와 무관한 질문(계산, 상식, 번역, 코드, 잡담)은 답을 쓰지 않고 no_lookup의 out_of_scope로 부른다. ")
SWAPS = {  # 운영 때의 문구를 이 사이트의 사실에 맞춘다
    "지식 기반(Titan V2 임베딩 · OpenSearch HYBRID)": "법령 원문 검색",
    "AI 판정 결과가 아직 없습니다(추론 실행 기록 없음).": "이 사이트에는 운영 때의 AI 예측 결과가 남아 있지 않습니다. 예측 화면의 내용은 예시입니다.",
}


def _download(bucket: str, key: str, to: Path) -> Path:
    """DB 파일은 커서 배포 묶음에 넣지 않고 처음 켜질 때 한 번 받는다."""
    import boto3

    if not to.exists():
        part = to.with_suffix(".part")
        boto3.client("s3", region_name=REGION).download_file(bucket, key, str(part))
        part.rename(to)
    return to


class Runtime:
    """무거운 것은 처음 쓸 때 만든다."""

    def __init__(self) -> None:
        self.conn: ReplayConn | None = None
        self.limits: Limits | None = None
        self.model: Model | None = None
        self._lock = threading.Lock()

    def start(self, conn: ReplayConn | None = None, table: Any = None, bedrock: Any = None) -> None:
        with self._lock:
            if self.conn is not None:
                return
            import boto3
            from botocore.config import Config

            table = table or boto3.resource("dynamodb", region_name=REGION).Table(os.environ["TABLE_NAME"])
            self.limits = Limits(table, ORIGIN_SECRET, int(os.environ.get("CAP_PER_DAY", "200")), int(os.environ.get("CAP_PER_IP", "30")))
            bedrock = bedrock or boto3.client("bedrock-runtime", region_name=REGION, config=Config(
                connect_timeout=3, read_timeout=12, retries={"total_max_attempts": 1}))
            self.model = Model(bedrock, self.limits)
            docs_search._state["d"] = docs_search.DocSearch(LawIndex(HERE / "law_chunks.json"), self.model, "local", os.environ["RAG_MODEL"])
            self.conn = conn or ReplayConn(os.environ.get("DB_PATH") or str(_download(os.environ["DATA_BUCKET"], os.environ["DB_KEY"], Path("/tmp/airang.duckdb"))))
            self.model.sites_with_number = {"".join(r["n"].split()) for r in self.conn.query("SELECT DISTINCT display_name AS n FROM ref.site") if r["n"][-1].isdigit()}


rt = Runtime()


# ── 바꿔 끼우기 ───────────────────────────────────────────────
def _visitor(authorization: str | None = Header(default=None), x_favorites: str | None = Header(default=None)) -> dict:
    """화면이 탭마다 만든 임의 번호로 방문자를 나눈다. 로그인이 아니며 누구인지 알 수 없다."""
    m = re.fullmatch(r"[Bb]earer ([A-Za-z0-9_-]{8,64})", authorization or "")
    if not m:
        raise HTTPException(status_code=401, detail="방문자 번호가 없다")
    sub = "v-" + hashlib.sha256(m.group(1).encode()).hexdigest()[:20]
    favorites = [x for x in (x_favorites or "").split(",") if re.fullmatch(r"[\w:.-]{1,40}", x)][:50]  # 즐겨찾기는 그 브라우저에만 있다
    return {"sub": sub, "username": None, "cognito:groups": ["members"], "favorites": favorites}


_per_visitor = ratelimit.check


def _check(sub: str | None, conn: Any, now_kst: Any, *, use_db: bool = False, question: str | None = None) -> str | None:
    return _per_visitor(sub, conn, now_kst, use_db=False, question=question) or rt.limits.take()


main.app.dependency_overrides.update({require_user: _visitor, main.get_conn: lambda: rt.conn, main.get_bedrock: lambda: rt.model})
main._favorites = lambda _db, user: user["favorites"]
main._now_kst = clock.replay_now
core.PsycopgDb = ReplayDb
ratelimit.check = _check
form_chain.keep_local = lambda sub, w, history=None: rt.limits.keep(sub, w, history)
form_chain.take_local = lambda sub: rt.limits.pick_up(sub)
_run_tool = chat._run_tool
chat._run_tool = lambda tool, args, *a, **kw: (law_answers.answer(str(args.get("query") or "")) if tool == "search_law" and args.get("ratio_pct") is None else None) or _run_tool(tool, args, *a, **kw)
_must_say = loop_agent.must_say
loop_agent.must_say = lambda d: [*_must_say(d), *must_say_more(d)]
loop_agent.SYSTEM = loop_agent.SYSTEM + NOTE
loop_agent.WRITE_GRACE_S = 5
chat.LAW_LIMIT_S = 12.0
pricing.PRICE_PER_M.update({"input": 0.36, "output": 2.96, "cache_read": 0.09, "cache_write": 0.36})  # Nova 2 Lite, 서울에서 global 프로필

asyncio.set_event_loop(asyncio.new_event_loop())  # Mangum이 쓰는 이벤트 루프



def _full_rows(db: Any, day: date) -> Any:
    """전국 일일 리포트의 전체 행(CSV). 저장해 둔 것이 없으니 끝난 날이면 그 자리에서 만든다."""
    now = clock.replay_now()
    as_of = clock.latest_slot(now)
    if datetime.combine(day, datetime.min.time()) + timedelta(days=1) > as_of + clock.SLOT:
        return None
    return report_snapshot.build(db, core.resolve_period("date", now, as_of, day), as_of)


report_snapshot.full_rows = _full_rows
report_snapshot.save = lambda *_a: False

_asgi = Mangum(main.app, lifespan="off")


def client_ip(event: dict) -> str:
    """CloudFront가 실제 접속 IP를 X-Forwarded-For 끝에 붙이고, API Gateway가 CloudFront IP를 그 뒤에 붙인다."""
    chain = [p.strip() for p in event["headers"].get("x-forwarded-for", "").split(",") if p.strip()]
    return chain[-2] if len(chain) >= 2 else event["requestContext"]["http"].get("sourceIp", "")


def _reply(status: int, detail: str) -> dict:
    return {"statusCode": status, "headers": {"content-type": "application/json; charset=utf-8", "cache-control": "no-store"},
            "body": json.dumps({"detail": detail}, ensure_ascii=False)}


def handler(event: dict, context: Any) -> dict:
    # CloudFront를 거치지 않고 API 주소로 바로 들어온 요청은 막는다
    if not ORIGIN_SECRET or not hmac.compare_digest(event["headers"].get("x-origin-secret", "").encode(), ORIGIN_SECRET.encode()):
        return _reply(403, "Forbidden")
    rt.start()
    rt.limits.begin(client_ip(event))
    rt.conn.set_latest(clock.latest_slot(clock.replay_now()))
    out = _asgi(event, context)
    if not out.get("isBase64Encoded"):
        for a, b in SWAPS.items():
            out["body"] = out["body"].replace(a, b)
        if len(out["body"]) > 50_000 and "gzip" in event["headers"].get("accept-encoding", ""):  # Lambda 응답은 6MB까지다
            out["body"] = base64.b64encode(gzip.compress(out["body"].encode(), 5)).decode()
            out["headers"]["content-encoding"] = "gzip"
            out["headers"].pop("content-length", None)
            out["isBase64Encoded"] = True
    return out
