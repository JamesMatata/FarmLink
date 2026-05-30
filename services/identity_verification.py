"""
Smile ID Enhanced KYC integration for National ID verification (Kenya / IPRS).
Endpoint: https://api.usesmileid.com/v1/id_verification
"""

import base64
import hashlib
import hmac
import uuid
from datetime import datetime, timezone

import requests
from django.conf import settings

SMILE_ID_PRODUCTION_URL = "https://api.usesmileid.com/v1/id_verification"
SMILE_ID_SANDBOX_URL = "https://testapi.smileidentity.com/v1/id_verification"
SDK_VERSION = "1.0.0"
JOB_TYPE_ENHANCED_KYC = 5


class SmileIDVerificationError(Exception):
    """Raised when Smile ID verification fails or returns invalid data."""

    def __init__(self, message: str, code: str = "verification_error", details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _generate_signature(timestamp: str, partner_id: str, api_key: str) -> str:
    message = f"{timestamp}{partner_id}sid_request".encode("utf-8")
    digest = hmac.new(api_key.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def _split_full_name(full_name: str) -> tuple[str, str, str]:
    parts = full_name.strip().split()
    if len(parts) == 0:
        raise SmileIDVerificationError(
            "Full name is required for ID verification.",
            code="invalid_name",
        )
    if len(parts) == 1:
        return parts[0], "", ""
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return parts[0], " ".join(parts[1:-1]), parts[-1]


def _build_payload(
    *,
    partner_id: str,
    api_key: str,
    full_name: str,
    national_id_number: str,
    country_code: str,
    user_id: str,
    callback_url: str = "",
) -> dict:
    national_id = national_id_number.strip().upper()
    if not national_id:
        raise SmileIDVerificationError(
            "National ID number is required.",
            code="invalid_id_number",
        )
    if country_code.upper() != "KE":
        raise SmileIDVerificationError(
            "Only Kenya (KE) National ID verification is supported.",
            code="invalid_country",
        )

    first_name, middle_name, last_name = _split_full_name(full_name)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    job_id = str(uuid.uuid4())

    payload = {
        "partner_id": partner_id,
        "source_sdk": "rest_api",
        "source_sdk_version": SDK_VERSION,
        "signature": _generate_signature(timestamp, partner_id, api_key),
        "timestamp": timestamp,
        "country": country_code.upper(),
        "id_type": "NATIONAL_ID",
        "id_number": national_id,
        "first_name": first_name,
        "last_name": last_name,
        "partner_params": {
            "user_id": user_id,
            "job_id": job_id,
            "job_type": JOB_TYPE_ENHANCED_KYC,
        },
    }

    if middle_name:
        payload["middle_name"] = middle_name
    if callback_url:
        payload["callback_url"] = callback_url

    return payload


def verify_national_id(
    *,
    full_name: str,
    national_id_number: str,
    country_code: str = "KE",
    user_id: str,
    callback_url: str = "",
) -> dict:
    """
    Submit Enhanced KYC request to Smile ID and return parsed result.

    Returns dict: success, verified, job_id, raw_response, message
    """
    partner_id = getattr(settings, "SMILE_ID_PARTNER_ID", "") or ""
    api_key = getattr(settings, "SMILE_ID_API_KEY", "") or ""
    use_sandbox = getattr(settings, "SMILE_ID_SANDBOX", True)

    if not partner_id or not api_key:
        return _sandbox_verification(full_name, national_id_number, country_code)

    try:
        payload = _build_payload(
            partner_id=partner_id,
            api_key=api_key,
            full_name=full_name,
            national_id_number=national_id_number,
            country_code=country_code,
            user_id=user_id,
            callback_url=callback_url or getattr(settings, "SMILE_ID_CALLBACK_URL", ""),
        )
    except SmileIDVerificationError as exc:
        return {
            "success": False,
            "verified": False,
            "job_id": "",
            "raw_response": exc.details,
            "message": str(exc),
            "error_code": exc.code,
        }

    base_url = SMILE_ID_SANDBOX_URL if use_sandbox else SMILE_ID_PRODUCTION_URL

    try:
        response = requests.post(
            base_url,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=45,
        )
        data = response.json() if response.content else {}
    except requests.RequestException as exc:
        raise SmileIDVerificationError(
            f"Unable to reach Smile ID verification service: {exc}",
            code="network_error",
        ) from exc

    if response.status_code >= 400:
        error_msg = data.get("error") or data.get("message") or response.text
        raise SmileIDVerificationError(
            f"Smile ID rejected the verification request: {error_msg}",
            code="api_error",
            details=data,
        )

    job_id = payload["partner_params"]["job_id"]
    result_code = str(data.get("ResultCode", data.get("result_code", "")))
    result_text = data.get("ResultText", data.get("result_text", ""))
    actions = data.get("Actions", data.get("actions", {}))

    verified = (
        result_code in ("1012", "0810", "0817")
        or result_text.lower().startswith("id number validated")
        or actions.get("Verify_ID_Number") == "Verified"
    )

    return {
        "success": True,
        "verified": verified,
        "job_id": job_id,
        "raw_response": data,
        "message": result_text or ("ID verified successfully." if verified else "ID verification failed."),
        "result_code": result_code,
    }


def _sandbox_verification(full_name: str, national_id_number: str, country_code: str) -> dict:
    """Offline sandbox when Smile ID credentials are not configured."""
    national_id = national_id_number.strip()
    if len(national_id) < 6:
        return {
            "success": False,
            "verified": False,
            "job_id": str(uuid.uuid4()),
            "raw_response": {"mode": "sandbox"},
            "message": "National ID must be at least 6 characters.",
            "error_code": "invalid_id_number",
        }
    if not full_name.strip():
        return {
            "success": False,
            "verified": False,
            "job_id": str(uuid.uuid4()),
            "raw_response": {"mode": "sandbox"},
            "message": "Full name is required.",
            "error_code": "invalid_name",
        }

    return {
        "success": True,
        "verified": True,
        "job_id": str(uuid.uuid4()),
        "raw_response": {
            "mode": "sandbox",
            "country": country_code,
            "ResultText": "ID Number Validated (sandbox)",
            "ResultCode": "1012",
        },
        "message": "ID verified successfully (sandbox mode — configure SMILE_ID credentials for production).",
        "result_code": "1012",
    }
