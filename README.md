# Crypto Tax Reconciliation Toolkit

A small Python toolkit for reconciling US Form 1099-DA style broker reports against exchange and crypto tax software transaction exports. It flags missing cost basis, proceeds and quantity mismatches, and disposals that appear on one side but not the other, then produces a summary a reviewer can act on.

This is an independent open source project built on general, publicly documented concepts: the fields a Form 1099-DA reports and the standard idea of matching two exports of the same activity. It uses synthetic sample data only, with invented names and amounts. It is not related to, derived from, or a copy of any employer or client system, workflow or internal logic.

> This tool helps you find discrepancies between two data sources. It is not tax advice and it does not prepare a tax return. Review every flagged item with a qualified tax professional.

## Why this exists

From tax year 2025, brokers report digital asset disposals on Form 1099-DA. In practice the broker view is incomplete:

- Cost basis is often missing or marked as not reported, especially for assets transferred in from another wallet or exchange.
- Proceeds on the form can differ from the exchange export because of fees, rounding, or timing.
- A disposal can appear in the tax software export but not on any 1099-DA, or the other way around.
- Quantities drift when swaps, staking rewards or transfers were recorded differently on each side.

A reviewer needs those cases grouped by type, with the numbers side by side, before anyone touches the return. That grouping is what this toolkit does.

## How it works

```mermaid
flowchart LR
    A[1099-DA style broker CSV] --> C[CSV loaders]
    B[Exchange / tax software export CSV] --> C
    C --> D[Normalized records]
    D --> E[Matching engine]
    E --> F[Mismatch classification]
    F --> G[Summary report<br/>CSV, JSON, Markdown]
```

1. Loaders parse both CSV formats into typed records. Money and quantities are `Decimal`, never float, and a missing cost basis stays `None` instead of silently becoming zero.
2. The matching engine pairs broker disposals with exchange disposals by asset, date window and quantity tolerance.
3. Each pair, and each unpaired record, is classified: matched, missing cost basis, proceeds mismatch, quantity mismatch, missing on broker side, missing on exchange side.
4. The report writer emits the classified results plus totals a reviewer can scan in minutes.

## Input formats

Broker report (1099-DA style), one row per disposal:

| Column | Meaning |
| --- | --- |
| `broker_name` | Reporting broker |
| `asset` | Asset symbol, for example BTC |
| `date_sold` | Disposal date, `YYYY-MM-DD` |
| `quantity` | Units disposed |
| `proceeds_usd` | Gross proceeds in USD |
| `cost_basis_usd` | Cost basis in USD, blank if not reported |
| `basis_reported` | `yes` or `no`, whether basis was reported to the IRS |

Exchange or tax software export, one row per transaction:

| Column | Meaning |
| --- | --- |
| `timestamp` | Transaction time, ISO 8601 |
| `asset` | Asset symbol |
| `transaction_type` | `buy`, `sell`, `swap_in`, `swap_out`, `transfer_in`, `transfer_out`, `reward` |
| `quantity` | Units moved |
| `price_usd` | Unit price in USD at transaction time, blank if unknown |
| `fee_usd` | Fee in USD |
| `source` | Exchange, wallet or software label |

Synthetic examples of both files live in [`samples/`](samples/).

## Quickstart

```bash
git clone https://github.com/harisRiaz167/crypto-tax-reconciliation-toolkit.git
cd crypto-tax-reconciliation-toolkit
pip install -e .
python -m pytest
```

Loading the sample data from Python:

```python
from crypto_tax_recon import (
    classify,
    load_broker_proceeds,
    load_exchange_transactions,
    match_disposals,
)

broker_rows = load_broker_proceeds("samples/broker_1099da_sample.csv")
exchange_rows = load_exchange_transactions("samples/exchange_export_sample.csv")

missing_basis = [r for r in broker_rows if r.cost_basis_usd is None]
print(f"{len(broker_rows)} broker disposals, {len(missing_basis)} missing cost basis")

result = match_disposals(broker_rows, exchange_rows)
print(
    f"{len(result.pairs)} paired, "
    f"{len(result.unmatched_broker)} broker only, "
    f"{len(result.unmatched_exchange)} exchange only"
)

classified = classify(result)
print(
    f"{len(classified.clean_pairs)} clean pairs, "
    f"{len(classified.flagged_pairs)} flagged for review"
)
for item in classified.flagged_pairs:
    issues = ", ".join(issue.value for issue in item.issues)
    print(f"{item.pair.broker.asset} {item.pair.broker.date_sold}: {issues}")
```

## Roadmap

- [x] Core record models and CSV loaders with strict validation
- [x] Synthetic sample data covering the common mismatch cases
- [x] Matching engine with date window and quantity tolerance
- [x] Mismatch classification: missing cost basis, proceeds and quantity mismatches, one-sided disposals
- [ ] Reviewer summary with counts and totals per class
- [ ] Report writers: CSV, JSON and Markdown
- [ ] Command line interface
- [ ] Generic tax software export column mapping
- [ ] Release v0.1.0

## License

MIT. See [LICENSE](LICENSE).
