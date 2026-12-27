import React, { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import type { SyncItemResult, WeChatStatus } from '../types';
import { IconClose, IconRefresh } from './Icons';

interface WeChatSyncModalProps {
  open: boolean;
  wechatCount: number;
  lastSyncText: string;
  onClose: () => void;
  onSynced: (added: number) => Promise<void>;
  onToast: (msg: string) => void;
}

export const WeChatSyncModal: React.FC<WeChatSyncModalProps> = ({
  open,
  wechatCount,
  lastSyncText,
  onClose,
  onSynced,
  onToast,
}) => {
  const [status, setStatus] = useState<WeChatStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [results, setResults] = useState<SyncItemResult[]>([]);
  const [errorMsg, setErrorMsg] = useState('');

  const [qrMode, setQrMode] = useState(false);
  const [qrImage, setQrImage] = useState('');
  const [qrMessage, setQrMessage] = useState('');
  const [qrLoading, setQrLoading] = useState(false);
  const pollRef = useRef<number | null>(null);

  const stopPolling = () => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  };

  useEffect(() => {
    if (!open) {
      stopPolling();
      setQrMode(false);
      setQrImage('');
      setQrMessage('');
      setErrorMsg('');
      setResults([]);
      return;
    }
    let cancelled = false;
    setChecking(true);
    api
      .wechatStatus()
      .then((st) => {
        if (cancelled) return;
        setStatus(st);
        if (!st.valid) setQrMode(true);
      })
      .catch((err) => {
        if (cancelled) return;
        setStatus({ valid: false, vid: '', saved_at: '', detail: String(err.message || err) });
      })
      .finally(() => {
        if (!cancelled) setChecking(false);
      });

    return () => {
      cancelled = true;
      stopPolling();
    };
  }, [open]);

  if (!open) return null;

  const startQr = async () => {
    stopPolling();
    setQrMode(true);
    setQrLoading(true);
    setErrorMsg('');
    setQrMessage('正在向微信读书请求本地二维码…');
    try {
      const res = await api.startWechatQR();
      setQrImage(res.qr_image);
      setQrMessage(res.message);
      pollRef.current = window.setInterval(async () => {
        try {
          const p = await api.pollWechatQR(res.session_id);
          setQrMessage(p.message);
          if (p.status === 'success') {
            stopPolling();
            setQrMode(false);
            setStatus({
              valid: true,
              vid: p.vid,
              saved_at: '刚刚',
              detail: '扫码成功，会话已保存在本机 data/.secrets/',
            });
            onToast('微信读书扫码登录成功');
          } else if (p.status === 'expired' || p.status === 'error' || p.status === 'not_found') {
            stopPolling();
            setErrorMsg(p.message);
          }
        } catch {
          // ignore transient poll hiccup
        }
      }, 2000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setQrLoading(false);
    }
  };

  const runPull = async () => {
    setSyncing(true);
    setErrorMsg('');
    setResults([]);
    try {
      const res = await api.sync('wechat');
      if (res.need_login) {
        setStatus({ valid: false, vid: '', saved_at: '', detail: res.error || '会话已失效' });
        setErrorMsg(res.error || '会话已失效，请重新扫码');
        setQrMode(true);
        return;
      }
      if (!res.ok) {
        setErrorMsg(res.error || '同步失败');
        return;
      }
      setResults(res.results || []);
      await onSynced(res.added_total);
      onToast(`公众号同步完成：新增 ${res.added_total} 篇纯文`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div
      className="modal-mask"
      role="dialog"
      aria-modal="true"
      aria-label="同步微信公众号"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card">
        <div className="modal-hdr">
          <span className="modal-title">同步微信公众号（按需直连 · 纯文本）</span>
          <button className="modal-close" type="button" onClick={onClose} aria-label="关闭">
            <IconClose />
          </button>
        </div>

        <div className="modal-body">
          {checking ? (
            <div className="status-box">
              <span>正在直连校验微信读书网页版会话…</span>
            </div>
          ) : (
            <div className={`status-box ${status?.valid ? '' : 'warn'}`}>
              <div>
                <div style={{ fontWeight: 600, color: '#1f2329', marginBottom: 3 }}>
                  {status?.valid ? '微信读书网页版会话正常' : '需要扫码登录微信读书网页版'}
                </div>
                <div style={{ fontSize: 12, color: '#605e5c' }}>
                  {status?.valid
                    ? `已关注 ${wechatCount} 个公众号 · ${lastSyncText}${status.vid ? ` · VID ${status.vid}` : ''}`
                    : status?.detail || '尚未保存有效的本地会话'}
                </div>
              </div>
              <span className="tag-muted">直连免代理</span>
            </div>
          )}

          {!qrMode ? (
            <>
              <p style={{ fontSize: 12.5, color: '#605e5c', lineHeight: 1.65, margin: '12px 0 0' }}>
                公众号不会后台自动轮询，点击下方按钮时才按需直连拉取一次纯文本；正文默认不下载图片，多图文章可在阅读页按需点击「临时显示配图」。
              </p>
              <div style={{ marginTop: 12 }}>
                <button
                  type="button"
                  className="btn"
                  onClick={startQr}
                  disabled={syncing || qrLoading}
                >
                  重新扫码登录
                </button>
              </div>
            </>
          ) : (
            <div className="qr-box" style={{ marginTop: 14 }}>
              {qrImage ? (
                <div className="qr-img-wrap">
                  <img src={qrImage} alt="微信读书登录二维码" />
                </div>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={startQr}
                  disabled={qrLoading}
                >
                  {qrLoading ? '生成中…' : '生成本地扫码二维码'}
                </button>
              )}
              <div style={{ fontSize: 13, fontWeight: 600, color: '#1f2329' }}>
                {qrMessage || '请使用微信扫一扫登录微信读书网页版'}
              </div>
              <div style={{ fontSize: 12, color: '#646a73', maxWidth: 360, lineHeight: 1.6 }}>
                无需安装微信读书 App；二维码由本地后端直接生成，Cookie 仅保存在本机{' '}
                <code>data/.secrets/</code>。
              </div>
            </div>
          )}

          {errorMsg && (
            <div
              style={{
                marginTop: 12,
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

          {results.length > 0 && (
            <div className="sync-report">
              {results.map((r) => (
                <div className="sync-report-row" key={r.source_id}>
                  <span>
                    {r.name}
                    {r.mode ? ` · ${r.mode}` : ''}
                  </span>
                  <span>
                    {r.ok ? `拉取 ${r.fetched} · 新增 ${r.added}` : `失败: ${r.error}`}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="modal-foot">
          <button type="button" className="btn" onClick={onClose}>
            关闭
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={runPull}
            disabled={syncing || checking || !status?.valid}
          >
            {syncing && <IconRefresh size="sm" className="spin" />}
            {syncing ? '正在拉取…' : `立即拉取 ${wechatCount} 个公众号`}
          </button>
        </div>
      </div>
    </div>
  );
};
