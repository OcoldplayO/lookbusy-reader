import React from 'react';
import { MonoBossKey } from '../_mono_base/MonoBossKey';
import { MonoEditorialSkin } from '../_mono_base/MonoEditorialSkin';
import type { BossKeyProps, SkinDefinition } from '../types';

const MonoDarkBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <MonoBossKey colorScheme="dark" onDismiss={onDismiss} />
);

const monoDarkSkin: SkinDefinition = {
  meta: {
    id: 'mono-dark',
    name: '极简黑白风 · 黑底',
    shortLabel: '黑白·黑',
    description: '黑底白字专栏单栏，深度沉浸阅读',
    order: 4,
    colorScheme: 'dark',
    source: 'builtin',
    badge: { bg: '#161616', fg: '#f4f4f0', label: '黑' },
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey
      ? 'architecture-review.md — Local Notes'
      : unread > 0
        ? `阅读笔记 (${unread}) - 极简黑白`
        : '阅读笔记 - 极简黑白',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#141414" stroke="#444442" stroke-width="1.5"/><rect x="8" y="9" width="10" height="2.6" rx="1.2" fill="#f2f2ee"/><path d="M9 15.5h14M9 19.5h14M9 23.5h9.5" stroke="#f2f2ee" stroke-width="2" stroke-linecap="round"/></svg>',
  Component: MonoEditorialSkin,
  BossKeyComponent: MonoDarkBossKey,
};

export default monoDarkSkin;
