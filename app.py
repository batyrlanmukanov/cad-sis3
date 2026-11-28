import json
import os
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import boto3

sns = boto3.client("sns")
db = boto3.resource("dynamodb").Table(os.environ["ORDERS_TABLE"])
topic = os.environ["ORDERS_TOPIC"]
order_pattern = re.compile(r"[A-Za-z0-9_-]{1,64}")


class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        self.started = time.perf_counter()
        self.correlation_id = uuid.uuid4().hex
        return super().handle_one_request()

    def log_message(self, format, *args):
        pass

    def emit_metrics(self, status):
        path = urlsplit(self.path).path

        if path == "/orders":
            route = "/orders"
        elif path.startswith("/orders/"):
            route = "/orders/{id}"
        elif path in ("/", "/health"):
            route = path
        else:
            route = "/other"

        latency = round(
            (time.perf_counter() - self.started) * 1000, 2
        )

        event = {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [{
                    "Namespace": "CAD/Orders",
                    "Dimensions": [["Stage", "Route"]],
                    "Metrics": [
                        {"Name": "Requests", "Unit": "Count"},
                        {"Name": "Errors", "Unit": "Count"},
                        {"Name": "Latency", "Unit": "Milliseconds"},
                        {"Name": "OrdersPlaced", "Unit": "Count"}
                    ]
                }]
            },
            "Stage": os.getenv("STAGE", "dev"),
            "Route": route,
            "Requests": 1,
            "Errors": int(status >= 500),
            "Latency": latency,
            "OrdersPlaced": int(
                status == 202 and self.command == "POST"
                and route == "/orders"
            ),
            "level": "ERROR" if status >= 500 else "INFO",
            "status": status,
            "method": self.command,
            "correlationId": self.correlation_id,
            "service": "orders-api"
        }

        print(json.dumps(event), flush=True)

    def reply(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Correlation-Id", self.correlation_id)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.emit_metrics(status)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/health":
            return self.reply(200, {"status": "ok"})
        if path == "/":
            return self.reply(200, {"service": "CAD SIS 3"})
        order_id = path.removeprefix("/orders/")
        if path.startswith("/orders/") and order_pattern.fullmatch(order_id):
            item = db.get_item(Key={"orderId": order_id}, ConsistentRead=True).get("Item")
            return self.reply(200 if item else 404, item or {"error": "order not found"})
        return self.reply(404, {"error": "not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/orders":
            return self.reply(404, {"error": "not found"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 4096:
                raise ValueError()
            order_id = json.loads(self.rfile.read(size))["orderId"]
            if not isinstance(order_id, str) or not order_pattern.fullmatch(order_id):
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            return self.reply(400, {"error": "provide a valid orderId"})
        result = sns.publish(
            TopicArn=topic,
            Message=json.dumps({
                "type": "OrderCreated",
                "orderId": order_id,
                "correlationId": self.correlation_id
            }),
        )
        return self.reply(202, {"orderId": order_id, "publicationId": result["MessageId"]})


def enable_tracing():
    from aws_xray_sdk.core import xray_recorder, patch
    from functools import wraps

    xray_recorder.configure(
        service="cad-orders-api",
        context_missing="LOG_ERROR"
    )
    patch(("boto3",))

    def traced(method):
        @wraps(method)
        def wrapper(self):
            segment = xray_recorder.begin_segment(
                "cad-orders-api"
            )
            try:
                segment.put_annotation(
                    "correlationId", self.correlation_id
                )
                segment.put_annotation(
                    "method", self.command
                )
                return method(self)
            except Exception as error:
                segment.add_exception(error, [])
                raise
            finally:
                xray_recorder.end_segment()
        return wrapper

    Handler.do_GET = traced(Handler.do_GET)
    Handler.do_POST = traced(Handler.do_POST)


if __name__ == "__main__":
    enable_tracing()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
