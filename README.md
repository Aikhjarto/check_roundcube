# check_roundcube

A Nagios/Icinga plugin that tells you when a newer release of
[Roundcube Webmail](https://roundcube.net/) is available than the one that is
installed. It is written in Python 3 with the standard library only.

Roundcube installed from the release tarball (not from a distribution package)
is not covered by the package manager, so nobody notices a new release or a
security fix. This plugin reads the installed version from the installation
and compares it with the releases published on GitHub.

```sh
check_roundcube -p /var/www/roundcubemail
check_roundcube -p /var/www/roundcubemail -c 14
check_roundcube -i 1.7.5
```

```
ROUNDCUBE OK - Roundcube 1.7.7 is the latest 1.7.x release | releases_behind=0;;;0 days_behind=0;;;0
ROUNDCUBE WARNING - Roundcube 1.7.4 is installed, 1.7.6 is available (2 releases behind) (released 9 days ago) | releases_behind=2;;;0 days_behind=9;;;0
ROUNDCUBE CRITICAL - Roundcube 1.7.5 is installed, 1.7.7 is available (2 releases behind): security update 1.7.7 | releases_behind=2;;;0 days_behind=23;;;0
```

The plugin has to run where the Roundcube files are (use `check_by_ssh` or an
agent), because it reads `program/include/iniset.php`. If you can get the
version by other means, pass it with `-i`.

## Options

| Option | Meaning |
|---|---|
| `-p`, `--path DIR` | Roundcube directory, the one that contains `program/include/iniset.php`. |
| `-i`, `--installed VERSION` | Installed version, instead of reading it from the directory. |
| `-c`, `--critical-days DAYS` | CRITICAL when an available update of the installed series has been out for this many days (default: never). |
| `-n`, `--warn-new-series` | WARNING when a newer series (1.8 while 1.7 is installed) exists although the installed series is current. |
| `--security-pattern REGEX` | Name or notes of a security release match this expression. |
| `-u`, `--api-url URL` | The list of releases in the GitHub API format. |
| `-t`, `--timeout SECONDS` | Timeout (default 15). |

## What the states mean

- **OK**: no newer release in the installed series (1.7.x for 1.7.5). A newer
  series (for example 1.8) is only mentioned in the text, unless `-n` is given.
- **WARNING**: a newer release of the installed series exists.
- **CRITICAL**: one of the newer releases is a security update, or the update
  has been waiting for `-c` days.
- **UNKNOWN**: the version or the release list cannot be read (no directory,
  GitHub unreachable, API rate limit of 60 requests per hour per address).

Drafts and pre-releases (release candidates) are ignored. A release counts as
a security update when its name contains "security update" or its notes list a
line starting with `- Security:`; the word "security" alone does not count.
Change that with `--security-pattern`.

Performance data: `releases_behind` (number of newer releases in the
installed series) and `days_behind` (days since the oldest of them was
published).

## Monitoring setup

Check it every few hours, not every minute, because of the API rate limit.
An OMD/Naemon example that runs the plugin on the web server over SSH:

```
define command {
  command_name  ssh_roundcube
  command_line  $USER1$/check_by_ssh -u nagios -H $HOSTADDRESS$ -t 60 -C "$USER5$/check_roundcube -p $ARG1$ $ARG2$"
}

define service {
  service_description  Roundcube version
  host_name            webserver
  use                  generic-service,graphed service
  check_command        ssh_roundcube!/var/www/roundcubemail!-c 14
  check_interval       360
  retry_interval       60
}
```

## Tests

```sh
python3 -m unittest discover -s tests -t .
```

The tests run the plugin against a mock release list on localhost and a
temporary Roundcube directory; nothing leaves the machine.

## License

GPL-2.0-or-later, see `LICENSE`.
