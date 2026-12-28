using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using Microsoft.Xna.Framework;
using Monocle;

namespace Celeste.Mod.S301Bridge;

/// <summary>
/// Oyundaki nesneleri modelin göreceği ortak özelliklere çevirir: "içinden atılarak geçilir",
/// "yukarı fırlatır", "binince hareket eder" gibi. Nesnenin nasıl kullanılacağını söylemez.
/// Bir nesne birden çok satır verebilir. Tür numaraları Python'daki client.py ile aynıdır.
/// </summary>
public static class Mechanics {
    public const int Solid = 0, Hazard = 1, OneWay = 2, Other = 3;
    // 4, 5 ve 6 Python tarafında uzaklık ve hız kanallarıdır
    private const int
        Dream = 7, // atılınca içinden geçilir
        Crystal = 8, // atılmayı yeniler. 0,5: bir, 1: iki atılma
        PushX = 9, PushY = 10, // dokununca bu yöne fırlatır
        Bounce = 11, // 1: her yöne iter, 0,5: üstüne basınca sektirir
        Carry = 12, // 0,5: yeşil balon, 1: kırmızı balon, -1: Badeline'ın fırlatması
        Feather = 13, // uçuş. 0,5: önce atılmak gerekir
        Hold = 14, // 1: Theo, 0,5: denizanası
        Goal = 15, // anahtar, düğme, kilit, kapıyı açtıran konuşma
        Dashed = 16, // atılmaya tepki verir. 0,5: her atılmada, 1: çarpınca, -0,5: yalnızca başka bir şey kırabilir
        Ridden = 17, // binince harekete geçer. Eksi: altından kaybolur ya da düşer
        GoesX = 18, GoesY = 19, // harekete geçince gideceği yön ve yol, 160 piksel = 1
        Swim = 20,
        Wall = 21; // tutunulan yüzey. 1: yukarı taşır, -1: tutulmaz

    /// <summary>Yeri değişmeyen engel 1, hareketli ya da geçici olan 0,5 değeriyle gider. Yol hesabı yalnızca ilkini duvar sayar.</summary>
    private const float Fixed = 1f, Passing = 0.5f;

    private static readonly HashSet<string> Deadly = new() {
        "Seeker", "AngryOshiro", "BadelineOldsite", "Snowball", "FinalBossShot", "FireBall", "FireBarrier", "IceBlock",
        "Lightning", "Killbox", "Slider",
    };
    private static readonly HashSet<string> Standing = new() { "CrystalStaticSpinner", "DustStaticSpinner", "Spikes" };
    private static readonly Dictionary<(Type, string), FieldInfo> fields = new();

    public delegate void Row(int kind, Collider area, float value);

    /// <summary>Oyunun gizli alanını okur. Alan yoksa oyunu durdurmaz, bir kez günlüğe yazar.</summary>
    private static T Get<T>(object of, string name) {
        (Type, string) key = (of.GetType(), name);
        if (!fields.TryGetValue(key, out FieldInfo field)) {
            for (Type t = key.Item1; t != null && field == null; t = t.BaseType) {
                field = t.GetField(name, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly);
            }
            if (field == null) Logger.Log(LogLevel.Warn, "S301Bridge", $"{key.Item1.Name}.{name} alanı bulunamadı");
            fields[key] = field;
        }
        return field?.GetValue(of) is T value ? value : default;
    }

    /// <summary>Oyuncunun değmesine tepki veren nesnenin temel türü.</summary>
    public static void Touch(PlayerCollider c, Row add) {
        Entity e = c.Entity;
        string name = e.GetType().Name;
        Collider area = c.Collider ?? e.Collider;
        if (c.OnCollide?.Method.Name.Contains("Bounce") == true) {
            add(Bounce, area, 0.5f);
            return;
        }
        bool deadly = Deadly.Contains(name) || name.Contains("Spike") || name.Contains("Spinner") || name.Contains("Blade")
            || name.Contains("Lava") || e is Bumper && Get<bool>(e, "fireMode");
        if (!deadly) add(Other, area, 1f);
        else add(Hazard, area, Standing.Contains(name) || name.Contains("Spike") ? Fixed : Passing);
    }

