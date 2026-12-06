"""Recover the remaining GPT report whose capture ended with unknown usage."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path

from beehears_budget_supplement import score_row
from budget_retest import RetestBudget, transport_failure
from run import HOLDOUT, ROOT, STRUCTURED, csv_rows, dump, file_digest, inputs, live_capture, load
from curve_audit.beehears_adapter import MODEL
from curve_audit.beehears_report_adapter import ReportObjectBeeHearsAdapter

HERE = Path(__file__).resolve().parent
BASELINE = HERE / 'budget_retest_64000/gpt-6.2-sol'
SUPPLEMENTS = (HERE / 'beehears_output_retest_6144', HERE / 'beehears_failure_retest')


def archive_rows(folder):
    return [json.loads(line) for line in (folder / 'runs.jsonl').read_text().splitlines()]


def retry_remaining(output):
    if not os.environ.get('BEEHEARS_API_KEY'):
        raise ValueError('Load BEEHEARS_API_KEY from the private environment')
    baseline_manifest = load(BASELINE / 'manifest.json')
    for name, expected in baseline_manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')
    completed = {(row['window'], row['run_id']) for folder in SUPPLEMENTS
                 for row in archive_rows(folder) if row['status'] == 'completed'}
    remaining = [row for row in archive_rows(BASELINE)
                 if transport_failure(row) and (row['window'], row['run_id']) not in completed]
    if len(remaining) != 1:
        raise ValueError('Expected one remaining transport failure in this benchmark')
    window, run_id = (remaining[0][key] for key in ('window', 'run_id'))
    context = inputs(window)
    spec = next(row for row in context[-1] if row['run_id'] == run_id)
    decisions = {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')}
    config = load(SUPPLEMENTS[0] / 'manifest.json')['budget']
    output.mkdir(parents=True, exist_ok=False)
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'model': MODEL, 'protocol': STRUCTURED,
        'window': window, 'run_id': run_id, 'budget': config,
        'old_capture_sha256': file_digest(BASELINE / 'runs.jsonl'),
        'files': baseline_manifest['files'],
        'implementation': {name: file_digest(ROOT / name) for name in (
            'audit/model_comparison/beehears_transport_retest.py', 'audit/model_comparison/run.py',
            'baseline/curve_audit/beehears_report_adapter.py', 'baseline/curve_audit/beehears_adapter.py')},
    })
    budget = RetestBudget([], Decimal('0.08'))
    adapter = ReportObjectBeeHearsAdapter(budget, use_schema=True)
    attempts = []
    for attempt in range(1, 3):
        if budget.stop:
            break
        row = live_capture(window, MODEL, spec, context, config, protocol=STRUCTURED, adapter=adapter)
        dump(output / f'attempt-{attempt}.json', row)
        attempts.append(row)
        print(f'{window}/{run_id} attempt {attempt}: {row["status"]}' +
              (f' ({row["error"]})' if row['error'] else ''), flush=True)
        if not transport_failure(row):
            break
    if not attempts:
        raise RuntimeError('No attempts captured')
    last = attempts[-1]
    dump(output / 'experiment-budget.json', budget.snapshot())
    (output / 'runs.jsonl').write_text(json.dumps(last, ensure_ascii=False, separators=(',', ':')) + '\n')
    dump(output / 'summary.json', {
        'window': window, 'run_id': run_id, 'status': last['status'], 'error': last['error'],
        'attempts': len(attempts), 'requests': sum(len(row['calls']) for row in attempts),
        'format_errors': last['format_errors'], **score_row(last, context, decisions),
    })


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    retry_remaining(parser.parse_args().output)
