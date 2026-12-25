# Dişli Çifti Hesabı: Yöntem, Girdiler ve Varsayımlar

Bu belge `gear_sizing` paketinin hesap yöntemini, girdi alanlarını ve
varsayımlarını anlatır. Mil hesabının belgesi [yontem.md](yontem.md) dosyasıdır.

- [Kullanım](#kullanım)
- [Tasarım dosyası](#tasarım-dosyası)
- [Geometri](#geometri)
- [Kuvvetler ve mil hesabına girilecek değerler](#kuvvetler-ve-mil-hesabına-girilecek-değerler)
- [Yük faktörleri](#yük-faktörleri)
- [Diş dibi](#diş-dibi)
- [Gövde](#gövde)
- [Diş profili](#diş-profili)
- [Yüzey basıncı](#yüzey-basıncı)
- [Karar, modül seçimi ve gerekli modül](#karar-modül-seçimi-ve-gerekli-modül)
- [Uyarılar ve notlar](#uyarılar-ve-notlar)
- [Çizimler, STEP modeli ve PDF raporu](#çizimler-step-modeli-ve-pdf-raporu)
- [Arayüz](#arayüz)
- [Hata mı, YETERSİZ mi?](#hata-mı-yetersiz-mi)
- [Tablolar](#tablolar)
- [Ders formülleriyle karşılaştırırken](#ders-formülleriyle-karşılaştırırken)
- [Varsayımlar](#varsayımlar)
- [Kapsam dışı](#kapsam-dışı)
- [Doğrulama](#doğrulama)
- [Kaynaklar](#kaynaklar)

## Kullanım

Düz ya da helis, dıştan dişli bir silindirik dişli çiftinin geometrisini,
kuvvetlerini, diş dibi emniyetini (SF) ve yüzey basıncı emniyetini (SH) hesaplar.
Modül verilmişse çifti denetler, `auto` yazılmışsa yeten ilk standart modülü seçer.

```bash
python -m gear_sizing examples/disli/duz.yaml      # modülü verilmiş düz dişli çifti
python -m gear_sizing examples/disli/helis.yaml    # eksen aralığı verilmiş helis dişli çifti
python -m gear_sizing examples/disli/modul.yaml    # modülü program seçer
python -m gear_sizing examples/disli/delikli.yaml  # delikli, feder yuvalı; pinyonun gövdesi ince

python -m gear_sizing examples/disli/delikli.yaml --pdf --step   # çizimler, STEP ve PDF de üretilir
```

| Seçenek | Üretilen |
|---|---|
| yok | Yalnız terminal raporu; dosya yazılmaz |
| `--output-dir klasör` | Üç çizim (PNG), bu klasöre |
| `--pdf` | Üç çizim ve `<ad>_rapor.pdf` |
| `--step` | Üç çizim ve `<ad>_disli.step` (cadquery gerekir) |

`--pdf` ve `--step` için klasör verilmezse dosyalar `cikti` klasörüne yazılır. `<ad>`,
tasarım dosyasının adıdır.

Çıkış kodu, sonuç YETERSİZ olsa da 0'dır; girdi hatasında ve yapılamayan çiftte 1'dir.
Dosya yazılamazsa da 1'dir. STEP modeli üretilemezse neden yazılır ve kod 1 olur;
istenmişse PDF yine yazılır.

Belgede 1 pinyonu (küçük dişli), 2 çarkı gösterir. Uzunluklar mm, kuvvetler N,
gerilmeler MPa'dır.

## Tasarım dosyası

Dosyanın en üst seviyesinde `gear_pair` ve isteğe bağlı `report` bulunur. Mil
tasarımı bu programla, dişli tasarımı da mil programıyla açılmaz; ileti doğru
programı yazar. "Tam biri" denen alanlardan ne eksik ne
fazla, yalnız biri yazılır.

| Alan | Açıklama | Aralık | Varsayılan |
|---|---|---|---|
| `power_kw` ya da `torque_nm` | Pinyondaki güç [kW] ya da tork [N·m]; tam biri | > 0 | zorunlu |
| `speed_rpm` | Pinyonun devri [d/dk]; hız yükselten çiftte de pinyonunki | > 0 | zorunlu |
| `teeth` | `[z1, z2]`, önce küçük dişli | tam sayı, 8…1000, z1 ≤ z2 | zorunlu |
| `module_mm` | Normal modül mn [mm] ya da `auto` | 0,3…50 | zorunlu |
| `width_mm` ya da `width_ratio` | Genişlik b [mm] ya da ψ = b/(π·mn); tam biri | > 0; 0 < ψ ≤ 30 | zorunlu |
| `quality` | DIN 3961 kalitesi | tam sayı, 4…12 | zorunlu |
| `materials` | `[pinyon, çark]`: tablodaki ad ya da elle girilen değerler | | zorunlu |
| `application_factor` ya da `application` | KA ya da `{driver, machine}`; tam biri | 1…3 | zorunlu |
| `helix_angle_deg` | Helis açısı β | 0…30° | 0 |
| `pinion_hand` | Pinyonun helis yönü; çarkınki tersidir. β = 0 iken etkisizdir | `right` / `left` | `right` |
| `pressure_angle_deg` | Normal kavrama açısı αn | 15…25° | 20 |
| `profile_shift` | `[x1, x2]` | her biri −1…1,5 | `[0, 0]` |
| `center_distance_mm` | Eksen aralığı a [mm]; x1 + x2 bundan hesaplanır | > 0 | – |
| `pinion_shift` | Eksen aralığı verildiyse x1 | −1…1,5 | program böler |
| `tool.dedendum` | Takımın baş yüksekliği hf, modülün katı | 1,1…1,5 | 1,25 |
| `tool.tip_radius` | Takımın uç yarıçapı ρf, modülün katı | 0…0,5 | 0,375 |
| `reversing` | Dişler iki yönde de zorlanıyor (yön değiştiren tahrik, avara dişli) | `true` / `false` | `false` |
| `safety.root` | SFmin | ≥ 1 | 1,4; `reversing: true` ise 2 |
| `safety.flank` | SHmin | ≥ 1 | 1,2 |
| `lubrication.viscosity_40_mm2s` | Yağın 40 °C'deki viskozitesi ν40 [mm²/s] | 10…1000 | yok: ZL = ZV = 1 |
| `lubrication.roughness_rz_um` | Yan yüz pürüzlülüğü Rz [µm]; sayı ya da `[pinyon, çark]` | 0,5…50 | yok: ZR = 1 |
| `bore_mm` | Göbek deliğinin çapı [mm]; sayı ya da `[pinyon, çark]`, 0: deliksiz | ≥ 0 | 0 |
| `keyway` | Delikte DIN 6885 feder yuvası; `true` / `false` ya da `[pinyon, çark]` | delik 12 < d ≤ 50 mm | `false` |
| `factors` | Hesaplananın yerine geçecek faktörler (aşağıda) | | yok |

KA'nın varsayılanı yoktur; iki biçimden biri yazılmazsa hata verilir.

`center_distance_mm` verilirse `profile_shift` ve `module_mm: auto` yazılamaz.
`pinion_shift` yalnız `center_distance_mm` ile birlikte yazılır.

`width_ratio` ile genişlik b = ψ·π·mn, tam mm'ye yukarı yuvarlanır.

Üst düzeydeki `report: {project, author}` yalnız PDF'in kapağında kullanılır.

Elle girilen malzeme: `{root_strength_mpa, contact_strength_mpa, hardened, cast_iron,
e_gpa, poisson, density_kg_m3}`. İlk ikisi zorunludur (σFM ve pHlim, > 0). `hardened`
ve `cast_iron` varsayılan `false`, `e_gpa` 206, `poisson` 0,3 (0…0,5),
`density_kg_m3` 7850'dir. YX için `hardened: true` sert, `cast_iron: true` döküm,
ikisi de yoksa normal grup sayılır.

`cast_iron: true`, kır dökme demir ile ferritik küresel ve temper döküm içindir. O
zaman `e_gpa` zorunludur (varsayılan 206 GPa çeliktir; kır dökme demirde yaklaşık 118,
temperde 170, küresel grafitlide 173 GPa), yoğunluğun varsayılanı 7200 kg/m³ olur ve
`hardened: true` yazılamaz.

`factors` alanları:

| Alan | Faktör | Aralık |
|---|---|---|
| `kv`, `kh_beta`, `kf_beta`, `kh_alpha`, `kf_alpha` | KV, KHβ, KFβ, KHα, KFα | ≥ 1 |
| `z_l`, `z_v`, `z_r` | ZL, ZV, ZR | > 0 |
| `y_nt`, `y_delta_rel`, `y_r_rel`, `y_x` | YNT, YδrelT, YRrelT, YX; sayı ya da `[pinyon, çark]` | > 0 |
| `z_nt`, `z_w`, `z_x` | ZNT, ZW, ZX; sayı ya da `[pinyon, çark]` | > 0 |
| `z_bd` | `[ZB, ZD]` ya da ikisi için tek sayı | > 0 |

Malzeme, tahrik ve iş makinesi adlarında büyük/küçük harf ve Türkçe harfsiz yazım
fark etmez.

## Geometri

`inv a = tan a − a` (a radyan).

```
u = z2/z1          mt = mn/cosβ        αt = atan(tanαn/cosβ)     βb = asin(sinβ·cosαn)
d = z·mt           db = d·cosαt        a_d = (d1 + d2)/2         zn = z/(cos²βb·cosβ)
```

Eksen aralığı verilmediyse:

```
inv αwt = inv αt + 2(x1 + x2)·tanαn/(z1 + z2)        a = a_d·cosαt/cosαwt
```

Eksen aralığı verildiyse:

```
cosαwt = a_d·cosαt/a        x1 + x2 = (inv αwt − inv αt)·(z1 + z2)/(2·tanαn)
```

`pinion_shift` yoksa Σx = x1 + x2 iki dişliye çevrim oranına göre bölünür. Çevrim
oranı büyüdükçe pinyonun payı büyür:

```
x1 = Σx/2 + (0,5 − Σx/2)·q        p = lg(zn1·zn2/100)        q = min(1; lg u/p), p ≤ 0 ise q = 0
```

Ölçüler:

```
k = x1 + x2 − (a − a_d)/mn        (diş başı kısaltması; diş başı boşluğu hf − 1 olarak kalır)
da = d + 2mn(1 + x − k)           df = d − 2mn(hf − x)          h = (da − df)/2
dw1 = 2a/(u + 1)                  dw2 = u·dw1                   pet = π·mt·cosαt
αat = acos(db/da)                 tanβa = tanβ·da/d
sa = da·[(π/2 + 2x·tanαn)/z + inv αt − inv αat]·cosβa
```

### Takım, alttan kesme ve evolventin başladığı yer

Takımın ucundaki yuvarlatma merkezinin takım dişi eksenine uzaklığı (mn'in katı):

```
E = π/4 − hf·tanαn − (1 − sinαn)·ρf/cosαn
```

E eksi çıkarsa bu uç yarıçapı takıma sığmaz; hata iletisi o açı ve yükseklikte
olabilecek en büyük `tip_radius` değerini yazar. 25°'lik takımda varsayılan 0,375
sığmaz, en çok 0,317 yazılabilir.

```
x_min = hf − ρf(1 − sinαn) − z·sin²αt/(2cosβ)
LF = r·sinαt − [hf − x − ρf(1 − sinαn)]/sinαt        r = z/(2cosβ)
```

LF, takımın düz kenarının yan yüzde ulaştığı en alt noktanın temel daireye teğet
noktasından uzaklığıdır (kavrama doğrusunda, mn'in katı). LF ≥ 0 ise evolvent orada
başlar: L0 = LF. LF < 0 ise takımın ucu evolventin dibini keser. O zaman evolvent,
takım ucunun açtığı eğriyle kesiştiği yerde başlar. Eğrinin noktaları, t = αn…π/2
için diş ekseninden ölçülen açı ve yarıçapla:

```
y = hf − ρf − x + ρf·sin t        X = y·cosβ/tan t        φ = [(E + ρf·cos t)/cosβ − X]/r
R = √(X² + (r − y)²)              ψ = π/z − atan2(X; r − y) − φ
```

Kesişme noktası ikiye bölmeyle bulunur ve L0 = √(R² − rb²) olur. Eğri evolventi
temel dairenin üstünde kesmiyorsa L0 = 0'dır.

### Kavrama

Uzaklıklar kavrama doğrusunda, N1'den (pinyonun temel daireye teğet noktası) ölçülür:

```
Li = √((da/2)² − (db/2)²)         Y = N1N2 = a·sinαwt
sA = max(Y − L2; mn·L01)          sE = min(L1; Y − mn·L02)
εα = (sE − sA)/pet                εβ = b·sinβ/(π·mn)            εαn = εα/cos²βb
```

L0 terimleri, alttan kesmede ya da girişimde kaybolan kavramayı düşer.

## Kuvvetler ve mil hesabına girilecek değerler

```
T1 = 60·10⁶·P/(2π·n1)  (P kW, T1 N·mm)        v = π·d1·n1/60000        n2 = n1/u        T2 = T1·u
Ft = 2T1/d1            Ftw = 2T1/dw1          Fr = Ftw·tanαwt          Fa = Ft·tanβ
Fn = √(Ftw² + Fr² + Fa²)
```

Ft taksimat dairesindedir ve mukavemet hesabında kullanılır. Mile etkiyen kuvvetler
yuvarlanma dairesindedir. Mil programına dişliyi şu değerlerle girin; arayüzde bunları
[Mile aktar](#mile-aktarma) düğmesi yazar:

| Mil tasarımındaki alan | Değer |
|---|---|
| `power_kw` | Girilen güç; tork girildiyse P = T1·2π·n1/60000 [kW], T1 N·m (6 anlamlı basamak) |
| `speed_rpm` | n1 ya da n2 |
| `hand` | Dişlinin helis yönü (`pinion_hand`; çarkta tersi); yalnız β > 0 iken yazılır |
| `pitch_diameter_mm` | dw1 ya da dw2 |
| `pressure_angle_deg` | αwn; tanαwn = tanαwt·cosβw |
| `helix_angle_deg` | βw; tanβw = tanβ·dw1/d1 |

Mil programı bunlarla aynı Ftw, Fr ve Fa'yı bulur. Profil kaydırma toplamı 0 olan
çiftte bu değerler d, β ve αn'dir.

## Yük faktörleri

ISO 6336-1'in C yöntemi:

```
w = KA·Ft/b        xv = (v·z1/100)·√(u²/(1 + u²))        K3 = 2 (xv ≤ 0,2), yoksa max(1; 2,071 − 0,357·xv)
KV_düz   = 1 + [Kd/max(w; 100) + 0,0193]·xv·K3
KV_helis = 1 + [Kh/max(w; 100) + 0,0087]·xv·K3
KV = KV_düz − min(εβ; 1)·(KV_düz − KV_helis)
```

| Kalite | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|
| Kd | 2,1 | 3,9 | 7,5 | 14,9 | 26,8 | 39,1 | 52,8 | 76,6 | 102,6 |
| Kh | 1,9 | 3,5 | 6,7 | 13,3 | 23,9 | 34,8 | 47,0 | 68,2 | 91,4 |

```
KHβ = 1,25 (varsayılan)        KFβ = KHβ^N        N = g²/(1 + g + g²)        g = b/h, en az 3
Yε = 0,25 + 0,75/εαn
Zε = √[(4 − εα)/3·(1 − εβ) + εβ/εα];  εβ ≥ 1 ise √(1/εα)
```

KHα = KFα, w ≥ 100 N/mm ve kalite ≤ 9 iken tablodan alınır:

| Kalite | 4–6 | 7 | 8 | 9 |
|---|---|---|---|---|
| Düz dişli | 1 | 1 | 1,1 | 1,2 |
| Helis dişli | 1 | 1,1 | 1,2 | 1,4 |

w < 100 N/mm ya da kalite ≥ 10 iken düz dişlide KHα = max(1,2; 1/Zε²) ve
KFα = max(1,2; 1/Yε), helis dişlide ikisi de max(1,4; εαn) alınır.

**KV çizgisel yüke bağlıdır.** Kd ve Kh, KA·Ft/b'ye bölünür: aynı çift düşük yükte
daha büyük KV verir, çünkü diş hatalarının doğurduğu ek kuvvet yük azalınca azalmaz.
w'nin 100 N/mm'nin altındaki değerleri 100 sayılır.

## Diş dibi

DIN 3990-3, kuvvet diş başında. Kritik kesit, diş eksenine 30° eğimli teğetin diş dibi
eğrisine değdiği yerdir. Uzunluklar mn'in katıdır:

```
G = ρf − hf + x        H = (2/zn)(π/2 − E) − π/3        θ = (2G/zn)·tanθ − H
sFn = zn·sin(π/3 − θ) + √3·(G/cosθ − ρf)
ρF = ρf + 2G²/[cosθ·(zn·cos²θ − 2G)]
dan = zn + (da − d)/mn        αan = acos(zn·cosαn/dan)
γa = (π/2 + 2x·tanαn)/zn + inv αn − inv αan        αF = αan − γa
hFa = ½·[(cosγa − sinγa·tanαF)·dan − zn·cos(π/3 − θ) − (G/cosθ − ρf)]
YFa = 6·hFa·cosαF/(sFn²·cosαn)
La = sFn/hFa        qs = sFn/(2ρF)        YSa = (1,2 + 0,13·La)·qs^[1/(1,21 + 2,3/La)]
Yβ = 1 − min(εβ; 1)·β°/120
```

```
σF0 = Ft/(b·mn)·YFa·YSa·Yε·Yβ·YB     σF = σF0·KA·KV·KFβ·KFα
σF_em = σFM/SFmin·YNT·YδrelT·YRrelT·YX        SF = SFmin·σF_em/σF
```

YB ince gövde faktörüdür ([Gövde](#gövde)); deliksiz dişlide 1'dir. YNT, YδrelT ve
YRrelT varsayılan olarak 1'dir. YX, mn ≤ 5 mm'de 1'dir; daha büyük
modülde malzemenin grubuna göre:

| Grup | YX |
|---|---|
| normal | max(0,85; 1,03 − 0,006·mn) |
| sert | max(0,80; 1,05 − 0,010·mn) |
| döküm | max(0,70; 1,075 − 0,015·mn) |

## Gövde

Delik verilen dişlide, delik ile diş dibi arasında kalan kalınlık denetlenir. Feder
yuvasının ölçüleri (b, t2) mil programındaki DIN 6885 tablosundan delik çapına göre
alınır; yuva yoksa t2 = 0'dır:

```
sR = (df − delik)/2 − t2
sR/h ≥ 1,2          YB = 1
0,5 < sR/h < 1,2    YB = 1,6·ln(2,242·h/sR), not yazılır
sR/h ≤ 0,5          YB = 2,40082 (formülün 0,5'teki değeri) ve sonuç YETERSİZ
```

sR yuvanın ortasında ölçülür; yuvanın köşesi diş dibine daha yakındır:

```
köşe = √[(delik/2 + t2)² + (b/2)²]
köşe ≥ df/2         sR/h ne olursa olsun YB = 2,40082 ve sonuç YETERSİZ
```

Köşe hesabı raporda yalnız bu durumda yazılır.

YB'nin kaynağı ISO 6336-3 ve IACS UR M56'dır. Formül, kendi başına duran bir gövde
içindir; gerçekte mil göbeği içeriden destekler. Bu destek hesaba katılmadığı için
sonuç güvenli taraftadır. Gövde yetmiyorsa deliği küçültün, modülü büyütün ya da
pinyonu mille tek parça yapın. `module_mm: auto` iken gövdesi yetmeyen modül de elenir.

Deliği girilmeyen dişlide YB = 1'dir ve gövde denetlenmez.

Kütle, gövdesi boşaltılmamış (düz disk) dişli içindir:

```
m = ρ·b·A_net        A_net = A − π·delik²/4 − yuva        R = delik/2
yuva = b_y·(R + t2) − [½·b_y·√(R² − b_y²/4) + R²·asin(b_y/(2R))]
```

b_y yuvanın genişliği, yuva da onun delik dairesinin dışında kalan alanıdır. A, diş
profilinin çevrelediği alandır ([Diş profili](#diş-profili)). sR ≤ 0 ise ya da yuvanın
köşesi diş dibine ulaşıyorsa kütle hesaplanmaz.

## Diş profili

Çizimler, STEP modeli ve kütle aynı profili kullanır. Enine kesitte bir dişin yarısı
baştan dibe dört parçadır; R yarıçap, ψ diş ekseninden ölçülen açıdır:

| Parça | Yarıçap | Açı |
|---|---|---|
| Baş yayı | R = da/2 | 0 … ψ(da/2) |
| Evolvent | da/2 … R0 = √[(db/2)² + (mn·L0)²] | ψ(R) = (π/2 + 2x·tanαn)/z + inv αt − inv(acos(db/(2R))) |
| Dip eğrisi | R0 … df/2 | Takımın yuvarlak ucunun açtığı eğri |
| Dip yayı | R = df/2 | π/z − 2E/z … π/z |

L0, evolventin başladığı yerdir; alttan kesilmiş dişte evolvent ile dip eğrisinin
kesiştiği noktadır ([Takım](#takım-alttan-kesme-ve-evolventin-başladığı-yer)). A alanı,
A = z·∮½R²dψ ile bulunur; yalnız dip eğrisinin payı sayısal integraldir.

Kavrama konumunda pinyonun bir dişi çarka, çarkın bir diş boşluğu pinyona bakar.
Pinyon φ kadar dönünce çark ters yönde φ·z1/z2 döner. Ölçüler boşluksuz olduğu için
dişlerin iki yanı da değer.

## Yüzey basıncı

```
ZH = √[2cosβb·cosαwt/(cos²αt·sinαwt)]
ZE = √{1/(π·[(1 − ν1²)/E1 + (1 − ν2²)/E2])}
Zβ = √cosβ
```

ZB ve ZD, basıncı yuvarlanma noktasından tek çift kavramanın iç (pinyon) ve dış (çark)
noktasına taşır:

```
ρC1 = (db1/2)·tanαwt        ρC2 = (db2/2)·tanαwt
ρB1 = sE − pet              ρB2 = Y − ρB1            M1 = √[ρC1·ρC2/(ρB1·ρB2)]
ρD1 = sA + pet              ρD2 = Y − ρD1            M2 = √[ρC1·ρC2/(ρD1·ρD2)]
ZB = max[1; M1 − min(εβ; 1)(M1 − 1)]                 ZD = max[1; M2 − min(εβ; 1)(M2 − 1)]
```

```
pH0 = ZH·ZE·Zε·Zβ·√[Ft/(d1·b)·(u + 1)/u]
pH1 = ZB·pH0·√(KA·KV·KHβ·KHα)        pH2 = ZD·pH0·√(KA·KV·KHβ·KHα)
pH_em = pHlim/SHmin·ZNT·ZL·ZV·ZR·ZW·ZX        SH = SHmin·pH_em/pH
```

ZNT, ZW ve ZX varsayılan olarak 1'dir. ZL, ZV ve ZR yalnız ilgili girdi verildiyse
hesaplanır. σ* iki malzemenin pHlim değerlerinin küçüğü, s ise σ*'ın 850…1200 MPa
arasına kırpılmış değeridir:

```
CL = 0,83 + 0,08(s − 850)/350        ZL = CL + 4(1 − CL)/(1,2 + 134/ν40)²
CV = CL + 0,02                       ZV = CV + 2(1 − CV)/√(0,8 + 32/v)
ρred = ρC1·ρC2/(ρC1 + ρC2)           Rz10 = ½(Rz1 + Rz2)·(10/ρred)^(1/3)
ZR = (3/Rz10)^(0,32 − 0,0002·s)
```

## Karar, modül seçimi ve gerekli modül

İki dişlide de SF ≥ SFmin ve SH ≥ SHmin ise ve delikli dişlide sR > 0,5·h ise (feder
yuvasının köşesi de diş dibine ulaşmıyorsa) sonuç UYGUN, değilse YETERSİZ'dir. Rapor hangi dişlinin neyi sağlamadığını sayılarla yazar
("çark yüzeyi: SH = 0,87 < 1,20").

`module_mm: auto` iken DIN 780'in 1. serisi küçükten büyüğe denenir. Bütün hesap (KV
dahil) her modülde yeniden yapılır ve UYGUN çıkan ilk modül seçilir. Hiçbiri yetmezse
seçim yapılmaz, sonuç YETERSİZ olur.

Raporda ayrıca gerekli modül yazılır. Bu, modül formülünün eldeki modülde hesaplanan
faktörlerle verdiği değerdir; tasarımın sınıra ne kadar yakın olduğunu gösterir:

| Genişlik | Dibe göre | Yüzeye göre |
|---|---|---|
| `width_ratio` (b modülle büyür) | mn·(SFmin/SF)^(1/3) | mn·(SHmin/SH)^(2/3) |
| `width_mm` (b sabit) | mn·(SFmin/SF)^(1/2) | mn·(SHmin/SH) |

SF ve SH iki dişlinin küçüğüdür. Faktörler modülle değiştiği için gerekli modül kesin
sınır değildir; seçim tablosundaki sonuç esastır. Gövde denetimi (sR) bu iki değere
girmez.

## Uyarılar ve notlar

Uyarılar kararı değiştirmez. Kodun sonundaki `_1` pinyonu, `_2` çarkı gösterir.

| Tür | Kod | Koşul |
|---|---|---|
| UYARI | `undercut_1`, `_2` | x < x_min − 0,02: diş alttan kesiliyor; kavrama, kesilen kısım düşülerek hesaplanır |
| UYARI | `interference_1`, `_2` | Y − L_öteki < mn·LF: öteki dişlinin başı, bu dişi açan takımdan daha derine iniyor (girişim); çoğu zaman x1 + x2'yi büyütmek gerekir |
| UYARI | `thin_tip_1`, `_2` | sa < 0,4mn (sertleştirilmiş) ya da 0,25mn |
| UYARI | `notch_range_1`, `_2` | qs, YSa formülünün geçerli olduğu 1…8 aralığının dışında |
| UYARI | `low_contact_ratio` | εα + εβ < 1,1 |
| UYARI | `high_contact_ratio` | εαn > 2: Yε, ZB ve ZD formülleri aynı anda en çok iki diş çiftinin kavradığını kabul eder; sonuç yaklaşıktır |
| UYARI | `kv_range` | KV elle verilmedi ve xv ≥ 10 (z1 ≥ 50 iken xv ≥ 3) |
| UYARI | `wide_face` | ψ, kalitenin sınırını aşıyor: kalite 4–6: 19, 7: 11, 8–9: 8, 10–12: 4,5 |
| UYARI | `pressure_angle` | αwn, 15°…25° dışında |
| NOT | `thin_rim_1`, `_2` | 0,5 < sR/h < 1,2: gövde ince, diş dibi gerilmesi YB ile büyütüldü |
| NOT | `low_line_load` | w < 100 N/mm; faktörler düşük yük kuralıyla alındı |
| NOT | `nonstandard_module` | Verilen modül DIN 780'in 1. serisinde yok |
| NOT | `reversing_safety` | `reversing: true` ama `safety.root` 2'den küçük verilmiş |

- **Girişim.** Kural alttan kesilmiş dişte (LF eksi) de geçerlidir. LF, takımın düz
  kenarının indiği yerdir; öteki dişlinin başı oradan derine inmiyorsa takımın açtığı
  boşlukta kalır.
- **Büyük kavrama oranı.** αn = 20°'de εαn 2'ye ulaşmaz; küçük kavrama açısı ve çok dişle
  ulaşır. Helis dişlide εα değil εαn sayılır.

## Çizimler, STEP modeli ve PDF raporu

**Çizimler.** Seçilen modülle üç PNG yazılır; hiçbir modül yetmiyorsa çizim yoktur.

| Dosya | İçerik |
|---|---|
| `<ad>_cift.png` | İki dişli kavrama konumunda, delikleriyle; yuvarlanma daireleri ve eksen aralığı |
| `<ad>_kavrama.png` | Dişler yuvarlanma noktasında değerken kavrama doğrusu, A–E kavrama bölgesi |
| `<ad>_dis_dibi.png` | Normal kesitte diş, 30° teğetler, sFn, hFa ve diş başındaki kuvvet |

**STEP modeli.** İki dişli, kavrama konumunda tek dosyadadır: `disli_cifti` montajında
`pinyon` ve `cark`. Pinyonun ekseni Z'de, çarkınki x = a'dadır; dişliler z = 0…b
arasındadır. Helis dişlide pinyonun yönü `pinion_hand`'dir (varsayılan sağ), çarkınki
tersidir; genişlik boyunca burulma b·tanβ/(d/2)'dir. Delik gerçek silindirdir, feder yuvası +y yönündedir. Eğriler profil
noktalarından geçen spline'dır (eğri başına 16 nokta). Her dişli tek ve geçerli bir katı
değilse ya da hacmi A_net·b'den 5·10⁻⁴'ten (oran) çok sapıyorsa dosya yazılmaz, hata
verilir. Burulan yüzeyler CAD çekirdeğinde yaklaşık kurulur; az dişli helis pinyonda hacim
1,9·10⁻⁴'e kadar sapar, yüzeyin tam profilden uzaklığı ise mn ≤ 5 mm'de 1 µm dolayındadır.
Modül seçilemediyse, sR ≤ 0 ise ya da yuvanın köşesi diş dibi dairesine ulaşıyorsa model
yoktur. Girişim uyarısı olan çiftte modeldeki
dişler birbirinin içine girer; bu ayrıca yazılır.

**PDF raporu.** Girdiler, numaralı hesap bölümleri, özet, çizimler, varsayımlar ve
kaynaklar. `--step` de verildiyse modelin hacim ve kütleleri özete eklenir. Hiçbir modül
yetmediyse de yazılır; denenen modüllerin tablosu B bölümündedir.

## Arayüz

```bash
python -m streamlit run app.py
```

Üstteki menüden "Dişli çifti" seçilir; sayfanın adresi `/disli`'dir. Kurulum ve arayüzün
genel kuralları [mil belgesindedir](yontem.md#arayüz).

- **Girdiler (sol panel):** Örnek seçilir, kayıtlı tasarım açılır ya da alanlar doldurulur.
  Boş bırakılabilen alanda, boşken geçerli olan değer soluk yazıyla görünür. Bir seçim
  yüzünden gizlenen alanın yazılanı durur ama hesaba ve dosyaya girmez.
- **"Tasarımı kaydet"** komut satırının da açtığı tasarım dosyasını indirir. Yalnız seçili
  alanlar yazılır. Elle yazılan SFmin hep yazılır: boşken geçerli olan değer, dişler iki
  yönde de zorlanınca 1,4'ten 2'ye çıkar.
- **İki dişliye ayrı girilen** faktörde ve Rz'de ikisi de doldurulur ya da ikisi de boş
  bırakılır.
- **Sonuç:** en düşük SF ve SH, hangi dişlide oldukları ve sınırları; altında özet,
  çizimler, denenen modüller (modülü program seçiyorsa), hesap adımları ve uyarılar.
- **Dosyalar:** PDF ve STEP ayrı ayrı ya da birlikte üretilir. STEP üretilemeyecekse düğmesi
  kapalıdır ve nedeni altında yazar. Girdi değişince eski dosyalar silinir.
- Sayfa değişince iki sayfanın da yazılanları, sonuçları ve dosyaları durur. Tarayıcıda
  sayfayı yenilemek yeni bir oturum açar.

### Mile aktarma

"Mile aktar" kutusunda dişli (pinyon ya da çark) ve mildeki yeri (1. ya da 2. eleman)
seçilir. Düğme, mil sayfasındaki forma şunları yazar ve o sayfayı açar:

- elemanın türü (Dişli), yuvarlanma dairesi çapı, kavrama açısı, helis açısı ve helis yönü
  (düz dişlide helis yönü alanı değişmez),
- dişlinin kütlesi (hesaplanabildiyse; Rijitlik sekmesindeki alan),
- milin gücü ve devri,
- güç girişi. Pinyonun çarkı döndürdüğü kabul edilir: çark kendi milinin güç girişidir,
  pinyonun milinde güç girişi öteki elemandır. Çarkın döndürdüğü çiftte güç girişini
  aktarmadan sonra değiştirin.

Değerler [yukarıdaki tablodakilerdir](#kuvvetler-ve-mil-hesabına-girilecek-değerler).
Aktarma, mil sayfasında son yazılanların üzerine yapılır.

**Aktarılmayanlar:** elemanın yeri, kavrama yeri, milin dönüş yönü, elemanın bağlantısı ve
öteki eleman. Bunlar milin yerleşimine bağlıdır; aktarmadan sonra denetleyin. İki mil ayrı
ayrı hesaplanırken millerin dönüş yönleri ters, kavrama yerleri 180° farklı olmalıdır. KA da
aktarılmaz, mil hesabı anma torkuyla yapılır.

Mil sayfasındaki bilgi kutusu ne yazıldığını, milin eski ve yeni gücünü ve devrini gösterir.
Ara milde iki kademenin güçleri ya da devirleri uyuşmuyorsa buradan görülür. "Aktarmayı geri
al" aktarmadan önceki formu getirir; ilk düzenlemeden sonra kutu da düğme de kalkar.

## Hata mı, YETERSİZ mi?

Girdi tutarsızsa ya da böyle bir çift yapılamıyorsa hata verilir. Çift yapılabiliyor
ama dayanmıyorsa sonuç YETERSİZ'dir.

| Durum | Sonuç |
|---|---|
| Aralık dışı değer, bilinmeyen, eksik ya da birlikte verilemeyen alan | Hata |
| Bilinmeyen malzeme, tahrik ya da iş makinesi (geçerli adlar listelenir) | Hata |
| Takımın uç yarıçapı takıma sığmıyor (olabilecek en büyük değer yazılır) | Hata |
| Mil tasarımı bu programla (arayüzde bu sayfada) açıldı | Hata |
| x1 + x2 çok küçük: inv αwt ≤ 0 | Hata |
| Eksen aralığı çok küçük: cosαwt ≥ 1 | Hata |
| Eksen aralığından bulunan x1 ya da x2, −1…1,5 dışında (a_d yazılır) | Hata |
| Diş başı dairesi temel dairenin dışına çıkmıyor: da ≤ db | Hata |
| Diş başı sivri: sa ≤ 0 | Hata |
| Profil kavrama oranı εα < 1: düz dişli kesintisiz kavramaz, helis dişlide de yöntem εα ≥ 1 ister | Hata |
| Feder yuvası istenen dişlide delik yok ya da çapı 12 < d ≤ 50 mm dışında | Hata |
| `cast_iron: true` iken `e_gpa` yok ya da `hardened: true` var | Hata |
| SF < SFmin ya da SH < SHmin | YETERSİZ |
| Gövde yetersiz: sR ≤ 0,5·h ya da feder yuvasının köşesi diş dibine ulaşıyor | YETERSİZ |
| `module_mm: auto` ile serideki hiçbir modül yetmiyor | YETERSİZ |
| Alttan kesme, girişim, ince diş başı ve öteki uyarılar | Yalnız uyarı |

## Tablolar

### Uygulama faktörü KA

| İş makinesi | elektrik motoru | türbin | çok silindirli motor | tek silindirli motor |
|---|---|---|---|---|
| düzgün | 1 | 1,1 | 1,25 | 1,5 |
| hafif darbeli | 1,25 | 1,35 | 1,5 | 1,75 |
| orta darbeli | 1,5 | 1,6 | 1,75 | 2 |
| kuvvetli darbeli | 1,75 | 1,85 | 2 | 2,25 |

### Modül serisi (DIN 780, 1. seri) [mm]

1; 1,25; 1,5; 2; 2,5; 3; 4; 5; 6; 8; 10; 12; 16; 20; 25; 32; 40; 50

### Malzemeler

Hesapta aralığın alt sınırı kullanılır. Bütün malzemelerde ν = 0,3'tür. Tablo
[gear_materials.yaml](../gear_sizing/data/gear_materials.yaml) dosyasındadır.
"Sert." sütunu yüzeyi sertleştirilmiş malzemeyi gösterir. Yoğunluk kır ve küresel
grafitli dökme demirde 7200, siyah temper dökümde 7300, öteki bütün malzemelerde
7850 kg/m³ alınır.

| Grup | Ad | σFM [MPa] | pHlim [MPa] | E [GPa] | YX grubu | Sert. |
|---|---|---|---|---|---|---|
| Kır dökme demir | GG-20 | 80 | 300 | 118 | döküm | – |
| | GG-25 | 110 | 360 | 118 | döküm | – |
| Siyah temper döküm | GTS-35 | 330 | 320 | 170 | döküm | – |
| | GTS-65 | 410 | 460 | 170 | normal | – |
| Küresel grafitli dökme demir | GGG-40 | 370 | 370 | 173 | döküm | – |
| | GGG-60 | 450 | 490 | 173 | normal | – |
| | GGG-100 | 520 | 700 | 173 | normal | – |
| Dökme çelik | GS-52.1 | 280 | 320 | 202 | normal | – |
| | GS-60.1 | 320 | 380 | 202 | normal | – |
| Yapı çeliği | St37 | 250 | 320 | 206 | normal | – |
| | St50 | 350 | 430 | 206 | normal | – |
| | St60 | 410 | 460 | 206 | normal | – |
| | St70 | 460 | 530 | 206 | normal | – |
| Islah çeliği | Ck45N | 320…400 | 430…530 | 206 | normal | – |
| | 34CrMo4V | 430…580 | 530…710 | 206 | normal | – |
| | 42CrMo4V | 450…620 | 580…770 | 206 | normal | – |
| | 34CrNiMo6V | 460…620 | 590…780 | 206 | normal | – |
| | 30CrNiMo8V | 470…640 | 600…790 | 206 | normal | – |
| | 34CrNiMo12.8V | 490…650 | 650…840 | 206 | normal | – |
| Alevle ya da indüksiyonla sertleştirilmiş ıslah çeliği (Ck45, 34CrMo4, 42CrMo4, 34CrNiMo6) | Alevle sertleştirilmiş (dip sert) | 500…750 | 1000…1230 | 206 | sert | evet |
| | Alevle sertleştirilmiş (dip yumuşak) | 300…450 | 1000…1230 | 206 | normal | evet |
| Nitrürlenmiş çelik | 42CrMo4V nitrürlü | 520…740 | 780…1000 | 206 | sert | evet |
| | 16MnCr5V nitrürlü | 520…740 | 780…1000 | 206 | sert | evet |
| Karbonitrürlenmiş çelik | C45N karbonitrürlü | 460…600 | 650…750 | 206 | sert | evet |
| | 16MnCr5N karbonitrürlü | 460…640 | 650…800 | 206 | sert | evet |
| | 42CrMo4V karbonitrürlü | 460…640 | 650…800 | 206 | sert | evet |
| | 34Cr4V karbonitrürlü | 600…900 | 1100…1350 | 206 | sert | evet |
| Nitrürlenmiş nitrasyon çeliği | 31CrMoV9V | 560…840 | 1120…1250 | 206 | sert | evet |
| | 14CrMoV6.9V | 560…840 | 1120…1250 | 206 | sert | evet |
| Sementasyon çeliği | 16MnCr5 | 620…1000 | 1300…1500 | 206 | sert | evet |
| | 15CrNi6 | 620…1000 | 1300…1500 | 206 | sert | evet |
| | 17CrNiMo6 | 620…1000 | 1300…1500 | 206 | sert | evet |

## Ders formülleriyle karşılaştırırken

- **KV.** Ders kitaplarında KV çoğu zaman yalnız hıza ve kaliteye bağlı bir
  diyagramdan okunur. Burada KA·Ft/b'ye de bağlıdır ve düşük yükte büyür. Diyagramdan
  okunan değeri kullanmak için `factors.kv` ile girin.
- **ZB ve ZD.** Ders formüllerinde yüzey basıncı çoğu zaman yuvarlanma noktasında
  hesaplanır; ZB ve ZD yoktur. Karşılaştırmak için `factors: {z_bd: 1}` yazın.
- **Diş dibi.** Kuvvet diş başında kabul edilir ve Yε ile azaltılır. Ders kitabındaki
  form faktörü tablosu başka bir takımla (hf, ρf) hazırlanmışsa YFa farklı çıkar;
  `tool` ile o takımı girin.

## Varsayımlar

- Sürekli çalışma (sonsuz ömür) ve sabit yük. Zamanla değişen yük KA ile hesaba girer;
  sınırlı ömür için `y_nt` ve `z_nt` elle verilebilir.
- Tablodaki malzemede mukavemet aralığının alt sınırı kullanılır.
- KHβ = 1,25 rijit mil ve yatak içindir. Esnek milde ya da konsol dişlide
  `factors.kh_beta` ile daha büyük değer girin.
- Ölçüler boşluksuz anma ölçüleridir; diş kalınlığı payı ve yan boşluk yoktur.
- Deliği girilmeyen dişli dolu gövdelidir; feder yuvasıyla diş dibi arasındaki kalınlık
  denetlenmez. Delikli dişlide denetlenir, milin göbeği desteklemesi sayılmaz.
- Kütle, gövdesi boşaltılmamış (düz disk) dişli içindir.
- `lubrication` yoksa ZL = ZV = ZR = 1'dir.
- Güç kaybı yoktur: T2 = T1·u.

## Kapsam dışı

İç dişli, konik dişli, sonsuz vida ve planet dişli; yenme (scuffing), aşınma ve ısınma
hesaplanmaz. Diş başı ve diş dibi düzeltmeleri ile taşlama kademesi hesaba girmez.

## Doğrulama

Testlerdeki beklenen değerler programdan bağımsız hesaplanmıştır. Bunlara ek olarak:

- **Yayımlanmış örnekler:** KHK Gear Technical Reference'taki üç geometri örneği
  (mutlak 0,001) ve Gediktaş'ın problemlerinden yedi kuvvet ve geometri örneği (%0,1).
- **Takımla açmanın benzetimi:** diş dibi eğrisi nokta nokta çıkarılır, 30° teğet
  noktası sayısal olarak bulunur; sFn, hFa ve ρF formüllerle 10⁻⁴ içinde aynıdır.
  Alttan kesilmiş dişler de denenir.
- **Rastgele 300 çift:** yuvarlanma dairesindeki diş kalınlıklarının toplamı bir adıma
  eşittir; pH0/Zε, iki silindirin Hertz basıncıdır; gerekli modül, modül formüllerinin
  verdiği değerdir; mil programı aynı kuvvetleri bulur.
- **Etki-tepki:** 30 rastgele çiftte pinyon bir mile, çark başka bir mile aktarılır; iki
  dişliye gelen kuvvetlerin düşey, yatay ve eksenel toplamı 10⁻⁵ (oran) içinde sıfırdır.
- **Profil:** noktaları takım benzetiminin açtığı dişle 10⁻⁶ rad içinde aynıdır. 60 rastgele çiftte,
  kavrama boyunca dişler birbirine girmez; girişim uyarısı olan çiftte girer.
- **STEP:** örneklerde katıların hacmi profilden bulunanla 10⁻⁴ (oran) içinde aynıdır; dosya geri
  okunup adlar, yerler, delikler ve helis yönleri denetlenir.
- **Rapor satırları:** rapordaki sayısal satırlar, yazılan sayılardan yeniden hesaplanır.

## Kaynaklar

- DIN 3960 (geometri), DIN 3961 (kalite), DIN 3990 (mukavemet), DIN 780 (modül serisi)
- ISO 6336-1, -2, -3
- IACS UR M56, *Marine gears – load capacity of involute parallel axis spur and helical
  gears* (açık erişim): KV, KFβ, ZL, ZV, ZR, ZB/ZD, YX, YB
- DIN 6885 (feder yuvası ölçüleri)
- KHK, *Gear Technical Reference* (açık erişim): geometrinin sayısal örnekleri
- V. Temiz, *Dişli Çarklar*: KA, malzeme değerleri, genişlik oranı sınırları, KHα ve KFα
- M. Gediktaş ve ark., *Makina Elemanları Problemleri*: sayısal karşılaştırma örnekleri
