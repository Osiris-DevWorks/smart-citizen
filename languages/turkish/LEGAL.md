# Smart Citizen — Yasal Bilgiler ve Uyumluluk

Bu sayfa, Smart Citizen'a ilişkin tüm yasal, lisans ve veri işleme bildirimlerini tek bir yerde toplar. Burada yer alan bir husus, yürütülebilir dosyanın yanında sunulan `LICENSE` veya `NOTICE` dosyalarıyla çelişirse bu dosyalar esas alınır.

*Bu belge bir çeviridir; herhangi bir farklılık durumunda İngilizce `docs/LEGAL.md` sürümü esas alınır.*

## Star Citizen / Cloud Imperium Bildirimi

Smart Citizen, Star Citizen için **resmî olmayan bir topluluk aracıdır**. Cloud Imperium Games (CIG) veya Roberts Space Industries (RSI) tarafından geliştirilmemiştir, onaylanmamıştır, desteklenmemiştir ve bunlarla hiçbir şekilde bağlantılı değildir. Smart Citizen, CIG'nin hayranlar tarafından üretilen içerik ve araçlara yönelik "Made by the Community" (Topluluk Tarafından Yapıldı) yönergeleri kapsamındadır.

**Star Citizen®**, **Roberts Space Industries®** ve **Cloud Imperium®**, Cloud Imperium Rights LLC ve Cloud Imperium Rights Ltd'nin tescilli ticari markalarıdır. `Data.p4k` içeriği, gemi ve bileşen modelleri, eşya adları, görev metinleri ve evren hikâyesi dahil tüm Star Citizen oyun verileri Cloud Imperium Rights LLC'nin fikri mülkiyetidir.

Katmanın gösterdiği gemi resimleri, üretici logoları ve aUEC simgesi dışında (bkz. *Paketle Sunulan Üçüncü Taraf Yazılımlar*), Smart Citizen hiçbir CIG veya RSI içeriğini yeniden dağıtmaz. Uygulama, yerel bilgisayarınızdaki **kendi lisanslı Star Citizen kurulumunuzdan** dosyaları okur ve kullanıcı tarafından özelleştirilmiş metinleri aynı kuruluma geri yazar. CIG'ye ait hiçbir içerik Smart Citizen aracılığıyla bilgisayarınızdan dışarı çıkmaz.

## Smart Citizen Lisansı

