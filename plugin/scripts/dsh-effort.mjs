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
    const model = await ctx.llm.resolveModelInfo(selection.provider, selection.model, signal);
    const supported = model.reasoning?.efforts.map(effort => effort.id) || [];
    const effort = requested.find(tier => supported.includes(tier)) || model.reasoning?.defaultEffort;
    if (effort && effort !== selection.reasoningEffort) {
      agent.model.select({ ...selection, reasoningEffort: effort });
    }
  });
}
