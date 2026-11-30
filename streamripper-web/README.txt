# Streamripper Web pro Raspberry Pi

Lehké webové ovládání Streamripperu. Výchozí port je TCP 8099.

## Co aplikace umí
- upravit URL streamu, cílový adresář, název MP3 a User-Agent;
- spustit a zastavit Streamripper ručně;
- naplánovat jedno nahrávání s datem a časem začátku a konce;
- zobrazit stav a poslední výpis Streamripperu;
- uložit nastavení do `config.json`.

Plán je v paměti procesu. Po restartu aplikace/Raspberry se neobnoví. Raspberry a služba musí být v době nahrávání zapnuté. Web nemá přihlašování: používejte jej pouze v důvěryhodné lokální síti, nevystavujte jej přímo do internetu.

## Instalace (Raspberry Pi OS)

Doporučený postup používá uživatele `pi`. Pokud máš jiného uživatele, nahraď `pi` jeho jménem v příkazech i v souboru služby.

1. Instalace Streamripperu a Python nástrojů:

```bash
sudo apt update
sudo apt install streamripper python3-venv
```

Ověření:
```bash
streamripper --version
command -v streamripper
```

2. Vytvoření adresáře aplikace a instalace:

```bash
sudo mkdir -p /opt/streamripper-web
sudo chown pi:pi /opt/streamripper-web
```

Zkopíruj `app.py` do `/opt/streamripper-web/app.py`, potom:

```bash
cd /opt/streamripper-web
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install flask waitress
```

3. Ověření cílového adresáře pro nahrávky:

```bash
mkdir -p /home/pi/Music/Radio
sudo chown -R pi:pi /home/pi/Music/Radio
sudo -u pi sh -c 'touch /home/pi/Music/Radio/.write-test && rm /home/pi/Music/Radio/.write-test'
```

Pokud používáš jiný disk nebo USB úložiště, nejprve jej připoj a zjisti jeho cestu pomocí `findmnt` nebo `lsblk -f`. Použij stabilní přípojný bod, nikoli náhodnou cestu pod `/media/...`, která se může po připojení změnit.

4. Ruční test:

```bash
cd /opt/streamripper-web
./venv/bin/python app.py
```

V prohlížeči otevři `http://IP_RASPBERRY:8088`. IP zjistíš příkazem:

```bash
hostname -I
```

Testovací server ukonči Ctrl+C.

5. Instalace systemd služby:

Zkopíruj `streamripper-web.service` do `/etc/systemd/system/`. Předtím zkontroluj řádky `User=pi` a `Group=pi` a případně je změň na svého uživatele a skupinu.

```bash
sudo cp streamripper-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now streamripper-web
sudo systemctl status streamripper-web
```

Log služby:

```bash
sudo journalctl -u streamripper-web -f
```

Zastavení / spuštění / restart:

```bash
sudo systemctl stop streamripper-web
sudo systemctl start streamripper-web
sudo systemctl restart streamripper-web
```

## Nastavení v prohlížeči

- URL streamu: vlož přesnou adresu z playlistu MPD.
- Cílový adresář: například `/home/pi/Music/Radio`.
- Název souboru: například `carol.mp3` (zadává se pouze název, nikoli cesta).
- User-Agent: výchozí hodnota odpovídá příkladu z příkazové řádky.

Klikni na **Uložit nastavení**. Aplikace adresář vytvoří, pokud neexistuje a má k tomu oprávnění. Poté lze nahrávání spustit nebo naplánovat.

## Port a síť

Výchozí port je 8088. Změna se provádí v systemd souboru proměnnou:

```ini
Environment=STREAMRIPPER_PORT=8090
```

Po změně:
```bash
sudo systemctl daemon-reload
sudo systemctl restart streamripper-web
```

