from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from crypto_tax_recon import (
    TransactionType,
    load_broker_proceeds,
    load_exchange_transactions,
)

SAMPLES = Path(__file__).resolve().parent.parent / "samples"

BROKER_HEADER = (
    "broker_name,asset,date_sold,quantity,proceeds_usd,"
    "cost_basis_usd,basis_reported\n"
)
EXCHANGE_HEADER = (
    "timestamp,asset,transaction_type,quantity,price_usd,fee_usd,source\n"
)


def write_csv(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def test_sample_broker_file_loads():
    records = load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv")
    assert len(records) == 8
    first = records[0]
    assert first.asset == "BTC"
    assert first.date_sold == date(2025, 3, 14)
    assert first.quantity == Decimal("0.2500")
    assert first.proceeds_usd == Decimal("21250.00")
    assert first.basis_reported is True


def test_missing_cost_basis_stays_none_not_zero():
    records = load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv")
    missing = [r for r in records if r.cost_basis_usd is None]
    assert len(missing) == 2
    for record in missing:
        assert record.basis_reported is False
        assert record.gain_loss_usd is None


def test_gain_loss_uses_decimal_arithmetic():
    records = load_broker_proceeds(SAMPLES / "broker_1099da_sample.csv")
    assert records[0].gain_loss_usd == Decimal("2500.00")


def test_sample_exchange_file_loads():
    records = load_exchange_transactions(SAMPLES / "exchange_export_sample.csv")
    assert len(records) == 15
    disposals = [t for t in records if t.transaction_type.is_disposal]
    assert len(disposals) == 9
    transfer = next(t for t in records
                    if t.transaction_type is TransactionType.TRANSFER_IN)
    assert transfer.price_usd is None
    assert transfer.gross_value_usd is None


def test_headers_are_normalized(tmp_path):
    path = write_csv(
        tmp_path, "broker.csv",
        "Broker Name,Asset,Date Sold,Quantity,Proceeds USD,"
        "Cost Basis USD,Basis Reported\n"
        "Example Broker,eth,2025-04-02,4,7600,,no\n",
    )
    records = load_broker_proceeds(path)
    assert records[0].asset == "ETH"
    assert records[0].cost_basis_usd is None


def test_money_with_commas_and_dollar_sign(tmp_path):
    path = write_csv(
        tmp_path, "broker.csv",
        BROKER_HEADER
        + 'Example Broker,BTC,2025-03-14,0.25,"$21,250.00","$18,750.00",yes\n',
    )
    records = load_broker_proceeds(path)
    assert records[0].proceeds_usd == Decimal("21250.00")


def test_bad_number_reports_line_number(tmp_path):
    path = write_csv(
        tmp_path, "broker.csv",
        BROKER_HEADER
        + "Example Broker,BTC,2025-03-14,0.25,21250.00,18750.00,yes\n"
        + "Example Broker,ETH,not-a-date,4,7600.00,,no\n",
    )
    with pytest.raises(ValueError, match="line 3"):
        load_broker_proceeds(path)


def test_missing_column_is_rejected(tmp_path):
    path = write_csv(tmp_path, "broker.csv", "asset,quantity\nBTC,0.25\n")
    with pytest.raises(ValueError, match="missing required column"):
        load_broker_proceeds(path)


def test_unknown_transaction_type_is_rejected(tmp_path):
    path = write_csv(
        tmp_path, "exchange.csv",
        EXCHANGE_HEADER
        + "2025-03-14T16:22:00Z,BTC,airdrop,0.25,85000.00,0.00,Example\n",
    )
    with pytest.raises(ValueError, match="transaction_type"):
        load_exchange_transactions(path)


def test_blank_fee_defaults_to_zero(tmp_path):
    path = write_csv(
        tmp_path, "exchange.csv",
        EXCHANGE_HEADER
        + "2025-03-14T16:22:00Z,BTC,sell,0.25,85000.00,,Example\n",
    )
    records = load_exchange_transactions(path)
    assert records[0].fee_usd == Decimal("0")
    assert records[0].gross_value_usd == Decimal("21250.0000")
