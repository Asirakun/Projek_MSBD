import json
import logging
from datetime import UTC, datetime

from prometheus_client import Counter, Gauge, Histogram

TICKS = Counter("crypto_ticks", "Successfully processed price events", ["component", "source"])
ERRORS = Counter("crypto_errors", "Processing failures", ["component"])
REJECTED = Counter("crypto_rejected_events", "Rejected or duplicate events", ["reason"])
ALERTS = Counter("crypto_discrepancy_alerts", "Alerts emitted")
LATENCY = Histogram(
    "crypto_ingestion_latency_seconds",
    "Source trade to comparator latency",
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10),
)
CONNECTION = Gauge("crypto_source_connected", "Producer WebSocket connection state", ["source"])


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        result = {
            "time": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "component": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            result["exception"] = self.formatException(record.exc_info)
        return json.dumps(result, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
