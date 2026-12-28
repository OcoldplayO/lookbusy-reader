import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, apiUrl } from './api';
import { CloseConfirmModal } from './components/CloseConfirmModal';
import { ManageModal } from './components/ManageModal';
import { WeChatSyncModal } from './components/WeChatSyncModal';
import {
  executeCloseAction,
  isDesktopApp,
  openExternalUrl,
  subscribeDesktopEvents,
  syncCloseBehavior,
  syncDesktopAppearance,
} from './desktop';
import { useKeyboardNav } from './hooks/useKeyboardNav';
import { SKINS, getSkin, normalizeSkinId } from './skins';
import type { Article, CloseBehavior, Settings, SkinOverride, Source } from './types';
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

export const App: React.FC = () => {
  const [articles, setArticles] = useState<Article[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [settings, setSettings] = useState<Settings>({
    active_skin: normalizeSkinId(localStorage.getItem('wf_skin') || 'mail'),
    alias_mode: localStorage.getItem('wf_alias') || 'false',
    auto_sync_on_startup: 'false',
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
  const [closeConfirmOpen, setCloseConfirmOpen] = useState(false);
  const [mobileReading, setMobileReading] = useState(false);
  const [syncingNonWechat, setSyncingNonWechat] = useState(false);
  const [wechatModalOpen, setWechatModalOpen] = useState(false);
  const [manageModal, setManageModal] = useState<{
    open: boolean;
    tab: 'sources' | 'clip' | 'appearance';
  }>({
    open: false,
    tab: 'sources',
  });
  const [toastMsg, setToastMsg] = useState('');
  const toastTimer = useRef<number | null>(null);
  const visibleIdsRef = useRef<string[]>([]);

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    if (toastTimer.current !== null) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToastMsg(''), 2400);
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
    loadData(false).catch((err) => {
      showToast(`加载数据失败: ${err instanceof Error ? err.message : String(err)}`);
    });
  }, [loadData, showToast]);

  const activeSkin = useMemo(
    () => getSkin(settings.active_skin || 'mail'),
    [settings.active_skin],
  );
  const skinOverrides = useMemo(
    () => parseSkinOverrides(settings.skin_overrides),
    [settings.skin_overrides],
  );
  const aliasMode = settings.alias_mode === 'true';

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

  const handleSyncNonWechat = useCallback(async () => {
    setSyncingNonWechat(true);
    try {
      const res = await api.sync('non_wechat');
      if (res.busy) {
        showToast(res.error || '正在同步中');
        return;
      }
      await loadData(true);
      const okCount = res.results.filter((r) => r.ok).length;
      showToast(`博客/X 刷新完成：${okCount}/${res.results.length} 成功，新增 ${res.added_total} 条`);
    } catch (err) {
      showToast(`刷新失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSyncingNonWechat(false);
    }
  }, [loadData, showToast]);

  const handleToggleAlias = useCallback(() => {
    const nextVal = aliasMode ? 'false' : 'true';
    setSettings((prev) => ({ ...prev, alias_mode: nextVal }));
    localStorage.setItem('wf_alias', nextVal);
    api.patchSettings({ alias_mode: nextVal }).catch(() => {});
    showToast(nextVal === 'true' ? '已切换为办公别名模式' : '已恢复显示真实作者名');
  }, [aliasMode, showToast]);

  const handleSwitchSkin = useCallback(
    (skinId: string) => {
      const target = getSkin(skinId);
      setSettings((prev) => ({ ...prev, active_skin: target.meta.id }));
      localStorage.setItem('wf_skin', target.meta.id);
      setMobileReading(false);
      api.patchSettings({ active_skin: target.meta.id }).catch(() => {});
      showToast(`已切换：${target.meta.name}`);
    },
    [showToast],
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

  const modalOpen = wechatModalOpen || manageModal.open || closeConfirmOpen;

  useKeyboardNav({
    bossKey,
    modalOpen,
    onEscape: () => {
      if (closeConfirmOpen) {
        setCloseConfirmOpen(false);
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
      setBossKey((v) => !v);
    },
    onSearch: () => {
      const el = document.getElementById('wf-search-input') as HTMLInputElement | null;
      el?.focus();
    },
    onStep: handleStep,
    onToggleStar: () => {
      if (selectedArticle) handleToggleStar(selectedArticle);
    },
    onToggleRead: () => {
      if (selectedArticle) handleToggleRead(selectedArticle);
    },
    onOpenOrigin: () => {
      if (selectedArticle?.url?.startsWith('http')) {
        openExternalUrl(selectedArticle.url).catch((err) => {
          showToast(`打开外链失败: ${err instanceof Error ? err.message : String(err)}`);
        });
      }
    },
  });

  const SkinComponent = activeSkin.Component;
  const BossKeyComponent = activeSkin.BossKeyComponent;
  const wechatCount = useMemo(
    () => sources.filter((s) => s.platform === 'wechat' && s.enabled).length,
    [sources],
  );
  const rssSyncText = formatRelativeSync(settings.last_non_wechat_sync, '待首次刷新');
  const wxSyncText = formatRelativeSync(settings.last_wechat_sync, '尚未手动同步');

  return (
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
        rssSyncText={rssSyncText}
        wxSyncText={wxSyncText}
        availableSkins={SKINS.map((s) => s.meta)}
        activeSkinId={activeSkin.meta.id}
        mobileReading={mobileReading}
        onMobileReadingChange={setMobileReading}
        onSelectArticle={handleSelectArticle}
        onToggleStar={handleToggleStar}
        onToggleRead={handleToggleRead}
        onCopyText={handleCopyText}
        onMarkAllRead={handleMarkAllRead}
        onSearchChange={setSearch}
        onSyncNonWechat={handleSyncNonWechat}
        onOpenWeChatModal={() => setWechatModalOpen(true)}
        onOpenManageModal={(tab) => setManageModal({ open: true, tab })}
        onToggleAlias={handleToggleAlias}
        onSwitchSkin={handleSwitchSkin}
        onToggleBossKey={() => setBossKey((v) => !v)}
        onVisibleArticlesChange={handleVisibleChange}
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

      <ManageModal
        open={manageModal.open}
        initialTab={manageModal.tab}
        sources={sources}
        settings={settings}
        activeSkinId={activeSkin.meta.id}
        availableSkins={SKINS.map((s) => s.meta)}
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
  );
};

export default App;
