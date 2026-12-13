using System;
using System.Collections.Generic;
using System.Linq;
using RimBench.Adapters;
using RimBench.Core;
using RimBench.Telemetry;
using RimWorld;
using Verse;
using Verse.AI;

namespace RimBench.Scenarios
{
    /// <summary>
    /// R4-A Player-Side Killbox Defense Trial:
    ///   - R4A_KillboxArc: 5 defenders on a 24-tile sandbag+wall embrasure line facing a 1-tile entry choke.
    ///   - R4A_KillboxChoke: 3 melee blockers + 4 shooters inside a 14-tile short-range choke box.
    /// Measures per-colonist effective DPS, stray-bullet bonus, friendly fire rate, wall self-damage, and clear speed.
    /// </summary>
    public class KillboxPlayerTrial : IBenchTrial
    {
        public string TrialId { get; }
        public string DisplayName => $"{WeaponDef.defName}[{ModeKey}]/{ProfileKey}/{Scenario}/{WaveTargetArmor}";
        public bool IsFinished { get; private set; }
        public int ElapsedTicks { get; private set; }

        public readonly ThingDef WeaponDef;
        public readonly string ModeKey;
        public readonly string ProfileKey;
        public readonly int ShooterSkill;
        public readonly QualityCategory Quality;
        public readonly string Scenario; // R4A_KillboxArc or R4A_KillboxChoke
        public readonly string WaveTargetArmor; // Flak / Marine / Centipede
        public readonly int MaxTicks;
        public readonly int Seed;

        private readonly BenchSandbox sandbox;
        private readonly Action<RangeTrialResult> onResult;
        private readonly string eventsJsonlPath;

        private readonly List<Pawn> defenders = new List<Pawn>();
        private readonly List<Pawn> attackers = new List<Pawn>();
        private IntVec3 entrySpawnCell;
        private int totalWaveSize;
        private int spawnedSoFar;

        public KillboxPlayerTrial(
            string trialId,
            BenchSandbox sandbox,
            ThingDef weaponDef,
            string modeKey,
            string profileKey,
            int shooterSkill,
            QualityCategory quality,
            string scenario,
            string waveTargetArmor,
            int maxTicks,
            int seed,
            Action<RangeTrialResult> onResult,
            string eventsJsonlPath = null)
        {
            TrialId = trialId;
            this.sandbox = sandbox;
            WeaponDef = weaponDef;
            ModeKey = modeKey;
            ProfileKey = profileKey;
            ShooterSkill = shooterSkill;
            Quality = quality;
            Scenario = scenario;
            WaveTargetArmor = waveTargetArmor;
            MaxTicks = maxTicks;
            Seed = seed;
            this.onResult = onResult;
            this.eventsJsonlPath = eventsJsonlPath;
        }

