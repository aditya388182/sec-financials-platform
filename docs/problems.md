# Problem types

Every API error is RFC 9457 Problem Details (`application/problem+json`) with `type`, `title`, `status`, `detail`,
`instance`, a stable `code` and the `request_id` (also in the `X-Request-Id` header). The `type` links to a section here.

## validation-failed
400. One or more parameters are invalid; `errors` lists each `{field, message}`. A modified or foreign `cursor` is reported here.
## not-found
404. No endpoint at this path.
## company-not-found
404. The ticker or CIK is not in the universe.
## value-not-found
404. No value for that metric and period end.
## malformed-body
400. The request body is not valid JSON for the endpoint.
## invalid-api-key
401. The `X-API-Key` header is not an active key.
## rate-limited
429. Over the per-minute limit (60 per IP anonymous, 600 per key). `Retry-After` and `retry_after_seconds` say when to retry.
## key-limit
429. At most 3 keys per IP address per day. `Retry-After` says when the oldest one leaves the window.
## method-not-allowed
405.
## unsupported-media-type
415. Send `application/json`.
## internal-error
500. Something went wrong; no internal detail is returned. Quote the `request_id`.
