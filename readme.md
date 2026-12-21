# Kasa smart plug control

Command-line control of TP-Link Kasa smart plugs over the local network.

`switch` talks to the plugs directly over your home network using
[python-kasa](https://github.com/python-kasa/python-kasa). It needs no TP-Link
account, no cloud token and no password for older plugs (HS100/HS110 etc.), and
it keeps working if TP-Link's cloud is down.

Setup (once):

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

Use:

    ./switch list                    # scan the network and remember the plugs found
    ./switch status                  # state + power draw of every known plug
    ./switch on  "Bench Hydro"       # any unique part of the name works, or the IP
    ./switch off "Bench Hydro"
    ./switch toggle "Bench Hydro"
    ./switch --json status           # machine-readable output

After switching, the tool reads the plug back and fails (exit code 1) if the
state did not actually change. If a plug gets a new IP address it is found
again automatically. Only names and IPs are saved (in `devices.json`).

Newer plugs that require a login: set `KASA_USERNAME` and `KASA_PASSWORD` in the
environment for the command; they are never written to disk.

The laptop must be on the same network as the plugs.
