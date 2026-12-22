"""OpenID Connect providers, read from their discovery documents at start-up.

Each provider's issuer, endpoints and signing keys are cached. Keys are fetched again when a token
names an unknown key ID, and once they are an hour old, so a key the provider withdraws stops being
trusted. A fetch is tried at most once a minute, whether or not it succeeds; while the provider's keys
cannot be read, the ones already held are kept. Checking a token whose key is held never waits for a
fetch another request is making. The API refuses to start if a discovery document or the keys cannot
be read.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from jwt import PyJWK, PyJWKSet, PyJWTError

from ai_app_platform.settings import PlatformSettings

logger = logging.getLogger(__name__)

KEY_REFRESH_INTERVAL_SECONDS = 60
KEY_MAX_AGE_SECONDS = 3600


@dataclass(frozen=True)
class ProviderMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    end_session_endpoint: str | None = None

    @classmethod
    def from_discovery(cls, document: dict[str, Any]) -> "ProviderMetadata":
        return cls(
            issuer=document["issuer"],
            authorization_endpoint=document["authorization_endpoint"],
            token_endpoint=document["token_endpoint"],
            jwks_uri=document["jwks_uri"],
            end_session_endpoint=document.get("end_session_endpoint"),
        )


class UnknownSigningKeyError(Exception):
    """A token names a key the provider does not publish."""


class Provider:
    """One issuer the API trusts, with the application's client ID there."""

    def __init__(
        self,
        name: str,
        client_id: str,
        metadata: ProviderMetadata,
        fetch_keys: Callable[[], dict[str, Any]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.client_id = client_id
        self.metadata = metadata
        self._fetch_keys = fetch_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._keys: dict[str, PyJWK] = {}
        self._fetched_at = self._tried_at = clock()
        self._fetch()

    def signing_key(self, kid: str) -> PyJWK:
        if kid not in self._keys:
            # Requests naming an unknown key wait for one fetch between them, then look again.
            with self._lock:
                if kid not in self._keys and self._may_refresh():
                    self._refresh_keys()
        elif self._clock() - self._fetched_at >= KEY_MAX_AGE_SECONDS and self._lock.acquire(blocking=False):
            # One request fetches the keys again; the others carry on with the keys held.
            try:
                if self._may_refresh():
                    self._refresh_keys()
            finally:
                self._lock.release()
        key = self._keys.get(kid)
        if key is None:
            raise UnknownSigningKeyError(kid)
        return key

    def _may_refresh(self) -> bool:
        return self._clock() - self._tried_at >= KEY_REFRESH_INTERVAL_SECONDS

    def _refresh_keys(self) -> None:
        """Fetch the keys again, keeping the ones held if that fails."""
        self._tried_at = self._clock()
        try:
            self._fetch()
        except (httpx.HTTPError, PyJWTError, ValueError) as error:
            logger.warning(
                "Signing keys could not be refreshed", extra={"provider": self.name, "reason": type(error).__name__}
            )

    def _fetch(self) -> None:
        key_set = PyJWKSet.from_dict(self._fetch_keys())
        # Replaced whole, never changed in place, so it can be read without the lock.
        self._keys = {key.key_id: key for key in key_set.keys if key.key_id}
        self._fetched_at = self._clock()


def discover(name: str, metadata_url: str, client_id: str, http: httpx.Client) -> Provider:
    """Read a provider's discovery document and keys. Raises if either cannot be read."""
    response = http.get(metadata_url)
    response.raise_for_status()
    metadata = ProviderMetadata.from_discovery(response.json())

    def fetch_keys() -> dict[str, Any]:
        keys_response = http.get(metadata.jwks_uri)
        keys_response.raise_for_status()
        return keys_response.json()

    return Provider(name, client_id, metadata, fetch_keys)


@dataclass(frozen=True)
class Providers:
    internal: Provider
    external: Provider | None = None

    def named(self, name: str) -> Provider | None:
        return {"internal": self.internal, "external": self.external}.get(name)


_providers: Providers | None = None


def initialise_providers(settings: PlatformSettings) -> Providers:
    """Discover the configured providers once. Tests set their own with `set_providers` first."""
    global _providers  # noqa: PLW0603  # the one process-wide registry, set at start-up
    if _providers is None:
        http = httpx.Client(timeout=10)
        internal = discover(
            "internal", str(settings.auth_internal_metadata_url), settings.auth_internal_client_id, http
        )
        external = None
        if settings.auth_external_metadata_url and settings.auth_external_client_id:
            external = discover(
                "external", str(settings.auth_external_metadata_url), settings.auth_external_client_id, http
            )
        _providers = Providers(internal=internal, external=external)
    return _providers


def set_providers(providers: Providers | None) -> None:
    global _providers  # noqa: PLW0603
    _providers = providers


def get_providers() -> Providers:
    if _providers is None:
        raise RuntimeError("Providers are not initialised; the API discovers them at start-up")
    return _providers
