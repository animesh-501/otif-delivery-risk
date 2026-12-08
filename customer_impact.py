"""Do customers buy less after a late order?

Case study chapter 4 (why it matters). Lateness here is mostly set by the shipping mode
(First Class is late every time), so a plain "late vs on time" comparison partly measures who
picks which mode. Each test below removes one more thing that could fake or hide an effect:

  1. Raw gap: came back within 180 days after a late vs an on-time order.
  2. Within each shipping mode: the same comparison, mode by mode.
  3. Controlled: logistic regression with mode, segment, order value, orders placed before,
     share of earlier orders that were late, and quarter. Standard errors clustered by customer,
     since one customer's orders are not independent.
  4. Same customer: compares each customer with themselves (customer fixed effects), so
     "some customers just buy more" drops out. Linear probability model, clustered by customer.
  5. Does it pile up? Second and third late order in a row, and 1 to 4 days late.
  6. Smallest effect the data could have caught (80% power, 5% two-sided: 2.8 standard errors),
     so a "no effect" result says how big an effect it rules out.

Before any of that, two checks on the data itself: where the repeat-buying record ends, and
whether late and on-time orders went to the same kind of customer (balance check).

Reads the raw file (data/raw/, the compressed copy in the repo works):
    python customer_impact.py

Writes:
  outputs/customer_impact_window.csv    orders per month from returning vs first-time customers
  outputs/customer_impact_balance.csv   late vs on-time orders, same mode: who were the customers
  outputs/customer_impact_by_mode.csv   came back within 90 / 180 days, by mode and on time vs late
  outputs/customer_impact_effects.csv   every estimate: effect, standard error, 95% interval, p,
                                        smallest detectable effect
  outputs/customer_impact_log.txt       console output
  charts/09_customer_impact.png
"""
import contextlib
import io
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import duckdb  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
from scipy import stats  # noqa: E402

import charts  # noqa: E402,F401  (sets the shared chart style)
import data  # noqa: E402
from charts import INK, LATE, MUTED, ON_TIME, _save  # noqa: E402
from config import CHART_DIR, OUT_DIR, RAW_FILE, SQL_DIR  # noqa: E402

warnings.filterwarnings("ignore", category=FutureWarning)
pd.set_option("display.width", 200)

COLS = {
    "Order Id": "order_id",
    "Order Customer Id": "customer_id",
    "order date (DateOrders)": "order_ts",
    "Shipping Mode": "shipping_mode",
    "Days for shipment (scheduled)": "promised_days",
    "Days for shipping (real)": "actual_days",
    "Delivery Status": "delivery_status",
    "Sales": "sales",
    "Customer Segment": "customer_segment",
    "Market": "market",
}
RECORD_END = pd.Timestamp("2017-10-01")   # repeat-buying record ends here (checked below)
WINDOWS = [90, 180]
MAIN_WINDOW = 180
MDE_Z = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)   # 2.80
MODES = ["Same Day", "First Class", "Second Class", "Standard Class"]
CONTROLS = ("C(shipping_mode) + C(customer_segment) + log_sales + log_prior + prior_late_share + C(quarter)")


def load():
    raw = pd.read_csv(RAW_FILE, encoding="latin-1", usecols=list(COLS)).rename(columns=COLS)
    raw["order_ts"] = pd.to_datetime(raw["order_ts"], format="%m/%d/%Y %H:%M")
    con = duckdb.connect()
    con.register("raw_df", raw)
    con.execute("CREATE TABLE raw_items AS SELECT * FROM raw_df")
    for stmt in data._statements(SQL_DIR / "05_customer_journey.sql"):
        con.execute(stmt)
    co = con.execute("SELECT * FROM customer_orders ORDER BY order_id").df()
    co["days_to_next"] = co.days_to_next.astype(float)
    co["late_streak"] = co.late_streak.astype(int)
    co["days_late"] = co.days_late.astype(int)
    return co


