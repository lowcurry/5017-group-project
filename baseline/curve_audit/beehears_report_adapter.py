"""BeeHears Responses transport for direct reports and explicit input reserves."""
from __future__ import annotations

import json

from .beehears_adapter import MODEL, BeeHearsAdapter
from .common import canonical
from .structured_runner import unique_object


QUERY = {
    'metric': {'type': 'string'}, 'operation': {'type': 'string'},
    'start': {'type': 'string'}, 'end': {'type': 'string'},
    'coin': {'type': ['string', 'null']}, 'direction': {'type': ['string', 'null']},
    'size': {'type': ['integer', 'null']},
}
EXTRA_PROVIDER_RESERVE = 4096


def strict_shape(schema):
    """Convert the shared action schema to the Responses strict subset."""
    if 'anyOf' in schema:
        return {'anyOf': [strict_shape(alternative) for alternative in schema['anyOf']]}
    if schema.get('type') == 'object':
        # The shared contract leaves the calculation query open for local validation.
        properties = schema.get('properties', QUERY)
        required = set(schema.get('required', properties))
        strict = {}
        for field, specification in properties.items():
            value = strict_shape(specification)
            if field not in required:
                value = {'anyOf': [value, {'type': 'null'}]}
            strict[field] = value
        return {'type': 'object', 'properties': strict, 'additionalProperties': False,
                'required': list(strict)}
    if 'items' in schema:
        return {**schema, 'items': strict_shape(schema['items'])}
    if 'const' in schema:
        return {**{key: value for key, value in schema.items() if key != 'const'}, 'enum': [schema['const']]}
    return schema


def responses_format(response_format):
    config = response_format['json_schema']
    schema = strict_shape(config['schema'])
    return {'type': 'json_schema', 'name': config['name'], 'strict': True,
            'schema': {'type': 'object', 'properties': {'next_action': schema},
                       'additionalProperties': False, 'required': ['next_action']}}


def unwrap_action(text):
    """Drop the strict wire wrapper and omit nullable placeholders for optional fields."""
    try:
        decoded = json.loads(text, object_pairs_hook=unique_object)
        if not isinstance(decoded, dict) or set(decoded) != {'next_action'}:
            return text
        action = decoded['next_action']
        if not isinstance(action, dict):
            return text
        if action.get('action') == 'calculate' and isinstance(action.get('query'), dict):
            action['query'] = {name: value for name, value in action['query'].items() if value is not None}
        report = action.get('report')
        if isinstance(report, dict) and isinstance(report.get('claims'), list):
            for claim in report['claims']:
                if not isinstance(claim, dict):
                    continue
                for name in list(claim):
                    if claim[name] is None and name not in ('value', 'unit'):
                        del claim[name]
                if isinstance(claim.get('query'), dict):
                    claim['query'] = {name: value for name, value in claim['query'].items() if value is not None}
        return canonical(action)
    except (TypeError, ValueError):
        return text


class BufferedBeeHearsAdapter(BeeHearsAdapter):
    def __init__(self, budget, *, additional_reserve=EXTRA_PROVIDER_RESERVE, transport=None, model=MODEL):
        super().__init__(budget, transport=transport, model=model)
        self.additional_reserve = additional_reserve

    def input_upper_bound(self, messages):
        return super().input_upper_bound(messages) + self.additional_reserve


class ReportObjectBeeHearsAdapter(BeeHearsAdapter):
    def __init__(self, budget, *, use_schema, transport=None, model=MODEL):
        super().__init__(budget, transport=transport, model=model)
        self.use_schema = use_schema

    def input_upper_bound(self, messages, *, response_format=None):
        size = 0
        if self.use_schema and response_format:
            size = len(canonical(responses_format(response_format)).encode('utf-8'))
        return super().input_upper_bound(messages) + size

    def call(self, messages, ledger, call_id, arm, max_output=2048, *, response_format=None):
        if not self.use_schema or response_format is None:
            return super().call(messages, ledger, call_id, arm, max_output)
        schema = responses_format(response_format)

        def transport(body):
            body['text']['format'] = schema
            response = self.transport(body)
            # Preserve the response identity even if the quota check rejects usage.
            ledger.calls[-1]['response_id'] = response.get('id')
            ledger.calls[-1]['model_observed'] = response.get('model')
            return response

        adapter = BufferedBeeHearsAdapter(
            self.budget, additional_reserve=len(canonical(schema).encode('utf-8')),
            transport=transport, model=self.model)
        text, metadata = adapter.call(messages, ledger, call_id, arm, max_output)
        return unwrap_action(text), metadata
