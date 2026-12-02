# QuotaBoard ürün yol haritası

**Amaç:** QuotaBoard'u yerel AI çalışma ortamının kapasite ve bağlantı merkezine dönüştürmek: kullanıcının bağladığı hesapları, limitleri/kredileri, yerel CLI'ları ve agent araçlarını tek yerden yönetmek; günlük kullanımda neyin ne zaman kısıtlanacağını anlaşılır biçimde göstermek.

**Öncelik tanımı:** P0 = rekabet edebilmek için yakın dönem; P1 = ürünü belirgin biçimde güçlendiren devam işleri; P2 = kapsam ve dağıtım genişletme. Sıra, kullanıcıya değer, mevcut altyapıya yakınlık ve rekabet etkisi birlikte düşünülerek verildi. Efor tahmini görecelidir: S / M / L.

**Mevcut güçlü temel:** Yerel çalışma, Claude oturum harcaması, Codex/Antigravity/OpenRouter kotaları, Multica run-agent-issue eşleştirmesi, tükenme tahminleri, kurallı öneriler, hatırlatmalar ve onaylı fallback/model işlemleri.

## P0 — Bağlantı ve hesap temeli (provider sayısını artırmadan önce)

**Ürün kararı:** QuotaBoard tek ekranda her şeyi sunar; fakat bütün ölçüleri tek bir “kota” veya takvimde birbirine karıştırmaz. Ana sayfa yalnızca kullanıcının etkinleştirdiği bağlantıları gösterir. Görünüm; **LLM plan kotaları**, **API/üretim kredileri**, **abonelikler** ve **agent araç erişimi** gruplarına ayrılır. Aynı tarihli ve güvenilir yenilenme/yenileme olayı takvimde ortak zaman ekseninde görülebilir; türü ve birimi her zaman açık kalır. MCP araç kaydı tek başına kota bağlantısı sayılmaz.

**Hedef bağlantı modeli:** Provider, onun makinedeki kurulumu, her provider'a ait bir veya daha fazla bağlantı/hesap ve o bağlantının desteklediği yetenekler ayrı kayıtlardır. Bir bağlantı; kullanıcı görünen adı, sağlayıcının döndürdüğü gerçek hesap/workspace kimliği varsa o kimlik, erişim yöntemi, yetenekler, son başarılı okuma, sağlık ve veri kaynağını taşır. “Hesap 1” gibi kimliği belirsiz sıra adları yerine gerçek kimlik veya kullanıcının verdiği isim gösterilir.

