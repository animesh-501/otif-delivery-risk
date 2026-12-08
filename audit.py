"""Chapter 2 data audit: can the order file be trusted for the next chapters?

Five checks, each tied to a later chapter:
  1. Places: do the order cities and countries match a real city list (geonamescache)?
     Needed for network design, which works from distances.
  2. Latitude/Longitude: what do the two coordinate fields point to?
  3. Profit: range, losses, and whether shipping cost is already inside it.
     Needed before cost to serve adds a freight cost on top.
  4. Customers: how many order more than once, and how far apart.
     Needed for the "do customers buy less after a late order" chapter.
  5. Signs the file is simulated: transit, late flag, customer addresses, prices.
     These set how far any finding can be pushed.

Needs the raw file in data/raw/ (see data/README.md) and `pip install geonamescache pycountry`:
    python audit.py

Writes:
  outputs/audit_checks.csv          one row per check: what was tested, the number, what it means
  outputs/audit_country_match.csv   order lines and sales per order country, with match result
  outputs/audit_city_coords.csv     one row per order city matched to a real coordinate
  outputs/audit_customers.csv       orders per customer, bucketed
  outputs/audit_log.txt             console output
"""
import contextlib
import gettext
import io
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import geonamescache  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pycountry  # noqa: E402
from scipy import stats  # noqa: E402

from config import OUT_DIR, RAW_FILE  # noqa: E402

COLS = {
    "Order Id": "order_id",
    "Order Item Id": "order_item_id",
    "Order Customer Id": "customer_id",
    "order date (DateOrders)": "order_ts",
    "Shipping Mode": "shipping_mode",
    "Days for shipment (scheduled)": "promised_days",
    "Days for shipping (real)": "actual_days",
    "Delivery Status": "delivery_status",
    "Late_delivery_risk": "late_flag",
    "Market": "market",
    "Order City": "order_city",
    "Order State": "order_state",
    "Order Country": "order_country",
    "Customer City": "customer_city",
    "Customer State": "customer_state",
    "Customer Country": "customer_country",
    "Latitude": "lat",
    "Longitude": "lon",
    "Product Card Id": "product_id",
    "Product Price": "product_price",
    "Order Item Product Price": "item_price",
    "Order Item Quantity": "quantity",
    "Sales": "sales",
    "Order Item Total": "item_total",
    "Order Item Profit Ratio": "profit_ratio",
    "Order Profit Per Order": "profit_line",
    "Benefit per order": "benefit",
}

# Order countries whose Spanish spelling isn't the ISO name pycountry translates.
# Filled from the unmatched list the first run printed.
COUNTRY_FIXES = {"Rusia": "RU", "Argelia": "DZ", "Myanmar (Birmania)": "MM", "Macedonia": "MK", "Suazilandia": "SZ"}

# Customer Country is written in Spanish too
CUSTOMER_COUNTRY = {"EE. UU.": "US", "Puerto Rico": "PR"}


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def country_lookup():
    """Normalised country name (English or Spanish, official or common) -> ISO alpha-2."""
    es = gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=["es"])
    out = {}
    for c in pycountry.countries:
        for name in {c.name, getattr(c, "common_name", c.name), getattr(c, "official_name", c.name)}:
            out[norm(name)] = c.alpha_2
            out[norm(es.gettext(name))] = c.alpha_2
            # "Corea, República de" -> "República de Corea" and "Corea"
            if "," in es.gettext(name):
                a, b = [p.strip() for p in es.gettext(name).split(",", 1)]
                out[norm(f"{b} {a}")] = c.alpha_2
                out.setdefault(norm(a), c.alpha_2)
    out.update({norm(k): v for k, v in COUNTRY_FIXES.items()})
    return out


def city_index():
    """(country, normalised name or alternate name) -> most populous matching city."""
    gc = geonamescache.GeonamesCache(min_city_population=500)
    idx = {}
    for c in sorted(gc.get_cities().values(), key=lambda c: c["population"]):
        names = [c["name"]] + [a for a in c["alternatenames"] if a.isascii() or a.isalpha()]
        for n in names:
            idx[(c["countrycode"], norm(n))] = c  # most populous wins (sorted ascending)
    return idx


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(a))


def load():
    df = pd.read_csv(RAW_FILE, encoding="latin-1", usecols=list(COLS)).rename(columns=COLS)
    df["order_ts"] = pd.to_datetime(df["order_ts"], format="%m/%d/%Y %H:%M")
    return df


