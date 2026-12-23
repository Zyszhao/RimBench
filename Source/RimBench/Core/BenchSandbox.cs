using System;
using System.Collections.Generic;
using RimBench.Adapters;
using RimWorld;
using Verse;
using Verse.AI.Group;

namespace RimBench.Core
{
    /// <summary>
    /// Isolates and prepares a deterministic 96x96 benchmark arena on the current map.
    /// Handles clearing obstacles, forcing lighting/weather, building sandbags/walls,
    /// constructing Killbox templates (Arc 24-tile & Choke 14-tile), and darkroom roofing.
    /// </summary>
    public class BenchSandbox
    {
        public Map Map { get; }
        public CellRect Bounds { get; }
        public IntVec3 Center => Bounds.CenterCell;
        public bool PurgePreExistingPawns { get; }
        public bool FlattenEntireMap { get; }

        private readonly List<Thing> spawnedThings = new List<Thing>();
        private readonly List<Pawn> spawnedPawns = new List<Pawn>();
        private readonly List<Thing> perimeterWalls = new List<Thing>();
        private readonly HashSet<int> perimeterWallIds = new HashSet<int>();
        private readonly HashSet<int> initialWorldPawnIds = new HashSet<int>();
        private bool? currentDarkRoom;
        private bool mapFlattened;

        public BenchSandbox(Map map, int size = 96, bool purgePreExistingPawns = false, bool flattenEntireMap = false)
        {
            Map = map;
            PurgePreExistingPawns = purgePreExistingPawns;
            FlattenEntireMap = flattenEntireMap && purgePreExistingPawns;
            int half = Math.Min(size / 2, Math.Min(map.Size.x, map.Size.z) / 2 - 4);
            IntVec3 c = map.Center;
            Bounds = new CellRect(c.x - half, c.z - half, half * 2, half * 2);

            if (PurgePreExistingPawns && Find.WorldPawns != null)
            {
                var baseline = Find.WorldPawns.AllPawnsAliveOrDead;
                for (int i = 0; i < baseline.Count; i++)
                {
                    if (baseline[i] != null)
                    {
                        initialWorldPawnIds.Add(baseline[i].thingIDNumber);
                    }
                }
            }
        }

        public void FlattenMapToConcreteOnce()
        {
            if (!FlattenEntireMap || mapFlattened || Map == null) return;

            bool prevRegionEnabled = Map.regionAndRoomUpdater != null && Map.regionAndRoomUpdater.Enabled;
            if (Map.regionAndRoomUpdater != null)
            {
                Map.regionAndRoomUpdater.Enabled = false;
            }

            try
            {
                Map.fogGrid?.ClearAllFog();

                if (Map.lordManager?.lords != null)
                {
                    for (int i = Map.lordManager.lords.Count - 1; i >= 0; i--)
                    {
                        Lord l = Map.lordManager.lords[i];
                        if (l == null) continue;
                        try { Map.lordManager.RemoveLord(l); } catch { }
                    }
                }

                if (Map.listerThings?.AllThings != null)
                {
                    var snapshot = new List<Thing>(Map.listerThings.AllThings);
                    for (int i = snapshot.Count - 1; i >= 0; i--)
                    {
                        Thing t = snapshot[i];
                        if (t == null || t.Destroyed) continue;
                        if (t is Corpse corpse)
                        {
                            Pawn inner = corpse.InnerPawn;
                            SafeDestroyThing(corpse);
                            if (inner != null) DiscardBenchPawn(inner);
                        }
                        else if (t is Pawn p)
                        {
                            DiscardBenchPawn(p);
                        }
                        else if (!t.def.destroyable)
                        {
                            if (t.Spawned)
                            {
                                try { t.DeSpawn(DestroyMode.Vanish); } catch { }
                            }
                        }
                        else
                        {
                            SafeDestroyThing(t);
                        }
                    }
                }

                TerrainDef floorDef = TerrainDefOf.Concrete ?? TerrainDefOf.Soil;
                foreach (IntVec3 cell in Map.AllCells)
                {
                    if (Map.roofGrid.RoofAt(cell) != null)
                    {
                        Map.roofGrid.SetRoof(cell, null);
                    }
                    if (Map.snowGrid != null && Map.snowGrid.GetDepth(cell) > 0f)
                    {
                        Map.snowGrid.SetDepth(cell, 0f);
                    }
                    if (Map.terrainGrid.TerrainAt(cell) != floorDef)
                    {
                        Map.terrainGrid.SetTerrain(cell, floorDef);
                    }
                }

                Map.gasGrid?.Debug_ClearAll();
                Map.roofCollapseBuffer?.Clear();
                ClearActiveGameConditionsAndWeather();
                mapFlattened = true;
            }
            finally
            {
                if (Map.regionAndRoomUpdater != null)
                {
                    Map.regionAndRoomUpdater.Enabled = prevRegionEnabled;
                    Map.regionAndRoomUpdater.RebuildAllRegionsAndRooms();
                }
                Map.glowGrid?.GlowGridUpdate_First();
            }

            Log.Message($"[RimBench] Flattened entire map ({Map.Size.x}x{Map.Size.z}) to Concrete and cleared pre-existing entities.");
        }

