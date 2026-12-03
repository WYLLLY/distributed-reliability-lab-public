import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest

from reliability_lab.repository import Repository


@pytest.fixture
def repo():
    return Repository(os.environ["DATABASE_URL"])


def new_stock(repo, available=1):
    sku = f"stock-{uuid4().hex}"
    with repo.connection() as conn:
        conn.execute(
            "INSERT INTO inventory(sku, initial, available) VALUES (%s, %s, %s)",
            (sku, available, available),
        )
    return sku


def concurrent_process(repo, events, lock_table, lock_id, query_pattern):
    barrier = Barrier(len(events) + 1, timeout=5)

    def run(event):
        barrier.wait()
        return repo.process(event.id, event.order_id)

    with ThreadPoolExecutor(len(events)) as executor:
        with repo.connection() as lock:
            # Arguments are fixed test constants, never external input.
            lock.execute(lock_table, (lock_id,))
            futures = [executor.submit(run, event) for event in events]
            barrier.wait()
            deadline = time.monotonic() + 5
            with repo.connection() as inspect:
                inspect.autocommit = True
                while time.monotonic() < deadline:
                    blocked = inspect.execute(
                        "SELECT count(DISTINCT pid) AS waiting FROM pg_stat_activity "
                        "WHERE datname = current_database() AND wait_event_type = 'Lock' "
                        "AND query LIKE %s", (query_pattern,),
                    ).fetchone()["waiting"]
                    if blocked == len(events):
                        break
                    time.sleep(0.01)
                else:
                    raise AssertionError("independent transactions did not wait on PostgreSQL")
        return [future.result(timeout=8) for future in futures]


def stock_state(repo, sku):
    with repo.connection() as conn:
        return conn.execute(
            "SELECT i.initial, i.available, "
            "(SELECT COALESCE(sum(quantity), 0) FROM reservations WHERE sku = i.sku) AS reserved "
            "FROM inventory i WHERE sku = %s",
            (sku,),
        ).fetchone()


def test_last_item_between_two_orders(repo):
    sku = new_stock(repo)
    orders = [repo.create(sku, 1), repo.create(sku, 1)]
    assert concurrent_process(
        repo, [repo.get_event(order.id) for order in orders],
        "SELECT sku FROM inventory WHERE sku = %s FOR UPDATE",
        sku, "UPDATE inventory SET available%",
    ) == [True, True]
    assert sorted(repo.get(order.id).state for order in orders) == ["REJECTED", "RESERVED"]
    assert stock_state(repo, sku) == {"initial": 1, "available": 0, "reserved": 1}


def test_duplicate_event_keeps_one_actual_reservation(repo):
    sku = new_stock(repo)
    order = repo.create(sku, 1)
    event = repo.get_event(order.id)
    assert sorted(concurrent_process(
        repo, [event, event], "SELECT id FROM orders WHERE id = %s FOR UPDATE",
        order.id, "SELECT o.id, o.sku, o.quantity, o.state FROM orders%",
    )) == [False, True]
    assert stock_state(repo, sku) == {"initial": 1, "available": 0, "reserved": 1}
    with repo.connection() as conn:
        assert conn.execute(
            "SELECT count(*) AS events FROM processed_events WHERE event_id = %s", (event.id,)
        ).fetchone() == {"events": 1}


def test_database_constraints_reject_invalid_stock_and_duplicate_reservation(repo):
    sku = new_stock(repo)
    order = repo.create(sku, 1)
    event = repo.get_event(order.id)
    repo.process(event.id, order.id)
    with pytest.raises(psycopg.errors.CheckViolation), repo.connection() as conn:
        conn.execute("UPDATE inventory SET available = -1 WHERE sku = %s", (sku,))
    with pytest.raises(psycopg.errors.UniqueViolation), repo.connection() as conn:
        conn.execute("INSERT INTO reservations (order_id, sku, quantity) VALUES (%s,%s,1)", (order.id, sku))
    assert stock_state(repo, sku) == {"initial": 1, "available": 0, "reserved": 1}
