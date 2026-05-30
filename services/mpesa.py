"""M-Pesa STK push integration — sandbox simulation when credentials are absent."""

import os
import random
import string
from decimal import Decimal

import requests
from django.conf import settings


def normalize_phone(phone: str) -> str:
    digits = "".join(c for c in phone if c.isdigit())
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    elif not digits.startswith("254"):
        digits = "254" + digits
    return digits


def initiate_stk_push(
    phone: str,
    amount: Decimal,
    account_reference: str,
    description: str,
) -> dict:
    """
    Initiate M-Pesa STK push. Returns {success, receipt, error, raw}.
    Falls back to sandbox simulation when MPESA_* env vars are not set.
    """
    phone = normalize_phone(phone)
    amount_int = int(amount)

    consumer_key = os.environ.get("MPESA_CONSUMER_KEY", "")
    consumer_secret = os.environ.get("MPESA_CONSUMER_SECRET", "")
    shortcode = os.environ.get("MPESA_SHORTCODE", "")
    passkey = os.environ.get("MPESA_PASSKEY", "")

    if not all([consumer_key, consumer_secret, shortcode, passkey]):
        receipt = "AGRI" + "".join(random.choices(string.digits, k=8))
        return {
            "success": True,
            "receipt": receipt,
            "error": None,
            "mode": "sandbox",
            "message": f"Sandbox: STK push simulated for {amount_int} KES to {phone}.",
        }

    try:
        auth_resp = requests.get(
            "https://sandbox.safaricom.co.ke/oauth/v1/generate",
            params={"grant_type": "client_credentials"},
            auth=(consumer_key, consumer_secret),
            timeout=30,
        )
        auth_resp.raise_for_status()
        token = auth_resp.json()["access_token"]

        from datetime import datetime

        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        password_str = f"{shortcode}{passkey}{timestamp}"
        import base64

        password = base64.b64encode(password_str.encode()).decode()

        payload = {
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount_int,
            "PartyA": phone,
            "PartyB": shortcode,
            "PhoneNumber": phone,
            "CallBackURL": getattr(settings, "MPESA_CALLBACK_URL", ""),
            "AccountReference": account_reference[:12],
            "TransactionDesc": description[:13],
        }

        stk_resp = requests.post(
            "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=30,
        )
        stk_resp.raise_for_status()
        data = stk_resp.json()
        return {
            "success": True,
            "receipt": data.get("CheckoutRequestID", ""),
            "error": None,
            "mode": "live",
            "message": "STK push sent. Complete payment on your phone.",
            "raw": data,
        }
    except requests.RequestException as exc:
        return {
            "success": False,
            "receipt": "",
            "error": str(exc),
            "mode": "live",
            "message": "M-Pesa request failed.",
        }
