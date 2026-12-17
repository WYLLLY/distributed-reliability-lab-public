import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from reliability_lab import transport
from reliability_lab.contracts import Event
from reliability_lab.repository import Repository
from reliability_lab.runtime import Settings
from reliability_lab.transport import Stream


def test_ack_removes_only_consumed_entry(monkeypatch):
    stream_name = f"lab:retention-test:{uuid4()}"
    monkeypatch.setattr(transport, "STREAM", stream_name)
    stream = Stream(Settings.from_env().redis_url)
    stream.ensure_group()
    event, untouched = Event(id=uuid4(), order_id=uuid4()), Event(id=uuid4(), order_id=uuid4())
    stream.publish(event)
    stream.publish(untouched)
    received = stream.receive("retention-check")
    own = {fields["event_id"]: message_id for message_id, fields in received}
    try:
        stream.ack(own[str(event.id)])
        remaining = stream.client.xrange(stream_name)
        assert not any(fields["event_id"] == str(event.id) for _, fields in remaining)
        assert any(fields["event_id"] == str(untouched.id) for _, fields in remaining)
    finally:
        stream.client.delete(stream_name)
        stream.client.close()


def test_applied_migration_checksum_refuses_drift(tmp_path):
    repo = Repository(Settings.from_env().database_url)
    scripts = Path(__file__).resolve().parents[2] / "sql"
    repo.migrate(scripts)
    changed = tmp_path / "sql"
    shutil.copytree(scripts, changed)
    path = changed / "001_initial.sql"
    path.write_text(path.read_text() + "\n-- changed after application\n")
    with pytest.raises(ValueError, match="checksum mismatch"):
        repo.migrate(changed)
    repo.migrate(scripts)
