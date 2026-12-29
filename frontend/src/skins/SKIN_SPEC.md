# LookBusy Reader 插件化皮肤开发规范（SKIN_SPEC）

LookBusy Reader 采用 **目录即插件（Zero-Config Plugin）** 的皮肤自动发现机制。以后新增任意一套原创办公风格伪装皮肤（如邮箱、云文档、表格、笔记、协作看板等），只需按以下 6 条规则创建一个独立目录即可自动生效，**无需修改 `App.tsx`、注册表或任何后端代码**。

---

## 1. 目录结构与自动发现规则

注册逻辑位于 `src/skins/index.ts`：

```ts
import.meta.glob('./[a-z]*/index.tsx', { eager: true })
```

- **目录命名**：必须是 `src/skins/<skin-id>/`，且 `<skin-id>` 必须以小写英文字母开头（仅使用 `a-z`、`0-9`、`-`）。以下划线开头的目录（如 `_template/`）会被自动忽略。
- **标准文件组成**：
  - `src/skins/<skin-id>/index.tsx`：默认导出（`export default`）一个符合 `SkinDefinition` 接口的对象。
  - `src/skins/<skin-id>/<skin-id>.css`：该皮肤的全部样式文件。
- **排序规则**：通过 `meta.order` 控制在切换器中的排列顺序（数字越小越靠前，未填默认 `99`）。
- **快速起步**：直接复制 `src/skins/_template/` 并重命名即可开始编写。

---

## 2. 必选接口契约（`src/skins/types.ts` — SkinDefinition v2）

### 2.1 `SkinDefinition` 必须字段

| 字段 | 类型 / 职责 |
| :--- | :--- |
| `meta` | `{ id, name, shortLabel, description, order?, colorScheme: 'light' \| 'dark', badge: { bg, fg?, label, border? }, source?, baseLayout? }`。`id` 必须全局唯一且与目录名一致。 |
| `getDocumentTitle(unreadCount, bossKey)` | 动态返回浏览器标签页标题，老板键激活时须返回完全伪装的办公标题。 |
| `getFaviconSvg()` | 返回纯内联 SVG 字符串（**零外链**），核心会自动转为 Data URI 替换标签页图标。 |
| `Component` | 主阅读器组件，类型为 `React.FC<SkinProps>`。 |
| `BossKeyComponent` | 按 `ESC` 时 0ms 瞬切的伪装空状态/可编辑文档组件，类型为 `React.FC<BossKeyProps>`。 |

### 2.2 `SkinProps` 必须接入的核心能力

为了保证所有内置皮肤、极简黑白风双皮肤与 S1 运行时自定义皮肤包功能 100% 一致，所有皮肤都应接入：

- **视图与导航**：`onSelectArticle`、`onVisibleArticlesChange`、`onMobileReadingChange`、`onSearchChange`、`onReaderScrollProgress`
- **文章交互**：`onToggleStar`、`onToggleRead`、`onCopyText`、`onMarkAllRead`
- **同步与管理**：`onSyncNonWechat`、`onOpenWeChatModal`、`onOpenManageModal('sources' | 'sync' | 'clip' | 'plugins' | 'appearance')`
- **插件统一插槽（P1）**：必须在工具栏挂载 `<PluginToolbarSlot />`，禁止硬编码任何特定插件 ID
- **双层沉浸（1A）**：接入 `zenMode`、`isFullscreen`、`onToggleZen`（`z`）、`onToggleFullscreen`（`f` / `F11`）
- **伪装与切换**：`onToggleAlias`、`onSwitchSkin(skinId)`、`onToggleBossKey`（复用 `SkinSwitcher.tsx`，由 `meta.badge` 自描述徽章，零硬编码）

### 2.3 免编译自定义皮肤包（S1）

除源码级结构皮肤外，用户还可将主题包放入 `<data_dir>/skins/<skin-id>/`（或在「外观与伪装」中导入 `.zip`/`.json`）：
- `manifest.json`：声明 `id`、`name`、`shortLabel`、`colorScheme`、`baseLayout`（如 `mono`/`mail`/`docs`/`writer`）、`badge`、`cssVars`
- `theme.css`（可选）：运行时动态注入的 CSS 覆盖层
- `icon.png`（可选）：皮肤专属图标

