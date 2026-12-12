// Prefer the requested tier, then a tier the selected model actually offers.
const tiers = {
  low: ['low', 'minimal', 'medium', 'high'],
  medium: ['medium', 'high', 'low'],
  high: ['high', 'medium', 'max'],
  xhigh: ['xhigh', 'max', 'high', 'medium'],
  max: ['max', 'xhigh', 'high', 'medium'],
  ultra: ['ultra', 'max', 'xhigh', 'high', 'medium'],
  persistent: ['persistent', 'ultra', 'max', 'xhigh', 'high', 'medium'],
};

export function resolveModelTarget(ctx, rawOverride, fallbackProvider, fallbackModel) {
  if (!rawOverride) return { provider: fallbackProvider, model: fallbackModel };
  const slash = rawOverride.indexOf('/');
  if (slash > 0 && slash < rawOverride.length - 1) {
    const prefix = rawOverride.slice(0, slash);
    const providers = typeof ctx.llm?.listProviders === 'function'
      ? ctx.llm.listProviders().map(p => p.id)
      : [];
    if (providers.includes(prefix)) {
      return { provider: prefix, model: rawOverride.slice(slash + 1) };
    }
  }
  return { provider: fallbackProvider, model: rawOverride };
}

export function apply(ctx) {
  const requested = tiers[process.env.ANTIGRAVITY_MONITOR_DSH_EFFORT];
  if (!requested) throw new Error('Missing or invalid dispatch effort');
  ctx.on('agent/created', async ({ agent, signal }) => {
    if (agent.session.header.origin === 'subagent') return;
    const selection = agent.model.current();
    if (!selection) return;
    const rawOverride = process.env.ANTIGRAVITY_MONITOR_DSH_MODEL_OVERRIDE || '';
    const { provider: targetProvider, model: targetModel } = resolveModelTarget(
      ctx, rawOverride, selection.provider, selection.model,
    );
    const model = await ctx.llm.resolveModelInfo(targetProvider, targetModel, signal);
    const supported = model.reasoning?.efforts.map(effort => effort.id) || [];
    const override = process.env.ANTIGRAVITY_MONITOR_DSH_EFFORT_OVERRIDE;
    if (override && !supported.includes(override)) {
      throw new Error(`DSH model ${targetModel} does not support reasoning effort ${override}`);
    }
    const effort = override || requested.find(tier => supported.includes(tier)) || model.reasoning?.defaultEffort;
    if (targetProvider !== selection.provider || targetModel !== selection.model || (effort && effort !== selection.reasoningEffort)) {
      agent.model.select({
        provider: targetProvider,
        model: targetModel,
        ...(effort ? { reasoningEffort: effort } : {}),
      });
    }
  });
}
