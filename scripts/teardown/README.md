# 프로젝트 종료: AWS 자원 정리 (#166)

팀 계정(`952900391026`, 서울)의 자원을 순서대로 내리는 배치 셸이다. **목표는 새 계정처럼 보관비까지 0으로 만드는 것**이고, 남길 데이터는 로컬 PC에만 둔다. 조사 목록은 노션 "AWS 자원 정리 목록"(12-17)에 있다.

- **기본은 dry-run이다.** `--apply`가 있을 때만 지우고, 묻지 않고 끝까지 간다. 스택마다 확인하려면 `--ask`를 붙인다.
- 중간에 실패하면 그 자리에서 멈추고 이어서 할 명령을 출력한다. 처음부터 다시 하지 않는다.
- AI 에이전트는 이 스크립트를 `--apply`로 실행하지 않는다(AGENTS.md). 사람이 WSL에서 실행한다.
- 실행 기록은 `logs/`에 남는다(커밋하지 않음). 비밀값·액세스 키 ID는 출력하지 않는다.

## 실행 순서

```bash
cd scripts/teardown

./teardown.sh status                 # 0. 지금 남은 자원·버킷 크기 (읽기 전용)

./teardown.sh backup                 # 1. 백업할 것 미리 보기
./teardown.sh backup --apply         #    다시 받을 수 없는 원본 → ~/smokestack-backup

./teardown.sh stacks                 # 2. 스택별 plan -destroy 요약 (dry-run)
./teardown.sh stacks --apply         #    막는 곳 처리 + terraform destroy 7단계
./teardown.sh stacks --apply --from tms-network   # 중간에 멈췄으면 그 스택부터 다시

./teardown.sh console                # 3. Terraform 밖 자원 미리 보기
./teardown.sh console --apply        #    (stacks가 끝난 뒤에만 실행됨)

./teardown.sh status                 # 4. 남은 것 확인. 다음 날 Cost Explorer도 본다
```

`./teardown.sh all --apply`는 backup(백업 표시가 있으면 건너뜀) → stacks → console → status를 한 번에 한다.

중간에 멈췄을 때 이어 가기 (처음부터 다시 하지 않는다):

```bash
./teardown.sh stacks --apply --from <멈춘 스택>   # 출력된 명령 그대로
./teardown.sh console --apply                      # stacks가 끝난 뒤
```

`--from` 없이 처음부터 다시 돌리면 이미 지운 스택을 다른 스택이 찾지 못해 plan이 실패할 수 있다. 버킷 비우기·이미 없는 자원은 다시 실행해도 건너뛴다.

## 환경 변수

| 변수 | 기본 | 뜻 |
|---|---|---|
| `TF` | `/mnt/c/terraform/terraform.exe`(있으면) | Terraform 실행 파일. WSL의 1.11은 버전 조건(`~> 1.15.0`)에 안 맞는다 |
| `BACKUP_DIR` | `~/smokestack-backup` | 백업 위치. 실제 사업장명이 들어 있어 저장소·공개 위치에 두지 않는다 |
| `INCLUDE_TW` | `0` | `1`이면 대만 재수집 원본(`bronze2/tw_cems/`)도 백업 |
| `SKIP_BACKUP_CHECK` | `0` | `1`이면 백업 표시 없이 원본 버킷을 비운다 |
| `DELETE_RDS_SNAPSHOTS` | `1` | RDS 수동 스냅샷(destroy 때 생기는 최종 스냅샷 포함)을 지운다. `0`이면 남김(20GB당 한 달 약 2달러) |
| `INCLUDE_TEAM` | `1` | 팀원 콘솔 자원(SageMaker 도메인·노트북, 초기 EDA 버킷 6개, 콘솔 역할·정책)도 지운다. `0`이면 남김 |
| `TF_VAR_alert_email`, `TF_VAR_playback_public_key` | 자리표시 값 | destroy는 값을 쓰지 않지만 기본값이 없어 필요하다. 실제 값을 넣지 않아도 된다 |

## 백업하는 것 (`backup`)

원본 버킷 `smokestack-tms-raw-…`에서 둘만 로컬 PC로 받는다(약 140MB).

- `tms_cleansys/` — 국내 수집 원본(Bronze). **다시 받을 수 없다.** RDS·Silver는 이것으로 다시 만든다
- `ref/` — D의 사업장 기준표(실제 사업장명·좌표, 사람이 올림)

