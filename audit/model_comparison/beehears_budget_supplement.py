"""Rerun the GPT-6.2 Sol reports that reached the original input budget."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path

from beehears_experiment import ExperimentBudget
from run import HOLDOUT, LEGACY, ROOT, csv_rows, dump, file_digest, inputs, live_capture, load
from score import score_run
from curve_audit.beehears_adapter import EFFORT, ENDPOINT, MODEL, BeeHearsAdapter

INPUT_STOP = 'BudgetExceeded: Prepaid input_tokens limit'
SUPPLEMENT_CAPS = {'input_tokens': 56000, 'total_tokens': 68000}


def score_row(row, context, actions):
    raw, published, decisions, _ = score_run(row, context, actions)
    return {
        'answerable': raw['answerable'],
        'raw_correct': raw['correct'],
        'correct_reproducible': raw['reproducible_correct'],
        'correct_releases': published['recovery']['correct'],
        'incorrect_releases': published['recovery']['incorrect'],
        'downstream_decisions': sum(d['path'] == 'recovery' for d in decisions),
    }


def capture_failed(archive, output):
    if not os.environ.get('BEEHEARS_API_KEY'):
        raise ValueError('Load BEEHEARS_API_KEY from the local private configuration')
    manifest = load(archive / 'manifest.json')
    if (manifest['origins'].get(MODEL), manifest['thinking'], manifest['protocol']) != ('live', EFFORT, LEGACY):
        raise ValueError('Expected the original BeeHears GPT-6.2 Sol experiment')
    for name, expected in manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')
    for name in ('baseline/curve_audit/beehears_adapter.py', 'baseline/curve_audit/current_runner.py',
                 'audit/model_comparison/run.py'):
        if file_digest(ROOT / name) != manifest['implementation'][name]:
            raise ValueError(f'Capture implementation differs: {name}')
    original = [json.loads(line) for line in (archive / 'runs.jsonl').read_text().splitlines()]
    failed = [row for row in original if row['model'] == MODEL and row['error'] == INPUT_STOP]
    if len(original) != 54 or len(failed) != 3:
        raise ValueError('Expected 54 original reports and exactly three input-budget stops')

    contexts = {window: inputs(window) for window in dict.fromkeys(row['window'] for row in failed)}
    actions = {window: {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')}
               for window in contexts}
    scheduled = {(window, entry['run_id']): entry for window, context in contexts.items()
                 for entry in context[-1]}
    config = manifest['budget'] | SUPPLEMENT_CAPS
    budget = ExperimentBudget(Decimal('0.08'))
    adapter = BeeHearsAdapter(budget)
    output.mkdir(parents=True, exist_ok=False)
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'model': MODEL, 'thinking': EFFORT,
        'endpoint': ENDPOINT, 'provider': 'BeeHears', 'protocol': LEGACY, 'original_report_count': len(original),
        'original_runs_sha256': file_digest(archive / 'runs.jsonl'), 'original_budget': manifest['budget'],
        'supplement_budget': config, 'files': manifest['files'],
        'cases': [{'window': row['window'], 'run_id': row['run_id']} for row in failed],
    })

    def record(old):
        window, run_id = old['window'], old['run_id']
        row = live_capture(window, MODEL, scheduled[window, run_id], contexts[window], config, adapter=adapter)
        dump(output / f'{window}__{run_id}.json', row)
        print(f'{window} {run_id}: {row["status"]}' + (f' ({row["error"]})' if row['error'] else ''), flush=True)
        return row

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(record, failed))
    outcomes = [
        {'window': row['window'], 'run_id': row['run_id'], 'status': row['status'], 'error': row['error'],
         'requests': len(row['calls']),
         **score_row(row, contexts[row['window']], actions[row['window']])}
        for row in rows
    ]
    dump(output / 'summary.json', {
        'scheduled': len(failed), 'completed': sum(item['status'] == 'completed' for item in outcomes),
        'original_completed': sum(row['status'] == 'completed' for row in original),
        'scope': 'Targeted supplement with higher token limits. The original cohort remains unchanged.',
        'cases': outcomes, 'expense_estimate': budget.snapshot(),
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    capture_failed(args.archive, args.output)


if __name__ == '__main__':
    main()
