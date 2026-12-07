import { expect, test, type APIRequestContext, type APIResponse } from "@playwright/test";
import { loadEnvironment } from "../../support/environment";
import {
  applyPath,
  loadScenarios,
  loadSpec,
  operation,
  readPath,
  substitute,
  valuesEqual,
  type Expectation,
  type SmokeStep,
} from "../../support/contract";

const environment = loadEnvironment();
const spec = loadSpec();
const scenarios = loadScenarios();

test.describe("scenario contract", () => {
  test("login matches the scenario", async ({ request }) => {
    const response = await send(request, scenarios.login.operationId, {}, scenarios.login.query ?? {}, undefined);
    await assertScenario(response, scenarios.login.success, {});
  });

  test("smoke calls match the scenario", async ({ request }) => {
    test.setTimeout(60_000);
    const saved: Record<string, unknown> = {};
    for (const step of scenarios.smoke) {
      const response = await send(
        request,
        step.operationId,
        (substitute(step.path ?? {}, saved) ?? {}) as Record<string, unknown>,
        (substitute(step.query ?? {}, saved) ?? {}) as Record<string, unknown>,
        substitute(step.body, saved),
      );
      const body = await assertScenario(response, step.expect, saved);
      remember(step, body, saved);
    }
  });
});

async function send(
  request: APIRequestContext,
  operationId: string,
  pathParams: Record<string, unknown>,
  query: Record<string, unknown>,
  body: unknown,
): Promise<APIResponse> {
  const target = operation(spec, operationId);
  const params = { ...credentialQuery(target.path, operationId), ...query };
  return request.fetch(applyPath(target.path, pathParams), {
    method: target.method,
    params,
    data: body === undefined ? undefined : body,
  });
}

function credentialQuery(template: string, operationId: string): Record<string, string> {
  if (operationId !== scenarios.login.operationId) {
    return {};
  }
  const defined = new Set(queryParameterNames(template));
  const credentials: Record<string, string> = {};
  if (defined.has("username")) {
    credentials.username = environment.auth.username;
  }
  if (defined.has("password")) {
    credentials.password = environment.auth.password;
  }
  return credentials;
}

function queryParameterNames(template: string): string[] {
  const methods = ((spec.paths as Record<string, Record<string, { parameters?: Array<{ name: string; in: string }> }>>)[template] ?? {});
  const target = operation(spec, scenarios.login.operationId);
  const parameters = methods[target.method.toLowerCase()]?.parameters ?? [];
  return parameters.filter((parameter) => parameter.in === "query").map((parameter) => parameter.name);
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
  if (expectation.kind === "object") {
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

function remember(step: SmokeStep, body: unknown, saved: Record<string, unknown>): void {
  for (const [name, expression] of Object.entries(step.save ?? {})) {
    saved[name] = readPath(body, expression);
  }
}
