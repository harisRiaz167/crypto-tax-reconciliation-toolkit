"""Label each matched pair and unpaired record for a reviewer.

Matching answers "are these two rows the same disposal?". Classification
answers the next question: "what, if anything, needs a human to look at
it?". A pair can carry more than one issue at once. A disposal with no
reported cost basis can also disagree on proceeds, and hiding one flag
behind the other would send the reviewer back for a second pass. So
issues are a tuple of labels, and a pair with no labels is clean.

Proceeds are compared against the exchange side's gross value
(quantity times unit price, before fees). Whether a broker reports
proceeds gross or net of fees varies, so the tolerance is configurable
rather than baked in. The defaults below are starting points for a
reviewer to tune to the exports in front of them. They are plain
configuration, not tax rules.

Unpaired records keep their identity instead of being squeezed into a
generic bucket: a broker disposal with no exchange match is missing on
the exchange side, and an exchange disposal with no broker match is
missing on the broker side. Those need different follow-up, so the
result keeps them in separate fields.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

from .matching import MatchedPair, MatchResult
from .models import BrokerProceedsRecord, ExchangeTransaction


class IssueKind(Enum):
    """One reason a paired disposal needs review."""

    MISSING_COST_BASIS = "missing_cost_basis"
    PROCEEDS_MISMATCH = "proceeds_mismatch"
    QUANTITY_MISMATCH = "quantity_mismatch"


@dataclass(frozen=True)
class ClassificationConfig:
    """Tolerances for deciding whether a difference is worth flagging.

    ``proceeds_tolerance_usd`` is the largest absolute proceeds
    difference, in USD, treated as agreement. It absorbs rounding and
    small fee differences between the two exports.
    ``quantity_tolerance_ratio`` is the largest relative quantity
    difference treated as agreement, as a fraction of the broker
    quantity: ``Decimal("0.001")`` allows a difference of up to 0.1%.
    It is deliberately tighter than the matching tolerance: matching
    allows drift so the pair can form, classification then reports
    that the drift exists.
    """

    proceeds_tolerance_usd: Decimal = Decimal("1.00")
    quantity_tolerance_ratio: Decimal = Decimal("0.001")

    def __post_init__(self) -> None:
        if self.proceeds_tolerance_usd < 0:
            raise ValueError("proceeds_tolerance_usd cannot be negative")
        if self.quantity_tolerance_ratio < 0:
            raise ValueError("quantity_tolerance_ratio cannot be negative")


@dataclass(frozen=True)
class ClassifiedPair:
    """A matched pair with every issue found on it, possibly none.

    ``proceeds_difference_usd`` is broker proceeds minus the exchange
    gross value, signed, or None when the exchange export has no unit
    price and proceeds cannot be compared at all. None is not treated
    as agreement or as a mismatch; it means unverified, and callers
    can surface it separately from ``issues``.
    """

    pair: MatchedPair
    issues: Tuple[IssueKind, ...]
    proceeds_difference_usd: Optional[Decimal]

    @property
    def is_clean(self) -> bool:
        """True when no issue was found on this pair."""
        return not self.issues

    def has(self, issue: IssueKind) -> bool:
        """True when this pair carries the given issue."""
        return issue in self.issues


@dataclass(frozen=True)
class ClassificationResult:
    """Classified pairs plus the two kinds of one-sided disposal.

    ``missing_on_exchange`` holds broker disposals the exchange export
    does not show. ``missing_on_broker`` holds exchange disposals no
    broker reported. Input order is preserved within each field.
    """

    pairs: Tuple[ClassifiedPair, ...]
    missing_on_exchange: Tuple[BrokerProceedsRecord, ...]
    missing_on_broker: Tuple[ExchangeTransaction, ...]

    @property
    def clean_pairs(self) -> Tuple[ClassifiedPair, ...]:
        """Pairs with no issues, in input order."""
        return tuple(pair for pair in self.pairs if pair.is_clean)

    @property
    def flagged_pairs(self) -> Tuple[ClassifiedPair, ...]:
        """Pairs with at least one issue, in input order."""
        return tuple(pair for pair in self.pairs if not pair.is_clean)


def _relative_quantity_difference(pair: MatchedPair) -> Decimal:
    difference = abs(pair.quantity_difference)
    if pair.broker.quantity == 0:
        return Decimal("0") if difference == 0 else Decimal("Infinity")
    return difference / abs(pair.broker.quantity)


def classify_pair(
    pair: MatchedPair,
    config: ClassificationConfig = ClassificationConfig(),
) -> ClassifiedPair:
    """Find every issue on one matched pair.

    Missing cost basis means the broker reported no basis value at
    all. A basis value that exists but was not reported to the IRS is
    still a number a reviewer can work with, so it is not flagged
    here.
    """
    issues = []

    if pair.broker.cost_basis_usd is None:
        issues.append(IssueKind.MISSING_COST_BASIS)

    gross_value = pair.exchange.gross_value_usd
    if gross_value is None:
        proceeds_difference = None
    else:
        proceeds_difference = pair.broker.proceeds_usd - gross_value
        if abs(proceeds_difference) > config.proceeds_tolerance_usd:
            issues.append(IssueKind.PROCEEDS_MISMATCH)

    if _relative_quantity_difference(pair) > config.quantity_tolerance_ratio:
        issues.append(IssueKind.QUANTITY_MISMATCH)

    return ClassifiedPair(
        pair=pair,
        issues=tuple(issues),
        proceeds_difference_usd=proceeds_difference,
    )


def classify(
    result: MatchResult,
    config: ClassificationConfig = ClassificationConfig(),
) -> ClassificationResult:
    """Classify a whole matching result, pairs and one-sided records."""
    return ClassificationResult(
        pairs=tuple(classify_pair(pair, config) for pair in result.pairs),
        missing_on_exchange=result.unmatched_broker,
        missing_on_broker=result.unmatched_exchange,
    )
