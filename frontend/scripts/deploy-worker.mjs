import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const frontendDir = dirname(dirname(fileURLToPath(import.meta.url)));
const projectDir = dirname(frontendDir);
const envPath = join(projectDir, ".env.cloudflare.local");
const wranglerCli = join(frontendDir, "node_modules", "wrangler", "bin", "wrangler.js");

if (!existsSync(envPath)) {
  console.error(`Missing ${envPath}. Copy .env.cloudflare.example and fill it in.`);
  process.exit(1);
}

const env = { ...process.env };
for (const line of readFileSync(envPath, "utf8").split(/\r?\n/)) {
  const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/);
  if (!match) continue;
  env[match[1]] = match[2].trim().replace(/^(['"])(.*)\1$/, "$2");
}

for (const key of ["CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"]) {
  if (!env[key]) {
    console.error(`${key} is missing from ${envPath}.`);
    process.exit(1);
  }
}

env.XDG_CONFIG_HOME = join(projectDir, ".wrangler-config");
const deployArgs = [
  wranglerCli,
  "deploy",
  "--config",
  join(projectDir, "wrangler.toml"),
];
if (env.BACKEND_ORIGIN) {
  deployArgs.push("--var", `BACKEND_ORIGIN:${env.BACKEND_ORIGIN}`);
}
const result = spawnSync(
  process.execPath,
  deployArgs,
  { cwd: projectDir, env, stdio: "inherit" },
);

process.exit(result.status ?? 1);
