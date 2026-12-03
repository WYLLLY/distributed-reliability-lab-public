import os
from uuid import uuid4

import pytest

from reliability_lab.repository import Repository


@pytest.fixture
def repo():
    return Repository(os.environ["DATABASE_URL"])


def test_committed_order_has_a_durable_event(repo):
    order = repo.create("demo-widget", 1)
    assert repo.get(order.id) == order
    assert repo.get_event(order.id).order_id == order.id


def test_processing_reserves_once_and_marks_terminal(repo):
    order = repo.create("demo-widget", 1)
    event = repo.get_event(order.id)
    assert repo.process(event.id, event.order_id)
    assert not repo.process(event.id, event.order_id)
    assert repo.get(order.id).state == "RESERVED"


def test_rejection_does_not_reserve_inventory(repo):
    order = repo.create("demo-widget", 100_001)
    event = repo.get_event(order.id)
    assert repo.process(event.id, order.id)
    assert repo.get(order.id).state == "REJECTED"


def test_mismatched_event_does_not_apply_to_order(repo):
    order = repo.create("demo-widget", 1)
    assert not repo.process(uuid4(), order.id)
    assert repo.get(order.id).state == "WAITING"
