"""Read one small JSON handoff from stdin. No execution, scheduling or acceptance."""
import argparse
import json
import sys

LIMIT = 1024 * 1024
INACTIVE = {'paused', 'blocked', 'completed', 'cancelled', 'superseded'}
JOB_ACTIONS = {'queued': 'WAIT', 'running': 'WAIT', 'wait_timeout': 'CHECK_ORIGINAL',
               'unknown': 'CHECK_ORIGINAL', 'succeeded': 'VERIFY_RESULT',
               'failed': 'REVIEW_FAILURE', 'cancelled': 'REVIEW_FAILURE'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def label(value):
    require(isinstance(value, str) and value.strip() == value and 0 < len(value) <= 256
            and value.isprintable(), 'expected a short nonempty identifier')
    return value


def record(value, allowed):
    require(isinstance(value, dict) and value.keys() <= allowed, 'invalid record or unknown field')
    return value


def rows(data, key):
    values = data.get(key, [])
    require(isinstance(values, list), 'expected an array')
    return values


def review_gaps(data, pending_jobs):
    pending = [label(item) for item in rows(data, 'prior_gaps')]
    require(len(pending) == len(set(pending)), 'duplicate gap')
    prior = set(pending)
    fixed, seen = set(), set()
    added, verify, defer, risks = [], [], [], []
    for item in rows(data, 'findings'):
        record(item, {'id', 'kind', 'evidence'})
        key, kind = label(item['id']), item['kind']
        require(key not in seen, 'conflicting findings')
        seen.add(key)
        evidence = label(item['evidence']) if 'evidence' in item else None
        if kind == 'fixed':
            require(key in prior, 'unknown prior gap')
            if evidence:
                fixed.add(key)
        elif kind == 'risk':
            risks.append(key)
            if key not in prior:
                added.append(key)
        elif kind in ('regression', 'unmet'):
            if key not in prior:
                (added if evidence else verify).append(key)
        elif kind == 'optional':
            if key not in prior:
                defer.append(key)
        else:
            raise ValueError('unknown finding kind')
    remaining = [key for key in pending if key not in fixed] + added
    fallback = label(data['next_id']) if 'next_id' in data else None
    choices = risks + remaining + verify
    if fallback and fallback not in fixed and fallback not in defer:
        choices.append(fallback)
    next_id = next((key for key in choices if key not in pending_jobs), None)
    return dict(recheck=remaining, verify=verify, defer=defer, next_id=next_id)


def review_jobs(data):
    actions, seen = [], set()
    for job in rows(data, 'jobs'):
        record(job, {'id', 'state'})
        action = JOB_ACTIONS[job['state']]
        if 'id' not in job:
            actions.append({'action': 'CHECK_HOST'})
            continue
        key = label(job['id'])
        require(key not in seen, 'expected one latest observation per job')
        seen.add(key)
        actions.append({'id': key, 'action': action})
    return actions


def read_signature(step):
    record(step, {'kind', 'calls'})
    if step['kind'] in ('wait', 'write', 'unknown'):
        require('calls' not in step, 'a non-read boundary takes no calls')
        return None
    calls = rows(step, 'calls')
    require(step['kind'] == 'read' and calls, 'expected a nonempty read batch')
    parts = []
    for call in calls:
        record(call, {'tool', 'args', 'result'})
        label(call['tool'])
        label(call['result'])
        require(isinstance(call['args'], dict), 'expected a tool argument object')
        # Include each observation in the identity. Preserve arrays and repeated calls.
        parts.append(json.dumps(call, sort_keys=True, allow_nan=False, separators=(',', ':')))
    return sorted(parts)


def review(data, task, revision):
    record(data, {'task_id', 'revision', 'status', 'prior_gaps', 'findings', 'next_id', 'jobs', 'rounds'})
    if (label(data['task_id']), label(data['revision'])) != (label(task), label(revision)):
        return {'state': 'STALE'}
    if data['status'] in INACTIVE:
        return {'state': 'INACTIVE'}
    require(data['status'] == 'active', 'invalid status')
    previous, repeats = None, 0
    for step in rows(data, 'rounds'):
        current = read_signature(step)
        repeats = repeats + 1 if current is not None and current == previous else 0
        previous = current
    action = 'STOP_REPEAT' if repeats >= 3 else 'CHANGE_APPROACH' if repeats == 2 else 'NONE'
    jobs = review_jobs(data)
    pending = {j['id'] for j in jobs if j['action'] in ('WAIT', 'CHECK_ORIGINAL')}
    return dict(state='ADVISORY', **review_gaps(data, pending), jobs=jobs,
                repeats=repeats, read_action=action)


def unique_keys(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON field')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', required=True, help='current task ID from outside the handoff')
    parser.add_argument('--revision', required=True, help='current revision from outside the handoff')
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        require(len(raw) <= LIMIT, 'handoff too large')
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_keys)
        answer = review(data, args.task, args.revision)
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        print(json.dumps({'state': 'INVALID', 'reason': 'check handoff fields, IDs and size'}))
        return 2
    print(json.dumps(answer))
    return 0


if __name__ == '__main__':
    sys.exit(main())
