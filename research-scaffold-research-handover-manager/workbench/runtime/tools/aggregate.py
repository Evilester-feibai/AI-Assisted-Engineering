"""Registered CO aggregation. Only this bundled program runs in the worker."""
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from statistics import fmean


def compute(rows, missing_code, exclude):
    buckets = defaultdict(list)
    for row in rows:
        value = float(row['co'])
        if not math.isfinite(value):
            raise ValueError('CO 列含非有限数值')
        hour = datetime.fromisoformat(row['timestamp']).hour
        buckets[hour].append(value)
    all_values = [v for values in buckets.values() for v in values]
    keep = lambda v: not (exclude and v == missing_code)
    valid = [v for v in all_values if keep(v)]
    curve = []
    for hour, values in sorted(buckets.items()):
        subset = [v for v in values if keep(v)]
        curve.append({'hour':hour, 'mean':fmean(subset) if subset else None, 'n':len(subset)})
    return {'mean':fmean(valid) if valid else None, 'n':len(valid), 'total':len(all_values),
            'hits':sum(v == missing_code for v in all_values), 'curve':curve}


if __name__ == '__main__':
    params = json.load(sys.stdin)
    rows = list(csv.DictReader(params['csv'].splitlines()))
    print(json.dumps(compute(rows, params['code'], params['exclude']), allow_nan=False))
