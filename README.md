# Unsplash MCP Server

An MCP (Model Context Protocol) server for fetching photos from [Unsplash](https://unsplash.com) with **proper attribution**. Designed for LLMs building content pages that need properly credited images.

## Features

- **Search Photos** - Find photos by keyword with filters (color, orientation)
- **Random Photos** - Get random photos for variety in content
- **Download Tracking** - Compliant with Unsplash API guidelines
- **Full Attribution** - Every photo includes ready-to-use attribution text and HTML
- **LLM-Optimized** - Pre-formatted attribution strings for easy embedding

## Why This Server?

Unsplash requires proper attribution when using their photos. This server makes it easy by including:

- `attribution_text`: Plain text like "Photo by John Doe on Unsplash"
- `attribution_html`: Full HTML with proper links for web pages

```html
Photo by <a href="https://unsplash.com/@johndoe">John Doe</a> on <a href="https://unsplash.com">Unsplash</a>
```

## Installation

### Prerequisites

- Python 3.11+
- An Unsplash API access key ([Get one here](https://unsplash.com/developers))

### Quick Start

```bash
# Clone the repository
git clone https://github.com/cevatkerim/unsplash-mcp.git
cd unsplash-mcp

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install fastmcp httpx python-dotenv

# Set your API key
echo "UNSPLASH_ACCESS_KEY=your_key_here" > .env

# Run the server
fastmcp run server.py
```

## Configuration

### Claude Code

Add to your `~/.claude.json` (user-level) or project `.mcp.json`:

```json
{
  "mcpServers": {
    "unsplash": {
      "type": "stdio",
      "command": "/path/to/unsplash-mcp/.venv/bin/fastmcp",
      "args": ["run", "/path/to/unsplash-mcp/server.py"],
      "env": {
        "UNSPLASH_ACCESS_KEY": "your_access_key_here"
      }
    }
  }
}
```

### Cursor

Add to your Cursor MCP settings:

```json
{
  "mcpServers": {
    "unsplash": {
      "command": "/path/to/unsplash-mcp/.venv/bin/fastmcp",
      "args": ["run", "/path/to/unsplash-mcp/server.py"],
      "env": {
        "UNSPLASH_ACCESS_KEY": "your_access_key_here"
      }
    }
  }
}
```

### Windsurf / Cline

Add to your MCP configuration:

```json
{
  "unsplash": {
    "command": "/path/to/unsplash-mcp/.venv/bin/fastmcp",
    "args": ["run", "/path/to/unsplash-mcp/server.py"],
    "env": {
      "UNSPLASH_ACCESS_KEY": "your_access_key_here"
    }
  }
}
```

## Tools

### `search_photos`

Search for photos by keyword with optional filters. Returns context-optimized compact summaries by default (~85% token savings).

**Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `query` | string | required | Search keyword(s) |
| `page` | int | 1 | Page number |
| `per_page` | int | 10 | Results per page (1-30) |
| `order_by` | string | "relevant" | Sort: "relevant" or "latest" |
| `color` | string | null | Color filter (see below) |
| `orientation` | string | null | "landscape", "portrait", "squarish" |
| `content_filter` | string | "low" | Safety: "low" or "high" |
| `compact` | bool | true | Set false to return full URLs upfront |

**Color options:** `black_and_white`, `black`, `white`, `yellow`, `orange`, `red`, `purple`, `magenta`, `green`, `teal`, `blue`

**Example:**
```python
photos = search_photos("mountain sunset", per_page=5, orientation="landscape")
```

### `get_random_photos`

Get random photos, optionally filtered by keyword. Returns context-optimized compact summaries by default.

**Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `query` | string | null | Optional keyword filter |
| `count` | int | 1 | Number of photos (1-30) |
| `orientation` | string | null | "landscape", "portrait", "squarish" |
| `content_filter` | string | "low" | Safety: "low" or "high" |
| `compact` | bool | true | Set false to return full URLs upfront |

**Example:**
```python
photos = get_random_photos(query="nature", count=3, orientation="landscape")
```

### `resolve_photo`

Resolve a selected photo ID or short reference to a specific image URL and ready-to-use attribution strings (HTML, Markdown, Plain Text).

**Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `photo_id` | string | required | Photo ID or reference (e.g. `abc123` or `unsplash:abc123`) |
| `size` | string | "regular" | `regular` (1080w), `small` (400w), `thumb` (200w), `full`, or `raw` |

**Example:**
```python
resolved = resolve_photo("abc123xyz", size="regular")
# Access resolved.url, resolved.attribution_html, resolved.attribution_markdown
```

### `resolve_photos_batch`

Resolve multiple photo IDs in a single tool call.

**Parameters:**
| Parameter | Type | Description |
|-----------|------|-------------|
| `photo_ids` | list[string] | List of photo IDs to resolve |
| `size` | string | Image size (default: "regular") |

### `get_photo_attribution`

Get attribution string formatted for direct insertion.

**Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `photo_id` | string | required | Photo ID or reference |
| `format` | string | "html" | "html", "markdown", or "text" |

### `track_download`

Track a photo download (required by Unsplash API guidelines).

**Parameters:**
| Parameter | Type | Description |
|-----------|------|-------------|
| `photo_id` | string | Photo ID from search results |

**Example:**
```
track_download("abc123xyz")
```

## Response Formats

### 1. Compact Photo (Default from Search / Random)

Optimized to save ~85-90% context tokens during search:

```json
{
    "id": "abc123xyz",
    "description": "A beautiful mountain landscape",
    "alt_description": "snow-capped mountains under blue sky",
    "photographer": "John Doe (@johndoe)",
    "width": 4000,
    "height": 3000,
    "color": "#a3c4f3",
    "short_ref": "unsplash:abc123xyz"
}
```

### 2. Resolved Photo (From `resolve_photo`)

Returned when resolving a specific photo:

```json
{
    "id": "abc123xyz",
    "url": "https://images.unsplash.com/photo-123...?w=1080&...",
    "size": "regular",
    "description": "A beautiful mountain landscape",
    "alt_description": "snow-capped mountains under blue sky",
    "width": 4000,
    "height": 3000,
    "color": "#a3c4f3",
    "photographer_name": "John Doe",
    "photographer_username": "johndoe",
    "photographer_url": "https://unsplash.com/@johndoe?utm_source=...",
    "photo_url": "https://unsplash.com/photos/abc123xyz?utm_source=...",
    "attribution_text": "Photo by John Doe on Unsplash",
    "attribution_html": "Photo by <a href=\"...\">John Doe</a> on <a href=\"...\">Unsplash</a>",
    "attribution_markdown": "Photo by [John Doe](...) on [Unsplash](...)"
}
```

## Usage Example (Two-Stage Workflow)

When an LLM builds a content page:

1. **Search (Lightweight)**:
   ```python
   photos = search_photos("coffee shop interior", per_page=5)
   # Returns 5 compact summaries without heavy URLs
   ```

2. **Resolve Selected Photo**:
   ```python
   selected = resolve_photo(photos[0].id, size="regular")
   ```

3. **Embed in Content**:
   ```html
   <img src="{selected.url}" alt="{selected.alt_description}">
   <p class="attribution">{selected.attribution_html}</p>
   ```

4. **Track Download** (if downloading/saving):
   ```python
   download_url = track_download(selected.id)
   ```

## Unsplash API Guidelines

This server helps you comply with [Unsplash API guidelines](https://unsplash.com/api-terms):

1. **Attribution** - Always credit the photographer and Unsplash (use `attribution_html`)
2. **Hotlinking** - Use the provided URLs directly (enables view tracking)
3. **Download tracking** - Call `track_download()` when users download images

## Rate Limits

- **Demo mode**: 50 requests/hour
- **Production**: 5,000 requests/hour (after approval)

## License

MIT License - See [LICENSE](LICENSE) file.

## Contributing

Contributions welcome! Please feel free to submit a Pull Request.

## Support

If you find this project useful, consider buying me a coffee!

<a href="https://www.buymeacoffee.com/cevatkerim" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me A Coffee" style="height: 60px !important;width: 217px !important;" ></a>

## Acknowledgments

- [Unsplash](https://unsplash.com) for providing an amazing free photo API
- [FastMCP](https://github.com/jlowin/fastmcp) for the MCP server framework
