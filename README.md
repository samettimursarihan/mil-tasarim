# Mil Boyutlandırma Aracı

[![Testler](https://github.com/samettimursarihan/mil-tasarim/actions/workflows/testler.yml/badge.svg)](https://github.com/samettimursarihan/mil-tasarim/actions/workflows/testler.yml)

Bir düz dişli ve bir kaplin taşıyan, iki yataklı kademeli milleri boyutlandıran
Python programı. Statik ve yorulma hesabını yapar, rulman ve feder seçer, montajı
kontrol eder, sehim ve kritik devri hesaplar; sonucu adım adım gösterir, PDF rapor ve STEP modeli üretir.

![Arayüz: girdiler solda, genel sonuç ve kritik kesit tablosu sağda](docs/arayuz_ozet.png)

> **Uyarı:** Eğitim amaçlıdır; gerçek tasarımda yetkili mühendis kontrolü gerekir.

## Özellikler

- **Statik hesap:** yatak tepkileri, kesme, moment ve tork diyagramları, von Mises'e göre minimum çap
- **Yorulma:** kritik kesitlerde Smith diyagramıyla emniyet katsayısı ve gerekli çap
- **Rulman seçimi:** hedef ömre göre katalogdan sabit bilyalı rulman, statik emniyet kontrolü
- **Feder seçimi:** standart kesit ve boy, ezilme ve kesme kontrolü
- **Montaj ve çakışma kontrolü:** her parçanın hangi uçtan takılabildiği
- **Rijitlik (isteğe bağlı):** sehim ve eğim, ilk üç kritik devir, burulma açısı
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
python -m shaft_sizing examples/tasarim_cad.yaml --pdf --step
```

## Örnek sonuç

[examples/tasarim_cad.yaml](examples/tasarim_cad.yaml): 5 kW, 1000 d/dk, St 50
çeliği (Re = 295 MPa), hedef emniyet katsayısı 2, hedef rulman ömrü 20.000 saat.

| Büyüklük | Sonuç |
|---|---|
| Statik hesapla minimum çap | 16,54 mm |
| En düşük yorulma emniyet katsayısı | 6,295 (dişli feder yuvası, Ø30) |
| Rulmanlar (A / B) | 6005 / 6005, hesaplanan ömür 214.103 saat |
| Dişli federi / kaplin federi | 8×7×22 / 6×6×28 mm, form A |
| Milin kütlesi | 1,5006 kg |
| Genel sonuç | **UYGUN** (1 uyarı, 4 not) |

Üretilen dosyalar: [PDF rapor](docs/ornek_rapor.pdf) · [STEP modeli](docs/ornek_mil.step)

### Rijitlik

[examples/tasarim_rijitlik.yaml](examples/tasarim_rijitlik.yaml): aynı mil, 2,0 kg
dişli ve 1,5 kg kaplin ile.

| Büyüklük | Sonuç | Sınır |
|---|---|---|
| En büyük sehim | 22,40 µm (sağ uç) | 100 µm |
| En büyük eğim | 2,879·10⁻⁴ rad (A yatağı) | 0,001 rad |
| Kritik devirler | 29.729 / 56.217 / 398.260 d/dk | n/n_kr 0,85–1,25 dışında |
| En büyük burulma | 0,0256 rad/m (Ø22 kademesi) | 0,005 rad/m, aşılıyor (yalnız uyarı) |

![Rijitlik sekmesi: karar, özet tablo ve kritik devirler](docs/arayuz_rijitlik.png)

### Grafikler

![Kesme, moment ve tork diyagramları, mil profili ve Smith diyagramı](docs/arayuz_grafikler.png)

<details>
<summary>Diğer ekran görüntüleri</summary>

| Hesap adımları | PDF ve STEP üretimi |
|---|---|
| ![Hesap adımları sekmesi](docs/arayuz_hesap.png) | ![Parça listesi ve indirme düğmeleri](docs/arayuz_pdf_step.png) |

| Uyarılar | YETERSİZ sonuç | Hatalı girdi |
|---|---|---|
| ![Uyarılar sekmesi](docs/arayuz_uyarilar.png) | ![Monte edilemeyen rulman](docs/arayuz_yetersiz.png) | ![Girdi hatası mesajı](docs/arayuz_hata.png) |

</details>

## Doğrulama yöntemi

- Tepkiler, gerilmeler, emniyet katsayıları, rulman ömrü ve feder boyları,
  önceden belirlenmiş beklenen değerlerle %0,1 bağıl toleransla karşılaştırılır.
- Sehim ve kritik devir, düz mil için kitap formülleriyle ayrıca karşılaştırılır;
  eleman boyu yarıya indirildiğinde sonuç %0,01'den az değişir.
- Kuvvet ve moment dengesi iki düzlemde ayrıca denetlenir.
- STEP modelinin hacmi analitik hesapla karşılaştırılır; dosya yeniden okunarak kontrol edilir.
- Hatalı girdi, YETERSİZ sonuç, PDF içeriği ve arayüz davranışı da test edilir.
- Testler her yüklemede GitHub Actions ile çalışır (Python 3.13, Ubuntu).

```bash
python -m pytest
```

Testler hesapların seçilen yönteme uyduğunu gösterir; sonuçlar deneyle ya da
sonlu elemanlar analiziyle karşılaştırılmamıştır.

## Sınırlar

**Hesap**
- Eksenel yük hesaplanmaz.
- Rijitlik hesabında yataklar rijit alınır. Gerçek yataklar esnektir; bu yüzden
  gerçek kritik devir hesaplanandan düşük, gerçek sehim daha büyüktür.
- Kritik devirde jiroskopik etki yoktur ve yalnız ilk üç mod kontrol edilir.
- Feder yuvası ve göbeklerin rijitliğe etkisi ihmal edilir.
- Tek düz dişli desteklenir.
- Kaplinin yalnızca tork ilettiği kabul edilir; ağırlıklar ihmal edilir.
- Rulmanların eksenel tespiti ve geçme toleransları kontrol edilmez.
- βk değerlerini kullanıcı girer; program yuvarlatmadan βk hesaplamaz.

**Arayüz**
- Girdi tablolarında ondalık ayırıcı noktadır (1.5); sonuçlarda virgül kullanılır.
- Silinen sayı alanı yüklenen değere döner.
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

A Python tool for sizing two-bearing stepped shafts that carry one spur gear and
one coupling. It covers static (von Mises) and fatigue (Smith diagram) checks,
deep groove ball bearing and parallel key selection, assembly checks, and optional
stiffness checks (deflection, slope, first three critical speeds, twist). It has a
Streamlit interface and a command line, and exports a PDF calculation report and a
STEP model. The interface and reports are in Turkish. Bearings are
treated as rigid, gyroscopic effects are ignored, and axial loads are not covered. For educational use only: real designs must be
checked by a qualified engineer. Developed with the help of AI (Claude).

## Hazırlayan ve lisans

Hazırlayan: Samet Timur Sarıhan, İTÜ Makina Mühendisliği öğrencisi

Kod, yapay zekâ (Claude) desteğiyle geliştirildi.

Lisans: [MIT](LICENSE)
