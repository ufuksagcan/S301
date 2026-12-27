# S301

Celeste'yi deneme yanılmayla (pekiştirmeli öğrenme) öğrenen bir model. Önce oyunu bitirmeyi, sonra hızlanmayı hedefler.

## Durum

- Python tarafı (ortam, ödül, PPO eğitimi) çalışıyor ve uydurma bir deneme oyunuyla test edildi.
- Celeste modu (`mod/`) gerçek oyun dosyalarına göre derleniyor ama **oyunda henüz denenmedi**.

## Kurulum

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## Oyun olmadan dene

```powershell
python -m s301 train --fake --envs 4 --steps 200000 --out runs/deneme
python -m s301 evaluate --fake runs/deneme/son.zip
```

Deneme oyununun fiziği Celeste'ye yalnızca kabaca benzer. Burada eğitilen model Celeste oynayamaz, amaç eğitim kodunu sınamaktır.

## Celeste ile

1. Steam'den Celeste'yi, [Olympus](https://everestapi.github.io/) ile Everest'i kur.
2. [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0) kur.
3. `mod` klasörünü `Celeste\Mods\S301Bridge` olarak kopyala ve modu derle:
   ```powershell
   cd "...\Celeste\Mods\S301Bridge\Source"
   dotnet build
   ```
4. Oyunu aç, ana menüde bırak ve bağlantıyı dene:
   ```powershell
   python -m s301 check --route 1,2
   ```
5. Eğit ve ölç:
   ```powershell
   python -m s301 train --route 1,2 --out runs/oda1
   python -m s301 evaluate --route 1,2 runs/oda1/son.zip
   ```

### Aynı anda birden çok deneme

`--launch` oyunu kendisi açar, `--envs` kaç kopya açılacağını söyler. Eğitim bitince kopyalar kapanır:

```powershell
python -m s301 train --route 1,2 --envs 8 --launch "...\Celeste\Celeste.exe" --out runs/oda1
```

Her kopyaya ayrı bir kayıt klasörü (`runs/kayitlar`) verilir. Bunun ve birden çok kopyanın Windows'taki Steam sürümünde çalıştığı henüz denenmedi, o yüzden ilk denemeden önce `Celeste\Saves` klasörünü yedekle.

## Nasıl çalışıyor

| Dosya | Görevi |
| --- | --- |
| `mod/` | Oyunu kare kare ilerletir, durumu Python'a yollar, gelen tuşları uygular |
| `s301/client.py` | Modla konuşur, protokolü tanımlar |
| `s301/navigation.py` | Çıkışa kalan yolu duvar ve dikenlerin çevresinden hesaplar |
| `s301/env.py` | Gözlem, ödül ve deneme kuralları |
| `s301/model.py` | Sinir ağı |
| `s301/launch.py` | Oyun kopyalarını açar ve kapatır |
| `s301/fake_game.py` | Oyunun yerine geçen deneme sunucusu |

Bağlantı yalnızca bu bilgisayardan kabul edilir. Python bağlı değilken mod oyuna karışmaz.

Oyun dosyaları ve topluluğun TAS dosyaları bu depoya konmaz.
