"""Sends dashboard_data.csv and the pending lists to the Apps Script web app, which saves them in the Drive folder."""
import glob, json, os, sys, urllib.request


def saved_ok(text):
    """True when Apps Script confirms the save: plain text 'OK ...' or JSON like {"ok": true, "message": "OK 9 files saved"}."""
    t = text.strip()
    if t.startswith('OK'):
        return True
    try:
        j = json.loads(t)
    except ValueError:
        return False
    return isinstance(j, dict) and (j.get('ok') is True or str(j.get('message', '')).startswith('OK'))


if __name__ == '__main__':
    data = sys.argv[1]
    url = os.environ['APPS_SCRIPT_URL'].strip()
    key = os.environ['APPS_SCRIPT_KEY'].strip()
    if not url or not key:
        sys.exit('APPS_SCRIPT_URL or APPS_SCRIPT_KEY is empty')

    paths = sorted(glob.glob(os.path.join(data, 'dashboard_data.csv')) + glob.glob(os.path.join(data, 'pending_*.csv')))
    if not paths:
        sys.exit('No result files found')

    files = {os.path.basename(p): open(p, encoding='utf-8').read() for p in paths}
    payload = json.dumps({'key': key, 'files': files}).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    resp = urllib.request.urlopen(req, timeout=300).read().decode('utf-8', 'replace').strip()
    print('Apps Script answered:', resp[:300])
    if not saved_ok(resp):
        sys.exit('The files were not saved: ' + resp[:300])
    print('Files saved in Drive.')
