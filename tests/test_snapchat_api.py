"""Tests for the SnapchatPoliticalAdsClient."""

import pytest

from AdsLibrary.snapchat_api import SnapchatPoliticalAdsClient, SnapchatPoliticalAdsError
from tests.conftest import FakeSnapSession


def make_client(session=None):
    return SnapchatPoliticalAdsClient(session=session or FakeSnapSession())


def test_load_year_parses_rows():
    rows = make_client().load_year(2026)
    assert len(rows) == 2
    assert rows[0]["ADID"] == "AD1"
    assert rows[0]["OrganizationName"].startswith("Cornerstone")


def test_load_year_is_cached():
    session = FakeSnapSession()
    client = make_client(session)
    client.load_year(2026)
    client.load_year(2026)
    assert len(session.calls) == 1  # downloaded once


def test_search_by_keyword_matches_metadata():
    rows = make_client().search(keyword="climate", years=[2026])
    assert [r["ADID"] for r in rows] == ["AD2"]


def test_search_matches_landing_url_in_creative_properties():
    # 'putin' only appears in the landing URL (CreativeProperties), not metadata
    rows = make_client().search(keyword="putin", years=[2026])
    assert [r["ADID"] for r in rows] == ["AD2"]


def test_search_by_advertiser():
    rows = make_client().search(advertiser="cornerstone", years=[2026])
    assert [r["ADID"] for r in rows] == ["AD1"]


def test_search_limit_and_browse_all():
    rows = make_client().search(years=[2026])
    assert len(rows) == 2  # no filter -> all
    assert len(make_client().search(years=[2026], limit=1)) == 1


def test_http_error_raises():
    client = make_client(FakeSnapSession(status_code=403))
    with pytest.raises(SnapchatPoliticalAdsError):
        client.load_year(2026)
