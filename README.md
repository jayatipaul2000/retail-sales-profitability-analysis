# Retail Sales & Profitability Analysis

**Question:** why do some Superstore orders lose money, and what should change?

**Answer:** deep discounts. Orders discounted **above 20%** lost **$135K at a −37% margin**, while all other orders made **$422K profit**. I recommend **capping discounts at 20%**.

**Stack:** SQL (SQLite: CTEs, window functions) · Python (pandas, SciPy) · XGBoost · SHAP · Tableau

![Profit by discount band](outputs/profit_by_discount_band.png)

## Pipeline

| Step | What it does | Where |
|---|---|---|
| 1. Clean | Load 10,800 raw rows into SQLite. Flag invalid rows with a CTE (missing sales, non-positive sales, zero quantity). Count exact duplicates with a `ROW_NUMBER()` window. Keep **9,994 valid rows ($2.3M sales)**. | `sql/01_clean.sql` |
| 2. Analyse | Profit and margin by discount band. Sub-category ranking with `RANK()`, running totals and share of profit (window functions). Worst two states per region (`ROW_NUMBER() OVER (PARTITION BY region …)`). A what-if for a discount cap. | `sql/02_analysis.sql` |
| 3. Test | Welch's t-test on per-order profit margin, >20% discount vs ≤20% | `analysis.py` |
| 4. Model | XGBoost classifier that flags loss-making orders, explained with SHAP | `analysis.py` |
| 5. Visualise | Clean extract exported for the Tableau dashboard | `tableau/` |

## Key results

**Data cleaning:** 10,800 → 9,994 rows

| Issue | Rows removed |
|---|---|
| Non-positive sales | 269 |
| Zero quantity | 269 |
| Missing sales | 268 |

There are 17 exact duplicate rows, but they were **kept**. The data has no order ID, so identical line items can be genuine separate orders.

**Discounts above 20% destroy profit**

| Group | Orders | Sales | Profit | Margin | Loss-making orders |
|---|---|---|---|---|---|
| Discount ≤ 20% | 8,601 | $1.93M | **+$421.8K** | +21.8% | 6.1% |
| Discount > 20% | 1,393 | $0.36M | **−$135.4K** | −37.3% | 96.8% |

- **t-test:** the margin difference is significant (Welch t = −59.6, p < 0.001).
- **Where the losses are:** Tables (−$17.7K), Bookcases (−$3.5K) and Supplies (−$1.2K) are the only loss-making sub-categories. Tables and Bookcases have the highest average discounts in Furniture. Texas and Ohio are the biggest loss-making states.
- **What-if:** without the >20%-discount orders, profit would have been $421.8K instead of $286.4K. This is an upper bound, because it ignores sales those discounts may have won.

**Loss-order model**

The XGBoost model predicts whether an order loses money from ship mode, segment, region, state, category, sub-category, sales, quantity and discount. Profit is excluded.

| Metric | Value |
|---|---|
| ROC-AUC (20% stratified test set, n = 1,999) | **0.988** |
| Precision on loss orders | 0.91 |
| Recall on loss orders | 0.85 |

SHAP shows that **discount** is by far the strongest driver, followed by **sub-category** and **state**.

![SHAP importance](outputs/shap_importance.png)

All numbers are in `outputs/results.json` and the CSVs in `outputs/`.

## Tableau dashboard

**[View the dashboard on Tableau Public](https://public.tableau.com/app/profile/jayati.paul/viz/SuperstoreDiscountProfitability/SuperstoreDiscountsabove20losemoney)**

The dashboard shows:
- **profit by discount band:** both bands above 20% are negative, together −$135K
- **profit by sub-category:** Tables, Bookcases and Supplies are the only loss-makers

Together they support the 20% discount-cap recommendation. It's built from `tableau/superstore_tableau_extract.csv`, the clean dataset with the `discount_band` and `is_loss` columns created in the SQL step.

## How to run

```bash
pip install -r requirements.txt
python analysis.py
```

## Data

This is the Superstore sample dataset, the standard Tableau sample data (also on Kaggle). `data/SampleSuperstore_raw.csv` is a raw copy with data-quality problems that the SQL step removes.
