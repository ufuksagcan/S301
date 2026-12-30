using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Reflection;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using Monocle;
using MonoMod.Utils;

namespace Celeste.Mod.S301Bridge;

/// <summary>Python'dan gelen komutları oyunda uygular ve sonucu geri yazar.</summary>
public sealed class Runner {
    private const int Left = 1, Right = 2, Up = 4, Down = 8, Jump = 16, Dash = 32, Grab = 64;
    private const int Tile = 8;
    private const float Near = 160f;
    private static readonly HashSet<string> Endings = new() { "end_city", "end_oldsite_dream", "end_oldsite_awake", "ch7_summit" }; // girince bölüm biter ya da başka odada sürer
    private const int ResetLimitMs = 60_000; // oda bu sürede hazır olmazsa hata
    private const int ReloadLimit = 600; // hızlı açılış bu kadar karede bitmezse bölüm baştan yüklenir
    private const int ControlLimit = 600; // oda geçişi ve ara sahnede beklenecek en uzun süre

    private static readonly FieldInfo DepthCounts = typeof(Scene).GetField("actualDepthLookup", BindingFlags.Instance | BindingFlags.NonPublic);

    private enum Phase { Idle, Resetting, Stepping }

    private readonly Bridge bridge;
    private Phase phase;
    private int bits, left, done, waited;
    private AreaKey area;
    private string room;
    private Vector2? start;
    private Vector2 startSpeed;
    private bool dream;
    private string[] passed = Array.Empty<string>();
    private bool reloading;
    private KeyboardState keys;
    private readonly Stopwatch resetTime = new();
    private readonly Dictionary<Entity, Vector2> before = new(); // hareket edebilen nesnelerin son kareden önceki yeri

    public Runner(Bridge bridge) => this.bridge = bridge;

    public void Stop() {
        phase = Phase.Idle;
        bits = 0;
        keys = default;
    }

    /// <summary>Kare işlenecekse true döner. Komut yoksa kısa süre bekler ve false döner.</summary>
    public bool BeforeFrame(int waitMs) {
        while (phase == Phase.Idle) {
            if (!bridge.TryRead(out string line, waitMs)) return false;
            try {
                Handle(line);
            } catch (Exception e) when (e is FormatException or OverflowException or IndexOutOfRangeException or InvalidOperationException) {
                Fail(e.Message);
            }
        }
        RememberPlaces();
        return true;
    }

    private void RememberPlaces() {
        before.Clear();
        if (Engine.Scene is not Level level) return;
        foreach (Entity e in level.Tracker.GetEntities<Solid>()) {
            if (e is not SolidTiles) before[e] = e.Position;
        }
        foreach (Entity e in level.Tracker.GetEntities<JumpThru>()) before[e] = e.Position;
        foreach (Component c in level.Tracker.GetComponents<PlayerCollider>()) before[c.Entity] = c.Entity.Position;
        foreach (Component c in level.Tracker.GetComponents<Holdable>()) before[c.Entity] = c.Entity.Position;
    }

    public void AfterFrame() {
        if (phase != Phase.Idle) SkipCutscene();
        if (phase == Phase.Resetting) AfterResetFrame();
        else if (phase == Phase.Stepping) AfterStepFrame();
    }

    /// <summary>
    /// Oyuncunun beklediği konuşma ve sahneleri, oyunun kendi "sahneyi geç" yoluyla geçer.
    /// Bölümü bitiren sahne geçilmez, deneme zaten bitmiştir.
    /// </summary>
    private static void SkipCutscene() {
        if (Engine.Scene is Level { InCutscene: true, SkippingCutscene: false, Completed: false, Transitioning: false } level
            && level.Tracker.GetEntity<Player>() is { Dead: false, InControl: false }) level.SkipCutscene();
    }

