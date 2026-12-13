using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using RimBench.Adapters;
using RimBench.Core;
using RimBench.Telemetry;
using RimWorld;
using Verse;
using Verse.AI;

namespace RimBench.Scenarios
{
    public class RangeTrialResult
    {
        public string TrialId;
        public string ModPackageId;
        public string WeaponDef;
        public string WeaponLabel;
        public string ModeKey;
        public string ProfileKey;
        public int ShooterSkill;
        public string Quality;
        public string Scenario;
        public string TargetArmor;
        public int Distance;
        public bool TargetHasCover;
        public int ElapsedTicks;
        public int ShotsFired;
        public int DirectHits;
        public int StrayHits;
        public int FriendlyHits;
        public float DirectDamage;
        public float DerivedDamage;
        public float FriendlyDamage;
        public float BuildingDamage;
        public float TotalEnemyDamage => DirectDamage + DerivedDamage;
        public float MeasuredDPS => ElapsedTicks > 0 ? TotalEnemyDamage / (ElapsedTicks / 60f) : 0f;
        public float PrimaryTargetDPS => ElapsedTicks > 0 ? DirectDamage / (ElapsedTicks / 60f) : 0f;
        public float MeasuredAvgCycleSec;
        public float HitRate => ShotsFired > 0 ? (float)(DirectHits + StrayHits) / ShotsFired : 0f;
        public float DeflectRate => (DirectHits + StrayHits) > 0 ? (float)DeflectedCount / (DirectHits + StrayHits) : 0f;
        public float VitalHitRate => (DirectHits + StrayHits) > 0 ? (float)VitalHits / (DirectHits + StrayHits) : 0f;
        public int DeflectedCount;
        public int DiminishedCount;
        public int VitalHits;
        public int Downs;
        public int Kills;
        public int InstantKills;
        public float AvgTTDSec;
        public float AvgTTKSec;
        public float ChargeStopDist; // For R3_ChargeTrack: distance when target downed (0 if reached shooter)
        public string TopDamageDefs;
        public string TopHitParts;
        public float DamageFirst3s;
        public float DamageFirst5s;
        public float FirstVolleyDamage;

        public static string CsvHeader =>
            "trial_id,mod_package_id,weapon_def,weapon_label,mode,profile,skill,quality,scenario,target_armor,distance,target_cover,elapsed_ticks,shots_fired,direct_hits,stray_hits,friendly_hits,direct_dmg,derived_dmg,friendly_dmg,building_dmg,total_enemy_dmg,measured_dps,primary_dps,measured_cycle_sec,hit_rate,deflect_rate,vital_hit_rate,downs,kills,instant_kills,avg_ttd_sec,avg_ttk_sec,charge_stop_dist,top_damage_defs,top_hit_parts,dmg_first_3s,dmg_first_5s,first_volley_dmg";

        public string ToCsvRow()
        {
            string Esc(string s) => "\"" + (s ?? "").Replace("\"", "\"\"") + "\"";
            string F(float v) => v.ToString("0.####", CultureInfo.InvariantCulture);
            return string.Join(",",
                Esc(TrialId), Esc(ModPackageId), Esc(WeaponDef), Esc(WeaponLabel), Esc(ModeKey),
                Esc(ProfileKey), ShooterSkill, Esc(Quality), Esc(Scenario), Esc(TargetArmor),
                Distance, TargetHasCover ? 1 : 0, ElapsedTicks, ShotsFired, DirectHits, StrayHits, FriendlyHits,
                F(DirectDamage), F(DerivedDamage), F(FriendlyDamage), F(BuildingDamage), F(TotalEnemyDamage),
                F(MeasuredDPS), F(PrimaryTargetDPS), F(MeasuredAvgCycleSec), F(HitRate), F(DeflectRate), F(VitalHitRate),
                Downs, Kills, InstantKills, F(AvgTTDSec), F(AvgTTKSec), F(ChargeStopDist),
                Esc(TopDamageDefs), Esc(TopHitParts), F(DamageFirst3s), F(DamageFirst5s), F(FirstVolleyDamage));
        }
    }

    /// <summary>
    /// Controlled single/swarm/line/charge shooting range trial (R1, R2_Swarm, R2_LinePierce, R3_ChargeTrack).
    /// Supports both ranged & melee weapons and respawns replacement targets on kill up to MaxTargets.
    /// </summary>
    public class RangeTrial : IBenchTrial
    {
        public string TrialId { get; }
        public string DisplayName => $"{WeaponDef.defName}[{ModeKey}]/{ProfileKey}/{Scenario}/{TargetArmor}@{Distance}";
        public bool IsFinished { get; private set; }
        public int ElapsedTicks { get; private set; }

