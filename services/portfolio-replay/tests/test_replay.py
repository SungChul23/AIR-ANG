from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

NOW = datetime(2026, 12, 11, 7, 30, tzinfo=UTC)  # 금요일 16:30 KST


def use(name, **args):
    return [{"toolUse": {"toolUseId": "u1", "name": name, "input": args}}]


# ── 시계 (화면 src/replay/replay.test.ts와 같은 경우) ──────────
def test_clock_follows_weekday_and_time():
    from replay.clock import latest_slot, replay_now

    assert replay_now(datetime(2027, 1, 1, 7, 30, tzinfo=UTC)) == datetime(2026, 12, 11, 16, 30)  # 금요일 → 12-11(금)
    assert replay_now(datetime(2027, 1, 6, 14, 59, tzinfo=UTC)) == datetime(2026, 12, 16, 23, 59)
    assert replay_now(datetime(2027, 1, 6, 15, 0, tzinfo=UTC)) == datetime(2026, 12, 10)
    assert latest_slot(datetime(2026, 12, 11, 16, 46, 59)) == datetime(2026, 12, 11, 16, 0)
    assert latest_slot(datetime(2026, 12, 11, 16, 47)) == datetime(2026, 12, 11, 16, 30)
    assert latest_slot(datetime(2026, 12, 10, 0, 5)) == datetime(2026, 12, 9, 23, 30)


# ── 문지기 ────────────────────────────────────────────────────
def test_requests_must_come_through_cloudfront_with_a_visitor_id(call):
    assert call("/agent/catalog/version", method="GET", secret="x")[0] == 403
    assert call("/agent/catalog/version", method="GET", token=None)[0] == 401
    assert call("/agent/catalog/version", method="GET")[0] == 200


# ── 기록 ──────────────────────────────────────────────────────
def test_later_records_are_hidden(lam):
    seen = []
    for latest in (datetime(2026, 12, 11, 16), datetime(2026, 12, 14, 9)):
        lam.rt.conn.set_latest(latest)
        seen.append(lam.rt.conn.query("SELECT max(measured_at) AS t FROM obs.v_valid_measurement")[0]["t"])
    assert seen == [datetime(2026, 12, 11, 16), datetime(2026, 12, 14, 9)]


def test_db_cannot_be_written_or_reach_outside(lam):
    for sql in ("DELETE FROM ref.site", "COPY ref.site TO '/tmp/x.csv'", "SELECT * FROM read_csv('/etc/passwd')", "SET enable_external_access = true"):
        with pytest.raises(Exception):  # noqa: B017
            lam.rt.conn.query(sql)


def _cards(lam):
    """카드 목록의 모든 갈래(운영 시험 test_card_sql_sweep과 같은 방식). 값은 지어낸 자료에 있는 것."""
    from tests_agent import combos, filled, CAT

    from app.tools import catalog as C

    s = lam.rt.conn.query("SELECT fact_manage_nm || ' ' || stack_code AS n FROM ref.v_stack ORDER BY stack_key LIMIT 2")
    real = {"name": s[0]["n"], "name_b": s[1]["n"], "region": "경기", "date": "2026-12-09", "date_a": "2026-12-09", "date_b": "2026-12-08",
            "date_from": "2026-12-08", "date_to": "2026-12-09"}
    site, stack = (lam.rt.conn.query("SELECT site_id, site_id || ':' || stack_code AS t FROM ref.v_stack ORDER BY stack_key LIMIT 1")[0][k] for k in ("site_id", "t"))
    for card in CAT.cards.values():
        if card["readiness"] != "ready" or card.get("engine", "db") != "db":
            continue
        for combo in combos(card):
            args = filled(card, combo)
            args.update({k: v for k, v in real.items() if k in args or (k == "region" and args.get("scope") == "region")})
            if "target" in args:
                args["target"] = stack if ":" in str(args["target"]) or "stack" in str(args.get("scope")) else site
            if C.prepare({"card": card["id"], "args": args}).status == "ok":
                yield {"card": card["id"], "args": args}


def test_every_card_answers(lam, call):
    n, bad = 0, []
    for plan in _cards(lam):
        code, r = call("/agent/card", {"plan": plan})
        n += 1
        if code != 200 or r["result"]["status"] not in ("ok", "empty", "needs_input"):
            bad.append((plan, code, r.get("text") or r))
    assert n > 500 and not bad, bad[:3]
    assert not lam.fake.calls  # DB 카드는 모델을 부르지 않는다


def test_prediction_cards_say_there_is_none(call):
    for card in ("forecast", "decision"):
        code, r = call("/agent/card", {"plan": {"card": card, "args": {"forecast": {"scope": "national"}, "decision": {"scope": "national"}}[card]}})
        assert code == 200 and not r["result"]["rows"], r
    assert "남아 있지 않습니다" in call("/agent/card", {"plan": {"card": "forecast", "args": {"scope": "national"}}})[1]["text"]


