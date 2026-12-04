import { tr } from './language';
export type StopTarget = { dispatch_id: string; run_token: string; conversation_id: string; all_history: boolean };
type Target = { title: string; session_id: string; dispatch_id: string; conversation_id: string; all_history: boolean; stop?: StopTarget };
export type DeleteReply = { confirmation?: string; count?: number; native?: boolean; executor?: string; deleted?: boolean; dispatch_ids?: string[]; error?: string };

export function wireConversationMenu(find: (sid: string) => Target | undefined,
    request: (target: Target, confirmation: string) => Promise<DeleteReply>,
    deleted: (target: Target, ids: string[]) => void, requestStop: (run: StopTarget) => Promise<void>) {
  const menu = document.getElementById('conversation-menu');
  const dialog = document.getElementById('delete-dialog') as HTMLDialogElement | null;
  if (!menu || !dialog) return;
  const action = menu.querySelector<HTMLButtonElement>('[data-menu-delete]')!;
  const stop = menu.querySelector<HTMLButtonElement>('[data-menu-stop]')!;
  const stopLabel = stop.querySelector<HTMLElement>('[data-stop-label]')!;
  const stopError = menu.querySelector<HTMLElement>('[data-stop-error]')!;
  const stopping = new Set<string>();
  const cancel = dialog.querySelector<HTMLButtonElement>('[data-delete-cancel]')!;
  const confirm = dialog.querySelector<HTMLButtonElement>('[data-delete-confirm]')!;
  const title = dialog.querySelector<HTMLElement>('[data-delete-title]')!;
  const description = dialog.querySelector<HTMLElement>('[data-delete-detail]')!;
  const error = dialog.querySelector<HTMLElement>('[data-delete-error]')!;
  let opener: HTMLButtonElement | null = null;
  let target: Target | undefined;
  let revision = '';
  let deleting = false;
  let confirmingStop = false;

  function currentButton() {
    if (!opener || opener.isConnected) return opener;
    const list = document.getElementById(opener.dataset.list!);
    return [...list?.querySelectorAll<HTMLButtonElement>('[data-more-session]') || []]
      .find(button => button.dataset.moreSession === opener!.dataset.moreSession);
  }
  function hideMenu(restore = false) {
    confirmingStop = false;
    stopLabel.textContent = tr("中止本单");
    menu!.hidden = true;
    const button = currentButton();
    button?.setAttribute('aria-expanded', 'false');
    if (restore) button?.focus({preventScroll:true});
  }
  function placeMenu() {
    const anchor = currentButton();
    if (!anchor?.getClientRects().length) { hideMenu(); return; }
    anchor.setAttribute('aria-expanded', 'true');
    const rect = anchor.getBoundingClientRect();
    const width = menu!.offsetWidth, height = menu!.offsetHeight;
    const left = rect.right + width + 12 <= innerWidth ? rect.right + 5 : rect.left - width - 5;
    menu!.style.left = Math.max(8, left) + 'px';
    menu!.style.top = Math.max(8, Math.min(rect.top + (rect.height - height) / 2, innerHeight - height - 8)) + 'px';
  }
  function refresh() {
    if (menu!.hidden || !target) return;
    const run = target.stop;
    const current = find(target.session_id)?.stop;
    // Keep the run the user opened, even if a new turn starts in the same row.
    const live = !!run && !!current && run.run_token === current.run_token && run.dispatch_id === current.dispatch_id
      && run.conversation_id === current.conversation_id && run.all_history === current.all_history;
    stop.disabled = !run || !live || stopping.has(run.run_token);
    stop.title = live ? '' : tr("当前没有可终止的运行任务");
    placeMenu();
  }
  document.addEventListener('click', event => {
    const button = (event.target as Element).closest<HTMLButtonElement>('[data-more-session]');
    if (!button) return;
    const same = currentButton() === button && !menu!.hidden;
    hideMenu();
    if (same) return;
    target = find(button.dataset.moreSession!);
    if (!target) return;
    opener = button;
    stopError.hidden = true;
    menu!.hidden = false;
    refresh();
    (stop.disabled ? action : stop).focus({preventScroll:true});
  });
  document.addEventListener('pointerdown', event => {
    if (!menu!.hidden && !menu!.contains(event.target as Node) && !(event.target as Element).closest('[data-more-session]')) hideMenu();
  });
  menu.addEventListener('keydown', event => {
    if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault();
      const buttons = [...menu.querySelectorAll<HTMLButtonElement>('button:enabled')];
      const next = event.key === 'Home' ? buttons[0] : event.key === 'End' ? buttons.at(-1)
        : buttons.find(button => button !== document.activeElement) ?? buttons[0];
      next?.focus();
      return;
    }
    if (event.key === 'Escape' || event.key === 'Tab') {
      if (event.key === 'Escape') event.preventDefault();
      hideMenu(true);
    }
  });
  window.addEventListener('resize', () => { if (!menu!.hidden) hideMenu(true); });
  document.addEventListener('scroll', event => {
    const anchor = currentButton();
    if (!menu!.hidden && anchor && event.target instanceof Node && event.target.contains(anchor)) placeMenu();
  }, true);
  stop.onclick = async () => {
    refresh();
    const chosen = target;
    if (menu!.hidden || stop.disabled || !chosen?.stop) return;
    const run = chosen.stop;
    if (!confirmingStop) {
      confirmingStop = true;
      stopLabel.textContent = tr("确认中止本单");
      placeMenu();
      return;
    }
    stopping.add(run.run_token);
    stop.disabled = true;
    stopError.hidden = true;
    try {
      await requestStop(run);
      if (target === chosen && !menu!.hidden) hideMenu(true);
    } catch (e) {
      if (target === chosen && !menu!.hidden) {
        stopError.textContent = e instanceof Error ? e.message : String(e);
        stopError.hidden = false;
      }
    } finally {
      stopping.delete(run.run_token);
      refresh();
    }
  };
  action.onclick = async () => {
    if (!target) return;
    const chosen = target;
    hideMenu();
    title.textContent = chosen.title;
    description.textContent = tr("正在核对这段对话的派发记录…");
    error.hidden = true;
    revision = '';
    confirm.disabled = true;
    dialog!.showModal();
    cancel.focus();
    try {
      const plan = await request(chosen, '');
      if (!dialog!.open || target !== chosen) return;
      if (!plan.confirmation) throw Error(plan.error || tr("无法读取这段对话的派发记录"));
      revision = plan.confirmation;
      const records = (plan.count ?? 1) > 1 ? plan.count + tr(" 条派发记录") : tr("对应的派发记录");
      description.textContent = tr("将删除") + (plan.native ? tr("本机聊天文件及") : '') + records + tr('。')
        + (plan.native && plan.executor === 'codex' ? tr("如有派生的子对话，也会一并删除。") : '');
      confirm.disabled = false;
    } catch (e) {
      if (!dialog!.open || target !== chosen) return;
      description.textContent = '';
      error.textContent = e instanceof Error ? e.message : String(e);
      error.hidden = false;
    }
  };
  cancel.onclick = () => dialog!.close();
  dialog.addEventListener('cancel', event => { if (deleting) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    target = undefined;
    const button = currentButton();
    if (button?.getClientRects().length) button.focus({preventScroll:true});
    else document.getElementById(matchMedia('(max-width:780px)').matches ? 'task-trigger' : 'side-search')?.focus({preventScroll:true});
  });
  confirm.onclick = async () => {
    if (!target || !revision || deleting) return;
    deleting = true;
    confirm.disabled = cancel.disabled = true;
    confirm.textContent = tr("正在删除…");
    error.hidden = true;
    try {
      const reply = await request(target, revision);
      if (!reply.deleted) throw Error(reply.error || tr("删除未完成"));
      deleted(target, reply.dispatch_ids || []);
      dialog!.close();
    } catch (e) {
      error.textContent = e instanceof Error ? e.message : String(e);
      error.hidden = false;
    } finally {
      deleting = false;
      cancel.disabled = confirm.disabled = false;
      confirm.textContent = tr("永久删除");
    }
  };
  return refresh;
}
