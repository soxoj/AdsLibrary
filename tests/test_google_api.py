"""Tests for the low-level GoogleAdsTransparencyClient."""

import json

import pytest

from AdsLibrary.google_api import (
    GoogleAdsTransparencyClient,
    GoogleAdsTransparencyError,
)
from tests.conftest import FakeGoogleSession, FakeResponse


def make_client(session=None):
    return GoogleAdsTransparencyClient(session=session or FakeGoogleSession())


def test_search_advertisers_parses_suggestions():
    session = FakeGoogleSession()
    client = make_client(session)
    advs = client.search_advertisers("Nike", limit=5)

    assert advs[0] == {
        "advertiser_id": "AR13536189912721653761",
        "name": "Nike",
        "country": "US",
    }
    # request carried query + limit in the protobuf-JSON body
    body = json.loads(session.calls[0]["data"]["f.req"])
    assert body == {"1": "Nike", "2": 5, "3": 10}


def test_search_advertisers_requires_query():
    with pytest.raises(ValueError):
        make_client().search_advertisers("")


def test_get_creatives_builds_payload():
    session = FakeGoogleSession()
    client = make_client(session)
    creatives = client.get_creatives("AR123", limit=40)

    assert len(creatives) == 2
    body = json.loads([c for c in session.calls if "Creatives" in c["url"]][0]["data"]["f.req"])
    assert body["2"] == 40
    assert body["3"]["13"]["1"] == ["AR123"]
    assert "8" not in body["3"]  # no region by default


def test_get_creatives_with_regions():
    session = FakeGoogleSession()
    client = make_client(session)
    client.get_creatives("AR123", regions=[9])
    body = json.loads([c for c in session.calls if "Creatives" in c["url"]][0]["data"]["f.req"])
    assert body["3"]["8"] == [9]


def test_parse_creative():
    raw = FakeGoogleSession().creatives[0]
    parsed = GoogleAdsTransparencyClient.parse_creative(raw)
    assert parsed["creative_id"] == "CR17154964773184471041"
    assert parsed["advertiser_id"] == "AR13536189912721653761"
    assert parsed["format"] == "image"            # code 2
    assert parsed["preview_url"].startswith("https://displayads.example")
    assert parsed["first_shown"] == "2026-03-18"  # unix -> date
    assert parsed["transparency_url"].endswith(
        "/advertiser/AR13536189912721653761/creative/CR17154964773184471041"
    )


def test_error_envelope_raises():
    class ErrSession(FakeGoogleSession):
        def post(self, url, **kw):
            if "SearchCreatives" in url:
                return FakeResponse({"2": "BadRequest", "5": 400, "9": 3})
            return super().post(url, **kw)

    client = make_client(ErrSession())
    with pytest.raises(GoogleAdsTransparencyError):
        client.get_creatives("AR123")
