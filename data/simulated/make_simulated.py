"""Simulated columns the order file doesn't have: weight, freight cost, carrier, stock-outs, warehouse sites.

Everything here is SIMULATED. Each assumption is stated below and in data/simulated/README.md.
A fixed seed means every run writes the same files. The real order fields are never changed:
the simulated columns sit in their own files and join to the orders on order_id.

What is simulated, and how:
  weight      kg per unit by product, from keywords in the product name (table below),
              plus 0.3 kg of packaging per order
  freight     rate card: minimum charge or rate per kg, whichever is higher, by shipping mode,
              40% of the rate for each kg above 20 kg, times a zone factor by market (distance from a US
              warehouse). Faster modes cost about 1.5x the next slower one per kg.
  carrier     2-3 carriers per shipping mode with a planted on-time gap. The real transit days
              don't change; the carrier is drawn so that each carrier's on-time rate lands on its
              planted target (Bayes on the real on-time flag). Re-measuring the gap from the file
              is a check that the analysis can find an effect we know is there.
  stock-outs  each order line has a chance of shipping short, higher for slow-moving products.
              A short line makes the order miss "in full". Cancelled orders already miss it.
  warehouses  candidate sites are real cities (coordinates from GeoNames via geonamescache,
              matched in audit.py); fixed cost, handling cost per unit and capacity are assumptions.

Needs the raw file in data/raw/ and outputs/audit_city_coords.csv (run `python audit.py` first):
    python data/simulated/make_simulated.py

Writes (all in data/simulated/):
  shipments.csv          one row per order: carrier, weight, zone, freight cost, short lines, in full
  product_weights.csv    kg per unit per product
  rate_card.csv          the freight rate card
  carriers.csv           carriers, share of each mode, planted and measured on-time rate
  warehouses.csv         candidate warehouse sites
  summary.csv            headline checks of the simulated data
  log.txt                console output
"""
import contextlib
import io
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from config import OUT_DIR, RAW_FILE  # noqa: E402

HERE = Path(__file__).resolve().parent
SEED = 20261207

# ---------------------------------------------------------------- assumptions
# Shipping kg per unit (product + its box), by keywords in the product name, first match wins.
# The file's category labels don't fit the products (a gun safe sits under "Fishing", a bike under
# "Camping & Hiking"), so weight goes by product name. Products no rule matches get 1.0 kg.
KG_RULES = [
    (r"gun fire safe", 120), (r"elliptical", 90), (r"stiga|table", 60), (r"total gym", 30),
    (r"lawn mower", 30), (r"dumbbell", 25), (r"kayak", 22), (r"bike rack", 15),
    (r"bike|comfort bi$|hybr$", 16), (r"push cart", 8), (r"heater", 5), (r"air mattress", 4),
    (r"travel cover", 4), (r"industrial consumer electronics", 3), (r"dog supplies", 3),
    (r"laptop", 2.8), (r"rip deck", 2), (r"stand bag|duffle|backpack|carry all", 2),
    (r"porcelain crafts", 1.5), (r"life vest", 1.2), (r"cooler bag", 1.0),
    (r"putter grip", 0.1), (r"putter|wedge|rescue|xl hybrid|rtx cb", 1.0),
    (r"glove", 0.1), (r"towel", 0.3), (r"shoe brush|beverage holder", 0.2),
    (r"camera|gopro", 0.4), (r"watch|tracker|trac$|monitor|rangefinder|gps", 0.3), (r"hammock straps", 0.5),
    (r"golf balls|pro v1|e6 straight|match ball", 0.5), (r"first aid", 0.6), (r"toys", 0.6),
    (r"slide", 0.6), (r"shoe|cleat|boot|runni|running s|sho$|hiking b|hik$|training s", 1.1),
    (r"polo|shirt|tee|dress|shorts|jammer|sweater|suit|sock|deutschland|bl$|match soc|mask", 0.3),
    (r"dvd|cds|music|books|video games", 0.2),
]
PACKAGING_KG = 0.3              # per order

# Rate card shape, delivery inside the US ("zone 1"): minimum charge and rate per kg by mode.
# Each faster service costs about 1.5x the one below it. The whole card is then scaled by one
# factor so that freight comes to FREIGHT_SHARE_OF_SALES across all orders (the level is an
# assumption too; the shape decides who costs more to serve).
RATE_CARD_SHAPE = {             # mode: (minimum charge, $ per kg up to 20 kg)
    "Standard Class": (7.50, 1.40),
    "Second Class":   (11.00, 2.10),
    "First Class":    (16.50, 3.15),
    "Same Day":       (25.00, 4.75),
}
FREIGHT_SHARE_OF_SALES = 0.08
HEAVY_KG, HEAVY_DISCOUNT = 20, 0.40     # each kg above 20 kg costs 40% of the normal rate (bulky items
                                        # go as freight, cheaper per kg than parcels)
