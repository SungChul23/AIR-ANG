#!/usr/bin/env bash
# 프로젝트 종료: 팀 계정 AWS 자원을 순서대로 내리는 배치 셸 (#166)
#
#   ./teardown.sh status                 # 지금 남은 자원과 버킷 크기 (읽기 전용)
#   ./teardown.sh backup  [--apply]      # 다시 받을 수 없는 원본을 로컬로 복사
#   ./teardown.sh stacks  [--apply] [--from <스택>]   # 막는 곳 처리 + terraform destroy 7단계
#   ./teardown.sh console [--apply]      # Terraform 밖(콘솔) 자원 삭제
#   ./teardown.sh all     [--apply]      # backup → stacks → console → status
#   ./teardown.sh iam     [--apply]      # 맨 마지막: 지금 실행하는 사용자와 그 그룹만 빼고 IAM 사용자·그룹·정책·역할 삭제
#
# 기본은 dry-run이다. --apply가 있을 때만 지우고, 묻지 않고 끝까지 간다(스택마다 확인하려면 --ask).
# 중간에 실패하면 그 자리에서 멈추고 이어서 할 명령(--from <스택>)을 출력한다. 처음부터 다시 하지 않는다.
# 실행 기록은 logs/에 남는다. 비밀값·액세스 키 ID는 출력하지 않는다.
# 자세한 순서와 결정 사항: README.md
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# shellcheck source=lib.sh
source "$HERE/lib.sh"

# ---------- 설정 (환경 변수로 바꿀 수 있음) ----------
# Terraform: WSL에서는 Windows용 1.15.8을 쓴다 (WSL의 terraform은 1.11이라 버전 조건에 안 맞음)
if [[ -z "${TF:-}" ]]; then
  if [[ -x /mnt/c/terraform/terraform.exe ]]; then TF=/mnt/c/terraform/terraform.exe; else TF=terraform; fi
fi
BACKUP_DIR="${BACKUP_DIR:-$HOME/smokestack-backup}"
INCLUDE_TW="${INCLUDE_TW:-0}"                       # 1이면 대만 재수집 원본(약 85GB)도 백업
INCLUDE_TEAM="${INCLUDE_TEAM:-1}"                   # 기본 삭제(새 계정처럼). 0이면 팀원 콘솔 자원(SageMaker·초기 EDA 버킷·콘솔 역할·정책)을 남김
DELETE_RDS_SNAPSHOTS="${DELETE_RDS_SNAPSHOTS:-1}"   # 기본 삭제(보관비 0 목표). 0이면 RDS 수동 스냅샷(destroy가 만든 최종 스냅샷 포함)을 남김
SKIP_BACKUP_CHECK="${SKIP_BACKUP_CHECK:-0}"         # 1이면 원본 버킷을 백업 확인 없이 비움

# destroy는 변수 값을 쓰지 않지만, 기본값 없는 변수는 값이 있어야 plan이 돈다. 비밀이 아닌 자리표시 값.
export TF_VAR_alert_email="${TF_VAR_alert_email:-teardown@example.invalid}"
export TF_VAR_playback_public_key="${TF_VAR_playback_public_key:-$'-----BEGIN PUBLIC KEY-----\nteardown\n-----END PUBLIC KEY-----'}"
export WSLENV="${WSLENV:+$WSLENV:}TF_VAR_alert_email:TF_VAR_playback_public_key:AWS_PROFILE:AWS_REGION"

STACKS="$REPO/infra/stacks"
RAW_BUCKET="smokestack-tms-raw-${ACCOUNT_ID}"
TFSTATE_BUCKET="smokestack-tfstate-${ACCOUNT_ID}"

# destroy 순서. 뒤 단계 스택은 앞 단계 스택이 쓰는 VPC·역할·버킷·영역을 만든다.
STAGES=(
  "1:tms-smoke-live tms-agent-guard tms-rag tms-ops-dashboard tms-inference tms-dashboard-load tms-synthetic tms-silver tms-eda"
  "2:tms-app tms-database tms-log-search"
  "3:tms-serving"
  "4:tms-network"
  "5:tms-collection"
  "6:tms-foundation"
  "7:bootstrap"
)

