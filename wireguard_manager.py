from __future__ import annotations

import ast
import base64
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

import paramiko
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import x25519

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
    QStackedWidget, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget
)

APP_VERSION = "0.24-single-file"

class Settings:
    def __init__(self, file, output, client, backend,
                 url_for_public_ipv4_check="https://ifconfig.me",
                 public_ipv4_check_toolcommand="curl", backup_folder=None,
                 ui_style="Dark Mode", color_mode="Minimal"):
        self.file, self.output, self.client, self.backend = map(str, (file, output, client, backend))
        self.url_for_public_ipv4_check = str(url_for_public_ipv4_check or "https://ifconfig.me").strip()
        tool = str(public_ipv4_check_toolcommand or "curl").strip().lower()
        self.public_ipv4_check_toolcommand = tool if tool in ("curl", "wget") else "curl"
        self.backup_folder = str(backup_folder or (Path.cwd() / "backup"))
        self.ui_style = ui_style if ui_style in ("Dark Mode", "White Mode") else "Dark Mode"
        self.color_mode = color_mode if color_mode in (
            "Minimal", "Material", "Nord", "Dracula", "Solarized", "Ocean", "Forest",
            "Tokyo Night", "Catppuccin", "Gruvbox", "Everforest", "Monokai", "One Dark",
            "GitHub", "Rosé Pine", "Synthwave", "Cyberpunk", "Slate", "Mint", "Amber", "Crimson"
        ) else "Minimal"
        self.ensure()

    @classmethod
    def load(cls, file):
        file = Path(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        root = file.parent
        defaults = {
            "output": root / "output",
            "client": root / "client",
            "backend": root / "backend",
        }
        if file.exists():
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        else:
            data = {}
        return cls(file, data.get("output_folder", defaults["output"]),
                   data.get("client_folder", defaults["client"]),
                   data.get("backend_folder", defaults["backend"]),
                   data.get("UrlForPublicIpv4Check", "https://ifconfig.me"),
                   data.get("PublicIpv4CheckToolCommand", "curl"),
                   data.get("backup_folder", root.parent / "backup"),
                   data.get("ui_style", "Dark Mode"),
                   data.get("color_mode", "Minimal"))

    def ensure(self):
        for p in (self.output, self.client, self.backend):
            Path(p).expanduser().mkdir(parents=True, exist_ok=True)
        (Path(self.backend) / "profiles").mkdir(parents=True, exist_ok=True)
        (Path(self.client) / "profiles").mkdir(parents=True, exist_ok=True)

    def save(self):
        self.ensure()
        Path(self.file).write_text(json.dumps({
            "output_folder": self.output,
            "client_folder": self.client,
            "backend_folder": self.backend,
            "UrlForPublicIpv4Check": self.url_for_public_ipv4_check,
            "PublicIpv4CheckToolCommand": self.public_ipv4_check_toolcommand,
            "backup_folder": self.backup_folder,
            "ui_style": self.ui_style,
            "color_mode": self.color_mode
        }, indent=2), encoding="utf-8")


def slug(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(s)).strip("._") or "profile"

def folder_name(number, address):
    return f"{number}_{str(address).replace('.', '_').replace('/', '_').replace(':', '_')}"

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)

    def all(self):
        result = []
        for f in self.path.glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                d["_file"] = str(f)
                result.append(d)
            except Exception:
                pass
        return sorted(result, key=lambda x: (int(x.get("number", 0)), x.get("name", "").lower()))

    def next_number(self, backend_id=None):
        items = self.all()
        if backend_id:
            items = [x for x in items if x.get("backend_profile_id") == backend_id]
        return max([int(x.get("number", 0)) for x in items] + [0]) + 1

    def save(self, data):
        d = dict(data)
        d.pop("_file", None)
        d.setdefault("id", str(uuid.uuid4()))
        f = self.path / (slug(d["id"]) + ".json")
        f.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
        return f

    def delete(self, data):
        f = data.get("_file")
        if f:
            p = Path(f).resolve()
            if p.parent == self.path.resolve():
                p.unlink(missing_ok=True)

    def get(self, ident):
        return next((x for x in self.all() if x.get("id") == ident), None)


def generate_keypair():
    key = x25519.X25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(private).decode(), base64.b64encode(public).decode()

def public_from_private(private_key):
    raw = base64.b64decode(private_key.strip())
    key = x25519.X25519PrivateKey.from_private_bytes(raw)
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(public).decode()


