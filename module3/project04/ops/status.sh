#!/usr/bin/env bash
# Show what Project 04 has running in AWS and which parts bill by the hour. Read-only.
set -uo pipefail
export AWS_REGION=${AWS_REGION:-us-east-1}
printf '%-30s %-22s %s\n' STACK STATUS "BILLING"
for entry in "seir-m3-lab03-gate02|NAT + ALB + RDS + 2 Fargate tasks (~\$0.15/hr)" "seir-m3-project04-qa-b3-probe|task definition only" \
             "seir-m3-project04-a4|2 Fargate tasks" \
             "seir-m3-project04-b3|2 Fargate tasks (gateway 1 vCPU)" \
             "seir-m3-project04-c4|workflow RDS (db.t3.micro) + one-off tasks" \
             "seir-m3-project04-identity|~\$0 idle (per M2M token only)"; do
  name=${entry%%|*}; note=${entry#*|}
  status=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$name" \
    --query 'Stacks[0].StackStatus' --output text 2>/dev/null) || status="-"
  [[ "$status" == "-" ]] && note=""
  printf '%-30s %-22s %s\n' "$name" "$status" "$note"
done
nat=$(aws ec2 describe-nat-gateways --region "$AWS_REGION" --filter Name=state,Values=pending,available \
  --query 'length(NatGateways)' --output text)
rds=$(aws rds describe-db-instances --region "$AWS_REGION" --query 'length(DBInstances)' --output text)
albs=$(aws elbv2 describe-load-balancers --region "$AWS_REGION" --query 'length(LoadBalancers)' --output text)
echo "hourly-billed resources in $AWS_REGION: NAT=$nat RDS=$rds ALB=$albs"
