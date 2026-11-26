"""Google Drive inventory and streaming downloads.

Access tokens are supplied by the caller and are never stored on dataset rows.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx

from dataset_service.service.errors import DatasetError

API = "https://www.googleapis.com/drive/v3"
FOLDER = "application/vnd.google-apps.folder"
RETRYABLE = {429, 500, 502, 503, 504}


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def open_drive(token: str, refresh=None) -> "DriveClient":
    return DriveClient(token, refresh=refresh)


class DriveClient:
    def __init__(self, access_token: str, transport: httpx.BaseTransport | None = None, refresh=None):
        self._token = access_token
        self._refresh = refresh
        self._client = httpx.Client(transport=transport, timeout=120.0)

    def close(self) -> None:
        self._client.close()

    def _headers(self, extra: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._token}"}
        if extra:
            headers.update(extra)
        return headers

    def _raise(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        if response.status_code == 401:
            raise DatasetError("Google Drive access has expired. Sign in again.", 401)
        message = "Google Drive request failed"
        try:
            body = response.json()
        except Exception:
            body = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                message = str(error["message"])
        raise DatasetError(message, 502)

    def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        refreshed = False
        for attempt in range(3):
            response = self._client.request(method, url, **kwargs)
            if response.status_code == 401 and self._refresh and not refreshed:
                self._token = self._refresh()
                refreshed = True
                headers = dict(kwargs.get("headers") or {})
                headers["Authorization"] = f"Bearer {self._token}"
                kwargs["headers"] = headers
                continue
            if response.status_code in RETRYABLE and attempt < 2:
                time.sleep(0.2 * (attempt + 1))
                continue
            return response
        return response

    def list_children(self, folder_id: str) -> list[dict]:
        files: list[dict] = []
        page_token = None
        while True:
            params = {
                "q": f"'{_escape(folder_id)}' in parents and trashed = false",
                "fields": "nextPageToken, files(id, name, mimeType, size, md5Checksum, modifiedTime, parents)",
                "pageSize": "1000",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            response = self._send("GET", f"{API}/files", headers=self._headers(), params=params)
            self._raise(response)
            body = response.json()
            files.extend(body.get("files") or [])
            page_token = body.get("nextPageToken")
            if not page_token:
                return files

    def inventory(self, folder_id: str) -> list[dict]:
        rows: list[dict] = []
        self._walk(folder_id, "", folder_id, rows, set())
        return rows

    def _walk(self, folder_id: str, prefix: str, parent_id: str | None, rows: list[dict], seen: set[str]) -> None:
        if folder_id in seen:
            return
        seen.add(folder_id)
        for item in self.list_children(folder_id):
            name = str(item.get("name") or "")
            if name in ("", ".", "..") or "/" in name or "\\" in name:
                raise DatasetError(f"Drive item name '{name}' cannot be stored as a relative path.", 400)
            relative = f"{prefix}/{name}" if prefix else name
            mime = str(item.get("mimeType") or "")
            is_folder = mime == FOLDER
            size = item.get("size")
            rows.append(
                {
                    "drive_id": item.get("id"),
                    "name": name,
                    "parent_id": parent_id,
                    "relative_path": relative,
                    "is_folder": is_folder,
                    "mime_type": mime,
                    "size": None if size in (None, "") else int(size),
                    "modified": item.get("modifiedTime"),
                    "checksum": item.get("md5Checksum"),
                }
            )
            if is_folder and item.get("id"):
                self._walk(item["id"], relative, item["id"], rows, seen)

    def download(self, file_id: str, dest: Path, expected_md5: str | None = None) -> dict:
        """Stream to a partial file and replace ``dest`` only after the body is complete."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = Path(str(dest) + ".partial")
        md5 = hashlib.md5()
        sha256 = hashlib.sha256()
        size = 0
        try:
            with self._client.stream(
                "GET",
                f"{API}/files/{file_id}",
                headers=self._headers(),
                params={"alt": "media", "supportsAllDrives": "true"},
            ) as response:
                self._raise(response)
                with partial.open("wb") as handle:
                    for chunk in response.iter_bytes(1024 * 1024):
                        if not chunk:
                            continue
                        handle.write(chunk)
                        md5.update(chunk)
                        sha256.update(chunk)
                        size += len(chunk)
            digest = md5.hexdigest()
            if expected_md5 and digest != expected_md5:
                partial.unlink(missing_ok=True)
                raise DatasetError(f"Checksum mismatch for Drive file {file_id}.", 502)
            partial.replace(dest)
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        return {"size": size, "md5": digest, "sha256": sha256.hexdigest()}
