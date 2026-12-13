# RimBench Workspace Rules

1. 本工作区为独立可复用的 RimWorld 1.7（`.NET 10 / CoreCLR`）战斗数值评测 Mod（`zyszhao.rimbench`），严禁硬编码依赖任何特定种族 Mod 的 DLL（所有第三方模组特殊模式适配均须走 `Adapters\WeaponModeAdapter.cs` 的反射安全调用）。
2. 任何涉及 RimWorld 源码接口的修改必须先通过 RimSage MCP 查询确认签名后再编码。
3. 每次修改 C# 后必须运行 `dotnet build Source\RimBench\RimBench.csproj -c Release` 确保 0 错误 0 警告。
4. 每次数值评测报告必须同时呈现**白板工况（Aim=1.0）**与**极速夜战打机械蜈蚣工况（Aim=0.01 + DarknessCombat + 2.0x BodySize + 72% 锐甲 / 200% 火抗）**两套核心榜单，并在新模组列表下优先校验 `fidelity_check.json`。
5. 配套 Agent Skill 位于 `C:\Users\Zyszhao\.gemini\config\skills\rimbench\SKILL.md`，新增 CLI 参数或输出字段时须同步更新该 Skill 与 `HANDOFF.md`。
6. 武器横向平衡评测须遵循已验证的实战方法论（详见 `HANDOFF.md` 第五节）：同时核对 **Normal (×1.0) 与 Legendary (×1.5) 品质**、**高射术等级（20~30 级）下的固定交火线（30 格 / 35 格，射程不足计 0）**、**完整周期 / 0 瞄准周期 / 首轮期望伤害 / 必中 DPS 上限**、**前 3s~5s 启动窗口（防高估慢启动叠层）**，以及**造价-科技阶-射程定位错配审计**（避免短手低伤高造价或终局武器沦为玩具）。
