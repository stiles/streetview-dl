import json
import time
from unittest.mock import Mock, patch

import pytest
import requests
from click.testing import CliRunner
from PIL import Image

from streetview_dl.cli import main
from streetview_dl.core import StreetViewDownloader
from streetview_dl.metadata import StreetViewMetadata


def _download(width, height, quality):
    """Run download_panorama with tile fetching stubbed; return (image, zooms requested)."""
    metadata = StreetViewMetadata(
        pano_id="X", image_width=width, image_height=height, tile_width=512, tile_height=512
    )
    zooms = set()

    def fake_tile(self, session, pano_id, z, x, y):
        zooms.add(z)
        return Image.new("RGB", (512, 512), (10, 20, 30))

    downloader = StreetViewDownloader(api_key="test")
    with patch.object(StreetViewDownloader, "create_session", return_value="s"), patch.object(
        StreetViewDownloader, "fetch_tile", fake_tile
    ):
        image = downloader.download_panorama(metadata, quality=quality, concurrency=2)
    return image, zooms


@pytest.mark.parametrize(
    ("width", "height", "quality", "zoom", "size"),
    [
        # Current Google panoramas: unchanged behaviour.
        (16384, 8192, "high", 5, (16384, 8192)),
        (16384, 8192, "medium", 4, (8192, 4096)),
        (13312, 6656, "low", 3, (3328, 1664)),
        # 8192-wide user panoramas stop at zoom 4: high is clamped, medium is full size.
        (8192, 4096, "high", 4, (8192, 4096)),
        (8192, 4096, "medium", 4, (8192, 4096)),
        (8192, 4096, "low", 3, (4096, 2048)),
        # Smaller still: everything clamps to zoom 3.
        (4096, 2048, "high", 3, (4096, 2048)),
    ],
)
def test_download_uses_a_zoom_level_the_panorama_has(width, height, quality, zoom, size):
    image, zooms = _download(width, height, quality)
    assert zooms == {zoom}
    assert image.size == size


def test_failed_tile_aborts_download_instead_of_returning_black_image():
    downloader = StreetViewDownloader(api_key="test-key")
    downloader._session_cache = "test-session"
    metadata = StreetViewMetadata(
        pano_id="api-pano", image_width=1024, image_height=512,
        tile_width=512, tile_height=512,
    )
    with patch.object(downloader, "fetch_tile", side_effect=requests.HTTPError("Tile failed")):
        with pytest.raises(requests.HTTPError, match="Tile failed"):
            downloader.download_panorama(metadata, "high", concurrency=1)


@pytest.mark.parametrize("operation", ["session", "metadata", "tile"])
def test_api_permission_error_is_actionable_and_redacts_key(operation):
    key = "test-api-key-must-not-appear"
    downloader = StreetViewDownloader(api_key=key)
    response = requests.Response()
    response.status_code = 403
    response.url = f"https://tile.googleapis.com/v1/createSession?key={key}"
    response._content = json.dumps({
        "error": {
            "status": "PERMISSION_DENIED",
            "message": f"Permission denied on the service. key={key}",
            "details": [{
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "ACCESS_DENIED",
            }],
        }
    }).encode()
    downloader._http = Mock()
    downloader._http.post.return_value = response
    downloader._http.get.return_value = response

    with pytest.raises(requests.HTTPError) as exc:
        if operation == "session":
            downloader.create_session()
        elif operation == "metadata":
            downloader._session_cache = "test-session"
            downloader.get_metadata(pano_id="test-pano")
        else:
            downloader.fetch_tile("test-session", "test-pano", 3, 0, 0)

    message = str(exc.value)
    assert "403" in message
    assert "ACCESS_DENIED" in message
    assert "Permission denied on the service" in message
    assert "Map Tiles API" in message
    assert "billing" in message
    assert key not in message
    assert exc.value.response is response
    if operation == "session":
        assert downloader._session_cache is None


