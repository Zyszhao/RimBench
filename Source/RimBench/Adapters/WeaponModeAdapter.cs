using System;
using System.Collections.Generic;
using System.Reflection;
using Verse;

namespace RimBench.Adapters
{
    public class WeaponModeVariant
    {
        public string ModeKey { get; set; } = "Normal";
        public string Description { get; set; } = "";
        public Action<ThingWithComps, Pawn> ApplyMode { get; set; }
    }

    /// <summary>
    /// Reflection-based universal multi-mode adapter.
    /// Automatically detects mod-specific active/charge/switch comps (e.g. Rukaya Active Matter,
    /// AncotLibrary weapon charge/verb switch, Axolotl Qi, etc.) without hard-depending on any mod DLL.
    /// </summary>
    public static class WeaponModeAdapter
    {
        public static List<WeaponModeVariant> GetVariants(ThingDef weaponDef, bool includeActiveModes)
        {
            var list = new List<WeaponModeVariant>
            {
                new WeaponModeVariant
                {
                    ModeKey = "Normal",
                    Description = "Default firing mode",
                    ApplyMode = (w, p) => DisableSpecialModes(w)
                }
            };

            if (!includeActiveModes || weaponDef?.comps == null)
            {
                return list;
            }

            foreach (CompProperties cp in weaponDef.comps)
            {
                if (cp == null) continue;
                string fullName = cp.GetType().FullName ?? "";

                // 1. Rukaya Active Matter Weapon
                if (fullName.Contains("CompProperties_RukayaActiveMatterWeapon"))
                {
                    list.Add(new WeaponModeVariant
                    {
                        ModeKey = "ActiveMatter",
                        Description = "Rukaya Active Matter Mode (full load + extra containers)",
                        ApplyMode = (w, p) => EnableRukayaActiveMatter(w, p)
                    });
                }
                // 2. AncotLibrary Verb Switch (Milira / Kiiro etc.)
                else if (fullName.Contains("CompProperties_RangeWeaponVerbSwitch"))
                {
                    list.Add(new WeaponModeVariant
                    {
                        ModeKey = "AltVerbSwitch",
                        Description = "AncotLibrary alternate verb mode",
                        ApplyMode = (w, p) => ToggleAncotVerbSwitch(w)
                    });
                }
                // 3. Generic Reloadable / Charge comp top-up helper
            }

            return list;
        }

        private static void DisableSpecialModes(ThingWithComps weapon)
        {
            if (weapon?.AllComps == null) return;
            foreach (ThingComp comp in weapon.AllComps)
            {
                if (comp == null) continue;
                string tn = comp.GetType().FullName ?? "";
                if (tn.Contains("CompRukayaActiveMatterWeapon"))
                {
                    MethodInfo setMode = comp.GetType().GetMethod("SetActiveMode", BindingFlags.Instance | BindingFlags.Public);
                    setMode?.Invoke(comp, new object[] { false, false });
                }
            }
        }

        private static void EnableRukayaActiveMatter(ThingWithComps weapon, Pawn holder)
        {
            if (weapon?.AllComps == null) return;
            foreach (ThingComp comp in weapon.AllComps)
            {
                if (comp == null) continue;
                string tn = comp.GetType().FullName ?? "";
                if (!tn.Contains("CompRukayaActiveMatterWeapon")) continue;

                Type t = comp.GetType();
                // Fill currentUnits to MaxCapacity so trials start fully loaded
                PropertyInfo maxCapProp = t.GetProperty("MaxCapacity", BindingFlags.Instance | BindingFlags.Public);
                int maxCap = maxCapProp != null ? (int)maxCapProp.GetValue(comp) : 60;
                FieldInfo curField = t.GetField("currentUnits", BindingFlags.Instance | BindingFlags.NonPublic);
                curField?.SetValue(comp, maxCap);

                // Give holder extra active matter containers in inventory for sustained reload
                object propsObj = t.GetProperty("Props", BindingFlags.Instance | BindingFlags.Public)?.GetValue(comp);
                ThingDef containerDef = propsObj?.GetType().GetField("activeMatterThingDef")?.GetValue(propsObj) as ThingDef;
                if (containerDef != null && holder?.inventory?.innerContainer != null)
                {
                    Thing ammo = ThingMaker.MakeThing(containerDef);
                    ammo.stackCount = Math.Min(containerDef.stackLimit, 30);
                    holder.inventory.innerContainer.TryAdd(ammo);
                }

                MethodInfo setMode = t.GetMethod("SetActiveMode", BindingFlags.Instance | BindingFlags.Public);
                setMode?.Invoke(comp, new object[] { true, false });
            }
        }

        private static void ToggleAncotVerbSwitch(ThingWithComps weapon)
        {
            if (weapon?.AllComps == null) return;
            foreach (ThingComp comp in weapon.AllComps)
            {
                if (comp == null) continue;
                string tn = comp.GetType().FullName ?? "";
                if (!tn.Contains("CompRangeWeaponVerbSwitch")) continue;

                // Try common toggle methods or boolean flags via reflection
                MethodInfo m = comp.GetType().GetMethod("SwitchVerb", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic)
                    ?? comp.GetType().GetMethod("ToggleMode", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (m != null && m.GetParameters().Length == 0)
                {
                    m.Invoke(comp, null);
                }
            }
        }

        public static void TopUpAmmoIfNeeded(ThingWithComps weapon, Pawn holder)
        {
            if (weapon?.AllComps == null) return;
            foreach (ThingComp comp in weapon.AllComps)
            {
                if (comp == null) continue;
                string tn = comp.GetType().FullName ?? "";
                if (tn.Contains("CompRukayaActiveMatterWeapon"))
                {
                    // Keep testing active mode without interrupting burst mid-benchmark if needed
                    Type t = comp.GetType();
                    bool active = (bool)(t.GetProperty("ActiveMode")?.GetValue(comp) ?? false);
                    if (!active) continue;
                    int cur = (int)(t.GetProperty("CurrentUnits")?.GetValue(comp) ?? 0);
                    int cost = (int)(t.GetProperty("ActiveCostPerUse")?.GetValue(comp) ?? 1);
                    if (cur < cost)
                    {
                        // Reload from inventory if available
                        MethodInfo reload = t.GetMethod("ReloadFromInventory", BindingFlags.Instance | BindingFlags.Public);
                        reload?.Invoke(comp, new object[] { holder });
                    }
                }
            }
        }
    }
}
