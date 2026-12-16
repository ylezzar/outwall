import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.resolve(__dirname, "..");
const openapiPath = path.resolve(webDir, "../docs/openapi.json");
const committedPath = path.resolve(webDir, "src/api/generated.ts");

const tempDir = mkdtempSync(path.join(tmpdir(), "outwall-openapi-"));
const tempOutput = path.join(tempDir, "generated.ts");

try {
  const binName = process.platform === "win32" ? "openapi-typescript.cmd" : "openapi-typescript";
  const cliPath = path.resolve(webDir, "node_modules/.bin", binName);
  execFileSync(cliPath, [openapiPath, "-o", tempOutput], {
    cwd: webDir,
    stdio: "pipe",
  });

  const expected = readFileSync(tempOutput, "utf-8");
  const actual = readFileSync(committedPath, "utf-8");
  if (actual !== expected) {
    console.error(
      "OpenAPI TypeScript contract drift detected: src/api/generated.ts does not match ../docs/openapi.json. Run 'npm run gen:types'.",
    );
    process.exit(1);
  }
  console.log("OpenAPI TypeScript contract check passed (no drift).");
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
