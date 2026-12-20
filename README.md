<p align="center">
  <img src="docs/assets/mascot.png" width="170" alt="아리랑 마스코트 모키">
</p>

<h1 align="center">아리랑 AIR-ANG</h1>

<p align="center"><b>굴뚝 TMS 데이터 파이프라인 · AI 사전 예측</b><br><sub>개발 당시 이름: Smokestack Guard</sub></p>

> 전국 굴뚝의 30분 측정값을 **빠짐없이 모으고**, 배출허용기준에 가까워지는 배출구를 **1시간 먼저 알리고**, **근거와 함께 설명**합니다.

팀 **연기대상** · 5인 · SK planet T academy AI 데이터 엔지니어 1기 기업 MATCH 프로젝트(멘토링 SK AX) · 2026-10-28 ~ 12-17 (7주)

> [!NOTE]
> 발표를 마치고 2026-12-18에 AWS 자원을 모두 정리해, 지금은 접속할 수 있는 서비스가 없습니다. 인프라는 Terraform 코드로 남아 있고, 아래 숫자와 화면은 운영 기간의 기록입니다.

### 🏆 핵심 성과

| | 성과 | 어떻게 |
|---|---|---|
| 🛡️ **수집** | 책임 누락률 **0.44%** (목표 1% 이하) ¹ | 팀 PC 대신 10분 주기 Lambda. 5,458회 실행에 **오류 0** |
| ⏱️ **속도** | 측정 후 **23분** 만에 값과 AI 판정이 화면에 | 하루 늦는 정제 표 대신 30분마다 바로 넣는 길을 따로 둠 |
| ⚡ **조회** | 전국 리포트 집계 102초 → **7.2초** (약 14배) | 한글 키를 한국어 정렬 규칙 대신 바이트로 비교 ([자세히](#6-대표-장애-3건)) |
| ✅ **안정성** | 파이프라인 2,287회 중 **99.6%** 성공 | 두 번 돌려도 결과가 같은 적재, 완성 표지, 계약 검사 |
| 🎯 **AI 예측** | 학습·운영 피처 차이 **0** (66,682칸 비교) | 같은 피처 함수를 그대로 사용. 30분마다 예측하고 건마다 SHAP 근거 3개 |
| 🤖 **에이전트** | LangGraph 기본 구성보다 응답 **2.7배** 빠르고 비용 **1/4** | 같은 15문항, 정답 수 동일. 1.8초 vs 4.9초, 질문당 모델 호출 1.4회 vs 5.7회 |
| 📦 **데이터** | 원본 85GB → **4.9GB** (약 17배) | JSONL을 Parquet으로. 국내는 굴뚝 3,496개, 1,289만 행 |

<sub>¹ 11-02 ~ 12-16, 기관 API 장애 제외. 발표 당일 공백까지 넣으면 1.06% ([설명](#7-회고와-한계))</sub>

<p align="center"><img src="docs/assets/demo/hero.gif" width="100%" alt="AI 사전 예측 목록에서 굴뚝을 열어 60분 뒤 위험 진입 확률과 판단 근거를 보고, 에이전트에게 지금 경고 굴뚝을 묻는 장면"></p>
<p align="center"><sub>AI 사전 예측 → 굴뚝 상세(60분 안 위험 진입 확률, 판단 근거 TOP 3) → 에이전트에게 질문 · 실제 운영 화면</sub></p>

**🎬 시연 영상** (3분 30초, 소리 있음)

https://github.com/user-attachments/assets/c26e3a76-e524-4649-8ffc-4ee294298211

**목차**

1. [왜 만들었나](#1-왜-만들었나)
2. [주요 화면](#2-주요-화면)
3. [아키텍처](#3-아키텍처)
4. [파이프라인](#4-측정값-하나의-여정)
5. [기술 선택](#5-기술-선택)
6. [장애 대응](#6-대표-장애-3건)
7. [회고와 한계](#7-회고와-한계)
8. [기술 스택](#8-기술-스택)
9. [팀](#9-팀과-일하는-방식)

📚 [상세 문서](#상세-문서)

---

## 1. 왜 만들었나

한국환경공단 CleanSYS 공개 API는 전국 굴뚝의 30분 측정값을 보여 줍니다. 그런데 운영 데이터로 쓰기에는 세 군데가 비어 있습니다.

| 빈자리 | 공개 API | 우리가 채운 것 |
|---|---|---|
| **과거가 없다** | 최근 30분 값 하나뿐 | 10분마다 전체 스냅샷을 원문 그대로 보존 |
| **해석이 없다** | "보수중"·"미수신" 같은 상태가 값 칸에 섞임 | 값과 상태를 나눈 데이터 계약, 결측은 0이 아니라 `null` |
| **예고가 없다** | 기준을 넘은 뒤에야 보임 | 60분 안에 기준의 90%에 들어설지 예측 + 규칙 기반 판정 |

배출허용기준은 사업장·물질마다 다릅니다. 같은 40ppm이 어떤 굴뚝에선 안전하고 어떤 굴뚝에선 초과입니다. 그래서 농도가 아니라 **기준대비율(측정값 ÷ 그 시점의 기준값)** 로 모든 굴뚝을 같은 눈금에 올렸습니다.

> [!IMPORTANT]
> **놓친 데이터는 다시 받을 수 없습니다.** 공개 API에 과거 조회가 없기 때문입니다. 모든 설계 결정이 이 문장에서 출발합니다.

## 2. 주요 화면

| | |
|---|---|
| <img src="docs/assets/screens/01-map.png" alt="전국 굴뚝 관제 지도"><br><sub>**관제 지도** — 단계별 굴뚝 수와 지역 묶음, 30분 단위 되감기</sub> | <img src="docs/assets/screens/04-ai-forecast.png" alt="AI 사전 예측 목록"><br><sub>**AI 사전 예측** — 60분 안 90% 진입 확률과 직전 예측 채점</sub> |
| <img src="docs/assets/screens/02-stack-detail.png" alt="굴뚝 상세 추세"><br><sub>**굴뚝 상세** — 24시간 추세와 1시간 뒤 예측선, 측정 물질 선택</sub> | <img src="docs/assets/screens/03-stack-detail-ai.png" alt="굴뚝 상세 AI 사전 예측"><br><sub>**AI 사전 예측 상세** — 진입 가능성 등급과 판단 근거 TOP 3</sub> |
| <img src="docs/assets/screens/05-agent-compare.png" alt="에이전트 굴뚝 비교 답변"><br><sub>**에이전트 '모키'** — 굴뚝 하나를 어제와 비교한 답</sub> | <img src="docs/assets/screens/06-agent-report.png" alt="에이전트 운영 요약 보고서"><br><sub>**운영 요약 보고서** — 말로 요청하면 CSV·PDF로 ([PDF 예시](docs/assets/report/daily-ops-report-2026-12-12.pdf))</sub> |

### 팀 운영 현황판 (Amazon Quick)

팀원마다 한 줄 미션이 있고, 달성하고 있는지를 매일 숫자로 봤습니다. 흩어진 실행 기록·누락률·비용·모델 채점을 한곳에 모은 화면입니다.

<p align="center"><img src="docs/assets/screens/07-ops-platform.png" width="100%" alt="Quick 현황판 플랫폼 탭: 파이프라인 성공률 99.6%, 상태 머신별 실행 결과"></p>

📄 **[현황판 전체 PDF (탭 6개, 2026-12-18)](docs/assets/report/ops-dashboard-2026-12-18.pdf)** — 플랫폼 · 수집 · 연기 라이브 · 데이터 계약 · 에이전트 · 모델. 사업장 이름과 사용자 질문이 담긴 표 2개는 공개본에서 뺐습니다.

<details>
<summary><b>더 보기</b> — 발표회 포스터</summary>

<p align="center"><img src="docs/assets/presentation-poster.png" width="360" alt="기업 MATCH 프로젝트 발표회 포스터"></p>
</details>

## 3. 아키텍처

<p align="center"><img src="docs/assets/architecture/12-full-flow.png" width="100%" alt="통합 아키텍처 전체 흐름"></p>

| 층 | 무엇 | 다시 만들 수 있나 |
|---|---|---|
| **Bronze** | 받은 그대로의 원본 (S3) | **불가** — 지우지도 덮어쓰지도 않음 |
| **Silver** | 계약된 정제 표, 피처·라벨 표 (Iceberg·Parquet) | Bronze에서 재계산 |
| **Gold** | 모델 응답과 최종 판정 (S3) | 그 시점의 결과라 정본으로 보존 |
| **서빙 복사본** | 화면·에이전트용 RDS PostgreSQL | `backfill` 명령으로 재생성 |

Silver는 하루 단위라 화면이 하루 늦습니다. 그래서 Bronze에서 RDS로 30분마다 바로 넣는 길을 따로 두되, **Silver의 정제 코드를 그대로 import**해 두 곳의 숫자를 같게 했습니다.

<details>
<summary><b>아키텍처 더 보기</b> — Athena EDA, 대시보드 적재, RAG, 로그 검색, 운영 현황판</summary>

| | |
|---|---|
| <a href="docs/assets/architecture/03-athena-eda.png"><img src="docs/assets/architecture/03-athena-eda.png" alt="Athena EDA 아키텍처"></a><br><sub>**Athena EDA** — 대만 CEMS·국내 TMS 원본을 쿼리로 탐색 · [상세](docs/data-pipeline.md)</sub> | <a href="docs/assets/architecture/06-dashboard-load.png"><img src="docs/assets/architecture/06-dashboard-load.png" alt="대시보드 적재 아키텍처"></a><br><sub>**대시보드 적재** — Bronze에서 RDS로 30분마다 넣는 길 · [상세](docs/service-infra.md)</sub> |
| <a href="docs/assets/architecture/08-rag.png"><img src="docs/assets/architecture/08-rag.png" alt="RAG 지식 기반 아키텍처"></a><br><sub>**RAG 지식 기반** — 법령·편람 문서를 검색 근거로 · [상세](docs/agent-rag.md)</sub> | <a href="docs/assets/architecture/07-log-search.png"><img src="docs/assets/architecture/07-log-search.png" alt="로그 검색 아키텍처"></a><br><sub>**로그 검색** — 서비스 로그를 OpenSearch로 · [상세](docs/operations.md)</sub> |
| <a href="docs/assets/architecture/09-ops-dashboard.png"><img src="docs/assets/architecture/09-ops-dashboard.png" alt="운영 현황판 아키텍처"></a><br><sub>**운영 현황판** — 역할별 KPI를 Quick으로 · [상세](docs/operations.md)</sub> |  |

<sub>수집·정제, 학습·추론, 서비스, 연기 CCTV 그림은 아래 [4장](#4-측정값-하나의-여정)에 있습니다.</sub>
</details>

## 4. 측정값 하나의 여정

```
:00 측정 → CleanSYS 공개(+10분) → :10 수집 → :15 RDS 적재(9초) → :20 추론·판정(약 2.2분) → 약 :23 화면·에이전트
```

### 수집 — 놓친 데이터는 다시 못 받는다

<p align="center"><img src="docs/assets/architecture/02-data-pipeline.png" width="100%" alt="TMS 데이터 파이프라인"></p>

- 팀 PC의 Airflow 대신 **10분마다 도는 Lambda 하나**로 받습니다. 10-29 ~ 12-10에 5,458회, 오류 0.
- 원문은 바뀌었을 때만 gzip으로 저장하고(29배 압축), 점검을 통과한 폴더에만 `_SUCCESS` 표지를 씁니다.
- 실행 시각과 원천이 바뀐 시각을 따로 남겨 **"수집 중단"과 "원천 갱신 없음"을 구분**합니다.

### 정제 — 모두가 같은 약속으로

- Silver는 거르지 않고 표시만 합니다. 못 쓰는 이유를 `status`로 남기고, 보간이나 0 대체를 하지 않습니다.
- 국내 표는 **Iceberg**라 최근 이틀을 원자적으로 교체하고, 학습은 스냅샷 ID로 고정해 재현합니다.
- 잡이 성공해도 **계약 검사**가 열·중복·피처 재계산을 다시 확인해, 어긴 항목을 메일로 알립니다.

→ [데이터 파이프라인 상세](docs/data-pipeline.md): EPA를 접고 대만 CEMS로 간 이유, 정제 규칙, 국내 데이터 통계, 합성 데이터

### 모델 — 같은 조건에서 정직하게 비교한다

국내 과거 데이터가 없어 대만 CEMS 36개월로 시작했고, 최종 분류는 국내 실측으로 학습한 CatBoost입니다. 모델 설정 72개를 비교했고, 놓치는 비용이 더 커서 **F2**(재현율 중시)를 주로 봤습니다.

| 물질 | 모델 | 평가: 정밀도 / 재현율 | 운영: 정밀도 / 재현율 |
|---|---|---|---|
| NOx | CatBoost `N5.2-C` | 21.0% / 51.2% | 19.2% / 46.8% |
| SOx | CatBoost `S8.1-C-T1` | 13.5% / 36.2% | 18.0% / 54.5% |

<sub>운영은 12-18 현황판 값이며 모델이 입력을 받을 수 있던 행 기준입니다. 상태 이상·이력 부족으로 모델이 못 본 진입까지 분모에 넣으면 탐지율은 NOx 22.8%, SOx 29.5%입니다. 물질마다 평가 기간이 다르고, SOx는 실제 진입이 191건뿐이라 흔들림이 큽니다.</sub>

### 추론·판정 — 모델은 예측만, 판정은 규칙 파일이

<p align="center"><img src="docs/assets/architecture/05-train-inference.png" width="100%" alt="데이터 학습 및 추론 파이프라인"></p>

- 30분마다 Step Functions가 피처 계산 → SageMaker 서버리스 호출 → 판정 → 저장을 실행합니다. 745회 중 744회 성공.
- 모델은 "60분 안에 90%에 들어서나"만 답하고, **단계는 `rules.json`이 정합니다.** 모델을 바꿔도 판정 기준은 한 파일에서 보입니다.
- 학습에 쓴 피처 함수를 추론에서도 그대로 씁니다(66,682칸 비교, 차이 0).

#### 왜 그렇게 예측했나 — XAI (SHAP)

확률만 보여 주면 담당자가 믿고 움직이기 어렵습니다. 그래서 예측할 때마다 **SHAP 값**(피처 하나하나가 예측을 얼마나 올리고 내렸는지)을 함께 계산해, 영향이 큰 **3개를 "판단 근거"** 로 보여 줍니다.

| 실제 화면 예시 (NOx, 진입 확률 73%) | 그때 값 | 방향 |
|---|---|---|
| 위험선(90%)까지 남은 폭 | 2.3%p | ▲ 올림 |
| 최근 3시간 최고 | 88.2% | ▲ 올림 |
| 지금 비율 | 87.7% | ▲ 올림 |

- 근사가 아닌 **TreeSHAP**을 예측과 같은 호출에서 계산하고, 화면과 에이전트가 같은 값을 씁니다.
- SHAP 값은 확률(%p)이 아니라 log-odds라서, 화면에는 숫자 대신 **방향과 상대 크기**만 막대로 보여 줍니다.
- SHAP은 모델이 무엇을 보고 판단했는지이지, **배출이 늘어난 원인이 아닙니다.**

→ [모델과 추론 상세](docs/model-inference.md) · [모델 실험 72개 기록](docs/ml-experiments.md)

### 서비스 — 끊기지 않게

<p align="center"><img src="docs/assets/architecture/01-service.png" width="100%" alt="대시보드 에이전트 서비스 구성도 이중화"></p>

- CloudFront + S3 화면, ALB + EC2 API·에이전트, RDS. 시연 때는 서버·NAT·DB를 **두 AZ에 하나씩** 뒀습니다.
- 화면 뷰 조회를 2.9초 → **80ms**로 줄였고, 물질이 2종에서 7종으로 늘어도 전국 화면은 주 물질만 읽습니다.
- 시간당 요금이 붙는 자원은 스크립트 하나로 켜고 끕니다(하루 $0.05 / $5 / $8).

→ [서비스 인프라 상세](docs/service-infra.md)

### 에이전트 '모키' — 설명되게

- Supervisor가 데이터·판정·법령 에이전트에 일을 나눕니다. **모델은 도구를 고르기만 하고, 사용자가 보는 문장은 코드가 만듭니다.**
- 같은 15문항에서 LangGraph 기본 구성과 정답 수는 같고(13개), 질문당 모델 호출은 5.7회 → **1.4회**, 비용은 **1/4**입니다.
- 법령 답변은 Bedrock Knowledge Base로 근거를 붙이고, 입력은 정규식과 Bedrock Guardrails **두 겹**으로 검사합니다.

→ [에이전트·RAG·가드레일 상세](docs/agent-rag.md)

### 연기 CCTV — 숫자 밖의 굴뚝

<p align="center"><img src="docs/assets/architecture/10-smoke-live.png" width="100%" alt="실시간 연기 분석 CCTV 카메라 3대"></p>

- 허가받은 공장 라이브 카메라 3대를 YOLO11n으로 분석합니다. GPU 없이 프레임당 60ms.
- 연기 없는 사진 300장을 학습에 섞어 **오경보를 45.5% → 0.80%** 로 낮췄습니다.
- AWS에서 영상 수신이 봇 확인에 막혔을 때 우회하지 않고, 로컬에서 분석해 결과만 올리는 구조로 바꿨습니다.

→ [연기 CCTV 상세](docs/smoke-cctv.md)

### 운영 — 잘 돌고 있는지 숫자로 본다

- **Quick**은 지표의 추이를, **OpenSearch**는 흩어진 로그 그룹 10여 개의 사건 하나하나를 봅니다.
- 5분 안에 오류가 10건 이상이면 메일이 옵니다. 누락 칸, 계약 위반, 단계 상승도 메일로 알립니다.

→ [운영 상세](docs/operations.md): 역할별 KPI, 로그 수집, 하루 스케줄

## 5. 기술 선택

| 고른 것 | 버린 대안 | 이유 | 받아들인 대가 |
|---|---|---|---|
| 수집은 **Lambda 단독** | 팀 PC Docker + Airflow | PC는 꺼지고, 놓치면 끝 | 실행당 15분 제한 |
| **Step Functions** | Airflow, MWAA | 정해진 시각에 짧게 끝나는 일 3개. 상시 서버가 필요 없음 | 백필 명령을 따로 만듦 |
| 국내 표는 **Iceberg** | Parquet 폴더 | 날짜 범위 원자 교체, 스냅샷으로 학습 재현 | 카탈로그로만 읽어야 함 |
| 추론은 **SageMaker 서버리스** | 상시 엔드포인트 | 30분에 한 번 짧게 씀. 3일 약 $0.13 | 콜드 스타트 약 22초 |
| 서빙은 **RDS 복사본** | Athena 직접 조회 | 집계가 ms 단위, 대화 기록까지 같은 DB | 이중 저장 |
| 벡터 검색은 **로그용 OpenSearch에 함께** | pgvector, Serverless | 검색 서버 하나로 끝, 한국어 키워드와 섞어 검색 | 노드 하나를 나눠 씀 |

→ [기술 선택 전체 19개와 기획 대비 달라진 점](docs/decisions.md)

## 6. 대표 장애 3건

**① 에러는 0인데 데이터도 0이던 3일 (11-27 ~ 11-30)**
공단 API가 HTTP 200에 측정값 0건을 돌려줘 오류 알람은 조용했습니다. 원문 점검, "원천이 바뀐 시각" 기록, 매일 누락률 리포트가 잡아냈고, Silver는 빈 표로 덮어쓰는 대신 멈췄습니다.

**② 실패할수록 커지는 재처리 (12-10 ~ 12-14)**
backfill이 41일을 "바뀐 날짜"로 만들자 하루 요약이 시간 제한에 걸렸고, 실패할 때마다 다음 날 대상이 늘었습니다. 한 번에 묶던 커밋을 **날짜 단위**로 끊어 밀린 43일을 383초에 채웠습니다.

**③ 정렬 하나로 10배 느린 집계**
한글 이름을 조합한 키를 한국어 정렬 규칙으로 수천만 번 비교하던 게 원인이었습니다. 순서가 필요 없는 집계만 바이트 비교(`COLLATE "C"`)로 바꿔 주간 집계는 13초 → **1.2초**, 전국 리포트는 102초 → **7.2초**가 됐습니다(실데이터 8일, 243만 행).

→ [장애 기록 전체](docs/troubleshooting.md): 원본 속 중복 343만 줄, 조용히 빠진 예측, 그 밖의 20건

## 7. 회고와 한계

**지킨 원칙과 배운 것**

1. **원본은 고치지도 덮어쓰지도 않는다.** 틀렸으면 새 경로에 나란히 만든다. 그래서 재수집본과 비교할 수 있었다.
2. **성공한 잡도 의심한다.** 완성 표지, 계약 검사, 0행 가드가 "성공했는데 틀린 결과"를 막았다.
3. **"없음"과 "0", 원천 탓과 우리 탓을 나눈다.** 화면에 안 보이는 이 구분이 3일 장애를 잡았다.
4. **두 번 돌려도 결과가 같게 만든다.** 재처리는 작은 단위로 끊어 커밋한다.
5. **같은 규칙은 한 곳에만 둔다.** 학습·추론·화면 적재가 같은 피처 함수를 쓴다.
6. **측정해 보고 안 쓴 것도 결과다.** 합성 데이터, 회귀의 단계 판정, CO 모델.
7. **AI 에이전트는 계획까지, 실행은 사람이.** `terraform apply`와 `git push`는 설정으로 막았다.

**한계**

- **경고 다섯 번 중 한 번만 실제 진입입니다.** 놓친 초과는 되돌릴 수 없고 헛경보는 확인으로 끝나서 재현율을 우선한 결과입니다. 처음 기준에 다가가는 굴뚝과 낮은 농도에서 갑자기 오르는 굴뚝은 잘 못 잡습니다.
- **발표 당일(12-17) 오전 9시 ~ 오후 3시 반쯤 원본 13칸이 비었습니다.** 로그를 지운 뒤라 기관 장애인지 우리 문제인지 확인하지 못해 우리 책임으로 셌고, 그러면 책임 누락률은 1.06%로 목표를 넘습니다.
- 반복해서 쓴 Test 기간은 탐색 평가입니다. 독립 검증은 하지 못했습니다.
- 대만과 국내 측정 기준(산소 보정 등)이 같은지는 공식 근거로 확인하지 못했습니다.
- 에이전트 응답 시간 p95는 13.5초로 목표(안) 10초를 넘었습니다.
- 연기 모델은 화면의 0.5%보다 작은 연기를 약 40% 놓치고, 처음 보는 카메라의 흰 수증기 오경보가 17%입니다.

## 8. 기술 스택

### AWS (30여 개 서비스, Terraform 스택 16개)

| 분야 | 아이콘 | 서비스 |
|---|---|---|
| 저장 | <img src="docs/assets/stack/aws/s3.svg" width="28" alt="Amazon S3" title="Amazon S3"> | S3 (원본·EDA·추론·문서·로그·현황판·연기·상태 파일) |
| 수집·예약 | <img src="docs/assets/stack/aws/lambda.svg" width="28" alt="AWS Lambda" title="AWS Lambda"> <img src="docs/assets/stack/aws/eventbridge.svg" width="28" alt="Amazon EventBridge Scheduler" title="Amazon EventBridge Scheduler"> <img src="docs/assets/stack/aws/sqs.svg" width="28" alt="Amazon SQS" title="Amazon SQS"> | Lambda (20여 개), EventBridge Scheduler, SQS (DLQ) |
| 처리 | <img src="docs/assets/stack/aws/glue.svg" width="28" alt="AWS Glue" title="AWS Glue"> <img src="docs/assets/stack/aws/athena.svg" width="28" alt="Amazon Athena" title="Amazon Athena"> <img src="docs/assets/stack/aws/step-functions.svg" width="28" alt="AWS Step Functions" title="AWS Step Functions"> | Glue (Spark 5.0·6.0, Data Catalog, 크롤러), Apache Iceberg, Athena, Step Functions |
| ML | <img src="docs/assets/stack/aws/sagemaker.svg" width="28" alt="Amazon SageMaker" title="Amazon SageMaker"> | SageMaker (학습 잡, 서버리스 추론 엔드포인트) |
| AI | <img src="docs/assets/stack/aws/bedrock.svg" width="28" alt="Amazon Bedrock" title="Amazon Bedrock"> | Bedrock (Claude Haiku 4.5, Claude Sonnet 4.6, Titan Embeddings V2), Knowledge Bases, Guardrails |
| 검색·로그 | <img src="docs/assets/stack/aws/opensearch.svg" width="28" alt="Amazon OpenSearch Service" title="Amazon OpenSearch Service"> <img src="docs/assets/stack/aws/firehose.svg" width="28" alt="Amazon Data Firehose" title="Amazon Data Firehose"> <img src="docs/assets/stack/aws/cloudwatch.svg" width="28" alt="Amazon CloudWatch" title="Amazon CloudWatch"> | OpenSearch Service 2.19, Data Firehose, CloudWatch (로그·알람·구독 필터) |
| 서빙 | <img src="docs/assets/stack/aws/rds.svg" width="28" alt="Amazon RDS" title="Amazon RDS"> <img src="docs/assets/stack/aws/ec2.svg" width="28" alt="Amazon EC2" title="Amazon EC2"> <img src="docs/assets/stack/aws/ec2-auto-scaling.svg" width="28" alt="EC2 Auto Scaling" title="EC2 Auto Scaling"> <img src="docs/assets/stack/aws/elb.svg" width="28" alt="Elastic Load Balancing" title="Elastic Load Balancing"> <img src="docs/assets/stack/aws/ecr.svg" width="28" alt="Amazon ECR" title="Amazon ECR"> <img src="docs/assets/stack/aws/cloudfront.svg" width="28" alt="Amazon CloudFront" title="Amazon CloudFront"> <img src="docs/assets/stack/aws/route53.svg" width="28" alt="Amazon Route 53" title="Amazon Route 53"> <img src="docs/assets/stack/aws/acm.svg" width="28" alt="AWS Certificate Manager" title="AWS Certificate Manager"> <img src="docs/assets/stack/aws/cognito.svg" width="28" alt="Amazon Cognito" title="Amazon Cognito"> <img src="docs/assets/stack/aws/waf.svg" width="28" alt="AWS WAF" title="AWS WAF"> <img src="docs/assets/stack/aws/ivs.svg" width="28" alt="Amazon IVS" title="Amazon IVS"> | RDS PostgreSQL 16, EC2 Auto Scaling, ALB, ECR, CloudFront, Route 53, ACM, Cognito, WAF, IVS |
| 운영 | <img src="docs/assets/stack/aws/quicksight.svg" width="28" alt="Amazon Quick Sight" title="Amazon Quick Sight"> <img src="docs/assets/stack/aws/sns.svg" width="28" alt="Amazon SNS" title="Amazon SNS"> <img src="docs/assets/stack/aws/budgets.svg" width="28" alt="AWS Budgets" title="AWS Budgets"> <img src="docs/assets/stack/aws/cost-explorer.svg" width="28" alt="AWS Cost Explorer" title="AWS Cost Explorer"> | Amazon Quick (SPICE), SNS, Budgets, Cost Explorer |
| 네트워크·보안 | <img src="docs/assets/stack/aws/vpc.svg" width="28" alt="Amazon VPC" title="Amazon VPC"> <img src="docs/assets/stack/aws/iam.svg" width="28" alt="AWS IAM" title="AWS IAM"> <img src="docs/assets/stack/aws/systems-manager.svg" width="28" alt="AWS Systems Manager" title="AWS Systems Manager"> <img src="docs/assets/stack/aws/secrets-manager.svg" width="28" alt="AWS Secrets Manager" title="AWS Secrets Manager"> <img src="docs/assets/stack/aws/kms.svg" width="28" alt="AWS KMS" title="AWS KMS"> | VPC (NAT·보안그룹·엔드포인트), IAM (최소 권한·GitHub OIDC), SSM Parameter Store, Secrets Manager, KMS |

<sub>아이콘: <a href="https://aws.amazon.com/architecture/icons/">AWS Architecture Icons</a> (2025-07-31 패키지)</sub>

### 언어·데이터·ML

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-4479A1?logo=postgresql&logoColor=white)
![Apache Spark](https://img.shields.io/badge/Apache%20Spark-E25A1C?logo=apachespark&logoColor=white)
![Apache Iceberg](https://img.shields.io/badge/Apache%20Iceberg-4E8EE9)
![Apache Kafka](https://img.shields.io/badge/Apache%20Kafka-231F20?logo=apachekafka&logoColor=white)
![Apache Airflow](https://img.shields.io/badge/Apache%20Airflow-017CEE?logo=apacheairflow&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![CatBoost](https://img.shields.io/badge/CatBoost-FFCC00)
![LightGBM](https://img.shields.io/badge/LightGBM-02569B)
![XGBoost](https://img.shields.io/badge/XGBoost-189FDD)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![YOLO](https://img.shields.io/badge/YOLO11-111F68)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)

### 서버·화면·인프라

![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?logo=terraform&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

→ [버전까지 적은 전체 목록](docs/tech-stack.md)

## 9. 팀과 일하는 방식

| 역할 | GitHub | 맡은 일 | 한 줄 미션 |
|---|---|---|---|
| A 플랫폼·AWS·통합 | `SungChul23` | 수집·Silver 실행·서빙·추론·운영 인프라, 화면 | 모두가 같은 환경에서 끊김 없이 돌게 한다 |
| B 수집·Bronze | `olchangiagi` | 수집 설계, Kafka·합성 데이터, 연기 CCTV | 놓친 데이터는 다시 못 받는다 — 누락 1% 이하 |
| C 데이터 계약·Silver | `gjfeel4512` | 정제 규칙·계약·ML-ready 정의 | 모두가 같은 약속으로 데이터를 읽고 쓴다 |
| D 분석·화면·RAG | `jaeyan42` | 관제 화면·API·에이전트 | 결과를 보이게, 설명되게 한다 |
| E 판정·AI·MLOps | `doeun-1202` | 모델 실험·평가·판정 규칙 | 규칙과 모델을 같은 조건에서 정직하게 비교한다 |

- **명세 먼저(Spec Kit).** 새 기능은 `spec → plan → tasks → 구현` 순서로, PR에 명세와 코드를 함께 올렸습니다. 명세 48개.
- **규칙 파일 하나.** 사람과 AI 코딩 에이전트(Claude Code·Codex)가 같은 [`AGENTS.md`](AGENTS.md)를 읽습니다.
- **역할별 폴더와 리뷰어.** CODEOWNERS로 담당 리뷰를 정하고 `main`은 승인 1명을 거칩니다. 머지한 PR 84개.

<details>
<summary><b>저장소 구조</b></summary>

```
infra/stacks/          Terraform 스택 16개 (업무 단위로 독립 적용)
infra/modules/         raw-archive, scheduled-collector
services/              수집 · 누락률 · Silver · RDS 적재 · 추론 · 로그 · 현황판 · RAG · 가드 · API · 에이전트
k_tms_synthetic*/      합성 데이터 생성기
smoke-video-analysis/  연기 영상 분석
specs/                 역할별 명세
scripts/teardown/      AWS 자원 정리 스크립트
docs/                  아래 상세 문서와 그림
```
화면은 별도 저장소 `SungChul23/smokestack-guard-web-v3`에 있습니다.
</details>

## 상세 문서

| 문서 | 내용 |
|---|---|
| [데이터 파이프라인](docs/data-pipeline.md) | 수집, Silver·ML-ready, 국내 데이터 통계, 합성 데이터 |
| [모델과 추론](docs/model-inference.md) · [실험 기록](docs/ml-experiments.md) | 비교 과정, 판정 규칙, SHAP, 실험 72개 |
| [서비스 인프라](docs/service-infra.md) | 이중화, 대시보드 적재, 비용 |
| [에이전트·RAG·가드레일](docs/agent-rag.md) | 구조, 대화 저장, 차단 장치, 검색 |
| [연기 CCTV](docs/smoke-cctv.md) | YOLO 모델 선정, 라이브 송출, 경보 메일 |
| [운영](docs/operations.md) | KPI 현황판, 로그 검색, 알림, 하루 스케줄 |
| [기술 선택](docs/decisions.md) · [장애 기록](docs/troubleshooting.md) | 버린 대안과 대가, 트러블슈팅 |
| [기술 스택](docs/tech-stack.md) · [연대기](docs/timeline.md) · [명세 색인](docs/spec-index.md) | 버전 목록, 날짜별 기록, spec 48개 |