def check_window(co):
    """Where does the repeat-buying record end?"""
    first = co.groupby("customer_id").order_ts.transform("min")
    co = co.assign(month=co.order_ts.dt.to_period("M").dt.to_timestamp(),
                   returning=co.order_ts > first)
    w = co.groupby("month").agg(orders=("order_id", "size"), returning_orders=("returning", "sum"),
                                customers=("customer_id", "nunique")).reset_index()
    w["first_time_orders"] = w.orders - w.returning_orders
    w["returning_share"] = w.returning_orders / w.orders
    after = co[co.order_ts >= RECORD_END]
    before = co[co.order_ts < RECORD_END]
    per_before = before.groupby("customer_id").size()
    print("Where the repeat-buying record ends")
    print(w.tail(7).assign(returning_share=w.returning_share.round(3)).to_string(index=False))
    print(f"  from {RECORD_END:%Y-%m-%d}: {len(after):,} orders from {after.customer_id.nunique():,} customers; "
          f"{after.customer_id.isin(before.customer_id).sum()} of them seen before, "
          f"{after.customer_id.duplicated().sum()} repeat orders")
    print(f"  before {RECORD_END:%Y-%m-%d}: {len(per_before):,} customers, {(per_before >= 2).mean():.1%} ordered 2+ times "
          f"(the audit's 57.0% counts the one-order customers from Oct 2017 on)")
    new_by_month = before.groupby(before.groupby("customer_id").order_ts.transform("min").dt.to_period("M")).customer_id.nunique()
    print(f"  first-time customers per month before then: {new_by_month.iloc[0]:,} in {new_by_month.index[0]}, "
          f"{new_by_month.iloc[-1]:,} in {new_by_month.index[-1]} (a closed pool that keeps reordering)")
    # does the next order's mode depend on the last one? (if not, mode, and so lateness, is drawn fresh each order)
    b = before.sort_values(["customer_id", "order_ts"])
    b = b.assign(prev_mode=b.groupby("customer_id").shipping_mode.shift()).dropna(subset=["prev_mode"])
    tab = pd.crosstab(b.prev_mode, b.shipping_mode)
    chi, p, dof, _ = stats.chi2_contingency(tab)
    v = np.sqrt(chi / (tab.values.sum() * (min(tab.shape) - 1)))
    print(f"  mode of the next order vs the last one: chi-square p = {p:.2f}, Cramer's V {v:.3f}; same mode again "
          f"{(b.shipping_mode == b.prev_mode).mean():.1%}")
    return w, dict(after_orders=len(after), before_customers=len(per_before),
                   before_repeat=(per_before >= 2).mean(), mode_memory_p=p, mode_memory_v=v)


def eligible(co, window):
    e = co[(~co.cancelled) & (co.delivered_ts + pd.Timedelta(days=window) <= RECORD_END)].copy()
    for w in WINDOWS:
        e[f"back_{w}"] = (e.days_to_next <= w).astype(int)
    e["late_i"] = e.late.astype(int)
    e["log_sales"] = np.log(e.sales)
    e["log_prior"] = np.log1p(e.prior_orders)
    e["quarter"] = e.order_ts.dt.to_period("Q").astype(str)
    e["streak"] = np.select([e.late_streak == 0, e.late_streak == 1, e.late_streak == 2],
                            ["on time", "late, 1st in a row", "late, 2nd in a row"], "late, 3rd+ in a row")
    return e


def balance(e):
    """Late vs on-time orders inside the same mode: were they the same kind of customer and order?"""
    e = e.assign(consumer=(e.customer_segment == "Consumer").astype(int),
                 corporate=(e.customer_segment == "Corporate").astype(int))
    rows = []
    for var, label in [("prior_orders", "orders placed before"), ("prior_late_share", "share of earlier orders late"),
                       ("log_sales", "order value (log $)"), ("consumer", "Consumer segment"),
                       ("corporate", "Corporate segment")]:
        for mode, g in e.groupby("shipping_mode"):
            if g.late.nunique() < 2:
                continue
            a, b = g.loc[g.late, var], g.loc[~g.late, var]
            sd = np.sqrt((a.var() + b.var()) / 2)
            rows.append(dict(shipping_mode=mode, measure=label, late_mean=a.mean(), on_time_mean=b.mean(),
                             std_difference=(a.mean() - b.mean()) / sd if sd > 0 else 0.0,
                             late_orders=len(a), on_time_orders=len(b)))
    bal = pd.DataFrame(rows)
    print("\nBalance check: late vs on-time orders in the same mode (standardised difference; |d| < 0.1 = alike)")
    print(bal.round(3).to_string(index=False))
    return bal


