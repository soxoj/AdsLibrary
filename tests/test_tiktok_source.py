"""Tests for TikTokSource (Commercial Content API adapter)."""

from AdsLibrary import AdQuery, Platform, TikTokSource
from tests.conftest import FakeTikTokSession


def make_source(session=None):
    return TikTokSource(
        client_key="KEY", client_secret="SECRET",
        session=session or FakeTikTokSession(),
    )


def test_capabilities():
    caps = make_source().capabilities
    assert caps.keyword_search is True
    assert caps.advertiser_search is True
    assert caps.metrics is True
    assert caps.contacts is False        # TikTok ads carry no text
    assert caps.requires_auth is True


def test_search_keyword_maps_fields():
    src = make_source()
    ads = src.search(keyword="mobile games", countries=["FR"], limit=10)

    assert len(ads) == 1
    ad = ads[0]
    assert ad.platform is Platform.TIKTOK
    assert ad.id == "1923845247192304"
    assert ad.advertiser.id == "3847236290405"
    assert ad.advertiser.name == "Acme Games"
    assert ad.creatives[0].videos == ["https://v.tiktok.example/1.mp4"]
    assert ad.creatives[0].images == ["https://i.tiktok.example/1.jpg"]
    assert ad.metrics.reach == 11000           # "11K" parsed
    assert ad.start_date == "20260101"
    assert ad.stop_date == "20260115"
    assert ad.active is True


def test_search_translates_query_to_request():
    session = FakeTikTokSession()
    src = make_source(session)
    src.search(keyword="games", countries=["FR"], exact=True)

    body = [c for c in session.calls if "ad/query" in c["url"]][0]["json"]
    assert body["search_term"] == "games"
    assert body["search_type"] == "exact_phrase"
    assert body["filters"]["country_code"] == "FR"


def test_country_all_is_omitted():
    session = FakeTikTokSession()
    src = make_source(session)
    src.search(keyword="games")  # default countries == ["ALL"]
    body = [c for c in session.calls if "ad/query" in c["url"]][0]["json"]
    assert "country_code" not in body.get("filters", {})


def test_search_by_advertiser_ids():
    session = FakeTikTokSession()
    src = make_source(session)
    list(src.search_ads(AdQuery(advertiser_ids=["3847236290405"])))
    body = [c for c in session.calls if "ad/query" in c["url"]][0]["json"]
    assert body["filters"]["advertiser_business_ids"] == [3847236290405]  # ints


def test_search_advertisers():
    src = make_source()
    advs = src.search_advertisers("Acme")
    assert len(advs) == 1
    assert advs[0].id == "3847236290405"
    assert advs[0].name == "Acme Games"
    assert advs[0].platform is Platform.TIKTOK