    /// <summary>Seçilen tuşları, oyuncunun ayarlarındaki klavye karşılıklarıyla basılı gösterir.</summary>
    public void ApplyInput() {
        List<Keys> held = new();
        void Hold(int bit, Binding binding) {
            if ((bits & bit) != 0 && binding.Keyboard.Count > 0) held.Add(binding.Keyboard[0]);
        }
        Settings s = Settings.Instance;
        Hold(Left, s.Left);
        Hold(Right, s.Right);
        Hold(Up, s.Up);
        Hold(Down, s.Down);
        Hold(Jump, s.Jump);
        Hold(Dash, s.Dash);
        Hold(Dash, s.Talk); // oyunun ilk ayarında ikisi aynı tuştur
        Hold(Grab, s.Grab);
        MInput.Keyboard.PreviousState = keys;
        keys = new KeyboardState(held.ToArray());
        MInput.Keyboard.CurrentState = keys;
    }

    private void Handle(string line) {
        string[] a = line.Split(' ');
        switch (a[0]) {
            case "RESET":
                dream = a[8] == "1";
                passed = a[9] == "-" ? Array.Empty<string>() : a[9].Split(',');
                Reset(new AreaKey(Int(a[1]), (AreaMode) Int(a[2])), a[3], a[4] == "-" ? null : new Vector2(Float(a[4]), Float(a[5])),
                    new Vector2(Float(a[6]), Float(a[7])));
                break;
            case "STEP":
                if (Engine.Scene is not Level) throw new InvalidOperationException("önce RESET gerekli");
                bits = Int(a[1]);
                left = Int(a[2]);
                done = waited = 0;
                phase = Phase.Stepping;
                break;
            case "ROOM":
                if (Engine.Scene is not Level level) throw new InvalidOperationException("önce RESET gerekli");
                bridge.Send(RoomMessage(level));
                break;
            default:
                throw new FormatException("bilinmeyen komut: " + a[0]);
        }
    }

    private void Reset(AreaKey key, string name, Vector2? pos, Vector2 speed) {
        MapData map = AreaData.Get(key)?.Mode[(int) key.Mode]?.MapData;
        LevelData data = map?.Get(name) ?? throw new InvalidOperationException("oda yok: " + name);
        area = key;
        room = name;
        start = pos;
        startSpeed = speed;
        bits = done = waited = 0;
        phase = Phase.Resetting;
        resetTime.Restart();

        // Oyuncunun kaydına yazılmasın diye oyunun ayrı "debug" kaydı kullanılır
        if (SaveData.Instance is not { DebugMode: true }) SaveData.InitializeDebugMode(loadExisting: false);

        // Bazı tehlikelerin düzeni rastgele başlar. Aynı yerden başlayan deneme hep aynı düzeni görsün, başlangıç
        // kayınca düzen de değişsin
        float px = pos?.X ?? 0f, py = pos?.Y ?? 0f;
        int seed = name.Aggregate(17, (sum, letter) => unchecked(sum * 31 + letter));
        Calc.Random = new Random(unchecked((seed * 31 + (int) (px * 8f)) * 31 + (int) (py * 8f)));

        reloading = Engine.Scene is Level level && level.Session.Area == key;
        // Oyuncu geçiş başlarken öldüyse yarım kalan geçiş, olmayan oyuncuyu arayıp oyunu çökertir
        if (Engine.Scene is Level { Transitioning: true } moving) new DynamicData(typeof(Level), moving).Set("transition", null);
        Session session = NewSession(data);
        if (reloading) Reload((Level) Engine.Scene, session);
        else Engine.Scene = new LevelLoader(session, session.RespawnPoint);
    }

    /// <summary>Her deneme temiz bir oturumla başlar: toplanan çilek ve açılan kapı taşınmaz.</summary>
    private Session NewSession(LevelData data) {
        Session session = new(area) {
            Level = data.Name, FirstLevel = false, StartedFromBeginning = false,
            RespawnPoint = data.Spawns.Count > 0 ? data.Spawns[0] : null,
        };
        if (dream) session.Inventory.DreamDash = true;
        foreach (string name in passed) {
            if (name[0] == '+') Remember(session, name[1..].Split(':'));
            else session.LevelFlags.Add(name);
        }
        return session;
    }

