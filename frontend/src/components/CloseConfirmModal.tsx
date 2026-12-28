import React, { useEffect, useState } from 'react';
import { IconClose } from './Icons';

interface CloseConfirmModalProps {
  open: boolean;
  onCancel: () => void;
  onConfirm: (action: 'tray' | 'exit', remember: boolean) => void;
}

export const CloseConfirmModal: React.FC<CloseConfirmModalProps> = ({
  open,
  onCancel,
  onConfirm,
}) => {
  const [remember, setRemember] = useState(false);

  useEffect(() => {
    if (open) setRemember(false);
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="modal-mask"
      role="dialog"
      aria-modal="true"
      aria-label="关闭窗口确认"
      onClick={(e) => {
        if (e.target === e.currentTarget) onCancel();
      }}
    >
      <div className="modal-card" style={{ maxWidth: 420 }}>
        <div className="modal-hdr">
          <span className="modal-title">关闭窗口</span>
          <button
            className="modal-close"
            type="button"
            onClick={onCancel}
            aria-label="取消"
          >
            <IconClose />
          </button>
        </div>

        <div className="modal-body" style={{ fontSize: 13, lineHeight: 1.65, color: '#334155' }}>
          <p style={{ margin: '0 0 10px' }}>请选择点击右上角关闭按钮时的操作：</p>
          <ul style={{ margin: '0 0 14px', paddingLeft: 18, color: '#475569' }}>
            <li>
              <strong>隐藏到系统托盘</strong>：保留本地服务在后台运行，可随时从托盘图标或按{' '}
              <code>Alt+Q</code> 快速唤起。
            </li>
            <li>
              <strong>直接退出程序</strong>：立即关闭客户端并停止本地后台服务。
            </li>
          </ul>
          <label
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 8,
              cursor: 'pointer',
              fontSize: 12.5,
              color: '#475569',
              userSelect: 'none',
            }}
          >
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
            />
            记住我的选择，不再提示（可在「外观与伪装」中修改）
          </label>
        </div>

        <div className="modal-foot" style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn" onClick={onCancel}>
            取消
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => onConfirm('exit', remember)}
          >
            直接退出
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onConfirm('tray', remember)}
          >
            隐藏到托盘
          </button>
        </div>
      </div>
    </div>
  );
};
