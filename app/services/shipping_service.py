"""Shipping distance and tiered fee estimator powered by OSRM with Haversine fallback."""

from decimal import Decimal
import logging
import math
from typing import Any

import httpx

logger = logging.getLogger(__name__)

WAREHOUSE_LAT = 10.8506
WAREHOUSE_LNG = 106.7719
FREE_SHIPPING_THRESHOLD = Decimal("5000000")
ROAD_FACTOR = 1.25
EARTH_RADIUS_KM = 6371.0
OSRM_ROUTE_URL_TEMPLATE = (
    "https://router.project-osrm.org/route/v1/driving/"
    "{src_lng},{src_lat};{dest_lng},{dest_lat}?overview=false"
)
OSRM_TIMEOUT_SECONDS = 3.0


def haversine_road_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate road-adjusted Haversine distance in kilometers between two coordinates."""
    lat1_rad = math.radians(lat1)
    lng1_rad = math.radians(lng1)
    lat2_rad = math.radians(lat2)
    lng2_rad = math.radians(lng2)

    dlat = lat2_rad - lat1_rad
    dlng = lng2_rad - lng1_rad

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlng / 2) ** 2
    )
    # Clamp to [0.0, 1.0] to guard against floating-point precision drift
    a = min(1.0, max(0.0, a))
    central_angle = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    road_km = EARTH_RADIUS_KM * central_angle * ROAD_FACTOR
    return round(road_km, 2)


def calculate_tiered_fee(
    distance_km: float, subtotal_amount: Decimal
) -> tuple[Decimal, bool]:
    """Return (shipping_fee, is_free_shipping) from distance tiers and order subtotal."""
    subtotal = (
        subtotal_amount
        if isinstance(subtotal_amount, Decimal)
        else Decimal(str(subtotal_amount))
    )
    if subtotal >= FREE_SHIPPING_THRESHOLD:
        return Decimal("0"), True
    if distance_km <= 5.0:
        return Decimal("15000"), False
    if distance_km <= 20.0:
        return Decimal("25000"), False
    if distance_km <= 100.0:
        return Decimal("35000"), False
    return Decimal("45000"), False


def _query_osrm_distance_km(dest_lat: float, dest_lng: float) -> float | None:
    """Query public OSRM routing API and return distance in km, or None on any failure."""
    url = OSRM_ROUTE_URL_TEMPLATE.format(
        src_lng=WAREHOUSE_LNG,
        src_lat=WAREHOUSE_LAT,
        dest_lng=dest_lng,
        dest_lat=dest_lat,
    )
    try:
        response = httpx.get(url, timeout=OSRM_TIMEOUT_SECONDS)
        if response.status_code != 200:
            return None
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != "Ok":
            return None
        routes = payload.get("routes")
        if not isinstance(routes, list) or not routes:
            return None
        first_route = routes[0]
        if not isinstance(first_route, dict) or "distance" not in first_route:
            return None
        meters = float(first_route["distance"])
        return round(meters / 1000.0, 2)
    except Exception as exc:
        logger.warning("OSRM routing failed, falling back to Haversine: %s", exc)
        return None


def estimate_shipping(
    dest_lat: float,
    dest_lng: float,
    subtotal_amount: Decimal,
    *,
    use_osrm: bool = True,
) -> dict[str, Any]:
    """Estimate shipping distance and fee using OSRM with seamless Haversine fallback."""
    distance_km: float | None = None
    source = "haversine_fallback"

    if use_osrm:
        distance_km = _query_osrm_distance_km(dest_lat, dest_lng)
        if distance_km is not None:
            source = "osrm"

    if distance_km is None:
        distance_km = haversine_road_km(
            WAREHOUSE_LAT, WAREHOUSE_LNG, dest_lat, dest_lng
        )
        source = "haversine_fallback"

    fee, is_free = calculate_tiered_fee(distance_km, subtotal_amount)
    return {
        "distance_km": distance_km,
        "shipping_fee": int(fee),
        "free_shipping": is_free,
        "source": source,
        "warehouse_lat": WAREHOUSE_LAT,
        "warehouse_lng": WAREHOUSE_LNG,
    }
