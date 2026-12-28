# Review: chore/repo-pointer-fork

**Verdict: APPROVE** (non-blocking findings below)

Stated purpose: point README issue link at canonical repo `Svagtlys/octave-pi` (old
`Svagtlys/Octave` kept as `upstream` remote).

## What the diff actually contains

`develop..branch` = 3 commits, but only the top one is this branch's work:

- `38c9524` README link change — **the** purpose of this branch.
- `b758eb2` drain record (deletes `.github/workflows/auto-unblock.yml` +
  `project-automation.yml`, updates `docs/WORKFLOW.md`) — pre-existing on
  `pi-runtime`, which this branch was cut from; not new work by the branch.
- `a367ef5` merge of `develop` into `pi-runtime` — bookkeeping.

Merge into `develop` is conflict-free (branch already contains develop tip
`8dae43d`).

## Findings

1. **Correctness — pass.** `README.md:69` now links
   `https://github.com/Svagtlys/octave-pi/issues`; matches the `origin` remote,
   URL verified live (HTTP 200). Old URL also still 200, consistent with
   "old repo kept as upstream". One user-facing link, as stated.
2. **Scope — note (info).** The develop-diff bundles the pre-existing pi-runtime
   drain work (workflow deletions + WORKFLOW.md). Not author scope creep; it is
   consistent with the "Drain" checklist item in WORKFLOW.md itself, and
   verified: `.github/workflows/` on the branch contains exactly `ci.yml` +
   `publish.yml` as the updated doc claims. Human should still eyeball it since
   it lands on develop with this merge.
3. **Test sufficiency — N/A.** Docs + CI-workflow config only; no code touched,
   gate (`pytest`/`vitest`/`tsc`) not affected by these files.
4. **Security/permissions — net positive, one cleanup (low).** Deleting the
   two workflows removes an `issues: write` CI job and a CI install of a
   third-party `gh` extension (`valeriobelli/gh-milestone`), and stops use of
   the `PROJECT_PAT` secret — no in-repo refs to `PROJECT_PAT` remain.
   **Follow-up (out of repo):** delete the now-orphaned `PROJECT_PAT` secret in
   GitHub repo settings (and consider rotating the PAT itself).
5. **Doc sync — gap (low, non-blocking).** Other live refs to
   `Svagtlys/Octave` remain:
   - `.agents/skills/start-work-item/SKILL.md:3,25,36,99-100,104`
   - `.agents/skills/finish-work-item/SKILL.md:182,194,205,208,214-217,230,249,271`
     These run live `gh` commands against the old repo — works today (repo
     still exists) but targets the non-canonical repo. Per one-item-per-branch
     they belong in a follow-up `chore/*` branch, not bundled here.
   - `plans/2026-09-25-issue-concurrent-tool-execution.md:5,9` — historical
     plan doc; leave as-is.
6. **Nit (info).** `docs/WORKFLOW.md:67` dates the drain "done 2027-01-08"
   while the commit is dated 2026-12-28. Matches the pre-existing doc-header
   convention (develop's WORKFLOW.md already carries 2027-01-08), so no action —
   just don't let the doc dates drift further.

## SPOT-CHECKS

Human: (1) the two workflow deletions are permission-reducing but change CI
behavior — confirm you're happy retiring the ready-for-agent loop as recorded in
WORKFLOW.md; (2) delete/rotate the orphaned `PROJECT_PAT` secret in GitHub repo
settings; (3) note the skill-file repo refs (finding 5) for a follow-up chore
branch. Everything else ships on green gate + this review.
