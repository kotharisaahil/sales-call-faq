"""The review page. It runs only on your own computer."""
import datetime
import html
import http.server
import secrets
import urllib.parse
import webbrowser

import steps

e = lambda value: html.escape(str(value), quote=True)

STYLE = """
:root{--ink:#22262b;--soft:#5d6670;--line:#e3e4e1;--paper:#fafaf8;--card:#fff;--act:#1d5c55;--warn:#8a4b10;--warnbg:#fbf1e4}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:820px;margin:0 auto;padding:40px 20px 80px}h1{font-size:1.6rem;margin:0 0 4px}h2{font-size:1.15rem;margin:40px 0 12px}
p{margin:0 0 10px}.soft{color:var(--soft);font-size:.92rem}section.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:0 0 14px}
h3{font-size:1.02rem;margin:0 0 6px}.tag{display:inline-block;font-size:.8rem;font-weight:600;padding:2px 9px;border-radius:99px;background:#eef1ef;color:var(--act);margin:0 8px 8px 0}
.tag.warn{background:var(--warnbg);color:var(--warn)}ul{margin:6px 0 12px;padding-left:20px}li{margin:0 0 6px}
textarea{width:100%;min-height:84px;font:inherit;padding:10px;border:1px solid #bfc4c0;border-radius:8px}label{display:block;font-weight:600;margin:10px 0 4px}
button{font:inherit;font-weight:600;color:#fff;background:var(--act);border:0;border-radius:8px;padding:9px 18px;margin-top:10px;cursor:pointer}
button.plain{background:#fff;color:var(--act);border:1px solid var(--act);margin-left:8px}select{font:inherit;padding:7px;border:1px solid #bfc4c0;border-radius:8px;max-width:100%}
button:focus-visible,select:focus-visible,textarea:focus-visible,summary:focus-visible{outline:3px solid #9cc9c2;outline-offset:2px}details{margin-top:10px}summary{cursor:pointer;color:var(--act)}
"""


def quotes(entry):
    rows = []
    for a in entry['heard']:
        said = ' '.join(a['quotes']) if a['answered'] else 'No clear answer given.'
        rows.append('<li><strong>Call %s, %s</strong> (%s)<br>Customer: “%s”<br>Rep: %s</li>' % (
            e(a['call']), e(a['rep']), e(a['date']), e(a['asked']), '“%s”' % e(said) if a['answered'] else e(said)))
    return '<details><summary>See what was said on each call</summary><ul>%s</ul></details>' % ''.join(rows)


def hidden(token, **fields):
    return ''.join('<input type="hidden" name="%s" value="%s">' % (e(k), e(v)) for k, v in dict(fields, token=token).items())


def suggestion(group, entries, token):
    """Two or more headings that may be the same question."""
    some = [x for x in entries if x['id'] in group['ids']]
    rows = ''.join('<li><strong>%s</strong> <span class="soft">(%d %s)</span><br>%s</li>' % (
        e(x['question']), steps.calls_in(x['heard']), 'call' if steps.calls_in(x['heard']) == 1 else 'calls',
        e(x['approved']['text'] if x['approved'] else '; '.join(v['answer'] for v in x['versions'][:3]) or
          next((a['said'] for a in x['heard'] if a['answered']), 'No clear answer given.'))) for x in some)
    buttons = ('<form method="post" action="/settle">%s<button name="same" value="yes">Merge</button>'
               '<button class="plain" name="same" value="no">Keep separate</button></form>'
               % hidden(token, ids=','.join(group['ids']))) if token else ''
    return ('<section class="card"><h3>These look like the same question</h3><ul>%s</ul><p>Merged, they would be: '
            '<strong>%s</strong></p>%s</section>' % (rows, e(group['question']), buttons))


def merge_by_hand(entry, entries, token):
    others = ''.join('<option value="%s">%s</option>' % (e(x['id']), e(x['question']))
                     for x in entries if x['id'] != entry['id'])
    return ('<form method="post" action="/merge">%s<label for="m-%s">Same question as</label><select id="m-%s" '
            'name="other">%s</select><button class="plain">Merge</button></form>'
            % (hidden(token, id=entry['id']), e(entry['id']), e(entry['id']), others)) if others else ''


