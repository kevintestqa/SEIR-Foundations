"""Steps for features/a4_task_definitions.feature."""
import re

from pytest_bdd import given, parsers, scenarios, then, when

scenarios("a4_task_definitions.feature")

SERVICES = {"mcp": "McpServiceName", "bank": "BankServiceName"}
DATABASE_SETTINGS = {"DB_HOST", "DB_NAME", "DB_ADMIN_USER", "DB_READ_PASSWORD", "DB_ADMIN_PASSWORD",
                     "BANK_READ_DSN", "DATABASE_URL"}


@given(parsers.parse('the running task definition of the "{service}" service'), target_fixture="container")
def running_container(aws, stacks, service):
    ecs, a4 = aws.client("ecs"), stacks["a4"]["outputs"]
    svc = ecs.describe_services(cluster=a4["ClusterArn"], services=[a4[SERVICES[service]]])["services"][0]
    definition = ecs.describe_task_definition(taskDefinition=svc["taskDefinition"])["taskDefinition"]
    assert len(definition["containerDefinitions"]) == 1
    return definition["containerDefinitions"][0]


@then(parsers.parse('its container secrets are exactly "{names}"'))
def secrets_exactly(container, names):
    assert {s["name"] for s in container.get("secrets", [])} == {n.strip() for n in names.split(",")}


@then("its environment contains no database settings")
def no_database_settings(container):
    names = {e["name"] for e in container.get("environment", [])} | {s["name"] for s in container.get("secrets", [])}
    assert names & DATABASE_SETTINGS == set()


@then("its image is referenced by sha256 digest")
def pinned_by_digest(container):
    assert re.search(r"@sha256:[0-9a-f]{64}$", container["image"]), container["image"]


@when(parsers.parse('I describe the "{repository}" ECR repository'), target_fixture="repository")
def describe_repository(aws, repository):
    return aws.client("ecr").describe_repositories(repositoryNames=[repository])["repositories"][0]


@then("tags are immutable and scan on push is enabled")
def immutable_and_scanned(repository):
    assert repository["imageTagMutability"] == "IMMUTABLE"
    assert repository["imageScanningConfiguration"]["scanOnPush"] is True
