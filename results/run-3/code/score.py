"""Compare the FAQ with the answer key. Only this file reads the key. The tool itself never does."""
import json

import steps


def by_question(batches, base=steps.HERE):
    """Return {question number: calls that contain it} for the batches that have been added."""
    calls = {path.stem for name in batches for path in (base / 'calls' / name).glob('*.txt')}
    result = {}
    for call, questions in json.loads((base / 'answer-key' / 'by-call.json').read_text()).items():
        if call in calls:
            for number in questions:
                result.setdefault(number, set()).add(call)
    return result


def match(key, entries):
    """Pair each question in the key with the entry that shares the most calls. Each entry is used once."""
    pairs = sorted(((len(calls & {a['call'] for a in entry['heard']}) / len(calls | {a['call'] for a in entry['heard']}),
                     number, entry['id']) for number, calls in key.items() for entry in entries), reverse=True)
    chosen, used = {}, set()
    for overlap, number, entry_id in pairs:
        if overlap > 0 and number not in chosen and entry_id not in used:
            chosen[number] = entry_id
            used.add(entry_id)
    return chosen


def measure(faq, base=steps.HERE):
    key = by_question(faq['batches'], base)
    expected = json.loads((base / 'answer-key' / 'questions.json').read_text())
    entries = {x['id']: x for x in faq['entries'] if x['status']}
    chosen, rows = match(key, entries.values()), []
    stage = 'after_batch_%d' % len(faq['batches'])
    for number in sorted(key, key=int):
        entry = entries.get(chosen.get(number))
        heard = {a['call'] for a in entry['heard']} if entry else set()
        want = expected[number][stage]
        rows.append({'number': number, 'question': expected[number]['question'], 'entry': entry['question'] if entry else '',
                     'in_key': len(key[number]), 'found': len(key[number] & heard), 'extra': len(heard - key[number]),
                     'want': want, 'got': entry['status'] if entry else 'Not found',
                     'right': bool(entry) and entry['status'] == want})
    return {'rows': rows, 'unmatched': [x['question'] for i, x in entries.items() if i not in chosen.values()]}


def approve_samples(faq, base=steps.HERE):
    """Play the experts in the test run: approve the key's answer for each question the tool found."""
    expected, entries = json.loads((base / 'answer-key' / 'questions.json').read_text()), [x for x in faq['entries'] if x['status']]
    owners = json.loads((base / 'approvers.json').read_text())
    for number, entry_id in match(by_question(faq['batches'], base), entries).items():
        entry = next(x for x in entries if x['id'] == entry_id)
        steps.approve(faq, entry_id, expected[number]['approved'], owners[entry['topic']], on='2026-11-01')


def report(faq, base=steps.HERE):
    if not faq['batches']:
        return 'Nothing to score yet. Add a batch first.'
    result = measure(faq, base)
    rows = result['rows']
    total, found = sum(r['in_key'] for r in rows), sum(r['found'] for r in rows)
    out = ['%-3s %-42s %-9s %-6s %-18s %s' % ('#', 'Question in the key', 'Found', 'Extra', 'Expected', 'Tool said')]
    for r in rows:
        out.append('%-3s %-42s %-9s %-6d %-18s %s%s' % (
            r['number'], r['question'], '%d of %d' % (r['found'], r['in_key']), r['extra'], r['want'], r['got'],
            '' if r['right'] else '   <-- different'))
    out += ['', 'Questions found on calls: %d of %d' % (found, total),
            'Placed under the wrong question: %d' % sum(r['extra'] for r in rows),
            'Status right: %d of %d' % (sum(r['right'] for r in rows), len(rows)),
            'Entries that are not in the key: %s' % (', '.join(result['unmatched']) or 'none')]
    return '\n'.join(out)
