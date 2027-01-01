"""법령 조각 검색(BM25, 글자 두 개씩). bedrock-agent-runtime의 retrieve()와 같은 모양으로 답해 app/docs_search.py를 그대로 쓴다."""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

K1, B = 1.4, 0.6
TITLE_WEIGHT = 3  # 문서 제목과 조문 이름에 든 말은 세 번 나온 것으로 센다
_WORD = re.compile(r"[가-힣]+|[a-z]+|\d+(?:\.\d+)?")
# 사용자가 쓰는 말 → 법령에 적힌 말
_SAME = {"tms": "굴뚝 자동측정기기", "nox": "질소산화물", "sox": "황산화물", "tsp": "먼지", "벌금": "벌칙 과태료",
         "영업정지": "조업정지", "iot": "사물인터넷"}


def terms(text: str) -> list[str]:
    out: list[str] = re.findall(r"\d+[가-힣]", text)  # 1종, 2차, 4호처럼 숫자에 붙은 말
    for w in _WORD.findall(text.lower()):
        if "가" <= w[0] <= "힣" and len(w) > 2:
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            out.append(w)
    return out


def _ok(meta: dict, flt: dict | None) -> bool:
    if not flt:
        return True
    if "andAll" in flt:
        return all(_ok(meta, x) for x in flt["andAll"])
    if "equals" in flt:
        return meta.get(flt["equals"]["key"]) == flt["equals"]["value"]
    if "in" in flt:
        return meta.get(flt["in"]["key"]) in flt["in"]["value"]
    raise ValueError(f"모르는 필터: {list(flt)}")


class LawIndex:
    def __init__(self, path: Path) -> None:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self.docs, self.chunks = d["docs"], d["chunks"]
        self.post: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.size = []
        for i, c in enumerate(self.chunks):
            doc = self.docs[c["doc"]]
            n = Counter(terms(c["text"]))
            for t in terms(f"{doc['title_ko']} {c['where']}"):
                n[t] += TITLE_WEIGHT
            self.size.append(sum(n.values()))
            for t, k in n.items():
                self.post[t].append((i, k))
        self.mean = sum(self.size) / len(self.size)

    def find(self, query: str, top: int, flt: dict | None = None) -> list[tuple[int, float]]:
        low = query.lower()
        q = Counter(terms(query + " " + " ".join(v for k, v in _SAME.items() if k in low)))
        allowed = {i for i, d in enumerate(self.docs) if _ok(d, flt)}
        score: dict[int, float] = defaultdict(float)
        for t in q:
            hits = self.post.get(t, [])
            idf = math.log(1 + (len(self.chunks) - len(hits) + 0.5) / (len(hits) + 0.5))
            for i, k in hits:
                if self.chunks[i]["doc"] in allowed:
                    score[i] += idf * k * (K1 + 1) / (k + K1 * (1 - B + B * self.size[i] / self.mean))
        return sorted(score.items(), key=lambda x: (-x[1], x[0]))[:top]

    def retrieve(self, *, retrievalQuery: dict, retrievalConfiguration: dict, **_kw: Any) -> dict:
        vc = retrievalConfiguration["vectorSearchConfiguration"]
        out = []
        for i, s in self.find(retrievalQuery["text"], vc["numberOfResults"], vc.get("filter")):
            c, doc = self.chunks[i], self.docs[self.chunks[i]["doc"]]
            pages = "".join(f"<!-- 쪽 {p} -->" for p in c["pages"])
            out.append({"content": {"text": f"{pages}\n{c['where']}\n{c['text']}"}, "score": s, "metadata": doc, "location": {}})
        return {"retrievalResults": out}
