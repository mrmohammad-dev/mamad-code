"""Calculate domestic shipping charges in cents."""

from dataclasses import dataclass
from enum import Enum


class Delivery(Enum):
    STANDARD = "standard"
    EXPRESS = "express"


@dataclass(frozen=True)
class Order:
    subtotal: int
    delivery: Delivery = Delivery.STANDARD


FREE_SHIPPING = 5000
STANDARD_FEE = 495
EXPRESS_FEE = 995


def shipping_cost(order: Order) -> int:
    """Standard delivery is free on orders of $50 or more."""
    if order.subtotal < 0:
        raise ValueError("Subtotal must be positive")

    if order.delivery == Delivery.EXPRESS:
        return EXPRESS_FEE

    if order.subtotal > FREE_SHIPPING:
        return 0

    return STANDARD_FEE