        public readonly ThingDef WeaponDef;
        public readonly string ModeKey;
        public readonly string ProfileKey;
        public readonly int ShooterSkill;
        public readonly QualityCategory Quality;
        public readonly string Scenario;
        public readonly string TargetArmor;
        public readonly int Distance;
        public readonly bool TargetHasCover;
        public readonly int MaxTicks;
        public readonly int MaxTargets;
        public readonly int Seed;

        private readonly BenchSandbox sandbox;
        private readonly Action<RangeTrialResult> onResult;
        private readonly string eventsJsonlPath;

        private Pawn shooter;
        private readonly List<Pawn> targets = new List<Pawn>();
        private int totalTargetsSpawned;
        private IntVec3 shooterCell;
        private IntVec3 primaryTargetCell;
        private float chargeStopDist = -1f;
        private bool outOfRange;

        public RangeTrialResult LastResult { get; private set; }

        public RangeTrial(
            string trialId,
            BenchSandbox sandbox,
            ThingDef weaponDef,
            string modeKey,
            string profileKey,
            int shooterSkill,
            QualityCategory quality,
            string scenario,
            string targetArmor,
            int distance,
            bool targetHasCover,
            int maxTicks,
            int maxTargets,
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
            TargetArmor = targetArmor;
            Distance = distance;
            TargetHasCover = targetHasCover;
            MaxTicks = maxTicks;
            MaxTargets = maxTargets;
            Seed = seed;
            this.onResult = onResult;
            this.eventsJsonlPath = eventsJsonlPath;
        }

        public void Setup()
        {
            if (Scenario == "R1_Fixed30" || Scenario == "R1_Fixed35")
            {
                float maxRng = WeaponDef.IsMeleeWeapon ? 1f : (WeaponDef.Verbs?.FirstOrDefault()?.range ?? 0f);
                if (WeaponDef.IsMeleeWeapon || maxRng < Distance - 0.01f)
                {
                    BenchTelemetry.BeginTrial(TrialId, WeaponDef.defName, "");
                    outOfRange = true;
                    IsFinished = true;
                    return;
                }
            }

            Rand.PushState(Seed);
            try
            {
                bool dark = ProfileKey.IndexOf("Dark", StringComparison.OrdinalIgnoreCase) >= 0;
                sandbox.PrepareCleanArea(darkRoom: dark);

                string expectedDmgDef = WeaponDef.Verbs != null && WeaponDef.Verbs.Count > 0
                    ? (WeaponDef.Verbs[0].defaultProjectile?.projectile?.damageDef?.defName ?? "")
                    : "";
                BenchTelemetry.BeginTrial(TrialId, WeaponDef.defName, expectedDmgDef);

                int actualDist = WeaponDef.IsMeleeWeapon ? 1 : Math.Max(2, Distance);
                int cx = sandbox.Center.x;
                int cz = sandbox.Center.z;
                shooterCell = new IntVec3(cx, 0, cz - actualDist / 2);
                primaryTargetCell = new IntVec3(cx, 0, shooterCell.z + actualDist);

                shooter = BenchPawnFactory.SpawnStandardShooter(
                    sandbox, shooterCell, WeaponDef, ModeKey, ProfileKey, ShooterSkill, Quality);
                BenchTelemetry.RegisterPawn(shooter, BenchTeam.TeamA);

                if (TargetHasCover && !WeaponDef.IsMeleeWeapon)
                {
                    sandbox.BuildCoverLine(primaryTargetCell, 2, facingNorth: false);
                }

                SpawnInitialTargets();
            }
            finally
            {
                Rand.PopState();
            }
        }

