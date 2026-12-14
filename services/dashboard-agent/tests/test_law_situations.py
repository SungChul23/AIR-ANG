"""상황 지도·조문 트리(app/law_situations.py, 12-08): 원문을 조/항/호/목으로 자르고(요약 없음) 상황마다 정해 둔 마디가 실제로 있는지 본다."""

from __future__ import annotations

from app import law_situations as ls


def test_article_tree_cuts_paragraphs_and_items_without_changing_the_text():
    a = ls.tree()["act"]["제32조"]
    assert a["label"] == "제32조(측정기기의 부착 등)" and [k["label"] for k in a["kids"]][:3] == ["1항", "2항", "3항"]
    third = a["kids"][2]
    assert "다음 각 호의 행위를 하여서는 아니 된다" in third["lead"] and [h["label"] for h in third["kids"]] == ["1호", "2호", "3호", "4호"]
    assert third["kids"][3]["text"].startswith("4. 측정기기를 조작하여")


def test_every_situation_node_points_at_existing_text():
    """원문이 바뀌어 마디가 사라지면 여기서 걸린다(조 전체로 물러나는 것도 실패로 본다)."""
    for name, (meaning, nodes, _docs) in ls.SITUATIONS.items():
        assert meaning, name
        for law, jo, sel in nodes:
            got = ls.pick(law, jo, sel)
            assert got and all(t for _w, t in got), (name, law, jo, sel)
            if sel and not sel.startswith(("kw:", "span:", "row:", "rows:")):
                assert got[0][0] != ls.tree()[law][jo]["label"], (name, law, jo, sel)  # 조 전체로 물러나지 않았다


def test_local_hits_cite_the_clause_and_skip_unknown_situations():
    hits, docs = ls.local_hits(["device_fault", "no_such"])
    assert [h.meta["title_ko"] for h in hits] == ["대기환경보전법 제32조(측정기기의 부착 등) 3항 2호", "대기환경보전법 제32조(측정기기의 부착 등) 4항", "대기환경보전법 제32조(측정기기의 부착 등) 5항"]
    assert all(h.doc_id == "air-act" and h.meta["effective_status"] == "현행" for h in hits) and docs == ["air-rule_appx-09", "air-rule_appx-36"]


def test_search_law_tool_offers_situations_by_meaning():
    from app.orch.prompts import LAW

    prop = LAW["toolSpec"]["inputSchema"]["json"]["properties"]["situation"]
    assert prop["items"]["enum"] == list(ls.SITUATIONS)  # 12-09: 칸 설명은 빼고 허용 값만(설명이 길어 모델이 헷갈림)


def test_law_agent_sees_only_the_law_bordering_service_terms():
    """12-08 측정: 법령 Agent가 '정도검사 주기'·'무효자료 기준'에 서비스 용어 explain을 골랐다. 법령 Agent에는 두 말만 보인다."""
    from app.orch.prompts import AGENTS

    _rules, tools = AGENTS["law"]
    ex = next(t for t in tools if t.get("toolSpec", {}).get("name") == "explain")
    assert ex["toolSpec"]["inputSchema"]["json"]["properties"]["term"]["enum"] == ["exceed_vs_violation", "tms"]


def test_situation_chunks_are_kept_even_past_the_cap():
    """12-08 측정: 8.5천 자짜리 별표 3(부착 대상)이 상한에 걸려 빠졌다. 상황이 넣은 조각은 상한과 상관없이 넣는다."""
    from app.docs_search import CAP_CHARS, DocSearch
    from tests.test_docs_search import FakeBr, FakeRt, hit

    big = hit("시행령 별표 3 부착대상 " + "다" * (CAP_CHARS + 500), doc_id="air-decree_appx-03")
    br = FakeBr("부착 대상입니다 [1].")
    DocSearch(FakeRt([big]), br, "KB1").search("측정기기 부착대상", question="굴뚝 자동측정 대상 사업장은?", situations=["no_device"])
    assert "시행령 별표 3 부착대상" in br.calls[0]["messages"][0]["content"][0]["text"]


