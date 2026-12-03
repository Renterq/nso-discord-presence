<div align="center">

<img src="assets/icon.png" width="96" alt="">

# NSO Discord Presence

**Nintendo Switch'te oynadığınız oyunu Discord profilinizde otomatik olarak gösterin.**

[![CI](https://github.com/Renterq/nso-discord-presence/actions/workflows/ci.yml/badge.svg)](https://github.com/Renterq/nso-discord-presence/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Renterq/nso-discord-presence)](https://github.com/Renterq/nso-discord-presence/releases/latest)
![Platform](https://img.shields.io/badge/platform-Windows-0078D6)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

</div>

---

NSO Discord Presence, Nintendo Switch Online arkadaş listenizdeki bir hesabın çevrimiçi durumunu izler. O hesap bir oyuna girdiğinde oyunun **adını**, **kapak görselini** ve **oynama süresini** Discord Rich Presence olarak paylaşır. Oyundan çıkınca paylaşım kendiliğinden kalkar.

Uygulama sistem tepsisinde sessizce çalışır ve Windows ile birlikte açılabilir.

## Özellikler

- 🎮 **Otomatik takip:** Arkadaş listenizden seçtiğiniz hesabın oyunu dakikada bir kontrol edilir.
- 🖼️ **Kapak görseli ve süre:** Oyunun resmi kapak görseli ve geçen süre Discord'da gösterilir. Varsa eShop bağlantısı da eklenir.
- ⚡ **Hızlı Oyun Seçici:** Nintendo bağlantısı olmadan, oyunu tepsiden tek tıkla elle seçebilirsiniz.
- 🪟 **Sistem tepsisi:** Konsol penceresi yoktur. Tüm ayarlar sağ tık menüsünden yapılır.
- 🚀 **Windows ile başlatma:** Tek tıkla açılıp kapatılır, yönetici izni gerekmez.
- 🔁 **Kendini toparlama:** Discord yeniden başlarsa, internet geç gelirse ya da oturum süresi dolarsa uygulama kendiliğinden yeniden bağlanır.
- 🔒 **Yerel veri:** Ayarlar yalnızca bilgisayarınızda (`%APPDATA%`) tutulur.

## Nasıl çalışır?

Nintendo Switch Online uygulamasının kullandığı API, kişisel hesabınızın kendi durumunu göstermez. Yalnızca arkadaşlarınızın durumunu gösterir. Bu yüzden uygulama, oyununu paylaşmak istediğiniz **ana hesabınızla arkadaş olan ikinci bir Nintendo hesabıyla** giriş yapar ve ana hesabın durumunu arkadaş listesinden okur.

```
Switch (ana hesap) ──▶ Nintendo sunucuları ──▶ ikinci hesabın arkadaş listesi ──▶ NSO Discord Presence ──▶ Discord
```

## Kurulum

### Hazır sürüm (önerilen)

1. [Releases](https://github.com/Renterq/nso-discord-presence/releases/latest) sayfasından `NSO-Discord-Presence.exe` dosyasını indirin.
2. Dosyayı kalıcı bir klasöre koyun (örneğin `C:\Programlar\NSO Discord Presence\`) ve çalıştırın.

Python kurulu olması gerekmez.

### Kaynak koddan

Python 3.10 veya üzeri gerekir.

```powershell
git clone https://github.com/Renterq/nso-discord-presence.git
cd nso-discord-presence
pip install -r requirements.txt
pythonw launcher.pyw
```

## İlk ayarlar

Tüm adımlar tepsi simgesine **sağ tıklayarak** açılan menüden yapılır.

### 1. Discord uygulaması
1. [Discord Developer Portal](https://discord.com/developers/applications) → **New Application** ile bir uygulama oluşturun. Uygulamaya verdiğiniz ad profilinizde "Oynuyor: …" satırında görünür. Örneğin `Nintendo Switch` adını kullanabilirsiniz.
2. **Application ID** değerini kopyalayın. İlk açılışta çıkan kutuya ya da **Ayarlar → Discord Application ID…** alanına yapıştırın.

### 2. nxapi-auth istemcisi
Nintendo girişi için gereken imza, topluluk tarafından işletilen [nxapi-znca-api](https://github.com/samuelthomas2774/nxapi-znca-api) servisiyle üretilir. Servisi kullanmak için ücretsiz bir istemci kaydı gerekir:

1. **Ayarlar → nxapi-auth Client ID…** seçeneğini tıklayın. Kayıt sayfası açılır.
2. Yeni bir istemci oluşturun.
3. Oluşan istemcinin sayfasında:
   - **Allowed grant types** bölümünde **Client credentials** ve **Refresh token** seçeneklerini işaretleyin ve **Save** butonuna basın.
   - **Scope → nxapi-znca-api** bölümünde **f-generation**, **Request encryption** ve **Response decryption** seçeneklerini işaretleyin ve **Save** butonuna basın.
4. **Client ID** değerini uygulamadaki kutuya yapıştırın.

### 3. Nintendo hesabı
1. **Ayarlar → Nintendo hesabına giriş yap…** seçeneğini tıklayın ve ana hesabınızla arkadaş olan **ikinci hesapla** giriş yapın.
2. **Bu kişiyi seç** (*Select this account*) butonuna **sağ tıklayın** ve **Bağlantı adresini kopyala** deyin.
3. Bağlantıyı uygulamadaki kutuya yapıştırın.

### 4. Takip
**Takip edilen hesap** menüsünden oyununu paylaşmak istediğiniz hesabı seçin.

> Ana hesabın çevrimiçi durumunun arkadaşlara açık olması gerekir. Switch'te: **User Settings → Friend Settings → Display Online Status To**.

## Hızlı Oyun Seçici

**Mod → Manuel** ile Nintendo bağlantısı kullanılmaz. **Hızlı Oyun Seçici** menüsünden bir oyuna tıklamanız yeterlidir:

- **Oyun ekle…** ile adı ve kapak görselinin adresini girerek yeni oyun ekleyebilirsiniz.
- **Seçili oyunun görselini değiştir…** ile mevcut bir oyunun görselini güncelleyebilirsiniz.

## Yapılandırma

Ayarlar `%APPDATA%\NSO-Discord-Presence\config.json` dosyasında tutulur. Menüden **Ayarlar → Gelişmiş → Yapılandırma dosyasını aç** ile açabilirsiniz.

| Alan | Varsayılan | Açıklama |
|---|---|---|
| `poll_interval` | `60` | Kontrol aralığı (saniye, en az 30) |
| `status_text` | `Nintendo Switch` | Discord'da oyun adının altındaki satır |
| `default_image` | — | Görseli olmayan oyunlar için görsel adresi |
| `local_games` | örnek liste | Hızlı Oyun Seçici listesi: `{"name": "...", "image": "https://..."}` |
| `f_provider` | `nxapi` | f-token sağlayıcısı |
| `f_api_url` | — | Sağlayıcı adresini geçersiz kılar (ör. kendi barındırdığınız sunucu) |
| `nso_app_version` | otomatik | Taklit edilen Nintendo Switch App sürümü |
| `coral_endpoints` | v4 | Coral API yolları |

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| Discord'da hiçbir şey görünmüyor | Discord masaüstü uygulamasının açık olduğundan emin olun. Discord'da **Ayarlar → Etkinlik Gizliliği** altında etkinlik paylaşımının açık olması da gerekir. |
| `invalid_scope` | nxapi-auth istemcisinde 2. adımdaki izinler işaretlenmemiş. |
| `Invalid X-znca-Client-Version` | Uygulamanın yeni bir sürümü gerekiyor. [Releases](https://github.com/Renterq/nso-discord-presence/releases) sayfasına bakın. |
| "Giriş servisi yoğun, … tekrar denenecek" | f-token servisi kısa sürede çok fazla istek aldı (HTTP 429). Uygulama 30 dakika bekleyip kendisi tekrar dener; bu arada uygulamayı yeniden başlatmanıza gerek yok. |
| Hesap listede görünüyor ama oyun görünmüyor | Ana hesabın çevrimiçi durum paylaşımını kontrol edin. |

Ayrıntılı kayıtlar için menüden **Ayarlar → Gelişmiş → Günlük kaydını aç** seçeneğini kullanın. Bağlantıyı terminalden sınamak için:

```powershell
python -m nso_presence --check
```

## Gizlilik ve güvenlik

- Nintendo oturum bilginiz (`session_token`) ve uygulamanın geçerli Coral oturumu (`coral_session`, en fazla 2 saat geçerli) yalnızca bilgisayarınızdaki yapılandırma dosyasında saklanır.
- Nintendo hesabınızın kısa ömürlü kimlik belirteci (`id_token`), Coral oturum anahtarı ve Coral API'ye gönderilen/alınan tüm veriler (arkadaş listesi dahil) üçüncü taraf bir servis olan [nxapi-znca-api](https://github.com/samuelthomas2774/nxapi-znca-api) üzerinden geçer: Nintendo Switch App bu verileri şifrelediği için imza üretimi ve şifreleme/şifre çözme bu servis tarafından yapılır. Bu nedenle uygulamada **ana hesabınızı değil, ikinci bir hesabı** kullanmanız önerilir.
- nxapi-znca-api, Nintendo hesabı başına saatte en fazla 10 giriş isteğine izin verir. Uygulama normal kullanımda bu sınırın çok altında kalır.
- Ayarlar ani kapanmaya (elektrik kesintisi) karşı korunur: her kayıt diske zorla yazılır ve `config.bak.json` adında bir yedek tutulur. Ana dosya bozulursa uygulama yedekten otomatik olarak geri yükler.
- Uygulama hiçbir analiz veya telemetri verisi toplamaz.

## Geliştirme

```powershell
pip install -r requirements-dev.txt
pytest
pyinstaller --noconsole --onefile --name NSO-Discord-Presence --icon assets/icon.ico launcher.pyw
```

Sürüm yayınlamak için `v*` biçiminde bir etiket gönderin, örneğin `git tag v1.0.1 && git push --tags`. GitHub Actions `.exe` dosyasını derleyip sürüme ekler.

## Teşekkürler

- [nxapi](https://github.com/samuelthomas2774/nxapi) ve [nxapi-znca-api](https://github.com/samuelthomas2774/nxapi-znca-api): Coral API protokolü ve f-token servisi
- [pypresence](https://github.com/qwertyquerty/pypresence), [pystray](https://github.com/moses-palmer/pystray)

## Yasal uyarı

Bu proje Nintendo ile bağlantılı değildir ve Nintendo tarafından desteklenmemektedir. Nintendo Switch, Nintendo'nun ticari markasıdır. Uygulama resmi olmayan bir API kullanır. Kullanımdan doğacak sorumluluk kullanıcıya aittir.

## Lisans

[MIT](LICENSE)