def by_mode(e):
    rows = []
    for (mode, late), g in e.groupby(["shipping_mode", "late"]):
        r = dict(shipping_mode=mode, delivery="late" if late else "on time", orders=len(g),
                 customers=g.customer_id.nunique())
        for w in WINDOWS:
            p = g[f"back_{w}"].mean()
            r[f"came_back_{w}d"] = p
            r[f"ci95_{w}d"] = 1.96 * np.sqrt(p * (1 - p) / len(g))
        r["orders_next_180d"] = g.orders_next_180.mean()
        r["sales_next_180d"] = g.sales_next_180.mean()
        rows.append(r)
    t = pd.DataFrame(rows)
    t["shipping_mode"] = pd.Categorical(t.shipping_mode, MODES, ordered=True)
    return t.sort_values(["shipping_mode", "delivery"], ascending=[True, False]).reset_index(drop=True)


def effect_row(test, outcome, est, se, n, customers, unit, base):
    lo, hi = est - 1.96 * se, est + 1.96 * se
    return dict(test=test, outcome=outcome, effect=est, std_error=se, ci95_low=lo, ci95_high=hi,
                p_value=2 * stats.norm.sf(abs(est / se)), smallest_detectable=MDE_Z * se,
                base_rate=base, orders=n, customers=customers, unit=unit)


def logit_ame(e, y, terms):
    m = smf.logit(f"{y} ~ {terms} + {CONTROLS}", e).fit(disp=0, cov_type="cluster",
                                                        cov_kwds={"groups": e.customer_id})
    return m.get_margeff(at="overall", dummy=True).summary_frame()


def ols(e, y, terms):
    m = smf.ols(f"{y} ~ {terms} + {CONTROLS}", e).fit(cov_type="cluster", cov_kwds={"groups": e.customer_id})
    return m


def same_customer(e, y):
    """Customer fixed effects: demean everything within customer, then OLS, clustered by customer."""
    X = pd.get_dummies(e[["shipping_mode", "quarter"]], drop_first=True).astype(float)
    X["late_i"] = e.late_i.values
    d = pd.concat([X, e[[y]]], axis=1)
    dm = d - d.groupby(e.customer_id.values).transform("mean")
    keep = e.groupby("customer_id").late_i.transform("nunique").values > 1   # customers with both kinds
    r = sm.OLS(dm.loc[keep, y], dm.loc[keep, X.columns]).fit(cov_type="cluster",
                                                             cov_kwds={"groups": e.customer_id.values[keep]})
    return r.params["late_i"], r.bse["late_i"], int(keep.sum()), int(e.customer_id[keep].nunique())


def effects(e):
    rows = []
    n, nc = len(e), e.customer_id.nunique()
    print(f"\nOrders judged: {n:,} shipped orders from {nc:,} customers, delivered by "
          f"{(RECORD_END - pd.Timedelta(days=MAIN_WINDOW)):%Y-%m-%d} so the full {MAIN_WINDOW}-day window fits")

    for w in WINDOWS:
        y = f"back_{w}"
        base = e.loc[~e.late, y].mean()
        raw = e.loc[e.late, y].mean() - base
        se = np.sqrt(e.loc[e.late, y].var() / e.late.sum() + e.loc[~e.late, y].var() / (~e.late).sum())
        rows.append(effect_row("1 raw gap", f"came back within {w} days", raw, se, n, nc, "share", base))
        ame = logit_ame(e, y, "late_i").loc["late_i"]
        rows.append(effect_row("3 controlled (logit)", f"came back within {w} days", ame["dy/dx"],
                               ame["Std. Err."], n, nc, "share", base))
        est, se, n_fe, c_fe = same_customer(e, y)
        rows.append(effect_row("4 same customer (fixed effects)", f"came back within {w} days", est, se,
                               n_fe, c_fe, "share", base))

    for y, label in [("orders_next_180", "orders in next 180 days"), ("sales_next_180", "sales in next 180 days ($)")]:
        base = e.loc[~e.late, y].mean()
        m = ols(e, y, "late_i")
        rows.append(effect_row("3 controlled (OLS)", label, m.params["late_i"], m.bse["late_i"], n, nc,
                               "orders" if y.startswith("orders") else "$", base))
        est, se, n_fe, c_fe = same_customer(e, y)
        rows.append(effect_row("4 same customer (fixed effects)", label, est, se, n_fe, c_fe,
                               "orders" if y.startswith("orders") else "$", base))

    # modes where lateness varies (First Class is late every time and adds no comparison)
    v = e[e.shipping_mode != "First Class"]
    base = v.loc[~v.late, "back_180"].mean()
    ame = logit_ame(v, "back_180", "late_i").loc["late_i"]
    rows.append(effect_row("3b controlled, without First Class", "came back within 180 days", ame["dy/dx"],
                           ame["Std. Err."], len(v), v.customer_id.nunique(), "share", base))

    # does it pile up? late streak and days late, each against on-time orders
    base = e.loc[~e.late, "back_180"].mean()
    for col, levels, ref in [("streak", ["late, 1st in a row", "late, 2nd in a row", "late, 3rd+ in a row"], "on time"),
                             ("days_late", [1, 2, 3, 4], 0)]:
        terms = f"C({col}, Treatment(reference={ref!r}))"
        fr = logit_ame(e, "back_180", terms)
        for lv in levels:
            key = [k for k in fr.index if k.endswith(f"[T.{lv}]")][0]
            label = lv if col == "streak" else f"{lv} day{'s' if lv > 1 else ''} late"
            cnt = int((e[col] == lv).sum())
            rows.append(effect_row(f"5 dose: {label}", "came back within 180 days", fr.loc[key, "dy/dx"],
                                   fr.loc[key, "Std. Err."], cnt, e.loc[e[col] == lv, "customer_id"].nunique(),
                                   "share", base))

    eff = pd.DataFrame(rows)
    show = eff.copy()
    for c in ["effect", "std_error", "ci95_low", "ci95_high", "smallest_detectable", "base_rate"]:
        show[c] = np.where(show.unit == "share", (show[c] * 100).round(2), show[c].round(3))
    show["p_value"] = show.p_value.round(3)
    print("\nEffect of a late delivery (shares in percentage points; orders and $ per order judged)")
    print(show.drop(columns="unit").to_string(index=False))
    return eff


