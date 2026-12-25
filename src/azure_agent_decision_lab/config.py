"""Environment settings for an existing Microsoft Foundry deployment."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, FiniteFloat, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .models import NonEmptyText


class AzureDecisionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        case_sensitive=True, populate_by_name=True, hide_input_in_errors=True
    )

    endpoint: str = Field(validation_alias="AZURE_ENDPOINT", repr=False)
    deployment: NonEmptyText = Field(validation_alias="DEPLOYMENT_NAME")
    auth_mode: Literal["entra", "api_key"] = Field(
        default="entra", validation_alias="AZURE_AUTH_MODE"
    )
    api_key: SecretStr | None = Field(default=None, validation_alias="AZURE_API_KEY", repr=False)
    timeout_seconds: Annotated[FiniteFloat, Field(gt=0)] = Field(
        default=30, validation_alias="AZURE_TIMEOUT_SECONDS"
    )

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        endpoint = urlsplit(value)
        if (
            endpoint.scheme != "https"
            or not endpoint.hostname
            or any(char.isspace() or not char.isprintable() for char in value)
            or endpoint.path not in ("", "/")
            or endpoint.username is not None
            or endpoint.password is not None
            or "?" in value
            or "#" in value
        ):
            raise ValueError("Use the HTTPS Foundry resource root endpoint.")
        # Accessing port also validates its syntax and range.
        _ = endpoint.port
        return value.rstrip("/")

    @field_validator("deployment")
    @classmethod
    def validate_deployment(cls, value: str) -> str:
        if not value.strip() or not value.isprintable():
            raise ValueError("Use a nonempty deployment name without control characters.")
        return value

    @model_validator(mode="after")
    def validate_auth(self) -> "AzureDecisionSettings":
        if self.auth_mode == "api_key":
            key = self.api_key.get_secret_value() if self.api_key is not None else ""
            if not key.strip():
                raise ValueError("AZURE_API_KEY is required when AZURE_AUTH_MODE=api_key.")
            if not all(33 <= ord(char) <= 126 for char in key):
                raise ValueError("AZURE_API_KEY must contain printable ASCII without spaces.")
        return self
