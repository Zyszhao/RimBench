namespace RimBench.Scenarios
{
    /// <summary>
    /// Uniform state-machine contract for all Range, Killbox, Fidelity, and Arena trials.
    /// </summary>
    public interface IBenchTrial
    {
        string TrialId { get; }
        string DisplayName { get; }
        bool IsFinished { get; }
        int ElapsedTicks { get; }
        void Setup();
        void OnTick();
        void FinalizeAndRecord();
    }
}
