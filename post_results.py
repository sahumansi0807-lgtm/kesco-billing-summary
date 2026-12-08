"""Sends dashboard_data.csv and pending_*.csv in small chunks so POST requests never hit HTTP 413."""
import glob
import json
import os
import sys
import urllib.error
import urllib.request

MAX_CHUNK_CHARS = 900_000  # ~0.9 MB per request, safely below Google 413 limits


def saved_ok(text):
    t = text.strip()
    if t.startswith('OK'):
        return True
    try:
        j = json.loads(t)
    except ValueError:
        return False
    return isinstance(j, dict) and (j.get('ok') is True or str(j.get('message', '')).startswith('OK'))


def split_by_newline(text, limit=MAX_CHUNK_CHARS):
    if not text:
        return ['']
    if len(text) <= limit:
        return [text]
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + limit, n)
        if end < n:
            nl = text.rfind('\n', start, end)
            if nl > start:
                end = nl + 1
        chunks.append(text[start:end])
        start = end
    return chunks


def post_json(url, payload, timeout=300):
    raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=raw_bytes,
        headers={
            'Content-Type': 'application/json; charset=utf-8',
            'Content-Length': str(len(raw_bytes)),
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode('utf-8', 'replace').strip()
            return body, len(raw_bytes)
    except urllib.error.HTTPError as e:
        err_text = e.read().decode('utf-8', 'replace').strip()
        raise RuntimeError(f'HTTP {e.code} ({e.reason}) on {len(raw_bytes)} bytes: {err_text[:300]}') from e


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('Usage: python post_results.py <data_dir>')

    data_dir = sys.argv[1]
    url = os.environ.get('APPS_SCRIPT_URL', '').strip()
    key = os.environ.get('APPS_SCRIPT_KEY', '').strip()
    if not url or not key:
        sys.exit('Missing APPS_SCRIPT_URL or APPS_SCRIPT_KEY')

    paths = sorted(
        glob.glob(os.path.join(data_dir, 'dashboard_data.csv'))
        + glob.glob(os.path.join(data_dir, 'pending_*.csv'))
    )
    if not paths:
        sys.exit(f'No result files found in {data_dir}')

    for path in paths:
        fname = os.path.basename(path)
        # utf-8-sig strips BOM if present so CSV headers don't get corrupted
        with open(path, encoding='utf-8-sig', newline='') as fh:
            content = fh.read()

        chunks = split_by_newline(content, MAX_CHUNK_CHARS)
        total_chunks = len(chunks)

        for idx, chunk_text in enumerate(chunks, start=1):
            payload = {
                'key': key,
                'files': {fname: chunk_text},
                'file': fname,
                'content': chunk_text,
                'chunk': idx,
                'total_chunks': total_chunks,
                'append': idx > 1,
            }
            resp_text, sent_bytes = post_json(url, payload)
            print(f'{fname} [part {idx}/{total_chunks}, {sent_bytes} bytes] -> {resp_text[:200]}')
            if not saved_ok(resp_text):
                sys.exit(f'Failed saving {fname} part {idx}/{total_chunks}: {resp_text[:300]}')

    print('All result files saved in Drive.')
