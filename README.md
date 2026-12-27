# PULSE Desktop 1.0.0

Windows desktop application and local sensor host for PULSE Mobile.

## Included components
- PULSE Desktop shell and local web interface.
- QR pairing and token-based local-network control.
- CPU, GPU, RAM, storage, network and fan monitoring.
- LibreHardwareMonitor-based Windows service, published self-contained with the installer.
- Tray controls, persistent user settings and phone sensor selection.

## Build
GitHub Actions workflow **Build PULSE Desktop for Windows** builds the desktop app with PyInstaller, publishes the .NET 8 sensor service as self-contained win-x64, and packages both into the Inno Setup installer.

The installer requires administrator approval to register the Windows sensor service. Python and the .NET runtime are not required on the target PC.

## Local data
User settings and the pairing token are stored under %LOCALAPPDATA%\\PULSE. Do not publish the pairing token or expose TCP port 8765 to the public internet.

Version: **1.0.0**
