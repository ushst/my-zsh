"""Offline regression checks; every shell gets a disposable HOME."""
import os
import pty
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ShellTests(unittest.TestCase):
    def run_shell(self, code, setup=None, shell='zsh'):
        with tempfile.TemporaryDirectory(prefix='my-zsh-test-') as directory:
            home = Path(directory)
            if setup:
                setup(home)
            env = os.environ.copy()
            env.update(HOME=directory, XDG_CONFIG_HOME=directory + '/.config',
                       XDG_STATE_HOME=directory + '/.state', MY_ZSH_AUTOUPDATE='0',
                       ZDOTDIR=directory, NVM_DIR=directory + '/.nvm')
            result = subprocess.run([shell, '-f', '-c', code], env=env,
                                    text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def updater(self, extra):
        return self.run_shell(f'source "{ROOT}/.zshrc"\n' + '''
print 1.0.0 > "$my_zsh_local_version_file"
print '# old managed' > "$my_zsh_managed_file"
print '# personal' > "$HOME/.zshrc"
my_zsh_resolve_revision() { print aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; }
my_zsh_fetch_stdout() { print 2.0.0; }
my_zsh_fetch_to() { print '# valid download' > "$2"; }
''' + extra)

    def test_valid_update_preserves_entry(self):
        self.updater('''
my_zsh_do_update_check || exit 1
[[ $(cat "$HOME/.zshrc") == '# personal' ]] || exit 2
[[ $(cat "$my_zsh_local_version_file") == 2.0.0 ]] || exit 3
[[ -s "$my_zsh_config_dir/loader.managed.zsh" ]] || exit 4
''')

    def test_update_pins_all_files_and_repairs_same_version(self):
        self.updater('''
print 2.0.0 > "$my_zsh_local_version_file"
print '# old loader' > "$my_zsh_config_dir/loader.managed.zsh"
my_zsh_fetch_stdout() {
  [[ "$1" == */aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/version.txt ]] || return 1
  print 2.0.0
}
my_zsh_fetch_to() {
  [[ "$1" == */aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/* ]] || return 1
  print '# valid pinned download' > "$2"
}
my_zsh_do_update_check || exit 1
[[ $(head -n 1 "$my_zsh_managed_file") == '# my-zsh revision: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa' ]] || exit 2
[[ $(head -n 1 "$my_zsh_config_dir/loader.managed.zsh") == '# my-zsh revision: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa' ]] || exit 3
my_zsh_fetch_to() { return 1; }
my_zsh_do_update_check || exit 4
''')

    def test_revision_response_validation(self):
        self.run_shell(f'source "{ROOT}/.zshrc"\n' + '''
my_zsh_fetch_stdout() { print -r -- '{"sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "other": {"sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}}'; }
[[ $(my_zsh_resolve_revision) == aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ]] || exit 1
my_zsh_fetch_stdout() { print -r -- '{"message": "API rate limit exceeded"}'; }
my_zsh_resolve_revision && exit 2
my_zsh_fetch_stdout() { print -r -- '{"sha": "main"}'; }
my_zsh_resolve_revision && exit 3
exit 0
''')

    def test_revision_lookup_failure_uses_branch_tip(self):
        self.updater('''
my_zsh_resolve_revision() { return 1; }
my_zsh_fetch_stdout() {
  [[ "$1" == "$MyZshUpdaterCfg[repoRawBase]/version.txt" ]] || return 1
  print 2.0.0
}
my_zsh_fetch_to() {
  [[ "$1" == "$MyZshUpdaterCfg[repoRawBase]/"* ]] || return 1
  [[ "$1" != *"/commit/"* ]] || return 1
  print '# valid download' > "$2"
}
my_zsh_do_update_check || exit 1
[[ $(head -n 1 "$my_zsh_managed_file") == '# my-zsh revision: branch' ]] || exit 2
[[ $(cat "$my_zsh_local_version_file") == 2.0.0 ]] || exit 3
''')

    def test_snippet_jump_pipe_and_filters(self):
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[managed.index('# --- snippet engine ---'):managed.index('# --- snippet engine end ---')]
        self.run_shell(code + r'''
fail() { print -r -- "FAIL $1 BUF=[$BUFFER] CUR=$CURSOR prefix=[$prefix] L=[$LBUFFER]"; exit "$1"; }
LBUFFER='ps aux' RBUFFER=''
_myzsh_prepare_prefix
[[ "$prefix" == ' | ' ]] || fail 1
LBUFFER='ps aux |' RBUFFER=''
_myzsh_prepare_prefix
[[ "$prefix" == ' ' ]] || fail 2
LBUFFER='ps aux | ' RBUFFER=''
_myzsh_prepare_prefix
[[ -z "$prefix" ]] || fail 3
LBUFFER='' RBUFFER=''
_myzsh_prepare_prefix
[[ -z "$prefix" ]] || fail 4
LBUFFER='ps aux ' RBUFFER=''
_myzsh_prepare_prefix
[[ "$LBUFFER" == 'ps aux' && "$prefix" == ' | ' ]] || fail 5
LBUFFER='echo' RBUFFER=' tail'
_myzsh_prepare_prefix
[[ -z "$prefix" ]] || fail 6
_myzsh_template 2 || fail 7
[[ "$_MYZSH_SNIPPET_MULTI" == 1 ]] || fail 8
LBUFFER='ps aux' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 9
[[ "$BUFFER" == "ps aux | $_MYZSH_SNIPPET" ]] || fail 10
[[ "${BUFFER:$CURSOR:1}" == "»" ]] || fail 11
first=$CURSOR
_myzsh_jump_forward || fail 12
(( CURSOR > first )) || fail 13
[[ "${BUFFER:$CURSOR:1}" == "»" ]] || fail 14
[[ "${BUFFER:$((CURSOR-1)):1}" == "1" ]] || fail 15
_myzsh_jump_back || fail 16
(( CURSOR == first )) || fail 17
_myzsh_jump_forward || fail 18
if _myzsh_jump_forward; then fail 19; fi
_myzsh_strip_markers
[[ "$BUFFER" != *«* && "$BUFFER" != *»* ]] || fail 20
[[ "$BUFFER" == "ps aux | awk -F ':' '{print \$1}'" ]] || fail 21
_myzsh_template 1 || fail 22
LBUFFER='' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 23
[[ "$BUFFER" != *«* ]] || fail 24
[[ "$BUFFER" == "awk '{print \$1}'" ]] || fail 25
[[ "${BUFFER:$((CURSOR-1)):1}" == 1 ]] || fail 26
_myzsh_template w || fail 27
LBUFFER='' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 28
[[ "$BUFFER" == 'wc -l' ]] || fail 29
_myzsh_template a || fail 30
LBUFFER='' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 32
[[ "$BUFFER" == "grep -A «10» '«»'" ]] || fail 33
_myzsh_jump_forward || fail 34
_myzsh_strip_markers
[[ "$BUFFER" == "grep -A 10 ''" ]] || fail 36
[[ "${BUFFER:$((CURSOR-1)):1}" == "'" && "${BUFFER:$CURSOR:1}" == "'" ]] || fail 37
_myzsh_template gp || fail 38
LBUFFER='' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 39
[[ "$BUFFER" == "grep ''" ]] || fail 40
_myzsh_template f || fail 41
LBUFFER='' RBUFFER=''
_myzsh_insert_snippet "$_MYZSH_SNIPPET" "$_MYZSH_SNIPPET_MULTI" || fail 42
_myzsh_jump_forward || fail 43
_myzsh_strip_markers
[[ "$BUFFER" == "cut -d':' -f1" ]] || fail 44
''')

    def test_snippet_picker_filter_keys_and_layout(self):
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[managed.index('# --- snippet engine ---'):managed.index('# --- snippet engine end ---')]
        self.run_shell(code + r'''
export NO_COLOR=1 COLUMNS=100
unset LINES
_myzsh_catalog || exit 1
(( ${#_myzsh_ids} == 26 )) || exit 2
_myzsh_filter=
_myzsh_refilter
(( ${#_myzsh_shown} == 26 )) || exit 3
_myzsh_filter=wc
_myzsh_refilter
(( ${#_myzsh_shown} == 1 )) || exit 4
[[ ${_myzsh_ids[_myzsh_shown[1]]} == w ]] || exit 5
_myzsh_filter=
_myzsh_refilter
_myzsh_sel=1
_myzsh_picker_apply $'2' || exit 6
[[ $_myzsh_picker_action == accept && $_myzsh_choice == 2 ]] || exit 7
_myzsh_picker_apply $'\e' || exit 8
[[ $_myzsh_picker_action == cancel ]] || exit 9
_myzsh_filter=
_myzsh_refilter
_myzsh_sel=1
_myzsh_picker_action=stay
_myzsh_picker_apply $'\e[B' || exit 10
(( _myzsh_sel == 2 )) || exit 11
_myzsh_filter=g
_myzsh_refilter
_myzsh_picker_apply 2 || exit 12
[[ $_myzsh_filter == g2 && $_myzsh_picker_action == stay ]] || exit 13
_myzsh_filter=неттакого
_myzsh_refilter
(( ${#_myzsh_shown} == 0 )) || exit 14
_myzsh_filter=
_myzsh_refilter
_myzsh_sel=1
_myzsh_picker_repeat=0
out=$(_myzsh_picker_paint; printf END)
body=${out%END}
n=${#${body//[^$'\n']}}
(( n == 14 )) || { print -r -- "lines=$n"; exit 15; }
[[ $body == *'разделитель и поле'* && $body == *'┌'* && $body == *'print $1'* ]] || exit 16
while IFS= read -r line; do
  w=${(m)#line}
  (( w == 65 )) || { print -r -- "width=$w [$line]"; exit 17; }
done <<< "${body%$'\n'}"
_myzsh_picker_apply $'\e[C' || exit 18
[[ ${_myzsh_groups[_myzsh_shown[_myzsh_sel]]} == wc ]] || exit 19
_myzsh_sel=8
_myzsh_picker_apply 1 || exit 20
[[ $_myzsh_picker_action == accept && $_myzsh_choice == w ]] || exit 21
_myzsh_sel=1
_myzsh_picker_action=stay
_myzsh_picker_apply 9 || exit 22
[[ $_myzsh_picker_action == stay ]] || exit 23
_myzsh_picker_apply $'\e[C' || exit 24
out=$(_myzsh_picker_paint; printf END)
[[ ${out%END} == *'wc -l'* && ${out%END} == *' 1  число строк'* ]] || exit 25
_myzsh_sel=1
_myzsh_picker_action=stay
_myzsh_picker_apply '?' || exit 26
(( _myzsh_help == 1 && $_myzsh_picker_action == stay )) || exit 27
_myzsh_picker_repeat=0
out=$(_myzsh_picker_paint; printf END)
[[ ${out%END} == *'Печатает одно поле'* && ${out%END} == *'? команда'* ]] || exit 28
_myzsh_picker_apply '?' || exit 29
(( _myzsh_help == 0 )) || exit 30
_myzsh_catalog_scan || exit 31
(( ${#_myzsh_ids} == 20 )) || exit 32
[[ ${_myzsh_groups[1]} == nmap && ${_myzsh_groups[8]} == nxc && ${_myzsh_groups[15]} == ssh ]] || exit 33
_myzsh_template np || exit 34
[[ $_MYZSH_SNIPPET == *'-sn'* ]] || exit 35
_myzsh_filter=
_myzsh_refilter
_myzsh_sel=1
_myzsh_help=0
_myzsh_picker_repeat=0
out=$(_myzsh_picker_paint; printf END)
[[ ${out%END} == *'сканеры'* && ${out%END} == *'nmap -sn'* ]] || exit 36
''')

    def test_invalid_update_rejected(self):
        self.updater('''
my_zsh_fetch_to() { print 'if (' > "$2"; }
my_zsh_do_update_check && exit 1
[[ $(cat "$my_zsh_managed_file") == '# old managed' ]] || exit 2
[[ $(cat "$my_zsh_local_version_file") == 1.0.0 ]] || exit 3
''')

    def test_failed_second_move_rolls_back(self):
        self.updater('''
mv() { [[ "$2" == */loader.managed.zsh || "$3" == */loader.managed.zsh ]] && return 1; command mv "$@"; }
my_zsh_do_update_check && exit 1
[[ $(cat "$my_zsh_managed_file") == '# old managed' ]] || exit 2
[[ $(cat "$my_zsh_local_version_file") == 1.0.0 ]] || exit 3
[[ ! -e "$my_zsh_lock_dir" ]] || exit 4
''')

    def test_lock_returns_failure(self):
        self.run_shell(f'source "{ROOT}/.zshrc"\nmy_zsh_with_lock false; [[ $? == 1 ]]')

    def test_invalid_version_rejected(self):
        self.updater('my_zsh_fetch_stdout() { print bad; }; my_zsh_do_update_check && exit 1; [[ $(cat "$my_zsh_local_version_file") == 1.0.0 ]]')

    def test_npm_shortcut_survives_node(self):
        def setup(home):
            (home / '.nvm').mkdir()
            (home / 'bin').mkdir()
            (home / '.nvm/nvm.sh').write_text('export PATH="$HOME/bin:$PATH"\n')
            for name in ('node', 'npm'):
                path = home / 'bin' / name
                path.write_text('#!/bin/sh\nprintf "%s\\n" "$*"\n')
                path.chmod(0o700)
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[managed.index('# Lazy-load NVM'):managed.index('# Custom aliases')]
        self.assertEqual(self.run_shell(code + '\nnode\nnpm s\nnpm s\n', setup).split(), ['start', 'start'])

    def test_gclone_real_local_repo_and_options(self):
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[managed.index('gclone()'):managed.index("alias gclcd=")]
        self.run_shell(code + '''
cd "$HOME"
git init -q --bare source.git
gclone "$HOME/source.git" --depth 1 || exit 1
[[ "$PWD" == "$HOME/source" ]] || exit 2
cd "$HOME"
gclone "$HOME/source.git" 'target with spaces' --no-hardlinks || exit 3
[[ "$PWD" == "$HOME/target with spaces" ]]
''')

    def test_gclone_github_shorthand_and_local_precedence(self):
        def setup(home):
            (home / 'bin').mkdir()
            git = home / 'bin/git'
            git.write_text('''#!/bin/bash
printf '%s\\n' "$@" > "$HOME/git-args"
mkdir -p "${@: -1}"
''')
            git.chmod(0o700)
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[managed.index('gclone()'):managed.index("alias gclcd=")]
        self.run_shell(code + '''
export PATH="$HOME/bin:$PATH"
cd "$HOME"
gclone author/repo-name --depth 1 || exit 1
[[ "$PWD" == "$HOME/repo-name" ]] || exit 2
grep -qx 'https://github.com/author/repo-name.git' "$HOME/git-args" || exit 3
cd "$HOME"
gclone author/other.git 'custom target' || exit 4
grep -qx 'https://github.com/author/other.git' "$HOME/git-args" || exit 5
cd "$HOME"
mkdir -p author/local
gclone author/local || exit 6
grep -qx 'author/local' "$HOME/git-args" || exit 7
cd "$HOME"
gclone ./author/missing || exit 8
grep -qx './author/missing' "$HOME/git-args"
''', setup)

    def test_loader_delegation(self):
        self.run_shell(f'''
mkdir -p "$XDG_CONFIG_HOME/my-zsh"
cp "{ROOT}/.zshrc" "$XDG_CONFIG_HOME/my-zsh/loader.managed.zsh"
source "{ROOT}/.zshrc"
[[ -z ${{_MY_ZSH_LOADER_ACTIVE:-}} ]] && (( $+functions[my_zsh_update_check] ))
''')

    def test_install_migrates_and_can_repeat(self):
        with tempfile.TemporaryDirectory(prefix='my-zsh-install-') as directory:
            home = Path(directory)
            bin_dir = home / 'bin'
            bin_dir.mkdir()
            omz = home / '.oh-my-zsh'
            omz.mkdir()
            (omz / 'oh-my-zsh.sh').write_text('# existing installation\n')
            for name in ('apt', 'sudo', 'chsh'):
                path = bin_dir / name
                path.write_text('#!/bin/sh\nexit 0\n')
                path.chmod(0o700)
            git = bin_dir / 'git'
            git.write_text('''#!/bin/bash
mkdir -p "${@: -1}"
name=$(basename "${@: -1}")
touch "${@: -1}/$name.zsh"
''')
            git.chmod(0o700)
            curl = bin_dir / 'curl'
            curl.write_text('''#!/bin/bash
while (( $# )); do
  case "$1" in
    https:*) url="$1"; shift ;;
    -o) out="$2"; shift 2 ;;
    *) shift ;;
  esac
done
cp "$TEST_REPO/${url##*/}" "$out"
''')
            curl.chmod(0o700)
            old = '# --- my-zsh loader + auto-updater\n# --- end my-zsh loader + auto-updater ---\nexport PERSONAL=preserved\n'
            (home / '.zshrc').write_text(old)
            env = os.environ.copy()
            env.update(HOME=directory, ZDOTDIR=directory, ZSH=str(omz),
                       ZSH_CUSTOM=str(omz / 'custom'),
                       XDG_CONFIG_HOME=directory + '/config',
                       XDG_STATE_HOME=directory + '/state',
                       PATH=str(bin_dir) + ':/usr/bin:/bin', TEST_REPO=str(ROOT),
                       MY_ZSH_INSTALL_MICRO='0', MY_ZSH_INSTALL_MSFCONSOLE='0',
                       TERMUX_VERSION='', PREFIX='')
            installer = ['bash', str(ROOT / 'install.sh')]
            env.pop('MY_ZSH_LANG', None)
            env.update(LC_ALL='C', MY_ZSH_INSTALL_TEEGO='0')
            preference = home / 'config/my-zsh/faq-language'

            def install(expected, stdin=subprocess.DEVNULL, **overrides):
                result = subprocess.run(installer, env=dict(env, **overrides), stdin=stdin,
                                        capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(preference.read_text(), expected + '\n')
                return result

            invalid = subprocess.run(installer, env=dict(env, MY_ZSH_LANG='de'),
                                     capture_output=True, text=True, timeout=15)
            self.assertEqual(invalid.returncode, 2)
            self.assertIn('MY_ZSH_LANG must be ru or en', invalid.stderr)
            self.assertFalse((home / 'config').exists())
            self.assertEqual((home / '.zshrc').read_text(), old)
            self.assertNotIn('Установка зависимостей', invalid.stdout)

            install('en')
            preference.unlink()
            install('ru', LC_ALL='', LC_MESSAGES='', LANG='ru_RU.UTF-8')
            preference.unlink()
            master, slave = pty.openpty()
            try:
                os.write(master, b'de\nru\n')
                result = install('ru', stdin=slave)
                self.assertIn('FAQ language', result.stderr)
                self.assertIn('Choose ru or en', result.stderr)
            finally:
                os.close(slave)
                os.close(master)
            install('ru')
            install('en', MY_ZSH_LANG='en')
            # A failed subsequent download must not touch installed files.
            before = (home / '.zshrc').read_bytes()
            curl.write_text('#!/bin/sh\nexit 22\n')
            failed = subprocess.run(['bash', str(ROOT / 'install.sh')], env=env,
                                    capture_output=True, text=True, timeout=15)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual((home / '.zshrc').read_bytes(), before)
            migrated = list((home / '.zshrc.d').glob('*.zsh'))
            self.assertEqual(len(migrated), 1)
            self.assertEqual(migrated[0].read_text(), 'export PERSONAL=preserved\n')
            self.assertEqual((home / '.zshrc').read_text(), (ROOT / '.zshrc').read_text())
            self.assertTrue((home / 'config/my-zsh/loader.managed.zsh').is_file())

    def test_bilingual_faq_public_coverage_and_precedence(self):
        output = self.run_shell(f'source "{ROOT}/zshrc.managed"\n' + r'''
set -e
unset MY_ZSH_LANG
export LC_ALL=C
preference="$XDG_CONFIG_HOME/my-zsh/faq-language"
mkdir -p "${preference:h}"
print -r -- 'touch "$HOME/executed"' > "$preference"
[[ "$(my-zsh-faq)" == *'commands and FAQ'* && ! -e "$HOME/executed" ]]
print ru > "$preference"
[[ "$(my-zsh-faq)" == *'команды и справка'* ]]
[[ "$(MY_ZSH_LANG=en myzsh-faq)" == *'commands and FAQ'* ]]
[[ "$(MY_ZSH_LANG=en zsh-faq --lang ru)" == *'команды и справка'* ]]
[[ "$(myzsh_faq --help)" == *'Usage'* ]]
if MY_ZSH_LANG=wrong my-zsh-faq 2>/dev/null; then exit 31; fi
if my-zsh-faq --lang wrong 2>/dev/null; then exit 32; fi
my-zsh-faq en
print -- '--- language split ---'
my-zsh-faq ru
''')
        english, russian = output.split('--- language split ---')
        for faq in (english, russian):
            for name in ('mkcd', 'take', 'gclone', 'gclcd', 'extract', 'x ARCHIVE', 'untargz',
                         'logs', 'ports', 'myip', 'jlog', 'a i', 'a u', 'a up', 'a all', 'npm s',
                         'Alt+A', 'Alt+V', 'Alt+T', 'Shift+Tab', 'Ctrl+R', 'PTY', 'NO_COLOR', 'less -R',
                         'MY_ZSH_INSTALL_TEEGO', 'MY_ZSH_INSTALL_MICRO', 'MY_ZSH_INSTALL_MSFCONSOLE',
                         'MY_ZSH_LANG', 'MY_ZSH_AUTOUPDATE', 'my_zsh_update_check', 'my_zsh_do_update_check',
                         '~/.zshrc.local', '~/.nanorc', 'msfconsole', 'faq-language'):
                self.assertIn(name, faq)

    def test_ssh_override_after_theme(self):
        def setup(home):
            (home / '.oh-my-zsh').mkdir()
            (home / '.oh-my-zsh/oh-my-zsh.sh').write_text(
                'function _git_time_since_commit() { print expensive; }\n')
        self.assertEqual(self.run_shell(f'''unset ZSH
SSH_CONNECTION=test
source "{ROOT}/zshrc.managed"
_git_time_since_commit
''', setup), '')

    def test_termux_downloaded_wrapper(self):
        def setup(home):
            (home / 'bin').mkdir()
            curl = home / 'bin/curl'
            curl.write_text('''#!/bin/bash
while (( $# )); do
  if [[ "$1" == -o ]]; then out="$2"; break; fi
  shift
done
printf 'echo downloaded > "$HOME/result"\\n' > "$out"
''')
            curl.chmod(0o700)
        self.run_shell(f'''export PATH="$HOME/bin:$PATH"
cd "$HOME"
bash -c "$(cat '{ROOT}/termux_zsh.sh')" || exit 1
[[ $(cat "$HOME/result") == downloaded ]]
''', setup)

    def test_failed_version_move_rolls_back(self):
        self.updater('''
mv() { [[ "${@: -1}" == "$my_zsh_local_version_file" ]] && return 1; command mv "$@"; }
my_zsh_do_update_check && exit 1
[[ $(cat "$my_zsh_managed_file") == '# old managed' ]] || exit 2
[[ $(cat "$my_zsh_local_version_file") == 1.0.0 ]] || exit 3
[[ ! -f "$my_zsh_config_dir/loader.managed.zsh" ]]
''')

    def test_live_lock_not_stolen(self):
        self.run_shell(f'''source "{ROOT}/.zshrc"
mkdir "$my_zsh_lock_dir"
print $$ > "$my_zsh_lock_dir/pid"
my_zsh_with_lock true && exit 1
[[ -d "$my_zsh_lock_dir" ]]
''')

    def test_dead_lock_recovered(self):
        self.run_shell(f'''source "{ROOT}/.zshrc"
mkdir "$my_zsh_lock_dir"
print 99999999 > "$my_zsh_lock_dir/pid"
my_zsh_with_lock true || exit 1
[[ ! -d "$my_zsh_lock_dir" ]]
''')

    def test_legacy_auto_migration_preserves_personal_tail(self):
        def setup(home):
            (home / 'bin').mkdir()
            curl = home / 'bin/curl'
            curl.write_text('''#!/bin/bash
while (( $# )); do
  if [[ "$1" == -o ]]; then out="$2"; break; fi
  shift
done
cp "$TEST_LOADER" "$out"
''')
            curl.chmod(0o700)
            (home / '.zshrc').write_text(
                '# --- my-zsh loader + auto-updater (github.com/ushst/my-zsh) ---\n'
                '# old loader\n# --- end my-zsh loader + auto-updater ---\n'
                'export PERSONAL=preserved\n')
        managed = (ROOT / 'zshrc.managed').read_text()
        code = managed[:managed.index('# If you come from bash')]
        self.run_shell(code + f'''
export PATH="$HOME/bin:$PATH"
export TEST_LOADER="{ROOT}/.zshrc"
_my_zsh_upgrade_legacy_loader || exit 1
grep -q '^# Keep the entry point stable;' "$HOME/.zshrc" || exit 2
grep -qx 'export PERSONAL=preserved' "$HOME/.zshrc" || exit 3
mkdir -p "$XDG_CONFIG_HOME/my-zsh"
cp "$TEST_LOADER" "$XDG_CONFIG_HOME/my-zsh/loader.managed.zsh"
source "$HOME/.zshrc"
[[ "$PERSONAL" == preserved ]] || exit 5
[[ $(find "$XDG_STATE_HOME/my-zsh" -name zshrc.backup | wc -l) == 1 ]] || exit 4
# A second call does nothing, even if the network is unavailable.
rm "$HOME/bin/curl"
_my_zsh_upgrade_legacy_loader
''', setup)

    def test_legacy_migration_rejects_bad_download_and_concurrent_edit(self):
        for edit in (False, True):
            with self.subTest(concurrent_edit=edit):
                def setup(home):
                    (home / 'bin').mkdir()
                    curl = home / 'bin/curl'
                    body = 'cp "$TEST_LOADER" "$out"\necho "# concurrent edit" >> "$HOME/.zshrc"\n' if edit else 'echo "if (" > "$out"\n'
                    curl.write_text('''#!/bin/bash
while (( $# )); do
  if [[ "$1" == -o ]]; then out="$2"; break; fi
  shift
done
''' + body)
                    curl.chmod(0o700)
                    (home / '.zshrc').write_text(
                        '# --- my-zsh loader + auto-updater (github.com/ushst/my-zsh) ---\n'
                        '# --- end my-zsh loader + auto-updater ---\nexport PERSONAL=preserved\n')
                managed = (ROOT / 'zshrc.managed').read_text()
                code = managed[:managed.index('# If you come from bash')]
                self.run_shell(code + f'''
export PATH="$HOME/bin:$PATH"
export TEST_LOADER="{ROOT}/.zshrc"
_my_zsh_upgrade_legacy_loader && exit 1
grep -qx 'export PERSONAL=preserved' "$HOME/.zshrc" || exit 2
! grep -q '^# Keep the entry point stable;' "$HOME/.zshrc"
''', setup)


if __name__ == '__main__':
    unittest.main()
