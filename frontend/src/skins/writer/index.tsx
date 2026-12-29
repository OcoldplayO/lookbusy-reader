import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArticleBody } from '../../components/ArticleBody';
import {
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconCopy,
  IconExternal,
  IconEyeOff,
  IconLayout,
  IconMail,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSettings,
  IconShield,
  IconStar,
} from '../../components/Icons';
import { SkinSwitcher } from '../../components/SkinSwitcher';
import { PluginToolbarSlot } from '../../plugins/PluginToolbarSlot';
import {
  displaySourceName,
  folderLabel,
  formatShortTime,
  platformLabel,
} from '../../utils/format';
import type { BossKeyProps, SkinDefinition, SkinProps } from '../types';
import './writer.css';

const WriterDocIcon: React.FC = () => (
  <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <rect x="2.5" y="1.5" width="11" height="13" rx="1.6" stroke="#fff" strokeWidth="1.5" />
    <rect x="4.8" y="4" width="6.4" height="2" rx="0.6" fill="#fff" />
    <path d="M4.8 8.3h6.4M4.8 10.6h6.4M4.8 12.6h4.2" stroke="#fff" strokeWidth="1.3" strokeLinecap="round" />
  </svg>
);

const WriterBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <div className="boss-overlay boss-wr-overlay" aria-label="伪装工作文档">
    <div className="boss-wr-titlebar">
      <div className="boss-wr-title-left">
        <span className="wr-logo" aria-hidden="true">
          <WriterDocIcon />
        </span>
        <span>
          <strong>2026 Q4 研发项目复盘与下阶段规划.docx</strong>{' '}
          <span style={{ color: '#7d8694' }}>- 文字工作台</span>
        </span>
      </div>
      <button type="button" className="boss-wr-dismiss" onClick={onDismiss}>
        按 ESC 返回
      </button>
    </div>
    <div className="boss-wr-ribbon">
      <span style={{ color: '#2b6cb0', fontWeight: 600 }}>开始</span>
      <span>插入</span>
      <span>页面</span>
      <span>引用</span>
      <span>审阅</span>
      <span>视图</span>
      <span style={{ marginLeft: 'auto', fontSize: 11, color: '#8a94a3' }}>
        自动保存已开启 · 本地文档
      </span>
    </div>
    <div className="boss-wr-scroll">
      <div className="boss-wr-sheet" contentEditable suppressContentEditableWarning spellCheck={false}>
        <h1>2026 Q4 研发项目复盘与下阶段规划</h1>
        <div className="boss-wr-meta">文档状态：内部审阅草稿 · 最后编辑：今天 · 可直接点击正文输入</div>
        <p>
          <strong>一、本季度核心目标达成情况</strong>
        </p>
        <p>
          1. 完成核心服务稳定性专项治理，线上 P1 级告警较上一季度下降 62%，平均故障恢复时长控制在 8 分钟以内。
        </p>
        <p>
          2. 推进接口规范化重构，统一鉴权中间件与错误码结构，新增接口联调平均耗时缩短约 30%。
        </p>
        <p>
          <strong>二、待跟进风险与改进项</strong>
        </p>
        <p>1. 历史数据归档策略仍需在预发布环境完成全量压测后再切流。</p>
        <p>2. 跨团队需求评审文档模板将在下周例会前完成统一对齐。</p>
        <p>
          <strong>三、下季度优先级排期</strong>
        </p>
        <p>重点投入自动化回归用例补齐与慢查询专项优化，预计 1 月中旬前输出第一版基线报告。</p>
      </div>
    </div>
  </div>
);

type CatFilter = 'all' | 'wechat' | 'x' | 'blog' | 'clip';
type StateFilter = 'all' | 'unread' | 'starred';
type ZoomLevel = 90 | 100 | 110;

const RULER_TICKS = ['0', '4', '8', '12', '16', '20', '24', '28', '32', '36', '40'];

