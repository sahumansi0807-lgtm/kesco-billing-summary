"""Uploads dashboard_data.csv and pending_*.csv directly to the Drive folder via Drive API."""
import glob
import json
import os
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ['https://www.googleapis.com/auth/drive']
DEFAULT_FOLDER_ID = '1eraaQ7vhilsFzK9dlR3jUmERCEkRqiSr'


def get_drive_service():
    raw_key = os.environ.get('GDRIVE_SA_KEY', '').strip()
    if not raw_key:
        raise RuntimeError('GDRIVE_SA_KEY is missing or empty')

    try:
        sa_info = json.loads(raw_key)
    except json.JSONDecodeError:
        sa_info = json.loads(raw_key.replace('\r\n', '\n'))

    creds = service_account.Credentials.from_service_account_info(sa_info, scopes=SCOPES)
    return build('drive', 'v3', credentials=creds, cache_discovery=False)


def escape_drive_query_str(value):
    return value.replace('\\', '\\\\').replace("'", "\\'")


def upsert_file(service, folder_id, local_path):
    name = os.path.basename(local_path)
    size_bytes = os.path.getsize(local_path)
    safe_name = escape_drive_query_str(name)

    query = (
        f"'{folder_id}' in parents and name = '{safe_name}' "
        f"and trashed = false and mimeType != 'application/vnd.google-apps.folder'"
    )
    res = service.files().list(
        q=query,
        fields='files(id, name)',
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    existing = res.get('files', [])

    media = MediaFileUpload(local_path, mimetype='text/csv', resumable=True)
    if existing:
        file_id = existing[0]['id']
        service.files().update(
            fileId=file_id,
            media_body=media,
            supportsAllDrives=True,
        ).execute()
        print(f'Updated {name} ({size_bytes} bytes, id={file_id})')
    else:
        metadata = {'name': name, 'parents': [folder_id]}
        created = service.files().create(
            body=metadata,
            media_body=media,
            fields='id',
            supportsAllDrives=True,
        ).execute()
        print(f'Created {name} ({size_bytes} bytes, id={created["id"]})')


def main():
    data_dir = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('KESCO_DATA_DIR', 'data')
    folder_id = os.environ.get('DRIVE_FOLDER_ID', DEFAULT_FOLDER_ID).strip()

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
        sys.exit(f'Drive API HttpError {e.resp.status}: {e._get_reason()}')

    print(f'OK {len(paths)} files saved to Drive folder {folder_id}.')


if __name__ == '__main__':
    main()
