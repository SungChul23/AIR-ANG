"""AI 호출 한도와 잠깐 남길 상태. DynamoDB 표 하나(pk, ttl)만 쓴다.

- 하루 전체 한도와 IP별 하루 한도를 질문마다 한 번 센다. 어느 쪽이든 넘으면 모델을 부르지 않는다.
- IP는 그대로 남기지 않고 비밀값을 섞어 해시한다. 다음 날 지워진다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from replay.mend import NO_PREDICTION, exact_percent, mend, only_guide, only_prediction, only_prepared_law, question_of

FULL_ALL = "오늘 준비된 AI 답변을 모두 썼습니다. 내일 다시 물어봐 주십시오. 카드로 묻기와 화면의 기록은 그대로 쓸 수 있습니다."
FULL_IP = "오늘 이 접속에서 쓸 수 있는 AI 답변을 모두 썼습니다. 내일 다시 물어봐 주십시오. 카드로 묻기와 화면의 기록은 그대로 쓸 수 있습니다."


class CapReached(Exception):
    pass


class Limits:
    def __init__(self, table: Any, secret: str, per_day: int, per_ip: int) -> None:
        self.table, self.secret, self.per_day, self.per_ip = table, secret, per_day, per_ip
        self.ip, self.charged = "", False

    def begin(self, ip: str) -> None:
        """요청 하나의 시작. Lambda는 한 번에 요청 하나만 처리한다."""
        self.ip, self.charged = ip, False

    def _take(self, pk: str, cap: int) -> bool:
        try:
            self.table.update_item(
                Key={"pk": pk}, UpdateExpression="ADD n :one SET #t = :ttl", ConditionExpression="attribute_not_exists(n) OR n < :cap",
                ExpressionAttributeNames={"#t": "ttl"}, ExpressionAttributeValues={":one": 1, ":cap": cap, ":ttl": int(time.time()) + 2 * 86400})
            return True
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return False

    def take(self) -> str | None:
        """이 요청이 모델을 쓴다고 센다. 넘었으면 안내 문장."""
        if self.charged:
            return None
        day = (datetime.now(UTC) + timedelta(hours=9)).strftime("%Y%m%d")  # 실제 날짜(KST)
        who = hmac.new(self.secret.encode(), f"{day}:{self.ip}".encode(), hashlib.sha256).hexdigest()[:24]
        if not self._take(f"ip#{day}#{who}", self.per_ip):
            return FULL_IP
        if not self._take(f"day#{day}", self.per_day):
            return FULL_ALL
        self.charged = True
        return None

    # 폼을 낸 질문은 사용자가 폼을 채울 때까지 기다린다(app/form_chain.py). 서버가 여러 개여도 이어지게 표에 둔다
    def keep(self, sub: str | None, waiting: dict | None, history: list[dict] | None = None) -> None:
        pk = f"wait#{sub}"
        if not waiting:
            self.table.delete_item(Key={"pk": pk})
            return
        body = json.dumps({**waiting, "history": history or []}, ensure_ascii=False, default=str)
        self.table.put_item(Item={"pk": pk, "body": body, "ttl": int(time.time()) + 3600})

    def pick_up(self, sub: str | None) -> dict | None:
        item = self.table.delete_item(Key={"pk": f"wait#{sub}"}, ReturnValues="ALL_OLD").get("Attributes")
        return json.loads(item["body"]) if item and int(item["ttl"]) > time.time() else None


class Model:
    """bedrock-runtime 감싸개. 부르기 전에 한도를 세고, Nova가 받지 않는 도구 목록의 캐시 지점을 빼고, 고른 조회를 질문과 맞춘다(mend)."""

    def __init__(self, client: Any, limits: Limits) -> None:
        self.client, self.limits = client, limits
        self.sites_with_number: set[str] = set()  # 이름이 숫자로 끝나는 사업장(빈칸 없이)

    def converse(self, **kw: Any) -> dict:
        if kw.get("toolConfig") and only_prediction(kw["messages"]):  # 남은 예측이 없으니 모델에게 쓰게 하지 않는다
            return {"output": {"message": {"role": "assistant", "content": [{"text": NO_PREDICTION}]}}, "stopReason": "end_turn", "usage": {}}
        if kw.get("toolConfig") and only_prepared_law(question_of(kw["messages"]), kw["messages"]):  # 법령 글은 코드가 붙이므로 모델의 글은 쓰이지 않는다
            return {"output": {"message": {"role": "assistant", "content": [{"text": "없음"}]}}, "stopReason": "end_turn", "usage": {}}
        if kw.get("toolConfig") and only_guide(kw["messages"]):
            return {"output": {"message": {"role": "assistant", "content": [{"text": ""}]}}, "stopReason": "end_turn", "usage": {}}
        if why := self.limits.take():
            raise CapReached(why)
        if "anthropic" not in kw["modelId"] and (tc := kw.get("toolConfig")):
            kw["toolConfig"] = {**tc, "tools": [t for t in tc["tools"] if "cachePoint" not in t]}
        out = self.client.converse(**kw)
        if kw.get("toolConfig"):
            msg = out["output"]["message"]
            msg["content"] = mend(question_of(kw["messages"]), msg["content"], self.sites_with_number, first=len(kw["messages"]) == 1)
            known = "\n".join(json.dumps(c, ensure_ascii=False, default=str) for m in kw["messages"] if m["role"] == "user" for c in m["content"])
            msg["content"] = [{**c, "text": exact_percent(c["text"], known)} if "text" in c else c for c in msg["content"]]
        return out
