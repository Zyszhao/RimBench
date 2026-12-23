using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using RimWorld;
using Verse;

namespace RimBench.Telemetry
{
    public enum BenchTeam
    {
        None = 0,
        TeamA = 1,
        TeamB = 2
    }

    public class DamageTelemetryEvent
    {
        public int Tick { get; set; }
        public string TrialId { get; set; }
        public string InstigatorKind { get; set; }
        public int InstigatorId { get; set; }
        public int InstigatorTeam { get; set; }
        public string VictimKind { get; set; }
        public int VictimId { get; set; }
        public int VictimTeam { get; set; }
        public bool VictimIsBuilding { get; set; }
        public string WeaponDef { get; set; }
        public string DamageDef { get; set; }
        public float RawAmount { get; set; }
        public float ArmorPenetration { get; set; }
        public float DealtAmount { get; set; }
        public bool Deflected { get; set; }
        public bool Diminished { get; set; }
        public bool Headshot { get; set; }
        public bool VitalOrganHit { get; set; }
        public string HitPartDef { get; set; }
        public bool IsFriendlyFire { get; set; }
        public bool IsDerivedDamage { get; set; }
        public bool IsStrayHit { get; set; }
    }

    public class PawnCombatStats
    {
        public int PawnId;
        public string PawnKindDef;
        public string RaceDef;
        public string WeaponDef;
        public float CombatPower;
        public BenchTeam Team;
        public int ShotsFired;
        public int ShotsHit;
        public float DirectDamageDealt;
        public float DerivedDamageDealt;
        public float FriendlyDamageDealt;
        public float BuildingDamageDealt;
        public float DamageTaken;
        public int DeflectedOut;
        public int DiminishedOut;
        public int VitalHitsOut;
        public int InstantKillsOut;
        public int KillsOut;
        public int DownsOut;
        public int FirstShotTick = -1;
        public int LastShotTick = -1;
        public int DownedTick = -1;
        public int KilledTick = -1;
        public bool InstantKilled;
        public bool PermanentLimbLost;
        public List<int> ShotTicks = new List<int>();
    }

    /// <summary>
    /// Central thread-safe-on-main-thread telemetry recorder active ONLY during benchmark trials.
    /// </summary>
    public static class BenchTelemetry
    {
        public static bool IsRecording { get; private set; }
        public static string CurrentTrialId { get; private set; } = "";
        public static string ActiveExpectedWeaponDef { get; private set; } = "";
        public static string ActiveExpectedDamageDef { get; private set; } = "";
        public static int PrimaryTargetPawnId { get; set; } = -1;
        public static int TrialStartTick { get; private set; }

        private static readonly Dictionary<int, BenchTeam> PawnTeams = new Dictionary<int, BenchTeam>();
        private static Faction arenaFactionA;
        private static Faction arenaFactionB;
        private static readonly Dictionary<int, PawnCombatStats> StatsByPawn = new Dictionary<int, PawnCombatStats>();
        private static readonly List<DamageTelemetryEvent> TrialEvents = new List<DamageTelemetryEvent>();
        private static readonly Dictionary<string, float> DamageByDef = new Dictionary<string, float>();
        private static readonly Dictionary<string, int> HitPartCounts = new Dictionary<string, int>();

        public static int TotalShotsFired { get; private set; }
        public static int TotalDirectHits { get; private set; }
        public static int TotalStrayHits { get; private set; }
        public static int TotalFriendlyHits { get; private set; }
        public static float TotalDirectDamage { get; private set; }
        public static float TotalDerivedDamage { get; private set; }
        public static float TotalFriendlyDamage { get; private set; }
        public static float TotalBuildingDamage { get; private set; }
        public static float DamageFirst3s { get; private set; }
        public static float DamageFirst5s { get; private set; }
        public static float FirstVolleyDamage { get; private set; }
        private static int firstTeamAShotTick = -1;
        public static int TotalDeflected { get; private set; }
        public static int TotalDiminished { get; private set; }
        public static int TotalVitalHits { get; private set; }
        public static int TotalHeadshots { get; private set; }
        public static int TotalDowns { get; private set; }
        public static int TotalKills { get; private set; }
        public static int TotalInstantKills { get; private set; }
        public static List<int> TargetDownTicks { get; } = new List<int>();
        public static List<int> TargetKillTicks { get; } = new List<int>();
        public static List<int> BurstStartTicks { get; } = new List<int>();
        private static int lastShotGlobalTick = -9999;

