using System;
using System.Collections.Generic;
using RimBench.Adapters;
using RimWorld;
using Verse;
using Verse.AI;

namespace RimBench.Core
{
    public static class BenchPawnFactory
    {
        public static QualityCategory ParseQuality(string q)
        {
            if (Enum.TryParse<QualityCategory>(q, ignoreCase: true, out var cat))
            {
                return cat;
            }
            return QualityCategory.Normal;
        }

        private static PawnKindDef GetStandardHumanKind()
        {
            return DefDatabase<PawnKindDef>.GetNamedSilentFail("RimBench_StandardHuman")
                ?? PawnKindDefOf.Colonist;
        }

        private static Pawn GenerateCleanBaselinerHuman(Faction faction, float age)
        {
            var req = new PawnGenerationRequest(
                GetStandardHumanKind(),
                faction,
                PawnGenerationContext.NonPlayer,
                forceGenerateNewPawn: true,
                allowDead: false,
                allowDowned: false,
                canGeneratePawnRelations: false,
                mustBeCapableOfViolence: true,
                colonistRelationChanceFactor: 0f,
                allowFood: false,
                allowAddictions: false,
                fixedBiologicalAge: age,
                fixedChronologicalAge: age,
                fixedGender: Gender.Male,
                forcedXenotype: ModsConfig.BiotechActive ? XenotypeDefOf.Baseliner : null,
                forceNoIdeo: true,
                forceNoBackstory: true,
                forbidAnyTitle: true);

            Pawn p = PawnGenerator.GeneratePawn(req);
            p.story?.traits?.allTraits?.Clear();
            p.health?.RemoveAllHediffs();
            p.apparel?.DestroyAll();
            p.equipment?.DestroyAllEquipment();
            p.inventory?.DestroyAll();
            if (ModsConfig.BiotechActive && p.genes != null)
            {
                p.genes.SetXenotypeDirect(XenotypeDefOf.Baseliner);
            }
            return p;
        }

        public static Pawn SpawnStandardShooter(
            BenchSandbox sandbox,
            IntVec3 cell,
            ThingDef weaponDef,
            string modeKey,
            string profileKey,
            int skillLevel,
            QualityCategory quality,
            Faction faction = null)
        {
            Faction f = faction ?? Faction.OfPlayer;
            Pawn p = GenerateCleanBaselinerHuman(f, 25f);

            // Set exact shooting & melee skill
            if (p.skills != null)
            {
                SkillRecord shoot = p.skills.GetSkill(SkillDefOf.Shooting);
                if (shoot != null) shoot.Level = skillLevel;
                SkillRecord melee = p.skills.GetSkill(SkillDefOf.Melee);
                if (melee != null) melee.Level = skillLevel;
            }

            // Apply benchmark profile Hediff (Baseline / GunSpecialist / HyperSpeed / HyperSpeedDark)
            ApplyProfileHediff(p, profileKey);

            // Give basic Marine armor to shooters in Killbox/Charge scenarios so they don't instantly die to stray return fire if any
            if (weaponDef != null)
            {
                ThingDef stuff = weaponDef.MadeFromStuff ? (ThingDefOf.Plasteel ?? ThingDefOf.Steel) : null;
                ThingWithComps wep = (ThingWithComps)ThingMaker.MakeThing(weaponDef, stuff);
                CompQuality cq = wep.TryGetComp<CompQuality>();
                cq?.SetQuality(quality, ArtGenerationContext.Outsider);
                p.equipment.AddEquipment(wep);

                // Apply weapon mode (Normal / ActiveMatter / AltVerbSwitch)
                var variants = WeaponModeAdapter.GetVariants(weaponDef, includeActiveModes: true);
                var chosen = variants.Find(v => string.Equals(v.ModeKey, modeKey, StringComparison.OrdinalIgnoreCase));
                chosen?.ApplyMode?.Invoke(wep, p);
            }

            GenSpawn.Spawn(p, cell, sandbox.Map);
            sandbox.TrackPawn(p);
            if (p.drafter != null && f == Faction.OfPlayer)
            {
                p.drafter.Drafted = true;
            }
            sandbox.StabilizeNeeds(p);
            return p;
        }

        public static void ApplyProfileHediff(Pawn p, string profileKey)
        {
            string hName = profileKey switch
            {
                "GunSpecialist" => "RimBench_Profile_GunSpecialist",
                "HyperSpeed" => "RimBench_Profile_HyperSpeed",
                "HyperSpeedDarkCentipede" => "RimBench_Profile_HyperSpeedDark",
                "HyperSpeedDark" => "RimBench_Profile_HyperSpeedDark",
                _ => "RimBench_Profile_Baseline"
            };
            HediffDef hdef = DefDatabase<HediffDef>.GetNamedSilentFail(hName);
            if (hdef != null && p.health != null)
            {
                p.health.AddHediff(hdef);
            }
        }

