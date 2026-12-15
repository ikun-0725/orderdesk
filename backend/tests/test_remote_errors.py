"""验证模型接口异常的处理方式和错误信息边界。"""

from types import SimpleNamespace

import httpx
import pytest

from app import extract, worker


@pytest.mark.parametrize(
    'status, transient',
    [(408, True), (429, True), (503, True), (401, False), (400, False), (200, False)],
)
def test_remote_failure_policy(monkeypatch, status, transient):
    monkeypatch.setenv('MODEL_MODE', 'remote')
    monkeypatch.setenv('MODEL_URL', 'https://model.invalid/chat/completions')
    monkeypatch.setenv('MODEL_ID', 'mock-provider')
    monkeypatch.setenv('MODEL_KEY', 'fake-secret-for-this-test')
    job = SimpleNamespace(id=1, body='示例邮件', order_code='PO-1', base={'items': []})
    recorded = {}

    def respond(url, **kwargs):
        return httpx.Response(status, request=httpx.Request('POST', url), text='invalid JSON')

    def capture_job_result(job, **kwargs):
        recorded.update(kwargs)
        return True

    monkeypatch.setattr(extract.httpx, 'post', respond)
    monkeypatch.setattr(worker, 'finish', capture_job_result)
    assert worker.process(job)
    assert recorded.get('transient', False) is transient
    assert recorded.get('error') and 'proposal' not in recorded
    assert 'fake-secret-for-this-test' not in recorded['error']
    assert '示例邮件' not in recorded['error']
