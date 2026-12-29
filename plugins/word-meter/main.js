export function onEnable(ctx) {
  let badgeEl = null;

  const updateBadge = () => {
    if (!badgeEl) return;
    const st = ctx.getAppState();
    const visible = Boolean(st.selectedArticle && !st.bossKey);
    badgeEl.classList.toggle('active', visible);
    if (!visible) return;
    const words = Number(st.selectedArticle.word_count || 0);
    const pct = Math.round(Math.max(0, Math.min(100, Number(st.scrollPercent || 0))));
    badgeEl.textContent = `${words} 字 · ${pct}%`;
  };

  ctx.mountOverlay((root) => {
    badgeEl = document.createElement('div');
    badgeEl.className = 'lb-word-meter-badge';
    badgeEl.setAttribute('aria-hidden', 'true');
    root.appendChild(badgeEl);
    updateBadge();
    return () => {
      badgeEl = null;
    };
  });

  ctx.onAppStateChange(() => updateBadge());

  ctx.registerToolbarItem({
    id: 'progress',
    title: '字数与进度角标（点击打开扩展管理）',
    hideInCompact: true,
    hasSettings: true,
    getLabel: (_cfg, appState) => {
      if (!ctx.getConfig().showToolbarPct) return '';
      const pct = Math.round(Math.max(0, Math.min(100, Number(appState.scrollPercent || 0))));
      return `${pct}%`;
    },
    isVisible: (cfg) => Boolean(cfg.showToolbarPct),
    onClick: () => ctx.openPluginsManager(),
  });

  ctx.registerSettingsSchema({
    title: '字数与进度角标',
    fields: [
      {
        type: 'toggle',
        key: 'showToolbarPct',
        label: '在工具栏显示百分比',
        description: '关闭后仅保留右下角悬浮角标',
      },
    ],
  });
}
