"""Shared offline test fixtures."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, ClassVar

import httpx
import pytest
import respx
from mcp import Client

from yoast_mcp import limits, server
from yoast_mcp.config import Settings


@pytest.fixture(autouse=True)
def configured_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give server tools deterministic test-only credentials."""
    monkeypatch.setenv("WORDPRESS_SITE_URL", "https://law.example")
    monkeypatch.setenv("WORDPRESS_USERNAME", "seo_auditor")
    monkeypatch.setenv("WORDPRESS_APPLICATION_PASSWORD", "test application password")
    monkeypatch.delenv("YOAST_HTTP_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("YOAST_MAX_RETRIES", raising=False)
    monkeypatch.delenv("YOAST_RETRY_BACKOFF_SECONDS", raising=False)


@pytest.fixture
def settings() -> Settings:
    """Return client settings containing test-only values."""
    return Settings(
        site_url="https://law.example",
        username="seo_auditor",
        application_password="test application password",
        timeout_seconds=5,
        max_retries=2,
        retry_backoff_seconds=0,
    )


_PROBE_STATUS = {
    "AUTH_FAILED": (401, "rest_not_logged_in"),
    "PERMISSION_DENIED": (403, "rest_forbidden"),
    "NOT_FOUND": (404, "rest_post_invalid_id"),
    "VALIDATION_ERROR": (400, "rest_invalid_param"),
    "RATE_LIMITED": (429, "rest_rate_limited"),
    "UPSTREAM_ERROR": (503, "service_unavailable"),
    "UNSUPPORTED": (404, "rest_no_route"),
}


class GoldAdapter:
    """Real server, in-memory client and a recording mock of the WordPress site."""

    stdio = "yoast_mcp.server:main"
    stdio_env: ClassVar[dict[str, str]] = {}
    tool_samples: ClassVar[dict[str, dict[str, Any]]] = {}
    prompt_samples: ClassVar[dict[str, dict[str, str]]] = {
        "practice_area_page_audit": {
            "url": "https://law.example/practice/tax",
            "target_keyphrase": "tax attorney",
            "office_city": "Springfield",
        },
        "recent_content_quality_check": {"number_of_posts": "20"},
        "schema_entity_check": {"post_type": "posts"},
        "indexing_directive_sweep": {
            "urls": "https://law.example/practice/tax\nhttps://law.example/attorneys/"
        },
    }
    # Built from the server's constants, never from the served capabilities JSON.
    metadata: ClassVar[dict[str, dict[str, Any]]] = {
        name: {"group": group, "pagination": limits.PAGINATION.get(name)}
        for name, group in limits.TOOL_GROUPS.items()
    }

    def __init__(self, client: Client, vendor: respx.MockRouter) -> None:
        self.server = server.mcp
        self.client = client
        self.mutations: list[str] = []
        # Routes match in the order they are added: the probe first, then the recorder.
        self.probe = vendor.get("https://law.example/wp-json/wp/v2/posts/42")
        vendor.route().mock(side_effect=self._record)

    def _record(self, request: httpx.Request) -> httpx.Response:
        if request.method not in {"GET", "HEAD"}:
            self.mutations.append(f"{request.method} {request.url.path}")
        return httpx.Response(200, json=[])

    async def error_probe(self, code: str, marker: str) -> str:
        """Fail one WordPress read with private detail and return the public error text."""
        if code == "TIMEOUT":
            effect: Any = httpx.ReadTimeout(marker)
        else:
            status, vendor_code = _PROBE_STATUS[code]
            effect = httpx.Response(
                status,
                headers={"X-Probe": marker},
                json={
                    "code": vendor_code,
                    "message": f"{marker} at https://law.example/wp-json/wp/v2/posts/42",
                    "data": {"status": status, "detail": marker},
                },
            )
        # One failure per attempt: the first call and the single configured retry.
        self.probe.mock(side_effect=[effect, effect])
        result = await self.client.call_tool("get_post_seo_by_id", {"id": 42})
        assert result.is_error, f"{code} probe did not fail"
        return result.content[0].text


@pytest.fixture
def gold_adapter(monkeypatch: pytest.MonkeyPatch):
    """Offline adapter factory for the shared contract test."""
    monkeypatch.setenv("YOAST_MAX_RETRIES", "1")
    monkeypatch.setenv("YOAST_RETRY_BACKOFF_SECONDS", "0")

    @asynccontextmanager
    async def factory(_contract: dict[str, Any]) -> AsyncIterator[GoldAdapter]:
        with respx.mock(assert_all_called=False) as vendor:
            async with Client(server.mcp) as client:
                yield GoldAdapter(client, vendor)

    return factory
