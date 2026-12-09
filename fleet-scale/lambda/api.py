import json
import os
from decimal import Decimal
import boto3


def handler(event, context):
    # JWT validation is performed by the HTTP API authorizer. Only provisioned
    # operator accounts can access this demo fleet-wide read endpoint.
    machine = event.get('pathParameters', {}).get('machine_id', '')
    if not machine or len(machine) > 128:
        return {'statusCode': 400, 'body': 'Invalid machine ID'}
    item = boto3.resource('dynamodb').Table(os.environ['TABLE']).get_item(Key={'machine_id': machine}).get('Item')
    return {'statusCode': 200 if item else 404,
            'headers': {'Content-Type': 'application/json', 'Cache-Control': 'no-store'},
            'body': json.dumps(item or {'error': 'Not found'}, default=lambda x: float(x) if isinstance(x, Decimal) else str(x))}
