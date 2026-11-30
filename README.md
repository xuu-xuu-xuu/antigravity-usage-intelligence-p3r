# Antigravity Usage Intelligence · P3R × 星光猫猫桌面侧边栏版

![P3R × 星光猫猫四幕预览](docs/preview_all4.png)

将 [Nir-Bhay/antigravity-usage-intelligence](https://github.com/Nir-Bhay/antigravity-usage-intelligence)（MIT License）改造并适配为 **Persona 3 Reload × 星光猫猫（Starlight Catgirl）** 主题的 **Antigravity 2.0 桌面端原生 Sidecar UI 插件**，无需依赖外部编辑器即可在桌面端右侧辅助面板与侧边栏中使用。

## 核心特性 / Highlights

- **四幕 P3R 矢量赛璐璐主题界面**：完整覆盖 `01 MAIN`、`02 STATUS`、`03 MODELS`、`04 CALENDAR` 四个视景面板，全四幕采用统一官方星光猫猫服饰设计（深靛蓝立领、单层白菱形与电光青四角星徽、无袖挂脖与分离袖）。
- **2.5K 无损立绘与 WebGL2 渲染管线**：四幕均内置 `2752×1536` 无损 `VP8L` WebP 立绘，搭配 `WebGL2` 三线性 Mipmap、4× 各向异性过滤与极温和屏幕空间 CAS；波纹着色器采用 64 位 JS 相位折叠（`u_phase`），长时间挂后台运行也不产生精度条纹。
- **60fps 纯矢量入场与四幕专属转场**：包含 `Memento Mori` 水面破浪入场动画、双水泡上浮返场、3D 棱镜碎玻璃斜切、深蓝下潜水滴透镜及同心水波纹新月转场，支持离开面板后重新进入自动重播。
- **全宽屏无留边适配**：宽于 `16:9` 窗口自动全出血铺满，消除左右黑/紫边条；窄屏自动保持原始比例无裁切。
- **纯本地只读遥测与实时配额**：
  - `collector.py` 只读扫描 `~/.gemini/antigravity*/conversations/*.db` 与相关记录，统计全历史 / 7D / 30D / 今日 Token 消耗、Prompt Cache 节省率、模型占比、小时活跃热力图与会话日志。
  - `quota_detector.js` 实时检测 Gemini / Claude 模型滚动配额与提示词积分（Windows 下启用 `windowsHide: true` 防止弹窗闪烁）。

## 安装方法

1. 将本仓库克隆或复制到 Antigravity 2.0 插件目录：
   - **Windows**: `C:\Users\<你的用户名>\.gemini\config\plugins\antigravity-usage-intelligence`
   - **macOS / Linux**: `~/.gemini/config/plugins/antigravity-usage-intelligence`
   ```bash
   git clone https://github.com/xuu-xuu-xuu/antigravity-usage-intelligence-p3r.git ~/.gemini/config/plugins/antigravity-usage-intelligence
   ```
2. 确保系统已安装 **Node.js**（在环境变量 `PATH` 中可通过 `node` 启动）和 **Python 3**。
   > 若 `node` 未加入系统 `PATH`，可手动编辑 `sidecars/usage-intelligence/sidecar.json` 中的 `"command"` 字段为本机 `node` 绝对路径。
3. 在 Antigravity 2.0 客户端打开 **插件与自定义 (`Skills & Customizations` / `Plugins`)** 启用 **Antigravity Usage Intelligence**，即可在右侧辅助面板打开。

## 目录结构

- `plugin.json`：插件清单与提示词入口。
- `sidecars/usage-intelligence/sidecar.json`：Sidecar 进程与 UI 视图配置。
- `sidecars/usage-intelligence/main.mjs` & `bridge.mjs`：Antigravity 2.0 Sidecar 服务与 `acquireVsCodeApi` 桥接注入层。
- `sidecars/usage-intelligence/dashboard.html`：P3R × 星光猫猫 WebGL2 交互仪表盘页面（`FALLBACK_TELEMETRY` 已脱敏为匿名演示数据）。
- `sidecars/usage-intelligence/collector.py` & `quota_detector.js`：本地只读 SQLite 统计脚本与实时配额探测模块。
- `sidecars/usage-intelligence/assets/`：四幕 2.5K 无损 `VP8L` WebP 角色立绘。
- `sidecars/usage-intelligence/test_bridge.mjs`：桥接注入、JS 语法与统计自检脚本。

## 致谢与许可

- 本项目基于 [Nir-Bhay/antigravity-usage-intelligence](https://github.com/Nir-Bhay/antigravity-usage-intelligence)（MIT License）进行桌面端 Sidecar 适配与 Persona 3 Reload × 星光猫猫视觉重构。
- 开源协议见 [LICENSE.txt](LICENSE.txt)。