@pytest.mark.parametrize("body", [b"Forbidden", b'{"error": null}', b'[]'])
def test_nonstandard_api_error_does_not_expose_request_url(body):
    key = "test-api-key-must-not-appear"
    downloader = StreetViewDownloader(api_key=key)
    response = requests.Response()
    response.status_code = 403
    response.url = f"https://tile.googleapis.com/v1/createSession?key={key}"
    response._content = body
    downloader._http = Mock()
    downloader._http.post.return_value = response

    with pytest.raises(requests.HTTPError) as exc:
        downloader.create_session()

    assert "403" in str(exc.value)
    assert key not in str(exc.value)
    assert downloader._session_cache is None


def test_create_session_success_is_cached():
    downloader = StreetViewDownloader(api_key="test-key")
    response = requests.Response()
    response.status_code = 200
    response._content = b'{"session": "test-session"}'
    downloader._http = Mock()
    downloader._http.post.return_value = response

    assert downloader.create_session() == "test-session"
    assert downloader.create_session() == "test-session"
    downloader._http.post.assert_called_once()


@pytest.mark.parametrize("endpoint", ["createSession", "streetview/metadata"])
def test_bad_request_identifies_endpoint_without_query_secrets(endpoint):
    key = "test-key-not-for-output"
    downloader = StreetViewDownloader(api_key=key)
    response = requests.Response()
    response.status_code = 400
    response.url = (
        f"https://tile.googleapis.com/v1/{endpoint}"
        f"?key={key}&session=private-session&panoId=TEST"
    )
    response._content = b'{"error":{"code":400,"message":"Bad Request"}}'

    with pytest.raises(requests.HTTPError) as exc:
        downloader._raise_for_api_error(response)

    message = str(exc.value)
    assert f"/v1/{endpoint}" in message
    assert "HTTP 400" in message
    assert "Bad Request" in message
    assert key not in message
    assert "private-session" not in message
    assert "?" not in message


def test_legacy_api_error_includes_reason_and_parameter():
    downloader = StreetViewDownloader(api_key="test-key")
    response = requests.Response()
    response.status_code = 400
    response.url = "https://tile.googleapis.com/v1/streetview/metadata"
    response._content = json.dumps({
        "error": {
            "message": "Bad Request",
            "errors": [{
                "reason": "badRequest",
                "message": "Invalid panorama identifier",
                "location": "panoId",
            }],
        }
    }).encode()

    with pytest.raises(requests.HTTPError) as exc:
        downloader._raise_for_api_error(response)

    message = str(exc.value)
    assert "badRequest" in message
    assert "Invalid panorama identifier" in message
    assert "panoId" in message


@pytest.mark.parametrize("verbose", [False, True])
def test_cli_http_error_does_not_expose_key_even_in_traceback(verbose):
    key = "AIza" + "x" * 35
    response = requests.Response()
    response.status_code = 403
    response.url = f"https://tile.googleapis.com/v1/createSession?key={key}"
    response._content = b'{"error":{"message":"Permission denied on the service."}}'
    http = Mock()
    http.post.return_value = response
    url = "https://www.google.com/maps/@1,2,3a,75y,70h,99t/data=!3m6!1sTEST!2e10"
    args = [url, "--api-key", key, "--metadata-only"]
    if verbose:
        args.append("--verbose")

    with patch.object(StreetViewDownloader, "_build_session", return_value=http):
        result = CliRunner().invoke(main, args)

    assert result.exit_code == 1
    assert "Permission denied on the service" in " ".join(result.output.split())
    assert "Map Tiles API" in result.output
    assert key not in result.output


def test_failed_tile_cancels_the_tiles_still_queued():
    downloader = StreetViewDownloader(api_key="test-key")
    downloader._session_cache = "test-session"
    metadata = StreetViewMetadata(
        pano_id="X", image_width=16384, image_height=8192, tile_width=512, tile_height=512
    )
    requested = []

    def fetch_tile(session, pano_id, z, x, y):
        requested.append((x, y))
        if (x, y) == (0, 0):
            raise requests.HTTPError("Tile failed")
        time.sleep(0.005)
        return Image.new("RGB", (512, 512))

    with patch.object(downloader, "fetch_tile", side_effect=fetch_tile):
        with pytest.raises(requests.HTTPError, match="Tile failed"):
            downloader.download_panorama(metadata, "high", concurrency=4)

    assert len(requested) < 100  # of 512