def test_not_sending_has_its_own_penalty_row():
    """12-10 운영: '안 보내면?'에 고의 미작동·고장 방치의 단계로 답했다. 그 규정(별표 36 제2호나목6)나))을 늘 넣는다."""
    for s in ("transmit", "penalty_steps"):
        [h] = [h for h in ls.local_hits([s])[0] if "제2호나목6)" in h.meta["title_ko"]]
        assert "조치명령" in h.text and "7)" not in h.text
        assert "측정자료를전송하지아니한경우—1차위반:경고/2차위반:조치명령/3차위반:조업정지10일/4차위반:조업정지30일" in "".join(h.text.split())


def test_penalty_steps_differ_inside_and_outside_the_special_area():
    for s in ("exceed", "penalty_steps"):
        [h] = [h for h in ls.local_hits([s])[0] if "제2호가목7)" in h.meta["title_ko"]]
        out_, in_ = "".join(h.text.split()).split("나)「환경정책기본법」")
        assert "특별대책지역외에있는" in out_ and out_.endswith("1차위반:개선명령/2차위반:개선명령/3차위반:개선명령/4차위반:조업정지")
        assert "특별대책지역안에있는" in in_ and in_.endswith("1차위반:개선명령/2차위반:개선명령/3차위반:조업정지/4차위반:허가취소또는폐쇄")


def test_annex36_rows_match_the_original_text():
    """칸 이름을 붙인 별표 36 행(law_data/annex36_rows.json)의 단계·위반사항이 원문 사본에 그대로 있다(옮기다 틀리지 않았다)."""
    import re

    raw = re.sub(r"\s", "", ls._laws()["rule"]["annexes"]["별표36"]["text"])
    rows = ls._rows36()
    assert len(rows) > 50
    for rid, r in rows.items():
        assert all(re.sub(r"\s", "", x) in raw for x in r["steps"]), rid
        assert len(r["steps"]) <= 4 and r["law"], rid


def test_penalty_row_names_each_violation_count():
    """'근거 법령' 칸(법 제33조·제34조·제36조)이 단계 칸과 섞여 1·2·3차로 읽히지 않게 차수를 글로 붙인다(12-11 실측 #14)."""
    t = ls.row_text("2.가.7")
    assert "(근거 법령: 법 제33조 법 제34조 법 제36조)" in t
    assert "특별대책지역 외에 있는 사업장인 경우 — 1차 위반: 개선명령 / 2차 위반: 개선명령 / 3차 위반: 개선명령 / 4차 위반: 조업정지" in t
    assert "안에 있는 사업장인 경우 — 1차 위반: 개선명령 / 2차 위반: 개선명령 / 3차 위반: 조업정지 / 4차 위반: 허가취소 또는 폐쇄" in t
    one = ls.row_text("2.나.6.나")  # 아래 행 하나면 위 행 머리 + 그 행만
    assert "전송하지 아니한 경우 — 1차 위반: 경고 / 2차 위반: 조치명령 / 3차 위반: 조업정지 10일 / 4차 위반: 조업정지 30일" in one and "가)" not in one
    hits, _ = ls.local_hits(["exceed"])
    assert any(h.text == t for h in hits)


def test_read_annex36_gives_labelled_rows():
    (where, body), = ls.read_annex("rule", "별표36", "7일 이상")
    assert body.startswith("제2호나목3)") and "3차 위반: 조업정지 10일" in body
    assert ls.read_annex("rule", "별표36", "없는말없는말")[0:1] == []  # 행에 없으면 원문 줄(여기서는 원문에도 없음)


def test_act_map_brings_every_consequence_of_the_act():
    """행위 단위 지도(act): 초과 하나로 처분 단계와 부과금이 함께 온다(12-11 실측 #12: 처분만 있고 부과금이 빠짐)."""
    for name, (_m, tagged, _d) in ls.ACTS.items():
        for _tag, (law, jo, sel) in tagged:
            assert ls.pick(law, jo, sel), (name, jo, sel)
    cites = [h.cite() for h in ls.local_hits(["exceed"], mode="act")[0]]
    assert any("별표36 제2호가목7)" in c for c in cites) and any("제35조" in c for c in cites)
    sent = "".join(h.text for h in ls.local_hits(["not_sent"], mode="act")[0])
    assert "전송하지 아니한 경우 — 1차 위반: 경고" in sent and "제32조제4항을 위반하여 운영ㆍ관리기준을 지키지 아니한 자" in sent


