# Eğitim raporu

Son güncelleme: 28 Aralık 2026, 16.10 (Türkiye saati). Eğitim sürüyor.

Model Celeste'nin 1. bölümünü (Forsaken City, A yüzü) sıfırdan, deneme yanılmayla öğreniyor. Tuşlar için insan kaydı ya da TAS kullanılmıyor. 1. bölümde hiç insan verisi yok. 2. bölümde, normal oynanmış bir videodan yalnızca karakterin geçtiği yerler alındı.

## Özet

- 1. bölümün 20 odasından 19'u öğrenildi. 50,1 milyon adımda, başlarından başlayan son 100 denemede başarıları %92-100. Yalnızca `12a` baştan hiç geçilemedi, düzeltmesi 16.02'de kuruldu, sonucu henüz belli değil.
- Milyonlarca adımda yalnızca bir kez geçilen `10a`, bulunan yoldan başlatma tam çalışınca yaklaşık yarım saatte %90'a çıktı.
- 2. bölümün 34 geçişinin 16'sına arama programı yol buldu. Model o bölümü henüz çalışmıyor.
- Rastgelelik kapalıyken ölçülen ilk 10 odada 400 denemenin 400'ü bitti.
- Süreler oda oda ölçüldü. Bölüm henüz baştan sona tek seferde oynanmadı.

## Oda sonuçları

Her odada 40 deneme, odanın başından. "Eğitimdeki gibi" sütununda model hareketlerini rastgelelikle seçer, öteki sütunlarda en iyi bildiği hareketi yapar.

| Oda | Bitirme | Eğitimdeki gibi | Ortalama süre | En iyi süre |
| --- | --- | --- | --- | --- |
| 1 | 40/40 | 40/40 | 2,56 sn | 2,53 sn |
| 2 | 40/40 | 36/40 | 3,65 sn | 3,65 sn |
| 3 | 40/40 | 39/40 | 3,28 sn | 3,28 sn |
| 4 | 40/40 | 36/40 | 2,92 sn | 2,92 sn |
| 3b | 40/40 | 39/40 | 3,25 sn | 3,23 sn |
| 5 | 40/40 | 33/40 | 5,40 sn | 4,02 sn |
| 6 | 40/40 | 36/40 | 4,25 sn | 4,25 sn |
| 6a | 40/40 | 32/40 | 6,30 sn | 6,22 sn |
| 6b | 40/40 | 27/40 | 5,04 sn | 4,88 sn |
| 6c | 40/40 | 32/40 | 5,56 sn | 5,42 sn |

## Odalar ne zaman öğrenildi

Bir oda, başından başlayan son 100 denemenin %70'i bitince öğrenilmiş sayılır.

| Oda | Öğrenildiği toplam adım |
| --- | --- |
| 2 | 798 bin |
| 3 | 921 bin |
| 4 | 2,54 milyon |
| 3b | 5,08 milyon |
| 5 | 5,19 milyon |
| 6 | 5,70 milyon |
| 6a | 12,80 milyon |
| 6b | 12,93 milyon |
| 6c | 13,05 milyon |
| 7 | 13,58 milyon |
| 8 | 14,28 milyon |
| 8b | 14,3 ile 20,8 milyon arasında, tam adım kaydı yok |
| 9 | 16,68 milyon |
| 9b | 22,76 milyon |

1. oda ayrı bir eğitimde, yaklaşık 250-400 bin adımda öğrenildi. Oda oda eğitim onun kaydından devam etti.

## Takıldığı yerler ve çözümler

**Uçuruma atlamak kârlıydı.** 4. ve 6a odalarında model hep aynı boşluğa düşüp ölüyordu. Çıkışa yaklaşma ödülü ölünce geri alınmadığı için 6a'daki böyle bir deneme toplamda yaklaşık +1,6 puan getiriyordu. 4. odayı uzun sürede yine de çözdü, 6a'da 6,9 milyon adımda hiç bitiremedi.

Birlikte kurulan değişikliklerden sonra 6a yaklaşık 200 bin adımda öğrenildi:

1. Ölünce yaklaşma ödülü geri alınıyor.
2. Öğrenilmemiş odada az basılan yerler küçük, gittikçe azalan bir ödül getiriyor.
3. Öğrenilmemiş odada süre cezası düşük, öğrenilmiş odada yüksek.
4. Öğrenilmemiş odada bazı denemeler odanın içindeki bir zeminden başlıyor.
5. Hareketlerdeki rastgelelik artırıldı.

Hepsi aynı anda değiştiği için her birinin payı bilinmiyor.

