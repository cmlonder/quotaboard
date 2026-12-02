# QuotaBoard ürün yol haritası

**Amaç:** QuotaBoard'u yalnızca kişisel kota panosu olmaktan çıkarıp, farklı AI coding araçlarını kullanan geliştiricilerin günlük tercih edeceği güçlü bir kullanım ve agent operasyon aracına dönüştürmek.

**Öncelik tanımı:** P0 = rekabet edebilmek için yakın dönem; P1 = ürünü belirgin biçimde güçlendiren devam işleri; P2 = kapsam ve dağıtım genişletme. Sıra, kullanıcıya değer, mevcut altyapıya yakınlık ve rekabet etkisi birlikte düşünülerek verildi. Efor tahmini görecelidir: S / M / L.

**Mevcut güçlü temel:** Yerel ve anahtarsız çalışma, Claude oturum harcaması, Codex/Antigravity/OpenRouter kotaları, Multica run-agent-issue eşleştirmesi, kota dolum tahminleri, kurallı öneriler, hatırlatmalar ve onaylı fallback/model işlemleri.

## P0 — Kullandığım servisler ve krediler (yeni öncelik)

**Amaç:** QuotaBoard servis verisini önce yerel CLI’dan, gerektiğinde API’den alsın; aynı sağlayıcıların MCP bağlantılarını ajanlara Ayarlar’dan ekleyip yönetebilsin. Böylece bakiye/kullanım takibi ile ajanların üretim araçları ayrı, açık ve takip edilebilir çalışsın.

**Durum:** 🟨 İlk yerel entegrasyonlar eklendi · `[x]` tamamlandı, `[~]` kısmi/manuel, `[ ]` sırada. Her kutu ayrı ayrı tamamlanabilir.

| Sıra | Takip edilebilir iş | Kabul ölçütü | Efor |
|---:|---|---|:---:|
| 1 | [~] **Entegrasyon envanteri ve bağlantı durumu:** Settings’te servisleri, bağlantı sağlığını ve son güncelleme zamanını göster; Claude Code ve Codex ajan istemcilerinin MCP yapılandırmasını ayrı yönet. Hesap/workspace kimliği sonraki iyileştirme. | Bağlantı, veri kaynağı ve son okuma durumu görünür; Codex config’te mevcut kullanıcı kayıtları korunur. | M |
| 2 | [~] **Servis başına veri/işlem keşfi:** Resmî erişim yolları ve erişilemeyen veriler kayda alındı; yetenek matrisi ve desteklenen yönetim işlemleri ayrıca tamamlanacak. | API’nin sunmadığı veri tahmin edilmez; desteklenmeyen özellik açıkça “yok/manuel” işaretlenir. Gizli endpoint kullanılmaz. | S |
| 3 | [~] **TinyFish:** Yerel CLI ile wallet bakiyesi, fiyatlandırma ve son 30 günlük Search/Fetch adetleri okunuyor; MCP ajan bağlantısı mevcut/eklenebilir. | Bakiyenin ve kullanımın okuma zamanı görünür; satın alma/yenileme işlemi yapılmaz. | M |
| 4 | [~] **Astro ASO:** yerel uygulama MCP’si Claude Code ve Codex ajanlarına Ayarlar’dan eklenebiliyor; plan ve yenileme/maliyet bilgisi elle izleniyor. | MCP yalnızca ajanlara bağlanır; abonelik alanları manuel olarak işaretlenir. | M |
| 5 | [~] **Higgsfield:** Resmî CLI kişisel kredi bakiyesi/planı okur; Settings’ten CLI önceliği veya `read:usage` API seçilir, Claude Code ajanlarına resmi MCP eklenebilir. CLI oturumu için giriş ve faturalama çalışma alanı seçimi gerekir. | Bakiye veya kuruluşun son 30 günlük üretim kullanımı kaynak etiketiyle görünür; MCP üretimleri kredi harcadığını kullanıcıya bildirir. | M |
| 6 | [~] **ElevenLabs:** Resmî CLI Keychain/OAuth oturumu önceliklidir, ayardan CLI/API seçilebilir; salt okunur API yedek kaynaktır. Hosted MCP Claude Code/Codex ajanlarına eklenebilir. | CLI/API kaynağı ve plan, karakter kullanımı/limiti, yenilenme zamanı görünür; anahtar yerel kullanıcı dosyasında saklanır. | M |
| 7 | [~] **Suno:** resmî hosted MCP Claude Code ve Codex ajanlarına Ayarlar’dan eklenebiliyor; kredi/limit ve yenilenme bilgisi elle izleniyor. | MCP kaydı ve oturum durumu takip edilir; MCP’nin ajan üretim araçları QuotaBoard kota verisiyle karıştırılmaz. | M |
| 8 | [~] **CapCut (ücretsiz kullanım):** kredi/limit elle izlenebiliyor; desteklenen yerel CLI/MCP bakiye yolu bulunamadı. | Ücretsiz kullanım dahil güncel bakiye manuel girilir ve kaynak türü görünür. | S/M |
| 9 | [ ] **Diğer servisleri ekleme akışı:** Kullanıcı özel servis adı, hesap, dönemsel limit/kredi ve yenileme bilgisini manuel ekleyebilsin; yeni provider adaptörü sonradan bağlanabilsin. | Bilinmeyen veya henüz entegre edilmemiş servisler de envanterde takip edilebilir; kullanıcı bunları yanlışlıkla gerçek API verisi sanmaz. | M |
| 10 | [ ] **Ortak kredi ve kullanım geçmişi:** abonelik limiti, API bakiyesi, üretim kredisi ve para cinsinden harcamayı ayrı kategorilerde göster; değişimleri yerel geçmişe kaydet. | Farklı birimler tek toplamda toplanmaz; günlük/haftalık geçmiş ve veri kaynağı görülebilir. | M |
| 11 | [ ] **Yönetim eylemleri ve güvenlik:** Yalnızca entegrasyonun açıkça desteklediği işlemleri (ör. bağlantıyı yenileme veya plan/bütçe ayarına gitme) ekle; satın alma, kredi yükleme, iptal veya üretim başlatma gibi maliyetli eylemler için ayrı onay iste. | QuotaBoard hiçbir harcama veya üretim eylemini sessizce çalıştırmaz; eylem sonucu yerel işlem geçmişinde görünür. | M |

