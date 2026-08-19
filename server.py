# -*- coding: utf-8 -*-
"""
Unsplash MCP Server

An MCP server for fetching photos from Unsplash with proper attribution.
Designed for LLMs building content pages that need properly credited images,
optimized to minimize LLM context window usage via URL mapping and compact payloads.
"""

import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional, List, Dict, Union, Any

import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP

# Load environment variables
load_dotenv()

# Unsplash API base URL
UNSPLASH_API_BASE = "https://api.unsplash.com"

# Create the MCP server
mcp = FastMCP("Unsplash MCP Server")


@dataclass
class UnsplashPhoto:
    """
    Represents an Unsplash photo with full attribution data and all URLs.
    Used when compact=False or internally in the registry cache.
    """
    id: str
    description: Optional[str]
    alt_description: Optional[str]
    urls: Dict[str, str]
    width: int
    height: int
    color: str
    blur_hash: Optional[str]
    photographer_name: str
    photographer_username: str
    photographer_url: str
    photo_url: str
    attribution_text: str
    attribution_html: str


@dataclass
class CompactUnsplashPhoto:
    """
    Lightweight representation of an Unsplash photo to minimize LLM context usage.
    Full URLs and attribution can be resolved on-demand using resolve_photo().
    """
    id: str
    description: Optional[str]
    alt_description: Optional[str]
    photographer: str  # Format: "Name (@username)"
    width: int
    height: int
    color: str
    short_ref: str  # Format: "unsplash:<id>"


@dataclass
class ResolvedPhoto:
    """
    Detailed photo information with resolved single URL and ready-to-use attribution formats.
    """
    id: str
    url: str  # URL for requested size
    size: str
    description: Optional[str]
    alt_description: Optional[str]
    width: int
    height: int
    color: str
    photographer_name: str
    photographer_username: str
    photographer_url: str
    photo_url: str
    attribution_text: str
    attribution_html: str
    attribution_markdown: str


class PhotoRegistry:
    """
    Thread-safe bounded in-memory LRU cache for photo objects and URLs.
    Enables instant photo resolution without consuming extra Unsplash API quota.
    """
    def __init__(self, capacity: int = 1000):
        self.capacity = capacity
        self._cache: OrderedDict[str, UnsplashPhoto] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, photo_id: str) -> Optional[UnsplashPhoto]:
        with self._lock:
            if photo_id in self._cache:
                self._cache.move_to_end(photo_id)
                return self._cache[photo_id]
            return None

    def put(self, photo: UnsplashPhoto) -> None:
        with self._lock:
            self._cache[photo.id] = photo
            self._cache.move_to_end(photo.id)
            if len(self._cache) > self.capacity:
                self._cache.popitem(last=False)

    def put_many(self, photos: List[UnsplashPhoto]) -> None:
        with self._lock:
            for photo in photos:
                self._cache[photo.id] = photo
                self._cache.move_to_end(photo.id)
                if len(self._cache) > self.capacity:
                    self._cache.popitem(last=False)


# Global photo registry instance
photo_registry = PhotoRegistry(capacity=1000)


def _get_access_key() -> str:
    """Get the Unsplash API access key from environment."""
    access_key = os.getenv("UNSPLASH_ACCESS_KEY")
    if not access_key:
        raise ValueError(
            "Missing UNSPLASH_ACCESS_KEY environment variable. "
            "Get your key from https://unsplash.com/developers"
        )
    return access_key


def _get_headers() -> Dict[str, str]:
    """Get the headers for Unsplash API requests."""
    return {
        "Accept-Version": "v1",
        "Authorization": f"Client-ID {_get_access_key()}"
    }


