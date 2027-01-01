"""가짜 수집 백업 만들기(지어낸 사업장). build_data.py와 화면을 실제 데이터 없이 시험할 때 쓴다.

    python fake_backup.py <폴더> [--from 2026-12-07] [--to 2026-12-17]
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import random
from datetime import date, datetime, timedelta
from pathlib import Path

# (시도 약칭, K-TMS 시도, 시군구, 위도, 경도)
PLACES = [("경기", "경기도", "평택시", 36.99, 127.09), ("충남", "충청남도", "당진시", 36.89, 126.63),
          ("전남", "전라남도", "여수시", 34.76, 127.66), ("울산", "울산광역시", "남구", 35.54, 129.33),
          ("인천", "인천광역시", "서구", 37.55, 126.68), ("경북", "경상북도", "포항시", 36.02, 129.34),
          ("강원", "강원도", "동해시", 37.52, 129.11), ("전북", "전라북도", "군산시", 35.97, 126.74)]
NAMES = ["가나에너지", "다라화학", "마바제철", "사아시멘트", "자차환경"]
ALL = ["nox", "sox", "tsp", "hcl", "co", "nh3", "hf"]
LIMIT = {"nox": 50, "sox": 35, "tsp": 10, "hcl": 12, "co": 50, "nh3": 20, "hf": 2}


def sites():
    n = 0
    for sido, area, sgg, lat, lon in PLACES:
        for name in NAMES:
            n += 1
            full = f"(주){name} {sgg[:2]}공장"
            yield {"site_id": f"T{n:04d}", "source_name": full, "region_sido_cleansys": sido,
                   "region_sigungu(주소에서 추출)": sgg, "address": f"{area} {sgg} 시험로 {n}",
                   "lat": lat + (n % 5) * 0.03, "lon": lon + (n % 3) * 0.04, "coordinate_source": "test"}, area


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2026, 12, 7))
    p.add_argument("--to", dest="end", type=date.fromisoformat, default=date(2026, 12, 17))
    a = p.parse_args()
    rnd = random.Random(7)
    rows = list(sites())
    ref = a.out / "ref/sites/v1/sites.csv"
    ref.parent.mkdir(parents=True, exist_ok=True)
    with ref.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0][0]))
        w.writeheader()
        w.writerows(r for r, _ in rows)
    stacks = []
    for i, (r, area) in enumerate(rows):
        for code in range(1, 2 + i % 3):
            items = ALL if i % 4 == 0 else ["nox", "sox", "tsp"]
            stacks.append((area, r["source_name"], str(code), items, rnd.uniform(0.2, 0.92), rnd.uniform(0, 6.28)))
    at, end = datetime.combine(a.start, datetime.min.time()), datetime.combine(a.end, datetime.min.time()) + timedelta(days=1)
    while at < end:
        h = at.hour + at.minute / 60
        items_out = []
        for k, (area, name, code, items, base, phase) in enumerate(stacks):
            row = {"area_nm": area, "fact_manage_nm": name, "stack_code": code, "mesure_dt": at.strftime("%Y-%m-%d %H:%M")}
            stopped = k % 17 == 3 and 2 <= h < 9
            for it in items:
                v = LIMIT[it] * max(0.0, base + 0.15 * math.sin(h / 24 * 6.28 + phase) + rnd.gauss(0, 0.03))
                row[f"{it}_mesure_value"] = "측정자료확인중(가동중지)" if stopped else f"{v:,.2f}"
                row[f"{it}_exhst_perm_stdr_value"] = str(LIMIT[it])
            items_out.append(row)
        got = at + timedelta(minutes=12)
        folder = a.out / f"tms_cleansys/ingest_date={got.date()}/{got:%H%M}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "snapshot.json.gz").write_bytes(gzip.compress(json.dumps({"response": {"body": {"items": items_out}}}).encode()))
        (folder / "_SUCCESS").write_bytes(b"")
        at += timedelta(minutes=30)
    print("굴뚝", len(stacks), "사업장", len(rows))


if __name__ == "__main__":
    main()
