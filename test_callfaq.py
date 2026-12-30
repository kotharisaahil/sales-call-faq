"""Checks for the code around the AI model. They use stand-in replies, so they need no key and say nothing
about how well a real model reads the calls."""
import contextlib
import io
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

import callfaq
import hubspot
import model
import page
import score
import steps

TOPICS = {'Price and contract': 'What it costs', 'Taxes': 'Tax filings'}
FIRST = 'Price and contract'


def item(call, answered=True, said='Two weeks', question='How long is setup?', rep='Dana'):
    return {'call': call, 'date': '2026-10-01', 'rep': rep, 'customer': 'owner of a shop', 'question': question,
            'asked': question, 'answered': answered, 'said': said if answered else '', 'quotes': [said] if answered else []}


def entry(*heard, approved=None):
    return {'id': 'q01', 'question': 'How long is setup?', 'topic': FIRST, 'heard': list(heard), 'also': [],
            'recent': list(heard), 'versions': [],
            'draft': '', 'status': '', 'approved': approved, 'history': [], 'conflicts': [], 'unsure': []}


WRONG = ('four weeks', 'january', 'we cover everything', 'any time', 'after three months',
         'same day', 'no minimum', 'free move', 'ours for six months',
         'tomorrow', 'three weeks', 'free first lesson', 'weekly slot only')


def perfect_reader(name, instructions, data, schema):
    """Stand-in that reads from the answer key, to check that the steps fit together."""
    if name == 'extract':
        call = perfect_reader.by_line[json.dumps(data)]
        customer = next(x['line'] for x in data if x['speaker'] == 'customer')
        rep = next(x['line'] for x in data if x['speaker'] == 'rep')
        extra = ' again' if perfect_reader.repeats and int(call) % 2 else ''  # the same question under two headings
        return {'items': [{'question': 'Question %s%s' % (number, extra), 'question_line': customer,
                           'answered': said != 'none', 'answer_lines': [] if said == 'none' else [rep],
                           'said': '' if said == 'none' else said}
                          for number, said in perfect_reader.key[call].items()]}
    if name == 'plan':
        topics = [x['topic'] for x in data['topics']]
        owner = {q: topics[i % len(topics)] for i, q in enumerate(sorted({x['question'] for x in data['questions']}))}
        return {'headings': [{'question': q, 'topic': perfect_reader.topic.get(q.split()[1], owner[q])}
                             for q in dict.fromkeys(x['question'] for x in data['questions'])]}
    if name == 'assign':
        places = {q: h['heading'] for h in data['headings'] for q in [h['question']] + h['also_asked_as']}
        return {'items': [{'item': x['item'], 'heading': places.get(x['question'], 0)} for x in data['items']]}
    if name == 'same':
        groups = {}
        for x in data:
            groups.setdefault(x['question'].split()[1], []).append(x['heading'])
        return {'groups': [{'reason': '', 'headings': n, 'question': 'Question ' + number}
                           for number, n in groups.items() if len(n) > 1]}
    if name == 'compare':
        versions = {}
        for x in data['answers']:
            versions.setdefault(x['said'], []).append(x['answer'])
        return {'versions': [{'answer': a, 'answers': n} for a, n in versions.items()], 'unrelated': [], 'draft': 'Draft'}
    return {'answers': [{'answer': x['answer'], 'conflicts': x['said'] in WRONG, 'reason': ''} for x in data['answers']]}


class Extract(unittest.TestCase):
    call = {'call': '001', 'date': 'd', 'rep': 'Dana', 'customer': 'Marco, owner of a bakery, 9 employees', 'lines': [
        {'who': 'rep', 'words': 'Hi'}, {'who': 'customer', 'words': 'How long?'}, {'who': 'rep', 'words': 'Two weeks.'}]}

    def run_with(self, **changes):
        reply = dict({'question': 'How long is setup?', 'question_line': 2, 'answered': True, 'answer_lines': [3],
                      'said': 'Two weeks'}, **changes)
        return steps.extract(self.call, lambda *a: {'items': [reply]})

    def test_quotes_come_from_the_call(self):
        kept, dropped = self.run_with()
        self.assertEqual((kept[0]['asked'], kept[0]['quotes'], dropped), ('How long?', ['Two weeks.'], []))

    def test_customer_name_is_left_out(self):
        self.assertNotIn('Marco', json.dumps(self.run_with()[0]))

    def test_bad_lines_are_dropped(self):
        for changes in ({'question_line': 9}, {'question_line': 0}, {'question_line': 1}, {'answer_lines': [2]},
                        {'answer_lines': []}, {'said': ' '}):
            kept, dropped = self.run_with(**changes)
            self.assertEqual((kept, len(dropped)), ([], 1), changes)

    def test_unanswered_keeps_no_quote(self):
        kept, _ = self.run_with(answered=False)
        self.assertEqual((kept[0]['said'], kept[0]['quotes']), ('', []))


