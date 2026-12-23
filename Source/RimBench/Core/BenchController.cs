using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using RimBench.Adapters;
using RimBench.Scenarios;
using RimWorld;
using Verse;

namespace RimBench.Core
{
    internal class ScheduledTrial
    {
        public string Id;
        public string PhaseName;
        public bool ForceNormal1xSpeed;
        public int DeterministicTickSeed;
        public Func<IBenchTrial> Factory;
        public Action<IBenchTrial> AfterComplete;
    }

    /// <summary>
    /// Master orchestration engine running inside RimWorld's main loop.
    /// Executes: Pre-Scan -> FastStepper Fidelity Check -> 4-Profile Range & Killbox Suite -> 1500/5500/10000 Arena Suite.
    /// </summary>
    public static class BenchController
    {
        public static bool IsActive { get; private set; }
        public static bool IsUnattendedSandbox => IsActive && sandbox != null && sandbox.PurgePreExistingPawns;
        public static bool IsVisualSuppressionActive => IsUnattendedSandbox && currentSpec != null && currentSpec.SuppressVisualEffects;
        public static bool IsIdeologySuppressed => IsActive && currentSpec != null && currentSpec.IgnoreIdeologyEffects;
        public static bool UseFastStep { get; private set; } = true;
        public static bool IsDeterministicTickRngActive { get; private set; }
        private static int deterministicBaseSeed;
        private static int deterministicTickCounter;

        public static int NextDeterministicTickSeed()
        {
            return unchecked(deterministicBaseSeed * 16777619 ^ (++deterministicTickCounter * 73856093));
        }
        public static string ActiveJobId => currentSpec?.JobId ?? "";
        public static string CurrentPhaseLabel { get; private set; } = "Idle";
        public static int CompletedTrials { get; private set; }
        public static int TotalTrials { get; private set; }

        private static BenchJobSpec currentSpec;
        private static BenchSandbox sandbox;
        private static string currentOutDir;
        private static string rangeCsvPath;
        private static string rangeEventsPath;
        private static string arenaMatchesCsvPath;
        private static string arenaPawnKindsCsvPath;

        private static readonly Queue<ScheduledTrial> trialQueue = new Queue<ScheduledTrial>();
        private static readonly HashSet<string> completedTrialIds = new HashSet<string>(StringComparer.Ordinal);
        private static ScheduledTrial activeScheduled;
        private static IBenchTrial activeTrial;
        private static readonly Stopwatch frameClock = new Stopwatch();
        private static readonly Stopwatch heartbeatClock = new Stopwatch();
        private static readonly Stopwatch trialWallClock = new Stopwatch();
        private static bool initializedRangeCsv;
        private static bool initializedArenaCsv;
        private static int consecutiveTickExceptions;

        // Fidelity check scratch
        private static ArenaMatchResult fidNormalArena;
        private static ArenaMatchResult fidFastArena;
        private static readonly List<FidelityPairResult> fidelityPairs = new List<FidelityPairResult>();

        public static void StartJob(BenchJobSpec spec, Map map)
        {
            if (IsActive)
            {
                Log.Warning("[RimBench] Already running a job; ignoring new StartJob.");
                return;
            }
            if (map == null)
            {
                Log.Error("[RimBench] Cannot start job: map is null.");
                return;
            }

            currentSpec = spec ?? new BenchJobSpec();
            bool purgePreExisting = currentSpec.AutoQuit
                || GenCommandLine.CommandLineArgPassed("quicktest")
                || GenCommandLine.TryGetCommandLineArg("rimbench-job", out _);
            bool flattenMap = purgePreExisting && currentSpec.FlattenEntireMap;
            sandbox = new BenchSandbox(map, 96, purgePreExistingPawns: purgePreExisting, flattenEntireMap: flattenMap);
            if (flattenMap)
            {
                sandbox.FlattenMapToConcreteOnce();
            }
            else
            {
                sandbox.PurgeNonBenchPawns();
            }
            if (IsUnattendedSandbox && currentSpec.SuppressVisualEffects)
            {
                try
                {
                    Find.CameraDriver?.SetRootPosAndSize(new UnityEngine.Vector3(12f, 0f, 12f), 11f);
                }
                catch { }
            }
            currentOutDir = RimBenchPaths.GetJobOutboxDir(currentSpec.JobId);
            rangeCsvPath = Path.Combine(currentOutDir, "range_results.csv");
            rangeEventsPath = Path.Combine(currentOutDir, "range_events.jsonl");
            arenaMatchesCsvPath = Path.Combine(currentOutDir, "arena_matches.csv");
            arenaPawnKindsCsvPath = Path.Combine(currentOutDir, "arena_pawnkinds.csv");

            initializedRangeCsv = false;
            initializedArenaCsv = false;
            completedTrialIds.Clear();
            fidelityPairs.Clear();
            trialQueue.Clear();
            activeScheduled = null;
            activeTrial = null;
            CompletedTrials = 0;
            consecutiveTickExceptions = 0;
            UseFastStep = true;
            IsDeterministicTickRngActive = false;
            IsActive = true;
            BenchAudioMuter.PushJobMute();

            if (currentSpec.ResumeFromExistingCsv)
            {
                LoadResumeIds();
            }

            // Write meta snapshot immediately
            WriteMetaSnapshot();
            RimBenchPaths.WriteStatus("running", currentSpec.JobId, "PreScan", 0, 1, "Initializing benchmark job");

            // Stage 0: Pre-test mod mechanics scan
            if (currentSpec.RunPreMechanicsScan)
            {
                CurrentPhaseLabel = "PreScan";
                ModMechanicsScanner.RunAndSave(currentOutDir);
            }

            // Stage 1: FastStepper Fidelity Self-Test (Normal 1x vs FastStep)
            if (currentSpec.RunFidelityCheck)
            {
                EnqueueFidelityChecks();
            }

            // Stage 2: Range & Killbox Suite
            if (currentSpec.RangeSuite != null && currentSpec.RangeSuite.Enabled)
            {
                EnqueueRangeSuite();
            }

            // Stage 3: 1500 / 5500 / 10000 Equal-Points Arena & EvP Killbox Suite
            if (currentSpec.ArenaSuite != null && currentSpec.ArenaSuite.Enabled)
            {
                EnqueueArenaSuite();
            }

            TotalTrials = trialQueue.Count;
            Log.Message($"[RimBench] Job '{currentSpec.JobId}' queued {TotalTrials} trials (ignoreIdeo={currentSpec.IgnoreIdeologyEffects}, suppressVfx={currentSpec.SuppressVisualEffects}, flattenMap={flattenMap}) -> {currentOutDir}");
            RimBenchPaths.WriteStatus("running", currentSpec.JobId, "Queued", 0, TotalTrials, $"Queued {TotalTrials} trials");

            if (Find.TickManager != null)
            {
                Find.TickManager.CurTimeSpeed = TimeSpeed.Normal;
            }
        }

