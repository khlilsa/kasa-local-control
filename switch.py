#!/usr/bin/env python3
"""Control TP-Link Kasa smart plugs over the local network.

Talks to the plugs directly on the LAN, so no TP-Link cloud account, token or
password is involved for older devices (HS100/HS110/KP105 etc.). Newer devices
that require a login read it from the KASA_USERNAME / KASA_PASSWORD environment
variables; nothing is ever written to disk except device names and IP addresses.

Usage:
    switch list                 # scan the network, remember what was found
    switch status [NAME ...]    # show state of all (or the named) plugs
    switch on NAME
    switch off NAME
    switch toggle NAME

NAME is a plug's alias as set in the Kasa app (case-insensitive, any unique
part of it is enough), or its IP address. Add --json for machine-readable output.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from kasa import Credentials, Device, Discover, KasaException

CACHE = Path(__file__).resolve().parent / "devices.json"


class SwitchError(Exception):
    pass


def credentials() -> Credentials | None:
    user, password = os.environ.get("KASA_USERNAME"), os.environ.get("KASA_PASSWORD")
    return Credentials(user, password) if user and password else None


def load_cache() -> list[dict]:
    try:
        return json.loads(CACHE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_cache(entries: list[dict]) -> None:
    CACHE.write_text(json.dumps(entries, indent=2) + "\n")


def describe(entry: dict, dev: Device) -> dict:
    power = dev.features.get("current_consumption")
    return {
        "name": dev.alias,
        "host": entry["host"],
        "model": entry.get("model"),
        "is_on": dev.is_on,
        "power_w": power.value if power is not None else None,
        "on_since": dev.on_since.isoformat() if dev.is_on and dev.on_since else None,
    }


def entries_for(dev: Device) -> list[dict]:
    """One entry per controllable outlet (power strips expose each socket)."""
    if dev.children:
        return [
            {"name": c.alias, "host": dev.host, "child": c.device_id, "model": dev.model}
            for c in dev.children
        ]
    return [{"name": dev.alias, "host": dev.host, "child": None, "model": dev.model}]


async def discover() -> list[dict]:
    found = await Discover.discover(discovery_timeout=5, credentials=credentials())
    entries: list[dict] = []
    for dev in found.values():
        try:
            await dev.update()
            entries.extend(entries_for(dev))
        except KasaException as e:
            print(f"warning: found {dev.host} but could not read it: {e}", file=sys.stderr)
        finally:
            await dev.disconnect()
    entries.sort(key=lambda e: e["name"].lower())
    save_cache(entries)
    return entries


def match(entries: list[dict], name: str) -> dict | None:
    key = name.lower()
    exact = [e for e in entries if e["name"].lower() == key or e["host"] == name]
    if exact:
        return exact[0]
    partial = [e for e in entries if key in e["name"].lower()]
    if len(partial) > 1:
        names = ", ".join(e["name"] for e in partial)
        raise SwitchError(f"'{name}' matches several plugs: {names}")
    return partial[0] if partial else None


async def resolve(name: str) -> dict:
    entry = match(load_cache(), name)
    if entry is None:
        entry = match(await discover(), name)
    if entry is None:
        raise SwitchError(f"no plug called '{name}' found on the network (try: switch list)")
    return entry


class Connection:
    """Open a device (and pick the right outlet), closing it afterwards."""

    def __init__(self, entry: dict):
        self.entry = entry
        self.dev: Device | None = None

    async def __aenter__(self) -> tuple[Device, Device]:
        dev = await Discover.discover_single(self.entry["host"], credentials=credentials())
        if dev is None:
            raise SwitchError(f"no answer from {self.entry['host']}")
        self.dev = dev
        await dev.update()
        target = dev
        if self.entry.get("child"):
            target = next((c for c in dev.children if c.device_id == self.entry["child"]), None)
            if target is None:
                raise SwitchError(f"outlet {self.entry['name']} no longer exists on {dev.host}")
        return dev, target

    async def __aexit__(self, *exc) -> None:
        if self.dev is not None:
            await self.dev.disconnect()


async def with_rediscovery(name: str, action):
    """Run action(entry) and, if the plug moved to a new IP, rediscover and retry once."""
    entry = await resolve(name)
    try:
        return await action(entry)
    except (KasaException, SwitchError, OSError):
        fresh = match(await discover(), name)
        if fresh is None or fresh["host"] == entry["host"]:
            raise
        return await action(fresh)


async def read_state(name: str) -> dict:
    async def action(entry):
        async with Connection(entry) as (_, target):
            return describe(entry, target)

    return await with_rediscovery(name, action)


async def set_state(name: str, want: bool | None) -> dict:
    """want=None means toggle. Re-reads the plug afterwards to confirm."""

    async def action(entry):
        async with Connection(entry) as (dev, target):
            desired = (not target.is_on) if want is None else want
            await target.set_state(desired)
            await dev.update()
            state = describe(entry, target)
            if state["is_on"] != desired:
                raise SwitchError(
                    f"{state['name']} did not change: still {'ON' if state['is_on'] else 'OFF'}"
                )
            return state

    return await with_rediscovery(name, action)


def show(states: list[dict], as_json: bool) -> None:
    if as_json:
        print(json.dumps(states, indent=2))
        return
    if not states:
        print("No plugs found.")
        return
    width = max(len(s["name"]) for s in states)
    for s in states:
        power = f"{s['power_w']:.1f} W" if s.get("power_w") is not None else ""
        on_off = {True: "ON", False: "OFF", None: "?"}[s.get("is_on")]
        extra = f"  error: {s['error']}" if s.get("error") else ""
        print(f"{s['name']:<{width}}  {on_off:<3}  {power:>8}  {s['host']}{extra}")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Control TP-Link Kasa plugs on the local network.")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    # Also accept --json after the subcommand; SUPPRESS keeps it from resetting the flag.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", parents=[common], help="scan the network for plugs")
    p = sub.add_parser("status", parents=[common], help="show plug state")
    p.add_argument("names", nargs="*")
    for cmd in ("on", "off", "toggle"):
        sub.add_parser(cmd, parents=[common], help=f"switch a plug {cmd}").add_argument("name")
    args = parser.parse_args()

    try:
        if args.cmd == "list":
            entries = await discover()
            states = [await read_state(e["host"] if not e.get("child") else e["name"]) for e in entries]
        elif args.cmd == "status":
            names = args.names or [e["name"] for e in (load_cache() or await discover())]
            states = []
            for n in names:
                try:
                    states.append(await read_state(n))
                except (KasaException, SwitchError, OSError) as e:
                    states.append({"name": n, "host": "?", "is_on": None, "error": str(e)})
        else:
            want = {"on": True, "off": False, "toggle": None}[args.cmd]
            states = [await set_state(args.name, want)]
    except SwitchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except (KasaException, OSError) as e:
        print(f"error talking to plug: {e}", file=sys.stderr)
        return 1

    show(states, args.json)
    return 1 if any(s.get("error") for s in states) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
