CREATE MATERIALIZED VIEW IF NOT EXISTS price_ticks_5s
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '5 seconds', time) AS bucket, symbol, source,
       first(price, time) AS open, MAX(price) AS high, MIN(price) AS low, last(price, time) AS close,
       SUM(price) AS price_sum, SUM(quantity) AS quantity, COUNT(*) AS samples
FROM price_ticks
GROUP BY 1, symbol, source
WITH NO DATA;

CREATE MATERIALIZED VIEW IF NOT EXISTS price_comparisons_5s
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '5 seconds', time) AS bucket, symbol,
       SUM(price_a) AS sum_a, SUM(price_b) AS sum_b, SUM(diff) AS sum_diff, SUM(diff_pct) AS sum_pct,
       MAX(ABS(diff_pct)) AS max_abs_diff_pct, COUNT(*) AS samples
FROM price_comparisons
WHERE status = 'fresh'
GROUP BY 1, symbol
WITH NO DATA;
