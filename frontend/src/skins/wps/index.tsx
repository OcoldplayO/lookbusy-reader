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
import {
  displaySourceName,
  folderLabel,
  formatShortTime,
  platformLabel,
} from '../../utils/format';
import type { BossKeyProps, SkinDefinition, SkinProps } from '../types';
import './wps.css';

const WpsBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <div className="boss-overlay boss-wps-overlay" aria-label="伪装工作文档">
    <div className="boss-wps-titlebar">
      <div className="boss-wps-title-left">
        <span className="wps-logo" aria-hidden="true">
          W
        </span>
        <span>
          <strong>2026 Q4 研发项目复盘与下阶段规划.docx</strong>{' '}
          <span style={{ color: '#7d8694' }}>- WPS 文字</span>
        </span>
      </div>
      <button type="button" className="boss-wps-dismiss" onClick={onDismiss}>
        按 ESC 返回
      </button>
    </div>
    <div className="boss-wps-ribbon">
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
    <div className="boss-wps-scroll">
      <div className="boss-wps-sheet" contentEditable suppressContentEditableWarning spellCheck={false}>
        <h1>2026 Q4 研发项目复盘与下阶段规划</h1>
        <div className="boss-wps-meta">文档状态：内部审阅草稿 · 最后编辑：今天 · 可直接点击正文输入</div>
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

