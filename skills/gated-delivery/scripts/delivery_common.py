"""Local evidence integrity checks, not a business oracle or authorization engine."""
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import hashlib
import json
import re
import xml.etree.ElementTree as ET

LEVELS = {'unit', 'integration', 'ui', 'production'}

def need(value, message):
    if not value:
        raise ValueError(message)

def path_in(root, name, *, exists=False):
    need(isinstance(name, str) and name, 'relative path required')
    p = Path(name)
    need(not p.is_absolute() and '..' not in p.parts, 'relative path required')
    root = Path(root).resolve(strict=True)
    current = root
    for part in p.parts:
        current = current / part
        need(not current.is_symlink(), 'symlink is outside this evidence contract')
    need(current.resolve().is_relative_to(root), 'path escapes project root')
    if exists:
        need(current.is_file(), 'required file absent: ' + name)
    return current

def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def json_bytes(path):
    with Path(path).open('rb') as f:
        raw = f.read(1024 * 1024 + 1)
    need(len(raw) <= 1024 * 1024, 'JSON metadata exceeds1MiB')
    return raw

def json_read(path):
    return json.loads(json_bytes(path).decode('utf-8'))

def json_new(path, value):
    with Path(path).open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write('\n')

def snapshot(root, names):
    result = {}
    for name in names:
        p = path_in(root, name)
        need(not p.exists() or p.is_file(), 'source must be a file')
        result[name] = {'exists': p.exists(), 'sha256': digest(p) if p.exists() else None,
                        'bytes': p.stat().st_size if p.exists() else None}
    return result

def required_check_ids(plan):
    required = {t for a in plan['criteria'] if a.get('required', True) for t in a['test_ids']}
    return required | {x['id'] for x in plan['checks'] if x.get('required', True)}

def check_evidence_dirs(root, plan, running=None):
    # Each active check needs its own latest.json. Let the filesystem decide
    # whether two spellings refer to one directory, including on mixed mounts.
    required = required_check_ids(plan)
    owners = {}
    for check in plan['checks']:
        directory = path_in(root, check['evidence'])
        check_id = check['id']
        if check_id not in required and check_id != running:
            continue
        keys = [directory]
        try:
            info = directory.stat()
        except FileNotFoundError:
            pass
        else:
            keys.append((info.st_dev, info.st_ino))
        for key in keys:
            if key in owners:
                raise ValueError(f'{owners[key]} and {check_id} need separate evidence directories')
            owners[key] = check_id

def unique_plan_fields(pairs):
    fields = dict(pairs)
    need(len(fields) == len(pairs), 'duplicate JSON key in plan')
    return fields