        public static void AbortJob(string reason = "Aborted by user")
        {
            if (!IsActive) return;
            try
            {
                activeTrial?.FinalizeAndRecord();
            }
            catch { }
            sandbox?.CleanupSpawned();
            trialQueue.Clear();
            activeTrial = null;
            activeScheduled = null;
            IsDeterministicTickRngActive = false;
            IsActive = false;
            BenchAudioMuter.PopJobMute();
            CurrentPhaseLabel = "Aborted";
            RimBenchPaths.WriteStatus("aborted", currentSpec?.JobId, "Aborted", CompletedTrials, TotalTrials, reason);
            Log.Warning("[RimBench] Job aborted: " + reason);
        }

        /// <summary>Called every Unity Update frame from BenchGameComponent.</summary>
        public static void UpdateFrame()
        {
            if (!IsActive) return;

            try
            {
                if (Find.WindowStack != null && Find.WindowStack.WindowsForcePause)
                {
                    var wins = Find.WindowStack.Windows.ToList();
                    for (int i = 0; i < wins.Count; i++)
                    {
                        if (wins[i] != null && wins[i].forcePause)
                        {
                            Find.WindowStack.TryRemove(wins[i], doCloseSound: false);
                        }
                    }
                }

                if (activeTrial == null)
                {
                    if (!StartNextTrial())
                    {
                        CompleteJob();
                        return;
                    }
                    heartbeatClock.Restart();
                    trialWallClock.Restart();
                }

                if (!heartbeatClock.IsRunning || heartbeatClock.ElapsedMilliseconds >= 5000)
                {
                    heartbeatClock.Restart();
                    RimBenchPaths.WriteStatus("running", currentSpec.JobId, CurrentPhaseLabel, CompletedTrials, TotalTrials, $"{activeTrial.DisplayName} (tick {activeTrial.ElapsedTicks})");
                }

                if (activeScheduled.ForceNormal1xSpeed || !UseFastStep)
                {
                    // Run strictly at 1x native Unity TickManager pace:
                    // BenchGameComponent.GameComponentTick() advances activeTrial.OnTick() once per game tick!
                    if (Find.TickManager != null && Find.TickManager.Paused)
                    {
                        Find.TickManager.CurTimeSpeed = TimeSpeed.Normal;
                    }
                    if (activeTrial != null && activeTrial.IsFinished)
                    {
                        FinishActiveTrial();
                    }
                }
                else
                {
                    // Per-trial wall-clock circuit breaker (prevents any bugged mod verb/pawn from hanging a batch)
                    int maxWallSec = (activeTrial is ArenaTrial) ? 90 : 25;
                    if (trialWallClock.ElapsedMilliseconds > maxWallSec * 1000L)
                    {
                        Log.Warning($"[RimBench] Wall-clock circuit breaker ({maxWallSec}s) tripped on '{activeTrial?.DisplayName}' at tick {activeTrial?.ElapsedTicks}; recording partial result and advancing.");
                        FinishActiveTrial();
                        return;
                    }

                    // FastStepper mode: step DoSingleTick() tightly within frame budget
                    int budgetMs = Math.Max(10, Math.Min(250, currentSpec.TicksPerFrameBudgetMs));
                    frameClock.Restart();
                    while (activeTrial != null && !activeTrial.IsFinished && frameClock.ElapsedMilliseconds < budgetMs)
                    {
                        try
                        {
                            Find.TickManager.DoSingleTick();
                            consecutiveTickExceptions = 0;
                        }
                        catch (Exception ex)
                        {
                            consecutiveTickExceptions++;
                            Log.Error($"[RimBench] DoSingleTick exception in '{activeTrial?.DisplayName}': {ex}");
                            if (consecutiveTickExceptions >= 5)
                            {
                                Log.Warning($"[RimBench] Repeated DoSingleTick exceptions ({consecutiveTickExceptions}) in '{activeTrial?.DisplayName}'; aborting trial early.");
                                FinishActiveTrial();
                                return;
                            }
                            break;
                        }
                    }
                    if (activeTrial != null && activeTrial.IsFinished)
                    {
                        FinishActiveTrial();
                    }
                }
            }
            catch (Exception ex)
            {
                Log.Error($"[RimBench] UpdateFrame exception in '{activeTrial?.DisplayName}': {ex}");
                if (activeTrial != null)
                {
                    FinishActiveTrial();
                }
            }
        }

        /// <summary>Called inside every single RimWorld tick (both Normal 1x and FastStepper DoSingleTick).</summary>
        public static void OnGameTick()
        {
            if (!IsActive || activeTrial == null || activeTrial.IsFinished) return;
            try
            {
                activeTrial.OnTick();
            }
            catch (Exception ex)
            {
                Log.Error($"[RimBench] OnTick exception in '{activeTrial?.DisplayName}': {ex}");
                FinishActiveTrial();
            }
        }

        private static bool StartNextTrial()
        {
            consecutiveTickExceptions = 0;
            if (trialQueue.Count == 0) return false;
            activeScheduled = trialQueue.Dequeue();
            CurrentPhaseLabel = activeScheduled.PhaseName;
            activeTrial = activeScheduled.Factory();
            if (activeTrial == null)
            {
                return StartNextTrial();
            }
            RimBenchPaths.WriteStatus("running", currentSpec.JobId, CurrentPhaseLabel, CompletedTrials, TotalTrials, activeTrial.DisplayName);
            try
            {
                activeTrial.Setup();
                if (activeScheduled.DeterministicTickSeed != 0)
                {
                    deterministicBaseSeed = activeScheduled.DeterministicTickSeed;
                    deterministicTickCounter = 0;
                    IsDeterministicTickRngActive = true;
                }
                else
                {
                    IsDeterministicTickRngActive = false;
                }
            }
            catch (Exception ex)
            {
                IsDeterministicTickRngActive = false;
                Log.Error($"[RimBench] Trial Setup failed ({activeTrial.DisplayName}): {ex}");
                sandbox?.CleanupSpawned();
                activeTrial = null;
                CompletedTrials++;
                return StartNextTrial();
            }
            return true;
        }

