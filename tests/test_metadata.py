import pytest

from streetview_dl.metadata import (
    check_panoid,
    convert_panoid,
    extract_from_maps_url,
    validate_maps_url,
    StreetViewMetadata,
)


def test_validate_maps_url_true():
    # contains Street View markers
    url = "https://www.google.com/maps/@?api=1&map_action=pano&parameters"
    assert validate_maps_url(url) is True


def test_validate_maps_url_false():
    assert validate_maps_url("https://example.com/") is False


def test_extract_from_maps_url_thumbnail_query():
    # Minimal synthetic URL including an encoded thumbnail query with panoid, yaw, pitch
    qs = "panoid%3DTESTPANO%26yaw%3D123.45%26pitch%3D-1.5"
    url = (
        "https://www.google.com/maps/place/data="
        f"!3m8!1e1!3m6!1shttps:%2F%2Fstreetviewpixels-pa.googleapis.com%3F{qs}!7i16384!8i8192"
    )
    pano_id, yaw, pitch, fov, mode_token, url_date = extract_from_maps_url(url)
    assert pano_id == "TESTPANO"
    assert pytest.approx(yaw, rel=1e-6) == 123.45
    assert pytest.approx(pitch, rel=1e-6) == -1.5
    assert fov is None  # No FOV in this URL
    assert mode_token is None  # No mode token in this URL
    assert url_date is None  # No date in this test URL


def test_extract_from_maps_url_pano_fallback():
    url = "https://www.google.com/maps/place/data=!3m5!1sPANO123!2e0"
    pano_id, yaw, pitch, fov, mode_token, url_date = extract_from_maps_url(url)
    assert pano_id == "PANO123"
    assert yaw is None and pitch is None
    assert fov is None
    assert mode_token is None
    assert url_date is None


def test_metadata_to_dict_roundtrip():
    data = {
        "panoId": "ABC",
        "imageWidth": 16384,
        "imageHeight": 8192,
        "tileWidth": 512,
        "tileHeight": 512,
        "lat": 34.0,
        "lng": -118.0,
        "date": "2020-01",
        "copyright": "From the Owner, Google",
    }
    md = StreetViewMetadata.from_api_response(data)
    d = md.to_dict()
    assert d["pano_id"] == "ABC"
    assert d["image_width"] == 16384
    assert d["image_height"] == 8192
    assert d["tile_width"] == 512
    assert d["tile_height"] == 512


def test_extract_url_with_fov_and_mode_token():
    """Test extraction of FOV and mode token from URL."""
    url = "https://www.google.com/maps/@34.0385329,-118.2281272,3a,75y,358.11h,95.94t/data=!3m8!1e1"
    pano_id, yaw, pitch, fov, mode_token, url_date = extract_from_maps_url(url)
    assert fov == 75.0
    assert mode_token == "3a"
    assert pytest.approx(yaw, rel=1e-6) == 358.11
    assert pytest.approx(pitch, rel=1e-6) == 95.94
    # No pano_id in this URL format
    assert pano_id is None
    assert url_date is None


def test_extract_url_with_date():
    """Test extraction of date from URL."""
    url = "https://www.google.com/maps/@33.9966748,-118.4354761,3a,75y,64.64h,86.5t/data=!3m8!1e1!3m6!1sctFnHqFVrVUHPGX5eiV_lA!2e0!5s20221201T000000!6shttps:%2F%2Fstreetviewpixels-pa.googleapis.com%2Fv1%2Fthumbnail%3Fcb_client%3Dmaps_sv.tactile%26w%3D900%26h%3D600%26pitch%3D3.4953573936320765%26panoid%3DctFnHqFVrVUHPGX5eiV_lA%26yaw%3D64.63771863471933!7i16384!8i8192?entry=ttu&g_ep=EgoyMDI1MTAxNC4wIKXMDSoASAFQAw%3D%3D"
    pano_id, yaw, pitch, fov, mode_token, url_date = extract_from_maps_url(url)
    assert pano_id == "ctFnHqFVrVUHPGX5eiV_lA"
    assert url_date == "20221201T000000"
    assert fov == 75.0
    assert mode_token == "3a"


