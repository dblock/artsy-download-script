#!/usr/bin/env python3
"""Download full-size images of an artwork from artsy.net."""

import argparse
import io
import json
import math
import os
import sys
import urllib.parse
import urllib.request

from PIL import Image

API_URL = "https://metaphysics-production.artsy.net/v2"
USER_AGENT = "artsy-download-script"
QUERY = """
query Artwork($id: String!) {
  artwork(id: $id) {
    slug
    images {
      deepZoom {
        Image { Format TileSize Overlap Url Size { Width Height } }
      }
    }
  }
}
"""


class DownloadError(Exception):
    """An error reported to the user without a traceback."""


def http_get(url, data=None):
    """Return the body of a GET, or of a JSON POST when data is given."""
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def slug_from_url(url):
    """Return the artwork slug from an artsy.net artwork URL or a bare slug."""
    url = url.strip()
    if url and "/" not in url:
        return url
    parts = [p for p in urllib.parse.urlparse(url).path.split("/") if p]
    if len(parts) >= 2 and parts[-2] == "artwork":
        return parts[-1]
    raise DownloadError(f"{url!r} is not an Artsy artwork URL.")


def fetch_artwork(slug):
    """Return the artwork's slug and images from the Artsy GraphQL API."""
    body = json.dumps({"query": QUERY, "variables": {"id": slug}}).encode()
    try:
        result = json.loads(http_get(API_URL, body))
    except OSError as e:
        raise DownloadError(f"Could not reach the Artsy API: {e}.") from e
    except ValueError as e:
        raise DownloadError("The Artsy API returned an invalid response.") from e
    if result.get("errors"):
        messages = "; ".join(error.get("message", "") for error in result["errors"])
        raise DownloadError(f"The Artsy API returned an error: {messages}.")
    artwork = (result.get("data") or {}).get("artwork")
    if not artwork:
        raise DownloadError(f"Could not find an artwork called {slug}.")
    return artwork


def max_level(width, height):
    """Return the Deep Zoom level that holds the full-size image."""
    return math.ceil(math.log2(max(width, height)))


def stitch(deep_zoom):
    """Download every tile of a Deep Zoom image and return the full image."""
    width = deep_zoom["Size"]["Width"]
    height = deep_zoom["Size"]["Height"]
    tile_size = deep_zoom["TileSize"]
    overlap = deep_zoom.get("Overlap") or 0
    level = max_level(width, height)
    image = Image.new("RGB", (width, height))
    for x in range(math.ceil(width / tile_size)):
        for y in range(math.ceil(height / tile_size)):
            url = f"{deep_zoom['Url']}{level}/{x}_{y}.{deep_zoom['Format']}"
            try:
                tile = Image.open(io.BytesIO(http_get(url)))
            except OSError as e:
                raise DownloadError(f"Could not download {url}: {e}.") from e
            left = x * tile_size - (overlap if x else 0)
            top = y * tile_size - (overlap if y else 0)
            image.paste(tile.convert("RGB"), (left, top))
    return image


def download(url, output_dir="."):
    """Download every zoomable image of an artwork and return the file paths."""
    artwork = fetch_artwork(slug_from_url(url))
    os.makedirs(output_dir, exist_ok=True)
    paths = []
    for number, image in enumerate(artwork.get("images") or []):
        deep_zoom = (image.get("deepZoom") or {}).get("Image")
        if not deep_zoom:
            continue
        path = os.path.join(output_dir, f"{artwork['slug']}.{number}.{deep_zoom['Format']}")
        stitch(deep_zoom).save(path)
        size = deep_zoom["Size"]
        print(f"Saved {path} at {size['Width']}x{size['Height']}.")
        paths.append(path)
    if not paths:
        raise DownloadError("The artwork has no full-size images to download.")
    return paths


def main(argv=None):
    parser = argparse.ArgumentParser(description="Download full-size images of an artwork from artsy.net.")
    parser.add_argument("url", nargs="?", help="artwork URL, such as https://www.artsy.net/artwork/<slug>")
    parser.add_argument("-o", "--output-dir", default=".", help="directory to save images to (default: current directory)")
    args = parser.parse_args(argv)
    url = args.url or input("Enter the Artsy URL of the artwork you'd like to download: ")
    try:
        download(url, args.output_dir)
    except DownloadError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
