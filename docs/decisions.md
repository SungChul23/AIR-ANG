# 기술 선택과 트레이드오프

[← 메인 README](../README.md)

모든 선택은 "무엇을 버렸고, 그 대가로 무엇을 받아들였나"로 적었습니다.

## 🗂️ 데이터 수집·처리

| 영역 | 고른 것 | 버린 대안 | 고른 이유 | 받아들인 대가 |
|---|---|---|---|---|
| 수집 실행 | **Lambda 단독** (10분) | 팀 PC Docker + Airflow | 놓치면 끝인 데이터. PC는 꺼지고 복구 불가. 5,458회 오류 0 | 실행당 15분 제한, 상태 파일 경합 때문에 동시 실행 1로 묶음 |
| 원본 저장 | 해시가 바뀐 원문만 gzip + `_SUCCESS` | 매번 저장 / 파싱 후 저장 | 원본 불변, 저장 1/3, 완성 여부 판별 | 읽는 쪽 모두 표지 규칙을 지켜야 함 |
| 오케스트레이션 | **Step Functions + EventBridge Scheduler** | Airflow(EC2 + 메타데이터 DB), 관리형 Airflow(MWAA) | 파이프라인 3개 모두 정해진 시각에 짧게 끝남(대시보드 적재 :15·:45, 추론 :20·:50, Silver 매일 03:00·03:30). Airflow는 스케줄러·웹서버를 상시 켜 둬야 하고 그 자체가 새 장애점. Step Functions는 상태 전이당 과금(월 4,000회 무료) → 실측 11월 5,483회 $0.04, 12월 1~10일 10,648회 $0.18(추론 30분 실행 포함). Lambda·Glue·SageMaker·SNS를 연결 코드 없이 직접 호출 | 큰 데이터를 못 넘김(256KB) → S3 경로만 넘김. 파이프라인 간 의존은 센서 대신 시각을 어긋나게 잡아 맞춤(적재 :15 → 추론 :20). 백필 UI가 없어 `run_silver`·`backfill` 명령을 따로 둠 |
| 대량 처리 | **Glue 5.0 (Spark 3.5)** | EMR Serverless, EC2 위 Spark | Iceberg 내장(별도 패키징 없음), 서버 관리 없음. 36개월 18분·약 $3.7 | 잡 시작 지연, 로컬 검증 환경을 Spark 3.5에 맞춰야 함 |
| 국내 표 형식 | **Iceberg** | Parquet 폴더, PyIceberg 30분 처리 | 날짜 범위 원자 교체, 스냅샷으로 학습 재현 | 카탈로그로만 읽어야 함(경로 직접 읽기 금지) |
| 대만 표 형식 | Parquet | Iceberg | 한 번 만들고 끝나는 표 | — |
| 합성 적재 | **Lambda + SQS DLQ** | Kafka·Spark 상시, MSK | 결정적 재생성이라 큐 불필요. 월 $10 vs $35~100+ | 스트리밍 경험은 로컬 판에만 |

## 🚀 서빙·추론

| 영역 | 고른 것 | 버린 대안 | 고른 이유 | 받아들인 대가 |
|---|---|---|---|---|
| 대시보드 경로 | Bronze → RDS 30분 (Silver 코드 import) | Silver를 기다림 | Silver는 하루 늦음 | 적재 파이프라인이 하나 더 생김 |
| 서빙 DB | **RDS PostgreSQL** (복사본) | Athena 직접 조회, DynamoDB | 집계 질의 ms 단위, 대화 기억까지 같은 DB(Redis 불필요) | 이중 저장 → `backfill`로 언제든 재생성 가능하게 |
| 추론 서빙 | **SageMaker 서버리스** (슬롯별) | 상시 엔드포인트, Lambda 안에서 모델 실행 | 30분에 한 번 짧게 → 쓴 만큼만. 3일 약 $0.13 | 콜드 스타트 약 22초(배치라 허용) |
| 판정 | **rules.json 규칙 파일** | 모델이 단계를 직접 결정 | 설명 가능, 모델 교체와 판정 기준 분리 | 규칙 변경도 리뷰를 거쳐야 함 |

## 🧠 모델

| 영역 | 고른 것 | 버린 대안 | 고른 이유 | 받아들인 대가 |
|---|---|---|---|---|
| 학습 분할 | 시간순 | 무작위 70:15:15 | 미래 정보 누수 | 학습 데이터가 줄어듦 |
| 모델 | CatBoost 분류 | 로지스틱, XGBoost, LSTM, LightGBM | 같은 조건 비교에서 가장 좋음 | 회귀는 기준선 근처 → 참고값으로 강등 |

## 🤖 에이전트·AI

