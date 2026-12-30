"""Read call transcripts from HubSpot, save the FAQ there as a draft, and load the made-up calls into a test account.

Reading is what a sales team would use. Loading exists only so there is something to read in a test.
"""
import datetime
import getpass
import html
import json
import os
import re
import time
import urllib.error
import urllib.request

import steps

URL = 'https://api.hubapi.com'
CALLS = '/crm/objects/2026-09/calls'
TRANSCRIPTS = '/crm/extensions/calling/2026-09/transcripts'
ARTICLES = '/cms/knowledge-base/2027-03-beta/articles'
# First line: the only account this tool may write to. Second line: the knowledge base for the FAQ.
# Third line: the access group that may read it, for a members-only knowledge base. This file is not published.
ACCOUNT = steps.HERE / '.hubspot-account'
FIELDS = 'hs_call_title,hs_timestamp,hs_call_body,hs_call_transcription_id'
_key = None


class HubSpotError(Exception):
    def __init__(self, message, code=0):
        super().__init__(message)
        self.code = code


def clean_key(pasted):
    """Drop stray spaces and the word Bearer, and catch a hidden or cut-off key before it is sent."""
    key = re.sub(r'^Bearer\s+', '', re.sub(r'[\x00-\x1f\x7f]|\[20[01]~', '', pasted).strip()).strip('"\' ')
    if not key:
        raise HubSpotError('No HubSpot key was entered.')
    if re.search(r'[*\u2022\u25cf\u2026]', key) or not key.isascii():
        raise HubSpotError('That is the hidden version of the key (dots or stars). In HubSpot, choose Show first, then Copy.')
    if ' ' in key or len(key) < 20:
        raise HubSpotError('What you pasted has %d characters, which is too short or has spaces in it, so it is not '
                           'the full key.' % len(key))
    return key


def get_key():
    """Read the key from the environment, or ask for it without showing or saving it."""
    global _key
    if _key is None:
        _key = clean_key(os.environ.get('HUBSPOT_KEY') or getpass.getpass(
            'Paste the HubSpot service key (it stays hidden and is not saved): '))
    return _key


