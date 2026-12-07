import fs from "fs";
import path from "path";

export interface AuthSettings {
  loginPath: string;
  username: string;
  password: string;
  expiresInMins: number;
}

export interface TargetEnvironment {
  name: string;
  baseUrl: string;
  auth: AuthSettings;
  resources: {
    products: string;
    carts: string;
  };
  requestTimeoutMs: number;
}

interface EnvironmentFile {
  activeEnvironment: string;
  environments: Record<string, TargetEnvironment>;
}

export function frameworkRoot(): string {
  let dir = path.resolve(__dirname, "..");
  for (let attempt = 0; attempt < 8; attempt += 1) {
    if (fs.existsSync(path.join(dir, "specs", "environments.json"))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) {
      break;
    }
    dir = parent;
  }
  throw new Error("Unable to locate specs/environments.json");
}

export function loadEnvironment(): TargetEnvironment {
  const root = frameworkRoot();
  const document = JSON.parse(
    fs.readFileSync(path.join(root, "specs", "environments.json"), "utf8"),
  ) as EnvironmentFile;
  const selected = process.env.API_ENV || document.activeEnvironment;
  const environment = document.environments[selected];
  if (!environment) {
    throw new Error(`Environment '${selected}' is not defined in specs/environments.json`);
  }
  return {
    ...environment,
    baseUrl: process.env.API_BASE_URL || environment.baseUrl,
    auth: {
      ...environment.auth,
      username: process.env.API_USERNAME || environment.auth.username,
      password: process.env.API_PASSWORD || environment.auth.password,
    },
  };
}
