# =============================================================================
# almaapitk - Public API Surface (API Contract v0.2.0)
# =============================================================================
#
# This is the ONLY supported public API surface for the AlmaAPITK package.
# All consumer code should import from this module only.
#
# USAGE:
#     import almaapitk
#     client = almaapitk.AlmaAPIClient('SANDBOX')
#
#     # Or import specific symbols:
#     from almaapitk import AlmaAPIClient, AlmaAPIError
#
#     # Domain classes (new in v0.2.0):
#     from almaapitk import Admin, Users, Acquisitions
#
# PUBLIC API (__all__):
#   Core:
#   - __version__: Package version string
#   - AlmaAPIClient: Main API client for Alma interactions
#   - AlmaResponse: Response wrapper with .data, .json(), .success properties
#   - AlmaAPIError: Base exception for API errors
#   - AlmaValidationError: Exception for validation failures
#   - AsyncAlmaAPIClient: async client for GET/POST/PUT/DELETE (almaapitk[async])
#   - bulk_call / bulk_call_async: one operation over many items, paced (#283)
#
#   Domains (new in v0.2.0):
#   - Admin: Set management (BIB_MMS and USER sets)
#   - Users: User management and email operations
#   - BibliographicRecords: Bibliographic record operations
#   - Acquisitions: Invoice management and POL operations
#   - ResourceSharing: Lending/borrowing requests via Partners API
#
#   Personal-data mask (issue #256):
#   - redact(obj): masked copy of a record / list / string
#   - redact_text(str): masked copy of a string
#
# INTERNAL (not part of public API - may change without notice):
#   - src.client.* - Use almaapitk.AlmaAPIClient instead
#   - src.domains.* - Use almaapitk domain classes instead
#   - src.utils.* - Utility modules (project-level, not part of public API)
#   - src.alma_logging.* - Logging infrastructure (internal)
#
# MIGRATION:
#   If you currently import from internal modules, please migrate:
#     OLD: from src.client.AlmaAPIClient import AlmaAPIClient
#     NEW: from almaapitk import AlmaAPIClient
#
#     OLD: from src.domains.admin import Admin
#     NEW: from almaapitk import Admin
#
#     OLD: from src.domains.acquisition import Acquisitions
#     NEW: from almaapitk import Acquisitions
#
# IMPLEMENTATION NOTE:
#   This module uses lazy imports via the _internal namespace to decouple the
#   public API from the internal implementation layout. The actual class loading
#   happens on first attribute access, avoiding circular import issues with
#   stdlib logging.
#
# =============================================================================

# Resolved at import-time from the installed distribution's metadata so
# this string is *always* in sync with pyproject.toml. The hardcoded
# previous value drifted (shipped as "0.3.1" inside the 0.4.2 wheel);
# tests/test_version.py guards against the same regression.
from importlib.metadata import version as _pkg_version, PackageNotFoundError as _PackageNotFoundError

try:
    __version__ = _pkg_version("almaapitk")
except _PackageNotFoundError:  # pragma: no cover — only fires when running from a non-installed tree
    __version__ = "0.0.0+unknown"

__all__ = [
    # Package metadata
    "__version__",
    # Core client and response
    "AlmaAPIClient",
    "AlmaResponse",
    "AlmaAPIError",
    "AlmaValidationError",
    # Async client (issue #282; needs the ``async`` extra to construct)
    "AsyncAlmaAPIClient",
    # Bulk runner over the async client (issue #283)
    "bulk_call",
    "bulk_call_async",
    "BulkResult",
    "BulkSuccess",
    "BulkError",
    "BulkCallError",
    # Typed AlmaAPIError subclasses (issue #9)
    "AlmaAuthenticationError",
    "AlmaRateLimitError",
    "AlmaServerError",
    "AlmaResourceNotFoundError",
    "AlmaDuplicateInvoiceError",
    "AlmaInvalidPolModeError",
    # Resource-sharing create outcomes (issue #198)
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
    # Domain classes
    "Admin",
    "Users",
    "BibliographicRecords",
    "Acquisitions",
    "ResourceSharing",
    "Analytics",
    "Configuration",
    # Domain helpers
    "build_alma_bib_xml",
    "build_user_rs_request",
    # Utilities
    "TSVGenerator",
    "CitationMetadataError",
    # Personal-data mask (issue #256)
    "redact",
    "redact_text",
]

