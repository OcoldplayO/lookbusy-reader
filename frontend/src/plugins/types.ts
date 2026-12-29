import type { Article } from '../types';

export interface PluginShortcutMeta {
  key: string;
  label: string;
}

export interface PluginRecord {
  id: string;
  name: string;
  version: string;
  description: string;
  author: string;
  source: 'official' | 'local';
  installed: boolean;
  enabled: boolean;
  has_styles: boolean;
  shortcut: PluginShortcutMeta | null;
  default_config: Record<string, unknown>;
  config: Record<string, unknown>;
  installed_at: string;
  dir_hint: string;
}

export interface PluginListResponse {
  installed: PluginRecord[];
  catalog: PluginRecord[];
}

export interface CustomSkinBadge {
  bg: string;
  fg?: string;
  label: string;
  border?: string;
}

export interface CustomSkinRecord {
  id: string;
  name: string;
  shortLabel: string;
  description: string;
  colorScheme: 'light' | 'dark';
  baseLayout: string;
  badge: CustomSkinBadge;
  cssVars: Record<string, string>;
  hasThemeCss: boolean;
  hasIcon: boolean;
  source: 'catalog' | 'custom';
  installed: boolean;
  dir_hint: string;
}

export interface CustomSkinListResponse {
  installed: CustomSkinRecord[];
  catalog: CustomSkinRecord[];
}

export interface TextToken {
  text: string;
  bold?: boolean;
  className?: string;
}

export interface PluginAppState {
  selectedArticle: Article | null;
  scrollPercent: number;
  colorScheme: 'light' | 'dark';
  activeSkinId: string;
  modalOpen: boolean;
  bossKey: boolean;
}

export type TextTransformFn = (
  text: string,
  config: Record<string, unknown>,
) => TextToken[] | null;

export interface PluginToolbarItemDef {
  id: string;
  title: string;
  icon?: string;
  prefixText?: string;
  hasSettings?: boolean;
  hideInCompact?: boolean;
  getLabel?: (config: Record<string, unknown>, appState: PluginAppState) => string;
  getCompactLabel?: (config: Record<string, unknown>, appState: PluginAppState) => string;
  isActive?: (config: Record<string, unknown>, appState: PluginAppState) => boolean;
  isVisible?: (config: Record<string, unknown>, appState: PluginAppState) => boolean;
  onClick: () => void;
}

export interface PluginShortcutDef {
  key: string;
  label: string;
  onTrigger: () => void;
}

export type PluginSettingsField =
  | {
      type: 'toggle';
      key: string;
      label: string;
      description?: string;
    }
  | {
      type: 'segmented';
      key: string;
      label: string;
      options: Array<{ value: string; label: string }>;
    }
  | {
      type: 'range';
      key: string;
      label: string;
      min: number;
      max: number;
      step: number;
      unit?: string;
    };

export interface PluginSettingsSchema {
  title: string;
  statusText?: string;
  statusTone?: 'ok' | 'warn';
  fields: PluginSettingsField[];
}

export interface RegisteredToolbarItem {
  pluginId: string;
  item: PluginToolbarItemDef;
}

export interface RegisteredShortcut {
  pluginId: string;
  shortcut: PluginShortcutDef;
}

export interface LookBusyPluginContext {
  pluginId: string;
  getConfig: () => Record<string, unknown>;
  setConfig: (patch: Record<string, unknown>) => void;
  getAppState: () => PluginAppState;
  onConfigChange: (listener: (cfg: Record<string, unknown>) => void) => void;
  onAppStateChange: (listener: (state: PluginAppState) => void) => void;
  registerTextTransform: (fn: TextTransformFn) => void;
  registerToolbarItem: (item: PluginToolbarItemDef) => void;
  registerActiveChip: (fn: (cfg: Record<string, unknown>, state: PluginAppState) => string | null) => void;
  registerShortcut: (shortcut: PluginShortcutDef) => void;
  registerSettingsSchema: (schema: PluginSettingsSchema) => void;
  setBodyClass: (className: string, on: boolean) => void;
  setCssVar: (name: string, value: string) => void;
  mountOverlay: (mountFn: (root: HTMLElement) => void | (() => void)) => void;
  toast: (msg: string) => void;
  openPluginsManager: () => void;
}

export interface PluginImportPayload {
  manifest?: Record<string, unknown>;
  main_js?: string;
  styles_css?: string;
  zip_base64?: string;
}

export interface CustomSkinImportPayload {
  manifest?: Record<string, unknown>;
  css?: string;
  zip_base64?: string;
}
