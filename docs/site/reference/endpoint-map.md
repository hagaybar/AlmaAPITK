---
description: "Which Ex Libris Alma REST API endpoints AlmaAPITK wraps, and the Python method that calls each one."
---

# Endpoint map

Every operation in Ex Libris' published Alma REST API description, with the AlmaAPITK method that calls it. 110 of 304 operations are wrapped. For the rest, `client.raw_request` sends any request with the same authentication, retries and errors (see [Raw requests](../guides/raw-requests.md)).

This page is generated from the library's code and the API description committed in the repository. It follows the current `main` branch, so it can be ahead of the latest PyPI release: a method listed here may not be in the version you installed yet. Machine-readable copy: [endpoint-map.json](endpoint-map.json).

## Acquisitions

10 of 59 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/acq/currencies` | not wrapped | Retrieve currencies |
| GET | `/almaws/v1/acq/fiscal-periods` | not wrapped | Retrieve fiscal periods |
| GET | `/almaws/v1/acq/funds` | not wrapped | Retrieve funds |
| POST | `/almaws/v1/acq/funds` | not wrapped | Create Fund |
| GET | `/almaws/v1/acq/funds/{fund_id}/transactions` | not wrapped | Retrieve fund transactions |
| POST | `/almaws/v1/acq/funds/{fund_id}/transactions` | not wrapped | Create fund transactions |
| DELETE | `/almaws/v1/acq/funds/{fund_id}` | not wrapped | Delete Fund |
| GET | `/almaws/v1/acq/funds/{fund_id}` | not wrapped | Retrieve Fund |
| POST | `/almaws/v1/acq/funds/{fund_id}` | not wrapped | Fund Service |
| PUT | `/almaws/v1/acq/funds/{fund_id}` | not wrapped | Update Fund |
| POST | `/almaws/v1/acq/invoices` | `Acquisitions.create_invoice`, `Acquisitions.create_invoice_simple`, `Acquisitions.create_invoice_with_lines` | Create Invoice |
| GET | `/almaws/v1/acq/invoices/` | `Acquisitions.check_pol_invoiced`, `Acquisitions.create_invoice_with_lines`, `Acquisitions.list_invoices`, `Acquisitions.search_invoices`, `Acquisitions.test_connection` | Get Invoices |
| GET | `/almaws/v1/acq/invoices/{invoice_id}/attachments/{attachment_id}` | not wrapped | Get Invoice Attachment |
| GET | `/almaws/v1/acq/invoices/{invoice_id}` | `Acquisitions.check_invoice_payment_status`, `Acquisitions.create_invoice_with_lines`, `Acquisitions.get_invoice`, `Acquisitions.get_invoice_summary`, `Acquisitions.mark_invoice_paid` | Get Invoice |
| POST | `/almaws/v1/acq/invoices/{invoice_id}` | `Acquisitions.approve_invoice`, `Acquisitions.create_invoice_with_lines`, `Acquisitions.mark_invoice_in_erp`, `Acquisitions.mark_invoice_paid`, `Acquisitions.process_invoice_service`, `Acquisitions.reject_invoice` | Invoice Service |
| PUT | `/almaws/v1/acq/invoices/{invoice_id}` | not wrapped | Update Invoice |
| GET | `/almaws/v1/acq/invoices/{invoice_id}/attachments` | not wrapped | Get Invoice Attachments |
| POST | `/almaws/v1/acq/invoices/{invoice_id}/attachments` | not wrapped | Create Invoice Attachment |
| GET | `/almaws/v1/acq/invoices/{invoice_id}/lines` | `Acquisitions.check_pol_invoiced`, `Acquisitions.create_invoice_with_lines`, `Acquisitions.get_invoice_lines` | Get Invoice Lines |
| POST | `/almaws/v1/acq/invoices/{invoice_id}/lines` | `Acquisitions.create_invoice_line`, `Acquisitions.create_invoice_line_simple`, `Acquisitions.create_invoice_with_lines` | Create Invoice Line |
| GET | `/almaws/v1/acq/invoices/{invoice_id}/lines/{invoice_line_id}` | not wrapped | Get Invoice Line |
| PUT | `/almaws/v1/acq/invoices/{invoice_id}/lines/{invoice_line_id}` | not wrapped | Update Invoice Line |
| POST | `/almaws/v1/acq/licenses` | not wrapped | Create License |
| GET | `/almaws/v1/acq/licenses/` | not wrapped | Get Licenses |
| DELETE | `/almaws/v1/acq/licenses/{license_code}` | not wrapped | Delete License |
| GET | `/almaws/v1/acq/licenses/{license_code}` | not wrapped | Get License |
| PUT | `/almaws/v1/acq/licenses/{license_code}` | not wrapped | Update License |
| GET | `/almaws/v1/acq/licenses/{license_code}/attachments` | not wrapped | Get License Attachments |
| POST | `/almaws/v1/acq/licenses/{license_code}/attachments` | not wrapped | Create Licenses Attachment |
| DELETE | `/almaws/v1/acq/licenses/{license_code}/attachments/{attachment_id}` | not wrapped | Delete Licenses Attachment |
| GET | `/almaws/v1/acq/licenses/{license_code}/attachments/{attachment_id}` | not wrapped | Get Licenses Attachment |
| PUT | `/almaws/v1/acq/licenses/{license_code}/attachments/{attachment_id}` | not wrapped | Update License's Attachment |
| GET | `/almaws/v1/acq/licenses/{license_code}/amendments` | not wrapped | Get Licenses Amendments |
| POST | `/almaws/v1/acq/licenses/{license_code}/amendments` | not wrapped | Create License Amendment |
| DELETE | `/almaws/v1/acq/licenses/{license_code}/amendments/{amendment_code}` | not wrapped | Delete License Amendment |
| GET | `/almaws/v1/acq/licenses/{license_code}/amendments/{amendment_code}` | not wrapped | Get License For Code and Amendment |
| PUT | `/almaws/v1/acq/licenses/{license_code}/amendments/{amendment_code}` | not wrapped | Update License Amendment |
| GET | `/almaws/v1/acq/po-lines` | not wrapped | Retrieve PO-Lines |
| POST | `/almaws/v1/acq/po-lines` | not wrapped | Create PO-Line |
| DELETE | `/almaws/v1/acq/po-lines/{po_line_id}` | not wrapped | Cancel PO-Line |
| GET | `/almaws/v1/acq/po-lines/{po_line_id}` | `Acquisitions.create_invoice_line_simple`, `Acquisitions.create_invoice_with_lines`, `Acquisitions.get_fund_from_pol`, `Acquisitions.get_pol`, `Acquisitions.get_price_from_pol`, `Acquisitions.get_vendor_from_pol` | Get PO-Line |
| PUT | `/almaws/v1/acq/po-lines/{po_line_id}` | `Acquisitions.update_pol` | Update PO-Line |
| GET | `/almaws/v1/acq/po-lines/{po_line_id}/items` | `Acquisitions.get_pol_items` | Get PO-Line Items |
| POST | `/almaws/v1/acq/po-lines/{po_line_id}/items` | not wrapped | Receive New Item |
| POST | `/almaws/v1/acq/po-lines/{po_line_id}/items/{item_id}` | `Acquisitions.receive_and_keep_in_department`, `Acquisitions.receive_item` | Receive an Existing Item |
| GET | `/almaws/v1/acq/purchase-requests/` | not wrapped | Get Purchase Requests |
| DELETE | `/almaws/v1/acq/purchase-requests/{id}` | not wrapped | Delete Purchase Request |
| GET | `/almaws/v1/acq/purchase-requests/{id}` | not wrapped | Get Purchase Request |
| POST | `/almaws/v1/acq/purchase-requests/{id}` | not wrapped | Operation on Purchase Request |
| PUT | `/almaws/v1/acq/purchase-requests/{id}` | not wrapped | Update Purchase Request |
| GET | `/almaws/v1/acq/test` | not wrapped | GET Acq Test API |
| POST | `/almaws/v1/acq/test` | not wrapped | POST Acq Test API |
| GET | `/almaws/v1/acq/vendors` | not wrapped | Retrieve vendors |
| POST | `/almaws/v1/acq/vendors` | not wrapped | Create Vendor |
| DELETE | `/almaws/v1/acq/vendors/{vendorCode}` | not wrapped | Delete Vendor |
| GET | `/almaws/v1/acq/vendors/{vendorCode}` | not wrapped | Get Vendor |
| PUT | `/almaws/v1/acq/vendors/{vendorCode}` | not wrapped | Update Vendor |
| GET | `/almaws/v1/acq/vendors/{vendorCode}/invoices` | not wrapped | Get Vendor Invoices |
| GET | `/almaws/v1/acq/vendors/{vendorCode}/po-lines` | not wrapped | Get Vendor PO Lines |

## Analytics

1 of 5 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/analytics/paths` | not wrapped | Retrieve Analytics report's directory root |
| GET | `/almaws/v1/analytics/paths/{path}` | not wrapped | Retrieve Analytics report's directory path |
| GET | `/almaws/v1/analytics/reports` | `Analytics.fetch_report_rows`, `Analytics.get_report_headers` | Retrieve Analytics report |
| GET | `/almaws/v1/analytics/test` | not wrapped | GET Analytics Test API |
| POST | `/almaws/v1/analytics/test` | not wrapped | POST Analytics Test API |

