#!/usr/bin/env bash
# Run the same offline checks as .github/workflows/project04-qa.yml on this machine.
#   bash qa/run_local.sh            (uses `python` on PATH; activate your venv first)
#   PYTHON=~/.venvs/seir-p04/bin/python bash qa/run_local.sh
# Needs Docker for the OPA step (skipped with a warning if Docker is unavailable). No AWS access.
set -uo pipefail
cd "$(dirname "$0")/.."                      # module3/project04
P04=$PWD
PY=${PYTHON:-python}
failures=()
step() { printf '\n== %s\n' "$1"; }
run() { local name=$1; shift; if "$@"; then echo "PASS $name"; else echo "FAIL $name"; failures+=("$name"); fi; }

for gate in a2 a3 a4 b2 b3 b4 c2 c3 c4 d1 d2 d3 d4; do
  step "unit tests: gate $gate"
  dir="$P04/project04_gate_$gate"
  if [[ "$gate" == d4 && ! -f "$dir/evidence_output/d3-offline-report.json" ]]; then
    mkdir -p "$dir/evidence_output"
    (cd "$dir" && "$PY" -m adversarial.cli --input fixtures/d3-request.json --output evidence_output/d3-offline-report.json)
  fi
  run "gate-$gate" bash -c "cd '$dir' && '$PY' -m pytest -q -p no:cacheprovider"
done

step "QA features (static + offline gate features)"
run "qa-features" bash -c "cd '$P04/qa' && '$PY' -m pytest -q -p no:cacheprovider -m 'static or gate_c2 or gate_c3 or gate_d1 or gate_d2 or gate_d3'"

step "OPA policy tests"
if docker info >/dev/null 2>&1; then
  for gate in b2 b3 b4; do
    run "opa-$gate" docker run --rm -v "$P04/project04_gate_$gate/policies:/policies:ro" openpolicyagent/opa:1.10.1 test /policies
  done
else
  echo "WARN Docker not available: OPA policy tests skipped"
fi

step "shell syntax"
for f in "$P04"/*/scripts/*.sh "$P04"/ops/*.sh "$P04"/../seir_module3_lab03_gate02/scripts/*.sh; do
  bash -n "$f" || failures+=("bash-n $f")
done
echo "checked shell syntax"

printf '\n== summary\n'
if ((${#failures[@]})); then printf 'FAILED: %s\n' "${failures[@]}"; exit 1; fi
echo "ALL PASSED"
