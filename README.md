# S301

Celeste'yi deneme yanılmayla (pekiştirmeli öğrenme) öğrenen bir model. Önce oyunu bitirmeyi, sonra hızlanmayı hedefler.

## Durum

- Python tarafı (ortam, ödül, PPO eğitimi) çalışıyor ve uydurma bir deneme oyunuyla test edildi.
- Celeste modu (`mod/`) gerçek oyunda çalışıyor. 8 kopya aynı anda, rastgele tuşlarla toplam normalin yaklaşık 373 katı hızda oynadı. Sıfırdan eğitilen tek model, rastgelelik kapalıyken 1. ve 2. bölümü baştan sona hiç ölmeden bitiriyor. Çalışma şimdilik durduruldu. Sonuçlar [raporda](RAPOR.md).
- 1. bölümün modeli: [`modeller/bolum1.zip`](modeller/bolum1.zip).
- İki bölümü de bitiren tek model: [`modeller/iki-bolum.zip`](modeller/iki-bolum.zip).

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
2. `mod` klasörünü `Celeste\Mods\S301Bridge` olarak kopyala. Mod derlenmiş olarak gelir. Kodunu değiştirirsen `Source` klasöründe `dotnet build` ile yeniden derle ([.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0) gerekir).
3. Oyunu aç, ana menüde bırak ve bağlantıyı dene:
   ```powershell
   python -m s301 check --route 1,2
   ```
4. Eğit ve ölç:
   ```powershell
   python -m s301 train --route 1,2 --out runs/oda1
   python -m s301 evaluate --route 1,2 runs/oda1/son.zip
   ```

### Hazır modeli izle

`watch` modeli bir oyun penceresinde normal hızda oynatır. Steam açık olmalı. Ölürse o odanın başından sürer, bölüm bitince başa döner. Pencereyi kapatınca durur.

```powershell
python -m s301 watch --deterministic --route 1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end,bitis --launch "...\Celeste\Celeste.exe" modeller/bolum1.zip
```

`modeller/iki-bolum.zip` iki bölümü de oynar. 2. bölüm için izlenecek yolun dosyaları da verilmeli, model onlarla eğitildi. 20'de 20 sonucu ayrı bir ölçüm betiğiyle alındı, aşağıdaki iki komut bu modelle henüz denenmedi:

```powershell
# 1. bölüm
python -m s301 watch --deterministic --guide yollar/bolum1.json --route 1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end,bitis --launch "...\Celeste\Celeste.exe" modeller/iki-bolum.zip

# 2. bölüm
python -m s301 watch --deterministic --guide yollar/bolum2.json yollar/sirali2.json --route "2:start,2:0,2:1,2:d0,2:d7,2:d8,2:d3,2:d3#2,2:d2,2:d0#2,2:1#2,2:0#2,2:3x,2:3,2:4,2:5,2:6,2:7,2:8,2:9,2:10,2:2,2:11,2:12b,2:12,2:13,2:end_0,2:end_1,2:end_2,2:end_3,2:end_4,2:end_3b,2:end_5,2:end_6,bitis" --launch "...\Celeste\Celeste.exe" modeller/iki-bolum.zip
```

### Aynı anda birden çok deneme

`--launch` oyunu kendisi açar, `--envs` kaç kopya açılacağını söyler. Eğitim bitince kopyalar kapanır:

```powershell
python -m s301 train --route 1,2 --envs 8 --launch "...\Celeste\Celeste.exe" --out runs/oda1
```

Steam açık olmalı. Her kopyaya ayrı bir kayıt klasörü (`runs/kayitlar`) verilir, yine de ilk denemeden önce `Celeste\Saves` klasörünü yedekle.

### Odayı sondan başa öğrenme

Henüz öğrenilmemiş odada denemelerin yarısı odanın başından değil, içindeki bir zeminden başlar. Model önce çıkışa yakın yerlerden bitirmeyi öğrenir, çalışılan yerler sonra odanın başına doğru kayar. Zeminler yalnızca odanın haritasından bulunur. Oranı `--explore` belirler, `0` kapatır. Günlükteki `oda .../` satırları yalnızca odanın başından başlayan denemeleri sayar. Gerçek başarı oradan okunur.

### İzlenecek yolu gösterme

Bazı odalarda çıkışa varmak için önce çıkıştan uzaklaşmak gerekir. `--guide yol.json` her oda için karakterin sırayla geçeceği noktaları verir, çıkışa uzaklık en kısa yoldan değil bu yoldan ölçülür. Dosyada tuş ya da zamanlama yoktur, odayı geçmeyi yine arama ve model bulur. Aynı odadan ikinci geçiş rotaya `0#2` diye yazılır. Yol hem `search` hem `train` ile kullanılır.

