# OTIF Root-Cause Analysis: Delivery Promises vs. Actual Transit

**Only 41% of orders arrive on time and in full. Why?** This project tests every likely suspect behind late deliveries across 65,752 orders: region, market, product, customer, timing, order size, and shipping mode. It then works out what fixing the real cause would be worth.

![Project summary chart](assets/social-preview.png)

`SQL (DuckDB)` `Python` `pandas` `SciPy` `statsmodels` `scikit-learn` `LightGBM` `matplotlib`

## Case map

The project is written up as a company case: an online retailer whose head of customer operations asks why only 41% of orders arrive on time and in full, and what to fix first ([chapter 1](case-study/01_company_and_question.md)).

| # | Chapter | Status | Result so far |
|---|---|---|---|
| 1 | Company and question | Done | Head of customer operations: what promise to show, is Second Class worth its price, fix promises or transit |
| 2 | Data audit | Done | [Audit](case-study/02_data_plan.md#audit-results): 99.7% of order lines map to a real city; lat/long is the customer's home; transit, late flag and profit look simulated. Weight, freight, carriers, stock-outs and warehouse sites generated and labelled simulated |
| 3 | What happened | Done | OTIF 41%, flat for 37 months; First Class 0% |
| 4 | Why | Done | Promises shorter than actual transit; Same Day has a noon cutoff. [Late orders cost no repeat business](case-study/04_customer_impact.md) here: 55.9% come back either way; a 1.5-pt drop would have shown |
| 5 | What will happen | To do | |
| 6 | What to do | Done | New promises take OTIF from 41% to 80%; each point after 58% costs ~1.25 hours of promise. [Cost to serve](case-study/06_cost_to_serve.md) (simulated freight): Same Day -9.4% and First Class -1.5% margin after freight; orders under $100 lose money |
| 7 | What failed | Partly there | A 14-feature model is no better than two rules |
| 8 | Rollout and monitoring | Partly there | Steps 1-2 now, 3-4 need a commercial call; monthly p-chart |
| 9 | Startup vs big company | To do | |
| 10 | Dashboard and summary | Partly there | Tableau pack built, not yet published |

---

## Finding

**Late deliveries are almost entirely a promise-setting problem.** Transit times barely vary by anything except shipping mode, and each mode's promise is set shorter than the network actually delivers.

![Transit vs promise](charts/02_transit_vs_promise.png)

| Shipping mode | Share of orders | Promise | Actual transit | OTIF |
|---|---|---|---|---|
| First Class | 15% | 1 day | always 2 days | **0%** |
| Second Class | 19% | 2 days | 2–6 days, evenly spread | **19%** |
| Standard Class | 60% | 4 days | 2–6 days, evenly spread | **58%** |
| Same Day | 5% | 0 days | same day before 12:00, next day after | **49%** |
| **All orders** | | | | **41%** |

**Three findings a planner can act on:**
1. **First Class can never be on time.** Every one of its 10,079 orders took exactly 2 days against a 1-day promise.
2. **Second Class ships no faster than Standard.** Both have the same 2–6 day transit, averaging 4.0 days. Customers paying for the faster service get the same speed as Standard.
3. **Same Day has an unstated noon cutoff.** Orders placed before 12:00 were on time 100% of the time; orders after 12:00 were late 100% of the time.

---

## What it's worth

Holding transit exactly as it is and only changing the promises:

![Promise scenarios](charts/04_promise_scenarios.png)

| Change (cumulative) | OTIF | Avg. days promised |
|---|---|---|
| Today | 41% | 2.9 |
| 1. First Class: promise 2 days | 55% | 3.1 |
| 2. Same Day: state the 12:00 cutoff | 58% | 3.1 |
| 3. Standard: promise 5 days | 69% | 3.7 |
| 4. Second Class: promise 5 days, like Standard | **80%** | 4.3 |
| Ceiling: promise the slowest observed transit | 96% | 5.1 |

The ceiling is 96%, not 100%, because 4.3% of orders were cancelled and count as not in full.

**Recommendation**
- **Do steps 1 and 2 now.** Promising First Class at 2 days is honest, since it already takes 2 days every time. Stating the Same Day cutoff costs nothing for morning orders. Together they take OTIF from 41% to 58% with no operational change.
- **Steps 3 and 4 need a commercial decision.** Longer promises can cost conversions. The alternative is fixing transit itself: Standard and Second Class both swing 2–6 days, and that variability is what makes any tight promise unreliable.
- **Review Second Class pricing either way.** As the data stands, it's a paid upgrade with no speed difference.

### What each extra point of OTIF costs

The four steps are one path. To check whether a better mix of promises exists, I scored every allowed combination and kept the ones that give the most OTIF for a given average promise ([`promise_frontier.py`](promise_frontier.py)). Two business rules apply: no promise gets shorter than today's, and a faster tier never promises longer than a slower one. That leaves 194 of 2,744 combinations.

![OTIF vs days promised](charts/06_promise_frontier.png)

- **The two quick wins are about 5x better value than anything else.** Stating the Same Day cutoff and promising First Class 2 days buy 17 OTIF points for 0.18 extra days of average promise, about 95 points per day.
- **After that, every point costs the same.** Each extra point of OTIF costs about 0.05 days (roughly 1.25 hours) of average promise, or about 19 points per day, whether you lengthen Second Class or Standard. Both have the same flat 2–6 day transit, so no mix of promises does better.
- **The four steps above are on the frontier.** No allowed combination reaches 80% OTIF with a shorter average promise than step 4 (4.3 days).

Cheapest promises for each OTIF target, with both quick wins in place:

| OTIF target | Second Class | Standard Class | OTIF reached | Avg. days promised | vs. today |
|---|---|---|---|---|---|
| 60% | 3 days | 4 days | 62% | 3.3 | +0.37 |
| 70% | 3 days | 5 days | 73% | 3.9 | +0.97 |
| 80% | 5 days | 5 days | 80% | 4.3 | +1.36 |
| 90% | 5 days | 6 days | 92% | 4.9 | +1.96 |
| 95% | 6 days | 6 days | 96% | 5.1 | +2.15 |

Past 58%, OTIF can only be bought with longer promises at a fixed rate of about 1.25 hours of promise per point. Getting it cheaper means narrowing the 2–6 day transit spread, which is a carrier and network question.

### Do late orders cost repeat business?

If late orders drove customers away, fixing them would pay back in repeat sales. I followed 44,842 shipped orders from 12,115 customers and checked who ordered again in the 180 days after delivery ([`customer_impact.py`](customer_impact.py), [`sql/05_customer_journey.sql`](sql/05_customer_journey.sql); full write-up in [chapter 4](case-study/04_customer_impact.md)).

![Customer impact](charts/09_customer_impact.png)

- **Customers come back at the same rate.** 55.9% ordered again within 180 days of an on-time delivery. A late delivery changes that by +0.5 points with controls for mode, segment, order value and history (95% interval -0.6 to +1.5), and by -0.3 points when each customer is compared with themselves (-1.5 to +1.0). Orders and spend in the next 180 days don't move either.
- **No dose effect.** A 2nd or 3rd late order in a row, or 3-4 days late, makes no difference.
- **A 1.5-point drop would have shown.** That's the smallest effect this sample could catch (80% power).

So steps 3 and 4 can't be paid for out of retention; they rest on complaints and trust, which this data doesn't record. The lateness here behaves like a coin toss (late and on-time orders went to the same kind of customer), and repeat buying stops on one date: from October 2017 each order comes from a different customer and none of them orders again.

---

### What each order costs to serve

Freight takes most of the profit, so the promise decision also needs a price tag. The order file has no shipping cost, so freight comes from the simulated rate card in [`data/simulated/`](data/simulated/README.md) (8% of gross sales); order values and profit before freight are real ([`cost_to_serve.py`](cost_to_serve.py), [`sql/06_cost_to_serve.sql`](sql/06_cost_to_serve.sql); full write-up in [chapter 6](case-study/06_cost_to_serve.md)).

![Cost to serve](charts/10_cost_to_serve.png)

| Mode (simulated freight) | Freight per order | Margin before freight | Margin after freight | Freight change to break even |
|---|---|---|---|---|
| Same Day | $103 | 11.7% | **-9.4%** | must fall 45% |
| First Class | $72 | 12.7% | **-1.5%** | must fall 11% |
| Second Class | $47 | 11.7% | +2.3% | can rise 25% |
| Standard Class | $32 | 12.0% | +5.7% | can rise 90% |
| **All shipped orders** | $45 | 12.0% | **3.1%** | can rise 35% |

- **Freight takes 74% of the profit** ($3.81M before, $0.99M after). Same Day and First Class are 21% of orders and lose $230K between them.
- **Orders under $100 lose money** (-7.6%): they pay the minimum charge on a $50 average order.
- **The whale curve is mostly noise here.** The top 64% of customers earn 288% of profit, but with every order at the average margin the curve flattens to 122%. A customer's freight-driven margin on odd-numbered orders says nothing about their even-numbered ones (Spearman -0.01). Act on order rules (Same Day pricing, a minimum order value) and leave customer lists until the split-half check holds.
- **The mode ranking holds at half and 1.5x the simulated freight.** Same Day is the first to lose money at every level.

---

## How I ruled out everything else

**1. Statistical tests within each shipping mode.** If region or product drove lateness, the late rate would differ across them within the same mode. I ran a chi-square test for every factor in every mode where lateness varies (27 tests, Bonferroni-corrected):

![What drives lateness](charts/03_what_drives_lateness.png)

Only shipping mode and the Same Day order time are significant. In Standard Class, the largest mode, every other factor has Cramér's V of 0.03 or below. The biggest gap between groups is 10 points across small product categories, which isn't statistically significant.

**2. A model check.** I trained on 2015–2016 orders and tested on 2017 onward:

| Approach | Test AUC |
|---|---|
| Lookup: late rate per shipping mode | 0.743 |
| **Two rules: shipping mode + Same Day noon cutoff** | **0.774** |
| LightGBM with all 14 order-time features | 0.772 |
| LightGBM with the same features, minus shipping mode | 0.510 (coin flip) |

A 14-feature model can't beat two rules. Once shipping mode is removed, nothing left predicts lateness. Only information available when the order is placed was used; actual transit days, delivery status and ship date are outcomes, so they were excluded.

**3. Over time.** OTIF sat flat at about 40% every month for three years, so the problem is structural:

![OTIF trend](charts/05_otif_trend.png)

On a p-chart, none of the 37 months falls outside its 3-sigma limits (largest swing 2.0 sigma, longest run on one side of the average 3 months).

**4. By market, month by month.** I ran OTIF for every market and month in SQL ([`sql/04_otif_by_market_month.sql`](sql/04_otif_by_market_month.sql)) and put each cell on a p-chart with two sets of limits: the market's own average, and what that month's mix of shipping modes alone would predict ([`market_month.py`](market_month.py)).

![OTIF by market and month](charts/07_otif_market_month.png)

The market field rotates. In 28 of 37 months a single market has 95% or more of the orders: LATAM from January to May 2015, then Europe, Pacific Asia, USCA, and so on. That leaves 61 market-month cells with orders out of 185. A market's average is mostly a stretch of calendar time, so I checked it two ways:

- **Every cell against its limits.** None of the 61 market-months is outside its 3-sigma limits on either chart (chance alone would give about 0.2). The largest swing is 2.5 sigma on the standard chart and 2.4 sigma against the mode-mix line. No market runs 8 months on one side of its mode-mix line; the longest run is 7.
- **Head to head where markets overlap.** From August 2016 to January 2017 four or five markets ship in the same months. Across 10,501 orders their OTIF spans 40.4% to 42.5%, and each market is within 0.4 sigma of what its mode mix predicts (chi-square p = 0.72, Cramér's V 0.014).

![OTIF p-chart by market](charts/08_otif_market_pchart.png)

The monthly swings are smaller than random noise would give. Around the mode-mix expectation, the sum of squared z-scores is 42 against 61 expected (company-wide: 17 against 37; the chance of a spread this small is 3% and 0.2%). Real order streams usually vary more than this; it fits with the simulated-looking transit times noted under Limits.

---

## Definitions

- **On time:** actual transit days ≤ promised days.
- **In full:** order not cancelled. The data has no shipped-versus-ordered quantities, so cancellation is the only in-full signal available.
- **OTIF:** on time and in full, measured per order. All lines in an order share the same mode and transit (checked in SQL), so order level is the right grain.
- The source's own `Late_delivery_risk` flag is set to 0 for every cancelled order, even ones that shipped late. Lateness is recomputed from the day counts instead ([`sql/01_quality_checks.sql`](sql/01_quality_checks.sql)).

## Limits

- **The transit times look simulated.** They're perfectly uniform from 2 to 6 days, with identical distributions across 5 markets and 23 regions. Real networks are messier. Treat the specific percentages as a worked example; the method (test the suspects, check the promise against the distribution) is what carries over.
- The market field rotates over time: most months hold one market's orders, and markets only overlap from August 2016 to January 2017. Market comparisons outside that window are also comparisons between different months.
- No carrier, warehouse or route fields exist in the data, so carrier performance can't be tested directly. The carrier, freight, weight, stock-out and warehouse columns in [`data/simulated/`](data/simulated/README.md) are generated from stated assumptions; anything built on them is labelled simulated.
- The scenarios assume demand doesn't change when promises do. In reality longer promises may lose some orders.
- Cost to serve uses simulated freight (level, per-kg rates and market distance factors are assumptions) and counts freight only; the file has no delivery charge paid by the customer.
- Customer impact is measured as repeat buying only (no complaints, returns or reviews in the file), on orders delivered by April 2017, since the repeat-buying record ends in September 2017.

---

## Reproduce

```bash
pip install -r requirements.txt
# the raw orders ship compressed in data/raw/ (see data/README.md)
python run_all.py
```

Takes under 10 seconds; every number and chart above comes from this run. The full console output is in [`outputs/run_log.txt`](outputs/run_log.txt).

The promise cost curve runs from the committed outputs, so it works without the raw data:

```bash
python promise_frontier.py
```

Its console output, including a check that it reproduces the scenario table, is in [`outputs/promise_frontier_log.txt`](outputs/promise_frontier_log.txt).

The market-by-month check needs the raw file:

```bash
python market_month.py
```

Its console output is in [`outputs/market_month_log.txt`](outputs/market_month_log.txt).

The data audit and the simulated columns need the raw file:

```bash
python audit.py                          # places, lat/long, profit, repeat customers, signs of simulation
python data/simulated/make_simulated.py  # weight, freight, carrier, stock-outs, warehouse sites (seeded)
```

Console output in [`outputs/audit_log.txt`](outputs/audit_log.txt) and [`data/simulated/log.txt`](data/simulated/log.txt).

The customer-impact test needs the raw file:

```bash
python customer_impact.py
```

Its console output is in [`outputs/customer_impact_log.txt`](outputs/customer_impact_log.txt).

Cost to serve needs the raw file and the simulated freight:

```bash
python cost_to_serve.py
```

Its console output is in [`outputs/cost_to_serve_log.txt`](outputs/cost_to_serve_log.txt).

```
sql/
  01_quality_checks.sql    duplicates, consistency within orders, late-flag audit
  02_orders.sql            order lines -> one row per order with on-time / in-full / OTIF
  03_otif_kpis.sql         OTIF by mode, by month, transit distribution vs promise
  04_otif_by_market_month.sql  OTIF by market and month with p-chart limits; head to head where markets overlap
  05_customer_journey.sql  one row per order: customer history before, next order after delivery (ASOF join), late streaks
  06_cost_to_serve.sql     one row per shipped order and per customer: profit before and after freight, whale-curve rank
src/
  data.py                  loads the CSV into DuckDB, runs the SQL
  drivers.py               chi-square tests per factor and mode; model vs lookup check
  promise.py               OTIF under alternative promises
  charts.py
promise_frontier.py        every allowed promise combination scored; efficient frontier and targets
market_month.py            p-chart checks by market and month, run rule, dispersion test, head to head
audit.py                   data audit: city match, lat/long, profit, repeat customers, signs of simulation
customer_impact.py         do customers buy less after a late order: by mode, controlled, same customer, dose
cost_to_serve.py           profit after simulated freight by mode, market, order size; whale curve; split-half and freight-level checks
data/simulated/
  make_simulated.py        seeded generator; shipments.csv, rate_card.csv, carriers.csv, warehouses.csv (all simulated)
outputs/
  summary.csv              headline numbers
  otif_by_mode.csv  otif_by_month.csv  transit_vs_promise.csv
  driver_tests.csv         every test: spread, Cramér's V, raw and corrected p-values
  model_check.csv          AUC and log loss for each approach
  promise_scenarios.csv    on_time_by_promise.csv
  promise_frontier.csv     promise_frontier_steps.csv    promise_frontier_targets.csv
  otif_by_market_month.csv otif_by_market.csv            otif_market_overlap.csv
  audit_checks.csv         audit_country_match.csv       audit_city_coords.csv   audit_customers.csv
  customer_impact_effects.csv  customer_impact_by_mode.csv   customer_impact_balance.csv  customer_impact_window.csv
  cost_to_serve_by_group.csv   cost_to_serve_whale.csv       cost_to_serve_checks.csv
```
