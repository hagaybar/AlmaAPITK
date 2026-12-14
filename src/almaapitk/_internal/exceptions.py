"""
Internal re-export module for Alma exceptions.

This module is part of the internal namespace and should not be imported directly.
Use `from almaapitk import AlmaAPIError, AlmaValidationError` instead.
"""
from almaapitk.client.AlmaAPIClient import (
    AlmaAPIError,
    AlmaValidationError,
    AlmaAuthenticationError,
    AlmaRateLimitError,
    AlmaServerError,
    AlmaResourceNotFoundError,
    AlmaDuplicateInvoiceError,
    AlmaInvalidPolModeError,
    AlmaRSRequestError,
    AlmaRSDuplicateRequestError,
    AlmaRSAvailabilityWarningError,
    AlmaRSInvalidPickupLocationError,
    AlmaRSMissingArticleFieldsError,
    AlmaRSPatronNotAffiliatedError,
    AlmaTimeoutError,
    AlmaAnalyticsStalledError,
    AlmaOperationCancelled,
    CredentialError,
)

__all__ = [
    "AlmaAPIError",
    "AlmaValidationError",
    "AlmaAuthenticationError",
    "AlmaRateLimitError",
    "AlmaServerError",
    "AlmaResourceNotFoundError",
    "AlmaDuplicateInvoiceError",
    "AlmaInvalidPolModeError",
    "AlmaRSRequestError",
    "AlmaRSDuplicateRequestError",
    "AlmaRSAvailabilityWarningError",
    "AlmaRSInvalidPickupLocationError",
    "AlmaRSMissingArticleFieldsError",
    "AlmaRSPatronNotAffiliatedError",
    "AlmaTimeoutError",
    "AlmaAnalyticsStalledError",
    "AlmaOperationCancelled",
    "CredentialError",
]
