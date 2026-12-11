"""Cost to serve: which orders, modes, markets and customers still make money once freight is paid?

Case study chapter 6 (what to do), money side. The order file's profit has no shipping inside
(audit check 3), so freight from the simulated rate card (data/simulated/shipments.csv) is taken
off on top. Freight is SIMULATED: its total (8% of gross sales) and its shape by mode, weight and
market are assumptions listed in data/simulated/README.md. Every number that uses it is labelled
simulated. Order values, profit before freight, modes, markets and customers are real.

Steps:
  1. Profit before and after freight by shipping mode, market, order size and customer segment,
     with the freight increase each group could take before its profit reaches zero.
  2. Whale curve: customers ranked from most to least profitable after freight, cumulative profit.
  3. Is the whale curve real? The file draws a profit ratio per line at random (audit sign f), so
     some customers lose money only because their lines drew low ratios. Two checks:
       a) same curve with every order at the average margin before freight, so only freight
          (mode, weight, market, order size) can make a customer lose money;
       b) split-half: for customers with 4+ orders, does profit after freight on odd-numbered
          orders predict it on even-numbered ones?
  4. What makes a customer cost more to serve: share of their orders sent Same Day / First Class,
     by average order value (average-margin version).
  5. Freight level sensitivity: freight at 50%, 100% and 150% of the simulated level.

Reads the raw file (data/raw/, the compressed copy in the repo works) and the simulated freight:
    python cost_to_serve.py

Writes:
  outputs/cost_to_serve_by_group.csv     profit before / after freight by mode, market, order size,
                                         segment, mode x market (simulated freight)
  outputs/cost_to_serve_whale.csv        whale curve at every 1% of customers: actual and
                                         average-margin version (simulated freight)
  outputs/cost_to_serve_checks.csv       split-half, customer drivers, freight sensitivity, whale facts
  outputs/cost_to_serve_log.txt          console output
  charts/10_cost_to_serve.png
"""
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import duckdb  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mtick  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

import charts  # noqa: E402,F401  (sets the shared chart style)
import data  # noqa: E402
from charts import ACCENT, INK, LATE, MUTED, ON_TIME, _save  # noqa: E402
from config import CHART_DIR, OUT_DIR, RAW_FILE, ROOT, SQL_DIR  # noqa: E402

pd.set_option("display.width", 200)

COLS = {
    "Order Id": "order_id",
    "Order Customer Id": "customer_id",
    "order date (DateOrders)": "order_ts",
    "Shipping Mode": "shipping_mode",
    "Market": "market",
    "Customer Segment": "customer_segment",
    "Order Item Quantity": "quantity",
    "Order Item Total": "item_total",
    "Order Profit Per Order": "profit_line",
    "Delivery Status": "delivery_status",
}
SHIPMENTS = ROOT / "data" / "simulated" / "shipments.csv"
MODES = ["Same Day", "First Class", "Second Class", "Standard Class"]
LENSES = {"shipping mode": "shipping_mode", "market": "market", "order size": "size_band",
          "customer segment": "customer_segment"}
FREIGHT_LEVELS = [0.5, 1.0, 1.5]
MIN_ORDERS_SPLIT = 4


def load():
    raw = pd.read_csv(RAW_FILE, encoding="latin-1", usecols=list(COLS)).rename(columns=COLS)
    raw["order_ts"] = pd.to_datetime(raw["order_ts"], format="%m/%d/%Y %H:%M")
    con = duckdb.connect()
    con.register("raw_df", raw)
    con.register("ship_df", pd.read_csv(SHIPMENTS))
    con.execute("CREATE TABLE raw_items AS SELECT * FROM raw_df")
    con.execute("CREATE TABLE shipments AS SELECT * FROM ship_df")
    for stmt in data._statements(SQL_DIR / "06_cost_to_serve.sql"):
        con.execute(stmt)
    o = con.execute("SELECT * FROM cts_orders ORDER BY order_id").df()
    c = con.execute("SELECT * FROM cts_customers ORDER BY profit_rank").df()
    n_all = con.execute("SELECT COUNT(DISTINCT order_id) FROM raw_items").fetchone()[0]
    return o, c, n_all


