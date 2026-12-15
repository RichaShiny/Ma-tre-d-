"""Offline discovery of emerging failure patterns using local feature embeddings.

Input consists of redacted, independently labeled benchmark findings, not raw calls.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import re

TOKEN = re.compile(r'^[a-zA-Z_][a-zA-Z_0-9:-]{0,79}$')
DIM = 512


def safe_token(value):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError('Use only redacted categorical identifiers')
    return value


def vector(tokens):
    """Signed feature hashing, L2-normalized; no external embedding service."""
    out = [0.0] * DIM
    for token in tokens:
        digest = hashlib.sha256(token.encode()).digest()
        idx = int.from_bytes(digest[:4], 'big') % DIM
        out[idx] += 1 if digest[4] & 1 else -1
    norm = math.sqrt(sum(x*x for x in out))
    return [x/norm for x in out] if norm else out


def cosine(a, b):
    return sum(x*y for x, y in zip(a, b))


def findings(report):
    records = []
    for provider in report['providers']:
        for index, run in enumerate(provider['runs']):
            categories = sorted({safe_token(f['layer']) + ':' + safe_token(field)
                                 for f in run['findings'] for field in f['fields']})
            # Provider, scenario family and ID are metadata, not features.
            records.append({'provider': safe_token(provider['provider']),
                            'scenario': safe_token(run['id']), 'trial': index,
                            'family': safe_token(run['family']), 'patterns': categories,
                            'passed': bool(run['passed'])})
    return records


def discover(current, known=None, threshold=.65, sample_size=5, seed=42):
    if not 0 < threshold <= 1 or not 0 <= sample_size <= 1000:
        raise ValueError('Invalid similarity threshold or sample size')
    prior = [vector(r['patterns']) for r in findings(known) if r['patterns']] if known else []
    rows = findings(current)
    failures = [r for r in rows if r['patterns']]
    clusters = []
    # Deterministic complete-link greedy grouping prevents loose chaining.
    for row in sorted(failures, key=lambda r: (r['patterns'], r['provider'], r['scenario'], r['trial'])):
        v = vector(row['patterns'])
        best = max((cosine(v, p) for p in prior), default=0.0)
        row = dict(row, known_similarity=round(best, 4),
                   novel_candidate=best < threshold if known is not None else None)
        matches = [(min(cosine(v, w) for w in c['vectors']), i)
                   for i, c in enumerate(clusters)]
        score, chosen = max(matches, default=(0.0, -1))
        if score >= threshold:
            clusters[chosen]['members'].append(row)
            clusters[chosen]['vectors'].append(v)
        else:
            clusters.append({'members': [row], 'vectors': [v]})
    summaries = []
    for cluster in clusters:
        members = cluster['members']
        patterns = Counter(p for r in members for p in r['patterns'])
        signature = '|'.join(sorted(patterns))
        summaries.append({'cluster_id': hashlib.sha256(signature.encode()).hexdigest()[:16],
                          'size': len(members), 'distinct_scenarios': len({r['scenario'] for r in members}),
                          'patterns': dict(patterns.most_common()),
                          'novel_candidates': sum(r['novel_candidate'] is True for r in members),
                          'members': members})
    summaries.sort(key=lambda c: (-c['novel_candidates'], -c['distinct_scenarios'], -c['size'], c['cluster_id']))
    rng = random.Random(seed)
    # Randomly audit apparent successes too; missing labels may hide failures.
    apparent_successes = [r for r in rows if r['passed'] and not r['patterns']]
    audit = rng.sample(apparent_successes, min(sample_size, len(apparent_successes)))
    queue = [{'reason': 'cluster_representative', 'cluster_id': c['cluster_id'],
              'record': max(c['members'], key=lambda r: (r['novel_candidate'] is True,
                                                           -r['known_similarity']))}
             for c in summaries]
    queue.extend({'reason': 'random_apparent_success', 'record': r} for r in audit)
    return {'scope': 'synthetic categorical failure discovery; human review required',
            'embedding': 'signed-feature-hashing-v1-512', 'similarity_threshold': threshold,
            'baseline_supplied': known is not None, 'total_runs': len(rows),
            'failure_runs': len(failures), 'clusters': summaries, 'review_queue': queue}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('current', type=Path)
    parser.add_argument('--known', type=Path)
    parser.add_argument('--threshold', type=float, default=.65)
    parser.add_argument('--sample-size', type=int, default=5)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = discover(json.loads(args.current.read_text()),
                      json.loads(args.known.read_text()) if args.known else None,
                      args.threshold, args.sample_size)
    content = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content)
    else:
        print(content, end='')


if __name__ == '__main__':
    main()
