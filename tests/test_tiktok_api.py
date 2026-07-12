"""Tests for the low-level TikTokCommercialContentAPI client."""

import pytest

from AdsLibrary.tiktok_api import TikTokCommercialContentAPI, TikTokAPIError
from tests.conftest import FakeResponse, FakeTikTokSession, tiktok_ad


def make_client(session=None, **kw):
    return TikTokCommercialContentAPI(
        client_key="KEY", client_secret="SECRET",
        session=session or FakeTikTokSession(), **kw
    )


def test_credentials_required(monkeypatch):
    monkeypatch.delenv("TIKTOK_CLIENT_KEY", raising=False)
    monkeypatch.delenv("TIKTOK_CLIENT_SECRET", raising=False)
    with pytest.raises(ValueError):
        TikTokCommercialContentAPI()


def test_token_fetched_once_and_cached():
    session = FakeTikTokSession()
    client = make_client(session)
    client.query_ads(search_term="games")
    client.query_ads(search_term="puzzles")
    token_calls = [c for c in session.calls if c["url"].endswith("/oauth/token/")]
    assert len(token_calls) == 1  # cached across queries
    # token call sent client-credentials form body
    assert token_calls[0]["data"]["grant_type"] == "client_credentials"
    assert token_calls[0]["data"]["client_key"] == "KEY"


def test_query_ads_builds_request_and_parses():
    session = FakeTikTokSession()
    client = make_client(session)
    data = client.query_ads(
        search_term="mobile games", search_type="exact_phrase",
        country_code="FR", date_min="2026-01-02", date_max="2026-01-09",
        advertiser_business_ids=[294854736284058],
    )
    assert data["ads"][0]["ad"]["id"] == 1923845247192304

    body = [c for c in session.calls if "ad/query" in c["url"]][0]["json"]
    assert body["search_term"] == "mobile games"
    assert body["search_type"] == "exact_phrase"
    assert body["filters"]["country_code"] == "FR"
    # dates normalized to YYYYMMDD
    assert body["filters"]["ad_published_date_range"] == {"min": "20260102", "max": "20260109"}
    assert body["filters"]["advertiser_business_ids"] == [294854736284058]
    # fields go on the query string
    params = [c for c in session.calls if "ad/query" in c["url"]][0]["params"]
    assert "ad.id" in params["fields"]


def test_invalid_search_type_raises():
    client = make_client()
    with pytest.raises(ValueError):
        client.query_ads(search_term="x", search_type="nope")


def test_api_error_raises():
    class ErrSession(FakeTikTokSession):
        def post(self, url, **kw):
            if "ad/query" in url:
                return FakeResponse(
                    {"error": {"code": "invalid_params", "message": "bad", "log_id": "L1",
                               "http_status_code": 400}}, 400
                )
            return super().post(url, **kw)

    client = make_client(ErrSession())
    with pytest.raises(TikTokAPIError) as exc:
        client.query_ads(search_term="x")
    assert exc.value.code == "invalid_params"
    assert exc.value.log_id == "L1"


def test_iter_ads_paginates_via_search_id():
    pages = [
        {"ads": [tiktok_ad(), tiktok_ad()], "has_more": True, "search_id": "S1"},
        {"ads": [tiktok_ad()], "has_more": False, "search_id": "S1"},
    ]
    session = FakeTikTokSession(ad_pages=pages)
    client = make_client(session)
    got = list(client.iter_ads(search_term="x"))
    assert len(got) == 3
    # second ad-query call carried the search_id cursor
    ad_calls = [c for c in session.calls if "ad/query" in c["url"]]
    assert ad_calls[1]["json"]["search_id"] == "S1"


def test_iter_ads_respects_max_results():
    pages = [{"ads": [tiktok_ad(), tiktok_ad(), tiktok_ad()], "has_more": True, "search_id": "S"}]
    client = make_client(FakeTikTokSession(ad_pages=pages))
    assert len(list(client.iter_ads(search_term="x", max_results=2))) == 2


def test_query_advertisers():
    client = make_client()
    advs = client.query_advertisers("Acme")
    assert advs
    assert advs[0]["business_name"] == "Acme Games"


def test_query_advertisers_requires_term():
    client = make_client()
    with pytest.raises(ValueError):
        client.query_advertisers("")