def check_places(df, checks):
    countries = country_lookup()
    df["cc"] = df.order_country.map(lambda s: countries.get(norm(s)))
    by_country = (df.groupby(["order_country", "cc"], dropna=False)
                    .agg(lines=("order_item_id", "size"), sales=("sales", "sum"))
                    .reset_index().sort_values("lines", ascending=False))
    unmatched = by_country[by_country.cc.isna()]
    print(f"Order countries: {len(by_country)} | matched to ISO code: {by_country.cc.notna().sum()}")
    if len(unmatched):
        print("  not matched:", ", ".join(unmatched.order_country.astype(str)))

    idx = city_index()
    pairs = df.groupby(["order_city", "order_country", "cc"], dropna=False).agg(
        lines=("order_item_id", "size"), orders=("order_id", "nunique"), sales=("sales", "sum")).reset_index()

    def match(r):
        if pd.isna(r.cc):
            return None
        return idx.get((r.cc, norm(r.order_city)))

    m = pairs.apply(match, axis=1)
    pairs["city_lat"] = [c["latitude"] if c else np.nan for c in m]
    pairs["city_lon"] = [c["longitude"] if c else np.nan for c in m]
    pairs["matched_name"] = [c["name"] if c else None for c in m]
    pairs["population"] = [c["population"] if c else np.nan for c in m]
    pairs["matched"] = pairs.city_lat.notna()

    n_pairs, n_match = len(pairs), int(pairs.matched.sum())
    line_share = pairs.loc[pairs.matched, "lines"].sum() / pairs.lines.sum()
    sales_share = pairs.loc[pairs.matched, "sales"].sum() / pairs.sales.sum()
    print(f"Order city + country pairs: {n_pairs:,} | matched to a real city: {n_match:,} "
          f"({n_match / n_pairs:.1%}) | share of order lines: {line_share:.1%} | of sales: {sales_share:.1%}")
    top_miss = pairs[~pairs.matched].sort_values("lines", ascending=False).head(15)
    print("  biggest unmatched:", "; ".join(f"{r.order_city} ({r.order_country}) {r.lines}"
                                            for r in top_miss.itertuples()))

    by_country["city_match_share_lines"] = by_country.apply(
        lambda r: pairs[(pairs.order_country == r.order_country) & pairs.matched].lines.sum() / r.lines, axis=1)
    by_country.to_csv(OUT_DIR / "audit_country_match.csv", index=False)
    pairs[pairs.matched].drop(columns="matched").sort_values("lines", ascending=False).to_csv(
        OUT_DIR / "audit_city_coords.csv", index=False)

    checks += [
        ("1 Places", "Order countries matched to an ISO country code",
         f"{by_country.cc.notna().sum()} of {len(by_country)}",
         "Country names are written in Spanish; a translated ISO list matches them"),
        ("1 Places", "Order city + country pairs matched to a real city (GeoNames, population 500+)",
         f"{n_match:,} of {n_pairs:,} ({n_match / n_pairs:.0%}); {line_share:.1%} of lines, {sales_share:.1%} of sales",
         "Unmatched cities get dropped from network design or placed at the country's largest matched city"),
    ]
    return pairs


def check_latlon(df, pairs, checks):
    cust = df.drop_duplicates("customer_id")
    in_us_box = cust.lat.between(17, 72) & cust.lon.between(-170, -64)
    print(f"\nLatitude/Longitude: {cust[['lat', 'lon']].drop_duplicates().shape[0]:,} distinct points over "
          f"{len(cust):,} customers | inside a US/Puerto Rico box: {in_us_box.mean():.1%}")

    # distance to the customer's own city vs to the order's city
    idx = city_index()
    cust_cc = cust.customer_country.map(CUSTOMER_COUNTRY)
    cmatch = [idx.get((cc, norm(city))) if isinstance(cc, str) else None
              for cc, city in zip(cust_cc, cust.customer_city)]
    clat = np.array([c["latitude"] if c else np.nan for c in cmatch])
    clon = np.array([c["longitude"] if c else np.nan for c in cmatch])
    d_cust = haversine_km(cust.lat.values, cust.lon.values, clat, clon)
    d_cust = d_cust[~np.isnan(d_cust)]

    lines = df.merge(pairs[["order_city", "order_country", "city_lat", "city_lon"]],
                     on=["order_city", "order_country"], how="left").dropna(subset=["city_lat"])
    d_order = haversine_km(lines.lat.values, lines.lon.values, lines.city_lat.values, lines.city_lon.values)
    print(f"  distance to the customer's city: median {np.median(d_cust):,.0f} km, within 50 km {np.mean(d_cust < 50):.1%} "
          f"({len(d_cust):,} customers matched)")
    print(f"  distance to the order's city:    median {np.median(d_order):,.0f} km, within 50 km {np.mean(d_order < 50):.1%}")
    same_city = (df.customer_city == df.order_city).mean()
    print(f"  order lines where order city = customer city: {same_city:.1%}")

    checks += [
        ("2 Lat/Long", "Coordinates inside the US / Puerto Rico", f"{in_us_box.mean():.1%} of customers", ""),
        ("2 Lat/Long", "Median distance from the point to the customer's city",
         f"{np.median(d_cust):,.0f} km ({np.mean(d_cust < 50):.0%} within 50 km)", ""),
        ("2 Lat/Long", "Median distance from the point to the order's delivery city",
         f"{np.median(d_order):,.0f} km ({np.mean(d_order < 50):.0%} within 50 km)",
         "Network design uses the order city's coordinates from GeoNames, never these fields"),
    ]