class Group(unittest.TestCase):
    def replies(self, **given):
        """Stand-in that gives each step's replies in order."""
        return lambda name, *a: given[name].pop(0)

    def shape(self, groups):
        return [(g[0], g[1], [x['call'] for x in g[3]]) for g in groups]

    def test_existing_headings_come_first(self):
        known = dict(entry(), id='q07')
        groups = steps.group([item('1'), item('2', question='Is there a contract?')], [known], TOPICS, self.replies(
            assign=[{'items': [{'item': 1, 'heading': 1}, {'item': 2, 'heading': 0}]},
                    {'items': [{'item': 1, 'heading': 1}]}],
            plan=[{'headings': [{'question': 'Contract?', 'topic': 'Taxes'}]}]))
        self.assertEqual(self.shape(groups), [('q07', known['question'], ['1']), ('', 'Contract?', ['2'])])

    def test_skipped_repeated_and_invented_items(self):
        groups = steps.group([item(n) for n in '1234'], [], TOPICS, self.replies(
            plan=[{'headings': [{'question': 'Setup?', 'topic': 'Taxes'}]}],
            assign=[{'items': [{'item': 1, 'heading': 1}, {'item': 1, 'heading': 0}, {'item': 2, 'heading': 1},
                               {'item': 3, 'heading': 9}, {'item': 8, 'heading': 1}]}]))
        self.assertEqual(self.shape(groups), [('', 'Setup?', ['1', '2']), ('', 'How long is setup?', ['3']),
                                              ('', 'How long is setup?', ['4'])])

    def test_a_heading_with_the_same_words_is_not_added_twice(self):
        faq = dict(steps.empty(), entries=[entry(item('1'))])
        steps.update(faq, 'b', [item('2')], [], TOPICS, self.replies(
            assign=[{'items': []}, {'items': [{'item': 1, 'heading': 1}]}],
            plan=[{'headings': [{'question': 'How long is setup', 'topic': 'Taxes'}]}],
            compare=[{'versions': [{'answer': 'v', 'answers': [1, 2]}], 'unrelated': [], 'draft': ''}]))
        self.assertEqual((len(faq['entries']), faq['entries'][0]['status']), (1, steps.SAME))


