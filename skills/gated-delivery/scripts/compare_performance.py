"""Compare recorded ABBA samples. Read-only, no workload execution or release decision."""
import argparse
import json
from pathlib import Path

from delivery_common import json_bytes, need, unique_plan_fields


def count(value, minimum=1):
    need(type(value) is int and minimum <= value < 2**63, 'invalid count')
    return value


def label(value):
    need(isinstance(value, str) and 0 < len(value) <= 256
         and value.isprintable() and value.strip() == value, 'invalid identifier')
    return value


def compare(data):
    need(isinstance(data, dict) and data.keys() == {
        'baseline', 'candidate', 'rounds', 'min_gain_pct', 'min_correct', 'max_peak_kib', 'runs'
    }, 'invalid plan')
    old, new = label(data['baseline']), label(data['candidate'])
    need(old != new, 'distinct revisions required')
    target = count(data['min_gain_pct'])
    need(target < 100, 'invalid reduction target')
    floor, budget = count(data['min_correct']), count(data['max_peak_kib'])
    runs = data['runs']
    need(isinstance(runs, list) and len(runs) == 4 * count(data['rounds'], 2), 'incomplete plan')
    conditions = None
    violations = []
    for i, run in enumerate(runs):
        need(isinstance(run, dict) and run.keys() == {
            'seq', 'revision', 'workload', 'environment', 'cache',
            'items', 'correct', 'elapsed_us', 'peak_kib'
        }, 'invalid sample')
        need(count(run['seq']) == i + 1 and run['revision'] == (old, new, new, old)[i % 4],
             'invalid ABBA sequence')
        items = count(run['items'])
        need(run['cache'] in ('cold', 'warm'), 'invalid cache state')
        key = (label(run['workload']), label(run['environment']), run['cache'], items)
        need(conditions is None or conditions == key, 'mixed conditions')
        conditions = key
        need(floor <= items and count(run['correct'], 0) <= items, 'invalid quality count')
        count(run['elapsed_us'])
        peak = count(run['peak_kib'])
        if run['correct'] < floor:
            violations.append(dict(seq=i + 1, reason='quality_floor'))
        if run['revision'] == new and peak > budget:
            violations.append(dict(seq=i + 1, reason='peak_budget'))

    # Pair AB and BA separately. A good median cannot erase a bad run.
    pairs = []
    for i in range(0, len(runs), 2):
        a, b = runs[i:i + 2]
        if a['revision'] != old:
            a, b = b, a
        if b['correct'] < a['correct']:
            violations.append(dict(seq=b['seq'], reason='quality_regression'))
        meets = b['elapsed_us'] * 100 <= a['elapsed_us'] * (100 - target)
        pairs.append(dict(baseline_seq=a['seq'], candidate_seq=b['seq'],
                          baseline_us=a['elapsed_us'], candidate_us=b['elapsed_us'],
                          meets_gain=meets))
    state = 'stable_gain' if all(p['meets_gain'] for p in pairs) else 'inconclusive'
    return dict(state='blocked' if violations else state, sample_count=len(runs),
                min_gain_pct=target, pairs=pairs, violations=violations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    args = parser.parse_args()
    try:
        need(args.runs.is_file(), 'regular file required')
        data = json.loads(json_bytes(args.runs).decode('utf-8'), object_pairs_hook=unique_plan_fields)
        report = compare(data)
    except (ValueError, OSError, RecursionError):
        print(json.dumps({'state': 'invalid'}))
        return 2
    print(json.dumps(report))
    return 0 if report['state'] == 'stable_gain' else 1


if __name__ == '__main__':
    raise SystemExit(main())
