using System.Collections.Generic;
using LudeonTK;
using RimBench.Core;
using RimWorld;
using Verse;

namespace RimBench.UI
{
    public static class RimBenchDebugActions
    {
        [DebugAction("RimBench", "1. Pre-Scan All Mod Mechanics", actionType = DebugActionType.Action, allowedGameStates = AllowedGameStates.PlayingOnMap)]
        public static void RunPreScanOnly()
        {
            string outDir = RimBenchPaths.GetJobOutboxDir("manual_prescan");
            ModMechanicsScanner.RunAndSave(outDir);
            Messages.Message($"[RimBench] Mechanics manifest saved to {outDir}", MessageTypeDefOf.TaskCompletion, historical: false);
        }

        [DebugAction("RimBench", "2. Run FastStepper Fidelity Check (1x vs Fast)", actionType = DebugActionType.Action, allowedGameStates = AllowedGameStates.PlayingOnMap)]
        public static void RunFidelityCheckOnly()
        {
            var spec = new BenchJobSpec
            {
                JobId = "manual_fidelity_check",
                AutoQuit = false,
                RunPreMechanicsScan = true,
                RunFidelityCheck = true,
                RangeSuite = new RangeSuiteSpec { Enabled = false },
                ArenaSuite = new ArenaSuiteSpec { Enabled = false }
            };
            BenchController.StartJob(spec, Find.CurrentMap);
        }

        [DebugAction("RimBench", "3. Run Quick 4-Profile Range + Killbox (Vanilla + Rukaya)", actionType = DebugActionType.Action, allowedGameStates = AllowedGameStates.PlayingOnMap)]
        public static void RunQuickRange()
        {
            var spec = new BenchJobSpec
            {
                JobId = "manual_quick_range",
                AutoQuit = false,
                RunPreMechanicsScan = true,
                RunFidelityCheck = false,
                RangeSuite = new RangeSuiteSpec
                {
                    Enabled = true,
                    TargetModPackageIds = new List<string> { "ludeon.rimworld", "zyszhao.rukayarace.dev" },
                    MaxWeaponsToRun = 0
                },
                ArenaSuite = new ArenaSuiteSpec { Enabled = false }
            };
            BenchController.StartJob(spec, Find.CurrentMap);
        }

        [DebugAction("RimBench", "4. Run FULL Benchmark (All Mods + 1500/5500/10000 Arena)", actionType = DebugActionType.Action, allowedGameStates = AllowedGameStates.PlayingOnMap)]
        public static void RunFullBenchmark()
        {
            var spec = new BenchJobSpec
            {
                JobId = "manual_full_bench",
                AutoQuit = false,
                RunPreMechanicsScan = true,
                RunFidelityCheck = true
            };
            BenchController.StartJob(spec, Find.CurrentMap);
        }

        [DebugAction("RimBench", "5. Abort Active RimBench Job", actionType = DebugActionType.Action, allowedGameStates = AllowedGameStates.PlayingOnMap)]
        public static void AbortActive()
        {
            BenchController.AbortJob("Aborted via DebugAction");
        }
    }
}
