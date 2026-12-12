# SchoolSoft HACS

[![Validate](https://github.com/niklasmelin/HACS-SchoolSoft/actions/workflows/validate.yml/badge.svg)](https://github.com/niklasmelin/HACS-SchoolSoft/actions/workflows/validate.yml)
[![Coverage](https://codecov.io/gh/niklasmelin/HACS-SchoolSoft/branch/main/graph/badge.svg)](https://codecov.io/gh/niklasmelin/HACS-SchoolSoft)

<img src="custom_components/schoolsoft/brand/icon@2x.png" alt="Smiling schoolhouse with a homework notebook and school lunch" width="160">

SchoolSoft HACS brings your children's classes, homework, tests, and school lunch
into Home Assistant. It is an unofficial custom integration installed through
HACS, independent of the official SchoolSoft application.

**Version 0.1.4 · Minimum Home Assistant Core 2026.12.1.**
The user has confirmed working Home Assistant setup. Other schools and accounts,
and long-term token renewal, still need verification.

## What you get

Each student has separate data and entities:

- A classes calendar and an assignments/test announcements calendar.
- Sensors for the next class, today's class count, and the next work date.

Two shared lunch sensors provide today's lunch and the week's menu for the
common school. The `schoolsoft.get_snapshot` action returns structured data for
all students, with names on each student record and one shared lunch section.

Announcement dates can describe visibility periods rather than actual test
dates. Check SchoolSoft before treating them as deadlines.

## Install

1. Add [this repository](https://github.com/niklasmelin/HACS-SchoolSoft) to HACS
   as a custom repository with type **Integration**.
2. Download **SchoolSoft HACS** and restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → SchoolSoft HACS**.

For manual installation and the complete entity list, see
[the Home Assistant guide](HOME_ASSISTANT.md).

## Connect your account

Configure a public HTTPS Home Assistant URL or Home Assistant Cloud URL first.
Enter your SchoolSoft tenant slug (for example `nacka`) during setup, then sign
in through SchoolSoft's official guardian page in the browser. Enter your
password or BankID credentials on SchoolSoft's page.

The browser returns to Home Assistant automatically. Each student gets an
independent verified session; lunch is fetched once for the common school.
Refresh tokens use Home Assistant's standard config-entry storage, which is not
encrypted at rest by this integration. Protect the HA disk and backups.

See [authentication, credential storage, and reauthentication](HOME_ASSISTANT.md)
for details. If setup fails, follow
[setup troubleshooting](HOME_ASSISTANT.md#diagnose-setup-after-the-browser-returns).
Start a fresh setup flow after updating or restarting HA; old callback links
cannot be reused.

## Updates and support

Update through HACS and restart Home Assistant. This release preserves the
integration domain, configuration identifiers, and entity unique IDs. Existing
entries may retain their previous display title.

For issues, share the integration and HA versions and the sanitized error
message. Keep callback URLs, authorization codes, tokens, cookies, and student
data private.

## Further documentation

- [Installation, entities, polling, and login](HOME_ASSISTANT.md)
- [Architecture, API formats, and attributed protocol references](architecture.md)
- [Validation results and remaining acceptance checks](validation.md)
- [Development plan](development-plan.md)
- [User and implementation decisions](decisions.md)

## Standalone Python demo

The original API proof of concept is in [`demo/`](demo/). It runs independently
of Home Assistant and prints a JSON snapshot after browser login.
[The complete demo documentation](demo/README.md) covers installation, commands,
output formats, limitations, offline tests, and protocol references.

## License

Copyright (C) 2026 Niklas Melin.
Licensed under [GNU GPL version 3 only](LICENSE) (`GPL-3.0-only`).
