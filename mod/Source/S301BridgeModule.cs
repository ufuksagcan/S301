using System;
using System.Diagnostics;
using System.Globalization;
using Microsoft.Xna.Framework;
using Monocle;

namespace Celeste.Mod.S301Bridge;

/// <summary>
/// Python bağlıyken oyunu kare kare ilerletir. Bağlantı yokken oyuna karışmaz.
/// </summary>
public class S301BridgeModule : EverestModule {
    private const int DefaultPort = 33010;
    private const int DrawEveryMs = 30; // eğitimde ekran bu aralıkla çizilir, arada olabildiğince kare işlenir
    private const int WaitMs = 5;

    private static readonly GameTime Frame = new(TimeSpan.Zero, TimeSpan.FromTicks(166667)); // 1/60 sn

    private Bridge bridge;
    private Runner runner;

    public override void Load() {
        string text = Environment.GetEnvironmentVariable("S301_PORT");
        int port = int.TryParse(text, NumberStyles.None, CultureInfo.InvariantCulture, out int p) ? p : DefaultPort;
        bridge = new Bridge(port);
        runner = new Runner(bridge);
        On.Monocle.Engine.Update += OnUpdate;
        On.Monocle.MInput.UpdateVirtualInputs += OnInput;
        Logger.Log(LogLevel.Info, "S301Bridge", $"127.0.0.1:{port} dinleniyor");
    }

    public override void Unload() {
        On.Monocle.Engine.Update -= OnUpdate;
        On.Monocle.MInput.UpdateVirtualInputs -= OnInput;
        bridge?.Dispose();
    }

    private void OnUpdate(On.Monocle.Engine.orig_Update orig, Engine self, GameTime time) {
        if (!bridge.Connected) {
            runner.Stop();
            orig(self, time);
            return;
        }
        Stopwatch watch = Stopwatch.StartNew();
        do {
            if (!runner.BeforeFrame(WaitMs)) return; // komut yok, oyun olduğu yerde bekler
            orig(self, Frame);
            runner.AfterFrame();
        } while (bridge.Connected && watch.ElapsedMilliseconds < DrawEveryMs);
        self.ResetElapsedTime(); // oyun geciken kareleri çizmeden telafi etmeye çalışmasın
    }

    private void OnInput(On.Monocle.MInput.orig_UpdateVirtualInputs orig) {
        if (bridge.Connected) runner.ApplyInput();
        orig();
    }
}