Aplikace naslouchá na `0.0.0.0`, tedy na všech síťových rozhraních. Pokud používáš UFW a firewall je aktivní, povol port jen z lokální sítě, například:

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8088 proto tcp
```

Nespoléhej na to, že neobvyklý port je sám o sobě zabezpečení. Aplikace nemá uživatelské účty ani HTTPS; nevystavuj ji do internetu. Pro přístup z internetu použij VPN (např. WireGuard/Tailscale) nebo reverzní proxy s autentizací.

## Časté problémy a řešení

### 1. `Permission denied` při ukládání MP3
Proces Streamripperu běží pod stejným uživatelem jako systemd služba (`User=pi`). Tento uživatel musí mít právo zápisu i průchodu adresářem (práva `w` a `x`) v cílové cestě.

Zjisti práva:
```bash
namei -l /home/pi/Music/Radio
```
Ověř zápis jako uživatel služby:
```bash
sudo -u pi sh -c 'touch /home/pi/Music/Radio/test && rm /home/pi/Music/Radio/test'
```
Pro běžný vlastní adresář může pomoci:
```bash
sudo chown -R pi:pi /home/pi/Music/Radio
chmod u+rwx /home/pi/Music/Radio
```
Nepoužívej `chmod -R 777` a nespouštěj celou webovou aplikaci jako root.

### 2. USB disk nebo NAS
Ujisti se, že je disk připojen ještě před nahráváním a že mount point je zapisovatelný uživatelem služby. U NTFS/exFAT se práva často určují parametry připojení (`uid`, `gid`, `umask`) v `/etc/fstab`; samotný `chown` nemusí fungovat. U SMB/NFS zkontroluj přihlašovací údaje, mapování UID/GID a dostupnost sítě. Pro síťový disk může být potřeba doplnit do služby `RequiresMountsFor=/cesta/k/disku` a odpovídající závislosti na síťovém připojení.

### 3. `streamripper` nebyl nalezen
Ověř `command -v streamripper`. Instaluj `sudo apt install streamripper`. Služba používá systémovou cestu programu, ne virtuální prostředí Pythonu.

### 4. Port už je obsazen
Zkontroluj:
```bash
sudo ss -ltnp | grep ':8088'
```
Změň `STREAMRIPPER_PORT` v service souboru a restartuj službu.

### 5. Stránka se neotevře z jiného počítače
Ověř IP pomocí `hostname -I`, stav služby, firewall a že zařízení jsou ve stejné síti/VLAN. Zkus na Raspberry:
```bash
curl -I http://127.0.0.1:8088
```

### 6. Stream se nepřipojí
Ověř adresu přímo z terminálu pod stejným uživatelem:
```bash
sudo -u pi streamripper 'http://ADRESA_STREAMU' -u 'VLC/3.0.18 LibVLC/3.0.18' -a test.mp3 -d /home/pi/Music/Radio
```
Některé playlisty obsahují odkaz na playlist, nikoli přímou adresu audio streamu. Zkus v MPD zjistit skutečnou URL položky. Některé stanice mohou vyžadovat jiný User-Agent, HTTPS podporu nebo mohou blokovat klienta.

### 7. Nahrávání se ukončí nebo soubor není tam, kde čekáš
Sleduj výpis v aplikaci a `journalctl`. Zkontroluj volné místo (`df -h`) a práva cílového adresáře. Parametr `-d` určuje cílový adresář, `-a` název souboru. Streamripper může podle typu streamu vytvářet i další soubory.

### 8. Čas nahrávání nesedí
Aplikace používá lokální systémový čas Raspberry Pi. Zkontroluj:
```bash
timedatectl
```
Zapni synchronizaci času, pokud je vypnutá:
```bash
sudo timedatectl set-ntp true
```
Plán musí být nastaven v budoucnosti. Po restartu procesu se plán ztratí.

### 9. Služba po úpravě kódu nenaběhne
Zkontroluj:
```bash
sudo journalctl -u streamripper-web -n 100 --no-pager
```
Ověř syntaxi:
```bash
/opt/streamripper-web/venv/bin/python -m py_compile /opt/streamripper-web/app.py
```

## Poznámky
- `config.json` je ukládán vedle `app.py`; uživatel služby musí mít právo zápisu do adresáře aplikace.
- V této verzi se ukládá nastavení, nikoli plán nahrávání.
- Zavření prohlížeče nahrávání nepřeruší.
- Restart Raspberry ukončí právě běžící nahrávání. Pro automatické pokračování po restartu by bylo nutné doplnit obnovu plánu.
