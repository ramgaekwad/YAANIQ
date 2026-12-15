# Team responsibilities

Proposed ownership for two contributors. Choose roles by interest and availability at kickoff. A and B are placeholders.

| Area | Lead | Review partner | First handoff |
| --- | --- | --- | --- |
| Model and Python adapter | A | B | Frozen inputs and expected outputs |
| FastAPI, database and transactions | A | B | Request examples, migration and seed command |
| Web client, mobile layout and accessibility | B | A | Driver and host screens with error states |
| Map and station fixtures | B | A | Shared station IDs, freshness and connector examples |
| End-to-end demonstration | B | A | Repeatable walkthrough using fresh accounts |
| Release and rollback rehearsal | A | B | Verified recovery steps and test report |

## Working agreement

1. Pick work from the [backlog](DEVELOPMENT_ROADMAP.md). Use a short branch such as `vg-03/profile-states` and include the relevant requirement and test IDs in the pull request.
2. For a contract change, update [examples](API_CONTRACTS.md) and fixtures together. The reviewer checks how the other side handles failure before merging.
3. At each weekly review, start with a working demonstration. Record failed tests, changes to risks and the next smallest integration goal.
4. Rotate the demo operator. Each contributor should be able to start the other person's work from the written setup instructions.

## Definition of done

- [ ] Acceptance criterion exercised with a normal and a failure case.
- [ ] Relevant automated tests and manual checks recorded with the commit.
- [ ] No real home addresses, identity documents, credentials or private telemetry in fixtures or logs.
- [ ] Database changes include a tested recovery path.
- [ ] Other contributor reviewed the change and can reproduce the result.
