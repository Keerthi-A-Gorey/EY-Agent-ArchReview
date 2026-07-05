"""Custom exceptions for ArchGuard."""


class ArchGuardError(Exception):
    """Base exception for all ArchGuard errors."""


class ParseError(ArchGuardError):
    """Raised when a diagram cannot be parsed."""


class ConfigError(ArchGuardError):
    """Raised when configuration is missing or invalid."""


class RulePackError(ArchGuardError):
    """Raised when a rule pack cannot be loaded or is invalid."""


class LLMError(ArchGuardError):
    """Raised when an LLM call fails."""


class ValidationError(ArchGuardError):
    """Raised when a canonical model fails structural validation."""


class BudgetExceededError(ArchGuardError):
    """Raised when token budget is exceeded."""
