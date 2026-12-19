---
description: Run offline pytest suite and CLI dry-run validation
---
Run pytest -q and python -m src.cli run --dry-run.
If any test or schema validation fails, fix only the failing code and re-run until green.
Report a 3-line summary of results. Do not explain unchanged files.
