from __future__ import annotations

from pathlib import PurePosixPath
from typing import Optional, Tuple

import paramiko


class SSHExecutor:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.client: Optional[paramiko.SSHClient] = None
        self.sftp: Optional[paramiko.SFTPClient] = None

    def connect(self) -> None:
        ssh = self.cfg["ssh"]
        client = paramiko.SSHClient()

        if ssh.get("strict_host_key_checking", False):
            kh = ssh.get("known_hosts_file")
            if kh:
                client.load_host_keys(kh)
            else:
                client.load_system_host_keys()
        else:
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        client.connect(
            hostname=ssh["host"],
            port=ssh.get("port", 22),
            username=ssh["username"],
            password=ssh.get("password"),
            key_filename=ssh.get("key_filename"),
            timeout=ssh.get("connect_timeout_seconds", 20),
            look_for_keys=True,
            allow_agent=True,
        )
        self.client = client
        self.sftp = client.open_sftp()

    def close(self) -> None:
        if self.sftp is not None:
            self.sftp.close()
        if self.client is not None:
            self.client.close()
        self.sftp = None
        self.client = None

    def __enter__(self) -> "SSHExecutor":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def run(self, command: str, timeout: Optional[int] = None) -> Tuple[int, str, str]:
        if self.client is None:
            raise RuntimeError("SSH client is not connected")

        stdin, stdout, stderr = self.client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        exit_code = stdout.channel.recv_exit_status()
        return exit_code, out, err

    def read_text(self, remote_path: str) -> str:
        if self.sftp is None:
            raise RuntimeError("SFTP client is not connected")

        with self.sftp.open(remote_path, "r") as f:
            data = f.read()
            if isinstance(data, bytes):
                return data.decode("utf-8", errors="replace")
            return data

    def upload_bytes(self, remote_path: str, data: bytes) -> None:
        if self.sftp is None:
            raise RuntimeError("SFTP client is not connected")

        parent = str(PurePosixPath(remote_path).parent)
        self.ensure_dir(parent)
        with self.sftp.open(remote_path, "wb") as f:
            f.write(data)

    def ensure_dir(self, remote_dir: str) -> None:
        if self.client is None:
            raise RuntimeError("SSH client is not connected")
        self.run(f'mkdir -p "{remote_dir}"')

    def path_exists(self, remote_path: str) -> bool:
        if self.sftp is None:
            raise RuntimeError("SFTP client is not connected")
        try:
            self.sftp.stat(remote_path)
            return True
        except FileNotFoundError:
            return False
