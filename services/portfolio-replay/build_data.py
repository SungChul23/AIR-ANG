"""포폴용 기록 재생 데이터 만들기: 수집 원본 백업 → 화면용 JSON + 챗봇용 DuckDB.

운영 코드의 규칙을 그대로 부른다(값 계산을 여기서 다시 쓰지 않는다).
- 정제: smokestack_guard.silver.ktms (read_bronze, to_silver)
- 적재 행: services/dashboard-load/load.py (read_day, prepare_rows)
- 사업장 연결: services/dashboard-load/db.py (validate_sites) + migrations/007, 008의 이름 비교 규칙
- 화면 모양: services/dashboard-api/app/dashboard.py (stack_keys, build_sites, build_day)

사용:
    python build_data.py --backup <백업 폴더> --out <결과 폴더> [--from 2026-10-30] [--to 2026-12-16]

결과 폴더(실제 사업장 이름이 들어 있어 깃에 올리지 않는다):
    web/sites.json, web/days/<날짜>.json, web/series/<굴뚝 키의 16진수>.json, web/manifest.json
    agent/airang.duckdb
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for p in ("src", "services/tms-silver", "services/dashboard-load", "services/dashboard-api"):
    sys.path.insert(0, str(ROOT / p))

FIRST = date(2026, 10, 30)
REPLAY_FROM, REPLAY_TO = date(2026, 12, 10), date(2026, 12, 16)
# 백업이 끝난 뒤의 시각. read_day가 "진행 중인 오늘"로 보지 않게 한다
AFTER = datetime(2026, 12, 19, tzinfo=UTC)


class LocalS3:
    """read_bronze가 쓰는 S3 호출 두 가지만 백업 폴더에서 흉내 낸다."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def get_object(self, Bucket: str, Key: str) -> dict:
        return {"Body": io.BytesIO((self.root / Key).read_bytes())}

    def get_paginator(self, name: str):
        root = self.root

        class _Pager:
            def paginate(self, Bucket: str, Prefix: str):
                folder = root / Prefix
                files = sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
                yield {"Contents": [{"Key": p.relative_to(root).as_posix()} for p in files]}

        return _Pager()


def _one_day(args: tuple[str, date]) -> tuple[date, int, pd.DataFrame]:
    import load

    backup, day = args
    silver, info = load.read_day("local", day, AFTER, LocalS3(Path(backup)))
    return day, info["snapshots"], load.prepare_rows(silver)


_LEGAL = re.compile(r"[(（]\s*[주유재사]\s*[)）]|㈜|주식회사|유한회사|재단법인|사단법인")


def name_key(text: str | None) -> str:
    """migrations/007의 ref.name_key와 같은 규칙."""
    return _LEGAL.sub("", re.sub(r"\s+", "", text or ""))


def link_sites(stacks: pd.DataFrame, names: pd.DataFrame) -> pd.DataFrame:
    """migrations/008의 ref.v_stack과 같은 연결 규칙. 정확한 이름이 먼저, 없으면 비교 키가 한 곳일 때만."""
    exact = {(a.strip(), f.strip()): s for a, f, s in names[["area_nm", "fact_manage_nm", "site_id"]].values}
    loose: dict[tuple[str, str], set[str]] = {}
    for a, f, s in names[["area_nm", "fact_manage_nm", "site_id"]].values:
        loose.setdefault((a.strip(), name_key(f)), set()).add(s)
    site, match = [], []
    for a, f in stacks[["area_nm", "fact_manage_nm"]].values:
        hit = exact.get((a.strip(), f.strip()))
        if hit:
            site.append(hit), match.append("exact")
            continue
        same = loose.get((a.strip(), name_key(f)), set())
        site.append(next(iter(same)) if len(same) == 1 else None)
        match.append("name_key" if len(same) == 1 else None)
    return stacks.assign(site_id=site, site_match=match)


def dump(path: Path, value) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    path.write_text(body, encoding="utf-8")
    return len(body.encode())


def series_name(key: str) -> str:
    """굴뚝 키에는 한글이나 기호가 들어갈 수 있어 UTF-8 16진수를 파일 이름으로 쓴다."""
    return key.encode("utf-8").hex() + ".json"


