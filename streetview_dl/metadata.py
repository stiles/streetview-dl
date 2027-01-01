"""Street View metadata extraction and handling."""

import base64
import binascii
import math
import re
import urllib.parse as urlparse
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel, Field


class StreetViewMetadata(BaseModel):
    """Street View panorama metadata."""

    pano_id: str = Field(..., description="Panorama ID")
    image_width: int = Field(..., description="Full panorama width in pixels")
    image_height: int = Field(
        ..., description="Full panorama height in pixels"
    )
    tile_width: int = Field(..., description="Individual tile width")
    tile_height: int = Field(..., description="Individual tile height")

    # Location data
    lat: Optional[float] = Field(None, description="Latitude")
    lng: Optional[float] = Field(None, description="Longitude")
    original_lat: Optional[float] = Field(None, description="Original latitude")
    original_lng: Optional[float] = Field(None, description="Original longitude")
    original_elevation_above_egm96: Optional[float] = Field(
        None, description="Original elevation above EGM96 in meters"
    )

    # Camera orientation from API
    heading: Optional[float] = Field(None, description="Compass heading in degrees")
    tilt: Optional[float] = Field(None, description="Camera tilt/pitch in degrees")
    roll: Optional[float] = Field(None, description="Camera roll rotation in degrees")

    # Capture info
    date: Optional[str] = Field(None, description="Capture date")
    copyright_info: Optional[str] = Field(
        None, description="Copyright information"
    )
    imagery_type: Optional[str] = Field(
        None, description="Imagery type: indoor or outdoor"
    )

    # URL-extracted info
    url_yaw: Optional[float] = Field(None, description="Yaw from URL")
    url_pitch: Optional[float] = Field(None, description="Pitch from URL")
    url_fov: Optional[float] = Field(None, description="Field of view from URL")
    url_mode_token: Optional[str] = Field(
        None, description="Street View mode token from URL (e.g., '3a')"
    )
    url_date: Optional[str] = Field(
        None, description="Date from URL (YYYYMMDDTHHMMSS format)"
    )

    # Address and problem reporting
    address_components: Optional[Any] = Field(
        None, description="Structured address components"
    )
    report_problem_link: Optional[str] = Field(
        None, description="Link for reporting problems with this panorama"
    )

    # Additional metadata
    links: Optional[Any] = Field(None, description="Links to nearby panoramas")

    @property
    def max_zoom(self) -> int:
        """Highest tile zoom level this panorama has.

        Each zoom level doubles the width, and the top level is the first whose tiles
        cover the full image: 5 for current Google panoramas (16384 or 13312 wide), 4 for
        8192-wide user-contributed ones, lower for smaller images.
        """
        if self.image_width <= self.tile_width:
            return 0
        return math.ceil(math.log2(self.image_width / self.tile_width))

    @classmethod
    def from_api_response(cls, data: Dict[str, Any]) -> "StreetViewMetadata":
        """Create metadata from API response."""
        return cls(
            pano_id=data["panoId"],
            image_width=data["imageWidth"],
            image_height=data["imageHeight"],
            tile_width=data["tileWidth"],
            tile_height=data["tileHeight"],
            lat=data.get("lat"),
            lng=data.get("lng"),
            original_lat=data.get("originalLat"),
            original_lng=data.get("originalLng"),
            original_elevation_above_egm96=data.get("originalElevationAboveEgm96"),
            heading=data.get("heading"),
            tilt=data.get("tilt"),
            roll=data.get("roll"),
            date=data.get("date"),
            copyright_info=data.get("copyright"),
            imagery_type=data.get("imageryType"),
            address_components=data.get("addressComponents"),
            report_problem_link=data.get("reportProblemLink"),
            links=data.get("links"),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON export."""
        return self.model_dump(exclude_none=True)


def _protobuf_bytes_field(data: bytes, field_number: int) -> Optional[bytes]:
    """Read a length-delimited field without a protobuf runtime dependency."""
    offset = 0

    def read_varint() -> int:
        nonlocal offset
        value = 0
        for shift in range(0, 64, 7):
            if offset >= len(data):
                raise ValueError("Truncated protobuf varint")
            byte = data[offset]
            offset += 1
            value |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return value
        raise ValueError("Invalid protobuf varint")

    while offset < len(data):
        tag = read_varint()
        if tag >> 3 == 0:
            raise ValueError("Invalid protobuf field number")
        wire_type = tag & 7
        if wire_type == 0:
            read_varint()
            continue
        if wire_type == 2:
            size = read_varint()
        elif wire_type in (1, 5):
            size = 8 if wire_type == 1 else 4
        else:
            raise ValueError("Unsupported protobuf wire type")
        end = offset + size
        if end > len(data):
            raise ValueError("Truncated protobuf field")
        if tag >> 3 == field_number and wire_type == 2:
            return data[offset:end]
        offset = end
    return None


def _extract_earth_pano_id(path: str) -> Optional[str]:
    """Earth's base64url protobuf stores the panorama ID in field 4 / field 1."""
    match = re.search(r"/data=([^/]+)$", path)
    if not match:
        return None
    encoded = urlparse.unquote(match.group(1))
    try:
        data = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
        street_view = _protobuf_bytes_field(data, 4)
        if street_view is None:
            return None
        pano = _protobuf_bytes_field(street_view, 1)
        if pano is None:
            return None
        pano_id = pano.decode("ascii")
    except (ValueError, binascii.Error):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,127}", pano_id):
        return None
    return check_panoid(pano_id)


