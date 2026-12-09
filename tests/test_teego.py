"""Offline optional installer coverage (never run the main installer)."""
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
INSTALLER = (ROOT / 'install.sh').read_text()
OPTIONAL = INSTALLER.split('install_teego() {', 1)[1].split('\n# Micro', 1)[0]
FUNCTION, GUARD = OPTIONAL.split('\nif [ "${MY_ZSH_INSTALL_TEEGO', 1)


class TeegoInstallerTests(unittest.TestCase):
    def run_install(self, body, include_guard=False, **variables):
        fixture = r'''
set -e
uname() {
  case "$1" in -s) echo Linux;; -m) echo "${MACHINE:-x86_64}";; -o) echo GNU/Linux;; esac
}
download_file() {
  printf '%s\n' "$1" >> "$HOME/urls"
  [[ ${OFFLINE:-0} != 1 ]] || return 1
  mkdir -p "$(dirname "$2")"
  case "$1" in
    */SHA256SUMS)
      (cd "$(dirname "$2")" && sha256sum teego_linux_*) > "$2"
      if [[ ${TAMPER:-0} == 1 ]]; then printf altered >> "$(dirname "$2")"/teego_linux_*; fi
      ;;
    */teego_linux_*) printf '#!/bin/sh\necho teego-test\n' > "$2" ;;
    *) return 1 ;;
  esac
}
ask_yes_no() { [ -t 0 ]; }
'''
        with tempfile.TemporaryDirectory() as tmp:
            script = fixture + '\ninstall_teego() {' + FUNCTION
            if include_guard:
                script += '\nif [ "${MY_ZSH_INSTALL_TEEGO' + GUARD
            script += '\n' + body
            env = dict(HOME=tmp, INSTALL_TMP=tmp + '/stage', PATH='/usr/bin:/bin', **variables)
            result = subprocess.run(['bash', '-c', script], env=env, stdin=subprocess.DEVNULL,
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            urls = pathlib.Path(tmp, 'urls')
            return urls.read_text().splitlines() if urls.exists() else []

    def test_existing_binary_preserved(self):
        urls = self.run_install('mkdir -p "$HOME/.local/bin"; printf original > "$HOME/.local/bin/teego"; chmod +x "$HOME/.local/bin/teego"; install_teego; test "$(<"$HOME/.local/bin/teego")" = original')
        self.assertEqual(urls, [])

    def test_downloads_same_tag_and_installs_supported_architectures(self):
        for machine, arch in [('x86_64', 'amd64'), ('aarch64', 'arm64'), ('armv7l', 'arm')]:
            with self.subTest(machine=machine):
                urls = self.run_install('test "$("$HOME/.local/bin/teego")" = teego-test',
                                        include_guard=True, MY_ZSH_INSTALL_TEEGO='1',
                                        MACHINE=machine, MY_ZSH_TEEGO_VERSION='v0.2.0')
                base = 'https://github.com/krolchonok/teego/releases/download/v0.2.0/'
                self.assertEqual(urls, [base + 'teego_linux_' + arch, base + 'SHA256SUMS'])

    def test_bad_checksum_rejected(self):
        self.run_install('! install_teego; test ! -e "$HOME/.local/bin/teego"', TAMPER='1')

    def test_unsupported_platform_and_termux_skip_download(self):
        for env in [{'MACHINE': 'mips'}, {'TERMUX_VERSION': '1'}]:
            self.assertEqual(self.run_install('! install_teego', **env), [])

    def test_default_and_explicit_disable_skip_download(self):
        for env in [{}, {'MY_ZSH_INSTALL_TEEGO': '0'}]:
            self.assertEqual(self.run_install(':', include_guard=True, **env), [])

    def test_offline_optional_failure_continues(self):
        urls = self.run_install('test ! -e "$HOME/.local/bin/teego"', include_guard=True,
                                MY_ZSH_INSTALL_TEEGO='1', OFFLINE='1')
        self.assertEqual(urls, ['https://github.com/krolchonok/teego/releases/download/v0.1.0/teego_linux_amd64'])

    def test_source_has_history_and_bindings(self):
        source = (ROOT / 'zshrc.managed').read_text()
        self.assertIn('print -s -- "$original"', source)
        self.assertIn("bindkey -M emacs '^[t' _my_teego_widget", source)
        self.assertIn('zshaddhistory _my_teego_history', source)
