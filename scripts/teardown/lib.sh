# teardown.sh가 불러 쓰는 함수 모음. 혼자 실행하지 않는다.
# 모든 "지우는" 함수는 APPLY=1일 때만 실제로 지우고, 아니면 무엇을 지울지만 출력한다.

ACCOUNT_ID="952900391026"
REGION="ap-northeast-2"
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
warn() { printf '[%s] 주의: %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
die()  { printf '[%s] 멈춤: %s\n' "$(date +%H:%M:%S)" "$*" >&2; exit 1; }

# 실제로 지울 때만 실행한다. dry-run이면 명령을 출력만 한다.
run() {
  if [[ "${APPLY:-0}" == "1" ]]; then
    "$@"
  else
    printf '  (dry-run) %s\n' "$*"
  fi
}

# 사람에게 한 번 더 묻는다. AUTO_YES=1이면 묻지 않는다. dry-run이면 묻지 않는다.
confirm() {
  [[ "${APPLY:-0}" == "1" ]] || return 0
  [[ "${AUTO_YES:-0}" == "1" ]] && return 0
  local answer
  read -r -p "  >> $1 계속할까요? [yes/아니면 멈춤] " answer
  [[ "$answer" == "yes" ]] || die "사람이 멈춤: $1"
}

# ---------- S3 ----------

bucket_exists() { aws s3api head-bucket --bucket "$1" >/dev/null 2>&1; }

# 버킷 안 객체(지난 버전·삭제 표식 포함) 수와 크기를 보여 준다. text 출력은 페이지마다 한 줄이라 awk로 더한다.
bucket_summary() {
  local b="$1"
  bucket_exists "$b" || { log "  $b: 없음(이미 지워짐)"; return 0; }
  aws s3api list-object-versions --bucket "$b" \
    --query '[length(Versions || `[]`), sum(Versions[].Size || `[0]`), length(DeleteMarkers || `[]`)]' \
    --output text 2>/dev/null |
    awk -v b="$b" '{ v += $1; s += $2; d += $3 } END { printf "  %s: 객체 버전 %d개, %.2f GB, 삭제 표식 %d개\n", b, v, s/1024/1024/1024, d }'
}

# 버킷을 비운다(지난 버전·삭제 표식까지). 버킷 자체는 지우지 않는다(Terraform이 지움).
empty_bucket() {
  local b="$1" batch n
  bucket_exists "$b" || { log "  $b: 없음, 건너뜀"; return 0; }
  bucket_summary "$b"
  if [[ "${APPLY:-0}" != "1" ]]; then
    printf '  (dry-run) %s 비우기 (지난 버전·삭제 표식 포함)\n' "$b"
    return 0
  fi
  log "  $b 비우는 중…"
  # 1000개 목록은 명령줄 인자 한도를 넘으므로 임시 파일로 넘긴다
  batch=$(mktemp)
  for kind in Versions DeleteMarkers; do
    while :; do
      aws s3api list-object-versions --bucket "$b" --max-items 1000 \
        --query "{Objects: ${kind}[:1000].{Key:Key,VersionId:VersionId}, Quiet: \`true\`}" --output json >"$batch"
      n=$(grep -c '"Key"' "$batch" || true)
      [[ "$n" -gt 0 ]] || break
      aws s3api delete-objects --bucket "$b" --delete "file://$batch" >/dev/null
      printf '    %s %s개 지움\n' "$kind" "$n"
    done
  done
  rm -f "$batch"
  log "  $b 비움"
}

# 비우고 버킷까지 지운다(Terraform 밖 버킷용).
delete_bucket() {
  local b="$1"
  bucket_exists "$b" || { log "  $b: 없음, 건너뜀"; return 0; }
  empty_bucket "$b"
  run aws s3api delete-bucket --bucket "$b"
}

# ---------- ECR ----------

empty_ecr() {
  local repo="$1" ids count
  aws ecr describe-repositories --repository-names "$repo" >/dev/null 2>&1 || { log "  ECR $repo: 없음, 건너뜀"; return 0; }
  count=$(aws ecr list-images --repository-name "$repo" --query 'length(imageIds)' --output text)
  log "  ECR $repo: 이미지 $count개"
  [[ "$count" -gt 0 ]] || return 0
  if [[ "${APPLY:-0}" != "1" ]]; then
    printf '  (dry-run) ECR %s 이미지 %s개 삭제\n' "$repo" "$count"
    return 0
  fi
  while :; do
    ids=$(aws ecr list-images --repository-name "$repo" --max-items 100 --query 'imageIds' --output json)
    [[ "$ids" != "[]" && -n "$ids" ]] || break
    aws ecr batch-delete-image --repository-name "$repo" --image-ids "$ids" >/dev/null
  done
  log "  ECR $repo 비움"
}

# ---------- Athena ----------

# 워크그룹을 안의 저장 쿼리·기록까지 지운다. Terraform(force_destroy=false)은 비어 있지 않으면 못 지운다.
# 먼저 지워 두면 destroy 때 "없음"으로 보고 상태에서 빼고 넘어간다.
delete_workgroup() {
  local wg="$1"
  aws athena get-work-group --work-group "$wg" >/dev/null 2>&1 || { log "  Athena 워크그룹 $wg: 없음, 건너뜀"; return 0; }
  log "  Athena 워크그룹 $wg 내용까지 삭제"
  run aws athena delete-work-group --work-group "$wg" --recursive-delete-option
}

# ---------- OpenSearch ----------

# 도메인을 직접 지우고 사라질 때까지 기다린다.
# Terraform은 nori 플러그인 연결을 먼저 끊으려는데, rag-docs 인덱스가 nori를 쓰고 있어 끊기지 않는다(DISSOCIATION_FAILED).
# 도메인을 지우면 인덱스·플러그인 연결이 함께 사라지고, destroy는 "없음"으로 보고 상태에서 뺀다.
delete_opensearch_domain() {
  local d="$1" i
  aws opensearch describe-domain --domain-name "$d" >/dev/null 2>&1 || { log "  OpenSearch $d: 없음, 건너뜀"; return 0; }
  log "  OpenSearch 도메인 $d 직접 삭제 (rag-docs 인덱스가 nori 플러그인을 써서 Terraform이 연결을 못 끊음)"
  if [[ "${APPLY:-0}" != "1" ]]; then
    printf '  (dry-run) aws opensearch delete-domain --domain-name %s\n' "$d"
    return 0
  fi
  aws opensearch delete-domain --domain-name "$d" --query DomainStatus.Deleted --output text >/dev/null 2>&1 || true
  log "  삭제 완료를 기다림 (보통 10~20분, 최대 40분)"
  for i in $(seq 1 80); do
    aws opensearch describe-domain --domain-name "$d" >/dev/null 2>&1 || { log "  OpenSearch $d 삭제됨"; return 0; }
    sleep 30
  done
  die "OpenSearch $d 가 40분 안에 지워지지 않음. 콘솔에서 확인 뒤 ./teardown.sh stacks --apply --from tms-log-search"
}

# ---------- IAM ----------

# 사용자의 액세스 키를 지운다. 키 ID는 출력하지 않는다.
delete_access_keys() {
  local user="$1" keys
  aws iam get-user --user-name "$user" >/dev/null 2>&1 || { log "  IAM 사용자 $user: 없음, 건너뜀"; return 0; }
  keys=$(aws iam list-access-keys --user-name "$user" --query 'AccessKeyMetadata[].AccessKeyId' --output text)
  log "  IAM 사용자 $user: 액세스 키 $(wc -w <<<"$keys")개"
  for k in $keys; do
    if [[ "${APPLY:-0}" == "1" ]]; then
      aws iam delete-access-key --user-name "$user" --access-key-id "$k"
      log "    액세스 키 1개 지움"
    else
      printf '  (dry-run) %s 액세스 키 1개 삭제\n' "$user"
    fi
  done
}

# IAM 사용자를 지운다: 콘솔 비밀번호·키·인증서·MFA·정책·그룹 소속을 모두 떼고 삭제.
delete_user() {
  local user="$1" x
  aws iam get-user --user-name "$user" >/dev/null 2>&1 || { log "  사용자 $user: 없음, 건너뜀"; return 0; }
  log "  사용자 $user"
  if aws iam get-login-profile --user-name "$user" >/dev/null 2>&1; then
    run aws iam delete-login-profile --user-name "$user"
  fi
  delete_access_keys "$user"
  for x in $(aws iam list-signing-certificates --user-name "$user" --query 'Certificates[].CertificateId' --output text); do
    run aws iam delete-signing-certificate --user-name "$user" --certificate-id "$x"
  done
  for x in $(aws iam list-ssh-public-keys --user-name "$user" --query 'SSHPublicKeys[].SSHPublicKeyId' --output text); do
    run aws iam delete-ssh-public-key --user-name "$user" --ssh-public-key-id "$x"
  done
  for x in $(aws iam list-service-specific-credentials --user-name "$user" --query 'ServiceSpecificCredentials[].ServiceSpecificCredentialId' --output text); do
    run aws iam delete-service-specific-credential --user-name "$user" --service-specific-credential-id "$x"
  done
  for x in $(aws iam list-mfa-devices --user-name "$user" --query 'MFADevices[].SerialNumber' --output text); do
    run aws iam deactivate-mfa-device --user-name "$user" --serial-number "$x"
    if [[ "$x" == arn:*:mfa/* ]]; then run aws iam delete-virtual-mfa-device --serial-number "$x"; fi
  done
  for x in $(aws iam list-attached-user-policies --user-name "$user" --query 'AttachedPolicies[].PolicyArn' --output text); do
    run aws iam detach-user-policy --user-name "$user" --policy-arn "$x"
  done
  for x in $(aws iam list-user-policies --user-name "$user" --query 'PolicyNames[]' --output text); do
    run aws iam delete-user-policy --user-name "$user" --policy-name "$x"
  done
  for x in $(aws iam list-groups-for-user --user-name "$user" --query 'Groups[].GroupName' --output text); do
    run aws iam remove-user-from-group --user-name "$user" --group-name "$x"
  done
  run aws iam delete-user --user-name "$user"
}

# IAM 그룹을 지운다: 사용자 빼기 → 관리형 정책 떼기 → 인라인 정책 삭제 → 삭제.
delete_group() {
  local group="$1" x
  aws iam get-group --group-name "$group" >/dev/null 2>&1 || { log "  그룹 $group: 없음, 건너뜀"; return 0; }
  log "  그룹 $group"
  for x in $(aws iam get-group --group-name "$group" --query 'Users[].UserName' --output text); do
    run aws iam remove-user-from-group --user-name "$x" --group-name "$group"
  done
  for x in $(aws iam list-attached-group-policies --group-name "$group" --query 'AttachedPolicies[].PolicyArn' --output text); do
    run aws iam detach-group-policy --group-name "$group" --policy-arn "$x"
  done
  for x in $(aws iam list-group-policies --group-name "$group" --query 'PolicyNames[]' --output text); do
    run aws iam delete-group-policy --group-name "$group" --policy-name "$x"
  done
  run aws iam delete-group --group-name "$group"
}

# 역할을 지운다: 관리형 정책 떼기 → 인라인 정책 삭제 → 인스턴스 프로필에서 빼기 → 삭제.
delete_role() {
  local role="$1" p
  aws iam get-role --role-name "$role" >/dev/null 2>&1 || { log "  역할 $role: 없음, 건너뜀"; return 0; }
  log "  역할 $role"
  for p in $(aws iam list-attached-role-policies --role-name "$role" --query 'AttachedPolicies[].PolicyArn' --output text); do
    run aws iam detach-role-policy --role-name "$role" --policy-arn "$p"
  done
  for p in $(aws iam list-role-policies --role-name "$role" --query 'PolicyNames[]' --output text); do
    run aws iam delete-role-policy --role-name "$role" --policy-name "$p"
  done
  for p in $(aws iam list-instance-profiles-for-role --role-name "$role" --query 'InstanceProfiles[].InstanceProfileName' --output text); do
    run aws iam remove-role-from-instance-profile --instance-profile-name "$p" --role-name "$role"
  done
  run aws iam delete-role --role-name "$role"
}

# 고객 관리형 정책을 지운다: 붙은 곳에서 떼기 → 기본 아닌 버전 삭제 → 삭제.
delete_policy() {
  local name="$1" arn x
  # 콘솔이 만든 정책은 경로(/service-role/)가 붙어 있어 이름으로 ARN을 찾는다
  arn=$(aws iam list-policies --scope Local --query "Policies[?PolicyName=='$name'].Arn | [0]" --output text)
  [[ "$arn" == arn:* ]] || { log "  정책 $name: 없음, 건너뜀"; return 0; }
  log "  정책 $name"
  for x in $(aws iam list-entities-for-policy --policy-arn "$arn" --query 'PolicyRoles[].RoleName' --output text); do
    run aws iam detach-role-policy --role-name "$x" --policy-arn "$arn"
  done
  for x in $(aws iam list-entities-for-policy --policy-arn "$arn" --query 'PolicyUsers[].UserName' --output text); do
    run aws iam detach-user-policy --user-name "$x" --policy-arn "$arn"
  done
  for x in $(aws iam list-entities-for-policy --policy-arn "$arn" --query 'PolicyGroups[].GroupName' --output text); do
    run aws iam detach-group-policy --group-name "$x" --policy-arn "$arn"
  done
  for x in $(aws iam list-policy-versions --policy-arn "$arn" --query 'Versions[?!IsDefaultVersion].VersionId' --output text); do
    run aws iam delete-policy-version --policy-arn "$arn" --version-id "$x"
  done
  run aws iam delete-policy --policy-arn "$arn"
}

# ---------- Terraform ----------

# 한 스택을 init → (dry-run: plan -destroy 요약 / apply: destroy)한다.
# tf_stack <폴더> <최대 시도> <다시 시도 전 대기 초> <다시 시도 전 실행할 함수(스택 이름을 받음)>
# 실패하면 기다린 뒤 그 함수(버킷 다시 비우기 등)를 실행하고 다시 destroy한다.
tf_stack() {
  local dir="$1" name tries=1 max_tries="${2:-1}" wait_s="${3:-30}" before_retry="${4:-}"
  name=$(basename "$dir")
  [[ -d "$dir" ]] || die "스택 폴더 없음: $dir"
  (
    cd "$dir" || exit 1
    "$TF" init -input=false -no-color >/dev/null || exit 1
    if [[ "${APPLY:-0}" != "1" ]]; then
      local out
      out=$("$TF" plan -destroy -input=false -no-color -lock=false 2>&1) || { printf '%s\n' "$out" | tail -20; exit 1; }
      printf '%s\n' "$out" | grep -E '^(Plan:|No changes)' | sed "s/^/  $name: /" || true
      exit 0
    fi
    while :; do
      if "$TF" destroy -input=false -no-color -auto-approve; then exit 0; fi
      (( tries >= max_tries )) && exit 1
      warn "$name destroy 실패($tries/$max_tries). ${wait_s}초 기다린 뒤 다시 시도"
      sleep "$wait_s"
      if [[ -n "$before_retry" ]]; then "$before_retry" "$name"; fi
      tries=$((tries + 1))
    done
  ) || die "$name: Terraform 실패. 위 오류를 보고 고친 뒤 이 스택부터 다시 실행: ./teardown.sh stacks$([[ ${APPLY:-0} == 1 ]] && echo " --apply") --from $name"
}

# ---------- 삭제 금지(prevent_destroy) 잠깐 풀기 ----------
# Terraform의 prevent_destroy는 변수로 끌 수 없어 파일을 고쳐야 한다.
# destroy 직전에 false로 바꾸고, 성공하든 실패하든 끝나면 true로 되돌린다(저장소에 변경이 남지 않게).
PREVENT_PATCHED=()

prevent_off() {
  local f="$1"
  grep -q 'prevent_destroy = true' "$f" || return 0
  if [[ "${APPLY:-0}" != "1" ]]; then
    printf '  (dry-run) %s 의 prevent_destroy를 잠깐 끔\n' "${f#"$REPO"/}"
    # dry-run도 plan -destroy가 같은 이유로 실패하므로 똑같이 끄고 되돌린다
  fi
  sed -i 's/prevent_destroy = true/prevent_destroy = false/' "$f"
  PREVENT_PATCHED+=("$f")
}

prevent_restore() {
  local f
  for f in "${PREVENT_PATCHED[@]}"; do
    sed -i 's/prevent_destroy = false/prevent_destroy = true/' "$f"
  done
  PREVENT_PATCHED=()
}

