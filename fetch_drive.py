
"""Downloads input files from Google Drive using Gmail OAuth."""

import json
import os
import re
import sys

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

SCOPES = ['https://www.googleapis.com/auth/drive']

EXTS = ('.csv', '.xlsx', '.xls')

WANTED = [
    r'^base', r'^wc_\d', r'^ltct_\d', r'^htct_\d',
    r'^l3$', r'^mco($|_)', r'^read_send',
    r'^cm_0225', r'^billable'
]


def get_drive_service():
    raw_token = os.environ.get('DRIVE_TOKEN_JSON', '').strip()

    if not raw_token:
        raise RuntimeError('DRIVE_TOKEN_JSON is missing or empty')

    token_info = json.loads(raw_token)

    raw_credentials = os.environ.get(
        'DRIVE_CREDENTIALS_JSON', ''
    ).strip()

    if raw_credentials:
        client_data = json.loads(raw_credentials)
        client_config = (
            client_data.get('installed')
            or client_data.get('web')
            or client_data
        )

        for key in ('client_id', 'client_secret', 'token_uri'):
            if not token_info.get(key) and client_config.get(key):
                token_info[key] = client_config[key]

    if not token_info.get('refresh_token'):
        raise RuntimeError(
            'OAuth refresh_token missing. Regenerate token.json.'
        )

    creds = Credentials.from_authorized_user_info(
        token_info,
        scopes=SCOPES
    )

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            raise RuntimeError('OAuth credentials are invalid.')

    print('Google Drive OAuth authentication successful.')

    return build(
        'drive',
        'v3',
        credentials=creds,
        cache_discovery=False
    )


def stem(name):
    return re.sub(
        r'[\s\-]+',
        '_',
        os.path.splitext(name)[0].strip().lower()
    )


def wanted(name):
    if not name.lower().endswith(EXTS):
        return False

    s = stem(name)

    if 'updated' in s or s.startswith((
        'summary_output',
        'dashboard_data',
        'pending_'
    )):
        return False

    return any(re.search(p, s) for p in WANTED)


def select_files(files):
    """Select required files; newest duplicate wins."""

    best = {}

    for f in files:
        if (
            f.get('mimeType', '').startswith(
                'application/vnd.google-apps'
            )
            or not wanted(f['name'])
        ):
            continue

        k = f['name'].lower()

        if (
            k not in best
            or f.get('modifiedTime', '')
            > best[k].get('modifiedTime', '')
        ):
            best[k] = f

    return sorted(
        best.values(),
        key=lambda f: f['name'].lower()
    )


def main():
    folder_id = os.environ['DRIVE_FOLDER_ID']

    out = (
        sys.argv[1]
        if len(sys.argv) > 1
        else 'data'
    )

    svc = get_drive_service()

    files = []
    token = None

    while True:
        r = svc.files().list(
            q=(
                f"'{folder_id}' in parents "
                "and trashed = false "
                "and mimeType != "
                "'application/vnd.google-apps.folder'"
            ),
            fields=(
                'nextPageToken, '
                'files(id, name, mimeType, size, modifiedTime)'
            ),
            pageSize=200,
            pageToken=token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True
        ).execute()

        files += r.get('files', [])
        token = r.get('nextPageToken')

        if not token:
            break

    chosen = select_files(files)

    print(
        len(files),
        'files in the folder,',
        len(chosen),
        'needed'
    )

    os.makedirs(out, exist_ok=True)

    for f in chosen:
        req = svc.files().get_media(
            fileId=f['id'],
            supportsAllDrives=True
        )

        local_path = os.path.join(out, f['name'])

        with open(local_path, 'wb') as fh:
            dl = MediaIoBaseDownload(
                fh,
                req,
                chunksize=64 * 1024 * 1024
            )

            done = False

            while not done:
                _, done = dl.next_chunk()

        print(
            'downloaded',
            f['name'],
            round(int(f.get('size', 0)) / 1048576, 1),
            'MB'
        )


if __name__ == '__main__':
    main()
