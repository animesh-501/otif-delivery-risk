# Chapter 2: Data audit and plan

## In one breath

Before cooking, you check the fridge. We have the eggs and the flour (every order, its promise and its real delivery time). We don't have the sugar (which truck carried it, what the trip cost, how heavy the box was). So we borrow sugar from a neighbour where we can, and where nobody has any, we use pretend sugar and put a "pretend" sticker on the jar.

Then we taste what's in the fridge. Almost every town name is a real town. The two "location" numbers turn out to be the shopper's home; the parcel goes somewhere else. And some of the food is plastic: every parcel takes 2 to 6 days with exactly the same odds everywhere in the world, which never happens in real life. So we use the data for what it can honestly show and say so when it can't.

## What the data already has

The DataCo file ([source](../data/README.md)) has one row per order line, 180,519 lines from 65,752 orders, January 2015 to January 2018.

| Area | Fields | Used in |
|---|---|---|
| Delivery | shipping mode, promised days, actual days, delivery status, order and ship timestamps | Chapters 3, 4, 6 (done) |
| Order | order id, status (incl. cancelled), quantity, price, discount, sales, profit per order | Chapter 3 (done), cost to serve (Dec 9) |
| Customer | customer id, segment, city/state/country | Repeat buying after a late order (Dec 8) |
| Place | order city, country, region, market | Network design (Dec 10) |
| Product | product id/name, category, department | Stock availability (Dec 7) |

Quality checks already in [`sql/01_quality_checks.sql`](../sql/01_quality_checks.sql): no duplicate lines, every order ships as one, no missing keys.

## What a real retailer would also have, and where it comes from