class Status(unittest.TestCase):
    def compare(self, versions, *heard, unrelated=()):
        x = entry(*heard)
        steps.compare(x, lambda *a: {'versions': [{'answer': 'v', 'answers': v} for v in versions],
                                     'unrelated': list(unrelated), 'draft': 'd'})
        return x

    def recheck(self, conflicts, *heard):
        x = entry(approved={'text': 'Two weeks', 'by': 'Lead', 'on': 'd'})
        steps.recheck(x, list(heard), lambda *a: {'answers': [
            {'answer': n, 'conflicts': c, 'reason': ''} for n, c in enumerate(conflicts, 1)]})
        return x['status']

    def test_first_statuses(self):
        self.assertEqual(self.compare([[1, 2]], item('1'), item('2'))['status'], steps.SAME)
        self.assertEqual(self.compare([[1], [2]], item('1'), item('2'))['status'], steps.DIFFERENT)
        self.assertEqual(self.compare([], item('1', False), item('2', False))['status'], steps.NO_ANSWER)

    def test_one_answer_among_many_without_is_not_enough(self):
        x = self.compare([[1]], item('1'), item('2', False), item('3', False))
        self.assertEqual(x['status'], steps.NO_ANSWER)

    def test_an_answer_the_model_skips_is_kept_as_its_own_version(self):
        self.assertEqual(len(self.compare([[1]], item('1'), item('2'))['versions']), 2)

    def test_unrelated_answers_are_not_a_version(self):
        x = self.compare([[1, 2]], item('1'), item('2'), item('3'), unrelated=[3])
        self.assertEqual((x['status'], len(x['versions'])), (steps.SAME, 1))

    def test_statuses_after_approval(self):
        a, b, c = item('1'), item('2', rep='Luis'), item('3')
        self.assertEqual(self.recheck([False, False], a, b), steps.CURRENT)
        self.assertEqual(self.recheck([True, False, False], a, b, c), steps.SOME_DIFFER)
        self.assertEqual(self.recheck([True, True, False], a, b, c), steps.CHANGED)
        self.assertEqual(self.recheck([True], a), steps.SOME_DIFFER)
        self.assertEqual(self.recheck([], item('1', False)), steps.NOT_KNOWN)

    def test_one_rep_repeating_a_mistake_is_not_a_change(self):
        self.assertEqual(self.recheck([True, True], item('1'), item('2')), steps.SOME_DIFFER)

    def test_a_possible_change_stays_until_an_expert_looks(self):
        x = entry(approved={'text': 'Two weeks', 'by': 'Lead', 'on': 'd'})
        x.update(status=steps.CHANGED, conflicts=[{'call': '1', 'rep': 'Dana', 'said': 's', 'reason': ''}])
        steps.recheck(x, [item('2')], lambda *a: {'answers': [{'answer': 1, 'conflicts': False, 'reason': ''}]})
        self.assertEqual((x['status'], len(x['conflicts'])), (steps.CHANGED, 1))
        steps.approve({'entries': [x]}, 'q01', 'Two weeks', 'Lead')
        self.assertEqual((x['status'], x['conflicts']), (steps.CURRENT, []))

    def test_customers_still_owed_an_answer(self):
        x = entry(item('1', False), item('2'), item('2', False), item('3', False, rep='Luis'))
        self.assertEqual(steps.still_waiting(x), [('1', 'Dana'), ('3', 'Luis')])

    def test_a_question_heard_once_waits(self):
        faq = steps.empty()
        replies = {'plan': {'headings': [{'question': 'Q', 'topic': 'Taxes'}]},
                   'assign': {'items': [{'item': 1, 'heading': 1}, {'item': 2, 'heading': 1}]}}
        steps.update(faq, 'b', [item('1'), item('1')], [], TOPICS, lambda name, *a: replies[name])
        self.assertEqual((len(faq['entries']), faq['entries'][0]['status']), (1, ''))
        with self.assertRaises(ValueError):
            steps.update(faq, 'b', [], [], TOPICS, None)

    def test_approving_keeps_the_earlier_answer(self):
        faq = dict(steps.empty(), entries=[entry(item('1'))])
        steps.approve(faq, 'q01', 'First', 'Lead')
        steps.approve(faq, 'q01', 'Second', 'Lead')
        x = faq['entries'][0]
        self.assertEqual((x['approved']['text'], x['history'][0]['text'], x['status']), ('Second', 'First', steps.CURRENT))
        with self.assertRaises(ValueError):
            steps.approve(faq, 'q01', '  ', 'Lead')


