import type { SkinDefinition } from './types';

export const LEGACY_SKIN_MAP: Record<string, string> = {
  outlook: 'mail',
  feishu: 'docs',
  wps: 'writer',
};

export function normalizeSkinId(id: string | null | undefined): string {
  const cleaned = (id || '').trim().toLowerCase();
  if (!cleaned) return 'mail';
  return LEGACY_SKIN_MAP[cleaned] || cleaned;
}

// Auto-discover every skin directory starting with a lowercase letter (excludes _template).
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