| Öncelik | Takip edilebilir iş | Kabul ölçütü |
|---:|---|---|
| 1 · P0 | [~] **Provider ve yetenek kataloğu:** `provider-catalog.json` artık yerleşik servislerin adını, ölçü türü/birimini, desteklenen bağlantı yöntemlerini, MCP adresini ve manuel/API hesap ayarlarını tanımlıyor; Settings servis kartları ve MCP kartları bu kayıttan üretiliyor. CLI/API ile gerçek ölçüm okuyucuları sağlayıcı adapter'ı gerektiriyor; adapter sözleşmesi ve özel koşulsuz yeni provider ekleme tamamlanmadı. | Yeni MCP veya manuel servis kataloğa veri ekleyerek ayarlanabilir; yeni gerçek veri okuyucu ortak adapter sözleşmesini kullanır ve Overview/takvimde yeni provider koşulu istemez. |
| 2 · P0 | [~] **Çoklu bağlantı ve hesap modeli:** Aynı provider için birden fazla hesap/workspace ekle, bağlantı adını değiştir, yeniden adlandır, devre dışı bırak ve kaldır. Kaynak hesabın sağladığı kimliği sakla; adlandırma kuralını kullanıcıya açıkla. Antigravity hesapları ve servis görünen adları düzenlenebiliyor; ElevenLabs/Higgsfield API anahtarları ayrı isimli hesaplar olarak eklenip kaldırılabiliyor. CLI/OAuth profillerini genel çoklu bağlantıya taşıma işi sürüyor. | Her bağlantının kimliği ve durumu birbirinden bağımsızdır; agent/runtime eşlemesi tek bir sabit hesap adına dayanmaz. |
| 3 · P0 | [~] **Bağlantı sihirbazı ve durum makinesi:** Yerleşik servislerde CLI/API/manual ve ajan MCP durumları Ayarlar'da ayrı gösteriliyor; kullanıcı özel MCP ve elle izlenen servis ekleyebiliyor. Katalog seçimi, genel CLI kurulum/giriş akışı ve ortak bağlantı durum makinesi sırada. | Bağlanmamış katalog öğeleri genel bakışta görünmez; Ayarlar'da neyin algılandığı ve kullanıcının hangi adımı atması gerektiği görünür. |
| 4 · P0 | [~] **CLI yaşam döngüsü yönetimi:** Settings’ten yerel Multica komutu/seçenekleri, geçmiş aralığı, ajan dosyası klasörü ve yayınlama/yedek komutları düzenlenebiliyor. Katalogdaki CLI'lar için kurulu olma, sürüm ve executable yolu gösteriliyor; özel CLI kayıtları eklenip düzenlenebiliyor/duraklatılıp kaldırılabiliyor ve kullanıcı açıkça başlatınca kayıtlı CLI giriş komutu çalışıyor. Kurulum kaynağı gösterimi, güvenilir yükleme/güncelleme ve provider'ın giriş durumunu doğrulama akışı sırada. | Her yerel değişiklikten önce sağlayıcı, komut/kaynak, kurulum konumu ve etki gösterilip onay alınır. Gizli `sudo`, token kopyalama veya kabuk dosyasını sessizce değiştirme yoktur. |
| 5 · P0 | [ ] **Kaynak ve ölçüm sözleşmesi:** Her bağlantı ortak bir ölçüm şeması döndürsün: metrik türü/birimi, kullanılan/kalan/limit, dönem ve yenilenme, kaynak, okuma zamanı, güven düzeyi. | USD, kredi, karakter ve yüzde tek toplama eklenmez; tahmin, manuel ve sağlayıcıdan okunan değerler ayrılır. |
| 6 · P0 | [ ] **Eski kurulumları içe alma:** Mevcut `config.json`, CLI kurulumları ve MCP kayıtlarını tarayıp önerilen bağlantılara dönüştür. Önizleme, adlandırma, eşleme ve atlama seçeneği sun; uygulama dışındaki MCP/CLI kayıtlarını silme. | Antigravity ve diğer mevcut ayarlar ilk açılışta kaybolmaz; kullanıcı içe aktarılan kaydı düzenleyebilir ve kaynağını görebilir. |
| 7 · P0 | [~] **Overview bilgi mimarisi:** Yalnızca etkin bağlantıları göster; en yakın risk/yenilenme özetini üstte tut; aşağıda LLM planları, üretim/API kredileri ve abonelikleri ayrı gruplara koy. Her grup kendi ölçüsünü ve veri güvenini kullanır. | LLM kotaları ayrı; bağlı servis kartları birim türüne göre gruplanıyor. Bağlanmamış ElevenLabs/Higgsfield ve boş manuel kayıtlar genel bakışta görünmüyor. |
| 8 · P0 | [ ] **Takvim için kapsama kuralı:** Reset/yenilenme zamanı gerçek veya kullanıcı tarafından girilmişse takvim olayı üret. LLM planları, kredi yenilenmeleri ve abonelik yenilemeleri filtrelenebilir katmanlar olsun; geçmiş tüketim tonu yalnızca anlamlı olan ölçüye bağlı kalsın. | Olay üzerinde provider, hesap, ölçüm türü, kaynak/güven ve saat görünür; yenilenme verisi olmayan servis takvimde varmış gibi gösterilmez. |
| 9 · P0 | [ ] **Bağlantı sağlığı ve düzeltme akışları:** Entegrasyonlar sayfası her bağlantının son okumasını, veri yaşını, hatasını ve tekrar giriş/yenileme adımını göstersin. Bağlantı kaldırma, ölçümü silme ve agent araç erişimini kaldırma ayrı eylemler olsun. | API/CLI/MCP bağlantısı birbirini bozmaz; hata yalnızca o bağlantıyı etkiler ve kullanıcı güvenli kurtarma adımını görür. |

