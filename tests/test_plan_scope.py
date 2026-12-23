"""Exercise the verifier against separate v1 plans and real check receipts."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts'


@unittest.skipUnless(os.name == 'posix', 'runner process groups require POSIX')
class PlanScopeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.original = self.root / 'original.json'
        self.current = self.root / 'current.json'
        self.script = self.root / 'probe.py'
        self.script.write_text('import sys\nsys.exit(int(sys.argv[1]))\n')
        self.plan = dict(schema_version=1, task_id='sample', source_files=['probe.py'],
                         checks=[], criteria=[])
        for n, kind in enumerate(('positive', 'negative'), 1):
            self.plan['criteria'].append(dict(id=f'A{n}', kind=kind, level='unit', test_ids=[f'T{n}']))
            self.plan['checks'].append(dict(id=f'T{n}', kind='command', level='unit', required=n == 1,
                                            command=self.command(n), timeout_seconds=5, evidence=f'out/T{n}'))
        self.original.write_text(json.dumps(self.plan))

    def command(self, n):
        return [sys.executable, '-B', 'probe.py', str(n - 1)]

    def prepare(self, plan, run=(1,)):
        self.current.write_text(json.dumps(plan))
        for n in run:
            proc = subprocess.run([sys.executable, '-B', SCRIPTS / 'run_check.py', '--root', self.root,
                                   '--plan', 'current.json', '--check', f'T{n}', '--', *self.command(n)],
                                  capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, n - 1, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)['state'], 'passed' if n == 1 else 'failed')

    def verify(self, *options, expected='REJECTED'):
        proc = subprocess.run([sys.executable, '-B', SCRIPTS / 'check_delivery.py',
                               '--root', self.root, '--plan', 'current.json', *options],
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, int(expected == 'REJECTED'), proc.stderr)
        self.assertFalse(proc.stderr)
        self.assertNotIn('PRIVATE_MARKER', proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(result['state'], expected)
        return result

    def test_scope_loss_even_after_fresh_runs(self):
        for mode in ('downgrade', 'delete', 'remap'):
            with self.subTest(mode=mode):
                current = copy.deepcopy(self.plan)
                second = current['criteria'][1]
                if mode == 'downgrade':
                    second['required'] = False
                elif mode == 'delete':
                    current['criteria'].pop()
                else:
                    second['test_ids'] = ['T1']
                self.prepare(current, run=(1, 2))
                self.assertNotIn('scope', self.verify(expected='PASSED'))
                result = self.verify('--baseline', 'original.json')
                self.assertEqual(result['scope']['state'], 'REVIEW_REQUIRED')
                self.assertIn('A2', ' '.join(result['scope']['changes']))

    def test_confirmed_revision_order_and_optional_work_keep_gate_intact(self):
        self.plan['criteria'][1]['required'] = False
        self.plan['source_files'].append('another.py')
        self.original.write_text(json.dumps(self.plan))
        pinned = hashlib.sha256(self.original.read_bytes()).hexdigest()
        self.plan['checks'].reverse()
        self.plan['criteria'].reverse()
        self.plan['source_files'].reverse()
        self.plan['criteria'].append(dict(id='A3', kind='positive', level='unit', required=False, test_ids=['T3']))
        self.plan['checks'].append(dict(self.plan['checks'][0], id='T3', evidence='out/T3'))
        self.prepare(self.plan)
        options = ['--baseline', 'original.json', '--baseline-sha256', pinned]
        scope = self.verify(*options, expected='PASSED')['scope']
        self.assertEqual(scope, {'state': 'MATCHED', 'baseline_sha256': pinned, 'changes': []})
        self.script.write_text('raise RuntimeError()\n')
        stale = self.verify(*options)
        self.assertEqual(stale['scope']['state'], 'MATCHED')
        self.assertTrue(any('source' in problem for problem in stale['problems']))

    def test_bad_baseline_never_silently_skips_the_comparison(self):
        self.plan['criteria'][1]['required'] = False
        self.prepare(self.plan)
        self.original.write_text(json.dumps(self.plan))
        os.link(self.current, self.root / 'alias')
        (self.root / 'link').symlink_to(self.original)
        for name in ('current.json', './current.json', 'alias', 'link', 'missing', '../other', str(self.original)):
            with self.subTest(name=name):
                self.assertEqual(self.verify('--baseline', name)['scope']['state'], 'INVALID')
        for pin in ('0' * 64, 'bad', ''):
            self.assertEqual(self.verify('--baseline', 'original.json', '--baseline-sha256', pin)['scope']['state'], 'INVALID')
        self.assertEqual(self.verify('--baseline-sha256', '0' * 64)['scope']['state'], 'INVALID')
        raw = self.original.read_text()
        for i, malformed in enumerate((
            '{', '[]', '{}', '{"schema_version":2,' + raw[1:],
            raw.replace('"schema_version": 1', '"schema_version": true'),
            raw.replace('"required": false', '"required": true, "required": false'),
            raw.replace('["T1"]', '[{}]'), raw.replace('["T1"]', '[1]'),
            raw.replace('"T1"', '""'), raw + ' ' * (1024 * 1024),
        )):
            for path in (self.original, self.current):
                with self.subTest(case=i, path=path.name):
                    path.write_text(malformed)
                    self.assertEqual(self.verify('--baseline', 'original.json')['scope']['state'], 'INVALID')
                    path.write_text(raw)

    def test_scope_review_covers_bindings_protections_and_required_expansion(self):
        self.plan['criteria'][1]['required'] = False
        self.prepare(self.plan)
        baseline = copy.deepcopy(self.plan)
        baseline['task_id'] = 'PRIVATE_MARKER'
        baseline['criteria'][1]['required'] = True
        baseline['criteria'][0].update(level='ui', description='PRIVATE_MARKER', requires_red=True,
                                       red_case={'check_id': 'T1', 'test_id': 'PRIVATE_MARKER'})
        baseline['checks'][0].update(kind='test', level='ui', report={'format': 'unittest'},
                                     command=[sys.executable, '-c', 'open("PRIVATE_MARKER","w")'])
        baseline.update(source_files=['probe.py', 'old.py'], oracle_files=['old.py'],
                        side_effecting=True, authorized_actions=['PRIVATE_MARKER'],
                        protected=['PRIVATE_MARKER'], stop_conditions=['PRIVATE_MARKER'])
        self.original.write_text(json.dumps(baseline))
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = self.verify('--baseline', 'original.json')
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        changes = ' '.join(result['scope']['changes'])
        for part in ('task_id', 'T1', 'command', 'level', 'red_case', 'requires_red', 'oracle_files',
                     'source_files', 'side_effecting', 'protected', 'authorized_actions', 'stop_conditions'):
            self.assertIn(part, changes)
        self.original.write_text(json.dumps(self.plan))
        self.plan['checks'].append(dict(self.plan['checks'][0], id='T3', evidence='out/T3'))
        self.plan['criteria'].append(dict(self.plan['criteria'][0], id='A3', test_ids=['T3']))
        self.prepare(self.plan)
        result = self.verify('--baseline', 'original.json')
        self.assertTrue(any('T3' in p for p in result['problems']))
        for new in ('A3', 'T3'):
            self.assertIn(new, ' '.join(result['scope']['changes']))

    def test_plan_hash_is_bound_to_the_bytes_that_were_parsed(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import delivery_common
        finally:
            sys.path.pop(0)
        data = self.original.read_bytes()
        parse = json.loads

        def replace_after_parse(*args, **kwargs):
            obj = parse(*args, **kwargs)
            self.original.write_bytes(b'{}')
            return obj

        with patch.object(delivery_common.json, 'loads', replace_after_parse):
            plan, digest = delivery_common.load_plan(self.root, 'original.json')
        self.assertEqual(self.original.read_bytes(), b'{}')
        self.assertEqual(plan, self.plan)
        self.assertEqual(digest, hashlib.sha256(data).hexdigest())

    def test_order_independence_and_changed_bindings_in_isolation(self):
        self.plan.update(side_effecting=True, authorized_actions=['local'],
                         protected=['a', 'b'], stop_conditions=['x', 'y'], oracle_files=['probe.py'])
        self.plan['checks'][0].update(kind='test', report={'format': 'unittest'})
        self.plan['criteria'][0].update(test_ids=['T1', 'T2'], requires_red=True,
                                        red_case={'check_id': 'T1', 'test_id': 'cases.C.test_first'})
        self.original.write_text(json.dumps(self.plan))
        candidate = copy.deepcopy(self.plan)
        candidate['criteria'][0]['test_ids'].reverse()
        candidate['protected'].reverse()
        candidate['stop_conditions'].reverse()
        self.current.write_text(json.dumps(candidate, sort_keys=True))
        # Scope agreement alone cannot satisfy the gate when there are no receipts.
        self.assertEqual(self.verify('--baseline', 'original.json')['scope']['state'], 'MATCHED')
        for expected_field, change in [
            ('red_case', lambda p: p['criteria'][0]['red_case'].update(test_id='cases.C.test_other')),
            ('command', lambda p: p['checks'][1]['command'].reverse()),
            ('protected', lambda p: p['protected'].pop()),
            ('stop_conditions', lambda p: p['stop_conditions'].pop()),
            ('authorized_actions', lambda p: p['authorized_actions'].append('PRIVATE_MARKER')),
            ('T3', lambda p: p['checks'].append(dict(p['checks'][0], id='T3', evidence='out/T3'))),
        ]:
            with self.subTest(field=expected_field):
                amended = copy.deepcopy(candidate)
                change(amended)
                self.current.write_text(json.dumps(amended))
                result = self.verify('--baseline', 'original.json')
                self.assertEqual(result['scope']['state'], 'REVIEW_REQUIRED')
                self.assertIn(expected_field, ' '.join(result['scope']['changes']))

    def test_all_optional_is_not_verified_even_when_scope_matches(self):
        for row in self.plan['checks'] + self.plan['criteria']:
            row['required'] = False
        self.original.write_text(json.dumps(self.plan))
        self.prepare(self.plan, run=())
        for options in ([], ['--baseline', 'original.json']):
            result = self.verify(*options)
            self.assertIn('required check', ' '.join(result['problems']))
