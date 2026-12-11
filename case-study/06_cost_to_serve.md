# Chapter 6, part 2: What does each order cost to serve?

**Freight in this chapter is simulated.** The order file has no shipping cost, so freight comes from the rate card in [`data/simulated/`](../data/simulated/README.md), set to 8% of gross sales. Order values, profit before freight, shipping modes, markets and customers are real. Every table and chart below that uses freight says so.

## In one breath

Selling a toy makes the shop a little money, and sending it costs some of that money back. Sending it by the fast truck costs so much that the shop loses money on the toy. Tiny orders lose money too, because even a small box costs a minimum to send. Some customers seem to lose the shop money, but next time the same customer usually doesn't, so it's the kind of order that matters more than who placed it.

## Why it's asked

[Chapter 4](04_customer_impact.md) found that late orders cost no repeat business here, so the delivery decision comes down to money. Finance and the commercial lead want to know three things before they touch delivery prices:

1. Which shipping options still make money once freight is paid?
2. Are there markets or order sizes that lose money?
3. Is there a group of customers that costs more to serve than they bring in, and should they be treated differently?

## How it was worked out

Script: [`cost_to_serve.py`](../cost_to_serve.py). SQL: [`sql/06_cost_to_serve.sql`](../sql/06_cost_to_serve.sql).

