import React, { useEffect, useRef } from 'react';
import { IconClose } from '../components/Icons';
import { usePlugins } from './PluginContext';

interface PluginPopoverProps {
  onOpenPluginsManager: () => void;
}

export const PluginPopover: React.FC<PluginPopoverProps> = ({ onOpenPluginsManager }) => {
  const {
    activePluginPopoverId,
    activePopoverSchema,
    activePopoverPlugin,
    getPluginConfig,
    openPluginPopover,
    updatePluginConfig,
  } = usePlugins();

  const popRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!activePluginPopoverId) return;
    const onMouseDown = (e: MouseEvent) => {
      if (popRef.current && !popRef.current.contains(e.target as Node)) {
        openPluginPopover(null);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        openPluginPopover(null);
      }
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown, true);
    };
  }, [activePluginPopoverId, openPluginPopover]);

  if (!activePluginPopoverId || !activePopoverSchema || !activePopoverPlugin) return null;

  const cfg = getPluginConfig(activePluginPopoverId);

  return (
    <div
      ref={popRef}
      className="lb-popover open"
      role="dialog"
      aria-label={activePopoverSchema.title}
    >
      <div className="lb-pop-hdr">
        <span className="lb-pop-title">{activePopoverSchema.title}</span>
        <button
          type="button"
          className="lb-pop-close"
          aria-label="关闭"
          onClick={() => openPluginPopover(null)}
        >
          <IconClose size="sm" />
        </button>
      </div>

      {activePopoverSchema.fields.map((field) => {
        if (field.type === 'toggle') {
          const on = Boolean(cfg[field.key]);
          return (
            <div className="lb-toggle-row" key={field.key}>
              <div className="lb-toggle-meta">
                <span className="lb-toggle-name">{field.label}</span>
                {field.description ? (
                  <span className="lb-toggle-desc">{field.description}</span>
                ) : null}
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={on}
                className={`lb-switch ${on ? 'on' : ''}`}
                onClick={() => updatePluginConfig(activePluginPopoverId, { [field.key]: !on })}
              />
            </div>
          );
        }

        if (field.type === 'segmented') {
          const current = String(cfg[field.key] ?? '');
          return (
            <div className="lb-pop-section" key={field.key}>
              <div className="lb-pop-label">
                <span>{field.label}</span>
              </div>
              <div
                className={`lb-seg-group ${field.options.length === 2 ? 'cols-2' : ''}`}
              >
                {field.options.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    className={`lb-seg-opt ${current === opt.value ? 'active' : ''}`}
                    onClick={() =>
                      updatePluginConfig(activePluginPopoverId, { [field.key]: opt.value })
                    }
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>
          );
        }

        const numVal = Number(cfg[field.key] ?? field.min);
        return (
          <div className="lb-pop-section" key={field.key}>
            <div className="lb-pop-label">
              <span>{field.label}</span>
              <span>
                {numVal}
                {field.unit || ''}
              </span>
            </div>
            <div className="lb-range-row">
              <input
                type="range"
                min={field.min}
                max={field.max}
                step={field.step}
                value={numVal}
                onChange={(e) =>
                  updatePluginConfig(activePluginPopoverId, {
                    [field.key]: Number(e.target.value),
                  })
                }
              />
            </div>
          </div>
        );
      })}

      {activePopoverSchema.statusText ? (
        <div className="lb-pop-status">
          <span
            className={`lb-seg-dot ${activePopoverSchema.statusTone === 'warn' ? 'warn' : ''}`}
          />
          <span>{activePopoverSchema.statusText}</span>
        </div>
      ) : null}

      <button
        type="button"
        className="btn"
        style={{ width: '100%' }}
        onClick={() => {
          openPluginPopover(null);
          onOpenPluginsManager();
        }}
      >
        前往扩展面板停用或卸载…
      </button>
    </div>
  );
};
