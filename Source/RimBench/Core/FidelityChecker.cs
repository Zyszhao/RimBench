using System;
using System.Collections.Generic;
using System.IO;
using RimBench.Scenarios;
using Verse;

namespace RimBench.Core
{
    /// <summary>
    /// Compares Normal 1x real Unity tick pacing vs FastStepper multi-tick-per-frame pacing
    /// on identical seeded Range & Arena trials to prove whether FastStepper introduces any data drift
    /// (e.g. from mods relying on UnityEngine.Time.deltaTime / Update() instead of TickManager).
    /// </summary>
    public class FidelityReport
    {
        public bool Passed { get; set; }
        public float MaxAcceptableDriftPercent { get; set; }
        public float MaxObservedDriftPercent { get; set; }
        public float MaxTimingDriftPercent { get; set; }
        public float MeanDamageDriftPercent { get; set; }
        public bool FallbackToNormalRecommended { get; set; }
        public string Summary { get; set; }
        public List<FidelityPairResult> Pairs { get; set; } = new List<FidelityPairResult>();
    }

    public class FidelityPairResult
    {
        public string CaseName { get; set; }
        public int Seed { get; set; }
        public int Normal1xTicks { get; set; }
        public int FastStepTicks { get; set; }
        public int Normal1xShots { get; set; }
        public int FastStepShots { get; set; }
        public float Normal1xDamage { get; set; }
        public float FastStepDamage { get; set; }
        public int Normal1xDowns { get; set; }
        public int FastStepDowns { get; set; }
        public float DamageDriftPercent { get; set; }
        public float ShotsDriftPercent { get; set; }
        public float TickDriftPercent { get; set; }
        public bool ExactDeterministicMatch { get; set; }
    }

    public static class FidelityEvaluator
    {
        public static float RelDriftPct(float a, float b)
        {
            float denom = Math.Max(1f, Math.Max(Math.Abs(a), Math.Abs(b)));
            return Math.Abs(a - b) / denom * 100f;
        }

        public static FidelityPairResult CompareRange(string name, int seed, RangeTrialResult normal1x, RangeTrialResult fastStep)
        {
            float dmgDrift = RelDriftPct(normal1x.TotalEnemyDamage, fastStep.TotalEnemyDamage);
            float shotDrift = RelDriftPct(normal1x.ShotsFired, fastStep.ShotsFired);
            float tickDrift = RelDriftPct(normal1x.ElapsedTicks, fastStep.ElapsedTicks);
            bool exact = normal1x.ShotsFired == fastStep.ShotsFired &&
                         Math.Abs(normal1x.TotalEnemyDamage - fastStep.TotalEnemyDamage) < 0.01f &&
                         normal1x.Downs == fastStep.Downs &&
                         normal1x.ElapsedTicks == fastStep.ElapsedTicks;

            return new FidelityPairResult
            {
                CaseName = name,
                Seed = seed,
                Normal1xTicks = normal1x.ElapsedTicks,
                FastStepTicks = fastStep.ElapsedTicks,
                Normal1xShots = normal1x.ShotsFired,
                FastStepShots = fastStep.ShotsFired,
                Normal1xDamage = normal1x.TotalEnemyDamage,
                FastStepDamage = fastStep.TotalEnemyDamage,
                Normal1xDowns = normal1x.Downs,
                FastStepDowns = fastStep.Downs,
                DamageDriftPercent = dmgDrift,
                ShotsDriftPercent = shotDrift,
                TickDriftPercent = tickDrift,
                ExactDeterministicMatch = exact
            };
        }

        public static FidelityPairResult CompareArena(string name, int seed, ArenaMatchResult normal1x, ArenaMatchResult fastStep)
        {
            float dmgA = normal1x.TeamADamageDealt + normal1x.TeamBDamageDealt;
            float dmgB = fastStep.TeamADamageDealt + fastStep.TeamBDamageDealt;
            float dmgDrift = RelDriftPct(dmgA, dmgB);
            float tickDrift = RelDriftPct(normal1x.ElapsedTicks, fastStep.ElapsedTicks);
            bool exact = normal1x.Winner == fastStep.Winner &&
                         Math.Abs(dmgA - dmgB) < 0.1f &&
                         normal1x.ElapsedTicks == fastStep.ElapsedTicks;

            return new FidelityPairResult
            {
                CaseName = name,
                Seed = seed,
                Normal1xTicks = normal1x.ElapsedTicks,
                FastStepTicks = fastStep.ElapsedTicks,
                Normal1xShots = normal1x.TeamACountStart + normal1x.TeamBCountStart,
                FastStepShots = fastStep.TeamACountStart + fastStep.TeamBCountStart,
                Normal1xDamage = dmgA,
                FastStepDamage = dmgB,
                Normal1xDowns = normal1x.TeamACountStart - normal1x.TeamACountAlive + (normal1x.TeamBCountStart - normal1x.TeamBCountAlive),
                FastStepDowns = fastStep.TeamACountStart - fastStep.TeamACountAlive + (fastStep.TeamBCountStart - fastStep.TeamBCountAlive),
                DamageDriftPercent = dmgDrift,
                ShotsDriftPercent = 0f,
                TickDriftPercent = tickDrift,
                ExactDeterministicMatch = exact
            };
        }

        public static FidelityReport BuildAndSave(string outDir, float maxAcceptablePct, List<FidelityPairResult> pairs)
        {
            float maxDrift = 0f;
            float maxTimingDrift = 0f;
            float sumDmgDrift = 0f;
            foreach (var p in pairs)
            {
                float tDrift = Math.Max(p.ShotsDriftPercent, p.TickDriftPercent);
                maxTimingDrift = Math.Max(maxTimingDrift, tDrift);
                maxDrift = Math.Max(maxDrift, Math.Max(p.DamageDriftPercent, tDrift));
                sumDmgDrift += p.DamageDriftPercent;
            }
            float meanDmgDrift = pairs.Count > 0 ? sumDmgDrift / pairs.Count : 0f;
            bool passed = maxTimingDrift <= maxAcceptablePct && meanDmgDrift <= 5.0f;
            var report = new FidelityReport
            {
                Passed = passed,
                MaxAcceptableDriftPercent = maxAcceptablePct,
                MaxObservedDriftPercent = maxDrift,
                MaxTimingDriftPercent = maxTimingDrift,
                MeanDamageDriftPercent = meanDmgDrift,
                FallbackToNormalRecommended = !passed,
                Summary = passed
                    ? $"PASS: Timing drift {maxTimingDrift:0.00}% <= {maxAcceptablePct:0.00}%, mean damage drift {meanDmgDrift:0.00}% <= 5.00%."
                    : $"DRIFT WARNING: Timing drift {maxTimingDrift:0.00}% (thr {maxAcceptablePct:0.00}%), mean damage drift {meanDmgDrift:0.00}% (thr 5.00%)!",
                Pairs = pairs
            };
            RimBenchPaths.WriteJsonAtomic(Path.Combine(outDir, "fidelity_check.json"), report);
            Log.Message("[RimBench] Fidelity Check -> " + report.Summary);
            return report;
        }
    }
}
