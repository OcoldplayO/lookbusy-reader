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
  warning?: string;
}

export interface SourceImportItemResult {
  line: number;
  raw: string;
  platform: string;
  name: string;
  status: 'added' | 'skipped' | 'failed';
  reason: string;
  warning?: string;
}

export interface SourceImportReport {
  ok: boolean;
  total: number;
  added: number;
  skipped: number;
  failed: number;
  items: SourceImportItemResult[];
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
export type BlogFulltextMode = 'rss_only' | 'smart' | 'always';

export interface Settings {
  active_skin: string;
  alias_mode: string;
  auto_sync_on_startup: string;
  sync_max_items?: string;
  sync_max_age_days?: string;
  sync_blog_fulltext_mode?: BlogFulltextMode | string;
  auto_sync_interval_min?: string;
  reader_font_size?: string;
  reader_font_family?: 'sans' | 'serif' | string;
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
  cancelled?: boolean;
  scope: string;
  status?: string;
  added_total: number;
  need_login: boolean;
  error: string;
  synced_at?: string;
  elapsed_ms?: number;
  results: SyncItemResult[];
}

export type SyncTaskItemStatus =
  | 'waiting'
  | 'running'
  | 'ok'
  | 'skip'
  | 'error'
  | 'cancelled';

export interface SyncTaskItem {
  source_id: string;
  name: string;
  alias?: string;
  platform: Platform;
  status: SyncTaskItemStatus;
  detail: string;
  fetched: number;
  added: number;
  elapsed_ms: number;
  error: string;
}

export interface SyncTaskStatus {
  ok?: boolean;
  busy?: boolean;
  task_id: string;
  running: boolean;
  cancelling: boolean;
  cancelled: boolean;
  scope: string;
  source_ids: string[];
  started_at: string;
  finished_at: string;
  elapsed_ms: number;
  total: number;
  completed: number;
  ok_count: number;
  skipped_count: number;
  failed_count: number;
  cancelled_count: number;
  added_total: number;
  status: 'idle' | 'running' | 'ok' | 'partial' | 'error' | 'cancelled';
  need_login: boolean;
  error: string;
  synced_at: string;
  items: SyncTaskItem[];
}