def check_profit(df, checks):
    same = np.isclose(df.profit_line, df.benefit).mean()
    # the ratio is stored to 2 decimals, so allow half a point of the item total
    ratio_check = (np.abs(df.profit_line - df.item_total * df.profit_ratio) <= 0.006 * df.item_total.abs()).mean()
    neg_lines = (df.profit_line < 0).mean()
    orders = df.groupby("order_id").agg(profit=("profit_line", "sum"), sales=("item_total", "sum"),
                                        mode=("shipping_mode", "first"), late=("late_flag", "first"))
    neg_orders = (orders.profit < 0).mean()
    margin = orders.profit.sum() / orders.sales.sum()
    print(f"\nProfit: per line ${df.profit_line.min():,.0f} to ${df.profit_line.max():,.0f}; "
          f"profit ratio {df.profit_ratio.min():.2f} to {df.profit_ratio.max():.2f}")
    print(f"  'Order Profit Per Order' = 'Benefit per order' on {same:.1%} of lines; "
          f"= item total x profit ratio on {ratio_check:.1%}")
    print(f"  lines at a loss {neg_lines:.1%} | orders at a loss {neg_orders:.1%} | overall margin {margin:.1%}")

    by_mode = orders.groupby("mode").apply(lambda g: g.profit.sum() / g.sales.sum(), include_groups=False)
    print("  margin by shipping mode:", ", ".join(f"{k} {v:.1%}" for k, v in by_mode.items()))
    by_late = orders.groupby("late").apply(lambda g: g.profit.sum() / g.sales.sum(), include_groups=False)
    print("  margin on-time vs late:", ", ".join(f"{'late' if k else 'on time'} {v:.1%}" for k, v in by_late.items()))
    # if shipping cost were inside profit, faster (dearer) modes would earn less per $ of sales
    kw = stats.kruskal(*[g.profit_ratio.values for _, g in df.groupby("shipping_mode")])
    print(f"  profit ratio by mode, Kruskal-Wallis p = {kw.pvalue:.2f}")

    spread = by_mode.max() - by_mode.min()
    checks += [
        ("3 Profit", "Profit fields agree (per line = benefit = item total x ratio)",
         f"{same:.1%} / {ratio_check:.1%} of lines", "Profit is a ratio applied to the item total"),
        ("3 Profit", "Orders at a loss", f"{neg_orders:.1%} (lines {neg_lines:.1%}); margin {margin:.1%}", ""),
        ("3 Profit", "Margin spread across shipping modes",
         f"{spread * 100:.1f} pts (Kruskal-Wallis p = {kw.pvalue:.2f})",
         "Faster modes don't earn less, so no shipping cost is inside profit; cost to serve adds freight on top"),
    ]
    return by_mode


def check_customers(df, checks):
    o = df.groupby("order_id").agg(customer_id=("customer_id", "first"), ts=("order_ts", "min"),
                                   late=("late_flag", "first"), status=("delivery_status", "first"))
    per_cust = o.groupby("customer_id").size()
    buckets = pd.cut(per_cust, [0, 1, 2, 4, 9, 10_000], labels=["1", "2", "3-4", "5-9", "10+"])
    table = buckets.value_counts().sort_index().rename("customers").to_frame()
    table["share"] = table.customers / table.customers.sum()
    table.to_csv(OUT_DIR / "audit_customers.csv", index_label="orders_per_customer")
    repeat = (per_cust > 1).mean()

    o = o.sort_values(["customer_id", "ts"])
    o["next_ts"] = o.groupby("customer_id").ts.shift(-1)
    gap = (o.next_ts - o.ts).dt.days.dropna()
    first = o.groupby("customer_id").head(1)
    first_late_repeat = first[first.late == 1].next_ts.notna().mean()
    first_ok_repeat = first[first.late == 0].next_ts.notna().mean()
    print(f"\nCustomers: {len(per_cust):,} | orders {len(o):,} | with 2+ orders {repeat:.1%} | "
          f"median orders {per_cust.median():.0f}, max {per_cust.max()}")
    print(f"  days to next order: median {gap.median():.0f}, 90th pct {gap.quantile(.9):.0f}")
    print(f"  came back after a late first order {first_late_repeat:.1%} vs on-time first order {first_ok_repeat:.1%} "
          "(first look; the customer-impact chapter does this properly)")
    print(f"  customer countries: {df.drop_duplicates('customer_id').customer_country.value_counts().to_dict()}")
    checks += [
        ("4 Customers", "Customers with 2+ orders",
         f"{repeat:.1%} of {len(per_cust):,} customers (median gap {gap.median():.0f} days)",
         "Enough repeat buyers for the customer-impact chapter"),
    ]


