import importlib.util
import base64
import json
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from botocore.exceptions import ClientError
from decimal import Decimal

spec = importlib.util.spec_from_file_location('stream', Path(__file__).resolve().parents[1] / 'lambda' / 'stream.py')
stream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stream)

class TestStream(unittest.TestCase):
    def setUp(self):
        self.reading = dict(machine_id='m-01',sensor_id='s-01',ts=1764806400,temperature=70,vibration=2,pressure=4,snapshot=True)
    def test_valid(self):
        self.assertEqual(stream.parse_envelope(json.dumps({'readings':[self.reading]}))[0]['machine_id'],'m-01')
    def test_reject_empty(self):
        with self.assertRaises(ValueError):
            stream.parse_envelope('{"readings":[]}')
    def test_reject_invalid(self):
        with self.assertRaises(ValueError):
            stream.parse_envelope(json.dumps({'readings':[dict(self.reading,temperature='bad')]}))
    def test_snapshot(self):
        table, sns = Mock(), Mock()
        stream.process(self.reading,table,sns,'topic',Decimal('85'))
        self.assertEqual(table.update_item.call_args.kwargs['Key'],{'machine_id':'m-01'})
        sns.publish.assert_not_called()
    def test_unmarked_reading(self):
        table, sns = Mock(), Mock()
        stream.process(dict(self.reading,snapshot=False),table,sns,'topic',Decimal('85'))
        table.update_item.assert_not_called()
    def test_alert(self):
        table, sns = Mock(), Mock()
        stream.process(dict(self.reading,temperature=95),table,sns,'topic',Decimal('85'))
        sns.publish.assert_called_once()

    def test_reject_malformed_readings(self):
        for reading in (None, [], {}, dict(self.reading, ts=True),
                        dict(self.reading, temperature=True),
                        dict(self.reading, pressure=float('inf')),
                        dict(self.reading, vibration=float('nan')),
                        dict(self.reading, sensor_id='  '),
                        dict(self.reading, snapshot='true')):
            with self.subTest(reading=reading), self.assertRaises(ValueError):
                stream.parse_envelope(json.dumps({'readings': [reading]}))

    def test_stale_or_duplicate_snapshot(self):
        table, sns = Mock(), Mock()
        table.update_item.side_effect = ClientError(
            {'Error': {'Code': 'ConditionalCheckFailedException'}}, 'UpdateItem')
        stream.process(self.reading, table, sns, 'topic', Decimal('85'))
        self.assertEqual(table.update_item.call_args.kwargs['ConditionExpression'],
                         'attribute_not_exists(snapshot_window) OR snapshot_window < :w')
        sns.publish.assert_not_called()

    def test_batch_stops_at_first_transient_failure(self):
        def record(sequence, payload):
            return {'kinesis': {'sequenceNumber': sequence,
                                'data': base64.b64encode(payload).decode()}}
        payload = json.dumps({'readings': [self.reading]}).encode()
        records = [record('1', b'{}'), record('2', payload),
                   record('3', payload), record('4', payload)]
        with patch.object(stream.boto3, 'resource'), patch.object(stream.boto3, 'client'), \
             patch.dict(os.environ, {'TABLE': 'table', 'TOPIC': 'topic',
                                     'TEMPERATURE_THRESHOLD': '85'}), \
             patch.object(stream, 'process', side_effect=[None, RuntimeError('retry')]) as process:
            result = stream.handler({'Records': records}, None)
        self.assertEqual(result, {'batchItemFailures': [{'itemIdentifier': '3'}]})
        self.assertEqual(process.call_count, 2)


if __name__ == '__main__':
    unittest.main()