### Oda oda ilerleme

`--unlock 0.7` rotayı adım adım açar: en yeni odanın başından başlayan son 100 denemenin %70'i bitince sıradaki oda eklenir. Bir odada `--patience` adım boyunca takılırsa sıradaki yine açılır. Başarısı düşük odalar daha sık çalışılır. Rotayı yazarken `python -m s301 rooms --route 1` odaları ve aralarındaki geçişleri listeler.

```powershell
python -m s301 train --route 1,2,3 --unlock 0.7 --envs 8 --launch "...\Celeste\Celeste.exe" --out runs/bolum1
```

1. bölümün (Forsaken City, A yüzü) rotası: `1,2,3,4,3b,5,6,6a,6b,6c,7,8,8b,9,9b,10a,11,12,12a,end,bitis`. `bitis` bölümün bitişidir.

`--launch` ile açılan oyunlardan biri çökerse eğitim hepsini yeniden açar ve kaldığı yerden sürer.

`--resume` ile verilen model daha küçük bir gözlemle eğitilmişse öğrendikleri korunarak yeni ağa taşınır.

Eğitim penceresini gizleme, küçült. Windows gizli pencerede çalışan eğitimi çok yavaşlatıyor.

### Odaları koşarak bağlama

Odaları tek tek öğrenen model bölümü tek seferde bitiremez, çünkü odaya hep durarak başlamıştır. `--flow 0.5` denemelerin yarısını bir ya da iki oda önceden başlatır, model asıl odaya oyun sıfırlanmadan koşarak girer.

### Bölümleri tek modelde birleştirme

Her bölümü ayrı bir model öğrenir. `merge` onları tek modelde birleştirir: tek model oyunu oynar, her anda o bölümün öğretmenine benzetilir. İki bölümün modeli böyle, altı kayıttan 4 milyon adımda birleştirildi. Komşu kayıtların çoğu bölümü bitiremedi, o yüzden kayıtları tek tek ölçüp seçmek gerekir.

```powershell
python -m s301 merge --route 1,...,bitis,2:start,...,bitis --teachers 1=bolum1.zip 2=bolum2.zip --resume bolum2.zip --envs 9 --launch "...\Celeste\Celeste.exe" --out runs/birlesik
```

### Keşif ödülü

Henüz öğrenilmemiş odalarda az gidilmiş bir yere basmak ya da tutunmak küçük bir ödül getirir, süre cezası da düşüktür. Ödül aynı yere gidildikçe azalır. Hareketli bloğun oyuncuyu taşıdığı ya da fırlattığı yerler ayrıca sayılır. Oda öğrenilince keşif ödülü kapanır, süre cezası artar. Büyüklüğünü `--novelty` belirler.

Öğrenilmemiş odada hep aynı yerde ölmek en çok `--same-death` kadar ek ceza getirir. Her atılma da `--dash-cost` kadar puan götürür, yoksa model atılma hakkını daha yerdeyken harcıyor. Odadan geri çıkmak ve süreyi doldurmak ölmek gibi sayılır. Öğrenilmiş bir oda bozulup toparlanmazsa eğitim, bütün odaların iyi olduğu son modele (`saglam.zip`) kendiliğinden döner. Hareketli blokta bekletmenin payını `--hold` belirler, 0 kapatır. Modelin gördüğü mekanikler: [MEKANIKLER.md](MEKANIKLER.md).

## Nasıl çalışıyor

| Dosya | Görevi |
| --- | --- |
| `mod/` | Oyunu kare kare ilerletir, durumu Python'a yollar, gelen tuşları uygular |
| `s301/client.py` | Modla konuşur, protokolü tanımlar |
| `s301/navigation.py` | Çıkışa kalan yolu duvar ve dikenlerin çevresinden hesaplar |
| `s301/env.py` | Gözlem, ödül ve deneme kuralları |
| `s301/model.py` | Sinir ağı |
| `s301/progress.py` | Odaların başarısını günlüğe yazar, sırası gelen odayı açar |
| `s301/search.py` | Modelin takıldığı odaya tuşları deneyerek yol bulur |
| `s301/imitate.py` | Bulunan tuşları, modelin geçemediği odalarda örnek gösterir |
| `s301/merge.py` | Ayrı modelleri tek modelde birleştirir |
| `s301/remind.py` | Unutulan odayı dondurulmuş modele bakarak geri kazandırır |
| `s301/launch.py` | Oyun kopyalarını açar ve kapatır |
| `s301/fake_game.py` | Oyunun yerine geçen deneme sunucusu |

Bağlantı yalnızca bu bilgisayardan kabul edilir. Python bağlı değilken mod oyuna karışmaz.

Oyun dosyaları ve topluluğun TAS dosyaları bu depoya konmaz.
