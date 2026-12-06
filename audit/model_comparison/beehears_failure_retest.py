"""Replay archived submission and input-reservation failures independently."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path

from beehears_budget_supplement import score_row
from budget_retest import RetestBudget
from run import HOLDOUT, LEGACY, ROOT, STRUCTURED, csv_rows, dump, file_digest, inputs, live_capture, load
from curve_audit.beehears_adapter import EFFORT, ENDPOINT, MODEL
from curve_audit.beehears_report_adapter import BufferedBeeHearsAdapter, ReportObjectBeeHearsAdapter

SUBMISSION_STOP = 'ValueError: Submission repair exhausted'


def repair_kind(row):
    if row['error'] == SUBMISSION_STOP:
        return 'submission'
    if row['status'] != 'completed' and any(
        call['usage'] is not None and call['usage']['input_tokens'] > call['input_upper_bound']
        for call in row['calls']
    ):
        return 'input_reserve'
    return None


def rerun(archive, output, *, use_schema):
    if not os.environ.get('BEEHEARS_API_KEY'):
        raise ValueError('Load BEEHEARS_API_KEY from the local private configuration')
    manifest = load(archive / 'manifest.json')
    if (manifest['origins'] != {MODEL: 'live'} or manifest['protocol'] != LEGACY or
            manifest['thinking'] != EFFORT):
        raise ValueError('Expected an archived GPT holdout capture with the original request format')
    for name, expected in manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')
    original = [json.loads(line) for line in (archive / 'runs.jsonl').read_text().splitlines()]
    selected = [(row, repair_kind(row)) for row in original if repair_kind(row)]
    if not selected:
        raise ValueError('No submission or input-reservation failures in the archive')

    contexts = {window: inputs(window) for window in dict.fromkeys(row['window'] for row, _ in selected)}
    actions = {window: {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')}
               for window in contexts}
    schedule = {(window, row['run_id']): row for window, context in contexts.items() for row in context[-1]}
    for row, _ in selected:
        spec = schedule[row['window'], row['run_id']]
        if row['model'] != MODEL or any(row[name] != value for name, value in spec.items()):
            raise ValueError('Source row does not match the frozen schedule')
    config = manifest['budget']
    budget = RetestBudget([], Decimal('0.15'))
    output.mkdir(parents=True, exist_ok=False)
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'model': MODEL, 'thinking': EFFORT,
        'endpoint': ENDPOINT, 'source_runs_sha256': file_digest(archive / 'runs.jsonl'),
        'budget': config, 'files': manifest['files'], 'api_schema_requested': use_schema,
        'implementation': {name: file_digest(ROOT / name) for name in (
            'audit/model_comparison/beehears_failure_retest.py',
            'baseline/curve_audit/beehears_report_adapter.py', 'baseline/curve_audit/structured_runner.py',
            'baseline/curve_audit/beehears_adapter.py', 'baseline/curve_audit/current_runner.py')},
        'schedule': [{'window': row['window'], 'run_id': row['run_id'], 'repair': kind}
                     for row, kind in selected],
    })
    cases = []
    extra_attempts = []
    with (output / 'runs.jsonl').open('x', encoding='utf-8') as captured:
        for source, kind in selected:
            if budget.stop:
                break
            window, run_id = source['window'], source['run_id']
            context = contexts[window]
            spec = schedule[window, run_id]
            if kind == 'input_reserve':
                mode = 'legacy_with_added_input_reserve'
                row = live_capture(window, MODEL, spec, context, config,
                                   adapter=BufferedBeeHearsAdapter(budget))
            else:
                mode = 'direct_report_schema' if use_schema else 'direct_report_local_validation'
                row = live_capture(window, MODEL, spec, context, config, protocol=STRUCTURED,
                                   adapter=ReportObjectBeeHearsAdapter(budget, use_schema=use_schema))
                if use_schema and row['error'] == 'RuntimeError: BeeHears HTTP 400; no implicit retry' and not budget.stop:
                    extra_attempts.append({**row, 'repair_mode': mode})
                    mode = 'direct_report_local_validation'
                    row = live_capture(window, MODEL, spec, context, config, protocol=STRUCTURED,
                                       adapter=ReportObjectBeeHearsAdapter(budget, use_schema=False))
            row['repair_mode'] = mode
            captured.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
            captured.flush()
            cases.append({
                'window': window, 'run_id': run_id, 'repair_mode': mode, 'status': row['status'],
                'error': row['error'], 'format_errors': row['format_errors'],
                'requests': len(row['calls']), **score_row(row, context, actions[window]),
            })
            print(f'{window} {run_id} {mode}: {row["status"]}' + (f' ({row["error"]})' if row['error'] else ''), flush=True)
    dump(output / 'fallback-attempts.json', extra_attempts)
    dump(output / 'experiment-budget.json', budget.snapshot())
    dump(output / 'summary.json', {
        'scheduled': len(selected), 'captured': len(cases),
        'completed': sum(item['status'] == 'completed' for item in cases),
        'correct_releases': sum(item['correct_releases'] for item in cases),
        'answerable': sum(item['answerable'] for item in cases), 'cases': cases,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--use-schema', action='store_true',
                        help='Send JSON Schema after verifying that the BeeHears route supports it')
    args = parser.parse_args()
    rerun(args.archive, args.output, use_schema=args.use_schema)


if __name__ == '__main__':
    main()
