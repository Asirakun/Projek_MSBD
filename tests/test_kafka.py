from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiokafka import TopicPartition
from aiokafka.errors import CommitFailedError

from crypto.kafka import consume


class FakeConsumer:
    def __init__(self, values):
        self.values = values
        self.commits = []
        self.stopped = False

    async def start(self):
        pass

    async def stop(self):
        self.stopped = True

    async def commit(self, offsets):
        self.commits.append(offsets)

    def __aiter__(self):
        async def records():
            for value in self.values:
                yield SimpleNamespace(value=value, topic="prices.normalized", partition=0, offset=7)
        return records()


async def test_consumer_retries_same_event_before_committing(monkeypatch):
    consumer = FakeConsumer([b'{"price":100}'])
    monkeypatch.setattr("crypto.kafka.AIOKafkaConsumer", lambda *args, **kwargs: consumer)
    monkeypatch.setattr("crypto.kafka.asyncio.sleep", AsyncMock())
    attempts = []

    async def handler(payload, record):
        assert not consumer.commits
        attempts.append(payload)
        if len(attempts) == 1:
            raise ConnectionError("database unavailable")

    await consume(SimpleNamespace(kafka_bootstrap_servers="unused"), "test", ["prices.normalized"], handler)
    assert len(attempts) == 2
    assert consumer.commits == [{TopicPartition("prices.normalized", 0): 8}]
    assert consumer.stopped


async def test_invalid_json_is_quarantined_before_offset_commit(monkeypatch):
    consumer = FakeConsumer([b'not-json'])
    monkeypatch.setattr("crypto.kafka.AIOKafkaConsumer", lambda *args, **kwargs: consumer)
    producer = SimpleNamespace(send_and_wait=AsyncMock())
    handler = AsyncMock()
    await consume(SimpleNamespace(kafka_bootstrap_servers="unused"), "test", ["prices.normalized"], handler, producer)
    handler.assert_not_awaited()
    producer.send_and_wait.assert_awaited_once()
    assert producer.send_and_wait.call_args.args[0] == "prices.invalid"
    assert consumer.commits == [{TopicPartition("prices.normalized", 0): 8}]


async def test_revoked_partition_exits_for_supervised_replay(monkeypatch):
    consumer = FakeConsumer([b'{"price":100}'])
    consumer.commit = AsyncMock(side_effect=CommitFailedError("partition revoked"))
    monkeypatch.setattr("crypto.kafka.AIOKafkaConsumer", lambda *args, **kwargs: consumer)
    with pytest.raises(CommitFailedError):
        await consume(SimpleNamespace(kafka_bootstrap_servers="unused"), "test", ["prices.normalized"], AsyncMock())
    assert consumer.stopped
