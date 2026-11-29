# TSA trust anchors (ADR-005)

Tokens are RFC 3161 replies for the SHA-256 `hash` of a ledger entry, stored as
`live/tsa/<seq>.<tsa>.tsr`. Verify with `volarena.timestamps.verify_token`, i.e.:

    openssl ts -verify -digest <hash> -in <tsr> -CAfile docs/tsa/<tsa>-ca.pem [-untrusted docs/tsa/<tsa>-tsa.crt]

| TSA | endpoint | CAfile | untrusted |
|---|---|---|---|
| freetsa | https://freetsa.org/tsr | `freetsa-ca.pem` (freetsa.org/files/cacert.pem) | `freetsa-tsa.crt` (freetsa.org/files/tsa.crt) |
| digicert | http://timestamp.digicert.com (HTTP only) | `digicert-ca.pem` (DigiCert Trusted Root G4, SHA-256 55:2F:7B:DC:F1:A7:AF:9E:6C:E6:72:01:7F:4F:12:AB:F7:72:40:C7:8E:76:1A:C2:03:D1:D9:D2:0A:C8:99:88) | none (the token embeds the chain via `-cert`) |

The DigiCert responder and intermediate rotate; the root G4 is the stable anchor.