        private void DiscardBenchPawn(Pawn p)
        {
            if (p == null) return;
            if (p.ParentHolder is PawnFlyer flyer)
            {
                SafeDestroyThing(flyer);
            }
            if (p.Corpse != null && !p.Corpse.Destroyed)
            {
                SafeDestroyThing(p.Corpse);
            }
            if (!p.Destroyed)
            {
                SafeDestroyThing(p);
            }

            if (PurgePreExistingPawns && !p.Discarded && !initialWorldPawnIds.Contains(p.thingIDNumber) && !PawnUtility.IsFactionLeader(p))
            {
                try
                {
                    if (Find.WorldPawns != null && Find.WorldPawns.Contains(p))
                    {
                        Find.WorldPawns.RemoveAndDiscardPawnViaGC(p);
                    }
                    else if (!p.Discarded)
                    {
                        p.Discard(silentlyRemoveReferences: true);
                    }
                }
                catch { }
            }
        }

        private int PurgeLeakedWorldPawns()
        {
            if (!PurgePreExistingPawns || Find.WorldPawns == null) return 0;
            var snapshot = new List<Pawn>(Find.WorldPawns.AllPawnsAliveOrDead);
            int evicted = 0;
            for (int i = snapshot.Count - 1; i >= 0; i--)
            {
                Pawn p = snapshot[i];
                if (p == null || p.Discarded) continue;
                if (initialWorldPawnIds.Contains(p.thingIDNumber)) continue;
                if (p.SpawnedOrAnyParentSpawned) continue;
                if (PawnUtility.IsFactionLeader(p)) continue;

                try
                {
                    if (Find.WorldPawns.Contains(p))
                    {
                        Find.WorldPawns.RemoveAndDiscardPawnViaGC(p);
                        evicted++;
                    }
                }
                catch { }
            }
            return evicted;
        }

        public string GetDiagnosticsSummary()
        {
            int mapThings = Map?.listerThings?.AllThings?.Count ?? 0;
            int mapPawns = Map?.mapPawns?.AllPawns?.Count ?? 0;
            int mapLords = Map?.lordManager?.lords?.Count ?? 0;
            int worldAlive = Find.WorldPawns?.AllPawnsAlive?.Count ?? 0;
            int worldDead = Find.WorldPawns?.AllPawnsDead?.Count ?? 0;
            int battles = Find.BattleLog?.Battles?.Count ?? 0;
            double managedMb = GC.GetTotalMemory(false) / 1048576.0;
            return $"mapThings={mapThings}, mapPawns={mapPawns}, mapLords={mapLords}, worldAlive={worldAlive}, worldDead={worldDead}, battles={battles}, managedMB={managedMb:0.0}";
        }

        public int PurgeNonBenchPawns()
        {
            if (!PurgePreExistingPawns || Map?.mapPawns == null) return 0;
            var snapshot = new List<Pawn>(Map.mapPawns.AllPawnsSpawned);
            int purged = 0;
            for (int i = 0; i < snapshot.Count; i++)
            {
                Pawn p = snapshot[i];
                if (p == null || p.Destroyed || spawnedPawns.Contains(p)) continue;
                DiscardBenchPawn(p);
                purged++;
            }
            if (purged > 0)
            {
                Log.Message($"[RimBench] Purged {purged} pre-existing map pawn(s) for clean sandbox.");
            }
            return purged;
        }