def load_plan(root, filename, *, running=None):
    # Parse and bind the very same bytes even if the file is replaced mid-read.
    raw = json_bytes(path_in(root, filename, exists=True))
    v = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_plan_fields)
    need(isinstance(v, dict) and type(v.get('schema_version')) is int and v['schema_version'] == 1
         and isinstance(v.get('task_id'), str) and v['task_id'].strip(), 'plan identity required')
    files = v.get('source_files')
    need(isinstance(files, list) and files and all(isinstance(x, str) for x in files)
         and len(files) == len(set(files)), 'explicit unique source_files required')
    for name in files: path_in(root, name)
    oracle = v.get('oracle_files', [])
    need(isinstance(oracle, list) and all(isinstance(x, str) for x in oracle)
         and set(oracle) <= set(files), 'oracle_files must be included in source_files')
    criteria = v.get('criteria', [])
    checks = v.get('checks', [])
    need(criteria and checks, 'criteria and checks required')
    for group in (criteria, checks):
        need(isinstance(group, list) and all(isinstance(x, dict) and isinstance(x.get('id'), str)
             and x['id'].strip() for x in group), 'stable IDs required')
        need(len({x['id'] for x in group}) == len(group), 'duplicate ID')
    by_id = {x['id']: x for x in checks}
    for c in checks:
        need(c.get('kind') in {'test', 'command'} and c.get('level') in LEVELS, 'check kind/level invalid')
        cmd = c.get('command')
        need(isinstance(cmd, list) and cmd and all(isinstance(x, str) and x for x in cmd), 'explicit argv vector required')
        need(type(c.get('timeout_seconds')) is int and c['timeout_seconds'] > 0, 'positive check timeout required')
        need(type(c.get('required', True)) is bool, 'required must be boolean')
        if c['kind'] == 'test':
            need(isinstance(c.get('report'), dict) and c['report'].get('format') in ('unittest', 'junit'), 'test count parser required')
            if c['report']['format'] == 'junit': path_in(root, c['report']['path'])
    red_owners = {}
    for a in criteria:
        need(a.get('kind') in {'positive', 'negative'} and a.get('level') in LEVELS, 'criterion kind/level invalid')
        need(type(a.get('required', True)) is bool, 'required must be boolean')
        ids = a.get('test_ids', [])
        need(isinstance(ids, list) and ids and all(isinstance(t, str) and t in by_id for t in ids),
             'criterion must map to declared checks')
        need(any(by_id[t]['level'] == a['level'] for t in ids), 'criterion evidence level not covered')
        need(type(a.get('requires_red', False)) is bool, 'requires_red must be boolean')
        tests = {t for t in ids if by_id[t]['kind'] == 'test' and by_id[t]['level'] == a['level']}
        if a.get('requires_red'):
            need(oracle and tests, 'RED requires explicit oracle_files and a test at the criterion level')
        if 'red_case' in a:
            binding = a['red_case']
            need(a.get('requires_red') and isinstance(binding, dict)
                 and set(binding) == {'check_id', 'test_id'}
                 and all(isinstance(v, str) and v and v == v.strip() for v in binding.values())
                 and binding['check_id'] in tests,
                 a['id'] + ': red_case requires a matching test check_id and test_id')
            if a.get('required', True):
                key = (binding['check_id'], binding['test_id'])
                if key in red_owners:
                    raise ValueError(f"{red_owners[key]} and {a['id']} need distinct red_case bindings")
                red_owners[key] = a['id']
    check_evidence_dirs(root, v, running)
    if v.get('side_effecting'):
        need(any(a['kind'] == 'negative' and a.get('required', True) for a in criteria), 'side effects require a negative criterion')
        need(all(v.get(k) for k in ('authorized_actions', 'protected', 'stop_conditions')), 'scope/protected/stop conditions required')
    return v, hashlib.sha256(raw).hexdigest()

def test_counts(check, root, stdout, stderr, report_override=None, *, outcomes=None):
    if check['kind'] != 'test': return None
    if check['report']['format'] == 'unittest':
        text = stdout.read_text(errors='replace') + '\n' + stderr.read_text(errors='replace')
        runs = re.findall(r'^Ran (\d+) tests? in ', text, re.M)
        need(len(runs) == 1, 'one actual unittest summary required')
        total = int(runs[0])
        if outcomes is not None:
            # Older runners omit the method suffix. A docstring adds a description line.
            pattern = r'^(\w+) \(([^()\r\n]+)\)(?:\n[^\r\n]*)? \.\.\. (ok|FAIL)$'
            for method, owner, status in re.findall(pattern, text, re.M):
                name = owner if owner.endswith('.' + method) else owner + '.' + method
                outcomes.append((name, status == 'FAIL'))
        def number(key):
            m = re.search(r'\b' + key + r'=(\d+)', text)
            return int(m.group(1)) if m else 0
        return {'tests': total, 'failures': number('failures'), 'errors': number('errors'),
                'skipped': number('skipped'), 'xfail': number('expected failures')}
    report = report_override or path_in(root, check['report']['path'], exists=True)
    need(report.stat().st_size <= 5 * 1024**2, 'JUnit report too large')
    raw = report.read_bytes()
    need(b'<!DOCTYPE' not in raw and b'<!ENTITY' not in raw, 'DTD not permitted')
    try:
        tree = ET.fromstring(raw)
    except (ET.ParseError, LookupError) as error:
        raise ValueError(f'invalid JUnit XML: {error}') from error
    suites = [x for x in tree.iter('testsuite') if not list(x.iterfind('testsuite'))]
    need(suites, 'JUnit testsuite absent')
    result = dict.fromkeys(('tests', 'failures', 'errors', 'skipped', 'xfail'), 0)
    for suite in suites:
        cases = list(suite.iterfind('testcase'))
        if outcomes is not None:
            for case in cases:
                name = case.get('name', '')
                owner = case.get('classname')
                if name and name.strip() == name:
                    outcomes.append((owner + '.' + name if owner else name, case.find('failure') is not None))
        observed = {'tests': len(cases), 'failures': sum(x.find('failure') is not None for x in cases),
                    'errors': sum(x.find('error') is not None for x in cases),
                    'skipped': sum(x.find('skipped') is not None for x in cases)}
        need(all(int(suite.get(k, '0')) == n for k, n in observed.items()), 'JUnit count does not match testcase nodes')
        for k, n in observed.items(): result[k] += n
    need(result['tests'] == sum(1 for _ in tree.iter('testcase')), 'JUnit testcase outside leaf suites')
    return result

