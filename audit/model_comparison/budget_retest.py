"""Recapture frozen holdout cases with configurable input and output budgets."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random

from beehears_experiment import ExperimentBudget, credits
from beehears_budget_supplement import score_row
from curve_audit.bailian_adapter import BASE_URL, BailianAdapter
from curve_audit.beehears_adapter import ENDPOINT, EFFORT, MODEL, BeeHearsAdapter
from curve_audit.budget_guard import BudgetExceeded
from run import HOLDOUT, LEGACY, ROOT, SEED, WINDOWS, csv_rows, dump, file_digest, inputs, live_capture, load
from score import score

QWEN = 'qwen3.8-flash'
CONSECUTIVE_UNKNOWN_CALL_LIMIT = 4


class RetestBudget(ExperimentBudget):
    price = staticmethod(credits)

    def __init__(self, prior_calls, ceiling=Decimal('0.70')):
        super().__init__(ceiling)
        self.unknown_calls = 0
        self.consecutive_unknown_calls = 0
        for call in prior_calls:
            usage = call['usage']
            if usage is None:
                self.uncertain += self.price(call['input_upper_bound'], 0, call['output_cap'])
                self.unknown_calls += 1
            else:
                self.known += self.price(usage['input_tokens'], usage['cached_input_tokens'], usage['output_tokens'])

    def reserve(self, input_bound, output_cap):
        amount = self.price(input_bound, 0, output_cap)
        with self.lock:
            if self.stop:
                raise BudgetExceeded(self.stop)
            if self.known + self.uncertain + self.pending + amount > self.ceiling:
                self.stop = 'BeeHears experiment credit ceiling reached'
                raise BudgetExceeded(self.stop)
            self.pending += amount
        return amount

    def settle(self, reservation, usage):
        with self.lock:
            self.pending -= reservation
            if usage is not None:
                self.consecutive_unknown_calls = 0
                self.known += self.price(usage['input_tokens'], usage['cached_input_tokens'], usage['output_tokens'])
            else:
                self.uncertain += reservation
                self.unknown_calls += 1
                self.consecutive_unknown_calls += 1
                if self.consecutive_unknown_calls >= CONSECUTIVE_UNKNOWN_CALL_LIMIT:
                    self.stop = 'BeeHears stopped after four consecutive unknown-usage calls'

    def snapshot(self):
        return super().snapshot() | {'unknown_usage_calls': self.unknown_calls,
                                     'consecutive_unknown_usage_limit': CONSECUTIVE_UNKNOWN_CALL_LIMIT}


def load_prior_rows(prior, model, config, source_manifest, plan):
    prior_manifest = load(prior / 'manifest.json')
    if (prior_manifest['origins'] != {model: 'live'} or
            prior_manifest['files'] != source_manifest['files'] or
            any(prior_manifest['budget'][key] != config[key] for key in prior_manifest['budget'])):
        raise ValueError('Prior archive does not match the retest model, inputs and budget')
    rows = [json.loads(line) for line in (prior / 'runs.jsonl').read_text().splitlines()]
    expected = {(window, spec['run_id']): spec for window, spec in plan}
    seen = set()
    for row in rows:
        key = row['window'], row['run_id']
        if (key not in expected or key in seen or row['model'] != model or
                any(row[name] != value for name, value in expected[key].items())):
            raise ValueError(f'Unexpected prior report: {key}')
        seen.add(key)
    earlier_attempts = load(prior / 'transport-attempts.json') if (prior / 'transport-attempts.json').exists() else []
    return rows, earlier_attempts


def transport_failure(row):
    return row['status'] != 'completed' and any(call['usage'] is None for call in row['calls'])


def has_output_violation(row):
    return row['status'] != 'completed' and any(
        call['usage'] is not None and call['usage']['output_tokens'] > call['output_cap']
        for call in row['calls']
    )


def output_failure_plan(archive, config, source_manifest, plan):
    manifest = load(archive / 'manifest.json')
    old_config = manifest['budget']
    if (manifest['origins'] != {MODEL: 'live'} or manifest['protocol'] != LEGACY or
            manifest['thinking'] != EFFORT or manifest['files'] != source_manifest['files']):
        raise ValueError('Expected a scored GPT archive with the same frozen tasks and request settings')
    if (old_config['input_tokens'] != config['input_tokens'] or
            old_config['model_calls'] != config['model_calls'] or
            old_config['per_call_output'] >= config['per_call_output']):
        raise ValueError('Keep the original input and call limits, and raise the per-call output limit')
    rows, _ = load_prior_rows(archive, MODEL, old_config, source_manifest, plan)
    if len(rows) != len(plan) or not (archive / 'summary.json').is_file():
        raise ValueError('Expected all scheduled source cases and a score summary')
    selected = {(row['window'], row['run_id']) for row in rows if has_output_violation(row)}
    if not selected:
        raise ValueError('No failed report had a recorded per-call output violation')
    return [(window, spec) for window, spec in plan if (window, spec['run_id']) in selected]


def score_output_retest(output, rows, contexts, scheduled):
    actions = {window: {case['case_id']: case for case in csv_rows(HOLDOUT / window / 'decisions.csv')}
               for window in {row['window'] for row in rows}}
    cases = []
    for row in rows:
        window = row['window']
        values = [call['usage']['output_tokens'] for call in row['calls'] if call['usage'] is not None]
        cases.append({
            'window': window, 'run_id': row['run_id'], 'status': row['status'], 'error': row['error'],
            'requests': len(row['calls']), 'max_reported_output_per_call': max(values, default=0),
            'total_reported_output': sum(values), 'output_cap_violation': has_output_violation(row),
            **score_row(row, contexts[window], actions[window]),
        })
    dump(output / 'summary.json', {
        'scope': 'Targeted replays of prior provider-reported output violations.',
        'scheduled': scheduled, 'captured': len(rows),
        'completed': sum(row['status'] == 'completed' for row in rows),
        'correct_releases': sum(case['correct_releases'] for case in cases),
        'failures': dict(Counter(row['error'] for row in rows if row['error'])),
        'cases': cases,
    })


def retest(output, model, input_tokens, workers, prior=None, *,
           output_tokens=None, per_call_output=None, retry_output_from=None):
    if retry_output_from is not None and (model != MODEL or prior is not None):
        raise ValueError('Output-cap supplements require GPT and a separate fresh capture')
    if model == MODEL:
        if not os.environ.get('BEEHEARS_API_KEY'):
            raise ValueError('BEEHEARS_API_KEY is missing')
        provider = {'provider': 'BeeHears', 'endpoint': ENDPOINT, 'thinking': EFFORT}
    else:
        if (not os.environ.get('DASHSCOPE_API_KEY') or
                not BASE_URL.fullmatch(os.environ.get('DASHSCOPE_BASE_URL', '').rstrip('/'))):
            raise ValueError('Missing Bailian Beijing API credentials')
        budget = None
        adapter = BailianAdapter(QWEN)
        provider = {'provider': 'Bailian Beijing', 'thinking': 'disabled'}

    config_file = ROOT / 'baseline/config/current_model.flash.json'
    config = load(config_file)
    original_input = config['input_tokens']
    if type(input_tokens) is not int or not original_input < input_tokens <= 100_000:
        raise ValueError('Choose an input cap above the original and at most 100,000')
    config['input_tokens'] = input_tokens
    changes = {'output_tokens': output_tokens, 'per_call_output': per_call_output}
    config.update({name: value for name, value in changes.items() if value is not None})
    if not 16 <= config['per_call_output'] <= config['output_tokens'] <= 48000:
        raise ValueError('Choose 16 <= per-call output <= report output <= 48,000')
    config['total_tokens'] = config['input_tokens'] + config['output_tokens']

    contexts = {window: inputs(window) for window in WINDOWS}
    plan = [(window, spec) for window in WINDOWS for spec in contexts[window][-1]]
    random.Random(SEED).shuffle(plan)
    archive = Path('beehears_results' if model == MODEL else 'results')
    comparison = Path(__file__).resolve().parent
    source_manifest = load(comparison / archive / 'manifest.json')
    for name, expected in source_manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')

    if retry_output_from is not None:
        plan = output_failure_plan(retry_output_from, config, source_manifest, plan)
    previous, transport_attempts = load_prior_rows(prior, model, config, source_manifest, plan) if prior else ([], [])
    retried_keys = {(row['window'], row['run_id']) for row in transport_attempts}
    prior_complete = {}
    for row in previous:
        key = row['window'], row['run_id']
        if model == MODEL and transport_failure(row) and key not in retried_keys:
            transport_attempts.append(row)
            retried_keys.add(key)
        else:
            prior_complete[key] = row
    if model == MODEL:
        prior_calls = [call for row in [*prior_complete.values(), *transport_attempts] for call in row['calls']]
        ceiling = Decimal('0.20') if retry_output_from else Decimal('0.70')
        budget = RetestBudget(prior_calls, ceiling)
        adapter = BeeHearsAdapter(budget)
    remaining = [(window, spec) for window, spec in plan if (window, spec['run_id']) not in prior_complete]
    remaining.sort(key=lambda entry: (entry[0], entry[1]['run_id']) not in retried_keys)

    output.mkdir(parents=True, exist_ok=False)
    records = output / 'records'
    records.mkdir()
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'origins': {model: 'live'},
        **provider, 'protocol': LEGACY, 'windows': list(WINDOWS), 'workers': workers, 'seed': SEED,
        'original_archive': str(archive), 'original_budget': source_manifest['budget'],
        'original_runs_sha256': file_digest(comparison / archive / 'runs.jsonl'),
        **({'output_retest_of_runs_sha256': file_digest(retry_output_from / 'runs.jsonl'),
            'output_retest_of_budget': load(retry_output_from / 'manifest.json')['budget']}
           if retry_output_from else {}),
        'budget': {name: config[name] for name in ('input_tokens', 'output_tokens', 'total_tokens',
                                                  'model_calls', 'per_call_output')},
        'files': source_manifest['files'],
        'carried_forward_reports': len(prior_complete),
        'continued_from_runs_sha256': file_digest(prior / 'runs.jsonl') if prior else None,
        'implementation': {name: file_digest(ROOT / name) for name in (
            'audit/model_comparison/budget_retest.py', 'audit/model_comparison/run.py',
            'baseline/curve_audit/bailian_adapter.py', 'baseline/curve_audit/beehears_adapter.py',
            'baseline/curve_audit/current_runner.py')},
        'live_schedule': [{'window': window, 'model': model, **spec} for window, spec in plan],
    })

    def capture(entry):
        window, spec = entry
        row = live_capture(window, model, spec, contexts[window], config, adapter=adapter)
        dump(records / f'{window}__{spec["run_id"]}.json', row)
        print(f'{model} {window} {spec["run_id"]}: {row["status"]}' +
              (f' ({row["error"]})' if row['error'] else ''), flush=True)
        return row

    rows = list(prior_complete.values())
    for row in rows:
        dump(records / f'{row["window"]}__{row["run_id"]}.json', row)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(remaining), workers):
            if budget is not None and budget.stop:
                break
            batch = list(pool.map(capture, remaining[start:start + workers]))
            for row in batch:
                key = row['window'], row['run_id']
                if budget is not None and transport_failure(row) and key not in retried_keys and not budget.stop:
                    transport_attempts.append(row)
                    retried_keys.add(key)
                    spec = next(spec for window, spec in plan if (window, spec['run_id']) == key)
                    row = capture((key[0], spec))
                rows.append(row)
            if budget is not None:
                dump(output / 'experiment-budget.json', budget.snapshot())
                dump(output / 'transport-attempts.json', transport_attempts)
    with (output / 'runs.jsonl').open('x', encoding='utf-8') as stream:
        for row in sorted(rows, key=lambda item: (item['window'], item['run_id'])):
            stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')
    complete = len(rows) == len(plan)
    if retry_output_from is not None:
        score_output_retest(output, rows, contexts, len(plan))
    elif complete:
        score(output, output)
    print(f'{model}: archived {len(rows)}/{len(plan)} scheduled reports', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=(QWEN, MODEL), required=True)
    parser.add_argument('--input-tokens', type=int, default=64000)
    parser.add_argument('--output-tokens', type=int, help='Cumulative output budget per report')
    parser.add_argument('--per-call-output', type=int, help='Output ceiling sent to the API for each call')
    parser.add_argument('--retry-output-from', type=Path, help='Rerun only reports with a recorded per-call output violation')
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=4)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--continue-from', type=Path, help='Carry forward archived reports from a stopped retest')
    args = parser.parse_args()
    retest(args.output, args.model, args.input_tokens, args.workers, args.continue_from,
           output_tokens=args.output_tokens, per_call_output=args.per_call_output,
           retry_output_from=args.retry_output_from)


if __name__ == '__main__':
    main()
