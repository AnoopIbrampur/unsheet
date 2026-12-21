"""Operator-only Stripe sandbox rehearsal. No production credentials or access grants."""

import argparse
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
from urllib.parse import urlencode, urlsplit


def _request(path, fields=None, retry_id=None):
    key = os.getenv("UNSHEET_STRIPE_TEST_KEY", "")
    if not re.fullmatch(r"sk_test_[a-zA-Z0-9]{12,}", key):
        raise ValueError("Set a Stripe sandbox secret in UNSHEET_STRIPE_TEST_KEY. Live keys are rejected.")
    headers = {"Authorization": "Bearer " + key}
    if fields:
        headers.update({"Content-Type": "application/x-www-form-urlencoded", "Idempotency-Key": retry_id})
    conn = HTTPSConnection("api.stripe.com", timeout=15)
    try:
        conn.request("POST" if fields else "GET", "/v1/" + path, urlencode(fields) if fields else None, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Stripe sandbox returned HTTP {response.status}. Check the test configuration.")
        data = json.loads(response.read(262144))
        if not isinstance(data, dict) or data.get("livemode") is not False:
            raise ValueError("Expected a test object.")
        return data
    except (OSError, HTTPException, json.JSONDecodeError):
        raise ValueError("Unable to read the sandbox response. Retry with the same attempt ID.") from None
    finally:
        conn.close()


def inspect_price(price):
    if not re.fullmatch(r"price_[a-zA-Z0-9]+", price):
        raise ValueError("Choose a test price ID.")
    info = _request("prices/" + price)
    cycle = info.get("recurring") or {}
    if (info.get("id") != price or not info.get("active") or cycle.get("interval") != "month"
            or cycle.get("interval_count") != 1 or cycle.get("usage_type") != "licensed"
            or type(info.get("unit_amount")) is not int):
        raise ValueError("Choose an active, fixed monthly test price.")
    return {"currency": info["currency"], "monthly_minor_units": info["unit_amount"]}


def checkout(price, attempt):
    if not re.fullmatch(r"[a-f0-9]{32}", attempt):
        raise ValueError("Use an opaque 32-character lowercase hexadecimal attempt ID.")
    quote = inspect_price(price)
    session = _request("checkout/sessions", {
        "mode": "subscription", "line_items[0][price]": price, "line_items[0][quantity]": 1,
        "success_url": "http://127.0.0.1:8765/app#settings",
        "cancel_url": "http://127.0.0.1:8765/app#settings",
    }, "unsheet-test-" + attempt)
    url = urlsplit(session.get("url") or "")
    if (url.scheme != "https" or url.netloc != "checkout.stripe.com"
            or not re.fullmatch("cs_test_[a-zA-Z0-9]+", session.get("id", ""))):
        raise ValueError("Expected a Stripe sandbox checkout session.")
    return quote | {"session": session["id"], "sandbox_checkout": session["url"]}


def status(session_id, price):
    if not re.fullmatch(r"cs_test_[a-zA-Z0-9]+", session_id):
        raise ValueError("Choose a test checkout session.")
    quote = inspect_price(price)
    session = _request("checkout/sessions/" + session_id)
    if session.get("mode") != "subscription" or session.get("id") != session_id:
        raise ValueError("Unexpected sandbox session.")
    subscription = session.get("subscription") or ""
    if session.get("status") != "complete" or not re.fullmatch("sub_[a-zA-Z0-9]+", subscription):
        return quote | {"state": "incomplete", "would_activate": False}
    data = _request("subscriptions/" + subscription)
    items = data.get("items", {})
    rows = items.get("data", [])
    valid = (data.get("id") == subscription and not items.get("has_more") and len(rows) == 1
             and rows[0].get("price", {}).get("id") == price and rows[0].get("quantity") == 1
             and data.get("status") == "active" and session.get("payment_status") == "paid")
    return quote | {"state": data.get("status"), "would_activate": valid}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--price", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--attempt")
    mode.add_argument("--session")
    args = parser.parse_args()
    try:
        print(json.dumps(checkout(args.price, args.attempt) if args.attempt is not None
                         else status(args.session, args.price)))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
