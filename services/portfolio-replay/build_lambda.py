"""Lambda 배포 묶음 만들기(윈도우, 맥, 리눅스 어디서나). 결과: .build/lambda/

  python build_lambda.py --law-md <rag_docs/md/laws>

운영 에이전트 코드(services/dashboard-agent/app)를 그대로 복사하고, arm64 Linux용 패키지를 받는다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from build_law import build

HERE = Path(__file__).resolve().parent
OUT = HERE / ".build/lambda"
SKIP = shutil.ignore_patterns("__pycache__", "jobs", "*.pyc")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--law-md", type=Path, required=True)
    a = p.parse_args()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--target", str(OUT), "--platform", "manylinux2014_aarch64", "--platform", "manylinux_2_28_aarch64",
                    "--python-version", "3.13", "--only-binary=:all:", "-r", str(HERE / "requirements.txt")], check=True)
    for junk in [*OUT.rglob("__pycache__"), OUT / "bin", OUT / "fastapi/.agents"]:
        shutil.rmtree(junk, ignore_errors=True)
    shutil.copytree(HERE.parent / "dashboard-agent/app", OUT / "app", ignore=SKIP)
    shutil.copytree(HERE / "replay", OUT / "replay", ignore=SKIP)
    shutil.copy(HERE / "lambda_app.py", OUT)
    law = build(a.law_md)
    (OUT / "law_chunks.json").write_text(json.dumps(law, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"{OUT} {size:.0f}MB (Lambda는 250MB까지)")
