"""Ask the AI model for a structured reply, and save every reply so a run can be repeated for free."""
import getpass
import hashlib
import json
import os
import pathlib
import ssl
import threading
import time
import urllib.error
import urllib.request

URL = 'https://api.openai.com/v1/responses'
MODEL = os.environ.get('CALLFAQ_MODEL', 'gpt-5.4-mini')
EFFORT = {'extract': 'low', 'plan': 'high', 'same': 'high'}  # the steps that look at everything at once get more time
SAVED = pathlib.Path(__file__).resolve().parent / 'saved-replies' / 'run-1'
_key = None
_asking = threading.Lock()  # calls are read side by side, but the key is asked for once


class ModelError(Exception):
    """A problem the person running the tool can act on."""


def get_key():
    """Read the key from the environment, or ask for it without showing or saving it."""
    global _key
    with _asking:
        if _key is None:
            key = os.environ.get('OPENAI_API_KEY') or getpass.getpass(
                'Paste your OpenAI API key (it stays hidden and is not saved): ')
            if not key.strip():
                raise ModelError('No key was entered, and this step has no saved reply.')
            _key = key.strip()
    return _key


def send(body, tries=3):
    request = urllib.request.Request(
        URL, data=json.dumps(body).encode(),
        headers={'Authorization': 'Bearer ' + get_key(), 'Content-Type': 'application/json'})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=300) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code in (429, 500, 502, 503) and attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            reasons = {401: 'the key was rejected', 403: 'the key has no access to this model',
                       404: 'the model "%s" is not available to this key' % MODEL,
                       429: 'the account is out of credit or over its limit'}
            raise ModelError('OpenAI refused the request: '
                             + reasons.get(error.code, 'HTTP %d' % error.code)) from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLCertVerificationError):
                raise ModelError('Python could not check the site certificate. On a Mac, run '
                                 '"Install Certificates.command" in your Python folder.') from None
            if attempt < tries - 1:
                time.sleep(3)
                continue
            raise ModelError('Could not reach OpenAI: %s' % error.reason) from None
        except OSError:  # the connection dropped while the reply was coming in
            if attempt == tries - 1:
                raise ModelError('The connection to OpenAI kept dropping. Run it again to carry on.') from None
            time.sleep(3)


def ask(name, instructions, data, schema, sender=send):
    """Return the model's reply as a dict that follows the schema."""
    body = {'model': MODEL, 'store': False, 'reasoning': {'effort': EFFORT.get(name, 'medium')},
            'instructions': instructions, 'input': json.dumps(data),
            'text': {'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': schema}}}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:20]
    path = SAVED / ('%s-%s.json' % (name, digest))
    if path.exists():
        return json.loads(path.read_text())['reply']
    answer = sender(body)
    if answer.get('status') != 'completed':
        raise ModelError('The model stopped before finishing the "%s" step.' % name)
    texts = [part['text'] for item in answer.get('output', []) for part in item.get('content') or []
             if part.get('type') == 'output_text']
    if not texts:
        raise ModelError('The model gave no answer for the "%s" step.' % name)
    reply = json.loads(texts[0])
    SAVED.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'model': answer.get('model', MODEL), 'usage': answer.get('usage'),
                                'reply': reply}, indent=1) + '\n')
    return reply
