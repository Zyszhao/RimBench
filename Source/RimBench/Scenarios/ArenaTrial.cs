using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using RimBench.Adapters;
using RimBench.Core;
using RimBench.Telemetry;
using RimWorld;
using Verse;
using Verse.AI;
using Verse.AI.Group;

namespace RimBench.Scenarios
{
    public class ArenaMatchResult
    {
        public string MatchId;
        public string Mode; // Arena or KillboxEvP
        public int Points;
        public string Terrain;
        public int RoundIndex;
        public string FactionADef;
        public string FactionBDef;
        public string Winner; // TeamA / TeamB / Draw
        public int ElapsedTicks;
        public int TeamACountStart;
        public int TeamBCountStart;
        public int TeamACountAlive;
        public int TeamBCountAlive;
        public float TeamAPointsStart;
        public float TeamBPointsStart;
        public float TeamAPointsAlive;
        public float TeamBPointsAlive;
        public float TeamASurvivalRatio => TeamAPointsStart > 0f ? TeamAPointsAlive / TeamAPointsStart : 0f;
        public float TeamBSurvivalRatio => TeamBPointsStart > 0f ? TeamBPointsAlive / TeamBPointsStart : 0f;
        public float TeamADamageDealt;
        public float TeamBDamageDealt;
        public float TeamAFriendlyDamage;
        public float TeamBFriendlyDamage;
        public float TeamABuildingDamage;
        public float TeamBBuildingDamage;
        public int TeamAInstantKills;
        public int TeamBInstantKills;
        public int TeamALimbLosses;
        public int TeamBLimbLosses;

        public static string CsvHeader =>
            "match_id,mode,points,terrain,round_idx,faction_a,faction_b,winner,elapsed_ticks,a_start,b_start,a_alive,b_alive,a_pts_start,b_pts_start,a_pts_alive,b_pts_alive,a_surv_ratio,b_surv_ratio,a_dmg_dealt,b_dmg_dealt,a_ff_dmg,b_ff_dmg,a_bldg_dmg,b_bldg_dmg,a_instakills,b_instakills,a_limb_loss,b_limb_loss";

        public string ToCsvRow()
        {
            string Esc(string s) => "\"" + (s ?? "").Replace("\"", "\"\"") + "\"";
            string F(float v) => v.ToString("0.####", CultureInfo.InvariantCulture);
            return string.Join(",",
                Esc(MatchId), Esc(Mode), Points, Esc(Terrain), RoundIndex,
                Esc(FactionADef), Esc(FactionBDef), Esc(Winner), ElapsedTicks,
                TeamACountStart, TeamBCountStart, TeamACountAlive, TeamBCountAlive,
                F(TeamAPointsStart), F(TeamBPointsStart), F(TeamAPointsAlive), F(TeamBPointsAlive),
                F(TeamASurvivalRatio), F(TeamBSurvivalRatio),
                F(TeamADamageDealt), F(TeamBDamageDealt),
                F(TeamAFriendlyDamage), F(TeamBFriendlyDamage),
                F(TeamABuildingDamage), F(TeamBBuildingDamage),
                TeamAInstantKills, TeamBInstantKills, TeamALimbLosses, TeamBLimbLosses);
        }
    }

    public class ArenaPawnKindRow
    {
        public string MatchId;
        public int Points;
        public string Terrain;
        public string FactionDef;
        public string OpponentFactionDef;
        public string Team;
        public string PawnKindDef;
        public string RaceDef;
        public string WeaponDef;
        public float CombatPower;
        public bool Survived;
        public bool Downed;
        public bool Dead;
        public bool InstantKilled;
        public bool PermanentLimbLost;
        public int ShotsFired;
        public int ShotsHit;
        public float DirectDamageDealt;
        public float DerivedDamageDealt;
        public float FriendlyDamageDealt;
        public float BuildingDamageDealt;
        public float DamageTaken;
        public int DownsOut;
        public int KillsOut;
        public int InstantKillsOut;
        public int VitalHitsOut;

        public static string CsvHeader =>
            "match_id,points,terrain,faction_def,opponent_faction,team,pawnkind_def,race_def,weapon_def,combat_power,survived,downed,dead,instakilled,limb_lost,shots_fired,shots_hit,direct_dmg,derived_dmg,ff_dmg,bldg_dmg,dmg_taken,downs_out,kills_out,instakills_out,vital_hits_out";

        public string ToCsvRow()
        {
            string Esc(string s) => "\"" + (s ?? "").Replace("\"", "\"\"") + "\"";
            string F(float v) => v.ToString("0.####", CultureInfo.InvariantCulture);
            return string.Join(",",
                Esc(MatchId), Points, Esc(Terrain), Esc(FactionDef), Esc(OpponentFactionDef),
                Esc(Team), Esc(PawnKindDef), Esc(RaceDef), Esc(WeaponDef), F(CombatPower),
                Survived ? 1 : 0, Downed ? 1 : 0, Dead ? 1 : 0, InstantKilled ? 1 : 0, PermanentLimbLost ? 1 : 0,
                ShotsFired, ShotsHit, F(DirectDamageDealt), F(DerivedDamageDealt), F(FriendlyDamageDealt),
                F(BuildingDamageDealt), F(DamageTaken), DownsOut, KillsOut, InstantKillsOut, VitalHitsOut);
        }
    }

