# Smart Citizen — Hızlı Başlangıç Kılavuzu

## İlk Kurulum

Smart Citizen açılışta önceki oturumunuzdaki tüm özelleştirmeleri yeniden yükler ve Star Citizen kurulumunuzu denetler — yükleyici bu yolu önceden doldurur, ancak **Yapılandırma** sekmesinden değiştirebilirsiniz. Tüm orijinal yerelleştirme ve DataForge verileri **doğrudan kurulu `Data.p4k` dosyanızdan** alınır (indirme yok, topluluk yansıları yok); bu nedenle kurulumdan sonra ve her oyun yamasının ardından bir kez çıkarma yapmak zorunlu ilk adımdır.

## Basit ve Gelişmiş Mod

Smart Citizen iki moddan birinde açılır ve istediğiniz zaman geçiş yapabilirsiniz.

- **Basit mod** üç düğmeli bir ekrandır: **Geliştirmeleri Uygula** düğmesi tüm zinciri geçerli ayarlarınızla çalıştırır (çıkar, oluştur, uygula; önce oyun dosyanızın yedeği alınır); **Katmanı Başlat** düğmesi, Gelişmiş moddaki araç çubuğunun **Katman** düğmesi gibi Smart Citizen katmanını başlatır veya durdurur; son düğme sizi **Gelişmiş moda** geçirir. Yalnızca geliştirmelerin uygulanmasını istiyorsanız ve metinleri elle düzenlemeniz gerekmiyorsa hızlı yol budur.
- **Gelişmiş mod** uygulamanın tamamıdır: metin tablosu, filtreler, Geliştirmeler sekmesi, Yapılandırma sekmesi ve bu kılavuzdaki diğer her şey.

Varsayılan modunuzu kurulum sırasında seçin veya uygulama içinden istediğiniz zaman geçiş yapın. Basit mod, Gelişmiş modda en son kaydettiğiniz ayarları kullanır.

## 1. Temel Yerelleştirmeyi Data.p4k Dosyasından Çıkarın

**Yapılandırma** sekmesini açın ve **Data.p4k Dosyasından Çıkar** düğmesine tıklayın. Bu işlem orijinal `global.ini` dosyasını ve geliştirme oluşturucunun kullandığı DataForge varlık XML'lerini (gemiler, bileşenler, silahlar, görevler, planlar vb.) açar.

Çıkarma bittiğinde, çıkarılan `base.ini` tabloya otomatik olarak yüklenir — geliştirme dosyalarıyla ve kayıtlı `user.ini` geçersiz kılmalarınızla birleştirilmiş olarak.

Çalışırken işinize devam etmek için **Esc** tuşuna basın veya ilerleme penceresini kapatıp **Arka Planda Çalıştır** seçeneğini seçin: ilerleme durum çubuğuna taşınır ve işin bağlı olduğu ayarlar (oyun, veri ve önbellek klasörleri, kanal, dil, geliştirme seçimleri) iş bitene kadar kilitli kalır. **Durdur** ise çalışmayı sonlandırır; daha sonra yeniden başlatabilirsiniz. Geliştirmeleri oluşturma da aynı seçeneği sunar.

## 2. Yerelleştirme Metinlerini Düzenleyin

- Metni düzenlemek için herhangi bir **Özel Değer** hücresine çift tıklayın.
- **Varsayılan Değer** — `Data.p4k` dosyasından çıkarılan `base.ini` içindeki orijinal metin.
- **Geçerli Değer** — geçersiz kılmanızdan önceki etkin değer (temel + içe aktarılan INI katmanları).
- **Özel Değer** — kişisel düzenlemeniz. Her değişiklikte otomatik olarak kaydedilir ve `<veri klasörü>\<kanal>\user.ini` dosyasına yazılır (veri klasörü varsayılan olarak `Documents\Smart Citizen` konumundadır ve her Star Citizen kanalının — LIVE, PTU, EPTU, HOTFIX, TECH-PREVIEW — kendi yalıtılmış geçersiz kılmaları vardır).
- **Durum** sütunu her satırı, geçerli değerinin nereden geldiğine göre etiketler:
  - **Değiştirilmiş** — Özel Değer'i açıkça siz düzenlediniz.
  - **Geliştirilmiş** — geliştirme hattı tarafından otomatik olarak üretildi (istatistik katmanları, plan etiketleri vb.).
  - **Değiştirilmemiş** — `base.ini` içindeki orijinal metin.
  - **Yeni** — anahtar yalnızca geçersiz kılmalarınızda veya geliştirme hattında var; orijinal `base.ini` dosyasında yok.
- **Herhangi bir sütunu yeniden boyutlandırmak** için iki sütun başlığı arasındaki ayırıcıyı sürükleyin veya sütunu en geniş görünür içeriğine oturtmak için ayırıcıya çift tıklayın. Genişlikleriniz açılışlar arasında hatırlanır. Siz kendiniz bir şeyi yeniden boyutlandırana kadar Smart Citizen sütunları pencerenize otomatik olarak sığdırır; böylece yeni bir kurulum kendi ekranında her zaman düzgün açılır. Bu otomatik düzeni geri getirmek için **Pencere Oranlarını Sıfırla** seçeneğini kullanın (aşağıya bakın).

## 3. Önizleme Bölmesi

Sağ üstteki **önizleme bölmesi**, o anda seçili satırın işlenmiş metnini gösterir. Oyunun yerelleştirme metni belirteçleri stillendirilmiş HTML'ye çevrilir; böylece metninizin oyun içinde yaklaşık nasıl görüneceğini görürsünüz:

- `\n` → satır sonu
- `<EM3>...</EM3>` → altı çizili bölüm başlığı
- `<EM4>...</EM4>` → kalın mavi satır içi vurgu (genellikle istatistik değerleri)
- `~mission(Name)` → grileştirilmiş `[Name]` yer tutucusu (oyun gerçek değeri çalışma zamanında yerleştirir)

Bölme tüm sekmelerde görünür kalır ve **Metin Düzenleyici**'de en son seçtiğiniz satırı yansıtır — uzun bir görev açıklamasının veya günce kaydının uygulamadan önce nasıl biçimleneceğini denetlemek için kullanışlıdır.

## 4. Kategoriler

Tek bir alana odaklanmak için **Kategori** filtresini kullanın:

- **Gemiler** — Gemi adları ve açıklamaları (`vehicle_Name*`, `vehicle_Desc*`, ayrıca Wikelo/Collector modları).
- **Gemi Öğeleri** — Kalkanlar, güç üniteleri, soğutucular, kuantum sürücüleri, sıçrama sürücüleri, gemi silahları, füzeler, bombalar, taretler.
- **Görevler** — Görev brifingleri, sözleşme metinleri, ödül açıklamaları.
- **Teçhizat** — FPS silahları, zırhlar, kasklar, giysiler, optikler.
- **Emtialar** — Ticaret malları ve üretim malzemeleri.
- **Günce** — Oyun içi günce / Galactapedia tarzı kayıtlar.
- **Diğer** — Geri kalan her şey.

## 5. Arama ve Filtreleme

- Metinleri anahtara veya metin içeriğine göre bulmak için **arama kutusunu** kullanın.
- **Kategori** ve **Durum** (Değiştirilmiş / Geliştirilmiş / Değiştirilmemiş / Yeni) filtreleriyle birleştirin.
- Yalnızca kendi düzenlemelerinize odaklanmak için **Değiştirilmemişleri Gizle** seçeneğini işaretleyin.
- Her başlığın altındaki **sütun filtre kutuları** tabloyu daha da daraltır.
- Bir sütuna göre sıralamak için o sütunun başlığına tıklayın. Favorileri en üste sıralamak için **★** başlığına tıklayın.

## 6. Gemi Favorileri

- Herhangi bir Gemi satırında **★** sütununa tıklayarak onu favori olarak işaretleyin. Yalnızca bir geminin ad satırı favori yapılabilir; aynı geminin açıklama satırının oyun içinde eşdeğer bir davranışı yoktur, bu nedenle orada yıldız ve sıralama sütunları boş kalır.
- Favori gemilerin adının başına yapılandırılabilir bir ön ek eklenir; böylece oyun içi gemi listesinde en üste sıralanırlar.
- Ön ek karakterini **Geliştirmeler** sekmesinden değiştirin (varsayılan: `*`).
- Arama ve Filtreleme satırındaki **Yalnızca Gemi/Araç Adları** seçeneğini işaretleyerek tabloyu yalnızca gemi ve araç adı satırlarına daraltın; gemi açıklamaları ve diğer tüm kategoriler gizlenir. **★ Yalnızca Favoriler** ile birlikte kullanıldığında tam olarak favori yapabileceğiniz satırlara göz atarsınız.

## 7. Değişiklikleri Oyuna Uygulayın

