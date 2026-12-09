import json
import os
from decimal import Decimal
from urllib.parse import unquote_plus
import boto3
from botocore.exceptions import ClientError


def handler(event, context):
    s3 = boto3.client('s3')
    table = boto3.resource('dynamodb').Table(os.environ['TABLE'])
    for record in event['Records']:
        key = unquote_plus(record['s3']['object']['key'])
        # Prefix includes scoring date so delayed events cannot overwrite newer risk.
        date = int(''.join(key.split('/')[2:5]))
        body = s3.get_object(Bucket=os.environ['BUCKET'], Key=key)['Body']
        for line in body.iter_lines():
            if not line.strip():
                continue
            result = json.loads(line, parse_float=Decimal)
            score = Decimal(str(result['risk_score']))
            if not score.is_finite() or not 0 <= score <= 1:
                raise ValueError('invalid risk score')
            try:
                table.update_item(Key={'machine_id': result['machine_id']},
                    UpdateExpression='SET risk_score = :s, risk_date = :d',
                    ConditionExpression='attribute_not_exists(risk_date) OR risk_date <= :d',
                    ExpressionAttributeValues={':s': score, ':d': date})
            except ClientError as exc:
                if exc.response['Error']['Code'] != 'ConditionalCheckFailedException':
                    raise
    return {'status': 'ok'}
