import { visibleBadges } from './remote.mjs';
import { recoverTransfers } from '../dsh-transfer.mjs';
import { watchSessions } from './sync.mjs';
import { startBridge } from './bridge.mjs';
import { installAutomation } from '../dsh-automation.mjs';
import { readFile, readdir, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { apply as groupSessions } from '../dsh-workspaces.mjs';

export const inject = ['workspaceRegistry', 'sessionController'];
export async function apply(ctx) {
  if (ctx.on && ctx.get?.('loader')) {
    // The native scheduler starts driving overdue tasks as soon as it opens
    // its domain. Install both admission hooks before the first filesystem
    // await, or a retired desktop replica can run during history recovery.
    if (ctx.get('schedule') && ctx.get('agents')) installAutomation(ctx,'desktop');
    else ctx.inject(['schedule','agents'], () => { installAutomation(ctx,'desktop'); });
    await watchSessions(ctx,'desktop');
  }
  const dir = join(process.env.DSH_HOME || join(homedir(), '.dsh'), 'antigravity-monitor', 'origins');
  let cache;
  const revision = async () => (await stat(dir, { bigint: true }).catch(() => null))?.mtimeNs || 0n;
  async function snapshot() {
    const stamp = await revision();
    if (cache?.stamp === stamp) return cache.data;
    const data = {};
    if (stamp) {
      const files = (await readdir(dir)).filter((f) => /^session-[\w-]+\.json$/.test(f));
      for (let i = 0; i < files.length; i += 32) {
        await Promise.all(
          files.slice(i, i + 32).map(async (name) => {
            try {
              const { conversation, dispatch, chat, imported, unmanaged } = JSON.parse(
                await readFile(join(dir, name), 'utf8'),
              );
              if (!imported && !unmanaged && conversation && dispatch)
                data[name.slice(0, -5)] = { conversation, dispatch, chat };
            } catch {} // deletion or atomic replacement
          }),
        );
      }
    }
    cache = { stamp, data };
    return data;
  }
  ctx.inject(['webServer'], (scope) => {
    scope.effect(() =>
      scope.webServer.register({
        path: '/monitor/origin-badges-v2',
        kind: 'exact',
        auth: 'required',
        async resource(_request, peer) {
          const principal = peer?.principal;
          if (!principal) return new Response(null, { status: 403 });
          const sources = visibleBadges(scope, principal, await snapshot());
          if (!sources) return new Response(null, { status: 403 });
          return Response.json({ sources }, { headers: { 'Cache-Control': 'no-store' } });
        },
      }),
    );
  });
  await groupSessions(ctx, async (changed) => {
    if (changed) cache = undefined;
  });
  // Preset discovery must run after the Cordis loader settles.
  if (ctx.get?.('loader'))
    void ctx
      .get('loader')
      .await()
      .then(() => recoverTransfers(ctx))
      .then(() => startBridge(ctx))
      .catch((e) => console.warn('Monitor bridge', String(e)));
}