def summarise(g):
    ns, pb, fr = g.net_sales.sum(), g.profit_before_freight.sum(), g.freight_cost.sum()
    return pd.Series(dict(
        orders=len(g), net_sales=ns, profit_before_freight=pb, freight_cost=fr, profit_after_freight=pb - fr,
        margin_before_freight=pb / ns, freight_pct_sales=fr / ns, margin_after_freight=(pb - fr) / ns,
        freight_per_order=fr / len(g), avg_order_value=ns / len(g),
        orders_at_loss_before=(g.profit_before_freight < 0).mean(),
        orders_at_loss_after=(g.profit_after_freight < 0).mean(),
        breakeven_freight_multiple=pb / fr))


def by_group(o):
    parts = [summarise(o).to_frame().T.assign(lens="all", group="All shipped orders")]
    for lens, col in LENSES.items():
        t = o.groupby(col).apply(summarise, include_groups=False).reset_index().rename(columns={col: "group"})
        parts.append(t.assign(lens=lens))
    mm = o.groupby(["shipping_mode", "market"]).apply(summarise, include_groups=False).reset_index()
    mm["group"] = mm.shipping_mode + " / " + mm.market
    parts.append(mm.drop(columns=["shipping_mode", "market"]).assign(lens="mode x market"))
    t = pd.concat(parts, ignore_index=True)
    return t[["lens", "group"] + [c for c in t.columns if c not in ("lens", "group")]]


def whale(c, profit_col):
    """Cumulative share of total profit against share of customers, best customer first."""
    p = c[profit_col].sort_values(ascending=False).to_numpy()
    cum = np.cumsum(p) / p.sum()
    share = np.arange(1, len(p) + 1) / len(p)
    peak = int(np.argmax(cum))
    return cum, share, dict(customers=len(p), losing_customers=(p < 0).mean(), peak_customer_share=share[peak],
                            peak_profit_share=cum[peak], tail_gives_back=cum[peak] - 1,
                            top_10pct_profit_share=cum[int(0.1 * len(p)) - 1],
                            loss_from_losing_customers=-p[p < 0].sum())


def whale_table(c):
    cum_a, share, fa = whale(c, "profit_after_freight")
    cum_b, _, fb = whale(c, "profit_after_freight_avg_margin")
    pick = np.unique(np.clip(np.round(np.linspace(0, 1, 101) * len(share)).astype(int) - 1, 0, len(share) - 1))
    w = pd.DataFrame(dict(customer_share=share[pick], cum_profit_share_actual=cum_a[pick],
                          cum_profit_share_avg_margin=cum_b[pick]))
    return w, fa, fb, (share, cum_a, cum_b)


def split_half(o):
    """Odd- vs even-numbered orders of the same customer: does being unprofitable carry over?"""
    s = o.sort_values(["customer_id", "order_ts", "order_id"]).copy()
    s["half"] = s.groupby("customer_id").cumcount() % 2
    n = s.groupby("customer_id").order_id.transform("size")
    s = s[n >= MIN_ORDERS_SPLIT]
    rows = []
    for label, col in [("actual profit after freight", "profit_after_freight"),
                       ("average-margin profit after freight", "profit_after_freight_avg_margin"),
                       ("profit before freight (real)", "profit_before_freight")]:
        h = s.groupby(["customer_id", "half"]).agg(p=(col, "sum"), ns=("net_sales", "sum")).reset_index()
        h["m"] = h.p / h.ns
        w = h.pivot(index="customer_id", columns="half", values="m").dropna()
        rho, p = stats.spearmanr(w[0], w[1])
        lose = h.pivot(index="customer_id", columns="half", values="p").dropna() < 0
        rows.append(dict(check="split-half (odd vs even orders)", measure=label, customers=len(w),
                         spearman_rho=rho, p_value=p,
                         loss_both_halves=(lose[0] & lose[1]).mean(),
                         loss_both_if_independent=lose[0].mean() * lose[1].mean()))
    return pd.DataFrame(rows)