        private void SpawnInitialTargets()
        {
            targets.Clear();
            totalTargetsSpawned = 0;

            if (Scenario == "R2_Swarm")
            {
                // 3x3 cluster (or 3x3 Centipedes in DarkCentipede meta to measure authentic stray-bullet DPS!)
                int step = TargetArmor == "Centipede" ? 2 : 1;
                for (int dx = -1; dx <= 1; dx++)
                {
                    for (int dz = -1; dz <= 1; dz++)
                    {
                        IntVec3 c = new IntVec3(primaryTargetCell.x + dx * step, 0, primaryTargetCell.z + dz * step);
                        Pawn t = BenchPawnFactory.SpawnArmorDummy(sandbox, c, TargetArmor, passiveTarget: true);
                        BenchTelemetry.RegisterPawn(t, BenchTeam.TeamB);
                        targets.Add(t);
                        totalTargetsSpawned++;
                        if (dx == 0 && dz == 0) BenchTelemetry.PrimaryTargetPawnId = t.thingIDNumber;
                    }
                }
            }
            else if (Scenario == "R2_LinePierce")
            {
                // 1x5 column behind primary target to test railgun/piercing/trail weapons
                int step = TargetArmor == "Centipede" ? 2 : 1;
                for (int i = 0; i < 5; i++)
                {
                    IntVec3 c = new IntVec3(primaryTargetCell.x, 0, primaryTargetCell.z + i * step);
                    Pawn t = BenchPawnFactory.SpawnArmorDummy(sandbox, c, TargetArmor, passiveTarget: true);
                    BenchTelemetry.RegisterPawn(t, BenchTeam.TeamB);
                    targets.Add(t);
                    totalTargetsSpawned++;
                    if (i == 0) BenchTelemetry.PrimaryTargetPawnId = t.thingIDNumber;
                }
            }
            else if (Scenario == "R3_ChargeTrack")
            {
                // Single charger rushing from primaryTargetCell towards shooterCell
                Pawn t = BenchPawnFactory.SpawnArmorDummy(sandbox, primaryTargetCell, TargetArmor, passiveTarget: false);
                BenchTelemetry.RegisterPawn(t, BenchTeam.TeamB);
                targets.Add(t);
                totalTargetsSpawned++;
                BenchTelemetry.PrimaryTargetPawnId = t.thingIDNumber;
            }
            else
            {
                // R1_Standard single dummy
                Pawn t = BenchPawnFactory.SpawnArmorDummy(sandbox, primaryTargetCell, TargetArmor, passiveTarget: true);
                BenchTelemetry.RegisterPawn(t, BenchTeam.TeamB);
                targets.Add(t);
                totalTargetsSpawned++;
                BenchTelemetry.PrimaryTargetPawnId = t.thingIDNumber;
            }
        }

