import json
import os
import re
import boto3

db = boto3.resource('dynamodb').Table(os.environ['ORDERS_TABLE'])

def handler(event, context):
    failures = []
    for record in event['Records']:
        message_id = record['messageId']
        correlation_id = message_id
        try:
            order = json.loads(record['body'])
            correlation_id = order.get('correlationId', message_id)
            order_id = order['orderId']
            if order['type'] != 'OrderCreated' or not isinstance(order_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', order_id):
                raise ValueError('Invalid order')
            db.put_item(
                Item={'orderId': order_id, 'status': 'CREATED', 'firstMessageId': message_id},
                ConditionExpression='attribute_not_exists(orderId)',
            )
            print(json.dumps({
                'level': 'INFO',
                'event': 'PROCESSED',
                'orderId': order_id,
                'messageId': message_id,
                'correlationId': correlation_id,
                'service': 'orders-consumer'
            }))
        except db.meta.client.exceptions.ConditionalCheckFailedException:
            print(json.dumps({
                'level': 'INFO',
                'event': 'DUPLICATE',
                'orderId': order_id,
                'messageId': message_id,
                'correlationId': correlation_id,
                'service': 'orders-consumer'
            }))
        except Exception as error:
            print(json.dumps({
                'level': 'ERROR',
                'event': 'FAILED',
                'messageId': message_id,
                'correlationId': correlation_id,
                'errorType': type(error).__name__,
                'service': 'orders-consumer'
            }))
            failures.append({'itemIdentifier': message_id})
    return {'batchItemFailures': failures}