**Örnek: Antigravity adı.** Bugünkü kodda `antigravity[].name` yerel config'ten gelir ve kart/takvim adı olarak kullanılır; örnek config'te `work` ve `personal` kullanıcı tarafından yazılır, config yoksa otomatik ad `agy` olur. Bu ad sağlayıcı hesabından doğrulanmış kimlik değildir. Yeni modelde CLI'ın döndürdüğü hesap/workspace kimliği mevcutsa içeri alınır, kullanıcının görünen adı düzenlenebilir ve bu iki bilgi UI'da ayrılır.

**Overview ve takvim yaklaşımı:** Amaç tek pencereden yönetimdir, tek tip veri görünümü değildir. Takvim iyi bir “ne zaman reset/yenilenme var?” görünümüyse korunur; LLM plan kotaları varsayılan katman, zaman bilgisi olan kredi/abonelik resetleri seçilebilir katman olur. Sadece araç olarak kullanılan Suno/CapCut MCP'leri, kota veya yenilenme verisi yoksa takvime eklenmez. Ana sayfadaki servis kartı “bilinen provider”ı değil, etkin bağlantıyı temsil eder.

**Aşamalandırma:** Önce veri modeli, içe alma ve bağlantı kataloğu; ardından genel bakış/takvim gruplaması; sonra CLI kurulum ve bağlantı sihirbazı. Bundan sonra yeni provider eklemek katalog + adapter işi olur. Gerçek sağlayıcı verisi bulunmayan alanlar manuel giriş ve açık kaynak etiketiyle kalır.

## P0 — Kullandığım servisler ve krediler (yeni öncelik)

**Amaç:** QuotaBoard servis verisini önce yerel CLI’dan, gerektiğinde API’den alsın; aynı sağlayıcıların MCP bağlantılarını ajanlara Ayarlar’dan ekleyip yönetebilsin. Böylece bakiye/kullanım takibi ile ajanların üretim araçları ayrı, açık ve takip edilebilir çalışsın.

**Durum:** 🟨 İlk yerel entegrasyonlar eklendi · `[x]` tamamlandı, `[~]` kısmi/manuel, `[ ]` sırada. Her kutu ayrı ayrı tamamlanabilir.