def drivers(c):
    """What makes a customer cost more to serve, with the random per-line margin taken out:
    share of their orders sent Same Day / First Class, by their average order value."""
    d = c.assign(
        fast_band=pd.cut(c.fast_mode_share, [-0.01, 0.0, 0.499, 1.0],
                         labels=["no Same Day / First", "under half Same Day / First", "half or more Same Day / First"]),
        size_band=pd.cut(c.avg_order_value, [0, 200, 500, np.inf],
                         labels=["avg order under $200", "avg order $200-499", "avg order $500+"]))
    t = d.groupby(["fast_band", "size_band"], observed=True).apply(
        lambda g: pd.Series(dict(customers=len(g), losing_customers=(g.profit_after_freight_avg_margin < 0).mean(),
                                 margin_after_freight=g.profit_after_freight_avg_margin.sum() / g.net_sales.sum())),
        include_groups=False).reset_index()
    print("\nWhat makes a customer cost more to serve (every order at the average margin, so only freight matters)")
    print(t.round(3).to_string(index=False))
    return t.rename(columns={"fast_band": "measure", "size_band": "group"}).assign(
        check="customers by fast-mode share and average order value (average-margin version)")


def freight_sensitivity(o, c):
    rows = []
    for f in FREIGHT_LEVELS:
        oo = o.assign(pa=o.profit_before_freight - f * o.freight_cost)
        cc = oo.groupby("customer_id").pa.sum()
        r = dict(check="freight level", measure=f"freight x {f:g} ({f * 8:g}% of gross sales)",
                 margin_after_freight=oo.pa.sum() / oo.net_sales.sum(),
                 losing_customers=(cc < 0).mean(), orders_at_loss=(oo.pa < 0).mean())
        for m in MODES:
            g = oo[oo.shipping_mode == m]
            r[f"margin_{m.lower().replace(' ', '_')}"] = g.pa.sum() / g.net_sales.sum()
        rows.append(r)
    t = pd.DataFrame(rows)
    print("\nFreight level sensitivity (simulated freight scaled; margin after freight)")
    print(t.drop(columns="check").round(3).to_string(index=False))
    return t