def test_daily_csv_is_built_only_for_finished_days(call):
    code, r = call("/agent/report/daily?day=2026-12-08", method="GET")
    assert code == 200 and len(r["csv_rows"]) >= 79 and r["period_label"]
    assert call("/agent/report/daily?day=2026-12-31", method="GET")[0] == 404


# ── 질문 ──────────────────────────────────────────────────────
def test_question_is_answered_from_the_replay_moment(lam, call):
    from replay.clock import latest_slot, replay_now

    lam.fake.answers = [use("data_query", metric="latest_ratio"), [{"text": "지금 전국 상태를 아래 표로 보여 드립니다."}]]
    code, r = call("/agent/ask", {"message": "지금 전국 상태 알려줘"})
    assert code == 200 and r["results"], r
    as_of = datetime.fromisoformat(r["results"][0]["meta"]["as_of"])
    assert timedelta(0) <= latest_slot(replay_now()) - as_of <= timedelta(hours=1)
    sent = lam.fake.calls[0]
    assert "cachePoint" not in json.dumps(sent["toolConfig"]["tools"]) and "포트폴리오" in sent["system"][0]["text"]
    assert sent["modelId"] == "global.amazon.nova-2-lite-v1:0"


def test_law_question_uses_local_texts(lam, call):
    lam.fake.answers = [use("doc_search_law", question="측정기기 고장 신고 기한"), [{"text": "고장이 나면 관제센터에 알려야 합니다 [1]."}], [{"text": "없음"}]]
    code, r = call("/agent/ask", {"message": "측정기기가 고장 나면 언제까지 신고해?"})
    assert code == 200 and "근거" in r["text"], r
    assert "OpenSearch" not in json.dumps(r, ensure_ascii=False)


def test_common_law_answers_are_prepared_and_quoted(lam, call):
    from pathlib import Path

    from replay import law_answers as la

    assert [la.topic(q) for q in ("굴뚝 자동측정기기 정도검사 주기", "초과부과금 산정 방법", "배출허용기준을 초과하면 받는 행정처분", "기준의 150%면 초과부과금 계산", "초과하면 벌금이 얼마야?", "비산먼지 신고")] \
        == ["precision", "fee", "penalty", None, "fine", None]
    texts = "".join("".join(c["text"].split()) for c in json.loads((Path(lam.__file__).parent / "law_chunks.json").read_text(encoding="utf-8"))["chunks"])
    assert [s for d in la.PREPARED.values() for s, _f, x in d["basis"] if "".join(x.split()) not in texts] == []
    lam.fake.answers = [use("service_guide", topic="how_to"), [{"text": "없음"}]]
    r = call("/agent/ask", {"message": "굴뚝 자동측정기기 정도검사 주기가 어떻게 돼?"})[1]
    assert "3차 이후 1년" in r["text"] and "궁금한 것을" not in r["text"] and len(r["results"]) == 1, r["text"]
    assert len(lam.fake.calls) == 1  # 법령을 고르는 한 번뿐이다


def test_prediction_question_gets_the_prepared_answer(lam, call):
    from replay.mend import NO_PREDICTION

    before = len(lam.fake.calls)
    lam.fake.answers = [use("ai_prediction")]
    r = call("/agent/ask", {"message": "곧 위험해질 것 같은 굴뚝 예측해줘"})[1]
    assert r["text"] == NO_PREDICTION and len(lam.fake.calls) <= before + 2, r["text"]  # 조회 고르기, 법령 부분 확인


def test_unrelated_questions_are_not_answered(lam, call):
    from replay.mend import OUT_OF_SCOPE

    for q, said in zip(("1+1은머야", "2+2는", "대한민국 수도는"), (use("no_lookup", reason="unclear", message="1+1은 2입니다."), use("no_lookup", reason="about_previous", message="1+1은 2입니다."), use("service_guide", topic="how_to")), strict=True):
        lam.fake.answers = [said, [{"text": "1+1은 2입니다. 이 서비스는 굴뚝 자료를 찾습니다."}]]
        assert call("/agent/ask", {"message": q})[1]["text"] == OUT_OF_SCOPE
    lam.fake.answers = [use("service_guide", topic="how_to"), [{"text": "1+1은 2입니다."}]]
    r = call("/agent/ask", {"message": "이 챗봇은 어떻게 써?"})[1]
    assert r["status"] == "ok" and len(r["text"]) > 30 and "1+1" not in r["text"], r


