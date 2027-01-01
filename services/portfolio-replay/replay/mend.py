"""모델이 고른 조회를 질문의 말과 맞춘다. 운영 때보다 작은 모델(Nova 2 Lite)이 실제 시험에서 틀린 것만 고친다(2027-01-01, 질문 22개).

- '90% 넘은'을 초과 단계(100% 이상)로 찾던 것 → 말한 %로 찾는다
- '○○발전본부 6'을 사업장 전체로 찾던 것 → 6번 굴뚝으로 찾는다
- 법령을 물었는데 사용법 안내를 부르던 것 → 법령만 찾는다
- '가장 많이 넘은'을 횟수로, '잦았던 사업장'을 굴뚝으로 세던 것 → 기준 대비 최고값으로, 사업장으로
- '그 굴뚝'을 이름으로 찾던 것 → 어느 굴뚝인지 묻는다
- 저장된 예측이 없는데 '아직 없다, 곧 나온다'고 쓰던 것 → 정해 둔 글로 답한다
- 70.98%를 71%나 70.9%로 옮겨 답 검사에 걸리던 것 → 표의 값으로 되돌린다
- 적어 둔 법령 답이 있는데 긴 글을 쓰다 끊기던 것 → 모델에게 쓰게 하지 않는다
- '1+1은?'처럼 서비스와 무관한 질문에 답하던 것 → 조회 없이 쓰는 글은 정해 둔 글만 보인다
"""
from __future__ import annotations

import re
from typing import Any

from replay.law_answers import topic

NO_PREDICTION = ("이 사이트는 수집이 끝난 기록을 되풀이해 보여 주는 곳이라, 운영 때의 AI 예측 결과와 판정 근거가 남아 있지 않습니다. 그래서 예측이나 판정 근거를 묻는 질문에는 답할 수 없습니다. "
                 "AI 사전 예측 화면의 내용은 가상의 예시입니다.\n\n재생 시각에 이미 위험하거나 기준을 넘은 곳은 \"지금 위험 단계 이상인 곳 알려줘\"처럼 물으시면 실제 기록에서 찾아 드립니다.")
OUT_OF_SCOPE = "굴뚝 측정값과 대기 법령에 관한 질문만 답할 수 있습니다. \"지금 기준 넘은 곳 알려줘\"나 \"초과부과금은 어떻게 계산해?\"처럼 물어봐 주십시오."
NO_EMISSION = "배출량(농도에 유량을 곱한 값)은 유량 자료가 없어 볼 수 없습니다. 농도와 기준 대비 %로 물어봐 주십시오."

_PCT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|퍼센트|프로)\s*(?:를|을|보다|도|가)?\s*(이상|넘|초과|미만|이하|아래|안\s*넘|못\s*넘)")
_N = r"(\d{1,3}(?:-\d{1,2})?)"
_HAS_CODE = re.compile(r"\d\s*번|굴뚝\s*\d|\d\s*호")
_TAIL = re.compile(r"^(.*\S)\s+" + _N + r"$")
_USAGE = re.compile(r"사용법|어떻게\s*(?:써|쓰|사용)|(?:뭘|무엇을|뭐)\s*(?:물어|할)|할\s*수\s*있")
_LAW = re.compile(r"정도검사|형식승인|과태료|벌금|벌칙|부과금|처분|법령|시행령|시행규칙|별표|고시")
_THAT = re.compile(r"^(?:그|이|저|해당|거기|여기)\s*(?:굴뚝|사업장|곳)?$")
_ROWS = re.compile(r"^.*(?:화면에 보인 행|행 중 앞 \d+행).*$\n?", re.M)
_HELP = re.compile(r"어떻게|사용|도움|도와|기능|화면|메뉴|질문|물어|서비스|챗봇|모키|뭐\s*하|할\s*수")
_ALSO = re.compile(r"지금|현재|오늘|어제|지난|최근|몇\s*곳|어디")
_NUM = re.compile(r"(?<!\d|\.|,)\d[\d,]*(?:\.\d+)?")
_NEAR_PCT = re.compile(r"(?<!\d|\.|,)(\d{2}(?:\.\d)?)(\s*%)")
_MEANING = re.compile(r"뭐|뭔|무엇|무슨|뜻|이란|란\?|정의")


def _squeeze(s: str) -> str:
    return re.sub(r"\s+", "", s)


