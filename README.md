# Polyglot API framework

Contract-first API tests for the [Swagger Petstore](https://petstore3.swagger.io/), written in TypeScript, Java, and Python against one OpenAPI file and one scenario file. The suites log in, list available pets, read one pet, and place an order, then merge their results into a single HTML report.

The framework, setup, and how to point it at another API are in [`modern-polyglot-api-framework`](modern-polyglot-api-framework/README.md).

GitHub Actions loads [`.github/workflows/api-tests.yml`](.github/workflows/api-tests.yml) on a push to `main` and runs that project. The copy inside the project is the same pipeline for when that directory is the repository root.
