import { randomUUID } from 'node:crypto';
import { readdir, readFile, rename, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

let buildUserMessage;
async function makeUserMessage(text) {
  if (!buildUserMessage) {
    try {
      const mod = await import('@deepseek-ai/dsh-llm');
      if (typeof mod?.createUserMessage === 'function') {
        buildUserMessage = msgText => mod.createUserMessage({
          content: [{ type: 'text', text: msgText }],
          source: { kind: 'user' },
        });
      }
    } catch {
      // Test environments without @deepseek-ai/dsh-llm fall back to plain user-message shape.
    }
    if (!buildUserMessage) {
      buildUserMessage = msgText => ({
        id: randomUUID(),
        role: 'user',
        content: [{ type: 'text', text: msgText }],
        source: { kind: 'user' },
      });
    }
  }
  return buildUserMessage(text);
}

async function publish(file, value) {
  const temp = file + '.' + randomUUID() + '.tmp';
  await writeFile(temp, JSON.stringify(value), { mode: 0o600, flag: 'wx' });
  await rename(temp, file);
}

export function apply(ctx) {
  const dir = process.env.AGCM_DSH_STEER_DIR;
  const attempt = process.env.AGCM_DSH_ATTEMPT;
  if (!dir || !attempt) return;
  delete process.env.AGCM_DSH_STEER_DIR;
  const expectedSession = process.env.AGCM_DSH_SESSION || '';
  let rootAgent = null;
  let timer = null;
  let draining = false;
  const delivered = new Set();

  async function drain() {
    if (draining || !rootAgent || ctx.get('agents')?.get(rootAgent.id) !== rootAgent) return;
    draining = true;
    try {
      const names = (await readdir(dir)).filter(n => n.startsWith('steer-') && n.endsWith('.json')).sort();
      for (const name of names) {
        const file = join(dir, name);
        let rec;
        try {
          rec = JSON.parse(await readFile(file, 'utf8'));
        } catch {
          continue;
        }
        if (!rec || rec.attempt_id !== attempt || rec.session_id !== rootAgent.id
            || typeof rec.steer_id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(rec.steer_id)
            || typeof rec.message !== 'string' || !rec.message.trim()) {
          continue;
        }
        if (delivered.has(rec.steer_id)) {
          await unlink(file).catch(() => {});
          continue;
        }
        const mode = rec.delivery_mode === 'followup' ? 'followup' : 'steer';
        const msg = await makeUserMessage(rec.message);
        if (mode === 'followup' && typeof rootAgent.followup === 'function') {
          rootAgent.followup(msg);
        } else if (typeof rootAgent.steer === 'function') {
          rootAgent.steer(msg);
        } else {
          continue;
        }
        delivered.add(rec.steer_id);
        await publish(join(dir, 'sack-' + encodeURIComponent(rec.steer_id) + '.json'), {
          steer_id: rec.steer_id,
          attempt_id: attempt,
          session_id: rootAgent.id,
          delivery_mode: mode,
        });
        await unlink(file).catch(() => {});
      }
    } catch {
      // Directory may be torn down during shutdown.
    } finally {
      draining = false;
    }
  }

  ctx.on('agent/created', ({ agent }) => {
    if (!agent || agent.session?.header?.origin === 'subagent') return;
    if (expectedSession && agent.id !== expectedSession) return;
    if (!rootAgent) {
      rootAgent = agent;
      timer = setInterval(() => { void drain(); }, 100);
      timer.unref?.();
    }
  });

  ctx.on('dispose', () => {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  });
}
