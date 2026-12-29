import type {
  CustomSkinImportPayload,
  CustomSkinListResponse,
  CustomSkinRecord,
  PluginImportPayload,
  PluginListResponse,
  PluginRecord,
} from './plugins/types';
import type {
  Article,
  BlogFulltextMode,
  BootstrapData,
  Platform,
  Settings,
  SkinOverride,
  Source,
  SourceImportReport,
  SyncResponse,
  SyncTaskStatus,
  WeChatStatus,
} from './types';

declare global {
  interface Window {
    __LOOKBUSY_API_BASE__?: string;
  }
}

export function getApiBase(): string {
  if (typeof window === 'undefined') return '';
  const raw = window.__LOOKBUSY_API_BASE__;
  return typeof raw === 'string' ? raw.trim().replace(/\/+$/, '') : '';
}

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const base = getApiBase();
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${base}${normalized}`;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(apiUrl(url), {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  bootstrap: () => request<BootstrapData>('/api/bootstrap'),

  listArticles: (params?: { limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set('limit', String(params.limit));
    const qStr = qs.toString();
    return request<{ items: Article[]; count: number }>(
      `/api/articles${qStr ? `?${qStr}` : ''}`,
    );
  },

  patchArticle: (id: string, body: { is_read?: boolean; is_starred?: boolean }) =>
    request<Article>(`/api/articles/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  markAllRead: (body: { ids?: string[]; platform?: string; source_id?: string }) =>
    request<{ ok: boolean; updated: number }>('/api/articles/mark-all-read', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  createSource: (body: {
    platform?: Platform | 'auto';
    name?: string;
    alias?: string;
    url?: string;
    handle?: string;
    verify?: boolean;
  }) =>
    request<Source>('/api/sources', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  batchCreateSources: (body: { text: string; verify?: boolean }) =>
    request<SourceImportReport>('/api/sources/batch', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  importSources: (body: {
    content: string;
    format?: 'auto' | 'opml' | 'json';
    filename?: string;
    verify?: boolean;
  }) =>
    request<SourceImportReport>('/api/sources/import', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  patchSource: (
    id: string,
    body: { name?: string; alias?: string; enabled?: boolean },
  ) =>
    request<Source>(`/api/sources/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  deleteSource: (id: string) =>
    request<{ ok: boolean; deleted_id: string }>(
      `/api/sources/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
    ),

  sync: (scope: string, sourceIds?: string[]) =>
    request<SyncResponse>('/api/sync', {
      method: 'POST',
      body: JSON.stringify(
        sourceIds && sourceIds.length > 0 ? { scope, source_ids: sourceIds } : { scope },
      ),
    }),

  startSync: (scope: string, sourceIds?: string[]) =>
    request<SyncTaskStatus>('/api/sync/start', {
      method: 'POST',
      body: JSON.stringify(
        sourceIds && sourceIds.length > 0 ? { scope, source_ids: sourceIds } : { scope },
      ),
    }),

  getSyncStatus: () => request<SyncTaskStatus>('/api/sync/status'),

  cancelSync: () =>
    request<SyncTaskStatus>('/api/sync/cancel', {
      method: 'POST',
    }),

  wechatStatus: () => request<WeChatStatus>('/api/wechat/status'),

  startWechatQR: () =>
    request<{
      session_id: string;
      status: string;
      qr_image: string;
      message: string;
    }>('/api/wechat/qr/start', { method: 'POST' }),

  pollWechatQR: (sessionId: string) =>
    request<{
      session_id: string;
      status: string;
      message: string;
      vid: string;
    }>(`/api/wechat/qr/poll/${encodeURIComponent(sessionId)}`),

  clip: (body: {
    platform: string;
    title?: string;
    author?: string;
    url?: string;
    content_text?: string;
  }) =>
    request<Article>('/api/clip', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  patchSettings: (
    body: Partial<{
      active_skin: string;
      alias_mode: string | boolean;
      auto_sync_on_startup: string | boolean;
      sync_max_items: string | number;
      sync_max_age_days: string | number;
      sync_blog_fulltext_mode: BlogFulltextMode;
      auto_sync_interval_min: string | number;
      reader_font_size: string | number;
      reader_font_family: 'sans' | 'serif';
      skin_overrides: string | Record<string, SkinOverride>;
      sync_desktop_shortcut: string | boolean;
      desktop_shortcut_name: string;
      close_behavior: 'ask' | 'tray' | 'exit';
    }>,
  ) =>
    request<Settings>('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  listPlugins: () => request<PluginListResponse>('/api/plugins'),

  installPlugin: (pluginId: string) =>
    request<PluginRecord>(`/api/plugins/install/${encodeURIComponent(pluginId)}`, {
      method: 'POST',
    }),

  importPlugin: (payload: PluginImportPayload) =>
    request<PluginRecord>('/api/plugins/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  patchPlugin: (
    pluginId: string,
    body: { enabled?: boolean; config?: Record<string, unknown> },
  ) =>
    request<PluginRecord>(`/api/plugins/${encodeURIComponent(pluginId)}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  uninstallPlugin: (pluginId: string) =>
    request<{ ok: boolean; uninstalled_id: string }>(
      `/api/plugins/${encodeURIComponent(pluginId)}`,
      { method: 'DELETE' },
    ),

  listCustomSkins: () => request<CustomSkinListResponse>('/api/skins/custom'),

  installCustomSkin: (skinId: string) =>
    request<CustomSkinRecord>(`/api/skins/custom/install/${encodeURIComponent(skinId)}`, {
      method: 'POST',
    }),

  importCustomSkin: (payload: CustomSkinImportPayload) =>
    request<CustomSkinRecord>('/api/skins/custom/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  uninstallCustomSkin: (skinId: string) =>
    request<{ ok: boolean; uninstalled_id: string; reset_active_skin?: string }>(
      `/api/skins/custom/${encodeURIComponent(skinId)}`,
      { method: 'DELETE' },
    ),
};