def write_secret(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(value.strip() + "\n", encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass

def read_secret(path):
    return Path(path).read_text(encoding="utf-8").strip()


def migrate_list(value, old_cidr, new_cidr):
    old = ipaddress.ip_network(old_cidr, strict=False)
    new = ipaddress.ip_network(new_cidr, strict=False)
    result = []
    for raw in value.split(","):
        item = raw.strip()
        try:
            interface = ipaddress.ip_interface(item)
        except ValueError:
            try:
                network = ipaddress.ip_network(item, strict=False)
                if network.version == old.version and network.subnet_of(old):
                    result.append(str(new))
                else:
                    result.append(item)
                continue
            except ValueError:
                result.append(item)
                continue
        if interface.version == old.version and interface.ip in old:
            offset = int(interface.ip) - int(old.network_address)
            if offset >= new.num_addresses:
                raise ValueError(f"{item} does not fit in {new}")
            ip = ipaddress.ip_address(int(new.network_address) + offset)
            result.append(f"{ip}/{interface.network.prefixlen}")
        else:
            result.append(item)
    return ", ".join(result)

def duplicate_ip(candidate, profiles):
    target = ipaddress.ip_interface(candidate).ip
    for profile in profiles:
        try:
            if ipaddress.ip_interface(profile.get("address_client", "")).ip == target:
                return profile.get("name", "another profile")
        except ValueError:
            continue
    return None


def server_config(backend, clients, private_key):
    lines = [
        "[Interface]",
        f"Address = {backend.get('address', '192.168.192.1/24')}",
        f"SaveConfig = {'true' if backend.get('save_config', True) else 'false'}",
        f"PostUp = iptables -A FORWARD -i %i -j ACCEPT; iptables -t nat -A POSTROUTING -o {backend.get('ethernet_interface', 'wlan0')} -j MASQUERADE",
        f"PostDown = iptables -D FORWARD -i %i -j ACCEPT; iptables -t nat -D POSTROUTING -o {backend.get('ethernet_interface', 'wlan0')} -j MASQUERADE",
        f"ListenPort = {backend.get('listen_port', 51820)}",
        f"PrivateKey = {private_key}",
    ]
    for c in clients:
        if c.get("enabled", True) and c.get("client_public_key") and c.get("allowed_ips_on_server"):
            lines += ["", "[Peer]", f"PublicKey = {c['client_public_key']}",
                      f"AllowedIPs = {c['allowed_ips_on_server']}"]
    return "\n".join(lines) + "\n"

def client_config(client, server_public_key, endpoint):
    lines = ["[Interface]", f"PrivateKey = {client.get('client_private_key', '')}",
             f"Address = {client.get('address_client', '')}"]
    if client.get("use_dns"):
        lines.append(f"DNS = {client.get('dns', '8.8.8.8, 8.8.4.4')}")
    lines += ["", "[Peer]", f"PublicKey = {server_public_key}",
              f"AllowedIPs = {client.get('allowed_ips_for_client', '')}",
              f"Endpoint = {endpoint}"]
    if client.get("persistent_keepalive"):
        lines.append(f"PersistentKeepalive = {client.get('persistent_keepalive_seconds', 60)}")
    return "\n".join(lines) + "\n"


class SSH:
    def __init__(self):
        self.client = None
        self.lock = threading.RLock()

    @property
    def connected(self):
        try:
            t = self.client.get_transport() if self.client else None
            return bool(t and t.is_active())
        except Exception:
            return False

    def connect(self, host, port, user, password="", key_file=""):
        self.disconnect()
        c = paramiko.SSHClient()
        c.load_system_host_keys()
        known = Path.home() / ".ssh" / "known_hosts"
        if known.exists():
            c.load_host_keys(str(known))
        c.set_missing_host_key_policy(paramiko.RejectPolicy())
        args = dict(hostname=host, port=int(port), username=user, timeout=15,
                    banner_timeout=15, auth_timeout=15, allow_agent=True,
                    look_for_keys=not bool(password or key_file))
        if password:
            args["password"] = password
        if key_file:
            args["key_filename"] = str(Path(key_file).expanduser())
        try:
            c.connect(**args)
            transport = c.get_transport()
            if transport:
                transport.set_keepalive(30)
            self.client = c
        except Exception:
            c.close()
            raise

    def run(self, command, sudo=False, password="", timeout=45):
        """Run one remote command while draining stdout and stderr together.

        Paramiko's file-object read() calls can block when the other stream fills
        the SSH channel window. Reading both streams from the channel avoids that
        deadlock and gives useful sudo/remote-command diagnostics.
        """
        with self.lock:
            if not self.connected:
                raise RuntimeError("SSH is disconnected. Reconnect before running remote commands.")

            if sudo:
                command = "sudo -S -p '' -- sh -c " + shlex.quote(command)

            channel = None
            try:
                transport = self.client.get_transport()
                if not transport or not transport.is_active():
                    raise ConnectionError("SSH transport is no longer active.")

                channel = transport.open_session(timeout=15)
                channel.settimeout(1.0)
                channel.exec_command(command)

                if sudo:
                    channel.sendall((password or "") + "\n")
                    channel.shutdown_write()

                stdout_chunks = []
                stderr_chunks = []
                deadline = time.monotonic() + timeout
                while True:
                    received = False
                    while channel.recv_ready():
                        data = channel.recv(65536)
                        if not data:
                            break
                        stdout_chunks.append(data)
                        received = True
                    while channel.recv_stderr_ready():
                        data = channel.recv_stderr(65536)
                        if not data:
                            break
                        stderr_chunks.append(data)
                        received = True

                    if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                        break
                    if time.monotonic() >= deadline:
                        channel.close()
                        raise TimeoutError(f"Remote command timed out after {timeout} seconds: {command}")
                    if not received:
                        time.sleep(0.02)

                code = channel.recv_exit_status()
                out = b"".join(stdout_chunks).decode(errors="replace")
                err = b"".join(stderr_chunks).decode(errors="replace")
                return out, err, code
            except Exception as exc:
                transport = self.client.get_transport() if self.client else None
                if not transport or not transport.is_active():
                    self.disconnect()
                detail = str(exc).strip() or repr(exc) or type(exc).__name__
                raise RuntimeError(f"Remote SSH command failed ({type(exc).__name__}): {detail}") from exc
            finally:
                if channel is not None:
                    channel.close()

    def listdir(self, folder):
        s = self.client.open_sftp()
        try:
            return sorted(s.listdir(folder))
        finally:
            s.close()

    def download(self, remote, local):
        Path(local).parent.mkdir(parents=True, exist_ok=True)
        s = self.client.open_sftp()
        try:
            s.get(remote, local)
        finally:
            s.close()

    def upload(self, local, remote, mode=0o600):
        s = self.client.open_sftp()
        try:
            s.put(local, remote)
            s.chmod(remote, mode)
        finally:
            s.close()

    def disconnect(self):
        if self.client:
            self.client.close()
        self.client = None


class RecordDialog(QDialog):
    def __init__(self, title, fields, data=None, checks=None, parent=None,
                 paired_fields=None, checks_columns=1):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(700, 760)
        data = data or {}
        paired_fields = paired_fields or {}
        layout = QVBoxLayout(self)
        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(8)
        self.form = form
        self.field_rows = {}
        self.edits = {}
        consumed = set()
        for key, label, default in fields:
            if key in consumed:
                continue
            if key in paired_fields:
                other_key, other_label = paired_fields[key]
                other = next((item for item in fields if item[0] == other_key), None)
                if other is None:
                    raise ValueError(f"Paired field not found: {other_key}")
                other_default = other[2]
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setSpacing(6)
                first_edit = QLineEdit(str(data.get(key, default)))
                second_edit = QLineEdit(str(data.get(other_key, other_default)))
                second_edit.setFixedWidth(112)
                row_layout.addWidget(QLabel(label))
                row_layout.addWidget(first_edit, 1)
                row_layout.addWidget(QLabel(other_label))
                row_layout.addWidget(second_edit)
                self.edits[key] = first_edit
                self.edits[other_key] = second_edit
                self.field_rows[key] = row
                self.field_rows[other_key] = row
                consumed.add(other_key)
                form.addRow("Network", row)
                continue

            if key == "description":
                edit = QTextEdit()
                edit.setPlainText(str(data.get(key, default)))
                edit.setFixedHeight(64)
                edit.document().setDocumentMargin(4)
            else:
                edit = QLineEdit(str(data.get(key, default)))
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(4)
            row_layout.addWidget(edit, 1)

            if key == "pubkey_ssh_input":
                browse = QPushButton("Browse…")
                browse.setToolTip("Select an SSH private-key file")
                browse.clicked.connect(lambda checked=False, target=edit: self.pick_file(target))
                row_layout.addWidget(browse)

            if "key" in key.lower():
                copy_button = QPushButton("Copy")
                copy_button.setToolTip(f"Copy {label} to clipboard")
                copy_button.setFixedWidth(58)
                copy_button.clicked.connect(
                    lambda checked=False, target=edit: QApplication.clipboard().setText(target.text())
                )
                row_layout.addWidget(copy_button)

            if "private_key" in key or "password" in key:
                edit.setEchoMode(QLineEdit.EchoMode.Password)
                eye = QPushButton("👁")
                eye.setFixedWidth(38)
                eye.setCheckable(True)
                eye.setToolTip("Show or hide this value")
                eye.toggled.connect(lambda visible, target=edit, button=eye: self.toggle_secret(target, button, visible))
                row_layout.addWidget(eye)

            self.edits[key] = edit
            self.field_rows[key] = row
            form.addRow(label, row)
        # Keep the form at its natural height. Without a top-aligned wrapper,
        # Qt can distribute the dialog's spare vertical space between form rows,
        # leaving the Description editor visually detached from adjacent fields.
        layout.addWidget(form_widget, 0, Qt.AlignmentFlag.AlignTop)
        self.checks = {}
        checks = list(checks or [])
        if checks_columns > 1:
            from PySide6.QtWidgets import QGridLayout
            check_layout = QGridLayout()
            check_layout.setHorizontalSpacing(24)
            check_layout.setVerticalSpacing(8)
            for index, (key, label, default) in enumerate(checks):
                cb = QCheckBox(label)
                cb.setChecked(bool(data.get(key, default)))
                self.checks[key] = cb
                check_layout.addWidget(cb, index // checks_columns, index % checks_columns)
            layout.addLayout(check_layout)
        else:
            for key, label, default in checks:
                cb = QCheckBox(label)
                cb.setChecked(bool(data.get(key, default)))
                self.checks[key] = cb
                layout.addWidget(cb)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add_field_button(self, key, button):
        row = self.field_rows.get(key)
        if row is None:
            return
        row.layout().addWidget(button)

    @staticmethod
    def pick_file(edit):
        start = edit.text().strip() or str(Path.home() / ".ssh")
        path, _ = QFileDialog.getOpenFileName(
            edit.window(), "Select SSH private-key file", start,
            "SSH private keys (*);;All files (*)")
        if path:
            edit.setText(path)

    @staticmethod
    def toggle_secret(edit, button, visible):
        edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        button.setToolTip("Hide value" if visible else "Show value")

    def values(self):
        d = {k: (v.toPlainText() if isinstance(v, QTextEdit) else v.text()).strip()
             for k, v in self.edits.items()}
        d.update({k: v.isChecked() for k, v in self.checks.items()})
        return d


class VTTerminalWidget(QWidget):
    """Small xterm-style terminal surface with ANSI/VT screen and keyboard handling."""
    BASIC = [
        (0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16),
        (36, 114, 200), (188, 63, 188), (17, 168, 205), (229, 229, 229),
        (102, 102, 102), (241, 76, 76), (35, 209, 139), (245, 245, 67),
        (59, 142, 234), (214, 112, 214), (41, 184, 219), (255, 255, 255),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(480, 260)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.font = QFont("Consolas")
        self.font.setStyleHint(QFont.StyleHint.Monospace)
        self.font.setPointSize(10)
        self.metrics = QFontMetrics(self.font)
        self.cell_w = max(1, self.metrics.horizontalAdvance("M"))
        self.cell_h = max(1, self.metrics.height())
        self.cols, self.rows = 120, 36
        self.cells = []
        self.cursor_x = self.cursor_y = 0
        self.saved_cursor = (0, 0)
        self.fg, self.bg = 7, 0
        self.bold = False
        self.inverse = False
        self.cursor_visible = True
        self.wrap = True
        self.parser_state = "normal"
        self.escape_buffer = ""
        self.osc_esc = False
        self.scroll_top, self.scroll_bottom = 0, self.rows - 1
        self.alternate = False
        self.primary_snapshot = None
        self._new_screen(self.cols, self.rows)
        self.setStyleSheet("background: #000000;")

    def _blank(self):
        return [(" ", self.fg, self.bg, self.bold, self.inverse) for _ in range(self.cols)]

    def _new_screen(self, cols, rows):
        self.cols, self.rows = max(20, cols), max(5, rows)
        self.cells = [[(" ", 7, 0, False, False) for _ in range(self.cols)] for _ in range(self.rows)]
        self.cursor_x = self.cursor_y = 0
        self.scroll_top, self.scroll_bottom = 0, self.rows - 1

    def terminal_size(self):
        cols = max(20, self.width() // self.cell_w)
        rows = max(5, self.height() // self.cell_h)
        return cols, rows

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cols, rows = self.terminal_size()
        if (cols, rows) != (self.cols, self.rows):
            old = self.cells
            old_rows, old_cols = self.rows, self.cols
            self.cols, self.rows = cols, rows
            self.cells = [[(" ", 7, 0, False, False) for _ in range(cols)] for _ in range(rows)]
            for y in range(min(old_rows, rows)):
                for x in range(min(old_cols, cols)):
                    self.cells[y][x] = old[y][x]
            self.cursor_x = min(self.cursor_x, cols - 1)
            self.cursor_y = min(self.cursor_y, rows - 1)
            self.scroll_top, self.scroll_bottom = 0, rows - 1
            self.parent().terminal_resized(cols, rows) if hasattr(self.parent(), "terminal_resized") else None
            self.update()

    def _scroll_up(self, count=1):
        for _ in range(max(1, count)):
            self.cells.pop(self.scroll_top)
            self.cells.insert(self.scroll_bottom, self._blank())

    def _scroll_down(self, count=1):
        for _ in range(max(1, count)):
            self.cells.pop(self.scroll_bottom)
            self.cells.insert(self.scroll_top, self._blank())

    def _linefeed(self):
        if self.cursor_y == self.scroll_bottom:
            self._scroll_up()
        else:
            self.cursor_y = min(self.rows - 1, self.cursor_y + 1)

    def _put(self, ch):
        if ch == "\u0000":
            return
        if ch == "\n":
            self._linefeed(); return
        if ch == "\r":
            self.cursor_x = 0; return
        if ch == "\b":
            self.cursor_x = max(0, self.cursor_x - 1); return
        if ch == "\t":
            self.cursor_x = min(self.cols - 1, ((self.cursor_x // 8) + 1) * 8); return
        if ord(ch) < 32 or ord(ch) == 127:
            return
        if self.cursor_x >= self.cols:
            if self.wrap:
                self.cursor_x = 0
                self._linefeed()
            else:
                self.cursor_x = self.cols - 1
        self.cells[self.cursor_y][self.cursor_x] = (ch, self.fg, self.bg, self.bold, self.inverse)
        self.cursor_x += 1

    def feed(self, text):
        for ch in text:
            state = self.parser_state
            if state == "normal":
                if ch == "\x1b": self.parser_state = "esc"
                else: self._put(ch)
            elif state == "esc":
                if ch == "[": self.parser_state = "csi"; self.escape_buffer = ""
                elif ch == "]": self.parser_state = "osc"; self.escape_buffer = ""
                elif ch == "7": self.saved_cursor = (self.cursor_x, self.cursor_y); self.parser_state = "normal"
                elif ch == "8": self.cursor_x, self.cursor_y = self.saved_cursor; self.parser_state = "normal"
                elif ch == "D": self._linefeed(); self.parser_state = "normal"
                elif ch == "M":
                    if self.cursor_y == self.scroll_top: self._scroll_down()
                    else: self.cursor_y = max(0, self.cursor_y - 1)
                    self.parser_state = "normal"
                elif ch == "E": self.cursor_x = 0; self._linefeed(); self.parser_state = "normal"
                elif ch == "c": self.fg, self.bg, self.bold, self.inverse = 7, 0, False, False; self._new_screen(self.cols, self.rows); self.parser_state = "normal"
                elif ch in "=>()#": self.parser_state = "esc_ignore"
                else: self.parser_state = "normal"
            elif state == "esc_ignore":
                self.parser_state = "normal"
            elif state == "osc":
                if ch == "\x07": self.parser_state = "normal"
                elif ch == "\x1b": self.parser_state = "osc_esc"
            elif state == "osc_esc":
                self.parser_state = "normal" if ch == "\\" else "osc"
            elif state == "csi":
                if "@" <= ch <= "~":
                    self._csi(self.escape_buffer, ch)
                    self.parser_state = "normal"
                elif len(self.escape_buffer) < 128:
                    self.escape_buffer += ch
        self.update()

    def _csi(self, params_text, final):
        private = params_text.startswith("?")
        raw = params_text[1:] if private else params_text
        try:
            params = [int(x) if x else 0 for x in raw.split(";")] if raw else [0]
        except ValueError:
            params = [0]
        n = params[0] or 1
        if private:
            if final == "h" and 1049 in params:
                if not self.alternate:
                    self.primary_snapshot = (self.cells, self.cursor_x, self.cursor_y)
                    self._new_screen(self.cols, self.rows); self.alternate = True
            elif final == "l" and 1049 in params and self.alternate:
                if self.primary_snapshot:
                    self.cells, self.cursor_x, self.cursor_y = self.primary_snapshot
                self.primary_snapshot = None; self.alternate = False
            elif final in "hl" and 25 in params:
                self.cursor_visible = final == "h"
            return
        if final in "Hf":
            self.cursor_y = min(self.rows - 1, max(0, (params[0] or 1) - 1))
            self.cursor_x = min(self.cols - 1, max(0, (params[1] if len(params) > 1 and params[1] else 1) - 1))
        elif final == "A": self.cursor_y = max(0, self.cursor_y - n)
        elif final == "B": self.cursor_y = min(self.rows - 1, self.cursor_y + n)
        elif final == "C": self.cursor_x = min(self.cols - 1, self.cursor_x + n)
        elif final == "D": self.cursor_x = max(0, self.cursor_x - n)
        elif final == "E": self.cursor_y = min(self.rows - 1, self.cursor_y + n); self.cursor_x = 0
        elif final == "F": self.cursor_y = max(0, self.cursor_y - n); self.cursor_x = 0
        elif final == "G": self.cursor_x = min(self.cols - 1, max(0, n - 1))
        elif final == "d": self.cursor_y = min(self.rows - 1, max(0, n - 1))
        elif final == "J":
            mode = params[0]
            if mode == 2 or mode == 3:
                self.cells = [self._blank() for _ in range(self.rows)]
            elif mode == 0:
                for x in range(self.cursor_x, self.cols): self.cells[self.cursor_y][x] = (" ", 7, 0, False, False)
                for y in range(self.cursor_y + 1, self.rows): self.cells[y] = self._blank()
            elif mode == 1:
                for y in range(0, self.cursor_y): self.cells[y] = self._blank()
                for x in range(0, self.cursor_x + 1): self.cells[self.cursor_y][x] = (" ", 7, 0, False, False)
        elif final == "K":
            mode = params[0]
            a, b = (0, self.cursor_x + 1) if mode == 1 else (self.cursor_x, self.cols) if mode == 0 else (0, self.cols)
            for x in range(a, b): self.cells[self.cursor_y][x] = (" ", 7, 0, False, False)
        elif final == "m": self._sgr(params)
        elif final == "r":
            self.scroll_top = max(0, min(self.rows - 1, (params[0] or 1) - 1))
            self.scroll_bottom = max(self.scroll_top, min(self.rows - 1, (params[1] if len(params) > 1 and params[1] else self.rows) - 1))
            self.cursor_x = self.cursor_y = 0
        elif final == "s": self.saved_cursor = (self.cursor_x, self.cursor_y)
        elif final == "u": self.cursor_x, self.cursor_y = self.saved_cursor
        elif final == "S": self._scroll_up(n)
        elif final == "T": self._scroll_down(n)
        elif final == "@":
            row = self.cells[self.cursor_y]
            for _ in range(n): row.insert(self.cursor_x, (" ", 7, 0, False, False)); row.pop()
        elif final == "P":
            row = self.cells[self.cursor_y]
            for _ in range(n): row.pop(self.cursor_x); row.append((" ", 7, 0, False, False))
        elif final == "X":
            for x in range(self.cursor_x, min(self.cols, self.cursor_x + n)): self.cells[self.cursor_y][x] = (" ", 7, 0, False, False)
        elif final == "h" and 7 in params: self.wrap = True
        elif final == "l" and 7 in params: self.wrap = False

    def _sgr(self, params):
        i = 0
        while i < len(params):
            p = params[i]
            if p == 0: self.fg, self.bg, self.bold, self.inverse = 7, 0, False, False
            elif p == 1: self.bold = True
            elif p == 22: self.bold = False
            elif p == 7: self.inverse = True
            elif p == 27: self.inverse = False
            elif 30 <= p <= 37: self.fg = p - 30
            elif 90 <= p <= 97: self.fg = p - 90 + 8
            elif p == 39: self.fg = 7
            elif 40 <= p <= 47: self.bg = p - 40
            elif 100 <= p <= 107: self.bg = p - 100 + 8
            elif p == 49: self.bg = 0
            elif p in (38, 48) and i + 2 < len(params) and params[i + 1] == 5:
                if p == 38: self.fg = max(0, min(255, params[i + 2]))
                else: self.bg = max(0, min(255, params[i + 2]))
                i += 2
            elif p in (38, 48) and i + 4 < len(params) and params[i + 1] == 2:
                color = tuple(max(0, min(255, x)) for x in params[i + 2:i + 5])
                value = ("rgb", color)
                if p == 38: self.fg = value
                else: self.bg = value
                i += 4
            i += 1

    @classmethod
    def _color(cls, value):
        if isinstance(value, tuple) and value and value[0] == "rgb":
            return QColor(*value[1])
        if value < 16:
            return QColor(*cls.BASIC[value])
        if value < 232:
            v = value - 16
            r, g, b = v // 36, (v % 36) // 6, v % 6
            levels = [0, 95, 135, 175, 215, 255]
            return QColor(levels[r], levels[g], levels[b])
        gray = 8 + (value - 232) * 10
        return QColor(gray, gray, gray)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        painter.setFont(self.font)
        for y, row in enumerate(self.cells):
            x = 0
            while x < self.cols:
                ch, fg, bg, bold, inverse = row[x]
                if inverse: fg, bg = bg, fg
                if bg != 0:
                    painter.fillRect(x * self.cell_w, y * self.cell_h, self.cell_w, self.cell_h, self._color(bg))
                painter.setPen(self._color(fg))
                font = QFont(self.font); font.setBold(bool(bold)); painter.setFont(font)
                painter.drawText(x * self.cell_w, y * self.cell_h + self.metrics.ascent(), ch)
                x += 1
        if self.cursor_visible and self.hasFocus():
            painter.fillRect(self.cursor_x * self.cell_w, self.cursor_y * self.cell_h + self.cell_h - 2,
                             self.cell_w, 2, QColor(220, 220, 220))
        painter.end()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        seq = {
            Qt.Key.Key_Return: b"\r", Qt.Key.Key_Enter: b"\r", Qt.Key.Key_Backspace: b"\x7f",
            Qt.Key.Key_Tab: b"\t", Qt.Key.Key_Backtab: b"\x1b[Z", Qt.Key.Key_Escape: b"\x1b",
            Qt.Key.Key_Up: b"\x1b[A", Qt.Key.Key_Down: b"\x1b[B", Qt.Key.Key_Right: b"\x1b[C",
            Qt.Key.Key_Left: b"\x1b[D", Qt.Key.Key_Home: b"\x1b[H", Qt.Key.Key_End: b"\x1b[F",
            Qt.Key.Key_Delete: b"\x1b[3~", Qt.Key.Key_Insert: b"\x1b[2~", Qt.Key.Key_PageUp: b"\x1b[5~",
            Qt.Key.Key_PageDown: b"\x1b[6~", Qt.Key.Key_F1: b"\x1bOP", Qt.Key.Key_F2: b"\x1bOQ",
            Qt.Key.Key_F3: b"\x1bOR", Qt.Key.Key_F4: b"\x1bOS", Qt.Key.Key_F5: b"\x1b[15~",
            Qt.Key.Key_F6: b"\x1b[17~", Qt.Key.Key_F7: b"\x1b[18~", Qt.Key.Key_F8: b"\x1b[19~",
            Qt.Key.Key_F9: b"\x1b[20~", Qt.Key.Key_F10: b"\x1b[21~", Qt.Key.Key_F11: b"\x1b[23~",
            Qt.Key.Key_F12: b"\x1b[24~",
        }
        data = seq.get(key)
        if ctrl and Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            data = bytes([key - Qt.Key.Key_A + 1])
        elif data is None and event.text() and not ctrl:
            data = event.text().encode("utf-8")
        if data and alt:
            data = b"\x1b" + data
        if data:
            self.send_bytes(data)
            event.accept()
        else:
            super().keyPressEvent(event)

    def send_bytes(self, data):
        dialog = self.window()
        if hasattr(dialog, "send_terminal_data"):
            dialog.send_terminal_data(data)


class SSHTerminalDialog(QDialog):
    """Interactive PTY SSH terminal with basic xterm-256color ANSI rendering."""
    def __init__(self, host, port, username, password="", key_file="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"SSH Terminal — {username}@{host}:{port}")
        self.resize(1050, 700)
        self.client = None
        self.channel = None
        self._closing = False
        self.terminal = VTTerminalWidget(self)
        self.status = QLabel("Connecting…")
        self.close_button = QPushButton("Close")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self.terminal, 1)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(QLabel("Shell: remote login shell (Bash / Zsh / Fish)"))
        footer.addWidget(self.close_button)
        layout.addLayout(footer)
        self.close_button.clicked.connect(self.close)
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self.read_output)
        try:
            client = paramiko.SSHClient()
            client.load_system_host_keys()
            known = Path.home() / ".ssh" / "known_hosts"
            if known.exists():
                client.load_host_keys(str(known))
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            args = dict(hostname=host, port=int(port), username=username, timeout=15,
                        banner_timeout=15, auth_timeout=15, allow_agent=False, look_for_keys=False)
            if key_file:
                args["key_filename"] = str(Path(key_file).expanduser())
            else:
                args["password"] = password
            client.connect(**args)
            transport = client.get_transport()
            if transport:
                transport.set_keepalive(30)
            self.client = client
            cols, rows = self.terminal.terminal_size()
            self.channel = client.invoke_shell(term="xterm-256color", width=cols, height=rows)
            self.channel.settimeout(0.0)
            self.status.setText(f"Connected · {host}:{port} · {cols}×{rows} · xterm-256color")
            self.timer.start()
            self.terminal.setFocus()
            QTimer.singleShot(100, lambda: self.terminal.send_bytes(b""))
        except Exception:
            if self.client:
                self.client.close()
            raise

    def send_terminal_data(self, data):
        if not self.channel or self.channel.closed or not data:
            return
        try:
            self.channel.sendall(data)
        except Exception as exc:
            self.status.setText(f"Send error: {exc}")

    def terminal_resized(self, cols, rows):
        if self.channel and not self.channel.closed:
            try:
                self.channel.resize_pty(width=cols, height=rows)
                self.status.setText(f"Connected · {cols}×{rows} · xterm-256color")
            except Exception as exc:
                self.status.setText(f"PTY resize error: {exc}")

    def read_output(self):
        if not self.channel or self.channel.closed:
            self.timer.stop()
            return
        try:
            changed = False
            while self.channel.recv_ready():
                data = self.channel.recv(65536)
                if not data:
                    break
                self.terminal.feed(data.decode("utf-8", errors="replace"))
                changed = True
            if self.channel.exit_status_ready():
                self.status.setText("Remote shell exited")
                self.timer.stop()
        except Exception as exc:
            self.status.setText(f"SSH receive error: {exc}")
            self.timer.stop()

    def closeEvent(self, event):
        self.timer.stop()
        try:
            if self.channel:
                self.channel.close()
            if self.client:
                self.client.close()
        finally:
            super().closeEvent(event)


class MainWindow(QMainWindow):
    NAV = ["Setting", "Backend", "Working", "Client", "Unity"]

    def __init__(self, settings: Settings):
        super().__init__()
        self.settings = settings
        self.ssh = SSH()
        self.current_backend = None
        self.sudo_password = ""
        self.interface = "wg0"
        self.setWindowTitle("WireGuard Manager")
        self.resize(1320, 850)
        self.build()
        self.apply_visual_style()
        self.refresh_all()

    def bs(self):
        return Store(Path(self.settings.backend) / "profiles")

    def cs(self):
        return Store(Path(self.settings.client) / "profiles")

    def backend_folder(self, b):
        p = Path(self.settings.backend) / folder_name(b.get("number", 1), b.get("backend_ip", "unknown"))
        p.mkdir(parents=True, exist_ok=True)
        return p

    def client_folder(self, c, b=None):
        b = b or self.bs().get(c["backend_profile_id"])
        if not b:
            raise ValueError("Client's backend profile is missing.")
        p = self.backend_folder(b) / folder_name(c.get("number", 1), c.get("address_client", "unknown"))
        p.mkdir(parents=True, exist_ok=True)
        return p

    def build(self):
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(190)
        nav = QVBoxLayout(self.sidebar)
        nav.addWidget(QLabel("<h2>WireGuard<br>Manager</h2>"))
        self.nav_buttons = []
        for i, name in enumerate(self.NAV):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False, n=i: self.goto(n))
            nav.addWidget(btn)
            self.nav_buttons.append(btn)
        nav.addStretch()
        hide_sidebar = QPushButton("‹ Hide sidebar")
        hide_sidebar.clicked.connect(self.hide_sidebar)
        nav.addWidget(hide_sidebar)
        self.show_sidebar_button = QPushButton("☰")
        self.show_sidebar_button.setToolTip("Show navigation sidebar")
        self.show_sidebar_button.setFixedWidth(30)
        self.show_sidebar_button.clicked.connect(self.show_sidebar)
        self.show_sidebar_button.hide()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.page_settings())
        self.stack.addWidget(self.page_backend())
        self.stack.addWidget(self.page_working())
        self.stack.addWidget(self.page_client())
        self.stack.addWidget(self.page_unity())
        root.addWidget(self.show_sidebar_button)
        root.addWidget(self.sidebar)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.goto(1)
        self.statusBar().showMessage("Ready")

    def hide_sidebar(self):
        self.sidebar.hide()
        self.show_sidebar_button.show()

    def show_sidebar(self):
        self.show_sidebar_button.hide()
        self.sidebar.show()

    def goto(self, index):
        self.stack.setCurrentIndex(index)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)

    def page_settings(self):
        p = QWidget()
        v = QVBoxLayout(p)
        v.addWidget(QLabel("Settings"))
        form = QFormLayout()
        self.setting_edits = {}
        for key, label, val in [("output", "Output folder", self.settings.output),
                                ("client", "Client folder", self.settings.client),
                                ("backend", "Backend folder", self.settings.backend)]:
            e = QLineEdit(val)
            self.setting_edits[key] = e
            row = QWidget()
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0)
            b = QPushButton("Browse")
            b.clicked.connect(lambda _, edit=e: self.pick_folder(edit))
            use_current = QPushButton("UseCurrent")
            use_current.clicked.connect(
                lambda _, edit=e, folder=key: self.set_current_store_folder(edit, folder)
            )
            h.addWidget(e, 1); h.addWidget(b); h.addWidget(use_current)
            form.addRow(label, row)
        url_edit = QLineEdit(self.settings.url_for_public_ipv4_check)
        self.setting_edits["url_for_public_ipv4_check"] = url_edit
        tool_combo = QComboBox()
        tool_combo.addItem("curl", "curl")
        tool_combo.addItem("wget", "wget")
        tool_combo.setCurrentIndex(max(0, tool_combo.findData(self.settings.public_ipv4_check_toolcommand)))
        self.setting_toolcommand = tool_combo
        tool_row = QWidget(); tool_layout = QHBoxLayout(tool_row)
        tool_layout.setContentsMargins(0, 0, 0, 0)
        tool_layout.addWidget(url_edit, 1)
        tool_layout.addWidget(QLabel("Tool command"))
        tool_layout.addWidget(tool_combo)
        form.addRow("UrlForPublicIpv4Check", tool_row)
        backup_edit = QLineEdit(self.settings.backup_folder)
        self.setting_edits["backup_folder"] = backup_edit
        backup_row = QWidget(); backup_layout = QHBoxLayout(backup_row)
        backup_layout.setContentsMargins(0, 0, 0, 0)
        backup_browse = QPushButton("Browse")
        backup_browse.clicked.connect(lambda: self.pick_folder(backup_edit))
        backup_current = QPushButton("UseCurrent")
        backup_current.clicked.connect(lambda: self.set_current_store_folder(backup_edit, "backup"))
        backup_layout.addWidget(backup_edit, 1); backup_layout.addWidget(backup_browse); backup_layout.addWidget(backup_current)
        form.addRow("Backup folder", backup_row)
        v.addLayout(form)

        visual_block = QFrame()
        visual_block.setObjectName("visualStyleBlock")
        visual_layout = QVBoxLayout(visual_block)
        visual_layout.setContentsMargins(12, 10, 12, 12)
        visual_layout.setSpacing(8)
        visual_title = QLabel("Visual style setting")
        visual_title.setObjectName("sectionTitle")
        visual_layout.addWidget(visual_title)

        visual_form = QFormLayout()
        visual_form.setContentsMargins(0, 0, 0, 0)
        visual_form.setHorizontalSpacing(12)
        visual_form.setVerticalSpacing(8)

        self.ui_style_combo = QComboBox()
        self.ui_style_combo.addItems(["Dark Mode", "White Mode"])
        self.ui_style_combo.setCurrentText(self.settings.ui_style)
        self.ui_style_combo.currentTextChanged.connect(self.preview_visual_style)
        visual_form.addRow("UI style", self.ui_style_combo)

        self.color_mode_combo = QComboBox()
        self.color_mode_combo.addItems([
            "Minimal", "Material", "Nord", "Dracula", "Solarized", "Ocean", "Forest",
            "Tokyo Night", "Catppuccin", "Gruvbox", "Everforest", "Monokai", "One Dark",
            "GitHub", "Rosé Pine", "Synthwave", "Cyberpunk", "Slate", "Mint", "Amber", "Crimson"
        ])
        self.color_mode_combo.setCurrentText(self.settings.color_mode)
        self.color_mode_combo.currentTextChanged.connect(self.preview_visual_style)
        visual_form.addRow("Color mode", self.color_mode_combo)
        visual_layout.addLayout(visual_form)
        self.version_indicator = QLabel(f"Application version: {APP_VERSION}")
        self.version_indicator.setObjectName("versionIndicator")
        visual_layout.addWidget(self.version_indicator)
        v.addWidget(visual_block)

        actions = QHBoxLayout()
        backup_button = QPushButton("Backup Setting")
        backup_button.clicked.connect(self.backup_setting)
        fix_button = QPushButton("Fixing Current Folder")
        fix_button.clicked.connect(self.fixing_current_folder)
        save = QPushButton("Save configuration")
        save.clicked.connect(self.save_settings)
        actions.addWidget(backup_button); actions.addWidget(fix_button); actions.addWidget(save)
        v.addLayout(actions); v.addStretch()
        return p

    def preview_visual_style(self, *_):
        if hasattr(self, "ui_style_combo") and hasattr(self, "color_mode_combo"):
            self.settings.ui_style = self.ui_style_combo.currentText()
            self.settings.color_mode = self.color_mode_combo.currentText()
            self.apply_visual_style()

    def apply_visual_style(self):
        app = QApplication.instance()
        if app is None:
            return

        dark = self.settings.ui_style == "Dark Mode"
        accents = {
            "Minimal": ("#8b9bb4", "#65758b"), "Material": ("#6750a4", "#4f378b"),
            "Nord": ("#88c0d0", "#5e81ac"), "Dracula": ("#bd93f9", "#ff79c6"),
            "Solarized": ("#268bd2", "#2aa198"), "Ocean": ("#2196a6", "#167d91"),
            "Forest": ("#4f9b70", "#347b55"), "Tokyo Night": ("#7aa2f7", "#bb9af7"),
            "Catppuccin": ("#cba6f7", "#89b4fa"), "Gruvbox": ("#d79921", "#b57614"),
            "Everforest": ("#a7c080", "#83c092"), "Monokai": ("#a6e22e", "#66d9ef"),
            "One Dark": ("#61afef", "#c678dd"), "GitHub": ("#0969da", "#0550ae"),
            "Rosé Pine": ("#c4a7e7", "#ebbcba"), "Synthwave": ("#ff7edb", "#36f9f6"),
            "Cyberpunk": ("#fcee0a", "#00f0ff"), "Slate": ("#94a3b8", "#64748b"),
            "Mint": ("#34d399", "#059669"), "Amber": ("#f59e0b", "#d97706"),
            "Crimson": ("#f87171", "#dc2626"),
        }
        accent, accent_hover = accents.get(self.settings.color_mode, accents["Minimal"])
        if dark:
            bg, panel, field = "#1e1f22", "#282a2e", "#202226"
            text, muted, border = "#e6e8eb", "#aab1bb", "#41454d"
            selected_text = "#ffffff"
            disabled_bg, disabled_text = "#292b2f", "#777d86"
        else:
            bg, panel, field = "#f4f6f8", "#ffffff", "#ffffff"
            text, muted, border = "#20242a", "#626b76", "#d8dde4"
            selected_text = "#ffffff"
            disabled_bg, disabled_text = "#edf0f3", "#9aa1aa"

        qss = f"""
        QWidget {{
            background-color: {bg};
            color: {text};
            font-size: 9pt;
        }}
        QMainWindow, QDialog {{
            background-color: {bg};
        }}
        QFrame#visualStyleBlock {{
            background-color: {panel};
            border: 1px solid {border};
            border-radius: 8px;
        }}
        QLabel#sectionTitle {{
            background: transparent;
            color: {text};
            font-size: 11pt;
            font-weight: 600;
        }}
        QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
            background-color: {field};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
            padding: 5px 7px;
            selection-background-color: {accent};
            selection-color: {selected_text};
        }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
            border: 1px solid {accent};
        }}
        QComboBox QAbstractItemView {{
            background-color: {panel};
            color: {text};
            selection-background-color: {accent};
            selection-color: {selected_text};
            border: 1px solid {border};
        }}
        QPushButton {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
            padding: 6px 11px;
        }}
        QPushButton:hover {{
            background-color: {accent};
            color: {selected_text};
            border-color: {accent};
        }}
        QPushButton:pressed {{
            background-color: {accent_hover};
            color: {selected_text};
        }}
        QPushButton:checked {{
            background-color: {accent};
            color: {selected_text};
            border-color: {accent};
        }}
        QPushButton:disabled {{
            background-color: {disabled_bg};
            color: {disabled_text};
            border-color: {border};
        }}
        QCheckBox {{
            spacing: 7px;
            background: transparent;
        }}
        QCheckBox::indicator {{
            width: 15px;
            height: 15px;
        }}
        QCheckBox::indicator:checked {{
            background-color: {accent};
            border: 1px solid {accent};
            border-radius: 3px;
        }}
        QCheckBox::indicator:unchecked {{
            background-color: {field};
            border: 1px solid {border};
            border-radius: 3px;
        }}
        QListWidget, QTableWidget, QTreeWidget {{
            background-color: {field};
            alternate-background-color: {panel};
            color: {text};
            border: 1px solid {border};
            gridline-color: {border};
            selection-background-color: {accent};
            selection-color: {selected_text};
        }}
        QHeaderView::section {{
            background-color: {panel};
            color: {text};
            border: 0;
            border-bottom: 1px solid {border};
            padding: 6px;
        }}
        QScrollBar:vertical, QScrollBar:horizontal {{
            background: {bg};
            border: none;
            margin: 2px;
        }}
        QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
            background: {border};
            border-radius: 4px;
            min-height: 24px;
            min-width: 24px;
        }}
        QStatusBar {{
            background-color: {panel};
            color: {muted};
            border-top: 1px solid {border};
        }}
        QSplitter::handle {{
            background-color: {border};
        }}
        QToolTip {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            padding: 4px;
        }}
        """
        app.setStyleSheet(qss)
        if hasattr(self, "backend_list"):
            self.update_backend_row_highlight()
        if hasattr(self, "client_list"):
            self.update_client_row_highlight()

    def pick_folder(self, edit):
        d = QFileDialog.getExistingDirectory(self, "Select folder", edit.text())
        if d: edit.setText(d)

    def set_current_store_folder(self, edit, folder):
        target = Path.cwd() / ("backup" if folder == "backup" else Path("store") / folder)
        box = QMessageBox(self)
        box.setWindowTitle("Use current folder")
        box.setText("Choose how to apply the current folder path:")
        box.setInformativeText(str(target))
        use_current = box.addButton("Use Current", QMessageBox.ButtonRole.AcceptRole)
        use_windows = box.addButton("Use Windows Format", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(use_current)
        box.exec()
        clicked = box.clickedButton()
        if clicked is use_current:
            edit.setText(str(target))
        elif clicked is use_windows:
            # Windows accepts forward slashes in ordinary filesystem paths.
            edit.setText(str(target).replace("\\", "/"))

    def save_settings(self):
        self.settings.output = self.setting_edits["output"].text().strip()
        self.settings.client = self.setting_edits["client"].text().strip()
        self.settings.backend = self.setting_edits["backend"].text().strip()
        self.settings.url_for_public_ipv4_check = self.setting_edits["url_for_public_ipv4_check"].text().strip()
        self.settings.public_ipv4_check_toolcommand = self.setting_toolcommand.currentData()
        self.settings.backup_folder = self.setting_edits["backup_folder"].text().strip() or str(Path.cwd() / "backup")
        self.settings.ui_style = self.ui_style_combo.currentText()
        self.settings.color_mode = self.color_mode_combo.currentText()
        if not self.settings.url_for_public_ipv4_check:
            QMessageBox.warning(self, "Settings", "UrlForPublicIpv4Check cannot be empty.")
            return
        if not self.settings.url_for_public_ipv4_check.startswith(("https://", "http://")):
            QMessageBox.warning(self, "Settings", "UrlForPublicIpv4Check must start with http:// or https://.")
            return
        self.settings.save()
        self.refresh_all()
        QMessageBox.information(self, "Settings", "Settings saved.")

    def backup_setting(self):
        source = Path.cwd() / "store"
        destination = Path(self.setting_edits["backup_folder"].text().strip() or (Path.cwd() / "backup")).expanduser()
        if not source.is_dir():
            QMessageBox.warning(self, "Backup Setting", f"Store folder does not exist: {source}")
            return
        try:
            destination.mkdir(parents=True, exist_ok=True)
            archive = destination / f"{int(time.time())}_backup.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                for item in source.rglob("*"):
                    if item.is_file():
                        zf.write(item, item.relative_to(Path.cwd()))
            self.settings.backup_folder = str(destination)
            self.settings.save()
            self.setting_edits["backup_folder"].setText(str(destination))
            QMessageBox.information(self, "Backup Setting", f"Backup created successfully:\n{archive}")
        except Exception as exc:
            QMessageBox.critical(self, "Backup Setting", str(exc))

    def fixing_current_folder(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Fix Current Folder")
        dlg.resize(900, 560)
        layout = QVBoxLayout(dlg)
        form = QFormLayout()
        folder_edit = QLineEdit(str(Path.cwd()))
        browse = QPushButton("Browse")
        browse.clicked.connect(lambda: self.pick_folder(folder_edit))
        use_current = QPushButton("UseCurrent")
        def set_fix_folder_current():
            answer = QMessageBox.question(
                dlg, "Use current folder",
                f"Set the application root to the current working folder?\n\n{Path.cwd()}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if answer == QMessageBox.StandardButton.Yes:
                folder_edit.setText(str(Path.cwd()))
        use_current.clicked.connect(set_fix_folder_current)
        holder = QWidget(); h = QHBoxLayout(holder); h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(folder_edit, 1); h.addWidget(browse); h.addWidget(use_current)
        form.addRow("Current folder", holder)
        layout.addLayout(form)
        preview = QTableWidget(0, 3)
        preview.setHorizontalHeaderLabels(["JSON file", "Current base_folder", "New base_folder"])
        preview.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        preview.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        preview.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(preview, 1)
        changes = []

        def build_preview():
            changes.clear(); preview.setRowCount(0)
            root = Path(folder_edit.text().strip()).expanduser()
            if not root.is_dir():
                QMessageBox.warning(dlg, "Fix Current Folder", "Select an existing application folder first.")
                return
            for relative in (Path("store/backend/profiles"), Path("store/client/profiles")):
                profile_dir = root / relative
                if not profile_dir.is_dir():
                    continue
                for json_file in sorted(profile_dir.glob("*.json")):
                    try:
                        payload = json.loads(json_file.read_text(encoding="utf-8"))
                        old_value = payload.get("base_folder")
                        if not isinstance(old_value, str) or not old_value.strip():
                            continue
                        normalized = old_value.replace("\\", "/")
                        marker = "/store/"
                        if marker.lower() in normalized.lower():
                            tail = normalized[normalized.lower().find(marker):].lstrip("/")
                            new_value = str(root / Path(tail))
                        else:
                            old_path = Path(old_value)
                            # Fallback: preserve path components beginning at backend/client.
                            parts = list(old_path.parts)
                            start = next((i for i, part in enumerate(parts) if part.lower() in ("backend", "client")), None)
                            if start is None:
                                continue
                            new_value = str(root / "store" / Path(*parts[start:]))
                        if os.path.normcase(os.path.normpath(old_value)) == os.path.normcase(os.path.normpath(new_value)):
                            continue
                        changes.append((json_file, payload, old_value, new_value))
                        row = preview.rowCount(); preview.insertRow(row)
                        for col, value in enumerate((str(json_file), old_value, new_value)):
                            preview.setItem(row, col, QTableWidgetItem(value))
                    except Exception:
                        continue
            if not changes:
                QMessageBox.information(dlg, "Fix Current Folder", "No base_folder paths require updating.")

        folder_edit.textChanged.connect(build_preview)
        build_preview()
        buttons = QHBoxLayout(); buttons.addStretch(1)
        apply_button = QPushButton("Apply")
        cancel_button = QPushButton("Cancel")
        buttons.addWidget(apply_button); buttons.addWidget(cancel_button)
        layout.addLayout(buttons)

        def apply_changes():
            if not changes:
                dlg.accept(); return
            answer = QMessageBox.question(dlg, "Apply path updates", f"Update base_folder in {len(changes)} JSON file(s)?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                for json_file, payload, _old, new_value in changes:
                    payload["base_folder"] = new_value
                    json_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                QMessageBox.information(dlg, "Fix Current Folder", f"Updated {len(changes)} JSON file(s).")
                dlg.accept()
            except Exception as exc:
                QMessageBox.critical(dlg, "Fix Current Folder", f"An error occurred while applying updates: {exc}")
        apply_button.clicked.connect(apply_changes)
        cancel_button.clicked.connect(dlg.reject)
        dlg.exec()

    def page_backend(self):
        p = QWidget(); v = QVBoxLayout(p)
        v.addWidget(QLabel("Backend profiles"))
        bar = QHBoxLayout()
        for label, fn in [("New", self.new_backend), ("Edit", self.edit_backend),
                          ("Duplicate", self.duplicate_backend), ("Delete", self.delete_backend),
                          ("Select all", lambda: self.select_all(self.backend_list, True)),
                          ("Select none", lambda: self.select_all(self.backend_list, False)),
                          ("Refresh", self.refresh_backend)]:
            b = QPushButton(label); b.clicked.connect(fn); bar.addWidget(b)
        v.addLayout(bar)
        self.backend_list = QListWidget()
        self.backend_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.backend_list.currentItemChanged.connect(self.update_backend_row_highlight)
        v.addWidget(self.backend_list, 1)
        return p

    def refresh_backend(self):
        if not hasattr(self, "backend_list"): return
        self.backend_list.clear()
        for d in self.bs().all():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, d)
            item.setSizeHint(QSize(100, 48))
            self.backend_list.addItem(item)
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(6, 3, 6, 3)
            check = QCheckBox()
            check.setToolTip("Select this backend profile")
            layout.addWidget(check)
            info = QLabel(f"{d.get('number')} || {d.get('name')} || {d.get('description')} || {d.get('backend_ip')}")
            info.setMinimumWidth(180)
            info.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row.mousePressEvent = lambda event, target=item: self.backend_list.setCurrentItem(target)
            layout.addWidget(info, 1)
            for label, callback in (("View Info", self.view_backend), ("Open Base Folder", self.open_backend_folder), ("Work", self.work_selected)):
                button = QPushButton(label)
                button.clicked.connect(lambda checked=False, data=d, action=callback: action(data))
                layout.addWidget(button)
            self.backend_list.setItemWidget(item, row)
        self.update_backend_row_highlight()
        self.refresh_backend_combos()

    def update_backend_row_highlight(self, *_):
        if not hasattr(self, "backend_list"):
            return
        accent = {
            "Minimal": "#8b9bb4", "Material": "#6750a4", "Nord": "#88c0d0", "Dracula": "#bd93f9",
            "Solarized": "#268bd2", "Ocean": "#2196a6", "Forest": "#4f9b70", "Tokyo Night": "#7aa2f7",
            "Catppuccin": "#cba6f7", "Gruvbox": "#d79921", "Everforest": "#a7c080", "Monokai": "#a6e22e",
            "One Dark": "#61afef", "GitHub": "#0969da", "Rosé Pine": "#c4a7e7", "Synthwave": "#ff7edb",
            "Cyberpunk": "#fcee0a", "Slate": "#94a3b8", "Mint": "#34d399", "Amber": "#f59e0b", "Crimson": "#f87171",
        }.get(self.settings.color_mode, "#8b9bb4")
        for index in range(self.backend_list.count()):
            item = self.backend_list.item(index)
            selected = item is self.backend_list.currentItem()
            row = self.backend_list.itemWidget(item)
            color = QColor(accent)
            color.setAlpha(55)
            item.setBackground(color if selected else QColor("transparent"))
            if row:
                row.setStyleSheet(f"background-color: rgba({color.red()},{color.green()},{color.blue()},55); border-radius: 6px;" if selected else "background: transparent;")

    def refresh_backend_combos(self):
        if not hasattr(self, "work_backend"): return
        old = self.work_backend.currentData()
        self.work_backend.clear()
        for b in self.bs().all():
            self.work_backend.addItem(f"{b.get('number')} || {b.get('name')} || {b.get('backend_ip')}", b["id"])
        ix = self.work_backend.findData(old)
        if ix >= 0: self.work_backend.setCurrentIndex(ix)
        old = self.client_backend.currentData() if hasattr(self, "client_backend") else None
        if hasattr(self, "client_backend"):
            self.client_backend.clear(); self.client_backend.addItem("All backends", None)
            for b in self.bs().all():
                self.client_backend.addItem(
                    f"{b.get('number')} || {b.get('name')} || {b.get('backend_ip')} || Server Address: {b.get('address', 'not set')}",
                    b["id"]
                )
            ix = self.client_backend.findData(old)
            if ix >= 0: self.client_backend.setCurrentIndex(ix)

    def selected_backend(self, data=None):
        if data is not None:
            return data
        item = self.backend_list.currentItem()
        if item:
            return item.data(Qt.ItemDataRole.UserRole)
        for i in range(self.backend_list.count()):
            candidate = self.backend_list.item(i)
            row = self.backend_list.itemWidget(candidate)
            checkbox = row.findChild(QCheckBox) if row else None
            if checkbox and checkbox.isChecked():
                return candidate.data(Qt.ItemDataRole.UserRole)
        return None

    def checked_backend_items(self):
        result = []
        for i in range(self.backend_list.count()):
            item = self.backend_list.item(i)
            row = self.backend_list.itemWidget(item)
            checkbox = row.findChild(QCheckBox) if row else None
            if checkbox and checkbox.isChecked():
                result.append(item)
        return result

    def backend_fields(self):
        return [
            ("name", "Name", ""), ("description", "Description", ""),
            ("backend_ip", "Backend IP", ""), ("backend_port", "SSH ports, comma-separated", "22"),
            ("backend_username", "SSH username", ""), ("pubkey_ssh_input", "SSH private-key file", ""),
            ("address", "Server Address", "192.168.192.1/24"),
            ("ethernet_interface", "Ethernet Interface", "wlan0"),
            ("listen_port", "ListenPort", "51820"),
            ("wireguard_input_folder", "WireGuard folder", "/etc/wireguard"),
            ("backend_public_ip", "Backend public IP", ""),
            ("server_public_key", "Server public key (existing key mode)", ""),
            ("server_private_key", "Server private key (existing key mode)", ""),
        ]

    def backend_checks(self, include_key_mode=True):
        checks = [("using_pubkey_ssh", "Use SSH public-key authentication", False),
                  ("using_original_private_key", "Use original private key", True),
                  ("save_config", "SaveConfig", True), ("use_sudo", "Use sudo", True)]
        if include_key_mode:
            checks.extend([("using_existing_key", "Use existing WireGuard keypair", False),
                           ("create_new_key", "Create new WireGuard keypair", True)])
        return checks

    def backend_dialog(self, data=None):
        editing = data is not None
        d = dict(data or {})
        d["backend_port"] = ",".join(map(str, d.get("backend_port", [22])))
        # Edit mode keeps the key-mode choice implicit and offers direct key replacement.
        # New mode exposes mutually-exclusive key-mode checkboxes.
        checks = self.backend_checks(include_key_mode=not editing)
        if editing:
            d.setdefault("using_existing_key", bool(d.get("server_private_key") or d.get("server_public_key")))
            d.setdefault("create_new_key", not d["using_existing_key"])
        dlg = RecordDialog(
            "Backend profile", self.backend_fields(), d, checks, self,
            paired_fields={"ethernet_interface": ("listen_port", "ListenPort")},
            checks_columns=2
        )
        check_public_ip = QPushButton("Check")
        check_public_ip.setToolTip("Run the configured public IPv4 check command on this backend")
        check_public_ip.clicked.connect(lambda: self.check_backend_public_ip(dlg))
        dlg.add_field_button("backend_public_ip", check_public_ip)

        pub_edit = dlg.edits["server_public_key"]
        priv_edit = dlg.edits["server_private_key"]

        if editing:
            generate_button = QPushButton("Gen NewKey")
            generate_button.setToolTip("Generate and replace the backend WireGuard key pair")
            def generate_backend_keypair():
                answer = QMessageBox.question(
                    dlg, "Generate new backend keys",
                    "Generate a new WireGuard key pair and replace the existing server keys?\n\nThis may require updating the remote WireGuard configuration.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                try:
                    private, public = generate_keypair()
                    priv_edit.setText(private)
                    pub_edit.setText(public)
                except Exception as exc:
                    QMessageBox.critical(dlg, "Generate backend keys", str(exc))
            generate_button.clicked.connect(generate_backend_keypair)
            dlg.add_field_button("server_private_key", generate_button)
        else:
            existing_cb = dlg.checks["using_existing_key"]
            create_cb = dlg.checks["create_new_key"]
            def update_key_mode(changed):
                if changed == "existing" and existing_cb.isChecked():
                    create_cb.blockSignals(True); create_cb.setChecked(False); create_cb.blockSignals(False)
                elif changed == "create" and create_cb.isChecked():
                    existing_cb.blockSignals(True); existing_cb.setChecked(False); existing_cb.blockSignals(False)
                # Keep one mode selected at all times.
                if not existing_cb.isChecked() and not create_cb.isChecked():
                    if changed == "existing":
                        create_cb.blockSignals(True); create_cb.setChecked(True); create_cb.blockSignals(False)
                    else:
                        existing_cb.blockSignals(True); existing_cb.setChecked(True); existing_cb.blockSignals(False)
                enabled = existing_cb.isChecked()
                dlg.field_rows["server_public_key"].setEnabled(enabled)
                dlg.field_rows["server_private_key"].setEnabled(enabled)
            existing_cb.toggled.connect(lambda checked: update_key_mode("existing"))
            create_cb.toggled.connect(lambda checked: update_key_mode("create"))
            update_key_mode("existing" if existing_cb.isChecked() else "create")

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        x = dlg.values()
        if editing:
            x["using_existing_key"] = bool(x.get("server_private_key") or x.get("server_public_key"))
            x["create_new_key"] = not x["using_existing_key"]
        try:
            import ipaddress
            ipaddress.ip_address(x["backend_ip"])
            if x["backend_public_ip"]: ipaddress.ip_address(x["backend_public_ip"])
            ipaddress.ip_interface(x["address"])
            x["backend_port"] = [int(a.strip()) for a in x["backend_port"].split(",") if a.strip()]
            if not x["backend_port"] or any(n < 1 or n > 65535 for n in x["backend_port"]): raise ValueError("Invalid SSH port list.")
            x["listen_port"] = int(x["listen_port"])
            if not 1 <= x["listen_port"] <= 65535: raise ValueError("Invalid WireGuard listen port.")
            if x["using_existing_key"] == x["create_new_key"]: raise ValueError("Choose exactly one key mode.")
            if x["using_existing_key"]:
                if bool(x.get("server_private_key")) != bool(x.get("server_public_key")):
                    raise ValueError("Enter both the server public key and private key, or leave both empty.")
                if x.get("server_private_key") and public_from_private(x["server_private_key"]) != x["server_public_key"]:
                    raise ValueError("The server public key does not match the private key.")
            if x.get("using_pubkey_ssh"):
                key_path = Path(x.get("pubkey_ssh_input", "")).expanduser()
                if not key_path.is_file(): raise ValueError("Select a valid SSH private-key file, or disable SSH public-key authentication.")
            if not x["name"] or not x["backend_username"]: raise ValueError("Name and SSH username are required.")
        except Exception as e:
            QMessageBox.warning(self, "Invalid backend profile", str(e)); return None
        return x

    def check_backend_public_ip(self, dialog):
        """Run the configured public-IP lookup on the active SSH backend."""
        url = self.settings.url_for_public_ipv4_check.strip()
        if not url.startswith(("https://", "http://")):
            QMessageBox.warning(dialog, "Public IP check", "Configure a valid UrlForPublicIpv4Check in Settings first.")
            return
        values = dialog.values()
        host = values.get("backend_ip", "").strip()
        if not self.ssh.connected or not self.current_backend:
            QMessageBox.warning(dialog, "Public IP check", "Connect to this backend in the Working panel first, then reopen this profile and click Check.")
            return
        if host != str(self.current_backend.get("backend_ip", "")).strip():
            QMessageBox.warning(dialog, "Public IP check", "The active SSH connection is not connected to the backend address entered in this dialog.")
            return
        quoted_url = shlex.quote(url)
        if self.settings.public_ipv4_check_toolcommand == "wget":
            command = f"wget -qO- --timeout=15 {quoted_url}"
        else:
            command = f"curl -fsS --max-time 15 {quoted_url}"
        try:
            use_sudo = bool(dialog.checks.get("use_sudo").isChecked()) if "use_sudo" in dialog.checks else bool(values.get("use_sudo", True))
            out, err, code = self.ssh.run(command, use_sudo, self.sudo_password)
            result = out.strip().splitlines()[0].strip() if out.strip() else ""
            if code != 0 or not result:
                detail = (err or out).strip() or f"Command exited with status {code}."
                raise RuntimeError(detail)
            ipaddress.IPv4Address(result)
            dialog.edits["backend_public_ip"].setText(result)
            QMessageBox.information(dialog, "Public IP check", f"Backend public IPv4 detected: {result}")
        except Exception as exc:
            QMessageBox.warning(dialog, "Public IP check failed", str(exc))

    def save_backend(self, data, old=None):
        if old:
            data["id"], data["number"] = old["id"], old["number"]
        else:
            data["id"], data["number"] = str(uuid.uuid4()), self.bs().next_number()
        folder = self.backend_folder(data)
        data["base_folder"] = str(folder)
        if data["create_new_key"] and not data.get("server_private_key"):
            private, public = generate_keypair()
            data["server_private_key"], data["server_public_key"] = private, public
        if data.get("server_private_key") and data.get("server_public_key"):
            write_secret(folder / "server_private.key", data["server_private_key"])
            write_secret(folder / "server_public.key", data["server_public_key"])
        self.bs().save(data); self.refresh_backend()

    def new_backend(self):
        d = self.backend_dialog()
        if d:
            try: self.save_backend(d)
            except Exception as e: QMessageBox.critical(self, "Save profile", str(e))

    def edit_backend(self):
        old = self.selected_backend()
        if not old: return
        d = self.backend_dialog(old)
        if d:
            try: self.save_backend(d, old)
            except Exception as e: QMessageBox.critical(self, "Save profile", str(e))

    def duplicate_backend(self):
        old = self.selected_backend()
        if not old: return
        d = {k:v for k,v in old.items() if not k.startswith("_")}
        d["name"] = d.get("name", "Backend") + "_dup"
        d["server_private_key"] = ""; d["server_public_key"] = ""
        d["using_existing_key"] = False; d["create_new_key"] = True
        values = self.backend_dialog(d)
        if values: self.save_backend(values)

    def delete_backend(self):
        items = self.checked_backend_items()
        if not items and self.backend_list.currentItem():
            items = [self.backend_list.currentItem()]
        if not items: return
        if QMessageBox.question(self, "Delete", f"Delete {len(items)} backend profile(s)? Profile folders are retained.") != QMessageBox.StandardButton.Yes: return
        for item in items: self.bs().delete(item.data(Qt.ItemDataRole.UserRole))
        self.refresh_backend(); self.refresh_clients()

    def view_backend(self, data=None):
        d = self.selected_backend(data)
        if not d: return
        safe = {k:v for k,v in d.items() if k not in ("server_private_key", "_file")}
        self.show_text("Backend profile", json.dumps(safe, indent=2, ensure_ascii=False), copy=True)

    def show_text(self, title, content, copy=False):
        dlg = QDialog(self); dlg.setWindowTitle(title); dlg.resize(700, 520)
        v = QVBoxLayout(dlg); t = QTextEdit(); t.setReadOnly(True); t.setPlainText(content); v.addWidget(t)
        row = QHBoxLayout()
        if copy:
            b = QPushButton("Copy"); b.clicked.connect(lambda: QApplication.clipboard().setText(t.toPlainText())); row.addWidget(b)
        row.addStretch(); close = QPushButton("Close"); close.clicked.connect(dlg.accept); row.addWidget(close)
        v.addLayout(row); dlg.exec()

    def open_backend_folder(self, data=None):
        d = self.selected_backend(data)
        if d: self.open_path(self.backend_folder(d))

    def open_path(self, path):
        import os
        path = str(path)
        if sys.platform.startswith("win"): os.startfile(path)
        elif sys.platform == "darwin": subprocess.Popen(["open", path])
        else: subprocess.Popen(["xdg-open", path])

    def work_selected(self, data=None):
        d = self.selected_backend(data)
        if not d: return
        ix = self.work_backend.findData(d["id"])
        if ix >= 0: self.work_backend.setCurrentIndex(ix)
        self.load_work_fields()
        self.goto(2)

    def page_working(self):
        p = QWidget(); v = QVBoxLayout(p)
        v.addWidget(QLabel("Working / SSH and WireGuard"))

        form = QFormLayout()
        self.work_backend = QComboBox()
        self.work_backend.currentIndexChanged.connect(self.load_work_fields)
        form.addRow("Backend profile", self.work_backend)

        self.work_ip = QLineEdit()
        self.work_port = QLineEdit("22")
        ip_port = QWidget(); ip_port_layout = QHBoxLayout(ip_port)
        ip_port_layout.setContentsMargins(0, 0, 0, 0)
        ip_port_layout.addWidget(self.work_ip, 4)
        ip_port_layout.addWidget(QLabel("Port"))
        self.work_port.setMaximumWidth(110)
        ip_port_layout.addWidget(self.work_port, 1)
        form.addRow("IP / Host", ip_port)

        self.work_user = QLineEdit()
        self.work_password = QLineEdit(); self.work_password.setEchoMode(QLineEdit.EchoMode.Password)
        user_password = QWidget(); user_password_layout = QHBoxLayout(user_password)
        user_password_layout.setContentsMargins(0, 0, 0, 0)
        user_password_layout.addWidget(self.work_user, 1)
        user_password_layout.addWidget(QLabel("Password"))
        user_password_layout.addWidget(self.work_password, 1)
        self.work_password_eye = QPushButton("👁")
        self.work_password_eye.setCheckable(True)
        self.work_password_eye.setFixedWidth(38)
        self.work_password_eye.setToolTip("Show or hide sudo password")
        self.work_password_eye.toggled.connect(self.toggle_work_password)
        user_password_layout.addWidget(self.work_password_eye)
        self.priority_key = QCheckBox("Priority Key")
        self.priority_key.setChecked(False)
        self.priority_key.setToolTip(
            "When enabled, SSH authenticates using the selected private key only. "
            "The Password field remains available for sudo commands."
        )
        user_password_layout.addWidget(self.priority_key)
        form.addRow("User / Password", user_password)

        self.work_key = QLineEdit()
        self.work_key.setPlaceholderText("Optional SSH private-key file")
        key_row = QWidget(); key_layout = QHBoxLayout(key_row)
        key_layout.setContentsMargins(0, 0, 0, 0)
        key_layout.addWidget(self.work_key, 1)
        key_browse = QPushButton("Browse…")
        key_browse.clicked.connect(self.browse_ssh_key)
        key_layout.addWidget(key_browse)
        form.addRow("SSH private key", key_row)
        v.addLayout(form)

        row = QHBoxLayout()
        self.connection_required_buttons = []
        for label, fn in [("Connect", self.connect_ssh), ("Disconnect", self.disconnect_ssh),
                          ("LoadClient", self.refresh_peers), ("Load config files", self.load_remote_files),
                          ("Generate server config", self.generate_remote_server_config),
                          ("Restart WireGuard", self.restart_wireguard),
                          ("SSH Terminal", self.open_ssh_terminal),
                          ("Refresh Peer", self.refresh_peers), ("Exported Peer", self.export_selected_peers),
                          ("Add Peer", self.add_selected_peers), ("Remove Peer", self.remove_selected_peers)]:
            b = QPushButton(label)
            b.setStyleSheet("QPushButton { padding-left: 5px; padding-right: 5px; }")
            b.clicked.connect(fn); row.addWidget(b)
            if label in {"LoadClient", "Load config files", "Generate server config", "Restart WireGuard", "SSH Terminal", "Refresh Peer", "Exported Peer", "Add Peer", "Remove Peer"}:
                b.setEnabled(False)
                self.connection_required_buttons.append(b)
        row.setSpacing(4)
        v.addLayout(row)

        interface_row = QHBoxLayout()
        interface_row.setSpacing(6)
        interface_row.addWidget(QLabel("WireGuard interface"))
        self.interface_edit = QLineEdit("wg0")
        self.interface_edit.setMaximumWidth(180)
        interface_row.addWidget(self.interface_edit)
        save_running_button = QPushButton("SaveRunningConfig")
        save_running_button.clicked.connect(self.save_running_config)
        save_running_button.setEnabled(False)
        self.connection_required_buttons.append(save_running_button)
        interface_row.addWidget(save_running_button)
        ssh_auth_button = QPushButton("sshAuthen")
        ssh_auth_button.clicked.connect(self.ssh_public_key_authentication)
        ssh_auth_button.setEnabled(False)
        self.connection_required_buttons.append(ssh_auth_button)
        interface_row.addWidget(ssh_auth_button)
        interface_row.addStretch(1)
        self.logs_toggle = QPushButton("Hide Logs")
        self.logs_toggle.setCheckable(True)
        self.logs_toggle.setChecked(False)
        self.logs_toggle.clicked.connect(self.toggle_work_logs)
        interface_row.addWidget(self.logs_toggle)
        v.addLayout(interface_row)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.remote_files = QListWidget()
        self.remote_files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.remote_files.customContextMenuRequested.connect(self.remote_file_menu)
        self.remote_files.itemDoubleClicked.connect(self.download_remote_file)
        peer_panel = QWidget(); peer_layout = QVBoxLayout(peer_panel)
        peer_layout.setContentsMargins(0, 0, 0, 0)
        self.peer_select_all = QCheckBox("Select all peers")
        self.peer_select_all.setChecked(False)
        self.peer_select_all.stateChanged.connect(self.set_all_peer_checks)
        peer_layout.addWidget(self.peer_select_all)
        self.peer_list = QTableWidget(0, 4)
        self.peer_list.setHorizontalHeaderLabels(["Select", "Public key", "Allowed IPs", "Client list"])
        self.peer_list.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.peer_list.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.peer_list.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.peer_list.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.peer_list.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.peer_list.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        peer_layout.addWidget(self.peer_list, 1)
        self.remote_output = QTextEdit(); self.remote_output.setReadOnly(True)
        split.addWidget(self.remote_files); split.addWidget(peer_panel); split.addWidget(self.remote_output)
        split.setStretchFactor(0, 2); split.setStretchFactor(1, 10); split.setStretchFactor(2, 8)
        split.setSizes([120, 600, 480])
        self.work_splitter = split
        self.work_logs_panel = self.remote_output
        v.addWidget(split, 1)
        self.ssh_label = QLabel("Disconnected")
        v.addWidget(self.ssh_label)
        return p

    def set_connection_controls_enabled(self, enabled):
        for button in getattr(self, "connection_required_buttons", []):
            button.setEnabled(bool(enabled))

    def toggle_work_logs(self, checked):
        if not hasattr(self, "work_splitter"):
            return
        self.work_logs_panel.setVisible(not checked)
        self.logs_toggle.setText("Show Logs" if checked else "Hide Logs")
        if checked:
            self.work_splitter.setSizes([150, 1050, 0])
        else:
            self.work_splitter.setSizes([120, 600, 480])

    def open_ssh_terminal(self):
        host = self.work_ip.text().strip()
        username = self.work_user.text().strip()
        key_file = self.work_key.text().strip()
        password = self.work_password.text()
        try:
            port = int(self.work_port.text().strip())
            if not host or not username:
                raise ValueError("SSH host and username are required.")
            if self.priority_key.isChecked():
                if not key_file or not Path(key_file).expanduser().is_file():
                    raise ValueError("Priority Key is enabled. Select a valid SSH private-key file first.")
                terminal = SSHTerminalDialog(host, port, username, key_file=key_file, parent=self)
            else:
                if not password:
                    raise ValueError("Enter the SSH password before opening the terminal.")
                terminal = SSHTerminalDialog(host, port, username, password=password, parent=self)
            terminal.exec()
        except Exception as exc:
            QMessageBox.critical(self, "SSH Terminal", str(exc))

    def toggle_work_password(self, visible):
        self.work_password.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        self.work_password_eye.setToolTip("Hide password" if visible else "Show password")

    def browse_ssh_key(self):
        start = self.work_key.text().strip() or str(Path.home() / ".ssh")
        path, _ = QFileDialog.getOpenFileName(
            self, "Select SSH private key", start,
            "SSH private keys (*);;All files (*)")
        if path:
            self.work_key.setText(path)

    def load_work_fields(self, *_):
        if not hasattr(self, "work_backend"): return
        b = self.bs().get(self.work_backend.currentData()) if self.work_backend.currentData() else None
        self.current_backend = b
        if not b: return
        self.work_ip.setText(b.get("backend_ip", ""))
        ports = b.get("backend_port", [22])
        if isinstance(ports, str):
            ports = [x.strip() for x in ports.split(",") if x.strip()]
        self.work_port.setText(str(ports[0] if ports else 22))
        self.work_user.setText(b.get("backend_username", ""))
        self.work_key.setText(b.get("pubkey_ssh_input", "") if b.get("using_pubkey_ssh") else "")
        self.priority_key.setChecked(bool(b.get("priority_key", False)))
        self.interface_edit.setText(b.get("interface", "wg0"))

    def connect_ssh(self):
        b = self.bs().get(self.work_backend.currentData())
        if not b: QMessageBox.warning(self, "SSH", "Select a backend profile."); return
        try:
            host = self.work_ip.text().strip()
            username = self.work_user.text().strip()
            key_file = self.work_key.text().strip()
            priority_key = self.priority_key.isChecked()
            sudo_password = self.work_password.text()
            port = int(self.work_port.text().strip())
            if not host or not username:
                raise ValueError("SSH host and username are required.")
            if not 1 <= port <= 65535:
                raise ValueError("SSH port must be between 1 and 65535.")
            if priority_key:
                if not key_file:
                    raise ValueError("Priority Key is enabled, but no SSH private-key file is selected.")
                if not Path(key_file).expanduser().is_file():
                    raise ValueError(f"SSH private-key file does not exist: {key_file}")
                # Key-only SSH authentication. The password is deliberately not
                # passed to Paramiko; it is retained separately for sudo.
                self.ssh.connect(host, port, username, password="", key_file=key_file)
                auth_method = "SSH private key"
            else:
                if not sudo_password:
                    raise ValueError("Enter the Password. With Priority Key disabled, it is used for SSH login and sudo.")
                # Password-only SSH authentication. Do not silently fall back to
                # an agent or a local key when Priority Key is disabled.
                self.ssh.connect(host, port, username, password=sudo_password, key_file="")
                auth_method = "SSH password"
            self.current_backend = b
            self.sudo_password = sudo_password
            b["backend_ip"] = host
            b["backend_username"] = username
            b["backend_port"] = [port]
            b["pubkey_ssh_input"] = key_file
            b["using_pubkey_ssh"] = bool(key_file)
            b["priority_key"] = priority_key
            self.bs().save(b)
            self.ssh_label.setText(f"Connected to {host}:{port} ({auth_method})")
            self.set_connection_controls_enabled(True)
            self.remote_output.append(
                f"SSH connected using {auth_method}. Sudo password is kept separately for privileged commands. "
                "WireGuard peers were not loaded. Click LoadClient when needed."
            )
            self.peer_list.setRowCount(0)
        except Exception as e:
            self.set_connection_controls_enabled(False)
            self.ssh_label.setText("Connection failed")
            QMessageBox.critical(self, "SSH connection", str(e))

    def disconnect_ssh(self):
        self.ssh.disconnect()
        self.set_connection_controls_enabled(False)
        self.ssh_label.setText("Disconnected")
        self.peer_list.setRowCount(0)
        if hasattr(self, "peer_select_all"):
            self.peer_select_all.setChecked(False)
        self.remote_output.append("SSH disconnected.")

    def remote_run(self, command):
        if not self.current_backend:
            raise RuntimeError("No backend selected.")
        if not self.ssh.connected:
            self.ssh_label.setText("Disconnected")
            raise RuntimeError("SSH connection is not active. Click Connect first.")
        try:
            return self.ssh.run(command, self.current_backend.get("use_sudo", True), self.sudo_password)
        except Exception:
            self.ssh_label.setText("SSH connection lost")
            raise

    def load_remote_files(self):
        if not self.ssh.connected or not self.current_backend: return
        try:
            folder = self.current_backend.get("wireguard_input_folder", "/etc/wireguard")
            command = (
                "find " + shlex.quote(folder) +
                " -maxdepth 1 -type f -name '*.conf' -printf '%f\\n' | sort"
            )
            out, err, code = self.remote_run(command)
            if code:
                raise RuntimeError((err or out).strip() or f"Unable to list config files in {folder} (exit {code}).")
            names = [line.strip() for line in out.splitlines() if line.strip().endswith(".conf")]
            self.remote_files.clear(); self.remote_files.addItems(names)
            self.remote_output.append(f"Loaded {len(names)} config file(s) from {folder} using {'sudo' if self.current_backend.get('use_sudo', True) else 'normal user permissions'}.")
        except Exception as e: QMessageBox.critical(self, "Remote files", str(e))

    def remote_file_menu(self, pos):
        item = self.remote_files.itemAt(pos)
        if not item:
            return
        menu = QMenu(self)
        view_action = menu.addAction("View")
        download_action = menu.addAction("Download")
        chosen = menu.exec(self.remote_files.mapToGlobal(pos))
        if chosen == view_action:
            self.view_remote_file(item)
        elif chosen == download_action:
            self.download_remote_file(item)

    def remote_config_path(self, item):
        if not item or not self.current_backend:
            raise RuntimeError("Select a remote config file first.")
        name = item.text().strip()
        if not name.endswith(".conf") or Path(name).name != name:
            raise ValueError("Invalid remote config filename.")
        folder = self.current_backend.get("wireguard_input_folder", "/etc/wireguard")
        return folder.rstrip("/") + "/" + name

    def view_remote_file(self, item=None):
        item = item or self.remote_files.currentItem()
        if not self.ssh.connected:
            QMessageBox.warning(self, "View config", "Connect to the backend first.")
            return
        try:
            remote_path = self.remote_config_path(item)
            command = "cat -- " + shlex.quote(remote_path)
            out, err, code = self.remote_run(command)
            if code:
                raise RuntimeError((err or out).strip() or f"Unable to read {remote_path} (exit {code}).")
            self.show_text("Remote config: " + item.text(), out, copy=True)
        except Exception as e:
            QMessageBox.critical(self, "View config", str(e))

    def download_remote_file(self, item=None):
        item = item or self.remote_files.currentItem()
        if not item or not self.current_backend: return
        folder = self.current_backend.get("wireguard_input_folder", "/etc/wireguard")
        target, _ = QFileDialog.getSaveFileName(self, "Download config", str(Path(self.settings.output) / item.text()), "Config (*.conf)")
        if not target: return
        try:
            remote_path = self.remote_config_path(item)
            command = "base64 -w 0 -- " + shlex.quote(remote_path)
            out, err, code = self.remote_run(command)
            if code:
                raise RuntimeError((err or out).strip() or f"Unable to read {remote_path} (exit {code}).")
            import base64 as _base64
            payload = _base64.b64decode("".join(out.split()), validate=True)
            Path(target).write_bytes(payload)
            QMessageBox.information(self, "Download", f"Saved to {target}")
        except Exception as e: QMessageBox.critical(self, "Download", str(e))

    def pair_key(self):
        b = self.current_backend
        if not b: return
        private, public = generate_keypair()
        folder = self.backend_folder(b)
        write_secret(folder / "server_private.key", private); write_secret(folder / "server_public.key", public)
        b["server_private_key"], b["server_public_key"] = private, public
        self.bs().save(b); self.current_backend = b
        self.remote_output.append(f"New server key pair saved locally in {folder}")

    def generate_remote_server_config(self):
        if not self.ssh.connected or not self.current_backend:
            QMessageBox.warning(self, "Server config", "Connect to a backend first."); return
        b = dict(self.current_backend)
        dlg = RecordDialog("Generate server configuration", [
            ("address", "Address", b.get("address", "192.168.192.1/24")),
            ("ethernet_interface", "Ethernet interface", b.get("ethernet_interface", "wlan0")),
            ("listen_port", "ListenPort", str(b.get("listen_port", 51820))),
            ("interface", "Interface name", self.interface_edit.text() or "wg0"),
            ("private_key", "PrivateKey", b.get("server_private_key", "")),
        ], {"save_config": b.get("save_config", True)}, [("save_config", "SaveConfig", b.get("save_config", True))], self)
        if dlg.exec() != QDialog.DialogCode.Accepted: return
        d = dlg.values()
        if not d["private_key"]: QMessageBox.warning(self, "Key", "Private key is required."); return
        try:
            import ipaddress
            ipaddress.ip_interface(d["address"]); int(d["listen_port"])
            b.update(d); b["listen_port"] = int(d["listen_port"])
            clients = [c for c in self.cs().all() if c.get("backend_profile_id") == b["id"]]
            content = server_config(b, clients, d["private_key"])
            folder = self.backend_folder(b)
            local = folder / f"{d['interface']}.conf"
            local.write_text(content, encoding="utf-8")
            remote = b.get("wireguard_input_folder", "/etc/wireguard").rstrip("/") + f"/{d['interface']}.conf"
            temp = f"/tmp/wgm-{uuid.uuid4().hex}.conf"
            self.ssh.upload(str(local), temp, 0o600)
            out, err, code = self.ssh.run(f"install -m 600 {shlex.quote(temp)} {shlex.quote(remote)} && rm -f {shlex.quote(temp)}",
                                          b.get("use_sudo", True), self.sudo_password)
            if code: raise RuntimeError(err or out)
            b["address"] = d["address"]; b["ethernet_interface"] = d["ethernet_interface"]
            b["listen_port"] = int(d["listen_port"]); b["save_config"] = d["save_config"]
            b["interface"] = d["interface"]; b["server_private_key"] = d["private_key"]
            self.bs().save(b); self.current_backend = b
            QMessageBox.information(self, "Server config", f"Generated locally and uploaded to:\n{remote}")
        except Exception as e: QMessageBox.critical(self, "Server config", str(e))

    def save_running_config(self):
        if not self.ssh.connected or not self.current_backend:
            QMessageBox.warning(self, "SaveRunningConfig", "Connect to a backend first.")
            return
        iface = self.interface_edit.text().strip()
        if not iface or not re.fullmatch(r"[A-Za-z0-9_.-]+", iface):
            QMessageBox.warning(self, "SaveRunningConfig", "Enter a valid WireGuard interface name.")
            return
        use_sudo = bool(self.current_backend.get("use_sudo", True))
        command = f"wg-quick save {shlex.quote(iface)}"
        display_command = ("sudo " if use_sudo else "") + command
        answer = QMessageBox.question(
            self, "SaveRunningConfig",
            f"Save the current running WireGuard configuration for {iface}?\n\nCommand: {display_command}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            out, err, code = self.remote_run(command)
            self.remote_output.append(
                f"$ {display_command}\n{out}{err}\nExit code: {code}"
            )
            if code:
                QMessageBox.warning(self, "SaveRunningConfig", (err or out).strip() or f"Command failed with exit code {code}.")
            else:
                QMessageBox.information(self, "SaveRunningConfig", f"Running configuration saved for {iface}.")
        except Exception as exc:
            QMessageBox.critical(self, "SaveRunningConfig", str(exc))

    def ssh_public_key_authentication(self):
        if not self.ssh.connected or not self.current_backend:
            QMessageBox.warning(self, "sshPublicKeyAuthentication", "Connect to a backend first.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("sshPublicKeyAuthentication")
        dlg.resize(860, 700)
        layout = QVBoxLayout(dlg)
        form = QFormLayout()

        key_edit = QLineEdit()
        key_row = QWidget()
        key_layout = QHBoxLayout(key_row)
        key_layout.setContentsMargins(0, 0, 0, 0)
        key_layout.addWidget(key_edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(lambda: self.pick_ssh_public_key(key_edit, dlg))
        key_layout.addWidget(browse)
        form.addRow("SSH public-key file", key_row)

        remote_edit = QLineEdit("~/.ssh/authorized_keys")
        form.addRow("Remote authorized_keys file", remote_edit)
        layout.addLayout(form)

        layout.addWidget(QLabel("Public key file content"))
        key_preview = QTextEdit()
        key_preview.setReadOnly(True)
        key_preview.setFixedHeight(100)
        layout.addWidget(key_preview)

        layout.addWidget(QLabel("Append command preview"))
        command_preview = QTextEdit()
        command_preview.setReadOnly(True)
        command_preview.setMinimumHeight(180)
        layout.addWidget(command_preview, 1)

        def refresh_preview(*_):
            path = Path(key_edit.text().strip()).expanduser() if key_edit.text().strip() else None
            key_content = ""
            if path and path.is_file():
                try:
                    key_content = path.read_text(encoding="utf-8-sig").strip()
                except Exception as exc:
                    key_content = f"Unable to read file: {exc}"
            key_preview.setPlainText(key_content)
            remote_path = remote_edit.text().strip() or "~/.ssh/authorized_keys"
            delimiter = "WGM_SSH_PUBLIC_KEY_PREVIEW"
            if delimiter in key_content:
                delimiter += "_END"
            if key_content and "Unable to read file:" not in key_content:
                quoted_path = self.shell_quote_remote_path(remote_path)
                command = (
                    f"mkdir -p -- \"$HOME\"/.ssh && chmod 700 -- \"$HOME\"/.ssh && "
                    f"mkdir -p -- \"$(dirname -- {quoted_path})\" && "
                    f"cat >> {quoted_path} <<'{delimiter}'\n"
                    f"{key_content}\n{delimiter}\n"
                    f"chmod 600 -- {self.shell_quote_remote_path(remote_path)}"
                )
            else:
                command = "Select a readable SSH .pub key file to preview the append command."
            command_preview.setPlainText(command)

        key_edit.textChanged.connect(refresh_preview)
        remote_edit.textChanged.connect(refresh_preview)
        refresh_preview()

        actions = QHBoxLayout()
        actions.addStretch(1)
        append_button = QPushButton("Append")
        cancel_button = QPushButton("Cancel")
        actions.addWidget(append_button)
        actions.addWidget(cancel_button)
        layout.addLayout(actions)
        cancel_button.clicked.connect(dlg.reject)

        def append_key():
            key_path_text = key_edit.text().strip()
            remote_path = remote_edit.text().strip()
            if not key_path_text:
                QMessageBox.warning(dlg, "Append SSH key", "Select an SSH public-key file first.")
                return
            key_path = Path(key_path_text).expanduser()
            if not key_path.is_file():
                QMessageBox.warning(dlg, "Append SSH key", f"Public-key file does not exist:\n{key_path}")
                return
            if not remote_path or any(ch in remote_path for ch in "\r\n\x00"):
                QMessageBox.warning(dlg, "Append SSH key", "Enter a valid remote authorized_keys path.")
                return
            try:
                key_content = key_path.read_text(encoding="utf-8-sig").strip()
                lines = [line.strip() for line in key_content.splitlines() if line.strip()]
                if len(lines) != 1:
                    raise ValueError("The selected .pub file must contain exactly one public key line.")
                key_line = lines[0]
                parts = key_line.split()
                if len(parts) < 2 or not re.match(r"^(ssh-|ecdsa-|sk-)", parts[0]):
                    raise ValueError("The selected file does not look like an OpenSSH public key.")
                import base64 as _base64
                _base64.b64decode(parts[1], validate=True)
                delimiter = "WGM_SSH_KEY_" + uuid.uuid4().hex
                while delimiter in key_line:
                    delimiter += "X"
                quoted_path = self.shell_quote_remote_path(remote_path)
                command = (
                    f"mkdir -p -- \"$HOME\"/.ssh && chmod 700 -- \"$HOME\"/.ssh && "
                    f"mkdir -p -- \"$(dirname -- {quoted_path})\" && "
                    f"cat >> {quoted_path} <<'{delimiter}'\n"
                    f"{key_line}\n{delimiter}\n"
                    f"chmod 600 -- {quoted_path}"
                )
                answer = QMessageBox.question(
                    dlg, "Append SSH public key",
                    f"Append this public key to {remote_path}?\n\nExisting entries will be preserved.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                out, err, code = self.ssh.run(command, sudo=False, timeout=30)
                self.remote_output.append(f"$ cat >> {remote_path}\n{out}{err}\nExit code: {code}")
                if code:
                    raise RuntimeError((err or out).strip() or f"Remote append failed with exit code {code}.")
                QMessageBox.information(dlg, "Append SSH key", "SSH public key appended successfully. Existing authorized_keys entries were preserved.")
                dlg.accept()
            except Exception as exc:
                QMessageBox.critical(dlg, "Append SSH key", str(exc))

        append_button.clicked.connect(append_key)
        dlg.exec()

    @staticmethod
    def pick_ssh_public_key(edit, parent=None):
        ssh_folder = Path.home() / ".ssh"
        start = str(ssh_folder if ssh_folder.is_dir() else Path.home())
        path, _ = QFileDialog.getOpenFileName(
            parent, "Select SSH public-key file", start,
            "SSH public keys (*.pub);;All files (*)"
        )
        if path:
            edit.setText(path)

    @staticmethod
    def shell_quote_remote_path(path):
        path = str(path).strip()
        if path.startswith("~/"):
            return '\"$HOME\"/' + shlex.quote(path[2:])
        if path == "~":
            return '\"$HOME\"'
        return shlex.quote(path)

    def restart_wireguard(self):
        if not self.ssh.connected or not self.current_backend: return
        iface = self.interface_edit.text().strip()
        if QMessageBox.warning(self, "Restart", f"Restart {iface}? This can interrupt SSH.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes: return
        try:
            out, err, code = self.remote_run(f"wg-quick down {shlex.quote(iface)} && wg-quick up {shlex.quote(iface)}")
            self.remote_output.append(out + "\n" + err + f"\nExit code: {code}")
            if code: QMessageBox.warning(self, "Restart", err or out)
        except Exception as e: QMessageBox.critical(self, "Restart", str(e))

    def get_server_public_key(self):
        b = self.current_backend
        if not b and hasattr(self, "work_backend") and self.work_backend.currentData():
            b = self.bs().get(self.work_backend.currentData())
        if not b:
            QMessageBox.warning(self, "Public key", "Select a backend profile first.")
            return
        try:
            private = b.get("server_private_key", "").strip()
            keyfile = self.backend_folder(b) / "server_private.key"
            if keyfile.exists():
                private = read_secret(keyfile)
            if private:
                key = public_from_private(private)
            else:
                if not self.ssh.connected or self.current_backend is None or self.current_backend.get("id") != b.get("id"):
                    raise RuntimeError("No stored server private key. Connect to this backend first so the public key can be queried from WireGuard.")
                iface = self.interface_edit.text().strip() or b.get("interface", "wg0")
                out, err, code = self.remote_run(f"wg show {shlex.quote(iface)} public-key")
                if code:
                    raise RuntimeError((err or out).strip() or "WireGuard did not return a public key. Check that the interface is running.")
                key = out.strip()
            if not key:
                raise RuntimeError("The server public key is empty.")
            b["server_public_key"] = key
            self.bs().save(b)
            if self.current_backend and self.current_backend.get("id") == b.get("id"):
                self.current_backend = b
            QApplication.clipboard().setText(key)
            QMessageBox.information(self, "Public key", "Server public key saved and copied.")
        except Exception as e:
            QMessageBox.critical(self, "Public key", str(e))

    def set_all_peer_checks(self, state):
        if not hasattr(self, "peer_list"):
            return
        checked = state == Qt.CheckState.Checked.value
        for row in range(self.peer_list.rowCount()):
            item = self.peer_list.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def _peer_public_keys_in_client_list(self):
        backend_id = self.current_backend.get("id") if self.current_backend else None
        return {str(c.get("client_public_key", "")).strip()
                for c in self.cs().all()
                if c.get("backend_profile_id") == backend_id and c.get("client_public_key")}

    def refresh_peers(self):
        if not self.ssh.connected or not self.current_backend or not hasattr(self, "peer_list"):
            QMessageBox.warning(self, "LoadClient", "Connect to a backend before loading WireGuard peers.")
            return
        iface = self.interface_edit.text().strip() or "wg0"
        self.peer_list.setRowCount(0)
        self.peer_select_all.blockSignals(True)
        self.peer_select_all.setChecked(False)
        self.peer_select_all.blockSignals(False)
        self.remote_output.append(f"Loading peers from interface {iface}...")
        try:
            out, err, code = self.remote_run(f"wg show {shlex.quote(iface)} dump")
            if code:
                detail = (err or out).strip()
                if not detail:
                    detail = f"Remote command exited with status {code}. Check that '{iface}' exists and that this SSH user can run wg (sudo permission if enabled)."
                raise RuntimeError(detail)
            lines = [line for line in out.splitlines() if line.strip()]
            if not lines:
                raise RuntimeError(f"No output from 'wg show {iface} dump'. Check the interface name and WireGuard installation.")
            known = self._peer_public_keys_in_client_list()
            loaded = 0
            for n, line in enumerate(lines[1:], 1):
                parts = line.split("\t")
                if len(parts) < 4:
                    continue
                pub, allowed = parts[0].strip(), parts[3].strip()
                if not pub:
                    continue
                row = self.peer_list.rowCount()
                self.peer_list.insertRow(row)
                check = QTableWidgetItem()
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Unchecked)
                self.peer_list.setItem(row, 0, check)
                key_item = QTableWidgetItem(pub)
                key_item.setData(Qt.ItemDataRole.UserRole, {"public_key": pub, "allowed_ips": allowed, "number": n})
                self.peer_list.setItem(row, 1, key_item)
                self.peer_list.setItem(row, 2, QTableWidgetItem(allowed or "(none)"))
                status = QTableWidgetItem("[InList]" if pub in known else "Not in list")
                status.setForeground(Qt.GlobalColor.darkGreen if pub in known else Qt.GlobalColor.gray)
                self.peer_list.setItem(row, 3, status)
                loaded += 1

            # Add client profiles belonging to this backend that are not
            # currently present on the live WireGuard interface.
            live_keys = set()
            for row in range(self.peer_list.rowCount()):
                key_item = self.peer_list.item(row, 1)
                if key_item:
                    live_keys.add(str(key_item.text()).strip())
            missing_profiles = [
                c for c in self.cs().all()
                if c.get("backend_profile_id") == self.current_backend.get("id")
                and str(c.get("client_public_key", "")).strip()
                and str(c.get("client_public_key", "")).strip() not in live_keys
            ]
            for client in missing_profiles:
                pub = str(client.get("client_public_key", "")).strip()
                allowed = str(client.get("allowed_ips_on_server") or client.get("address_client") or "").strip()
                row = self.peer_list.rowCount()
                self.peer_list.insertRow(row)
                quick_add = QPushButton("⇐")
                quick_add.setToolTip(f"Add {client.get('name', 'client')} to the live {iface} interface")
                quick_add.setStyleSheet("QPushButton { color: white; background-color: #16803c; font-weight: bold; border-radius: 4px; padding: 3px 9px; } QPushButton:hover { background-color: #1a9b49; }")
                quick_add.setEnabled(bool(allowed))
                quick_add.clicked.connect(lambda checked=False, record=dict(client): self.add_client_profile_to_runtime(record))
                self.peer_list.setCellWidget(row, 0, quick_add)
                name_item = QTableWidgetItem(f"{client.get('name', 'Unnamed client')}  |  {pub}")
                name_item.setData(Qt.ItemDataRole.UserRole, {"client_profile_id": client.get("id"), "public_key": pub, "allowed_ips": allowed})
                self.peer_list.setItem(row, 1, name_item)
                self.peer_list.setItem(row, 2, QTableWidgetItem(allowed or "(no AllowedIPs)"))
                missing_status = QTableWidgetItem("[Client only]")
                missing_status.setForeground(Qt.GlobalColor.darkGreen)
                self.peer_list.setItem(row, 3, missing_status)

            self.remote_output.append(f"Loaded {loaded} WireGuard peer(s) from {iface}.")
            self.remote_output.append(f"{len(missing_profiles)} Client profile(s) are not currently on the live interface; use the green ⇐ button to add one.")
            self.ssh_label.setText(f"Connected · {loaded} peer(s) loaded")
            if loaded == 0:
                self.remote_output.append("The interface responded successfully but currently has no peers.")
        except Exception as e:
            self.remote_output.append(f"LoadClient failed: {e}")
            QMessageBox.critical(self, "LoadClient failed", str(e))

    def add_client_profile_to_runtime(self, client):
        if not self.ssh.connected or not self.current_backend:
            QMessageBox.warning(self, "Add client", "Connect to the matching backend before adding a client.")
            return
        if client.get("backend_profile_id") != self.current_backend.get("id"):
            QMessageBox.warning(self, "Add client", "This Client profile belongs to a different backend.")
            return
        public = str(client.get("client_public_key", "")).strip()
        allowed = str(client.get("allowed_ips_on_server") or client.get("address_client") or "").strip()
        if not public or not allowed:
            QMessageBox.warning(self, "Add client", "The Client profile must have a public key and AllowedIPs.")
            return
        iface = self.interface_edit.text().strip() or "wg0"
        command = (f"wg set {shlex.quote(iface)} peer {shlex.quote(public)} "
                   f"allowed-ips {shlex.quote(allowed)}")
        try:
            out, err, code = self.remote_run(command)
            self.remote_output.append((out + err).strip() + f"\nQuick add {client.get('name', '')}: exit={code}")
            if code:
                QMessageBox.warning(self, "Add client", (err or out or f"Remote command failed ({code}).").strip())
                return
            self.refresh_peers()
        except Exception as exc:
            QMessageBox.critical(self, "Add client", str(exc))

    def selected_peer_records(self):
        selected = []
        for row in range(self.peer_list.rowCount()):
            check = self.peer_list.item(row, 0)
            if check and check.checkState() == Qt.CheckState.Checked:
                key_item = self.peer_list.item(row, 1)
                data = key_item.data(Qt.ItemDataRole.UserRole) if key_item else None
                if data:
                    selected.append(data)
        return selected

    def export_selected_peers(self):
        if not self.current_backend:
            QMessageBox.warning(self, "Exported Client", "Select and connect to a backend first.")
            return
        records = self.selected_peer_records()
        if not records:
            QMessageBox.information(self, "Exported Client", "Select at least one peer using the checkboxes.")
            return
        backend_id = self.current_backend["id"]
        existing = [c for c in self.cs().all() if c.get("backend_profile_id") == backend_id]
        existing_keys = {str(c.get("client_public_key", "")).strip() for c in existing if c.get("client_public_key")}
        created, skipped = [], []
        for peer in records:
            pub = str(peer.get("public_key", "")).strip()
            allowed = str(peer.get("allowed_ips", "")).strip()
            if not pub or not allowed:
                skipped.append(f"{pub or '(empty key)'}: missing public key or AllowedIPs")
                continue
            if pub in existing_keys:
                skipped.append(f"{pub}: already exists (duplicate public key)")
                continue
            try:
                allowed_parts = [x.strip() for x in allowed.split(",") if x.strip()]
                parsed = [ipaddress.ip_interface(x) for x in allowed_parts]
                if not parsed:
                    raise ValueError("AllowedIPs is empty")
                # The Client Address field accepts one interface. Keep the first
                # peer address there and preserve the complete AllowedIPs list in
                # the two routing fields.
                address_client = str(parsed[0])
                network24 = ipaddress.ip_network(f"{parsed[0].ip}/24", strict=False)
                data = {
                    "id": str(uuid.uuid4()),
                    "number": self.cs().next_number(backend_id),
                    "name": f"Imported peer {self.cs().next_number(backend_id)}",
                    "description": "Imported from the active WireGuard interface",
                    "backend_profile_id": backend_id,
                    "address_client": address_client,
                    "allowed_ips_on_client": allowed,
                    "allowed_ips_on_server": allowed,
                    "allowed_ips_for_client": str(network24),
                    "client_public_key": pub,
                    "client_private_key": "",
                    "dns": "8.8.8.8, 8.8.4.4",
                    "persistent_keepalive_seconds": 60,
                    "enabled": True,
                    "use_dns": False,
                    "persistent_keepalive": False,
                    "generate_key_on_create": False,
                }
                self.save_client(data)
                existing_keys.add(pub)
                created.append(f"{data['name']} ({allowed})")
            except Exception as exc:
                skipped.append(f"{pub}: {exc}")
        self.refresh_peers()
        summary = [f"Exported {len(created)} peer(s) to the Client list."]
        if created:
            summary.append("\n".join(created))
        if skipped:
            summary.append("\nSkipped:\n" + "\n".join(skipped))
        QMessageBox.information(self, "Exported Client", "\n\n".join(summary))

    def add_selected_peers(self):
        if not self.ssh.connected or not self.current_backend: return
        backend_id = self.current_backend["id"]
        clients = [c for c in self.cs().all() if c.get("backend_profile_id") == backend_id and c.get("enabled", True)]
        if not clients: QMessageBox.information(self, "Peers", "No enabled client profiles for this backend."); return
        dlg = QDialog(self); dlg.setWindowTitle("Add client peers"); v = QVBoxLayout(dlg)
        mode = QComboBox(); mode.addItems(["From stored client profiles", "Manual"])
        v.addWidget(mode)
        table = QListWidget()
        for c in clients:
            if c.get("client_public_key"):
                item = QListWidgetItem(f"{c.get('name')} | {c.get('client_public_key')} | {c.get('allowed_ips_on_server')}")
                item.setData(Qt.ItemDataRole.UserRole, c); item.setCheckState(Qt.CheckState.Checked)
                table.addItem(item)
        v.addWidget(table)
        manual_key = QLineEdit(); manual_key.setPlaceholderText("Peer public key")
        manual_ips = QLineEdit(); manual_ips.setPlaceholderText("AllowedIPs, e.g. 192.168.192.2/32")
        v.addWidget(manual_key); v.addWidget(manual_ips)
        mode.currentIndexChanged.connect(lambda i: (table.setVisible(i == 0), manual_key.setVisible(i == 1), manual_ips.setVisible(i == 1)))
        manual_key.hide(); manual_ips.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); v.addWidget(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted: return
        pairs = []
        if mode.currentIndex() == 0:
            pairs = [(table.item(i).data(Qt.ItemDataRole.UserRole)["client_public_key"],
                      table.item(i).data(Qt.ItemDataRole.UserRole)["allowed_ips_on_server"])
                     for i in range(table.count()) if table.item(i).checkState() == Qt.CheckState.Checked]
        else:
            pairs = [(manual_key.text().strip(), manual_ips.text().strip())]
        for pub, ips in pairs:
            if not pub or not ips: continue
            out, err, code = self.remote_run(f"wg set {shlex.quote(self.interface_edit.text().strip())} peer {shlex.quote(pub)} allowed-ips {shlex.quote(ips)}")
            self.remote_output.append(out + err + f"peer add exit={code}")
            if code: QMessageBox.warning(self, "Add peer", err or out)
        self.refresh_peers()

    def remove_selected_peers(self):
        selected = self.selected_peer_records()
        if not selected:
            return
        if QMessageBox.warning(self, "Remove", f"Remove {len(selected)} selected peer(s) from runtime interface?",
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        for peer in selected:
            pub = peer["public_key"]
            out, err, code = self.remote_run(f"wg set {shlex.quote(self.interface_edit.text().strip())} peer {shlex.quote(pub)} remove")
            self.remote_output.append(out + err + f"peer remove exit={code}")
        self.refresh_peers()

    def page_client(self):
        p = QWidget(); v = QVBoxLayout(p); v.addWidget(QLabel("Client profiles"))
        row = QHBoxLayout(); row.addWidget(QLabel("Backend profile"))
        self.client_backend = QComboBox(); self.client_backend.currentIndexChanged.connect(self.refresh_clients)
        row.addWidget(self.client_backend, 1); v.addLayout(row)
        bar = QHBoxLayout()
        self.client_select_all = QCheckBox("Select all profiles")
        self.client_select_all.setTristate(True)
        self.client_select_all.setCheckState(Qt.CheckState.Unchecked)
        self.client_select_all.clicked.connect(self.toggle_all_client_checks)
        bar.addWidget(self.client_select_all)
        actions = [("Load", self.refresh_clients), ("New", self.new_client), ("Edit", self.edit_client),
                   ("Duplicate", self.duplicate_client), ("Delete", self.delete_clients),
                   ("Enable", lambda: self.set_client_enabled(True)),
                   ("Disable", lambda: self.set_client_enabled(False)),
                   ("Generate client config", self.generate_client_configs),
                   ("Generate server config", self.generate_local_server_config),
                   ("Fix client config", self.fix_client_configs)]
        for label, fn in actions:
            b = QPushButton(label); b.clicked.connect(fn); bar.addWidget(b)
        v.addLayout(bar)
        self.client_list = QListWidget(); self.client_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.client_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.client_list.customContextMenuRequested.connect(self.client_context_menu)
        v.addWidget(self.client_list, 1)
        return p

    def open_client_folder(self, client):
        try:
            backend = self.bs().get(client.get("backend_profile_id", ""))
            if not backend:
                raise ValueError(f"Backend profile is missing for {client.get('name', 'client')}.")
            self.open_path(self.client_folder(client, backend))
        except Exception as exc:
            QMessageBox.warning(self, "Open base folder", str(exc))

    def toggle_all_client_checks(self, checked):
        if not hasattr(self, "client_list"):
            return
        for index in range(self.client_list.count()):
            item = self.client_list.item(index)
            row = self.client_list.itemWidget(item)
            checkbox = row.findChild(QCheckBox, "client_profile_checkbox") if row else None
            if checkbox is not None:
                checkbox.setChecked(bool(checked))
        self.update_client_master_checkbox()

    def update_client_master_checkbox(self, *_):
        if not hasattr(self, "client_select_all") or not hasattr(self, "client_list"):
            return
        checks = []
        for index in range(self.client_list.count()):
            row = self.client_list.itemWidget(self.client_list.item(index))
            checkbox = row.findChild(QCheckBox, "client_profile_checkbox") if row else None
            if checkbox is not None:
                checks.append(checkbox.isChecked())
        checked_count = sum(checks)
        state = (Qt.CheckState.Checked if checks and checked_count == len(checks)
                 else Qt.CheckState.PartiallyChecked if checked_count
                 else Qt.CheckState.Unchecked)
        self.client_select_all.blockSignals(True)
        self.client_select_all.setCheckState(state)
        self.client_select_all.blockSignals(False)

    def client_context_menu(self, position):
        item = self.client_list.itemAt(position)
        if item is None:
            return
        if not item.isSelected():
            self.client_list.setCurrentItem(item)
        menu = QMenu(self)
        open_action = menu.addAction("Open base folder")
        chosen = menu.exec(self.client_list.mapToGlobal(position))
        if chosen == open_action:
            client = item.data(Qt.ItemDataRole.UserRole)
            try:
                backend = self.bs().get(client.get("backend_profile_id", ""))
                if not backend:
                    raise ValueError("Client's backend profile is missing.")
                self.open_path(self.client_folder(client, backend))
            except Exception as exc:
                QMessageBox.warning(self, "Open base folder", str(exc))

    def refresh_clients(self, *_):
        if not hasattr(self, "client_list"): return
        self.client_list.clear()
        backend_id = self.client_backend.currentData()
        for c in self.cs().all():
            if backend_id and c.get("backend_profile_id") != backend_id: continue
            b = self.bs().get(c.get("backend_profile_id", "")) or {}
            description = (f"{c.get('number')} || {c.get('name')} || {c.get('address_client')} || "
                           f"{'Enabled' if c.get('enabled', True) else 'Disabled'} || {b.get('name', 'missing backend')}")
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, c)
            item.setSizeHint(QSize(100, 38))
            self.client_list.addItem(item)

            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(6, 2, 6, 2)
            row_layout.setSpacing(8)
            checkbox = QCheckBox()
            checkbox.setObjectName("client_profile_checkbox")
            checkbox.setChecked(False)
            checkbox.toggled.connect(self.update_client_master_checkbox)
            label = QLabel(description)
            label.setMinimumWidth(0)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            row_widget.mousePressEvent = lambda event, target=item: self.client_list.setCurrentItem(target)
            open_button = QPushButton("Open base folder")
            open_button.setToolTip("Open this Client profile's base folder")
            open_button.clicked.connect(lambda _=False, client=c: self.open_client_folder(client))
            row_layout.addWidget(checkbox)
            row_layout.addWidget(label, 1)
            row_layout.addWidget(open_button)
            self.client_list.setItemWidget(item, row_widget)
        self.update_client_master_checkbox()
        self.update_client_row_highlight()

    def update_client_row_highlight(self, *_):
        if not hasattr(self, "client_list"):
            return
        accent = {
            "Minimal": "#8b9bb4", "Material": "#6750a4", "Nord": "#88c0d0", "Dracula": "#bd93f9",
            "Solarized": "#268bd2", "Ocean": "#2196a6", "Forest": "#4f9b70", "Tokyo Night": "#7aa2f7",
            "Catppuccin": "#cba6f7", "Gruvbox": "#d79921", "Everforest": "#a7c080", "Monokai": "#a6e22e",
            "One Dark": "#61afef", "GitHub": "#0969da", "Rosé Pine": "#c4a7e7", "Synthwave": "#ff7edb",
            "Cyberpunk": "#fcee0a", "Slate": "#94a3b8", "Mint": "#34d399", "Amber": "#f59e0b", "Crimson": "#f87171",
        }.get(self.settings.color_mode, "#8b9bb4")
        for index in range(self.client_list.count()):
            item = self.client_list.item(index)
            selected = item.isSelected()
            row = self.client_list.itemWidget(item)
            color = QColor(accent)
            color.setAlpha(55)
            item.setBackground(color if selected else QColor("transparent"))
            if row:
                row.setStyleSheet(f"background-color: rgba({color.red()},{color.green()},{color.blue()},55); border-radius: 6px;" if selected else "background: transparent;")

    def selected_clients(self):
        if not hasattr(self, "client_list"):
            return []
        checked = []
        for index in range(self.client_list.count()):
            item = self.client_list.item(index)
            row = self.client_list.itemWidget(item)
            checkbox = row.findChild(QCheckBox, "client_profile_checkbox") if row else None
            if checkbox is not None and checkbox.isChecked():
                checked.append(item.data(Qt.ItemDataRole.UserRole))
        if checked:
            return checked
        return [x.data(Qt.ItemDataRole.UserRole) for x in self.client_list.selectedItems()]

    def client_fields(self):
        return [("name", "Name", ""), ("description", "Description", ""),
                ("address_client", "AddressClient", "192.168.192.2/32"),
                ("allowed_ips_on_client", "AllowedIps_OnClient", "192.168.192.2/32"),
                ("allowed_ips_on_server", "AllowedIps_OnServer", "192.168.192.2/32"),
                ("allowed_ips_for_client", "AllowedIps_ForClient", "192.168.192.1/24, 192.168.50.169/32"),
                ("dns", "DNS", "8.8.8.8, 8.8.4.4"),
                ("persistent_keepalive_seconds", "PersistentKeepalive seconds", "60")]

    def client_checks(self):
        return [("enabled", "Master switch: Enabled", True), ("use_dns", "Include DNS", False),
                ("persistent_keepalive", "PersistentKeepalive", False),
                ("generate_key_on_create", "Generate key pair on create", True)]

    def client_dialog(self, data=None, editing=False):
        d = dict(data or {})
        backends = self.bs().all()
        dlg = QDialog(self); dlg.setWindowTitle("Client profile"); dlg.resize(600, 650)
        v = QVBoxLayout(dlg)
        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(8)
        combo = QComboBox()
        for b in backends:
            combo.addItem(
                f"{b.get('number')} || {b.get('name')} || {b.get('backend_ip')} || Server Address: {b.get('address', 'not set')}",
                b["id"]
            )
        ix = combo.findData(d.get("backend_profile_id", self.client_backend.currentData() if hasattr(self, "client_backend") else None))
        if ix >= 0: combo.setCurrentIndex(ix)
        form.addRow("Backend profile", combo)
        edits = {}
        for key, label, default in self.client_fields():
            if key == "description":
                e = QTextEdit()
                e.setPlainText(str(d.get(key, default)))
                e.setFixedHeight(58)
                e.document().setDocumentMargin(2)
            else:
                e = QLineEdit(str(d.get(key, default)))
            edits[key] = e
            form.addRow(label, e)

        # Key material is editable only when editing an existing client.
        # New clients continue to use the Generate key pair on create option.
        if editing:
            for key, label in (("client_public_key", "Public key"),
                               ("client_private_key", "Private key")):
                field = QLineEdit(str(d.get(key, "")))
                # Public key is deliberately visible by default; private key remains masked.
                if key == "client_private_key":
                    field.setEchoMode(QLineEdit.EchoMode.Password)
                    show = QPushButton("Show")
                    show.setCheckable(True)
                    show.toggled.connect(
                        lambda checked, edit=field, button=show:
                        (edit.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password),
                         button.setText("Hide" if checked else "Show"))
                    )
                holder = QWidget()
                line = QHBoxLayout(holder)
                line.setContentsMargins(0, 0, 0, 0)
                line.setSpacing(4)
                field.setFixedHeight(30)
                line.addWidget(field, 1)
                if key == "client_private_key":
                    line.addWidget(show)
                copy_button = QPushButton("Copy")
                copy_button.setFixedSize(58, 28)
                copy_button.clicked.connect(lambda _=False, edit=field: QApplication.clipboard().setText(edit.text()))
                line.addWidget(copy_button)
                edits[key] = field
                form.addRow(label, holder)

        # Keep all form rows grouped at their natural height. This prevents
        # Qt from stretching the Public key / Private key rows apart.
        v.addWidget(form_widget, 0, Qt.AlignmentFlag.AlignTop)

        # New profiles are prefilled from the selected backend's WireGuard
        # Server Address. Existing profile values remain untouched until the
        # user explicitly changes the backend selection.
        def fill_client_network_fields(*_):
            backend = self.bs().get(combo.currentData()) if combo.currentData() else None
            if not backend:
                return
            try:
                interface = ipaddress.ip_interface(backend.get("address", ""))
                network = interface.network
                used = set()
                for profile in self.cs().all():
                    if profile.get("backend_profile_id") != backend.get("id"):
                        continue
                    try:
                        used.add(ipaddress.ip_interface(profile.get("address_client", "")).ip)
                    except ValueError:
                        pass
                # Allocate the first available host after the server address.
                candidate_int = int(network.network_address) + 1
                server_ip = interface.ip
                max_int = int(network.broadcast_address) if network.version == 4 else (1 << network.max_prefixlen) - 1
                while candidate_int <= max_int:
                    candidate = ipaddress.ip_address(candidate_int)
                    if candidate != server_ip and candidate not in used:
                        break
                    candidate_int += 1
                else:
                    raise ValueError(f"No free client address remains in {network}.")
                host_prefix = 32 if network.version == 4 else 128
                client_address = f"{candidate}/{host_prefix}"
                edits["address_client"].setText(client_address)
                edits["allowed_ips_on_client"].setText(client_address)
                edits["allowed_ips_on_server"].setText(client_address)
                edits["allowed_ips_for_client"].setText(str(network))
            except Exception as exc:
                QMessageBox.warning(dlg, "Server Address", f"Cannot derive client network settings from the selected backend: {exc}")

        if not d:
            fill_client_network_fields()
        combo.currentIndexChanged.connect(fill_client_network_fields)
        checks = {}
        for key, label, default in self.client_checks():
            if editing and key == "generate_key_on_create":
                continue
            cb = QCheckBox(label); cb.setChecked(bool(d.get(key, default))); checks[key] = cb; v.addWidget(cb)
        dialog_actions = QHBoxLayout()
        if editing:
            generate_button = QPushButton("Gen NewKey")
            generate_button.setToolTip("Generate a new client key pair and replace both key fields")

            def generate_new_client_keypair():
                answer = QMessageBox.question(
                    dlg, "Generate new client keys",
                    "Generate a new WireGuard key pair and replace the existing client keys?\n\nThe corresponding server peer will need to be updated.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                try:
                    private_key, public_key = generate_keypair()
                    edits["client_public_key"].setText(public_key)
                    edits["client_private_key"].setText(private_key)
                except Exception as exc:
                    QMessageBox.critical(dlg, "Generate client keys", str(exc))

            generate_button.clicked.connect(generate_new_client_keypair)
            dialog_actions.addWidget(generate_button)
        dialog_actions.addStretch(1)
        save_button = QPushButton("Save")
        cancel_button = QPushButton("Cancel")
        save_button.clicked.connect(dlg.accept)
        cancel_button.clicked.connect(dlg.reject)
        dialog_actions.addWidget(save_button)
        dialog_actions.addWidget(cancel_button)
        v.addLayout(dialog_actions)
        if dlg.exec() != QDialog.DialogCode.Accepted: return None
        data = {k:(e.toPlainText() if isinstance(e, QTextEdit) else e.text()).strip()
                for k,e in edits.items()}
        if not editing:
            data["client_public_key"] = d.get("client_public_key", "")
            data["client_private_key"] = d.get("client_private_key", "")
        data["backend_profile_id"] = combo.currentData()
        data.update({k:c.isChecked() for k,c in checks.items()})
        try:
            ipaddress.ip_interface(data["address_client"])
            for key in ("allowed_ips_on_client", "allowed_ips_on_server", "allowed_ips_for_client"):
                for part in data[key].split(","): ipaddress.ip_network(part.strip(), strict=False)
            data["persistent_keepalive_seconds"] = int(data["persistent_keepalive_seconds"])
            if editing:
                private_key = data.get("client_private_key", "").strip()
                public_key = data.get("client_public_key", "").strip()
                if private_key and not public_key:
                    public_key = public_from_private(private_key)
                    data["client_public_key"] = public_key
                elif private_key and public_key and public_from_private(private_key) != public_key:
                    raise ValueError("The public key does not match the private key.")
                # A public-key-only profile is valid. This is useful for imported
                # peers where the private key is intentionally not stored locally.
            if not data["name"]: raise ValueError("Client name is required.")
            if not data["backend_profile_id"]: raise ValueError("Select a backend profile.")
        except Exception as e:
            QMessageBox.warning(self, "Client profile", str(e)); return None
        return data

    def save_client(self, data, old=None):
        if old:
            data["id"], data["number"] = old["id"], old["number"]
        else:
            data["id"] = str(uuid.uuid4())
            data["number"] = self.cs().next_number(data["backend_profile_id"])
        existing = [c for c in self.cs().all() if c.get("backend_profile_id") == data["backend_profile_id"] and c.get("id") != data["id"]]
        duplicate = duplicate_ip(data["address_client"], existing)
        if duplicate: raise ValueError(f"Address already assigned to {duplicate}.")
        b = self.bs().get(data["backend_profile_id"])
        if not b: raise ValueError("Backend profile does not exist.")
        folder = self.client_folder(data, b); data["base_folder"] = str(folder)
        if data.get("client_private_key"):
            write_secret(folder / "client_private.key", data["client_private_key"])
        if data.get("client_public_key"):
            write_secret(folder / "client_public.key", data["client_public_key"])
        if data.get("generate_key_on_create") and not data.get("client_private_key"):
            private, public = generate_keypair()
            data["client_private_key"], data["client_public_key"] = private, public
            write_secret(folder / "client_private.key", private)
            write_secret(folder / "client_public.key", public)
        self.cs().save(data); self.refresh_clients()

    def new_client(self):
        if not self.bs().all(): QMessageBox.warning(self, "Client", "Create a backend first."); return
        d = self.client_dialog()
        if d:
            try: self.save_client(d)
            except Exception as e: QMessageBox.critical(self, "Client", str(e))

    def edit_client(self):
        selected = self.selected_clients()
        if not selected: return
        old = selected[0]; d = self.client_dialog(old, editing=True)
        if d:
            try: self.save_client(d, old)
            except Exception as e: QMessageBox.critical(self, "Client", str(e))

    def duplicate_client(self):
        selected = self.selected_clients()
        if not selected: return
        d = {k:v for k,v in selected[0].items() if not k.startswith("_")}
        d["name"] += "_dup"; d["address_client"] = ""; d["client_private_key"] = ""; d["client_public_key"] = ""
        d = self.client_dialog(d)
        if d:
            try: self.save_client(d)
            except Exception as e: QMessageBox.critical(self, "Duplicate", str(e))

    def delete_clients(self):
        selected = self.selected_clients()
        if not selected: return
        if QMessageBox.question(self, "Delete", f"Delete {len(selected)} profile(s)? Key folders remain on disk.") != QMessageBox.StandardButton.Yes: return
        for c in selected: self.cs().delete(c)
        self.refresh_clients()

    def set_client_enabled(self, enabled):
        for c in self.selected_clients():
            c["enabled"] = enabled; self.cs().save(c)
        self.refresh_clients()

    def generate_client_configs(self):
        selected = self.selected_clients() or [c for c in self.cs().all() if c.get("enabled", True)]
        count = 0
        for c in selected:
            if not c.get("enabled", True): continue
            b = self.bs().get(c.get("backend_profile_id", ""))
            if not b: continue
            public = b.get("server_public_key", "")
            if not public: continue
            endpoint_ip = b.get("backend_public_ip") or b.get("backend_ip")
            endpoint = f"{endpoint_ip}:{b.get('listen_port', 51820)}"
            path = self.client_folder(c, b) / (c.get("name", "client") + ".conf")
            path.write_text(client_config(c, public, endpoint), encoding="utf-8")
            count += 1
        QMessageBox.information(self, "Client configs", f"Generated {count} config(s).")

    def generate_local_server_config(self):
        selected = self.selected_clients()
        backend_ids = {c["backend_profile_id"] for c in selected} if selected else ({self.client_backend.currentData()} if self.client_backend.currentData() else {b["id"] for b in self.bs().all()})
        count = 0
        for ident in backend_ids:
            b = self.bs().get(ident)
            if not b: continue
            private = b.get("server_private_key", "")
            keyfile = self.backend_folder(b) / "server_private.key"
            if keyfile.exists(): private = read_secret(keyfile)
            if not private: continue
            clients = [c for c in self.cs().all() if c.get("backend_profile_id") == ident]
            path = self.backend_folder(b) / f"{b.get('interface', 'wg0')}.conf"
            path.write_text(server_config(b, clients, private), encoding="utf-8")
            count += 1
        QMessageBox.information(self, "Server config", f"Generated {count} local server config(s).")

    def fix_client_configs(self):
        selected = self.selected_clients()
        if not selected: QMessageBox.warning(self, "Subnet migration", "Select client profiles."); return
        ids = {c["backend_profile_id"] for c in selected}
        if len(ids) != 1: QMessageBox.warning(self, "Subnet migration", "Select clients from one backend."); return
        b = self.bs().get(next(iter(ids)))
        old = b.get("address", "")
        new, ok = QInputDialog.getText(self, "Subnet migration", "New server address:", text=old)
        if not ok: return
        try:
            import ipaddress
            old_net = str(ipaddress.ip_interface(old).network)
            new_net = str(ipaddress.ip_interface(new).network)
            changes = []
            for c in selected:
                updated = dict(c)
                for field in ("address_client", "allowed_ips_on_client", "allowed_ips_on_server", "allowed_ips_for_client"):
                    updated[field] = migrate_list(c.get(field, ""), old_net, new_net)
                changes.append((c, updated))
            summary = "\n".join(f"{a['name']}: {a['address_client']} -> {z['address_client']}" for a,z in changes)
            if QMessageBox.question(self, "Confirm migration", f"{old_net} -> {new_net}\n\n{summary}\n\nApply changes?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes: return
            b["address"] = new; self.bs().save(b)
            for _, updated in changes: self.cs().save(updated)
            self.refresh_clients()
            QMessageBox.information(self, "Migration", "Selected profiles migrated. Unrelated routes were preserved.")
        except Exception as e: QMessageBox.critical(self, "Migration", str(e))

    def get_public_key_server(self):
        selected = self.selected_clients() if hasattr(self, "client_list") else []
        backend_id = selected[0].get("backend_profile_id") if selected else self.client_backend.currentData()
        b = self.bs().get(backend_id) if backend_id else None
        if not b:
            QMessageBox.warning(self, "Public key", "Select a backend or one of its client profiles first.")
            return
        private = b.get("server_private_key", "").strip()
        keyfile = self.backend_folder(b) / "server_private.key"
        try:
            if keyfile.exists():
                private = read_secret(keyfile)
            if private:
                key = public_from_private(private)
                b["server_public_key"] = key
                self.bs().save(b)
            elif self.ssh.connected and self.current_backend and self.current_backend.get("id") == backend_id:
                iface = self.interface_edit.text().strip() or b.get("interface", "wg0")
                out, err, code = self.remote_run(f"wg show {shlex.quote(iface)} public-key")
                if code:
                    raise RuntimeError((err or out).strip() or "WireGuard did not return a public key.")
                key = out.strip()
                b["server_public_key"] = key
                self.bs().save(b)
            else:
                key = b.get("server_public_key", "")
            if not key:
                raise RuntimeError("No public key is stored. Generate/import the server key pair or connect to the backend with the interface running.")
            QApplication.clipboard().setText(key)
            QMessageBox.information(self, "Public key", "Server public key copied.")
        except Exception as e:
            QMessageBox.critical(self, "Public key", str(e))

    def page_unity(self):
        p = QWidget(); v = QVBoxLayout(p)
        v.addWidget(QLabel("Unity"))
        v.addWidget(QLabel("Reserved for multi-backend bulk actions and synchronization workflows."))
        v.addStretch()
        return p

    def refresh_all(self):
        self.refresh_backend()
        self.refresh_clients()

    @staticmethod
    def select_all(widget, state):
        for i in range(widget.count()):
            item = widget.item(i)
            row = widget.itemWidget(item)
            checkbox = row.findChild(QCheckBox) if row else None
            if checkbox is not None:
                checkbox.setChecked(state)
            else:
                item.setSelected(state)

    def closeEvent(self, event):
        self.ssh.disconnect()
        event.accept()

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("WireGuard Manager")
    app.setStyle("Fusion")
    settings = Settings.load(Path.cwd() / "store" / "setting.json")
    window = MainWindow(settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
