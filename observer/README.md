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

**Activation fence (temporary handoff, not production admission):** Existing
MID observer and archive schedules remain authoritative during native manual
qualification. Their exact original cron values are transferred together
only on qualified protected Data Main after the dynamic authority and
consumer gates. During the transition, native scheduled runs issue a separate
native standby/ready decision artifact; no DWD/Pages/Worker measurement or
scientific archive runs while either exact legacy workflow is active or a
legacy run remains nonterminal. Before returning ready, the handoff verifies both original native manual observer/archive runs and the exact current protected Data SHA’s successful dynamic Full/Fast publisher authority, lane, original deployment, public byte and browser gates with attempt-bound artifact IDs and digests. Older heads, static profiles, probes, partial inventories, missing or expired original evidence fail closed. These are provenance checks, not a substitute for independent public byte and archival content qualification. The existing job token is scoped to read-only Actions metadata; no unauthenticated fallback. Re-bind the exact run decision and recheck both old workflow states and all nonterminal inventories immediately before each native measurement or archive collection; abort on drift. HTTP errors, foreign identity, unknown state,
partial run inventory or state drift fail closed. No new credential, write permission, scheduler, new cadence or production publication is added; the observer job adds only existing-scoped Actions:read for authenticated evidence. A successful standby run is
not an observation or substitute for proof of coverage.

Workflow-run qualification reads complete pages of 100, up to GitHub's filtered
search limit of 1,000 runs. Every page must retain the original total, expected
length and unique valid IDs; duplicates across pages or a changed final
first-page read fail closed without retry. A result above 1,000 remains HOLD
and requires a separately reviewed discovery design. Job/artifact inventories
and original run/attempt, lane, issuer, source, digest and expiry checks remain
unchanged. This fixes the single-page discovery ceiling, not missing native
qualification or production authority. Original failure 50552605486/1 (job
155984841561) is retained. Local observer regression: 183 tests passed;
native CI, protected merge/profile readmission and new exact-head manual and
scheduled coverage remain separate requirements before operative acceptance.

Before either legacy trigger is retired, independently verify exact protected
native manual observer and archive artifacts, natural paired standby trigger
evidence, source/profile admission and current original data freshness.
Explicitly coordinate one owner for both trigger changes; verify both old
states and all outstanding runs after retirement. Obtain actual new scheduled
observer and archive original evidence (manual fallback if necessary is
separate). Never re-enable legacy triggers while native measurement is
enabled: HOLD, safely disable the new schedules first if rollback is required.
After new native coverage is verified, remove this temporary cross-repository
read dependency through a separately qualified protected Data change.
Historical old and new artifacts retain distinct issuers; never claim an
SLO from standby or missing observations. No D2 signing/producer changes in
this package.

The existing required `tests` job additionally runs the native observer suite
on pull requests. Its PR-only concurrency key does not take the production
`mid-data-pages` lease. Every non-PR publication retains exactly the original
lease, environment, approvals and original Full/Fast admission. This branch is
not a production publisher authorization: MID's promoted publisher authority
currently pins the exact protected Data Main SHA. **Do not merge** before a
coordinated, original-evidenced publisher SHA authorization/re-admission (or
qualified replacement authority); otherwise a new Fast issuer may not be
accepted by the deployed MID Worker. No stale receipt relabeling or gate waiver.

## Profile-authority handover

This observer root is physically outside all production `tools/` source and
test discovery. The exact signed Data caller SHA remains in every Fast proof.
The new source proof includes the raw Git commit and raw root tree; the
independent MID verifier recomputes their Git identities and the canonical
SHA-256 of every root entry except the isolated `observer/` tree and regular
`README.md`. All executable workflows, production tools and policy root
entries remain pinned transitively. Observer workflow changes (including the
actual cron transfer) must correspond to an explicitly qualified profile.
No arbitrary repository or branch allowlist. Publication and producer dispatch
verify the promoted profile; the existing Cloudflare watchdog can verify the
same profile from authenticated GitHub commit/tree readback without a new
credential or scheduler. Keep the old exact pin during handover. Never merge
this candidate until the app-side profile verifier, Installer and worker have
actually been promoted and original existing Fast evidence is read back.
Then qualify current native Full/Fast, public bytes/old-client and archive,
including both watchdog paths; only after those gates move the observer
schedules and retire historical authority as specified above. A production
profile change that is not already authorized remains fail-closed.