ZONE_FACTOR = {                         # by market: distance from a US warehouse
    "USCA": 1.0, "LATAM": 1.5, "Europe": 1.8, "Pacific Asia": 2.0, "Africa": 2.2,
}

# Carriers per mode: (name, share of the mode's orders, planted on-time gap in points vs the mode)
# Gaps are centred so the mode's on-time rate doesn't change. First Class is 0% on time for
# every order, so its carriers can't differ on time.
CARRIERS = {
    "Standard Class": [("Carrier A", 0.50, +3.0), ("Carrier B", 0.35, 0.0), ("Carrier C", 0.15, -6.0)],
    "Second Class":   [("Carrier A", 0.60, +2.0), ("Carrier B", 0.40, -3.0)],
    "First Class":    [("Carrier A", 0.70, 0.0), ("Carrier B", 0.30, 0.0)],
    "Same Day":       [("Local courier", 1.00, 0.0)],
}

# Chance an order line ships short, by how often the product sells (thirds by order lines)
STOCKOUT_CHANCE = {"fast": 0.015, "medium": 0.03, "slow": 0.06}

# Candidate warehouse sites: per market, the 3 most-ordered real cities with 300k+ people
SITES_PER_MARKET, SITE_MIN_POP = 3, 300_000
FIXED_COST_PER_YEAR = {          # $ per year to run a small e-commerce site, by market
    "USCA": 900_000, "Europe": 850_000, "LATAM": 550_000, "Pacific Asia": 600_000, "Africa": 450_000,
}
FIXED_COST_SPREAD = 0.15         # +/- lognormal spread per site
HANDLING_PER_UNIT = (0.50, 2.00) # $ per unit picked and packed, uniform range
CAPACITY_ORDERS_PER_DAY = (20, 60)
# --------------------------------------------------------------------------------

COLS = {
    "Order Id": "order_id", "Order Item Id": "order_item_id", "Product Card Id": "product_id",
    "Category Name": "category", "Product Name": "product_name", "Order Item Quantity": "quantity", "Sales": "sales",
    "Shipping Mode": "shipping_mode", "Days for shipment (scheduled)": "promised_days",
    "Days for shipping (real)": "actual_days", "Delivery Status": "delivery_status", "Market": "market",
}


def weights(lines):
    prod = lines.groupby("product_id").agg(product_name=("product_name", "first"), category=("category", "first"),
                                           lines=("order_item_id", "size")).reset_index().sort_values("product_id")

    def kg(name):
        n = name.lower().strip()
        return next((w for pat, w in KG_RULES if re.search(pat, n)), None)

    prod["kg_per_unit"] = prod.product_name.map(kg)
    missing = prod[prod.kg_per_unit.isna()]
    if len(missing):
        print("Products no weight rule matched (1.0 kg used):", "; ".join(missing.product_name))
    prod["kg_per_unit"] = prod.kg_per_unit.fillna(1.0)
    return prod


def freight(card, mode, kg, market):
    minimum, per_kg = card[mode]
    variable = per_kg * np.minimum(kg, HEAVY_KG) + per_kg * HEAVY_DISCOUNT * np.maximum(kg - HEAVY_KG, 0)
    return np.maximum(minimum, variable) * market.map(ZONE_FACTOR).values


def assign_carriers(orders, rng):
    out = pd.Series(index=orders.index, dtype=object)
    rows = []
    for mode, carriers in CARRIERS.items():
        m = orders.shipping_mode == mode
        r_mode = orders.loc[m, "on_time"].mean()
        names = [c[0] for c in carriers]
        share = np.array([c[1] for c in carriers])
        gap = np.array([c[2] for c in carriers]) / 100
        gap = gap - (share * gap).sum()                      # centre so the mode rate is unchanged
        r_c = np.clip(r_mode + gap, 0, 1)
        if r_mode in (0, 1):
            p_on = p_late = share
        else:
            p_on = share * r_c / r_mode                        # P(carrier | on time)
            p_late = share * (1 - r_c) / (1 - r_mode)          # P(carrier | late)
        for flag, p in [(True, p_on), (False, p_late)]:
            idx = orders.index[m & (orders.on_time == flag)]
            out.loc[idx] = rng.choice(names, size=len(idx), p=p / p.sum())
        for n, s, t in zip(names, share, r_c):
            rows.append({"shipping_mode": mode, "carrier": n, "share_planted": s, "on_time_planted": t})
    return out, pd.DataFrame(rows)