def chart(bm, eff):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 5.8), gridspec_kw={"width_ratios": [1, 1.1]})

    # left: came back within 180 days, on time vs late, per mode
    modes = [m for m in MODES if m in set(bm.shipping_mode.astype(str))]
    for i, mode in enumerate(modes):
        for delivery, color, marker, dy in [("on time", ON_TIME, "o", -0.13), ("late", LATE, "s", 0.13)]:
            r = bm[(bm.shipping_mode == mode) & (bm.delivery == delivery)]
            if r.empty:
                continue
            p, ci = r.came_back_180d.iloc[0] * 100, r.ci95_180d.iloc[0] * 100
            a1.errorbar(p, i + dy, xerr=ci, fmt=marker, color=color, ms=7, capsize=3, lw=1.4,
                        label=delivery if i == len(modes) - 1 or (mode == "Standard Class") else None)
            a1.text(p + ci + 0.25, i + dy, f"{p:.1f}%  ({int(r.orders.iloc[0]):,})", va="center", fontsize=8.5, color=INK)
    a1.set_yticks(range(len(modes)), modes)
    a1.invert_yaxis()
    a1.set_xlim(50, 63)
    a1.set_xlabel("Ordered again within 180 days of delivery (%)")
    h, l = a1.get_legend_handles_labels()
    uniq = dict(zip(l, h))
    a1.legend([uniq["on time"], uniq["late"]], ["after an on-time order", "after a late order"], loc="lower left",
              bbox_to_anchor=(0, 1.01), ncol=2, fontsize=8.5, handletextpad=0.3)
    a1.set_title("Customers come back at the same rate", pad=26)
    a1.text(0, -0.17, "First Class is late on every order, so it has no on-time group.\nBars: 95% interval; "
            "orders in brackets.", transform=a1.transAxes, color=MUTED, fontsize=8.5, va="top")

    # right: every estimate with its 95% interval, against the smallest effect the data could catch
    pick = eff[eff.outcome == "came back within 180 days"].copy()
    order = ["1 raw gap", "3 controlled (logit)", "4 same customer (fixed effects)", "5 dose: late, 1st in a row", "5 dose: late, 2nd in a row",
             "5 dose: late, 3rd+ in a row", "5 dose: 1 day late", "5 dose: 2 days late", "5 dose: 3 days late",
             "5 dose: 4 days late"]
    labels = {"1 raw gap": "Raw gap", "3 controlled (logit)": "Controlled for mode, segment, value, history",
              "4 same customer (fixed effects)": "Same customer, late vs on-time orders",
              "5 dose: late, 1st in a row": "1st late order in a row", "5 dose: late, 2nd in a row": "2nd in a row",
              "5 dose: late, 3rd+ in a row": "3rd+ in a row", "5 dose: 1 day late": "1 day late",
              "5 dose: 2 days late": "2 days late", "5 dose: 3 days late": "3 days late",
              "5 dose: 4 days late": "4 days late"}
    pick = pick.set_index("test").loc[order].reset_index()
    mde = pick.loc[pick.test == "3 controlled (logit)", "smallest_detectable"].iloc[0] * 100
    a2.axvspan(-mde, mde, color="#eaeef2", lw=0, zorder=0)
    a2.axvline(0, color=INK, lw=0.9)
    ys = np.arange(len(pick)) + np.where(pick.test.str.startswith("5"), 0.6, 0) + \
        np.where(pick.test.str.contains("day"), 0.4, 0)
    for y, (_, r) in zip(ys, pick.iterrows()):
        a2.errorbar(r.effect * 100, y, xerr=1.96 * r.std_error * 100, fmt="o", color=LATE, ms=6, capsize=3, lw=1.4)
        a2.text(5.6, y, f"{r.effect * 100:+.1f}", va="center", ha="right", fontsize=8.5, color=INK)
    a2.set_yticks(ys, [labels[t] for t in pick.test])
    a2.invert_yaxis()
    a2.set_xlim(-6, 6)
    a2.grid(axis="y", visible=False)
    a2.set_xlabel("Change in the come-back rate after a late order (percentage points)")
    a2.set_title("Every test lands on zero", pad=26)
    a2.text(0, -0.17, f"Dots: estimate; bars: 95% interval. Shaded: smaller than the data could detect "
            f"(±{mde:.1f} pts).\nDose rows compare against on-time orders, controlled as above.",
            transform=a2.transAxes, color=MUTED, fontsize=8.5, va="top")
    _save(fig, "09_customer_impact.png")


