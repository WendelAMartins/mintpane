**English** | [Português (Brasil)](README.md)

# MintPane

**The look and habits you already know from Windows, with the lightness of Linux.**

MintPane turns **Linux Mint XFCE** into a familiar, lightweight system made for low-end PCs and laptops. It is for people who do not want to retire a computer that still works, and for anyone moving from Windows to Linux who wants to feel at home from day one.

![Linux Mint 22](https://img.shields.io/badge/Linux_Mint-22-87CF3E?style=flat-square&logo=linuxmint&logoColor=white)
![XFCE 4.18](https://img.shields.io/badge/XFCE-4.18-2284F2?style=flat-square&logo=xfce&logoColor=white)
![Python 3 + GTK 3](https://img.shields.io/badge/Python_3_+_GTK_3-3776AB?style=flat-square&logo=python&logoColor=white)
![Wine 9](https://img.shields.io/badge/Wine-9-722F37?style=flat-square)
![License MIT](https://img.shields.io/badge/license-MIT-blue?style=flat-square)
![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square)

![Desktop with MintPane](docs/img/area-de-trabalho.webp)

> **Tested on:** Linux Mint 22.3 XFCE, on a laptop with an Intel Celeron N3350 (2 cores), 4 GB of RAM (3.6 GB usable), an SSD and a 1366×768 screen. The project runs on it every day. It is still experimental: on another computer, start with `./instalar.sh --teste`, which shows everything without changing anything.

> **Language:** the interface is currently in Brazilian Portuguese only.

## Highlights

- **Start menu in about 0.1 seconds**, searching apps, settings and files.
- **Its own File Explorer**, with tabs, This PC, thumbnails and undo.
- **A real Settings app:** 10 categories and 37 pages, from Wi-Fi to printers.
- **Opens `.exe` and `.msi` with a double-click**, with a security prompt first.
- **Shortcuts you already know by heart:** Win, Win+E, Win+V, Win+., Win+Shift+S, Ctrl+Shift+Esc.
- **Its own Task Manager:** processes, performance graphs and startup apps.
- **Light:** compressed memory, a thriftier browser and few background processes of its own.
- **Reversible:** backs up before changing anything and has one command to restore.

---

## Everything it does

### Start menu

![Start menu with search](docs/img/menu.webp)

- Opens with the **Win** key, **Win+S** or the taskbar button. It is ready from login, so it shows up almost instantly.
- **Search as you type:** apps, settings pages and recent files. It ignores accents and offers a web search when nothing matches.
- **Pinned apps:** pin and unpin with a right-click.
- **Recommended:** the last files you opened (can be turned off).
- **All apps** in a list, with newly installed ones appearing on their own.
- Account picture and name, plus a power button with lock, suspend, restart and shut down.

### File Explorer

![File Explorer](docs/img/explorador.webp)

- **This PC** with your main folders and the free space on each drive. Opens with **Win+E**.
- **Tabs**, clickable path, side panel and search inside the folder.
- **Details or icons** in medium, large and extra large, with image thumbnails.
- Copy, cut, paste, rename and delete with the usual shortcuts, and **Ctrl+Z to undo**.
- Progress window for copies, and a **replace or skip** prompt when a file already exists.
- **Recycle Bin** with restore and empty.
- Right-click menu with **Open with**, **Compress**, **Extract All**, **Copy as path** and **Properties** with a security tab.
- USB sticks and external drives with an eject button.
- Familiar file type names and Brazilian date format.

### Settings

![Settings](docs/img/configuracoes.webp)

A Windows-style app with search, so you do not have to hunt for options scattered around Linux:

| Category | What you can adjust |
| --- | --- |
| **System** | Display, brightness and multiple monitors; output sound, microphone and per-app volume; notifications and Do Not Disturb; power, lid and battery health; storage and cleanup; window snapping and workspaces |
| **Bluetooth and devices** | Device pairing; printers, scanners and print queue; mouse; touchpad; keyboard; USB sticks and auto-open |
| **Network and internet** | Wi-Fi and saved networks; wired; IP and DNS; airplane mode; hotspot; VPN; firewall; network diagnostics |
| **Personalization** | Wallpaper; light or dark theme; icons and pointer; taskbar size and alignment; Start menu; lock screen; fonts |
| **Apps** | Installed programs, default apps and store |
| **Accounts** | Picture, password and accounts for other people at home |
| **Time and language** | Automatic clock, time zone, language and formats |
| **Accessibility** | Larger text, high contrast, magnifier and on-screen keyboard |
| **Update** | System updates and drivers |
| **About** | Your computer's actual specs |

### Task Manager

| Processes | Performance |
|:---:|:---:|
| ![Processes](docs/img/tarefas.webp) | ![Performance](docs/img/desempenho.webp) |

- **Processes:** apps and background processes kept apart, with CPU, memory and disk for each. The many processes of one program are added up.
- **Performance:** graphs for CPU, memory, disk and network.
- **Startup apps:** choose what opens with the computer.
- **Details:** PID, user and command line, with passwords hidden.
- **End task** asks the program to close first, so you can save, and never lets you end what the system needs.

### Taskbar and windows

- Start button, search, Explorer, browsers and Settings always at hand.
- Open windows grouped by app, tray, sound, battery, clock and notifications.
- Icons **on the left or centered**, with adjustable height and auto-hide.
- Window buttons on the right, snapping at the screen edges and **Alt+Tab** previews.
- Touchpad **tap to click**, already on.

### Windows programs

| Prompt before opening | Programs and Features |
| --- | --- |
| ![Prompt when opening an .exe](docs/img/abrir-exe.webp) | ![Programs and Features](docs/img/programas.webp) |

- **`.exe`, `.msi`, `.bat` and `.lnk`** with a double-click, through Wine, no terminal needed.
- Checks the file by its content, not just its name, and **asks for confirmation for anything from outside**.
- Also handles **`.deb`, `.AppImage` and `.flatpakref`**.
- Creates clean shortcuts with the program's own icon.
- Explains when something will not work: drivers, antivirus, 16-bit programs or missing .NET.
- **Programs and Features** lists and uninstalls Linux and Windows programs in one place, checking first whether removal is safe.

### The little things you would miss

| Emoji panel | Power options |
| --- | --- |
| ![Emoji panel](docs/img/emoji.webp) | ![Power options](docs/img/energia.webp) |

- **Win+V:** clipboard history, cleared when you log out.
- **Win+.** (period): emojis with search in Portuguese.
- **LibreOffice with a ribbon**, saving as `.docx`, `.xlsx` and `.pptx`.
- **Restore points** for your settings, taking almost no disk space.
- **Num Lock** that turns on by itself only when an external keyboard with a number pad is connected.
- Matching **boot and login** screens.

### Keyboard shortcuts

| Shortcut | What it does |
| --- | --- |
| **Win** or **Win+S** | Start menu and search |
| **Win+E** | This PC |
| **Win+V** | Clipboard history |
| **Win+.** | Emojis |
| **Win+Shift+S** or **Print** | Capture part of the screen |
| **Alt+Print** | Capture the window |
| **Win+Print** or **Shift+Print** | Capture the whole screen |
| **Ctrl+Shift+Esc** | Task Manager |
| **Ctrl+Alt+Delete** | Task Manager and power options |

*Windows programs, everyday extras, optimizations and boot screens are optional parts: you choose what to install.*

---

## Windows programs

Windows program support is optional and lives in `winapps/`.

### How it works

- `winapps/preparar-programas.sh` (run with `sudo`) installs Wine (`wine`, `wine64`, `wine32:i386`), `icoutils` (to extract icons), and `python3-fonttools` (to generate free symbol fonts).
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
| Opening the Start menu | **0.11 s** on average (previously about 1 s) | Average of 5 openings |
| Start menu while idle | **32 MB**, no CPU use | Real memory (PSS) |
| Window manager (`xfwm4`) | **76 MB** | Real memory (PSS) |
| Full panel (`xfce4-panel` + items) | **about 70 MB** | Real memory (PSS) |
| Desktop (`xfdesktop`) | **24 MB** | Real memory (PSS) |
| Compressed memory (`zswap` with `lz4`) | **4.2×** in **14 microseconds** per 4 KB page | **182-page** sample |
| On-demand update, Bluetooth and printer tray icons | **about 100 MB less** with no paired device and no printer | Real memory (PSS) of all three, before `otimizar-bandeja.sh` |
| Boot time with `otimizar-inicio.sh` | from **58.2 s** to **53.9 s** | One boot each (`systemd-analyze`); varies between boots |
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

git clone https://github.com/WendelAMartins/mintpane.git
cd mintpane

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
| `--sem-menu` | Keeps the current panel menu and `Super_L` / `<Super>s` shortcuts |
| `-h`, `--help` | Shows help |

### Windows programs (optional)

Wine requires administrator privileges and is installed separately with `sudo`:

```bash
# Installs Wine, icoutils, and python3-fonttools (configured repos only)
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
# Compresses inactive memory pages (zswap + lz4 + zsmalloc), caps journald
# logs, and writes recommended Chrome/Chromium/Brave/Edge policies (memory
# saver, no background mode)
sudo bash otimizar/otimizar-sistema.sh

# No sudo: disables AV1 video in Firefox when the CPU lacks hardware AV1 decoding
bash otimizar/otimizar-usuario.sh

# No sudo: only opens the Bluetooth and printer icons if there is a paired device or a printer,
# and replaces the update icon with a notice every 12 h (takes effect at next login)
bash otimizar/otimizar-bandeja.sh

# With sudo: disables unused boot services and shortens the GRUB timeout to 3 s
sudo bash otimizar/otimizar-inicio.sh
```

`otimizar-inicio.sh` runs `update-grub`; if it fails or the menu loses an entry, the previous menu is restored. With two systems on the computer, you get 3 seconds to choose.

If you add a printer or a modem later, run `sudo bash otimizar/otimizar-inicio.sh --desfazer` and apply again. The printer icon comes back by itself at the next login.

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
# Undoes zswap, vm.page-cluster, journald limit, and Chrome/Chromium/Brave/Edge policies
sudo bash otimizar/otimizar-sistema.sh --desfazer

# Undoes the Firefox AV1 setting (close Firefox first)
bash otimizar/otimizar-usuario.sh --desfazer

# Restores normal tray icon autostart and removes the update check timer
bash otimizar/otimizar-bandeja.sh --desfazer

# Re-enables services it disabled and removes the 3 s GRUB timeout override
sudo bash otimizar/otimizar-inicio.sh --desfazer
```

### System screens

```bash
# If you installed the boot/login screens
sudo bash /var/backups/win11-visual/desfazer-sistema.sh
```

---

## Security and privacy

- **No hidden `sudo`:** `./instalar.sh`, `./restaurar.sh`, `winapps/instalar-winapps.sh`, `winapps/remover-winapps.sh`, `melhorias/instalar-melhorias.sh`, `otimizar/otimizar-usuario.sh`, and `otimizar/otimizar-bandeja.sh` run strictly inside your home directory and refuse to run as root where applicable.
- **Administrator steps kept separate:** `winapps/preparar-programas.sh`, `melhorias/preparar-melhorias.sh`, `otimizar/otimizar-sistema.sh`, `otimizar/otimizar-inicio.sh`, and `sistema/instalar-sistema.sh` are isolated and explicit.
- **`apt` safety guard:** `winapps/preparar-programas.sh` only uses already-configured repositories and aborts if the installation would remove any existing package.
- **Wine is not a security sandbox:** even with `Z:` removed, a malicious Windows program can still access files in `Downloads`, `Documents`, and `Desktop`. Only run programs you trust.
- **Checks before launching:** `win11-abrir-programa` detects real file types using magic bytes, asks for confirmation for any program from outside the Wine prefix, and never uses `shell=True`.
- **No telemetry:** the main scripts do not send any data over the network.
- **Security issues:** do not open a public issue; use **Security > Report a vulnerability** on GitHub.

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
├── tarefas-lib/           # Task Manager code
├── explorer-lib/          # File Explorer and "This PC" code
├── applications/          # Local .desktop launchers
├── tema/Win11-Light/      # GTK/XFWM theme (GPL-3.0, see TERCEIROS.md)
├── winapps/               # Optional Windows program support (Wine)
├── melhorias/             # Office, Win+V, emoji, Num Lock, and restore points (optional)
├── otimizar/              # Optional memory and browser optimizations
├── sistema/               # Optional boot (Plymouth) and login (LightDM) screens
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
