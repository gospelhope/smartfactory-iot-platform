"""Validate telemetry envelopes and keep a five-minute machine snapshot."""
import base64
import json
import math
import os
from decimal import Decimal
import boto3
from botocore.exceptions import ClientError


def parse_envelope(payload):
    data = json.loads(payload, parse_float=Decimal)
    readings = data.get('readings') if isinstance(data, dict) else None
    if not isinstance(readings, list) or not 1 <= len(readings) <= 10:
        raise ValueError('expected 1-10 readings')
    for r in readings:
        if not isinstance(r, dict):
            raise ValueError('expected reading object')
        if not all(isinstance(r.get(k), str) and r[k].strip() for k in ('machine_id', 'sensor_id')):
            raise ValueError('missing ID')
        if type(r.get('ts')) is not int or r['ts'] <= 0:
            raise ValueError('invalid epoch seconds')
        if 'snapshot' in r and type(r['snapshot']) is not bool:
            raise ValueError('invalid snapshot flag')
        for k in ('temperature', 'vibration', 'pressure'):
            value = r.get(k)
            if type(value) not in (int, Decimal) or not math.isfinite(float(value)):
                raise ValueError('invalid measurement')
    return readings


def conditional_update(table, **kwargs):
    try:
        table.update_item(**kwargs)
        return True
    except ClientError as e:
        if e.response['Error']['Code'] == 'ConditionalCheckFailedException':
            return False
        raise


def process(reading, table, sns, topic, threshold):
    machine = reading['machine_id']
    ts = reading['ts']
    window = ts // 300
    # First valid reading per machine per five-minute window. No per-reading writes
    # to the historical store. Late windows cannot overwrite a newer snapshot.
    if reading.get('snapshot') is True:
        conditional_update(table, Key={'machine_id': machine},
            UpdateExpression='SET snapshot_window = :w, snapshot_ts = :t, temperature = :temp, vibration = :v, pressure = :p',
            ConditionExpression='attribute_not_exists(snapshot_window) OR snapshot_window < :w',
            ExpressionAttributeValues={':w': window, ':t': ts, ':temp': reading['temperature'], ':v': reading['vibration'], ':p': reading['pressure']})
    # Demo threshold only. Alert delivery is at least once, and operators must
    # deduplicate by alert_id. Cloud thresholds do not control machine shutdown.
    if reading['temperature'] >= threshold:
        alert_id = f'{machine}:{window}:temperature'
        sns.publish(TopicArn=topic, Message=json.dumps({'alert_id': alert_id, 'machine_id': machine, 'ts': ts, 'temperature': str(reading['temperature'])}))


def handler(event, context):
    table = boto3.resource('dynamodb').Table(os.environ['TABLE'])
    sns = boto3.client('sns')
    failures = []
    # The edge marks one snapshot candidate per machine per five-minute window.
    # All readings are still evaluated for thresholds; retries may repeat alerts.
    for record in event['Records']:
        try:
            try:
                readings = parse_envelope(base64.b64decode(record['kinesis']['data'], validate=True))
            except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                print('invalid envelope:', type(exc).__name__)
                continue  # raw payload is retained independently in Bronze
            for r in readings:
                process(r, table, sns, os.environ['TOPIC'], Decimal(os.environ['TEMPERATURE_THRESHOLD']))
        except Exception:
            failures.append({'itemIdentifier': record['kinesis']['sequenceNumber']})
            break  # replay from first failed record; never skip a failed record
    return {'batchItemFailures': failures}