class Repeats(unittest.TestCase):
    def faq(self, approved=None):
        a, b, c = entry(item('1'), item('2'), approved=approved), entry(item('3', said='Four')), entry(item('4'))
        a.update(status=steps.CURRENT if approved else steps.SAME, versions=[{'answer': 'Two', 'calls': ['1', '2']}])
        b.update(id='q02', question='When can I start?')
        c.update(id='q03', question='Is there a contract?')
        return dict(steps.empty(), entries=[a, b, c], made=3)

    def asker(self, headings):
        def reply(name, *rest):
            if name == 'same':
                return {'groups': [{'reason': '', 'headings': headings, 'question': 'How long until I can start?'}]}
            if name == 'recheck':
                return {'answers': [{'answer': 3, 'conflicts': True, 'reason': ''}]}
            return {'versions': [{'answer': 'Two', 'answers': [1, 2]}, {'answer': 'Four', 'answers': [3]}],
                    'unrelated': [], 'draft': 'New draft'}
        return reply

    def test_merging_keeps_every_call_and_wording(self):
        faq = self.faq()
        steps.suggest(faq, self.asker([1, 2, 9]))
        self.assertEqual(len(faq['entries']), 3)  # nothing changes until a person agrees
        steps.settle(faq, ['q01', 'q02'], True)
        one = faq['entries'][0]
        self.assertEqual(([x['id'] for x in faq['entries']], one['status'], one['draft'], [a['call'] for a in one['heard']]),
                         (['q01', 'q03'], steps.DIFFERENT, 'New draft', ['1', '2', '3']))
        self.assertEqual(one['also'], ['How long is setup?', 'When can I start?'])
        self.assertEqual(faq['suggestions'], [])

    def test_an_approved_answer_survives_and_is_checked(self):
        faq = self.faq({'text': 'Two weeks', 'by': 'Lead', 'on': 'd'})
        steps.suggest(faq, self.asker([1, 2]))
        one = steps.settle(faq, ['q01', 'q02'], True)
        self.assertEqual((one['approved']['text'], one['status']), ('Two weeks', steps.SOME_DIFFER))

    def test_a_no_is_remembered(self):
        faq = self.faq()
        steps.suggest(faq, self.asker([1, 2]))
        steps.settle(faq, ['q01', 'q02'], False)
        steps.suggest(faq, self.asker([1, 2]))
        self.assertEqual((faq['suggestions'], len(faq['entries'])), ([], 3))

    def test_a_suggestion_that_is_out_of_date_goes_to_the_expert(self):
        faq = self.faq()
        steps.suggest(faq, self.asker([1, 2]))
        steps.approve(faq, 'q01', 'Two weeks', 'Lead')
        one = steps.settle(faq, ['q01', 'q02'], True)
        self.assertEqual((one['approved']['text'], one['status']), ('Two weeks', steps.CHANGED))

    def test_merging_by_hand_and_new_ids(self):
        faq = self.faq()
        one = steps.merge(faq, ['q02', 'q03'], 'When can I start?')
        self.assertEqual((one['status'], len(faq['entries'])), (steps.DIFFERENT, 2))
        with self.assertRaises(ValueError):
            steps.merge(faq, ['q01', 'q01'])
        replies = {'assign': {'items': []}, 'plan': {'headings': []}, 'same': {'groups': []}}
        steps.update(faq, 'b', [item('9', question='New?')], [], TOPICS, lambda name, *a: replies[name])
        self.assertEqual(faq['entries'][-1]['id'], 'q04')  # an ID is never used twice


class Model(unittest.TestCase):
    def test_reply_is_saved_without_the_key_and_reused(self):
        sent = []

        def sender(body):
            sent.append(body)
            return {'status': 'completed', 'output': [{'content': [{'type': 'output_text', 'text': '{"a": 1}'}]}]}
        before = model.SAVED
        with tempfile.TemporaryDirectory() as folder:
            model.SAVED = pathlib.Path(folder)
            try:
                first, again = (model.ask('x', 'do', [1], {}, sender) for _ in range(2))
                self.assertEqual((first, again, len(sent)), ({'a': 1}, {'a': 1}, 1))
                self.assertNotIn('Bearer', next(model.SAVED.iterdir()).read_text())
                with self.assertRaises(model.ModelError):
                    model.ask('y', 'do', [1], {}, lambda b: {'status': 'incomplete'})
            finally:
                model.SAVED = before


