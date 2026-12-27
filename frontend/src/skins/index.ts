import type { SkinDefinition } from './types';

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
  return SKINS.find((s) => s.meta.id === id) || SKINS[0];
}
