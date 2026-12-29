import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { api, apiUrl } from '../api';
import type {
  LookBusyPluginContext,
  PluginAppState,
  PluginImportPayload,
  PluginRecord,
  PluginSettingsSchema,
  RegisteredShortcut,
  RegisteredToolbarItem,
  TextTransformFn,
} from './types';

interface LoadedPluginHandle {
  pluginId: string;
  config: Record<string, unknown>;
  textTransforms: TextTransformFn[];
  toolbarItems: RegisteredToolbarItem[];
  activeChips: Array<(cfg: Record<string, unknown>, st: PluginAppState) => string | null>;
  shortcuts: RegisteredShortcut[];
  settingsSchema: PluginSettingsSchema | null;
  configListeners: Array<(cfg: Record<string, unknown>) => void>;
  appStateListeners: Array<(st: PluginAppState) => void>;
  bodyClasses: Set<string>;
  cssVars: Set<string>;
  overlayCleanups: Array<() => void>;
  overlayHosts: HTMLElement[];
  linkEl: HTMLLinkElement | null;
  onDisable?: () => void;
}

export interface PluginContextValue {
  installed: PluginRecord[];
  catalog: PluginRecord[];
  enabledCount: number;
  loading: boolean;
  toolbarItems: RegisteredToolbarItem[];
  activeChips: string[];
  textTransforms: Array<{ pluginId: string; config: Record<string, unknown>; fn: TextTransformFn }>;
  shortcuts: RegisteredShortcut[];
  activePluginPopoverId: string | null;
  activePopoverSchema: PluginSettingsSchema | null;
  activePopoverPlugin: PluginRecord | null;
  getPluginConfig: (pluginId: string) => Record<string, unknown>;
  hasSettings: (pluginId: string) => boolean;
  openPluginPopover: (pluginId: string | null) => void;
  togglePluginPopover: (pluginId: string) => void;
  installPlugin: (pluginId: string) => Promise<void>;
  importPlugin: (payload: PluginImportPayload) => Promise<PluginRecord>;
  togglePluginEnabled: (pluginId: string, enabled: boolean) => Promise<void>;
  updatePluginConfig: (pluginId: string, patch: Record<string, unknown>) => void;
  uninstallPlugin: (pluginId: string) => Promise<void>;
  reloadPlugins: () => Promise<void>;
}

const PluginContext = createContext<PluginContextValue | null>(null);

interface PluginProviderProps {
  appState: PluginAppState;
  onToast: (msg: string) => void;
  onOpenPluginsManager: () => void;
  children: React.ReactNode;
}

