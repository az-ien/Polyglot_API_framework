# Modern polyglot API framework

One API contract, three test runners. TypeScript, Java, and Python all read the same OpenAPI file, the same scenario file, and the same environment file. The test source stays as it is. The current target is whatever those three files describe. You point the framework at another API by editing the files in [Switching to another API](#switching-to-another-api).

A push to `main` runs the three suites and merges their [CTRF](https://ctrf.io) results into one JSON file and a static HTML report.

## How a run works

`specs/scenarios.yaml` is the ordered test.

1. **Login, when the scenario has one.** The runners call `login.operationId`. A JSON body can save a token. A query login sends `username` and `password` when the OpenAPI operation declares those parameters. With no `login` block, the login test is skipped.
2. **Smoke.** Each step calls one `operationId`. `save` keeps a value from the response. A later step inserts it with `{{name}}`. When `auth` is set, the saved token is sent on every smoke call.
3. **Pact.** Playwright records `pact.operationId` as a consumer contract. That call is sent with no auth header, so it must succeed without a token.
4. **Schema and fuzz.** Java checks each JSON smoke body against the OpenAPI 200 or 201 schema. Python replays the matching pact against the live API and sends generated bad payloads, which must not return HTTP 500.

```mermaid
flowchart LR
  spec["specs/openapi.yaml"]
  env["specs/environments.json"]
  scenarios["specs/scenarios.yaml"]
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
  spec --> py
  scenarios --> ts
  scenarios --> java
  scenarios --> py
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

All three run the same login and smoke steps. They differ in the extra check each one is responsible for.

| Suite | Runtime | Extra check |
| --- | --- | --- |
| `suites/playwright-ts` | Playwright request client, Pact JS, `playwright-ctrf-json-reporter` | Writes the Pact consumer file from the `pact` operation |
| `suites/java-restassured` | Java 17, RestAssured, JUnit 5, JSON Schema | Validates each JSON body against the OpenAPI 200 or 201 schema, and checks the Pact file names the scenario operation |
| `suites/python-pytest` | Pytest, HTTPX, Requests, Pydantic, Pact Python | Replays the matching Pact file against the live API, and sends every generated payload expecting a status below 500 |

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

`activeEnvironment` in `specs/environments.json` selects the target. The base URL stays in that file. Override it without editing the file:

| Variable | Effect |
| --- | --- |
| `API_ENV` | Key under `environments`, instead of `activeEnvironment` |
| `API_BASE_URL` | Replaces `baseUrl` |
| `API_USERNAME` / `API_PASSWORD` | Replaces `auth.username` and `auth.password` when `auth` is present |
| `OPENAI_API_KEY` | Enables LLM fuzz generation |
| `OPENAI_BASE_URL` | OpenAI-compatible API root. Default `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Chat model. Default `gpt-4o-mini` |

Do not commit real credentials. The GitHub workflow does not set `API_ENV`. A push to `main` uses `activeEnvironment`.

## The scenario file

`specs/scenarios.yaml` is the test. Each `operationId` must exist in `specs/openapi.yaml`. A shortened smoke step looks like this:

```yaml
smoke:
  - id: create-item
    operationId: createItem
    body:
      name: sample
    expect:
      status: 200
      kind: object
      required: [id]
    save:
      itemId: id
  - id: item-by-id
    operationId: getItemById
    path:
      id: "{{itemId}}"
    expect:
      status: 200
      kind: object
      equals:
        id: "{{itemId}}"
```

`save` stores a value for later steps. `id` reads a top-level field. `data.id` reads a field inside an object. `data[0].id` reads the first element of an array at `data`. `{{itemId}}` is replaced with that saved value in a path, query, body, or `equals` check. `equals` compares top-level fields only. `bodyContains` checks plain text and skips the JSON checks. `kind`, `required`, `itemsRequired`, `minItems`, and `equals` check JSON.

`pact.operationId` chooses the one call Playwright records as a consumer contract. The expected Pact body is built from the required primitive fields of that operation's 200 schema.

## Credentials

Credentials are optional. An API with no login needs no `auth` object in `specs/environments.json` and no `login` block in `specs/scenarios.yaml`. The login test is skipped, and smoke calls go out with no username, password, or auth header.

`{{auth.username}}` and `{{auth.password}}` read the environment. When `login.body` is set, the runners do not also append those values as query parameters. The smoke test logs in first, then applies `auth` to every smoke call.

A JSON login that saves a bearer token:

```yaml
login:
  operationId: loginUser
  body:
    username: "{{auth.username}}"
    password: "{{auth.password}}"
  success:
    status: 200
    kind: object
    required: [accessToken]
  save:
    token: accessToken
auth:
  header: Authorization
  scheme: Bearer
  value: "{{token}}"
```

Leave `scheme` out when the header is the raw token. The value is sent with no prefix.

```yaml
auth:
  header: X-Api-Token
  value: "{{token}}"
```

A query-parameter login names the operation and does not set `body`. The runners add `username` and `password` from the environment when the OpenAPI operation declares those query parameters. `bodyContains` asserts a plain-text body.

```yaml
login:
  operationId: loginUser
  success:
    status: 200
    bodyContains: session started
```

Leave `auth` out when later calls stay unauthenticated.

## Switching to another API

Edit the three spec files in place. Do not add a test file, a suite, or a probe script for the new API. The TypeScript, Java, and Python sources, both workflows, the report script, and this README do not change.

| File | What to replace |
| --- | --- |
| `specs/openapi.yaml` | Methods, paths, parameters, request bodies, and response schemas. Paths start with `/` |
| `specs/environments.json` | `activeEnvironment`, `baseUrl`, and the matching entry. `baseUrl` includes any path prefix. Add `auth.username` and `auth.password` only when the API has them |
| `specs/scenarios.yaml` | Ordered `smoke` steps, `pact.operationId`, and, when the API has them, `login` and `auth` |

These files are outputs. Do not write them by hand:

| Output | How it is produced |
| --- | --- |
| `shared-data/generated-payloads/*.json` | `python ai-generator/generate_payloads.py` reads `specs/openapi.yaml` and replaces the old corpus |
| `shared-data/pacts/<consumer>-<provider>.json` | The Playwright Pact test writes it from `consumer`, `provider`, and `pact.operationId` in `specs/scenarios.yaml` |

Java and Pytest load the pact whose provider name matches `scenarios.yaml`. An older pact file for a different provider is left on disk and is not replayed. The Pact consumer does not send the auth header, so `pact.operationId` must be a call that succeeds with no token.

`baseUrl` should include the API prefix. OpenAPI paths should start with `/`. Playwright adds a trailing slash to the base URL and strips the leading slash from each path so the prefix is kept. Java and Python keep a path that starts with `/`.

The payload generator builds cases from every `POST`, `PUT`, and `PATCH` that has an `application/json` request body. Leave `requestBody` off the login operation when bad passwords should not be sent. Java checks live JSON against the 200 or 201 schema, so a field listed in `required` must be present in the real response.

The merged report shows `activeEnvironment` and `baseUrl` from `specs/environments.json`. `API_ENV` and `API_BASE_URL` replace those values when they are set.

## Prerequisites

- Node.js 20 or newer
- Python 3.11 or newer
- JDK 17 or newer and Maven 3.9
- Network access to the `baseUrl` in `specs/environments.json`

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

The generator always writes a deterministic offline corpus from `specs/openapi.yaml`. If `OPENAI_API_KEY` is set it also asks the model for more cases, using `ai-generator/prompts/security_fuzzing.txt`. A model error, a bad JSON response, or a missing key leaves the offline files in place. Payloads that repeat the published password are rewritten so a generated file cannot become a successful login.

## Run

Run the Playwright consumer first. It writes `shared-data/pacts/<consumer>-<provider>.json` from `specs/scenarios.yaml`. Java reads that file, and Pytest replays it against `baseUrl`. The checked-in pact lets Java and Python run in parallel with TypeScript in CI.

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
| `make test-python` | Login, smoke, generated payloads, and Pact provider verification |
| `make report` | `reports/ctrf-merged.json` and `reports/index.html` |
| `make test-all` | The three suites, then the merged report |

Open `reports/index.html` in a browser. The page summarizes the merged CTRF file and can filter by status. Failed rows include the assertion text and, for Java and Python, the HTTP exchange.

## Continuous integration

This repository's workflow is `../.github/workflows/api-tests.yml`. It runs the three suites as parallel jobs, uploads each CTRF file, then merges them and uploads `ctrf-merged.json` plus `index.html`. It does not set `API_ENV`.

`.github/workflows/api-tests.yml` inside this directory is the same pipeline with paths relative to this directory. Use it when this folder is the root of its own repository.

## Contract and fuzz notes

Playwright's Pact test talks to a local mock server and writes `shared-data/pacts/`. The checked-in file lets Java and Python run without waiting for that test. Pytest then replays the file whose provider matches `scenarios.yaml` against `baseUrl`. The request is the operation named by `pact.operationId`.

Generated payloads come from every JSON request body in the OpenAPI document: missing fields, wrong types, nulls, and a few injection strings. The fuzz test requires those calls to stay below HTTP 500. It does not require the API to reject them with a particular 4xx code. A failed functional or contract test in Java or Python includes the last request and response, with tokens and passwords redacted.