def none(v):
    return None if v is None or v != v else v


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--backup", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--from", dest="start", type=date.fromisoformat, default=FIRST)
    p.add_argument("--to", dest="end", type=date.fromisoformat, default=REPLAY_TO)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()

    days = [a.start + timedelta(days=n) for n in range((a.end - a.start).days + 1)]
    with ProcessPoolExecutor(a.workers) as pool:
        parts = []
        for day, snaps, rows in pool.map(_one_day, [(str(a.backup), d) for d in days]):
            print(day, "스냅샷", snaps, "행", len(rows), "칸", rows["measured_at"].nunique(), flush=True)
            parts.append(rows)
    obs = pd.concat([x for x in parts if not x.empty], ignore_index=True)

    import db as load_db

    csv = sorted((a.backup / "ref/sites").rglob("*.csv"))[-1]
    sites, names, shared = load_db.validate_sites(pd.read_csv(csv, dtype=str))
    stacks = obs.drop_duplicates("stack_key")[["stack_key", "area_nm", "fact_manage_nm", "stack_code"]]
    first = obs.groupby("stack_key")["measured_at"].min().dt.date
    stacks = link_sites(stacks.assign(first_seen=stacks["stack_key"].map(first)), names)
    print(f"사업장 {len(sites)} 동명 {len(shared)} 굴뚝 {len(stacks)} 연결 {stacks['site_id'].notna().sum()}")

    from store import build_store

    build_store(a.out / "agent/airang.duckdb", obs, sites, names, stacks, csv.stem)
    write_web(a.out / "web", obs, sites, stacks, days)


def write_web(out: Path, obs, sites, stacks, days) -> None:
    from app.dashboard import ALL_ITEMS, DAY_ITEMS, MEASURED_DAYS, build_day, build_sites, stack_keys
    from store import STATUS

    # 화면 굴뚝 목록은 NOx, SOx 관측이 있는 굴뚝만(dashboard.STACK_SQL과 같은 규칙)
    main_keys = set(obs.loc[obs["item"].isin(["nox", "sox"]), "stack_key"])
    linked = stacks[stacks["site_id"].notna() & stacks["stack_key"].isin(main_keys)]
    keys = stack_keys([tuple(r) for r in linked[["stack_key", "site_id", "stack_code"]].values])
    info = sites.set_index("site_id")
    rows = []
    for r in linked.itertuples():
        s = info.loc[r.site_id]
        rows.append((r.site_id, s["display_name"], s["region_sido"], none(s["region_sigungu"]), none(s["address"]),
                     none(s["lat"]), none(s["lon"]), r.stack_key))
    site_list = build_sites(rows, keys)
    size = {"sites": dump(out / "sites.json", site_list)}

    text = {code: (src, ko) for code, _, src, ko, _ in STATUS}
    o = obs[obs["stack_key"].isin(keys)]
    cols = ["stack_key", "item", "measured_at", "value", "limit_value", "status_code"]

    def tuples(df):
        for k, item, at, v, lim, st in df[cols].itertuples(index=False, name=None):
            yield k, item, at.to_pydatetime(), none(v), none(lim), *text[st], st

    size["days"] = 0
    for day in days:
        if day < REPLAY_FROM - timedelta(days=1):
            continue
        lo = pd.Timestamp(day)
        part = o[(o["measured_at"] >= lo) & (o["measured_at"] < lo + timedelta(days=1)) & o["item"].isin(DAY_ITEMS)]
        last = (lo + timedelta(hours=23, minutes=30)).to_pydatetime()
        size["days"] += dump(out / "days" / f"{day}.json", build_day(last, tuples(part), keys, items=DAY_ITEMS))

    end = (pd.Timestamp(days[-1]) + timedelta(hours=23, minutes=30)).to_pydatetime()
    begin = o["measured_at"].min().to_pydatetime()
    count = int((end - begin) / timedelta(minutes=30)) + 1
    recent = pd.Timestamp(end) - timedelta(days=MEASURED_DAYS)
    size["series"], n = 0, 0
    for stack_key, part in o.groupby("stack_key", sort=False):
        seen = set(part.loc[(part["measured_at"] >= recent) & part["limit_value"].notna(), "item"])
        present = tuple(i for i in ALL_ITEMS if i in set(part["item"]) or i in ("nox", "sox"))
        body = build_day(end, tuples(part), keys, count, present)
        # 시각은 모든 굴뚝이 같다. 파일마다 되풀이하지 않고 시작과 칸 수만 적는다
        times = body.pop("times")
        body = {"start": times[0], "count": count, "stack": body["stacks"][keys[stack_key][0]],
                "measured_items": [i for i in ALL_ITEMS if i in seen]}
        size["series"] += dump(out / "series" / series_name(keys[stack_key][0]), body)
        n += 1
    dump(out / "manifest.json", {
        "replay_from": str(REPLAY_FROM), "replay_to": str(REPLAY_TO), "history_from": str(begin.date()),
        "sites": len(site_list), "stacks": n, "built_at": datetime.now(UTC).isoformat(timespec="seconds")})
    print("화면", {k: f"{v / 1e6:.1f}MB" for k, v in size.items()}, "사업장", len(site_list), "굴뚝", n)


if __name__ == "__main__":
    main()
