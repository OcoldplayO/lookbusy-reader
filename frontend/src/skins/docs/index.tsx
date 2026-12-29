import React, { useEffect, useMemo, useState } from 'react';
import { ArticleBody } from '../../components/ArticleBody';
import { SkinSwitcher } from '../../components/SkinSwitcher';
import { PluginToolbarSlot } from '../../plugins/PluginToolbarSlot';
import {
  IconBook,
  IconChevronLeft,
  IconCopy,
  IconEyeOff,
  IconLayout,
  IconMail,
  IconMessage,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconShield,
  IconStar,
} from '../../components/Icons';
import {
  displaySourceName,
  folderLabel,
  formatShortTime,
  monogram,
  platformLabel,
} from '../../utils/format';
import type { BossKeyProps, SkinDefinition, SkinProps } from '../types';
import './docs.css';

const DocsBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <div className="boss-overlay">
    <div className="boss-fs-bar">
      <span>云文档 / 团队空间 / 周会纪要</span>
      <button type="button" className="boss-fs-hint" onClick={onDismiss}>
        按 ESC 返回
      </button>
    </div>
    <div className="boss-fs-body">
      <div className="boss-fs-sheet">
        <h1 contentEditable suppressContentEditableWarning>
          项目周会纪要
        </h1>
        <div
          style={{
            fontSize: 12,
            color: '#8f959e',
            marginBottom: 20,
            paddingBottom: 12,
            borderBottom: '1px solid #eff0f1',
          }}
        >
          主持人：项目组 · 状态：整理中 · 可直接点击正文编辑
        </div>
        <div className="boss-fs-edit" contentEditable suppressContentEditableWarning>
          <p>
            <strong>一、本周完成事项</strong>
          </p>
          <p>1. 完成核心模块接口联调与异常重试逻辑验证。</p>
          <p>2. 输出第一版性能压测基准报告，等待评审确认。</p>
          <p>
            <strong>二、下周计划</strong>
          </p>
          <p>1. 跟进数据迁移脚本在预发布环境的回归测试。</p>
          <p>2. 收敛遗留的 3 个 UI 细节问题并安排验收。</p>
        </div>
      </div>
    </div>
  </div>
);