def verify_receipt(root, plan, plan_sha, check, pointer, *, outcomes=None):
    relative = pointer['receipt']
    folder = Path(check['evidence']) / 'runs'
    need(Path(relative).is_relative_to(folder) and Path(relative).name == 'receipt.json', 'receipt outside declared check runs')
    p = path_in(root, relative, exists=True)
    need(digest(p) == pointer['sha256'], 'receipt bytes changed')
    r = json_read(p)
    need(r['schema_version'] == 1 and r['task_id'] == plan['task_id'] and r['check_id'] == check['id'], 'receipt identity mismatch')
    need(r['plan_sha256'] == plan_sha and r['command'] == check['command'], 'plan or command changed')
    need(r['kind'] == check['kind'] and r['level'] == check['level'], 'evidence kind/level mismatch')
    for key in ('stdout', 'stderr'):
        item = r[key]; f = path_in(root, item['path'], exists=True)
        need(f.parent == p.parent and digest(f) == item['sha256'] and f.stat().st_size == item['bytes'], 'raw check output changed')
    if check['kind'] == 'test':
        need(r['counts'] and r['counts']['tests'] > 0, 'zero tests is not PASS')
        report = None
        if check['report']['format'] == 'junit':
            item = r['report']; report = path_in(root, item['path'], exists=True)
            need(report.parent == p.parent and digest(report) == item['sha256'] and report.stat().st_size == item['bytes'], 'archived test report changed')
        observed = test_counts(check, root, path_in(root, r['stdout']['path']), path_in(root, r['stderr']['path']), report,
                               outcomes=outcomes)
        need(r['counts'] == observed, 'receipt counts differ from original test report')
    return r

def named_cases(counts, outcomes):
    # Never infer which case failed from a summary or a partial/ambiguous listing.
    cases = dict(outcomes)
    if (len(cases) != len(outcomes) or len(cases) != counts['tests']
            or sum(cases.values()) != counts['failures']
            or any(counts[k] for k in ('errors', 'skipped', 'xfail'))):
        return {}
    return cases

def finished_before(earlier, later):
    # v1 records UTC start and elapsed seconds, not an explicit end timestamp.
    try:
        start = datetime.fromisoformat(earlier['started_at'])
        next_start = datetime.fromisoformat(later['started_at'])
        seconds = earlier['duration_seconds']
        if (start.tzinfo is None or next_start.tzinfo is None
                or type(seconds) not in (int, float) or not seconds > 0):
            return False
        return start + timedelta(seconds=seconds) < next_start
    except (KeyError, TypeError, ValueError, OverflowError):
        return False

