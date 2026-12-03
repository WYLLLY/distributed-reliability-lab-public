"""A disposable worker process stops at one of two fixed commit boundaries."""

import sys
from uuid import UUID

from reliability_lab.repository import Repository
from reliability_lab.runtime import Settings
from reliability_lab.transport import Stream


def main():
    phase, expected_event = sys.argv[1:]
    if phase not in {"before-commit", "after-commit"}:
        raise ValueError("unsupported worker fixture")
    configuration = Settings.from_env()
    stream = Stream(configuration.redis_url)
    repo = Repository(configuration.database_url)
    [(message_id, fields)] = stream.receive("departing-fixture")
    assert fields["event_id"] == expected_event and message_id
    if phase == "after-commit":
        assert repo.process(UUID(fields["event_id"]), UUID(fields["order_id"]))
    # The process exits on purpose without sending Redis an acknowledgement.
    # This leaves an actual pending delivery for a different consumer.


if __name__ == "__main__":
    main()
