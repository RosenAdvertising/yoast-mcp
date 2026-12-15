"""Lazy client creation and a safe boundary for MCP tool failures."""

from __future__ import annotations

from typing import Any, get_args

import httpx
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.mcpserver.utilities.func_metadata import FuncMetadata

from yoast_mcp.client import YoastAPIError, YoastClient
from yoast_mcp.config import ConfigurationError, Settings
from yoast_mcp.paths import validate_path_arguments
from yoast_mcp.urls import validate_url_arguments

CONFIGURATION_HELP = (
    "yoast is not configured or its configuration is invalid. "
    "Set WORDPRESS_SITE_URL, WORDPRESS_USERNAME, WORDPRESS_APPLICATION_PASSWORD. "
    "Run yoast-mcp-setup for instructions, then restart the MCP server."
)


class LazyClient:
    """Create a client only on tool use, never during initialize or tools/list."""

    def __init__(self) -> None:
        self._client: YoastClient | None = None

    def __getattr__(self, name: str) -> Any:
        if self._client is None:
            self._client = YoastClient(Settings.from_env())
        return getattr(self._client, name)

    async def __aenter__(self) -> LazyClient:
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._client is not None:
            close = getattr(self._client, "aclose", None)
            if close is not None:
                await close()
            self._client = None


# WordPress answers an unregistered REST route with HTTP 404 and this code, for
# example when the Yoast Schema Aggregator or the Abilities API is switched off.
_MISSING_ROUTE_CODE = "rest_no_route"
_UNSUPPORTED_STATUSES = frozenset({405, 501})

ERROR_CODES = (
    "AUTH_FAILED",
    "PERMISSION_DENIED",
    "NOT_FOUND",
    "VALIDATION_ERROR",
    "RATE_LIMITED",
    "UPSTREAM_ERROR",
    "TIMEOUT",
    "UNSUPPORTED",
)

_TIMEOUT = (
    "TIMEOUT: Request timed out. Check that the site responds, then retry once; "
    "YOAST_HTTP_TIMEOUT_SECONDS sets the wait."
)
_CONNECTION = (
    "UPSTREAM_ERROR: Connection failed; the operation outcome may be unknown. "
    "Check connectivity and whether any write completed before retrying."
)


def _api_error_message(exc: YoastAPIError) -> str:
    status = exc.status_code
    if isinstance(exc.__cause__, httpx.TimeoutException):
        return _TIMEOUT
    if isinstance(exc.__cause__, httpx.RequestError):
        return _CONNECTION
    if status == 401:
        return "AUTH_FAILED: Authentication failed. Check credentials with yoast-mcp-setup."
    if status == 403:
        return (
            "PERMISSION_DENIED: Access denied. "
            "Check account permissions and API scopes for this operation."
        )
    if status in _UNSUPPORTED_STATUSES or (status == 404 and exc.code == _MISSING_ROUTE_CODE):
        return (
            "UNSUPPORTED: This site does not offer the endpoint behind this tool. "
            "Check that the Yoast feature is enabled and WordPress is recent enough."
        )
    if status == 404:
        return "NOT_FOUND: Resource not found. Check the record ID and account access."
    if status == 429:
        return (
            "RATE_LIMITED: Rate limit reached. Wait before retrying; check any write result first."
        )
    if isinstance(status, int) and 500 <= status <= 599:
        return (
            "UPSTREAM_ERROR: Service unavailable. "
            "Check whether any write completed before retrying."
        )
    if isinstance(status, int) and 400 <= status <= 499:
        return "VALIDATION_ERROR: Request rejected. Check inputs and API configuration."
    return (
        "UPSTREAM_ERROR: Response invalid or unexpected. "
        "Check the WordPress and Yoast configuration of the site."
    )


def _coded(message: str) -> str:
    """Give a deliberate validation message the same leading code as mapped failures."""
    if message.split(": ", 1)[0] in ERROR_CODES:
        return message
    return f"VALIDATION_ERROR: {message}"


def safe_error(exc: Exception) -> ToolError:
    """Map error types/status codes; never interpolate exception or vendor text."""
    if isinstance(exc, ConfigurationError):
        # Missing or invalid settings stop the server from authenticating at all.
        return ToolError(f"AUTH_FAILED: {CONFIGURATION_HELP}")
    if isinstance(exc, YoastAPIError):
        return ToolError(_api_error_message(exc))
    if isinstance(exc, httpx.TimeoutException):
        return ToolError(_TIMEOUT)
    if isinstance(exc, httpx.RequestError):
        return ToolError(_CONNECTION)
    if type(exc) is ToolError:
        return ToolError(_coded(str(exc)))
    if isinstance(exc, ValueError):
        return ToolError(
            "VALIDATION_ERROR: Invalid tool input or response. "
            "Check the tool schema and supplied values."
        )
    return ToolError(
        "UPSTREAM_ERROR: The operation could not be completed. "
        "Check configuration and service availability; "
        "check whether any write completed before retrying."
    )


class TextPreservingMetadata(FuncMetadata):
    """Keep JSON-looking text intact, including nullable strings, during SDK coercion."""

    def pre_parse_json(self, data: dict[str, Any]) -> dict[str, Any]:
        text_keys = set()
        for name, field in self.arg_model.model_fields.items():
            if field.annotation is str or str in get_args(field.annotation):
                text_keys.add(name)
                if field.alias:
                    text_keys.add(field.alias)
        text = {key: value for key, value in data.items() if key in text_keys}
        other = {key: value for key, value in data.items() if key not in text_keys}
        return super().pre_parse_json(other) | text


class SafeMCPServer(MCPServer):
    """Translate failures before the SDK logs or returns their private details."""

    def add_tool(self, *args: Any, **kwargs: Any) -> None:
        super().add_tool(*args, **kwargs)
        # Per-server metadata only; signatures and serialized tool schemas stay intact.
        for tool in self._tool_manager.list_tools():
            if not isinstance(tool.fn_metadata, TextPreservingMetadata):
                tool.fn_metadata = TextPreservingMetadata(**tool.fn_metadata.model_dump())

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        try:
            validate_path_arguments(name, arguments)
            validate_url_arguments(arguments)
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError as exc:
            raise safe_error(exc.__cause__ or exc) from None
        except ToolError as exc:
            # The SDK wraps deliberate ToolErrors; classify the original typed failure.
            raise safe_error(exc.__cause__ or exc) from None
        except Exception as exc:
            raise safe_error(exc) from None
