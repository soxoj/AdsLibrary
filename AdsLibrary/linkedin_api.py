"""LinkedIn Ad Library client (public web, no auth).

LinkedIn has no official ad-library API, but the Ad Library web pages are
server-rendered and public, so we parse them directly. Unlike Google, LinkedIn
**does** support free-text keyword search.

  * ``search_ads(keyword=...)`` -> ads matching the keyword (first page)
  * ``get_ad_detail(ad_id)``    -> richer fields for one ad (advertiser, payer)

Search cards carry a truncated commentary preview; the detail page has the full
text plus the advertiser and "Paid for by" entity.
"""

import html as _html
import re

import requests


class LinkedInAdLibraryError(Exception):
    """Raised when an Ad Library page request fails."""


class LinkedInAdLibraryClient:
    BASE_URL = "https://www.linkedin.com/ad-library"

    def __init__(self, timeout=30, session=None):
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })

    # ------------------------------------------------------------------ #
    # Low-level                                                          #
    # ------------------------------------------------------------------ #
    def _get(self, path, params=None):
        resp = self.session.get(f"{self.BASE_URL}{path}", params=params, timeout=self.timeout)
        if resp.status_code != 200:
            raise LinkedInAdLibraryError(
                f"HTTP {resp.status_code} for {path} ({resp.text[:120]})"
            )
        return resp.text

    # ------------------------------------------------------------------ #
    # Public API                                                         #
    # ------------------------------------------------------------------ #
    def search_ads(self, keyword=None, company_name=None, limit=None):
        """Search ads by keyword (or company name). Returns parsed ad dicts."""
        params = {}
        if keyword:
            params["keyword"] = keyword
        if company_name:
            params["companyName"] = company_name
        if not params:
            raise ValueError("keyword or company_name is required")
        ads = self.parse_search(self._get("/search", params=params))
        return ads[:limit] if limit else ads

    def get_ad_detail(self, ad_id):
        """Fetch and parse a single ad's detail page."""
        html = self._get(f"/detail/{ad_id}")
        paying = _find_last(r'about-ad__paying-entity[^>]*>(.*?)</p>', html)
        if paying and paying.lower().startswith("paid for by"):
            paying = paying[len("paid for by"):].strip()
        return {
            "ad_id": str(ad_id),
            "detail_url": f"{self.BASE_URL}/detail/{ad_id}",
            "advertiser": _find_last(r'aria-label="View organization page for ([^"]+)"', html),
            "paying_entity": paying,
            "text": _find_last(r'commentary__content[^>]*>(.*?)</p>', html, flags=re.S),
        }

    # ------------------------------------------------------------------ #
    # Parsing                                                            #
    # ------------------------------------------------------------------ #
    @staticmethod
    def parse_search(html_text):
        """Extract ad cards from a search results page.

        For each ``/ad-library/detail/<id>`` link we take the advertiser and
        commentary that immediately precede it (the last match in the window),
        which scopes them to that card.
        """
        ads = []
        seen = set()
        for m in re.finditer(r"/ad-library/detail/(\d+)", html_text):
            ad_id = m.group(1)
            if ad_id in seen:
                continue
            seen.add(ad_id)
            window = html_text[max(0, m.start() - 3000):m.start()]
            ads.append({
                "ad_id": ad_id,
                "detail_url": f"https://www.linkedin.com/ad-library/detail/{ad_id}",
                # The card container is aria-label="<Advertiser>, <Ad type>, View details"
                "advertiser": _find_last(
                    r'base-ad-preview-card[^>]*?aria-label="([^",]+)', window
                ),
                "format": _find_last(r'data-creative-type="([^"]+)"', window),
                "text": _find_last(
                    r'commentary__content[^>]*>(.*?)</p>', window, flags=re.S
                ),
            })
        return ads


def _find_last(pattern, text, flags=0):
    """Return the cleaned last regex match (closest to a card's detail link)."""
    matches = re.findall(pattern, text, flags)
    return _clean(matches[-1]) if matches else None


def _clean(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    return re.sub(r"\s+", " ", s).strip() or None