        public void PrepareCleanArea(bool darkRoom = false)
        {
            CleanupSpawned();
            PurgeNonBenchPawns();
            Map.roofCollapseBuffer?.Clear();

            // Force clear weather & stable sky
            if (Map.weatherManager != null && Map.weatherManager.curWeather != WeatherDefOf.Clear)
            {
                Map.weatherManager.curWeather = WeatherDefOf.Clear;
                Map.weatherManager.lastWeather = WeatherDefOf.Clear;
                Map.weatherManager.TransitionTo(WeatherDefOf.Clear);
            }

            bool glowChanged = !currentDarkRoom.HasValue || currentDarkRoom.Value != darkRoom;
            if (!darkRoom && perimeterWalls.Count > 0)
            {
                ClearPerimeterWalls();
                glowChanged = true;
            }

            TerrainDef floorDef = TerrainDefOf.Concrete ?? TerrainDefOf.Soil;
            RoofDef targetRoof = darkRoom ? RoofDefOf.RoofConstructed : null;

            foreach (IntVec3 cell in Bounds)
            {
                if (!cell.InBounds(Map)) continue;

                // Destroy existing things in sandbox area (trees, rocks, chunks, ruins, pawns)
                List<Thing> things = cell.GetThingList(Map);
                for (int i = things.Count - 1; i >= 0; i--)
                {
                    Thing t = things[i];
                    if (t == null || t.Destroyed) continue;
                    if (darkRoom && perimeterWallIds.Contains(t.thingIDNumber)) continue;
                    // Never destroy player's original colonists if running interactively; teleport them outside Bounds
                    if (!PurgePreExistingPawns && t is Pawn p && p.IsColonist && !spawnedPawns.Contains(p))
                    {
                        IntVec3 safe = CellFinder.RandomEdgeCell(Map);
                        p.Position = safe;
                        p.Notify_Teleported(endCurrentJob: true, resetTweenedPos: true);
                        continue;
                    }
                    if (!t.def.destroyable)
                    {
                        if (t.Spawned) t.DeSpawn(DestroyMode.Vanish);
                        continue;
                    }
                    t.Destroy(DestroyMode.Vanish);
                }

                if (Map.terrainGrid.TerrainAt(cell) != floorDef)
                {
                    Map.terrainGrid.SetTerrain(cell, floorDef);
                }
                if (Map.snowGrid != null && Map.snowGrid.GetDepth(cell) > 0f)
                {
                    Map.snowGrid.SetDepth(cell, 0f);
                }
                if (Map.roofGrid.RoofAt(cell) != targetRoof)
                {
                    Map.roofGrid.SetRoof(cell, targetRoof);
                    glowChanged = true;
                }
            }

            if (darkRoom)
            {
                if (EnsurePerimeterWalls(Bounds))
                {
                    glowChanged = true;
                }
            }

            if (glowChanged)
            {
                Map.glowGrid?.GlowGridUpdate_First();
            }
            Map.roofCollapseBuffer?.Clear();
            currentDarkRoom = darkRoom;
        }

        private void ClearPerimeterWalls()
        {
            for (int i = perimeterWalls.Count - 1; i >= 0; i--)
            {
                Thing w = perimeterWalls[i];
                if (w != null && !w.Destroyed) w.Destroy(DestroyMode.Vanish);
            }
            perimeterWalls.Clear();
            perimeterWallIds.Clear();
        }

        private bool EnsurePerimeterWalls(CellRect rect)
        {
            bool changed = false;
            ThingDef wall = ThingDefOf.Wall;
            ThingDef granite = DefDatabase<ThingDef>.GetNamedSilentFail("BlocksGranite") ?? ThingDefOf.Steel;
            foreach (IntVec3 c in rect.EdgeCells)
            {
                if (!c.InBounds(Map)) continue;
                Thing ed = c.GetEdifice(Map);
                if (ed != null && !ed.Destroyed && ed.def == wall && perimeterWallIds.Contains(ed.thingIDNumber))
                {
                    continue;
                }
                if (ed != null && !ed.Destroyed) ed.Destroy(DestroyMode.Vanish);
                Thing t = ThingMaker.MakeThing(wall, granite);
                GenSpawn.Spawn(t, c, Map);
                perimeterWalls.Add(t);
                perimeterWallIds.Add(t.thingIDNumber);
                changed = true;
            }
            return changed;
        }

        private static void SafeDestroyThing(Thing t)
        {
            if (t == null) return;
            try
            {
                if (!t.Destroyed) t.Destroy(DestroyMode.Vanish);
            }
            catch
            {
                try { if (t.Spawned) t.DeSpawn(DestroyMode.Vanish); } catch { }
            }
        }

