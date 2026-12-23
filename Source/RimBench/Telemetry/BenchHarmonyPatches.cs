using System;
using HarmonyLib;
using RimBench.Core;
using RimWorld;
using UnityEngine;
using Verse;

namespace RimBench.Telemetry
{
    [StaticConstructorOnStartup]
    public static class BenchHarmonyBootstrap
    {
        static BenchHarmonyBootstrap()
        {
            try
            {
                var harmony = new Harmony("zyszhao.rimbench");
                harmony.PatchAll(typeof(BenchHarmonyBootstrap).Assembly);
                BenchAudioMuter.EnforceIfMuted();
                Log.Message("[RimBench] Harmony telemetry & sandbox patches initialized.");
            }
            catch (Exception ex)
            {
                Log.Error("[RimBench] Harmony PatchAll failed: " + ex);
            }
        }
    }

    [HarmonyPatch(typeof(Thing), nameof(Thing.TakeDamage))]
    public static class Patch_Thing_TakeDamage
    {
        public static void Postfix(Thing __instance, DamageInfo dinfo, DamageWorker.DamageResult __result)
        {
            if (!BenchTelemetry.IsRecording) return;
            BenchTelemetry.RecordDamage(__instance, dinfo, __result);
        }
    }

    [HarmonyPatch(typeof(Verb_LaunchProjectile), "TryCastShot")]
    public static class Patch_Verb_LaunchProjectile_TryCastShot
    {
        public static void Postfix(Verb_LaunchProjectile __instance, bool __result)
        {
            if (!BenchTelemetry.IsRecording || !__result) return;
            if (__instance.CasterPawn != null)
            {
                BenchTelemetry.RecordShotFired(__instance.CasterPawn, __instance);
            }
        }
    }

    [HarmonyPatch(typeof(Verb_ShootBeam), "TryCastShot")]
    public static class Patch_Verb_ShootBeam_TryCastShot
    {
        public static void Postfix(Verb_ShootBeam __instance, bool __result)
        {
            if (!BenchTelemetry.IsRecording || !__result) return;
            if (__instance.CasterPawn != null)
            {
                BenchTelemetry.RecordShotFired(__instance.CasterPawn, __instance);
            }
        }
    }

    [HarmonyPatch(typeof(Verb_MeleeAttack), "TryCastShot")]
    public static class Patch_Verb_MeleeAttack_TryCastShot
    {
        public static void Postfix(Verb_MeleeAttack __instance, bool __result)
        {
            if (!BenchTelemetry.IsRecording || !__result) return;
            if (__instance.CasterPawn != null)
            {
                BenchTelemetry.RecordShotFired(__instance.CasterPawn, __instance);
            }
        }
    }

    [HarmonyPatch(typeof(Pawn_HealthTracker), "MakeDowned")]
    public static class Patch_Pawn_HealthTracker_MakeDowned
    {
        public static void Postfix(Pawn ___pawn, DamageInfo? dinfo)
        {
            if (!BenchTelemetry.IsRecording) return;
            BenchTelemetry.RecordPawnDowned(___pawn, dinfo);
        }
    }

    [HarmonyPatch(typeof(Pawn), nameof(Pawn.Kill))]
    public static class Patch_Pawn_Kill
    {
        public static void Prefix(Pawn __instance, DamageInfo? dinfo)
        {
            if (!BenchTelemetry.IsRecording) return;
            BenchTelemetry.RecordPawnKilled(__instance, dinfo);
        }
    }

