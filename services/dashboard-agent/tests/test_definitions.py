"""모델이 읽는 정의 목록(12-15). 정의를 지우거나 옮기면 여기서 실패하고, 실패 글에 그 정의가 생긴 이유가 나온다.

- 한 줄에 정의 하나: (정의, 있어야 할 자리, 꼭 들어갈 말, 생긴 이유). 자리는 SYSTEM, 도구 이름(도구 설명), '도구.칸'(칸 설명).
- 같은 말이 고정 글 두 곳 이상에 있으면 실패한다: 정의는 한 곳에만 둔다(겹치면 하나를 고치고 하나를 잊는다).
- 정의를 고치기 전에 이 목록부터 본다. 글을 줄일 때 무엇이 사라지는지 여기서 보인다(12-14 below_pct 설명을 줄이다 R21 정의가 빠졌다).
"""
import json

import pytest

from app import loop_agent, loop_tools
from app.tools.core import STAGE_TEXT


def _fixed() -> dict[str, str]:
    """모델에게 매번 가는 고정 글을 자리별로."""
    out = {"SYSTEM": loop_agent.SYSTEM, "배경.AI": loop_agent._AI, "배경.결측": loop_agent._MISSING, "배경.측정": loop_agent._MEASURE}  # 배경: 그 도구 결과와 함께 가는 정의
    for s in loop_tools.tool_specs():
        t = s["toolSpec"]
        out[t["name"]] = t["description"]
        for k, v in t["inputSchema"]["json"].get("properties", {}).items():
            if v.get("description"):
                out[f"{t['name']}.{k}"] = v["description"]
    return out


DEFS = [
    ("한 칸은 30분 평균", "배경.측정", "측정값 한 칸은 이미 30분 평균으로 받아온 값이다", "12-15 H016: 지금 값만 보고 '30분 평균은 제공하지 않는다'고 반대로 답했다"),
    ("빈 칸의 원인은 섞여 있다", "배경.결측", "수집 누락은 1% 이하로 관리한다", "12-15 H042: '수집 실패는 아니고'를 근거 없이 단정. 12-15 팀 리뷰: '수집은 실패 없이 돈다'도 과한 단정, 점검·가동중지·미수신·수집 누락으로 나눔"),
    ("쓴 글은 그대로 보인다", "SYSTEM", "쓴 글은 그대로 사용자에게 보인다: 생각·계획('확인하겠습니다')은 쓰지 않고, 더 볼 것이 있으면 글 없이 도구를 부른다", "12-15 R21: '결과를 보니 … 전체 개수를 확인하겠습니다'가 답에 섞였다(실측 625건 중 3건, 도구를 뺀 마지막 호출에서도 1건)"),
    ("단계 범위", "SYSTEM", STAGE_TEXT, "12-14 11회차: 단계 뜻이 고정 글에 없어 '초과'에 넓어 보이는 '위험 이상'을 골랐다. 12-15 범위는 기본 지식 한 곳으로"),
    ("위험은 아직 기준을 넘지 않음", "SYSTEM", "위험 90% 이상 100% 미만(아직 기준을 넘지 않음)", "12-14 3회차: '기준 넘은'을 위험 이상으로 조회해 22곳을 '초과 22곳'이라 했다"),
    ("'초과·기준 넘은'은 초과", "data_query.stage", "'초과·기준 넘은'은 초과(위험 이상이 아니다)", "12-14 3회차"),
    ("지금 초과한 곳", "data_query", "'지금 초과한·기준 넘은 곳'은 latest_ratio에 stage=초과만", "12-14 13회차: '지금 그 단계=latest, 기간 중=events'로 바꾸자 '현재 초과·위험'을 급등·횟수로 골랐다"),
    ("정상은 지금만", "data_query.stage", "정상=지금 재는 물질이 모두 정상(latest_ratio에만)", "12-15 R21: '정상+max=기간 내내' 길이 따로 있어 '초과 안 함'을 70% 미만으로 옮겼다"),
    ("숫자 뒤의 이상·이하", "SYSTEM", "'N% 이상·이하'는 그 %를 경계로 한 범위다(90% 이상은 위험 단계가 아니라 90%부터 초과까지)", "12-15 R15: 범위표의 '위험 90% 이상'에 끌려 '90% 이상'을 stage=위험으로 옮겨 초과가 빠졌다. 칸 설명에 둔 숫자 우선 문장으로는 못 막았다(22회차)"),
    ("단계 이름 뒤의 이상", "SYSTEM", "단계 이름 뒤의 '이상'은 그 단계부터 초과까지다", "12-14: '주의 이상'·'위험 이상'의 범위. 12-15 stage 칸에서 범위 말과 함께 기본 지식으로"),
    ("값 없음", "data_query.stage", "값 없음=그때 정상 값이 하나도 없는 굴뚝(빈 칸의 횟수·이유는 missing)", "12-14: 빈 칸의 횟수를 값 없음으로 셌다"),
    ("단계의 부정", "data_query.not_stage", "이 단계에 닿지 않은 곳만(그 단계가 시작하는 % 미만)", "12-15 R21: 부정을 숫자로만 쓸 수 있자 단계 이름 '정상'을 골랐다"),
    ("latest는 기간 없음", "data_query.metric", "latest=지금 한 칸(기간을 받지 않는다)", "12-14 R21: today를 말없이 지금 한 칸으로 바꿨다"),
    ("max에 거는 조건", "data_query.metric", "max에 stage나 %를 걸면 기간에 한 번이라도 그 값에 든 곳, below_pct·not_stage를 걸면 기간 내내 그 아래라 한 번도 닿지 않은 곳", "12-14 below_pct 설명을 줄이며 빠져 R21이 틀렸다"),
    ("stage_count", "data_query.metric", "stage_count=지금 단계별 굴뚝 수(compare_to로 어제 같은 시각과 견준다)", "12-14 X3·R21: 기간 중 단계 수로 읽었다"),
    ("events", "data_query.metric", "events=값이 stage나 %에 든 횟수·칸 수·지속 시간(비우면 초과)", "12-14 R03: 가동중지를 events 단계로 불렀다"),
    ("missing과 수신", "data_query.metric", "missing=값이 빈 칸과 수신('데이터 얼마나 들어왔어')", "12-14 H043: 지금 한 칸으로 '오늘 한 칸만 들어왔다'고 지어냈다"),
    ("빈 칸 이유", "data_query.metric", "빈 칸마다 이유(상태)가 붙는다: 가동중지·점검중·보수중·미수신·확인중·미측정", "12-14 R03"),
    ("'안 보내는 곳'은 미수신", "data_query.missing_reason", "'안 보내는 곳'=미수신", "12-14"),
    ("today", "data_query.period", "today=오늘 0시부터 지금까지", "12-14 R21: 오늘을 지금 한 칸으로 읽었다"),
    ("숫자 칸은 숫자를 말했을 때", "data_query.at_least_pct", "기준 대비 이 % 이상. 숫자를 말했을 때만.", "12-15 R15"),
    ("그때 조건은 그 기간 최고값", "data_query.compare_below_pct", "compare_to 기간 내내 기준 대비 이 % 미만이던 굴뚝만(그 기간 최고값으로 본다)", "12-15 R15: 그때 값이 이번 지표에 따라 뜻이 바뀌었다"),
    ("그때 조건은 한 호출에", "data_query.compare_to", "그때 조건(compare_*_pct)은 이번 조건과 한 호출에 함께 써야 굴뚝마다 두 조건이 함께 걸린다", "12-15 R15: 두 호출로 나눠 모델이 맞추다 위험 2곳을 빠뜨렸다"),
    ("가장 높은 곳은 순서", "data_query.sort", "가장 높은·제일 많은 곳은 순서로 고르고, 무엇의 순서인지(지금 값·평균·기간 최고값)는 metric이 정한다",
     "12-15 R02·R43·R05: 'max=기간 중 가장 높던 칸'에 끌려 '현재 가장 높은'·'평균이 가장 높은'을 max로 불렀다"),
    ("max는 기간 최고값", "data_query.metric", "max=기간 최고값", "12-15 R02·R43·R05"),
    ("AI 사전 예측의 같은 말", "배경.AI", "AI 사전 예측(사용자가 말하는 AI 경고·사전 경고·AI 판정도 이것)", "12-14·12-15 R30: 'AI 판정 경고 이상'에 실측 단계를 붙였다"),
    ("AI는 단계를 매기지 않는다", "배경.AI", "AI는 주의·경고 같은 단계를 매기지 않는다", "12-15 R30: 'AI 판정이 경고인 곳 8곳'"),
]

