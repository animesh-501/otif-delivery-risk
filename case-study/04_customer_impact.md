# Chapter 4, part 2: Do late orders cost customers?

## In one breath

When a parcel shows up late, does the customer stop shopping with us? We watched what 12,115 customers did after each delivery. Those who got a late parcel came back just as often, just as soon, and spent just as much as those who got theirs on time. If lateness had cost us even 1.5 customers in every 100, we would have seen it.

## Why the head of customer operations asks

The promise fix in the [README](../README.md#what-its-worth) takes OTIF from 41% to 80%. Steps 1 and 2 cost nothing. Steps 3 and 4 mean longer promises at checkout, which may lose some orders. To weigh that, the business needs to know what a late order costs today. If late orders drive customers away, fixing them pays back in repeat sales. If they don't, the case for steps 3 and 4 has to rest on something else.

## How it was tested

Script: [`customer_impact.py`](../customer_impact.py). SQL: [`sql/05_customer_journey.sql`](../sql/05_customer_journey.sql), which turns order lines into one row per order with the customer's history before it and what they did after it:

- **After delivery.** A customer only knows an order is late when it arrives, so the clock starts at delivery (order time + actual days). The next order is found with an ASOF join: the first order the same customer placed after that moment.
- **Late streaks.** A gaps-and-islands pass with window functions counts how many late deliveries in a row each late order ends.
- **Outcomes.** Came back within 90 and 180 days; orders and sales in the 180 days after delivery.

Lateness here is set by the shipping mode (First Class is late every time), so a plain late vs on-time comparison could just measure who picks First Class. Each test removes one more thing that could fake or hide an effect:

1. Raw gap.
2. Mode by mode.
3. Controlled: logistic regression with mode, customer segment, order value, orders placed before, the share of earlier orders that were late, and quarter. Standard errors are clustered by customer, since one customer's orders aren't independent.
4. Same customer: each customer compared with themselves (customer fixed effects), so "some customers just buy more" drops out. Uses the 8,546 customers who had both late and on-time orders.
5. Dose: the 1st, 2nd and 3rd+ late order in a row, and 1 to 4 days late. If lateness drove customers away, more of it should do more harm.
6. Smallest detectable effect: 2.8 standard errors (80% power, 5% two-sided). This says how big an effect the "no" rules out.

## Two things found about the data first

**The repeat-buying record ends on 30 September 2017.** From October 2017 every one of the 8,403 orders comes from a different customer, and none of them orders again. Before that, 95.4% of 12,330 customers ordered more than once. The audit's 57.0% repeat rate ([chapter 2](02_data_plan.md#audit-results)) mixes the two groups. New customers also dry up over time, from 1,668 first-time buyers in January 2015 to 13 in September 2017, so the same pool keeps reordering. Only orders delivered by 4 April 2017 are judged, so the full 180 days after each one fits inside the record: **44,842 shipped orders from 12,115 customers.**

**Late orders went to the same kind of customer.** Within each mode, late and on-time orders match on orders placed before, earlier lateness, order value and segment. Every standardised difference is 0.06 or less, and 0.1 is the usual bar for "alike" ([`outputs/customer_impact_balance.csv`](../outputs/customer_impact_balance.csv)). The mode of a customer's next order doesn't depend on their last one (chi-square p = 0.63, Cramér's V 0.007). So whether a given customer's order was late is close to a coin toss, which makes this a clean test.

## Result

![Customer impact](../charts/09_customer_impact.png)

After an on-time delivery, 55.9% of customers ordered again within 180 days (34.0% within 90).

| Test | Came back within 180 days | 95% interval | p | Smallest effect it could catch |
|---|---|---|---|---|
| Raw gap | +0.0 pts | -0.9 to +1.0 | 0.93 | 1.3 pts |
| Controlled | +0.5 pts | -0.6 to +1.5 | 0.36 | 1.5 pts |
| Same customer | -0.3 pts | -1.5 to +1.0 | 0.65 | 1.8 pts |

By mode, after on-time vs late deliveries: Same Day 54.5% vs 55.4%, Second Class 55.8% vs 56.0%, Standard Class 56.1% vs 56.6%. First Class has no on-time orders; 55.1% of its customers came back.

Spending tells the same story. In the 180 days after delivery customers placed 0.82 orders worth $486 on average. A late delivery changes that by +0.011 orders and +$7 controlled (95% -$6 to +$20), and by -0.004 orders and -$1 for the same customer (95% -$16 to +$14).

**No sign that it piles up:**

| Late delivery | Change in came back within 180 days | 95% interval |
|---|---|---|
| 1st in a row | +1.0 pts | -0.3 to +2.2 |
| 2nd in a row | -0.6 pts | -2.1 to +1.0 |
| 3rd or more in a row | +0.5 pts | -1.4 to +2.4 |
| 1 day late | +0.7 pts | -0.6 to +2.0 |
| 2 days late | +0.4 pts | -1.0 to +1.8 |
| 3 days late | -1.1 pts | -3.9 to +1.7 |
| 4 days late | +0.3 pts | -2.5 to +3.1 |

Every estimate sits inside its own noise band, and none moves with more lateness. The 90-day window gives the same answer (controlled +0.2 pts, same customer -0.3 pts). Leaving First Class out gives the same controlled estimate (+0.5 pts), because the mode control already keeps First Class out of the late vs on-time comparison. All numbers are in [`outputs/customer_impact_effects.csv`](../outputs/customer_impact_effects.csv).

## What it means for the decision

- **In this data a late order costs no repeat business.** A drop of 1.5 points in the come-back rate (2.7% of the base rate) would have shown up, and none did.
- **Steps 1 and 2 still go ahead.** They cost nothing and make the promise honest.
- **Steps 3 and 4 can't be paid for out of retention.** If longer promises lose orders at checkout, nothing measured here wins them back later. That decision rests on what the data doesn't record: complaints, contact-centre load, reviews and trust in the promise.
- **For a real retailer this is the test to run before pricing lateness.** The lateness here behaves like a coin toss and the customer pool is closed, both signs of a simulated file (see [chapter 2](02_data_plan.md#audit-results)). Real customers usually react to broken promises. The method carries over: start the clock at delivery, compare within mode, compare each customer with themselves, check the dose, and report the smallest effect the data could catch.

## Limits

- Only repeat buying is measured. The file has no complaints, returns, reviews or contacts.
- Customers who bought once and never came back can't be told apart from customers who were going to leave anyway. The same-customer test only uses customers with both kinds of order.
- The record ends in September 2017, so the last six months of repeat orders are used only as follow-up.

## Reproduce

```bash
python customer_impact.py
```

Runs in under 10 seconds from the compressed raw file in `data/raw/`. Console output is in [`outputs/customer_impact_log.txt`](../outputs/customer_impact_log.txt).
