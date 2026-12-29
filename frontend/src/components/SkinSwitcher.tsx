import React, { useEffect, useRef, useState } from 'react';
import type { SkinMeta } from '../skins/types';

export interface SkinSwitcherProps {
  availableSkins: SkinMeta[];
  activeSkinId: string;
  onSwitchSkin: (skinId: string) => void;
  onManageSkins?: () => void;
  placement?: 'bottom-right' | 'right-bottom';
  triggerClassName?: string;
  triggerTitle?: string;
  children: React.ReactNode;
}

function getBadge(skin: SkinMeta): { bg: string; fg: string; label: string; border?: string } {
  if (skin.badge?.bg && skin.badge?.label) {
    return {
      bg: skin.badge.bg,
      fg: skin.badge.fg || '#ffffff',
      label: skin.badge.label,
      border: skin.badge.border,
    };
  }
  return {
    bg: skin.colorScheme === 'dark' ? '#1f2937' : '#475569',
    fg: '#ffffff',
    label: (skin.shortLabel || skin.name || 'S').slice(0, 1).toUpperCase(),
  };
}

export const SkinSwitcher: React.FC<SkinSwitcherProps> = ({
  availableSkins,
  activeSkinId,
  onSwitchSkin,
  onManageSkins,
  placement = 'bottom-right',
  triggerClassName = '',
  triggerTitle = '切换皮肤',
  children,
}) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;

    const handleMouseDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setOpen(false);
      }
    };

    document.addEventListener('mousedown', handleMouseDown);
    document.addEventListener('keydown', handleKeyDown, true);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      document.removeEventListener('keydown', handleKeyDown, true);
    };
  }, [open]);

  if (availableSkins.length <= 1 && !onManageSkins) return null;

  return (
    <div className="skin-switcher" ref={rootRef}>
      <button
        type="button"
        className={triggerClassName}
        title={triggerTitle}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {children}
      </button>

      {open && (
        <div
          className={`skin-switcher-menu ${
            placement === 'right-bottom' ? 'place-right-bottom' : 'place-bottom-right'
          }`}
          role="menu"
          aria-label="选择皮肤"
        >
          <div className="skin-switcher-hdr">
            <span>选择皮肤（统一插槽）</span>
            <span className="skin-switcher-count">{availableSkins.length} 套</span>
          </div>
          {availableSkins.map((skin) => {
            const active = skin.id === activeSkinId;
            const badge = getBadge(skin);
            return (
              <button
                key={skin.id}
                type="button"
                role="menuitem"
                className={`skin-switcher-opt ${active ? 'selected' : ''}`}
                onClick={() => {
                  setOpen(false);
                  if (!active) onSwitchSkin(skin.id);
                }}
              >
                <span
                  className="skin-switcher-badge"
                  style={{
                    background: badge.bg,
                    color: badge.fg,
                    border: badge.border ? `1px solid ${badge.border}` : undefined,
                  }}
                >
                  {badge.label}
                </span>
                <span className="skin-switcher-meta">
                  <span className="skin-switcher-name">
                    {skin.name}
                    {skin.source === 'custom' && (
                      <span className="skin-src-tag">主题包</span>
                    )}
                  </span>
                  <span className="skin-switcher-desc">{skin.description}</span>
                </span>
                {active && <span className="skin-switcher-check">✓</span>}
              </button>
            );
          })}
          {onManageSkins && (
            <div className="skin-switcher-foot">
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onManageSkins();
                }}
              >
                管理或安装更多皮肤包…
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
