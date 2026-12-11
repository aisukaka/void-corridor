# 多模型异世界解谜连续剧系统（Project: 虚无回廊 / The Void Corridor）

基于 **PRD v2.3** 实现的前置推演链路与总导演导播台交互系统。

## 核心架构与功能一览

1. **多模式关卡系统 (`config/stages/`)**：
   - `ep01_clocktower_coop.yaml`：**纯合作模式 (`pure_coop`)** — 全员共赢 + 高光救场奖 + 出糗名场面
   - `ep02_crimson_vault_semi.yaml`：**半合作博弈 (`semi_coop`)** — 防团灭 + 4枚基础池（MVP +2 / 助攻 +1）+ 暗室契约背刺
   - `ep03_mirror_court_versus.yaml`：**阵营对抗 (`versus`)** — 白昼检察团 vs 永夜辩护团，胜方全员 +2 枚真实碎片
2. **双裁判协同架构 + 公平性防火墙**：
   - **真实裁判 (`backend/app/rule_engine.py`)**：100% 确定性 Python 代码引擎，负责动作枚举查表、线索真伪校验、幻觉拦截 (`HALLUCINATION_BLOCKED`)、出糗 (`BLUNDER`)、高光纠错 (`HERO_CORRECTION`)、第四幕契约履约/背刺判定及碎片/信任度结算，生成带 SHA-256 校验指纹的不可篡改《结算事实单》。
   - **观测者·阿卡夏 (`backend/app/showrunner.py`)**：双重定位——面对故事内 8 大 AI 角色是神秘、强大、狡黠的【虚无回廊规则执行者】；面对幕后创作者（总导演）是承接 `spotlight_agents` 与 `director_notes`、服务短片戏剧张力的控场引擎，仅消费真实裁判只读事实单，绝无权改分。
3. **网关级物理隔离与三级降级 (`backend/app/isolation.py` & `gateway.py`)**：
   - 独立上下文组装器 + **金丝雀防泄漏自动化断言 (`assert_no_canary_leakage`)**。
   - 安全沙盒声明 + L1 软化重试 → L2 备用模型 → L3 保守兜底链；无 API Key 时自动使用高戏剧感沙盒推演引擎。
4. **跨期去道具化长期记忆 (`backend/app/memory_store.py`)**：
   - `relationships.json`：代码化信任矩阵 (`-100`~`+100`) + 跨期 `0.85` 衰减。
   - `episodic_journals.jsonl`：双栏复盘记忆 (`emotional_memory` + `strategic_takeaway`)，写入前经 `MemorySanitizer` 自动过滤关卡名、道具专有名词、密码与线索 ID。
5. **总导演导播台界面 (`frontend/`)**：
   - **三栏式实时导播台**：顶部五幕剧播控与视角滤镜（上帝视角 ⇄ 单角色隔离视图）+ 断点快照与 What-If 分叉 + 左栏 8 大演员聚光灯与底牌抽屉 + 中栏表里双轨反差气泡/暗室信封/高光书签 + 右栏双裁判控制台。
   - **三大配套后台视图**：剧本工坊（表单 + YAML + 自检）、跨期恩怨图谱（8 节点力导向关系网 + 信任微调 + 日记审阅）、沙盒压测面板（多期模拟 + 碎片收敛曲线 + `economy.yaml` 调优）。

## 快速启动

```powershell
# 1. 启动总导演导播台（自动托管构建好的前端界面与后端 API）
.\start_studio.ps1
# 打开浏览器访问：http://127.0.0.1:8000

# 2. 运行全套自动化测试（物理隔离金丝雀、防幻觉、契约裁决、脱敏过滤、端到端 API）
.\.venv\Scripts\python.exe -m pytest -v backend/tests/test_engine.py
```

如需接入真实 8 家国产模型与 GPT/Gemini 伪裁判，请参考 `.env.example` 配置对应环境变量，并在导播台顶部切换为「🌐 真实多模型 API」。
