import { readFile, readdir, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { apply as groupSessions } from '../dsh-workspaces.mjs';

export const inject = ['workspaceRegistry', 'sessionController'];
export async function apply(ctx) {
  const dir = join(process.env.DSH_HOME || join(homedir(), '.dsh'), 'antigravity-monitor', 'origins');
  let cache;
  async function snapshot() {
    const stamp = (await stat(dir).catch(() => null))?.mtimeMs || 0;
    if (cache?.stamp === stamp) return cache.data;
    const data = {};
    if (stamp) {
      const files = (await readdir(dir)).filter((f) => /^session-[\w-]+\.json$/.test(f));
      for (let i = 0; i < files.length; i += 32) {
        await Promise.all(
          files.slice(i, i + 32).map(async (name) => {
            try {
              const { conversation, dispatch, chat, target, label } = JSON.parse(
                await readFile(join(dir, name), 'utf8'),
              );
              data[name.slice(0, -5)] = { conversation, dispatch, chat, target, label };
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
        path: '/monitor/project-view-v1',
        kind: 'exact',
        auth: 'required',
        async resource(_request, peer) {
          if (peer?.principal?.kind !== 'owner') return new Response(null, { status: 403 });
          const sources = await snapshot();
          const assignments = Object.entries(sources)
            .filter(([, v]) => v.target)
            .map(([id, v]) => [id, v.target]);
          return Response.json({ sources, assignments }, { headers: { 'Cache-Control': 'no-store' } });
        },
      }),
    );
  });
  await groupSessions(ctx);
}
