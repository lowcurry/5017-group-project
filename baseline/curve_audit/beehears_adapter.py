"""Run the existing JSON action loop through BeeHears Responses."""
from __future__ import annotations

import json
import os
from time import monotonic
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from .bailian_adapter import NoRedirect
from .deepseek_adapter import DeepSeekAdapter, PrepaidLedger

MODEL = 'gpt-6.2-sol'
ENDPOINT = 'https://ai.beehears.com/v1/responses'
EFFORT = 'low'


class BeeHearsAdapter:
    model = MODEL
    new_ledger = staticmethod(PrepaidLedger)
    @staticmethod
    def input_upper_bound(messages):
        # A BeeHears upstream probe reported ~5,400 tokens of service-side prefix.
        return DeepSeekAdapter.input_upper_bound(messages) + 8192

    def __init__(self, budget, *, transport=None, model=MODEL):
        self.budget = budget
        self.model = model
        self.transport = transport or self._http

    @staticmethod
    def _http(body):
        key = os.environ.get('BEEHEARS_API_KEY')
        if not key:
            raise RuntimeError('BEEHEARS_API_KEY is missing')
        request = Request(
            ENDPOINT, data=json.dumps(body).encode('utf-8'),
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                     'Accept': 'text/event-stream, application/json', 'User-Agent': 'curve-audit/4'},
        )
        try:
            with build_opener(NoRedirect()).open(request, timeout=90) as response:
                if response.headers.get_content_type() != 'text/event-stream':
                    return json.load(response)
                for line in response:
                    if not line.startswith(b'data: {'):
                        continue
                    event = json.loads(line[6:])
                    if event.get('type') in ('response.completed', 'response.incomplete', 'response.failed'):
                        return event['response']
                    if event.get('type') == 'error':
                        raise RuntimeError('BeeHears response stream returned an error')
                raise RuntimeError('BeeHears response stream ended before the usage record')
        except HTTPError as error:
            raise RuntimeError(f'BeeHears HTTP {error.code}; no implicit retry') from None
        except (OSError, ValueError):
            raise RuntimeError('BeeHears transport failure; usage unknown') from None

    def call(self, messages, ledger, call_id, arm, max_output=2048):
        body = {
            'model': self.model, 'input': messages, 'store': False, 'service_tier': 'default', 'stream': True,
            'reasoning': {'effort': EFFORT}, 'max_output_tokens': max_output,
            'text': {'format': {'type': 'json_object'}},
        }
        bound = self.input_upper_bound(messages)
        ledger.check_capacity(bound, max_output)
        reservation = self.budget.reserve(bound, max_output)
        attempt = ledger.reserve(bound, max_output)
        started = monotonic()
        usage = None
        try:
            response = self.transport(body)
            raw = response.get('usage') or {}
            output_details = raw.get('output_tokens_details') or {}
            usage = {
                'prompt_tokens': raw['input_tokens'], 'completion_tokens': raw['output_tokens'],
                'prompt_cache_hit_tokens': (raw.get('input_tokens_details') or {}).get('cached_tokens', 0),
                'reasoning_tokens': output_details.get('reasoning_tokens'),
            }
            ledger.settle(attempt, usage)
        except Exception:
            if attempt['usage'] is None:
                attempt['state'] = 'unknown_usage'
                ledger.blocked = True
            raise
        finally:
            self.budget.settle(reservation, attempt['usage'])
            attempt['latency_seconds'] = round(monotonic() - started, 6)
        attempt['response_id'] = response.get('id')
        attempt['model_observed'] = response.get('model')
        attempt['reasoning_tokens'] = usage['reasoning_tokens']
        if response.get('model') != self.model:
            raise RuntimeError('BeeHears response did not identify the requested model')
        status = response.get('status')
        if status != 'completed':
            reason = (response.get('incomplete_details') or {}).get('reason')
            raise RuntimeError('BeeHears output reached max_output_tokens' if reason == 'max_output_tokens'
                               else 'BeeHears response incomplete')
        text = ''.join(content['text'] for item in response.get('output', []) if item.get('type') == 'message'
                       for content in item.get('content', []) if content.get('type') == 'output_text')
        return text, {'model': self.model, 'status': 'stop', 'usage': usage, 'response_id': response.get('id')}
