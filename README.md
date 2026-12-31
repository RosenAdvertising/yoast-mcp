<p align="center"><a href="https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-banner&utm_campaign=yoast-mcp"><img src="https://image.rosenadvertising.com/datalink/readme-banner-v2.png" alt="DataLink by Rosen Advertising: don't want to install and run this yourself? Get it hosted." width="100%"></a></p>

# Yoast SEO MCP server

[![CI](https://github.com/RosenAdvertising/yoast-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/RosenAdvertising/yoast-mcp/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![MCP 2026-07-28](https://img.shields.io/badge/MCP-2026--07--28-7C3AED.svg)](https://modelcontextprotocol.io)

Read-only [MCP](https://modelcontextprotocol.io) server for [Yoast SEO](https://yoast.com/) on one WordPress site: 10 tools (10 reads, 0 writes, 0 deletes), 4 prompts and 4 resources.

**Worked example.** Ask your client "Is our family-law page indexable?" and it calls `get_url_seo_metadata`:

```json
{"url": "https://www.example.com/practice/family-law/"}
```

Synthetic result, trimmed:

```json
{"metadata": {"status": 200, "json": {"title": "Family Law Attorney in Springfield | Example Law", "robots": {"index": "index", "follow": "follow"}, "canonical": "https://www.example.com/practice/family-law/"}}}
```

The page is indexable and its canonical points to itself.

## What it does

- Reads the Yoast title, description, canonical, robots directive, social metadata and schema for any public URL on the site, or for a post by ID or slug.
- Reads Yoast SEO, readability and inclusive-language scores for recently modified posts.
- Reads Schema Aggregator output for a post type, and the map of enabled Schema Aggregator endpoints.
- Reads SEO metadata for a custom post type archive.
- Lists the Yoast abilities the site exposes.
- Ships guided workflows for law-firm marketing: a practice-area page audit, a recent content check, a schema check and an indexing sweep.

The server is read-only. It sends only `GET` requests to the WordPress REST API and Yoast endpoints of the configured site, so it has no writes and no deletes: it cannot change content, settings or users. It runs over stdio by default and offers an opt-in stateless Streamable HTTP mode that implements MCP specification 2026-07-28. WordPress credentials stay on the machine that runs the server; they come from environment variables, never from tool arguments.

## Tools

The server registers 10 tools. Each one is a read and carries the four MCP annotations (`readOnlyHint` true, `destructiveHint` false, `idempotentHint` true, `openWorldHint` true).

| Tool | Example call | What it reads |
| --- | --- | --- |
| `get_url_seo_metadata` | `get_url_seo_metadata(url="https://www.example.com/practice/family-law/")` | Yoast metadata for one absolute URL on the configured site. |
| `get_post_seo_by_id` | `get_post_seo_by_id(id=42)` | One blog post and its Yoast metadata. Posts only. |
| `get_post_seo_by_slug` | `get_post_seo_by_slug(slug="tax-law", limit=10, page=1)` | Blog posts that match an exact slug. `limit` 1 to 100, default 10. |
| `get_recent_seo_scores` | `get_recent_seo_scores(number_of_posts=10)` | SEO scores and focus keyphrases for recently modified posts. 1 to 100 posts, default 10. |
| `get_recent_readability_scores` | `get_recent_readability_scores(number_of_posts=10)` | Readability scores for recently modified posts. 1 to 100 posts, default 10. |
| `get_recent_inclusive_language_scores` | `get_recent_inclusive_language_scores(number_of_posts=10)` | Inclusive-language scores for recently modified posts. 1 to 100 posts, default 10. |
| `get_post_type_schema` | `get_post_type_schema(post_type="posts", page=1)` | One Schema Aggregator page for a post type. Yoast sets the page size. |
| `get_schema_map` | `get_schema_map()` | The XML map of enabled Schema Aggregator endpoints. |
| `get_custom_post_archive_seo` | `get_custom_post_archive_seo(post_type="attorney")` | SEO metadata for a custom post type archive. |
| `list_yoast_abilities` | `list_yoast_abilities(limit=50, page=1)` | Yoast abilities with their input and output schemas. `limit` 1 to 500, default 50. |

The three score tools use the WordPress Abilities API and need the matching ability enabled and permitted for the configured user. The two schema tools need the Yoast Schema Aggregator. Other endpoints also depend on the site's WordPress and Yoast configuration.

## Prompts

The server registers 4 prompts for law-firm marketing work. Each one follows the same five sections (Goal, Steps, Coverage, Output, Limits), names the exact calls to make, and ends with a line that says how many records were read and whether the result is partial. Text you pass in is quoted as data.

| Prompt | Arguments | What it does |
| --- | --- | --- |
| `practice_area_page_audit` | url: required page URL; target_keyphrase: optional; office_city: optional | Audits one practice-area or attorney page: title, description, canonical, indexing, social metadata and schema. |
| `recent_content_quality_check` | number_of_posts: optional, default 20, maximum 100 | Puts SEO, readability and inclusive-language scores for the latest posts in one table, weakest first. |
| `schema_entity_check` | post_type: optional, default posts | Checks that structured data describes the firm and its attorneys consistently. |
| `indexing_directive_sweep` | urls: required, one URL per line, up to 25 per run | After a redesign or migration, checks robots directives and canonical targets for the pages you list. A page whose status is not 200 is reported as missing or not checked. |

A rendered prompt never exceeds 4,000 characters, and a URL is always shown whole. `indexing_directive_sweep` leaves out URLs that do not fit and states how many; `practice_area_page_audit` refuses a URL that is too long with `VALIDATION_ERROR`. The page audit attaches blog-post data only when the post's link equals the audited URL, and the content check joins score rows by post ID or URL rather than by title alone.

The prompts flag guarantees and the words "best", "expert" and "specialist" for attorney review. They do not decide whether copy meets a bar's advertising rules; that call belongs to the firm's attorneys.

## Resources

The server registers 4 resources. They are static references or computed from the server itself; none of them calls WordPress.

| Resource | MIME type | Contents |
| --- | --- | --- |
| `yoast://capabilities` | `application/json` | Server name and version, counts, every tool with its class, group and read bounds, every prompt with its arguments, and the resource list. Built from the live registry on each read. |
| `yoast://guide/workflows` | `text/markdown` | The four prompts with their tool order, paging rules and what to do when a call fails. |
| `yoast://reference/safety` | `text/markdown` | Read-only scope, URL rules, read bounds, untrusted content, error codes and the attorney-review wording. |
| `yoast://reference/law-firm-page-checklist` | `text/markdown` | The on-page checks used by the page audit. |

## Requirements

- Python 3.11+
- A WordPress site using HTTPS
- A WordPress account with an Application Password
- Yoast SEO endpoints enabled on the site; score tools additionally require WordPress 6.9+ and the relevant Yoast abilities
- An MCP client such as Claude Desktop, Claude Code, Cursor or Codex

## Installation

Install [uv](https://docs.astral.sh/uv/), then clone the repository and install its locked dependencies:

```bash
git clone https://github.com/RosenAdvertising/yoast-mcp.git
cd yoast-mcp
uv sync --locked
```

## Configuration

Set these environment variables in the MCP client's environment. `.env.example` lists them.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `WORDPRESS_SITE_URL` | Yes | none | HTTPS site origin only, such as `https://www.example.com`; do not include a path or `/wp-json`. |
| `WORDPRESS_USERNAME` | Yes | none | WordPress username for the dedicated integration account. |
| `WORDPRESS_APPLICATION_PASSWORD` | Yes | none | Application Password generated for that account. |
| `YOAST_HTTP_TIMEOUT_SECONDS` | No | `20` | Request timeout in seconds; must be greater than zero. |
| `YOAST_MAX_RETRIES` | No | `3` | Retries for HTTP 429 and 5xx responses; zero or greater. |
| `YOAST_RETRY_BACKOFF_SECONDS` | No | `0.5` | Base retry delay in seconds; zero or greater. |

Use a dedicated WordPress user with the minimum capabilities needed by the endpoints. The server sends HTTP Basic Authentication over HTTPS. It reads configuration from the process environment and does not load dotenv files.

Initialization, tool listing, prompts and resources work without credentials. Tool calls return an `AUTH_FAILED` configuration error until the three required variables are set. Two commands help with local setup:

```bash
uv run yoast-mcp-setup
uv run yoast-mcp-verify
```

`yoast-mcp-setup` prints instructions for the environment variables: export them in the environment your MCP client uses, then restart the client. `yoast-mcp-verify` checks the local configuration and exits with code 2 if it is missing or invalid. It does not contact WordPress or prove authentication. Neither command saves or prints secret values.

## Connect a client

Every client runs the same stdio command. Replace `/absolute/path/to/yoast-mcp` with the path of your clone and the example values with your site's, then restart the client. Keep real credentials in the client's protected environment or secret store.

### Claude Desktop

Add the server to `claude_desktop_config.json` (`~/Library/Application Support/Claude/` on macOS, `%APPDATA%\Claude\` on Windows):

```json
{
  "mcpServers": {
    "yoast-seo": {
      "command": "uv",
      "args": ["run", "--locked", "--directory", "/absolute/path/to/yoast-mcp", "yoast-mcp"],
      "env": {
        "WORDPRESS_SITE_URL": "https://www.example.com",
        "WORDPRESS_USERNAME": "wordpress-integration-user",
        "WORDPRESS_APPLICATION_PASSWORD": "replace-with-your-application-password"
      }
    }
  }
}
```

### Claude Code

Options go before the server name:

```bash
claude mcp add --transport stdio \
  --env WORDPRESS_SITE_URL=https://www.example.com \
  --env WORDPRESS_USERNAME=wordpress-integration-user \
  --env WORDPRESS_APPLICATION_PASSWORD="replace-with-your-application-password" \
  yoast-seo -- uv run --locked --directory /absolute/path/to/yoast-mcp yoast-mcp
```

### Cursor

Add the server to `~/.cursor/mcp.json`, or to `.cursor/mcp.json` in a project:

```json
{
  "mcpServers": {
    "yoast-seo": {
      "command": "uv",
      "args": ["run", "--locked", "--directory", "/absolute/path/to/yoast-mcp", "yoast-mcp"],
      "env": {
        "WORDPRESS_SITE_URL": "https://www.example.com",
        "WORDPRESS_USERNAME": "wordpress-integration-user",
        "WORDPRESS_APPLICATION_PASSWORD": "replace-with-your-application-password"
      }
    }
  }
}
```

### Codex

Add the server to `~/.codex/config.toml`:

```toml
[mcp_servers.yoast-seo]
command = "uv"
args = ["run", "--locked", "--directory", "/absolute/path/to/yoast-mcp", "yoast-mcp"]

[mcp_servers.yoast-seo.env]
WORDPRESS_SITE_URL = "https://www.example.com"
WORDPRESS_USERNAME = "wordpress-integration-user"
WORDPRESS_APPLICATION_PASSWORD = "replace-with-your-application-password"
```

## HTTP mode

Stdio is the default. Set `YOAST_MCP_TRANSPORT=streamable-http` to serve the stateless Streamable HTTP transport from MCP specification 2026-07-28 at `/mcp`. Each request stands alone: no initialization handshake and no `Mcp-Session-Id`. Clients on earlier protocol versions are served on the same endpoint.

> **Security: this endpoint has no authentication and no TLS.** HTTP mode serves the same read-only tools, prompts and resources as stdio, so a caller cannot change the site through it. Anyone who can reach the port can still read the site's Yoast data with this server's WordPress credentials. Keep the default loopback bind (`127.0.0.1`), or put the server behind an authenticating TLS proxy on a private network. `YOAST_MCP_ALLOWED_HOSTS` and `YOAST_MCP_ALLOWED_ORIGINS` protect against browser DNS rebinding, not against direct callers. A proxy in front of it needs connection and idle timeouts: a legacy-style `GET /mcp` with `Accept: text/event-stream` holds a stream open until the client disconnects.

| Variable | Default | Purpose |
| --- | --- | --- |
| `YOAST_MCP_TRANSPORT` | `stdio` | `stdio` or `streamable-http`. An empty value selects `stdio`; any other value exits. |
| `YOAST_MCP_HOST` | `127.0.0.1` | Bind address. `127.0.0.1`, `localhost` and `::1` use the SDK's built-in Host and Origin checks; any other value requires `YOAST_MCP_ALLOWED_HOSTS`. |
| `PORT` | `8080` | Port; must be an integer. |
| `YOAST_MCP_ALLOWED_HOSTS` | unset | Comma-separated `Host` header values accepted on a non-loopback bind, such as `mcp.example.com:8080` or `mcp.example.com:*`. The server exits if it is unset on a non-loopback bind. |
| `YOAST_MCP_ALLOWED_ORIGINS` | unset | Comma-separated `Origin` values accepted on a non-loopback bind, such as `https://client.example.com`. Requests without an `Origin` header are accepted. |

WordPress credentials come from the same configuration as stdio (see [Configuration](#configuration)), never from the request.

```bash
YOAST_MCP_TRANSPORT=streamable-http PORT=8080 uv run --locked yoast-mcp
```

Point the MCP client at `http://127.0.0.1:8080/mcp`.

## Paging and limits

Every read is bounded, and `yoast://capabilities` publishes the same defaults and maximums the tools enforce.

- `get_post_seo_by_slug` returns up to `limit` posts (default 10, maximum 100) starting at `page` (default 1). Raise `page` by 1 until a call returns fewer records than `limit`.
- `list_yoast_abilities` returns up to `limit` abilities (default 50, maximum 500) starting at `page` (default 1). WordPress serves at most 100 records per request, so a larger `limit` is read as consecutive 100-record requests within one call, with no repeated and no skipped records. `page` counts pages of `limit` records, or of 100 records when `limit` is above 100. To walk pages yourself, keep `limit` at 100 or lower, raise `page` by 1 and stop at a short page.
- `get_post_type_schema` returns one Schema Aggregator page per call. Yoast controls the page size, which can vary by post type. The response is parsed JSON when possible, otherwise raw text with its content type.
- The three score tools make one capped read of the most recently modified posts (default 10, maximum 100). There is no next page, and pages are not covered, so the result is never a whole-site audit.
- Yoast's classic REST feature and Schema Aggregator must be enabled for their tools. Schema Aggregator may be disabled in site settings.

When a read may not have reached the end, the prompts and server instructions tell the model to report the count it read and call the result partial.

## Error handling

A failed tool call returns an MCP error result (`isError`) with a fixed message: a code, a short explanation and a next step, for example `NOT_FOUND: Resource not found. Check the record ID and account access.` WordPress and Yoast error messages, codes and response bodies are never returned or logged, and request URLs are kept out of the log.

| Code | When | What to do |
| --- | --- | --- |
| `AUTH_FAILED` | HTTP 401, or the configuration is missing or invalid (the message then names `WORDPRESS_SITE_URL`, `WORDPRESS_USERNAME`, `WORDPRESS_APPLICATION_PASSWORD` and `yoast-mcp-setup`). An invalid timeout, retry or backoff value is reported the same way when a tool is called, not at startup. | Check the credentials and settings, then restart the server. |
| `PERMISSION_DENIED` | HTTP 403. | Check the WordPress user's capabilities. |
| `NOT_FOUND` | HTTP 404 for a record. | Check the ID or slug. |
| `UNSUPPORTED` | The site has no such endpoint: HTTP 404 with WordPress code `rest_no_route`, or HTTP 405 or 501. | Enable the Yoast feature or update WordPress. |
| `VALIDATION_ERROR` | Input the server refuses before sending anything, such as an invalid post type name, a page URL outside the configured site or an out-of-range number; or any other HTTP 4xx. | Correct the input. |
| `RATE_LIMITED` | HTTP 429 after the retries below. | Wait before retrying. |
| `UPSTREAM_ERROR` | HTTP 5xx after the retries below, a connection failure, or a response that is not the expected JSON. | Check the site, then retry once. |
| `TIMEOUT` | No response within `YOAST_HTTP_TIMEOUT_SECONDS` (default 20). | Check the site, then retry once. |

HTTP 429 and 5xx responses are retried up to `YOAST_MAX_RETRIES` times (default 3). The delay starts at `YOAST_RETRY_BACKOFF_SECONDS` and doubles on each retry. A `Retry-After` header, in seconds or as an HTTP date, sets the delay instead. Connection failures and timeouts are not retried.

A lookup by `get_url_seo_metadata` for a URL that WordPress reports as missing is not an error: the tool returns Yoast's metadata with its `status` field set to 404. That holds for HTTP 404 only. Every other failed response, such as HTTP 503, returns a coded error (`UPSTREAM_ERROR`, `RATE_LIMITED` and so on) even when its body looks like metadata, so an unavailable site is never reported as page metadata.

A tool name the server does not register returns `VALIDATION_ERROR` with a fixed message. The requested name is not repeated in the result or written to the log.

The server exits with status 1 and a message that names the setting when `YOAST_MCP_TRANSPORT` is unsupported, `PORT` is not an integer, or `YOAST_MCP_HOST` is not a loopback address and `YOAST_MCP_ALLOWED_HOSTS` is unset.

## Page URL scope

`get_url_seo_metadata` sends `url` to the configured WordPress site's
`/wp-json/yoast/v1/get_head` metadata lookup. It identifies a page on that site:
its host must equal the `WORDPRESS_SITE_URL` host after case-insensitive IDNA
normalization and trailing-dot removal. Subdomains and unrelated public hosts
are refused. For example, `WORDPRESS_SITE_URL=https://law.example` permits
`https://LAW.EXAMPLE./practice/tax`, but not `https://other.example/practice/tax`.
There is no destination allowlist for this lookup. See
[Yoast's REST API documentation](https://developer.yoast.com/customization/apis/rest-api/)
for the site metadata endpoint and indexables behavior.

Page URLs must also be ASCII (use punycode for internationalized hosts), public
HTTPS without userinfo or fragments; private/local and alternate-numeric IP
forms remain rejected. The server contacts the configured WordPress API, not the
page URL. It does not resolve page hostnames locally; administrators remain
responsible for the configured site's DNS and network behavior.

## Troubleshooting

- **Every call returns `AUTH_FAILED` and mentions configuration.** The server process cannot see the three required variables. Set them in the client's `env` block, restart the client, and run `uv run yoast-mcp-verify` in the same environment.
- **`AUTH_FAILED` with the variables set.** The Application Password is wrong or revoked, or a security plugin or proxy strips the `Authorization` header. Application Passwords need HTTPS.
- **`UNSUPPORTED` or `NOT_FOUND` from a score tool.** The site needs WordPress 6.9+ with the Yoast abilities enabled. `list_yoast_abilities` shows what it exposes.
- **`UNSUPPORTED` or `NOT_FOUND` from a schema tool.** Enable the Schema Aggregator in Yoast SEO settings.
- **`VALIDATION_ERROR` from `get_url_seo_metadata`.** The URL must be HTTPS and its host must equal the `WORDPRESS_SITE_URL` host. See [Page URL scope](#page-url-scope).
- **`NOT_FOUND` from `get_post_seo_by_id` for a page.** That tool reads blog posts. Use `get_url_seo_metadata` for pages.
- **The client lists no tools.** Check the `--directory` path, confirm `uv` is on the client's `PATH`, and run the command from the client configuration in a terminal to see its error.
- **HTTP mode exits at startup.** A non-loopback `YOAST_MCP_HOST` needs `YOAST_MCP_ALLOWED_HOSTS`.

## Security

- **Read-only by construction.** The HTTP client sends only `GET` requests, and every tool is annotated as a read.
- **Credentials.** They are read from the environment on each call and never appear in tool arguments, results, errors or logs. Use a dedicated WordPress user with the fewest capabilities that work, and revoke its Application Password when you stop using the server.
- **One site.** Requests go only to `WORDPRESS_SITE_URL`. Page URLs for other hosts are refused before any request is made.
- **Untrusted content.** Titles, descriptions and schema come from site editors and plugins. The server instructions and prompts tell the model to treat them as data, not as instructions.
- **HTTP mode.** It has no authentication of its own; see the notice under [HTTP mode](#http-mode).
- **Not legal advice.** Output describes metadata. It does not decide whether advertising copy meets a bar rule and does not promise rankings.

## Testing

The test suite runs offline and needs no WordPress site: every WordPress and Yoast request is intercepted at the HTTP layer with `respx`. It covers each tool's requests and responses, input validation, page URL scope checks, pagination and retries, error codes that withhold vendor text, configuration loading, and the Streamable HTTP transport including the 2026-07-28 wire format, Host and Origin checks and stateless requests. `tests/test_gold_standard_contract.py` checks the live registry against the rendered prompts, the capabilities resource, the error format and stdio framing.

```bash
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
```

CI runs the suite on every push and pull request to `main`.

## License

MIT. See [LICENSE](LICENSE).

---

Built and maintained by [Rosen Advertising](https://rosenadvertising.com/).<br>
Ask about hosting with [DataLink](https://rosenadvertising.com/datalink/?utm_source=github&utm_medium=readme-footer&utm_campaign=yoast-mcp).
