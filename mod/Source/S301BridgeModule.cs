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
    // Eğitimde ekran bu aralıkla çizilir, arada olabildiğince kare işlenir. S301_DRAW_MS ile değişir, izlerken küçüktür
    private int drawEveryMs = 100;

    private static readonly GameTime Frame = new(TimeSpan.Zero, TimeSpan.FromTicks(166667)); // 1/60 sn

    private Bridge bridge;
    private Runner runner;

    public override void Load() {
        string text = Environment.GetEnvironmentVariable("S301_PORT");
        int port = int.TryParse(text, NumberStyles.None, CultureInfo.InvariantCulture, out int p) ? p : DefaultPort;
        text = Environment.GetEnvironmentVariable("S301_DRAW_MS");
        if (int.TryParse(text, NumberStyles.None, CultureInfo.InvariantCulture, out int ms) && ms > 0) drawEveryMs = ms;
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
            self.IsFixedTimeStep = true;
            orig(self, time);
            return;
        }
        // Kapalı değilse FNA her çizimden sonra 1/60 saniyenin dolmasını bekler ve
        // Python'un sıradaki komutu o kadar gecikir
        self.IsFixedTimeStep = false;
        Stopwatch watch = Stopwatch.StartNew();
        while (bridge.Connected) {
            int left = drawEveryMs - (int) watch.ElapsedMilliseconds;
            if (left <= 0 || !runner.BeforeFrame(left)) return; // komut gelene kadar oyun olduğu yerde bekler
            orig(self, Frame);
            runner.AfterFrame();
        }
    }

    private void OnInput(On.Monocle.MInput.orig_UpdateVirtualInputs orig) {
        if (bridge.Connected) runner.ApplyInput();
        orig();
    }
}
