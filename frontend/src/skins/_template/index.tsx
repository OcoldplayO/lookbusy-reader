import React, { useEffect } from 'react';
import { ArticleBody } from '../../components/ArticleBody';
import type { BossKeyProps, SkinDefinition, SkinProps } from '../types';

const TemplateBossKey: React.FC<BossKeyProps> = ({ onDismiss }) => (
  <div className="boss-overlay" onClick={onDismiss} role="button" tabIndex={0}>
    <div style={{ margin: 'auto', color: '#646a73' }}>工作视图（按 ESC 返回）</div>
  </div>
);

const TemplateSkin: React.FC<SkinProps> = ({
  articles,
  selectedArticle,
  onSelectArticle,
  onVisibleArticlesChange,
}) => {
  useEffect(() => {
    onVisibleArticlesChange(articles.map((a) => a.id));
  }, [articles, onVisibleArticlesChange]);

  return (
    <div style={{ display: 'flex', height: '100%' }}>
      <aside style={{ width: 280, borderRight: '1px solid var(--border)', overflowY: 'auto' }}>
        {articles.map((a) => (
          <div
            key={a.id}
            onClick={() => onSelectArticle(a.id, true)}
            style={{ padding: 12, borderBottom: '1px solid var(--border)', cursor: 'pointer' }}
          >
            {a.title}
          </div>
        ))}
      </aside>
      <main style={{ flex: 1, overflowY: 'auto', padding: 24 }}>
        {selectedArticle ? <ArticleBody article={selectedArticle} /> : <div>请选择文章</div>}
      </main>
    </div>
  );
};

const templateSkin: SkinDefinition = {
  meta: {
    id: 'template',
    name: '模板皮肤',
    shortLabel: '模板',
    description: '复制本目录并重命名（去掉下划线前缀）即可新增自定义皮肤',
    order: 99,
    colorScheme: 'light',
    source: 'builtin',
    badge: { bg: '#3370ff', fg: '#ffffff', label: '模' },
  },
  getDocumentTitle: (unread, bossKey) =>
    bossKey ? '文档' : unread > 0 ? `工作台 (${unread})` : '工作台',
  getFaviconSvg: () =>
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#3370ff"/></svg>',
  Component: TemplateSkin,
  BossKeyComponent: TemplateBossKey,
};

export default templateSkin;
