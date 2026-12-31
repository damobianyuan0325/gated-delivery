"""Exercise the two stages against actual, isolated Git commits."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts/check_handoff.py'


@unittest.skipUnless(shutil.which('git'), 'Git required')
class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve() / 'repo'
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
        self.git('init', '-q')
        self.git('symbolic-ref', 'HEAD', 'refs/heads/main')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.com')
        (self.repo / 'app').mkdir()
        (self.repo / 'app/original').touch()
        self.base = self.commit('base')
        self.git('checkout', '-qb', 'combined')
        (self.repo / 'app/original').rename(self.repo / 'app/new')
        (self.repo / 'app2').touch()
        self.head = self.commit('batch')
        self.plan = dict(target='refs/heads/main', base=self.base, lander='queue',
                         tasks=[dict(id='A', owner='one', paths=['app'], resources=['editor']),
                                dict(id='B', owner='two', paths=['app2'])],
                         checks=['suite', 'smoke'])
        self.pin = hashlib.sha256(json.dumps(self.plan).encode()).hexdigest()
        self.proof = dict(plan_sha256=self.pin, head=self.head, lander='queue',
                          review=dict(by='other', head=self.head, approved=True, evidence='review-8'),
                          checks=[dict(id=k, head=self.head, passed=True, executed=1, evidence=k+'-1')
                                  for k in self.plan['checks']])

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], env=self.env, text=True).strip()

    def commit(self, label):
        self.git('add', '.')
        self.git('commit', '-qm', label)
        return self.git('rev-parse', 'HEAD')

    def run_check(self, proof=None, *, raw=None, pin=None, target='refs/heads/main', error=None):
        file = self.repo.parent / 'claims.json'
        file.write_text(raw or json.dumps(self.plan), encoding='utf-8')
        cmd = [sys.executable, '-B', str(SCRIPT), '--repo', str(self.repo),
               '--target', target, '--plan', str(file)]
        if proof is not None:
            record = self.repo.parent / 'proof.json'
            record.write_text(json.dumps(proof), encoding='utf-8')
            cmd += ['--proof', str(record), '--plan-sha256', pin or self.pin]
        result = subprocess.run(cmd, capture_output=True, env=self.env, text=True)
        if error is not None:
            self.assertEqual(result.returncode, 2)
            self.assertIn(error, result.stderr)
            self.assertNotIn('Traceback', result.stderr)
            self.assertFalse(result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_claims_then_final_snapshot_are_read_only(self):
        before = self.git('show-ref')
        reported = self.run_check()
        self.assertEqual(reported['state'], 'claims_checked')
        self.assertEqual(reported['plan_sha256'], self.pin)
        final = self.run_check(self.proof)
        self.assertEqual(final['state'], 'handoff_checked')
        self.assertEqual(final['head'], self.head)
        self.assertEqual(final['files'], ['app/new', 'app/original', 'app2'])
        self.assertEqual(before, self.git('show-ref'))
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_overlapping_claims_aliases_and_duplicate_ids(self):
        for change, error in [({'id':'A'}, 'duplicate task'), ({'paths':['APP/sub']}, 'overlap'),
                              ({'paths':['app']}, 'overlap'), ({'resources':['Editor']}, 'resource'),
                              ({'paths':['app/../foo']}, 'path'), ({'paths':['/app']}, 'path'),
                              ({'paths':['app//sub']}, 'path'), ({'paths':[]}, 'empty claim')]:
            with self.subTest(change=change):
                self.plan['tasks'][1] = dict({'id':'B','owner':'two','paths':['app2']}, **change)
                self.run_check(error=error)
        self.run_check(raw='{"base":"x","base":"y"}', error='duplicate JSON')
        self.plan['lander'] = ['queue', 'second']
        self.run_check(error='lander')

    def test_proof_must_cover_actual_candidate_and_every_required_check(self):
        for update, error in [({'lander':'two'}, 'lander'), ({'head':self.base}, 'candidate'),
                              ({'plan_sha256':'0'*64}, 'digest'), ({'checks':[]}, 'checks'),
                              ({'checks':self.proof['checks'][:1]}, 'checks'),
                              ({'checks':self.proof['checks'][:1]*2}, 'duplicate check')]:
            with self.subTest(change=update):
                self.run_check(dict(self.proof, **update), error=error)
        for item, change, error in [('review', {'by':'ONE'}, 'independent'),
                                    ('review', {'approved':1}, 'approval'),
                                    ('review', {'head':self.base}, 'review'),
                                    ('check', {'head':self.base}, 'check'),
                                    ('check', {'executed':0}, 'executed'),
                                    ('check', {'executed':True}, 'executed'),
                                    ('check', {'passed':False}, 'pass'),
                                    ('check', {'evidence':''}, 'evidence')]:
            with self.subTest(change=change):
                proof = copy.deepcopy(self.proof)
                (proof['review'] if item == 'review' else proof['checks'][1]).update(change)
                self.run_check(proof, error=error)

    def test_plan_drift_and_unclaimed_deleted_path(self):
        self.run_check(target='refs/heads/combined', error='target')
        self.plan['tasks'][0]['paths'] = ['app/new']
        self.run_check(self.proof, error='digest')
        pin = self.run_check()['plan_sha256']
        self.run_check(dict(self.proof, plan_sha256=pin), pin=pin, error='unclaimed')

    def test_actual_head_moves_and_empty_batch_fails(self):
        self.git('checkout', '-q', 'main')
        self.run_check(self.proof, error='candidate')
        proof = copy.deepcopy(self.proof)
        proof['head'] = proof['review']['head'] = self.base
        for check in proof['checks']:
            check['head'] = self.base
        self.run_check(proof, error='empty candidate')

    def test_snapshot_cannot_move_or_weaken_the_required_checks(self):
        self.plan['checks'] = []
        self.run_check(error='checks')
        self.plan['checks'] = ['suite']
        pin = self.run_check()['plan_sha256']
        self.run_check(self.proof, pin=pin, error='proof plan digest')
        self.plan['checks'] = ['suite', 'suite']
        self.run_check(error='duplicate check')

    def test_target_advance_and_unrelated_candidate_are_blocked(self):
        self.git('checkout', '-q', 'main')
        (self.repo / 'main-only').touch()
        new = self.commit('move base')
        self.git('checkout', '-q', 'combined')
        self.run_check(self.proof, error='base')
        self.plan['base'] = new
        pin = self.run_check()['plan_sha256']
        self.run_check(dict(self.proof, plan_sha256=pin), pin=pin, error='ancestor')
