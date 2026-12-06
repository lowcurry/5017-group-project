"""Capture a model comparison on the original reviewed holdout schedule."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOLDOUT = ROOT / 'audit' / 'holdout_validation'
sys.path.insert(0, str(ROOT / 'baseline'))

from curve_audit.bailian_adapter import BASE_URL, MODELS as QWEN, BailianAdapter
from curve_audit.budget_guard import BudgetLimits
from curve_audit.current_runner import agent_run
from curve_audit.current_study import reference_candidates
from curve_audit.deepseek_adapter import DeepSeekAdapter
from curve_audit.structured_runner import PROTOCOL as STRUCTURED, agent_run as structured_agent_run

WINDOWS = ('2023-06-15', '2023-10-23', '2024-01-11')
MODELS = ('deepseek-flash', *QWEN)
SEED = 5017
LEGACY = 'legacy'


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def dump(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def csv_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def inputs(window):
    folder = HOLDOUT / window
    primary, secondary, tasks, schedule = [load(folder / f'{name}.json') for name in ('primary', 'secondary', 'tasks', 'schedule')]
    refs = reference_candidates(primary, tasks)
    if refs != reference_candidates(secondary, tasks) or set(load(folder / 'review-digests.json')) != {'A', 'B'}:
        raise ValueError(f'{window}: unable to verify the two-source reference and review digests')
    task_ids = {task['task_id'] for task in tasks}
    expected = {(task, group, repetition) for task in task_ids for group in ('G', 'E') for repetition in (1, 2, 3)}
    if len(task_ids) != 3 or len(schedule) != 18 or len({row['run_id'] for row in schedule}) != 18 or {
        (row['task_id'], row['group'], row['repetition']) for row in schedule
    } != expected:
        raise ValueError(f'{window}: incomplete frozen schedule')
    return primary, secondary, {task['task_id']: task for task in tasks}, refs, schedule


def archived_deepseek(window, schedule):
    runs = {row['run_id']: row for row in load(HOLDOUT / window / 'runs.json')}
    if runs.keys() != {row['run_id'] for row in schedule}:
        raise ValueError(f'{window}: archived runs do not cover schedule')
    attempts = csv_rows(HOLDOUT / 'day-token-usage.csv')
    selected = ('initial', 'retry') if window == WINDOWS[0] else ('holdout_' + window.replace('-', ''),)
    # The original archived study retried several June cases after failed requests.
    # Keep both attempts in the usage ledger, once each; outcomes use the archived final report.
    for spec in schedule:
        row = runs[spec['run_id']]
        ledger = []
        for call in attempts:
            if call['attempt'] not in selected or call['run_id'] != spec['run_id']:
                continue
            usage = None
            if call['input_tokens'] and call['output_tokens']:
                usage = {key: int(call[key]) for key in ('input_tokens', 'output_tokens', 'cached_input_tokens', 'total_tokens')}
            ledger.append({'attempt': call['attempt'], 'index': int(call['call_index']),
                           'state': call['call_state'], 'usage': usage,
                           'model_observed': call['models_observed_in_run'] or None})
        if not ledger:
            raise ValueError(f'{window}/{spec["run_id"]}: no archived model calls')
        yield {**spec, 'window': window, 'model': 'deepseek-flash', 'origin': 'archived',
               'status': row['status'], 'error': None, 'report': row['report'], 'wall_seconds': None, 'calls': ledger}


def live_capture(window, model, spec, context, config, protocol=LEGACY, *, adapter=None):
    primary, _, tasks, _, _ = context
    if adapter is None:
        adapter = DeepSeekAdapter(model) if model == 'deepseek-flash' else BailianAdapter(model)
    limits = BudgetLimits(**{key: config[key] for key in ('input_tokens', 'output_tokens', 'total_tokens', 'model_calls')})
    run_agent = structured_agent_run if protocol == STRUCTURED else agent_run
    captured = run_agent(primary, tasks[spec['task_id']], spec['group'], adapter, limits,
                         per_call_output=config['per_call_output'])
    trace = captured['trace']
    calls = []
    for index, call in enumerate(captured['ledger']['calls']):
        meta = trace[index]['metadata'] if index < len(trace) else {}
        calls.append({**call, 'index': index + 1, 'response_id': meta.get('response_id', call.get('response_id')),
                      'model_observed': meta.get('model', call.get('model_observed')),
                      'finish_reason': meta.get('status'), 'system_fingerprint': meta.get('system_fingerprint'),
                      'provider_usage': meta.get('usage')})
    return {**spec, 'window': window, 'model': model, 'origin': 'live', 'status': captured['status'],
            'error': captured['error'], 'report': captured['report'], 'wall_seconds': round(captured['wall_seconds'], 6),
            'calls': calls, 'tool_budget_rejections': captured['tool_budget_rejections'],
            'protocol': protocol, 'format_errors': captured.get('format_errors', [])}


def file_digest(path):
    return sha256(path.read_bytes()).hexdigest()


def collect(output, live, use_archive, workers, protocol=LEGACY):
    if not live and not use_archive:
        raise ValueError('Select at least one live model or the archived DeepSeek cohort')
    if protocol not in (LEGACY, STRUCTURED):
        raise ValueError('Unknown model protocol')
    if protocol == STRUCTURED and (use_archive or not live <= set(QWEN)):
        raise ValueError('The structured protocol requires live Bailian models only')
    if use_archive and 'deepseek-flash' in live:
        raise ValueError('Choose either a live or an archived DeepSeek cohort')
    if live.intersection(QWEN) and (not os.environ.get('DASHSCOPE_API_KEY') or
            not BASE_URL.fullmatch(os.environ.get('DASHSCOPE_BASE_URL', '').rstrip('/'))):
        raise ValueError('Missing Bailian Beijing credentials or workspace base URL')
    if 'deepseek-flash' in live and not os.environ.get('DEEPSEEK_API_KEY'):
        raise ValueError('Missing DeepSeek credentials')
    contexts = {window: inputs(window) for window in WINDOWS}
    config_path = ROOT / 'baseline' / 'config' / 'current_model.flash.json'
    config = load(config_path)
    files = [config_path, *(HOLDOUT / window / f'{name}.json' for window in WINDOWS
                           for name in ('primary', 'secondary', 'schedule', 'tasks', 'review-digests'))]
    if use_archive:
        files.extend(HOLDOUT / window / 'runs.json' for window in WINDOWS)
        files.extend((HOLDOUT / 'day-token-usage.csv', HOLDOUT / 'billing-reconciliation.json'))
    plan = [(window, model, spec) for window in WINDOWS for spec in contexts[window][-1] for model in MODELS if model in live]
    random.Random(SEED).shuffle(plan)
    output.mkdir(parents=True, exist_ok=False)
    dump(output / 'manifest.json', {'started_utc': datetime.now(timezone.utc).isoformat(), 'windows': list(WINDOWS),
         'origins': {m: 'live' if m in live else 'archived' if m == 'deepseek-flash' and use_archive else 'not_run' for m in MODELS},
         'thinking': 'disabled', 'workers': workers, 'seed': SEED, 'protocol': protocol,
         'budget': {key: config[key] for key in ('input_tokens','output_tokens','total_tokens','model_calls','per_call_output')},
         'files': {str(path.relative_to(ROOT)): file_digest(path) for path in files},
         'implementation': {str(path.relative_to(ROOT)): file_digest(path) for path in (
             Path(__file__).resolve(), ROOT / 'baseline/curve_audit/bailian_adapter.py',
             ROOT / ('baseline/curve_audit/structured_runner.py' if protocol == STRUCTURED
                     else 'baseline/curve_audit/current_runner.py'))},
         'live_schedule': [{'window': w, 'model': m, **spec} for w, m, spec in plan]})
    journal = output / 'records'
    journal.mkdir()

    def save(record):
        path = journal / f'{record["window"]}__{record["model"]}__{record["run_id"]}.json'
        dump(path, record)

    if use_archive:
        for window, context in contexts.items():
            for row in archived_deepseek(window, context[-1]):
                save(row)

    def capture(entry):
        window, model, spec = entry
        row = live_capture(window, model, spec, contexts[window], config, protocol)
        save(row)
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(capture, entry) for entry in plan]
        for index, job in enumerate(as_completed(jobs), 1):
            row = job.result()
            print(f'{index}/{len(jobs)} {row["window"]} {row["model"]} {row["run_id"]}: {row["status"]}', flush=True)
    with (output / 'runs.jsonl').open('x', encoding='utf-8') as stream:
        for file in sorted(journal.glob('*.json')):
            stream.write(json.dumps(load(file), ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--live', action='append', choices=MODELS, default=[])
    parser.add_argument('--archived-deepseek', action='store_true')
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 9))
    parser.add_argument('--protocol', default=LEGACY, choices=(LEGACY, STRUCTURED),
                        help='structured sends report objects with strict JSON Schema to Bailian')
    args = parser.parse_args()
    collect(args.output, set(args.live), args.archived_deepseek, args.workers, args.protocol)


if __name__ == '__main__':
    main()
