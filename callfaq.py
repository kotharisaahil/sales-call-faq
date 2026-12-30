"""Turn sales calls into an FAQ that stays current.

  python3 callfaq.py add batch-1    read the calls in calls/batch-1 and update the FAQ
  python3 callfaq.py review         open the page where experts approve answers
  python3 callfaq.py export         save the page as output/faq.html
  python3 callfaq.py test payroll coffee tutoring
                                    run the made-up calls of each company and score them against the answer key
  python3 callfaq.py add-hubspot    read the calls HubSpot has gained since the last time and update the FAQ
  python3 callfaq.py faq-to-hubspot payroll
                                    save the FAQ from a test as a draft article in HubSpot (leave out the name
                                    to use your own FAQ). A person publishes it.
  python3 callfaq.py hubspot-test   load the payroll calls into a HubSpot test account, then run the test from there
"""
import datetime
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import hubspot
import model
import page
import score
import steps
from model import ModelError

FAQ = steps.HERE / 'output' / 'faq.json'
TESTS = {'payroll': steps.HERE, 'coffee': steps.HERE / 'coffee-test', 'tutoring': steps.HERE / 'tutoring-test'}
RUNS = {'tutoring': 3}  # the model doesn't give the same result every time, so the fair test is run more than once
OUTPUT = steps.HERE / 'output'


def approvers(base=steps.HERE):
    return {topic: x['owner'] for topic, x in json.loads((base / 'approvers.json').read_text()).items()}


def topics(base=steps.HERE):
    return {topic: x['covers'] for topic, x in json.loads((base / 'approvers.json').read_text()).items()}


def add(name, path=FAQ, base=steps.HERE):
    folder = base / 'calls' / name
    calls = steps.read_calls(folder)
    if not calls:
        raise SystemExit('No calls found in %s' % folder)
    build(name, calls, path, base)


def build(name, calls, path, base=steps.HERE, ids=()):
    """Take a list of calls through every step and save the FAQ."""
    faq = steps.load(path)
    if name in faq['batches']:
        raise SystemExit('%s is already in the FAQ. Nothing was changed.' % name)
    print('Reading %d calls...' % len(calls))
    first = steps.extract(calls[0])  # asks for the key once, before the calls are read side by side
    with ThreadPoolExecutor(4) as pool:
        results = [first] + list(pool.map(steps.extract, calls[1:]))
    found = [item for kept, _ in results for item in kept]
    dropped = [item for _, lost in results for item in lost]
    print('Found %d questions. Grouping and comparing the answers...' % len(found))
    steps.update(faq, name, found, dropped, topics(base))
    faq['hubspot'] = faq.get('hubspot', []) + list(ids)
    steps.save(path, faq)
    page.save_for_reps(path.parent, faq, approvers(base))
    counts = {}
    for entry in faq['entries']:
        label = entry['status'] or 'Heard once'
        counts[label] = counts.get(label, 0) + 1
    for label, count in counts.items():
        print('  %-18s %d' % (label, count))
    if faq['suggestions']:
        print('  %d possible repeats to settle on the review page' % len(faq['suggestions']))
    if dropped:
        print('  %d items left out because their quotes did not check out' % len(dropped))


def add_hubspot():
    calls, ids = hubspot.pull(steps.load(FAQ).get('hubspot', []))
    if not calls:
        raise SystemExit('HubSpot has no new calls with a transcript.')
    build('HubSpot ' + datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), calls, FAQ, ids=ids)


def faq_to_hubspot(name=None):
    base, path = (TESTS[name], OUTPUT / name / 'faq.json') if name else (steps.HERE, FAQ)
    faq = steps.load(path)
    if not faq['entries']:
        raise SystemExit('There is no FAQ in %s yet.' % path)
    body, sent = page.article(faq, approvers(base), datetime.date.today().isoformat())
    subtitle = 'What to tell customers, and who approved it.' + (' Made-up test content.' if name else '')
    faq['article_id'], new = hubspot.save_draft('FAQs', subtitle, body, faq.get('article_id'))
    faq['article'] = sent
    steps.save(path, faq)
    print('%s the draft in HubSpot: Service > Knowledge Base. Check it there. Publishing it is up to you.' % (
        'Created' if new else 'Updated'))


