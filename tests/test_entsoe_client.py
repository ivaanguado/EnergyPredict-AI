import unittest
from unittest.mock import Mock, patch

import requests

from energypredict.ingestion.entsoe_client import (
    get_entsoe_demand,
)

MODULE = "energypredict.ingestion.entsoe_client"

START_DATE = "202611260000"
END_DATE = "202611270000"

TEST_TOKEN = "test_token_not_real"


def mock_response(status_code, text=""):
    response = Mock()
    response.status_code = status_code
    response.ok = 200 <= status_code < 300
    response.text = text
    return response


class TestEntsoeClient(unittest.TestCase):

    def setUp(self):
        env_patch = patch.dict(
            "os.environ",
            {"ENTSOE_API_TOKEN": TEST_TOKEN},
        )

        dotenv_patch = patch(
            f"{MODULE}.load_dotenv"
        )

        sleep_patch = patch(
            f"{MODULE}.time.sleep"
        )

        request_patch = patch(
            f"{MODULE}.requests.get"
        )

        self.addCleanup(env_patch.stop)
        self.addCleanup(dotenv_patch.stop)
        self.addCleanup(sleep_patch.stop)
        self.addCleanup(request_patch.stop)

        env_patch.start()
        dotenv_patch.start()

        self.mock_sleep = sleep_patch.start()
        self.mock_get = request_patch.start()

    def request_demand(self):
        return get_entsoe_demand(
            start_date=START_DATE,
            end_date=END_DATE,
        )

    def test_successful_request(self):
        self.mock_get.return_value = mock_response(
            200, "<xml>valid data</xml>"
        )

        result = self.request_demand()

        self.assertEqual(
            result, "<xml>valid data</xml>"
        )
        self.assertEqual(self.mock_get.call_count, 1)
        self.mock_sleep.assert_not_called()

    def test_retry_after_http_599(self):
        self.mock_get.side_effect = [
            mock_response(599),
            mock_response(200, "<xml>recovered</xml>"),
        ]

        result = self.request_demand()

        self.assertEqual(
            result, "<xml>recovered</xml>"
        )
        self.assertEqual(self.mock_get.call_count, 2)
        self.mock_sleep.assert_called_once_with(5)

    def test_persistent_http_503(self):
        self.mock_get.return_value = mock_response(503)

        with self.assertRaises(RuntimeError) as context:
            self.request_demand()

        self.assertEqual(self.mock_get.call_count, 3)
        self.assertEqual(self.mock_sleep.call_count, 2)

        self.assertIn("503", str(context.exception))
        self.assertNotIn(
            TEST_TOKEN, str(context.exception)
        )

    def test_retry_after_timeout(self):
        self.mock_get.side_effect = [
            requests.exceptions.Timeout(),
            mock_response(200, "<xml>recovered</xml>"),
        ]

        result = self.request_demand()

        self.assertEqual(
            result, "<xml>recovered</xml>"
        )
        self.assertEqual(self.mock_get.call_count, 2)
        self.mock_sleep.assert_called_once_with(5)

    def test_http_403_without_retry(self):
        self.mock_get.return_value = mock_response(403)

        with self.assertRaises(RuntimeError) as context:
            self.request_demand()

        self.assertEqual(self.mock_get.call_count, 1)
        self.mock_sleep.assert_not_called()

        self.assertIn("403", str(context.exception))
        self.assertNotIn(
            TEST_TOKEN, str(context.exception)
        )

    def test_token_not_exposed_in_exception(self):
        self.mock_get.side_effect = (
            requests.exceptions.RequestException(
                f"Request failed: securityToken={TEST_TOKEN}"
            )
        )

        with self.assertRaises(RuntimeError) as context:
            self.request_demand()

        self.assertNotIn(
            TEST_TOKEN, str(context.exception)
        )


if __name__ == "__main__":
    unittest.main()
