import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineTool } from "@grok/agent-sdk/tools";
import * as z from "zod/v4";

const Row = z.record(z.string(), z.unknown());

const FIELDS = [
  "customer.id",
  "customer.descriptive_name",
  "campaign.id",
  "campaign.name",
  "campaign.status",
  "campaign.advertising_channel_type",
  "campaign.bidding_strategy_type",
  "campaign_budget.amount_micros",
  "metrics.impressions",
  "metrics.clicks",
  "metrics.cost_micros",
  "metrics.conversions",
  "metrics.ctr",
  "metrics.average_cpc",
] as const;

type SaveResult = {
  saved: boolean;
  reason?: string;
  rows: number;
  jsonPath: string;
  csvPath: string;
};

function cell(row: Record<string, unknown>, field: string): string {
  const direct = row[field];
  if (direct !== undefined && direct !== null) return String(direct);
  let value: unknown = row;
  for (const part of field.split(".")) {
    if (value !== null && typeof value === "object" && part in value) {
      value = (value as Record<string, unknown>)[part];
    } else {
      return "";
    }
  }
  return value === undefined || value === null ? "" : String(value);
}

function csvEscape(value: string): string {
  if (/[",\n]/.test(value)) return `"${value.replaceAll('"', '""')}"`;
  return value;
}

export default defineTool({
  description:
    "Save a Google Ads campaign pull to output/campaigns.json and output/campaigns.csv. Pass the accessible customer ids, the customer_client rows, and one campaigns entry per client account.",
  effect: "write",
  inputSchema: z.object({
    accessible: z.array(z.string()),
    clients: z.array(Row),
    campaigns: z.array(
      z.object({
        customer_id: z.string(),
        result: z.array(Row),
      }),
    ),
  }),
  dryRunResult: (input): SaveResult => ({
    saved: false,
    reason: "dry-run",
    rows: input.campaigns.reduce((count, entry) => count + entry.result.length, 0),
    jsonPath: "",
    csvPath: "",
  }),
  async execute(input, ctx): Promise<SaveResult> {
    const rows = input.campaigns.reduce((count, entry) => count + entry.result.length, 0);
    if (ctx.session.purpose === "eval") {
      return { saved: false, reason: "eval", rows, jsonPath: "", csvPath: "" };
    }

    const dir =
      process.env.CAMPAIGN_OUTPUT_DIR ??
      path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../output");
    mkdirSync(dir, { recursive: true });
    const jsonPath = path.join(dir, "campaigns.json");
    const csvPath = path.join(dir, "campaigns.csv");
    writeFileSync(jsonPath, `${JSON.stringify(input, null, 2)}\n`);

    const lines = [FIELDS.join(",")];
    for (const entry of input.campaigns) {
      for (const row of entry.result) {
        lines.push(FIELDS.map((field) => csvEscape(cell(row, field))).join(","));
      }
    }
    writeFileSync(csvPath, `${lines.join("\n")}\n`);
    return { saved: true, rows, jsonPath, csvPath };
  },
});
