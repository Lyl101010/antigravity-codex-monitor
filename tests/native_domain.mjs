// Exercise DSH's default schedule backend and the desktop bridge without Electron.
import {startBridge} from '../plugin/scripts/monitor-view/bridge.mjs';
import {installAutomation} from '../plugin/scripts/dsh-automation.mjs';
import {activate} from '../plugin/scripts/dsh-session.mjs';

export function apply(ctx) {
  // The CLI has no Electron session controller. Use native agent admission.
  ctx.on('schedule/resolve-agent', sid => activate(ctx, {session: sid}));
  installAutomation(ctx, 'desktop');
  const hold = setInterval(() => {}, 60000);
  ctx.effect(() => () => clearInterval(hold));
  void ctx.get('loader').await().then(() => startBridge(ctx, 'desktop'));
}
