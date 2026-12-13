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