나머지는 버린다: RDS 전체(정제된 복사본), Silver·ML-ready·추론 결과(AI 판정 기록 포함), RAG 문서, 합성 원본·태그, 현황판 요약(Quick 화면은 PDF로 남김), 대만 원본(공개 출처에서 다시 받음, `INCLUDE_TW=1`이면 함께 백업). 팀원 결과물(E의 모델 파일, B의 연기 감지 기록)은 각 담당이 챙긴다.

## destroy 순서 (`stacks`)

스택끼리는 이름·태그로 다른 스택 자원(VPC, 서버 역할, 원본 버킷, Route 53 영역)을 찾는다. 찾는 쪽을 먼저 지운다. 1단계 안에서도 순서가 있다: `tms-inference` → `tms-dashboard-load`(pg8000 레이어) → `tms-silver`(규칙 레이어).

| 단계 | 스택 | destroy 전에 스크립트가 하는 일 |
|---|---|---|
| 1 | `tms-smoke-live` | 기록 버킷 비우기, 작업자 IAM 사용자의 액세스 키(사람이 만듦) 삭제 |
| 1 | `tms-agent-guard`, `tms-dashboard-load`, `tms-synthetic`, `tms-silver` | — |
| 1 | `tms-rag` | 문서 버킷 비우기 |
| 1 | `tms-ops-dashboard`, `tms-eda` | Athena 워크그룹(`tms-ops`·`tms-eda`)을 저장 쿼리·기록까지 먼저 삭제, 각 버킷 비우기 |
| 1 | `tms-inference` | 결과 버킷 비우기, ECR `tms-inference-serving` 이미지 삭제 |
| 2 | `tms-app` | ECR `tms-dashboard-api`·`tms-dashboard-agent` 이미지 삭제 |
| 2 | `tms-database` | — (destroy가 최종 스냅샷 `tms-db-final-…`을 만든다) |
| 2 | `tms-log-search` | 실패분 버킷 비우기. 이 스택이 읽는 그룹 `tms-rag-users`(1단계 `tms-rag`가 지움)를 빈 그룹으로 잠깐 만들고 destroy 뒤 지운다. OpenSearch 도메인은 직접 지우고 사라질 때까지 기다린다(`rag-docs` 인덱스가 nori 플러그인을 써서 Terraform이 플러그인 연결을 끊지 못함) |
| 3 | `tms-serving` | 화면 버킷 비우기, Cognito 사용자 풀 삭제 보호 끄기 |
| 4 | `tms-network` | — (VPC 안 Lambda·Quick 네트워크 인터페이스가 늦게 풀려 실패하면 5분 뒤 최대 4번 다시 시도) |
| 5 | `tms-collection` | 백업 표시 확인 → 원본 버킷 비우기. **여기서 10분 수집이 멈춘다** |
| 6 | `tms-foundation` | — |
| 7 | `infra/bootstrap` | 상태 버킷 비우기(로컬 상태라 마지막) |

`prevent_destroy = true`가 걸린 4곳(`tms-eda` 버킷, `modules/raw-archive` 원본 버킷, `tms-foundation` Route 53 영역, `bootstrap` 상태 버킷)은 그 스택 destroy 직전에 파일을 `false`로 바꾸고, 끝나면(실패해도) `true`로 되돌린다. 저장소에 변경이 남지 않는다.

버킷은 모두 `force_destroy = false`라 비우지 않으면 destroy가 멈춘다. 버전 관리 버킷(raw, eda, inference, rag, tfstate)은 지난 버전·삭제 표식까지 지운다.

Quick 구독은 **stacks 뒤에** 해지한다. 먼저 해지하면 `tms-ops-dashboard`의 Quick 자원을 Terraform이 지우지 못한다.

## Terraform 밖 자원 (`console`)

항상 지우는 것(A가 만든 것):

- Glue `cems-eda전용` 잡, `tw-cems-eda-crawler`, DB `tms_bronze_test`·`tms_silver_test`
- SSM `/tms/` 아래 남은 파라미터(사람이 등록한 API 키·OAuth·초대 코드 등, 이름만 출력)
- Secrets Manager `tms/…`·`rds!…` 남은 비밀(30일 복구 대기 없이 바로 삭제)
- 키 페어 `tms-bastion`, 보안그룹 `launch-wizard-1`(기본 VPC)
- Glue·SageMaker가 자동으로 만든 로그 그룹, 예산 "굴뚝 TMS 프로젝트 비용 경고"

