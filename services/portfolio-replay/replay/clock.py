"""기록 재생 시계. 화면(smokestack-guard-web-v3/src/replay/clock.ts)과 같은 규칙이다. 둘을 함께 고친다.

수집이 끝나 새 측정값이 없다. 2026-12-10(목)~12-16(수) 7일의 실제 기록을 접속한 요일과 시각에 맞춰 되풀이한다.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

KST = timedelta(hours=9)
START = datetime(2026, 12, 10)  # 목요일 00:00 KST
WEEK = timedelta(days=7)
SLOT = timedelta(minutes=30)
PUBLISH_DELAY = timedelta(minutes=17)  # 새 칸은 운영 때처럼 매시 :17, :47에 나타난다


def replay_now(real_utc: datetime | None = None) -> datetime:
    """재생 중인 12월의 같은 요일, 같은 시각(KST, 시간대 없는 값)."""
    kst = (real_utc or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None) + KST
    return START + (kst - START) % WEEK


def latest_slot(now: datetime) -> datetime:
    """그 시각에 보일 가장 최근 측정 칸."""
    t = now - PUBLISH_DELAY
    return t - (t - datetime(2026, 1, 1)) % SLOT