def test_enhanced_metadata_fields():
    """Test that enhanced metadata fields are properly extracted."""
    data = {
        "panoId": "TEST123",
        "imageWidth": 13312,
        "imageHeight": 6656,
        "tileWidth": 512,
        "tileHeight": 512,
        "lat": 37.420864,
        "lng": -122.084465,
        "originalLat": 37.420800,
        "originalLng": -122.084400,
        "originalElevationAboveEgm96": 15.5,
        "heading": 94.35,
        "tilt": 88.39652,
        "roll": 1.7181772,
        "imageryType": "outdoor",
        "date": "2023-01",
        "copyright": "© 2023 Google",
        "reportProblemLink": "https://cbks0.googleapis.com/cbk?output=report&panoid=TEST123",
        "addressComponents": [
            {
                "longName": "United States",
                "shortName": "US",
                "types": ["country"]
            }
        ],
        "links": [
            {
                "panoId": "LINKED123",
                "heading": 274.48,
                "text": "Main St"
            }
        ]
    }
    
    md = StreetViewMetadata.from_api_response(data)
    d = md.to_dict()
    
    # Test new fields
    assert d["original_lat"] == 37.420800
    assert d["original_lng"] == -122.084400
    assert d["original_elevation_above_egm96"] == 15.5
    assert d["heading"] == 94.35
    assert d["tilt"] == 88.39652
    assert d["roll"] == 1.7181772
    assert d["imagery_type"] == "outdoor"
    assert d["report_problem_link"] == "https://cbks0.googleapis.com/cbk?output=report&panoid=TEST123"
    assert d["address_components"] is not None
    assert len(d["address_components"]) == 1
    assert d["address_components"][0]["longName"] == "United States"


def _meta(width, height):
    return StreetViewMetadata(
        pano_id="X", image_width=width, image_height=height, tile_width=512, tile_height=512
    )


def test_user_contributed_pano_id_is_wrapped_for_the_api():
    # From issue #4: a user-contributed panorama, whose data blob uses !3m6 and has a
    # googleusercontent thumbnail rather than a streetviewpixels one.
    url = (
        "https://www.google.com/maps/@43.76827,-91.1916167,3a,75y,10.03h,81.79t/data="
        "!3m8!1e1!3m6!1sCIHM0ogKEICAgIDqzfrm5gE!2e10!3e11"
        "!6shttps:%2F%2Flh3.googleusercontent.com%2Fgpms-cs-s%2FAPRy%3Dw900-h600!7i8192!8i4096"
    )
    pano_id, yaw, pitch, fov, *_ = extract_from_maps_url(url)
    assert pano_id == "CAoSF0NJSE0wb2dLRUlDQWdJRHF6ZnJtNWdF"
    assert (yaw, pitch, fov) == (10.03, 81.79, 75.0)


def test_official_pano_id_without_thumbnail_is_left_alone():
    url = (
        "https://www.google.com/maps/place/X/@34.2084337,-118.55223,3a,75y,1.07h,79.39t/data="
        "!3m8!1e1!3m6!1s7Dpn21NUjyv7RcROh2qzng!2e0!5s20220901T000000!7i16384!8i8192"
    )
    assert extract_from_maps_url(url)[0] == "7Dpn21NUjyv7RcROh2qzng"
    assert check_panoid("7Dpn21NUjyv7RcROh2qzng") == "7Dpn21NUjyv7RcROh2qzng"


def test_convert_panoid_padding_and_length_limit():
    assert convert_panoid("CIABIhCLdF92mvdrrFgP1kuiXhkS") == (
        "CAoSHENJQUJJaENMZEY5Mm12ZHJyRmdQMWt1aVhoa1M."
    )
    with pytest.raises(ValueError):
        convert_panoid("x" * 128)


@pytest.mark.parametrize(
    ("width", "expected"),
    [(16384, 5), (13312, 5), (8192, 4), (6912, 4), (4096, 3), (3328, 3), (512, 0), (300, 0)],
)
def test_max_zoom_follows_image_width(width, expected):
    assert _meta(width, width // 2).max_zoom == expected
