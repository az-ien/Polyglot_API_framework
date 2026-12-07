import fs from "fs";
import path from "path";
import yaml from "js-yaml";
import { frameworkRoot } from "./environment";

export interface Operation {
  operationId: string;
  method: string;
  path: string;
}

export interface Expectation {
  status: number;
  bodyContains?: string;
  kind?: "array" | "object";
  minItems?: number;
  itemsRequired?: string[];
  required?: string[];
  equals?: Record<string, unknown>;
}

export interface SmokeStep {
  id: string;
  operationId: string;
  query?: Record<string, unknown>;
  path?: Record<string, unknown>;
  body?: Record<string, unknown>;
  expect: Expectation;
  save?: Record<string, string>;
}

export interface LoginStep {
  operationId: string;
  query?: Record<string, unknown>;
  body?: Record<string, unknown>;
  success: Expectation;
  save?: Record<string, string>;
}

export interface AuthUse {
  header: string;
  scheme?: string;
  value: string;
}

export interface Scenarios {
  consumer: string;
  provider: string;
  login?: LoginStep;
  auth?: AuthUse;
  pact: { operationId: string; query?: Record<string, unknown> };
  smoke: SmokeStep[];
}

type Json = Record<string, unknown>;

export function loadDocument(name: string): Json {
  const file = path.join(frameworkRoot(), "specs", name);
  return yaml.load(fs.readFileSync(file, "utf8")) as Json;
}

export function loadScenarios(): Scenarios {
  return loadDocument("scenarios.yaml") as unknown as Scenarios;
}

export function loadSpec(): Json {
  return loadDocument("openapi.yaml");
}

export function operationsById(spec: Json): Map<string, Operation> {
  const found = new Map<string, Operation>();
  const paths = (spec.paths ?? {}) as Record<string, Record<string, Json>>;
  for (const [template, methods] of Object.entries(paths)) {
    for (const [method, operation] of Object.entries(methods)) {
      if (!operation || typeof operation.operationId !== "string") {
        continue;
      }
      found.set(operation.operationId, {
        operationId: operation.operationId,
        method: method.toUpperCase(),
        path: template,
      });
    }
  }
  return found;
}

export function operation(spec: Json, operationId: string): Operation {
  const found = operationsById(spec).get(operationId);
  if (!found) {
    throw new Error(`OpenAPI operationId '${operationId}' was not found`);
  }
  return found;
}

export function responseSchema(spec: Json, operationId: string): Json | undefined {
  const target = operation(spec, operationId);
  const methods = ((spec.paths as Record<string, Record<string, Json>>)[target.path] ?? {});
  const node = methods[target.method.toLowerCase()];
  const responses = (node.responses ?? {}) as Record<string, Json>;
  const success = responses["200"] ?? responses["201"];
  const content = (success?.content ?? {}) as Record<string, Json>;
  const media = content["application/json"];
  const schema = media?.schema as Json | undefined;
  return schema ? (resolveRef(spec, schema) as Json) : undefined;
}

export function resolveRef(spec: Json, node: unknown): unknown {
  const seen = new Set<string>();
  let current = node;
  while (isRecord(current) && typeof current.$ref === "string") {
    const ref = current.$ref;
    if (seen.has(ref) || !ref.startsWith("#/")) {
      break;
    }
    seen.add(ref);
    let cursor: unknown = spec;
    for (const part of ref.slice(2).split("/")) {
      cursor = (cursor as Json)[part];
    }
    current = cursor;
  }
  if (Array.isArray(current)) {
    return current.map((item) => resolveRef(spec, item));
  }
  if (isRecord(current)) {
    return Object.fromEntries(Object.entries(current).map(([key, value]) => [key, resolveRef(spec, value)]));
  }
  return current;
}

export function substitute(value: unknown, vars: Record<string, unknown>): unknown {
  if (typeof value === "string") {
    const exact = value.match(/^\{\{\s*([\w.]+)\s*\}\}$/);
    if (exact) {
      return vars[exact[1]];
    }
    return value.replace(/\{\{\s*([\w.]+)\s*\}\}/g, (_match, name: string) => String(vars[name]));
  }
  if (Array.isArray(value)) {
    return value.map((item) => substitute(item, vars));
  }
  if (isRecord(value)) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, substitute(item, vars)]));
  }
  return value;
}

export function readPath(body: unknown, expression: string): unknown {
  const parts = expression.replace(/\[(\d+)\]/g, ".$1").split(".").filter(Boolean);
  let current = body;
  for (const part of parts) {
    if (Array.isArray(current)) {
      current = current[Number(part)];
    } else if (isRecord(current)) {
      current = current[part];
    } else {
      throw new Error(`Cannot read '${expression}' from the response`);
    }
  }
  return current;
}

export function applyPath(template: string, pathParams: Record<string, unknown>): string {
  let resolved = template;
  for (const [key, value] of Object.entries(pathParams)) {
    resolved = resolved.replace(`{${key}}`, encodeURIComponent(String(value)));
  }
  return resolved.replace(/^\/+/, "");
}

export function seedAuth(username?: string, password?: string): Record<string, unknown> {
  return {
    "auth.username": username,
    "auth.password": password,
  };
}

export function authorizationHeader(auth: AuthUse | undefined, saved: Record<string, unknown>): Record<string, string> {
  if (!auth) {
    return {};
  }
  const secret = substitute(auth.value, saved);
  const rendered = auth.scheme ? `${auth.scheme} ${String(secret)}` : String(secret);
  return { [auth.header]: rendered };
}

export function valuesEqual(actual: unknown, expected: unknown): boolean {
  if (typeof actual === "number" && typeof expected === "number") {
    return actual === expected;
  }
  return String(actual) === String(expected);
}

function isRecord(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
