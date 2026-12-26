# Kayış-Kasnak Hesabı: Yöntem, Girdiler ve Varsayımlar

Bu belge `belt_sizing` paketinin hesap yöntemini, girdi alanlarını ve
varsayımlarını anlatır. Mil hesabının belgesi [yontem.md](yontem.md), dişli
hesabınınki [yontem_disli.md](yontem_disli.md) dosyasıdır.

- [Kullanım](#kullanım)
- [Tasarım dosyası](#tasarım-dosyası)
- [Tork ve hesap gücü](#tork-ve-hesap-gücü)
- [Geometri ve hız](#geometri-ve-hız)
- [Düz kayış](#düz-kayış)
- [Dar V kayışı](#dar-v-kayışı)
- [Dişli kayış](#dişli-kayış)
- [Kuvvetler ve ön gerilme](#kuvvetler-ve-ön-gerilme)
- [Mil hesabına girilecek değerler](#mil-hesabına-girilecek-değerler)
- [Seçim ve karar](#seçim-ve-karar)
- [Uyarılar ve notlar](#uyarılar-ve-notlar)
- [Hata mı, YETERSİZ mi?](#hata-mı-yetersiz-mi)
- [Tablolar](#tablolar)
- [Ders formülleriyle karşılaştırırken](#ders-formülleriyle-karşılaştırırken)
- [Varsayımlar](#varsayımlar)
- [Kapsam dışı](#kapsam-dışı)
- [Doğrulama](#doğrulama)
- [Kaynaklar](#kaynaklar)

## Kullanım

İki kasnaklı düz, dar V ve dişli kayış tahrikinin geometrisini, taşıyabildiği gücü,
ön gerilmesini ve mile gelen kuvveti hesaplar. Ölçüleri verilmiş kayışı denetler;
`auto` yazılan ya da hiç yazılmayan ölçüyü standart değerlerden kendi seçer.

```bash
python -m belt_sizing examples/kayis/v.yaml            # dar V kayışı: kesiti, çapları ve kayış sayısını program seçer
python -m belt_sizing examples/kayis/v_secili.yaml     # kesiti, çapları ve eksen aralığı verilmiş dar V kayışı
python -m belt_sizing examples/kayis/duz.yaml          # düz kayış: genişliği program seçer
python -m belt_sizing examples/kayis/disli_kayis.yaml  # dişli kayış: hatveyi, diş sayılarını ve genişliği program seçer
```

Program raporu terminale yazar, dosya üretmez. Çıkış kodu, sonuç YETERSİZ olsa da
0'dır; girdi hatasında ve hesaplanamayan tasarımda 1'dir.

Belgede 1 küçük kasnağı, 2 büyük kasnağı gösterir; küçük kasnak döndürür. Uzunluklar
mm, kuvvetler N, gerilmeler MPa, güçler kW, hızlar m/s, devirler d/dk'dır. lg, 10
tabanında logaritmadır.

## Tasarım dosyası

Dosyanın en üst seviyesinde `belt_drive` ve isteğe bağlı `report` bulunur. Mil ve
dişli tasarımları bu programla açılmaz; ileti doğru programı yazar. "Tam biri" denen
alanlardan ne eksik ne fazla, yalnız biri yazılır.

Üç kayış türünde ortak alanlar:

| Alan | Açıklama | Aralık | Varsayılan |
|---|---|---|---|
| `type` | Kayışın türü: `flat` (düz), `v` (dar V), `timing` (dişli) | | zorunlu |
| `power_kw` ya da `torque_nm` | İletilen güç [kW] ya da küçük kasnaktaki tork [N·m]; tam biri | > 0 | zorunlu |
| `speed_rpm` | Küçük kasnağın devri [d/dk] | > 0 | zorunlu |
| `service_factor` ya da `service` | İşletme faktörü C ya da `{driver, machine, hours_per_day}`; tam biri | 1…3; saat 0 < h ≤ 24 | zorunlu |
| `center_distance_mm` | Eksen aralığı a [mm] ya da `auto` | > 0 | `auto` |

C'nin varsayılanı yoktur; iki biçimden biri yazılmazsa hata verilir.

`type: flat`:

| Alan | Açıklama | Aralık | Varsayılan |
|---|---|---|---|
| `small_diameter_mm` | Küçük kasnağın çapı d1 | > 0 | zorunlu |
| `large_diameter_mm` ya da `ratio` | Büyük kasnağın çapı d2 ya da istenen d2/d1; tam biri | ≥ d1; 1…20 | zorunlu |
| `material` | Tablodaki ad ya da elle girilen değerler | | zorunlu |
| `thickness_mm` | Kalınlık s | > 0 | zorunlu |
| `width_mm` | Genişlik b ya da `auto` | > 0 | `auto` |
| `crossed` | Çapraz sarılış; kasnaklar ters yönde döner | `true` / `false` | `false` |
| `friction` | Sürtünme katsayısı μ | 0,05…1 | malzemenin değeri |

Elle girilen malzeme: `{allowable_stress_mpa, bending_modulus_mpa, density_kg_m3,
modulus_mpa, max_speed_ms, max_bend_frequency_hz}`, hepsi > 0. İlk üçü (σem, Eb, ρ)
zorunludur. `modulus_mpa` (E) yoksa elastik kayma hesaplanmaz; `max_speed_ms` ya da
`max_bend_frequency_hz` yoksa o sınır denetlenmez. Elle girilen malzemede `friction`
de zorunludur.

`type: v`:

| Alan | Açıklama | Aralık | Varsayılan |
|---|---|---|---|
| `profile` | Kesit ya da `auto` | SPZ, SPA, SPB, SPC | `auto` |
| `small_diameter_mm` | Küçük kasnağın etken çapı d1 ya da `auto` | ≥ kesitin en küçük çapı; `profile: auto` iken ≥ 63 | `auto` |
| `large_diameter_mm` ya da `ratio` | Büyük kasnağın etken çapı d2 ya da istenen d2/d1; tam biri | ≥ d1; 1…20 | zorunlu |
| `belts` | Kayış sayısı z ya da `auto` | tam sayı, 1…20 | `auto` |
| `max_belts` | Program seçerken en çok kayış sayısı | tam sayı, 1…20 | 5 |
| `belt_length_mm` | Eldeki kayışın etken boyu L; a bundan bulunur | kesitin boy tablosunun içinde | yok |

`large_diameter_mm` için `small_diameter_mm` sayı olmalıdır. `max_belts` yalnız `belts`
auto iken yazılır. `belt_length_mm` için `profile` ad ve `small_diameter_mm` sayı
olmalıdır.

`type: timing`:

| Alan | Açıklama | Aralık | Varsayılan |
|---|---|---|---|
| `pitch` | Hatve ya da `auto` | XL, L, H, XH, XXH | `auto` |
| `teeth` | `[z1, z2]`, önce küçük kasnak, ya da `auto` | tam sayı, 10…300, z1 ≤ z2 | `auto` |
| `ratio` | İstenen z2/z1 | 1…20 | `teeth` auto iken zorunlu, değilken yazılamaz |
| `width_mm` | Genişlik b ya da `auto` | > 0, en çok hatvenin en geniş kayışı | `auto` |
| `belt_teeth` | Eldeki kayışın diş sayısı zb; a bundan bulunur | tam sayı, 10…1000 | yok |

`width_mm` sayıysa `pitch` ad olmalıdır. `belt_teeth` için `pitch` ad ve `teeth` sayı
olmalıdır.

`belt_length_mm` ve `belt_teeth`, sayı olarak verilen `center_distance_mm` ile birlikte
yazılamaz; eksen aralığı kayışın boyundan çıkar.

Üst düzeydeki `report: {project, author}` hesabı ve terminal raporunu etkilemez.

Adlarda büyük/küçük harf ve Türkçe harfsiz yazım fark etmez.

## Tork ve hesap gücü

```
T1 = 60·10⁶·P/(2π·n1)        T2 = 60·10⁶·P/(2π·n2)        Ph = C·P
```

Kayış, ön gerilme ve kuvvetler hesap gücü Ph ile hesaplanır.

## Geometri ve hız

Büyük kasnak `ratio` ile verildiyse d2, `ratio`·d1'e en yakın standart çaptır (V
kayışında kesitin çapları arasından). Dişli kayışta z2, `ratio`·z1'e en yakın tam sayıdır;
buçuk yukarı yuvarlanır. Dişli kayışın çapları taksimat çapıdır: d = p·z/π.

```
düz sarılış:     β1 = 2·acos[(d2 − d1)/(2a)]        β2 = 2π − β1
çapraz sarılış:  β1 = β2 = 2π − 2·acos[(d1 + d2)/(2a)]

L = 2a·sin(β1/2) + (d1·β1 + d2·β2)/2        Lt = a·sin(β1/2)        (toplamda β radyan)
V = π·d1·n1/60000                           fb = 2000·V/L
```

Lt serbest kol boyu, fb eğilme frekansıdır [1/s]; kayış her turda iki kasnakta bükülür.
V kayışında d etken çap, L etken boydur.

Eksen aralığı:

- Kasnaklar birbirine değmemelidir: a > a_min = (d1 + d2)/2. V kayışında a_min'e 2c
  eklenir; c, etken çaptan dış çapa olan yüksekliktir.
- Verilmediyse a0 = d1 + d2 alınır. Düz kayışta bu değer tam mm'ye yukarı yuvarlanır.
- V kayışı ve dişli kayışta a0'daki boya en yakın standart boy seçilir; eşit uzaklıkta
  uzun olan alınır. Gerçek a, L(a) = L denkleminden sayısal olarak bulunur. a_min'i
  aşmayan boylar aranmaz.
- V kayışında raporda ayar payı da yazılır: takmak için a − 0,015·L, germek için
  a + 0,03·L.

## Düz kayış

```
Ft = 1000·Ph/V        m = e^(μ·β1)
σe = Eb·s/d1          σs = ρ·V²/10⁶          σ_pay = σem − σe − σs

gerekli b = Ft·m/[(m − 1)·s·σ_pay]
σ1 = Ft·m/[(m − 1)·b·s]          σtop = σ1 + σs + σe
kapasite = σ_pay·(m − 1)/m·b·s·V/1000
```

- Genişlik `auto` ise gerekli b'ye yeten en dar standart genişlik seçilir. Hiçbiri
  yetmiyorsa (ya da σ_pay ≤ 0 ise) en genişi alınır ve sonuç YETERSİZ olur.
- σtop, küçük kasnağa sarılmanın başladığı yerdeki en büyük gerilmedir.
- Vlim = √[(σem − σe)·10⁶/ρ], santrifüj yüzünden güç iletilemeyen hızdır. İletilen güç
  Vopt = Vlim/√3 hızında en büyüktür. σem ≤ σe ise ikisi de 0'dır.
- Elastik kayma: ψ = Ft/(b·s·E) ve n1/n2 = (d2/d1)/(1 − ψ). ψ ≥ 1 çıkarsa kayış bu yükü
  taşıyamaz: sonuç YETERSİZ olur, n2 kaymasız yazılır.

## Dar V kayışı

Bir kayışın β1 = 180° ve C3 = 1 iken gücü:

```
P1 = V·[k1 − k2·(1 − φ)/d1 − k3·V² − k4·lg(V)]
C1 = 1,25·(1 − 5^(−β1/180°))
gerekli z = Ph/(P1·C1·C3)          kapasite = z·P1·C1·C3
B = (z − 1)·e + 2f
```

k1…k4 kesitin tablosundadır. φ çevrim oranının etkisidir (tablosu aşağıda). C3 boy
faktörüdür; tablodaki boyların arasında doğrusal alınır. B kasnağın genişliğidir.

C1'in değerleri:

| β1 [°] | 180 | 170 | 160 | 150 | 140 | 130 | 120 | 110 | 100 | 90 |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | 1,000 | 0,977 | 0,951 | 0,923 | 0,893 | 0,859 | 0,823 | 0,783 | 0,739 | 0,691 |

## Dişli kayış

```
ze = z1·β1/(2π), aşağı yuvarlanır        kz = 1, ze < 6 ise 1 − 0,2·(6 − ze)
kw = (b/b0)^1,14
P(b) = [kz·kw·Ta − (b/b0)·mb·V²]·V/1000
```

ze küçük kasnakta kavrayan diş sayısıdır, en az 3 olmalıdır. Ta, b0 genişliğindeki
kayışın izin verilen çekmesi, mb birim kütlesidir. Genişlik `auto` ise P(b) ≥ Ph olan en
dar standart kayış seçilir; hiçbiri yetmiyorsa en genişi alınır ve sonuç YETERSİZ olur.

## Kuvvetler ve ön gerilme

V kayışında bütün kayışların toplamıdır.

```
düz ve V kayışı:  F1 = Ft·m/(m − 1)      F2 = F1 − Ft        (V kayışında m = 5^(β1/180°))
dişli kayış:      F1 = Ft                F2 = 0

qt:  düz ρ·b·s/10⁶      V z·q      dişli (b/b0)·mb           [kg/m]
Fs = qt·V²                         F0 = (F1 + F2)/2 + Fs
Fr = √(F1² + F2² − 2·F1·F2·cosβ1)  Fr0 = 2·F0·sin(β1/2)
δ = atan[(F1 − F2)/(F1 + F2)·tan((π − β1)/2)]
fkol = √(F0/qt)/(2·Lt/1000)
```

- F1 ve F2, kollardaki kuvvetin kasnağa basan kısmıdır. Kollardaki toplam çekme F1 + Fs
  ve F2 + Fs'dir. Santrifüj payı Fs mile gelmez.
- F0, dururken bir koldaki ön gerilmedir. Fr çalışırken, Fr0 dururken mile gelen
  kuvvettir.
- Fr, merkez doğrusundan δ kadar sapar. Küçük kasnakta artı değer gergin kola doğrudur;
  çapraz sarılışta δ eksi çıkar. Büyük kasnakta aynı kuvvet ters yöndedir.
- fkol, serbest kolun titreşim frekansıdır [Hz]. Kayış gerilirken dururken kola vurulur
  ve frekans ölçülür; fkol okununca ön gerilme doğrudur.

## Mil hesabına girilecek değerler

Kasnak i, mil tasarımına şu değerlerle girilir:

| Mil tasarımındaki alan | Değer |
|---|---|
| `power_kw` | P |
| `speed_rpm` | n1 ya da n2 |
| `diameter_mm` | d1 ya da d2 |
| `force_factor` | k = Fr·d/(2T) |
| `pull_angle_deg` | Bu kasnağın merkezinden öteki kasnağın merkezine doğru; yukarı 0°, z yönü 90° |

Mil programı bunlarla F = k·2T/d = Fr bulur. k hesap gücündeki kuvveti verdiği için
C'yi zaten içerir; mil hesabında güç ayrıca C ile çarpılmaz. Çekme yönü merkez doğrusu
alındığında kuvvetin büyüklüğü değişmez, yönü gerçekten δ kadar farklıdır.

Mil programı k'yi en az 1 kabul eder. C = 1 iken, büyük sarılma açısı ve sürtünmede elastik
kayma k2'yi 1'in biraz altına indirebilir. O zaman 1 yazılır; kuvvet biraz büyük, güvenli
yanda kalır.

## Seçim ve karar

Kesit (hatve) ve küçük kasnak verilmişse tek deneme yapılır; sonuç, yetersiz de olsa
odur. Düz kayışta hep tek deneme vardır. Ötekilerde denemeler sırayla yapılır, uygun olan
ilk deneme seçilir:

1. Kesit ya da hatve `auto` ise (n1, Ph) noktasının seçim diyagramında düştüğü bölgeden
   başlanır. Sonra daha büyükleri, sonra küçükleri büyükten küçüğe denenir.
2. V kayışında `small_diameter_mm: auto` ise kesitin standart çapları küçükten büyüğe
   denenir. `ratio`·d1 kesitin en büyük çapını aşınca ya da denenen çapta V > 42 m/s
   olunca o kesit bırakılır. Çap verilmişse, en küçük çapı ondan büyük olan kesitler
   atlanır.
3. Dişli kayışta `teeth: auto` ise listedeki z1 ≥ zmin değerleri küçükten büyüğe denenir.
   Bu devir için zmin'i olmayan hatve atlanır; V > Vmax olunca hatve bırakılır.

UYGUN koşulları (karşılaştırmalarda bağıl 10⁻⁹ pay vardır):

| Tür | Koşullar |
|---|---|
| Düz | σtop ≤ σem, V ≤ Vmax, fb ≤ fmax |
| Dar V | gerekli z ≤ `belts` (`auto` ise `max_belts`), V ≤ 42 m/s, fb ≤ 100 1/s |
| Dişli | P(b) ≥ Ph, V ≤ Vmax |

Dişli kayışta seçilebilmek için ayrıca `teeth: auto` iken b ≤ d1, diş sayıları verilip
`pitch: auto` iken z1 ≥ zmin aranır. Hiçbir deneme uygun değilse seçim yapılmaz, sonuç
YETERSİZ'dir.

Hesaplanamayan deneme, tabloda nedeniyle görünür ve sıradakine geçilir. Tek denemede aynı
durum hatadır:

| Kod | Neden |
|---|---|
| `touching` | Eksen aralığı ya da eldeki kayışın boyu a_min'e göre küçük: kasnaklar birbirine değiyor |
| `no_length` | Bu kasnaklara yeten standart boy yok |
| `no_large_pulley` | `ratio`·d1 standart çapların sonunu aşıyor (`large_diameter_mm` yazılabilir) |
| `no_power` | P1 ≤ 0: kayış bu devirde güç iletmiyor |
| `few_mesh` | Küçük kasnakta 3'ten az diş kavrıyor |

## Uyarılar ve notlar

Sonucu (UYGUN / YETERSİZ) değiştirmezler.

| Tür | Kod | Ne zaman |
|---|---|---|
| UYARI | `small_wrap` | β1 < 120° |
| UYARI | `center_distance` | a, (0,7…2)·(d1 + d2) dışında |
| UYARI | `center_distance_shift` | Verilen eksen aralığı standart boy yüzünden %10'dan çok değişti |
| UYARI | `ratio_deviation` | d2/d1 (z2/z1) istenen orandan %5'ten çok sapıyor |
| UYARI | `few_teeth` | z1 < zmin |
| UYARI | `speed_table` | Bu hatve ve devir için zmin tabloda yok |
| UYARI | `wide_belt` | Dişli kayışta b > d1 |
| NOT | `nonstandard_diameter` | d1 ya da d2 düz kayışın ya da V kesitinin standart çapları arasında yok |
| NOT | `nonstandard_length` | V kayışının boyu ya da zb standart değil |
| NOT | `nonstandard_width` | Dişli kayışın genişliği standart değil |

## Hata mı, YETERSİZ mi?

Girdi tutarsızsa ya da verilen kasnaklarla hesap yapılamıyorsa hata verilir. Hesap
yapılabiliyor ama kayış yetmiyorsa sonuç YETERSİZ'dir.

| Durum | Sonuç |
|---|---|
| Aralık dışı değer; bilinmeyen, başka türe ait, eksik ya da birlikte verilemeyen alan | Hata |
| Bilinmeyen malzeme, kesit, hatve, tahrik ya da iş makinesi (geçerli adlar listelenir) | Hata |
| Mil ya da dişli tasarımı bu programla açıldı | Hata |
| Tek denemede yukarıdaki beş nedenden biri | Hata |
| Değerler hesap yapılamayacak kadar büyük ya da küçük | Hata |
| Gerilme, hız, eğilme frekansı, kayış sayısı ya da güç koşulu sağlanmıyor | YETERSİZ |
| Düz kayışta ψ ≥ 1 | YETERSİZ |
| Seçimde hiçbir deneme uygun değil | YETERSİZ |

## Tablolar

### İşletme faktörü C

| Tahrik | İş makinesi | günde ≤ 10 saat | ≤ 16 saat | > 16 saat |
|---|---|---|---|---|
| normal kalkış | hafif | 1,1 | 1,1 | 1,2 |
| normal kalkış | normal | 1,1 | 1,2 | 1,3 |
| normal kalkış | ağır | 1,2 | 1,3 | 1,4 |
| normal kalkış | çok ağır | 1,3 | 1,4 | 1,5 |
| ağır kalkış | hafif | 1,1 | 1,2 | 1,3 |
| ağır kalkış | normal | 1,2 | 1,3 | 1,4 |
| ağır kalkış | ağır | 1,4 | 1,5 | 1,6 |
| ağır kalkış | çok ağır | 1,5 | 1,6 | 1,8 |

Dişli kayışta tablo değeri 1,4 ile çarpılır: kayma olmadığından darbe dişe doğrudan
gelir. `service_factor` ile yazılan C ise olduğu gibi kullanılır.

- **normal kalkış:** kalkış momenti anma momentinin 2 katından küçük elektrik motoru, 4 ve
  daha çok silindirli motor, kaymalı kavramalı tahrik. **ağır kalkış:** ötekiler.
- **hafif:** santrifüj pompa, küçük vantilatör, hafif bantlı konveyör.
- **normal:** takım tezgâhı, pres, zincirli konveyör, büyük vantilatör.
- **ağır:** pistonlu pompa ve kompresör, titreşimli elek, kovalı elevatör.
- **çok ağır:** taş kırıcı, bilyalı değirmen.

### Standart çaplar

R20 dizisi [mm]: 63; 71; 80; 90; 100; 112; 125; 140; 160; 180; 200; 224; 250; 280; 315; 355; 400; 450; 500; 560; 630; 710; 800; 900; 1000; 1120; 1250; 1400; 1600; 1800; 2000

Düz kayışta 40 ve 50 mm de vardır. V kayışında kesitin en küçük ve en büyük çapı
arasındakiler kullanılır.

### Düz kayış malzemeleri

| Malzeme | σem [MPa] | Eb [MPa] | E [MPa] | ρ [kg/m³] | μ | Vmax [m/s] | fmax [1/s] |
|---|---|---|---|---|---|---|---|
| Kösele HG | 4,5 | 70 | 450 | 900 | 0,3 | 50 | 25 |
| Kösele G | 4,5 | 80 | 350 | 950 | 0,3 | 40 | 10 |
| Kösele S | 4 | 90 | 250 | 1000 | 0,3 | 30 | 5 |
| Kauçuk-pamuk | 4 | 50 | 350 | 1200 | 0,35 | 40 | 30 |
| Balata-pamuk | 4,5 | 50 | 350 | 1250 | 0,35 | 40 | 30 |
| Balata-kordon | 5,5 | 30 | – | 1250 | 0,35 | 40 | 20 |
| Pamuk | 4 | 40 | 350 | 1300 | 0,3 | 40 | 30 |

Kaynakta aralık olan Eb'nin üst, E'nin alt sınırı alınmıştır; μ ihtiyatlı seçilmiştir.
Tablo `belt_sizing/data/flat_belts.yaml` dosyasındadır.

Standart genişlikler [mm]: 16; 20; 25; 32; 40; 50; 63; 71; 80; 90; 100; 112; 125; 140; 160; 180; 200; 224; 250; 280; 315; 355; 400; 450; 500

### Dar V kayışı

| Kesit | k1 | k2 | k3 | k4 | d [mm] | q [kg/m] | e [mm] | f [mm] | c [mm] |
|---|---|---|---|---|---|---|---|---|---|
| SPZ | 0,70991 | 28,773 | 0,000068435 | 0,10281 | 63…630 | 0,074 | 12 | 8 | 2 |
| SPA | 1,1869 | 66,858 | 0,00011578 | 0,16815 | 90…800 | 0,123 | 15 | 10 | 2,8 |
| SPB | 1,9181 | 147,15 | 0,00018936 | 0,26536 | 140…1120 | 0,195 | 19 | 12,5 | 3,5 |
| SPC | 3,5153 | 399,64 | 0,0003502 | 0,4743 | 224…2000 | 0,377 | 25,5 | 17 | 4,8 |

Güç bağıntısı ISO 5292 biçimindedir. k1…k4, Optibelt'in DIN 7753 kayışı güç tablosuna
oturtulmuştur; 240 noktada sapma en çok 0,005 kW'tır. En büyük hız 42 m/s, en büyük eğilme
frekansı 100 1/s'dir.

| d2/d1 | < 1,01 | 1,01…1,06 | 1,06…1,27 | 1,27…1,58 | ≥ 1,58 |
|---|---|---|---|---|---|
| φ | 0 | 0,0095 | 0,0614 | 0,0872 | 0,1071 |

Aralığın alt ucu o aralığa girer.

Standart etken boylar ve boy faktörü C3:

| L [mm] | SPZ | SPA | SPB | SPC |
|---|---|---|---|---|
| 630 | 0,82 | – | – | – |
| 710 | 0,84 | – | – | – |
| 800 | 0,86 | 0,81 | – | – |
| 900 | 0,88 | 0,83 | – | – |
| 1000 | 0,9 | 0,85 | – | – |
| 1120 | 0,93 | 0,87 | – | – |
| 1250 | 0,94 | 0,89 | 0,82 | – |
| 1400 | 0,96 | 0,91 | 0,84 | – |
| 1600 | 1 | 0,93 | 0,86 | – |
| 1800 | 1,01 | 0,95 | 0,88 | – |
| 2000 | 1,02 | 0,96 | 0,9 | – |
| 2240 | 1,05 | 0,98 | 0,92 | 0,83 |
| 2500 | 1,07 | 1 | 0,94 | 0,86 |
| 2800 | 1,09 | 1,02 | 0,96 | 0,88 |
| 3150 | 1,11 | 1,04 | 0,98 | 0,9 |
| 3550 | 1,13 | 1,06 | 1 | 0,92 |
| 4000 | – | 1,08 | 1,02 | 0,94 |
| 4500 | – | 1,09 | 1,04 | 0,96 |
| 5000 | – | – | 1,06 | 0,98 |
| 5600 | – | – | 1,08 | 1 |
| 6300 | – | – | 1,1 | 1,02 |
| 7100 | – | – | 1,12 | 1,04 |
| 8000 | – | – | 1,14 | 1,06 |
| 9000 | – | – | – | 1,08 |
| 10000 | – | – | – | 1,1 |
| 11200 | – | – | – | 1,12 |
| 12500 | – | – | – | 1,14 |

### Dişli kayış

| Hatve | p [mm] | b0 [mm] | Ta [N] | mb [kg/m] | Vmax [m/s] | Standart genişlikler [mm] |
|---|---|---|---|---|---|---|
| XL | 5,08 | 9,5 | 50,17 | 0,022 | 50 | 6,4; 7,9; 9,5 |
| L | 9,525 | 25,4 | 244,46 | 0,095 | 40 | 12,7; 19,1; 25,4 |
| H | 12,7 | 76,2 | 2100,85 | 0,448 | 40 | 19,1; 25,4; 38,1; 50,8; 76,2 |
| XH | 22,225 | 101,6 | 4048,9 | 1,484 | 30 | 50,8; 76,2; 101,6 |
| XXH | 31,75 | 127 | 6398,03 | 2,473 | 30 | 50,8; 76,2; 101,6; 127 |

En küçük diş sayısı zmin, küçük kasnağın devrine göre (–: bu devirde önerilmez):

| Hatve | n1 < 900 | < 1200 | < 1800 | < 3600 | < 4800 |
|---|---|---|---|---|---|
| XL | 10 | 10 | 12 | 12 | 15 |
| L | 12 | 12 | 14 | 16 | 18 |
| H | 14 | 16 | 18 | 20 | 22 |
| XH | 22 | 24 | 26 | 30 | – |
| XXH | 22 | 24 | 26 | – | – |

4800 d/dk ve üstünde hiçbir hatvenin zmin değeri yoktur.

| Hatve | Standart kayışların diş sayıları |
|---|---|
| XL | 30; 35; 40; 45; 50; 55; 60; 65; 70; 75; 80; 85; 90; 95; 100; 105; 110; 115; 120; 125; 130 |
| L | 33; 40; 50; 56; 60; 64; 68; 72; 76; 80; 86; 92; 98; 104; 112; 120; 128; 136; 144; 160 |
| H | 48; 54; 60; 66; 72; 78; 84; 90; 96; 102; 108; 114; 120; 126; 132; 140; 150; 160; 170; 180; 200; 220; 250; 280; 340 |
| XH | 58; 64; 72; 80; 88; 96; 112; 128; 144; 160; 176; 200 |
| XXH | 56; 64; 72; 80; 96; 112; 128; 144 |

Denenen z1: 10; 11; 12; 13; 14; 15; 16; 18; 20; 22; 25; 28; 32; 36; 40; 48; 60

### Seçim diyagramları

Komşu iki bölgenin sınırı, (n1, Ph) noktaları lg-lg düzlemde doğruyla birleştirilerek
çizilir; ilk ve son noktanın dışında en yakın parça uzatılır. Sınırın üstündeki güç büyük
kesitin (hatvenin) bölgesidir.

| Sınır | (n1 [d/dk]; Ph [kW]) |
|---|---|
| SPZ / SPA | (200; 4) (2000; 25) (4500; 35,5) |
| SPA / SPB | (200; 11,3) (2000; 69) (2850; 79) |
| SPB / SPC | (200; 44,6) (1700; 258) |
| XL / L | (511; 0,1) (10000; 1,1) |
| L / H | (100; 0,171) (6000; 4,73) |
| H / XH | (100; 2,2) (5000; 50) |
| XH / XXH | (100; 5,35) (2700; 80) |

## Ders formülleriyle karşılaştırırken

- **C1.** Derslerde kullanılan C1 tablosu bu formülden en çok 0,01 kadar farklıdır.
- **Kayış boyu.** Boy, L ≈ 2a + π(d1 + d2)/2 + (d2 − d1)²/(4a) yaklaşık formülüyle değil,
  tam hesaplanır. Standart boydan a'ya dönüş de tam denklemle yapılır.
- **Santrifüj.** Santrifüj etkisi 10 m/s'nin altında da hesaba katılır.
- **σtop.** Toplam gerilmedeki σ1'e santrifüj payı girmez; σs ayrıca eklenir. σ1 santrifüj
  payını da içeren gergin kol gerilmesi olarak tanımlanmışsa σs ikinci kez eklenmemelidir.
- **Kayma.** n1/n2 = (d2/d1)/(1 − ψ): kayma n2'yi düşürür, n1/n2 kasnak çaplarının
  oranından büyük çıkar.

## Varsayımlar

- Ön gerilme hesap gücüne (Ph) göre ayarlanır ve korunur.
- İki kasnak vardır, gergi kasnağı yoktur.
- Verim kaybı yoktur: iki kasnaktaki güç aynıdır.
- Küçük kasnak döndürür; kayma yalnız n2'yi düşürür.
- V kayışında güç değerleri üreticiye göre değişir; sipariş öncesi kayışın kataloğuna
  bakılmalıdır.

## Kapsam dışı

Klasik V kayışı (A, B, C…), poli-V, gergi kasnağı, çok kasnaklı düzen ve kayış ömrü.

## Doğrulama

Testlerdeki beklenen değerler programdan bağımsız hesaplanmıştır. Bunlara ek olarak:

- **Kuvvet dengesi:** dF/dθ = μ·F, küçük adımlarla β1 boyunca integre edilir. F1/F2 ile
  temas basıncının ve sürtünmenin bileşkesi olan Fr ve δ, 10⁻⁵ içinde aynı çıkar; çapraz
  sarılışta da.
- **Geometri:** β1, β2 ve L, 300 rastgele kasnak çiftinde iki dairenin ortak teğetinden
  vektörle bulunanla aynıdır. Kolların yönlerinden bulunan bileşke de Fr ve δ'yı verir.
- **Ön gerilme:** V kayışında bir kayışın ön gerilmesi, katalogların
  F0/z = 500·(2,5 − C1)·Ph/(C1·z·V) + q·V² formülüyle aynıdır.
- **Mil programı:** iki kasnak da mil programının kuvvet hesabına verilir; aynı Fr bulunur.
- **Seçim:** rastgele tasarımlarda programın seçtiği ölçüler elle yazılınca aynı sonuç
  çıkar.
- **Rapor satırları:** rapordaki sayısal satırlar, yazılan sayılardan yeniden hesaplanır;
  240 rastgele tasarım da denenir.

## Kaynaklar

- ISO 5292: V kayışında güç bağıntısı ve C1
- ISO 5295 ve ISO 5296: dişli kayışlar
- DIN 7753-1 ve DIN 2211: dar V kayışı ve kasnak yivi
- Optibelt, V kayışı teknik el kitabı: güç değerleri