Smart Citizen, **Apache License, Version 2.0** kapsamında lisanslanmış açık kaynaklı bir yazılımdır. Lisansın bir kopyasını [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0) adresinden edinebilirsiniz. Lisans metninin tamamı, yürütülebilir dosyanın yanındaki `LICENSE` dosyasında sunulur; kaynak kodu ise [GitHub deposunda](https://github.com/Osiris-DevWorks/smart-citizen) mevcuttur.

Yürürlükteki yasaların gerektirdiği veya yazılı olarak kararlaştırıldığı durumlar dışında, Lisans kapsamında dağıtılan yazılım, açık ya da zımni **hiçbir tür garanti veya koşul olmaksızın "OLDUĞU GİBİ" esasıyla** dağıtılır. İzinleri ve sınırlamaları düzenleyen özel hükümler için Lisansa bakınız.

## Paketle Sunulan Üçüncü Taraf Yazılımlar

Smart Citizen, yükleyicisi içinde aşağıdaki üçüncü taraf yazılımları sunar. Her birinin tam atıf metni, yürütülebilir dosyanın yanındaki `NOTICE` dosyasındadır.

- **unp4k / unforge** — `assets/unp4k/` altında `unp4k.exe` ve `unforge.exe` olarak paketlenmiştir. Osiris DevWorks, özgün [dolkensp/unp4k](https://github.com/dolkensp/unp4k) projesinin paralel çıkarma ve performans iyileştirmeleri içeren kendi çatallamasını ([odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)) sunar. `Data.p4k` dosyasını açmak ve DataForge varlık dosyalarını XML'e dönüştürmek için kullanılır. **MIT License** kapsamında lisanslanmıştır.
- **PyQt6** — Riverbank Computing tarafından geliştirilen arayüz çerçevesi. Ticari olmayan dağıtım için **GNU General Public License v3 (GPL-3.0)** kapsamında kullanılır; Riverbank'tan ticari lisans da edinilebilir. Smart Citizen ücretsiz, açık kaynaklı bir topluluk aracıdır ve GPL-3.0 koşullarını karşılar.
- **lxml** — lxml.de tarafından geliştirilen XML ayrıştırma kütüphanesi. **BSD-3-Clause License** kapsamında kullanılır.
- **grpcio** — gRPC Authors tarafından geliştirilen gRPC kütüphanesi. **Apache License 2.0** kapsamında, yalnızca açtığınızda oyunun kendi telemetri akışı için kullanılır.
- **Katman teması yazı tipleri**: Audiowide, Cinzel, Exo 2, Jura, Krona One, Michroma, Orbitron, Oswald, Rajdhani, Russo One ve Teko, gemi üreticisi temaları için `assets/fonts/makers/` içinde. Her biri **SIL Open Font License 1.1** ile lisanslıdır ve lisans metni yanındadır. Bu temaların gösterdiği üretici adları ve logoları, Cloud Imperium Rights LLC'ye ait Star Citizen ticari markalarıdır ve burada hayran içeriği olarak kullanılır.
- **segno** — Lars Heuer tarafından geliştirilen QR kod kütüphanesi. **BSD 3-Clause Lisansı** kapsamında, yalnızca Katman sekmesindeki tablet görünümünün QR kodunu çizmek için kullanılır.
- **PyAV** ve **FFmpeg** (x264 ile) — PyAV Projesi ile FFmpeg ve x264 geliştiricilerinin video kütüphaneleri. PyAV **BSD 3-Clause Lisansı**, FFmpeg ve x264 **GNU General Public License v2 veya sonrası** altında, yalnızca Citizen Guard'ın ekran kliplerini yazmak için kullanılır.
- **Gemilerin üstten görünümleri**: katmanın Gemi sekmesinin kalkan göstergesinin içine çizdiği, her geminin üstten görünen resimleri; `assets/ship_tops/` altında paketlenmiştir. Gemi görselleri [Starjump Fleetviewer](https://hangar.link/fleet/canvas) izniyle, Osiris DevWorks'ün Battlestations'ı aracılığıyla kullanılmıştır. Gemiler, Cloud Imperium Rights LLC'ye ait Star Citizen içeriğidir ve burada hayran içeriği olarak kullanılmaktadır.
- **aUEC simgesi**: oyunun kendi para birimi simgesi, katmanın Kazanç sekmesinde gösterilir. Cloud Imperium Rights LLC'ye ait Star Citizen içeriğidir ve burada hayran içeriği olarak kullanılmaktadır.
- **Safe Citizen sesleri**: `assets/sounds/safe_citizen/` içinde gelen sesli uyarılar; hexgrad'ın Kokoro metinden sese modeliyle (UK Kadın, UK Erkek ve US Kadın sesleri, **Apache License 2.0** altında kullanılır) ve Supertone'un Supertonic metinden sese modeliyle (US Erkek sesi, **OpenRAIL-M Lisansı** altında kullanılır) önceden hazırlandı. Smart Citizen kayıtları çalar ve iki modelden hiçbirini içermez.

Python standart kütüphanesi ve PyInstaller tarafından paketlenen diğer çalışma zamanı bağımlılıkları kendi lisanslarına tabidir; bkz. Python Software Foundation License: [docs.python.org/3/license.html](https://docs.python.org/3/license.html).

## Gizlilik ve Veri İşleme

Smart Citizen **yerel bir masaüstü uygulamasıdır**. Düzenlemelerinizi, `user.ini` dosyanızı, `base.ini` dosyanızı, özelleştirmelerinizi veya bilgisayarınızdaki başka herhangi bir içeriği Osiris DevWorks'ün ya da herhangi bir üçüncü tarafın işlettiği bir sunucuya iletmez.

### Bilgisayarınızda kalanlar

Her şey. Yerelleştirme düzenlemeleriniz, yedekleriniz, uygulama ayarlarınız ve DataForge önbelleğiniz yalnızca yerel diskinizde bulunur:

- **Ayarlar** — Varsayılan kurulumda `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen` altındaki Windows Kayıt Defteri; taşınabilir sürümde ise yürütülebilir dosyanın yanındaki `config.json`.
- **Kullanıcı düzenlemeleri + yedekler** — Varsayılan olarak `Documents\Smart Citizen\{channel}\` (Yapılandırma sekmesinden yapılandırılabilir; taşınabilir sürüm bunun yerine `<exe-dir>\data\` kullanır).
- **DataForge XML önbelleği** — `%LOCALAPPDATA%\Smart Citizen\{channel}\cache\dataforge\`.
- **Çökme dökümleri + elle yapılan günlük dışa aktarımları** — `Documents\Smart Citizen\logs\` (veya taşınabilir sürümdeki karşılığı); yalnızca uygulama çöktüğünde veya Günlük sekmesinde *Dosyaya aktar…* düğmesine tıkladığınızda yazılır.
- **Smart Sync** — yalnızca açarsanız. Smart Citizen sahip olduğunuz planları, metin düzenlemelerinizi ve ayarlarınızı Yapılandırma sekmesinde seçtiğiniz klasöre yazar ve diğer bilgisayarlarınızın dosyalarını oradan okur. Bu klasör bir bulut klasörüyse (OneDrive, Dropbox, Google Drive) dosyaları o hizmet kopyalar; Smart Citizen'ın kendisi hiçbir şey göndermez.

### Ağ üzerinden gidenler

Smart Citizen yalnızca sekiz durumda giden ağ isteği yapar:

- **Güncelleme denetimi** — Kurulu sürümü en son GitHub sürümüyle karşılaştırmak için yaklaşık 6 saatte bir `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` adresine yapılan küçük, kimlik doğrulamasız bir istek. Yalnızca sürüm meta verilerini (etiket adı, sürüm URL'si) döndürür; hiçbir Smart Citizen durumu gönderilmez.
- **Dil indirmeleri** — İngilizce dışında bir dile geçtiğinizde Smart Citizen, o dilin topluluk tarafından çevrilmiş `global.ini` dosyasını yapılandırılmış URL'den (varsayılan olarak [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) GitHub deposundan) indirir. İndirme yerel olarak önbelleğe alınır; bilgisayarınızdan hiçbir şey gönderilmez.
- **Kullanıcı tarafından yapılandırılan uzak kaynaklar** — Yapılandırma sekmesinde bir `http(s)://` URL'sine işaret eden bir veri kaynağı yapılandırdıysanız Smart Citizen, kaynak dosyalarını yenilerken bu URL'yi alır. Kurulum sonrası varsayılan durumda bu yalnızca `global` kaynağının GitHub-raw URL biçimi için geçerlidir; v1.0'dan bu yana standart yapılandırma `base.ini` dosyasını bunun yerine yerel Data.p4k çıkarımınızdan okur.
- **SCO Eşya Bulucu mağaza listesi** — Overlay, Eşya Bulucu bölümü açıkken çalıştığı sürece Smart Citizen mağaza ve eşya fiyatı listesini [UEX](https://uexcorp.space) API'sinden (`api.uexcorp.uk`) en fazla 12 saatte bir indirir. Bunlar yalnızca uygulamanın adını ve sürümünü taşıyan iki basit istektir; bilgisayarınızdan hiçbir şey gönderilmez. Liste yerel olarak önbelleğe alınır. Durdurmak için Katman sekmesinde Eşya Bulucu'yu kapatın.
- **SCO Emtia sekmesi fiyatları** — Overlay Emtia bölümü açıkken çalıştığı sürece Smart Citizen, emtia fiyatlarını, ticaret terminallerini ve gemi ambar boyutlarını [UEX](https://uexcorp.space) API'sinden (`api.uexcorp.uk`) en fazla saatte bir veya Yenile'ye bastığınızda indirir. Nerede olduğunuzu belirttiğinizde veya yakınlığa göre sıraladığınızda, UEX'ten terminal çiftleri arasındaki mesafeyi de ister, her çift için küçük bir istek, ve bunları 30 gün saklar. İstekler yalnızca uygulamanın adını, sürümünü ve terminal numaralarını taşır; bakiyeniz, geminiz ve konumunuz bilgisayarınızda kalır. Her şey yerel olarak önbelleğe alınır. Durdurmak için Katman sekmesinde Emtia bölümünü kapatın.
- **SCO Executive Hangar zamanlayıcısı** — Overlay Bilgi bölümü açıkken çalıştığı sürece Smart Citizen hangar zamanlayıcısının ayarlarını [exec.xyxyll.com](https://exec.xyxyll.com) adresinden (Xyxyll'in Executive Hangar zamanlayıcısı, MIT lisansı) en fazla 6 saatte bir okur. Bu, yalnızca uygulamanın adını ve sürümünü taşıyan tek bir basit istektir; bilgisayarınızdan hiçbir şey gönderilmez. Ayarlar yerel olarak önbelleğe alınır ve üstteki dünya saati yalnızca bilgisayarınızın saatini kullanır. Durdurmak için Katman sekmesinde Bilgi bölümünü kapatın.
- **Battlestations hesap bağlantısı** — Yalnızca Katman sekmesinde **Hesabı bağla**'ya tıklarsan. Tarayıcın Battlestations'ı (`battlestations.osiris-devworks.com`, Osiris DevWorks tarafından) açar; orada Discord ile giriş yapıp İzin Ver'e basarsın. Smart Citizen Discord girişini hiç görmez. Ardından Windows hesabınla şifrelenmiş, ayar yedeğine veya Smart Sync'e hiç girmeyen bir bağlantı anahtarı saklar. Bağlıyken Resolver, gösterdiği madencilik gemisi için kaydettiğin donanımı `api-battlestations.osiris-devworks.com` adresinden her oturumda gemi başına bir kez ister; istek yalnızca anahtarı ve geminin adını taşır. Katman sekmesindeki **Bağlantıyı kes** ya da sitedeki Bağlı Uygulamalar anahtarı kaldırır.
- **Gemi sekmesi donanımı** — Yalnızca katman çalışırken Gemi sekmesi ve oyun telemetrisi açıkken. Bir oturumda bir gemiyle ilk kez uçtuğunda Smart Citizen, `api-battlestations.osiris-devworks.com` adresinden o geminin donanımını ister: hesabın bağlıysa kaydettiğin donanımı, değilse fabrika donanımını. İstek yalnızca geminin adını, hesap bağlıysa bağlantı anahtarını da taşır. Durdurmak için Gemi sekmesini kapat.

### Smart Citizen Katmanı

Katman siz başlatana kadar kapalıdır. Çalışırken okuduğu her şey bilgisayarınızda kalır:

- **Ekran** — sinyal sayısını okumak için maden tarayıcısının göstergesinin çevresindeki küçük bir alanı yakalar. "Tarama alanını ayarla" penceresindeki **Otomatik bul** sayıyı tüm ekranda arar. Yakalamalar bellekte okunur ve kaydedilmez.
- **Game.log** — aldığınız planları ve Kazanç sekmesi için kabul edip tamamladığınız görevleri, alıp sattıklarınızı ve talep ettiğiniz gemileri bulmak üzere Star Citizen'ın günlüğünü okur.
- **Windows** — nişan alırken çekmecenin tıklamalarınızı oyuna geçirmesi için Windows'a hangi pencerenin önde olduğunu ve fare işaretçisinin görünüp görünmediğini sorar. Oyunun hangi ekranda olduğunu da sorar. Katman sekmesi de açık olduğu sürece bunu sorar, Star Citizen ile seçili **Otomatik başlat** da oyunun ne zaman başladığını ve kapandığını görmek için sorar.
- **Pencere modu** — Katman sekmesi, oyun Kenarlıksız (Borderless) olarak ayarlı değilse sizi uyarmak için oyun profilinizde kayıtlı pencere modunu okur.
- **Çekmece kısayolu** — yalnızca bir kısayol ayarlarsanız. Star Citizen öndeyken Windows'a kısayolun tuşunun basılı olup olmadığını sorar; Ctrl, Alt, Shift ve Win tuşlarını yalnızca o tuş basılıyken sorar. Başka hiçbir tuşu sormaz ve yazdıklarınızı asla almaz.

Oyunun belleğini asla okumaz ve oyuna asla kanca atmaz veya enjekte olmaz. Siz **Oyun kontrollerini etkinleştir** seçeneğini açmadıkça oyuna hiçbir şey göndermez (aşağıya bakın).

Katman sekmesindeki **Oyun telemetrisini etkinleştir** siz açana kadar kapalıdır. Açıkken Smart Citizen, kurulu her kanalda Star Citizen'ın `user.cfg` dosyasına üç satır ekler (kapatmak bunları çıkarır) ve katman çalışırken çekmecedeki Gemi, Oyuncu, Bilgi ve Kazanç sekmelerini ve tablet görünümünün sekmelerini doldurmak için oyunun bu PC'de kendisinin sunduğu telemetri akışını (127.0.0.1, port 2942) okur. Tek başına bu seçenek akışı yalnızca okur ve oyuna asla komut göndermez. Okuduğu hiçbir şey, **Tablet görünümü** ile kendi ağınızda gösterilenler dışında, bilgisayarınızdan çıkmaz. Star Citizen 5.0'da her bağlantıda akışın parolasını da oyun profilinden okur ve yalnızca bu bilgisayardaki oyuna gönderir. Katman sekmesine yapıştırdığın parola bu bilgisayarda Smart Citizen ayarlarında tutulur; asla dışa aktarılmaz veya eşitlenmez.

Katman sekmesindeki **Kazanç** siz açana kadar kapalıdır. Bir oturum sırasında aUEC'nizin her artışını ve azalışını, alıp sattıklarınızı ve talep ettiğiniz gemileri, **Tamamlanan görevleri takip et** açıksa tamamladığınız görevleri de kaydeder. Yalnızca son oturum, bu PC'deki Smart Citizen ayarlarında saklanır. Asla dışa aktarılmaz veya eşitlenmez; yeni bir oturum başlatmak onun yerini alır.

Katman sekmesindeki **Notlar**, siz açana kadar kapalıdır. Oraya yazdıklarınız ve zamanlayıcıyı ne zaman başlattığınız bu bilgisayarda Smart Citizen'ın ayarlarında tutulur ve ayar yedeğine girer. Hiçbir zaman eşitlenmez. Tablet görünümü açıkken, ev ağınızda onun sayfasını açan her cihaz notlarınızı okuyabilir ve değiştirebilir.

**Safe Citizen**, oyundan yalnızca bir tablette bir düğmeye dokunduğunuzda bir şey ister: Kuantumdan Çık, oyunun telemetri akışından oyunun kendi `v_toggle_qdrive_engagement` eylemini, Gücü Kapat ise `v_power_set_off` eylemini her dokunuşta bir kez ister. Telemetrinin veya ekranın gösterdiği bir şey yüzünden asla bir şey gönderilmez; tuş veya başka bir giriş de gönderilmez. Safe Citizen açıkken, kaplama durdurulmuş olsa bile (Oyun telemetrisini etkinleştir açıksa) telemetri akışını okur. Kendi tuşlarınızı göstermek için oyun profilinizde kayıtlı tuş atamalarını (`actionmaps.xml`) okur. Bir engellemeyi fark etmek için, siz uçarken ekranınızda ayarladığınız kutuyu saniyede yaklaşık bir kez yakalar ve bilgisayarınızda Windows'un kendi metin okuyucusuyla okur. Görüntüler saklanmaz ve hiçbir yere gönderilmez.

**Citizen Guard** sen açana kadar kapalıdır. Açıkken birkaç saniyede bir Windows'a oyunun telemetri bağlantı noktasına (127.0.0.1:2942) hangi programların bağlı olduğunu, her birinin dosyası ve imzalayanıyla sorar ve telemetri ayarları için `user.cfg` ile oyun profilini okur. Tuş kontrolü açıkken Windows'a yalnızca güç, fırlatma ve kendini imhaya atadığın tuşların ve joystick düğmelerinin basılı olup olmadığını sorar, başka hiçbir tuşu sormaz. Klip kaydet açıkken oyun ekranının son saniyelerini bellekte tutar. Olaylar, klipler ve güvendiğin programlar bu PC'de, `Documents\Smart Citizen\incidents` içinde ve Smart Citizen'ın ayarlarında kalır; hiçbir şey hiçbir yere gönderilmez ve bir CIG destek talebine neyi ekleyeceğini sen seçersin. `user.cfg` dosyasını yalnızca Düzelt veya Kapat'a bastığında değiştirir, bir programı yalnızca Programı kapat'a bastığında kapatır.

Katman sekmesindeki **Oyun kontrollerini etkinleştir** siz açana kadar kapalıdır ve oyunun kendi seçeneklerinde **Game Telemetry Actions** ayarının da açık olmasını gerektirir. Açıkken iniş takımı, kapılar, güç, uçuş yardımları, ateş ayarları, iniş izni, kenetlenme ve kuantum yolculuğunu başlatma gibi gemi, madencilik, kurtarma ve birinci şahıs kontrollerini katmandan kullanabilirsiniz. Smart Citizen bir kontrolü yalnızca siz kullandığınızda gönderir, asla kendiliğinden göndermez ve yalnızca oyunun bu PC'de sunduğu akış üzerinden gönderir. Tuş basışı veya fare girdisi göndermez; silah ateşleyemez, sizi fırlatamaz ve kendini imha etmeyi başlatamaz.

Katman sekmesindeki **Tablet görünümü**, siz açana kadar kapalıdır. Açıkken ve katman çalışırken Smart Citizen, çekmecenin sekmelerini bu PC'den (8765 numaralı port ya da bir sonraki boş port) yalnızca yerel ağınızdaki tabletlere, telefonlara ve diğer bilgisayarlara bir web sayfası olarak sunar. Bu ağdaki herkes sayfayı açabilir, çekmecenin gösterdiklerini görebilir (oyun telemetrisi açıkken cüzdanınızı ve konumunuzu da) ve onu çekmecedeki gibi kullanabilir. İnternete hiçbir şey gitmez. Siz **Tablet görünümünde oyun kontrollerini etkinleştir** seçeneğini de açmadıkça sayfa oyun kontrollerini kullanamaz; bu seçenek siz açana kadar kapalıdır. Açıkken o ağdaki herkes onları kullanabilir.

### Smart Citizen'ın **yapmadığı** şeyler

- Hiçbir türde telemetri, analiz veya kullanım raporlaması yoktur.
- Kişisel olarak tanımlanabilir hiçbir bilgi toplanmaz, saklanmaz veya iletilmez.
- Arka planda veri yükleme yoktur.
- Uzak bir sunucuya otomatik çökme raporlaması yoktur — çökme dökümleri **yalnızca yerel olarak** `Documents\Smart Citizen\logs\` altına yazılır. Bir hata bildirimi için bunlardan birini paylaşmak isterseniz dosyayı kendiniz kopyalayıp yapıştırırsınız.
- Hesap yok, oturum açma yok, uzak kimlik yok.

Yukarıdakilerle çelişen bir davranış tespit ederseniz lütfen [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues) adresinden bir hata bildirimi açın.

## Yapay Zekâ Kullanımı Beyanı

Smart Citizen kaynak kodunun bazı bölümleri, Anthropic'in yapay zekâ kodlama asistanı **Claude**'un yardımıyla yazılmıştır. Üretilen kod, **birleştirilmeden önce insan bir proje yürütücüsü tarafından incelenir ve onaylanır** — yapay zekâ doğrudan commit yapmaz ve diğer tüm kod katkılarıyla aynı şekilde ele alınır: okunur, test edilir ve yalnızca kendi değeri üzerinden kabul edilir.

Özellikle:

- Yapay zekâ desteği; üreteçlerin, sınıflandırıcıların, yeniden düzenlemelerin ve testlerin geliştirilmesini hızlandırır. Yapay zekâ yardımıyla oluşturulan commit'ler, geçmişin denetlenebilir olması için commit mesajlarında bir `Co-Authored-By: Claude` satırı taşır.
- Tüm Star Citizen oyun verisi ayrıştırma mantığı, görev sınıflandırması ve metin işleme kuralları insan proje yürütücüleri tarafından tasarlanır ve gerçek DataForge önbellek örnekleriyle doğrulanır.
- Smart Citizen'ın bazı arayüz ve belge çevirileri, insan çevirileri gelene kadar yer tutucu olarak yapay zekâ tarafından üretilmiştir. Bunlar dil ve metin bazında `languages/TRANSLATIONS.md` dosyasında izlenir ve insan çevirileri geldikçe değiştirilir. Mevcut insan çevirileri yapay zekâ tarafından hiçbir zaman değiştirilmez.
- **Uygulamanın kendisi hiçbir yapay zekâ veya makine öğrenimi özelliği içermez.** Smart Citizen hiçbir model paketlemez, çalışma zamanında hiçbir yapay zekâ hizmetini çağırmaz ve düzenlemelerinizi ya da Star Citizen oyun verilerini bir yapay zekâ sağlayıcısına iletmez.
- Safe Citizen'ın sesli satırları yayından önce metinden sese modelleriyle hazırlandı (yukarıdaki teşekkürlere bakın). Uygulama bu kayıtları çalar; hiçbir model çalıştırmaz.

## Yasal Endişelerin Bildirilmesi

Smart Citizen'ın sahip olduğunuz bir telif hakkını, ticari markayı veya başka bir hakkı ihlal ettiğini düşünüyorsanız — ya da uygulamanın verilerinizi nasıl işlediğine ilişkin bir sorunuz varsa — bir issue açın veya [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k) sunucusu üzerinden proje yürütücüleriyle iletişime geçin.
