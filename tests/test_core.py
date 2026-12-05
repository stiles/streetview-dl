from unittest.mock import patch

import pytest
from PIL import Image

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
