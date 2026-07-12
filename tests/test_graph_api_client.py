"""Tests for the low-level MetaAdLibraryGraphAPI client."""

import pytest

from AdsLibrary.graph_api import MetaAdLibraryGraphAPI, MetaAdLibraryError
from tests.conftest import FakeResponse, FakeSession


def make_client(responses, **kwargs):
    return MetaAdLibraryGraphAPI(
        access_token="TOKEN",
        session=FakeSession(responses),
        retry_backoff=0,  # keep retries instant
        **kwargs,
    )


def test_token_required(monkeypatch):
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    with pytest.raises(ValueError):
        MetaAdLibraryGraphAPI()


def test_serialize_params_arrays_and_fields():
    client = make_client([])
    params = client._serialize_params(
        {
            "ad_reached_countries": ["US", "GB"],
            "fields": ["id", "page_id"],
            "limit": 50,
            "dropme": None,
        }
    )
    assert params["ad_reached_countries"] == '["US", "GB"]'
    assert params["fields"] == "id,page_id"
    assert params["limit"] == 50
    assert "dropme" not in params
    assert params["access_token"] == "TOKEN"


def test_enum_validation():
    client = make_client([])
    with pytest.raises(ValueError):
        client._validate(search_terms="x", ad_type="NOPE")
    with pytest.raises(ValueError):
        client._validate(search_terms="x", media_type="gif")
    with pytest.raises(ValueError):
        client._validate()  # no search params
    with pytest.raises(ValueError):
        client._validate(search_page_ids=[str(i) for i in range(11)])


def test_default_fields_for():
    client = make_client([])
    assert "spend" in client.default_fields_for("POLITICAL_AND_ISSUE_ADS")
    assert "spend" not in client.default_fields_for("ALL")


def test_extract_and_collect_contacts():
    ad = {
        "ad_creative_bodies": ["Call +1 555 123 4567 or mail a@b.com"],
        "ad_creative_link_captions": ["https://example.com/x"],
    }
    contacts = MetaAdLibraryGraphAPI.extract_contacts(ad)
    assert contacts["emails"] == ["a@b.com"]
    assert contacts["websites"] == ["https://example.com/x"]
    assert contacts["phones"] == ["+1 555 123 4567"]

    agg = MetaAdLibraryGraphAPI.collect_contacts([ad, {"ad_creative_bodies": ["c@d.com"]}])
    assert agg["emails"] == ["a@b.com", "c@d.com"]


def test_search_ads_builds_request_and_parses(graph_commercial_ad):
    client = make_client([FakeResponse({"data": [graph_commercial_ad], "paging": {}})])
    ads = client.search_by_keyword("running shoes", ad_reached_countries=["DE"])

    assert len(ads) == 1
    assert ads[0]["page_name"] == "Acme Running DE"

    # the outgoing request carried the translated params
    sent = client.session.calls[0]["params"]
    assert sent["search_terms"] == "running shoes"
    assert sent["search_type"] == "KEYWORD_UNORDERED"
    assert sent["ad_reached_countries"] == '["DE"]'
    assert sent["ad_type"] == "ALL"


def test_iter_ads_paginates_and_respects_max_results(graph_commercial_ad):
    page1 = FakeResponse(
        {"data": [graph_commercial_ad, graph_commercial_ad], "paging": {"next": "https://next"}}
    )
    page2 = FakeResponse({"data": [graph_commercial_ad], "paging": {}})
    client = make_client([page1, page2])

    got = list(client.iter_ads(search_terms="x", ad_reached_countries=["US"], max_results=3))
    assert len(got) == 3
    # second GET went to the next-cursor URL
    assert client.session.calls[1]["url"] == "https://next"


def test_error_payload_raises():
    err = FakeResponse({"error": {"message": "Bad token", "code": 190, "type": "OAuthException"}})
    client = make_client([err])
    with pytest.raises(MetaAdLibraryError) as exc:
        client.search_by_keyword("x", ad_reached_countries=["US"])
    assert exc.value.code == 190


def test_rate_limit_is_retried_then_succeeds(graph_commercial_ad):
    rate_limited = FakeResponse({"error": {"message": "rate", "code": 4}})
    ok = FakeResponse({"data": [graph_commercial_ad], "paging": {}})
    client = make_client([rate_limited, ok], max_retries=2)
    ads = client.search_by_keyword("x", ad_reached_countries=["US"])
    assert len(ads) == 1
    assert len(client.session.calls) == 2  # retried once
