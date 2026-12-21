import ssl
import unittest
from unittest.mock import patch

from pilot_container import wait_ready


class ReadinessTests(unittest.TestCase):
    @patch("pilot_container.time.sleep")
    @patch("pilot_container.http.client.HTTPSConnection")
    def test_temporary_eof_then_authenticated_response(self, connection, sleep):
        conn = connection.return_value
        conn.request.side_effect = [ssl.SSLEOFError(), None]
        conn.getresponse.return_value.status = 200
        conn.getresponse.return_value.read.return_value = '{"pilot":true}'
        wait_ready(object(), 9443)
        self.assertEqual(conn.close.call_count, 2)
        sleep.assert_called_once_with(1)

    @patch("pilot_container.http.client.HTTPSConnection")
    def test_invalid_certificate_fails_immediately(self, connection):
        connection.return_value.request.side_effect = ssl.SSLCertVerificationError()
        with self.assertRaises(ssl.SSLCertVerificationError):
            wait_ready(object(), 9443)
        connection.assert_called_once()
