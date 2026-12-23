using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using RimWorld;
using Verse;

namespace RimBench.Core
{
    /// <summary>
    /// Pre-test runtime audit of every loaded mod's special weapon/race/apparel Comps,
    /// Abilities, custom Verb classes, Projectile classes, DamageWorkers, and ModExtensions.
    /// Ensures we know BEFORE running benchmarks whether a mod relies on non-standard C# hooks.
    /// </summary>
    public static class ModMechanicsScanner
    {
        private static readonly HashSet<string> StandardWeaponComps = new HashSet<string>
        {
            "CompProperties_Forbiddable",
            "CompProperties_Styleable",
            "CompProperties_Art",
            "CompProperties_Biocodable",
            "CompProperties_Explosive",
            "CompProperties_BladelinkWeapon",
            "CompProperties_GeneratedName",
            "CompProperties_UniqueWeapon",
            "CompProperties_ChangeableProjectile",
            "CompProperties_Refuelable",
            "CompProperties_Drug",
            "CompEquippable",
            "CompQuality",
            "CompColorable",
            "CompForbiddable"
        };

        private static readonly HashSet<string> StandardVerbClasses = new HashSet<string>
        {
            "Verse.Verb_Shoot",
            "Verse.Verb_LaunchProjectile",
            "Verse.Verb_ShootOneUse",
            "Verse.Verb_ShootBeam",
            "RimWorld.Verb_ArcSprayIncinerator",
            "RimWorld.Verb_ArcSprayProjectile",
            "RimWorld.Verb_SpewFire"
        };

        private static readonly HashSet<string> StandardProjectileClasses = new HashSet<string>
        {
            "RimWorld.Bullet",
            "Verse.Projectile_Explosive",
            "RimWorld.Projectile_DoomsdayRocket",
            "RimWorld.Projectile_Liquid",
            "RimWorld.FireArrow",
            "RimWorld.Beam",
            "Verse.Projectile_SpawnsThing"
        };

