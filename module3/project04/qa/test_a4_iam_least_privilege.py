"""Steps for features/a4_iam_least_privilege.feature."""
from pytest_bdd import parsers, scenarios, then, when

from a4lib import secret_arn, simulate

scenarios("a4_iam_least_privilege.feature")


@when(parsers.parse('I simulate "{action}" for the "{role}" role on the "{secret}" secret'),
      target_fixture="decision")
def simulate_on_secret(aws, stacks, action, role, secret):
    return simulate(aws, stacks, role, action, secret_arn(stacks, secret))


@when(parsers.parse('I simulate "{action}" for the "{role}" role on any resource'), target_fixture="decision")
def simulate_on_anything(aws, stacks, action, role):
    return simulate(aws, stacks, role, action, "*")


@then(parsers.parse('the decision is "{expected}"'))
def decision_is(decision, expected):
    assert ("allowed" if decision == "allowed" else "denied") == expected, f"IAM decision was {decision}"