def _parse_bool(val: Union[bool, str, int], default: bool = True) -> bool:
    """Robustly parse boolean arguments passed from LLM tool callers."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        val_str = val.strip().lower()
        if val_str in ("true", "1", "yes", "t"):
            return True
        if val_str in ("false", "0", "no", "f"):
            return False
    return default


def _clean_photo_id(photo_id: str) -> str:
    """Normalize photo IDs and short references (e.g. 'unsplash:abc123' -> 'abc123')."""
    cleaned = photo_id.strip()
    if cleaned.lower().startswith("unsplash:"):
        cleaned = cleaned[len("unsplash:"):]
    return cleaned


def _photo_to_dataclass(photo: dict) -> UnsplashPhoto:
    """Convert an Unsplash API photo response to our UnsplashPhoto dataclass."""
    user = photo.get("user", {})
    photographer_name = user.get("name", user.get("username", "Unknown"))
    photographer_username = user.get("username", "")
    photographer_url = (
        f"https://unsplash.com/@{photographer_username}?utm_source=mcp_server&utm_medium=referral"
        if photographer_username else "https://unsplash.com/?utm_source=mcp_server&utm_medium=referral"
    )
    photo_links = photo.get("links", {})
    photo_url = photo_links.get("html", f"https://unsplash.com/photos/{photo['id']}") + "?utm_source=mcp_server&utm_medium=referral"

    attribution_text = f"Photo by {photographer_name} on Unsplash"
    attribution_html = (
        f'Photo by <a href="{photographer_url}">{photographer_name}</a> '
        f'on <a href="https://unsplash.com/?utm_source=mcp_server&utm_medium=referral">Unsplash</a>'
    )

    return UnsplashPhoto(
        id=photo["id"],
        description=photo.get("description"),
        alt_description=photo.get("alt_description"),
        urls=photo.get("urls", {}),
        width=photo.get("width", 0),
        height=photo.get("height", 0),
        color=photo.get("color", "#000000"),
        blur_hash=photo.get("blur_hash"),
        photographer_name=photographer_name,
        photographer_username=photographer_username,
        photographer_url=photographer_url,
        photo_url=photo_url,
        attribution_text=attribution_text,
        attribution_html=attribution_html,
    )


def _photo_to_compact(photo: UnsplashPhoto) -> CompactUnsplashPhoto:
    """Convert an UnsplashPhoto into a compact representation for context-efficient LLM responses."""
    photographer_str = (
        f"{photo.photographer_name} (@{photo.photographer_username})"
        if photo.photographer_username else photo.photographer_name
    )
    return CompactUnsplashPhoto(
        id=photo.id,
        description=photo.description,
        alt_description=photo.alt_description,
        photographer=photographer_str,
        width=photo.width,
        height=photo.height,
        color=photo.color,
        short_ref=f"unsplash:{photo.id}"
    )


async def _get_or_fetch_photo(photo_id: str) -> UnsplashPhoto:
    """Retrieve photo from in-memory registry or fallback to Unsplash API on cache miss."""
    clean_id = _clean_photo_id(photo_id)
    cached = photo_registry.get(clean_id)
    if cached:
        return cached

    # Cache miss: fetch from Unsplash API
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{UNSPLASH_API_BASE}/photos/{clean_id}",
            headers=_get_headers(),
            timeout=30.0
        )
        response.raise_for_status()
        photo_data = response.json()
        photo_obj = _photo_to_dataclass(photo_data)
        photo_registry.put(photo_obj)
        return photo_obj


@mcp.tool()
async def search_photos(
    query: str,
    page: Union[int, str] = 1,
    per_page: Union[int, str] = 10,
    order_by: str = "relevant",
    color: Optional[str] = None,
    orientation: Optional[str] = None,
    content_filter: str = "low",
    compact: Union[bool, str] = True
) -> Union[List[CompactUnsplashPhoto], List[UnsplashPhoto]]:
    """
    Search for photos on Unsplash by keyword.

    By default (`compact=True`), returns context-optimized lightweight photo summaries
    (id, description, photographer, dimensions, short_ref) saving ~85-90% context tokens.
    After selecting a photo, call `resolve_photo(photo_id)` to get the specific image URL
    and attribution strings.

    Args:
        query: Search keyword(s), e.g. "mountain landscape", "coffee shop interior"
        page: Page number for pagination (default: 1)
        per_page: Number of results per page, 1-30 (default: 10)
        order_by: Sort order - "relevant" (best match) or "latest" (newest first)
        color: Filter by color - black_and_white, black, white, yellow, orange,
               red, purple, magenta, green, teal, blue
        orientation: Filter by orientation - landscape, portrait, squarish
        content_filter: Safety filter - "low" (default) or "high" (stricter)
        compact: When True (default), returns compact photo summaries to save context.
                 When False, returns full photos with all 5 URLs.

    Returns:
        List of CompactUnsplashPhoto objects (or full UnsplashPhoto if compact=False).
    """
    # Ensure page and per_page are integers
    try:
        page_int = int(page)
    except (ValueError, TypeError):
        page_int = 1

    try:
        per_page_int = int(per_page)
    except (ValueError, TypeError):
        per_page_int = 10

    is_compact = _parse_bool(compact, default=True)

    # Build request parameters
    params = {
        "query": query,
        "page": max(1, page_int),
        "per_page": min(max(1, per_page_int), 30),
        "order_by": order_by,
        "content_filter": content_filter,
    }

    if color:
        params["color"] = color
    if orientation:
        params["orientation"] = orientation

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{UNSPLASH_API_BASE}/search/photos",
                params=params,
                headers=_get_headers(),
                timeout=30.0
            )
            response.raise_for_status()
            data = response.json()

            full_photos = [_photo_to_dataclass(photo) for photo in data["results"]]
            # Store in registry for zero-cost resolution
            photo_registry.put_many(full_photos)

            if is_compact:
                return [_photo_to_compact(photo) for photo in full_photos]
            return full_photos

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise ValueError("Invalid Unsplash API key. Check your UNSPLASH_ACCESS_KEY.")
        elif e.response.status_code == 403:
            raise ValueError("Rate limit exceeded. Unsplash allows 50 requests/hour in demo mode.")
        else:
            raise ValueError(f"Unsplash API error: {e.response.status_code} - {e.response.text}")
    except httpx.TimeoutException:
        raise ValueError("Request timed out. Please try again.")
    except Exception as e:
        raise ValueError(f"Failed to search photos: {str(e)}")


@mcp.tool()
async def get_random_photos(
    query: Optional[str] = None,
    count: Union[int, str] = 1,
    orientation: Optional[str] = None,
    content_filter: str = "low",
    compact: Union[bool, str] = True
) -> Union[List[CompactUnsplashPhoto], List[UnsplashPhoto]]:
    """
    Get random photos from Unsplash, optionally filtered by keyword.

    By default (`compact=True`), returns context-optimized lightweight photo summaries.
    Call `resolve_photo(photo_id)` to get the image URL and attribution for selected photo(s).

    Args:
        query: Optional keyword to filter random photos (e.g. "nature", "technology")
        count: Number of random photos to return, 1-30 (default: 1)
        orientation: Filter by orientation - landscape, portrait, squarish
        content_filter: Safety filter - "low" (default) or "high" (stricter)
        compact: When True (default), returns compact photo summaries to save context.

    Returns:
        List of CompactUnsplashPhoto objects (or full UnsplashPhoto if compact=False).
    """
    try:
        count_int = int(count)
    except (ValueError, TypeError):
        count_int = 1

    count_int = min(max(1, count_int), 30)
    is_compact = _parse_bool(compact, default=True)

    params = {
        "count": count_int,
        "content_filter": content_filter,
    }

    if query:
        params["query"] = query
    if orientation:
        params["orientation"] = orientation

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{UNSPLASH_API_BASE}/photos/random",
                params=params,
                headers=_get_headers(),
                timeout=30.0
            )
            response.raise_for_status()
            data = response.json()

            if isinstance(data, list):
                raw_list = data
            else:
                raw_list = [data]

            full_photos = [_photo_to_dataclass(photo) for photo in raw_list]
            photo_registry.put_many(full_photos)

            if is_compact:
                return [_photo_to_compact(photo) for photo in full_photos]
            return full_photos

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise ValueError("Invalid Unsplash API key. Check your UNSPLASH_ACCESS_KEY.")
        elif e.response.status_code == 403:
            raise ValueError("Rate limit exceeded. Unsplash allows 50 requests/hour in demo mode.")
        else:
            raise ValueError(f"Unsplash API error: {e.response.status_code} - {e.response.text}")
    except httpx.TimeoutException:
        raise ValueError("Request timed out. Please try again.")
    except Exception as e:
        raise ValueError(f"Failed to get random photos: {str(e)}")


@mcp.tool()
async def resolve_photo(
    photo_id: str,
    size: str = "regular"
) -> ResolvedPhoto:
    """
    Resolve a photo ID or short reference (`unsplash:<id>`) to its specific image URL
    and complete attribution formats (HTML, Markdown, Plain Text).

    Use this tool after selecting a photo from `search_photos` or `get_random_photos`.

    Args:
        photo_id: The photo ID or reference (e.g. "abc123xyz" or "unsplash:abc123xyz")
        size: Desired image size - "regular" (default, 1080w), "small" (400w),
              "thumb" (200w), "full" (full resolution), or "raw"

    Returns:
        ResolvedPhoto object containing direct image URL, dimensions, and attribution formats.

    Example:
        # Resolve selected photo to regular size URL:
        resolved = resolve_photo("abc123xyz", size="regular")
        # Use resolved.url in <img src="..."> or Markdown ![alt](url)
        # Use resolved.attribution_html or resolved.attribution_markdown for credit
    """
    clean_id = _clean_photo_id(photo_id)
    if not clean_id:
        raise ValueError("photo_id is required")

    valid_sizes = ["raw", "full", "regular", "small", "thumb"]
    target_size = size.lower().strip() if size else "regular"
    if target_size not in valid_sizes:
        target_size = "regular"

    try:
        photo = await _get_or_fetch_photo(clean_id)
        image_url = photo.urls.get(target_size, photo.urls.get("regular", ""))
        attribution_md = (
            f"Photo by [{photo.photographer_name}]({photo.photographer_url}) on "
            f"[Unsplash](https://unsplash.com/?utm_source=mcp_server&utm_medium=referral)"
        )

        return ResolvedPhoto(
            id=photo.id,
            url=image_url,
            size=target_size,
            description=photo.description,
            alt_description=photo.alt_description,
            width=photo.width,
            height=photo.height,
            color=photo.color,
            photographer_name=photo.photographer_name,
            photographer_username=photo.photographer_username,
            photographer_url=photo.photographer_url,
            photo_url=photo.photo_url,
            attribution_text=photo.attribution_text,
            attribution_html=photo.attribution_html,
            attribution_markdown=attribution_md,
        )

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            raise ValueError(f"Photo not found: {clean_id}")
        elif e.response.status_code == 401:
            raise ValueError("Invalid Unsplash API key. Check your UNSPLASH_ACCESS_KEY.")
        else:
            raise ValueError(f"Unsplash API error: {e.response.status_code} - {e.response.text}")
    except Exception as e:
        raise ValueError(f"Failed to resolve photo '{clean_id}': {str(e)}")


@mcp.tool()
async def resolve_photos_batch(
    photo_ids: List[str],
    size: str = "regular"
) -> List[Dict[str, Any]]:
    """
    Resolve multiple photo IDs or short references in a single tool call.

    Args:
        photo_ids: List of photo IDs or references (e.g. ["id1", "unsplash:id2"])
        size: Desired image size - "regular" (default), "small", "thumb", "full", "raw"

    Returns:
        List of dictionaries with id, url, alt_description, attribution_html, and attribution_markdown.
    """
    if not photo_ids:
        return []

    results = []
    for pid in photo_ids:
        try:
            resolved = await resolve_photo(pid, size=size)
            results.append({
                "id": resolved.id,
                "url": resolved.url,
                "size": resolved.size,
                "alt_description": resolved.alt_description or resolved.description or "",
                "attribution_html": resolved.attribution_html,
                "attribution_markdown": resolved.attribution_markdown,
            })
        except Exception as e:
            results.append({
                "id": pid,
                "error": str(e)
            })
    return results


@mcp.tool()
async def get_photo_attribution(
    photo_id: str,
    format: str = "html"
) -> str:
    """
    Get ready-to-use attribution for an Unsplash photo.

    Args:
        photo_id: Photo ID or reference (e.g. "abc123xyz" or "unsplash:abc123xyz")
        format: Format style - "html" (default), "markdown", or "text"

    Returns:
        Formatted attribution credit string.
    """
    clean_id = _clean_photo_id(photo_id)
    if not clean_id:
        raise ValueError("photo_id is required")

    photo = await _get_or_fetch_photo(clean_id)
    fmt = format.lower().strip()
    if fmt == "markdown":
        return (
            f"Photo by [{photo.photographer_name}]({photo.photographer_url}) on "
            f"[Unsplash](https://unsplash.com/?utm_source=mcp_server&utm_medium=referral)"
        )
    elif fmt == "text":
        return photo.attribution_text
    else:
        return photo.attribution_html


@mcp.tool()
async def track_download(photo_id: str) -> str:
    """
    Track a photo download (REQUIRED by Unsplash API guidelines).

    You MUST call this function when a user downloads or saves a photo.
    This is required by Unsplash's API guidelines to properly credit
    photographers and track usage statistics.

    Call this AFTER the user confirms they want to download/use the image,
    not when just displaying search results.

    Args:
        photo_id: The photo ID from a previous search_photos or get_random_photos result

    Returns:
        The download URL for the photo (full resolution)

    Example:
        # User selected a photo to download
        download_url = track_download("abc123xyz")
        # Now serve or redirect to download_url
    """
    clean_id = _clean_photo_id(photo_id)
    if not clean_id:
        raise ValueError("photo_id is required")

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{UNSPLASH_API_BASE}/photos/{clean_id}/download",
                headers=_get_headers(),
                timeout=30.0
            )
            response.raise_for_status()
            data = response.json()

            return data.get("url", "")

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise ValueError("Invalid Unsplash API key. Check your UNSPLASH_ACCESS_KEY.")
        elif e.response.status_code == 404:
            raise ValueError(f"Photo not found: {clean_id}")
        elif e.response.status_code == 403:
            raise ValueError("Rate limit exceeded. Unsplash allows 50 requests/hour in demo mode.")
        else:
            raise ValueError(f"Unsplash API error: {e.response.status_code} - {e.response.text}")
    except httpx.TimeoutException:
        raise ValueError("Request timed out. Please try again.")
    except Exception as e:
        raise ValueError(f"Failed to track download: {str(e)}")


if __name__ == "__main__":
    mcp.run()
