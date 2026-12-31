# Snappy user manual implementation report

**Date:** 2026-12-31
**Scope:** approved manual plan, in-page Help reader, validation, Python packaging, and macOS PyInstaller builds. No commit or publication was performed.

## Delivered

- Replaced the Help card/dialog flow with an in-page MVC reader. The controller supports stable topic IDs, direct opening before UI initialization, internal links and anchors, back/forward history, previous/next articles, search, language-specific fallback, saved topic and scroll position, lazy widget construction, and article release when Help is hidden.
- Added the Italian and English Markdown source under `snappy/manuals/`: 21 categories, 37 articles per language, 74 localized articles total. The article corpus validates at 151,639 bytes and contains no images. `README.md` adds 2,457 bytes of author instructions. `.mk/manual-coverage.md` is an engineering map and is not included in package data.
- Added build-generated localized title maps and per-language SQLite search indexes. Search opens the on-disk index, loads matching articles only, limits the result list, and does not require network access.
- Added the manual structure/link/icon validator and `make validate-manuals`, build integration, setuptools data rules, a PyInstaller data hook, and unit/E2E coverage for the new reader.
- Expanded both node references with shared file-target choices, association sources, node field choices, defaults, input/output behavior, examples, and failure conditions. The script workspace and command guides list inspector options, shell/variable settings, defaults and ranges, and concrete procedures. The MCP reference describes all 18 registered tools, their arguments and constraints, response effects, examples, pagination, and practical procedures. The coverage matrix lists all 13 node types, script inspector options, command and variable options, all 18 tools, and every visible Settings control/action.
- Removed 36 old Help-only translation keys after checking their literal `tr()` calls against all current Python `tr()` calls. Shared strings remain. The only `snappy/application/app.py` additions are the Help topic and scroll settings. `snappy/core/snap/operations` has no diff. The user's existing `.DS_Store` change was left intact.

## Validation and tests

- `make validate-manuals`: passed — 21 categories, 37 Italian articles, 37 English articles, 0 images, 151,639 article Markdown bytes.
- Ruff check and format check for changed Python files: passed. `git diff --check`: passed.
- Two consecutive `build-manual-index` runs produced identical files:
  - `titles.it.json`: `568d52ff7b20984c4dd59d51c4fc0e62c3eb01c395320f922afa016ae3b4a5c6`
  - `titles.en.json`: `7adfa6f2a3220c8a918d09e4be19e3a31d25d0b00f77249e052daa0529c2de65`
  - `search.it.sqlite`: `b2516d6c238fe4cd39573db201c6cdbf193d5cccf97d446f588931e0b5fed4c8`
  - `search.en.sqlite`: `c24eb66bcfb615cf07533216b0da84204e9e0445d104281faa6371a8651aeeaf`
- Help repository/controller/view unit tests: **10 passed**. The E2E Help test: **1 skipped** because this machine has no usable native macOS display.
- The combined existing i18n and public API checks: **7 passed, 2 failed**. The failures are outside this change: two calls to `tr("Another snapshot installation is already in progress.")` have no dictionary entry, and 12 existing functions/classes in `snappy/core/snap/operations` lack docstrings. Those unrelated source files and the missing translation were left untouched.
- The full existing unit suite has previously aborted in the macOS `qframelesswindow` native frameless-window path in this headless environment. It was not possible to complete a full suite run here. The test mapping in `.mk/manual-coverage.md` records automated evidence separately from manual workflow execution.

## Packaging evidence

Artifacts were built into `/private/tmp` and were not committed:

| Artifact | Size | Evidence |
|---|---:|---|
| Wheel, `snappy-0.3.0-py3-none-any.whl` | 1,066,181 bytes | SHA-256 `864a9a95506ee693e1848bc8c7cceeb8ffd84ddb927a3a065d48029e192ba334` |
| Source distribution, `snappy-0.3.0.tar.gz` | 857,935 bytes | SHA-256 `d9b8ae394fd07fb3e19acfce234453a38790887ea026f4a86dbac138461d9c2d` |
| Wheel rebuilt from the source distribution | 1,066,181 bytes | SHA-256 `3a4cf95e37df7e64462787623690886aaf1b8669b7723bb11cb06cf9d44c5c30` |
| PyInstaller onedir `.app` | 191,212 KiB | macOS 27 arm64, Python 3.13.9, PyInstaller 6.22.2 |
| PyInstaller onefile executable | 81,288,000 bytes | `.app` bundle is 79,592 KiB |