        public static IReadOnlyDictionary<int, PawnCombatStats> PawnStats => StatsByPawn;
        public static IReadOnlyDictionary<string, float> DamageBreakdown => DamageByDef;
        public static IReadOnlyDictionary<string, int> HitParts => HitPartCounts;
        public static IReadOnlyList<DamageTelemetryEvent> Events => TrialEvents;

        public static void BeginTrial(string trialId, string expectedWeaponDef = "", string expectedDamageDef = "")
        {
            IsRecording = true;
            CurrentTrialId = trialId ?? "";
            ActiveExpectedWeaponDef = expectedWeaponDef ?? "";
            ActiveExpectedDamageDef = expectedDamageDef ?? "";
            PrimaryTargetPawnId = -1;
            TrialStartTick = Find.TickManager?.TicksGame ?? 0;

            PawnTeams.Clear();
            arenaFactionA = null;
            arenaFactionB = null;
            StatsByPawn.Clear();
            TrialEvents.Clear();
            DamageByDef.Clear();
            HitPartCounts.Clear();
            TargetDownTicks.Clear();
            TargetKillTicks.Clear();
            BurstStartTicks.Clear();
            lastShotGlobalTick = -9999;

            TotalShotsFired = 0;
            TotalDirectHits = 0;
            TotalStrayHits = 0;
            TotalFriendlyHits = 0;
            TotalDirectDamage = 0f;
            TotalDerivedDamage = 0f;
            TotalFriendlyDamage = 0f;
            TotalBuildingDamage = 0f;
            DamageFirst3s = 0f;
            DamageFirst5s = 0f;
            FirstVolleyDamage = 0f;
            firstTeamAShotTick = -1;
            TotalDeflected = 0;
            TotalDiminished = 0;
            TotalVitalHits = 0;
            TotalHeadshots = 0;
            TotalDowns = 0;
            TotalKills = 0;
            TotalInstantKills = 0;
        }

        public static void EndTrial()
        {
            IsRecording = false;
            arenaFactionA = null;
            arenaFactionB = null;
        }

        public static void SetArenaFactions(Faction factionA, Faction factionB)
        {
            arenaFactionA = factionA;
            arenaFactionB = factionB;
        }

        public static void RegisterPawn(Pawn p, BenchTeam team)
        {
            if (p == null) return;
            PawnTeams[p.thingIDNumber] = team;
            if (!StatsByPawn.ContainsKey(p.thingIDNumber))
            {
                StatsByPawn[p.thingIDNumber] = new PawnCombatStats
                {
                    PawnId = p.thingIDNumber,
                    PawnKindDef = p.kindDef?.defName ?? "Unknown",
                    RaceDef = p.def?.defName ?? "Unknown",
                    WeaponDef = p.equipment?.Primary?.def?.defName ?? "Unarmed",
                    CombatPower = p.kindDef?.combatPower ?? 0f,
                    Team = team
                };
            }
        }

        public static BenchTeam GetTeam(Thing t)
        {
            if (t == null) return BenchTeam.None;
            return PawnTeams.TryGetValue(t.thingIDNumber, out BenchTeam team) ? team : BenchTeam.None;
        }

        private static PawnCombatStats GetOrCreateSupportInstigatorStats(Thing instigator, BenchTeam iTeam, string weaponOrDmgDef)
        {
            if (instigator == null || iTeam == BenchTeam.None) return null;
            if (StatsByPawn.TryGetValue(instigator.thingIDNumber, out var existing)) return existing;
            if (instigator is Pawn) return null;

            var st = new PawnCombatStats
            {
                PawnId = instigator.thingIDNumber,
                PawnKindDef = instigator.def?.defName ?? "SupportUnit",
                RaceDef = "SupportUnit",
                WeaponDef = string.IsNullOrEmpty(weaponOrDmgDef) ? "Ordnance" : weaponOrDmgDef,
                CombatPower = 0f,
                Team = iTeam
            };
            StatsByPawn[instigator.thingIDNumber] = st;
            return st;
        }

        private static BenchTeam GetEffectiveTeam(Thing t)
        {
            if (t == null) return BenchTeam.None;
            BenchTeam team = GetTeam(t);
            if (team != BenchTeam.None) return team;
            if (arenaFactionA != null && arenaFactionB != null && arenaFactionA != arenaFactionB && t.Faction != null)
            {
                if (t.Faction == arenaFactionA) return BenchTeam.TeamA;
                if (t.Faction == arenaFactionB) return BenchTeam.TeamB;
            }
            return BenchTeam.None;
        }

