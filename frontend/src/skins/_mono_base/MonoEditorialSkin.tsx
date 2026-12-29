import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArticleBody } from '../../components/ArticleBody';
import {
  IconCheck,
  IconChevronLeft,
  IconCopy,
  IconExternal,
  IconEyeOff,
  IconMail,
  IconMenu,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconShield,
  IconStar,
} from '../../components/Icons';
import { SkinSwitcher } from '../../components/SkinSwitcher';
import { usePlugins } from '../../plugins/PluginContext';
import { PluginToolbarSlot } from '../../plugins/PluginToolbarSlot';
import { displaySourceName, formatShortTime, platformLabel } from '../../utils/format';
import type { SkinProps } from '../types';
import './mono.css';

const HAS_INTL_SEGMENTER =
  typeof Intl !== 'undefined' && typeof (Intl as unknown as { Segmenter?: unknown }).Segmenter === 'function';

const SidebarCollapseIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <rect x="2" y="2.5" width="12" height="11" rx="1.8" />
    <path d="M6 2.5v11" />
  </svg>
);

const ContrastIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <circle cx="8" cy="8" r="5.5" />
    <path d="M8 2.5a5.5 5.5 0 0 1 0 11z" fill="currentColor" stroke="none" />
  </svg>
);

const PluginIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M6 2.5h4v2a1.5 1.5 0 0 0 3 0V6h.5v4H12a1.5 1.5 0 0 0 0 3h-1.5v.5h-4V12a1.5 1.5 0 0 0-3 0H2.5V8H4a1.5 1.5 0 0 0 0-3H2.5V2.5H6z" />
  </svg>
);

const ZenIcon: React.FC = () => (
  <svg className="ico ico-sm" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M2.5 5.5V2.5h3M13.5 5.5V2.5h-3M2.5 10.5v3h3M13.5 10.5v3h-3" />
  </svg>
);

