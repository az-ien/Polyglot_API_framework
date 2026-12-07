import { defineConfig } from "@playwright/test";
import path from "path";
import { frameworkRoot, loadEnvironment } from "./support/environment";

const environment = loadEnvironment();
const reportsDir = path.join(frameworkRoot(), "reports");

export default defineConfig({
  testDir: "./tests",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: [
    ["list"],
    [
      "playwright-ctrf-json-reporter",
      {
        outputFile: "ctrf-playwright.json",
        outputDir: reportsDir,
        screenshot: true,
        testType: "api",
        appName: environment.name,
        testEnvironment: environment.name,
      },
    ],
  ],
  use: {
    baseURL: environment.baseUrl.endsWith("/") ? environment.baseUrl : `${environment.baseUrl}/`,
    extraHTTPHeaders: {
      Accept: "application/json",
    },
    trace: "retain-on-failure",
  },
});
