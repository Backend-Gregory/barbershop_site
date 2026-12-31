import io
import json
from urllib.error import HTTPError, URLError

import pytest

from telegram_api import TelegramError, call


def test_send_uses_json_post_and_returns_telegram_result(monkeypatch):
    def fake_open(request, timeout):
        assert request.method == 'POST'
        assert request.full_url == 'https://api.telegram.org/botsecret/sendMessage'
        assert json.loads(request.data) == {'chat_id': 123, 'text': 'Новая запись'}
        assert timeout == 20
        return io.BytesIO(b'{"ok":true,"result":{"message_id":1}}')

    monkeypatch.setattr('telegram_api.urlopen', fake_open)
    assert call('secret', 'sendMessage', {'chat_id': 123, 'text': 'Новая запись'}) == {'message_id': 1}


@pytest.mark.parametrize('failure,code,retry_after', [
    (HTTPError('secret-url', 429, 'private-message', {},
               io.BytesIO(b'{"parameters":{"retry_after":30}}')), 429, 30),
    (HTTPError('secret-url', 502, 'private-message', {}, io.BytesIO(b'not json')), 502, None),
    (URLError('secret-url and private-message'), 0, None),
])
def test_errors_preserve_retry_delay_without_exposing_secrets(monkeypatch, failure, code, retry_after):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr('telegram_api.urlopen', fail)
    with pytest.raises(TelegramError) as error:
        call('secret-url', 'sendMessage', {'text': 'private-message'})
    assert error.value.code == code
    assert error.value.retry_after == retry_after
    assert 'secret-url' not in str(error.value)
    assert 'private-message' not in str(error.value)