The two wheel archives are not byte-identical, but both contain 81 manual package files (the package initializer, 75 Markdown files including README, and five generated index/search resources) with byte-for-byte source equality. A fresh process launched from `/private/tmp` with only the extracted wheel on `PYTHONPATH` used the packaged, non-development repository, loaded 37 articles in each language, and returned `commands.variables` for the variable-reference search in both languages. The onefile archive contains 80 manual data resources (75 Markdown files and five index/search resources); both onedir resource copies have the same 80 data files with byte-for-byte source equality. No technical coverage map was packaged.

The original user venv lacked the declared `Send2Trash` and optional Qt package modules. For packaging validation, a locked environment with the `qtfw` and `build` groups was created under `/private/tmp/snappy-final6-build-env`; the user's venv was not modified. The complete PyInstaller builds had no missing Snappy, Qt-Fluent, MCP, `pyte`, or `send2trash` modules. PyInstaller reported optional or platform-specific warnings for `pycparser.lextab`, `pycparser.yacctab`, `scipy.special._cdflib`, Windows `user32`/`dwmapi`, and macOS ctypes `AppKit.framework`. PyInstaller also warns that macOS `--windowed --onefile` is deprecated and will become an error in version 7; both requested modes built on 6.22.2.

The Python wheel and source distribution were built on macOS only. Windows and Linux builds, installers, and native-GUI launch checks were not run.

## Integrated workflow and artifact verification

- `test/unit/test_help_stack_workflow.py` builds one `QMainWindow` with a `QStackedWidget`, Home, and Help. It waits for the real `snapshots.install` search hit, opens it with Return, resolves an internal link to `scripts.nodes`, exercises Back/Forward/Previous/Next, checks light/dark palette output, and verifies that the saved topic and scroll position restore after switching Home→Help in both English and Italian.
- The controller and native E2E waits now require the expected search result ID in the search model and article map; a populated top-level tree alone no longer passes the wait. `ManualNavigationTree` maps Return/Enter to its selected topic in the reader.
- Local command: `QT_QPA_PLATFORM=offscreen /private/tmp/snappy-final6-build-env/bin/python -m pytest -q test/unit/test_help_stack_workflow.py test/unit/test_manual_artifact.py test/unit/test_help_controller.py test/unit/test_help_view.py test/unit/test_manual_repository.py test/e2e/test_help_e2e.py` — **15 passed, 1 skipped**. The skip is the native-display E2E test. Ruff check, Ruff format check, `git diff --check`, and `UV_CACHE_DIR=/private/tmp/uv-cache-snappy-luna make validate-manuals` passed.
- `snappy/manuals/SHA256SUMS` contains 80 data-file hashes. The local wheel and sdist smoke command extracted each artifact into a temporary directory, required the imported verifier to resolve inside that extracted package, checked every hash and localized article, then ran offline search in English and Italian. Both artifacts passed: 37 articles and 20 search hits in each language, with `installed_package: true`. No dependency install or network call was needed by this smoke step.
- CI now builds and checks the wheel and sdist in each OS test-matrix job, then repeats the packaged-manual smoke in the package job. Ruby's standard YAML parser accepted the updated workflow; `actionlint` is not installed. No remote CI job or upload was started.
- A separate macOS PyInstaller onefile console probe checked the frozen package and manual resources in three fresh temporary directories. The probe binary is 9,407,600 bytes; total process startup was 0.397070, 0.425973, and 0.413229 seconds (mean 0.412091 s), while in-process verification averaged 0.072699 s. Each run found 81 files under the frozen manual package (80 hash-listed files plus `__init__.py`), 426,118 manual bytes, 37 articles per language, and 20 search results per language. The extraction path was inside the run's isolated `TMPDIR` and no longer existed after exit; each temporary directory was empty. A normal sandbox launch failed with PyInstaller's `semctl: Operation not permitted`; the same local-only probe ran after the sandbox escalation was approved. This measures a narrow manual-resource smoke executable, not the full Snappy GUI startup or first paint.

## Native PyInstaller release artifact verification

