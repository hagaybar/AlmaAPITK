---
description: "The exceptions AlmaAPITK raises for Alma API errors, with the Alma error codes each one stands for."
---

# Exceptions

Source code: [`client/AlmaAPIClient.py`](https://github.com/hagaybar/AlmaAPITK/blob/main/src/almaapitk/client/AlmaAPIClient.py) on GitHub.

All exceptions are importable from the top-level `almaapitk` package. Catch the
base `AlmaAPIError` to handle any API failure, or a specific subclass for
targeted handling. `AlmaValidationError` (and its subclass `CredentialError`)
derive from `ValueError`.

::: almaapitk.client.AlmaAPIClient.AlmaAPIError

::: almaapitk.client.AlmaAPIClient.AlmaValidationError

::: almaapitk.client.AlmaAPIClient.AlmaAuthenticationError

::: almaapitk.client.AlmaAPIClient.AlmaRateLimitError

::: almaapitk.client.AlmaAPIClient.AlmaServerError

::: almaapitk.client.AlmaAPIClient.AlmaResourceNotFoundError

::: almaapitk.client.AlmaAPIClient.AlmaDuplicateInvoiceError

::: almaapitk.client.AlmaAPIClient.AlmaInvalidPolModeError

::: almaapitk.client.AlmaAPIClient.AlmaRSRequestError

::: almaapitk.client.AlmaAPIClient.AlmaRSDuplicateRequestError

::: almaapitk.client.AlmaAPIClient.AlmaRSAvailabilityWarningError

::: almaapitk.client.AlmaAPIClient.AlmaRSInvalidPickupLocationError

::: almaapitk.client.AlmaAPIClient.AlmaRSMissingArticleFieldsError

::: almaapitk.client.AlmaAPIClient.AlmaRSPatronNotAffiliatedError

::: almaapitk.client.AlmaAPIClient.AlmaTimeoutError

::: almaapitk.client.AlmaAPIClient.CredentialError
