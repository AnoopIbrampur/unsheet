import json
import os
import unittest
from unittest.mock import patch

from unsheet import billing_demo as billing


class SandboxTests(unittest.TestCase):
    price = {"id": "price_example", "active": True, "currency": "usd", "unit_amount": 1900,
             "recurring": {"interval": "month", "interval_count": 1, "usage_type": "licensed"}}
    session = {"id": "cs_test_example", "mode": "subscription", "url": "https://checkout.stripe.com/example",
               "status": "complete", "payment_status": "paid", "subscription": "sub_example"}

    @patch.object(billing, "HTTPSConnection")
    def test_disabled_and_wrong_mode(self, conn):
        with patch.dict(os.environ, {"UNSHEET_STRIPE_TEST_KEY": "live-key-placeholder"}):
            with self.assertRaises(ValueError):
                billing.checkout("price_example", "a"*32)
            conn.assert_not_called()
        with patch.dict(os.environ, {"UNSHEET_STRIPE_TEST_KEY": "sk_test_" + "0"*20}):
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"livemode": True})
            with self.assertRaises(ValueError):
                billing.inspect_price("price_example")

    @patch.object(billing, "_request")
    def test_checkout_uses_fixed_price_and_idempotency(self, request):
        request.side_effect = [self.price, self.session]
        self.assertEqual(billing.checkout("price_example", "a"*32)["monthly_minor_units"], 1900)
        _, fields, key = request.call_args.args
        self.assertEqual(key, "unsheet-test-" + "a"*32)
        self.assertEqual(fields["line_items[0][price]"], "price_example")
        self.assertEqual(fields["mode"], "subscription")

    @patch.object(billing, "_request")
    def test_checkout_redirect_alone_never_authorizes(self, request):
        for state, price, expected in [("active", self.price, True), ("canceled", self.price, False),
                                        ("past_due", self.price, False), ("active", {"id": "other"}, False)]:
            request.side_effect = [self.price, self.session, {"id": "sub_example", "status": state,
                                  "items": {"data": [{"price": price, "quantity": 1}]}}]
            self.assertEqual(billing.status("cs_test_example", "price_example")["would_activate"], expected)
