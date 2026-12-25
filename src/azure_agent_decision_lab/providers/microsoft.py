"""Microsoft Foundry adapter for the Microsoft-Decision-1.1 System One API."""

import logging
from itertools import count
from time import perf_counter
from types import TracebackType
from typing import Self

import httpx
from azure.core.exceptions import AzureError
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from pydantic import BaseModel, ConfigDict, ValidationError

from ..config import AzureDecisionSettings
from ..errors import (
    DecisionAuthError,
    DecisionHTTPError,
    DecisionProviderError,
    DecisionResponseError,
    DecisionTimeoutError,
    DecisionTransportError,
)
from ..evidence import ProviderResult, ProviderTiming, from_system_one
from ..models import (
    Answer,
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionRequest,
    DecisionResult,
    NonEmptyText,
    ScoreAnswer,
    ScoreQuestion,
    TokenUsage,
)
from ..provider import DecisionProvider

_LOG = logging.getLogger(__name__)
_DECISION_PATH = "/providers/microsoft/v1/systemone"
_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"


class _FoundryResponse(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)

    model: NonEmptyText
    answers: dict[str, Answer]
    usage: TokenUsage | None = None


def _validate_answers(request: DecisionRequest, answers: dict[str, Answer]) -> None:
    if answers.keys() != request.questions.keys():
        raise DecisionResponseError("Foundry returned missing or unexpected answer names.")

    for name, question in request.questions.items():
        answer = answers[name]
        if answer.type != question.type:
            raise DecisionResponseError("Foundry returned an unexpected answer type.")
        if isinstance(question, ChoiceQuestion) and isinstance(answer, ChoiceAnswer):
            if answer.choice not in question.criteria or (
                answer.probabilities.keys() != question.criteria.keys()
            ):
                raise DecisionResponseError("Foundry returned unexpected choice options.")
        if isinstance(question, ScoreQuestion) and isinstance(answer, ScoreAnswer):
            levels = {str(index) for index in range(len(question.criteria))}
            if (
                answer.score > len(levels) - 1
                or answer.probabilities.keys() != levels
                or (answer.legend is not None and answer.legend.keys() != levels)
            ):
                raise DecisionResponseError("Foundry returned unexpected score levels.")


class MicrosoftDecisionProvider(DecisionProvider):
    """Owns a reusable HTTP client and credential for one deployment."""

    provider_id = "microsoft_foundry"

    def __init__(
        self, settings: AzureDecisionSettings, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        started_at = perf_counter()
        self._request_numbers = count(1)
        self._deployment = settings.deployment
        self._url = settings.endpoint + _DECISION_PATH
        self._api_key = settings.api_key if settings.auth_mode == "api_key" else None
        self._credential = DefaultAzureCredential() if settings.auth_mode == "entra" else None
        self._get_token = (
            get_bearer_token_provider(self._credential, _TOKEN_SCOPE)
            if self._credential is not None
            else None
        )
        self._client = httpx.Client(
            transport=transport, timeout=settings.timeout_seconds, follow_redirects=False
        )

        self._initialization_ms = (perf_counter() - started_at) * 1000

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        try:
            self._client.close()
        finally:
            if self._credential is not None:
                self._credential.close()

    def _headers(self) -> dict[str, str]:
        if self._api_key is not None:
            return {"api-key": self._api_key.get_secret_value()}
        assert self._get_token is not None
        try:
            return {"Authorization": f"Bearer {self._get_token()}"}
        except AzureError:
            raise DecisionAuthError("Could not acquire a Microsoft Entra access token.") from None

    def _send(self, request: DecisionRequest, headers: dict[str, str]) -> _FoundryResponse:
        payload = request.model_dump(mode="json", exclude_none=True)
        payload["model"] = self._deployment
        try:
            response = self._client.post(self._url, json=payload, headers=headers)
        except httpx.TimeoutException:
            raise DecisionTimeoutError("The Microsoft Foundry HTTP request timed out.") from None
        except httpx.RequestError:
            raise DecisionTransportError("The Microsoft Foundry HTTP request failed.") from None

        if not response.is_success:
            raise DecisionHTTPError(response.status_code)
        try:
            return _FoundryResponse.model_validate_json(response.content)
        except ValidationError:
            raise DecisionResponseError("Foundry returned an invalid decision response.") from None

    def decide(self, request: DecisionRequest) -> DecisionResult:
        result, _ = self._decide_with_timing(request)
        return result

    def evaluate(self, request: DecisionRequest) -> ProviderResult:
        result, timing = self._decide_with_timing(request)
        return from_system_one(result, provider_id=self.provider_id, timing=timing)

    def _decide_with_timing(
        self, request: DecisionRequest
    ) -> tuple[DecisionResult, ProviderTiming]:
        started_at = perf_counter()
        request_number = next(self._request_numbers)
        response = None
        credential_ms = None

        def timing(latency_ms: float) -> ProviderTiming:
            return ProviderTiming(
                provider_ms=latency_ms,
                request_number=request_number,
                initialization_ms=self._initialization_ms,
                credential_acquisition_ms=credential_ms,
            )

        try:
            headers = {"Accept": "application/json", **self._headers()}
            if self._credential is not None:
                credential_ms = (perf_counter() - started_at) * 1000
            response = self._send(request, headers)
            _validate_answers(request, response.answers)
        except DecisionProviderError as error:
            error.provider_timing = timing((perf_counter() - started_at) * 1000)
            if response is not None:
                error.usage = response.usage
                error.model_id = response.model
            _LOG.info(
                "decision_failed deployment=%r latency_ms=%.3f error=%s status_code=%s",
                self._deployment,
                error.provider_timing.provider_ms,
                type(error).__name__,
                getattr(error, "status_code", None),
            )
            raise

        result = DecisionResult(
            answers=response.answers,
            model=response.model,
            deployment=self._deployment,
            usage=response.usage,
            latency_ms=(perf_counter() - started_at) * 1000,
        )
        _LOG.info(
            "decision_completed deployment=%r latency_ms=%.3f input_tokens=%s output_tokens=%s",
            result.deployment,
            result.latency_ms,
            result.usage.input_tokens if result.usage else None,
            result.usage.output_tokens if result.usage else None,
        )
        return result, timing(result.latency_ms)
