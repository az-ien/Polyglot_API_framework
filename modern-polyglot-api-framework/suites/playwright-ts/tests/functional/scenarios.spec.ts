import { expect, test, type APIRequestContext, type APIResponse } from "@playwright/test";
import { loadEnvironment } from "../../support/environment";
import {
  applyPath,
  authorizationHeader,
  loadScenarios,
  loadSpec,
  operation,
  readPath,
  seedAuth,
  substitute,
  valuesEqual,
  type Expectation,
  type LoginStep,
} from "../../support/contract";

const environment = loadEnvironment();
const spec = loadSpec();
const scenarios = loadScenarios();

test.describe("scenario contract", () => {
  test("login matches the scenario", async ({ request }) => {
    test.skip(scenarios.login === undefined, "this scenario has no login");
    const saved = seedAuth(environment.auth?.username, environment.auth?.password);
    await performLogin(request, scenarios.login as LoginStep, saved);
  });

  test("smoke calls match the scenario", async ({ request }) => {
    test.setTimeout(60_000);
    const saved = seedAuth(environment.auth?.username, environment.auth?.password);
    let headers: Record<string, string> = {};
    if (scenarios.login && scenarios.auth) {
      await performLogin(request, scenarios.login, saved);
      headers = authorizationHeader(scenarios.auth, saved);
    }
    for (const step of scenarios.smoke) {
      const response = await send(
        request,
        step.operationId,
        (substitute(step.path ?? {}, saved) ?? {}) as Record<string, unknown>,
        (substitute(step.query ?? {}, saved) ?? {}) as Record<string, unknown>,
        substitute(step.body, saved),
        headers,
      );
      const body = await assertScenario(response, step.expect, saved);
      remember(step.save, body, saved);
    }
  });
});

async function performLogin(
  request: APIRequestContext,
  login: LoginStep,
  saved: Record<string, unknown>,
): Promise<void> {
  const body = login.body === undefined ? undefined : substitute(login.body, saved);
  const query = {
    ...(body === undefined ? credentialQuery(login.operationId) : {}),
    ...((substitute(login.query ?? {}, saved) ?? {}) as Record<string, unknown>),
  };
  const response = await send(request, login.operationId, {}, query, body, {});
  const parsed = await assertScenario(response, login.success, saved);
  remember(login.save, parsed, saved);
}

async function send(
  request: APIRequestContext,
  operationId: string,
  pathParams: Record<string, unknown>,
  query: Record<string, unknown>,
  body: unknown,
  headers: Record<string, string>,
): Promise<APIResponse> {
  const target = operation(spec, operationId);
  return request.fetch(applyPath(target.path, pathParams), {
    method: target.method,
    params: query,
    data: body === undefined ? undefined : body,
    headers,
  });
}

function credentialQuery(operationId: string): Record<string, string> {
  const target = operation(spec, operationId);
  const methods = ((spec.paths as Record<string, Record<string, { parameters?: Array<{ name: string; in: string }> }>>)[
    target.path
  ] ?? {});
  const parameters = methods[target.method.toLowerCase()]?.parameters ?? [];
  const defined = new Set(parameters.filter((parameter) => parameter.in === "query").map((parameter) => parameter.name));
  const credentials: Record<string, string> = {};
  if (defined.has("username") && environment.auth?.username) {
    credentials.username = environment.auth.username;
  }
  if (defined.has("password") && environment.auth?.password) {
    credentials.password = environment.auth.password;
  }
  return credentials;
}

async function assertScenario(
  response: APIResponse,
  expectation: Expectation,
  saved: Record<string, unknown>,
): Promise<unknown> {
  expect(response.status()).toBe(expectation.status);
  if (expectation.bodyContains) {
    expect((await response.text()).toLowerCase()).toContain(expectation.bodyContains.toLowerCase());
    return null;
  }
  const body: unknown = await response.json();
  if (expectation.kind === "array") {
    expect(Array.isArray(body)).toBe(true);
    const items = body as Array<Record<string, unknown>>;
    expect(items.length).toBeGreaterThanOrEqual(expectation.minItems ?? 1);
    for (const field of expectation.itemsRequired ?? []) {
      expect(items[0][field]).toBeDefined();
    }
  }
  if (expectation.kind === "object" || (expectation.required ?? []).length > 0) {
    expect(typeof body).toBe("object");
    const record = body as Record<string, unknown>;
    for (const field of expectation.required ?? []) {
      expect(record[field]).toBeDefined();
    }
  }
  const expected = (substitute(expectation.equals ?? {}, saved) ?? {}) as Record<string, unknown>;
  const record = body as Record<string, unknown>;
  for (const [field, value] of Object.entries(expected)) {
    expect(valuesEqual(record[field], value)).toBe(true);
  }
  return body;
}

function remember(
  save: Record<string, string> | undefined,
  body: unknown,
  saved: Record<string, unknown>,
): void {
  for (const [name, expression] of Object.entries(save ?? {})) {
    saved[name] = readPath(body, expression);
  }
}