const DocsSkin: React.FC<SkinProps> = ({
  articles,
  sources,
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
  onMobileReadingChange,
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
  onReaderScrollProgress,
  onVisibleArticlesChange,
}) => {
  const [nav, setNav] = useState<'feed' | 'kb' | 'starred'>('feed');
  const [tab, setTab] = useState<'all' | 'unread' | 'wechat' | 'x' | 'blog'>('all');
  const [sourceFilter, setSourceFilter] = useState<string>('');

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return articles.filter((a) => {
      if (nav === 'starred' && !a.is_starred) return false;
      if (tab === 'unread' && a.is_read) return false;
      if (tab === 'wechat' && a.platform !== 'wechat') return false;
      if (tab === 'x' && a.platform !== 'x') return false;
      if (tab === 'blog' && a.platform !== 'blog' && a.platform !== 'clip') return false;
      if (nav === 'kb' && sourceFilter && a.source_id !== sourceFilter) return false;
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
  }, [articles, nav, tab, sourceFilter, search, sourceMap]);

  useEffect(() => {
    onVisibleArticlesChange(filtered.map((a) => a.id));
  }, [filtered, onVisibleArticlesChange]);

  const sourcesWithArticles = useMemo(
    () => sources.filter((s) => articles.some((a) => a.source_id === s.id)),
    [sources, articles],
  );

  const cur = selectedArticle || filtered[0] || null;
  const curSrc = cur ? sourceMap[cur.source_id] : undefined;
  const curLabel = cur ? (curSrc ? displaySourceName(curSrc, aliasMode) : cur.author || '未知来源') : '';
  const estMin = cur ? Math.max(1, Math.round((cur.word_count || 0) / 380)) : 1;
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
      className={`skin-docs ${mobileReading ? 'mobile-reading' : ''} ${zenMode ? 'wf-zen-mode' : ''}`}
      aria-label="云端文档视图"
    >
      <aside className="fs-rail" aria-label="主导航">
        <div className="fs-avatar" title="本地工作区">
          WF
        </div>
        <button
          type="button"
          className={`fs-rail-btn ${nav === 'feed' ? 'active' : ''}`}
          title="消息流（按时间）"
          onClick={() => {
            setNav('feed');
            onMobileReadingChange(false);
          }}
        >
          <IconMessage size="lg" />
        </button>
        <button
          type="button"
          className={`fs-rail-btn ${nav === 'kb' ? 'active' : ''}`}
          title="知识库（按源分组）"
          onClick={() => {
            setNav('kb');
            onMobileReadingChange(false);
          }}
        >
          <IconBook size="lg" />
        </button>
        <button
          type="button"
          className={`fs-rail-btn ${nav === 'starred' ? 'active' : ''}`}
          title="收藏夹"
          onClick={() => {
            setNav('starred');
            onMobileReadingChange(false);
          }}
        >
          <IconStar size="lg" />
        </button>

        <div className="fs-rail-spacer" />
        <div className="fs-rail-sep" />

        <button
          type="button"
          className={`fs-rail-btn ${syncingNonWechat ? 'active' : ''}`}
          title={
            syncingNonWechat
              ? `同步进行中（${syncProgressText || '刷新中…'}），点击查看进度详情`
              : '刷新博客与 X'
          }
          onClick={onSyncNonWechat}
        >
          <IconRefresh className={syncingNonWechat ? 'spin' : ''} />
        </button>
        <button
          type="button"
          className="fs-rail-btn"
          title="按需同步微信公众号"
          onClick={onOpenWeChatModal}
        >
          <IconMail />
        </button>
        <button
          type="button"
          className={`fs-rail-btn ${aliasMode ? 'active' : ''}`}
          title="切换真实作者名 / 办公别名"
          onClick={onToggleAlias}
        >
          <IconShield />
        </button>
        <button
          type="button"
          className="fs-rail-btn"
          title="订阅源管理与补录剪藏"
          onClick={() => onOpenManageModal('sources')}
        >
          <IconSettings />
        </button>
        <SkinSwitcher
          availableSkins={availableSkins}
          activeSkinId={activeSkinId}
          onSwitchSkin={onSwitchSkin}
          onManageSkins={() => onOpenManageModal('appearance')}
          placement="right-bottom"
          triggerClassName="fs-rail-btn"
          triggerTitle="切换皮肤"
        >
          <IconLayout />
        </SkinSwitcher>
        <button
          type="button"
          className="fs-rail-btn"
          title="老板键（快捷键 ESC）"
          onClick={onToggleBossKey}
        >
          <IconEyeOff />
        </button>
      </aside>

      <div className="fs-list-pane">
        <div className="fs-list-top">
          <div className="fs-search-row">
            <div className="fs-search-wrap">
              <IconSearch size="sm" />
              <input
                id="wf-search-input"
                className="fs-search"
                type="search"
                placeholder="搜索文档、来源或正文"
                autoComplete="off"
                value={search}
                onChange={(e) => onSearchChange(e.target.value)}
              />
            </div>
            <button
              type="button"
              className="icon-act"
              title="单篇补录 / 剪藏"
              style={{ padding: '0 7px' }}
              onClick={() => onOpenManageModal('clip')}
            >
              <IconPlus size="sm" />
            </button>
          </div>
          <div className="fs-tabs">
            {(
              [
                ['all', '全部'],
                ['unread', '未读'],
                ['wechat', aliasMode ? '周刊' : '公众号'],
                ['x', aliasMode ? '动态' : 'X'],
                ['blog', aliasMode ? '简报' : '博客'],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={`fs-tab ${tab === k ? 'active' : ''}`}
                onClick={() => setTab(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        {nav === 'kb' && (
          <div className="fs-kb-bar">
            <button
              type="button"
              className={`fs-kb-chip ${!sourceFilter ? 'active' : ''}`}
              onClick={() => setSourceFilter('')}
            >
              全部来源
            </button>
            {sourcesWithArticles.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`fs-kb-chip ${sourceFilter === s.id ? 'active' : ''}`}
                onClick={() => setSourceFilter(s.id)}
              >
                {displaySourceName(s, aliasMode)}
              </button>
            ))}
          </div>
        )}

        <div className="fs-list scroll-y">
          {filtered.length === 0 ? (
            <div className="empty-state">
              {articles.length === 0 ? '暂无文档，点击左侧刷新按钮拉取订阅' : '当前视图下没有匹配文档'}
            </div>
          ) : (
            filtered.map((a) => {
              const src = sourceMap[a.source_id];
              const label = src ? displaySourceName(src, aliasMode) : a.author || '未知来源';
              return (
                <div
                  key={a.id}
                  data-art-id={a.id}
                  className={`fs-row ${a.is_read ? '' : 'unread'} ${a.id === selectedId ? 'selected' : ''}`}
                  onClick={() => onSelectArticle(a.id, true)}
                >
                  <div className="fs-monogram">{monogram(label)}</div>
                  <div className="fs-row-main">
                    <div className="fs-row-top">
                      <span className="fs-row-sender">{label}</span>
                      {!a.is_read && <span className="fs-unread-dot" aria-label="未读" />}
                      <span className="fs-row-time">
                        {formatShortTime(a.published_at || a.fetched_at)}
                      </span>
                    </div>
                    <div className="fs-row-title">{a.title}</div>
                    <div className="fs-row-foot">
                      <span className="fs-chip">
                        {aliasMode ? folderLabel(a.platform, true) : platformLabel(a.platform)}
                      </span>
                      <span className="fs-row-snippet">{a.summary}</span>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      <main className="fs-reader-pane">
        <button
          type="button"
          className="fs-mobile-back"
          onClick={() => onMobileReadingChange(false)}
        >
          <IconChevronLeft size="sm" />
          返回文档列表
        </button>

        <div className="fs-doc-bar">
          <div className="fs-breadcrumb">
            <span>{nav === 'starred' ? '收藏夹' : '知识库'}</span>
            {cur && (
              <>
                <span style={{ color: '#c9cdd4' }}>/</span>
                <span>{folderLabel(cur.platform, aliasMode)}</span>
                <span style={{ color: '#c9cdd4' }}>/</span>
                <span className="fs-breadcrumb-cur">{curLabel}</span>
              </>
            )}
          </div>
          <div className="fs-reader-actions">
            <PluginToolbarSlot
              className="plugin-slot"
              buttonClassName="icon-act"
              appState={appState}
            />
            <button
              type="button"
              className="icon-act"
              title="扩展插件管理"
              onClick={() => onOpenManageModal('plugins')}
            >
              <span>扩展</span>
            </button>
            <button
              type="button"
              className={`icon-act ${zenMode ? 'active' : ''}`}
              title="窗内专注阅读 ( z )"
              onClick={onToggleZen}
            >
              <span>专注</span>
            </button>
            <button
              type="button"
              className="icon-act"
              title="真全屏沉浸 ( f / F11 )"
              onClick={onToggleFullscreen}
            >
              <span>{isFullscreen ? '退全屏' : '全屏'}</span>
            </button>
            {cur && (
              <>
                <button
                  type="button"
                  className={`icon-act ${cur.is_starred ? 'starred' : ''}`}
                  title="收藏（S）"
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
                  >
                    原文 ↗
                  </a>
                )}
              </>
            )}
          </div>
        </div>

        <div
          className="fs-doc-scroll scroll-y"
          onScroll={(e) => {
            const el = e.currentTarget;
            const max = el.scrollHeight - el.clientHeight;
            onReaderScrollProgress(max > 0 ? Math.min(100, Math.max(0, (el.scrollTop / max) * 100)) : 100);
          }}
        >
          {!cur ? (
            <div className="empty-state">从左侧选择一篇文档开始阅读</div>
          ) : (
            <article className="fs-doc-sheet">
              <h1 className="fs-doc-title">{cur.title}</h1>
              <div className="fs-doc-meta">
                <span>{curLabel}</span>
                <span>·</span>
                <span>{cur.published_at || cur.fetched_at}</span>
                <span>·</span>
                <span>
                  约 {cur.word_count || 0} 字 · 阅读约 {estMin} 分钟
                </span>
                <span className="fs-doc-tag">
                  {aliasMode ? folderLabel(cur.platform, true) : platformLabel(cur.platform)}
                </span>
              </div>
              <ArticleBody article={cur} />
            </article>
          )}
        </div>
      </main>
    </section>
  );
};

const docsSkin: SkinDefinition = {
  meta: {
    id: 'docs',
    name: '云端文档',
    shortLabel: '云文档',
    description: '极简窄侧栏 + 居中云文档白纸沉浸阅读',
    order: 2,
    colorScheme: 'light',
    source: 'builtin',
    badge: { bg: '#3370ff', fg: '#ffffff', label: '云' },
  },
  getDocumentTitle: (_unread, bossKey) => (bossKey ? '项目周会纪要 - 云端文档' : '云端文档 - 团队空间'),
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#3370ff"/><path d="M9 6h9l5 5v15H9V6z" fill="none" stroke="#fff" stroke-width="2" stroke-linejoin="round"/><path d="M18 6v5h5" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/><path d="M12.5 16h7M12.5 20h7M12.5 23.5h4.5" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/></svg>',
  Component: DocsSkin,
  BossKeyComponent: DocsBossKey,
};

export default docsSkin;
