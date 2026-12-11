# Chapter 1: The company and the question

## In one breath

A shop tells you your toy will arrive tomorrow, but the truck always takes two days. So the toy is "late" every time, even though the truck did nothing wrong. The shop has to either tell the truth about the truck or get a faster truck.

## The company

An online retailer selling sports, outdoor and household goods to customers in five world regions (Europe, Pacific Asia, Latin America, USA/Canada, Africa).

| | |
|---|---|
| Orders | 65,752 (180,519 order lines) |
| Period | January 2015 to January 2018 |
| Sales | about $37M |
| Delivery options at checkout | Same Day, First Class, Second Class, Standard Class |

The customer picks a delivery option when they order, and the site shows a promised number of days for it. Whether the order is "on time" is judged against that promise.

## Who is asking

**Head of customer operations.** Owns the delivery promise and hears about it when the promise is broken.

Also in the room:

| Role | Owns | Why they care |
|---|---|---|
| Commercial lead | The checkout page and delivery prices | A longer promise may lose sales; Second Class is a paid upgrade |
| Logistics manager | Carriers, warehouses, transit times | If the fix is faster transit, it lands on them |
| Finance | Cost to serve | Faster delivery and new warehouses cost money |

**The question:** "Only 41% of our orders arrive on time and in full. Why, and what do we fix first?"

## The decisions

1. **What promise to show at checkout** for each delivery option.
2. **Whether Second Class is worth its price.** Customers pay extra for it, so it has to arrive faster than Standard.
3. **Fix the promise or fix the transit.** Changing a promise is quick and cheap. Changing carriers or the warehouse network is slow and costs money. Where does each one pay off?
4. **Which orders to warn about up front, and what to watch every week** so the number doesn't slip back.

## The KPIs that decide them

| KPI | Today | What it tells the stakeholder |
|---|---|---|
| OTIF (on time and not cancelled, per order) | **41%** | The headline. Changing the promises alone reaches 80% |
| On-time rate, shipped orders | 43% | Lateness on its own, without cancellations |
| Cancellation rate | 4.3% | The only "in full" signal in this data |
| Average promise shown at checkout | 2.9 days | The cost of the fix: longer promises may lose orders |
| Sales on late orders | $20.1M (55% of sales) | How much business is exposed to a broken promise |
| Cost to serve per order (simulated freight) | $45 freight per order; margin 12.0% before freight, 3.1% after. Same Day -9.4%, First Class -1.5% | What faster delivery would cost: [chapter 6](06_cost_to_serve.md) |
| Repeat buying after a late order | 55.9% order again within 180 days, late or on time (no measurable gap) | Whether lateness costs customers: in this data, no |

## The analyst's question list

The case is worked through in this order. Status as of December 11, 2026.

| # | Question | Status | Where |
|---|---|---|---|
| 1 | Who is asking, and what do they decide? | Done | this file |
| 2 | What is in the data, and what is missing? (no carrier, freight cost or warehouse; the transit times look simulated) | Done: audit run (99.7% of lines map to a real city; lat/long is the customer's home; transit, late flag and profit look simulated); missing columns generated and labelled simulated | [`sql/01_quality_checks.sql`](../sql/01_quality_checks.sql), [data audit and plan](02_data_plan.md), [`audit.py`](../audit.py), [`data/simulated/`](../data/simulated/README.md) |
| 3 | What happened? OTIF by mode, month and market | Done | [README](../README.md#finding) |
| 4 | Why? | Done: promises are shorter than real transit; Same Day has a noon cutoff. Late orders cost no repeat business (+0.5 pts controlled, -0.3 pts same customer; a 1.5-pt drop would have shown) | [README](../README.md#how-i-ruled-out-everything-else), [customer impact](04_customer_impact.md) |
| 5 | What will happen? A late-order flag at checkout; order volume by market | To do | |
| 6 | What should we do? | Done for promises (41% → 80%, cost per OTIF point) and cost to serve (simulated freight: Same Day and First Class lose money after freight, orders under $100 too; customer-level losses don't repeat). Next: price Second Class, warehouse network | [README](../README.md#what-its-worth), [cost to serve](06_cost_to_serve.md) |
| 7 | What failed, and the repair | Partly there: a 14-feature model scores no better than two rules. Next: why a late-order model can look 98% accurate and be useless | [README](../README.md#how-i-ruled-out-everything-else) |
| 8 | How to roll it out and monitor it | Partly there: steps 1-2 now, steps 3-4 need a commercial decision; p-chart check | [README](../README.md#what-its-worth) |
| 9 | How would a startup and a big company each do this? | To do | |
| 10 | What does the stakeholder look at every week? | Partly there: Tableau dashboard pack built, not yet published | [supply-chain-tableau](https://github.com/animesh-501/supply-chain-tableau) |

## How this case is told

- The company is generic. The data is the public DataCo supply chain dataset ([source](../data/README.md)); the retailer described here is a way to frame it.
- Numbers come from the committed outputs ([`outputs/summary.csv`](../outputs/summary.csv), [`outputs/otif_by_mode.csv`](../outputs/otif_by_mode.csv)).
- Where later chapters need data the dataset doesn't have (carriers, freight cost, warehouse sites), it will be generated by a script in `data/simulated/` and labelled "simulated" on every table and chart.