        private static void FinishActiveTrial()
        {
            consecutiveTickExceptions = 0;
            IsDeterministicTickRngActive = false;
            try
            {
                activeTrial.FinalizeAndRecord();
                activeScheduled.AfterComplete?.Invoke(activeTrial);
            }
            catch (Exception ex)
            {
                Log.Error($"[RimBench] Trial Finalize failed ({activeTrial?.DisplayName}): {ex}");
                sandbox?.CleanupSpawned();
            }
            activeTrial = null;
            activeScheduled = null;
            CompletedTrials++;
            if (sandbox != null && (CompletedTrials <= 3 || CompletedTrials % 25 == 0 || trialQueue.Count == 0))
            {
                Log.Message($"[RimBench] Health @ trial {CompletedTrials}/{TotalTrials}: {sandbox.GetDiagnosticsSummary()}");
            }
            if (CompletedTrials % 50 == 0)
            {
                GC.Collect(GC.MaxGeneration, GCCollectionMode.Optimized, blocking: false);
            }
            if (currentSpec.MaxTrialsPerSession > 0 && CompletedTrials >= currentSpec.MaxTrialsPerSession && trialQueue.Count > 0)
            {
                PauseForSessionRestart();
                return;
            }
        }

        private static void PauseForSessionRestart()
        {
            IsDeterministicTickRngActive = false;
            IsActive = false;
            CurrentPhaseLabel = "PausedForRestart";
            sandbox?.CleanupSpawned();
            RimBenchPaths.WriteStatus("paused_for_restart", currentSpec.JobId, "PausedForRestart", CompletedTrials, TotalTrials, currentOutDir);
            Log.Message($"[RimBench] Reached MaxTrialsPerSession ({currentSpec.MaxTrialsPerSession}); {trialQueue.Count} trial(s) remaining. Exiting cleanly for CLI resume.");

            if (currentSpec.AutoQuit)
            {
                Root.Shutdown();
            }
            else
            {
                BenchAudioMuter.PopJobMute();
            }
        }

        private static void CompleteJob()
        {
            IsDeterministicTickRngActive = false;
            IsActive = false;
            CurrentPhaseLabel = "Completed";
            sandbox?.CleanupSpawned();
            RimBenchPaths.WriteStatus("completed", currentSpec.JobId, "Completed", CompletedTrials, TotalTrials, currentOutDir);
            Log.Message($"[RimBench] Job '{currentSpec.JobId}' COMPLETED ({CompletedTrials} trials). Output -> {currentOutDir}");

            if (currentSpec.AutoQuit)
            {
                Log.Message("[RimBench] AutoQuit enabled -> shutting down RimWorld cleanly.");
                Root.Shutdown();
            }
            else
            {
                BenchAudioMuter.PopJobMute();
            }
        }

        private static void EnqueueFidelityChecks()
        {
            var fs = currentSpec.FidelitySpec ?? new FidelityCheckSpec();
            ThingDef w1 = DefDatabase<ThingDef>.GetNamedSilentFail(fs.TestWeaponDef) ?? DefDatabase<ThingDef>.GetNamedSilentFail("Gun_AssaultRifle");
            ThingDef w2 = DefDatabase<ThingDef>.GetNamedSilentFail(fs.SecondaryWeaponDef);
            int seed1 = currentSpec.Seed + 101;
            int seed2 = currentSpec.Seed + 202;
            int seed3 = currentSpec.Seed + 303;

            if (w1 != null)
            {
                int[] w1Offsets = { 0, 17, 37 };
                for (int k = 0; k < w1Offsets.Length; k++)
                {
                    int s = seed1 + w1Offsets[k];
                    int runIdx = k + 1;
                    RangeTrialResult normRes = null;
                    RangeTrialResult fastRes = null;
                    trialQueue.Enqueue(new ScheduledTrial
                    {
                        Id = $"fid_r1_{runIdx}_1x",
                        PhaseName = "Fidelity_Range1_1x",
                        ForceNormal1xSpeed = true,
                        DeterministicTickSeed = s,
                        Factory = () => new RangeTrial($"fid_r1_{runIdx}_1x", sandbox, w1, "Normal", "Baseline", 10, QualityCategory.Normal, "R1_Standard", "Marine", 22, false, fs.RangeTicks, 64, s, r => normRes = r)
                    });
                    trialQueue.Enqueue(new ScheduledTrial
                    {
                        Id = $"fid_r1_{runIdx}_fast",
                        PhaseName = "Fidelity_Range1_Fast",
                        ForceNormal1xSpeed = false,
                        DeterministicTickSeed = s,
                        Factory = () => new RangeTrial($"fid_r1_{runIdx}_fast", sandbox, w1, "Normal", "Baseline", 10, QualityCategory.Normal, "R1_Standard", "Marine", 22, false, fs.RangeTicks, 64, s, r => fastRes = r),
                        AfterComplete = _ =>
                        {
                            if (normRes != null && fastRes != null)
                                fidelityPairs.Add(FidelityEvaluator.CompareRange($"Range:{w1.defName}#{runIdx}", s, normRes, fastRes));
                        }
                    });
                }
            }

            if (w2 != null)
            {
                string mode = WeaponModeAdapter.GetVariants(w2, true).Count > 1 ? "ActiveMatter" : "Normal";
                RangeTrialResult norm2 = null;
                RangeTrialResult fast2 = null;
                trialQueue.Enqueue(new ScheduledTrial
                {
                    Id = "fid_r2_1x",
                    PhaseName = "Fidelity_Range2_1x",
                    ForceNormal1xSpeed = true,
                    DeterministicTickSeed = seed2,
                    Factory = () => new RangeTrial("fid_r2_1x", sandbox, w2, mode, "HyperSpeed", 10, QualityCategory.Normal, "R1_Standard", "Cataphract", 22, false, fs.RangeTicks, 64, seed2, r => norm2 = r)
                });
                trialQueue.Enqueue(new ScheduledTrial
                {
                    Id = "fid_r2_fast",
                    PhaseName = "Fidelity_Range2_Fast",
                    ForceNormal1xSpeed = false,
                    DeterministicTickSeed = seed2,
                    Factory = () => new RangeTrial("fid_r2_fast", sandbox, w2, mode, "HyperSpeed", 10, QualityCategory.Normal, "R1_Standard", "Cataphract", 22, false, fs.RangeTicks, 64, seed2, r => fast2 = r),
                    AfterComplete = _ =>
                    {
                        if (norm2 != null && fast2 != null)
                            fidelityPairs.Add(FidelityEvaluator.CompareRange($"Range:{w2.defName}[{mode}]", seed2, norm2, fast2));
                    }
                });
            }

            // Small Arena fidelity pair (Pirate vs Pirate @ 1500pt)
            FactionDef pirate = FactionDefOf.Pirate;
            if (pirate != null)
            {
                trialQueue.Enqueue(new ScheduledTrial
                {
                    Id = "fid_arena_1x",
                    PhaseName = "Fidelity_Arena_1x",
                    ForceNormal1xSpeed = true,
                    DeterministicTickSeed = seed3,
                    Factory = () => new ArenaTrial("fid_arena_1x", sandbox, "Arena", fs.ArenaPoints, "OpenField", 0, pirate, pirate, fs.ArenaMaxTicks, seed3, (m, _) => fidNormalArena = m)
                });
                trialQueue.Enqueue(new ScheduledTrial
                {
                    Id = "fid_arena_fast",
                    PhaseName = "Fidelity_Arena_Fast",
                    ForceNormal1xSpeed = false,
                    DeterministicTickSeed = seed3,
                    Factory = () => new ArenaTrial("fid_arena_fast", sandbox, "Arena", fs.ArenaPoints, "OpenField", 0, pirate, pirate, fs.ArenaMaxTicks, seed3, (m, _) => fidFastArena = m),
                    AfterComplete = _ =>
                    {
                        if (fidNormalArena != null && fidFastArena != null)
                            fidelityPairs.Add(FidelityEvaluator.CompareArena($"Arena:{pirate.defName}@{fs.ArenaPoints}", seed3, fidNormalArena, fidFastArena));
                        var rep = FidelityEvaluator.BuildAndSave(currentOutDir, fs.MaxAcceptableDriftPercent, fidelityPairs);
                        if (!rep.Passed && fs.FallbackToNormalSpeedOnDrift)
                        {
                            UseFastStep = false;
                            Log.Warning("[RimBench] Switching to 1x Normal stepping due to fidelity drift.");
                        }
                    }
                });
            }
        }

