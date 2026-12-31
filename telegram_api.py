"""Small Bot API transport; errors never include bot tokens or message bodies."""
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class TelegramError(Exception):
    def __init__(self, code=0, retry_after=None):
        super().__init__(f'Telegram API error ({code})')
        self.code = code
        self.retry_after = retry_after


def call(token, method, payload):
    request = Request(f'https://api.telegram.org/bot{token}/{method}',
                      data=json.dumps(payload).encode(),
                      headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=20) as response:
            result = json.load(response)
    except HTTPError as error:
        try:
            result = json.loads(error.read())
        except (ValueError, OSError):
            result = {}
        raise TelegramError(error.code, result.get('parameters', {}).get('retry_after')) from None
    except (URLError, OSError, ValueError):
        raise TelegramError() from None
    if not result.get('ok'):
        raise TelegramError(result.get('error_code', 0),
                            result.get('parameters', {}).get('retry_after'))
    return result['result']
