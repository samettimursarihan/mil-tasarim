# Mil Boyutlandırma Aracı

[![Testler](https://github.com/samettimursarihan/mil-tasarim/actions/workflows/testler.yml/badge.svg)](https://github.com/samettimursarihan/mil-tasarim/actions/workflows/testler.yml)

Üzerinde iki eleman (düz ya da helis dişli, kasnak, kaplin) taşıyan, iki yataklı kademeli
milleri boyutlandıran Python programı. Statik ve yorulma hesabını yapar, rulmanları ve mil-göbek
bağlantısını (feder, sıkı geçme, kamalı mil) seçer, montajı kontrol eder, sehim ve kritik devri
hesaplar; sonucu adım adım gösterir, PDF rapor ve STEP modeli üretir.

![Arayüz, iki helis dişlili ara mil: girdiler solda; genel sonuç, kuvvetler ve kritik kesit tablosu sağda](docs/arayuz_ozet.png)

> **Uyarı:** Eğitim amaçlıdır; gerçek tasarımda yetkili mühendis kontrolü gerekir.

## Özellikler

- **Yükler:** iki eleman (her biri düz ya da helis dişli, kasnak veya kaplin) ve ek kuvvetler; kavrama
  yeri, kayış yönü, dönüş yönü ve güç girişi seçilir, kuvvet şeması çizilir
- **Statik hesap:** iki düzlemde yatak tepkileri; kesme, moment, tork ve eksenel kuvvet diyagramları;
  von Mises'e göre minimum çap
- **Yorulma:** kritik kesitlerde Smith diyagramıyla emniyet katsayısı ve gerekli çap; sabit,
  dur-kalk ya da ters dönen burulma. βk elle girilir ya da DIN 743-2'ye göre hesaplanır (kademe,
  feder yuvası, sıkı geçme, kamalı mil)
- **Rulman seçimi:** hedef ömre ve statik emniyete göre katalogdan sabit bilyalı rulman; eksenel kuvveti
  sabit yatak alır. Serbest yatakta istenirse silindirik makaralı rulman (NU)
- **Mil-göbek bağlantısı:**
  - feder: standart kesit ve boy, ezilme ve kesme kontrolü
  - sıkı geçme: H7/r6 … H7/z6 arasından seçim; kayma ve akma emniyeti, takma sıcaklığı, presleme kuvveti
  - kamalı mil: çapa göre ISO 14 profili, yan yüzey basıncı
- **Montaj ve çakışma kontrolü:** her parçanın hangi uçtan takılabildiği
- **Omuz kontrolü:** eksenel kuvvetin dayandığı yüzde omuz var mı, arada ne kadar boşluk var
- **Rijitlik (isteğe bağlı):** kayma etkisi dahil sehim ve eğim, ilk üç kritik devir, burulma açısı
- **Çıktılar:** adım adım hesap, grafikler, PDF hesap raporu, STEP katı modeli
- **İki kullanım yolu:** tarayıcıda Türkçe arayüz ya da komut satırı

## Kurulum

Python 3.13 ile test edilir.

```bash
git clone https://github.com/samettimursarihan/mil-tasarim.git
cd mil-tasarim
pip install -r requirements-app.txt      # arayüz, hesap ve PDF
pip install -r requirements-cad.txt      # isteğe bağlı: STEP modeli
```

## Hızlı başlangıç

**Arayüz:** Windows'ta `arayuz.bat` dosyasına çift tıklayın ya da şunu çalıştırın:

```bash
python -m streamlit run app.py
```

Örnek tasarım hazır açılır. Soldaki değerleri değiştirince sonuç yenilenir.
Tasarımınızı "Tasarımı kaydet" ile saklayıp "Kayıtlı tasarımı aç (.yaml)" ile
geri yükleyebilirsiniz.

**Komut satırı:** Sonuçlar `cikti/` klasörüne yazılır.

```bash
python -m shaft_sizing examples/tasarim_rijitlik.yaml --pdf --step
```

## Örnek sonuç

### Düz dişli ve kaplin

[examples/tasarim_rijitlik.yaml](examples/tasarim_rijitlik.yaml): 5 kW, 1000 d/dk,
St 50 çeliği (Re = 295 MPa), hedef emniyet katsayısı 2, hedef rulman ömrü 20.000
saat, 2,0 kg dişli ve 1,5 kg kaplin.

| Büyüklük | Sonuç |
|---|---|
| Statik hesapla minimum çap | 16,54 mm |
| En düşük yorulma emniyet katsayısı | 6,295 (dişli feder yuvası, Ø30) |
| Rulmanlar (A / B) | 6005 / 6005, hesaplanan ömür 214.103 saat |
| Dişli federi / kaplin federi | 8×7×22 / 6×6×28 mm, form A |
| En büyük sehim | 22,48 µm (sağ uç), sınır 100 µm |
| Birinci kritik devir | 29.181 d/dk, n/n_kr = 0,0343 |
| Burulma | **Uyarı:** ortalama 0,0126, en büyük 0,0256 rad/m (Ø22 kademesi); önerilen sınır 0,005 rad/m |
| Milin hacmi / kütlesi | 191.154,0 mm³ / 1,5006 kg |
| Genel sonuç | **UYGUN** (2 uyarı, 4 not) |

Üretilen dosyalar: [PDF rapor](docs/ornek_rapor.pdf) · [STEP modeli](docs/ornek_mil.step)

![Rijitlik sekmesi: karar, özet tablo, kritik devirler ve sehim eğrisi](docs/arayuz_rijitlik.png)

### İki helis dişlili ara mil

[examples/ara_mil.yaml](examples/ara_mil.yaml): 5,5 kW, 400 d/dk, Re = 335 MPa, hedef emniyet
katsayısı 2, hedef rulman ömrü 20.000 saat. Güç 1. dişliden girer, 2. dişliden çıkar; helis açıları 12°.

![Kuvvet şeması: iki dişliye etkiyen Ft, Fr ve Fa, mile sol uçtan bakış](docs/ara_mil_kuvvetler.png)

| Büyüklük | Sonuç |
|---|---|
| Yatak tepkileri (A / B) | 1983,0 N / 3030,6 N; sabit yatak A ayrıca 465,2 N eksenel |
| Statik hesapla minimum çap | 23,37 mm |
| En düşük yorulma emniyet katsayısı | 3,190 (2. dişli feder yuvası, Ø35) |
| Rulmanlar (A / B) | 6206 / 6306, hesaplanan ömür 44.703 / 38.822 saat |
| Federler | iki dişlide de 10×8×40 mm, form A |
| En büyük sehim | 39,81 µm (yataklar arası), sınır 100 µm |
| Birinci kritik devir | 36.286 d/dk, n/n_kr = 0,0110 |
| Omuz kontrolü | **Not:** 1. dişlinin solunda, 2. dişlinin sağında ve A yatağının solunda omuz yok |
| Genel sonuç | **UYGUN** (1 uyarı, 2 not) |

Serbest yatak makaralı seçilirse B yatağı 6306 yerine NU 206 olur.

### Sıkı geçmeli helis dişli

[examples/siki_gecme.yaml](examples/siki_gecme.yaml): 22 kW, 960 d/dk, Re = 335 MPa, dur-kalk çalışma;
helis dişli mile sıkı geçmeyle, kaplin federle bağlanır.

![Sıkı geçmeli örnek: solda dişlinin ve kaplinin bağlantı girdileri, sağda parça listesi](docs/arayuz_gobek.png)

| Büyüklük | Sonuç |
|---|---|
| Yatak tepkileri (A / B) | 2086,1 N / 1859,1 N; sabit yatak A ayrıca 977,3 N eksenel |
| Statik hesapla minimum çap | 24,87 mm |
| En düşük yorulma emniyet katsayısı | 3,753 (dişli sıkı geçmesi, Ø42) |
| Rulmanlar (A / B) | 6306 / 6207, hesaplanan ömür 20.874 / 53.180 saat |
| Dişlinin sıkı geçmesi | H7/t6: kayma emniyeti 2,48; akma emniyeti göbekte 1,35, milde 2,33 |
| Göbeği takma | 242 °C'ye ısıtarak ya da 92,85 kN presleme kuvvetiyle |
| Kaplin federi | 8×7×70 mm, form A |
| En büyük sehim | 33,46 µm (sağ uç), sınır 90 µm |
| Birinci kritik devir | 33.010 d/dk, n/n_kr = 0,0291 |
| Genel sonuç | **UYGUN** (1 uyarı, 2 not) |

Üretilen dosya: [PDF rapor](docs/siki_gecme_rapor.pdf)

### Kamalı mil

[examples/kamali_mil.yaml](examples/kamali_mil.yaml): 15 kW, 730 d/dk, Re = 335 MPa, ters dönen çalışma;
düz dişli kamalı mile, kaplin federle bağlanır.

![Kamalı milin STEP modeli: solda sekiz kamalı kademe, sağ uçta kaplinin feder yuvası](docs/kamali_mil_model.png)

| Büyüklük | Sonuç |
|---|---|
| Kamalı mil profili | 8×36×42 (ISO 14), içten merkezleme |
| Kamalarda yan yüzey basıncı | 13,98 MPa, izin verilen 40 MPa |
| En düşük yorulma emniyet katsayısı | 2,385 (kaplin feder yuvası, Ø30) |
| Rulmanlar (A / B) | 6006 / 6007, hesaplanan ömür 22.242 / 40.130 saat |
| En büyük sehim | 38,10 µm (sağ uç), sınır 95 µm |
| Birinci kritik devir | 29.743 d/dk, n/n_kr = 0,0245 |
| Genel sonuç | **UYGUN** (1 uyarı, 2 not) |

Üretilen dosya: [STEP modeli](docs/kamali_mil.step)

<details>
<summary>Diğer ekran görüntüleri</summary>

| Hesap adımları | PDF ve STEP üretimi |
|---|---|
| ![Hesap adımları sekmesi](docs/arayuz_hesap.png) | ![Parça listesi ve indirme düğmeleri](docs/arayuz_pdf_step.png) |

| Uyarılar | YETERSİZ sonuç | Hatalı girdi |
|---|---|---|
| ![Uyarılar sekmesi](docs/arayuz_uyarilar.png) | ![Monte edilemeyen rulman](docs/arayuz_yetersiz.png) | ![Girdi hatası mesajı](docs/arayuz_hata.png) |

Grafikler sekmesi, ara mil:

![Ara milin kuvvet şeması; kesme, moment, tork ve eksenel kuvvet diyagramları; mil profili, Smith diyagramı ve sehim eğrileri](docs/arayuz_grafikler.png)

</details>

## Doğrulama

### Ders ve sınav sorularıyla karşılaştırma

Kaynaklardaki sorular programla çözülüp kaynaktaki cevaplarla karşılaştırıldı:
34 soruda 109 değer; en büyük fark %0,91.
Testlerde izin verilen sınır %1'dir ([tests/test_ders_sorulari.py](tests/test_ders_sorulari.py)).

<details>
<summary>Soru tablosu</summary>

| Kaynak | Soru | Karşılaştırılan büyüklük | En büyük fark (%) |
|---|---|---|---|
| Gediktaş | 3.5.1 | presleme kuvveti | 0,00 |
| Gediktaş | 3.5.2 | yüzey basıncı | 0,02 |
| Gediktaş | 3.5.3 | yüzey basıncı, kayma momenti, ısıtma sıcaklığı | 0,50 |
| Gediktaş | 3.5.4 | gerekli basınç, gerekli sıkılık, ısıtma sıcaklığı | 0,38 |
| Gediktaş | 3.5.10 | yüzey basıncı | 0,02 |
| Gediktaş | 3.7.2.10 | yan yüzey basıncı | 0,91 |
| Gediktaş | 4.1 | tork, Ft, Fr, yatak tepkileri, moment | 0,12 |
| Gediktaş | 4.2 | tork, Ft, Fr, moment, eğilme gerilmesi, kayma gerilmesi | 0,16 |
| Gediktaş | 4.3 | yatak tepkileri, moment | 0,02 |
| Gediktaş | 4.4 | yatak tepkileri, moment | 0,13 |
| Gediktaş | 4.5 | yatak tepkileri, moment | 0,09 |
| Gediktaş | 4.6 | yatak tepkileri, moment, çap | 0,11 |
| Gediktaş | 4.9 | çap | 0,02 |
| Gediktaş | 4.11 | yatak tepkileri, moment | 0,03 |
| Gediktaş | 4.12 | yatak tepkileri, moment | 0,06 |
| Gediktaş | 6.3.3 | yatak tepkileri, ömür oranı | 0,00 |
| Gediktaş | 6.3.6 | eşdeğer yük, ömür | 0,69 |
| Gediktaş | 6.3.19 | yatak tepkileri, gerekli C | 0,13 |
| Gediktaş | 6.3.20 | gerekli C | 0,08 |
| Gediktaş | 9.4 | yatak tepkileri, moment | 0,01 |
| Gediktaş | 9.6 | tork, Ft, Fr, yatak tepkileri | 0,04 |
| Gediktaş | 9.14 | yatak tepkileri | 0,20 |
| İTÜ Makina Elemanları I | final 14.01.2005, soru 6 | yatak tepkileri, gerekli C | 0,03 |
| İTÜ Makina Elemanları I | 2. yıliçi 19.12.2005, soru 5 | rijitlik, birinci kritik devir | 0,02 |
| İTÜ Makina Elemanları I | final 12.08.2011, soru 5 | gerekli C | 0,00 |
| İTÜ Makina Elemanları I | final 07.08.2009, soru 5 | ömür | 0,00 |
| İTÜ Makina Elemanları I | çözümlü soru, kren tekeri | gerekli basınç, gerekli sıkılık, göbeğin kaldırdığı basınç, ısıtma sıcaklığı | 0,27 |
| İTÜ Makina Elemanları I | çözümlü soru, küçük dişli | tork, gerekli basınç, gerekli sıkılık | 0,10 |
| İTÜ Mekanik Titreşimler | 1. vize, soru 9 | birinci kritik devir | 0,11 |
| İTÜ Mekanik Titreşimler | 2. vize 09.12.2013, soru 1 | birinci kritik devir | 0,00 |
| İTÜ Mekanik Titreşimler | 1. vize, soru 3 | rijitlik, doğal frekans | 0,09 |
| İTÜ Mekanik Titreşimler | 1. vize, soru 8 | rijitlik, doğal frekans | 0,10 |
| Mukavemet 2 | kademeli mil | dönme açısı | 0,04 |
| Mukavemet 2 | dört torklu mil | tork, kayma gerilmesi | 0,03 |

</details>

Kaynaklar: Gediktaş ve diğ., *Makina Elemanları Problemleri*; İTÜ Makina Elemanları I
ve Mekanik Titreşimler sınavları; Mukavemet 2 ders örnekleri.

Kaynaklar basit kiriş formülünü kullandığı için rijitlik soruları kayma etkisi kapalıyken
çözülür. Yorulma emniyet katsayısı, feder boyu ve eğim bu karşılaştırmada yoktur; onlar
aşağıdaki testlerle denetlenir. Değişken burulma için kaynaklarda çözülmüş soru
bulunamadı; formül bağımsız bir hesapla denetlendi.

### Üç boyutlu hesapla karşılaştırma

Kayma etkisi, ayrı yapılmış bir üç boyutlu doğrusal elastisite hesabıyla karşılaştırıldı:
düz Ø30 mm mil, ortada 1000 N ve 2 kg, yataklar arası uzaklık l, yatakların dışında 15'er mm uç.
Hesapta geometri eksenel simetrik, yük birinci harmonik olarak alındı; çözücü bu depoda yoktur.

| l/d | Sehim, kayma kapalı [µm] | Sehim, kayma açık [µm] | Sehim, 3B [µm] | n_kr1, kayma kapalı [d/dk] | n_kr1, kayma açık [d/dk] | n_kr1, 3B [d/dk] |
|---|---|---|---|---|---|---|
| 3 | 1,819 | 2,262 | 2,244 | 149.039 | 133.716 | 134.230 |
| 4 | 4,311 | 4,903 | 4,879 | 95.235 | 89.309 | 89.519 |
| 6 | 14,551 | 15,438 | 15,402 | 50.167 | 48.699 | 48.753 |
| 10 | 67,367 | 68,846 | 68,784 | 21.936 | 21.697 | 21.706 |

Kayma etkisi açıkken fark sehimde %1'den, birinci kritik devirde %0,5'ten azdır. Basit kiriş
teorisi l/d = 3 için sehmi %19 düşük, kritik devri %11 yüksek verir.

### İkinci programla karşılaştırma

Aynı yöntem ayrı bir programda ikinci kez yazıldı ve rastgele üretilen 8.956 milde sonuçlar
karşılaştırıldı: kuvvetler, iç kuvvetler, çap, otomatik βk, yorulma emniyeti, rulman ve feder seçimi,
sıkı geçme, kamalı mil, montaj, omuz kontrolü, sehim, eğim, ilk üç kritik devir, burulma ve genel
sonuç. Kararlar ve seçilen parçalar hep aynı çıktı, sayılardaki fark %0,1'in altında kaldı. İkinci
program bu depoda yoktur.

### Testler

- Tepkiler, gerilmeler, emniyet katsayıları, rulman ömrü, feder boyları ve eğim,
  önceden belirlenmiş beklenen değerlerle %0,1 bağıl toleransla karşılaştırılır.
- Sehim ve kritik devir, düz mil için kitap formülleriyle ayrıca karşılaştırılır;
  eleman boyu yarıya indirildiğinde sonuç %0,01'den az değişir.
- Kuvvet ve moment dengesi iki düzlemde ayrıca denetlenir. Mil aynalanınca ya da uçtan uca
  çevrilince sonuçlar da aynı biçimde değişir; yükler ayrı ayrı çözülüp toplanınca aynı sonuç çıkar.
- Rapordaki sayısal hesap satırları ayrıştırılıp yeniden hesaplanır; fark, yazılan sayıların
  yuvarlanmasını aşamaz. Sonuç tabloları hücre hücre denetlenir.
- Grafiklerdeki okların yönü hesaplanan kuvvetlerle karşılaştırılır, yazıların üst üste binmediği
  denetlenir.
- Sıkı geçmedeki yüzey basıncı, göbek ile milin yer değiştirmelerinden ayrıca denetlenir.
- STEP modelinin hacmi analitik hesapla karşılaştırılır; dosya yeniden okunarak kontrol edilir.
- Hatalı girdi, YETERSİZ sonuç, PDF içeriği ve arayüz davranışı da test edilir.
- Testler her yüklemede GitHub Actions ile çalışır (Python 3.13, Ubuntu).

```bash
python -m pytest
```

Testler hesapların seçilen yönteme uyduğunu gösterir; sonuçlar deneyle
karşılaştırılmamıştır. Üç boyutlu karşılaştırma yalnız düz milin sehmi ve birinci kritik
devri için yapılmıştır; kademeli mil, eğim ve gerilmeler için yapılmamıştır.

## Sınırlar

**Hesap**
- Milde tam iki eleman vardır; öbür yükler ek kuvvet olarak girilir.
- Burkulma kontrol edilmez, eksenel kuvvetin sehme etkisi hesaba katılmaz.
- Burulma türü seçilmezse burulma sabit kabul edilir. Değişken burulmada eğilme ve burulma
  genliklerinin aynı anda etkidiği, çevrim sayısının sınırsız olduğu varsayılır.
- Elle girilen βk hem eğilme hem burulma genliğine uygulanır; otomatik βk'de ikisi ayrıdır.
- Otomatik βk yalnız kademe, feder yuvası, sıkı geçme ve kamalı mil için vardır; segman yuvası ve
  delik gibi çentiklerde βk'yi kullanıcı girer. Kamalı milde göbeğin kenar etkisini ve kama çıkışını
  içermez.
- Sıkı geçmede göbek düz halka sayılır; radyal kuvvetin ve devrilme momentinin yüzey basıncına
  etkisi hesaplanmaz.
- Kamalı kademe iç çaplı düz mil sayılır; bu yüzden gerçek sehim hesaplanandan biraz küçük, kritik
  devir biraz büyüktür.
- Rijitlik hesabında yataklar rijit alınır. Gerçek yataklar esnektir; bu yüzden
  gerçek kritik devir hesaplanandan düşük, gerçek sehim daha büyüktür.
- Kritik devirde jiroskopik etki yoktur ve yalnız ilk üç mod kontrol edilir.
- Feder yuvası ve göbeklerin rijitliğe etkisi ihmal edilir.
- Kaplinin yalnızca tork ilettiği kabul edilir. Ağırlıklar ihmal edilir; önemliyse ek kuvvet olarak
  girilebilir.
- Makaralı rulman yalnız NU tipidir ve yalnız serbest yatakta kullanılır.
- Omuz kontrolü yalnız kademe çaplarına bakar; omuz yüksekliği, segman ve somun hesaplanmaz.
- Sıkı geçme dışındaki geçme toleransları kontrol edilmez.

**Arayüz**
- Ondalık ayırıcı virgül ya da nokta olabilir (7,5 = 7.5); binlik ayırıcı
  kullanılmaz. "20.000" yazılırsa 20 okunur ve hemen altında uyarı çıkar.
- Özel rulman kataloğu yalnızca komut satırında kullanılabilir.

## Yöntem ve varsayımlar

Formüller, girdi alanları, kontroller ve tüm varsayımlar:
**[docs/yontem.md](docs/yontem.md)**

| Konum | İçerik |
|---|---|
| `shaft_sizing/` | Hesap, girdi okuma, rapor, çizim ve STEP modülleri |
| `app.py` | Streamlit arayüzü; hesap yapmaz |
| `examples/` | Örnek tasarım dosyaları |
| `tests/` | Testler |

## English summary

A Python tool for sizing two-bearing stepped shafts that carry exactly two elements (spur or helical
gears, belt pulleys, couplings) plus optional extra forces. It resolves the loads in two planes,
including the axial force and its moment, and covers static (von Mises) and fatigue (Smith diagram)
checks with constant, pulsating or reversing torque; notch factors are entered by hand or calculated
per DIN 743-2. It selects deep groove ball bearings (optionally an NU cylindrical roller bearing at
the floating end) and sizes the shaft-hub connections: parallel keys, interference fits (H7/r6 to
H7/z6) and straight-sided splines per ISO 14. It checks assembly and whether each axial force has a
shaft shoulder to rest on, and optionally checks stiffness (deflection, slope, first three critical
speeds, twist) using Timoshenko beam elements. For plain shafts with l/d from 3 to 10, the results
agree with a separate 3D linear elasticity calculation within 1% for deflection and 0.5% for the
first critical speed. A separately written second program gave the same decisions, and values within
0.1%, on 8,956 random shafts. The tool has a Streamlit interface and a command line, and exports a
PDF calculation report and a STEP model. The interface and reports are in Turkish. Bearings are
treated as rigid; gyroscopic effects, buckling and the effect of the axial force on deflection are
ignored; shoulder height, retaining rings and nuts are not sized. For educational use only: real
designs must be checked by a qualified engineer.
Developed with the help of AI (Claude).

## Hazırlayan ve lisans

Hazırlayan: Samet Timur Sarıhan, İTÜ Makina Mühendisliği öğrencisi

Kod, yapay zekâ (Claude) desteğiyle geliştirildi.

Lisans: [MIT](LICENSE)
