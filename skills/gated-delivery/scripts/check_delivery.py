"""Read evidence only. Never execute commands found in plans or receipts."""
from pathlib import Path
import argparse, json, sys
from delivery_common import evaluate
from plan_scope import evaluate_with_baseline

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--plan', required=True)
    p.add_argument('--baseline', help='separate original v1 plan relative to --root')
    p.add_argument('--baseline-sha256', help='expected digest of the original plan bytes')
    a = p.parse_args()
    try:
        root = a.root.resolve(strict=True)
        if a.baseline is None and a.baseline_sha256 is None:
            result = evaluate(root, a.plan)
        else:
            result = evaluate_with_baseline(root, a.plan, a.baseline, a.baseline_sha256)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError) as e:
        result = {'state': 'REJECTED', 'problems': [str(e)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result['state'] == 'PASSED' else 1)
