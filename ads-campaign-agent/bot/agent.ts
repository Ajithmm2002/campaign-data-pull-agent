import { defineAgent } from "@grok/agent-sdk";

export default defineAgent({
  name: "Ads campaign agent",
  description:
    "Pulls Google Ads accounts and campaigns through the Google Ads MCP and saves them.",
  model: {
    id: "gemini-4-neon",
    params: [{ id: "reasoning_effort", value: "high" }],
  },
});
