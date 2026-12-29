import React, { useEffect, useMemo, useState } from 'react';
import { ArticleBody } from '../../components/ArticleBody';
import { SkinSwitcher } from '../../components/SkinSwitcher';
import { PluginToolbarSlot } from '../../plugins/PluginToolbarSlot';
import {
  IconArchive,
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconCopy,
  IconExternal,
  IconEyeOff,
  IconFilter,
  IconInbox,
  IconLayout,
  IconMail,
  IconMenu,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconShield,
  IconStar,
  IconWaffle,
} from '../../components/Icons';
import { displaySourceName, folderLabel, formatShortTime, monogram } from '../../utils/format';
import type { BossKeyProps, SkinDefinition, SkinProps } from '../types';
import './mail.css';

const MailBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <div className="boss-overlay">
    <div className="boss-ol-bar">
      <span>邮件工作台 · 收件箱</span>
      <button type="button" className="boss-ol-hint" onClick={onDismiss}>
        按 ESC 返回
      </button>
    </div>
    <div className="boss-ol-body">
      <div className="boss-ol-card">
        <h2>今天没有需要处理的新邮件</h2>
        <p>所有重要邮件已归档。以下为今日待办清单：</p>
        <ul className="boss-todo">
          <li>
            <label>
              <input type="checkbox" defaultChecked />
              <span>整理本周研发进度同步文档</span>
            </label>
          </li>
          <li>
            <label>
              <input type="checkbox" />
              <span>复核 Q4 需求评审遗留问题清单</span>
            </label>
          </li>
          <li>
            <label>
              <input type="checkbox" />
              <span>与测试团队确认下周灰度发布窗口</span>
            </label>
          </li>
          <li>
            <label>
              <input type="checkbox" />
              <span>更新接口文档与异常码说明</span>
            </label>
          </li>
        </ul>
      </div>
    </div>
  </div>
);

const GROUP_ORDER = ['wechat', 'x', 'blog', 'threads', 'reddit'];

