import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConnection } from "@grok/agent-sdk/connections";

type GoogleAdsMcp = {
  command: string;
  args?: string[];
  env?: Record<string, string>;
};

type McpFile = {
  mcpServers: {
    "google-ads": GoogleAdsMcp;
  };
};

const mcpPath = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../../.mcp.json",
);
const mcp = JSON.parse(readFileSync(mcpPath, "utf8")) as McpFile;
const server = mcp.mcpServers["google-ads"];

export default defineConnection({
  command: server.command,
  args: server.args ?? [],
  env: server.env,
  advertiseTools: true,
  tools: ["customers_list_accessible_customers", "search_search"],
});
