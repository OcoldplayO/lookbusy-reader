import type {
  Article,
  BootstrapData,
  Platform,
  Settings,
  SkinOverride,
  Source,
  SyncResponse,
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
    platform: Platform;
    name?: string;
    alias?: string;
    url?: string;
    handle?: string;
  }) =>
    request<Source>('/api/sources', {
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

  sync: (scope: string) =>
    request<SyncResponse>('/api/sync', {
      method: 'POST',
      body: JSON.stringify({ scope }),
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
};