        public static Pawn SpawnArmorDummy(
            BenchSandbox sandbox,
            IntVec3 cell,
            string targetArmorKey,
            bool passiveTarget = true)
        {
            if (string.Equals(targetArmorKey, "Centipede", StringComparison.OrdinalIgnoreCase))
            {
                PawnKindDef centKind = DefDatabase<PawnKindDef>.GetNamedSilentFail("Mech_CentipedeBlaster")
                    ?? DefDatabase<PawnKindDef>.GetNamedSilentFail("Mech_CentipedeGunner");
                if (centKind != null)
                {
                    Pawn mech = PawnGenerator.GeneratePawn(new PawnGenerationRequest(centKind, Faction.OfMechanoids, forceGenerateNewPawn: true));
                    if (passiveTarget)
                    {
                        mech.equipment?.DestroyAllEquipment();
                    }
                    GenSpawn.Spawn(mech, cell, sandbox.Map);
                    sandbox.TrackPawn(mech);
                    return mech;
                }
            }

            // Always use a humanlike hostile faction (never Mechanoids!) for human armor dummies
            Faction hostF = Find.FactionManager.FirstFactionOfDef(FactionDefOf.Pirate)
                ?? Faction.OfAncientsHostile;
            Pawn p = GenerateCleanBaselinerHuman(hostF, 28f);

            // Dress with exact vanilla armor benchmark
            EquipBenchmarkArmor(p, targetArmorKey);

            if (!passiveTarget)
            {
                // Give simple club for charging dummy
                ThingDef clubDef = DefDatabase<ThingDef>.GetNamedSilentFail("MeleeWeapon_Club");
                if (clubDef != null)
                {
                    p.equipment.AddEquipment((ThingWithComps)ThingMaker.MakeThing(clubDef, ThingDefOf.WoodLog));
                }
            }

            GenSpawn.Spawn(p, cell, sandbox.Map);
            sandbox.TrackPawn(p);
            sandbox.StabilizeNeeds(p);
            return p;
        }

        public static void EquipBenchmarkArmor(Pawn p, string armorKey)
        {
            if (p?.apparel == null) return;
            void Wear(string defName, ThingDef stuff = null)
            {
                ThingDef td = DefDatabase<ThingDef>.GetNamedSilentFail(defName);
                if (td == null) return;
                Apparel ap = (Apparel)ThingMaker.MakeThing(td, td.MadeFromStuff ? (stuff ?? GenStuff.DefaultStuffFor(td)) : null);
                ap.TryGetComp<CompQuality>()?.SetQuality(QualityCategory.Normal, ArtGenerationContext.Outsider);
                p.apparel.Wear(ap, dropReplacedApparel: false);
            }

            switch (armorKey)
            {
                case "Flak":
                    Wear("Apparel_BasicShirt", ThingDefOf.Cloth);
                    Wear("Apparel_Pants", ThingDefOf.Cloth);
                    Wear("Apparel_FlakVest");
                    Wear("Apparel_SimpleHelmet", ThingDefOf.Steel);
                    break;
                case "Marine":
                    Wear("Apparel_PowerArmor");
                    Wear("Apparel_PowerArmorHelmet");
                    break;
                case "Cataphract":
                    Wear("Apparel_ArmorCataphract");
                    Wear("Apparel_ArmorHelmetCataphract");
                    break;
                case "Unarmored":
                default:
                    Wear("Apparel_BasicShirt", ThingDefOf.Cloth);
                    Wear("Apparel_Pants", ThingDefOf.Cloth);
                    break;
            }
        }

        public static void ForceAttackTarget(Pawn attacker, Pawn target)
        {
            if (attacker == null || target == null || attacker.Dead || attacker.Downed || target.Dead || !attacker.Spawned || !target.Spawned)
                return;

            if (attacker.jobs == null) return;
            bool isMelee = attacker.equipment?.Primary?.def?.IsMeleeWeapon ?? true;

            if (isMelee)
            {
                if (attacker.CurJobDef != JobDefOf.AttackMelee || attacker.CurJob?.targetA.Thing != target)
                {
                    Job j = JobMaker.MakeJob(JobDefOf.AttackMelee, target);
                    j.killIncappedTarget = true;
                    attacker.jobs.StartJob(j, JobCondition.InterruptForced);
                }
            }
            else
            {
                if (attacker.CurJobDef != JobDefOf.AttackStatic || attacker.CurJob?.targetA.Thing != target)
                {
                    Job j = JobMaker.MakeJob(JobDefOf.AttackStatic, target);
                    j.endIfCantShootTargetFromCurPos = false;
                    attacker.jobs.StartJob(j, JobCondition.InterruptForced);
                }
            }
        }

        public static void HoldPosition(Pawn p)
        {
            if (p == null || p.Dead || p.Downed || !p.Spawned || p.jobs == null) return;
            if (p.CurJobDef != JobDefOf.Wait_Combat && p.CurJobDef != JobDefOf.Wait)
            {
                Job j = JobMaker.MakeJob(JobDefOf.Wait);
                j.expiryInterval = 600;
                p.jobs.StartJob(j, JobCondition.InterruptForced);
            }
        }
    }
}
