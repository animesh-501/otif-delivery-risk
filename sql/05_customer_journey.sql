-- One row per order, seen from the customer's side: what happened on this order, what the
-- customer had been through before it, and what they did after it arrived.
-- Runs on raw_items (one row per order line, loaded by customer_impact.py).
--
--   delivered_ts   order time + actual transit days. The customer only knows the order was late
--                  once it arrives, so "after" is counted from here.
--   late           shipped (not cancelled) and actual days > promised days
--   prior_orders   orders the customer placed before this one
--   late_streak    for a late order: how many late deliveries in a row it ends (1, 2, 3...),
--                  counting shipped orders only. 0 for an on-time order.
--   next_order_ts  the customer's first order placed after this one was delivered (ASOF join)
--   orders_next_180 / sales_next_180   what the customer bought in the 180 days after delivery
--
-- Window: from October 2017 every order comes from a brand-new customer who never orders again
-- (checked in customer_impact.py), so the repeat-buying record ends on 2017-09-30. An order is
-- only judged if its whole follow-up window fits before that date.

CREATE OR REPLACE TABLE customer_orders AS
WITH o AS (
    SELECT
        order_id,
        ANY_VALUE(customer_id)                                   AS customer_id,
        MIN(order_ts)                                            AS order_ts,
        ANY_VALUE(shipping_mode)                                 AS shipping_mode,
        ANY_VALUE(promised_days)                                 AS promised_days,
        ANY_VALUE(actual_days)                                   AS actual_days,
        ANY_VALUE(customer_segment)                              AS customer_segment,
        ANY_VALUE(market)                                        AS market,
        SUM(sales)                                               AS sales,
        BOOL_OR(delivery_status = 'Shipping canceled')           AS cancelled
    FROM raw_items
    GROUP BY order_id
),
o2 AS (
    SELECT
        *,
        order_ts + INTERVAL (actual_days) DAY                    AS delivered_ts,
        NOT cancelled AND actual_days > promised_days            AS late,
        GREATEST(actual_days - promised_days, 0)                 AS days_late,
        ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_ts, order_id) - 1 AS prior_orders
    FROM o
),
-- gaps and islands: number the shipped orders per customer, and the late / on-time ones
-- separately; the difference stays constant inside a run of the same outcome
shipped AS (
    SELECT
        order_id, customer_id, order_ts, late,
        ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_ts, order_id)
          - ROW_NUMBER() OVER (PARTITION BY customer_id, late ORDER BY order_ts, order_id) AS island
    FROM o2
    WHERE NOT cancelled
),
streak AS (
    SELECT
        order_id,
        CASE WHEN late
             THEN ROW_NUMBER() OVER (PARTITION BY customer_id, late, island ORDER BY order_ts, order_id)
             ELSE 0 END                                          AS late_streak
    FROM shipped
),
-- share of the customer's earlier shipped orders that were late (their history before this order)
history AS (
    SELECT
        order_id,
        COALESCE(AVG(late::INT) OVER (PARTITION BY customer_id ORDER BY order_ts, order_id
                                      ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS prior_late_share
    FROM o2
    WHERE NOT cancelled
),
-- next order placed after delivery: ASOF join finds, per order, the first later order of the
-- same customer whose order time is after this order's delivery time
nxt AS (
    SELECT a.order_id, b.order_ts AS next_order_ts
    FROM o2 a
    ASOF LEFT JOIN o2 b
      ON a.customer_id = b.customer_id AND b.order_ts > a.delivered_ts
)
SELECT
    o2.*,
    COALESCE(s.late_streak, 0)                                   AS late_streak,
    h.prior_late_share,
    n.next_order_ts,
    DATE_DIFF('day', o2.delivered_ts, n.next_order_ts)           AS days_to_next,
    (SELECT COUNT(*) FROM o2 b
      WHERE b.customer_id = o2.customer_id
        AND b.order_ts > o2.delivered_ts
        AND b.order_ts <= o2.delivered_ts + INTERVAL 180 DAY)    AS orders_next_180,
    (SELECT COALESCE(SUM(b.sales), 0) FROM o2 b
      WHERE b.customer_id = o2.customer_id
        AND b.order_ts > o2.delivered_ts
        AND b.order_ts <= o2.delivered_ts + INTERVAL 180 DAY)    AS sales_next_180
FROM o2
LEFT JOIN streak s USING (order_id)
LEFT JOIN history h USING (order_id)
LEFT JOIN nxt n USING (order_id);