export const MonoEditorialSkin: React.FC<SkinProps> = ({
  articles,
  sourceMap,
  selectedArticle,
  selectedId,
  search,
  aliasMode,
  syncingNonWechat,
  syncProgressText,
  availableSkins,
  activeSkinId,
  activeSkinMeta,
  mobileReading,
  zenMode,
  isFullscreen,
  modalOpen,
  bossKey,
  scrollPercent,
  onSelectArticle,
  onToggleStar,
  onToggleRead,
  onCopyText,
  onSearchChange,
  onSyncNonWechat,
  onOpenWeChatModal,
  onOpenManageModal,
  onToggleAlias,
  onSwitchSkin,
  onToggleBossKey,
  onToggleZen,
  onToggleFullscreen,
  onOpenTypography,
  onReaderScrollProgress,
  onVisibleArticlesChange,
  onToggleSidebarRef,
}) => {
  const [filter, setFilter] = useState<'all' | 'unread' | 'starred'>('all');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const { enabledCount, activeChips, shortcuts: pluginShortcuts } = usePlugins();

  useEffect(() => {
    if (!onToggleSidebarRef) return;
    onToggleSidebarRef.current = () => {
      if (window.innerWidth <= 739) {
        setMobileDrawerOpen((v) => !v);
      } else {
        setSidebarCollapsed((v) => !v);
      }
    };
    return () => {
      if (onToggleSidebarRef) onToggleSidebarRef.current = null;
    };
  }, [onToggleSidebarRef]);

  useEffect(() => {
    if (mobileReading && window.innerWidth <= 739) {
      setMobileDrawerOpen(false);
    }
  }, [mobileReading]);

  const counts = useMemo(() => {
    const unread = articles.filter((a) => !a.is_read).length;
    const starred = articles.filter((a) => a.is_starred).length;
    return { all: articles.length, unread, starred };
  }, [articles]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return articles.filter((a) => {
      if (filter === 'unread' && a.is_read) return false;
      if (filter === 'starred' && !a.is_starred) return false;
      if (q) {
        const src = sourceMap[a.source_id];
        const hay = [
          a.title,
          a.summary,
          a.author,
          src?.name || '',
          src?.alias || '',
          a.content_text,
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [articles, filter, search, sourceMap]);

  useEffect(() => {
    onVisibleArticlesChange(filtered.map((a) => a.id));
  }, [filtered, onVisibleArticlesChange]);

  const cur = selectedArticle || filtered[0] || null;
  const curSrc = cur ? sourceMap[cur.source_id] : undefined;
  const curLabel = cur
    ? curSrc
      ? displaySourceName(curSrc, aliasMode)
      : cur.author || '未知来源'
    : '';
  const estMin = cur ? Math.max(1, Math.round((cur.word_count || 0) / 320)) : 1;

  const curIndex = cur ? filtered.findIndex((a) => a.id === cur.id) : -1;
  const prevArt = curIndex > 0 ? filtered[curIndex - 1] : null;
  const nextArt = curIndex >= 0 && curIndex < filtered.length - 1 ? filtered[curIndex + 1] : null;

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 0;
    }
    onReaderScrollProgress(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cur?.id]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const max = el.scrollHeight - el.clientHeight;
    const ratio = max > 0 ? Math.min(1, Math.max(0, el.scrollTop / max)) : 1;
    onReaderScrollProgress(ratio * 100);
  };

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

  const isMonoBuiltin = activeSkinId === 'mono-dark' || activeSkinId === 'mono-light';
  const badgeBg = activeSkinMeta.badge?.bg || (activeSkinMeta.colorScheme === 'dark' ? '#161616' : '#f4f4f0');
  const badgeFg = activeSkinMeta.badge?.fg || (activeSkinMeta.colorScheme === 'dark' ? '#f4f4f0' : '#141414');
  const badgeBorder = activeSkinMeta.badge?.border;

  const shortcutItems = useMemo(() => {
    const items: Array<[string, string]> = [];
    pluginShortcuts.forEach((ps) => {
      items.push([ps.shortcut.key, ps.shortcut.label]);
    });
    items.push(
      ['z', '窗内专注'],
      ['f', '真全屏'],
      ['j/k', '切篇'],
      ['[', '目录'],
      ['s', '标星'],
      ['Esc', '老板键'],
    );
    return items;
  }, [pluginShortcuts]);

  return (
    <section
      className={`skin-mono is-${activeSkinMeta.colorScheme} ${sidebarCollapsed ? 'sidebar-collapsed' : ''} ${zenMode ? 'zen-mode' : ''} ${mobileDrawerOpen ? 'mobile-drawer-open' : ''}`}
      aria-label={activeSkinMeta.name}
    >
      <div className="mono-progress-track" aria-hidden="true">
        <div
          className="mono-progress-fill"
          style={{ width: `${scrollPercent.toFixed(1)}%` }}
        />
      </div>

      {/* Left Sidebar Directory */}
      <aside className="mono-sidebar" aria-label="文章目录">
        <div className="mono-sidebar-hdr">
          <div className="mono-brand">
            <span
              className="mono-brand-mark"
              style={{
                background: badgeBg,
                color: badgeFg,
                border: badgeBorder ? `1px solid ${badgeBorder}` : '1px solid var(--border-strong)',
              }}
              aria-hidden="true"
            >
              {activeSkinMeta.badge?.label || '黑'}
            </span>
            <span className="mono-brand-name">{activeSkinMeta.name}</span>
          </div>
          <button
            type="button"
            className="mono-tb-btn icon-only mono-desktop-only"
            title="收起目录 ( [ )"
            aria-label="收起目录"
            onClick={() => setSidebarCollapsed(true)}
          >
            <IconChevronLeft size="sm" />
          </button>
        </div>

        <div className="mono-sidebar-search">
          <IconSearch size="sm" />
          <input
            id="wf-search-input"
            className="mono-search-input"
            type="search"
            placeholder="筛选标题、作者或正文"
            autoComplete="off"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
          />
          <span className="mono-search-kbd">/</span>
        </div>

        <div className="mono-filter-row" role="tablist" aria-label="筛选条件">
          {(
            [
              ['all', '全部', counts.all],
              ['unread', '未读', counts.unread],
              ['starred', '标星', counts.starred],
            ] as const
          ).map(([key, label, cnt]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={filter === key}
              className={`mono-filter-btn ${filter === key ? 'active' : ''}`}
              onClick={() => setFilter(key)}
            >
              {label} <span className="mono-filter-count">{cnt}</span>
            </button>
          ))}
        </div>

        <div className="mono-article-list scroll-y">
          {filtered.length === 0 ? (
            <div className="empty-state" style={{ padding: '32px 14px', fontSize: 12 }}>
              {articles.length === 0
                ? '暂无内容，点击下方刷新或同步按钮拉取订阅'
                : '没有匹配的文章'}
            </div>
          ) : (
            filtered.map((a) => {
              const src = sourceMap[a.source_id];
              const label = src ? displaySourceName(src, aliasMode) : a.author || '未知来源';
              const min = Math.max(1, Math.round((a.word_count || 0) / 320));
              return (
                <button
                  key={a.id}
                  type="button"
                  data-art-id={a.id}
                  className={`mono-art-item ${a.id === selectedId ? 'active' : ''} ${a.is_read ? 'is-read' : ''}`}
                  onClick={() => {
                    setMobileDrawerOpen(false);
                    onSelectArticle(a.id, true);
                  }}
                >
                  <div className="mono-art-item-top">
                    <span className="mono-art-item-source">
                      {!a.is_read && <span className="mono-unread-dot" aria-label="未读" />}
                      <span>{label}</span>
                    </span>
                    <span>{formatShortTime(a.published_at || a.fetched_at)}</span>
                  </div>
                  <div className="mono-art-item-title">{a.title}</div>
                  <div className="mono-art-item-meta">
                    <span className="mono-plat-pill">{platformLabel(a.platform)}</span>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      {a.is_starred && <span className="mono-star-mini">★</span>}
                      <span>{min} min</span>
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="mono-sidebar-tools">
          <button
            type="button"
            className={`mono-tb-btn icon-only ${syncingNonWechat ? 'active' : ''}`}
            title={
              syncingNonWechat
                ? `同步进行中（${syncProgressText || '刷新中…'}），点击查看进度`
                : '刷新博客与 X'
            }
            onClick={onSyncNonWechat}
          >
            <IconRefresh size="sm" className={syncingNonWechat ? 'spin' : ''} />
          </button>
          <button
            type="button"
            className="mono-tb-btn icon-only"
            title="按需同步微信公众号"
            onClick={onOpenWeChatModal}
          >
            <IconMail size="sm" />
          </button>
          <button
            type="button"
            className="mono-tb-btn icon-only"
            title="单篇补录 / 剪藏"
            onClick={() => onOpenManageModal('clip')}
          >
            <IconPlus size="sm" />
          </button>
          <button
            type="button"
            className={`mono-tb-btn icon-only ${aliasMode ? 'active' : ''}`}
            title={aliasMode ? '已开启办公别名（点击恢复真实名）' : '切换办公别名模式'}
            onClick={onToggleAlias}
          >
            <IconShield size="sm" />
          </button>
          <button
            type="button"
            className="mono-tb-btn icon-only"
            title="订阅源管理与设置"
            onClick={() => onOpenManageModal('sources')}
          >
            <IconSettings size="sm" />
          </button>
        </div>

        <div className="mono-sidebar-foot">
          <span className="mono-seg-indicator" title="中文分词引擎状态">
            <span className={`mono-seg-dot ${HAS_INTL_SEGMENTER ? '' : 'fallback'}`} />
            <span>{HAS_INTL_SEGMENTER ? '中文原生分词就绪' : '正则分词降级'}</span>
          </span>
          <span>{enabledCount > 0 ? `${enabledCount} 个插件` : '纯净模式'}</span>
        </div>
      </aside>

      {mobileDrawerOpen && (
        <div
          className="mono-mobile-backdrop"
          onClick={() => setMobileDrawerOpen(false)}
        />
      )}

      {/* Main Reader */}
      <main className="mono-reader-main">
        <header className="mono-topbar" aria-label="阅读工具栏">
          <div className="mono-topbar-left">
            <button
              type="button"
              className="mono-tb-btn mono-mobile-list-btn"
              title="打开目录"
              onClick={() => setMobileDrawerOpen(true)}
            >
              <IconMenu size="sm" />
              <span>目录</span>
            </button>
            <button
              type="button"
              className="mono-tb-btn icon-only mono-desktop-only"
              title="折叠 / 展开目录 ( [ )"
              aria-label="折叠或展开目录"
              onClick={() => setSidebarCollapsed((v) => !v)}
            >
              <SidebarCollapseIcon />
            </button>
            <span className="mono-tb-crumb">
              {cur ? `${curLabel} · ${platformLabel(cur.platform)}` : '—'}
            </span>
          </div>

          <div className="mono-topbar-right">
            <PluginToolbarSlot
              className="plugin-slot"
              buttonClassName="mono-tb-btn"
              dividerClassName="mono-topbar-divider hide-sm"
              appState={appState}
            />

            <button
              type="button"
              className="mono-tb-btn"
              title="排版设置（字号与字体）"
              onClick={(e) => {
                e.stopPropagation();
                onOpenTypography();
              }}
            >
              Aa
            </button>

            {isMonoBuiltin && (
              <button
                type="button"
                className="mono-tb-btn"
                title={
                  activeSkinId === 'mono-dark'
                    ? '一键切换到白底黑字'
                    : '一键切换到黑底白字'
                }
                onClick={() =>
                  onSwitchSkin(activeSkinId === 'mono-dark' ? 'mono-light' : 'mono-dark')
                }
              >
                <ContrastIcon />
                <span className="hide-sm">
                  {activeSkinId === 'mono-dark' ? '白底' : '黑底'}
                </span>
              </button>
            )}

            <SkinSwitcher
              availableSkins={availableSkins}
              activeSkinId={activeSkinId}
              onSwitchSkin={onSwitchSkin}
              onManageSkins={() => onOpenManageModal('appearance')}
              placement="bottom-right"
              triggerClassName="mono-tb-btn"
              triggerTitle="切换皮肤"
            >
              <span className="hide-sm">皮肤</span>
              {!isMonoBuiltin && <ContrastIcon />}
            </SkinSwitcher>

            <button
              type="button"
              className="mono-tb-btn"
              title="扩展插件与皮肤管理"
              onClick={() => onOpenManageModal('plugins')}
            >
              <PluginIcon />
              <span className="hide-sm">扩展</span>
              <span className="mono-tb-badge">{enabledCount}</span>
            </button>

            {cur && (
              <>
                <span className="mono-topbar-divider hide-sm" />
                <button
                  type="button"
                  className={`mono-tb-btn icon-only ${cur.is_starred ? 'starred' : ''}`}
                  title="标星收藏 ( s )"
                  aria-label="标星收藏"
                  onClick={() => onToggleStar(cur)}
                >
                  <IconStar size="sm" />
                </button>
                <button
                  type="button"
                  className={`mono-tb-btn icon-only hide-sm ${cur.is_read ? 'active' : ''}`}
                  title="切换已读 / 未读 ( m )"
                  aria-label="切换已读或未读"
                  onClick={() => onToggleRead(cur)}
                >
                  <IconCheck size="sm" />
                </button>
                <button
                  type="button"
                  className="mono-tb-btn icon-only hide-sm"
                  title="复制纯文本"
                  aria-label="复制纯文本"
                  onClick={() => onCopyText(cur)}
                >
                  <IconCopy size="sm" />
                </button>
                {cur.url && cur.url.startsWith('http') && (
                  <a
                    className="mono-tb-btn icon-only hide-sm"
                    href={cur.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    title="打开原文 ( o )"
                    aria-label="打开原文"
                  >
                    <IconExternal size="sm" />
                  </a>
                )}
              </>
            )}

            <span className="mono-topbar-divider" />

            <button
              type="button"
              className={`mono-tb-btn ${zenMode ? 'active' : ''}`}
              title="窗内专注阅读 ( z )"
              onClick={onToggleZen}
            >
              <ZenIcon />
              <span className="hide-sm">专注</span>
            </button>
            <button
              type="button"
              className="mono-tb-btn primary-pill"
              title="系统真全屏沉浸 ( f / F11 )"
              onClick={onToggleFullscreen}
            >
              {isFullscreen ? '退全屏' : '全屏'}
            </button>
            <button
              type="button"
              className="mono-tb-btn icon-only hide-sm"
              title="老板键伪装 ( Esc )"
              aria-label="老板键伪装"
              onClick={onToggleBossKey}
            >
              <IconEyeOff size="sm" />
            </button>
          </div>
        </header>

        <div className="mono-reader-scroll scroll-y" ref={scrollRef} onScroll={handleScroll}>
          {!cur ? (
            <div className="empty-state" style={{ marginTop: 80 }}>
              从左侧目录选择一篇文章开始阅读
            </div>
          ) : (
            <article className="mono-article-wrap">
              <div className="mono-article-kicker">
                <span className="mono-source-name">{curLabel}</span>
                <span className="mono-kicker-dot">·</span>
                <span>{cur.published_at || cur.fetched_at}</span>
                <span className="mono-kicker-dot">·</span>
                <span>{platformLabel(cur.platform)}</span>
              </div>

              <h1 className="mono-title">{cur.title}</h1>

              <div className="mono-article-meta-bar">
                <span>
                  约 {cur.word_count || 0} 字 · 预计阅读 {estMin} 分钟
                </span>
                <div className="mono-active-chips">
                  {activeChips.length > 0 ? (
                    activeChips.map((chip, idx) => (
                      <span key={idx} className="mono-chip">
                        {chip}
                      </span>
                    ))
                  ) : (
                    <span className="mono-chip" style={{ opacity: 0.68 }}>
                      原文纯净阅读
                    </span>
                  )}
                </div>
              </div>

              <ArticleBody article={cur} />

              <footer className="mono-article-foot">
                <div className="mono-nav-row">
                  <button
                    type="button"
                    className="mono-nav-card prev"
                    disabled={!prevArt}
                    onClick={() => prevArt && onSelectArticle(prevArt.id, false)}
                  >
                    <span className="mono-nav-dir">← 上一篇</span>
                    <span className="mono-nav-title">
                      {prevArt ? prevArt.title : '已是第一篇'}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="mono-nav-card next"
                    disabled={!nextArt}
                    onClick={() => nextArt && onSelectArticle(nextArt.id, false)}
                  >
                    <span className="mono-nav-dir">下一篇 →</span>
                    <span className="mono-nav-title">
                      {nextArt ? nextArt.title : '已是最后一篇'}
                    </span>
                  </button>
                </div>

                <div className="mono-shortcut-strip" aria-label="快捷键速查">
                  {shortcutItems.map(([k, lbl]) => (
                    <span key={`${k}-${lbl}`}>
                      <kbd>{k}</kbd>
                      {lbl}
                    </span>
                  ))}
                </div>
              </footer>
            </article>
          )}
        </div>
      </main>
    </section>
  );
};
