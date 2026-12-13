"""Shipping estimation REST API endpoint."""

from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import shipping_service

router = APIRouter(tags=["Shipping"])


class ShippingEstimateRequest(BaseModel):
    """Input coordinates and subtotal for calculating delivery distance and fee."""

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    subtotal_amount: Decimal = Field(default=Decimal("0"), ge=0)
    use_osrm: bool = True


class ShippingEstimateOut(BaseModel):
    """Calculated shipping distance, fee, free-shipping flag, and route source."""

    distance_km: float
    shipping_fee: int
    free_shipping: bool
    source: str
    warehouse_lat: float
    warehouse_lng: float


@router.post("/api/shipping/estimate", response_model=ShippingEstimateOut)
def estimate_shipping_fee(payload: ShippingEstimateRequest) -> ShippingEstimateOut:
    """Estimate shipping distance and tiered fee from warehouse to destination."""
    result = shipping_service.estimate_shipping(
        payload.lat,
        payload.lng,
        payload.subtotal_amount,
        use_osrm=payload.use_osrm,
    )
    return ShippingEstimateOut(**result)