        public static ModMechanicsManifest RunAndSave(string outDir)
        {
            var manifest = new ModMechanicsManifest
            {
                RimWorldVersion = VersionControl.CurrentVersionStringWithRev,
                ActiveModCount = ModsConfig.ActiveModsInLoadOrder.Count(),
                ActiveMods = ModsConfig.ActiveModsInLoadOrder
                    .Select(m => new ModMetaEntry { PackageId = m.PackageId, Name = m.Name })
                    .ToList()
            };

            var modBuckets = new Dictionary<string, ModMechanicsEntry>(StringComparer.OrdinalIgnoreCase);

            ModMechanicsEntry GetOrCreate(ModContentPack mod)
            {
                string pid = mod?.PackageId ?? "unknown";
                if (!modBuckets.TryGetValue(pid, out var entry))
                {
                    entry = new ModMechanicsEntry
                    {
                        PackageId = pid,
                        ModName = mod?.Name ?? pid
                    };
                    modBuckets[pid] = entry;
                }
                return entry;
            }

            // 1. Scan all Weapon ThingDefs
            foreach (ThingDef td in DefDatabase<ThingDef>.AllDefsListForReading)
            {
                if (td == null || td.equipmentType != EquipmentType.Primary)
                {
                    continue;
                }

                ModMechanicsEntry entry = GetOrCreate(td.modContentPack);
                var wRecord = new WeaponMechanicsRecord
                {
                    DefName = td.defName,
                    Label = td.label ?? td.defName,
                    IsRanged = td.IsRangedWeapon,
                    IsMelee = td.IsMeleeWeapon,
                    DestroyOnDrop = td.destroyOnDrop
                };

                // Custom comps & equippable abilities
                if (td.comps != null)
                {
                    foreach (CompProperties cp in td.comps)
                    {
                        if (cp == null) continue;
                        string typeName = cp.GetType().Name;
                        string compClassName = cp.compClass?.Name ?? "";
                        if (!StandardWeaponComps.Contains(typeName) && !StandardWeaponComps.Contains(compClassName))
                        {
                            string full = cp.GetType().FullName;
                            wRecord.SpecialComps.Add(full);
                            entry.UniqueWeaponComps.Add(full);
                        }
                        if (typeName.IndexOf("Ability", StringComparison.OrdinalIgnoreCase) >= 0 ||
                            compClassName.IndexOf("Ability", StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            wRecord.HasEquippableAbility = true;
                        }
                    }
                }

                // Custom weapon ModExtensions
                if (td.modExtensions != null)
                {
                    foreach (DefModExtension ext in td.modExtensions)
                    {
                        if (ext == null) continue;
                        string full = ext.GetType().FullName;
                        wRecord.WeaponExtensions.Add(full);
                        entry.UniqueModExtensions.Add(full);
                    }
                }

                // Custom Verbs & Projectiles
                if (td.Verbs != null)
                {
                    foreach (VerbProperties vp in td.Verbs)
                    {
                        if (vp == null) continue;
                        string vc = vp.verbClass?.FullName ?? "";
                        if (!string.IsNullOrEmpty(vc) && !StandardVerbClasses.Contains(vc))
                        {
                            wRecord.CustomVerbClasses.Add(vc);
                            entry.UniqueCustomVerbs.Add(vc);
                        }
                        ThingDef proj = vp.defaultProjectile;
                        if (proj != null)
                        {
                            string pc = proj.thingClass?.FullName ?? "";
                            if (!string.IsNullOrEmpty(pc) && !StandardProjectileClasses.Contains(pc))
                            {
                                wRecord.CustomProjectileClasses.Add(pc);
                                entry.UniqueCustomProjectiles.Add(pc);
                            }
                            if (proj.modExtensions != null)
                            {
                                foreach (DefModExtension pext in proj.modExtensions)
                                {
                                    if (pext == null) continue;
                                    string full = pext.GetType().FullName;
                                    wRecord.ProjectileExtensions.Add(full);
                                    entry.UniqueModExtensions.Add(full);
                                }
                            }
                            DamageDef ddef = proj.projectile?.damageDef;
                            if (ddef?.workerClass != null && ddef.workerClass.Namespace != "Verse" && ddef.workerClass.Namespace != "RimWorld")
                            {
                                string dw = ddef.workerClass.FullName;
                                wRecord.CustomDamageWorkers.Add(dw);
                                entry.UniqueCustomDamageWorkers.Add(dw);
                            }
                        }
                    }
                }

                // Custom melee tool DamageWorkers
                if (td.tools != null)
                {
                    foreach (Tool tool in td.tools)
                    {
                        if (tool?.capacities == null) continue;
                        foreach (ToolCapacityDef cap in tool.capacities)
                        {
                            foreach (ManeuverDef man in cap.Maneuvers)
                            {
                                DamageDef ddef = man?.verb?.meleeDamageDef;
                                if (ddef?.workerClass != null && ddef.workerClass.Namespace != "Verse" && ddef.workerClass.Namespace != "RimWorld")
                                {
                                    string dw = ddef.workerClass.FullName;
                                    wRecord.CustomDamageWorkers.Add(dw);
                                    entry.UniqueCustomDamageWorkers.Add(dw);
                                }
                            }
                        }
                    }
                }

                bool hasSpecial =
                    wRecord.SpecialComps.Count > 0 ||
                    wRecord.CustomVerbClasses.Count > 0 ||
                    wRecord.CustomProjectileClasses.Count > 0 ||
                    wRecord.CustomDamageWorkers.Count > 0 ||
                    wRecord.ProjectileExtensions.Count > 0 ||
                    wRecord.HasEquippableAbility;

                wRecord.RequiresLiveVerification = hasSpecial;
                entry.WeaponCount++;
                if (hasSpecial)
                {
                    entry.SpecialWeapons.Add(wRecord);
                }
            }

            // 2. Scan Pawn Races for innate combat stat multipliers & racial comps/abilities
            foreach (ThingDef td in DefDatabase<ThingDef>.AllDefsListForReading)
            {
                if (td?.race == null || !td.race.Humanlike) continue;
                ModMechanicsEntry entry = GetOrCreate(td.modContentPack);
                var raceRec = new RaceCombatRecord
                {
                    DefName = td.defName,
                    Label = td.label ?? td.defName,
                    MoveSpeed = td.GetStatValueAbstract(StatDefOf.MoveSpeed),
                    AimingDelayFactor = td.GetStatValueAbstract(StatDefOf.AimingDelayFactor),
                    ShootingAccuracyPawn = td.GetStatValueAbstract(StatDefOf.ShootingAccuracyPawn),
                    MeleeHitChance = td.GetStatValueAbstract(StatDefOf.MeleeHitChance),
                    MeleeDodgeChance = td.GetStatValueAbstract(StatDefOf.MeleeDodgeChance),
                    ArmorSharp = td.GetStatValueAbstract(StatDefOf.ArmorRating_Sharp),
                    ArmorBlunt = td.GetStatValueAbstract(StatDefOf.ArmorRating_Blunt),
                    ArmorHeat = td.GetStatValueAbstract(StatDefOf.ArmorRating_Heat),
                    BaseHealthScale = td.race.baseHealthScale,
                    BaseBodySize = td.race.baseBodySize
                };
                if (td.comps != null)
                {
                    foreach (CompProperties cp in td.comps)
                    {
                        if (cp == null) continue;
                        string ns = cp.GetType().Namespace ?? "";
                        if (ns != "Verse" && ns != "RimWorld")
                        {
                            raceRec.CustomRaceComps.Add(cp.GetType().FullName);
                        }
                    }
                }
                entry.HumanlikeRaces.Add(raceRec);
            }

            // 3. Scan AbilityDefs & Apparel Shield/Ability Comps per mod
            foreach (AbilityDef ab in DefDatabase<AbilityDef>.AllDefsListForReading)
            {
                if (ab?.modContentPack == null) continue;
                ModMechanicsEntry entry = GetOrCreate(ab.modContentPack);
                entry.AbilityDefs.Add(ab.defName);
            }

            foreach (ThingDef td in DefDatabase<ThingDef>.AllDefsListForReading)
            {
                if (td == null || !td.IsApparel || td.comps == null) continue;
                ModMechanicsEntry entry = GetOrCreate(td.modContentPack);
                foreach (CompProperties cp in td.comps)
                {
                    if (cp == null) continue;
                    string tn = cp.GetType().FullName ?? "";
                    if (tn.IndexOf("Shield", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        tn.IndexOf("Ability", StringComparison.OrdinalIgnoreCase) >= 0 ||
                        (cp.GetType().Namespace != "Verse" && cp.GetType().Namespace != "RimWorld"))
                    {
                        entry.SpecialApparelComps.Add($"{td.defName}:{cp.GetType().Name}");
                    }
                }
            }

            // 4. Scan all combat-capable non-player FactionDefs
            foreach (FactionDef f in DefDatabase<FactionDef>.AllDefsListForReading)
            {
                if (f == null || f.isPlayer || f.pawnGroupMakers == null) continue;
                var combatMakers = f.pawnGroupMakers.Where(g => g != null && g.kindDef == PawnGroupKindDefOf.Combat).ToList();
                if (combatMakers.Count == 0) continue;

                float minPts = float.MaxValue;
                var pkMap = new Dictionary<string, FactionPawnKindRecord>(StringComparer.OrdinalIgnoreCase);
                var combatGroups = new List<FactionCombatGroupRecord>();
                for (int gi = 0; gi < combatMakers.Count; gi++)
                {
                    var gm = combatMakers[gi];
                    float gmMinPts = 0f;
                    try
                    {
                        float mp = gm.MinPointsToGenerateAnything(f);
                        if (mp > 0f)
                        {
                            gmMinPts = mp;
                            if (mp < minPts) minPts = mp;
                        }
                    }
                    catch { }

                    var grpRec = new FactionCombatGroupRecord
                    {
                        GroupIndex = gi,
                        Commonality = gm.commonality,
                        MinPoints = gmMinPts,
                        MaxTotalPoints = gm.maxTotalPoints,
                        DisallowedStrategies = gm.disallowedStrategies?
                            .Where(s => s != null && !string.IsNullOrEmpty(s.defName))
                            .Select(s => s.defName)
                            .ToList() ?? new List<string>()
                    };

                    if (gm.options != null)
                    {
                        var grpOptMap = new Dictionary<string, FactionPawnKindRecord>(StringComparer.OrdinalIgnoreCase);
                        foreach (PawnGenOption opt in gm.options)
                        {
                            if (opt?.kind == null) continue;
                            string pkdn = opt.kind.defName;
                            if (!pkMap.TryGetValue(pkdn, out var rec))
                            {
                                rec = new FactionPawnKindRecord
                                {
                                    DefName = pkdn,
                                    Label = opt.kind.label ?? pkdn,
                                    CombatPower = opt.kind.combatPower,
                                    Weight = opt.selectionWeight
                                };
                                pkMap[pkdn] = rec;
                            }
                            else
                            {
                                rec.Weight += opt.selectionWeight;
                            }

                            if (!grpOptMap.TryGetValue(pkdn, out var grec))
                            {
                                grec = new FactionPawnKindRecord
                                {
                                    DefName = pkdn,
                                    Label = opt.kind.label ?? pkdn,
                                    CombatPower = opt.kind.combatPower,
                                    Weight = opt.selectionWeight
                                };
                                grpOptMap[pkdn] = grec;
                            }
                            else
                            {
                                grec.Weight += opt.selectionWeight;
                            }
                        }

                        grpRec.Options = grpOptMap.Values
                            .OrderByDescending(x => x.Weight)
                            .ThenByDescending(x => x.CombatPower)
                            .ToList();
                    }

                    combatGroups.Add(grpRec);
                }

                manifest.CombatFactions.Add(new FactionCombatRecord
                {
                    DefName = f.defName,
                    Label = f.label ?? f.defName,
                    PackageId = f.modContentPack?.PackageId ?? "unknown",
                    ModName = f.modContentPack?.Name ?? "unknown",
                    TechLevel = f.techLevel.ToString(),
                    Hidden = f.hidden,
                    PermanentEnemy = f.permanentEnemy,
                    CombatGroupMakerCount = combatMakers.Count,
                    MinPoints = minPts < float.MaxValue ? minPts : 0f,
                    PawnKinds = pkMap.Values.OrderBy(x => x.CombatPower).ToList(),
                    CombatGroups = combatGroups
                });
            }
            manifest.CombatFactions = manifest.CombatFactions
                .OrderBy(f => f.PackageId)
                .ThenBy(f => f.DefName)
                .ToList();

            manifest.Mods = modBuckets.Values
                .Where(m => m.WeaponCount > 0 || m.HumanlikeRaces.Count > 0 || m.AbilityDefs.Count > 0)
                .OrderByDescending(m => m.SpecialWeapons.Count)
                .ToList();

            string outPath = Path.Combine(outDir, "mod_mechanics_manifest.json");
            RimBenchPaths.WriteJsonAtomic(outPath, manifest);
            Log.Message($"[RimBench] Pre-test mechanics manifest written: {manifest.Mods.Count} mods, {manifest.CombatFactions.Count} combat factions -> {outPath}");
            return manifest;
        }
    }

    public class ModMechanicsManifest
    {
        public string RimWorldVersion { get; set; }
        public int ActiveModCount { get; set; }
        public List<ModMetaEntry> ActiveMods { get; set; } = new List<ModMetaEntry>();
        public List<ModMechanicsEntry> Mods { get; set; } = new List<ModMechanicsEntry>();
        public List<FactionCombatRecord> CombatFactions { get; set; } = new List<FactionCombatRecord>();
    }

    public class FactionCombatRecord
    {
        public string DefName { get; set; }
        public string Label { get; set; }
        public string PackageId { get; set; }
        public string ModName { get; set; }
        public string TechLevel { get; set; }
        public bool Hidden { get; set; }
        public bool PermanentEnemy { get; set; }
        public int CombatGroupMakerCount { get; set; }
        public float MinPoints { get; set; }
        public List<FactionPawnKindRecord> PawnKinds { get; set; } = new List<FactionPawnKindRecord>();
        public List<FactionCombatGroupRecord> CombatGroups { get; set; } = new List<FactionCombatGroupRecord>();
    }

    public class FactionCombatGroupRecord
    {
        public int GroupIndex { get; set; }
        public float Commonality { get; set; }
        public float MinPoints { get; set; }
        public float MaxTotalPoints { get; set; }
        public List<string> DisallowedStrategies { get; set; } = new List<string>();
        public List<FactionPawnKindRecord> Options { get; set; } = new List<FactionPawnKindRecord>();
    }

    public class FactionPawnKindRecord
    {
        public string DefName { get; set; }
        public string Label { get; set; }
        public float CombatPower { get; set; }
        public float Weight { get; set; }
    }

    public class ModMetaEntry
    {
        public string PackageId { get; set; }
        public string Name { get; set; }
    }

    public class ModMechanicsEntry
    {
        public string PackageId { get; set; }
        public string ModName { get; set; }
        public int WeaponCount { get; set; }
        public HashSet<string> UniqueWeaponComps { get; set; } = new HashSet<string>();
        public HashSet<string> UniqueCustomVerbs { get; set; } = new HashSet<string>();
        public HashSet<string> UniqueCustomProjectiles { get; set; } = new HashSet<string>();
        public HashSet<string> UniqueCustomDamageWorkers { get; set; } = new HashSet<string>();
        public HashSet<string> UniqueModExtensions { get; set; } = new HashSet<string>();
        public List<WeaponMechanicsRecord> SpecialWeapons { get; set; } = new List<WeaponMechanicsRecord>();
        public List<RaceCombatRecord> HumanlikeRaces { get; set; } = new List<RaceCombatRecord>();
        public List<string> AbilityDefs { get; set; } = new List<string>();
        public HashSet<string> SpecialApparelComps { get; set; } = new HashSet<string>();
    }

    public class WeaponMechanicsRecord
    {
        public string DefName { get; set; }
        public string Label { get; set; }
        public bool IsRanged { get; set; }
        public bool IsMelee { get; set; }
        public bool DestroyOnDrop { get; set; }
        public bool HasEquippableAbility { get; set; }
        public bool RequiresLiveVerification { get; set; }
        public List<string> SpecialComps { get; set; } = new List<string>();
        public List<string> CustomVerbClasses { get; set; } = new List<string>();
        public List<string> CustomProjectileClasses { get; set; } = new List<string>();
        public List<string> CustomDamageWorkers { get; set; } = new List<string>();
        public List<string> WeaponExtensions { get; set; } = new List<string>();
        public List<string> ProjectileExtensions { get; set; } = new List<string>();
    }

    public class RaceCombatRecord
    {
        public string DefName { get; set; }
        public string Label { get; set; }
        public float MoveSpeed { get; set; }
        public float AimingDelayFactor { get; set; }
        public float ShootingAccuracyPawn { get; set; }
        public float MeleeHitChance { get; set; }
        public float MeleeDodgeChance { get; set; }
        public float ArmorSharp { get; set; }
        public float ArmorBlunt { get; set; }
        public float ArmorHeat { get; set; }
        public float BaseHealthScale { get; set; }
        public float BaseBodySize { get; set; }
        public List<string> CustomRaceComps { get; set; } = new List<string>();
    }
}
