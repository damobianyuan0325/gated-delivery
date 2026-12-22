import importlib.util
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
sys.path.insert(0, str(SCRIPTS))
from delivery_common import evaluate, json_read, load_plan, digest
from run_check import run

@unittest.skipUnless(os.name == 'posix', 'runner process groups require POSIX')
class EvidenceGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'app.py').write_text('def answer(): return 0\n')
        (self.root / 'test_app.py').write_text('import unittest\nfrom app import answer\nclass Contract(unittest.TestCase):\n def test_answer(self): self.assertEqual(answer(), 7)\n')
        self.plan = {'schema_version': 1, 'task_id': 'answer-contract', 'source_files': ['app.py', 'test_app.py'],
                     'oracle_files': ['test_app.py'], 'criteria': [{'id': 'A1', 'description': 'answer is7', 'kind': 'positive', 'level': 'unit', 'requires_red': True, 'test_ids': ['T1']}],
                     'checks': [{'id': 'T1', 'kind': 'test', 'level': 'unit', 'command': [sys.executable, '-B', '-m', 'unittest', 'test_app', '-v'], 'timeout_seconds': 5, 'evidence': 'evidence/T1', 'report': {'format': 'unittest'}}]}
        self.save()

    def save(self):
        (self.root / 'plan.json').write_text(json.dumps(self.plan))

    def execute(self):
        return run(self.root, 'plan.json', 'T1', self.plan['checks'][0]['command'])

    def green(self):
        self.execute()
        (self.root / 'app.py').write_text('def answer(): return 7\n')
        return self.execute()

    def python_check(self, body, **settings):
        self.plan['criteria'][0]['requires_red'] = False
        command = [sys.executable, '-B', '-c', textwrap.dedent(body)]
        self.plan['checks'][0].update(dict(kind='command', command=command) | settings)
        self.save()
        return command

    def assert_failed_receipt(self, result, reason):
        self.assertEqual(result['state'], 'failed')
        self.assertIn(reason, result['stop_reason'])
        pointer = json_read(self.root / 'evidence/T1/latest.json')
        receipt = self.root / pointer['receipt']
        self.assertEqual(digest(receipt), pointer['sha256'])
        self.assertEqual(json_read(receipt), result)
        self.assertEqual(result['schema_version'], 1)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_actual_assertion_red_then_green_and_frozen_history(self):
        first = self.execute()
        self.assertEqual((first['returncode'], first['counts']['failures']), (1, 1))
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')
        (self.root / 'app.py').write_text('def answer(): return 7\n')
        last = self.execute()
        self.assertEqual(last['state'], 'passed')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')
        self.assertEqual(len(list((self.root / 'evidence/T1/runs').glob('*/receipt.json'))), 2)

    def test_changed_oracle_cannot_replace_original_red(self):
        self.execute()
        p = self.root / 'test_app.py'
        p.write_text(p.read_text().replace('answer(), 7', 'answer(), 0'))
        self.assertEqual(self.execute()['state'], 'passed')
        result = evaluate(self.root, 'plan.json')
        self.assertEqual(result['state'], 'REJECTED')
        self.assertTrue(any('oracle' in x for x in result['problems']))

    def test_source_change_after_green_is_stale(self):
        self.green()
        (self.root / 'app.py').write_text('def answer(): return 9\n')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_raw_output_tamper_is_rejected(self):
        result = self.green()
        (self.root / result['stderr']['path']).write_text('Ran1test OK fabricated\n')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_forged_counter_cannot_override_original_output(self):
        self.green()
        pointer_file = self.root / 'evidence/T1/latest.json'
        pointer = json_read(pointer_file)
        receipt_file = self.root / pointer['receipt']
        receipt = json_read(receipt_file)
        receipt['counts']['tests'] = 999
        receipt_file.write_text(json.dumps(receipt))
        pointer['sha256'] = digest(receipt_file)
        pointer_file.write_text(json.dumps(pointer))
        result = evaluate(self.root, 'plan.json')
        self.assertEqual(result['state'], 'REJECTED')
        self.assertTrue(any('counts differ' in x for x in result['problems']))

    def test_zero_methods_and_skips_do_not_pass(self):
        self.plan['criteria'][0]['requires_red'] = False
        self.save()
        (self.root / 'test_app.py').write_text('import unittest\n')
        self.assertEqual(self.execute()['state'], 'failed')
        (self.root / 'test_app.py').write_text('import unittest\nclass Empty(unittest.TestCase):\n @unittest.skip("not accepted")\n def test_it(self): pass\n')
        self.assertEqual(self.execute()['counts']['skipped'], 1)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_explicit_command_mismatch_does_not_execute(self):
        with self.assertRaises(ValueError): run(self.root, 'plan.json', 'T1', [sys.executable, '-c', 'raise SystemExit(0)'])
        self.assertFalse((self.root / 'evidence').exists())

    def test_required_checks_cannot_share_a_receipt_directory(self):
        command = self.python_check("from pathlib import Path; Path('executed').touch()")
        second = dict(self.plan['checks'][0], id='T2')
        self.plan['checks'].append(second)
        for other, required, referenced in [('evidence/T1', True, False),
                                            ('./evidence//T1/.', False, True)]:
            with self.subTest(evidence=other):
                second.update(evidence=other, required=required)
                self.plan['criteria'][0]['test_ids'] = ['T1', 'T2'] if referenced else ['T1']
                self.save()
                with self.assertRaisesRegex(ValueError, 'T1 and T2.*evidence'):
                    self.execute()
                self.assertFalse((self.root / 'executed').exists())
                self.assertFalse((self.root / 'evidence').exists())

        second['evidence'] = 'other/T1'
        self.save()
        self.assertEqual(self.execute()['state'], 'passed')
        self.assertEqual(run(self.root, 'plan.json', 'T2', command)['state'], 'passed')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')

    def test_evidence_alias_follows_the_volume_before_and_after_creation(self):
        probe = self.root / 'CaseProbe'
        probe.touch()
        insensitive = (self.root / 'caseprobe').exists()
        command = self.python_check("from pathlib import Path; Path('executed').touch()")
        self.plan['checks'].append(dict(self.plan['checks'][0], id='T2', evidence='Evidence/t1'))
        self.save()
        pointer = self.root / 'evidence/T1/latest.json'
        if not insensitive:
            self.assertEqual(self.execute()['state'], 'passed')
            self.assertEqual(run(self.root, 'plan.json', 'T2', command)['state'], 'passed')
            self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')
            return
        for present in (False, True):
            with self.subTest(present=present):
                if present:
                    pointer.parent.mkdir(parents=True, exist_ok=True)
                    pointer.write_bytes(b'{"original":true}')
                with self.assertRaisesRegex(ValueError, 'T1 and T2.*evidence'):
                    self.execute()
                self.assertFalse((self.root / 'executed').exists())
                self.assertFalse((pointer.parent / 'runs').exists())
                if present:
                    self.assertEqual(pointer.read_bytes(), b'{"original":true}')

    def test_unreferenced_optional_check_does_not_invalidate_required_receipt(self):
        command = self.python_check('pass')
        self.plan['checks'].append(dict(self.plan['checks'][0], id='T2', required=False))
        self.save()
        self.assertEqual(self.execute()['state'], 'passed')
        pointer = self.root / 'evidence/T1/latest.json'
        original = pointer.read_bytes()
        with self.assertRaisesRegex(ValueError, 'T1 and T2.*evidence'):
            run(self.root, 'plan.json', 'T2', command)
        self.assertEqual(pointer.read_bytes(), original)
        self.assertEqual(len(list((pointer.parent / 'runs').iterdir())), 1)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')

    def test_missing_or_lower_evidence_cannot_cover_ui(self):
        self.plan['criteria'][0]['level'] = 'ui'; self.save()
        with self.assertRaises(ValueError): load_plan(self.root, 'plan.json')

    def test_side_effects_need_a_real_negative_contract(self):
        self.plan.update(side_effecting=True, authorized_actions=['local preview'], protected=['no send'], stop_conditions=['missing auth'])
        self.save()
        with self.assertRaises(ValueError): load_plan(self.root, 'plan.json')
        self.plan['criteria'].append({'id': 'A2', 'description': 'no send', 'kind': 'negative', 'level': 'unit', 'test_ids': ['T1']}); self.save()
        self.assertEqual(load_plan(self.root, 'plan.json')[0]['task_id'], 'answer-contract')

    def test_path_and_symlink_escape_refused_before_exec(self):
        self.plan['checks'][0]['evidence'] = '../outside'; self.save()
        with self.assertRaises(ValueError): self.execute()
        self.plan['checks'][0]['evidence'] = 'escape/T1'; self.save()
        (self.root / 'escape').symlink_to(self.root.parent, target_is_directory=True)
        with self.assertRaises(ValueError): self.execute()

    def test_newer_failure_is_not_hidden_by_previous_success(self):
        self.green()
        (self.root / 'app.py').write_text('def answer(): return 0\n')
        self.execute()
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_rolling_latest_back_to_old_success_is_rejected(self):
        self.plan['criteria'][0]['requires_red'] = False
        self.plan['checks'][0].update(kind='command', command=[sys.executable, '-c', 'from pathlib import Path; raise SystemExit(int(Path("fail.flag").exists()))'])
        self.save(); self.execute()
        pointer = self.root / 'evidence/T1/latest.json'
        old = pointer.read_bytes()
        (self.root / 'fail.flag').touch()
        self.assertEqual(self.execute()['state'], 'failed')
        pointer.write_bytes(old)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_unfinished_new_run_blocks_old_success(self):
        self.green()
        (self.root / 'evidence/T1/runs/99991231T235959999999Z-00000000').mkdir()
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_newer_attempt_stays_latest_when_older_attempt_finishes_last(self):
        for newer_exit in (0, 1):
            with self.subTest(newer_exit=newer_exit):
                started = f'first-started-{newer_exit}'
                release = f'finish-first-{newer_exit}'
                evidence = f'evidence/overlap-{newer_exit}'
                command = self.python_check(f"""
                    from pathlib import Path
                    import time

                    try:
                        Path({started!r}).touch(exist_ok=False)
                    except FileExistsError:
                        raise SystemExit({newer_exit})
                    deadline = time.monotonic() + 6
                    while not Path({release!r}).exists():
                        assert time.monotonic() < deadline
                        time.sleep(.01)
                """, evidence=evidence, timeout_seconds=8)
                argv = [sys.executable, '-B', str(SCRIPTS / 'run_check.py'),
                        '--root', str(self.root), '--plan', 'plan.json', '--check', 'T1', '--', *command]
                older = subprocess.Popen(argv, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    deadline = time.monotonic() + 4
                    while not (self.root / started).exists() and older.poll() is None and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertTrue((self.root / started).exists())
                    self.assertEqual(self.execute()['returncode'], newer_exit)
                    pointer_path = self.root / evidence / 'latest.json'
                    newer_pointer = json_read(pointer_path)
                    newer_receipt = self.root / newer_pointer['receipt']
                finally:
                    (self.root / release).touch()
                    older_out, older_err = older.communicate(timeout=10)
                self.assertEqual(older.returncode, 0, (older_out, older_err))
                self.assertEqual(len(list((self.root / evidence / 'runs').glob('*/receipt.json'))), 2)
                self.assertEqual(json_read(pointer_path), newer_pointer)
                self.assertEqual(digest(newer_receipt), newer_pointer['sha256'])
                gate = evaluate(self.root, 'plan.json')
                self.assertEqual(gate['state'], 'REJECTED' if newer_exit else 'PASSED')
                if newer_exit:
                    self.assertEqual(gate['problems'], ['T1: check did not pass'])

    def test_fast_output_is_bounded_and_cannot_pass(self):
        self.plan['criteria'][0]['requires_red'] = False
        self.plan['checks'][0].update(kind='command', command=[sys.executable, '-c', 'import os; os.write(1, b"x" * (3 * 1024**2))'])
        self.save(); result = self.execute()
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['stop_reason'], 'check_output_limit')
        self.assertLessEqual(result['stdout']['bytes'], 1024**2)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_short_logs_allow_sqlite_wal_larger_than_log_limit(self):
        command = self.python_check("""
            from pathlib import Path
            import sqlite3

            connection = sqlite3.connect('counter.sqlite3')
            try:
                connection.execute('PRAGMA page_size=4096')
                assert connection.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
                assert connection.execute('PRAGMA wal_autocheckpoint=1000').fetchone() == (1000,)
                connection.execute('CREATE TABLE counter (value INTEGER)')
                with connection:
                    connection.execute('INSERT INTO counter VALUES (0)')
                for value in range(1, 401):
                    with connection:
                        connection.execute('UPDATE counter SET value=?', (value,))
                assert connection.execute('SELECT value FROM counter').fetchone() == (400,)
                assert Path('counter.sqlite3-wal').stat().st_size > 1024**2
                print('committed 400 updates')
            finally:
                connection.close()
        """)
        direct = subprocess.run(command, cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        (self.root / 'counter.sqlite3').unlink()
        result = self.execute()
        self.assertEqual(result['state'], 'passed')
        self.assertEqual((self.root / result['stdout']['path']).read_bytes(), direct.stdout)
        self.assertEqual((self.root / result['stderr']['path']).read_bytes(), direct.stderr)
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')

    def test_concurrent_output_below_per_stream_limits_is_preserved(self):
        self.python_check("""
            import sys
            from threading import Thread

            def write(stream, value):
                stream.write(value * (1024**2 - 1))
                stream.flush()

            workers = [
                Thread(target=write, args=(sys.stdout.buffer, b'o')),
                Thread(target=write, args=(sys.stderr.buffer, b'e')),
            ]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
        """)
        result = self.execute()
        self.assertEqual(result['state'], 'passed')
        for key, byte in (('stdout', b'o'), ('stderr', b'e')):
            stream = self.root / result[key]['path']
            self.assertEqual(stream.read_bytes(), byte * (1024**2 - 1))
            self.assertEqual(result[key]['sha256'], digest(stream))

    def test_exactly_one_mib_still_fails_on_each_stream(self):
        for key in ('stdout', 'stderr'):
            with self.subTest(stream=key):
                self.python_check(f"import sys; sys.{key}.buffer.write(b'x' * 1024**2)")
                result = self.execute()
                self.assert_failed_receipt(result, 'check_output_limit')
                self.assertEqual(result[key]['bytes'], 1024**2)
                self.assertEqual((self.root / result[key]['path']).read_bytes(), b'x' * 1024**2)

    def test_runs_symlink_is_rejected_without_external_write(self):
        with tempfile.TemporaryDirectory() as other:
            (self.root / 'evidence/T1').mkdir(parents=True)
            (self.root / 'evidence/T1/runs').symlink_to(Path(other), target_is_directory=True)
            with self.assertRaises(ValueError): self.execute()
            self.assertEqual(list(Path(other).iterdir()), [])

    def test_junit_link_created_by_command_is_not_archived(self):
        self.plan['criteria'][0]['requires_red'] = False
        (self.root / 'existing.xml').write_text('<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="old"/></testsuite></testsuites>')
        self.plan['checks'][0].update(command=[sys.executable, '-c', 'from pathlib import Path; Path("results.xml").symlink_to("existing.xml")'], report={'format': 'junit', 'path': 'results.xml'})
        self.save(); result = self.execute()
        self.assertEqual(result['state'], 'failed')
        self.assertIn('symlink', result['stop_reason'])
        self.assertNotIn('report', result)
        self.assertEqual(list((self.root / 'evidence/T1/runs').glob('*/junit.xml')), [])

    def test_timeout_is_a_failed_local_check_not_product_sla(self):
        self.plan['criteria'][0]['requires_red'] = False
        self.plan['checks'][0].update(kind='command', command=[sys.executable, '-c', 'import time; time.sleep(4)'], timeout_seconds=1)
        self.save(); result = self.execute()
        self.assertEqual(result['stop_reason'], 'check_timeout')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'REJECTED')

    def test_same_group_child_ignoring_term_is_stopped_before_receipt(self):
        child = textwrap.dedent("""
            from pathlib import Path
            import signal
            import time

            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            Path('child-ready').touch()
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and not Path('clean-up').exists():
                if Path('probe-after-receipt').exists():
                    Path('child-survived').touch()
                    break
                time.sleep(.01)
        """)
        for leader_times_out in (False, True):
            with self.subTest(leader_times_out=leader_times_out):
                for signal_file in ('child-ready', 'clean-up', 'probe-after-receipt', 'child-survived'):
                    (self.root / signal_file).unlink(missing_ok=True)
                self.python_check(f"""
                    from pathlib import Path
                    import subprocess
                    import sys
                    import time

                    stream = None if {leader_times_out!r} else subprocess.DEVNULL
                    subprocess.Popen([sys.executable, '-B', '-c', {child!r}],
                                     stdout=stream, stderr=stream)
                    deadline = time.monotonic() + 2
                    while not Path('child-ready').exists():
                        assert time.monotonic() < deadline
                        time.sleep(.01)
                    if {leader_times_out!r}:
                        time.sleep(5)
                """, timeout_seconds=3 if leader_times_out else 5)
                try:
                    result = self.execute()
                    self.assertTrue((self.root / 'child-ready').is_file())
                    reason = 'check_timeout' if leader_times_out else 'check_left_process_group_running'
                    self.assert_failed_receipt(result, reason)
                    if not leader_times_out:
                        self.assertEqual(result['returncode'], 0)
                    (self.root / 'probe-after-receipt').touch()
                    deadline = time.monotonic() + .4
                    while not (self.root / 'child-survived').exists() and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertFalse((self.root / 'child-survived').exists(),
                                     'same-group child still able to write after the receipt')
                finally:
                    (self.root / 'clean-up').touch()

    def test_large_junit_uses_its_own_five_mib_limit(self):
        for report_bytes in (1_200_000, 5 * 1024**2 + 1):
            with self.subTest(report_bytes=report_bytes):
                self.python_check(f"""
                    from pathlib import Path

                    start = '<testsuite tests="1"><testcase name="one"/><system-out>'
                    end = '</system-out></testsuite>'
                    body = 'x' * ({report_bytes} - len(start) - len(end))
                    Path('results.xml').write_text(start + body + end)
                """, kind='test', report={'format': 'junit', 'path': 'results.xml'})
                result = self.execute()
                self.assertEqual((self.root / 'results.xml').stat().st_size, report_bytes)
                self.assertEqual(result['returncode'], 0)
                if report_bytes <= 5 * 1024**2:
                    self.assertEqual(result['state'], 'passed')
                    self.assertEqual(result['counts']['tests'], 1)
                    self.assertEqual(result['report']['bytes'], report_bytes)
                    self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')
                else:
                    self.assert_failed_receipt(result, 'JUnit report too large')
                    self.assertNotIn('report', result)

    def test_malformed_junit_produces_a_failed_receipt(self):
        self.python_check("from pathlib import Path; Path('results.xml').write_text('<testsuite>')",
                          kind='test', report={'format': 'junit', 'path': 'results.xml'})
        result = self.execute()
        self.assertEqual(result['returncode'], 0)
        self.assert_failed_receipt(result, 'invalid_test_report')

    def test_unknown_junit_encoding_preserves_the_failed_receipt(self):
        xml = '<?xml version="1.0" encoding="unknown-encoding"?><testsuite tests="1"><testcase/></testsuite>'
        self.python_check(f"from pathlib import Path; Path('results.xml').write_text({xml!r})",
                          kind='test', report={'format': 'junit', 'path': 'results.xml'})
        result = self.execute()
        self.assertEqual(result['returncode'], 0)
        self.assert_failed_receipt(result, 'invalid_test_report')
        self.assertEqual((self.root / result['report']['path']).read_text(), xml)

    def test_junit_is_archived_and_old_report_is_not_reused(self):
        self.plan['criteria'][0]['requires_red'] = False
        xml = '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="real"/></testsuite></testsuites>'
        self.plan['checks'][0].update(command=[sys.executable, '-c', 'from pathlib import Path; Path("results.xml").write_text(' + repr(xml) + ')'], report={'format': 'junit', 'path': 'results.xml'})
        self.save(); result = self.execute()
        self.assertEqual(result['state'], 'passed')
        (self.root / 'results.xml').write_text('later mutable report')
        self.assertEqual(evaluate(self.root, 'plan.json')['state'], 'PASSED')
        self.assertTrue((self.root / result['report']['path']).exists())
        self.plan['checks'][0]['command'] = [sys.executable, '-c', 'pass']; self.save()
        self.assertEqual(self.execute()['state'], 'failed')

if __name__ == '__main__': unittest.main()
