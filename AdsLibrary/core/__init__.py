"""Core abstractions shared across all ad-library platform adapters."""

from AdsLibrary.core.base import (
    AdSource,
    AdSourceError,
    SourceCapabilities,
    UnsupportedCapability,
)
from AdsLibrary.core.models import (
    ActiveStatus,
    Ad,
    AdQuery,
    Advertiser,
    Contacts,
    Creative,
    Metrics,
    Platform,
)

__all__ = [
    "AdSource",
    "AdSourceError",
    "SourceCapabilities",
    "UnsupportedCapability",
    "ActiveStatus",
    "Ad",
    "AdQuery",
    "Advertiser",
    "Contacts",
    "Creative",
    "Metrics",
    "Platform",
]