def hubspot_test():
    """Load the payroll calls into the test account, then build the FAQ from what HubSpot gives back."""
    base = steps.HERE
    files = {n: steps.read_calls(base / 'calls' / ('batch-%d' % n)) for n in (1, 2)}
    print('Adding the made-up calls to the HubSpot test account...')
    print('%d calls added' % hubspot.load(files[1] + files[2]))

    def source(number, path):
        until = files[1][-1]['date'] if number == 1 else None
        calls, ids = hubspot.pull(steps.load(path).get('hubspot', []), until)
        calls.sort(key=lambda c: c['call'])  # HubSpot sorts by date, the files by number
        same = calls == files[number]
        print('Read %d new calls from HubSpot. %s' % (len(calls), 'They match the original files exactly.' if same
                                                     else 'They do NOT match the original files.'))
        if len(calls) != len(files[number]):
            raise SystemExit('Expected %d calls. Nothing was scored.' % len(files[number]))
        build('batch-%d' % number, calls, path, base, ids)
    test_run('hubspot-test', base, source)


def test_run(name, base=None, source=None, run=1):
    """Start from an empty FAQ each time. Saved replies make a repeat run free."""
    base, folder, parts = base or TESTS[name], OUTPUT / name, []
    if RUNS.get(name, 1) > 1:
        folder = folder / ('run-%d' % run)
    model.SAVED = steps.HERE / 'saved-replies' / ('run-%d' % run)
    path = folder / 'faq.json'
    steps.save(path, steps.empty())
    for number in (1, 2):
        print('\n%s, batch %d' % (folder.relative_to(OUTPUT), number))
        if source:
            source(number, path)
        else:
            add('batch-%d' % number, path, base)
        faq = steps.load(path)
        (folder / ('after-batch-%d-before-merging.html' % number)).write_text(page.render(faq, approvers(base)))
        parts.append('After batch %d, as the AI left it\n\n%s' % (number, score.report(faq, base)))
        decisions = score.settle_suggestions(faq, base)
        (folder / ('after-batch-%d.html' % number)).write_text(page.render(faq, approvers(base)))
        parts.append('After batch %d, once possible repeats were settled\n\n%s\n\n%s' % (
            number, '\n'.join(decisions) or 'No possible repeats were suggested.', score.report(faq, base)))
        if number == 1:
            score.approve_samples(faq, base)
        steps.save(path, faq)
        page.save_for_reps(folder, faq, approvers(base))
    text = 'Model: %s\n\n%s\n' % (model.MODEL, '\n\n\n'.join(parts))
    (folder / 'results.txt').write_text(text)
    print('Saved in %s' % folder)
    return score.measure(faq, base)


def test(names):
    lines = []
    for name in names:
        for run in range(1, RUNS.get(name, 1) + 1):
            rows = test_run(name, run=run)['rows']
            lines.append('%-10s run %d   questions filed correctly %3d of %3d   right conclusion %2d of %2d   '
                         'right expert %2d of %2d' % (
                             name, run, sum(r['found'] for r in rows), sum(r['in_key'] for r in rows),
                             sum(r['right'] for r in rows), len(rows), sum(r['owner_right'] for r in rows), len(rows)))
    summary = 'After all calls, once possible repeats were settled\n\n%s\n' % '\n'.join(lines)
    (OUTPUT / 'summary.txt').write_text(summary)
    print('\n' + summary)


def main(args):
    if args[:1] == ['add'] and len(args) == 2:
        add(args[1])
    elif args == ['review']:
        page.serve(FAQ, approvers())
    elif args == ['export']:
        target = FAQ.with_name('faq.html')
        target.write_text(page.render(steps.load(FAQ), approvers()))
        print('Saved', target)
    elif args == ['add-hubspot']:
        add_hubspot()
    elif args == ['faq-to-hubspot'] or (args[:1] == ['faq-to-hubspot'] and args[1:] == ['payroll']):
        faq_to_hubspot(*args[1:])
    elif args == ['hubspot-test']:
        hubspot_test()
    elif len(args) > 1 and args[0] == 'test' and all(name in TESTS for name in args[1:]):
        test(args[1:])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ModelError, hubspot.HubSpotError) as error:
        raise SystemExit('Stopped: %s' % error)
