#!/usr/bin/env python3
"""
Twitter API client for the X skill.
Supports user info and advanced search functionality.
"""

import os
import requests
from dotenv import load_dotenv

from models import UserInfoResponse, SearchResponse, SearchTweet

load_dotenv()


class TwitterAPIClient:
    """Use one provider and its own key per client."""

    BASE_URL = "https://api.twitterapi.io"

    def __init__(self, api_key: str = None, *, provider: str = "twitterapi.io"):
        """An explicit api_key belongs to the legacy provider only."""
        self.provider = provider
        if provider == "blipbird":
            if api_key is not None:
                raise ValueError("Use BLIPBIRD_API_KEY instead of the legacy api_key argument")
            self.BASE_URL = "https://api.blipbird.com"
            self.api_key = os.environ.get("BLIPBIRD_API_KEY", "").strip()
            if not self.api_key:
                raise ValueError("BLIPBIRD_API_KEY is required")
            return
        if provider != "twitterapi.io":
            raise ValueError("Expected provider twitterapi.io or blipbird")
        self.api_key = api_key or os.environ.get("XAPI_IO_API_KEY")

        if not self.api_key:
            raise ValueError("XAPI_IO_API_KEY environment variable is not set or api_key not provided")

    def _make_request(self, endpoint: str, params: dict = None) -> dict:
        """
        Make a request to the Twitter API.

        Args:
            endpoint: API endpoint (e.g., 'twitter/user/info')
            params: Query parameters (optional)

        Returns:
            dict: JSON response from the API

        Raises:
            requests.exceptions.RequestException: If API request fails
        """
        url = f"{self.BASE_URL}/{endpoint}"

        headers = {
            "X-API-Key": self.api_key
        }

        response = requests.get(url, headers=headers, params=params, timeout=15, allow_redirects=False)
        response.raise_for_status()
        if 300 <= response.status_code < 400:
            raise requests.RequestException("Refusing to redirect an authenticated request")
        payload = response.json()
        if not isinstance(payload, dict) or (
            self.provider == "blipbird" and payload.get("status") != "success"
        ):
            raise requests.RequestException(f"Unsuccessful response for {endpoint}")
        return payload

    def get_user_info(self, screenname: str) -> UserInfoResponse:
        """
        Retrieve user information by screen name.

        Args:
            screenname: Twitter username (without @)

        Returns:
            UserInfoResponse: User info (calculated fields require separate search call)

        Raises:
            requests.exceptions.RequestException: If API request fails
        """
        key = "userName" if self.provider == "blipbird" else "username"
        params = {key: screenname}

        response = self._make_request("twitter/user/info", params)

        # Extract user data from the 'data' wrapper
        user_data = response.get("data")
        if not isinstance(user_data, dict) or not user_data:
            raise requests.RequestException("Missing user data")
        bio = user_data.get("profile_bio") or {}
        entities = bio.get("entities") or {}
        urls = (entities.get("url") or {}).get("urls") or []

        # Note: The new API doesn't return timeline data in user info endpoint
        # Calculated fields (last_tweet_date, last_reply_date, is_hebrew_writer)
        # would require a separate search call using search_tweets(f"from:{screenname}")

        # Create and return Pydantic model
        # Map new API field names to our model field names
        return UserInfoResponse(
            status="active" if not user_data.get("unavailable") else "unavailable",
            profile=user_data.get("profilePicture", ""),
            blue_verified=user_data.get("isBlueVerified", False),
            verification_type=user_data.get("verifiedType"),
            affiliates=user_data.get("affiliatesHighlightedLabel", {}),
            business_account={},  # Not provided in new API
            desc=user_data.get("description", ""),
            name=user_data.get("name", ""),
            website=urls[0].get("expanded_url") if urls else None,
            protected=user_data.get("protected") if self.provider == "blipbird" else user_data.get("possiblySensitive"),
            location=user_data.get("location"),
            following=user_data.get("following", 0),
            followers=user_data.get("followers", 0),
            statuses_count=user_data.get("statusesCount", 0),
            media_count=user_data.get("mediaCount", 0),
            created_at=user_data.get("createdAt", ""),
            last_tweet_date=None,  # Requires separate search call
            last_reply_date=None,  # Requires separate search call
            is_hebrew_writer=False  # Requires separate search call
        )

    def search_tweets(self, query: str, search_type: str = "Top") -> SearchResponse:
        """
        Search for tweets matching a query.

        Args:
            query: Search query string
            search_type: Type of search ("Top", "Latest", "Media", "People", or "Lists")

        Returns:
            SearchResponse: Filtered search results

        Raises:
            requests.exceptions.RequestException: If API request fails
        """
        if self.provider == "blipbird":
            if search_type not in ("Top", "Latest"):
                raise ValueError("Blipbird search supports Top and Latest only")
            params = {"query": query, "queryType": search_type}
        else:
            params = {"query": query, "type": search_type}

        response = self._make_request("twitter/tweet/advanced_search", params)

        # Extract tweets array
        tweets_data = response.get("tweets")
        if not isinstance(tweets_data, list):
            raise requests.RequestException("Invalid search results")
        filtered_tweets = []

        for tweet in tweets_data:
            if not isinstance(tweet, dict) or not isinstance(tweet.get("author") or {}, dict):
                raise requests.RequestException("Invalid tweet or author")
            author = tweet.get("author") or {}
            screen_name = author.get("userName", "")

            filtered_tweets.append(SearchTweet(
                screen_name=screen_name,
                bookmarks=tweet.get("bookmarkCount", 0),
                favorites=tweet.get("likeCount", 0),
                created_at=tweet.get("createdAt", ""),
                text=tweet.get("text", ""),
                lang=tweet.get("lang", ""),
                quotes=tweet.get("quoteCount", 0),
                replies=tweet.get("replyCount", 0),
                retweets=tweet.get("retweetCount", 0)
            ))

        return SearchResponse(timeline=filtered_tweets)
