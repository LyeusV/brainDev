"""Run one agent prompt in a brain folder and record what changed.

  python tools/agentScenario.py --brain C:\\LyeusV\\testBrain --id s02a --prompt "..." [--out DIR] [--agent claude]

Runs `claude -p` (model sonnet, acceptEdits) in --brain, then writes <out>/<brainName>-<id>.json:
prompt, answer (last result), messages (every assistant text of the session, from its transcript
~/.claude/projects/*/<session>.jsonl: a Stop hook turn hides the first answer), stopReminder (the card
reminder hook fired), seconds, cost, turns, files added/changed/removed (size) and unified diffs of changed text
files (capped). Default out: docs/references/referenceTests/raw next to this script.
"""
import argparse, difflib, hashlib, json, os, subprocess, sys, time
from pathlib import Path

SKIP = ('.git', '.obsidian', 'trash', '__pycache__')
TEXT = ('.md', '.json', '.jsonl', '.txt', '.toml', '.yml', '.yaml')

def scan(root):
    out = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            p = Path(dirpath, f)
            raw = p.read_bytes()
            text = raw.decode('utf-8', 'replace') if p.suffix in TEXT and len(raw) < 200_000 else None
            out[str(p.relative_to(root)).replace('\\', '/')] = (len(raw), hashlib.sha1(raw).hexdigest(), text)
    return out

MARK = 'brain: this session did meaningful work'  # runtime/memory/cardReminder.py

def transcriptOf(session, home=None):
    if not session:
        return None
    hits = sorted(Path(home or Path.home(), '.claude', 'projects').glob(f'*/{session}.jsonl'))
    return hits[0] if hits else None

def isReminder(e):
    """The Stop hook's own entry with the reminder (same rule as runtime/memory/cardReminder.isReminder): a hook
    attachment, a hook system entry, or a "Stop hook feedback" user message; not a Read of the code or a quote."""
    a = e.get('attachment')
    if isinstance(a, dict) and str(a.get('type', '')).startswith('hook'):
        return MARK in json.dumps(a, ensure_ascii=False)
    if e.get('type') == 'system' and 'hook' in str(e.get('subtype', '')).lower():
        return MARK in json.dumps(e, ensure_ascii=False)
    if e.get('type') != 'user':
        return False
    content = e.get('message', {}).get('content') if isinstance(e.get('message'), dict) else e.get('content')
    if isinstance(content, list):
        content = '\n'.join(c.get('text', '') for c in content if isinstance(c, dict) and isinstance(c.get('text'), str))
    return isinstance(content, str) and content.lstrip().startswith('Stop hook feedback') and MARK in content

def readTranscript(path):
    """(every assistant text in order, the card reminder hook fired)."""
    messages, reminded = [], False
    if path is None or not Path(path).is_file():
        return messages, reminded
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get('type') != 'assistant':
            reminded = reminded or (MARK in line and isReminder(e))
            continue
        content = e.get('message', {}).get('content') if isinstance(e.get('message'), dict) else None
        for c in content if isinstance(content, list) else []:
            if isinstance(c, dict) and c.get('type') == 'text' and isinstance(c.get('text'), str) and c['text'].strip():
                messages.append(c['text'])
    return messages, reminded

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--brain', required=True)
    ap.add_argument('--id', required=True)
    ap.add_argument('--prompt', required=True)
    ap.add_argument('--out', default=str(Path(__file__).resolve().parent.parent / 'docs/references/referenceTests/raw'))
    ap.add_argument('--model', default='sonnet')
    ap.add_argument('--diffcap', type=int, default=6000)
    a = ap.parse_args()
    root = Path(a.brain).resolve()
    before = scan(root)
    cmd = ['claude', '-p', a.prompt, '--model', a.model, '--output-format', 'json', '--permission-mode', 'acceptEdits',
           '--allowedTools', 'Read,Edit,Write,Glob,Grep,Bash(python:*),Bash(py:*),Bash(python3:*),Bash(brain:*),Bash(git:*),Bash(ls:*),Bash(cat:*)']
    t = time.time()
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace')
    secs = round(time.time() - t, 1)
    try:
        j = json.loads(r.stdout)
    except Exception:
        j = {'result': r.stdout[-4000:], 'parse_error': True}
    after = scan(root)
    messages, reminded = readTranscript(transcriptOf(j.get('session_id')))
    added = {k: after[k][0] for k in after.keys() - before.keys()}
    removed = {k: before[k][0] for k in before.keys() - after.keys()}
    changed = {k: [before[k][0], after[k][0]] for k in after.keys() & before.keys() if after[k][1] != before[k][1]}
    diffs = {}
    for k in sorted(set(changed) | set(added)):
        old = before.get(k, (0, '', ''))[2] or ''
        new = after[k][2]
        if new is None: continue
        d = ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), k, k, n=1))
        diffs[k] = d[:a.diffcap] + ('\n...[cut]' if len(d) > a.diffcap else '')
    rec = dict(id=a.id, brain=str(root), prompt=a.prompt, seconds=secs, exit=r.returncode,
               answer=j.get('result'), messages=messages, stopReminder=reminded, cost=j.get('total_cost_usd'), turns=j.get('num_turns'),
               session=j.get('session_id'), stderr=r.stderr[-2000:], added=added, changed=changed,
               removed=removed, diffs=diffs)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    f = out / f'{root.name}-{a.id}.json'
    f.write_text(json.dumps(rec, indent=1, ensure_ascii=False), 'utf-8')
    print(f'{f} | {secs}s exit {r.returncode} | +{len(added)} ~{len(changed)} -{len(removed)}')

if __name__ == '__main__':
    main()
