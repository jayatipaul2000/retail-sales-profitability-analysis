-- 02_analysis.sql
-- Profitability queries on clean_sales. Each query is separated by a line
-- "-- name: <query_name>" so analysis.py can run them and save each result.

-- name: overall
SELECT COUNT(*)                         AS orders,
       ROUND(SUM(sales), 2)             AS total_sales,
       ROUND(SUM(profit), 2)            AS total_profit,
       ROUND(100.0 * SUM(profit) / SUM(sales), 2) AS margin_pct
FROM clean_sales;

-- name: high_vs_normal_discount
-- The key finding: orders discounted above 20% vs everything else.
SELECT CASE WHEN discount > 0.2 THEN 'discount > 20%' ELSE 'discount <= 20%' END AS grp,
       COUNT(*)                         AS orders,
       ROUND(SUM(sales), 2)             AS sales,
       ROUND(SUM(profit), 2)            AS profit,
       ROUND(100.0 * SUM(profit) / SUM(sales), 2) AS margin_pct,
       ROUND(100.0 * AVG(is_loss), 1)   AS pct_loss_orders
FROM clean_sales
GROUP BY grp;

-- name: by_discount_band
SELECT discount_band,
       COUNT(*)                         AS orders,
       ROUND(SUM(sales), 2)             AS sales,
       ROUND(SUM(profit), 2)            AS profit,
       ROUND(100.0 * SUM(profit) / SUM(sales), 2) AS margin_pct
FROM clean_sales
GROUP BY discount_band
ORDER BY MIN(discount);

-- name: sub_category_ranking
-- Window functions: rank sub-categories by profit, with a running total
-- and each one's share of total profit.
WITH sub AS (
    SELECT category, sub_category,
           SUM(sales)  AS sales,
           SUM(profit) AS profit,
           AVG(discount) AS avg_discount
    FROM clean_sales
    GROUP BY category, sub_category
)
SELECT category, sub_category,
       ROUND(sales, 2)                    AS sales,
       ROUND(profit, 2)                   AS profit,
       ROUND(100.0 * profit / sales, 2)   AS margin_pct,
       ROUND(avg_discount, 3)             AS avg_discount,
       RANK() OVER (ORDER BY profit DESC) AS profit_rank,
       ROUND(SUM(profit) OVER (ORDER BY profit DESC
             ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS running_profit,
       ROUND(100.0 * profit / SUM(profit) OVER (), 2) AS pct_of_total_profit
FROM sub
ORDER BY profit_rank;

-- name: worst_states_by_region
-- Window function: the two least profitable states inside each region.
WITH st AS (
    SELECT region, state, SUM(sales) AS sales, SUM(profit) AS profit
    FROM clean_sales
    GROUP BY region, state
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY region ORDER BY profit ASC) AS rn
    FROM st
)
SELECT region, state, ROUND(sales, 2) AS sales, ROUND(profit, 2) AS profit
FROM ranked
WHERE rn <= 2
ORDER BY region, rn;

-- name: discount_cap_scenario
-- What if discounts above 20% had not been given? (Simple what-if: removes
-- the loss from those orders; ignores any sales they might have lost.)
SELECT ROUND(SUM(profit), 2) AS actual_profit,
       ROUND(SUM(CASE WHEN discount > 0.2 THEN 0 ELSE profit END), 2) AS profit_without_deep_discount_orders,
       ROUND(-SUM(CASE WHEN discount > 0.2 THEN profit ELSE 0 END), 2) AS loss_from_deep_discounts
FROM clean_sales;
