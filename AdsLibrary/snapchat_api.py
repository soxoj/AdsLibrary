"""Snapchat Political Ads Library client (public CSV dumps, no auth).

Snapchat has no commercial ad library — only a **political/issue/advocacy** ads
library, published as yearly CSV dumps (updated daily for the current year):

    https://storage.googleapis.com/ad-manager-political-ads-dump/political/<YEAR>/PoliticalAds.zip

There is no per-ad creative text (only a ``CreativeUrl`` asset link), so keyword
search matches the ad's metadata (organization / committee / candidate /
jurisdiction), not creative copy. The dump does include spend, impressions and a
billing address.
"""

import csv
import io
import zipfile
from datetime import datetime, timezone

import requests


class SnapchatPoliticalAdsError(Exception):
    """Raised when a dump download/parse fails."""


class SnapchatPoliticalAdsClient:
    DUMP_URL = (
        "https://storage.googleapis.com/ad-manager-political-ads-dump"
        "/political/{year}/PoliticalAds.zip"
    )
    # Free-text fields searched by keyword. There is no creative text, but
    # CreativeProperties holds the landing-page URL, which often carries the
    # actual topic (e.g. a news article slug), so it is searched too.
    TEXT_FIELDS = [
        "OrganizationName",
        "PayingAdvertiserName",
        "CommitteeName",
        "CandidateBallotInformation",
        "DisclosureNameOfCommittee",
        "AdvertisingJurisdiction",
        "CreativeProperties",
    ]

    def __init__(self, timeout=90, session=None):
        self.timeout = timeout
        self.session = session or requests.Session()
        self._cache = {}  # year -> list[dict]

    def load_year(self, year):
        """Download (once, cached) and parse a year's dump into row dicts."""
        year = int(year)
        if year in self._cache:
            return self._cache[year]
        url = self.DUMP_URL.format(year=year)
        resp = self.session.get(url, timeout=self.timeout)
        status = getattr(resp, "status_code", 200)
        if status != 200:
            raise SnapchatPoliticalAdsError(f"HTTP {status} for {url}")
        rows = self._parse_zip(resp.content)
        self._cache[year] = rows
        return rows

    @staticmethod
    def _parse_zip(content):
        try:
            z = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise SnapchatPoliticalAdsError(f"Invalid zip: {exc}")
        names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not names:
            raise SnapchatPoliticalAdsError("No CSV in dump")
        with z.open(names[0]) as f:
            return list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")))

    def search(self, keyword=None, advertiser=None, years=None, limit=None):
        """Filter dump rows by keyword (metadata) and/or advertiser name."""
        years = years or [_current_year()]
        kw = keyword.lower() if keyword else None
        adv = advertiser.lower() if advertiser else None
        out = []
        for year in years:
            for row in self.load_year(year):
                if kw and kw not in self._haystack(row):
                    continue
                if adv and adv not in (
                    (row.get("OrganizationName") or "")
                    + " " + (row.get("PayingAdvertiserName") or "")
                ).lower():
                    continue
                out.append(row)
                if limit and len(out) >= limit:
                    return out
        return out

    def _haystack(self, row):
        return " ".join((row.get(f) or "") for f in self.TEXT_FIELDS).lower()


def _current_year():
    return datetime.now(timezone.utc).year
