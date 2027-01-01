from unittest.mock import Mock, patch

import pytest
import requests
from click.testing import CliRunner
from PIL import Image

from streetview_dl.cli import main, query_command
from streetview_dl.core import StreetViewDownloader
from streetview_dl.metadata import StreetViewMetadata

KEY = "AIza" + "x" * 35
URL = "https://www.google.com/maps/@34.0,-118.0,3a,75y,90h,90t/data=!3m7!1e1!3m5!1sPANO!2e0"


def _http_error(status):
    response = requests.Response()
    response.status_code = status
    response.url = f"https://tile.googleapis.com/v1/x?session=SECRET&key={KEY}"
    try:
        response.raise_for_status()
    except requests.HTTPError as error:
        return error


@pytest.fixture
def api(tmp_path, monkeypatch):
    """Stub the network, run in a temp directory, and allow overriding metadata."""
    monkeypatch.chdir(tmp_path)
    fields = {"heading": 180.0}

    def get_metadata(self, pano_id=None, **kwargs):
        return StreetViewMetadata(
            pano_id=pano_id or "PANO", image_width=2048, image_height=1024,
            tile_width=512, tile_height=512, lat=34.0, lng=-118.0, date="2020-01", **{k: v for k, v in fields.items() if k != "tiles"},
        )

    def fetch_tile(self, session, pano_id, z, x, y):
        fields["tiles"] = fields.get("tiles", 0) + 1
        return Image.new("RGB", (512, 512), (x * 60, 0, 0))

    monkeypatch.setattr(StreetViewDownloader, "create_session", lambda self: "s")
    monkeypatch.setattr(StreetViewDownloader, "get_metadata", get_metadata)
    monkeypatch.setattr(StreetViewDownloader, "fetch_tile", fetch_tile)
    return fields


def _run(*args, command=main):
    return CliRunner().invoke(command, ["--api-key", KEY, *args])


def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "Usage" in result.output


def test_cli_version():
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "streetview-dl" in result.output


def test_cli_accent_option_present():
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert "--accent-color" in result.output


def test_query_command_help():
    """Test that query command help is accessible."""
    runner = CliRunner()
    result = runner.invoke(query_command, ["--help"])
    assert result.exit_code == 0
    assert "Query Street View panoramas by coordinates" in result.output
    assert "--lat" in result.output
    assert "--lng" in result.output
    assert "--radius" in result.output


def test_query_command_missing_lat():
    """Test that query command requires lat parameter."""
    runner = CliRunner()
    result = runner.invoke(query_command, ["--lng", "-118.25"])
    assert result.exit_code != 0
    assert "Missing option" in result.output or "required" in result.output.lower()


def test_query_command_missing_lng():
    """Test that query command requires lng parameter."""
    runner = CliRunner()
    result = runner.invoke(query_command, ["--lat", "34.05"])
    assert result.exit_code != 0
    assert "Missing option" in result.output or "required" in result.output.lower()


@patch('streetview_dl.cli.get_api_key')
@patch('streetview_dl.cli.validate_api_key')
@patch('streetview_dl.cli.StreetViewDownloader')
def test_query_command_basic(mock_downloader_class, mock_validate, mock_get_key):
    """Test basic query command functionality with mocked API."""
    # Setup mocks
    mock_get_key.return_value = "test_api_key"
    mock_validate.return_value = True
    
    # Create mock metadata
    mock_metadata = Mock()
    mock_metadata.pano_id = "test_pano_123"
    mock_metadata.date = "2025-10"
    mock_metadata.lat = 34.049958
    mock_metadata.lng = -118.250025
    mock_metadata.heading = 127.9
    mock_metadata.copyright_info = "Google"
    mock_metadata.links = []
    
    # Setup mock downloader instance
    mock_downloader = Mock()
    mock_downloader.get_metadata.return_value = mock_metadata
    mock_downloader_class.return_value = mock_downloader
    
    # Run command
    runner = CliRunner()
    result = runner.invoke(query_command, [
        "--lat", "34.05",
        "--lng", "-118.25",
        "--radius", "50"
    ])
    
    assert result.exit_code == 0
    assert "test_pano_123" in result.output
    assert "2025-10" in result.output
    assert "Distance" in result.output


