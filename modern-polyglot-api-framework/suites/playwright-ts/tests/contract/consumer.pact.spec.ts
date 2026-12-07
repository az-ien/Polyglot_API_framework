import { expect, test } from "@playwright/test";
import path from "path";
import { MatchersV3, PactV4, SpecificationVersion } from "@pact-foundation/pact";
import { frameworkRoot } from "../../support/environment";
import { loadScenarios, loadSpec, operation, resolveRef, responseSchema } from "../../support/contract";

const { eachLike, integer, string, boolean: boolMatcher, decimal } = MatchersV3;
const spec = loadSpec();
const scenarios = loadScenarios();

const provider = new PactV4({
  consumer: scenarios.consumer,
  provider: scenarios.provider,
  dir: path.join(frameworkRoot(), "shared-data", "pacts"),
  spec: SpecificationVersion.SPECIFICATION_VERSION_V3,
  logLevel: "warn",
});

test("consumer contract is generated from the scenario operation", async () => {
  test.setTimeout(120_000);
  const target = operation(spec, scenarios.pact.operationId);
  const schema = responseSchema(spec, scenarios.pact.operationId);
  const example = schema ? exampleFor(schema) : { ok: true };

  await provider
    .addInteraction()
    .uponReceiving(`a request defined by ${scenarios.pact.operationId}`)
    .withRequest(target.method, target.path, (builder) => {
      if (scenarios.pact.query) {
        builder.query(Object.fromEntries(
          Object.entries(scenarios.pact.query).map(([key, value]) => [key, String(value)]),
        ));
      }
    })
    .willRespondWith(200, (builder) => {
      builder.jsonBody(example);
    })
    .executeTest(async (mockServer) => {
      const query = new URLSearchParams(
        Object.entries(scenarios.pact.query ?? {}).map(([key, value]) => [key, String(value)]),
      ).toString();
      const suffix = query ? `?${query}` : "";
      const response = await fetch(`${mockServer.url}${target.path}${suffix}`);
      expect(response.status).toBe(200);
      const body: unknown = await response.json();
      if (schema?.type === "array") {
        expect(Array.isArray(body)).toBe(true);
        expect((body as unknown[]).length).toBeGreaterThan(0);
      } else {
        expect(body).toBeTruthy();
      }
    });
});

function exampleFor(schema: Record<string, unknown>): unknown {
  const resolved = resolveRef(spec, schema) as Record<string, unknown>;
  if (resolved.type === "array") {
    return eachLike(exampleFor((resolved.items ?? {}) as Record<string, unknown>));
  }
  if (resolved.type === "object") {
    const required = new Set((resolved.required as string[] | undefined) ?? []);
    const properties = (resolved.properties ?? {}) as Record<string, Record<string, unknown>>;
    const body: Record<string, unknown> = {};
    for (const [name, property] of Object.entries(properties)) {
      if (required.size > 0 && !required.has(name)) {
        continue;
      }
      if (["string", "integer", "number", "boolean"].includes(String(property.type))) {
        body[name] = exampleFor(property);
      }
    }
    if (Object.keys(body).length === 0) {
      const [name, property] = Object.entries(properties).find(([, property]) =>
        ["string", "integer", "number", "boolean"].includes(String(property.type)),
      ) ?? ["sample", { type: "string" }];
      body[name] = exampleFor(property);
    }
    return body;
  }
  if (resolved.type === "integer") {
    return integer(1);
  }
  if (resolved.type === "number") {
    return decimal(1.5);
  }
  if (resolved.type === "boolean") {
    return boolMatcher(true);
  }
  return string("sample");
}
