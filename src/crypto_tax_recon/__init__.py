"""Reconcile 1099-DA style broker reports against exchange exports."""

from .loaders import load_broker_proceeds, load_exchange_transactions
from .matching import MatchConfig, MatchedPair, MatchResult, match_disposals
from .models import BrokerProceedsRecord, ExchangeTransaction, TransactionType

__all__ = [
    "BrokerProceedsRecord",
    "ExchangeTransaction",
    "MatchConfig",
    "MatchedPair",
    "MatchResult",
    "TransactionType",
    "load_broker_proceeds",
    "load_exchange_transactions",
    "match_disposals",
]

__version__ = "0.1.0.dev0"
