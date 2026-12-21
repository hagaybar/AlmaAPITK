# Client & Response

## AlmaAPIClient

The main HTTP client for the Alma REST API. Construct it for a given
environment, then reach an area straight from it
(`client.users.get_user("<user_primary_id>")`) or hand it to a domain class.

| Accessor | Same as |
|----------|---------|
| `client.acq` | `Acquisitions(client)` |
| `client.bibs` | `BibliographicRecords(client)` |
| `client.users` | `Users(client)` |
| `client.analytics` | `Analytics(client)` |
| `client.conf` | `Configuration(client)` |

`Admin` and `ResourceSharing` have no accessor: create them with `Admin(client)` and
`ResourceSharing(client)`.

::: almaapitk.client.AlmaAPIClient.AlmaAPIClient

## AlmaResponse

The wrapper returned by most calls. Use `.data` / `.json()` for the parsed
body and `.success` to check the outcome.

::: almaapitk.client.AlmaAPIClient.AlmaResponse

## AsyncAlmaAPIClient

The async sibling of `AlmaAPIClient`, for many calls at once. Needs
`pip install almaapitk[async]`. Guide: [Async client](../guides/async-client.md).

::: almaapitk.aio.AsyncAlmaAPIClient

## bulk_call

Run one async operation over many items, paced. Guide:
[Async client](../guides/async-client.md#one-operation-over-many-items-bulk_call).

::: almaapitk.aio.bulk_call

::: almaapitk.aio.bulk_call_async

::: almaapitk.aio.BulkResult

::: almaapitk.aio.BulkSuccess

::: almaapitk.aio.BulkError

::: almaapitk.aio.BulkCallError
