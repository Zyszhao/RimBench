using UnityEngine;
using Verse;

namespace RimBench.Core
{
    /// <summary>
    /// Early mod entry point: activates session mute as early as mod construction
    /// when launched via unattended CLI (-rimbench-job / -rimbench-mute), before main menu music starts.
    /// </summary>
    public class RimBenchMod : Mod
    {
        public RimBenchMod(ModContentPack content) : base(content)
        {
            if (GenCommandLine.TryGetCommandLineArg("rimbench-job", out _) ||
                GenCommandLine.CommandLineArgPassed("rimbench-mute"))
            {
                BenchAudioMuter.EnableCliMute();
            }
        }
    }

    /// <summary>
    /// Silences all RimWorld audio during benchmark runs via UnityEngine.AudioListener.volume = 0f
    /// without ever modifying Prefs.VolumeMaster or Prefs.xml on disk.
    /// </summary>
    public static class BenchAudioMuter
    {
        private static bool cliMuted;
        private static int jobMuteDepth;
        private static bool restoring;

        public static bool IsMuted => !restoring && (cliMuted || jobMuteDepth > 0);

        public static void EnableCliMute()
        {
            cliMuted = true;
            ApplyVolumeRaw(0f);
        }

        public static void PushJobMute()
        {
            jobMuteDepth++;
            ApplyVolumeRaw(0f);
        }

        public static void PopJobMute()
        {
            if (jobMuteDepth > 0)
            {
                jobMuteDepth--;
            }

            if (!cliMuted && jobMuteDepth == 0)
            {
                RestorePrefsVolume();
            }
        }

        public static void EnforceIfMuted()
        {
            if (IsMuted && AudioListener.volume > 0f)
            {
                ApplyVolumeRaw(0f);
            }
        }

        private static void ApplyVolumeRaw(float vol)
        {
            try
            {
                AudioListener.volume = vol;
            }
            catch
            {
                // Audio backend may not be initialized yet during early Mod ctor;
                // Harmony setter guard + EnforceIfMuted will keep it at 0 once ready.
            }
        }

        private static void RestorePrefsVolume()
        {
            restoring = true;
            try
            {
                AudioListener.volume = Prefs.VolumeMaster;
            }
            catch
            {
            }
            finally
            {
                restoring = false;
            }
        }
    }
}
