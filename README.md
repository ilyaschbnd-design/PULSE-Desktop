# PULSE Desktop 1.0.0

Native Windows desktop shell and local hardware-monitoring host for PULSE Mobile.

## Automatic hardware identification
The bundled Windows service combines LibreHardwareMonitor sensor readings with Windows WMI inventory. It reports the processor model, motherboard manufacturer/model, graphics adapters, memory module part numbers and speeds, physical drive models, and live sensor readings. NVIDIA telemetry uses NVML when available; AMD and Intel GPU readings fall back to LibreHardwareMonitor when supported by the device.

No CPU or GPU model is hard-coded. Unsupported sensors are reported as unavailable instead of inventing values.

## Phone pairing and security
- The PC creates its own QR code from its active LAN address.
- QR pairing uses a one-time code that expires after two minutes and is bound to this installation's random PC instance ID.
- Each phone receives its own random session token; the PC displays the phone model, Android version, IP address and live connection state.
- A phone can disconnect itself, and the PC can revoke an individual phone session.
- The PC instance ID is not a hardware fingerprint and does not lock the app to a particular motherboard, CPU, phone or user.
- The installer adds a Windows Firewall exception for TCP 8765 on Private networks only. Do not expose this port to the public internet.

## Installer
The Windows installer bundles the PULSE app and a self-contained .NET 8 sensor service. It registers the service through Windows Service Control (sc.exe) and configures the private-network firewall rule through netsh.exe; PowerShell is not required for installation.

## Build
GitHub Actions workflow **Build PULSE Desktop for Windows** publishes the service, packages the desktop app and creates the Inno Setup installer.

User data is stored under %LOCALAPPDATA%\PULSE.

Version: **1.0.0**