| Sıra | Takip edilebilir iş | Kabul ölçütü | Efor |
|---:|---|---|:---:|
| 1 | [~] **İlk entegrasyon envanteri:** Settings’te provider durumu, son okuma ve Claude Code/Codex MCP kayıtları görünür. Yerleşik servis tanımları `provider-catalog.json` üzerinden gelir; mevcut kişisel kayıtlar kullanıcı ayarlarında korunur. | Hesap kimliği, görünen ad ve bağlantı yöntemi bağımsız düzenlenebilir; MCP ve manuel servis kartları Python/HTML listelerine dağılmaz. | M |
| 2 | [~] **Servis başına veri/işlem keşfi:** Resmî erişim yolları ve erişilemeyen veriler kayda alındı; yetenek matrisi ve desteklenen yönetim işlemleri ayrıca tamamlanacak. | API’nin sunmadığı veri tahmin edilmez; desteklenmeyen özellik açıkça “yok/manuel” işaretlenir. Gizli endpoint kullanılmaz. | S |
| 3 | [~] **TinyFish:** Yerel CLI ile wallet bakiyesi, fiyatlandırma ve son 30 günlük Search/Fetch adetleri okunuyor; MCP ajan bağlantısı mevcut/eklenebilir. | Bakiyenin ve kullanımın okuma zamanı görünür; satın alma/yenileme işlemi yapılmaz. | M |
| 4 | [~] **Astro ASO:** yerel uygulama MCP’si Claude Code ve Codex ajanlarına Ayarlar’dan eklenebiliyor; plan ve yenileme/maliyet bilgisi elle izleniyor. | MCP yalnızca ajanlara bağlanır; abonelik alanları manuel olarak işaretlenir. | M |
| 5 | [~] **Higgsfield:** Resmî CLI kişisel kredi bakiyesi/planı okur; Settings’ten CLI önceliği veya `read:usage` API seçilir, Claude Code ajanlarına resmi MCP eklenebilir. CLI oturumu için giriş ve faturalama çalışma alanı seçimi gerekir. | Bakiye veya kuruluşun son 30 günlük üretim kullanımı kaynak etiketiyle görünür; MCP üretimleri kredi harcadığını kullanıcıya bildirir. | M |
| 6 | [~] **ElevenLabs:** Resmî CLI `ELEVENLABS_API_KEY` ile çalışır; QuotaBoard anahtarı yerel CLI sürecine verip CLI-first okuma yapar. Doğrudan API seçeneği yedek olarak kalır. Hosted MCP Claude Code/Codex ajanlarına eklenebilir. | CLI/API kaynağı ve plan, karakter kullanımı/limiti, yenilenme zamanı görünür; anahtar yerel kullanıcı dosyasında saklanır. | M |
| 7 | [~] **Suno:** resmî hosted MCP Claude Code ve Codex ajanlarına Ayarlar’dan eklenebiliyor; kredi/limit ve yenilenme bilgisi elle izleniyor. | MCP kaydı ve oturum durumu takip edilir; MCP’nin ajan üretim araçları QuotaBoard kota verisiyle karıştırılmaz. | M |
| 8 | [~] **CapCut (ücretsiz kullanım):** kredi/limit elle izlenebiliyor; desteklenen yerel CLI/MCP bakiye yolu bulunamadı. | Ücretsiz kullanım dahil güncel bakiye manuel girilir ve kaynak türü görünür. | S/M |
| 9 | [~] **Diğer servisleri ekleme akışı:** Kullanıcı özel servisleri elle izleyebiliyor veya HTTPS/localhost JSON API'sini GET ile bağlayıp header kimlik doğrulaması ve JSON alan eşlemesi yapabiliyor. CLI'sı olan özel aracı da ayrı bağlantı olarak kaydedebiliyor. | API kimlik bilgisi kullanıcıya özel dosyada saklanır; özel servisler kaynak türüyle Overview'a geçer. Kaynağı olmayan özel CLI yalnızca kurulum/giriş durumu sağlar, kota verisi uydurmaz. | M |
| 10 | [ ] **Ortak kredi ve kullanım geçmişi:** abonelik limiti, API bakiyesi, üretim kredisi ve para cinsinden harcamayı ayrı kategorilerde göster; değişimleri yerel geçmişe kaydet. | Farklı birimler tek toplamda toplanmaz; günlük/haftalık geçmiş ve veri kaynağı görülebilir. | M |
| 11 | [ ] **Yönetim eylemleri ve güvenlik:** Yalnızca entegrasyonun açıkça desteklediği işlemleri (ör. bağlantıyı yenileme veya plan/bütçe ayarına gitme) ekle; satın alma, kredi yükleme, iptal veya üretim başlatma gibi maliyetli eylemler için ayrı onay iste. | QuotaBoard hiçbir harcama veya üretim eylemini sessizce çalıştırmaz; eylem sonucu yerel işlem geçmişinde görünür. | M |

**Sıralama notu:** Önce envanter ve resmi veri erişimi doğrulansın; sonra servis adaptörleri sırayla eklensin. QuotaBoard’un “kota” modelini her ürüne zorla uygulama: bazı servisler kredi, karakter, üretim adedi veya dönemsel bütçe kullanır.

### Yerel bağlantı durumu — 2 Aralık 2026

| Sağlayıcı | QuotaBoard'daki durum | Kalan adım |
|---|---|---|
| TinyFish | CLI cüzdanı ve son 30 günlük Search/Fetch ölçümleri bağlı; Claude Code MCP oturumu bağlı. Codex'te aynı resmî MCP adresi, istemcinin eklediği izleme parametreleriyle kayıtlı. | Codex'i yeniden başlatıp MCP'yi yükle. |
| ElevenLabs | Hosted MCP, Claude Code ve Codex ayarlarına eklendi. CLI'ın gerçek auth yolu OAuth değil, `ELEVENLABS_API_KEY`; QuotaBoard artık credential'ı yerel CLI sürecine aktarıyor. Denenen OAuth akışı desteklenmeyen `workspace_members_read` scope'unda reddedildi. Kayıtlı API key hem CLI hem doğrudan abonelik okumasında `invalid_api_key` / HTTP 401 dönüyor; henüz aktif değil. | Ayarlar > Sağlayıcı hesapları > ElevenLabs CLI bağlantı anahtarı'ndan geçerli key'i kaydet ve panoyu yenile. Bağlanınca kaynağın CLI olduğunu ve karakter kullanımını Overview'da doğrula. |
| Higgsfield | Resmî hosted MCP, Claude Code ve Codex ayarlarına eklendi. Yerel CLI şu anda bağlı; QuotaBoard kişisel CLI bakiyesini 3.010 kredi olarak okuyor. | Codex'i yeniden başlatıp MCP bağlantısını doğrula; istenirse çalışma alanını CLI'da seç (`higgsfield workspace list`, `higgsfield workspace set <id>`). |
| Suno | Resmî hosted MCP, Claude Code ve Codex ayarlarına eklendi; kredi ve yenilenme elle izlenebilir. | Claude Code'da `/mcp` ile, Codex'te uygulamayı yeniden başlatıp sağlayıcı OAuth'unu tamamla. |
| Astro ASO | MCP adresi `127.0.0.1:8089` Claude Code ve Codex'e kaydedildi; yerel sunucu kapalı olduğu için Claude bağlantı kontrolü `ECONNREFUSED` dönüyor. Abonelik elle izlenebilir. | Astro > Settings > MCP Server'dan sunucuyu etkinleştir; Codex'i yeniden başlatıp iki ajanda da bağlantıyı doğrula. |
| CapCut | Bağlantı/kredi bilgisi elle izlenebilir; ücretsiz kullanım da desteklenir. | — |