- `verify-pyinstaller-manuals` inspects onedir `.app` resources directly and reads onefile CArchives without launching the GUI. It requires the complete expected path set, validates the embedded `SHA256SUMS`, checks each embedded digest, and compares each embedded file byte-for-byte with the current source manual. The release target calls it for every configured PyInstaller app after the executable build and before DMG/AppImage/Windows-installer packaging.
- The negative tests cover a missing article, changed bytes, unexpected extra data, missing checksum manifest, and missing/changed onefile entries. `test/unit/test_pyinstaller_manual_artifacts.py`: **9 passed**. The final combined targeted UI/manual/PyInstaller suite passed **24 tests, 1 skipped** (the native-display E2E test). Local recipe dry-runs printed verifier calls for Linux onefile `dist/snappy-linux`, Windows onefile `dist/snappy-windows.exe`, and macOS onedir `dist/snappy-macos.app`. The Linux dry-run used `PYINSTALLER_WINDOWED=0` and skipped AppImage packaging. The Windows dry-run with Inno enabled showed the verifier before both `install-inno` and `installer`. The macOS dry-run used no-op wrappers for `ditto`, `hdiutil`, and `rm`, so it only checked command selection. In the actual recipe, verification runs before AppImage/DMG/installer packaging and a nonzero verifier exits the `set -e` recipe before packaging.
- Real local macOS 27 arm64, Python 3.13.9, PyInstaller 6.22.2 release-shaped builds passed: full app onedir `/private/tmp/snappy-pyi-luna/onedir/dist/snappy-luna.app` and full app onefile `/private/tmp/snappy-pyi-luna/onefile/dist/snappy-luna-onefile`. Each returned `hash_files: 80` and `manual_bytes: 418275`. Older full app onedir and onefile outputs at `/private/tmp/snappy-pyi-final6` both failed because they predate `SHA256SUMS` (`found 0` in the `.app`; missing `SHA256SUMS` in the CArchive), confirming stale artifacts are rejected. No app binary was launched.
- This machine is Darwin arm64. Docker CLI is present but its local socket is unavailable; `podman`, Colima, Multipass, VirtualBox, QEMU, VMware, Parallels, UTM, and Wine are absent. `act` is installed but has no working local Docker daemon. No pre-provisioned Linux or Windows runner/artifact was available, so only macOS native artifacts were verified locally. No VM was installed or started and no remote workflow was run.

## Memory benchmark — required limit not met

The plan's maximum is 2,000,000 additional resident bytes. RSS was measured with `psutil` on macOS using the same Qt process and a visible Home view so Qt/common UI was already initialized.

| Implementation | Incremental RSS trials | Mean | Result against 2,000,000-byte cap |
|---|---|---:|---|
| Existing card-based Help | 2,834,432; 2,801,664; 2,637,824 bytes | 2,757,973 bytes | Baseline itself is above the cap |
| New final Fluent reader | 10,633,216; 10,502,144; 10,715,136 bytes | 10,616,832 bytes | Exceeds cap by 8,616,832 bytes |

The new reader averages 7,858,859 bytes above the old Help baseline. A component profile attributed the largest observed additions to the Fluent tree (about 3.6 MB before optimization), breadcrumb/toolbar controls (about 1 MB), the reader skeleton (about 0.5 MB), and initial show/layout/paint (about 6.6 MB). A QTextEdit replacement for QTextBrowser showed no measurable RSS saving. Replacing the Fluent tree's smooth-scroll setup with a lean `QTreeWidget` implementation saved about 1.25 MB across three common-UI trials; that change is retained. The final implementation still fails the hard 2 MB requirement.

Three stress runs used 100 article changes, 50 searches, and 20 hide/reopen cycles. Peak additional RSS from the unopened state was 47,267,840; 46,841,856; and 47,431,680 bytes. RSS returned to the post-cycle high-water value after hiding Help; subsequent reopen cycles added only tens of KB after warm-up. These observations do not separate Qt allocator retention from every live native allocation, and they do not establish compliance with the cap.

## Additional single-surface memory comparison

The earlier window comparison is superseded for the cap decision by this controlled run. Each case used one `QMainWindow` and one `QStackedWidget` at 1280×800 logical pixels, DPR 2.0 (2560×1600 physical pixels). Home was shown and measured first; Help was then added to that same stack and shown in the same window. Every sample had exactly one visible top-level window. RSS came from `psutil`; private memory is the process's Mach `TASK_VM_INFO.phys_footprint`, read from the measured process itself. The Qt event queue was settled before sampling.

| Help implementation | RSS increments over Home (3 runs) | Mean RSS | Private increments (3 runs) | Mean private |
|---|---:|---:|---:|---:|
| Existing card page | 2,572,288; 2,506,752; 2,555,904 B | 2,544,981 B | 2,195,456; 2,129,920; 2,162,688 B | 2,162,688 B |
| Current Fluent reader | 10,862,592; 10,797,056; 10,928,128 B | 10,862,592 B | 6,946,816; 6,881,280; 7,012,352 B | 6,946,816 B |
| Isolated single-document prototype | 8,519,680; 8,486,912; 8,503,296 B | 8,503,296 B | 5,619,712; 5,570,560; 5,603,328 B | 5,597,867 B |

