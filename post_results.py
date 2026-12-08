"""Sends dashboard_data.csv and the pending lists to the Apps Script web app, which saves them in the Drive folder."""
import glob, json, os, sys, urllib.request

data = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("KESCO_DATA_DIR", "data")
url, key = os.environ['APPS_SCRIPT_URL'], os.environ['APPS_SCRIPT_KEY']
paths = glob.glob(os.path.join(data, 'dashboard_data.csv')) + glob.glob(os.path.join(data, 'pending_*.csv'))
if not paths:
    sys.exit('No result files found')
files = {os.path.basename(p): open(p, encoding='utf-8').read() for p in paths}
req = urllib.request.Request(url, data=json.dumps({'key': key, 'files': files}).encode('utf-8'),
                             headers={'Content-Type': 'application/json'})
resp = urllib.request.urlopen(req, timeout=300).read().decode('utf-8', 'replace').strip()
print('Apps Script answered:', resp[:200])
if not resp.startswith('OK'):
    sys.exit('The files were not saved: ' + resp[:200])
