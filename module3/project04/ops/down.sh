#!/usr/bin/env bash
# Tear down the Project 04 cloud environment in reverse order: B3 -> A4 -> Lab 03 (identity optional).
# Also removes what the course cleanup scripts deliberately keep (B3 ECR repos, B3 TLS secret),
# so that ops/up.sh can run again. Deletes the synthetic RDS ledger with Lab 03.
#
#   CONFIRM_ACCOUNT_ID=<12 digits> ACK_DOWN=yes bash ops/down.sh [b3|a4|all|identity]   (default: all)
#   all = B3 + A4 + Lab 03; the Cognito identity stack is kept (idle cost ~0) unless "identity".
set -euo pipefail
cd "$(dirname "$0")/.."
P04=$PWD; M3=$(dirname "$P04")
: "${CONFIRM_ACCOUNT_ID:?set CONFIRM_ACCOUNT_ID to the target AWS account}"
[[ "${ACK_DOWN:-}" == yes ]] || { echo "ACK_DOWN=yes required (deletes stacks and the synthetic ledger)" >&2; exit 2; }
export AWS_REGION=${AWS_REGION:-us-east-1} CONFIRM_ACCOUNT_ID
export BASE_STACK=seir-m3-lab03-gate02 A4_STACK=seir-m3-project04-a4 B3_STACK=seir-m3-project04-b3
IDENTITY_STACK=seir-m3-project04-identity
B3_TLS_SECRET_NAME=seir/m3/project04/b3/classroom-tls
TARGET=${1:-all}

[[ "$(aws sts get-caller-identity --query Account --output text)" == "$CONFIRM_ACCOUNT_ID" ]] \
  || { echo "AWS account mismatch" >&2; exit 2; }

step() { printf '\n== %s  [%s]\n' "$1" "$(date -u +%H:%M:%SZ)"; }
exists() { aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$1" >/dev/null 2>&1; }
delete_repo() {
  if aws ecr describe-repositories --region "$AWS_REGION" --repository-names "$1" >/dev/null 2>&1; then
    aws ecr delete-repository --region "$AWS_REGION" --repository-name "$1" --force >/dev/null && echo "deleted ECR repo $1"
  fi
}

down_b3() {
  if exists seir-m3-project04-qa-b3-probe; then
    step "QA B3 probe: delete stack"
    aws cloudformation delete-stack --region "$AWS_REGION" --stack-name seir-m3-project04-qa-b3-probe
    aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name seir-m3-project04-qa-b3-probe
  fi
  if exists "$B3_STACK"; then
    step "B3: delete stack"
    (cd "$P04/project04_gate_b3" && ACK_B3_DELETE=yes bash scripts/cleanup.sh)
  else step "B3: no stack"; fi
  for c in gateway bank opa; do delete_repo "seir-m3-project04-b3-$c"; done
  if aws secretsmanager describe-secret --region "$AWS_REGION" --secret-id "$B3_TLS_SECRET_NAME" >/dev/null 2>&1; then
    # Immediate deletion so the name can be reused by the next up.sh (it holds a 7-day lab CA only).
    aws secretsmanager delete-secret --region "$AWS_REGION" --secret-id "$B3_TLS_SECRET_NAME" \
      --force-delete-without-recovery >/dev/null && echo "deleted TLS secret $B3_TLS_SECRET_NAME"
  fi
}

down_a4() {
  down_b3
  if exists "$A4_STACK"; then
    step "A4: delete stack and ECR repos"
    (cd "$P04/project04_gate_a4" && ACK_DELETE_A4=yes ACK_READER_ROLE_PERSISTS=yes bash scripts/cleanup.sh)
  else step "A4: no stack"; fi
}

down_c4() {
  # C4's RDS and security groups live in the Lab 03 VPC: remove C4 before Lab 03.
  if exists seir-m3-project04-c4; then
    step "C4: delete stack (DeletionPolicy creates a final RDS snapshot)"
    aws cloudformation delete-stack --region "$AWS_REGION" --stack-name seir-m3-project04-c4
    aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name seir-m3-project04-c4
  else step "C4: no stack"; fi
  # The retained snapshot bills for storage; it holds only synthetic checkpoints.
  for snap in $(aws rds describe-db-snapshots --region "$AWS_REGION" --snapshot-type manual \
      --query "DBSnapshots[?starts_with(DBSnapshotIdentifier, 'seir-m3-project04-c4')].DBSnapshotIdentifier" --output text); do
    aws rds delete-db-snapshot --region "$AWS_REGION" --db-snapshot-identifier "$snap" >/dev/null && echo "deleted snapshot $snap"
  done
  delete_repo seir-m3-project04-c4
}

down_all() {
  down_c4
  down_a4
  if exists "$BASE_STACK"; then
    step "Lab 03: delete stack, RDS ledger and ECR repo (~10 min)"
    (cd "$M3/seir_module3_lab03_gate02" && ACK_PERMANENT_DELETE=yes bash scripts/cleanup_aws.sh)
  else step "Lab 03: no stack"; fi
}

down_identity() {
  if exists "$IDENTITY_STACK"; then
    step "Identity (Cognito): delete stack"
    aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "$IDENTITY_STACK"
    aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "$IDENTITY_STACK"
  else step "Identity: no stack"; fi
}

case "$TARGET" in
  b3) down_b3 ;; c4) down_c4 ;; a4) down_a4 ;; all) down_all ;; identity) down_all; down_identity ;;
  *) echo "usage: down.sh [b3|c4|a4|all|identity]" >&2; exit 2 ;;
esac
step "done: $TARGET"
bash "$P04/ops/status.sh"
