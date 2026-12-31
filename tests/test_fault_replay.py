"""Replay one real assertion pair against fixed schedules, including the old defect."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts'
sys.path.insert(0, str(SCRIPTS))
import delivery_common as gate
from plan_scope import evaluate_with_baseline
from run_check import run


@unittest.skipUnless(os.name == 'posix', 'runner process groups require POSIX')
class FaultReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        cmd = [sys.executable, '-B', '-m', 'unittest', '-v', 'test_sample']
        plan = dict(schema_version=1, task_id='replay', source_files=['value', 'test_sample.py'],
                    oracle_files=['test_sample.py'],
                    criteria=[dict(id='C', kind='positive', level='unit', requires_red=True, test_ids=['T'])],
                    checks=[dict(id='T', kind='test', level='unit', command=cmd, timeout_seconds=5,
                                 evidence='out', report={'format': 'unittest'})])
        gate.json_new(self.root / 'plan.json', plan)
        gate.json_new(self.root / 'original.json', plan)
        self.sha = gate.digest(self.root / 'original.json')
        (self.root / 'test_sample.py').write_text(
            'from pathlib import Path\nimport unittest\n'
            'class Contract(unittest.TestCase):\n'
            '    def test_value(self): self.assertEqual(Path("value").read_text(), "7")\n')
        for value, state, failures in [('0', 'failed', 1), ('7', 'passed', 0)]:
            (self.root / 'value').write_text(value)
            receipt = run(self.root, 'plan.json', 'T', cmd)
            self.assertEqual((receipt['state'], receipt['counts']['tests'], receipt['counts']['failures']),
                             (state, 1, failures))

    def replay(self, red_end):
        # Logical seconds: RED [0, red_end], GREEN [2, 4]. Validate the archived
        # bytes normally, then change only the clock in an in-memory copy.
        verify = gate.verify_receipt

        def scheduled(*args, **kwargs):
            receipt = verify(*args, **kwargs)
            start, duration = (0, red_end) if receipt['state'] == 'failed' else (2, 2)
            return dict(receipt, started_at=f'2026-01-01T00:00:0{start}+00:00', duration_seconds=duration)

        with patch.object(gate, 'verify_receipt', scheduled):
            plain = gate.evaluate(self.root, 'plan.json')
            pinned = evaluate_with_baseline(self.root, 'plan.json', 'original.json', self.sha)
        for result in (plain, pinned):
            self.assertEqual(result['passed_checks'], ['T'])
            if result['state'] == 'REJECTED':
                self.assertEqual(len(result['problems']), 1)
                self.assertIn('C: no single-case assertion RED', result['problems'][0])
        return plain['state'], pinned['state']

    def test_start_only_fault_is_detected_and_reversible(self):
        def start_only(red, green):
            return red['started_at'] < green['started_at']

        for end, expected in [(1, 'PASSED'), (2, 'REJECTED'), (3, 'REJECTED'), (5, 'REJECTED')]:
            with self.subTest(red_end=end):
                self.assertEqual(self.replay(end), (expected, expected))
                with patch.object(gate, 'finished_before', start_only):
                    self.assertEqual(self.replay(end), ('PASSED', 'PASSED'))
                self.assertEqual(self.replay(end), (expected, expected))