## Bibliographic records and inventory

21 of 77 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/bibs` | not wrapped | Retrieve Bibs |
| POST | `/almaws/v1/bibs` | `BibliographicRecords.create_record`, `BibliographicRecords.create_record_from_fields`, `BibliographicRecords.create_record_from_pymarc` | Create record |
| GET | `/almaws/v1/bibs/authorities` | not wrapped | Retrieve Authorities |
| POST | `/almaws/v1/bibs/authorities` | not wrapped | Create Authority Record |
| DELETE | `/almaws/v1/bibs/authorities/{authority_record_id}` | not wrapped | Delete Authority Record |
| GET | `/almaws/v1/bibs/authorities/{authority_record_id}` | not wrapped | Retrieve Authority Record |
| PUT | `/almaws/v1/bibs/authorities/{authority_record_id}` | not wrapped | Update Authority Record |
| GET | `/almaws/v1/bibs/collections` | not wrapped | Retrieve Collections |
| POST | `/almaws/v1/bibs/collections` | not wrapped | Create Collection |
| DELETE | `/almaws/v1/bibs/collections/{pid}` | not wrapped | Remove a collection with no Bibs |
| GET | `/almaws/v1/bibs/collections/{pid}` | not wrapped | Retrieve Collection |
| PUT | `/almaws/v1/bibs/collections/{pid}` | not wrapped | Update Collection |
| GET | `/almaws/v1/bibs/collections/{pid}/bibs` | `BibliographicRecords.get_collection_members` | Retrieve Bibs in a collection |
| POST | `/almaws/v1/bibs/collections/{pid}/bibs` | `BibliographicRecords.add_to_collection` | Add Bib to a collection |
| DELETE | `/almaws/v1/bibs/collections/{pid}/bibs/{mms_id}` | `BibliographicRecords.remove_from_collection` | Remove Bib from a collection |
| GET | `/almaws/v1/bibs/test` | not wrapped | GET Inventory Test API |
| POST | `/almaws/v1/bibs/test` | not wrapped | POST Inventory Test API |
| DELETE | `/almaws/v1/bibs/{mmsId}/holdings/{holdingId}/items/{itemPid}/requests/{requestId}` | not wrapped | Cancel Request |
| DELETE | `/almaws/v1/bibs/{mmsId}/requests/{requestId}` | not wrapped | Cancel Title Request |
| DELETE | `/almaws/v1/bibs/{mms_id}` | `BibliographicRecords.delete_record` | Delete Bib Record |
| GET | `/almaws/v1/bibs/{mms_id}` | `BibliographicRecords.get_marc_subfield`, `BibliographicRecords.get_record`, `BibliographicRecords.get_record_marc`, `BibliographicRecords.update_marc_field` | Retrieve Bib |
| POST | `/almaws/v1/bibs/{mms_id}` | not wrapped | Operate on record |
| PUT | `/almaws/v1/bibs/{mms_id}` | `BibliographicRecords.update_marc_field`, `BibliographicRecords.update_record`, `BibliographicRecords.update_record_marc` | Update Bib Record |
| GET | `/almaws/v1/bibs/{mms_id}/booking-availability` | not wrapped | Retrieve booking availability for a Title |
| GET | `/almaws/v1/bibs/{mms_id}/e-collections` | not wrapped | Retrieve Electronic Collections for Bib record |
| GET | `/almaws/v1/bibs/{mms_id}/e-collections/{collection_id}` | not wrapped | Retrieve Electronic Collection |
| GET | `/almaws/v1/bibs/{mms_id}/holdings` | `BibliographicRecords.get_holdings` | Retrieve Holdings list |
| POST | `/almaws/v1/bibs/{mms_id}/holdings` | `BibliographicRecords.create_holding` | Create holding record |
| DELETE | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}` | not wrapped | Delete Holdings Record |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}` | `BibliographicRecords.get_holdings` | Retrieve Holdings Record |
| PUT | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}` | not wrapped | Update Holdings Record |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items` | `BibliographicRecords.get_items` | Retrieve Items list |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items` | `BibliographicRecords.create_item` | Create Item |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_id}/loans` | not wrapped | Loan By Item information |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_id}/requests` | not wrapped | Retrieve User Requests per Item |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_id}/requests/{request_id}` | not wrapped | Retrieve User Item Request |
| DELETE | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}` | not wrapped | Withdraw Item |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}` | `BibliographicRecords.get_items` | Retrieve Item and label printing information |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}` | `Acquisitions.receive_and_keep_in_department`, `BibliographicRecords.scan_in_item` | Scan-in operation on item. |
| PUT | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}` | not wrapped | Update Item information |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/booking-availability` | not wrapped | Retrieve booking availability for an Item |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/loans` | not wrapped | Create user loan |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/loans/{loan_id}` | not wrapped | Retrieve Item Loan information |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/loans/{loan_id}` | not wrapped | Action on a loan |
| PUT | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/loans/{loan_id}` | not wrapped | Change loan due date |
| GET | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/request-options` | not wrapped | Retrieve request options. |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/requests` | not wrapped | Create request for an Item |
| POST | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/requests/{request_id}` | not wrapped | Action on a request - Item |
| PUT | `/almaws/v1/bibs/{mms_id}/holdings/{holding_id}/items/{item_pid}/requests/{request_id}` | not wrapped | Update Item Request |
| GET | `/almaws/v1/bibs/{mms_id}/loans` | not wrapped | Retrieve Bib Loan information |
| GET | `/almaws/v1/bibs/{mms_id}/loans/{loan_id}` | not wrapped | Retrieve Bib Loan information for a Bib id and Loan id |
| GET | `/almaws/v1/bibs/{mms_id}/portfolios` | not wrapped | Retrieve Portfolios list |
| POST | `/almaws/v1/bibs/{mms_id}/portfolios/` | not wrapped | Create Portfolio for a Bib |
| DELETE | `/almaws/v1/bibs/{mms_id}/portfolios/{portfolio_id}` | not wrapped | Delete Portfolio for a Bib |
| GET | `/almaws/v1/bibs/{mms_id}/portfolios/{portfolio_id}` | not wrapped | Retrieve Portfolio |
| PUT | `/almaws/v1/bibs/{mms_id}/portfolios/{portfolio_id}` | not wrapped | Update Portfolio for a Bib |
| GET | `/almaws/v1/bibs/{mms_id}/reminders` | not wrapped | Retrieve a list of Reminders for BIB |
| POST | `/almaws/v1/bibs/{mms_id}/reminders` | not wrapped | Creates a Reminder for BIB |
| DELETE | `/almaws/v1/bibs/{mms_id}/reminders/{reminder_id}` | not wrapped | Delete a Reminder for BIB |
| GET | `/almaws/v1/bibs/{mms_id}/reminders/{reminder_id}` | not wrapped | Retrieve a Reminder for BIB |
| PUT | `/almaws/v1/bibs/{mms_id}/reminders/{reminder_id}` | not wrapped | Update a Reminder for BIB |
| GET | `/almaws/v1/bibs/{mms_id}/representations` | `BibliographicRecords.get_representations` | Retrieve Representations |
| POST | `/almaws/v1/bibs/{mms_id}/representations` | `BibliographicRecords.create_representation` | Create Representation |
| DELETE | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}` | not wrapped | Delete Representation |
| GET | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}` | `BibliographicRecords.get_representations` | Retrieve Representation Details |
| PUT | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}` | not wrapped | Update Representation |
| GET | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}/files` | `BibliographicRecords.get_representation_files` | Retrieve Representation Files' Details |
| POST | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}/files` | `BibliographicRecords.link_file_to_representation` | Create Representation File |
| DELETE | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}/files/{file_id}` | not wrapped | Delete Representation File |
| GET | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}/files/{file_id}` | `BibliographicRecords.get_representation_files` | Retrieve Representation File Details |
| PUT | `/almaws/v1/bibs/{mms_id}/representations/{rep_id}/files/{file_id}` | `BibliographicRecords.update_representation_file` | Update Representation File |
| GET | `/almaws/v1/bibs/{mms_id}/request-options` | not wrapped | Retrieve request options. |
| GET | `/almaws/v1/bibs/{mms_id}/requests` | not wrapped | Retrieve User Requests per Bib |
| POST | `/almaws/v1/bibs/{mms_id}/requests` | not wrapped | Create request for a Title |
| GET | `/almaws/v1/bibs/{mms_id}/requests/{request_id}` | not wrapped | Retrieve User Title Request |
| POST | `/almaws/v1/bibs/{mms_id}/requests/{request_id}` | not wrapped | Action on a request - Title |
| PUT | `/almaws/v1/bibs/{mms_id}/requests/{request_id}` | not wrapped | Update Title Request |

