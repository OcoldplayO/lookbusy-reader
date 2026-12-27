import { useEffect } from 'react';

interface UseKeyboardNavOptions {
  bossKey: boolean;
  modalOpen: boolean;
  onEscape: () => void;
  onSearch: () => void;
  onStep: (dir: 1 | -1) => void;
  onToggleStar: () => void;
  onToggleRead: () => void;
  onOpenOrigin: () => void;
}

export function useKeyboardNav(opts: UseKeyboardNavOptions) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName || '';
      const inField =
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'SELECT' ||
        Boolean(target?.isContentEditable);

      if (e.key === 'Escape') {
        opts.onEscape();
        return;
      }

      if (inField || opts.bossKey || opts.modalOpen) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      if (e.key === '/') {
        e.preventDefault();
        opts.onSearch();
      } else if (e.key === 'j') {
        opts.onStep(1);
      } else if (e.key === 'k') {
        opts.onStep(-1);
      } else if (e.key === 's') {
        opts.onToggleStar();
      } else if (e.key === 'm') {
        opts.onToggleRead();
      } else if (e.key === 'o') {
        opts.onOpenOrigin();
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [opts]);
}
