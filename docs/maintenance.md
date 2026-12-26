# Maintaining one installation

Use a dedicated, user-only COMPANION_HOME outside Git (default ~/.sustech-companion). Keep config.toml, data and backups private. Stop other clients and sync operations first. Commands below use the installed companion entry point.

## Legacy SQLite import

1. Back up the original Skill, client registration, databases and material folders separately. Keep the original login profile. Configure the current term, courses, mail and project mappings in the new home. Leave its data directory empty. Do this **before** setup or queries that create a cache.
2. Run `companion migrate --from "/absolute/legacy-root"`. This checks the logged-in account's matching term database and courseware manifest. It does not scan other accounts or import credentials. Review counts.
3. Repeat with `--confirm`. The importer requires an empty destination and a plaintext profile. It takes a rescue snapshot, copies SQLite using the backup API, verifies history and mail cursors, and rebuilds the association baseline when configured. Other terms stay in the original directory. The legacy root is never a restore target.
4. Run `companion doctor --full` and check coverage separately from cache readiness. Run `companion sync` on demand. For changed mail filters follow the [adapter instructions](adapters.md).
5. Point the client's private server to the absolute environment executable with argument `mcp`. Keep a single registration. Link the client's Skill directory to the checkout's skills/sustech-companion (Windows directory junction or POSIX symlink). Move any existing Skill to a private backup before linking. Restart the client. To revert, restore the saved registration and original Skill and use the original data.

## Backup and recovery

- `companion backup` prints a timestamp ID. It includes the whole data tree and config.toml, including personal mapping details. It excludes the OS keyring, login, application and client registrations. Store independent protected backups as well.
- `companion restore ID` checks the manifest, home and SQLite files. A hash check detects accidental damage. Only restore trusted snapshots. Add `--confirm` to replace **all** profile data and configuration, including other terms. A new rescue ID is printed first. Recovery requires the same home. Encrypted files are copied as opaque bytes and require their original keyring. Backups survive cache clearing.
- `companion upgrade --to vX.Y.Z` fetches tags from your trusted origin. Omit the tag for the highest stable version. Only a clean main checkout and a fast-forward on origin/main with unchanged dependencies, bootstrap and vendor revision qualify. Review the target before adding `--confirm`, which runs candidate tests, snapshots data and updates the checkout. Restart clients. Re-run bootstrap to refresh package metadata. For changed dependencies or source bundles install a fresh copy and test with a separate home first. No scheduler is installed.
