import { language, tr } from './language';

type QuotaWindow = {
  remaining_percent: number;
  resets_at_ms: number | null;
};

export type CodexQuota = {
  plan_type: string | null;
  primary: QuotaWindow | null;
  secondary: QuotaWindow | null;
  updated_ms: number;
};

function countdown(ms: number): string {
  const seconds = Math.ceil(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  if (hours >= 24) return tr("{0}天{1}小时", Math.floor(hours / 24), hours % 24);
  if (hours) return tr("{0}小时{1}分钟", hours, minutes % 60);
  return minutes ? tr("{0}分钟", minutes) : tr("{0}秒", seconds);
}

export function wireQuota() {
  const button = document.querySelector<HTMLButtonElement>('#codex-quota-btn');
  const card = document.querySelector<HTMLElement>('#codex-quota-card');
  if (!button || !card) return;
  const summary = button.querySelector('span')!;
  const plan = card.querySelector<HTMLElement>('.quota-plan')!;
  const empty = card.querySelector<HTMLElement>('.quota-empty')!;
  const updated = card.querySelector<HTMLTimeElement>('.quota-updated')!;
  const windows = Array.from(card.querySelectorAll<HTMLElement>('.quota-window'), row => ({
    row, value: row.querySelector<HTMLElement>('.quota-value')!,
    meter: row.querySelector<HTMLMeterElement>('meter')!,
    reset: row.querySelector<HTMLElement>('.quota-reset')!,
    time: row.querySelector<HTMLTimeElement>('time')!,
  }));

  function position() {
    const anchor = button!.getBoundingClientRect();
    card!.style.setProperty('--quota-right', (document.documentElement.clientWidth - anchor.right) + 'px');
    card!.style.setProperty('--quota-top', (anchor.bottom + 7) + 'px');
  }

  let formatLanguage = language;
  let percent = new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 1 });
  let date = new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeStyle: 'short' });
  let previousPill = '';
  let lastQuota: CodexQuota | null | undefined;
  let lastNow = Date.now();
  let lastNowAt = performance.now();

  function syncFormats() {
    if (language !== formatLanguage) {
      formatLanguage = language;
      percent = new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 1 });
      date = new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeStyle: 'short' });
    }
  }

  function summarize(quota: CodexQuota | null | undefined, now: number) {
    const values = [quota?.primary, quota?.secondary];
    const names = ['5h', tr("周")];
    return {
      values,
      pills: values.map((window, i) => {
        const stale = window?.resets_at_ms != null && window.resets_at_ms <= now;
        const remaining = window?.remaining_percent;
        const tone = stale || remaining == null ? 'muted' : remaining < 15 ? 'low' : remaining <= 30 ? 'warn' : 'normal';
        const value = remaining == null ? '—' : percent.format(remaining / 100);
        return { stale, tone, value, label: names[i] + ' ' + (stale ? tr("待刷新") : value) };
      }),
    };
  }

  function paintCard(quota: CodexQuota | null | undefined, now: number) {
    syncFormats();
    const { values, pills } = summarize(quota, now);
    empty.hidden = !!quota;
    plan.hidden = !quota;
    if (quota) {
      const type = quota.plan_type;
      plan.textContent = tr("套餐：{0}", typeof type === 'string' && type ? type[0].toUpperCase() + type.slice(1) : tr("未知"));
      updated.dateTime = new Date(quota.updated_ms).toISOString();
      updated.textContent = tr("最近更新：{0}", date.format(quota.updated_ms));
    }
    updated.hidden = !quota;
    windows.forEach(({ row, value, meter, reset, time }, i) => {
      const window = values[i];
      row.hidden = !quota;
      if (!quota) return;
      const { stale, tone, value: formatted } = pills[i];
      row.dataset.tone = tone;
      value.textContent = window ? tr("剩余 {0}", formatted) : tr("暂无记录");
      meter.hidden = !window;
      if (window) meter.value = window.remaining_percent;
      const resetAt = window?.resets_at_ms;
      reset.hidden = !window;
      reset.textContent = resetAt == null ? tr("重置时间未知") : stale ? tr("已过重置时间 · 待刷新") : tr("距重置 {0}", countdown(resetAt - now));
      time.hidden = resetAt == null;
      if (resetAt != null) {
        time.dateTime = new Date(resetAt).toISOString();
        time.textContent = tr("本地重置时间：{0}", date.format(resetAt));
      }
    });
  }

  card.addEventListener('beforetoggle', (event) => {
    const open = (event as ToggleEvent).newState === 'open';
    if (open) {
      paintCard(lastQuota, lastNow + (performance.now() - lastNowAt));
      position();
    }
    button.setAttribute('aria-expanded', String(open));
  });
  window.addEventListener('resize', () => {
    if (card.matches(':popover-open')) position();
  });

  return (quota: CodexQuota | null | undefined, now: number) => {
    lastQuota = quota;
    lastNow = now;
    lastNowAt = performance.now();
    syncFormats();
    const { pills } = summarize(quota, now);
    const label = quota ? pills.map(item => item.label).join(' · ') : tr("额度暂无");
    const pillKey = [language, label, ...pills.map(item => item.tone)].join('|');
    if (pillKey !== previousPill) {
      previousPill = pillKey;
      const segments = quota ? pills.map(({ tone, label }) => {
        const segment = document.createElement('span');
        segment.dataset.tone = tone;
        segment.textContent = label;
        return segment;
      }) : [label];
      summary.replaceChildren(segments[0], ...(segments.length > 1 ? [' · ', segments[1]] : []));
      button.setAttribute('aria-label', tr("Codex 剩余额度：{0}", label));
    }

    if (!card.matches(':popover-open')) return;
    paintCard(quota, now);
    position();
  };
}
