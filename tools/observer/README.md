# Independent native read-only observation, staged authority migration

The original directory/readback/censor and artifact collectors and their test
fixtures are ported from protected MID Stable v0.9.85.614
`8f4f15d8382f4a8604540bfd4fb8992c113df98b`. This is not a change to the
scientific producer, immutable snapshot codec or publisher authority.

The Data issuer is `MeteoMartini/MID-Data` and the status schema is
`mid.data.ruc.observer-execution.v1`. Its GitHub event, checkout, actual
protected Data Main and executing workflow SHA must be identical. No MID
Main/Stable check, clone, app build, deploy or write. Archive accepts only
original Data workflow runs and exact ZIP SHA-256 from the GitHub API. Valid
public pointers or directory listings are never original GRIB/EPS proof,
exact first availability, client adoption or a production SLO. The old MID
issuer and historical records remain distinct, not rewritten or merged.

**Activation fence:** Existing MID observer and archive schedules remain
unchanged. These two workflows are limited to manual dispatch after reviewed
protected Data integration; no new schedule or credentials. Verify native
original directory sample and public Data/Worker readback, authentic run,
attempt/digest, archive and missing/failed paths, including during an actual
MID application Main/Stable divergence. Check replacement coverage before
moving the same existing observer cron (3,18,33,48) and archive cron (27 5 UTC)
under controlled handoff; avoid a persistent duplicate schedule. Preserve old
original archive history and keep status coverage explicit across the issuer
change. Do not combine old and new artifacts under one issuer or claim 168h
coverage before enough actual qualified observations. Stop at HOLD if coverage
or authority is unverified. No D2 signing/producer changes in this package.

The existing required `tests` job additionally runs the native observer suite
on pull requests. Its PR-only concurrency key does not take the production
`mid-data-pages` lease. Every non-PR publication retains exactly the original
lease, environment, approvals and original Full/Fast admission. This branch is
not a production publisher authorization: MID's promoted publisher authority
currently pins the exact protected Data Main SHA. **Do not merge** before a
coordinated, original-evidenced publisher SHA authorization/re-admission (or
qualified replacement authority); otherwise a new Fast issuer may not be
accepted by the deployed MID Worker. No stale receipt relabeling or gate waiver.
