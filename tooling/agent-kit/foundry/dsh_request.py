"""What `/kit optimize <words>` may ask (G1040-G1049): the request as the job's record keeps it.

A request is `{"text": the words as given, "by": "person" | "agent"}`. PERSON: typed as a slash command, so the text is
the person's own words and a change may rest on it alone, citing `{"request": true}`. AGENT: passed on by the model through
the `kit` tool; it sets the job's topic and gives no authority, so a change still cites a real event or commit. The Host
says which (dsh/host/router.js); anything but `person` counts as the agent.
"""
import re

MOST = 2000


def problem(kit, request):
    """Why no job starts for REQUEST, as one line for the person that never quotes it; None when it is fine."""
    text = request.get('text') if isinstance(request, dict) else None
    if not isinstance(text, str) or not text.strip():
        return 'The request is empty. Nothing was started.'
    if len(text) > MOST:
        return (f'The request is {len(text)} characters long; at most {MOST} are read, and none are cut off for you. '
                'Shorten it, or put the detail in a file of the repository and name the file. Nothing was started.')
    if re.search('[\x00\ud800-\udfff]', text):
        return 'The request holds characters that are no text. Nothing was started.'
    shapes = kit.load('feedback_check').SHAPES
    if any(re.search(pattern, text) for _, _, pattern in shapes) or kit.load('secret_check').holds(text.encode()):
        return ('The request holds what looks like a secret (a key or token). Nothing was started and nothing was recorded for a '
                'job. Say where the secret is kept instead; if it is real, replace it, since this chat still shows it.')
    return None


def kept(request):
    """REQUEST as the job's row holds it."""
    return {'text': request['text'], 'by': 'person' if request.get('by') == 'person' else 'agent'}


def persons(row):
    """Whether ROW's job runs for words the person typed: only then may a change cite the request."""
    return (row.get('request') or {}).get('by') == 'person'


def citations(cite, asked):
    """The entries of CITE that count: `{"request": true}` only when ASKED, the person typed this job's request."""
    return [c for c in cite if not isinstance(c, dict) or 'request' not in c or (asked and c['request'] is True)]
