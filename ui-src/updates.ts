type Notice = {from_version: string; to_version: string; message: string};
export type UpdateState = {
  installed_version: string;
  available_version?: string;
  reload_required?: boolean;
  upgrade_notice?: Notice | null;
  major_update?: Notice | null;
  waiting_for_tasks?: boolean;
  check_error?: string;
  error?: string;
};
export type UpdateAction = 'check' | 'install' | 'dismiss';
type Call = (action: UpdateAction, args: Record<string, string>) => Promise<UpdateState>;
const SIX_HOURS = 6 * 60 * 60 * 1000;

export function wireUpdates(call: Call) {
  const bar = document.getElementById('release-update')!;
  const message = document.getElementById('release-message')!;
  const toast = document.getElementById('release-toast')!;
  const button = document.getElementById('release-action') as HTMLButtonElement;
  const migration = document.getElementById('major-upgrade')!;
  const migrationTitle = document.getElementById('major-title')!;
  const migrationBody = document.getElementById('major-message')!;
  const dismiss = document.getElementById('major-dismiss') as HTMLButtonElement;
  const checkButtons = ['check-update-btn', 'menu-check-update'].map(id => document.getElementById(id) as HTMLButtonElement);
  let state: UpdateState = {installed_version: ''};
  let actionError = '';
  let toastTimer = 0;
  let installing = false;
  let checking = false;
  let waiting = '';
  let retry = 0;
  let waitId = 0;

  function showCheckToast(text: string): void {
    window.clearTimeout(toastTimer);
    toast.textContent = text;
    if (text) toastTimer = window.setTimeout(() => { toast.textContent = ''; }, 3000);
  }

  function cancelWaiting(): void {
    waitId++;
    window.clearTimeout(retry);
    showCheckToast('');
    waiting = '';
    draw();
  }
  let lastCheck = -Infinity;
  let revision = 0;

  function draw(): void {
    for (const control of checkButtons) control.disabled = checking || installing || !!waiting;
    const notice = state.upgrade_notice;
    migration.hidden = !notice;
    if (notice) {
      migrationTitle.textContent = '大版本更新 · v' + notice.from_version + ' → v' + notice.to_version;
      migrationBody.textContent = notice.message;
    }
    const available = state.available_version;
    bar.hidden = !available && !actionError && !state.reload_required && !waiting && !installing;
    const reload = '已安装 v' + state.installed_version + '。重新加载 Monitor MCP 或重启 Antigravity 后生效。';
    const major = state.major_update;
    const discovery = major ? '大版本更新 · ' + major.message : '有新的 Monitor 正式版';
    message.textContent = installing ? '正在下载、安装并验证新版…'
      : waiting ? '任务还在运行。完成后将更新到 v' + waiting + '，等待期间请保持面板打开。'
      : state.reload_required ? reload : actionError || (available ? discovery : '');
    button.hidden = installing || !!state.reload_required || (!waiting && !available);
    button.disabled = installing;
    button.textContent = waiting ? '取消等待' : '更新到 v' + (available || '');
  }

  async function check(manual = false): Promise<void> {
    if (checking || installing || waiting) return;
    checking = true;
    const snapshot = revision;
    lastCheck = Date.now();
    if (manual) showCheckToast('正在检查 GitHub 正式版…');
    draw();
    try {
      const next = await call('check', {});
      if (snapshot !== revision) return;
      state = next;
      actionError = '';
      if (manual) {
        const current = !next.available_version && !next.reload_required;
        showCheckToast(next.check_error || (current ? '已是最新正式版 v' + next.installed_version : ''));
      }
    } catch {
      if (manual && snapshot === revision) showCheckToast('检查失败，请稍后再试。刚完成升级时，请先重新加载 Monitor MCP。');
    } finally {
      checking = false;
      draw();
    }
  }

  async function apply(version: string): Promise<void> {
    if (installing) return;
    revision++;
    const intent = waitId;
    installing = true;
    actionError = '';
    showCheckToast('');
    draw();
    try {
      const next = await call('install', {version});
      if (next.waiting_for_tasks) {
        if (intent !== waitId) return;
        waiting = version;
        retry = window.setTimeout(() => void apply(version), 15000);
      } else {
        waiting = '';
        state = next;
      }
    } catch (err) {
      waiting = '';
      actionError = err instanceof Error ? err.message : '更新失败，请稍后重试。';
      // Refresh a superseded offer without approving a different version.
      try { state = await call('check', {}); } catch { /* Keep the last known version for retry. */ }
    } finally {
      installing = false;
      draw();
    }
  }

  button.onclick = () => {
    if (waiting) {
      cancelWaiting();
    } else if (state.available_version) {
      void apply(state.available_version);
    }
  };
  dismiss.onclick = async () => {
    const notice = state.upgrade_notice;
    if (!notice) return;
    dismiss.disabled = true;
    try {
      const next = await call('dismiss', {from_version: notice.from_version, to_version: notice.to_version});
      revision++;
      state.upgrade_notice = next.upgrade_notice;
    } catch {
      actionError = '提醒暂未关闭，请稍后再试。';
    } finally { dismiss.disabled = false; draw(); }
  };
  for (const control of checkButtons) {
    control.hidden = false;
    control.onclick = () => void check(true);
  }
  window.setInterval(() => void check(), SIX_HOURS);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - lastCheck >= SIX_HOURS) void check();
  });
  window.addEventListener('pagehide', cancelWaiting);
  return {cancelWaiting, opened() { if (Date.now() - lastCheck >= 60000) void check(); }};
}
