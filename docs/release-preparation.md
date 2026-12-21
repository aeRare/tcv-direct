# Release preparation

GitHub (`aeRare/tcv-direct`) is authoritative for pull requests, `main`,
release tags and downloads. Submit changes through a GitHub pull request;
see [CONTRIBUTING.md](../CONTRIBUTING.md). The Forgejo mirror pulls Git refs.
It does not replicate reviews, discussions, settings or release attachments.

## Prepare a candidate

1. Pin the exact revision. Review the source and all history reachable from
   the branches and tags to be published, including commit metadata. Keep
   credentials, pairing data, private configuration, raw logs and generated
   packages out of Git. Also review release assets and discussion content.
2. Run the unit, localization and Qt checks in the [development guide](development.md).
   On the target, verify effective AP settings, QR association, DHCP, streaming,
   reconnect and Stop cleanup with the default route preserved. Record hardware
   tested and limits separately from automated checks.
3. Check `LICENSE`, `NOTICE`, Python version, RPM version and release, and the
   RPM description. Build using the spec and source from the same revision;
   see [INSTALL.md](../INSTALL.md). Review the RPM contents, dependencies,
   digest and signature status. Include the corresponding source with the
   binary, including the packaging and build files.
4. Tag the exact built revision. Create a GitHub release from that tag and
   mark beta releases as pre-releases. Attach the RPM, corresponding source
   archive and `SHA256SUMS`. Download those assets and validate the downloaded
   files against the locally verified manifest. Do not substitute GitHub's
   generated source archives for the verified build input.
5. Do not move a release tag or replace its binary with a rebuild from a
   different revision. Publish fixes under a new version. See the historical
   [Beta 1](release-notes/0.2.0b1.md) and [Beta 2](release-notes/0.2.0b2.md) notes.