# ---------- 인자 ----------
CMD="${1:-}"; shift || true
APPLY=0; AUTO_YES=1; ASK=0; FROM=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --yes)   AUTO_YES=1 ;;
    --ask)   ASK=1 ;;
    --from)  FROM="${2:?--from 다음에 스택 이름}"; shift ;;
    *) die "모르는 인자: $1" ;;
  esac
  shift
done
[[ "$ASK" == "1" ]] && AUTO_YES=0
export APPLY AUTO_YES

mkdir -p "$HERE/logs"
SUFFIX=""; [[ "$APPLY" == "1" ]] && SUFFIX="-apply"
LOG="$HERE/logs/$(date +%Y%m%d-%H%M%S)-${CMD:-help}${SUFFIX}.log"
exec > >(tee -a "$LOG") 2>&1
trap 'prevent_restore' EXIT

preflight() {
  local who
  who=$(aws sts get-caller-identity --query Account --output text 2>/dev/null) || die "AWS 자격 증명 없음"
  [[ "$who" == "$ACCOUNT_ID" ]] || die "다른 계정($who)이다. 팀 계정 $ACCOUNT_ID에서만 실행한다"
  log "계정 $ACCOUNT_ID / 리전 $REGION / $([[ $APPLY == 1 ]] && echo '실제 삭제(--apply)' || echo 'dry-run (아무것도 지우지 않음)')"
  log "기록: $LOG"
}

# 삭제 금지가 걸린 파일 (스택 → 파일)
prevent_file() {
  case "$1" in
    tms-eda)        echo "$STACKS/tms-eda/main.tf" ;;
    tms-collection) echo "$REPO/infra/modules/raw-archive/main.tf" ;;
    tms-foundation) echo "$STACKS/tms-foundation/main.tf" ;;
    bootstrap)      echo "$REPO/infra/bootstrap/main.tf" ;;
  esac
}

# ---------- 스택별로 destroy 전에 할 일 ----------
pre_destroy() {
  local pf
  pf=$(prevent_file "$1")
  if [[ -n "$pf" ]]; then prevent_off "$pf"; fi
  case "$1" in
    tms-smoke-live)
      empty_bucket "smokestack-vision-live-${ACCOUNT_ID}"
      delete_access_keys "tms-smoke-live-worker" ;;        # Terraform 밖에서 사람이 만든 키
    tms-rag)        empty_bucket "smokestack-tms-rag-${ACCOUNT_ID}" ;;
    tms-ops-dashboard)
      delete_workgroup "tms-ops"
      empty_bucket "smokestack-tms-ops-${ACCOUNT_ID}" ;;
    tms-inference)
      empty_bucket "smokestack-tms-inference-${ACCOUNT_ID}"
      empty_ecr "tms-inference-serving" ;;
    tms-eda)
      delete_workgroup "tms-eda"
      empty_bucket "smokestack-tms-eda-${ACCOUNT_ID}" ;;
    tms-app)
      empty_ecr "tms-dashboard-api"
      empty_ecr "tms-dashboard-agent" ;;
    tms-log-search)
      empty_bucket "smokestack-tms-logs-${ACCOUNT_ID}"
      # 이 스택은 tms-rag의 그룹 tms-rag-users를 data로 읽는데, tms-rag(1단계)는 OpenSearch(이 스택)를 읽어 먼저 지워야 한다.
      # 서로 기대는 고리를 풀려고 빈 그룹을 잠깐 만들고 destroy 뒤 지운다.
      if ! aws iam get-group --group-name tms-rag-users >/dev/null 2>&1; then
        log "  임시 빈 그룹 tms-rag-users 만들기 (destroy 뒤 지움)"
        run aws iam create-group --group-name tms-rag-users --query Group.GroupName --output text
      fi
      delete_opensearch_domain "tms-logs" ;;
    tms-serving)
      empty_bucket "smokestack-tms-web-${ACCOUNT_ID}"
      cognito_unprotect ;;
    tms-collection)
      if [[ "$APPLY" == "1" && "$SKIP_BACKUP_CHECK" != "1" && ! -f "$BACKUP_DIR/.backup-done" ]]; then
        die "원본 백업 표시($BACKUP_DIR/.backup-done)가 없다. 먼저 ./teardown.sh backup --apply (백업 없이 지우려면 SKIP_BACKUP_CHECK=1)"
      fi
      confirm "원본 버킷 $RAW_BUCKET 을 비운다. 국내 수집 원본은 다시 받을 수 없다."
      empty_bucket "$RAW_BUCKET" ;;
    bootstrap)
      empty_bucket "$TFSTATE_BUCKET" ;;
  esac
}

