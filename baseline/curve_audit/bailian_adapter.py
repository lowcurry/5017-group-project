"""Aliyun Model Studio Beijing transport for the existing bounded JSON agent loop."""
from __future__ import annotations

import json
import os
import re
from time import monotonic
import urllib.error
import urllib.request

from .common import canonical
from .deepseek_adapter import DeepSeekAdapter, PrepaidLedger

MODELS = ('qwen3.8-flash', 'qwen3.8-max')
BASE_URL = re.compile(r'https://[a-z0-9-]+\.cn-beijing\.maas\.aliyuncs\.com/compatible-mode/v1')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class BailianAdapter:
    def __init__(self, model, *, transport=None):
        if model not in MODELS:
            raise ValueError('Choose a declared Qwen model ID')
        self.model = model
        self.transport = transport or self._http

    new_ledger = staticmethod(PrepaidLedger)

    @staticmethod
    def input_upper_bound(messages, *, response_format=None):
        bound = DeepSeekAdapter.input_upper_bound(messages)
        if response_format is not None:
            bound += len(canonical(response_format).encode('utf-8'))
        return bound

    def _http(self, body):
        key = os.environ.get('DASHSCOPE_API_KEY')
        base_url = os.environ.get('DASHSCOPE_BASE_URL', '').rstrip('/')
        if not key or not BASE_URL.fullmatch(base_url):
            raise RuntimeError('Configure DASHSCOPE_API_KEY and the Beijing workspace DASHSCOPE_BASE_URL')
        request = urllib.request.Request(
            base_url + '/chat/completions',
            data=json.dumps(body).encode(),
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                     'User-Agent': 'curve-audit/4'},
        )
        try:
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=90) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f'Bailian HTTP {exc.code}; no implicit retry') from None
        except (OSError, ValueError):
            raise RuntimeError('Bailian transport failure; usage unknown') from None

    def call(self, messages, ledger, call_id, arm, max_output=2048, *, response_format=None):
        if self.transport == self._http and (
            not os.environ.get('DASHSCOPE_API_KEY') or
            not BASE_URL.fullmatch(os.environ.get('DASHSCOPE_BASE_URL', '').rstrip('/'))
        ):
            raise RuntimeError('Configure DASHSCOPE_API_KEY and the Beijing workspace DASHSCOPE_BASE_URL')
        bound = self.input_upper_bound(messages, response_format=response_format)
        attempt = ledger.reserve(bound, max_output)
        body = {'model': self.model, 'messages': messages, 'max_tokens': max_output,
                'enable_thinking': False, 'stream': False,
                'response_format': response_format if response_format is not None else {'type': 'json_object'}}
        begin = monotonic()
        try:
            response = self.transport(body)
            if not isinstance(response, dict):
                raise RuntimeError('Malformed Bailian response; usage unknown')
        except Exception:
            attempt['state'] = 'unknown_usage'
            ledger.blocked = True
            raise
        finally:
            attempt['latency_seconds'] = round(monotonic() - begin, 6)
        attempt['response_id'] = response.get('id')
        observed = response.get('model')
        attempt['model_observed'] = observed
        ledger.settle(attempt, response.get('usage'))
        if observed != self.model:
            raise RuntimeError('Bailian returned a model ID different from the declared ID')
        choices = response.get('choices') or []
        if not choices:
            raise RuntimeError('Bailian returned no choices')
        choice = choices[0]
        return choice['message'].get('content') or '', {
            'model': observed, 'status': choice.get('finish_reason'), 'usage': response['usage'],
            'response_id': attempt['response_id'], 'system_fingerprint': response.get('system_fingerprint'),
            'input_upper_bound': bound, 'latency_seconds': attempt['latency_seconds'],
        }
