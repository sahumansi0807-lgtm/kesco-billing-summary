"""Downloads the input files of the Drive folder into a local directory (runs inside GitHub Actions)."""
import json, os, re, sys

EXTS = ('.csv', '.xlsx', '.xls')
WANTED = [r'^base', r'^wc_\d', r'^ltct_\d', r'^htct_\d', r'^l3$', r'^mco($|_)', r'^read_send', r'^cm_0225', r'^billable']


def stem(name):
    return re.sub(r'[\s\-]+', '_', os.path.splitext(name)[0].strip().lower())


def wanted(name):
    if not name.lower().endswith(EXTS):
        return False
    s = stem(name)
    if 'updated' in s or s.startswith(('summary_output', 'dashboard_data', 'pending_')):   # our own outputs
        return False
    return any(re.search(p, s) for p in WANTED)


def select_files(files):
    """Only the input files we use. If the Drive folder holds two files with the same name, the newest one wins."""
    best = {}
    for f in files:
        if f.get('mimeType', '').startswith('application/vnd.google-apps') or not wanted(f['name']):
            continue
        k = f['name'].lower()
        if k not in best or f.get('modifiedTime', '') > best[k].get('modifiedTime', ''):
            best[k] = f
    return sorted(best.values(), key=lambda f: f['name'].lower())


def main():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload

    folder_id = os.environ['DRIVE_FOLDER_ID']
    out = sys.argv[1] if len(sys.argv) > 1 else 'data'
    creds = service_account.Credentials.from_service_account_info(
        json.loads(os.environ['GDRIVE_SA_KEY']), scopes=['https://www.googleapis.com/auth/drive.readonly'])
    svc = build('drive', 'v3', credentials=creds, cache_discovery=False)
    files, token = [], None
    while True:
        r = svc.files().list(
            q=f"'{folder_id}' in parents and trashed = false and mimeType != 'application/vnd.google-apps.folder'",
            fields='nextPageToken, files(id, name, mimeType, size, modifiedTime)', pageSize=200, pageToken=token,
            supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        files += r.get('files', [])
        token = r.get('nextPageToken')
        if not token:
            break
    chosen = select_files(files)
    print(len(files), 'files in the folder,', len(chosen), 'needed')
    os.makedirs(out, exist_ok=True)
    for f in chosen:
        req = svc.files().get_media(fileId=f['id'], supportsAllDrives=True)
        with open(os.path.join(out, f['name']), 'wb') as fh:
            dl = MediaIoBaseDownload(fh, req, chunksize=64 * 1024 * 1024)
            done = False
            while not done:
                _, done = dl.next_chunk()
        print('downloaded', f['name'], round(int(f.get('size', 0)) / 1048576, 1), 'MB')


if __name__ == '__main__':
    main()
