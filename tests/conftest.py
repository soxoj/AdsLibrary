"""Shared test fixtures and HTTP fakes.

The deterministic tests never touch the network: the Graph client is driven by a
``FakeSession`` returning canned JSON, and the scraper adapter is fed a
``FakeScraperClient`` that mimics the documented return shapes of
``FacebookAdsLibrary``.
"""

import json

import pytest


# --------------------------------------------------------------------------- #
# Fake HTTP layer for the Graph API client                                    #
# --------------------------------------------------------------------------- #
class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class FakeSession:
    """Stands in for requests.Session; serves a queue of responses in order."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []  # captured {url, params} for assertions

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params})
        assert self._responses, f"Unexpected extra GET to {url}"
        return self._responses.pop(0)

    def close(self):
        pass


# --------------------------------------------------------------------------- #
# Sample Graph API ad payloads                                                 #
# --------------------------------------------------------------------------- #
@pytest.fixture
def graph_commercial_ad():
    """A commercial (EU) ad with mineable contacts in its body."""
    return {
        "id": "1234567890",
        "page_id": "111222333",
        "page_name": "Acme Running DE",
        "ad_snapshot_url": "https://www.facebook.com/ads/library/?id=1234567890",
        "ad_creative_link_titles": ["Acme Running Shoes"],
        "ad_creative_bodies": [
            "Best running shoes in Berlin! Order at https://acme.example "
            "or email hi@acme.example or call +49 30 1234567."
        ],
        "ad_creative_link_captions": ["acme.example"],
        "ad_delivery_start_time": "2026-01-05",
        "publisher_platforms": ["FACEBOOK", "INSTAGRAM"],
        "languages": ["de"],
    }


@pytest.fixture
def graph_political_ad():
    """A political ad — carries spend/impressions/currency."""
    return {
        "id": "9876543210",
        "page_id": "444555666",
        "page_name": "Climate Action Now",
        "ad_snapshot_url": "https://www.facebook.com/ads/library/?id=9876543210",
        "ad_creative_link_titles": ["Vote for the climate"],
        "ad_creative_bodies": ["Support climate policy. Learn more at climate.example"],
        "spend": {"lower_bound": "100", "upper_bound": "199"},
        "impressions": {"lower_bound": "10000", "upper_bound": "14999"},
        "currency": "USD",
        "ad_delivery_start_time": "2026-02-01",
        "ad_delivery_stop_time": "2026-02-15",
        "publisher_platforms": ["FACEBOOK"],
        "languages": ["en"],
    }


# --------------------------------------------------------------------------- #
# Fake scraping client (matches FacebookAdsLibrary's public return shapes)     #
# --------------------------------------------------------------------------- #
class FakeScraperClient:
    PAGE_ID = "116812033038668"

    def __init__(self, ads=None):
        self._ads = ads if ads is not None else default_scraper_ads()
        self.get_ads_calls = []
        self.keyword_calls = []

    def get_company_id(self, name):
        return self.PAGE_ID if name else None

    def get_page_id_by_url(self, url):
        return "987654321"

    def get_ads(self, company_id):
        self.get_ads_calls.append(company_id)
        return {
            "Page Link": f"https://facebook.com/ads/library/?view_all_page_id={company_id}",
            "Has Active Ads": True,
            "Total Ads": len(self._ads),
            "Ads": self._ads,
        }

    def search_ads_by_keyword(self, keyword, search_type="keyword_unordered"):
        self.keyword_calls.append(keyword)
        return {
            "Page Link": f"https://facebook.com/ads/library/?q={keyword}",
            "Has Active Ads": True,
            "Total Ads": len(self._ads),
            "Ads": self._ads,
        }


class FakeTikTokSession:
    """Stands in for requests.Session for the TikTok client.

    Routes by URL: token endpoint, ad query, advertiser query. ``ad_pages`` is a
    queue of ``data`` dicts (each {ads, has_more, search_id}) served per call.
    """

    def __init__(self, token="TT_TOKEN", ad_pages=None, advertisers=None):
        self.token = token
        self.ad_pages = list(ad_pages) if ad_pages is not None else [
            {"ads": [tiktok_ad()], "has_more": False, "search_id": "sid1"}
        ]
        self.advertisers = advertisers if advertisers is not None else [tiktok_advertiser()]
        self.calls = []

    def post(self, url, data=None, json=None, headers=None, params=None, timeout=None):
        self.calls.append({"url": url, "data": data, "json": json, "params": params})
        if url.endswith("/oauth/token/"):
            return FakeResponse(
                {"access_token": self.token, "expires_in": 7200, "token_type": "Bearer"}
            )
        if "advertiser/query" in url:
            return FakeResponse({"data": {"advertisers": self.advertisers}, "error": {"code": "ok"}})
        if "ad/query" in url:
            page = self.ad_pages.pop(0) if self.ad_pages else {"ads": [], "has_more": False}
            return FakeResponse({"data": page, "error": {"code": "ok"}})
        return FakeResponse({"error": {"code": "not_found", "message": url}}, 404)

    def close(self):
        pass


def tiktok_ad():
    return {
        "ad": {
            "id": 1923845247192304,
            "first_shown_date": "20260101",
            "last_shown_date": "20260115",
            "status": "active",
            "videos": [{"url": "https://v.tiktok.example/1.mp4"}],
            "image_urls": ["https://i.tiktok.example/1.jpg"],
            "reach": {"unique_users_seen": "11K"},
        },
        "advertiser": {
            "business_id": 3847236290405,
            "business_name": "Acme Games",
            "paid_for_by": "Acme Inc",
        },
    }


def tiktok_advertiser():
    return {"business_id": 3847236290405, "business_name": "Acme Games", "country_code": "FR"}


class FakeGoogleSession:
    """Stands in for requests.Session for the Google Ads Transparency client.

    Routes by RPC endpoint substring; serves canned protobuf-JSON responses.
    """

    def __init__(self, suggestions=None, creatives=None):
        self.suggestions = suggestions if suggestions is not None else google_suggestions()
        self.creatives = creatives if creatives is not None else google_creatives()
        self.headers = {}
        self.calls = []

    def post(self, url, params=None, data=None, timeout=None):
        self.calls.append({"url": url, "params": params, "data": data})
        if "SearchSuggestions" in url:
            return FakeResponse({"1": self.suggestions})
        if "SearchCreatives" in url:
            return FakeResponse({"1": self.creatives, "4": 1, "5": "tok"})
        if "GetCreativeById" in url:
            return FakeResponse({"1": "AR123", "2": "CR456"})
        return FakeResponse({}, 404)


def google_suggestions():
    return [
        {"1": {"1": "Nike", "2": "AR13536189912721653761", "3": "US"}},
        {"1": {"1": "Nike Store", "2": "AR00337221161131704321", "3": "GB"}},
    ]


def google_creatives():
    return [
        {
            "1": "AR13536189912721653761",
            "2": "CR17154964773184471041",
            "3": {"1": {"4": "https://displayads.example/preview?creativeId=1"}},
            "4": 2,
            "6": {"1": "1773840213"},
            "7": {"1": "1780567174"},
            "12": "Nike",
            "13": 9,
        },
        {
            "1": "AR13536189912721653761",
            "2": "CR04976912041366257665",
            "3": {"1": {}},
            "4": 3,
            "6": {"1": "1772000000"},
            "12": "Nike",
        },
    ]


class _HtmlResponse:
    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code


class FakeLinkedInSession:
    """Stands in for requests.Session for the LinkedIn client (serves HTML)."""

    def __init__(self, search_html=None, detail_html=None):
        self.search_html = search_html if search_html is not None else linkedin_search_html()
        self.detail_html = detail_html if detail_html is not None else linkedin_detail_html()
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params})
        if "/search" in url:
            return _HtmlResponse(self.search_html)
        if "/detail/" in url:
            return _HtmlResponse(self.detail_html)
        return _HtmlResponse("", 404)


def linkedin_search_html():
    return """
    <html><body>
      <ul class="search-results-container">
      <li class="search-result-item">
        <div class="ad-preview" data-creative-type="SPONSORED_STATUS_UPDATE">
        <div class="base-ad-preview-card relative sponsored-status-update-preview" aria-label="Acme Corp, Single Image Ad, View details">
          <p class="commentary__content text-sm">Ad one about <b>software</b> tooling&hellip;</p>
          <a href="/ad-library/detail/111" data-tracking-control-name="ad_library_view_ad_detail">View ad detail</a>
        </div></div>
      </li>
      <li class="search-result-item">
        <div class="ad-preview" data-creative-type="SPONSORED_VIDEO">
        <div class="base-ad-preview-card relative sponsored-status-update-preview" aria-label="Beta LLC, Video Ad, View details">
          <p class="commentary__content text-sm">Ad two about clouds</p>
          <a href="/ad-library/detail/222" data-tracking-control-name="ad_library_view_ad_detail">View ad detail</a>
        </div></div>
      </li>
      </ul>
    </body></html>
    """


def linkedin_detail_html():
    return """
    <html><body>
      <a aria-label="View organization page for Acme Corp">Acme Corp</a>
      <p class="about-ad__paying-entity text-sm">Paid for by Acme Holdings Inc</p>
      <p class="commentary__content">Full ad one text about software tooling and more.</p>
    </body></html>
    """


class _SnapResponse:
    def __init__(self, content, status_code=200):
        self.content = content
        self.status_code = status_code


class FakeSnapSession:
    """Serves a canned PoliticalAds.zip for the Snapchat client."""

    def __init__(self, content=None, status_code=200):
        self.content = content if content is not None else snapchat_zip_bytes()
        self.status_code = status_code
        self.calls = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        return _SnapResponse(self.content, self.status_code)


def snapchat_zip_bytes():
    import csv as _csv
    import io as _io
    import zipfile as _zip

    cols = ["ADID", "CreativeUrl", "Currency Code", "Spend", "Impressions",
            "StartDate", "EndDate", "OrganizationName", "BillingAddress",
            "PayingAdvertiserName", "CommitteeName", "CandidateBallotInformation",
            "DisclosureNameOfCommittee", "AdvertisingJurisdiction", "CountryCode",
            "CreativeProperties"]
    buf = _io.StringIO()
    w = _csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    w.writerow({
        "ADID": "AD1", "CreativeUrl": "https://snap.example/asset1",
        "Currency Code": "USD", "Spend": "41", "Impressions": "1000",
        "StartDate": "2026/06/01 12:00:00Z", "EndDate": "2026/06/12 22:00:00Z",
        "OrganizationName": "Cornerstone Marketing Strategies, LLC",
        "BillingAddress": "1 Main St, Springfield",
        "PayingAdvertiserName": "Cornerstone", "CandidateBallotInformation": "Vote Yes on 5",
        "CountryCode": "united states",
    })
    w.writerow({
        "ADID": "AD2", "CreativeUrl": "https://snap.example/asset2",
        "Currency Code": "USD", "Spend": "120", "Impressions": "5000",
        "StartDate": "2026/05/02 00:00:00Z", "EndDate": "2026/05/20 00:00:00Z",
        "OrganizationName": "Green Future PAC", "BillingAddress": "9 Oak Ave",
        "PayingAdvertiserName": "Green Future", "CandidateBallotInformation": "climate action now",
        "CountryCode": "united states",
        "CreativeProperties": "web_view_url:https://news.example/article/putin-policy",
    })
    zbuf = _io.BytesIO()
    with _zip.ZipFile(zbuf, "w") as z:
        z.writestr("PoliticalAds.csv", buf.getvalue())
        z.writestr("readme.txt", "sample")
    return zbuf.getvalue()


class _XResp:
    def __init__(self, payload=None, text=None, status_code=200):
        self._payload = payload
        self.text = text if text is not None else (json.dumps(payload) if payload is not None else "")
        self.status_code = status_code

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class _XCookieJar:
    def __init__(self):
        self._d = {"ct0": "fakecsrf"}

    def set(self, name, value, **kwargs):
        self._d[name] = value

    def get(self, name, default=None):
        return self._d.get(name, default)


class FakeXSession:
    """Mocks the full X Ads Repository flow (user-search -> export -> CSV)."""

    def __init__(self, csv_text=None):
        self.headers = {}
        self.cookies = _XCookieJar()
        self.csv_text = csv_text if csv_text is not None else x_sample_csv()
        self.calls = []

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        self.calls.append(("POST", url))
        if "user-search" in url:
            return _XResp({"id_str": "415859364", "name": "Nike", "screen_name": "Nike"})
        if "ads-search" in url:
            return _XResp({"ads": []})
        if "CreateExportReportMutation" in url:
            return _XResp({"data": {"create_digital_services_act_export_insert": {"export_id": "EXP1"}}})
        return _XResp({}, status_code=404)

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(("GET", url))
        if "GetExportReportStatusQuery" in url:
            return _XResp({"data": {"digital_services_act_export_status": {
                "export_status": "Finished",
                "export_download_url": "ton.twitter.com/ads-repository/ads-repository/EXP1.csv",
            }}})
        if url.endswith(".csv"):
            return _XResp(text=self.csv_text)
        return _XResp({}, status_code=404)


def x_sample_csv():
    # Real column header confirmed from a live export.
    return (
        "Advertiser Name,Funding Entity,Creative,Start date,End Date,"
        "Targeted Segments,Excluded Targeting Segments,Impressions,Reach,"
        "Facts And Circumstances Of Removal,Enforcement Action,Statement Of Reason\r\n"
        'Nike,Nike Inc,"Just do it — new drop",2026-05-01,2026-05-10,'
        '"Sports; DE","",12000,8000,,,\r\n'
    )


def default_scraper_ads():
    return [
        {
            "Ad Link": "https://www.facebook.com/ads/library/?id=42",
            "Ad Archive Id": "42",
            "Ad Format": "image",
            "Page Id": "116812033038668",
            "Page Name": "Noticaribe",
            "Ad Title": "Campaign headline",
            "Ad Body": "Visit our site",
            "Ad Image": {
                "original_image_url": "https://img.example/1.jpg",
                "resized_image_url": "https://img.example/1_small.jpg",
            },
            "Ad Video": {"video_hd_url": None, "video_sd_url": None},
            "Email": "marca@noticaribepeninsular.com.mx",
            "Phone": "+525583686255",
            "Website": "https://noticaribepeninsular.com.mx/",
            "Address": None,
        },
        {
            "Ad Link": "https://www.facebook.com/ads/library/?id=43",
            "Ad Archive Id": "43",
            "Ad Format": "video",
            "Ad Title": "Second ad",
            "Ad Body": "Call us today",
            "Ad Image": {"original_image_url": None, "resized_image_url": None},
            "Ad Video": {
                "video_hd_url": "https://vid.example/hd.mp4",
                "video_sd_url": None,
                "video_preview_image_url": "https://vid.example/preview.jpg",
            },
            "Email": "noticaribe2018@gmail.com",
            "Phone": "+529984287875",
            "Website": "https://facebook.com/NoticaribeInfo",
            "Address": None,
        },
    ]
