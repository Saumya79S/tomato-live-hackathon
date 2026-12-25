import pytest
from fastapi import HTTPException

from app.api.routes.payments import create_payment_order, payment_webhook
from app.core.config import settings
from app.schemas import RazorpayOrderRequest


@pytest.mark.asyncio
async def test_payment_order_is_unavailable_when_payments_are_disabled(monkeypatch):
    monkeypatch.setattr(settings, "payments_enabled", False)

    with pytest.raises(HTTPException) as error:
        await create_payment_order(
            RazorpayOrderRequest(order_id="order-1"),
            {"id": "customer-1"},
            None,
        )

    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_payment_webhook_is_unavailable_when_payments_are_disabled(monkeypatch):
    monkeypatch.setattr(settings, "payments_enabled", False)

    with pytest.raises(HTTPException) as error:
        await payment_webhook(request=None, db=None)

    assert error.value.status_code == 503
