"""Pair broker disposals with exchange disposals.

The two exports rarely line up perfectly. A broker reports a disposal
date, while an exchange export carries a timestamp that can land on a
neighbouring day once timezones are involved, and quantities can drift
slightly when fees or rounding were recorded differently on each side.
So a pair is a candidate when the asset matches, the dates are within
a small window, and the quantities are within a relative tolerance.

Candidates are then assigned best first: the closest quantity match
wins, with the smallest date difference breaking ties. Each record can
be paired at most once. Anything left over is returned as unmatched
for the classification step to label, rather than being forced into a
pair it does not belong in.

The defaults below are starting points for a reviewer to tune to the
exports in front of them. They are plain configuration, not tax rules.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Sequence, Tuple

from .models import BrokerProceedsRecord, ExchangeTransaction


@dataclass(frozen=True)
class MatchConfig:
    """Tolerances for deciding whether two disposals are the same event.

    ``date_window_days`` is how far apart the broker date and the
    exchange date may be. ``quantity_tolerance`` is the largest
    relative quantity difference allowed, as a fraction of the broker
    quantity: ``Decimal("0.05")`` allows a difference of up to 5%.
    """

    date_window_days: int = 3
    quantity_tolerance: Decimal = Decimal("0.05")

    def __post_init__(self) -> None:
        if self.date_window_days < 0:
            raise ValueError("date_window_days cannot be negative")
        if self.quantity_tolerance < 0:
            raise ValueError("quantity_tolerance cannot be negative")


@dataclass(frozen=True)
class MatchedPair:
    """A broker disposal paired with the exchange disposal behind it."""

    broker: BrokerProceedsRecord
    exchange: ExchangeTransaction

    @property
    def date_difference_days(self) -> int:
        """Absolute gap between the two disposal dates, in days."""
        return abs((self.broker.date_sold - self.exchange.timestamp.date()).days)

    @property
    def quantity_difference(self) -> Decimal:
        """Broker quantity minus exchange quantity, signed."""
        return self.broker.quantity - self.exchange.quantity


@dataclass(frozen=True)
class MatchResult:
    """Outcome of a matching run.

    ``unmatched_exchange`` only ever contains disposals. Buys,
    transfers, rewards and swap-ins are not disposals, so they are
    ignored by matching instead of being reported as missing.
    """

    pairs: Tuple[MatchedPair, ...]
    unmatched_broker: Tuple[BrokerProceedsRecord, ...]
    unmatched_exchange: Tuple[ExchangeTransaction, ...]


def _relative_quantity_difference(
    broker: BrokerProceedsRecord, exchange: ExchangeTransaction
) -> Decimal:
    difference = abs(broker.quantity - exchange.quantity)
    if broker.quantity == 0:
        return Decimal("0") if difference == 0 else Decimal("Infinity")
    return difference / abs(broker.quantity)


def match_disposals(
    broker_records: Sequence[BrokerProceedsRecord],
    exchange_transactions: Sequence[ExchangeTransaction],
    config: MatchConfig = MatchConfig(),
) -> MatchResult:
    """Pair broker disposals with exchange disposals, best match first.

    A candidate pair must share an asset, fall inside the configured
    date window, and agree on quantity within the configured relative
    tolerance. Candidates are considered in order of closest quantity,
    then closest date, and assigned greedily so no record is used
    twice. The result preserves the input order of each side.
    """
    disposals = [
        transaction
        for transaction in exchange_transactions
        if transaction.transaction_type.is_disposal
    ]

    # Score every candidate up front, then assign best first. Sorting
    # by the score (with input positions as the final tie-break) keeps
    # the outcome deterministic and independent of row order quirks.
    candidates = []
    for broker_index, broker in enumerate(broker_records):
        for exchange_index, exchange in enumerate(disposals):
            if broker.asset.upper() != exchange.asset.upper():
                continue
            date_gap = abs(
                (broker.date_sold - exchange.timestamp.date()).days
            )
            if date_gap > config.date_window_days:
                continue
            quantity_gap = _relative_quantity_difference(broker, exchange)
            if quantity_gap > config.quantity_tolerance:
                continue
            candidates.append(
                (quantity_gap, date_gap, broker_index, exchange_index)
            )
    candidates.sort()

    matched_broker = set()
    matched_exchange = set()
    pair_by_broker_index = {}
    for _quantity_gap, _date_gap, broker_index, exchange_index in candidates:
        if broker_index in matched_broker or exchange_index in matched_exchange:
            continue
        matched_broker.add(broker_index)
        matched_exchange.add(exchange_index)
        pair_by_broker_index[broker_index] = MatchedPair(
            broker=broker_records[broker_index],
            exchange=disposals[exchange_index],
        )

    pairs: List[MatchedPair] = [
        pair_by_broker_index[index] for index in sorted(pair_by_broker_index)
    ]
    unmatched_broker = tuple(
        record
        for index, record in enumerate(broker_records)
        if index not in matched_broker
    )
    unmatched_exchange = tuple(
        transaction
        for index, transaction in enumerate(disposals)
        if index not in matched_exchange
    )
    return MatchResult(
        pairs=tuple(pairs),
        unmatched_broker=unmatched_broker,
        unmatched_exchange=unmatched_exchange,
    )