export const PluginProvider: React.FC<PluginProviderProps> = ({
  appState,
  onToast,
  onOpenPluginsManager,
  children,
}) => {
  const [installed, setInstalled] = useState<PluginRecord[]>([]);
  const [catalog, setCatalog] = useState<PluginRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [activePluginPopoverId, setActivePluginPopoverId] = useState<string | null>(null);

  const handlesRef = useRef<Map<string, LoadedPluginHandle>>(new Map());
  const configsRef = useRef<Map<string, Record<string, unknown>>>(new Map());
  const appStateRef = useRef<PluginAppState>(appState);
  const toastRef = useRef(onToast);
  const openMgrRef = useRef(onOpenPluginsManager);
  const loadEpochRef = useRef(0);
  const patchTimersRef = useRef<Map<string, number>>(new Map());

  appStateRef.current = appState;
  toastRef.current = onToast;
  openMgrRef.current = onOpenPluginsManager;

  const bump = useCallback(() => setRevision((v) => v + 1), []);

  const persistConfig = useCallback((pluginId: string, nextCfg: Record<string, unknown>) => {
    const prevTimer = patchTimersRef.current.get(pluginId);
    if (prevTimer !== undefined) window.clearTimeout(prevTimer);
    const timer = window.setTimeout(() => {
      patchTimersRef.current.delete(pluginId);
      api.patchPlugin(pluginId, { config: nextCfg }).catch(() => {
        // Ignore transient write failures; local UI state stays responsive
      });
    }, 120);
    patchTimersRef.current.set(pluginId, timer);
  }, []);

  const unloadPlugin = useCallback((pluginId: string) => {
    const handle = handlesRef.current.get(pluginId);
    if (!handle) return;
    handlesRef.current.delete(pluginId);
    try {
      handle.onDisable?.();
    } catch {
      // Ignore cleanup errors from third-party plugins
    }
    handle.overlayCleanups.forEach((fn) => {
      try {
        fn();
      } catch {
        // ignore
      }
    });
    handle.overlayHosts.forEach((el) => el.remove());
    handle.bodyClasses.forEach((cls) => document.body.classList.remove(cls));
    handle.cssVars.forEach((name) => document.documentElement.style.removeProperty(name));
    if (handle.linkEl) handle.linkEl.remove();
  }, []);

  const loadPlugin = useCallback(
    async (record: PluginRecord, epoch: number) => {
      unloadPlugin(record.id);
      const initialCfg = { ...(record.default_config || {}), ...(record.config || {}) };
      configsRef.current.set(record.id, initialCfg);

      let linkEl: HTMLLinkElement | null = null;
      if (record.has_styles) {
        linkEl = document.createElement('link');
        linkEl.rel = 'stylesheet';
        linkEl.dataset.lbPluginCss = record.id;
        linkEl.href = apiUrl(
          `/api/plugins/${encodeURIComponent(record.id)}/assets/styles.css?v=${Date.now()}`,
        );
        document.head.appendChild(linkEl);
      }

      const handle: LoadedPluginHandle = {
        pluginId: record.id,
        config: initialCfg,
        textTransforms: [],
        toolbarItems: [],
        activeChips: [],
        shortcuts: [],
        settingsSchema: null,
        configListeners: [],
        appStateListeners: [],
        bodyClasses: new Set(),
        cssVars: new Set(),
        overlayCleanups: [],
        overlayHosts: [],
        linkEl,
      };

      const applyConfigPatch = (patch: Record<string, unknown>) => {
        const current = configsRef.current.get(record.id) || {};
        const next = { ...current, ...patch };
        configsRef.current.set(record.id, next);
        handle.config = next;
        setInstalled((prev) =>
          prev.map((p) => (p.id === record.id ? { ...p, config: next } : p)),
        );
        handle.configListeners.forEach((listener) => {
          try {
            listener(next);
          } catch {
            // ignore plugin error
          }
        });
        persistConfig(record.id, next);
        bump();
      };

      const ctx: LookBusyPluginContext = {
        pluginId: record.id,
        getConfig: () => configsRef.current.get(record.id) || {},
        setConfig: applyConfigPatch,
        getAppState: () => appStateRef.current,
        onConfigChange: (listener) => {
          handle.configListeners.push(listener);
        },
        onAppStateChange: (listener) => {
          handle.appStateListeners.push(listener);
        },
        registerTextTransform: (fn) => {
          handle.textTransforms.push(fn);
        },
        registerToolbarItem: (item) => {
          handle.toolbarItems.push({ pluginId: record.id, item });
        },
        registerActiveChip: (fn) => {
          handle.activeChips.push(fn);
        },
        registerShortcut: (shortcut) => {
          handle.shortcuts.push({ pluginId: record.id, shortcut });
        },
        registerSettingsSchema: (schema) => {
          handle.settingsSchema = schema;
        },
        setBodyClass: (className, on) => {
          if (on) {
            document.body.classList.add(className);
            handle.bodyClasses.add(className);
          } else {
            document.body.classList.remove(className);
            handle.bodyClasses.delete(className);
          }
        },
        setCssVar: (name, value) => {
          document.documentElement.style.setProperty(name, value);
          handle.cssVars.add(name);
        },
        mountOverlay: (mountFn) => {
          const host = document.createElement('div');
          host.dataset.lbPluginOverlay = record.id;
          document.body.appendChild(host);
          handle.overlayHosts.push(host);
          const cleanup = mountFn(host);
          if (typeof cleanup === 'function') handle.overlayCleanups.push(cleanup);
        },
        toast: (msg) => toastRef.current(msg),
        openPluginsManager: () => openMgrRef.current(),
      };

      try {
        const modUrl = apiUrl(
          `/api/plugins/${encodeURIComponent(record.id)}/assets/main.js?v=${Date.now()}`,
        );
        const mod = (await import(/* @vite-ignore */ modUrl)) as {
          onEnable?: (c: LookBusyPluginContext) => void;
          onDisable?: () => void;
        };
        if (loadEpochRef.current !== epoch) {
          if (linkEl) linkEl.remove();
          return;
        }
        handle.onDisable = mod.onDisable;
        handlesRef.current.set(record.id, handle);
        if (typeof mod.onEnable === 'function') {
          mod.onEnable(ctx);
        }
      } catch (err) {
        handle.overlayCleanups.forEach((fn) => fn());
        handle.overlayHosts.forEach((el) => el.remove());
        handle.bodyClasses.forEach((cls) => document.body.classList.remove(cls));
        handle.cssVars.forEach((name) => document.documentElement.style.removeProperty(name));
        if (linkEl) linkEl.remove();
        handlesRef.current.delete(record.id);
        console.warn(`[plugins] failed to load plugin "${record.id}":`, err);
        toastRef.current(`插件「${record.name}」加载失败`);
      }
    },
    [bump, persistConfig, unloadPlugin],
  );

  const syncRuntimeWithList = useCallback(
    async (nextInstalled: PluginRecord[]) => {
      const epoch = ++loadEpochRef.current;
      const enabledIds = new Set(
        nextInstalled.filter((p) => p.installed && p.enabled).map((p) => p.id),
      );

      for (const loadedId of Array.from(handlesRef.current.keys())) {
        if (!enabledIds.has(loadedId)) unloadPlugin(loadedId);
      }

      for (const rec of nextInstalled) {
        if (!rec.installed || !rec.enabled) continue;
        configsRef.current.set(rec.id, { ...(rec.default_config || {}), ...(rec.config || {}) });
        if (!handlesRef.current.has(rec.id)) {
          await loadPlugin(rec, epoch);
        } else {
          const h = handlesRef.current.get(rec.id);
          if (h) h.config = configsRef.current.get(rec.id) || {};
        }
      }
      if (loadEpochRef.current === epoch) bump();
    },
    [bump, loadPlugin, unloadPlugin],
  );

  const reloadPlugins = useCallback(async () => {
    try {
      const data = await api.listPlugins();
      setInstalled(data.installed);
      setCatalog(data.catalog);
      await syncRuntimeWithList(data.installed);
    } catch (err) {
      console.warn('[plugins] reloadPlugins failed:', err);
    } finally {
      setLoading(false);
    }
  }, [syncRuntimeWithList]);

  useEffect(() => {
    void reloadPlugins();
    const loadedMap = handlesRef.current;
    const timersMap = patchTimersRef.current;
    return () => {
      timersMap.forEach((t) => window.clearTimeout(t));
      timersMap.clear();
      Array.from(loadedMap.keys()).forEach((id) => unloadPlugin(id));
    };
  }, [reloadPlugins, unloadPlugin]);

  // Notify plugins when host app state changes
  useEffect(() => {
    handlesRef.current.forEach((handle) => {
      handle.appStateListeners.forEach((listener) => {
        try {
          listener(appState);
        } catch {
          // ignore
        }
      });
    });
  }, [
    appState.selectedArticle?.id,
    appState.selectedArticle?.word_count,
    appState.scrollPercent,
    appState.colorScheme,
    appState.activeSkinId,
    appState.modalOpen,
    appState.bossKey,
  ]);

  const installPlugin = useCallback(
    async (pluginId: string) => {
      const created = await api.installPlugin(pluginId);
      await reloadPlugins();
      toastRef.current(`已安装并启用：${created.name}`);
    },
    [reloadPlugins],
  );

  const importPlugin = useCallback(
    async (payload: PluginImportPayload) => {
      const created = await api.importPlugin(payload);
      // Force fresh reload if replacing an existing local plugin
      unloadPlugin(created.id);
      await reloadPlugins();
      toastRef.current(`已导入并启用插件：${created.name}`);
      return created;
    },
    [reloadPlugins, unloadPlugin],
  );

  const togglePluginEnabled = useCallback(
    async (pluginId: string, enabled: boolean) => {
      const updated = await api.patchPlugin(pluginId, { enabled });
      if (!enabled && activePluginPopoverId === pluginId) {
        setActivePluginPopoverId(null);
      }
      if (!enabled) unloadPlugin(pluginId);
      setInstalled((prev) => prev.map((p) => (p.id === pluginId ? updated : p)));
      if (enabled) {
        await loadPlugin(updated, loadEpochRef.current);
      }
      bump();
      toastRef.current(`${enabled ? '已启用' : '已禁用'}：${updated.name}`);
    },
    [activePluginPopoverId, bump, loadPlugin, unloadPlugin],
  );

  const updatePluginConfig = useCallback(
    (pluginId: string, patch: Record<string, unknown>) => {
      const handle = handlesRef.current.get(pluginId);
      const current = configsRef.current.get(pluginId) || {};
      const next = { ...current, ...patch };
      configsRef.current.set(pluginId, next);
      setInstalled((prev) => prev.map((p) => (p.id === pluginId ? { ...p, config: next } : p)));
      if (handle) {
        handle.config = next;
        handle.configListeners.forEach((listener) => {
          try {
            listener(next);
          } catch {
            // ignore
          }
        });
      }
      persistConfig(pluginId, next);
      bump();
    },
    [bump, persistConfig],
  );

  const uninstallPlugin = useCallback(
    async (pluginId: string) => {
      const target = installed.find((p) => p.id === pluginId);
      if (activePluginPopoverId === pluginId) setActivePluginPopoverId(null);
      unloadPlugin(pluginId);
      await api.uninstallPlugin(pluginId);
      await reloadPlugins();
      toastRef.current(`已卸载：${target?.name || pluginId}（已恢复纯净态）`);
    },
    [activePluginPopoverId, installed, reloadPlugins, unloadPlugin],
  );

  const value = useMemo<PluginContextValue>(() => {
    const toolbarItems: RegisteredToolbarItem[] = [];
    const activeChips: string[] = [];
    const textTransforms: Array<{
      pluginId: string;
      config: Record<string, unknown>;
      fn: TextTransformFn;
    }> = [];
    const shortcuts: RegisteredShortcut[] = [];

    handlesRef.current.forEach((handle) => {
      toolbarItems.push(...handle.toolbarItems);
      shortcuts.push(...handle.shortcuts);
      handle.textTransforms.forEach((fn) => {
        textTransforms.push({ pluginId: handle.pluginId, config: handle.config, fn });
      });
      handle.activeChips.forEach((fn) => {
        try {
          const text = fn(handle.config, appStateRef.current);
          if (text) activeChips.push(text);
        } catch {
          // ignore
        }
      });
    });

    const activeHandle = activePluginPopoverId
      ? handlesRef.current.get(activePluginPopoverId)
      : undefined;
    const activePopoverPlugin = activePluginPopoverId
      ? installed.find((p) => p.id === activePluginPopoverId) || null
      : null;

    return {
      installed,
      catalog,
      enabledCount: installed.filter((p) => p.installed && p.enabled).length,
      loading,
      toolbarItems,
      activeChips,
      textTransforms,
      shortcuts,
      activePluginPopoverId,
      activePopoverSchema: activeHandle?.settingsSchema || null,
      activePopoverPlugin,
      getPluginConfig: (id: string) => configsRef.current.get(id) || {},
      hasSettings: (id: string) => Boolean(handlesRef.current.get(id)?.settingsSchema),
      openPluginPopover: setActivePluginPopoverId,
      togglePluginPopover: (id: string) =>
        setActivePluginPopoverId((prev) => (prev === id ? null : id)),
      installPlugin,
      importPlugin,
      togglePluginEnabled,
      updatePluginConfig,
      uninstallPlugin,
      reloadPlugins,
    };
    // revision triggers recompute when imperative plugin registries mutate
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    installed,
    catalog,
    loading,
    revision,
    appState.scrollPercent,
    appState.selectedArticle?.id,
    activePluginPopoverId,
    installPlugin,
    importPlugin,
    togglePluginEnabled,
    updatePluginConfig,
    uninstallPlugin,
    reloadPlugins,
  ]);

  return <PluginContext.Provider value={value}>{children}</PluginContext.Provider>;
};

export function usePlugins(): PluginContextValue {
  const ctx = useContext(PluginContext);
  if (!ctx) {
    throw new Error('usePlugins must be used within PluginProvider');
  }
  return ctx;
}