---

## 3. 样式隔离与视觉审美规范

- **严格作用域隔离**：顶层容器必须加上 `.skin-<skin-id>` 类名，该皮肤 CSS 的所有选择器都必须以 `.skin-<skin-id>` 或专属前缀（如 `.wr-`、`.ol-`、`.fs-`）开头，禁止污染全局样式或其他皮肤。
- **零外部 CDN**：严禁引用任何外部字体（Google Fonts）、图标库（CDN iconfont）、外部图片或 JS/CSS。图标统一复用 `src/components/Icons.tsx` 或原创内联 SVG，禁止嵌入第三方商标与官方 Logo。
- **克制办公审美（De-AI Aesthetic）**：优先采用极简冷灰、淡蓝或低饱和办公软件原色，还原真实办公客户端的排版密度与层级，禁止高饱和度刺眼原色与花哨渐变。

---

## 4. 正文渲染与图片代理统一规则

- **强制复用 `<ArticleBody />`**：文章正文区域必须统一渲染 `<ArticleBody article={cur} />`（位于 `src/components/ArticleBody.tsx`）。
- **禁止皮肤私自渲染第三方 `<img>`**：统一复用 `<ArticleBody />` 可自动继承「默认纯文阅读、零磁盘缓存、按需通过 `/api/proxy/image` 展开配图」的安全策略与用户体验。

---

## 5. 交互、快捷键、老板键与响应式断点标准

### 5.1 全局快捷键一致性
必须在筛选结果变化时调用 `onVisibleArticlesChange(visibleIds)`，以便核心挂载的全局快捷键与「全部标为已读」始终作用于当前可见列表：
- `j` / `k`：切换下一篇 / 上一篇
- `s`：星标 / 收藏当前文章
- `m`：切换已读 / 未读
- `/`：聚焦搜索框
- `ESC`：0ms 瞬切老板键伪装页

### 5.2 三档响应式断点
每套皮肤必须兼容以下 3 档视口，避免半屏/窄屏下文字重叠或操作不可达：
- **全屏桌面（`>= 1060px`）**：完整办公客户端多栏布局（如 导航/目录 + 列表 + 正文阅读区）。
- **半屏分栏（`740px – 1059px`）**：自动折叠或精简次要导航/标签文案，保证列表与正文都清晰可读。
- **窄屏/移动端（`<= 739px`）**：采用主从切换（列表视图 ↔ 阅读视图），由 `mobileReading` 与 `onMobileReadingChange` 控制，阅读页顶部必须提供明确的「返回列表」按钮。

### 5.3 老板键（`BossKeyComponent`）
应与主皮肤属于同一办公风格家族（如 `mail` 经典蓝邮件 → 空收件箱待办；`docs` 云端文档 → 可编辑周会纪要；`writer` 文字工作台 → 可编辑 A4 年度复盘文档），做到路人一眼扫过毫无破绽。

---

## 6. 上线前 6 项验收清单

新增皮肤完成后，按以下清单逐项核对即可合并：

1. **构建零报错**：在 `frontend/` 目录执行 `npm run build`（含 `tsc --noEmit`）通过且零 TypeScript 错误。
2. **零外部依赖**：检查 `dist/index.html` 与 `dist/assets/*` 中无任何外部 CDN 链接。
3. **三断点可用**：全屏、半屏（`880px`）、窄屏（`412px`）均无溢出裁切，窄屏可正常进入阅读并返回列表。
4. **老板键与标题联动**：按 `ESC` 瞬间切换至伪装页面，浏览器标签页标题与 favicon 同步切换，再按 `ESC` 正常恢复。
5. **办公别名生效**：开启「办公别名」后，列表、正文头部、标签页标题均不再出现敏感/真实来源名。
6. **按需配图展开**：打开含配图文章，默认纯文无自动加载图片；点击「临时显示配图」可正常通过本地代理展开与收起。
