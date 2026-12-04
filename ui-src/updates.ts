type Notice = {from_version: string; to_version: string; message: string};
export type UpdateState = {
  installed_version: string;
  latest_release_version?: string;
  available_version?: string;
  release_highlights?: string[];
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
  const dialog = document.getElementById('release-dialog') as HTMLDialogElement;
  const notes = document.getElementById('release-notes')!;
  const installButton = document.getElementById('release-install') as HTMLButtonElement;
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
  let offerPending = false;
  let deferredVersion = '';
  const preferenceKey = 'ag_monitor_deferred_release';
  try { deferredVersion = localStorage.getItem(preferenceKey) || ''; } catch { /* Storage is optional in the host. */ }

  function showOffer(): void {
    const version = state.available_version;
    if (!offerPending || !version || document.hidden || (!dialog.open && document.querySelector('dialog[open]'))) return;
    offerPending = false;
    document.getElementById('release-current')!.textContent = '当前 v' + state.installed_version;
    document.getElementById('release-title')!.textContent = 'v' + version;
    const link = document.getElementById('release-link') as HTMLAnchorElement;
    link.href = 'https://github.com/Lyl101010/antigravity-codex-monitor/releases/tag/v' + encodeURIComponent(version);
    const highlights = state.release_highlights || [];
    notes.replaceChildren(...highlights.map(text => {
      const item = document.createElement('li');
      item.textContent = text;
      return item;
    }));
    notes.hidden = !highlights.length;
    document.getElementById('release-empty')!.hidden = !!highlights.length;
    const major = document.getElementById('release-major')!;
    major.textContent = state.major_update?.message || '';
    major.hidden = !major.textContent;
    installButton.textContent = '更新到 v' + version;
    if (!dialog.open) dialog.showModal();
  }

  function deferOffer(): void {
    deferredVersion = state.available_version || '';
    try { localStorage.setItem(preferenceKey, deferredVersion); } catch { /* Keep the choice for this panel. */ }
    offerPending = false;
    dialog.close();
  }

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
    for (const control of checkButtons) {
      control.disabled = checking || installing || !!waiting;
      if (state.installed_version) {
        control.title = 'Monitor 已安装 v' + state.installed_version + '，检查更新';
        const version = control.querySelector?.('.monitor-version');
        if (version) version.textContent = 'v' + state.installed_version;
      }
    }
    const notice = state.upgrade_notice;
    migration.hidden = !notice;
    if (notice) {
      migrationTitle.textContent = '大版本更新 · v' + notice.from_version + ' → v' + notice.to_version;
      migrationBody.textContent = notice.message;
    }
    const available = state.available_version;
    bar.hidden = !actionError && !state.reload_required && !waiting && !installing;
    const reload = '已安装 v' + state.installed_version + '。重新加载 Monitor MCP 或重启 Antigravity 后生效。';
    message.textContent = installing ? '正在下载、安装并验证新版…'
      : waiting ? '任务还在运行。完成后将更新到 v' + waiting + '，等待期间请保持面板打开。'
      : state.reload_required ? reload : actionError;
    button.hidden = installing || !!state.reload_required || (!waiting && !available);
    button.disabled = installing;
    button.textContent = waiting ? '取消等待' : '查看更新';
  }

  async function check(manual = false): Promise<void> {
    if (checking || installing || waiting) return;
    checking = true;
    const snapshot = revision;
    lastCheck = Date.now();
    if (manual) showCheckToast('正在检查 GitHub 正式版…');
    draw();
    try {
      const next = await call('check', manual ? {manual:'true'} : {});
      if (snapshot !== revision) return;
      state = next;
      actionError = '';
      offerPending = !!next.available_version && !next.reload_required && !next.check_error
        && (manual || dialog.open || next.available_version !== deferredVersion);
      if (dialog.open && !offerPending) dialog.close();
      showOffer();
      if (manual) {
        if (next.check_error) showCheckToast(next.check_error);
        else if (next.available_version || next.reload_required) showCheckToast('');
        else if (next.installed_version === next.latest_release_version) showCheckToast('已是最新正式版 v' + next.installed_version);
        else {
          const published = next.latest_release_version ? '，GitHub 正式版 v' + next.latest_release_version : '';
          showCheckToast('本机已安装 v' + next.installed_version + published);
        }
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
      offerPending = true;
      showOffer();
    }
  };
  document.getElementById('release-later')!.onclick = deferOffer;
  dialog.oncancel = event => { event.preventDefault(); deferOffer(); };
  installButton.onclick = () => {
    if (!dialog.open || !state.available_version) return;
    dialog.close();
    void apply(state.available_version);
  };
  document.addEventListener('close', showOffer, true);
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
    showOffer();
    if (!document.hidden && Date.now() - lastCheck >= SIX_HOURS) void check();
  });
  window.addEventListener('pagehide', cancelWaiting);
  return {cancelWaiting, opened() { if (Date.now() - lastCheck >= 60000) void check(); }};
}
