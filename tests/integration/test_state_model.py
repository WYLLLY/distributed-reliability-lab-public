import os
from uuid import uuid4

from hypothesis import settings, strategies as st
from hypothesis.stateful import Bundle, RuleBasedStateMachine, invariant, rule

from reliability_lab.repository import Repository


class StockModel(RuleBasedStateMachine):
    orders = Bundle("orders")

    def __init__(self):
        super().__init__()
        self.repo = Repository(os.environ["DATABASE_URL"])
        self.sku = f"model-{uuid4().hex}"
        self.initial = self.available = 5
        self.reserved = 0
        self.expected = {}
        with self.repo.connection() as conn:
            conn.execute(
                "INSERT INTO inventory(sku, initial, available) VALUES (%s, %s, %s)",
                (self.sku, self.initial, self.initial),
            )

    @rule(target=orders, quantity=st.integers(min_value=1, max_value=6))
    def create(self, quantity):
        order = self.repo.create(self.sku, quantity)
        self.expected[order.id] = (quantity, "WAITING")
        return order.id

    @rule(order_id=orders)
    def deliver_or_redeliver(self, order_id):
        quantity, state = self.expected[order_id]
        event = self.repo.get_event(order_id)
        assert self.repo.process(event.id, event.order_id) == (state == "WAITING")
        if state == "WAITING":
            if self.available >= quantity:
                self.available -= quantity
                self.reserved += quantity
                state = "RESERVED"
            else:
                state = "REJECTED"
            self.expected[order_id] = (quantity, state)
        assert self.repo.get(order_id).state == state

    @invariant()
    def stock_is_conserved(self):
        with self.repo.connection() as conn:
            actual = conn.execute(
                "SELECT available, (SELECT COALESCE(sum(quantity), 0) FROM reservations "
                "WHERE sku = %s) AS reserved FROM inventory WHERE sku = %s",
                (self.sku, self.sku),
            ).fetchone()
        assert actual == {"available": self.available, "reserved": self.reserved}
        assert actual["available"] + actual["reserved"] == self.initial


TestStockModel = StockModel.TestCase
TestStockModel.settings = settings(
    max_examples=12, stateful_step_count=14, derandomize=True, deadline=None, print_blob=True
)
