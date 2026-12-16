"""답 쓰기 system(app/answer_prompt.py, 12-08 B-3): 배경 지식의 숫자가 코드 상수와 같고, 12-05·12-08 결정이 들어 있는지."""

from __future__ import annotations

from app.answer_prompt import BACKGROUND, SYSTEM, WRITING
from app.tools.core import LAG_NOTICE_HOURS, LATEST_LABEL


def test_background_numbers_come_from_code_constants():
    from app.tools.core import STAGE_TEXT

    assert STAGE_TEXT in BACKGROUND and "주의 70% 이상 80% 미만" in STAGE_TEXT  # 단계 정의는 한 글(12-14: 도구 설명·결과 배경과 같게)
    assert f"'지금' = {LATEST_LABEL}" in BACKGROUND and f"{LAG_NOTICE_HOURS}시간 넘게 늦으면" in BACKGROUND
    assert "'위험한 곳'은 위험 이상(위험·초과)" in BACKGROUND  # 12-08 결정 C-4


def test_writing_rules_hold_the_decisions():
    assert "[사실]에 있는 것만" in WRITING and "시스템이 답 끝에 그대로 붙인다" in WRITING  # 안내·기준 시각은 코드가 붙인다
    assert "표는 그리지 않는다" in WRITING and "표(|)" in WRITING  # 12-08: 표는 도구가, 화면이 그린다
    assert "서두" in WRITING  # 12-05: 서두 요약 금지
    assert SYSTEM.startswith(BACKGROUND) and len(SYSTEM) < 3000  # 캐시되는 앞부분, 짧게