# Cognito 삭제 보호를 끈다. update-user-pool은 빠진 설정을 기본값으로 되돌리므로 지우기 직전에만 한다.
cognito_unprotect() {
  local id   # 이름은 infra/stacks/tms-serving/auth.tf
  id=$(aws cognito-idp list-user-pools --max-results 60 --query "UserPools[?Name=='tms-users'].Id | [0]" --output text)
  [[ -n "$id" && "$id" != "None" ]] || { log "  Cognito 사용자 풀: 없음, 건너뜀"; return 0; }
  log "  Cognito 사용자 풀 $id 삭제 보호 끄기"
  run aws cognito-idp update-user-pool --user-pool-id "$id" --deletion-protection INACTIVE
}

# 스택별로 destroy 뒤에 할 일
post_destroy() {
  case "$1" in
    tms-log-search)
      # tms-rag(1단계)가 진짜 그룹을 이미 지웠으므로, 여기 남은 tms-rag-users는 임시 그룹이다
      if aws iam get-group --group-name tms-rag-users >/dev/null 2>&1; then
        log "  임시 그룹 tms-rag-users 지우기"
        run aws iam delete-group --group-name tms-rag-users
      fi ;;
  esac
}

cmd_stacks() {
  local started=0 stage num names s retries
  [[ -z "$FROM" ]] && started=1
  for stage in "${STAGES[@]}"; do
    num="${stage%%:*}"; names="${stage#*:}"
    for s in $names; do
      [[ "$s" == "$FROM" ]] && started=1
      [[ "$started" == "1" ]] || continue
      log "── ${num}단계: $s"
      [[ "$s" == "tms-collection" ]] && warn "이 스택을 지우면 10분 수집이 멈춘다"
      pre_destroy "$s"
      confirm "$s terraform destroy"
      # 실패하면 다시 비우고(destroy 도중 살아 있는 서버가 버킷에 새로 쓸 수 있음) 다시 시도.
      # tms-network는 VPC 안 Lambda·Quick 네트워크 인터페이스가 늦게 풀려 5분씩 기다린다.
      if [[ "$s" == "bootstrap" ]]; then
        tf_stack "$REPO/infra/bootstrap" 3 30 pre_destroy
      elif [[ "$s" == "tms-network" ]]; then
        tf_stack "$STACKS/$s" 4 300 pre_destroy
      else
        tf_stack "$STACKS/$s" 3 30 pre_destroy
      fi
      prevent_restore
      post_destroy "$s"
    done
  done
  [[ "$started" == "1" ]] || die "--from 스택 이름을 찾지 못함: $FROM"
  log "stacks 끝"
}

cmd_backup() {
  local dest="$BACKUP_DIR"
  log "백업 위치: $dest"
  bucket_exists "$RAW_BUCKET" || die "원본 버킷이 없다"
  # 챙기는 것은 둘: 국내 수집 원본(다시 받을 수 없음), 사업장 기준표(사람이 올림). 나머지는 버린다(README)
  local prefixes=("tms_cleansys/" "ref/")
  [[ "$INCLUDE_TW" == "1" ]] && prefixes+=("bronze2/tw_cems/")
  for p in "${prefixes[@]}"; do
    aws s3 ls "s3://$RAW_BUCKET/$p" --recursive --summarize | tail -2 | tr '\n' ' ' | sed "s#^#  $p #"; echo
    if [[ "$APPLY" == "1" ]]; then
      aws s3 sync "s3://$RAW_BUCKET/$p" "$dest/$p" --only-show-errors
    else
      printf '  (dry-run) s3://%s/%s → %s/%s\n' "$RAW_BUCKET" "$p" "$dest" "$p"
    fi
  done
  if [[ "$APPLY" == "1" ]]; then
    date -Iseconds > "$dest/.backup-done"
    log "백업 끝: $(du -sh "$dest" | cut -f1). 실제 사업장명이 들어 있어 저장소·공개 위치에 올리지 않는다"
  fi
}

