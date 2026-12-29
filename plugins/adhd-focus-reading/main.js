const EN_STOP_WORDS = new Set([
  'a', 'an', 'the', 'in', 'on', 'at', 'to', 'of', 'is', 'it', 'be', 'as', 'by', 'or', 'for',
  'and', 'but', 'not', 'are', 'was', 'were', 'so', 'if', 'no', 'up', 'we', 'he', 'she', 'me',
  'my', 'do', 'go', 'its', 'our', 'your', 'this', 'that', 'with', 'from', 'into', 'than', 'then',
  'have', 'has', 'had', 'can', 'will', 'just', 'also', 'very', 'even', 'when', 'what', 'how', 'you',
]);

const ZH_STOP_WORDS = new Set([
  '自己', '我们', '你们', '他们', '她们', '它们', '大家', '别人', '他人', '大多数', '多数', '很多人',
  '这个', '那个', '这些', '那些', '这样', '那样', '这么', '那么', '怎么', '什么', '多少', '几十', '几百',
  '一个', '两个', '三个', '一些', '一种', '一样', '一切', '所有', '全部', '整个', '任何', '每次', '每当',
  '的是', '都是', '也是', '就是', '只是', '还是', '而是', '才是', '不是', '要是', '若是', '或是', '像是',
  '其实', '真正', '真的', '非常', '相当', '十分', '比较', '尤其', '甚至', '特别', '已经', '曾经', '正在',
  '一直', '总是', '往往', '通常', '一般', '几乎', '可能', '也许', '大概', '应该', '必须', '需要', '可以',
  '能够', '无法', '不能', '没有', '但是', '然而', '不过', '所以', '因此', '因为', '由于', '如果', '虽然',
  '尽管', '即使', '无论', '只要', '只有', '并且', '而且', '以及', '或者', '于是', '然后', '接着', '之后',
  '以后', '之前', '以前', '时候', '更加', '不断', '逐渐', '突然', '终于', '竟然', '反而', '不仅', '不被',
  '不会', '不必', '不要', '不再', '还没', '来得及', '还有', '并不', '并没有', '为了', '关于', '通过',
  '对于', '至于', '随着', '被打', '到了', '成了', '有个', '是个', '是在', '也在', '都在', '就在', '已在',
  '觉得', '认为', '以为', '误以为', '发现', '看到', '感到', '收到', '变得', '成为', '变成', '作为',
  '下来', '起来', '出来', '进去', '过去', '回来', '接下来', '开始', '进行', '实现', '提供', '保持',
  '第一', '第二', '第三', '第四', '第五', '一次', '两次', '三次', '有点', '一点',
]);

