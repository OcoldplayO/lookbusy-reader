export function onEnable(ctx) {
  let rulerY = Math.round(window.innerHeight * 0.45);
  let overlayEl = null;
  let topEl = null;
  let bandEl = null;
  let botEl = null;

  const updateGeometry = () => {
    if (!overlayEl || !topEl || !bandEl || !botEl) return;
    const cfg = ctx.getConfig();
    const active = Boolean(cfg.active);
    overlayEl.classList.toggle('active', active);
    if (!active) return;

    const appState = ctx.getAppState();
    if (appState.bossKey || appState.modalOpen) {
      overlayEl.classList.remove('active');
      return;
    }

    const h = Math.max(40, Math.min(140, Number(cfg.heightPx) || 66));
    const rawOpacity = Number(cfg.maskOpacity);
    const pct = Number.isFinite(rawOpacity)
      ? rawOpacity <= 1
        ? rawOpacity
        : rawOpacity / 100
      : 0.42;
    const effective = appState.colorScheme === 'light' ? pct * 0.45 : pct;
    const shadeColor =
      appState.colorScheme === 'light'
        ? `rgba(20, 24, 30, ${effective.toFixed(2)})`
        : `rgba(0, 0, 0, ${effective.toFixed(2)})`;

    const top = Math.max(0, Math.min(window.innerHeight - h, Math.round(rulerY - h / 2)));
    topEl.style.top = '0px';
    topEl.style.height = `${top}px`;
    topEl.style.background = shadeColor;

    bandEl.style.top = `${top}px`;
    bandEl.style.height = `${h}px`;

    botEl.style.top = `${top + h}px`;
    botEl.style.bottom = '0px';
    botEl.style.background = shadeColor;
  };

  ctx.mountOverlay((root) => {
    overlayEl = document.createElement('div');
    overlayEl.className = 'lb-ruler-overlay';
    overlayEl.setAttribute('aria-hidden', 'true');

    topEl = document.createElement('div');
    topEl.className = 'lb-ruler-shade-top';
    bandEl = document.createElement('div');
    bandEl.className = 'lb-ruler-band';
    botEl = document.createElement('div');
    botEl.className = 'lb-ruler-shade-bot';

    overlayEl.appendChild(topEl);
    overlayEl.appendChild(bandEl);
    overlayEl.appendChild(botEl);
    root.appendChild(overlayEl);

    const onMouseMove = (e) => {
      if (!ctx.getConfig().active) return;
      rulerY = e.clientY;
      updateGeometry();
    };
    const onResize = () => updateGeometry();
    const onKeyDown = (e) => {
      const cfg = ctx.getConfig();
      const st = ctx.getAppState();
      if (!cfg.active || st.bossKey || st.modalOpen) return;
      const target = e.target;
      const tag = target && target.tagName ? target.tagName : '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (target && target.isContentEditable)) {
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        rulerY = Math.min(window.innerHeight - 24, rulerY + 32);
        updateGeometry();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        rulerY = Math.max(24, rulerY - 32);
        updateGeometry();
      }
    };

    document.addEventListener('mousemove', onMouseMove, { passive: true });
    window.addEventListener('resize', onResize, { passive: true });
    window.addEventListener('keydown', onKeyDown);

    updateGeometry();

    return () => {
      document.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('keydown', onKeyDown);
      overlayEl = null;
      topEl = null;
      bandEl = null;
      botEl = null;
    };
  });

  ctx.onConfigChange(() => updateGeometry());
  ctx.onAppStateChange(() => updateGeometry());

  ctx.registerToolbarItem({
    id: 'toggle',
    title: '专注阅读尺（r 开关，↑/↓ 微调）',
    icon: 'ruler',
    hasSettings: true,
    getLabel: () => '阅读尺',
    getCompactLabel: () => '',
    isActive: (cfg) => Boolean(cfg.active),
    onClick: () => {
      const nextActive = !ctx.getConfig().active;
      ctx.setConfig({ active: nextActive });
      ctx.toast(nextActive ? '阅读尺已开启（移动鼠标或 ↑/↓ 微调）' : '阅读尺已暂停');
    },
  });

  ctx.registerActiveChip((cfg) => (cfg.active ? '阅读尺 · 已开启' : null));

  ctx.registerShortcut({
    key: 'r',
    label: '阅读尺',
    onTrigger: () => {
      const nextActive = !ctx.getConfig().active;
      ctx.setConfig({ active: nextActive });
      ctx.toast(nextActive ? '阅读尺已开启' : '阅读尺已暂停');
    },
  });

  ctx.registerSettingsSchema({
    title: '专注阅读尺',
    fields: [
      {
        type: 'toggle',
        key: 'active',
        label: '显示阅读尺',
        description: '移动鼠标或按 ↑ / ↓ 微调位置',
      },
      {
        type: 'range',
        key: 'heightPx',
        label: '引导带高度',
        min: 40,
        max: 140,
        step: 2,
        unit: 'px',
      },
      {
        type: 'range',
        key: 'maskOpacity',
        label: '上下遮罩浓度',
        min: 15,
        max: 72,
        step: 1,
        unit: '%',
      },
    ],
  });
}
