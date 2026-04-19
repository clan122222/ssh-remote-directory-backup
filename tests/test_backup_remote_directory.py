import unittest

from backup_remote_directory import (
    build_local_backup_name,
    build_tar_command,
    is_unknown_host_key_error,
    sanitize_name,
)


class BackupScriptTests(unittest.TestCase):
    def test_sanitize_name_keeps_safe_chars(self) -> None:
        self.assertEqual(sanitize_name("server-1.example.com"), "server-1.example.com")

    def test_sanitize_name_replaces_unsafe_chars(self) -> None:
        self.assertEqual(sanitize_name("/etc/x-ui"), "etc_x-ui")

    def test_build_tar_command_without_sudo(self) -> None:
        self.assertEqual(build_tar_command("/etc/x-ui", False), "tar -czf - -C / 'etc/x-ui'")

    def test_build_tar_command_for_root(self) -> None:
        self.assertEqual(build_tar_command("/", False), "tar -czf - /")

    def test_build_local_backup_name(self) -> None:
        self.assertEqual(
            build_local_backup_name("server", "/etc/x-ui", timestamp="20260419-210000"),
            "server_etc_x-ui_20260419-210000.tar.gz",
        )

    def test_detects_unknown_host_key_error(self) -> None:
        self.assertTrue(
            is_unknown_host_key_error(RuntimeError("Server '[1.2.3.4]:2222' not found in known_hosts"))
        )

    def test_does_not_treat_random_ssh_error_as_unknown_host(self) -> None:
        self.assertFalse(is_unknown_host_key_error(RuntimeError("Authentication failed")))


if __name__ == "__main__":
    unittest.main()
