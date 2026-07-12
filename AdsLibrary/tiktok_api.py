"""Official TikTok Commercial Content API client.

Wraps TikTok's research Ad Library endpoints (``/v2/research/adlib/...``) behind
a small client, mirroring the shape of :mod:`AdsLibrary.graph_api`.

Access requires an approved TikTok for Developers *research* client. Auth is the
OAuth client-credentials flow: ``client_key`` + ``client_secret`` -> a bearer
``access_token`` (scope ``research.adlib.basic``). Pass the credentials
explicitly or via ``TIKTOK_CLIENT_KEY`` / ``TIKTOK_CLIENT_SECRET``.

Note: the query response carries media + reach + status, but **no ad text** —
so unlike Meta, contacts cannot be mined from TikTok ads.

Docs: https://developers.tiktok.com/doc/commercial-content-api-getting-started
"""

import os
import time
from datetime import datetime, timedelta, timezone

import requests


class TikTokAPIError(Exception):
    """Raised when the Commercial Content API returns a non-ok error."""

    def __init__(self, message, code=None, log_id=None, http_status=None):
        super().__init__(message)
        self.code = code
        self.log_id = log_id
        self.http_status = http_status


class TikTokCommercialContentAPI:
    BASE_URL = "https://open.tiktokapis.com/v2"
    TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
    AD_QUERY_URL = f"{BASE_URL}/research/adlib/ad/query/"
    ADVERTISER_QUERY_URL = f"{BASE_URL}/research/adlib/advertiser/query/"

    SEARCH_TYPES = {"exact_phrase", "fuzzy_phrase"}

    AD_FIELDS = [
        "ad.id",
        "ad.first_shown_date",
        "ad.last_shown_date",
        "ad.status",
        "ad.status_statement",
        "ad.videos",
        "ad.image_urls",
        "ad.reach",
        "advertiser.business_id",
        "advertiser.business_name",
        "advertiser.paid_for_by",
    ]
    ADVERTISER_FIELDS = ["business_name", "business_id", "country_code"]

    # TikTok's research endpoints are known to return HTTP 500 "internal_error"
    # intermittently — only a small fraction of requests succeed at any time
    # (a documented, long-standing server-side issue). Retrying is the only
    # practical mitigation, so it is on by default with a generous count.
    RETRYABLE_CODES = {"internal_error", "rate_limit_exceeded"}

    def __init__(
        self,
        client_key=None,
        client_secret=None,
        timeout=30,
        session=None,
        max_retries=8,
        retry_backoff=1.0,
    ):
        self.client_key = client_key or os.environ.get("TIKTOK_CLIENT_KEY")
        self.client_secret = client_secret or os.environ.get("TIKTOK_CLIENT_SECRET")
        if not self.client_key or not self.client_secret:
            raise ValueError(
                "TikTok client_key and client_secret are required. Pass them or "
                "set TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET."
            )
        self.timeout = timeout
        self.session = session or requests.Session()
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self._token = None
        self._token_expiry = 0.0

    # ------------------------------------------------------------------ #
    # Auth                                                               #
    # ------------------------------------------------------------------ #
    def _get_token(self):
        """Return a cached client-credentials token, refreshing when stale."""
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        resp = self.session.post(
            self.TOKEN_URL,
            data={
                "client_key": self.client_key,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=self.timeout,
        )
        payload = self._json(resp)
        token = payload.get("access_token")
        if not token:
            raise TikTokAPIError(
                payload.get("error_description") or payload.get("error") or
                "Failed to obtain access token",
                code=payload.get("error"),
                http_status=resp.status_code,
            )
        self._token = token
        self._token_expiry = time.time() + int(payload.get("expires_in", 7200))
        return token

    # ------------------------------------------------------------------ #
    # Low-level request                                                  #
    # ------------------------------------------------------------------ #
    @staticmethod
    def _json(resp):
        try:
            return resp.json()
        except ValueError:
            raise TikTokAPIError(
                f"Non-JSON response (HTTP {resp.status_code}): {resp.text[:300]}"
            )

    def _post(self, url, fields, body):
        attempt = 0
        while True:
            token = self._get_token()
            resp = self.session.post(
                url,
                params={"fields": ",".join(fields)},
                json=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
            payload = self._json(resp)
            error = payload.get("error") or {}
            code = error.get("code")
            if not error or code in (None, "ok"):
                return payload.get("data") or {}

            retryable = code in self.RETRYABLE_CODES or resp.status_code >= 500
            attempt += 1
            if retryable and attempt <= self.max_retries:
                time.sleep(self.retry_backoff * attempt)
                continue
            raise TikTokAPIError(
                error.get("message") or "TikTok API error",
                code=code,
                log_id=error.get("log_id"),
                http_status=error.get("http_status_code") or resp.status_code,
            )

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #
    def query_ads(
        self,
        *,
        search_term=None,
        search_type=None,
        advertiser_business_ids=None,
        country_code=None,
        date_min=None,
        date_max=None,
        unique_users_seen_min=None,
        unique_users_seen_max=None,
        fields=None,
        max_count=20,
        search_id=None,
    ):
        """One page of ad results (raw ``data`` dict: ads, has_more, search_id)."""
        if search_type is not None and search_type not in self.SEARCH_TYPES:
            raise ValueError(
                f"search_type={search_type!r} invalid; allowed: {sorted(self.SEARCH_TYPES)}"
            )
        filters = {}
        if advertiser_business_ids:
            filters["advertiser_business_ids"] = list(advertiser_business_ids)
        if country_code:
            filters["country_code"] = country_code
        # ad_published_date_range is REQUIRED by the API, and `max` must be a
        # date strictly before today. Default to the last 30 days ending
        # yesterday when the caller doesn't specify a range.
        if date_min or date_max:
            rng = {}
            rng["min"] = _to_yyyymmdd(date_min) if date_min else _default_min()
            rng["max"] = _to_yyyymmdd(date_max) if date_max else _default_max()
            filters["ad_published_date_range"] = rng
        else:
            filters["ad_published_date_range"] = {"min": _default_min(), "max": _default_max()}
        if unique_users_seen_min or unique_users_seen_max:
            rng = {}
            if unique_users_seen_min:
                rng["min"] = unique_users_seen_min
            if unique_users_seen_max:
                rng["max"] = unique_users_seen_max
            filters["unique_users_seen_size_range"] = rng

        body = {"max_count": max_count}
        if filters:
            body["filters"] = filters
        if search_term:
            body["search_term"] = search_term
        if search_type:
            body["search_type"] = search_type
        if search_id:
            body["search_id"] = search_id

        return self._post(self.AD_QUERY_URL, fields or self.AD_FIELDS, body)

    def iter_ads(self, *, max_results=None, **kwargs):
        """Yield ads across pages, following ``search_id`` until exhausted."""
        yielded = 0
        search_id = kwargs.pop("search_id", None)
        while True:
            data = self.query_ads(search_id=search_id, **kwargs)
            for ad in data.get("ads", []):
                yield ad
                yielded += 1
                if max_results is not None and yielded >= max_results:
                    return
            if not data.get("has_more"):
                return
            search_id = data.get("search_id")
            if not search_id:
                return

    def search_ads(self, *, max_results=None, **kwargs):
        return list(self.iter_ads(max_results=max_results, **kwargs))

    def query_advertisers(self, search_term, *, max_count=10, fields=None):
        """Resolve advertisers by name (raw list of advertiser dicts)."""
        if not search_term:
            raise ValueError("search_term is required")
        data = self._post(
            self.ADVERTISER_QUERY_URL,
            fields or self.ADVERTISER_FIELDS,
            {"search_term": search_term[:50], "max_count": max_count},
        )
        return data.get("advertisers", [])


def _to_yyyymmdd(date_str):
    """Accept 'YYYY-MM-DD' or 'YYYYMMDD' and return TikTok's 'YYYYMMDD'."""
    return str(date_str).replace("-", "")


def _today():
    return datetime.now(timezone.utc).date()


def _default_min():
    return (_today() - timedelta(days=30)).strftime("%Y%m%d")


def _default_max():
    # `max` must be strictly before today.
    return (_today() - timedelta(days=1)).strftime("%Y%m%d")
