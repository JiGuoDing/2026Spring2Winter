"""Check outbound JSON and recorded caps without sending any inference request."""
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from . import runtime
from .runtime import eng


def response():
    return BytesIO(json.dumps(dict(choices=[dict(message=dict(content='ok'),finish_reason='stop')],
                                  usage=dict(prompt_tokens=8,completion_tokens=1))).encode())


class OutputBudgetTests(TestCase):
    def test_business_limit_and_health_request(self):
        with patch.object(runtime.model,'connect',return_value=('http://localhost/v1','unit')), \
             patch.object(runtime,'read',return_value=[None,None,[1,2]]):
            client=runtime.Client(Path('diagnostic'))
        with patch('urllib.request.urlopen',side_effect=[response(),response()]) as send:
            client.chat(messages=[dict(role='system',content='test'),dict(role='user',content='{}')],
                        tools=[{'type':'function'}])
            client.chat(messages=[dict(role='user',content='ready')],max_tokens=16)
        limits=[json.loads(call.args[0].data)['max_tokens'] for call in send.call_args_list]
        self.assertEqual(limits,[16384,16])
        self.assertEqual(limits,[x['max_tokens'] for x in client.turns])
        self.assertEqual(send.call_args_list[0].kwargs['timeout'],eng.AGENT_TIMEOUT_S)

    def test_native_client(self):
        client=eng.OpenAICompatClient(base_url='http://localhost/v1',model='test',api_key='unit')
        with patch('urllib.request.urlopen',side_effect=[response(),response()]) as send:
            client.chat(messages=[],tools=[{'type':'function'}])
            client.chat(messages=[],max_tokens=16)
        self.assertEqual([json.loads(c.args[0].data)['max_tokens'] for c in send.call_args_list],[16384,16])
        self.assertEqual(client.timeout_s,eng.AGENT_TIMEOUT_S)
