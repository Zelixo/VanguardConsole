# Vanguard Remote Console

A secure, standalone remote management suite for Catagold WoW servers.

## Components

1.  **VanguardStreamer.exe**: Deploy this on the WoW host server. It tails `Repack\Server.log` and streams updates over an encrypted TLS socket.
2.  **VanguardConsole.exe**: The administrative dashboard. Run this from your remote machine to view live logs, execute SOAP commands, and use macros.

## Setup

### 1. Host (Server)
*   Ensure `Repack\Server.log` exists.
*   Run `VanguardStreamer.exe`.
*   The first time it runs, it will look for `streamer.crt` and `streamer.key`. If they don't exist, use the provided `generate_certs.py` or provide your own.
*   Open port `5001` (streaming) and your SOAP port (default `7878`) in your firewall.

### 2. Remote (Admin)
*   Run `VanguardConsole.exe`.
*   Click **Set SOAP Password** to securely store your admin password in the Windows Credential Manager.
*   Edit `console_config.json` to change the `streamer_host` to your server's IP.

## Macro System
Macros are defined in `console_config.json`.
*   `name`: Display name on the button.
*   `commands`: List of commands to execute.
*   `prompts`: (Optional) List of input fields to ask the user before execution. Use `{0}`, `{1}`, etc., in your commands to inject these values.

Example:
```json
{
    "name": "Teleport Player",
    "commands": [".tele name {0} {1}"],
    "prompts": ["Player Name", "Location Name"]
}
```

## Security
*   **Log Streaming**: Encrypted via TLS/SSL.
*   **SOAP Credentials**: Stored securely using the Windows Data Protection API (via Python `keyring`).
*   **Authentication**: Streamer requires a password (default: `vanguard_secret`, change in config).
