from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from crypto_tax_recon import (
    BrokerProceedsRecord,
    ExchangeTransaction,
    MatchConfig,
    TransactionType,
    load_broker_proceeds,
    load_exchange_transactions,
    match_disposals,
)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def broker(asset="BTC", date_sold=date(2025, 3, 14), quantity="0.2500"):
    return BrokerProceedsRecord(
        broker_name="Example Broker",
        asset=asset,
        date_sold=date_sold,
        quantity=Decimal(quantity),
        proceeds_usd=Decimal("21250.00"),
        cost_basis_usd=Decimal("18750.00"),
        basis_reported=True,
    )


def exchange(
    asset="BTC",
    timestamp=datetime(2025, 3, 14, 16, 22, tzinfo=timezone.utc),
    quantity="0.2500",
    transaction_type=TransactionType.SELL,
):
    return ExchangeTransaction(
        timestamp=timestamp,
        asset=asset,
        transaction_type=transaction_type,
        quantity=Decimal(quantity),
        price_usd=Decimal("85000.00"),
        fee_usd=Decimal("10.63"),
        source="Example Exchange",
    )


def test_sample_files_pair_up_as_expected():
    result = match_disposals(
        load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv"),
        load_exchange_transactions(SAMPLES / "exchange_export_sample.csv"),
    )
    assert len(result.pairs) == 7
    # DOGE was reported by the broker with no exchange disposal behind it.
    assert [r.asset for r in result.unmatched_broker] == ["DOGE"]
    # LINK and the ETH swap-out disposed on the exchange side only.
    assert [t.asset for t in result.unmatched_exchange] == ["LINK", "ETH"]
    assert result.unmatched_exchange[1].transaction_type is (
        TransactionType.SWAP_OUT
    )


def test_sample_quantity_drift_still_pairs():
    result = match_disposals(
        load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv"),
        load_exchange_transactions(SAMPLES / "exchange_export_sample.csv"),
    )
    eth_pair = next(
        pair for pair in result.pairs if pair.broker.quantity == Decimal("2.5000")
    )
    assert eth_pair.exchange.quantity == Decimal("2.4500")
    assert eth_pair.quantity_difference == Decimal("0.0500")
    assert eth_pair.date_difference_days == 0


def test_non_disposals_are_ignored_not_unmatched():
    result = match_disposals(
        [broker()],
        [
            exchange(transaction_type=TransactionType.BUY),
            exchange(transaction_type=TransactionType.TRANSFER_OUT),
            exchange(transaction_type=TransactionType.REWARD),
            exchange(),
        ],
    )
    assert len(result.pairs) == 1
    assert result.unmatched_broker == ()
    assert result.unmatched_exchange == ()


def test_date_window_allows_neighbouring_days():
    two_days_late = exchange(
        timestamp=datetime(2025, 3, 16, 1, 5, tzinfo=timezone.utc)
    )
    result = match_disposals([broker()], [two_days_late])
    assert len(result.pairs) == 1
    assert result.pairs[0].date_difference_days == 2


def test_outside_date_window_does_not_pair():
    ten_days_late = exchange(
        timestamp=datetime(2025, 3, 24, 16, 22, tzinfo=timezone.utc)
    )
    result = match_disposals([broker()], [ten_days_late])
    assert result.pairs == ()
    assert len(result.unmatched_broker) == 1
    assert len(result.unmatched_exchange) == 1

    wider = match_disposals(
        [broker()], [ten_days_late], MatchConfig(date_window_days=10)
    )
    assert len(wider.pairs) == 1


def test_quantity_tolerance_is_relative_to_broker_quantity():
    # 0.2400 against 0.2500 is a 4% difference: inside the 5% default.
    close = match_disposals([broker()], [exchange(quantity="0.2400")])
    assert len(close.pairs) == 1

    # 0.2000 against 0.2500 is a 20% difference: outside the default,
    # inside a looser tolerance the reviewer can configure.
    far = match_disposals([broker()], [exchange(quantity="0.2000")])
    assert far.pairs == ()
    looser = match_disposals(
        [broker()],
        [exchange(quantity="0.2000")],
        MatchConfig(quantity_tolerance=Decimal("0.25")),
    )
    assert len(looser.pairs) == 1


def test_different_assets_never_pair():
    result = match_disposals([broker(asset="BTC")], [exchange(asset="ETH")])
    assert result.pairs == ()
    assert len(result.unmatched_broker) == 1
    assert len(result.unmatched_exchange) == 1


def test_closest_quantity_wins_when_candidates_compete():
    exact = exchange(quantity="0.2500")
    close_but_not_exact = exchange(
        timestamp=datetime(2025, 3, 14, 9, 0, tzinfo=timezone.utc),
        quantity="0.2450",
    )
    # The near miss is listed first, so input order alone would pick it.
    result = match_disposals([broker()], [close_but_not_exact, exact])
    assert len(result.pairs) == 1
    assert result.pairs[0].exchange is exact
    assert result.unmatched_exchange == (close_but_not_exact,)


def test_each_record_pairs_at_most_once():
    result = match_disposals([broker(), broker()], [exchange()])
    assert len(result.pairs) == 1
    assert len(result.unmatched_broker) == 1
    assert result.unmatched_exchange == ()


def test_empty_inputs_match_nothing():
    result = match_disposals([], [])
    assert result.pairs == ()
    assert result.unmatched_broker == ()
    assert result.unmatched_exchange == ()


def test_negative_tolerances_are_rejected():
    with pytest.raises(ValueError, match="date_window_days"):
        MatchConfig(date_window_days=-1)
    with pytest.raises(ValueError, match="quantity_tolerance"):
        MatchConfig(quantity_tolerance=Decimal("-0.01"))
