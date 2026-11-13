# deep4c BOT

Türkçe, asenkron Python Telegram grup yönetim ve moderasyon botu. python-telegram-bot 22.x, SQLite ve Telegram Bot API kullanır; ücretli API gerekmez. Her grup ayarları sohbet ID'sine göre bağımsız saklanır.

## Özellikler

- Moderasyon: `/ban`, `/unban`, `/kick`, `/mute`, `/unmute`, `/warn`, `/unwarn`, `/warns`, `/purge`, `/pin`, `/unpin`, `/admin`.
- Ayarlar: `/guard`, `/filterword`, `/setwelcome`, `/setrules`, `/setwarnlimit`.
- Genel: `/start`, `/help`, `/id`, `/info`, `/rules`, `/kurallar`, `/ping`, `/istatistik`.
- XP ve seviye: her uygun grup mesajına 5–15 XP; kullanıcı/grup başına 60 saniye bekleme; kalıcı toplam XP, seviye kilometre taşları ve grup içi ilk 10 sıralaması.
- Hoş geldin mesajı, bot hesaplarını engelleme, yeni üyeler için düğmeli doğrulama.
- Bağlantı, kelime/tekrar spamı ve flood koruması; SQLite kalıcılığı ve dönen günlük dosyası.

**İçerik filtresi notu:** `/guard media_filter on` fotoğraf, video ve animasyonların tümünü siler. Bu bir yetişkin içerik tespit sistemi değildir; medya sınıflandırması yapmaz. Gerçek +18 tespiti için harici içerik sınıflandırma servisi gerekir; burada ücretli servis kullanılmaz. Koruma özellikleri istenmeyen otomatik müdahaleyi önlemek için başlangıçta kapalıdır.

## Windows 11 kurulumu

