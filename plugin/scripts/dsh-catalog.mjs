// Inspect the same provider that a headless task will use, without starting a session.
async function catalog(ctx) {
  await ctx.get('loader')?.await();
  const {provider, model} = ctx.agentDefaultModel.currentSelection();
  const listed = await ctx.llm.listModels(provider);
  const ids = [...new Set([model, ...listed.map(item => item.id)])].slice(0, 256);
  const rows = await Promise.all(ids.map(async id => {
    const info = await ctx.llm.resolveModelInfo(provider, id);
    return {model: id, configured: id === model, efforts: info.reasoning?.efforts.map(e => e.id) || []};
  }));
  process.stdout.write(JSON.stringify(rows) + '\n');
}

export function apply(ctx) {
  const exit = ctx.get('appExit');
  void catalog(ctx).then(() => exit(0), () => exit(1));
}