**Sıralama notu:** Önce envanter ve resmi veri erişimi doğrulansın; sonra servis adaptörleri sırayla eklensin. QuotaBoard’un “kota” modelini her ürüne zorla uygulama: bazı servisler kredi, karakter, üretim adedi veya dönemsel bütçe kullanır.

## P0 — Temel rekabet ve günlük kullanım

| # | Öneri | Değer / rakip sinyali | Efor |
|---:|---|---|:---:|
| 1 | **Sağlayıcı kapsamını büyüt:** GitHub Copilot, Cursor, Gemini CLI, Kiro ve OpenCode kullanım/kota entegrasyonlarını ekle. Her sağlayıcıda hangi ölçümlerin gerçek, tahmini veya desteklenmiyor olduğunu belirt. | OpenUsage, Quota ve Agent Optics çoklu sağlayıcı genişliğini temel vaat yapıyor. Yeni kullanıcı için ilk karşılaştırma noktası bu. | L |
| 2 | **Sağlayıcı adaptör sistemi kur:** Her entegrasyonu ortak bir provider arayüzü ve veri şemasıyla ekle; kota penceresi, reset, hesap, kullanım kaynağı ve güven düzeyi standart olsun. | Yeni provider ekleme maliyetini düşürür; rakiplerdeki hızlı entegrasyon genişlemesine yetişmeyi sağlar. | M |
| 3 | **Çoklu hesabı birinci sınıf özellik yap:** Aynı provider’ın hesaplarını ayrı ayrı göster, isimlendir, sabitle ve her agent/runtime ile ilişkilendir. | Quota, Agent Tank ve Agent Optics birden çok hesap görünümünü öne çıkarıyor. QuotaBoard’da Antigravity çoklu hesap var; bunu tüm sağlayıcılara genelle. | M |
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

1. **İlk rekabet sürümü:** #2 adaptör temeli, #3 çoklu hesap, #5 gerçek kota kaynağı ve #9 sağlık merkezi.
2. **Kullanım kapsamı:** #1 provider genişliği ve #12 yerel oturum analizi. Provider’ları kullanım değeri ve erişilebilir veri kaynağına göre sırayla ekle.
3. **Günlük vazgeçilmezlik:** #6 arka plan bildirimleri, #10 uyarılar, #11 kompakt görünüm, #8 dışa aktarma.
4. **Farklılaşma:** #4 en iyi hesap önerisi, #14 issue başına verim ve #15–16 fallback karar kalitesi.
5. **Genişleme:** #20–21 CLI/API, #24 statusline, ardından P2 masaüstü ve takım senaryoları.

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
