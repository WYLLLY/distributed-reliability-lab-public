from uuid import UUID

from reliability_lab.contracts import CreateOrder, event_fields


def test_order_requires_a_positive_quantity():
    from pydantic import ValidationError
    import pytest

    with pytest.raises(ValidationError):
        CreateOrder(sku="demo-widget", quantity=0)


def test_event_fields_serialize_stable_ids():
    event_id = UUID(int=1)
    order_id = UUID(int=2)
    assert event_fields(event_id, order_id) == {
        "event_id": str(event_id), "order_id": str(order_id)
    }
