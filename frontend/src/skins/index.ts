import type { CustomSkinRecord } from '../plugins/types';
import type { SkinDefinition, SkinMeta } from './types';

export const LEGACY_SKIN_MAP: Record<string, string> = {
  outlook: 'mail',
  feishu: 'docs',
  wps: 'writer',
  mono: 'mono-dark',
};

export function normalizeSkinId(id: string | null | undefined): string {
  const cleaned = (id || '').trim().toLowerCase();
  if (!cleaned) return 'mail';
  return LEGACY_SKIN_MAP[cleaned] || cleaned;
}

// Auto-discover every built-in skin directory starting with a lowercase letter (excludes _template and _mono_base).
const modules = import.meta.glob<{ default: SkinDefinition }>(
  './[a-z]*/index.tsx',
  { eager: true },
);

export const SKINS: SkinDefinition[] = Object.values(modules)
  .map((m) => m.default)
  .filter((s): s is SkinDefinition => Boolean(s && s.meta?.id))
  .sort((a, b) => (a.meta.order ?? 99) - (b.meta.order ?? 99));

export function getSkin(id: string): SkinDefinition {
  const canonical = normalizeSkinId(id);
  return SKINS.find((s) => s.meta.id === canonical) || SKINS[0];
}

export function customSkinToMeta(rec: CustomSkinRecord): SkinMeta {
  return {
    id: rec.id,
    name: rec.name,
    shortLabel: rec.shortLabel || rec.name.slice(0, 2),
    description: rec.description || '自定义皮肤包',
    colorScheme: rec.colorScheme === 'light' ? 'light' : 'dark',
    badge: {
      bg: rec.badge?.bg || (rec.colorScheme === 'light' ? '#c8bc9f' : '#2f4863'),
      fg: rec.badge?.fg || (rec.colorScheme === 'light' ? '#1f1d18' : '#f4f4f0'),
      label: rec.badge?.label || rec.name.slice(0, 1),
      border: rec.badge?.border,
    },
    source: 'custom',
    baseLayout: rec.baseLayout || 'mono',
  };
}

export function resolveSkinDefinition(
  id: string,
  customSkins: CustomSkinRecord[] = [],
): SkinDefinition {
  const canonical = normalizeSkinId(id);
  const builtin = SKINS.find((s) => s.meta.id === canonical);
  if (builtin) return builtin;

  const custom = customSkins.find((s) => s.id === canonical && s.installed);
  if (custom) {
    const preferredLayout =
      custom.baseLayout === 'mono'
        ? custom.colorScheme === 'light'
          ? 'mono-light'
          : 'mono-dark'
        : custom.baseLayout || 'mono-dark';
    const base =
      SKINS.find((s) => s.meta.id === preferredLayout) ||
      SKINS.find((s) => s.meta.id === 'mono-dark') ||
      SKINS[0];
    const meta = customSkinToMeta(custom);
    return {
      meta,
      getDocumentTitle: (unread, bossKey) =>
        bossKey
          ? 'architecture-review.md - Local Notes'
          : unread > 0
            ? `${meta.name} (${unread}) - 阅读器`
            : `${meta.name} - 阅读器`,
      getFaviconSvg: base.getFaviconSvg,
      Component: base.Component,
      BossKeyComponent: base.BossKeyComponent,
    };
  }

  return SKINS[0];
}
