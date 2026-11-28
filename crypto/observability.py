import json
import logging
import re
from urllib.parse import quote, quote_plus, urlsplit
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
    def __init__(self):
        super().__init__()
        from crypto.config import get_settings
        settings = get_settings()
        values = [settings.cryptopanic_auth_token.get_secret_value(), urlsplit(settings.mongo_uri).password or '',
                  urlsplit(settings.timescale_dsn).password or '']
        self.secrets = {encoded for value in values if value for encoded in (value,quote(value,safe=''),quote_plus(value))}

    def format(self, record: logging.LogRecord) -> str:
        result = {
            "time": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "component": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            result["exception"] = self.formatException(record.exc_info)
        output = json.dumps(result, ensure_ascii=False)
        for secret in self.secrets:
            output = output.replace(secret, '[REDACTED]')
        return re.sub(r'(?i)(auth_token=)[^&\s"\\]+', r'\1[REDACTED]', output)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    logging.getLogger('httpx').setLevel(logging.WARNING)
