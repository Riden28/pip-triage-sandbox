"""Minimal GitHub REST/GraphQL client for the evaluation harness.

Standard library only, so it runs on a bare GitHub-hosted runner and locally.
The token comes from GH_TOKEN or GITHUB_TOKEN.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from typing import Any

API_URL = os.environ.get("GITHUB_API_URL", "https://api.github.com")
_NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')


_REPO_PATH = re.compile(r"/repos/[^/]+/[^/?]+")
_ID_PATH = re.compile(r"/repositories/\d+")


def _same_form(next_url: str, first_path: str) -> str:
    """Keep the owner/name form of the first request in GitHub's next-page links.

    Next links use /repositories/<id>/..., which some proxies refuse; GitHub
    serves the same page under /repos/<owner>/<name>/...
    """
    repo = _REPO_PATH.search(first_path)
    return _ID_PATH.sub(repo.group(0), next_url, count=1) if repo else next_url


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str, url: str) -> None:
        super().__init__(f"HTTP {status} for {url}: {message}")
        self.status = status


class GitHub:
    def __init__(self, token: str | None = None, min_interval: float = 0.3) -> None:
        self.token = token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        self.min_interval = min_interval
        self.calls = 0
        self._last = 0.0

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: Any = None,
        retries: int = 6,
        parse: bool = True,
    ) -> tuple[Any, Any]:
        url = path if path.startswith("http") else API_URL + path
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(retries):
            pause = self.min_interval - (time.monotonic() - self._last)
            if pause > 0:
                time.sleep(pause)
            req = urllib.request.Request(url, data=data, method=method)
            req.add_header("Accept", "application/vnd.github+json")
            req.add_header("X-GitHub-Api-Version", "2022-11-28")
            req.add_header("User-Agent", "pip-issue-triage-eval")
            if self.token:
                # Not forwarded on redirects: log and artifact downloads redirect to
                # pre-signed storage URLs that reject an extra Authorization header.
                req.add_unredirected_header("Authorization", f"Bearer {self.token}")
            if data is not None:
                req.add_header("Content-Type", "application/json")
            self._last = time.monotonic()
            self.calls += 1
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw = resp.read()
                    if not parse:
                        return raw.decode("utf-8", errors="replace"), resp.headers
                    return (json.loads(raw) if raw else None), resp.headers
            except urllib.error.HTTPError as exc:
                text = exc.read().decode(errors="replace")
                limited = exc.code == 429 or (
                    exc.code == 403 and ("rate limit" in text.lower() or exc.headers.get("Retry-After"))
                )
                if limited and attempt < retries - 1:
                    time.sleep(_rate_limit_delay(exc.headers, attempt))
                    continue
                if exc.code >= 500 and attempt < retries - 1:
                    time.sleep(2**attempt)
                    continue
                raise GitHubError(exc.code, text[:500], url) from None
            except urllib.error.URLError:
                if attempt < retries - 1:
                    time.sleep(2**attempt)
                    continue
                raise
        raise GitHubError(0, "retries exhausted", url)

    def get(self, path: str, **params: Any) -> Any:
        return self.request("GET", path, params=params or None)[0]

    def get_text(self, path: str) -> str:
        """GET a non-JSON resource such as job logs (redirects are followed)."""
        return self.request("GET", path, parse=False)[0]

    def post(self, path: str, body: Any) -> Any:
        return self.request("POST", path, body=body)[0]

    def patch(self, path: str, body: Any) -> Any:
        return self.request("PATCH", path, body=body)[0]

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)[0]

    def paginate(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        items_key: str | None = None,
        max_pages: int | None = None,
        page_pause: float = 0.0,
    ) -> Iterator[Any]:
        query = dict(params or {})
        query.setdefault("per_page", 100)
        url: str | None = path
        pages = 0
        while url:
            data, headers = self.request("GET", url, params=query if pages == 0 else None)
            yield from (data[items_key] if items_key else data)
            pages += 1
            if max_pages is not None and pages >= max_pages:
                return
            match = _NEXT_LINK.search(headers.get("Link") or "")
            url = _same_form(match.group(1), path) if match else None
            if url and page_pause:
                time.sleep(page_pause)

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> Any:
        data, _ = self.request("POST", "/graphql", body={"query": query, "variables": variables or {}})
        if data.get("errors"):
            raise GitHubError(200, json.dumps(data["errors"])[:500], "graphql")
        return data["data"]


def _rate_limit_delay(headers: Any, attempt: int) -> float:
    retry_after = headers.get("Retry-After")
    if retry_after and retry_after.isdigit():
        return float(retry_after) + 1
    reset = headers.get("X-RateLimit-Reset")
    if headers.get("X-RateLimit-Remaining") == "0" and reset and reset.isdigit():
        return max(1.0, float(reset) - time.time() + 1)
    return min(60.0 * (attempt + 1), 300.0)