    /// <summary>
    /// Önceki odalarda yapılmış bir işi oturuma yazar: "isaret:ad" konuşma ya da düğme, "elde:oda" alınıp
    /// taşınan anahtar, "bitti:oda" kullanılmış anahtar ve açılmış kilit.
    /// </summary>
    private static void Remember(Session session, string[] deed) {
        if (deed[0] == "isaret") {
            session.SetFlag(deed[1]);
            return;
        }
        LevelData data = session.MapData.Get(deed[1]) ?? throw new InvalidOperationException("oda yok: " + deed[1]);
        foreach (EntityData e in data.Entities.Where(e => e.Name == "key" || e.Name == "lockBlock" && deed[0] == "bitti")) {
            EntityID id = new(data.Name, e.ID);
            session.DoNotLoad.Add(id);
            if (deed[0] == "elde") session.Keys.Add(id);
        }
    }

    /// <summary>
    /// Level.Reload'un yaptığını, her çağrıda zorladığı bellek temizliği olmadan yapar.
    /// Binlerce kısa denemede o temizlik zamanın büyük kısmını alıyor.
    /// </summary>
    private static void Reload(Level level, Session session) {
        level.Session = session;
        SaveData.Instance.StartSession(session);
        Glitch.Value = 0f;
#pragma warning disable CS0618 // Level.Reload da bunu sıfırlıyor
        Engine.TimeRate = 1f;
#pragma warning restore CS0618
        Engine.FreezeTimer = 0f;
        Distort.Anxiety = 0f;
        Distort.GameRate = 1f;
        level.ParticlesBG.Clear();
        level.Particles.Clear();
        level.ParticlesFG.Clear();
        TrailManager.Clear();
        // Oyuncu önce çıkar: alanlar (Trigger) onun ayrıldığını görürken hâlâ sahnede olmalı
        level.Tracker.GetEntity<Player>()?.RemoveSelf();
        level.Entities.UpdateLists();
        level.UnloadLevel();
        // Başlayan sahne yeni denemeye taşınmasın. Yukarıdaki UpdateLists de sahne başlatabilir, bu yüzden odadan
        // sonra sıfırlanır: silinmiş bir sahneyi geçmeye çalışmak oyunu çökertir
        level.Completed = level.InCutscene = level.SkippingCutscene = false;
        new DynamicData(typeof(Level), level).Set("skipCoroutine", null);
        // Sahnenin saati binlerce denemede hiç sıfırlanmazsa ondalıkları yetmez olur: bir kare toplanınca bazen iki
        // kare ilerler, bazen hiç. Badeline oyuncuyu bu saatle izler, düzenli tehlikeler de ona göre yanıp söner
        level.TimeActive = level.RawTimeActive = 0f;
        // Aynı derinlikteki nesnelerin sırası, sahneye giren her nesneyle büyüyen bir ekle belirlenir. Bir milyon
        // nesneden sonra ek 1'i geçer ve komşu derinliklerle karışır, nesneler başka sırayla işlenir
        ((IDictionary) DepthCounts.GetValue(level)).Clear();
        level.LoadLevel(Player.IntroTypes.Respawn);
        if (level.Entities.FindFirst<WindController>() is { } wind) wind.SnapWind();
        else level.Wind = Vector2.Zero;
    }

    private void AfterResetFrame() {
        waited++;
        if (resetTime.ElapsedMilliseconds > ResetLimitMs) {
            Fail($"{room} odası açılamadı. {Describe()}");
            return;
        }
        if (Engine.Scene is Level && Engine.Scene.Tracker.GetEntity<Player>() is { Dead: false } spawning
            && spawning.StateMachine.State == Player.StIntroRespawn) {
            spawning.StateMachine.State = Player.StNormal; // doğuş animasyonunu bekleme
            return;
        }
        if (waited < 2 || !InControl(out Level level, out Player player) || level.Session.Level != room) {
            if (reloading && waited > ReloadLimit) {
                Logger.Log(LogLevel.Warn, "S301Bridge", $"{room} hızlı açılamadı, bölüm baştan yükleniyor. {Describe()}");
                reloading = false;
                Session session = NewSession(AreaData.Get(area).Mode[(int) area.Mode].MapData.Get(room));
                Engine.Scene = new LevelLoader(session, session.RespawnPoint);
            }
            return;
        }
        if (start is { } pos) {
            player.Position = pos;
            player.Speed = startSpeed;
        }
        // Önceki denemenin son bastığı tuşlar oyunun belleğinde birkaç kare daha bekler
        foreach (VirtualButton button in new[] { Input.Jump, Input.Dash, Input.Grab, Input.Talk, Input.CrouchDash }) button?.ConsumeBuffer();
        phase = Phase.Idle;
        bridge.Send(RoomMessage(level));
        bridge.Send(StateMessage(level, player, false));
    }

