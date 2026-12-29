import type { Platform } from '../types';

export interface DetectedSourceInfo {
  platform: Platform | null;
  label: string;
  detail: string;
}

const DOMAIN_LIKE_RE =
  /^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?:[/:?#]\S*)?$/;
const BARE_AT_HANDLE_RE = /^@[A-Za-z0-9_]{1,30}$/;
const REDDIT_PATH_RE = /^\/?(r|u|user)\/[A-Za-z0-9_-]+\/?$/i;
const REDDIT_URL_RE = /reddit\.com\/(r\/[A-Za-z0-9_]+|user\/[A-Za-z0-9_-]+|u\/[A-Za-z0-9_-]+)/i;
const X_URL_RE = /(?:x\.com|twitter\.com)\/([A-Za-z0-9_]+)/i;
const THREADS_URL_RE = /threads\.(?:com|net)\/@?([A-Za-z0-9_.]+)/i;

/**
 * Mirror backend auto-detection rules for instant UI feedback while typing/pasting.
 */
export function detectSourceInput(raw: string): DetectedSourceInfo {
  const val = raw.trim();
  if (!val) {
    return {
      platform: null,
      label: '',
      detail: '支持博客网址 / RSS、X、Threads、Reddit（r/xxx）、公众号文章链接或 MP_WXS_* 编号',
    };
  }
  const low = val.toLowerCase();

  if (/^MP_WXS_\d{6,}$/.test(val)) {
    return {
      platform: 'wechat',
      label: '微信公众号',
      detail: `已识别公众号编号：${val}`,
    };
  }
  if (val.startsWith('MP_WXS_')) {
    return {
      platform: 'wechat',
      label: '微信公众号',
      detail: 'MP_WXS_ 编号格式似乎不完整（应为 MP_WXS_ 加数字）',
    };
  }
  if (low.includes('mp.weixin.qq.com/') || low.includes('__biz=')) {
    return {
      platform: 'wechat',
      label: '微信公众号',
      detail: '将自动提取公众号名称与 book_id',
    };
  }

  if (low.startsWith('threads:')) {
    const uname = val.slice('threads:'.length).trim().replace(/^@/, '');
    return {
      platform: 'threads',
      label: 'Threads',
      detail: uname ? `账号 @${uname}` : '请输入 Threads 用户名',
    };
  }
  const tm = THREADS_URL_RE.exec(val);
  if (tm) {
    return {
      platform: 'threads',
      label: 'Threads',
      detail: `账号 @${tm[1]}`,
    };
  }

  if (low.startsWith('x:') || low.startsWith('twitter:')) {
    const uname = val.split(':', 2)[1].trim().replace(/^@/, '');
    return {
      platform: 'x',
      label: 'X 账号',
      detail: uname ? `账号 @${uname}（Guest 模式）` : '请输入 X 用户名',
    };
  }
  const xm = X_URL_RE.exec(val);
  if (xm) {
    return {
      platform: 'x',
      label: 'X 账号',
      detail: `账号 @${xm[1]}（Guest 模式）`,
    };
  }
  if (BARE_AT_HANDLE_RE.test(val)) {
    return {
      platform: 'x',
      label: 'X 账号',
      detail: `账号 ${val}（如需 Threads 可在下方切换平台或写 threads:${val}）`,
    };
  }

  const rm = REDDIT_URL_RE.exec(val);
  if (rm) {
    return {
      platform: 'reddit',
      label: 'Reddit',
      detail: `将订阅 ${rm[1].replace(/^u\//i, 'user/')} 的原生 RSS`,
    };
  }
  if (REDDIT_PATH_RE.test(val)) {
    const clean = val.replace(/^\/+|\/+$/g, '').replace(/^u\//i, 'user/');
    return {
      platform: 'reddit',
      label: 'Reddit',
      detail: `将订阅 ${clean} 的原生 RSS`,
    };
  }

  if (
    low.startsWith('http://') ||
    low.startsWith('https://') ||
    (!/\s/.test(val) && DOMAIN_LIKE_RE.test(val))
  ) {
    return {
      platform: 'blog',
      label: '独立博客 / RSS',
      detail: '将自动发现 RSS 订阅源并读取站点标题',
    };
  }

  return {
    platform: null,
    label: '待识别',
    detail: '未能自动识别，请补充完整链接或在「更多选项」中手动指定平台',
  };
}