- **One row per shipped order:** net sales (after discount), profit before freight (from the file), simulated freight (joined on order id), and profit after freight. The 2,855 cancelled orders never shipped, so they are left out. That leaves 62,897 orders from 20,261 customers and $31.6M of net sales.
- **Why freight goes on top.** The file's profit doesn't include shipping. The [data audit](02_data_plan.md#audit-results) showed margin is the same across shipping modes (11.6-12.6%, p = 0.53). If shipping were inside it, the faster and dearer modes would earn less.
- **Break-even freight.** For each group, how far freight could rise (or would have to fall) before its profit reaches zero.
- **Whale curve.** Customers are ranked from most to least profitable after freight, with cumulative profit plotted against the share of customers. The peak shows how much profit the good customers make before the loss-makers give some back.
- **Is the whale curve real?** The audit found that the file draws each line's profit ratio at random (product explains 0.1% of it). A customer can look unprofitable just because their lines drew low ratios. Two checks:
  - **Freight-only version:** the same curve with every order at the average margin before freight (12.0%). Only freight (mode, weight, market, order size) can then make a customer lose money.
  - **Split-half:** for the 8,036 customers with 4+ orders, compare the margin on their odd-numbered orders with their even-numbered ones. If being costly to serve is a trait of the customer, the two halves should agree.
- **Freight level.** Everything is re-run at 50% and 150% of the simulated freight, because the 8% level is an assumption.

## Result

![Cost to serve](../charts/10_cost_to_serve.png)

**Freight takes 74% of the profit.** Profit before freight is $3.81M (12.0% of net sales). Simulated freight is $2.82M (8.9% of net sales; the 8% was set against gross sales before discount). That leaves $0.99M, a 3.1% margin.

### By shipping mode (simulated freight)

| Mode | Orders | Freight per order | Margin before freight | Margin after freight | Profit after freight | Orders at a loss | Freight change to break even |
|---|---|---|---|---|---|---|---|
| Same Day | 3,407 | $103 | 11.7% | **-9.4%** | -$158K | 51% | must fall 45% |
| First Class | 9,602 | $72 | 12.7% | **-1.5%** | -$73K | 39% | must fall 11% |
| Second Class | 12,256 | $47 | 11.7% | +2.3% | +$143K | 33% | can rise 25% |
| Standard Class | 37,632 | $32 | 12.0% | +5.7% | +$1.08M | 28% | can rise 90% |

Same Day and First Class are 21% of orders and lose $230K between them. Standard Class makes $1.08M of the $0.99M total. Before freight, 21% of orders lose money in every mode, because the profit ratio is drawn at random per line. After freight the share runs from 28% (Standard) to 51% (Same Day).

### By market and order size (simulated freight)

| Market | Margin after freight | | Order size | Orders | Margin after freight |
|---|---|---|---|---|---|
| USCA | +6.8% | | under $100 | 5,284 | **-7.6%** |
| LATAM | +3.9% | | $100-199 | 7,198 | +3.5% |
| Europe | +3.0% | | $200-399 | 15,053 | +4.7% |
| Pacific Asia | +1.0% | | $400-799 | 23,495 | +3.3% |
| Africa | -0.2% | | $800+ | 11,867 | +2.6% |

- **Market:** the gap follows the distance factor in the rate card (USCA 1.0 to Africa 2.2), so it is an assumption played back. Pacific Asia also has smaller orders ($424 vs $526-538 elsewhere). The market field also rotates over time (see the README Limits), so a market here is also a stretch of calendar time.
- **Order size:** orders under $100 average $50 and pay $9.56 of freight (19% of sales), mostly the minimum charge. They lose $20K. At the large end, $800+ orders carry heavier products, so freight per dollar creeps up again (9.5%).
- **Customer segment** makes no difference (Consumer, Corporate and Home Office all at 3.0-3.2%).

The mode-by-market table is in [`outputs/cost_to_serve_by_group.csv`](../outputs/cost_to_serve_by_group.csv). The worst cell is Same Day to Africa at -19.4%. Same Day inside USCA comes close to breaking even (-1.0%), and First Class in USCA makes +2.9%.

### Whale curve (simulated freight)

| | Actual profit per order | Every order at the average margin (freight only) |
|---|---|---|
| Customers losing money | 36.0% | 24.4% |
| What they lose | $1.86M | $0.22M |
| Peak of the curve | top 64% of customers earn 288% of profit | top 76% earn 122% |
| Top 10% of customers | 127% of profit | 45% of profit |

The actual curve looks like a textbook whale: two thirds of customers earn nearly three times the final profit, and the rest give back almost two thirds of it. Most of that shape comes from the random profit ratio. With every order at the average margin, the losing customers' loss falls from $1.86M to $0.22M.

**A costly customer this time is not a costly customer next time.** For customers with 4+ orders, margin on odd-numbered orders vs even-numbered orders:

| Measure | Spearman correlation | Lose money in both halves | Expected by chance |
|---|---|---|---|
| Actual profit after freight | 0.13 | 14.3% | 12.1% |
| Freight-only profit after freight | -0.01 (p = 0.36) | 4.4% | 4.7% |
| Profit before freight (real) | 0.14 | 6.2% | 4.8% |

Freight-driven loss doesn't carry over from one half of a customer's orders to the other at all. The mode of a customer's next order doesn't depend on their last one ([chapter 4](04_customer_impact.md): chi-square p = 0.63), so the same customer sends one order Same Day and the next Standard. A list of "unprofitable customers" drawn from this data would mostly name different people next quarter.

### What makes a customer cost more to serve (freight-only version, simulated)

| Share of a customer's orders sent Same Day / First Class | Avg order under $200 | $200-499 | $500+ |
|---|---|---|---|
| none | 60% lose money (3,016 customers) | 3% (4,874) | 6% (3,252) |
| under half | 8% (26) | 20% (2,228) | 23% (3,404) |
| half or more | **78%** (824) | 24% (1,485) | 48% (1,152) |

Small orders and fast modes are what make a customer costly, and the two together are the worst: 78% of customers who mostly buy small and fast lose money. Large orders sent fast also lose money about half the time, because large orders are heavy.

### Freight level (simulated)

| Freight level | Margin after freight | Same Day | First Class | Second Class | Standard | Customers losing money |
|---|---|---|---|---|---|---|
| 50% (4% of gross sales) | 7.6% | +1.1% | +5.6% | +7.0% | +8.8% | 27.9% |
| **100% (8%, as simulated)** | **3.1%** | **-9.4%** | **-1.5%** | **+2.3%** | **+5.7%** | **36.0%** |
| 150% (12%) | -1.3% | -20.0% | -8.6% | -2.4% | +2.5% | 44.3% |

The ranking of modes holds at every level, and Same Day is the first to lose money. It only breaks even if freight is about half the simulated level.

## What it means for the decisions

- **Same Day needs a delivery charge or a higher price.** At the simulated rate card it loses 9.4 cents on every dollar of sales. Freight would have to fall 45% to break even. Ask the commercial lead what Same Day customers pay for delivery today, because the file doesn't record it.
- **First Class is close to break-even and late every time.** Promising 2 days (step 1 in the README) fixes the promise. Its price should then cover its $72 average freight.
- **Second Class makes money, but only 2.3%.** It costs $15 more per order to ship than Standard and arrives no faster ([finding](../README.md#finding)). Whether its delivery charge covers that gap is the open question from chapter 1 (decision 2). The next step prices it.
- **Set a minimum order value or a small-order delivery charge.** Orders under $100 lose money in every mode, at this rate card. This rule fits on the checkout page.
- **Act on order rules (mode pricing, minimum order, a Same Day surcharge by market).** Customer-level profitability here changes from one order to the next, so a customer list would mostly flag different people each quarter. In a real business, where customers keep their habits, run the split-half check first. Act on a customer list only if the halves agree.

## Limits

- **Freight is simulated.** Its level (8% of gross sales), its shape (minimum charge, per-kg rates, about 1.5x per faster mode) and its market distance factors are assumptions listed in [`data/simulated/README.md`](../data/simulated/README.md). The ranking of modes holds from 4% to 12% of gross sales. The market ranking is the distance factor played back.
- The file has no delivery charge paid by the customer, so a fast mode's revenue may already include a fee that isn't visible here. With that column, the same script gives the true net.
- Only freight is counted. Picking, packing, returns and customer service cost are not in the data.
- The profit ratio is drawn at random per line in this file, so customer-level results lean on the freight-only version.

## Reproduce

```bash
python cost_to_serve.py
```

Runs in under 5 seconds from the compressed raw file in `data/raw/` and `data/simulated/shipments.csv`, and gives identical files on every run. Console output is in [`outputs/cost_to_serve_log.txt`](../outputs/cost_to_serve_log.txt).
