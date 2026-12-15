"""Independent, synthetic intent labels and reproducible text-provider comparisons.

No external API calls unless an operator explicitly selects a configured model.
"""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from app.conversation import Conversations, DemoParser, Extraction
from app.models import configured_provider
from app.reservations import Reservations
from app.telemetry import percentile

DEFAULT_CASES = Path(__file__).resolve().parent.parent / 'datasets' / 'intent_benchmark.json'
FIELDS = ('date', 'time', 'party_size', 'guest_name')


class CapturingProvider:
    """Capture the actual extraction used by the host, without a second model call."""
    def __init__(self, provider):
        self.provider = provider
        self.name = provider.name
        self.last = None

    def extract(self, text, now):
        self.last = Extraction.model_validate(self.provider.extract(text, now))
        return self.last


def differences(expected, actual):
    return [field for field, value in expected.items() if actual.get(field) != value]


def run_case(case, reference, provider):
    captured = CapturingProvider(provider)
    findings = []
    timings = []
    with TemporaryDirectory(prefix='maitre-intent-') as folder:
        service = Reservations(Path(folder) / 'db.sqlite3', clock=lambda: reference)
        host = Conversations(service, captured)
        state = host.create()
        for index, step in enumerate(case['steps'], 1):
            captured.last = None
            start = perf_counter()
            try:
                if step.get('confirm'):
                    state = host.turn(state['session_id'], str(uuid4()),
                                      confirm_revision=state['revision'])
                else:
                    state = host.turn(state['session_id'], str(uuid4()), step['text'])
            except Exception as error:
                findings.append({'step': index, 'layer': 'execution_exception',
                                 'fields': [type(error).__name__]})
                break
            finally:
                timings.append((perf_counter() - start) * 1000)
            # Labels are authored separately from the parser and never given to it.
            observed = captured.last.model_dump() if captured.last is not None else {}
            intent_errors = differences(step.get('intent', {}), observed)
            if intent_errors:
                findings.append({'step': index, 'layer': 'intent_extraction', 'fields': intent_errors})
            draft_errors = differences(step.get('draft', {}), state['draft'])
            draft_errors.extend(k for k in step.get('absent', []) if k in state['draft'])
            if state['status'] != step['status']:
                draft_errors.append('status')
            if draft_errors:
                findings.append({'step': index, 'layer': 'state_transition', 'fields': sorted(set(draft_errors))})
            with service.connect() as db:
                rows = db.execute('SELECT day,slot,party,guest,cancelled FROM bookings').fetchall()
            active = [dict(zip(FIELDS, row[:4])) for row in rows if not row[4]]
            expected_booking = step.get('booking')
            if expected_booking is None:
                errors = ['unexpected_booking'] if active else []
            elif len(active) != 1:
                errors = ['booking_count']
            else:
                errors = differences(expected_booking, active[0])
                errors += ['receipt:' + k for k in differences(expected_booking, state.get('receipt') or {})]
            if errors:
                findings.append({'step': index, 'layer': 'booking_outcome', 'fields': errors})
            if step.get('reply_contains', '').casefold() not in state['messages'][-1]['text'].casefold():
                findings.append({'step': index, 'layer': 'response', 'fields': ['required_notice']})
    return {'id': case['id'], 'family': case['family'], 'passed': not findings,
            'findings': findings, 'turn_latency_ms': [round(t, 3) for t in timings]}


def benchmark(providers, path=DEFAULT_CASES, repeats=1):
    if not 1 <= repeats <= 20:
        raise ValueError('repeats must be between 1 and 20')
    manifest = json.loads(Path(path).read_text())
    reference = datetime.fromisoformat(manifest['reference_time'])
    if reference.tzinfo is None or not manifest['cases']:
        raise ValueError('A timezone-aware reference and nonempty cases are required')
    reports = []
    for label, provider in providers.items():
        runs = [run_case(case, reference, provider)
                for _ in range(repeats) for case in manifest['cases']]
        timings = [t for run in runs for t in run['turn_latency_ms']]
        counts = Counter(f['layer'] for run in runs for f in run['findings'])
        families = {}
        for run in runs:
            item = families.setdefault(run['family'], {'passed': 0, 'total': 0})
            item['total'] += 1
            item['passed'] += int(run['passed'])
        reports.append({'provider': label, 'passed': sum(r['passed'] for r in runs),
                        'total': len(runs), 'failure_layers': dict(counts),
                        'by_family': families,
                        'p50_turn_ms': percentile(timings, .5),
                        'p95_turn_ms': percentile(timings, .95),
                        'cost_per_successful_task': None, 'runs': runs})
    return {'version': manifest['version'], 'scope': 'authored synthetic text; no audio or production claims',
            'repeats': repeats, 'providers': reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configured-model', action='store_true')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    providers = {'baseline': DemoParser()}
    if args.configured_model:
        provider = configured_provider()
        if provider is None:
            parser.error('--configured-model requires MAITRE_MODEL')
        providers['configured'] = provider
    result = benchmark(providers, repeats=args.repeats)
    content = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content)
    else:
        print(content, end='')
    raise SystemExit(int(any(r['passed'] != r['total'] for r in result['providers'])))


if __name__ == '__main__':
    main()