const WpsSkin: React.FC<SkinProps> = ({
  articles,
  sourceMap,
  selectedArticle,
  selectedId,
  search,
  aliasMode,
  syncingNonWechat,
  rssSyncText,
  wxSyncText,
  availableSkins,
  activeSkinId,
  mobileReading,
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

  const activeSkinMeta = availableSkins.find((s) => s.id === activeSkinId);

  return (
    <section
      className={`skin-wps ${mobileReading ? 'mobile-reading' : ''}`}
      aria-label="WPS 文字文档视图"
    >
      {/* 1. Classic Desktop Title Bar */}
      <header className="wps-titlebar">
        <div className="wps-tb-left">
          <span className="wps-logo" aria-hidden="true">
            W
          </span>
          <div className="wps-qa-group wps-hide-mobile">
            <button
              type="button"
              className="wps-qa-btn"
              title="新建单篇剪藏（贴链接自动抓取）"
              aria-label="新建单篇剪藏"
              onClick={() => onOpenManageModal('clip')}
            >
              <IconPlus size="sm" />
            </button>
            <button
              type="button"
              className="wps-qa-btn"
              title="刷新博客与 X"
              aria-label="刷新博客与 X"
              disabled={syncingNonWechat}
              onClick={onSyncNonWechat}
            >
              <IconRefresh size="sm" className={syncingNonWechat ? 'spin' : ''} />
            </button>
          </div>
          <div className="wps-doc-title" title={docFileName}>
            {docFileName} <span className="wps-app-suffix">- WPS 文字</span>
          </div>
        </div>

        <div className="wps-tb-right">
          <button
            type="button"
            className={`wps-tb-chip ${aliasMode ? 'active' : ''}`}
            title={aliasMode ? '当前：办公别名模式（点击切回真实作者名）' : '一键切换真实作者名 / 办公别名'}
            onClick={onToggleAlias}
          >
            <IconShield size="sm" />
            <span className="wps-hide-mobile">{aliasMode ? '已隐身' : '办公别名'}</span>
          </button>

          <SkinSwitcher
            availableSkins={availableSkins}
            activeSkinId={activeSkinId}
            onSwitchSkin={onSwitchSkin}
            placement="bottom-right"
            triggerClassName="wps-tb-chip"
            triggerTitle="切换伪装皮肤"
          >
            <span className="wps-hide-half">皮肤：</span>
            <span>{activeSkinMeta?.name || 'WPS 文字'}</span>
            <IconChevronDown size="sm" />
          </SkinSwitcher>

          <button
            type="button"
            className="wps-tb-chip"
            title="老板键（快捷键 ESC）"
            onClick={onToggleBossKey}
          >
            <IconEyeOff size="sm" />
            <span className="wps-hide-half">ESC</span>
          </button>
        </div>
      </header>

      {/* 2. Compact Classic Ribbon Toolbar */}
      <nav className="wps-ribbon" aria-label="功能区">
        <div className="wps-ribbon-tabs">
          <button
            type="button"
            className="wps-rtab file-btn"
            title="新建单篇剪藏 / 万能链接抓取"
            onClick={() => onOpenManageModal('clip')}
          >
            文件
          </button>
          <button type="button" className="wps-rtab active">
            开始
          </button>
          <button
            type="button"
            className="wps-rtab wps-hide-mobile"
            title="切换 A4 页宽 / 宽屏页宽"
            onClick={() => setWideSheet((v) => !v)}
          >
            视图
          </button>
          <button
            type="button"
            className="wps-rtab wps-hide-half"
            title="订阅源管理与办公别名"
            onClick={() => onOpenManageModal('sources')}
          >
            审阅
          </button>
        </div>

        <span className="wps-ribbon-sep wps-hide-mobile" />

        <div className="wps-ribbon-tools">
          <button
            type="button"
            className={`wps-tool-btn ${outlineOpen ? 'active' : ''}`}
            title="显示 / 隐藏左侧导航窗格"
            onClick={() => setOutlineOpen((v) => !v)}
          >
            <IconLayout size="sm" />
            <span className="wps-hide-half">大纲目录</span>
          </button>
          <button
            type="button"
            className={`wps-tool-btn wps-hide-mobile ${wideSheet ? 'active' : ''}`}
            title="切换 A4 纸宽 / 宽屏视图"
            onClick={() => setWideSheet((v) => !v)}
          >
            <span className="wps-hide-half">{wideSheet ? '宽屏页宽' : 'A4 页宽'}</span>
          </button>
          <button
            type="button"
            className="wps-tool-btn"
            title="将当前列表全部标为已读"
            onClick={() => onMarkAllRead(filtered.map((a) => a.id))}
          >
            <IconCheck size="sm" />
            <span className="wps-hide-half">全部已读</span>
          </button>
          <button
            type="button"
            className="wps-tool-btn wps-hide-mobile"
            title="按需同步微信公众号"
            onClick={onOpenWeChatModal}
          >
            <IconMail size="sm" />
            <span className="wps-hide-half">公众号同步</span>
          </button>
          <button
            type="button"
            className="wps-tool-btn wps-hide-half"
            title="订阅源管理与单篇补录"
            onClick={() => onOpenManageModal('sources')}
          >
            <IconSettings size="sm" />
            <span>源管理</span>
          </button>

          <div className="wps-search-wrap">
            <span className="wps-search-icon">
              <IconSearch size="sm" />
            </span>
            <input
              id="wf-search-input"
              className="wps-search-input"
              type="search"
              placeholder="查找文档内容…"
              autoComplete="off"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
            />
            <span className="wps-search-kbd wps-hide-mobile">/</span>
          </div>
        </div>
      </nav>

      {/* 3. Main Workspace */}
      <div className="wps-workspace">
        <aside
          className={`wps-nav-pane ${outlineOpen ? '' : 'collapsed'}`}
          aria-label="文档大纲导航"
        >
          <div className="wps-nav-hdr">
            <span className="wps-nav-hdr-title">导航窗格 · 目录</span>
            <span className="wps-nav-count">{filtered.length} 篇</span>
          </div>

          <div className="wps-nav-filters">
            <div className="wps-cat-strip">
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
                  className={`wps-cat-pill ${catFilter === key ? 'active' : ''}`}
                  onClick={() => setCatFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="wps-state-row">
              <div className="wps-state-tabs">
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
                    className={`wps-state-tab ${stateFilter === key ? 'active' : ''}`}
                    onClick={() => setStateFilter(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <span>j / k 切换</span>
            </div>
          </div>

          <div className="wps-outline-list scroll-y">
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
                    className={`wps-outline-item ${isSelected ? 'selected' : ''} ${
                      a.is_read ? '' : 'unread'
                    }`}
                    onClick={() => onSelectArticle(a.id, true)}
                  >
                    <div className="wps-item-top">
                      {!a.is_read && <span className="wps-unread-dot" aria-label="未读" />}
                      <span className="wps-item-title">{a.title}</span>
                      {a.is_starred && (
                        <span className="wps-item-star" title="已星标">
                          ★
                        </span>
                      )}
                    </div>
                    <div className="wps-item-meta">
                      <span className="wps-item-src">
                        <span className={`wps-mini-tag ${a.platform === 'clip' ? 'clip' : ''}`}>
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
        <main className="wps-editor-col">
          <div className="wps-ruler" aria-hidden="true">
            <div className={`wps-ruler-track ${wideSheet ? 'wide' : ''}`}>
              <div className="wps-ruler-margins" />
              {RULER_TICKS.map((t) => (
                <span key={t}>{t}</span>
              ))}
            </div>
          </div>

          <div className="wps-paper-scroll scroll-y" ref={paperScrollRef}>
            <article className={`wps-a4-sheet zoom-${zoom} ${wideSheet ? 'wide' : ''}`}>
              <button
                type="button"
                className="wps-mobile-back"
                onClick={() => onMobileReadingChange(false)}
              >
                <IconChevronLeft size="sm" />
                返回目录
              </button>

              {!cur ? (
                <div className="empty-state">请从左侧导航窗格选择一篇文档开始阅读</div>
              ) : (
                <>
                  <header className="wps-doc-header">
                    <div className="wps-doc-kicker">
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span className={`wps-doc-badge ${cur.platform === 'clip' ? 'clip' : ''}`}>
                          {platformLabel(cur.platform)}
                        </span>
                        <span style={{ fontWeight: 500, color: '#3e4756' }}>{curLabel}</span>
                        <span>· {formatShortTime(cur.published_at || cur.fetched_at)}</span>
                      </div>
                      <span>
                        约 {curWords} 字 · 预计 {estMin} 分钟
                      </span>
                    </div>
                    <h1 className="wps-doc-h1">{cur.title}</h1>
                    <div className="wps-doc-actions">
                      <button
                        type="button"
                        className={`wps-act-btn ${cur.is_starred ? 'starred' : ''}`}
                        onClick={() => onToggleStar(cur)}
                      >
                        <IconStar size="sm" />
                        {cur.is_starred ? '已收藏' : '收藏'}
                      </button>
                      <button
                        type="button"
                        className="wps-act-btn"
                        onClick={() => onToggleRead(cur)}
                      >
                        <IconCheck size="sm" />
                        {cur.is_read ? '标为未读' : '标为已读'}
                      </button>
                      <button
                        type="button"
                        className="wps-act-btn"
                        onClick={() => onCopyText(cur)}
                      >
                        <IconCopy size="sm" />
                        复制纯文
                      </button>
                      {cur.url && cur.url.startsWith('http') && (
                        <a
                          className="wps-act-btn"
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

      {/* 4. Bottom WPS Status Bar */}
      <footer className="wps-statusbar">
        <div className="wps-sb-left">
          <span>
            第 1 页 / 共 {totalPages} 页
          </span>
          <span>正文 {curWords} 字</span>
          <span className="wps-hide-mobile">未读 {unreadTotal} 篇</span>
          <span className="wps-sb-sync wps-hide-half">
            博客/X {rssSyncText} · 公众号 {wxSyncText}
          </span>
        </div>
        <div className="wps-sb-right">
          <span className="wps-hide-mobile">阅读视图</span>
          <div className="wps-zoom-sel" aria-label="缩放比例">
            {([90, 100, 110] as const).map((level) => (
              <button
                key={level}
                type="button"
                className={`wps-zoom-btn ${zoom === level ? 'active' : ''}`}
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

const wpsSkin: SkinDefinition = {
  meta: {
    id: 'wps',
    name: 'WPS 文字',
    shortLabel: 'WPS',
    description: 'A4 文档画布 · 复盘文档老板键',
    order: 3,
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey
      ? '2026 Q4 研发项目复盘与下阶段规划.docx - WPS 文字'
      : unread > 0
        ? `文档工作台 (${unread}) - WPS 文字`
        : '文档工作台 - WPS 文字',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#c84b31"/><text x="16" y="22" font-family="Arial,sans-serif" font-size="18" font-weight="700" text-anchor="middle" fill="#fff">W</text></svg>',
  Component: WpsSkin,
  BossKeyComponent: WpsBossKey,
};

export default wpsSkin;
