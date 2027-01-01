"""지어낸 백업으로 DB를 만들고, 가짜 DynamoDB와 가짜 모델로 Lambda를 통째로 부른다."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[1]
sys.modules.update({"psycopg": None, "langgraph": None})  # 배포 묶음에 없는 것을 쓰면 시험이 실패한다
sys.path[:0] = [str(ROOT), str(ROOT.parent / "dashboard-agent")]
os.environ.update({"ORIGIN_SECRET": "test-secret", "CAP_PER_DAY": "40", "CAP_PER_IP": "30", "AWS_DEFAULT_REGION": "ap-northeast-2",
                   "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"})


@pytest.fixture(scope="session")
def db_path(tmp_path_factory) -> str:
    if p := os.environ.get("REPLAY_TEST_DB"):
        return p
    d = tmp_path_factory.mktemp("replay")
    for cmd in (["tests/fake_backup.py", str(d / "bk")], ["build_data.py", "--backup", str(d / "bk"), "--out", str(d / "out")]):
        subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    return str(d / "out/agent/airang.duckdb")


class FakeBedrock:
    def __init__(self):
        self.answers, self.calls = [], []

    def converse(self, **kw):
        self.calls.append(json.loads(json.dumps(kw, default=str)))
        content = self.answers.pop(0) if self.answers else [{"text": "끝"}]
        return {"output": {"message": {"role": "assistant", "content": content}}, "usage": {"inputTokens": 10, "outputTokens": 5},
                "stopReason": "tool_use" if any("toolUse" in c for c in content) else "end_turn"}


@pytest.fixture(scope="session")
def lam(db_path):
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="ap-northeast-2")
        table = ddb.create_table(TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                                 AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}])
        import lambda_app
        from replay.db import ReplayConn

        lambda_app.fake = FakeBedrock()
        lambda_app.table = table
        lambda_app.rt.start(conn=ReplayConn(db_path), table=table, bedrock=lambda_app.fake)
        yield lambda_app


@pytest.fixture
def call(lam):
    from app import ratelimit

    ratelimit.reset()
    lam.fake.answers, lam.fake.calls = [], []

    def go(path, body=None, method="POST", token="visitor-0001", ip="1.2.3.4", secret="test-secret", headers=None):
        event = {"version": "2.0", "routeKey": "$default", "rawPath": path.split("?")[0], "rawQueryString": path.partition("?")[2], "headers": {
            "content-type": "application/json", "x-origin-secret": secret, "x-forwarded-for": f"{ip}, 9.9.9.9", **({"authorization": f"Bearer {token}"} if token else {}), **(headers or {})},
            "requestContext": {"http": {"method": method, "path": path.split("?")[0], "sourceIp": "9.9.9.9", "protocol": "HTTP/1.1"}, "stage": "$default"},
            "body": json.dumps(body) if body is not None else None, "isBase64Encoded": False}
        r = lam.handler(event, None)
        return r["statusCode"], json.loads(r["body"])

    return go
