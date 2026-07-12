import re
import json
import requests
from pprint import pprint


class FacebookAdsLibrary:
    def __init__(self):
        self.reqs = requests.Session()
        self.reqs.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/115.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'DNT': '1',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
        })
        self.create_session()

    def get_page_id_by_url(self, url):
        response = self.reqs.get(url).text
        page_id = re.search(r',\\\"page_id\\\":\\\"(\d+)\\\"', response)
        if page_id:
            return page_id.groups(0)[0]

        return None

    CHALLENGE_RE = re.compile(r"fetch\('(/__rd_verify_[^']+)'")

    def create_session(self):
        params = {
            'active_status': 'all',
            'ad_type': 'all',
            'country': 'ALL',
            'search_type': 'page',
            'media_type': 'all',
        }

        url = 'https://www.facebook.com/ads/library/'
        response = self.reqs.get(url, params=params)
        response = self._solve_challenge(response, url, params)
        html = response.text
        self.update_cookies(html)
        self.data = self.get_request_data(html)
        self.session_id = self.get_session_id(html)

    def _solve_challenge(self, response, url, params):
        """Pass Facebook's lightweight anti-bot challenge.

        The Ad Library now answers the first request with HTTP 403 and a tiny
        page whose script POSTs to a one-off ``/__rd_verify_...`` URL (which
        sets an ``rd_challenge`` cookie) before reloading. We replicate that:
        POST to the verification URL, then re-request the page.
        """
        match = self.CHALLENGE_RE.search(response.text)
        if not match:
            return response
        self.reqs.post('https://www.facebook.com' + match.group(1))
        return self.reqs.get(url, params=params)

    def update_cookies(self, html):
        match = re.search(r'"_js_datr":\{"value":"([^"]+)"', html)
        if match:
            self.reqs.cookies.update({'datr': match.group(1)})

    def refresh_session(self) -> None:
        """Refreshes the session by closing the current session and creating a new one using new sessionId and Requests Data."""
        self.reqs.close()
        self.reqs = requests.Session()
        self.create_session()

    def get_session_id(self, html):
        match = re.search(r'"sessionId":"([0-9a-f-]+)"', html)
        return match.group(1) if match else None

    def get_request_data(self, html):
        """Extract the request tokens Facebook embeds in the page.

        These used to live in a single ``(new ServerJS()).handle(...)`` JSON
        blob; they are now scattered, so we pull each value with a targeted
        regex (LSD token, SiteData spin params, connection class).
        """
        def find(pattern, default=''):
            match = re.search(pattern, html)
            return match.group(1) if match else default

        return {
            '__hs': find(r'"haste_session":"([^"]+)"'),
            '__rev': find(r'"__spin_r":(\d+)'),
            '__hsi': find(r'"hsi":"(\d+)"'),
            '__spin_r': find(r'"__spin_r":(\d+)'),
            '__spin_b': find(r'"__spin_b":"([^"]+)"'),
            '__spin_t': find(r'"__spin_t":(\d+)'),
            '__user': '0',
            '__a': '1',
            '__csr': '',
            'lsd': find(r'"LSD",\[\],\{"token":"([^"]+)"'),
            '__ccg': find(r'"connectionClass":"([^"]+)"'),
        }

    @staticmethod
    def _extract_balanced(html: str, key: str) -> str | None:
        """Return the balanced ``{...}`` JSON object that follows ``key``."""
        start = html.find(key)
        if start < 0:
            return None
        start = html.find('{', start)
        if start < 0:
            return None
        depth = 0
        in_str = False
        esc = False
        for j in range(start, len(html)):
            c = html[j]
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_str = not in_str
            elif not in_str:
                if c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        return html[start:j + 1]
        return None

    def _fetch_connection(self, params: dict) -> dict | None:
        """Load an Ad Library page and pull the embedded Relay search results.

        Facebook removed the old ``async/search_*`` endpoints (now 404) in favour
        of a GraphQL backend, but it still server-renders the first page of
        results into the HTML as a Relay payload. We parse that directly, which
        avoids the frequently-rotating GraphQL ``doc_id`` altogether.
        """
        query = {
            'active_status': 'all',
            'ad_type': 'all',
            'country': 'ALL',
            'media_type': 'all',
        }
        query.update(params)
        url = 'https://www.facebook.com/ads/library/'
        response = self.reqs.get(url, params=query)
        response = self._solve_challenge(response, url, query)
        blob = self._extract_balanced(response.text, '"search_results_connection":')
        if not blob:
            return None
        try:
            return json.loads(blob)
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _iter_results(connection: dict):
        """Yield each ad result from a search_results_connection."""
        for edge in connection.get('edges', []):
            node = edge.get('node', {})
            for result in node.get('collated_results') or [node]:
                if result.get('snapshot') or result.get('ad_archive_id'):
                    yield result

    def get_company_id(self, companyName: str) -> str | None:
        connection = self._fetch_connection(
            {'q': companyName, 'search_type': 'keyword_unordered'}
        )
        if not connection:
            return None
        for result in self._iter_results(connection):
            page_id = result.get('page_id') or result.get('snapshot', {}).get('page_id')
            if page_id:
                return str(page_id)
        return None

    def get_title(self, snapshot, cards) -> str | None:
        ad_title = snapshot.get('title') or None
        if (not ad_title or "{{product" in ad_title) and cards:
            ad_title = (cards[0] or {}).get('title')
        return ad_title

    def get_body(self, snapshot, cards) -> str | None:
        body = snapshot.get('body') or {}
        ad_body = body.get('text') if isinstance(body, dict) else body
        if ad_body:
            ad_body = ad_body.replace("<br />", "\n")
        if (not ad_body or "{{product" in ad_body) and cards:
            ad_body = (cards[0] or {}).get('body')
        return ad_body

    def get_image(self, snapshot, cards) -> dict:
        images = snapshot.get('images') or []
        ad_image = images[0] if images else {"original_image_url": None, "resized_image_url": None}
        if not any(ad_image.values()) and cards:
            ad_image = {
                "original_image_url": cards[0].get('original_image_url'),
                "resized_image_url": cards[0].get('resized_image_url'),
            }
        return ad_image

    def get_video(self, snapshot, cards) -> dict:
        videos = snapshot.get('videos') or []
        ad_video = videos[0] if videos else {"video_hd_url": None, "video_sd_url": None, "video_preview_image_url": None}
        if not any(ad_video.values()) and cards:
            ad_video = {
                "video_hd_url": cards[0].get('video_hd_url'),
                "video_sd_url": cards[0].get('video_sd_url'),
                "video_preview_image_url": cards[0].get('video_preview_image_url'),
            }
        return ad_video

    def parse_payload(self, result: dict) -> dict:
        snapshot = result.get('snapshot') or {}
        cards = snapshot.get('cards') or []
        fev_info = result.get('fev_info') or {}

        ad_url = snapshot.get('link_url')
        if ad_url:
            ad_url = re.sub(r"\{\{.*?\}\}", "", ad_url)
        elif result.get('ad_archive_id'):
            ad_url = f'https://www.facebook.com/ads/library/?id={result["ad_archive_id"]}'
        else:
            ad_url = "unknown"

        return {
            "Ad Link": ad_url,
            "Ad Archive Id": result.get('ad_archive_id'),
            "Ad Format": snapshot.get('display_format'),
            "Page Id": result.get('page_id') or snapshot.get('page_id'),
            "Page Name": result.get('page_name') or snapshot.get('page_name'),
            "Ad Title": self.get_title(snapshot, cards),
            "Ad Body": self.get_body(snapshot, cards),
            "Ad Image": self.get_image(snapshot, cards),
            "Ad Video": self.get_video(snapshot, cards),
            "Email": fev_info.get('email'),
            "Phone": fev_info.get('phone'),
            "Website": fev_info.get('website'),
            "Address": fev_info.get('address'),
        }

    def _build_result(self, connection: dict | None, page_link: str) -> dict | None:
        if not connection:
            return None
        results = list(self._iter_results(connection))
        if not results:
            return None
        return {
            "Page Link": page_link,
            "Has Active Ads": any(r.get('is_active') for r in results),
            "Total Ads": connection.get('count', len(results)),
            "Ads": [self.parse_payload(r) for r in results],
        }

    def get_ads(self, company_id: str) -> dict | None:
        connection = self._fetch_connection(
            {'view_all_page_id': company_id, 'search_type': 'page'}
        )
        page_link = (
            "https://www.facebook.com/ads/library/?active_status=all&ad_type=all"
            f"&country=ALL&view_all_page_id={company_id}&search_type=page&media_type=all"
        )
        return self._build_result(connection, page_link)

    def search_ads_by_keyword(
        self, keyword: str, search_type: str = 'keyword_unordered'
    ) -> dict | None:
        """Search ads by free-text keyword (newly possible via the Relay payload)."""
        connection = self._fetch_connection({'q': keyword, 'search_type': search_type})
        page_link = (
            "https://www.facebook.com/ads/library/?active_status=all&ad_type=all"
            f"&country=ALL&q={keyword}&search_type={search_type}&media_type=all"
        )
        return self._build_result(connection, page_link)

    def __del__(self):
        self.reqs.close()

if __name__ == '__main__':
    fb = FacebookAdsLibrary()
    keyword = "Google"
    page_id = fb.get_company_id(keyword)
    pprint(fb.get_ads(page_id))