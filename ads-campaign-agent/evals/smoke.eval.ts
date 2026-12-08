import { defineEval } from "@grok/agent-sdk/evals";

export default defineEval({
  tags: ["smoke"],
  description: "A save-only request writes the given campaign through save_campaign_pull.",
  async test(t) {
    await t.send(
      'Save only. Call save_campaign_pull with accessible ["1808000050"], clients [], and campaigns [{"customer_id":"1808000050","result":[{"campaign.id":"24602730371","campaign.name":"Search-1","campaign.status":"ENABLED"}]}]. Do not call Google Ads tools.',
    );
    t.succeeded();
    t.calledTool("save_campaign_pull");
  },
});