**Hareketli blokta beklemiyordu.** 8b odasında karakterin bloğa binip beklemesi, blok onu yukarı taşırken zıplaması gerekiyor. Model 1,5 milyon adımda baştan yalnızca 1 kez bitirdi. Bloğun hızını ve fırlatma gücünü gösteren sürümden sonra odayı öğrendi, başarısı %80. Diğer bölümlerin mekanikleri için yapılanlar [MEKANIKLER.md](MEKANIKLER.md) dosyasında, gerçek oyunda çalışıyor.

**Eski odalar birden düştü.** 20,7 milyon adımda 6. oda %0'a, 5. oda %53'e indi, 5. oda sonra toparlandı. Olası neden çok büyük güncelleme adımları ve aynı anda üç öğrenilmemiş odanın açık olması. Sağlam bir kayda dönüldü, güncelleme büyüklüğüne ve öğrenilmemiş oda sayısına sınır kondu. 31,1 milyon adımda 6. oda yeniden %0'a düştü. Neden bulundu: model bu odada da çıkış yerine, yolun hemen yanındaki açıklıktan komşu odaya kaçmayı öğrenmişti, 20 denemenin 16'sında böyle oldu. Bozulan oda uzun süre toparlanmazsa eğitimi sağlam modele döndüren bir koruma yazıldı. Şu an çalışan sürümde var, ama henüz devreye girmesi gerekmedi.

**Odadan kaçmak bedavaydı.** 10a odasında 48 denemenin 48'inde model atılıp alttaki boşluktan önceki odaya geri çıktı. Ölmek puan kaybettiriyordu, rotadan çıkmak kaybettirmiyordu. Artık geri çıkmak ve süreyi doldurmak da ölmek gibi sayılıyor. Bu cezadan sonra 10a'da 20 denemenin hiçbirinde kaçmadı, bozulan 6. oda da %0'dan %86'ya döndü.

**Atılma hakkı erken harcanıyordu.** 10a'da ilk atılma ortanca 4. karede ve yerdeyken geliyordu. Yalnızca havada zamanında atılarak geçilen bir deneme odası yapıldı. Orada öğrenilmemiş odadaki her atılmaya 0,3 puan bedel koymak, 120 bin adım sonundaki başarıyı iki tekrarda %0 ve %2'den %70 ve %91'e çıkardı. İki ek tekrarda %58 ve %68 oldu. 0,15 puan bedelde ise %32 ve %35'te kaldı. Atılma tuşunu bir süre kilitlemek denendi, belirgin bir yararı görülmedi. Bedel gerçek oyunda sorunu henüz çözmedi: 10a, 11 ve 12'de ölümlerin %99-100'ünde atılma hakkı çoktan harcanmış oluyor.

Neden sonradan ölçüldü: 10a'da model yerdeyken her kararda atılma tuşuna yaklaşık %45 olasılıkla basıyor. Saniyede 15 karar verdiği için hak neredeyse hep ilk çeyrek saniyede gidiyor, baştan başlayan 60 denemenin 56'sında ilk atılma yerdeydi. Rastgeleliği teşvik eden ödül iki seçenekli bir tuşu yarı yarıya basmaya itiyor. Hazırlanan sürüm üç şeyi değiştiriyor:

1. Atılma tuşunda teşvik, basma olasılığı %5 iken en yüksek.
2. Bedel yalnızca yerden atılmada var, havada atılmak bedava.
3. Havada atılıp bir engelin ötesinde yere basmak ya da duvara tutunmak denemede bir kez 0,8 puan getiriyor. Düz yerde atılmak bunu getirmiyor.

Deneme odasında 80 bin adım sonundaki başarı, ayrı tekrarlarda:

| Sürüm | Başarı |
| --- | --- |
| Şu an çalışan | %17, %22 |
| Yalnızca 1 | %42, %53 |
| Yalnızca 2 ve 3 | %34, %12 |
| Üçü birden | %37, %57, %33, %20 |

Yani farkı 1. değişiklik yaratıyor gibi, ama tekrar sayısı az. 2 ve 3'ün ek yararı bu odada görülmedi. Üçü birden 28 Aralık 14.00'e doğru gerçek oyuna kuruldu. `11` bundan sonra kendiliğinden öğrenildi, `10a`'da ise model çekingenleşti ve atılmadan çukura düştü.

