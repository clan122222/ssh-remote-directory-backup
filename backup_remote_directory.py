from __future__ import annotations

import argparse
import getpass
import re
import sys
import time
from pathlib import Path

import paramiko
from paramiko.ssh_exception import SSHException


DEFAULT_PORT = 22


def prompt_non_empty(prompt_text: str) -> str:
    while True:
        value = input(prompt_text).strip()
        if value:
            return value
        print("Значение не должно быть пустым.")


def prompt_port(default: int = DEFAULT_PORT) -> int:
    while True:
        raw = input(f"SSH порт [{default}]: ").strip()
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= 65535:
            return int(raw)
        print("Введите корректный TCP порт от 1 до 65535.")


def prompt_yes_no(prompt_text: str, default: bool = False) -> bool:
    suffix = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{prompt_text} [{suffix}]: ").strip().lower()
        if not raw:
            return default
        if raw in {"y", "yes", "д", "да"}:
            return True
        if raw in {"n", "no", "н", "нет"}:
            return False
        print("Ответьте yes или no.")


def sanitize_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    return cleaned.strip("._-") or "backup"


def build_tar_command(remote_dir: str, use_sudo: bool) -> str:
    quoted_remote = remote_dir.replace("'", "'\"'\"'")
    base = f"tar -czf - -C / '{quoted_remote.lstrip('/')}'"
    if remote_dir == "/":
        base = "tar -czf - /"
    if use_sudo:
        return f"sudo -S -p '' {base}"
    return base


def build_local_backup_name(host: str, remote_dir: str, timestamp: str | None = None) -> str:
    effective_timestamp = timestamp or time.strftime("%Y%m%d-%H%M%S")
    return f"{sanitize_name(host)}_{sanitize_name(remote_dir)}_{effective_timestamp}.tar.gz"


def create_ssh_client(accept_new_host_key: bool) -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    if accept_new_host_key:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    return client


def is_unknown_host_key_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return (
        "not found in known_hosts" in message
        or "server" in message
        and "not found" in message
        and "known_hosts" in message
    )


def stream_backup(
    host: str,
    port: int,
    username: str,
    password: str,
    remote_dir: str,
    local_dir: Path,
    use_sudo: bool,
    sudo_password: str | None,
    accept_new_host_key: bool,
) -> Path:
    local_dir.mkdir(parents=True, exist_ok=True)

    local_name = build_local_backup_name(host, remote_dir)
    local_path = local_dir / local_name

    client = create_ssh_client(accept_new_host_key)

    print(f"\nПодключение к {host}:{port} ...")
    client.connect(
        hostname=host,
        port=port,
        username=username,
        password=password,
        timeout=20,
        auth_timeout=20,
        banner_timeout=20,
        look_for_keys=False,
        allow_agent=False,
    )

    command = build_tar_command(remote_dir, use_sudo)
    print(f"Запуск архивации: {remote_dir}")

    stdin, stdout, stderr = client.exec_command(command)
    channel = stdout.channel
    channel.settimeout(30)

    if use_sudo:
        if not sudo_password:
            client.close()
            raise RuntimeError("Для sudo нужен пароль sudo.")
        stdin.write(sudo_password + "\n")
        stdin.flush()
    stdin.close()

    bytes_written = 0
    last_report = time.time()

    try:
        with local_path.open("wb") as local_file:
            while True:
                if channel.recv_ready():
                    chunk = channel.recv(65536)
                    if chunk:
                        local_file.write(chunk)
                        bytes_written += len(chunk)
                        now = time.time()
                        if now - last_report >= 1:
                            print(f"Скачано: {bytes_written / 1024 / 1024:.2f} MiB", end="\r", flush=True)
                            last_report = now

                if channel.exit_status_ready() and not channel.recv_ready():
                    break

                time.sleep(0.05)

        exit_code = channel.recv_exit_status()
        error_output = stderr.read().decode("utf-8", errors="ignore").strip()
        if exit_code != 0:
            if local_path.exists():
                local_path.unlink(missing_ok=True)
            raise RuntimeError(error_output or f"Удалённая команда завершилась с кодом {exit_code}")
    finally:
        client.close()
        print()

    if bytes_written == 0:
        local_path.unlink(missing_ok=True)
        raise RuntimeError("Архив получился пустым. Проверь путь и права доступа.")

    return local_path