# 있으면 안 되는 말: (자리, 말, 이유)
ABSENT = [
    ("data_query.stage", STAGE_TEXT, "12-15: 단계 범위는 SYSTEM 한 곳에만"),
    ("data_query", "%", "도구 설명의 숫자는 답 검사가 '아는 사실'로 본다(no_lookup의 지어낸 '90%'가 통과했다)"),
    ("data_query", "기간 중 그 단계에 든 곳", "12-14 13회차: 이 문장으로 '경고'를 주의로, '현재 초과·위험'을 급등·횟수로 골랐다"),
    ("data_query", "'넘었거나 가까운 곳'은 stage=위험 이상", "12-14 13회차"),
    ("data_query.metric", "가장 높던", "12-15 R02·R43·R05: 질문의 '가장 높은'이 max로 끌렸다"),
]


@pytest.mark.parametrize("name, where, words, why", DEFS, ids=[d[0] for d in DEFS])
def test_definition_is_where_the_model_reads_it(name, where, words, why):
    fixed = _fixed()
    assert where in fixed, f"'{name}'의 자리 {where}가 없어졌다. 생긴 이유: {why}"
    assert words in fixed[where], f"'{name}' 정의가 {where}에서 빠졌다. 생긴 이유: {why}"


@pytest.mark.parametrize("name, where, words, why", DEFS, ids=[d[0] for d in DEFS])
def test_definition_lives_in_one_place(name, where, words, why):
    places = [k for k, v in _fixed().items() if words in v]
    assert places == [where], f"'{name}' 정의가 여러 곳에 있다({', '.join(places)}). 한 곳({where})에만 둔다"


@pytest.mark.parametrize("where, words, why", ABSENT, ids=[a[1][:20] for a in ABSENT])
def test_words_that_must_not_be_there(where, words, why):
    assert words not in _fixed()[where], f"{where}에 '{words[:30]}'가 있다. 이유: {why}"


def test_the_whole_fixed_text_is_what_the_model_gets():
    """목록이 보는 글이 실제로 보내는 글과 같다(칸 설명을 빠뜨리지 않는다)."""
    specs = [s["toolSpec"] for s in loop_tools.tool_specs()]
    flat = json.dumps(specs, ensure_ascii=False)
    for k, v in _fixed().items():
        assert k == "SYSTEM" or k.startswith("배경.") or json.dumps(v, ensure_ascii=False)[1:-1] in flat, k


def test_red_in_the_list_is_measured_exceed():
    """12-15 H007: 목록의 빨간색을 안내 글에 없이 답했다. 화면 색은 사용자가 정한 대로 안내 글 한 곳에."""
    from app.glossary import TERMS

    assert "빨간색은 실측 초과" in TERMS["screen"]