const WriterSkin: React.FC<SkinProps> = ({
  articles,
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
  const [catFilter, setCatFilter] = useState<CatFilter>('all');
  const [stateFilter, setStateFilter] = useState<StateFilter>('all');
  const [outlineOpen, setOutlineOpen] = useState(true);
  const [wideSheet, setWideSheet] = useState(false);
  const [zoom, setZoom] = useState<ZoomLevel>(100);
  const paperScrollRef = useRef<HTMLDivElement | null>(null);

  const unreadTotal = useMemo(() => articles.filter((a) => !a.is_read).length, [articles]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return articles.filter((a) => {
      if (catFilter === 'wechat' && a.platform !== 'wechat') return false;
      if (catFilter === 'blog' && a.platform !== 'blog') return false;
      if (catFilter === 'clip' && a.platform !== 'clip') return false;
      if (
        catFilter === 'x' &&
        a.platform !== 'x' &&
        a.platform !== 'threads' &&
        a.platform !== 'reddit'
      ) {
        return false;
      }

      if (stateFilter === 'unread' && a.is_read) return false;
      if (stateFilter === 'starred' && !a.is_starred) return false;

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
  }, [articles, catFilter, stateFilter, search, sourceMap]);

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
  const curWords = cur?.word_count || 0;
  const totalPages = Math.max(1, Math.ceil(curWords / 900));
  const estMin = Math.max(1, Math.round(curWords / 360));

  useEffect(() => {
    if (paperScrollRef.current) paperScrollRef.current.scrollTop = 0;
  }, [cur?.id]);

  const docFileName = aliasMode
    ? `${curLabel || '项目汇总'}.docx`
    : `${cur?.title || '未命名文档'}.docx`;

  const activeSkinMetaBtn = availableSkins.find((s) => s.id === activeSkinId);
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
      className={`skin-writer ${mobileReading ? 'mobile-reading' : ''} ${zenMode ? 'wf-zen-mode' : ''}`}
      aria-label="文字工作台文档视图"
    >
      {/* 1. Classic Desktop Title Bar */}
      <header className="wr-titlebar">
        <div className="wr-tb-left">
          <span className="wr-logo" aria-hidden="true">
            <WriterDocIcon />
          </span>
          <div className="wr-qa-group wr-hide-mobile">
            <button
              type="button"
              className="wr-qa-btn"
              title="新建单篇剪藏（贴链接自动抓取）"
              aria-label="新建单篇剪藏"
              onClick={() => onOpenManageModal('clip')}
            >
              <IconPlus size="sm" />
            </button>
            <button
              type="button"
              className={`wr-qa-btn ${syncingNonWechat ? 'active' : ''}`}
              title={
                syncingNonWechat
                  ? `同步进行中（${syncProgressText || '刷新中…'}），点击查看进度详情`
                  : '刷新博客与 X'
              }
              aria-label={syncingNonWechat ? '查看同步进度' : '刷新博客与 X'}
              onClick={onSyncNonWechat}
            >
              <IconRefresh size="sm" className={syncingNonWechat ? 'spin' : ''} />
            </button>
          </div>
          <div className="wr-doc-title" title={docFileName}>
            {docFileName} <span className="wr-app-suffix">- 文字工作台</span>
          </div>
        </div>

        <div className="wr-tb-right">
          <button
            type="button"
            className={`wr-tb-chip ${aliasMode ? 'active' : ''}`}
            title={aliasMode ? '当前：办公别名模式（点击切回真实作者名）' : '一键切换真实作者名 / 办公别名'}
            onClick={onToggleAlias}
          >
            <IconShield size="sm" />
            <span className="wr-hide-mobile">{aliasMode ? '已隐身' : '办公别名'}</span>
          </button>

          <SkinSwitcher
            availableSkins={availableSkins}
            activeSkinId={activeSkinId}
            onSwitchSkin={onSwitchSkin}
            onManageSkins={() => onOpenManageModal('appearance')}
            placement="bottom-right"
            triggerClassName="wr-tb-chip"
            triggerTitle="切换皮肤"
          >
            <span className="wr-hide-half">皮肤：</span>
            <span>{activeSkinMetaBtn?.name || '文字工作台'}</span>
            <IconChevronDown size="sm" />
          </SkinSwitcher>

          <button
            type="button"
            className="wr-tb-chip"
            title="老板键（快捷键 ESC）"
            onClick={onToggleBossKey}
          >
            <IconEyeOff size="sm" />
            <span className="wr-hide-half">ESC</span>
          </button>
        </div>
      </header>

      {/* 2. Compact Classic Ribbon Toolbar */}
      <nav className="wr-ribbon" aria-label="功能区">
        <div className="wr-ribbon-tabs">
          <button
            type="button"
            className="wr-rtab file-btn"
            title="新建单篇剪藏 / 万能链接抓取"
            onClick={() => onOpenManageModal('clip')}
          >
            文件
          </button>
          <button type="button" className="wr-rtab active">
            开始
          </button>
          <button
            type="button"
            className="wr-rtab wr-hide-mobile"
            title="切换 A4 页宽 / 宽屏页宽"
            onClick={() => setWideSheet((v) => !v)}
          >
            视图
          </button>
          <button
            type="button"
            className="wr-rtab wr-hide-half"
            title="订阅源管理与办公别名"
            onClick={() => onOpenManageModal('sources')}
          >
            审阅
          </button>
        </div>

        <span className="wr-ribbon-sep wr-hide-mobile" />

        <div className="wr-ribbon-tools">
          <button
            type="button"
            className={`wr-tool-btn ${outlineOpen ? 'active' : ''}`}
            title="显示 / 隐藏左侧导航窗格"
            onClick={() => setOutlineOpen((v) => !v)}
          >
            <IconLayout size="sm" />
            <span className="wr-hide-half">大纲目录</span>
          </button>
          <button
            type="button"
            className={`wr-tool-btn wr-hide-mobile ${wideSheet ? 'active' : ''}`}
            title="切换 A4 纸宽 / 宽屏视图"
            onClick={() => setWideSheet((v) => !v)}
          >
            <span className="wr-hide-half">{wideSheet ? '宽屏页宽' : 'A4 页宽'}</span>
          </button>
          <button
            type="button"
            className="wr-tool-btn"
            title="将当前列表全部标为已读"
            onClick={() => onMarkAllRead(filtered.map((a) => a.id))}
          >
            <IconCheck size="sm" />
            <span className="wr-hide-half">全部已读</span>
          </button>
          <button
            type="button"
            className="wr-tool-btn wr-hide-mobile"
            title="按需同步微信公众号"
            onClick={onOpenWeChatModal}
          >
            <IconMail size="sm" />
            <span className="wr-hide-half">公众号同步</span>
          </button>
          <button
            type="button"
            className="wr-tool-btn wr-hide-half"
            title="订阅源管理与单篇补录"
            onClick={() => onOpenManageModal('sources')}
          >
            <IconSettings size="sm" />
            <span>源管理</span>
          </button>
          <PluginToolbarSlot
            className="plugin-slot"
            buttonClassName="wr-tool-btn"
            appState={appState}
          />
          <button
            type="button"
            className="wr-tool-btn wr-hide-half"
            title="扩展插件管理"
            onClick={() => onOpenManageModal('plugins')}
          >
            <span>扩展</span>
          </button>
          <button
            type="button"
            className={`wr-tool-btn ${zenMode ? 'active' : ''}`}
            title="窗内专注阅读 ( z )"
            onClick={onToggleZen}
          >
            <span>专注</span>
          </button>
          <button
            type="button"
            className="wr-tool-btn wr-hide-mobile"
            title="真全屏沉浸 ( f / F11 )"
            onClick={onToggleFullscreen}
          >
            <span>{isFullscreen ? '退全屏' : '全屏'}</span>
          </button>

          <div className="wr-search-wrap">
            <span className="wr-search-icon">
              <IconSearch size="sm" />
            </span>
            <input
              id="wf-search-input"
              className="wr-search-input"
              type="search"
              placeholder="查找文档内容…"
              autoComplete="off"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
            />
            <span className="wr-search-kbd wr-hide-mobile">/</span>
          </div>
        </div>
      </nav>

      {/* 3. Main Workspace */}
      <div className="wr-workspace">
        <aside
          className={`wr-nav-pane ${outlineOpen ? '' : 'collapsed'}`}
          aria-label="文档大纲导航"
        >
          <div className="wr-nav-hdr">
            <span className="wr-nav-hdr-title">导航窗格 · 目录</span>
            <span className="wr-nav-count">{filtered.length} 篇</span>
          </div>

          <div className="wr-nav-filters">
            <div className="wr-cat-strip">
              {(
                [
                  ['all', '全部'],
                  ['wechat', folderLabel('wechat', aliasMode)],
                  ['x', aliasMode ? '动态' : 'X 动态'],
                  ['blog', aliasMode ? '简报' : '博客'],
                  ['clip', '单篇剪藏'],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`wr-cat-pill ${catFilter === key ? 'active' : ''}`}
                  onClick={() => setCatFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="wr-state-row">
              <div className="wr-state-tabs">
                {(
                  [
                    ['all', '全部'],
                    ['unread', '未读'],
                    ['starred', '已星标'],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    className={`wr-state-tab ${stateFilter === key ? 'active' : ''}`}
                    onClick={() => setStateFilter(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <span>j / k 切换</span>
            </div>
          </div>

          <div className="wr-outline-list scroll-y">
            {filtered.length === 0 ? (
              <div className="empty-state" style={{ padding: '28px 12px', fontSize: 12 }}>
                当前筛选下暂无文档
              </div>
            ) : (
              filtered.map((a) => {
                const src = sourceMap[a.source_id];
                const srcLabel = src ? displaySourceName(src, aliasMode) : a.author || '未知来源';
                const isSelected = cur?.id === a.id && selectedId === a.id ? true : cur?.id === a.id;
                const imgHint = a.image_count > 0 ? ` · ${a.image_count}图` : '';
                return (
                  <button
                    key={a.id}
                    type="button"
                    data-art-id={a.id}
                    className={`wr-outline-item ${isSelected ? 'selected' : ''} ${
                      a.is_read ? '' : 'unread'
                    }`}
                    onClick={() => onSelectArticle(a.id, true)}
                  >
                    <div className="wr-item-top">
                      {!a.is_read && <span className="wr-unread-dot" aria-label="未读" />}
                      <span className="wr-item-title">{a.title}</span>
                      {a.is_starred && (
                        <span className="wr-item-star" title="已星标">
                          ★
                        </span>
                      )}
                    </div>
                    <div className="wr-item-meta">
                      <span className="wr-item-src">
                        <span className={`wr-mini-tag ${a.platform === 'clip' ? 'clip' : ''}`}>
                          {platformLabel(a.platform)}
                        </span>
                        <span>{srcLabel}</span>
                      </span>
                      <span>
                        {formatShortTime(a.published_at || a.fetched_at)}
                        {imgHint}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* Center-Right A4 Paper Canvas */}
        <main className="wr-editor-col">
          <div className="wr-ruler" aria-hidden="true">
            <div className={`wr-ruler-track ${wideSheet ? 'wide' : ''}`}>
              <div className="wr-ruler-margins" />
              {RULER_TICKS.map((t) => (
                <span key={t}>{t}</span>
              ))}
            </div>
          </div>

          <div
            className="wr-paper-scroll scroll-y"
            ref={paperScrollRef}
            onScroll={(e) => {
              const el = e.currentTarget;
              const max = el.scrollHeight - el.clientHeight;
              onReaderScrollProgress(max > 0 ? Math.min(100, Math.max(0, (el.scrollTop / max) * 100)) : 100);
            }}
          >
            <article className={`wr-a4-sheet zoom-${zoom} ${wideSheet ? 'wide' : ''}`}>
              <button
                type="button"
                className="wr-mobile-back"
                onClick={() => onMobileReadingChange(false)}
              >
                <IconChevronLeft size="sm" />
                返回目录
              </button>

              {!cur ? (
                <div className="empty-state">请从左侧导航窗格选择一篇文档开始阅读</div>
              ) : (
                <>
                  <header className="wr-doc-header">
                    <div className="wr-doc-kicker">
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span className={`wr-doc-badge ${cur.platform === 'clip' ? 'clip' : ''}`}>
                          {platformLabel(cur.platform)}
                        </span>
                        <span style={{ fontWeight: 500, color: '#3e4756' }}>{curLabel}</span>
                        <span>· {formatShortTime(cur.published_at || cur.fetched_at)}</span>
                      </div>
                      <span>
                        约 {curWords} 字 · 预计 {estMin} 分钟
                      </span>
                    </div>
                    <h1 className="wr-doc-h1">{cur.title}</h1>
                    <div className="wr-doc-actions">
                      <button
                        type="button"
                        className={`wr-act-btn ${cur.is_starred ? 'starred' : ''}`}
                        onClick={() => onToggleStar(cur)}
                      >
                        <IconStar size="sm" />
                        {cur.is_starred ? '已收藏' : '收藏'}
                      </button>
                      <button
                        type="button"
                        className="wr-act-btn"
                        onClick={() => onToggleRead(cur)}
                      >
                        <IconCheck size="sm" />
                        {cur.is_read ? '标为未读' : '标为已读'}
                      </button>
                      <button
                        type="button"
                        className="wr-act-btn"
                        onClick={() => onCopyText(cur)}
                      >
                        <IconCopy size="sm" />
                        复制纯文
                      </button>
                      {cur.url && cur.url.startsWith('http') && (
                        <a
                          className="wr-act-btn"
                          href={cur.url}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          <IconExternal size="sm" />
                          查看原文
                        </a>
                      )}
                    </div>
                  </header>

                  <ArticleBody article={cur} />
                </>
              )}
            </article>
          </div>
        </main>
      </div>

      {/* 4. Bottom Status Bar */}
      <footer className="wr-statusbar">
        <div className="wr-sb-left">
          <span>
            第 1 页 / 共 {totalPages} 页
          </span>
          <span>正文 {curWords} 字</span>
          <span className="wr-hide-mobile">未读 {unreadTotal} 篇</span>
          <span className="wr-sb-sync wr-hide-half">
            博客/X {rssSyncText} · 公众号 {wxSyncText}
          </span>
        </div>
        <div className="wr-sb-right">
          <span className="wr-hide-mobile">阅读视图</span>
          <div className="wr-zoom-sel" aria-label="缩放比例">
            {([90, 100, 110] as const).map((level) => (
              <button
                key={level}
                type="button"
                className={`wr-zoom-btn ${zoom === level ? 'active' : ''}`}
                onClick={() => setZoom(level)}
              >
                {level}%
              </button>
            ))}
          </div>
        </div>
      </footer>
    </section>
  );
};

const writerSkin: SkinDefinition = {
  meta: {
    id: 'writer',
    name: '文字工作台',
    shortLabel: '文档',
    description: 'A4 文档画布 · 复盘文档老板键',
    order: 3,
    colorScheme: 'light',
    source: 'builtin',
    badge: { bg: '#c84b31', fg: '#ffffff', label: '文' },
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey
      ? '2026 Q4 研发项目复盘与下阶段规划.docx - 文字工作台'
      : unread > 0
        ? `文档工作台 (${unread}) - 文字`
        : '文档工作台 - 文字',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#c84b31"/><rect x="8" y="6" width="16" height="20" rx="2" fill="none" stroke="#fff" stroke-width="2"/><rect x="11" y="9.5" width="10" height="3.2" rx="0.8" fill="#fff"/><path d="M11 16h10M11 19.5h10M11 22.8h6.5" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/></svg>',
  Component: WriterSkin,
  BossKeyComponent: WriterBossKey,
};

export default writerSkin;