def stockouts(lines, rng):
    lines_per_product = lines.groupby("product_id").size()
    speed = pd.qcut(lines_per_product.rank(method="first"), 3, labels=["slow", "medium", "fast"])
    chance = lines.product_id.map(speed).map(STOCKOUT_CHANCE).astype(float)
    short = rng.random(len(lines)) < chance.values
    short &= lines.delivery_status.ne("Shipping canceled").values
    return short, speed


def warehouses(rng):
    coords = pd.read_csv(OUT_DIR / "audit_city_coords.csv")
    raw_market = pd.read_csv(RAW_FILE, encoding="latin-1", usecols=["Order City", "Order Country", "Market"]) \
        .rename(columns={"Order City": "order_city", "Order Country": "order_country", "Market": "market"})
    city_market = raw_market.groupby(["order_city", "order_country"]).market.agg(lambda s: s.mode().iloc[0]).reset_index()
    c = coords.merge(city_market, on=["order_city", "order_country"])
    c = c[c.population >= SITE_MIN_POP].sort_values("lines", ascending=False)
    sites = c.groupby("market").head(SITES_PER_MARKET).sort_values(["market", "lines"], ascending=[True, False])
    sites = sites[["market", "order_city", "order_country", "matched_name", "city_lat", "city_lon", "population", "lines"]] \
        .rename(columns={"lines": "order_lines_to_city"}).reset_index(drop=True)
    n = len(sites)
    sites["fixed_cost_per_year"] = (sites.market.map(FIXED_COST_PER_YEAR) *
                                    rng.lognormal(0, FIXED_COST_SPREAD, n)).round(-3)
    sites["handling_cost_per_unit"] = rng.uniform(*HANDLING_PER_UNIT, n).round(2)
    sites["capacity_orders_per_day"] = rng.integers(CAPACITY_ORDERS_PER_DAY[0], CAPACITY_ORDERS_PER_DAY[1] + 1, n)
    sites.insert(0, "site_id", [f"WH{i + 1:02d}" for i in range(n)])
    return sites


