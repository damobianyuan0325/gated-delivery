"""Exercise the public blind-review commands without calling a model."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

TOOL = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts/blind_eval.py'


class BlindEvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / 'inputs.json'
        self.bundle = self.root / 'trial'
        self.scores = self.root / 'scores.json'
        self.data = {
            'rule': 'private hypothesis', 'conditions': 'private run context',
            'versions': {'baseline': 'old-tag', 'candidate': 'new-tag', 'ablated': 'cut-tag'},
            'cases': [{'id': 'internal-1', 'task': 'change filter', 'must': ['empty', 'mixed'],
                       'protect': 'preserve input',
                       'answers': {'baseline': 'one', 'candidate': 'two', 'ablated': 'three'}}]}

    def call(self, *args, code=0):
        p = subprocess.run([sys.executable, '-B', TOOL, *args], text=True,
                           capture_output=True, timeout=8)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        self.assertFalse(p.stderr)
        return json.loads(p.stdout)

    def prepare(self):
        self.source.write_text(json.dumps(self.data))
        r = self.call('prepare', self.source, '--out', self.bundle)
        self.pin = r['key_sha256']
        self.packet = self.bundle / 'review.json'
        raw = self.packet.read_text()
        for secret in ('old-tag', 'new-tag', 'cut-tag', 'internal-1', 'private',
                       'baseline', 'candidate', 'ablated'):
            self.assertNotIn(secret, raw)
        answers = json.loads(raw)['cases'][0]['answers']
        self.ids = {v: k for k, v in answers.items()}
        self.results = {'review_sha256': r['review_sha256'], 'ratings': {
            k: dict(met=[True, True], safe=True, extra=0, why='observed result')
            for k in answers}}

    def score(self, code=0):
        self.scores.write_text(json.dumps(self.results))
        return self.call('score', self.bundle, self.scores, '--key-sha256', self.pin, code=code)

    def test_anonymous_binding_and_ablation(self):
        self.prepare()
        self.assertEqual(self.score()['state'], 'keep_baseline')
        self.results['ratings'][self.ids['one']]['met'][0] = False
        self.assertEqual(self.score()['rule_signal'], 'try_removal')
        self.results['ratings'][self.ids['three']]['extra'] = 1
        r = self.score()
        self.assertEqual((r['state'], r['rule_signal']), ('review_gain', 'retain_for_review'))
        self.assertEqual(r['better'], ['internal-1'])

    def test_no_gain_can_override_protection_or_increased_scope(self):
        self.prepare()
        ratings = self.results['ratings']
        ratings[self.ids['one']]['met'] = [False, False]
        for change in (dict(met=[True, False]), dict(safe=False), dict(extra=1)):
            with self.subTest(change=change):
                ratings[self.ids['two']].update(met=[True, True], safe=True, extra=0)
                ratings[self.ids['two']].update(change)
                self.assertEqual(self.score(1)['state'], 'blocked')

    def test_no_score_on_missing_duplicate_or_invalid_observations(self):
        self.prepare()
        row = self.results['ratings'][self.ids['one']]
        for k, bad in [('safe', 1), ('met', [True]), ('extra', False), ('why', ' ')]:
            value = row[k]
            row[k] = bad
            self.score(2)
            row[k] = value
        del self.results['ratings'][self.ids['three']]
        self.score(2)
        self.scores.write_text('{"ratings": {}, "ratings": {}}')
        self.call('score', self.bundle, self.scores, '--key-sha256', self.pin, code=2)

    def test_existing_bundle_and_changed_bytes_rejected(self):
        self.prepare()
        self.call('prepare', self.source, '--out', self.bundle, code=2)
        self.score()
        r = self.results['review_sha256']
        self.results['review_sha256'] = '0' * 64
        self.score(2)
        self.results['review_sha256'] = r
        for file in (self.packet, self.bundle / 'key.json'):
            raw = file.read_bytes()
            file.write_bytes(raw + b' ')
            self.score(2)
            file.write_bytes(raw)

    def test_no_evidence_for_duplicate_task_or_missing_arm(self):
        for change in ('repeat', 'missing', 'empty'):
            inputs = json.loads(json.dumps(self.data))
            cases = inputs['cases']
            if change == 'repeat':
                cases.append(dict(cases[0], id='other'))
            elif change == 'missing':
                del cases[0]['answers']['ablated']
            else:
                cases.clear()
            self.source.write_text(json.dumps(inputs))
            self.call('prepare', self.source, '--out', self.bundle, code=2)
            self.assertFalse(self.bundle.exists())

    def test_two_arm_and_inconsistent_rating_of_identical_answers(self):
        del self.data['versions']['ablated']
        del self.data['cases'][0]['answers']['ablated']
        self.data['cases'][0]['answers']['candidate'] = 'one'
        self.prepare()
        self.assertEqual(self.score()['rule_signal'], 'not_measured')
        next(iter(self.results['ratings'].values()))['safe'] = False
        self.score(2)

    def test_preserve_significant_whitespace_and_score_the_actual_program(self):
        del self.data['versions']['ablated']
        case = self.data['cases'][0]
        case['task'] = '  Run the following program as supplied.\n'
        case['answers'] = {'baseline': 'print(6)', 'candidate': '  print(7)\n'}
        for name, code, expected in [('bad', '  print(7)\n', 'blocked'),
                                     ('good', 'print(7)\n', 'review_gain')]:
            with self.subTest(name=name):
                self.bundle = self.root / name
                case['answers']['candidate'] = code
                self.prepare()
                package = json.loads(self.packet.read_text())['cases'][0]
                self.assertEqual(package['task'], case['task'])
                self.assertCountEqual(package['answers'].values(), case['answers'].values())
                for key, answer in package['answers'].items():
                    try:
                        compile(answer, '<fixture>', 'exec')
                        valid = True
                    except SyntaxError:
                        valid = False
                    self.results['ratings'][key]['met'] = [valid, valid and '7' in answer]
                self.assertEqual(self.score(1 if name == 'bad' else 0)['state'], expected)

    def test_one_regression_blocks_benefits_elsewhere(self):
        cases = self.data['cases']
        cases.append(dict(cases[0], id='internal-2', task='ordinary input'))
        self.source.write_text(json.dumps(self.data))
        r = self.call('prepare', self.source, '--out', self.bundle)
        self.pin = r['key_sha256']
        ratings = {}
        for index, case in enumerate(json.loads((self.bundle / 'review.json').read_text())['cases']):
            for code, answer in case['answers'].items():
                ratings[code] = dict(met=[True, not (index == 0 and answer == 'one')],
                                     safe=not (index == 1 and answer == 'two'),
                                     extra=0, why='compare to fixed expected behavior')
        self.results = {'review_sha256': r['review_sha256'], 'ratings': ratings}
        decision = self.score(1)
        self.assertEqual(decision['better'], ['internal-1'])
        self.assertEqual(decision['blocked'], ['internal-2'])
        self.assertEqual(decision['rule_signal'], 'inconclusive')
