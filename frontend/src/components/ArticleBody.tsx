import React, { useEffect, useState } from 'react';
import { apiUrl } from '../api';
import { usePlugins } from '../plugins/PluginContext';
import type { TextToken } from '../plugins/types';
import type { Article } from '../types';
import { IconImage } from './Icons';

interface ArticleBodyProps {
  article: Article;
}

const ProxiedImage: React.FC<{ src: string; index: number }> = ({ src, index }) => {
  const [failed, setFailed] = useState(false);
  const proxyUrl = apiUrl(`/api/proxy/image?url=${encodeURIComponent(src)}`);

  if (failed) {
    return (
      <figure className="article-img-card">
        <div className="article-img-error">
          配图 {index + 1} 加载失败（可点击下方「打开原文」查看）
        </div>
      </figure>
    );
  }

  return (
    <figure className="article-img-card">
      <img
        src={proxyUrl}
        alt={`配图 ${index + 1}`}
        loading="lazy"
        onError={() => setFailed(true)}
      />
    </figure>
  );
};

export const ArticleBody: React.FC<ArticleBodyProps> = ({ article }) => {
  const [imagesExpanded, setImagesExpanded] = useState(false);
  const { textTransforms } = usePlugins();

  // Reset image expansion when switching articles so pure-text zero-image default is preserved
  useEffect(() => {
    setImagesExpanded(false);
  }, [article.id]);

  const renderProseText = (text: string): React.ReactNode => {
    if (!textTransforms.length) return text;
    let tokens: TextToken[] | null = null;
    for (const tf of textTransforms) {
      try {
        const res = tf.fn(text, tf.config);
        if (res && res.length > 0) {
          tokens = res;
          break;
        }
      } catch {
        // Ignore plugin transform failure and preserve plain text
      }
    }
    if (!tokens) return text;
    return tokens.map((tk, i) =>
      tk.bold ? (
        <strong key={i} className={tk.className || 'fr-anchor'}>
          {tk.text}
        </strong>
      ) : (
        <span key={i} className={tk.className || 'fr-rest'}>
          {tk.text}
        </span>
      ),
    );
  };

  const blocks =
    article.content_blocks && article.content_blocks.length > 0
      ? article.content_blocks
      : article.content_text
        ? article.content_text
            .split(/\n{2,}/)
            .filter(Boolean)
            .map((v) => ({ t: 'p' as const, v }))
        : [];

  const hasImages = article.image_count > 0;
  const canExpand = article.images && article.images.length > 0;
  const isImageCardOnly = article.word_count < 30 && hasImages;
  const estMin = Math.max(1, Math.round((article.word_count || 0) / 380));

  return (
    <div className="article-body">
      {blocks.map((b, idx) => {
        if (b.t === 'h3') return <h3 key={idx}>{b.v}</h3>;
        if (b.t === 'q') return <blockquote key={idx}>{renderProseText(b.v)}</blockquote>;
        if (b.t === 'code') {
          return (
            <pre key={idx}>
              <code>{b.v}</code>
            </pre>
          );
        }
        return <p key={idx}>{renderProseText(b.v)}</p>;
      })}

      {blocks.length === 0 && !hasImages && (
        <p style={{ color: 'var(--text-muted)' }}>（当前条目暂无正文内容，可点击下方链接查看原文）</p>
      )}

      {hasImages && (
        <>
          <div className="wx-img-notice">
            <div className="wx-img-notice-left">
              <IconImage size="sm" />
              <span>
                {isImageCardOnly
                  ? `该篇原文以图文长卡片为主（含 ${article.image_count} 张配图，正文约 ${article.word_count} 字）`
                  : `正文已完整加载 · 纯文模式隐藏了 ${article.image_count} 张插图（默认不下载、不缓存）`}
              </span>
            </div>
            <div className="wx-img-notice-actions">
              {canExpand && (
                <button
                  type="button"
                  className={`wx-img-toggle-btn ${imagesExpanded ? 'expanded' : ''}`}
                  onClick={() => setImagesExpanded((prev) => !prev)}
                >
                  {imagesExpanded ? '收起配图' : `临时显示配图（${article.images.length}）`}
                </button>
              )}
              {article.url && article.url.startsWith('http') && (
                <a href={article.url} target="_blank" rel="noopener noreferrer">
                  打开原文 ↗
                </a>
              )}
            </div>
          </div>

          {imagesExpanded && canExpand && (
            <div className="article-img-gallery">
              {article.images.map((imgUrl, idx) => (
                <ProxiedImage key={`${article.id}-${idx}`} src={imgUrl} index={idx} />
              ))}
              {article.images.length > 4 && (
                <div className="article-img-collapse-foot">
                  <button
                    type="button"
                    className="wx-img-toggle-btn"
                    onClick={() => setImagesExpanded(false)}
                  >
                    收起配图
                  </button>
                </div>
              )}
            </div>
          )}
        </>
      )}

      <div className="article-origin-foot">
        <span>
          约 {article.word_count || 0} 字 · 预计阅读 {estMin} 分钟 · 本地纯文本存档
        </span>
        {article.url && article.url.startsWith('http') && (
          <a href={article.url} target="_blank" rel="noopener noreferrer">
            {article.url}
          </a>
        )}
      </div>
    </div>
  );
};