| # | Missing | Needed for | Source | Real or simulated |
|---|---|---|---|---|
| 1 | Coordinates of order cities | Network design in PuLP (Dec 10) | `geonamescache` Python package: 234,908 world cities of 500+ people with latitude/longitude (package MIT, data from GeoNames, CC BY 4.0). Match on order city + country | **Real** |
| 2 | Public holidays per country | Order-volume forecast (Dec 11) | `holidays` Python package (MIT), 501 countries and regions | **Real** |
| 3 | Freight rate per shipment | Cost to serve (Dec 9), network design (Dec 10) | Rate card: minimum charge or rate per kg by shipping mode, cheaper per kg above 20 kg, times a distance factor by market. Shape and level are stated assumptions (Brunel's rate card was checked but is mostly heavy air freight, so it doesn't fit parcels) | **Simulated** |
| 4 | Shipment weight | Freight cost (Dec 9) | Weight per unit by product, from keywords in the product name (the category labels don't fit the products, see the audit), stated as an assumption | **Simulated** |
| 5 | Carrier per order | Carrier on-time comparison (Dec 7) | 2-3 carriers per shipping mode with different on-time rates; the spread is set from the Brunel order list (3 carriers, 0.0-2.9% shipped late) | **Simulated** |
| 6 | Stock availability | "In full" in OTIF (Dec 7) | Stockout chance per product, so some orders ship short or late for stock reasons. Today the only "in full" signal is cancellation (4.3%) | **Simulated** |
| 7 | Candidate warehouse sites, fixed cost, capacity | Network design (Dec 10) | Sites are real cities (row 1). Cost and capacity are assumptions; handling cost per unit is kept in the range of Brunel's warehouse table (19 warehouses, $0.37-2.04 per unit) | **Simulated** costs on real places |
| 8 | Repeat buying after a late order | Customer impact (Dec 8) | Already in the data: customer id + order dates | **Real** (needs the raw file) |

Nothing on this list needs a file from outside except the DataCo zip itself.

## Sources checked

Checked on December 5, 2026. "Downloaded" means the file was fetched and opened, and its contents checked.

| Source | What it is | Licence | Result |
|---|---|---|---|
| [geonamescache](https://pypi.org/project/geonamescache/) 3.0.2 | City list with coordinates and population | MIT (package); GeoNames data CC BY 4.0 | Installed; 34,006 cities of 15,000+ people, 234,908 of 500+ (the audit uses the larger list). Matched coordinates are in `outputs/audit_city_coords.csv` (GeoNames, CC BY 4.0) |
| [pycountry](https://pypi.org/project/pycountry/) 26.2.16 | ISO country list with Spanish translations | LGPL 2.1 | Installed; translates the Spanish country names in the order file |
| [holidays](https://pypi.org/project/holidays/) 0.110 | Public holiday calendars | MIT | Installed; 501 countries and regions |
| [Supply Chain Logistics Problem Dataset](https://brunel.figshare.com/articles/dataset/Supply_Chain_Logistics_Problem_Dataset/7558679), Kalganova and Dzalbs, Brunel University London | One day of real (anonymised) outbound orders from an Asian network: 9,215 orders, 3 carriers, 7 plants; freight rate card with 1,540 lanes (9 carriers, air and ground, weight bands, minimum charge, rate, transit days); warehouse cost per unit and daily capacity for 19 warehouses | Licence not confirmed (reused projects cite CC BY 4.0). Cited here only as a reference range; no rows from it are used or copied | Downloaded from a public GitHub copy ([data/supply_chain.xlsx](https://github.com/arruumkiranadjie/OR-Project_SupplyChainLogisticBrunel)); 794,602 bytes, 7 sheets, matches the 776 kB figshare file |

How the Brunel data is used: as a sense check for two simulated ranges, the carrier on-time spread and the handling cost per unit. Its rate card didn't fit (1,511 of 1,540 lanes are air freight, and the rate per kg doesn't fall steadily with weight), so the rate card here is a plain assumption. Its own numbers are from another company, one day in 2013, with anonymised ports, so they are never presented as this retailer's costs. No rows from it are copied into this repo.

## Rules for the simulated data

- Generated by `data/simulated/make_simulated.py` with a fixed seed, so every run gives the same file.
- Every assumption is listed at the top of the script and in `data/simulated/README.md` (rate per kg by mode, weight per unit by product, carrier on-time rates, stockout chance, warehouse cost and capacity).
- Every table, chart and number that uses it says "simulated". Headline numbers on the profile and site come from real data only.
- Simulated columns are joined to the real orders by order id, so the real fields stay untouched.

## Audit results

Run on December 8, 2026 with [`audit.py`](../audit.py) on the raw file. Every number below is in [`outputs/audit_checks.csv`](../outputs/audit_checks.csv) and [`outputs/audit_log.txt`](../outputs/audit_log.txt).

| # | Check | Result | What it means for later chapters |
|---|---|---|---|
| 1 | Do order countries and cities match a real place list? | All 164 countries match an ISO code once the Spanish names are translated (5 needed a hand fix: Rusia, Argelia, Myanmar (Birmania), Macedonia, Suazilandia). 3,637 of 3,665 city + country pairs match a GeoNames city, covering 99.7% of order lines and of sales | Network design can use real coordinates for almost every order. The 28 misses are Spanish spellings (Brandenburgo, Zanyán), districts (North York) and letters lost in the file's encoding (Bra?ov, Gy?r); they're left out |
| 2 | What do Latitude/Longitude point to? | 99.9% fall inside the US and Puerto Rico. Median distance to the customer's own city 7 km (91% within 50 km); to the order's delivery city 6,947 km | They are the customer's home address. Network design uses the order city's coordinates from GeoNames, never these two fields |
| 3 | Profit: range, losses, shipping inside? | Profit = item total × profit ratio on every line (ratio -2.75 to 0.50). 21.2% of orders lose money; overall margin 12.0%. Margin by shipping mode 11.6-12.6% (Kruskal-Wallis p = 0.53); late orders 11.8% vs on time 12.2% | Faster, dearer delivery doesn't eat into profit, so freight isn't inside it. Cost to serve adds freight on top of this profit |
| 4 | How many customers come back? | 20,652 customers; 57.0% ordered more than once (median 3 orders, median 116 days to the next one). First look: 56.8% came back after a late first order vs 57.2% after an on-time one | Enough repeat buyers to test whether late orders cost future sales. The first look shows almost no gap; the customer-impact chapter tests it properly. Correction from [chapter 4](04_customer_impact.md): from October 2017 each order comes from a different customer and none of them orders again, so the 57.0% mixes two groups; before then 95.4% of 12,330 customers ordered again |
| 5 | Signs the file is simulated | See below | Findings show how the method works; the exact percentages describe this file only |

Signs that the file is simulated:

- **Transit is a dice roll.** Second and Standard Class take 2, 3, 4, 5 or 6 days with almost exactly 20% each (chi-square against an even spread: p = 0.99 and 0.87). Standard Class transit is the same in every market (p = 0.99, Cramér's V 0.006).
- **The late flag is a formula.** `Late_delivery_risk` equals "actual days > promised days" on 100% of shipped orders. All 2,855 cancelled orders carry 0, though 58% of them show more days than promised.
- **Customers live in two places, orders go to 164 countries.** Every customer address is in the US (62%) or Puerto Rico (38%); the order city matches the customer's city on 0.1% of lines.
- **Profit is drawn per line.** The product explains 0.1% of the variation in profit ratio; a typical product sells at 76 different profit ratios while its price never changes (all 118 products keep one price for three years).
- **Repeat buying stops on one date.** Up to September 2017 nearly every order comes from a returning customer (99% in September); from October 2017 each of the 8,403 orders comes from a different customer (8,322 of them new) and nobody orders twice. New customers dwindle from 1,668 in January 2015 to 13 in September 2017, and the mode a customer picks doesn't depend on their last one (p = 0.63). Found in [chapter 4](04_customer_impact.md).
- **Category labels don't fit the products.** A 16-gun fire safe is filed under "Fishing", a women's comfort bike under "Camping & Hiking", a running shoe under "Cardio Equipment". Anything by category needs care; the weight assumptions below go by product name.

## Simulated data built

Generated by [`data/simulated/make_simulated.py`](../data/simulated/make_simulated.py) (seed 20261207; every run writes identical files). All assumptions are at the top of the script and in [`data/simulated/README.md`](../data/simulated/README.md). Everything in this section is **simulated**.

| Column | How | Result (simulated) |
|---|---|---|
| Weight | kg per unit by product name (e.g. fire safe 120 kg, kayak 22 kg, bike 16 kg, shoes 1.1 kg) + 0.3 kg packaging | Median order 17.9 kg; 90th percentile 139 kg |
| Freight | Minimum charge or rate per kg by mode (each faster mode ~1.5x the slower one), 40% of the rate above 20 kg, times a market distance factor (USCA 1.0 to Africa 2.2); whole card scaled so freight is 8% of sales | $2.94M. Standard Class 5.7% of sales, Second 8.4%, First 12.8%, Same Day 19.0%; USCA 5.0%, Africa 11.1% |
| Carrier | 2-3 carriers per mode with a planted on-time gap (Standard: +3 / 0 / -6 points before centring; Second: +2 / -3), drawn against the real on-time flag | Measured on-time rates land within 0.13 points of the planted ones. First Class is 0% on time for every order, so its carriers can't differ |
| Stock-outs | Chance a line ships short: 1.5% fast movers, 3% medium, 6% slow (thirds by order lines) | 1.6% of lines and 4.3% of orders ship short. In full 95.7% → 91.3%; OTIF 40.8% → 39.0% |
| Warehouse sites | 3 most-ordered real cities with 300k+ people per market (15 sites: e.g. New York, Los Angeles, London, Berlin, Manila, Lagos); fixed cost $0.45-0.90M a year by market (±15% per site), handling $0.50-2.00 per unit, capacity 20-60 orders a day | Input for the network design |

The carrier column is a planted test: transit in this file doesn't depend on anything, so any carrier gap has to be put there on purpose. Measuring it back and finding the gap we planted shows the comparison works before it's pointed at real carrier data.

The headline (OTIF 41% → 80%) stays on real fields only. Simulated columns join to the orders on `order_id` and are used only where the chapter says "simulated".
