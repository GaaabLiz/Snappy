# Build, CI and release

Snappy uses the shared Make targets from Python-ci-make-template at
`2bfd1c5`. Project defaults live in `project.mk`, and package metadata and
dependencies live in `pyproject.toml` and `uv.lock`.

Run `make qa` for lint, formatting, type checks and tests. GitHub Actions
runs the tests on Ubuntu with Qt offscreen and required Qt libraries installed.
The build job waits for quality checks and tests, then builds and installs
the wheel and source distribution in isolated environments.

Run `make build` for the Python distributions, `make gen-qt-res-py` for the
Qt resource module and `make install-pyinstaller` before local native builds.
`make gen-inno-iss` generates `installer.iss` from the layout in
`.mk/templates/installer.iss` and the installer settings in `project.mk`.

Version tags on `main` run CI first, then build native assets for Linux, macOS
and Windows. The Windows build generates and compiles the Italian Inno Setup
installer. The release workflow stages the verified artifacts before
publishing the GitHub release. External package publishers are opt-in through
the flags in `project.mk`.
