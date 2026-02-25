# Agent Instructions — PBS Auto-CI Pipeline

## Session Startup (REQUIRED)

Before doing ANY work in this project, restore context by running:

```bash
cat CHANGELOG.md          # Full history of changes and fixes
git log --oneline -20     # Recent commits
git status                # Uncommitted changes
```

## After Every Fix (REQUIRED)

After completing any bug fix, feature, or refactor, invoke the **auto-changelog**
skill at `.copilot/skills/auto-changelog/SKILL.md`:

1. Update `CHANGELOG.md` with a new version entry (symptom → root cause → fix)
2. `git add -A && git commit` with a conventional commit message
3. Optionally `git push origin master`

## Key Files

| File | Purpose |
|------|---------|
| `CHANGELOG.md` | Full history of all changes with root cause analysis |
| `config/pipeline_config.yaml` | All pipeline configuration (paths, commands, thresholds) |
| `src/pipeline.py` | Main orchestrator — state machine driving all stages |
| `src/stages/stage_*.py` | Individual pipeline stages |
| `src/models.py` | Pydantic data models |
| `.copilot/skills/auto-changelog/SKILL.md` | Auto-commit + changelog skill |
| `.github/copilot-instructions.md` | Detailed project context for Copilot |

## Common Pitfalls

1. **Relative paths**: Always use `self._resolve(path)` — NEVER raw `Path("../foo")`
2. **Windows encoding**: Always set `PYTHONIOENCODING=utf-8` in subprocess env
3. **Health check**: HTTP 403 = running, ConnectError = not running
4. **Task scanning**: Always pass `since_timestamp` to `LogCollector.collect_errors()`
5. **Agent readiness**: Check agents before running group tests
