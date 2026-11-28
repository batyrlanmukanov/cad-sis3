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
containers = {
    c["name"]: c["image"]
    for c in task["containerDefinitions"]
}
images = list(containers.values())

api_image = containers.get("api", "")
if not api_image.endswith(":" + sha):
    raise SystemExit(f"Wrong API image: {api_image}")

if not containers.get("xray-daemon"):
    raise SystemExit("X-Ray daemon container missing")
if service["runningCount"] != 2 or service["pendingCount"] != 0:
    raise SystemExit("Expected two running tasks and zero pending tasks")

print(json.dumps({
    "commit": sha,
    "taskDefinitionArn": task["taskDefinitionArn"],
    "revision": task["revision"],
    "images": images,
    "containers": containers,
    "running": service["runningCount"],
}, indent=2))
