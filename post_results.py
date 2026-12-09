
"""Uploads dashboard_data.csv and pending_*.csv to Google Drive using Gmail OAuth."""

import glob
import json
import os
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

    try:
        token_info = json.loads(raw_token)
    except json.JSONDecodeError as e:
        raise RuntimeError(f'Invalid DRIVE_TOKEN_JSON: {e}')

    # Read OAuth client configuration from GitHub Secret.
    raw_credentials = os.environ.get(
        'DRIVE_CREDENTIALS_JSON', ''
    ).strip()

    if raw_credentials:
        client_data = json.loads(raw_credentials)

        # Google Desktop OAuth JSON contains an "installed" section.
        client_config = (
            client_data.get('installed')
            or client_data.get('web')
            or client_data
        )

        # Add client details if they are absent from token.json.
        for key in ('client_id', 'client_secret', 'token_uri'):
            if not token_info.get(key) and client_config.get(key):
                token_info[key] = client_config[key]

    if not token_info.get('refresh_token'):
        raise RuntimeError(
            'OAuth refresh_token missing. Regenerate token.json '
            'with access_type=offline and prompt=consent.'
        )

    creds = Credentials.from_authorized_user_info(
        token_info,
        scopes=SCOPES
    )

    # Automatically refresh expired access tokens.
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            raise RuntimeError(
                'OAuth credentials are invalid. Generate a new token.json.'
            )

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

        print(
            f'Updated {name} ({size_bytes} bytes, id={file_id})'
        )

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

        print(
            f'Created {name} ({size_bytes} bytes, '
            f'id={created["id"]})'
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

        for path in paths:
            upsert_file(svc, folder_id, path)

    except HttpError as e:
        sys.exit(
            f'Drive API HttpError {e.resp.status}: '
            f'{e._get_reason()}'
        )

    print(
        f'OK {len(paths)} files saved to Drive folder {folder_id}.'
    )


if __name__ == '__main__':
    main()
