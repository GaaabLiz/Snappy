# Build, CI and release

Snappy uses shared Make targets from Python-ci-make-template, with
project-specific configuration in `project.mk`. Package metadata and dependencies
live in `pyproject.toml` and `uv.lock`.

Run `make qa` for lint, formatting, type checks and tests. GitHub Actions
runs the tests on Ubuntu with Qt offscreen and required Qt libraries installed.
The build job waits for quality checks and tests, then builds and installs
the wheel and source distribution in isolated environments.

Run `make build` for the Python distributions, `make gen-qt-res-py` for the
Qt resource module and `make install-pyinstaller` before local native builds.
`make gen-inno-iss` generates `installer.iss` from the layout in
`.mk/templates/installer.iss` and the installer settings in `project.mk`.

Version tags on `main` run CI first, then build native assets for Windows, Linux,
and both macOS architectures. Windows publishes the per-user Inno Setup
installer (`snappy-setup.exe`, configured with `PrivilegesRequired=lowest`).
Linux publishes an x86_64 AppImage and its `.zsync` metadata, built on Ubuntu
22.04. macOS publishes Intel and Apple Silicon `.app.zip` updates plus DMG
installers from separate runners.

Packaged Snappy builds check the latest stable GitHub Release once a day while
the app is open. They download the matching platform asset and verify GitHub's
SHA-256 digest before offering it for installation when Snappy closes. Windows
updates use the per-user installer without UAC; Linux replaces the current
AppImage. Updating an app in a protected macOS folder such as `/Applications`
may show an administrator prompt.

An older Windows installation in Program Files cannot be silently replaced by
the per-user updater. Install the new release once with the per-user installer;
later updates can then run without elevation.

The macOS builds are currently unsigned and not notarized. macOS may block the
first launch; after trying to open Snappy, users can go to System Settings >
Privacy & Security and choose Open Anyway. Automatic updates do not remove
quarantine metadata or bypass Gatekeeper. Linux support currently targets
x86_64 systems compatible with Ubuntu 22.04 or newer.

The release workflow stages the verified artifacts before publishing the
GitHub release. External package publishers are opt-in through the flags in
`project.mk`.