        private static bool IsBenchmarkableWeapon(ThingDef td, RangeSuiteSpec rs)
        {
            if (td == null || td.equipmentType != EquipmentType.Primary) return false;
            if (td.IsRangedWeapon && !rs.IncludeRanged) return false;
            if (td.IsMeleeWeapon && !rs.IncludeMelee) return false;
            if (!td.IsRangedWeapon && !td.IsMeleeWeapon) return false;

            // Exclude turrets, mechanoid guns, drone guns, Odyssey _Unique duplicates
            string dn = td.defName.ToLowerInvariant();
            if (dn.Contains("turret") || dn.Contains("drone") || dn.EndsWith("_unique")) return false;
            if (td.weaponTags != null && td.weaponTags.Any(t => t.IndexOf("turret", StringComparison.OrdinalIgnoreCase) >= 0 || t.IndexOf("mechanoid", StringComparison.OrdinalIgnoreCase) >= 0 || t.IndexOf("battleship", StringComparison.OrdinalIgnoreCase) >= 0))
                return false;

            if (td.destroyOnDrop)
            {
                // Keep Monolyn Dogma soulbound infantry weapons
                bool isDogma = td.weaponTags != null && td.weaponTags.Any(t => t.Equals("Dogma", StringComparison.OrdinalIgnoreCase)) && !dn.Contains("mech");
                if (!isDogma) return false;
            }

            // Exclude zero-damage utility launchers (Smoke/Tox) and non-projectile spawn/cast verbs (e.g. MR_HSI Verb_Spawn)
            if (td.IsRangedWeapon && td.Verbs != null && td.Verbs.Count > 0)
            {
                VerbProperties v = td.Verbs[0];
                if (v.verbClass == typeof(Verb_ShootOneUse) || v.verbClass == typeof(Verb_Spawn)) return false;
                if (v.verbClass != null && typeof(Verse.AI.Verb_CastBase).IsAssignableFrom(v.verbClass) && v.defaultProjectile == null && !typeof(Verb_ShootBeam).IsAssignableFrom(v.verbClass))
                    return false;
                if (v.defaultProjectile?.projectile != null)
                {
                    int dmg = v.defaultProjectile.projectile.GetDamageAmount(null);
                    if (dmg <= 0 && (v.defaultProjectile.modExtensions == null || v.defaultProjectile.modExtensions.Count == 0))
                        return false;
                }
            }

            if (rs.TargetWeaponDefs != null && rs.TargetWeaponDefs.Count > 0)
            {
                return rs.TargetWeaponDefs.Any(x => x.Equals(td.defName, StringComparison.OrdinalIgnoreCase));
            }
            if (rs.TargetModPackageIds != null && rs.TargetModPackageIds.Count > 0)
            {
                string pid = td.modContentPack?.PackageId ?? "";
                return rs.TargetModPackageIds.Any(x => pid.StartsWith(x, StringComparison.OrdinalIgnoreCase));
            }
            return true;
        }

