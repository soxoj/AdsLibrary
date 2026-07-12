"""Official Meta Ad Library Graph API client.

Unlike the scraping-based :class:`FacebookAdsLibrary` (which hits the internal
async endpoints and searches *by page*), this module wraps Meta's **official**
Graph API endpoint ``/{version}/ads_archive``. It supports true keyword search
(``search_terms``) and the full documented parameter / field surface.

Important scope notes (Meta policy, not a code limitation):
  * ``ad_type=ALL`` returns *all* commercial ads only for ads delivered to the
    EU/UK. Outside the EU, broad keyword search is effectively limited to
    political & issue ads (``ad_type=POLITICAL_AND_ISSUE_ADS``).
  * Spend / impressions / demographics are only populated for political ads.
  * EU reach / beneficiary-payer / targeting fields are only populated for ads
    delivered to the EU.

Authentication: a Meta developer app + an access token are required. Pass the
token explicitly or set the ``META_ACCESS_TOKEN`` environment variable.

Docs: https://developers.facebook.com/docs/graph-api/reference/ads_archive/
"""

import os
import re
import json
import time
import requests


class MetaAdLibraryError(Exception):
    """Raised when the Graph API returns an error payload."""

    def __init__(self, message, code=None, error_type=None, subcode=None, fbtrace_id=None):
        super().__init__(message)
        self.code = code
        self.error_type = error_type
        self.subcode = subcode
        self.fbtrace_id = fbtrace_id


