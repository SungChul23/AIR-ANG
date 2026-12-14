"""법령 부분 확인(12-11): 섞인 질문에서 법령이 빠지지 않게 하는 안전망.

반복형 에이전트가 첫 차례에 측정값 도구만 부르고 법령은 부르지 않았을 때, 사용자의 말에 법령 부분이 있는지 한 번 묻는다.
있으면 부르는 쪽(app/loop_agent)이 '법령이 남았다'고 표시하고, 남은 조회 장치가 메인에게 법령을 찾게 한다(검색은 메인이 한 번만).
- 12-11 실측: 처음에는 코드가 그 부분으로 직접 찾았는데, 메인이 다음 차례에 또 찾아 법령이 두 번 붙었고 상황 칸 없는 검색이라 질도 낮았다(X1·X3).

- 배경: 12-11 구조 비교 실측에서 섞인 질문(가장 초과한 굴뚝 + 몇 시간이면 벌금)은 구조와 관계없이 법령 부분이 빠졌다.
  메인이 data_query의 asked 칸을 비워 남은 조회(left)가 생기지 않았다. 같은 날 이 확인만 떼어 25문항을 재 보니 25/25 맞았다
  (섞임 5/5 있음, 측정값만 12/12 없음, 법령만 8/8 있음). 결과: specs/d-analytics/326-agent-orchestration/backlog-20261208.md
- 비용: 호출 한 번에 입력 약 1,100토큰(직전 턴·조회 결과를 붙이면 +200~600)(캐시 최소 길이 아래라 캐시 없음), 출력 수십 토큰. 약 $0.0013(추정).
- 끄는 법: LAW_CHECK=0.
"""

from __future__ import annotations

import os
from typing import Any

# 법령 질문의 정의. 한 곳에서 정하고 운영 메인의 doc_search_law 설명(app/loop_tools)·옛 경로 규칙 5(app/prompt)·이 확인이 같은 글을 쓴다
# (12-14: 확인 쪽 정의가 따로 있어 '초과했는데 어떻게 해야 해'가 빠졌다. 운영 메인은 app/prompt가 아니라 app/loop_tools의 설명을 본다)
LAW_USE = "벌금·과태료·부과금, 개선명령, 위반 여부, 신고 기한, 측정기기 관리 의무, 초과했을 때 해야 할 일처럼 법이 정한 것"
LAW_ASKS = "기준·의무·절차·기한·책임·용어 뜻"
LAW_SITUATION = ("측정기기 고장·값이 안 들어옴·점검으로 중단·경고나 초과·교체나 변경 같은 상황을 말하면서 "
                 "'어떻게 해야 해', '해도 돼', '안 하면 어떻게 돼', '신고·보관·선임은 언제까지'처럼 해야 할 일·허용 여부·받는 처분을 묻는 질문")

SYSTEM = (
    "너는 굴뚝 자동측정(TMS) 운영 도우미의 질문 검사기다. 사용자의 말에 법령·고시·규정에 정해진 것을 묻는 부분이 있는지만 본다. 답하지 않는다.\n"
    f"법령 부분: {LAW_USE}을 묻는 말. 법령 단어가 없어도 같다. 특히 {LAW_SITUATION}.\n"
    "법령 부분이 아닌 것: 측정값·순위·추이·초과한 곳·기준 넘은 곳·미수신·예측·AI 판정을 묻는 말, 서비스 화면 사용법과 말뜻, 보고서 만들기.\n"
    "[앞 대화]와 [조회 결과]는 [지금 말]의 '이런 값'·'이 상황'·'응'·'그럼' 같은 가리키는 말이 무엇을 가리키는지 풀 때만 쓴다. "
    "조회 결과에 초과·미수신이 있다는 것만으로는 법령 부분이 아니다. 가리키는 말을 푼 뒤의 [지금 말]이 해야 할 일·처분·의무를 물을 때만 있다. "
    "'응'·'그래'처럼 받는 말은 앞 답이 조치·처분·의무를 알려 줄지 물었을 때만 있다. part는 가리키는 말을 푼 내용으로 적는다."
)
TOOL = {"toolSpec": {"name": "law_part", "description": "법령 부분이 있는지와 그 부분.",
                     "inputSchema": {"json": {"type": "object", "properties": {
                         "has": {"type": "boolean", "description": "법령 부분이 있으면 true."},
                         "part": {"type": "string", "description": "있으면 사용자가 물은 법령 부분만 한 문장으로. 없으면 빈 글."}},
                         "required": ["has", "part"]}}}}
MAX_TOKENS = 120


def enabled() -> bool:
    return os.environ.get("LAW_CHECK", "1") != "0"


def check(bedrock: Any, model_id: str, text: str, before: str = "", seen: str = "") -> tuple[str, dict[str, int]]:
    """(법령 부분 한 문장, 사용량). 없으면 빈 글. 실패는 부르는 쪽이 잡는다(안전망이라 막지 않는다).

    before: 직전 턴(사용자 말 + 답). '응'처럼 앞 제안을 받는 말은 지금 말만으로는 판단할 수 없다(12-14 운영).
    seen: 이번 턴에 조회한 결과. '값이 이런데 어떻게 해야해?'의 상황(초과)은 말이 아니라 결과에 있다(12-14 실측).
    """
    parts = [f"[앞 대화]\n{before}" if before else "", f"[조회 결과]\n{seen}" if seen else ""]
    said = "\n\n".join([*(x for x in parts if x), f"[지금 말]\n{text}"]) if before or seen else text
    resp = bedrock.converse(modelId=model_id, system=[{"text": SYSTEM}], messages=[{"role": "user", "content": [{"text": said}]}],
                            inferenceConfig={"maxTokens": MAX_TOKENS, "temperature": 0},
                            toolConfig={"tools": [TOOL], "toolChoice": {"tool": {"name": "law_part"}}})
    u = resp.get("usage") or {}
    used = {"in": int(u.get("inputTokens", 0)), "out": int(u.get("outputTokens", 0))}
    got = next((p["toolUse"].get("input") or {} for p in resp["output"]["message"]["content"] if "toolUse" in p), {})
    part = str(got.get("part") or "").strip()
    return (part or text) if got.get("has") is True else "", used
