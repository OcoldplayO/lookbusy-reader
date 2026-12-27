import React, { useEffect, useRef, useState } from 'react';
import type { SkinMeta } from '../skins/types';

export interface SkinSwitcherProps {
  availableSkins: SkinMeta[];
  activeSkinId: string;
  onSwitchSkin: (skinId: string) => void;
  placement?: 'bottom-right' | 'right-bottom';
  triggerClassName?: string;
  triggerTitle?: string;
  children: React.ReactNode;
}

function skinBadgeMeta(skin: SkinMeta): { bg: string; label: string } {
  switch (skin.id) {
    case 'outlook':
      return { bg: '#0f6cbd', label: 'O' };
    case 'feishu':
      return { bg: '#3370ff', label: '飞' };
    case 'wps':
      return { bg: '#c84b31', label: 'W' };
    default:
      return { bg: '#475569', label: (skin.shortLabel || skin.name || 'S').slice(0, 1).toUpperCase() };
  }
}

export const SkinSwitcher: React.FC<SkinSwitcherProps> = ({
  availableSkins,
  activeSkinId,
  onSwitchSkin,
  placement = 'bottom-right',
  triggerClassName = '',
  triggerTitle = '切换伪装皮肤',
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

  if (availableSkins.length <= 1) return null;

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
          aria-label="选择伪装皮肤"
        >
          <div className="skin-switcher-hdr">切换伪装皮肤（目录即插件）</div>
          {availableSkins.map((skin) => {
            const active = skin.id === activeSkinId;
            const badge = skinBadgeMeta(skin);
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
                <span className="skin-switcher-badge" style={{ background: badge.bg }}>
                  {badge.label}
                </span>
                <span className="skin-switcher-meta">
                  <span className="skin-switcher-name">{skin.name}</span>
                  <span className="skin-switcher-desc">{skin.description}</span>
                </span>
                {active && <span className="skin-switcher-check">✓</span>}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