def fix_percent(question: str, a: dict[str, Any]) -> None:
    """질문이 %를 하나 말했으면 단계 이름이 아니라 그 %로 거른다."""
    said = _PCT.findall(question)
    if len(said) != 1 or a.get("compare_to") or not (str(a.get("metric", "")).endswith("_ratio") or a.get("metric") in ("stage_count", "events")):
        return
    pct, way = float(said[0][0]), _squeeze(said[0][1])
    for k in ("stage", "not_stage", "at_least_pct", "below_pct"):
        a.pop(k, None)
    a["at_least_pct" if way in ("이상", "넘", "초과") else "below_pct"] = int(pct) if pct == int(pct) else pct
    if a["metric"] == "stage_count":
        a["metric"] = "latest_ratio"


def fix_target(question: str, a: dict[str, Any], sites_with_number: set[str]) -> None:
    """이름 바로 뒤에 말한 번호를 굴뚝 번호로 붙인다. 이름이 원래 숫자로 끝나는 사업장은 그대로 둔다."""
    name = str(a.get("target") or "").strip()
    if not name or _HAS_CODE.search(name) or any(s in _squeeze(question) or s == _squeeze(name) for s in sites_with_number):
        return
    if m := _TAIL.match(name):
        a["target"] = f"{m.group(1)} {m.group(2)}번 굴뚝"
    elif m := re.search(re.escape(name.split()[-1]) + r"\s*(?:굴뚝\s*)?" + _N + r"(?!\d|\.|개|곳|월|일|시|분|주|년|회|등|위|%|퍼|프로|ppm)", question):
        a["target"] = f"{name} {m.group(1)}번 굴뚝"


def fix_ranking(question: str, a: dict[str, Any]) -> None:
    if a.get("metric") not in ("events", "events_new", "missing"):
        return
    if re.search(r"(?:가장|제일)\s*(?:많이|크게|심하게)\s*(?:넘|초과)", question) and not re.search(r"자주|잦|횟수|몇\s*번", question) and a["metric"] != "missing":
        a.update(metric="max_ratio", stage="초과")  # 넘은 곳만 봐야 곳 수도 넘은 곳의 수가 된다
        for k in ("not_stage", "order_by", "sort"):
            a.pop(k, None)
    elif re.search(r"사업장", question) and "굴뚝" not in question and not a.get("target") and a.get("by") in (None, "", "stack") and a["metric"] == "events":
        a["by"] = "site"


def fix_use(question: str, u: dict[str, Any], sites_with_number: set[str], first: bool = False) -> None:
    a = u["input"]
    if u["name"] == "service_guide" and a.get("topic") == "how_to" and not (_HELP.search(question) or _LAW.search(question)):
        u.update(name="no_lookup", input={"reason": "out_of_scope", "message": OUT_OF_SCOPE})
        return
    if u["name"] == "no_lookup" and a.get("reason") != "need_target" and (first or a.get("reason") != "about_previous"):  # 모델이 쓴 글은 보이지 않는다
        u["input"] = {"reason": "out_of_scope", "message": NO_EMISSION if "배출량" in question else OUT_OF_SCOPE}
        return
    if a.get("region") in ("전국", "대한민국", "한국"):
        del a["region"]
    if _THAT.match(str(a.get("target") or "")):
        u.update(name="no_lookup", input={"reason": "need_target"})
        return
    fix_target(question, a, sites_with_number)
    if u["name"] == "data_query":
        fix_percent(question, a)
        fix_ranking(question, a)
    if u["name"] == "service_guide" and a.get("topic") == "how_to" and _LAW.search(question) and not _USAGE.search(question):
        u.update(name="doc_search_law", input={"question": question})
    elif u["name"] == "doc_search_law" and topic(question):  # 적어 둔 답이 있는 질문은 모델이 바꾼 말이 아니라 물은 말로 찾는다
        u["input"] = {"question": question}


def mend(question: str, content: list[dict[str, Any]], sites_with_number: set[str], first: bool = False) -> list[dict[str, Any]]:
    """모델 답의 도구 호출 부분을 고친다. 글에서는 표의 행 수를 옮긴 줄만 뺀다."""
    content = [{**c, "text": _ROWS.sub("", c["text"])} if "text" in c else c for c in content]
    if any(c["toolUse"]["name"] == "doc_search_law" for c in content if "toolUse" in c):
        def extra(u: dict[str, Any]) -> bool:
            about = (u.get("input") or {}).get("topic")
            return u["name"] == "service_guide" and (about == "how_to" and not _USAGE.search(question) or about == "tms" and not _MEANING.search(question))

        content = [c for c in content if "toolUse" not in c or not extra(c["toolUse"])]
    for c in content:
        if isinstance(c.get("toolUse", {}).get("input"), dict):
            fix_use(question, c["toolUse"], sites_with_number, first)
    return content


