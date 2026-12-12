<#
.SYNOPSIS
  Compact the WSL2 virtual disk (ext4.vhdx) of a distro so deleted data returns space on the Windows drive.

.DESCRIPTION
  Deleting files inside WSL does not shrink ext4.vhdx until the disk is compacted, and compacting needs
  WSL shut down. The script
    1. finds the distro's disk through HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss (BasePath),
    2. refuses to continue while a qemu-system process runs in WSL (a co-sim run would be killed by the
       shutdown) unless -Force is given,
    3. runs `wsl --shutdown`,
    4. compacts with Optimize-VHD (Hyper-V module) or, when that module is missing, with diskpart
       (`compact vdisk`),
    5. prints the file size and the size on disk before and after.
  Run it from an elevated PowerShell (Optimize-VHD and diskpart need administrator rights).
  A sparse WSL disk (`wsl --manage <distro> --set-sparse true`, NTFS attribute SparseFile on ext4.vhdx)
  returns freed blocks by itself; the script says so and still compacts when asked.
  Inside WSL, run `sudo fstrim -v /` first when the root filesystem is not mounted with `discard`.

.PARAMETER Distro
  Distribution name (default: the default distribution from the registry).

.PARAMETER Force
  Shut WSL down even when qemu-system processes are running (they are killed).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\compact_wsl_disk.ps1
#>
[CmdletBinding()]
param(
    [string]$Distro,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'

function Read-WslText([string[]]$WslArgs) {
    # wsl.exe prints UTF-16 for its own commands; drop the NUL bytes.
    ((& wsl.exe @WslArgs 2>&1) | ForEach-Object { "$_" -replace "`0", '' }) -join "`n"
}

function Get-SizeOnDisk([string]$Path) {
    if (-not ('WslCompact.Native' -as [type])) {
        Add-Type -Namespace WslCompact -Name Native -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
public static extern uint GetCompressedFileSizeW(string name, out uint high);
'@
    }
    $high = 0
    $low = [WslCompact.Native]::GetCompressedFileSizeW($Path, [ref]$high)
    ([uint64]$high -shl 32) -bor $low
}

function Format-Gb([uint64]$Bytes) { '{0:N1} GB' -f ($Bytes / 1GB) }

# 1. The distro and its disk.
$lxss = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
if (-not (Test-Path $lxss)) { throw "No WSL registration found under $lxss." }
$keys = Get-ChildItem $lxss | ForEach-Object { Get-ItemProperty $_.PSPath } | Where-Object { $_.DistributionName }
if ($Distro) {
    $entry = $keys | Where-Object { $_.DistributionName -eq $Distro } | Select-Object -First 1
} else {
    $default = (Get-ItemProperty $lxss).DefaultDistribution
    $entry = $keys | Where-Object { $_.PSChildName -eq $default } | Select-Object -First 1
    if (-not $entry) { $entry = $keys | Select-Object -First 1 }
}
if (-not $entry) { throw "Distribution '$Distro' not found; known: $($keys.DistributionName -join ', ')." }
$name = $entry.DistributionName
$base = ($entry.BasePath -replace '^\\\\\?\\', '')
$vhdName = if ($entry.VhdFileName) { $entry.VhdFileName } else { 'ext4.vhdx' }
$vhdx = Join-Path $base $vhdName
if (-not (Test-Path -LiteralPath $vhdx)) { throw "Disk of '$name' not found at $vhdx." }

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw 'Run this script from an elevated (administrator) PowerShell.' }

$item = Get-Item -LiteralPath $vhdx
$sparse = [bool]($item.Attributes -band [IO.FileAttributes]::SparseFile)
Write-Host "Distro: $name"
Write-Host "Disk:   $vhdx ($(if ($sparse) { 'sparse: WSL returns freed blocks by itself' } else { 'not sparse: only compaction returns space' }))"
$beforeLen = [uint64]$item.Length
$beforeDisk = Get-SizeOnDisk $vhdx
Write-Host "Before: file $(Format-Gb $beforeLen), on disk $(Format-Gb $beforeDisk)"
Write-Host "Free on $((Split-Path -Qualifier $vhdx)): $(Format-Gb ([uint64](Get-PSDrive ((Split-Path -Qualifier $vhdx).TrimEnd(':'))).Free))"

# 2. Refuse while a co-sim QEMU runs.
$running = Read-WslText @('-l', '--running')
if ($running -match [regex]::Escape($name)) {
    $null = & wsl.exe -d $name -e pgrep -f qemu-system 2>&1
    if ($LASTEXITCODE -eq 0) {
        if (-not $Force) {
            throw "qemu-system is running in WSL ($name). Wait for the run to finish, or pass -Force to kill it."
        }
        Write-Warning 'qemu-system is running in WSL; -Force given, the shutdown kills it.'
    }
}

# 3. Shut WSL down.
Write-Host 'wsl --shutdown'
& wsl.exe --shutdown
Start-Sleep -Seconds 8

# 4. Compact.
if (Get-Command Optimize-VHD -ErrorAction SilentlyContinue) {
    Write-Host 'Optimize-VHD -Mode Full'
    Optimize-VHD -Path $vhdx -Mode Full
} else {
    Write-Host 'Hyper-V module not installed: diskpart compact vdisk'
    $script = New-TemporaryFile
    try {
        @("select vdisk file=`"$vhdx`"", 'attach vdisk readonly', 'compact vdisk', 'detach vdisk', 'exit') |
            Set-Content -LiteralPath $script -Encoding ASCII
        & diskpart.exe /s $script
        if ($LASTEXITCODE -ne 0) { throw "diskpart failed with exit code $LASTEXITCODE." }
    } finally {
        Remove-Item -LiteralPath $script -Force -ErrorAction SilentlyContinue
    }
}

# 5. Report.
$after = Get-Item -LiteralPath $vhdx
$afterDisk = Get-SizeOnDisk $vhdx
Write-Host "After:  file $(Format-Gb ([uint64]$after.Length)), on disk $(Format-Gb $afterDisk)"
Write-Host "Gained: $(Format-Gb ([uint64][Math]::Max(0, [int64]$beforeDisk - [int64]$afterDisk))) on disk. WSL starts again on the next wsl command."
