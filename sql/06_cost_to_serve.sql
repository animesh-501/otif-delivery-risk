-- Cost to serve: real order profit minus simulated freight.
-- Inputs (registered from Python):
--   raw_items   one row per order line from the DataCo file (real)
--   shipments   data/simulated/shipments.csv, one row per order (simulated freight)
-- The file's profit has no shipping inside (audit check 3: margin is flat across shipping modes),
-- so freight is taken off on top. Cancelled orders never shipped, so they are left out.

-- One row per shipped order
CREATE OR REPLACE TABLE cts_orders AS
WITH o AS (
    SELECT
        order_id,
        ANY_VALUE(customer_id)                           AS customer_id,
        MIN(order_ts)                                    AS order_ts,
        ANY_VALUE(shipping_mode)                         AS shipping_mode,
        ANY_VALUE(market)                                AS market,
        ANY_VALUE(customer_segment)                      AS customer_segment,
        COUNT(*)                                         AS lines,
        SUM(quantity)                                    AS units,
        SUM(item_total)                                  AS net_sales,
        SUM(profit_line)                                 AS profit_before_freight,
        BOOL_OR(delivery_status = 'Shipping canceled')   AS cancelled
    FROM raw_items
    GROUP BY order_id
)
SELECT
    o.*,
    s.weight_kg,
    s.freight_cost,
    o.profit_before_freight - s.freight_cost             AS profit_after_freight,
    CASE WHEN o.net_sales <  100 THEN '1 under $100'
         WHEN o.net_sales <  200 THEN '2 $100-199'
         WHEN o.net_sales <  400 THEN '3 $200-399'
         WHEN o.net_sales <  800 THEN '4 $400-799'
         ELSE                         '5 $800+' END      AS size_band
FROM o
JOIN shipments s USING (order_id)
WHERE NOT o.cancelled;

-- One row per customer, ranked from most to least profitable after freight (for the whale curve)
CREATE OR REPLACE TABLE cts_customers AS
WITH c AS (
    SELECT
        customer_id,
        COUNT(*)                                         AS orders,
        SUM(net_sales)                                   AS net_sales,
        SUM(profit_before_freight)                       AS profit_before_freight,
        SUM(freight_cost)                                AS freight_cost,
        SUM(profit_after_freight)                        AS profit_after_freight,
        AVG(net_sales)                                   AS avg_order_value,
        AVG(CASE WHEN shipping_mode IN ('Same Day', 'First Class') THEN 1 ELSE 0 END) AS fast_mode_share,
        MODE(market)                                     AS main_market,
        ANY_VALUE(customer_segment)                      AS customer_segment
    FROM cts_orders
    GROUP BY customer_id
)
SELECT
    c.*,
    ROW_NUMBER() OVER (ORDER BY profit_after_freight DESC, customer_id)                   AS profit_rank,
    SUM(profit_after_freight) OVER (ORDER BY profit_after_freight DESC, customer_id
                                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        / SUM(profit_after_freight) OVER ()                                                AS cum_profit_share
FROM c;
