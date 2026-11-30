# Streamripper Web for Raspberry Pi

A lightweight web-based interface for controlling Streamripper. The default port is TCP 8088.

## Features
- Edit the stream URL, destination directory, MP3 filename, and User-Agent;
- Start and stop Streamripper manually;
- Schedule a single recording session with a start and end date/time;
- View the status and the latest output log from Streamripper;
- Save settings to `config.json`.

Scheduled tasks are stored in the process memory; they will not persist after the application or the Raspberry Pi restarts. The Raspberry Pi and the service must be powered on at the time of the scheduled recording. The web interface does not include authentication: use it only within a trusted local network and do not expose it directly to the internet.

## Installation (Raspberry Pi OS)

The recommended procedure assumes the use of the `pi` user account. If you are using a different user, replace `pi` with your actual username in both the commands and the service file. 1. Installing Streamripper and Python tools:

```bash
sudo apt update
sudo apt install streamripper python3-venv
```

Verification:
```bash
streamripper --version
command -v streamripper
```

2. Creating the application directory and installation:

```bash
sudo mkdir -p /opt/streamripper-web
sudo chown pi:pi /opt/streamripper-web
```

Copy `app.py` to `/opt/streamripper-web/app.py`, then:

```bash
cd /opt/streamripper-web
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install flask waitress
```

3. Verifying the target directory for recordings:

```bash
mkdir -p /home/pi/Music/Radio
sudo chown -R pi:pi /home/pi/Music/Radio
sudo -u pi sh -c 'touch /home/pi/Music/Radio/.write-test && rm /home/pi/Music/Radio/.write-test'
```

If you are using a different drive or USB storage, mount it first and determine its path using `findmnt` or `lsblk -f`. Use a stable mount point rather than an arbitrary path under `/media/...`, which might change upon reconnection.

4. Manual test:

```bash
cd /opt/streamripper-web
./venv/bin/python app.py
```

Open `http://RASPBERRY_IP:8088` in your browser. You can find the IP address using the command:

```bash
hostname -I
```

Stop the test server by pressing Ctrl+C. 5. Installing the systemd service:

Copy `streamripper-web.service` to `/etc/systemd/system/`. Before doing so, check the `User=pi` and `Group=pi` lines and, if necessary, change them to your own user and group.

```bash
sudo cp streamripper-web.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now streamripper-web
sudo systemctl status streamripper-web
```

Service logs:

```bash
sudo journalctl -u streamripper-web -f
```

Stopping / starting / restarting:

```bash
sudo systemctl stop streamripper-web
sudo systemctl start streamripper-web
sudo systemctl restart streamripper-web
```

## Browser Configuration

- Stream URL: Enter the exact address from the MPD playlist.
- Target directory: For example, `/home/pi/Music/Radio`.
- File name: For example, `carol.mp3` (enter only the name, not the path).
- User-Agent: The default value matches the example used in the command-line version.

Click **Save settings**. The application will create the directory if it does not exist (provided it has the necessary permissions). You can then start or schedule a recording. ## Port and Network

The default port is 8088. You can change it by modifying the variable in the systemd file:

```ini
Environment=STREAMRIPPER_PORT=8090
```

After making the change, run:
```bash
sudo systemctl daemon-reload
sudo systemctl restart streamripper-web
```

The application listens on `0.0.0.0`, meaning it is accessible on all network interfaces. If you are using UFW and the firewall is active, restrict access to the port to your local network only—for example:

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8088 proto tcp
```

Do not rely on an unusual port number as a security measure. The application lacks user accounts and HTTPS support; do not expose it directly to the internet. For remote access, use a VPN (e.g., WireGuard or Tailscale) or a reverse proxy with authentication.

## Common Issues and Solutions

### 1. `Permission denied` when saving MP3 files
The Streamripper process runs under the same user as the systemd service (`User=pi`). This user must have both write and execute (directory traversal) permissions—specifically `w` and `x`—for the target directory path. Check permissions:
```bash
namei -l /home/pi/Music/Radio
```
Verify write access as the service user:
```bash
sudo -u pi sh -c 'touch /home/pi/Music/Radio/test && rm /home/pi/Music/Radio/test'
```
For a standard user directory, the following may help:
```bash
sudo chown -R pi:pi /home/pi/Music/Radio
chmod u+rwx /home/pi/Music/Radio
```
Do not use `chmod -R 777`, and do not run the entire web application as root.

### 2. USB Drive or NAS
Ensure the drive is mounted before recording begins and that the mount point is writable by the service user. For NTFS/exFAT, permissions are often determined by mount parameters (`uid`, `gid`, `umask`) in `/etc/fstab`; `chown` alone may not work. For SMB/NFS, check your credentials, UID/GID mapping, and network connectivity. For a network drive, you may need to add `RequiresMountsFor=/path/to/drive` to the service configuration, along with appropriate dependencies for the network connection.

### 3. `streamripper` not found
Verify using `command -v streamripper`. Install it via `sudo apt install streamripper`. The service uses the system-wide path for the program, not a Python virtual environment.

### 4. Port already in use
Check with:
```bash
sudo ss -ltnp | grep ':8088'
```