@patch('streetview_dl.cli.get_api_key')
@patch('streetview_dl.cli.validate_api_key')
@patch('streetview_dl.cli.StreetViewDownloader')
def test_query_command_json_output(mock_downloader_class, mock_validate, mock_get_key):
    """Test query command with JSON output."""
    import json
    
    # Setup mocks
    mock_get_key.return_value = "test_api_key"
    mock_validate.return_value = True
    
    # Create mock metadata
    mock_metadata = Mock()
    mock_metadata.pano_id = "test_pano_456"
    mock_metadata.date = "2025-10"
    mock_metadata.lat = 34.049958
    mock_metadata.lng = -118.250025
    mock_metadata.heading = 127.9
    mock_metadata.copyright_info = "Google"
    mock_metadata.links = []
    
    # Setup mock downloader instance
    mock_downloader = Mock()
    mock_downloader.get_metadata.return_value = mock_metadata
    mock_downloader_class.return_value = mock_downloader
    
    # Run command
    runner = CliRunner()
    result = runner.invoke(query_command, [
        "--lat", "34.05",
        "--lng", "-118.25",
        "--json"
    ])
    
    assert result.exit_code == 0
    
    # Parse JSON output
    output_data = json.loads(result.output)
    assert "query" in output_data
    assert output_data["query"]["lat"] == 34.05
    assert output_data["query"]["lng"] == -118.25
    assert "panoramas" in output_data
    assert len(output_data["panoramas"]) > 0
    assert output_data["panoramas"][0]["pano_id"] == "test_pano_456"


@patch('streetview_dl.cli.get_api_key')
@patch('streetview_dl.cli.validate_api_key')
@patch('streetview_dl.cli.StreetViewDownloader')
def test_query_command_no_results(mock_downloader_class, mock_validate, mock_get_key):
    """Test query command when no panoramas are found."""
    # Setup mocks
    mock_get_key.return_value = "test_api_key"
    mock_validate.return_value = True
    
    # Setup mock downloader that raises exception (no panoramas found)
    mock_downloader = Mock()
    mock_downloader.get_metadata.side_effect = _http_error(404)
    mock_downloader_class.return_value = mock_downloader
    
    # Run command
    runner = CliRunner()
    result = runner.invoke(query_command, [
        "--lat", "0.0",
        "--lng", "0.0",
    ])
    
    assert result.exit_code == 1
    assert "No panoramas found" in result.output


def test_fov_crop_uses_the_panorama_heading(api, tmp_path):
    # Facing 180, the view toward 90 is a quarter of the way across: tiles 0 and 1.
    result = _run(URL, "--fov", "90", "--format", "png", "-o", "a.png")
    assert result.exit_code == 0, result.output
    image = Image.open(tmp_path / "a.png")
    assert image.width == 512
    assert [image.getpixel((x, 0))[0] for x in (0, 511)] == [0, 60]


def test_crop_without_a_heading_fails_before_downloading(api):
    api["heading"] = None
    result = _run(URL, "--fov", "90")
    assert result.exit_code == 1
    assert "no heading" in result.output
    assert "tiles" not in api


def test_historical_download_honours_max_width(api, tmp_path):
    result = _run(URL, "--historical-download", "--max-width", "500")
    assert result.exit_code == 0, result.output
    assert Image.open(tmp_path / "streetview_PANO_2020-01.jpg").width == 500


