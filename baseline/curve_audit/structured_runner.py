"""Versioned report-object protocol over the frozen Curve task and evidence tools."""
from __future__ import annotations

from hashlib import sha256
import json
from time import monotonic

from .budget_guard import BudgetExceeded
from .common import canonical
from .current_runner import BASE, EVIDENCE, FINAL_TURN, read_window
from .current_study import VERSION, allowed_data, compute, digest, report_claims

PROTOCOL = 'structured'
ACTION_FIELDS = {'read_window': ('start', 'end'), 'calculate': ('query',), 'submit': ('report',)}
OBJECT_PROMPT = BASE.replace(
    '{"action":"submit","report_json":"JSON STRING containing the final report"}',
    '{"action":"submit","report":{"task_id":"<task id>","answer":"<investigation text>","claims":[]}}',
)
SUBMIT_NOW = FINAL_TURN['content'].replace('submit report_json', 'submit a report object').replace(
    'including partial answers and explicit refusals', 'with all required slots and explicit refusals',
)


class ActionError(ValueError):
    """A parsing error paired with a short, safe instruction for the next turn."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def object_schema(properties, required):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


def response_format(task, *, final=False):
    """The API checks the action shape. Local validation checks task membership and semantics."""
    string = {'type': 'string'}
    array = {'type': 'array', 'items': string}
    query = {'type': 'object'}
    claim = object_schema({
        'claim_id': string, 'slot_id': {'type': 'string', 'enum': [r['slot_id'] for r in task['required_components']]},
        'query': query, 'value': {'type': ['string', 'number', 'null']}, 'unit': {'type': ['string', 'null']},
        'status': {'type': 'string', 'enum': ['supported', 'refused', 'unsupported']}, 'explanation': string,
        'evidence_ids': array, 'depends_on': array, 'dataset_sha256': string, 'formula_version': string,
        'target_timestamp_utc': string, 'interval_start': string, 'interval_end': string,
    }, ('claim_id', 'slot_id', 'query', 'value', 'unit', 'status'))
    slot_count = len(task['required_components'])
    report = object_schema({
        'task_id': {'type': 'string', 'const': task['task_id']}, 'answer': string,
        'claims': {'type': 'array', 'items': claim, 'minItems': slot_count, 'maxItems': slot_count},
    }, ('task_id', 'answer', 'claims'))
    if final:
        schema = object_schema({'action': {'type': 'string', 'const': 'submit'}, 'report': report}, ('action', 'report'))
    else:
        fields_by_name = {'start': string, 'end': string, 'query': query, 'report': report}
        schema = {'type': 'object', 'anyOf': [
            object_schema({'action': {'type': 'string', 'const': name},
                           **{field: fields_by_name[field] for field in fields}}, ('action', *fields))
            for name, fields in ACTION_FIELDS.items()
        ]}
    return {'type': 'json_schema', 'json_schema': {'name': 'curve_report' if final else 'curve_action',
                                                  'strict': True, 'schema': schema}}


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON keys')
    return result


def parse_action(raw, task, *, final=False):
    if not isinstance(raw, str):
        raise ActionError('invalid_response_type', 'Return the action as JSON text.')
    try:
        action = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, TypeError) as exc:
        raise ActionError('invalid_json', 'Return one valid JSON action object.') from exc
    if not isinstance(action, dict):
        raise ActionError('not_an_object', 'Return one JSON action object.')
    name = action.get('action')
    if not isinstance(name, str) or name not in ACTION_FIELDS:
        raise ActionError('unknown_action', 'Use read_window, calculate, or submit as the action.')
    if final and name != 'submit':
        raise ActionError('submission_required', 'Submit a report object. No tool calls remain.')
    fields = ACTION_FIELDS[name]
    if set(action) != {'action', *fields}:
        raise ActionError('action_fields', 'Include only action and the following fields: ' + ', '.join(fields) + '.')
    if name == 'submit':
        if not isinstance(action['report'], dict):
            raise ActionError('report_not_object', 'Put the report object directly in the report field.')
        try:
            claims = report_claims(task, action['report'])
            if any('unit' not in claim or (claim['unit'] is not None and not isinstance(claim['unit'], str))
                   for claim in claims):
                raise ValueError('Each claim requires a unit string or null.')
        except ValueError as exc:
            raise ActionError('invalid_report', str(exc)) from exc
    if name == 'calculate' and not isinstance(action['query'], dict):
        raise ActionError('query_not_object', 'Put the query object directly in the query field.')
    if name == 'read_window' and not all(isinstance(action[field], str) for field in fields):
        raise ActionError('invalid_window', 'Provide start and end as UTC timestamp strings.')
    try:
        canonical(action).encode('utf-8')
    except (ValueError, UnicodeError) as exc:
        raise ActionError('invalid_action_value', 'Use finite values and valid UTF-8 text.') from exc
    return action


def request_messages(history, repair, final):
    suffix = [line for line in (repair, SUBMIT_NOW if final else '') if line]
    if not suffix:
        return history
    # The last message is the original task or a valid tool result. Preserve it.
    return [*history[:-1], {'role': 'user', 'content': '\n'.join([history[-1]['content'], *suffix])}]


def agent_run(dataset, task, group, adapter, limits, *, per_call_output=2048):
    if group not in ('G', 'E'):
        raise ValueError('Unknown group')
    ledger = adapter.new_ledger(group, limits)
    history = [
        {'role': 'system', 'content': OBJECT_PROMPT + ('\n' + EVIDENCE if group == 'E' else '')},
        {'role': 'user', 'content': canonical({
            'task': task, 'dataset_sha256': digest(dataset), 'formula_version': VERSION,
            'balance_source': dataset.get('balance_source'), 'token_contracts': dataset.get('balance_contracts'),
            'decimals': dataset['decimals'], 'units': {'share_pct': 'percent', 'share_change': 'percentage_points',
                'quote_rate': 'destination/source', 'size_sensitivity_bps': 'basis_points', 'imbalance_l1': 'dimensionless'},
        })},
    ]
    data = allowed_data(dataset, task)
    action_schema, final_schema = response_format(task), response_format(task, final=True)
    trace, format_errors = [], []
    report, error, repair = None, None, ''
    tool_budget_rejections = 0
    started = monotonic()
    for index in range(limits.model_calls):
        final = index == limits.model_calls - 1
        schema = final_schema if final else action_schema
        turn = request_messages(history, repair, final)
        try:
            raw, metadata = adapter.call(turn, ledger, f'call_{index}', group,
                                         max_output=per_call_output, response_format=schema)
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
            break
        trace.append({'raw_response': raw, 'metadata': metadata})
        try:
            if metadata.get('status') == 'length':
                raise ActionError('output_truncated', 'Return a shorter complete JSON action.')
            action = parse_action(raw, task, final=final)
        except ActionError as exc:
            raw_text = raw if isinstance(raw, str) else ''
            format_errors.append({'call_index': index + 1, 'code': exc.code, 'message': str(exc),
                                  'response_sha256': sha256(raw_text.encode('utf-8', errors='backslashreplace')).hexdigest(),
                                  'response_characters': len(raw_text), 'response_id': metadata.get('response_id')})
            if repair:
                error = 'format_repair_exhausted'
                break
            repair = str(exc)
            continue
        repair = ''
        name = action['action']
        if name == 'submit':
            report = action['report']
            break
        try:
            result = compute(data, action['query']) if name == 'calculate' else read_window(data, action['start'], action['end'])
            tool_response = canonical({'tool_result': result})
        except (ValueError, KeyError, TypeError) as exc:
            tool_response = canonical({'tool_error': str(exc)[:160]})
        updated = [*history, {'role': 'assistant', 'content': canonical(action)}, {'role': 'user', 'content': tool_response}]
        next_final = index == limits.model_calls - 2
        next_schema = final_schema if next_final else action_schema
        next_turn = request_messages(updated, '', next_final)
        try:
            ledger.check_capacity(adapter.input_upper_bound(next_turn, response_format=next_schema), per_call_output)
        except BudgetExceeded:
            tool_budget_rejections += 1
            updated[-1]['content'] = canonical({'tool_error': 'Result exceeds the remaining budget. Use a smaller query or submit.'})
        history = updated
    if report is None:
        report = {'task_id': task['task_id'], 'claims': [], 'answer': ''}
        error = error or 'step_limit_without_submission'
    snapshot = ledger.snapshot()
    snapshot['input_bound'] += '; structured response schema bytes also reserved'
    return {'task_id': task['task_id'], 'group': group, 'status': 'completed' if error is None else 'failed',
            'error': error, 'report': report, 'trace': trace, 'format_errors': format_errors,
            'tool_budget_rejections': tool_budget_rejections, 'ledger': snapshot,
            'wall_seconds': monotonic() - started}
