"""X (Twitter) Ads Repository client — reverse-engineered, no login required.

X has no public ad API. The DSA "Ads repository" web app
(ads.x.com/ads-repository) exposes these internal endpoints, and — perhaps
surprisingly — the whole flow works with a plain **guest session** (no X login):

  1. warm up: GET ads.x.com/ads-repository            -> sets guest_id + ct0 cookies
  2. POST ads.x.com/ads-repository/api/user-search     {screenName} -> advertiser
  3. POST api.x.com/graphql/<id>/CreateExportReportMutation         -> export_id
     (cookies + x-csrf-token=ct0, NO bearer)
  4. GET  api.x.com/graphql/<id>/GetExportReportStatusQuery         -> status
     (cookies + x-csrf-token=ct0 + WEB bearer; poll until "Finished")
  5. GET  the export CSV (public) -> the ad rows

The export takes a while to build (often minutes). Coverage is EU-only and the
repository is known to be sparse.

CSV columns (confirmed): Advertiser Name, Funding Entity, Creative, Start date,
End Date, Targeted Segments, Excluded Targeting Segments, Impressions, Reach,
Facts And Circumstances Of Removal, Enforcement Action, Statement Of Reason.
"""

import csv
import io
import json
import secrets
import time

import requests

# Public web-app bearer (not a secret) — required only by the status query.
WEB_BEARER = (
    "AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs="
    "1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)


class XAdsRepositoryError(Exception):
    """Raised when an Ads Repository request fails."""


class XAdsRepositoryClient:
    WARMUP_URL = "https://ads.x.com/ads-repository"
    USER_SEARCH_URL = "https://ads.x.com/ads-repository/api/user-search"
    ADS_SEARCH_URL = "https://ads.x.com/ads-repository/api/ads-search"
    CREATE_EXPORT_URL = "https://api.x.com/graphql/e9OJa7fJKHtHftkNzcRkzw/CreateExportReportMutation"
    EXPORT_STATUS_URL = "https://api.x.com/graphql/0RTLTx4DunPS6rVj-1cLCg/GetExportReportStatusQuery"
    CREATE_EXPORT_QUERY_ID = "e9OJa7fJKHtHftkNzcRkzw"

    def __init__(self, timeout=30, session=None, export_timeout=240, poll_interval=3.0):
        self.timeout = timeout
        self.export_timeout = export_timeout
        self.poll_interval = poll_interval
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
            ),
            "Content-Type": "application/json",
        })
        self._warmed = False

    # ------------------------------------------------------------------ #
    # Session / headers                                                  #
    # ------------------------------------------------------------------ #
    def _ensure_warm(self):
        if self._warmed:
            return
        try:
            self.session.get(self.WARMUP_URL, timeout=self.timeout)
        except requests.RequestException:
            pass
        self._warmed = True

    def _csrf(self):
        """Return the ct0 CSRF token, self-generating one if the warmup didn't."""
        self._ensure_warm()
        ct0 = self.session.cookies.get("ct0")
        if not ct0:
            ct0 = secrets.token_hex(16)
            self.session.cookies.set("ct0", ct0, domain=".x.com")
        return ct0

    def _headers(self, with_bearer=False, referer="https://ads.x.com/"):
        headers = {
            "x-csrf-token": self._csrf(),
            "Origin": "https://ads.x.com",
            "Referer": referer,
            "Content-Type": "application/json",
        }
        if with_bearer:
            headers["Authorization"] = f"Bearer {WEB_BEARER}"
        return headers

    # ------------------------------------------------------------------ #
    # Endpoints                                                          #
    # ------------------------------------------------------------------ #
    def search_advertiser(self, screen_name):
        """Resolve an @handle to its advertiser record (id, name)."""
        resp = self.session.post(
            self.USER_SEARCH_URL, json={"screenName": screen_name},
            headers=self._headers(referer="https://ads.x.com/ads-repository"),
            timeout=self.timeout,
        )
        if resp.status_code != 200:
            raise XAdsRepositoryError(f"user-search HTTP {resp.status_code}")
        data = resp.json()
        return data if data.get("id_str") else None

    def ads_search(self, user_id, countries, start_date, end_date):
        """Preview check (usually empty; the real data comes from the export)."""
        resp = self.session.post(
            self.ADS_SEARCH_URL,
            json={"userId": int(user_id), "countries": list(countries),
                  "startDate": start_date, "endDate": end_date},
            headers=self._headers(referer="https://ads.x.com/ads-repository"),
            timeout=self.timeout,
        )
        if resp.status_code != 200:
            raise XAdsRepositoryError(f"ads-search HTTP {resp.status_code}")
        return resp.json().get("ads", [])

    def create_export(self, user_id, geo_location, start_date, end_date):
        """Kick off a CSV export report; returns its export_id. (No bearer.)"""
        body = {
            "queryId": self.CREATE_EXPORT_QUERY_ID,
            "variables": {
                "user": str(user_id),
                "geoLocation": geo_location,
                "deliveryRange": {"start_date": start_date, "end_date": end_date},
            },
        }
        resp = self.session.post(self.CREATE_EXPORT_URL, data=json.dumps(body),
                                 headers=self._headers(), timeout=self.timeout)
        payload = self._graphql_json(resp)
        try:
            return payload["data"]["create_digital_services_act_export_insert"]["export_id"]
        except (KeyError, TypeError):
            raise XAdsRepositoryError(f"Unexpected create_export response: {str(payload)[:200]}")

    def export_status(self, export_id):
        """Poll one export's status (needs the bearer)."""
        resp = self.session.get(
            self.EXPORT_STATUS_URL,
            params={"variables": json.dumps({"exportId": str(export_id)})},
            headers=self._headers(with_bearer=True), timeout=self.timeout,
        )
        payload = self._graphql_json(resp)
        try:
            return payload["data"]["digital_services_act_export_status"]
        except (KeyError, TypeError):
            raise XAdsRepositoryError(f"Unexpected status response: {str(payload)[:200]}")

    def wait_for_export(self, export_id):
        """Poll until the export is Finished; return its download URL."""
        waited = 0.0
        while waited < self.export_timeout:
            status = self.export_status(export_id)
            if status.get("export_status") == "Finished":
                url = status.get("export_download_url") or ""
                return url if url.startswith("http") else f"https://{url}"
            time.sleep(self.poll_interval)
            waited += self.poll_interval
        raise XAdsRepositoryError(
            f"Export {export_id} not finished within {self.export_timeout}s"
        )

    def download_csv(self, url):
        """Download the export CSV and return it as a list of row dicts."""
        resp = self.session.get(url, timeout=self.timeout)
        if resp.status_code != 200:
            raise XAdsRepositoryError(f"CSV download HTTP {resp.status_code}")
        return list(csv.DictReader(io.StringIO(resp.text)))

    def search_ads(self, screen_name, geo_location, start_date, end_date):
        """Full flow: resolve handle -> export CSV -> parsed rows."""
        advertiser = self.search_advertiser(screen_name)
        if not advertiser:
            return []
        export_id = self.create_export(
            advertiser["id_str"], geo_location, start_date, end_date
        )
        url = self.wait_for_export(export_id)
        return self.download_csv(url)

    @staticmethod
    def _graphql_json(resp):
        try:
            payload = resp.json()
        except ValueError:
            raise XAdsRepositoryError(f"Non-JSON response (HTTP {resp.status_code})")
        if isinstance(payload, dict) and payload.get("errors"):
            raise XAdsRepositoryError(str(payload["errors"])[:300])
        if resp.status_code != 200:
            raise XAdsRepositoryError(f"HTTP {resp.status_code}: {str(payload)[:200]}")
        return payload
