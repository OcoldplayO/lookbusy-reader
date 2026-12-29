import { invoke } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';
import type { CloseBehavior } from './types';

export interface DesktopAppearancePayload {
  skinId: string;
  title: string;
  tooltip?: string;
  customIconPath?: string;
  syncDesktopShortcut?: boolean;
  desktopShortcutName?: string;
}

export interface DesktopShortcutStatus {
  exists: boolean;
  name: string;
  path: string;
}

export function isDesktopApp(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
}

export async function openExternalUrl(url: string): Promise<void> {
  if (!url) return;
  if (!isDesktopApp()) {
    window.open(url, '_blank', 'noopener,noreferrer');
    return;
  }
  await invoke('open_external_url', { url });
}

export async function syncDesktopAppearance(
  payload: DesktopAppearancePayload,
): Promise<void> {
  if (!isDesktopApp()) return;
  try {
    await invoke('sync_desktop_appearance', { payload });
  } catch (err) {
    console.warn('[desktop] syncDesktopAppearance failed:', err);
  }
}

export async function createOrUpdateDesktopShortcut(payload: {
  skinId: string;
  customIconPath?: string;
  shortcutName: string;
}): Promise<DesktopShortcutStatus | null> {
  if (!isDesktopApp()) return null;
  return await invoke<DesktopShortcutStatus>('create_or_update_desktop_shortcut', {
    payload,
  });
}

export async function getDesktopShortcutStatus(
  shortcutName: string,
): Promise<DesktopShortcutStatus | null> {
  if (!isDesktopApp()) return null;
  try {
    return await invoke<DesktopShortcutStatus>('get_desktop_shortcut_status', {
      shortcutName,
    });
  } catch {
    return null;
  }
}

export async function syncCloseBehavior(behavior: CloseBehavior): Promise<void> {
  if (!isDesktopApp()) return;
  try {
    await invoke('set_close_behavior', { behavior });
  } catch (err) {
    console.warn('[desktop] syncCloseBehavior failed:', err);
  }
}

export async function executeCloseAction(action: 'tray' | 'exit'): Promise<void> {
  if (!isDesktopApp()) return;
  await invoke('execute_close_action', { action });
}

export async function setWindowFullscreen(fullscreen: boolean): Promise<boolean> {
  if (isDesktopApp()) {
    return await invoke<boolean>('set_window_fullscreen', { fullscreen });
  }
  if (fullscreen) {
    if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
    }
    return Boolean(document.fullscreenElement);
  }
  if (document.fullscreenElement && document.exitFullscreen) {
    await document.exitFullscreen();
  }
  return Boolean(document.fullscreenElement);
}

export async function isWindowFullscreen(): Promise<boolean> {
  if (isDesktopApp()) {
    try {
      return await invoke<boolean>('is_window_fullscreen');
    } catch {
      return false;
    }
  }
  return Boolean(document.fullscreenElement);
}

export async function subscribeDesktopEvents(handlers: {
  onCloseRequested?: () => void;
  onSwitchSkin?: (skinId: string) => void;
  onToggleBossKey?: () => void;
}): Promise<() => void> {
  if (!isDesktopApp()) return () => {};

  const unlisteners: UnlistenFn[] = [];
  if (handlers.onCloseRequested) {
    unlisteners.push(
      await listen('lookbusy://close-requested', () => {
        handlers.onCloseRequested?.();
      }),
    );
  }
  if (handlers.onSwitchSkin) {
    unlisteners.push(
      await listen<string>('lookbusy://switch-skin', (event) => {
        if (event.payload) handlers.onSwitchSkin?.(event.payload);
      }),
    );
  }
  if (handlers.onToggleBossKey) {
    unlisteners.push(
      await listen('lookbusy://toggle-boss-key', () => {
        handlers.onToggleBossKey?.();
      }),
    );
  }

  return () => {
    unlisteners.forEach((fn) => fn());
  };
}
