"""The provider boundary for semantic decisions."""

from abc import ABC, abstractmethod

from .evidence import ProviderResult, from_system_one
from .models import DecisionRequest, DecisionResult


class DecisionProvider(ABC):
    provider_id = "system_one"

    def evaluate(self, request: DecisionRequest) -> ProviderResult:
        return from_system_one(self.decide(request), provider_id=self.provider_id)

    @abstractmethod
    def decide(self, request: DecisionRequest) -> DecisionResult:
        """Answer the named questions about a shared state."""
