-- OTIF by market by month, with p-chart control limits.
-- Runs on the orders table from 02_orders.sql.
--
-- Two sets of limits per market-month:
--   * standard p-chart: centre = the market's own OTIF over all the months it has orders,
--     limits = centre +/- 3 * sqrt(centre * (1 - centre) / orders that month)
--   * mode-mix adjusted: centre = the OTIF that month's mode mix would give at each mode's
--     company-wide OTIF. Its variance adds up each order's own p * (1 - p) at its mode's rate,
--     because modes are not alike (First Class is 0% every time, so it adds no noise at all).
--     A month outside these limits moved for a reason other than mode mix.

CREATE OR REPLACE TABLE otif_by_market_month AS
WITH mode_rate AS (
    SELECT shipping_mode, AVG(otif::INT) AS mode_otif
    FROM orders
    GROUP BY shipping_mode
),
cell AS (
    SELECT
        o.market,
        DATE_TRUNC('month', o.order_ts)::DATE                    AS month,
        COUNT(*)                                                 AS orders,
        SUM(o.otif::INT)                                         AS otif_orders,
        AVG(o.otif::INT)                                         AS otif_rate,
        AVG(o.on_time::INT) FILTER (WHERE NOT o.cancelled)       AS on_time_rate_shipped,
        AVG(o.cancelled::INT)                                    AS cancel_rate,
        AVG(m.mode_otif)                                         AS expected_otif_mode_mix,
        AVG(m.mode_otif * (1 - m.mode_otif))                     AS mode_var_per_order,
        AVG((o.shipping_mode = 'Same Day')::INT)                 AS share_same_day,
        AVG((o.shipping_mode = 'First Class')::INT)              AS share_first_class,
        AVG((o.shipping_mode = 'Second Class')::INT)             AS share_second_class,
        AVG((o.shipping_mode = 'Standard Class')::INT)           AS share_standard_class
    FROM orders o
    JOIN mode_rate m USING (shipping_mode)
    GROUP BY 1, 2
),
centred AS (
    SELECT
        *,
        SUM(otif_orders) OVER (PARTITION BY market) / SUM(orders) OVER (PARTITION BY market) AS p_bar,
        orders / SUM(orders) OVER (PARTITION BY month)                                        AS market_share_of_month
    FROM cell
)
SELECT
    market,
    month,
    orders,
    market_share_of_month,
    otif_rate,
    on_time_rate_shipped,
    cancel_rate,
    p_bar,
    GREATEST(p_bar - 3 * SQRT(p_bar * (1 - p_bar) / orders), 0)  AS lcl,
    LEAST(p_bar + 3 * SQRT(p_bar * (1 - p_bar) / orders), 1)     AS ucl,
    (otif_rate - p_bar) / SQRT(p_bar * (1 - p_bar) / orders)     AS z,
    expected_otif_mode_mix,
    mode_var_per_order,
    expected_otif_mode_mix - 3 * SQRT(mode_var_per_order / orders)            AS lcl_mode_adjusted,
    expected_otif_mode_mix + 3 * SQRT(mode_var_per_order / orders)            AS ucl_mode_adjusted,
    (otif_rate - expected_otif_mode_mix) / SQRT(mode_var_per_order / orders)  AS z_mode_adjusted,
    share_same_day,
    share_first_class,
    share_second_class,
    share_standard_class
FROM centred
ORDER BY market, month;

-- One row per market: totals, the spread of its monthly OTIF, and how many months fall
-- outside each set of limits
CREATE OR REPLACE TABLE otif_by_market AS
SELECT
    market,
    COUNT(*)                                                     AS months,
    SUM(orders)                                                  AS orders,
    SUM(orders) / SUM(SUM(orders)) OVER ()                       AS share_of_orders,
    ANY_VALUE(p_bar)                                             AS otif_rate,
    SUM(expected_otif_mode_mix * orders) / SUM(orders)           AS expected_otif_mode_mix,
    MIN(otif_rate)                                               AS min_month_otif,
    MAX(otif_rate)                                               AS max_month_otif,
    SUM(share_first_class * orders) / SUM(orders)                AS share_first_class,
    SUM(share_second_class * orders) / SUM(orders)               AS share_second_class,
    COUNT(*) FILTER (WHERE ABS(z) > 3)                           AS months_outside_limits,
    COUNT(*) FILTER (WHERE ABS(z_mode_adjusted) > 3)             AS months_outside_mode_adjusted_limits
FROM otif_by_market_month
GROUP BY market
ORDER BY orders DESC;

-- Head to head: markets only overlap in a few months (most months hold one market's orders).
-- Months where at least 4 markets each have 40+ orders, one row per market, OTIF against
-- what its mode mix predicts.
CREATE OR REPLACE TABLE otif_market_overlap AS
WITH overlap_months AS (
    SELECT month
    FROM otif_by_market_month
    WHERE orders >= 40
    GROUP BY month
    HAVING COUNT(*) >= 4
)
SELECT
    market,
    COUNT(*)                                                             AS months,
    SUM(orders)                                                          AS orders,
    SUM(otif_rate * orders) / SUM(orders)                                AS otif_rate,
    SUM(expected_otif_mode_mix * orders) / SUM(orders)                   AS expected_otif_mode_mix,
    (SUM(otif_rate * orders) - SUM(expected_otif_mode_mix * orders))
        / SQRT(SUM(mode_var_per_order * orders))                         AS z_mode_adjusted,
    MIN(month)                                                           AS first_month,
    MAX(month)                                                           AS last_month
FROM otif_by_market_month
JOIN overlap_months USING (month)
GROUP BY market
ORDER BY orders DESC;
