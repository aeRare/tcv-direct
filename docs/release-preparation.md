# Release preparation

The `0.2.0b1` private beta is based on the `0.2.0a29` runtime. See [Beta 1 release notes](release-notes/0.2.0b1.md) for scope and known limits. Keep maintainer and publication decisions separate from the application's runtime configuration.

## Prepare a candidate

1. Review the exact source revision, including the README, installation guide and dependency inventory. Check that credentials, Wi-Fi QR screenshots, local configuration, logs and generated packages are outside the export. Review reachable history and author metadata separately before any public push.
2. Run `python3 -m unittest discover -s tests`, `python3 tools/check_locales.py`, and the Qt smoke tests described in the [development guide](development.md). Build the RPM from the reviewed revision as described in the [installation guide](../INSTALL.md). Inspect its files and dependencies and record its checksum and signature status separately.
3. On the target machine, verify AP startup at the effective channel and width, QR association, DHCP, streaming, reconnection and Stop cleanup without affecting Ethernet. Report automated checks separately from target acceptance. Leave additional adapters and 6 GHz unverified until tested; 6 GHz is inventory-only in this beta.
4. Before public distribution, verify the exact release includes `LICENSE`, `NOTICE` and matching GPL-3.0-only package metadata. Keep the private Beta 1 tag and binary unchanged. Build the public RPM from a new reviewed tag and offer the corresponding source, including build and packaging files, alongside it.

## Recommended repository workflow

- Keep Forgejo as the canonical repository. For the first import, use an empty private destination and verify the published ref against the reviewed commit. Work in branches and review changes before merging to `main`.
- Start with a separate cloud remote and publish only the reviewed branch or release tag you intend to share. Do not send every local ref. Keep the installable RPM and checksums as release assets rather than ordinary Git commits.
- For continuous sync, configure a one-way Forgejo push mirror to a dedicated cloud copy after agreeing on visibility, branch scope and credentials. Forgejo documents that the mirror force-pushes: do not edit mirrored branches on the destination. Verify exact commit IDs at both ends after the first sync.
- A Git mirror transfers Git history and refs, not issues, pull requests, release attachments or platform settings. Decide where collaboration happens; changes accepted from the cloud should first be integrated into the canonical branch before syncing it back. Keep backups independent of a live mirror.
