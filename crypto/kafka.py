import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.errors import CommitFailedError, IllegalStateError, TopicAlreadyExistsError

from crypto.observability import ERRORS, REJECTED

TOPICS = (
    "prices.binance", "prices.coinbase", "prices.normalized",
    "comparisons.btc", "alerts.discrepancy", "prices.invalid",
    "news.crypto", "trades.user", "events.invalid",
)
log = logging.getLogger("kafka")


def json_bytes(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()


def make_producer(settings):
    return AIOKafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap_servers,
        value_serializer=json_bytes, enable_idempotence=True, acks="all",
        max_batch_size=32768, linger_ms=5,
    )


async def initialize_topics(settings):
    admin = AIOKafkaAdminClient(bootstrap_servers=settings.kafka_bootstrap_servers)
    try:
        await admin.start()
        existing = set(await admin.list_topics())
        for name in TOPICS:
            if name in existing:
                continue
            try:
                await admin.create_topics([NewTopic(
                    name, num_partitions=3 if name == 'trades.user' else 1, replication_factor=1,
                    topic_configs={"retention.ms": "-1" if name == 'trades.user' else "604800000" if name in ('news.crypto','events.invalid') else "3600000"},
                )])
            except TopicAlreadyExistsError:
                pass
            log.info("Topic ready: %s", name)
    finally:
        await admin.close()


async def consume(settings, group: str, topics: list[str], handler, producer=None):
    consumer = AIOKafkaConsumer(
        *topics, bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=f"crypto-{group}-{getattr(settings, 'kafka_group_version', 'v1')}", auto_offset_reset="earliest",
        enable_auto_commit=False, max_poll_records=100,
        max_poll_interval_ms=600_000,
        # Decode inside the handler loop, so malformed JSON can be quarantined.
    )
    try:
        await consumer.start()
        async for record in consumer:
            delay = 0.5
            while True:
                try:
                    try:
                        payload = json.loads(record.value)
                        if not isinstance(payload, dict):
                            raise ValueError("Event payload must be a JSON object")
                        await handler(payload, record)
                    except (ValueError, KeyError, TypeError) as exc:
                        REJECTED.labels("invalid").inc()
                        log.warning("Invalid event at %s:%s: %s", record.topic, record.offset, exc)
                        if producer is None:
                            raise
                        await producer.send_and_wait("events.invalid" if record.topic in ('news.crypto','trades.user') else "prices.invalid", {
                            "topic": record.topic, "partition": record.partition,
                            "offset": record.offset, "error": str(exc),
                            "raw": record.value.decode(errors="replace")[:4096],
                        }, key=b"BTC")
                    # Commit this partition only, after every required side effect is acknowledged.
                    await consumer.commit({
                        TopicPartition(record.topic, record.partition): record.offset + 1,
                    })
                    break
                except asyncio.CancelledError:
                    raise
                except (CommitFailedError, IllegalStateError):
                    # Rejoin after an expired poll/rebalance instead of retrying a revoked
                    # partition forever. The component supervisor restarts from committed offsets.
                    log.exception("Consumer assignment changed; restarting for replay")
                    raise
                except Exception:
                    ERRORS.labels(group).inc()
                    log.exception("Processing failed; retaining offset %s for retry", record.offset)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 10)
    finally:
        await consumer.stop()
