import io
import json
import math
import os
import subprocess
import sys
import urllib.error

import pytest
from PIL import Image, ImageChops

import download

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TILES_URL = "https://tiles.example/abc/dztiles/"


def make_image(width, height):
    """Return an image whose every pixel differs from its neighbours."""
    image = Image.new("RGB", (width, height))
    image.putdata([(x % 256, y % 256, (x * 7 + y * 13) % 256) for y in range(height) for x in range(width)])
    return image


def make_tiles(image, tile_size, overlap, fmt="png"):
    """Cut an image into Deep Zoom tiles at its full-size level, keyed by URL."""
    width, height = image.size
    level = download.max_level(width, height)
    tiles = {}
    for x in range(math.ceil(width / tile_size)):
        for y in range(math.ceil(height / tile_size)):
            box = (
                max(x * tile_size - overlap, 0),
                max(y * tile_size - overlap, 0),
                min((x + 1) * tile_size + overlap, width),
                min((y + 1) * tile_size + overlap, height),
            )
            buffer = io.BytesIO()
            image.crop(box).save(buffer, fmt)
            tiles[f"{TILES_URL}{level}/{x}_{y}.{fmt}"] = buffer.getvalue()
    return tiles


def deep_zoom(width, height, tile_size, overlap, fmt="png"):
    return {
        "Format": fmt,
        "TileSize": tile_size,
        "Overlap": overlap,
        "Url": TILES_URL,
        "Size": {"Width": width, "Height": height},
    }


@pytest.fixture
def server(monkeypatch):
    """Serve fake API responses and tiles in place of the network."""
    state = {"api": None, "tiles": {}, "requests": []}

    def http_get(url, data=None):
        state["requests"].append((url, data))
        if url == download.API_URL:
            return json.dumps(state["api"]).encode()
        if url in state["tiles"]:
            return state["tiles"][url]
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(download, "http_get", http_get)
    return state


@pytest.mark.parametrize(
    "url, slug",
    [
        ("https://www.artsy.net/artwork/johannes-vermeer-view-of-delft", "johannes-vermeer-view-of-delft"),
        ("http://artsy.net/artwork/johannes-vermeer-view-of-delft/", "johannes-vermeer-view-of-delft"),
        ("https://www.artsy.net/artwork/johannes-vermeer-view-of-delft?utm=x#top", "johannes-vermeer-view-of-delft"),
        ("  johannes-vermeer-view-of-delft\n", "johannes-vermeer-view-of-delft"),
    ],
)
def test_slug_from_url(url, slug):
    assert download.slug_from_url(url) == slug


@pytest.mark.parametrize("url", ["", "https://www.artsy.net/artist/johannes-vermeer", "https://www.artsy.net/"])
def test_slug_from_url_rejects_other_urls(url):
    with pytest.raises(download.DownloadError, match="is not an Artsy artwork URL"):
        download.slug_from_url(url)


@pytest.mark.parametrize("width, height, level", [(1, 1, 0), (2, 1, 1), (512, 300, 9), (513, 300, 10), (6360, 5447, 13)])
def test_max_level(width, height, level):
    assert download.max_level(width, height) == level


@pytest.mark.parametrize("overlap", [0, 1, 2])
@pytest.mark.parametrize("width, height", [(100, 60), (256, 256), (300, 513), (700, 257)])
def test_stitch_reassembles_tiles(server, width, height, overlap):
    original = make_image(width, height)
    server["tiles"] = make_tiles(original, 128, overlap)
    stitched = download.stitch(deep_zoom(width, height, 128, overlap))
    assert stitched.size == (width, height)
    assert ImageChops.difference(stitched, original).getbbox() is None
    assert len(server["requests"]) == len(server["tiles"])


def test_stitch_converts_tile_modes(server):
    original = make_image(50, 40).convert("RGBA")
    server["tiles"] = make_tiles(original, 64, 0)
    assert download.stitch(deep_zoom(50, 40, 64, 0)).mode == "RGB"


def test_stitch_reports_missing_tile(server):
    server["tiles"] = make_tiles(make_image(300, 100), 128, 0)
    del server["tiles"][f"{TILES_URL}9/1_0.png"]
    with pytest.raises(download.DownloadError, match=r"Could not download .*/9/1_0\.png: HTTP Error 403"):
        download.stitch(deep_zoom(300, 100, 128, 0))


def test_fetch_artwork_sends_query(server):
    server["api"] = {"data": {"artwork": {"slug": "a-slug", "images": []}}}
    assert download.fetch_artwork("a-slug") == {"slug": "a-slug", "images": []}
    url, data = server["requests"][0]
    body = json.loads(data)
    assert url == download.API_URL
    assert body["variables"] == {"id": "a-slug"}
    assert "deepZoom" in body["query"]