        public static bool AreArenaHostile(Thing a, Thing b, out bool hostile)
        {
            hostile = false;
            if (!IsRecording || a == null || b == null) return false;
            BenchTeam ta = GetEffectiveTeam(a);
            BenchTeam tb = GetEffectiveTeam(b);
            if (a.Destroyed || b.Destroyed || a == b)
            {
                if (ta != BenchTeam.None || tb != BenchTeam.None)
                {
                    hostile = false;
                    return true;
                }
                return false;
            }
            if (ta == BenchTeam.None || tb == BenchTeam.None)
            {
                if (arenaFactionA != null && arenaFactionB != null && ta != tb)
                {
                    Thing other = ta == BenchTeam.None ? a : b;
                    if (other.Faction != arenaFactionA && other.Faction != arenaFactionB)
                    {
                        hostile = false;
                        return true;
                    }
                }
                return false;
            }
            hostile = ta != tb;
            return true;
        }

        public static bool AreArenaHostile(Thing t, Faction fac, out bool hostile)
        {
            hostile = false;
            if (!IsRecording || t == null || fac == null || arenaFactionA == null || arenaFactionB == null) return false;
            BenchTeam tt = GetEffectiveTeam(t);
            if (tt == BenchTeam.None) return false;
            if (t.Destroyed)
            {
                hostile = false;
                return true;
            }
            if (arenaFactionA == arenaFactionB)
            {
                if (fac == arenaFactionA)
                {
                    hostile = true;
                    return true;
                }
                hostile = false;
                return true;
            }
            if (fac == arenaFactionA)
            {
                hostile = tt == BenchTeam.TeamB;
                return true;
            }
            if (fac == arenaFactionB)
            {
                hostile = tt == BenchTeam.TeamA;
                return true;
            }
            hostile = false;
            return true;
        }

        public static bool AreArenaFactionsHostile(Faction fac, Faction other, out bool hostile)
        {
            hostile = false;
            if (!IsRecording || fac == null || other == null || arenaFactionA == null || arenaFactionB == null || arenaFactionA == arenaFactionB) return false;
            if ((fac == arenaFactionA && other == arenaFactionB) || (fac == arenaFactionB && other == arenaFactionA))
            {
                hostile = true;
                return true;
            }
            return false;
        }

        public static void RecordShotFired(Pawn caster, Verb verb)
        {
            if (!IsRecording || caster == null) return;
            BenchTeam team = GetTeam(caster);
            if (team == BenchTeam.None) return;

            int now = Find.TickManager?.TicksGame ?? 0;
            TotalShotsFired++;

            // Track burst cycle intervals (gap > 25 ticks = new burst cycle)
            if (team == BenchTeam.TeamA && (now - lastShotGlobalTick > 25 || BurstStartTicks.Count == 0))
            {
                BurstStartTicks.Add(now);
            }
            if (team == BenchTeam.TeamA)
            {
                if (firstTeamAShotTick < 0) firstTeamAShotTick = now;
                lastShotGlobalTick = now;
            }

            if (StatsByPawn.TryGetValue(caster.thingIDNumber, out var st))
            {
                st.ShotsFired++;
                if (st.FirstShotTick < 0) st.FirstShotTick = now;
                st.LastShotTick = now;
                st.ShotTicks.Add(now);
            }
        }