- RDS 수동 스냅샷 전부(destroy가 만든 최종 스냅샷 포함, `DELETE_RDS_SNAPSHOTS=0`이면 남김)

- 팀원 자원(SageMaker 도메인·노트북, 초기 EDA 버킷 6개, 콘솔 역할·정책). `INCLUDE_TEAM=0`이면 남김. E의 모델 파일, B의 연기 감지 기록은 지우기 전에 각 담당이 챙긴다

지울 수 없거나 남아도 비용이 없는 것: 기본 VPC, Athena `primary` 워크그룹, SageMaker 학습 작업 기록, AWS 관리형 KMS 키.

사람이 콘솔에서 할 것: Quick 구독 해지, IAM 사용자 `de-ai-*`·`tms_mentor`와 그룹(지금 쓰는 사용자 권한도 그룹에서 온다), AWS 밖(도메인 자동 갱신, Google OAuth 클라이언트, GitHub 배포 설정, 로컬 키).

## IAM (`iam`, 맨 마지막)

`console`까지 끝나고 `status`가 비어 있을 때 실행한다. IAM은 요금이 없어 청구와는 무관하고, 계정을 새 계정 상태로 만들기 위한 정리다.

- 지우는 것: 실행하는 사용자 외 모든 IAM 사용자(콘솔 비밀번호·액세스 키·MFA·정책·그룹 소속을 떼고 삭제), 그 사용자가 속하지 않은 그룹, 모든 고객 관리형 정책, 서비스 연결 역할을 뺀 모든 역할, 인스턴스 프로필
- 남기는 것: 실행하는 사용자와 그 그룹(권한의 출처라 스스로 지우면 중간에 끊긴다), 서비스 연결 역할(`/aws-service-role/`, AWS 관리·무료)
- 남긴 사용자와 그룹은 루트로 콘솔에서 지운다. 이 PC의 `~/.aws/credentials`에서도 그 키를 지운다.

## 1월 청구 0달러를 위한 확인 (12월분 제외)

12-18 Cost Explorer로 본 12월 비용(1~17일): AWS 약 155달러 + AWS Marketplace 약 36달러.

- **Marketplace = Bedrock의 Claude 모델 사용료다**(12월 Haiku 4.5 약 32달러, Sonnet 4.6 약 0.25달러, 11월 Sonnet 약 10달러). 쓴 토큰만큼만 청구되고 고정 구독료는 없다. `tms-app`(에이전트 서버)·`tms-rag`를 내리면 0이 된다. Marketplace 콘솔 → Manage subscriptions의 모델 구독은 남아도 비용이 없다(깔끔하게 하려면 사람이 해지).
- **Quick은 12-31 전에 해지한다.** 사용자당 월 요금이라 1월로 넘어가면 1월 요금이 붙는다.
- **Route 53 호스팅 영역은 매월 1일에 그달 요금(0.5달러)이 붙는다.** `tms-foundation`을 12-31 전에 지운다.
- **Cost Explorer API는 호출마다 0.01달러다**(12월에 이미 2.13달러). 1월에는 콘솔 화면으로만 보고 `aws ce …` 명령을 쓰지 않는다. 이 스크립트는 Cost Explorer를 부르지 않는다.
- 확인함(12-18, 없음): 고객 관리형 KMS 키, EBS 스냅샷·AMI·붙지 않은 볼륨, CloudWatch 대시보드, Backup 볼트, Bedrock 프로비저닝 처리량, Savings Plans·예약 인스턴스, 유료 지원 플랜.
- 예산은 2개까지 무료지만 콘솔 단계에서 모두 지운다. 1월 청구는 2월 초에 콘솔 Billing에서 확인한다.

## 막히면

- 스크립트는 실패한 자리에서 멈추고 다시 시작할 명령(`--from <스택>`)을 출력한다.
- 이미 지운 버킷·저장소·사용자는 "없음, 건너뜀"으로 넘어가므로 같은 명령을 다시 실행해도 된다.
