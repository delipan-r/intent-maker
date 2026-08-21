class ProviderError(RuntimeError):
    code = "PROVIDER_ERROR"
    retryable = False


class ProviderUnavailableError(ProviderError):
    code = "PROVIDER_UNAVAILABLE"
    retryable = True


class MalformedProviderOutputError(ProviderError):
    code = "MALFORMED_PROVIDER_OUTPUT"


class ProviderConfigurationError(ProviderError):
    code = "PROVIDER_CONFIGURATION_ERROR"


class ProviderAuthenticationError(ProviderConfigurationError):
    code = "PROVIDER_AUTHENTICATION_FAILED"


class ProviderRateLimitError(ProviderError):
    code = "PROVIDER_RATE_LIMITED"
    retryable = True

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        self.retry_after = retry_after
        super().__init__(message)


class ProviderCompatibilityError(ProviderError):
    code = "PROVIDER_INCOMPATIBLE"


class DuplicateProviderError(ValueError):
    pass


class UnknownProviderError(LookupError):
    pass