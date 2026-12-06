"""Test GPT-6.2 Sol on six frozen cases, then complete the 54-case cohort."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random
from threading import Lock

from run import HOLDOUT, LEGACY, ROOT, SEED, WINDOWS, csv_rows, dump, file_digest, inputs, live_capture, load
from score import score, score_run
from curve_audit.beehears_adapter import ENDPOINT, EFFORT, MODEL, BeeHearsAdapter
from curve_audit.budget_guard import BudgetExceeded

# BeeHears GPT - Codex standard rates, in platform credits per million tokens.
RATES = (Decimal('0.20'), Decimal('0.01'), Decimal('1.00'))
PILOT = ((WINDOWS[0], 'H01_G_1'), (WINDOWS[0], 'H02_E_1'),
         (WINDOWS[1], 'H02_G_1'), (WINDOWS[1], 'H03_E_1'),
         (WINDOWS[2], 'H03_G_1'), (WINDOWS[2], 'H01_E_1'))


def credits(input_tokens, cached_tokens, output_tokens):
    return ((input_tokens - cached_tokens) * RATES[0]
            + cached_tokens * RATES[1] + output_tokens * RATES[2]) / 1_000_000


class ExperimentBudget:
    def __init__(self, ceiling):
        self.ceiling = ceiling
        self.lock = Lock()
        self.known = Decimal(0)
        self.pending = Decimal(0)
        self.uncertain = Decimal(0)
        self.stop = None

    def reserve(self, input_bound, output_cap):
        amount = credits(input_bound, 0, output_cap)
        with self.lock:
            if self.stop:
                raise BudgetExceeded(self.stop)
            if self.known + self.pending + amount > self.ceiling:
                self.stop = 'BeeHears experiment credit ceiling reached'
                raise BudgetExceeded(self.stop)
            self.pending += amount
        return amount

    def settle(self, reservation, usage):
        with self.lock:
            self.pending -= reservation
            if usage is None:
                self.uncertain += reservation
                self.stop = 'BeeHears usage unknown; stopped further dispatch'
            else:
                self.known += credits(usage['input_tokens'], usage['cached_input_tokens'], usage['output_tokens'])

    def snapshot(self):
        return {
            'unit': 'BeeHears platform credits', 'route': 'GPT - Codex 0.1x standard',
            'rates_per_million': dict(zip(('input', 'cached_input', 'output'), map(str, RATES))),
            'ceiling': str(self.ceiling), 'known_usage_estimate': str(self.known),
            'reserved_for_unknown_usage': str(self.uncertain), 'stop_reason': self.stop,
        }


def conduct(output, ceiling, workers):
    if not os.environ.get('BEEHEARS_API_KEY'):
        raise ValueError('Load BEEHEARS_API_KEY from the local private configuration')
    contexts = {window: inputs(window) for window in WINDOWS}
    actions = {window: {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')}
               for window in WINDOWS}
    config_path = ROOT / 'baseline/config/current_model.flash.json'
    config = load(config_path)
    files = [config_path, *(HOLDOUT / window / f'{name}.json' for window in WINDOWS
                           for name in ('primary', 'secondary', 'schedule', 'tasks', 'review-digests'))]
    scheduled = {(window, spec['run_id']): spec for window in WINDOWS for spec in contexts[window][-1]}
    remaining = [key for key in scheduled if key not in PILOT]
    random.Random(SEED).shuffle(remaining)
    plan = [*PILOT, *remaining]
    output.mkdir(parents=True, exist_ok=False)
    records = output / 'records'
    records.mkdir()
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'windows': list(WINDOWS),
        'origins': {MODEL: 'live'}, 'thinking': EFFORT, 'workers': workers, 'seed': SEED,
        'provider': 'BeeHears', 'endpoint': ENDPOINT, 'protocol': LEGACY,
        'budget': {name: config[name] for name in ('input_tokens', 'output_tokens', 'total_tokens',
                                                  'model_calls', 'per_call_output')},
        'files': {str(path.relative_to(ROOT)): file_digest(path) for path in files},
        'implementation': {name: file_digest(ROOT / name) for name in (
            'audit/model_comparison/beehears_experiment.py', 'audit/model_comparison/run.py',
            'baseline/curve_audit/beehears_adapter.py', 'baseline/curve_audit/current_runner.py')},
        'live_schedule': [{'window': window, 'model': MODEL, **scheduled[window, run_id]}
                          for window, run_id in plan],
    })
    budget = ExperimentBudget(ceiling)
    adapter = BeeHearsAdapter(budget)

    def capture(key):
        window, run_id = key
        row = live_capture(window, MODEL, scheduled[key], contexts[window], config, adapter=adapter)
        dump(records / f'{window}__{run_id}.json', row)
        print(f'{window} {run_id}: {row["status"]}' + (f' ({row["error"]})' if row['error'] else ''), flush=True)
        return row

    def capture_batch(keys, limit):
        rows = []
        for start in range(0, len(keys), limit):
            if budget.stop:
                break
            with ThreadPoolExecutor(max_workers=limit) as pool:
                rows.extend(pool.map(capture, keys[start:start + limit]))
            dump(output / 'experiment-budget.json', budget.snapshot())
        return rows

    pilot = capture_batch(PILOT, min(workers, 2))
    completed = sum(row['status'] == 'completed' for row in pilot)
    scores = [score_run(row, contexts[row['window']], actions[row['window']]) for row in pilot]
    projected = budget.known * len(plan) / len(pilot) if pilot else None
    dump(output / 'pilot.json', {
        'cases': [{'window': window, 'run_id': run_id} for window, run_id in PILOT],
        'attempted': len(pilot), 'completed': completed,
        'answerable': sum(raw['answerable'] for raw, _, _, _ in scores),
        'raw_correct': sum(raw['correct'] for raw, _, _, _ in scores),
        'correct_releases': sum(pub['recovery']['correct'] for _, pub, _, _ in scores),
        'credit_estimate': str(budget.known), 'projected_full_credits': str(projected),
    })
    proceed = completed >= 4 and not budget.stop and projected <= ceiling
    print(f'Pilot {completed}/{len(PILOT)} completed; full-cohort projected credits {projected}; proceed={proceed}', flush=True)
    rows = pilot + (capture_batch(remaining, workers) if proceed else [])
    with (output / 'runs.jsonl').open('x', encoding='utf-8') as stream:
        for row in sorted(rows, key=lambda item: (item['window'], item['run_id'])):
            stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')
    if len(rows) == len(plan):
        score(output, output)
    else:
        print(f'Captured {len(rows)}/{len(plan)} reports. Full-cohort scores were not generated.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--credit-ceiling', type=Decimal, default=Decimal('0.85'))
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    if not args.credit_ceiling.is_finite() or not Decimal(0) < args.credit_ceiling <= 1:
        parser.error('--credit-ceiling must be greater than 0 and at most 1')
    conduct(args.output, args.credit_ceiling, args.workers)


if __name__ == '__main__':
    main()