def stream_backup_with_known_host_prompt(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    remote_dir: str,
    local_dir: Path,
    use_sudo: bool,
    sudo_password: str | None,
    accept_new_host_key: bool,
    non_interactive: bool,
) -> Path:
    try:
        return stream_backup(
            host=host,
            port=port,
            username=username,
            password=password,
            remote_dir=remote_dir,
            local_dir=local_dir,
            use_sudo=use_sudo,
            sudo_password=sudo_password,
            accept_new_host_key=accept_new_host_key,
        )
    except SSHException as exc:
        if accept_new_host_key or non_interactive or not is_unknown_host_key_error(exc):
            raise

        print()
        print("Сервер ещё не сохранён в SSH known_hosts.")
        print("Это защита от подключения к неизвестному или подменённому серверу.")
        print()
        print(f"Сервер: {host}:{port}")
        print()
        print("Если это ваш сервер и вы доверяете подключению, можно принять SSH host key и повторить.")
        if not prompt_yes_no("Доверять этому серверу и продолжить", default=False):
            raise RuntimeError("Подключение остановлено: SSH host key не принят.") from exc

        return stream_backup(
            host=host,
            port=port,
            username=username,
            password=password,
            remote_dir=remote_dir,
            local_dir=local_dir,
            use_sudo=use_sudo,
            sudo_password=sudo_password,
            accept_new_host_key=True,
        )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Бэкап директории с Linux-сервера по SSH в локальный tar.gz архив."
    )
    parser.add_argument("--host", help="IP или домен сервера")
    parser.add_argument("--port", type=int, default=None, help="SSH порт, по умолчанию 22")
    parser.add_argument("--username", help="SSH логин")
    parser.add_argument("--remote-dir", help="Полный путь папки на сервере")
    parser.add_argument("--local-dir", help="Локальная папка, куда сохранить архив")
    parser.add_argument("--use-sudo", action="store_true", help="Запускать tar через sudo")
    parser.add_argument(
        "--accept-new-host-key",
        action="store_true",
        help="Автоматически доверять новому SSH host key. Используйте только если доверяете серверу.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Не задавать вопросы. Все обязательные параметры должны быть переданы флагами.",
    )
    return parser.parse_args(argv)


def collect_runtime_config(args: argparse.Namespace) -> dict[str, object]:
    non_interactive = args.non_interactive

    def resolve_value(current: str | None, prompt_text: str) -> str:
        if current:
            return current
        if non_interactive:
            raise ValueError(f"Нужно передать параметр {prompt_text} в non-interactive режиме.")
        return prompt_non_empty(prompt_text)

    host = resolve_value(args.host, "Сервер (IP или домен): ")

    port = args.port
    if port is None:
        if non_interactive:
            port = DEFAULT_PORT
        else:
            port = prompt_port()
    if not 1 <= int(port) <= 65535:
        raise ValueError("SSH порт должен быть от 1 до 65535.")

    username = resolve_value(args.username, "Логин SSH: ")
    remote_dir = resolve_value(args.remote_dir, "Полный путь папки на сервере: ")
    local_dir_raw = resolve_value(args.local_dir, "Полный путь локальной папки для бэкапа: ")

    password = getpass.getpass("Пароль SSH: ")

    use_sudo = args.use_sudo
    if not non_interactive and not args.use_sudo:
        use_sudo = prompt_yes_no("Использовать sudo для чтения папки", default=False)

    sudo_password = None
    if use_sudo:
        sudo_password = getpass.getpass("Пароль sudo (Enter = тот же, что SSH): ")
        if not sudo_password:
            sudo_password = password

    return {
        "host": host,
        "port": int(port),
        "username": username,
        "password": password,
        "remote_dir": remote_dir,
        "local_dir": Path(local_dir_raw).expanduser(),
        "use_sudo": use_sudo,
        "sudo_password": sudo_password,
        "accept_new_host_key": args.accept_new_host_key,
        "non_interactive": non_interactive,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    print("=== Бэкап директории с Linux-сервера по SSH ===")

    try:
        runtime = collect_runtime_config(args)
        saved_path = stream_backup_with_known_host_prompt(**runtime)
    except KeyboardInterrupt:
        print("\nОперация отменена пользователем.")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"\nОшибка: {exc}")
        return 1

    print("Бэкап успешно сохранён:")
    print(saved_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