1. Python 3.11+ kurun: [python.org/downloads/windows](https://www.python.org/downloads/windows/). Kurulumda **Add Python to PATH** seçeneğini işaretleyin.
2. Depoyu klonlayın/indirin ve PowerShell'de proje klasörünü açın.
3. Sanal ortam oluşturup etkinleştirin:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   Betik çalıştırma engeli varsa PowerShell'de `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` komutunu çalıştırıp onaylayın.

4. Paketleri kurun:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

5. Telegram `@BotFather` ile `/newbot` gönderip bot oluşturun. Token gizlidir; paylaşmayın. Grup mesajlarını izlemek için BotFather'da `/setprivacy` → bot → **Disable** yapın. Botu gruba ekleyip yönetici yapın.
6. `.env.example` dosyasını `.env` olarak kopyalayın; `.env` içindeki `BOT_TOKEN` değerini kendi token'ınızla değiştirin. Gerçek `.env` Git'e eklenmez.
7. Çalıştırın:

   ```powershell
   python -m deep4c_bot
   ```

   Durdurmak için `Ctrl+C`. SQLite verisi `data/deep4c.sqlite3`, günlük `deep4c-bot.log` içindedir; kalıcılık için bu dosyaları silmeyin.

## Komut kullanımı ve ayarlar

- Hedef kullanıcıya yanıt verin ya da sayısal Telegram ID'sini yazın (ör. `/ban 123456789`). Telegram Bot API, botun tanımadığı kullanıcı adını ID'ye çeviremez.
- Yanıtlayarak `/mute 30m spam`; ID ile `/mute 123456789 2h tekrar`. Birimler: `m` dakika, `h` saat, `d` gün; varsayılan 1 saattir.
- Yönetici koruma ayarı: `/guard links on|off`, `/guard flood on|off`, `/guard spam on|off`, `/guard media_filter on|off`, `/guard block_bots on|off`, `/guard verification on|off`.
- Yasaklı kelime: `/filterword add kelime`, `/filterword remove kelime`, `/filterword list`; kelime filtresini çalıştırmak için `/guard spam on` açın. Spam koruması yasaklı kelimeleri ve aynı mesajın tekrarını kontrol eder.
- `/setwelcome Merhaba {name}!` özel karşılama metni ayarlar. `/setrules Grup kuralları` ve `/setwarnlimit 3` ile kuralları/uyarı sınırını belirleyin.
- Flood eşiği kaynakta sabittir: 8 saniyede 6 mesaj. Yönetici mesajları filtrelerden muaftır.

## XP ve seviye sistemi

- `/profil`: kendi XP, seviye ve sonraki seviyeye kalan XP bilgisini gösterir.
- `/profil @kullanıcı`: bu grupta daha önce XP kaydı oluşmuş kullanıcıyı gösterir. Bir kullanıcının profili için kendi mesajına yanıt vererek de `/profil` kullanabilirsiniz.
- `/top`: yalnızca komutun kullanıldığı grubun ilk 10 XP sıralamasını gösterir.
- Her uygun, komut olmayan grup mesajı 5–15 rastgele XP kazandırır. Aynı kullanıcı aynı grupta 60 saniye içinde yeniden XP alamaz. Botlar, komutlar, boş mesajlar ve Telegram servis mesajları puan kazanmaz.
- Seviye eşikleri kümülatiftir: 2. seviye 100 XP, 3. seviye 300 XP, 4. seviye 600 XP. Toplam XP hiçbir seviyede sıfırlanmaz.
- 5, 10, 20, 30 ve 50. seviyelerde bir defalık tebrik mesajı gönderilir; otomatik yönetici yetkisi verilmez.
- XP kayıtları grup ve kullanıcı ID'sine göre ayrı tutulur. SQLite verisi bot yeniden başlatıldığında korunur.

## Telegram izinleri ve sınırlar

Botu yönetici yapın. Özelliğe bağlı olarak **Mesajları sil**, **Kullanıcıları yasakla**, **Üyeleri kısıtla** ve **Mesajları sabitle** izinlerini verin. Telegram izinleri eksikse eylem gerçekleşmez ve hata günlüğe kaydedilir. Telegram eski mesajların silinmesini (genellikle 48 saatten eski) kısıtlar. Doğrulama açıldığında üye 60 saniye susturulur; yalnızca kendisi düğmeye basınca açılır, süre dolarsa gruptan çıkarılır. Bu özellikler için botun kısıtlama/yasaklama yetkisi gerekir.

## Testler

```powershell
python -m unittest discover -s tests -v
```

Testler süre ayrıştırmayı, bağlantı algılamayı, SQLite ayar/uyarı/istatistik işlemlerini ve XP/level eşiklerini, cooldown'u, grup izolasyonunu, kullanıcı adı aramasını, sıralamayı, kalıcılığı ve kilometre taşlarını kapsar. Gerçek Telegram işlemlerini ayrı bir test grubunda deneyin:

1. `/start`, `/help`, `/ping`, `/id`, `/info` yanıtlarını kontrol edin.
2. Yönetici olmayan hesapla `/ban` deneyin; reddedilmesini doğrulayın. Yönetici olarak hedefe yanıtla `/warn sebep` verip `/warns` ve `/unwarn` deneyin.
3. Test kullanıcısına yanıtla `/mute 2m`, sonra `/unmute` uygulayın.
4. `/setrules Kurallar` ve `/setwelcome Hoş geldin {name}` ayarlayıp yeni üyeyle kontrol edin.
5. `/guard links on`, `/guard spam on`, `/filterword add testkelime` ve `/guard flood on` ile test mesajlarını deneyin; sonra korumaları kapatın.
6. `/guard verification on` açıp başka bir hesapla katılın: düğmeye zamanında basınca doğrulanmalı; basmazsa 60 saniye sonra çıkarılmalıdır.
7. Botu yeniden başlatıp kurallar, uyarılar ve istatistiklerin korunduğunu doğrulayın.

## Güvenlik

Gerçek token yalnızca yerel `.env` dosyasındadır; `.env.example` örnek değer içerir ve `.gitignore` `.env` dosyasını dışlar. Token sızarsa BotFather'dan yenileyin. Önce ayrı bir test grubunda doğrulayın, SQLite dosyasını yedekleyin. Bot çalışırken yalnızca güvendiğiniz yöneticilere yönetim izni verin.