Bu tablo bir MCP kaydını doğrulanmış oturum gibi göstermez. “Kayıtlı” istemci ayar dosyasına yazıldığı, “bağlı” ise istemcinin gerçekten oturum açtığı anlamına gelir. CLI'ın kurulu olması tek başına servis verisinin okunduğunu kanıtlamaz: ElevenLabs için mevcut API key `invalid_api_key` / HTTP 401 ile reddediliyor. GUI başlatımlarında QuotaBoard kullanıcı login shell'inin ve standart yerel CLI dizinlerinin PATH'ini yükler; bununla Multica, agent ve fallback kaynakları canlıda tekrar doğrulandı.

## P0 — Temel rekabet ve günlük kullanım

| # | Öneri | Değer / rakip sinyali | Efor |
|---:|---|---|:---:|
| 1 | **Sağlayıcı kapsamını büyüt:** GitHub Copilot, Cursor, Gemini CLI, Kiro ve OpenCode kullanım/kota entegrasyonlarını ekle. Her sağlayıcıda hangi ölçümlerin gerçek, tahmini veya desteklenmiyor olduğunu belirt. | OpenUsage, Quota ve Agent Optics çoklu sağlayıcı genişliğini temel vaat yapıyor. Yeni kullanıcı için ilk karşılaştırma noktası bu. | L |
| 2 | **Provider adaptörlerini ortak sözleşmeye taşı:** Genel bağlantı/veri modeli hazır olduktan sonra her entegrasyonu ortak arayüzle ekle; provider'a özel kod sadece o provider'ın desteklediği veriyi okur. | Yeni provider eklemek ana sayfa ve takvim için yeni özel durum gerektirmez. | M |
| 3 | **Çoklu hesabı tüm provider'lara uygula:** Bağlantı temeli üzerinden aynı provider'ın hesaplarını göster, kullanıcıya adlandır, sabitle ve agent/runtime ile ilişkilendir. | Hesap adı gerçek kimlikten ayrıdır; Antigravity'ye özgü bir istisna olarak kalmaz. | M |
| 4 | **“Şimdi hangi hesabı/provider’ı kullanayım?” önerisi:** Kalan kota, reset zamanı, burn rate, agent uyumluluğu ve kullanıcının fallback zincirine göre en iyi hedefi sırala. Önerinin nedenini göster. | Agent Optics ve Quota hesap seçimini kolaylaştırıyor; QuotaBoard’un mevcut fallback ve tahmin özellikleri bunu daha bağlama duyarlı yapabilir. | M |
| 5 | **Gerçek kota okumasını genişlet:** Claude Code status-line entegrasyonuyla gerçek 5 saat/hafta yüzdelerini yakala; desteklenen her provider’da resmi CLI/API/yerel kaynaktan oku, tahmini değerleri ayrıca etiketle. | Kota doğruluğu ana güven unsuru. Quota Desk status-line yakalaması kullanıyor; resmi kaynaklar tahmin ihtiyacını azaltıyor. | M |
| 6 | **Sayfa kapalıyken çalışan hatırlatma servisi:** macOS’ta launchd, Linux’ta systemd user service, Windows’ta Task Scheduler kurulumu; hatırlatmalar tarayıcı sekmesinden bağımsız çalışsın. | Quota/OpenUsage tray ve daemon yaklaşımlarıyla daha sürekli görünürlük sağlıyor. Mevcut hatırlatmalar sunucu çalışırken etkin. | M |
| 7 | **Daha geniş platform kurulumu:** macOS dışı kurulum/launcher deneyimini iyileştir; Python standart kütüphane ve yalnızca yerel servis yaklaşımını koruyarak Windows ve Linux yönergeleri ekle. | Açık kaynak rakipler masaüstü, CLI ve farklı işletim sistemlerinde erişim avantajı sunuyor. | M |
| 8 | **Dışa aktarma:** filtrelenmiş kullanım, oturum, provider ve kota geçmişini CSV/JSON olarak dışarı ver. Gizli kimlik bilgileri dışa aktarıma hiçbir zaman girmesin. | OpenUsage ve Quota gibi araçlarda dışa aktarma bulunuyor; analiz ve taşınabilirlik için beklenen bir yetenek. | S |
| 9 | **Entegrasyon sağlık merkezi:** Her kaynağın son başarılı okuma zamanı, veri yaşı, hata nedeni, kurulum/yeniden giriş yönergesi ve “son veriyi kullan” durumunu tek ekranda göster. | Çok sağlayıcılı ürünlerde bozuk bağlantı ve eski veri güveni hızla zedeler. QuotaBoard’da kaynak durumu var; bunu tanı koyma ve düzeltme akışına dönüştür. | S |
| 10 | **Uyarı kanallarını ve eşiklerini genişlet:** kota eşiği, tahmini tükenme, provider hatası ve agent fallback olayları için ayrı eşikler; masaüstü bildirimi yanında webhook/ntfy/yerel entegrasyon seçeneği. | Rakipler düşük kota ve reset öncesi bildirimleri öne çıkarıyor. Mevcut hatırlatma altyapısı genişletilebilir. | M |
| 11 | **Özet görünümü / compact mode:** dar pencere, ikinci monitör ve küçük ekran için en yakın tükenme, en boş hesap ve kritik agent’ları gösteren kompakt görünüm ekle. | Quota farklı dashboard düzenleri, Agent Optics editör içi panel sunuyor. QuotaBoard masaüstünde sık bakılan bir araç olduğundan yoğun görünüm seçeneği değerli. | S |
| 12 | **Oturum ve proje kapsamını genişlet:** Codex ve OpenCode oturum kayıtlarını da yerel okuyup agent, model, proje ve oturum kırılımını sağlayıcılar arasında ortaklaştır. | OpenUsage/Quota Desk birçok yerel iz kaynağını birlikte okuyor. QuotaBoard’un Claude ve Multica eşleştirmesini diğer araçlara genişletir. | L |