class Page(unittest.TestCase):
    def test_words_from_calls_are_escaped(self):
        x = entry(item('1', said='<script>x</script>'), item('2'))
        x.update(status=steps.SAME, draft='<b>hi</b>')
        shown = page.render(dict(steps.empty(), entries=[x]), {}, 'token')
        self.assertNotIn('<script>x', shown)
        self.assertNotIn('<b>hi', shown)

    def test_reps_only_see_approved_answers(self):
        entries = []
        for status, words in ((steps.CURRENT, 'Good'), (steps.CHANGED, 'Old'), (steps.DIFFERENT, None)):
            x = entry(item('1'), item('2'), approved=words and {'text': words, 'by': 'Lead', 'on': 'd'})
            entries.append(dict(x, status=status, draft='A draft', question='Q ' + status))
        entries.append(dict(entry(item('3')), question='Heard once'))
        shown = page.render_for_reps({'entries': entries}, {FIRST: 'Head of sales'})
        self.assertIn('Good', shown)
        for hidden in ('Old', 'A draft', 'Heard once', 'Two weeks'):
            self.assertNotIn(hidden, shown)
        self.assertEqual(shown.count('head of sales'), 2)

    def test_the_article(self):
        good = entry(item('1'), item('2'), approved={'text': 'Two <weeks>', 'by': 'Head of sales', 'on': '2026-11-01'})
        good['status'] = steps.CURRENT
        old = dict(good, id='q02', question='Old?', approved=dict(good['approved'], text='Stale'), status=steps.CHANGED)
        none = dict(entry(item('3'), item('4')), id='q03', question='New?', status=steps.DIFFERENT, draft='A draft')
        faq, who = dict(steps.empty(), entries=[good, old, none]), {FIRST: 'Head of sales'}
        body, sent = page.article(faq, who, '2026-12-29')
        for shown in ('December 29, 2026', 'Two &lt;weeks&gt;', 'November 1, 2026', 'Old?', 'New?'):
            self.assertIn(shown, body)
        for hidden in ('Stale', 'What changed'):
            self.assertNotIn(hidden, body)
        self.assertIn('Old?</strong> Being checked.', body)
        self.assertNotIn('A draft', body)
        faq['article'] = sent
        self.assertNotIn('What changed', page.article(faq, who, '2026-12-30')[0])
        old.update(status=steps.CURRENT, approved=dict(old['approved'], text='Fresh'))
        body = page.article(faq, who, '2026-12-30')[0]
        self.assertIn('<strong>Updated:</strong> Old?', body)
        self.assertEqual(body.count('Approved by'), 1)  # the same person and date, so it is said once
        old['approved']['on'] = '2026-12-30'
        self.assertEqual(page.article(faq, who, '2026-12-30')[0].count('Approved by'), 2)

    def test_approving_on_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder) / 'faq.json'
            x = entry(item('1'), item('2'))
            x.update(status=steps.SAME, draft='Two weeks')
            y = dict(entry(item('3')), id='q02', question='When can I start?')
            z = dict(entry(item('4')), id='q03', question='Contract?')
            steps.save(path, dict(steps.empty(), entries=[x, y, z], suggestions=[{
                'ids': ['q01', 'q02'], 'question': 'How long?', 'reason': '', 'based_on': [], 'result': {}}]))
            server = page.make_server(path, {FIRST: 'Head of sales'}, 0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = 'http://127.0.0.1:%d' % server.server_port
            web = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                shown = web.open(base).read().decode()
                token = shown.split('name="token" value="')[1].split('"')[0]

                def post(**form):
                    return web.open(base + '/approve', urllib.parse.urlencode(form).encode())
                for form, code in (({'token': 'no', 'id': 'q01', 'answer': 'x'}, 403), ({'token': token, 'id': 'q01'}, 400)):
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post(**form)
                    self.assertEqual(caught.exception.code, code)
                    caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    web.open(urllib.request.Request(base, headers={'Host': 'other.example'}))
                self.assertEqual(caught.exception.code, 404)
                caught.exception.close()
                self.assertIn('Approved by Head of sales', post(token=token, id='q01', answer='Two or four').read().decode())
                self.assertEqual(steps.load(path)['entries'][0]['approved']['text'], 'Two or four')

                def go(where, **form):
                    return web.open(base + where, urllib.parse.urlencode(dict(form, token=token)).encode()).read().decode()
                self.assertIn('These look like the same question', shown)
                self.assertNotIn('These look like the same question', go('/settle', ids='q01,q02', same='yes'))
                self.assertEqual(len(steps.load(path)['entries']), 2)
                go('/merge', id='q01', other='q03')
                self.assertEqual(len(steps.load(path)['entries'][0]['heard']), 4)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    go('/settle', ids='q01,q02', same='yes')
                self.assertEqual(caught.exception.code, 400)
                caught.exception.close()
            finally:
                server.shutdown()
                server.server_close()


class FakeHubSpot:
    """Stand-in that keeps calls and transcripts in memory."""

    def __init__(self, account=1, takes='owned'):
        self.account, self.takes, self.calls, self.transcripts, self.writes = account, takes, {}, {}, 0
        self.made_by, self.articles = {}, {}

    def __call__(self, method, path, body=None):
        self.writes += method != 'GET'
        if path.startswith(hubspot.ARTICLES):
            if method == 'GET':
                return {'results': list(self.articles.values())}
            if method == 'POST':
                self.articles['5'] = dict(body, id='5', state='DRAFT')
                return self.articles['5']
            assert path.endswith('/5/draft'), path  # never the live article, and never publish
            return self.articles['5'].update(body) or self.articles['5']
        if path.startswith('/account-info'):
            return {'portalId': self.account, 'accountType': 'DEVELOPER_TEST'}
        if path.startswith(hubspot.TRANSCRIPTS):
            if method == 'GET':
                return self.transcripts[path.rsplit('/', 1)[1]]
            if self.takes == 'never':
                raise hubspot.HubSpotError('no', 403)
            call = str(body['engagementId'])
            owner = self.made_by[call] if self.takes == 'owned from the start' else self.calls[call]['properties'].get(
                'hs_call_app_id')
            if owner != '9' or self.takes == 'never owned':
                raise hubspot.HubSpotError('The given engagement `%s` is not owned by your app `9`.' % call, 401)
            new = 'T%d' % (len(self.transcripts) + 1)
            self.transcripts[new] = {'transcriptUtterances': list(reversed(body['transcriptCreateUtterances']))}
            return {'id': new}
        if method == 'GET':  # two to a page, to check that every page is read
            records, start = list(self.calls.values()), int((path + '&after=0').split('&after=')[1])
            more = {'next': {'after': str(start + 2)}} if start + 2 < len(records) else {}
            return {'results': records[start:start + 2], 'paging': more}
        if method == 'POST':
            new = str(len(self.calls) + 1)
            self.calls[new] = {'id': new, 'properties': dict(body['properties'])}
            self.made_by[new] = body['properties'].get('hs_call_app_id')
            return self.calls[new]
        self.calls[path.rsplit('/', 1)[1]]['properties'].update(body['properties'])


class HubSpot(unittest.TestCase):
    def setUp(self):
        self.files = steps.read_calls(steps.HERE / 'calls' / 'batch-1')
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.before, hubspot.ACCOUNT = hubspot.ACCOUNT, pathlib.Path(folder.name) / 'account'
        self.addCleanup(lambda: setattr(hubspot, 'ACCOUNT', self.before))
        hubspot.ACCOUNT.write_text('1')

    def test_calls_come_back_unchanged(self):
        for takes in ('owned', 'owned from the start', 'never owned', 'never'):
            fake = FakeHubSpot(takes=takes)
            fake('POST', hubspot.CALLS, {'properties': hubspot.fields_for(self.files[0], 0, None)})  # left by a failed run
            fake('POST', hubspot.CALLS, {'properties': {'hs_call_title': 'Sample call', 'hs_timestamp': '2026-01-01T'}})
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(hubspot.load(self.files, fake), 40)
                self.assertEqual(hubspot.load(self.files, fake), 0)  # loading again adds nothing
            calls, ids = hubspot.pull(send=fake)
            self.assertEqual(sorted(calls, key=lambda c: c['call']), self.files)
            self.assertEqual(hubspot.pull(ids, send=fake), ([], []))
            self.assertEqual(len(hubspot.pull(until='2026-10-07', send=fake)[0]),
                             sum(c['date'] <= '2026-10-07' for c in self.files))
            for t in fake.transcripts.values():  # as HubSpot might label the speakers on a call it recorded
                for u in t['transcriptUtterances']:
                    u['speaker'] = dict(u['speaker'], id='speaker-1')
            if takes.startswith('owned'):
                with contextlib.redirect_stdout(io.StringIO()) as printed:
                    self.assertEqual(hubspot.pull(send=fake), ([], []))
                self.assertIn('40 calls left out', printed.getvalue())

    def test_a_hidden_or_cut_off_key_is_caught(self):
        key = 'pat-na2-' + 'a1' * 16
        for pasted in (key, ' %s\n' % key, 'Bearer ' + key, '\x1b[200~%s\x1b[201~' % key):
            self.assertEqual(hubspot.clean_key(pasted), key)
        for pasted in ('', 'pat-na2-' + '*' * 30, '\u2022' * 40, 'pat-na2-a1', 'Call FAQ tool for my calls'):
            with self.assertRaises(hubspot.HubSpotError):
                hubspot.clean_key(pasted)

    def test_the_faq_is_saved_as_a_draft_and_then_updated(self):
        fake = FakeHubSpot()
        with self.assertRaises(hubspot.HubSpotError):  # no knowledge base has been set
            hubspot.save_draft('FAQ', 's', '<p>1</p>', send=fake)
        hubspot.ACCOUNT.write_text('1\n77\n88\n')
        self.assertEqual(hubspot.save_draft('FAQ', 's', '<p>1</p>', send=fake), ('5', True))
        self.assertEqual(hubspot.save_draft('FAQ', 's', '<p>2</p>', send=fake), ('5', False))
        fake.articles['5']['title'] = 'Renamed by a person'
        self.assertEqual(hubspot.save_draft('FAQ', 's', '<p>2</p>', '5', send=fake), ('5', False))
        self.assertEqual(fake.articles['5']['title'], 'Renamed by a person')
        one = fake.articles['5']
        self.assertEqual((one['accessType'], one['accessGroupIds']), ('ACCESS_GROUP_MEMBERSHIP', ['88']))
        self.assertEqual((one['body'], one['state'], one['knowledgeBaseId'], len(fake.articles)), ('<p>2</p>', 'DRAFT', '77', 1))
        with self.assertRaises(hubspot.HubSpotError):
            hubspot.save_draft('FAQ', 's', 'x', send=FakeHubSpot(account=2))

    def test_nothing_is_written_to_another_account(self):
        fake = FakeHubSpot(account=2)
        with self.assertRaises(hubspot.HubSpotError):
            hubspot.load(self.files, fake)
        hubspot.ACCOUNT.unlink()
        with self.assertRaises(hubspot.HubSpotError):
            hubspot.load(self.files, fake)
        self.assertEqual(fake.writes, 0)


class WholeRun(unittest.TestCase):
    def run_all(self, base, repeats):
        expected = json.loads((base / 'answer-key' / 'questions.json').read_text())
        owners = {owner: topic for topic, owner in callfaq.approvers(base).items()}
        perfect_reader.key = json.loads((base / 'answer-key' / 'by-call.json').read_text())
        perfect_reader.topic = {number: owners[x['owner']] for number, x in expected.items()}
        perfect_reader.by_line, perfect_reader.repeats, faq, merged = {}, repeats, steps.empty(), 0
        for number in (1, 2):
            found = []
            for call in steps.read_calls(base / 'calls' / ('batch-%d' % number)):
                data = [{'line': n, 'speaker': x['who'], 'words': x['words']} for n, x in enumerate(call['lines'], 1)]
                perfect_reader.by_line[json.dumps(data)] = call['call']
                kept, dropped = steps.extract(call, perfect_reader)
                self.assertEqual(dropped, [])
                found += kept
            steps.update(faq, 'batch-%d' % number, found, [], callfaq.topics(base), perfect_reader)
            for group in list(faq['suggestions']):
                steps.settle(faq, group['ids'], True)
                merged += 1
            rows = score.measure(faq, base)['rows']
            self.assertEqual(len(rows), len(expected))
            self.assertEqual([r for r in rows if not r['right'] or not r['owner_right'] or r['extra']
                              or r['found'] != r['in_key']], [])
            if number == 1:
                score.approve_samples(faq, base)
        return merged

    def test_a_perfect_reader_scores_full_marks(self):
        """If the calls were read perfectly, the steps should reach every status in the keys."""
        for base in callfaq.TESTS.values():
            self.assertEqual(self.run_all(base, repeats=False), 0)

    def test_repeats_that_are_merged_score_the_same(self):
        for base in callfaq.TESTS.values():
            self.assertGreater(self.run_all(base, repeats=True), 0)

    def test_the_tool_never_opens_the_key(self):
        for name in ('steps.py', 'model.py', 'page.py', 'hubspot.py'):
            self.assertNotIn('answer-key', (steps.HERE / name).read_text())


if __name__ == '__main__':
    unittest.main()
