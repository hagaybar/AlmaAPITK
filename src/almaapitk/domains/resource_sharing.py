"""
Resource Sharing Domain Class for Alma API
Handles resource sharing operations including lending and borrowing requests
using the Alma Partners API.

API Documentation:
https://developers.exlibrisgroup.com/alma/apis/partners/

Key Endpoints:
- POST /almaws/v1/partners/{partner_code}/lending-requests
- GET /almaws/v1/partners/{partner_code}/lending-requests/{request_id}
- GET/POST /almaws/v1/partners (list and create partners, #74)
- GET/PUT/DELETE /almaws/v1/partners/{partner_code} (one partner, #74)

Schema Reference:
https://developers.exlibrisgroup.com/alma/apis/xsd/rest_user_resource_sharing_request.xsd
"""

from typing import Any, Dict, List, Optional, Tuple

from almaapitk.client.AlmaAPIClient import (
    AlmaAPIClient,
    AlmaAPIError,
    AlmaResponse,
    AlmaValidationError,
)
from almaapitk.alma_logging import get_logger


#: Partner statuses accepted by ``GET /almaws/v1/partners?status=`` and by
#: ``partner_details.status`` (rest_partner.json ``status`` enum).
PARTNER_STATUSES = ("ACTIVE", "INACTIVE")

#: Fields of ``partner_details`` that rest_partner.json marks mandatory for
#: every partner, whatever its profile type.
_PARTNER_COMMON_REQUIRED = ("code", "name", "status", "system_type", "avg_supply_time")

#: Partner-type-specific requirements, from rest_partner.json (Ex Libris
#: schema, retrieved 2026-12-21). Maps ``profile_details.profile_type`` to
#: ``(details block key, fields of that block marked mandatory)``. A ``None``
#: block means the type has no details block. For NCIP and INNREACH only the
#: block itself is required: their mandatory-field lists depend on the
#: chosen workflow, so Alma's own ``401664`` error is left to judge them.
PARTNER_PROFILE_REQUIREMENTS: Dict[str, Tuple[Optional[str], Tuple[str, ...]]] = {
    "ART_EMAIL": ("art_email_details", ("email_address",)),
    "NCIP": ("ncip_details", ()),
    "ISO": ("iso_details", ("ill_server", "ill_port", "iso_symbol")),
    "ISO_18626": ("iso_18626_details", ("ill_server", "iso_symbol")),
    "EMAIL": ("email_details", ("email",)),
    "NCIP_P2P": ("ncip_p2p_details", ("ill_server", "partner_symbol")),
    "SLNP": (None, ()),
    "EXTERNAL_SYSTEM": (None, ()),
    "BLDSS": (
        "bldss_details",
        ("bldss_base_url", "bldss_base_account", "bldss_base_password"),
    ),
    "FULFILLMENT_NETWORK": (
        "fulfillment_network_details",
        ("fulfillment_network_customer_code",),
    ),
    "RAPID": (
        "rapid_details",
        (
            "rapid_user_name",
            "rapid_password",
            "requesting_rapid_code",
            "rapid_requesting_branch_name",
            "rapid_default_library_owner",
        ),
    ),
    "INNREACH": ("innreach_details", ()),
}


#: Path segments that mean "this level" / "one level up" (RFC 3986 5.2.4);
#: never valid as a partner code.
_DOT_SEGMENTS = frozenset({".", ".."})

_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
)


def _path_segment(value: str) -> str:
    """Percent-encode ``value`` as one URL path segment (RFC 3986).

    Every byte outside the unreserved set is encoded, so ``#``, ``?``,
    ``/`` and spaces cannot change which resource the URL names. Same result
    as ``urllib.parse.quote(value, safe="")``; written out here because
    domain modules may not import an HTTP/URL library (see
    ``tests/meta/test_domains_route_through_client.py``).
    """
    return "".join(
        chr(b) if chr(b) in _UNRESERVED else f"%{b:02X}"
        for b in value.encode("utf-8")
    )


def _code_of(value: Any) -> Any:
    """Return the code of a field Alma may send plain or wrapped.

    ``{"value": "X", "desc": ...}`` gives ``"X"``; anything else is returned
    as is.
    """
    if isinstance(value, dict):
        return value.get("value")
    return value


def _is_missing(value: Any) -> bool:
    """True when a mandatory field has no usable value.

    ``None``, empty or blank strings, and wrappers without a ``value`` count
    as missing. Numbers (including ``0``) and booleans count as present.
    """
    value = _code_of(value)
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


