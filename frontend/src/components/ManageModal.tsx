import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api, apiUrl } from '../api';
import {
  createOrUpdateDesktopShortcut,
  getDesktopShortcutStatus,
  isDesktopApp,
  syncCloseBehavior,
  type DesktopShortcutStatus,
} from '../desktop';
import { usePlugins } from '../plugins/PluginContext';
import type { CustomSkinRecord, PluginRecord } from '../plugins/types';
import type { ManageTab, SkinMeta } from '../skins/types';
import type {
  Article,
  BlogFulltextMode,
  CloseBehavior,
  Platform,
  Settings,
  SkinOverride,
  Source,
  SourceImportReport,
} from '../types';
import { platformLabel, sourceStrategyText } from '../utils/format';
import { detectSourceInput } from '../utils/sourceDetect';
import { IconClose, IconRefresh, IconTrash } from './Icons';

type AddMode = 'single' | 'batch' | 'file';

async function fileToBase64(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function parseOverrides(raw?: string): Record<string, SkinOverride> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {};
    return parsed as Record<string, SkinOverride>;
  } catch {
    return {};
  }
}

interface ManageModalProps {
  open: boolean;
  initialTab: ManageTab;
  sources: Source[];
  settings: Settings;
  activeSkinId: string;
  availableSkins: SkinMeta[];
  customSkins: CustomSkinRecord[];
  customSkinCatalog: CustomSkinRecord[];
  syncingNonWechat?: boolean;
  onRefreshSingleSource?: (source: Source) => void;
  onSwitchSkin: (skinId: string) => void;
  onCustomSkinsChanged: () => Promise<void>;
  onSettingsUpdated: (settings: Settings) => void;
  onClose: () => void;
  onSourcesChanged: () => Promise<void>;
  onClipCreated: (article: Article) => void;
  onToast: (msg: string) => void;
}

