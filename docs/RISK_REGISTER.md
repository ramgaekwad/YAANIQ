# Risk register

Initial assessment for the proposed prototype. All risks are open. Owners follow the [team split](TEAM_RESPONSIBILITIES.md). Review at each milestone and record evidence before closing a risk.

| ID | Priority | Failure and trigger | Owner | Mitigation and evidence |
| --- | --- | --- | --- | --- |
| K01 | High | Unsupported vehicle receives plausible SoH | A | Validate inputs and profile combinations. Pass T02 and document held-out results. |
| K02 | High | Model or dataset source cannot be established | A | Verify provenance and reuse rights. Use fixtures until the artifact is trusted. Record hashes and environment. |
| K03 | High | Two drivers receive the same unit | A | Database exclusion constraint and transactional checks. Pass T07 and T09. |
| K04 | High | Public results expose a home address | B | Coarse map pins and distance bands, participant-only detail, payload and log inspection in T04 and T12. |
| K05 | High | Stale listing or inaccurate range leaves no usable option | B | Expire stale listings, recheck at acceptance and show alternate results. Keep reachability claims disabled. Pass T05 and T11. |
| K06 | High | Incorrect physical installation or uncontrolled session | Both | Keep hardware simulated. Require qualified site assessment and documented equipment validation before field use. |
| K07 | High | Repeated settlement or disputed metering | A | Keep demo amounts simulated. Separate measured and estimated energy. Verify provider reconciliation in T14. |
| K08 | High | Commercial arrangement or data handling lacks review | Both | Before real listings, document local utility and commercial review, provider support, consent, retention and deletion decisions. |
| K09 | Medium | Scope overwhelms two contributors | Both | Review delivery weekly. Defer extensions if the first booking path slips. |
| K10 | Medium | Map provider outage or usage restrictions | B | Keep seeded list view usable independently. Confirm provider terms and attribution before external use. |

## Pilot decision

A successful software demo does not authorize a real pilot. Record the proposed site, responsible reviewers, unresolved risks, evidence links, rollback contact and decision date. Defer affected functionality when critical evidence is missing. Do not assume a payment hold, tariff arrangement or verification process is supported until reviewed for the chosen deployment.
