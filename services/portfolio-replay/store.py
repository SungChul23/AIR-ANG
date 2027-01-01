"""챗봇이 읽는 DuckDB 파일 만들기. 운영 RDS의 ref, obs, ml, app 표 가운데 에이전트 질의가 쓰는 것만 같은 이름으로 둔다.

스키마 정본은 services/dashboard-load/migrations/*.sql이다. 읽기 전용이라 뷰와 계산 결과는 표로 굳혀 둔다.
ml.* 표는 비어 있다: 운영 때의 추론 결과가 남아 있지 않고, 화면의 예시 예측은 답에 쓰지 않는다.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

# 002_ref.sql: 코드, status, 원문, 표시 이름, 통계에 쓰나
STATUS = [
    (0, "ok", None, "값", True),
    (1, "stopped", "측정자료확인중(가동중지)", "가동중지", False),
    (2, "checking", "측정자료확인중", "확인중", False),
    (3, "no_signal", "미수신", "미수신", False),
    (4, "maintenance", "보수중", "보수중", False),
    (5, "inspection", "기기점검", "점검중", False),
    (8, "not_monitored", None, "미측정", False),
    (9, "ambiguous", None, "확인 불가", False),
    (99, "other", None, "기타", False),
]

_SCHEMA = """
CREATE SCHEMA ref; CREATE SCHEMA obs; CREATE SCHEMA ml; CREATE SCHEMA app;
CREATE TABLE ref.site (site_id text PRIMARY KEY, display_name text NOT NULL, region_sido text, region_sigungu text,
  address text, lat double, lon double, coordinate_source text, source_version text NOT NULL);
CREATE TABLE ref.site_name_map (area_nm text NOT NULL, fact_manage_nm text NOT NULL, valid_from date NOT NULL,
  site_id text NOT NULL, valid_to date, confirmed_by text NOT NULL, note text);
CREATE TABLE ref.v_stack (stack_key text PRIMARY KEY, area_nm text NOT NULL, fact_manage_nm text NOT NULL,
  stack_code text NOT NULL, frontend_stack_id text, collision_flag boolean NOT NULL DEFAULT false, source text NOT NULL,
  first_seen date NOT NULL, site_id text, site_match text);
CREATE VIEW ref.stack AS SELECT * EXCLUDE (site_id, site_match) FROM ref.v_stack;
CREATE TABLE ref.status_code (code smallint PRIMARY KEY, status text NOT NULL, source_text text, display_ko text NOT NULL,
  counts_in_stats boolean NOT NULL, explanation_ko text);

CREATE TABLE ml.run (run_id text, as_of timestamp, source_changed_at timestamptz, started_at timestamptz,
  finished_at timestamptz, n_targets integer, n_eligible integer, stage_counts json, slots json, code_uri text,
  rules_version text, result text, decisions_uri text);
CREATE TABLE ml.decision (measured_at timestamp, stack_key text, item text, stage text, rule text, rules_version text,
  ratio_pct double, entry_prob_60m double, pred_ratio_60m double, model_ids json, run_id text, written_at timestamptz);
CREATE TABLE ml.prediction (measured_at timestamp, stack_key text, item text, slot text, run_id text, model_id text,
  "values" json, written_at timestamptz, history_cohort text, shap_status text, contribution_unit text,
  base_value double, raw_margin double);
CREATE TABLE ml.explanation (measured_at timestamp, stack_key text, item text, slot text, rank smallint, feature text,
  contribution double, value double, value_unit text);
CREATE TABLE ml.v_decision_outcome (measured_at timestamp, stack_key text, item text, stage text, rule text,
  rules_version text, ratio_pct double, entry_prob_60m double, pred_ratio_60m double, model_ids json, run_id text,
  actual_ratio_30m double, actual_ratio_60m double, actual_max_ratio_60m double, actual_entry_60m boolean);

