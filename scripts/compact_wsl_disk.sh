#!/usr/bin/env bash
# Counterpart of compact_wsl_disk.ps1. The WSL2 virtual disk (ext4.vhdx) exists only on a Windows
# host, so there is nothing to compact on macOS or Linux; the script says so and exits.
set -uo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/_common.sh"

host_os >/dev/null
echo "compact_wsl_disk: this host has no WSL2 virtual disk; nothing to compact."
echo "On Windows run, from an elevated PowerShell: scripts\\compact_wsl_disk.ps1"
echo "Free space in the run store is reclaimed by: python -m tools.research.a6700_store_gc --apply"
