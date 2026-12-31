"""Run one explicitly supplied check; preserve failures and compare final source bytes."""
from pathlib import Path
import argparse, datetime, json, os, selectors, shutil, signal, subprocess, sys, time, uuid
from delivery_common import check_evidence_dirs, load_plan, path_in, snapshot, digest, json_new, test_counts

OUTPUT_FILE_LIMIT = 1024**2
READ_CHUNK = 64 * 1024
POLL_INTERVAL = .03
TERMINATION_GRACE = 2


def signal_group(process, sig):
    try:
        os.killpg(process.pid, sig)
        return True
    except ProcessLookupError:
        return False


def drain_ready(selector, captured, timeout):
    if not selector.get_map():
        time.sleep(timeout)
        return False
    limit_hit = False
    for key, _ in selector.select(timeout):
        chunk = os.read(key.fd, READ_CHUNK)
        if not chunk:
            selector.unregister(key.fileobj)
            continue
        sink = key.data
        kept = chunk[:OUTPUT_FILE_LIMIT - captured[sink]]
        if kept:
            sink.write(kept)
            captured[sink] += len(kept)
        if captured[sink] >= OUTPUT_FILE_LIMIT:
            limit_hit = True
    return limit_hit


def stop_group(process, selector=None, captured=None):
    signal_group(process, signal.SIGTERM)
    deadline = time.monotonic() + TERMINATION_GRACE
    while process.poll() is None or signal_group(process, 0):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            signal_group(process, signal.SIGKILL)
            break
        pause = min(POLL_INTERVAL, remaining)
        if selector is None:
            time.sleep(pause)
        else:
            drain_ready(selector, captured, pause)

    try:
        process.wait(timeout=TERMINATION_GRACE)
    except subprocess.TimeoutExpired:
        # Keep a failed receipt even if the OS cannot yet reap a killed child.
        pass

    # Retain buffered output without waiting for an escaped process to close a pipe.
    if selector is not None:
        deadline = time.monotonic() + POLL_INTERVAL
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            drain_ready(selector, captured, remaining)


def run_process(command, root, stdout, stderr, deadline):
    with selectors.DefaultSelector() as selector:
        process = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        captured = {stdout: 0, stderr: 0}
        group_owned = True
        reason = None
        try:
            selector.register(process.stdout, selectors.EVENT_READ, stdout)
            selector.register(process.stderr, selectors.EVENT_READ, stderr)
            while True:
                if group_owned and process.poll() is not None:
                    # Once the group is gone, do not probe or signal a potentially reused ID.
                    group_owned = signal_group(process, 0)
                    if group_owned:
                        reason = 'check_left_process_group_running'
                        break
                if not group_owned and not selector.get_map():
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    reason = 'check_timeout'
                    break
                if drain_ready(selector, captured, min(POLL_INTERVAL, remaining)):
                    reason = 'check_output_limit'
                    break
            if reason is not None and group_owned:
                stop_group(process, selector, captured)
        except OSError as error:
            if group_owned:
                stop_group(process)
            reason = f'check_capture_error: {error}'
        except BaseException:
            if group_owned:
                stop_group(process)
            raise
        finally:
            process.stdout.close()
            process.stderr.close()
        return process.returncode, reason