    /// <summary>
    /// Scoped arena hostility override: allows ANY two factions (even normally allied/neutral)
    /// to fight cleanly inside RimBench without mutating global faction diplomacy.
    /// </summary>
    [HarmonyPatch(typeof(GenHostility), nameof(GenHostility.HostileTo), new Type[] { typeof(Thing), typeof(Thing) })]
    public static class Patch_GenHostility_HostileTo_Things
    {
        public static bool Prefix(Thing a, Thing b, ref bool __result)
        {
            if (BenchTelemetry.AreArenaHostile(a, b, out bool hostile))
            {
                __result = hostile;
                return false;
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(GenHostility), nameof(GenHostility.HostileTo), new Type[] { typeof(Thing), typeof(Faction) })]
    public static class Patch_GenHostility_HostileTo_ThingFaction
    {
        public static bool Prefix(Thing t, Faction fac, ref bool __result)
        {
            if (BenchTelemetry.AreArenaHostile(t, fac, out bool hostile))
            {
                __result = hostile;
                return false;
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(FactionUtility), nameof(FactionUtility.HostileTo), new Type[] { typeof(Faction), typeof(Faction) })]
    public static class Patch_FactionUtility_HostileTo_Factions
    {
        public static bool Prefix(Faction fac, Faction other, ref bool __result)
        {
            if (BenchTelemetry.AreArenaFactionsHostile(fac, other, out bool hostile))
            {
                __result = hostile;
                return false;
            }
            return true;
        }
    }

    /// <summary>
    /// Suppress storyteller incidents during active benchmark execution so raids/weather don't pollute tests.
    /// </summary>
    [HarmonyPatch(typeof(Storyteller), nameof(Storyteller.StorytellerTick))]
    public static class Patch_Storyteller_StorytellerTick
    {
        public static bool Prefix()
        {
            return !BenchController.IsActive;
        }
    }

    /// <summary>
    /// Suppress periodic autosaving during active benchmark execution to prevent save serialization stalls and log spam.
    /// </summary>
    [HarmonyPatch(typeof(Autosaver), nameof(Autosaver.AutosaverTick))]
    public static class Patch_Autosaver_AutosaverTick
    {
        public static bool Prefix()
        {
            return !BenchController.IsActive;
        }
    }

    /// <summary>
    /// Prevents broken third-party PawnFlyers/renderers from throwing out of Map.MapUpdate()
    /// and starving GameComponentUtility.GameComponentUpdate() (which hosts BenchController's circuit breaker).
    /// </summary>
    [HarmonyPatch(typeof(Map), nameof(Map.MapUpdate))]
    public static class Patch_Map_MapUpdate_Finalizer
    {
        private static int lastLogFrame = -999;

        public static Exception Finalizer(Exception __exception)
        {
            if (__exception != null && BenchController.IsActive)
            {
                if (Time.frameCount - lastLogFrame >= 120)
                {
                    lastLogFrame = Time.frameCount;
                    Log.Warning($"[RimBench] Suppressed MapUpdate exception during active trial: {__exception.GetType().Name}: {__exception.Message}");
                }
                return null;
            }
            return __exception;
        }
    }

    /// <summary>
    /// Prevents unsupported darkroom roofs from collapsing and crushing test pawns during active benchmarks.
    /// </summary>
    [HarmonyPatch(typeof(RoofCollapseBufferResolver), nameof(RoofCollapseBufferResolver.CollapseRoofsMarkedToCollapse))]
    public static class Patch_RoofCollapseBufferResolver_Collapse
    {
        public static bool Prefix(Map ___map)
        {
            if (BenchController.IsActive)
            {
                ___map?.roofCollapseBuffer?.Clear();
                return false;
            }
            return true;
        }
    }

    /// <summary>
    /// Prevents uncaught third-party mod exceptions inside TickManagerUpdate() from aborting Game.UpdatePlay()
    /// before GameComponentUtility.GameComponentUpdate() (which hosts BenchController's circuit breaker).
    /// </summary>
    [HarmonyPatch(typeof(TickManager), nameof(TickManager.TickManagerUpdate))]
    public static class Patch_TickManager_TickManagerUpdate_Finalizer
    {
        private static int lastLogFrame = -999;

        public static Exception Finalizer(Exception __exception)
        {
            if (__exception != null && BenchController.IsActive)
            {
                if (Time.frameCount - lastLogFrame >= 120)
                {
                    lastLogFrame = Time.frameCount;
                    Log.Warning($"[RimBench] Suppressed TickManagerUpdate exception during active trial: {__exception.GetType().Name}: {__exception.Message}");
                }
                return null;
            }
            return __exception;
        }
    }

