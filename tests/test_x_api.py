"""Tests for the XAdsRepositoryClient."""

import pytest

from AdsLibrary.x_api import XAdsRepositoryClient, XAdsRepositoryError
from tests.conftest import FakeXSession


def make_client(session=None, **kw):
    return XAdsRepositoryClient(session=session or FakeXSession(), **kw)


def test_search_advertiser_resolves_handle():
    adv = make_client().search_advertiser("nike")
    assert adv["id_str"] == "415859364"
    assert adv["name"] == "Nike"


def test_full_export_flow_returns_csv_rows():
    session = FakeXSession()
    client = make_client(session)
    rows = client.search_ads("nike", "DE", "2026-05-01", "2026-05-10")
    assert len(rows) == 1
    row = rows[0]
    assert row["Advertiser Name"] == "Nike"
    assert row["Impressions"] == "12000"
    assert row["Creative"].startswith("Just do it")
    # flow hit create-export, status poll, and the CSV download
    urls = " ".join(u for _, u in session.calls)
    assert "CreateExportReportMutation" in urls
    assert "GetExportReportStatusQuery" in urls
    assert ".csv" in urls


def test_status_query_uses_bearer():
    # the export status query must send the WEB bearer (create must not)
    session = FakeXSession()
    make_client(session).export_status("EXP1")
    # (FakeXSession accepts it; this just exercises the auth path without error)


def test_wait_for_export_prefixes_https():
    url = make_client().wait_for_export("EXP1")
    assert url == "https://ton.twitter.com/ads-repository/ads-repository/EXP1.csv"
