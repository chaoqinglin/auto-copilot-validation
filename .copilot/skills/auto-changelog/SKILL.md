# Skill: Auto-Changelog & Commit

## Description

Automatically records all code changes to this project by:
1. Updating `CHANGELOG.md` with a structured entry
2. Creating a git commit with a meaningful message
3. Optionally pushing to the remote repository

This skill ensures that every debugging session, bug fix, or feature addition
is properly documented and version-tracked, so that future Copilot sessions
(or human contributors) can quickly reconstruct the full project history.

## Triggers

Use this skill whenever:
- You have just finished fixing a bug or implementing a feature in the `auto-copilot` project
- The user says: "记录变更", "commit changes", "update changelog", "save progress"
- The user says: "done", "修复完成", "fix complete"
- At the **end of any multi-step fix** before telling the user the work is done

## Procedure

### Step 1 — Determine the change summary

Gather context about what was changed:
```
git diff --stat HEAD
git diff HEAD -- '*.py' '*.yaml' '*.md'
```

Identify:
- **Which files** were modified
- **What was the root cause** of the issue (if it was a fix)
- **What was the symptom** the user observed
- **What was the solution** applied

### Step 2 — Determine the next version number

Read the current latest version from `CHANGELOG.md`:
```
head -20 CHANGELOG.md
```

Increment the PATCH version (e.g., `0.1.2` → `0.1.3`).
- PATCH: bug fixes, config changes, small improvements
- MINOR: new stages, new features, significant refactors
- MAJOR: breaking changes to pipeline config or CLI interface

### Step 3 — Prepend a new entry to CHANGELOG.md

Insert a new section **after the `## [Unreleased]` section** and **before the
previous version entry**, using this exact format:

```markdown
## [X.Y.Z] - YYYY-MM-DD

### Fixed / Added / Changed — Short Category Title

- **One-line summary of the change**
  - **Symptom**: What the user observed (error message, wrong behavior)
  - **Root cause**: Why it happened (technical explanation)
  - **Fix**: What was done to resolve it
  - **Files**: `path/to/file1.py`, `path/to/file2.py`
```

Rules:
- Use `### Fixed` for bug fixes, `### Added` for new features, `### Changed` for refactors
- Each bullet should be self-contained — someone reading just this entry should understand the full story
- Include file paths relative to the project root
- Use Chinese in the symptom/cause/fix if the original error messages were in Chinese

### Step 4 — Stage and commit

```bash
cd C:\workspace\projects\multi-node\auto-copilot
git add -A
git commit -m "<type>(<scope>): <short summary>

<detailed description if needed>

Files changed:
- path/to/file1.py
- path/to/file2.py"
```

Commit message conventions:
- `fix(stage_run_tests): filter historical task errors by timestamp`
- `fix(stage_eval_launch): accept HTTP 403 as healthy response`
- `feat(pipeline): add _resolve() for absolute path resolution`
- `chore(changelog): update CHANGELOG.md for v0.1.3`
- `docs(skill): add auto-changelog copilot skill`

### Step 5 — Push (if remote is configured and user agrees)

```bash
git push origin master
```

Only push if the user has explicitly requested it or if the remote is set up.
Ask before pushing if unsure.

### Step 6 — Confirm to the user

Print a summary:
```
✅ Changes recorded:
   Version: 0.1.3
   Commit: abc1234 fix(stage_run_tests): filter historical task errors
   Files: 3 changed, 45 insertions(+), 12 deletions(-)
   CHANGELOG: Updated with root cause analysis
   Remote: Pushed to origin/master (or: Not pushed — run `git push` when ready)
```

## Example

After fixing a bug where the LogCollector scanned old task directories:

**CHANGELOG.md entry:**
```markdown
## [0.1.3] - 2026-02-25

### Fixed — Run Tests Stage (stage_run_tests.py)

- **Historical task directories cause false test failures**
  - **Symptom**: PBS Single test exit_code=0 but reported `failed` with 2 errors
  - **Root cause**: `LogCollector.collect_errors()` scanned all `tasks/` subdirs
    including old tasks from previous days with `"status": "failed"`
  - **Fix**: Added `since_timestamp` parameter; only scan tasks created after test start
  - **Files**: `src/utils/log_collector.py`, `src/stages/stage_run_tests.py`
```

**Git commit:**
```
fix(run_tests): filter historical task errors by timestamp

LogCollector.collect_errors() now accepts since_timestamp parameter.
Only task directories modified after the test script started are scanned,
preventing stale failures from previous runs from being counted.

Files changed:
- src/utils/log_collector.py
- src/stages/stage_run_tests.py
```

## Notes

- This skill is meant to be invoked **by the AI assistant** at the end of a fix session
- The CHANGELOG is the primary "memory" mechanism for cross-session continuity
- Git history provides the diff-level detail
- Together they allow a new Copilot session to fully reconstruct project context
  by reading `CHANGELOG.md` + `git log --oneline`
