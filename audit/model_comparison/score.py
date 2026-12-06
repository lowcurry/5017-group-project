"""Reproduce paired verification, decision outcomes and costs from captured reports."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal
import json
from pathlib import Path
from statistics import median
import sys

from run import HERE, HOLDOUT, LEGACY, MODELS, ROOT, STRUCTURED, WINDOWS, csv_rows, dump, file_digest, inputs, load

sys.path[:0] = [str(ROOT / 'audit' / 'evidence_recovery'),
                str(ROOT / 'baseline' / 'audit' / 'decision_replay_20261112')]
from curve_audit.beehears_adapter import MODEL as BEEHEARS_MODEL
from curve_audit.current_study import digest, score_report
from curve_audit.current_verify import publish_verified, verify_v2
from recovery import publish_with_recovery
from replay import action, outcome

RULES = {'H02': {'S1': 'share_direction', 'S2': 'peak_follow_up_hour'},
         'H03': {'S2': 'concentration_alert'}}
VIEWS = ('verification', 'recovery')
QUOTE_SLOTS = {'H01': 'S2', 'H02': 'S3'}


def write_csv(path, rows):
    with path.open('w', encoding='utf-8', newline='') as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def score_run(row, context, reviewed_actions):
    primary, secondary, tasks, references, _ = context
    task = tasks[row['task_id']]
    report = row['report']
    source_hash = digest(primary)
    raw_score = score_report(primary, task, report, references)
    checked = verify_v2(primary, secondary, task, report, expected_primary_sha256=source_hash)
    verified = publish_verified(primary, task, report, checked)[0]
    recovery = publish_with_recovery(primary, secondary, task, report, expected_primary_sha256=source_hash)
    publications = {'verification': verified, 'recovery': recovery['published']}
    published = {}
    decisions = []
    for path, released in publications.items():
        scored = score_report(primary, task, released, references)
        states = {slot['slot_id']: slot['state'] for slot in scored['slots']}
        kept = {claim['slot_id']: claim for claim in released['claims']}
        published[path] = {'correct': sum(states[s] == 'correct' for s in kept),
                           'incorrect': sum(states[s] != 'correct' for s in kept)}
        for slot, rule in RULES.get(row['task_id'], {}).items():
            case = reviewed_actions[row['run_id'] + '_' + slot]
            reference = next(r for r in references if (r['task_id'], r['slot_id']) == (row['task_id'], slot))
            expected = action(rule, {**reference['result'], 'status': 'supported'})
            if expected is None or (rule, expected) != (case['rule'], case['reference_action']):
                raise ValueError(f'Frozen reviewed action mismatch in {row["window"]}/{case["case_id"]}')
            prediction = action(rule, kept.get(slot))
            decisions.append({'window': row['window'], 'model': row['model'], 'group': row['group'],
                              'run_id': row['run_id'], 'case_id': case['case_id'], 'path': path, 'rule': rule,
                              'expected': expected, 'action': prediction, 'outcome': outcome(prediction, expected)})
    quote = None
    slot = QUOTE_SLOTS.get(row['task_id'])
    if slot is not None:
        raw_claim = next((c for c in report['claims'] if c['slot_id'] == slot), {})
        reference = next(r for r in references if (r['task_id'], r['slot_id']) == (row['task_id'], slot))
        result = next(r for r in raw_score['slots'] if r['slot_id'] == slot)
        released = any(c['slot_id'] == slot for c in recovery['published']['claims'])
        check = recovery['v2'].get(raw_claim.get('claim_id'), result['replay'])
        quote = {**{name: row[name] for name in ('model', 'window', 'run_id', 'group', 'task_id')},
                 'slot_id': slot, 'raw_state': result['state'], 'released': released,
                 'replay_reason': check['reason'], 'submitted_value': raw_claim.get('value'),
                 'reference_value': reference['result']['value'], 'submitted_unit': raw_claim.get('unit'),
                 'reference_unit': reference['result']['unit']}
    return raw_score['counts'], published, decisions, quote


def token_counts(calls):
    usage = [call['usage'] for call in calls if call['usage'] is not None]
    return {'attempted_calls': len(calls), 'known_usage_calls': len(usage), 'unknown_usage_calls': len(calls) - len(usage),
            'input_tokens': sum(call['input_tokens'] for call in usage),
            'cached_input_tokens': sum(call['cached_input_tokens'] for call in usage),
            'output_tokens': sum(call['output_tokens'] for call in usage)}


def list_cost(tokens, tariff):
    cached = tokens['cached_input_tokens']
    return (Decimal(tokens['input_tokens'] - cached) * Decimal(tariff['input']) +
            Decimal(cached) * Decimal(tariff['cached_input']) +
            Decimal(tokens['output_tokens']) * Decimal(tariff['output'])) / 1_000_000


def formatted(value):
    return f'{value:.8f}'


def group_rows(captures, decisions, costs, review_cost, observed, path='recovery'):
    if not captures:
        raise ValueError('Expected a nonempty capture cohort')
    usage = token_counts([call for row in captures for call in row['calls']])
    correct = sum(row['published'][path]['correct'] for row in captures)
    answerable = sum(row['raw']['answerable'] for row in captures)
    reproducible = sum(row['raw']['reproducible_correct'] for row in captures)
    d = Counter(row['outcome'] for row in decisions if row['path'] == path)
    fpr_cases = [row for row in decisions if row['path'] == path and row['rule'] == 'concentration_alert'
                 and row['expected'] == 'no_alert' and row['action'] is not None]
    elapsed = [row['wall_seconds'] for row in captures if row['wall_seconds'] is not None]
    api = list_cost(usage, costs) if costs is not None else None
    labor = review_cost * d['deferred']
    return {
        'scheduled_reports': len(captures), 'completed_reports': sum(row['status'] == 'completed' for row in captures),
        'answerable_claims': answerable, 'raw_correct': sum(row['raw']['correct'] for row in captures),
        'raw_correct_reproducible': reproducible, 'published_correct': correct,
        'published_incorrect': sum(row['published'][path]['incorrect'] for row in captures),
        'correct_auto_decisions': d['correct'], 'referrals': d['deferred'], 'auto_errors': d['wrong'],
        'scheduled_decisions': sum(d.values()),
        'false_alerts': sum(r['outcome'] == 'wrong' for r in fpr_cases), 'automatic_negative_alerts': len(fpr_cases),
        'median_report_seconds': round(median(elapsed), 3) if elapsed else None, **usage,
        'api_list_cny_known_usage': formatted(api) if api is not None else None, 'api_actual_cny': observed,
        'api_list_per_correct_release_cny': formatted(api / correct) if api is not None and correct else None,
        'labor_estimate_cny': formatted(labor),
        'api_list_plus_labor_estimate_cny': formatted(api + labor) if api is not None else None,
    }


def score(archive, output):
    manifest = load(archive / 'manifest.json')
    protocol = manifest.get('protocol', LEGACY)
    if protocol not in (LEGACY, STRUCTURED):
        raise ValueError('Unknown captured model protocol')
    for name, expected in manifest['files'].items():
        if file_digest(ROOT / name) != expected:
            raise ValueError(f'Frozen input differs: {name}')
    costs = load(HERE / 'cost_basis.json')
    hourly = Decimal(costs['labor_hkd_per_hour']) * Decimal(costs['cny_per_hkd'])
    observed_timing = load(HOLDOUT / 'human-timing-observed.json')['observations']
    total_seconds = sum(Decimal(str(row['seconds'])) for row in observed_timing)
    average = total_seconds / len(observed_timing)
    labor_per_case = hourly * average / 3600
    contexts = {window: inputs(window) for window in WINDOWS}
    actions = {window: {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')} for window in WINDOWS}
    capture_models = (*MODELS, BEEHEARS_MODEL)
    expected = {(window, model, spec['run_id']): spec for window in WINDOWS for model in capture_models
                if manifest['origins'].get(model, 'not_run') != 'not_run' for spec in contexts[window][-1]}
    rows = [json.loads(line) for line in (archive / 'runs.jsonl').read_text(encoding='utf-8').splitlines()]
    runs = []
    decisions = []
    call_rows = []
    quotes = []
    seen = set()
    for row in rows:
        key = row['window'], row['model'], row['run_id']
        if (key in seen or key not in expected or any(row[k] != v for k, v in expected[key].items()) or
                row['origin'] != manifest['origins'][row['model']] or row.get('protocol', LEGACY) != protocol):
            raise ValueError(f'Unexpected or duplicate capture: {key}')
        seen.add(key)
        raw, published, evaluated, quote = score_run(row, contexts[row['window']], actions[row['window']])
        decisions.extend(evaluated)
        if quote:
            quotes.append(quote)
        runs.append({**row, 'raw': raw, 'published': published})
        for call in row['calls']:
            usage = call['usage'] or {}
            call_rows.append({k: row[k] for k in ('model','window','run_id','group','status')} | {
                'call': call['index'], 'state': call['state'], 'observed_model': call.get('model_observed'),
                'response_id': call.get('response_id'), 'latency_seconds': call.get('latency_seconds'),
                **{k: usage.get(k) for k in ('input_tokens','cached_input_tokens','output_tokens')},
            })
    if seen != expected.keys():
        raise ValueError(f'Missing {len(expected.keys() - seen)} scheduled results')
    billing = load(archive / 'billing-observed.json') if (archive / 'billing-observed.json').exists() else {}
    if manifest['origins'].get('deepseek-flash') == 'archived':
        billing['deepseek-flash'] = {'cny': load(HOLDOUT / 'billing-reconciliation.json')['recorded_charge'],
                                     'source': 'Archived platform invoice, reconciled to token ledger'}
    records = {}
    by_window = []
    groups = []
    for model in capture_models:
        selected = [r for r in runs if r['model'] == model]
        selected_decisions = [r for r in decisions if r['model'] == model]
        if not selected:
            continue
        tariff = None if model == BEEHEARS_MODEL else costs['api_tariffs_cny_per_million_tokens'][model]
        observed = billing.get(model, {}).get('cny')
        records[model] = {'origin': manifest['origins'][model],
                          'run_failures': dict(Counter(r['error'] for r in selected if r['status'] != 'completed')),
                          'billing_source': billing.get(model, {}).get('source'),
                          **{path: group_rows(selected, selected_decisions, tariff, labor_per_case, observed, path)
                             for path in VIEWS}}
        for group in ('G', 'E'):
            groups.append({'model': model, 'group': group, **group_rows([r for r in selected if r['group'] == group],
                           [r for r in selected_decisions if r['group'] == group], tariff, labor_per_case, None)})
        for window in WINDOWS:
            for path in VIEWS:
                by_window.append({'model': model, 'window': window, 'path': path, **group_rows(
                    [r for r in selected if r['window'] == window], [r for r in selected_decisions if r['window'] == window],
                    tariff, labor_per_case, None, path)})
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / 'by-window.csv', by_window)
    write_csv(output / 'by-prompt.csv', groups)
    write_csv(output / 'decisions.csv', decisions)
    write_csv(output / 'requests.csv', call_rows)
    write_csv(output / 'quote-slots.csv', quotes)
    dump(output / 'summary.json', {**({'protocol': protocol} if protocol == STRUCTURED else {}),
         'models': records, 'windows': list(WINDOWS), 'run_count': len(rows),
         'cost_basis': costs, 'labor_cny_per_hour': str(hourly), 'seconds_per_referral_assumed': str(average),
         'observed_review_count': len(observed_timing), 'observed_review_seconds': str(total_seconds),
         'estimated_cny_per_referral': formatted(labor_per_case), 'observed_time_valued_cny': formatted(labor_per_case * len(observed_timing)),
         'scope': 'Frozen structured claims and downstream decisions. Free-form prose was not re-annotated.'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    score(args.archive, args.output)


if __name__ == '__main__':
    main()
