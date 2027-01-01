# 화면을 기록 재생 모드로 빌드해 기록 JSON과 함께 S3에 올린다. terraform apply가 끝난 뒤 실행한다.
# 사용법: .\deploy.ps1 -Web <smokestack-guard-web-v3 폴더> [-Data .build\data\web]
param([Parameter(Mandatory)][string]$Web, [string]$Data = "$PSScriptRoot/.build/data/web")
$ErrorActionPreference = "Stop"
function Run { & $args[0] $args[1..($args.Count - 1)]; if ($LASTEXITCODE) { throw "실패: $args" } }

$bucket = Run terraform "-chdir=$PSScriptRoot/infra" output -raw site_bucket
$dist = Run terraform "-chdir=$PSScriptRoot/infra" output -raw distribution_id

Push-Location $Web
$env:VITE_REPLAY = "1"
try { Run npm.cmd install --no-package-lock; Run npm.cmd run build } finally { Remove-Item Env:VITE_REPLAY; Pop-Location }

# 파일 이름에 해시가 붙는 assets는 오래, 나머지는 짧게 캐시한다
Run aws s3 sync "$Web/dist/assets" "s3://$bucket/assets" --cache-control "public,max-age=31536000,immutable"
Run aws s3 sync $Data "s3://$bucket/replay-data" --cache-control "public,max-age=86400" --only-show-errors
Run aws s3 sync "$Web/dist" "s3://$bucket" --exclude "assets/*" --cache-control "public,max-age=300"
Run aws cloudfront create-invalidation --distribution-id $dist --paths "/*"
