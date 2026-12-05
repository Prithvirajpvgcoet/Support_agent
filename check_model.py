"""Check the configured model connection without printing secrets or response bodies."""
import os
import urllib.error

import llm
from support.config import load_env


def main():
    load_env()
    if not os.environ.get('LLM_API_KEY', '').strip():
        print('No API key configured. Add LLM_API_KEY to .env for OpenRouter.')
        return 1
    try:
        result = llm.chat([{'role': 'user', 'content': 'Reply with hello.'}], timeout=15)
        if not isinstance(result, dict) or not isinstance(result.get('content'), str) or not result['content'].strip():
            print('The service responded but returned no text. Try another available model.')
            return 1
    except urllib.error.HTTPError as error:
        hints = {401: 'Check your API key.', 402: 'Check your account balance or free-model access.',
                 403: 'Check provider access and privacy settings.',
                 404: 'Check the model ID and base URL.', 429: 'Rate limit reached; try later.'}
        print(f'HTTP {error.code}. ' + hints.get(error.code, 'Provider error; try again later.'))
        return 1
    except urllib.error.URLError:
        print('Connection failed. Check network access, proxy settings, and the configured endpoint.')
        return 1
    except TimeoutError:
        print('The model timed out. Try again later or choose another available model.')
        return 1
    except Exception as error:
        print('Model check failed (' + type(error).__name__ + '). Check your local configuration.')
        return 1
    print('Model connection succeeded. You can now run chat.py or the live classifier tests.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