def publish_latest(base, runs, folder, pointer):
    import fcntl

    directory = os.open(runs, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        # Run creation and receipts remain concurrent. Only pointer publication is serialized.
        fcntl.flock(directory, fcntl.LOCK_EX)
        if any(run.name > folder.name for run in runs.iterdir()):
            return
        temporary = base / ('.latest-' + uuid.uuid4().hex + '.json')
        json_new(temporary, pointer)
        os.replace(temporary, base / 'latest.json')
    finally:
        os.close(directory)


def _run_with_pointer(root, planfile, check_id, command):
    root = Path(root).resolve(strict=True)
    plan, plan_sha = load_plan(root, planfile, running=check_id)
    check = next(x for x in plan['checks'] if x['id'] == check_id)
    if command != check['command']: raise ValueError('explicit argv does not match plan; no command executed')
    if os.name != 'posix': raise ValueError('this bounded runner currently requires POSIX process groups; use native checks on other systems')
    base = path_in(root, check['evidence'])
    base.mkdir(parents=True, exist_ok=True)
    if len(plan['checks']) > 1:
        # Previously absent aliases become observable before any run is reserved.
        check_evidence_dirs(root, plan, check_id)
    runs = path_in(root, check['evidence'] + '/runs'); runs.mkdir(exist_ok=True)
    folder = path_in(root, str(runs.relative_to(root) / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex[:8])))
    folder.mkdir(exist_ok=False)
    before = snapshot(root, plan['source_files']); oracle = snapshot(root, plan.get('oracle_files', []))
    # Start the elapsed timer first so a scheduling pause between clock reads
    # cannot move the estimated end of a failure earlier than it was.
    began = time.monotonic()
    start = datetime.datetime.now(datetime.timezone.utc).isoformat()
    stdout = folder / 'stdout.txt'; stderr = folder / 'stderr.txt'
    report_source = path_in(root, check['report']['path']) if check.get('report', {}).get('format') == 'junit' else None
    report_before = report_source.stat() if report_source is not None and report_source.exists() else None
    with stdout.open('xb') as out, stderr.open('xb') as err:
        code, reason = run_process(command, root, out, err, began + check['timeout_seconds'])
    after = snapshot(root, plan['source_files'])
    counts = None
    archived_report = None
    try:
        if report_source is not None:
            report_source = path_in(root, check['report']['path'], exists=True)
            after_report = report_source.stat()
            if report_before and (after_report.st_ino, after_report.st_mtime_ns, after_report.st_ctime_ns) == (report_before.st_ino, report_before.st_mtime_ns, report_before.st_ctime_ns):
                raise ValueError('JUnit report was not produced by this check')
            if after_report.st_size > 5 * 1024**2: raise ValueError('JUnit report too large')
            archived_report = folder / 'junit.xml'; shutil.copyfile(report_source, archived_report)
        counts = test_counts(check, root, stdout, stderr, archived_report)
    except (ValueError, OSError, KeyError, TypeError) as e: reason = reason or 'invalid_test_report: ' + str(e)
    if before != after: reason = reason or 'source_changed_during_check'
    if counts and (not counts['tests'] or any(counts[k] for k in ('failures', 'errors', 'skipped', 'xfail'))):
        reason = reason or 'test_counts_not_clean'
    r = {'schema_version': 1, 'task_id': plan['task_id'], 'check_id': check_id, 'plan_sha256': plan_sha,
         'command': command, 'kind': check['kind'], 'level': check['level'], 'started_at': start,
         'duration_seconds': round(time.monotonic() - began, 6), 'returncode': code,
         'state': 'passed' if code == 0 and not reason else 'failed', 'stop_reason': reason,
         'source_before': before, 'source_after': after, 'oracle_snapshot': oracle, 'counts': counts}
    if archived_report is not None:
        r['report'] = {'path': str(archived_report.relative_to(root)), 'bytes': archived_report.stat().st_size, 'sha256': digest(archived_report)}
    for key, file in [('stdout', stdout), ('stderr', stderr)]:
        r[key] = {'path': str(file.relative_to(root)), 'bytes': file.stat().st_size, 'sha256': digest(file)}
    receipt = folder / 'receipt.json'; json_new(receipt, r)
    pointer = {'receipt': str(receipt.relative_to(root)), 'sha256': digest(receipt)}
    publish_latest(base, runs, folder, pointer)
    # A concurrent attempt may own latest.json. Keep this run's pointer.
    return r, pointer


def run(root, planfile, check_id, command):
    receipt, _ = _run_with_pointer(root, planfile, check_id, command)
    return receipt


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument('--root', type=Path, required=True); ap.add_argument('--plan', required=True); ap.add_argument('--check', required=True); ap.add_argument('command', nargs=argparse.REMAINDER); a = ap.parse_args()
    try:
        cmd = a.command[1:] if a.command[:1] == ['--'] else a.command
        r, attempt = _run_with_pointer(a.root, a.plan, a.check, cmd)
        summary = {k: r[k] for k in ('check_id', 'state', 'returncode', 'duration_seconds', 'counts', 'stop_reason')}
        if r['state'] == 'failed':
            summary['failed_attempt'] = attempt
        print(json.dumps(summary, ensure_ascii=False))
        sys.exit(0 if r['state'] == 'passed' else 1)
    except (TypeError, RecursionError):
        print(json.dumps({'state': 'REJECTED', 'reason': 'invalid plan structure'}))
        sys.exit(2)
    except (ValueError, OSError, KeyError, StopIteration) as e:
        print(json.dumps({'state': 'REJECTED', 'reason': str(e)}, ensure_ascii=False)); sys.exit(2)
