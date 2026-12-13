using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using UnityEngine;
using Verse;

namespace RimBench.Core
{
    /// <summary>
    /// Persistent GameComponent that:
    /// 1. Detects unattended CLI launch (-rimbench-job="path/to/job.json") once the map loads.
    /// 2. Polls RimBench/inbox/*.json every ~1s for interactive hot-dropped jobs.
    /// 3. Drives BenchController.UpdateFrame() and BenchController.OnGameTick().
    /// </summary>
    public class BenchGameComponent : GameComponent
    {
        private bool cliChecked;
        private float nextInboxPollTime;

        public BenchGameComponent(Game game)
        {
        }

        public override void GameComponentUpdate()
        {
            base.GameComponentUpdate();
            BenchAudioMuter.EnforceIfMuted();

            if (Current.ProgramState != ProgramState.Playing || Find.CurrentMap == null)
            {
                return;
            }

            if (!cliChecked)
            {
                cliChecked = true;
                TryStartCliJob();
            }

            if (BenchController.IsActive)
            {
                BenchController.UpdateFrame();
                return;
            }

            // Poll inbox every 1.0 real second for hot-dropped Agent jobs
            if (Time.realtimeSinceStartup >= nextInboxPollTime)
            {
                nextInboxPollTime = Time.realtimeSinceStartup + 1.0f;
                TryPickInboxJob();
            }
        }

        public override void GameComponentTick()
        {
            base.GameComponentTick();
            if (BenchController.IsActive)
            {
                BenchController.OnGameTick();
            }
        }

        private void TryStartCliJob()
        {
            if (GenCommandLine.TryGetCommandLineArg("rimbench-job", out string jobPath) && !string.IsNullOrWhiteSpace(jobPath))
            {
                jobPath = jobPath.Trim().Trim('"');
                if (File.Exists(jobPath))
                {
                    Log.Message($"[RimBench] CLI job detected: {jobPath}");
                    LoadAndRunJobFile(jobPath, deleteAfterLoad: false);
                }
                else
                {
                    Log.Error($"[RimBench] CLI job file not found: {jobPath}");
                }
            }
        }

        private void TryPickInboxJob()
        {
            try
            {
                string inbox = RimBenchPaths.InboxDir;
                string first = Directory.GetFiles(inbox, "*.json").OrderBy(f => f).FirstOrDefault();
                if (!string.IsNullOrEmpty(first))
                {
                    Log.Message($"[RimBench] Inbox job picked up: {first}");
                    LoadAndRunJobFile(first, deleteAfterLoad: true);
                }
            }
            catch (Exception ex)
            {
                Log.Warning("[RimBench] Inbox poll error: " + ex.Message);
            }
        }

        private void LoadAndRunJobFile(string path, bool deleteAfterLoad)
        {
            try
            {
                string json = File.ReadAllText(path);
                BenchJobSpec spec = JsonSerializer.Deserialize<BenchJobSpec>(json, RimBenchPaths.JsonOptions);
                if (deleteAfterLoad)
                {
                    string processed = path + ".processing";
                    if (File.Exists(processed)) File.Delete(processed);
                    File.Move(path, processed);
                    File.Delete(processed);
                }
                BenchController.StartJob(spec, Find.CurrentMap);
            }
            catch (Exception ex)
            {
                Log.Error($"[RimBench] Failed to parse job JSON ({path}): {ex}");
                RimBenchPaths.WriteStatus("error", Path.GetFileNameWithoutExtension(path), "ParseError", 0, 0, ex.Message);
            }
        }
    }
}