const ZH_EDGE_FUNCTION_CHAR = /[的了地得着过吗呢吧啊呀被把是在和与就都也还却而但很更最太不没]/;
const ZH_NUMERAL_RE = /^[一二三四五六七八九十百千万亿两几第半]+$/;
const ZH_NUM_MEASURE_RE = /^[一二三四五六七八九十百千万亿两几第半]+[个块条次年月天分秒件张篇行段种步句点处页类倍人只本名]$/;
const ZH_TRAILING_PARTICLE_RE = /[的了地得着过成掉到完]$/;
const LATIN_WORD_RE = /^[A-Za-z][A-Za-z'’-]*$/;
const CJK_WORD_RE = /^[\u4e00-\u9fff]+$/;
const SENTENCE_END_RE = /[。！？!?；;]/;

const HAS_INTL_SEGMENTER =
  typeof Intl !== 'undefined' && typeof Intl.Segmenter === 'function';
const zhSegmenter = HAS_INTL_SEGMENTER
  ? new Intl.Segmenter('zh-CN', { granularity: 'word' })
  : null;

const DENSITY_CONFIG = {
  sparse: { label: '稀疏', zhGap: 8, enGap: 2, dim: 0.88, desc: '约 12–16% 强调 · 呼吸感强' },
  balanced: { label: '适中', zhGap: 5, enGap: 1, dim: 0.84, desc: '约 17–22% 强调 · 推荐' },
  dense: { label: '紧凑', zhGap: 3, enGap: 0, dim: 0.78, desc: '约 24–30% 强调 · 强引导' },
};

function isSkippableCjkWord(raw) {
  const chars = Array.from(raw);
  if (chars.length <= 1) return true;
  if (ZH_STOP_WORDS.has(raw) || ZH_NUMERAL_RE.test(raw) || ZH_NUM_MEASURE_RE.test(raw)) return true;
  if (chars.length === 2 && ZH_EDGE_FUNCTION_CHAR.test(raw)) return true;
  return false;
}

function segmentText(text) {
  if (zhSegmenter) {
    const out = [];
    for (const seg of zhSegmenter.segment(text)) {
      out.push({ text: seg.segment, isWordLike: Boolean(seg.isWordLike) });
    }
    return out;
  }
  const parts =
    text.match(/[A-Za-z][A-Za-z'’-]*|[\u4e00-\u9fff]{2}|[\u4e00-\u9fff]|[^\sA-Za-z\u4e00-\u9fff]+|\s+/g) || [text];
  return parts.map((p) => ({
    text: p,
    isWordLike: LATIN_WORD_RE.test(p) || CJK_WORD_RE.test(p),
  }));
}

function computeFocusTokens(text, opts) {
  const cfg = DENSITY_CONFIG[opts.density] || DENSITY_CONFIG.balanced;
  const zhStyle = opts.zhStyle === 'prefix' ? 'prefix' : 'whole';
  const segments = segmentText(text);
  const tokens = [];

  let zhGap = cfg.zhGap - 1;
  let enGap = cfg.enGap;

  for (const seg of segments) {
    const raw = seg.text;
    if (!seg.isWordLike) {
      tokens.push({ text: raw, bold: false, className: 'fr-rest' });
      if (SENTENCE_END_RE.test(raw)) {
        zhGap = Math.max(0, zhGap - 2);
      }
      continue;
    }

    if (LATIN_WORD_RE.test(raw)) {
      const lower = raw.toLowerCase();
      if (EN_STOP_WORDS.has(lower) || raw.length <= 2) {
        tokens.push({ text: raw, bold: false, className: 'fr-rest' });
        enGap += 1;
        continue;
      }
      if (enGap < cfg.enGap) {
        tokens.push({ text: raw, bold: false, className: 'fr-rest' });
        enGap += 1;
        continue;
      }
      const boldLen = raw.length <= 4 ? Math.ceil(raw.length * 0.5) : Math.ceil(raw.length * 0.42);
      tokens.push({ text: raw.slice(0, boldLen), bold: true, className: 'fr-anchor' });
      if (boldLen < raw.length) {
        tokens.push({ text: raw.slice(boldLen), bold: false, className: 'fr-rest' });
      }
      enGap = 0;
      continue;
    }

    if (CJK_WORD_RE.test(raw)) {
      const chars = Array.from(raw);
      if (isSkippableCjkWord(raw)) {
        tokens.push({ text: raw, bold: false, className: 'fr-rest' });
        zhGap += chars.length;
        continue;
      }
      if (zhGap < cfg.zhGap) {
        tokens.push({ text: raw, bold: false, className: 'fr-rest' });
        zhGap += chars.length;
        continue;
      }

      let boldCount;
      if (zhStyle === 'whole') {
        if (chars.length === 3 && ZH_TRAILING_PARTICLE_RE.test(raw)) {
          boldCount = 2;
        } else {
          boldCount = chars.length <= 3 ? chars.length : 2;
        }
      } else {
        boldCount = chars.length === 2 ? 1 : Math.min(2, chars.length);
      }

      const head = chars.slice(0, boldCount).join('');
      const tail = chars.slice(boldCount).join('');
      tokens.push({ text: head, bold: true, className: 'fr-anchor' });
      if (tail) {
        tokens.push({ text: tail, bold: false, className: 'fr-rest' });
        zhGap = tail.length;
      } else {
        zhGap = 0;
      }
      continue;
    }

    tokens.push({ text: raw, bold: false, className: 'fr-rest' });
  }

  return tokens;
}

export function onEnable(ctx) {
  const applyBodyVisuals = (cfg) => {
    const active = Boolean(cfg.active);
    const densityCfg = DENSITY_CONFIG[cfg.density] || DENSITY_CONFIG.balanced;
    ctx.setCssVar('--fr-dim-opacity', String(densityCfg.dim));
    ctx.setBodyClass('fr-no-dim', Boolean(active && !cfg.dimTail));
    ctx.setBodyClass('fr-spot', Boolean(active && cfg.paragraphSpot));
  };

  applyBodyVisuals(ctx.getConfig());
  ctx.onConfigChange((cfg) => applyBodyVisuals(cfg));

  ctx.registerTextTransform((text, cfg) => {
    if (!cfg.active) return null;
    return computeFocusTokens(text, cfg);
  });

  ctx.registerToolbarItem({
    id: 'toggle',
    title: 'ADHD 专注阅读引导（b 开关）',
    hasSettings: true,
    getLabel: (cfg) => {
      const d = DENSITY_CONFIG[cfg.density] || DENSITY_CONFIG.balanced;
      return cfg.active ? d.label : '专注引导';
    },
    getCompactLabel: (cfg) => (cfg.active ? '开' : '关'),
    prefixText: 'B',
    isActive: (cfg) => Boolean(cfg.active),
    onClick: () => {
      const cur = ctx.getConfig();
      const nextActive = !cur.active;
      ctx.setConfig({ active: nextActive });
      const d = DENSITY_CONFIG[cur.density] || DENSITY_CONFIG.balanced;
      ctx.toast(nextActive ? `已开启专注阅读引导 · ${d.label}` : '已暂停专注阅读引导');
    },
  });

  ctx.registerActiveChip((cfg) => {
    if (!cfg.active) return null;
    const d = DENSITY_CONFIG[cfg.density] || DENSITY_CONFIG.balanced;
    return `专注引导 · ${d.label} · ${cfg.zhStyle === 'whole' ? '整词' : '词首'}`;
  });

  ctx.registerShortcut({
    key: 'b',
    label: '专注引导',
    onTrigger: () => {
      const cur = ctx.getConfig();
      const nextActive = !cur.active;
      ctx.setConfig({ active: nextActive });
      ctx.toast(nextActive ? '已开启专注阅读引导' : '已暂停专注阅读引导');
    },
  });

  ctx.registerSettingsSchema({
    title: 'ADHD 专注阅读引导',
    statusText: HAS_INTL_SEGMENTER
      ? '原生 Intl.Segmenter 分词 · 跳过虚词与代码块'
      : '正则降级分词 · 跳过虚词与代码块',
    statusTone: HAS_INTL_SEGMENTER ? 'ok' : 'warn',
    fields: [
      {
        type: 'toggle',
        key: 'active',
        label: '当前开启',
        description: '快捷键 b · 仅作用于正文段落',
      },
      {
        type: 'segmented',
        key: 'density',
        label: '锚点密度（眼跳间隔）',
        options: [
          { value: 'sparse', label: '稀疏' },
          { value: 'balanced', label: '适中' },
          { value: 'dense', label: '紧凑' },
        ],
      },
      {
        type: 'segmented',
        key: 'zhStyle',
        label: '中文强调风格',
        options: [
          { value: 'whole', label: '整词焦点（推荐）' },
          { value: 'prefix', label: '词首引导' },
        ],
      },
      {
        type: 'toggle',
        key: 'dimTail',
        label: '柔和淡化非锚点字',
        description: '适度降低对比，减轻频闪疲劳',
      },
      {
        type: 'toggle',
        key: 'paragraphSpot',
        label: '悬停段落微聚光',
        description: '指向某段时轻淡其他段落，防串行',
      },
    ],
  });
}
