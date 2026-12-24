# Yöntem, Girdiler ve Varsayımlar

Bu belge hesap yöntemini, girdi alanlarını ve varsayımları ayrıntılı anlatır.
Kısa tanıtım için [README](../README.md) dosyasına bakın. Komutlar projenin ana
klasöründe çalıştırılır.

- [1. Aşama – Statik hesap](#1-aşama--statik-hesap)
- [2. Aşama – Kademeli mil ve yorulma](#2-aşama--kademeli-mil-ve-yorulma)
- [3. Aşama – Rulman ve feder seçimi](#3-aşama--rulman-ve-feder-seçimi)
- [4. Aşama – PDF hesap raporu ve STEP modeli](#4-aşama--pdf-hesap-raporu-ve-step-modeli)
- [5. Aşama – Rijitlik](#5-aşama--rijitlik-sehim-eğim-kritik-devir-ve-burulma)
- [Arayüz](#arayüz)

## 1. Aşama – Statik Hesap

Düz dişli ve kaplin taşıyan, iki yataklı bir milin statik yükler altında
minimum dolu çapını von Mises kriterine göre hesaplar. Her adımı terminale
yazar; kesme, moment ve tork diyagramlarını PNG olarak kaydeder. İstenirse PDF
hesap raporu ve milin STEP modelini de üretir (4. aşama). Aynı hesaplar
tarayıcıdaki [arayüzden](#arayüz) de yapılabilir.

### Kurulum ve kullanım

```bash
pip install -r requirements.txt
python -m shaft_sizing examples/ornek.yaml              # PNG: cikti/ornek_diyagramlar.png
python -m shaft_sizing girdi.yaml --output-dir sonuclar
python -m pytest -v
```

### Girdi dosyası (YAML)

| Alan | Açıklama | Birim |
|---|---|---|
| `power_kw` | İletilen güç | kW |
| `speed_rpm` | Devir | d/dk |
| `bearings.a_mm`, `bearings.b_mm` | Yatak konumları | mm |
| `gear.x_mm` | Dişli konumu | mm |
| `gear.pitch_diameter_mm` | Taksimat çapı | mm |
| `gear.pressure_angle_deg` | Kavrama açısı (0°–45°) | ° |
| `coupling.x_mm` | Kaplin konumu | mm |
| `material.yield_strength_mpa` | Akma dayanımı Re | MPa |
| `safety_factor` | Emniyet katsayısı S (≥ 1) | – |

Örnek: [examples/ornek.yaml](../examples/ornek.yaml). Eksik, bilinmeyen veya
geçersiz bir alan olduğunda program Türkçe bir hata mesajı verir ve 1 çıkış
koduyla durur. YAML dosyasında ondalık ayırıcı noktadır.

A her zaman soldaki yataktır. A yatağı B'nin sağında girilirse iki konum yer
değiştirir; terminalde, PDF'te ve arayüzde "Yataklar soldan sağa sıralandı" notu çıkar.

### Modüller

| Modül | Görev |
|---|---|
| `shaft_sizing/models.py` | Veri sınıfları (SI birimleri) |
| `shaft_sizing/input_loader.py` | YAML okuma, doğrulama, SI'ya çevirme |
| `shaft_sizing/calculations.py` | Hesaplar (ekrana yazmaz, çizim yapmaz) |
| `shaft_sizing/report.py` | Terminal raporu |
| `shaft_sizing/plotting.py` | Diyagramlar (PNG) |

Hesap fonksiyonları (`solve_reactions`, `compute_distributions`,
`analyze_loads`) radyal kuvvetleri ve torkları liste olarak alır. YAML ise
şimdilik tek dişli ve tek kaplin kabul eder.

### Hesap yöntemi

1. ω = 2πn/60, T = P/ω
2. Ft = 2T/d, Fr = Ft·tan α
3. Düşey (Fr) ve yatay (Ft) düzlemde ayrı ayrı denge:
   R_B = −Σ F_i·(x_i − x_A)/(x_B − x_A), R_A = −Σ F_i − R_B.
   Bileşke tepki R = √(R_y² + R_z²).
4. V(x) = Σ F_i (soldaki kuvvetler), M(x) = Σ F_i·(x − x_i), M = √(M_y² + M_z²).
   İç tork T(x), kesitin sağındaki dış torkların toplamıdır.
5. σ_eş = 16/(πd³)·√(4M² + 3T²) ≤ Re/S, buradan
   d_min = [16·S/(π·Re)·√(4M² + 3T²)]^(1/3).

Süreksizlik noktalarında (yataklar, dişli, kaplin) kesme kuvveti ve tork hem
sol (x⁻) hem sağ (x⁺) limitle hesaplanır. Kritik kesit, √(4M² + 3T²) ifadesinin
en büyük olduğu yerdir ve x⁻ ile x⁺ ayrı ayrı değerlendirilir. Diyagramlardaki
sıçramalar dikey çizgi olarak görünür.

### Varsayımlar

- Kuvvetler ve tork, iletilen en büyük torka göre hesaplanır. 1. aşama yorulmayı hesaba
  katmaz; eğilmenin ve burulmanın değişmesi 2. aşamadadır. Darbe ve titreşim incelenmez.
- Yataklar basit mesnettir (mafsal): radyal kuvvet taşır, moment taşımaz. Eksenel yük yoktur.
- Mil, dişli ve kaplin ağırlıkları ihmal edilir.
- Dişli kuvvetleri taksimat dairesine etkiyen tekil kuvvetlerdir. Ft yatay
  düzlemde, Fr düşey düzlemdedir. Kuvvetlerin yönü (işareti) tepki ve
  momentlerin büyüklüğünü değiştirmez.
- Kaplin yalnızca tork iletir; radyal kuvvet veya eğilme momenti oluşturmaz.
- Tork, dişli ile kaplin arasında sabittir; bu aralığın dışında sıfırdır.
  Kayıplar ihmal edilir.
- Mil boyunca kesit sabittir; mil dolu ve dairesel kesitlidir. Kademe, kama
  yuvası gibi çentik etkileri yoktur (gerilme yığılma katsayısı 1).
- Enine kesme kuvvetinin oluşturduğu kayma gerilmesi ihmal edilir; yalnızca
  eğilme ve burulma gerilmeleri hesaba katılır.
- Mil uçları, girdideki en dış elemanların (yatak, dişli, kaplin) konumlarıdır.
- Malzeme sünektir. Emniyetli gerilme Re/S olarak alınır.

---

## 2. Aşama – Kademeli Mil ve Yorulma

YAML'a isteğe bağlı bir `fatigue` bloğu eklenince, 1. aşama raporundan sonra
kritik kesitlerde yorulma ve akma kontrolü yapılır. Bu blok yoksa yalnızca
1. aşama çalışır ([examples/ornek.yaml](../examples/ornek.yaml) değişmeden
çalışmaya devam eder).

```bash
python -m shaft_sizing examples/kademeli.yaml
# PNG: cikti/kademeli_diyagramlar.png, cikti/kademeli_profil.png, cikti/kademeli_smith.png
```

### `fatigue` bloğu

| Alan | Açıklama | Birim |
|---|---|---|
| `material.fatigue_strength_mpa` | σ_eD, eğilme tam değişken sürekli mukavemet | MPa |
| `material.bending_yield_mpa` | σ_eAk, eğilme akma sınırı | MPa |
| `material.tensile_strength_mpa` | Rm | MPa |
| `material.shear_allowable_mpa` | τ_em, ön çap için | MPa |
| `torque_ratio` | Burulma oranı R = Tmin/Tmax, −1 ile 1 arası: 1 sabit, 0 dur-kalk (0 ile T arası), −1 ters dönen (−T ile +T arası). İsteğe bağlı, varsayılan 1. T iletilen (en büyük) torktur | – |
| `surface` | çok ince parlatılmış, parlatılmış, taşlanmış, ince talaş, kaba talaş, tufallı (ASCII yazım da olur: `ince_talas`) | – |
| `steps[]` | `start_mm`, `end_mm`, `diameter_mm` | mm |
| `sections[]` | `name`, `x_mm`, `notch` ve ya `beta_k` ya da `alpha_k` + `eta_k` | – |

Re ikinci kez girilmez; 1. aşamadaki `material.yield_strength_mpa` kullanılır.

**Girdi kontrolleri**
- Kademeler arasında boşluk ya da çakışma olamaz. Kademeler yatakları,
  dişliyi, kaplini ve tüm kritik kesitleri kapsamalıdır.
- σ_eD < σ_eAk ve Re ≤ Rm olmalıdır.
- `torque_ratio` −1 ile 1 arasında bir sayı olmalıdır.
- βk ≥ 1, αk ≥ 1, 0 ≤ ηk ≤ 1 olmalıdır. Bir kesitte βk ile αk/ηk birlikte verilemez.
- Bilinmeyen bir yüzey adı girilirse geçerli adlar listelenir.

### Hesap

1. Ön çap (yalnızca burulma, bilgi amaçlı): d = [16T/(π·τ_em)]^(1/3)
2. Her kesitte M ve T, 1. aşamadaki yük dağılımından alınır.
   - Kesit bir kademe geçişindeyse iki çaptan küçüğü kullanılır.
   - Tork kesitte sıçrama yapıyorsa x⁻ ve x⁺ ayrı ayrı hesaplanır. Emniyet
     katsayısı küçük olan taraf rapora esas alınır; gerekli çap iki tarafın büyüğüdür.
3. Gerilmeler: σ_eg = 32M/(πd³), τ = 16T/(πd³). Burulma, R = Tmin/Tmax oranına göre ortalama
   ve genliğe ayrılır: τ_bd = τ(1 + R)/2, τ_bg = τ(1 − R)/2.
4. Eşdeğer gerilmeler: ortalama σ_vm = √3·τ_bd, genlik σ_vg = √(σ_eg² + 3τ_bg²).
   R = 1 iken σ_vm = √3·τ ve σ_vg = σ_eg olur.
5. Smith: σ_ed' = min[σ_eD − σ_vm(1 − tan36°), σ_eAk − σ_vm]. σ_vg > 0 ve σ_ed' ≤ 0 ise kesit yetersizdir.
6. S_yorulma = σ_ed'·b0·b1/(βk·σ_vg). σ_vg = 0 ise S = ∞ olur ve raporda "yorulma yok" yazar.
7. S_akma = Re/√(σ_eg² + 3τ²). Akma kontrolü her zaman tam torkla yapılır; R'ye bağlı değildir.
8. Gerekli çap: S_yorulma ≥ S ve S_akma ≥ S koşullarını birlikte sağlayan en
   küçük çaptır. b0 çapla değiştiği için sayısal olarak bulunur (1 mm–2 m
   arasında logaritmik tarama, ardından ikiye bölme). Mevcut çap bu değerle
   karşılaştırılarak UYGUN / YETERSİZ kararı verilir.

**Sıfır toleransı:** |M| < 1e-9·M_max ise M = 0, |T| < 1e-9·T ise T = 0
sayılır. İkisi de sıfırsa kesit "YÜKSÜZ" olarak raporlanır ve gerekli çap aranmaz.

**Kapsam uyarısı:** Aşağıdaki konumlar kritik kesitler listesinde yoksa
raporun sonunda belirgin bir uyarı çıkar:
- 1. aşamada bulunan kritik kesit,
- M_max'ın olduğu kesit,
- çapın değiştiği her kademe geçişi,
- burulma değişkense (R ≠ 1) dişlinin ve kaplinin konumu; buralarda moment olmasa da yorulma vardır.

Bu durumda genel sonuç "UYGUN (eksik kesit var)" (ya da "YETERSİZ (eksik kesit
var)") olarak yazılır.

**Tablolar:** b0 çapa (10–120 mm), b1 ise yüzeye ve Rm'ye (300–1000 MPa) göre
doğrusal interpolasyonla bulunur. Değer tablonun dışındaysa uçtaki değer
kullanılır ve raporda uyarı verilir. Bu, gerekli çap aranırken 10 mm'nin
altına inildiğinde de geçerlidir.

### 2. aşama varsayımları

- Dönen milde eğilme gerilmesi tam değişkendir (genlik σ_eg, ortalama 0). Smith
  diyagramındaki ortalama gerilme σ_vm yalnızca burulmadan gelir.
- Burulma türü girilmezse burulma sabit kabul edilir (R = 1). Mil sık ters dönüyor ya da
  dur-kalk çalışıyorsa `torque_ratio` değiştirilmelidir; yoksa gerçek emniyet
  hesaplanandan düşük olur.
- Ortalama ve genlik gerilmeleri ayrı eşdeğer gerilmelerde toplanır (V. Temiz, Miller ve
  Akslar). Eğilme ve burulma genliklerinin aynı anda etkidiği kabul edilir.
- Çevrim sayısı sınırsızdır (sonsuz ömür). Seyrek dur-kalkta R = 0 güvenli tarafta kalır.
- Smith diyagramının üst sınırı σ_eD + σ_m·tan36° doğrusudur ve σ_eAk'de kesilir.
  Basınç tarafı ve negatif ortalama gerilme incelenmez.
- βk yalnızca genliğe (σ_vg) uygulanır; tek βk hem eğilme hem burulma genliği için
  kullanılır. Ortalama gerilmeye ve akma kontrolüne uygulanmaz.
- b0 ve b1 yalnızca yorulma dayanımını düşürür. Akma kontrolünde Re doğrudan kullanılır.
- Kademe geçişinde gerilme hesabı küçük çapla yapılır. Geçişin geometrisi
  (yarıçap, çap oranı) yalnızca kullanıcının verdiği βk ile hesaba girer.
- Feder yuvası gibi çentiklerde kesitin zayıflaması ayrıca hesaplanmaz; etkisi βk içindedir.
- τ_em yalnızca ön çap için kullanılır. Ön çap karar vermez, bilgi amaçlıdır.
- Kesme kuvvetinin oluşturduğu kayma gerilmesi ihmal edilir.
- Kapsam kontrolünde konumlar 1e-6 mm toleransla karşılaştırılır. Kademe
  geçişi olarak yalnızca çapın değiştiği sınırlar sayılır.
- Hedef emniyet katsayısı, 1. aşamadaki `safety_factor` değeridir.

---

## 3. Aşama – Rulman ve Feder Seçimi

`bearings_design` ve `keys` blokları isteğe bağlıdır. İkisi de kademeli mil
tanımına (`fatigue.steps`) ihtiyaç duyar; `fatigue` bloğu yoksa program
anlaşılır bir hata verir. 1. ve 2. aşama örnekleri değişmeden çalışır.

```bash
python -m shaft_sizing examples/tasarim.yaml
# PNG: cikti/tasarim_diyagramlar.png, cikti/tasarim_profil.png, cikti/tasarim_smith.png
```

### Girdiler

```yaml
bearings_design:
  life_hours: 20000          # hedef ömür Lh [saat]
  catalog: katalog.yaml      # isteğe bağlı; yol girdi dosyasına göre. Yoksa shaft_sizing/data/bearing_catalog.yaml
keys:
  - {name: Dişli federi, location: gear, hub_width_mm: 40, form: A,
     p_shaft_allow_mpa: 100, p_hub_allow_mpa: 80, tau_allow_mpa: 60}
```

Katalog YAML'ında her rulman için `name`, `d_mm`, `D_mm`, `B_mm`, `C_kn` ve
`C0_kn` alanları bulunur. Her yere (dişli ya da kaplin) en fazla bir feder tanımlanabilir.

### Rulman seçimi

1. F, yatağın bileşke tepkisidir (1. aşama). İç çap, yatağın oturduğu kademenin çapıdır.
2. L = 60·n·Lh/10⁶ [milyon devir], C_gerekli = F·L^(1/3).
3. Adaylar şu koşulları birlikte sağlamalıdır: iç çap uyuyor, C ≥ C_gerekli,
   rulman genişliği kademeye sığıyor. Sığma koşulu: rulman yatak konumuna
   ortalanır ve tek bir kademenin içinde kalır. Adaylar arasından dış çapı en
   küçük olan seçilir (eşitlikte C'si büyük olan).
4. Seçilen rulman için gerçek ömür Lh = (C/F)³·10⁶/(60n) ve s0 = C0/F
   hesaplanır. s0 < 1 ise sonuç YETERSİZ olur.
5. F = 0 ise yatak yüksüz sayılır: C_gerekli = 0, ömür ve s0 sonsuzdur. Yine
   de sığan rulmanlar arasından dış çapı en küçük olan seçilir.

### Feder seçimi

1. d, elemanın oturduğu kademenin çapıdır. Kesit tablosu alt < d ≤ üst kuralıyla seçilir.
   Boy sınırları Lmin ve Lmax DIN 6885-1'dendir.
2. Gerekli taşıyıcı boy l, şu üçünün en büyüğüdür: 2T/(d·t1·p_mil),
   2T/(d·t2·p_göbek), 2T/(d·b·τ). Tork olarak tam T kullanılır.
3. Toplam boy: form A için L = l + b, form B için L = l. L tablodaki Lmin'in
   altındaysa Lmin'e yükseltilir, sonra üstündeki ilk standart boya yuvarlanır.
4. Kontroller: L ≤ Lmax ve L < göbek genişliği olmalı. Göbek ve feder elemana
   ortalanır ve ikisi de tek bir kademenin içinde kalmalı. Seçilen boy için
   gerçek p ve τ, taşıyıcı boy l = L − b (form A) ya da l = L (form B) ile raporlanır.
5. Feder takılan yer kritik kesitler listesinde yoksa kapsam uyarısına eklenir.

### Montaj ve çakışma

- **Montaj:** Her rulman, dişli ve kaplin milin en az bir ucundan yerine
  takılabilmelidir. Elemanın oturduğu kademeden mil ucuna kadar o taraftaki
  hiçbir kademe çapı oturma çapından büyük olmamalıdır. İki taraf da
  engelliyse sonuç YETERSİZ olur ("monte edilemez"). Raporda ve parça
  listesinde her elemanın takılabildiği uç yazılır (sol / sağ / iki uçtan).
  Monte edilemeyen elemanın parça listesindeki durumu da YETERSİZ olur. Rulmanın
  hesap adımlarında "Seçim sonucu: UYGUN; montaj: YETERSİZ" gibi iki sonuç ayrı yazılır.
- **Çakışma:** Rulman genişlikleri ve göbek genişlikleri mil ekseni boyunca
  üst üste binmemelidir. Binerse YETERSİZ olur ve çakışan iki eleman yazılır.
  Uç uca değmek serbesttir.
- Sığma ve çakışma karşılaştırmalarında 1e-9 m tolerans kullanılır. Örneğin
  kademe sınırına tam değen bir göbek sığar sayılır.

### Hata mı, YETERSİZ mi?

| Durum | Sonuç |
|---|---|
| Kademe çapı katalogda yok (mevcut iç çaplar listelenir) | Hata |
| Kademe çapı feder tablosunun dışında (≤ 12 veya > 50 mm) | Hata |
| Göbek kademeye sığmıyor; yatak ya da eleman tam kademe geçişinde | Hata |
| Uygun rulman yok (C yetmiyor ya da kademeye sığmıyor), s0 < 1 | YETERSİZ |
| Feder boyu Lmax'ı ya da göbek genişliğini aşıyor | YETERSİZ |
| Eleman monte edilemiyor; rulman ve göbek çakışıyor | YETERSİZ |

**Genel sonuç:** Yorulma kesitleri, rulmanlar, federler, montaj ve çakışma
kontrollerinden herhangi biri YETERSİZ ise genel sonuç da YETERSİZ olur. Eksik
kesit varsa "(eksik kesit var)" eki yazılır.

### 3. aşama varsayımları

- **Eksenel yük yoktur.** Rulmanlar yalnızca radyal yük taşır (P = F).
- **Rulmanların eksenel tespiti kontrol edilmez.** Sabit ve serbest yatak
  düzeni, segman ve omuz yüksekliği incelenmez.
- Ömür L10'dur (güvenilirlik %90). a1, a23 gibi düzeltme katsayıları ve
  işletme faktörü kullanılmaz. Devir sabittir.
- Rulman ve göbek, ait oldukları elemanın konumuna ortalanır.
- Feder tam torku iletir ve yükün yan yüzeylere düzgün yayıldığı kabul edilir.
  Feder yuvasının mil mukavemetine etkisi 2. aşamadaki βk ile hesaba girer.
- Feder hesabı burulma türünden etkilenmez. Burulma değişkense (R ≠ 1) emniyet değerleri
  (p_mil, p_göbek, τ) değişken yüke göre girilmelidir; program bunu not olarak yazar.
- Montaj kontrolünde yalnızca kademe çapları dikkate alınır. Geçme toleransları,
  segman yuvaları ve diğer elemanların montaj sırası hesaba katılmaz. Çapı
  oturma çapına eşit olan bir kademe montaja engel sayılmaz.
- Profil çiziminde dişli taksimat çapıyla, kaplin ise sembolik yükseklikle çizilir.

---

## 4. Aşama – PDF Hesap Raporu ve STEP Modeli

```bash
pip install -r requirements.txt          # PDF için yeterli
pip install -r requirements-cad.txt      # STEP için ayrıca cadquery
python -m shaft_sizing examples/tasarim_cad.yaml --pdf --step
# cikti/tasarim_cad_rapor.pdf, cikti/tasarim_cad_mil.step ve PNG'ler
```

`--pdf` ve `--step` verilmezse yalnızca terminal raporu ve PNG'ler üretilir.
cadquery yalnızca `--step` ile yüklenir; kurulu değilse program kurulum
komutunu yazıp durur. pymupdf yalnızca PDF testleri içindir.

### `cad` bloğu (isteğe bağlı)

| Alan | Açıklama |
|---|---|
| `fillets[]` | `x_mm` (kademe geçişi) ve `r_mm` |
| `chamfer_mm` | Mil uçlarındaki 45° pah |
| `density_kg_m3` | Yoğunluk, varsayılan 7850 |
| `report.project`, `report.author` | PDF kapağı |
| `report.sources` | PDF kaynak listesi; verilmezse genel bir ifade yazılır |
| `report.assumptions` | PDF'te "Kullanıcı kabulleri" başlığıyla görünür |

**Hata verilen durumlar:** r yarıçap farkından küçük değil; verilen x'te kademe
geçişi yok; aynı geçişe iki yuvarlatma; yuvarlatma ya da pah kademeye sığmıyor.

**Uyarı ve notlar (genel sonucu değiştirmez):**
- r, d/20–d/10 aralığının dışında (d: küçük çap; sınır değerler aralıkta sayılır).
- r/d < 0,1: βk≈1,5 tablo değeri r/d = 0,1 içindir; αk/ηk ile kontrol edilmeli.
- Rulman ya da göbek yuvarlatma bölgesiyle kesişiyor: gereken pah veya köşe
  yarıçapı yazılır. Bölge, omuzdan küçük çap tarafına doğru r uzunluğundadır.
  Bölgeye yalnızca ucuyla değen ve büyük çap tarafında kalan elemanlar uyarı almaz.
  Omuza tam değmeyen elemanda da r'den büyük pah istenir; bu güvenli taraftadır.

### STEP modeli

- Yalnızca mil: kademeler, yuvarlatmalar, uç pahları ve feder yuvaları. Birim mm, tek katı.
- Mil ekseni X'tir. Yuvalar +Z tarafında, aynı hizada ve elemana ortalıdır.
- Yuva derinliği t1, mil yüzeyinin en üst noktasından ölçülür. Form A yuvarlak, form B düz uçludur.
- `keys` yoksa yuvasız, `cad` yoksa yuvarlatmasız ve pahsız üretilir.
- Uygun boyu bulunamayan federin yuvası çizilmez ve uyarı verilir.
- Hacim ve kütle CAD modelinden gelir; PDF'te görünmeleri için `--step` de verilmelidir.

### PDF raporu

Hesap adımları terminal raporuyla aynı fonksiyonlardan, tablolar sonuç
nesnelerinden gelir; PDF modülü hesap yapmaz. Kapakta genel sonuç ve uyarı
sayısı, özet bölümünde uyarı listesi ve YETERSİZ gerekçeleri bulunur. matplotlib
ile gelen DejaVuSans, DejaVuSans-Bold ve DejaVuSansMono fontları gömülür.

### Bilinen durum

Bazı Windows kurulumlarında yalnızca `import cadquery` bile Python kapanırken
bellek hatasına (çıkış kodu 139) yol açıyor. Bu yüzden cadquery yüklendiyse
program ve pytest, dosyalar yazıldıktan sonra süreci doğru çıkış koduyla
doğrudan sonlandırır (`__main__.exit_process`, `tests/conftest.py`).

---

## 5. Aşama – Rijitlik: Sehim, Eğim, Kritik Devir ve Burulma

`stiffness` bloğu isteğe bağlıdır ve `fatigue.steps` (kademeler) gerektirir. Blok
yoksa önceki aşamaların çıktısı değişmez.

```bash
python -m shaft_sizing examples/tasarim_rijitlik.yaml --pdf
# ek PNG: cikti/tasarim_rijitlik_sehim.png
```

### `stiffness` bloğu

| Alan | Açıklama | Varsayılan |
|---|---|---|
| `gear_mass_kg`, `coupling_mass_kg` | Dişli ve kaplin kütlesi [kg]; 0 olabilir | zorunlu |
| `e_gpa`, `g_gpa` | Elastisite ve kayma modülü [GPa] | 210, 81 |
| `density_kg_m3` | Yoğunluk; `cad` bloğunda yazılmışsa o kullanılır | 7850 |
| `shear_deformation` | Kayma etkisi (`true` / `false`). `false`: ders kitaplarındaki basit kiriş teorisi | `true` |
| `limits.deflection_ratio` | Sehim sınırı / yataklar arası uzaklık l | 0,0005 |
| `limits.slope_rad` | Eğim sınırı [rad] | 0,001 |
| `limits.twist_rad_per_m` | Önerilen burulma sınırı [rad/m] | 0,005 |
| `limits.critical_low`, `limits.critical_high` | Yasak n/n_kr bölgesi | 0,85 ve 1,25 |

Kayma etkisi açıkken ν = E/(2G) − 1 değeri 0 ile 0,5 arasında olmalıdır; değilse E ve G
birbiriyle uyumsuzdur ve program hata verir.

### Rijitlik hesabı

1. Mil, Timoshenko kiriş elemanlarına bölünür. Mil uçları, kademe sınırları, yataklar,
   dişli ve kaplin düğümdür; en büyük eleman boyu mil boyunun 1/120'sidir.
   - Kesit katsayısı: κ = 6(1 + ν)/(7 + 6ν) (dolu daire). E = 210, G = 81 GPa için ν = 0,2963, κ = 0,8861.
   - L boyundaki elemanın kayma oranı: Φ = 12·E·I/(κ·G·A·L²).
   - Rijitlik matrisi: K = E·I/[L³(1 + Φ)] ·
     [[12, 6L, −12, 6L], [6L, (4 + Φ)L², −6L, (2 − Φ)L²], [−12, −6L, 12, −6L], [6L, (2 − Φ)L², −6L, (4 + Φ)L²]]
   - `shear_deformation: false` iken Φ = 0 alınır (Euler-Bernoulli kirişi) ve kesitlerin
     dönme eylemsizliği hesaba katılmaz.
2. Yük F = √(Ft² + Fr²) dişlidedir ve K·u = F çözülür. Sehimde artı yön yük
   yönüdür. En büyük değerler elemanların içinde de aranır; arama ve grafik, elemanın
   aynı y(u) ve θ(u) fonksiyonlarını kullanır.
3. Eğim, kesitin dönmesi θ'dır. Kayma etkisi açıkken θ, sehim eğrisinin eğiminden kayma
   açısı kadar farklıdır.
4. Kritik devirler det(K − ω²·M) = 0 denkleminden bulunur; ilk üçü yazılır. M, milin
   tutarlı kütle matrisi (öteleme ve kesitlerin dönme eylemsizliği) ile dişli ve kaplinin
   noktasal kütlelerinden oluşur.
5. El kontrolü: c = F/y, ω = √(c/m), yalnız dişli kütlesiyle. Karara katılmaz;
   dişli kütlesi 0 ise yapılmaz.
6. Burulma: dişli ile kaplin arasında φ = Σ T·L/(G·Ip). Ortalama (φ/L), en büyük
   yerel değer ve sınırı sağlayan düz mil çapı d = [32T/(π·G·φ')]^(1/4) yazılır.
7. Karşılaştırma: kayma etkisi açıkken aynı mil basit kiriş teorisiyle de çözülür; dişlideki
   sehim, en büyük sehim ve n_kr1 tek satırda yazılır. Karara katılmaz.

### Karar

| Durum | Sonuç |
|---|---|
| En büyük sehim ya da en büyük eğim (tüm mil) sınırı aşıyor | YETERSİZ |
| n, ilk üç kritik devirden birinin 0,85–1,25 katı arasında (sınırlar dahil) | YETERSİZ |
| Hiçbir bölgede değil ama n > 1,25·n_kr1 | UYGUN + uyarı: mil yol alırken rezonanstan geçer |
| n > 0,85·n_kr3 | Uyarı: daha yüksek modlar kontrol edilmedi |
| En büyük yerel burulma sınırı aşıyor | Yalnız uyarı |

Rijitlik kararı genel sonuca katılır. YETERSİZ gerekçesinde sınırın nerede ve ne
kadar aşıldığı yazılır.

### 5. aşama varsayımları

- **Yataklar rijittir.** Gerçek rulmanlar, yatak yuvaları ve gövde esner. Bu
  esneklik sistemi yumuşatır; **gerçek kritik devir hesaplanandan düşük**, gerçek
  sehim daha büyüktür. Devir yasak bölgenin altına yakınsa bu fark önemlidir.
- **Jiroskopik etki yoktur.** Dişli ve kaplin noktasal kütledir; onların dönme
  eylemsizlikleri hesaba katılmaz.
- **Feder yuvaları ihmal edilir.** Yuvalar rijitliği biraz azaltır; gerçek sehim
  ve burulma biraz daha büyüktür.
- **Göbekler ihmal edilir.** Dişli ve kaplin göbeklerinin mili rijitleştirmesi
  hesaba katılmaz.
- Kayma etkisi ve mil kesitlerinin dönme eylemsizliği hesaba katılır. Kapatılırsa kısa ve
  kalın millerde sehim düşük, kritik devirler (özellikle ikinci ve üçüncü) yüksek çıkar.
- Kademe geçişinde kesit birden değişir. Omuz yakınındaki gerilme dağılımının rijitliğe
  etkisi hesaba katılmaz.
- Sehim yalnızca dişli kuvvetinden hesaplanır; ağırlıkların sehmi katılmaz.
- Sönüm, balanssızlık ve burulma titreşimi incelenmez.

### Modüller

| Modül | Görev |
|---|---|
| `shaft_sizing/stiffness.py` | Kiriş modeli, kritik devirler, burulma ve karar |
| `shaft_sizing/stiffness_report.py` | Hesap adımları ve özet tablolar |
| `shaft_sizing/stiffness_plotting.py` | Şekil değişimi, sehim ve eğim grafiği |

---

## Arayüz

```bash
pip install -r requirements-app.txt      # Streamlit ve temel paketler
pip install -r requirements-cad.txt      # yalnızca STEP düğmesi için
python -m streamlit run app.py
```

Windows'ta `arayuz.bat` dosyasına çift tıklamak yeterlidir. Arayüz yalnızca bu
bilgisayardan açılır (localhost); ağdaki diğer bilgisayarlar erişemez.
Kapatmak için açılan komut penceresini kapatın.

![Özet](arayuz_ozet.png)

- **Girdiler (sol panel):** Örnek seçilir, "Kayıtlı tasarımı aç (.yaml)" ile
  tasarım dosyası yüklenir ya da alanlar elle
  doldurulur. Kademe, kritik kesit ve yuvarlatma tablolarında satır eklemek için
  alttaki boş satıra yazılır; silmek için satır seçilip çöp kutusuna basılır.
  Tamamen boş satırlar yok sayılır, yarım satırlar satır numarasıyla bildirilir.
- **Sayı yazımı:** Alanlarda ve tablolarda "7,5" ile "7.5" aynıdır; tarayıcının dili
  sonucu değiştirmez. Hem nokta hem virgül içeren ("1.500,5"), sayı olmayan ya da boş
  girişte değer tahmin edilmez, hata mesajı çıkar. Tek ayırıcı her zaman ondalıktır:
  "20.000" 20 olarak okunur ve hemen altında uyarı görünür.
- **Sonuçlar:** Üstte genel sonuç, d_min, en düşük S_yorulma, rulmanlar ve uyarı
  sayısı; altta Özet, Grafikler, Hesap adımları, Parça listesi ve Uyarılar sekmeleri.
  Girdi hatalıysa yalnızca Türkçe hata mesajı görünür, eski sonuçlar kaldırılır.
- **Rijitlik:** Hesap, sol paneldeki "Rijitlik" sekmesinden açılır. Açıkken sonuçlarda da
  "Rijitlik" sekmesi görünür. Kütleler girilmeden diğer sonuçlar gösterilir ve genel
  sonuca "rijitlik hesaplanmadı" yazılır; bu durumda kaydedilen dosyada rijitlik ayarları olmaz.
  "Kayma etkisini hesaba kat" anahtarı açık gelir; dosyaya yalnız kapatılırsa yazılır.
- **Burulma türü:** "Malzeme ve yüzey" sekmesinden seçilir: sabit, dur-kalk, ters dönen ya da
  özel oran. Dosyaya yalnız sabit değilse yazılır.
- **PDF ve STEP:** Düğmeyle üretilir, sonra indirilir. "PDF + STEP üret" önce
  STEP'i, sonra hacim ve kütleyi içeren PDF'i üretir. Girdi değişince eski dosyalar
  silinir. cadquery yoksa STEP düğmeleri pasiftir, PDF yine üretilebilir.
- **Tasarımı kaydet:** Tasarım dosyası (YAML) iner; komut satırında da kullanılabilir. Değerler korunur, `#`
  yorumları korunmaz.

**Kısıtlar**
- Arayüz, YAML'daki `bearings_design.catalog` yolunu açmaz; uyarı verip paketteki
  kataloğu kullanır. Özel katalog için komut satırını kullanın.
- Yüklenen dosya UTF-8 ve en fazla 1 MB olmalıdır.
- STEP ayrı bir süreçte üretilir ve 120 saniyede bitmezse durdurulur.
- Geçici dosyalar oturuma özel klasördedir ve oturum kapanınca silinir.
  Pencere kapatılarak durdurulan arayüzün klasörü, 2 gün sonraki ilk açılışta temizlenir.

| Modül | Görev |
|---|---|
| `app.py` | Streamlit sayfası; hesap yapmaz |
| `shaft_sizing/pipeline.py` | Tüm aşamaları çalıştıran akış (komut satırıyla ortak) |
| `shaft_sizing/form_data.py` | Form ile YAML arasında dönüşüm, sayı yazımının denetimi |
| `shaft_sizing/step_worker.py` | STEP üretimi için ayrı süreç |

| YETERSİZ sonuç | Hatalı girdi |
|---|---|
| ![YETERSİZ](arayuz_yetersiz.png) | ![Hata](arayuz_hata.png) |
