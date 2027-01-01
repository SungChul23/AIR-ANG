# 기록 재생 사이트 (포트폴리오용)

수집이 끝난 아리랑을 상시 서버 없이 다시 보여 준다. 2026-12-10(목)~12-16(수) 7일의 실제 기록을 접속한 요일과 시각에 맞춰 되풀이하고, 추세는 10-30부터 보여 준다. 기존 서비스 코드는 고치지 않고 불러 쓴다.

- 화면: `smokestack-guard-web-v3`를 `VITE_REPLAY=1`로 빌드해 S3에 두고 CloudFront로 공개한다. 로그인이 없다
- 기록: 백업 원본을 운영과 같은 정제, 적재 코드로 바꾼 JSON이다. 화면이 파일을 바로 읽는다
- 챗봇과 보고서: CloudFront, API Gateway, Lambda 순서로 `/agent/*`를 받는다. `services/dashboard-agent/app`을 그대로 쓰고 `lambda_app.py`가 아래만 바꿔 끼운다

| 운영 때 | 여기서 |
| --- | --- |
| RDS PostgreSQL | S3에서 받은 읽기 전용 DuckDB. 재생 시각 뒤의 기록은 숨긴다 |
| OpenSearch 지식 기반 | 함께 넣은 법령 40개 문서 조각 검색(BM25) |
| Cognito 로그인 | 탭마다 만드는 임의 번호. 대화는 저장하지 않는다 |
| Claude Haiku 4.5 | `model_id` 변수(기본 Nova 2 Lite) |
| 사용자별 한도 | 하루 전체 200회, IP별 30회(DynamoDB) |

모델은 운영 때보다 작아서 `replay/mend.py`가 고른 조회를 질문의 말(%, 굴뚝 번호)과 맞추고, 정도검사 주기, 초과 처분, 벌금, 초과부과금은 `replay/law_answers.py`가 원문에서 적어 둔 답을 쓴다. 서비스와 무관한 질문에는 모델이 쓴 글 대신 정해 둔 안내문만 보인다. 전국 순위에는 사업장 표와 이어지지 않은 굴뚝 12개가 빠진다(운영 때와 같다).

AI 예측은 운영 때의 결과가 남아 있지 않아 예측 화면에만 예시를 보여 준다. 챗봇은 예시를 답에 쓰지 않고 저장된 예측이 없다고 답한다.

## 데이터 만들기

백업과 결과에는 실제 사업장 이름이 들어 있다. `.build/`는 커밋하지 않는다.

```powershell
pip install -r services/portfolio-replay/requirements-dev.txt
cd services/portfolio-replay
python build_data.py --backup <백업 폴더> --out .build/data
python build_lambda.py --law-md <rag_docs/md/laws 폴더>
```

## 시험

지어낸 백업으로 DB를 만들고 Lambda를 통째로 부른다. Bedrock과 DynamoDB는 가짜다.

```powershell
python build_law.py --md <rag_docs/md/laws 폴더> --out law_chunks.json
python -m pytest tests
```

## 배포

```powershell
"bucket = `"<테라폼 상태 버킷>`"" | Out-File infra/backend.hcl -Encoding ascii
terraform -chdir=infra init -backend-config="backend.hcl"
terraform -chdir=infra plan -out replay.tfplan
terraform -chdir=infra apply replay.tfplan
.\deploy.ps1 -Web <smokestack-guard-web-v3 폴더>
```

도메인은 두 단계로 연결한다. 먼저 `name_servers` 출력값 4개를 도메인 업체에 네임서버로 입력한다. 임시 CloudFront 주소에서 확인이 끝나고 네임서버가 반영되면 `-var connect_domain=true`로 다시 적용한다.
