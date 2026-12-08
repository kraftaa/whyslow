# v0.6.1 verification

All checks below ran from clean commit
`6b648cfbf4fd8050ebaf942c68c08e19e596d9c0` before tagging `v0.6.1`.

- Ruff lint: passed.
- Ruff format check: 69 files already formatted.
- Python compile check: passed.
- Complete benchmark matrix: passed.
- All 13 scenario trajectories: passed.
- Authority and abstention lifecycle: passed.
- All 14 state-timeline tests: passed.
- Complete original Whyslow smoke suite: passed.
- Scale test: 864,000 rows over a 48-hour window; explain completed in 0.46
  seconds and produced 152 lines.
- Wheel and source distribution build: passed.
- Twine metadata validation: passed.
- Isolated wheel installation and CLI exercise: passed.
- Installed dependency audit: no known vulnerabilities found.
- CycloneDX SBOM: generated with nine components.
- Frozen deterministic controls: passed after tagging.
- Real five-profile smoke: five of five runs completed; zero infrastructure
  failures.