        public void CleanupSpawned()
        {
            if (PurgePreExistingPawns)
            {
                RaidStrategyAdapter.ClearPendingAirSupport(Map);
            }

            if (PurgePreExistingPawns && Map?.lordManager?.lords != null)
            {
                for (int i = Map.lordManager.lords.Count - 1; i >= 0; i--)
                {
                    Lord l = Map.lordManager.lords[i];
                    if (l == null) continue;
                    try { Map.lordManager.RemoveLord(l); } catch { }
                }
            }

            // Clear logs BEFORE discarding pawns so Pawn.Discard scans are O(1) and emit no warnings
            Find.BattleLog?.Battles?.Clear();
            Find.PlayLog?.AllEntries?.Clear();

            for (int i = spawnedPawns.Count - 1; i >= 0; i--)
            {
                DiscardBenchPawn(spawnedPawns[i]);
            }
            spawnedPawns.Clear();

            for (int i = spawnedThings.Count - 1; i >= 0; i--)
            {
                SafeDestroyThing(spawnedThings[i]);
            }
            spawnedThings.Clear();

            if (PurgePreExistingPawns && Map?.listerThings?.AllThings != null)
            {
                // Full-map sweep in unattended mode: clears stray summons, projectiles, corpses, items, fires, filth everywhere
                var snapshot = new List<Thing>(Map.listerThings.AllThings);
                bool keepDarkWalls = currentDarkRoom == true;
                for (int i = snapshot.Count - 1; i >= 0; i--)
                {
                    Thing t = snapshot[i];
                    if (t == null || t.Destroyed) continue;
                    if (keepDarkWalls && perimeterWallIds.Contains(t.thingIDNumber)) continue;

                    if (t is Corpse c)
                    {
                        Pawn inner = c.InnerPawn;
                        SafeDestroyThing(c);
                        if (inner != null) DiscardBenchPawn(inner);
                    }
                    else if (t is Pawn p)
                    {
                        DiscardBenchPawn(p);
                    }
                    else if (!t.def.destroyable)
                    {
                        if (t.Spawned)
                        {
                            try { t.DeSpawn(DestroyMode.Vanish); } catch { }
                        }
                    }
                    else
                    {
                        SafeDestroyThing(t);
                    }
                }
            }
            else
            {
                // Interactive player save mode: sweep lingering projectiles, flyers, corpses, filth, fires inside bounds only
                foreach (IntVec3 cell in Bounds)
                {
                    if (!cell.InBounds(Map)) continue;
                    List<Thing> list = cell.GetThingList(Map);
                    for (int i = list.Count - 1; i >= 0; i--)
                    {
                        Thing t = list[i];
                        if (t == null || t.Destroyed) continue;
                        if (t is Corpse || t is Projectile || t is PawnFlyer || t is Skyfaller || t is Filth || t is Fire || t.def.category == ThingCategory.Item)
                        {
                            SafeDestroyThing(t);
                        }
                    }
                }
            }

            Map?.gasGrid?.Debug_ClearAll();
            Map?.roofCollapseBuffer?.Clear();

            if (PurgePreExistingPawns)
            {
                ClearActiveGameConditionsAndWeather();
                PurgeLeakedWorldPawns();
            }
        }

        private void ClearActiveGameConditionsAndWeather()
        {
            if (Map?.gameConditionManager?.ActiveConditions != null)
            {
                var conds = Map.gameConditionManager.ActiveConditions;
                for (int i = conds.Count - 1; i >= 0; i--)
                {
                    try { conds[i]?.End(); } catch { }
                }
            }
            if (Map?.weatherManager != null && Map.weatherManager.curWeather != WeatherDefOf.Clear)
            {
                Map.weatherManager.curWeather = WeatherDefOf.Clear;
                Map.weatherManager.lastWeather = WeatherDefOf.Clear;
                Map.weatherManager.TransitionTo(WeatherDefOf.Clear);
            }
        }

        public void TrackPawn(Pawn p)
        {
            if (p != null && !spawnedPawns.Contains(p))
            {
                spawnedPawns.Add(p);
            }
        }

        public Thing SpawnStructure(ThingDef def, ThingDef stuff, IntVec3 cell, Faction faction = null)
        {
            if (def == null || !cell.InBounds(Map)) return null;
            Thing existing = cell.GetEdifice(Map);
            if (existing != null && !existing.Destroyed) existing.Destroy(DestroyMode.Vanish);
            Thing t = ThingMaker.MakeThing(def, def.MadeFromStuff ? (stuff ?? GenStuff.DefaultStuffFor(def)) : null);
            if (faction != null && t.def.CanHaveFaction)
            {
                t.SetFaction(faction);
            }
            GenSpawn.Spawn(t, cell, Map);
            spawnedThings.Add(t);
            return t;
        }

