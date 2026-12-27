import type { Platform, Source } from '../types';

export const FOLDER_ALIASES: Record<string, { real: string; alias: string }> = {
  wechat: { real: '公众号', alias: '深度周刊' },
  x: { real: 'X 动态', alias: '行业观察' },
  blog: { real: '独立博客', alias: '技术简报' },
  threads: { real: 'Threads', alias: '海外摘录' },
  reddit: { real: 'Reddit', alias: '社区讨论' },
  clip: { real: '剪藏与补录', alias: '归档资料' },
};

export function folderLabel(key: string, aliasMode: boolean): string {
  const f = FOLDER_ALIASES[key];
  if (!f) return key;
  return aliasMode ? f.alias : f.real;
}

export function platformLabel(p: Platform | string): string {
  switch (p) {
    case 'wechat':
      return '公众号';
    case 'x':
      return 'X';
    case 'blog':
      return '博客';
    case 'threads':
      return 'Threads';
    case 'reddit':
      return 'Reddit';
    case 'clip':
      return '剪藏';
    default:
      return p;
  }
}

export function displaySourceName(src: Source | undefined, aliasMode: boolean): string {
  if (!src) return '未知来源';
  return aliasMode ? src.alias || src.name : src.name;
}

export function monogram(text: string): string {
  const clean = (text || 'W').replace(/^@/, '').trim();
  return clean.slice(0, 1).toUpperCase() || 'W';
}

export function parseLocalDate(raw: string): Date | null {
  if (!raw) return null;
  const normalized = raw.trim().replace(' ', 'T');
  const d = new Date(normalized);
  if (!Number.isNaN(d.getTime())) return d;
  return null;
}

export function formatShortTime(raw: string): string {
  const d = parseLocalDate(raw);
  if (!d) return raw ? raw.slice(5, 10).replace('-', '/') : '';
  const now = new Date();
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  if (sameDay) {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
  const yest = new Date(now);
  yest.setDate(now.getDate() - 1);
  const isYesterday =
    d.getFullYear() === yest.getFullYear() &&
    d.getMonth() === yest.getMonth() &&
    d.getDate() === yest.getDate();
  if (isYesterday) return '昨天';
  if (d.getFullYear() === now.getFullYear()) {
    return `${String(d.getMonth() + 1).padStart(2, '0')}/${String(d.getDate()).padStart(2, '0')}`;
  }
  return `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, '0')}/${String(d.getDate()).padStart(2, '0')}`;
}

export function formatRelativeSync(raw: string, fallback: string): string {
  if (!raw) return fallback;
  const d = parseLocalDate(raw);
  if (!d) return raw;
  const diffMin = Math.floor((Date.now() - d.getTime()) / 60000);
  if (diffMin < 1) return '刚刚同步';
  if (diffMin < 60) return `${diffMin} 分钟前同步`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} 小时前同步`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay} 天前同步`;
}

export function sourceStrategyText(src: Source): string {
  if (src.platform === 'wechat') return '按需直连';
  if (src.platform === 'x') return 'Guest 模式';
  if (src.platform === 'threads') return '免登解析';
  if (src.platform === 'reddit') return '原生 RSS';
  if (src.platform === 'clip') return '仅手动剪藏';
  const cfg = src.config || {};
  return cfg.fetch_fulltext ? 'RSS + 全文' : 'RSS 全文';
}
