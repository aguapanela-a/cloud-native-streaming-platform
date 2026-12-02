#!/usr/bin/env bash
# Deploy StreamFlix prototype to AWS (or Floci/LocalStack via AWS_ENDPOINT_URL).
set -euo pipefail

STACK_NAME="streamflix-proto"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Wrapper: appends --endpoint-url when AWS_ENDPOINT_URL is set.
aws_cmd() {
  if [[ -n "${AWS_ENDPOINT_URL:-}" ]]; then
    aws "$@" --endpoint-url "$AWS_ENDPOINT_URL"
  else
    aws "$@"
  fi
}

ACCOUNT_ID=$(aws_cmd sts get-caller-identity --query Account --output text)
ARTIFACTS_BUCKET="streamflix-artifacts-${ACCOUNT_ID}"

cd "$SCRIPT_DIR"
mkdir -p .build

# ── 1. Artifacts bucket ───────────────────────────────────────────────────────
echo "==> Ensuring artifacts bucket: ${ARTIFACTS_BUCKET}"
if ! aws_cmd s3api head-bucket --bucket "$ARTIFACTS_BUCKET" 2>/dev/null; then
  if [[ "$REGION" == "us-east-1" ]]; then
    aws_cmd s3api create-bucket --bucket "$ARTIFACTS_BUCKET" --region "$REGION"
  else
    aws_cmd s3api create-bucket --bucket "$ARTIFACTS_BUCKET" --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION"
  fi
fi

# ── 2. Package ────────────────────────────────────────────────────────────────
echo "==> Packaging template..."
aws_cmd cloudformation package \
  --template-file infrastructure/template.yaml \
  --s3-bucket "$ARTIFACTS_BUCKET" \
  --output-template-file .build/packaged.yaml

# ── 3. Deploy ────────────────────────────────────────────────────────────────
echo "==> Deploying stack: ${STACK_NAME}"
aws_cmd cloudformation deploy \
  --template-file .build/packaged.yaml \
  --stack-name "$STACK_NAME" \
  --capabilities CAPABILITY_IAM \
  --no-fail-on-empty-changeset \
  --region "$REGION"

# ── 4. Read outputs ───────────────────────────────────────────────────────────
echo "==> Reading stack outputs..."
OUTPUTS=$(aws_cmd cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs" \
  --region "$REGION")

get_output() {
  echo "$OUTPUTS" | python3 -c \
    "import sys,json; o={x['OutputKey']:x['OutputValue'] for x in json.load(sys.stdin)}; print(o['$1'])"
}

BUCKET_NAME=$(get_output BucketName)
CDN_DOMAIN=$(get_output CloudFrontDomain)
API_URL=$(get_output ApiUrl)
if [[ -n "${AWS_ENDPOINT_URL:-}" ]]; then
  API_ID=$(echo "$API_URL" | sed -E 's#https?://([^.]+)\..*#\1#')
  API_URL="http://${API_ID}.execute-api.localhost.floci.io:4566"
fi
MEMBERSHIPS_TABLE=$(get_output MembershipsTableName)

# ── 5. Generate config.js ─────────────────────────────────────────────────────
echo "==> Generating client/web/config.js..."
cat > client/web/config.js <<EOF
window.APP_CONFIG = {
  apiUrl: "${API_URL}"
};
EOF

# ── 6. Upload web client ──────────────────────────────────────────────────────
echo "==> Uploading web client..."
for f in index.html styles.css app.js catalog.json config.js; do
  case "$f" in
    *.html) ct="text/html"            ;;
    *.css)  ct="text/css"             ;;
    *.js)   ct="application/javascript" ;;
    *.json) ct="application/json"     ;;
  esac
  aws_cmd s3 cp "client/web/${f}" "s3://${BUCKET_NAME}/${f}" \
    --content-type "$ct"
done

# ── 7. Upload thumbnails ──────────────────────────────────────────────────────
if ls media/thumbnails/*.jpg 2>/dev/null | grep -q .; then
  echo "==> Uploading thumbnails..."
  aws_cmd s3 sync media/thumbnails/ "s3://${BUCKET_NAME}/thumbnails/" \
    --exclude "*" --include "*.jpg" \
    --content-type "image/jpeg"
fi

# ── 8. Upload HLS media ───────────────────────────────────────────────────────
if [[ -d media/hls ]] && ls media/hls/ 2>/dev/null | grep -q .; then
  echo "==> Uploading HLS playlists (.m3u8)..."
  aws_cmd s3 sync media/hls/ "s3://${BUCKET_NAME}/videos/" \
    --exclude "*" --include "*.m3u8" \
    --content-type "application/vnd.apple.mpegurl"

  echo "==> Uploading HLS segments (.ts)..."
  aws_cmd s3 sync media/hls/ "s3://${BUCKET_NAME}/videos/" \
    --exclude "*" --include "*.ts" \
    --content-type "video/mp2t"
fi

# ── 9. Seed memberships ───────────────────────────────────────────────────────
echo "==> Seeding memberships table: ${MEMBERSHIPS_TABLE}"
SEED_ITEMS=$(cat seed/memberships.json)
aws_cmd dynamodb batch-write-item \
  --request-items "{\"${MEMBERSHIPS_TABLE}\": ${SEED_ITEMS}}" \
  --region "$REGION"

# ── Done ─────────────────────────────────────────────────────────────────────
echo ""
echo "=========================================="
echo "  StreamFlix deployed!"
echo "  Web UI : https://${CDN_DOMAIN}"
echo "  API    : ${API_URL}"
echo "=========================================="
