# WireGuard Manager Help

## Recommended workflow

Common workflow : pick backend profile -- [work] --> Enter User Password --> Connect --> LoadClient ( modify it on the Client panel) to control the interface.

Use the following order when setting up and managing a WireGuard server:

1. **Configure Settings.** Set the Output, Client, Backend, and Backup folders. Review the public IPv4 lookup URL and choose `curl` or `wget` if you intend to use the public-IP check.
2. **Create a Backend profile.** Enter the server name, server address, SSH username and port, WireGuard interface and listen port. Choose whether to use an existing WireGuard key pair or generate a new one. Configure SSH key authentication if required.
3. **Create Client profiles.** In the Client panel, select the backend and create one client or use Batch mode. Check the assigned address, DNS, AllowedIPs, and key-generation options before saving.
4. **Connect to the server.** Open Working, select the backend profile, verify the SSH details, then click **Connect**. A successful SSH connection does not automatically load WireGuard peers; click **LoadClient** when you want to retrieve them.
5. **Manage and synchronize configuration.** Use the Working panel to inspect peers and remote config files, add or remove peers, generate or save server configuration, and restart WireGuard when appropriate. Use the Client panel to generate client configuration files.
6. **Verify client configuration.** Check the generated `.conf` files and distribute them securely to the intended devices. Protect private keys and backup passwords.
7. **Back up the application data.** Use **Backup Setting** for a normal ZIP copy of the local `store` folder, or **BackupWithEncrypt** for an AES-256 encrypted ZIP. Keep the encryption password separately and securely.

The application manages local profiles and uses SSH to administer a remote WireGuard server. Review each target backend and configuration before applying changes or restarting its WireGuard service.

## Settings

- **Output folder:** Default location for generated output files.
- **Client folder:** Location for Client profile data and client folders.
- **Backend folder:** Location for Backend profile data and backend folders.
- **Backup folder:** Destination for backup archives and recovery-password files. Use **Browse**, **UseCurrent**, or **Open** to manage this location.
- **UrlForPublicIpv4Check:** URL queried from the backend when checking its public IPv4 address. The configured command is either `curl` or `wget`.
- **UI style / Color mode:** Select Dark Mode or White Mode and one of the available color themes.
- **Language:** Choose the interface language from the sidebar. The selection is saved in `store/setting.json`.
- **Save configuration:** Save the current Settings values.
- **Backup Setting:** Create a regular ZIP archive of the application's `store` folder in the Backup folder. The archive name uses a Unix timestamp followed by `_backup.zip`.
- **Fixing Current Folder:** Preview and update stored `base_folder` paths when the application data has been moved to another application root. Review the preview before applying changes.

## BackupWithEncrypt

Open **BackupWithEncrypt** from Settings to create a password-protected ZIP archive.

### Backup scope

- **Source folder:** Folder to archive. It defaults to the application's `store` folder.
- **Backup Specific backend:** When unchecked, the selected source folder is backed up in full. When checked, select one or more backend profiles; only their related profile data is staged for the archive.
- **Select all / Select none:** Select or clear all backend profiles in the list.
- A specific-backend backup includes each selected backend's profile JSON, its configured backend base folder when that folder exists, and the Client profile JSON files associated with that backend. Files inside a copied backend folder are included recursively.
- At least one backend profile must be selected when **Backup Specific backend** is enabled.

### Archive and password options

- **Archive method:** Choose **7-Zip** or **WinRAR**. The corresponding executable must be installed or selected manually.
- **Executable path:** Automatically detects a common installation location when possible. Use **Browse** if the executable is not detected.
- **Password length:** Set the generated password length from 6 to 80 characters. The default is 16.
- **Uppercase / Lowercase / Use Number / Use Symbol:** Choose which character groups may appear in generated passwords. Changing an option regenerates the password immediately. If all four options are unchecked, **Use Number** is automatically enabled so the generator always has a character group.
- **Output password:** Shows the generated password. Use **Generate new** to create another password or **Copy** to copy it.
- **Password for encrypt:** The password actually used for the archive. It is initialized from the generated password and can be edited manually. **Show** toggles visibility.
- **SaveRecovery:** Saves the current Password for encrypt as a plain-text file in the configured Backup folder. The filename is based on the Unix timestamp and ends in `_recoverypass`. If that name already exists, a numeric suffix is added. This file is not encrypted; protect it from unauthorized access.
- **Open backup folder:** Opens the configured Backup folder in the system file manager.
- **Create encrypted ZIP backup:** Creates the archive in the Backup folder. The archive filename uses a Unix timestamp followed by `_backup.zip`.
- **Cancel:** Closes the dialog without creating the archive.

The encrypted archive uses AES-256 ZIP encryption. Open it with 7-Zip or WinRAR and enter the encryption password when prompted; the built-in Windows ZIP handler may not support this encryption mode. Keep the password safe. If it is lost and no recovery copy exists, the archive cannot be decrypted.

The password is passed to the selected archiver process. Avoid creating an encrypted backup while untrusted users or processes can inspect command-line arguments on the same computer. A `*_recoverypass` file contains the password in readable text; store it securely and do not include it in an untrusted backup or share it with the encrypted archive.

## Backend

The Backend panel stores server profiles. Create a profile before creating Client profiles for that server.

- Enter a profile name, server IP/host, WireGuard interface and listen port, server interface address, and SSH connection details.
- Configure SSH username, port, and optional SSH private-key authentication. **Priority Key** in Working controls whether SSH uses the selected private key; the Password field remains available for sudo commands.
- For WireGuard keys, choose the existing-key or generate-new-key mode. When using an existing pair, the public and private keys must match.
- Use the profile actions to create, edit, duplicate, delete, view information, open the backend folder, or open the profile in Working.
- **Check** can query the backend's public IPv4 address. The backend must already be connected in Working, and the lookup URL/tool must be configured in Settings.
- Deleting a Backend profile removes its profile record; its backend folder is retained.