export const ManageModal: React.FC<ManageModalProps> = ({
  open,
  initialTab,
  sources,
  settings,
  activeSkinId,
  availableSkins,
  customSkins,
  customSkinCatalog,
  syncingNonWechat = false,
  onRefreshSingleSource,
  onSwitchSkin,
  onCustomSkinsChanged,
  onSettingsUpdated,
  onClose,
  onSourcesChanged,
  onClipCreated,
  onToast,
}) => {
  const {
    installed: installedPlugins,
    catalog: catalogPlugins,
    enabledCount: enabledPluginCount,
    hasSettings: pluginHasSettings,
    installPlugin,
    importPlugin,
    togglePluginEnabled,
    uninstallPlugin,
    openPluginPopover,
  } = usePlugins();
  const [tab, setTab] = useState<ManageTab>(initialTab);
  const [aliasDrafts, setAliasDrafts] = useState<Record<string, string>>({});
  const wasOpenRef = useRef(false);

  // Plugin / Skin import & confirm state
  const pluginFileInputRef = useRef<HTMLInputElement | null>(null);
  const skinFileInputRef = useRef<HTMLInputElement | null>(null);
  const [pluginActionBusy, setPluginActionBusy] = useState(false);
  const [skinActionBusy, setSkinActionBusy] = useState(false);
  const [confirmState, setConfirmState] = useState<{
    title: string;
    body: React.ReactNode;
    okLabel: string;
    danger?: boolean;
    onOk: () => Promise<void>;
  } | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  // Delete confirmation modal state
  const [deleteTarget, setDeleteTarget] = useState<Source | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Add / import source state
  const [addMode, setAddMode] = useState<AddMode>('single');
  const [quickInput, setQuickInput] = useState('');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [newPlatform, setNewPlatform] = useState<Platform | 'auto'>('auto');
  const [newName, setNewName] = useState('');
  const [newAlias, setNewAlias] = useState('');
  const [verifySingle, setVerifySingle] = useState(true);
  const [adding, setAdding] = useState(false);

  // Batch paste import state
  const [batchText, setBatchText] = useState('');
  const [verifyBatch, setVerifyBatch] = useState(true);
  const [batching, setBatching] = useState(false);

  // File import (OPML / JSON) state
  const [importFileName, setImportFileName] = useState('');
  const [importFileSize, setImportFileSize] = useState(0);
  const [importFileContent, setImportFileContent] = useState('');
  const [importFileFormat, setImportFileFormat] = useState<'auto' | 'opml' | 'json'>('auto');
  const [verifyFile, setVerifyFile] = useState(true);
  const [importingFile, setImportingFile] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Shared report for batch/file import
  const [importReport, setImportReport] = useState<SourceImportReport | null>(null);
  const [keptFailedHint, setKeptFailedHint] = useState(false);

  // Clip form
  const [clipPlatform, setClipPlatform] = useState('clip');
  const [clipTitle, setClipTitle] = useState('');
  const [clipAuthor, setClipAuthor] = useState('');
  const [clipUrl, setClipUrl] = useState('');
  const [clipBody, setClipBody] = useState('');
  const [savingClip, setSavingClip] = useState(false);

  // Appearance overrides form
  const [editSkinId, setEditSkinId] = useState(activeSkinId);
  const [ovAppTitle, setOvAppTitle] = useState('');
  const [ovBossTitle, setOvBossTitle] = useState('');
  const [ovIconPath, setOvIconPath] = useState('');
  const [savingAppearance, setSavingAppearance] = useState(false);
  const [previewNonce, setPreviewNonce] = useState(0);

  // Desktop client behavior & shortcut form
  const [shortcutName, setShortcutName] = useState('办公助手');
  const [syncShortcut, setSyncShortcut] = useState(true);
  const [closeBehavior, setCloseBehavior] = useState<CloseBehavior>('ask');
  const [shortcutStatus, setShortcutStatus] = useState<DesktopShortcutStatus | null>(null);
  const [syncingShortcut, setSyncingShortcut] = useState(false);
  const desktopMode = isDesktopApp();

  // Sync settings form (Config Option A)
  const [syncMaxItems, setSyncMaxItems] = useState('10');
  const [syncMaxAgeDays, setSyncMaxAgeDays] = useState('30');
  const [syncFulltextMode, setSyncFulltextMode] = useState<BlogFulltextMode>('smart');
  const [autoSyncIntervalMin, setAutoSyncIntervalMin] = useState('0');
  const [autoSyncOnStartup, setAutoSyncOnStartup] = useState(false);
  const [savingSyncSettings, setSavingSyncSettings] = useState(false);

  const [errorMsg, setErrorMsg] = useState('');

  const syncOverrideDraft = (skinId: string, rawOverrides?: string) => {
    const map = parseOverrides(rawOverrides);
    const cur = map[skinId] || {};
    setOvAppTitle(cur.app_title || '');
    setOvBossTitle(cur.boss_title || '');
    setOvIconPath(cur.icon_path || '');
  };

  // Reset tab & modal transient state ONLY on closed -> open transition
  useEffect(() => {
    if (open && !wasOpenRef.current) {
      wasOpenRef.current = true;
      setTab(initialTab);
      setErrorMsg('');
      setDeleteTarget(null);
      setAddMode('single');
      setShowAdvanced(false);
      setImportReport(null);
      setKeptFailedHint(false);
      setEditSkinId(activeSkinId);
      syncOverrideDraft(activeSkinId, settings.skin_overrides);
      const nextShortcutName = settings.desktop_shortcut_name || '办公助手';
      const nextSyncShortcut = settings.sync_desktop_shortcut !== 'false';
      const rawClose = (settings.close_behavior || 'ask').toLowerCase();
      const nextClose: CloseBehavior =
        rawClose === 'tray' || rawClose === 'exit' ? rawClose : 'ask';
      setShortcutName(nextShortcutName);
      setSyncShortcut(nextSyncShortcut);
      setCloseBehavior(nextClose);
      setSyncMaxItems(settings.sync_max_items || '10');
      setSyncMaxAgeDays(settings.sync_max_age_days || '30');
      const rawFt = (settings.sync_blog_fulltext_mode || 'smart').toLowerCase();
      setSyncFulltextMode(
        rawFt === 'rss_only' || rawFt === 'always' ? rawFt : 'smart',
      );
      setAutoSyncIntervalMin(settings.auto_sync_interval_min || '0');
      setAutoSyncOnStartup(settings.auto_sync_on_startup === 'true');
      if (desktopMode) {
        void getDesktopShortcutStatus(nextShortcutName).then((st) => {
          setShortcutStatus(st);
        });
      }
      setPreviewNonce((n) => n + 1);
    } else if (!open) {
      wasOpenRef.current = false;
      setDeleteTarget(null);
      setConfirmState(null);
    }
  }, [
    open,
    initialTab,
    activeSkinId,
    settings.skin_overrides,
    settings.desktop_shortcut_name,
    settings.sync_desktop_shortcut,
    settings.close_behavior,
    settings.sync_max_items,
    settings.sync_max_age_days,
    settings.sync_blog_fulltext_mode,
    settings.auto_sync_interval_min,
    settings.auto_sync_on_startup,
    desktopMode,
  ]);

  // Keep alias drafts synced when sources update WITHOUT resetting active tab
  useEffect(() => {
    if (!open) return;
    const drafts: Record<string, string> = {};
    sources.forEach((s) => {
      drafts[s.id] = s.alias;
    });
    setAliasDrafts(drafts);
  }, [open, sources]);

  // Capture Escape so it closes only the top confirmation dialog when open
  useEffect(() => {
    if (!deleteTarget && !confirmState) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        if (confirmState && !confirmBusy) setConfirmState(null);
        else if (deleteTarget && !deleting) setDeleteTarget(null);
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [deleteTarget, deleting, confirmState, confirmBusy]);

  const detectedInfo = useMemo(() => detectSourceInput(quickInput), [quickInput]);

  if (!open) return null;

  const commitAlias = async (src: Source) => {
    const next = (aliasDrafts[src.id] ?? src.alias).trim();
    if (next === src.alias) return;
    try {
      await api.patchSource(src.id, { alias: next });
      await onSourcesChanged();
      onToast(`已更新「${src.name}」办公别名`);
    } catch (err) {
      onToast(`保存失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const toggleEnabled = async (src: Source) => {
    try {
      await api.patchSource(src.id, { enabled: !src.enabled });
      await onSourcesChanged();
    } catch (err) {
      onToast(`操作失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const confirmDeleteSource = async () => {
    if (!deleteTarget || deleting) return;
    const target = deleteTarget;
    setDeleting(true);
    try {
      await api.deleteSource(target.id);
      setDeleteTarget(null);
      await onSourcesChanged();
      onToast(`已移除订阅源「${target.name}」`);
    } catch (err) {
      onToast(`删除失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDeleting(false);
    }
  };

  const handleAddSource = async () => {
    setErrorMsg('');
    setImportReport(null);
    setKeptFailedHint(false);
    if (!quickInput.trim() && !newName.trim()) {
      setErrorMsg('请粘贴订阅源链接、@handle 或 MP_WXS_* 编号');
      return;
    }
    setAdding(true);
    try {
      const created = await api.createSource({
        platform: newPlatform,
        url: quickInput.trim(),
        name: newName.trim(),
        alias: newAlias.trim(),
        verify: verifySingle,
      });
      setQuickInput('');
      setNewName('');
      setNewAlias('');
      setNewPlatform('auto');
      await onSourcesChanged();
      if (created.warning) {
        onToast(`已添加「${created.name}」（${created.warning}）`);
      } else {
        onToast(`已添加订阅源「${created.name}」`);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setAdding(false);
    }
  };

  const handleBatchImport = async () => {
    setErrorMsg('');
    setKeptFailedHint(false);
    if (!batchText.trim()) {
      setErrorMsg('请先在文本框中粘贴订阅源（每行一条）');
      return;
    }
    setBatching(true);
    try {
      const report = await api.batchCreateSources({
        text: batchText,
        verify: verifyBatch,
      });
      setImportReport(report);
      const failedLines = report.items
        .filter((it) => it.status === 'failed')
        .map((it) => it.raw);
      if (failedLines.length > 0) {
        setBatchText(failedLines.join('\n'));
        setKeptFailedHint(true);
      } else {
        setBatchText('');
      }
      if (report.added > 0) {
        await onSourcesChanged();
      }
      onToast(
        `批量处理完成：新增 ${report.added}，跳过 ${report.skipped}，失败 ${report.failed}`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBatching(false);
    }
  };

  const handleSelectImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    setErrorMsg('');
    setImportReport(null);
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 4 * 1024 * 1024) {
      setErrorMsg('导入文件不能超过 4 MB');
      e.target.value = '';
      return;
    }
    try {
      const content = await file.text();
      const lower = file.name.toLowerCase();
      let fmt: 'auto' | 'opml' | 'json' = 'auto';
      if (lower.endsWith('.json')) {
        fmt = 'json';
        setVerifyFile(false);
      } else if (lower.endsWith('.opml') || lower.endsWith('.xml')) {
        fmt = 'opml';
        setVerifyFile(true);
      } else if (content.trimStart().startsWith('{') || content.trimStart().startsWith('[')) {
        fmt = 'json';
        setVerifyFile(false);
      } else if (content.trimStart().startsWith('<')) {
        fmt = 'opml';
        setVerifyFile(true);
      }
      setImportFileName(file.name);
      setImportFileSize(file.size);
      setImportFileContent(content);
      setImportFileFormat(fmt);
    } catch (err) {
      setErrorMsg(`读取文件失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      e.target.value = '';
    }
  };

  const handleImportFile = async () => {
    setErrorMsg('');
    if (!importFileContent.trim()) {
      setErrorMsg('请先选择 .opml / .xml 或 .json 文件');
      return;
    }
    setImportingFile(true);
    try {
      const report = await api.importSources({
        content: importFileContent,
        format: importFileFormat,
        filename: importFileName,
        verify: verifyFile,
      });
      setImportReport(report);
      if (report.added > 0) {
        await onSourcesChanged();
      }
      onToast(
        `文件导入完成：新增 ${report.added}，跳过 ${report.skipped}，失败 ${report.failed}`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setImportingFile(false);
    }
  };

  const handleSaveClip = async () => {
    setErrorMsg('');
    if (!clipTitle.trim() && !clipBody.trim() && !clipUrl.trim()) {
      setErrorMsg('请填写链接、标题或正文');
      return;
    }
    setSavingClip(true);
    try {
      const art = await api.clip({
        platform: clipPlatform,
        title: clipTitle.trim(),
        author: clipAuthor.trim(),
        url: clipUrl.trim(),
        content_text: clipBody.trim(),
      });
      setClipTitle('');
      setClipAuthor('');
      setClipUrl('');
      setClipBody('');
      await onSourcesChanged();
      onClipCreated(art);
      onClose();
      onToast('已保存并打开阅读');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingClip(false);
    }
  };

  const handleSaveAppearance = async () => {
    setErrorMsg('');
    setSavingAppearance(true);
    try {
      const nextMap = { ...parseOverrides(settings.skin_overrides) };
      const entry: SkinOverride = {};
      if (ovAppTitle.trim()) entry.app_title = ovAppTitle.trim();
      if (ovBossTitle.trim()) entry.boss_title = ovBossTitle.trim();
      if (ovIconPath.trim()) entry.icon_path = ovIconPath.trim();
      if (Object.keys(entry).length > 0) {
        nextMap[editSkinId] = entry;
      } else {
        delete nextMap[editSkinId];
      }
      const updated = await api.patchSettings({
        skin_overrides: nextMap,
        desktop_shortcut_name: shortcutName.trim() || '办公助手',
        sync_desktop_shortcut: syncShortcut,
        close_behavior: closeBehavior,
      });
      onSettingsUpdated(updated);
      setShortcutName(updated.desktop_shortcut_name || '办公助手');
      await syncCloseBehavior(closeBehavior);
      if (desktopMode) {
        const st = await getDesktopShortcutStatus(updated.desktop_shortcut_name || '办公助手');
        setShortcutStatus(st);
      }
      setPreviewNonce((n) => n + 1);
      onToast('已保存外观与桌面配置（仅本地生效）');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingAppearance(false);
    }
  };

  const handleCreateOrRefreshShortcut = async () => {
    setErrorMsg('');
    setSyncingShortcut(true);
    try {
      const targetName = shortcutName.trim() || '办公助手';
      const updated = await api.patchSettings({
        desktop_shortcut_name: targetName,
        sync_desktop_shortcut: syncShortcut,
      });
      onSettingsUpdated(updated);
      const savedName = updated.desktop_shortcut_name || '办公助手';
      setShortcutName(savedName);
      const map = parseOverrides(updated.skin_overrides);
      const activeOverride = map[activeSkinId] || {};
      const st = await createOrUpdateDesktopShortcut({
        skinId: activeSkinId,
        customIconPath: activeOverride.icon_path || '',
        shortcutName: savedName,
      });
      if (st) {
        setShortcutStatus(st);
        onToast(`已同步桌面快捷方式：${st.name}.lnk`);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncingShortcut(false);
    }
  };

  const handleResetAppearance = async () => {
    setErrorMsg('');
    setSavingAppearance(true);
    try {
      const nextMap = { ...parseOverrides(settings.skin_overrides) };
      delete nextMap[editSkinId];
      const updated = await api.patchSettings({ skin_overrides: nextMap });
      onSettingsUpdated(updated);
      setOvAppTitle('');
      setOvBossTitle('');
      setOvIconPath('');
      setPreviewNonce((n) => n + 1);
      onToast('已恢复当前皮肤默认标题与图标');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingAppearance(false);
    }
  };

  const handleSaveSyncSettings = async () => {
    setErrorMsg('');
    setSavingSyncSettings(true);
    try {
      const updated = await api.patchSettings({
        sync_max_items: syncMaxItems,
        sync_max_age_days: syncMaxAgeDays,
        sync_blog_fulltext_mode: syncFulltextMode,
        auto_sync_interval_min: autoSyncIntervalMin,
        auto_sync_on_startup: autoSyncOnStartup,
      });
      onSettingsUpdated(updated);
      onToast('已保存同步策略与定时设置');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingSyncSettings(false);
    }
  };

  const handleResetSyncSettings = async () => {
    setErrorMsg('');
    setSavingSyncSettings(true);
    try {
      const updated = await api.patchSettings({
        sync_max_items: '10',
        sync_max_age_days: '30',
        sync_blog_fulltext_mode: 'smart',
        auto_sync_interval_min: '0',
        auto_sync_on_startup: false,
      });
      onSettingsUpdated(updated);
      setSyncMaxItems('10');
      setSyncMaxAgeDays('30');
      setSyncFulltextMode('smart');
      setAutoSyncIntervalMin('0');
      setAutoSyncOnStartup(false);
      onToast('已恢复默认同步策略');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSavingSyncSettings(false);
    }
  };

  const handleInstallPlugin = async (plugin: PluginRecord) => {
    setErrorMsg('');
    setPluginActionBusy(true);
    try {
      await installPlugin(plugin.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setPluginActionBusy(false);
    }
  };

  const handleTogglePlugin = async (plugin: PluginRecord) => {
    setErrorMsg('');
    try {
      await togglePluginEnabled(plugin.id, !plugin.enabled);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleAskUninstallPlugin = (plugin: PluginRecord) => {
    setConfirmState({
      title: '卸载插件',
      okLabel: '确认卸载',
      danger: true,
      body: (
        <>
          <p style={{ margin: '0 0 8px' }}>
            确定要卸载 <strong>{plugin.name}</strong>（v{plugin.version}）吗？
          </p>
          <div className="confirm-note">
            {plugin.source === 'official'
              ? '卸载后将从工具栏、快捷键与正文管线中彻底移除，并删除本地插件目录；随时可以从下方离线目录重新安装。'
              : '卸载后将从本地 data/plugins/ 目录移除并立即清理所有界面挂载点。'}
          </div>
        </>
      ),
      onOk: async () => {
        await uninstallPlugin(plugin.id);
      },
    });
  };

  const handlePickPluginFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    setErrorMsg('');
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setErrorMsg('插件包大小不能超过 5 MB');
      return;
    }
    try {
      const lower = file.name.toLowerCase();
      if (lower.endsWith('.zip')) {
        const b64 = await fileToBase64(file);
        setConfirmState({
          title: '确认信任本地插件包',
          okLabel: '信任并安装',
          body: (
            <>
              <p style={{ margin: '0 0 8px' }}>
                即将导入本地插件压缩包 <strong>{file.name}</strong>（
                {Math.max(1, Math.round(file.size / 1024))} KB）。
              </p>
              <div className="confirm-note">
                安全提示：本地插件（main.js）会在应用阅读窗口内执行。请仅安装来自可信来源或你自己编写的插件包。
              </div>
            </>
          ),
          onOk: async () => {
            await importPlugin({ zip_base64: b64 });
          },
        });
      } else {
        const text = await file.text();
        const parsed = JSON.parse(text) as Record<string, unknown>;
        const manifest = (
          parsed.manifest && typeof parsed.manifest === 'object' ? parsed.manifest : parsed
        ) as Record<string, unknown>;
        const mainJs =
          typeof parsed.main_js === 'string'
            ? parsed.main_js
            : typeof manifest.mainJs === 'string'
              ? manifest.mainJs
              : '';
        const stylesCss =
          typeof parsed.styles_css === 'string'
            ? parsed.styles_css
            : typeof manifest.stylesCss === 'string'
              ? manifest.stylesCss
              : undefined;
        const label = String(manifest.name || manifest.id || file.name);
        if (!manifest.id || !mainJs.trim()) {
          throw new Error('JSON 插件包需包含 id、name 与 main_js（或上传 .zip 包）');
        }
        setConfirmState({
          title: '确认信任本地插件包',
          okLabel: '信任并安装',
          body: (
            <>
              <p style={{ margin: '0 0 8px' }}>
                即将导入本地插件 <strong>{label}</strong>（<code>{String(manifest.id)}</code>）。
              </p>
              <div className="confirm-note">
                安全提示：本地插件（main.js）会在应用阅读窗口内执行。请仅安装来自可信来源或你自己编写的插件包。
              </div>
            </>
          ),
          onOk: async () => {
            await importPlugin({ manifest, main_js: mainJs, styles_css: stylesCss });
          },
        });
      }
    } catch (err) {
      setErrorMsg(`插件包解析失败：${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleInstallSkinPack = async (skin: CustomSkinRecord) => {
    setErrorMsg('');
    setSkinActionBusy(true);
    try {
      await api.installCustomSkin(skin.id);
      await onCustomSkinsChanged();
      onSwitchSkin(skin.id);
      onToast(`已安装并启用皮肤包：${skin.name}`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSkinActionBusy(false);
    }
  };

  const handleAskUninstallSkinPack = (skin: CustomSkinRecord) => {
    setConfirmState({
      title: '卸载皮肤主题包',
      okLabel: '确认卸载',
      danger: true,
      body: (
        <>
          <p style={{ margin: '0 0 8px' }}>
            确定要卸载皮肤包 <strong>{skin.name}</strong>（{skin.id}）吗？
          </p>
          <div className="confirm-note">
            卸载后将从本地 data/skins/ 移除；若当前正在使用该皮肤，将自动切回「极简黑白风 · 黑底」。
          </div>
        </>
      ),
      onOk: async () => {
        const res = await api.uninstallCustomSkin(skin.id);
        await onCustomSkinsChanged();
        if (res.reset_active_skin || activeSkinId === skin.id) {
          onSwitchSkin(res.reset_active_skin || 'mono-dark');
        }
        onToast(`已卸载皮肤包：${skin.name}`);
      },
    });
  };

  const handlePickSkinFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    setErrorMsg('');
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setErrorMsg('皮肤包大小不能超过 5 MB');
      return;
    }
    setSkinActionBusy(true);
    try {
      const lower = file.name.toLowerCase();
      let created: CustomSkinRecord;
      if (lower.endsWith('.zip')) {
        const b64 = await fileToBase64(file);
        created = await api.importCustomSkin({ zip_base64: b64 });
      } else {
        const text = await file.text();
        const parsed = JSON.parse(text) as Record<string, unknown>;
        const manifest = (
          parsed.manifest && typeof parsed.manifest === 'object' ? parsed.manifest : parsed
        ) as Record<string, unknown>;
        const css = typeof parsed.css === 'string' ? parsed.css : undefined;
        created = await api.importCustomSkin({ manifest, css });
      }
      await onCustomSkinsChanged();
      onSwitchSkin(created.id);
      onToast(`已导入并启用皮肤包：${created.name}`);
    } catch (err) {
      setErrorMsg(`皮肤包导入失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSkinActionBusy(false);
    }
  };

  return (
    <div
      className="modal-mask"
      role="dialog"
      aria-modal="true"
      aria-label="订阅源管理与剪藏"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card wide">
        <div className="modal-hdr">
          <span className="modal-title">订阅源管理与手动剪藏</span>
          <button className="modal-close" type="button" onClick={onClose} aria-label="关闭">
            <IconClose />
          </button>
        </div>

        <div className="modal-tabs">
          <button
            type="button"
            className={`modal-tab ${tab === 'sources' ? 'active' : ''}`}
            onClick={() => {
              setTab('sources');
              setErrorMsg('');
            }}
          >
            订阅源管理（{sources.length}）
          </button>
          <button
            type="button"
            className={`modal-tab ${tab === 'sync' ? 'active' : ''}`}
            onClick={() => {
              setTab('sync');
              setErrorMsg('');
            }}
          >
            同步设置
          </button>
          <button
            type="button"
            className={`modal-tab ${tab === 'clip' ? 'active' : ''}`}
            onClick={() => {
              setTab('clip');
              setErrorMsg('');
            }}
          >
            单篇补录 / 剪藏
          </button>
          <button
            type="button"
            className={`modal-tab ${tab === 'plugins' ? 'active' : ''}`}
            onClick={() => {
              setTab('plugins');
              setErrorMsg('');
            }}
          >
            扩展插件（{enabledPluginCount}）
          </button>
          <button
            type="button"
            className={`modal-tab ${tab === 'appearance' ? 'active' : ''}`}
            onClick={() => {
              setTab('appearance');
              setErrorMsg('');
            }}
          >
            外观与伪装
          </button>
        </div>

        <div className="modal-body">
          {errorMsg && (
            <div
              style={{
                marginBottom: 12,
                padding: '8px 12px',
                borderRadius: 6,
                background: '#fef2f2',
                border: '1px solid #fecaca',
                color: '#991b1b',
                fontSize: 12,
              }}
            >
              {errorMsg}
            </div>
          )}

          {tab === 'sources' ? (
            <>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                  marginBottom: 10,
                  flexWrap: 'wrap',
                }}
              >
                <span style={{ fontSize: 12, color: '#605e5c' }}>
                  编辑「办公别名」后失焦或回车自动保存，开启顶栏「办公别名」即可即时隐身：
                </span>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <a
                    className="btn"
                    href={apiUrl('/api/sources/export')}
                    download="lookbusy-reader-sources.json"
                  >
                    导出 JSON
                  </a>
                  <a
                    className="btn"
                    href={apiUrl('/api/opml')}
                    download="lookbusy-reader-subscriptions.opml"
                  >
                    导出博客 OPML
                  </a>
                </div>
              </div>

              <div style={{ overflowX: 'auto' }}>
                <table className="src-table">
                  <thead>
                    <tr>
                      <th style={{ width: 66 }}>平台</th>
                      <th>真实来源</th>
                      <th>办公别名（可编辑）</th>
                      <th style={{ width: 84 }}>策略</th>
                      <th style={{ width: 42 }}>启用</th>
                      <th style={{ width: 64 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {sources.length === 0 ? (
                      <tr>
                        <td
                          colSpan={6}
                          style={{
                            textAlign: 'center',
                            padding: '18px 12px',
                            color: 'var(--text-muted)',
                            fontSize: 12.5,
                          }}
                        >
                          当前暂无订阅源，可在下方粘贴链接、批量导入或上传 OPML / JSON 备份。
                        </td>
                      </tr>
                    ) : (
                      sources.map((s) => (
                        <tr key={s.id}>
                          <td>
                            <span className="tag-muted">{platformLabel(s.platform)}</span>
                          </td>
                          <td>
                            <div style={{ fontWeight: 500, color: '#1f2329' }}>{s.name}</div>
                            <div style={{ fontSize: 12, color: '#8f959e' }}>
                              {s.handle || s.url || '—'}
                              {s.last_error ? (
                                <span style={{ color: '#b45309', marginLeft: 6 }}>
                                  ({s.last_error.slice(0, 24)})
                                </span>
                              ) : null}
                            </div>
                          </td>
                          <td>
                            <input
                              className="src-alias-in"
                              value={aliasDrafts[s.id] ?? s.alias}
                              onChange={(e) =>
                                setAliasDrafts((prev) => ({ ...prev, [s.id]: e.target.value }))
                              }
                              onBlur={() => commitAlias(s)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                              }}
                            />
                          </td>
                          <td style={{ fontSize: 12, color: '#646a73', whiteSpace: 'nowrap' }}>
                            {sourceStrategyText(s)}
                          </td>
                          <td style={{ textAlign: 'center' }}>
                            <input
                              type="checkbox"
                              checked={s.enabled}
                              onChange={() => toggleEnabled(s)}
                              aria-label={`启用 ${s.name}`}
                            />
                          </td>
                          <td style={{ textAlign: 'center', whiteSpace: 'nowrap' }}>
                            <div className="src-row-actions">
                              {onRefreshSingleSource &&
                                s.enabled &&
                                s.platform !== 'wechat' &&
                                s.platform !== 'clip' && (
                                  <button
                                    type="button"
                                    className="btn-icon-ghost"
                                    title={
                                      syncingNonWechat
                                        ? '正在同步中（点击查看进度）'
                                        : `立即刷新 ${s.name}`
                                    }
                                    aria-label={`刷新 ${s.name}`}
                                    onClick={() => onRefreshSingleSource(s)}
                                  >
                                    <IconRefresh size="sm" />
                                  </button>
                                )}
                              <button
                                type="button"
                                className="btn-danger-ghost"
                                title="删除订阅源"
                                aria-label={`删除 ${s.name}`}
                                onClick={() => setDeleteTarget(s)}
                              >
                                <IconTrash size="sm" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="src-add-box">
                <div className="src-add-hdr">
                  <span style={{ fontSize: 13, fontWeight: 600 }}>新增订阅源</span>
                  <div className="src-mode-tabs" role="tablist" aria-label="添加方式">
                    {(
                      [
                        ['single', '单条添加'],
                        ['batch', '批量粘贴'],
                        ['file', '导入 OPML / JSON'],
                      ] as const
                    ).map(([mode, label]) => (
                      <button
                        key={mode}
                        type="button"
                        role="tab"
                        aria-selected={addMode === mode}
                        className={`src-mode-tab ${addMode === mode ? 'active' : ''}`}
                        onClick={() => {
                          setAddMode(mode);
                          setErrorMsg('');
                          setKeptFailedHint(false);
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                {addMode === 'single' ? (
                  <>
                    <div className="src-quick-row">
                      <input
                        className="input"
                        placeholder="粘贴任意博客网址、RSS、X/Threads 主页、r/xxx 或公众号文章链接，回车即添加"
                        value={quickInput}
                        onChange={(e) => setQuickInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && !adding) {
                            e.preventDefault();
                            void handleAddSource();
                          }
                        }}
                      />
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={handleAddSource}
                        disabled={adding}
                      >
                        {adding ? '校验中…' : '添加'}
                      </button>
                    </div>

                    <div className="src-detect-bar">
                      <div className="src-detect-meta">
                        {newPlatform !== 'auto' ? (
                          <span className="status-pill is-info">
                            手动指定：{platformLabel(newPlatform)}
                          </span>
                        ) : detectedInfo.platform ? (
                          <span className="status-pill is-info">
                            识别为：{detectedInfo.label}
                          </span>
                        ) : null}
                        <span className="src-detect-text">{detectedInfo.detail}</span>
                      </div>
                      <button
                        type="button"
                        className="src-link-btn"
                        onClick={() => setShowAdvanced((v) => !v)}
                      >
                        {showAdvanced ? '收起选项' : '更多选项'}
                      </button>
                    </div>

                    {showAdvanced && (
                      <div className="src-advanced-grid">
                        <div className="field" style={{ marginBottom: 0 }}>
                          <label>平台（默认自动识别）</label>
                          <select
                            className="select"
                            value={newPlatform}
                            onChange={(e) => setNewPlatform(e.target.value as Platform | 'auto')}
                          >
                            <option value="auto">自动识别（推荐）</option>
                            <option value="blog">RSS / 独立博客</option>
                            <option value="x">X 账号（Guest 模式）</option>
                            <option value="threads">Threads 账号（免登）</option>
                            <option value="reddit">Reddit 子版块（原生 RSS）</option>
                            <option value="wechat">微信公众号（文章链接或 MP_WXS_*）</option>
                          </select>
                        </div>
                        <div className="field" style={{ marginBottom: 0 }}>
                          <label>显示名称（可选，留空自动抓取）</label>
                          <input
                            className="input"
                            placeholder="如 某博客 / 某公众号"
                            value={newName}
                            onChange={(e) => setNewName(e.target.value)}
                          />
                        </div>
                        <div className="field" style={{ marginBottom: 0 }}>
                          <label>办公别名（可选）</label>
                          <input
                            className="input"
                            placeholder="开启隐身模式时显示"
                            value={newAlias}
                            onChange={(e) => setNewAlias(e.target.value)}
                          />
                        </div>
                        <label className="src-check-row">
                          <input
                            type="checkbox"
                            checked={verifySingle}
                            onChange={(e) => setVerifySingle(e.target.checked)}
                          />
                          添加前校验链接可达性
                        </label>
                      </div>
                    )}
                  </>
                ) : addMode === 'batch' ? (
                  <>
                    <div className="src-hint-box">
                      每行一条，支持空行与 <code>#</code> 注释，可混用以下格式：
                      <br />
                      <code>链接或 @handle</code> ·{' '}
                      <code>链接或 @handle | 办公别名</code> ·{' '}
                      <code>MP_WXS_* 或链接 | 显示名称 | 办公别名</code>
                    </div>
                    <textarea
                      className="textarea src-batch-textarea"
                      placeholder={`# 示例（每行一条）\nhttps://example.org/\n@example_handle | 行业动态周报\nMP_WXS_1234567890 | 示例公众号 | 技术简报`}
                      value={batchText}
                      onChange={(e) => setBatchText(e.target.value)}
                    />
                    {keptFailedHint && (
                      <div className="src-kept-hint">
                        已自动保留失败行在上方文本框中，修正后可直接再次点击「开始批量导入」。
                      </div>
                    )}
                    <div className="src-action-row">
                      <label className="src-check-row">
                        <input
                          type="checkbox"
                          checked={verifyBatch}
                          onChange={(e) => setVerifyBatch(e.target.checked)}
                        />
                        导入前校验链接可达性（博客 / Reddit / 公众号文章）
                      </label>
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={handleBatchImport}
                        disabled={batching}
                      >
                        {batching ? '正在校验并导入…' : '开始批量导入'}
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="src-hint-box">
                      支持标准 RSS <strong>.opml / .xml</strong>（仅博客，与「导出博客 OPML」互通）或{' '}
                      <strong>.json</strong> 完整备份（保留公众号 / X / 博客与全部办公别名）。
                    </div>
                    <div className="src-file-row">
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept=".opml,.xml,.json"
                        style={{ display: 'none' }}
                        onChange={handleSelectImportFile}
                      />
                      <button
                        type="button"
                        className="btn"
                        onClick={() => fileInputRef.current?.click()}
                      >
                        选择 OPML / JSON 文件
                      </button>
                      <span className="src-file-meta">
                        {importFileName
                          ? `${importFileName}（${Math.max(1, Math.round(importFileSize / 1024))} KB · ${importFileFormat.toUpperCase()}）`
                          : '尚未选择文件'}
                      </span>
                    </div>
                    <div className="src-action-row">
                      <label className="src-check-row">
                        <input
                          type="checkbox"
                          checked={verifyFile}
                          onChange={(e) => setVerifyFile(e.target.checked)}
                        />
                        导入前校验链接可达性（JSON 备份默认关闭以秒级恢复）
                      </label>
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={handleImportFile}
                        disabled={importingFile || !importFileContent}
                      >
                        {importingFile ? '导入中…' : '开始导入'}
                      </button>
                    </div>
                  </>
                )}

                {importReport && (addMode === 'batch' || addMode === 'file') && (
                  <div className="import-report">
                    <div className="import-report-summary">
                      <span>共 {importReport.total} 条</span>
                      <span className="status-pill is-added">新增 {importReport.added}</span>
                      <span className="status-pill is-skipped">跳过 {importReport.skipped}</span>
                      <span className="status-pill is-failed">失败 {importReport.failed}</span>
                    </div>
                    <div className="import-report-list scroll-y">
                      {importReport.items.map((item, idx) => (
                        <div className="import-report-item" key={`${item.line}-${idx}`}>
                          <span className="import-report-line">#{item.line}</span>
                          <span
                            className={`status-pill ${
                              item.status === 'added'
                                ? 'is-added'
                                : item.status === 'skipped'
                                  ? 'is-skipped'
                                  : 'is-failed'
                            }`}
                          >
                            {item.status === 'added'
                              ? '已新增'
                              : item.status === 'skipped'
                                ? '已跳过'
                                : '失败'}
                          </span>
                          <span className="import-report-name" title={item.raw}>
                            {item.name || item.raw}
                          </span>
                          <span className="import-report-reason">
                            {item.reason}
                            {item.warning ? `（${item.warning}）` : ''}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </>
          ) : tab === 'sync' ? (
            <>
              <div
                style={{
                  padding: '9px 12px',
                  borderRadius: 6,
                  background: '#f5f7fa',
                  border: '1px solid #e2e6ed',
                  fontSize: 12,
                  color: '#4e5969',
                  marginBottom: 14,
                  lineHeight: 1.6,
                }}
              >
                以下拉取策略与定时刷新仅作用于 <strong>独立博客 / X / Threads / Reddit</strong>。
                微信公众号严格保持手动按需触发，不会参与后台自动轮询。
              </div>

              <div className="form-grid">
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>单源拉取上限</label>
                  <select
                    className="select"
                    value={syncMaxItems}
                    onChange={(e) => setSyncMaxItems(e.target.value)}
                  >
                    <option value="5">每次最多 5 条（最快）</option>
                    <option value="10">每次最多 10 条（推荐）</option>
                    <option value="15">每次最多 15 条</option>
                    <option value="30">每次最多 30 条</option>
                  </select>
                </div>

                <div className="field" style={{ marginBottom: 0 }}>
                  <label>时间窗口（过滤旧文章）</label>
                  <select
                    className="select"
                    value={syncMaxAgeDays}
                    onChange={(e) => setSyncMaxAgeDays(e.target.value)}
                  >
                    <option value="7">近 7 天</option>
                    <option value="14">近 14 天</option>
                    <option value="30">近 30 天（推荐）</option>
                    <option value="90">近 90 天</option>
                    <option value="0">不限时间</option>
                  </select>
                </div>

                <div className="field" style={{ marginBottom: 0 }}>
                  <label>博客正文策略</label>
                  <select
                    className="select"
                    value={syncFulltextMode}
                    onChange={(e) =>
                      setSyncFulltextMode(e.target.value as BlogFulltextMode)
                    }
                  >
                    <option value="rss_only">仅 RSS 摘要（极速）</option>
                    <option value="smart">智能补全（摘要 &lt; 400 字回源）</option>
                    <option value="always">强制抓全文</option>
                  </select>
                </div>

                <div className="field" style={{ marginBottom: 0 }}>
                  <label>自动刷新周期（仅博客/X）</label>
                  <select
                    className="select"
                    value={autoSyncIntervalMin}
                    onChange={(e) => setAutoSyncIntervalMin(e.target.value)}
                  >
                    <option value="0">仅手动刷新（推荐）</option>
                    <option value="30">每 30 分钟</option>
                    <option value="60">每 1 小时</option>
                    <option value="180">每 3 小时</option>
                    <option value="360">每 6 小时</option>
                  </select>
                </div>
              </div>

              <div style={{ marginTop: 14 }}>
                <label className="src-check-row">
                  <input
                    type="checkbox"
                    checked={autoSyncOnStartup}
                    onChange={(e) => setAutoSyncOnStartup(e.target.checked)}
                  />
                  启动应用时在后台自动刷新一次博客/X（静默执行，不弹出遮挡窗口）
                </label>
              </div>

              <div
                style={{
                  marginTop: 12,
                  padding: '9px 12px',
                  borderRadius: 6,
                  background: '#f8fafc',
                  border: '1px solid #e2e8f0',
                  fontSize: 12,
                  color: '#64748b',
                  lineHeight: 1.65,
                }}
              >
                底层加速已默认启用：非公众号源 <strong>4 路并发拉取</strong>、博客{' '}
                <strong>ETag / Last-Modified 304 跳过</strong>、X{' '}
                <strong>Query ID 6 小时缓存</strong>，并支持在「订阅源管理」列表中点击单源刷新按钮按需刷新单个来源。
              </div>

              <div style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleSaveSyncSettings}
                  disabled={savingSyncSettings}
                >
                  {savingSyncSettings ? '保存中…' : '保存同步设置'}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={handleResetSyncSettings}
                  disabled={savingSyncSettings}
                >
                  恢复默认
                </button>
              </div>
            </>
          ) : tab === 'clip' ? (
            <>
              <div
                style={{
                  padding: '9px 12px',
                  borderRadius: 6,
                  background: '#f5f7fa',
                  border: '1px solid #e2e6ed',
                  fontSize: 12,
                  color: '#4e5969',
                  marginBottom: 12,
                  lineHeight: 1.6,
                }}
              >
                粘贴任意公开网页、独立博客、论坛单帖或公众号链接并留空正文，将自动抓取标题、结构化全文与配图清单；
                遇到 <code>linux.do</code> 等带 Cloudflare 验证的站点时，手动粘贴标题与正文摘录即可归档。
              </div>

              <div className="field">
                <label>来源平台</label>
                <select
                  className="select"
                  value={clipPlatform}
                  onChange={(e) => setClipPlatform(e.target.value)}
                >
                  <option value="clip">单篇精选剪藏（论坛 / 网页）</option>
                  <option value="wechat">微信公众号单篇补录</option>
                  <option value="blog">独立博客单篇</option>
                </select>
              </div>
              <div className="field">
                <label>原文链接</label>
                <input
                  className="input"
                  placeholder="https://example.com/article 或 https://mp.weixin.qq.com/s/..."
                  value={clipUrl}
                  onChange={(e) => setClipUrl(e.target.value)}
                />
              </div>
              <div className="form-grid">
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>标题（自动抓取时可留空）</label>
                  <input
                    className="input"
                    placeholder="留空则自动识别网页/文章标题"
                    value={clipTitle}
                    onChange={(e) => setClipTitle(e.target.value)}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>作者 / 来源（可选）</label>
                  <input
                    className="input"
                    placeholder="如 博客名 / 论坛名 / 公众号名"
                    value={clipAuthor}
                    onChange={(e) => setClipAuthor(e.target.value)}
                  />
                </div>
              </div>
              <div className="field" style={{ marginTop: 10 }}>
                <label>正文或摘录（自动抓取链接时请留空）</label>
                <textarea
                  className="textarea"
                  placeholder="粘贴正文段落，保存后立即写入本地 SQLite 并打开阅读。"
                  value={clipBody}
                  onChange={(e) => setClipBody(e.target.value)}
                />
              </div>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleSaveClip}
                disabled={savingClip}
              >
                {savingClip ? '正在抓取/保存…' : '保存并立即打开阅读'}
              </button>
            </>
          ) : tab === 'plugins' ? (
            <>
              <div className="ext-summary-strip">
                <div className="ext-summary-box">
                  <span className="ext-summary-label">已安装</span>
                  <span className="ext-summary-num">{installedPlugins.length}</span>
                </div>
                <div className="ext-summary-box">
                  <span className="ext-summary-label">已启用</span>
                  <span className="ext-summary-num">{enabledPluginCount}</span>
                </div>
                <div className="ext-summary-box">
                  <span className="ext-summary-label">目录可用</span>
                  <span className="ext-summary-num">{catalogPlugins.length}</span>
                </div>
              </div>

              <div className="ext-sec">
                <div className="ext-sec-hdr">
                  <span className="ext-sec-title">已安装插件</span>
                  <span className="ext-sec-hint">禁用保留配置，卸载彻底移除</span>
                </div>
                <div className="ext-card-list">
                  {installedPlugins.length === 0 ? (
                    <div className="ext-empty">
                      当前未安装任何扩展插件，阅读器处于纯净模式。可从下方目录随时安装。
                    </div>
                  ) : (
                    installedPlugins.map((p) => (
                      <div className="ext-card" key={p.id}>
                        <div className="ext-main">
                          <div className="ext-top">
                            <span className="ext-name">{p.name}</span>
                            <span className="ext-ver">v{p.version}</span>
                            <span className={`ext-pill ${p.source === 'local' ? 'local' : 'ok'}`}>
                              {p.source === 'local' ? '本地导入' : '官方离线包'}
                            </span>
                          </div>
                          <div className="ext-desc">{p.description}</div>
                          <div className="ext-meta">
                            {p.dir_hint}
                            {p.shortcut ? ` · 快捷键 ${p.shortcut.key}` : ''}
                          </div>
                        </div>
                        <div className="ext-actions">
                          {p.enabled && pluginHasSettings(p.id) && (
                            <button
                              type="button"
                              className="btn"
                              onClick={() => {
                                onClose();
                                openPluginPopover(p.id);
                              }}
                            >
                              配置
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn btn-danger-subtle"
                            onClick={() => handleAskUninstallPlugin(p)}
                          >
                            卸载
                          </button>
                          <button
                            type="button"
                            role="switch"
                            aria-checked={p.enabled}
                            title={p.enabled ? '禁用插件' : '启用插件'}
                            className={`lb-switch ${p.enabled ? 'on' : ''}`}
                            onClick={() => void handleTogglePlugin(p)}
                          />
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="ext-sec">
                <div className="ext-sec-hdr">
                  <span className="ext-sec-title">离线精选插件目录</span>
                  <span className="ext-sec-hint">随软件离线分发，点击即装</span>
                </div>
                <div className="ext-card-list">
                  {catalogPlugins.length === 0 ? (
                    <div className="ext-empty">目录中的官方离线插件均已安装</div>
                  ) : (
                    catalogPlugins.map((p) => (
                      <div className="ext-card" key={p.id}>
                        <div className="ext-main">
                          <div className="ext-top">
                            <span className="ext-name">{p.name}</span>
                            <span className="ext-ver">v{p.version}</span>
                            <span className="ext-pill">官方离线包</span>
                          </div>
                          <div className="ext-desc">{p.description}</div>
                          <div className="ext-meta">
                            {p.dir_hint}
                            {p.shortcut ? ` · 快捷键 ${p.shortcut.key}` : ''}
                          </div>
                        </div>
                        <div className="ext-actions">
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={pluginActionBusy}
                            onClick={() => void handleInstallPlugin(p)}
                          >
                            安装
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="ext-import-box">
                <div className="ext-import-top">
                  <div>
                    <div className="ext-sec-title">从本地导入插件包（免编译拓展）</div>
                    <div className="ext-sec-hint">
                      支持上传 .zip 插件包或含 main_js 的 JSON 文件，导入前会弹出信任确认
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <input
                      ref={pluginFileInputRef}
                      type="file"
                      accept=".zip,.json,application/json,application/zip"
                      style={{ display: 'none' }}
                      onChange={handlePickPluginFile}
                    />
                    <button
                      type="button"
                      className="btn"
                      onClick={() => pluginFileInputRef.current?.click()}
                    >
                      选择 .zip / .json
                    </button>
                  </div>
                </div>
                <div className="ext-import-code">
                  data/plugins/&lt;plugin-id&gt;/  ├── manifest.json   ├── main.js (ESM)   └── styles.css
                </div>
              </div>
            </>
          ) : (
            <>
              <div className="ext-sec">
                <div className="ext-sec-hdr">
                  <span className="ext-sec-title">已安装皮肤（切换后插件插槽自动同步）</span>
                  <span className="ext-sec-hint">{availableSkins.length} 套</span>
                </div>
                <div className="ext-card-list">
                  {availableSkins.map((skin) => {
                    const isCur = skin.id === activeSkinId;
                    const customRec = customSkins.find((c) => c.id === skin.id);
                    return (
                      <div
                        className={`ext-card ${isCur ? 'active-skin' : ''}`}
                        key={skin.id}
                      >
                        <div className="ext-main">
                          <div className="ext-top">
                            <span
                              className="ext-swatch"
                              style={{
                                background: skin.badge?.bg || '#475569',
                                color: skin.badge?.fg || '#ffffff',
                                border: skin.badge?.border
                                  ? `1px solid ${skin.badge.border}`
                                  : undefined,
                              }}
                            >
                              {skin.badge?.label || skin.name.slice(0, 1)}
                            </span>
                            <span className="ext-name">{skin.name}</span>
                            <span
                              className={`ext-pill ${skin.source === 'custom' ? 'local' : 'ok'}`}
                            >
                              {skin.source === 'custom' ? '主题包' : '内置结构皮肤'}
                            </span>
                            <span className="ext-pill">
                              {skin.colorScheme === 'dark' ? '暗色' : '浅色'}
                            </span>
                          </div>
                          <div className="ext-desc">{skin.description}</div>
                        </div>
                        <div className="ext-actions">
                          {customRec && (
                            <button
                              type="button"
                              className="btn btn-danger-subtle"
                              onClick={() => handleAskUninstallSkinPack(customRec)}
                            >
                              卸载
                            </button>
                          )}
                          <button
                            type="button"
                            className={`btn ${isCur ? '' : 'btn-primary'}`}
                            disabled={isCur}
                            onClick={() => onSwitchSkin(skin.id)}
                          >
                            {isCur ? '使用中' : '启用'}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {customSkinCatalog.length > 0 && (
                <div className="ext-sec">
                  <div className="ext-sec-hdr">
                    <span className="ext-sec-title">可安装的皮肤主题包（离线目录）</span>
                    <span className="ext-sec-hint">免编译热加载</span>
                  </div>
                  <div className="ext-card-list">
                    {customSkinCatalog.map((skin) => (
                      <div className="ext-card" key={skin.id}>
                        <div className="ext-main">
                          <div className="ext-top">
                            <span
                              className="ext-swatch"
                              style={{
                                background: skin.badge?.bg || '#475569',
                                color: skin.badge?.fg || '#ffffff',
                              }}
                            >
                              {skin.badge?.label || skin.name.slice(0, 1)}
                            </span>
                            <span className="ext-name">{skin.name}</span>
                            <span className="ext-pill">
                              {skin.colorScheme === 'dark' ? '暗色' : '浅色'}
                            </span>
                          </div>
                          <div className="ext-desc">{skin.description}</div>
                        </div>
                        <div className="ext-actions">
                          <button
                            type="button"
                            className="btn btn-primary"
                            disabled={skinActionBusy}
                            onClick={() => void handleInstallSkinPack(skin)}
                          >
                            安装
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="ext-import-box" style={{ marginBottom: 18 }}>
                <div className="ext-import-top">
                  <div>
                    <div className="ext-sec-title">导入自定义皮肤包（免编译）</div>
                    <div className="ext-sec-hint">
                      支持上传 .zip 或 manifest.json（含 cssVars），即可与内置皮肤共享全部插件
                    </div>
                  </div>
                  <input
                    ref={skinFileInputRef}
                    type="file"
                    accept=".zip,.json,application/json,application/zip"
                    style={{ display: 'none' }}
                    onChange={handlePickSkinFile}
                  />
                  <button
                    type="button"
                    className="btn"
                    disabled={skinActionBusy}
                    onClick={() => skinFileInputRef.current?.click()}
                  >
                    导入皮肤包
                  </button>
                </div>
                <div className="ext-import-code">
                  data/skins/&lt;skin-id&gt;/  ├── manifest.json   ├── theme.css   └── icon.png (可选)
                </div>
              </div>

              <div
                style={{
                  padding: '9px 12px',
                  borderRadius: 6,
                  background: '#f5f7fa',
                  border: '1px solid #e2e6ed',
                  fontSize: 12,
                  color: '#4e5969',
                  marginBottom: 14,
                  lineHeight: 1.6,
                }}
              >
                所有自定义标题与本地图标路径仅保存在 Git 忽略的 <code>data/</code> 目录中。
                桌面客户端将自动复用同一份配置同步窗口、任务栏、托盘与桌面快捷方式图标。
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 14,
                  marginBottom: 14,
                  flexWrap: 'wrap',
                }}
              >
                <img
                  src={apiUrl(
                    `/api/appearance/icon/${encodeURIComponent(editSkinId)}?v=${previewNonce}`,
                  )}
                  alt="当前皮肤图标预览"
                  width={48}
                  height={48}
                  style={{
                    borderRadius: 10,
                    border: '1px solid var(--border)',
                    background: '#fff',
                    objectFit: 'contain',
                    flexShrink: 0,
                  }}
                />
                <div className="field" style={{ marginBottom: 0, flex: 1, minWidth: 200 }}>
                  <label>选择要定制的皮肤</label>
                  <select
                    className="select"
                    value={editSkinId}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setEditSkinId(nextId);
                      syncOverrideDraft(nextId, settings.skin_overrides);
                    }}
                  >
                    {availableSkins.map((skin) => (
                      <option key={skin.id} value={skin.id}>
                        {skin.name}（{skin.id}）
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="field">
                <label>自定义窗口标题（正常状态，留空使用默认）</label>
                <input
                  className="input"
                  placeholder="例如：收件箱 - 办公邮件"
                  value={ovAppTitle}
                  onChange={(e) => setOvAppTitle(e.target.value)}
                />
              </div>

              <div className="field">
                <label>自定义老板键标题（按 ESC 时显示，留空使用默认）</label>
                <input
                  className="input"
                  placeholder="例如：2026 Q4 项目排期.docx"
                  value={ovBossTitle}
                  onChange={(e) => setOvBossTitle(e.target.value)}
                />
              </div>

              <div className="field">
                <label>本地自定义图标路径（桌面客户端支持 .ico / .png，≤ 2 MB；浏览器亦支持 .svg）</label>
                <input
                  className="input"
                  placeholder="例如：D:\Icons\my_office.ico（留空使用内置原创图标）"
                  value={ovIconPath}
                  onChange={(e) => setOvIconPath(e.target.value)}
                />
              </div>

              <div
                style={{
                  marginTop: 18,
                  paddingTop: 14,
                  borderTop: '1px solid var(--border, #e5e7eb)',
                }}
              >
                <div
                  style={{
                    fontSize: 13,
                    fontWeight: 600,
                    marginBottom: 10,
                    color: '#1e293b',
                  }}
                >
                  桌面客户端行为与快捷方式
                </div>

                <div className="field">
                  <label>桌面快捷方式名称（切皮肤时保持固定，仅原地替换图标防止位置乱跳）</label>
                  <input
                    className="input"
                    placeholder="办公助手"
                    value={shortcutName}
                    onChange={(e) => setShortcutName(e.target.value)}
                  />
                </div>

                <div className="field">
                  <label>点击窗口右上角关闭按钮（×）时</label>
                  <select
                    className="select"
                    value={closeBehavior}
                    onChange={(e) => setCloseBehavior(e.target.value as CloseBehavior)}
                  >
                    <option value="ask">每次弹窗询问</option>
                    <option value="tray">隐藏到系统托盘</option>
                    <option value="exit">直接退出程序</option>
                  </select>
                </div>

                <label
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 8,
                    fontSize: 12.5,
                    color: '#334155',
                    cursor: 'pointer',
                    marginBottom: 10,
                    userSelect: 'none',
                  }}
                >
                  <input
                    type="checkbox"
                    checked={syncShortcut}
                    onChange={(e) => setSyncShortcut(e.target.checked)}
                  />
                  切换皮肤或更新自定义图标时自动同步桌面快捷方式图标
                </label>

                <div
                  style={{
                    padding: '8px 10px',
                    borderRadius: 6,
                    background: '#f8fafc',
                    border: '1px solid #e2e8f0',
                    fontSize: 12,
                    color: '#475569',
                    lineHeight: 1.6,
                    marginBottom: 10,
                  }}
                >
                  全局老板键：<code>Alt+Q</code> 可一键隐藏或唤起主窗口；窗口内按{' '}
                  <code>Esc</code> 切换伪装页面。
                  {desktopMode && shortcutStatus && (
                    <div style={{ marginTop: 4 }}>
                      当前桌面状态：
                      {shortcutStatus.exists
                        ? `已关联「${shortcutStatus.name}.lnk」`
                        : '尚未在桌面创建快捷方式'}
                    </div>
                  )}
                </div>

                {desktopMode && (
                  <button
                    type="button"
                    className="btn"
                    onClick={handleCreateOrRefreshShortcut}
                    disabled={syncingShortcut}
                    style={{ marginBottom: 4 }}
                  >
                    {syncingShortcut ? '同步中…' : '创建 / 刷新桌面快捷方式'}
                  </button>
                )}
              </div>

              <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleSaveAppearance}
                  disabled={savingAppearance}
                >
                  {savingAppearance ? '保存中…' : '保存外观与桌面配置'}
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={handleResetAppearance}
                  disabled={savingAppearance}
                >
                  恢复默认
                </button>
              </div>
            </>
          )}
        </div>

        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            完成
          </button>
        </div>
      </div>

      {deleteTarget && (
        <div
          className="modal-mask confirm-mask"
          role="dialog"
          aria-modal="true"
          aria-label="确认删除订阅源"
          onClick={(e) => {
            if (e.target === e.currentTarget && !deleting) setDeleteTarget(null);
          }}
        >
          <div className="modal-card" style={{ maxWidth: 420 }}>
            <div className="modal-hdr">
              <span className="modal-title">确认删除订阅源</span>
              <button
                className="modal-close"
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                aria-label="取消"
              >
                <IconClose />
              </button>
            </div>
            <div
              className="modal-body"
              style={{ fontSize: 13, lineHeight: 1.65, color: '#334155' }}
            >
              <p style={{ margin: '0 0 8px' }}>
                确定要移除订阅源{' '}
                <strong style={{ color: '#0f172a' }}>{deleteTarget.name}</strong>{' '}
                <span className="tag-muted" style={{ marginLeft: 4 }}>
                  {platformLabel(deleteTarget.platform)}
                </span>{' '}
                吗？
              </p>
              {deleteTarget.article_count > 0 ? (
                <div className="confirm-note">
                  该订阅源下缓存的 <strong>{deleteTarget.article_count}</strong>{' '}
                  篇本地文章（含已读与标星状态）也将一并清除，且无法撤销。
                </div>
              ) : (
                <p style={{ margin: 0, color: '#64748b', fontSize: 12.5 }}>
                  该订阅源目前没有本地缓存文章；移除后可随时重新添加。
                </p>
              )}
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
              >
                取消
              </button>
              <button
                type="button"
                className="btn btn-danger-subtle"
                disabled={deleting}
                onClick={() => void confirmDeleteSource()}
              >
                {deleting ? '删除中…' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      )}

      {confirmState && (
        <div
          className="modal-mask confirm-mask"
          role="dialog"
          aria-modal="true"
          aria-label={confirmState.title}
          onClick={(e) => {
            if (e.target === e.currentTarget && !confirmBusy) setConfirmState(null);
          }}
        >
          <div className="modal-card" style={{ maxWidth: 440 }}>
            <div className="modal-hdr">
              <span className="modal-title">{confirmState.title}</span>
              <button
                className="modal-close"
                type="button"
                disabled={confirmBusy}
                onClick={() => setConfirmState(null)}
                aria-label="取消"
              >
                <IconClose />
              </button>
            </div>
            <div className="modal-body" style={{ fontSize: 13, lineHeight: 1.65 }}>
              {confirmState.body}
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn"
                disabled={confirmBusy}
                onClick={() => setConfirmState(null)}
              >
                取消
              </button>
              <button
                type="button"
                className={`btn ${confirmState.danger ? 'btn-danger-subtle' : 'btn-primary'}`}
                disabled={confirmBusy}
                onClick={async () => {
                  setConfirmBusy(true);
                  try {
                    await confirmState.onOk();
                    setConfirmState(null);
                  } catch (err) {
                    setErrorMsg(err instanceof Error ? err.message : String(err));
                    setConfirmState(null);
                  } finally {
                    setConfirmBusy(false);
                  }
                }}
              >
                {confirmBusy ? '处理中…' : confirmState.okLabel}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
