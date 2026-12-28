# Eğitim raporu

Son güncelleme: 28 Aralık 2026, 05.35 (Türkiye saati). Eğitim sürüyor.

Model Celeste'nin 1. bölümünü (Forsaken City, A yüzü) sıfırdan, deneme yanılmayla öğreniyor. İnsan kaydı ya da TAS kullanılmıyor.

## Özet

- 20 odalık rotanın ilk 12 odası öğrenildi. `8b` odasında takıldı, `9` da açıldı ve ikisi birlikte çalışılıyor.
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

**Hareketli blokta beklemiyordu.** 8. odadan sonraki 8b odasında karakterin bloğa binip beklemesi, blok onu yukarı taşırken zıplaması gerekiyor. Model 1,5 milyon adımda baştan yalnızca 1 kez bitirdi. Model bloğun hızını görmüyordu, rastgele tuşlarla yarım saniye beklemesi de çok az rastlanan bir şeydi. Hızı gösteren sürüm bilgisayara indirildi. Bazı denemelerde modeli blokta bekleten sürüm hazır ama kurulmadı. İkisinin 8b'deki etkisi henüz ölçülmedi. Diğer bölümlerin mekanikleri için yapılanlar [MEKANIKLER.md](MEKANIKLER.md) dosyasında.

**Eğitim yavaştı.** Eğitim gizli pencerede başlatılınca Windows onu çok yavaş çalıştırıyordu. Küçültülmüş pencereye geçince hız saniyede yaklaşık 290 adımdan 890'a, sonraki düzeltmelerle 1450'ye çıktı.

## Eski odaların başarısı neden düşük görünüyor

Eğitim günlüğünde eski odalar %99-100'den yer yer %74-95'e indi. Aynı model rastgelelik kapalıyken bu odaların hepsini 40/40 bitirdi. Yani model odaları unutmadı, düşük görünen oran büyük olasılıkla eğitimde eklenen rastgelelikten geliyor.

## Sınırlar

- Odalar ayrı ayrı oynanıyor. Bir odaya koşarak girmek ile başından durarak başlamak farklıdır, bu yüzden oda sürelerinin toplamı bölüm süresi sayılmaz.
- Başlangıç noktası her denemede en çok 12 piksel kayıyor, bunun dışında koşullar hep aynı. Modelin hiç görmediği odalarda ne yapacağı ölçülmedi.
- Bölümün bitişi (`end` odasının sonu) henüz çalışılmıyor.
- Başka projelerle süre karşılaştırması aynı koşulda yapılmadı.

## Sırada

1. Kalan odaları öğrenmek.
2. Bölümü tek seferde baştan sona oynatmak.
3. Yalnızca hıza çalışan ayrı bir eğitim. Örneğin 5. oda ortalama 5,40 saniyede bitiyor, en iyisi 4,02.