        private static void EnqueueRangeSuite()
        {
            var rs = currentSpec.RangeSuite;
            QualityCategory qual = BenchPawnFactory.ParseQuality(rs.WeaponQuality);
            QualityCategory fixedQual = BenchPawnFactory.ParseQuality(rs.FixedLineQuality);
            string eventsPath = rs.WriteEventsJsonl ? rangeEventsPath : null;

            var weapons = DefDatabase<ThingDef>.AllDefsListForReading
                .Where(td => IsBenchmarkableWeapon(td, rs))
                .OrderBy(td => td.modContentPack?.PackageId ?? "")
                .ThenBy(td => td.defName)
                .ToList();

            if (rs.MaxWeaponsToRun > 0 && weapons.Count > rs.MaxWeaponsToRun)
            {
                weapons = weapons.Take(rs.MaxWeaponsToRun).ToList();
            }

            // Group light trials first, darkRoom trials second, so BenchSandbox flips roof/glow only twice!
            var lightQueue = new List<ScheduledTrial>();
            var darkQueue = new List<ScheduledTrial>();
            int idx = 0;

            void AddRange(ThingDef wep, string mode, string profile, int skill, QualityCategory q, string scen, string armor, int dist, bool cover, int ticks, int maxTarg)
            {
                int seed = currentSpec.Seed + (++idx);
                string tid = $"{wep.defName}_{mode}_{profile}_s{skill}_{q}_{scen}_{armor}_d{dist}";
                if (completedTrialIds.Contains(tid)) return;
                bool dark = profile.IndexOf("Dark", StringComparison.OrdinalIgnoreCase) >= 0;
                var targetList = dark ? darkQueue : lightQueue;
                targetList.Add(new ScheduledTrial
                {
                    Id = tid,
                    PhaseName = $"Range:{scen}",
                    ForceNormal1xSpeed = false,
                    Factory = () => new RangeTrial(tid, sandbox, wep, mode, profile, skill, q, scen, armor, dist, cover, ticks, maxTarg, seed, AppendRangeResult, eventsPath)
                });
            }

            void AddKillbox(ThingDef wep, string mode, string profile, int skill, QualityCategory q, string scen, string waveArmor, int ticks)
            {
                int seed = currentSpec.Seed + (++idx);
                string tid = $"{wep.defName}_{mode}_{profile}_s{skill}_{q}_{scen}_{waveArmor}";
                if (completedTrialIds.Contains(tid)) return;
                bool dark = profile.IndexOf("Dark", StringComparison.OrdinalIgnoreCase) >= 0;
                var targetList = dark ? darkQueue : lightQueue;
                targetList.Add(new ScheduledTrial
                {
                    Id = tid,
                    PhaseName = $"Killbox:{scen}",
                    ForceNormal1xSpeed = false,
                    Factory = () => new KillboxPlayerTrial(tid, sandbox, wep, mode, profile, skill, q, scen, waveArmor, ticks, seed, AppendRangeResult, eventsPath)
                });
            }

            foreach (ThingDef wep in weapons)
            {
                var variants = WeaponModeAdapter.GetVariants(wep, rs.IncludeActiveModes);
                float maxRange = wep.IsMeleeWeapon ? 1f : (wep.Verbs?.FirstOrDefault()?.range ?? 25f);
                int optDist = wep.IsMeleeWeapon ? 1 : Math.Max(6, Math.Min(22, (int)(maxRange * 0.78f)));
                int longDist = wep.IsMeleeWeapon ? 1 : Math.Max(10, Math.Min(35, (int)(maxRange * 0.90f)));

                foreach (var v in variants)
                {
                    foreach (string profile in rs.Profiles)
                    {
                        bool isDarkCent = profile == "HyperSpeedDarkCentipede";

                        if (rs.Scenarios.Contains("R1_Standard"))
                        {
                            if (isDarkCent)
                            {
                                int dCent = wep.IsMeleeWeapon ? 1 : Math.Min(20, Math.Max(6, (int)(maxRange * 0.85f)));
                                AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Centipede", dCent, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                            }
                            else if (profile == "Baseline")
                            {
                                AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Marine", optDist, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                                AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Cataphract", optDist, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                                if (!wep.IsMeleeWeapon && longDist >= optDist + 6)
                                {
                                    AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Cataphract", longDist, true, rs.TrialTicks, rs.MaxTargetsPerTrial);
                                }
                                if (rs.ExtraShooterSkills != null && rs.ExtraShooterSkills.Count > 0 && HasCustomClass(wep))
                                {
                                    foreach (int exSkill in rs.ExtraShooterSkills)
                                    {
                                        AddRange(wep, v.ModeKey, profile, exSkill, qual, "R1_Standard", "Cataphract", optDist, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                                    }
                                }
                            }
                            else
                            {
                                AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Cataphract", optDist, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                                int dCent = wep.IsMeleeWeapon ? 1 : Math.Min(20, Math.Max(6, (int)(maxRange * 0.85f)));
                                AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R1_Standard", "Centipede", dCent, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                            }
                        }

                        if (rs.Scenarios.Contains("R2_Swarm") && (profile == "Baseline" || isDarkCent))
                        {
                            string swarmArmor = isDarkCent ? "Centipede" : "Flak";
                            int dSwarm = wep.IsMeleeWeapon ? 1 : Math.Min(20, Math.Max(6, (int)(maxRange * 0.82f)));
                            AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R2_Swarm", swarmArmor, dSwarm, false, rs.TrialTicks, 9);
                        }

                        if (rs.Scenarios.Contains("R2_LinePierce") && profile == "Baseline" && !wep.IsMeleeWeapon)
                        {
                            AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R2_LinePierce", "Marine", optDist, false, rs.TrialTicks, 5);
                        }

                        if (rs.Scenarios.Contains("R3_ChargeTrack") && profile == "Baseline" && !wep.IsMeleeWeapon)
                        {
                            AddRange(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R3_ChargeTrack", "Marine", 35, false, rs.TrialTicks, 1);
                        }

                        if (rs.Scenarios.Contains("R4A_KillboxArc") && (profile == "Baseline" || isDarkCent) && !wep.IsMeleeWeapon)
                        {
                            string waveArmor = isDarkCent ? "Centipede" : "Marine";
                            AddKillbox(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R4A_KillboxArc", waveArmor, rs.KillboxTrialTicks);
                        }
                        if (rs.Scenarios.Contains("R4A_KillboxChoke") && profile == "Baseline" && (wep.IsMeleeWeapon || maxRange <= 24f))
                        {
                            AddKillbox(wep, v.ModeKey, profile, rs.ShooterSkill, qual, "R4A_KillboxChoke", "Marine", rs.KillboxTrialTicks);
                        }
                    }

                    // Fixed engagement line checks (30 & 35 tiles @ FixedLineQuality + FixedLineSkill; out-of-range weapons record 0 at zero runtime cost)
                    if (rs.IncludeFixedLineChecks && !wep.IsMeleeWeapon)
                    {
                        AddRange(wep, v.ModeKey, "Baseline", rs.FixedLineSkill, fixedQual, "R1_Fixed30", "Cataphract", 30, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                        AddRange(wep, v.ModeKey, "Baseline", rs.FixedLineSkill, fixedQual, "R1_Fixed35", "Cataphract", 35, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                        if (rs.Profiles.Contains("HyperSpeed"))
                        {
                            AddRange(wep, v.ModeKey, "HyperSpeed", rs.FixedLineSkill, fixedQual, "R1_Fixed30", "Cataphract", 30, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                            AddRange(wep, v.ModeKey, "HyperSpeed", rs.FixedLineSkill, fixedQual, "R1_Fixed35", "Cataphract", 35, false, rs.TrialTicks, rs.MaxTargetsPerTrial);
                        }
                    }
                }
            }

            foreach (var t in lightQueue) trialQueue.Enqueue(t);
            foreach (var t in darkQueue) trialQueue.Enqueue(t);
        }

        private static bool HasCustomClass(ThingDef wep)
        {
            if (wep.Verbs == null) return false;
            foreach (var v in wep.Verbs)
            {
                if (v.verbClass != null && v.verbClass.Namespace != "Verse" && v.verbClass.Namespace != "RimWorld") return true;
                var pc = v.defaultProjectile?.thingClass;
                if (pc != null && pc.Namespace != "Verse" && pc.Namespace != "RimWorld") return true;
            }
            return false;
        }

        private static void EnqueueRangeTrial(ThingDef wep, string mode, string profile, int skill, QualityCategory qual, string scen, string armor, int dist, bool cover, int ticks, int maxTarg, int seed)
        {
            string tid = $"{wep.defName}_{mode}_{profile}_s{skill}_{scen}_{armor}_d{dist}";
            trialQueue.Enqueue(new ScheduledTrial
            {
                PhaseName = $"Range:{scen}",
                ForceNormal1xSpeed = false,
                Factory = () => new RangeTrial(tid, sandbox, wep, mode, profile, skill, qual, scen, armor, dist, cover, ticks, maxTarg, seed, AppendRangeResult, rangeEventsPath)
            });
        }

        private static void EnqueueKillboxPlayerTrial(ThingDef wep, string mode, string profile, int skill, QualityCategory qual, string scen, string waveArmor, int ticks, int seed)
        {
            string tid = $"{wep.defName}_{mode}_{profile}_s{skill}_{scen}_{waveArmor}";
            trialQueue.Enqueue(new ScheduledTrial
            {
                PhaseName = $"Killbox:{scen}",
                ForceNormal1xSpeed = false,
                Factory = () => new KillboxPlayerTrial(tid, sandbox, wep, mode, profile, skill, qual, scen, waveArmor, ticks, seed, AppendRangeResult, rangeEventsPath)
            });
        }

        private sealed class ArenaParticipant
        {
            public FactionDef Faction;
            public RaidStrategyDef Strategy;
            public string PawnGroupSelector;
            public string Label;
        }

        private static void EnqueueArenaSuite()
        {
            var ar = currentSpec.ArenaSuite;
            var allCombatFactions = DefDatabase<FactionDef>.AllDefsListForReading
                .Where(f => f != null && !f.isPlayer && f.pawnGroupMakers != null && f.pawnGroupMakers.Any(g => g.kindDef == PawnGroupKindDefOf.Combat))
                .ToList();

            var strategyMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (ar.FactionRaidStrategies != null)
            {
                foreach (var kv in ar.FactionRaidStrategies)
                {
                    if (!string.IsNullOrWhiteSpace(kv.Key) && !string.IsNullOrWhiteSpace(kv.Value))
                    {
                        strategyMap[kv.Key.Trim()] = kv.Value.Trim();
                    }
                }
            }

            var groupMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (ar.FactionPawnGroups != null)
            {
                foreach (var kv in ar.FactionPawnGroups)
                {
                    if (!string.IsNullOrWhiteSpace(kv.Key) && !string.IsNullOrWhiteSpace(kv.Value))
                    {
                        groupMap[kv.Key.Trim()] = kv.Value.Trim();
                    }
                }
            }

            ArenaParticipant MakeParticipant(FactionDef fdef, string explicitStratName = null, string explicitGroupSelector = null)
            {
                if (fdef == null) return null;
                string stratName = explicitStratName;
                if (string.IsNullOrWhiteSpace(stratName))
                {
                    strategyMap.TryGetValue(fdef.defName, out stratName);
                }
                string groupSel = explicitGroupSelector;
                if (string.IsNullOrWhiteSpace(groupSel))
                {
                    groupMap.TryGetValue(fdef.defName, out groupSel);
                }
                groupSel = string.IsNullOrWhiteSpace(groupSel) ? null : groupSel.Trim();

                RaidStrategyDef strat = null;
                if (!string.IsNullOrWhiteSpace(stratName))
                {
                    strat = DefDatabase<RaidStrategyDef>.GetNamedSilentFail(stratName);
                    if (strat == null)
                    {
                        Log.Warning($"[RimBench] Specified RaidStrategyDef '{stratName}' for '{fdef.defName}' not found.");
                    }
                }
                string lbl = fdef.defName;
                if (strat != null) lbl += "@" + strat.defName;
                if (groupSel != null) lbl += "#" + groupSel;
                return new ArenaParticipant { Faction = fdef, Strategy = strat, PawnGroupSelector = groupSel, Label = lbl };
            }

            void ParseParticipantSpec(string raw, out string factionName, out string stratOverride, out string groupOverride)
            {
                factionName = raw.Trim();
                stratOverride = null;
                groupOverride = null;

                int atIdx = factionName.IndexOf('@');
                int hashIdx = factionName.IndexOf('#');
                if (atIdx < 0 && hashIdx < 0) return;

                if (atIdx >= 0 && (hashIdx < 0 || atIdx < hashIdx))
                {
                    string afterAt = factionName.Substring(atIdx + 1);
                    factionName = factionName.Substring(0, atIdx).Trim();
                    int subHash = afterAt.IndexOf('#');
                    if (subHash >= 0)
                    {
                        stratOverride = afterAt.Substring(0, subHash).Trim();
                        groupOverride = afterAt.Substring(subHash + 1).Trim();
                    }
                    else
                    {
                        stratOverride = afterAt.Trim();
                    }
                }
                else
                {
                    string afterHash = factionName.Substring(hashIdx + 1);
                    factionName = factionName.Substring(0, hashIdx).Trim();
                    int subAt = afterHash.IndexOf('@');
                    if (subAt >= 0)
                    {
                        groupOverride = afterHash.Substring(0, subAt).Trim();
                        stratOverride = afterHash.Substring(subAt + 1).Trim();
                    }
                    else
                    {
                        groupOverride = afterHash.Trim();
                    }
                }
            }

            List<ArenaParticipant> ResolveList(List<string> names)
            {
                var res = new List<ArenaParticipant>();
                if (names == null || names.Count == 0) return res;
                var seenLbl = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (string raw in names)
                {
                    if (string.IsNullOrWhiteSpace(raw)) continue;
                    ParseParticipantSpec(raw, out string fName, out string stratOverride, out string groupOverride);
                    var match = allCombatFactions.FirstOrDefault(f => f.defName.Equals(fName, StringComparison.OrdinalIgnoreCase));
                    if (match != null)
                    {
                        var part = MakeParticipant(match, stratOverride, groupOverride);
                        if (part != null && seenLbl.Add(part.Label)) res.Add(part);
                    }
                }
                return res;
            }

            List<ArenaParticipant> vanillaBase = ResolveList(ar.VanillaBaselineFactions);
            List<ArenaParticipant> secondaryList = ResolveList(ar.SecondaryFactions);
            List<ArenaParticipant> anchorList = (ar.AnchorFactions != null && ar.AnchorFactions.Count > 0)
                ? ResolveList(ar.AnchorFactions)
                : vanillaBase;
            var highConfSet = new HashSet<string>(ar.ExtraHighConfidenceFactions ?? new List<string>(), StringComparer.OrdinalIgnoreCase);
            var vanillaSet = new HashSet<string>(vanillaBase.Select(f => f.Faction.defName), StringComparer.OrdinalIgnoreCase);

            List<ArenaParticipant> subjects;
            if (ar.SubjectFactions != null && ar.SubjectFactions.Count > 0)
            {
                subjects = ResolveList(ar.SubjectFactions);
            }
            else if (ar.ModdedPlusVanillaBaselinesOnly)
            {
                subjects = allCombatFactions
                    .Where(f =>
                        f.modContentPack == null ||
                        string.IsNullOrEmpty(f.modContentPack.PackageId) ||
                        !f.modContentPack.PackageId.StartsWith("ludeon.rimworld", StringComparison.OrdinalIgnoreCase) ||
                        vanillaSet.Contains(f.defName))
                    .Select(f => MakeParticipant(f))
                    .Where(p => p != null)
                    .ToList();
            }
            else
            {
                subjects = allCombatFactions.Select(f => MakeParticipant(f)).Where(p => p != null).ToList();
            }

            var seenPairs = new HashSet<string>();
            int idx = 0;

            void EnqueuePair(int pts, string terrain, ArenaParticipant fa, ArenaParticipant fb, int rounds)
            {
                if (fa == null || fb == null || string.Equals(fa.Label, fb.Label, StringComparison.OrdinalIgnoreCase) || rounds <= 0) return;
                string pk = MakePairKey(pts, terrain, fa.Label, fb.Label);
                if (!seenPairs.Add(pk)) return;
                for (int r = 1; r <= rounds; r++)
                {
                    int round = r;
                    string mid = $"arena_{pts}_{terrain}_{fa.Label}_vs_{fb.Label}_r{round}";
                    int seed = currentSpec.Seed + (++idx) * 31;
                    if (completedTrialIds.Contains(mid)) continue;
                    trialQueue.Enqueue(new ScheduledTrial
                    {
                        Id = mid,
                        PhaseName = $"Arena_{pts}pt",
                        ForceNormal1xSpeed = false,
                        Factory = () => new ArenaTrial(
                            mid, sandbox, "Arena", pts, terrain, round, fa.Faction, fb.Faction,
                            ar.MaxMatchTicks, seed, AppendArenaResult,
                            fa.Strategy, fb.Strategy, ar.SquadSpawnSpacing,
                            ar.OpenFieldHalfSeparation, ar.MidCoverHalfSeparation,
                            ar.ExecuteCustomRaidStrategyWorker,
                            fa.PawnGroupSelector, fb.PawnGroupSelector)
                    });
                }
            }

            string sched = ar.SchedulingMode ?? "AllPairs";

            foreach (int pts in ar.PointTiers)
            {
                foreach (string terrain in ar.Terrains)
                {
                    if (sched.Equals("AllPairs", StringComparison.OrdinalIgnoreCase))
                    {
                        for (int i = 0; i < subjects.Count; i++)
                        {
                            for (int j = i + 1; j < subjects.Count; j++)
                            {
                                ArenaParticipant fa = subjects[i];
                                ArenaParticipant fb = subjects[j];
                                bool hasVanilla = vanillaSet.Contains(fa.Faction.defName) || vanillaSet.Contains(fb.Faction.defName);
                                bool hasHighConf = highConfSet.Contains(fa.Faction.defName) || highConfSet.Contains(fb.Faction.defName);
                                int rounds = (hasVanilla && hasHighConf)
                                    ? ar.RoundsHighConfidenceVsVanilla
                                    : (hasVanilla ? ar.RoundsVsVanillaBaseline : ar.RoundsVsModded);
                                EnqueuePair(pts, terrain, fa, fb, rounds);
                            }
                        }
                        foreach (ArenaParticipant sec in secondaryList)
                        {
                            foreach (ArenaParticipant anc in anchorList)
                            {
                                EnqueuePair(pts, terrain, sec, anc, ar.RoundsSecondaryVsAnchor);
                            }
                        }
                    }
                    else if (sched.Equals("Anchor", StringComparison.OrdinalIgnoreCase))
                    {
                        foreach (ArenaParticipant subj in subjects)
                        {
                            bool isHighConf = highConfSet.Contains(subj.Faction.defName);
                            foreach (ArenaParticipant anc in anchorList)
                            {
                                int rounds = (isHighConf && vanillaSet.Contains(anc.Faction.defName))
                                    ? ar.RoundsHighConfidenceVsVanilla
                                    : (vanillaSet.Contains(anc.Faction.defName) ? ar.RoundsVsVanillaBaseline : ar.RoundsVsModded);
                                EnqueuePair(pts, terrain, subj, anc, rounds);
                            }
                        }
                        foreach (ArenaParticipant sec in secondaryList)
                        {
                            foreach (ArenaParticipant anc in anchorList)
                            {
                                EnqueuePair(pts, terrain, sec, anc, ar.RoundsSecondaryVsAnchor);
                            }
                        }
                    }
                    else
                    {
                        // Legacy behavior
                        List<ArenaParticipant> compareList = (ar.CompareFactions != null && ar.CompareFactions.Count > 0)
                            ? ResolveList(ar.CompareFactions)
                            : allCombatFactions.Where(f => !vanillaBase.Any(v => v.Faction == f)).Select(f => MakeParticipant(f)).Where(p => p != null).ToList();

                        foreach (ArenaParticipant subj in subjects)
                        {
                            foreach (ArenaParticipant vbase in vanillaBase)
                            {
                                int rounds = highConfSet.Contains(subj.Faction.defName) ? ar.RoundsHighConfidenceVsVanilla : ar.RoundsVsVanillaBaseline;
                                EnqueuePair(pts, terrain, subj, vbase, rounds);
                            }
                            foreach (ArenaParticipant cmp in compareList)
                            {
                                EnqueuePair(pts, terrain, subj, cmp, ar.RoundsVsModded);
                            }
                        }
                    }
                }

                // R4-B Killbox EvP Breach Test per tier
                if (ar.IncludeKillboxEvP)
                {
                    var evpPool = new List<ArenaParticipant>();
                    var seenEvp = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (var p in subjects.Concat(secondaryList).Concat(vanillaBase))
                    {
                        if (p != null && seenEvp.Add(p.Label)) evpPool.Add(p);
                    }
                    foreach (ArenaParticipant atk in evpPool)
                    {
                        for (int r = 1; r <= ar.KillboxEvPRounds; r++)
                        {
                            int round = r;
                            string mid = $"killbox_evp_{pts}_{atk.Label}_r{round}";
                            int seed = currentSpec.Seed + (++idx) * 37;
                            if (completedTrialIds.Contains(mid)) continue;
                            trialQueue.Enqueue(new ScheduledTrial
                            {
                                Id = mid,
                                PhaseName = $"KillboxEvP_{pts}pt",
                                ForceNormal1xSpeed = false,
                                Factory = () => new ArenaTrial(
                                    mid, sandbox, "KillboxEvP", pts, "KillboxEvP", round, atk.Faction, null,
                                    ar.MaxMatchTicks, seed, AppendArenaResult,
                                    atk.Strategy, null, ar.SquadSpawnSpacing,
                                    ar.OpenFieldHalfSeparation, ar.MidCoverHalfSeparation,
                                    ar.ExecuteCustomRaidStrategyWorker,
                                    atk.PawnGroupSelector, null)
                            });
                        }
                    }
                }
            }
        }

        private static void LoadResumeIds()
        {
            void ReadCsvIds(string path, out bool hasContent)
            {
                hasContent = false;
                if (!File.Exists(path)) return;
                try
                {
                    using var sr = new StreamReader(path, Encoding.UTF8);
                    string line;
                    bool first = true;
                    while ((line = sr.ReadLine()) != null)
                    {
                        if (string.IsNullOrWhiteSpace(line)) continue;
                        if (first)
                        {
                            first = false;
                            hasContent = true;
                            continue;
                        }
                        string id = ExtractFirstCsvField(line);
                        if (!string.IsNullOrEmpty(id)) completedTrialIds.Add(id);
                    }
                }
                catch (Exception ex)
                {
                    Log.Warning($"[RimBench] Failed reading resume CSV '{path}': {ex.Message}");
                }
            }

            ReadCsvIds(rangeCsvPath, out bool hasRange);
            initializedRangeCsv = hasRange;

            ReadCsvIds(arenaMatchesCsvPath, out bool hasArena);
            initializedArenaCsv = hasArena && File.Exists(arenaPawnKindsCsvPath);

            if (completedTrialIds.Count > 0)
            {
                Log.Message($"[RimBench] Resume enabled: loaded {completedTrialIds.Count} completed trial IDs.");
            }
        }

        private static string ExtractFirstCsvField(string line)
        {
            if (string.IsNullOrEmpty(line)) return "";
            if (line[0] == '"')
            {
                int i = 1;
                var sb = new StringBuilder();
                while (i < line.Length)
                {
                    if (line[i] == '"')
                    {
                        if (i + 1 < line.Length && line[i + 1] == '"')
                        {
                            sb.Append('"');
                            i += 2;
                            continue;
                        }
                        break;
                    }
                    sb.Append(line[i]);
                    i++;
                }
                return sb.ToString();
            }
            int comma = line.IndexOf(',');
            return comma >= 0 ? line.Substring(0, comma) : line;
        }

        private static string MakePairKey(int pts, string terrain, string a, string b)
        {
            return string.CompareOrdinal(a, b) <= 0 ? $"{pts}|{terrain}|{a}|{b}" : $"{pts}|{terrain}|{b}|{a}";
        }

        private static void AppendRangeResult(RangeTrialResult res)
        {
            if (res == null) return;
            if (!initializedRangeCsv)
            {
                File.WriteAllText(rangeCsvPath, RangeTrialResult.CsvHeader + "\n", new UTF8Encoding(false));
                initializedRangeCsv = true;
            }
            File.AppendAllText(rangeCsvPath, res.ToCsvRow() + "\n", new UTF8Encoding(false));
        }

        private static void AppendArenaResult(ArenaMatchResult match, List<ArenaPawnKindRow> pkRows)
        {
            if (match == null) return;
            if (!initializedArenaCsv)
            {
                File.WriteAllText(arenaMatchesCsvPath, ArenaMatchResult.CsvHeader + "\n", new UTF8Encoding(false));
                File.WriteAllText(arenaPawnKindsCsvPath, ArenaPawnKindRow.CsvHeader + "\n", new UTF8Encoding(false));
                initializedArenaCsv = true;
            }
            File.AppendAllText(arenaMatchesCsvPath, match.ToCsvRow() + "\n", new UTF8Encoding(false));
            if (pkRows != null && pkRows.Count > 0)
            {
                var sb = new StringBuilder();
                foreach (var row in pkRows) sb.AppendLine(row.ToCsvRow());
                File.AppendAllText(arenaPawnKindsCsvPath, sb.ToString(), new UTF8Encoding(false));
            }
        }

        private static void WriteMetaSnapshot()
        {
            var meta = new
            {
                JobId = currentSpec.JobId,
                Seed = currentSpec.Seed,
                StartedUtc = DateTime.UtcNow.ToString("o"),
                RimWorldVersion = VersionControl.CurrentVersionStringWithRev,
                ActiveMods = ModsConfig.ActiveModsInLoadOrder.Select(m => new { m.PackageId, m.Name }).ToList(),
                Spec = currentSpec
            };
            RimBenchPaths.WriteJsonAtomic(Path.Combine(currentOutDir, "meta.json"), meta);
        }
    }
}
