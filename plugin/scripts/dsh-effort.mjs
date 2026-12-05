// Prefer the requested tier, then a tier the selected model actually offers.
const tiers = {
  low: ['low', 'minimal', 'medium', 'high'],
  medium: ['medium', 'high', 'low'],
  high: ['high', 'medium', 'max'],
  xhigh: ['xhigh', 'max', 'high', 'medium'],
  max: ['max', 'xhigh', 'high', 'medium'],
  ultra: ['ultra', 'max', 'xhigh', 'high', 'medium'],
};

export function apply(ctx) {
  const requested = tiers[process.env.ANTIGRAVITY_MONITOR_DSH_EFFORT];
  if (!requested) throw new Error('Missing or invalid dispatch effort');
  ctx.on('agent/created', async ({ agent, signal }) => {
    if (agent.session.header.origin === 'subagent') return;
    const selection = agent.model.current();
    if (!selection) return;
    const modelId = process.env.ANTIGRAVITY_MONITOR_DSH_MODEL_OVERRIDE || selection.model;
    const model = await ctx.llm.resolveModelInfo(selection.provider, modelId, signal);
    const supported = model.reasoning?.efforts.map(effort => effort.id) || [];
    const override = process.env.ANTIGRAVITY_MONITOR_DSH_EFFORT_OVERRIDE;
    if (override && !supported.includes(override)) {
      throw new Error(`DSH model ${modelId} does not support reasoning effort ${override}`);
    }
    const effort = override || requested.find(tier => supported.includes(tier)) || model.reasoning?.defaultEffort;
    if (modelId !== selection.model || (effort && effort !== selection.reasoningEffort)) {
      agent.model.select({provider: selection.provider, model: modelId, ...(effort ? {reasoningEffort: effort} : {})});
    }
  });
}
