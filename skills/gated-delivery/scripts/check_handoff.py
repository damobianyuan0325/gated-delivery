"""Check concurrent claims or a trusted review/CI snapshot against local commits. Never merge."""
import argparse
import hashlib
import json
from pathlib import Path
import unicodedata

from delivery_common import json_bytes, need, unique_plan_fields
from review_changes import commit, git, scope


def fields(value, names):
    need(isinstance(value, dict) and value.keys() == set(names.split()),
         f'expected exactly these fields: {names}')


def label(value, name):
    need(isinstance(value, str) and value and value == value.strip() and value.isprintable(),
         f'invalid {name}')
    return unicodedata.normalize('NFC', value.casefold())


def add(seen, value, name):
    key = label(value, name)
    need(key not in seen, f'duplicate {name}: {value}')
    seen.add(key)


def claims(plan):
    fields(plan, 'target base lander tasks checks')
    label(plan['lander'], 'lander')
    tasks, authors, resources, checks = set(), set(), set(), set()
    paths = {}
    need(isinstance(plan['tasks'], list) and plan['tasks'], 'tasks required')
    for task in plan['tasks']:
        if isinstance(task, dict) and 'resources' not in task:
            task = dict(task, resources=[])
        fields(task, 'id owner paths resources')
        add(tasks, task['id'], 'task')
        authors.add(label(task['owner'], 'owner'))
        need(isinstance(task['paths'], list) and isinstance(task['resources'], list)
             and (task['paths'] or task['resources']), 'empty claim')
        for name in task['resources']:
            add(resources, name, 'resource')
        for path in task['paths']:
            parts = label(path, 'path').split('/')
            need(not any(c in path for c in '\\:*?[]') and
                 all(p and p not in ('.', '..', '.git') and not p.endswith((' ', '.')) for p in parts),
                 'use canonical relative paths')
            key = tuple(parts)
            need(key not in paths, f'overlapping path: {path}')
            paths[key] = path
    ordered = sorted(paths)
    for a, b in zip(ordered, ordered[1:]):
        need(a != b[:len(a)], f'overlapping paths: {paths[a]} and {paths[b]}')
    need(isinstance(plan['checks'], list) and plan['checks'], 'required checks missing')
    for name in plan['checks']:
        add(checks, name, 'check')
    return authors, set(paths.values())


def verify(proof, plan, authors, head, digest):
    fields(proof, 'plan_sha256 head lander review checks')
    need(proof['plan_sha256'] == digest, 'proof plan digest mismatch')
    need(proof['head'] == head, 'candidate changed')
    need(proof['lander'] == plan['lander'], 'lander mismatch')
    review = proof['review']
    fields(review, 'by head approved evidence')
    need(label(review['by'], 'reviewer') not in authors, 'independent reviewer required')
    need(review['head'] == head, 'stale review')
    need(review['approved'] is True, 'approval required')
    label(review['evidence'], 'review evidence')
    need(isinstance(proof['checks'], list), 'missing checks')
    seen = set()
    for check in proof['checks']:
        fields(check, 'id head passed executed evidence')
        add(seen, check['id'], 'check')
        need(check['head'] == head, 'stale check')
        need(check['passed'] is True, 'check must pass')
        need(type(check['executed']) is int and check['executed'] > 0, 'no check work executed')
        label(check['evidence'], 'check evidence')
    need({c['id'] for c in proof['checks']} == set(plan['checks']), 'required checks mismatch')


def check(args):
    raw = json_bytes(args.plan)
    digest = hashlib.sha256(raw).hexdigest()
    if args.proof:
        need(args.plan_sha256 == digest, 'original plan digest required')
    else:
        need(args.plan_sha256 is None, '--plan-sha256 requires --proof')
    plan = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_plan_fields)
    authors, paths = claims(plan)
    target = args.target
    need(target.startswith(('refs/heads/', 'refs/remotes/')) and plan['target'] == target,
         'supply the planned target branch as a full ref')
    git(args.repo, 'check-ref-format', target)
    base = git(args.repo, 'show-ref', '--verify', '--hash', target).decode('ascii').strip()
    need(plan['base'] == base, 'target base changed, review the combined revision again')
    result = dict(state='claims_checked', plan_sha256=digest, base=base, lander=plan['lander'])
    if args.proof:
        proof = json.loads(json_bytes(args.proof).decode('utf-8'), object_pairs_hook=unique_plan_fields)
        head = commit(args.repo, 'HEAD', 'candidate')
        verify(proof, plan, authors, head, digest)
        need(git(args.repo, 'merge-base', base, head).decode('ascii').strip() == base,
             'target must be an ancestor of the combined candidate')
        files = scope(args.repo, 'release', base, head)['files']
        need(files, 'empty candidate')
        for path in files:
            # Detect claim aliases conservatively, but require exact Git spelling for coverage.
            need(any(path == p or path.startswith(p + '/') for p in paths), f'unclaimed path: {path!r}')
        need(commit(args.repo, target, 'target') == base and commit(args.repo, 'HEAD', 'candidate') == head,
             'refs changed during check')
        result.update(state='handoff_checked', head=head, files=files)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--target', required=True, help='full local branch or remote-tracking ref')
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--proof', type=Path, help='review and CI snapshot for the combined HEAD')
    parser.add_argument('--plan-sha256', help='digest saved independently at claim time')
    try:
        print(json.dumps(check(parser.parse_args())))
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