## Configuration and administration

35 of 68 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/conf/code-tables` | `Configuration.list_code_tables` | Retrieve Code Tables |
| GET | `/almaws/v1/conf/code-tables/{codeTableName}` | `Configuration.get_code_table` | Retrieve Code-table |
| PUT | `/almaws/v1/conf/code-tables/{codeTableName}` | `Configuration.update_code_table` | Update Code-table |
| GET | `/almaws/v1/conf/departments` | `Configuration.list_departments` | Retrieve Departments |
| GET | `/almaws/v1/conf/deposit-profiles` | `Configuration.list_deposit_profiles` | Retrieve Deposit Profiles |
| GET | `/almaws/v1/conf/deposit-profiles/{deposit_profile_id}` | `Configuration.get_deposit_profile` | Retrieve Deposit Profile |
| GET | `/almaws/v1/conf/general` | `Configuration.get_general_configuration` | Retrieve General Configuration |
| GET | `/almaws/v1/conf/integration-profiles` | not wrapped | Retrieve a list of Integration Profiles |
| POST | `/almaws/v1/conf/integration-profiles` | not wrapped | Retrieve an Integration Profile |
| DELETE | `/almaws/v1/conf/integration-profiles/{id}` | not wrapped | Delete an Integration Profile |
| GET | `/almaws/v1/conf/integration-profiles/{id}` | not wrapped | Retrieve an Integration Profile |
| PUT | `/almaws/v1/conf/integration-profiles/{id}` | not wrapped | Update an Integration Profile |
| GET | `/almaws/v1/conf/jobs` | not wrapped | Retrieve Jobs |
| GET | `/almaws/v1/conf/jobs/{job_id}` | not wrapped | Retrieve Job Details |
| POST | `/almaws/v1/conf/jobs/{job_id}` | not wrapped | Submit a manual or scheduled job |
| GET | `/almaws/v1/conf/jobs/{job_id}/instances` | not wrapped | Retrieve Job Instances |
| GET | `/almaws/v1/conf/jobs/{job_id}/instances/{instance_id}` | not wrapped | Retrieve Job Instance Details |
| GET | `/almaws/v1/conf/jobs/{job_id}/instances/{instance_id}/download` | not wrapped | Download MD import input file |
| GET | `/almaws/v1/conf/jobs/{job_id}/instances/{instance_id}/events` | not wrapped | Retrieve Job Instance Event Details |
| GET | `/almaws/v1/conf/jobs/{job_id}/instances/{instance_id}/matches` | not wrapped | Retrieve Job Matching Details |
| GET | `/almaws/v1/conf/letters` | `Configuration.list_letters` | Retrieve Letters |
| GET | `/almaws/v1/conf/letters/{letterCode}` | `Configuration.get_letter` | Retrieve Letter |
| PUT | `/almaws/v1/conf/letters/{letterCode}` | `Configuration.update_letter` | Update Letter |
| GET | `/almaws/v1/conf/libraries` | `Configuration.list_libraries` | Retrieve Libraries |
| GET | `/almaws/v1/conf/libraries/{libraryCode}` | `Configuration.get_library` | Retrieve Library |
| GET | `/almaws/v1/conf/libraries/{libraryCode}/circ-desks/` | `Configuration.list_circ_desks` | Retrieve Circulation Desks |
| GET | `/almaws/v1/conf/libraries/{libraryCode}/circ-desks/{circDeskCode}` | `Configuration.get_circ_desk` | Retrieve Circulation Desk |
| GET | `/almaws/v1/conf/libraries/{libraryCode}/locations` | `Configuration.list_locations` | Retrieve Locations |
| POST | `/almaws/v1/conf/libraries/{libraryCode}/locations` | `Configuration.create_location` | Create a Location |
| DELETE | `/almaws/v1/conf/libraries/{libraryCode}/locations/{locationCode}` | `Configuration.delete_location` | Delete Location |
| GET | `/almaws/v1/conf/libraries/{libraryCode}/locations/{locationCode}` | `Configuration.get_location` | Retrieve Location |
| PUT | `/almaws/v1/conf/libraries/{libraryCode}/locations/{locationCode}` | `Configuration.update_location` | Update a Location |
| GET | `/almaws/v1/conf/libraries/{libraryCode}/open-hours` | not wrapped | Retrieve Library Open Hours |
| GET | `/almaws/v1/conf/license-terms` | not wrapped | Retrieve License Terms |
| POST | `/almaws/v1/conf/license-terms` | not wrapped | Create License Term |
| DELETE | `/almaws/v1/conf/license-terms/{license_term_code}` | not wrapped | Delete License Term |
| GET | `/almaws/v1/conf/license-terms/{license_term_code}` | not wrapped | Retrieve License Term: |
| PUT | `/almaws/v1/conf/license-terms/{license_term_code}` | not wrapped | Update License Term |
| GET | `/almaws/v1/conf/mapping-tables` | `Configuration.list_mapping_tables` | Retrieve Mapping Tables |
| GET | `/almaws/v1/conf/mapping-tables/{mappingTableName}` | `Configuration.get_mapping_table` | Retrieve Mapping-table |
| PUT | `/almaws/v1/conf/mapping-tables/{mappingTableName}` | `Configuration.update_mapping_table` | Update Mapping-table |
| GET | `/almaws/v1/conf/md-import-profiles` | `Configuration.list_import_profiles` | Retrieve Import Profiles |
| GET | `/almaws/v1/conf/md-import-profiles/{profile_id}` | `Configuration.get_import_profile` | Retrieve Import Profile |
| POST | `/almaws/v1/conf/md-import-profiles/{profile_id}` | not wrapped | MD Import op - Deprecated |
| DELETE | `/almaws/v1/conf/open-hours` | not wrapped | Delete Open Hours |
| GET | `/almaws/v1/conf/open-hours` | not wrapped | Retrieve Open Hours |
| PUT | `/almaws/v1/conf/open-hours` | not wrapped | Update Open Hours |
| GET | `/almaws/v1/conf/printers` | `Configuration.list_printers` | Retrieve Printers |
| GET | `/almaws/v1/conf/printers/{printer_id}` | `Configuration.get_printer` | Retrieve a Printer |
| DELETE | `/almaws/v1/conf/relations` | not wrapped | Delete Relations |
| GET | `/almaws/v1/conf/relations` | not wrapped | Retrieve Relation List |
| PUT | `/almaws/v1/conf/relations` | not wrapped | Create / Replace Relations |
| GET | `/almaws/v1/conf/reminders` | not wrapped | Retrieve a list of Reminders |
| POST | `/almaws/v1/conf/reminders` | not wrapped | Create a Reminder |
| DELETE | `/almaws/v1/conf/reminders/{reminder_id}` | not wrapped | Delete a Reminder |
| GET | `/almaws/v1/conf/reminders/{reminder_id}` | not wrapped | Retrieve a Reminder |
| PUT | `/almaws/v1/conf/reminders/{reminder_id}` | not wrapped | Update a Reminder |
| GET | `/almaws/v1/conf/sets` | `Admin.list_sets`, `Admin.test_connection` | Retrieve a list of Sets |
| POST | `/almaws/v1/conf/sets` | `Admin.create_set` | Create a Set |
| DELETE | `/almaws/v1/conf/sets/{set_id}` | `Admin.delete_set` | Delete a Set |
| GET | `/almaws/v1/conf/sets/{set_id}` | `Admin.get_bib_set_members`, `Admin.get_set_info`, `Admin.get_set_members`, `Admin.get_set_metadata_and_member_count`, `Admin.get_user_set_members`, `Admin.list_sets`, `Admin.validate_user_set` | Retrieve a Set |
| POST | `/almaws/v1/conf/sets/{set_id}` | `Admin.add_members_to_set`, `Admin.remove_members_from_set` | Manage Members |
| PUT | `/almaws/v1/conf/sets/{set_id}` | `Admin.update_set` | Update a Set |
| GET | `/almaws/v1/conf/sets/{set_id}/members` | `Admin.get_bib_set_members`, `Admin.get_set_members`, `Admin.get_user_set_members` | Retrieve Set Members |
| GET | `/almaws/v1/conf/test` | not wrapped | GET Conf Test API |
| POST | `/almaws/v1/conf/test` | not wrapped | POST Conf Test API |
| GET | `/almaws/v1/conf/utilities/fee-transactions` | `Configuration.get_fee_transactions_report` | Retrieve Fine Fee Report |
| POST | `/almaws/v1/conf/workflows/{workflow_id}` | `Configuration.run_workflow` | Run Workflow |

## Courses

0 of 29 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/courses` | not wrapped | Retrieve Courses |
| POST | `/almaws/v1/courses` | not wrapped | Add a new Course |
| GET | `/almaws/v1/courses/test` | not wrapped | GET Course Test API |
| POST | `/almaws/v1/courses/test` | not wrapped | POST Course Test API |
| DELETE | `/almaws/v1/courses/{course_id}` | not wrapped | Remove Course |
| GET | `/almaws/v1/courses/{course_id}` | not wrapped | Retrieve Course |
| POST | `/almaws/v1/courses/{course_id}` | not wrapped | Enroll to course |
| PUT | `/almaws/v1/courses/{course_id}` | not wrapped | Update Course |
| DELETE | `/almaws/v1/courses/{course_id}/lists/{list_id}` | not wrapped | Delete Course Enrollment |
| GET | `/almaws/v1/courses/{course_id}/reading-lists` | not wrapped | Retrieve Reading Lists |
| POST | `/almaws/v1/courses/{course_id}/reading-lists` | not wrapped | Create a Reading List |
| DELETE | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}` | not wrapped | Remove Reading List |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}` | not wrapped | Retrieve a Reading List |
| PUT | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}` | not wrapped | Update a Reading List |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations` | not wrapped | Retrieve Citations |
| POST | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations` | not wrapped | Create Citation |
| DELETE | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}` | not wrapped | Remove Citation |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}` | not wrapped | Retrieve Citation |
| POST | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}` | not wrapped | Remove file from citation |
| PUT | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}` | not wrapped | Update Citation |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}/tags` | not wrapped | Retrieves Tags |
| PUT | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/citations/{citation_id}/tags` | not wrapped | Update Tags |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/owners` | not wrapped | Retrieve Owners |
| POST | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/owners` | not wrapped | Create Owner |
| DELETE | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/owners/{primary_id}` | not wrapped | Delete Owner |
| GET | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/owners/{primary_id}` | not wrapped | Retrieve Owner |
| PUT | `/almaws/v1/courses/{course_id}/reading-lists/{reading_list_id}/owners/{primary_id}` | not wrapped | Update Owner |
| GET | `/almaws/v1/courses/{course_id}/users` | not wrapped | Retrieve Course Enrollment |
| DELETE | `/almaws/v1/courses/{course_id}/users/{user_id}` | not wrapped | Delete Course Enrollment |

## Electronic resources

0 of 15 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/electronic/e-collections` | not wrapped | Retrieve Electronic Collections |
| POST | `/almaws/v1/electronic/e-collections` | not wrapped | Create Electronic Collection |
| DELETE | `/almaws/v1/electronic/e-collections/{collection_id}` | not wrapped | DeleteElectronic Collection |
| GET | `/almaws/v1/electronic/e-collections/{collection_id}` | not wrapped | Retrieve Electronic Collection |
| PUT | `/almaws/v1/electronic/e-collections/{collection_id}` | not wrapped | Update Electronic Collection |
| GET | `/almaws/v1/electronic/e-collections/{collection_id}/e-services` | not wrapped | Retrieve Electronic Services |
| POST | `/almaws/v1/electronic/e-collections/{collection_id}/e-services` | not wrapped | Create Electronic Service |
| DELETE | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}` | not wrapped | Delete Electronic Service |
| GET | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}` | not wrapped | Retrieve Electronic Service |
| PUT | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}` | not wrapped | Update Electronic Service |
| GET | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}/portfolios` | not wrapped | Retrieve Portfolios |
| POST | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}/portfolios/` | not wrapped | Create Electronic Portfolio |
| DELETE | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}/portfolios/{portfolio_id}` | not wrapped | Delete Electronic Portfolio |
| GET | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}/portfolios/{portfolio_id}` | not wrapped | Retrieve Portfolio |
| PUT | `/almaws/v1/electronic/e-collections/{collection_id}/e-services/{service_id}/portfolios/{portfolio_id}` | not wrapped | Update Electronic Portfolio |

## Resource-sharing partners

7 of 9 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/partners` | `ResourceSharing.list_partners` | Retrieve Partners |
| POST | `/almaws/v1/partners` | `ResourceSharing.create_partner` | Create Partner |
| GET | `/almaws/v1/partners/operation/test` | not wrapped | GET Partner Test API |
| POST | `/almaws/v1/partners/operation/test` | not wrapped | POST Partner Test API |
| DELETE | `/almaws/v1/partners/{partner_code}` | `ResourceSharing.delete_partner` | Remove Partner |
| GET | `/almaws/v1/partners/{partner_code}` | `ResourceSharing.get_partner` | Retrieve Partner |
| PUT | `/almaws/v1/partners/{partner_code}` | `ResourceSharing.update_partner` | Update Partner |
| POST | `/almaws/v1/partners/{partner_code}/lending-requests` | `ResourceSharing.create_lending_request`, `ResourceSharing.create_lending_request_from_citation` | Create lending request. |
| GET | `/almaws/v1/partners/{partner_code}/lending-requests/{request_id}` | `ResourceSharing.get_lending_request` | Retrieve lending request. |

