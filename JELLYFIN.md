# Jellyfin w E2iPlayer

Host **Jellyfin** pozwala przeglądać i odtwarzać na dekoderze Enigma2 filmy, seriale i muzykę z własnego serwera [Jellyfin](https://jellyfin.org) w sieci domowej.

## Co potrafi

- Logowanie loginem i hasłem użytkownika Jellyfin **albo** kluczem API.
- Lista bibliotek użytkownika: Filmy, Seriale, Muzyka, Playlisty, foldery itd.
- Przeglądanie bibliotek: foldery, kolekcje, playlisty (w swojej kolejności), seriale → sezony → odcinki, albumy, wykonawcy. Długie listy i wyniki wyszukiwania mają stronicowanie.
- Opisy z okładkami (opis, rok, gatunki, ocena, czas trwania) w oknie informacji o materiale.
- Wyszukiwanie w całym serwerze: filmy, odcinki, wideo i muzyka, z historią wyszukiwań.
- Ulubione E2iPlayer. W ulubionych nie jest zapisywany token, a link do strumienia jest tworzony przy każdym odtworzeniu. Okładki i strumienie dla zewnętrznych odtwarzaczy używają nagłówka autoryzacji zamiast tokena w adresie. Wbudowane odtwarzacze Mini/Standard nie przyjmują nagłówków, więc ich jednorazowy adres odtwarzania zawiera token.
- Odtwarzanie bezpośrednie (direct play) oryginalnego pliku. Serwer nie transkoduje, więc nie obciąża procesora.

Działa z Jellyfin 10.8 i nowszym, łącznie z 12.x.

## Ograniczenia

- Brak transkodowania: dekoder musi obsłużyć format pliku. MKV, MP4 i TS z H.264, H.265 i AAC/AC3 zwykle działają.
- Napisy wbudowane w plik (np. w MKV) działają, jeśli obsługuje je odtwarzacz dekodera. Napisy zewnętrzne z Jellyfin (osobne pliki .srt) nie są jeszcze pobierane.
- Postęp oglądania („obejrzane”, „kontynuuj”) nie jest wysyłany do Jellyfin.
- Komunikaty błędów są po angielsku.

## Instalacja na dekoderze

Wymagany jest zainstalowany E2iPlayer (gałąź `python3` z oe-mirrors), np.:

```sh
wget -q "https://raw.githubusercontent.com/oe-mirrors/e2iplayer/refs/heads/python3/e2iplayer_install.sh" -O - | /bin/sh
```

### Sposób 1: paczka `jellyfin_e2iplayer.tar.gz`

1. Skopiuj paczkę przez FTP lub WinSCP do `/tmp/` na dekoderze.
2. Po SSH/Telnet uruchom:

```sh
tar -xzf /tmp/jellyfin_e2iplayer.tar.gz -C /usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/
rm /tmp/jellyfin_e2iplayer.tar.gz
killall -9 enigma2
```

### Sposób 2: pojedyncze pliki z tego repo

| Plik w repo | Miejsce na dekoderze |
|---|---|
| `IPTVPlayer/hosts/hostjellyfin.py` | `/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/hosts/` |
| `IPTVPlayer/hosts/hostgroups.txt` | `/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/hosts/` |
| `IPTVPlayer/icons/PlayerSelector/jellyfin100.png`, `jellyfin120.png`, `jellyfin135.png` | `/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/icons/PlayerSelector/` |
| `IPTVPlayer/icons/logos/jellyfinlogo.png` | `/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/icons/logos/` |
| `IPTVPlayer/libs/pCommon.py` | `/usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/libs/` (zabezpiecza przekierowania przed wyciekiem tokena) |

Następnie zrestartuj GUI: Menu → Wyłącz → Restart GUI albo `killall -9 enigma2`.

Sprawdzenie, czy host jest na miejscu:

```sh
ls -l /usr/lib/enigma2/python/Plugins/Extensions/IPTVPlayer/hosts/hostjellyfin.py
```

**Uwaga:** instalator i aktualizacja E2iPlayer z oe-mirrors kasują cały folder `IPTVPlayer` i wgrywają go od nowa, więc host Jellyfin też znika. Po każdej aktualizacji wgraj paczkę ponownie (sposób 1 lub 2). Ustawienia hosta (adres, login, hasło) są zapisane w `/etc/enigma2/settings` i zostają.

## Gdzie go szukać

W E2iPlayer host **Jellyfin** jest w grupie **Polskie** i w grupie **IPTV Portals**. Bez grup znajdziesz go na liście wszystkich hostów.

## Konfiguracja

Zaznacz host **Jellyfin** i otwórz jego ustawienia: niebieski przycisk albo Konfiguracja → Konfiguracja hosta.

| Pole | Co wpisać |
|---|---|
| **Server** | Adres serwera, np. `http://192.168.1.10:8096`. Może to być też adres skopiowany z przeglądarki (`http://192.168.1.10:8096/web/#/home`) albo sam IP (`192.168.1.10`), wtedy host dopisze port 8096. Działa też https i reverse proxy (`https://jellyfin.mojadomena.pl`). |
| **User name** | **Login** użytkownika Jellyfin, czyli nazwa, którą wpisujesz przy logowaniu na stronie Jellyfin. |
| **Password** | Hasło użytkownika. Jeśli użytkownik nie ma hasła, zostaw puste. |
| **API key** | Opcjonalnie, zamiast hasła. Klucz utworzysz w Jellyfin: Panel administracyjny → Klucze API → `+`. Z kluczem pole loginu może zostać puste (wtedy użyty jest pierwszy administrator) albo zawierać login użytkownika, którego biblioteki mają się pokazać. |
| **Allow unencrypted HTTP** | Włącz tylko dla serwera w zaufanej sieci domowej. Jellyfin zwykle działa lokalnie po HTTP, ale login, hasło i klucz API nie są wtedy szyfrowane. Jeśli masz HTTPS/reverse proxy, wpisz adres `https://...` i zostaw tę opcję wyłączoną. |

Adres IP serwera znajdziesz w Jellyfin: Panel administracyjny → Pulpit, sekcja „Adresy lokalne”.

## Rozwiązywanie problemów

Jeśli logowanie się nie powiedzie, zamiast listy bibliotek pojawi się jedna pozycja z opisem błędu:

| Komunikat | Przyczyna i rozwiązanie |
|---|---|
| `Enter the address of your Jellyfin server...` | Pole Server jest puste. |
| `Enter the user name...` | Pole User name jest puste (i nie ma klucza API). |
| `The Jellyfin address uses unencrypted HTTP...` | Używasz adresu HTTP. Włącz `Allow unencrypted HTTP` tylko w zaufanej sieci domowej albo skonfiguruj HTTPS w Jellyfin/reverse proxy. |
| `No answer from the Jellyfin server at ...` | Zły IP lub port, serwer wyłączony albo dekoder i serwer są w innych sieciach. Sprawdź adres w przeglądarce na komputerze. |
| `The address ... does not lead to a Jellyfin server (HTTP ...)` | Pod tym adresem działa coś innego niż Jellyfin. Popraw adres lub port. |
| `wrong user name or password` | Zły login lub hasło. Wpisz login, a nie nazwę wyświetlaną. |
| `the API key is not valid` | Klucz został usunięty lub wpisany z błędem. |
| `there is no user "..." on the server` | Przy kluczu API w polu loginu jest nazwa, której nie ma na serwerze. |
| `the user has no libraries or no access to them` | Użytkownik nie ma dostępu do bibliotek: Panel → Użytkownicy → Dostęp. |
| `redirects to another address` | Serwer przekierowuje pod inny adres. Ze względów bezpieczeństwa host nie wysyła tam loginu automatycznie — wpisz końcowy adres HTTPS w ustawieniach. |

Film się nie odtwarza, choć lista działa: dekoder najpewniej nie obsługuje formatu pliku. Sprawdź kodek w Jellyfin (Informacje o pliku) i spróbuj innego odtwarzacza w ustawieniach E2iPlayer (exteplayer3 lub gstplayer).

## Szczegóły techniczne

- Logowanie: `POST /Users/AuthenticateByName` z nagłówkiem `Authorization: MediaBrowser ...`. Dla starszych serwerów jest dodatkowa próba z `X-Emby-Authorization`.
- Przed logowaniem host sprawdza `/System/Info/Public`, żeby odróżnić brak serwera od złego hasła. Przekierowanie http → https jest akceptowane tylko na tym samym hoście.
- Biblioteki: `/Users/<id>/Views`. Zawartość: `/Users/<id>/Items?ParentId=...` ze stronicowaniem. Playlisty: `/Playlists/<id>/Items`, bez sortowania, więc zachowują swoją kolejność.
- Strumień: `/Videos/<id>/stream?static=true` (muzyka: `/Audio/...`) z autoryzacją w nagłówku `Authorization`, jeśli wybrany odtwarzacz ją obsługuje. Mini/Standard potrzebują parametru `ApiKey`, bo przekazują do Enigma2 sam adres bez nagłówków. Token nie jest doklejany do adresu okładki ani zapisywanego ulubionego.
- Kod hosta: [`IPTVPlayer/hosts/hostjellyfin.py`](IPTVPlayer/hosts/hostjellyfin.py).
