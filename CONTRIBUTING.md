# Development

Use the recursive clone and bootstrap steps in README. Activate the virtual environment. Keep local configuration outside the repository. Do not create real logins in CI.

```sh
python -m unittest discover -s tests -v
python tests/smoke_mcp.py
```

The default tests use synthetic fixtures. The optional `python tests/smoke_mcp.py --live` requires an authorized local account and a fresh snapshot. Run only in a private terminal with an isolated COMPANION_HOME. Never attach real output to issues.

Update dependencies intentionally. Fetch the chosen revision in vendor/sustech-cli, inspect the upstream diff and notices, check out the exact commit and rebuild with npm ci there. Run tests and smoke checks before staging the gitlink. Do not run a floating submodule update in CI.

Submit small patches with tests. Include only data you are entitled to redistribute. Contributions must be compatible with [LICENSE](LICENSE).
