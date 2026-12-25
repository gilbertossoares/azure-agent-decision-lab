"""Public errors raised by remote decision providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .evidence import ProviderTiming
    from .models import TokenUsage


class DecisionProviderError(Exception):
    """The provider could not return a decision."""

    provider_timing: ProviderTiming | None = None
    usage: TokenUsage | None = None
    model_id: str | None = None


class DecisionAuthError(DecisionProviderError):
    """The provider could not acquire an access token."""


class DecisionTransportError(DecisionProviderError):
    """The provider could not complete the HTTP exchange."""


class DecisionTimeoutError(DecisionTransportError):
    """The HTTP exchange exceeded a configured timeout."""


class DecisionHTTPError(DecisionProviderError):
    """The endpoint returned a non-success HTTP status."""

    def __init__(self, status_code: int, *, service: str = "Microsoft Foundry"):
        self.status_code = status_code
        super().__init__(f"{service} returned HTTP {status_code}.")


class DecisionResponseError(DecisionProviderError):
    """The endpoint's response did not match the requested decisions."""


class UnsupportedDecisionError(DecisionProviderError):
    """The provider cannot evaluate the requested input or question."""


class DecisionRefusalError(DecisionProviderError):
    """A generative model or service safety filter declined the request."""
