# DEEP4C Bot — Windows 11 kurulumu ve 2.0 özellikleri

Python 3.11+ ve python-telegram-bot 22.x ile çalışır. Mevcut komut tabanlı moderasyon özellikleri korunmuştur.

## Windows 11 kurulumu

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
python -m deep4c_bot
```

`.env` içindeki `BOT_TOKEN` değerini BotFather token'ınızla ve `OWNER_ID` değerini bot sahibinin sayısal Telegram ID'siyle değiştirin. Gerçek `.env` ve SQLite dosyaları `.gitignore` tarafından dışlanır. Botu grupta yönetici yapın; içerik denetimi için mesaj silme ve kullanıcı yasaklama haklarını tanıyın.

## 2.0 özellikleri

- Grup içinde `/panel` ile Türkçe inline yönetici paneli; callbacks her işlemde yönetici yetkisini doğrular.
- `/ownerpanel` yalnızca `OWNER_ID` sahibi tarafından özel mesajdan kullanılabilir.
- Varsayılan tam-mesaj eşleşmeleri: `sa`, `selam`, `merhaba`, `günaydın`. Eşleşme metnin içinde geçen alt dizelere göre yapılmaz.
- Panelde tetikleyici ekleme/düzenleme: `kelime => cevap`; silme ve grup bazında açıp kapatma.
- +18 tespiti ancak aşağıda açıklanan harici sınıflandırıcı yapılandırılmış ve yeterince emin sonuç döndürmüşse işlem yapar. Sınıflandırıcı bulunmadığında koruma panelde kapalı olarak belirtilir, otomatik ban yapılmaz.

## NSFW sağlayıcı entegrasyonu

Uygulama belirli bir ücretli analiz servisine bağlı değildir. `MODERATION_API_URL` ve `MODERATION_API_KEY` birlikte tanımlandığında, configured JSON sınıflandırıcı arayüzü kullanılır. Sağlayıcı, Bearer başlığıyla yapılan POST isteğinde `content_type` ve `media_base64` alanlarını almalı; `{ "is_nsfw": true, "confidence": 0.99 }` biçiminde cevap vermelidir. API sağlayıcısını kendiniz seçin, medya paylaşım/gizlilik şartlarını değerlendirin ve bu sözleşmeye uygun servis/ara katman sağlayın. API hatası veya belirsiz cevapta kullanıcı banlanmaz.

Güvenilir NSFW sınıflandırması `confidence >= 0.90` ise mesaj silinir, gönderen tam 3600 saniye yasaklanır ve SQLite denetim kaydı eklenir. Yönetici ve izinli kullanıcılar muaf tutulur. Büyük dosyalar (20 MiB üzeri) ile analiz edilemeyen içerikler için yaptırım uygulanmaz. Panelde izinli kullanıcı listesi/düzenleme henüz kullanılabilir değildir.

## Testler

```powershell
python -m unittest discover -s tests -v
```

Gerçek Telegram izinlerini, admin callback akışlarını ve sağlayıcı entegrasyonunu ayrı bir test grubunda kontrol edin. Yerel birim testleri Telegram'a gerçek ban/silme çağrısı yapmaz.
