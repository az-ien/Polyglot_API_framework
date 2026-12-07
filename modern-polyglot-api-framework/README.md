# Modern polyglot API framework

Contract-first API tests for the [Swagger Petstore](https://petstore3.swagger.io/), written three times so the same specification, environment file, fuzz corpus, and Pact file feed TypeScript, Java, and Python. Each suite writes [CTRF](https://ctrf.io) JSON. A merger turns those files into one CTRF document and a static HTML report. Pushes to `main` run this suite against `https://petstore3.swagger.io/api/v3`.

```mermaid
flowchart LR
  spec["specs/openapi.yaml"]
  env["specs/environments.json"]
  ai["ai-generator/generate_payloads.py"]
  payloads["shared-data/generated-payloads"]
  pacts["shared-data/pacts"]
  ts["Playwright + Pact JS"]
  java["RestAssured + JUnit 5"]
  py["Pytest + HTTPX"]
  ctrf["reports/ctrf-*.json"]
  html["reports/index.html"]

  spec --> ai
  spec --> ts
  spec --> java
  env --> ts
  env --> java
  env --> py
  ai --> payloads
  payloads --> py
  ts --> pacts
  pacts --> java
  pacts --> py
  ts --> ctrf
  java --> ctrf
  py --> ctrf
  ctrf --> html
```

## What each suite owns

| Suite | Runtime | Proves |
| --- | --- | --- |
| `suites/playwright-ts` | Playwright request client, Pact JS, `playwright-ctrf-json-reporter` | Login and smoke calls from `scenarios.yaml`, and writes the Pact consumer file |
| `suites/java-restassured` | Java 17, RestAssured, JUnit 5, JSON Schema | The same calls, validated against the OpenAPI response schema, and the Pact file names the scenario operation |
| `suites/python-pytest` | Pytest, HTTPX, Requests, Pydantic, Pact Python | The same calls, generated payloads do not return HTTP 5xx, and the provider honours the Pact file |

PyPI publishes the Pytest CTRF plugin as `pytest-json-ctrf`. There is no `pytest-ctrf` distribution. The plugin's flag is still `pytest --ctrf`. Java uses `npx junit-to-ctrf` on the Surefire XML. Playwright's CTRF reporter is configured with `screenshot: true`.

Failed Python tests append the last HTTP exchange to the Pytest traceback. Failed Java tests rethrow the assertion with that exchange in the message, which Surefire and `junit-to-ctrf` keep in the CTRF trace. Access tokens and passwords are redacted before they are attached.

## Layout

```text
modern-polyglot-api-framework/
├── .github/workflows/api-tests.yml
├── specs/openapi.yaml
├── specs/scenarios.yaml
├── specs/environments.json
├── ai-generator/
├── shared-data/generated-payloads/
├── shared-data/pacts/
├── suites/playwright-ts/
├── suites/java-restassured/
├── suites/python-pytest/
├── reports/
├── scripts/merge_ctrf.py
├── Makefile
└── README.md
```

`specs/environments.json` selects Petstore at `https://petstore3.swagger.io/api/v3`. The demo login is `test` / `abc123`. Override the target without editing the file:

| Variable | Effect |
| --- | --- |
| `API_ENV` | Key under `environments` |
| `API_BASE_URL` | Replaces `baseUrl` |
| `API_USERNAME` / `API_PASSWORD` | Replaces the demo login |
| `OPENAI_API_KEY` | Enables LLM fuzz generation |
| `OPENAI_BASE_URL` | OpenAI-compatible API root. Default `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Chat model. Default `gpt-4o-mini` |

Do not commit real credentials. Petstore accepts the demo user so the suites run out of the box. The GitHub workflow sets `API_ENV=petstore` on a push to `main`. The base URL stays in `specs/environments.json`.

## Switching APIs

Replace three files, then regenerate payloads and run the suites. The test source stays as it is.

| File | Change |
| --- | --- |
| `specs/openapi.yaml` | Operations, parameters, request bodies, and response schemas |
| `specs/environments.json` | `baseUrl`, `auth.username`, and `auth.password` |
| `specs/scenarios.yaml` | `login.operationId`, `pact.operationId`, and the ordered `smoke` steps |

`{{name}}` in a smoke step reads a value saved by an earlier step. `save: { petId: "[0].id" }` stores the first array element's `id`. A login success can require a status and `bodyContains`. The Pact body is built from the required primitive fields of the chosen operation's 200 schema. Java checks the live JSON against that same schema.

## Prerequisites

- Node.js 20 or newer
- Python 3.11 or newer
- JDK 17 or newer and Maven 3.9
- Network access to `https://petstore3.swagger.io`

On Windows, run the commands below from PowerShell inside this directory. The Makefile uses one command per target, so GNU Make, `choco install make`, or Git Bash can run the same targets.

## Setup

```powershell
npm --prefix suites/playwright-ts install
python -m pip install -r ai-generator/requirements.txt
python -m pip install -r suites/python-pytest/requirements.txt
mvn -B -f suites/java-restassured/pom.xml dependency:resolve
python ai-generator/generate_payloads.py
```

`make install` and `make generate-fuzz` do the same thing.

The generator always writes a deterministic offline corpus from `specs/openapi.yaml`. If `OPENAI_API_KEY` is set it also asks the model for more cases, using `ai-generator/prompts/security_fuzzing.txt`. A model error, a bad JSON response, or a missing key leaves the offline files in place. Payloads that repeat the published demo password are rewritten so a generated file cannot become a successful login.

## Run

Run the Playwright consumer first. It writes `shared-data/pacts/polyglot-playwright-consumer-petstore-pets.json`. Java reads that file, and Pytest replays it against Petstore. The checked-in pact lets Java and Python run in parallel with TypeScript in CI.

```powershell
npm --prefix suites/playwright-ts test
mvn -B -f suites/java-restassured/pom.xml test
npx --yes junit-to-ctrf "suites/java-restassured/target/surefire-reports/TEST-*.xml" -o reports/ctrf-java.json -t rest-assured
python -m pytest --ctrf reports/ctrf-pytest.json --rootdir suites/python-pytest suites/python-pytest
python scripts/merge_ctrf.py
```

| Make target | Action |
| --- | --- |
| `make test-ts` | Playwright functional and Pact consumer tests |
| `make test-java` | RestAssured tests, then Surefire XML converted to CTRF |
| `make test-python` | Fuzz, schema-shaped login, and Pact provider verification |
| `make report` | `reports/ctrf-merged.json` and `reports/index.html` |
| `make test-all` | The three suites, then the merged report |

Open `reports/index.html` in a browser. The page summarizes the merged CTRF file and can filter by status. Failed rows include the assertion text and, for Java and Python, the HTTP exchange.

## Continuous integration

This repository's workflow is `../.github/workflows/api-tests.yml`. It runs the three suites as parallel jobs, uploads each CTRF file, then merges them and uploads `ctrf-merged.json` plus `index.html`.

`.github/workflows/api-tests.yml` inside this directory is the same pipeline with paths relative to this directory. Use it when this folder is the root of its own repository.

## Contract and fuzz notes

The Pact consumer calls the Pact mock server and writes `shared-data/pacts/`. Pytest replays that file against `baseUrl`. The current scenario's pact operation is `findPetsByStatus`, so verification sends `GET /pet/findByStatus?status=available`.

Generated payloads come from every JSON request body in the OpenAPI document. The fuzz test requires those calls to stay below HTTP 500.