def check_simulation_signs(df, checks):
    o = df.drop_duplicates("order_id")
    rows = []
    # a) late flag is just actual > promised (cancelled orders always carry 0)
    shipped = o[o.delivery_status != "Shipping canceled"]
    flag_rule = ((shipped.actual_days > shipped.promised_days).astype(int) == shipped.late_flag).mean()
    canc = o[o.delivery_status == "Shipping canceled"]
    rows.append(("Late flag = actual days > promised days",
                 f"{flag_rule:.2%} of shipped orders; all {len(canc):,} cancelled orders flagged 0, "
                 f"though {(canc.actual_days > canc.promised_days).mean():.0%} of them show actual > promised"))
    # b) transit evenly spread 2-6 days in Second and Standard
    for mode in ["Second Class", "Standard Class"]:
        t = o.loc[o.shipping_mode == mode, "actual_days"]
        counts = t.value_counts().reindex(range(2, 7), fill_value=0)
        p = stats.chisquare(counts).pvalue
        rows.append((f"{mode}: transit 2-6 days, flat (chi-square vs uniform)",
                     f"{t.between(2, 6).mean():.1%} in 2-6; shares {', '.join(f'{v / len(t):.1%}' for v in counts)}; p = {p:.2f}"))
    # c) transit the same in every market (Standard Class)
    s = o[o.shipping_mode == "Standard Class"]
    ct = pd.crosstab(s.market, s.actual_days)
    chi = stats.chi2_contingency(ct)
    v = np.sqrt(chi.statistic / (ct.values.sum() * (min(ct.shape) - 1)))
    rows.append(("Standard Class transit by market (chi-square)", f"p = {chi.pvalue:.2f}, Cramér's V = {v:.3f}"))
    # d) customers all in the US/PR while orders go worldwide
    cust_c = df.customer_country.value_counts(normalize=True)
    rows.append(("Customer addresses vs order destinations",
                 f"customers in {df.customer_country.nunique()} countries ({', '.join(f'{k} {v:.0%}' for k, v in cust_c.items())}); "
                 f"orders go to {df.order_country.nunique()} countries"))
    # e) one price per product for 3 years
    price_var = df.groupby("product_id").item_price.nunique()
    rows.append(("Prices per product over 3 years", f"{(price_var == 1).mean():.0%} of {len(price_var)} products have one price"))
    # f) profit ratio drawn per line: how much of it does the product explain?
    eta2 = df.groupby("product_id").profit_ratio.transform("mean").var() / df.profit_ratio.var()
    same_prod_lines = df.groupby("product_id").profit_ratio.nunique()
    rows.append(("Profit ratio explained by product (eta squared)",
                 f"{eta2:.3f}; a typical product has {same_prod_lines.median():.0f} different profit ratios"))
    # g) product range
    rows.append(("Products sold", f"{df.product_id.nunique()} products"))

    print("\nSigns the file is simulated")
    for k, val in rows:
        print(f"  {k}: {val}")
    checks += [("5 Simulated?", k, val, "") for k, val in rows]


def main():
    OUT_DIR.mkdir(exist_ok=True)
    df = load()
    print(f"Order lines {len(df):,} | orders {df.order_id.nunique():,} | customers {df.customer_id.nunique():,}\n")
    checks = []
    pairs = check_places(df, checks)
    check_latlon(df, pairs, checks)
    check_profit(df, checks)
    check_customers(df, checks)
    check_simulation_signs(df, checks)
    pd.DataFrame(checks, columns=["area", "check", "result", "what_it_means"]).to_csv(
        OUT_DIR / "audit_checks.csv", index=False)


if __name__ == "__main__":
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main()
    text = buf.getvalue()
    print(text, end="")
    (OUT_DIR / "audit_log.txt").write_text(text)
