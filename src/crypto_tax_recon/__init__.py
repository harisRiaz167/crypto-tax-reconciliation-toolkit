"""Reconcile 1099-DA style broker reports against exchange exports."""

from .classification import (
    ClassificationConfig,
    ClassificationResult,
    ClassifiedPair,
    IssueKind,
    classify,
    classify_pair,
)
from .loaders import load_broker_proceeds, load_exchange_transactions
from .matching import MatchConfig, MatchedPair, MatchResult, match_disposals
from .models import BrokerProceedsRecord, ExchangeTransaction, TransactionType

__all__ = [
    "BrokerProceedsRecord",
    "ClassificationConfig",
    "ClassificationResult",
    "ClassifiedPair",
    "ExchangeTransaction",
    "IssueKind",
    "MatchConfig",
    "MatchedPair",
    "MatchResult",
    "TransactionType",
    "classify",
    "classify_pair",
    "load_broker_proceeds",
    "load_exchange_transactions",
    "match_disposals",
]

__version__ = "0.1.0.dev0"