def test_act_sanction_map_keeps_only_the_asked_sanction_or_all_if_the_act_has_none():
    sent = [h.cite() for h in ls.local_hits(["not_sent"], ["과태료"], mode="act_sanction")[0]]
    assert any("제94조" in c for c in sent) and not any("별표36" in c for c in sent)
    over = [h.cite() for h in ls.local_hits(["exceed"], ["벌칙"], mode="act_sanction")[0]]  # 초과에는 벌칙 조문이 없다 → 초과의 제재를 모두
    assert any("별표36" in c for c in over) and any("제35조" in c for c in over)
    assert ls.local_hits(["exceed"], mode="v1")[0] == ls.local_hits(["exceed"])[0]  # 기본은 지금 지도


def test_exceed_brings_what_the_operator_must_do_after():
    """초과 뒤 할 일: 계획서 제출(제21조①)·이행 보고(제22조①)·명령 전 스스로 계획서(제21조④). 12-12 N3: '보고 의무'에 이행 보고를 못 말했다."""
    for mode in ("v1", "act"):
        text = "".join(h.text for h in ls.local_hits(["exceed"], mode=mode)[0])
        assert "15일 이내" in text and "이행한 경우에는 지체 없이" in text and "배출할 우려가 있는 경우" in text, mode


def test_annex15_rows_match_the_original_text():
    """칸 이름을 붙인 별표 15 행(law_data/annex15_rows.json)의 위반사항·근거·금액이 원문 사본에 그대로 있다."""
    import re

    norm = lambda s: re.sub(r"[ㆍᆞ·]", "·", re.sub(r"\s", "", s))  # noqa: E731 원문 사본은 가운뎃점이 여러 글자다
    raw = norm(ls._laws()["decree"]["annexes"]["별표15"]["text"])
    rows = ls._rows("decree", "별표15")
    assert len(rows) >= 10 and {rid for rid, r in rows.items() if r.get("tms")} == {"2.라", "2.마", "2.바"}
    for rid, r in rows.items():
        assert norm(rid.split(".")[1] + "." + r["what"] + r["law"] + "".join(x.removesuffix("만원") for x in r["steps"])) in raw, rid


def test_fine_brings_the_amounts_and_the_repeat_rule():
    """12-14 브리핑: '별표 15 과태료 기준'에 일반기준만 답하고 금액은 '별표에 정해져 있다'고 했다."""
    text = "".join(h.text for h in ls.local_hits(["fine"])[0])
    assert "제2호마목 법 제32조제4항을 위반하여 운영·관리기준을 지키지 않은 경우 (근거 법령: 법 제94조제3항제4호) — 1차 위반: 200만원 / 2차 위반: 200만원 / 3차 이상 위반: 200만원" in text
    assert "최근 1년간 같은 위반" in text and "자동차" not in text
    assert ls.row_label("2.마") == "제2호마목" and ls.row_label("2.나.6.나") == "제2호나목6)나)"


def test_naming_annex15_brings_its_rows_even_when_the_situation_is_wrong():
    """12-14 브리핑: 상황을 초과부과금(charge)으로 잘못 골라도 질문이 별표 15를 지목하면 금액 행이 들어간다."""
    from app import rag_query as rq

    titles = [h.meta["title_ko"] for h in ls.named_hits(rq.find_targets("대기환경보전법 시행령 별표 15 과태료 부과 기준을 알려줘"))]
    assert titles == ["대기환경보전법 시행령 별표15 제1호가목·나목(가중 기준)", "대기환경보전법 시행령 별표15 제2호 개별기준(굴뚝 자동측정기기 행)"]
    assert ls.named_hits(rq.find_targets("시행령 별표 1의3 사업장 분류")) == []
    sent = "".join(h.text for h in ls.local_hits(["not_sent"], mode="act")[0])
    assert "제2호마목" in sent and "200만원" in sent  # 행위 지도에서도 미전송의 과태료 금액