        public static void RecordDamage(Thing victim, DamageInfo dinfo, DamageWorker.DamageResult result)
        {
            if (!IsRecording || victim == null || result == null) return;

            BenchTeam vTeam = GetTeam(victim);
            BenchTeam iTeam = GetEffectiveTeam(dinfo.Instigator);
            bool victimIsBuilding = victim is Building;

            // Ignore unrelated world damage
            if (vTeam == BenchTeam.None && iTeam == BenchTeam.None) return;

            int now = Find.TickManager?.TicksGame ?? 0;
            float dealt = result.totalDamageDealt;
            bool friendly = iTeam != BenchTeam.None && vTeam != BenchTeam.None && iTeam == vTeam;
            bool stray = PrimaryTargetPawnId >= 0 && victim is Pawn vp && vp.thingIDNumber != PrimaryTargetPawnId && !friendly;

            string dmgDefName = dinfo.Def?.defName ?? "Unknown";
            string wepDefName = dinfo.Weapon?.defName ?? "";
            bool isDerived = false;
            if (!string.IsNullOrEmpty(ActiveExpectedWeaponDef))
            {
                if (!string.IsNullOrEmpty(wepDefName) && wepDefName != ActiveExpectedWeaponDef)
                {
                    isDerived = true;
                }
                else if (string.IsNullOrEmpty(wepDefName) && iTeam == BenchTeam.TeamA)
                {
                    isDerived = true;
                }
                else if (!string.IsNullOrEmpty(ActiveExpectedDamageDef) && dmgDefName != ActiveExpectedDamageDef)
                {
                    isDerived = true;
                }
            }

            BodyPartRecord hitPart = result.LastHitPart ?? dinfo.HitPart;
            string partDefName = hitPart?.def?.defName ?? "";
            bool vitalHit = false;
            if (hitPart?.def != null)
            {
                if (hitPart.def.tags != null)
                {
                    for (int i = 0; i < hitPart.def.tags.Count; i++)
                    {
                        BodyPartTagDef tag = hitPart.def.tags[i];
                        if (tag == BodyPartTagDefOf.BloodPumpingSource ||
                            tag == BodyPartTagDefOf.ConsciousnessSource ||
                            tag == BodyPartTagDefOf.BreathingPathway)
                        {
                            vitalHit = true;
                            break;
                        }
                    }
                }
                if (hitPart.def == BodyPartDefOf.Head || hitPart.def == BodyPartDefOf.Heart || hitPart.def.defName == "Brain" || hitPart.def.defName == "Neck")
                {
                    vitalHit = true;
                }
            }

            if (!string.IsNullOrEmpty(partDefName))
            {
                HitPartCounts[partDefName] = HitPartCounts.TryGetValue(partDefName, out int c) ? c + 1 : 1;
            }
            if (dealt > 0f)
            {
                DamageByDef[dmgDefName] = DamageByDef.TryGetValue(dmgDefName, out float acc) ? acc + dealt : dealt;
            }

            if (victimIsBuilding)
            {
                TotalBuildingDamage += dealt;
                var bst = GetOrCreateSupportInstigatorStats(dinfo.Instigator, iTeam, string.IsNullOrEmpty(wepDefName) ? dmgDefName : wepDefName);
                if (bst != null)
                {
                    bst.BuildingDamageDealt += dealt;
                }
            }
            else if (friendly)
            {
                TotalFriendlyHits++;
                TotalFriendlyDamage += dealt;
                var fst = GetOrCreateSupportInstigatorStats(dinfo.Instigator, iTeam, string.IsNullOrEmpty(wepDefName) ? dmgDefName : wepDefName);
                if (fst != null)
                {
                    fst.FriendlyDamageDealt += dealt;
                }
            }
            else
            {
                if (stray) TotalStrayHits++;
                else TotalDirectHits++;

                if (isDerived) TotalDerivedDamage += dealt;
                else TotalDirectDamage += dealt;

                int relTick = now - TrialStartTick;
                if (relTick <= 180) DamageFirst3s += dealt;
                if (relTick <= 300) DamageFirst5s += dealt;
                if (firstTeamAShotTick >= 0 && now - firstTeamAShotTick <= 60) FirstVolleyDamage += dealt;

                if (result.deflected) TotalDeflected++;
                if (result.diminished) TotalDiminished++;
                if (result.headshot) TotalHeadshots++;
                if (vitalHit) TotalVitalHits++;

                var ist = GetOrCreateSupportInstigatorStats(dinfo.Instigator, iTeam, string.IsNullOrEmpty(wepDefName) ? dmgDefName : wepDefName);
                if (ist != null)
                {
                    ist.ShotsHit++;
                    if (isDerived) ist.DerivedDamageDealt += dealt;
                    else ist.DirectDamageDealt += dealt;
                    if (result.deflected) ist.DeflectedOut++;
                    if (result.diminished) ist.DiminishedOut++;
                    if (vitalHit) ist.VitalHitsOut++;
                }
            }

            if (StatsByPawn.TryGetValue(victim.thingIDNumber, out var vst))
            {
                vst.DamageTaken += dealt;
                if (result.hediffs != null)
                {
                    for (int i = 0; i < result.hediffs.Count; i++)
                    {
                        if (result.hediffs[i] is Hediff_MissingPart)
                        {
                            vst.PermanentLimbLost = true;
                            break;
                        }
                    }
                }
            }

            TrialEvents.Add(new DamageTelemetryEvent
            {
                Tick = now - TrialStartTick,
                TrialId = CurrentTrialId,
                InstigatorKind = (dinfo.Instigator as Pawn)?.kindDef?.defName ?? "",
                InstigatorId = dinfo.Instigator?.thingIDNumber ?? -1,
                InstigatorTeam = (int)iTeam,
                VictimKind = (victim as Pawn)?.kindDef?.defName ?? victim.def?.defName ?? "",
                VictimId = victim.thingIDNumber,
                VictimTeam = (int)vTeam,
                VictimIsBuilding = victimIsBuilding,
                WeaponDef = wepDefName,
                DamageDef = dmgDefName,
                RawAmount = dinfo.Amount,
                ArmorPenetration = dinfo.ArmorPenetrationInt,
                DealtAmount = dealt,
                Deflected = result.deflected,
                Diminished = result.diminished,
                Headshot = result.headshot,
                VitalOrganHit = vitalHit,
                HitPartDef = partDefName,
                IsFriendlyFire = friendly,
                IsDerivedDamage = isDerived,
                IsStrayHit = stray
            });
        }