    /// <summary>
    /// Suppress letter popups & pause-on-threat during unattended benchmark execution.
    /// </summary>
    [HarmonyPatch(typeof(LetterStack), nameof(LetterStack.ReceiveLetter), new Type[] { typeof(Letter), typeof(string), typeof(int), typeof(bool) })]
    public static class Patch_LetterStack_ReceiveLetter
    {
        public static bool Prefix()
        {
            return !BenchController.IsActive;
        }
    }

    /// <summary>
    /// Prevent GameOver countdown/letters when unattended CLI runs purge starter colonists.
    /// </summary>
    [HarmonyPatch(typeof(GameEnder), nameof(GameEnder.CheckOrUpdateGameOver))]
    public static class Patch_GameEnder_CheckOrUpdateGameOver
    {
        public static bool Prefix(GameEnder __instance)
        {
            if (BenchController.IsActive)
            {
                __instance.gameEnding = false;
                return false;
            }
            return true;
        }
    }

    /// <summary>
    /// Suppress BattleLog/PlayLog/TaleManager growth during active benchmarks so pawns can be discarded cleanly with zero log bloat.
    /// </summary>
    [HarmonyPatch(typeof(BattleLog), nameof(BattleLog.Add))]
    public static class Patch_BattleLog_Add
    {
        public static bool Prefix() => !BenchController.IsActive;
    }

    [HarmonyPatch(typeof(PlayLog), nameof(PlayLog.Add))]
    public static class Patch_PlayLog_Add
    {
        public static bool Prefix() => !BenchController.IsActive;
    }

    [HarmonyPatch(typeof(TaleManager), nameof(TaleManager.Add))]
    public static class Patch_TaleManager_Add
    {
        public static bool Prefix() => !BenchController.IsActive;
    }

    /// <summary>
    /// Suppress wild animal/plant spawning on unattended flattened benchmark maps.
    /// </summary>
    [HarmonyPatch(typeof(WildAnimalSpawner), nameof(WildAnimalSpawner.WildAnimalSpawnerTick))]
    public static class Patch_WildAnimalSpawner_Tick
    {
        public static bool Prefix() => !BenchController.IsUnattendedSandbox;
    }

    [HarmonyPatch(typeof(WildPlantSpawner), nameof(WildPlantSpawner.WildPlantSpawnerTick))]
    public static class Patch_WildPlantSpawner_Tick
    {
        public static bool Prefix() => !BenchController.IsUnattendedSandbox;
    }

    /// <summary>
    /// Universal random-incident gate: blocks ALL incidents bypassing Storyteller
    /// (including RavenRace's FireWatcher-triggered Raven_Incident_AerialFireRelief).
    /// </summary>
    [HarmonyPatch(typeof(IncidentWorker), nameof(IncidentWorker.TryExecute))]
    public static class Patch_IncidentWorker_TryExecute
    {
        public static bool Prefix(ref bool __result)
        {
            if (BenchController.IsActive)
            {
                __result = false;
                return false;
            }
            return true;
        }
    }

    /// <summary>
    /// Blocks direct GameCondition injection (e.g. GameCondition_RavenFireRelief, eclipse, toxic fallout).
    /// </summary>
    [HarmonyPatch(typeof(GameConditionManager), nameof(GameConditionManager.RegisterCondition))]
    public static class Patch_GameConditionManager_RegisterCondition
    {
        public static bool Prefix() => !BenchController.IsUnattendedSandbox;
    }

    /// <summary>
    /// Blocks FireWatcher observations that trigger vanilla rain-on-fire and third-party aerial fire-relief events.
    /// </summary>
    [HarmonyPatch(typeof(FireWatcher), nameof(FireWatcher.FireWatcherTick))]
    public static class Patch_FireWatcher_Tick
    {
        public static bool Prefix() => !BenchController.IsUnattendedSandbox;
    }

