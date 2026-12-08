"""Sends dashboard_data.csv and pending lists one file at a time (with chunking fallback for huge files)."""
import glob
import json
import os
import sys
import urllib.error
import urllib.request

MAX_CHUNK_CHARS = 1_500_000  # ~1.5 MB text per request to stay safely under 413 limits


def saved_ok(text):
    t = text.strip()
    if t.startswith('OK'):
        return True
    try:
        j = json.loads(t)
    except ValueError:
        return False
    return isinstance(j, dict) and (j.get('ok') is True or str(j.get('message', '')).startswith('OK'))


def send_payload(url, payload_obj, timeout=300):
    body = json.dumps(payload_obj, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=body,
        headers={'Content-Type': 'application/json; charset=utf-8'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode('utf-8', 'replace').strip()


def split_chunks(text, size=MAX_CHUNK_CHARS):
    if len(text) <= size:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        # Try breaking at a newline so CSV rows stay intact
        if end < len(text):
            nl = text.rfind('\n', start, end)
            if nl > start:
                end = nl + 1
        chunks.append(text[start:end])
        start = end
    return chunks


if __name__ == '__main__':
    data = sys.argv[1]
    url = os.environ['APPS_SCRIPT_URL'].strip()
    key = os.environ['APPS_SCRIPT_KEY'].strip()
    if not url or not key:
        sys.exit('APPS_SCRIPT_URL or APPS_SCRIPT_KEY is empty')

    paths = sorted(
        glob.glob(os.path.join(data, 'dashboard_data.csv'))
        + glob.glob(os.path.join(data, 'pending_*.csv'))
    )
    if not paths:
        sys.exit('No result files found')

    for p in paths:
        fname = os.path.basename(p)
        content = open(p, encoding='utf-8').read()
        parts = split_chunks(content)
        total = len(parts)

        for idx, part in enumerate(parts, start=1):
            payload = {
                'key': key,
                'files': {fname: part},
                'file': fname,
                'content': part,
                'chunk': idx,
                'total_chunks': total,
                'append': idx > 1,
            }
            try:
                resp = send_payload(url, payload)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode('utf-8', 'replace')[:300]
                sys.exit(f'HTTP {e.code} while sending {fname} (part {idx}/{total}): {err_body}')

            print(f'[{fname} {idx}/{total}] Apps Script answered:', resp[:300])
            if not saved_ok(resp):
                sys.exit(f'The file {fname} was not saved: ' + resp[:300])

    print('All result files saved in Drive.')
