#!/usr/bin/env bash
# Bring up the Project 04 cloud environment in dependency order: Lab 03 -> A4 -> identity -> B3.
# Idempotent: a stack that already exists is skipped. Wraps the course scripts; changes none of them.
#
#   CONFIRM_ACCOUNT_ID=<12 digits> bash ops/up.sh [lab03|a4|identity|b3]   (default: b3 = everything)
set -euo pipefail
cd "$(dirname "$0")/.."                      # module3/project04
P04=$PWD; M3=$(dirname "$P04")
: "${CONFIRM_ACCOUNT_ID:?set CONFIRM_ACCOUNT_ID to the target AWS account}"
export AWS_REGION=${AWS_REGION:-us-east-1} CONFIRM_ACCOUNT_ID
export BASE_STACK=seir-m3-lab03-gate02 A4_STACK=seir-m3-project04-a4 B3_STACK=seir-m3-project04-b3
IDENTITY_STACK=seir-m3-project04-identity
PROBE_STACK=seir-m3-project04-qa-b3-probe
C4_STACK=seir-m3-project04-c4
export B3_TLS_SECRET_NAME=seir/m3/project04/b3/classroom-tls
TARGET=${1:-b3}

[[ "$(aws sts get-caller-identity --query Account --output text)" == "$CONFIRM_ACCOUNT_ID" ]] \
  || { echo "AWS account mismatch" >&2; exit 2; }

