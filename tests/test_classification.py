from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from crypto_tax_recon import (
    BrokerProceedsRecord,
    ClassificationConfig,
    ExchangeTransaction,
    IssueKind,
    TransactionType,
    classify,
    load_broker_proceeds,
    load_exchange_transactions,
    match_disposals,
)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def broker(
    asset="BTC",
    quantity="0.2500",
    proceeds_usd="21250.00",
    cost_basis_usd="18750.00",
    basis_reported=True,
):
    return BrokerProceedsRecord(
        broker_name="Example Broker",
        asset=asset,
        date_sold=date(2025, 3, 14),
        quantity=Decimal(quantity),
        proceeds_usd=Decimal(proceeds_usd),
        cost_basis_usd=(
            None if cost_basis_usd is None else Decimal(cost_basis_usd)
        ),
        basis_reported=basis_reported,
    )


def exchange(
    asset="BTC",
    quantity="0.2500",
    price_usd="85000.00",
    transaction_type=TransactionType.SELL,
):
    return ExchangeTransaction(
        timestamp=datetime(2025, 3, 14, 16, 22, tzinfo=timezone.utc),
        asset=asset,
        transaction_type=transaction_type,
        quantity=Decimal(quantity),
        price_usd=None if price_usd is None else Decimal(price_usd),
        fee_usd=Decimal("10.63"),
        source="Example Exchange",
    )


def classify_one(broker_record, exchange_record, config=None):
    result = match_disposals([broker_record], [exchange_record])
    assert len(result.pairs) == 1
    if config is None:
        return classify(result).pairs[0]
    return classify(result, config).pairs[0]


def test_agreeing_pair_is_clean():
    classified = classify_one(broker(), exchange())
    assert classified.is_clean
    assert classified.issues == ()
    assert classified.proceeds_difference_usd == Decimal("0.00")


def test_missing_cost_basis_is_flagged():
    classified = classify_one(
        broker(cost_basis_usd=None, basis_reported=False), exchange()
    )
    assert classified.issues == (IssueKind.MISSING_COST_BASIS,)
    assert classified.has(IssueKind.MISSING_COST_BASIS)


def test_basis_present_but_not_reported_is_not_missing():
    # The value exists for the reviewer even though it was not reported
    # to the IRS, so it is not a missing-basis flag.
    classified = classify_one(broker(basis_reported=False), exchange())
    assert classified.is_clean


def test_proceeds_mismatch_beyond_tolerance_is_flagged():
    # Broker says 21,250.00, exchange gross is 0.25 x 84,000 = 21,000.
    classified = classify_one(broker(), exchange(price_usd="84000.00"))
    assert classified.issues == (IssueKind.PROCEEDS_MISMATCH,)
    assert classified.proceeds_difference_usd == Decimal("250.00")


def test_small_proceeds_difference_is_within_tolerance():
    # 0.25 x 84,998 = 21,249.50, fifty cents under the broker figure.
    classified = classify_one(broker(), exchange(price_usd="84998.00"))
    assert classified.is_clean
    assert classified.proceeds_difference_usd == Decimal("0.50")

    # A reviewer comparing net-of-fee proceeds can widen the tolerance.
    strict = classify_one(
        broker(),
        exchange(price_usd="84998.00"),
        ClassificationConfig(proceeds_tolerance_usd=Decimal("0")),
    )
    assert strict.issues == (IssueKind.PROCEEDS_MISMATCH,)


def test_quantity_drift_is_flagged_even_though_it_paired():
    # 0.2450 against 0.2500 paired inside the matching tolerance, but
    # the 2% drift is still reported.
    classified = classify_one(
        broker(proceeds_usd="20825.00"), exchange(quantity="0.2450")
    )
    assert classified.issues == (IssueKind.QUANTITY_MISMATCH,)


def test_pair_can_carry_several_issues_at_once():
    classified = classify_one(
        broker(cost_basis_usd=None, basis_reported=False),
        exchange(quantity="0.2450", price_usd="84000.00"),
    )
    assert classified.issues == (
        IssueKind.MISSING_COST_BASIS,
        IssueKind.PROCEEDS_MISMATCH,
        IssueKind.QUANTITY_MISMATCH,
    )
    assert not classified.is_clean


def test_unknown_exchange_price_leaves_proceeds_unverified():
    classified = classify_one(broker(), exchange(price_usd=None))
    # No price means no comparison, not agreement and not a mismatch.
    assert classified.proceeds_difference_usd is None
    assert not classified.has(IssueKind.PROCEEDS_MISMATCH)
    assert classified.is_clean


def test_one_sided_records_keep_their_side():
    result = classify(
        match_disposals(
            [broker(), broker(asset="DOGE", quantity="10000.0000")],
            [exchange(), exchange(asset="LINK", quantity="350.0000")],
        )
    )
    # DOGE is on the broker report only, LINK on the exchange only.
    assert [r.asset for r in result.missing_on_exchange] == ["DOGE"]
    assert [t.asset for t in result.missing_on_broker] == ["LINK"]
    assert len(result.clean_pairs) == 1
    assert result.flagged_pairs == ()


def test_sample_files_classify_as_expected():
    result = classify(
        match_disposals(
            load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv"),
            load_exchange_transactions(SAMPLES / "exchange_export_sample.csv"),
        )
    )
    assert len(result.pairs) == 7
    assert len(result.clean_pairs) == 3
    assert len(result.flagged_pairs) == 4

    def count(issue):
        return sum(1 for pair in result.pairs if pair.has(issue))

    # ETH in April and BTC in June have no reported basis.
    assert count(IssueKind.MISSING_COST_BASIS) == 2
    # SOL in May and ETH in July disagree on proceeds.
    assert count(IssueKind.PROCEEDS_MISMATCH) == 2
    # Only the July ETH pair drifted on quantity, 2.5000 vs 2.4500.
    assert count(IssueKind.QUANTITY_MISMATCH) == 1

    assert [r.asset for r in result.missing_on_exchange] == ["DOGE"]
    assert [t.asset for t in result.missing_on_broker] == ["LINK", "ETH"]


def test_negative_tolerances_are_rejected():
    with pytest.raises(ValueError, match="proceeds_tolerance_usd"):
        ClassificationConfig(proceeds_tolerance_usd=Decimal("-1"))
    with pytest.raises(ValueError, match="quantity_tolerance_ratio"):
        ClassificationConfig(quantity_tolerance_ratio=Decimal("-0.01"))
