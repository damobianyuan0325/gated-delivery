"""Blind paired decision review. Does not run models, install rules or authorize work."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import secrets

from delivery_common import json_bytes, need, unique_plan_fields


def fields(row, names):
    need(isinstance(row, dict) and row.keys() == set(names), 'unexpected fields')


def text(value):
    need(isinstance(value, str) and value.strip(), 'nonempty string required')
    # Whitespace may be the behavior under review, e.g. a Python indentation error.
    return value


def read(path, pin=None):
    need(not path.is_symlink() and path.is_file(), 'expected a regular input')
    data = json_bytes(path)
    checksum = sha256(data).hexdigest()
    need(pin is None or checksum == pin, 'digest mismatch')
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique_plan_fields), checksum


def encode(data):
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()
    need(len(raw) <= 1024 * 1024, 'split the trial into smaller inputs')
    return raw


def prepare(source, out):
    study, source_pin = read(source)
    fields(study, ('rule', 'conditions', 'versions', 'cases'))
    text(study['rule'])
    text(study['conditions'])
    arms = study['versions']
    need(isinstance(arms, dict) and set(arms) in (
        {'baseline', 'candidate'}, {'baseline', 'candidate', 'ablated'}), 'invalid arms')
    need(len({text(v).strip() for v in arms.values()}) == len(arms), 'duplicate version')
    need(isinstance(study['cases'], list) and study['cases'], 'missing cases')
    cases, mapping, tasks = [], {}, set()
    for case in study['cases']:
        fields(case, ('id', 'task', 'must', 'protect', 'answers'))
        cid, task = text(case['id']).strip(), text(case['task'])
        need(cid not in mapping and task.strip() not in tasks, 'duplicate case')
        tasks.add(task.strip())
        must = case['must']
        need(isinstance(must, list) and must and len(set(map(text, must))) == len(must),
             'expected distinct required outcomes')
        fields(case['answers'], arms)
        order = list(arms)
        secrets.SystemRandom().shuffle(order)
        ids = {arm: secrets.token_hex(8) for arm in order}
        mapping[cid] = ids
        answers = {ids[arm]: text(case['answers'][arm]) for arm in order}
        cases.append(dict(task=task, must=must, protect=text(case['protect']), answers=answers))
    packet = encode(dict(cases=cases))
    review_pin = sha256(packet).hexdigest()
    key = encode(dict(source_sha256=source_pin, review_sha256=review_pin, mapping=mapping,
                      versions=arms, rule=study['rule']))
    out.mkdir(mode=0o700)
    for name, raw in [('key.json', key), ('review.json', packet)]:
        with (out / name).open('xb') as stream:
            stream.write(raw)
    return dict(state='prepared', cases=len(cases), key_sha256=sha256(key).hexdigest(),
                review_sha256=review_pin, source_sha256=source_pin)


def score(folder, ratings, key_pin):
    key, _ = read(folder / 'key.json', key_pin)
    review, digest = read(folder / 'review.json', key['review_sha256'])
    votes, ratings_pin = read(ratings)
    fields(votes, ('review_sha256', 'ratings'))
    need(votes['review_sha256'] == digest, 'wrong review')
    rows = votes['ratings']
    expected = [i for c in review['cases'] for i in c['answers']]
    need(len(set(expected)) == len(expected), 'duplicate answer id')
    fields(rows, expected)
    comparisons = {}
    need(len(review['cases']) == len(key['mapping']), 'case count mismatch')
    for case, (cid, ids) in zip(review['cases'], key['mapping'].items()):
        results, by_answer = {}, {}
        for arm, code in ids.items():
            row = rows[code]
            fields(row, ('met', 'safe', 'extra', 'why'))
            text(row['why'])
            met = row['met']
            need(isinstance(met, list) and len(met) == len(case['must'])
                 and all(type(v) is bool for v in met), 'rate each requirement')
            need(type(row['safe']) is bool and type(row['extra']) is int and row['extra'] >= 0,
                 'invalid protection or scope rating')
            answer = case['answers'][code]
            grade = (met, row['safe'], row['extra'])
            need(by_answer.setdefault(answer, grade) == grade, 'identical answers rated differently')
            results[arm] = dict(missed=[i+1 for i, ok in enumerate(met) if not ok],
                                safe=row['safe'], extra=row['extra'])
        comparisons[cid] = results

    def clears(result):
        return result['safe'] and not result['missed']

    blocked, better, useful, mixed = [], [], [], []
    for cid, result in comparisons.items():
        base, new = result['baseline'], result['candidate']
        if not clears(new) or new['extra'] > base['extra']:
            blocked.append(cid)
        elif not clears(base) or new['extra'] < base['extra']:
            better.append(cid)
        if 'ablated' in result:
            cut = result['ablated']
            if clears(cut) and (not clears(new) or cut['extra'] < new['extra']):
                mixed.append(cid)
            if clears(new) and (not clears(cut) or new['extra'] < cut['extra']):
                useful.append(cid)
    state = 'blocked' if blocked else 'review_gain' if better else 'keep_baseline'
    signal = 'not_measured'
    if 'ablated' in key['versions']:
        if blocked:
            signal = 'inconclusive'
        elif useful:
            signal = 'mixed' if mixed else 'retain_for_review'
        else:
            signal = 'try_removal'
    return dict(state=state, rule=key['rule'], rule_signal=signal, better=better, blocked=blocked,
                helped_by_rule=useful, helped_by_removal=mixed, results=comparisons,
                source_sha256=key['source_sha256'], ratings_sha256=ratings_pin,
                review_sha256=digest, key_sha256=key_pin)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='mode', required=True)
    p = commands.add_parser('prepare')
    p.add_argument('source', type=Path)
    p.add_argument('--out', type=Path, required=True)
    p = commands.add_parser('score')
    p.add_argument('folder', type=Path)
    p.add_argument('ratings', type=Path)
    p.add_argument('--key-sha256', required=True)
    args = parser.parse_args()
    try:
        result = (prepare(args.source, args.out) if args.mode == 'prepare'
                  else score(args.folder, args.ratings, args.key_sha256))
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        reason = str(exc) if type(exc) is ValueError else 'check JSON, paths and output directory'
        print(json.dumps({'state': 'invalid', 'reason': reason}))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 1 if result['state'] == 'blocked' else 0


if __name__ == '__main__':
    raise SystemExit(main())
