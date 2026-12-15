"""Shared read bounds and registry metadata for tools, guidance and capabilities."""

from __future__ import annotations

from typing import Any

# WordPress REST collections return at most this many records per request.
WORDPRESS_PAGE_SIZE_MAX = 100

# get_post_seo_by_slug
SLUG_LIMIT_DEFAULT = 10
SLUG_LIMIT_MAX = WORDPRESS_PAGE_SIZE_MAX

# The three score tools read one capped batch of recently modified posts.
RECENT_POSTS_DEFAULT = 10
RECENT_POSTS_MAX = 100

# list_yoast_abilities keeps the limit it shipped with.
ABILITIES_LIMIT_DEFAULT = 50
ABILITIES_LIMIT_MAX = 500

FIRST_PAGE = 1

# Bounds used only by the guided workflows.
PROMPT_RECENT_POSTS_DEFAULT = 20
PROMPT_SCHEMA_PAGES_MAX = 10
PROMPT_SWEEP_URLS_MAX = 25
# A rendered prompt never exceeds this many characters, whatever the caller supplies.
PROMPT_MAX_CHARS = 4000

# Page-number paging: the caller raises ``page`` until a short or empty page.
PAGE_NUMBER_PAGING = "PG-A"

TOOL_GROUPS: dict[str, str] = {
    "get_url_seo_metadata": "metadata",
    "get_post_seo_by_id": "metadata",
    "get_post_seo_by_slug": "metadata",
    "get_custom_post_archive_seo": "metadata",
    "get_recent_seo_scores": "scores",
    "get_recent_readability_scores": "scores",
    "get_recent_inclusive_language_scores": "scores",
    "get_post_type_schema": "schema",
    "get_schema_map": "schema",
    "list_yoast_abilities": "abilities",
}

_RECENT_POSTS_CAP: dict[str, Any] = {
    "class": None,
    "parameters": {
        "number_of_posts": {"default": RECENT_POSTS_DEFAULT, "maximum": RECENT_POSTS_MAX},
    },
}

# Published verbatim in yoast://capabilities; tools without an entry return one record.
PAGINATION: dict[str, dict[str, Any]] = {
    "get_post_seo_by_slug": {
        "class": PAGE_NUMBER_PAGING,
        "parameters": {
            "limit": {"default": SLUG_LIMIT_DEFAULT, "maximum": SLUG_LIMIT_MAX},
            "page": {"default": FIRST_PAGE},
        },
    },
    "get_recent_seo_scores": _RECENT_POSTS_CAP,
    "get_recent_readability_scores": _RECENT_POSTS_CAP,
    "get_recent_inclusive_language_scores": _RECENT_POSTS_CAP,
    "get_post_type_schema": {
        "class": PAGE_NUMBER_PAGING,
        "parameters": {"page": {"default": FIRST_PAGE}},
    },
    "list_yoast_abilities": {
        "class": PAGE_NUMBER_PAGING,
        "parameters": {
            "limit": {"default": ABILITIES_LIMIT_DEFAULT, "maximum": ABILITIES_LIMIT_MAX},
            "page": {"default": FIRST_PAGE},
        },
    },
}
