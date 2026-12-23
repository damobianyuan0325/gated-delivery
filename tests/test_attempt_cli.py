"""Exercise per-attempt diagnostics through the runner CLI, without relying on latest."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts'
SUMMARY = {'check_id', 'state', 'returncode', 'duration_seconds', 'counts', 'stop_reason'}


@unittest.skipUnless(os.name == 'posix', 'runner process groups require POSIX')
class AttemptCliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.latest = self.root / 'logs/T1/latest.json'
        self.options = ['--root', str(self.root), '--plan', 'plan.json']

    def runner(self, body):
        (self.root / 'probe.py').write_text(textwrap.dedent(body))
        cmd = [sys.executable, '-B', 'probe.py']
        plan = dict(schema_version=1, task_id='attempt', source_files=['probe.py'],
                    criteria=[dict(id='A1', kind='positive', level='unit', test_ids=['T1'])],
                    checks=[dict(id='T1', kind='command', level='unit', evidence='logs/T1',
                                 timeout_seconds=10, command=cmd)])
        (self.root / 'plan.json').write_text(json.dumps(plan))
        return [sys.executable, '-B', SCRIPTS / 'run_check.py', *self.options, '--check', 'T1', '--', *cmd]

    def call(self, argv, expected):
        result = subprocess.run(argv, cwd=self.root, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertEqual(result.stderr, '')
        return json.loads(result.stdout)

    def failure(self, summary):
        self.assertEqual(set(summary), SUMMARY | {'failed_attempt'})
        self.assertEqual(summary['state'], 'failed')
        pointer = summary['failed_attempt']
        self.assertEqual(set(pointer), {'receipt', 'sha256'})
        path = Path(pointer['receipt'])
        self.assertEqual(path.parent.parent, Path('logs/T1/runs'))
        self.assertEqual(path.name, 'receipt.json')
        raw = (self.root / path).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), pointer['sha256'])
        receipt = json.loads(raw)
        self.assertEqual(receipt['schema_version'], 1)
        self.assertNotIn('failed_attempt', receipt)
        self.assertEqual({k: receipt[k] for k in SUMMARY}, {k: summary[k] for k in SUMMARY})
        return receipt

    def test_failure_locates_both_logs_without_echoing_content(self):
        cmd = self.runner("""
            import sys
            print("private-marker-out")
            print("private-marker-err", file=sys.stderr)
            sys.exit(7)
        """)
        result = self.call(cmd, 1)
        self.assertNotIn('private-marker', json.dumps(result))
        self.assertEqual(result['returncode'], 7)
        receipt = self.failure(result)
        for stream in ('stdout', 'stderr'):
            log = (self.root / receipt[stream]['path']).read_bytes()
            self.assertEqual(log, ('private-marker-' + stream[3:] + '\n').encode())
            self.assertEqual(hashlib.sha256(log).hexdigest(), receipt[stream]['sha256'])

    def test_log_limit_keeps_exact_failure_receipt(self):
        for stream in ('stdout', 'stderr'):
            with self.subTest(stream=stream):
                result = self.call(self.runner(f"import sys; sys.{stream}.buffer.write(b'x' * (1024**2 + 1))"), 1)
                self.assertEqual(result['stop_reason'], 'check_output_limit')
                log = self.root / self.failure(result)[stream]['path']
                self.assertEqual(log.stat().st_size, 1024**2)

    def test_preflight_rejection_never_points_to_a_previous_attempt(self):
        cmd = self.runner('raise SystemExit(7)')
        self.call(cmd, 1)
        before = self.latest.read_bytes()
        result = self.call([*cmd, 'unexpected'], 2)
        self.assertEqual(set(result), {'state', 'reason'})
        self.assertEqual(result['state'], 'REJECTED')
        self.assertEqual(self.latest.read_bytes(), before)
        self.assertEqual(len(list((self.latest.parent / 'runs').iterdir())), 1)

    def test_late_failure_points_to_its_own_receipt_not_the_newer_success(self):
        cmd = self.runner("""
            from pathlib import Path
            import time
            if Path('ready').exists():
                raise SystemExit(0)
            Path('ready').touch()
            while not Path('finish').exists():
                time.sleep(.01)
            raise SystemExit(7)
        """)
        with subprocess.Popen(cmd, cwd=self.root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as older:
            try:
                deadline = time.monotonic() + 5
                while not (self.root / 'ready').exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue((self.root / 'ready').exists())
                newer = self.call(cmd, 0)
                self.assertEqual(set(newer), SUMMARY)
                self.assertEqual(newer['state'], 'passed')
                before = self.latest.read_bytes()
            finally:
                (self.root / 'finish').touch()
                stdout, stderr = older.communicate(timeout=20)
        self.assertEqual((older.returncode, stderr), (1, ''))
        self.assertEqual(self.latest.read_bytes(), before)
        delayed = json.loads(stdout)
        self.assertEqual(self.failure(delayed)['returncode'], 7)
        self.assertNotEqual(delayed['failed_attempt']['receipt'], json.loads(before)['receipt'])
        gate = self.call([sys.executable, '-B', SCRIPTS / 'check_delivery.py', *self.options], 0)
        self.assertEqual(gate['state'], 'PASSED')

    def test_malformed_plan_is_not_an_execution_failure(self):
        for field, value in [('report', []), ('evidence', None), ('oracle_files', [{}]), ('test_ids', [{}])]:
            with self.subTest(field=field):
                cmd = self.runner("from pathlib import Path; Path('executed').touch()")
                path = self.root / 'plan.json'
                plan = json.loads(path.read_text())
                if field == 'oracle_files':
                    plan[field] = value
                elif field == 'test_ids':
                    plan['criteria'][0][field] = value
                else:
                    plan['checks'][0].update(kind='test', report={'format': 'unittest'})
                    plan['checks'][0][field] = value
                path.write_text(json.dumps(plan))
                result = self.call(cmd, 2)
                self.assertEqual(result['state'], 'REJECTED')
                self.assertNotIn('failed_attempt', result)
                self.assertFalse((self.root / 'executed').exists())
                self.assertFalse((self.root / 'logs').exists())