        public void Setup()
        {
            Rand.PushState(Seed);
            try
            {
                bool dark = ProfileKey.IndexOf("Dark", StringComparison.OrdinalIgnoreCase) >= 0;
                sandbox.PrepareCleanArea(darkRoom: dark);

                string expectedDmgDef = WeaponDef.Verbs != null && WeaponDef.Verbs.Count > 0
                    ? (WeaponDef.Verbs[0].defaultProjectile?.projectile?.damageDef?.defName ?? "")
                    : "";
                BenchTelemetry.BeginTrial(TrialId, WeaponDef.defName, expectedDmgDef);

                defenders.Clear();
                attackers.Clear();
                totalWaveSize = WaveTargetArmor == "Centipede" ? 6 : 15;
                spawnedSoFar = 0;

                if (Scenario == "R4A_KillboxChoke")
                {
                    sandbox.BuildKillboxChoke(out var blockerCells, out var shooterCells, out entrySpawnCell);
                    // 3 Marine-armored blockers holding the 1-tile door
                    ThingDef blockerWep = WeaponDef.IsMeleeWeapon ? WeaponDef : (DefDatabase<ThingDef>.GetNamedSilentFail("MeleeWeapon_LongSword") ?? WeaponDef);
                    for (int i = 0; i < blockerCells.Count; i++)
                    {
                        Pawn b = BenchPawnFactory.SpawnStandardShooter(
                            sandbox, blockerCells[i], blockerWep, WeaponDef.IsMeleeWeapon ? ModeKey : "Normal",
                            ProfileKey, ShooterSkill, Quality);
                        BenchPawnFactory.EquipBenchmarkArmor(b, "Marine");
                        BenchTelemetry.RegisterPawn(b, BenchTeam.TeamA);
                        defenders.Add(b);
                    }
                    // 4 shooters behind blockers
                    if (!WeaponDef.IsMeleeWeapon)
                    {
                        for (int i = 0; i < Math.Min(4, shooterCells.Count); i++)
                        {
                            Pawn s = BenchPawnFactory.SpawnStandardShooter(
                                sandbox, shooterCells[i], WeaponDef, ModeKey, ProfileKey, ShooterSkill, Quality);
                            BenchPawnFactory.EquipBenchmarkArmor(s, "Marine");
                            BenchTelemetry.RegisterPawn(s, BenchTeam.TeamA);
                            defenders.Add(s);
                        }
                    }
                }
                else
                {
                    sandbox.BuildKillboxArc(out var defCells, out entrySpawnCell, out _);
                    int count = Math.Min(5, defCells.Count);
                    for (int i = 0; i < count; i++)
                    {
                        Pawn d = BenchPawnFactory.SpawnStandardShooter(
                            sandbox, defCells[i], WeaponDef, ModeKey, ProfileKey, ShooterSkill, Quality);
                        BenchPawnFactory.EquipBenchmarkArmor(d, "Marine");
                        BenchTelemetry.RegisterPawn(d, BenchTeam.TeamA);
                        defenders.Add(d);
                    }
                }

                // Spawn first batch of attackers outside the choke funnel
                SpawnWaveBatch(Math.Min(5, totalWaveSize));
            }
            finally
            {
                Rand.PopState();
            }
        }

        private void SpawnWaveBatch(int count)
        {
            for (int i = 0; i < count && spawnedSoFar < totalWaveSize; i++)
            {
                int dx = (i % 5) - 2;
                int dz = i / 5;
                IntVec3 c = new IntVec3(entrySpawnCell.x + dx, 0, entrySpawnCell.z + dz);
                if (!c.InBounds(sandbox.Map)) c = entrySpawnCell;
                Pawn a = BenchPawnFactory.SpawnArmorDummy(sandbox, c, WaveTargetArmor, passiveTarget: false);
                BenchTelemetry.RegisterPawn(a, BenchTeam.TeamB);
                attackers.Add(a);
                spawnedSoFar++;
            }
        }

        public void OnTick()
        {
            if (IsFinished) return;
            ElapsedTicks++;

            // Trickle remaining wave batches every 180 ticks to simulate realistic killbox funneling
            if (spawnedSoFar < totalWaveSize && ElapsedTicks % 180 == 0)
            {
                SpawnWaveBatch(Math.Min(4, totalWaveSize - spawnedSoFar));
            }

            if (ElapsedTicks % 30 == 1)
            {
                var aliveDef = defenders.Where(p => p != null && !p.Dead && !p.Downed && p.Spawned).ToList();
                var aliveAtk = attackers.Where(p => p != null && !p.Dead && !p.Downed && p.Spawned).ToList();

                if (aliveDef.Count == 0 || (aliveAtk.Count == 0 && spawnedSoFar >= totalWaveSize))
                {
                    IsFinished = true;
                    return;
                }

                // Defenders engage closest visible attacker
                foreach (Pawn d in aliveDef)
                {
                    sandbox.StabilizeNeeds(d);
                    if (d.equipment?.Primary != null)
                    {
                        WeaponModeAdapter.TopUpAmmoIfNeeded(d.equipment.Primary, d);
                    }
                    Pawn nearest = aliveAtk.OrderBy(a => a.Position.DistanceToSquared(d.Position)).FirstOrDefault();
                    if (nearest != null)
                    {
                        BenchPawnFactory.ForceAttackTarget(d, nearest);
                    }
                }

                // Attackers rush closest defender through the killbox choke
                foreach (Pawn a in aliveAtk)
                {
                    Pawn nearestDef = aliveDef.OrderBy(d => d.Position.DistanceToSquared(a.Position)).FirstOrDefault();
                    if (nearestDef != null && a.jobs != null && a.CurJobDef != JobDefOf.AttackMelee)
                    {
                        Job j = JobMaker.MakeJob(JobDefOf.AttackMelee, nearestDef);
                        a.jobs.StartJob(j, JobCondition.InterruptForced);
                    }
                }
            }

            if (ElapsedTicks >= MaxTicks)
            {
                IsFinished = true;
            }
        }

