import json
import os
import unittest
from unittest.mock import patch

import requests
from typer.testing import CliRunner

import twitter
from client import TwitterAPIClient


class ClientTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"XAPI_IO_API_KEY": "old", "BLIPBIRD_API_KEY": "new"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        http = patch("client.requests.get")
        self.http = http.start()
        self.addCleanup(http.stop)
        self.http.return_value.status_code = 200
        self.runner = CliRunner()
        mock_mode = patch.object(twitter, "USE_MOCK", False)
        mock_mode.start()
        self.addCleanup(mock_mode.stop)

    def test_profile_without_a_website(self):
        data = {"name": "Alice", "followers": 37, "protected": True,
                "possiblySensitive": False, "profile_bio": {"entities": {"url": {"urls": []}}}}
        self.http.return_value.json.return_value = {"status": "success", "data": data}
        result = self.runner.invoke(twitter.app, ["userinfo", "alice", "--provider", "blipbird"])
        self.assertEqual(result.exit_code, 0, result.output)
        profile = json.loads(result.stdout)
        self.assertIsNone(profile["website"])
        self.assertTrue(profile["protected"])
        self.assertEqual(profile["followers"], 37)
        self.http.assert_called_once_with(
            "https://api.blipbird.com/twitter/user/info", headers={"X-API-Key": "new"},
            params={"userName": "alice"}, timeout=15, allow_redirects=False,
        )

    def test_single_page_search(self):
        self.http.return_value.json.return_value = {
            "status": "success", "has_next_page": True, "next_cursor": "unused",
            "tweets": [{"text": "Test", "author": None}, {"author": {"userName": "alice"}}],
        }
        result = self.runner.invoke(twitter.app, ["search", "AI", "--type", "Latest",
                                                  "--provider", "blipbird"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual([t["screen_name"] for t in json.loads(result.stdout)["timeline"]], ["", "alice"])
        self.http.assert_called_once_with(
            "https://api.blipbird.com/twitter/tweet/advanced_search", headers={"X-API-Key": "new"},
            params={"query": "AI", "queryType": "Latest"}, timeout=15, allow_redirects=False,
        )

    def test_explicit_selection_and_no_key_fallback(self):
        self.http.return_value.json.return_value = {"tweets": []}
        TwitterAPIClient().search_tweets("AI")
        self.assertTrue(self.http.call_args.args[0].startswith("https://api.twitterapi.io/"))
        self.assertEqual(self.http.call_args.kwargs["headers"]["X-API-Key"], "old")
        self.assertEqual(self.http.call_args.kwargs["params"], {"query": "AI", "type": "Top"})
        self.http.reset_mock()
        del os.environ["BLIPBIRD_API_KEY"]
        with self.assertRaises(ValueError):
            TwitterAPIClient(provider="blipbird")
        with self.assertRaises(ValueError):
            TwitterAPIClient("old", provider="blipbird")
        with self.assertRaises(ValueError):
            TwitterAPIClient(provider="typo")
        self.http.assert_not_called()

    def test_default_sort_and_empty_page(self):
        self.http.return_value.json.return_value = {"status": "success", "tweets": []}
        client = TwitterAPIClient(provider="blipbird")
        self.assertEqual(client.search_tweets("AI").timeline, [])
        self.assertEqual(self.http.call_args.kwargs["params"]["queryType"], "Top")

    def test_unsupported_search_types_do_not_make_requests(self):
        client = TwitterAPIClient(provider="blipbird")
        for kind in ("People", "Lists", "Media"):
            with self.assertRaises(ValueError):
                client.search_tweets("AI", kind)
        self.http.assert_not_called()

    def test_failure_is_not_an_empty_page(self):
        client = TwitterAPIClient(provider="blipbird")
        for status, body in [(302, {}), (200, {"status": "error", "tweets": []}),
                             (200, {"status": "success"}), (200, {"status": "success", "tweets": [None]})]:
            self.http.return_value.status_code = status
            self.http.return_value.json.return_value = body
            with self.assertRaises(requests.RequestException):
                client.search_tweets("AI")
        self.assertEqual(self.http.call_count, 4)

    def test_mock_mode_stays_offline(self):
        with patch.object(twitter, "USE_MOCK", True), patch.dict(os.environ, clear=True):
            result = self.runner.invoke(twitter.app, ["search", "Python", "--provider", "blipbird"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.http.assert_not_called()