        public void BuildPerimeterWalls(CellRect rect)
        {
            ThingDef wall = ThingDefOf.Wall;
            ThingDef granite = DefDatabase<ThingDef>.GetNamedSilentFail("BlocksGranite") ?? ThingDefOf.Steel;
            foreach (IntVec3 c in rect.EdgeCells)
            {
                SpawnStructure(wall, granite, c);
            }
        }

        /// <summary>Builds a standard 1-tile wall + sandbag defensive cover line.</summary>
        public void BuildCoverLine(IntVec3 center, int halfWidth, bool facingNorth)
        {
            ThingDef sandbag = ThingDefOf.Sandbags;
            ThingDef wall = ThingDefOf.Wall;
            ThingDef granite = DefDatabase<ThingDef>.GetNamedSilentFail("BlocksGranite") ?? ThingDefOf.Steel;
            int zCover = center.z + (facingNorth ? 1 : -1);
            for (int dx = -halfWidth; dx <= halfWidth; dx++)
            {
                IntVec3 c = new IntVec3(center.x + dx, 0, zCover);
                // Alternating Wall - Sandbag - Wall pattern (classic 75%/50% RimWorld firing line)
                bool isPillar = Math.Abs(dx) % 2 == 1;
                SpawnStructure(isPillar ? wall : sandbag, isPillar ? granite : ThingDefOf.Cloth, c);
            }
        }

        /// <summary>
        /// Builds standard RimWorld Killbox Template A (24-tile shooting gallery + 1-tile entry choke + slowdown sandbags).
        /// Defenders stand on the south firing arc; attackers funnel in from the north 1-tile entry.
        /// </summary>
        public void BuildKillboxArc(out List<IntVec3> defenderCells, out IntVec3 entrySpawnCell, out List<IntVec3> turretCells)
        {
            defenderCells = new List<IntVec3>();
            turretCells = new List<IntVec3>();
            ThingDef wall = ThingDefOf.Wall;
            ThingDef sandbag = ThingDefOf.Sandbags;
            ThingDef granite = DefDatabase<ThingDef>.GetNamedSilentFail("BlocksGranite") ?? ThingDefOf.Steel;

            int cx = Center.x;
            int cz = Center.z;
            int halfW = 10;
            int southZ = cz - 12;
            int northZ = cz + 12; // 24-tile engagement distance!

            // Side & back walls enclosing the killbox
            for (int z = southZ - 3; z <= northZ + 6; z++)
            {
                SpawnStructure(wall, granite, new IntVec3(cx - halfW, 0, z));
                SpawnStructure(wall, granite, new IntVec3(cx + halfW, 0, z));
            }
            for (int x = cx - halfW; x <= cx + halfW; x++)
            {
                SpawnStructure(wall, granite, new IntVec3(x, 0, southZ - 3));
                // North wall with 1-tile center choke opening at x == cx
                if (x != cx)
                {
                    SpawnStructure(wall, granite, new IntVec3(x, 0, northZ));
                }
            }

            // Funnel slowdown sandbags just north of the choke (prevent enemies stopping in doorway)
            for (int dz = 1; dz <= 4; dz++)
            {
                SpawnStructure(sandbag, ThingDefOf.Cloth, new IntVec3(cx, 0, northZ + dz));
                SpawnStructure(wall, granite, new IntVec3(cx - 1, 0, northZ + dz));
                SpawnStructure(wall, granite, new IntVec3(cx + 1, 0, northZ + dz));
            }
            entrySpawnCell = new IntVec3(cx, 0, northZ + 6);

            // Defender sandbag+wall embrasure line at southZ + 1, defenders at southZ
            for (int dx = -4; dx <= 4; dx++)
            {
                IntVec3 coverCell = new IntVec3(cx + dx, 0, southZ + 1);
                bool pillar = Math.Abs(dx) % 2 == 1;
                SpawnStructure(pillar ? wall : sandbag, pillar ? granite : ThingDefOf.Cloth, coverCell);
            }
            int[] slotOffsets = { 0, -2, 2, -4, 4, -1, 1, -3, 3, -5 };
            foreach (int dx in slotOffsets)
            {
                defenderCells.Add(new IntVec3(cx + dx, 0, southZ));
            }

            // Flanking turret cells for R4-B EvP anti-turret testing
            turretCells.Add(new IntVec3(cx - 6, 0, southZ + 3));
            turretCells.Add(new IntVec3(cx + 6, 0, southZ + 3));
        }

