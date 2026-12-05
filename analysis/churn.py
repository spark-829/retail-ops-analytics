"""RFM segmentation and a 90-day churn model on the real Online Retail II orders.

Definitions
- Features for a customer are computed from orders on or before a cutoff date.
- Churned = no purchase in the 90 days after the cutoff.
- Validation is split by TIME, not at random: train with cutoff 2011-06-11, test
  with cutoff 2011-09-10 (its 90-day label window ends at the last data date).
- Final scores: model refit on the test cutoff, applied at 2011-12-09.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_score, recall_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HORIZON = 90
DATA_END = date(2011, 12, 9)
TEST_CUTOFF = DATA_END - timedelta(days=HORIZON)          # 2011-09-10
TRAIN_CUTOFF = TEST_CUTOFF - timedelta(days=HORIZON + 1)  # 2011-06-11, label window ends before test cutoff
FEATURES = ["recency_days", "frequency", "monetary_gbp", "tenure_days", "avg_order_value_gbp",
            "return_rate", "distinct_products", "orders_last_90d", "is_uk"]

ORDERS_SQL = """
select customer_id, invoice_no, invoice_date, country, stock_code, line_type, line_amount_gbp
from {marts}.fct_order_lines
where customer_id is not null and line_category = 'product'
"""


def features(lines: pd.DataFrame, cutoff: date) -> pd.DataFrame:
    hist = lines[lines["invoice_date"] <= pd.Timestamp(cutoff)]
    sales = hist[hist["line_type"] == "sale"]
    inv = sales.groupby(["customer_id", "invoice_no"]).agg(
        day=("invoice_date", "min"), value=("line_amount_gbp", "sum")).reset_index()
    g = inv.groupby("customer_id")
    f = pd.DataFrame({
        "last": g["day"].max(),
        "first": g["day"].min(),
        "frequency": g.size(),
        "monetary_gbp": g["value"].sum(),
        "orders_last_90d": inv[inv["day"] > pd.Timestamp(cutoff - timedelta(days=90))]
        .groupby("customer_id").size(),
    })
    f["orders_last_90d"] = f["orders_last_90d"].fillna(0)
    f["recency_days"] = (pd.Timestamp(cutoff) - f["last"]).dt.days
    f["tenure_days"] = (pd.Timestamp(cutoff) - f["first"]).dt.days
    f["avg_order_value_gbp"] = f["monetary_gbp"] / f["frequency"]
    returned = -hist[hist["line_type"] == "return"].groupby("customer_id")["line_amount_gbp"].sum()
    f["return_rate"] = (returned.reindex(f.index).fillna(0) / f["monetary_gbp"].where(f["monetary_gbp"] > 0)).fillna(0)
    f["distinct_products"] = sales.groupby("customer_id")["stock_code"].nunique()
    country = hist.sort_values("invoice_date").groupby("customer_id")["country"].last()
    f["is_uk"] = (country.reindex(f.index) == "United Kingdom").astype(int)
    return f.drop(columns=["last", "first"])


def labels(lines: pd.DataFrame, cutoff: date, horizon: int = HORIZON) -> pd.Series:
    window = lines[(lines["line_type"] == "sale")
                   & (lines["invoice_date"] > pd.Timestamp(cutoff))
                   & (lines["invoice_date"] <= pd.Timestamp(cutoff + timedelta(days=horizon)))]
    return pd.Series(1, index=lines["customer_id"].unique()).drop(window["customer_id"].unique(), errors="ignore")


def dataset(lines: pd.DataFrame, cutoff: date) -> tuple[pd.DataFrame, pd.Series]:
    X = features(lines, cutoff)
    churned = labels(lines, cutoff)
    y = churned.reindex(X.index).fillna(0).astype(int)
    return X, y


def models() -> dict:
    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "gradient_boosting": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05,
                                                            max_iter=300, random_state=0),
    }


def transform(X: pd.DataFrame) -> pd.DataFrame:
    X = X[FEATURES].copy()
    for c in ["recency_days", "frequency", "monetary_gbp", "tenure_days", "avg_order_value_gbp",
              "distinct_products", "orders_last_90d"]:
        X[c] = np.log1p(X[c].clip(lower=0))
    return X


def evaluate(y, p, threshold=0.5) -> dict:
    pred = (p >= threshold).astype(int)
    return {
        "roc_auc": roc_auc_score(y, p),
        "pr_auc": average_precision_score(y, p),
        "precision": precision_score(y, pred, zero_division=0),
        "recall": recall_score(y, pred, zero_division=0),
        "brier": brier_score_loss(y, p),
    }


def rfm(lines: pd.DataFrame, as_of: date = DATA_END) -> pd.DataFrame:
    """Quintile RFM scores (5 = best) and named segments."""
    f = features(lines, as_of)
    f = f[f["monetary_gbp"] > 0]
    r = pd.qcut(f["recency_days"].rank(method="first"), 5, labels=[5, 4, 3, 2, 1]).astype(int)
    fr = pd.qcut(f["frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    m = pd.qcut(f["monetary_gbp"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    out = pd.DataFrame({"recency_days": f["recency_days"], "frequency": f["frequency"],
                        "monetary_gbp": f["monetary_gbp"].round(2), "r_score": r, "f_score": fr, "m_score": m})
    fm = (fr + m) / 2
    out["rfm_segment"] = np.select(
        [(r >= 4) & (fm >= 4), (r >= 3) & (fm >= 3), (r >= 4) & (fm < 2), (r >= 3) & (fm < 3),
         (r <= 2) & (fm >= 4), (r <= 2) & (fm >= 2.5), (r <= 2) & (fm >= 1.5)],
        ["Champions", "Loyal", "New", "Promising", "Can't lose", "At risk", "Hibernating"],
        default="Lost")
    return out