    /// <summary>
    /// Simple non-fleeing, non-stealing assault LordJob for Arena duels.
    /// </summary>
    public class LordJob_BenchDuel : LordJob
    {
        public override bool AddFleeToil => false;

        public override StateGraph CreateGraph()
        {
            StateGraph g = new StateGraph();
            LordToil_AssaultColony toil = new LordToil_AssaultColony(attackDownedIfStarving: false, canPickUpOpportunisticWeapons: false);
            toil.useAvoidGrid = true;
            g.AddToil(toil);
            return g;
        }
    }

    /// <summary>
    /// Equal-Points AI-vs-AI Arena Trial (1500 / 5500 / 10000 points) AND R4-B EvP Killbox Breach Trial.
    /// Uses native PawnGroupMakerUtility.GeneratePawns so authentic raid compositions & combatPower are tested.
    /// </summary>
    public class ArenaTrial : IBenchTrial
    {
        public string TrialId { get; }
        public string TeamALabel => FormatParticipantLabel(FactionADef.defName, RaidStrategyA, PawnGroupSelectorA);
        public string TeamBLabel => FactionBDef == null ? "PlayerKillbox" : FormatParticipantLabel(FactionBDef.defName, RaidStrategyB, PawnGroupSelectorB);
        public string DisplayName => $"{Mode}/{Points}pt/{Terrain}/{TeamALabel} vs {TeamBLabel} #{RoundIndex}";
        public bool IsFinished { get; private set; }
        public int ElapsedTicks { get; private set; }

        public readonly string Mode; // "Arena" or "KillboxEvP"
        public readonly int Points;
        public readonly string Terrain; // "OpenField", "MidCover", "KillboxEvP"
        public readonly int RoundIndex;
        public readonly FactionDef FactionADef;
        public readonly FactionDef FactionBDef; // null in KillboxEvP (standard player defenders)
        public readonly RaidStrategyDef RaidStrategyA;
        public readonly RaidStrategyDef RaidStrategyB;
        public readonly string PawnGroupSelectorA;
        public readonly string PawnGroupSelectorB;
        public readonly int SquadSpacing;
        public readonly int OpenFieldHalfSep;
        public readonly int MidCoverHalfSep;
        public readonly bool ExecuteCustomStrategyWorker;
        public readonly int MaxTicks;
        public readonly int Seed;

        private readonly BenchSandbox sandbox;
        private readonly Action<ArenaMatchResult, List<ArenaPawnKindRow>> onResult;

        private readonly List<Pawn> teamA = new List<Pawn>();
        private readonly List<Pawn> teamB = new List<Pawn>();
        private readonly List<Lord> activeLords = new List<Lord>();
        private Faction resolvedFactionA;
        private Faction resolvedFactionB;
        private float startPtsA;
        private float startPtsB;

        public ArenaMatchResult LastMatchResult { get; private set; }

        private static string FormatParticipantLabel(string factionDefName, RaidStrategyDef strategy, string groupSelector)
        {
            string lbl = factionDefName ?? "Unknown";
            if (strategy != null && !string.IsNullOrWhiteSpace(strategy.defName))
            {
                lbl += "@" + strategy.defName;
            }
            if (!string.IsNullOrWhiteSpace(groupSelector))
            {
                lbl += "#" + groupSelector.Trim();
            }
            return lbl;
        }

        public ArenaTrial(
            string trialId,
            BenchSandbox sandbox,
            string mode,
            int points,
            string terrain,
            int roundIndex,
            FactionDef factionADef,
            FactionDef factionBDef,
            int maxTicks,
            int seed,
            Action<ArenaMatchResult, List<ArenaPawnKindRow>> onResult,
            RaidStrategyDef raidStrategyA = null,
            RaidStrategyDef raidStrategyB = null,
            int squadSpacing = 3,
            int openFieldHalfSep = 28,
            int midCoverHalfSep = 18,
            bool executeCustomStrategyWorker = true,
            string pawnGroupSelectorA = null,
            string pawnGroupSelectorB = null)
        {
            TrialId = trialId;
            this.sandbox = sandbox;
            Mode = mode;
            Points = points;
            Terrain = terrain;
            RoundIndex = roundIndex;
            FactionADef = factionADef;
            FactionBDef = factionBDef;
            RaidStrategyA = raidStrategyA;
            RaidStrategyB = raidStrategyB;
            PawnGroupSelectorA = string.IsNullOrWhiteSpace(pawnGroupSelectorA) ? null : pawnGroupSelectorA.Trim();
            PawnGroupSelectorB = string.IsNullOrWhiteSpace(pawnGroupSelectorB) ? null : pawnGroupSelectorB.Trim();
            SquadSpacing = Math.Max(1, Math.Min(5, squadSpacing));
            OpenFieldHalfSep = openFieldHalfSep;
            MidCoverHalfSep = midCoverHalfSep;
            ExecuteCustomStrategyWorker = executeCustomStrategyWorker;
            MaxTicks = maxTicks;
            Seed = seed;
            this.onResult = onResult;
        }

