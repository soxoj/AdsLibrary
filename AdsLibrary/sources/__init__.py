"""Platform adapters implementing the AdSource interface.

Add new platforms here (Google, TikTok, LinkedIn, Snapchat, X) as additional
modules exposing an ``AdSource`` subclass.
"""

from AdsLibrary.sources.meta_graph import MetaGraphSource
from AdsLibrary.sources.meta_scraper import MetaScraperSource
from AdsLibrary.sources.tiktok import TikTokSource
from AdsLibrary.sources.google import GoogleAdsTransparencySource
from AdsLibrary.sources.linkedin import LinkedInAdLibrarySource
from AdsLibrary.sources.snapchat import SnapchatPoliticalAdsSource
from AdsLibrary.sources.x import XAdsRepositorySource

__all__ = [
    "MetaGraphSource",
    "MetaScraperSource",
    "TikTokSource",
    "GoogleAdsTransparencySource",
    "LinkedInAdLibrarySource",
    "SnapchatPoliticalAdsSource",
    "XAdsRepositorySource",
]
