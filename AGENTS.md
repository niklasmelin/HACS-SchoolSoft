# Repository instructions

## Versioning

The user requires version bumps for future integration changes, including changes
to distributed artwork. Include the bump in the same change set.

- Keep `version` in `custom_components/schoolsoft/manifest.json` and `VERSION` in
  `custom_components/schoolsoft/const.py` identical.
- Use a patch bump for fixes and asset updates by default; use a minor bump for
  new features and a major bump for incompatible changes.
- Rebuild the installation ZIP when changing its contents. Its filename derives
  from the manifest version in `script/build.py`.
- Update current-version installation examples and artifact links as needed;
  retain historical versions in evidence and decision records.
- Check the version bump before committing an integration change.
