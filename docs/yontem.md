# Yöntem, Girdiler ve Varsayımlar

Bu belge hesap yöntemini, girdi alanlarını ve varsayımları ayrıntılı anlatır.
Kısa tanıtım için [README](../README.md) dosyasına bakın. Komutlar projenin ana
klasöründe çalıştırılır.

- [1. Aşama – Statik hesap](#1-aşama--statik-hesap)
- [2. Aşama – Kademeli mil ve yorulma](#2-aşama--kademeli-mil-ve-yorulma)
- [3. Aşama – Rulman ve mil-göbek bağlantısı seçimi](#3-aşama--rulman-ve-mil-göbek-bağlantısı-seçimi)
- [4. Aşama – PDF hesap raporu ve STEP modeli](#4-aşama--pdf-hesap-raporu-ve-step-modeli)
- [5. Aşama – Rijitlik](#5-aşama--rijitlik-sehim-eğim-kritik-devir-ve-burulma)
- [Arayüz](#arayüz)

## 1. Aşama – Statik Hesap

Üzerinde iki eleman (düz ya da helis dişli, kasnak, kaplin) taşıyan, iki yataklı
bir milin statik yükler altında minimum dolu çapını von Mises kriterine göre
hesaplar. Her adımı terminale yazar; kesme, moment, tork ve eksenel kuvvet
diyagramlarını PNG olarak kaydeder. İstenirse PDF hesap raporu ve milin STEP
modelini de üretir (4. aşama). Aynı hesaplar tarayıcıdaki [arayüzden](#arayüz)
de yapılabilir.

### Kurulum ve kullanım

```bash
pip install -r requirements.txt
python -m shaft_sizing examples/ornek.yaml              # PNG: cikti/ornek_diyagramlar.png
python -m shaft_sizing examples/ara_mil.yaml            # iki helis dişlili ara mil
python -m shaft_sizing examples/kasnak_disli.yaml       # konsolda kasnak, yataklar arasında düz dişli
python -m shaft_sizing girdi.yaml --output-dir sonuclar
python -m pytest -v
```

### Girdi dosyası (YAML)

| Alan | Açıklama | Birim |
|---|---|---|
| `power_kw` | İletilen güç | kW |
| `speed_rpm` | Devir | d/dk |
| `bearings.a_mm`, `bearings.b_mm` | Yatak konumları | mm |
| `bearings.locating` | Eksenel kuvveti alan sabit yatak: `A` ya da `B`; isteğe bağlı, varsayılan `A` | – |
| `elements` | Tam iki eleman (aşağıdaki tablo) | |
| `rotation` | Sol uçtan bakınca dönüş: `cw` saat yönü, `ccw` tersi; isteğe bağlı, varsayılan `cw` | – |
| `power_input` | Gücü mile veren eleman: 1 ya da 2; isteğe bağlı, varsayılan 2 | – |
| `extra_loads[]` | Ek kuvvetler; isteğe bağlı: `name`, `x_mm` ve `fy_n`, `fz_n`, `fa_n` bileşenlerinden en az biri | mm, N |
| `material.yield_strength_mpa` | Akma dayanımı Re | MPa |
| `safety_factor` | Emniyet katsayısı S (≥ 1) | – |

`elements` listesindeki her elemanın türü `type` alanındadır. Her sıra ve birleşim olabilir:

| `type` | Zorunlu alanlar | İsteğe bağlı alanlar |
|---|---|---|
| `gear` (dişli) | `x_mm`, `pitch_diameter_mm`, `pressure_angle_deg` | `helix_angle_deg` (β, 0°–45°), `hand` (`right` sağ, `left` sol; β > 0 ise zorunlu), `mesh_angle_deg` |
| `pulley` (kasnak) | `x_mm`, `diameter_mm`, `force_factor` (k ≥ 1) | `pull_angle_deg` |
| `coupling` (kaplin) | `x_mm` | – |

- `pressure_angle_deg`, helis dişlide normal kesitteki kavrama açısıdır (α_n).
- `mesh_angle_deg`: karşı dişlinin dokunduğu yer. `pull_angle_deg`: kayışın mili çektiği yön. İkisinin de varsayılanı 0'dır.
- `force_factor`: k = (S1 + S2)/(S1 − S2). Kol kuvvetleri oranı S1/S2 = 3 ise k = 2, zincirde k ≈ 1.

Tek düz dişli ve kaplinden oluşan tasarım kısa biçimde de yazılabilir; `elements` yerine `gear`
(`x_mm`, `pitch_diameter_mm`, `pressure_angle_deg`) ve `coupling` (`x_mm`) kullanılır. Dişli 1.,
kaplin 2. eleman sayılır. İki biçim aynı dosyada birlikte kullanılamaz.

| Bölüm | `elements` ile | `gear` ve `coupling` ile |
|---|---|---|
| `keys[].location`, `press_fits[].location`, `splines[].location` | 1 ya da 2 (elemanın sırası) | `gear` ya da `coupling` |
| Kütleler (`stiffness`) | `masses_kg: [1. eleman, 2. eleman]` | `gear_mass_kg`, `coupling_mass_kg` |

Örnekler: [ornek.yaml](../examples/ornek.yaml), [ara_mil.yaml](../examples/ara_mil.yaml),
[kasnak_disli.yaml](../examples/kasnak_disli.yaml), [siki_gecme.yaml](../examples/siki_gecme.yaml),
[kamali_mil.yaml](../examples/kamali_mil.yaml).
Eksik, bilinmeyen veya geçersiz bir alan olduğunda program Türkçe bir hata mesajı verir ve 1 çıkış koduyla durur. YAML dosyasında ondalık
ayırıcı noktadır.

A her zaman soldaki yataktır. A yatağı B'nin sağında girilirse iki konum yer değiştirir;
terminalde, PDF'te ve arayüzde "Yataklar soldan sağa sıralandı" notu çıkar. Sabit yatak seçimi
konumuyla taşınır: sağdaki yatak sabit seçildiyse yine sağdaki yatak sabit kalır.

### Eksenler ve yönler

- x mil ekseni boyunca sağa, y yukarı, z mile sol uçtan bakınca sağa doğrudur. Ek kuvvetlerde artı
  yönler de bunlardır: `fy_n` yukarı, `fz_n` sağa, `fa_n` mil boyunca sağa.
- Açılar mile sol uçtan bakınca yukarıdan başlar ve saat yönünde artar: 0° üst, 90° sağ, 180° alt, 270° sol.
- Bir θ açısındaki dışa ve saat yönündeki birim vektörler, (y, z) sırasıyla:
  e_r(θ) = (cosθ, sinθ), e_t(θ) = (−sinθ, cosθ).
- w = +1 saat yönünde, −1 ters yönde dönüştür. s = +1 gücü mile veren, −1 milden güç alan elemandır.

### Modüller

| Modül | Görev |
|---|---|
| `shaft_sizing/models.py` | Veri sınıfları (SI birimleri) |
| `shaft_sizing/input_loader.py` | YAML okuma, doğrulama, SI'ya çevirme |
| `shaft_sizing/elements.py` | Elemanların adları, yönlerin yazıyla karşılığı |
| `shaft_sizing/calculations.py` | Hesaplar (ekrana yazmaz, çizim yapmaz) |
| `shaft_sizing/notch.py` | Otomatik βk: DIN 743-2 formülleri (2. aşama) |
| `shaft_sizing/press_fit.py` | Sıkı geçme: ISO 286 tablosu, geçme seçimi ve emniyetler (3. aşama) |
| `shaft_sizing/spline.py` | Kamalı mil: ISO 14 tablosu, profil seçimi, yan yüzey basıncı, iç çaplı kademeler (3. aşama) |
| `shaft_sizing/report.py` | Terminal raporu |
| `shaft_sizing/plotting.py` | Diyagramlar (PNG) |
| `shaft_sizing/force_plotting.py` | Kuvvet şeması (PNG) |
| `shaft_sizing/pdf_base.py` | PDF raporlarının ortak parçaları (mil ve dişli) |

Hesap fonksiyonları (`solve_reactions`, `compute_distributions`, `analyze_loads`) kuvvetleri ve
torkları liste olarak alır; `build_loads` elemanları ve ek kuvvetleri bu listelere çevirir.

### Hesap yöntemi

1. ω = 2πn/60, T = P/ω. Tork iki eleman arasında T, dışında 0'dır.
2. Elemanların mile etkittiği kuvvetler:
   - **Dişli:** Ft = 2T/d, Fr = Ft·tan α_n/cos β, Fa = Ft·tan β (düz dişlide β = 0).
     - (Fy, Fz) = −Fr·e_r(θ) + w·s·Ft·e_t(θ): Fr mile doğru, Ft gücü veren dişlide dönüş yönündedir.
     - Fx = −h·w·s·Fa; sağ helis için h = +1, sol helis için −1.
     - Fa eksenden d/2 uzakta etkidiği için eğilme momenti orada ΔM = (d/2)·Fx·e_r(θ) kadar sıçrar.
   - **Kasnak:** F = k·2T/D, (Fy, Fz) = F·(cosψ, sinψ).
   - **Kaplin:** yalnız tork iletir. **Ek kuvvet:** eksende etkir, ΔM = 0.
3. Düşey ve yatay düzlemde ayrı ayrı denge:
   R_B = −[Σ F_i·(x_i − x_A) − Σ ΔM_i]/(x_B − x_A), R_A = −Σ F_i − R_B.
   Bileşke tepki R = √(R_y² + R_z²).
4. V(x) = Σ F_i (soldaki kuvvetler), M(x) = Σ [F_i·(x − x_i) + ΔM_i], M = √(M_y² + M_z²).
   İç tork T(x), kesitin sağındaki dış torkların toplamıdır.
5. Eksenel denge: sabit yatağın tepkisi −Σ Fx'tir. İç eksenel kuvvet N(x) = −Σ Fx (soldaki
   kuvvetler, bu tepki dahil); çekme artıdır.
6. σ = 32M/(πd³) + 4|N|/(πd²), τ = 16T/(πd³), σ_eş = √(σ² + 3τ²) ≤ Re/S. N = 0 ise
   d_min = [16·S/(π·Re)·√(4M² + 3T²)]^(1/3); N ≠ 0 ise çap iki tarafta da olduğu için yinelemeyle bulunur.

Süreksizlik noktalarında (yataklar, elemanlar, ek kuvvetler) kesme kuvveti, tork, eksenel kuvvet
ve helis dişlide eğilme momenti hem sol (x⁻) hem sağ (x⁺) limitle hesaplanır. Kritik kesit, en
büyük çapı gerektiren yerdir ve x⁻ ile x⁺ ayrı ayrı değerlendirilir. Diyagramlardaki
sıçramalar dikey çizgi olarak görünür.

### Yük durumları

Burulma değişkense (`fatigue.torque_ratio` R ≠ 1) dişli kuvvetleri de torkla değişir. İletilen
tork r·T iken Ft ve Fx r ile (işaretiyle), Fr |r| ile çarpılır; R < 0'da Ft ve Fa yön değiştirir.
Kayış kuvveti ön gerilmeden geldiği için, ek kuvvetler de sabit oldukları için değişmez.

Hesap r = 1 için, R ≠ 1 ise r = R için, R < 0 ise ayrıca r = 0 için yapılır. Her kesitte, yatakta ve
sehimde en elverişsiz durum alınır; belirleyici durum tam tork değilse raporda "(r = −1)" gibi
yazılır. Tek düz dişli ve kaplinde, ek kuvvet yoksa, bu her zaman tam torktur;
o düzende rapora yük durumu yazılmaz.

### Varsayımlar

- Kuvvetler ve tork, iletilen en büyük torka göre hesaplanır. 1. aşama yorulmayı hesaba
  katmaz; eğilmenin ve burulmanın değişmesi 2. aşamadadır. Darbe ve titreşim incelenmez.
- Yataklar basit mesnettir (mafsal): radyal kuvvet taşır, moment taşımaz. Eksenel kuvvetin
  tamamını sabit yatak alır; öbür yatak eksenel yönde serbesttir.
- Mil ve elemanların ağırlıkları ihmal edilir; önemliyse ek kuvvet olarak girilebilir.
- Dişli kuvvetleri taksimat dairesine etkiyen tekil kuvvetlerdir. Tek dişli ve kaplinde dişlinin
  kavrama yeri, dönüş yönü ve gücün hangi elemandan girdiği düz dişlinin sonucunu değiştirmez.
- Kayış kuvveti tork azalsa da sabit kabul edilir ve kasnağın ortasında, mil ekseninde etkir.
- Kaplin yalnızca tork iletir; radyal kuvvet veya eğilme momenti oluşturmaz.
- Tork iki eleman arasında sabittir; bu aralığın dışında sıfırdır. Kayıplar ihmal edilir.
- Burkulma kontrol edilmez.
- Mil boyunca kesit sabittir; mil dolu ve dairesel kesitlidir. Kademe, kama
  yuvası gibi çentik etkileri yoktur (gerilme yığılma katsayısı 1).
- Enine kesme kuvvetinin oluşturduğu kayma gerilmesi ihmal edilir; yalnızca
  eğilme, burulma ve eksenel kuvvet gerilmeleri hesaba katılır.
- Mil uçları, girdideki en dış konumlardır (yatak, eleman, ek kuvvet).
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
| `sections[]` | `name`, `x_mm`, `notch` ve ya `beta_k` ya da `alpha_k` + `eta_k`. `beta_k: auto` ise βk'yi program hesaplar | – |

Re ikinci kez girilmez; 1. aşamadaki `material.yield_strength_mpa` kullanılır.

**Girdi kontrolleri**
- Kademeler arasında boşluk ya da çakışma olamaz. Kademeler yatakları,
  elemanları, ek kuvvetleri ve tüm kritik kesitleri kapsamalıdır.
- σ_eD < σ_eAk ve Re ≤ Rm olmalıdır.
- `torque_ratio` −1 ile 1 arasında bir sayı olmalıdır.
- βk ≥ 1, αk ≥ 1, 0 ≤ ηk ≤ 1 olmalıdır. Bir kesitte βk ile αk/ηk birlikte verilemez.
- `beta_k: auto` ise `notch` kademe, feder yuvası, sıkı geçme ya da kamalı mil olmalıdır (büyük harf ve ASCII yazım da
  olur). Kademede kesit bir kademe geçişinde durmalı ve o geçişin yarıçapı `cad.fillets` listesinde bulunmalıdır.
  Kamalı milde kesit kamalı bir kademenin içinde ya da kenarında olmalıdır.
- Bilinmeyen bir yüzey adı girilirse geçerli adlar listelenir.

### Hesap

1. Ön çap (yalnızca burulma, bilgi amaçlı): d = [16T/(π·τ_em)]^(1/3)
2. Her kesitte M, T ve N, 1. aşamadaki yük dağılımından bütün yük durumları için alınır.
   - Kesit bir kademe geçişindeyse iki çaptan küçüğü kullanılır. Kamalı kademede çap yerine kamaların iç çapı alınır.
   - Tork, eğilme momenti ya da eksenel kuvvet kesitte sıçrama yapıyorsa x⁻ ve x⁺ ayrı ayrı
     hesaplanır. Emniyet katsayısı küçük olan taraf rapora esas alınır; gerekli çap iki tarafın büyüğüdür.
3. Gerilmeler: σ_eg = 32M/(πd³) (yük durumlarının en büyüğü), τ = 16T/(πd³). Burulma,
   R = Tmin/Tmax oranına göre ortalama ve genliğe ayrılır: τ_bd = τ(1 + R)/2, τ_bg = τ(1 − R)/2.
   Eksenel gerilme de aynı biçimde ayrılır; N₁ tam torktaki, N_R r = R durumundaki eksenel kuvvettir:
   σ_çd = 4·|N₁ + N_R|/(2πd²), σ_çg = 4·|N₁ − N_R|/(2πd²).
4. Eşdeğer gerilmeler: ortalama σ_vm = √(σ_çd² + 3τ_bd²), genlik σ_vg = √((σ_eg + σ_çg)² + 3τ_bg²).
   N = 0 ve R = 1 iken σ_vm = √3·τ ve σ_vg = σ_eg olur.
5. Smith: σ_ed' = min[σ_eD − σ_vm(1 − tan36°), σ_eAk − σ_vm]. σ_vg > 0 ve σ_ed' ≤ 0 ise kesit yetersizdir.
6. S_yorulma = σ_ed'·b0·b1/(βk·σ_vg). σ_vg = 0 ise S = ∞ olur ve raporda "yorulma yok" yazar.
7. S_akma = Re/√((32M/(πd³) + 4|N|/(πd²))² + 3(16|r|T/(πd³))²), yük durumlarının en küçüğü.
   Tek düz dişli ve kaplinde, ek kuvvet yoksa, en küçüğü tam torktadır; R'ye bağlı değildir.
8. Gerekli çap: S_yorulma ≥ S ve S_akma ≥ S koşullarını birlikte sağlayan en
   küçük çaptır. b0 çapla değiştiği için sayısal olarak bulunur (1 mm–2 m
   arasında logaritmik tarama, ardından ikiye bölme). Mevcut çap bu değerle
   karşılaştırılarak UYGUN / YETERSİZ kararı verilir.

### Otomatik βk (`beta_k: auto`)

Program βk'yi DIN 743-2'ye göre eğilme (βk_e), çekme (βk_ç) ve burulma (βk_b) için ayrı ayrı hesaplar.

**Kademe:** d küçük, D büyük çap; r yuvarlatma yarıçapı (`cad.fillets`); t = (D − d)/2. Ölçüler mm, Re MPa.
Kademelerden biri kamalıysa d hesabında onun iç çapı, D hesabında dış çapı kullanılır.

- αk_e = 1 + 1/√[0,62·r/t + 11,6·(r/d)·(1 + 2r/d)² + 0,2·(r/t)³·d/D]
- αk_ç = 1 + 1/√[0,62·r/t + 7·(r/d)·(1 + 2r/d)²]
- αk_b = 1 + 1/√[3,4·r/t + 38·(r/d)·(1 + 2r/d)² + (r/t)²·d/D]
- φ = 1/(4·√(t/r) + 2), d/D ≤ 0,67 ise φ = 0. G'_e = 2,3·(1 + φ)/r (eğilme ve çekme), G'_b = 1,15/r.
- Destek sayısı n = 1 + √G'·10^−(0,33 + Re/712), βk = αk/n. 1'in altında kalan βk 1 alınır.

**Feder yuvası, sıkı geçme ve kamalı mil:** yalnız çekme dayanımına bağlıdır (Rm MPa).

| Çentik | βk_e = βk_ç | βk_b |
|---|---|---|
| Feder yuvası | 3,0·(Rm/1000)^0,38 | 0,56·βk_e + 0,1 |
| Sıkı geçme | 2,7·(Rm/1000)^0,43 | 0,65·βk_e |
| Kamalı mil | 1 + 0,45·(βk_b − 1) | exp(4,2·10⁻⁷·Rm²) |

Bu değerler ders kitaplarındaki yaklaşık tablolardan büyük çıkabilir. Örneğin Rm = 600 MPa'da feder yuvası için
βk_e = 2,47, βk_b = 1,48 bulunur; tablolarda aynı yuva için daha küçük sayılar verilir.

Kamalı milde durum terstir: Rm = 600 MPa'da βk_e = 1,07 ve βk_b = 1,16 bulunur ve bunlar iç çapla hesaplanan gerilmeye
uygulanır. Kitaplarda kamalı mil için verilen 2–3 gibi değerler çoğu kez dış çapa göredir. Böyle bir değeri elle girerken
iç çapa çevirin: (d/D)³ ile çarpın (8×36×42'de 0,63).

Yorulma hesabında 6. adım βk'ler genliğin içine konarak yapılır:
σ_vg,k = √[(βk_e·σ_eg + βk_ç·σ_çg)² + 3·(βk_b·τ_bg)²], S_yorulma = σ_ed'·b0·b1/σ_vg,k.
Üç βk eşitse sonuç elle girilen tek βk ile aynıdır. σ_vm'ye ve akma kontrolüne βk uygulanmaz.
Gerekli çap aranırken βk'ler mevcut ölçülerdeki değerinde kalır. Tablolarda "1,66/1,34" biçiminde
eğilme/burulma değerleri görünür.

**Uyarılar** (genel sonucu değiştirmez):
- Kademede r/t < 0,03 ya da d/D > 0,98 ise αk formülü geçerli olduğu aralığın dışındadır; hesaplanan βk yine kullanılır.
- Kesitin çentik türü oradaki mil-göbek bağlantısına uymuyor: sıkı geçmeli elemanın yerinde çentik "feder
  yuvası"; federli elemanın yerinde βk'si otomatik bir kesitin çentiği "sıkı geçme"; kamalı elemanın yerinde çentik
  "feder yuvası" ya da "sıkı geçme".

### Kapsam uyarısı, tolerans ve tablolar

**Sıfır toleransı:** |M| < 1e-9·M_max ise M = 0, |T| < 1e-9·T ise T = 0
sayılır. M, T ve N'nin üçü de sıfırsa kesit "YÜKSÜZ" olarak raporlanır ve gerekli çap aranmaz.

**Kapsam uyarısı:** Aşağıdaki konumlar kritik kesitler listesinde yoksa
raporun sonunda belirgin bir uyarı çıkar:
- 1. aşamada bulunan kritik kesit (yük durumlarının en elverişsizi),
- M_max'ın olduğu kesit (yük durumlarının en büyüğü),
- çapın değiştiği her kademe geçişi,
- burulma değişkense (R ≠ 1) iki elemanın konumu; buralarda moment olmasa da yorulma vardır,
- feder, sıkı geçme ya da kamalı mil olan yerler (3. aşama),
- sıkı geçmede göbeğin kenarı (x ± b/2), bileşke moment orada göbeğin ortasındakinden büyükse
  (yük durumlarının en büyüğü),
- kamaların, dış çap değişmeden bittiği yer (yanında aynı çapta kamasız bir kademe varsa).

Aynı konum için tek uyarı yazılır. Kritik kesit ile M_max kesiti aynı yerdeyse ikisi tek uyarıda
birleşir; mil-göbek bağlantısı aynı yerdeyse ayrıca yazılmaz.

Bu durumda genel sonuç "UYGUN (eksik kesit var)" (ya da "YETERSİZ (eksik kesit
var)") olarak yazılır.

**Tablolar:** b0 çapa (10–120 mm), b1 ise yüzeye ve Rm'ye (300–1000 MPa) göre
doğrusal interpolasyonla bulunur. Değer tablonun dışındaysa uçtaki değer
kullanılır ve raporda uyarı verilir. Bu, gerekli çap aranırken 10 mm'nin
altına inildiğinde de geçerlidir.

### 2. aşama varsayımları

- Dönen milde eğilme gerilmesi tam değişkendir (genlik σ_eg, ortalama 0). Smith
  diyagramındaki ortalama gerilme σ_vm burulmadan ve eksenel kuvvetten gelir.
- Burulma türü girilmezse burulma sabit kabul edilir (R = 1). Mil sık ters dönüyor ya da
  dur-kalk çalışıyorsa `torque_ratio` değiştirilmelidir; yoksa gerçek emniyet
  hesaplanandan düşük olur.
- Ortalama ve genlik gerilmeleri ayrı eşdeğer gerilmelerde toplanır; eksenel gerilmenin ortalaması
  burulmanın ortalamasıyla, genliği eğilmenin genliğiyle birleşir (V. Temiz, Miller ve Akslar).
  Genliklerin aynı anda etkidiği kabul edilir.
- Çevrim sayısı sınırsızdır (sonsuz ömür). Seyrek dur-kalkta R = 0 güvenli tarafta kalır.
- Smith diyagramının üst sınırı σ_eD + σ_m·tan36° doğrusudur ve σ_eAk'de kesilir.
  Basınç tarafı ve negatif ortalama gerilme incelenmez.
- βk yalnızca genliğe (σ_vg) uygulanır; ortalama gerilmeye ve akma kontrolüne uygulanmaz. Elle girilen
  tek βk eğilme, burulma ve eksenel kuvvet genlikleri için kullanılır; otomatik βk'de üçü ayrıdır.
- Otomatik βk mevcut ölçülerle hesaplanır. Çap ya da yarıçap değişirse hesap yeni ölçülerle yinelenmelidir.
- b0 ve b1 yalnızca yorulma dayanımını düşürür. Akma kontrolünde Re doğrudan kullanılır.
- Kademe geçişinde gerilme hesabı küçük çapla yapılır. Geçişin geometrisi
  (yarıçap, çap oranı) yalnızca βk ile hesaba girer.
- Feder yuvası gibi çentiklerde kesitin zayıflaması ayrıca hesaplanmaz; etkisi βk içindedir. Sıkı geçmenin
  mildeki basıncı yorulma hesabına ayrıca girmez, onun etkisi de βk içindedir.
- Kamalı milde otomatik βk yalnız kama diplerini kapsar. Göbeğin kenar etkisi ve kama çıkışı hesaba katılmaz.
- τ_em yalnızca ön çap için kullanılır. Ön çap karar vermez, bilgi amaçlıdır.
- Kesme kuvvetinin oluşturduğu kayma gerilmesi ihmal edilir.
- Kapsam kontrolünde konumlar 1e-6 mm toleransla karşılaştırılır. Kademe
  geçişi olarak yalnızca çapın değiştiği sınırlar sayılır.
- Hedef emniyet katsayısı, 1. aşamadaki `safety_factor` değeridir.

---

## 3. Aşama – Rulman ve Mil-Göbek Bağlantısı Seçimi

`bearings_design`, `keys`, `press_fits` ve `splines` blokları isteğe bağlıdır. Hepsi kademeli mil
tanımına (`fatigue.steps`) ihtiyaç duyar; `fatigue` bloğu yoksa program
anlaşılır bir hata verir. 1. ve 2. aşama örnekleri değişmeden çalışır.

```bash
python -m shaft_sizing examples/tasarim.yaml
# PNG: cikti/tasarim_diyagramlar.png, cikti/tasarim_profil.png, cikti/tasarim_smith.png
python -m shaft_sizing examples/siki_gecme.yaml         # sıkı geçmeli helis dişli, federli kaplin, otomatik βk
python -m shaft_sizing examples/kamali_mil.yaml         # kamalı mil üzerinde düz dişli, federli kaplin, ters dönen çalışma
```

### Girdiler

```yaml
bearings_design:
  life_hours: 20000          # hedef ömür Lh [saat]
  free_bearing: roller       # isteğe bağlı; serbest yatağın rulmanı: ball bilyalı (varsayılan), roller silindirik makaralı (NU)
  catalog: katalog.yaml      # isteğe bağlı; yol girdi dosyasına göre. Yoksa shaft_sizing/data/bearing_catalog.yaml
keys:
  - {name: Dişli federi, location: gear, hub_width_mm: 40, form: A,     # elements biçiminde location: 1 ya da 2
     p_shaft_allow_mpa: 100, p_hub_allow_mpa: 80, tau_allow_mpa: 60}
press_fits:                  # bir elemanda tek bağlantı olur: feder, sıkı geçme ya da kamalı mil
  - {name: Kaplin sıkı geçmesi, location: coupling, hub_width_mm: 40, hub_outer_mm: 60,
     friction: 0.12, slip_safety: 2, hub_yield_mpa: 335}
```

Katalog YAML'ında iki liste bulunur: `bearings` sabit bilyalı, `roller_bearings` silindirik makaralı
(NU) rulmanlar. Özel katalogda ikincisi isteğe bağlıdır; yalnız `free_bearing: roller` için gerekir.
Her rulmanda `name`, `d_mm`, `D_mm`, `B_mm`, `C_kn` ve `C0_kn` alanları vardır. Bilyalıda bileşik yük
katsayısı `f0` isteğe bağlıdır; yatak eksenel yük taşıyorsa gerekir. Aynı ad iki listede birden
olamaz. Her elemana en fazla bir bağlantı tanımlanabilir: feder, sıkı geçme ya da kamalı mil.

`press_fits` alanları:

| Alan | Açıklama | Birim |
|---|---|---|
| `name`, `location` | Geçmenin adı; elemanın yeri (`keys` ile aynı) | – |
| `hub_width_mm` | Göbek genişliği b | mm |
| `hub_outer_mm` | Göbek dış çapı D_G. Çıkıntılı göbekte göbeğin, düz dişlide diş dibinin çapı | mm |
| `friction` | Sürtünme katsayısı μ, 0 ile 1 arasında | – |
| `slip_safety` | Kaymaya karşı istenen emniyet k (≥ 1) | – |
| `hub_yield_mpa` | Göbeğin akma sınırı. Dökme demirde yerine çekme dayanımı yazılır | MPa |
| `fit` | `auto` (varsayılan) ya da `H7/r6`, `H7/s6`, `H7/t6`, `H7/u6`, `H7/x6`, `H7/z6` | – |
| `yield_safety` | Göbekte ve milde istenen akma emniyeti; varsayılan 1,2 | – |
| `rz_shaft_um`, `rz_hub_um` | Yüzey pürüzlülüğü Rz; varsayılan 6,3 ve 10 | µm |
| `hub_e_gpa`, `hub_poisson` | Göbeğin E ve ν değerleri; varsayılan 210 ve 0,3 | GPa, – |
| `hub_density_kg_m3` | Göbeğin yoğunluğu; varsayılan 7850 | kg/m³ |
| `hub_expansion_um_m_k` | Göbeğin ısıl genleşme katsayısı α_G; varsayılan 12 | µm/(m·K) |

`fit` ve altındaki alanlar isteğe bağlıdır. Milin E'si ve yoğunluğu rijitlik hesabındaki değerlerdir;
`stiffness` yoksa 210 GPa ve 7850 kg/m³ alınır. Milin ν'sü 0,3'tür.

Kamalı mil `splines` listesiyle tanımlanır:

```yaml
splines:
  - {name: Dişli kamaları, location: gear, hub_width_mm: 40, p_allow_mpa: 40, centering: side}
```

| Alan | Açıklama | Birim |
|---|---|---|
| `name`, `location` | Bağlantının adı; elemanın yeri (`keys` ile aynı) | – |
| `hub_width_mm` | Göbek genişliği b; kamaların taşıyan boyu | mm |
| `p_allow_mpa` | p_em, kamaların yan yüzeyinde izin verilen basınç | MPa |
| `centering` | `inner` içten merkezleme (varsayılan) ya da `side` yandan merkezleme; isteğe bağlı | – |

### Rulman seçimi

1. F, yatağın bileşke tepkisidir (1. aşama), yük durumlarının en büyüğü. İç çap, yatağın oturduğu
   kademenin çapıdır.
2. L = 60·n·Lh/10⁶ [milyon devir], C_gerekli = F·L^(1/3). Eksenel yük varsa F yerine aşağıdaki P kullanılır.
3. Statik emniyet s0 = C0/F en az 1 olmalıdır (makaralı rulmanda 1,5).
4. Adaylar şu koşulları birlikte sağlamalıdır: iç çap uyuyor, C ≥ C_gerekli, s0 yetiyor,
   rulman genişliği kademeye sığıyor. Sığma koşulu: rulman yatak konumuna
   ortalanır ve tek bir kademenin içinde kalır. Adaylar arasından dış çapı en
   küçük olan seçilir (eşitlikte C'si büyük olan).
   - C'si yeten rulman var ama hiçbirinin s0'ı yetmiyorsa bunlardan C0'ı en büyük olan yazılır ve
     sonuç YETERSİZ olur. s0 yalnız çok yavaş dönen millerde belirleyicidir.
5. Seçilen rulman için gerçek ömür Lh = (C/F)³·10⁶/(60n) hesaplanır.
6. F = 0 ise yatak yüksüz sayılır: C_gerekli = 0, ömür ve s0 sonsuzdur. Yine
   de sığan rulmanlar arasından dış çapı en küçük olan seçilir.

**Bileşik yük (radyal ve eksenel):** Fr = |R|, Fa = |Σ Fx|. Fa yalnız sabit yataktadır, öbüründe 0'dır.
Fa > 0 iken her aday için ayrı ayrı q = f0·Fa/C0 hesaplanır; e ve Y tablodan doğrusal ara değerle bulunur
(q < 0,3 ise ilk sütun):

| q | 0,3 | 0,5 | 0,9 | 1,6 | 3,0 | 6,0 |
|---|---|---|---|---|---|---|
| e | 0,22 | 0,24 | 0,28 | 0,32 | 0,36 | 0,43 |
| Y | 2,0 | 1,8 | 1,6 | 1,4 | 1,2 | 1,0 |

- Fa/Fr > e ise P = max(Fr, 0,56·Fr + Y·Fa), değilse P = Fr.
- P0 = max(Fr, 0,6·Fr + 0,5·Fa).
- C_gerekli = P·L^(1/3), Lh = (C/P)³·10⁶/(60n), s0 = C0/P0.
- q > 6 ise aday elenir: "eksenel yük bu rulman için fazla".
- Birden çok yük durumunda P ve P0'ın en büyüğü alınır.

X, Y ve e değerleri normal boşluklu sabit bilyalı rulman içindir (V. Temiz, Rulmanlı Yataklar). f0
değerleri SKF kataloğundandır; 6007, 6207 ve 6307'de NSK'nın 14,8, 13,8 ve 13,2 değerleri yuvarlandı.

**Serbest yatakta silindirik makaralı rulman (`free_bearing: roller`):** Sabit yatak her zaman
bilyalıdır; öbür yatağın rulmanı yalnız `roller_bearings` listesinden seçilir. NU tipinde mil ısınıp
uzadıkça rulmanın içinde kayar.

| | Sabit bilyalı | Silindirik makaralı (NU) |
|---|---|---|
| Eşdeğer yük | P, P0 (yukarıdaki kural) | P = P0 = Fr |
| Gerekli C | P·L^(1/3) | P·L^(3/10) |
| Ömür Lh | (C/P)³·10⁶/(60n) | (C/P)^(10/3)·10⁶/(60n) |
| En küçük s0 | 1 | 1,5 |

Üsler ve s0 sınırları V. Temiz, Rulmanlı Yataklar'dandır; NU 2 ve NU 3 serisinin ölçüleri ve yük
sayıları SKF kataloğundandır. Makaralı rulmanda iki uyarı vardır, ikisi de sonucu değiştirmez:

- En büyük Fr < 0,02·C ise makaralar kayabilir; bilyalı rulman daha uygundur (SKF, gerekli en küçük
  yük). F = 0 iken de yazılır.
- NU tipi rulman en çok 4′ (1,1636·10⁻³ rad) eğim kaldırır (SKF, NU 2 ve NU 3 serileri). Rijitlik
  hesabı varsa ve milin o yataktaki eğimi bunu aşıyorsa uyarı yazılır.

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
5. Feder takılan yer kritik kesitler listesinde yoksa ve o yer için başka kapsam uyarısı
   çıkmadıysa uyarı yazılır.
6. Feder eksenel kuvvet taşımaz. Helis dişlide feder varsa program, eksenel kuvvetin omuz, burç ya da
   segmanla karşılanması gerektiğini not olarak yazar.

### Sıkı geçme seçimi

d, elemanın oturduğu kademenin çapıdır; 10 mm'den büyük, en çok 120 mm olabilir. Göbek federdeki gibi elemana
ortalanır ve tek bir kademenin içinde kalır. Formüllerde uzunluk mm, basınç MPa'dır; sıkılıklar çapta ölçülür.

1. Taşınacak kuvvet: F = √[(2T/d)² + Fa²]. T tam tork, Fa dişlinin eksenel kuvvetidir (kasnak ve kaplinde 0).
   Eksenel kuvveti de geçme taşıdığı için ayrıca omuz gerekmez.
2. Q = d/D_G, K = (1/E_G)·[(1 + Q²)/(1 − Q²) + ν_G] + (1/E_M)·(1 − ν_M). Sıkılık Z ile basınç p arasında Z = p·d·K vardır.
3. Kayıplar: pürüzlerin ezilmesi G = 0,8·(Rz_mil + Rz_göbek); dönerken göbeğin milden fazla açılması
   ΔU_ω = 2·(u_G − u_M). a = d/2, c = D_G/2 iken
   u_G = ρ_G·ω²·a·[(1 − ν_G)·a² + (3 + ν_G)·c²]/(4·E_G), u_M = ρ_M·ω²·a³·(1 − ν_M)/(4·E_M) (SI birimleriyle).
4. Gereken: p_ger = k·F/(π·d·b·μ), Z_ger = p_ger·d·K, U_ger = Z_ger + G + ΔU_ω.
5. Her geçme için U_min = ei − IT7, U_maks = ei + IT6 (H7 deliğin alt sapması 0'dır).
   - En gevşek hal: p_min = max(0, U_min − G − ΔU_ω)/(d·K), S_kayma = π·d·b·μ·p_min/F.
   - En sıkı hal: p_maks = max(0, U_maks − G)/(d·K). Mil dururken dönme kaybı olmadığı için düşülmez.
   - Göbek: σ_göbek = p_maks·√(3 + Q⁴)/(1 − Q²), S_göbek = Re_göbek/σ_göbek. İç yüzdeki von Mises gerilmesidir.
     Bazı kaynaklar bunun yerine 2p/(1 − Q²) kullanır; o formül daha düşük emniyet verir.
   - Mil: σ_mil = √[(σ_e + |σ_ç| + p_maks)² + 3τ²], S_mil = Re/σ_mil. Göbeğin sol kenarı, ortası (x⁻, x⁺) ve
     sağ kenarı ile bütün yük durumlarının en elverişsizi alınır.
   - Göbeğin takılma sıcaklığı t = 20 + (U_maks + d/1000)/(α_G·d); d/1000 takma boşluğudur.
     Presleme kuvveti F_pres = π·d·b·μ·p_maks.
6. `fit: auto` iken S_kayma ≥ k olan en gevşek geçme seçilir. Dayanım seçimi değiştirmez; daha sıkı geçme gerilmeyi
   yalnız artırır.
7. S_kayma ≥ k, S_göbek ≥ `yield_safety` ve S_mil ≥ `yield_safety` ise UYGUN, değilse YETERSİZ'dir; neden sayılarla
   yazılır ("göbek akma emniyeti 1,05 < 1,2").

ISO 286 değerleri (µm). Aralığın üst sınırı aralığa girer: d = 30 mm, 24–30 satırındadır.

| d [mm] | IT7 | IT6 | r6 | s6 | t6 | u6 | x6 | z6 |
|---|---|---|---|---|---|---|---|---|
| 10–14 | 18 | 11 | 23 | 28 | – | 33 | 40 | 50 |
| 14–18 | 18 | 11 | 23 | 28 | – | 33 | 45 | 60 |
| 18–24 | 21 | 13 | 28 | 35 | – | 41 | 54 | 73 |
| 24–30 | 21 | 13 | 28 | 35 | 41 | 48 | 64 | 88 |
| 30–40 | 25 | 16 | 34 | 43 | 48 | 60 | 80 | 112 |
| 40–50 | 25 | 16 | 34 | 43 | 54 | 70 | 97 | 136 |
| 50–65 | 30 | 19 | 41 | 53 | 66 | 87 | 122 | 172 |
| 65–80 | 30 | 19 | 43 | 59 | 75 | 102 | 146 | 210 |
| 80–100 | 35 | 22 | 51 | 71 | 91 | 124 | 178 | 258 |
| 100–120 | 35 | 22 | 54 | 79 | 104 | 144 | 210 | 310 |

r6 … z6 sütunları milin alt sapması ei'dir. t6 yalnız 24 mm'den büyük çaplarda vardır.

**Takma sıcaklığı (DIN 7190):** t > 200 °C ise malzeme sınırları not olarak yazılır: yapı çeliği 350, ıslah çeliği 300,
yüzeyi sertleştirilmiş çelik 250, sementasyonlu çelik 200 °C. t > 350 °C ise not yerine uyarı çıkar: presle takın,
mili de soğutun ya da daha gevşek geçme seçin.

Formüller V. Temiz, Mil-Göbek Bağlantıları'ndandır; tolerans ve sapmalar ISO 286'dan alınmıştır.

### Kamalı mil seçimi

Elemanın oturduğu kademenin çapı kamaların dış çapı D'dir ve kamalar kademe boyunca açılır. Program paralel yanlı
profili ISO 14 tablosundan D'ye göre seçer: z kama sayısı, d iç çap, B kama genişliği.

| Seri | Profiller z×d×D (B) [mm] |
|---|---|
| hafif seri | 6×23×26 (6), 6×26×30 (6), 6×28×32 (7), 8×32×36 (6), 8×36×40 (7), 8×42×46 (8), 8×46×50 (9), 8×52×58 (10), 8×56×62 (10), 8×62×68 (12), 10×72×78 (12), 10×82×88 (12), 10×92×98 (14), 10×102×108 (16), 10×112×120 (18) |
| orta seri | 6×11×14 (3), 6×13×16 (3,5), 6×16×20 (4), 6×18×22 (5), 6×21×25 (5), 6×23×28 (6), 6×26×32 (6), 6×28×34 (7), 8×32×38 (6), 8×36×42 (7), 8×42×48 (8), 8×46×54 (9), 8×52×60 (10), 8×56×65 (10), 8×62×72 (12), 10×72×82 (12), 10×82×92 (12), 10×92×102 (14), 10×102×112 (16), 10×112×125 (18) |

Her D'nin tek profili vardır; yalnız D = 32 mm'de iki tane bulunur. Orada önce hafif seri denenir, basınç yetmezse orta
seri; o da yetmezse sonuç orta seriyle YETERSİZ yazılır.

1. r_m = (d + D)/4, h = (D − d)/2, Ft = T/r_m. T tam torktur.
2. Yan yüzey basıncı p = Ft/(h·b·z·k). k yükü taşıyan kamaların payıdır: içten merkezlemede 0,75, yandan merkezlemede 0,9.
3. Gereken göbek boyu l_ger = Ft/(h·z·k·p_em).
4. p ≤ p_em ise UYGUN, değilse YETERSİZ'dir ("yan yüzey basıncı 44,70 > 40 MPa"). Sonuç genel sonuca katılır.

ISO 14 içten merkezlemeyi tanımlar; yandan merkezleme aynı ölçülerle hesaplanır. Göbek federdeki gibi elemana ortalanır ve
kademenin içinde kalır. Kamalı kademede yatak ya da öbür eleman olamaz; varsa kademe ikiye bölünür. İki eleman aynı
kamaların üstündeyse kademe aralarında bölünür, iki parçaya da aynı dış çapla kamalı mil yazılır.

Kamalı kademede iki çap vardır:

| Çap | Kullanıldığı yer |
|---|---|
| İç çap d | Eğilme, çekme ve burulma gerilmesi, akma, b0, mevcut çap; rijitlikte I, A ve kütle; burulma açısı; kamalı göbeğin montajı |
| Dış çap D | Yuvarlatma sınırları, öbür parçaların montajı, omuz kontrolü, STEP modeli, profil çizimi |

Kademe kenarındaki kesitin çapı iki kademenin hesap çapının küçüğüdür (kamalıda d). Otomatik kademe βk'sinde küçük çap
budur, büyük çap iki dış çapın büyüğüdür.

Kamalı mil eksenel kuvvet taşımaz; helis dişlide bu bir not olarak yazılır. Burulma değişkense (R ≠ 1) p_em değişken yüke
göre girilmelidir; program bunu da hatırlatır.

Hesap V. Temiz, Mil-Göbek Bağlantıları'ndan, profiller ISO 14'ten alınmıştır.

### Montaj ve çakışma

- **Montaj:** Her rulman ve eleman milin en az bir ucundan yerine
  takılabilmelidir. Elemanın oturduğu kademeden mil ucuna kadar o taraftaki
  hiçbir kademe çapı oturma çapından büyük olmamalıdır. Kamalı göbeğin deliği
  kamaların iç çapındadır; geçeceği kademelerin çapı en çok d olabilir. Aynı profille
  kamalı kademe göbeğe engel değildir: kamalar aynı hizada açılır, göbek üstünden kayar.
  İki taraf da engelliyse sonuç YETERSİZ olur ("monte edilemez"). Raporda ve parça
  listesinde her elemanın takılabildiği uç yazılır (sol / sağ / iki uçtan).
  Monte edilemeyen elemanın parça listesindeki durumu da YETERSİZ olur. Rulmanın
  hesap adımlarında "Seçim sonucu: UYGUN; montaj: YETERSİZ" gibi iki sonuç ayrı yazılır.
- **Çakışma:** Rulman genişlikleri ve göbek genişlikleri mil ekseni boyunca
  üst üste binmemelidir. Binerse YETERSİZ olur ve çakışan iki eleman yazılır.
  Uç uca değmek serbesttir.
- Sığma ve çakışma karşılaştırmalarında 1e-9 m tolerans kullanılır. Örneğin
  kademe sınırına tam değen bir göbek sığar sayılır.

### Eksenel kuvvetin dayandığı yüzeyler

Feder ve kamalı mil eksenel kuvvet taşımaz; bunlarla bağlanan helis dişlinin ve sabit yatağın bir omza, burca, segmana ya da somuna
dayanması gerekir. Eksenel kuvvet varsa program kademe çaplarından omuz olup olmadığına bakar:

1. Helis dişli: Fx sağa ise dişli sağ yüzünden, sola ise sol yüzünden dayanır.
2. Sabit yatak: Σ Fx mili sağa itiyorsa iç bilezik sol yüzünden, sola itiyorsa sağ yüzünden tutulur;
   mil, bileziği o yandaki omuzla iter.
3. O yandaki ilk farklı çaplı kademenin çapı oturma çapından büyükse omuz vardır. Küçükse ya da o yanda
   başka kademe yoksa (mil ucu) omuz yoktur.
4. Boşluk, omuz ile o yandaki yüz arasındaki uzaklıktır. Yüzün yeri dişlide bağlantının göbek
   genişliğinden, yatakta seçilen rulmanın B'sinden bulunur; genişlik belli değilse boşluk yazılmaz.
   Boşluk varsa araya burç konur ya da kademe sınırı kaydırılır. Omuzdan önce aynı çapta başka bir
   parça duruyorsa "arada 2. dişli var" gibi yazılır; kuvvet omza o parçadan geçer, burçlar parçaların
   arasına konur.
5. Bütün yük durumlarına bakılır. R < 0'da kuvvet yön değiştirdiği için iki yön de yazılır; her yönde o
   yöndeki en büyük kuvvet verilir.

Sıkı geçmeli dişlinin eksenel kuvvetini geçme taşır. Onun için omuz aranmaz; satırında kuvvetin kayma hesabına
katıldığı yazar.

Omuz yoksa yerler tek bir notta toplanır. Kontrol genel sonuca katılmaz. Kasnak, kaplin ve ek kuvvet
için satır yazılmaz.

### Hata mı, YETERSİZ mi?

| Durum | Sonuç |
|---|---|
| Kademe çapı katalogda yok (mevcut iç çaplar listelenir) | Hata |
| Kademe çapı feder tablosunun dışında (≤ 12 veya > 50 mm) | Hata |
| Göbek kademeye sığmıyor; yatak ya da eleman tam kademe geçişinde | Hata |
| Bir elemanda birden fazla bağlantı (feder, sıkı geçme, kamalı mil) | Hata |
| Göbek dış çapı oturduğu mil çapını aşmıyor ya da dişlinin taksimat (kasnağın kendi) çapına ulaşıyor | Hata |
| Sıkı geçmede d ≤ 10 ya da > 120 mm; elle seçilen H7/t6, d ≤ 24 mm'de | Hata |
| μ, k, akma emniyeti, ν ya da Rz izin verilen aralıkta değil; bilinmeyen geçme adı | Hata |
| Kamalı kademenin çapı ISO 14 tablosunda yok (geçerli çaplar listelenir) | Hata |
| Kamalı kademede yatak ya da öbür eleman da var | Hata |
| Kamalı milde b ya da p_em sıfır ya da eksi; bilinmeyen merkezleme | Hata |
| Otomatik "kamalı mil" kesiti kamalı bir kademenin içinde ya da kenarında değil | Hata |
| `beta_k: auto` ama çentik türü uygun değil, kademe geçişi ya da yuvarlatma yarıçapı yok | Hata |
| Yatak eksenel yük taşıyor ama özel katalogda `f0` yok | Hata |
| `free_bearing: roller` seçili ama özel katalogda `roller_bearings` yok; aynı ad iki listede birden | Hata |
| Serbest yatağın kademe çapı için makaralı rulman yok (listedeki iç çaplar yazılır) | Hata |
| Uygun rulman yok (C yetmiyor, kademeye sığmıyor ya da eksenel yük fazla) | YETERSİZ |
| C'si yeten hiçbir rulmanın s0'ı yetmiyor (bilyalıda 1, makaralıda 1,5) | YETERSİZ |
| Feder boyu Lmax'ı ya da göbek genişliğini aşıyor | YETERSİZ |
| Hiçbir geçme kaymaya yetmiyor; göbekte ya da milde akma emniyeti yetmiyor | YETERSİZ |
| Kamaların yan yüzey basıncı p_em'i aşıyor | YETERSİZ |
| Eleman monte edilemiyor; rulman ve göbek çakışıyor | YETERSİZ |
| Makaralı rulmanda yük çok az ya da yataktaki eğim 4′ sınırını aşıyor | Yalnız uyarı |
| Kesitin çentik türü mil-göbek bağlantısına uymuyor; otomatik βk'de r/t ya da d/D aralık dışında | Yalnız uyarı |
| Göbeğin takılma sıcaklığı 350 °C'yi aşıyor | Yalnız uyarı |
| Göbeğin takılma sıcaklığı 200 °C ile 350 °C arasında | Yalnız not |
| Eksenel kuvvetin dayanacağı omuz yok; helis dişli federle ya da kamalı mille bağlı | Yalnız not |
| Burulma değişken ve federli ya da kamalı bağlantı var | Yalnız not |

**Genel sonuç:** Yorulma kesitleri, rulmanlar, federler, sıkı geçmeler, kamalı miller, montaj ve çakışma
kontrollerinden herhangi biri YETERSİZ ise genel sonuç da YETERSİZ olur. Eksik
kesit varsa "(eksik kesit var)" eki yazılır.

### 3. aşama varsayımları

- **Eksenel yükü yalnız sabit yatağın rulmanı taşır.** Eksenel kuvvet yoksa rulmanlar
  yalnızca radyal yük taşır (P = F).
- **Omuz kontrolü yalnız kademe çaplarına bakar.** Omuz yüksekliği, segman ve somun hesaplanmaz.
  Eksenel kuvvet yoksa rulmanların eksenel tespiti hiç kontrol edilmez.
- Bilyalı serbest yatağın eksenel yönde gerçekten kayabildiği incelenmez. NU tipi rulman eksenel
  kuvvet taşımaz ve mil uzayınca içinde kayar; bu yüzden iki bileziği de eksenel yönde tutulmalıdır.
- Ömür L10'dur (güvenilirlik %90). a1, a23 gibi düzeltme katsayıları ve
  işletme faktörü kullanılmaz. Devir sabittir.
- Rulman ömrü, yük durumları arasında değişse de sürekli en büyük eşdeğer yükle hesaplanır.
- Rulman ve göbek, ait oldukları elemanın konumuna ortalanır.
- Feder tam torku iletir ve yükün yan yüzeylere düzgün yayıldığı kabul edilir.
  Feder yuvasının mil mukavemetine etkisi 2. aşamadaki βk ile hesaba girer.
- Feder hesabı burulma türünden etkilenmez. Burulma değişkense (R ≠ 1) emniyet değerleri
  (p_mil, p_göbek, τ) değişken yüke göre girilmelidir; program bunu not olarak yazar.
- Sıkı geçmede mil dolu, göbek D_G dış çaplı düz halkadır; gerilmeler elastiktir. Göbeğin gövdesinin ve dişlerin
  göbeği sertleştirmesi hesaba katılmaz.
- Radyal kuvvetin ve devrilme momentinin sıkı geçmedeki yüzey basıncına etkisi hesaba katılmaz.
- Sıkı geçmede mil ve göbek çalışırken aynı sıcaklıktadır; farklı malzemelerde sıcaklığın sıkılığa etkisi hesaplanmaz.
- Kamalar kademe boyunca açılır; dayanım ve rijitlik kamaların iç çapıyla hesaplanır. Yükün payı k dışında yük dağılımı
  incelenmez.
- Montaj kontrolünde yalnızca kademe çapları dikkate alınır. Sıkı geçme dışındaki geçme toleransları,
  segman yuvaları ve diğer elemanların montaj sırası hesaba katılmaz. Çapı
  oturma çapına eşit olan bir kademe montaja engel sayılmaz.
- Profil çiziminde dişli taksimat çapıyla, kasnak kendi çapıyla, kaplin ise sembolik yükseklikle çizilir.
  Kamalı kademe dış çapla çizilir, iç çapı ince çizgiyle gösterilir.
  Bilyalı rulman daireyle, makaralı rulman dikdörtgenle gösterilir.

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
| `density_kg_m3` | Yoğunluk. Yazılmazsa `stiffness` bloğundaki değer, o da yoksa 7850 |
| `report.project`, `report.author` | PDF kapağı |
| `report.sources` | PDF kaynak listesi; verilmezse genel bir ifade yazılır |
| `report.assumptions` | PDF'te "Kullanıcı kabulleri" başlığıyla görünür |

**Hata verilen durumlar:** r yarıçap farkından küçük değil; verilen x'te kademe
geçişi yok; aynı geçişe iki yuvarlatma; yuvarlatma ya da pah kademeye sığmıyor.

**Uyarı ve notlar (genel sonucu değiştirmez):**
- r, d/20–d/10 aralığının dışında (d: küçük çap; sınır değerler aralıkta sayılır).
- r/d < 0,1: βk≈1,5 tablo değeri r/d = 0,1 içindir; αk/ηk ile kontrol edilmeli. βk'si otomatik kademede yazılmaz.
- Rulman ya da göbek yuvarlatma bölgesiyle kesişiyor: gereken pah veya köşe
  yarıçapı yazılır. Bölge, omuzdan küçük çap tarafına doğru r uzunluğundadır.
  Bölgeye yalnızca ucuyla değen ve büyük çap tarafında kalan elemanlar uyarı almaz.
  Omuza tam değmeyen elemanda da r'den büyük pah istenir; bu güvenli taraftadır.

### STEP modeli

- Yalnızca mil: kademeler, yuvarlatmalar, uç pahları, feder yuvaları ve kamalar. Birim mm, tek katı.
- Mil ekseni X'tir. Yuvalar +Z tarafında, aynı hizada ve elemana ortalıdır.
- Yuva derinliği t1, mil yüzeyinin en üst noktasından ölçülür. Form A yuvarlak, form B düz uçludur.
- Kamalı kademede kama araları kademe boyunca iç çapa kadar boşaltılır, bir kama +Z yönündedir. Oluklar kademenin
  içinde kalan omuz yuvarlatmasını ve uç pahını da keser. Kama dibi yuvarlatması ve kama çıkışı çizilmez.
  Profilin alanı: A = π·d²/4 + z·∫ [√(D²/4 − t²) − √(d²/4 − t²)] dt, t = −B/2 … B/2.
- `keys` yoksa yuvasız, `cad` yoksa yuvarlatmasız ve pahsız üretilir. Sıkı geçme yerinde mil düz kalır.
- Uygun boyu bulunamayan federin yuvası çizilmez ve uyarı verilir.
- Hacim ve kütle CAD modelinden gelir; PDF'te görünmeleri için `--step` de verilmelidir.

### PDF raporu

Hesap adımları terminal raporuyla aynı fonksiyonlardan, tablolar sonuç
nesnelerinden gelir; PDF modülü hesap yapmaz. Kapakta genel sonuç ve uyarı
sayısı, özet bölümünde uyarı listesi ve YETERSİZ gerekçeleri bulunur. matplotlib
ile gelen DejaVuSans, DejaVuSans-Bold ve DejaVuSansMono fontları gömülür.
Bölümler sayfada 60 mm'den az yer kaldıysa yeni sayfada başlar; hesap satırları yalnız bir
büyüklüğün ilk satırında bölünür.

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
| `gear_mass_kg`, `coupling_mass_kg` ya da `masses_kg` | Elemanların kütlesi [kg]; 0 olabilir. `elements` biçiminde `masses_kg: [1. eleman, 2. eleman]` | zorunlu |
| `e_gpa`, `g_gpa` | Elastisite ve kayma modülü [GPa] | 210, 81 |
| `density_kg_m3` | Yoğunluk; `cad` bloğunda da yazılmışsa oradaki kullanılır. Yalnız burada yazılmışsa STEP kütlesi de bununla hesaplanır | 7850 |
| `shear_deformation` | Kayma etkisi (`true` / `false`). `false`: ders kitaplarındaki basit kiriş teorisi | `true` |
| `limits.deflection_ratio` | Sehim sınırı / yataklar arası uzaklık l | 0,0005 |
| `limits.slope_rad` | Eğim sınırı [rad] | 0,001 |
| `limits.twist_rad_per_m` | Önerilen burulma sınırı [rad/m] | 0,005 |
| `limits.critical_low`, `limits.critical_high` | Yasak n/n_kr bölgesi | 0,85 ve 1,25 |

Kayma etkisi açıkken ν = E/(2G) − 1 değeri 0 ile 0,5 arasında olmalıdır; değilse E ve G
birbiriyle uyumsuzdur ve program hata verir.

### Rijitlik hesabı

1. Mil, Timoshenko kiriş elemanlarına bölünür. Mil uçları, kademe sınırları, yataklar,
   elemanlar ve ek kuvvetlerin yerleri düğümdür; en büyük eleman boyu mil boyunun 1/120'sidir.
   - Kesit katsayısı: κ = 6(1 + ν)/(7 + 6ν) (dolu daire). E = 210, G = 81 GPa için ν = 0,2963, κ = 0,8861.
   - L boyundaki elemanın kayma oranı: Φ = 12·E·I/(κ·G·A·L²).
   - Rijitlik matrisi: K = E·I/[L³(1 + Φ)] ·
     [[12, 6L, −12, 6L], [6L, (4 + Φ)L², −6L, (2 − Φ)L²], [−12, −6L, 12, −6L], [6L, (2 − Φ)L², −6L, (4 + Φ)L²]]
   - `shear_deformation: false` iken Φ = 0 alınır (Euler-Bernoulli kirişi) ve kesitlerin
     dönme eylemsizliği hesaba katılmaz.
2. Düşey ve yatay düzlem için K·u = F ayrı ayrı çözülür: sehim serbestliğine Fy ya da Fz, dönme
   serbestliğine −ΔM'nin o düzlemdeki bileşeni konur.
   - |δ| = √(δ_y² + δ_z²), |θ| = √(θ_y² + θ_z²).
   - Bütün kuvvetler tek düzlemdeyse (örneğin tek düz dişli) o düzlemde tek çözüm yeter; sehim
     işaretlidir ve artı yön yük yönüdür.
   - Çözüm her yük durumu için yapılır, kararda en büyüğü alınır.
   - En büyük değerler elemanların içinde de aranır; arama ve grafik, elemanın aynı y(u) ve θ(u)
     fonksiyonlarını kullanır.
3. Eğim, kesitin dönmesi θ'dır. Kayma etkisi açıkken θ, sehim eğrisinin eğiminden kayma
   açısı kadar farklıdır.
4. Kritik devirler det(K − ω²·M) = 0 denkleminden bulunur; ilk üçü yazılır. M, milin
   tutarlı kütle matrisi (öteleme ve kesitlerin dönme eylemsizliği) ile iki elemanın
   noktasal kütlelerinden oluşur.
5. El kontrolü: ω = √(1/(m·δ₁₁)), kütlesi 0 olmayan ilk dişli ya da kasnak için; δ₁₁ o noktadaki birim
   kuvvetin aynı noktadaki sehmidir (tek kuvvetli milde 1/δ₁₁ = F/y). Karara katılmaz.
6. Burulma: iki eleman arasında φ = Σ T·L/(G·Ip). Ortalama (φ/L), en büyük
   yerel değer ve sınırı sağlayan düz mil çapı d = [32T/(π·G·φ')]^(1/4) yazılır.
7. Karşılaştırma: kayma etkisi açıkken aynı mil basit kiriş teorisiyle de çözülür; dişlideki (ya da
   kasnaktaki) sehim, en büyük sehim ve n_kr1 tek satırda yazılır. Karara katılmaz.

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
- **Jiroskopik etki yoktur.** Elemanlar noktasal kütledir; dönme eylemsizlikleri hesaba
  katılmaz. Ek kuvvetlerin kütlesi kritik devre katılmaz.
- **Feder yuvaları ihmal edilir.** Yuvalar rijitliği biraz azaltır; gerçek sehim
  ve burulma biraz daha büyüktür.
- **Göbekler ihmal edilir.** Göbeklerin mili rijitleştirmesi hesaba katılmaz.
- Kayma etkisi ve mil kesitlerinin dönme eylemsizliği hesaba katılır. Kapatılırsa kısa ve
  kalın millerde sehim düşük, kritik devirler (özellikle ikinci ve üçüncü) yüksek çıkar.
- **Kamalı kademe iç çaplı düz mil sayılır.** I, A, kütle ve burulma açısı d ile hesaplanır. Bu güvenli taraftadır; gerçek
  sehim biraz daha küçüktür. Örneğin 8×36×42 profilinin gerçek eğilme rijitliği Ø36 düz milinkinden yaklaşık %39 büyüktür.
  Gerçek kritik devir de hesaplanandan yüksektir (bu profilde en çok %18). Mil birinci kritik devrin üstünde
  çalışacaksa bu güvenli tarafta değildir: gerçek n/n_kr hesaplanandan küçüktür, yasak bölgenin üst sınırına
  pay bırakın.
- Kademe geçişinde kesit birden değişir. Omuz yakınındaki gerilme dağılımının rijitliğe
  etkisi hesaba katılmaz.
- Sehim eleman kuvvetlerinden ve ek kuvvetlerden hesaplanır; ağırlıkların sehmi katılmaz.
- Eksenel kuvvetin sehme etkisi hesaba katılmaz.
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

Arayüz iki sayfadır: bu belgedeki mil hesabının sayfası (Mil) ve
[dişli çiftinin sayfası](yontem_disli.md#arayüz); üstteki menüden seçilir.

Windows'ta `arayuz.bat` dosyasına çift tıklamak yeterlidir. Arayüz yalnızca bu
bilgisayardan açılır (localhost); ağdaki diğer bilgisayarlar erişemez.
Kapatmak için açılan komut penceresini kapatın.

![Özet](arayuz_ozet.png)

- **Girdiler (sol panel):** Örnek seçilir, "Kayıtlı tasarımı aç (.yaml)" ile
  tasarım dosyası yüklenir ya da alanlar elle
  doldurulur. Kademe, kritik kesit ve yuvarlatma tablolarında satır eklemek için
  alttaki boş satıra yazılır; silmek için satır seçilip çöp kutusuna basılır.
  Tamamen boş satırlar yok sayılır, yarım satırlar satır numarasıyla bildirilir.
- **Elemanlar ve yönler:** "Yük ve konumlar" sekmesinde iki elemanın türü (Dişli, Kasnak, Kaplin), güç
  girişi, dönüş yönü ve sabit yatak seçilir; alanlar seçilen türe göre değişir. Açılar mile sol uçtan
  bakınca verilir: 0° üst, 90° sağ, 180° alt, 270° sol. Ek kuvvetler tabloya yazılır. Tek düz dişli ve
  kaplinli tasarım kısa biçimde (`gear`, `coupling`), öbürleri `elements` listesiyle kaydedilir.
  `elements` ile açılmış kamalı milli tasarımın biçimi değişmez.
- **Kuvvet şeması:** Yeni seçeneklerden biri kullanıldığında grafiklerin başında, mile sol uçtan
  bakışta her elemanın kuvvetleri okla gösterilir. ⊗ sağa (bakandan uzağa), ⊙ sola (bakana doğru).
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
- **Mil-göbek bağlantısı:** "Rulman ve göbek" sekmesinde her eleman için Yok, Feder, Sıkı geçme ya da Kamalı mil
  seçilir. Yalnız seçilenin alanları görünür; öbürlerine yazılanlar silinmez. Kamalı milde merkezleme dosyaya yalnız
  "Yandan" ise yazılır. Göbeğin malzemesi ve pürüzler "Malzeme ve pürüzler"
  bölümündedir; dosyaya yalnız varsayılandan farklıysa yazılır. Rijitlik açık ama kütleler boşsa milin yazılan E'si ve
  yoğunluğu geçme hesabında da kullanılmaz; ekranda bir not bunu söyler.
- **Otomatik βk:** "Kritik kesitler" tablosunda βk hücresine "otomatik" yazılır; dosyada `auto` olarak durur.
- **Serbest yatağın rulmanı:** "Rulman ve göbek" sekmesinden seçilir: bilyalı ya da silindirik
  makaralı (NU). Dosyaya yalnız makaralıysa yazılır.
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
| `app.py` | Arayüzün girişi: sayfa düzeni ve iki sayfanın menüsü |
| `ui/mil.py` | Mil sayfası; hesap yapmaz |
| `ui/disli.py` | Dişli çifti sayfası; hesap yapmaz |
| `ui/ortak.py` | İki sayfanın ortak parçaları: oturum, form alanları, dosya düğmeleri |
| `shaft_sizing/pipeline.py` | Tüm aşamaları çalıştıran akış (komut satırıyla ortak) |
| `shaft_sizing/form_data.py` | Form ile YAML arasında dönüşüm, sayı yazımının denetimi, dişlinin mil formuna yazılması |
| `gear_sizing/form_data.py` | Dişli formu ile tasarım dosyası arasında dönüşüm |
| `gear_sizing/transfer.py` | Dişli hesabından mile aktarılan değerler |
| `shaft_sizing/step_worker.py` | STEP üretimi için ayrı süreç |

| YETERSİZ sonuç | Hatalı girdi |
|---|---|
| ![YETERSİZ](arayuz_yetersiz.png) | ![Hata](arayuz_hata.png) |
