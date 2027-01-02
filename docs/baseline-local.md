# Snapshot engine baseline

The local macOS arm64 run used Python 3.13.9 and pytest 9.1.1 on 2027-01-02.
At revision f7532f12, the isolated runner reported 631 passed, one skipped,
one failed and 27 passing subtests in 17.40 seconds. JUnit included both
process-lock tests. The failure in test_public_api.py identified 12 missing
docstrings in content availability, source availability and backup comparison.

## Reproduce on a workstation

Use a disposable checkout with development dependencies installed. Existing
fixtures use fixed paths under test_local. Run only one suite per checkout.
From the repository root run

```sh
uv run python tools/run_baseline.py -- -q test/unit/core/snap test/unit/test_baseline_runner.py
uv run python -m tools.benchmark_catalogue
```

The runner prints the directory containing environment.json and junit.xml.
It sets defaults for temporary storage and leaves explicitly requested staging
parents intact. Use a short local output path on Windows to limit path depth.
The benchmark generates its own data. Keep the JSON output with the commit ID,
disk type and free space. Compare only equivalent workloads on the same host.

For the large profile choose a volume with enough space for the source, stored
snapshot, staging and metadata. For example, on Windows use

```powershell
uv run python -m tools.benchmark_catalogue --profile large --work-dir D:\Bench
```

These tests measure one host. They do not establish network throughput,
multi-host exclusion, or recovery after a network interruption. The process
tests characterize the current global lock. Replace that expectation with
per-snapshot queue tests when the scheduler takes ownership.

## Verification after documentation fixes

The isolated run at fd7ddad8 including the three runner tests reported 635
passed, one skipped and 27 passing subtests in 18.25 seconds. The smoke dataset
of 128 files (8 MiB) took 0.087 s to capture, 0.006 s for overview, 0.136 s
to sync one changed file and 0.093 s to install. Sync and install planning
took another 0.012 s and 0.008 s respectively. This is a single local sample.
SHA-256 verification passed. The large profile stopped at the space check
(32.96 GB required, 18.10 GB available).
