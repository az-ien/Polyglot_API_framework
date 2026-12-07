# Modern polyglot API framework

One API contract, three test runners. TypeScript, Java, and Python all read the same OpenAPI file, the same scenario file, and the same environment file, then call the live [Swagger Petstore](https://petstore3.swagger.io/) at `https://petstore3.swagger.io/api/v3`. You change the API by editing those files. The test source stays as it is.

A push to `main` runs the three suites and merges their [CTRF](https://ctrf.io) results into one JSON file and a static HTML report.

## How a run works

The current Petstore scenario does four things, in order:

1. **Login.** `GET /user/login` with the username and password from `specs/environments.json`. Petstore answers with plain text that contains `logged in user session`.
2. **List.** `GET /pet/findByStatus?status=available`. The response must be an array with at least one pet that has `id` and `name`. The first pet's id is saved as `petId`.
3. **Read.** `GET /pet/{petId}` using that saved id. The returned pet's `id` must match.
4. **Write.** `POST /store/order` for that pet. The order's `petId`, `quantity`, and `status` must match what was sent.

Playwright also writes a Pact consumer file for the list call. Java checks each JSON response against the OpenAPI schema and checks that the Pact file describes that call. Python replays the Pact file against the live API and sends generated bad payloads, which must not return HTTP 500.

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
| `suites/python-pytest` | Pytest, HTTPX, Requests, Pydantic, Pact Python | Replays the Pact file against the live API, and sends every generated payload expecting a status below 500 |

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

## The scenario file

`specs/scenarios.yaml` is the test. Each `operationId` must exist in `specs/openapi.yaml`. A shortened Petstore smoke step looks like this:

```yaml
smoke:
  - id: available-pets
    operationId: findPetsByStatus
    query:
      status: available
    expect:
      status: 200
      kind: array
      minItems: 1
      itemsRequired: [id, name]
    save:
      petId: "[0].id"
  - id: pet-by-id
    operationId: getPetById
    path:
      petId: "{{petId}}"
    expect:
      status: 200
      kind: object
      required: [id, name]
      equals:
        id: "{{petId}}"
```

`save` stores a value for later steps. `"[0].id"` means the `id` of the first array element. `{{petId}}` is replaced with that saved value in a path, query, body, or `equals` check. `bodyContains` checks plain-text responses, which is how the Petstore login is asserted. `kind`, `required`, `itemsRequired`, `minItems`, and `equals` check JSON.

`pact.operationId` chooses the one call Playwright records as a consumer contract. The expected Pact body is built from the required primitive fields of that operation's 200 schema.

## Credentials

Credentials are optional. An API with no login needs no `auth` object in `specs/environments.json` and no `login` block in `specs/scenarios.yaml`. The login test is skipped, and smoke calls go out with no username, password, or `Authorization` header.

Petstore logs in with query parameters, so the scenario only names the operation. The runners add `username` and `password` from the environment because the OpenAPI operation declares those query parameters:

```yaml
login:
  operationId: loginUser
  success:
    status: 200
    bodyContains: logged in user session
```

A JSON login puts the credentials in the body and can save a token for later calls. `{{auth.username}}` and `{{auth.password}}` read the environment. When `login.body` is set, the runners do not also append those values as query parameters.

```yaml
login:
  operationId: login
  body:
    username: "{{auth.username}}"
    password: "{{auth.password}}"
  success:
    status: 200
    required: [accessToken]
  save:
    token: accessToken
auth:
  header: Authorization
  scheme: Bearer
  value: "{{token}}"
```

The `auth` block is applied only to smoke calls. The smoke test logs in first so it has the token, then sends `Authorization: Bearer <token>` on every following request. Leave `auth` out when later calls stay unauthenticated.

## Switching APIs

Replace three files, regenerate payloads, and run the suites. The TypeScript, Java, and Python sources do not change.

| File | Change |
| --- | --- |
| `specs/openapi.yaml` | Operations, parameters, request bodies, and response schemas |
| `specs/environments.json` | `baseUrl`. Add `auth.username` and `auth.password` only when the API has them |
| `specs/scenarios.yaml` | `pact.operationId` and the ordered `smoke` steps. Add `login` and `auth` only when the API has them |

Playwright joins URLs differently from the other two clients. `baseUrl` should include the API prefix, such as `https://petstore3.swagger.io/api/v3`, and OpenAPI paths should start with `/`. The Playwright client adds a trailing slash to the base URL and strips the leading slash from each path so the prefix is kept.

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
| `make test-python` | Login, smoke, generated payloads, and Pact provider verification |
| `make report` | `reports/ctrf-merged.json` and `reports/index.html` |
| `make test-all` | The three suites, then the merged report |

Open `reports/index.html` in a browser. The page summarizes the merged CTRF file and can filter by status. Failed rows include the assertion text and, for Java and Python, the HTTP exchange.

## Continuous integration

This repository's workflow is `../.github/workflows/api-tests.yml`. It runs the three suites as parallel jobs, uploads each CTRF file, then merges them and uploads `ctrf-merged.json` plus `index.html`.

`.github/workflows/api-tests.yml` inside this directory is the same pipeline with paths relative to this directory. Use it when this folder is the root of its own repository.

## Contract and fuzz notes

Playwright's Pact test talks to a local mock server and writes `shared-data/pacts/`. The checked-in file lets Java and Python run without waiting for that test. Pytest then replays the file against `baseUrl`. The current pact operation is `findPetsByStatus`, so verification sends `GET /pet/findByStatus?status=available`.

Java schema checks use the live response. The public Petstore is shared, so a pet stored by someone else can omit a required field such as `name` and fail that check even though the scenario itself is unchanged.

Generated payloads come from every JSON request body in the OpenAPI document: missing fields, wrong types, nulls, and a few injection strings. The fuzz test requires those calls to stay below HTTP 500. It does not require the API to reject them with a particular 4xx code. A failed functional or contract test in Java or Python includes the last request and response, with tokens and passwords redacted.