        private Faction ResolveFaction(FactionDef fdef)
        {
            if (fdef == null) return Faction.OfPlayer;
            Faction existing = Find.FactionManager.FirstFactionOfDef(fdef);
            if (existing != null) return existing;
            // Create temporary faction instance if not generated on this world
            try
            {
                Faction created = FactionGenerator.NewGeneratedFaction(new FactionGeneratorParms(fdef));
                Find.FactionManager.Add(created);
                return created;
            }
            catch
            {
                return Faction.OfAncientsHostile;
            }
        }

        private static string SummarizeCombatGroup(PawnGroupMaker gm, int index)
        {
            if (gm == null) return $"#{index}(null)";
            var top = gm.options?
                .Where(o => o?.kind != null)
                .OrderByDescending(o => o.selectionWeight)
                .ThenByDescending(o => o.kind.combatPower)
                .Take(4)
                .Select(o => $"{o.kind.defName}:{o.selectionWeight:0.#}")
                .ToList() ?? new List<string>();
            return $"#{index}(comm={gm.commonality:0.##}, [{string.Join(", ", top)}])";
        }

        private static PawnGroupMaker ResolveCombatPawnGroupMaker(FactionDef fdef, string selector, out int resolvedIndex)
        {
            resolvedIndex = -1;
            if (fdef?.pawnGroupMakers == null || string.IsNullOrWhiteSpace(selector)) return null;
            var combatMakers = fdef.pawnGroupMakers
                .Where(g => g != null && g.kindDef == PawnGroupKindDefOf.Combat)
                .ToList();
            if (combatMakers.Count == 0)
            {
                Log.Error($"[RimBench] Faction '{fdef.defName}' has no Combat PawnGroupMakers for selector '{selector}'.");
                return null;
            }

            string trimmed = selector.Trim();
            if (trimmed.StartsWith("index:", StringComparison.OrdinalIgnoreCase))
            {
                trimmed = trimmed.Substring("index:".Length).Trim();
            }

            if (int.TryParse(trimmed, NumberStyles.Integer, CultureInfo.InvariantCulture, out int idx))
            {
                if (idx >= 0 && idx < combatMakers.Count)
                {
                    resolvedIndex = idx;
                    return combatMakers[idx];
                }
                string summary = string.Join("; ", combatMakers.Select((g, i) => SummarizeCombatGroup(g, i)));
                Log.Error($"[RimBench] Combat PawnGroupMaker index {idx} out of range [0..{combatMakers.Count - 1}] for '{fdef.defName}'. Available: {summary}");
                return null;
            }

            var tokens = trimmed
                .Split(new[] { '+' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(t => t.Trim())
                .Where(t => !string.IsNullOrEmpty(t))
                .ToList();
            if (tokens.Count == 0) return null;

            List<(PawnGroupMaker gm, int idx, float score)> MatchGroups(bool exact)
            {
                var matches = new List<(PawnGroupMaker gm, int idx, float score)>();
                for (int i = 0; i < combatMakers.Count; i++)
                {
                    PawnGroupMaker gm = combatMakers[i];
                    if (gm.options == null || gm.options.Count == 0) continue;

                    bool allMatched = true;
                    foreach (string tok in tokens)
                    {
                        bool found = gm.options.Any(o =>
                            o?.kind?.defName != null &&
                            (exact
                                ? o.kind.defName.Equals(tok, StringComparison.OrdinalIgnoreCase)
                                : o.kind.defName.IndexOf(tok, StringComparison.OrdinalIgnoreCase) >= 0));
                        if (!found)
                        {
                            allMatched = false;
                            break;
                        }
                    }
                    if (!allMatched) continue;

                    float score = 0f;
                    foreach (PawnGenOption opt in gm.options)
                    {
                        string dn = opt?.kind?.defName;
                        if (dn == null) continue;
                        bool hit = tokens.Any(tok => exact
                            ? dn.Equals(tok, StringComparison.OrdinalIgnoreCase)
                            : dn.IndexOf(tok, StringComparison.OrdinalIgnoreCase) >= 0);
                        if (hit) score += opt.selectionWeight;
                    }
                    matches.Add((gm, i, score));
                }
                return matches;
            }

            var matched = MatchGroups(exact: true);
            if (matched.Count == 0)
            {
                matched = MatchGroups(exact: false);
            }

            if (matched.Count == 0)
            {
                string summary = string.Join("; ", combatMakers.Select((g, i) => SummarizeCombatGroup(g, i)));
                Log.Error($"[RimBench] No Combat PawnGroupMaker matched selector '{selector}' for '{fdef.defName}'. Available: {summary}");
                return null;
            }

            var best = matched
                .OrderByDescending(m => m.score)
                .ThenByDescending(m => m.gm.commonality)
                .ThenBy(m => m.idx)
                .First();
            resolvedIndex = best.idx;
            return best.gm;
        }

        private List<Pawn> GenerateRaidSquad(Faction faction, int points, RaidStrategyDef explicitStrategy, string groupSelector)
        {
            var parms = new PawnGroupMakerParms
            {
                groupKind = PawnGroupKindDefOf.Combat,
                tile = sandbox.Map.Tile,
                faction = faction,
                points = points,
                raidStrategy = explicitStrategy ?? RaidStrategyDefOf.ImmediateAttack,
                inhabitants = false,
                seed = Seed + points + RoundIndex * 97
            };

            List<Pawn> list = new List<Pawn>();
            bool usedNullFallback = false;
            try
            {
                if (!string.IsNullOrWhiteSpace(groupSelector))
                {
                    PawnGroupMaker chosen = ResolveCombatPawnGroupMaker(faction?.def, groupSelector, out int chosenIdx);
                    if (chosen == null) return list;

                    if (!chosen.CanGenerateFrom(parms) && explicitStrategy == null && parms.raidStrategy != null)
                    {
                        parms.raidStrategy = null;
                        usedNullFallback = true;
                    }

                    Log.Message($"[RimBench] Using explicit PawnGroupMaker #{chosenIdx} (comm={chosen.commonality}) for {faction?.def?.defName} (selector='{groupSelector}') @ {points}pt.");

                    if (!chosen.CanGenerateFrom(parms))
                    {
                        float minPts = 0f;
                        try { minPts = chosen.MinPointsToGenerateAnything(faction.def, parms); } catch { }
                        string disallowed = chosen.disallowedStrategies != null
                            ? string.Join(", ", chosen.disallowedStrategies.Where(s => s != null).Select(s => s.defName))
                            : "";
                        Log.Warning($"[RimBench] Explicit PawnGroupMaker #{chosenIdx} cannot generate for '{faction?.def?.defName}' @ {points}pt (minPts={minPts}, maxTotalPoints={chosen.maxTotalPoints}, disallowed=[{disallowed}], strategy={parms.raidStrategy?.defName ?? "null"}).");
                        if (points < minPts)
                        {
                            return list;
                        }
                    }

                    list.AddRange(chosen.GeneratePawns(parms, errorOnZeroResults: false));
                    if (usedNullFallback && list.Count > 0)
                    {
                        Log.Message($"[RimBench] Explicit PawnGroupMaker #{chosenIdx} fallback raidStrategy=null succeeded for {faction?.def?.defName} @ {points}pt ({list.Count} pawns).");
                    }
                    return list;
                }

                if (explicitStrategy == null &&
                    faction?.def?.pawnGroupMakers != null && faction.def.pawnGroupMakers.Count > 0 &&
                    !PawnGroupMakerUtility.TryGetRandomPawnGroupMaker(parms, out _, parms.ignoreGroupCommonality))
                {
                    parms.raidStrategy = null;
                    usedNullFallback = true;
                }

                list.AddRange(PawnGroupMakerUtility.GeneratePawns(parms, warnOnZeroResults: false));

                if (explicitStrategy == null && list.Count == 0 && parms.raidStrategy != null)
                {
                    parms.raidStrategy = null;
                    usedNullFallback = true;
                    list.AddRange(PawnGroupMakerUtility.GeneratePawns(parms, warnOnZeroResults: false));
                }

                if (usedNullFallback && list.Count > 0)
                {
                    Log.Message($"[RimBench] Fallback raidStrategy=null succeeded for {faction?.def?.defName} @ {points}pt ({list.Count} pawns).");
                }
                else if (explicitStrategy != null && list.Count == 0)
                {
                    Log.Warning($"[RimBench] Explicit raidStrategy '{explicitStrategy.defName}' generated 0 pawns for {faction?.def?.defName} @ {points}pt.");
                }
            }
            catch (Exception ex)
            {
                Log.Warning($"[RimBench] PawnGroupMaker failed for {faction?.def?.defName} ({parms.raidStrategy?.defName ?? "null"}, group='{groupSelector ?? "random"}') @ {points}pt: {ex.Message}");
            }
            return list;
        }

        private void SpawnSquadInGrid(List<Pawn> squad, IntVec3 center, BenchTeam team, int spacing, int rowDir)
        {
            int sp = Math.Max(1, Math.Min(5, spacing));
            int maxCols = Math.Max(4, (sandbox.Bounds.Width - 8) / sp);
            int cols = Math.Min(maxCols, Math.Max(6, (int)Math.Ceiling(Math.Sqrt(squad.Count * 2.2))));
            int staggerStep = sp >= 2 ? sp / 2 : 0;
            CellRect safeRect = sandbox.Bounds.ContractedBy(2);

            for (int i = 0; i < squad.Count; i++)
            {
                Pawn p = squad[i];
                if (p == null) continue;
                if (BenchController.IsIdeologySuppressed && p.ideo != null && p.Ideo != null)
                {
                    p.ideo.SetIdeo(null);
                }
                int row = i / cols;
                int col = i % cols;
                int stagger = (row % 2 == 1) ? staggerStep : 0;
                int dx = (col - cols / 2) * sp + stagger;
                int dz = row * rowDir * sp;
                IntVec3 cell = new IntVec3(center.x + dx, 0, center.z + dz);
                if (!safeRect.Contains(cell) || !cell.InBounds(sandbox.Map) || !cell.Walkable(sandbox.Map))
                {
                    cell = CellFinder.StandableCellNear(center, sandbox.Map, 12f);
                }
                BenchTelemetry.RegisterPawn(p, team);
                GenSpawn.Spawn(p, cell, sandbox.Map);
                sandbox.TrackPawn(p);
                sandbox.StabilizeNeeds(p);
            }
        }

        private void AttachSquadLord(Faction faction, List<Pawn> squad, IntVec3 spawnCenter, BenchTeam team, RaidStrategyDef explicitStrategy)
        {
            if (squad.Count == 0) return;

            if (explicitStrategy != null && ExecuteCustomStrategyWorker && explicitStrategy.Worker != null)
            {
                try
                {
                    var incParms = new IncidentParms
                    {
                        target = sandbox.Map,
                        faction = faction,
                        points = Points,
                        forced = true,
                        silent = true,
                        sendLetter = false,
                        spawnCenter = spawnCenter,
                        raidStrategy = explicitStrategy,
                        raidArrivalMode = PawnsArrivalModeDefOf.EdgeWalkIn,
                        pawnGroupKind = PawnGroupKindDefOf.Combat,
                        canTimeoutOrFlee = false,
                        canSteal = false,
                        canKidnap = false,
                        raidNeverFleeIndividual = true,
                        pawnGroupMakerSeed = Seed + Points + RoundIndex * 97
                    };

                    var beforeLords = new HashSet<Lord>(sandbox.Map.lordManager.lords);
                    explicitStrategy.Worker.TryGenerateThreats(incParms);
                    List<Pawn> extraThreats = explicitStrategy.Worker.SpawnThreats(incParms);
                    if (extraThreats != null)
                    {
                        foreach (Pawn ep in extraThreats)
                        {
                            if (ep == null) continue;
                            if (!squad.Contains(ep)) squad.Add(ep);
                            sandbox.TrackPawn(ep);
                            sandbox.StabilizeNeeds(ep);
                            BenchTelemetry.RegisterPawn(ep, team);
                            if (ep.Spawned) sandbox.Map.attackTargetsCache?.UpdateTarget(ep);
                        }
                    }

                    explicitStrategy.Worker.MakeLords(incParms, squad);
                    int added = 0;
                    foreach (Lord l in sandbox.Map.lordManager.lords)
                    {
                        if (!beforeLords.Contains(l))
                        {
                            activeLords.Add(l);
                            added++;
                        }
                    }
                    if (added > 0) return;
                }
                catch (Exception ex)
                {
                    Log.Warning($"[RimBench] Custom RaidStrategyWorker '{explicitStrategy.defName}' failed for {faction?.def?.defName}; falling back to LordJob_BenchDuel: {ex.Message}");
                }
            }

            Lord duelLord = LordMaker.MakeNewLord(faction, new LordJob_BenchDuel(), sandbox.Map, squad);
            if (duelLord != null) activeLords.Add(duelLord);
        }

        public void Setup()
        {
            Rand.PushState(Seed);
            try
            {
                sandbox.PrepareCleanArea(darkRoom: false);
                BenchTelemetry.BeginTrial(TrialId);
                teamA.Clear();
                teamB.Clear();
                activeLords.Clear();
                resolvedFactionA = null;
                resolvedFactionB = null;

                if (Mode == "KillboxEvP")
                {
                    sandbox.BuildKillboxArc(out var defCells, out IntVec3 entrySpawn, out var turretCells);
                    // TeamA = Enemy Raid (subject faction) at specified points
                    Faction fa = ResolveFaction(FactionADef);
                    Faction fb = Faction.OfPlayer;
                    resolvedFactionA = fa;
                    resolvedFactionB = fb;
                    BenchTelemetry.SetArenaFactions(fa, fb);

                    int ptsA = Points;
                    object airPlanA = null;
                    string airSummaryA = null;
                    if (RaidStrategyA != null && ExecuteCustomStrategyWorker &&
                        RaidStrategyAdapter.TryPlanAirSupportBudget(RaidStrategyA, fa, Points, out int gpA, out _, out airPlanA, out airSummaryA))
                    {
                        ptsA = gpA;
                    }

                    teamA.AddRange(GenerateRaidSquad(fa, ptsA, RaidStrategyA, PawnGroupSelectorA));
                    SpawnSquadInGrid(teamA, entrySpawn, BenchTeam.TeamA, Math.Min(SquadSpacing, 2), 1);

                    // TeamB = Fixed Standard Player Killbox Garrison (scaled by tier: 5 / 8 / 10 Marine + Charge/Assault Rifle + 2 Mini-Turrets)
                    int defCount = Points <= 2000 ? 5 : (Points <= 6500 ? 8 : 10);
                    ThingDef rifleDef = DefDatabase<ThingDef>.GetNamedSilentFail(Points >= 5000 ? "Gun_ChargeRifle" : "Gun_AssaultRifle")
                        ?? DefDatabase<ThingDef>.GetNamedSilentFail("Gun_AssaultRifle");
                    for (int i = 0; i < Math.Min(defCount, defCells.Count); i++)
                    {
                        Pawn d = BenchPawnFactory.SpawnStandardShooter(
                            sandbox, defCells[i], rifleDef, "Normal", "Baseline", 10, QualityCategory.Normal, Faction.OfPlayer);
                        BenchPawnFactory.EquipBenchmarkArmor(d, Points >= 5000 ? "Marine" : "Flak");
                        BenchTelemetry.RegisterPawn(d, BenchTeam.TeamB);
                        sandbox.Map.attackTargetsCache?.UpdateTarget(d);
                        teamB.Add(d);
                    }
                    // Spawn 2 standard Mini-Turrets powered by nearby VanometricPowerCells
                    ThingDef turretDef = DefDatabase<ThingDef>.GetNamedSilentFail("Turret_MiniTurret");
                    ThingDef powerDef = DefDatabase<ThingDef>.GetNamedSilentFail("VanometricPowerCell");
                    if (turretDef != null)
                    {
                        foreach (IntVec3 tc in turretCells)
                        {
                            sandbox.SpawnStructure(turretDef, ThingDefOf.Steel, tc, Faction.OfPlayer);
                            if (powerDef != null)
                            {
                                IntVec3 pCell = new IntVec3(tc.x, 0, tc.z - 2);
                                sandbox.SpawnStructure(powerDef, null, pCell, Faction.OfPlayer);
                            }
                        }
                    }

                    AttachSquadLord(fa, teamA, entrySpawn, BenchTeam.TeamA, RaidStrategyA);
                    if (airPlanA != null && RaidStrategyAdapter.TryDispatchAirSupport(sandbox.Map, fa, RaidStrategyA, airPlanA))
                    {
                        Log.Message($"[RimBench] AirSupport dispatched for {TeamALabel} in '{TrialId}': {airSummaryA} (groundPts={ptsA}/{Points}).");
                    }
                }
                else
                {
                    sandbox.BuildSymmetricArena(Terrain, out IntVec3 centerA, out IntVec3 centerB, OpenFieldHalfSep, MidCoverHalfSep);
                    Faction fa = ResolveFaction(FactionADef);
                    Faction fb = ResolveFaction(FactionBDef);
                    resolvedFactionA = fa;
                    resolvedFactionB = fb;
                    BenchTelemetry.SetArenaFactions(fa, fb);

                    int ptsA = Points;
                    object airPlanA = null;
                    string airSummaryA = null;
                    if (RaidStrategyA != null && ExecuteCustomStrategyWorker &&
                        RaidStrategyAdapter.TryPlanAirSupportBudget(RaidStrategyA, fa, Points, out int gpA, out _, out airPlanA, out airSummaryA))
                    {
                        ptsA = gpA;
                    }

                    int ptsB = Points;
                    object airPlanB = null;
                    string airSummaryB = null;
                    if (RaidStrategyB != null && ExecuteCustomStrategyWorker &&
                        RaidStrategyAdapter.TryPlanAirSupportBudget(RaidStrategyB, fb, Points, out int gpB, out _, out airPlanB, out airSummaryB))
                    {
                        ptsB = gpB;
                    }

                    teamA.AddRange(GenerateRaidSquad(fa, ptsA, RaidStrategyA, PawnGroupSelectorA));
                    teamB.AddRange(GenerateRaidSquad(fb, ptsB, RaidStrategyB, PawnGroupSelectorB));

                    SpawnSquadInGrid(teamA, centerA, BenchTeam.TeamA, SquadSpacing, -1);
                    SpawnSquadInGrid(teamB, centerB, BenchTeam.TeamB, SquadSpacing, 1);

                    AttachSquadLord(fa, teamA, centerA, BenchTeam.TeamA, RaidStrategyA);
                    AttachSquadLord(fb, teamB, centerB, BenchTeam.TeamB, RaidStrategyB);

                    if (airPlanA != null && RaidStrategyAdapter.TryDispatchAirSupport(sandbox.Map, fa, RaidStrategyA, airPlanA))
                    {
                        Log.Message($"[RimBench] AirSupport dispatched for {TeamALabel} in '{TrialId}': {airSummaryA} (groundPts={ptsA}/{Points}).");
                    }
                    if (airPlanB != null && RaidStrategyAdapter.TryDispatchAirSupport(sandbox.Map, fb, RaidStrategyB, airPlanB))
                    {
                        Log.Message($"[RimBench] AirSupport dispatched for {TeamBLabel} in '{TrialId}': {airSummaryB} (groundPts={ptsB}/{Points}).");
                    }
                }

                // Refresh AttackTargetsCache for both factions (including neutral-vs-neutral and mirror matches)
                if (resolvedFactionA != null && resolvedFactionB != null && resolvedFactionA != resolvedFactionB)
                {
                    sandbox.Map.attackTargetsCache?.Notify_FactionHostilityChanged(resolvedFactionA, resolvedFactionB);
                }
                for (int i = 0; i < teamA.Count; i++)
                {
                    Pawn p = teamA[i];
                    if (p != null && p.Spawned) sandbox.Map.attackTargetsCache?.UpdateTarget(p);
                }
                for (int i = 0; i < teamB.Count; i++)
                {
                    Pawn p = teamB[i];
                    if (p != null && p.Spawned) sandbox.Map.attackTargetsCache?.UpdateTarget(p);
                }

                startPtsA = teamA.Sum(p => p?.kindDef?.combatPower ?? 0f);
                startPtsB = teamB.Sum(p => p?.kindDef?.combatPower ?? 100f);

                if (teamA.Count == 0 || teamB.Count == 0)
                {
                    IsFinished = true;
                }
            }
            finally
            {
                Rand.PopState();
            }
        }

        private static bool IsCombatCapable(Pawn p)
        {
            if (p == null || p.Dead || p.Downed || p.InMentalState) return false;
            // Count airborne PawnFlyer units (e.g. Rukaya/Milira flight, Locust jump, Sanguophage longjump) as active!
            return p.Spawned || p.ParentHolder is PawnFlyer;
        }

        public void OnTick()
        {
            if (IsFinished) return;
            ElapsedTicks++;

            if (ElapsedTicks % 30 == 0)
            {
                int aliveA = 0;
                int aliveB = 0;
                for (int i = 0; i < teamA.Count; i++) if (IsCombatCapable(teamA[i])) aliveA++;
                for (int i = 0; i < teamB.Count; i++) if (IsCombatCapable(teamB[i])) aliveB++;

                if (aliveA == 0 || aliveB == 0)
                {
                    IsFinished = true;
                    return;
                }

                // In KillboxEvP, keep player defenders actively engaging nearest attacker
                if (Mode == "KillboxEvP")
                {
                    var liveAtk = teamA.Where(p => IsCombatCapable(p) && p.Spawned && p.Map == sandbox.Map).ToList();
                    foreach (Pawn d in teamB)
                    {
                        if (!IsCombatCapable(d) || !d.Spawned || d.Map != sandbox.Map) continue;
                        sandbox.StabilizeNeeds(d);
                        Pawn nearest = liveAtk.OrderBy(a => a.Position.DistanceToSquared(d.Position)).FirstOrDefault();
                        if (nearest != null) BenchPawnFactory.ForceAttackTarget(d, nearest);
                    }
                }
                else if (ElapsedTicks % 90 == 0)
                {
                    // Nudge idle arena fighters so matches never stall out of sight range
                    var liveA = teamA.Where(IsCombatCapable).ToList();
                    var liveB = teamB.Where(IsCombatCapable).ToList();
                    var spawnedA = liveA.Where(p => p.Spawned && p.Map == sandbox.Map).ToList();
                    var spawnedB = liveB.Where(p => p.Spawned && p.Map == sandbox.Map).ToList();

                    foreach (Pawn p in liveA) sandbox.StabilizeNeeds(p);
                    foreach (Pawn p in liveB) sandbox.StabilizeNeeds(p);

                    foreach (Pawn p in spawnedA)
                    {
                        if (p.CurJob == null || p.CurJobDef == JobDefOf.Wait || p.CurJobDef == JobDefOf.Wait_Wander)
                        {
                            Pawn target = spawnedB.OrderBy(b => b.Position.DistanceToSquared(p.Position)).FirstOrDefault();
                            if (target != null && target.Position.InBounds(p.Map) && p.jobs != null)
                            {
                                try
                                {
                                    p.jobs.TryTakeOrderedJob(JobMaker.MakeJob(JobDefOf.Goto, target.Position));
                                }
                                catch (Exception ex)
                                {
                                    Log.Warning($"[RimBench] Idle nudge Goto failed for {p.LabelShort}: {ex.Message}");
                                }
                            }
                        }
                    }
                    foreach (Pawn p in spawnedB)
                    {
                        if (p.CurJob == null || p.CurJobDef == JobDefOf.Wait || p.CurJobDef == JobDefOf.Wait_Wander)
                        {
                            Pawn target = spawnedA.OrderBy(a => a.Position.DistanceToSquared(p.Position)).FirstOrDefault();
                            if (target != null && target.Position.InBounds(p.Map) && p.jobs != null)
                            {
                                try
                                {
                                    p.jobs.TryTakeOrderedJob(JobMaker.MakeJob(JobDefOf.Goto, target.Position));
                                }
                                catch (Exception ex)
                                {
                                    Log.Warning($"[RimBench] Idle nudge Goto failed for {p.LabelShort}: {ex.Message}");
                                }
                            }
                        }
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
            if (resolvedFactionA != null && resolvedFactionB != null && resolvedFactionA != resolvedFactionB)
            {
                sandbox.Map?.attackTargetsCache?.Notify_FactionHostilityChanged(resolvedFactionA, resolvedFactionB);
            }

            var liveA = teamA.Where(IsCombatCapable).ToList();
            var liveB = teamB.Where(IsCombatCapable).ToList();
            float alivePtsA = liveA.Sum(p => p?.kindDef?.combatPower ?? 0f);
            float alivePtsB = liveB.Sum(p => p?.kindDef?.combatPower ?? 100f);

            string winner;
            if (liveA.Count > 0 && liveB.Count == 0) winner = "TeamA";
            else if (liveB.Count > 0 && liveA.Count == 0) winner = "TeamB";
            else
            {
                float rA = startPtsA > 0f ? alivePtsA / startPtsA : 0f;
                float rB = startPtsB > 0f ? alivePtsB / startPtsB : 0f;
                winner = Math.Abs(rA - rB) < 0.05f ? "Draw" : (rA > rB ? "TeamA" : "TeamB");
            }

            float aDmg = 0f, bDmg = 0f, aFf = 0f, bFf = 0f, aBldg = 0f, bBldg = 0f;
            int aInst = 0, bInst = 0, aLimb = 0, bLimb = 0;

            var pkRows = new List<ArenaPawnKindRow>();
            foreach (var kv in BenchTelemetry.PawnStats)
            {
                PawnCombatStats st = kv.Value;
                bool isA = st.Team == BenchTeam.TeamA;
                Pawn p = (isA ? teamA : teamB).FirstOrDefault(x => x != null && x.thingIDNumber == st.PawnId);
                bool survived = IsCombatCapable(p);
                bool downed = p != null && p.Downed;
                bool dead = p == null || p.Dead;

                if (isA)
                {
                    aDmg += st.DirectDamageDealt + st.DerivedDamageDealt;
                    aFf += st.FriendlyDamageDealt;
                    aBldg += st.BuildingDamageDealt;
                    aInst += st.InstantKillsOut;
                    if (st.PermanentLimbLost) aLimb++;
                }
                else
                {
                    bDmg += st.DirectDamageDealt + st.DerivedDamageDealt;
                    bFf += st.FriendlyDamageDealt;
                    bBldg += st.BuildingDamageDealt;
                    bInst += st.InstantKillsOut;
                    if (st.PermanentLimbLost) bLimb++;
                }

                pkRows.Add(new ArenaPawnKindRow
                {
                    MatchId = TrialId,
                    Points = Points,
                    Terrain = Terrain,
                    FactionDef = isA ? TeamALabel : TeamBLabel,
                    OpponentFactionDef = isA ? TeamBLabel : TeamALabel,
                    Team = isA ? "TeamA" : "TeamB",
                    PawnKindDef = st.PawnKindDef,
                    RaceDef = st.RaceDef,
                    WeaponDef = st.WeaponDef,
                    CombatPower = st.CombatPower,
                    Survived = survived,
                    Downed = downed,
                    Dead = dead,
                    InstantKilled = st.InstantKilled,
                    PermanentLimbLost = st.PermanentLimbLost,
                    ShotsFired = st.ShotsFired,
                    ShotsHit = st.ShotsHit,
                    DirectDamageDealt = st.DirectDamageDealt,
                    DerivedDamageDealt = st.DerivedDamageDealt,
                    FriendlyDamageDealt = st.FriendlyDamageDealt,
                    BuildingDamageDealt = st.BuildingDamageDealt,
                    DamageTaken = st.DamageTaken,
                    DownsOut = st.DownsOut,
                    KillsOut = st.KillsOut,
                    InstantKillsOut = st.InstantKillsOut,
                    VitalHitsOut = st.VitalHitsOut
                });
            }

            LastMatchResult = new ArenaMatchResult
            {
                MatchId = TrialId,
                Mode = Mode,
                Points = Points,
                Terrain = Terrain,
                RoundIndex = RoundIndex,
                FactionADef = TeamALabel,
                FactionBDef = TeamBLabel,
                Winner = winner,
                ElapsedTicks = ElapsedTicks,
                TeamACountStart = teamA.Count,
                TeamBCountStart = teamB.Count,
                TeamACountAlive = liveA.Count,
                TeamBCountAlive = liveB.Count,
                TeamAPointsStart = startPtsA,
                TeamBPointsStart = startPtsB,
                TeamAPointsAlive = alivePtsA,
                TeamBPointsAlive = alivePtsB,
                TeamADamageDealt = aDmg,
                TeamBDamageDealt = bDmg,
                TeamAFriendlyDamage = aFf,
                TeamBFriendlyDamage = bFf,
                TeamABuildingDamage = aBldg,
                TeamBBuildingDamage = bBldg,
                TeamAInstantKills = aInst,
                TeamBInstantKills = bInst,
                TeamALimbLosses = aLimb,
                TeamBLimbLosses = bLimb
            };

            onResult?.Invoke(LastMatchResult, pkRows);

            foreach (Lord l in activeLords)
            {
                if (l != null && sandbox.Map.lordManager.lords.Contains(l))
                {
                    sandbox.Map.lordManager.RemoveLord(l);
                }
            }
            activeLords.Clear();
            sandbox.CleanupSpawned();
        }
    }
}