## P1 — QuotaBoard’u farklılaştıran iş akışları

| # | Öneri | Değer / rakip sinyali | Efor |
|---:|---|---|:---:|
| 13 | **Maliyet türlerini ayır:** abonelik kotası, API faturası, list-price eşdeğer maliyet ve gerçek fatura verisini ayrı göster; toplamları karıştırma. | LangWatch ve Caprock ekip maliyetini PR/ekip düzeyinde açıklıyor. QuotaBoard önce bireysel kullanıcıya doğru ve anlaşılır maliyet semantiği sunmalı. | M |
| 14 | **Görev/issue başına verim:** bir issue veya iş kaydına bağlı token, tahmini maliyet, süre, model ve sonuç bilgisini raporla; maliyet/başarılı iş karşılaştırması sun. | Quota Desk çalışma kayıtları, Caprock ve LangWatch PR başı maliyet gösteriyor. QuotaBoard’un Multica issue bağlantısı bu alanda doğal avantaj. | M |
| 15 | **Fallback önerisini uçtan uca açıkla:** “neden bu fallback”, beklenen kalan kapasite, model/hesap farkı ve geri dönme koşulunu göster; dönüş ve zincir değişiklikleri geçmişte izlenebilsin. | QuotaBoard’da onaylı fallback işlemleri mevcut; daha anlaşılır karar gerekçesi güven ve kullanılabilirlik yaratır. | S |
| 16 | **Fallback zinciri için uygunluk denetimi:** agent’in runtime’ı, model adı, düşünme seviyesi, hesap erişimi ve limit açıklığını kontrol et; kullanılamayan hedefleri önceden işaretle. | Rakipler hesap/provider seçimini kolaylaştırıyor; QuotaBoard’un agent zincirleriyle birleşince operasyonel hata riskini azaltır. | M |
| 17 | **Kişisel bütçe ve kullanım hedefleri:** günlük/haftalık harcama veya token hedefi, provider/agent bazında eşik ve ay sonu projeksiyonu ekle. | LangWatch ekip bütçeleri sunuyor; bireysel yerel sürümde kullanıcının harcama ve kapasite hedefleri doğal bir karşılık. | M |
| 18 | **Tüketim tahminine güven aralığı:** tahmini tükenme zamanını son gözlem sayısı, veri tazeliği ve değişken burn rate ile birlikte güven düzeyi olarak sun; yetersiz veride tahmin verme. | OpenUsage ve Agent Tank burn-rate görünümü sunuyor. QuotaBoard’un tahminlerini daha şeffaf ve karar verilebilir hale getirir. | M |
| 19 | **Kullanıcı tanımlı kurallar:** model/agent/provider eşikleri, istisnalar ve özel öneriler için basit yapılandırma arayüzü; kuralın neden tetiklendiğini göster. | QuotaBoard’un açık ve kurallı öneri yaklaşımını kişiselleştirir; kara kutu AI tavsiyesine ihtiyaç duymaz. | M |
| 20 | **CLI ve script çıktıları:** `status`, `report`, `providers`, `sessions` gibi komutlar ve makinece okunabilir JSON çıktısı; cron ve kişisel araçlarla kullanım. | OpenUsage headless rapor ve Agent Tank yerel API/JSON moduyla GUI dışı kullanımı destekliyor. | M |
| 21 | **Yerel API ve olay akışı:** token korumalı read-only endpoint’ler; kota değişimi, yaklaşan limit ve fallback olayı için yerel webhook/event kaydı. | Agent Tank yerel API’yi bir ürün özelliği yapıyor; QuotaBoard’un onaylı işlemlerini kişisel otomasyonlarla birleştirir. | M |
| 22 | **Hesap/provider karşılaştırma ve geçmiş:** son 24 saat, 7 ve 30 günde kullanım, reset, tükenme tahmini ve sağlayıcılar arası değişimi karşılaştır. | OpenUsage analytics/compare, Quota geçmiş grafikleri sunuyor. QuotaBoard’daki yerel kota geçmişini daha yararlı hale getirir. | M |
| 23 | **Agent oturumu güvenliği ve işlem günlüğü:** model değiştirme, fallback, iptal ve konfigürasyon güncellemeleri için zaman damgalı yerel audit log; geri alınabilir değişiklik ve hata kaydı. | QuotaBoard zaten onay istiyor. İşlem geçmişi, birden çok agent yönetiminde güveni artırır. | S |
| 24 | **Durum çubuğu entegrasyonu:** Claude Code status line veya terminal/tmux için seçilen hesabın kalan kotası ve reset zamanını kısa biçimde göster. | OpenUsage tmux/Claude statusline, Quota VS Code paneliyle kotayı çalışırken görünür kılıyor. | M |