def main():
    rng = np.random.default_rng(SEED)
    lines = pd.read_csv(RAW_FILE, encoding="latin-1", usecols=list(COLS)).rename(columns=COLS) \
        .sort_values("order_item_id").reset_index(drop=True)
    print(f"SIMULATED DATA (seed {SEED}) on {len(lines):,} real order lines, {lines.order_id.nunique():,} orders\n")

    # weight
    prod = weights(lines)
    lines = lines.merge(prod[["product_id", "kg_per_unit"]], on="product_id", how="left")
    lines["kg"] = lines.quantity * lines.kg_per_unit

    # stock-outs
    lines["short"], speed = stockouts(lines, rng)
    prod["speed"] = prod.product_id.map(speed)

    orders = lines.groupby("order_id").agg(
        shipping_mode=("shipping_mode", "first"), market=("market", "first"),
        promised_days=("promised_days", "first"), actual_days=("actual_days", "first"),
        cancelled=("delivery_status", lambda s: (s == "Shipping canceled").any()),
        lines=("order_item_id", "size"), units=("quantity", "sum"), sales=("sales", "sum"),
        weight_kg=("kg", "sum"), short_lines=("short", "sum")).reset_index().sort_values("order_id").reset_index(drop=True)
    orders["weight_kg"] = (orders.weight_kg + PACKAGING_KG).round(2)
    orders["on_time"] = orders.actual_days <= orders.promised_days

    # freight
    orders["zone_factor"] = orders.market.map(ZONE_FACTOR)

    def price_all(card):
        cost = pd.Series(0.0, index=orders.index)
        for mode in card:
            m = orders.shipping_mode == mode
            cost[m] = freight(card, mode, orders.loc[m, "weight_kg"].values, orders.loc[m, "market"])
        return cost

    scale = FREIGHT_SHARE_OF_SALES * orders.sales.sum() / price_all(RATE_CARD_SHAPE).sum()
    rate_card = {m: (round(a * scale, 2), round(b * scale, 4)) for m, (a, b) in RATE_CARD_SHAPE.items()}
    print(f"Rate card scaled by {scale:.3f} to reach freight = {FREIGHT_SHARE_OF_SALES:.0%} of sales")
    orders["freight_cost"] = price_all(rate_card).round(2)

    # carriers
    orders["carrier"], carriers = assign_carriers(orders, rng)

    # in full, simulated
    orders["in_full_sim"] = ~orders.cancelled & (orders.short_lines == 0)
    orders["otif_sim"] = orders.on_time & orders.in_full_sim

    sites = warehouses(rng)

    # ---- checks
    print("Weight per order (kg): median {:.1f}, 90th pct {:.1f}, max {:.0f}".format(
        orders.weight_kg.median(), orders.weight_kg.quantile(.9), orders.weight_kg.max()))
    fr = orders.groupby("shipping_mode").agg(orders=("order_id", "size"), avg_freight=("freight_cost", "mean"),
                                             freight=("freight_cost", "sum"), sales=("sales", "sum"))
    fr["freight_pct_sales"] = fr.freight / fr.sales
    print("\nFreight by shipping mode (simulated)\n", fr.round(3).to_string())
    print(f"  all orders: ${orders.freight_cost.sum() / 1e6:.2f}M = {orders.freight_cost.sum() / orders.sales.sum():.1%} of sales")
    fm = orders.groupby("market").apply(lambda g: g.freight_cost.sum() / g.sales.sum(), include_groups=False)
    print("  freight % of sales by market:", ", ".join(f"{k} {v:.1%}" for k, v in fm.items()))

    meas = orders.groupby(["shipping_mode", "carrier"]).agg(orders=("order_id", "size"),
                                                            on_time_measured=("on_time", "mean")).reset_index()
    meas["share_measured"] = meas.orders / meas.groupby("shipping_mode").orders.transform("sum")
    carriers = carriers.merge(meas, on=["shipping_mode", "carrier"])
    carriers["gap_error_pts"] = (carriers.on_time_measured - carriers.on_time_planted) * 100
    print("\nCarriers: planted vs measured on-time rate\n", carriers.round(4).to_string(index=False))

    otif_real = (orders.on_time & ~orders.cancelled).mean()
    print(f"\nStock-outs: {lines.short.mean():.2%} of lines ship short; "
          f"{(orders.short_lines > 0).mean():.2%} of orders have a short line")
    print(f"  in full: real {1 - orders.cancelled.mean():.1%} -> with simulated stock-outs {orders.in_full_sim.mean():.1%}")
    print(f"  OTIF: real {otif_real:.1%} -> with simulated stock-outs {orders.otif_sim.mean():.1%}")
    print(f"\nWarehouse candidate sites: {len(sites)} real cities in {sites.market.nunique()} markets")
    print(sites[["site_id", "market", "matched_name", "order_country", "population", "fixed_cost_per_year",
                 "handling_cost_per_unit", "capacity_orders_per_day"]].to_string(index=False))

    summary = pd.Series({
        "seed": SEED,
        "orders": len(orders),
        "weight_kg_median": orders.weight_kg.median(),
        "rate_card_scale": scale,
        "freight_total": orders.freight_cost.sum(),
        "freight_pct_sales": orders.freight_cost.sum() / orders.sales.sum(),
        "lines_short_share": lines.short.mean(),
        "orders_short_share": (orders.short_lines > 0).mean(),
        "otif_real": otif_real,
        "otif_with_simulated_stockouts": orders.otif_sim.mean(),
        "max_carrier_gap_error_pts": carriers.gap_error_pts.abs().max(),
        "warehouse_sites": len(sites),
    })

    # ---- write
    orders[["order_id", "carrier", "weight_kg", "zone_factor", "freight_cost", "short_lines", "in_full_sim"]] \
        .to_csv(HERE / "shipments.csv", index=False)
    prod[["product_id", "product_name", "category", "lines", "speed", "kg_per_unit"]].to_csv(HERE / "product_weights.csv", index=False)
    rc = pd.DataFrame([{"shipping_mode": m, "minimum_charge": a, "rate_per_kg_to_20kg": b,
                        "rate_per_kg_above_20kg": round(b * HEAVY_DISCOUNT, 4)} for m, (a, b) in rate_card.items()])
    rc = rc.merge(pd.DataFrame(ZONE_FACTOR.items(), columns=["market", "zone_factor"]), how="cross")
    rc.to_csv(HERE / "rate_card.csv", index=False)
    carriers.to_csv(HERE / "carriers.csv", index=False)
    sites.to_csv(HERE / "warehouses.csv", index=False)
    summary.to_csv(HERE / "summary.csv", header=["value"])


if __name__ == "__main__":
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        main()
    text = buf.getvalue()
    print(text, end="")
    (HERE / "log.txt").write_text(text)