    /// <summary>
    /// Locks Clear weather permanently during unattended benchmarks.
    /// </summary>
    [HarmonyPatch(typeof(WeatherDecider), nameof(WeatherDecider.WeatherDeciderTick))]
    public static class Patch_WeatherDecider_Tick
    {
        public static bool Prefix() => !BenchController.IsUnattendedSandbox;
    }

    /// <summary>
    /// Pseudo-headless VFX suppression: skips pure-visual Fleck allocation/ticking without affecting combat math or shaders.
    /// </summary>
    [HarmonyPatch(typeof(FleckManager), nameof(FleckManager.CreateFleck))]
    public static class Patch_FleckManager_CreateFleck
    {
        public static bool Prefix() => !BenchController.IsVisualSuppressionActive;
    }

    /// <summary>
    /// Exclude Ideology weapon/apparel/meme bias during benchmarks so randomized faction Ideos
    /// (e.g. Noble RangedLight giving 100x pistol/SMG weight) cannot skew test compositions.
    /// </summary>
    [HarmonyPatch(typeof(PawnGenerator), nameof(PawnGenerator.GeneratePawn), new Type[] { typeof(PawnGenerationRequest) })]
    public static class Patch_PawnGenerator_GeneratePawn_NoIdeo
    {
        public static void Prefix(ref PawnGenerationRequest request)
        {
            if (BenchController.IsIdeologySuppressed)
            {
                request.FixedIdeo = null;
                request.ForceNoIdeo = true;
                request.ForceNoIdeoGear = true;
            }
        }
    }

    [HarmonyPatch(typeof(Pawn_IdeoTracker), nameof(Pawn_IdeoTracker.SetIdeo))]
    public static class Patch_Pawn_IdeoTracker_SetIdeo_NoIdeo
    {
        public static void Prefix(ref Ideo ideo)
        {
            if (BenchController.IsIdeologySuppressed && ideo != null)
            {
                ideo = null;
            }
        }
    }

    [HarmonyPatch(typeof(PawnWeaponGenerator), "GetWeaponCommonalityFromIdeo")]
    public static class Patch_PawnWeaponGenerator_GetWeaponCommonalityFromIdeo
    {
        public static bool Prefix(ref float __result)
        {
            if (BenchController.IsIdeologySuppressed)
            {
                __result = 1f;
                return false;
            }
            return true;
        }
    }

    [HarmonyPatch(typeof(Ideo), nameof(Ideo.GetDispositionForWeapon))]
    public static class Patch_Ideo_GetDispositionForWeapon
    {
        public static bool Prefix(ref IdeoWeaponDisposition __result)
        {
            if (BenchController.IsIdeologySuppressed)
            {
                __result = IdeoWeaponDisposition.None;
                return false;
            }
            return true;
        }
    }

    /// <summary>
    /// Audio mute guard: prevents PrefsData.Apply() or scene transitions from unmuting
    /// while RimBench is running in silent test mode, without altering saved Prefs.xml.
    /// </summary>
    [HarmonyPatch(typeof(AudioListener), nameof(AudioListener.volume), MethodType.Setter)]
    public static class Patch_AudioListener_SetVolume
    {
        public static void Prefix(ref float value)
        {
            if (BenchAudioMuter.IsMuted)
            {
                value = 0f;
            }
        }
    }

    /// <summary>
    /// Isolates per-tick RNG stream during Fidelity Check so Unity render Update() frames
    /// between 1x ticks cannot consume Verse.Rand and cause false-positive RNG drift vs FastStepper.
    /// </summary>
    [HarmonyPatch(typeof(TickManager), nameof(TickManager.DoSingleTick))]
    public static class Patch_TickManager_DoSingleTick_RngIsolation
    {
        public static void Prefix(out bool __state)
        {
            __state = false;
            if (BenchController.IsDeterministicTickRngActive)
            {
                int tickSeed = BenchController.NextDeterministicTickSeed();
                Rand.PushState(tickSeed);
                __state = true;
            }
        }

        public static void Postfix(bool __state)
        {
            if (__state)
            {
                Rand.PopState();
            }
        }
    }
}