class MetaAdLibraryGraphAPI:
    BASE_URL = "https://graph.facebook.com"
    DEFAULT_VERSION = "v23.0"
    ENDPOINT = "ads_archive"

    # --- Enum values (validated client-side to fail fast) -----------------
    AD_TYPES = {
        "ALL",
        "EMPLOYMENT_ADS",
        "FINANCIAL_PRODUCTS_AND_SERVICES_ADS",
        "HOUSING_ADS",
        "POLITICAL_AND_ISSUE_ADS",
    }
    AD_ACTIVE_STATUSES = {"ACTIVE", "ALL", "INACTIVE"}
    MEDIA_TYPES = {"ALL", "IMAGE", "MEME", "VIDEO", "NONE"}
    SEARCH_TYPES = {"KEYWORD_UNORDERED", "KEYWORD_EXACT_PHRASE"}
    PUBLISHER_PLATFORMS = {
        "FACEBOOK",
        "INSTAGRAM",
        "AUDIENCE_NETWORK",
        "MESSENGER",
        "WHATSAPP",
        "OCULUS",
        "THREADS",
    }
    ESTIMATED_AUDIENCE_SIZES = {
        100, 1000, 5000, 10000, 50000, 100000, 500000, 1000000,
    }

    # Parameters that must be serialized as JSON arrays for the Graph API.
    _ARRAY_PARAMS = {
        "ad_reached_countries",
        "publisher_platforms",
        "languages",
        "bylines",
        "delivery_by_region",
        "search_page_ids",
    }

    # --- Field groups -----------------------------------------------------
    # Available regardless of ad type / region.
    CORE_FIELDS = [
        "id",
        "ad_snapshot_url",
        "page_id",
        "page_name",
        "ad_delivery_start_time",
        "ad_delivery_stop_time",
        "ad_creative_bodies",
        "ad_creative_link_titles",
        "ad_creative_link_captions",
        "ad_creative_link_descriptions",
        "publisher_platforms",
        "languages",
    ]
    # Only populated for ads delivered to the EU/UK.
    EU_FIELDS = [
        "eu_total_reach",
        "beneficiary_payers",
        "age_country_gender_reach_breakdown",
        "target_ages",
        "target_gender",
        "target_locations",
    ]
    # Only populated for political & issue ads.
    POLITICAL_FIELDS = [
        "ad_creation_time",
        "bylines",
        "currency",
        "spend",
        "impressions",
        "estimated_audience_size",
        "demographic_distribution",
        "delivery_by_region",
    ]
    # Everything (use with care; may error for some ad_type/region combos).
    ALL_FIELDS = CORE_FIELDS + EU_FIELDS + POLITICAL_FIELDS

    # Rate-limit / transient error codes worth retrying.
    _RETRY_CODES = {1, 2, 4, 17, 32, 341, 613}

    def __init__(
        self,
        access_token=None,
        version=None,
        timeout=30,
        max_retries=3,
        retry_backoff=2.0,
        session=None,
    ):
        self.access_token = access_token or os.environ.get("META_ACCESS_TOKEN")
        if not self.access_token:
            raise ValueError(
                "A Meta access token is required. Pass access_token=... or set "
                "the META_ACCESS_TOKEN environment variable."
            )
        self.version = version or self.DEFAULT_VERSION
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self.session = session or requests.Session()

    # ------------------------------------------------------------------ #
    # Low-level request / pagination                                     #
    # ------------------------------------------------------------------ #
    @property
    def url(self):
        return f"{self.BASE_URL}/{self.version}/{self.ENDPOINT}"

    def _serialize_params(self, params):
        """Drop None values, JSON-encode array params, join fields."""
        out = {}
        for key, value in params.items():
            if value is None:
                continue
            if key == "fields":
                out[key] = value if isinstance(value, str) else ",".join(value)
            elif key in self._ARRAY_PARAMS and isinstance(value, (list, tuple, set)):
                out[key] = json.dumps(list(value))
            else:
                out[key] = value
        out["access_token"] = self.access_token
        return out

    def _handle(self, response):
        try:
            payload = response.json()
        except ValueError:
            raise MetaAdLibraryError(
                f"Non-JSON response (HTTP {response.status_code}): "
                f"{response.text[:300]}"
            )
        if isinstance(payload, dict) and "error" in payload:
            err = payload["error"]
            raise MetaAdLibraryError(
                err.get("message", "Unknown Graph API error"),
                code=err.get("code"),
                error_type=err.get("type"),
                subcode=err.get("error_subcode"),
                fbtrace_id=err.get("fbtrace_id"),
            )
        return payload

    def _get(self, url, params=None):
        """GET with retry/backoff on transient + rate-limit errors."""
        attempt = 0
        while True:
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
                return self._handle(response)
            except MetaAdLibraryError as exc:
                attempt += 1
                if exc.code in self._RETRY_CODES and attempt <= self.max_retries:
                    time.sleep(self.retry_backoff * attempt)
                    continue
                raise
            except requests.RequestException as exc:
                attempt += 1
                if attempt <= self.max_retries:
                    time.sleep(self.retry_backoff * attempt)
                    continue
                raise MetaAdLibraryError(f"Network error: {exc}")

    def iter_ads(self, *, max_results=None, max_pages=None, **params):
        """Yield ads one at a time, transparently following pagination.

        Accepts every public ``search_ads`` keyword; see that method for the
        parameter reference. Use this for large pulls to avoid buffering
        everything in memory.
        """
        serialized = self._serialize_params(params)
        payload = self._get(self.url, params=serialized)

        yielded = 0
        pages = 0
        while True:
            for ad in payload.get("data", []):
                yield ad
                yielded += 1
                if max_results is not None and yielded >= max_results:
                    return
            pages += 1
            if max_pages is not None and pages >= max_pages:
                return
            next_url = (payload.get("paging") or {}).get("next")
            if not next_url:
                return
            # `next` is a fully-formed URL (token + cursor already embedded).
            payload = self._get(next_url)

    # ------------------------------------------------------------------ #
    # Public search API                                                  #
    # ------------------------------------------------------------------ #
    def search_ads(
        self,
        *,
        search_terms=None,
        search_type=None,
        search_page_ids=None,
        ad_reached_countries="ALL",
        ad_type="ALL",
        ad_active_status="ALL",
        media_type=None,
        publisher_platforms=None,
        languages=None,
        ad_delivery_date_min=None,
        ad_delivery_date_max=None,
        bylines=None,
        delivery_by_region=None,
        estimated_audience_size_min=None,
        estimated_audience_size_max=None,
        unmask_removed_content=None,
        fields=None,
        limit=100,
        max_results=None,
        max_pages=None,
    ):
        """Search the Ad Library and return a list of ad dicts.

        At least one of ``search_terms`` or ``search_page_ids`` is required by
        Meta. ``ad_reached_countries`` is always required (defaults to ``ALL``).

        ``fields`` defaults to a sensible set based on ``ad_type``: political
        searches include spend/impressions/demographics, otherwise only the
        core fields (safe everywhere). Pass an explicit list / comma-string, or
        one of the class constants (``ALL_FIELDS``, ``EU_FIELDS`` ...).
        """
        self._validate(
            search_terms=search_terms,
            search_type=search_type,
            search_page_ids=search_page_ids,
            ad_type=ad_type,
            ad_active_status=ad_active_status,
            media_type=media_type,
            publisher_platforms=publisher_platforms,
            estimated_audience_size_min=estimated_audience_size_min,
            estimated_audience_size_max=estimated_audience_size_max,
        )

        if fields is None:
            fields = self.default_fields_for(ad_type)

        params = {
            "search_terms": search_terms,
            "search_type": search_type,
            "search_page_ids": search_page_ids,
            "ad_reached_countries": ad_reached_countries,
            "ad_type": ad_type,
            "ad_active_status": ad_active_status,
            "media_type": media_type,
            "publisher_platforms": publisher_platforms,
            "languages": languages,
            "ad_delivery_date_min": ad_delivery_date_min,
            "ad_delivery_date_max": ad_delivery_date_max,
            "bylines": bylines,
            "delivery_by_region": delivery_by_region,
            "estimated_audience_size_min": estimated_audience_size_min,
            "estimated_audience_size_max": estimated_audience_size_max,
            "unmask_removed_content": unmask_removed_content,
            "fields": fields,
            "limit": limit,
        }
        return list(
            self.iter_ads(max_results=max_results, max_pages=max_pages, **params)
        )

    def search_by_keyword(self, keyword, *, exact=False, **kwargs):
        """Convenience wrapper for free-text keyword search."""
        kwargs.setdefault(
            "search_type",
            "KEYWORD_EXACT_PHRASE" if exact else "KEYWORD_UNORDERED",
        )
        return self.search_ads(search_terms=keyword, **kwargs)

    def search_by_page(self, page_ids, **kwargs):
        """Search ads run by specific page(s). Accepts an id or a list (max 10)."""
        if not isinstance(page_ids, (list, tuple, set)):
            page_ids = [page_ids]
        page_ids = [str(p) for p in page_ids]
        return self.search_ads(search_page_ids=page_ids, **kwargs)

    def search_political_ads(self, keyword=None, **kwargs):
        """Search political & issue ads (unlocks spend/impressions/demographics)."""
        kwargs.setdefault("fields", self.CORE_FIELDS + self.POLITICAL_FIELDS)
        return self.search_ads(
            search_terms=keyword, ad_type="POLITICAL_AND_ISSUE_ADS", **kwargs
        )

    def search_eu_ads(self, keyword=None, *, countries=None, **kwargs):
        """Search all commercial ads delivered to the EU (full field set)."""
        kwargs.setdefault("fields", self.CORE_FIELDS + self.EU_FIELDS)
        if countries is not None:
            kwargs["ad_reached_countries"] = countries
        return self.search_ads(search_terms=keyword, ad_type="ALL", **kwargs)

    # ------------------------------------------------------------------ #
    # Validation / helpers                                               #
    # ------------------------------------------------------------------ #
    def default_fields_for(self, ad_type):
        if ad_type == "POLITICAL_AND_ISSUE_ADS":
            return self.CORE_FIELDS + self.POLITICAL_FIELDS
        return list(self.CORE_FIELDS)

    def _validate(self, **kw):
        if not kw.get("search_terms") and not kw.get("search_page_ids"):
            raise ValueError("Provide search_terms and/or search_page_ids.")
        if kw.get("search_page_ids") and len(kw["search_page_ids"]) > 10:
            raise ValueError("search_page_ids accepts at most 10 page IDs.")

        self._check_enum("ad_type", kw.get("ad_type"), self.AD_TYPES)
        self._check_enum("ad_active_status", kw.get("ad_active_status"), self.AD_ACTIVE_STATUSES)
        self._check_enum("search_type", kw.get("search_type"), self.SEARCH_TYPES)
        self._check_enum("media_type", kw.get("media_type"), self.MEDIA_TYPES)

        platforms = kw.get("publisher_platforms")
        if platforms:
            for p in platforms:
                self._check_enum("publisher_platforms", p, self.PUBLISHER_PLATFORMS)

        for key in ("estimated_audience_size_min", "estimated_audience_size_max"):
            val = kw.get(key)
            if val is not None and val not in self.ESTIMATED_AUDIENCE_SIZES:
                raise ValueError(
                    f"{key}={val!r} invalid; allowed: "
                    f"{sorted(self.ESTIMATED_AUDIENCE_SIZES)}"
                )

    @staticmethod
    def _check_enum(name, value, allowed):
        if value is not None and value not in allowed:
            raise ValueError(f"{name}={value!r} invalid; allowed: {sorted(allowed)}")

    # ------------------------------------------------------------------ #
    # Normalization & contact extraction (parity with the scraper layer) #
    # ------------------------------------------------------------------ #
    EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    URL_RE = re.compile(r"https?://[^\s)\"'<>]+")
    PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")

    @classmethod
    def _ad_text(cls, ad):
        chunks = []
        for key in (
            "ad_creative_bodies",
            "ad_creative_link_titles",
            "ad_creative_link_captions",
            "ad_creative_link_descriptions",
        ):
            value = ad.get(key)
            if isinstance(value, list):
                chunks.extend(str(v) for v in value)
            elif value:
                chunks.append(str(value))
        return "\n".join(chunks)

    @classmethod
    def extract_contacts(cls, ad):
        """Pull emails / phones / websites out of an ad's creative text."""
        text = cls._ad_text(ad)
        return {
            "emails": sorted(set(cls.EMAIL_RE.findall(text))),
            "phones": sorted(set(m.strip() for m in cls.PHONE_RE.findall(text))),
            "websites": sorted(set(cls.URL_RE.findall(text))),
        }

    @classmethod
    def collect_contacts(cls, ads):
        """Aggregate unique contacts across many ads."""
        emails, phones, websites = set(), set(), set()
        for ad in ads:
            found = cls.extract_contacts(ad)
            emails.update(found["emails"])
            phones.update(found["phones"])
            websites.update(found["websites"])
        return {
            "emails": sorted(emails),
            "phones": sorted(phones),
            "websites": sorted(websites),
        }

    @staticmethod
    def simplify_ad(ad):
        """Flatten an ad into a compact, platform-agnostic record.

        Useful as the bridge to a future multi-platform ``Ad`` model.
        """
        def first(value):
            if isinstance(value, list):
                return value[0] if value else None
            return value

        return {
            "id": ad.get("id"),
            "page_id": ad.get("page_id"),
            "page_name": ad.get("page_name"),
            "snapshot_url": ad.get("ad_snapshot_url"),
            "title": first(ad.get("ad_creative_link_titles")),
            "body": first(ad.get("ad_creative_bodies")),
            "caption": first(ad.get("ad_creative_link_captions")),
            "start_time": ad.get("ad_delivery_start_time"),
            "stop_time": ad.get("ad_delivery_stop_time"),
            "platforms": ad.get("publisher_platforms"),
            "languages": ad.get("languages"),
            "spend": ad.get("spend"),
            "impressions": ad.get("impressions"),
            "currency": ad.get("currency"),
            "eu_total_reach": ad.get("eu_total_reach"),
        }

    def __del__(self):
        try:
            self.session.close()
        except Exception:
            pass


if __name__ == "__main__":
    from pprint import pprint

    api = MetaAdLibraryGraphAPI()  # reads META_ACCESS_TOKEN

    # Keyword search (commercial ads -> EU only; political ads -> worldwide).
    ads = api.search_political_ads(
        "climate",
        ad_reached_countries=["US"],
        max_results=10,
    )
    print(f"Fetched {len(ads)} ads")
    for ad in ads[:3]:
        pprint(api.simplify_ad(ad))

    pprint(api.collect_contacts(ads))