    private void AfterStepFrame() {
        done++;
        if (Engine.Scene is not Level level) {
            // bölüm sonu ekranı da buraya düşer
            bridge.Send(StateMessage(null, null, false));
            phase = Phase.Idle;
            return;
        }
        Player player = level.Tracker.GetEntity<Player>();
        bool dead = player == null || player.Dead;
        if (!dead && !level.Completed) {
            if (!InControl(out _, out _)) {
                // Oda geçişi veya ara sahne: kontrol geri gelene kadar kararı oyuncuya sorma
                left = Math.Min(left, 1);
                if (++waited < ControlLimit) return;
            } else if (--left > 0) {
                return;
            }
        }
        phase = Phase.Idle;
        bridge.Send(StateMessage(level, player, dead));
    }

    private string Describe() {
        if (Engine.Scene is not Level level) return $"Ekran: {Engine.Scene?.GetType().Name}";
        Player p = level.Tracker.GetEntity<Player>();
        return $"Oda: {level.Session.Level}, geçiş: {level.Transitioning}, duraklatıldı: {level.Paused}, "
            + $"donuk: {level.Frozen}, konum istendi: {start}, "
            + (p == null ? "oyuncu yok" : $"oyuncu: {p.Position}, durum {p.StateMachine.State}, öldü: {p.Dead}");
    }

    private void Fail(string message) {
        phase = Phase.Idle;
        bridge.Send(new Json().Add("type", "error").Add("message", message).ToString());
    }

    private static bool InControl(out Level level, out Player player) {
        level = Engine.Scene as Level;
        player = level?.Tracker.GetEntity<Player>();
        return player is { Dead: false, InControl: true } && !level.Transitioning && !level.Paused && !level.SkippingCutscene;
    }

    private string StateMessage(Level level, Player p, bool dead) => new Json()
        .Add("type", "state")
        .Add("room", level?.Session.Level ?? "")
        .Add("x", p?.ExactPosition.X ?? 0).Add("y", p?.ExactPosition.Y ?? 0)
        .Add("vx", p?.Speed.X ?? 0).Add("vy", p?.Speed.Y ?? 0)
        .Add("stamina", p?.Stamina ?? 0)
        .Add("dashes", p?.Dashes ?? 0)
        .Add("ground", p != null && !dead && p.OnGround())
        .Add("facing", p == null ? 0 : (int) p.Facing)
        .Add("st", p?.StateMachine.State ?? 0)
        .Add("riding", !dead && p != null && Riding(level, p))
        .Add("lx", p?.LiftSpeed.X ?? 0).Add("ly", p?.LiftSpeed.Y ?? 0)
        .Add("dx", p?.DashDir.X ?? 0).Add("dy", p?.DashDir.Y ?? 0)
        .Add("maxdashes", p?.MaxDashes ?? 0)
        .Add("holding", p?.Holding != null)
        .Add("wx", level?.Wind.X ?? 0).Add("wy", level?.Wind.Y ?? 0)
        .Add("core", level?.CoreMode switch { Session.CoreModes.Hot => 1, Session.CoreModes.Cold => -1, _ => 0 })
        .Add("dream", level?.Session.Inventory.DreamDash ?? false)
        .Add("goals", level == null ? 0 : Mechanics.GoalsLeft(level))
        .Add("dead", dead)
        .Add("completed", level == null || level.Completed)
        .Add("frames", done)
        .Raw("entities", p == null ? "[]" : Entities(level, p.Position))
        .ToString();

