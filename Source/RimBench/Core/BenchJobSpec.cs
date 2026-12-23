using System.Collections.Generic;

namespace RimBench.Core
{
    public class BenchJobSpec
    {
        public string JobId { get; set; } = "rimbench_default";
        public int Seed { get; set; } = 20261208;
        public bool AutoQuit { get; set; } = true;
        public int TicksPerFrameBudgetMs { get; set; } = 45;
        public bool RunPreMechanicsScan { get; set; } = true;
        public bool RunFidelityCheck { get; set; } = true;
        public bool ResumeFromExistingCsv { get; set; } = true;
        public bool FlattenEntireMap { get; set; } = true;
        public int MaxTrialsPerSession { get; set; } = 0;
        public bool SuppressVisualEffects { get; set; } = true;
        public bool IgnoreIdeologyEffects { get; set; } = true;
        public FidelityCheckSpec FidelitySpec { get; set; } = new FidelityCheckSpec();
        public RangeSuiteSpec RangeSuite { get; set; } = new RangeSuiteSpec();
        public ArenaSuiteSpec ArenaSuite { get; set; } = new ArenaSuiteSpec();
    }

    public class FidelityCheckSpec
    {
        public string TestWeaponDef { get; set; } = "Gun_AssaultRifle";
        public string SecondaryWeaponDef { get; set; } = "Rukaya_LaserRifle";
        public int RangeTicks { get; set; } = 1800;
        public int ArenaPoints { get; set; } = 1500;
        public int ArenaMaxTicks { get; set; } = 4800;
        public float MaxAcceptableDriftPercent { get; set; } = 2.0f;
        public bool FallbackToNormalSpeedOnDrift { get; set; } = false;
    }

    public class RangeSuiteSpec
    {
        public bool Enabled { get; set; } = true;
        /// <summary>Empty = ALL active mods (full benchmark). Non-empty = filter to listed mod packageIds.</summary>
        public List<string> TargetModPackageIds { get; set; } = new List<string>();
        /// <summary>Optional explicit weapon defNames filter (if non-empty, overrides packageId filter).</summary>
        public List<string> TargetWeaponDefs { get; set; } = new List<string>();
        public bool IncludeMelee { get; set; } = true;
        public bool IncludeRanged { get; set; } = true;
        public bool IncludeActiveModes { get; set; } = true;
        public int ShooterSkill { get; set; } = 10;
        /// <summary>Optional extra skill pass (e.g. 15) for scaling weapons like Kiiro prototype sniper.</summary>
        public List<int> ExtraShooterSkills { get; set; } = new List<int> { 15 };
        public string WeaponQuality { get; set; } = "Normal";
        /// <summary>
        /// 4 standard RimWorld meta profiles:
        /// Baseline, GunSpecialist, HyperSpeed, HyperSpeedDarkCentipede
        /// </summary>
        public List<string> Profiles { get; set; } = new List<string>
        {
            "Baseline",
            "GunSpecialist",
            "HyperSpeed",
            "HyperSpeedDarkCentipede"
        };
        /// <summary>
        /// Scenarios: R1_Standard, R2_Swarm, R2_LinePierce, R3_ChargeTrack, R4A_KillboxArc, R4A_KillboxChoke
        /// </summary>
        public List<string> Scenarios { get; set; } = new List<string>
        {
            "R1_Standard",
            "R2_Swarm",
            "R2_LinePierce",
            "R3_ChargeTrack",
            "R4A_KillboxArc",
            "R4A_KillboxChoke"
        };
        public int TrialTicks { get; set; } = 1800;
        public int KillboxTrialTicks { get; set; } = 4200;
        public int MaxTargetsPerTrial { get; set; } = 12;
        public int MaxWeaponsToRun { get; set; } = 0; // 0 = unlimited
        public bool WriteEventsJsonl { get; set; } = false;
        public bool IncludeFixedLineChecks { get; set; } = true;
        public string FixedLineQuality { get; set; } = "Legendary";
        public int FixedLineSkill { get; set; } = 20;
    }

    public class ArenaSuiteSpec
    {
        public bool Enabled { get; set; } = true;
        public List<int> PointTiers { get; set; } = new List<int> { 1500, 5500, 10000 };
        public List<string> Terrains { get; set; } = new List<string> { "OpenField", "MidCover" };
        public int RoundsVsModded { get; set; } = 5;
        public int RoundsVsVanillaBaseline { get; set; } = 10;
        public int MaxMatchTicks { get; set; } = 12000;
        /// <summary>Empty = all combat-capable non-player factions.</summary>
        public List<string> SubjectFactions { get; set; } = new List<string>();
        /// <summary>Vanilla baseline faction defNames (Pirate, Empire, Mechanoid).</summary>
        public List<string> VanillaBaselineFactions { get; set; } = new List<string> { "Pirate", "Empire", "Mechanoid" };
        public bool ModdedPlusVanillaBaselinesOnly { get; set; } = false;
        public List<string> CompareFactions { get; set; } = new List<string>();
        public bool IncludeKillboxEvP { get; set; } = false;
        public int KillboxEvPRounds { get; set; } = 3;
        /// <summary>AllPairs, Anchor, or Legacy</summary>
        public string SchedulingMode { get; set; } = "AllPairs";
        public List<string> SecondaryFactions { get; set; } = new List<string>();
        public List<string> AnchorFactions { get; set; } = new List<string> { "Empire", "Mechanoid", "Pirate" };
        public int RoundsSecondaryVsAnchor { get; set; } = 2;
        public List<string> ExtraHighConfidenceFactions { get; set; } = new List<string>();
        public int RoundsHighConfidenceVsVanilla { get; set; } = 10;
        public int SquadSpawnSpacing { get; set; } = 3;
        public int OpenFieldHalfSeparation { get; set; } = 28;
        public int MidCoverHalfSeparation { get; set; } = 18;
        public Dictionary<string, string> FactionRaidStrategies { get; set; } = new Dictionary<string, string>();
        public Dictionary<string, string> FactionPawnGroups { get; set; } = new Dictionary<string, string>();
        public bool ExecuteCustomRaidStrategyWorker { get; set; } = true;
    }
}