| 영역 | 고른 것 | 버린 대안 | 고른 이유 | 받아들인 대가 |
|---|---|---|---|---|
| LLM 플랫폼 | **Bedrock** | Anthropic API 키로 직접 호출 | 공개 저장소라 **API 키 대신 IAM 역할**로 호출(서버는 인스턴스 역할, 비밀값이 하나 줄어듦). Guardrails·Knowledge Base·임베딩(Titan)이 같은 서비스·같은 권한 체계로 붙고, 호출 비용이 AWS 비용 기록에 함께 잡혀 운영 현황판에서 같이 봄. Converse API 하나라 모델 교체가 ID 한 줄 | AWS에 묶임, 새 모델은 Bedrock에 올라온 뒤에 씀, global 추론 프로필이라 요청이 서울 밖 리전에서 처리될 수 있음 |
| 에이전트 모델 | Claude Haiku 4.5 | 더 큰 모델 | 도구 고르기엔 충분, 비용 | 그래도 Haiku만 전체 비용의 45%(문서 변환에 쓴 Sonnet까지 합친 LLM은 50%) — 캐시가 안 걸린 큰 프롬프트를 시험 중 반복 호출한 몫이 컸음 |
| 에이전트 구조 | 직접 설계한 Supervisor | LangGraph 기본 Supervisor+ReAct | 같은 정답, 비용 1/4·시간 1/3 | 직접 유지보수 |
| 벡터 저장소 | **OpenSearch** (로그 검색 도메인에 함께) | RDS pgvector, OpenSearch Serverless | 서비스 로그를 한곳에 모아 운영 관점에서 보려고 OpenSearch를 먼저 뒀는데, 같은 엔진이 벡터 검색도 하고 Bedrock 지식 기반이 기본으로 연결합니다. 그래서 RAG 인덱스를 같은 도메인에 얹어 검색 서버를 하나로 끝냈고, 한국어 형태소 키워드와 섞는 HYBRID 검색도 바로 썼습니다. pgvector는 비용 때문에 RDS를 꺼 두는 날 검색까지 멈춥니다 | 로그와 RAG가 단일 노드(t3.small)를 나눠 씀 — 한쪽이 무거우면 다른 쪽도 느려짐 |
| 가드레일 | 정규식 1차 + Bedrock 2차 | 하나만 | 놓치는 것이 서로 다름 | 약 380ms 추가 |

## 🔐 서비스·운영·보안

| 영역 | 고른 것 | 버린 대안 | 고른 이유 | 받아들인 대가 |
|---|---|---|---|---|
| 서버 | **EC2 ASG + ALB** | EKS·k3s, ECS Fargate, Lambda + API Gateway | 서비스는 컨테이너 2개(API·에이전트), 사용자는 팀·멘토 몇 명. EKS·k3s는 클러스터 운영이 서비스보다 큼. API Gateway는 약 30초에 요청을 끊지만 에이전트는 도구 여러 번 + LLM이라 더 길 수 있음(ALB 유휴 120초), Lambda는 RDS 연결 풀을 유지하지 못함. 상시 켜 두는 서버라 같은 사양이면 EC2(t3.small)가 Fargate보다 쌈 | OS·인스턴스 관리. 이미지는 ECR에 두어 Fargate로 옮길 길은 남김 |
| 라이브 영상 | **IVS 비공개 채널** + 로컬 작업자 | AWS에서 직접 수신 | 봇 차단을 우회하지 않음, 서명 토큰으로 회원만 | 로컬 PC가 켜져 있어야 함 |
| 운영 현황판 | **Quick** (팀용 추이만) | Grafana, OpenSearch Dashboards | SPICE로 RDS 부하 고정, 28일 넘는 추이, 계산은 원천에서 | 체험 뒤 사용자당 $40/월 |
| 비밀값 | SSM SecureString(사람 등록) | Terraform으로 값 주입 | 공개 저장소, 상태 파일 평문 방지 | 새 환경마다 사람 손이 한 번 필요 |
| IaC | **Terraform** (스택 16개) | CDK, CloudFormation | `plan`이 바뀌는 자원을 한 줄씩 보여 줘 사람이 읽고 `apply`하는 규칙(AI는 plan까지만)에 맞음. 업무 단위 스택 16개로 나눠 5명이 서로의 자원을 건드리지 않고 따로 apply | 상태 파일 버킷·잠금을 직접 관리(`bootstrap` 스택) |

## 기획 vs 실제

| 영역 | 기획 (10-28) | 실제 (12-10) | 왜 바뀌었나 |
|---|---|---|---|
| 수집 | 팀 PC 2대 Docker 수집기 + Airflow(주력), Lambda는 보험 | **Lambda 10분 단독** — 5,458회 오류 0 | 팀 PC는 꺼진다. 놓치면 다시 못 받는 데이터라 서버리스 하나로 |
| 처리 | PyIceberg 30분 처리 체인, Glue는 조건부 PoC | **Glue + Iceberg 매일** + Step Functions 30분 추론 | Silver는 하루 단위로 충분, 30분이 필요한 곳(화면·추론)만 따로 |
| 학습 데이터 | EPA(미국) 연습용 → 실측 쌓이면 국내 | **대만 CEMS 36개월** → 결국 **국내 실측 단독(V4)** | EPA는 단위·기준이 달라 라벨 뜻이 안 맞음 |
| 모델 | 로지스틱 회귀(주력) + RF | XGB·RF·LSTM·LightGBM·CatBoost 비교 → **CatBoost 분류 + LightGBM/CatBoost 회귀** | 양성 1% 미만 불균형, 정밀도 22%에서 출발 |
| 대상 지역 | 울산(94개소, 배출구 약 490) | **전국** | 수집이 전국 스냅샷이라 범위를 줄일 이유가 없었음 |
| 화면 | Elasticsearch·Kibana | **React(v3) 관제 화면** + Quick 운영 현황판 + OpenSearch Dashboards | 사용자용·팀용·로그용을 나눔 |
| 설명 | LangChain·Streamlit RAG | **Bedrock 에이전트 '모키'** (LangGraph Supervisor + Haiku 4.5) + Bedrock KB RAG | 멘토 11-02 "RAG보다 Agent화", 토큰=돈 |
| Kafka | K1~K6 연습 | B 로컬 Kafka→Spark→MinIO 합성 파이프라인. AWS는 Lambda 직접 적재 | 6차 멘토(11-18): AWS에 Kafka 상시 운영은 과함 |
| 계획에 없던 것 | — | 연기 CCTV(YOLO + IVS 라이브), Bedrock 가드레일, 역할별 KPI 운영 현황판, 합성 v2, 물질 7종 화면 | 피드백·운영 중 필요로 추가 |
