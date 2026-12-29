import React, { useEffect, useRef } from 'react';
import type { ReaderTypography } from '../skins/types';
import { IconClose } from './Icons';

interface TypographyPopoverProps {
  open: boolean;
  typography: ReaderTypography;
  onChange: (next: ReaderTypography) => void;
  onClose: () => void;
}

const SIZE_OPTIONS: Array<{ value: ReaderTypography['fontSize']; label: string }> = [
  { value: '15.5', label: '紧凑' },
  { value: '17', label: '适中' },
  { value: '19', label: '舒展' },
];

export const TypographyPopover: React.FC<TypographyPopoverProps> = ({
  open,
  typography,
  onChange,
  onClose,
}) => {
  const popRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onMouseDown = (e: MouseEvent) => {
      if (popRef.current && !popRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('mousedown', onMouseDown);
      document.removeEventListener('keydown', onKeyDown, true);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div ref={popRef} className="lb-popover open" role="dialog" aria-label="排版设置">
      <div className="lb-pop-hdr">
        <span className="lb-pop-title">正文排版（全局）</span>
        <button type="button" className="lb-pop-close" onClick={onClose} aria-label="关闭">
          <IconClose size="sm" />
        </button>
      </div>
      <div className="lb-pop-section">
        <div className="lb-pop-label">
          <span>字号</span>
          <span>{typography.fontSize}px</span>
        </div>
        <div className="lb-seg-group">
          {SIZE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              className={`lb-seg-opt ${typography.fontSize === opt.value ? 'active' : ''}`}
              onClick={() => onChange({ ...typography, fontSize: opt.value })}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>
      <div className="lb-pop-section">
        <div className="lb-pop-label">
          <span>字体风格（本机系统字体）</span>
        </div>
        <div className="lb-seg-group cols-2">
          <button
            type="button"
            className={`lb-seg-opt ${typography.fontFamily === 'sans' ? 'active' : ''}`}
            onClick={() => onChange({ ...typography, fontFamily: 'sans' })}
          >
            无衬线
          </button>
          <button
            type="button"
            className={`lb-seg-opt ${typography.fontFamily === 'serif' ? 'active' : ''}`}
            onClick={() => onChange({ ...typography, fontFamily: 'serif' })}
          >
            衬线专栏
          </button>
        </div>
      </div>
      <div className="lb-pop-note">
        提示：阅读增强插件已独立解耦至「扩展」面板管理，可自由安装、启用、禁用与卸载。
      </div>
    </div>
  );
};
