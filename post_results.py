import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request


def unwrap_and_parse_json(raw_text: str):
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None

    # Unwrap JSONP if Apps Script returned callback({...});
    match = re.match(r"^[a-zA-Z0-9_$.]+\((.*)\);?\s*$", cleaned, flags=re.DOTALL)
    candidate = match.group(1).strip() if match else cleaned

    # Extract JSON object if surrounded by extra text
    brace_start = candidate.find("{")
    brace_end = candidate.rfind("}")
    if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
        candidate_obj = candidate[brace_start : brace_end + 1]
    else:
        candidate_obj = candidate

    try:
        return json.loads(candidate_obj)
    except Exception:
        return None


def is_success_response(raw_text: str, parsed: dict | None) -> bool:
    if isinstance(parsed, dict):
        if parsed.get("ok") is True or str(parsed.get("status", "")).lower() in ("ok", "success"):
            return True
        if parsed.get("ok") is False:
            return False

    compact = re.sub(r"\s+", "", (raw_text or "").lower())
    if '"ok":true' in compact or "filessaved" in compact:
        return True
    return False


def post_payload(url: str, payload: dict, timeout: int = 300) -> tuple[bool, str]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"HTTP Error {exc.code}: {exc.reason} | {err_body}") from exc

    parsed = unwrap_and_parse_json(raw)
    if is_success_response(raw, parsed):
        return True, raw

    return False, raw


def collect_files(data_dir: str) -> dict[str, str]:
    if not os.path.isdir(data_dir):
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    files_map: dict[str, str] = {}
    for entry in sorted(os.listdir(data_dir)):
        full_path = os.path.join(data_dir, entry)
        if not os.path.isfile(full_path):
            continue
        if not entry.lower().endswith(".csv"):
            continue
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            files_map[entry] = f.read()

    return files_map


def main() -> int:
    data_dir = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.environ.get("KESCO_DATA_DIR", "data")
    )
    webapp_url = (
        os.environ.get("APPS_SCRIPT_URL")
        or os.environ.get("GAS_WEBAPP_URL")
        or os.environ.get("WEBAPP_URL")
        or ""
    ).strip()
    secret_key = (
        os.environ.get("APPS_SCRIPT_KEY")
        or os.environ.get("GAS_SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or ""
    ).strip()
    folder_id = (
        os.environ.get("DRIVE_FOLDER_ID")
        or "1eraaQ7vhilsFzK9dlR3jUmERCEkRqiSr"
    ).strip()

    if not webapp_url:
        print("Error: APPS_SCRIPT_URL environment variable is not set.", file=sys.stderr)
        return 1

    try:
        files_map = collect_files(data_dir)
    except Exception as exc:
        print(f"Error reading files from '{data_dir}': {exc}", file=sys.stderr)
        return 1

    if not files_map:
        print(f"Error: No CSV files found in '{data_dir}'.", file=sys.stderr)
        return 1

    target_url = webapp_url
    if secret_key:
        sep = "&" if "?" in target_url else "?"
        target_url = f"{target_url}{sep}key={urllib.parse.quote(secret_key)}"

    payload = {
        "action": "saveFiles",
        "key": secret_key,
        "folderId": folder_id,
        "files": files_map,
    }

    print(f"Posting {len(files_map)} file(s) from '{data_dir}' to Apps Script...")
    try:
        ok, raw_resp = post_payload(target_url, payload, timeout=300)
    except Exception as exc:
        print(f"Request failed: {exc}", file=sys.stderr)
        return 1

    if not ok:
        print(f"The files were not saved: {raw_resp}", file=sys.stderr)
        print(f"Apps Script answered: {raw_resp}", file=sys.stderr)
        return 1

    print(f"Apps Script answered: {raw_resp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
