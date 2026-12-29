"""Typed records for the two sides of a crypto tax reconciliation.

The broker side mirrors what a Form 1099-DA reports per disposal. The
exchange side mirrors a transaction export from an exchange or crypto
tax software. Money and quantities are Decimal throughout: floats have
no place in numbers a reviewer will compare against a tax form.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional


class TransactionType(Enum):
    BUY = "buy"
    SELL = "sell"
    SWAP_IN = "swap_in"
    SWAP_OUT = "swap_out"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"
    REWARD = "reward"

    @property
    def is_disposal(self) -> bool:
        """True for transaction types that dispose of an asset."""
        return self in (TransactionType.SELL, TransactionType.SWAP_OUT)


@dataclass(frozen=True)
class BrokerProceedsRecord:
    """One disposal as reported by a broker, 1099-DA style.

    ``cost_basis_usd`` is None when the broker did not report a basis.
    That is deliberately different from a basis of zero: a missing basis
    is a review item, a zero basis is a (usually wrong) number.
    """

    broker_name: str
    asset: str
    date_sold: date
    quantity: Decimal
    proceeds_usd: Decimal
    cost_basis_usd: Optional[Decimal]
    basis_reported: bool

    @property
    def gain_loss_usd(self) -> Optional[Decimal]:
        """Proceeds minus basis, or None when the basis is unknown."""
        if self.cost_basis_usd is None:
            return None
        return self.proceeds_usd - self.cost_basis_usd


@dataclass(frozen=True)
class ExchangeTransaction:
    """One transaction from an exchange or tax software export."""

    timestamp: datetime
    asset: str
    transaction_type: TransactionType
    quantity: Decimal
    price_usd: Optional[Decimal]
    fee_usd: Decimal
    source: str

    @property
    def gross_value_usd(self) -> Optional[Decimal]:
        """Quantity times unit price, before fees, if price is known."""
        if self.price_usd is None:
            return None
        return self.quantity * self.price_usd
