"""
ODCS 2.0 Zero-Dependency HTTP API Client
Connects Python applications to https://server.odcs.in (or any self-hosted ODCS server).
"""

from __future__ import annotations

import json
import mimetypes
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


class OdcsApiError(RuntimeError):
    """Raised when the ODCS API returns a non-2xx HTTP response."""

    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


class _ContinuityNamespace:
    def __init__(self, client: "OdcsClient") -> None:
        self._client = client

    def status(self) -> Dict[str, Any]:
        return self._client._request("GET", "/api/v1/continuity/status")

    def seal(self, namespace: str, data: Dict[str, Any]) -> Dict[str, Any]:
        return self._client._request("POST", "/api/v1/continuity/seal", {"namespace": namespace, "data": data})

    def encrypt(self, namespace: str, data: Dict[str, Any]) -> Dict[str, Any]:
        return self._client._request("POST", "/api/v1/continuity/encrypt", {"namespace": namespace, "data": data})

    def decrypt(self, namespace: str, nonce: str, ciphertext: str) -> Dict[str, Any]:
        return self._client._request(
            "POST",
            "/api/v1/continuity/decrypt",
            {"namespace": namespace, "nonce": nonce, "ciphertext": ciphertext},
        )

    def offline_checkpoint(self, namespace: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._client._request(
            "POST",
            "/api/v1/continuity/offline/checkpoint",
            {"namespace": namespace, "payload": payload},
        )

    def offline_verify(self) -> Dict[str, Any]:
        return self._client._request("GET", "/api/v1/continuity/offline/verify")


class _GovernanceNamespace:
    def __init__(self, client: "OdcsClient") -> None:
        self._client = client

    def evaluate_ai(
        self,
        proposed_action: str,
        target_human: str,
        reason: str,
        confidence: float = 0.75,
        actor_ai: str = "omnihaven-moderator",
    ) -> Dict[str, Any]:
        return self._client._request(
            "POST",
            "/api/v1/governance/ai-evaluate",
            {
                "actor_ai": actor_ai,
                "proposed_action": proposed_action,
                "target_human": target_human,
                "reason": reason,
                "confidence": confidence,
            },
        )

    def list_reviews(self) -> List[Dict[str, Any]]:
        return self._client._request("GET", "/api/v1/governance/reviews")

    def decide_review(self, review_id: str, decision: str, notes: str = "") -> Dict[str, Any]:
        return self._client._request(
            "POST",
            f"/api/v1/governance/reviews/{review_id}/decide",
            {"decision": decision, "notes": notes},
        )


class _UploadsNamespace:
    def __init__(self, client: "OdcsClient") -> None:
        self._client = client

    def list_releases(self) -> List[Dict[str, Any]]:
        return self._client._request("GET", "/api/v1/uploads/releases")

    def upload_file(
        self,
        file_path: str | Path,
        namespace: str = "default",
        metadata: Optional[Dict[str, Any]] = None,
        replace: bool = False,
    ) -> Dict[str, Any]:
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")

        boundary = f"----ODCSBoundary{uuid.uuid4().hex}"
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        file_bytes = path.read_bytes()

        parts: list[bytes] = []
        fields = {
            "namespace": namespace,
            "replace": "true" if replace else "false",
            "metadata": json.dumps(metadata or {}),
        }
        for key, val in fields.items():
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{val}\r\n".encode("utf-8")
            )

        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8")
            + file_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8")
        )
        body = b"".join(parts)

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        return self._client._raw_request("POST", "/api/v1/uploads", body=body, extra_headers=headers)


class OdcsClient:
    """Zero-dependency Python client for the ODCS Developer Platform 2.0 API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = "https://server.odcs.in",
        timeout: float = 15.0,
    ) -> None:
        self.api_key = (api_key or os.getenv("ODCS_API_KEY", "")).strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.continuity = _ContinuityNamespace(self)
        self.governance = _GovernanceNamespace(self)
        self.uploads = _UploadsNamespace(self)

    def health(self) -> Dict[str, Any]:
        return self._request("GET", "/healthz")

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        return self._raw_request(method, path, body=body, extra_headers=headers)

    def _raw_request(
        self,
        method: str,
        path: str,
        body: Optional[bytes] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        if extra_headers:
            headers.update(extra_headers)

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(err_body).get("detail", err_body)
            except Exception:
                detail = err_body or exc.reason
            raise OdcsApiError(str(detail), status_code=exc.code) from exc
        except urllib.error.URLError as exc:
            raise OdcsApiError(f"Connection failed: {exc.reason}", status_code=0) from exc