cmd_console() {
  if aws ec2 describe-vpcs --filters Name=cidr,Values=10.20.0.0/16 --query 'Vpcs[0].VpcId' --output text | grep -q '^vpc-'; then
    [[ "$APPLY" == "1" ]] && die "서비스 VPC가 아직 있다. stacks를 먼저 끝낸다 (Terraform 자원과 섞이지 않게)"
    warn "서비스 VPC가 아직 있다(dry-run이라 계속). --apply는 stacks 뒤에만 된다"
  fi

  log "── A가 만든 콘솔 자원"
  log "  Glue 시험 자원"
  if aws glue get-job --job-name "cems-eda전용" >/dev/null 2>&1; then run aws glue delete-job --job-name "cems-eda전용"; fi
  if aws glue get-crawler --name "tw-cems-eda-crawler" >/dev/null 2>&1; then run aws glue delete-crawler --name "tw-cems-eda-crawler"; fi
  for db in tms_bronze_test tms_silver_test; do
    if aws glue get-database --name "$db" >/dev/null 2>&1; then run aws glue delete-database --name "$db"; fi
  done

  log "  SSM 파라미터 (/tms/ 아래 남은 것 = 사람이 등록한 비밀·설정값. 이름만 출력)"
  local params
  params=$(aws ssm describe-parameters --parameter-filters Key=Name,Option=BeginsWith,Values=/tms/ --query 'Parameters[].Name' --output text)
  local -a plist=()
  read -r -a plist <<<"$params"
  for p in "${plist[@]}"; do echo "    $p"; done
  local i   # delete-parameters는 한 번에 10개까지
  for ((i = 0; i < ${#plist[@]}; i += 10)); do
    run aws ssm delete-parameters --names "${plist[@]:i:10}" --query InvalidParameters --output text
  done

  log "  EC2 키 페어·보안그룹 (기본 VPC)"
  if aws ec2 describe-key-pairs --key-names tms-bastion >/dev/null 2>&1; then run aws ec2 delete-key-pair --key-name tms-bastion; fi
  local sg
  sg=$(aws ec2 describe-security-groups --filters Name=group-name,Values=launch-wizard-1 --query 'SecurityGroups[0].GroupId' --output text)
  if [[ "$sg" == sg-* ]]; then run aws ec2 delete-security-group --group-id "$sg"; fi

  log "  로그 그룹 (Glue·SageMaker가 자동으로 만든 것, 남은 Terraform 밖 로그)"
  local lg
  for lg in $(aws logs describe-log-groups --query 'logGroups[].logGroupName' --output text); do
    case "$lg" in
      /aws-glue/*|/aws/sagemaker/*|aws-waf-logs-tms-*|/aws/lambda/tms-*|/tms/*) run aws logs delete-log-group --log-group-name "$lg" ;;
    esac
  done

  log "  예산 (서비스 예산 tms-monthly·tms-smoke-live-ivs는 Terraform이 지움)"
  if aws budgets describe-budget --account-id "$ACCOUNT_ID" --budget-name "굴뚝 TMS 프로젝트 비용 경고" >/dev/null 2>&1; then run aws budgets delete-budget --account-id "$ACCOUNT_ID" --budget-name "굴뚝 TMS 프로젝트 비용 경고"; fi

  log "  Secrets Manager (복구 대기 30일 없이 바로 삭제. 값은 출력하지 않음)"
  local sec
  for sec in $(aws secretsmanager list-secrets --include-planned-deletion --query "SecretList[?starts_with(Name,'tms/') || starts_with(Name,'rds!')].Name" --output text); do
    run aws secretsmanager delete-secret --secret-id "$sec" --force-delete-without-recovery --query Name --output text
  done

  log "── RDS 수동 스냅샷"
  local snap
  for snap in $(aws rds describe-db-snapshots --snapshot-type manual --query 'DBSnapshots[].DBSnapshotIdentifier' --output text); do
    if [[ "$DELETE_RDS_SNAPSHOTS" == "1" ]]; then
      run aws rds delete-db-snapshot --db-snapshot-identifier "$snap" --query DBSnapshot.Status --output text
    else
      log "  $snap: 남김 (DELETE_RDS_SNAPSHOTS=0)"
    fi
  done

  if [[ "$INCLUDE_TEAM" != "1" ]]; then
    log "── 팀원 콘솔 자원: 건너뜀 (INCLUDE_TEAM=0)"
  else
    console_team
  fi

  log "── 사람이 콘솔에서 할 일 (스크립트가 하지 않음)"
  cat <<'EOF'
  - Quick: 계정 설정 → 구독 해지 (현황판 캡처 뒤. 해지하면 Quick 안의 모든 것이 사라짐)
  - IAM 사용자 de-ai-*·tms_mentor, 그룹 tms-admin·tms-member·tms-mentor: 계정 주인 확인 뒤 (지금 쓰는 사용자 권한도 여기서 옴)
  - AWS 밖: 도메인 자동 갱신, Google OAuth 클라이언트, GitHub Actions 배포 설정, 로컬 ~/smoke-live-keys/
EOF
  log "console 끝"
}

console_team() {
  log "── 팀원 콘솔 자원 (INCLUDE_TEAM=1)"
  local domain="d-be9gv1fpnid4" up
  log "  SageMaker 노트북·도메인"
  if aws sagemaker describe-notebook-instance --notebook-instance-name get-test-ktms-synth >/dev/null 2>&1; then run aws sagemaker delete-notebook-instance --notebook-instance-name get-test-ktms-synth; fi
  if aws sagemaker describe-domain --domain-id "$domain" >/dev/null 2>&1; then
    for up in $(aws sagemaker list-user-profiles --domain-id-equals "$domain" --query 'UserProfiles[].UserProfileName' --output text); do
      run aws sagemaker delete-user-profile --domain-id "$domain" --user-profile-name "$up"
    done
    if [[ "$APPLY" == "1" ]]; then
      log "  사용자 프로필이 지워지길 기다림(최대 10분)"
      for _ in $(seq 1 20); do
        [[ "$(aws sagemaker list-user-profiles --domain-id-equals "$domain" --query 'length(UserProfiles)' --output text)" == "0" ]] && break
        sleep 30
      done
    fi
    run aws sagemaker delete-domain --domain-id "$domain" --retention-policy HomeEfsFileSystem=Delete
  fi

  log "  Terraform 밖 S3 버킷"
  local b
  for b in smokestack-cems-local-eda-${ACCOUNT_ID} smokestack-vision-sagemaker-${ACCOUNT_ID} athena-results-cems cems-eda \
           sagemaker-${REGION}-${ACCOUNT_ID} aws-glue-assets-${ACCOUNT_ID}-${REGION}; do
    delete_bucket "$b"
  done

  log "  역할 (Glue·SageMaker 콘솔 설정이 만든 것)"
  local r
  for r in $(aws iam list-roles --query 'Roles[].RoleName' --output text | tr '\t' '\n' |
             grep -E '^(AWSGlueServiceRole-(cems|tw-cems)-eda|AmazonSageMaker-ExecutionRole-|AmazonSageMakerCanvasEMRSExecutionAccess-|AmazonSageMakerServiceCatalogProducts)'); do
    delete_role "$r"
  done

  log "  고객 관리형 정책 (팀원 사용자에 붙은 것 포함)"
  local p
  for p in tms-sagemaker-athena-ktms-read tms-sagemaker-user-de-ai-11 SageMakerInstanceGuardrail tms_bedrock \
           AmazonSageMaker-ExecutionPolicy-20261104T140492 AmazonSageMaker-ExecutionPolicy-20261105T165799 \
           AmazonSageMakerServiceCatalogProductsUseRole-20261104T140452 AWSGlueServiceRole-tw-cems-eda-EZCRC-s3Policy; do
    delete_policy "$p"
  done
  log "  (tms-common·tms_guardrail·tms-mento-data는 그룹 tms-member·tms-mentor에 붙어 있어 그룹과 함께 사람이 정리)"

  log "  SageMaker 도메인 보안그룹 (도메인이 지워진 뒤에만 지워짐. 실패하면 나중에 다시 실행)"
  local sg
  local sgs perm
  sgs=$(aws ec2 describe-security-groups --filters 'Name=group-name,Values=security-group-for-*-nfs-d-*' --query 'SecurityGroups[].GroupId' --output text)
  # inbound·outbound 그룹이 서로를 규칙에서 참조해 그대로는 안 지워진다. 규칙을 먼저 비운다
  for sg in $sgs; do
    perm=$(aws ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].IpPermissions' --output json)
    if [[ "$perm" != "[]" ]]; then run aws ec2 revoke-security-group-ingress --group-id "$sg" --ip-permissions "$perm" --query Return --output text; fi
    perm=$(aws ec2 describe-security-groups --group-ids "$sg" --query 'SecurityGroups[0].IpPermissionsEgress' --output json)
    if [[ "$perm" != "[]" ]]; then run aws ec2 revoke-security-group-egress --group-id "$sg" --ip-permissions "$perm" --query Return --output text; fi
  done
  for sg in $sgs; do
    run aws ec2 delete-security-group --group-id "$sg" || warn "$sg 아직 사용 중 (몇 분 뒤 console --apply 다시 실행)"
  done
}

cmd_status() {
  log "── 비용이 나가는 자원"
  printf '  RDS 인스턴스: %s\n' "$(aws rds describe-db-instances --query 'DBInstances[].DBInstanceIdentifier' --output text)"
  printf '  RDS 수동 스냅샷: %s\n' "$(aws rds describe-db-snapshots --snapshot-type manual --query 'DBSnapshots[].DBSnapshotIdentifier' --output text)"
  printf '  OpenSearch: %s\n' "$(aws opensearch list-domain-names --query 'DomainNames[].DomainName' --output text)"
  printf '  NAT 게이트웨이: %s\n' "$(aws ec2 describe-nat-gateways --filter Name=state,Values=available,pending --query 'NatGateways[].NatGatewayId' --output text)"
  printf '  탄력적 IP: %s\n' "$(aws ec2 describe-addresses --query 'Addresses[].PublicIp' --output text)"
  printf '  ALB: %s\n' "$(aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName' --output text)"
  printf '  SageMaker 엔드포인트: %s\n' "$(aws sagemaker list-endpoints --query 'Endpoints[].EndpointName' --output text)"
  printf '  SageMaker 노트북: %s\n' "$(aws sagemaker list-notebook-instances --query 'NotebookInstances[].[NotebookInstanceName,NotebookInstanceStatus]' --output text | tr '\t\n' ': ')"
  printf '  SageMaker 도메인: %s\n' "$(aws sagemaker list-domains --query 'Domains[].DomainName' --output text)"
  printf '  IVS 채널: %s\n' "$(aws ivs list-channels --query 'length(channels)' --output text 2>/dev/null)"
  printf '  CloudFront: %s\n' "$(aws cloudfront list-distributions --query 'DistributionList.Items[].Id' --output text)"
  printf '  Route 53 영역: %s\n' "$(aws route53 list-hosted-zones --query 'HostedZones[].Name' --output text)"
  printf '  Lambda: %s개\n' "$(aws lambda list-functions --query 'length(Functions)' --output text)"
  printf '  ECR 저장소: %s\n' "$(aws ecr describe-repositories --query 'repositories[].repositoryName' --output text)"
  printf '  Secrets Manager: %s\n' "$(aws secretsmanager list-secrets --include-planned-deletion --query 'SecretList[].Name' --output text)"
  printf '  SSM 파라미터: %s개\n' "$(aws ssm describe-parameters --query 'length(Parameters)' --output text | awk '{ s += $1 } END { print s }')"
  printf '  CloudWatch 로그 그룹: %s개, 알람: %s개\n' "$(aws logs describe-log-groups --query 'length(logGroups)' --output text)" "$(aws cloudwatch describe-alarms --query 'length(MetricAlarms)' --output text)"
  printf '  SNS 토픽: %s개, SQS 큐: %s개\n' "$(aws sns list-topics --query 'length(Topics)' --output text)" "$(aws sqs list-queues --query 'length(QueueUrls || `[]`)' --output text)"
  printf '  예산: %s\n' "$(aws budgets describe-budgets --account-id "$ACCOUNT_ID" --query 'Budgets[].BudgetName' --output text 2>/dev/null)"
  printf '  Quick 구독: %s\n' "$(aws quicksight describe-account-subscription --aws-account-id "$ACCOUNT_ID" --query 'AccountInfo.AccountSubscriptionStatus' --output text 2>/dev/null || echo 없음)"

  log "── 모든 리전의 실행 중인 EC2"
  local r n
  for r in $(aws ec2 describe-regions --query 'Regions[].RegionName' --output text); do
    n=$(aws ec2 describe-instances --region "$r" --filters Name=instance-state-name,Values=pending,running,stopping,stopped --query 'length(Reservations[].Instances[])' --output text 2>/dev/null || echo "?")
    [[ "$n" == "0" ]] || printf '  %s: %s대\n' "$r" "$n"
  done

  log "── S3 버킷"
  local b
  for b in $(aws s3api list-buckets --query 'Buckets[].Name' --output text); do bucket_summary "$b"; done
  log "status 끝"
}

# 맨 마지막 단계. 지금 이 스크립트를 실행하는 사용자(권한의 출처)와 그 사용자가 속한 그룹만 남기고 모두 지운다.
# 남은 둘은 루트로 콘솔에서 지운다(자기 권한을 스스로 지우면 중간에 권한이 끊긴다).
# 서비스 연결 역할(/aws-service-role/)은 AWS가 관리하고 요금이 없어 두고 간다.
cmd_iam() {
  local me my_groups x
  me=$(aws sts get-caller-identity --query Arn --output text)
  [[ "$me" == *":user/"* ]] || die "IAM 사용자로 실행해야 한다(지금: ${me##*:}). 루트 키로는 실행하지 않는다"
  me="${me##*/}"
  my_groups=" $(aws iam list-groups-for-user --user-name "$me" --query 'Groups[].GroupName' --output text | tr '\t' ' ') "
  log "── IAM 정리 (남기는 것: 사용자 $me, 그룹${my_groups% })"

  log "  사용자"
  for x in $(aws iam list-users --query 'Users[].UserName' --output text); do
    [[ "$x" == "$me" ]] && continue
    delete_user "$x"
  done

  log "  그룹"
  for x in $(aws iam list-groups --query 'Groups[].GroupName' --output text); do
    [[ "$my_groups" == *" $x "* ]] && continue
    delete_group "$x"
  done

  log "  고객 관리형 정책"
  for x in $(aws iam list-policies --scope Local --query 'Policies[].PolicyName' --output text); do
    delete_policy "$x"
  done

  log "  역할 (서비스 연결 역할 제외)"
  for x in $(aws iam list-roles --query 'Roles[?!starts_with(Path, `/aws-service-role/`)].RoleName' --output text); do
    delete_role "$x"
  done

  log "  인스턴스 프로필"
  for x in $(aws iam list-instance-profiles --query 'InstanceProfiles[].InstanceProfileName' --output text); do
    run aws iam delete-instance-profile --instance-profile-name "$x"
  done

  log "── 루트로 콘솔에서 할 일"
  printf '  - IAM → 사용자 %s 삭제 (콘솔이 키·MFA·그룹 소속을 함께 정리)\n' "$me"
  printf '  - IAM → 그룹%s 삭제\n' "${my_groups% }"
  printf '  - 이 PC의 ~/.aws/credentials 에서 %s 키 지우기\n' "$me"
  log "iam 끝"
}

usage() { sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

case "$CMD" in
  status)  preflight; cmd_status ;;
  backup)  preflight; cmd_backup ;;
  stacks)  preflight; cmd_stacks ;;
  console) preflight; cmd_console ;;
  iam)     preflight; cmd_iam ;;
  all)
    preflight
    if [[ -f "$BACKUP_DIR/.backup-done" ]]; then log "백업 표시가 있어 backup은 건너뜀 ($(cat "$BACKUP_DIR/.backup-done"))"; else cmd_backup; fi
    cmd_stacks; cmd_console; cmd_status ;;
  *)       usage; exit 1 ;;
esac