**Odaların ortası hiç çalışılmıyordu.** 10a, 11 ve 12 baştan 20'şer denemede hiç bitmedi. Çıkışa yakın zeminlerden başlatınca ise neredeyse hep bitti (6'da 6, 69'da 65, 36'da 36). Oda içi denemeler yalnızca ayakta durulan yerlerden başlıyordu, zor kısımlar ise havada ve duvarda. Havadan başlatınca bazen geçilen ara noktalar bulundu: 10a'da çıkışa 20-24, 11'de 30-49 karo kala. Yeni sürüm bu noktalardan başlatıp geriye doğru ilerliyor. Bu sürüm 28 Aralık 13.20'de gerçek oyunda çalışmaya başladı. İlk dakikalarda 10a çıkışa 20, 11 ise 40 karo kaladan en az yarı yarıya bitiriliyor, ikisi de bu sürümde baştan henüz geçilmedi. 12 baştan %11 başarıyla geçiliyor, bu artış eski sürümün sonunda başlamıştı.

**Yeni sürüm ilk denemede çöktü.** Hiç denemesi bitmemiş bir oda olunca ilk tablo yazılırken sıfıra bölünüyordu. Kurulum betiği de taşıdığı kaydı bulamıyordu. Eğitim önceki sürüme ve sağlam kayda döndürüldü, yaklaşık 5 dakika kaybedildi. İki hata düzeltildi, ilki için test eklendi.

**Eğitim yavaştı.** Eğitim gizli pencerede başlatılınca Windows onu çok yavaş çalıştırıyordu. Küçültülmüş pencereye geçince hız saniyede yaklaşık 290 adımdan 890'a, sonraki düzeltmelerle 1450'ye çıktı. Gece çalışan sürümde yeniden 407'ye düştü. Büyük olasılıkla Windows'un güç tasarrufu: ayrı bir ölçümde aynı hesabı 7-8 kat yavaşlattı. Eğitim artık bu ayarı kendisi için kapatıyor, hız 1320'ye döndü.

**Uzun hareket dizilerini şansa bulamıyordu.** 10a ve 12a için ayrı bir arama programı yazıldı (`s301/search.py`, Go-Explore yöntemi). Ulaştığı her yeri oraya götüren tuşlarla saklıyor, sonra o yerlerden devam edip rastgele tuşlar deniyor. Dört odanın ilk yolunu en çok 58 saniyede buldu. Eğitimde bazı denemeler artık bu yolun bir anından başlıyor, gerisini model kendisi oynuyor. 10a böyle öğrenildi. Modelin en iyi süresi 5,20 saniye, ona gösterilen yol 8,13 saniyeydi.

İlk kurulumda 12a'nın yolu 10 oyunun 9'unda devre dışı kaldı. Başka bir odadan gelince ilk açılışa önceki odadan bir şeyler sızıyormuş. Oda iki kez açılınca durum hep aynı oldu.

**Çıkışa varmak için önce uzaklaşmak gerekiyordu.** 12a'da model, yolun ilk çeyreğinden başlatılınca 16'şar denemenin hiçbirini bitiremedi, ortasından başlatılınca 16'da 16 bitirdi. Doğru yolda çıkışa en kısa mesafe 31 karodan 49'a çıkıyor, yaklaşma ödülü bunu cezalandırıyordu. Artık bu odada mesafe bulunan yol boyunca ölçülüyor. 2. bölümün odalarında aynı ölçü videodan çıkarılan yolla yapılıyor.

**Ayna sahnesi oyunu çökertiyordu.** 2. bölümde konuşma ve sahneleri mod kendisi geçiyor. Sahne tam başlarken yeni deneme açılırsa oyun kapanıyordu. Eski mod 155. açılışta çöktü, düzeltilmiş mod 3.737 açılışta çökmedi.

## Eski odaların başarısı neden düşük görünüyor

Eğitim günlüğünde eski odalar %99-100'den yer yer %74-95'e indi. Aynı model rastgelelik kapalıyken bu odaların hepsini 40/40 bitirdi. Yani model odaları unutmadı, düşük görünen oran büyük olasılıkla eğitimde eklenen rastgelelikten geliyor.

## Sınırlar

- Odalar ayrı ayrı oynanıyor. Bir odaya koşarak girmek ile başından durarak başlamak farklıdır, bu yüzden oda sürelerinin toplamı bölüm süresi sayılmaz.
- Başlangıç noktası her denemede en çok 12 piksel kayıyor, bunun dışında koşullar hep aynı. Modelin hiç görmediği odalarda ne yapacağı ölçülmedi.
- Bölümün son odası, bitiş alanına girilerek geçiliyor. 1. bölümde başarısı %100.
- Başka projelerle süre karşılaştırması aynı koşulda yapılmadı.

## Sırada

1. `12a` odasını, sonra 2. bölümün odalarını öğrenmek.
2. 1. bölümü tek seferde baştan sona oynatmak.
3. Yalnızca hıza çalışan ayrı bir eğitim. Örneğin 5. oda ortalama 5,40 saniyede bitiyor, en iyisi 4,02.
