from AdsLibrary.main import FacebookAdsLibrary
from AdsLibrary.graph_api import MetaAdLibraryGraphAPI, MetaAdLibraryError
from AdsLibrary.tiktok_api import TikTokCommercialContentAPI, TikTokAPIError
from AdsLibrary.google_api import (
    GoogleAdsTransparencyClient,
    GoogleAdsTransparencyError,
)
from AdsLibrary.linkedin_api import (
    LinkedInAdLibraryClient,
    LinkedInAdLibraryError,
)
from AdsLibrary.snapchat_api import (
    SnapchatPoliticalAdsClient,
    SnapchatPoliticalAdsError,
)
from AdsLibrary.x_api import XAdsRepositoryClient, XAdsRepositoryError

# Platform-agnostic abstraction layer
from AdsLibrary.core import (
    AdSource,
    AdSourceError,
    SourceCapabilities,
    UnsupportedCapability,
    ActiveStatus,
    Ad,
    AdQuery,
    Advertiser,
    Contacts,
    Creative,
    Metrics,
    Platform,
)
from AdsLibrary.sources import (
    MetaGraphSource,
    MetaScraperSource,
    TikTokSource,
    GoogleAdsTransparencySource,
    LinkedInAdLibrarySource,
    SnapchatPoliticalAdsSource,
    XAdsRepositorySource,
)

__all__ = [
    # Concrete clients
    "FacebookAdsLibrary",
    "MetaAdLibraryGraphAPI",
    "MetaAdLibraryError",
    "TikTokCommercialContentAPI",
    "TikTokAPIError",
    "GoogleAdsTransparencyClient",
    "GoogleAdsTransparencyError",
    "LinkedInAdLibraryClient",
    "LinkedInAdLibraryError",
    "SnapchatPoliticalAdsClient",
    "SnapchatPoliticalAdsError",
    "XAdsRepositoryClient",
    "XAdsRepositoryError",
    # Abstraction layer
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
    # Adapters
    "MetaGraphSource",
    "MetaScraperSource",
    "TikTokSource",
    "GoogleAdsTransparencySource",
    "LinkedInAdLibrarySource",
    "SnapchatPoliticalAdsSource",
    "XAdsRepositorySource",
]