        public void FinalizeAndRecord()
        {
            BenchTelemetry.EndTrial();
            if (!string.IsNullOrEmpty(eventsJsonlPath))
            {
                BenchTelemetry.AppendEventsJsonl(eventsJsonlPath);
            }

            int activeShooters = Math.Max(1, Scenario == "R4A_KillboxChoke" && !WeaponDef.IsMeleeWeapon ? 4 : defenders.Count);
            float perDefenderDirect = BenchTelemetry.TotalDirectDamage / activeShooters;
            float perDefenderDerived = BenchTelemetry.TotalDerivedDamage / activeShooters;

            string topDmg = string.Join(";", BenchTelemetry.DamageBreakdown
                .OrderByDescending(kv => kv.Value).Take(4)
                .Select(kv => $"{kv.Key}:{kv.Value:0.#}"));
            string topParts = string.Join(";", BenchTelemetry.HitParts
                .OrderByDescending(kv => kv.Value).Take(4)
                .Select(kv => $"{kv.Key}:{kv.Value}"));

            var res = new RangeTrialResult
            {
                TrialId = TrialId,
                ModPackageId = WeaponDef.modContentPack?.PackageId ?? "unknown",
                WeaponDef = WeaponDef.defName,
                WeaponLabel = WeaponDef.label ?? WeaponDef.defName,
                ModeKey = ModeKey,
                ProfileKey = ProfileKey,
                ShooterSkill = ShooterSkill,
                Quality = Quality.ToString(),
                Scenario = Scenario,
                TargetArmor = WaveTargetArmor,
                Distance = Scenario == "R4A_KillboxChoke" ? 14 : 24,
                TargetHasCover = false,
                ElapsedTicks = ElapsedTicks,
                ShotsFired = BenchTelemetry.TotalShotsFired,
                DirectHits = BenchTelemetry.TotalDirectHits,
                StrayHits = BenchTelemetry.TotalStrayHits,
                FriendlyHits = BenchTelemetry.TotalFriendlyHits,
                DirectDamage = perDefenderDirect,
                DerivedDamage = perDefenderDerived,
                FriendlyDamage = BenchTelemetry.TotalFriendlyDamage,
                BuildingDamage = BenchTelemetry.TotalBuildingDamage,
                MeasuredAvgCycleSec = BenchTelemetry.ComputeMeasuredAvgCycleSeconds(),
                DeflectedCount = BenchTelemetry.TotalDeflected,
                DiminishedCount = BenchTelemetry.TotalDiminished,
                VitalHits = BenchTelemetry.TotalVitalHits,
                Downs = BenchTelemetry.TotalDowns,
                Kills = BenchTelemetry.TotalKills,
                InstantKills = BenchTelemetry.TotalInstantKills,
                AvgTTDSec = BenchTelemetry.TotalDowns > 0 ? (ElapsedTicks / 60f) / BenchTelemetry.TotalDowns : 0f,
                AvgTTKSec = BenchTelemetry.TotalKills > 0 ? (ElapsedTicks / 60f) / BenchTelemetry.TotalKills : 0f,
                ChargeStopDist = 0f,
                TopDamageDefs = topDmg,
                TopHitParts = topParts,
                DamageFirst3s = BenchTelemetry.DamageFirst3s / activeShooters,
                DamageFirst5s = BenchTelemetry.DamageFirst5s / activeShooters,
                FirstVolleyDamage = BenchTelemetry.FirstVolleyDamage / activeShooters
            };

            onResult?.Invoke(res);
            sandbox.CleanupSpawned();
        }
    }
}
