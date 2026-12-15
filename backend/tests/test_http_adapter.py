"""通过本机 HTTP 服务验证模型请求和响应解析。"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from app import extract


@pytest.mark.parametrize('variant', ['ok', 'refusal', 'truncated', 'wrong-type'])
def test_chat_endpoint(monkeypatch, variant):
    received = []
    body = '折光台灯改为 90 盏'
    items = [{'sku': 'LT-042', 'name': '折光台灯', 'price': 26800, 'qty': 80}]

    class Endpoint(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            received.append((self.path, payload, self.headers.get('Authorization')))
            qty = '90' if variant == 'wrong-type' else 90
            result = {
                'lines': [{'sku': 'LT-042', 'qty': qty, 'quote': body}],
                'delivery': None,
                'uncertainty': None,
            }
            choice = {
                'finish_reason': 'length' if variant == 'truncated' else 'stop',
                'message': {
                    'content': json.dumps(result),
                    'refusal': 'declined' if variant == 'refusal' else None,
                },
            }
            response = json.dumps({'choices': [choice]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with HTTPServer(('127.0.0.1', 0), Endpoint) as server:
        monkeypatch.setenv(
            'MODEL_URL', f'http://127.0.0.1:{server.server_port}/v1/chat/completions'
        )
        monkeypatch.setenv('MODEL_ID', 'local-fixture')
        monkeypatch.setenv('MODEL_KEY', 'fixture-key')
        monkeypatch.setenv('NO_PROXY', '127.0.0.1')
        listener = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        listener.start()
        try:
            if variant == 'ok':
                result = extract.remote(body, 'PO-2612-048', items)
                assert result.lines[0].qty == 90
            else:
                with pytest.raises(ValueError):
                    extract.remote(body, 'PO-2612-048', items)
        finally:
            server.shutdown()
            listener.join(timeout=2)
    path, payload, auth = received[0]
    assert path == '/v1/chat/completions' and auth == 'Bearer fixture-key'
    assert payload['response_format']['json_schema']['strict']
    assert json.loads(payload['messages'][1]['content']) == {
        'mail': body,
        'order': 'PO-2612-048',
        'items': [{'sku': 'LT-042', 'name': '折光台灯'}],
    }
