import React from 'react';
import type { SyncTaskItemStatus, SyncTaskStatus } from '../types';
import { platformLabel } from '../utils/format';
import { IconClose, IconRefresh } from './Icons';

interface SyncProgressModalProps {
  open: boolean;
  task: SyncTaskStatus | null;
  aliasMode: boolean;
  onClose: () => void;
  onCancel: () => void;
  onRetryFailed: (failedIds: string[]) => void;
}

const STATUS_BADGE_LABEL: Record<SyncTaskItemStatus, string> = {
  waiting: '等待中',
  running: '拉取中',
  ok: '完成',
  skip: '304跳过',
  error: '失败',
  cancelled: '已取消',
};

function formatDuration(ms: number): string {
  if (!ms || ms <= 0) return '—';
  return `${(ms / 1000).toFixed(1)}s`;
}

function getModalTitle(task: SyncTaskStatus | null): string {
  if (!task || task.status === 'idle') return '同步进度';
  if (task.running) return task.cancelling ? '正在取消同步…' : '正在同步订阅源';
  if (task.status === 'cancelled') return '同步已取消';
  if (task.status === 'ok') return '同步完成';
  if (task.status === 'partial') return '同步部分失败';
  return '同步失败';
}

export const SyncProgressModal: React.FC<SyncProgressModalProps> = ({
  open,
  task,
  aliasMode,
  onClose,
  onCancel,
  onRetryFailed,
}) => {
  if (!open || !task) return null;

  const total = Math.max(0, task.total || task.items.length);
  const completed = Math.min(total, task.completed || 0);
  const pct = total > 0 ? Math.round((completed / total) * 100) : task.running ? 15 : 100;
  const failedIds = task.items
    .filter((it) => it.status === 'error')
    .map((it) => it.source_id);

  const stateClass = task.running
    ? 'is-running'
    : task.status === 'ok'
      ? 'is-ok'
      : task.status === 'cancelled'
        ? 'is-cancelled'
        : 'is-error';

  const summaryParts: string[] = [];
  if (task.running) {
    summaryParts.push(`已完成 ${completed} / ${total}`);
    if (task.added_total > 0) summaryParts.push(`新增 ${task.added_total} 条`);
  } else if (total === 0) {
    summaryParts.push('当前没有可同步的非公众号订阅源');
  } else {
    summaryParts.push(`成功 ${task.ok_count + task.skipped_count} / ${total}`);
    if (task.added_total > 0) summaryParts.push(`新增 ${task.added_total} 条`);
    if (task.skipped_count > 0) summaryParts.push(`304 跳过 ${task.skipped_count}`);
    if (task.failed_count > 0) summaryParts.push(`失败 ${task.failed_count}`);
    if (task.cancelled_count > 0) summaryParts.push(`已取消 ${task.cancelled_count}`);
  }

  return (
    <div
      className="modal-mask"
      role="dialog"
      aria-modal="true"
      aria-label="同步进度详情"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card sync-modal-card">
        <div className="modal-hdr">
          <span className="modal-title" style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
            {task.running && <IconRefresh size="sm" className="spin" />}
            {getModalTitle(task)}
          </span>
          <button
            className="modal-close"
            type="button"
            onClick={onClose}
            aria-label={task.running ? '后台运行' : '关闭'}
            title={task.running ? '后台运行（可再次点击顶栏刷新按钮查看进度）' : '关闭'}
          >
            <IconClose />
          </button>
        </div>

        <div className="modal-body sync-modal-body">
          <div className={`sync-modal-summary ${stateClass}`}>
            <div className="sync-modal-summary-top">
              <span>{summaryParts.join(' · ')}</span>
              <span className="sync-modal-timer">{(task.elapsed_ms / 1000).toFixed(1)}s</span>
            </div>
            <div className="sync-modal-pbar">
              <div
                className={`sync-modal-pbar-fill ${stateClass}`}
                style={{ width: `${Math.max(task.running ? 4 : 0, Math.min(100, pct))}%` }}
              />
            </div>
            {task.error && !task.running && (
              <div className="sync-modal-err-banner">{task.error}</div>
            )}
          </div>

          <div className="sync-modal-list-wrap">
            {task.items.length === 0 ? (
              <div className="sync-modal-empty">
                请先在「源管理」中添加或启用独立博客、X、Threads 或 Reddit 订阅源。
              </div>
            ) : (
              <div className="sync-source-rows scroll-y">
                {task.items.map((it) => {
                  const displayName = aliasMode ? it.alias || it.name : it.name;
                  const detailClass =
                    it.status === 'error'
                      ? 'err'
                      : it.status === 'skip'
                        ? 'skip'
                        : '';
                  return (
                    <div className="sync-source-row" key={it.source_id}>
                      <span className={`s-badge ${it.status}`}>
                        {STATUS_BADGE_LABEL[it.status]}
                      </span>
                      <span className={`plat-tag ${it.platform}`}>
                        {platformLabel(it.platform)}
                      </span>
                      <span className="sync-source-name" title={displayName}>
                        {displayName}
                      </span>
                      <span
                        className={`sync-source-detail ${detailClass}`}
                        title={it.error || it.detail}
                      >
                        {it.detail || (it.status === 'waiting' ? '等待调度…' : '—')}
                      </span>
                      <span className="sync-source-time">
                        {it.status === 'waiting' || it.status === 'running'
                          ? '—'
                          : formatDuration(it.elapsed_ms)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        <div className="modal-foot">
          {task.running ? (
            <>
              <button
                type="button"
                className="btn btn-danger-subtle"
                disabled={task.cancelling}
                onClick={onCancel}
              >
                {task.cancelling ? '正在取消…' : '取消同步'}
              </button>
              <button type="button" className="btn btn-primary" onClick={onClose}>
                后台运行
              </button>
            </>
          ) : (
            <>
              {failedIds.length > 0 && (
                <button
                  type="button"
                  className="btn btn-danger-subtle"
                  onClick={() => onRetryFailed(failedIds)}
                >
                  重试失败源（{failedIds.length}）
                </button>
              )}
              <button type="button" className="btn btn-primary" onClick={onClose}>
                完成
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
