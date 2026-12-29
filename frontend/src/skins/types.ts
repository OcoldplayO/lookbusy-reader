import type React from 'react';
import type { Article, Source } from '../types';

export interface SkinMeta {
  id: string;
  name: string;
  shortLabel: string;
  description: string;
  order?: number;
}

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
  mobileReading: boolean;
  onMobileReadingChange: (reading: boolean) => void;
  onSelectArticle: (id: string, openMobileReader?: boolean) => void;
  onToggleStar: (article: Article) => void;
  onToggleRead: (article: Article) => void;
  onCopyText: (article: Article) => void;
  onMarkAllRead: (ids: string[]) => void;
  onSearchChange: (value: string) => void;
  onSyncNonWechat: () => void;
  onOpenWeChatModal: () => void;
  onOpenManageModal: (tab: 'sources' | 'sync' | 'clip' | 'appearance') => void;
  onToggleAlias: () => void;
  onSwitchSkin: (skinId: string) => void;
  onToggleBossKey: () => void;
  onVisibleArticlesChange: (ids: string[]) => void;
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
