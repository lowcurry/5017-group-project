"""Recapture a full holdout cohort with a common configurable input budget."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random

from beehears_experiment import ExperimentBudget
from curve_audit.bailian_adapter import BASE_URL, BailianAdapter
from curve_audit.beehears_adapter import ENDPOINT, EFFORT, MODEL, BeeHearsAdapter
from run import HOLDOUT, LEGACY, ROOT, SEED, WINDOWS, dump, file_digest, inputs, live_capture, load
from score import score

QWEN = 'qwen3.8-flash'


def retest(output, model, input_tokens, workers):
    if model == MODEL:
        if not os.environ.get('BEEHEARS_API_KEY'):
            raise ValueError('BEEHEARS_API_KEY is missing')
        budget = ExperimentBudget(Decimal('0.70'))
        adapter = BeeHearsAdapter(budget)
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
    config['total_tokens'] += input_tokens - original_input

    contexts = {window: inputs(window) for window in WINDOWS}
    plan = [(window, spec) for window in WINDOWS for spec in contexts[window][-1]]
    random.Random(SEED).shuffle(plan)
    archive = Path('beehears_results' if model == MODEL else 'results')
    comparison = Path(__file__).resolve().parent
    source_manifest = load(comparison / archive / 'manifest.json')
    for name, expected in source_manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')

    output.mkdir(parents=True, exist_ok=False)
    records = output / 'records'
    records.mkdir()
    dump(output / 'manifest.json', {
        'started_utc': datetime.now(timezone.utc).isoformat(), 'origins': {model: 'live'},
        **provider, 'protocol': LEGACY, 'windows': list(WINDOWS), 'workers': workers, 'seed': SEED,
        'original_archive': str(archive), 'original_budget': source_manifest['budget'],
        'original_runs_sha256': file_digest(comparison / archive / 'runs.jsonl'),
        'budget': {name: config[name] for name in ('input_tokens', 'output_tokens', 'total_tokens',
                                                  'model_calls', 'per_call_output')},
        'files': source_manifest['files'],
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

    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(plan), workers):
            if budget is not None and budget.stop:
                break
            rows.extend(pool.map(capture, plan[start:start + workers]))
            if budget is not None:
                dump(output / 'experiment-budget.json', budget.snapshot())
    with (output / 'runs.jsonl').open('x', encoding='utf-8') as stream:
        for row in sorted(rows, key=lambda item: (item['window'], item['run_id'])):
            stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')
    complete = len(rows) == len(plan)
    if complete:
        score(output, output)
    print(f'{model}: archived {len(rows)}/{len(plan)} scheduled reports; scored={complete}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=(QWEN, MODEL), required=True)
    parser.add_argument('--input-tokens', type=int, default=64000)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=4)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    retest(args.output, args.model, args.input_tokens, args.workers)


if __name__ == '__main__':
    main()
