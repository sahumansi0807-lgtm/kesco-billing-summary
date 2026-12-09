
"""Uploads results to Google Drive and trashes old duplicate input files."""

import glob
import json
import os
import re
import sys

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ['https://www.googleapis.com/auth/drive']

DEFAULT_FOLDER_ID = '1eraaQ7vhilsFzK9dlR3jUmERCEkRqiSr'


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
        raise RuntimeError('OAuth refresh_token missing.')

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


def escape_drive_query_str(value):
    return value.replace('\\', '\\\\').replace("'", "\\'")


def upsert_file(service, folder_id, local_path):
    name = os.path.basename(local_path)
    size_bytes = os.path.getsize(local_path)
    safe_name = escape_drive_query_str(name)

    query = (
        f"'{folder_id}' in parents and name = '{safe_name}' "
        "and trashed = false "
        "and mimeType != 'application/vnd.google-apps.folder'"
    )

    res = service.files().list(
        q=query,
        fields='files(id, name)',
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()

    existing = res.get('files', [])

    media = MediaFileUpload(
        local_path,
        mimetype='text/csv',
        resumable=True
    )

    if existing:
        file_id = existing[0]['id']

        service.files().update(
            fileId=file_id,
            media_body=media,
            supportsAllDrives=True,
        ).execute()

        print(f'Updated {name} ({size_bytes} bytes)')

    else:
        metadata = {
            'name': name,
            'parents': [folder_id]
        }

        created = service.files().create(
            body=metadata,
            media_body=media,
            fields='id',
            supportsAllDrives=True,
        ).execute()

        print(f'Created {name} ({size_bytes} bytes)')


def is_cleanup_target(name):
    """Only WC, LTCT, HTCT and MCO_SYNC files."""

    stem = os.path.splitext(name)[0].strip().lower()

    stem = re.sub(r'[\s\-]+', '_', stem)

    patterns = [
        r'^wc_\d',
        r'^ltct_\d',
        r'^htct_\d',
        r'^mco_sync(?:_|$|\d)'
    ]

    return any(re.search(p, stem) for p in patterns)


def cleanup_old_input_duplicates(service, folder_id):
    """
    Keep the newest file for each exact filename.
    Move older duplicates of allowed categories to Drive Trash.
    """

    print('\nChecking old duplicate input files...')

    all_files = []
    page_token = None

    while True:
        response = service.files().list(
            q=(
                f"'{folder_id}' in parents "
                "and trashed = false "
                "and mimeType != "
                "'application/vnd.google-apps.folder'"
            ),
            fields=(
                'nextPageToken, '
                'files(id, name, mimeType, modifiedTime)'
            ),
            pageSize=200,
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True
        ).execute()

        all_files.extend(response.get('files', []))
        page_token = response.get('nextPageToken')

        if not page_token:
            break

    groups = {}

    for f in all_files:
        name = f.get('name', '')

        if not is_cleanup_target(name):
            continue

        if f.get('mimeType', '').startswith(
            'application/vnd.google-apps'
        ):
            continue

        key = name.lower()
        groups.setdefault(key, []).append(f)

    deleted_count = 0

    for name, duplicates in groups.items():

        if len(duplicates) <= 1:
            continue

        # Latest modified file will be retained.
        # In case of equal timestamps, first listed file is retained.
        latest = max(
            duplicates,
            key=lambda f: f.get('modifiedTime', '')
        )

        print(
            f'\nKeeping latest: {latest["name"]} '
            f'(modified: {latest.get("modifiedTime", "unknown")})'
        )

        for old_file in duplicates:
            if old_file['id'] == latest['id']:
                continue

            service.files().update(
                fileId=old_file['id'],
                body={'trashed': True},
                supportsAllDrives=True
            ).execute()

            deleted_count += 1

            print(
                f'Old duplicate moved to Trash: '
                f'{old_file["name"]} '
                f'(id={old_file["id"]})'
            )

    print(
        f'\nDuplicate cleanup complete. '
        f'{deleted_count} old files moved to Drive Trash.'
    )


def main():
    data_dir = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.environ.get('KESCO_DATA_DIR', 'data')
    )

    folder_id = os.environ.get(
        'DRIVE_FOLDER_ID',
        DEFAULT_FOLDER_ID
    ).strip()

    paths = sorted(
        glob.glob(os.path.join(data_dir, 'dashboard_data.csv'))
        + glob.glob(os.path.join(data_dir, 'pending_*.csv'))
    )

    if not paths:
        sys.exit(f'No result files found in {data_dir}')

    try:
        svc = get_drive_service()

        # Step 1: Save all output files successfully.
        for path in paths:
            upsert_file(svc, folder_id, path)

        print(
            f'\nOK: {len(paths)} result files saved to Drive.'
        )

        # Step 2: Only after successful uploads, clean old duplicates.
        cleanup_old_input_duplicates(svc, folder_id)

    except HttpError as e:
        sys.exit(
            f'Drive API HttpError {e.resp.status}: '
            f'{e._get_reason()}'
        )

    print('\nPipeline Drive upload and cleanup completed successfully.')


if __name__ == '__main__':
    main()
