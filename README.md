# Polyglot API framework

Contract-first API tests in TypeScript, Java, and Python. All three runners read one OpenAPI file, one scenario file, and one environment file, then merge their results into a single HTML report.

To test another API, edit those three files. The test suites, workflows, and this README stay as they are. The file list and the generated pact and payload outputs are in [Switching to another API](modern-polyglot-api-framework/README.md#switching-to-another-api).

Setup and how a run works are in [`modern-polyglot-api-framework`](modern-polyglot-api-framework/README.md).

GitHub Actions loads [`.github/workflows/api-tests.yml`](.github/workflows/api-tests.yml) on a push to `main`. It does not set `API_ENV`, so the job uses `activeEnvironment` in `specs/environments.json`. The copy inside the project is the same pipeline for when that directory is the repository root.