def send(method, path, body=None, tries=4):
    request = urllib.request.Request(
        URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization': 'Bearer ' + get_key(), 'Content-Type': 'application/json'})
    for attempt in range(tries):
        again = attempt < tries - 1
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                text = reply.read()
                return json.loads(text) if text else {}
        except urllib.error.HTTPError as error:
            # a write is only repeated when HubSpot says it was turned away for being too fast
            if again and (error.code == 429 or (method == 'GET' and error.code in (404, 500, 502, 503, 504))):
                time.sleep(2 * (attempt + 1))
                continue
            try:
                detail = json.loads(error.read()).get('message', '')[:300]
            except ValueError:
                detail = ''
            if error.code == 401 and 'owned by your app' not in detail:
                key = get_key()  # describe the key without showing it
                detail = 'the key was not accepted. HubSpot says: %s\nThe key you pasted has %d characters and %s.' % (
                    detail or 'nothing more', len(key), 'starts like a HubSpot key' if key.startswith('pat-')
                    else 'does not start with "pat-"')
            raise HubSpotError('HubSpot refused the request (%d): %s' % (error.code, detail), error.code) from None
        except OSError as error:
            if again and method == 'GET':
                time.sleep(2)
                continue
            raise HubSpotError('Could not reach HubSpot: %s' % getattr(error, 'reason', error)) from None


def list_calls(send=send):
    """Return every call record with the fields this tool needs."""
    records, after = [], ''
    while True:
        page = send('GET', '%s?limit=100&properties=%s%s' % (CALLS, FIELDS, '&after=' + after if after else ''))
        records += page.get('results', [])
        after = page.get('paging', {}).get('next', {}).get('after', '')
        if not after:
            return records


# ---------- Reading ----------

def transcript_id(record):
    """HubSpot's own field if it is filled in, otherwise the ID noted on the call when the transcript was added."""
    fields = record['properties']
    noted = re.search(r'Transcript ID: (\w+)', fields.get('hs_call_body') or '')
    return fields.get('hs_call_transcription_id') or (noted[1] if noted else None)


def lines_from_notes(body):
    """Read a transcript kept in the call notes, one 'rep: words' or 'customer: words' to a line."""
    lines = []
    for part in re.split(r'<br\s*/?>|</p>|\n', body or ''):
        found = re.match(r'(rep|customer) \((.+?)\): (.+)', html.unescape(re.sub(r'<[^>]+>', '', part)).strip())
        if found:
            lines.append({'who': found[1], 'name': found[2], 'words': found[3]})
    return lines


def read_lines(record, send=send):
    found = transcript_id(record)
    if not found:
        return lines_from_notes(record['properties'].get('hs_call_body'))
    said = send('GET', '%s/%s' % (TRANSCRIPTS, found))['transcriptUtterances']
    return [{'who': 'rep' if u['speaker']['id'].startswith('rep') else 'customer', 'name': u['speaker']['name'],
             'words': u['text']} for u in sorted(said, key=lambda u: u['startTimeMillis'])]


def pull(seen=(), until=None, send=send):
    """Return calls that have a transcript and haven't been read before, oldest first, with their HubSpot IDs."""
    calls, ids, unclear = [], [], 0
    for record in sorted(list_calls(send), key=lambda r: r['properties'].get('hs_timestamp') or ''):
        fields = record['properties']
        date = (fields.get('hs_timestamp') or '')[:10]
        if record['id'] in seen or (until and date > until):
            continue
        lines = read_lines(record, send)
        rep = next((x['name'] for x in lines if x['who'] == 'rep'), None)
        if not rep:
            unclear += bool(lines)
            continue  # no transcript yet, or no rep named, so it is looked at again next time
        title = re.match(r'Call (\d+): (.+)', fields.get('hs_call_title') or '')
        calls.append({'call': title[1] if title else record['id'], 'date': date, 'rep': rep,
                      'customer': title[2] if title else fields.get('hs_call_title') or '',
                      'lines': [{'who': x['who'], 'words': x['words']} for x in lines]})
        ids.append(record['id'])
    if unclear:
        print('%d calls left out: the transcript doesn\'t say which speaker is the rep.' % unclear)
    return calls, ids


# ---------- Saving the FAQ ----------

def setup():
    return ACCOUNT.read_text().split() if ACCOUNT.exists() else []


def save_draft(title, subtitle, body, known=None, send=send):
    """Save the FAQ as a draft article, or update the draft that is already there. Publishing is left to a person.

    The article is found by its ID, or by its title the first time. An update only replaces the body, so a person can
    rename it. Return the article's ID and whether it is new.
    """
    check_account(send)
    if len(setup()) < 2:
        raise HubSpotError('Add the ID of your knowledge base as the second line of %s first.' % ACCOUNT.name)
    if known:
        try:
            send('PATCH', '%s/%s/draft' % (ARTICLES, known), {'body': body})
            return known, False
        except HubSpotError as error:
            if error.code != 404:  # 404: someone deleted the article
                raise
    base, after = setup()[1], ''
    while True:
        page = send('GET', '%s?limit=100&knowledgeBaseId=%s%s' % (ARTICLES, base, '&after=' + after if after else ''))
        found = next((x for x in page.get('results', []) if x['title'] == title), None)
        after = page.get('paging', {}).get('next', {}).get('after', '')
        if found or not after:
            break
    if found:
        send('PATCH', '%s/%s/draft' % (ARTICLES, found['id']), {'body': body})
        return found['id'], False
    fields = {'title': title, 'subtitle': subtitle, 'body': body, 'metaDescription': subtitle}
    if len(setup()) > 2:
        fields.update(accessType='ACCESS_GROUP_MEMBERSHIP', accessGroupIds=[setup()[2]])
    return send('POST', ARTICLES, dict(fields, knowledgeBaseId=base, language='en'))['id'], True


# ---------- Loading the made-up calls ----------

def check_account(send=send):
    """Stop unless the key belongs to the test account set aside for these calls."""
    allowed = (setup() + [''])[0]
    if not allowed:
        raise HubSpotError('Put the ID of your HubSpot test account in a file named %s first.' % ACCOUNT.name)
    account = send('GET', '/account-info/2026-09/details')
    if str(account['portalId']) != allowed or account.get('accountType') != 'DEVELOPER_TEST':
        raise HubSpotError('This key belongs to a different HubSpot account. Nothing was added.')


def utterances(call):
    clock, result = 1, []
    for line in call['lines']:
        length = 400 * len(line['words'].split())
        name = call['rep'] if line['who'] == 'rep' else call['customer'].split(',')[0]
        result.append({'speaker': {'id': line['who'], 'name': name}, 'text': line['words'],
                       'startTimeMillis': clock, 'endTimeMillis': clock + length})
        clock += length + 300
    return result


def notes(call):
    return '<br>'.join(html.escape('%s (%s): %s' % (u['speaker']['id'], u['speaker']['name'], u['text']), quote=False)
                       for u in utterances(call))


def fields_for(call, order, app):
    """The call record's fields. The last four tell HubSpot which app the call belongs to."""
    start = datetime.datetime.fromisoformat(call['date']) + datetime.timedelta(hours=14, minutes=order)
    fields = {'hs_timestamp': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
              'hs_call_title': 'Call %s: %s' % (call['call'], call['customer']), 'hs_call_direction': 'INBOUND',
              'hs_call_status': 'COMPLETED', 'hs_call_duration': str(utterances(call)[-1]['endTimeMillis'])}
    if app:
        fields.update(hs_call_source='INTEGRATIONS_PLATFORM', hs_call_app_id=app,
                      hs_call_external_id='made-up-call-' + call['call'], hs_call_external_account_id='made-up-calls')
    return fields


def attach(record, call, send):
    """Add the transcript to a call. Return its ID, or the ID of the app the call should belong to."""
    try:
        made = send('POST', TRANSCRIPTS, {'engagementId': int(record['id']),
                                          'transcriptCreateUtterances': utterances(call)})
        return made['id'], None
    except HubSpotError as error:
        app = re.search(r'not owned by your app `?(\d+)', str(error))
        if app:
            return None, app[1]
        if error.code in (400, 403, 404):
            print('HubSpot did not accept the transcript. %s' % error)
            return None, None
        raise


def load(calls, send=send):
    """Add each call with its transcript. Calls that are already there are left alone. Return how many were added."""
    check_account(send)
    there = {r['properties'].get('hs_call_title'): r for r in list_calls(send)}
    added, app, use_notes = 0, None, False
    for order, call in enumerate(calls):
        record = there.get('Call %s: %s' % (call['call'], call['customer']))
        if record and (transcript_id(record) or lines_from_notes(record['properties'].get('hs_call_body'))):
            continue
        record = record or send('POST', CALLS, {'properties': fields_for(call, order, app)})
        made = None
        if not use_notes:
            made, needs = attach(record, call, send)
            if needs:  # mark the call as belonging to this app, then try again
                app = needs
                send('PATCH', '%s/%s' % (CALLS, record['id']), {'properties': fields_for(call, order, app)})
                made, needs = attach(record, call, send)
            if needs:  # HubSpot only looks at who a call belonged to when it was created
                unused, record = record, send('POST', CALLS, {'properties': fields_for(call, order, app)})
                send('PATCH', '%s/%s' % (CALLS, unused['id']),
                     {'properties': {'hs_call_title': 'Not used: call %s' % call['call']}})
                made, needs = attach(record, call, send)
            if not made:
                print('The words of each call go in the call notes instead.')
                use_notes = True
        body = 'Made-up call for testing. Transcript ID: %s' % made if made else notes(call)
        send('PATCH', '%s/%s' % (CALLS, record['id']), {'properties': {'hs_call_body': body}})
        added += 1
        if added % 10 == 0:
            print('  %d calls added' % added)
    return added