        /// <summary>
        /// Builds Killbox Template B (14-tile short-range / 3v1 melee-block shotgun box).
        /// </summary>
        public void BuildKillboxChoke(out List<IntVec3> meleeBlockerCells, out List<IntVec3> shooterCells, out IntVec3 entrySpawnCell)
        {
            meleeBlockerCells = new List<IntVec3>();
            shooterCells = new List<IntVec3>();
            ThingDef wall = ThingDefOf.Wall;
            ThingDef granite = DefDatabase<ThingDef>.GetNamedSilentFail("BlocksGranite") ?? ThingDefOf.Steel;

            int cx = Center.x;
            int cz = Center.z;
            int halfW = 6;
            int chokeZ = cz + 5;
            int backZ = cz - 9; // ~14 tiles max depth

            for (int z = backZ; z <= chokeZ + 4; z++)
            {
                SpawnStructure(wall, granite, new IntVec3(cx - halfW, 0, z));
                SpawnStructure(wall, granite, new IntVec3(cx + halfW, 0, z));
            }
            for (int x = cx - halfW; x <= cx + halfW; x++)
            {
                SpawnStructure(wall, granite, new IntVec3(x, 0, backZ));
                if (x != cx)
                {
                    SpawnStructure(wall, granite, new IntVec3(x, 0, chokeZ));
                }
            }

            // Classic 3v1 melee blockers hugging the choke tile (cx, chokeZ)
            meleeBlockerCells.Add(new IntVec3(cx, 0, chokeZ - 1));
            meleeBlockerCells.Add(new IntVec3(cx - 1, 0, chokeZ - 1));
            meleeBlockerCells.Add(new IntVec3(cx + 1, 0, chokeZ - 1));

            // Shooters directly behind melee blockers (within 4 tiles -> zero vanilla friendly-fire zone + close shotgun range)
            for (int dx = -2; dx <= 2; dx++)
            {
                shooterCells.Add(new IntVec3(cx + dx, 0, chokeZ - 3));
            }
            entrySpawnCell = new IntVec3(cx, 0, chokeZ + 3);
        }

        public void BuildSymmetricArena(string terrainType, out IntVec3 teamACenter, out IntVec3 teamBCenter, int openHalfSep = 28, int midHalfSep = 18)
        {
            int cx = Center.x;
            int cz = Center.z;
            int clampedMid = Math.Max(12, Math.Min(34, midHalfSep));
            int clampedOpen = Math.Max(16, Math.Min(36, openHalfSep));
            if (string.Equals(terrainType, "MidCover", StringComparison.OrdinalIgnoreCase))
            {
                teamACenter = new IntVec3(cx, 0, cz - clampedMid);
                teamBCenter = new IntVec3(cx, 0, cz + clampedMid);
                // Symmetric mid-field sandbag + wall cover clusters
                BuildCoverLine(new IntVec3(cx - 8, 0, cz - 6), 3, true);
                BuildCoverLine(new IntVec3(cx + 8, 0, cz - 6), 3, true);
                BuildCoverLine(new IntVec3(cx, 0, cz - 8), 4, true);

                BuildCoverLine(new IntVec3(cx - 8, 0, cz + 6), 3, false);
                BuildCoverLine(new IntVec3(cx + 8, 0, cz + 6), 3, false);
                BuildCoverLine(new IntVec3(cx, 0, cz + 8), 4, false);
            }
            else
            {
                // OpenField: configurable initial separation (default 56 tiles), minimal light scatter cover
                teamACenter = new IntVec3(cx, 0, cz - clampedOpen);
                teamBCenter = new IntVec3(cx, 0, cz + clampedOpen);
                BuildCoverLine(new IntVec3(cx - 10, 0, cz - 14), 1, true);
                BuildCoverLine(new IntVec3(cx + 10, 0, cz - 14), 1, true);
                BuildCoverLine(new IntVec3(cx - 10, 0, cz + 14), 1, false);
                BuildCoverLine(new IntVec3(cx + 10, 0, cz + 14), 1, false);
            }
        }

        public void StabilizeNeeds(Pawn p)
        {
            if (p?.needs == null) return;
            if (p.needs.food != null) p.needs.food.CurLevelPercentage = 1f;
            if (p.needs.rest != null) p.needs.rest.CurLevelPercentage = 1f;
            if (p.needs.mood != null) p.needs.mood.CurLevelPercentage = 1f;
        }
    }
}
