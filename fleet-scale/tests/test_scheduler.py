import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('scheduler', Path(__file__).resolve().parents[1] / 'lambda' / 'scheduler.py')
scheduler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scheduler)


class TestScheduler(unittest.TestCase):
    def test_invalid_partitions_do_not_call_aws(self):
        cases = [
            {'action': 'hourly_etl', 'window': '2026/12/12/24'},
            {'action': 'hourly_etl', 'window': '2026/1/01/00'},
            {'action': 'daily_features', 'day': '2026/02/30'},
            {'action': 'daily_inference', 'day': '../other'},
            {'action': 'daily_inference', 'day': None},
        ]
        with patch.dict(os.environ, {'BUCKET': 'bucket'}), patch.object(scheduler.boto3, 'client') as client:
            for event in cases:
                with self.subTest(event=event), self.assertRaises(ValueError):
                    scheduler.handler(event, None)
            client.assert_not_called()

    def test_valid_hourly_window(self):
        with patch.dict(os.environ, {'BUCKET': 'bucket', 'GLUE_JOB': 'job'}), patch.object(scheduler.boto3, 'client') as client:
            client.return_value.start_job_run.return_value = {'JobRunId': 'run'}
            self.assertEqual(scheduler.handler({'action': 'hourly_etl', 'window': '2026/12/12/09'}, None), 'run')
            client.return_value.start_job_run.assert_called_once_with(
                JobName='job', Arguments={'--mode': 'hourly', '--window': '2026/12/12/09'})


if __name__ == '__main__':
    unittest.main()
