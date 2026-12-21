"""Steps for features/static_regressions.feature. Offline: reads files, or imports gate code in a subprocess."""
import ast
import filecmp
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from cfnlint.decode import decode
from pytest_bdd import parsers, scenarios, then, when

P04 = Path(__file__).resolve().parents[1]
TEMPLATES = sorted([*P04.glob("project04_gate_*/infra/*.yaml"), *P04.glob("identity/*.yaml"),
                    *P04.glob("qa/infra/*.yaml"), P04.parent / "seir_module3_lab03_gate02/infra/gate02.yaml"])

scenarios("static_regressions.feature")


def _template(rel):
    template, matches = decode(str(P04 / rel))
    assert template is not None, matches
    return template["Resources"]


def _of_type(resources, kind):
    return {name: r.get("Properties", {}) for name, r in resources.items() if r["Type"] == kind}


@when("cfn-lint checks every Project 04 template", target_fixture="lint")
def cfn_lint():
    proc = subprocess.run([sys.executable, "-m", "cfnlint", "--format", "json", *map(str, TEMPLATES)],
                          capture_output=True, text=True, timeout=300)
    return json.loads(proc.stdout or "[]")


@then("no template has an error-level finding")
def no_lint_errors(lint):
    errors = [f"{m['Filename']}:{m['Location']['Start']['LineNumber']} {m['Rule']['Id']}" for m in lint if m["Level"] == "Error"]
    assert errors == []


@when(parsers.parse('I read the ECS services in "{template}"'), target_fixture="resources")
def ecs_resources(template):
    return _template(template)


@then("no service registry for an A-record discovery service sets ContainerName or ContainerPort")
def registries_ok(resources):
    discovery = _of_type(resources, "AWS::ServiceDiscovery::Service")
    offenders = []
    for name, props in _of_type(resources, "AWS::ECS::Service").items():
        for reg in props.get("ServiceRegistries", []):
            target = reg["RegistryArn"]["Fn::GetAtt"][0]
            types = {r["Type"] for r in discovery[target]["DnsConfig"]["DnsRecords"]}
            if types == {"A"} and ({"ContainerName", "ContainerPort"} & set(reg)):
                offenders.append(f"{name} -> {target}")
    assert offenders == []


@when(parsers.parse('I read the OPA command in "{dockerfile}"'), target_fixture="opa_cmd")
def opa_command(dockerfile):
    return (P04 / dockerfile).read_text()


@then(parsers.parse('its log level is one of "{levels}"'))
def opa_log_level(opa_cmd, levels):
    found = re.findall(r"--log-level[= ]\"?([a-z]+)", opa_cmd)
    assert found and set(found) <= {lvl.strip() for lvl in levels.split(",")}, found


@when(parsers.parse('I read the entrypoint "{entrypoint}"'), target_fixture="tree")
def entrypoint(entrypoint):
    return ast.parse((P04 / entrypoint).read_text())


@then("it calls configure_audit_logging before serving")
def calls_configure(tree):
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "configure_audit_logging"]
    assert calls, "configure_audit_logging() is never called"


PROBE = {
    "b3": "import logging\nimport b3.serve_mcp_private\nfrom b3.audit_logging import configure_audit_logging\n"
          "configure_audit_logging()\n",
    "a4": "import logging\nimport deployment.serve_mcp\nlogging.basicConfig(level=logging.INFO, format='%(message)s')\n",
}
REPORT = ("import json\nprint(json.dumps({'audit': logging.getLogger('seir.security.audit').isEnabledFor(logging.INFO),"
          "'gate_b2': logging.getLogger('gate_b2').isEnabledFor(logging.INFO),"
          "'httpx': logging.getLogger('httpx').isEnabledFor(logging.INFO)}))\n")


@when(parsers.parse('the "{gate}" MCP server module is imported and its logging is configured'), target_fixture="levels")
def mcp_logging(gate):
    code = PROBE["a4" if gate.endswith("a4") else "b3"] + REPORT
    proc = subprocess.run([sys.executable, "-c", code], cwd=P04 / gate, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PYTHONPATH": str(P04 / gate), "B3_PRIVATE_ONLY": "yes"})
    assert proc.returncode == 0, proc.stderr[-500:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@then("audit loggers emit INFO and httpx does not")
def audit_on_httpx_off(levels):
    assert (levels["audit"], levels["gate_b2"], levels["httpx"]) == (True, True, False)


@then("httpx emits INFO")
def httpx_on(levels):
    assert levels["httpx"] is True


@when(parsers.parse('I read the required JWT claims in "{module}"'), target_fixture="required")
def required_claims(module):
    match = re.search(r"'require':\s*\[([^\]]*)\]", (P04 / module).read_text())
    assert match, "no require list found"
    return {c.strip().strip("'\"") for c in match.group(1).split(",")}


@then(parsers.parse('"{absent}" is not required and "exp", "iat", "aud", "iss" are'))
def nbf_optional(required, absent):
    assert absent not in required and {"exp", "iat", "aud", "iss"} <= required


@when(parsers.parse('I compare "{first}" with "{second}"'), target_fixture="same")
def compare(first, second):
    return filecmp.cmp(P04 / first, P04 / second, shallow=False)


@then("the two files are identical")
def identical(same):
    assert same


@when(parsers.parse('I read the security group ingress rules in "{template}"'), target_fixture="ingress")
def ingress_rules(template):
    resources = _template(template)
    rules = [rule for props in _of_type(resources, "AWS::EC2::SecurityGroup").values()
             for rule in props.get("SecurityGroupIngress", [])]
    rules += list(_of_type(resources, "AWS::EC2::SecurityGroupIngress").values())
    return rules


@then(parsers.parse('no ingress rule uses CIDR "{v4}" or "{v6}"'))
def no_open_ingress(ingress, v4, v6):
    assert [r for r in ingress if r.get("CidrIp") == v4 or r.get("CidrIpv6") == v6] == []


@when(parsers.parse('I read the RDS instances in "{template}"'), target_fixture="databases")
def rds_instances(template):
    databases = _of_type(_template(template), "AWS::RDS::DBInstance")
    assert databases, "no RDS instance in template"
    return databases


@then("each is not publicly accessible and has storage encryption enabled")
def rds_private_encrypted(databases):
    bad = {n: (p.get("PubliclyAccessible"), p.get("StorageEncrypted")) for n, p in databases.items()
           if p.get("PubliclyAccessible") is not False or p.get("StorageEncrypted") is not True}
    assert bad == {}
