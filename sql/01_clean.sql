-- 01_clean.sql
-- Cleans the raw Superstore extract (table: raw_sales) into clean_sales.
-- Runs in SQLite 3.25+ (window functions). Loaded and executed by analysis.py.

DROP TABLE IF EXISTS clean_sales;
DROP TABLE IF EXISTS cleaning_log;

-- 1) Flag every row with the first validation rule it breaks.
CREATE TABLE cleaning_log AS
WITH flagged AS (
    SELECT
        rowid AS row_id,
        *,
        CASE
            WHEN Sales IS NULL      THEN 'missing_sales'
            WHEN Sales <= 0         THEN 'non_positive_sales'
            WHEN Quantity <= 0      THEN 'non_positive_quantity'
            WHEN Discount < 0 OR Discount > 1 THEN 'invalid_discount'
            ELSE 'valid'
        END AS issue
    FROM raw_sales
)
SELECT issue, COUNT(*) AS n_rows
FROM flagged
GROUP BY issue
ORDER BY n_rows DESC;

-- 2) Keep only valid rows. Exact duplicates are counted with a window
--    function but kept: the extract has no order ID, so two identical
--    line items can be genuine separate orders.
CREATE TABLE clean_sales AS
WITH valid AS (
    SELECT *
    FROM raw_sales
    WHERE Sales IS NOT NULL
      AND Sales > 0
      AND Quantity > 0
      AND Discount BETWEEN 0 AND 1
),
dup_check AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY "Ship Mode", Segment, City, State, "Postal Code",
                         Category, "Sub-Category", Sales, Quantity, Discount, Profit
            ORDER BY Sales
        ) AS dup_rank
    FROM valid
)
SELECT
    "Ship Mode" AS ship_mode, Segment AS segment, Country AS country,
    City AS city, State AS state, "Postal Code" AS postal_code,
    Region AS region, Category AS category, "Sub-Category" AS sub_category,
    Sales AS sales, Quantity AS quantity, Discount AS discount, Profit AS profit,
    CASE WHEN dup_rank > 1 THEN 1 ELSE 0 END AS is_exact_duplicate,
    CASE
        WHEN Discount = 0     THEN '0%'
        WHEN Discount <= 0.2  THEN '1-20%'
        WHEN Discount <= 0.4  THEN '21-40%'
        ELSE '>40%'
    END AS discount_band,
    CASE WHEN Profit < 0 THEN 1 ELSE 0 END AS is_loss
FROM dup_check;