## P2 — Dağıtım ve ileri ölçek

| # | Öneri | Değer / rakip sinyali | Efor |
|---:|---|---|:---:|
| 25 | **Menü çubuğu / masaüstü kabuğu:** tarayıcıyı açmadan kritik kota, bildirim ve hızlı görünüm sunan hafif istemci. Önce mevcut yerel servise bağlansın. | Quota masaüstü/tepsi uygulaması; Agent Optics editör içi deneyim sunuyor. Web panosunun yanında daha hızlı erişim sağlar. | L |
| 26 | **Çok makine görünümü (isteğe bağlı):** geliştirici makinelerinden sadece özet kullanım verisini kullanıcının kendi sunucusuna gönder; sunucu, oturum içeriği ve kimlik bilgisi toplamasın. | Caprock ekip panosu için makine verilerini özel ağdaki sunucuda topluyor. Bu, bireysel araçtan küçük ekibe geçiş kapısı olabilir. | L |
| 27 | **Takım paylaşımı ve rol bazlı görünüm:** proje/ekip toplamı, paylaşım izni ve yerel gizlilik ayarları; kişisel oturum içeriği varsayılan olarak paylaşılmasın. | LangWatch ekip, maliyet merkezi ve rol tabanlı görünüm sunuyor. Ancak bu, tek kullanıcı ürününden ayrı ve bilinçli bir ürün aşaması olmalı. | L |
| 28 | **Provider entegrasyonları için katkı kiti:** entegrasyon şablonu, sahte fixture’lar, veri kaynağı yönergesi ve doğrulama komutu yayımla; topluluk provider desteği ekleyebilsin. | Açık kaynak rakiplerin provider genişliği katkılarla hızlanıyor. Adaptör mimarisi oturduktan sonra topluluk katkı maliyetini azaltır. | M |

