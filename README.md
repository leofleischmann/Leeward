<img src="docs/logo.svg" width="88" align="right" alt="">

# Leeward

A more modern design for Thunderbird: mail, compose, address book and calendar, in light and dark.

> Leeward is an independent community project, not made by, affiliated with or endorsed by Mozilla
> or MZLA Technologies. Thunderbird is a trademark of the Mozilla Foundation. It is not an official
> Thunderbird product; you use it at your own risk.

| Light | Dark |
|---|---|
| ![Mail, light](docs/screenshots/mail-light.png) | ![Mail, dark](docs/screenshots/mail-dark.png) |
| ![Compose](docs/screenshots/compose-light.png) | ![Address book, dark](docs/screenshots/addressbook-dark.png) |
| ![Calendar](docs/screenshots/calendar-light.png) | ![Settings](docs/screenshots/settings-light.png) |
| ![An event, opened with a double-click](docs/screenshots/event-light.png) | ![Editing an event, dark](docs/screenshots/event-edit-dark.png) |
| ![Grouped by date](docs/screenshots/mail-grouped-light.png) | ![Message bars and find bar](docs/screenshots/reading-bars-light.png) |
| ![Several messages selected](docs/screenshots/summary-light.png) | ![Today pane, dark](docs/screenshots/today-dark.png) |
| ![Search results](docs/screenshots/search-light.png) | ![With the add-on Conversations](docs/screenshots/conversations-light.png) |
| ![Setup](docs/screenshots/setup.png) | ![Customize in the setup](docs/screenshots/customize.png) |

## Install

Download from the [latest release](../../releases/latest) and close Thunderbird.

- **Windows:** run `Leeward-Setup-<version>.exe`. Install as it comes or customize colour, light or
  dark, density and more. Remove it again in the same window. The setup is not code-signed, so
  Windows SmartScreen may warn about an unknown publisher: **More info → Run anyway**. GitHub
  Actions built it from this repository; `SHA256SUMS` in the release lists its checksum.
- **Linux, macOS:** unpack `leeward-<version>-userchrome.zip` and run `sh install.sh`
  (`--uninstall` removes it).

For Thunderbird ESR 153 and Thunderbird 161 or newer. Removing Leeward leaves your profile exactly
as before.

## License

[MPL-2.0](LICENSE). Third-party notices: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Working on Leeward: [CONTRIBUTING.md](CONTRIBUTING.md).