        public static void RecordPawnDowned(Pawn pawn, DamageInfo? dinfo)
        {
            if (!IsRecording || pawn == null) return;
            BenchTeam vTeam = GetTeam(pawn);
            if (vTeam == BenchTeam.None) return;

            int relTick = (Find.TickManager?.TicksGame ?? 0) - TrialStartTick;
            if (StatsByPawn.TryGetValue(pawn.thingIDNumber, out var vst) && vst.DownedTick < 0)
            {
                vst.DownedTick = relTick;
                if (vTeam == BenchTeam.TeamB)
                {
                    TotalDowns++;
                    TargetDownTicks.Add(relTick);
                }
            }
            BenchTeam iTeam = GetEffectiveTeam(dinfo?.Instigator);
            var ist = GetOrCreateSupportInstigatorStats(dinfo?.Instigator, iTeam, dinfo?.Weapon?.defName ?? dinfo?.Def?.defName);
            if (ist != null)
            {
                ist.DownsOut++;
            }
        }

        public static void RecordPawnKilled(Pawn pawn, DamageInfo? dinfo)
        {
            if (!IsRecording || pawn == null) return;
            BenchTeam vTeam = GetTeam(pawn);
            if (vTeam == BenchTeam.None) return;

            int relTick = (Find.TickManager?.TicksGame ?? 0) - TrialStartTick;
            bool instantKill = false;
            if (StatsByPawn.TryGetValue(pawn.thingIDNumber, out var vst))
            {
                if (vst.KilledTick < 0)
                {
                    vst.KilledTick = relTick;
                    // Instant kill: killed while previously healthy (very few hits / never downed earlier)
                    if (vst.DownedTick < 0 && vst.DamageTaken <= (dinfo?.Amount ?? 999f) * 1.6f)
                    {
                        instantKill = true;
                        vst.InstantKilled = true;
                    }
                    if (vTeam == BenchTeam.TeamB)
                    {
                        TotalKills++;
                        TargetKillTicks.Add(relTick);
                        if (instantKill) TotalInstantKills++;
                    }
                }
            }
            BenchTeam iTeam = GetEffectiveTeam(dinfo?.Instigator);
            var ist = GetOrCreateSupportInstigatorStats(dinfo?.Instigator, iTeam, dinfo?.Weapon?.defName ?? dinfo?.Def?.defName);
            if (ist != null)
            {
                ist.KillsOut++;
                if (instantKill) ist.InstantKillsOut++;
            }
        }

        public static float ComputeMeasuredAvgCycleSeconds()
        {
            if (BurstStartTicks.Count < 2) return 0f;
            float sum = 0f;
            int cnt = 0;
            for (int i = 1; i < BurstStartTicks.Count; i++)
            {
                int diff = BurstStartTicks[i] - BurstStartTicks[i - 1];
                if (diff > 10 && diff < 1200)
                {
                    sum += diff / 60f;
                    cnt++;
                }
            }
            return cnt > 0 ? sum / cnt : 0f;
        }

        public static void AppendEventsJsonl(string path)
        {
            if (TrialEvents.Count == 0) return;
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using var sw = new StreamWriter(path, append: true, new UTF8Encoding(false));
            foreach (var ev in TrialEvents)
            {
                sw.WriteLine(JsonSerializer.Serialize(ev));
            }
        }
    }
}
