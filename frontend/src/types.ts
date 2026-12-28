export type Platform = 'wechat' | 'x' | 'blog' | 'threads' | 'reddit' | 'clip';

export interface ContentBlock {
  t: 'p' | 'h3' | 'q' | 'code';
  v: string;
}

export interface Source {
  id: string;
  platform: Platform;
  name: string;
  alias: string;
  handle: string;
  email: string;
  url: string;
  config: Record<string, unknown>;
  enabled: boolean;
  last_synced_at: string;
  last_error: string;
  created_at: string;
  article_count: number;
  unread_count: number;
}

export interface Article {
  id: string;
  source_id: string;
  platform: Platform;
  external_id: string;
  url: string;
  title: string;
  author: string;
  summary: string;
  content_text: string;
  content_blocks: ContentBlock[];
  images: string[];
  image_count: number;
  word_count: number;
  published_at: string;
  fetched_at: string;
  is_read: boolean;
  is_starred: boolean;
}

export interface SkinOverride {
  app_title?: string;
  boss_title?: string;
  icon_path?: string;
}

export type CloseBehavior = 'ask' | 'tray' | 'exit';

export interface Settings {
  active_skin: string;
  alias_mode: string;
  auto_sync_on_startup: string;
  skin_overrides?: string;
  sync_desktop_shortcut?: string;
  desktop_shortcut_name?: string;
  close_behavior?: CloseBehavior | string;
  last_non_wechat_sync: string;
  last_wechat_sync: string;
}

export interface WeChatStatus {
  valid: boolean;
  vid: string;
  saved_at: string;
  detail: string;
}

export interface BootstrapData {
  settings: Settings;
  sources: Source[];
  stats: {
    total: number;
    unread: number;
    starred: number;
  };
  wechat_status: WeChatStatus;
}

export interface SyncItemResult {
  source_id: string;
  name: string;
  platform: Platform;
  ok: boolean;
  mode?: string;
  fetched: number;
  added: number;
  error: string;
}

export interface SyncResponse {
  ok: boolean;
  busy: boolean;
  scope: string;
  status?: string;
  added_total: number;
  need_login: boolean;
  error: string;
  synced_at?: string;
  results: SyncItemResult[];
}
