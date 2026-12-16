"""첫 화면 'AI 브리핑' 질문 중 조회를 고정하는 것(12-14).

화면(web-v3 bentoLogic.ts)이 질문 번호와 대상을 함께 보내고, 질문 글을 사용자가 고치지 않았으면
반복형 에이전트가 첫 모델 호출 대신 아래 도구 호출로 시작한다. 답 글은 지금처럼 모델이 결과를 보고 쓴다.

고정하는 질문(12-14 실측, 도구 설명을 고쳐도 다른 조회로 갔다):
- status-hot-region: '○○ 지역에서 지금 기준을 넘었거나 가까운 굴뚝' → 급등 조회(surge)로 가 급등한 곳만 보였다.
  고정: 그 지역의 지금 위험 이상(기준 90% 이상) 굴뚝. '가까운 곳'은 위험(90%) 이상이다(12-08 결정).
- status-top-risk-cause: '○○ 굴뚝이 왜 위험 단계인지 원인'(12-16 전: '왜 경고가 떴는지') → AI 예측 근거만 보고 실측값을 보지 않았다.
  고정: 그 굴뚝의 지금 값 + 최근 3시간 추이 + AI 예측 근거.
- law-tms-inspection: 'TMS 정도검사 주기와 방법' → 안내(service_guide tms)를 먼저 불러 묻지 않은 TMS 소개가 답 앞에 붙었다(12-15).
  고정: 법령 검색 하나(정도검사). 대상이 없는 질문이라 번호만 오면 된다.
"""

from __future__ import annotations

from typing import Any

MAX_NAME = 80


def _region(p: dict[str, Any]) -> dict[str, Any] | None:
    r = str(p.get("region") or "").strip()
    return {"metric": "latest_ratio", "region": r, "stage": "위험 이상", "asked": []} if r and len(r) <= MAX_NAME else None


def _cause(p: dict[str, Any]) -> list[tuple[str, dict[str, Any]]] | None:
    t = str(p.get("target") or "").strip()
    if not t or len(t) > MAX_NAME:
        return None
    return [("data_status", {"target": t}),
            ("data_query", {"metric": "avg_ratio", "target": t, "by": "time", "last_hours": 3, "asked": ["trend"]}),
            ("ai_prediction", {"target": t, "view": "cause"})]


FIXED = {
    "status-hot-region": lambda p: [("data_query", q)] if (q := _region(p)) else None,
    "status-top-risk-cause": _cause,
    "law-tms-inspection": lambda _p: [("doc_search_law", {"question": "굴뚝 자동측정기기(TMS) 정도검사 주기와 방법", "situation": ["inspection"]})],
}


def calls(ref: Any) -> list[tuple[str, dict[str, Any]]] | None:
    """화면이 보낸 브리핑 번호·대상 → 고정 도구 호출(반복형 도구 이름과 칸). 모르는 번호나 대상이 없으면 None(평소대로 모델이 고른다)."""
    if not isinstance(ref, dict):
        return None
    make = FIXED.get(str(ref.get("id") or ""))
    return make(ref) if make else None