const MailSkin: React.FC<SkinProps> = ({
  articles,
  sources,
  sourceMap,
  selectedArticle,
  selectedId,
  search,
  aliasMode,
  syncingNonWechat,
  syncProgressText,
  rssSyncText,
  wxSyncText,
  availableSkins,
  activeSkinId,
  activeSkinMeta,
  mobileReading,
  zenMode,
  isFullscreen,
  modalOpen,
  bossKey,
  scrollPercent,
  onMobileReadingChange,
  onSelectArticle,
  onToggleStar,
  onToggleRead,
  onCopyText,
  onMarkAllRead,
  onSearchChange,
  onSyncNonWechat,
  onOpenWeChatModal,
  onOpenManageModal,
  onToggleAlias,
  onSwitchSkin,
  onToggleBossKey,
  onToggleZen,
  onToggleFullscreen,
  onReaderScrollProgress,
  onVisibleArticlesChange,
}) => {
  const [scope, setScope] = useState<string>('inbox');
  const [tab, setTab] = useState<'all' | 'unread' | 'starred'>('all');
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [drawerOpen, setDrawerOpen] = useState(false);

  const unreadTotal = useMemo(() => articles.filter((a) => !a.is_read).length, [articles]);
  const starredTotal = useMemo(() => articles.filter((a) => a.is_starred).length, [articles]);
  const clipTotal = useMemo(() => articles.filter((a) => a.platform === 'clip').length, [articles]);

  const activeGroups = useMemo(
    () => GROUP_ORDER.filter((g) => sources.some((s) => s.platform === g)),
    [sources],
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return articles.filter((a) => {
      if (scope === 'starred' && !a.is_starred) return false;
      else if (scope === 'clip' && a.platform !== 'clip') return false;
      else if (scope.startsWith('group:') && a.platform !== scope.slice(6)) return false;
      else if (scope.startsWith('src:') && a.source_id !== scope.slice(4)) return false;

      if (unreadOnly && a.is_read) return false;
      if (tab === 'unread' && a.is_read) return false;
      if (tab === 'starred' && !a.is_starred) return false;

      if (q) {
        const src = sourceMap[a.source_id];
        const hay = [
          a.title,
          a.summary,
          a.author,
          src?.name || '',
          src?.alias || '',
          src?.handle || '',
          a.content_text,
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [articles, scope, unreadOnly, tab, search, sourceMap]);

  useEffect(() => {
    onVisibleArticlesChange(filtered.map((a) => a.id));
  }, [filtered, onVisibleArticlesChange]);

  const listTitle = useMemo(() => {
    if (scope === 'inbox') return '收件箱';
    if (scope === 'all') return '全部邮件';
    if (scope === 'starred') return '已标记';
    if (scope === 'clip') return folderLabel('clip', aliasMode);
    if (scope.startsWith('group:')) return folderLabel(scope.slice(6), aliasMode);
    if (scope.startsWith('src:')) return displaySourceName(sourceMap[scope.slice(4)], aliasMode);
    return '收件箱';
  }, [scope, aliasMode, sourceMap]);

  const pickScope = (nextScope: string) => {
    setScope(nextScope);
    setDrawerOpen(false);
    onMobileReadingChange(false);
  };

  const cur = selectedArticle || filtered[0] || null;
  const curSrc = cur ? sourceMap[cur.source_id] : undefined;
  const curLabel = cur ? (curSrc ? displaySourceName(curSrc, aliasMode) : cur.author || '未知来源') : '';
  const appState = useMemo(
    () => ({
      selectedArticle: cur,
      scrollPercent,
      colorScheme: activeSkinMeta.colorScheme,
      activeSkinId,
      modalOpen,
      bossKey,
    }),
    [cur, scrollPercent, activeSkinMeta.colorScheme, activeSkinId, modalOpen, bossKey],
  );

  return (
    <section
      className={`skin-mail ${mobileReading ? 'mobile-reading' : ''} ${zenMode ? 'wf-zen-mode' : ''}`}
      aria-label="经典蓝邮件视图"
    >
      <header className="ol-topbar">
        <div className="ol-brand-group">
          <button
            type="button"
            className="ol-menu-btn"
            title="展开文件夹"
            aria-label="展开文件夹"
            onClick={() => setDrawerOpen((v) => !v)}
          >
            <IconMenu />
          </button>
          <button type="button" className="ol-waffle" title="办公应用" aria-label="应用启动器">
            <IconWaffle />
          </button>
          <span className="ol-wordmark">邮件工作台</span>
        </div>

        <div className="ol-search-wrap">
          <IconSearch size="sm" />
          <input
            id="wf-search-input"
            className="ol-search"
            type="search"
            placeholder="搜索邮件、发件人或内容"
            autoComplete="off"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
          />
          <span className="ol-search-kbd">/</span>
        </div>

        <div className="ol-top-spacer" />

        <div className="ol-top-actions">
          <button
            type="button"
            className={`ol-top-btn ${syncingNonWechat ? 'sync-active' : ''}`}
            title={
              syncingNonWechat
                ? `同步进行中（${syncProgressText || '刷新中…'}），点击查看进度详情`
                : '刷新博客与 X'
            }
            onClick={onSyncNonWechat}
          >
            <IconRefresh size="sm" className={syncingNonWechat ? 'spin' : ''} />
            <span className="lbl">
              {syncingNonWechat ? syncProgressText || '刷新中…' : '刷新博客/X'}
            </span>
          </button>
          <button
            type="button"
            className="ol-top-btn"
            title="按需同步微信公众号"
            onClick={onOpenWeChatModal}
          >
            <IconMail size="sm" />
            <span className="lbl">同步公众号</span>
          </button>
          <button
            type="button"
            className={`ol-top-btn ${aliasMode ? 'active' : ''}`}
            title={aliasMode ? '当前：办公别名模式（点击切回真实作者名）' : '一键切换真实作者名 / 办公别名'}
            onClick={onToggleAlias}
          >
            <IconShield size="sm" />
            <span className="lbl">{aliasMode ? '已隐身' : '办公别名'}</span>
          </button>
          <button
            type="button"
            className="ol-top-btn"
            title="订阅源管理与单篇补录"
            onClick={() => onOpenManageModal('sources')}
          >
            <IconSettings size="sm" />
            <span className="lbl">源管理</span>
          </button>
          <button
            type="button"
            className="ol-top-btn"
            title="扩展插件管理"
            onClick={() => onOpenManageModal('plugins')}
          >
            <span className="lbl">扩展</span>
          </button>
          <SkinSwitcher
            availableSkins={availableSkins}
            activeSkinId={activeSkinId}
            onSwitchSkin={onSwitchSkin}
            onManageSkins={() => onOpenManageModal('appearance')}
            placement="bottom-right"
            triggerClassName="ol-top-btn"
            triggerTitle="切换皮肤"
          >
            <IconLayout size="sm" />
            <span className="lbl">皮肤</span>
            <IconChevronDown size="sm" />
          </SkinSwitcher>
          <button
            type="button"
            className="ol-top-btn"
            title="老板键（快捷键 ESC）"
            onClick={onToggleBossKey}
          >
            <IconEyeOff size="sm" />
            <span className="lbl">ESC</span>
          </button>
          <span className="ol-avatar" title="本地工作区">
            WF
          </span>
        </div>
      </header>

      <div className="ol-cmdbar">
        <button
          type="button"
          className="ol-cmd-btn primary"
          onClick={() => onOpenManageModal('clip')}
        >
          <IconPlus size="sm" />
          新建剪藏
        </button>
        <span className="ol-cmd-sep" />
        <button
          type="button"
          className="ol-cmd-btn"
          onClick={() => onMarkAllRead(filtered.map((a) => a.id))}
        >
          <IconCheck size="sm" />
          全部标为已读
        </button>
        <button
          type="button"
          className={`ol-cmd-btn ${unreadOnly ? 'toggled' : ''}`}
          onClick={() => setUnreadOnly((v) => !v)}
        >
          <IconFilter size="sm" />
          仅看未读
        </button>
        <div className="ol-cmd-meta">
          <PluginToolbarSlot
            className="plugin-slot ol-plugin-slot"
            buttonClassName="ol-cmd-btn"
            appState={appState}
          />
          <button
            type="button"
            className={`ol-cmd-btn ${zenMode ? 'toggled' : ''}`}
            title="窗内专注阅读 ( z )"
            onClick={onToggleZen}
          >
            专注
          </button>
          <button
            type="button"
            className="ol-cmd-btn"
            title="真全屏沉浸 ( f / F11 )"
            onClick={onToggleFullscreen}
          >
            {isFullscreen ? '退全屏' : '全屏'}
          </button>
          <span className="ol-sync-hint">
            博客/X {rssSyncText} · 公众号 {wxSyncText}（按需拉取）
          </span>
        </div>
      </div>

      <div className="ol-body">
        {drawerOpen && (
          <div className="drawer-backdrop" onClick={() => setDrawerOpen(false)} />
        )}

        <nav className={`ol-rail scroll-y ${drawerOpen ? 'open' : ''}`} aria-label="文件夹">
          <div className="ol-sec-title">常用</div>
          <button
            type="button"
            className={`ol-folder ${scope === 'inbox' ? 'active' : ''}`}
            onClick={() => pickScope('inbox')}
          >
            <IconInbox size="sm" />
            <span className="ol-folder-label">收件箱</span>
            {unreadTotal > 0 && <span className="ol-folder-count">{unreadTotal}</span>}
          </button>
          <button
            type="button"
            className={`ol-folder ${scope === 'all' ? 'active' : ''}`}
            onClick={() => pickScope('all')}
          >
            <IconMail size="sm" />
            <span className="ol-folder-label">全部邮件</span>
            <span className="ol-folder-count muted">{articles.length}</span>
          </button>
          <button
            type="button"
            className={`ol-folder ${scope === 'starred' ? 'active' : ''}`}
            onClick={() => pickScope('starred')}
          >
            <IconStar size="sm" />
            <span className="ol-folder-label">已标记</span>
            {starredTotal > 0 && <span className="ol-folder-count muted">{starredTotal}</span>}
          </button>
          <button
            type="button"
            className={`ol-folder ${scope === 'clip' ? 'active' : ''}`}
            onClick={() => pickScope('clip')}
          >
            <IconArchive size="sm" />
            <span className="ol-folder-label">{folderLabel('clip', aliasMode)}</span>
            {clipTotal > 0 && <span className="ol-folder-count muted">{clipTotal}</span>}
          </button>

          <div className="ol-sec-title" style={{ marginTop: 8 }}>
            文件夹
          </div>
          {activeGroups.map((g) => {
            const groupSrcs = sources.filter((s) => s.platform === g);
            const gUnread = articles.filter((a) => a.platform === g && !a.is_read).length;
            const isCol = Boolean(collapsed[g]);
            return (
              <div key={g} className={`ol-group ${isCol ? 'collapsed' : ''}`}>
                <button
                  type="button"
                  className={`ol-group-hdr ${scope === `group:${g}` ? 'active' : ''}`}
                  onClick={() => pickScope(`group:${g}`)}
                >
                  <span
                    className="ol-chev-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      setCollapsed((prev) => ({ ...prev, [g]: !prev[g] }));
                    }}
                  >
                    <IconChevronDown size="sm" className="ol-chevron" />
                  </span>
                  <span className="ol-folder-label">{folderLabel(g, aliasMode)}</span>
                  {gUnread > 0 && <span className="ol-folder-count">{gUnread}</span>}
                </button>
                {!isCol && (
                  <div className="ol-group-items">
                    {groupSrcs.map((s) => {
                      const c = articles.filter((a) => a.source_id === s.id && !a.is_read).length;
                      return (
                        <button
                          key={s.id}
                          type="button"
                          className={`ol-folder ol-folder-sub ${scope === `src:${s.id}` ? 'active' : ''}`}
                          onClick={() => pickScope(`src:${s.id}`)}
                        >
                          <span className="ol-folder-label">
                            {displaySourceName(s, aliasMode)}
                          </span>
                          {c > 0 && <span className="ol-folder-count">{c}</span>}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </nav>

        <div className="ol-list-pane">
          <div className="ol-list-hdr">
            <div className="ol-list-title">{listTitle}</div>
            <div className="ol-pills">
              {(['all', 'unread', 'starred'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  className={`ol-pill ${tab === t ? 'active' : ''}`}
                  onClick={() => setTab(t)}
                >
                  {t === 'all' ? '全部' : t === 'unread' ? '未读' : '已标记'}
                </button>
              ))}
            </div>
          </div>
          <div className="ol-list scroll-y">
            {filtered.length === 0 ? (
              <div className="empty-state">
                {articles.length === 0
                  ? '暂无内容，点击顶部「刷新博客/X」或「同步公众号」拉取订阅'
                  : '当前筛选条件下没有内容'}
              </div>
            ) : (
              filtered.map((a) => {
                const src = sourceMap[a.source_id];
                const sender = src ? displaySourceName(src, aliasMode) : a.author || '未知来源';
                return (
                  <div
                    key={a.id}
                    data-art-id={a.id}
                    className={`ol-row ${a.is_read ? '' : 'unread'} ${a.id === selectedId ? 'selected' : ''}`}
                    onClick={() => onSelectArticle(a.id, true)}
                  >
                    <div className="ol-row-top">
                      <span className="ol-row-sender">{sender}</span>
                      <span className="ol-row-right">
                        <button
                          type="button"
                          className={`ol-row-star ${a.is_starred ? 'starred' : ''}`}
                          title={a.is_starred ? '取消标记' : '标星'}
                          onClick={(e) => {
                            e.stopPropagation();
                            onToggleStar(a);
                          }}
                        >
                          <IconStar size="sm" />
                        </button>
                        <span className="ol-row-time">
                          {formatShortTime(a.published_at || a.fetched_at)}
                        </span>
                      </span>
                    </div>
                    <div className="ol-row-subject">{a.title}</div>
                    <div className="ol-row-snippet">{a.summary}</div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        <main className="ol-reader-pane">
          <button
            type="button"
            className="ol-mobile-back"
            onClick={() => onMobileReadingChange(false)}
          >
            <IconChevronLeft size="sm" />
            返回列表
          </button>
          <div
            className="ol-reader-scroll scroll-y"
            onScroll={(e) => {
              const el = e.currentTarget;
              const max = el.scrollHeight - el.clientHeight;
              onReaderScrollProgress(max > 0 ? Math.min(100, Math.max(0, (el.scrollTop / max) * 100)) : 100);
            }}
          >
            {!cur ? (
              <div className="empty-state">选择左侧条目开始阅读</div>
            ) : (
              <div className="ol-reader-inner">
                <h1 className="ol-mail-subject">{cur.title}</h1>
                <div className="ol-mail-card">
                  <div className="ol-monogram">{monogram(curLabel)}</div>
                  <div className="ol-mail-meta">
                    <div className="ol-mail-from">
                      <span>{curLabel}</span>
                      <span className="ol-mail-addr">
                        &lt;{curSrc?.email || 'feed@digest.local'}&gt;
                      </span>
                    </div>
                    <div className="ol-mail-date">
                      {cur.published_at || cur.fetched_at} · 分类：
                      {folderLabel(cur.platform, aliasMode)}
                    </div>
                  </div>
                  <div className="ol-reader-actions">
                    <button
                      type="button"
                      className={`icon-act ${cur.is_starred ? 'starred' : ''}`}
                      title="标星（S）"
                      onClick={() => onToggleStar(cur)}
                    >
                      <IconStar size="sm" />
                    </button>
                    <button
                      type="button"
                      className="icon-act"
                      title="切换已读/未读（M）"
                      onClick={() => onToggleRead(cur)}
                    >
                      <IconMail size="sm" />
                      <span>{cur.is_read ? '标未读' : '标已读'}</span>
                    </button>
                    <button
                      type="button"
                      className="icon-act"
                      title="复制纯文本"
                      onClick={() => onCopyText(cur)}
                    >
                      <IconCopy size="sm" />
                    </button>
                    {cur.url && cur.url.startsWith('http') && (
                      <a
                        className="icon-act"
                        href={cur.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        title="打开原文（O）"
                      >
                        <IconExternal size="sm" />
                        <span>原文</span>
                      </a>
                    )}
                  </div>
                </div>
                <ArticleBody article={cur} />
              </div>
            )}
          </div>
        </main>
      </div>
    </section>
  );
};

const mailSkin: SkinDefinition = {
  meta: {
    id: 'mail',
    name: '经典蓝邮件',
    shortLabel: '邮件',
    description: '经典蓝顶栏 + 邮件三栏阅读体验',
    order: 1,
    colorScheme: 'light',
    source: 'builtin',
    badge: { bg: '#0f6cbd', fg: '#ffffff', label: '邮' },
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey ? '收件箱 - 邮件工作台' : unread > 0 ? `收件箱 (${unread}) - 邮件工作台` : '收件箱 - 邮件工作台',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#0f6cbd"/><rect x="6" y="9" width="20" height="14" rx="2" fill="none" stroke="#fff" stroke-width="2.2"/><path d="M6 10l10 7 10-7" fill="none" stroke="#fff" stroke-width="2.2"/></svg>',
  Component: MailSkin,
  BossKeyComponent: MailBossKey,
};

export default mailSkin;
