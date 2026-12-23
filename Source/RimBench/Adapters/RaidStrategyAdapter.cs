using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using RimWorld;
using UnityEngine;
using Verse;

namespace RimBench.Adapters
{
    /// <summary>
    /// Reflection-only adapter for third-party custom RaidStrategyWorkers (zero compile-time mod DLL dependency).
    /// Supports Rukaya Aviation's air-support point budgeting, squadron scheduling, and post-trial queue cleanup.
    /// </summary>
    public static class RaidStrategyAdapter
    {
        private const string AirSupportWorkerTypeName = "RukayaAviation.RaidStrategyWorker_AirSupport";
        private const string AirSupportPlannerTypeName = "RukayaAviation.AirSupportRaidPlanner";
        private const string AirRaidsTypeName = "RukayaAviation.AirRaids";
        private const string AirportMapTypeName = "RukayaAviation.AirportMap";

        public static bool TryPlanAirSupportBudget(
            RaidStrategyDef strategy,
            Faction faction,
            int totalPoints,
            out int groundPoints,
            out float airCost,
            out object airPlan,
            out string summary)
        {
            groundPoints = totalPoints;
            airCost = 0f;
            airPlan = null;
            summary = "";

            if (strategy?.Worker == null || faction == null || totalPoints <= 0)
                return false;

            Type workerType = strategy.Worker.GetType();
            if (!string.Equals(workerType.FullName, AirSupportWorkerTypeName, StringComparison.Ordinal))
                return false;

            try
            {
                Assembly asm = workerType.Assembly;
                Type plannerType = asm.GetType(AirSupportPlannerTypeName);
                if (plannerType == null)
                    return false;

                MethodInfo getMinGround = plannerType.GetMethod(
                    "GetMinGroundPoints",
                    BindingFlags.Public | BindingFlags.Static,
                    null,
                    new[] { typeof(RaidStrategyDef), typeof(Faction), typeof(PawnGroupKindDef) },
                    null);
                MethodInfo planForRaid = plannerType.GetMethod(
                    "PlanForRaid",
                    BindingFlags.Public | BindingFlags.Static,
                    null,
                    new[] { typeof(float), typeof(float) },
                    null);

                if (getMinGround == null || planForRaid == null)
                    return false;

                float minGround = Convert.ToSingle(getMinGround.Invoke(null, new object[] { strategy, faction, PawnGroupKindDefOf.Combat }));
                object planObj = planForRaid.Invoke(null, new object[] { (float)totalPoints, minGround });
                if (planObj == null)
                    return false;

                Type planType = planObj.GetType();
                bool hasAircraft = planType.GetProperty("HasAircraft", BindingFlags.Public | BindingFlags.Instance) is PropertyInfo hasProp
                    && Convert.ToBoolean(hasProp.GetValue(planObj));
                if (!hasAircraft)
                    return false;

                if (planType.GetField("TotalPointsCost", BindingFlags.Public | BindingFlags.Instance) is FieldInfo costField)
                {
                    airCost = Convert.ToSingle(costField.GetValue(planObj));
                }

                groundPoints = Math.Max(100, Mathf.RoundToInt(Mathf.Max(minGround, totalPoints - airCost)));
                airPlan = planObj;

                var parts = new List<string>();
                if (planType.GetField("Aircraft", BindingFlags.Public | BindingFlags.Instance)?.GetValue(planObj) is IEnumerable list)
                {
                    foreach (object entry in list)
                    {
                        if (entry == null) continue;
                        Type et = entry.GetType();
                        bool heavy = Convert.ToBoolean(et.GetField("Heavy")?.GetValue(entry) ?? false);
                        string loadout = et.GetField("LoadoutKind")?.GetValue(entry)?.ToString() ?? "Auto";
                        float pCost = Convert.ToSingle(et.GetField("PointsCost")?.GetValue(entry) ?? 0f);
                        parts.Add($"{(heavy ? "Mig31" : "Yak141")}[{loadout}:{pCost:0}]");
                    }
                }
                summary = $"{parts.Count} aircraft ({string.Join(", ", parts)}) totalAirCost={airCost:0}";
                return true;
            }
            catch (Exception ex)
            {
                Log.Warning($"[RimBench] RaidStrategyAdapter.TryPlanAirSupportBudget failed for '{strategy.defName}': {ex.Message}");
                groundPoints = totalPoints;
                airCost = 0f;
                airPlan = null;
                summary = "";
                return false;
            }
        }

        public static bool TryDispatchAirSupport(Map map, Faction faction, RaidStrategyDef strategy, object airPlan)
        {
            if (map == null || faction == null || strategy?.Worker == null || airPlan == null)
                return false;

            try
            {
                Assembly asm = strategy.Worker.GetType().Assembly;
                Type airRaidsType = asm.GetType(AirRaidsTypeName);
                if (airRaidsType == null)
                    return false;

                MethodInfo scheduleMethod = airRaidsType.GetMethod(
                    "ScheduleSupportSquadron",
                    BindingFlags.Public | BindingFlags.Static,
                    null,
                    new[] { typeof(Map), typeof(Faction), airPlan.GetType() },
                    null);
                if (scheduleMethod == null)
                    return false;

                scheduleMethod.Invoke(null, new object[] { map, faction, airPlan });
                return true;
            }
            catch (Exception ex)
            {
                Log.Warning($"[RimBench] RaidStrategyAdapter.TryDispatchAirSupport failed for '{strategy.defName}': {ex.Message}");
                return false;
            }
        }

        public static void ClearPendingAirSupport(Map map)
        {
            if (map?.components == null)
                return;

            for (int i = 0; i < map.components.Count; i++)
            {
                MapComponent comp = map.components[i];
                if (comp == null) continue;
                Type t = comp.GetType();
                if (!string.Equals(t.FullName, AirportMapTypeName, StringComparison.Ordinal))
                    continue;

                try
                {
                    const BindingFlags flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
                    if (t.GetField("pendingRaids", flags)?.GetValue(comp) is IList pending)
                    {
                        pending.Clear();
                    }
                    if (t.GetField("pressureShots", flags)?.GetValue(comp) is IList shots)
                    {
                        shots.Clear();
                    }
                }
                catch (Exception ex)
                {
                    Log.Warning($"[RimBench] RaidStrategyAdapter.ClearPendingAirSupport failed: {ex.Message}");
                }
            }
        }
    }
}
