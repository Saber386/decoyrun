# decoyrun

Run an install command in a sandbox full of decoy credentials, and see what it tries to steal.

```console
$ decoyrun -- npm install some-package
CRITICAL node read a decoy, then evil.example:443 was contacted [T1552.001]
  node read ~/.npmrc, then it connected to evil.example:443 (192.0.2.1)
  -> npm install some-package
    -> sh -c node setup.js
      -> node setup.js
```

`npm install` and `pip install` can run code written by strangers, with access to your SSH keys,
cloud logins and tokens. Recent npm worms spread exactly this way: an install script reads
`~/.npmrc` or `~/.aws/credentials` and sends the contents away.

decoyrun gives that code a home directory where every credential is fake, records what it does,
and tells you **which process read which secret, and where it connected afterwards**.

## Try it

Linux, Python 3.11 or newer. No Python dependencies, no root, no account, no Docker.

```bash
sudo apt install bubblewrap strace pipx
pipx install git+https://github.com/Saber386/decoyrun

decoyrun demo                             # a harmless pretend attack
decoyrun -- npm install left-pad
decoyrun -- python3 -c "import something" # catches code that waits for import
```

By default it works on a temporary copy of the current folder, so nothing is changed. Add
`--write` to keep the result. Run `decoyrun --help` for the other options.

Exit codes: `0` nothing found, `1` findings, `2` decoyrun failed, `3` the command failed.

## macOS via Lima

From a trusted Git checkout, create a dedicated Debian VM with Lima 2.x.
Plain mode disables host mounts and automatic port forwarding. Run setup once:

```bash
brew install lima
limactl start --yes --plain --name=decoyrun template:debian-13
limactl shell --workdir=/tmp decoyrun sudo apt-get update
limactl shell --workdir=/tmp decoyrun sudo apt-get install -y bubblewrap strace procps python3 python3-pip nodejs npm
```

```bash
./contrib/decoyrun-macos demo  # expect a finding and exit 1
./contrib/decoyrun-macos --format json -- npm install left-pad > report.json
limactl stop decoyrun
# Later, resume with limactl start decoyrun
```

Each run sends the committed engine from HEAD and starts with an empty project.
Use package names, not local paths. File options are unsupported. Redirect stdout
to save reports. Results describe Linux package behaviour only. macOS-specific
scripts will not be exercised. The guest still has network access.
Use a fresh VM for untrusted workloads and keep secrets out of it.

## In GitHub Actions

```yaml
- uses: Saber386/decoyrun@v0.1.0
  with:
    run: npm ci
    allow-hosts: registry.npmjs.org
```

The job fails if a decoy is touched, or if any host outside the list is contacted. The report
appears in the job summary.

- Linux runners only (tested on Ubuntu 24.04).
- The install is tested in a temporary copy. Keep your normal `npm ci` step after it.
- bubblewrap needs unprivileged user namespaces, so the action turns off Ubuntu's AppArmor
  restriction on them for the rest of the job.
- A tag can be moved. For the strictest setup, pin the full commit hash instead of `v0.1.0`.

## How it works

```
strace  (outside: the command cannot see or edit the log)
 └─ bubblewrap sandbox
     ├─ /home/dev   decoy SSH key, AWS, npm, PyPI, GitHub, Docker, Kubernetes logins ...
     ├─ /work       a copy of your project, without .env files
     └─ your command and everything it starts
```

1. **Decoys.** Random credentials, new for each run, in the places attackers look. Your real home
   and environment variables are not present in the sandbox.
2. **Trace.** Every file open, program start and connection is recorded with the process that did
   it. Paths come from the opened file itself, so a symlink does not hide a read.
3. **Rules.** npm and pip are pointed at separate, empty config files, so nothing legitimate needs
   the decoys. A read followed by a connection from the same process, or one it started, is critical.

| Rule | Severity | ATT&CK |
|---|---|---|
| Decoy read, then a connection | critical | T1552 |
| Decoy value in a command line or unencrypted traffic | critical | T1552 |
| Decoy read by a process with no reason to | high | T1552.001, .003, .004 |
| Shell startup files, systemd units, autostart, SSH keys or git hooks written | medium | T1546, T1543, T1547, T1098 |
| Host outside `--allow-host` | medium | |

## Does it work?

Measured on 30 December 2026 with [`bench/run.py`](bench/run.py), which you can run yourself.

**Popular packages: 0 of 40 flagged.** 20 from npm (react, webpack, esbuild, sharp ...) and 20 from
PyPI (numpy, django, cryptography, boto3 ...), each installed once. An early version flagged all 20
PyPI packages, because pip itself looks at `~/.netrc`. That is why pip now gets its own file.

**Speed:** `npm install express` took about 2.8 seconds instead of 2.0 (three runs on a laptop).

**Simulated attacks: 11 of 13 caught.** These are harmless imitations of publicly reported
techniques, written by the author of this tool. No real malware was tested.

| Simulated attack | Result |
|---|---|
| npm `postinstall` reads `.npmrc`, then connects | caught |
| npm `preinstall` reads an SSH key | caught |
| `cat` through a shell, through a symlink, or after moving `~/.ssh` | caught (3) |
| Script edits `.bashrc` | caught |
| Token from the environment used in a command line | caught |
| Command hidden in `binding.gyp` | caught |
| `setup.py` reads AWS credentials | caught |
| Python package that steals when imported | caught |
| Checks `/proc` for a tracer first | caught |
| Reads only environment variables, sends them encoded | **missed** |
| Waits for a later date | **missed** |

## What it cannot do

A clean result means "nothing was seen in this run", not "this package is safe".

- **Environment variables.** Reading one leaves no trace. It is only noticed if the value shows up
  in a command line or in unencrypted traffic.
- **Code that waits** for a date, a certain machine or a later call does nothing during the test.
- **Your private registry login** is not in the sandbox, so packages that need it will not install.
- **Encrypted traffic** is not opened. You see the host, not the content.
- **Sandbox detection.** Malware can look for signs of a sandbox and stay quiet.
- **The kernel is shared,** and the network includes your own machine and local network. For
  known malware, use a separate virtual machine. `--no-net` removes the network.
- `--write` and `--ro` show the command real files. Do not point them at secrets.

## Similar tools

- [ShieldPkg](https://pypi.org/project/shieldpkg/) also uses a fake home. It plants canary tokens and
  alerts when a stolen AWS key is *used*. decoyrun reports the *read*, and needs no outside service.
- [OpenSSF Package Analysis](https://github.com/ossf/package-analysis) runs packages at registry scale.
- [Anthropic sandbox-runtime](https://github.com/anthropics/sandbox-runtime) restricts
  what a command can reach. It blocks; decoyrun observes and explains.

## Development

```bash
python3 -m pytest -q
python3 bench/run.py attacks
```

`trace.py` parses strace output, `analyze.py` holds the rules, `sandbox.py` builds the sandbox.
Built with AI help. [MIT](LICENSE)
