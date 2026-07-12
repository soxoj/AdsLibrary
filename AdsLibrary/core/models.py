"""Platform-agnostic data models shared by every ad source.

These are the normalized shapes every :class:`~AdsLibrary.core.base.AdSource`
adapter maps its raw payloads into, so callers can treat Meta / Google / TikTok /
LinkedIn / ... uniformly. Each model keeps a ``raw`` escape hatch with the
original platform payload for anything not captured here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Iterable, Optional


class Platform(str, Enum):
    META = "meta"
    GOOGLE = "google"
    TIKTOK = "tiktok"
    LINKEDIN = "linkedin"
    SNAPCHAT = "snapchat"
    X = "x"


class ActiveStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    ALL = "ALL"


@dataclass
class Contacts:
    """Contact details mined from (or attached to) an ad."""

    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    websites: list[str] = field(default_factory=list)
    addresses: list[str] = field(default_factory=list)

    def merge(self, other: "Contacts") -> "Contacts":
        return Contacts(
            emails=_dedupe(self.emails + other.emails),
            phones=_dedupe(self.phones + other.phones),
            websites=_dedupe(self.websites + other.websites),
            addresses=_dedupe(self.addresses + other.addresses),
        )

    def is_empty(self) -> bool:
        return not (self.emails or self.phones or self.websites or self.addresses)


@dataclass
class Metrics:
    """Performance / delivery numbers. Sparsely populated; platform-dependent.

    Values are kept as-is from the source (e.g. Meta returns spend/impressions
    as ``{"lower_bound", "upper_bound"}`` range dicts, not exact numbers).
    """

    spend: Any = None
    impressions: Any = None
    reach: Optional[int] = None
    currency: Optional[str] = None


@dataclass
class Creative:
    """A single creative variation within an ad."""

    title: Optional[str] = None
    body: Optional[str] = None
    caption: Optional[str] = None
    description: Optional[str] = None
    cta_type: Optional[str] = None
    images: list[str] = field(default_factory=list)
    videos: list[str] = field(default_factory=list)

    def text(self) -> str:
        parts = [self.title, self.body, self.caption, self.description]
        return "\n".join(p for p in parts if p)


@dataclass
class Advertiser:
    """The entity running an ad (page / company / account)."""

    id: Optional[str] = None
    name: Optional[str] = None
    url: Optional[str] = None
    platform: Optional[Platform] = None
    verified: Optional[bool] = None
    raw: dict = field(default_factory=dict, repr=False)


@dataclass
class Ad:
    """A normalized advertisement from any platform."""

    platform: Platform
    id: Optional[str] = None
    url: Optional[str] = None
    advertiser: Optional[Advertiser] = None
    creatives: list[Creative] = field(default_factory=list)
    contacts: Contacts = field(default_factory=Contacts)
    metrics: Optional[Metrics] = None
    start_date: Optional[str] = None
    stop_date: Optional[str] = None
    active: Optional[bool] = None
    countries: list[str] = field(default_factory=list)
    publisher_platforms: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def title(self) -> Optional[str]:
        return self.creatives[0].title if self.creatives else None

    @property
    def body(self) -> Optional[str]:
        return self.creatives[0].body if self.creatives else None

    def text(self) -> str:
        """All creative text concatenated (handy for keyword/contact mining)."""
        return "\n".join(c.text() for c in self.creatives if c.text())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["platform"] = self.platform.value
        d.pop("raw", None)
        return d


@dataclass
class AdQuery:
    """A platform-agnostic search request.

    Each :class:`AdSource` translates the fields it supports and declares the
    rest via :class:`SourceCapabilities` (asking for an unsupported field raises
    ``UnsupportedCapability`` rather than silently returning wrong results).
    """

    keyword: Optional[str] = None
    advertiser_ids: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=lambda: ["ALL"])
    active_status: ActiveStatus = ActiveStatus.ALL
    date_min: Optional[str] = None  # YYYY-MM-DD
    date_max: Optional[str] = None  # YYYY-MM-DD
    media_type: Optional[str] = None  # ALL | IMAGE | VIDEO | MEME | NONE
    publisher_platforms: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    political: bool = False  # request the political/issue corpus where it differs
    exact: bool = False  # exact-phrase keyword match where supported
    limit: Optional[int] = None  # max ads to return overall

    def __post_init__(self):
        # Allow plain strings for ergonomics.
        if isinstance(self.active_status, str):
            self.active_status = ActiveStatus(self.active_status)


def _dedupe(items: Iterable[str]) -> list[str]:
    seen, out = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out
