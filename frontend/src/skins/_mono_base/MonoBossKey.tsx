import React from 'react';
import type { BossKeyProps } from '../types';

export const MonoBossKey: React.FC<BossKeyProps & { colorScheme: 'dark' | 'light' }> = ({
  onDismiss,
  colorScheme,
}) => (
  <div
    className={`boss-overlay boss-mono-overlay is-${colorScheme}`}
    aria-label="伪装笔记界面"
  >
    <div className="boss-mono-bar">
      <div className="boss-mono-file">
        <span className="boss-mono-dot" />
        <span>notes/architecture-review.md — Local Notes</span>
      </div>
      <button type="button" className="boss-mono-exit" onClick={onDismiss}>
        按 ESC 返回
      </button>
    </div>
    <div className="boss-mono-editor-wrap">
      <div
        className="boss-mono-editor"
        contentEditable
        suppressContentEditableWarning
        spellCheck={false}
      >
        {`# Q4 架构稳定性与扩展机制复盘

- Status: Draft (Internal Review)
- Updated: Local Workspace

## 1. Extension System Notes
- All skins share a single SkinDefinition v2 contract and plugin toolbar slot.
- Local plugins load from data/plugins/<id>/ with explicit user trust confirmation.
- Disabling or uninstalling a plugin cleanly detaches toolbar controls, shortcuts, and render hooks.

## 2. Readability & Performance
- Added minimum saccade interval between anchors for calm Chinese/English scanning.
- Local-first SQLite WAL storage keeps startup and search latency minimal.
- Zero external CDN dependencies; offline-ready desktop packaging.`}
      </div>
    </div>
    <div className="boss-mono-status">
      <span>UTF-8 · LF · Markdown</span>
      <span>Auto-saved locally</span>
    </div>
  </div>
);