def test_fetch_artwork_reports_api_errors(server):
    server["api"] = {"errors": [{"message": "Artwork Not Found"}], "data": {"artwork": None}}
    with pytest.raises(download.DownloadError, match="The Artsy API returned an error: Artwork Not Found."):
        download.fetch_artwork("missing")


def test_fetch_artwork_reports_missing_artwork(server):
    server["api"] = {"data": {"artwork": None}}
    with pytest.raises(download.DownloadError, match="Could not find an artwork called missing."):
        download.fetch_artwork("missing")


def test_fetch_artwork_reports_network_errors(monkeypatch):
    def http_get(url, data=None):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(download, "http_get", http_get)
    with pytest.raises(download.DownloadError, match="Could not reach the Artsy API"):
        download.fetch_artwork("a-slug")


def test_fetch_artwork_reports_invalid_responses(monkeypatch):
    monkeypatch.setattr(download, "http_get", lambda url, data=None: b"<html>Just a moment...</html>")
    with pytest.raises(download.DownloadError, match="The Artsy API returned an invalid response"):
        download.fetch_artwork("a-slug")


def test_main_downloads_every_zoomable_image(server, tmp_path, capsys):
    first, second = make_image(300, 200), make_image(90, 120)
    server["api"] = {
        "data": {
            "artwork": {
                "slug": "an-artwork",
                "images": [
                    {"deepZoom": {"Image": deep_zoom(300, 200, 128, 1)}},
                    {"deepZoom": None},
                    {"deepZoom": {"Image": deep_zoom(90, 120, 64, 0, "jpg")}},
                ],
            }
        }
    }
    server["tiles"] = {**make_tiles(first, 128, 1), **make_tiles(second, 64, 0, "jpeg")}
    server["tiles"] = {url.replace(".jpeg", ".jpg"): body for url, body in server["tiles"].items()}
    output = tmp_path / "images"

    assert download.main(["https://www.artsy.net/artwork/an-artwork", "-o", str(output)]) == 0

    assert sorted(os.listdir(output)) == ["an-artwork.0.png", "an-artwork.2.jpg"]
    assert ImageChops.difference(Image.open(output / "an-artwork.0.png"), first).getbbox() is None
    assert Image.open(output / "an-artwork.2.jpg").size == (90, 120)
    out = capsys.readouterr().out
    assert f"Saved {output / 'an-artwork.0.png'} at 300x200." in out
    assert f"Saved {output / 'an-artwork.2.jpg'} at 90x120." in out


def test_main_prompts_for_url(server, tmp_path, monkeypatch):
    server["api"] = {"data": {"artwork": {"slug": "prompted", "images": [{"deepZoom": {"Image": deep_zoom(10, 10, 16, 0)}}]}}}
    server["tiles"] = make_tiles(make_image(10, 10), 16, 0)
    monkeypatch.setattr("builtins.input", lambda prompt: "https://www.artsy.net/artwork/prompted")
    assert download.main(["-o", str(tmp_path)]) == 0
    assert os.listdir(tmp_path) == ["prompted.0.png"]


def test_main_reports_artworks_without_zoomable_images(server, tmp_path, capsys):
    server["api"] = {"data": {"artwork": {"slug": "no-zoom", "images": [{"deepZoom": None}]}}}
    assert download.main(["no-zoom", "-o", str(tmp_path)]) == 1
    assert capsys.readouterr().err == "Error: The artwork has no full-size images to download.\n"
    assert os.listdir(tmp_path) == []


def run_cli(*args):
    return subprocess.run([sys.executable, os.path.join(ROOT, "download.py"), *args], capture_output=True, text=True, timeout=600)


def test_cli_help():
    result = run_cli("--help")
    assert result.returncode == 0
    assert "Download full-size images of an artwork from artsy.net." in result.stdout


def test_cli_rejects_non_artwork_urls():
    result = run_cli("https://www.artsy.net/artist/johannes-vermeer")
    assert result.returncode == 1
    assert result.stderr == "Error: 'https://www.artsy.net/artist/johannes-vermeer' is not an Artsy artwork URL.\n"


@pytest.mark.skipif(not os.environ.get("ARTSY_LIVE"), reason="set ARTSY_LIVE=1 to download from artsy.net")
def test_cli_downloads_from_artsy(tmp_path):
    result = run_cli("https://www.artsy.net/artwork/johannes-vermeer-view-of-delft-netherlands-after-the-fire", "-o", str(tmp_path))
    assert result.returncode == 0, result.stderr
    path = tmp_path / "johannes-vermeer-view-of-delft-netherlands-after-the-fire.0.jpg"
    assert Image.open(path).size == (6360, 5447)
