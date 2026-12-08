# Simulated data

**Everything in this folder is simulated.** The DataCo file has no weight, freight cost, carrier, stock level or warehouse fields, so these are generated on top of the real orders for the cost-to-serve and network-design chapters. Any table, chart or number built from them is labelled "simulated". Headline results stay on real fields.

```bash
python audit.py                          # writes outputs/audit_city_coords.csv, used for warehouse sites
python data/simulated/make_simulated.py  # needs data/raw/DataCoSupplyChainDataset.csv
```

Seed 20261207. Every run writes identical files. The console output is in [`log.txt`](log.txt).

## Files

| File | One row per | Columns |
|---|---|---|
| `shipments.csv` | order (65,752) | order_id, carrier, weight_kg, zone_factor, freight_cost, short_lines, in_full_sim |
| `product_weights.csv` | product (118) | product_id, product_name, category, lines, speed (fast / medium / slow seller), kg_per_unit |
| `rate_card.csv` | shipping mode × market | minimum_charge, rate_per_kg_to_20kg, rate_per_kg_above_20kg, zone_factor |
| `carriers.csv` | shipping mode × carrier | share and on-time rate, planted and measured |
| `warehouses.csv` | candidate site (15) | market, city, real coordinates and population (GeoNames), fixed_cost_per_year, handling_cost_per_unit, capacity_orders_per_day |
| `summary.csv` | check | headline numbers of the simulated data |

Join to the real orders on `order_id`. The real order fields are never changed.

## Assumptions

| Item | Assumption |
|---|---|
| Weight | Shipping kg per unit by keywords in the product name (fire safe 120, elliptical 90, table tennis table 60, lawn mower 30, kayak 22, bike 16, laptop 2.8, shoes 1.1, apparel 0.3, golf glove 0.1, ...); unmatched products 1.0. Plus 0.3 kg packaging per order. The file's category labels don't fit the products, so they aren't used |
| Rate card shape | Minimum charge / rate per kg up to 20 kg before scaling: Standard $7.50 / $1.40, Second $11.00 / $2.10, First $16.50 / $3.15, Same Day $25.00 / $4.75 (each ~1.5x the slower one). Each kg above 20 kg at 40% of the rate (bulky items go as freight) |
| Rate card level | Whole card scaled by one factor (0.498) so freight comes to 8% of sales across all orders |
| Distance factor | By market, from a US warehouse: USCA 1.0, LATAM 1.5, Europe 1.8, Pacific Asia 2.0, Africa 2.2 |
| Carriers | Standard: A 50% / B 35% / C 15% with planted on-time gaps +3 / 0 / -6 points; Second: A 60% / B 40%, +2 / -3; First: A 70% / B 30%, no gap possible (0% on time); Same Day: one local courier. Gaps are centred so each mode's real on-time rate is unchanged, then each order's carrier is drawn given its real on-time flag |
| Stock-outs | Chance a line ships short: 1.5% for the fastest-selling third of products, 3% middle, 6% slowest. Cancelled orders excluded (they already miss "in full") |
| Warehouse sites | Per market, the 3 most-ordered order cities with 300,000+ people (coordinates from GeoNames, matched in `audit.py`) |
| Warehouse cost | Fixed cost a year: USCA $900k, Europe $850k, Pacific Asia $600k, LATAM $550k, Africa $450k, each ±15% (lognormal). Handling $0.50-2.00 per unit, uniform; the range sits inside the 19 warehouses of the Brunel *Supply Chain Logistics Problem* dataset ($0.37-2.04) |
| Warehouse capacity | 20-60 orders a day per site, uniform (the business averages about 60 orders a day) |

## What the simulated data gives (from `log.txt`)

- Median order 17.9 kg. Freight $2.94M (8.0% of sales): Standard 5.7%, Second 8.4%, First 12.8%, Same Day 19.0% of sales; USCA 5.0%, Africa 11.1%.
- Carrier on-time rates measured back from the file land within 0.13 points of the planted rates.
- 4.3% of orders ship short: in full 95.7% → 91.3%, OTIF 40.8% → 39.0%.
