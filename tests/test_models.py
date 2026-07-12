"""Tests for the normalized data models."""

from AdsLibrary.core.models import (
    ActiveStatus,
    Ad,
    AdQuery,
    Contacts,
    Creative,
    Platform,
)


def test_contacts_merge_dedupes():
    a = Contacts(emails=["x@y.com"], phones=["+1"], websites=["https://a"])
    b = Contacts(emails=["x@y.com", "z@y.com"], websites=["https://b"])
    merged = a.merge(b)
    assert merged.emails == ["x@y.com", "z@y.com"]
    assert merged.phones == ["+1"]
    assert merged.websites == ["https://a", "https://b"]


def test_contacts_is_empty():
    assert Contacts().is_empty()
    assert not Contacts(emails=["a@b.com"]).is_empty()


def test_ad_text_and_title_body():
    ad = Ad(
        platform=Platform.META,
        creatives=[Creative(title="T", body="B", caption="C")],
    )
    assert ad.title == "T"
    assert ad.body == "B"
    assert "T" in ad.text() and "B" in ad.text() and "C" in ad.text()


def test_ad_to_dict_serializes_platform_and_drops_raw():
    ad = Ad(platform=Platform.META, id="1", raw={"big": "payload"})
    d = ad.to_dict()
    assert d["platform"] == "meta"
    assert "raw" not in d
    assert d["id"] == "1"


def test_adquery_accepts_string_status():
    q = AdQuery(keyword="x", active_status="ACTIVE")
    assert q.active_status is ActiveStatus.ACTIVE


def test_adquery_defaults():
    q = AdQuery(keyword="x")
    assert q.countries == ["ALL"]
    assert q.active_status is ActiveStatus.ALL
    assert q.political is False