class ResourceSharing:
    """
    Domain class for handling Alma Resource Sharing API operations.

    Focuses on lending requests created "for a partner" using Alma's
    Resource Sharing Partners API.

    This class uses the AlmaAPIClient as its foundation for all HTTP operations.

    Attributes:
        client: AlmaAPIClient instance for making HTTP requests
        environment: Current environment (SANDBOX/PRODUCTION)
        logger: Logger instance for this domain
    """

    def __init__(self, client: AlmaAPIClient):
        """
        Initialize the ResourceSharing domain.

        Args:
            client: The AlmaAPIClient instance for making HTTP requests
        """
        self.client = client
        self.environment = client.get_environment()
        self.logger = get_logger('resource_sharing', environment=self.environment)

        self.logger.info(
            "ResourceSharing domain initialized",
            environment=self.environment
        )

    # =========================================================================
    # Validation Methods
    # =========================================================================

    def _validate_lending_request_data(
        self,
        data: Dict[str, Any],
        check_external_id: bool = True
    ) -> None:
        """
        Validate lending request data against mandatory field requirements.

        Validates that all mandatory fields are present and non-empty according
        to the Resource Sharing Request schema requirements.

        Mandatory fields for lending requests:
        - external_id: External identifier (mandatory for creation)
        - owner: Resource sharing library code
        - partner: Partner code
        - format: Request format (physical/digital)
        - citation_type: Resource type (unless mms_id is supplied)
        - title: Resource title (unless mms_id is supplied)

        Args:
            data: Request data dictionary to validate
            check_external_id: Whether to validate external_id (True for creation)

        Raises:
            ValueError: If any mandatory field is missing or invalid

        Examples:
            >>> rs._validate_lending_request_data({
            ...     "external_id": "EXT-001",
            ...     "owner": "MAIN",  # Plain string!
            ...     "partner": {"value": "PARTNER_01"},
            ...     "format": {"value": "PHYSICAL"},
            ...     "citation_type": {"value": "BOOK"},
            ...     "title": "Example Book"
            ... })
            # No exception raised - validation passed
        """
        errors = []

        # Validate external_id (mandatory for creation)
        if check_external_id:
            if not data.get('external_id'):
                errors.append("external_id is mandatory when creating a lending request")

        # Validate owner (mandatory for lending requests)
        # CRITICAL: owner is a PLAIN STRING, not wrapped (discovered 2025-12-24)
        owner = data.get('owner')
        if not owner or not isinstance(owner, str):
            errors.append(
                "owner is mandatory for lending requests "
                "(must be resource sharing library code as plain string). "
                "Example: 'AS1' or 'MAIN'"
            )

        # Validate partner (mandatory for lending requests)
        partner = data.get('partner', {})
        if not partner or not partner.get('value'):
            errors.append(
                "partner is mandatory when creating a lending request "
                "(must be partner code). "
                "Example: {'value': 'PARTNER_01'}"
            )

        # Validate format (mandatory)
        format_field = data.get('format', {})
        if not format_field or not format_field.get('value'):
            errors.append(
                "format is mandatory (e.g., physical/digital; "
                "controlled by RequestFormats code table). "
                "Example: {'value': 'PHYSICAL'}"
            )

        # Check if mms_id is supplied
        mms_id = data.get('mms_id', {}).get('value') if isinstance(data.get('mms_id'), dict) else data.get('mms_id')

        # Validate citation_type (mandatory unless mms_id is supplied)
        if not mms_id:
            citation_type = data.get('citation_type', {})
            if not citation_type or not citation_type.get('value'):
                errors.append(
                    "citation_type is mandatory when creating a lending request "
                    "unless mms_id is supplied (e.g., BOOK/JOURNAL). "
                    "Example: {'value': 'BOOK'}"
                )

            # Validate title (mandatory unless mms_id is supplied)
            if not data.get('title'):
                errors.append(
                    "title is mandatory unless mms_id is supplied. "
                    "Example: 'Introduction to Library Science'"
                )

        if errors:
            error_message = "Validation failed for lending request:\n" + "\n".join(f"  - {err}" for err in errors)
            self.logger.error(
                "Lending request validation failed",
                errors=errors,
                data_keys=list(data.keys())
            )
            raise ValueError(error_message)

        self.logger.debug("Lending request validation passed", data_keys=list(data.keys()))

    # =========================================================================
    # Lending Request Operations
    # =========================================================================

    def create_lending_request(
        self,
        partner_code: str,
        external_id: str,
        owner: str,
        format_type: str,
        title: Optional[str] = None,
        citation_type: Optional[str] = None,
        mms_id: Optional[str] = None,
        **optional_fields
    ) -> Dict[str, Any]:
        """
        Create a new lending request for a partner.

        Creates a lending request through the Alma Partners API. This represents
        a request from a partner institution to borrow material from your library.

        API Endpoint:
            POST /almaws/v1/partners/{partner_code}/lending-requests

        Mandatory Parameters:
            partner_code: Partner institution code (URL path parameter)
            external_id: External identifier for the request
            owner: Resource sharing library code (e.g., 'MAIN')
            format_type: Request format - 'PHYSICAL' or 'DIGITAL'
            title: Resource title (required unless mms_id is provided;
                may be omitted when mms_id is given)

        Optional Parameters:
            citation_type: Resource type (e.g., 'BOOK', 'JOURNAL') - required if no mms_id
            mms_id: Alma MMS ID if resource exists in your catalog
            **optional_fields: Additional fields from the schema:
                - author: str
                - isbn: str
                - issn: str
                - publisher: str
                - year: str (publication year, e.g., "2024")
                - edition: str
                - volume: str
                - issue: str
                - pages: str
                - doi: str
                - pmid: str
                - call_number: str
                - oclc_number: str
                - status: Dict[str, str] (e.g., {'value': 'REQUEST_CREATED_LEN'})
                - requested_media: str (plain string, e.g. 'PRINTED')
                - preferred_send_method: Dict[str, str]
                - pickup_location: Dict[str, str]
                - last_interest_date: str (ISO format date)
                - level_of_service: Dict[str, str]
                - copyright_status: Dict[str, str]
                - rs_note: List[Dict] (notes array - note: singular field name!)
                - And other fields per schema

        Args:
            partner_code: Partner institution code
            external_id: External identifier for this request
            owner: Resource sharing library code
            format_type: Request format (PHYSICAL/DIGITAL)
            title: Resource title; optional when mms_id is given
            citation_type: Resource type (BOOK/JOURNAL/etc.), required if no mms_id
            mms_id: Alma MMS ID if resource is in catalog
            **optional_fields: Additional optional fields

        Returns:
            Created lending request as dictionary with request_id and all fields

        Raises:
            ValueError: If mandatory fields are missing or invalid
            AlmaAPIError: If API request fails

        Examples:
            >>> # Create basic lending request
            >>> rs = ResourceSharing(client)
            >>> request = rs.create_lending_request(
            ...     partner_code="PARTNER_01",
            ...     external_id="EXT-2025-001",
            ...     owner="MAIN",
            ...     format_type="PHYSICAL",
            ...     title="Introduction to Library Science",
            ...     citation_type="BOOK",
            ...     author="Smith, John",
            ...     isbn="978-0-123456-78-9",
            ...     publisher="Academic Press",
            ...     year="2024"
            ... )
            >>> print(request['request_id'])

            >>> # Create request for known catalog item
            >>> request = rs.create_lending_request(
            ...     partner_code="PARTNER_02",
            ...     external_id="EXT-2025-002",
            ...     owner="MAIN",
            ...     format_type="DIGITAL",
            ...     title="Advanced Cataloging",
            ...     mms_id="991234567890123456",
            ...     level_of_service={"value": "Rush"}
            ... )
        """
        self.logger.info(
            "Creating lending request",
            partner_code=partner_code,
            external_id=external_id,
            owner=owner,
            format_type=format_type,
            title=title
        )

        # Build request data structure
        # CRITICAL DISCOVERY (2025-12-24): owner field format differs from schema docs!
        #   - CREATE: Send PLAIN STRING "AS1" (NOT wrapped - API rejects wrapped format)
        #   - RETRIEVE: Returns PLAIN STRING "AS1"
        #   - Schema documentation incorrectly shows wrapped format for creation
        # Other code table fields (partner, format, citation_type) are wrapped as documented.
        request_data = {
            "external_id": external_id,
            "owner": owner,  # Plain string! (API rejects wrapped format)
            "partner": {"value": partner_code},
            "format": {"value": format_type},
        }

        # title is required only when no mms_id is given (#243; the validator
        # enforces that). Sent whenever the caller passes it, empty included,
        # so callers that always pass a title send exactly what they did before.
        if title is not None:
            request_data["title"] = title

        # Add citation_type if provided
        if citation_type:
            request_data["citation_type"] = {"value": citation_type}

        # Add mms_id if provided. Plain string: the schema types it as
        # string and Alma returns it plain (#242).
        if mms_id:
            request_data["mms_id"] = mms_id

        # Add optional fields
        for field_name, field_value in optional_fields.items():
            # Handle fields that should be wrapped in dict with 'value' key
            code_table_fields = [
                # requested_media is NOT here: the schema types it as a plain
                # string (#242).
                'status', 'preferred_send_method',
                'pickup_location', 'level_of_service', 'copyright_status',
                'requested_language', 'reading_room'
            ]

            if field_name in code_table_fields and isinstance(field_value, str):
                request_data[field_name] = {"value": field_value}
            else:
                request_data[field_name] = field_value

        # Validate request data
        self._validate_lending_request_data(request_data, check_external_id=True)

        # Make API request
        endpoint = f"almaws/v1/partners/{partner_code}/lending-requests"

        try:
            self.logger.debug(
                "Sending POST request to create lending request",
                endpoint=endpoint,
                request_data_keys=list(request_data.keys())
            )

            response = self.client.post(endpoint, data=request_data)

            # Extract response data
            if isinstance(response, AlmaResponse):
                result = response.data
            else:
                result = response

            request_id = result.get('request_id', 'unknown')

            self.logger.info(
                "Lending request created successfully",
                request_id=request_id,
                partner_code=partner_code,
                external_id=external_id
            )

            return result

        except AlmaAPIError as e:
            self.logger.error(
                "Failed to create lending request",
                partner_code=partner_code,
                external_id=external_id,
                error_code=e.status_code,
                error_message=str(e)
            )
            raise

    def get_lending_request(
        self,
        partner_code: str,
        request_id: str
    ) -> Dict[str, Any]:
        """
        Retrieve a lending request by ID.

        Fetches complete details of an existing lending request from the
        Alma Partners API.

        API Endpoint:
            GET /almaws/v1/partners/{partner_code}/lending-requests/{request_id}

        Args:
            partner_code: Partner institution code
            request_id: Lending request identifier

        Returns:
            Lending request data as dictionary

        Raises:
            AlmaAPIError: If API request fails or request not found

        Examples:
            >>> rs = ResourceSharing(client)
            >>> request = rs.get_lending_request(
            ...     partner_code="PARTNER_01",
            ...     request_id="12345678"
            ... )
            >>> print(f"Title: {request['title']}")
            >>> print(f"Status: {request['status']['value']}")
            >>> print(f"Format: {request['format']['value']}")
        """
        self.logger.info(
            "Retrieving lending request",
            partner_code=partner_code,
            request_id=request_id
        )

        endpoint = f"almaws/v1/partners/{partner_code}/lending-requests/{request_id}"

        try:
            self.logger.debug(
                "Sending GET request to retrieve lending request",
                endpoint=endpoint
            )

            response = self.client.get(endpoint)

            # Extract response data
            if isinstance(response, AlmaResponse):
                result = response.data
            else:
                result = response

            self.logger.info(
                "Lending request retrieved successfully",
                request_id=result.get('request_id', 'unknown'),
                title=result.get('title', 'N/A'),
                status=result.get('status', {}).get('value', 'N/A')
            )

            return result

        except AlmaAPIError as e:
            self.logger.error(
                "Failed to retrieve lending request",
                partner_code=partner_code,
                request_id=request_id,
                error_code=e.status_code,
                error_message=str(e)
            )
            raise

    # =========================================================================
    # Partner Operations (issue #74)
    # =========================================================================

    @staticmethod
    def _validate_partner_code(partner_code: Any) -> str:
        """Return ``partner_code`` stripped, or raise if empty.

        Raises:
            AlmaValidationError: If ``partner_code`` is not a non-empty string.
        """
        if not isinstance(partner_code, str) or not partner_code.strip():
            raise AlmaValidationError("partner_code must be a non-empty string")
        code = partner_code.strip()
        if code in _DOT_SEGMENTS:
            # "." and ".." are path steps, not names: once normalised,
            # .../partners/.. would address the collection or its parent.
            raise AlmaValidationError(f"partner_code may not be {code!r}")
        return code

    @staticmethod
    def _partner_endpoint(partner_code: str) -> str:
        """Return the URL of one partner, its code encoded as one path segment.

        Without encoding, a code such as ``ABC#1`` would reach Alma as
        ``ABC`` (``#`` starts a URL fragment) and ``A/B`` as two segments.
        """
        return f"almaws/v1/partners/{_path_segment(partner_code)}"

    def _validate_partner_data(
        self, partner_data: Any, path_code: Optional[str] = None
    ) -> None:
        """Check a partner object for every field Alma marks mandatory.

        Checks the fields every partner needs (``code``, ``name``,
        ``status``, ``system_type``, ``avg_supply_time``,
        ``profile_details.profile_type``), then the details block and fields
        its profile type needs (see ``PARTNER_PROFILE_REQUIREMENTS``). All
        problems are collected and reported together.

        Args:
            partner_data: The partner object (``{"partner_details": {...},
                "contact_info": {...}, ...}``).
            path_code: For an update, the partner code in the URL; the
                body's ``partner_details.code`` must match it, because Alma
                does not let a PUT change the code.

        Raises:
            AlmaValidationError: Naming every missing or invalid field.
        """
        if not isinstance(partner_data, dict) or not partner_data:
            raise AlmaValidationError("partner_data must be a non-empty dict")
        details = partner_data.get("partner_details")
        if not isinstance(details, dict) or not details:
            raise AlmaValidationError(
                "partner_data.partner_details is mandatory and must be a dict"
            )

        errors: List[str] = []
        for field in _PARTNER_COMMON_REQUIRED:
            if field == "code":
                continue  # checked below: must be a plain string
            if _is_missing(details.get(field)):
                errors.append(f"partner_details.{field} is mandatory")

        code = details.get("code")
        if not isinstance(code, str) or not code.strip():
            errors.append("partner_details.code is mandatory and must be a non-empty string")
        elif code != code.strip():
            errors.append(
                "partner_details.code may not start or end with whitespace "
                "(it is sent to Alma as given)"
            )
        elif code in _DOT_SEGMENTS:
            errors.append(f"partner_details.code may not be {code!r}")

        status = _code_of(details.get("status"))
        if not _is_missing(status) and str(status) not in PARTNER_STATUSES:
            errors.append(
                f"partner_details.status must be one of {', '.join(PARTNER_STATUSES)}"
            )

        avg = details.get("avg_supply_time")
        if not _is_missing(avg) and (
            isinstance(avg, bool) or not str(avg).strip().isdigit()
        ):
            errors.append("partner_details.avg_supply_time must be a whole number of days")

        if path_code is not None and isinstance(code, str) and code.strip() \
                and code != path_code:
            errors.append(
                "partner_details.code must match the partner_code being updated "
                "(Alma does not allow changing a partner's code)"
            )

        profile = details.get("profile_details")
        profile_type = _code_of(profile.get("profile_type")) if isinstance(profile, dict) else None
        if _is_missing(profile_type):
            errors.append("partner_details.profile_details.profile_type is mandatory")
        elif not isinstance(profile_type, str) or profile_type not in PARTNER_PROFILE_REQUIREMENTS:
            errors.append(
                "partner_details.profile_details.profile_type must be one of "
                + ", ".join(PARTNER_PROFILE_REQUIREMENTS)
            )
        else:
            block_key, block_fields = PARTNER_PROFILE_REQUIREMENTS[profile_type]
            if block_key is not None:
                block = profile.get(block_key)
                prefix = f"partner_details.profile_details.{block_key}"
                if not isinstance(block, dict) or not block:
                    errors.append(f"{prefix} is mandatory for profile_type {profile_type}")
                else:
                    for field in block_fields:
                        if _is_missing(block.get(field)):
                            errors.append(
                                f"{prefix}.{field} is mandatory for profile_type {profile_type}"
                            )

        if errors:
            self.logger.error(
                "Partner validation failed",
                errors=errors,
                partner_code=code if isinstance(code, str) else None,
            )
            raise AlmaValidationError(
                "Validation failed for partner:\n"
                + "\n".join(f"  - {err}" for err in errors)
            )

    def list_partners(
        self,
        status: Optional[str] = None,
        limit: int = 10,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """List resource-sharing partners, one page at a time.

        Wraps ``GET /almaws/v1/partners``. Alma documents only ``limit``,
        ``offset`` and ``status`` for this endpoint, so there is no
        free-text or partner-type filter; the type is in each partner's
        ``partner_details.profile_details.profile_type``.

        Args:
            status: ``"ACTIVE"`` or ``"INACTIVE"`` (any case); ``None`` lists
                both.
            limit: Partners per page, 0-100 (Alma's range). Default 10.
            offset: Index of the first partner to return. Default 0.

        Returns:
            The partner objects on that page (empty list when none).

        Raises:
            AlmaValidationError: If ``status``, ``limit`` or ``offset`` is
                out of range.
            AlmaAPIError: On API failure.

        Example:
            >>> page = rs.list_partners(status="ACTIVE", limit=100)
            >>> codes = [p["partner_details"]["code"] for p in page]
        """
        params: Dict[str, Any] = {}
        if status is not None:
            if not isinstance(status, str) or status.strip().upper() not in PARTNER_STATUSES:
                raise AlmaValidationError(
                    f"status must be one of {', '.join(PARTNER_STATUSES)} or None"
                )
            params["status"] = status.strip().upper()
        if isinstance(limit, bool) or not isinstance(limit, int) or not 0 <= limit <= 100:
            raise AlmaValidationError("limit must be an integer from 0 to 100")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise AlmaValidationError("offset must be a non-negative integer")
        params["limit"] = limit
        params["offset"] = offset

        self.logger.info("Listing partners", status=params.get("status"),
                         limit=limit, offset=offset)
        try:
            response = self.client.get("almaws/v1/partners", params=params)
        except AlmaAPIError as e:
            self.logger.error("Failed to list partners", error_code=e.status_code,
                              alma_code=getattr(e, "alma_code", None),
                              tracking_id=getattr(e, "tracking_id", None),
                              error_message=str(e))
            raise

        data = response.data if isinstance(response, AlmaResponse) else response
        partners = (data or {}).get("partner") or []
        if isinstance(partners, dict):
            partners = [partners]
        self.logger.info("Partners listed", returned=len(partners),
                         total_record_count=(data or {}).get("total_record_count"))
        return partners

    def get_partner(self, partner_code: str) -> Dict[str, Any]:
        """Retrieve one resource-sharing partner.

        Wraps ``GET /almaws/v1/partners/{partner_code}``.

        Args:
            partner_code: The partner's code.

        Returns:
            The partner object (``partner_details``, ``contact_info``,
            ``notes``).

        Raises:
            AlmaValidationError: If ``partner_code`` is empty.
            AlmaAPIError: On API failure (Alma ``402118`` when the partner
                is not found).
        """
        code = self._validate_partner_code(partner_code)
        self.logger.info("Retrieving partner", partner_code=code)
        try:
            response = self.client.get(self._partner_endpoint(code))
        except AlmaAPIError as e:
            self._log_partner_error("Failed to retrieve partner", code, e)
            raise
        data = response.data if isinstance(response, AlmaResponse) else response
        self.logger.info("Partner retrieved", partner_code=code)
        return data

    def create_partner(self, partner_data: Dict[str, Any]) -> AlmaResponse:
        """Create a resource-sharing partner.

        Wraps ``POST /almaws/v1/partners``. The body is checked first for
        the fields Alma marks mandatory, including the details block and
        fields the partner's ``profile_type`` needs (for example
        ``iso_18626_details.ill_server`` and ``iso_symbol`` for
        ``ISO_18626``); see ``PARTNER_PROFILE_REQUIREMENTS``.

        Args:
            partner_data: The full partner object. Codes such as
                ``status`` and ``profile_type`` may be plain strings, as
                Alma's schema defines them.

        Returns:
            AlmaResponse wrapping the created partner.

        Raises:
            AlmaValidationError: If a mandatory field is missing or invalid
                (nothing is sent).
            AlmaAPIError: On API failure (e.g. ``402113`` partner already
                exists, ``411709`` same ISO symbol exists).

        Example:
            >>> rs.create_partner({
            ...     "partner_details": {
            ...         "code": "EXAMPLE_PARTNER",
            ...         "name": "Example partner library",
            ...         "status": "ACTIVE",
            ...         "system_type": {"value": "ALMA"},
            ...         "avg_supply_time": 4,
            ...         "profile_details": {
            ...             "profile_type": "EMAIL",
            ...             "email_details": {"email": "ill@example.org"},
            ...         },
            ...     },
            ... })
        """
        self._validate_partner_data(partner_data)
        code = str(partner_data["partner_details"]["code"]).strip()
        self.logger.info("Creating partner", partner_code=code)
        try:
            response = self.client.post("almaws/v1/partners", data=partner_data)
        except AlmaAPIError as e:
            self._log_partner_error("Failed to create partner", code, e)
            raise
        self.logger.info("Partner created", partner_code=code)
        return response

    def update_partner(
        self, partner_code: str, partner_data: Dict[str, Any]
    ) -> AlmaResponse:
        """Replace a resource-sharing partner's settings.

        Wraps ``PUT /almaws/v1/partners/{partner_code}``. Alma replaces the
        whole partner, so read it with :meth:`get_partner`, change the
        fields you need, and send the whole object back. The same mandatory
        fields as :meth:`create_partner` are checked, and the body's
        ``partner_details.code`` must equal ``partner_code`` (Alma does not
        let a PUT change the code).

        Args:
            partner_code: The code of the partner to update.
            partner_data: The full partner object.

        Returns:
            AlmaResponse wrapping the updated partner.

        Raises:
            AlmaValidationError: If ``partner_code`` is empty, or a
                mandatory field is missing or invalid (nothing is sent).
            AlmaAPIError: On API failure (e.g. ``402118`` partner not
                found).

        Example:
            >>> partner = rs.get_partner("EXAMPLE_PARTNER")
            >>> partner["partner_details"]["avg_supply_time"] = 6
            >>> rs.update_partner("EXAMPLE_PARTNER", partner)
        """
        code = self._validate_partner_code(partner_code)
        self._validate_partner_data(partner_data, path_code=code)
        self.logger.info("Updating partner", partner_code=code)
        try:
            response = self.client.put(self._partner_endpoint(code), data=partner_data)
        except AlmaAPIError as e:
            self._log_partner_error("Failed to update partner", code, e)
            raise
        self.logger.info("Partner updated", partner_code=code)
        return response

    def delete_partner(self, partner_code: str) -> AlmaResponse:
        """Remove a resource-sharing partner.

        Wraps ``DELETE /almaws/v1/partners/{partner_code}``. No check is
        made here for requests that still reference the partner: Alma's own
        error, if any, is raised unchanged with its code and tracking ID.

        Args:
            partner_code: The code of the partner to remove.

        Returns:
            AlmaResponse for the delete (Alma answers 204, no body).

        Raises:
            AlmaValidationError: If ``partner_code`` is empty.
            AlmaAPIError: On API failure (e.g. ``401651`` identifier not
                found).
        """
        code = self._validate_partner_code(partner_code)
        self.logger.info("Deleting partner", partner_code=code)
        try:
            response = self.client.delete(self._partner_endpoint(code))
        except AlmaAPIError as e:
            self._log_partner_error("Failed to delete partner", code, e)
            raise
        self.logger.info("Partner deleted", partner_code=code)
        return response

    def _log_partner_error(self, message: str, partner_code: str, error: AlmaAPIError) -> None:
        """Log a failed partner call with Alma's code, message and tracking ID."""
        self.logger.error(
            message,
            partner_code=partner_code,
            error_code=error.status_code,
            alma_code=getattr(error, "alma_code", None),
            tracking_id=getattr(error, "tracking_id", None),
            error_message=str(error),
        )

    # =========================================================================
    # Helper Methods
    # =========================================================================

    def get_request_summary(self, request_data: Dict[str, Any]) -> Dict[str, str]:
        """
        Extract key information from a lending request for display.

        Creates a simplified summary dictionary with the most important
        fields from a lending request response.

        Args:
            request_data: Complete lending request data dictionary

        Returns:
            Dictionary with summary information:
                - request_id: Request identifier
                - external_id: External identifier
                - title: Resource title
                - author: Resource author (if present)
                - citation_type: Resource type
                - format: Request format
                - status: Current status
                - partner: Partner code
                - owner: Owning library

        Examples:
            >>> request = rs.get_lending_request("PARTNER_01", "12345678")
            >>> summary = rs.get_request_summary(request)
            >>> print(f"{summary['title']} - {summary['status']}")
        """
        def safe_get(data: Dict, *keys, default: str = "N/A") -> str:
            """Safely extract nested dictionary values."""
            current = data
            for key in keys:
                if isinstance(current, dict):
                    current = current.get(key, {})
                else:
                    return default
            return current if current else default

        return {
            "request_id": safe_get(request_data, 'request_id'),
            "external_id": safe_get(request_data, 'external_id'),
            "title": safe_get(request_data, 'title'),
            "author": safe_get(request_data, 'author'),
            "citation_type": safe_get(request_data, 'citation_type', 'value'),
            "format": safe_get(request_data, 'format', 'value'),
            "status": safe_get(request_data, 'status', 'value'),
            "partner": safe_get(request_data, 'partner', 'value'),
            "owner": safe_get(request_data, 'owner'),  # plain string (#171)
        }

    def create_lending_request_from_citation(
        self,
        partner_code: str,
        external_id: str,
        owner: str,
        format_type: str,
        pmid: Optional[str] = None,
        doi: Optional[str] = None,
        source_type: Optional[str] = None,
        **override_fields
    ) -> Dict[str, Any]:
        """
        Create a lending request with metadata auto-populated from PubMed or Crossref.

        Fetches article metadata from PubMed (using PMID) or Crossref (using DOI)
        and creates a lending request with automatically populated citation fields.

        When source_type is specified, ONLY that source is used (no fallback).
        This is recommended when you know the identifier type upfront (e.g., from a form).

        When source_type is None, uses auto-detect mode with fallback.

        Args:
            partner_code: Partner institution code
            external_id: External identifier for this request
            owner: Resource sharing library code
            format_type: Request format (PHYSICAL/DIGITAL)
            pmid: PubMed ID (optional)
            doi: Digital Object Identifier (optional)
            source_type: Explicit source type - 'pmid' or 'doi' (optional).
                         If specified, only that source is tried (no fallback).
                         Recommended for form inputs where type is known.
            **override_fields: Additional fields to override auto-populated values

        Returns:
            Created lending request as dictionary

        Raises:
            ValueError: If neither pmid nor doi provided, or validation fails
            CitationMetadataError: If metadata fetch fails
            AlmaAPIError: If API request fails

        Examples:
            >>> # Explicit PMID source (recommended for form inputs)
            >>> request = rs.create_lending_request_from_citation(
            ...     partner_code="RELAIS",
            ...     external_id="ILL-2025-001",
            ...     owner="MAIN",
            ...     format_type="DIGITAL",
            ...     pmid="33219451",
            ...     source_type='pmid'
            ... )

            >>> # Explicit DOI source (recommended for form inputs)
            >>> request = rs.create_lending_request_from_citation(
            ...     partner_code="RELAIS",
            ...     external_id="ILL-2025-002",
            ...     owner="MAIN",
            ...     format_type="DIGITAL",
            ...     doi="10.1038/s41591-020-1124-9",
            ...     source_type='doi'
            ... )

            >>> # Auto-detect mode (backward compatible)
            >>> request = rs.create_lending_request_from_citation(
            ...     partner_code="RELAIS",
            ...     external_id="ILL-2025-003",
            ...     owner="MAIN",
            ...     format_type="DIGITAL",
            ...     pmid="33219451"
            ... )

            >>> # Override specific fields
            >>> request = rs.create_lending_request_from_citation(
            ...     partner_code="RELAIS",
            ...     external_id="ILL-2025-004",
            ...     owner="MAIN",
            ...     format_type="PHYSICAL",
            ...     doi="10.1038/s41591-020-1124-9",
            ...     source_type='doi',
            ...     title="Custom Title Override"  # Override auto-fetched title
            ... )
        """
        from almaapitk.utils.citation_metadata import enrich_citation_metadata

        self.logger.info(
            "Creating lending request with metadata enrichment",
            partner_code=partner_code,
            external_id=external_id,
            pmid=pmid,
            doi=doi,
            source_type=source_type
        )

        # Fetch metadata from PubMed or Crossref
        try:
            metadata = enrich_citation_metadata(pmid=pmid, doi=doi, source_type=source_type)
            self.logger.info(
                "Fetched citation metadata",
                source=metadata.get('source'),
                title=metadata.get('title', '')[:50]
            )
        except Exception as e:
            self.logger.error(
                "Failed to fetch citation metadata",
                pmid=pmid,
                doi=doi,
                error=str(e)
            )
            raise

        # Build request fields from metadata
        request_fields = {
            'title': metadata.get('title', ''),
            'author': metadata.get('author', ''),
            'citation_type': 'JOURNAL',  # Default for articles
            'year': metadata.get('publication_date', metadata.get('year', '')),  # Full date when available, fallback to year only
            'volume': metadata.get('volume', ''),
            'issue': metadata.get('issue', ''),
            'pages': metadata.get('pages', ''),
        }

        # Add identifiers
        if metadata.get('doi'):
            request_fields['doi'] = metadata['doi']
        if metadata.get('pmid'):
            request_fields['pmid'] = metadata['pmid']
        if metadata.get('issn'):
            request_fields['issn'] = metadata['issn']

        # Add journal as publisher AND journal_title (for article requests)
        if metadata.get('journal'):
            request_fields['publisher'] = metadata['journal']
            request_fields['journal_title'] = metadata['journal']  # Mandatory for JOURNAL citation type

        # Override with any user-provided fields
        request_fields.update(override_fields)

        # Log what we're creating
        self.logger.debug(
            "Creating lending request with enriched fields",
            enriched_fields=list(request_fields.keys()),
            overridden_fields=list(override_fields.keys()) if override_fields else []
        )

        # Create the request using standard method
        return self.create_lending_request(
            partner_code=partner_code,
            external_id=external_id,
            owner=owner,
            format_type=format_type,
            **request_fields
        )