Düzenlemelerinizi oyun kurulumuna yazmak için **Geliştirmeleri Uygula** düğmesine tıklayın. Herhangi bir şeyin üzerine yazılmadan önce mevcut `global.ini` dosyasının zaman damgalı bir yedeği `<veri klasörü>\<kanal>\backups\` içine oluşturulur.

Düğmenin rengi nerede olduğunuzu söyler: **kırmızı**, son uygulamanızdan bu yana bir şeyin değiştiği (bir düzenleme, yeniden oluşturma, dil veya kanal değişikliği) ve oyunun bunu henüz almadığı anlamına gelir; **yeşil**, oyunun yüklü olanla zaten eşleştiği anlamına gelir ve yeniden yapılacak bir şey olmadığından düğme devre dışı kalır. Aynı kırmızı/yeşil kuralı Geliştirmeler sekmesindeki **Geliştirmeleri Oluştur** ve **Etiket Değişikliklerini Kaydet** düğmeleri için de geçerlidir. Uygula düğmesi hâlâ kırmızıyken uygulamayı kapatırsanız Smart Citizen şimdi uygulamak mı yoksa uygulamadan çıkmak mı istediğinizi sorar; böylece uygulanmamış çalışmanız sessizce kaybolmaz. Bir yedeği geri yüklemek veya yerelleştirmeyi temizlemek de düğmeyi kırmızı yapar, ancak ardından uygulamayı kapatırken soru sorulmaz: bu değişikliği siz seçtiniz ve kırmızı düğme hatırlatıcı görevi görür.

Smart Citizen ayrıca başlatıcı sürüm metnine (`Frontend_PU_Version`) küçük bir filigran ekler ve kendi satırında `\nLocalizations Enhanced with Smart Citizen v{VERSION}` yazar. Yerelleştirme paketinizin etkin olduğunu oyun içinde böyle doğrulayabilirsiniz — Star Citizen ana menüsündeki sürüm etiketine bakın. Damga her uygulamada yeniden yazılır; bu nedenle sürümler arasında birikmez.

Uygulama sırasında Smart Citizen, ana menüdeki Oyna düğmesine (`Frontend_play_star_citizen`) ikinci satır olarak `Run Smart Citizen after every patch` ekler ve iki satırı da ortalar. Bir oyun yaması uygulanmış `global.ini` dosyasını yerinde bırakır, ancak yamanın eklediği anahtarlar siz Smart Citizen'ı çalıştırıp yeniden uygulayana kadar ham `@key` adları olarak görünür. Bu yüzden hatırlatma, yamadan sonra oyun ilk açıldığında menüde durur. Damga gibi her uygulamada yeniden yazılır ve hangi dili seçerseniz seçin İngilizce kalır.

## 8. Bir Yedeği Geri Yükleyin

Önceki bir sürüme dönmek için araç çubuğundaki **Daha Fazla** menüsünü açın ve **Yedeği Geri Yükle** seçeneğini seçin. Smart Citizen en fazla **5 otomatik yedek** saklar — yenileri oluşturuldukça en eskisi silinir.

## 9. Yerelleştirmeyi Temizleyin

Özel `global.ini` dosyasını oyun dizininden silmek ve oyunu varsayılan (orijinal) metnine döndürmek için **Daha Fazla** menüsünü açın ve **Yerelleştirmeyi Temizle** seçeneğini seçin. `<veri klasörü>\<kanal>\user.ini` içindeki kayıtlı geçersiz kılmalarınıza dokunulmaz ve istediğiniz zaman yeniden uygulanabilir.

## 10. INI İçe Aktarın

Mevcut bir INI dosyasını geçersiz kılmalarınıza katmak için **Yapılandırma** sekmesindeki **INI İçe Aktar...** düğmesini kullanın (araç çubuğunun **Daha Fazla** menüsünde de bulunur). Bir çakışma çözüm iletişim kutusu her anahtar için **Mevcudu Koru**, **İçe Aktarılanı Kullan**, **İçe Aktarılanı Sona Ekle**, **İçe Aktarılanı Başa Ekle** veya **Özel...** bir değer girme seçeneklerinden birini seçmenizi sağlar.

İçe aktarma, boş olan veya özgün metinle aynı olan her değeri atlar. Böylece dışa aktarılmış tam bir `global.ini` dosyasını içe aktarmak yalnızca gerçekten değiştirdiğiniz metinleri ekler ve geliştirilmiş metinler oyun yamasından sonra güncellenmeye devam eder.

Birçok metni aynı anda düzenlemek için (örneğin Excel veya Google E-Tablolar'da çevirmek için) **Daha Fazla** menüsünü açın ve **CSV Dışa Aktar…** seçeneğini seçin. Tablonun o anda gösterdiği satırları kaydeder, bu yüzden önce filtreler ve arama ile bir grup seçin. **Custom Value** sütununu doldurun, dosyayı CSV olarak kaydedin, ardından **Daha Fazla → CSV İçe Aktar…** seçeneğini seçin. Yalnızca Key ve Custom Value sütunları okunur ve aynı atlama kuralı geçerlidir. İçe aktarılan satırlar değiştirilmiş olarak görünür ve bir sonraki Uygula'da oyuna girer.

## 11. Yerelleştirme Paketini Dışa Aktarın

**Daha Fazla** menüsünü açın ve **INI Dışa Aktar…** seçeneğini seçerek o anda uygulanmış `global.ini` dosyasını tek bir zip'te toplayın — `SmartCitizen-LocPack-{channel}-{YYYYMMDD}.zip` — başka herkes bunu kendi `StarCitizen\<channel>\data\Localization\english\` klasörüne bırakarak Smart Citizen'ı kurmadan aynı yerelleştirme paketini çalıştırabilir. Ön ayarlarınızı arkadaşlarınızla veya organizasyonunuzla paylaşmak için kullanışlıdır.

## 12. user.ini Dosyasını Sıfırlayın

Etkin kanal için tüm kişisel düzenlemelerinizi silmek üzere **Yapılandırma** sekmesindeki **user.ini Dosyasını Sıfırla...** düğmesini kullanın. Bir onay istemi bunun yanlışlıkla tıklanmadığından emin olur ve önce mevcut `user.ini` dosyasının otomatik bir yedeği `<veri klasörü>\<kanal>\backups\` içine alınır — böylece fikrinizi değiştirirseniz sıfırlama geri alınabilir.

## 13. Ayarları Dışa / İçe Aktarın

Tüm Smart Citizen kurulumunuzu bilgisayarlar arasında taşımak veya temiz bir kurulumdan önce yedeklemek için **Yapılandırma** sekmesindeki **Ayarları Dışa Aktar...** ve **Ayarları İçe Aktar...** düğmelerini kullanın. Dışa aktarma, uygulama ayarlarınızı ve her kanalın `user.ini` geçersiz kılmalarını, Star Citizen kurulum yolunuz dahil, tek bir küçük zip'te toplar; başka bir bilgisayarda anlam taşımayacak makineye özgü yollar ve düzen (veri klasörünüz, önbellek konumu, pencere geometrisi, Metin Düzenleyici sütun genişlikleri) dışarıda bırakılır. Yedek, varsayılan değerinde bıraktıklarınız dahil her ayarı kaydeder; bu nedenle geri yüklemek kurulumunuzu tam olarak olduğu gibi geri getirir — yedeği aldıktan *sonra* değiştirdiğiniz bir ayar, yeni değerini korumak yerine varsayılanına döner. İçe aktarma bu yedeği mevcut ayarlarınızın üzerine katmanlar ve içerdiği kanallar için `user.ini` dosyasını değiştirir — mevcut `user.ini` dosyalarınızın anlık görüntüsü önce **user.ini Dosyasını Geri Yükle...** aracılığıyla alınır; bu nedenle içe aktarma geri alınabilir. Star Citizen yolunuz yalnızca içe aktardığınız bilgisayarda hâlâ mevcutsa korunur; aksi halde Smart Citizen bunun yerine yolu otomatik olarak algılar. Smart Citizen, yeni ayarları yüklemek için içe aktarmadan sonra yeniden başlar ve ardından geliştirmelerinizi yeniden oluşturup uygulamayı önerir.

## 14. Oyun Güncellemelerinden Sonra

Star Citizen güncellendiğinde düzenlemeleriniz `<veri klasörü>\<kanal>\user.ini` içinde korunur. Yamalanmış oyundan güncel orijinal metinleri almak için **Data.p4k Dosyasından Çıkar** işlemini yeniden çalıştırın — tablo otomatik olarak yeniden yüklenir ve özelleştirmeleriniz üzerine yeniden uygulanır.

## 15. Dil Değiştirin

**Yapılandırma** sekmesindeki **Dil** açılır listesinden (Kanal'ın yanında) bir dil seçin. Geçiş yapmak hem uygulamanın arayüzünü hem de tablodaki oyun metinlerini değiştirir:

- **İngilizce** (varsayılan), kendi `Data.p4k` dosyanızdan çıkarılan orijinal metinleri kullanır.
- **Diğer diller**, o dilin topluluk tarafından çevrilmiş `global.ini` dosyasını indirir ve İngilizce temelin üzerine katmanlar; böylece çevirinin kapsamadığı her metin kaybolmak yerine İngilizceye döner. İndirme dil başına önbelleğe alınır; daha sonra geri geçtiğinizde önbellek yeniden kullanılır.
- **Geliştirmeler dilinizi izler.** Smart Citizen'ın eklediği istatistik etiketleri, görev ayrıntıları ve günlük satırları seçtiğiniz dilde yazılır. Eşya adları çevirinin kendisinden gelir; `[BP]` gibi etiketler ve görev bölüm başlıkları olduğu gibi kalır.
- **Çeviri güncel kalır.** Smart Citizen her açılışta topluluk çevirisinin daha yeni bir sürümü olup olmadığına bakar ve varsa onunla yeniden yükler. Böylece bir oyun yamasından sonra yapılan düzeltme, dil değiştirmeden size ulaşır.
- **Dil Dosyası Eşle** (Yapılandırma sekmesi), bir dili farklı bir `global.ini` dosyasına yönlendirmenizi sağlar — bir URL'ye (örneğin bir topluluk çevirisinin kendi çatalınıza) veya **Gözat...** ile diskinizde zaten bulunan bir dosyaya. URL indirilir ve önbelleğe alınır; yerel dosya ise içeri kopyalanır. Her iki durumda da paketle gelen varsayılana göre önceliklidir. Topluluk çevirisi yeniden dağıtılamayan bir dil için (ör. Korece) tek seçenek yerel dosya eşlemesidir — önce o topluluğun kendi yamasını kurun, **`global.ini` dosyasını Star Citizen kurulumunuzun dışında bir yere kopyalayın** (Smart Citizen'ın orada zaten uyguladığı kopyayı eşlemek, kendi birleştirilmiş çıktısını bir sonraki "kaynak" olarak geri besler ve her geliştirmeyi ikiye katlar), ardından Gözat ile o kopyayı seçin.
- **Rusça ve Korece oyunun aynı dil yuvasını paylaşır.** Oyunda Rusça yuvası yoktur ve Kiril harflerini gösteren tek yazı tipi Korece yazı tipidir, bu yüzden Rusça oyunun Korece dili olarak uygulanır. Birini uygulamak oyundaki diğerinin dosyasını değiştirir ve oyunda yalnızca en son uyguladığınız görünür.
- Bazı arayüz metinleri yalnızca uygulama yeniden başlatıldıktan sonra güncellenir. Tablo metinleri hemen yeniden yüklenir.

Uygulama, oyun kurulumunuzdaki eşleşen dil klasörüne yazar ve `user.cfg` içindeki `g_language` değerini ayarlar; böylece oyun doğru dosyayı yükler.

Çeviriye yardım etmek ister misiniz? Dil başına çeviri durumu depodaki `languages/TRANSLATIONS.md` dosyasında izlenir ve bir makinenin sözcükleri yerine sizinkileri yayınlamayı çok daha fazla isteriz. Discord üzerinden bize ulaşın.

## 16. Uygulama Güncellemeleri

Smart Citizen her başlatıldığında yeni bir sürüm olup olmadığını denetler. Yeni bir sürüm varsa sürüm notları kaydırılabilir bir pencerede iki seçenekle görünür:

- **Şimdi Güncelle** yeni yükleyiciyi indirir, Windows izin ister ve Smart Citizen kapanır, güncellenir ve yeni sürümde yeniden açılır. Düzenlemelerinize, yedeklerinize ve ayarlarınıza dokunulmaz.
- **Daha Sonra** sizi mevcut sürümde tutar; bir sonraki açılışta yeniden sorulur.

Yapılandırma sekmesindeki **Güncellemeleri Denetle** düğmesiyle istediğiniz zaman elle de denetleyebilirsiniz. Taşınabilir sürümler, çalıştırılacak bir yükleyici olmadığından bunun yerine bir **Sürüm Sayfasını Aç** düğmesi gösterir: yeni zip'i indirin ve eski klasörün üzerine açın.

## Geliştirmeler Sekmesi

- Açıklamalara sayısal istatistikler ekleyen istatistik katmanlarını açıp kapatın — SCM hızı, kalkan HP'si, DPS, kargo kapasitesi, madencilik lazeri ışın istatistikleri (Fracture / Extraction), el tipi hurda toplama aracı oranları, plan havuzları, görev XP'si ve daha fazlası. Görev XP'si beslediği itibar yolunu da belirtir (ör. `750 XP (Hauling)`), Battaglia tarama/madencilik sözleşmeleri hedef cevherin temel kaynak imzasını içeren bir `[RS ####]` etiketi taşır ve Madencilik Derlemesi güncesi her cevherin temel RS değerini madencilik konumlarının yanında listeler.
- **Tıbbi Sarf Malzemeleri** — temel CureLife kalemlerine (MedPen, OxyPen, AdrenaPen ve benzerleri) sade dilde bir etki satırı ekler; böylece açıklama yalnızca hikâyesini değil kalemin gerçekte ne yaptığını da söyler.
- **İstatistikleri açıklamanın üstünde göster** — istatistik bloğunu açıklamanın altı yerine üstüne yerleştirir; böylece oyun içinde ilk okuduğunuz şey sayılar olur.
- **Cevher adlarının yanında Kaynak İmzalarını (RS) göster** — çıkarılabilir her cevherin temel Kaynak İmzasını kendi görünen adının sonuna ekler (ör. "Aluminium (RS 4285)"); böylece görev takipçisi dahil oyunun bu adı gösterdiği her yerde görünür. Aşağıdaki Görev Ayrıntıları alanları altındaki Kaynak İmzaları satırından bağımsızdır.
- Her geliştirme kategorisini bağımsız olarak etkinleştirin veya devre dışı bırakın.
- Gemi favorileri ön ek karakterini yapılandırın.
- **Plan sahipliği** kendi **Plan Takipçisi** sekmesine taşındı; sonraki bölüme bakın.
- **Etiket Oluşturucu** — bileşen, füze, gemi silahı, zırh ve emtia adlarına yerleştirilen köşeli parantezli etiketleri özelleştirin. Öğeleri ▲/▼ ile yeniden sıralayın, tek tek öğeleri kapatın, kısaltma uzunluğunu değiştirin (`M` / `MIL` / `Military`), ayırıcı (yok, tire, boşluk vb.) ve parantez (köşeli, yuvarlak, yok vb.) seçin ve etiketin adın önünde mi yoksa arkasında mı görüneceğini belirleyin. Bileşenlerin ayrıca isteğe bağlı bir **Tür** öğesi vardır (Kalkan, Soğutucu, Güç Ünitesi vb.) — varsayılan olarak devre dışıdır. Emtiaların **Etiket**, **Kullanım** (bir emtianın üretim malzemelerinin neyi beslediği) ve **Koleksiyon** öğeleri vardır; tümü varsayılan olarak devre dışıdır, istediklerinizi Etiket Oluşturucu'dan etkinleştirin. **Armor**'ın **Weight** adında tek bir öğesi vardır, o da varsayılan olarak devre dışıdır: oyun verilerinden hesaplanan ağırlık sınıfıyla FPS zırhlarını, kasklarını ve sırt çantalarını (`L` Light, `M` Medium, `H` Heavy, `S` Super Heavy, `U` Utility; Novikov ve Pembroke tarzı ortam kıyafetleri için) etiketler, giysileri ise `C` ile etiketler. Bu harflerden herhangi birini değiştirmek için **Eşlemeyi düzenle…** düğmesini kullanın. Zırh adlarındaki etiketler **Teçhizat** geliştirmeleriyle birlikte yazılır, bu yüzden bunlar için Teçhizat'ın açık olması gerekir. **Görev açıklamalarındaki bileşenlere ve zırhlara açıklama ekle** işaretliyken aynı etiket, görev açıklamalarındaki POTENTIAL BLUEPRINTS listelerinde zırhların üzerinde de görünür. Bu listeler **Görevler** geliştirmelerinden geldiği için Teçhizat kapalıyken bile gösterilir. Armor sekmesinde None (yalnızca boşluk) parantezleri yoktur: parantez olmadan Plan Takipçisi tek kelimelik bir zırh etiketini öğesiyle eşleştiremezdi, bu yüzden bu seçenek zırhlarda kullanılamaz. Kaydedip yeniden oluşturmak için **Etiket Değişikliklerini Kaydet** düğmesine tıklayın. (**Geliştirmeleri Oluştur** da önce bekleyen etiket düzenlemelerini kaydeder; böylece kaydedilmemiş bir değişiklik yeniden oluşturmada kaybolmaz.)
- **Görev Başlıkları** (Etiket Oluşturucu sekmesi) — nakliye görevi başlıklarını rotalarıyla başlatın. Yerleşimi (Başa Ekle, Sona Ekle veya başlığı Değiştir), rota okunu (`>`, `->`, `to` veya her taraftaki tek-veya-çok uç noktayı gösteren şekil kodlu `->-`/`->=`/`=>-`/`=>=`), başlık ayırıcısını ve konumun ne kadarının gösterileceğini (varsayılan olarak tam adres; kısa ad nadir görevlerde görüntülenemeyebilir) canlı önizlemeyle seçin. Bir nakliye seferi `Area18 > Lorville - <orijinal başlık>` gibi okunur; böylece işi sözleşme listesinde bir bakışta görürsünüz ve çok duraklı nakliyeler teslimat noktalarını listeler (`Area18 > Lorville, New Babbage`). Birbirinden bağımsız iki anahtar orijinal başlığı kısaltır: **Orijinal başlıkları kısalt** seçilmiş ifade kısaltmalarını uygular (ör. "Opportunity for Independent Cargo Hauler" → "Intro", "Local Shipment Route" → "Route", ayrıca Ling Family ve rütbe ön eki işleme) ve **Kargo boyutlarını kısalt** kargo boyutu sözcüklerini kısaltır ("Extra Small" → "XS"). Tek tek onay kutuları daha ince denetim sağlar — "Cargo" veya "Haul" sözcüğünü tümüyle kaldırın, "Rank" sözcüğünü çıkarın veya vurgu için "Direct" nakliyelerinin altını çizin — böylece rota ve etiketler uzun başlıklara bile sığar. Aynı sayfadaki **Genel Etiketler** onay kutuları yalnızca başlıkta bulunan etiketleri gösterir veya gizler: itibar ödülü, plan etiketi, `[ACE]`, Battaglia `[RS ####]` etiketi ve itibar yolu adı. Plan etiketi, bir görevin her sürümü plan ödülü veriyorsa `[BP]`, kesin değilse (yalnızca bazı sürümler plan içeriyorsa veya oyun verisi ödülü şans atışı olarak işaretliyorsa) `[BP?]` olarak okunur. **BP Tamamlandı**, görevin listelediği her plana sahip olduğunuzda, Plan Takipçisi sekmesindeki sahip olunan listenize göre onu `[BP Complete]` ile değiştirir. Listeyi değiştirdikçe yeniden oluşturma gerekmeden onu izler, ancak önce bu sürümle yapılmış bir oluşturma ve görev açıklamalarında gösterilen POTENTIAL BLUEPRINTS listeleri gerekir.
- **Görev Etiketleri** — görev geliştirme bloklarında kullanılan bölüm başlıklarını (MISSION DETAILS, POTENTIAL BLUEPRINTS, ITEM REWARDS, BLUEPRINT DATA), belirli bir itibar rütbesi olmayan görevlerde gösterilen XP etiketini (varsayılan "Rep") ve başlıklar için kullanılan vurgu etiketini (EM3 = altı çizili, EM4 = renk) özelleştirin.
- **Görev ayrıntı alanları** — MISSION DETAILS bloğunun her satırını tek tek gösterin veya gizleyin (görev türü, zorluk, düşmanlar, itibar, planlar, as pilot ve kaynak imzaları); böylece görev açıklamalarınız yalnızca önemsediğiniz verileri taşır. **Kaynak İmzaları**, Recco Battaglia tarama/madencilik sözleşmelerine hedeflenen her cevherin tam RS değer ilerlemesini listeleyen bir döküm ekler; görev başlığındaki `[RS ####]` etiketinden ve yukarıdaki cevher adı açıklamasından ayrıdır. **Düşmanlar**, her düşman grubun çıkarabileceği gemileri oyundaki adlarıyla listeler (dost gruplar da); bunlar oyunun doğma etiketlerinden okunur. Gerçek bir gemi eşleşmezse etiketleriyle tanımlanır, örneğin Very Easy Ninetails gemisi, ve yaya düşmanlar sayılarını korur. "A, B veya C arasından 2x" o listeden seçilen iki gemi demektir; oyun birkaç seçenek arasından seçtiğinde her seçenek kendi satırında yer alır ve iki veya daha fazla dalga numaralandırılır. Aynı açıklamayı paylaşan sözleşmeler farklıysa her varyantın kendi başlığı olur; başlık varyantın yıldız sistemini, sistemler aynıysa savaş seviyesini adlandırır. Pyro'nun sözleşme bölgeleri Pyro Bölge A ile D arasında adlandırılır ve metni bunlardan birini anan bir görev, hikâyesinden sonra her bölgenin gezegenlerini ve istasyonlarını gösteren bir Bölgeler bloğu alır. Yalnızca bir olasılıkla gelen bir grup bunu gösterir, örneğin (10% şans), hiç şansı olmayan bir grup ise gösterilmez. Gemi adları, DataForge çıkarımının kaydettiği etiket ağacını gerektirir: güncellemeden sonra sorulduğunda DataForge'u bir kez çıkarın. **Bekleme**, görevi ne zaman yeniden alabileceğinizi ve farklıysa ve bir dakikadan uzunsa iptal bekleme süresini gösterir. **Düşmanlar** yanındaki **Tür başına gemi** listesi, Gemi türleri altında her türün kaç gemi listeleyeceğini belirler: varsayılan 8, 4'ten 128'e veya **Tümü**; daha fazlası olan bir tür en büyük ve en küçük gemilerini, aralarında kalanların sayısıyla gösterir.
- `Data.p4k` dosyasından DataForge verilerini çıkarmak ve geliştirme INI dosyalarını yeniden oluşturmak için **Geliştirmeleri Oluştur** düğmesine tıklayın. `patches/` altındaki bildirimsel yamalar her yeniden oluşturmada eş güçlü olarak yeniden uygulanır; böylece bilinen CIG veri hataları bir oyun yaması beklenmeden düzeltilmiş kalır.

## Plan Takipçisi Sekmesi

Hangi üretim planlarına zaten sahip olduğunuzu takip edin ve bunun oyun içine yansıdığını görün: sahip olunan öğeler görevlerin POTENTIAL BLUEPRINTS listelerinde mavi bir `[Owned]` etiketi alır; böylece bir sözleşme listesi hâlâ neyin peşine düşmeniz gerektiğini bir bakışta söyler.

- **İki liste, tek aktarım.** Mevcut planlar solda, sahip olduklarınız sağda. Öğeleri seçin ve ok düğmeleriyle taşıyın. Sahip olunan liste yeniden başlatmalar arasında korunur.
- **Aradığınızı hızla bulun.** Bir arama kutusu her iki listeyi daraltır ve **Görev / Tür / Sınıf / Boyut / Derece** filtreleri mevcut listeyi bir planın nereden düştüğüne ve ne tür bir öğe olduğuna (Zırh, Mühimmat, FPS Silahı, Gemi Öğesi vb.) göre kısaltır.
- **Herhangi bir planın üzerine gelin** ve türünü, sınıfını, boyutunu ve derecesini, ayrıca onu düşürebilen her görevi satır satır listelenmiş olarak görün.
- **Sahip Olunan Planlar için Günlükleri Tara** sahip olunan listeyi otomatik olarak doldurur: Star Citizen günlük dosyalarınızı oyun içinde aldığınız planlar için okur ve onları sahip olunan olarak işaretler. Yalnızca son taramanızdan sonra alınan planlar içe aktarılır; bu nedenle istediğiniz zaman yeniden çalıştırmak ucuzdur. Tarama, Yapılandırma sekmesinde Star Citizen kurulum yolunuzun ayarlanmış olmasını gerektirir.
- **Başlangıç planları.** Her oyuncu ilk üretim cihazından itibaren P4-AR Rifle ve şarjörüne, S-38 Pistol ve şarjörüne ve Field Recon Suit'in dört parçasına sahiptir. Oyun bunları aldığınızı günlüklere hiç yazmaz ve hiçbir görev bunları sunmaz. Bu yüzden *Default blueprint (every player has it)* görev etiketi altında listelenirler ve güncellemeden sonraki ilk taramanız onları sahip olunan listeye ekler ve diğer yeni planlar gibi bildirir. Bu yalnızca bir kez olur: birini mevcut listeye geri taşırsanız orada kalır.
- **Tarama hangi sunucuları okur.** Günlükleri Tara, Yapılandırma sekmesinde hangi kanal seçili olursa olsun her zaman LIVE'ı okur, HOTFIX yüklüyse onu da okur. LIVE ve HOTFIX aynı sunucuda çalışır ve tek bir hesap ilerlemesini paylaşır, bu nedenle birinde kazanılan bir plan diğerinin günlüklerinde de görünür. PTU, EPTU ve TECH-PREVIEW daha sık sıfırlanan ayrı test sunucularıdır, bu nedenle hiçbir zaman taranmaz.
- **Tüm günlükleri yeniden tara (son taramayı yok say)** bir sonraki taramayı, yalnızca son taramanızdan bu yana yeni olanlar yerine her günlük kaydını baştan yeniden okumaya zorlar. Sahip olunan listeniz yanlış görünüyorsa ve normal bir tarama bunu düzeltmiyorsa kullanın. Tarama bittiğinde işareti kendiliğinden kalkar.
- **Başlangıçta günlükleri otomatik tara** aynı taramayı Smart Citizen her başladığında otomatik olarak çalıştırır; böylece sahip olunan listeniz elle tıklamaya gerek kalmadan güncel kalır. Varsayılan olarak kapalıdır. Sonucu açılır pencere yerine durum çubuğu üzerinden sessizce bildirir; bu nedenle yeni bir şey bulmayan bir açılış sessiz geçer.
- **Otomatik taramanın bulduğu yeni planlar için açılır pencere göster** başlangıçtaki otomatik tarama yeni bir şey bulduğunda, yalnızca durum çubuğu mesajı yerine normal özet açılır penceresini (eklenenlerin genişletilebilir listesiyle birlikte) geri getirir. Varsayılan olarak kapalıdır. Yalnızca otomatik tarama da açıkken ve yalnızca gerçekten yeni bir şey bulduğunda önem taşır.
- **Sahip Olunan Planları Dışa Aktar… / Sahip Olunan Planları İçe Aktar…** sahip olunan listenizi bilgisayarlar arasında taşır veya bir arkadaşınızla paylaşmanızı sağlar. Dışa aktarma sahip olduğunuz her şeyi bir JSON veya CSV dosyasına yazar; içe aktarma böyle bir dosyayı okur ve bulduklarını ekler, zaten sahip olduğunuz hiçbir şeyi kaldırmaz. scmdb.net dışa aktarımları da içe aktarılabilir. İçe aktarma özeti kaç planın yeni olduğunu söyler ve dosyadaki Smart Citizen'ın takip etmediği adları listeler.
- **Smart Sync**, sahip olunan planlar listenizi oynadığınız her bilgisayarda aynı tutar. **Yapılandırma** sekmesinde, **Smart Sync** altında bulut uygulamanızın zaten eşitlediği bir klasör seçin (Google Drive, OneDrive, Dropbox veya paylaşılan bir ağ klasörü), ardından diğer bilgisayarlarınızda da aynı klasörü seçin. Her bilgisayar oraya kendi küçük dosyasını yazar ve diğerlerininkini okur; böylece bir bilgisayarda aldığınız plan diğerlerinde de sahip olunan olarak görünür, Mevcut listesine geri taşıdığınız plan da orada kalır. Smart Citizen kendisi hiçbir ağ bağlantısı kurmaz; dosyaları bulut uygulamanız taşır. **Kapat** eşitlemeyi durdurur ve bu bilgisayardaki listeyi olduğu gibi bırakır. Ayrıca metin düzenlemelerini (her kanalın user.ini dosyası) ve ayarlarını da eşitler. Başka bir bilgisayardan gelen ayarlar, Smart Citizen bir sonraki açılışında kullanılır. Eklediğin bir bilgisayar, diğerlerinin zaten paylaştığını alır. Bir eşitleme bu bilgisayarda bir şeyi değiştirmeden önce Smart Citizen, `backups\smart-sync` içine **Ayarları İçe Aktar** ile geri getirebileceğin bir yedek kaydeder. Klasör yolları, oyunun konumu ve pencere düzeni her bilgisayarda kalır ve her bilgisayar **Uygula**'ya bastığında kendi global.ini dosyasını oluşturur.
- **Sahip Olunan Etiketlerini Uygula** sahip olunan listeyi değiştirdikten sonra `[Owned]` etiketlerini yüklü metinlerinize yeniden işler. Diğer işlem düğmeleri gibi, sahip olunan listenizde tablonun henüz almadığı değişiklikler varsa **kırmızı**, her şey eşleştiğinde **yeşil** olur. Görev başlığındaki `[BP Complete]` etiketini de yeniden işler.
- Metin tablosunun **Sahip Olunan** sütunu hâlâ bir yıldız gösterir ve sahip olunanları önce sıralar, ancak artık salt okunurdur; sahiplik bu sekmeden yönetilir.

## Katman Sekmesi

**Smart Citizen Katmanı**, Star Citizen'ın üzerine iki küçük pencere çizer: bir maden tarama çözücüsü ve bir arama çekmecesi. Katmanı bu sekmedeki **Katmanı Başlat** düğmesiyle veya araç çubuğundaki **Katman** düğmesiyle başlatıp durdurun. Oyunu kenarlıksız pencere modunda çalıştırın; aksi halde katman oyunun üzerinde görünemez. Katman yalnızca ekranınızı ve `Game.log` dosyasını okur, Windows'a hangi pencerenin önde olduğunu ve fare işaretçisinin görünüp görünmediğini sorar (böylece nişan alırken atışlarınız çekmeceden geçer), bir çekmece kısayolu ayarlarsanız kısayolun tuşunun ve Ctrl, Alt, Shift ve Win tuşlarının basılı olup olmadığını da sorar; oyunun kendisine asla dokunmaz. **Oyun telemetrisini oku** açıkken oyunun kendi telemetri akışını da okur (aşağıya bakın).

- **Maden tarama çözücüsü** radarınızın altındaki tarama imzasını okur ve yatak türünü ve sayısını hemen altında gösterir (örneğin `3 × Lindinium`). Etiket yalnızca aynı sayı art arda iki kez okunduktan sonra değişir; böylece tek karelik bir yanlış okuma ekranda yanıp sönmez. **Tarama metni boyutu** etiketi küçültür veya büyütür. 12,000 gibi yuvarlak bir sayı hurda da olabilir, yüzeydeki bir yatak da (ROC veya FPS madenciliği); hurda ilk sırada gösterilir, diğerleri yalnızca yüzeyde olarak işaretlenir, çünkü uzayda yalnızca hurda olabilir.
  - **İzlenen bir mineral veya hurda tarandığında**: etiketin sizi nasıl uyaracağını seçin. **Parlama** ve **Yanıp sönme** varsayılan olarak açıktır; **Metin rengini değiştir** (parlak yeşil), **Daha büyük metin** ve **Ses çal** eklenebilir. Yanıp sönme ve ses, hedef ilk okunduğunda gelir; hedef ekranda kaldığı sürece tekrarlanmaz. **Ses çal** açıkken **Uyarı sesi** sesi seçer: **Smart Citizen Varsayılan** (kısa bir çan sesi), İngilizce bir ses (ABD, Birleşik Krallık, Avustralya, İrlanda veya Nijerya aksanı) ya da Windows seslerinden biri; **Dinle** onu çalar. Windows sesleri Windows ses düzeninizi izler; orada (Yok) olarak ayarlanan ses çalmaz.
- **Katman çekmecesi** ekranın kenarına sekmeli bölümler yerleştirir. Bir bölümü açmak için sekmesine tıklayın, kapatmak için yeniden tıklayın. **Çekmece konumu** sekiz noktadan birini seçer (varsayılan olarak sağ orta). **Panel opaklığı**, çekmecenin ve ayrılmış sekmelerinin oyunun üzerinde ne kadar opak göründüğünü %20 ile %100 arasında ayarlar; metin her ayarda net kalır. **Çekmece kısayolu**, çekmeceyi oyunun içinden en son kullanılan bölümde açan bir tuş birleşimi ayarlar; yeniden basmak onu kapatır. Windows katmanın fareyi Star Citizen'dan almasına izin vermediği için oyunda fareyi içinde kullanmak için yine F tuşunu basılı tutun. Star Citizen bu tuşları yine de alır, bu yüzden oyunda kullanmadığınız bir birleşim seçin. Oyunda tuşları bir an basılı tutun: çok kısa bir basış, örneğin basılı tutma süresi olmayan bir Stream Deck düğmesi, kaçırılabilir. Star Citizen yönetici olarak çalışıyorsa Smart Citizen da öyle çalışmalıdır, yoksa kısayol oyunda hiçbir şey yapmaz. F tuşu veya Pause değilse içinde Ctrl, Alt veya Win olmalıdır. **Temizle** kısayolu kaldırır. Başka bir program onu zaten kullanıyorsa sekme bunu söyler. **Mineraller** ve **Üretim** (**Planlar** onun içinde) baştan açıktır. Daha yeni sekmeler, **Eşya Bulucu**, **Emtia**, **Gemi**, **Oyuncu** ve **Bilgi**, kapalı başlar: istediklerinizi bu sekmede **Katman çekmecesi** altında işaretleyin.
  - **Mineraller**: Yıldız sistemine göre gruplanmış olarak nerede bulunduğunu görmek için bir mineral, minerallerini görmek için de bir konum yazın. Bir minerali veya listenin en altındaki **Hurda** satırını izlemek için işaretleyin: bir tarama onu bulduğunda tarama etiketi sizi uyarır. Çözücü burada da açılıp kapatılabilir. Gelişmiş modda **Yapılandırma** sekmesindeki **Data.p4k Dosyasından Çıkar** düğmesine tıkladığınızda doldurulur.
  - **Üretim**: Onu hangi eşyaların kullandığını görmek için bir mineral, gerektirdiği mineralleri görmek için de bir eşya yazın. **Emtialar** veya **Günce** işaretliyken geliştirmeleri oluşturduğunuzda doldurulur. Üç sekmesi arama kutusunun altında yer alır: **Planlar**, **Ara** (bu) ve **Üret** (aşağıda).
  - **Planlar** (**Üretim** içinde): Plan arayın, hangi görevlerin onları ödül olarak verdiğini görün ve sahip olduklarınızı işaretleyin (Plan Takipçisi sekmesiyle aynı sahip olunan listesi). **Görevler** ve içindeki **Planlar** alanı işaretliyken geliştirmeleri oluşturduğunuzda doldurulur.
  - **Üret** (**Üretim** içinde): bir üretim siparişi oluşturun. Eklemek için arama kutusuna bir eşya yazın; yeniden eklemek adedini artırır. Üstteki **Sipariş özeti** gereken her malzemeyi kaliteye göre ayrılmış olarak cSCU veya SCU cinsinden toplar (**SCU göster**). Her eşya açılınca yuvalarını gösterir: bir yuvanın kalite kaydırıcısını sürükleyerek eşyanın değerlerini nasıl değiştirdiğini görün (cevher ve minerallerde kaydırıcı yalnızca o malzemenin gerçekten bulunduğu kalitelerde, F'den Perfect'e kadar olan kademelerinde ve 0, 500 ve 1000'de durur; bunlar kaydırıcının altında işaretlidir). Planına sahip olmadığınız eşyalar işaretlenir. **Mineralleri izle** siparişin minerallerini tarama izleme listesine ekler, **Kopyala** siparişi Discord için panoya koyar ve **Yeni sipariş** (iki tık) baştan başlamak için siparişi boşaltır. Nerede kazılacağını görmek için bir malzemenin üzerine gelin. **Emtialar** veya **Günce** işaretliyken geliştirmeleri oluşturduğunuzda dolar. Yalnızca sahip olduğunuz planlarda aramak için **Yalnızca sahip olunanlar** kutusunu işaretleyin. Cevherleri arada bir kaliteye karıştırdığınızda **Cevher kalitelerine hizala** işaretini kaldırın: kaydırıcılar o zaman 0 ile 1000 arasında her kaliteyi alır. Siparişi saklamak için bir ad yazıp **Kaydet**'e tıklayın; geri getirmek için **Kayıtlı siparişler** listesinden seçip **Yükle**'ye tıklayın; silmek için **Sil**'e (iki tık) tıklayın.
  - **Eşya Bulucu** (büyüteç): bir eşyayı veya gemiyi satan tüm mağazaları en ucuzdan başlayarak görmek için adını yazın. Her mağazayı, yerini ve fiyatını görmek için bir sonuca tıklayın. Bir gemi **Satın al** ve **Kirala, 1 gün** olarak açılır: onu satan galeriler ve günlüğüne kiralayan kontuarlar. Bir satırın gemi olup olmadığını ve yerin onu sattığını mı kiraladığını mı görmek için fareyi satırın üzerine getirin. Liste, oyuncuların fiyat bildirdiği bir topluluk sitesi olan [UEX](https://uexcorp.space) üzerinden gelir, bu yüzden güncel olmayabilir. İnternet gerekir: Smart Citizen listeyi en fazla 12 saatte bir indirir ve çevrimdışı olduğunuzda son kopyayı kullanır. Eşya ve gemi adları İngilizcedir.
  - **Emtia** (iki ok): sekme, UEX'in fiyatı olan tüm emtialardaki en iyi ticaret rotalarını listeler. Adına göre filtrelemek için emtia kutusuna yazın; sıralama kalan tüm emtialara uygulanmaya devam eder. Filtre tek bir emtia bıraktığında sekme, en ucuza nereden alınıp en pahalıya nereye satılacağını da gösterir. Rotaları ambarınıza göre boyutlandırmak (**Karşılanabilir Ambar** veya **Dolu Ambar**) ve mesafeleri Gm olarak görmek için nerede olduğunuzu, geminizi ve bakiyenizi belirtin; oyun telemetrisi açıldığında Smart Citizen bunları kendisi doldurur. Yıldız sistemine, istasyon veya yüzeye ve ambarınızı dolduran stoğa göre süzün, en iyi fiyata veya yakınlığa göre sıralayın. Fiyatlar oyuncuların bildirdiği [UEX](https://uexcorp.space) sitesinden gelir, bu yüzden eski olabilir. Smart Citizen bunları en fazla saatte bir alır (yenileri için **Yenile**) ve çevrimdışı olduğunuz zamanlar için son kopyayı saklar.
  - **Ayrılmış sekmeler ve düzenler**: çekmecedeki bir sekmeyi basılı tutup çekmeceden dışarı sürükleyin; o bölümün istediğiniz yerde kendi penceresi olur. Geri koymak için pencerenin başlığını çekmeceye sürükleyin ya da X'ine tıklayın. Oyunun ekranında pencere çekmecenin görünümüyle oyunun üzerinde durur ve nişan alırken tıklamalarınız içinden geçer; başka bir monitörde normal bir penceredir. Sağ alt köşesinden boyutunu değiştirin. Çekmecenin son sekmesi **Düzenler** (dört kare), kayıtlı düzenlerinizi listeler: kullanmak için birine tıklayın. **Döşe** ve **Tek sütun** ayrılmış pencereleri hizalar, **Düzeni kaydet** de yerlerini bir adla (Ticaret, Madencilik...) saklar. Katman sekmesindeki **Ayrılmış sekme düzenleri** kutusu da aynısını yapar; ayrıca yeniden adlandırır, siler, seçilen ekranda düzenler ve **Tüm sekmeleri geri koy** sunar. Düzenler bu bilgisayarda kalır: ayar yedeklerinde ve Smart Sync'te yer almaz. Başka bir monitörde, X'in solundaki düğme pencereyi o ekranı kaplayacak şekilde büyütür; geri dönmek için tekrar tıklayın veya Esc'ye basın. Oyun açıkken oyunun ekranında soluktur, böylece bir sekme oyunu asla kapatmaz; oyun kapalıyken her ekranda çalışır.
  - **Gemi**, **Oyuncu** ve **Bilgi**: **Oyun telemetrisini oku** açıldığında Star Citizen'ın kendisinin bildirdikleri (aşağıya bakın). **Gemi** (üstten görülen bir gemi) geminizin adını, modunu, hızını, kalkanlarını, gövdesini, yakıtını ve gücünü gösterir. **Oyuncu** (baş ve omuzlar) bakiyenizi, nerede olduğunuzu, yaşamsal değerlerinizi ve dışarıdaki havayı gösterir. **Bilgi** (bir i) oyun durumunu, FPS'i, ping'i ve shard'ı, kanalı ve dili, metinlerinizin uygulanıp uygulanmadığını ve UEX fiyatlarıyla geliştirmelerinizin ne kadar eski olduğunu gösterir. Oyunun göndermediği her şey tire olarak görünür ve boş bir sekme nedenini ve ne yapılacağını söyler. Telemetri açıkken **Emtia** sekmesindeki gemi ve bakiye kendiliğinden dolar.
  - Her bölümün kendi anahtarı vardır; çekmeceyi kapatmak hepsini gizler.
- **Yeni planları sahip olunan olarak işaretle**, katman çalışırken ve metinler yüklendikten sonra `Game.log` dosyasını izler ve aldığınız planları sahip olunan olarak işaretler. Günlükleri Tara gibi yalnızca LIVE ve HOTFIX'i okur: Yapılandırma sekmesinde PTU, EPTU veya TECH-PREVIEW seçiliyse kapalı kalır.
- **Oyun telemetrisini oku** (varsayılan olarak kapalı), overlay çalışırken Gemi, Oyuncu ve Bilgi sekmelerinin Star Citizen'ın kendi telemetri akışını okumasını sağlar. Açmak, kurulu her kanalın `user.cfg` dosyasına üç satır ekler, kapatmak bunları geri çıkarır; değiştirdikten sonra Star Citizen'ı yeniden başlatın. Smart Citizen akışı yalnızca bu PC'de okur ve oyuna hiçbir şey göndermez. Anahtarın altındaki satır akışın canlı olup olmadığını, oyunu mu beklediğini ya da neden okunamadığını söyler. Açmak bu üç sekmeyi de işaretler; istediğinizin işaretini kaldırabilirsiniz.

Tarama çözücüsü bir hatayla karşılaşırsa durur ve durum çubuğu bunu bildirir. Yeniden denemek için katmanı durdurup yeniden başlatın; ayrıntılar Günlük sekmesindedir. Rehberli turda (**Rehberli Tur** düğmesi) bu sekme için bir adım bulunur.

## Yapılandırma Sekmesi

- **Görünüm** — uygulama temasını (aşağıya bakın) ve **Yazı boyutu** ayarını (Küçük, Orta veya Büyük) seçin. Yazı boyutu metni ve çevresindeki denetimleri birlikte ölçekler, böylece hiçbir şey kesilmez. Yeni boyut uygulama başlarken geçerli olduğundan Smart Citizen yeniden başlatmayı önerir. **Sistem Tepsisine Küçült** seçeneğini işaretlerseniz Smart Citizen küçültüldüğünde görev çubuğu yerine sistem tepsisine (saatin yanındaki simgeler) gizlenir, tepsideki simgesine tıklayarak geri getirebilirsiniz. Tepsideyken Smart Citizen'ı yeniden başlatmak, ikinci bir kopya açmak yerine o pencereyi geri getirir. Tepsiye ilk kez gittiğinde, saatin yanında Smart Citizen'ın çalışmaya devam ettiğini bildiren bir bildirim görünür.
- **Star Citizen Kurulum** — LIVE dizininizin yolu; kurulum sırasında otomatik algılanır, buradan düzenlenebilir. **Kanal** açılır listesi uygulamanın hangi kanalı okuyup yazacağını seçer; **Dil** açılır listesi ise uygulama ve oyun metinlerini değiştirir (yukarıdaki *Dil Değiştirin* bölümüne bakın).
- **Kurulum Konumunu Doğrula** — Smart Citizen'ın gerçekten oynadığınız Star Citizen kopyasını gösterip göstermediğini denetler. Bilgisayarınızda birden fazla kurulum varsa (taşınmış bir kitaplık klasörü, ikinci bir sürücü, yeniden kurulumdan kalanlar) uygulamanın, RSI Launcher'ın hiç başlatmadığı kuruluma yazıyor olması mümkündür: Uygula başarılı olduğunu bildirir, ancak oyunda hiçbir şey değişmez. Bu düğme bulabildiği her kurulumu bulur ve klasör adlarından tahmin yürütmek yerine başlatıcının kendi günlüğünü okuyarak başlatıcının gerçekte hangisini kullandığını söyler. Bulunan her kurulum kanıtıyla birlikte listelenir ve **Bu kurulumu kullan** tek tıklamayla Smart Citizen'ı o kuruluma yönlendirir. Kurulumunuz alışılmadık bir yerdeyse **Tüm sürücüleri tara** daha yavaş, daha derin bir arama yapar.
- **Smart Citizen Verileri** — `user.ini`, önbelleğe alınmış temel metinler, oluşturulan geliştirme INI dosyaları ve yedekler için klasör. Varsayılan olarak `Documents\Smart Citizen`; önbellek temizliği yavaşsa OneDrive dışına taşıyın.
- **DataForge önbellek klasörü** — `Data.p4k` dosyasından çıkarılan DataForge varlık verilerinin tutulduğu yer; yukarıdaki veri klasöründen ayrıdır. Varsayılan olarak `%LOCALAPPDATA%\Smart Citizen`. Bir çıkarma işlemi çalışırken en fazla yaklaşık 4,5 GB boş alana ihtiyaç duyar (zaten bir önbellek varsa daha az) ve çalışma dosyalarını bu klasörün yanında tutar; klasör OneDrive'da, bir ağ sürücüsünde veya çıkarılabilir sürücüdeyse ya da yolu çok uzunsa bunun yerine `%TEMP%` kullanılır. Yeterli alan yoksa başlamadan önce durur ve ne kadar alana ihtiyaç duyduğunu bildirir. Bu disk yükünü `C:` sürücüsünden uzak tutmak için **Gözat...** ile başka bir sürücü seçin; klasörü değiştirmek yeniden çıkarma yapmayı gerektirir.
- **Temel Yerelleştirme (P4K Çıkarma)** — orijinal yerelleştirmeyi ve DataForge varlık verilerini doğrudan kurulu oyununuzdan açmak için **Data.p4k Dosyasından Çıkar** düğmesine tıklayın. Temel metinler ve geliştirme verileri için tek kaynak budur.
- **INI İçe Aktar...** — mevcut bir INI dosyasını çakışma çözüm iletişim kutusu aracılığıyla geçersiz kılmalarınıza katın.
- **user.ini Dosyasını Sıfırla...** — etkin kanal için tüm kişisel düzenlemelerinizi silin. Onay ister ve temizlemeden önce mevcut `user.ini` dosyasını otomatik olarak yedekler.
- **user.ini Dosyasını Geri Yükle...** — kişisel düzenlemelerinizi önceki bir anlık görüntüye geri alın. Smart Citizen `user.ini` dosyasının dönüşümlü yedeklerini saklar (en fazla 5; her değişiklikten önce otomatik olarak alınır); böylece bir içe aktarma veya düzenleme ters giderse önceki bir sürümü seçip metinlerinizi geri alabilirsiniz. Geri yüklemenin kendisi de geri alınabilir: önce mevcut dosyanın anlık görüntüsü alınır.
- **Ayarları Dışa Aktar... / Ayarları İçe Aktar...** — tüm kurulumunuzu (ayarlar ve her kanalın `user.ini` dosyası) tek bir küçük zip'e yedekleyin veya yeni bir bilgisayarda geri yükleyin. Yukarıdaki *Ayarları Dışa / İçe Aktarın* bölümüne bakın.
- **Star Citizen Araçları → Gölgelendirici Önbelleğini Temizle…** — `%LOCALAPPDATA%\Star Citizen` içindeki her Star Citizen sürümünün gölgelendirici önbellek klasörünü listeler (ör. *Star Citizen Alpha 4.10.2*, *Star Citizen Tech Preview*). **Temizle**, sürümün `shaders` ve `vulkanshadercache` klasörlerini siler ve grafik ayarlarını korur; temizlenecek bir şeyi olmayan sürüm gri görünür. **Kaldır**, sormadan sürüm klasörünün tamamını grafik ayarlarıyla birlikte siler. Star Citizen açıkken ikisi de çalışmaz. Oyun önbelleği bir sonraki açılışta yeniden oluşturur, bu yüzden ilk açılış daha uzun sürer.

## Günlük Sekmesi

- Gerçek zamanlı uygulama günlüğü.
- Günlük düzeyine göre filtreleyin, en son kayıtlara otomatik kaydırın ve sorun giderme veya hata bildirimi için günlüğü **Dosyaya aktar…** ile dışa aktarın.

## Temalar

**Yapılandırma sekmesi → Görünüm** bölümünden bir tema seçin:

- **Varsayılan** — SCLE, Star Citizen'ın mobiGlas arayüzünden esinlenen koyu lacivert siber tema.
- **Açık / Koyu** — klasik arayüz temaları.
- **ODW** — Osiris DevWorks imzası, antika altın tonlarıyla lacivert kömür grisi.

## Pencere Düzeni

Smart Citizen pencere boyutunuzu, yana yerleştirilmiş Metin Düzenleyici'nin düzenini ve Metin Düzenleyici sütun genişliklerinizi açılışlar arasında hatırlar. Her sekme kendi içeriğini kaydırır; bu nedenle pencereyi istediğiniz kadar küçültebilir ve denetimlerin sıkışması veya kırpılması yerine kaydırarak her şeye ulaşabilirsiniz.

Düzeniniz kullanışsız bir hâle gelirse — ince bir şerit hâline sürüklenmiş bir sütun veya ekranınıza artık uymayan bir pencere boyutu — **Daha Fazla → Pencere Oranlarını Sıfırla** seçeneğini kullanın. Pencere boyutunu, panel düzenini ve sütun genişliklerini varsayılanlarına döndürür. Ayarlarınıza, düzenlemelerinize ve yerelleştirme verilerinize dokunulmaz.

## Durum Çubuğu

Yüklenen / değiştirilen kayıt sayısını ve çalışan arka plan işlemlerinin (çıkarma, oluşturma, uygulama) durumunu gösterir.

## Rehberli Tur

Rehberli turu yeniden izlemek için istediğiniz zaman araç çubuğundaki **Rehberli Tur** düğmesine tıklayın — her denetimi işaret eden ekran üstü açıklamalarla temel iş akışının adım adım anlatımı. Tur, yeni bir sürümü ilk kez başlattığınızda da otomatik olarak çalışır; böylece yeni bir kurulum hiçbir zaman boşlukta kalmaz. Kapatmak için istediğiniz zaman **Atla** düğmesine basın.

## SSS Sekmesi

**SSS** sekmesi en sık aldığımız soruları doğrudan uygulama içinde yanıtlar — Smart Citizen'ın hangi dosyalara dokunduğu, kullandığınız için yasaklanıp yasaklanamayacağınız, Windows'un yükleyiciyi neden işaretlediği ve değişikliklerinizi nasıl geri alacağınız. Önce oraya bakın; sorunuz orada yoksa Discord bir tık uzağınızda.

## Klavye Kısayolları

- **Ctrl+Shift+C** — Filtrelenmiş satırları panoya kopyalar (anahtar=değer biçiminde).

## Sorun Giderme

- **Tabloda hiçbir şey yok** — **Data.p4k Dosyasından Çıkar** işleminin tamamlandığından ve çıkarma sonrası yeniden yüklemenin bittiğinden emin olun, ardından ayrıştırma hataları için **Günlük Sekmesi**'ne bakın.
- **Geliştirmeler boş veya öğeler eksik** — Geliştirmeler sekmesinden **Geliştirmeleri Oluştur** işlemini çalıştırın; bir DataForge önbelleği gerektirir (henüz yapmadıysanız önce **Data.p4k Dosyasından Çıkar** düğmesine tıklayın).
- **Geliştirmeleri Uygula başarısız oluyor** — **Yapılandırma Sekmesi**'ndeki Star Citizen kurulum yolunu ve oyunun çalışmadığını doğrulayın.
- **Uygula işe yaradığını söylüyor ama oyunda değişiklik görünmüyor** — Birden fazla Star Citizen kurulumunuz olabilir ve Smart Citizen başlatmadığınız kurulumu gösteriyor olabilir. **Yapılandırma Sekmesi**'nde **Kurulum Konumunu Doğrula** düğmesine tıklayın: RSI Launcher'ın gerçekte kullandığı kurulumu adıyla belirtir ve uygulamayı tek tıklamayla o kuruluma yönlendirir.
- **Çıkarma, Data.p4k dosyasının kilitli olduğunu söylüyor** — RSI Launcher bir güncelleme indiriyor veya doğruluyor. Bitmesini bekleyin (veya başlatıcıyı kapatın), ardından **Data.p4k Dosyasından Çıkar** düğmesine yeniden tıklayın.
- **Çıkarma, yeterli boş alan olmadığını söylüyor** — Mesaj, alanı yetmeyen her sürücüyü, orada ne kadar boş alan olduğunu ve çıkarmanın ne kadar alana ihtiyaç duyduğunu belirtir. O sürücüde yer açın veya **Yapılandırma Sekmesi**'nde daha fazla boş alanı olan bir sürücüde bir **DataForge önbellek klasörü** seçin. Mevcut DataForge önbelleğiniz olduğu gibi kalır.
- **Çıkarma, Windows'un çalışma klasörü oluşturmayı reddettiğini söylüyor** — Mesaj klasörü belirtir. Bu klasörün izinlerini kontrol edin, Windows Güvenliği'nde Denetimli klasör erişimi aracılığıyla Smart Citizen'a izin verin veya **Yapılandırma Sekmesi**'nde başka bir **DataForge önbellek klasörü** seçin. Çıkarma başlamadı, bu yüzden mevcut DataForge önbelleğiniz olduğu gibi kalır.
- **Windows, DataForge önbelleğini oluşturmayı reddetti veya Smart Citizen önbelleğe ulaşamadı** — Mesaj klasörü belirtir. Bu klasörün izinlerini kontrol edin, Windows Güvenliği'nde Denetimli klasör erişimi aracılığıyla Smart Citizen'a izin verin, klasörün bulunduğu sürücüyü yeniden bağlayın veya **Yapılandırma Sekmesi**'nde başka bir **DataForge önbellek klasörü** seçin. Hiçbir şey değiştirilmedi: **Yapılandırma Sekmesi**'nde seçilen klasör kaydedilmedi ve çıkarma başlamadı. Sürücü bağlı olmadığı sürece Geliştirmeler sekmesi DataForge önbelleğini henüz çıkarılmamış olarak gösterir.
- **Çıkarma, DataForge önbellek klasörünün başka bir klasöre giden bir bağlantı olduğunu söylüyor** — Mesaj klasörü ve gittiği yeri belirtir. Bu klasör bir bağlantı noktası (junction) veya sembolik bağlantıdır ve Smart Citizen bir bağlantı üzerinden hiçbir şeyi silmez, bu yüzden çıkarma başlamadı ve mevcut DataForge önbelleğiniz olduğu gibi kalır. **Yapılandırma Sekmesi**'nde bağlantının gittiği klasörü **DataForge önbellek klasörü** olarak seçin, ardından yeniden çıkarın.
- **Oyun güncellemesinden sonra eski veriler** — **Data.p4k Dosyasından Çıkar** işlemini yeniden çalıştırın, ardından geliştirmeleri yeniden oluşturun.

## Bilinen Sorunlar

Bazı görev metni anormallikleri Star Citizen'ın kendi verilerinden kaynaklanır — bir sözleşme kaydındaki yanlış bir yerelleştirme anahtarı başvurusu veya verisi gerçek bir görünen ada bağlanmayan bir plan ödülü. Oyun sözleşmeleri ve plan ödüllerini çalışma zamanında kendi `Data.p4k` dosyasından okur; bu nedenle Smart Citizen bunları kaynağında düzeltemez, yalnızca ürettiği ve uyguladığı *metni* düzeltebilir. Uygulanabilir olduğunda bunları veri veya oluşturma düzeyinde aşarız; böylece oyun içi sonuç yine de doğru okunur.

- **Jorrit Dossier — "Updated Power Usage Data" Energy Anomaly metnini gösteriyor** — CIG Issue Council [STARC-176797](https://issue-council.robertsspaceindustries.com/projects/STAR-CITIZEN/issues/STARC-176797). CIG'nin `Hockrow_FacilityDelve_P2M4-Stanton4_Repeat` sözleşmesi, `Description` parametresini kendi `P2M4_Repeat_desc` yerine `@Hockrow_FacilityDelve_P2M1_Repeat_desc` anahtarına yönlendirir; bu nedenle oyuncular oyun içinde "Power Usage Data" başlıklı bir görev için P2M1'in Energy Anomaly hikâye metnini görür. Smart Citizen bunu, her ikisi de `patches/contracts/contractgenerator/mercenary_guild/hockrowagency/hockrowagency_facilitydelve.patch.json` dosyasında bildirilen iki adımla aşar:
  1. Geliştirme oluşturucumuzun doğru P2M4 plan havuzunu (Corbel Smolder, Geist Rogue/Whiteout) P2M1'inkine katlamak yerine `P2M4_Repeat_desc` anahtarına bağlaması için bir DataForge XML düzenlemesi.
  2. `P2M4_Repeat_desc` anahtarının tüm içeriğini (hikâye metni ve kendi plan havuzu) etiketli bir ayırıcıyla `P2M1_Repeat_desc` anahtarının sonuna ekleyen bir yerelleştirme metni geçici çözümü. Oyun hatalı işaretçiyi okuyup her iki sözleşme için de `P2M1_Repeat_desc` anahtarına baktığından, P2M4 sözleşmesi artık amaçlanan içeriğini gösterir. P2M1 oyuncuları P2M4 bloğunu kendi açıklamalarının ardından etiketli bir ek olarak görür — daha kalabalık, ama artık her iki sözleşme de doğru plan havuzunu ve doğru hikâye metnini gösterir.

  CIG STARC-176797 sorununu düzelttiğinde yama dosyasının tamamı silinebilir ve bir sonraki yeniden oluşturma yine temiz, ayrı açıklamalar üretir.

- **Yakıt ikmali görevleri bozuk nozul adları gösteriyor** (ör. bir görevin POTENTIAL BLUEPRINTS listesinde "Norfield" yerine "Nozzle Fuelgiver Grin Nozzlefast"). Yakıt nozulu plan ödülleri, CIG'nin verilerinde diğer üretilebilir öğeler gibi çözümlenebilir bir varlık adına bağlanmaz; bu nedenle geliştirme oluşturucumuz gerçek ürün adı yerine dahili dosya adının çözülmüş bir sürümüne düşüyordu. Bilinen 8 yakıt nozulu varyantının tümü (Marlin, Lindstrom, Bendix, Torrez, Ezra, Norfield, Harkin, RN-7s) için `scripts/generate_enhancements_ini.py` içindeki bilinen ad düzeltmesiyle giderildi; zaten gördüğünüz görevlerde düzeltmeyi almak için **Geliştirmeleri Oluştur** ve **Geliştirmeleri Uygula** işlemlerini yeniden çalıştırın.

## Kılavuzlar

Karolinger Guides ile yazılan adım adım Smart Citizen kılavuzları [Smart Citizen kılavuzlar sayfasında]({KAROLINGER_GUIDES_URL}). Pencerenin altındaki **Karolinger Guides** logosu aynı sayfayı açar ve rehberli turun son adımı video eğitimine bağlanır.

## Geri Bildirim, Hatalar ve Özellik Oylaması

- Özel Smart Citizen Discord kanalında **hata bildirin, özel yapılandırmalarınızı paylaşın ve gelecek özelliklere oy verin**: [Osiris DevWorks Discord — #smart-citizen feedback & voting](https://discord.com/channels/1438175448420057323/1472394204347895890) (önce Osiris DevWorks Discord sunucusuna katılmayı gerektirir — [davet](https://discord.gg/BNzRegKZ7k)). Özellik önceliklendirmesi o kanaldaki tepkiler/oylarla belirlenir; bir istek ne kadar çok talep görürse o kadar erken gelir.
- Bir hata bildirirken günlüğü ekleyin (Günlük Sekmesi → **Dosyaya aktar…**) ve kullandığınız Star Citizen sürümünü belirtin; böylece orijinal sorunları yukarı akış değişikliklerinden ayırt edebiliriz.
