-- Apply only after schema migrations. Re-running on the current schema is safe.
ALTER TABLE price_ticks SET (timescaledb.compress, timescaledb.compress_segmentby = 'symbol,source');
ALTER TABLE price_comparisons SET (timescaledb.compress, timescaledb.compress_segmentby = 'symbol');
ALTER TABLE discrepancy_alerts SET (timescaledb.compress, timescaledb.compress_segmentby = 'symbol');
SELECT add_compression_policy('price_ticks', INTERVAL '1 day', if_not_exists => TRUE);
SELECT add_compression_policy('price_comparisons', INTERVAL '1 day', if_not_exists => TRUE);
SELECT add_compression_policy('discrepancy_alerts', INTERVAL '1 day', if_not_exists => TRUE);
