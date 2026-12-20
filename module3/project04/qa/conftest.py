"""Shared fixtures and steps for the Project 04 QA layer."""
import os

import boto3
import pytest
from botocore.exceptions import ClientError
from pytest_bdd import given

REGION = os.getenv("AWS_REGION", "us-east-1")
A4_STACK = os.getenv("A4_STACK", "seir-m3-project04-a4")
BASE_STACK = os.getenv("BASE_STACK", "seir-m3-lab03-gate02")


@pytest.fixture(scope="session")
def aws():
    """boto3 session, guarded so the suite only runs against an explicitly confirmed account."""
    session = boto3.Session(region_name=REGION)
    actual = session.client("sts").get_caller_identity()["Account"]
    if os.getenv("CONFIRM_ACCOUNT_ID") != actual:
        pytest.exit("Set CONFIRM_ACCOUNT_ID to the target AWS account before running.", returncode=2)
    return session


def _stack(session, name):
    cfn = session.client("cloudformation")
    try:
        stack = cfn.describe_stacks(StackName=name)["Stacks"][0]
    except ClientError:
        pytest.skip(f"stack {name} is not deployed")
    resources = cfn.describe_stack_resources(StackName=name)["StackResources"]
    return {"outputs": {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])},
            "resources": {r["LogicalResourceId"]: r["PhysicalResourceId"] for r in resources}}


@pytest.fixture(scope="session")
def stacks(aws):
    return {"a4": _stack(aws, A4_STACK), "base": _stack(aws, BASE_STACK)}


@given("the A4 stack and the Lab 03 base stack are deployed")
def deployed(stacks):
    assert stacks["a4"]["outputs"], f"{A4_STACK} has no outputs"
    assert stacks["base"]["outputs"], f"{BASE_STACK} has no outputs"