def main():
    co = load()
    win, facts = check_window(co)
    e = eligible(co, MAIN_WINDOW)
    bal = balance(e)
    bm = by_mode(e)
    print("\nCame back after delivery, by mode\n",
          bm.round({"came_back_90d": 4, "came_back_180d": 4, "ci95_90d": 4, "ci95_180d": 4,
                    "orders_next_180d": 3, "sales_next_180d": 1}).to_string(index=False))
    eff = effects(e)

    main_row = eff[(eff.test == "3 controlled (logit)") & (eff.outcome == f"came back within {MAIN_WINDOW} days")].iloc[0]
    fe_row = eff[(eff.test == "4 same customer (fixed effects)") & (eff.outcome == f"came back within {MAIN_WINDOW} days")].iloc[0]
    print(f"\nHeadline: {main_row.base_rate:.1%} of customers ordered again within {MAIN_WINDOW} days of an on-time "
          f"delivery; a late delivery changes that by {main_row.effect * 100:+.2f} pts (95% {main_row.ci95_low * 100:+.2f} to "
          f"{main_row.ci95_high * 100:+.2f}), p = {main_row.p_value:.2f}. Same customer: {fe_row.effect * 100:+.2f} pts "
          f"(95% {fe_row.ci95_low * 100:+.2f} to {fe_row.ci95_high * 100:+.2f}).")
    print(f"Smallest drop the data could have caught: {main_row.smallest_detectable * 100:.1f} pts controlled "
          f"({main_row.smallest_detectable / main_row.base_rate:.1%} of the base rate), "
          f"{fe_row.smallest_detectable * 100:.1f} pts same-customer")

    win.to_csv(OUT_DIR / "customer_impact_window.csv", index=False)
    bal.to_csv(OUT_DIR / "customer_impact_balance.csv", index=False)
    bm.to_csv(OUT_DIR / "customer_impact_by_mode.csv", index=False)
    eff.to_csv(OUT_DIR / "customer_impact_effects.csv", index=False)
    CHART_DIR.mkdir(exist_ok=True)
    chart(bm, eff)
    print("\nOutputs written to outputs and charts")


if __name__ == "__main__":
    buf = io.StringIO()

    class Tee(io.TextIOBase):
        def write(self, s):
            sys.__stdout__.write(s)
            buf.write(s)
            return len(s)

    with contextlib.redirect_stdout(Tee()):
        main()
    (OUT_DIR / "customer_impact_log.txt").write_text(buf.getvalue())