## Users and fulfilment

36 of 42 operations wrapped.

| Verb | Path | AlmaAPITK | What it does |
|---|---|---|---|
| GET | `/almaws/v1/users` | `Users.list_users`, `Users.search_users`, `Users.test_connection` | Retrieve users |
| POST | `/almaws/v1/users` | `Users.create_user` | Create user |
| GET | `/almaws/v1/users/ME` | not wrapped | Get my details |
| GET | `/almaws/v1/users/operation/test` | not wrapped | GET User Test API |
| POST | `/almaws/v1/users/operation/test` | not wrapped | POST User Test API |
| GET | `/almaws/v1/users/staff-login-report` | not wrapped | Retrieve Staff Login Report. |
| DELETE | `/almaws/v1/users/{user_id}` | `Users.delete_user` | Delete user |
| GET | `/almaws/v1/users/{user_id}` | `Users.add_user_note`, `Users.bulk_update_emails`, `Users.get_user`, `Users.list_user_notes`, `Users.process_user_for_expiry`, `Users.process_users_batch`, `Users.remove_user_notes`, `Users.update_user_email` | Get user details |
| POST | `/almaws/v1/users/{user_id}` | not wrapped | Authenticate or refresh user |
| PUT | `/almaws/v1/users/{user_id}` | `Users.add_user_note`, `Users.bulk_update_emails`, `Users.remove_user_notes`, `Users.update_user`, `Users.update_user_email` | Update User Details |
| POST | `/almaws/v1/users/{user_id}/attachments` | `Users.upload_user_attachment` | Create User Attachment |
| GET | `/almaws/v1/users/{user_id}/attachments/{attachment_id}` | `Users.get_user_attachment` | Get User Attachment |
| GET | `/almaws/v1/users/{user_id}/deposits` | `Users.list_user_deposits` | Deposits by user id |
| POST | `/almaws/v1/users/{user_id}/deposits` | `Users.create_user_deposit` | Create deposit |
| GET | `/almaws/v1/users/{user_id}/deposits/{deposit_id}` | `Users.get_user_deposit` | Deposit by user id and deposit id |
| POST | `/almaws/v1/users/{user_id}/deposits/{deposit_id}` | `Users.perform_user_deposit_action` | Action on a deposit |
| GET | `/almaws/v1/users/{user_id}/fees` | `Users.list_user_fees` | Get user fines/fees |
| POST | `/almaws/v1/users/{user_id}/fees` | `Users.create_user_fee` | Create user fine/fee |
| POST | `/almaws/v1/users/{user_id}/fees/all` | `Users.pay_all_user_fees` | Pay user fines/fees |
| GET | `/almaws/v1/users/{user_id}/fees/{fee_id}` | `Users.get_user_fee` | Get user fine/fee |
| POST | `/almaws/v1/users/{user_id}/fees/{fee_id}` | `Users.dispute_user_fee`, `Users.pay_user_fee`, `Users.restore_user_fee`, `Users.waive_user_fee` | Pay/waive/dispute/restore user fine/fee |
| GET | `/almaws/v1/users/{user_id}/loans` | `Users.list_user_loans` | Retrieve user loans |
| POST | `/almaws/v1/users/{user_id}/loans` | `Users.create_user_loan` | Create user loan |
| GET | `/almaws/v1/users/{user_id}/loans/{loan_id}` | `Users.get_user_loan` | Loan by user id and loan id |
| POST | `/almaws/v1/users/{user_id}/loans/{loan_id}` | `Users.renew_user_loan` | Renew loan |
| PUT | `/almaws/v1/users/{user_id}/loans/{loan_id}` | `Users.update_user_loan` | Change loan due date |
| GET | `/almaws/v1/users/{user_id}/personal-data` | `Users.get_user_personal_data` | Get user - data portability |
| GET | `/almaws/v1/users/{user_id}/purchase-requests` | `Users.list_user_purchase_requests` | Retrieve user's purchase requests. |
| POST | `/almaws/v1/users/{user_id}/purchase-requests` | `Users.create_user_purchase_request` | Create Purchase Request |
| GET | `/almaws/v1/users/{user_id}/purchase-requests/{purchase_request_id}` | `Users.get_user_purchase_request` | Retrieve user's purchase request. |
| POST | `/almaws/v1/users/{user_id}/purchase-requests/{purchase_request_id}` | `Users.perform_user_purchase_request_action` | Operation on a user's purchase request. |
| GET | `/almaws/v1/users/{user_id}/requests` | `Users.create_user_rs_request`, `Users.find_user_rs_request_by_marker`, `Users.list_user_requests` | Retrieve user requests |
| POST | `/almaws/v1/users/{user_id}/requests` | `Users.create_user_request` | Create user request |
| DELETE | `/almaws/v1/users/{user_id}/requests/{request_id}` | `Users.cancel_user_request` | Cancel user request |
| GET | `/almaws/v1/users/{user_id}/requests/{request_id}` | `Users.get_user_request` | Retrieve user request |
| POST | `/almaws/v1/users/{user_id}/requests/{request_id}` | `Users.perform_user_request_action` | Action on a request |
| PUT | `/almaws/v1/users/{user_id}/requests/{request_id}` | `Users.update_user_request` | Update request |
| POST | `/almaws/v1/users/{user_id}/resource-sharing-requests` | `Users.create_user_rs_request` | Create user request for resource sharing |
| DELETE | `/almaws/v1/users/{user_id}/resource-sharing-requests/{request_id}` | `Users.cancel_user_rs_request` | Cancel user resource sharing request |
| GET | `/almaws/v1/users/{user_id}/resource-sharing-requests/{request_id}` | `Users.create_user_rs_request`, `Users.find_user_rs_request_by_marker`, `Users.get_user_rs_request` | Retrieve user's resource sharing request. |
| POST | `/almaws/v1/users/{user_id}/resource-sharing-requests/{request_id}` | `Users.perform_user_rs_request_action` | Operation on request for resource sharing. |
| GET | `/almaws/v1/users/{user_name}/leganto-notifications` | not wrapped | Retrieve user leganto notifications |

## Called but not in the API description

| Verb | Path | AlmaAPITK |
|---|---|---|
| GET | `/almaws/v1/users/{}/attachments` | `Users.list_user_attachments` |
