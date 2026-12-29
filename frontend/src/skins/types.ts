import type React from 'react';
import type { Article, Source } from '../types';

export interface SkinBadgeMeta {
  bg: string;
  fg?: string;
  label: string;
  border?: string;
}

export interface SkinMeta {
  id: string;
  name: string;
  shortLabel: string;
  description: string;
  order?: number;
  colorScheme: 'light' | 'dark';
  badge: SkinBadgeMeta;
  source?: 'builtin' | 'custom';
  baseLayout?: string;
}

export interface ReaderTypography {
  fontSize: '15.5' | '17' | '19';
  fontFamily: 'sans' | 'serif';
}

export type ManageTab = 'sources' | 'sync' | 'clip' | 'plugins' | 'appearance';

export interface SkinProps {
  articles: Article[];
  sources: Source[];
  sourceMap: Record<string, Source>;
  selectedArticle: Article | null;
  selectedId: string | null;
  search: string;
  aliasMode: boolean;
  syncingNonWechat: boolean;
  syncProgressText?: string;
  rssSyncText: string;
  wxSyncText: string;
  availableSkins: SkinMeta[];
  activeSkinId: string;
  activeSkinMeta: SkinMeta;
  mobileReading: boolean;
  zenMode: boolean;
  isFullscreen: boolean;
  readerTypography: ReaderTypography;
  modalOpen: boolean;
  bossKey: boolean;
  scrollPercent: number;
  onMobileReadingChange: (reading: boolean) => void;
  onSelectArticle: (id: string, openMobileReader?: boolean) => void;
  onToggleStar: (article: Article) => void;
  onToggleRead: (article: Article) => void;
  onCopyText: (article: Article) => void;
  onMarkAllRead: (ids: string[]) => void;
  onSearchChange: (value: string) => void;
  onSyncNonWechat: () => void;
  onOpenWeChatModal: () => void;
  onOpenManageModal: (tab: ManageTab) => void;
  onToggleAlias: () => void;
  onSwitchSkin: (skinId: string) => void;
  onToggleBossKey: () => void;
  onToggleZen: () => void;
  onToggleFullscreen: () => void;
  onOpenTypography: () => void;
  onReaderScrollProgress: (pct: number) => void;
  onVisibleArticlesChange: (ids: string[]) => void;
  onToggleSidebarRef?: React.MutableRefObject<(() => void) | null>;
}

export interface BossKeyProps {
  onDismiss: () => void;
}

export interface SkinDefinition {
  meta: SkinMeta;
  getDocumentTitle: (unreadCount: number, bossKey: boolean) => string;
  getFaviconSvg: () => string;
  Component: React.FC<SkinProps>;
  BossKeyComponent: React.FC<BossKeyProps>;
}