## Working: SSH and WireGuard

1. Select a Backend profile. Check the IP/host, SSH port, username, password, and optional SSH private-key path.
2. Click **Connect** to establish SSH. Use **Disconnect** to close the session. Remeber about ssh_password , it need for the specific " sudo " command , without that you need root account and disable " use Sudo " option in backend profile
3. Click **LoadClient** to load the live WireGuard peer list. Connecting alone does not load peers.
4. Use the peer selection checkboxes and peer actions to refresh, export, add, or remove selected peers. Review the selected peers before making remote changes.
5. Use **Load config files** to inspect remote configuration files. Use the available file actions to view or download them.
6. Use **Generate server config** to generate the server configuration remotely. **Restart WireGuard** applies/restarts the configured interface; use it only after checking the configuration.
7. **SaveRunningConfig** saves the running configuration locally. **sshAuthen** opens the SSH public-key authentication workflow to append a selected public key to the remote user's `authorized_keys` file; existing entries are preserved.
8. **SSH Terminal** opens an interactive PTY terminal. It supports common Bash, Zsh, and Fish shell interaction and ANSI terminal rendering. It is a practical terminal, not a complete implementation of every xterm feature.
9. Use **Hide Logs / Show Logs** to collapse or restore the log panel.
10. "Remove Peer" need the peerlist checkbox , the highlight selected without checkbox will not getting remove

Controls that require an active SSH connection remain disabled until the connection is established. If the connection drops, reconnect before running remote actions.

## Client

The Client panel stores client profiles associated with Backend profiles.

- Select a Backend profile to filter the client list.
- Use **Load** to refresh the list, **New** to create a profile, **Edit** to modify the selected profile, and **Duplicate** to create a copy.
- **Delete** removes the selected profile and its associated client folder/key files after confirmation.
- **Enable / Disable** changes whether selected profiles are included by default in relevant generation operations.
- **Generate client config** creates client `.conf` files for the selected profiles, or for enabled profiles when none are selected.
- **Generate server config** creates local server configuration files for the relevant backend profile(s).
- **Fix client config** migrates selected client addresses and related AllowedIPs when changing a backend subnet. Select clients from one backend and review the proposed migration before confirming.
- Use the per-profile checkbox or **Select all profiles** to manage a group of profiles. The context menu and **Open base folder** action open a client's data folder.

### Single and Batch client creation

- **Single** mode creates one Client profile.
- **Batch** mode selects a backend, starting profile number, client address range, DNS, PersistentKeepalive seconds, and optional additional AllowedIPs. Review the generated previews and inheritance checkboxes before creating the batch.
- Each profile can generate its own WireGuard key pair when **Generate key pair on create** is enabled.
- Batch creation displays progress and refreshes the Client list after completion. Validate the requested address range and count before creating a large batch.
- AllowedIps_ForClient field which is the Client tunnel config is the "AllowedIPs" field of [Peer] ( which on client tunnel config file is backend server)

## Unity: Key Generator

Open **Key Generator** from the Unity panel.

- **Single** mode generates one WireGuard key pair. You can also enter a private key; the matching public key is derived automatically. Use Show/Hide and Copy controls as needed. **SaveCurrentPair** writes `client_private.key` and `client_public.key` into the selected output folder.
- **Multiple** mode generates the requested number of independent key pairs. It creates a timestamped batch folder, with one numbered subfolder per key pair. Each subfolder contains its own `client_private.key` and `client_public.key` files.
- Keep private-key files confidential. Do not send a private key to another user or device unless that device is the intended owner of the key.

## Data, backups, and recovery

- The application stores profile JSON files and related key/configuration files under the configured application folders. The default profile store is under `store` in the application's current working directory.
- A regular **Backup Setting** archive contains the `store` folder. **BackupWithEncrypt** can back up the full selected source folder or a selected subset of backend-related profile data.
- To restore, close the application, extract the backup with a compatible archive utility, and restore the files to the intended application data location. If the application was moved, use **Fixing Current Folder** to review and update stored paths.
- Keep at least one backup separate from the computer being managed. Test that an archive can be opened and that its contents are present before relying on it.
- Recovery-password files are plain text. Store them separately from the encrypted archive when possible, with access restricted to trusted users.

## Troubleshooting

- **Connect fails:** Verify the server address, SSH port, username, authentication method, firewall rules, and SSH service. Confirm that the selected SSH private-key file is readable and accepted by the server.
- **Working actions are disabled:** Connect to the selected backend first. Reconnect if the SSH session has disconnected.
- **No peers appear:** Click **LoadClient** after connecting and confirm that WireGuard is running on the selected interface.
- **Public IPv4 check fails:** Confirm the URL and `curl`/`wget` setting in Settings, and verify that the backend can reach the URL.
- **Encrypted backup cannot be created:** Confirm that the selected 7-Zip or WinRAR executable exists and that the Backup folder is writable. Use the matching archiver to open the resulting AES-256 ZIP.
- **Backup password is unavailable:** Check whether a corresponding `*_recoverypass` file was saved. If neither the password nor a recovery copy is available, the encrypted archive cannot be decrypted.
- **Profiles point to an old location:** Use **Fixing Current Folder**, inspect the proposed path changes, and apply them only when the preview is correct.

## Help files

The Help panel loads `help_en.md` or `help_vi.md` from the application's current working directory. Keep the relevant Markdown help file beside the application when using the Help panel. You can edit these files to customize the documentation.