The cap remains 2,000,000 bytes. The existing card page itself exceeds it by 544,981 RSS bytes and 162,688 private bytes on average. The current reader exceeds it by 8,862,592 RSS bytes and 4,946,816 private bytes on average. A different prototype removed the navigation tree, breadcrumb and four toolbar widgets, and kept a Fluent `SearchLineEdit` plus one rich-text reader with palette-colored inline navigation links. It passed checks for all 37 topics, 20 search hits, internal topic links, Back/Forward/Previous/Next, and hide/reopen in the same window. Its mean improved by 1,349,000 private bytes and 2,359,296 RSS bytes versus the current reader, but it still exceeds the cap by 3,597,867 private bytes and 6,503,296 RSS bytes. It was not integrated because it does not meet the limit. A `QAbstractListModel`/`QListView` virtualized navigation prototype with one delegate and no row widgets was also measured in an earlier preliminary run; it used +6.7–7.0 MB private and +10.5–10.8 MB RSS and was discarded.

The component profile for the single-document prototype was approximately +1.99 MB private for the hidden Help widget setup, +0.03–0.10 MB when that empty page became visible, +0.05–0.10 MB for the index model, and +3.42–3.51 MB when the first article document was rendered. Skipping the initial contents rendering did not reduce the final total: the article render took its place. The current reader's hidden widget setup averaged +3.40 MB private; contents rendering added about +0.73 MB; the article added about +2.68 MB.

Three stress rounds each opened 100 topics, ran 50 searches, and switched Home/Help 20 times. In the single-document prototype, peak private increment reached 16.11 MB in round 1 and 20.05 MB in rounds 2 and 3; RSS reached 24.67 MB and then 28.72 MB for both rounds 2 and 3. The current reader reached 16.70 MB private / 26.31 MB RSS in round 1, 20.69 MB / 30.46 MB in round 2, and 20.71 MB / 30.47 MB at round 3 peak. The final switch back to Home left 18.42 MB private / 30.47 MB RSS above its initial sample. These runs show a second-round high-water increase followed by a plateau, rather than a continuing linear rise; they do not prove every native allocation was released.

## Direct-QPainter visible-row prototype

An isolated prototype replaced the rich-text reader with a `QAbstractScrollArea` that paints pre-laid-out visible lines using `QPainter`, uses the active Qt palette for Fluent-aligned colors, and avoids `QTextDocument`. Three same-surface trials used a single `QMainWindow` and `QStackedWidget`, Home measured first, Help inserted in the same window, 1280×800 logical pixels at DPR 2, and one visible top-level window. The existing Fluent reader's measured mean was +6,946,816 private bytes and +10,862,592 RSS bytes.

| QPainter prototype input | Private increments (3 runs) | Mean private | RSS increments (3 runs) | Mean RSS | Limit status |
|---|---:|---:|---:|---:|---|
| Parse Markdown at runtime | 5,226,496; 6,045,696; 5,996,544 B | 5,756,245 B | 7,995,392; 8,814,592; 8,765,440 B | 8,525,141 B | Over by 3,756,245 private / 6,525,141 RSS bytes |
| Load preformatted JSON lines | 5,390,336; 6,193,152; 6,291,456 B | 5,958,314 B | 8,159,232; 8,962,048; 9,060,352 B | 8,727,210 B | Over by 3,958,314 private / 6,727,210 RSS bytes |

The JSON path used 37 generated files (about 520,722 bytes) and increased the means by 202,069 bytes for private memory and RSS. It did not provide the intended savings. The runtime-parsed renderer improved on the current reader by about 1.19 MB private and 2.34 MB RSS, but missed the 2,000,000-byte cap and was not integrated. In the 100-topic, 50-search, 20 Home/Help switch stress round, the runtime-parsed prototype's peak was 12,238,848–13,254,656 private bytes and 16,498,688–17,514,496 RSS bytes above Home; the samples remained at those high-water values after switching back to Home. This single stress round per fresh process cannot distinguish Qt allocator retention from all live allocations or establish a multi-round plateau.

## Remaining limits

- **Blocking requirement:** Help's single-surface incremental RSS is about 5.4 times the agreed cap, and private footprint is about 3.5 times the cap. The tested single-document approach retains key interactions and Fluent controls but still misses the cap; no threshold has been relaxed.
- The full suite and native display-dependent interactions could not be completed. Linux/Windows release artifacts, Windows installer contents, and full Snappy GUI first-launch/first-paint timing were not measured. The local macOS artifact check inspects resource tables and files; it does not launch the application. No Linux/Windows runner was available locally.
- The existing i18n and public API failures above remain for their owning work. No unrelated translation or operations docstrings were added.
