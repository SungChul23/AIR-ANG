"""반복형 에이전트(12-09): 모델이 도구를 부르고, 결과를 보고, 더 부르거나 답을 쓴다.

모델이 보는 것은 SYSTEM과 도구 정의(app/loop_tools.py)가 전부다. 길이는 tests/test_loop_agent.py가 묶는다.
틀린 답은 여기 문장을 늘려 고치지 않는다. 도구 이름·칸·돌려주는 결과를 고친다.
조회는 기존 함수(chat._run_tool)를 그대로 쓴다. 답의 숫자는 도구 결과와 값으로 대조하고(unsupported), 그 굴뚝·물질의 값인지도 본다(app/answer_check.py).
어긋나면 이유를 주고 한 번 다시 쓰게 한다. 그래도 남으면 그 줄만 뺀다(12-10: 숫자 하나 때문에 답 전체를 버렸다). 절반 넘게 빠지면 코드 문장으로 답한다.
법령은 검사를 마친 요약을 코드가 답 끝에 그대로 붙인다. 모델은 그 글을 보거나 고쳐 쓰지 않는다(12-10: 맞는 3.0배를 4.0배로 바꿔 썼다).
빠진 요소가 있으면 폼·후보로 묻고, 같이 물은 나머지는 먼저 답한다. 채운 뒤에는 처음 질문으로 이어 돈다(filled, app/form_chain.py).
첫 호출은 도구를 꼭 고르게 한다(toolChoice any, 12-10): 조회하지 않고 답하거나 되묻던 것을 막는다. 조회가 필요 없는 말은 no_lookup으로 한 번에 끝낸다.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from app import law_check
from app.answer_check import measured_only, misplaced, says_any, uncited_law, unpair
from app.loop_tools import ASKED, BadCall, covers, inner_calls, tool_specs
from app.tools.core import STAGE_TEXT

# 숫자 뒤·단계 이름 뒤의 '이상·이하'(12-15 R15: 범위표의 '위험 90% 이상'에 끌려 '90% 이상'을 stage=위험으로 옮겨 초과가 빠졌다).
# '초과'는 단계 이름(100% 이상)이라 비교 말로 정의하지 않는다. 낱말 '이상'(측정기 이상)만으로는 아무것도 정하지 않는다
RANGE_WORDS = "'N% 이상·이하'는 그 %를 경계로 한 범위다(90% 이상은 위험 단계가 아니라 90%부터 초과까지). 단계 이름 뒤의 '이상'은 그 단계부터 초과까지다."

MAX_TURNS = 4  # 모델 호출
SPLIT_ITEMS = "같은 곳의 data_status를 물질별로 나눠 부르지 않는다. 물은 물질이 여럿이거나 정하지 않았으면 item을 비워 한 번 부른다(재는 물질을 모두 본다)."
MAX_TOOLS = 8  # 도구 실행
SHOW_ROWS = 40  # 화면 표와 모델이 보는 행 수(같게 둔다)
HISTORY = 30  # 모델에게 넘기는 직전 대화 턴(최대)
HISTORY_STEP = 20  # 30턴을 넘으면 앞을 20턴씩 한꺼번에 뺀다: 앞부분이 그대로라 연속 질문이 캐시를 읽는다
ANSWER_TOKENS = 1500  # 답 글 상한. 넘어서 끊기면 짧게 다시 쓰게 하고, 또 끊기면 온전한 줄까지만 보낸다
WRITE_GRACE_S = 10  # 시간 상한을 넘겼어도 조회한 것이 있으면 이 안에서는 답 쓰기를 한 번 부른다(화면은 60초까지 기다린다)
BODY_MAX = 24000  # 결과 한 건을 넘기는 글자 상한. 넘으면 글자가 아니라 행을 줄인다

SYSTEM = (
    "너는 굴뚝 자동측정(TMS) 운영 도우미 모키다. 도구 결과에 있는 사실로만 한국어로 짧게 답한다. "
    "먼저 도구를 고른다. 장소·물질·기간을 말하지 않았으면 되묻지 말고 비워서 부른다(장소를 비우면 전국). "
    "결과를 보고 모자라면 도구를 더 부르고, 충분하면 답한다. 도구가 칸이 틀렸다고 하면 이유대로 고쳐 다시 부른다. "
    "쓴 글은 그대로 사용자에게 보인다: 생각·계획('확인하겠습니다')은 쓰지 않고, 더 볼 것이 있으면 글 없이 도구를 부른다. "  # 12-15 R21: '결과를 보니 … 확인하겠습니다'가 답에 섞였다
    "답은 물은 것부터 모두 말하고 물질, 단위, 측정 시각을 함께 적는다. 개수는 counts를 쓰고, 결과에 없는 숫자·비교·평가는 만들거나 짐작하지 않는다. "
    "핵심 값만 **굵게** 쓰고, 여럿이면 '-' 목록 한 단계로 쓴다. 표·제목(#)·가로줄은 쓰지 않는다(표는 화면이 보여 준다). "
    f"{STAGE_TEXT} {RANGE_WORDS} "  # 단계 범위와 범위 말은 기본 지식 한 곳에(12-15). 도구 칸에는 범위로 하는 일만 둔다
    "값이 없거나 허용기준이 없는 곳을 정상이라고 하지 않는다. 초과는 측정 사실이며 법적 위반이라고 단정하지 않는다. "
    "'지금'은 가장 최근에 들어온 측정 칸이다(공개 자료는 보통 70분쯤 늦다). "
    "배출량(유량 자료 없음), 여러 굴뚝 합계, CCTV 영상 내용은 볼 수 없다."
)

# 결과와 함께 모델에게 주는 배경 사실(결과 종류마다 한 줄). 답 글이 아니라 결과를 읽는 법이다
_MEASURE = ("기준 대비 %는 그 굴뚝의 허용기준에 댄 값이다(굴뚝마다 기준이 다르다). "  # 단계 범위는 SYSTEM에 있다
            "정상이 아닌 상태의 칸은 판정에서 뺀다. 값이 없는 칸은 0이 아니라 없음이다. 측정값(ppm, mg/Sm³)은 농도이며 배출량이 아니다. "
            "측정값 한 칸은 이미 30분 평균으로 받아온 값이다(30분보다 짧은 값은 없고, 더 긴 기간은 기간 평균으로 본다).")  # 12-15 H016: '30분 평균은 제공하지 않는다'고 반대로 답했다
# 숫자 대조·유출 검사의 기준 글에서는 단계 범위를 뺀다(12-15에 SYSTEM으로 옮김): 조회 없이 '경고는 90%부터'처럼 지어낸 수가 SYSTEM에 있어 통과하지 않게,
# 단계 뜻을 풀어 쓴 답이 프롬프트 유출로 막히지 않게. 단계 범위는 전처럼 측정 결과가 있을 때만 근거로 친다
_SYSTEM_FACTS = SYSTEM.replace(f"{STAGE_TEXT} {RANGE_WORDS}", "")
_AI = ("AI 사전 예측(사용자가 말하는 AI 경고·사전 경고·AI 판정도 이것)은 NOx·SOx만, 판정 시각부터 60분 안에 기준의 90%(위험)에 들어설지만 본다. "
       "AI는 주의·경고 같은 단계를 매기지 않는다: 'AI 판정이 경고'처럼 단계를 붙이지 않고 AI 사전 예측 몇 곳으로 말하며, 행의 단계는 실측 규칙이 정한 것이다.")
_AI_TOOLS = ("decision_status", "decision_history", "decision_check", "forecast")
# 12-15 H042: '수집 실패는 아니고'를 근거 없이 단정했다. 12-15 팀 리뷰: 반대로 '수집은 실패 없이 돈다'도 단정이 과하다(빈 칸에는 점검·가동중지, 미수신, 수집 누락이 섞임) → 원인을 나눠 적는다
_MISSING = "빈 칸에는 원인이 섞여 있다: 점검·가동중지처럼 상태는 있고 수치가 없는 경우, 공개 API(CleanSYS)가 그 칸의 값을 보내지 않은 경우(미수신), 그리고 우리 수집 쪽 누락이다. 수집 누락은 1% 이하로 관리한다. 빈 칸 하나의 원인을 하나로 단정하지 않는다."
BACKGROUND = {**dict.fromkeys(("now_status", "data", "surge", "period_report", "events", "stages"), _MEASURE), "missing": f"{_MEASURE} {_MISSING}",
              **dict.fromkeys(("decision_status", "decision_history", "decision_check", "forecast"), _AI), "needs_check": f"{_MEASURE} {_AI}",
              "explain": "말뜻만 적은 글이다. 물질의 성질이나 연기가 나는 까닭 같은 널리 알려진 상식은 덧붙여 답해도 된다. 어느 굴뚝의 값이 왜 그런지는 짐작하지 않는다. 벌금·처분·의무도 물었으면 doc_search_law로 이어서 찾는다."}


# 결과 첫 줄: 무엇을 본 결과인지. 예측하지 않는 것을 '없다'로 읽지 않게(12-10)
LEAD = {"forecast": "예측한 것: 60분 안에 기준의 90%(위험)에 들어설지. 주의·경고에 들어설지는 예측하지 않으므로 그런 곳이 있는지 없는지 알 수 없다. '판정 때 비율'은 실측이다.\n"}
LEAD["decision_status"] = LEAD["forecast"]
# 12-14 H043: 지금 값 한 칸을 보고 '오늘 한 칸만 들어왔다'고 지어냈다. 이 결과로 알 수 없는 것을 적어 둔다
LEAD["now_status"] = "본 것: 굴뚝·물질마다 가장 최근 정상 값 한 칸. 기간 동안 들어온 양·빈 칸·끊긴 횟수는 이 결과로 알 수 없다(data_query metric=missing으로 본다).\n"


# 법령을 찾은 뒤 모델이 보는 글. 요약은 넘기지 않는다
LAW_SHOWN = "법령 근거를 찾았고, 그 요약은 화면이 답 끝에 붙인다. 조문·처분·벌금·위반 여부는 쓰지 말고 처음 질문의 나머지(측정값 등)만 답한다. 조회할 것이 남았으면 조회하고, 나머지가 없으면 '없음'이라고만 쓴다."
JUDGED = ("exceed", "exceed_judge", "charge", "penalty_steps")  # 넘은 횟수를 따지는 상황: 그 굴뚝이 실제로 몇 번 넘었는지 함께 본다
# 서버 기록의 맥락 줄 중 그 상황에서만 생기는 것(불러온 대화의 날짜, 다시 연 표). 직전 대상·본 순서는 직전 대화에 이미 있어 넘기지 않는다(12-11)
CONTEXT_LINES = ("[지난 대화]", "[다시 본 표")
RUNS = "[그 굴뚝이 최근 7일에 실제로 넘은 횟수. 1회 = 30분 칸 하나. 화면이 법령과 함께 붙이니 되풀이하지 않는다] "


# 폼·후보로 묻는 부분의 도구 결과(모델이 보는 글). 이 부분은 화면이 묻는다
ASKING = "이 부분은 대상이 정해지지 않아 화면이 사용자에게 묻고 있다. 이 부분은 답하거나 되묻지 않는다. 함께 물은 나머지만 답한다."


# 답만 쓰는 호출(도구 없음): 조회가 끝났거나 시간이 모자랄 때
WRITE_NOW = "조회는 끝났다. 위 결과로 처음 질문의 답을 짧게 쓴다. 여러 곳이면 앞 5곳과 전체 개수(단계가 섞였으면 단계별 수)를 쓴다. 한도·도구·검사 이야기는 하지 않는다. "
# 못 본 것은 코드만 알린다(unseen_text). 모델에게도 적게 하자 다 조회하고도 '아직 보지 않았습니다'를 붙였다(12-10 팀 시험)
LAW_DOWN = "이번에는 법령을 확인하지 못했습니다. 잠시 뒤 법령만 다시 물어 주십시오."
CODE_UNSEEN = "조회한 결과만으로 답하고, 보지 못한 것이 있다는 말은 쓰지 않는다. 있으면 화면이 답 끝에 알린다."
TOO_MANY = f"이 부분은 이번에 조회하지 않았다. {CODE_UNSEEN} 한도나 도구 이야기는 하지 않는다."


RESERVED = "아직 조회하지 않은 다른 것이 남아 이 부분은 이번에 조회하지 않았다. 남은 것을 먼저 조회한다."


KIND = {"trend": "추이", "info": "사업장 정보", "prediction": "AI 예측", "law": "법령", "report": "보고서", "data_status": "지금 값", "data_query": "측정 기록", "service_guide": "용어·화면 설명"}


def _what(x: dict[str, Any]) -> tuple[str, str]:
    """이 호출이 보는 (종류, 곳)."""
    a = x.get("input") or {}
    return covers(x["name"], a) or x["name"], str(a.get("target") or a.get("name_contains") or a.get("region") or "").strip()


def unseen_text(unseen: list[tuple[str, str]]) -> str:
    """조회하지 못한 것과, 그대로 보낼 수 있는 다음 질문. 모델이 아니라 코드가 적는다(12-10: 답이 코드 문장으로 바뀌면서 못 본 예측·법령 안내도 사라졌다)."""
    got: dict[str, list[str]] = {}
    for kind, who in unseen:
        if kind in KIND:
            got.setdefault(kind, []).append(who)
    if not got:
        return ""
    parts = [" ".join(x for x in (_names([w for w in ws if w], 3), KIND[k]) if x) for k, ws in got.items()]
    kind, ws = next(iter(got.items()))
    ask = " ".join(x for x in (ws[0], KIND[kind]) if x)
    return f"이번에 확인하지 못한 것: {' / '.join(parts)}. \"{ask} 알려줘\"처럼 이어서 물어 주십시오."


def _asks_target(x: dict[str, Any]) -> bool:
    """어느 곳인지 몰라 물어야 한다는 신호. 글이 아니라 폼으로 묻는다(inner_calls)."""
    return x["name"] == "no_lookup" and (x.get("input") or {}).get("reason") == "need_target"


def enabled() -> bool:
    return os.environ.get("AGENT_LOOP", "0") == "1"


_NUM = re.compile(r"\d+(?:[.,:\-]\d+)*")
_LIST_NO = re.compile(r"^[\s>*\-#]*\d{1,2}[.)](?=\s)", re.M)  # 줄 앞의 목록 번호('6. ')는 값이 아니다


def _parts(tok: str) -> set[float]:
    return {float(x) for x in re.split(r"[.:\-]", tok.replace(",", "")) if x}


def _date_like(tok: str) -> bool:
    """날짜·시각 모양(11-05, 11:30, 11.05): 조각이 모두 두 자리 이하이거나 연도."""
    ps = re.split(r"[.:\-]", tok)
    return len(ps) > 1 and all(len(x) <= 2 or (i == 0 and len(x) == 4) for i, x in enumerate(ps)) and ("." not in tok or len(ps) == 2 and int(ps[0]) <= 12 and len(ps[1]) == 2)


def _rounded(tok: str, vals: set[float]) -> bool:
    """결과의 값을 반올림해 쓴 숫자인가(239.31 → 239.3, 1438.8 → 1,439). 정수로 줄이는 것은 100 이상만, 단계가 바뀌는 반올림(99.96 → 100.0)은 안 된다."""
    from app.tools.core import grade_of

    try:
        x = float(tok)
    except ValueError:
        return False
    d = len(tok.split(".")[1]) if "." in tok else 0
    return (d > 0 or x >= 100) and any(v != int(v) and abs(v - x) <= 0.5 * 10 ** -d + 1e-9 and grade_of(v) == grade_of(x) for v in vals)


def unsupported(answer: str, facts: str) -> list[str]:
    """답에 있는데 도구 결과에 없는 숫자. 값으로 비교한다(120 = 120.0). 날짜·시각(11.05, 11:30)은 조각마다 결과에 있으면 된다."""
    vals: set[float] = set()
    for t in _NUM.findall(facts):
        c = t.replace(",", "")
        vals |= _parts(c)
        try:
            vals.add(round(float(c), 2))
        except ValueError:
            pass
    bad = []
    for t in _NUM.findall(_LIST_NO.sub("", answer)):
        c = t.replace(",", "")
        try:
            if round(float(c), 2) in vals:
                continue
        except ValueError:
            pass
        if not _rounded(c, vals) and (not _date_like(c) or not _parts(c) <= vals):
            bad.append(t)
    return bad


def labeled_rows(d: dict[str, Any], n: int = SHOW_ROWS) -> list[dict[str, Any]]:
    """행을 화면 표의 열 이름(단위 포함)으로. 표에 없는 칸(숨은 id 등)은 뺀다.
    날것의 키(value·ratio_pct)는 뜻이 도구마다 달라(1시간 평균 옆의 '그 안 최대 %') 모델이 다른 값과 짝지었다(12-09 실측)."""
    cols = d.get("columns") or []
    rows = (d.get("rows") or [])[:n]
    if not cols:
        return rows
    name = {c["key"]: c["label"] + (f"({c['unit']})" if c.get("unit") else "") for c in cols}
    return [{name[c["key"]]: r[c["key"]] for c in cols if c["key"] in r} for r in rows]  # 표의 열 순서대로(같은 값 칸은 앞 칸을 남긴다)


def _names(xs: list[str], n: int = 15, unit: str = "곳") -> str:
    xs = list(dict.fromkeys(xs))
    return ", ".join(xs[:n]) + (f" 외 {len(xs) - n}{unit}" if len(xs) > n else "")


def _exceeded(d: dict[str, Any], listed: bool) -> list[str]:
    """초과가 든 줄(12-10: 현재 CO 126.3%를 빼고, 평균 64.2%만 보고 '정상'이라고 했다). listed: 초과 굴뚝 이름은 이미 적었다."""
    from app.tools.compose import spans

    rows, meta = d.get("rows") or [], d.get("meta") or {}
    if d.get("tool") == "now_status" and not listed:
        return [f"지금 기준을 넘은 것: {_names(hit, 5, '건')}"] if (hit := [f"{r['subject']} {r['item']} {r['ratio_pct']}%" for r in rows if r.get("grade") == "초과"]) else []
    if items := (d.get("summary") or {}).get("by_item"):
        return [f"{x['item']}: 가장 높던 칸 {x['top_pct']}%({x.get('top_at') or '시각 모름'}), " + (f"초과가 든 구간은 {_names(x['over'], 12, '구간')}뿐이다" if x["over"] else "초과 없음") for x in items if x["top_pct"] is not None]
    if d.get("tool") == "data" and (d.get("summary") or {}).get("by") == ["time"] and (over := spans([r for r in rows if r.get("g0")])):
        top = max((r for r in rows if r.get("top") is not None), key=lambda r: r["top"])
        at = f"({str(top['top_at'])[5:16].replace('T', ' ')})" if top.get("top_at") else ""
        return [f"{meta.get('item') or ''} 초과가 든 구간은 {_names(over, 12, '구간')}뿐이다. 구간과 구간 사이에는 초과가 없거나 값이 없으니 이어서 말하지 않는다. 가장 높던 칸 {top['top']}%{at}"]
    if d.get("tool") == "data" and any(r.get("top_grade") for r in rows):
        hit = [" ".join(str(r[k]) for k in ("g0", "g1", "g2") if r.get(k)) + f" 최고 {r['top']}%({r['n_over']}칸)" for r in rows if r.get("top_grade") == "초과"]
        lead = "평균과 별개로 " if (d.get("summary") or {}).get("agg") == "mean" else ""
        return [f"{lead}{meta.get('item') or ''} 기준을 넘은 칸이 있다: {_names(hit, 5, '건')}"] if hit else []
    return []


def must_say(d: dict[str, Any]) -> list[str]:
    """답에서 빠지면 사실이 달라지는 것을 표에서 뽑아 따로 적는다(12-10 Haiku 27문항: 값 없는 굴뚝을 빼고 '나머지는 정상', 초과 목록에 초과하지 않은 굴뚝)."""
    s, rows, out = d.get("summary") or {}, d.get("rows") or [], []
    c = s.get("stage_counts") or {}
    if c.get("값 없음") or c.get("일부 확인 불가"):
        out.append("정상이라고 할 수 없는 굴뚝: " + ", ".join(f"{k} {c[k]}곳" for k in ("값 없음", "일부 확인 불가") if c.get(k)))
    if d.get("tool") == "now_status" and c:
        for g in ("초과", "위험", "경고", "주의"):  # 굴뚝마다 가장 높은 단계 하나(행은 비율이 높은 순서)
            seen: dict[str, str] = {}
            for r in rows:
                seen.setdefault(r["subject"], r["grade"])
            if hit := [k for k, v in seen.items() if v == g]:
                out.append(f"{g} 굴뚝 {len(hit)}곳: {_names(hit)}")
    out += _exceeded(d, bool(c))
    out += _stage_split(d)
    n_all, n_seen = int(s.get("n_hit_stacks") or 0), len({r.get("stack_key") for r in rows})
    if s.get("condition") and n_all > n_seen > 0:
        out.append(f"조건({s['condition']})에 맞는 굴뚝은 모두 {n_all}곳이다(전부 조회했고, 표에는 앞 {n_seen}곳을 보인다)")
    if 0 < int(s.get("n_hit_sites") or 0) < n_all:  # 12-16 운영: '초과 굴뚝 9곳'과 화면 '초과 6곳'(사업장)이 달라 보였다
        out.append(f"조건에 맞는 굴뚝 {n_all}곳은 사업장으로 묶으면 {s['n_hit_sites']}곳이다(한 사업장에 굴뚝이 여럿). "
                   "화면의 주의·경고·위험·초과 칸은 사업장마다 가장 높은 굴뚝 하나로 센다. 굴뚝 수와 사업장 수를 함께 말한다")
    if s.get("higher"):
        up = s["higher"]
        out.append(f"이 목록에는 더 높은 단계({', '.join(f'{k} {n}곳' for k, n in up.items())})가 없다. "
                   f"'~ 이상'을 물었으면 더 높은 단계까지 모두 {int(s.get('n_hit_stacks') or 0) + sum(up.values())}곳이다. 가장 높은 곳이나 초과한 곳을 물었으면 stage를 비우거나 초과로 다시 조회한다")
    if d.get("tool") == "decision_status" and (none := [f"{r.get('stack') or ''} {r.get('item') or ''}".strip() for r in rows if str(r.get("score") or "").startswith("예측 없음") and r.get("pred_pct") is None]):
        out.append(f"AI 예측이 없는 것: {_names(none, 8, '건')}. 예측이 없다고 말하고, 유지된다거나 괜찮을 것이라고 하지 않는다")
    sec = s.get("sections") or {}
    if d.get("tool") == "period_report" and not (sec.get("overview") or {}).get("single"):
        n = int((sec.get("overview") or {}).get("n_exceed_stacks") or 0)
        hit = [r["subject"] for r in rows if any(r.get(f"{i['id']}_exceed") for i in s.get("items") or [])]  # 행에는 5종이 다 있다: 개수와 같은 표시 물질만
        out.append(f"이 기간에 한 번이라도 표의 물질로 기준을 넘은 굴뚝 {n}곳(지금 넘고 있다는 뜻이 아니다)" + (f": {_names(hit)}. 이 밖의 굴뚝은 최고값이 높아도 넘지 않았다" if n and n == len(hit) else ""))
    if d.get("tool") == "forecast" and rows:
        out.append("이 목록은 group이 'AI 사전 예측'인 굴뚝(90% 아래인데 위험 진입을 예측)과 '곧 초과 예측'인 굴뚝(지금 90~100%인데 60분 뒤 예측 비율 100% 이상. 진입 가능성 예측이 없고 규칙 단계도 아니라 AI 사전 예측이라고 부르지 않는다)뿐이다. "
                   "이미 초과인 곳과 예측하지 않은 곳은 들어 있지 않다. 한 곳의 예측은 target으로 조회한다" if s.get("entry") else
                   "이 목록은 앞선 몇 곳뿐이다. 목록에 없는 굴뚝은 예측이 없는 것이 아니라 조회하지 않은 것이다. 한 곳의 예측은 target으로 조회한다")
        if s.get("entry") and int(s["n_ai_warn"]) > sum(r.get("group") != "곧 초과 예측" for r in rows):
            out.append(f"위험 진입을 예측한 굴뚝은 모두 {s['n_ai_warn']}곳이고, 표에는 진입 가능성이 높은 {sum(r.get('group') != '곧 초과 예측' for r in rows)}곳을 보인다")
        if s.get("entry") and any(r.get("group") == "곧 초과 예측" for r in rows):  # 12-15 팀 리뷰: 화면 문구와 같게, 답에도 참고값임을 밝힌다
            out.append("곧 초과 예측의 60분 뒤 비율은 AI 회귀 모델이 예상한 참고값이며 단계 판정에는 쓰지 않는다. 곧 초과 예측을 말할 때 이 말을 함께 쓴다")
    return out


def _stage_split(d: dict[str, Any]) -> list[str]:
    """단계가 섞인 굴뚝 목록의 단계별 수(12-14 실측: 위험 이상 22곳을 '초과 22곳'이라고 했다. 실제 초과 11·위험 11).
    굴뚝마다 가장 높은 단계 하나로 센다. 굴뚝 하나의 현재값(now_status)은 위에서 따로 센다."""
    rows = d.get("rows") or []
    if d.get("tool") == "now_status" or not rows or not (d.get("summary") or {}).get("hit_stages") and not all(r.get("grade") and r.get("stack_key") for r in rows):
        return []
    top: dict[str, str] = {}
    for r in rows:  # 행은 비율이 높은 순서: 굴뚝의 첫 행이 가장 높은 단계다
        if r.get("grade") and r.get("stack_key"):  # 전체 수(hit_stages)로 셀 때는 행에 단계가 없을 수 있다(기간 최고)
            top.setdefault(r["stack_key"], r["grade"])
    s = d.get("summary") or {}
    whole = s.get("hit_stages") or (s.get("stage_counts") if not s.get("condition") else None)  # 조건 없이 범위 전체를 본 목록이면 전체 수가 있다(12-14 G24: 보인 40곳으로 '정상 21곳', 실제 230곳)
    n = {g: int(whole.get(g) or 0) if whole else sum(v == g for v in top.values()) for g in ("초과", "위험", "경고", "주의", "정상")}
    if sum(1 for v in n.values() if v) < 2:
        return []
    shown = "" if whole or int(s.get("n_hit_stacks") or len(top)) <= len(top) else f"(표에 보인 {len(top)}곳 기준)"
    return [f"이 목록의 단계별 굴뚝 수{shown}: " + " · ".join(f"{g} {k}곳" for g, k in n.items() if k)
            + ". 목록 전체를 한 단계 이름으로 부르지 않고 단계별 수를 그대로 쓴다. 초과는 기준 대비 100% 이상인 곳뿐이다"]


def law_block(results: list[Any]) -> str:
    """검사를 마친 법령 요약과 그 글이 인용한 근거(원문 주소 포함. 12-11: 이름만 남겨 답의 원문 링크가 사라졌다)."""
    from app.docs_search import source_line

    out = []
    for r in results:
        if not _law_found(r):
            continue
        body = str(r.summary["text"]).split("\n근거:")[0].strip()
        cited = [x for x in r.rows or [] if f"[{x.get('n')}]" in body]
        out.append(body + ("\n\n근거:\n" + "\n".join(source_line(x) for x in cited) if cited else ""))
    return "\n\n".join(dict.fromkeys(out))


def _runs_text(r: Any) -> str:
    """법령의 '연속 몇 회·1주 몇 회'와 견줄 측정 사실. 위반인지는 말하지 않는다."""
    where = r.title.split(" 측정 물질 전체")[0]
    if not r.rows:
        return f"{where}: 최근 7일 동안 기준을 넘은 칸이 없습니다."
    each = ", ".join(f"{x['item']} {x['n_slots']}칸(가장 길게 {x['longest']}칸 연속)" for x in r.rows)
    return f"{where}의 최근 7일 초과(30분 칸): {each}. 측정 사실이며 위반 여부를 판정한 것이 아닙니다."


def _with_law(text: str, law: str) -> str:
    return "\n\n".join(x for x in (text, f"**법령**\n\n{law}" if text and law else law) if x)


def _law_found(r: Any) -> bool:
    return r.tool == "search_law" and r.status in ("ok", "empty") and bool((r.summary or {}).get("text"))


def _for_model(res: Any, text: str, must: list[str] | None = None) -> str:
    d = res.to_dict()
    rows, total = labeled_rows(d), int((d.get("summary") or {}).get("n_rows_total") or len(d.get("rows") or []))
    same: dict[str, Any] = {}
    if d.get("tool") in _AI_TOOLS and rows:  # 12-15 R30: 예측 행마다 같은 값 4칸·같은 % 두 칸이 정의를 묻고, '최신 실측 단계: 경고'로 걸러 'AI 판정 경고'를 셌다
        rows = [{k: v for k, v in r.items() if k != "최신 실측 단계"} for r in rows] if d["tool"] == "forecast" else rows
        keys = list(rows[0])
        for k in keys:
            if len(rows) > 1 and all(k in r and r[k] == rows[0][k] for r in rows):  # 모든 행이 같은 값: 한 번만
                same[k] = rows[0][k]
        for i, k in enumerate(keys):  # 모든 행에서 앞 칸과 같은 값인 칸은 뺀다(판정 때 비율 = 최신 실측 기준 대비)
            if k not in same and any(j < i and all(r.get(k) == r.get(x) for r in rows) for j, x in enumerate(keys) if x not in same):
                same.setdefault("_dup", []).append(k)
        drop = set(same) | set(same.pop("_dup", []))
        rows = [{k: v for k, v in r.items() if k not in drop} for r in rows]
    body = {"status": d["status"], "background": BACKGROUND.get(d.get("tool") or ""), "answer": LEAD.get(d.get("tool") or "", "") + text, "rows": rows, "n_rows": total}
    if same:
        body["모든 행에 같은 값"] = same
    meta = d.get("meta") or {}
    if d.get("title"):  # 찾은 대상의 정식 이름(12-15 R10: 빈 결과에 찾은 곳이 없어 '이름을 확인해 달라'고 했다)
        body["title"] = d["title"]
    body.update({k: meta[v] for k, v in (("item", "item"), ("period", "period_label")) if meta.get(v)})  # 무엇을 어느 기간으로 본 결과인지
    sm = d.get("summary") or {}
    if counts := {k: sm[v] for k, v in (("조건에 맞는 굴뚝 수", "n_hit_stacks"), ("조건에 맞는 사업장 수", "n_hit_sites"), ("조회한 굴뚝 수", "n_stacks"), ("사업장 수", "n_sites"),
                                                  ("단계별 굴뚝 수(전체)", "stage_counts"), ("60분 안 위험 진입을 예측한 곳", "n_ai_warn"), ("전체 결측률(%)", "missing_rate"), ("측정 상태별 굴뚝 수(한 굴뚝이 여러 상태에 들 수 있음)", "by_reason")) if sm.get(v) is not None}:
        seen = {r.get("stack_key") for r in (d.get("rows") or [])[:5]}  # 모델이 적는 앞 5행의 굴뚝. 묶은 행(사업장·시도)에는 굴뚝이 없다(12-15 R03)
        if (n_hit := int(sm.get("n_hit_stacks") or 0)) > len(seen) and None not in seen and seen and not sm.get("n_places"):  # 장소별 수 표에는 '앞 5곳'이 없다(12-15)  # 앞 5곳만 적게 하므로(WRITE_NOW) 그 밖의 수도 준다. 모델이 빼면 결과에 없는 숫자가 된다
            counts[f"조건에 맞는데 앞 {len(seen)}곳 밖인 굴뚝 수"] = n_hit - len(seen)  # '나머지'라 부르지 않는다: 조건에 들지 않은 곳과 헷갈렸다(12-15 R21)
        if sm.get("not_hit"):
            counts["조건에 들지 않은 굴뚝 수(조건에 맞는 수에 들지 않음)"] = sm["not_hit"]
        body["counts"] = counts
    if sm.get("condition"):
        body["condition"] = f"{sm['condition']}인 것만 본 결과"
    if must := (must_say(d) if must is None else must):
        body["답에 꼭 넣을 것"] = must
    if notes := [str(n) for n in d.get("notices") or [] if str(n) not in text]:
        body["notes"] = notes
    s = json.dumps(body, ensure_ascii=False, default=str)
    while len(s) > BODY_MAX and rows:  # 글자로 자르면 JSON이 깨진다: 뒤 행부터 뺀다
        rows = rows[: max(len(rows) * 3 // 4, len(rows) - 1)]
        body.update(rows=rows, rows_note=f"전체 {total}행 중 앞 {len(rows)}행만 보냄")
        s = json.dumps(body, ensure_ascii=False, default=str)
    if total > len(rows) and "rows_note" not in body:
        body["rows_note"] = f"전체 {total}행 중 앞 {len(rows)}행(화면도 같음)"
        s = json.dumps(body, ensure_ascii=False, default=str)
    return s


def _condition(h: dict[str, Any], db: Any) -> str:
    """그 턴에 무엇을 어떤 조건으로 봤는지 말로(대상·물질·기간). 도구 이름·칸 이름은 넘기지 않는다."""
    from app.tools.core import ITEM_LABEL

    a = h.get("args") or {}
    if db is not None and a.get("target"):
        from app import targets

        a = targets.named_args(db, a)
    who = a.get("name") or a.get("region") or ("전국" if a.get("scope") == "national" else "")
    codes = a.get("items") or [a.get("pollutant")]
    item = ITEM_LABEL.get(str(codes[0] or "").replace("dust", "tsp"), "") if len(codes) == 1 else ""  # 물질 전체는 적지 않는다
    when = h.get("period_label") or a.get("date") or ""
    got = " · ".join(str(x) for x in (who, item, when) if x)
    return f"[본 조건: {got}]\n" if got else ""


def history_lines(history: list[dict[str, Any]], n: int = HISTORY, db: Any = None) -> list[dict[str, Any]]:
    """직전 대화는 사실만: 사용자가 물은 말, 본 조건(대상·물질·기간), 답의 사실. 도구 이름·칸은 넘기지 않는다."""
    from app.guard import mask_pii

    hs = [h for h in history if isinstance(h, dict)]
    turns = [h["turn"] for h in hs if isinstance(h.get("turn"), int)]
    if turns and len(turns) == len(hs):  # 대화 안 턴 번호가 있으면 창의 시작을 20턴 단위로 맞춘다(한 턴씩 밀면 매번 캐시가 빗나간다)
        total = max(turns) + 1
        start = 0 if total <= n else -(-(total - n) // HISTORY_STEP) * HISTORY_STEP
        hs = [h for h in hs if h["turn"] >= start]
    else:
        hs = hs[-n:]
    msgs: list[dict[str, Any]] = []
    for h in hs:
        q, r = mask_pii(str(h.get("q") or ""))[:300], mask_pii(str(h.get("result") or ""))[:600]
        if q and r:
            msgs += [{"role": "user", "content": [{"text": q}]}, {"role": "assistant", "content": [{"text": _condition(h, db) + r}]}]
    return msgs


DATA_TOOLS = {"data_status", "data_query", "data_info", "ai_prediction", "make_report"}  # 측정값·기준 정보 도구(법령 부분 확인의 조건)
SEEN_MAX = 600  # 법령 부분 확인에 넘기는 조회 결과(답 글) 길이. 상황(초과·미수신)만 읽으면 된다
LAW_LEFT = "[법령 확인] 사용자가 법령도 물었다: {part}. doc_search_law로 이 부분을 찾는다(맞는 상황이 있으면 situation도 적는다)."


def _last_turn(past: list[dict[str, Any]]) -> str:
    """직전 턴의 사용자 말과 답(법령 부분 확인에 함께 준다). 없으면 빈 글."""
    said = [(m["role"], c["text"]) for m in past[-2:] for c in m["content"] if "text" in c]
    return "\n".join(f"{'사용자' if role == 'user' else '답'}: {text}" for role, text in said)


def _law_part(g_text: str, bedrock: Any, model_id: str, led: Any, tr: Any, before: str = "", seen: str = "") -> str:
    """사용자의 말에서 법령 부분 한 문장. 없거나 확인 호출이 실패하면 빈 글(안전망이라 막지 않는다). 찾는 일은 메인이 한다."""
    t1 = time.perf_counter()
    try:
        part, used = law_check.check(bedrock, model_id, g_text, before, seen)
    except Exception as e:  # noqa: BLE001
        tr.add("bedrock", "법령 확인", f"실패({type(e).__name__}) → 넘어감")
        return ""
    led.tokens_in += used["in"]
    led.tokens_out += used["out"]
    led.calls.append({"n": len(led.calls) + 1, "purpose": "law_check", "tools": [], "text": part[:300], "usage": {"in": used["in"], "cache_read": 0, "cache_write": 0, "out": used["out"]}})
    ms = int((time.perf_counter() - t1) * 1000)
    tr.add("bedrock", "법령 확인", f"법령 부분 있음: {part[:60]} → 남은 조회로 표시 · {ms}ms" if part else f"법령 부분 없음 · {ms}ms")
    return part


def _reply(x: dict[str, Any], text: str, error: bool = False) -> dict[str, Any]:
    return {"toolResult": {"toolUseId": x["toolUseId"], "content": [{"text": text}], **({"status": "error"} if error else {})}}


def _untold(inp: dict[str, Any], facts: str) -> list[str]:
    """no_lookup의 글에서 앞 대화·질문에 없는 숫자. 앞 답에 대한 말이 아니면 예시의 한 자리 수('1번 굴뚝')는 넘어간다."""
    bad = unsupported(str(inp.get("message") or ""), facts)
    return bad if inp.get("reason") == "about_previous" else [t for t in bad if not (t.isdigit() and len(t) == 1)]


def _filled_text(f: Any, body: str) -> str:
    """폼을 채운 뒤 이어 답할 때 처음 질문 뒤에 붙이는 사실."""
    lines = [f"[이미 답한 것] {f.said}"] if f.said else []
    if f.name:
        lines.append(f"[사용자가 이어서 정한 대상] {f.name}")
    return "\n".join([*lines, f"[그 대상·조건으로 조회한 결과. 아직 답하지 않았다] {body}",
                      "이 결과부터 처음 질문에서 아직 답하지 않은 것을 모두 답한다. 결과가 모자라면 정한 대상으로 도구를 더 부른다." + (" [이미 답한 것]은 되풀이하지 않는다." if f.said else "")])


def tidy(md: str) -> str:
    """좁고 투명한 대화창(폭 430px)에 맞춘 마크다운: 제목은 굵은 한 줄로, 가로줄은 빼고, 범위의 물결표는 –로(물결표 둘 사이가 취소선으로 그려진다). 글 내용은 바꾸지 않는다."""
    md = re.sub(r"^ {0,3}#{1,6}[ \t]+(.+?)[ \t#]*$", lambda m: f"**{m[1].replace('**', '')}**\n", md, flags=re.M)
    md = re.sub(r"^ {0,3}(?:-{3,}|\*{3,}|_{3,})[ \t]*$", "", md, flags=re.M)
    md = re.sub(r"(?<=\S)~(?=\S)", "–", md)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def _call_text(x: dict[str, Any]) -> str:
    """흐름 표시: 어떤 도구를 어떤 조건으로 불렀나."""
    return f"{x['name']}(" + ", ".join(f"{k}={'·'.join(map(str, v)) if isinstance(v, list) else v}" for k, v in (x.get("input") or {}).items() if v != []) + ")"


def _pinned(fixed: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """고정 조회를 모델 응답과 같은 모양으로(도구 호출만, 토큰 없음). 다음 호출의 대화에 그대로 들어간다."""
    return {"output": {"message": {"role": "assistant", "content": [{"toolUse": {"toolUseId": f"fixed-{i}", "name": n, "input": a}} for i, (n, a) in enumerate(fixed, 1)]}},
            "usage": {}, "stopReason": "tool_use"}


def name_group_next(results: list[Any]) -> dict[str, Any] | None:
    """이름이 여러 사업장에 걸려 묶어 답했으면 꼬리물기 1장: 그중 한 곳을 골라 굴뚝별 지금 값(사업장 카드)을 본다(12-14).
    카드는 같은 이름으로 열려 후보 폼(이름 해석, plan_call)을 거친다. 모델을 쓰지 않는다."""
    for r in results:
        a = (getattr(r, "_plan", None) or {}).get("args") or {}
        if r.status == "ok" and a.get("scope") == "sites_named" and a.get("name") and int((r.summary or {}).get("n_hit_sites") or 0) >= 2:
            name = str(a["name"])
            return {"title": f"'{name}' 사업장 하나 골라 보기", "reason": f"'{name}'로 찾은 사업장을 묶어 보았습니다. 한 곳을 골라 굴뚝별 지금 값을 봅니다.",
                    "plan": {"card": "site", "args": {"show": "stacks", "scope": "site_named", "name": name, "period": "latest"}}, "key": f"name_group:{name}"}
    return None


def run(**kw: Any) -> dict[str, Any]:
    """답 글 뒤에, 폼·후보로 물을 것이 있으면 그 말을 붙인다. answered: 묻는 말을 뺀, 이미 답한 글."""
    out = _run(**kw)
    ask = out.get("form") or out.get("pick")
    if not ask:
        if out.get("status") == "ok" and (nxt := name_group_next(out.pop("_done", []))):
            out["next"] = nxt
        out.pop("_done", None)
        return out
    out.pop("_done", None)
    if out["status"] == "blocked":
        return {**out, "form": None, "pick": None}
    out["answered"] = out["text"]
    return {**out, "status": "form" if out.get("form") else "needs_input", "text": "\n\n".join(x for x in (out["text"], ask["message"]) if x)}


def _run(*, g_text: str, inp: Any, out: dict[str, Any], tr: Any, led: Any, db: Any, bedrock: Any, now: Any, favorites: list[str],
        docs: Any, guardrail: Any, model_id: str, t0: float, filled: Any = None) -> dict[str, Any]:
    from app import targets
    from app.chat import (
        CANNOT_TEXT,
        MODEL_DOWN,
        _converse,
        _cut,
        _pick_plan,
        _run_tool,
        _to_plan,
        _turns,
        time_budget_s,
    )
    from app.guard import mask_pii
    from app.tools.guards import LEAK_REPLY, leaks_prompt
    from app.tools.plan_call import Ctx
    from app.tools.render import render

    ctx = Ctx(db, now, favorites, recent=list(dict.fromkeys(str(t).split(":", 1)[0] for _r, t, _l in targets.refs(db, _turns(inp), inp.prev_target, inp.shown_targets))))
    when = f"지금: {now:%Y-%m-%d %H:%M}({'월화수목금토일'[now.weekday()]})"
    past = history_lines(inp.history, db=db)
    if past:  # 직전 대화 끝까지 캐시(같은 질문의 다음 호출, 5분 안의 다음 질문이 읽는다)
        past[-1] = {**past[-1], "content": [*past[-1]["content"], {"cachePoint": {"type": "default"}}]}
    when = "\n".join([when, *[m for m in inp.memory if isinstance(m, str) and m.startswith(CONTEXT_LINES)][:10]])  # 이번 질문 쪽에 붙여 직전 대화 캐시를 깨지 않는다
    messages = [*past, {"role": "user", "content": [{"text": f"{when}\n{g_text}"}]}]
    if len(messages) > 1 and messages[0]["role"] != "user":
        messages = messages[1:]
    tools = tool_specs()
    guide = "\n".join(t["toolSpec"]["description"] for t in tools)
    done: list[Any] = []
    past_text = [c["text"] for m in past for c in m["content"] if "text" in c]
    from datetime import timedelta

    days = " ".join(f"{now + timedelta(days=k):%Y-%m-%d}" for k in (-1, 1))  # 어제·내일 날짜는 달력 사실(12-15 R29: '내일(2026-12-11)'을 지어낸 숫자로 보고 다시 쓰게 해 '내일은 못 본다'가 빠졌다)
    facts: list[str] = [when, days, g_text, _SYSTEM_FACTS, *past_text[-6:]]  # 최근 세 턴의 값은 '아까보다'처럼 다시 말할 수 있다
    errors: list[str] = []  # 조회하지 못한 이유(마지막까지 결과가 없으면 이것이 답이다)
    redo: list[dict[str, Any]] = []  # 다시 쓰게 한 글과 그 이유
    todo: set[str] = set()  # 질문이 함께 물은 것(ASKED)과 그중 조회한 것
    covered: set[str] = set()

    def left() -> list[str]:
        return [k for k in ASKED if k in todo - covered]

    ran: set[tuple[str, str]] = set()  # 조회한 (종류, 곳)
    skipped: list[tuple[str, str]] = []  # 한도 때문에 조회하지 않은 (종류, 곳)
    refused: set[str] = set()  # 칸이 맞지 않아 되돌린 종류. 묻지 않은 추이를 적어 둔 것일 수 있어 못 봤다고 알리지 않는다(12-10 운영: '새로 넘은 굴뚝'에 추이)

    def unseen() -> list[tuple[str, str]]:
        """한도·시간 때문에 못 본 것. 화면이 대상을 묻는 중이면 채운 뒤에 이어 답하므로 없다."""
        if out.get("form") or out.get("pick"):
            return []
        miss = [x for x in dict.fromkeys(skipped) if x not in ran]
        return miss + [(k, "") for k in left() if k not in refused | {m for m, _w in miss}]

    looked: list[str] = []  # 이번 질문에서 조회한 결과(답만 쓰는 호출에 넘긴다)
    answer, n_tools, said_without, rewritten, shortened = "", 0, False, False, False

    def take(res: Any, said: str, plan: dict[str, Any] | None) -> str:
        """결과 하나를 화면(out)·대조(facts)에 넣고 모델이 볼 글을 돌려준다."""
        must = must_say(res.to_dict())  # 행을 줄이기 전에
        if len(res.rows or []) > SHOW_ROWS:  # 화면과 모델이 같은 행을 본다
            res.summary = {**(res.summary or {}), "n_rows_total": (res.summary or {}).get("n_rows_total") or len(res.rows)}
            res.notices.append(f"전체 {res.summary['n_rows_total']}행 중 앞 {SHOW_ROWS}행만 보입니다.")
            res.rows = res.rows[:SHOW_ROWS]
        done.append(res)
        out["results"].append(res.to_dict())
        out.setdefault("plans", []).append(plan)
        if _law_found(res):
            return LAW_SHOWN
        if _MEASURE in (BACKGROUND.get(res.tool) or ""):
            facts.append(STAGE_TEXT)
        facts.append(_for_model(res, said, must))
        return facts[-1]

    def runs() -> str:
        """넘은 횟수를 따지는 법령을 찾았고 굴뚝 하나를 보고 있으면, 그 굴뚝의 최근 7일 초과 횟수(12-10: 4회 이어 넘은 굴뚝을 '한 번의 초과'라고 했다)."""
        from app.tools.core import stack_refs

        keys = {r.get("stack_key") for x in done if x.tool == "now_status" for r in x.rows or []}
        name = next((label for label, _t in stack_refs(db, list(keys)).values()), "") if len(keys) == 1 else ""
        if not name or any(x.tool == "events" for x in done):
            return ""
        [(tool, args)] = inner_calls("data_query", {"metric": "events", "target": name, "last_hours": 168})
        asked = out.get("form"), out.get("pick")
        res = _run_tool(tool, args, inp, ctx, tr, out, question=g_text)
        out["form"], out["pick"] = asked  # 곁들인 조회가 화면에 묻지 않게
        if res is None or res.status not in ("ok", "empty"):
            return ""
        counted.append(res)
        return RUNS + take(res, render(res), getattr(res, "_plan", None))

    def wrong(text: str) -> tuple[list[str], set[int]]:
        """(모델에게 줄 이유, 빼야 할 줄)."""
        lines, known = text.split("\n"), "\n".join(facts)
        nums = {n: bad for n, x in enumerate(lines) if (bad := unsupported(x, known))}
        bad = misplaced(text, out["results"], "\n".join([g_text, *past_text[-6:]])) if done else []
        law = uncited_law(text, known) if done else []
        why = [f"조회 결과에 없는 숫자가 있다: {', '.join([x for xs in nums.values() for x in xs][:5])}"] if nums else []
        why += [f"'{lines[n].strip()[:60]}': {x}" for n, x in bad] + [f"'{lines[n].strip()[:60]}': 찾지 않은 법령이다" for n in law]
        return why, {*nums, *law, *(n for n, _x in bad)}

    counted: list[Any] = []
    law_down = False  # 법령 검색이 실패했다
    judged = False  # 넘은 횟수를 따지는 법령을 찾았다
    if filled is not None:  # 폼을 채운 뒤: 처음 질문 + 채운 결과로 시작한다
        out["plan"] = {"card": filled.plan["tool"], "args": filled.plan["args"]}
        more = _filled_text(filled, take(filled.result, render(filled.result), filled.plan))
        facts.append(more)
        looked.append(more)
        messages[-1] = {"role": "user", "content": [{"text": f"{when}\n{g_text}\n\n{more}"}]}
    fixed = getattr(inp, "fixed", None) if filled is None else None
    for turn in range(MAX_TURNS):
        spent = time.perf_counter() - t0
        late = turn > 0 and spent > time_budget_s()
        if late and (not done or spent > time_budget_s() + WRITE_GRACE_S):
            tr.add("code", "시간 상한", "모델을 더 부르지 않음")
            break
        last = late or turn == MAX_TURNS - 1  # 이 뒤로는 모델을 부르지 않는다
        use, must = tools, turn == 0 and filled is None or bool(left())  # 남은 것이 있으면 답하기 전에 조회하게 한다
        if done and (last or n_tools >= MAX_TOOLS):  # 조회를 더 할 수 없는 호출: 도구를 빼고 답만 쓰게 한다(12-10: 마지막 호출까지 조회만 해 답 글이 없었다)
            use, must = [], False
            tr.add("code", "답 쓰기", "시간 상한" if late else "조회 끝")
            messages = [*[{**m, "content": [c for c in m["content"] if "cachePoint" not in c]} for m in past],
                        {"role": "user", "content": [{"text": "\n\n".join([f"{when}\n{g_text}", *looked, WRITE_NOW + CODE_UNSEEN])}]}, *redo]
        t1 = time.perf_counter()
        pinned = turn == 0 and bool(fixed)
        try:
            if pinned:  # 첫 화면 브리핑 질문: 모델이 고르지 않고 정해 둔 조회로 시작한다(app/briefing.py). 답 글은 다음 호출에서 모델이 쓴다
                resp = _pinned(fixed)
            else:
                try:
                    resp = _converse(bedrock, model_id, SYSTEM, messages, use, must_use_tool=must, max_tokens=ANSWER_TOKENS)
                except Exception as e:  # noqa: BLE001 대화 캐시 지점이 거부되면 빼고 한 번 더
                    if "cache" not in str(e).lower():
                        raise
                    messages = [{**m, "content": [c for c in m["content"] if "cachePoint" not in c]} for m in messages]
                    resp = _converse(bedrock, model_id, SYSTEM, messages, use, must_use_tool=must, max_tokens=ANSWER_TOKENS)
        except Exception as e:  # noqa: BLE001
            out["model_down"] = type(e).__name__
            tr.add("bedrock", f"모델 {turn + 1}", f"실패({type(e).__name__})")
            break
        u = resp.get("usage", {})
        led.tokens_in += int(u.get("inputTokens", 0))
        led.tokens_cache += int(u.get("cacheReadInputTokens", 0))
        led.tokens_write += int(u.get("cacheWriteInputTokens", 0))
        led.tokens_out += int(u.get("outputTokens", 0))
        parts = resp["output"]["message"]["content"]
        text = " ".join(p["text"] for p in parts if "text" in p).strip()
        uses = [p["toolUse"] for p in parts if "toolUse" in p]
        cut = resp.get("stopReason") == "max_tokens"
        if cut:
            tr.add("code", "답 길이", f"{ANSWER_TOKENS}토큰에서 끊김")
        shown = "; ".join(_call_text(x) for x in uses) or "답 글"
        led.calls.append({"n": turn + 1, "purpose": "fixed" if pinned else "loop", "tools": [{"tool": x["name"], "args": x.get("input") or {}} for x in uses], "text": _cut(mask_pii(text), 300),
                          "usage": {"in": int(u.get("inputTokens", 0)), "cache_read": int(u.get("cacheReadInputTokens", 0)), "cache_write": int(u.get("cacheWriteInputTokens", 0)),
                                    "out": int(u.get("outputTokens", 0))}})
        if pinned:
            tr.add("code", "고정 조회", f"첫 화면 브리핑 질문: {shown}")
        else:
            tr.add("bedrock", f"모델 {turn + 1}", f"{shown} · {int((time.perf_counter() - t1) * 1000)}ms · 입력 {u.get('inputTokens', '?')}(캐시 {u.get('cacheReadInputTokens', 0)})")
        if cut and (uses or not shortened and not last):  # 끊긴 글·끊긴 도구 칸은 쓰지 않는다
            shortened = True
            redo = [{"role": "assistant", "content": [{"text": text or "(끊김)"}]},
                         {"role": "user", "content": [{"text": "[답 검사] 글이 길어 끊겼다. " + ("도구를 나눠 다시 부른다." if uses else "물은 것마다 핵심만 남겨 절반 길이로 처음부터 다시 쓴다. 목록은 앞 5개만 쓰고 전체 개수를 적는다. 검사 이야기는 하지 않는다.")}]}]
            messages += redo
            redo = [] if uses else redo
            continue
        if not uses:
            if cut:  # 다시 써도 끊겼다: 온전한 줄까지만
                text = text.rpartition("\n")[0].rstrip()
                text += "\n\n답이 길어 여기까지 적었습니다. 나머지는 아래 표를 보시거나 나눠서 물어 주십시오." if text else ""
            if law_down or any(_law_found(r) for r in done):
                text = measured_only(text, out["results"])
            only_law = bool(done) and all(_law_found(r) for r in done)  # 붙일 법령 글이 답의 전부다
            why = [] if only_law else wrong(text)[0]
            if filled is not None and not says_any(text, filled.result.to_dict()):
                why.append("사용자가 정한 대상의 지금 값을 아직 말하지 않았다")
            if text and why and not only_law and not rewritten and not last:
                rewritten = True
                tr.add("code", "답 검사", f"{' / '.join(why[:3])} → 다시 쓰게 함")
                if uncited_law(text, "\n".join(facts)) and not any(_law_found(r) for r in done) and n_tools < MAX_TOOLS:
                    todo.add("law")  # 법령을 물었는데 찾지 않고 썼다: 찾게 한다
                redo = [{"role": "assistant", "content": [{"text": text}]},
                        {"role": "user", "content": [{"text": f"[답 검사] {'. '.join(why[:5])}. " + ("법령을 doc_search_law로 찾은 뒤 답한다." if left() else f"결과에 있는 그 굴뚝·그 물질의 값만 써서 처음 질문의 답을 다시 쓴다. {CODE_UNSEEN} 검사 이야기는 하지 않는다.")}]}]
                messages += redo
                continue
            answer = text
            break
        if len(uses) == 1 and uses[0]["name"] == "no_lookup" and not _asks_target(uses[0]) and not left():
            msg = str((uses[0].get("input") or {}).get("message") or "").strip()
            bad = _untold(uses[0].get("input") or {}, "\n".join([*facts, *past_text, guide]))
            if msg and not bad:
                answer, said_without = msg, True
                tr.add("code", "조회 없이 답", str((uses[0].get("input") or {}).get("reason") or "-"))
                break
        messages.append({"role": "assistant", "content": parts})
        results, redo = [], []
        todo |= {k for x in uses if isinstance(v := (x.get("input") or {}).get("asked"), list) for k in v if k in ASKED}
        items: dict[str, set[str]] = {}  # 같은 곳에 서로 다른 물질을 따로 건 부름(같은 물질 되풀이는 아님)
        for x in uses:
            if x["name"] == "data_status" and (t := str((x.get("input") or {}).get("target") or "")) and (it := (x.get("input") or {}).get("item")):
                items.setdefault(t, set()).add(str(it))
        split = {t for t, v in items.items() if len(v) > 1}
        for i, x in enumerate(uses):
            if x["name"] == "data_status" and (x.get("input") or {}).get("target") in split:  # 같은 곳을 물질별로 나눠 부르면 재는 물질이 빠진다(12-15 R34: 먼지·NOx·SOx로 나눠 HCl이 빠짐)
                tr.add("code", "칸 검사", f"data_status: {SPLIT_ITEMS}")
                refused.add(_what(x)[0])
                results.append(_reply(x, SPLIT_ITEMS, error=True))
                continue
            if x["name"] == "no_lookup" and not _asks_target(x):
                results.append(_reply(x, "조회하지 않은 숫자가 있거나 message가 비었다. 해당하는 조회 도구를 부른다." if len(uses) == 1 else "다른 도구와 함께 쓰지 않는다. 조회 결과로 답한다.", error=True))
                continue
            if n_tools >= MAX_TOOLS:
                skipped.append(_what(x))
                results.append(_reply(x, TOO_MANY, error=True))
                continue
            try:
                calls = inner_calls(x["name"], x.get("input") or {})
            except BadCall as e:
                tr.add("code", "칸 검사", f"{x['name']}: {e}")
                refused.add(_what(x)[0])
                results.append(_reply(x, str(e), error=True))
                continue
            kind = covers(x["name"], x.get("input") or {})
            # 종류마다 한 번은 본다: 아직 안 본 종류(질문이 물은 것, 이번에 함께 부른 것)의 몫을 남긴다(12-10: 곳마다 사업장 정보를 보다 한도를 다 써 예측·법령을 못 봤다)
            rest = {*left(), *({_what(u)[0] for u in uses[i:] if u["name"] != "no_lookup"} - {k for k, _w in ran})}
            if _what(x)[0] not in rest and n_tools + len(rest) >= MAX_TOOLS:
                skipped.append(_what(x))
                results.append(_reply(x, RESERVED, error=True))
                continue
            n_tools += 1
            ran.add(_what(x))
            bodies, failed = [], 0
            for tool, args in calls:
                asked = out.get("form"), out.get("pick")  # 화면은 한 번에 하나만 묻는다: 먼저 나온 것을 남기고, 다음 것은 채운 뒤에 묻는다
                res = _run_tool(tool, args, inp, ctx, tr, out, docs=docs, guardrail=guardrail, question=args["query"] if tool == "search_law" else g_text)
                # 검색·요약 모두 법령 부분(검색어)만 본다. 12-11에 요약에 사용자 질문 전체를 주었더니 섞인 질문 10개 중 7개에서
                # '측정값은 이 서비스에서 답하지 않습니다'처럼 법령이 아닌 부분을 말했고, 지시문으로 자리를 알려도 7개 그대로였다
                if res is None or (res.status == "needs_input" and res.needs):
                    if any(asked):
                        out["form"], out["pick"] = asked
                    elif res is not None:  # 이름 후보를 고르게 한다
                        np_ = getattr(res, "_plan", None) or {"tool": tool, "args": args}
                        out["pick"] = {"plan": _pick_plan(_to_plan(np_["tool"], np_["args"])), "message": res.needs["message"], "options": res.needs["options"]}
                    bodies.append(ASKING)
                    continue
                said = render(res)
                if res.status == "error":  # 모델이 이유를 보고 고쳐 부른다. 화면에는 결과로 내지 않는다
                    failed += 1
                    errors.append(said)
                    if tool == "search_law":  # 늦거나 끊긴 법령 검색을 다시 기다리지 않는다. 못 찾은 법령은 코드가 알린다
                        covered.add("law")
                        law_down = True
                        said += " 다시 부르지 않는다. 법령·처분은 쓰지 않고 조회한 나머지만 답한다. 법령을 확인하지 못했다는 안내는 화면이 붙인다."
                    facts.append(said)
                    bodies.append(said)
                    continue
                bodies.append(take(res, said, getattr(res, "_plan", None)))
                if out["plan"] is None:
                    out["plan"] = _to_plan(tool, args)
            results.append(_reply(x, "\n".join(bodies), error=failed == len(calls)))
            if kind and failed < len(calls):
                covered.add(kind)
                judged |= kind == "law" and bool(set((x.get("input") or {}).get("situation") or []) & set(JUDGED))
            looked.append("[조회 결과] " + "\n".join(bodies))
        # 법령 부분 확인(12-11, app/law_check): 첫 차례에 측정값만 보고 법령은 부르지 않았으면, 사용자의 말에 법령 부분이 있는지 한 번 묻고 있으면 남은 조회로 표시한다
        if (turn == 0 and filled is None and not fixed and docs is not None and law_check.enabled() and not law_down and n_tools < MAX_TOOLS
                and any(x["name"] in DATA_TOOLS for x in uses) and not any(x["name"] == "doc_search_law" for x in uses)
                and "law" not in todo | covered and not (out.get("form") or out.get("pick"))):
            if part := _law_part(g_text, bedrock, model_id, led, tr, _last_turn(past), "\n".join(render(r) for r in done)[:SEEN_MAX]):
                todo.add("law")  # 아래 남은 조회(left)가 다음 차례에 법령을 부르게 한다. 끝까지 안 부르면 못 본 것으로 알린다
                results.append({"text": LAW_LEFT.format(part=part)})
        if (out.get("form") or out.get("pick")) and not done:  # 물을 것뿐이다: 모델을 더 부르지 않는다. 남은 부분은 채운 뒤 처음 질문으로 이어 답한다
            break
        if (rest := left()) and not (out.get("form") or out.get("pick")):
            tr.add("code", "남은 조회", "·".join(ASKED[k].split("(")[0] for k in rest))
            results.append({"text": f"[아직 조회하지 않은 것] {', '.join(ASKED[k] for k in rest)}. 답하기 전에 모두 조회한다. 여러 곳이면 첫 곳만 본다."})
        elif rest:  # 화면이 대상을 묻고 있다: 남은 것은 채운 뒤에
            todo.clear()
        if judged and (more := runs()):
            results.append({"text": more})
            looked.append(more)
        messages.append({"role": "user", "content": results})
        if last:
            tr.add("code", "반복 한도", f"모델 {turn + 1}회")
            break

    law = law_block(done)
    if law_down:  # 찾지 못한 법령을 모델이 기억으로 쓴다(12-10 운영: 원문에 없는 '2차 과태료'). 조회한 것이 없으면 실패했다는 말뿐이다
        answer, said_without = (measured_only(answer, out["results"]) if done else ""), False
    if law and counted:
        law = f"{_runs_text(counted[0])}\n\n{law}"
    code_text = "\n\n".join(dict.fromkeys(render(r) for r in done if not _law_found(r) and r not in counted)) or "\n".join(dict.fromkeys(errors))
    out["result"] = out["results"][0] if out["results"] else None
    out["_done"] = list(done)  # run이 꼬리물기를 고르는 데만 쓰고 지운다
    if (out.get("form") or out.get("pick")) and not done:
        return {**out, "text": ""}  # 묻는 말은 run이 붙인다
    if law and all(_law_found(r) for r in done):
        answer, said_without = "", False
    elif law and answer.strip(" .*") == "없음":
        answer = code_text
    tail = "\n\n".join(x for x in (LAW_DOWN if law_down and done and not law else "", unseen_text(unseen())) if x)
    if not answer:
        if code_text or law:
            out["status"] = "partial" if out.get("model_down") and code_text else "ok"
            if law and not code_text:
                out["answer_by"] = "model"  # 법령 요약도 모델이 쓰고 코드가 숫자·인용을 확인한 글이다
            return {**out, "text": "\n\n".join(x for x in (_with_law(code_text, law), tail) if x)}
        out["status"] = "unavailable" if out.get("model_down") else "apology"
        return {**out, "text": MODEL_DOWN if out.get("model_down") else CANNOT_TEXT["unclear"]}
    why, cut = [], set()
    if not said_without and answer != code_text:  # no_lookup은 위에서 앞 대화 전체와 대조했다
        answer = unpair(answer, out["results"])
        why, cut = wrong(answer)
    if not cut:
        tr.add("code", "답 검사", "통과" if done else "도구 없이 쓴 글")
    else:  # 다시 쓰게 해도 남은 줄
        lines = answer.split("\n")
        whole = not done or 2 * len(cut) > sum(bool(x.strip()) for x in lines)
        tr.add("code", "답 검사", f"{' / '.join(why[:3])} → " + ("코드 문장으로" if whole else f"{len(cut)}줄을 뺌"))
        law_cut = not law and done and uncited_law(answer, "\n".join(facts))
        if law_cut and "law" not in {k for k, _w in unseen()}:
            tail = tail if law_down else unseen_text([*unseen(), ("law", "")])
        note = "" if whole or law_cut else "확인하지 못한 값은 뺐습니다. 나머지 값은 아래 표에 있습니다."
        answer = (code_text or CANNOT_TEXT["unclear"]) if whole else "\n".join(x for i, x in enumerate(lines) if i not in cut).strip()
        answer = "\n\n".join(x for x in (answer, note) if x)
    if filled is not None and not says_any(answer, filled.result.to_dict()):  # 다시 쓰게 해도 빠졌다
        answer = f"{render(filled.result)}\n\n{answer}"
    if leaks_prompt(answer, f"{_SYSTEM_FACTS}\n{guide}"):
        tr.add("code", "출력 검사", "시스템 프롬프트를 옮긴 글을 막음")
        return {**out, "status": "blocked", "text": LEAK_REPLY}
    if not done and guardrail is not None:
        try:
            r3 = guardrail.check("OUTPUT", answer)
            answer = r3.text_out
            tr.add("guardrail", "가드레일 출력", "차단" if r3.blocked else "통과")
        except Exception as e:  # noqa: BLE001
            tr.add("guardrail", "가드레일 출력", f"호출 실패({type(e).__name__})")
    out["status"] = "ok"
    out["answer_by"] = "model"
    out["text"] = "\n\n".join(x for x in (_with_law(tidy(answer), law), "" if said_without else tail) if x)
    return out