    private string RoomMessage(Level level) {
        LevelData data = level.Session.LevelData;
        Rectangle b = data.Bounds;
        SolidTiles solids = level.SolidTiles;
        List<string> rows = new();
        for (int y = b.Top; y < b.Bottom; y += Tile) {
            char[] row = new char[(b.Width + Tile - 1) / Tile];
            for (int i = 0; i < row.Length; i++) {
                int cx = (int) Math.Floor((b.Left + i * Tile - solids.X) / Tile);
                int cy = (int) Math.Floor((y - solids.Y) / Tile);
                row[i] = solids.Grid[cx, cy] ? '1' : '0';
            }
            rows.Add(Json.Quote(new string(row)));
        }
        Rectangle around = b;
        around.Inflate(Tile, Tile);
        IEnumerable<string> neighbors = level.Session.MapData.Levels
            .Where(l => l != data && l.Bounds.Intersects(around))
            .Select(l => Bounds(new Json().Add("name", l.Name), l.Bounds).ToString());
        return Bounds(new Json().Add("type", "room").Add("name", data.Name), b)
            .Raw("tiles", Json.List(rows))
            .Raw("spawns", Json.List(data.Spawns.Select(s => $"[{Json.Number(s.X)},{Json.Number(s.Y)}]")))
            .Raw("neighbors", Json.List(neighbors))
            .Raw("entities", Entities(level, null))
            .Raw("finish", Finish(level))
            .ToString();
    }

    /// <summary>Girince bölümü bitiren alan, bu odada yoksa null.</summary>
    private static string Finish(Level level) {
        Entity end = level.Entities.FindAll<EventTrigger>().FirstOrDefault(t => Endings.Contains(t.Event));
        if (end != null) return $"[{Json.Number(end.Left)},{Json.Number(end.Top)},{Json.Number(end.Width)},{Json.Number(end.Height)}]";
        // 3. bölüm çatının ucunda, alan olmadan biter
        return level.Entities.FindFirst<ResortRoofEnding>() is { } roof
            ? $"[{Json.Number(roof.Left)},{Json.Number(roof.Top - 64f)},{Json.Number(roof.Width)},64]" : "null";
    }

    private static Json Bounds(Json json, Rectangle r) =>
        json.Add("x", r.X).Add("y", r.Y).Add("w", r.Width).Add("h", r.Height);

    /// <summary>Nesnelerin [tür, x, y, en, boy, yatay hız, dikey hız, değer] listesi. `near` verilirse yalnızca yakındakiler.</summary>
    private string Entities(Level level, Vector2? near) {
        List<string> list = new();
        void Add(Entity e, int kind, Collider c, float value) {
            if (c == null) return;
            float x = e.X + c.Left, y = e.Y + c.Top;
            if (near is { } n && (x > n.X + Near || x + c.Width < n.X - Near || y > n.Y + Near || y + c.Height < n.Y - Near)) return;
            Vector2 speed = before.TryGetValue(e, out Vector2 old) ? (e.Position - old) * 60f : Vector2.Zero;
            list.Add("[" + string.Join(",", new[] { kind, x, y, c.Width, c.Height, speed.X, speed.Y, value }.Select(v => Json.Number(v))) + "]");
        }
        foreach (Entity e in level.Tracker.GetEntities<Solid>()) {
            if (e is not SolidTiles && e.Collidable) Add(e, Mechanics.Solid, e.Collider, 1f);
        }
        foreach (Entity e in level.Tracker.GetEntities<JumpThru>()) {
            if (e.Collidable) Add(e, Mechanics.OneWay, e.Collider, 1f);
        }
        foreach (PlayerCollider c in level.Tracker.GetComponents<PlayerCollider>().Cast<PlayerCollider>()) {
            if (c.Entity.Collidable) Mechanics.Touch(c, (kind, area, value) => Add(c.Entity, kind, area, value));
        }
        foreach (Entity e in level.Entities) {
            if (e.Collidable) Mechanics.Describe(e, level, (kind, area, value) => Add(e, kind, area, value));
        }
        return Json.List(list);
    }

    private static bool Riding(Level level, Player p) =>
        level.Tracker.GetEntities<Solid>().Any(s => Mechanics.Carries(s) && p.IsRiding((Solid) s))
        || level.Tracker.GetEntities<JumpThru>().Any(j => Mechanics.Carries(j) && p.IsRiding((JumpThru) j));

    private static int Int(string s) => int.Parse(s, NumberStyles.Integer, CultureInfo.InvariantCulture);
    private static float Float(string s) => float.Parse(s, NumberStyles.Float, CultureInfo.InvariantCulture);
}
