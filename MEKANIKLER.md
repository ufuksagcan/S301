# Oyundaki mekanikler

Ana hikâye 7 bölüm. Ayrıca kısa bir giriş ve kapanış, sonradan açılan iki ek bölüm (Çekirdek ve Veda) var.

Mod, her nesneyi modele ortak özelliklerle gösterir: "içinden atılarak geçilir", "yukarı fırlatır",
"binince şu yöne gider" gibi. Nasıl kullanılacağını söylemez, model onu deneyerek öğrenir.
Nesnelerin nasıl çalıştığı oyunun kodundan çıkarıldı. Hangi bölümde geçtikleri genel oyun bilgisidir,
oda oda doğrulanmadı.

| Bölüm | Yeni gelenler | Modelin gördüğü |
|---|---|---|
| 1 Terk Edilmiş Şehir | hareketli blok, yay, düşen blok, atılma kristali, anahtar | hız, gideceği yön, fırlatma yönü, binince tepki verdiği |
| 2 Eski Site | rüya bloğu, peşten gelen Badeline, düğmeyle açılan kapı | içinden geçilebildiği, gezen tehlike, kalan düğme sayısı |
| 3 Otel | toz yaratıkları, batan ve kırılan platform, dağınıklık düğmesi, Oshiro | gezen tehlike ve hızı, altından kaybolduğu, düğme |
| 4 Altın Sırt | rüzgâr, bulut, yeşil balon, yönlendirilen blok, kartopu | rüzgârın hızı, tepki verdiği, balon türü, üstünden sekilebildiği |
| 5 Ayna Tapınağı | kırmızı balon, yer değiştiren blok, atılma düğmesi, Theo'yu taşıma, Arayıcı | balon türü, sonraki yönü, düğme, elinde bir şey olduğu |
| 6 Yansıma | uçuş tüyü, tampon, Kevin bloğu, Badeline dövüşü ve ışını | uçuş, her yöne ittiği, atılınca tepki verdiği, ışının yolu |
| 7 Zirve | iki atılma, öncekilerin hepsi, Badeline'ın fırlatması | kalan ve en çok atılma, fırlatma |
| Ek bölümler | sıcak ve soğuk, sekme bloğu, denizanası, balon balığı, fırlatan kuş, şimşek | hepsi için aynı özellikler |

## Öğrenmeyi kolaylaştıranlar

- **Bekletme:** hareketli blokta bekleyip zıplamayı rastgele tuşlarla bulmak zor. Öğrenilmemiş odada bazı denemelerde model bloğun üstünde rastgele bir süre bekletilir. Bu denemeler başarı sayılmaz.
- **Keşif ödülü:** balonla, rüya bloğuyla, tüyle ya da eli doluyken ulaşılan yeni yerler de ödül getirir.
- **Kapı ödülü:** anahtar almak, düğmeye basmak ve kilit açmak ödül getirir, ölünce geri alınır.
- **Yol hesabı:** gezen düşmanlar yolu kapatmış sayılmaz. Yolu dikenler kapatıyorsa çıkış yönü yine de gösterilir.

## Henüz olmayanlar

- **Bölüm sonu:** 1., 2. ve 7. bölümün bitişi yazıldı, ilk ikisi gerçek oyunda çalışıyor. Diğer bölümler konuşma ya da ara sahneyle bitiyor, ayrıca yazılacak.
- **Başlangıç eşyası:** 2. bölümün rüya bloğuyla atılması ayna kırılınca kazanılıyor, aynadan sonraki odalar onunla açılıyor. 6. bölümün ikinci atılması henüz verilmiyor.
- **Dolambaçlı bölümler:** aynı odadan ikinci geçiş rotaya yazılabiliyor. 3. ve 5. bölümde açılan kapıların ve alınan anahtarların hatırlanması ayrıca yazılacak.
- **Görüş:** model çevresindeki 21x21 karoyu görüyor. Hızlı uçulan yerlerde dar kalabilir.
- **Gerçek oyunda sınama:** bu liste oyunun koduna göre yazıldı ve deneme oyununda sınandı. Mod gerçek oyunda 1. ve 2. bölümde çalışıyor, sonraki bölümlerde henüz denenmedi.
