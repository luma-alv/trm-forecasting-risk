#!/usr/bin/env bash
# Deploy Pulso TRM to AWS, one stage at a time, from the repo root:
#
#   05-deployment/scripts/deploy.sh <stage> [environment]
#
# Stages, in first-deploy order:
#   foundation  S3 lake, artifacts, logs, ECR, alerts topic, Glue/Athena (00-foundation.yaml)
#   network     VPC for the Fargate tasks (10-network.yaml)
#   init        SSM champion pointer if missing (the FRED key is set by a person, see README)
#   images      build and push the pipeline and API images tagged with the git SHA
#   pipelines   ECS, Step Functions and schedules (20-pipelines.yaml)
#   serving     Lambda API, HTTP API and CloudFront (30-serving.yaml)
#   web         build the Vue app, upload it and invalidate CloudFront
#   monitoring  alarms and dashboard (40-monitoring.yaml)
#   cicd        GitHub OIDC role and CloudFormation deploy role (50-cicd.yaml)
#   run         start the daily pipeline once (smoke test)
#
# Environment variables: PROJECT (default trm), IMAGE_TAG (default: current git SHA),
# ALERT_EMAIL (foundation only). The AWS Region is the CLI's configured Region.
set -euo pipefail

STAGE="${1:?usage: deploy.sh <stage> [environment]}"
ENVIRONMENT="${2:-dev}"
PROJECT="${PROJECT:-trm}"
ROOT="$(git rev-parse --show-toplevel)"
TEMPLATES="$ROOT/05-deployment/cloudformation"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "$ROOT" rev-parse --short=12 HEAD)}"
# the project Region: AWS_REGION, or the region of the active profile (AWS_PROFILE)
REGION="${AWS_REGION:-$(aws configure get region)}"

stack_name() { echo "$PROJECT-$ENVIRONMENT-$1"; }

# value of an output of one of this project's stacks
output() {
  aws cloudformation describe-stacks --stack-name "$(stack_name "$1")" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

# deploy a template; templates above the inline limit go through the artifacts bucket
deploy() {
  local name="$1" file="$2"
  shift 2
  local upload=()
  if [[ "$name" != "foundation" ]]; then
    upload=(--s3-bucket "$(output foundation ArtifactsBucketName)" --s3-prefix cfn)
  fi
  aws cloudformation deploy \
    --stack-name "$(stack_name "$name")" \
    --template-file "$TEMPLATES/$file" \
    "${upload[@]}" \
    --capabilities CAPABILITY_IAM \
    --no-fail-on-empty-changeset \
    --tags Project="$PROJECT" Environment="$ENVIRONMENT" \
    --parameter-overrides Project="$PROJECT" Environment="$ENVIRONMENT" "$@"
}

push_image() {
  local repository="$1" dockerfile="$2"
  local registry="${repository%%/*}"
  aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$registry"
  # a single-platform manifest without attestations: Lambda rejects the OCI index that
  # buildx pushes by default (provenance and SBOM attestations)
  docker build --platform linux/amd64 --provenance=false --sbom=false \
    -f "$ROOT/$dockerfile" -t "$repository:$IMAGE_TAG" "$ROOT"
  docker push "$repository:$IMAGE_TAG"
}

case "$STAGE" in
  foundation)
    deploy foundation 00-foundation.yaml AlertEmail="${ALERT_EMAIL:-}"
    ;;
  network)
    deploy network 10-network.yaml
    ;;
  init)
    champion="/$PROJECT/$ENVIRONMENT/model/champion"
    if ! aws ssm get-parameter --name "$champion" >/dev/null 2>&1; then
      # the model in production today: EWMA filtered historical simulation (notebooks 1_3, 1_5)
      aws ssm put-parameter --name "$champion" --type String --value "paths_ewma/v1"
    fi
    echo "Set the FRED key yourself (it is never passed through this script):"
    echo "  aws ssm put-parameter --name /$PROJECT/$ENVIRONMENT/secrets/fred-api-key --type SecureString --value <key>"
    ;;
  images)
    push_image "$(output foundation PipelineRepositoryUri)" 02-industrialization/Dockerfile
    push_image "$(output foundation ApiRepositoryUri)" 03-serving/Dockerfile
    echo "Pushed tag $IMAGE_TAG"
    ;;
  pipelines)
    deploy pipelines 20-pipelines.yaml ImageTag="$IMAGE_TAG"
    ;;
  serving)
    deploy serving 30-serving.yaml ApiImageTag="$IMAGE_TAG"
    echo "App: $(output serving AppUrl)"
    ;;
  web)
    bucket="$(output serving WebBucketName)"
    (cd "$ROOT/04-application" && npm ci && VITE_API_URL=/api/ npm run build-only)
    # hashed assets can be cached for a year; index.html must always be revalidated
    aws s3 sync "$ROOT/04-application/dist" "s3://$bucket" --delete \
      --exclude index.html --cache-control "public,max-age=31536000,immutable"
    aws s3 cp "$ROOT/04-application/dist/index.html" "s3://$bucket/index.html" \
      --cache-control "no-cache"
    aws cloudfront create-invalidation --distribution-id "$(output serving DistributionId)" \
      --paths "/index.html" >/dev/null
    echo "App: $(output serving AppUrl)"
    ;;
  monitoring)
    deploy monitoring 40-monitoring.yaml
    ;;
  cicd)
    deploy cicd 50-cicd.yaml
    ;;
  run)
    arn="$(output pipelines DailyPipelineArn)"
    aws stepfunctions start-execution --state-machine-arn "$arn" \
      --name "manual-$(date -u +%Y%m%dT%H%M%S)" --input '{"trigger": "manual"}'
    ;;
  *)
    echo "unknown stage: $STAGE" >&2
    exit 1
    ;;
esac
