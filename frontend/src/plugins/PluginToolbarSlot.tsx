import React from 'react';
import { usePlugins } from './PluginContext';
import type { PluginAppState } from './types';

interface PluginToolbarSlotProps {
  compact?: boolean;
  className?: string;
  buttonClassName?: string;
  dividerClassName?: string;
  appState: PluginAppState;
  onBeforeOpenPopover?: () => void;
}

const RulerIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M2 5.5h12M2 10.5h12" />
    <rect x="2" y="6.8" width="12" height="2.4" rx="0.5" fill="currentColor" opacity="0.22" stroke="none" />
  </svg>
);

const SlidersIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M2.5 4.5h11M2.5 8h11M2.5 11.5h11" />
    <circle cx="5.5" cy="4.5" r="1.4" fill="var(--bg-canvas, #ffffff)" />
    <circle cx="10.5" cy="8" r="1.4" fill="var(--bg-canvas, #ffffff)" />
    <circle cx="7" cy="11.5" r="1.4" fill="var(--bg-canvas, #ffffff)" />
  </svg>
);

export const PluginToolbarSlot: React.FC<PluginToolbarSlotProps> = ({
  compact = false,
  className = 'plugin-slot',
  buttonClassName = 'tb-btn',
  dividerClassName = '',
  appState,
  onBeforeOpenPopover,
}) => {
  const { toolbarItems, getPluginConfig, hasSettings, togglePluginPopover, activePluginPopoverId } =
    usePlugins();

  const rendered: React.ReactNode[] = [];
  toolbarItems.forEach(({ pluginId, item }) => {
    if (compact && item.hideInCompact) return;
    const cfg = getPluginConfig(pluginId);
    if (item.isVisible && !item.isVisible(cfg, appState)) return;
    const isActive = item.isActive ? item.isActive(cfg, appState) : false;
    const label = compact
      ? item.getCompactLabel?.(cfg, appState) ?? ''
      : item.getLabel?.(cfg, appState) ?? '';

    rendered.push(
      <button
        key={`${pluginId}:${item.id}`}
        type="button"
        className={`${buttonClassName} ${isActive ? 'active' : ''}`}
        title={item.title}
        onClick={(e) => {
          e.stopPropagation();
          item.onClick();
        }}
      >
        {item.prefixText ? <strong>{item.prefixText}</strong> : null}
        {item.icon === 'ruler' ? <RulerIcon /> : null}
        {label ? <span className={compact ? '' : 'hide-sm'}>{label}</span> : null}
      </button>,
    );

    if (item.hasSettings && hasSettings(pluginId) && (!compact || pluginId === 'adhd-focus-reading')) {
      rendered.push(
        <button
          key={`${pluginId}:${item.id}:cfg`}
          type="button"
          className={`${buttonClassName} icon-only ${activePluginPopoverId === pluginId ? 'active' : ''}`}
          title={`调节${item.title}`}
          aria-label={`调节${item.title}`}
          onClick={(e) => {
            e.stopPropagation();
            onBeforeOpenPopover?.();
            togglePluginPopover(pluginId);
          }}
        >
          <SlidersIcon />
        </button>,
      );
    }
  });

  if (rendered.length === 0) return null;

  return (
    <div className={className} aria-label="插件工具栏插槽">
      {rendered}
      {!compact && dividerClassName ? <span className={dividerClassName} /> : null}
    </div>
  );
};
