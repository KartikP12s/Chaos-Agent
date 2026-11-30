"""HTTP API v2 catalog endpoint. Dependency calls are visible to Faultline."""
import json
from faultline_backend import request


def handler(event, context):
    if event['requestContext']['http']['method'] != 'GET' or event['rawPath'] != '/products':
        return {'statusCode': 404, 'body': json.dumps({'error': 'Route not found'})}
    inventory = request('inventory')
    if inventory['status'] != 200:
        return {'statusCode': 200, 'body': json.dumps({'products': [{'sku': 'tee-m', 'name': 'Everyday tee', 'price_cents': 2500, 'stock': 0}], 'degraded': True, 'checkout_enabled': False})}
    return {'statusCode': 200, 'body': inventory['body']}
