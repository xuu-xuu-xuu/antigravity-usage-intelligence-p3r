<div align="center">

# Antigravity Usage Intelligence · P3R × 星光猫猫

**Persona 3 Reload × Starlight Catgirl 主题的 Antigravity 2.0 桌面端原生 Sidecar 用量可视化面板**

[![Antigravity 2.0](https://img.shields.io/badge/Antigravity_2.0-Sidecar_UI-1b0757?style=flat-square&logo=google&logoColor=38e8ff)](https://github.com/xuu-xuu-xuu/antigravity-usage-intelligence-p3r)
[![WebGL2](https://img.shields.io/badge/WebGL2-Trilinear_Mipmap-00b8ff?style=flat-square)](https://github.com/xuu-xuu-xuu/antigravity-usage-intelligence-p3r)
[![2.5K Lossless WebP](https://img.shields.io/badge/Artwork-2.5K_Lossless_VP8L-ff0048?style=flat-square)](https://github.com/xuu-xuu-xuu/antigravity-usage-intelligence-p3r)
[![License: MIT](https://img.shields.io/badge/License-MIT-38e8ff?style=flat-square)](LICENSE.txt)

<br>

<img src="docs/demo_hero.webp" width="840" alt="P3R × Starlight Catgirl Live Demo" />

<sub>▲ `Memento Mori` 水面破浪入场 · 四幕专属 P3R 转场动效 · 全宽屏无留边实机演示（自动循环播放）</sub>

</div>

---

## 四幕实机界面 / Interface Showcase

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/shot_01_main.webp" width="100%" alt="01 MAIN 主览面板" />
      <br>
      <sub><b>01 MAIN · 主览面板</b> — Token 总量卡、Top 模型占比条与 C 弧主菜单</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/shot_02_status.webp" width="100%" alt="02 STATUS 状态明细" />
      <br>
      <sub><b>02 STATUS · 状态明细</b> — 3D 碎玻璃斜切转场、缓存命中与输入/输出/思考条</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/shot_03_models.webp" width="100%" alt="03 MODELS 模型排行" />
      <br>
      <sub><b>03 MODELS · 模型排行</b> — Arcana 风格模型列表与实时 Effect / Info 胶囊</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/shot_04_calendar.webp" width="100%" alt="04 CALENDAR 活跃日历" />
      <br>
      <sub><b>04 CALENDAR · 活跃日历与归档</b> — 月度活跃打卡矩阵与历史会话消耗日志</sub>
    </td>
  </tr>
</table>

---

## 核心特性 / Highlights

| 模块 | 特性说明 |
| :--- | :--- |
| **四幕 P3R 矢量界面** | 完整重绘 `01 MAIN`、`02 STATUS`、`03 MODELS`、`04 CALENDAR` 四幕星光猫猫官方统一服饰，保持纯扁平赛璐璐质感与高对比度字体排版。 |
| **60fps 矢量转场引擎** | 包含 `Memento Mori` 水面破浪入场（支持离开面板再进入重播）、3D 棱镜碎玻璃斜切、深蓝下潜水滴透镜、同心水波纹新月与双水泡返场。 |
| **2.5K 无损与 WebGL2** | 全套 `2752×1536` 无损 `VP8L` WebP 立绘，搭配 WebGL2 三线性 Mipmap、4× 各向异性过滤与 64 位 JS 相位折叠（`u_phase`），长驻后台不产生精度条纹。 |
| **全宽屏无留边适配** | 宽于 `16:9` 窗口自动全出血延展背景，窄侧边栏自动锁定比例不裁切字符与导航栏。 |
| **纯本地只读遥测** | `collector.py` 只读扫描本地 `~/.gemini/antigravity*/conversations/*.db`；`quota_detector.js` 实时检测 Gemini / Claude 滚动配额（Windows 启用无闪烁隐藏子进程）。 |

---

## 快速安装 / Installation

1. **克隆到 Antigravity 2.0 插件目录**
   ```bash
   # macOS / Linux: ~/.gemini/config/plugins/antigravity-usage-intelligence
   # Windows:       C:\Users\<你的用户名>\.gemini\config\plugins\antigravity-usage-intelligence
   git clone https://github.com/xuu-xuu-xuu/antigravity-usage-intelligence-p3r.git ~/.gemini/config/plugins/antigravity-usage-intelligence
   ```
2. **确认运行环境**
   - 本机已安装 **Node.js**（已在 `PATH` 中可通过 `node` 调用）与 **Python 3**。
3. **在桌面端启用**
   - 打开 Antigravity 2.0 客户端，进入 **技能与自定义 (`Skills & Customizations`) / 插件管理**，启用 **Antigravity Usage Intelligence**，即可在右侧辅助面板打开。

---

<details>
<summary><b>目录结构与常见问题排查 / Structure & Troubleshooting</b></summary>

### 目录结构
```text
├── plugin.json                              # 插件清单与入口提示词
├── README.md
├── LICENSE.txt
├── docs/                                    # README 动态预览与四幕实机截图
└── sidecars/usage-intelligence/
    ├── sidecar.json                         # Sidecar 进程与 UI 视图配置
    ├── main.mjs                             # Sidecar 后端服务入口
    ├── bridge.mjs                           # 资源内联与 acquireVsCodeApi() 桥接层
    ├── dashboard.html                       # P3R × 星光猫猫 WebGL2 交互面板
    ├── collector.py                         # 只读 SQLite Token / 热力图统计脚本
    ├── quota_detector.js                    # Gemini / Claude 实时配额探测器
    ├── test_bridge.mjs                      # 桥接与统计自检脚本
    └── assets/                              # 四幕 2.5K 无损 VP8L WebP 立绘
```

### 常见排查
- **侧边栏未能拉起 Sidecar**：若系统未将 `node` 加入环境变量 `PATH`，请修改 `sidecars/usage-intelligence/sidecar.json` 第 2 行的 `"command": "node"` 为你本机的绝对路径（如 `"D:/node/node.exe"`）。
- **本地自检**：在 `sidecars/usage-intelligence/` 下运行 `node test_bridge.mjs`，返回 `"ok": true` 即表示桥接注入、脚本语法与数据统计全部正常。

</details>

---

## 致谢与许可 / Credits & License

- 本项目基于 [Nir-Bhay/antigravity-usage-intelligence](https://github.com/Nir-Bhay/antigravity-usage-intelligence)（MIT License）进行 Antigravity 2.0 桌面端原生 Sidecar 适配与 Persona 3 Reload × 星光猫猫视觉重构。
- 开源协议见 [LICENSE.txt](LICENSE.txt)。
