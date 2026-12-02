"""Retail sales & profitability analysis (Superstore).

Pipeline:
  1. Load the raw CSV into SQLite and clean it with SQL (sql/01_clean.sql).
  2. Run the profitability queries (sql/02_analysis.sql) and save each result.
  3. Test whether deep discounts (>20%) have a lower profit margin (Welch t-test).
  4. Train an XGBoost model that flags loss-making orders, and explain it with SHAP.
  5. Export a clean extract for the Tableau dashboard.

Run:  python analysis.py
"""
import json
import re
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from scipy import stats
from sklearn.metrics import classification_report, roc_auc_score
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "SampleSuperstore_raw.csv"
OUT = ROOT / "outputs"
TABLEAU = ROOT / "tableau"
SEED = 42


def run_sql_file(con, path):
    con.executescript(path.read_text())


def run_named_queries(con, path):
    """Split a .sql file on '-- name: x' markers and return {name: DataFrame}."""
    parts = re.split(r"^-- name: (\w+)\s*$", path.read_text(), flags=re.M)
    return {parts[i]: pd.read_sql_query(parts[i + 1], con)
            for i in range(1, len(parts), 2)}


def main():
    OUT.mkdir(exist_ok=True)
    TABLEAU.mkdir(exist_ok=True)
    results = {}

    # ---- 1. Load + clean in SQL ------------------------------------------
    raw = pd.read_csv(RAW)
    con = sqlite3.connect(":memory:")
    raw.to_sql("raw_sales", con, index=False)
    run_sql_file(con, ROOT / "sql" / "01_clean.sql")

    log = pd.read_sql_query("SELECT * FROM cleaning_log", con)
    clean = pd.read_sql_query("SELECT * FROM clean_sales", con)
    results["raw_rows"] = len(raw)
    results["clean_rows"] = len(clean)
    results["cleaning_log"] = dict(zip(log.issue, log.n_rows.astype(int)))
    results["exact_duplicates_kept"] = int(clean.is_exact_duplicate.sum())
    print(f"Raw rows: {len(raw):,} -> clean rows: {len(clean):,}")
    print(log.to_string(index=False), "\n")

    # ---- 2. SQL analysis ---------------------------------------------------
    for name, df in run_named_queries(con, ROOT / "sql" / "02_analysis.sql").items():
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(f"== {name}\n{df.to_string(index=False)}\n")
        if name in ("overall", "high_vs_normal_discount", "discount_cap_scenario"):
            results[name] = df.to_dict(orient="records")

    # ---- 3. Hypothesis test -----------------------------------------------
    clean["margin"] = clean.profit / clean.sales
    deep = clean.loc[clean.discount > 0.2, "margin"]
    rest = clean.loc[clean.discount <= 0.2, "margin"]
    t, p = stats.ttest_ind(deep, rest, equal_var=False)
    results["t_test_margin"] = {
        "test": "Welch two-sample t-test on per-order profit margin",
        "mean_margin_deep_discount": round(float(deep.mean()), 4),
        "mean_margin_other": round(float(rest.mean()), 4),
        "t_statistic": round(float(t), 2),
        "p_value": float(p),
        "significant_at_0.001": bool(p < 0.001),
    }
    print(f"Welch t-test on margin: t = {t:.2f}, p = {p:.2e}\n")

    # Chart: profit by discount band
    band = pd.read_csv(OUT / "by_discount_band.csv")
    fig, ax = plt.subplots(figsize=(7, 4))
    colors = ["#2a9d8f" if v >= 0 else "#e76f51" for v in band.profit]
    ax.bar(band.discount_band, band.profit / 1000, color=colors)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Discount band")
    ax.set_ylabel("Total profit ($K)")
    ax.set_title("Profit by discount band")
    fig.tight_layout()
    fig.savefig(OUT / "profit_by_discount_band.png", dpi=150)
    plt.close(fig)

    # ---- 4. XGBoost: flag loss-making orders ----------------------------
    features = ["ship_mode", "segment", "region", "state", "category",
                "sub_category", "sales", "quantity", "discount"]
    X = clean[features].copy()
    for col in ["ship_mode", "segment", "region", "state", "category", "sub_category"]:
        X[col] = X[col].astype("category")
    y = clean.is_loss
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=SEED)

    model = XGBClassifier(n_estimators=300, max_depth=5, learning_rate=0.05,
                          subsample=0.9, colsample_bytree=0.9,
                          enable_categorical=True, tree_method="hist",
                          eval_metric="auc", random_state=SEED)
    model.fit(X_tr, y_tr)
    proba = model.predict_proba(X_te)[:, 1]
    auc = roc_auc_score(y_te, proba)
    report = classification_report(y_te, (proba >= 0.5).astype(int),
                                   target_names=["profitable", "loss"], output_dict=True)
    results["xgboost"] = {
        "target": "order is loss-making (profit < 0)",
        "loss_rate": round(float(y.mean()), 4),
        "test_size": int(len(y_te)),
        "roc_auc": round(float(auc), 4),
        "loss_precision": round(report["loss"]["precision"], 4),
        "loss_recall": round(report["loss"]["recall"], 4),
    }
    print(f"XGBoost loss-order classifier: test ROC-AUC = {auc:.3f}\n")

    # SHAP: which features drive the loss predictions?
    explainer = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_te)
    importance = (pd.Series(np.abs(shap_values).mean(axis=0), index=features)
                  .sort_values(ascending=False))
    importance.rename("mean_abs_shap").to_csv(OUT / "shap_importance.csv")
    results["xgboost"]["top_shap_features"] = importance.round(4).head(5).to_dict()

    fig, ax = plt.subplots(figsize=(7, 4))
    importance.iloc[::-1].plot.barh(ax=ax, color="#264653")
    ax.set_xlabel("Mean |SHAP value| (impact on loss prediction)")
    ax.set_title("What drives loss-making orders?")
    fig.tight_layout()
    fig.savefig(OUT / "shap_importance.png", dpi=150)
    plt.close(fig)

    # ---- 5. Exports ---------------------------------------------------------
    clean.drop(columns=["margin"]).to_csv(TABLEAU / "superstore_tableau_extract.csv", index=False)
    (OUT / "results.json").write_text(json.dumps(results, indent=2))
    print("Saved outputs/ and tableau/superstore_tableau_extract.csv")


if __name__ == "__main__":
    main()