@pytest.mark.parametrize("error", [
    _http_error(403),
    requests.ConnectionError(f"Max retries exceeded with url: /v1/x?key={KEY} (Caused by x)"),
])
@pytest.mark.parametrize("mode", ["single", "batch", "historical", "query", "query-json"])
def test_api_failures_exit_nonzero_without_exposing_the_key(api, tmp_path, monkeypatch, mode, error):
    (tmp_path / "urls.txt").write_text(URL)
    target = "download_panorama" if mode == "historical" else "get_metadata"
    monkeypatch.setattr(StreetViewDownloader, target, Mock(side_effect=error))
    args = {
        "single": [URL, "--verbose"],
        "batch": ["--batch", "urls.txt", "--verbose"],
        "historical": [URL, "--historical-download"],
        "query": ["--lat", "34", "--lng", "-118", "--verbose"],
        "query-json": ["--lat", "34", "--lng", "-118", "--json"],
    }[mode]
    result = _run(*args, command=query_command if mode.startswith("query") else main)
    output = "".join(result.output.split())
    assert result.exit_code == 1
    assert "REDACTED" in output
    assert KEY not in output and "SECRET" not in output
    assert "Nopanoramasfound" not in output


def test_query_skips_links_to_missing_panoramas(api, monkeypatch):
    found = StreetViewDownloader.get_metadata

    def get_metadata(self, pano_id=None, **kwargs):
        if pano_id == "GONE":
            raise _http_error(404)
        return found(self, pano_id, **kwargs)

    api["links"] = [{"panoId": "GONE"}, {"panoId": "OTHER"}]
    monkeypatch.setattr(StreetViewDownloader, "get_metadata", get_metadata)
    result = _run("--lat", "34", "--lng", "-118", "--json", command=query_command)
    assert result.exit_code == 0, result.output
    assert "OTHER" in result.output and "GONE" not in result.output


def test_download_by_coordinates_crops_around_the_camera_heading(api, tmp_path, monkeypatch):
    found = StreetViewDownloader.get_metadata
    calls = []

    def get_metadata(self, pano_id=None, **kwargs):
        calls.append((pano_id, kwargs))
        return found(self, pano_id, **kwargs)

    monkeypatch.setattr(StreetViewDownloader, "get_metadata", get_metadata)
    result = _run(
        "--lat", "34.05", "--lng", "-118.25", "--radius", "80",
        "--fov", "90", "--format", "png",
    )
    assert result.exit_code == 0, result.output
    assert calls == [(None, {"lat": 34.05, "lng": -118.25, "radius": 80})]
    assert "Nearest panorama: PANO (2020-01)" in result.output
    # The middle quarter of the panorama: half of tile 1, then half of tile 2.
    image = Image.open(tmp_path / "streetview_PANO_90deg.png")
    assert image.width == 512
    assert [image.getpixel((x, 0))[0] for x in (0, 511)] == [60, 120]


def test_download_by_coordinates_reports_when_nothing_is_nearby(api, monkeypatch):
    monkeypatch.setattr(
        StreetViewDownloader, "get_metadata", Mock(side_effect=_http_error(404))
    )
    result = _run("--lat", "0", "--lng", "0")
    assert result.exit_code == 1
    assert "No panorama within 50m of (0.0, 0.0)" in result.output
    assert "tiles" not in api


def test_download_by_coordinates_needs_a_heading_to_crop(api):
    api["heading"] = None
    result = _run("--lat", "34", "--lng", "-118", "--clip", "right")
    assert result.exit_code == 1
    assert "no heading" in result.output
    assert "tiles" not in api


@pytest.mark.parametrize("args", [
    ["--lat", "34"],
    ["--lng", "-118"],
    ["--lat", "34", "--lng", "-118", URL],
    ["--lat", "34", "--lng", "-118", "--batch", "urls.txt"],
    ["--lat", "91", "--lng", "0"],
    ["--lat", "0", "--lng", "181"],
])
def test_coordinate_options_reject_bad_combinations(api, args):
    result = _run(*args)
    assert result.exit_code == 2
    assert "tiles" not in api

