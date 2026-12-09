import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import Mock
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

if __name__ == '__main__':
    unittest.main()
