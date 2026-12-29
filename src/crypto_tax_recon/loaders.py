"""CSV loaders for broker reports and exchange exports.

Both loaders are strict on purpose. A reconciliation is only useful if
bad input fails loudly with the row number, instead of being coerced
into a plausible looking number. Headers are normalized so exports
with spaces or different casing still load.
"""

import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import List, Optional, Union

from .models import BrokerProceedsRecord, ExchangeTransaction, TransactionType

PathLike = Union[str, Path]

_TRUE_VALUES = {"yes", "true", "1", "y"}
_FALSE_VALUES = {"no", "false", "0", "n"}


def _normalize_header(name: str) -> str:
    return "_".join(name.strip().lower().split())


def _read_rows(path: PathLike, required: set) -> List[dict]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: file is empty, expected a header row")
        reader.fieldnames = [_normalize_header(name) for name in reader.fieldnames]
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(
                f"{path}: missing required column(s): {', '.join(sorted(missing))}"
            )
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue  # tolerate blank lines between data rows
            row["_line"] = line_number
            rows.append(row)
        return rows


def _decimal(row: dict, column: str, path: PathLike,
             required: bool = True) -> Optional[Decimal]:
    raw = (row.get(column) or "").strip().replace(",", "").replace("$", "")
    if not raw:
        if required:
            raise ValueError(
                f"{path} line {row['_line']}: {column} is blank but required"
            )
        return None
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise ValueError(
            f"{path} line {row['_line']}: {column} value {raw!r} is not a number"
        ) from None


def _text(row: dict, column: str, path: PathLike) -> str:
    value = (row.get(column) or "").strip()
    if not value:
        raise ValueError(f"{path} line {row['_line']}: {column} is blank")
    return value


def _boolean(row: dict, column: str, path: PathLike) -> bool:
    raw = (row.get(column) or "").strip().lower()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    raise ValueError(
        f"{path} line {row['_line']}: {column} value {raw!r} is not yes/no"
    )


def load_broker_proceeds(path: PathLike) -> List[BrokerProceedsRecord]:
    """Load a 1099-DA style broker report CSV into typed records."""
    required = {"broker_name", "asset", "date_sold", "quantity",
                "proceeds_usd", "cost_basis_usd", "basis_reported"}
    records = []
    for row in _read_rows(path, required):
        raw_date = _text(row, "date_sold", path)
        try:
            date_sold = date.fromisoformat(raw_date)
        except ValueError:
            raise ValueError(
                f"{path} line {row['_line']}: date_sold {raw_date!r} "
                "is not YYYY-MM-DD"
            ) from None
        records.append(BrokerProceedsRecord(
            broker_name=_text(row, "broker_name", path),
            asset=_text(row, "asset", path).upper(),
            date_sold=date_sold,
            quantity=_decimal(row, "quantity", path),
            proceeds_usd=_decimal(row, "proceeds_usd", path),
            # Blank basis means "not reported". Keep it None, never zero.
            cost_basis_usd=_decimal(row, "cost_basis_usd", path, required=False),
            basis_reported=_boolean(row, "basis_reported", path),
        ))
    return records


def load_exchange_transactions(path: PathLike) -> List[ExchangeTransaction]:
    """Load an exchange or tax software transaction export CSV."""
    required = {"timestamp", "asset", "transaction_type", "quantity",
                "price_usd", "fee_usd", "source"}
    records = []
    for row in _read_rows(path, required):
        raw_timestamp = _text(row, "timestamp", path)
        try:
            timestamp = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(
                f"{path} line {row['_line']}: timestamp {raw_timestamp!r} "
                "is not ISO 8601"
            ) from None
        raw_type = _text(row, "transaction_type", path).lower().replace(" ", "_")
        try:
            transaction_type = TransactionType(raw_type)
        except ValueError:
            known = ", ".join(t.value for t in TransactionType)
            raise ValueError(
                f"{path} line {row['_line']}: transaction_type {raw_type!r} "
                f"is not one of: {known}"
            ) from None
        records.append(ExchangeTransaction(
            timestamp=timestamp,
            asset=_text(row, "asset", path).upper(),
            transaction_type=transaction_type,
            quantity=_decimal(row, "quantity", path),
            price_usd=_decimal(row, "price_usd", path, required=False),
            fee_usd=_decimal(row, "fee_usd", path, required=False) or Decimal("0"),
            source=_text(row, "source", path),
        ))
    return records
