import json
from pathlib import Path
import subprocess
import sys
import unittest

TOOL = Path(__file__).resolve().parents[1] / 'skills/gated-delivery/scripts/review_progress.py'


def batch(value='E1', reverse=False, argv=None):
    args = {'target': 'private-text', 'order': argv or [1, 2]}
    if reverse:
        args = dict(reversed(list(args.items())))
    calls = [{'tool': 'read', 'args': args, 'result': value},
             {'tool': 'list', 'args': {}, 'result': 'E2'}]
    return {'kind': 'read', 'calls': calls[::-1] if reverse else calls}


class ReviewProgressTests(unittest.TestCase):
    def invoke(self, raw, code=0):
        result = subprocess.run([sys.executable, '-B', TOOL, '--task', 'Q', '--revision', 'v2'],
                                input=raw, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn('private-text', result.stdout + result.stderr)
        return json.loads(result.stdout)

    def check(self, code=0, **fields):
        return self.invoke(json.dumps({'task_id': 'Q', 'revision': 'v2', 'status': 'active', **fields}), code)

    def test_recheck_only_remaining_gaps_and_demonstrated_regressions(self):
        review = self.check(prior_gaps=['A1', 'A2'], findings=[
            {'id': 'A1', 'kind': 'fixed', 'evidence': 'E1'},
            {'id': 'A2', 'kind': 'optional'},
            {'id': 'B1', 'kind': 'optional'},
            {'id': 'B2', 'kind': 'regression', 'evidence': 'E2'},
            {'id': 'B3', 'kind': 'regression'},
            {'id': 'B4', 'kind': 'risk'},
        ], next_id='B1')
        self.assertEqual(review['recheck'], ['A2', 'B2', 'B4'])
        self.assertEqual(review['verify'], ['B3'])
        self.assertEqual(review['defer'], ['B1'])
        self.assertEqual(review['next_id'], 'B4')
        self.assertEqual(review['state'], 'ADVISORY')

    def test_cannot_clear_without_evidence_or_mark_unrelated_fixed(self):
        review = self.check(prior_gaps=['G'], findings=[{'id': 'G', 'kind': 'fixed'}])
        self.assertEqual(review['recheck'], ['G'])
        self.assertEqual(review['next_id'], 'G')
        self.check(2, findings=[{'id': 'X', 'kind': 'fixed', 'evidence': 'E1'}])

    def test_required_and_risk_take_precedence_over_optional(self):
        items = [{'id': 'G', 'kind': 'unmet', 'evidence': 'E9'}, {'id': 'X', 'kind': 'optional'}]
        self.assertEqual(self.check(findings=items)['next_id'], 'G')
        self.assertIsNone(self.check(findings=items[1:], next_id='X')['next_id'])
        self.assertIsNone(self.check(prior_gaps=['G'], next_id='G',
            findings=[{'id': 'G', 'kind': 'fixed', 'evidence': 'E'}])['next_id'])

    def test_active_goal_and_superseded_revision(self):
        self.assertEqual(self.check(next_id='A2')['next_id'], 'A2')
        for extra in [{'task_id': 'other'}, {'revision': 'v1'}]:
            self.assertEqual(self.check(next_id='A2', **extra), {'state': 'STALE'})
        for status in ['paused', 'superseded', 'completed', 'cancelled', 'blocked']:
            self.assertEqual(self.check(status=status, next_id='old', jobs=[{'id':'J1','state':'running'}]),
                             {'state': 'INACTIVE'})

    def test_repeat_count_is_additional_observations_after_first(self):
        for n, action in enumerate(['NONE', 'NONE', 'CHANGE_APPROACH', 'STOP_REPEAT']):
            reads = [batch(reverse=i % 2 == 1) for i in range(n + 1)]
            result = self.check(rounds=reads)
            self.assertEqual((result['repeats'], result['read_action']), (n, action))

    def test_change_wait_order_or_extra_call_breaks_run(self):
        extra = batch()
        extra['calls'].append(extra['calls'][0])
        for last in [batch('changed'), batch(argv=[2, 1]), extra,
                     {'kind':'wait'}, {'kind':'write'}, {'kind':'unknown'}]:
            result = self.check(rounds=[batch()] * 3 + [last])
            self.assertEqual((result['repeats'], result['read_action']), (0, 'NONE'))

    def test_job_transitions_preserve_identity_without_resubmission(self):
        for state,action in [('wait_timeout', 'CHECK_ORIGINAL'), ('running', 'WAIT'), ('queued', 'WAIT'),
                             ('unknown', 'CHECK_ORIGINAL'), ('succeeded','VERIFY_RESULT'),
                             ('failed', 'REVIEW_FAILURE'), ('cancelled', 'REVIEW_FAILURE')]:
            review = self.check(jobs=[{'id':'run-2','state':state}])
            self.assertEqual(review['jobs'], [{'id':'run-2','action':action}])
            self.assertEqual(review['state'], 'ADVISORY')
        self.assertEqual(self.check(jobs=[{'state':'wait_timeout'}])['jobs'], [{'action':'CHECK_HOST'}])

    def test_ambiguous_inputs_fail_closed(self):
        for fields in [{'status':'false'}, {'prior_gaps':['A','A']}, {'revision':''},
                       {'jobs':[{'id':'Z','state':'running'}]*2}, {'jobs':[{'id':'J','state':'done?'}]},
                       {'findings':[{'id':'x','kind':'optional'}]*2}, {'rounds':[{'kind':'read','calls':[]}]},
                       {'rounds':[{'kind':'read','calls':[{'tool':'read','args':{}}]}]},
                       {'rounds':[{'kind':'read','calls':[{'tool':'read','args':{},'result':''}]}]},
                       {'prior_gap':['A']}, {'findings':[{'id':'A','kind':'fixed','evidence':False}]}]:
            with self.subTest(keys=list(fields)):
                self.assertEqual(self.check(2, **fields)['state'], 'INVALID')
        for raw in ['{','[]','{"status":"paused","status":"active"}', ' ' * 1048577]:
            self.assertEqual(self.invoke(raw,2)['state'], 'INVALID')

    def test_pending_job_does_not_reappear_as_next_dispatch(self):
        for state in ['queued', 'running', 'wait_timeout', 'unknown']:
            job = {'id':'J', 'state':state}
            self.assertIsNone(self.check(next_id='J', jobs=[job])['next_id'])
            result = self.check(prior_gaps=['J','B'], jobs=[job])
            self.assertEqual(result['next_id'], 'B')
            self.assertIn('J', result['recheck'])
