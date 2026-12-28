import React, { useEffect, useState } from 'react';
import { api, apiUrl } from '../api';
import {
  createOrUpdateDesktopShortcut,
  getDesktopShortcutStatus,
  isDesktopApp,
  syncCloseBehavior,
  type DesktopShortcutStatus,
} from '../desktop';
import type { SkinMeta } from '../skins/types';
import type { Article, CloseBehavior, Platform, Settings, SkinOverride, Source } from '../types';
import { platformLabel, sourceStrategyText } from '../utils/format';
import { IconClose, IconTrash } from './Icons';

type ManageTab = 'sources' | 'clip' | 'appearance';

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
  onSettingsUpdated,
  onClose,
  onSourcesChanged,
  onClipCreated,
  onToast,
}) => {
  const [tab, setTab] = useState<ManageTab>(initialTab);
  const [aliasDrafts, setAliasDrafts] = useState<Record<string, string>>({});

  // Add source form
  const [newPlatform, setNewPlatform] = useState<Platform>('blog');
  const [newName, setNewName] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newAlias, setNewAlias] = useState('');
  const [adding, setAdding] = useState(false);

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

  const [errorMsg, setErrorMsg] = useState('');

  const syncOverrideDraft = (skinId: string, rawOverrides?: string) => {
    const map = parseOverrides(rawOverrides);
    const cur = map[skinId] || {};
    setOvAppTitle(cur.app_title || '');
    setOvBossTitle(cur.boss_title || '');
    setOvIconPath(cur.icon_path || '');
  };

  useEffect(() => {
    if (open) {
      setTab(initialTab);
      setErrorMsg('');
      const drafts: Record<string, string> = {};
      sources.forEach((s) => {
        drafts[s.id] = s.alias;
      });
      setAliasDrafts(drafts);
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
      if (desktopMode) {
        void getDesktopShortcutStatus(nextShortcutName).then((st) => {
          setShortcutStatus(st);
        });
      }
      setPreviewNonce((n) => n + 1);
    }
  }, [
    open,
    initialTab,
    sources,
    activeSkinId,
    settings.skin_overrides,
    settings.desktop_shortcut_name,
    settings.sync_desktop_shortcut,
    settings.close_behavior,
    desktopMode,
  ]);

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

  const removeSource = async (src: Source) => {
    try {
      await api.deleteSource(src.id);
      await onSourcesChanged();
      onToast(`已移除订阅源「${src.name}」`);
    } catch (err) {
      onToast(`删除失败: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleAddSource = async () => {
    setErrorMsg('');
    if (!newName.trim() && !newUrl.trim()) {
      setErrorMsg('请至少填写名称/账号或链接');
      return;
    }
    setAdding(true);
    try {
      await api.createSource({
        platform: newPlatform,
        name: newName.trim(),
        url: newUrl.trim(),
        alias: newAlias.trim(),
      });
      setNewName('');
      setNewUrl('');
      setNewAlias('');
      await onSourcesChanged();
      onToast('已添加订阅源');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setAdding(false);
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
                <a
                  className="btn"
                  href={apiUrl('/api/opml')}
                  download="lookbusy-reader-subscriptions.opml"
                >
                  导出博客 OPML
                </a>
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
                      <th style={{ width: 34 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {sources.map((s) => (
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
                        <td style={{ textAlign: 'center' }}>
                          <button
                            type="button"
                            className="btn-danger-ghost"
                            title="删除订阅源"
                            onClick={() => removeSource(s)}
                          >
                            <IconTrash size="sm" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12 }}>
                <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>新增订阅源</div>
                <div className="form-grid">
                  <select
                    className="select"
                    value={newPlatform}
                    onChange={(e) => setNewPlatform(e.target.value as Platform)}
                  >
                    <option value="blog">RSS / 独立博客（自动发现 Feed）</option>
                    <option value="x">X 账号（Guest 模式）</option>
                    <option value="threads">Threads 账号（免登）</option>
                    <option value="reddit">Reddit 子版块（原生 RSS）</option>
                    <option value="wechat">微信公众号（粘贴任意文章链接或 MP_WXS_*）</option>
                  </select>
                  <input
                    className="input"
                    placeholder="名称或 @handle（可选）"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                  />
                  <input
                    className="input"
                    placeholder="博客网址 / RSS / 主页 / 公众号文章链接"
                    value={newUrl}
                    onChange={(e) => setNewUrl(e.target.value)}
                  />
                  <input
                    className="input"
                    placeholder="办公别名（可选）"
                    value={newAlias}
                    onChange={(e) => setNewAlias(e.target.value)}
                  />
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleAddSource}
                  disabled={adding}
                >
                  {adding ? '添加中…' : '添加到列表'}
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
          ) : (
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
                所有自定义标题与本地图标路径仅保存在 Git 忽略的 <code>data/</code> 目录中。
                浏览器模式下立即生效于标签页标题与图标；阶段二桌面客户端将自动复用同一份配置同步窗口、任务栏、托盘与桌面快捷方式图标。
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
    </div>
  );
};
