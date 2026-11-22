import json
import os
import boto3

session = boto3.Session(region_name="eu-north-1")
resources = session.client("cloudformation").describe_stack_resources(
    StackName="cad-sis3-main"
)["StackResources"]
ids = {r["LogicalResourceId"]: r["PhysicalResourceId"] for r in resources}

ecs = session.client("ecs")
service = ecs.describe_services(
    cluster=ids["Cluster"], services=[ids["Service"]]
)["services"][0]
task = ecs.describe_task_definition(
    taskDefinition=service["taskDefinition"]
)["taskDefinition"]

sha = os.environ["GITHUB_SHA"]
images = [c["image"] for c in task["containerDefinitions"]]
if not images or not all(image.endswith(":" + sha) for image in images):
    raise SystemExit(f"Wrong deployed image: {images}")
if service["runningCount"] != 2 or service["pendingCount"] != 0:
    raise SystemExit("Expected two running tasks and zero pending tasks")

print(json.dumps({
    "commit": sha,
    "taskDefinitionArn": task["taskDefinitionArn"],
    "revision": task["revision"],
    "images": images,
    "running": service["runningCount"],
}, indent=2))
