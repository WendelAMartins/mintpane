**English** | [Português (Brasil)](README.md)

# Mint with a Windows feel

Gives **Linux Mint 22 with XFCE** a look and workflow familiar to Windows users, without slowing down modest hardware.

![Linux Mint 22](https://img.shields.io/badge/Linux_Mint-22-87CF3E?style=flat-square&logo=linuxmint&logoColor=white)
![XFCE 4.18](https://img.shields.io/badge/XFCE-4.18-2284F2?style=flat-square&logo=xfce&logoColor=white)
![Python 3 + GTK 3](https://img.shields.io/badge/Python_3_+_GTK_3-3776AB?style=flat-square&logo=python&logoColor=white)
![Wine 9](https://img.shields.io/badge/Wine-9-722F37?style=flat-square)
![License MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)
![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square)

![Mint with a Windows feel desktop](docs/img/area-de-trabalho.png)

> **Status:** experimental. Used daily on a single laptop (Celeron N3350, 3.6 GB usable RAM). Try it first in a virtual machine or a test user account.

---

## Why it exists

At home there was a low-end laptop — an **Intel Celeron N3350 with 3.6 GB of RAM** — used by family members who were used to Windows. The goal was to keep using the same computer, without buying a new one, while providing a familiar experience: Start menu, bottom taskbar, a clear File Explorer, and double-click `.exe` support.

The result is a set of lightweight scripts that configure XFCE inside the user's home directory (`~`), always creating a backup so you can roll back.

---

## What changes

### Start menu

![Start menu](docs/img/menu.gif)

The Start button and the `Super` (Windows) and `Super+S` keys open a menu with quick search and application access. `Ctrl+Alt+Delete` opens the power menu. If you prefer keeping the original XFCE menu, pass `--sem-menu` when installing.

### File Explorer

![File Explorer](docs/img/explorador.gif)

The **This PC** (*Este Computador*) view (also opened with `Super+E`) shows main folders and free disk space. Thunar stays installed as a fallback and can still be launched with the `thunar` command.

### Installing Windows programs

![Installing a Windows program](docs/img/instalar.gif)

When you double-click an `.exe` or `.msi` file, the launcher checks the real file type, shows a Windows-style security prompt for downloaded files, and opens the program through Wine in an isolated prefix — no terminal commands required.

### Feature overview

| Feature | What it provides |
| --- | --- |
| Panel and taskbar | Bottom taskbar with Start button, search, Explorer, default browser, Settings, open windows, tray, audio, power, and clock |
| Start and power menus | Custom menu (`win11-start`) with search; power menu on `Ctrl+Alt+Delete` |
| Explorer and "This PC" | Details view, `dd/mm/yyyy hh:mm` dates, free disk space, and right-click actions |
| Screenshots | `Print` / `Super+Shift+S` (region), `Alt+Print` (window), `Super+Print` / `Shift+Print` (full screen) |
| Theme and terminal | `Win11-Light` theme for GTK 3 and window borders, tap-to-click touchpad, tuned terminal |
| Windows programs (optional) | Support for `.exe`, `.msi`, `.bat`, and `.lnk` via Wine, plus `.deb`, `.AppImage`, and `.flatpakref` |
| Optimizations (optional) | Compressed memory (`zswap` with `lz4`), recommended Chrome/Chromium policies, and Firefox AV1 adjustment |
| System screens (optional) | Boot (Plymouth) and login/lock (Slick Greeter) themes with backup and rollback |
| Laser (optional) | AI chat inside Rayforge for laser-cutting projects |

---

## Windows programs

Windows program support is optional and lives in `winapps/`.

### How it works

- `winapps/preparar-programas.sh` (run with `sudo`) installs Wine (`wine`, `wine64`, `wine32:i386`), `icoutils` (to extract icons), `python3-fonttools` (to generate free symbol fonts), `git`, and `gh`.
- `winapps/instalar-winapps.sh` (no `sudo`) copies the launcher to `~/.local/share/win11-programas/app`, links `~/.local/bin/win11-abrir-programa`, and associates `.exe`, `.msi`, `.lnk`, and `.bat` while saving previous associations.
- On first launch of a Windows program, a 64-bit Wine prefix is created in `~/.local/share/win11-programas/prefixo`, using metric-compatible free fonts (`Liberation Sans`, `Liberation Serif`, `Liberation Mono`, or `DejaVu` fallback) and symbol fonts generated locally from free system fonts.
- Automatic Wine file-type associations (`.txt`, `.html`, `.pdf`, etc.) are disabled so Linux defaults remain intact.
- After an installer finishes, `atalhos.py` cleans noisy shortcuts (like *Uninstall* and *Readme*), extracts the largest available icon, and tidies up Desktop and menu entries.
- Installed Windows programs are listed by reading Wine's registry files directly, without starting Wine in the background.

### Isolation

- The `Z:` drive (which exposes the entire Linux filesystem to Windows programs) is **removed**.
- From the user profile folders, only **Downloads**, **Documents**, and **Desktop** (`Desktop`, `Documents`, `Downloads`, `Área de Trabalho`, `Documentos`) remain linked. Other symlinks to the home directory are replaced with empty folders inside the prefix.
- When you launch an `.exe`/`.msi`/`.bat`/`.lnk` outside those folders, a temporary drive letter points only to that file's folder and is removed once Wine exits.

### What does NOT work

- **Games with anti-cheat** (systems that require Windows kernel access).
- **Hardware drivers** (`.sys`, `.inf`) and **Windows antivirus tools**.
- **Some programs that require Microsoft .NET** (when a DLL such as `mscoree.dll` or `clr.dll` is missing, the launcher warns you).
- **Legacy 16-bit programs** or binaries built for **ARM processors**.

---

## Truly lightweight

The numbers below were measured on the reference laptop (Celeron N3350, 3.6 GB RAM) during normal project use:

| Measurement | Value | How it was measured |
| --- | --- | --- |
| Window manager (`xfwm4`) | **76 MB** | Real memory (PSS) |
| Full panel (`xfce4-panel` + items) | **about 70 MB** | Real memory (PSS) |
| Desktop (`xfdesktop`) | **24 MB** | Real memory (PSS) |
| Compressed memory (`zswap` with `lz4`) | **4.2×** in **14 microseconds** per 4 KB page | **182-page** sample |
| Initial Wine setup | **about 40 s** (one time) and **1.3 GB** on disk | First Wine prefix creation |
| Restore (`./restaurar.sh`) | **Everything reverts** | Tested; only icon positions and the screenshot tool configuration remain |

The program launcher (`win11-abrir-programa`) does not stay resident in memory once the Windows program starts; final cleanup is handled by a minimal helper script (`finalizar.sh`).

---

## Install

### Requirements

- **Linux Mint 22** with **XFCE 4.18 or newer**
- `python3-gi`
- `gir1.2-gtk-3.0`
- `xfce4-settings` (`xfconf-query`)
- `wmctrl`

`./instalar.sh --teste` checks all requirements and prints the `sudo apt install ...` command if anything is missing.

### Recommended order

```bash
# 0. Icons (separate project, GPL-3.0; without it your current icons are kept)
git clone --depth 1 https://github.com/yeyushengfan258/Win11-icon-theme.git
(cd Win11-icon-theme && ./install.sh)

git clone https://github.com/WendelAMartins/mint-jeito-windows.git
cd mint-jeito-windows

# 1. Dry-run and check requirements (makes no changes)
./instalar.sh --teste

# 2. Apply the desktop setup (no sudo; creates an original backup first)
./instalar.sh
```

#### Actual `./instalar.sh` options

| Option | What it does |
| --- | --- |
| `--sim` | Skips the confirmation prompt |
| `--teste` | Checks the environment and shows what would change (changes nothing) |
| `--com-winapps` | Also runs `winapps/instalar-winapps.sh` |
| `--com-laser` | Also runs `laser/instalar-laser.sh` (Rayforge AI chat) |
| `--sem-menu` | Keeps the current panel menu and `Super_L` / `<Super>s` shortcuts |
| `-h`, `--help` | Shows help |

### Windows programs (optional)

Wine requires administrator privileges and is installed separately with `sudo`:

```bash
# Installs Wine, icoutils, python3-fonttools, git, and gh (configured repos only)
sudo bash winapps/preparar-programas.sh

# Configures the .exe/.msi/.bat/.lnk launcher for your user (no sudo)
bash winapps/instalar-winapps.sh
```

*(You can also run the second step via `./instalar.sh --com-winapps`.)*

### Everyday improvements (optional)

- **Office:** ribbon layout in LibreOffice, with `.docx`, `.xlsx`, and `.pptx` as default formats.
- **Win+V:** clipboard history (up to 25 text items, cleared when you sign out).
- **Win+.** (period): emoji panel (names and search in Portuguese).
- **Ctrl+Shift+Esc:** Task Manager.
- **Num Lock:** turned on at login only when an external USB or Bluetooth keyboard with a number pad is present.
- **Restore points:** under Settings > Recovery. They save settings, not the system or your files.

```bash
sudo bash melhorias/preparar-melhorias.sh
```

```bash
bash melhorias/instalar-melhorias.sh
```

With LibreOffice closed:

```bash
python3 melhorias/office.py
```

To undo: `python3 melhorias/office.py --desfazer` and `bash melhorias/instalar-melhorias.sh --desfazer`.

### Optimizations for low memory and weak CPUs (optional)

```bash
# Compresses inactive memory pages (zswap + lz4 + zsmalloc) and writes
# recommended Chrome/Chromium policies (memory saver, no background mode)
sudo bash otimizar/otimizar-sistema.sh

# No sudo: disables AV1 video in Firefox when the CPU lacks hardware AV1 decoding
bash otimizar/otimizar-usuario.sh
```

### Boot and login screens (optional)

```bash
sudo bash sistema/instalar-sistema.sh
```

Does not modify `/etc/default/grub`, does not run `update-grub`, and does not change autologin or passwords. The original backup is kept in `/var/backups/win11-visual/original`.

---

## Go back to how it was

### Main desktop setup

```bash
./restaurar.sh
```

Accepts `--sim` to skip confirmation. Before restoring, a snapshot of the current state is saved to `~/.local/share/win11-backup/antes-de-restaurar`. The original backup in `~/.local/share/win11-backup/original` is never overwritten.

In testing, restoring brings everything back — leaving only **icon positions** and the **screenshot tool configuration**.

### Windows programs (`winapps`)

```bash
bash winapps/remover-winapps.sh
```

Removes the launcher and shortcut and restores previous file associations (no `sudo`). It **does not** delete installed Windows programs in `~/.local/share/win11-programas/prefixo` without asking first.

### Optimizations (`otimizar`)

```bash
# Undoes zswap, vm.page-cluster, and Chrome/Chromium policies
sudo bash otimizar/otimizar-sistema.sh --desfazer

# Undoes the Firefox AV1 setting (close Firefox first)
bash otimizar/otimizar-usuario.sh --desfazer
```

### System screens and laser module

```bash
# If you installed the boot/login screens
sudo bash sistema/desfazer-sistema.sh

# If you installed the Rayforge AI chat
bash laser/remover-laser.sh
```

---

## Security and privacy

- **No hidden `sudo`:** `./instalar.sh`, `./restaurar.sh`, `winapps/instalar-winapps.sh`, `winapps/remover-winapps.sh`, `melhorias/instalar-melhorias.sh`, `otimizar/otimizar-usuario.sh`, and `laser/instalar-laser.sh` run strictly inside your home directory and refuse to run as root where applicable.
- **Administrator steps kept separate:** `winapps/preparar-programas.sh`, `melhorias/preparar-melhorias.sh`, `otimizar/otimizar-sistema.sh`, and `sistema/instalar-sistema.sh` are isolated and explicit.
- **`apt` safety guard:** `winapps/preparar-programas.sh` only uses already-configured repositories and aborts if the installation would remove any existing package.
- **Wine is not a security sandbox:** even with `Z:` removed, a malicious Windows program can still access files in `Downloads`, `Documents`, and `Desktop`. Only run programs you trust.
- **Checks before launching:** `win11-abrir-programa` detects real file types using magic bytes, shows a security prompt for installers and files in `Downloads`, and never uses `shell=True`.
- **No telemetry:** the main scripts do not send any data over the network.
- **Security issues:** do not open a public issue; use **Security > Report a vulnerability** on GitHub.

---

## Laser (optional)

The `laser/` module installs an AI chat inside [Rayforge](https://rayforge.org/) (`org.rayforge.rayforge`) to help edit laser-cutting projects:

```bash
# Via the main installer:
./instalar.sh --com-laser

# Or directly (no sudo):
bash laser/instalar-laser.sh
```

Rayforge remains isolated in Flatpak and only gains permission to talk to the `br.win11.LaserIA` D-Bus bridge. To remove just the chat (keeping Rayforge, your projects, and machine settings):

```bash
bash laser/remover-laser.sh
```

---

## Folder map

```text
.
├── instalar.sh            # Main installer (no sudo, creates backup first)
├── restaurar.sh           # Restores original backup and removes installed items
├── aplicar.sh             # Internal step applying theme, apps, and XFCE settings
├── barra.sh               # Builds the custom taskbar and screenshot shortcuts
├── explorador.sh          # Configures Thunar, custom Explorer, and "This PC"
├── area-trabalho.sh       # Trusted desktop launchers and icon font size
├── bin/                   # Lightweight executables (win11-*)
├── start-lib/             # Start menu code
├── settings-lib/          # Settings app code
├── explorer-lib/          # File Explorer and "This PC" code
├── applications/          # Local .desktop launchers
├── tema/Win11-Light/      # GTK/XFWM theme (GPL-3.0, see TERCEIROS.md)
├── winapps/               # Optional Windows program support (Wine)
├── melhorias/             # Office, Win+V, emoji, Num Lock, and restore points (optional)
├── otimizar/              # Optional memory and browser optimizations
├── sistema/               # Optional boot (Plymouth) and login (LightDM) screens
├── laser/                 # Optional Rayforge AI chat
├── docs/                  # Extra documentation and screenshots/GIFs
└── .github/workflows/     # Automated syntax checks (bash -n and py_compile)
```

---

## Contributing

Every change enters through a **pull request** approved by the repository owner — nothing is pushed directly to `main`.

See the full rules in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## License and credits

- **Own code:** [MIT](LICENSE) license.
- **Theme in `tema/Win11-Light/`:** **GPL-3.0** license, modified from [`yeyushengfan258/Win11-gtk-theme`](https://github.com/yeyushengfan258/Win11-gtk-theme). It is **not** MIT.
- **Shortcuts in `applications/` taken from other projects:** each keeps its original license, listed in [TERCEIROS.md](TERCEIROS.md). They are **not** MIT.
- **Wine symbol fonts:** generated locally on the installer's machine from free system fonts (nothing from Microsoft).
- Full details in [TERCEIROS.md](TERCEIROS.md).

---

> **Disclaimer:** this is an independent project, **not affiliated with Microsoft**. "Windows" is a trademark of Microsoft, used only to describe visual and workflow similarity. **No Microsoft files** (fonts, icons, sounds, wallpapers, or executables) are included in this repository.
