"""OTIF by market by month, checked with p-charts.

The main finding says OTIF depends on shipping mode and nothing else, and that it sat flat for
three years. This checks both claims one level down: every market, every month.

For each market-month cell (sql/04_otif_by_market_month.sql):
  * standard p-chart: is this month's OTIF outside the market's own 3-sigma limits?
    The limits widen in small months, so a 30-order month isn't judged like a 900-order one.
  * mode-mix adjusted: is it outside the limits around what that month's mode mix alone
    predicts (each order scored at its mode's company-wide OTIF)? The noise band adds up
    each mode's own variance, since First Class is 0% every time and adds no noise.
    A month that breaks these limits moved for a reason other than mode mix.
  * run rule: 8 or more months in a row on the same side of the centre line, a sign of a
    shift too small for the 3-sigma test.
A dispersion test then asks whether the month-to-month spread across all cells is bigger
than noise alone would give (sum of z squared against chi-square).

The market field turns out to rotate: most months hold one market's orders. So markets are
also compared head to head in the months where at least 4 of them overlap.

Needs the raw file in data/raw/ (see data/README.md):
    python market_month.py

Writes:
  outputs/otif_by_market_month.csv   one row per market and month, with limits, z-scores, mode mix
  outputs/otif_by_market.csv         one row per market
  outputs/otif_market_overlap.csv    head to head in the months where markets overlap
  outputs/market_month_log.txt       console output
  charts/07_otif_market_month.png    heatmap, markets x months
  charts/08_otif_market_pchart.png   p-chart per market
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
from charts import ACCENT, INK, LATE, MUTED, _save  # noqa: E402
from config import CHART_DIR, OUT_DIR, SQL_DIR  # noqa: E402

RUN_LENGTH = 8
SIGMA = 3

pd.set_option("display.width", 200)


def run_sql(orders):
    con = duckdb.connect()
    con.register("orders_df", orders)
    con.execute("CREATE TABLE orders AS SELECT * FROM orders_df")
    for stmt in data._statements(SQL_DIR / "04_otif_by_market_month.sql"):
        con.execute(stmt)
    mm = con.execute("SELECT * FROM otif_by_market_month").df()
    mk = con.execute("SELECT * FROM otif_by_market").df()
    ov = con.execute("SELECT * FROM otif_market_overlap").df()
    ov_orders = con.execute("""
        SELECT o.market, o.otif
        FROM orders o
        WHERE DATE_TRUNC('month', o.order_ts)::DATE BETWEEN
              (SELECT MIN(first_month) FROM otif_market_overlap) AND
              (SELECT MAX(last_month) FROM otif_market_overlap)""").df()
    return mm, mk, ov, ov_orders


def longest_run(z):
    """Longest stretch of consecutive months on one side of the centre line."""
    best = cur = 0
    prev = 0
    for s in np.sign(z):
        cur = cur + 1 if (s != 0 and s == prev) else (1 if s != 0 else 0)
        prev = s
        best = max(best, cur)
    return best


def dispersion(z, n_cells, n_params):
    """Sum of z squared vs chi-square: is the spread bigger than binomial noise?"""
    chi2 = float((z ** 2).sum())
    df = n_cells - n_params
    return chi2, df, chi2 / df, stats.chi2.sf(chi2, df)


def heatmap(mm, mk):
    markets = mk.market.tolist()
    grid = mm.pivot(index="market", columns="month", values="otif_rate").loc[markets]
    fig, ax = plt.subplots(figsize=(11, 3.4))
    cmap = plt.get_cmap("RdYlGn").copy()
    cmap.set_bad("white")
    im = ax.imshow(np.ma.masked_invalid(grid.values * 100), aspect="auto", cmap=cmap, vmin=25, vmax=55)
    ax.set_yticks(np.arange(-0.5, len(markets)), minor=True)
    ax.set_xticks(np.arange(-0.5, len(grid.columns)), minor=True)
    ax.grid(which="minor", color="#eaeef2", lw=0.6)
    ax.tick_params(which="minor", length=0)
    ax.set_yticks(range(len(markets)))
    ax.set_yticklabels([f"{m}  ({int(o):,} orders)" for m, o in zip(markets, mk.orders)])
    months = grid.columns
    ticks = [i for i, m in enumerate(months) if pd.Timestamp(m).month in (1, 7)]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{pd.Timestamp(months[i]):%b %Y}" for i in ticks])
    ax.grid(which="major", visible=False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    out = mm.set_index(["market", "month"])
    for i, m in enumerate(markets):
        for j, mo in enumerate(months):
            if (m, mo) in out.index and abs(out.loc[(m, mo), "z_mode_adjusted"]) > SIGMA:
                ax.text(j, i, "x", ha="center", va="center", color=INK, fontsize=9, fontweight="bold")
    cb = fig.colorbar(im, ax=ax, pad=0.01, fraction=0.03)
    cb.ax.yaxis.set_major_formatter(mtick.PercentFormatter())
    cb.outline.set_visible(False)
    ax.set_title("OTIF by market and month (blank = no orders from that market that month)")
    small = mm.nlargest(2, "otif_rate")
    ax.text(0, -0.2, "Most months hold one market's orders; markets only overlap from Aug 2016 to Jan 2017. "
            f"The two darkest cells are small months ({int(small.orders.min())} and {int(small.orders.max())} orders). "
            "x would mark a month outside its 3-sigma limits: there are none.",
            transform=ax.transAxes, color=MUTED, fontsize=9)
    _save(fig, "07_otif_market_month.png")


def pchart(mm, mk):
    markets = mk.market.tolist()
    months = pd.date_range(mm.month.min(), mm.month.max(), freq="MS")
    fig, axes = plt.subplots(len(markets), 1, figsize=(10, 1.6 * len(markets)), sharex=True, sharey=True)
    for ax, m in zip(axes, markets):
        d = mm[mm.market == m].set_index("month").reindex(months)
        ax.fill_between(d.index, d.lcl_mode_adjusted * 100, d.ucl_mode_adjusted * 100, step="mid",
                        color="#dde3ea", lw=0, label="3-sigma limits around the mode-mix expectation")
        ax.plot(d.index, d.expected_otif_mode_mix * 100, color=INK, lw=0.9, ls=":",
                label="Expected from that month's mode mix")
        ax.plot(d.index, d.otif_rate * 100, color=ACCENT, lw=1.5, marker="o", ms=2.5, label="OTIF")
        bad = d[d.z_mode_adjusted.abs() > SIGMA]
        ax.plot(bad.index, bad.otif_rate * 100, ls="none", marker="o", ms=6, mfc=LATE, mec=LATE,
                label="Outside limits")
        ax.set_ylim(20, 65)
        ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
        ax.text(0.005, 0.95, f"{m}  ({int(mk.set_index('market').loc[m, 'orders']):,} orders)",
                transform=ax.transAxes, fontsize=9.5, fontweight="bold", color=INK, va="top")
        ax.grid(axis="x", visible=False)
    handles, labels = axes[0].get_legend_handles_labels()
    keep = [i for i, lab in enumerate(labels) if lab != "Outside limits" or len(mm[mm.z_mode_adjusted.abs() > SIGMA])]
    axes[0].legend([handles[i] for i in keep], [labels[i] for i in keep], loc="lower left", ncol=3,
                   fontsize=8, bbox_to_anchor=(0, 1.02))
    fig.suptitle("Monthly OTIF p-chart by market: every month inside its limits", x=0.01, ha="left",
                 fontweight="bold", fontsize=12)
    axes[-1].text(0, -0.42, "Band is wide in months where a market had few orders. "
                  "Gaps are months with no orders from that market.",
                  transform=axes[-1].transAxes, color=MUTED, fontsize=9)
    _save(fig, "08_otif_market_pchart.png")


def company_wide(orders):
    """Company-wide monthly OTIF against plain binomial noise and against mode-mix noise."""
    rate = orders.groupby("shipping_mode").otif.mean()
    o = orders.assign(month=orders.order_ts.dt.to_period("M"),
                      p=orders.shipping_mode.map(rate))
    o["var"] = o.p * (1 - o.p)
    g = o.groupby("month").agg(orders=("otif", "size"), otif=("otif", "mean"),
                               expected=("p", "mean"), var=("var", "sum"))
    p_all = o.otif.mean()
    z_plain = (g.otif - p_all) / np.sqrt(p_all * (1 - p_all) / g.orders)
    z_mode = (g.otif - g.expected) / (np.sqrt(g["var"]) / g.orders)
    return g, z_plain, z_mode


def main():
    t = data.build()
    orders = t["orders"]
    mm, mk, ov, ov_orders = run_sql(orders)

    runs = mm.groupby("market").z_mode_adjusted.apply(longest_run).rename("longest_run_one_side")
    mk = mk.merge(runs, on="market")

    cells = len(mm)
    expected_false = cells * 2 * stats.norm.sf(SIGMA)
    print(f"\nMarket-month cells with orders: {cells} of {mm.market.nunique() * mm.month.nunique()} "
          f"({mm.market.nunique()} markets x {mm.month.nunique()} months)")
    print(f"Orders per cell: median {mm.orders.median():.0f}, min {mm.orders.min()}, max {mm.orders.max()}")
    lead = mm.loc[mm.groupby("month").orders.idxmax()]
    print(f"Months where one market has 95%+ of the orders: {(lead.market_share_of_month >= 0.95).sum()} "
          f"of {mm.month.nunique()}")
    cov = mm.pivot(index="month", columns="market", values="orders").fillna(0).astype(int)
    print("\nOrders by market and month\n", cov.to_string())

    print("\nOTIF by market (all months)\n", mk.round(4).to_string(index=False))

    out_std = mm[mm.z.abs() > SIGMA]
    out_adj = mm[mm.z_mode_adjusted.abs() > SIGMA]
    print(f"\nCells outside 3-sigma limits: {len(out_std)} on the standard p-chart, {len(out_adj)} around "
          f"the mode-mix expectation (chance alone would give about {expected_false:.2f})")
    print(f"Largest |z|: standard {mm.z.abs().max():.2f}, mode-mix adjusted {mm.z_mode_adjusted.abs().max():.2f}")
    print(f"Longest run on one side of the mode-mix expectation: {mk.longest_run_one_side.max()} months "
          f"(rule flags {RUN_LENGTH}+)")

    n_mk = mm.market.nunique()
    print("\nDispersion test (is the month-to-month spread bigger than noise?)")
    for label, z, k in [("standard p-chart, around each market's average", mm.z, n_mk),
                        ("around the mode-mix expectation", mm.z_mode_adjusted, 0)]:
        chi, df, r, pv = dispersion(z, cells, k)
        print(f"   {label}: chi2 {chi:.1f} on {df} df, ratio {r:.3f}, p = {pv:.4f}")

    g, z_plain, z_mode = company_wide(orders)
    print("\nCompany-wide by month")
    for label, z, k in [("plain binomial noise", z_plain, 1), ("mode-mix noise", z_mode, 0)]:
        chi, df, r, pv = dispersion(z, len(g), k)
        print(f"   {label}: {int((z.abs() > SIGMA).sum())} of {len(g)} months outside 3-sigma, "
              f"largest |z| {z.abs().max():.2f}, longest run {longest_run(z)}, "
              f"chi2 {chi:.1f} on {df} df, ratio {r:.3f}, p = {pv:.4f}")
    print(f"   expected OTIF from mode mix ranges {g.expected.min():.4f} to {g.expected.max():.4f}; "
          f"actual {g.otif.min():.4f} to {g.otif.max():.4f}")

    tab = pd.crosstab(ov_orders.market, ov_orders.otif)
    chi, pv, dof, _ = stats.chi2_contingency(tab)
    cramer = np.sqrt(chi / (tab.values.sum() * (min(tab.shape) - 1)))
    print(f"\nHead to head, {ov.first_month.min():%b %Y} to {ov.last_month.max():%b %Y} "
          f"(months where 4+ markets overlap)\n", ov.round({"otif_rate": 4, "expected_otif_mode_mix": 4, "z_mode_adjusted": 4}).to_string(index=False))
    print(f"   chi-square market x OTIF: chi2 {chi:.2f} on {dof} df, p = {pv:.4f}, Cramer's V {cramer:.3f}, "
          f"{tab.values.sum():,} orders")
    print(f"   OTIF spread across markets: {(ov.otif_rate.max() - ov.otif_rate.min()) * 100:.1f} points")

    mm.to_csv(OUT_DIR / "otif_by_market_month.csv", index=False)
    mk.to_csv(OUT_DIR / "otif_by_market.csv", index=False)
    ov.to_csv(OUT_DIR / "otif_market_overlap.csv", index=False)
    CHART_DIR.mkdir(exist_ok=True)
    heatmap(mm, mk)
    pchart(mm, mk)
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
    (OUT_DIR / "market_month_log.txt").write_text(buf.getvalue())