        public void OnTick()
        {
            if (IsFinished) return;
            ElapsedTicks++;

            if (shooter == null || shooter.Dead || shooter.Downed)
            {
                IsFinished = true;
                return;
            }

            if (ElapsedTicks % 30 == 0)
            {
                sandbox.StabilizeNeeds(shooter);
                if (shooter.equipment?.Primary != null)
                {
                    WeaponModeAdapter.TopUpAmmoIfNeeded(shooter.equipment.Primary, shooter);
                }
            }

            // Pick active living target (keep airborne PawnFlyer targets alive until they land!)
            Pawn currentTarget = targets.FirstOrDefault(t => t != null && !t.Dead && !t.Downed && (t.Spawned || t.ParentHolder is PawnFlyer));

            if (Scenario == "R3_ChargeTrack")
            {
                if (currentTarget == null)
                {
                    // Charger stopped before reaching shooter!
                    if (chargeStopDist < 0f && targets.Count > 0 && targets[0] != null)
                    {
                        chargeStopDist = targets[0].Position.DistanceTo(shooter.Position);
                    }
                    IsFinished = true;
                    return;
                }

                if (currentTarget.ParentHolder is PawnFlyer)
                {
                    if (ElapsedTicks >= MaxTicks) IsFinished = true;
                    return;
                }

                float dist = currentTarget.Position.DistanceTo(shooter.Position);
                if (dist <= 1.6f)
                {
                    chargeStopDist = 0f;
                    IsFinished = true;
                    return;
                }

                // Drive charger straight toward shooter
                if (ElapsedTicks % 15 == 1 && currentTarget.jobs != null)
                {
                    if (currentTarget.CurJobDef != JobDefOf.AttackMelee)
                    {
                        Job rush = JobMaker.MakeJob(JobDefOf.AttackMelee, shooter);
                        currentTarget.jobs.StartJob(rush, JobCondition.InterruptForced);
                    }
                }
                BenchPawnFactory.ForceAttackTarget(shooter, currentTarget);
            }
            else
            {
                // Keep passive dummies standing still so accuracy & AoE stay controlled
                if (ElapsedTicks % 20 == 1)
                {
                    for (int i = 0; i < targets.Count; i++)
                    {
                        Pawn t = targets[i];
                        if (t != null && !t.Dead && !t.Downed && t.Spawned)
                        {
                            BenchPawnFactory.HoldPosition(t);
                        }
                    }
                }

                // Respawn replacement target in R1 when downed/dead so DPS is measured over full window
                if (currentTarget == null)
                {
                    if (Scenario == "R1_Standard" && totalTargetsSpawned < MaxTargets)
                    {
                        Pawn prev = targets.LastOrDefault();
                        if (prev != null)
                        {
                            if (prev.ParentHolder is PawnFlyer flyer)
                            {
                                try { if (!flyer.Destroyed) flyer.Destroy(DestroyMode.Vanish); }
                                catch { try { if (flyer.Spawned) flyer.DeSpawn(DestroyMode.Vanish); } catch { } }
                            }
                            try { if (!prev.Destroyed) prev.Destroy(DestroyMode.Vanish); }
                            catch { try { if (prev.Spawned) prev.DeSpawn(DestroyMode.Vanish); } catch { } }
                        }
                        targets.Clear();
                        Pawn next = BenchPawnFactory.SpawnArmorDummy(sandbox, primaryTargetCell, TargetArmor, passiveTarget: true);
                        BenchTelemetry.RegisterPawn(next, BenchTeam.TeamB);
                        BenchTelemetry.PrimaryTargetPawnId = next.thingIDNumber;
                        targets.Add(next);
                        totalTargetsSpawned++;
                        currentTarget = next;
                    }
                    else
                    {
                        IsFinished = true;
                        return;
                    }
                }

                if (!(currentTarget.ParentHolder is PawnFlyer))
                {
                    BenchPawnFactory.ForceAttackTarget(shooter, currentTarget);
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
            if (outOfRange)
            {
                LastResult = new RangeTrialResult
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
                    TargetArmor = TargetArmor,
                    Distance = Distance,
                    TargetHasCover = TargetHasCover,
                    TopDamageDefs = "OUT_OF_RANGE",
                    TopHitParts = ""
                };
                onResult?.Invoke(LastResult);
                return;
            }
            if (!string.IsNullOrEmpty(eventsJsonlPath))
            {
                BenchTelemetry.AppendEventsJsonl(eventsJsonlPath);
            }

            string topDmg = string.Join(";", BenchTelemetry.DamageBreakdown
                .OrderByDescending(kv => kv.Value).Take(4)
                .Select(kv => $"{kv.Key}:{kv.Value:0.#}"));
            string topParts = string.Join(";", BenchTelemetry.HitParts
                .OrderByDescending(kv => kv.Value).Take(4)
                .Select(kv => $"{kv.Key}:{kv.Value}"));

            // Compute average interval per down/kill (seconds)
            float avgTtd = BenchTelemetry.TotalDowns > 0 ? (ElapsedTicks / 60f) / BenchTelemetry.TotalDowns : 0f;
            float avgTtk = BenchTelemetry.TotalKills > 0 ? (ElapsedTicks / 60f) / BenchTelemetry.TotalKills : 0f;

            LastResult = new RangeTrialResult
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
                TargetArmor = TargetArmor,
                Distance = Distance,
                TargetHasCover = TargetHasCover,
                ElapsedTicks = ElapsedTicks,
                ShotsFired = BenchTelemetry.TotalShotsFired,
                DirectHits = BenchTelemetry.TotalDirectHits,
                StrayHits = BenchTelemetry.TotalStrayHits,
                FriendlyHits = BenchTelemetry.TotalFriendlyHits,
                DirectDamage = BenchTelemetry.TotalDirectDamage,
                DerivedDamage = BenchTelemetry.TotalDerivedDamage,
                FriendlyDamage = BenchTelemetry.TotalFriendlyDamage,
                BuildingDamage = BenchTelemetry.TotalBuildingDamage,
                MeasuredAvgCycleSec = BenchTelemetry.ComputeMeasuredAvgCycleSeconds(),
                DeflectedCount = BenchTelemetry.TotalDeflected,
                DiminishedCount = BenchTelemetry.TotalDiminished,
                VitalHits = BenchTelemetry.TotalVitalHits,
                Downs = BenchTelemetry.TotalDowns,
                Kills = BenchTelemetry.TotalKills,
                InstantKills = BenchTelemetry.TotalInstantKills,
                AvgTTDSec = avgTtd,
                AvgTTKSec = avgTtk,
                ChargeStopDist = chargeStopDist >= 0f ? chargeStopDist : 0f,
                TopDamageDefs = topDmg,
                TopHitParts = topParts,
                DamageFirst3s = BenchTelemetry.DamageFirst3s,
                DamageFirst5s = BenchTelemetry.DamageFirst5s,
                FirstVolleyDamage = BenchTelemetry.FirstVolleyDamage
            };

            onResult?.Invoke(LastResult);
            sandbox.CleanupSpawned();
        }
    }
}