def only_prediction(messages: list[dict[str, Any]]) -> bool:
    """방금 조회한 것이 AI 예측뿐이고 더 볼 것도 없나."""
    if len(messages) < 2 or not (last := messages[-1]["content"]) or any("toolResult" not in c for c in last):
        return False
    uses = [c["toolUse"]["name"] for m in messages for c in m["content"] if "toolUse" in c]
    return bool(uses) and set(uses) == {"ai_prediction"}


def only_guide(messages: list[dict[str, Any]]) -> bool:
    """방금 본 것이 서비스 안내나 용어 설명뿐인가. 그 글을 그대로 보인다(모델이 무관한 답을 덧붙였다)."""
    if len(messages) < 2 or not any("toolResult" in c for c in messages[-1]["content"]):
        return False
    return {c["toolUse"]["name"] for m in messages for c in m["content"] if "toolUse" in c} == {"service_guide"}


def only_prepared_law(question: str, messages: list[dict[str, Any]]) -> bool:
    """적어 둔 법령 답 하나로 끝나는 질문인가. 지금 값까지 함께 물은 것은 아니다."""
    if not topic(question) or _ALSO.search(question) or len(messages) < 2 or not any("toolResult" in c for c in messages[-1]["content"]):
        return False
    return {c["toolUse"]["name"] for m in messages for c in m["content"] if "toolUse" in c} == {"doc_search_law"}


def exact_percent(text: str, known: str) -> str:
    """결과에 없는 %가 결과의 값 하나를 반올림하거나 자른 것이면 그 값으로 되돌린다(71% → 70.98%). 어느 값인지 갈리면 그대로 둔다."""
    vals = {float(x.replace(",", "")) for x in _NUM.findall(known)}

    def fix(m: re.Match[str]) -> str:
        x, d = float(m[1]), len(m[1].partition(".")[2])
        if x in vals or x in (70, 80, 90, 100):  # 단계의 경계는 값이 아니다
            return m[0]
        near = [v for v in vals if v != int(v) and (round(v, d) == x or int(v * 10**d) == round(x * 10**d))]
        return f"{near[0]:g}{m[2]}" if len(near) == 1 else m[0]

    return _NEAR_PCT.sub(fix, text)


def must_say_more(d: dict[str, Any]) -> list[str]:
    """답에 꼭 넣을 것에 더한다(app/loop_agent.py의 must_say 뒤에 붙인다)."""
    rows, s, out = d.get("rows") or [], d.get("summary") or {}, []
    if s.get("condition") and rows and all(r.get("grade") in ("주의", "경고", "위험") for r in rows):
        out.append("이 목록에는 기준(100%)을 넘은 곳이 없다. 기준을 넘었다고 쓰지 않는다")
    if d.get("tool") in ("events", "missing") and rows and int(s.get("n_rows_total") or 0) > len(rows):
        out.append("표는 앞부분만 보인 것이다. 표에 보인 행 수를 '모두 몇 곳'으로 말하지 않는다. 맨 끝 행과 값이 같은 곳이 더 있을 수 있다")
    if d.get("tool") == "missing" and len(rows) > 1 and (top := rows[0].get("n_slots")) and (n := sum(r.get("n_slots") == top for r in rows)) > 1:
        out.append(f"맨 위 {n}곳{' 이상' if n == len(rows) else ''}은 {top}칸으로 같다. 한 곳만 가장 많았다고 쓰지 않는다. 굴뚝 번호를 '1부터 15까지'처럼 묶지 않고 표에 있는 번호만 쓴다")
    return out


def question_of(messages: list[dict[str, Any]]) -> str:
    """이번 질문. 사용자 말 가운데 '지금: 날짜'로 시작하는 마지막 것이다(app/loop_agent.py의 when)."""
    for m in reversed(messages):
        for c in m["content"]:
            if m["role"] == "user" and str(c.get("text", "")).startswith("지금: "):
                return c["text"].partition("\n")[2]
    return ""
