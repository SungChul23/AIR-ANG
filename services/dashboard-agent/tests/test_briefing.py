"""첫 화면 브리핑 질문의 고정 조회(12-14, app/briefing.py): 첫 모델 호출 대신 정해 둔 조회로 시작하고 답 글만 모델이 쓴다."""

from __future__ import annotations

import pytest

from app import briefing
from app.chat import AskInput, ask
from app.tools.core import PsycopgDb
from tests.conftest import NOW
from tests.test_loop_agent import SAID, Fake, loop_on  # noqa: F401

pytestmark = pytest.mark.usefixtures("loop_on")  # 첫 함수(코드만)는 픽스처가 있어도 그대로다


def test_only_known_questions_with_a_target_are_fixed():
    assert briefing.calls({"id": "status-hot-region", "region": "경기도"}) == [
        ("data_query", {"metric": "latest_ratio", "region": "경기도", "stage": "위험 이상", "asked": []})]
    assert [n for n, _a in briefing.calls({"id": "status-top-risk-cause", "target": "가나에너지 1번 굴뚝"})] == ["data_status", "data_query", "ai_prediction"]
    assert briefing.calls({"id": "status-hot-region"}) is None  # 대상이 없으면 평소대로
    assert briefing.calls({"id": "status-top-risk-cause", "target": "가" * 81}) is None
    assert briefing.calls({"id": "status-near-90"}) is None and briefing.calls(None) is None and briefing.calls("x") is None
    assert briefing.calls({"id": "law-tms-inspection"}) == [  # 12-15: 대상 없는 질문은 번호만으로
        ("doc_search_law", {"question": "굴뚝 자동측정기기(TMS) 정도검사 주기와 방법", "situation": ["inspection"]})]


def _ask(pgdb, bd, msg, ref, monkeypatch):
    monkeypatch.setenv("LAW_CHECK", "1")  # 고정 조회에는 법령 부분 확인도 하지 않는다
    return ask(AskInput(message=msg, sub="t", fixed=briefing.calls(ref)), db=PsycopgDb(pgdb.conn), bedrock=bd, now=NOW, favorites=[], guardrail=None)


def test_cause_question_looks_at_the_value_the_trend_and_the_ai_reason_then_the_model_writes(pgdb, monkeypatch):
    """12-14 실측: '왜 경고가 떴는지'에 AI 근거만 보고 실측값을 보지 않았다."""
    bd = Fake([SAID])
    out = _ask(pgdb, bd, "가나에너지 1번 굴뚝이 왜 위험 단계인지 원인을 알려줘", {"id": "status-top-risk-cause", "target": "가나에너지 1번 굴뚝"}, monkeypatch)
    assert len(bd.seen) == 1  # 모델은 답 글 한 번만
    sent = bd.seen[0]["messages"]
    assert [p["toolUse"]["name"] for p in sent[-2]["content"]] == ["data_status", "data_query", "ai_prediction"]
    assert len([p for p in sent[-1]["content"] if "toolResult" in p]) == 3
    assert [r["tool"] for r in out["results"]] == ["now_status", "data", "decision_status"]
    assert any(s["stage"] == "고정 조회" for s in out["trace"]["steps"]) and out["text"] == SAID["text"]


def test_hot_region_question_looks_at_danger_or_above_in_that_region(pgdb, monkeypatch):
    """12-14 실측: '넘었거나 가까운 곳'이 급등 조회로 가 74.9% 굴뚝을 '가까움'이라 했다. 가까운 곳 = 위험(90%) 이상."""
    bd = Fake([{"text": "경기도에서 지금 위험 이상인 굴뚝은 없습니다."}])
    out = _ask(pgdb, bd, "경기도 지역에서 지금 기준을 넘었거나 가까운 굴뚝을 알려줘", {"id": "status-hot-region", "region": "경기도"}, monkeypatch)
    [plan] = out["plans"]
    assert len(bd.seen) == 1 and plan["args"]["region"] == "경기도" and plan["args"]["grade"] == "위험" and plan["args"]["or_above"]


def test_without_a_fixed_lookup_the_model_chooses_as_before(pgdb, monkeypatch):
    bd = Fake([{"toolUse": {"toolUseId": "a", "name": "data_status", "input": {"target": "가나에너지 1번 굴뚝"}}}], [SAID])
    out = _ask(pgdb, bd, "가나에너지 1번 지금 값", {"id": "status-near-90"}, monkeypatch)
    assert bd.seen[0]["toolConfig"]["toolChoice"] == {"any": {}} and out["text"] == SAID["text"]


def test_the_fixed_start_is_not_counted_as_a_model_call(pgdb, monkeypatch):
    bd = Fake([SAID])
    out = _ask(pgdb, bd, "가나에너지 1번 굴뚝 원인", {"id": "status-top-risk-cause", "target": "가나에너지 1번 굴뚝"}, monkeypatch)
    assert [s["detail"] for s in out["trace"]["steps"] if s["stage"] == "요약"][0].startswith("Bedrock 1회")
