import importlib
import io
import json
import os
import unittest
from unittest.mock import MagicMock, patch


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sns = MagicMock()
        cls.db = MagicMock()
        with patch.dict(os.environ, {
            "ORDERS_TABLE": "test",
            "ORDERS_TOPIC": "test-topic",
        }), patch("boto3.client", return_value=cls.sns), \
             patch("boto3.resource") as resource:
            resource.return_value.Table.return_value = cls.db
            cls.app = importlib.import_module("app")

    def setUp(self):
        self.sns.reset_mock()
        self.db.reset_mock()
        self.handler = object.__new__(self.app.Handler)
        self.handler.correlation_id = "test-correlation-123"
        self.handler.reply = MagicMock()

    def post(self, payload):
        body = json.dumps(payload).encode()
        self.handler.path = "/orders"
        self.handler.headers = {"Content-Length": str(len(body))}
        self.handler.rfile = io.BytesIO(body)
        self.handler.do_POST()

    def test_health_without_aws(self):
        self.handler.path = "/health"
        self.handler.do_GET()
        self.handler.reply.assert_called_once_with(200, {"status": "ok"})
        self.sns.publish.assert_not_called()
        self.db.get_item.assert_not_called()

    def test_valid_order(self):
        self.sns.publish.return_value = {"MessageId": "test-publication"}
        self.post({"orderId": "order-123"})
        self.assertEqual(self.handler.reply.call_args.args[0], 202)
        event = json.loads(self.sns.publish.call_args.kwargs["Message"])
        self.assertEqual(
            event, {
                "type": "OrderCreated",
                "orderId": "order-123",
                "correlationId": "test-correlation-123"
            }
        )

    def test_invalid_orders(self):
        for payload in [
            {}, {"orderId": ""}, {"orderId": "../bad"},
            {"orderId": 7}, {"orderId": "a" * 65},
        ]:
            with self.subTest(payload=payload):
                self.handler.reply.reset_mock()
                self.post(payload)
                self.assertEqual(self.handler.reply.call_args.args[0], 400)
        self.sns.publish.assert_not_called()

    def test_existing_order(self):
        item = {"orderId": "order-123", "status": "CREATED"}
        self.db.get_item.return_value = {"Item": item}
        self.handler.path = "/orders/order-123"
        self.handler.do_GET()
        self.handler.reply.assert_called_once_with(200, item)

    def test_missing_order(self):
        self.db.get_item.return_value = {}
        self.handler.path = "/orders/missing"
        self.handler.do_GET()
        self.assertEqual(self.handler.reply.call_args.args[0], 404)
