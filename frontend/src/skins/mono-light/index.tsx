import React from 'react';
import { MonoBossKey } from '../_mono_base/MonoBossKey';
import { MonoEditorialSkin } from '../_mono_base/MonoEditorialSkin';
import type { BossKeyProps, SkinDefinition } from '../types';

const MonoLightBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <MonoBossKey colorScheme="light" onDismiss={onDismiss} />
);

const monoLightSkin: SkinDefinition = {
  meta: {
    id: 'mono-light',
    name: '极简黑白风 · 白底',
    shortLabel: '黑白·白',
    description: '白底黑字纸感单栏，纯净舒朗阅读',
    order: 5,
    colorScheme: 'light',
    source: 'builtin',
    badge: { bg: '#f4f4f0', fg: '#141414', label: '白', border: 'rgba(0,0,0,0.22)' },
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey
      ? 'architecture-review.md — Local Notes'
      : unread > 0
        ? `阅读笔记 (${unread}) - 极简黑白`
        : '阅读笔记 - 极简黑白',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#f7f7f4" stroke="#1c1c1a" stroke-width="2"/><rect x="8" y="9" width="10" height="2.6" rx="1.2" fill="#1c1c1a"/><path d="M9 15.5h14M9 19.5h14M9 23.5h9.5" stroke="#1c1c1a" stroke-width="2" stroke-linecap="round"/></svg>',
  Component: MonoEditorialSkin,
  BossKeyComponent: MonoLightBossKey,
};

export default monoLightSkin;
