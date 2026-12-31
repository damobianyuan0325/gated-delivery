import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[1] / 'skills/gated-delivery'
SCRIPT = SKILL / 'scripts/compare_performance.py'


def observations():
    runs = [
        dict(seq=i, revision=rev, workload='orders-v2', environment='box-1', cache='warm',
             items=100, correct=100, elapsed_us=1000 if rev == 'old' else 900, peak_kib=8192)
        for i, rev in enumerate(['old', 'new', 'new', 'old'] * 2, 1)
    ]
    return dict(baseline='old', candidate='new', rounds=2, min_gain_pct=10, min_correct=99,
                max_peak_kib=8192, runs=runs)


class PerformanceComparisonTests(unittest.TestCase):
    def compare(self, data, expected):
        raw = data if isinstance(data, str) else json.dumps(data)
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'runs.json'
            path.write_text(raw, encoding='utf-8')
            result = subprocess.run([sys.executable, '-B', SCRIPT, path], capture_output=True, text=True)
            self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
            self.assertEqual(path.read_text(encoding='utf-8'), raw)
            self.assertEqual(list(Path(folder).iterdir()), [path])
            return json.loads(result.stdout)

    def test_threshold_inclusive_and_directions_paired(self):
        data = observations()
        data['runs'][2]['elapsed_us'] = 1800
        data['runs'][3]['elapsed_us'] = 2000
        report = self.compare(data, 0)
        self.assertEqual(report['state'], 'stable_gain')
        self.assertEqual(report['sample_count'], 8)
        self.assertEqual(report['pairs'][1]['baseline_seq'], 4)
        self.assertEqual(report['pairs'][1]['candidate_seq'], 3)

    def test_no_outlier_dropped_and_no_rounding_up(self):
        for duration in (901, 1000000):
            data = observations()
            data['runs'][6]['elapsed_us'] = duration
            report = self.compare(data, 1)
            self.assertEqual(report['state'], 'inconclusive')
            self.assertEqual(report['sample_count'], 8)
            self.assertFalse(report['pairs'][-1]['meets_gain'])
            self.assertEqual(report['pairs'][-1]['candidate_us'], duration)

    def test_faster_but_worse_is_blocked(self):
        for i, row in [(1, {'correct': 99}), (0, {'correct': 98}), (2, {'peak_kib': 8193})]:
            data = observations()
            data['runs'][i].update(row)
            report = self.compare(data, 1)
            self.assertEqual(report['state'], 'blocked')
            self.assertTrue(report['violations'])

    def test_reject_mixed_conditions_wrong_order_and_unusable_samples(self):
        for change in [{'cache': 'cold'}, {'items': 101}, {'environment': 'box-2'},
                       {'workload': 'orders-v3'}, {'revision': 'new'}, {'seq': 2},
                       {'correct': 101}, {'peak_kib': 0}, {'elapsed_us': True},
                       {'elapsed_us': float('nan')}, {'ignored': True}]:
            with self.subTest(change=change):
                data = observations()
                data['runs'][3].update(change)
                self.assertEqual(self.compare(data, 2)['state'], 'invalid')

    def test_missing_whole_round_bad_policy_or_ambiguous_json(self):
        data = observations()
        for change in [{'runs': data['runs'][:4]}, {'rounds': 1, 'runs': data['runs'][:4]},
                       {'baseline': 'new'}, {'min_gain_pct': 0}, {'min_correct': 101},
                       {'max_peak_kib': -1}]:
            self.assertEqual(self.compare({**data, **change}, 2)['state'], 'invalid')
        for raw in ['{"rounds": 3,' + json.dumps(data)[1:], ' ' * 1048577, '[]', '{']:
            self.assertEqual(self.compare(raw, 2)['state'], 'invalid')
