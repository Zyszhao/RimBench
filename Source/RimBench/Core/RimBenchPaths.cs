using System;
using System.IO;
using System.Text;
using System.Text.Json;
using Verse;

namespace RimBench.Core
{
    public static class RimBenchPaths
    {
        public static readonly JsonSerializerOptions JsonOptions = new JsonSerializerOptions
        {
            WriteIndented = true,
            PropertyNameCaseInsensitive = true
        };

        public static string RootDir
        {
            get
            {
                string dir = Path.Combine(GenFilePaths.SaveDataFolderPath, "RimBench");
                Directory.CreateDirectory(dir);
                return dir;
            }
        }

        public static string InboxDir
        {
            get
            {
                string dir = Path.Combine(RootDir, "inbox");
                Directory.CreateDirectory(dir);
                return dir;
            }
        }

        public static string OutboxDir
        {
            get
            {
                string dir = Path.Combine(RootDir, "outbox");
                Directory.CreateDirectory(dir);
                return dir;
            }
        }

        public static string StatusFilePath => Path.Combine(RootDir, "status.json");

        public static string GetJobOutboxDir(string jobId)
        {
            string safe = SanitizeName(string.IsNullOrWhiteSpace(jobId) ? "job_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") : jobId);
            string dir = Path.Combine(OutboxDir, safe);
            Directory.CreateDirectory(dir);
            return dir;
        }

        public static string SanitizeName(string raw)
        {
            StringBuilder sb = new StringBuilder(raw.Length);
            foreach (char c in raw)
            {
                if (char.IsLetterOrDigit(c) || c == '_' || c == '-' || c == '.')
                {
                    sb.Append(c);
                }
                else
                {
                    sb.Append('_');
                }
            }
            return sb.ToString();
        }

        public static void WriteJsonAtomic<T>(string path, T payload)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            string tmp = path + ".tmp";
            string json = JsonSerializer.Serialize(payload, JsonOptions);
            File.WriteAllText(tmp, json, new UTF8Encoding(false));
            if (File.Exists(path))
            {
                File.Delete(path);
            }
            File.Move(tmp, path);
        }

        public static void WriteStatus(string state, string jobId, string phase, int completedSteps, int totalSteps, string detail = "")
        {
            try
            {
                var status = new BenchStatusSnapshot
                {
                    State = state,
                    JobId = jobId ?? "",
                    Phase = phase ?? "",
                    CompletedSteps = completedSteps,
                    TotalSteps = totalSteps,
                    Detail = detail ?? "",
                    UpdatedUtc = DateTime.UtcNow.ToString("o")
                };
                WriteJsonAtomic(StatusFilePath, status);
            }
            catch (Exception ex)
            {
                Log.Warning("[RimBench] Failed to write status.json: " + ex.Message);
            }
        }
    }

    public class BenchStatusSnapshot
    {
        public string State { get; set; }
        public string JobId { get; set; }
        public string Phase { get; set; }
        public int CompletedSteps { get; set; }
        public int TotalSteps { get; set; }
        public string Detail { get; set; }
        public string UpdatedUtc { get; set; }
    }
}
