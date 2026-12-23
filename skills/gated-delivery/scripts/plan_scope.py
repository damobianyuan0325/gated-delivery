"""Compare v1 plan obligations without executing commands or echoing their contents."""
from delivery_common import evaluate_plan, load_plan, need, path_in, required_check_ids


def compare_scope(original, current):
    """Return review reasons for two validated plans. Order is significant in argv."""
    def guard(plan, name):
        values = plan.get(name, [])
        if isinstance(values, str):
            values = [values]
        need(isinstance(values, list) and all(isinstance(x, str) and x.strip() for x in values),
             'invalid action or protection')
        return set(values)

    changes = []
    if original['task_id'] != current['task_id']:
        changes.append('task_id changed')
    for key in ('source_files', 'oracle_files'):
        if set(original.get(key, [])) - set(current.get(key, [])):
            changes.append(f'{key} removed')
    need(all(type(p.get('side_effecting', False)) is bool for p in (original, current)), 'invalid side_effecting')
    if original.get('side_effecting', False) != current.get('side_effecting', False):
        changes.append('side_effecting changed')
    for key in ('authorized_actions', 'protected', 'stop_conditions'):
        if guard(original, key) != guard(current, key):
            changes.append(f'{key} changed')

    def obligations(plan):
        required = required_check_ids(plan)
        criteria = {
            a['id']: dict(kind=a['kind'], level=a['level'], description=a.get('description'),
                          test_ids=set(a['test_ids']), requires_red=a.get('requires_red', False),
                          red_case=a.get('red_case'))
            for a in plan['criteria'] if a.get('required', True)
        }
        checks = {
            c['id']: dict(kind=c['kind'], level=c['level'], command=c['command'], report=c.get('report'))
            for c in plan['checks'] if c['id'] in required
        }
        return {'criteria': criteria, 'checks': checks}

    before, after = obligations(original), obligations(current)
    for group in before:
        old, new = before[group], after[group]
        declared = {item['id'] for item in current[group]}
        for key in sorted(old.keys() - new.keys()):
            reason = 'no longer required' if key in declared else 'removed'
            changes.append(f'{group} {key} {reason}')
        for key in sorted(new.keys() - old.keys()):
            changes.append(f'{group} {key} newly required')
        for key in sorted(new.keys() & old.keys()):
            fields = [k for k in old[key] if old[key][k] != new[key][k]]
            if fields:
                changes.append(f'{group} {key} changed {", ".join(fields)}')
    return changes


def evaluate_with_baseline(root, filename, baseline, expected_sha=None):
    """Require a distinct, readable baseline and keep the ordinary receipt gate."""
    def reject(reason):
        return {'state': 'REJECTED', 'problems': [reason],
                'scope': {'state': 'INVALID', 'changes': [], 'baseline_sha256': None}}

    if baseline is None:
        return reject('--baseline-sha256 requires --baseline')
    try:
        if path_in(root, baseline, exists=True).samefile(path_in(root, filename, exists=True)):
            return reject('baseline must be independent of the current plan')
        original, sha = load_plan(root, baseline)
        if expected_sha is not None and sha != expected_sha.lower():
            return reject('baseline SHA-256 mismatch')
        current, plan_sha = load_plan(root, filename)
        changes = compare_scope(original, current)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError):
        return reject('cannot compare scope: missing or invalid baseline or current plan')

    result = evaluate_plan(root, current, plan_sha)
    result['scope'] = {'state': 'REVIEW_REQUIRED' if changes else 'MATCHED',
                       'baseline_sha256': sha, 'changes': changes}
    if changes:
        result['state'] = 'REJECTED'
        result['problems'].append('scope changed: review scope.changes against the original requirements')
    return result