# Lazy import implementation to avoid circular import at module load time
# The actual imports happen on first attribute access
_lazy_imports = {
    # Core
    "AlmaAPIClient": ("almaapitk._internal", "AlmaAPIClient"),
    "AlmaResponse": ("almaapitk._internal", "AlmaResponse"),
    "AlmaAPIError": ("almaapitk._internal", "AlmaAPIError"),
    "AlmaValidationError": ("almaapitk._internal", "AlmaValidationError"),
    # Async client (issue #282). The module imports without aiohttp.
    "AsyncAlmaAPIClient": ("almaapitk.aio", "AsyncAlmaAPIClient"),
    # Bulk runner (issue #283)
    "bulk_call": ("almaapitk.aio", "bulk_call"),
    "bulk_call_async": ("almaapitk.aio", "bulk_call_async"),
    "BulkResult": ("almaapitk.aio", "BulkResult"),
    "BulkSuccess": ("almaapitk.aio", "BulkSuccess"),
    "BulkError": ("almaapitk.aio", "BulkError"),
    "BulkCallError": ("almaapitk.aio", "BulkCallError"),
    # Typed AlmaAPIError subclasses (issue #9)
    "AlmaAuthenticationError": ("almaapitk._internal", "AlmaAuthenticationError"),
    "AlmaRateLimitError": ("almaapitk._internal", "AlmaRateLimitError"),
    "AlmaServerError": ("almaapitk._internal", "AlmaServerError"),
    "AlmaResourceNotFoundError": ("almaapitk._internal", "AlmaResourceNotFoundError"),
    "AlmaDuplicateInvoiceError": ("almaapitk._internal", "AlmaDuplicateInvoiceError"),
    "CredentialError": ("almaapitk._internal", "CredentialError"),
    "AlmaInvalidPolModeError": ("almaapitk._internal", "AlmaInvalidPolModeError"),
    "AlmaRSRequestError": ("almaapitk._internal", "AlmaRSRequestError"),
    "AlmaRSDuplicateRequestError": ("almaapitk._internal", "AlmaRSDuplicateRequestError"),
    "AlmaRSAvailabilityWarningError": ("almaapitk._internal", "AlmaRSAvailabilityWarningError"),
    "AlmaRSInvalidPickupLocationError": ("almaapitk._internal", "AlmaRSInvalidPickupLocationError"),
    "AlmaRSMissingArticleFieldsError": ("almaapitk._internal", "AlmaRSMissingArticleFieldsError"),
    "AlmaRSPatronNotAffiliatedError": ("almaapitk._internal", "AlmaRSPatronNotAffiliatedError"),
    "AlmaTimeoutError": ("almaapitk._internal", "AlmaTimeoutError"),
    "AlmaAnalyticsStalledError": ("almaapitk._internal", "AlmaAnalyticsStalledError"),
    "AlmaOperationCancelled": ("almaapitk._internal", "AlmaOperationCancelled"),
    # Domains
    "Admin": ("almaapitk._internal", "Admin"),
    "Users": ("almaapitk._internal", "Users"),
    "BibliographicRecords": ("almaapitk._internal", "BibliographicRecords"),
    "Acquisitions": ("almaapitk._internal", "Acquisitions"),
    "ResourceSharing": ("almaapitk._internal", "ResourceSharing"),
    "Analytics": ("almaapitk._internal", "Analytics"),
    "Configuration": ("almaapitk._internal", "Configuration"),
    # Domain helpers
    "build_alma_bib_xml": ("almaapitk.domains.bibs", "build_alma_bib_xml"),
    "build_user_rs_request": ("almaapitk.domains.users", "build_user_rs_request"),
    # Utilities
    "TSVGenerator": ("almaapitk.utils.tsv_generator", "TSVGenerator"),
    "CitationMetadataError": ("almaapitk.utils.citation_metadata", "CitationMetadataError"),
    # Personal-data mask (issue #256)
    "redact": ("almaapitk.redaction", "redact"),
    "redact_text": ("almaapitk.redaction", "redact_text"),
}

_loaded = {}


def __getattr__(name):
    """Lazy import handler for public API symbols."""
    if name in _lazy_imports:
        if name not in _loaded:
            module_path, attr_name = _lazy_imports[name]
            import importlib
            module = importlib.import_module(module_path)
            _loaded[name] = getattr(module, attr_name)
        return _loaded[name]
    raise AttributeError(f"module 'almaapitk' has no attribute '{name}'")
