import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, apiUrl } from './api';
import { CloseConfirmModal } from './components/CloseConfirmModal';
import { ManageModal } from './components/ManageModal';
import { SyncProgressModal } from './components/SyncProgressModal';
import { TypographyPopover } from './components/TypographyPopover';
import { WeChatSyncModal } from './components/WeChatSyncModal';
import { ZenHud } from './components/ZenHud';
import {
  executeCloseAction,
  isDesktopApp,
  isWindowFullscreen,
  openExternalUrl,
  setWindowFullscreen,
  subscribeDesktopEvents,
  syncCloseBehavior,
  syncDesktopAppearance,
} from './desktop';
import { useKeyboardNav } from './hooks/useKeyboardNav';
import { PluginProvider, usePlugins } from './plugins/PluginContext';
import { PluginPopover } from './plugins/PluginPopover';
import type { CustomSkinRecord } from './plugins/types';
import {
  SKINS,
  customSkinToMeta,
  normalizeSkinId,
  resolveSkinDefinition,
} from './skins';
import type { ManageTab, ReaderTypography } from './skins/types';
import type {
  Article,
  CloseBehavior,
  Settings,
  SkinOverride,
  Source,
  SyncTaskStatus,
} from './types';
import { formatRelativeSync } from './utils/format';

function parseSkinOverrides(raw?: string): Record<string, SkinOverride> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return parsed as Record<string, SkinOverride>;
  } catch {
    return {};
  }
}

function normalizeFontSize(raw?: string): ReaderTypography['fontSize'] {
  if (raw === '15.5' || raw === '19') return raw;
  return '17';
}

function normalizeFontFamily(raw?: string): ReaderTypography['fontFamily'] {
  return raw === 'serif' ? 'serif' : 'sans';
}

interface KeyboardBridgeProps {
  bossKey: boolean;
  modalOpen: boolean;
  onEscape: () => void;
  onSearch: () => void;
  onStep: (dir: 1 | -1) => void;
  onToggleStar: () => void;
  onToggleRead: () => void;
  onOpenOrigin: () => void;
  onToggleZen: () => void;
  onToggleFullscreen: () => void;
  onToggleSidebar: () => void;
}

const KeyboardBridge: React.FC<KeyboardBridgeProps> = (props) => {
  const { shortcuts } = usePlugins();
  useKeyboardNav({
    ...props,
    pluginShortcuts: shortcuts,
  });
  return null;
};