def test_lookup_follows_the_words_of_the_question():
    from replay.mend import mend, question_of

    def one(q, name="data_query", sites=frozenset({"서해그린㈜2"}), **args):
        return mend(q, use(name, **args), sites)[0]["toolUse"]["input"]

    assert one("경기도에서 지금 기준의 90% 넘은 굴뚝 몇 곳이야?", metric="stage_count", stage="초과") == {"metric": "latest_ratio", "at_least_pct": 90}
    assert one("70% 미만인 곳", metric="latest_ratio", stage="정상") == {"metric": "latest_ratio", "below_pct": 70}
    assert one("지금 기준 넘은 곳", metric="latest_ratio", stage="초과") == {"metric": "latest_ratio", "stage": "초과"}
    assert one("어제 질소산화물이 기준을 가장 많이 넘은 굴뚝 3곳", metric="events", stage="초과", limit=3) == {"metric": "max_ratio", "stage": "초과", "limit": 3}
    assert one("지난주에 초과가 제일 잦았던 사업장은?", metric="events", region="전국") == {"metric": "events", "by": "site"}
    assert one("초과하면 벌금이 얼마야?", "doc_search_law", question="초과부과금 금액", situation=["charge"]) == {"question": "초과하면 벌금이 얼마야?"}
    assert one("그 굴뚝 지금 어때?", "data_status", target="그 굴뚝") == {"reason": "need_target"}
    assert mend("q", [{"text": "182곳입니다.\n화면에 보인 행 수: 전체 182행 중 앞 10행"}], set()) == [{"text": "182곳입니다.\n"}]
    from replay.mend import exact_percent, must_say_more

    known = '{"기준 대비(%)": 70.98, "x": 75.31, "y": 75.28, "z": 99.96, "조건": "70% 이상"}'
    assert [exact_percent(t, known) for t in ("71%", "70.9%", "75.3%", "75%", "100%", "70% 이상", "88%")] == ["70.98%", "70.98%", "75.3%", "75%", "100%", "70% 이상", "88%"]
    assert "2곳은 48칸" in must_say_more({"tool": "missing", "rows": [{"n_slots": 48}, {"n_slots": 48}, {"n_slots": 3}]})[0]
    for q, said, want in (("가나발전본부 6 지금 상태 어때?", "가나발전본부 6", "가나발전본부 6번 굴뚝"), ("㈜가나 발전본부 6 일주일 추이", "㈜가나 발전본부", "㈜가나 발전본부 6번 굴뚝"),
                          ("가나발전본부 3일 추이", "가나발전본부", "가나발전본부"), ("가나발전본부 12월 추이", "가나발전본부", "가나발전본부"), ("서해그린㈜ 2 어때?", "서해그린㈜ 2", "서해그린㈜ 2"), ("가나 1번 굴뚝", "가나 1번 굴뚝", "가나 1번 굴뚝")):
        assert one(q, "data_status", target=said)["target"] == want
    assert question_of([{"role": "user", "content": [{"text": "지금: 2026-12-11 17:30(금)\n질문"}]}, {"role": "assistant", "content": []}, {"role": "user", "content": [{"toolResult": {}}]}]) == "질문"


def test_ip_cap_then_daily_cap(lam, call, monkeypatch):
    monkeypatch.setattr(lam.rt.limits, "per_ip", 2)
    monkeypatch.setenv("AGENT_RATE_PER_MIN", "0")

    def ask(i, ip):
        lam.fake.answers = [use("no_lookup", reason="smalltalk", message="안녕하십니까.")]
        return call("/agent/ask", {"message": f"안녕 {i}번 질문"}, ip=ip)[1]

    got = [ask(i, "5.5.5.5") for i in range(3)]
    assert [g["status"] == "limited" for g in got] == [False, False, True] and "이 접속" in got[2]["text"]
    monkeypatch.setattr(lam.rt.limits, "per_day", 0)
    assert "모두 썼습니다" in ask(9, "6.6.6.6")["text"]
    assert not any(ip in json.dumps(lam.table.scan()["Items"], default=str) for ip in ("5.5.5.5", "6.6.6.6"))


def test_form_waits_across_servers(lam):
    lam.form_chain.keep_local("v-a", {"q": "그 굴뚝 지금 어때?", "turns": 1}, [{"q": "앞 질문"}])
    assert lam.form_chain.take_local("v-b") is None
    assert lam.form_chain.take_local("v-a")["history"] == [{"q": "앞 질문"}]
    assert lam.form_chain.take_local("v-a") is None


def test_favorites_come_from_the_browser(lam, call):
    site = lam.rt.conn.query("SELECT site_id FROM ref.site ORDER BY 1 LIMIT 1")[0]["site_id"]
    plan = {"card": "overnight", "args": {"scope": "favorites", "pollutant": "nox", "since": "evening"}}
    assert call("/agent/card", {"plan": plan}, headers={"x-favorites": f"{site},<bad>"})[1]["result"]["status"] in ("ok", "empty")
    assert call("/agent/card", {"plan": plan})[1]["result"]["status"] not in ("ok",)
