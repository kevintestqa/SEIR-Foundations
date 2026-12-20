"""Steps for features/a4_network_boundaries.feature."""
import re

from pytest_bdd import parsers, scenarios, then, when

from a4lib import flatten_rules, group_id, permits_port

scenarios("a4_network_boundaries.feature")


def _group(aws, gid):
    return aws.client("ec2").describe_security_groups(GroupIds=[gid])["SecurityGroups"][0]


@when(parsers.parse('I read the ingress rules of the "{group}" security group'), target_fixture="rules")
def ingress_rules(aws, stacks, group):
    return flatten_rules(_group(aws, group_id(stacks, group))["IpPermissions"])


@when("I read the ingress rules of the database security group", target_fixture="rules")
def database_ingress_rules(aws, stacks):
    return flatten_rules(_group(aws, group_id(stacks, "DatabaseSG"))["IpPermissions"])


@when(parsers.parse('I read the egress rules of the "{group}" security group'), target_fixture="rules")
def egress_rules(aws, stacks, group):
    return flatten_rules(_group(aws, group_id(stacks, group))["IpPermissionsEgress"])


@then(parsers.parse('the only ingress rule is "{rule}"'))
def only_ingress_rule(rules, stacks, rule):
    port, source = re.fullmatch(r"tcp/(\d+) from (\w+)", rule).groups()
    assert rules == {("tcp", int(port), int(port), group_id(stacks, source))}


@then("there are no ingress rules")
def no_ingress_rules(rules):
    assert rules == set()


@then(parsers.parse('port 5432 is open only to "{group}" and the Lab 03 task security group'))
def database_sources(rules, stacks, group):
    sources = {r[3] for r in rules if permits_port(r, 5432)}
    assert sources == {group_id(stacks, group), group_id(stacks, "Lab03TaskSG")}


@then(parsers.parse('neither "{first}" nor "{second}" appears as a source'))
def not_sources(rules, stacks, first, second):
    sources = {r[3] for r in rules}
    assert group_id(stacks, first) not in sources
    assert group_id(stacks, second) not in sources


@then("no egress rule permits tcp/5432")
def no_database_egress(rules):
    assert [r for r in rules if permits_port(r, 5432)] == []


@when("I inspect the running tasks of the MCP and bank services", target_fixture="tasks")
def running_tasks(aws, stacks):
    ecs, a4 = aws.client("ecs"), stacks["a4"]["outputs"]
    tasks = {}
    for key in ("McpServiceName", "BankServiceName"):
        arns = ecs.list_tasks(cluster=a4["ClusterArn"], serviceName=a4[key], desiredStatus="RUNNING")["taskArns"]
        tasks[key] = ecs.describe_tasks(cluster=a4["ClusterArn"], tasks=arns)["tasks"] if arns else []
    return tasks


def _eni_detail(tasks, name):
    return [d["value"] for ts in tasks.values() for t in ts
            for a in t["attachments"] for d in a["details"] if d["name"] == name]


@then("each service has exactly one running task")
def one_task_each(tasks):
    assert {k: len(v) for k, v in tasks.items()} == {"McpServiceName": 1, "BankServiceName": 1}


@then("no task network interface has a public IP address")
def no_public_ip(aws, tasks):
    eni_ids = _eni_detail(tasks, "networkInterfaceId")
    assert eni_ids
    enis = aws.client("ec2").describe_network_interfaces(NetworkInterfaceIds=eni_ids)["NetworkInterfaces"]
    assert [e["NetworkInterfaceId"] for e in enis if "Association" in e] == []


@then("every task subnet routes without an internet gateway")
def private_subnets(aws, tasks):
    ec2 = aws.client("ec2")
    for subnet in set(_eni_detail(tasks, "subnetId")):
        tables = ec2.describe_route_tables(
            Filters=[{"Name": "association.subnet-id", "Values": [subnet]}])["RouteTables"]
        if not tables:  # implicit association with the VPC main route table
            vpc = ec2.describe_subnets(SubnetIds=[subnet])["Subnets"][0]["VpcId"]
            tables = ec2.describe_route_tables(Filters=[{"Name": "vpc-id", "Values": [vpc]},
                                                        {"Name": "association.main", "Values": ["true"]}])["RouteTables"]
        igw_routes = [r for t in tables for r in t["Routes"] if r.get("GatewayId", "").startswith("igw-")]
        assert igw_routes == [], f"{subnet} has an internet gateway route"


@when("I list the load balancers in the Lab 03 VPC", target_fixture="load_balancers")
def load_balancers(aws, stacks):
    vpc = aws.client("ec2").describe_subnets(
        SubnetIds=[stacks["a4"]["outputs"]["PrivateSubnetA"]])["Subnets"][0]["VpcId"]
    pages = aws.client("elbv2").get_paginator("describe_load_balancers").paginate()
    return [lb for page in pages for lb in page["LoadBalancers"] if lb["VpcId"] == vpc]


@then("the only load balancer is the legacy Lab 03 ALB")
def only_lab03_alb(load_balancers, stacks):
    assert [lb["DNSName"] for lb in load_balancers] == [stacks["base"]["outputs"]["Endpoint"].removeprefix("http://")]


@then("neither A4 service is attached to a load balancer")
def services_without_load_balancer(aws, stacks):
    a4 = stacks["a4"]["outputs"]
    services = aws.client("ecs").describe_services(
        cluster=a4["ClusterArn"], services=[a4["McpServiceName"], a4["BankServiceName"]])["services"]
    assert {s["serviceName"]: s["loadBalancers"] for s in services} == {s["serviceName"]: [] for s in services}
