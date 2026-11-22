"""QBO attachments (Attachable, SPEC 5.5 and D30, phase 9).

An upload is one multipart POST to `/upload` with a metadata part and a file part. A download
uses the signed `TempDownloadUri` of the Attachable, which is valid for 15 minutes and needs no
token. The transport sends both requests, so the recorder keeps them and a test replays them.
"""

import hashlib
import json

from frappe import _

from quickbooks_migrate_sync.api.errors import QuickBooksAPIError
from quickbooks_migrate_sync.api.transport import Request, get_transport

MB = 1024 * 1024


def upload(
	client, entity: str, qbo_id: str, file_name: str, content_type: str, content: bytes, request_id: str
) -> dict:
	"""Attach a file to a QBO record. Return the Attachable that QBO made."""
	metadata = {
		"AttachableRef": [{"EntityRef": {"type": entity, "value": str(qbo_id)}}],
		"FileName": file_name,
		"ContentType": content_type,
	}
	body, boundary = multipart(metadata, file_name, content_type, content)
	response = client.request(
		"POST",
		"upload",
		entity="Attachable",
		request_id=request_id,
		raw_body=body,
		content_type=f"multipart/form-data; boundary={boundary}",
	)
	found = (response.get("AttachableResponse") or [{}])[0]
	if found.get("Fault") or not found.get("Attachable"):
		raise QuickBooksUploadError(found.get("Fault") or response)
	return found["Attachable"]


def multipart(metadata: dict, file_name: str, content_type: str, content: bytes) -> tuple[bytes, str]:
	"""The body of the upload. The boundary comes from the content, so a replay sends equal bytes."""
	meta = json.dumps(metadata).encode()
	boundary = "qms" + hashlib.sha256(meta + content).hexdigest()[:24]
	safe_name = file_name.replace('"', "").replace("\r", "").replace("\n", "")
	parts = [
		f"--{boundary}\r\n".encode(),
		b'Content-Disposition: form-data; name="file_metadata_01"; filename="attachment.json"\r\n',
		b"Content-Type: application/json\r\n\r\n",
		meta,
		f"\r\n--{boundary}\r\n".encode(),
		f'Content-Disposition: form-data; name="file_content_01"; filename="{safe_name}"\r\n'.encode(),
		f"Content-Type: {content_type}\r\n\r\n".encode(),
		content,
		f"\r\n--{boundary}--\r\n".encode(),
	]
	return b"".join(parts), boundary


def download(attachable: dict) -> bytes:
	"""The bytes of the file. The signed link holds its own access, so no token goes with it."""
	url = attachable.get("TempDownloadUri")
	if not url:
		raise QuickBooksUploadError(_("QuickBooks gave no download link for the file."))
	response = get_transport().send(Request("GET", url))
	if not response.ok:
		raise QuickBooksAPIError(response, "GET attachment")
	return response.content or response.text.encode()


def attachables_of(client, since: str | None = None) -> list[dict]:
	"""The Attachable records, or the ones changed after a time."""
	from quickbooks_migrate_sync.api.query import query_where

	return query_where(client, "Attachable", f"MetaData.LastUpdatedTime > '{since}'" if since else "")


class QuickBooksUploadError(Exception):
	"""QBO refused the file, or gave no link for it."""