def card(entry, approvers, token, entries=()):
    status, calls = entry['status'], steps.calls_in(entry['heard'])
    warn = '' if status in (steps.SAME, steps.CURRENT) else ' warn'
    out = ['<section class="card" id="%s"><h3>%s</h3>' % (e(entry['id']), e(entry['question'])),
           '<span class="tag%s">%s</span><span class="soft">Asked in %d calls</span>' % (warn, e(status), calls)]
    if entry['approved']:
        a = entry['approved']
        out.append('<p>%s</p><p class="soft">Approved by %s on %s</p>' % (e(a['text']), e(a['by']), e(a['on'])))
        if entry['conflicts']:
            out.append('<p><strong>New calls that don’t match:</strong></p><ul>%s</ul>' % ''.join(
                '<li>Call %s, %s: %s</li>' % (e(c['call']), e(c['rep']), e(c['said'])) for c in entry['conflicts']))
    elif len(entry['versions']) > 1:
        out.append('<p><strong>What reps are saying:</strong></p><ul>%s</ul>' % ''.join(
            '<li>%s <span class="soft">(%d %s)</span></li>' % (
                e(v['answer']), len(v['calls']), 'call' if len(v['calls']) == 1 else 'calls')
            for v in entry['versions']))
    waiting = steps.still_waiting(entry)
    if waiting:
        out.append('<p><strong>Customers to get back to:</strong> %s. The rep had no answer on %s.</p>' % (
            e(', '.join('call %s (%s)' % pair for pair in waiting)), 'that call' if len(waiting) == 1 else 'those calls'))
    out.append(quotes(entry))
    if token and status in steps.NEEDS_EXPERT:
        who = approvers.get(entry['topic'], 'Sales lead')
        draft = entry['approved']['text'] if entry['approved'] else entry['draft']
        out.append('<form method="post" action="/approve"><input type="hidden" name="token" value="%s">'
                   '<input type="hidden" name="id" value="%s"><label for="t-%s">Answer, for the %s to check</label>'
                   '<textarea id="t-%s" name="answer" required>%s</textarea><button>Approve this answer</button></form>'
                   % (e(token), e(entry['id']), e(entry['id']), e(who[0].lower() + who[1:]), e(entry['id']), e(draft)))
    if token:
        out.append('<details><summary>Merge with another question</summary>%s</details>'
                   % merge_by_hand(entry, entries, token))
    return ''.join(out) + '</section>'


def render(faq, approvers, token=''):
    ready = [x for x in faq['entries'] if x['status']]
    todo = sorted((x for x in ready if x['status'] in steps.NEEDS_EXPERT),
                  key=lambda x: (steps.NEEDS_EXPERT.index(x['status']), -steps.calls_in(x['heard'])))
    watch = [x for x in ready if x['status'] in (steps.SOME_DIFFER, steps.NOT_KNOWN)]
    done = [x for x in ready if x['status'] == steps.CURRENT]
    once = [x for x in faq['entries'] if not x['status']]
    calls = len({a['call'] for x in faq['entries'] for a in x['heard']})

    def part(title, note, entries):
        return '<h2>%s</h2><p class="soft">%s</p>%s' % (
            title, note, ''.join(card(x, approvers, token, faq['entries']) for x in entries)) if entries else ''
    body = ['<h1>Customer questions</h1><p class="soft">Built from %d calls</p>' % calls,
            '<h2>Possible repeats</h2><p class="soft">Settle these first, so each question has one answer.</p>' + ''.join(
                suggestion(g, faq['entries'], token) for g in faq['suggestions']) if faq['suggestions'] else '',
            part('Needs an expert', 'Check the answer, change it if needed, then approve it.', todo),
            part('Share with reps', 'These have an approved answer, but it isn’t being used on every call.', watch),
            part('Approved answers', 'Reps can use these on calls.', done)]
    if once:
        body.append('<h2>Heard once</h2><p class="soft">Kept out of the FAQ until another customer asks.</p><ul>%s</ul>'
                    % ''.join('<li>%s <span class="soft">(call %s)</span></li>' % (
                        e(x['question']), e(x['heard'][0]['call'])) for x in once))
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width, initial-scale=1"><title>Customer questions</title><style>%s</style></head>'
            '<body><main>%s</main></body></html>' % (STYLE, ''.join(body)))


def render_for_reps(faq, approvers):
    """The FAQ reps read: approved answers only, by topic."""
    ready = [x for x in faq['entries'] if x['status']]
    good = [x for x in ready if x['approved'] and x['status'] != steps.CHANGED]
    checking = [x for x in ready if x['approved'] and x['status'] == steps.CHANGED]
    waiting = [x for x in ready if not x['approved']]
    owner = lambda x: approvers.get(x['topic'], 'Sales lead').lower()
    out = ['<h1>Answers to common customer questions</h1>'
           '<p class="soft">Every answer here has been approved by the person responsible for it.</p>']
    if checking:
        out.append('<h2>Being checked</h2><p class="soft">These answers may be out of date. Check before you use them.</p>')
        out += ['<section class="card"><h3>%s</h3><p>Ask the %s for the current answer.</p></section>' % (
            e(x['question']), e(owner(x))) for x in checking]
    for topic in dict.fromkeys(list(approvers) + [x['topic'] for x in good]):
        some = [x for x in good if x['topic'] == topic]
        if some:
            out.append('<h2>%s</h2>' % e(topic))
            out += ['<section class="card"><h3>%s</h3><p>%s</p><p class="soft">Approved by the %s on %s</p></section>' % (
                e(x['question']), e(x['approved']['text']), e(x['approved']['by'].lower()), e(x['approved']['on']))
                for x in sorted(some, key=lambda x: -steps.calls_in(x['heard']))]
    if waiting:
        out.append('<h2>No approved answer yet</h2><p class="soft">Tell the customer you’ll check and get back to them.'
                   '</p><ul>%s</ul>' % ''.join('<li>%s <span class="soft">(ask the %s)</span></li>' % (
                       e(x['question']), e(owner(x))) for x in waiting))
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width, initial-scale=1"><title>Answers to common customer questions</title>'
            '<style>%s</style></head><body><main>%s</main></body></html>' % (STYLE, ''.join(out)))


