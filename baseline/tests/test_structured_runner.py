"""Check the report-object protocol and its local validation boundary offline."""
import copy
import json
import unittest

from curve_audit.bailian_adapter import BailianAdapter
from curve_audit.budget_guard import BudgetLimits
from curve_audit.current_runner import agent_run as legacy_run
from curve_audit.current_study import build_tasks, template_report
from curve_audit.current_verify import publish_verified, verify_v2
from curve_audit.structured_runner import agent_run, parse_action
from test_current_study import fixture


class StructuredRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fixture()
        cls.task = build_tasks()[0]
        cls.report, _ = template_report(cls.data, cls.task)

    def run_model(self, replies, *, runner=agent_run, calls=4, input_limit=48000):
        requests = []
        items = iter(replies)

        def transport(body):
            requests.append(copy.deepcopy(body))
            raw = next(items)
            return {'id': f'fixture-{len(requests)}', 'model': body['model'],
                    'usage': {'prompt_tokens': 300, 'completion_tokens': 25},
                    'choices': [{'message': {'content': raw}, 'finish_reason': 'stop'}]}

        result = runner(self.data, self.task, 'E', BailianAdapter('qwen3.8-max', transport=transport),
                        BudgetLimits(input_limit, 12000, input_limit + 12000, calls))
        return result, requests

    def submission(self, report=None):
        return json.dumps({'action': 'submit', 'report': self.report if report is None else report})

    def test_tool_result_then_strict_report_object(self):
        result, requests = self.run_model([
            json.dumps({'action': 'calculate', 'query': self.task['required_components'][0]['request']}),
            self.submission(),
        ], calls=2)
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['report'], self.report)
        self.assertIn('tool_result', requests[1]['messages'][-1]['content'])
        self.assertNotIn('report_json', requests[0]['messages'][0]['content'])
        for body in requests:
            self.assertEqual(body['max_tokens'], 2048)
            self.assertEqual(body['response_format']['type'], 'json_schema')
            self.assertTrue(body['response_format']['json_schema']['strict'])
        first = requests[0]['response_format']['json_schema']['schema']
        self.assertEqual(len(first['anyOf']), 3)
        self.assertEqual([set(branch['properties']) for branch in first['anyOf']],
                         [{'action', 'start', 'end'}, {'action', 'query'}, {'action', 'report'}])
        self.assertTrue(all(branch['additionalProperties'] is False for branch in first['anyOf']))
        final = requests[1]['response_format']['json_schema']['schema']
        self.assertEqual(final['properties']['action']['const'], 'submit')
        self.assertEqual(final['properties']['report']['properties']['claims']['maxItems'], 3)
        self.assertEqual(result['ledger']['dispatched_model_calls'], 2)

    def test_unparseable_output_does_not_reenter_conversation(self):
        invalid = 'BAD_RESPONSE_MARKER' * 130
        result, requests = self.run_model([invalid, self.submission()])
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual([error['code'] for error in result['format_errors']], ['invalid_json'])
        self.assertEqual(requests[0]['messages'][0], requests[1]['messages'][0])
        retry = requests[1]['messages'][-1]['content']
        self.assertTrue(retry.startswith(requests[0]['messages'][-1]['content']))
        self.assertIn('Return one valid JSON action object.', retry)
        self.assertNotIn('BAD_RESPONSE_MARKER', json.dumps(requests[1]['messages']))
        self.assertEqual(result['trace'][0]['raw_response'], invalid)

    def test_accumulated_format_errors_stop_after_one_repair(self):
        wrong_type = json.dumps({'action': 'submit', 'report': json.dumps(self.report)})
        result, requests = self.run_model([wrong_type, wrong_type, self.submission()], calls=10)
        self.assertEqual(result['error'], 'format_repair_exhausted')
        self.assertEqual(result['report']['claims'], [])
        self.assertEqual(len(requests), 2)
        self.assertEqual(result['ledger']['dispatched_model_calls'], 2)
        self.assertEqual([err['code'] for err in result['format_errors']], ['report_not_object'] * 2)
        self.assertIn('Put the report object directly', requests[1]['messages'][-1]['content'])

    def test_local_validation_rejects_duplicate_keys_and_missing_slots(self):
        with self.assertRaisesRegex(ValueError, 'valid JSON action'):
            parse_action('{"action":"read_window","action":"calculate","query":{}}', self.task)
        incomplete = {**self.report, 'claims': self.report['claims'][:-1]}
        with self.assertRaisesRegex(ValueError, 'exactly the required slots'):
            parse_action(self.submission(incomplete), self.task)

    def test_valid_shape_still_requires_independent_verification(self):
        wrong = copy.deepcopy(self.report)
        wrong['claims'][0]['unit'] = 'wrong-unit'
        result, _ = self.run_model([self.submission(wrong)])
        self.assertEqual(result['status'], 'completed', result['error'])
        report = result['report']
        checks = verify_v2(self.data, self.data, self.task, report)
        published, _, _ = publish_verified(self.data, self.task, report, checks)
        self.assertEqual(len(published['claims']), 2)
        self.assertNotIn(wrong['claims'][0]['slot_id'], {claim['slot_id'] for claim in published['claims']})

    def test_schema_bytes_count_toward_reservation(self):
        adapter = BailianAdapter('qwen3.8-max')
        messages = [{'role': 'user', 'content': 'Return JSON'}]
        schema = {'type': 'json_schema', 'json_schema': {'strict': True}}
        self.assertGreater(adapter.input_upper_bound(messages, response_format=schema),
                           adapter.input_upper_bound(messages))
        result, requests = self.run_model([self.submission()], input_limit=500)
        self.assertIn('Prepaid input_tokens limit', result['error'])
        self.assertEqual(requests, [])

    def test_legacy_still_uses_string_report_and_json_object(self):
        legacy = json.dumps({'action': 'submit', 'report_json': json.dumps(self.report)})
        result, requests = self.run_model([legacy], runner=legacy_run)
        self.assertEqual(result['status'], 'completed', result['error'])
        self.assertEqual(result['report'], self.report)
        self.assertEqual(requests[0]['response_format'], {'type': 'json_object'})
        self.assertIn('report_json', requests[0]['messages'][0]['content'])
