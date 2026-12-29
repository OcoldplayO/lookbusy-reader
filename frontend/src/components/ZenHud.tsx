import React, { useEffect, useRef, useState } from 'react';
import { PluginToolbarSlot } from '../plugins/PluginToolbarSlot';
import type { PluginAppState } from '../plugins/types';

interface ZenHudProps {
  zenMode: boolean;
  isFullscreen: boolean;
  appState: PluginAppState;
  onOpenTypography: () => void;
  onToggleFullscreen: () => void;
  onExitZen: () => void;
  onBeforeOpenPopover?: () => void;
}

export const ZenHud: React.FC<ZenHudProps> = ({
  zenMode,
  isFullscreen,
  appState,
  onOpenTypography,
  onToggleFullscreen,
  onExitZen,
  onBeforeOpenPopover,
}) => {
  const [awake, setAwake] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    if (!zenMode) {
      setAwake(false);
      return;
    }
    const onMove = (e: MouseEvent) => {
      if (e.clientY <= 68) {
        setAwake(true);
        if (timerRef.current !== null) window.clearTimeout(timerRef.current);
        timerRef.current = window.setTimeout(() => setAwake(false), 1200);
      }
    };
    document.addEventListener('mousemove', onMove, { passive: true });
    return () => {
      document.removeEventListener('mousemove', onMove);
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, [zenMode]);

  if (!zenMode) return null;

  return (
    <div className="zen-hud-zone">
      <div
        className={`zen-hud ${awake ? 'hud-awake' : ''}`}
        role="toolbar"
        aria-label="沉浸阅读快捷栏"
      >
        <PluginToolbarSlot
          compact
          className="plugin-slot"
          buttonClassName="zen-hud-btn"
          appState={appState}
          onBeforeOpenPopover={onBeforeOpenPopover}
        />
        <button
          type="button"
          className="zen-hud-btn"
          title="排版设置"
          onClick={(e) => {
            e.stopPropagation();
            onOpenTypography();
          }}
        >
          Aa
        </button>
        <span className="zen-hud-sep" />
        <button
          type="button"
          className="zen-hud-btn"
          title="切换真全屏 ( f )"
          onClick={onToggleFullscreen}
        >
          {isFullscreen ? '退出真全屏' : '真全屏'}
        </button>
        <button
          type="button"
          className="zen-hud-btn"
          title="退出专注模式 ( z )"
          onClick={onExitZen}
        >
          退出专注
        </button>
      </div>
    </div>
  );
};
