# Operations and safety

- Planning/analytics only. SarfWazn never holds, transmits or
  converts money, never asks for recipient identity, account numbers
  or credentials, and stores none.
- Prices are published quarterly snapshots, not live quotes; every
  plan output carries that warning in English and Arabic.
- Auth: set SARFWAZN_TOKEN for the API; console is read-only.
  Put the service behind your own TLS/reverse proxy for exposure.
- Snapshots are immutable and fingerprinted; rollback = select the
  previous snapshot. Audit log records snapshot/job events.
- Runbook: ingest new RPW quarter -> verify corridor counts and SDG
  summary against the RPW report -> publish snapshot -> spot-check
  three corridors by hand. Incident: bad snapshot -> revert id,
  plans already issued carry their snapshot period.
- Compliance note: advice/analytics positioning avoids money-
  transmission licensing; anyone adding execution must obtain their
  own licences and legal advice. Sanctions/AML screening of actual
  transfers remains the executing provider's duty.
- Limits: amount extrapolation beyond $500, lambda is a household
  judgement, thin Yemen coverage, no field pilot yet.