def extract_from_maps_url(
    url: str,
) -> Tuple[Optional[str], Optional[float], Optional[float], Optional[float], Optional[str], Optional[str]]:
    """
    Extract panorama ID, yaw, pitch, FOV, mode token, and date from Maps or Earth.

    Returns:
        Tuple of (pano_id, yaw, pitch, fov, mode_token, date). Values may be None if not found.
        Date format: YYYYMMDDTHHMMSS if found in URL.
    """
    # Parse URL to get path and query components
    parsed = urlparse.urlparse(url)
    haystack = (parsed.path or "") + "?" + (parsed.query or "")
    
    # Extract Street View mode token, FOV, and date from URL path
    mode_token = None
    fov = None
    date = None
    yaw_from_path = None
    pitch_from_path = None
    
    # Look for Street View mode token (e.g., "3a")
    mode_match = re.search(r",(\d+a),", haystack)
    if mode_match:
        mode_token = mode_match.group(1)
    
    # Look for field of view (e.g., "75y")
    fov_match = re.search(r",(\d+(?:\.\d+)?)y,", haystack)
    if fov_match:
        try:
            fov = float(fov_match.group(1))
        except (ValueError, TypeError):
            fov = None

    # Look for heading/yaw (e.g., "262.32h") and tilt/pitch (e.g., "84.37t")
    yaw_match = re.search(r",(-?\d+(?:\.\d+)?)h(?:,|/|$)", haystack)
    if yaw_match:
        try:
            yaw_from_path = float(yaw_match.group(1))
        except (ValueError, TypeError):
            yaw_from_path = None

    pitch_match = re.search(r",(-?\d+(?:\.\d+)?)t(?:,|/|$)", haystack)
    if pitch_match:
        try:
            pitch_from_path = float(pitch_match.group(1))
        except (ValueError, TypeError):
            pitch_from_path = None
    
    if parsed.hostname == "earth.google.com" and parsed.path.startswith("/web/"):
        earth_mode = "0d" if ",0d," in parsed.path else None
        return (
            _extract_earth_pano_id(parsed.path),
            yaw_from_path,
            pitch_from_path,
            fov,
            earth_mode,
            None,
        )

    # Look for date parameter (e.g., "5s20221201T000000")
    date_match = re.search(r"!5s(\d{8}T\d{6})!", haystack)
    if date_match:
        date = date_match.group(1)

    # Try to extract from embedded thumbnail URL in the data parameter
    thumbnail_match = re.search(
        r"https:%2F%2Fstreetviewpixels.*?%3F([^!]+)", haystack
    )
    if thumbnail_match:
        # Decode the query string from the thumbnail URL
        qs_encoded = thumbnail_match.group(1)
        qs_decoded = qs_encoded.replace("%26", "&").replace("%3D", "=")
        qs_params = urlparse.parse_qs(qs_decoded)

        pano_id = qs_params.get("panoid", [None])[0]
        yaw_str = qs_params.get("yaw", [None])[0]
        pitch_str = qs_params.get("pitch", [None])[0]

        try:
            yaw = float(yaw_str) if yaw_str is not None else None
            pitch = float(pitch_str) if pitch_str is not None else None
        except (ValueError, TypeError):
            yaw = pitch = None

        if yaw is None:
            yaw = yaw_from_path
        if pitch is None:
            pitch = pitch_from_path

        return pano_id, yaw, pitch, fov, mode_token, date

    # Fallback: try to extract panorama ID from the !1s token pattern
    pano_match = re.search(r"!1s([^!]+)", haystack)
    if pano_match:
        return check_panoid(pano_match.group(1)), yaw_from_path, pitch_from_path, fov, mode_token, date

    # Last resort: try direct panoid parameter
    pano_match = re.search(r"[?&]panoid=([^&]+)", haystack)
    if pano_match:
        return pano_match.group(1), yaw_from_path, pitch_from_path, fov, mode_token, date

    return None, yaw_from_path, pitch_from_path, fov, mode_token, date


def validate_maps_url(url: str) -> bool:
    """Check if URL looks like a valid Google Maps or Earth Street View URL."""
    if not url:
        return False

    parsed = urlparse.urlparse(url)
    if parsed.hostname == "earth.google.com":
        return (
            parsed.scheme in ("http", "https")
            and parsed.path.startswith("/web/")
            and _extract_earth_pano_id(parsed.path) is not None
        )

    # Must be a Google Maps domain
    if not any(
        domain in url.lower()
        for domain in ["maps.google.com", "google.com/maps"]
    ):
        return False

    # Must contain Street View indicators
    street_view_indicators = [
        "3a,",  # classic Street View path token
        "streetview",  # explicit keyword
        "!1e1",  # SV layer marker in data blob
        "data=!3m",  # generic data blob marker
        "map_action=pano",  # API=1 pano deep link
        "panoid=",  # direct pano id parameter
    ]
    return any(indicator in url for indicator in street_view_indicators)


# Prefixes of user-contributed panorama IDs as they appear in Maps URLs. The Tiles API
# only accepts these wrapped (see convert_panoid). Reverse-engineered; may be incomplete.
USER_PANO_PREFIXES = ("CIHM", "AF1Q", "CIAB")


def check_panoid(data: str) -> str:
    """Return the pano ID in the form the API expects, converting user-contributed IDs."""
    if data.startswith(USER_PANO_PREFIXES):
        return convert_panoid(data)
    return data


def convert_panoid(data: str) -> str:
    """Wrap a user-contributed pano ID the way the API expects.

    The wrapper is a small protobuf message (field 1 = 10, field 2 = the ID as a
    length-prefixed string), base64-encoded with "." in place of "=" padding.
    """
    raw = data.encode("utf-8")
    if len(raw) > 127:
        raise ValueError(f"Pano ID too long to convert ({len(raw)} bytes)")
    payload = b"\x08\n\x12" + bytes([len(raw)]) + raw
    return base64.b64encode(payload).decode("ascii").replace("=", ".")