def day(iso):
    date = datetime.date.fromisoformat(iso)
    return '%s %d, %d' % (date.strftime('%B'), date.day, date.year)


def article(faq, approvers, today):
    """The FAQ for reps as a help article: plain headings and paragraphs, so it takes on the look of the site.

    HubSpot shows h2 as ordinary text inside an article, so sections use h3.
    """
    ready = [x for x in faq['entries'] if x['status']]
    good = [x for x in ready if x['approved'] and x['status'] != steps.CHANGED]
    checking = [x for x in ready if x['approved'] and x['status'] == steps.CHANGED]
    waiting = [x for x in ready if not x['approved']]
    owner = lambda x: approvers.get(x['topic'], 'Sales lead').lower()
    before, now = faq.get('article', {}), {x['id']: x['approved']['text'] for x in good}
    now.update({x['id']: '' for x in checking})
    changes = []
    for x in checking + good:
        if x['id'] not in before:
            word = 'Added' if now[x['id']] else 'Being checked'
        elif before[x['id']] != now[x['id']]:
            word = 'Updated' if now[x['id']] else 'Being checked'
        else:
            continue
        changes.append('<li><strong>%s:</strong> %s</li>' % (word, e(x['question'])))
    signed = lambda x: '<em>Approved by the %s, %s</em>' % (e(x['approved']['by'].lower()), day(x['approved']['on']))
    out = ['<p><strong>Last updated:</strong> %s</p>' % day(today)]
    if before and changes:
        out.append('<h3>What changed</h3><ul>%s</ul>' % ''.join(changes))
    for topic in dict.fromkeys(list(approvers) + [x['topic'] for x in good]):
        some = [x for x in good if x['topic'] == topic]
        if some:
            same = len({signed(x) for x in some}) == 1  # then say who approved them once, under the heading
            out.append('<h3>%s</h3>' % e(topic) + ('<p>%s</p>' % signed(some[0]) if same else ''))
            out += ['<p><strong>%s</strong><br>%s%s</p>' % (
                e(x['question']), e(x['approved']['text']), '' if same else '<br>' + signed(x))
                for x in sorted(some, key=lambda x: -steps.calls_in(x['heard']))]
    if checking or waiting:
        out.append('<h3>No approved answer yet</h3><p>Tell the customer you’ll check and get back to them.</p><ul>%s</ul>'
                   % ''.join('<li><strong>%s</strong> %sAsk the %s.</li>' % (
                       e(x['question']), 'Being checked. ' if x in checking else '', e(owner(x)))
                       for x in checking + waiting))
    return ''.join(out), now


def save_for_reps(folder, faq, approvers):
    (folder / 'faq-for-reps.html').write_text(render_for_reps(faq, approvers))


def make_server(path, approvers, port=8765):
    token = secrets.token_urlsafe(16)

    class Handler(http.server.BaseHTTPRequestHandler):
        def local(self):
            return self.headers.get('Host', '') in ('127.0.0.1:%d' % self.server.server_port,
                                                    'localhost:%d' % self.server.server_port)

        def reply(self, code, content='', where=None):
            self.send_response(code)
            if where:
                self.send_header('Location', where)
            data = content.encode()
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.local() or self.path != '/':
                return self.reply(404, 'Not found')
            self.reply(200, render(steps.load(path), approvers, token))

        def do_POST(self):
            size = int(self.headers.get('Content-Length') or 0)
            if not self.local() or self.path not in ('/approve', '/settle', '/merge') or size > 20000:
                return self.reply(404, 'Not found')
            form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(size).decode()).items()}
            if not secrets.compare_digest(form.get('token', ''), token):
                return self.reply(403, 'Reload the page and try again')
            faq = steps.load(path)
            entry = next((x for x in faq['entries'] if x['id'] == form.get('id')), None)
            try:
                if self.path == '/settle':
                    steps.settle(faq, form.get('ids', '').split(','), form.get('same') == 'yes')
                elif self.path == '/merge':
                    steps.merge(faq, [form.get('id'), form.get('other')], entry and entry['question'])
                else:
                    steps.approve(faq, form.get('id'), form.get('answer', ''),
                                  approvers.get(entry['topic'], 'Sales lead') if entry else '')
            except (ValueError, StopIteration):
                return self.reply(400, 'That didn’t work. The answer may be empty, or the page may be out of date. '
                                       'Go back and reload it.')
            steps.save(path, faq)
            save_for_reps(path.parent, faq, approvers)
            self.reply(303, where='/')

        def log_message(self, *args):
            pass

    return http.server.HTTPServer(('127.0.0.1', port), Handler)


def serve(path, approvers):
    server = make_server(path, approvers)
    address = 'http://127.0.0.1:%d/' % server.server_port
    print('Review page: %s  (press Control-C to stop)' % address)
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')