def red_evidence(root, plan, plan_sha, check, latest, passed, *, single):
    if not passed or (single and len(passed) != 1):
        return set()
    oracle = {name: latest['source_before'][name] for name in plan['oracle_files']}
    if not all(item['exists'] for item in oracle.values()) or latest['oracle_snapshot'] != oracle:
        return set()
    proved = set()
    for old in path_in(root, check['evidence']).glob('runs/*/receipt.json'):
        try:
            pointer = {'receipt': str(old.relative_to(root)), 'sha256': digest(old)}
            outcomes = []
            r = verify_receipt(root, plan, plan_sha, check, pointer, outcomes=outcomes)
            if (r['state'] != 'failed' or r['returncode'] == 0 or r['stop_reason'] != 'test_counts_not_clean'
                    or r['oracle_snapshot'] != oracle or not finished_before(r, latest)
                    or any(r['source_before'][k] != v or r['source_after'][k] != v for k, v in oracle.items())):
                continue
            failed = named_cases(r['counts'], outcomes)
            if single and len(failed) != 1:
                continue
            proved.update(name for name, failed_before in failed.items() if failed_before and name in passed)
            if len(proved) == len(passed):
                break
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return proved

def evaluate(root, planfile):
    return evaluate_plan(root, *load_plan(root, planfile))

def evaluate_plan(root, plan, plan_sha):
    current = snapshot(root, plan['source_files'])
    results = {}; problems = []
    required_ids = required_check_ids(plan)
    if not required_ids:
        problems.append('no required check to verify')
    red = [a for a in plan['criteria'] if a.get('required', True) and a.get('requires_red')]
    uses = Counter(tid for a in red for tid in set(a['test_ids']))
    bound = {a['red_case']['check_id'] for a in red if 'red_case' in a}
    evidence = {}
    for check in plan['checks']:
        try:
            pointer = json_read(path_in(root, check['evidence'] + '/latest.json', exists=True))
            runs = path_in(root, check['evidence'] + '/runs')
            folders = list(runs.iterdir())
            need(folders and all(re.fullmatch(r'\d{8}T\d{12}Z-[0-9a-f]{8}', x.name) and x.is_dir() and not x.is_symlink() for x in folders), 'invalid or symlink run directory')
            newest = max(folders, key=lambda x: x.name)
            need(Path(pointer['receipt']).parent == newest.relative_to(root), 'latest pointer does not name newest run; unfinished runs also block')
            tid = check['id']
            outcomes = [] if tid in uses else None
            r = verify_receipt(root, plan, plan_sha, check, pointer, outcomes=outcomes)
            need(r['state'] == 'passed' and r['returncode'] == 0 and not r['stop_reason'], 'check did not pass')
            need(r['source_before'] == current == r['source_after'], 'receipt is for different source bytes')
            if r['counts']:
                need(all(r['counts'][k] == 0 for k in ('failures', 'errors', 'skipped', 'xfail')), 'failed/skipped/xfail tests cannot satisfy this gate')
            if outcomes is not None and r['counts'] and (tid in bound or uses[tid] == 1):
                passed = named_cases(r['counts'], outcomes)
                evidence[tid] = red_evidence(root, plan, plan_sha, check, r, passed, single=tid not in bound)
            results[tid] = r
        except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as e:
            if check['id'] in required_ids: problems.append(check['id'] + ': ' + str(e))
    checks = {c['id']: c for c in plan['checks']}
    for a in red:
        if 'red_case' in a:
            tid, name = a['red_case']['check_id'], a['red_case']['test_id']
            if name not in evidence.get(tid, set()):
                problems.append(f"{a['id']}: {tid} {name} lacks a unique assertion RED and PASS with unchanged oracle")
        elif not any(uses[t] == 1 and checks[t]['level'] == a['level'] and evidence.get(t) for t in a['test_ids']):
            problems.append(a['id'] + ': no single-case assertion RED and PASS with unchanged oracle; '
                            'use a dedicated named test or bind red_case to a unique test in the suite')
    return {'state': 'PASSED' if not problems else 'REJECTED', 'task_id': plan['task_id'], 'problems': problems,
            'required_criteria': sum(a.get('required', True) for a in plan['criteria']),
            'passed_checks': sorted(results), 'business_oracle_or_production_permission_proved': False}
