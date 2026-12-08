"""Downloads the CSV/Excel files of the Drive folder into a local directory (runs inside GitHub Actions)."""
import json, os, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

FOLDER_ID = os.environ['DRIVE_FOLDER_ID']
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data'
EXTS = ('.csv', '.xlsx', '.xls')

creds = service_account.Credentials.from_service_account_info(
    json.loads(os.environ['GDRIVE_SA_KEY']), scopes=['https://www.googleapis.com/auth/drive.readonly'])
svc = build('drive', 'v3', credentials=creds, cache_discovery=False)

files, token = [], None
while True:
    r = svc.files().list(
        q=f"'{FOLDER_ID}' in parents and trashed = false and mimeType != 'application/vnd.google-apps.folder'",
        fields='nextPageToken, files(id, name, mimeType, size)', pageSize=200, pageToken=token,
        supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
    files += r.get('files', [])
    token = r.get('nextPageToken')
    if not token:
        break

os.makedirs(OUT, exist_ok=True)
used = set()
for f in sorted(files, key=lambda x: x['name'].lower()):
    name = f['name']
    if f['mimeType'].startswith('application/vnd.google-apps') or not name.lower().endswith(EXTS):
        continue
    stem, ext = os.path.splitext(name)
    n, dest = 1, name
    while dest.lower() in used:            # Drive allows two files with the same name
        n += 1
        dest = f'{stem}_dup{n}{ext}'
    used.add(dest.lower())
    req = svc.files().get_media(fileId=f['id'], supportsAllDrives=True)
    with open(os.path.join(OUT, dest), 'wb') as fh:
        dl = MediaIoBaseDownload(fh, req, chunksize=64 * 1024 * 1024)
        done = False
        while not done:
            _, done = dl.next_chunk()
    print('downloaded', dest, round(int(f.get('size', 0)) / 1048576, 1), 'MB')
print(len(used), 'files downloaded')
