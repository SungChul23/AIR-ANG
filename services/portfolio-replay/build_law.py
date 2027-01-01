"""법령 원문(md)을 검색 조각으로 자른다. 운영 때의 지식 기반(OpenSearch) 대신 Lambda 안에서 찾는다.

  python build_law.py --md <rag_docs/md/laws> --out <lambda 폴더>/law_chunks.json

md는 services/rag-docs/pdf_to_md.py가 만든 것이고, 이름표는 services/rag-docs/docs_catalog.csv다. 현행 문서만 넣는다.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "rag-docs/docs_catalog.csv"
META = ("doc_id", "law_name", "title_ko", "part", "effective_date", "effective_status", "caveat")
MAX = 1200  # 조각 글자 수. 조문 하나, 표 몇 행이 들어간다
_PAGE = re.compile(r"<!-- 쪽 (\d+) -->")
_ARTICLE = re.compile(r"\*{0,2}(제\d+조(?:의\d+)?\([^)]*\))")
_RULE = re.compile(r"\|?[\s:|-]+\|?$")


def chunks(text: str) -> list[dict]:
    """조문, 제목, 표 머리를 지키며 자른다. 조각마다 어디인지(where)와 쪽을 붙인다."""
    out: list[dict] = []
    heads: dict[int, str] = {}
    article, page, buf, table = "", 1, [], []
    pages: set[int] = set()

    def where() -> str:
        return " > ".join([heads[k] for k in sorted(heads)] + ([article] if article else []))

    def flush() -> None:
        nonlocal buf, pages
        body = "\n".join(buf).strip()
        if body and body != "\n".join(table):
            out.append({"where": where(), "pages": sorted(pages or {page}), "text": body})
        buf, pages = [], set()

    for raw in text.splitlines():
        line = raw.rstrip()
        if m := _PAGE.search(line):
            page = int(m.group(1))
            continue
        if not line or set(line) <= {"-"}:
            continue
        if m := re.match(r"(#+)\s+(.*)", line):
            flush()
            level, article, table = len(m.group(1)), "", []
            heads = {k: v for k, v in heads.items() if k < level} | {level: m.group(2).strip()}
            continue
        if m := _ARTICLE.match(line):
            flush()
            article, table = m.group(1), []
        is_row = line.startswith("|")
        if is_row and _RULE.fullmatch(line):  # 머리 아래 줄: 바로 앞 행이 표 머리다
            if buf:
                table = [buf[-1]]
            continue
        if is_row and table and line == table[0]:  # 쪽이 넘어가며 되풀이된 머리
            continue
        if not is_row:
            table = []
        for piece in [line[i:i + MAX] for i in range(0, len(line), MAX)]:
            if buf and sum(map(len, buf)) + len(piece) > MAX:
                flush()
                if is_row:
                    buf = list(table)
            buf.append(piece)
            pages.add(page)
    flush()
    return out


def build(md: Path, catalog: Path = CATALOG) -> dict:
    with catalog.open(encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["effective_status"] == "현행"]
    docs, got = [], []
    for r in rows:
        path = md / (Path(r["file"]).stem + ".md")
        if not path.is_file():
            raise FileNotFoundError(path.name)
        docs.append({k: r[k] for k in META if r.get(k)})
        got += [{"doc": len(docs) - 1, **c} for c in chunks(path.read_text(encoding="utf-8"))]
    return {"docs": docs, "chunks": got}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--md", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    made = build(a.md)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(made, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"문서 {len(made['docs'])}개 조각 {len(made['chunks']):,}개 {a.out.stat().st_size / 1e6:.1f}MB")