## Önerilen uygulama sırası

1. **Temel:** P0 bağlantı sözleşmesi, çoklu hesap kimliği ve mevcut ayarları içe aktarma. Önce `Account 1` gibi adların kökenini ve kullanıcıya etkisini çöz.
2. **Günlük UX:** yalnızca bağlanmış/etkin kaynakları göster; genel bakışta LLM kotaları, üretim/API kredileri ve abonelikleri ayır; takvimi ölçü türü ve reset kaynağına göre filtrele.
3. **Bağlama ve sağlık:** provider kataloğu, CLI kurulum/oturum durumları, API/OAuth ve MCP yeteneklerini ayrı bağlama akışları olarak tamamla. Her bağlantı için hata ve kurtarma adımı ekle.
4. **Provider kapsamı:** GitHub Copilot, Cursor, Gemini CLI, Kiro ve OpenCode gibi kaynakları ortak adapter sözleşmesi hazır olduktan sonra, doğrulanmış veri erişimine göre sırala.
5. **Sonraki değer:** arka plan bildirimleri, uyarılar, dışa aktarma, oturum analizi, maliyet/görev raporları ve ancak ihtiyaç doğrulanırsa takım/çok makine modu.

## Ürün ilkeleri ve başarı ölçütleri

- Yalnızca gerçek kota verisi ile tahmini maliyet/tüketimi ayrı göster; kaynağı ve son okuma zamanını her zaman görünür tut.
- Varsayılan kurulumda veri cihazda kalsın. Çok makine/team paylaşımı açıkça seçilmeli ve gönderilen veri önizlenebilmeli.
- Model değiştirme, fallback, iptal ve hesap değiştirme gibi eylemler açık onay, sonuç bildirimi ve işlem geçmişi taşımalı.
- Provider eklemek tek başına başarı değildir. Kullanıcı, “hangi kaynağım çalışmıyor?”, “ne zaman limitim dolacak?” ve “hangi agent’ı nereye taşımalıyım?” sorularına hızlı yanıt almalı.
- Takip edilecek ölçüler: kurulumdan ilk doğru kota görünümüne süre; başarılı provider okuma oranı; yanlış/eskimiş veri oranı; kota sürprizi nedeniyle kesilen agent işi; öneri sonrası başarılı fallback; haftalık geri dönüş.

## Rakiplerden alınan sinyaller

- [OpenUsage](https://openusage.sh/) — çok sağlayıcı, yerel geçmiş, terminal raporları, tmux ve statusline.
- [Quota Desk](https://github.com/isanchez-aguilar/quota-desk) — yerel oturum/kota birleştirme ve iş kaydı.
- [Agent Tank](https://agenttank.io/) — çoklu hesap, reset/pacing ve yerel API.
- [Quota](https://quota-ai.my/) — masaüstü, VS Code, CLI, tepsi bildirimleri ve hesap yönetimi.
- [Agent Optics](https://marketplace.visualstudio.com/items?itemName=next-move.agent-optics) — editör paneli, hesap seçimi, reset öncesi uyarı ve kullanım önerileri.
- [Caprock for Teams](https://caprock.dev/teams/) — çok makine, ekip ve PR başına maliyet görünümü.
- [LangWatch coding-agent spend](https://langwatch.ai/coding-agent-spend) — ekip/oturum/PR maliyeti, bütçe ve kurumsal dağıtım.
- [MyQuota](https://myquota.ai/) — geniş provider listesi, kota ve yerel geçmiş.