CREATE TABLE app.user_favorite (user_sub text, target text, created_at timestamptz);
CREATE TABLE app.report_snapshot (kind text, scope_key text, period_start date, period_end date, as_of timestamp, payload json);
"""

# 재생 시각 뒤의 기록은 챗봇에게도 없는 것이다. 연결마다 replay_latest를 정하고(replay/db.py), 정하지 않으면 모두 보인다
_VIEWS = """
CREATE VIEW obs.measurement_30m AS
SELECT *, 'backfill' AS load_path, measured_at AS loaded_at FROM obs.measurement_all
WHERE measured_at <= coalesce(getvariable('replay_latest')::timestamp, TIMESTAMP '9999-12-31');
CREATE VIEW obs.v_valid_measurement AS
SELECT stack_key, item, measured_at, measured_at::date AS obs_date, value, limit_value, ratio_pct,
  ratio_pct >= 90 AS is_entry, ratio_pct >= 100 AS is_exceed, ratio_pct > 200 AS is_extreme, 'v1' AS semantic_version
FROM obs.measurement_30m WHERE status_code = 0;
CREATE VIEW obs.v_measurement_site AS
SELECT m.stack_key, s.area_nm, s.fact_manage_nm, s.stack_code, s.site_id, s.frontend_stack_id, m.item, m.measured_at,
  m.measured_at::date AS obs_date, m.value, m.limit_value, m.ratio_pct, m.status_code, st.status,
  st.display_ko AS status_display, st.explanation_ko AS status_explanation, st.counts_in_stats, m.loaded_at,
  'v1' AS semantic_version
FROM obs.measurement_30m m LEFT JOIN ref.v_stack s USING (stack_key) JOIN ref.status_code st ON st.code = m.status_code;
"""


def _nulls(df: pd.DataFrame) -> pd.DataFrame:
    return df.astype(object).where(df.notna(), None)


def build_store(path: Path, obs: pd.DataFrame, sites: pd.DataFrame, names: pd.DataFrame, stacks: pd.DataFrame,
                version: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    first = obs["measured_at"].min().date()
    con = duckdb.connect(str(path))
    try:
        con.execute(_SCHEMA)
        con.executemany("INSERT INTO ref.status_code VALUES (?, ?, ?, ?, ?, NULL)", STATUS)
        site = _nulls(sites[["site_id", "display_name", "region_sido", "region_sigungu", "address", "lat", "lon",
                             "coordinate_source"]])
        con.executemany("INSERT INTO ref.site VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [(*r, version) for r in site.itertuples(index=False, name=None)])
        con.executemany("INSERT INTO ref.site_name_map VALUES (?, ?, ?, ?, NULL, 'auto', NULL)",
                        [(a, f, first, s) for a, f, s in names[["area_nm", "fact_manage_nm", "site_id"]].values])
        link = _nulls(stacks[["stack_key", "area_nm", "fact_manage_nm", "stack_code", "first_seen", "site_id", "site_match"]])
        con.executemany("INSERT INTO ref.v_stack VALUES (?, ?, ?, ?, NULL, false, 'observed', ?, ?, ?)",
                        link.itertuples(index=False, name=None))
        rows = obs[["stack_key", "item", "measured_at", "value", "limit_value", "ratio_pct", "status_code"]]
        con.register("rows_df", rows)
        # 굴뚝 하나의 기간 조회가 가장 많다. 굴뚝, 물질, 시각 순으로 놓으면 그 구간만 읽는다
        con.execute("""CREATE TABLE obs.measurement_all AS
            SELECT stack_key, item, measured_at::timestamp AS measured_at, value, limit_value, ratio_pct,
                   status_code::smallint AS status_code
            FROM rows_df ORDER BY stack_key, item, measured_at""")
        con.unregister("rows_df")
        con.execute(_VIEWS)
        n = con.execute("SELECT count(*), count(DISTINCT stack_key) FROM obs.measurement_30m").fetchone()
        if n[0] != len(obs):
            raise ValueError(f"관측 행 수가 다르다: {n[0]} != {len(obs)}")
        con.execute("CHECKPOINT")
    finally:
        con.close()
    print(f"챗봇 DB 관측 {n[0]:,}행 굴뚝 {n[1]:,} 파일 {path.stat().st_size / 1e6:.0f}MB")