    /// <summary>Nesneyi kullanmak için bilinmesi gereken ek özellikler.</summary>
    public static void Describe(Entity e, Level level, Row add) {
        Collider area = e.Collider;
        void Add(int kind, float value) => add(kind, area, value);
        void Goes(Vector2 way) {
            way /= 160f;
            if (way.X != 0) Add(GoesX, Math.Clamp(way.X, -1f, 1f));
            if (way.Y != 0) Add(GoesY, Math.Clamp(way.Y, -1f, 1f));
        }
        switch (e) {
            case DreamBlock when level.Session.Inventory.DreamDash: Add(Dream, 1f); break;
            case Refill: Add(Crystal, Get<bool>(e, "twoDashes") ? 1f : 0.5f); break;
            case Spring s:
                if (s.Orientation == Spring.Orientations.Floor) Add(PushY, -1f);
                else Add(PushX, s.Orientation == Spring.Orientations.WallLeft ? 1f : -1f);
                break;
            case Bumper when !Get<bool>(e, "fireMode"): Add(Bounce, 1f); break;
            case Puffer: Add(Bounce, 1f); break;
            case Booster: Add(Carry, Get<bool>(e, "red") ? 1f : 0.5f); break;
            case BadelineBoost: Add(Carry, -1f); break;
            case FlingBird: Add(PushX, 1f); break;
            case FlyFeather: Add(Feather, Get<bool>(e, "shielded") ? 0.5f : 1f); break;
            case TheoCrystal: Add(Hold, 1f); break;
            case Glider: Add(Hold, 0.5f); break;
            case Water: Add(Swim, 1f); break;
            case WallBooster w: Add(Wall, w.IceMode ? -1f : 1f); break;

            case ZipMover:
                Add(Ridden, 1f);
                Goes(Get<Vector2>(e, "target") - e.Position);
                break;
            case MoveBlock:
                Add(Ridden, 1f);
                Goes(Get<MoveBlock.Directions>(e, "direction") switch {
                    MoveBlock.Directions.Left => new Vector2(-160f, 0f),
                    MoveBlock.Directions.Right => new Vector2(160f, 0f),
                    MoveBlock.Directions.Up => new Vector2(0f, -160f),
                    _ => new Vector2(0f, 160f),
                });
                break;
            case BounceBlock: Add(Ridden, 1f); break;
            case Cloud: Add(Ridden, Get<bool>(e, "fragile") ? -0.5f : 1f); break;
            case CrumblePlatform: Add(Ridden, -0.5f); break;
            case FallingBlock or SinkingPlatform:
                Add(Ridden, -1f);
                Goes(new Vector2(0f, 160f));
                break;
            case SwapBlock:
                Add(Dashed, 0.5f);
                Goes((Get<int>(e, "target") == 1 ? Get<Vector2>(e, "start") : Get<Vector2>(e, "end")) - e.Position);
                break;
            case SwitchGate: Goes(Get<Vector2>(e, "node") - e.Position); break;
            case CrushBlock when Get<bool>(e, "canActivate"): Add(Dashed, 1f); break;
            case DashBlock: Add(Dashed, Get<bool>(e, "canDash") ? 1f : -0.5f); break;
            case TempleCrackedBlock: Add(Dashed, -0.5f); break;
            case LightningBreakerBox: Add(Dashed, 1f); break;

            case DashSwitch or ClutterSwitch when !Get<bool>(e, "pressed"):
                Add(Dashed, 1f);
                Add(Goal, 1f);
                break;
            case TouchSwitch t when !t.Switch.Activated: Add(Goal, 1f); break;
            case NPC npc when Talks(npc, level):
                Rectangle near = npc.Talker.Bounds;
                add(Goal, new Hitbox(near.Width, near.Height, near.X, near.Y), 1f);
                break;
            case Key when Waiting(e): Add(Goal, 1f); break;
            case LockBlock or CoreModeToggle: Add(Goal, 0.5f); break;
            case FinalBoss or TempleBigEyeball: Add(Goal, 1f); break;
            case FinalBossBeam: Beam(e, add); break;
        }
    }

    /// <summary>Binilince harekete geçen ya da oyuncuyu taşıyan bir nesne mi?</summary>
    public static bool Carries(Entity e) => e is ZipMover or MoveBlock or BounceBlock or Cloud or CrumblePlatform or FallingBlock
        or SinkingPlatform or MovingPlatform or SwapBlock or CrushBlock or FloatySpaceBlock or StarJumpBlock;

    /// <summary>Odada kapı açmak için kalan işler: alınacak anahtar, açılacak kilit, basılacak düğme.</summary>
    public static int GoalsLeft(Level level) => level.Entities.Count(e => e switch {
        Key => Waiting(e),
        LockBlock => e.Collidable,
        TouchSwitch t => !t.Switch.Activated && !t.Switch.Finished,
        DashSwitch or ClutterSwitch => !Get<bool>(e, "pressed"),
        NPC npc => Talks(npc, level),
        _ => false,
    });

    /// <summary>Konuşulmadan kapı açılmıyor mu? Konuşma, yanındayken yerde atılma tuşuna basınca başlar.</summary>
    private static bool Talks(NPC npc, Level level) => npc.Talker is { Enabled: true } && npc switch {
        NPC03_Oshiro_Lobby => !level.Session.GetFlag("oshiro_resort_talked_1"),
        NPC03_Oshiro_Cluttter => !level.Session.GetFlag("oshiro_clutter_door_open") && Enumerable.Range(0, 3).Any(i => !level.Session.GetFlag("oshiro_clutter_cleared_" + i)),
        _ => false,
    };

    private static bool Waiting(Entity key) => key.Get<Follower>() is { Leader: null } && !((Key) key).IsUsed;

    /// <summary>Son dövüşteki ışın eğiktir, dikdörtgen değildir. Boyunca dizilmiş küçük karelerle gösterilir.</summary>
    private static void Beam(Entity beam, Row add) {
        if (Get<float>(beam, "chargeTimer") <= 0f && Get<float>(beam, "activeTimer") <= 0f) return;
        if (Get<FinalBoss>(beam, "boss") is not { } boss) return;
        Vector2 way = Calc.AngleToVector(Get<float>(beam, "angle"), 8f);
        for (int i = 2; i < 60; i++) {
            Vector2 at = boss.BeamOrigin + way * i - beam.Position;
            add(Hazard, new Hitbox(4f, 4f, at.X - 2f, at.Y - 2f), Passing);
        }
    }
}