export const App: React.FC = () => {
  const [articles, setArticles] = useState<Article[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [customSkins, setCustomSkins] = useState<CustomSkinRecord[]>([]);
  const [customSkinCatalog, setCustomSkinCatalog] = useState<CustomSkinRecord[]>([]);
  const [settings, setSettings] = useState<Settings>({
    active_skin: normalizeSkinId(localStorage.getItem('wf_skin') || 'mail'),
    alias_mode: localStorage.getItem('wf_alias') || 'false',
    auto_sync_on_startup: 'false',
    sync_max_items: '10',
    sync_max_age_days: '30',
    sync_blog_fulltext_mode: 'smart',
    auto_sync_interval_min: '0',
    reader_font_size: '17',
    reader_font_family: 'sans',
    skin_overrides: '{}',
    sync_desktop_shortcut: 'true',
    desktop_shortcut_name: '办公助手',
    close_behavior: 'ask',
    last_non_wechat_sync: '',
    last_wechat_sync: '',
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [bossKey, setBossKey] = useState(false);
  const [zenMode, setZenMode] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [typoOpen, setTypoOpen] = useState(false);
  const [scrollPercent, setScrollPercent] = useState(0);
  const [closeConfirmOpen, setCloseConfirmOpen] = useState(false);
  const [mobileReading, setMobileReading] = useState(false);
  const [syncTask, setSyncTask] = useState<SyncTaskStatus | null>(null);
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [wechatModalOpen, setWechatModalOpen] = useState(false);
  const [manageModal, setManageModal] = useState<{
    open: boolean;
    tab: ManageTab;
  }>({
    open: false,
    tab: 'sources',
  });
  const [toastMsg, setToastMsg] = useState('');
  const [dataLoaded, setDataLoaded] = useState(false);

  const toastTimer = useRef<number | null>(null);
  const visibleIdsRef = useRef<string[]>([]);
  const syncModalOpenRef = useRef(false);
  const lastAddedSeenRef = useRef(0);
  const startupSyncedRef = useRef(false);
  const wasRunningRef = useRef(false);
  const sourcesRef = useRef<Source[]>([]);
  const syncRunningRef = useRef(false);
  const wasZenBeforeFsRef = useRef(false);
  const toggleSidebarRef = useRef<(() => void) | null>(null);

  const syncingNonWechat = Boolean(syncTask?.running);

  useEffect(() => {
    syncModalOpenRef.current = syncModalOpen;
  }, [syncModalOpen]);

  useEffect(() => {
    sourcesRef.current = sources;
  }, [sources]);

  useEffect(() => {
    syncRunningRef.current = Boolean(syncTask?.running);
  }, [syncTask?.running]);

  const showToast = useCallback((msg: string, durationMs = 2400) => {
    setToastMsg(msg);
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToastMsg(''), durationMs);
  }, []);

  const reloadCustomSkins = useCallback(async () => {
    try {
      const data = await api.listCustomSkins();
      setCustomSkins(data.installed || []);
      setCustomSkinCatalog(data.catalog || []);
    } catch {
      // Keep running with built-in skins if endpoint unavailable
    }
  }, []);

  const loadData = useCallback(async (keepSelected = true) => {
    const [boot, arts] = await Promise.all([api.bootstrap(), api.listArticles({ limit: 400 })]);
    const canonicalSkin = normalizeSkinId(boot.settings.active_skin || 'mail');
    setSources(boot.sources);
    setSettings({ ...boot.settings, active_skin: canonicalSkin });
    setArticles(arts.items);
    localStorage.setItem('wf_skin', canonicalSkin);
    localStorage.setItem('wf_alias', boot.settings.alias_mode || 'false');
    setSelectedId((prev) => {
      if (keepSelected && prev && arts.items.some((a) => a.id === prev)) return prev;
      return arts.items[0]?.id || null;
    });
  }, []);

  useEffect(() => {
    Promise.all([loadData(false), reloadCustomSkins()])
      .then(() => setDataLoaded(true))
      .catch((err) => {
        showToast(`加载数据失败: ${err instanceof Error ? err.message : String(err)}`);
      });
    api
      .getSyncStatus()
      .then((st) => {
        if (st?.running) {
          wasRunningRef.current = true;
          lastAddedSeenRef.current = st.added_total || 0;
          setSyncTask(st);
        }
      })
      .catch(() => {});
  }, [loadData, reloadCustomSkins, showToast]);

  const activeSkin = useMemo(
    () => resolveSkinDefinition(settings.active_skin || 'mail', customSkins),
    [settings.active_skin, customSkins],
  );

  const availableSkins = useMemo(
    () => [
      ...SKINS.map((s) => s.meta),
      ...customSkins.filter((c) => c.installed).map(customSkinToMeta),
    ],
    [customSkins],
  );

  const skinOverrides = useMemo(
    () => parseSkinOverrides(settings.skin_overrides),
    [settings.skin_overrides],
  );
  const aliasMode = settings.alias_mode === 'true';

  const readerTypography = useMemo<ReaderTypography>(
    () => ({
      fontSize: normalizeFontSize(settings.reader_font_size),
      fontFamily: normalizeFontFamily(settings.reader_font_family),
    }),
    [settings.reader_font_size, settings.reader_font_family],
  );

  // Sync global typography CSS variables
  useEffect(() => {
    const root = document.documentElement;
    root.style.setProperty('--reader-size', `${readerTypography.fontSize}px`);
    root.style.setProperty(
      '--reader-font',
      readerTypography.fontFamily === 'serif' ? 'var(--font-serif)' : 'var(--font-sans)',
    );
  }, [readerTypography]);

  // Apply colorScheme + activeSkin attributes and runtime custom skin pack CSS
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.colorScheme = activeSkin.meta.colorScheme;
    root.dataset.activeSkin = activeSkin.meta.id;

    const prevStyle = document.getElementById('lb-custom-skin-vars');
    const prevLink = document.getElementById('lb-custom-skin-css');
    if (prevStyle) prevStyle.remove();
    if (prevLink) prevLink.remove();

    const customRec = customSkins.find(
      (c) => c.installed && c.id === activeSkin.meta.id,
    );
    if (!customRec) return;

    if (customRec.cssVars && Object.keys(customRec.cssVars).length > 0) {
      const decls = Object.entries(customRec.cssVars)
        .filter(([k]) => /^--[a-zA-Z0-9_-]+$/.test(k))
        .map(([k, v]) => `  ${k}: ${v};`)
        .join('\n');
      const styleEl = document.createElement('style');
      styleEl.id = 'lb-custom-skin-vars';
      styleEl.textContent = `:root, .skin-mono, [data-active-skin="${customRec.id}"] {\n${decls}\n}`;
      document.head.appendChild(styleEl);
    }

    if (customRec.hasThemeCss) {
      const linkEl = document.createElement('link');
      linkEl.id = 'lb-custom-skin-css';
      linkEl.rel = 'stylesheet';
      linkEl.href = apiUrl(
        `/api/skins/custom/${encodeURIComponent(customRec.id)}/assets/theme.css?v=${Date.now()}`,
      );
      document.head.appendChild(linkEl);
    }
  }, [activeSkin.meta.id, activeSkin.meta.colorScheme, customSkins]);

  // Keep fullscreen state synced with browser fullscreen events (web mode)
  useEffect(() => {
    if (isDesktopApp()) {
      isWindowFullscreen().then(setIsFullscreen).catch(() => {});
      return;
    }
    const onFsChange = () => {
      const active = Boolean(document.fullscreenElement);
      setIsFullscreen(active);
      setZenMode(active ? true : wasZenBeforeFsRef.current);
    };
    document.addEventListener('fullscreenchange', onFsChange);
    return () => document.removeEventListener('fullscreenchange', onFsChange);
  }, []);

  const handleToggleZen = useCallback(() => {
    setTypoOpen(false);
    setZenMode((prev) => {
      const next = !prev;
      showToast(
        next ? '进入窗内专注模式（鼠标移至顶部唤出控制条，按 z 退出）' : '已退出窗内专注模式',
        2400,
      );
      return next;
    });
  }, [showToast]);

  const handleToggleFullscreen = useCallback(async () => {
    setTypoOpen(false);
    const targetNext = !isFullscreen;
    if (targetNext) {
      wasZenBeforeFsRef.current = zenMode;
      setZenMode(true);
    }
    try {
      const result = await setWindowFullscreen(targetNext);
      setIsFullscreen(result);
      if (!result) {
        setZenMode(wasZenBeforeFsRef.current);
      } else if (isDesktopApp()) {
        showToast('已进入真全屏沉浸模式（按 f 或 F11 退出，Esc 留给老板键）', 2600);
      }
    } catch {
      if (targetNext) {
        showToast('当前环境限制系统全屏，已自动切换为窗内专注模式', 2600);
      }
    }
  }, [isFullscreen, zenMode, showToast]);

  const handleTypographyChange = useCallback(
    (next: ReaderTypography) => {
      setSettings((prev) => ({
        ...prev,
        reader_font_size: next.fontSize,
        reader_font_family: next.fontFamily,
      }));
      api
        .patchSettings({
          reader_font_size: next.fontSize,
          reader_font_family: next.fontFamily,
        })
        .catch(() => {});
    },
    [],
  );

  const sourceMap = useMemo(() => {
    const m: Record<string, Source> = {};
    sources.forEach((s) => {
      m[s.id] = s;
    });
    return m;
  }, [sources]);

  const selectedArticle = useMemo(
    () => articles.find((a) => a.id === selectedId) || null,
    [articles, selectedId],
  );

  const unreadCount = useMemo(() => articles.filter((a) => !a.is_read).length, [articles]);

  // Dynamic tab title, favicon & native desktop appearance sync
  useEffect(() => {
    const ov = skinOverrides[activeSkin.meta.id];
    const customBossTitle = ov?.boss_title?.trim() || '';
    const customAppTitle = ov?.app_title?.trim() || '';
    let resolvedTitle: string;
    if (bossKey && customBossTitle) {
      resolvedTitle = customBossTitle;
    } else if (!bossKey && customAppTitle) {
      resolvedTitle = unreadCount > 0 ? `(${unreadCount}) ${customAppTitle}` : customAppTitle;
    } else {
      resolvedTitle = activeSkin.getDocumentTitle(unreadCount, bossKey);
    }
    document.title = resolvedTitle;

    const favEl = document.getElementById('wf-favicon') as HTMLLinkElement | null;
    if (favEl) {
      const customIconPath = ov?.icon_path?.trim() || '';
      if (customIconPath) {
        favEl.href = apiUrl(
          `/api/appearance/icon/${encodeURIComponent(activeSkin.meta.id)}?v=${encodeURIComponent(customIconPath)}`,
        );
      } else {
        favEl.href = 'data:image/svg+xml,' + encodeURIComponent(activeSkin.getFaviconSvg());
      }
    }

    if (isDesktopApp()) {
      const tooltipBase =
        (settings.desktop_shortcut_name || '').trim() || activeSkin.meta.shortLabel;
      void syncDesktopAppearance({
        skinId: activeSkin.meta.id,
        title: resolvedTitle,
        tooltip: unreadCount > 0 ? `${tooltipBase} (${unreadCount})` : tooltipBase,
        customIconPath: ov?.icon_path?.trim() || '',
        syncDesktopShortcut: settings.sync_desktop_shortcut !== 'false',
        desktopShortcutName: settings.desktop_shortcut_name || '办公助手',
      });
    }
  }, [
    activeSkin,
    skinOverrides,
    unreadCount,
    bossKey,
    settings.sync_desktop_shortcut,
    settings.desktop_shortcut_name,
  ]);

  // Keep Rust close-button preference aligned with persisted settings
  useEffect(() => {
    if (!isDesktopApp()) return;
    const raw = (settings.close_behavior || 'ask').toLowerCase();
    const behavior: CloseBehavior = raw === 'tray' || raw === 'exit' ? raw : 'ask';
    void syncCloseBehavior(behavior);
  }, [settings.close_behavior]);

  // Route external target="_blank" links to the system default browser in desktop mode
  useEffect(() => {
    if (!isDesktopApp()) return;
    const onDocClick = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      const anchor = target?.closest('a[href]') as HTMLAnchorElement | null;
      if (!anchor) return;
      if (anchor.hasAttribute('download')) return;
      const href = anchor.getAttribute('href') || '';
      if (!/^https?:\/\//i.test(href)) return;
      if (href.includes('/api/opml')) return;
      if (anchor.target === '_blank' || event.ctrlKey || event.metaKey) {
        event.preventDefault();
        openExternalUrl(href).catch((err) => {
          showToast(`打开外链失败: ${err instanceof Error ? err.message : String(err)}`);
        });
      }
    };
    document.addEventListener('click', onDocClick, true);
    return () => document.removeEventListener('click', onDocClick, true);
  }, [showToast]);

  const handleSelectArticle = useCallback(
    (id: string, openMobileReader = false) => {
      setSelectedId(id);
      if (openMobileReader) setMobileReading(true);
      const target = articles.find((a) => a.id === id);
      if (target && !target.is_read) {
        setArticles((prev) => prev.map((a) => (a.id === id ? { ...a, is_read: true } : a)));
        api.patchArticle(id, { is_read: true }).catch(() => {
          setArticles((prev) => prev.map((a) => (a.id === id ? { ...a, is_read: false } : a)));
        });
      }
      requestAnimationFrame(() => {
        const el = document.querySelector(`[data-art-id="${CSS.escape(id)}"]`);
        el?.scrollIntoView({ block: 'nearest' });
      });
    },
    [articles],
  );

  const handleToggleStar = useCallback(
    (article: Article) => {
      const next = !article.is_starred;
      setArticles((prev) =>
        prev.map((a) => (a.id === article.id ? { ...a, is_starred: next } : a)),
      );
      api
        .patchArticle(article.id, { is_starred: next })
        .then(() => showToast(next ? '已标星收藏' : '已取消标记'))
        .catch(() => {
          setArticles((prev) =>
            prev.map((a) => (a.id === article.id ? { ...a, is_starred: !next } : a)),
          );
        });
    },
    [showToast],
  );

  const handleToggleRead = useCallback(
    (article: Article) => {
      const next = !article.is_read;
      setArticles((prev) => prev.map((a) => (a.id === article.id ? { ...a, is_read: next } : a)));
      api
        .patchArticle(article.id, { is_read: next })
        .then(() => showToast(next ? '已标为已读' : '已标为未读'))
        .catch(() => {
          setArticles((prev) =>
            prev.map((a) => (a.id === article.id ? { ...a, is_read: !next } : a)),
          );
        });
    },
    [showToast],
  );

  const handleCopyText = useCallback(
    (article: Article) => {
      const plain = `${article.title}\n\n${article.content_text}`;
      if (navigator.clipboard?.writeText) {
        navigator.clipboard
          .writeText(plain)
          .then(() => showToast('已复制纯文本到剪贴板'))
          .catch(() => showToast('复制失败，请检查浏览器剪贴板权限'));
      } else {
        showToast('当前环境不支持剪贴板 API');
      }
    },
    [showToast],
  );

  const handleMarkAllRead = useCallback(
    (ids: string[]) => {
      if (!ids.length) return;
      const idSet = new Set(ids);
      setArticles((prev) => prev.map((a) => (idSet.has(a.id) ? { ...a, is_read: true } : a)));
      api
        .markAllRead({ ids })
        .then((res) => showToast(`已将 ${res.updated} 篇标为已读`))
        .catch((err) => showToast(`操作失败: ${err instanceof Error ? err.message : String(err)}`));
    },
    [showToast],
  );

  const startNonWechatSync = useCallback(
    async (opts?: { scope?: string; sourceIds?: string[]; openModal?: boolean }) => {
      const openModal = opts?.openModal !== false;
      const scope = opts?.scope || 'non_wechat';
      const sourceIds = opts?.sourceIds;

      if (syncRunningRef.current) {
        if (openModal) setSyncModalOpen(true);
        return;
      }

      try {
        const res = await api.startSync(scope, sourceIds);
        if (res.busy) {
          setSyncTask(res);
          if (openModal) setSyncModalOpen(true);
          else showToast(res.error || '正在同步中');
          return;
        }
        if (res.ok === false && !res.running) {
          showToast(`刷新失败: ${res.error || '启动同步失败'}`);
          return;
        }
        wasRunningRef.current = Boolean(res.running);
        lastAddedSeenRef.current = res.added_total || 0;
        setSyncTask(res);
        if (openModal) setSyncModalOpen(true);
        if (!res.running) {
          await loadData(true);
        }
      } catch (err) {
        if (openModal) {
          showToast(`刷新失败: ${err instanceof Error ? err.message : String(err)}`);
        }
      }
    },
    [loadData, showToast],
  );

  const handleSyncNonWechat = useCallback(() => {
    if (syncRunningRef.current) {
      setSyncModalOpen(true);
      return;
    }
    void startNonWechatSync({ scope: 'non_wechat', openModal: true });
  }, [startNonWechatSync]);

  const handleCancelSync = useCallback(async () => {
    try {
      const st = await api.cancelSync();
      setSyncTask(st);
    } catch (err) {
      showToast(`取消失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  }, [showToast]);

  const handleRetryFailedSources = useCallback(
    (failedIds: string[]) => {
      if (!failedIds.length) return;
      void startNonWechatSync({
        scope: 'non_wechat',
        sourceIds: failedIds,
        openModal: true,
      });
    },
    [startNonWechatSync],
  );

  const handleRefreshSingleSource = useCallback(
    (src: Source) => {
      setManageModal((prev) => ({ ...prev, open: false }));
      void startNonWechatSync({ scope: `source:${src.id}`, openModal: true });
    },
    [startNonWechatSync],
  );

  // Poll backend task progress while sync is running
  useEffect(() => {
    if (!syncTask?.running) return;
    let active = true;
    const timer = window.setInterval(async () => {
      try {
        const st = await api.getSyncStatus();
        if (!active) return;
        setSyncTask(st);

        if ((st.added_total || 0) > lastAddedSeenRef.current) {
          lastAddedSeenRef.current = st.added_total || 0;
          loadData(true).catch(() => {});
        }

        if (!st.running && wasRunningRef.current) {
          wasRunningRef.current = false;
          await loadData(true).catch(() => {});
          if (!syncModalOpenRef.current) {
            const okTotal = (st.ok_count || 0) + (st.skipped_count || 0);
            if (st.status === 'cancelled') {
              showToast(
                `同步已取消：已完成 ${okTotal}/${st.total}，新增 ${st.added_total} 条`,
                4200,
              );
            } else if (st.failed_count > 0) {
              showToast(
                `同步完成：${okTotal}/${st.total} 成功，${st.failed_count} 个失败，新增 ${st.added_total} 条`,
                4200,
              );
            } else {
              showToast(
                `同步完成：${okTotal}/${st.total} 成功，新增 ${st.added_total} 条`,
                4200,
              );
            }
          }
        }
      } catch {
        // Ignore transient poll errors while backend completes
      }
    }, 350);

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [syncTask?.running, loadData, showToast]);

  // One-shot quiet auto-sync on startup (strictly non-WeChat only)
  useEffect(() => {
    if (!dataLoaded || startupSyncedRef.current) return;
    startupSyncedRef.current = true;
    if (settings.auto_sync_on_startup !== 'true') return;
    const hasNonWechat = sourcesRef.current.some(
      (s) => s.enabled && s.platform !== 'wechat' && s.platform !== 'clip',
    );
    if (!hasNonWechat) return;
    const timer = window.setTimeout(() => {
      if (!syncRunningRef.current) {
        void startNonWechatSync({ scope: 'non_wechat', openModal: false });
      }
    }, 800);
    return () => window.clearTimeout(timer);
  }, [dataLoaded, settings.auto_sync_on_startup, startNonWechatSync]);

  // Periodic quiet auto-sync timer (strictly non-WeChat only; never polls WeChat)
  useEffect(() => {
    const intervalMin = Number(settings.auto_sync_interval_min || '0');
    if (!Number.isFinite(intervalMin) || intervalMin < 5) return;
    const timer = window.setInterval(() => {
      if (syncRunningRef.current) return;
      const hasNonWechat = sourcesRef.current.some(
        (s) => s.enabled && s.platform !== 'wechat' && s.platform !== 'clip',
      );
      if (!hasNonWechat) return;
      void startNonWechatSync({ scope: 'non_wechat', openModal: false });
    }, intervalMin * 60 * 1000);
    return () => window.clearInterval(timer);
  }, [settings.auto_sync_interval_min, startNonWechatSync]);

  const handleToggleAlias = useCallback(() => {
    const nextVal = aliasMode ? 'false' : 'true';
    setSettings((prev) => ({ ...prev, alias_mode: nextVal }));
    localStorage.setItem('wf_alias', nextVal);
    api.patchSettings({ alias_mode: nextVal }).catch(() => {});
    showToast(nextVal === 'true' ? '已切换为办公别名模式' : '已恢复显示真实作者名');
  }, [aliasMode, showToast]);

  const handleSwitchSkin = useCallback(
    (skinId: string) => {
      const target = resolveSkinDefinition(skinId, customSkins);
      setSettings((prev) => ({ ...prev, active_skin: target.meta.id }));
      localStorage.setItem('wf_skin', target.meta.id);
      setMobileReading(false);
      api.patchSettings({ active_skin: target.meta.id }).catch(() => {});
      showToast(`已切换：${target.meta.name}`);
    },
    [customSkins, showToast],
  );

  const handleStep = useCallback(
    (dir: 1 | -1) => {
      const ids = visibleIdsRef.current;
      if (!ids.length) return;
      const idx = selectedId ? ids.indexOf(selectedId) : -1;
      const nextIdx = idx < 0 ? 0 : Math.min(ids.length - 1, Math.max(0, idx + dir));
      handleSelectArticle(ids[nextIdx], false);
    },
    [selectedId, handleSelectArticle],
  );

  const handleVisibleChange = useCallback((ids: string[]) => {
    visibleIdsRef.current = ids;
  }, []);

  // Subscribe to native tray / close-confirmation events in desktop mode
  useEffect(() => {
    if (!isDesktopApp()) return;
    let dispose: (() => void) | undefined;
    subscribeDesktopEvents({
      onCloseRequested: () => setCloseConfirmOpen(true),
      onSwitchSkin: (skinId) => handleSwitchSkin(skinId),
      onToggleBossKey: () => setBossKey((v) => !v),
    }).then((fn) => {
      dispose = fn;
    });
    return () => {
      dispose?.();
    };
  }, [handleSwitchSkin]);

  const handleCloseConfirm = useCallback(
    async (action: 'tray' | 'exit', remember: boolean) => {
      setCloseConfirmOpen(false);
      if (remember) {
        try {
          const updated = await api.patchSettings({ close_behavior: action });
          setSettings({
            ...updated,
            active_skin: normalizeSkinId(updated.active_skin || activeSkin.meta.id),
          });
          await syncCloseBehavior(action);
        } catch (err) {
          showToast(`保存关闭偏好失败: ${err instanceof Error ? err.message : String(err)}`);
        }
      }
      try {
        await executeCloseAction(action);
      } catch (err) {
        showToast(`操作失败: ${err instanceof Error ? err.message : String(err)}`);
      }
    },
    [activeSkin.meta.id, showToast],
  );

  const modalOpen = wechatModalOpen || manageModal.open || closeConfirmOpen || syncModalOpen;

  const pluginAppState = useMemo(
    () => ({
      selectedArticle,
      scrollPercent,
      colorScheme: activeSkin.meta.colorScheme,
      activeSkinId: activeSkin.meta.id,
      modalOpen,
      bossKey,
    }),
    [selectedArticle, scrollPercent, activeSkin.meta.colorScheme, activeSkin.meta.id, modalOpen, bossKey],
  );

  const SkinComponent = activeSkin.Component;
  const BossKeyComponent = activeSkin.BossKeyComponent;
  const wechatCount = useMemo(
    () => sources.filter((s) => s.platform === 'wechat' && s.enabled).length,
    [sources],
  );
  const rssSyncText = formatRelativeSync(settings.last_non_wechat_sync, '待首次刷新');
  const wxSyncText = formatRelativeSync(settings.last_wechat_sync, '尚未手动同步');
  const syncProgressText = syncTask?.running
    ? syncTask.total > 0
      ? `刷新 ${syncTask.completed}/${syncTask.total}…`
      : '刷新中…'
    : undefined;

  return (
    <PluginProvider
      appState={pluginAppState}
      onToast={showToast}
      onOpenPluginsManager={() => {
        setTypoOpen(false);
        setManageModal({ open: true, tab: 'plugins' });
      }}
    >
      <KeyboardBridge
        bossKey={bossKey}
        modalOpen={modalOpen}
        onEscape={() => {
          if (closeConfirmOpen) {
            setCloseConfirmOpen(false);
            return;
          }
          if (syncModalOpen) {
            setSyncModalOpen(false);
            return;
          }
          if (wechatModalOpen) {
            setWechatModalOpen(false);
            return;
          }
          if (manageModal.open) {
            setManageModal((prev) => ({ ...prev, open: false }));
            return;
          }
          if (typoOpen) {
            setTypoOpen(false);
            return;
          }
          setBossKey((v) => !v);
        }}
        onSearch={() => {
          if (zenMode) setZenMode(false);
          const el = document.getElementById('wf-search-input') as HTMLInputElement | null;
          el?.focus();
        }}
        onStep={handleStep}
        onToggleStar={() => {
          if (selectedArticle) handleToggleStar(selectedArticle);
        }}
        onToggleRead={() => {
          if (selectedArticle) handleToggleRead(selectedArticle);
        }}
        onOpenOrigin={() => {
          if (selectedArticle?.url?.startsWith('http')) {
            openExternalUrl(selectedArticle.url).catch((err) => {
              showToast(`打开外链失败: ${err instanceof Error ? err.message : String(err)}`);
            });
          }
        }}
        onToggleZen={handleToggleZen}
        onToggleFullscreen={() => {
          void handleToggleFullscreen();
        }}
        onToggleSidebar={() => {
          toggleSidebarRef.current?.();
        }}
      />

      <div className="wf-shell">
        <SkinComponent
          articles={articles}
          sources={sources}
          sourceMap={sourceMap}
          selectedArticle={selectedArticle}
          selectedId={selectedId}
          search={search}
          aliasMode={aliasMode}
          syncingNonWechat={syncingNonWechat}
          syncProgressText={syncProgressText}
          rssSyncText={rssSyncText}
          wxSyncText={wxSyncText}
          availableSkins={availableSkins}
          activeSkinId={activeSkin.meta.id}
          activeSkinMeta={activeSkin.meta}
          mobileReading={mobileReading}
          zenMode={zenMode}
          isFullscreen={isFullscreen}
          readerTypography={readerTypography}
          modalOpen={modalOpen}
          bossKey={bossKey}
          scrollPercent={scrollPercent}
          onMobileReadingChange={setMobileReading}
          onSelectArticle={handleSelectArticle}
          onToggleStar={handleToggleStar}
          onToggleRead={handleToggleRead}
          onCopyText={handleCopyText}
          onMarkAllRead={handleMarkAllRead}
          onSearchChange={setSearch}
          onSyncNonWechat={handleSyncNonWechat}
          onOpenWeChatModal={() => setWechatModalOpen(true)}
          onOpenManageModal={(tab) => {
            setTypoOpen(false);
            setManageModal({ open: true, tab });
          }}
          onToggleAlias={handleToggleAlias}
          onSwitchSkin={handleSwitchSkin}
          onToggleBossKey={() => setBossKey((v) => !v)}
          onToggleZen={handleToggleZen}
          onToggleFullscreen={() => {
            void handleToggleFullscreen();
          }}
          onOpenTypography={() => setTypoOpen((v) => !v)}
          onReaderScrollProgress={setScrollPercent}
          onVisibleArticlesChange={handleVisibleChange}
          onToggleSidebarRef={toggleSidebarRef}
        />

        <ZenHud
          zenMode={zenMode}
          isFullscreen={isFullscreen}
          appState={pluginAppState}
          onOpenTypography={() => setTypoOpen((v) => !v)}
          onToggleFullscreen={() => {
            void handleToggleFullscreen();
          }}
          onExitZen={() => setZenMode(false)}
          onBeforeOpenPopover={() => setTypoOpen(false)}
        />

        <TypographyPopover
          open={typoOpen}
          typography={readerTypography}
          onChange={handleTypographyChange}
          onClose={() => setTypoOpen(false)}
        />

        <PluginPopover
          onOpenPluginsManager={() => {
            setTypoOpen(false);
            setManageModal({ open: true, tab: 'plugins' });
          }}
        />

        {bossKey && <BossKeyComponent onDismiss={() => setBossKey(false)} />}

        <WeChatSyncModal
          open={wechatModalOpen}
          wechatCount={wechatCount}
          lastSyncText={wxSyncText}
          onClose={() => setWechatModalOpen(false)}
          onSynced={async () => {
            await loadData(true);
          }}
          onToast={showToast}
        />

        <SyncProgressModal
          open={syncModalOpen}
          task={syncTask}
          aliasMode={aliasMode}
          onClose={() => setSyncModalOpen(false)}
          onCancel={handleCancelSync}
          onRetryFailed={handleRetryFailedSources}
        />

        <ManageModal
          open={manageModal.open}
          initialTab={manageModal.tab}
          sources={sources}
          settings={settings}
          activeSkinId={activeSkin.meta.id}
          availableSkins={availableSkins}
          customSkins={customSkins}
          customSkinCatalog={customSkinCatalog}
          syncingNonWechat={syncingNonWechat}
          onRefreshSingleSource={handleRefreshSingleSource}
          onSwitchSkin={handleSwitchSkin}
          onCustomSkinsChanged={reloadCustomSkins}
          onSettingsUpdated={(next) => {
            setSettings({
              ...next,
              active_skin: normalizeSkinId(next.active_skin || activeSkin.meta.id),
            });
          }}
          onClose={() => setManageModal((prev) => ({ ...prev, open: false }))}
          onSourcesChanged={async () => {
            await loadData(true);
          }}
          onClipCreated={(art) => {
            setArticles((prev) => [art, ...prev.filter((x) => x.id !== art.id)]);
            setSelectedId(art.id);
          }}
          onToast={showToast}
        />

        <CloseConfirmModal
          open={closeConfirmOpen}
          onCancel={() => setCloseConfirmOpen(false)}
          onConfirm={handleCloseConfirm}
        />

        <div className={`toast ${toastMsg ? 'show' : ''}`} role="status" aria-live="polite">
          {toastMsg}
        </div>
      </div>
    </PluginProvider>
  );
};

export default App;