step() { printf '\n== %s  [%s]\n' "$1" "$(date -u +%H:%M:%SZ)"; }
exists() { aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$1" >/dev/null 2>&1; }
output() { aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$1" \
  --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue|[0]" --output text; }

seed_transfers() {
  local ep; ep=$(output "$BASE_STACK" Endpoint)
  for t in "1001 1002 25.00" "1002 1001 10.50" "1001 1002 3.25"; do
    set -- $t
    curl -fsS -m 10 -X POST "$ep/v1/transfers" -H 'Content-Type: application/json' \
      -d "{\"transfer_id\":\"$(uuidgen | tr 'A-Z' 'a-z')\",\"from_account\":$1,\"to_account\":$2,\"amount\":\"$3\"}" >/dev/null
  done
  echo "balances: $(curl -fsS -m 10 "$ep/v1/accounts/1001") $(curl -fsS -m 10 "$ep/v1/accounts/1002")"
}

up_lab03() {
  if exists "$BASE_STACK"; then step "Lab 03: already up"; return; fi
  step "Lab 03 Gate 02: deploy (~15 min, mostly RDS)"
  local ip; ip=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
  (cd "$M3/seir_module3_lab03_gate02" && ACK_COSTS=yes GATE01_VALIDATED=yes ALLOWED_CIDR="$ip/32" bash scripts/deploy.sh)
  step "Lab 03: migrate schema"
  (cd "$M3/seir_module3_lab03_gate02" && ACK_MIGRATE=yes bash scripts/migrate.sh)
  step "Lab 03: seed synthetic transfers"
  seed_transfers
}

up_a4() {
  up_lab03
  if exists "$A4_STACK"; then step "A4: already up"; return; fi
  step "A4: deploy (~8 min)"
  (cd "$P04/project04_gate_a4" && ACK_A4_PRIVATE_ONLY=yes ACK_SYNTHETIC_ONLY=yes bash scripts/deploy.sh)
  step "A4: provision read-only role"
  (cd "$P04/project04_gate_a4" && ACK_PROVISION_READER=yes bash scripts/provision.sh)
  step "A4: verify"
  (cd "$P04/project04_gate_a4" && bash scripts/verify.sh)
}

up_identity() {
  if exists "$IDENTITY_STACK"; then step "Identity (Cognito): already up"; return; fi
  step "Identity (Cognito): deploy (~2 min)"
  aws cloudformation deploy --region "$AWS_REGION" --stack-name "$IDENTITY_STACK" \
    --template-file "$P04/identity/cognito.yaml" --capabilities CAPABILITY_IAM \
    --parameter-overrides "DomainPrefix=seir-p04-$(openssl rand -hex 3)"
}

up_b3() {
  up_a4
  up_identity
  if exists "$B3_STACK"; then step "B3: already up"; return; fi
  export MCP_ISSUER MCP_JWKS_URL MCP_AUDIENCE
  MCP_ISSUER=$(output "$IDENTITY_STACK" Issuer)
  MCP_JWKS_URL=$(output "$IDENTITY_STACK" JwksUrl)
  MCP_AUDIENCE=$(output "$IDENTITY_STACK" ObserverClientId)
  step "B3: 7-day classroom TLS secret"
  (cd "$P04/project04_gate_b3" && ACK_B3_EPHEMERAL_TLS=yes bash scripts/create_lab_tls_secret.sh)
  step "B3: deploy (~10 min)"
  (cd "$P04/project04_gate_b3" && ACK_B3_PRIVATE_ONLY=yes ACK_SYNTHETIC_ONLY=yes bash scripts/deploy.sh)
  step "B3: negative smoke (in VPC)"
  (cd "$P04/project04_gate_b3" && bash scripts/run_negative_smoke.sh)
  up_b3_probe
  echo "Next: positive tests (qa -m invpc), then scripts/retire_legacy_a4.sh and scripts/verify.sh"
}

up_b3_probe() {
  if exists "$PROBE_STACK"; then step "QA B3 probe: already up"; return; fi
  step "QA B3 probe task definition"
  local acct image
  acct=$(aws sts get-caller-identity --query Account --output text)
  image="$acct.dkr.ecr.$AWS_REGION.amazonaws.com/seir-m3-project04-b3-gateway@$(aws ecr describe-images --region "$AWS_REGION" \
    --repository-name seir-m3-project04-b3-gateway --image-ids imageTag=b3 --query 'imageDetails[0].imageDigest' --output text)"
  aws cloudformation deploy --region "$AWS_REGION" --stack-name "$PROBE_STACK" --template-file "$P04/qa/infra/b3_probe.yaml" \
    --capabilities CAPABILITY_IAM --parameter-overrides "ClientImage=$image" \
    "TlsSecretArn=$(aws secretsmanager describe-secret --region "$AWS_REGION" --secret-id "$B3_TLS_SECRET_NAME" --query ARN --output text)" \
    "ClientCredentialsSecretArn=$(output "$IDENTITY_STACK" ClientCredentialsSecretArn)"
}

up_c4() {
  # C4 needs only the Lab 03 VPC, private subnets and ECS cluster (not A4/B3).
  up_lab03
  local repo=seir-m3-project04-c4 acct image
  acct=$(aws sts get-caller-identity --query Account --output text)
  if ! aws ecr describe-images --region "$AWS_REGION" --repository-name "$repo" --image-ids imageTag=c4 >/dev/null 2>&1; then
    step "C4: build and push image"
    (cd "$P04/project04_gate_c4" && ACK_C4_IMAGE=yes bash scripts/build_push.sh)
  fi
  image="$acct.dkr.ecr.$AWS_REGION.amazonaws.com/$repo@$(aws ecr describe-images --region "$AWS_REGION" \
    --repository-name "$repo" --image-ids imageTag=c4 --query 'imageDetails[0].imageDigest' --output text)"
  export ECS_CLUSTER_ARN PRIVATE_SUBNET_A PRIVATE_SUBNET_B VPC_ID TASK_SG
  ECS_CLUSTER_ARN=$(output "$BASE_STACK" ClusterName)
  PRIVATE_SUBNET_A=$(output "$BASE_STACK" PrivateSubnetA)
  PRIVATE_SUBNET_B=$(output "$BASE_STACK" PrivateSubnetB)
  VPC_ID=$(aws cloudformation describe-stack-resource --region "$AWS_REGION" --stack-name "$BASE_STACK" \
    --logical-resource-id Vpc --query StackResourceDetail.PhysicalResourceId --output text)
  if exists "$C4_STACK"; then step "C4: already up"; return; fi
  step "C4: deploy workflow RDS + task definitions (~10 min)"
  (cd "$P04/project04_gate_c4" && IMAGE_URI="$image" ACK_C4_COSTS=yes bash scripts/deploy.sh)
  TASK_SG=$(output "$C4_STACK" TaskSecurityGroup)
  step "C4: provision workflow_app role"
  (cd "$P04/project04_gate_c4" && bash scripts/run_task.sh provision)
  step "C4: migrate checkpoint schema"
  (cd "$P04/project04_gate_c4" && bash scripts/run_task.sh migrate)
  echo "Next: run_task.sh start/inspect/resume (see project04_gate_c4/README.md)"
}

case "$TARGET" in
  lab03) up_lab03 ;; a4) up_a4 ;; identity) up_identity ;; b3) up_b3 ;; c4) up_c4 ;;
  *) echo "usage: up.sh [lab03|a4|identity|b3|c4]" >&2; exit 2 ;;
esac
step "done: $TARGET"
