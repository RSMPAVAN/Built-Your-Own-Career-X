# ROLLBACK.md — The Encounter

- **A plugin or skill:** each was added in its own commit → `git revert <hash>` (hashes in DIFFS.md / DEPENDENCIES.md).
- **A milestone:** `git revert` the `feat(mX): …` commits listed in DIFFS.md.
- **Data:** restore `data/encounter.db` and `library/` from the nightly iCloud backup (§16.2, from M2).
- **Locked assets:** never edited in place; compare against hashes in CONSTRAINTS.md.
