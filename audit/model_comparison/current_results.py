"""Rebuild the maintained model and cost statistics from audited captures."""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path
import json

from beehears_experiment import credits
from beehears_transport_retest import archive_rows
from run import HERE, HOLDOUT, WINDOWS, csv_rows, dump, inputs, load
from score import group_rows, score_run, write_csv

QWEN = 'qwen3.8-flash'
GPT = 'gpt-6.2-sol'
RERUN = HERE / 'budget_retest_64000'
SUPPLEMENTS = tuple(HERE / name for name in (
    'beehears_output_retest_6144', 'beehears_failure_retest', 'beehears_transport_retest',
))


def keyed_capture(folder, model):
    rows = archive_rows(folder)
    by_key = {(row['window'], row['run_id']): row for row in rows}
    if len(by_key) != len(rows) or any(row['model'] != model for row in rows):
        raise ValueError(f'Unexpected or duplicate model captures in {folder.name}')
    return by_key


def selected_cohorts():
    qwen = keyed_capture(RERUN / QWEN, QWEN)
    gpt = keyed_capture(RERUN / GPT, GPT)
    if len(qwen) != 54 or qwen.keys() != gpt.keys():
        raise ValueError('The two model schedules do not match')
    replacements = []
    for archive in SUPPLEMENTS:
        for key, row in keyed_capture(archive, GPT).items():
            if key not in gpt:
                raise ValueError(f'Supplement {archive.name} includes an unplanned case: {key}')
            if row['status'] != 'completed':
                continue
            if gpt[key]['status'] == 'completed':
                raise ValueError(f'Supplement replaces a completed case: {key}')
            gpt[key] = row
            replacements.append({'window': key[0], 'run_id': key[1], 'archive': archive.name,
                                 'protocol': row['protocol']})
    return {QWEN: qwen, GPT: gpt}, replacements


def build(output):
    cohorts, replacements = selected_cohorts()
    contexts = {window: inputs(window) for window in WINDOWS}
    reviewed = {window: {row['case_id']: row for row in csv_rows(HOLDOUT / window / 'decisions.csv')}
                for window in WINDOWS}
    costs = load(HERE / 'cost_basis.json')
    hourly = Decimal(costs['labor_hkd_per_hour']) * Decimal(costs['cny_per_hkd'])
    reviews = load(HOLDOUT / 'human-timing-observed.json')['observations']
    review_seconds = sum(Decimal(str(row['seconds'])) for row in reviews) / len(reviews)
    per_referral = hourly * review_seconds / 3600

    models, by_window, per_case, by_decision = {}, [], [], []
    for model, by_case in cohorts.items():
        rows, decisions = [], []
        for (window, _), row in by_case.items():
            raw, published, evaluated, _ = score_run(row, contexts[window], reviewed[window])
            rows.append({**row, 'raw': raw, 'published': published})
            decisions.extend(evaluated)
            per_case.append({
                'model': model, 'window': window, 'run_id': row['run_id'], 'protocol': row['protocol'],
                'status': row['status'], 'answerable': raw['answerable'], 'raw_correct': raw['correct'],
                'published_correct': published['recovery']['correct'],
                'referrals': sum(r['outcome'] == 'deferred' for r in evaluated if r['path'] == 'recovery'),
                'automatic_errors': sum(r['outcome'] == 'wrong' for r in evaluated if r['path'] == 'recovery'),
            })
        by_decision.extend(decisions)
        tariff = costs['api_tariffs_cny_per_million_tokens'].get(model)
        models[model] = group_rows(rows, decisions, tariff, per_referral, None)
        for window in WINDOWS:
            metrics = group_rows([row for row in rows if row['window'] == window],
                                 [row for row in decisions if row['window'] == window], tariff,
                                 per_referral, None)
            by_window.append({'window': window, 'model': model, **metrics})

    gpt = models[GPT]
    reasoning_tokens = [call.get('reasoning_tokens') for row in cohorts[GPT].values() for call in row['calls']]
    reported_reasoning = [tokens for tokens in reasoning_tokens if tokens is not None]
    retained_api = credits(gpt['input_tokens'], gpt['cached_input_tokens'], gpt['output_tokens'])
    gpt_billing = load(SUPPLEMENTS[-1] / 'billing-observed.json')
    wallet_quote = load(HERE / 'beehears_wallet_quote.json')
    cny_per_credit = Decimal(wallet_quote['quoted_payment_cny']) / Decimal(wallet_quote['voucher_balance_credits'])
    gpt_campaign_cny = Decimal(gpt_billing['campaign_debit_credits']) * cny_per_credit
    gpt_last_report_cny = Decimal(gpt_billing['last_report_debit_credits']) * cny_per_credit
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / 'by-window.csv', by_window)
    write_csv(output / 'by-report.csv', per_case)
    write_csv(output / 'by-decision.csv', by_decision)
    dump(output / 'summary.json', {
        'model_order': [QWEN, GPT], 'models': models, 'gpt_replacements': replacements,
        'scope': 'Qwen 64k rerun; GPT 64k rerun with successful replacements for originally incomplete cases.',
        'labor_hkd_per_hour': costs['labor_hkd_per_hour'], 'cny_per_hkd': costs['cny_per_hkd'],
        'observed_mean_review_seconds': str(review_seconds), 'labor_cny_per_referral': f'{per_referral:.8f}',
        'gpt_retained_report_api_estimate_credits': f'{retained_api:.8f}', 'gpt_billing': gpt_billing,
        'gpt_wallet_quote': wallet_quote,
        'gpt_reasoning_token_telemetry': {
            'selected_calls': len(reasoning_tokens),
            'reported_calls': len(reported_reasoning),
            'nonzero_calls': sum(tokens > 0 for tokens in reported_reasoning),
            'total_tokens': sum(reported_reasoning),
        },
        'gpt_replacement_cost_estimates_cny': {
            'per_credit': str(cny_per_credit),
            'campaign_api': f'{gpt_campaign_cny:.8f}',
            'last_report_api': f'{gpt_last_report_cny:.8f}',
            'retained_report_api': f'{retained_api * cny_per_credit:.8f}',
            'campaign_api_plus_review': f'{gpt_campaign_cny + Decimal(gpt["labor_estimate_cny"]):.8f}',
        },
        'qwen_billing_scope': 'API list-price estimate from observed token usage, without an itemized charge.',
    })


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    build(parser.parse_args().output)
