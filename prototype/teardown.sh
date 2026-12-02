#!/usr/bin/env bash
# Remove all StreamFlix prototype resources from AWS (or Floci).
set -euo pipefail

STACK_NAME="streamflix-proto"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"

aws_cmd() {
  if [[ -n "${AWS_ENDPOINT_URL:-}" ]]; then
    aws "$@" --endpoint-url "$AWS_ENDPOINT_URL"
  else
    aws "$@"
  fi
}

ACCOUNT_ID=$(aws_cmd sts get-caller-identity --query Account --output text)
ARTIFACTS_BUCKET="streamflix-artifacts-${ACCOUNT_ID}"

# Empty media bucket
BUCKET_NAME=$(aws_cmd cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[?OutputKey=='BucketName'].OutputValue" \
  --output text --region "$REGION" 2>/dev/null || echo "")

if [[ -n "$BUCKET_NAME" ]]; then
  echo "==> Emptying media bucket: ${BUCKET_NAME}"
  aws_cmd s3 rm "s3://${BUCKET_NAME}" --recursive || true
fi

# Empty artifacts bucket
echo "==> Emptying artifacts bucket: ${ARTIFACTS_BUCKET}"
aws_cmd s3 rm "s3://${ARTIFACTS_BUCKET}" --recursive || true

# Delete stack
echo "==> Deleting stack: ${STACK_NAME}"
aws_cmd cloudformation delete-stack --stack-name "$STACK_NAME" --region "$REGION"

echo "==> Waiting for deletion to complete..."
aws_cmd cloudformation wait stack-delete-complete \
  --stack-name "$STACK_NAME" --region "$REGION"

echo "Done. Stack ${STACK_NAME} deleted."