def chart(t, curve, fa, fb):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.2), gridspec_kw=dict(width_ratios=[1, 1.15]))
    m = t[t.lens == "shipping mode"].set_index("group").loc[MODES]
    y = np.arange(len(MODES))
    ax1.set_axisbelow(True)
    ax2.set_axisbelow(True)
    ax1.barh(y - 0.19, m.margin_before_freight * 100, height=0.36, color=MUTED, label="before freight (real)")
    ax1.barh(y + 0.19, m.margin_after_freight * 100, height=0.36,
             color=[LATE if v < 0 else ON_TIME for v in m.margin_after_freight], label="after freight (simulated)")
    for yi, (b, a, fr) in enumerate(zip(m.margin_before_freight, m.margin_after_freight, m.freight_per_order)):
        ax1.text(b * 100 + 0.3, yi - 0.19, f"{b:.1%}", va="center", fontsize=8.5, color=MUTED)
        ax1.text(max(a, 0) * 100 + 0.3, yi + 0.19, f"{a:+.1%}  (freight ${fr:.0f}/order)", va="center",
                 fontsize=8.5, color=INK)
    ax1.axvline(0, color=INK, lw=0.8)
    ax1.set_yticks(y, MODES)
    ax1.invert_yaxis()
    ax1.set_xlim(-11, 21)
    ax1.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax1.grid(axis="y", visible=False)
    ax1.set_xlabel("Profit as % of net sales")
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2, fontsize=8.5)
    ax1.set_title("Margin before and after freight, by shipping mode")

    share, cum_a, cum_b = curve
    ax2.plot(share * 100, cum_a * 100, color=ACCENT, lw=2, label="actual profit per order")
    ax2.plot(share * 100, cum_b * 100, color=INK, lw=1.4, ls="--",
             label="every order at the average margin (freight only)")
    ax2.axhline(100, color=MUTED, lw=0.8, ls=":")
    ax2.scatter([fa["peak_customer_share"] * 100], [fa["peak_profit_share"] * 100], color=ACCENT, zorder=3, s=18)
    ax2.annotate(f"{fa['peak_customer_share']:.0%} of customers earn {fa['peak_profit_share']:.0%} of profit;\n"
                 f"the other {1 - fa['peak_customer_share']:.0%} give back {fa['tail_gives_back']:.0%}",
                 (fa["peak_customer_share"] * 100, fa["peak_profit_share"] * 100), xytext=(40, 185),
                 fontsize=8.5, color=INK)
    ax2.annotate(f"freight alone: {fb['peak_customer_share']:.0%} earn {fb['peak_profit_share']:.0%}",
                 (fb["peak_customer_share"] * 100, fb["peak_profit_share"] * 100), xytext=(52, 150),
                 fontsize=8.5, color=INK, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax2.set_xlim(0, 100)
    ax2.set_ylim(0, max(cum_a.max(), cum_b.max()) * 100 * 1.12)
    ax2.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.set_xlabel("Customers, most profitable first")
    ax2.set_ylabel("Cumulative share of total profit")
    ax2.legend(loc="lower center", fontsize=8.5)
    ax2.set_title("Whale curve: profit after freight by customer")
    fig.suptitle("Cost to serve. Freight is simulated (8% of gross sales, rate card in data/simulated); "
                 "order values and profit before freight are real", fontsize=9, color=MUTED, x=0.01, ha="left", y=0.995)
    _save(fig, "10_cost_to_serve.png")


def main():
    o, c, n_all = load()
    avg_margin = o.profit_before_freight.sum() / o.net_sales.sum()
    o["profit_after_freight_avg_margin"] = avg_margin * o.net_sales - o.freight_cost
    c = c.merge(o.groupby("customer_id").profit_after_freight_avg_margin.sum().reset_index(), on="customer_id")

    print(f"Cost to serve on {len(o):,} shipped orders ({n_all - len(o):,} cancelled orders left out: never shipped)")
    print(f"  {c.shape[0]:,} customers; net sales ${o.net_sales.sum() / 1e6:.2f}M")
    print("  Freight is SIMULATED (data/simulated/shipments.csv); profit before freight is real")

    t = by_group(o)
    show = ["orders", "avg_order_value", "margin_before_freight", "freight_pct_sales", "margin_after_freight",
            "freight_per_order", "orders_at_loss_before", "orders_at_loss_after", "breakeven_freight_multiple"]
    for lens in ["all"] + list(LENSES) + ["mode x market"]:
        print(f"\nBy {lens}\n", t[t.lens == lens].set_index("group")[show].round(3).to_string())
    a = t[t.lens == "all"].iloc[0]
    print(f"\nAll shipped orders: profit ${a.profit_before_freight / 1e6:.2f}M ({a.margin_before_freight:.1%}) before "
          f"freight, freight ${a.freight_cost / 1e6:.2f}M ({a.freight_pct_sales:.1%} of net sales), "
          f"${a.profit_after_freight / 1e6:.2f}M ({a.margin_after_freight:.1%}) after: freight takes "
          f"{a.freight_cost / a.profit_before_freight:.0%} of profit")
    mode = t[t.lens == "shipping mode"].set_index("group")
    for m in MODES:
        r = mode.loc[m]
        cut = 1 - r.breakeven_freight_multiple
        print(f"  {m}: {r.margin_after_freight:+.1%} after freight; "
              + (f"freight would have to fall {cut:.0%} to break even" if cut > 0
                 else f"freight could rise {-cut:.0%} before it loses money"))

    w, fa, fb, curve = whale_table(c)
    print("\nWhale curve (customers, most profitable first)")
    for label, f in [("actual profit per order", fa), ("every order at the average margin", fb)]:
        print(f"  {label}: {f['losing_customers']:.1%} of customers lose money "
              f"(${f['loss_from_losing_customers'] / 1e6:.2f}M); top {f['peak_customer_share']:.1%} earn "
              f"{f['peak_profit_share']:.0%} of profit, the rest give back {f['tail_gives_back']:.0%}; "
              f"top 10% earn {f['top_10pct_profit_share']:.0%}")

    sh = split_half(o)
    print(f"\nSplit-half check, customers with {MIN_ORDERS_SPLIT}+ orders (margin on odd vs even orders)")
    print(sh.drop(columns="check").round(3).to_string(index=False))
    dr = drivers(c)
    fs = freight_sensitivity(o, c)

    whale_facts = pd.DataFrame([dict(check="whale curve", measure=k, **{"actual": fa[k], "avg_margin": fb[k]})
                                for k in fa])
    checks = pd.concat([sh, dr, fs, whale_facts], ignore_index=True)

    t.to_csv(OUT_DIR / "cost_to_serve_by_group.csv", index=False)
    w.to_csv(OUT_DIR / "cost_to_serve_whale.csv", index=False)
    checks.to_csv(OUT_DIR / "cost_to_serve_checks.csv", index=False)
    CHART_DIR.mkdir(exist_ok=True)
    chart(t, curve, fa, fb)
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
    (OUT_DIR / "cost_to_serve_log.txt").write_text(buf.getvalue())
