import React from 'react';

interface IconProps {
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}

function cls(size: 'sm' | 'md' | 'lg' = 'md', extra = '') {
  const s = size === 'sm' ? 'ico ico-sm' : size === 'lg' ? 'ico ico-lg' : 'ico';
  return extra ? `${s} ${extra}` : s;
}

export const IconMenu: React.FC<IconProps> = ({ size = 'lg', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M4 6h16M4 12h16M4 18h16" />
  </svg>
);

export const IconWaffle: React.FC<IconProps> = ({ size = 'md', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24" style={{ fill: 'currentColor', stroke: 'none' }}>
    <circle cx="5" cy="5" r="1.7" /><circle cx="12" cy="5" r="1.7" /><circle cx="19" cy="5" r="1.7" />
    <circle cx="5" cy="12" r="1.7" /><circle cx="12" cy="12" r="1.7" /><circle cx="19" cy="12" r="1.7" />
    <circle cx="5" cy="19" r="1.7" /><circle cx="12" cy="19" r="1.7" /><circle cx="19" cy="19" r="1.7" />
  </svg>
);

export const IconSearch: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <circle cx="11" cy="11" r="7" />
    <path d="M20 20l-3.5-3.5" />
  </svg>
);

export const IconRefresh: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M21 12a9 9 0 1 1-2.64-6.36" />
    <path d="M21 3v6h-6" />
  </svg>
);

export const IconMail: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" />
    <path d="M22 7l-10 6L2 7" />
  </svg>
);

export const IconShield: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M12 3l7 4v5c0 4.5-3 8-7 9-4-1-7-4.5-7-9V7l7-4z" />
  </svg>
);

export const IconSettings: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.2.6.76 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
  </svg>
);

export const IconLayout: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <path d="M9 4v16" />
  </svg>
);

export const IconEyeOff: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M3 3l18 18" />
    <path d="M10.58 10.58A3 3 0 0 0 13.42 13.42" />
    <path d="M9.88 5.09A10.94 10.94 0 0 1 12 5c5 0 9 3.5 10 7a11.8 11.8 0 0 1-2.16 3.58" />
    <path d="M6.61 6.61A11.8 11.8 0 0 0 2 12c1 3.5 5 7 10 7 1.38 0 2.7-.24 3.9-.68" />
  </svg>
);

export const IconPlus: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const IconCheck: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M20 6L9 17l-5-5" />
  </svg>
);

export const IconFilter: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M4 6h16M7 12h10M10 18h4" />
  </svg>
);

export const IconInbox: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M4 4h16v12l-4 4H8l-4-4V4z" />
    <path d="M4 13h5l2 2h2l2-2h5" />
  </svg>
);

export const IconStar: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
  </svg>
);

export const IconArchive: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
    <polyline points="7 10 12 15 17 10" />
    <line x1="12" y1="15" x2="12" y2="3" />
  </svg>
);

export const IconChevronDown: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M6 9l6 6 6-6" />
  </svg>
);

export const IconChevronLeft: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M15 18l-6-6 6-6" />
  </svg>
);

export const IconCopy: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <rect x="9" y="9" width="13" height="13" rx="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </svg>
);

export const IconExternal: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
    <polyline points="15 3 21 3 21 9" />
    <line x1="10" y1="14" x2="21" y2="3" />
  </svg>
);

export const IconClose: React.FC<IconProps> = ({ size = 'md', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M18 6L6 18M6 6l12 12" />
  </svg>
);

export const IconImage: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <rect x="3" y="3" width="18" height="18" rx="2" />
    <circle cx="8.5" cy="8.5" r="1.5" />
    <polyline points="21 15 16 10 5 21" />
  </svg>
);

export const IconMessage: React.FC<IconProps> = ({ size = 'lg', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
  </svg>
);

export const IconBook: React.FC<IconProps> = ({ size = 'lg', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
    <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
  </svg>
);

export const IconTrash: React.FC<IconProps> = ({ size = 'sm', className }) => (
  <svg className={cls(size, className)} viewBox="0 0 24 24">
    <polyline points="3 6 5 6 21 6" />
    <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
    <path d="M10 11v6M14 11v6" />
    <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
  </svg>
);
